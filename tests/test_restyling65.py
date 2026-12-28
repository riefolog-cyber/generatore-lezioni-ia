# -*- coding: utf-8 -*-
"""Giro 65: ripieghi senza color-mix per hub e pannello (Safari iOS < 16.2).

Il player aveva gia' il blocco @supports di ripiego (sez. 41): pannello e
hub no. Senza color-mix un box-shadow che lo usa dentro una lista invalida
TUTTA la dichiarazione (la scheda perdeva anche il filo d'accento), la
topbar di vetro restava senza sfondo e i token derivati (--wash) restavano
invalidi. Qui si verifica che i blocchi esistano e coprano i punti chiave.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")


def _blocco(css):
    """Il testo che segue l'ultimo `@supports not color-mix` del foglio."""
    parti = css.split("@supports not (color: color-mix(in srgb, red 50%, blue))")
    return parti[-1] if len(parti) > 1 else ""


def test_hub_ripieghi_senza_color_mix():
    b = _blocco(HUB_CSS)
    assert b, "manca il blocco @supports per l'hub"
    assert "--wash: rgba(229, 86, 111, .12)" in b
    assert "--wash2: rgba(255, 138, 61, .12)" in b
    assert ".mk { box-shadow: 0 6px 18px rgba" in b
    assert ".search:focus { box-shadow: 0 0 0 4px rgba" in b
    assert ".ic { box-shadow: 0 6px 18px rgba" in b
    assert ".empty { " in b and "::selection { background: rgba" in b


def test_pannello_ripieghi_senza_color_mix():
    b = _blocco(PANEL_CSS)
    assert b, "manca il blocco @supports per il pannello"
    assert "--wash: rgba(229, 86, 111, .12)" in b
    # la scheda tiene il filo d'accento anche senza color-mix
    assert ".card { box-shadow: inset 3px 0 0 var(--accent)," in b
    assert ".topbar { background: var(--d0); }" in b
    assert ".hero { background: linear-gradient(120deg, rgba(229, 86, 111, .30)," in b
    assert ".qrOv, #focusOv { background: var(--d-1); }" in b
    assert "button.primary { box-shadow: 0 6px 20px rgba" in b
    assert '.gentabs [role="tab"][aria-selected="true"] {' in b
    assert ".chip.ok, .chip.no, .badge.exists, .badge.link, .badge.warn {" in b
