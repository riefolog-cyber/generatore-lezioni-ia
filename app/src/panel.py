# -*- coding: utf-8 -*-
"""Pannello di controllo web (locale).

Sostituisce l'avvio da terminale con una pagina grafica nel browser:
  - caricamento materiale via upload (drag & drop o Sfoglia: documenti,
    PPTX, EPUB, testo e audio MP3/M4A/WAV) con pulsante "Carica e genera";
  - trascrizione locale dell'audio con Whisper, se installato;
  - generazione da URL (sito web o video YouTube);
  - opzioni: rigenera anche se esiste (--force), bozza senza LLM (--bozza);
  - console di log in tempo reale durante la generazione;
  - elenco delle lezioni generate con pulsante "Apri".

Sicurezza (vedi tools/http_safety.py):
  - le API /api/* rispondono SOLO alle richieste da localhost; dalla rete si
    raggiungono solo le lezioni e l'indice (bind LAN solo con LEZIONI_LAN=1);
  - l'header Host deve essere un indirizzo di QUESTA macchina: senza questo
    controllo, un sito visitato dal docente potrebbe puntare il proprio
    dominio a 127.0.0.1 (DNS-rebinding) e comandare il pannello;
  - le POST sono rifiutate se Origin/Sec-Fetch-Site indicano un'altra origine
    (CSRF sulle richieste "semplici" come l'upload multipart);
  - se in Impostazioni è impostato un PIN docente, è richiesto per TUTTE le
    operazioni che modificano qualcosa (con PIN vuoto l'unica barriera resta
    il controllo di loopback);
  - i file del progetto (config.json, sorgenti, .git…) non vengono mai serviti.

Uso:  python src/panel.py        (avvia il pannello e apre il browser)
      python src/panel.py --port 9000
"""
import functools
import gzip
import hmac
import http.server
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

from common import load_config, rotate_log_file, rotate_logs, write_text_atomic  # noqa: E402
from http_safety import (  # noqa: E402
    LOOPBACK_HOSTS, host_allowed, same_origin_post, safe_request_path)
from sources import MAX_BUILD_LINKS, SUPPORTED_EXT, is_url, split_links  # noqa: E402
from start_lesson import (  # noqa: E402
    _player_file_allowed, _RangeHandler, _hub_page, find_port, hub_csp,
    list_lesson_dirs, list_lessons)

CONFIG = load_config()
DEFAULT_PORT = int(CONFIG.get("porta", 8341))
MAX_UPLOAD_MB = int(CONFIG.get("max_upload_mb", 100))  # configurabile
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
# soffitto assoluto sul corpo di una richiesta: `max_upload_mb` arriva a 1000
# dalla UI, e MAX_UPLOAD_BYTES*10 diventava ~10 GB per richiesta (tutto in RAM)
MAX_BODY_BYTES = 512 * 1024 * 1024
UPLOAD_FILES_PER_REQUEST = 10
RUNTIME_PORT = DEFAULT_PORT  # valore reale, utile se find_port sceglie 8342 ecc.
_RESTART_LAN_PENDING = False

# Il pannello importa new_lesson UNA volta: i moduli restano in memoria anche
# se i file cambiano su disco (es. aggiornamenti del codice). Se uno dei file
# della pipeline cambia dopo l'avvio, il codice caricato è "stantio": /api/state
# lo segnala e l'interfaccia mostra l'avviso di riavvio, così una generazione
# non parte mai silenziosamente con il codice vecchio.
_PIPELINE_FILES = ("src/new_lesson.py", Path("tools") / "sources.py",
                   Path("tools") / "common.py", Path("tools") / "player_template.py")


def _pipeline_mtime():
    tot = 0.0
    for rel in _PIPELINE_FILES:
        try:
            tot += (BASE / rel).stat().st_mtime
        except OSError:
            pass
    return tot


_PIPELINE_MTIME_START = _pipeline_mtime()

# ------------------------------------------------------------------ job runner
from tools.jobs import JobManager  # noqa: E402

def _lan_selftest(ip, port):
    """Verifica che l'URL LAN risponda davvero (visto dal PC stesso).

    Non garantisce che il telefono lo raggiunga (quello dipende dal Wi-Fi
    e dal firewall), ma becca subito: server non in ascolto su 0.0.0.0,
    porta sbagliata, IP non locale. Ritorna dict JSON con ok+detail.
    """
    if not ip:
        return {"ok": False, "detail": "nessun IP LAN rilevato"}
    url = f"http://{ip}:{port}/"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "selftest"})
        with urllib.request.urlopen(req, timeout=4) as r:
            body = r.read(2000).decode("utf-8", "replace")
            if r.status == 200 and ("lezioni" in body.lower() or "lesson" in body.lower()
                                    or "<html" in body.lower()):
                return {"ok": True, "detail": f"{url} risponde ✔",
                        "url": url}
            return {"ok": False, "detail": f"{url} risponde ma pagina strana (stato {r.status})",
                    "url": url}
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        if "10013" in msg or "denied" in msg.lower() or "permesso" in msg.lower():
            hint = " — quasi sicuramente il Firewall di Windows blocca Python: consenti Python (reti private) e riprova."
        elif "10049" in msg or "assign" in msg.lower():
            hint = " — questo IP non appartiene più al PC (rete cambiata?): controlla il Wi-Fi."
        elif "refused" in msg.lower() or "10061" in msg:
            hint = " — server non in ascolto su questa interfaccia: riavvia con AVVIA.bat."
        elif "timed out" in msg.lower() or "timeout" in msg.lower():
            hint = " — nessuna risposta: PC e telefono devono stare sulla STESSA Wi-Fi."
        else:
            hint = ""
        return {"ok": False, "detail": f"{url} non risponde ({msg}){hint}", "url": url}


# Cache breve del selftest LAN: /api/lan viene richiamata a ogni apertura del
# pannello, dopo la scelta della lezione e dopo "Aggiorna il player". Senza
# cache ogni chiamata apriva una richiesta HTTP verso il proprio IP LAN con
# timeout 4 s: su una rete che non lo raggiunge il pannello sembrava bloccato.
_SELFTEST_CACHE = {"key": None, "at": 0.0, "res": None}
_SELFTEST_TTL = 12.0


def _lan_selftest_cached(ip, port):
    """`_lan_selftest` con cache di 12 s per (ip, porta)."""
    key = (ip, port)
    now = time.time()
    cache = _SELFTEST_CACHE
    if (cache["res"] is not None and cache["key"] == key
            and now - cache["at"] < _SELFTEST_TTL):
        return cache["res"]
    res = _lan_selftest(ip, port)
    cache.update(key=key, at=now, res=res)
    return res


HISTORY_FILE = BASE / "stato" / "job_history.json"
_HISTORY_FILE_DEFAULT = HISTORY_FILE


def _history_path():
    """Percorso cronologia: segue BASE se HISTORY_FILE non e' stato forzato."""
    if HISTORY_FILE != _HISTORY_FILE_DEFAULT:
        return HISTORY_FILE
    return BASE / "stato" / "job_history.json"

# rate-limit build: max 60 build/ora per IP (rete scolastica / click multipli)
# 20/ora era SOTTO l'uso naturale ("Carica e genera tutto" con 10 file ne fa
# 10) e il dict cresceva senza eviction per ogni IP visto.
_RATE: dict = {}
_RATE_LOCK = threading.Lock()
RATE_MAX = 60
RATE_WINDOW = 3600


def _rate_ok(ip):
    now = time.time()
    with _RATE_LOCK:
        lst = [t for t in _RATE.get(ip, []) if now - t < RATE_WINDOW]
        if len(lst) >= RATE_MAX:
            _RATE[ip] = lst
            return False
        lst.append(now)
        _RATE[ip] = lst
        # eviction: dimentica gli IP la cui finestra è scaduta
        if len(_RATE) > 256:
            for k in [k for k, v in _RATE.items()
                      if not any(now - t < RATE_WINDOW for t in v)]:
                _RATE.pop(k, None)
        return True


# PIN docente: dopo PIN_MAX_FAILS tentativi sbagliati lo stesso indirizzo
# resta fermo per PIN_LOCK_SECS secondi. Senza, un ciclo locale poteva
# provare tutti i PIN a quattro cifre finche' non trovava quello giusto.
_PIN_FAILS: dict = {}
_PIN_LOCK = threading.Lock()
PIN_MAX_FAILS = 5
PIN_LOCK_SECS = 60


def _pin_ip(handler):
    """Indirizzo del client; vuoto se l'handler e' un finto usato dai test."""
    addr = getattr(handler, "client_address", None)
    return addr[0] if addr else ""


def _pin_attesa(ip):
    """Secondi di pausa rimasti per questo indirizzo (0 = libero)."""
    now = time.time()
    with _PIN_LOCK:
        rec = _PIN_FAILS.get(ip)
        if not rec:
            return 0
        _n, until = rec
        if until > now:
            return int(until - now) + 1
        if until:
            _PIN_FAILS.pop(ip, None)
        return 0


def _pin_registra(ip, ok):
    """Registra un tentativo: un PIN giusto azzera i fallimenti."""
    now = time.time()
    with _PIN_LOCK:
        if ok:
            _PIN_FAILS.pop(ip, None)
            return
        n, until = _PIN_FAILS.get(ip, (0, 0.0))
        if until and now >= until:
            n, until = 0, 0.0
        n += 1
        if n >= PIN_MAX_FAILS:
            _PIN_FAILS[ip] = (0, now + PIN_LOCK_SECS)
        else:
            _PIN_FAILS[ip] = (n, 0.0)
        if len(_PIN_FAILS) > 64:
            for k, (_nn, uu) in list(_PIN_FAILS.items()):
                if not uu or uu < now:
                    _PIN_FAILS.pop(k, None)


