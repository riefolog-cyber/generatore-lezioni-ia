# -*- coding: utf-8 -*-
"""Giro 78: restyling "Inchiostro, finiture" + review e follow-up.

- layer 78 in coda ai quattro fogli: attività con filetto d'accento a
  sinistra, opzioni e flashcard piatte, mappa e pallini senza bagliori,
  tessere e frecce squadrate; niente color-mix o animazioni nuove;
- performance: via le due animazioni infinite rimaste (icona che fluttua nel
  player, medaglia del riepilogo) e il pulsante di stato del pannello che
  animava box-shadow a ogni frame (repaint continuo);
- accessibilita': terra principale dichiarata su pannello (role=main) e hub
  (<main class="grid">); il tasto "/" porta alla ricerca dell'hub;
- test: contiene anche le verifiche dei contratti dei giri precedenti.
"""
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
START = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
MARK = "restyling 78 — Inchiostro, finiture"
MARK_HUB = "restyling 78 — Inchiostro, finiture"


def _layer(css, mark=MARK):
    assert mark in css
    parte = css.split(mark, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return re.sub(r"/\*.*?\*/", "", parte, flags=re.S)


def test_restyling_78_presente_sulle_quattro_superfici():
    from tools import report_style
    for css, mark in ((PLAYER_CSS, MARK), (PANEL_CSS, MARK),
                      (HUB_CSS, MARK_HUB), (report_style.REPORT_CSS, MARK)):
        coda = _layer(css, mark)
        assert coda.count("{") == coda.count("}"), "graffe sbilanciate nel layer 78"
        assert "@media print" in coda
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda


def test_finiture_player_piatte():
    coda = _layer(PLAYER_CSS)
    assert "#slide .classify{border-left:3px solid var(--accent)}" in coda
    assert ".flash::before, #slide .classify::before{display:none}" in coda
    assert ".opt{background:var(--card);box-shadow:none}" in coda
    assert ".opt.correct:hover{background:rgba(40,180,100,.12);border-color:var(--ok)}" in coda
    assert ".opt.wrong:hover{background:rgba(230,70,70,.10);border-color:var(--ko)}" in coda
    assert ".fcard .fcfront{background:var(--card)}" in coda
    assert "#dots button.done.on{background-image:none;background-color:var(--accent)}" in coda
    assert "#map .stico{border-radius:8px;background:var(--card);border:1px solid var(--hair);box-shadow:none}" in coda
    assert "@media (forced-colors:active)" in coda


def test_finiture_pannello_hub_report():
    coda = _layer(PANEL_CSS)
    assert ".ltile{border-radius:6px;background:var(--accent);box-shadow:none;" in coda
    assert ".chip{border-radius:6px;background:var(--card2)}" in coda
    assert "#deps .chip{border-radius:6px}" in coda
    assert ".bigbtn{border-radius:10px;background:var(--accent);box-shadow:none;filter:none}" in coda
    coda = _layer(HUB_CSS)
    assert ".grid .card::after{\n  width:26px;height:26px;border-radius:6px;" in coda
    assert ".grid .card:hover{transform:none}" in coda
    from tools import report_style
    coda = _layer(report_style.REPORT_CSS)
    assert "li::marker{color:var(--accent)}" in coda


def test_animazioni_infinite_rimosse():
    # l'icona della slide e la medaglia del riepilogo non fluttuano piu'
    assert "floaty" not in PLAYER_CSS
    assert "animation: rise .5s both;" in PLAYER_CSS
    # la pillola di stato del pannello non anima box-shadow a ogni frame
    assert "statusPulse" not in PANEL_CSS
    assert "@keyframes statusPulse" not in PANEL_CSS


def test_terra_principale_e_scorciatoia_hub():
    assert '<div class="wrap" role="main">' in PANEL_HTML
    import start_lesson as sl
    html = sl._hub_page()
    assert '<main class="grid">' in html and "</main>" in html
    assert 'aria-keyshortcuts="/"' in html
    assert "Premi / per cercare" in html
    assert ("if(e.key==='/'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&document.activeElement!==q){"
            in START)
    assert "e.preventDefault();q.focus();}});" in START
    # la pagina di errore ha lo stesso riferimento principale
    err = sl._error_page(404, "Non trovata")
    assert '<main class="grid">' in err and "</main>" in err


def test_hub_scorciatoia_non_rompe_esc_e_csp():
    import start_lesson as sl
    html = sl._hub_page()
    # i contratti dei giri scorsi restano validi
    assert "if(e.key==='Escape'&&q.value)" in html
    assert "q.dispatchEvent(new Event('input'))" in html
    csp = sl.hub_csp(html)
    assert "sha256-" in csp and "'unsafe-inline'" not in csp
