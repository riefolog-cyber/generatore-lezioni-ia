# -*- coding: utf-8 -*-
"""Giro 87: restyling "Vetro" — superfici traslucide, angoli dolci, ombre morbide.

- layer 87 coerente su player, pannello, hub e report: backdrop-filter
  prefissato, nessuna animazione, nessun color-mix nel layer;
- parentesi bilanciate, @media print presente, niente --o-;
- token usati, niente prefers-reduced-transparency nell'hub.
"""
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
from tools import report_style
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")
MARK = "restyling 87 — Vetro"


def _coda(css):
    assert MARK in css
    parte = css.split(MARK, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return re.sub(r"/\*.*?\*/", "", parte, flags=re.S)


def _senza_commenti(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def test_restyling_presente_sulle_quattro_superfici():
    for css in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _coda(css)
        assert coda.count("{") == coda.count("}"), "graffe sbilanciate nel layer 87"
        assert "@media print" in coda
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda


def test_backdrop_filter_prefissato():
    for css in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _coda(css)
        assert coda.count("-webkit-backdrop-filter") >= coda.count("backdrop-filter") - coda.count("-webkit-backdrop-filter"), "backdrop-filter non prefissato"


def test_no_o_token():
    for css in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _coda(css)
        assert "--o-" not in coda


def test_hub_no_prefers_reduced_transparency():
    assert "prefers-reduced-transparency" not in _coda(HUB_CSS)


def test_leggimi_menziona_vetro():
    assert "Restyling 87" in LEGGIMI and "Vetro" in LEGGIMI