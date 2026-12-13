# -*- coding: utf-8 -*-
"""Utilità condivise per la pipeline lezioni (senza video, player autogenerato).

- load_config(): config.json con default estesi
- setup_logging(): log su console + generazione.log
- validate_lesson(): validazione delle slide e delle attività (nessun video)
- write_report(): report.html leggibile dopo la build
"""
import json
import logging
import logging.handlers
import os
import sys
import tempfile
from pathlib import Path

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
    "llm_modelli_fallback": ["groq/openai/gpt-oss-120b", "comboact"],
    "llm_max_tokens": 8000,
    "llm_timeout": 120,
    "llm_deadline": 240,
    "llm_modo": "due_fasi",
    "llm_parallel": 4,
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
    "profilo_accessibilita": "standard",
    # IP fisso mostrato come indirizzo LAN in classe (es. "192.168.0.2"):
    # utile con router senza internet, dove l'auto-rilevamento fallisce.
    # Vuoto = rilevamento automatico.
    "lan_ip_fisso": "",
}

PROFILO_DURATE = ("breve", "standard", "approfondita")
PROFILO_LIVELLI = ("base", "intermedio", "avanzato")
PROFILO_OBIETTIVI = ("conoscenza", "comprensione", "applicazione", "analisi", "auto")
PROFILO_ACCESSIBILITA = ("standard", "bes")


def normalize_profilo(data):
    """Valida il profilo lezione (durata/livello/obiettivo Bloom/accessibilità)."""
    d = data if isinstance(data, dict) else {}
    durata = str(d.get("durata") or d.get("profilo_durata") or "standard").lower()
    livello = str(d.get("livello") or d.get("profilo_livello") or "intermedio").lower()
    obiettivo = str(d.get("obiettivo") or d.get("profilo_obiettivo") or "auto").lower()
    access = str(d.get("accessibilita") or d.get("profilo_accessibilita")
                 or "standard").lower()
    if durata not in PROFILO_DURATE:
        durata = "standard"
    if livello not in PROFILO_LIVELLI:
        livello = "intermedio"
    if obiettivo not in PROFILO_OBIETTIVI:
        obiettivo = "comprensione"
    if access not in PROFILO_ACCESSIBILITA:
        access = "standard"
    return {"durata": durata, "livello": livello, "obiettivo": obiettivo,
            "accessibilita": access}


def _clamp_int(value, default, lo, hi):
    try:
        v = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


_CFG_CACHE = None  # (cfg, mtime, path) — ricalcolata solo se il file cambia


def load_config():
    """Legge config.json. Il risultato è messo in cache per mtime del file:
    è chiamata 13+ volte per build e ogni chiamata rileggeva e riparsava il
    JSON. La semantica "leggi a caldo" resta: se il file cambia, la cache
    viene invalidata al chiamante successivo."""
    global _CFG_CACHE
    p = BASE / "config.json"
    try:
        mtime = p.stat().st_mtime
    except OSError:
        mtime = 0.0
    if _CFG_CACHE is not None and _CFG_CACHE[1] == mtime:
        return _CFG_CACHE[0]

    cfg = dict(DEFAULT_CONFIG)
    if p.exists():
        try:
            user = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(user, dict):
                cfg.update({k: v for k, v in user.items() if v is not None})
        except Exception as exc:  # config corrotto: si prosegue coi default, ma si dice
            print(f"⚠ config.json non leggibile ({exc}): uso i valori predefiniti")
    # Override da variabili d'ambiente (Docker/CI senza toccare config.json)
    for env_key, cfg_key in (
        ("LLM_URL", "llm_url"), ("LLM_MODEL", "llm_model"),
        ("LLM_API_KEY", "llm_api_key"), ("THEME", "theme"), ("PORTA", "porta"),
    ):
        if os.environ.get(env_key):
            cfg[cfg_key] = os.environ[env_key]
    # Validazione + clamp: mai crash per un valore errato in config.json
    cfg["porta"] = _clamp_int(cfg.get("porta", 8341), 8341, 1024, 65535)
    cfg["max_upload_mb"] = _clamp_int(
        cfg.get("max_upload_mb", 100), 100, 1, 200)
    cfg["llm_contesto_caratteri"] = _clamp_int(
        cfg.get("llm_contesto_caratteri", 18000), 18000, 2000, 60000)
    nmin = _clamp_int(cfg.get("num_moduli_min", 4), 4, 1, 12)
    nmax = _clamp_int(cfg.get("num_moduli_max", 7), 7, 1, 12)
    if nmin > nmax:
        nmin, nmax = nmax, nmin
    cfg["num_moduli_min"], cfg["num_moduli_max"] = nmin, nmax
    if cfg.get("theme") not in ("dark", "light"):
        cfg["theme"] = "dark"
    if cfg.get("whisper_model") not in ("tiny", "base", "small"):
        cfg["whisper_model"] = "base"
    prof = normalize_profilo(cfg)
    cfg["profilo_durata"], cfg["profilo_livello"], cfg["profilo_obiettivo"] = \
        prof["durata"], prof["livello"], prof["obiettivo"]
    _CFG_CACHE = (cfg, mtime, p)
    return cfg


