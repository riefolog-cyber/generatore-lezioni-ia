# -*- coding: utf-8 -*-
"""Regressione: input troppo corto va rifiutato prima di creare lock/file."""

import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE))


def test_build_from_text_rifiuta_testo_troppo_corto():
    import new_lesson

    with pytest.raises(ValueError, match="troppo breve"):
        new_lesson.build_from_text("   ciao   ", title="x")


def test_build_from_topic_rifiuta_descrizione_troppo_corta():
    import new_lesson

    with pytest.raises(ValueError, match="troppo breve"):
        new_lesson.build_from_topic(" breve ")


def test_build_from_sources_tutte_fallite_errore_chiaro(monkeypatch):
    import new_lesson
    import sources

    monkeypatch.setattr(new_lesson, "_lock_build", lambda: True)
    monkeypatch.setattr(new_lesson, "_unlock_build", lambda: None)
    monkeypatch.setattr(new_lesson, "_set_progress", lambda *a, **k: None)

    def boom(_src):
        raise RuntimeError("rete giu")

    monkeypatch.setattr(sources, "extract_source", boom)

    with pytest.raises(ValueError, match="Nessuna delle fonti"):
        new_lesson.build_from_sources(["https://a.example/1", "https://b.example/2"])


def test_build_from_sources_parziale_continua(monkeypatch):
    import new_lesson
    import sources

    monkeypatch.setattr(new_lesson, "_lock_build", lambda: True)
    monkeypatch.setattr(new_lesson, "_unlock_build", lambda: None)
    monkeypatch.setattr(new_lesson, "_set_progress", lambda *a, **k: None)

    def fake_extract(src):
        if "bad" in src:
            raise RuntimeError("timeout")
        return {"title": f"Titolo {src}", "sections": [{"heading": "H", "paras": ["p"]}]}

    catturato = {}

    def fake_impl(*args, **kwargs):
        catturato["ext"] = kwargs.get("ext")
        catturato["display"] = kwargs.get("display")
        return "out", True

    monkeypatch.setattr(sources, "extract_source", fake_extract)
    monkeypatch.setattr(new_lesson, "_build_impl", fake_impl)

    out, ok = new_lesson.build_from_sources([
        "https://good.example/1",
        "https://bad.example/2",
        "https://good.example/3",
    ])

    assert ok is True
    assert out == "out"
    assert catturato["ext"]["title"]
    # la fonte fallita viene saltata ma le altre restano
    assert catturato["display"].startswith("2 fonti")
    assert len(catturato["ext"]["sections"]) == 2
