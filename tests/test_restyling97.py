# -*- coding: utf-8 -*-
"""Giro 97: restyling "Rivista" + ascolto continuo + review.

- layer 97 sui quattro fogli: impaginazione da rivista con testata a banda
  d'accento, titoli serif corsivi, goccia sul primo paragrafo, schede con
  filetto laterale e paginazione a pillola;
- nuova funzionalità "Ascolta lezione": legge dalla slide corrente fino alla
  fine, avanza da sola saltando le slide senza testo e si ferma cambiando
  slide o premendo di nuovo;
- review: il download dei log invia Cache-Control: no-store.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT_CSS = (BASE / "tools" / "report_style.py").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
PANEL_SRC = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK = "restyling 97 — Rivista"


def _layer(testo):
    return testo.split(MARK, 1)[1]


def test_rivista_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK in testo
    assert "Restyling 97" in LEGGIMI and "Rivista" in LEGGIMI


def test_layer_97_pulito_e_stampabile():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _layer(testo)
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        pref = coda.count("-webkit-backdrop-filter")
        non_pref = coda.count("backdrop-filter") - pref
        assert pref == non_pref, (pref, non_pref)


def test_rivista_ha_una_identita_propria():
    player = _layer(PLAYER_CSS)
    panel = _layer(PANEL_CSS)
    hub = _layer(HUB_CSS)
    report = _layer(REPORT_CSS)
    assert "font-style:italic" in player and "font-style:italic" in panel
    assert "font-style:italic" in hub and "font-style:italic" in report
    assert "#slide > p:first-of-type::first-letter" in player
    assert "border-left:6px solid var(--accent)" in player
    assert "#dots button.on{width:24px" in player
    assert "border-left:6px solid var(--accent)" in panel
    assert "border-top:4px solid var(--accent)" in panel
    assert "border-left:5px solid var(--accent)" in hub
    assert "border-left:4px solid var(--accent)" in report


def test_ascolta_lezione_continua():
    assert 'id="btnListen"' in TEMPLATE
    assert "Ascolta lezione" in TEMPLATE
    assert "btnListen" in PLAYER_JS
    assert "const NOMI = { btnSpeak: 'Ascolta slide', btnListen: 'Ascolta lezione' };" in PLAYER_JS
    assert "if (bAll) bAll.hidden = false;" in PLAYER_JS
    assert "if (bAll) bAll.onclick = () => leggi(bAll, true);" in PLAYER_JS
    assert "function leggi(btn, continua)" in PLAYER_JS
    assert "function testoAvanti()" in PLAYER_JS
    assert "while (!text && cur < LAST)" in PLAYER_JS
    assert "SPEAK_STOP = null;" in PLAYER_JS
    assert "Lettura della lezione terminata." in PLAYER_JS
    assert "Lettura della lezione avviata: premi di nuovo per fermare." in PLAYER_JS
    # le garanzie del giro 94 restano
    assert "if (SPEAK_STOP) SPEAK_STOP();" in PLAYER_JS
    assert "if (!synth || typeof SpeechSynthesisUtterance === 'undefined') { b.hidden = true; return; }" in PLAYER_JS


def test_log_download_senza_cache():
    i = PANEL_SRC.find("def _logs_download")
    assert i > 0
    seg = PANEL_SRC[i:i + 7000]
    assert '"Content-Type", "application/zip"' in seg
    assert '"Cache-Control", "no-store"' in seg
    assert seg.index('"Cache-Control", "no-store"') < seg.index('"Content-Length"')