def setup_logging(name="lezioni", max_bytes=2 * 1024 * 1024, backup=3):
    logfile = BASE / "generazione.log"
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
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
    quiz = matching = vf = seq = compila = scenario = errore = flashcards = glossario = 0
    classifica = 0
    workbook = 0
    for i, s in enumerate(slides):
        for b in s.get("blocks", []):
            # Il blocco arriva dall'LLM: puo' essere una lista o una stringa
            # invece di un dizionario. Senza guardia, `b["quiz"].get(...)` fa
            # AttributeError e l'eccezione ABORTA TUTTA la validazione,
            # perdendo anche gli errori raccolti fino a quel punto. Per questo
            # ogni tipo viene controllato con isinstance prima di usarlo.
            if not isinstance(b, dict):
                errs.append(f"slide {i + 1}: blocco non valido ({type(b).__name__})")
                continue
            if "quiz" in b:
                quiz += 1
                if not isinstance(b["quiz"], dict):
                    errs.append(f"slide {i + 1}: quiz malformato")
                else:
                    opts = b["quiz"].get("opts") or []
                    if len(opts) < 2:
                        errs.append(f"slide {i + 1}: quiz con meno di 2 opzioni")
                    if not any(o.get("ok") for o in opts if isinstance(o, dict)):
                        errs.append(f"slide {i + 1}: quiz senza risposta corretta")
            if "match" in b:
                matching += 1
                if not isinstance(b["match"], dict) or len(b["match"].get("pairs") or []) < 2:
                    errs.append(f"slide {i + 1}: abbinamento con meno di 2 coppie")
            if "vf" in b:
                vf += 1
                if not isinstance(b["vf"], list) or len(b["vf"]) < 2:
                    errs.append(f"slide {i + 1}: vero/falso con meno di 2 affermazioni")
                for v in (b["vf"] if isinstance(b["vf"], list) else []):
                    if not isinstance(v, dict) or not v.get("t") or not isinstance(v.get("ok"), bool):
                        errs.append(f"slide {i + 1}: affermazione vero/falso malformata")
                        break
            if "seq" in b:
                seq += 1
                if not isinstance(b["seq"], dict) or len(b["seq"].get("passi") or []) < 3:
                    errs.append(f"slide {i + 1}: sequenza con meno di 3 passi")
            if "compila" in b:
                compila += 1
                for c in (b["compila"] if isinstance(b["compila"], list) else []):
                    if (not isinstance(c, dict) or "___" not in str(c.get("frase", ""))
                            or not c.get("risposta")):
                        errs.append(f"slide {i + 1}: frase compila malformata")
                        break
            if "scenario" in b:
                scenario += 1
                sc = b["scenario"]
                if not isinstance(sc, dict) or not sc.get("situazione") \
                        or len(sc.get("opts") or []) < 2:
                    errs.append(f"slide {i + 1}: scenario incompleto")
                elif not any(o.get("ok") for o in (sc.get("opts") or [])
                             if isinstance(o, dict)):
                    errs.append(f"slide {i + 1}: scenario senza opzione corretta")
            if "errore" in b:
                errore += 1
                e0 = b["errore"]
                if not isinstance(e0, dict) or not e0.get("brano") or not e0.get("correzione"):
                    errs.append(f"slide {i + 1}: esercizio errore incompleto")
            if "flashcards" in b:
                flashcards += 1
                fc = b["flashcards"]
                if not isinstance(fc, dict) or len(fc.get("cards") or []) < 2:
                    errs.append(f"slide {i + 1}: flashcards con meno di 2 carte")
                for c in fc.get("cards", []):
                    if not isinstance(c, dict) or not c.get("t") or not c.get("d"):
                        errs.append(f"slide {i + 1}: carta flashcards malformata")
                        break
            if "classifica" in b:
                classifica += 1
                cl = b["classifica"]
                cats = cl.get("cats", []) if isinstance(cl, dict) else []
                items = cl.get("items", []) if isinstance(cl, dict) else []
                if len(cats) < 2:
                    errs.append(f"slide {i + 1}: classifica con meno di 2 categorie")
                if len(items) < 4:
                    errs.append(f"slide {i + 1}: classifica con meno di 4 elementi")
                for it in items:
                    if (not isinstance(it, dict) or not it.get("t")
                            or not isinstance(it.get("cat"), int)
                            or not (0 <= it.get("cat", -1) < len(cats))):
                        errs.append(f"slide {i + 1}: elemento classifica malformato")
                        break
            if "workbook" in b:
                # il quaderno (risposta libera) esiste nel player e viene
                # valutato, ma non era controllato: una domanda senza chiavi
                # non può mai essere data per corretta dallo studente
                workbook += 1
                for w in (b["workbook"] if isinstance(b["workbook"], list) else []):
                    if not isinstance(w, dict) or not w.get("q") or not w.get("k"):
                        errs.append(f"slide {i + 1}: domanda di quaderno malformata "
                                    "(manca la domanda o le parole chiavi)")
                        break
            if "glossario" in b:
                gl = b["glossario"]
                groups = gl.get("groups", []) if isinstance(gl, dict) else []
                nterms = sum(len(gr.get("terms", [])) for gr in groups
                             if isinstance(gr, dict))
                glossario += nterms
                if nterms < 3:
                    errs.append(f"slide {i + 1}: glossario con meno di 3 termini")
                for gr in groups:
                    if not isinstance(gr, dict) or not gr.get("terms"):
                        errs.append(f"slide {i + 1}: gruppo glossario vuoto o malformato")
                        break
                    for t in gr["terms"]:
                        if not isinstance(t, dict) or not t.get("t") or not t.get("d"):
                            errs.append(f"slide {i + 1}: voce di glossario malformata")
                            break
    stats = {
        "slide": len(slides),
        "quiz": quiz,
        "vf": vf,
        "seq": seq,
        "compila": compila,
        "scenario": scenario,
        "errore": errore,
        "flashcards": flashcards,
        "classifica": classifica,
        "workbook": workbook,
        "glossario": glossario,
        "matching": matching,
    }
    return (len(errs) == 0, errs, stats)


