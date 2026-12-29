# -*- coding: utf-8 -*-
"""Fixture condivise da tutta la suite.

Il profilo di Chrome headless e' creato una volta sola e riusato da tutte le
invocazioni (test_grading, test_player_css): misurati ~70 ms risparmiati per
avvio, perche' Chrome non deve ricostruire cache e preferenze da zero. Alla
fine della sessione viene rimosso, cosi' non restano cartelle nel TEMP.

Ogni test lavora inoltre su una BASE temporanea per common/new_lesson/panel:
cosi' nessun test puo' scrivere log o file di stato nel progetto reale, anche
se dimentica di patchare i percorsi.
"""
import os
os.environ.setdefault("MINDSMITH_LLM_NO_PROBE", "1")

import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


@pytest.fixture(scope="session", autouse=True)
def _pulisci_profilo_chrome():
    """Alla fine della sessione rimuove il profilo Chrome condiviso."""
    from tools.selftest import cleanup_chrome_profile

    yield
    cleanup_chrome_profile()


@pytest.fixture(autouse=True)
def _isola_runtime(tmp_path, monkeypatch):
    """Isola log e stato runtime dentro tmp_path per ogni test."""
    import common
    import new_lesson
    import panel

    monkeypatch.setattr(common, "BASE", tmp_path)
    monkeypatch.setattr(common, "_CFG_CACHE", None)
    monkeypatch.setattr(new_lesson, "BASE", tmp_path)
    monkeypatch.setattr(new_lesson, "STATE",
                        tmp_path / "stato" / "_generated.json")
    monkeypatch.setattr(new_lesson, "LOCK",
                        tmp_path / "stato" / ".generazione.lock")
    monkeypatch.setattr(new_lesson, "_LLM_HISTORY_FILE",
                        tmp_path / "stato" / "llm_probe_history.json")
    monkeypatch.setattr(new_lesson, "LLM_CACHE_DIR", tmp_path / ".llm_cache")
    monkeypatch.setattr(new_lesson, "PROGRESS_FILE",
                        tmp_path / "stato" / ".progress.json")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "HISTORY_FILE",
                        tmp_path / "stato" / "job_history.json")
    yield
