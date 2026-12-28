# -*- coding: utf-8 -*-
"""Giro 70: review e rifiniture dopo "Orizzonte e Faro".

- Nel percorso focus (?attivita=N) la tastiera ignorava Z (dimensione del
  testo) e Ctrl+Alt+T (alto contrasto): sono strumenti di accessibilita' e
  restano attivi come nel percorso normale.
- refreshProg(true) — chiamato a fine job e al ritorno in primo piano — veniva
  ignorato se un poll era ancora in volo: la lettura forzata ora si segna
  (`_again`) e parte appena la precedente si chiude, cosi' lo stato finale
  della fase non arriva con fino a 8 s di ritardo.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def test_focus_consente_zoom_e_contrasto():
    blocco = PLAYER_JS.split("if (FOCUS) {")[1].split(
        "if (e.key === 'ArrowRight' && !inField) { go(cur + 1);")[0]
    assert "cycleZoom()" in blocco
    assert "toggleContrast()" in blocco


def test_refreshprog_forzato_non_si_perde():
    assert "if (refreshProg._busy) { if (force) refreshProg._again = true; return; }" in PANEL_JS
    assert "if (refreshProg._again) { refreshProg._again = false; refreshProg(true); }" in PANEL_JS
