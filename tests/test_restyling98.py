# -*- coding: utf-8 -*-
"""Giro 98: restyling "Quiete" — rifinitura calma e leggibile."""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT_CSS = (BASE / "tools" / "report_style.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK = "restyling 98 — Quiete"


def _layer(testo):
    return testo.split(MARK, 1)[1]


def test_quiete_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK in testo
    assert "Restyling 98" in LEGGIMI and "Quiete" in LEGGIMI


def test_layer_98_pulito_e_stampabile():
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


def test_quiete_migliora_lettura_touch_e_stati():
    player = _layer(PLAYER_CSS)
    panel = _layer(PANEL_CSS)
    hub = _layer(HUB_CSS)
    report = _layer(REPORT_CSS)
    # colonna centrata e misura di lettura
    assert "#slide{\n  max-width:900px;margin:0 auto" in player
    assert "#slide p{max-width:72ch;line-height:1.82}" in player
    assert "header{\n  width:calc(100% - 24px);max-width:900px;margin:10px auto 0" in player
    assert "nav{\n  width:calc(100% - 24px);max-width:900px;margin:12px auto 12px" in player
    # contrasto della lettera opzione + stati disabled/focus
    assert ".opt .letter{color:var(--ink)" in player
    assert "button:disabled,.opt:disabled" in player
    assert ".hbtn:focus-visible" in player
    # bersagli tactili piu' comodi
    assert "@media (pointer:coarse)" in player
    assert "min-height:44px" in player
    # pannello e hub centrati, con focus e disabled
    assert ".wrap{max-width:980px}" in panel
    assert "body button:not(:disabled){cursor:pointer}" in panel
    assert ".mini{min-height:32px" in panel
    assert "button:disabled,input:disabled" in panel
    assert ".top{\n  max-width:900px;border-radius:14px;" in hub
    assert ".search:focus-visible,.themebtn:focus-visible,.grid .card:focus-visible" in hub
    # report centrato e leggibile, con stampa azzerata
    assert "body{\n  max-width:1040px;margin:0 auto" in report
    assert "tbody tr:nth-child(even){background:rgba(148,163,184,.06)}" in report
    assert "body{max-width:none;margin:0;padding:0" in report
