# -*- coding: utf-8 -*-
"""Controllo ambiente prima di generare/avviare lezioni.
Uso: python src/check_env.py  (exit 0 = pronto, 1 = manca qualcosa di grave)

Bloccanti (senza questi non si parte):  Python >= 3.10, python-docx,
9router (LLM funzionante per le lezioni complete).
Avvisi (il flusso continua, con qualità ridotta): PDF, YouTube, Whisper.
"""
import importlib.metadata
import json
import os
import shutil
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
except Exception:
    pass
from common import load_config  # noqa: E402

ok = True
avvisi = 0

# Colore solo su terminale vero: in pipe/log i codici ANSI sarebbero spazzatura
# (e NO_COLOR e' lo standard per disabilitarli a mano). Il codice avvolge
# l'intera riga, cosi' i testi restano contigui per chi li cerca.
_color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def _c(code, s):
    return f"\033[{code}m{s}\033[0m" if _color else s


def bloccante(label, cond, hint=""):
    """✗ = manca qualcosa senza cui non si può generare (exit 1)."""
    global ok
    riga = ("✓ " if cond else "✗ ") + label + ("" if cond else f"  → {hint}")
    print(_c("32" if cond else "31", riga))
    if not cond:
        ok = False


def avviso(label, cond, hint=""):
    """○ = qualità/extra ridotti, ma il flusso continua."""
    global avvisi
    riga = ("✓ " if cond else "○ ") + label + ("" if cond else f"  → {hint}")
    print(_c("32" if cond else "33", riga))
    if not cond:
        avvisi += 1


print(_c("1", "=== Controllo ambiente ==="))
print(f"Python: {sys.version.split()[0]}")
bloccante("Python >= 3.10", sys.version_info >= (3, 10))


def _ver(modulo, distribuzione):
    try:
        return importlib.metadata.version(distribuzione)
    except Exception:
        try:
            m = __import__(modulo)
            return getattr(m, "__version__", "?")
        except Exception:
            return None


def _check_modulo(modulo, distribuzione, label, bloccante_=False, hint=""):
    ver = _ver(modulo, distribuzione)
    fn = bloccante if bloccante_ else avviso
    fn(f"{label} ({ver})" if ver else label, bool(ver), hint)
    return ver

_check_modulo("docx", "python-docx", "python-docx installato (lettura .docx)",
              bloccante_=True, hint="pip install -r config/requirements.txt")
_check_modulo("pypdf", "pypdf", "pypdf (materiale PDF)",
              hint="pip install -r config/requirements-extra.txt — senza, i .pdf non sono "
              "leggibili come materiale di partenza")
_check_modulo("youtube_transcript_api", "youtube-transcript-api",
              "youtube-transcript-api (trascrizioni YouTube)",
              hint="pip install -r config/requirements-extra.txt — senza, i video YouTube "
              "usano solo titolo e descrizione")
# Motore di trascrizione audio: faster-whisper su x64, whisper.cpp su ARM.
# Su ARM faster-whisper non e installabile (CTranslate2 non pubblica wheel
# win_arm64), quindi il progetto ripiega sul binario whisper.cpp.
_ver_fw = _check_modulo("faster_whisper", "faster-whisper",
                        "Whisper locale (faster-whisper)")
if not _ver_fw:
    from whisper_cpp import CACHE_DIR, MODEL_DIR, find_binary
    _bin = find_binary()
    if _bin:
        _modelli = sorted(p.stem.replace("ggml-", "")
                          for p in MODEL_DIR.glob("ggml-*.bin"))
        avviso("Whisper locale (whisper.cpp)", True)
        print("    binario: " + _bin.name + " | modelli: "
              + (", ".join(_modelli) if _modelli
                 else "nessuno (scaricato al primo uso)"))
    else:
        avviso("Whisper locale (faster-whisper oppure whisper.cpp)", False,
               "x64: pip install faster-whisper (su Python 3.15 usa whisper.cpp) | "
               "ARM: scarica "
               "whisper-bin-win-cpu-arm64.zip in "
               "%LOCALAPPDATA%\\GeneratoreLezioni\\whisper_cache\\whisper-cpp\\ "
               "(copia tutta la cartella Release: exe + DLL) — serve per MP3/M4A/WAV")

cfg = load_config()
avviso(f"Whisper: modello {cfg.get('whisper_model', 'base')}; cache in {CACHE_DIR}",
       cfg.get("whisper_model") in ("tiny", "base", "small"),
       "modello non valido: usa tiny, base o small")


def _tesseract_ok():
    """Stesso binario cercato da sources._find_tesseract e dal pannello:
    PATH, poi la posizione standard dell'installer Windows."""
    if shutil.which("tesseract"):
        return True
    pf = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe"
    return pf.is_file()


avviso("OCR immagini (Tesseract): foto con testo", _tesseract_ok(),
       "installa Tesseract-OCR per leggere il testo nelle foto; senza, "
       "le foto usano solo la visione del LLM")


print(f"Config: llm={cfg.get('llm_url')} modello={cfg.get('llm_model')} | "
      f"tema={cfg.get('theme')} | porta={cfg.get('porta')}")

import urllib.request  # noqa: E402
try:
    with urllib.request.urlopen(f"{cfg['llm_url'].rstrip('/')}/models", timeout=4) as r:
        reachable = r.status == 200
        _ids = ([m.get("id", "") for m in json.loads(r.read().decode("utf-8", "replace")).get("data", [])]
                if reachable else [])
except Exception:
    reachable = False
    _ids = []
allow_no_llm = "--allow-no-llm" in sys.argv or os.environ.get("CHECK_ENV_ALLOW_NO_LLM") == "1"
if allow_no_llm:
    avviso("9router raggiungibile (LLM per le lezioni complete)", reachable,
           "non raggiungibile in questo ambiente: generazione bloccata finché non parte")
else:
    bloccante("9router raggiungibile (LLM per le lezioni complete)", reachable,
              "avvialo: comando 9router")
if reachable and cfg.get("llm_model"):
    avviso(f"Modello 9router configurato: {cfg['llm_model']}", cfg["llm_model"] in _ids,
           "modello non tra quelli di 9router: controlla llm_model in config.json")

print(_c("1;35" if ok else "1;31",
         "=== " + ("PRONTO" if ok else "MANCA QUALCOSA DI ESSENZIALE — vedi sopra") + " ==="))
if avvisi:
    print(f"({avvisi} avviso/i non bloccanti: la qualità può essere ridotta, ma si può procedere)")
sys.exit(0 if ok else 1)
