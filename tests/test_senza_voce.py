# -*- coding: utf-8 -*-
"""Versione semplificata: lezione di testo, senza voce e senza server.

La correzione delle attività resta nel browser; qui si verifica che la
validazione non pretenda tracce audio, che il player non contenga piu' un
motore audio e che il file unico non porti con se' manifest o riferimenti
al server.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

from common import validate_lesson  # noqa: E402
from export_single import export_single  # noqa: E402


def _lezione(tmp_path):
    (tmp_path / "index.html").write_text("<html></html>", encoding="utf-8")
    (tmp_path / "lesson-data.js").write_text("window.LESSON_DATA = {};", encoding="utf-8")
    return [{
        "title": "Prova",
        "narration": "Spiegazione",
        "blocks": [{"quiz": {"q": "2+2?", "opts": [{"t": "3"}, {"t": "4", "ok": True}]}}],
    }]


def test_la_validazione_non_pretende_audio(tmp_path):
    ok, errs, stats = validate_lesson(tmp_path, _lezione(tmp_path))
    assert ok, errs
    assert "audio" not in stats
    assert not any("audio" in e for e in errs)


def test_il_player_non_ha_piu_un_motore_audio():
    from player_assets import main_js
    js = main_js()
    for simbolo in ("new Audio", "loadAudio", "audioBar", "btnPlay"):
        assert simbolo not in js, f"{simbolo} e' ancora nel player"
    assert "narrazione" in js


def test_file_unico_senza_riferimenti_al_server(tmp_path):
    (tmp_path / "index.html").write_text(
        '<html><head><link rel="manifest" href="manifest.json">'
        '<link rel="stylesheet" href="main.css"></head><body>'
        '<script>window.LESSON_DIR = "prova_lesson";</script>'
        '<script src="lesson-data.js"></script>'
        '<script src="main.js"></script></body></html>',
        encoding="utf-8")
    (tmp_path / "main.css").write_text("body{}", encoding="utf-8")
    (tmp_path / "main.js").write_text("// player", encoding="utf-8")
    (tmp_path / "lesson-data.js").write_text("window.LESSON_DATA = {};", encoding="utf-8")

    out = export_single(tmp_path, tmp_path / "prova.html")
    html = out.read_text(encoding="utf-8")
    assert 'rel="manifest"' not in html
    assert 'window.LESSON_DIR = "";' in html
