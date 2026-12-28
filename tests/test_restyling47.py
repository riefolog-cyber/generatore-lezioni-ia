# -*- coding: utf-8 -*-
"""Restyling 47: avvia.py non genera piu' lezioni dai .md del progetto,
CLI `build --topic` (parita' con la linguetta del pannello), anteprime
ignorate da git, aria-label sui campi di ricerca.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def test_avvia_esclude_i_documenti_di_progetto(tmp_path):
    import avvia
    for nome in ("LEGGIMI.md", "GUIDA_RETE_CLASSE.md", "Materiale.md", "appunti.txt"):
        (tmp_path / nome).write_text("x", encoding="utf-8")
    (tmp_path / "nota.docx").write_bytes(b"x")
    trovati = [p.name for p in avvia.materiali_cartella(tmp_path)]
    assert trovati == ["appunti.txt", "Materiale.md", "nota.docx"], trovati
    assert "LEGGIMI.md" not in trovati


def test_cli_build_topic_chiama_build_from_topic(monkeypatch):
    import new_lesson as nl
    catturato = {}
    monkeypatch.setattr(nl, "build_from_topic",
                        lambda topic, **kw: catturato.update(topic=topic, kw=kw))
    monkeypatch.setattr(nl, "build_from_source",
                        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("build_from_source non doveva partire")))
    monkeypatch.setattr(sys, "argv",
                        ["new_lesson.py", "build", "--topic=Il ciclo dell'acqua per bambini", "--bozza"])
    nl.main()
    assert catturato["topic"] == "Il ciclo dell'acqua per bambini"
    assert catturato["kw"]["bozza"] is True


def test_cli_topic_forma_con_valore_separato(monkeypatch):
    import new_lesson as nl
    catturato = {}
    monkeypatch.setattr(nl, "build_from_topic",
                        lambda topic, **kw: catturato.update(topic=topic))
    monkeypatch.setattr(sys, "argv",
                        ["new_lesson.py", "build", "--topic", "Le frazioni per la quinta elementare"])
    nl.main()
    assert catturato["topic"] == "Le frazioni per la quinta elementare"


def test_anteprime_ignorate_da_git():
    gi = (BASE / ".gitignore").read_text(encoding="utf-8")
    assert "*_anteprima.json" in gi


def test_aria_label_sui_campi_di_ricerca(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova 47", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'aria-label="Cerca nella lezione"' in html
    panel = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    assert 'aria-label="Cerca una lezione"' in panel
    assert 'aria-label="Cerca una lezione da mostrare"' in panel
