# -*- coding: utf-8 -*-
"""Utilità condivise per la pipeline lezioni (senza video, player autogenerato).

- load_config(): config.json con default estesi
- setup_logging(): log su console + generazione.log
- validate_lesson(): validazione delle slide e delle attività (nessun video)
- write_report(): report.html leggibile dopo la build
"""
import html
import json
import logging
import re
import logging.handlers
import os
import shutil
import urllib.parse
import sys
import tempfile
import time
from pathlib import Path

try:  # importato come tools.common (test, pannello)
    from .report_style import BRAND_MARK, REPORT_CSS, page_head
    from .activity_types import validate_slides_activities
except ImportError:  # tools/ e' in sys.path: import di primo livello
    from report_style import BRAND_MARK, REPORT_CSS, page_head  # type: ignore[no-redef]
    from activity_types import validate_slides_activities  # type: ignore[no-redef]

BASE = Path(__file__).resolve().parent.parent


def write_text_atomic(path, text):
    """Scrive un file di testo senza mai lasciarlo a metà.

    Scrive in un temporaneo nella stessa cartella e poi `os.replace`, che su
    Windows e su POSIX è atomico: se il processo muore (o il PC si spegne)
    durante la scrittura, il file di destinazione resta quello vecchio e
    integro invece di essere troncato. Costo ~1 ms su NTFS.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".w-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass




DEFAULT_CONFIG = {
    "llm_url": "http://localhost:20128/v1",
    "llm_model": "comboact",
    "llm_api_key": "",
    # catena di riserva se il modello principale è in cooldown/quota esaurita
    "llm_modelli_fallback": ["comboact"],
    "llm_max_tokens": 8000,
    "llm_timeout": 240,
    "llm_deadline": 600,
    "llm_modo": "due_fasi",
    "llm_parallel": 2,
    "llm_disable_token_saver": True,
    # Sforzo di ragionamento chiesto al router (auto = non inviarlo). Su comboact
    # i modelli reasoning consumano il tetto di token nel pensiero e troncano
    # il JSON: "low" lascia qualita' e libera token per la risposta.
    "llm_reasoning_effort": "low",
    "theme": "dark",
    "num_moduli_min": 4,
    "num_moduli_max": 7,
    "porta": 8341,
    "max_upload_mb": 100,
    "pin_docente": "",
    "llm_contesto_caratteri": 18000,
    "whisper_model": "base",
    "profilo_durata": "standard",
    "profilo_livello": "intermedio",
    "profilo_obiettivo": "auto",
    # IP fisso mostrato come indirizzo LAN in classe (es. "192.168.0.2"):
    # utile con router senza internet, dove l'auto-rilevamento fallisce.
    # Vuoto = rilevamento automatico.
    "lan_ip_fisso": "",
    # diagnostica LLM (usati da pannello/new_lesson; qui i default canonici)
    "llm_verify_ttl": 300,
    "llm_probe_timeout": 12,
    "llm_probe_budget_s": 45,
    "llm_history_max_kb": 256,
    "llm_audit_max_kb": 256,
}

PROFILO_DURATE = ("breve", "standard", "approfondita")
PROFILO_LIVELLI = ("base", "intermedio", "avanzato")
PROFILO_OBIETTIVI = ("conoscenza", "comprensione", "applicazione", "analisi", "auto")


def estrai_lesson_data(raw):
    """Estrae il dict LESSON_DATA da lesson-data.js (testo o bytes).

    Ritorna None se il marcatore window.LESSON_DATA manca; solleva ValueError
    se il JSON e' invalido. Unico parser per export, import, ricerca e admin.
    """
    if isinstance(raw, (bytes, bytearray)):
        raw = bytes(raw).decode("utf-8", "replace")
    m = re.search(r"window\.LESSON_DATA\s*=\s*(\{.*\})\s*;?\s*$", (raw or "").strip(), re.S)
    if not m:
        return None
    return json.loads(m.group(1))


def normalize_profilo(data):
    """Valida il profilo lezione (durata/livello/obiettivo Bloom)."""
    d = data if isinstance(data, dict) else {}
    durata = str(d.get("durata") or d.get("profilo_durata") or "standard").lower()
    livello = str(d.get("livello") or d.get("profilo_livello") or "intermedio").lower()
    obiettivo = str(d.get("obiettivo") or d.get("profilo_obiettivo") or "auto").lower()
    if durata not in PROFILO_DURATE:
        durata = "standard"
    if livello not in PROFILO_LIVELLI:
        livello = "intermedio"
    if obiettivo not in PROFILO_OBIETTIVI:
        obiettivo = "comprensione"
    return {"durata": durata, "livello": livello, "obiettivo": obiettivo}


def _clamp_int(value, default, lo, hi):
    try:
        v = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


_CFG_CACHE = None  # (cfg, mtime, path, env) — ricalcolata se file o ambiente cambiano
_ENV_OVERRIDES = (
    ("LLM_URL", "llm_url"), ("LLM_MODEL", "llm_model"),
    ("LLM_API_KEY", "llm_api_key"), ("THEME", "theme"), ("PORTA", "porta"),
)


def config_path(base=None):
    """Posizione di config.json: root (compat) oppure config/ come fallback."""
    root = Path(base) if base else BASE
    p = root / "config.json"
    if p.exists():
        return p
    alt = root / "config" / "config.json"
    if alt.exists():
        return alt
    return p


def load_config():
    """Legge config.json. Il risultato è messo in cache per mtime del file:
    è chiamata 13+ volte per build e ogni chiamata rileggeva e riparsava il
    JSON. La semantica "leggi a caldo" resta: se il file cambia, la cache
    viene invalidata al chiamante successivo.

    La chiave della cache include anche gli override d'ambiente: prima, una
    variabile impostata (o tolta) dopo la prima lettura restituiva il valore
    vecchio finché il file su disco non veniva toccato."""
    global _CFG_CACHE
    p = config_path()
    try:
        # nanosecondi: due salvataggi nello stesso secondo (impostazioni del
        # pannello) non devono leggere la configurazione vecchia dalla cache
        mtime = p.stat().st_mtime_ns
    except OSError:
        mtime = 0
    env_key = tuple(os.environ.get(env_key) or "" for env_key, _ in _ENV_OVERRIDES)
    if (_CFG_CACHE is not None and _CFG_CACHE[1] == mtime
            and _CFG_CACHE[2] == str(p) and _CFG_CACHE[3] == env_key):
        # copia: chi chiama puo' modificare il proprio dizionario senza
        # sporcare la cache condivisa
        return dict(_CFG_CACHE[0])

    cfg = dict(DEFAULT_CONFIG)
    if p.exists():
        try:
            user = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(user, dict):
                cfg.update({k: v for k, v in user.items() if v is not None})
        except Exception as exc:  # config corrotto: si prosegue coi default, ma si dice
            print(f"⚠ config.json non leggibile ({exc}): uso i valori predefiniti")
    # Override da variabili d'ambiente (Docker/CI senza toccare config.json)
    for env_key, cfg_key in _ENV_OVERRIDES:
        if os.environ.get(env_key):
            cfg[cfg_key] = os.environ[env_key]
    # Validazione + clamp: mai crash per un valore errato in config.json
    cfg["porta"] = _clamp_int(cfg.get("porta", 8341), 8341, 1024, 65535)
    cfg["max_upload_mb"] = _clamp_int(
        cfg.get("max_upload_mb", 100), 100, 1, 200)
    cfg["llm_contesto_caratteri"] = _clamp_int(
        cfg.get("llm_contesto_caratteri", 18000), 18000, 2000, 60000)
    cfg["llm_max_tokens"] = _clamp_int(cfg.get("llm_max_tokens", 8000), 8000, 256, 64000)
    cfg["llm_timeout"] = _clamp_int(cfg.get("llm_timeout", 240), 240, 180, 300)
    cfg["llm_deadline"] = _clamp_int(cfg.get("llm_deadline", 600), 600, 240, 1800)
    cfg["llm_parallel"] = _clamp_int(cfg.get("llm_parallel", 2), 2, 1, 3)
    cfg["llm_verify_ttl"] = _clamp_int(cfg.get("llm_verify_ttl", 300), 300, 30, 3600)
    cfg["llm_probe_timeout"] = _clamp_int(cfg.get("llm_probe_timeout", 12), 12, 3, 30)
    cfg["llm_probe_budget_s"] = _clamp_int(cfg.get("llm_probe_budget_s", 45), 45, 10, 120)
    cfg["llm_history_max_kb"] = _clamp_int(cfg.get("llm_history_max_kb", 256), 256, 32, 2048)
    cfg["llm_audit_max_kb"] = _clamp_int(cfg.get("llm_audit_max_kb", 256), 256, 32, 2048)
    modo = str(cfg.get("llm_modo", "due_fasi") or "due_fasi").strip().lower()
    cfg["llm_modo"] = modo if modo in ("due_fasi", "unica") else "due_fasi"
    sforzo = str(cfg.get("llm_reasoning_effort", "low") or "low").strip().lower()
    cfg["llm_reasoning_effort"] = (sforzo if sforzo in
                                   ("auto", "none", "minimal", "low", "medium", "high")
                                   else "low")
    nmin = _clamp_int(cfg.get("num_moduli_min", 4), 4, 1, 12)
    nmax = _clamp_int(cfg.get("num_moduli_max", 7), 7, 1, 12)
    if nmin > nmax:
        nmin, nmax = nmax, nmin
    cfg["num_moduli_min"], cfg["num_moduli_max"] = nmin, nmax
    theme = str(cfg.get("theme", "dark") or "dark").strip().lower()
    cfg["theme"] = theme if theme in ("dark", "light") else "dark"
    whisper = str(cfg.get("whisper_model", "base") or "base").strip().lower()
    cfg["whisper_model"] = whisper if whisper in ("tiny", "base", "small") else "base"
    cfg.pop("profilo_accessibilita", None)
    prof = normalize_profilo(cfg)
    cfg["profilo_durata"], cfg["profilo_livello"], cfg["profilo_obiettivo"] = \
        prof["durata"], prof["livello"], prof["obiettivo"]
    _CFG_CACHE = (cfg, mtime, str(p), env_key)
    return dict(cfg)


LEGACY_LOGS = ("generazione.log", "panel_errors.log", "llm_audit.log",
               "panel_req_debug.log", ".9router.log")
LEGACY_STATO = ("_generated.json", ".generazione.lock", "llm_probe_history.json",
                ".progress.json", ".player_update.json", "job_history.json",
                "lezione_in_classe.json")


def verifica_struttura(base=None):
    """Controlla che il launcher sia nella cartella completa del progetto e
    prepara le cartelle runtime (logs/, stato/)."""
    base = Path(base) if base else BASE
    launcher_dirs = (base, base.parent)
    mancanti = []
    if not any((d / "AVVIA.bat").exists() for d in launcher_dirs):
        mancanti.append("AVVIA.bat")
    mancanti += [rel for rel in ("src/panel.py", "config/requirements.txt", "tools")
                 if not (base / rel).exists()]
    if mancanti:
        raise RuntimeError(
            "Struttura del progetto incompleta (mancano: " + ", ".join(mancanti)
            + "). Tieni AVVIA.bat nella cartella principale del progetto, "
              "accanto alla cartella app/ (src/, config/, tools/).")
    (base / "logs").mkdir(parents=True, exist_ok=True)
    (base / "stato").mkdir(parents=True, exist_ok=True)


def avvisi_avvio(base=None):
    """Avvisi non bloccanti per problemi comuni di avvio."""
    base = Path(base) if base else BASE
    out = []
    venv_rel = Path(".venv") / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not (base / venv_rel).exists() and not (base.parent / venv_rel).exists():
        out.append(
            "Ambiente .venv mancante: avvia con AVVIA.bat (lo crea) oppure crea "
            ".venv e installa config/requirements.txt.")
    if not config_path(base).exists():
        out.append(
            "config.json non trovato: verranno usati i valori predefiniti. "
            "Percorsi supportati: config.json (root) oppure config/config.json.")
    legacy = [p.name for p in base.glob("*_lesson") if p.is_dir()]
    legacy += [p.name for p in base.glob("*_singola.html") if p.is_file()]
    if legacy:
        out.append(
            f"Output lezioni ancora nella root ({len(legacy)}): verranno migrati in lezioni/ "
            "al prossimo avvio del pannello, oppure spostali in lezioni/.")
    return out

def lesson_roots(base=None):
    """Root (compat) + lezioni/ se esiste."""
    base = Path(base) if base else BASE
    roots = [base]
    extra = base / "lezioni"
    if extra.is_dir():
        roots.append(extra)
    return roots


def valid_lesson_name(name):
    """Nome cartella lezione ammesso: lettere, numeri, spazi, _, -, parentesi.

    Le parentesi servono alle copie create da unique_destination
    (es. "Prova (2)_lesson"): senza, quelle lezioni non si potevano piu'
    rinominare, archiviare, eliminare o salvare in backup.
    """
    return bool(re.fullmatch(r"\w[\w ()\-]{0,99}_lesson", str(name or "")))


def unique_lesson_destination(parent, name):
    """Percorso libero mantenendo il suffisso _lesson; es. Prova (2)_lesson."""
    parent = Path(parent)
    if not (parent / name).exists():
        return parent / name
    stem = name[:-7] if name.endswith("_lesson") else name
    for n in range(2, 1000):
        cand = f"{stem} ({n})_lesson"
        if not (parent / cand).exists():
            return parent / cand
    raise ValueError("Esistono gia' troppe copie con questo nome.")


def resolve_lesson_path(base, name):
    """Percorso reale di una lezione/singolo in root o lezioni/."""
    base = Path(base) if base else BASE
    for root in lesson_roots(base):
        cand = root / name
        if cand.is_dir() and (cand / "index.html").exists():
            return cand
        if cand.is_file() and cand.name.endswith("_singola.html"):
            return cand
    return base / name


def lesson_url(base, lesson_path):
    """URL relativo /... per una lezione o singolo."""
    base = Path(base) if base else BASE
    p = Path(lesson_path)
    try:
        rel = p.resolve().relative_to(base.resolve())
        parts = [urllib.parse.quote(part, safe="") for part in rel.parts]
        if p.is_dir():
            return "/" + "/".join(parts) + "/index.html"
        return "/" + "/".join(parts)
    except Exception:
        name = urllib.parse.quote(p.name, safe="")
        if p.is_dir() or p.suffix != ".html":
            return f"/{name}/index.html"
        return f"/{name}"


def migrate_generated_to_lezioni(base=None):
    # Sposta output generati dalla root a lezioni/ (solo se destinazione libera).
    # Non distruttivo: non sovrascrive, non tocca sorgenti/config/log/stato.
    base = Path(base) if base else BASE
    dest = base / "lezioni"
    moved = []
    for p in sorted(base.glob("*_lesson")):
        if not p.is_dir():
            continue
        target = dest / p.name
        if target.exists():
            continue
        try:
            dest.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(target))
            moved.append(p.name)
        except OSError:
            continue
    for p in sorted(base.glob("*_singola.html")):
        if not p.is_file():
            continue
        target = dest / p.name
        if target.exists():
            continue
        try:
            dest.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(target))
            moved.append(p.name)
        except OSError:
            continue
    return moved



def migrate_runtime_files(base=None):
    """Sposta i file runtime delle versioni precedenti dalla radice a logs/
    e stato/. Non sovrascrive file già presenti e ignora file in uso (es.
    .9router.log con il processo 9router ancora aperto: verrà spostato al
    riavvio successivo)."""
    base = Path(base) if base else BASE
    for folder, names in (("logs", LEGACY_LOGS), ("stato", LEGACY_STATO)):
        for name in names:
            src = base / name
            dst = base / folder / name
            if not src.is_file():
                continue
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                if dst.exists():
                    # la copia nuova e' gia' presente: elimina il vecchio duplicato
                    src.unlink()
                else:
                    shutil.move(str(src), str(dst))
            except OSError:
                pass


LOG_ROTATE_NAMES = ("panel_errors.log", "maintenance_audit.log", "llm_audit.log",
                    "panel_req_debug.log", ".9router.log")
LOG_ROTATE_MAX_BYTES = 2 * 1024 * 1024
LOG_ROTATE_BACKUP = 3
LOG_ROTATE_MAX_AGE_DAYS = 30


def rotate_log_file(path, max_bytes=LOG_ROTATE_MAX_BYTES, backup=LOG_ROTATE_BACKUP):
    """Ruota un log quando supera `max_bytes` (file -> .1 -> .2 ...).

    I file aperti da un altro processo (es. .9router.log su Windows) non si
    possono rinominare: in quel caso si ignora e si riprova al prossimo
    avvio, senza mai bloccare chi chiama.
    """
    path = Path(path)
    try:
        if not path.is_file() or path.stat().st_size <= max_bytes:
            return False
    except OSError:
        return False
    try:
        for i in range(max(1, backup) - 1, 0, -1):
            src = path.with_name(f"{path.name}.{i}")
            dst = path.with_name(f"{path.name}.{i + 1}")
            if src.exists():
                try:
                    os.replace(src, dst)
                except OSError:
                    pass
        os.replace(path, path.with_name(f"{path.name}.1"))
        return True
    except OSError:
        return False


def rotate_logs(base=None, max_bytes=LOG_ROTATE_MAX_BYTES,
                backup=LOG_ROTATE_BACKUP,
                max_age_days=LOG_ROTATE_MAX_AGE_DAYS, names=None):
    """Ruota i log di `logs/` e cancella le copie ruotate troppo vecchie.

    generazione.log e' gestito da RotatingFileHandler (setup_logging): qui
    si coprono gli altri log che prima crescevano senza limite.
    """
    root = Path(base) if base is not None else BASE
    logs_dir = root / "logs"
    ruotati = []
    if not logs_dir.is_dir():
        return ruotati
    for name in (names if names is not None else LOG_ROTATE_NAMES):
        if rotate_log_file(logs_dir / name, max_bytes=max_bytes, backup=backup):
            ruotati.append(name)
    if max_age_days and max_age_days > 0:
        limite = time.time() - max_age_days * 86400
        try:
            copie = [p for p in logs_dir.iterdir()
                     if ".log." in p.name and p.name.rsplit(".", 1)[-1].isdigit()]
        except OSError:
            copie = []
        for p in copie:
            try:
                if p.is_file() and p.stat().st_mtime < limite:
                    p.unlink()
            except OSError:
                pass
    return ruotati


def setup_logging(name="lezioni", max_bytes=2 * 1024 * 1024, backup=3, base=None):
    """Log su console + <base>/logs/generazione.log.

    `base` permette a test e chiamanti con una radice diversa di scrivere il
    log nella propria cartella: prima il logger condiviso restava legato alla
    prima BASE vista e continuava a scrivere nel progetto reale.
    """
    root = Path(base) if base is not None else BASE
    migrate_runtime_files(root)
    rotate_logs(root)
    logs_dir = root / "logs"
    logfile = logs_dir / "generazione.log"
    logger = logging.getLogger(name)
    target = os.path.normcase(os.path.abspath(str(logfile)))
    file_handlers = [h for h in logger.handlers
                     if isinstance(h, logging.handlers.RotatingFileHandler)]
    if (logger.handlers and file_handlers
            and os.path.normcase(os.path.abspath(
                getattr(file_handlers[0], "baseFilename", ""))) == target):
        return logger
    if logger.handlers:
        # radice cambiata (es. test con BASE temporanea): chiudi i vecchi
        # handler invece di accumularli o di scrivere nel percorso sbagliato
        for h in list(logger.handlers):
            h.close()
            logger.removeHandler(h)
    logs_dir.mkdir(parents=True, exist_ok=True)
    logger.setLevel(logging.INFO)
    logger.propagate = False  # niente record duplicati sul root logger
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s", "%Y-%m-%d %H:%M:%S")
    fh = logging.handlers.RotatingFileHandler(
        logfile, maxBytes=max_bytes, backupCount=backup, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(sh)
    return logger


def validate_lesson(out_dir, slides):
    """Validazione del pacchetto lezione (player autogenerato, nessun video).
    `slides` = lista di dict {title, blocks}. Ritorna (ok, errori, stats)."""
    out_dir = Path(out_dir)
    errs = []
    if not (out_dir / "index.html").exists():
        errs.append("index.html mancante (player non generato)")
    if not (out_dir / "lesson-data.js").exists():
        errs.append("lesson-data.js mancante")
    # I controlli dei blocchi attività vivono nel registro unico
    # (tools/activity_types.py): qui si aggiungono solo gli errori di
    # pacchetto e si compone il dizionario delle statistiche storiche.
    errs_att, stats_att = validate_slides_activities(slides)
    errs.extend(errs_att)
    stats = {"slide": len(slides)}
    for chiave in ("quiz", "vf", "seq", "compila", "scenario", "errore",
                   "flashcards", "classifica", "workbook", "glossario",
                   "matching", "multi", "intruso", "invertita", "sondaggio"):
        stats[chiave] = stats_att.get(chiave, 0)
    return (len(errs) == 0, errs, stats)


def write_report(out_dir, errs, stats, extra=None):
    """Scrive report.html leggibile nella cartella lezione."""
    out_dir = Path(out_dir)
    esc = lambda s: html.escape(str(s), quote=True)
    rows = "".join(
        f"<tr><td>{esc(k)}</td><td><b>{esc(v)}</b></td></tr>"
        for k, v in stats.items())
    if errs:
        err_html = "<ul>" + "".join(f"<li>{esc(e)}</li>" for e in errs) + "</ul>"
        stato, stato_cls = "⚠ Generata con avvisi", " warn"
    else:
        err_html = "<p>VALIDAZIONE OK — nessun errore.</p>"
        stato, stato_cls = "✓ Lezione pronta", ""
    extra_html = f"<p>{esc(extra)}</p>" if extra else ""
    doc = (
        page_head(f"Report — {out_dir.name}")
        + f'<header class="top">{BRAND_MARK}'
        '<div class="head"><h1>Report della lezione</h1>'
        f'<p class="sub">Lezione: {esc(out_dir.name)}</p></div></header>'
        f'<p class="stato{stato_cls}">{stato}</p>'
        '<div class="tablewrap"><table><thead><tr>'
        '<th scope="col">Voce</th><th scope="col">Valore</th>'
        f'</tr></thead><tbody>{rows}</tbody></table></div>'
        f"<h2>Dettagli</h2>{err_html}{extra_html}"
        '<p class="foot">Apri <a href="index.html">index.html</a> '
        "per vedere la lezione.</p></body></html>")
    write_text_atomic(out_dir / "report.html", doc)


def lesson_titolo(lesson_dir):
    """Titolo leggibile di una lezione: il campo `titolo` in testa a
    lesson-data.js (bastano i primi 64KB: niente parsing dell'intero file),
    con ripiego sullo slug della cartella reso leggibile.

    Unico punto per hub (start_lesson) e rigenerazione (rigenera_player):
    prima le due copie divergevano (una leggeva 64KB con regex, l'altra
    parsava tutto il JSON; gli slug uscivano diversi)."""
    lesson_dir = Path(lesson_dir)
    try:
        with open(lesson_dir / "lesson-data.js", encoding="utf-8", errors="replace") as f:
            testa = f.read(65536)
        m = re.search(r'"titolo"\s*:\s*"((?:[^"\\]|\\.)*)"', testa)
        if m:
            titolo = json.loads('"' + m.group(1) + '"').strip()
            if titolo:
                return titolo[:120]
    except Exception:
        pass
    return lesson_dir.name.replace("_lesson", "").replace("_", " ")


def restyle_report(out_dir):
    """Reimpagina in livrea attuale un report.html scritto da una versione
    precedente del generatore (HTML semplice, senza foglio condiviso).

    Conserva le voci della tabella e i testi dei Dettagli (errori inclusi);
    se il file e' gia' in livrea, o non e' riconoscibile, non tocca nulla.
    Ritorna True se ha riscritto. Best-effort: in caso di dubbio lascia stare
    (lo chiama rigenera_player, che non deve mai fallire per un report)."""
    out_dir = Path(out_dir)
    path = out_dir / "report.html"
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    if "tablewrap" in raw or 'class="stato' in raw:
        return False

    def _txt(fragment):
        frag = re.sub(r"</(p|li|tr|div|h[1-6])>", "\n", fragment, flags=re.I)
        frag = re.sub(r"<[^>]+>", "", frag)
        return html.unescape(frag)

    stats = {}
    for m in re.finditer(r"<tr>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>",
                          raw, re.I | re.S):
        k = " ".join(_txt(m.group(1)).split())
        v = " ".join(_txt(m.group(2)).split())
        if k and k.lower() != "voce":
            stats[k] = v
    dettam = re.search(r"Dettagli\s*</h[1-6]>"
                       r"(.*?)(?:<p[^>]*class=\"foot\"|</body>)", raw, re.I | re.S)
    section = dettam.group(1) if dettam else ""
    errs = []
    ulm = re.search(r"<ul>(.*?)</ul>", section, re.I | re.S)
    if ulm:
        for lim in re.finditer(r"<li[^>]*>(.*?)</li>", ulm.group(1), re.I | re.S):
            t = " ".join(_txt(lim.group(1)).split())
            if t:
                errs.append(t)
    extra_raw = re.sub(r"<ul>.*?</ul>", "", section, flags=re.I | re.S)
    extra = _txt(extra_raw)
    extra = re.sub(r"VALIDAZIONE OK[^\n]*", "", extra)
    extra = re.sub(r"Apri\s+index\.html[^\n]*(?:per vedere la lezione\.?)?", "", extra)
    extra = "\n".join(line.strip() for line in extra.splitlines() if line.strip())
    if len(extra) > 4000:
        extra = extra[:4000]
    if not stats and not errs and not extra:
        return False
    try:
        write_report(out_dir, errs, stats, extra or None)
    except Exception:
        return False
    return True


def refresh_report(out_dir):
    """Riscrive report.html con la livrea ATTUALE conservando i dati.

    Copre due casi:
    - report in formato vecchio (HTML semplice): li reimpagina
      `restyle_report` come prima;
    - report GIA' in livrea ma scritti con un foglio di stile precedente
      (stessa struttura, CSS diverso): statistiche, errori ed extra si
      riestraggono dal documento e si riscrive con `write_report`.

    Ritorna True se il file e' stato riscritto. Best-effort: su qualunque
    dubbio lascia il file com'e'. Lo chiama rigenera_player insieme alla
    riscrittura del player, cosi' un "Aggiorna il player" aggiorna anche i
    report alla livrea corrente.
    """
    out_dir = Path(out_dir)
    path = out_dir / "report.html"
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    if not raw.strip():
        return False
    if "tablewrap" not in raw and 'class="stato' not in raw:
        return restyle_report(out_dir)
    if REPORT_CSS in raw:
        return False
    stats = {}
    for m in re.finditer(r"<tr><td>(.*?)</td><td><b>(.*?)</b></td></tr>", raw, re.S):
        k = " ".join(html.unescape(m.group(1)).split())
        v = " ".join(html.unescape(m.group(2)).split())
        if k:
            stats[k] = v
    dettam = re.search(r"Dettagli\s*</h2>(.*?)<p class=\"foot\"", raw, re.S)
    section = dettam.group(1) if dettam else ""
    errs = []
    ulm = re.search(r"<ul>(.*?)</ul>", section, re.S)
    if ulm:
        for lim in re.finditer(r"<li[^>]*>(.*?)</li>", ulm.group(1), re.S):
            t = " ".join(html.unescape(lim.group(1)).split())
            if t:
                errs.append(t)
    resto = re.sub(r"<ul>.*?</ul>", "", section, flags=re.S)
    resto = re.sub(r"<p>\s*VALIDAZIONE OK[^<]*</p>", "", resto)
    extra = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", resto)).split())
    if not stats and not errs and not extra:
        return False
    try:
        write_report(out_dir, errs, stats, extra[:4000] or None)
    except Exception:
        return False
    return True
