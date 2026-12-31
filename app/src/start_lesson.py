# -*- coding: utf-8 -*-
"""Server locale per le lezioni: prova le porte 8341-8350, apre il browser.
Uso:
  python src/start_lesson.py [cartella_lezione]
  python src/start_lesson.py --list   (elenca le lezioni *_lesson)
"""
import base64
import functools
import gzip
import hashlib
import html
import http.server
import io
import ipaddress
import logging
import os
import re
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
from collections import OrderedDict
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def _c(code, s):
    """Colore ANSI solo su terminale vero (come check_env/avvia/selftest)."""
    on = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    return f"\033[{code}m{s}\033[0m" if on else s

try:
    sys.path.insert(0, str(BASE / "tools"))
    from common import load_config
    from http_safety import host_allowed, safe_request_path, split_host_port
    DEFAULT_PORT = int(load_config().get("porta", 8341))
except Exception:
    DEFAULT_PORT = 8341
    # guardie non disponibili: il server fallisce chiuso (nessun file servito)
    host_allowed = safe_request_path = split_host_port = None


def _lesson_roots():
    from common import lesson_roots
    return lesson_roots(BASE)


def _lesson_url(lesson_path):
    from common import lesson_url
    return lesson_url(BASE, lesson_path)


def list_lesson_dirs():
    """Cartelle *_lesson con l'index del player, anche se i dati non ci sono.
    Cerca in root (compat) e in lezioni/."""
    seen = set()
    out = []
    for root in _lesson_roots():
        for p in sorted(root.glob("*_lesson")):
            if p.is_dir() and (p / "index.html").exists() and p.name not in seen:
                seen.add(p.name)
                out.append(p)
    return sorted(out, key=lambda p: p.name.lower())


def list_lessons():
    """Lezioni COMPLETE, cioè apribili.

    Serve anche `lesson-data.js`: il player lo carica per primo e, se manca,
    lo studente cade su un 404 e su una pagina bianca. Una build interrotta
    (Ctrl+C, rete caduta, errore in sintesi) scrive il player prima dell'audio
    e i dati solo alla fine: la cartella a meta' finiva cosi' nell'indice e
    nel pannello come se fosse pronta. Il pannello la mostra lo stesso, ma
    etichettata "incompleta" e senza link (vedi tools/lesson_admin.lesson_info).
    """
    return [p for p in list_lesson_dirs() if (p / "lesson-data.js").is_file()]


def find_port(start=DEFAULT_PORT, tries=10, host="127.0.0.1"):
    """Prima porta libera tra `start` e `start + tries`, provando a legarla
    davvero (bind): un semplice test di connessione può dare falsi positivi.
    Ritorna None se non c'è nessuna porta disponibile."""
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    return None


# ------------------------------------------------------------ cosa si serve
# La cartella di una lezione NON è solo il player: contiene anche report.html
# (le valutazioni del docente) e, a seconda di come è nata, una copia
# *_singola.html. Servire l'intera cartella esponeva quei file a chi apriva la
# lezione in LAN. Si servono solo i file che il player chiede davvero; dentro
# assets/ restano aperti i tipi usati (audio, sottotitoli, immagini).
# Niente .svg/.ico: il player disegna le icone inline e un SVG servito come
# documento può eseguire script sulla stessa origine delle lezioni.
_PLAYER_FILES = frozenset({
    "index.html", "main.css", "main.js", "lesson-data.js",
    "manifest.json", "sw.js",
})
_PLAYER_ASSET_EXT = frozenset({
    ".mp3", ".m4a", ".wav", ".ogg", ".vtt",
    ".png", ".jpg", ".jpeg", ".webp", ".gif",
})


def _player_file_allowed(url_path):
    """True se `url_path` (relativo alla radice della lezione) è un file del
    player o un asset ammesso. Query string e percentuali sono gestite qui.

    La radice e le sottocartelle non sono file: i loro elenchi sono comunque
    bloccati da `list_directory`, ma negarli già qui evita di dipendere da una
    sola guardia.
    """
    try:
        dec = urllib.parse.unquote(urllib.parse.urlparse(url_path).path)
    except Exception:
        return False
    if "\x00" in dec or "\\" in dec:
        return False
    parts = [p for p in dec.strip("/").split("/") if p]
    if not parts:
        return True
    if any(p.startswith(".") or p in ("..",) for p in parts):
        return False
    if len(parts) == 1:
        return parts[0].lower() in _PLAYER_FILES
    if parts[0].lower() != "assets" or len(parts) < 2:
        return False
    return os.path.splitext(parts[-1])[1].lower() in _PLAYER_ASSET_EXT


# ------------------------------------------------------- anti DNS-rebinding
# L'header Host deve essere un indirizzo di QUESTA macchina. Senza, un sito
# visitato dal docente può puntare il proprio dominio a 127.0.0.1 e leggere i
# file della lezione come se fosse same-origin. In LAN si accetta qualunque IP
# letterale (un'altra scheda di rete, un IP che l'auto-rilevamento non vede),
# ma mai un nome di dominio: il rebinding usa un dominio, non un IP.
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "[::1]"})
_LISTEN_PORT = None


def _lesson_host_ok(handler):
    if host_allowed is None or split_host_port is None:
        return False
    testata = handler.headers.get("Host")
    if host_allowed(testata, _LOCAL_HOSTS, _LISTEN_PORT):
        return True
    if os.environ.get("LEZIONI_LAN") != "1":
        return False
    host, porta = split_host_port(testata)
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    # Anche in LAN la porta deve essere quella del server: un IP letterale
    # con una porta diversa non è questa istanza (stessa regola dei locali).
    if _LISTEN_PORT is not None and porta and porta != str(_LISTEN_PORT):
        return False
    return True


