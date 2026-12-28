# -*- coding: utf-8 -*-
"""Test del parsing CLI e del dispatch di new_lesson.main() (senza LLM/rete)."""
import logging
import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import new_lesson  # noqa: E402


@pytest.fixture(autouse=True)
def _no_log_file(monkeypatch):
    monkeypatch.setattr(new_lesson, "setup_logging",
                        lambda *a, **k: logging.getLogger("test_new_lesson_cli"))


def test_parse_cli_opzioni_topic_e_flag():
    args, topic, opt, flags = new_lesson._parse_cli(
        ["build", "--topic=Energia rinnovabile", "--force", "--bozza",
         "--durata=breve", "--livello=base", "--obiettivo=esame",
         "--single", "--keep-folder"])
    assert args == ["build"]
    assert topic == "Energia rinnovabile"
    assert opt("--durata") == "breve"
    assert opt("--livello") == "base"
    assert opt("--obiettivo") == "esame"
    assert opt("--no-cache") is None
    assert flags == {"force": True, "bozza": True, "no-cache": False,
                     "single": True, "keep-folder": True}


def test_parse_cli_topic_con_spazio_e_no_cache():
    args, topic, opt, flags = new_lesson._parse_cli(
        ["build", "--topic", "Storia romana", "--no-cache"])
    # `--topic` non e' una opzione `=`: il valore resta fra i posizionali,
    # esattamente come nella CLI storica, ma `topic` e' comunque riconosciuto.
    assert args == ["build", "Storia romana"]
    assert topic == "Storia romana"
    assert flags["no-cache"] is True


def test_main_build_da_topic(monkeypatch):
    chiamate = []
    monkeypatch.setattr(sys, "argv", ["new_lesson.py", "build", "--topic=Energia", "--force"])
    monkeypatch.setattr(new_lesson, "build_from_topic",
                        lambda topic, **kw: chiamate.append(("topic", topic, kw)))
    new_lesson.main()
    assert len(chiamate) == 1
    kind, topic, kw = chiamate[0]
    assert (kind, topic) == ("topic", "Energia")
    assert kw["force"] is True and kw["bozza"] is False


def test_main_build_da_url(monkeypatch):
    chiamate = []
    monkeypatch.setattr(sys, "argv", ["new_lesson.py", "build",
                                      "https://example.com/lezione", "--bozza"])
    monkeypatch.setattr(new_lesson, "build_from_source",
                        lambda src, **kw: chiamate.append((src, kw)))
    new_lesson.main()
    assert chiamate[0][0] == "https://example.com/lezione"
    assert chiamate[0][1]["bozza"] is True


def test_main_file_mancante_esce_con_errore(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["new_lesson.py", "build",
                                      str(tmp_path / "assente.docx")])
    monkeypatch.setattr(new_lesson, "build_from_source",
                        lambda *a, **k: pytest.fail("non deve generare"))
    with pytest.raises(SystemExit) as e:
        new_lesson.main()
    assert e.value.code == 1


def test_main_errore_generazione_esce_con_errore(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["new_lesson.py", "build",
                                      "https://example.com/lezione"])
    def boom(*a, **k):
        raise RuntimeError("router down")
    monkeypatch.setattr(new_lesson, "build_from_source", boom)
    with pytest.raises(SystemExit) as e:
        new_lesson.main()
    assert e.value.code == 1
