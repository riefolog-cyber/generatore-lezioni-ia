# -*- coding: utf-8 -*-
"""Giro 85: review — thread safety di UPLOADED e cache info lezioni, rotazione log.

- pannello: UPLOADED e _LESSON_INFO_CACHE protetti da lock (una sola
  scrittura/lettura alla volta); _resolve_source registra sotto lock;
- pannello: panel_errors.log ruota quando supera il tetto (niente crescita
  senza limite su installazioni di lunga durata).
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_upload_e_cache_info_sotto_lock():
    assert "_UPLOADS_LOCK = threading.Lock()" in PANEL
    assert "with _UPLOADS_LOCK:" in PANEL
    assert "_LESSON_INFO_CACHE_LOCK = threading.Lock()" in PANEL
    assert "with _LESSON_INFO_CACHE_LOCK:" in PANEL


def test_flog_ruota_il_log():
    assert "_FLOG_MAX_BYTES" in PANEL
    assert "splitlines()[-1000:]" in PANEL


def test_leggimi_menziona_review_85():
    assert "Restyling 85" in LEGGIMI