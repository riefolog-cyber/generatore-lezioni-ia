# -*- coding: utf-8 -*-
"""Giro 86: review — thread safety dei globali in sources.py.

- `_OCR_LINGUE` protetto da lock (una sola esecuzione di Tesseract alla volta);
- `_WHISPER_MODEL`/`_WHISPER_BACKEND` assegnati sotto il lock delle
  cache dei modelli Whisper (niente scritture sovrapposte da job paralleli);
- `_TRANSCRIBE_PROGRESS` protetto da lock (set atomico).
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

SOURCES = (BASE / "tools" / "sources.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_ocr_lingue_sotto_lock():
    assert "_OCR_LINGUE_LOCK = threading.Lock()" in SOURCES
    assert "with _OCR_LINGUE_LOCK:" in SOURCES


def test_whisper_globals_sotto_lock():
    # le assegnazioni di _WHISPER_MODEL/_WHISPER_BACKEND devono stare dentro
    # il blocco `with _WHISPER_MODELS_LOCK:`, non dopo
    for backend in ("faster-whisper", "whisper", "whisper-cpp"):
        blocco = SOURCES.split(f'_WHISPER_MODELS[name] = (model, "{backend}")', 1)[1]
        # la riga successiva (fino a return) deve contenere l'assegnazione
        righe = blocco.split("\n", 3)
        assert any("_WHISPER_MODEL, _WHISPER_BACKEND = model" in r for r in righe[:3]), backend


def test_transcribe_progress_sotto_lock():
    assert "_TRANSCRIBE_PROGRESS_LOCK = threading.Lock()" in SOURCES
    assert "with _TRANSCRIBE_PROGRESS_LOCK:" in SOURCES


def test_leggimi_menziona_review_86():
    assert "Restyling 86" in LEGGIMI