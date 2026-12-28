# -*- coding: utf-8 -*-
"""Giro 60: pulizia del codice morto rimasto dall'era audio/glossario,
socket chiusi con `with`, CSS mancanti nel player, cronologia del pannello
a schede.

- `cache_max_mb` era l'impostazione della cache TTS: la voce non esiste piu'
  e nessuno la leggeva. Tolta da PUBLIC_FIELDS e dal confronto di restart.
- `build_glossary`/`glossary_term_count`/`_define_keyword` non sono piu'
  chiamate da nessuno (la slide del glossario e' stata eliminata): via
  anche i test che le tenevano in vita.
- start_lesson e il launcher di export_zip chiudono il socket con `with`
  (se connect() falliva restava aperto fino alla GC).
- base.css: `.sumcard.ok/.ko` (tessera esito esame, classi dal JS senza
  regola), `.cmpfb` (feedback "compila" senza stile), `.erra .lock .w`.
- pannello: cronologia di manutenzione a schede con pallino esito.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

BASE_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")


# ------------------------------------------------------------- codice morto
def test_cache_max_mb_non_e_piu_un_impostazione(monkeypatch, tmp_path):
    from tools import panel_settings
    assert "cache_max_mb" not in panel_settings.PUBLIC_FIELDS
    cfg = tmp_path / "config.json"
    cfg.write_text('{"cache_max_mb": 999}', encoding="utf-8")
    pub = panel_settings.public_config(cfg)
    assert "cache_max_mb" not in pub
    # un vecchio config che lo contiene non rompe nulla
    panel_settings.update_public({"porta": 8342}, cfg)
    assert '"porta": 8342' in cfg.read_text(encoding="utf-8")


def test_glossario_morto_rimosso_dal_pipeline():
    import new_lesson
    assert not hasattr(new_lesson, "build_glossary")
    assert not hasattr(new_lesson, "glossary_term_count")
    assert not hasattr(new_lesson, "_define_keyword")
    src = (BASE / "src" / "new_lesson.py").read_text(encoding="utf-8")
    assert "def build_glossary" not in src


# ------------------------------------------------------------------ socket
def test_start_lesson_chiude_il_socket():
    src = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    assert "with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as _s:" in src


def test_avvia_qui_dello_zip_chiude_il_socket():
    import export_zip
    assert "with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:" in export_zip.AVVIA_PY
    compile(export_zip.AVVIA_PY, "avvia_qui.py", "exec")


# ------------------------------------------------------------- CSS player
def test_base_css_classi_che_il_js_usa_ma_senza_regola():
    """`sumcard ok/ko` (esito esame), `cmpfb` (feedback compila) e il
    cursore del brano risolto non avevano una regola CSS."""
    assert ".sumcard.ok {" in BASE_CSS and ".sumcard.ko {" in BASE_CSS
    assert ".sumcard.ok .big {" in BASE_CSS
    assert ".cmpfb {" in BASE_CSS
    assert ".erra .lock .w { cursor: default; }" in BASE_CSS


# --------------------------------------------------------- cronologia pannello
def test_cronologia_di_manutenzione_a_schede():
    assert 'class="hrow${x.ok ? \'\' : \' ko\'}"' in PANEL_JS
    assert 'class="hdot"' in PANEL_JS
    assert 'class="hempty"' in PANEL_JS
    assert 'class="hempty"' in PANEL_HTML
    assert "#hist .hrow{" in PANEL_CSS
    assert "#hist .hdot{" in PANEL_CSS
    assert "#hist .hrow.ko .hdot{" in PANEL_CSS
