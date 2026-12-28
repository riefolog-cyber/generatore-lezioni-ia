# -*- coding: utf-8 -*-
"""Restyling 40: focus restituito alla chiusura di ricerca e QR a schermo
intero, meta theme-color sincronizzato col tema, guardia popup in stampa,
GUI tkinter in livrea scura, conteggio lezioni nell'hub.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


# --------------------------------------------------------------- player
def test_ricerca_chiude_con_focus_al_bottone():
    assert "function chiudiSearch()" in PLAYER_JS
    corpo = PLAYER_JS.split("function chiudiSearch()")[1].split("if (sbox && _btnSearch)")[0]
    assert "_btnSearch.focus()" in corpo
    # tutti i percorsi di chiusura passano da li'
    assert PLAYER_JS.count("chiudiSearch()") >= 4


def test_meta_theme_color_sincronizzato():
    corpo = PLAYER_JS.split("function applyTheme(tt)")[1].split("\n}")[0]
    assert 'meta[name="theme-color"]' in corpo
    assert "#eef2fb" in corpo and "#0b111d" in corpo


def test_stampa_avvisa_se_popup_bloccato():
    corpo = PLAYER_JS.split("function printLesson()")[1].split("document.write")[0]
    assert "if (!w)" in corpo
    assert "popup" in corpo


# --------------------------------------------------------------- pannello
def test_qr_schermo_intero_restituisce_il_focus():
    assert "_qrPrev = document.activeElement;" in PANEL_JS
    assert "if (_qrPrev && _qrPrev.focus) _qrPrev.focus();" in PANEL_JS


# --------------------------------------------------------------- hub
def test_hub_mostra_il_numero_di_lezioni(tmp_path, monkeypatch):
    import start_lesson
    dirs = []
    for nome in ("Uno_lesson", "Due_lesson"):
        d = tmp_path / nome
        d.mkdir()
        (d / "index.html").write_text("<html></html>", encoding="utf-8")
        dirs.append(d)
    monkeypatch.setattr(start_lesson, "list_lessons", lambda: list(dirs))
    html = start_lesson._hub_page()
    assert "2 lezioni · scegli la lezione da aprire" in html


# --------------------------------------------------------------- GUI
def test_gui_in_livrea_scura():
    import tkinter as tk
    try:
        root = tk.Tk()
    except tk.TclError:
        import pytest
        pytest.skip("display non disponibile")
    try:
        import app as gui
        finestra = gui.App(root)
        assert str(root.cget("bg")).lower() == "#0d1628"
        assert finestra.lb_docx.cget("background").lower() == "#0d1628"
    finally:
        root.destroy()
