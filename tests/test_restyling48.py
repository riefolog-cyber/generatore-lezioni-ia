# -*- coding: utf-8 -*-
"""Restyling 48: esempi cliccabili + contatore nella linguetta Argomento,
Invio nella ricerca del player apre il primo risultato.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")


def test_chip_esempi_nella_linguetta_argomento():
    assert PANEL_HTML.count("topic-chip") >= 3
    assert 'id="topicCount"' in PANEL_HTML
    assert ".topic-chips" in PANEL_CSS
    assert "querySelectorAll('.topic-chip')" in PANEL_JS
    assert "ta.value = c.dataset.topic" in PANEL_JS
    assert "'/2000'" in PANEL_JS


def test_invio_ricerca_primo_risultato():
    corpo = PLAYER_JS.split("addEventListener('keydown', e => {\n  if (e.key !== 'Enter') return;")[1]
    assert "querySelector('#sres button')" in corpo.split("function runSearch")[0]