def _history_append(kind, source, ok, secs):
    """Read-modify-write sotto lock + scrittura atomica.

    Senza lock due job che finiscono insieme perdevano righe; senza
    os.replace un crash a metà lasciava un file troncato.
    """
    try:
        with _HISTORY_LOCK:
            path = _history_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            hist = []
            if path.exists():
                hist = json.loads(path.read_text(encoding="utf-8") or "[]")
            if not isinstance(hist, list):
                hist = []
            hist.append({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind,
                         "source": str(source)[:160], "ok": bool(ok),
                         "secs": round(secs or 0, 1)})
            write_text_atomic(path, json.dumps(hist[-100:], ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        _flog(f"cronologia non salvata: {type(e).__name__}: {str(e)[:160]}")


_HISTORY_LOCK = threading.Lock()


def _history_clear():
    """Svuota la cronologia generazioni (pulsante nel pannello).

    Sotto lo stesso lock di _history_append: un append in corso non deve
    riscrivere la riga appena cancellata (l'ultimo che scrive vince).
    """
    try:
        with _HISTORY_LOCK:
            path = _history_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            write_text_atomic(path, "[]")
    except OSError:
        pass


class _UploadTooBig(Exception):
    """File caricato dal pannello oltre il limite (risponde HTTP 413)."""


# ------------------------------------------------------------------ cache whitelist lezioni
# La whitelist delle lezioni viene valutata a ogni richiesta . Un piccolo TTL evita glob su disco a ogni asset;
# l'invalidazione esplicita (dopo upload/generazione/ri-audio) rende le novità
# subito disponibili senza aspettare la scadenza.
LESSONS_CACHE_TTL = 2.0
_lessons_cache = {"at": 0.0, "names": None, "hub": None, "singles": None}
_LESSONS_CACHE_LOCK = threading.RLock()   # le richieste sono in thread paralleli
_STATE_LOCK = threading.RLock()           # serializza snapshot e sua invalidazione


def _lesson_roots():
    from common import lesson_roots
    return lesson_roots(BASE)


def _single_html_paths():
    out = []
    seen = set()
    for root in _lesson_roots():
        for p in sorted(root.glob("*_singola.html")):
            if p.is_file() and p.name not in seen:
                seen.add(p.name)
                out.append(p)
    return out


def _bump_lessons_cache():
    with _LESSONS_CACHE_LOCK:
        now = time.time()
        if _lessons_cache["names"] is None or now - _lessons_cache["at"] > LESSONS_CACHE_TTL:
            _lessons_cache.update(at=now,
                                  names={l.name for l in list_lessons()},
                                  singles={p.name for p in _single_html_paths()},
                                  hub=None)


def _allowed_lesson_names():
    with _LESSONS_CACHE_LOCK:
        _bump_lessons_cache()
        return set(_lessons_cache["names"] or ())


def _allowed_single_names():
    with _LESSONS_CACHE_LOCK:
        _bump_lessons_cache()
        return set(_lessons_cache["singles"] or ())


def _hub_page_cached():
    with _LESSONS_CACHE_LOCK:
        _bump_lessons_cache()
        if _lessons_cache["hub"] is None:
            _lessons_cache["hub"] = _hub_page()
        return _lessons_cache["hub"]


def _invalidate_lessons_cache():
    with _LESSONS_CACHE_LOCK:
        _lessons_cache["names"] = None
        _lessons_cache["singles"] = None
        _lessons_cache["hub"] = None
        _lessons_cache["at"] = 0.0
    # lo snapshot di /api/state e le info delle lezioni vanno ricalcolati:
    # dopo una generazione cambia il contenuto delle cartelle
    with _STATE_LOCK:
        _STATE_CACHE.update(at=0.0, data=None)
        _LESSON_INFO_CACHE.clear()


_FLOG_MAX_BYTES = 1 * 1024 * 1024
_FLOG_LOCK = threading.Lock()


def _flog(txt):
    """Log persistente su file (diagnosi errori API anche dopo il riavvio).

    Rotazione semplice: se il file supera il tetto, si tiene solo la coda,
    così non cresce senza limite su installazioni di lunga durata. Il lock
    serializza scrittura e rotazione: due errori concorrenti potevano
    troncare il file mentre l'altro ci scriveva sopra, e il nuovo file
    nasceva da uno read_text parziale.
    """
    path = BASE / "logs" / "panel_errors.log"
    with _FLOG_LOCK:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                try:
                    if path.stat().st_size > _FLOG_MAX_BYTES:
                        data = path.read_text(encoding="utf-8", errors="replace")
                        tail = "\n".join(data.splitlines()[-1000:]) + "\n"
                        write_text_atomic(path, tail)
                except OSError:
                    pass
            with open(path, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " | " + str(txt).rstrip() + "\n")
        except OSError as e:
            # se disco pieno, almeno log su stderr
            try:
                print(f"_flog failed: {e}", file=sys.stderr)
            except Exception:
                pass


_JOBS = JobManager(_history_append, _invalidate_lessons_cache, _flog)
LOG = _JOBS.log
JOB = _JOBS.state
LOG_LOCK = LOG.lock


def _log(txt):
    with LOG_LOCK:
        LOG.append(str(txt).rstrip())


def _material_job_pending(source_name):
    """True se lo stesso materiale è già in lavorazione o accodato."""
    return _JOBS.pending_source(source_name)


def start_job(fn, kind, source):
    """Lancia una generazione in background. Se una è in corso, accoda (max 5)."""
    return _JOBS.start(fn, kind, source)


def _verifica_prodotto(out, ok, single):
    """Alza se la build non ha prodotto una lezione, anche se è tornata senza
    eccezioni.

    La build salta (cartella già esistente) restituendo la cartella con
    `ok=False`: il runner la leggeva come job riuscito e il log annunciava
    "✔ JOB COMPLETATO" senza che un solo file fosse stato scritto. Il segnale
    che distingue le due situazioni è `lesson-data.js`, scritto solo a
    fine percorso: senza, la lezione non esiste.
    """
    if single:                       # modalità file unico: la cartella sparisce
        return
    cartella = Path(str(out))
    if cartella.suffix == ".html" or (cartella / "lesson-data.js").is_file():
        return
    nome = cartella.name
    if ok:
        return
    raise RuntimeError(
        f"Nessuna lezione generata: «{nome}» esiste gia'. "
        "Per sostituirla spunta «Rigenera anche le lezioni gia' esistenti» "
        "e riavvia la richiesta.")


def cancel_queue():
    return _JOBS.cancel_queue()


# ------------------------------------------------------------------ helpers
def _local_ips():
    """Tutti gli IPv4 locali (per verificare che l'IP fisso esista davvero)."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                ips.add(ip)
    except Exception:
        pass
    for dest in (("8.8.8.8", 80), ("192.168.0.1", 80)):
        # `with`: prima close() stava DENTRO il try, dopo getsockname(): se
        # connect() o getsockname() sollevava il socket non veniva mai
        # chiuso. Queste funzioni girano ogni 30 s (TTL della cache degli
        # host ammessi), quindi il leak era cumulativo.
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(1.5)
                s.connect(dest)
                ip = s.getsockname()[0]
            if not ip.startswith("127."):
                ips.add(ip)
        except Exception:
            pass
    return ips


def _default_route_ip():
    """IP dell'interfaccia con la route predefinita (= rete che va a internet)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(1.5)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return None


def lan_ip():
    # Rete di classe SENZA internet: l'auto-rilevamento via 8.8.8.8 fallisce,
    # per questo esiste lan_ip_fisso in config (192.168.0.2). A casa però il
    # .0.2 non esiste e il QR punterebbe al vuoto: il fisso vale SOLO se è
    # davvero assegnato a questa macchina.
    # Se il fisso non è attivo, meglio l'IP della route predefinita (quello
    # che il telefono può davvero raggiungere da questa rete).
    # L'IP non cambia più volte al secondo: risultato in cache 30 s, così il
    # refresh del pannello non fa 2 getaddrinfo + 2 socket per ogni poll.
    now = time.time()
    if _LAN_CACHE["ip"] is not None and now - _LAN_CACHE["at"] < 30.0:
        return _LAN_CACHE["ip"]
    # Più thread HTTP possono chiedere l'IP nello stesso momento: il lock
    # evita getaddrinfo e socket doppi e cache scritte a metà.
    with _LAN_LOCK:
        now = time.time()
        if _LAN_CACHE["ip"] is not None and now - _LAN_CACHE["at"] < 30.0:
            return _LAN_CACHE["ip"]
        ip = _lan_ip_uncached()
        _LAN_CACHE.update(at=now, ip=ip, warn=_lan_warning_uncached())
        return ip


_LAN_CACHE = {"at": 0.0, "ip": None, "warn": None}
_LAN_LOCK = threading.Lock()


def _lan_ip_uncached():
    fisso = ""
    try:
        fisso = str(CONFIG.get("lan_ip_fisso") or "").strip()
    except Exception:
        fisso = ""
    if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", fisso or ""):
        try:
            if fisso in _local_ips():
                return fisso
        except Exception:
            pass
        # fisso non attivo su questa macchina: fallback qui sotto
    auto = _default_route_ip()
    if auto:
        return auto
    try:
        for ip in sorted(_local_ips()):
            return ip
    except Exception:
        pass
    return None


def lan_warning():
    """Messaggio se l'IP fisso da config non è attivo (QR a casa)."""
    lan_ip()   # popola la cache
    return _LAN_CACHE["warn"]


def _lan_warning_uncached():
    try:
        fisso = str(CONFIG.get("lan_ip_fisso") or "").strip()
    except Exception:
        return None
    if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", fisso or ""):
        try:
            if fisso not in _local_ips():
                auto = _default_route_ip()
                if auto:
                    return (f"IP fisso {fisso} non attivo su questo PC "
                            f"(sei su un'altra rete: uso {auto}). "
                            f"In classe torna tutto da sé.")
                return (f"IP fisso {fisso} non attivo su questo PC: "
                        f"il QR potrebbe non aprirsi da qui.")
            # fisso attivo MA non è la route predefinita (doppia rete:
            # cavo scuola + Wi-Fi classe): avvisa comunque, perché il
            # telefono sulla rete di tutti i giorni non lo raggiunge.
            auto = _default_route_ip()
            if auto and auto != fisso:
                return (f"Stai usando anche un'altra rete ({auto}): "
                        f"per la classe usa il QR {fisso}, "
                        f"per questa rete usa {auto}.")
        except Exception:
            pass
    return None


def _lesson_for(filename):
    stem = Path(filename).stem
    return f"{re.sub(r'[^A-Za-z0-9_]+', '_', stem).strip('_') or 'Lezione'}_lesson"


# Solo upload: niente più scansione della cartella progetto.
# I materiali generabili sono SOLO quelli caricati dal pannello in questa
# sessione (drag&drop / Sfoglia). I file già presenti su disco non compaiono.
UPLOADED: dict = {}
_UPLOADS_LOCK = threading.Lock()


def _materials():
    with _UPLOADS_LOCK:
        names = sorted(list(UPLOADED.keys()))
    out = []
    for name in names:
        p = BASE / name
        try:
            st = p.stat()          # una sola stat(), non due
        except OSError:
            continue
        out.append({
            "name": name,
            "size": st.st_size,
            "modified": st.st_mtime,
            "lesson": _lesson_for(name),
        })
    return out


def _register_upload(name):
    with _UPLOADS_LOCK:
        UPLOADED[Path(name).name] = {"t": time.time()}


def _deps():
    def have(m):
        # find_spec e NON __import__: chiedere "e' installata?" non deve
        # eseguire la libreria. Con __import__ questo helper costava ~1,5 s
        # (importare i moduli pesa), e _deps sta dentro _state(), quindi il
        # costo ricadeva su ogni snapshot freddo del pannello: all'avvio e a
        # ogni invalidazione della cache (upload, generazione), cioe' proprio
        # quando il docente sta aspettando. find_spec risponde in microsecondi
        # e senza effetti collaterali.
        try:
            return importlib.util.find_spec(m) is not None
        except (ImportError, ValueError):
            # ValueError: il modulo esiste in sys.modules ma ha __spec__ = None
            return False
    def whisper_disponibile():
        """Whisper è disponibile se c'è faster-whisper (pip) OPPURE whisper.cpp.

        Prima si guardava SOLO il modulo `faster_whisper`, quindi su Windows ARM
        il pannello diceva sempre "Whisper ✗": lì faster-whisper non è
        installabile (CTranslate2 non ha wheel win_arm64) e il progetto ripiega
        su whisper.cpp, un binario che pip non vede. Risultato: la trascrizione
        funzionava e il pannello la dava per assente — un falso negativo che
        aveva fatto perdere tempo anche per capire che il materiale audio era
        già supportato. Ora la stessa logica di `check_env.py` e di
        `sources._load_whisper_model`: un backend basta.
        """
        if have("faster_whisper") or have("whisper"):
            return True
        try:
            tools_dir = str(BASE / "tools")
            if tools_dir not in sys.path:
                sys.path.insert(0, tools_dir)
            from whisper_cpp import find_binary
            return find_binary() is not None
        except Exception:
            return False
    def tesseract_disponibile():
        """OCR per le foto con testo: lo stesso binario cercato da sources
        (PATH, poi la posizione standard dell'installer Windows)."""
        if shutil.which("tesseract"):
            return True
        pf = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe"
        return pf.is_file()
    return {
        "python_docx": have("docx"),
            "pypdf": have("pypdf"),
        "youtube_transcript_api": have("youtube_transcript_api"),
        # chiave generica: il pannello non deve sapere quale backend sia in uso,
        # solo se la trascrizione è possibile
        "whisper": whisper_disponibile(),
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ocr_immagini": tesseract_disponibile(),
    }


def _single_files():
    """File HTML unici generati (Nome_singola.html) con dimensione."""
    out = []
    for p in _single_html_paths():
        try:
            out.append({"name": p.name,
                        "stem": p.name.replace("_singola.html", ""),
                        "size": p.stat().st_size,
                        "url": _single_url(p)})
        except OSError:
            continue
    return out


def _single_url(path):
    from common import lesson_url
    return lesson_url(BASE, path)


_LESSON_INFO_CACHE: dict = {}   # name -> (mtime_max, info)
_LESSON_INFO_CACHE_LOCK = threading.Lock()


def _tree_mtime(d):
    """mtime massimo dell'albero della lezione, camminando con os.scandir.

    Stesso valore di `max(p.stat().st_mtime for p in d.rglob("*"))` (contano
    anche le cartelle: la loro mtime cambia quando si aggiunge o toglie un
    file), ma senza creare un oggetto Path per ogni voce: misurato ~0,8 ms
    contro ~9 ms per giro sulle tre lezioni di prova. Lo stamp si ricalcola a
    ogni ricostruzione di /api/state, quindi il risparmio si somma.
    """
    mx = 0.0
    stack = [str(d)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for e in it:
                    try:
                        st = e.stat(follow_symlinks=False)
                        if st.st_mtime > mx:
                            mx = st.st_mtime
                        if stat.S_ISDIR(st.st_mode):
                            stack.append(e.path)
                    except OSError:
                        pass
        except OSError:
            pass
    return mx


def _lesson_path(name):
    from common import resolve_lesson_path
    return resolve_lesson_path(BASE, name)


def _lesson_details(name):
    """Info di una lezione, memoizzate per mtime del pacchetto.

    `lesson_info` fa rglob + stat su ogni file e rilegge e riparsa
    lesson-data.js: con 20 lezioni da ~60 file erano ~1200 stat() e 15
    riparse al minuto, solo perché il pannello fa refresh ogni 4 s.
    """
    d = _lesson_path(name)
    stamp = _tree_mtime(d)
    with _LESSON_INFO_CACHE_LOCK:
        hit = _LESSON_INFO_CACHE.get(name)
        if hit and hit[0] == stamp:
            return hit[1]
    try:
        from tools.lesson_admin import lesson_info
        info = lesson_info(BASE, name)
    except Exception:
        info = {"name": name, "title": name.replace("_lesson", ""),
                "size": 0, "duration": 0, "modified": 0,
                "incompleta": not (d / "lesson-data.js").is_file()}
    from common import lesson_url
    info["url"] = lesson_url(BASE, d)
    with _LESSON_INFO_CACHE_LOCK:
        _LESSON_INFO_CACHE[name] = (stamp, info)
    return info


_STATE_CACHE = {"at": 0.0, "data": None}
_STATE_TTL = 15.0
# Messaggio dell'eventuale riallineamento automatico di player/HTML singoli
# fatto all'avvio: lo stato lo espone e il pannello lo mostra in cima.
_AUTO_UPDATE_NOTE = ""


def aggiorna_all_avvio(base=None, log=None):
    """All'avvio: riallinea player e HTML singoli se sono cambiati.

    Ritorna il messaggio da mostrare in cima al pannello se c'e' stato un
    riallineamento VERO (non "gia' aggiornato" ne' "nessuna lezione"), altrimenti
    stringa vuota. Non solleva mai: l'app deve partire comunque.
    """
    base = Path(base) if base else BASE
    log = log or _log
    try:
        import rigenera_player
        ok, msg = rigenera_player.ensure_updated(base, log=log)
    except Exception as e:  # noqa: BLE001
        try:
            log(f"○ aggiornamento automatico player non riuscito: {e}")
        except Exception:  # noqa: BLE001
            pass
        return ""
    if ok and msg not in ("Player già aggiornato.", "Nessuna lezione da aggiornare."):
        return msg
    return ""


def _state():
    """Snapshot completo del pannello, con cache breve.

    L'interfaccia fa refresh ogni 4 s: senza cache, ogni poll ripagava un
    rglob per lezione, due getaddrinfo per l'IP LAN e le dipendenze. La
    cache viene invalidata esplicitamente a ogni upload/generazione.
    Il lock evita che due poll ravvicinati ricostruiscano lo stesso snapshot
    e che un'invalidazione venga coperta da una build partita prima.
    """
    with _STATE_LOCK:
        now = time.time()
        if (_STATE_CACHE["data"] is not None
                and now - _STATE_CACHE["at"] < _STATE_TTL):
            return _STATE_CACHE["data"]
        # list_lesson_dirs, non list_lessons: una build interrotta lascia la
        # cartella senza lesson-data.js e il docente deve poterla VEDERE (e
        # cancellarla) invece di trovarla sparita. `incompleta` la tiene fuori
        # dagli studenti e dai link "Apri".
        lessons = [_lesson_details(l.name) for l in list_lesson_dirs()]
        try:
            from tools.lesson_admin import list_archived
            archived = list_archived(BASE)
        except Exception:
            archived = []
        lez_dir = BASE / "lezioni"
        data = {
            "materials": _materials(), "lessons": lessons, "archived": archived,
            "singles": _single_files(), "deps": _deps(),
            "lan_ip": lan_ip(), "port": RUNTIME_PORT,
            "lan_bind": os.environ.get("LEZIONI_LAN") == "1",
            "lan_warning": lan_warning(),
            "max_upload_mb": MAX_UPLOAD_MB,
            "pipeline_stantia": _pipeline_mtime() != _PIPELINE_MTIME_START,
            "auto_update": _AUTO_UPDATE_NOTE or None,
            "output_root": len([p for p in BASE.glob("*_lesson") if p.is_dir()]) + len([p for p in BASE.glob("*_singola.html") if p.is_file()]),
            "output_lezioni": (len([p for p in lez_dir.glob("*_lesson") if p.is_dir()]) + len([p for p in lez_dir.glob("*_singola.html") if p.is_file()])) if lez_dir.is_dir() else 0,
            "config": {k: CONFIG.get(k) for k in
                       ("theme", "llm_model", "num_moduli_min", "num_moduli_max",
                        "profilo_durata", "profilo_livello", "profilo_obiettivo",
                        "whisper_model")},
        }
        _STATE_CACHE.update(at=now, data=data)
        return data


def _loopback(handler):
    return handler.client_address[0] in LOOPBACK_HOSTS or \
        handler.client_address[0] == "::ffff:127.0.0.1"


# ------------------------------------------------- anti DNS-rebinding / CSRF
# Gli host ammessi sono gli indirizzi di QUESTA macchina: il pannello è
# raggiungibile in locale e in LAN, mai via un nome di dominio arbitrario.
# Senza questo controllo un sito visitato dal docente può puntare il proprio
# dominio a 127.0.0.1 (DNS-rebinding) e parlare con il pannello come se fosse
# same-origin: il check su client_address passerebbe, perché la connessione
# arriva davvero dal loopback.
_HOSTS_CACHE = {"at": 0.0, "hosts": None}
_HOSTS_TTL = 30.0
_HOSTS_LOCK = threading.Lock()


def _allowed_hosts():
    """Insieme (lowercase, senza porta) degli host che possono servire il
    pannello: loopback + IP locali + IP fisso configurato."""
    now = time.time()
    cached = _HOSTS_CACHE["hosts"]
    if cached is not None and now - _HOSTS_CACHE["at"] < _HOSTS_TTL:
        return cached
    # Una sola ricostruzione alla volta: _local_ips() fa getaddrinfo e socket
    # (fino a 3 s) e più richieste concorrenti la rifacevano in parallelo.
    with _HOSTS_LOCK:
        now = time.time()
        cached = _HOSTS_CACHE["hosts"]
        if cached is not None and now - _HOSTS_CACHE["at"] < _HOSTS_TTL:
            return cached
        hosts = {"localhost", "127.0.0.1", "::1", "[::1]"}
        try:
            fisso = str(CONFIG.get("lan_ip_fisso") or "").strip()
            if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", fisso):
                hosts.add(fisso)
        except Exception:
            pass
        for ip in _local_ips():
            hosts.add(ip)
        # snapshot iniziale sempre incluso: se la rete salta, gli host già noti
        # restano ammessi e il docente non rimane fuori dal pannello
        hosts |= (cached or set())
        _HOSTS_CACHE.update(at=now, hosts=hosts)
        return hosts


def _host_ok(handler):
    return host_allowed(handler.headers.get("Host"), _allowed_hosts(), RUNTIME_PORT)


# ------------------------------------------------------------------ handler
@functools.lru_cache(maxsize=8)
def _gz_doc(body):
    """Byte gzip di un documento HTML, riusati finche' il testo non cambia.

    Il documento del pannello e' identico a ogni caricamento: ricomprimerlo
    a ogni richiesta (120 KB di HTML, CSS e JS) era lavoro ripetuto a vuoto.
    La chiave e' il contenuto, quindi HTML/CSS/JS cambiati non riusano byte
    vecchi. Ritorna None se il gzip non conviene (testo gia' piccolo).
    """
    compresso = gzip.compress(body, 6, mtime=0)
    return compresso if len(compresso) < len(body) else None


def redact_sensitive_text(s):
    import re, os, platform as _platform
    s = str(s or "")
    # Bearer PRIMA del pattern chiave=valore: altrimenti "token=Bearer XYZ"
    # consuma la parola "Bearer" e lascia XYZ scoperto nel report redatto.
    s = re.sub(r'(?i)\bBearer\s+[A-Za-z0-9._\-]+', 'Bearer <redatto>', s)
    s = re.sub(r'(?i)(api[_-]?key|token|secret|password|authorization|bearer)\s*[:=]\s*([^\s,"\']+)', r'\1=<redatto>', s)
    s = re.sub(r'sk-[A-Za-z0-9_\-]{10,}', 'sk-<redatto>', s)
    s = re.sub(r'AIza[A-Za-z0-9_\-]{10,}', 'AIza<redatto>', s)
    s = re.sub(r'nvapi-[A-Za-z0-9_\-]{6,}', 'nvapi-<redatto>', s)
    home = os.path.expanduser("~")
    if home and len(home) > 3:
        s = s.replace(home, "<HOME>")
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    if user and len(user) > 2:
        s = s.replace(user, "<user>")
    host = _platform.node() or ""
    if host and len(host) > 2:
        s = s.replace(host, "<host>")
    return s

def _maintenance_audit(action, detail):
    try:
        import json as _j, datetime as _dt
        rotate_log_file(BASE / "logs" / "maintenance_audit.log")
        (BASE / "logs").mkdir(exist_ok=True)
        rec = {"ts": _dt.datetime.now().isoformat(timespec="seconds"), "action": action}
        if isinstance(detail, dict):
            for k in ("ok","deleted","restored","removed_batches","moved","errors","batch","only","on_conflict","removed_bytes"):
                if k in detail:
                    v = detail[k]
                    rec[k] = len(v) if isinstance(v, list) else v
        with (BASE / "logs" / "maintenance_audit.log").open("a", encoding="utf-8") as f:
            f.write(_j.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass
class PanelHandler(_RangeHandler):
    """Serve: pannello + API (solo localhost) + lezioni (tutti, whitelist)."""

    # -- API ------------------------------------------------------------------
    def _api(self, path, query):
        """Instrada le GET usando il registro in tools/panel_routes.py.

        Prima era una catena di 16 `if path == "/api/..."`: ogni rotta era
        definita in un punto solo ma la lista viveva incastrata nel codice, e il
        path compariva sia qui sia in do_POST. Il registro è ora l'unica
        fonte di verità e la guardia (solo localhost) è dichiarata per rotta.
        """
        from tools import panel_routes

        rotta = panel_routes.lookup("GET", path)
        if rotta is None:
            self.send_error(404, "API sconosciuta")
            return
        if not _loopback(self):
            self._reject(403, "API riservate a localhost")
            return
        if not self._origin_ok():
            # Stessa difesa del POST, estesa alla lettura: una GET "semplice"
            # cross-site (img, fetch no-cors) non fa preflight e il browser la
            # esegue lo stesso. Le API sono solo locali, ma /api/export_single
            # scrive un file e non deve poter essere innescata da un sito.
            self._reject(403, "Origine non consentita.")
            return
        if rotta.rate_limit and not _rate_ok(self.client_address[0]):
            # Le GET di generazione (retrocompatibili) consumano lo stesso
            # freno anti-abusi delle POST: una raffica di /api/build non deve
            # poter accodare lavoro senza limite aggirando il controllo POST.
            self._json({"started": False,
                        "reason": "Troppe richieste: riprova tra un po'."}, 429)
            return
        try:
            getattr(self, "_api_" + rotta.method)(query)
        except Exception as e:  # noqa: BLE001
            # Le stesse rotte esistono anche in POST, dove _post_api converte
            # le eccezioni in un JSON d'errore. Qui mancava: una GET malformata
            # (es. /api/build senza corpo) alzava ValueError dentro il gestore
            # e il server chiudeva la connessione senza risposta (client:
            # RemoteDisconnected). Ora torna un 400 JSON come per le POST.
            self._json({"ok": False, "error": str(e)}, 400)

    # -- implementazioni delle rotte GET (una per rotta del registro) ----------
    def _api_stato(self, query):
        return self._json(_state())

    def _api_build(self, query):
        return self._start(self._parse_build())

    def _api_export_single(self, query):
        return self._export_single(query)

    def _api_progresso(self, query):
        return self._progress()

    def _api_history(self, query):
        return self._history()

    def _api_qr(self, query):
        return self._qr(query)

    def _api_diagnostica(self, query):
        from tools.netdiag import diagnose
        return self._json(diagnose(RUNTIME_PORT))

    _DIAG_RAPIDA_CACHE: dict[str, dict] = {}

    def _api_diagnostica_rapida(self, query):
        now = time.time()
        raw_skip = (query or {}).get("skip_check_env")
        if isinstance(raw_skip, list): raw_skip = raw_skip[0] if raw_skip else ""
        skip_check = str(raw_skip or "").lower() in ("1", "true", "yes")
        cache = PanelHandler._DIAG_RAPIDA_CACHE
        cache_key = "no_check" if skip_check else "full"
        cdata = cache.get(cache_key)
        if cdata and now - cdata.get("at", 0.0) < 30:
            data = dict(cdata["data"])
            data["cached"] = True
            data["cache_age_s"] = max(0, int(now - cdata["at"]))
            return self._json(data)
        t0 = time.time()
        out = {"ok": True, "cached": False, "skip_check_env": skip_check}
        try:
            from tools.netdiag import diagnose
            out["net"] = diagnose(RUNTIME_PORT)
        except Exception as e:  # noqa: BLE001
            out["net"] = {"error": str(e)[:120]}
        try:
            import new_lesson
            out["llm"] = new_lesson.llm_probe_status()
        except Exception as e:  # noqa: BLE001
            out["llm"] = {"error": str(e)[:120]}
        if skip_check:
            out["check_env"] = {"skipped": True}
        else:
            try:
                import subprocess, sys as _sys
                timeout_s = int(CONFIG.get("diag_check_timeout", 20))
                timeout_s = max(5, min(timeout_s, 60))
                r = subprocess.run([_sys.executable, str(BASE / "src" / "check_env.py"), "--allow-no-llm"],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout_s, cwd=str(BASE))
                out["check_env"] = {"exit_code": r.returncode, "output_tail": redact_sensitive_text((r.stdout or "")[-1200:])[-1600:]}
            except Exception as e:  # noqa: BLE001
                out["check_env"] = {"error": str(e)[:120]}
        lez_dir = BASE / "lezioni"
        out["output"] = {
            "root_lessons": len([p for p in BASE.glob("*_lesson") if p.is_dir()]),
            "root_singles": len([p for p in BASE.glob("*_singola.html") if p.is_file()]),
            "lezioni_lessons": len([p for p in lez_dir.glob("*_lesson") if p.is_dir()]) if lez_dir.is_dir() else 0,
            "lezioni_singles": len([p for p in lez_dir.glob("*_singola.html") if p.is_file()]) if lez_dir.is_dir() else 0,
        }
        try:
            from tools.cleanup import space_summary
            out["space"] = space_summary(BASE)
        except Exception as e:  # noqa: BLE001
            out["space"] = {"error": str(e)[:120]}
        out["output_root"] = out["output"]["root_lessons"] + out["output"]["root_singles"]
        out["output_lezioni"] = out["output"]["lezioni_lessons"] + out["output"]["lezioni_singles"]
        out["duration_ms"] = int((time.time() - t0) * 1000)
        cache[cache_key] = {"at": now, "data": dict(out)}
        return self._json(out)

    def _api_llm_status(self, query):
        try:
            import new_lesson
            st = new_lesson.llm_probe_status()
        except Exception as e:  # noqa: BLE001
            st = {"error": f"{type(e).__name__}: {str(e)[:120]}"}
        return self._json(st)

    def _api_llm_models(self, query):
        try:
            import new_lesson
            models = new_lesson.available_llm_models()
            return self._json({"ok": True, "models": models, "configured": new_lesson.LLM_MODEL or "comboact"})
        except Exception as e:  # noqa: BLE001
            return self._json({"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}", "models": []})

    def _api_llm_cache(self, query):
        try:
            import new_lesson
            return self._json({"ok": True, **new_lesson.llm_cache_stats()})
        except Exception as e:  # noqa: BLE001
            return self._json({"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"})

    def _api_backups(self, query):
        try:
            from tools import backup
            return self._json({"ok": True, "backups": backup.list_backups(BASE)})
        except Exception as e:  # noqa: BLE001
            return self._json({"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"})

    def _api_prompt_preview(self, query):
        """Stima prompt, token, chiamate e tempo senza chiamare l'LLM."""
        from common import normalize_profilo
        import new_lesson
        q = query or {}

        def _one(name):
            v = q.get(name)
            if isinstance(v, list):
                v = v[0] if v else ""
            return "" if v is None else str(v)

        prof = {k: _one(k) for k in ("durata", "livello", "obiettivo")}
        profilo = normalize_profilo({k: v for k, v in prof.items() if v})
        topic = _one("topic").strip()[:2000]
        text = _one("text").strip()
        source = _one("source").strip()
        try:
            if topic:
                if len(topic) < 10:
                    return self._json({"ok": False, "error": "Descrizione troppo breve (min 10 caratteri)."}, 400)
                titolo = topic.split("\n")[0].strip()[:70]
                ext = {"title": titolo, "sections": [{"heading": titolo, "paras": [topic]}]}
                stats = new_lesson.anteprima_prompt(ext, profilo=profilo, espandi_argomento=True)
            elif text:
                if len(text) < 50:
                    return self._json({"ok": False, "error": "Testo troppo corto (min 50 caratteri)."}, 400)
                from sources import extract_text_raw
                ext = extract_text_raw(text, title=_one("title") or "Materiale incollato")
                stats = new_lesson.anteprima_prompt(ext, profilo=profilo)
            elif source:
                if is_url(source):
                    return self._json({"ok": False, "error": "Anteprima non disponibile per i link: il contenuto si scarica solo durante la generazione."})
                name = Path(urllib.parse.unquote(source)).name
                p = (BASE / name).resolve()
                if p.parent != BASE or not p.is_file() or p.suffix.lower() not in SUPPORTED_EXT:
                    return self._json({"ok": False, "error": f"Materiale non valido: {source}"}, 400)
                from sources import extract_source
                ext = extract_source(str(p))
                stats = new_lesson.anteprima_prompt(ext, profilo=profilo)
            else:
                return self._json({"ok": False, "error": "Indica un testo, un argomento o un materiale da analizzare."}, 400)
            return self._json({"ok": True, **stats})
        except Exception as e:  # noqa: BLE001
            return self._json({"ok": False, "error": f"Anteprima non disponibile: {type(e).__name__}: {str(e)[:120]}"})

    _LLM_PROBE_JOB = {"running": False, "result": None, "error": None, "started_at": None, "finished_at": None}
    _LLM_PROBE_LOCK = threading.Lock()
    _LLM_PROBE_LAST = 0.0

    def _api_llm_probe(self, query):
        with PanelHandler._LLM_PROBE_LOCK:
            return self._json(dict(PanelHandler._LLM_PROBE_JOB))

    def _audit_llm(self, action, detail=""):
        try:
            p = BASE / "logs" / "llm_audit.log"
            p.parent.mkdir(parents=True, exist_ok=True)
            try:
                max_kb = int(CONFIG.get("llm_audit_max_kb", 256))
            except Exception:
                max_kb = 256
            max_kb = max(32, min(max_kb, 2048))
            if p.exists() and p.stat().st_size > max_kb * 1024:
                try:
                    data = p.read_bytes()[-(max_kb * 1024 // 2):]
                    # taglia a inizio riga: una riga a meta' diventa illeggibile
                    a_capo = data.find(b"\n")
                    if a_capo != -1:
                        data = data[a_capo + 1:]
                    write_text_atomic(p, data.decode("utf-8", "replace"))
                except Exception:
                    pass
            line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{action}\t{str(detail)[:200]}\n"
            with p.open("a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass

    def _post_llm_cache_clear(self):
        self._drain_body()
        try:
            import new_lesson
            res = new_lesson.llm_cache_clear()
            self._audit_llm("cache_clear", f"removed={res.get('removed', 0)}")
            return self._json({"ok": True, **res})
        except Exception as e:  # noqa: BLE001
            return self._json({"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"})

    def _post_restore_backup(self):
        try:
            data = self._read_json_body()
        except Exception as e:  # noqa: BLE001
            return self._json({"ok": False, "error": str(e)}, 400)
        from tools import backup
        try:
            res = backup.restore_backup(BASE, data.get("backup"))
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        except Exception as e:  # noqa: BLE001
            return self._json({"ok": False, "error": f"Ripristino non riuscito: {type(e).__name__}: {str(e)[:120]}"}, 500)
        _invalidate_lessons_cache()
        _log(f"✔ backup ripristinato: {res['name']} (da {res['from']})")
        self._json(res)

    _LLM_CLEAR_LAST = 0.0
    def _post_llm_history_clear(self):
        self._drain_body()
        now = time.time()
        if now - PanelHandler._LLM_CLEAR_LAST < 5:
            return self._json({"ok": False, "error": "Attendi qualche secondo."}, 429)
        PanelHandler._LLM_CLEAR_LAST = now
        try:
            import new_lesson
            with new_lesson._LLM_VERIFIED_LOCK:
                new_lesson._LLM_METRICS["history"] = []
            try:
                p = new_lesson._llm_history_path()
                if p.exists():
                    p.unlink()
            except Exception:
                pass
            self._audit_llm("history_clear", "manual")
            return self._json({"ok": True})
        except Exception as e:  # noqa: BLE001
            return self._json({"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"})

    def _post_llm_probe(self):
        def run():
            try:
                import new_lesson
                res = new_lesson.probe_llm_candidates(force=True)
                with PanelHandler._LLM_PROBE_LOCK:
                    PanelHandler._LLM_PROBE_JOB.update({"running": False, "result": res, "error": None, "finished_at": time.time()})
                self._audit_llm("probe_done", f"active={res.get('active')}")
            except Exception as e:  # noqa: BLE001
                with PanelHandler._LLM_PROBE_LOCK:
                    PanelHandler._LLM_PROBE_JOB.update({"running": False, "error": f"{type(e).__name__}: {str(e)[:160]}", "finished_at": time.time()})
                self._audit_llm("probe_error", type(e).__name__)
        with PanelHandler._LLM_PROBE_LOCK:
            now = time.time()
            if PanelHandler._LLM_PROBE_JOB.get("running"):
                return self._json({"ok": True, "started": False, **dict(PanelHandler._LLM_PROBE_JOB)})
            if now - PanelHandler._LLM_PROBE_LAST < 10:
                return self._json({"ok": False, "error": "Attendi qualche secondo prima di riprovare il probe."}, 429)
            PanelHandler._LLM_PROBE_LAST = now
            PanelHandler._LLM_PROBE_JOB.update({"running": True, "result": None, "error": None, "started_at": now, "finished_at": None})
        self._audit_llm("probe_start", "manual")
        threading.Thread(target=run, daemon=True, name="llm-probe").start()
        with PanelHandler._LLM_PROBE_LOCK:
            return self._json({"ok": True, "started": True, **dict(PanelHandler._LLM_PROBE_JOB)})

    def _post_llm_config(self):
        try:
            data = self._read_json_body()
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        model = str(data.get("llm_model") or "").strip()
        ttl = data.get("llm_verify_ttl")
        pto = data.get("llm_probe_timeout", 12)
        budget = data.get("llm_probe_budget_s", CONFIG.get("llm_probe_budget_s", 45))
        hmax = data.get("llm_history_max_kb", CONFIG.get("llm_history_max_kb", 256))
        amax = data.get("llm_audit_max_kb", CONFIG.get("llm_audit_max_kb", 256))
        if not model:
            return self._json({"ok": False, "error": "Modello LLM mancante."})
        try:
            ttl_n = int(ttl)
        except Exception:
            return self._json({"ok": False, "error": "TTL probe non valido."})
        if ttl_n < 30 or ttl_n > 3600:
            return self._json({"ok": False, "error": "TTL probe deve essere tra 30 e 3600 secondi."})
        try:
            pto_n = int(pto)
        except Exception:
            pto_n = 12
        if pto_n < 3 or pto_n > 30:
            return self._json({"ok": False, "error": "Timeout probe deve essere tra 3 e 30 secondi."})
        try:
            budget_n = int(budget)
        except Exception:
            budget_n = 45
        if budget_n < 10 or budget_n > 120:
            return self._json({"ok": False, "error": "Budget probe deve essere tra 10 e 120 secondi."})
        try:
            hmax_n = int(hmax)
        except Exception:
            hmax_n = 256
        try:
            amax_n = int(amax)
        except Exception:
            amax_n = 256
        if hmax_n < 32 or hmax_n > 2048 or amax_n < 32 or amax_n > 2048:
            return self._json({"ok": False, "error": "Limite log deve essere tra 32 e 2048 KB."})
        try:
            from tools.panel_settings import update_public
            import new_lesson
            values = update_public({"llm_model": model, "llm_verify_ttl": ttl_n, "llm_probe_timeout": pto_n, "llm_probe_budget_s": budget_n, "llm_history_max_kb": hmax_n, "llm_audit_max_kb": amax_n})
            # aggiorna runtime
            new_lesson.LLM_MODEL = model
            new_lesson.CONFIG["llm_model"] = model
            new_lesson._LLM_VERIFY_TTL = ttl_n
            new_lesson.CONFIG["llm_verify_ttl"] = ttl_n
            new_lesson.CONFIG["llm_probe_timeout"] = pto_n
            new_lesson.CONFIG["llm_probe_budget_s"] = budget_n
            new_lesson.CONFIG["llm_history_max_kb"] = hmax_n
            new_lesson.CONFIG["llm_audit_max_kb"] = amax_n
            CONFIG["llm_probe_budget_s"] = budget_n
            CONFIG["llm_history_max_kb"] = hmax_n
            CONFIG["llm_audit_max_kb"] = amax_n
            with new_lesson._LLM_VERIFIED_LOCK:
                new_lesson._LLM_VERIFIED.update({"at": 0.0, "models": [], "active": None, "error": None})
            warning = None
            probe_used = None
            if not os.environ.get("MINDSMITH_LLM_NO_PROBE"):
                try:
                    # Verifica diretta del modello scelto: niente /v1/models
                    # (circa 3 s inutili) e timeout del probe configurato.
                    ok_probe, detail = new_lesson.probe_llm_model_detail(model)
                    if ok_probe:
                        now_v = time.time()
                        with new_lesson._LLM_VERIFIED_LOCK:
                            new_lesson._LLM_VERIFIED.update({"at": now_v, "models": [model], "active": model, "error": None})
                        if isinstance(detail, dict):
                            probe_used = detail.get("used")
                    else:
                        with new_lesson._LLM_VERIFIED_LOCK:
                            new_lesson._LLM_VERIFIED.update({"at": 0.0, "models": [], "active": None, "error": None})
                        warning = f"Probe fallito per '{model}': {detail.get('error') or 'nessuna risposta'}"
                except Exception as _e:  # noqa: BLE001
                    warning = f"Verifica modello non completata: {type(_e).__name__}"
            res = {"ok": True, "llm_model": values.get("llm_model", model), "llm_verify_ttl": values.get("llm_verify_ttl", ttl_n), "llm_probe_timeout": values.get("llm_probe_timeout", pto_n), "llm_probe_budget_s": values.get("llm_probe_budget_s", budget_n), "llm_history_max_kb": values.get("llm_history_max_kb", hmax_n), "llm_audit_max_kb": values.get("llm_audit_max_kb", amax_n)}
            if probe_used:
                res["used_model"] = probe_used
            if warning:
                res["warning"] = warning
            self._audit_llm("config_save", f"model={model} ttl={ttl_n} timeout={pto_n} warning={'yes' if warning else 'no'}")
            return self._json(res)
        except Exception as e:  # noqa: BLE001
            return self._json({"ok": False, "error": f"{type(e).__name__}: {str(e)[:160]}"})

    def _api_diagnostic_report(self, query):
        raw_mode = (query or {}).get("mode")
        if isinstance(raw_mode, list): raw_mode = raw_mode[0] if raw_mode else ""
        mode = str(raw_mode or "tech").lower()
        return self._diagnostic_report_download(include_logs=(mode == "full"))

    def _api_cleanup_preview(self, query):
        """Elenca file temporanei/rigenerabili: SOLO anteprima, nessuna cancellazione."""
        from tools import cleanup
        only = ((query or {}).get("only") or [""])[0]
        items = cleanup.scan(BASE, only=only)
        summary = cleanup.summarize(items)
        note = "Solo anteprima: nessun file è stato spostato. "
        if only == "cache":
            note += "Filtro attivo: solo cache."
        else:
            note += "Gli archivi sono mostrati ma non vengono toccati da 'Esegui pulizia'."
        return self._json({"ok": True, **summary,
                           "items": items,
                           "output": cleanup.output_summary(BASE),
                           "undo_available": cleanup.trash_info(BASE),
                           "only": only or "",
                           "note": note})

    def _api_logs_download(self, query):
        tipo = str((query or {}).get("tipo") or "tutto").lower()
        return self._logs_download(tipo=tipo)

    def _api_lesson_data(self, query):
        return self._lesson_data(query)

    def _api_settings(self, query):
        from tools.panel_settings import public_config
        return self._json({"settings": public_config(),
                           "runtime_port": RUNTIME_PORT})

    def _api_search(self, query):
        q = (query.get("q") or [""])[0]
        from tools.lesson_search import search_lessons
        return self._json(search_lessons(BASE, q))

    def _api_trash_batches(self, query):
        from tools import cleanup
        batches = cleanup.list_trash_batches(BASE)
        return self._json({"ok": True, "batches": batches,
                           "undo_available": cleanup.trash_info(BASE)})

    def _api_trash_detail(self, query):
        from tools import cleanup
        batch = (query.get("batch") or [""])[0]
        limit = (query.get("limit") or [""])[0]
        only = (query.get("only") or [""])[0]
        res = cleanup.trash_batch_detail(BASE, batch, limit=limit or None, only=only or None)
        return self._json(res, 200 if res.get("ok") else 400)

    def _api_trash_undo_preview(self, query):
        from tools import cleanup
        batch = (query.get("batch") or [""])[0] or None
        res = cleanup.preview_undo(BASE, batch=batch)
        return self._json(res, 200 if res.get("ok") else 400)

    def _api_space_summary(self, query):
        from tools import cleanup
        return self._json(cleanup.space_summary(BASE))

    def _api_maintenance_status(self, query):
        from tools import cleanup
        space = cleanup.space_summary(BASE)
        batches = cleanup.list_trash_batches(BASE)
        candidates = []
        for p in sorted(BASE.glob("*_export.zip")):
            candidates.append(p.name)
        for name in ("report_classe.csv", "report_classe.html"):
            pp = BASE / name
            if pp.exists():
                candidates.append(pp.name)
        ab = BASE / "archivio_backup"
        if ab.exists():
            candidates.append(ab.name)
        warn_batches = int(CONFIG.get("trash_warn_batches", 10) or 10)
        warn_mb = int(CONFIG.get("trash_warn_mb", 200) or 200)
        trash_info = cleanup.trash_info(BASE) or {}
        total_bytes = int((trash_info.get("total_bytes") or 0))
        total_batches = int((trash_info.get("batches") or len(batches) or 0))
        warning = total_bytes > warn_mb * 1024 * 1024 or total_batches > warn_batches
        return self._json({
            "ok": True,
            "space": space,
            "trash": {"batches": batches, "undo_available": cleanup.trash_info(BASE),
                      "total_bytes": total_bytes, "total_batches": total_batches,
                      "warn_batches": warn_batches, "warn_mb": warn_mb, "warning": warning},
            "archives": {"count": len(candidates), "items": candidates},
        })

    def _api_archive_preview(self, query):
        """Anteprima export/report/archivi spostabili: nessuna modifica."""
        candidates = []
        for p in sorted(BASE.glob("*_export.zip")):
            candidates.append(p)
        for name in ("report_classe.csv", "report_classe.html"):
            p = BASE / name
            if p.exists():
                candidates.append(p)
        p = BASE / "archivio_backup"
        if p.exists():
            candidates.append(p)
        dest = BASE / "archivio_lezioni"
        items = []
        total = 0
        conflicts = 0
        for src in candidates:
            try:
                size = src.stat().st_size if src.is_file() else sum(f.stat().st_size for f in src.rglob("*") if f.is_file())
            except OSError:
                size = None
            if size:
                total += size
            target = dest / src.name
            conflict = target.exists()
            if conflict:
                conflicts += 1
            items.append({"path": src.name, "size": size,
                          "conflict": conflict,
                          "conflict_reason": "destinazione già esistente" if conflict else ""})
        return self._json({"ok": True, "count": len(items), "total_bytes": total,
                           "conflicts": conflicts,
                           "items": items, "dest": "archivio_lezioni",
                           "note": "Solo anteprima: nessun file sarà spostato."})

    def _api_log(self, query):
        s = _JOBS.snapshot()          # copia coerente sotto lock
        started = s.get("started_at")
        elapsed = (time.time() - started) if started and s.get("running") else None
        try:
            cur = int((query.get("from", ["-1"])[0] or "-1"))
        except (TypeError, ValueError):
            cur = -1
        lines, total, truncated = LOG.since(cur)
        return self._json({"running": s["running"], "kind": s["kind"],
                           "source": s["source"], "error": s["error"],
                           "done_at": s["done_at"], "ok": s["ok"],
                           "elapsed": round(elapsed, 1) if elapsed else None,
                           "queued": len(s["queue"]),
                           "queue": s["queue"],
                           "cursor": total, "truncated": truncated,
                           "lines": lines})

    def _api_lan(self, query):
        ip = lan_ip()
        lan_bind = os.environ.get("LEZIONI_LAN") == "1"
        try:
            from tools.shared_lesson import get_shared
            shared = get_shared(BASE)
        except Exception:
            shared = ""
        base = f"http://{ip}:{RUNTIME_PORT}" if ip else ""
        lesson_url = None
        if base and shared:
            try:
                from common import lesson_url as rel_lesson_url, resolve_lesson_path
                lesson_url = base + rel_lesson_url(BASE, resolve_lesson_path(BASE, shared))
            except Exception:
                lesson_url = None
        hub_url = f"{base}/" if base else None
        # URL da mostrare nel QR: solo quando il server e' davvero raggiungibile in LAN.
        # Se LAN non e' attiva il server ascolta solo su 127.0.0.1: mostrare il QR
        # con l'IP LAN darebbe un indirizzo "pronto" ma non raggiungibile dal telefono.
        ready = bool(lan_bind and ip)
        # Lezione selezionata obbligatoria: senza selezione non mostriamo un QR "pronto".
        public_url = lesson_url if (ready and shared) else None
        selftest = _lan_selftest_cached(ip, RUNTIME_PORT) if (ready and ip) else None
        firewall_hint = None
        if ready and selftest and not selftest.get("ok"):
            detail = str(selftest.get("detail") or "")
            if "Firewall" in detail or "10013" in detail or "timed out" in detail.lower():
                firewall_hint = (
                    "Controlla anche: Wi-Fi impostata come rete PRIVATA su questo PC "
                    "e Firewall di Windows che consente Python sulle reti private.")
        return self._json({
            "lan_bind": lan_bind,
            "lan_ip": ip,
            "port": RUNTIME_PORT,
            "url": public_url,
            "hub_url": hub_url,
            "lesson_url": lesson_url,
            "shared": shared,
            "ready": ready,
            "warning": lan_warning(),
            "selftest": selftest,
            "firewall_hint": firewall_hint,
            "restart_cmd": "AVVIA.bat (rete di classe)" if not lan_bind else None,
        })

    def _teacher_allowed(self):
        expected = str(CONFIG.get("pin_docente") or "").strip()
        if not expected:
            return True
        ip = _pin_ip(self)
        if _pin_attesa(ip):
            return False
        ok = hmac.compare_digest(
            expected, str(self.headers.get("X-Teacher-Pin") or "").strip())
        _pin_registra(ip, ok)
        return ok

    def _genera_e_verifica(self, src, force, bozza, single, profilo,
                           text=None, title=None, topic=None):
        """Genera e SOLO allora riesce.

        `build_from_source` restituisce `(None, False)` quando il lock
        anti-concorrenza e' occupato: prima la lambda del pannello scartava quel
        risultato, il runner metteva `ok=True` e il pannello annunciava
        "JOB COMPLETATO" scrivendo in cronologia un successo per una lezione
        che non era stata generata. Il runner deve vedere l'eccezione.

        Stessa cosa quando la build SALTA (lezione gia' esistente): restituiva
        la cartella con `ok=False` e il log diceva "JOB COMPLETATO" senza che
        nulla fosse stato scritto. Meglio un errore esplicito e azionabile.
        """
        import new_lesson
        if topic is not None:
            out, ok = new_lesson.build_from_topic(topic, force=force,
                                                  bozza=bozza, single=single,
                                                  profilo=profilo)
        elif text is not None:
            out, ok = new_lesson.build_from_text(text, title=title, force=force,
                                                  bozza=bozza, single=single,
                                                  profilo=profilo)
        else:
            out, ok = new_lesson.build_from_source(src, force=force, bozza=bozza,
                                                   single=single, profilo=profilo)
        if out is None:
            raise RuntimeError(
                "Generazione saltata: un'altra generazione e' gia' in corso. "
                "Riprova fra poco.")
        _verifica_prodotto(out, ok, single)
        return out, ok

    def _require_teacher(self):
        if self._teacher_allowed():
            return True
        if _pin_attesa(_pin_ip(self)):
            self._json({"ok": False, "error": "Troppi tentativi PIN: riprova tra poco."}, 429)
        else:
            self._json({"ok": False, "error": "PIN docente non valido."}, 403)
        return False

    def _json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            # client disconnesso durante la risposta: nessun danno, ma va chiusa.
            self.close_connection = True

    def _content_length(self):
        """Content-Length dichiarato, validato (0 se assente).

        `int()` senza controlli accettava -1: `rfile.read(-1)` legge fino
        alla chiusura della socket, quindi con keep-alive la richiesta
        restava appesa per sempre e occupava un thread del server. Anche
        due Content-Length discordanti sono un errore: rendono ambiguo il
        confine del corpo. In entrambi i casi la connessione va chiusa,
        altrimenti i byte successivi verrebbero letti come una nuova
        richiesta.
        """
        valori = self.headers.get_all("Content-Length") or []
        if not valori:
            return 0
        unici = {v.strip() for v in valori}
        if len(unici) != 1:
            self.close_connection = True
            raise ValueError("Content-Length ambiguo")
        raw = unici.pop()
        # [0-9] e non str.isdigit(): isdigit accetta anche cifre Unicode
        # (es. "²") che int() poi rifiuta con un errore non gestito.
        if not re.fullmatch(r"[0-9]+", raw):
            self.close_connection = True
            raise ValueError("Content-Length non valido")
        return int(raw)

    def _reject(self, status, reason):
        """Rifiuta la richiesta svuotando prima il body: se il corpo resta
        nel buffer della connessione keep-alive, la richiesta successiva su
        quella socket legge spazzatura e la sessione HTTP si corrompe."""
        try:
            length = self._content_length()
            if 0 < length <= 8 * 1024 * 1024:
                self.rfile.read(length)
        except Exception:  # noqa: BLE001
            pass
        self.close_connection = True
        self._json({"ok": False, "error": reason}, status)

    def _origin_ok(self):
        # oltre all'host si verifica la PORTA: un'altra porta di localhost e'
        # un'origine diversa e non deve passare come same-origin
        return same_origin_post(self.headers, _allowed_hosts(), RUNTIME_PORT)

    def _drain_body(self):
        """Consuma il corpo di una POST che non lo usa.

        Su Windows chiudere una socket con byte non letti manda un RST: il
        client puo' ricevere ConnectionAborted anche dopo la risposta.
        """
        try:
            length = self._content_length()
        except ValueError:
            return
        if 0 < length <= 8 * 1024 * 1024:
            try:
                self.rfile.read(length)
            except OSError:
                pass
        elif length > 8 * 1024 * 1024:
            self.close_connection = True

    def _read_json_body(self):
        length = self._content_length()
        if length > 2 * 1024 * 1024:
            # il corpo resta nella socket: chiuderla evita che i byte
            # successivi vengano letti come una nuova richiesta keep-alive.
            self.close_connection = True
            raise ValueError("Corpo troppo grande")
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("Corpo JSON non valido.")
        return data

    def _qr(self, query):
        """QR locale: funziona anche senza internet, a differenza dei servizi esterni."""
        text = (query.get("url", [""])[0] or "").strip()
        if not re.fullmatch(r"https?://[^\s]{1,500}", text):
            self._json({"error": "Indirizzo URL non valido"}, 400)
            return
        try:
            scale = int((query.get("scale", ["6"])[0] or "6"))
            scale = max(4, min(12, scale))
        except Exception:
            scale = 6
        try:
            from tools.qr import qr_png_bytes
            body = qr_png_bytes(text, scale=scale, border=4)
        except Exception as e:  # noqa: BLE001
            self._json({"error": f"QR non creato: {e}"}, 500)
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "no-cache, no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            self.close_connection = True


    def _diagnostic_report_download(self, include_logs=False):
        import platform, subprocess, datetime
        def _redact(s):
            return redact_sensitive_text(s)
        def _tail(path, max_bytes=12000):
            try:
                p = Path(path)
                if not p.exists():
                    return None
                b = p.read_bytes()
                if len(b) > max_bytes:
                    b = b[-max_bytes:]
                return _redact(b.decode('utf-8', errors='replace'))
            except Exception as e:  # noqa: BLE001
                return f"<errore lettura: {type(e).__name__}>"
        # config sicura (no chiavi/pin)
        safe_cfg = {}
        try:
            from common import load_config
            c = load_config()
            for k in ("llm_url", "llm_model", "llm_modelli_fallback", "llm_modo",
                      "llm_max_tokens", "llm_timeout", "llm_deadline", "theme",
                      "llm_verify_ttl", "llm_probe_timeout", "llm_probe_budget_s",
                      "diag_check_timeout", "porta", "profilo_durata", "profilo_livello", "profilo_obiettivo"):
                if k in c:
                    safe_cfg[k] = c.get(k)
            safe_cfg["llm_api_key_configurata"] = bool(c.get("llm_api_key"))
            safe_cfg["pin_docente_configurato"] = bool(c.get("pin_docente"))
        except Exception as e:  # noqa: BLE001
            safe_cfg = {"errore": str(e)[:120]}
        # probe/status
        probe = {}
        try:
            import new_lesson
            probe = new_lesson.llm_probe_status()
        except Exception as e:  # noqa: BLE001
            probe = {"errore": f"{type(e).__name__}: {str(e)[:120]}"}
        # check_env
        check = {"exit_code": None, "output": None}
        try:
            r = subprocess.run([sys.executable, str(BASE / "src" / "check_env.py")],
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=60, cwd=str(BASE))
            check = {"exit_code": r.returncode, "output": _redact((r.stdout or "")[-8000:])}
        except Exception as e:  # noqa: BLE001
            check = {"exit_code": None, "output": f"<errore: {type(e).__name__}>"}
        diag_cache = getattr(PanelHandler, "_DIAG_RAPIDA_CACHE", {}) or {}
        lez_dir = BASE / "lezioni"
        output_summary = {
            "root_lessons": len([p for p in BASE.glob("*_lesson") if p.is_dir()]),
            "root_singles": len([p for p in BASE.glob("*_singola.html") if p.is_file()]),
            "lezioni_lessons": len([p for p in lez_dir.glob("*_lesson") if p.is_dir()]) if lez_dir.is_dir() else 0,
            "lezioni_singles": len([p for p in lez_dir.glob("*_singola.html") if p.is_file()]) if lez_dir.is_dir() else 0,
        }
        maintenance = {}
        try:
            from tools.cleanup import space_summary
            maintenance = space_summary(BASE)
        except Exception as e:  # noqa: BLE001
            maintenance = {"error": str(e)[:120]}
        report = {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "platform": _redact(platform.platform()),
            "python": sys.version.split()[0],
            "base": _redact(str(BASE)),
            "config": safe_cfg,
            "llm_probe": probe,
            "check_env": check,
            "output": output_summary,
            "maintenance": maintenance,
            "output_root": output_summary["root_lessons"] + output_summary["root_singles"],
            "output_lezioni": output_summary["lezioni_lessons"] + output_summary["lezioni_singles"],
            "diagnostica_rapida": {k: {"at": v.get("at"), "duration_ms": (v.get("data") or {}).get("duration_ms"), "cached": (v.get("data") or {}).get("cached"), "skip_check_env": (v.get("data") or {}).get("skip_check_env"), "cache_age_s": max(0, int(time.time() - (v.get("at") or 0.0)))} for k, v in diag_cache.items() if isinstance(v, dict)},
            "logs_tail": ({
                "panel_errors.log": _tail(BASE / "logs" / "panel_errors.log"),
                "generazione.log": _tail(BASE / "logs" / "generazione.log"),
                ".9router.log": _tail(BASE / "logs" / ".9router.log"),
            } if include_logs else {"omessi": "usa mode=full per includere log redatti"}),
        }
        body = _redact(json.dumps(report, ensure_ascii=False, indent=2)).encode("utf-8")
        max_bytes = 512 * 1024
        if len(body) > max_bytes:
            report["logs_tail"] = {"omessi": "report troppo grande"}
            report["check_env"]["output"] = (report.get("check_env") or {}).get("output", "")[-4000:]
            body = _redact(json.dumps(report, ensure_ascii=False, indent=2)).encode("utf-8")
        nome = f"diagnostica_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{nome}"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _logs_download(self, tipo="tutto"):
        """Un unico ZIP con i log utili per assistenza, senza dati degli alunni.

        `tipo` filtra il contenuto: "tutto" (default) include tutto;
        "errori" include solo le righe con ERROR/errore/✗; "recenti"
        include solo le ultime 100 righe per file.
        """
        buf = io.BytesIO()
        with LOG_LOCK:
            righe = list(LOG)[-500:]
        if tipo == "errori":
            righe = [r for r in righe if ("error" in r.lower() or "✗" in r
                      or "traceback" in r.lower())]
        if tipo == "recenti":
            righe = righe[-100:]
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("log-pannello.txt", "\n".join(righe).encode("utf-8"))
            for name in ("generazione.log", "panel_errors.log"):
                p = BASE / "logs" / name
                if p.is_file():
                    try:
                        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
                    except OSError:
                        lines = []
                    if tipo == "errori":
                        lines = [ln for ln in lines if ("error" in ln.lower()
                                  or "✗" in ln or "traceback" in ln.lower())]
                    if tipo == "recenti":
                        lines = lines[-100:]
                    z.writestr(name, "\n".join(lines).encode("utf-8"))
            z.writestr("diagnostica.json", json.dumps(
                _state(), ensure_ascii=False, indent=2).encode("utf-8"))
        body = buf.getvalue()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Disposition",
                             'attachment; filename="log-generatore.zip"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            self.close_connection = True

    def _lesson_action(self, action, data):
        name = str(data.get("lesson") or "")
        from tools import lesson_admin
        if action == "share":
            # lezione mostrata agli alunni: la imposta come "condivisa in classe"
            from tools.shared_lesson import set_shared
            result = set_shared(BASE, name)
        elif action == "rename":
            result = lesson_admin.rename_lesson(BASE, name, data.get("title"))
        elif action == "duplicate":
            result = lesson_admin.duplicate_lesson(BASE, name)
        elif action == "archive":
            result = lesson_admin.archive_lesson(BASE, name)
        elif action == "restore":
            result = lesson_admin.restore_lesson(BASE, name)
        elif action == "delete":
            if data.get("confirm") != name:
                raise ValueError("Conferma richiesta: nome della lezione non corrisponde.")
            result = lesson_admin.delete_lesson(BASE, name)
        else:
            raise ValueError("Operazione lezione sconosciuta.")
        _invalidate_lessons_cache()
        self._json({"ok": True, "name": result})

    def _resolve_source(self, src):
        """Solo file caricati via upload in questa sessione (no scansione
        cartella) oppure URL. Niente path traversal."""
        if is_url(src):
            return src
        name = Path(urllib.parse.unquote(src)).name
        p = (BASE / name).resolve()
        if p.parent != BASE or not p.is_file() or p.suffix.lower() not in SUPPORTED_EXT:
            raise ValueError(f"Materiale non valido: {src}")
        with _UPLOADS_LOCK:
            UPLOADED.setdefault(name, {"t": time.time()})
        return str(p)

    def _parse_build(self):
        """Materiali da generare: uno o piu'.

        Accetta `source` (un materiale, come prima) e `sources` (lista di
        link): con piu' link la lezione che esce e' UNA sola e ne unisce i
        contenuti. Un link che non si puo' usare non butta via gli altri:
        finisce in `scartati`, che il pannello mostra nel log.
        """
        from common import normalize_profilo
        data = self._read_json_body()
        force = bool(data.get("force"))
        bozza = bool(data.get("bozza"))
        single = bool(data.get("single"))
        whisper = bool(data.get("whisper"))
        profilo = normalize_profilo(data.get("profilo") or {
            "durata": data.get("durata"), "livello": data.get("livello"),
            "obiettivo": data.get("obiettivo")})

        raw = data.get("sources")
        if raw is None:
            one = data.get("source")
            # `source` puo' essere un file caricato: si spezza solo se e' un URL,
            # perche' il nome di un file non contiene link da estrarre
            raw = split_links(one) if is_url(one) else [one]
        elif isinstance(raw, str):
            raw = split_links(raw)
        else:
            raw = list(raw)
        items, errori = [], []
        if len(raw) > MAX_BUILD_LINKS:
            ecceduti = len(raw) - MAX_BUILD_LINKS
            raw = raw[:MAX_BUILD_LINKS]
            errori.append({"source": f"{ecceduti} link in più",
                           "reason": f"Massimo {MAX_BUILD_LINKS} link per richiesta: "
                                     "quelli in fondo sono stati ignorati."})
        for entry in raw:
            if not str(entry or "").strip():
                continue
            try:
                src = self._resolve_source(str(entry).strip())
            except ValueError as exc:
                errori.append({"source": str(entry)[:80], "reason": str(exc)})
                continue
            if Path(src).suffix.lower() in (".mp3", ".m4a", ".wav") and not whisper:
                errori.append({"source": Path(src).name,
                               "reason": "Per generare da audio devi confermare la trascrizione Whisper."})
                continue
            items.append((src, force, bozza, single, profilo))
        if not items:
            # nessun materiale utilizzabile: 400 con il motivo vero
            raise ValueError(errori[0]["reason"] if errori
                             else "Indica almeno un link o un materiale da generare.")
        return items, errori

    def _genera_multipla(self, srcs, force, bozza, single, profilo):
        """UN solo job che unisce piu' fonti in UNA lezione."""
        import new_lesson
        out, ok = new_lesson.build_from_sources(srcs, force=force, bozza=bozza,
                                                single=single, profilo=profilo)
        if out is None:
            raise RuntimeError(
                "Generazione saltata: un'altra generazione e' gia' in corso. "
                "Riprova fra poco.")
        _verifica_prodotto(out, ok, single)
        return out, ok

    def _start(self, parsed):
        items, errori = parsed
        scartati = list(errori)
        # N link = UNA build (il materiale viene unito), quindi il rate limit
        # si consuma una volta sola: il dispatcher ha gia' addebitato lo slot.
        usabili = []
        for src, force, bozza, single, profilo in items:
            source_name = Path(src).name if not is_url(src) else src
            if _material_job_pending(source_name):
                # un materiale gia' in coda resta in coda: la lezione unita
                # uscirebbe dai soli materiali disponibili adesso
                state = "già in lavorazione" if JOB["running"] else "già in coda"
                scartati.append({"source": source_name,
                                 "reason": f"Attenzione: questo materiale è {state}."})
                continue
            usabili.append((src, force, bozza, single, profilo))
        if not usabili:
            self._json({"started": False, "reason": scartati[0]["reason"],
                        "skipped": scartati}, 409)
            return
        if len(usabili) == 1:
            src, force, bozza, single, profilo = usabili[0]
            nome = Path(src).name if not is_url(src) else src
            started, queued = start_job(
                lambda: self._genera_e_verifica(src, force, bozza, single, profilo),
                "generazione", nome)
            if not started:
                self._json({"started": False,
                            "reason": "Coda piena (5 job): attendi la fine.",
                            "skipped": scartati}, 409)
                return
            self._json({"started": True, "queued": queued, "count": 1,
                        "sources": [nome], "skipped": scartati})
            return
        # piu' fonti: un solo job che le legge e le unisce in una lezione sola
        srcs = [u[0] for u in usabili]
        etichetta = f"{len(srcs)} fonti: " + ", ".join(
            (s if is_url(s) else Path(s).name) for s in srcs)[:90]
        force, bozza, single, profilo = usabili[0][1:]
        started, queued = start_job(
            lambda: self._genera_multipla(srcs, force, bozza, single, profilo),
            "generazione", etichetta)
        if not started:
            self._json({"started": False, "reason": "Coda piena (5 job): attendi la fine.",
                        "skipped": scartati}, 409)
            return
        self._json({"started": True, "queued": queued, "count": 1, "merged": True,
                    "sources": [s if is_url(s) else Path(s).name for s in srcs],
                    "skipped": scartati})

    def _start_text(self):
        from common import normalize_profilo
        data = self._read_json_body()
        text = str(data.get("text") or "")
        title = str(data.get("title") or "Materiale incollato")[:120]
        if len(text.strip()) < 50:
            raise ValueError("Testo troppo corto (min 50 caratteri).")
        force = bool(data.get("force"))
        bozza = bool(data.get("bozza"))
        single = bool(data.get("single"))
        profilo = normalize_profilo(data.get("profilo") or {})
        started, queued = start_job(
            lambda: self._genera_e_verifica(None, force, bozza, single, profilo,
                                            text=text, title=title),
            "testo incollato", title)
        if not started:
            self._json({"started": False, "reason": "Coda piena (5 job): attendi la fine."}, 409)
            return
        self._json({"started": True, "queued": queued})

    def _move_slide(self):
        data = self._read_json_body()
        import new_lesson
        lesson = self._check_lesson(str(data.get("lesson") or ""))
        n = new_lesson.move_slide(str(lesson), int(data.get("from", -1)), int(data.get("to", -1)))
        _invalidate_lessons_cache()
        self._json({"ok": True, "slides": n})

    def _add_slide(self):
        data = self._read_json_body()
        import new_lesson
        lesson = self._check_lesson(str(data.get("lesson") or ""))
        pos = new_lesson.add_slide(str(lesson), data.get("title"), data.get("narration"))
        _invalidate_lessons_cache()
        self._json({"ok": True, "pos": pos})

    def _delete_slide(self):
        data = self._read_json_body()
        import new_lesson
        lesson = self._check_lesson(str(data.get("lesson") or ""))
        n = new_lesson.delete_slide(str(lesson), int(data.get("index", -1)))
        _invalidate_lessons_cache()
        self._json({"ok": True, "slides": n})

    def _export_single(self, query):
        name = query.get("lesson", [None])[0] or ""
        try:
            lesson = self._check_lesson(name)
        except ValueError as e:
            self._json({"ok": False, "error": str(e)}, 400)
            return
        try:
            from export_single import export_single
            p = export_single(lesson)
        except Exception as e:  # noqa: BLE001
            self._json({"error": str(e)}, 500)
            return
        try:
            rel = p.resolve().relative_to(BASE.resolve())
            url = "/" + "/".join(rel.parts)
        except Exception:
            url = f"/{lesson.name}/{p.name}"
        self._json({"url": url, "size": p.stat().st_size})

    def _api_export_zip(self, query):
        """Scarica la lezione come ZIP pronta da condividere, senza scrivere
        file temporanei nella cartella del progetto."""
        name = (query.get("lesson") or [""])[0]
        try:
            lesson = self._check_lesson(name)
        except ValueError as e:
            self._json({"ok": False, "error": str(e)}, 400)
            return
        try:
            from tools.export_zip import zip_bytes
            body = zip_bytes(lesson.name, base=BASE)
        except Exception as e:  # noqa: BLE001
            self._json({"ok": False, "error": str(e)}, 500)
            return
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", lesson.name) + "_export.zip"
        quoted = urllib.parse.quote(lesson.name + "_export.zip")
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Disposition",
                             f'attachment; filename="{safe}"; filename*=UTF-8\'\'{quoted}')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            self.close_connection = True

    def _progress(self):
        try:
            data = json.loads((BASE / "stato" / ".progress.json").read_text(encoding="utf-8"))
        except Exception:
            data = {"fase": "inattiva", "pct": 0}
        with _JOBS.lock:
            data["job_running"] = bool(JOB["running"])
            data["job"] = {"ok": JOB.get("ok"), "error": JOB.get("error"),
                           "source": JOB.get("source"), "done_at": JOB.get("done_at")}
        return self._json(data)

    def _history(self):
        try:
            hist = json.loads(_history_path().read_text(encoding="utf-8") or "[]")
        except Exception:
            hist = []
        return self._json({"history": hist[-20:]})

    def _check_lesson(self, name):
        # anti-traversal: rigetta .., /, \, null byte e nomi non whitelistati
        if not name or "\x00" in name or "/" in name or "\\" in name or ".." in name:
            raise ValueError("Lezione non valida")
        if name not in _allowed_lesson_names() and name not in _allowed_single_names():
            raise ValueError("Lezione non valida")
        # risolvi in root o lezioni/ (compat)
        for root in _lesson_roots():
            cand = root / name
            if cand.is_dir() and (cand / "index.html").exists():
                try:
                    resolved = cand.resolve()
                    resolved.relative_to(root.resolve())
                except Exception:
                    raise ValueError("Lezione non valida")
                return resolved
        # singolo HTML in root o lezioni/
        for root in _lesson_roots():
            cand = root / name
            if cand.is_file() and cand.name.endswith("_singola.html"):
                try:
                    resolved = cand.resolve()
                    resolved.relative_to(root.resolve())
                except Exception:
                    raise ValueError("Lezione non valida")
                return resolved
        raise ValueError("Lezione non trovata")

    def _lesson_data(self, query):
        name = query.get("lesson", [None])[0] or ""
        try:
            lesson = self._check_lesson(name)
            import new_lesson
            _, payload = new_lesson.load_lesson(str(lesson))
            slides = []
            for i, s in enumerate(payload.get("slides", [])):
                q = None
                for b in s.get("blocks", []):
                    if "quiz" in b:
                        q = b["quiz"]
                        break
                slides.append({"index": i, "title": s.get("title", ""),
                               "narration": s.get("narration", ""),
                               "note": s.get("note", ""),
                               "duration": s.get("duration", 0),
                               "quiz": q})
            self._json({"lesson": lesson.name, "titolo": payload.get("titolo"),
                        "profilo": payload.get("profilo"), "slides": slides})
        except Exception as e:  # noqa: BLE001
            self._json({"error": str(e)}, 400)

    def _save_slide(self):
        data = self._read_json_body()
        lesson = self._check_lesson(str(data.get("lesson") or ""))
        index = int(data.get("index", -1))
        patch = data.get("patch") or {}
        import new_lesson
        with new_lesson._lesson_lock():
            out, payload = new_lesson.load_lesson(str(lesson))
            slides = payload["slides"]
            if not (0 <= index < len(slides)):
                raise ValueError("Indice slide fuori range")
            clean = new_lesson.validate_slide_edit(index, patch)
            s = slides[index]
            narration_changed = False
            if "title" in clean:
                s["title"] = clean["title"]
                # aggiorna anche l'h1 del blocco se presente
                for b in s.get("blocks", []):
                    if "h1" in b:
                        b["h1"] = clean["title"]
                        break
            if "narration" in clean and clean["narration"] != s.get("narration"):
                s["narration"] = clean["narration"]
                narration_changed = True
            if "note" in clean:
                s["note"] = clean["note"]
            if "quiz" in clean:
                for b in s.get("blocks", []):
                    if "quiz" in b:
                        if clean["quiz"] is None:
                            s["blocks"].remove(b)
                        else:
                            q = clean["quiz"]
                            b["quiz"] = {"q": q["domanda"],
                                         "opts": [{"t": o["testo"], "ok": o["corretta"], "fb": ""}
                                                  for o in q["opzioni"]],
                                         "ok": "Esatto!", "ko": "Rileggi e riprova."}
                        break
                else:
                    if clean["quiz"] is not None:
                        q = clean["quiz"]
                        s.setdefault("blocks", []).append(
                            {"quiz": {"q": q["domanda"],
                                      "opts": [{"t": o["testo"], "ok": o["corretta"], "fb": ""}
                                               for o in q["opzioni"]],
                                      "ok": "Esatto!", "ko": "Rileggi e riprova."}})
            new_lesson.save_lesson(str(out), payload)
        _invalidate_lessons_cache()
        self._json({"ok": True, "narration_changed": narration_changed})

    # -- upload materiale -------------------------------------------------------
    def _max_body_bytes(self):
        """Tetto assoluto sul corpo della richiesta, indipendente da
        `max_upload_mb`.

        Prima era `MAX_UPLOAD_BYTES * 10 + 2 MB` e `max_upload_mb` era
        ammesso fino a 1000 dalla UI: una singola richiesta poteva chiedere
        ~10 GB, tutto bufferizzato in un bytearray (con il `body.split()` che
        lo duplicava). ThreadingHTTPServer non ha pool: bastava una manciata di
        richieste per esaurire la RAM. Qui il limite per-corpo resta legato
        alla config, ma con un soffitto assoluto.
        """
        return min(MAX_UPLOAD_BYTES * 10 + 2 * 1024 * 1024, MAX_BODY_BYTES)

    def _read_limited(self, length):
        """Lettura a chunk 64KB con limite: evita un singolo read() enorme."""
        cap = self._max_body_bytes()
        buf = bytearray()
        remaining = length
        while remaining > 0:
            chunk = self.rfile.read(min(65536, remaining))
            if not chunk:
                break
            buf.extend(chunk)
            remaining -= len(chunk)
            if len(buf) > cap:
                self.close_connection = True
                raise _UploadTooBig(
                    f"Caricamento troppo grande: massimo {MAX_UPLOAD_MB} MB per file "
                    f"e {UPLOAD_FILES_PER_REQUEST} file per richiesta.")
        return bytes(buf)

    def _parse_upload_body(self):
        """Estrae i file dal multipart con controlli centralizzati nel modulo."""
        ctype = self.headers.get("Content-Type", "")
        length = self._content_length()
        if length <= 0:
            raise ValueError("Richiesta senza corpo da caricare.")
        if length > self._max_body_bytes():
            self.close_connection = True
            raise _UploadTooBig(
                f"Caricamento troppo grande: massimo {MAX_UPLOAD_MB} MB per file "
                f"e {UPLOAD_FILES_PER_REQUEST} file per richiesta.")
        from tools.multipart import parse_multipart
        return parse_multipart(self._read_limited(length), ctype)

    def _upload(self):
        files = self._parse_upload_body()
        if len(files) > UPLOAD_FILES_PER_REQUEST:
            raise ValueError(f"Carica al massimo {UPLOAD_FILES_PER_REQUEST} file per volta.")
        saved = []
        sostituiti = False
        copie = False
        for raw_name, data in files:
            nome, replaced, copied = self._save_uploaded_file(raw_name, data)
            saved.append(nome)
            sostituiti = sostituiti or replaced
            copie = copie or copied
        total = sum((BASE / name).stat().st_size for name in saved)
        # i flag vengono da save_upload: prima "replaced" era vero per
        # qualunque upload di un solo file, anche quando nasceva una copia
        self._json({"ok": True, "names": saved, "name": saved[0],
                    "size": total, "replaced": sostituiti, "copy": copie})

    def _save_uploaded_file(self, raw_name, data):
        from tools.uploads import UploadTooBig, save_upload
        try:
            final_name, replaced, copied = save_upload(
                BASE, raw_name, data, SUPPORTED_EXT, MAX_UPLOAD_BYTES)
        except UploadTooBig as exc:
            raise _UploadTooBig(str(exc)) from exc
        _register_upload(final_name)
        _invalidate_lessons_cache()
        _log(f"✔ materiale caricato dal pannello: {final_name}"
             + (" (sostituito)" if replaced else "")
             + (" (salvato come copia)" if copied else ""))
        return final_name, replaced, copied

    # -- GET ------------------------------------------------------------------
    def _serve_root(self, head=False):
        """Serve "/", "/index.html" e /favicon.ico. True se ha risposto.

        Unico punto per GET e HEAD (prima le stesse due risposte erano copiate
        in entrambi i metodi): / e /index.html mostrano il pannello a chi sta
        sul PC e l'indice delle lezioni a chi arriva dalla rete di classe.
        """
        path = urllib.parse.urlparse(self.path).path
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return True
        if path not in ("/", "/index.html"):
            return False
        if _loopback(self):
            # il pannello ha <style>/<script> inline: la sua CSP cita l'hash
            # esatto dei due blocchi (niente 'unsafe-inline', vedi
            # panel_ui.PANEL_CSP). L'hub per la classe usa hub_csp (hash dei
            # suoi script inline: tema e ricerca).
            self._csp_override = PANEL_CSP
            body = PANEL_HTML.encode("utf-8")
        else:
            hub = _hub_page_cached()
            self._csp_override = hub_csp(hub)
            body = hub.encode("utf-8")
        # Il documento del pannello (CSS e JS inline, ~150 KB) viaggia
        # compresso quando il browser lo accetta: primo caricamento molto più
        # rapido. I file statici hanno gia' la loro compressione in cache
        # (_QuietHandler.send_head).
        try:
            accetta_gzip = "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
        except Exception:  # noqa: BLE001 - handler finto dei test
            accetta_gzip = False
        compresso = _gz_doc(body) if accetta_gzip else None
        payload = compresso if compresso is not None else body
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        self.send_header("Vary", "Accept-Encoding")
        if compresso is not None:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if not head:
            try:
                self.wfile.write(payload)
            except ConnectionError:
                self.close_connection = True
                return True
        return True

    def _debug_req(self, method, path, status=""):
        if not os.environ.get("MINDSMITH_PANEL_DEBUG_REQ"):
            return
        try:
            (BASE / "logs").mkdir(parents=True, exist_ok=True)
            with (BASE / "logs" / "panel_req_debug.log").open("a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')}\t{method}\t{path}\t{status}\n")
        except Exception:
            pass

    def send_error(self, code, message=None, explain=None):
        self._debug_req(getattr(self, "command", "?"), getattr(self, "path", "?"), code)
        try:
            super().send_error(code, message, explain)
        except Exception:
            pass

    def _canonical_lesson_path(self, raw_path):
        """Riscrive link legacy root (/<nome>/...) verso la posizione reale.

        Le lezioni nuove vivono in lezioni/<nome>/; il pannello e i vecchi link
        costruivano /<nome>/index.html (root). Se il nome e' autorizzato ma il
        file non esiste in root mentre esiste sotto lezioni/, si riscrive il
        path: cosi' il browser riceve il file vero (e i link vecchi funzionano).
        """
        try:
            parts = [p for p in urllib.parse.unquote(raw_path).strip("/") .split("/") if p]
        except Exception:
            return raw_path
        if not parts or parts[0] == "lezioni":
            return raw_path
        first = parts[0]
        names = _allowed_lesson_names()
        singles = _allowed_single_names()
        if first in names:
            if not (BASE / first).exists() and (BASE / "lezioni" / first).exists():
                return "/lezioni/" + "/".join(parts)
        elif first in singles and len(parts) == 1:
            if not (BASE / first).exists() and (BASE / "lezioni" / first).exists():
                return "/lezioni/" + first
        return raw_path

    def do_GET(self):
        if not _host_ok(self):
            self._reject(403, "Host non consentito.")
            return
        parsed = urllib.parse.urlparse(self.path)
        path, query = parsed.path, urllib.parse.parse_qs(parsed.query)
        self._debug_req("GET", path)
        if path.startswith("/api/"):
            return self._api(path, query)
        if self._serve_root():
            return
        # compat: link legacy /<nome>/... quando la lezione sta in lezioni/
        canon = self._canonical_lesson_path(path)
        if canon != path:
            self.path = canon
            path = canon
        if not self._static_allowed(path):
            self.send_error(404, "Non disponibile")
            return
        super().do_GET()

    def _static_allowed(self, path):
        """Anti-traversal + whitelist dei file statici servibili dal pannello.

        Una lezione espone solo i file del player (non report.html, non le
        copie *_singola.html interne, non gli elenchi di cartelle); un file
        unico è servibile solo con il nome esatto nella radice.
        """
        # guardia CONDIVISA con start_lesson (era duplicata qui con criteri
        # leggermente diversi: due implementazioni da tenere allineate)
        target = safe_request_path(path, BASE)
        if target is None:
            return False
        try:
            parts = [p for p in urllib.parse.unquote(path).strip("/").split("/") if p]
        except Exception:
            return False
        first = parts[0] if parts else ""
        if not first:
            # "/" e "/index.html" sono già serviti da do_GET/do_HEAD; un path
            # di soli slash non deve poter cadere sulla radice del progetto.
            return False
        names = _allowed_lesson_names()
        singles = _allowed_single_names()
        # compat: lezioni generate in lezioni/<nome>/ (root resta supportata)
        if first == "lezioni" and len(parts) >= 2:
            second = parts[1]
            if second in names:
                if not _player_file_allowed("/" + "/".join(parts[2:])):
                    return False
                try:
                    target.relative_to((BASE / "lezioni" / second).resolve())
                except Exception:
                    return False
                return True
            if second in singles and len(parts) == 2:
                try:
                    target.relative_to((BASE / "lezioni").resolve())
                except Exception:
                    return False
                return True
            return False
        if first in names:
            if not _player_file_allowed("/" + "/".join(parts[1:])):
                return False
            try:
                # se first è una lezione, deve restare dentro BASE/first
                target.relative_to((BASE / first).resolve())
            except Exception:
                return False
            return True
        if first in singles:
            return len(parts) == 1
        return False

    def do_HEAD(self):
        """HEAD non deve scavalcare host e whitelist del GET."""
        if not _host_ok(self):
            self.send_error(403, "Host non consentito.")
            return
        path = urllib.parse.urlparse(self.path).path
        if self._serve_root(head=True):
            return
        canon = self._canonical_lesson_path(path)
        if canon != path:
            self.path = canon
            path = canon
        if not self._static_allowed(path):
            self.send_error(404, "Non disponibile")
            return
        super().do_HEAD()

    def do_POST(self):
        if not _host_ok(self):
            self._reject(403, "Host non consentito.")
            return
        parsed = urllib.parse.urlparse(self.path)
        self._debug_req("POST", parsed.path)
        if not _loopback(self):
            self._reject(403, "API riservate a localhost")
            return
        if not self._origin_ok():
            self._reject(403, "Origine non consentita.")
            return
        # Il confine del corpo si valida una volta per OGNI POST: un
        # Content-Length negativo o ambiguo non deve arrivare a nessun
        # `rfile.read()`, nemmeno alle rotte che oggi non leggono il body.
        # `Transfer-Encoding` non e' decodificato da http.server: accettarlo
        # farebbe leggere i chunk come se fossero una richiesta successiva.
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            self._json({"ok": False, "error": "Transfer-Encoding non supportato"}, 400)
            return
        try:
            self._content_length()
        except ValueError as e:
            self._json({"ok": False, "error": str(e)}, 400)
            return
        # Ogni POST reached è una mutazione: se il docente ha impostato un PIN
        # (impostazioni -> "PIN docente"), viene richiesto per TUTTE, non solo
        # per due endpoint. Con PIN vuoto l'unica protezione resta il loopback,
        # quindi l'installazione predefinita non cambia comportamento.
        if _pin_attesa(_pin_ip(self)):
            self._reject(429, "Troppi tentativi PIN: riprova tra poco.")
            return
        if not self._teacher_allowed():
            self._reject(403, "PIN docente non valido.")
            return
        self._post_api(parsed)

    # -- POST: dispatch dal registro + un metodo per rotta ---------------------
    def _post_api(self, parsed):
        """Instrada le POST usando il registro in tools/panel_routes.py.

        Prima era una catena di 17 `elif parsed.path == "/api/..."` lunga ~120
        righe, con dentro la gestione errori di ciascuna rotta: aggiungere un
        endpoint richiedeva di ricordarsi in che punto della catena infilarlo e
        la forma dell'errore ({"started":...} o {"ok":...}) era implicita nella
        posizione. Le rotte sono ora dichiarate una volta sola in
        tools/panel_routes.py, con guardia, rate-limit e forma dell'errore
        espliciti: `tests/test_panel_routes.py` verifica che ogni rotta
        dichiarata abbia davvero il metodo corrispondente.
        """
        from tools import panel_routes

        rotta = panel_routes.lookup("POST", parsed.path)
        if rotta is None:
            self.send_error(404, "API sconosciuta")
            return
        if rotta.rate_limit and not _rate_ok(self.client_address[0]):
            self._json({"started": False,
                        "reason": "Troppe richieste: riprova tra un po'."}, 429)
            return
        if rotta.err is None:
            getattr(self, "_post_" + rotta.method)(parsed)   # contratto proprio
            return
        try:
            metodo = getattr(self, "_post_" + rotta.method)
            if rotta.query:
                metodo(urllib.parse.parse_qs(parsed.query))
            else:
                metodo()
        except Exception as e:  # noqa: BLE001
            if rotta.err == "started":
                self._json({"started": False, "reason": str(e)}, 400)
            else:
                self._json({"ok": False, "error": str(e)}, 400)

    def _post_build(self):
        return self._start(self._parse_build())

    def _post_build_text(self):
        return self._start_text()

    def _post_build_topic(self):
        return self._start_topic()

    def _start_topic(self):
        from common import normalize_profilo
        data = self._read_json_body()
        topic = str(data.get("topic") or "").strip()
        if len(topic) < 10:
            raise ValueError("Descrizione troppo breve (min 10 caratteri): "
                             "aggiungi argomento, livello o focus desiderato.")
        if len(topic) > 2000:
            topic = topic[:2000]
        force = bool(data.get("force"))
        bozza = bool(data.get("bozza"))
        single = bool(data.get("single"))
        profilo = normalize_profilo(data.get("profilo") or {})
        started, queued = start_job(
            lambda: self._genera_e_verifica(None, force, bozza, single, profilo,
                                            topic=topic),
            "argomento", topic[:60])
        if not started:
            self._json({"started": False, "reason": "Coda piena (5 job): attendi la fine."}, 409)
            return
        self._json({"started": True, "queued": queued})

    def _post_move_slide(self):
        return self._move_slide()

    def _post_add_slide(self):
        return self._add_slide()

    def _post_delete_slide(self):
        return self._delete_slide()

    def _post_lesson_action(self):
        data = self._read_json_body()
        return self._lesson_action(str(data.get("action") or ""), data)

    def _post_save_slide(self):
        # il log tiene traccia del body non valido: senza, una slide che non si
        # salva dal pannello non lascia nessuna traccia
        try:
            return self._save_slide()
        except Exception as e:  # noqa: BLE001
            _flog(f"save_slide 400 | {e}")
            raise

    def _post_upload(self, parsed):
        """L'upload ha un contratto proprio: 413 se il file supera il limite."""
        try:
            self._upload()
        except _UploadTooBig as e:
            _log(f"✗ upload rifiutato (troppo grande): {e}")
            _flog(f"upload 413 | {e} | len={self.headers.get('Content-Length')} "
                  f"| ctype={self.headers.get('Content-Type', '')[:100]}")
            self._json({"ok": False, "error": str(e)}, 413)
        except Exception as e:  # noqa: BLE001
            _log(f"✗ upload fallito: {e}")
            _flog(f"upload 400 | {e} | len={self.headers.get('Content-Length')} "
                  f"| ctype={self.headers.get('Content-Type', '')[:100]}")
            self._json({"ok": False, "error": str(e)}, 400)

    def _post_import_lesson(self, parsed):
        """Importa una lezione esportata in ZIP (solo dati + asset, player
        ricostruito con i file fidati del progetto)."""
        try:
            files = self._parse_upload_body()
            if len(files) != 1:
                raise ValueError("Trascina un solo file ZIP alla volta.")
            raw_name, data = files[0]
            nome = Path(raw_name).name
            if not nome.lower().endswith(".zip"):
                raise ValueError("Il file deve essere uno ZIP esportato dal generatore.")
            from tools.import_zip import import_lesson_zip
            res = import_lesson_zip(
                BASE, data, filename=nome,
                tema=str(CONFIG.get("theme") or "dark"))
        except _UploadTooBig as e:
            self._json({"ok": False, "error": str(e)}, 413)
            return
        except Exception as e:  # noqa: BLE001
            _log(f"✗ importazione lezione fallita: {e}")
            self._json({"ok": False, "error": str(e)}, 400)
            return
        _invalidate_lessons_cache()
        _log(f"✔ lezione importata da ZIP: {res['name']} ({res['title']})")
        self._json({"ok": True, **res})

    def _post_cancel_queue(self, parsed):
        n = cancel_queue()
        self._json({"ok": True, "removed": n})

    def _post_cancel_job(self, parsed):
        with _JOBS.lock:
            in_corso = bool(JOB["running"])
        if not in_corso:
            self._json({"ok": False, "error": "Nessun lavoro in corso."}, 409)
            return
        from sources import cancel_transcription
        cancel_transcription()
        _log("⏹ annullamento trascrizione richiesto")
        self._json({"ok": True})

    def _post_clear_history(self, parsed):
        _history_clear()
        self._json({"ok": True})

    # -- metodi delle rotte POST con contratto proprio -------------------------
    def _post_settings(self, parsed):
        """Salva le impostazioni e ricalcola i limiti (doppio check del PIN)."""
        if not self._require_teacher():
            return
        try:
            from tools.panel_settings import update_public
            global CONFIG, MAX_UPLOAD_MB, MAX_UPLOAD_BYTES
            values = update_public(self._read_json_body())
            old_port = int(CONFIG.get("porta", 8341))
            CONFIG = load_config()
            MAX_UPLOAD_MB = int(CONFIG.get("max_upload_mb", 100))
            MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
            # Le impostazioni cambiano host ammessi, IP LAN, limiti e stato
            # mostrato: senza questo svuotamento il pannello per 15-30 s
            # continuava a mostrare (e ad accettare) i valori vecchi.
            _STATE_CACHE.update(at=0.0, data=None)
            _LAN_CACHE.update(at=0.0, ip=None, warn=None)
            _HOSTS_CACHE.update(at=0.0, hosts=None)
            _SELFTEST_CACHE.update(key=None, at=0.0, res=None)
            restart = int(CONFIG.get("porta", 8341)) != old_port
            self._json({"ok": True, "settings": values,
                        "restart_required": restart})
        except Exception as e:  # noqa: BLE001
            self._json({"ok": False, "error": str(e)}, 400)

    def _post_archive_exports(self, parsed):
        try:
            data = self._read_json_body()
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        if not data.get("confirm"):
            return self._json({"ok": False, "error": "Conferma richiesta: nessun file spostato."}, 400)
        dest = BASE / "archivio_lezioni"
        dest.mkdir(parents=True, exist_ok=True)
        moved = []
        errors = []
        candidates = []
        for p in sorted(BASE.glob("*_export.zip")):
            candidates.append(p)
        for name in ("report_classe.csv", "report_classe.html"):
            p = BASE / name
            if p.exists():
                candidates.append(p)
        p = BASE / "archivio_backup"
        if p.exists():
            candidates.append(p)
        from tools.cleanup import path_safety_error
        on_conflict = str(data.get("on_conflict") or "skip").strip().lower()
        if on_conflict not in {"skip", "rename"}:
            return self._json({"ok": False, "error": "on_conflict non valido (usa skip o rename)."}, 400)

        def _target(name):
            cand = dest / name
            if not cand.exists():
                return cand
            if on_conflict == "skip":
                return None
            stem = cand.stem
            suf = cand.suffix
            for i in range(2, 1000):
                alt = dest / f"{stem} ({i}){suf}"
                if not alt.exists():
                    return alt
            return None

        for src in candidates:
            target = _target(src.name)
            if target is None:
                errors.append({"path": src.name, "error": "destinazione già esistente"})
                continue
            try:
                err = path_safety_error(BASE, src)
                if err:
                    errors.append({"path": src.name, "error": err})
                    continue
                shutil.move(str(src), str(target))
                moved.append(target.name)
            except Exception as e:  # noqa: BLE001
                errors.append({"path": src.name, "error": str(e)[:120]})
        payload = {"ok": True, "moved": moved, "errors": errors,
                           "dest": "archivio_lezioni", "on_conflict": on_conflict,
                           "note": "Spostati solo export/report/archivi (nessuna lezione/config cancellata)."}
        _maintenance_audit('archive_exports', payload)
        return self._json(payload)

    def _post_cleanup(self, parsed):
        """Sposta nel cestino i file temporanei/rigenerabili elencati dall'anteprima.

        L'elenco viene ricalcolato sul server dall'allowlist chiusa di
        `tools/cleanup.py`: eventuali percorsi inviati dal client sono ignorati,
        lezioni, config e archivi non vengono mai toccati. I file spostati
        possono essere ripristinati con /api/cleanup_undo (ultimo batch).
        """
        try:
            data = self._read_json_body()
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        if not data.get("confirm"):
            return self._json({"ok": False,
                               "error": "Conferma richiesta: nessun file spostato."}, 400)
        from tools import cleanup
        only = str(data.get("only") or "").strip().lower()
        try:
            res = cleanup.delete_items(BASE, only=only)
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        payload = {"ok": True, "deleted": res["deleted"],
                           "moved_to_trash": res.get("moved_to_trash", res["deleted"]),
                           "kept": res["kept"], "errors": res["errors"],
                           "removed_bytes": res["removed_bytes"],
                           "trash": res.get("trash"),
                           "undo_available": res.get("undo_available", False),
                           "only": res.get("only") or "",
                           "note": ("Cache spostate nel cestino (annullabili)." if only == "cache"
                                    else "File temporanei/rigenerabili spostati nel cestino (annullabili): "
                                         "lezioni, config e archivi non sono stati toccati.")}
        _maintenance_audit('cleanup', payload)
        return self._json(payload)

    def _post_cleanup_undo(self, parsed):
        """Ripristina un batch di pulizia dal cestino."""
        try:
            data = self._read_json_body()
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        if not data.get("confirm"):
            return self._json({"ok": False, "error": "Conferma richiesta: nessun ripristino eseguito."}, 400)
        from tools import cleanup
        batch = str(data.get("batch") or "").strip() or None
        res = cleanup.undo_last_cleanup(BASE, batch=batch)
        status = 200 if res.get("ok") else 400
        res.setdefault("undo_available", cleanup.trash_info(BASE) is not None)
        res.setdefault("batches", cleanup.list_trash_batches(BASE))
        _maintenance_audit('cleanup_undo', res)
        return self._json(res, status)

    def _post_trash_empty(self, parsed):
        """Svuota il cestino delle pulizie."""
        try:
            data = self._read_json_body()
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        if not data.get("confirm"):
            return self._json({"ok": False, "error": "Conferma richiesta: cestino non svuotato."}, 400)
        from tools import cleanup
        res = cleanup.empty_trash(BASE)
        status = 200 if res.get("ok") else 400
        res.setdefault("batches", cleanup.list_trash_batches(BASE))
        _maintenance_audit('trash_empty', res)
        return self._json(res, status)

    def _post_refresh_player(self, parsed):
        """Riscrive il player di tutte le lezioni.

        Il player (CSS/JS/SW) è scritto come file statici dentro ogni cartella
        lezione e non si aggiorna da solo quando si modifica
        tools/player_template.py: senza questo pulsante gli studenti
        continuano a vedere una versione vecchia. Non tocca contenuti.
        """
        self._drain_body()
        import rigenera_player

        # l'esito vero di rigenera (ok, messaggio): prima si rispondeva sempre
        # "ok" anche quando qualche file era fallito
        ok, msg = rigenera_player.rigenera(BASE, log=lambda m: _log(m))
        _invalidate_lessons_cache()
        if ok:
            self._json({"ok": True, "messaggio": msg})
        else:
            self._json({"ok": False, "error": msg, "messaggio": msg})

    def _post_restart_lan(self, parsed):
        """Riavvia il pannello con LEZIONI_LAN=1 (rete di classe)."""
        self._drain_body()
        client = (self.client_address[0] or "") if self.client_address else ""
        if client not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            self._json({"ok": False, "error": "Riavvio LAN consentito solo dal PC del docente."}, 403)
            return
        if os.environ.get("LEZIONI_LAN") == "1":
            self._json({"ok": True, "already": True, "message": "La rete di classe e gia attiva."})
            return
        # Il nuovo processo parte DOPO server_close() in main(): se partisse
        # subito, la porta sarebbe ancora occupata dal vecchio server e il
        # nuovo pannello ripiegherebbe su 8342.
        global _RESTART_LAN_PENDING
        _RESTART_LAN_PENDING = True
        self._json({"ok": True, "restarting": True,
                    "message": "Riavvio in corso. Tra pochi secondi riapri il pannello."})

        def _stop_soon():
            time.sleep(0.3)
            try:
                self.server.shutdown()
            except Exception:
                pass

        threading.Thread(target=_stop_soon, daemon=True).start()


# ------------------------------------------------------------------ UI
try:
    from panel_ui import PANEL_CSP, PANEL_HTML
except ImportError:  # esecuzione dalla cartella tools
    from tools.panel_ui import PANEL_CSP, PANEL_HTML




# ------------------------------------------------------------------ main
def main():
    global RUNTIME_PORT
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    from common import (avvisi_avvio, migrate_generated_to_lezioni,
                        migrate_runtime_files, verifica_struttura)
    verifica_struttura()
    rotate_logs(BASE)
    migrate_runtime_files()
    if os.environ.get("MINDSMITH_NO_AUTO_MIGRATE_LEZIONI") != "1":
        moved = migrate_generated_to_lezioni()
        if moved:
            print(f"✓ Output spostati in lezioni/: {', '.join(moved[:5])}" + ("..." if len(moved) > 5 else ""))
    for msg in avvisi_avvio():
        print(f"⚠ {msg}")

    # dipendenze base: auto-install se mancanti (come AVVIA.bat)
    def have(m):
        # find_spec e NON __import__: verificare la presenza non deve eseguire
        # la libreria (python-docx pesa ~0,4 s al primo import e ritardava
        # l'apertura del pannello). Stesso ragionamento di _deps().
        try:
            return importlib.util.find_spec(m) is not None
        except (ImportError, ValueError):
            return False

    if not have("docx"):
        print("Installo le dipendenze mancanti (python-docx)…")
        subprocess.run([sys.executable, "-m", "pip", "install", "-r",
                        str(BASE / "config" / "requirements.txt")], check=False)

    port = DEFAULT_PORT
    argv = sys.argv[1:]
    try:
        i = argv.index("--port")
        port = int(argv[i + 1])
    except (ValueError, IndexError):
        pass
    free = find_port(port, 10)
    if free is None:
        print(f"ERRORE: nessuna porta libera tra {port} e {port + 9} "
              "(tutte occupate). Chiudi gli altri server e riprova.")
        sys.exit(1)
    port = free

    RUNTIME_PORT = port
    url = f"http://localhost:{port}/"
    # All'avvio riallinea automaticamente player e HTML singoli già prodotti
    # se il player/export è cambiato (solo la prima volta dopo un fix: poi
    # l'impronta in .player_update.json lo fa saltare in un lampo). Se il
    # riallineamento avviene davvero, lo stato lo espone e il pannello lo
    # mostra in cima (banner #autoupd).
    global _AUTO_UPDATE_NOTE
    _AUTO_UPDATE_NOTE = aggiorna_all_avvio(BASE)
    print("=" * 60)
    print("  PANNELLO DI CONTROLLO — generatore lezioni")
    print(f"  URL: {url}")
    print("  Premi CTRL+C per fermare il server.")
    print("=" * 60)
    # Con LEZIONI_LAN=1 (impostato da AVVIA.bat) il pannello ascolta anche
    # sulla rete di classe: dalla LAN si vedono solo lezioni e hub, mai le API.
    host = "0.0.0.0" if os.environ.get("LEZIONI_LAN") == "1" else "127.0.0.1"
    if host == "0.0.0.0":
        ip = lan_ip()
        if ip:
            print(f"  Lezioni per tablet/telefono sulla stessa rete: http://{ip}:{port}/")
    # LEZIONI_NO_BROWSER=1 salta l'apertura del browser (avvio automatico,
    # servizi, test): il server parte comunque e stampa gli URL.
    if os.environ.get("LEZIONI_NO_BROWSER") != "1":
        try:
            webbrowser.open(url)
        except Exception:
            pass
    handler = functools.partial(PanelHandler, directory=str(BASE))
    httpd = http.server.ThreadingHTTPServer((host, port), handler)
    # 9router in secondo piano: se il pannello parte e il router LLM locale
    # e' spento, avvialo ora (non al momento della generazione, quando
    # l'attesa si somma ai tempi di build). Solo per URL locale: con un
    # router remoto non c'e' niente da avviare su questo PC.
    def _avvia_router_locale():
        try:
            import new_lesson
            from urllib.parse import urlparse
            host_url = urlparse(new_lesson.LLM_URL).hostname or ""
            if host_url not in ("localhost", "127.0.0.1", "::1"):
                return
            if new_lesson.llm_reachable():
                _log("9router già attivo: lezioni complete disponibili.")
                return
            _log("9router non in esecuzione: lo avvio in secondo piano…")
            if new_lesson.ensure_llm(timeout=90):
                _log("✓ 9router avviato: lezioni complete disponibili.")
            else:
                _log("✗ 9router non disponibile: generazione BLOCCATA finché "
                     "non parte (dettagli in .9router.log; comando: 9router).")
        except Exception as e:  # noqa: BLE001 - il pannello deve partire comunque
            _log(f"○ avvio automatico di 9router non riuscito: {e}")

    threading.Thread(target=_avvia_router_locale, daemon=True,
                     name="avvio-9router").start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServer fermato.")
    finally:
        httpd.server_close()
    if _RESTART_LAN_PENDING:
        _spawn_lan_process()


def _spawn_lan_process():
    """Avvia un nuovo pannello con LEZIONI_LAN=1 dopo aver liberato la porta."""
    env = os.environ.copy()
    env["LEZIONI_LAN"] = "1"
    env.setdefault("PYTHONUNBUFFERED", "1")
    cmd = [sys.executable, "-u", str(BASE / "src" / "panel.py")]
    try:
        subprocess.Popen(
            cmd,
            cwd=str(BASE),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "DETACHED_PROCESS", 0),
            close_fds=(os.name != "nt"),
        )
    except Exception as e:  # noqa: BLE001
        _log(f"✗ riavvio LAN non riuscito: {e}")


if __name__ == "__main__":
    main()