def write_report(out_dir, errs, stats, extra=None):
    """Scrive report.html leggibile nella cartella lezione."""
    out_dir = Path(out_dir)
    esc = lambda s: __import__("html").escape(str(s), quote=True)
    rows = "".join(f"<tr><td>{esc(k)}</td><td><b>{esc(v)}</b></td></tr>" for k, v in stats.items())
    if errs:
        err_html = "<ul>" + "".join(f"<li>{esc(e)}</li>" for e in errs) + "</ul>"
        stato = "⚠ Generata con avvisi"
    else:
        err_html = "<p>VALIDAZIONE OK — nessun errore.</p>"
        stato = "✓ Lezione pronta"
    extra_html = f"<p>{esc(extra)}</p>" if extra else ""
    css = (
        "body{font-family:'Segoe UI',system-ui,sans-serif;max-width:760px;margin:0 auto;"
        "padding:28px 22px 48px;color:#17233b;background:#f4f6fc}"
        ".top{border-bottom:3px solid #e5566f;padding-bottom:12px;margin-bottom:18px}"
        ".top h1{font-size:23px;margin:0 0 4px}"
        ".sub{margin:0;color:#5a6a8a;font-size:13px}"
        "h2{font-size:16px;margin:22px 0 8px;border-left:4px solid #e5566f;padding-left:10px}"
        "p,li{font-size:14px;line-height:1.55}"
        "table{border-collapse:collapse;width:100%;background:#fff;border-radius:12px;"
        "overflow:hidden;box-shadow:0 2px 12px rgba(28,50,95,.12)}"
        "td{padding:8px 12px;font-size:13.5px;border-bottom:1px solid #e3e9f4}"
        "td b{color:#c22e4a}"
        "a{color:#c22e4a;font-weight:700}"
        "@media print{body{background:#fff;padding:0}table{box-shadow:none}}"
    )
    html = ("<!DOCTYPE html><html lang=\"it\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>Report — {esc(out_dir.name)}</title>"
            "<style>" + css + "</style></head><body>"
            f"<header class=\"top\"><h1>{stato}</h1>"
            f"<p class=\"sub\">Lezione: {esc(out_dir.name)}</p></header>"
            f"<table>{rows}</table>"
            f"<h2>Dettagli</h2>{err_html}{extra_html}"
            "<p>Apri <a href=\"index.html\">index.html</a> per vedere la lezione.</p>"
            "</body></html>")
    write_text_atomic(out_dir / "report.html", html)
