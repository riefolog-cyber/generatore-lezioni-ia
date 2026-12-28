# -*- coding: utf-8 -*-
"""Test isolati sulla policy di uscita di avvia.main() (nessun server/rete)."""
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import avvia  # noqa: E402
import common  # noqa: E402
import new_lesson  # noqa: E402
import start_lesson  # noqa: E402


@pytest.fixture
def avvio_mock(monkeypatch):
    aperti = []

    def _setup(docs, build, lessons):
        monkeypatch.setattr(sys, "argv", ["avvia.py"])
        monkeypatch.setattr(avvia, "have", lambda module: True)
        monkeypatch.setattr(avvia, "materiali_cartella", lambda: list(docs))
        monkeypatch.setattr(new_lesson, "ensure_llm", lambda timeout=45: True)
        monkeypatch.setattr(new_lesson, "build_from_source", build)
        monkeypatch.setattr(common, "setup_logging",
                            lambda *a, **k: logging.getLogger("test_avvia_failfast"))
        monkeypatch.setattr(start_lesson, "list_lessons",
                            lambda: [SimpleNamespace(name=n) for n in lessons])
        monkeypatch.setattr(start_lesson, "serve", lambda name: aperti.append(name))
        return aperti

    return _setup


def test_failfast_se_errori_e_nessuna_nuova_lezione(avvio_mock):
    aperti = avvio_mock([Path("Nuovo.docx")],
                        lambda src, **kw: (_ for _ in ()).throw(RuntimeError("LLM down")),
                        ["Vecchia_lesson"])
    with pytest.raises(SystemExit) as e:
        avvia.main()
    assert e.value.code == 1
    assert aperti == []


def test_failfast_se_generazione_saltata_da_lock(avvio_mock):
    aperti = avvio_mock([Path("Nuovo.docx")], lambda src, **kw: (None, False),
                        ["Vecchia_lesson"])
    with pytest.raises(SystemExit) as e:
        avvia.main()
    assert e.value.code == 1
    assert aperti == []


def test_apre_se_almeno_una_nuova_lezione_riesce(avvio_mock):
    def build(src, **kw):
        return ("Nuovo_lesson", src.name == "Buono.docx")

    aperti = avvio_mock([Path("Cattivo.docx"), Path("Buono.docx")], build, ["Vecchia_lesson"])
    avvia.main()
    assert aperti == ["Vecchia_lesson"]


def test_apre_lezione_esistente_se_non_ci_sono_materiali(avvio_mock):
    def non_chiamare(*a, **k):
        raise AssertionError("build_from_source non deve essere chiamato")

    aperti = avvio_mock([], non_chiamare, ["Vecchia_lesson"])
    avvia.main()
    assert aperti == ["Vecchia_lesson"]


def test_esce_con_errore_se_non_esiste_alcuna_lezione(avvio_mock):
    aperti = avvio_mock([], lambda *a, **k: None, [])
    with pytest.raises(SystemExit) as e:
        avvia.main()
    assert e.value.code == 1
    assert aperti == []

def test_blocca_se_llm_non_disponibile(monkeypatch):
    """Nuovo requisito: senza LLM funzionante non si genera nulla."""
    aperti = []
    monkeypatch.setattr(sys, "argv", ["avvia.py"])
    monkeypatch.setattr(avvia, "have", lambda module: True)
    monkeypatch.setattr(avvia, "materiali_cartella", lambda: [Path("Nuovo.docx")])
    monkeypatch.setattr(new_lesson, "ensure_llm", lambda timeout=45: False)
    monkeypatch.setattr(new_lesson, "build_from_source",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("non deve generare")))
    monkeypatch.setattr(common, "setup_logging",
                        lambda *a, **k: logging.getLogger("test_avvia_failfast"))
    monkeypatch.setattr(start_lesson, "list_lessons", lambda: [])
    monkeypatch.setattr(start_lesson, "serve", lambda name: aperti.append(name))
    with pytest.raises(SystemExit) as e:
        avvia.main()
    assert e.value.code == 1
    assert aperti == []
