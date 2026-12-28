# -*- coding: utf-8 -*-
"""Restyling 39: modalita' Concentrazione del player, aria-live sui feedback
delle attivita', media query forced-colors/reduced-transparency, Copia log
nel pannello, testo GUI senza residui vocali.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")


# --------------------------------------------------------------- concentrazione
def test_concentrazione_nel_template_e_nel_js(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova 39", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'id="btnCalm"' in html and 'id="btnCalmExit"' in html
    assert "concentrazione (Esc per uscire)" in html
    assert "function vaiConcentrazione(on)" in PLAYER_JS
    assert "e.key === 'c'" in PLAYER_JS
    # due guardie: esame (timer visibile) e BES/DSA (menu a portata di mano)
    corpo = PLAYER_JS.split("function vaiConcentrazione(on)")[1].split("const _btnCalm")[0]
    assert "lessonMode === 'exam'" in corpo
    assert "&& BES" in corpo


def test_css_concentrazione_nasconde_anche_da_tastiera():
    assert "html.calm header" in PLAYER_CSS
    # visibility (non solo opacity): i bottoni nascosti escono dalla tab order
    blocco = PLAYER_CSS.split("html.calm header")[1].split("}")[0]
    assert "visibility: hidden" in blocco
    assert "pointer-events: none" in blocco
    assert "#btnCalmExit" in PLAYER_CSS


def test_esc_esce_dalla_concentrazione_in_entrambi_i_rami():
    assert PLAYER_JS.count("vaiConcentrazione(false)") >= 2


# --------------------------------------------------------------- aria-live
def test_feedback_annunciati_agli_screen_reader():
    assert "setAttribute('aria-live', 'polite')" in PLAYER_JS
    sweep = PLAYER_JS.split("setAttribute('aria-live', 'polite')")[0].split("querySelectorAll('.fb")[-1]
    for cls in (".vffb", ".seqmsg", ".cmpmsg", ".clmsg", ".wbkmsg"):
        assert cls in sweep, cls


# --------------------------------------------------------------- media a11y
def test_media_accessibilita_di_sistema():
    assert "@media (forced-colors: active)" in PLAYER_CSS
    assert "-webkit-text-fill-color: CanvasText" in PLAYER_CSS
    assert "@media (prefers-reduced-transparency: reduce)" in PLAYER_CSS
    assert "@media (forced-colors: active)" in PANEL_CSS
    assert "@media (prefers-reduced-transparency: reduce)" in PANEL_CSS
    hub = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
    assert "forced-colors:active" in hub


# --------------------------------------------------------------- pannello/gui
def test_copia_log_nel_pannello():
    html = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    assert 'id="btnCopyLog"' in html
    assert "navigator.clipboard.writeText" in PANEL_JS


def test_gui_senza_residui_vocali():
    src = (BASE / "src" / "app.py").read_text(encoding="utf-8")
    assert "(profilo, voce," not in src
