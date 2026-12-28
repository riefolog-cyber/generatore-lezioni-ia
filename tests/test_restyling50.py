# -*- coding: utf-8 -*-
"""Restyling 50: banner di ripresa con token del tema (niente inline scuro
ne' bottoni senza classi), scroll rispettosi di reduced-motion, messaggio
hub a filtro vuoto, banner CLI di start_lesson a colori su tty.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def test_banner_ripresa_usa_i_token():
    assert "rip.className = 'resume-bar'" in PLAYER_JS
    assert "rip.style.cssText" not in PLAYER_JS
    assert "#1d2b45" not in PLAYER_JS
    assert "daCapo.className = 'btn primary'" in PLAYER_JS
    assert ".resume-bar" in PLAYER_CSS
    assert "background:var(--d0)" in PLAYER_CSS.split(".resume-bar{")[1].split("}")[0]


def test_scroll_rispetta_reduced_motion():
    assert "REDUCED_MOTION ? 'auto' : 'smooth'" in PLAYER_JS
    assert "prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'" in PANEL_JS


def test_hub_messaggio_a_filtro_vuoto():
    src = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    corpo = src.split("def _hub_page():")[1].split("\ndef serve(")[0]
    assert "hubnone" in corpo
    assert "Nessuna lezione trovata" in corpo


def test_banner_serve_colorati_su_tty():
    src = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    assert '_c("1;35"' in src
    assert "isatty()" in src and "NO_COLOR" in src
