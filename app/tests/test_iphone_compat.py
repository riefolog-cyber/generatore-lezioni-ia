# -*- coding: utf-8 -*-
"""Lezioni sempre compatibili con iPhone (player, hub, pannello).

Guardia permanente sui punti non coperti dai giri precedenti:
- prefissi -webkit- su tutte le proprietà del player che Safari vuole prefissate;
- unità dvh con ripiego vh;
- token color-mix con un valore semplice prima (iOS < 16.2);
- aree sicure del notch nell'hub;
- pannello senza color-mix (nessun ripiego necessario);
- nessuna API JavaScript recente nel player.

I blocchi @supports, i meta iOS e il ripiego del file singolo hanno gia' i
loro test (test_restyling56/63/65/66, test_iphone_fallback).
"""
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
START = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")


def _senza_commenti(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _conta(css, prop):
    css = _senza_commenti(css)
    pre = len(re.findall(r"-webkit-" + re.escape(prop) + r"\s*:", css))
    non = len(re.findall(r"(?<!-webkit-)(?<![\w-])" + re.escape(prop) + r"\s*:", css))
    return pre, non


def test_prefissi_webkit_player():
    for prop in ("backdrop-filter", "mask-image", "backface-visibility",
                 "text-size-adjust", "user-select"):
        pre, non = _conta(PLAYER_CSS, prop)
        assert pre >= non and pre > 0, (prop, pre, non)
    css = _senza_commenti(PLAYER_CSS)
    non_clip = len(re.findall(
        r"(?<!-webkit-)(?<![\w-])background-clip\s*:\s*text", css))
    pre_clip = len(re.findall(r"-webkit-background-clip\s*:\s*text", css))
    assert pre_clip >= non_clip > 0
    assert "-webkit-tap-highlight-color" in css
    assert "-webkit-touch-callout" in css


def test_dvh_con_ripiego_vh():
    assert "min-height: 100vh; min-height: 100dvh;" in PLAYER_CSS
    assert "max-height: 86vh; max-height: 86dvh;" in PLAYER_CSS


def test_token_color_mix_con_ripiego_prima():
    props = [(m.start(), m.group(1), m.group(2).strip())
             for m in re.finditer(r"(--[\w-]+)\s*:\s*([^;{}]+);",
                                  _senza_commenti(PLAYER_CSS))]
    con_mix = {nome for _, nome, val in props if "color-mix(" in val}
    assert con_mix
    for nome in sorted(con_mix):
        prima = min(pos for pos, n, v in props
                    if n == nome and "color-mix(" in v)
        ripiego = any(pos < prima and n == nome and "color-mix(" not in v
                      for pos, n, v in props)
        assert ripiego, nome


def test_pannello_senza_color_mix():
    assert "color-mix(" not in _senza_commenti(PANEL_CSS)


def test_hub_rispetta_le_aree_sicure():
    assert ("padding:env(safe-area-inset-top) env(safe-area-inset-right) "
            "env(safe-area-inset-bottom) env(safe-area-inset-left);") in HUB_CSS
    assert "viewport-fit=cover" in START


def test_player_js_senza_api_troppo_recenti():
    for marca in ("?.", "??", ".at(", "replaceAll(", "structuredClone(",
                  "Object.hasOwn(", ".findLast(", ".toSorted(", ".toReversed(",
                  ".toSpliced(", "Object.groupBy(", "Promise.withResolvers("):
        assert marca not in PLAYER_JS, marca
