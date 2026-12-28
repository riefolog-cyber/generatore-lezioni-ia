# -*- coding: utf-8 -*-
"""Giro 81: \"Penna\" — rifinitura tipografica e accessibilità.

- selezione d'accento, contorno di focus visibile, numeri tabulari per
  punteggi e contatori, scorrimento fluido che rispetta la preferenza di
  riduzione del movimento;
- nessuna animazione nuova (compatibilità iPhone invariata).
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")
MARK = "81 · Penna"


def _layer(css, mark=MARK):
    assert mark in css
    parte = css.split(mark, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return parte


def test_layer_penna_presente_e_pulito():
    coda = _layer(PLAYER_CSS)
    assert coda.count("{") == coda.count("}")
    assert "::selection{background:rgba(229,86,111,.24)}" in coda
    assert ":focus-visible{outline:2px solid var(--accent,#e5566f);outline-offset:2px}" in coda
    assert ".num,.dot,#dots button{font-variant-numeric:tabular-nums}" in coda
    assert "html{scroll-behavior:smooth}" in coda
    assert "@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}}" in coda
    assert "color-mix" not in coda
    assert "@keyframes" not in coda and "animation" not in coda
    assert "--o-" not in coda


def test_stampa_presente_nel_codino():
    coda = PLAYER_CSS.split("restyling 69 — Faro", 1)[1]
    assert "@media print" in coda


def test_leggimi_menziona_penna():
    assert "Restyling 81" in LEGGIMI and "Penna" in LEGGIMI
