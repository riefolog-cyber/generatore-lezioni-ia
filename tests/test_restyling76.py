# -*- coding: utf-8 -*-
"""Giro 76: Ctrl+Invio anche nel campo dei link del pannello.

Il campo «Da argomento» gia' inviava con Ctrl+Invio; il campo dei link (la
scheda più usata) no. Ora la scorciatoia vale per entrambi, con il
suggerimento nel testo e nel title del pulsante.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")


def test_ctrl_invio_nel_campo_link():
    blocco = PANEL_JS.split("const _urlTa = $('#url');")[1].split("});")[0]
    assert "e.ctrlKey || e.metaKey" in blocco
    assert "$('#btnUrl')" in blocco
    assert "b.click()" in blocco


def test_suggerimento_e_title_del_link():
    assert "Ctrl+Invio nel campo genera direttamente." in PANEL_HTML
    assert 'title="Genera da link (Ctrl+Invio nel campo)"' in PANEL_HTML
