# -*- coding: utf-8 -*-
"""Giro 95: restyling "Progetto" + review e follow-up.

- layer 95 sui quattro fogli: carta millimetrata, bordi netti, etichette
  monospaziali, filetti d'accento, nessuna ombra;
- review: `panel._deps()` non reinserisce più `tools` in `sys.path` a ogni
  chiamata (prima accumulava duplicati a ogni rigenerazione dello stato);
- follow-up: "Scarica appunti" esporta tutti gli appunti delle slide in
  Markdown dal pannello appunti del player.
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
PANEL_SRC = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK = "restyling 95 — Progetto"


def _layer(testo):
    return testo.split(MARK, 1)[1]


def test_progetto_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK in testo
    assert "Restyling 95" in LEGGIMI and "Progetto" in LEGGIMI


def test_layer_95_pulito_e_stampabile():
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


def test_progetto_ha_una_identita_propria():
    player = _layer(PLAYER_CSS)
    panel = _layer(PANEL_CSS)
    hub = _layer(HUB_CSS)
    report = _layer(REPORT_CSS)
    for coda in (player, panel, hub, report):
        assert "repeating-linear-gradient" in coda
        assert "box-shadow:none" in coda
    assert "border-bottom:4px solid var(--accent)" in player
    assert "font-family:var(--font-mono)" in player
    assert "border-top:4px solid var(--accent)" in panel
    assert "border-bottom:4px solid var(--accent)" in panel
    assert "border-left:5px solid var(--accent)" in hub
    assert "border-bottom:3px solid var(--accent)" in report
    assert "text-transform:uppercase" in report


def test_deps_non_duplica_sys_path():
    import panel
    tools_dir = str(panel.BASE / "tools")
    prima = sys.path.count(tools_dir)
    panel._deps()
    dopo_uno = sys.path.count(tools_dir)
    panel._deps()
    dopo_due = sys.path.count(tools_dir)
    assert dopo_uno <= max(prima, 1)
    assert dopo_due == dopo_uno
    assert "if tools_dir not in sys.path:" in PANEL_SRC


def test_scarica_appunti_markdown():
    assert "function _appuntiMarkdown()" in PLAYER_JS
    assert "function _scaricaAppunti()" in PLAYER_JS
    assert "'# Appunti — ' + (data.titolo || 'Lezione')" in PLAYER_JS
    assert "Nessun appunto da esportare." in PLAYER_JS
    assert "downloadFile('appunti-'" in PLAYER_JS
    assert "text/markdown;charset=utf-8" in PLAYER_JS
    assert "slideNoteExport" in PLAYER_JS
    assert "Scarica appunti" in PLAYER_JS
    assert "Scarica tutti i tuoi appunti in un file Markdown" in PLAYER_JS
