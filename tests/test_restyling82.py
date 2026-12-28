# -*- coding: utf-8 -*-
"""Giro 82: "Carta" — rifinitura leggibile, review, performance e sicurezza.

- finitura di carta su player, pannello, hub e report: crenatura tipografica,
  comandi tattili piu' comodi, bordi rinforzati con piu' contrasto richiesto,
  collegamenti leggibili in stampa;
- performance: l'hub legge una sola volta la data di ogni lezione;
- sicurezza: i collegamenti simbolici non fanno uscire dalla cartella servita
  ne' finiscono nello ZIP di esportazione;
- follow-up: dalla lezione servita via HTTP si torna alla pagina iniziale.
"""
import os
import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
START = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
PANEL = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
ZIP_SRC = (BASE / "tools" / "export_zip.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def _layer(css, mark="82 · Carta"):
    assert mark in css
    parte = css.split(mark, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return parte


def test_carta_sul_player_senza_vincoli_vietati():
    coda = _layer(PLAYER_CSS)
    assert coda.count("{") == coda.count("}")
    assert "font-kerning:normal" in coda
    assert "text-rendering:optimizeLegibility" in coda
    assert "@media (pointer:coarse)" in coda
    assert "min-height:44px" in coda
    assert "@media (prefers-contrast:more)" in coda
    assert "@media print" in coda
    assert "color-mix" not in coda
    assert "@keyframes" not in coda and "animation" not in coda
    assert "--o-" not in coda


def test_carta_sugli_altri_fogli():
    for css, mark in ((HUB_CSS, "restyling 82 — Carta"),
                      (PANEL_CSS, "restyling 82 — Carta")):
        coda = _layer(css, mark)
        assert coda.count("{") == coda.count("}")
        assert "font-kerning:normal" in coda
        assert "@media (prefers-contrast:more)" in coda
        assert "@media print" in coda
        assert "a{color:inherit!important;text-decoration:underline}" in coda
    from tools import report_style
    coda = _layer(report_style.REPORT_CSS, "restyling 82 — Carta")
    assert coda.count("{") == coda.count("}")
    assert "font-kerning:normal" in coda
    assert "@media print" in coda
    assert "a{color:inherit!important;text-decoration:underline}" in coda


def test_hub_legge_una_sola_volta_la_data():
    assert "recenti = {}" in START
    assert "if p in recenti:" in START
    assert "recenti[p] = ts" in START


def test_albero_legge_una_sola_volta_lo_stat():
    assert "import stat\n" in PANEL
    assert "stat.S_ISDIR(st.st_mode)" in PANEL
    assert "e.is_dir(follow_symlinks=False)" not in PANEL


def test_translate_path_blocca_i_symlink(tmp_path):
    import start_lesson
    radice = tmp_path / "radice"
    radice.mkdir()
    dentro = radice / "ok.txt"
    dentro.write_text("ok", encoding="utf-8")
    fuori = tmp_path / "segreto.txt"
    fuori.write_text("segreto", encoding="utf-8")
    collegamento = radice / "link.txt"
    try:
        os.symlink(fuori, collegamento)
    except (OSError, NotImplementedError):
        pytest.skip("collegamenti simbolici non disponibili")
    h = object.__new__(start_lesson._QuietHandler)
    h.directory = str(radice)
    assert h.translate_path("/ok.txt").endswith("ok.txt")
    assert h.translate_path("/link.txt").endswith("__fuori_radice__")


def test_zip_non_segue_i_symlink():
    assert "if f.is_file() and not f.is_symlink():" in ZIP_SRC


def test_followup_pagina_iniziale():
    assert 'id="btnHome" hidden' in TEMPLATE
    assert "function homeLink()" in PLAYER_JS
    assert "location.pathname.split('/').filter(Boolean).length < 2" in PLAYER_JS
    assert "location.href = '/'" in PLAYER_JS
    assert "Pagina iniziale" in TEMPLATE


def test_leggimi_menziona_carta():
    assert "Restyling 82" in LEGGIMI and "Carta" in LEGGIMI