# ------------------------------------------------------------ gzip in cache
# La compressione era rifatta a ogni richiesta: con 30 tablet in classe lo
# stesso main.js veniva compresso 30 volte, e anche le rivalidazioni (304)
# pagavano il prezzo della compressione prima di scoprire che il file non era
# cambiato. La chiave include mtime_ns e dimensione, quindi una lezione
# rigenerata invalida da sola le voci vecchie; il tetto evita di tenere in RAM
# tutto il catalogo.
_GZ_CACHE: OrderedDict = OrderedDict()
_GZ_LOCK = threading.Lock()
_GZ_MAX_BYTES = 8 * 1024 * 1024
_GZ_MAX_ENTRIES = 64


def _gzip_cached(path):
    """Byte gzip del file, riusando il risultato se il file non è cambiato."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    # File grandi: non conviene comprimere in RAM (e il tetto cache li escluderebbe).
    if st.st_size > _GZ_MAX_BYTES:
        return None
    key = (os.path.normcase(os.path.abspath(path)), st.st_mtime_ns, st.st_size)
    with _GZ_LOCK:
        cached = _GZ_CACHE.get(key)
        if cached is not None:
            _GZ_CACHE.move_to_end(key)
            # b"" e' la voce negativa: file gia' provato come non conveniente
            return cached or None
    try:
        with open(path, "rb") as f:
            body = f.read()
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=6, mtime=0) as gz:
            gz.write(body)
        payload = buf.getvalue()
    except OSError:
        return None
    with _GZ_LOCK:
        # su file piccoli il gzip può essere più grande: si memorizza la voce
        # negativa, altrimenti ogni richiesta rileggeva e ricomprimeva il file
        if len(payload) >= len(body):
            _GZ_CACHE[key] = b""
        else:
            _GZ_CACHE[key] = payload
        _GZ_CACHE.move_to_end(key)
        totale = sum(len(v) for v in _GZ_CACHE.values())
        while len(_GZ_CACHE) > _GZ_MAX_ENTRIES or totale > _GZ_MAX_BYTES:
            _, vecchio = _GZ_CACHE.popitem(last=False)
            totale -= len(vecchio)
    return payload if len(payload) < len(body) else None


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    """Come SimpleHTTPRequestHandler ma senza log per ogni richiesta, con
    compressione gzip e intestazioni di cache coerenti col versioning.

    Tre livelli, per non confondere "cambia spesso" con "cambia sempre":

    - `index.html` → `no-store`: non può mai arrivare stantio, perché è il
      documento che decide quali versioni di css/js caricare;
    - file con `?v=<sha1>` → `immutable` per un anno: l'hash cambia a ogni
      rigenerazione, quindi l'URL cambia e la cache può essere tenuta per
      sempre (seconda apertura della stessa lezione: 0 byte, prima li rileggeva
      tutti con un 304 ciascuno);
    - tutto il resto → `no-cache`: si rivalida, ma senza scaricare di nuovo
      se il file non è cambiato.

    `HTTP/1.1` (keep-alive) evita una connessione TCP nuova per ogni file:
    una lezione carica index, CSS, JS, dati, manifest e service worker, e con
    una classe intera il risparmio di handshake si sente. Tutte le risposte
    hanno un Content-Length esplicito (o sono 204/304 senza corpo).
    """

    protocol_version = "HTTP/1.1"
    # niente versione di Python nella riga Server: non serve al docente e
    # dice a un eventuale scansione quale stack sta parlando
    server_version = "Lezioni"
    sys_version = ""
    _GZIP_TYPES = {".html", ".css", ".js", ".json", ".webmanifest", ".vtt"}
    _IMMUTABLE = (".css", ".js", ".webmanifest")
    # CSP predefinita (lezioni e hub: pagine con <style>/<script> inline).
    # Il pannello la sostituisce con una a hash (vedi panel_ui.PANEL_CSP).
    _CSP_DEFAULT = (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "media-src 'self' blob:; connect-src 'self'; "
        "font-src 'self'; object-src 'none'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'")

    def send_response(self, code, message=None):
        # Con keep-alive lo stesso handler serve PIU' richieste: il registro
        # anti-duplicato delle intestazioni va azzerato a ogni risposta,
        # altrimenti dalla seconda richiesta in poi CSP, Cache-Control e
        # nosniff verrebbero soppressi come se fossero doppioni.
        self._hdr_sent = set()
        self._status_code = code
        self._has_content_length = False
        super().send_response(code, message)

    def handle_one_request(self):
        # keep-alive riusa lo stesso handler: `_gz` appartiene alla risposta
        # precedente. Senza azzerarlo, un MP3 con Range o un JSON del pannello
        # riceverebbero Content-Encoding: gzip pur non essendo compressi.
        self._gz = None
        # anche la CSP speciale del pannello vale SOLO per la sua richiesta
        self._csp_override = None
        super().handle_one_request()

    def log_message(self, *args):
        pass

    def version_string(self):
        # senza questo, `server_version + ' ' + sys_version` lascia uno
        # spazio finale nell'header Server.
        return self.server_version

    def do_POST(self):
        # Lezioni e hub sono sola lettura: non leggere un corpo che non
        # serve. send_error chiude la connessione, quindi il corpo rimasto
        # nel buffer non può essere scambiato per una richiesta successiva.
        self.close_connection = True
        self.send_error(405, "Metodo non consentito")

    def log_error(self, *args):
        pass

    def list_directory(self, path):
        """Niente elenchi di cartelle.

        `SimpleHTTPRequestHandler` li produce quando manca un index.html:
        dentro una lezione esponevano report.html, la copia *_singola.html e
        l'albero di assets/. Il player chiede file precisi, quindi un 404 è
        la risposta giusta (e non c'è modo di elencare nulla).
        """
        self.send_error(404, "Non disponibile")

    def _cache_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        # niente framing (clickjacking sul pannello) e niente Referer verso
        # l'esterno: copre lezioni, hub e — via ereditarieta' — il pannello
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Permissions-Policy",
                         "camera=(), microphone=(), geolocation=()")
        # Le risorse (font, script, CSS, QR) sono tutte della stessa origine:
        # impedisce che un altro sito le incorpori o le legga.
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        # Isolamento dell'opener: una pagina di un altro sito non puo'
        # tenere un riferimento a pannello o lezioni e pilotarlo via opener.
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        # CSP: il player e l'hub usano CSS/JS inline per scelta (un solo
        # file, nessuna richiesta extra), quindi `unsafe-inline` resta nel
        # default; il resto chiude plugin, <base> iniettati, form esterni e —
        # soprattutto — l'esfiltrazione verso altri host se un contenuto
        # riuscisse a iniettare markup. `frame-ancestors` raddoppia
        # X-Frame-Options per i browser che lo preferiscono. Il PANNELLO usa
        # la variante a hash (panel_ui.PANEL_CSP): li' `'unsafe-inline'` non
        # serve e un markup iniettato non puo' eseguire nulla.
        self.send_header("Content-Security-Policy",
                         getattr(self, "_csp_override", None) or self._CSP_DEFAULT)
        path = (getattr(self, "path", "") or "").split("?", 1)[0].lower()
        if path.endswith(".mp3"):
            self.send_header("Cache-Control", "private, no-cache")
            return
        ext = os.path.splitext(path)[1]
        if ext in self._IMMUTABLE and "?v=" in (getattr(self, "path", "") or ""):
            # URL content-hashed: la cache può essere tenuta, cambia l'URL al cambio
            self.send_header("Cache-Control", "private, max-age=31536000, immutable")
            return
        if path.endswith((".html", "/")) or not ext:
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
            return
        self.send_header("Cache-Control", "private, no-cache")

    def _vuole_gzip(self, ext):
        try:
            enc = (self.headers.get("Accept-Encoding") or "").lower()
            return "gzip" in enc and ext in self._GZIP_TYPES
        except Exception:
            return False

    def send_header(self, keyword, value):
        # Una sola Cache-Control e un solo nosniff per risposta: il pannello
        # (che eredita questo handler) ne manda gia' una sua via _json, e due
        # intestazioni omonime finivano ai client come valori duplicati.
        low = keyword.lower()
        if low == "content-length":
            self._has_content_length = True
        if low in ("cache-control", "x-content-type-options",
                   "x-frame-options", "referrer-policy", "permissions-policy",
                   "cross-origin-resource-policy", "cross-origin-opener-policy",
                   "content-security-policy", "pragma", "expires", "connection",
                   "accept-ranges"):
            sent = getattr(self, "_hdr_sent", None)
            if sent is None:
                sent = self._hdr_sent = set()
            if low in sent:
                return
            sent.add(low)
        # Con il gzip attivo Content-Length deve valere la lunghezza del corpo
        # COMPRESSO, non quella del file. Si corregge qui, sul percorso
        # standard di SimpleHTTPRequestHandler: costruire le intestazioni a
        # mano produceva una risposta che Chrome rifiutava per i fogli di stile
        # (caricati ma con ZERO regole → pagina bianca e disordinata).
        if keyword == 'Content-Length' and getattr(self, "_gz", None) is not None:
            value = str(len(self._gz))
        super().send_header(keyword, value)

    def end_headers(self):
        self._cache_headers()
        if getattr(self, "_gz", None) is None:
            # Accept-Ranges ha senso solo su risposte non compresse: i byte
            # citati dai Range sarebbero quelli codificati, non quelli del file
            self.send_header("Accept-Ranges", "bytes")
        else:
            self.send_header("Accept-Ranges", "none")
        if getattr(self, "_gz", None) is not None:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        # il redirect di SimpleHTTPRequestHandler ("/lezione" → "/lezione/")
        # non dichiara Content-Length: con HTTP/1.1 il client non saprebbe dove
        # finisce il corpo e resterebbe appeso sulla connessione keep-alive.
        # Il corpo del redirect è vuoto, quindi 0 è la lunghezza esatta.
        if (getattr(self, "_status_code", None) in (301, 302, 303, 307, 308)
                and not getattr(self, "_has_content_length", False)):
            self.send_header("Content-Length", "0")
        # se il corpo della richiesta è rimasto nel buffer (rifiuto prima di
        # leggerlo) o il client ha chiesto la chiusura, dichiararlo esplicitamente:
        # con HTTP/1.1 il client altrimenti riuserebbe una connessione sporca
        if self.close_connection:
            self.send_header("Connection", "close")
        super().end_headers()

    def send_error(self, code, message=None, explain=None):
        """Pagina di errore in livrea (mai la pagina di fabbrica dello stdlib,
        viola e in inglese): stesso foglio dell'hub, un solo sorgente di
        stile. Vale per lezioni, hub e — per ereditarieta' — pannello."""
        try:
            # lo stdlib passa il suo motivo inglese come messaggio esplicito
            # ("File not found"): per i codici in mappa vince l'italiano,
            # i nostri messaggi (gia' italiani) restano intatti
            _msg = str(message or "")
            _it = _ERROR_IT.get(code)
            _en = ("file not found", "not found", "forbidden", "bad request",
                   "unsupported method", "internal server error",
                   "range not satisfiable", "request range")
            if _it and (not _msg or _msg.strip().lower().startswith(_en)):
                reason = _it
            else:
                reason = _msg or self.responses.get(code, ("Errore",))[0]
        except Exception:
            reason = "Errore"
        reason = reason.replace("\r", " ").replace("\n", " ")
        body = _error_page(code, reason).encode("utf-8")
        # l'errore può arrivare prima di aver letto il corpo di una POST: con
        # keep-alive quei byte resterebbero nella socket e la richiesta
        # successiva leggerebbe spazzatura. Chiudere è la via sicura.
        self.close_connection = True
        try:
            self.send_response(code, reason)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except (ConnectionError, OSError):
            # client disconnesso (es. richiesta malformata chiusa subito): non
            # c'e' nulla da inviare e non va fatto rumore nei log del test/server.
            self.close_connection = True

    def send_head(self):
        """Comprime i tipi testuali se il client accetta gzip.

        main.css (57 KB) + main.js (107 KB) + lesson-data.js (22 KB) +
        index.html sono ~192 KB di testo quasi incomprimibile: gzip li porta a
        ~47 KB. Su una classe da 30 tablet è la differenza fra una lezione che
        si apre subito e una che arranca sul Wi-Fi.

        Il corpo viene compresso PRIMA di `super().send_head()`, così
        Content-Length riflette la lunghezza reale.
        """
        self._gz = None
        path = (getattr(self, "path", "") or "").split("?", 1)[0].lower()
        ext = os.path.splitext(path)[1]
        if self._vuole_gzip(ext):
            file_path = self._file_for_gzip()
            if file_path is not None:
                self._gz = _gzip_cached(file_path)
        return super().send_head()

    def copyfile(self, source, outputfile):
        try:
            if getattr(self, "_gz", None) is not None:
                outputfile.write(self._gz)
                return
            super().copyfile(source, outputfile)
        except ConnectionError:
            # client disconnesso a meta' trasferimento: non e' un errore del server.
            pass

    def _file_for_gzip(self):
        """File che SimpleHTTPRequestHandler servirebbe, senza leggerlo.

        Nessun path traversal: translate_path è già vincolata.
        """
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            path = os.path.join(path, "index.html")
        return path if os.path.isfile(path) else None

    def translate_path(self, path):
        """Blocca anche l'uscita dalla radice tramite collegamenti simbolici.

        SimpleHTTPRequestHandler normalizza '..' ma segue i link: un file
        "assets/x.mp3" che punta fuori dalla cartella verrebbe servito.
        Un percorso che risolve fuori dalla radice diventa un file
        inesistente (404).
        """
        p = super().translate_path(path)
        try:
            radice = os.path.normcase(os.path.realpath(self.directory))
            reale = os.path.normcase(os.path.realpath(p))
        except OSError:
            return p
        if reale != radice and not reale.startswith(os.path.join(radice, "")):
            return os.path.join(self.directory, "__fuori_radice__")
        return p


class _RangeHandler(_QuietHandler):
    """Serve i file MP3 con supporto Range (richieste parziali): senza, alcuni
    browser non permettono di spostare il cursore della traccia né di riprendere
    il download. Solo per l'audio, il resto va bene così com'è."""

    def do_GET(self):
        # anti-traversal prima di qualsiasi translate_path (guardia condivisa
        # con panel.py: la conclusiva del pannello non deve vivere in questo file)
        if safe_request_path is None:
            self.send_error(500, "Guardia anti-traversal non disponibile")
            return
        try:
            parsed = urllib.parse.urlparse(self.path)
            if safe_request_path(parsed.path, BASE) is None:
                self.send_error(404, "Non disponibile")
                return
        except Exception:
            self.send_error(404, "Non disponibile")
            return
        if not self.translate_path(self.path).lower().endswith(".mp3"):
            return super().do_GET()
        rng = self.headers.get("Range")
        if not rng:
            return super().do_GET()
        try:
            f = open(self.translate_path(self.path), "rb")
        except OSError:
            return super().do_GET()
        with f:
            f.seek(0, 2)
            size = f.tell()
            if size == 0:
                # file vuoto: qualunque 206 prometterebbe piu' byte di quanti
                # esistano e il browser (che si aspetta l'audio) si bloccherebbe
                # aspettando dati che non arriveranno
                self.send_error(416, "File vuoto")
                return
            # al massimo 15 cifre: un numero enorme (o 5000 cifre, che int()
            # rifiuta) non deve far esplodere la richiesta; il Range non
            # valido ricade sul file intero come prima
            m = re.fullmatch(r"bytes=(\d{0,15})-(\d{0,15})", rng.strip())
            if not m:
                return super().do_GET()
            primo, secondo = m.group(1), m.group(2)
            if primo == "" and secondo == "":
                return super().do_GET()
            if primo == "":
                # suffisso: "bytes=-500" = ULTIMI 500 byte. Prima partiva da 0
                # e serviva 0-500, cioe' l'inizio del file invece della coda.
                n = int(secondo)
                if n <= 0:
                    self.send_error(416, "Range non soddisfacibile")
                    return
                start = max(0, size - n)
                end = size - 1
            else:
                start = int(primo)
                end = int(secondo) if secondo else size - 1
                if start >= size:
                    self.send_error(416, "Range non soddisfacibile")
                    return
                end = min(end, size - 1)
            if end < start:
                self.send_error(416, "Range non soddisfacibile")
                return
            f.seek(start)
            self.send_response(206)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            if self.command != "HEAD":
                remaining = end - start + 1
                try:
                    while remaining > 0:
                        chunk = f.read(min(65536, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
                except ConnectionError:
                    self.close_connection = True


def _canonical_lezione_path(path, allowed_names):
    """Riscrive /<nome>/... -> /lezioni/<nome>/... quando il file reale sta in lezioni/.

    Compatibilita' con i vecchi link costruiti prima della migrazione in lezioni/.
    """
    try:
        dec = urllib.parse.unquote(urllib.parse.urlparse(path).path)
    except Exception:
        return path
    parts = [p for p in dec.strip("/").split("/") if p]
    if not parts or parts[0] == "lezioni":
        return path
    first = parts[0]
    if first not in allowed_names:
        return path
    if not (BASE / first).exists() and (BASE / "lezioni" / first).exists():
        new_path = "/lezioni/" + "/".join(parts)
        parsed = urllib.parse.urlparse(path)
        if parsed.query:
            new_path = new_path + "?" + parsed.query
        return new_path
    return path


def _is_safe_request_path(path, allowed_names):
    """Anti-traversal + whitelist dei file del player dentro una lezione.

    Usa la guardia condivisa `http_safety.safe_request_path`: la stessa
    logica era prima implementata qui E in panel.py, con criteri leggermente
    diversi (drift garantito). In più la conclusiva del pannello viveva in
    questo file, che ha una responsibility completamente diversa.

    Oltre a restare dentro BASE/<lezione>, il resto del path deve essere un
    file del player: report.html, *_singola.html, materiali/ e qualunque altro
    file della cartella non sono raggiungibili dall'hub.
    """
    try:
        parsed = urllib.parse.urlparse(path)
        dec = urllib.parse.unquote(parsed.path)
    except Exception:
        return False
    parts = [p for p in dec.strip("/").split("/") if p]
    if not parts:
        # "/" e "/index.html" sono gestiti dall'hub prima di arrivare qui;
        # un path di soli slash (//) non deve poter servire la radice.
        return False
    if safe_request_path is None:
        return False
    first = parts[0]
    if first == "lezioni" and len(parts) >= 2 and parts[1] in allowed_names:
        lesson_name = parts[1]
        rest = parts[2:]
        base_dir = (BASE / "lezioni" / lesson_name).resolve()
        base_root = (BASE / "lezioni").resolve()
    elif first in allowed_names:
        lesson_name = first
        rest = parts[1:]
        base_dir = (BASE / lesson_name).resolve()
        base_root = BASE.resolve()
    else:
        return False
    if not _player_file_allowed("/" + "/".join(rest)):
        return False
    target = safe_request_path(parsed.path, BASE)
    if target is None:
        return False
    try:
        # deve restare dentro la cartella lezione risolta
        target.relative_to(base_dir)
        base_dir.relative_to(base_root)
    except Exception:
        return False
    return True


class _PlayerHandler(_RangeHandler):
    """Una sola lezione: host di questa macchina e solo file del player."""

    def _guard(self):
        if not _lesson_host_ok(self):
            self.send_error(403, "Host non consentito.")
            return False
        allowed = getattr(self, "allowed_names", None)
        if allowed:
            canon = _canonical_lezione_path(self.path, allowed)
            if canon != self.path:
                self.path = canon
        if not _player_file_allowed(self.path):
            self.send_error(404, "Non disponibile")
            return False
        return True

    def do_GET(self):
        if self._guard():
            super().do_GET()

    def do_HEAD(self):
        if self._guard():
            super().do_HEAD()


_HUB_CSS_FILE = Path(__file__).resolve().parent.parent / "tools" / "hub.css"


# Motivi italiani per i codici che lo stdlib segnala da solo (file mancante,
# metodo non supportato): senza, la riga del titolo uscirebbe in inglese.
_ERROR_IT = {
    400: "Richiesta non valida",
    403: "Accesso negato",
    404: "Pagina non trovata",
    416: "Intervallo non soddisfacibile",
    500: "Errore del server",
    501: "Metodo non supportato",
}


def _error_page(code, reason):
    """Pagina di errore in livrea dell'hub (usata da send_error)."""
    titolo = f"{code} — {html.escape(str(reason))}"
    return ("<!DOCTYPE html><html lang=\"it\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>{titolo} · Lezioni</title><style>"
            + _hub_css()
            + "</style></head><body>"
            '<main class="grid"><p class="empty">'
            f"<b>{titolo}</b><br>La pagina richiesta non è disponibile.<br>"
            '<a class="op" href="/">Torna all\'elenco delle lezioni →</a>'
            "</p></main></body></html>")


# Il foglio dell'hub si legge una volta e resta in memoria finche' il file
# non cambia (mtime).
_HUB_CSS_CACHE = {"mtime": None, "css": ""}
_HUB_CSS_LOCK = threading.Lock()


def _hub_css():
    """Stili della pagina indice.

    Erano ~15 regole CSS dentro una stringa Python: non formattate, non
    ispezionabili, e un errore di sintassi non poteva essere rilevato da
    nessuno. Ora stanno in `tools/hub.css`. Il testo resta in memoria finche'
    il file non cambia (mtime): niente letture ripetute per ogni pagina.
    """
    try:
        mtime = _HUB_CSS_FILE.stat().st_mtime_ns
        if _HUB_CSS_CACHE["mtime"] == mtime:
            return _HUB_CSS_CACHE["css"]
        with _HUB_CSS_LOCK:
            if _HUB_CSS_CACHE["mtime"] == mtime:
                return _HUB_CSS_CACHE["css"]
            testo = _HUB_CSS_FILE.read_text(encoding="utf-8")
            _HUB_CSS_CACHE.update(mtime=mtime, css=testo)
            return testo
    except OSError:
        # senza il file la pagina resta usabile, solo senza stile
        return "body{font-family:system-ui,sans-serif}"


@functools.lru_cache(maxsize=8)
def hub_csp(html_text):
    """CSP a hash per l'hub.

    Come il pannello, l'indice e' un documento unico con <script> e <style>
    inline (tema, ricerca, pulsante tema). La CSP cita l'hash sha256 esatto di
    quei blocchi invece di concedere `'unsafe-inline'` a tutta la pagina: un
    markup iniettato non puo' eseguire script ne' stili propri. Se il
    documento non ha blocchi inline (test con HTML minimo) restano solo
    `'self'`.
    Il risultato e' in cache (max 8): l'HTML dell'hub e' stabile per tutta la
    sessione, quindi non si ricalcolano gli SHA-256 a ogni richiesta.
    """
    def h(testo):
        digest = hashlib.sha256(testo.encode("utf-8")).digest()
        return "'sha256-" + base64.b64encode(digest).decode("ascii") + "'"

    scripts = [h(m.group(1)) for m in
               re.finditer(r"<script>(.*?)</script>", html_text, re.S)]
    styles = [h(m.group(1)) for m in
              re.finditer(r"<style>(.*?)</style>", html_text, re.S)]
    sc = "script-src 'self'" + (" " + " ".join(scripts) if scripts else "")
    st = "style-src 'self'" + (" " + " ".join(styles) if styles else "")
    return ("default-src 'self'; " + sc + "; " + st + "; "
            "img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; "
            "font-src 'self'; object-src 'none'; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'")


@functools.lru_cache(maxsize=8)
def _hub_payload(html_text):
    """(corpo, gzip, csp) dell'indice: calcolati una volta per documento.

    Fino al giro 78 l'HTML dell'hub veniva ricompresso (e la CSP ricalcolata)
    a ogni caricamento della pagina. Il documento e' stabile per tutta la
    sessione, quindi il risultato resta in cache; la chiave e' il testo
    stesso, che cambia se l'hub cambia.
    """
    body = html_text.encode("utf-8")
    compresso = gzip.compress(body, 6, mtime=0)
    gz = compresso if len(compresso) < len(body) else None
    return body, gz, hub_csp(html_text)


def _titolo_lezione(p):
    """Titolo leggibile per l'hub (unico punto: common.lesson_titolo, prima
    duplicato qui e in rigenera_player.py con esiti diversi sugli slug)."""
    try:
        from common import lesson_titolo
        return lesson_titolo(p)
    except Exception:
        return p.name.replace("_lesson", "").replace("_", " ")


def _hub_page():
    """Pagina indice che elenca tutte le lezioni disponibili (solo quelle,
    nient'altro del progetto è esposto)."""
    lessons = list_lessons()
    # La lezione scelta per la classe resta evidenziata nell'elenco: le
    # altre restano apribili, ma il docente (e lo studente in LAN) vede
    # subito qual è quella condivisa.
    condivisa = ""
    try:
        from shared_lesson import get_shared
        condivisa = get_shared(BASE)
    except Exception:
        condivisa = ""
    # le piu' recenti in cima: chi apre l'hub in classe cerca l'ultima lezione,
    # non una in ordine alfabetico. L'ordinamento e' solo di presentazione:
    # list_lessons()/list_lesson_dirs() restano stabili per API e pannello.
    recenti = {}
    def _recente(p):
        if p in recenti:
            return recenti[p]
        try:
            ts = (p / "index.html").stat().st_mtime
        except OSError:
            ts = 0
        recenti[p] = ts
        return ts
    lessons.sort(key=_recente, reverse=True)
    parti = []
    for l in lessons:
        quando = ""
        ts = _recente(l)
        if ts:
            try:
                quando = time.strftime("%d/%m/%Y", time.localtime(ts))
            except (OSError, ValueError):
                quando = ""
        titolo = f' title="Aggiornata il {quando}"' if quando else ""
        nome = _titolo_lezione(l)
        iniziale = next((c.upper() for c in nome if c.isalnum()), "L")
        meta = f'<span class="meta">Aggiornata il {quando}</span>' if quando else ""
        in_classe = ('<span class="clstag">In classe</span>'
                     if condivisa and l.name == condivisa else "")
        parti.append(
            f'<a class="card"{titolo} href="{html.escape(_lesson_url(l))}">'
            f'<span class="ic" aria-hidden="true">{html.escape(iniziale)}</span>'
            f'<span class="body"><span class="nm">{html.escape(nome)}</span>{in_classe}{meta}</span>'
            f'<span class="op" aria-hidden="true">Apri →</span></a>')
    items = "".join(parti)
    sottotitolo = (f"{len(lessons)} lezioni · scegli la lezione da aprire"
                   if lessons else "Scegli la lezione da aprire")
    if not items:
        items = ('<p class="empty"><b>Nessuna lezione generata</b><br>'
                 "Lancia AVVIA.bat per crearne una.</p>")
    return ("<!DOCTYPE html><html lang=\"it\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1, viewport-fit=cover\">"
            "<meta name=\"theme-color\" id=\"hubtheme\" content=\"#0d1322\">"
            "<script>(function(){var t='';try{t=localStorage.getItem('panel-theme')||'';}catch(e){}"
            "if(t!=='light'&&t!=='dark'){t=(window.matchMedia&&window.matchMedia"
            "('(prefers-color-scheme: light)').matches)?'light':'dark';}"
            "document.documentElement.setAttribute('data-theme',t);"
            "var m=document.getElementById('hubtheme');"
            "if(m)m.content=t==='light'?'#eef2fa':'#0d1322';})();</script>"
            "<link rel=\"icon\" href=\"data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><rect width='24' height='24' rx='6' fill='%235b8cff'/><path fill='%23ffffff' d='M6 5.5h5.2c1.7 0 2.8.9 2.8 2.5v9.5c-.5-.7-1.3-1.1-2.4-1.1H6zm12 0h-2.6c-.6 0-1.1.1-1.4.4V17.5c.5-.7 1.3-1.1 2.4-1.1H18z'/></svg>\">"
            "<title>Lezioni disponibili</title><style>"
            + _hub_css()
            + "</style></head><body>"
            '<header class="top"><span class="mk" aria-hidden="true">'
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5c2.7-.7 5.3-.3 8 1.2 2.7-1.5 5.3-1.9 8-1.2v12c-2.7-.7-5.3-.3-8 1.2-2.7-1.5-5.3-1.9-8-1.2z"/><path d="M12 6.7v12"/></svg></span>'
            f'<div class="head"><h1>Lezioni disponibili</h1>'
            f'<div class="sub">{html.escape(sottotitolo)}</div></div>'
            '<button id="btnHubTheme" class="themebtn" type="button" '
            'aria-label="Passa al tema chiaro" title="Passa al tema chiaro">'
            '<svg class="ic-sun" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
            'aria-hidden="true"><circle cx="12" cy="12" r="4.2"/>'
            '<path d="M12 2.5v2.1M12 19.4v2.1M2.5 12h2.1M19.4 12h2.1'
            'M5.2 5.2l1.5 1.5M17.3 17.3l1.5 1.5M18.8 5.2l-1.5 1.5'
            'M6.7 17.3l-1.5 1.5"/></svg>'
            '<svg class="ic-moon" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
            'aria-hidden="true"><path d="M20.5 14.2A8.6 8.6 0 1 1 9.8 3.5 '
            '7 7 0 0 0 20.5 14.2z"/></svg></button></header>'
            '<div class="searchwrap" role="search">'
            '<svg class="sico" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="2" stroke-linecap="round" aria-hidden="true">'
            '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></svg>'
            '<input class="search" id="hubq" type="search" autocomplete="off" '
            'placeholder="Cerca una lezione…" aria-label="Cerca una lezione" '
            'aria-keyshortcuts="/" title="Premi / per cercare">'
            '<span class="sr" id="hubcount" role="status" aria-live="polite"></span>'
            '</div>'
            f'<main class="grid">{items}'
            '<p class="empty" id="hubnone" role="status" hidden>Nessuna lezione trovata: prova a cancellare la ricerca.</p></main>'
            "<script>var q=document.getElementById('hubq');"
            "var cnt=document.getElementById('hubcount');"
            "q.addEventListener('input',function(){var v=q.value.toLowerCase().trim();var vis=0;"
            "var cards=document.querySelectorAll('.grid .card');"
            "cards.forEach(function(c){var on=c.textContent.toLowerCase().indexOf(v)>-1;"
            "c.hidden=!on;if(on)vis++;});"
            "var none=document.getElementById('hubnone');"
            "if(none)none.hidden=!(cards.length&&!vis);"
            "if(cnt)cnt.textContent=cards.length?(vis+' di '+cards.length+' lezioni'):'';});"
            "q.addEventListener('keydown',function(e){if(e.key==='Escape'&&q.value){"
            "q.value='';q.dispatchEvent(new Event('input'));}"
            "if(e.key==='Enter'){var v2=document.querySelector('.grid .card:not([hidden])');"
            "if(v2){e.preventDefault();v2.click();}}});"
            "document.addEventListener('keydown',function(e){"
            "if(e.key==='/'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&document.activeElement!==q){"
            "e.preventDefault();q.focus();}});</script>"
            "<script>(function(){"
            "var b=document.getElementById('btnHubTheme');if(!b)return;"
            "var m=document.getElementById('hubtheme');"
            "function paint(t){"
            "document.documentElement.setAttribute('data-theme',t);"
            "var l=t==='light'?'Passa al tema scuro':'Passa al tema chiaro';"
            "b.setAttribute('aria-label',l);b.title=l;"
            "if(m)m.content=t==='light'?'#eef2fa':'#0d1322';}"
            "paint(document.documentElement.getAttribute('data-theme')==='light'"
            "?'light':'dark');"
            "b.addEventListener('click',function(){"
            "var t=document.documentElement.getAttribute('data-theme')==='light'"
            "?'dark':'light';"
            "try{localStorage.setItem('panel-theme',t);}catch(e){}"
            "paint(t);});"
            "window.addEventListener('storage',function(e){"
            "if(e.key==='panel-theme'&&(e.newValue==='light'||e.newValue==='dark'))"
            "paint(e.newValue);});})();</script>"
            '</body></html>')


class _HubBaseHandler(_QuietHandler):
    """Hub: pagina indice in memoria + solo file del player nelle lezioni."""

    hub_html = ""
    allowed: frozenset = frozenset()

    @staticmethod
    def _is_hub_path(path):
        try:
            return urllib.parse.urlparse(path).path in ("/", "/index.html")
        except Exception:
            return False

    def _write_hub(self):
        # corpo, gzip e CSP arrivano dalla cache per documento (_hub_payload):
        # l'hub non viene ricompresso a ogni caricamento
        body, compresso, csp = _hub_payload(self.hub_html)
        # CSP a hash: l'indice ha script e stile inline, l'hash esatto evita
        # di concedere 'unsafe-inline' a tutta la pagina
        self._csp_override = csp
        try:
            accetta_gzip = "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
        except Exception:  # noqa: BLE001
            accetta_gzip = False
        if accetta_gzip and compresso is not None:
            payload = compresso
        else:
            payload, compresso = body, None
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Vary", "Accept-Encoding")
        if compresso is not None:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(payload)
            except ConnectionError:
                self.close_connection = True

    def do_GET(self):
        if not _lesson_host_ok(self):
            self.send_error(403, "Host non consentito.")
            return
        if self._is_hub_path(self.path):
            self._write_hub()
            return
        canon = _canonical_lezione_path(self.path, self.allowed)
        if canon != self.path:
            self.path = canon
        if not _is_safe_request_path(self.path, self.allowed):
            self.send_error(404, "Non disponibile")
            return
        super().do_GET()

    def do_HEAD(self):
        if not _lesson_host_ok(self):
            self.send_error(403, "Host non consentito.")
            return
        if self._is_hub_path(self.path):
            self._write_hub()
            return
        canon = _canonical_lezione_path(self.path, self.allowed)
        if canon != self.path:
            self.path = canon
        if not _is_safe_request_path(self.path, self.allowed):
            self.send_error(404, "Non disponibile")
            return
        super().do_HEAD()


def serve(lesson_dir=None, port=None):
    global _LISTEN_PORT
    # All'avvio riallinea automaticamente player e HTML singoli già prodotti
    # se il player/export è cambiato (fix di compatibilità compresi).
    try:
        import rigenera_player
        rigenera_player.ensure_updated(BASE, log=print)
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "riallineamento player non riuscito: %s: %s",
            type(e).__name__, str(e)[:160])
    if lesson_dir is None:
        lessons = list_lessons()
        if not lessons:
            print(_c("31", "Nessuna lezione trovata. Genera prima una lezione."))
            sys.exit(1)
        lesson_dir = lessons[0].name
        if len(lessons) > 1:
            print(f"  ({len(lessons)} lezioni trovate: la pagina iniziale è l'indice)")
            lesson_dir = None
    if lesson_dir is not None:
        lesson = BASE / lesson_dir
        if not (lesson / "index.html").exists():
            lesson = BASE / "lezioni" / lesson_dir
        if not lesson.exists():
            print(_c("31", f"ERRORE: cartella {lesson_dir} non trovata."))
            lessons = list_lessons()
            if lessons:
                print("Lezioni disponibili:")
                for l in lessons:
                    print(f"  - {l.name}")
            sys.exit(1)
    # Listen su tutte le interfacce solo se richiesto esplicitamente, come il
    # pannello: senza LEZIONI_LAN=1 il server resta irraggiungibile dalla rete.
    host = "0.0.0.0" if os.environ.get("LEZIONI_LAN") == "1" else "127.0.0.1"
    port = port or find_port(host=host)
    if port is None:
        print(f"ERRORE: nessuna porta libera tra {DEFAULT_PORT} e "
              f"{DEFAULT_PORT + 9} (tutte occupate). Chiudi gli altri server "
              "e riprova, oppure imposta un'altra porta in config.json.")
        sys.exit(1)
    # la guardia Host confronta anche la porta: impostarla PRIMA di creare il
    # server evita che la prima richiesta (browser appena aperto) arrivi
    # mentre il valore è ancora None
    _LISTEN_PORT = port
    if lesson_dir is None:
        # hub: indice delle lezioni, i link puntano alle singole cartelle.
        # Sicurezza: vengono esposte SOLO le cartelle *_lesson; qualsiasi altro
        # file del progetto (config.json, sorgenti, log, .git…) risponde 404.
        _allowed = {l.name for l in list_lessons()}
        url = f"http://localhost:{port}/"
        print(_c("1;35", "=" * 60))
        print(_c("1;35", "  Indice lezioni (hub)"))
        print(_c("1;35", f"  URL: {url}"))
        print(_c("1;35", "  Premi CTRL+C per fermare il server."))
        print(_c("1;35", "=" * 60))
        hub = _hub_page()

        class _HubHandler(_HubBaseHandler):
            hub_html = hub
            allowed = frozenset(_allowed)

        handler_cls = _HubHandler
        directory = str(BASE)
    else:
        url = f"http://localhost:{port}/index.html"
        print(_c("1;35", "=" * 60))
        print(_c("1;35", f"  Lezione: {lesson_dir}"))
        print(_c("1;35", f"  URL: {url}"))
        print(_c("1;35", "  Premi CTRL+C per fermare il server."))
        print(_c("1;35", "=" * 60))
        handler_cls = _PlayerHandler
        directory = str(lesson)
    handler = functools.partial(handler_cls, directory=directory)
    # prima si lega la porta, poi si apre il browser: nessuna corsa al primo
    # caricamento (il server è già in ascolto quando la pagina viene aperta)
    httpd = http.server.ThreadingHTTPServer((host, port), handler)
    # Solo con il bind LAN l'indirizzo di rete è davvero raggiungibile: prima
    # veniva stampato comunque, ma il server ascoltava su 127.0.0.1 e i tablet
    # non si collegavano.
    if host == "0.0.0.0":
        try:
            # `with`: se connect() fallisce il socket non restava aperto
            # (stessa correzione gia' fatta in panel._local_ips)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as _s:
                _s.connect(("8.8.8.8", 80))
                _ip = _s.getsockname()[0]
        except Exception:
            _ip = None
        if _ip and not _ip.startswith("127."):
            print(f"  Da tablet/telefono sulla stessa rete Wi-Fi: http://{_ip}:{port}/")
    # LEZIONI_NO_BROWSER=1 salta l'apertura del browser (avvio automatico,
    # servizi, test): il server parte comunque.
    if os.environ.get("LEZIONI_NO_BROWSER") != "1":
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServer fermato.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except Exception:
        pass
    args = sys.argv[1:]
    if args and args[0] == "--list":
        for l in list_lessons():
            print(l.name)
    else:
        name = args[0] if args else None
        # senza argomento: se c'è una sola lezione la serve diretta,
        # con più lezioni mostra l'indice
        serve(name)
