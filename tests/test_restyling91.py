# -*- coding: utf-8 -*-
"""Giro 91: restyling "Velluto" + review e follow-up.

- layer 91 sui quattro fogli: raggi morbidi, gradienti del marchio, ombre
  diffuse, bordi luminosi; nessuna sfocatura e nessun token nuovo;
- review: upload rifiuta cartelle/symlink con lo stesso nome del file,
  rigenera_player scrive lo stamp in modo atomico;
- follow-up: link condivisibile con ancora #slide=N (o #sN) e "Copia link"
  che include la slide corrente.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT_CSS = (BASE / "tools" / "report_style.py").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK = "restyling 91 — Velluto"


def _layer(testo):
    return testo.split(MARK, 1)[1]


# ------------------------------------------------------------------ grafica
def test_velluto_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK in testo
    assert "Restyling 91" in LEGGIMI and "Velluto" in LEGGIMI


def test_layer_91_pulito_e_stampabile():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _layer(testo)
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        pref = coda.count("-webkit-backdrop-filter")
        non_pref = coda.count("backdrop-filter") - pref
        assert pref == non_pref, (pref, non_pref)


def test_velluto_ha_una_identita_propria():
    player = _layer(PLAYER_CSS)
    panel = _layer(PANEL_CSS)
    hub = _layer(HUB_CSS)
    report = _layer(REPORT_CSS)
    for coda in (player, panel, hub, report):
        assert "linear-gradient(135deg,var(--accent),var(--accent2))" in coda or \
               "linear-gradient(180deg,var(--card),var(--card2))" in coda or \
               "linear-gradient(90deg,var(--accent),var(--accent2)" in coda or \
               "background:var(--brand)" in coda or "var(--shadow)" in coda
        assert "border-radius:999px" in coda or "border-radius:12px" in coda or \
               "border-radius:14px" in coda
    assert "0 22px 48px rgba(2,6,18,.28)" in player
    assert "background:linear-gradient(135deg,var(--accent),var(--accent2));" in player
    assert "border-radius:20px" in panel
    assert "box-shadow:0 12px 30px rgba(2,6,18,.20)" in hub
    assert "box-shadow:var(--shadow)" in report


# ------------------------------------------------------------------- review
def test_upload_rifiuta_cartelle_e_collegamenti(tmp_path):
    from tools.uploads import save_upload

    (tmp_path / "materiale.txt").mkdir()
    try:
        save_upload(tmp_path, "materiale.txt", b"x", {".txt"}, 100)
        raise AssertionError("una cartella con lo stesso nome deve essere rifiutata")
    except ValueError as e:
        assert "cartella" in str(e) or "collegamento" in str(e)
    # un file normale continua a funzionare e viene sostituito
    (tmp_path / "materiale.txt").rmdir()
    name, replaced, copied = save_upload(tmp_path, "cartella.txt", b"ok", {".txt"}, 100)
    assert name == "cartella.txt" and not replaced and not copied
    name, replaced, copied = save_upload(tmp_path, "cartella.txt", b"ok2", {".txt"}, 100)
    assert name == "cartella.txt" and replaced and not copied
    src = (BASE / "tools" / "uploads.py").read_text(encoding="utf-8")
    assert "if dest.is_dir() or dest.is_symlink():" in src


def test_stamp_rigenera_atomico():
    src = (BASE / "src" / "rigenera_player.py").read_text(encoding="utf-8")
    assert "refresh_report, write_text_atomic" in src
    assert "write_text_atomic(\n            base / _STAMP_NAME," in src
    assert "(base / _STAMP_NAME).write_text(" not in src


# ---------------------------------------------------------------- follow-up
def test_link_alla_slide_corrente():
    assert "let HASH_SLIDE = -1;" in PLAYER_JS
    assert r"/^#(?:slide=|s)(\d+)$/" in PLAYER_JS
    assert "if (HASH_SLIDE >= 0 && FOCUS_SLIDE < 0) cur = HASH_SLIDE;" in PLAYER_JS
    assert "location.href.split('#')[0] + '#slide=' + (cur + 1)" in PLAYER_JS
    # il percorso riservato ?attivita=N resta prioritario
    assert "FOCUS_SLIDE < 0" in PLAYER_JS
