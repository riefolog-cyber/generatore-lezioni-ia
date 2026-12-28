# -*- coding: utf-8 -*-
"""Giro 69: restyling "Faro", pulizia e micro-ottimizzazioni.

- layer 69 coerente su player, pannello, hub e report: trave di luce
  diagonale, fascio d'accento breve, angoli più netti; reset di stampa e
  nessuna animazione nuova (il resto resta ai livelli 67-68);
- rimossi i token CSS rimasti senza uso (--r-hero, --r-xl, --panel-bg1,
  --r-xs, --wash2 del pannello, --shadow-deep dell'hub);
- stampa del player: immagini caricate in modo pigro e decodificate async;
- hub: Esc svuota la ricerca; PIN docente: pausa dopo troppi tentativi
  sbagliati (test in test_panel_http).
"""
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
START = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
MARK = "restyling 69 — Faro"


def _coda(css):
    assert MARK in css
    parte = css.split(MARK, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return re.sub(r"/\*.*?\*/", "", parte, flags=re.S)


def _senza_commenti(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def test_restyling_presente_sulle_quattro_superfici():
    from tools import report_style
    for css in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _coda(css)
        assert coda.count("{") == coda.count("}"), "graffe sbilanciate nel layer 69"
        assert "@media print" in coda
        # il layer 69 non aggiunge color-mix (compatibile iOS < 16.2) ne'
        # animazioni (niente lavoro extra sul telefono)
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda


def test_reset_stampa_e_accessibilita_del_layer_69():
    coda = _coda(PLAYER_CSS)
    assert "border-radius:26px" in coda
    assert "padding:40px 46px 44px" in coda
    assert "@media (forced-colors:active)" in coda
    assert "header{margin:0;border:0;border-radius:0}" in coda
    assert "body{background:#fff;background-image:none}" in coda
    assert "body::before{" in _coda(PANEL_CSS)
    assert "body::before{display:none!important}" in _coda(PANEL_CSS)
    assert "body::after{" in _coda(HUB_CSS)
    from tools import report_style
    assert ".top::before{display:none}" in _coda(report_style.REPORT_CSS)


def test_token_css_tutti_usati():
    def definiti(css):
        return set(re.findall(r"(--[A-Za-z][\w-]*)\s*:", _senza_commenti(css)))

    def mancanti(css, consumatori):
        blob = "\n".join(consumatori)
        return sorted(v for v in definiti(css)
                      if not re.search(r"var\(\s*" + re.escape(v) + r"\b", blob))

    assert mancanti(PLAYER_CSS, [PLAYER_CSS, TEMPLATE, PLAYER_JS]) == []
    assert mancanti(PANEL_CSS, [PANEL_CSS, PANEL_HTML, PANEL_JS]) == []
    assert mancanti(HUB_CSS, [HUB_CSS, START]) == []
    from tools import report_style
    assert mancanti(report_style.REPORT_CSS, [report_style.REPORT_CSS]) == []


def test_shell_version_e_stampa_immagini():
    assert 'SHELL_VERSION = "67"' in TEMPLATE
    assert ('<img alt="" loading="lazy" decoding="async" '
            'style="max-width:100%"') in PLAYER_JS


def test_hub_esc_svuota_la_ricerca():
    assert "if(e.key==='Escape'&&q.value)" in START
    assert "q.dispatchEvent(new Event('input'))" in START
