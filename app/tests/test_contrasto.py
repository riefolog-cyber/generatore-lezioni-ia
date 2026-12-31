# -*- coding: utf-8 -*-
"""Contrasto dei testi nelle quattro superfici (WCAG AA, 4.5:1).

Follow-up del giro 69: i colori si leggono direttamente dal CSS (non da
copie scritte a mano). Se un ritocco futura scurisce troppo un testo in un
tema, il test lo blocca.
"""
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

from tools import report_style  # noqa: E402
import player_template as pt  # noqa: E402

PANEL = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT = report_style.REPORT_CSS
COPPIE = (("ink", "d0"), ("ink", "card"), ("ink", "card2"),
          ("ink2", "d0"), ("ink2", "card"), ("ink2", "card2"))


def _token(css, inizio):
    assert inizio in css, inizio
    blocco = css.split(inizio, 1)[1].split("}", 1)[0]
    return {m.group(1)[2:]: m.group(2).lower()
            for m in re.finditer(r"(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})", blocco)}


def _verifica(nome, token):
    for fg, bg in COPPIE:
        assert fg in token and bg in token, (nome, fg, bg)
        r = pt.contrast_ratio(token[fg], token[bg])
        assert r >= 4.5, f"{nome}: {fg} su {bg} = {r:.2f}:1"


def test_contrasto_pannello():
    _verifica("pannello scuro", _token(PANEL, ":root{"))
    _verifica("pannello chiaro", _token(PANEL, 'html[data-theme="light"]{'))


def test_contrasto_hub():
    _verifica("hub scuro", _token(HUB, ":root{"))
    _verifica("hub chiaro", _token(HUB, 'html[data-theme="light"]{'))


def test_contrasto_report():
    _verifica("report chiaro", _token(REPORT, ":root{"))
    _verifica("report scuro", _token(REPORT, "@media (prefers-color-scheme:dark){:root{"))


def test_contrasto_player():
    for tema in ("dark", "light"):
        t = pt.THEMES[tema]
        _verifica("player " + tema, {
            "ink": t["text"], "ink2": t["muted"],
            "d0": t["bg"], "card": t["card"], "card2": t["card2"],
        })
