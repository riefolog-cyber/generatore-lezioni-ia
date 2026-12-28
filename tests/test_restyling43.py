# -*- coding: utf-8 -*-
"""Restyling 43: stazioni della mappa come veri bottoni (da tastiera),
picker lezioni con tessera-lettera, favicon del marchio ovunque, manifest
a tema, risultati di ricerca numerati, CLI selftest a colori su tty.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")


# --------------------------------------------------------------- player
def test_stazioni_mappa_sono_bottoni():
    assert "el('button', 'st')" in PLAYER_JS
    assert "el('div', 'st')" not in PLAYER_JS


def test_risultati_ricerca_numerati():
    assert "String(e.i + 1).padStart(2, '0')" in PLAYER_JS


def test_favicon_e_manifest_a_tema(tmp_path):
    import json
    import player_template as pt
    pt.write_player(tmp_path, "Prova 43", tema="light")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'rel="icon"' in html and "data:image/svg+xml" in html
    man = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert man["theme_color"] == "#eef2fb" and man["background_color"] == "#eef2fb"


def test_manifest_dark_resta_scuro(tmp_path):
    import json
    import player_template as pt
    pt.write_player(tmp_path, "Prova 43b", tema="dark")
    man = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert man["theme_color"] == "#0b111d"


# --------------------------------------------------------------- pannello
def test_picker_con_tessera_lettera():
    corpo = PANEL_JS.split("function renderFocusList()")[1].split("async function selectFocus")[0]
    assert 'class="ltile"' in corpo
    assert "fkind" not in corpo
    assert "#focusList .fkind" not in PANEL_CSS  # la regola vecchia e' via
    assert "#focusList .ltile" in PANEL_CSS


def test_favicon_pannello_e_hub():
    html = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    assert 'rel="icon"' in html
    src = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    assert 'rel=\\"icon\\"' in src or 'rel="icon"' in src


# --------------------------------------------------------------- CLI/GUI
def test_selftest_colori_e_niente_audio_stantio():
    src = (BASE / "tools" / "selftest.py").read_text(encoding="utf-8")
    assert "isatty()" in src and "NO_COLOR" in src
    assert "stats.get('audio'" not in src
    assert "file audio e sottotitoli" not in src


def test_gui_dimensioni_minime():
    assert "root.minsize(640, 480)" in (BASE / "src" / "app.py").read_text(encoding="utf-8")
