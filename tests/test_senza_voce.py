# -*- coding: utf-8 -*-
"""Versione semplificata: lezione di testo, senza voce e senza server.

La correzione delle attività resta nel browser; qui si verifica che la build
non pretenda tracce audio quando `voce=False` e che il file unico non porti
con sé manifest, service worker o riferimenti al server.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE))

from common import validate_lesson  # noqa: E402
from export_single import export_single  # noqa: E402


def _lezione(tmp_path, audio=True):
    (tmp_path / "index.html").write_text("<html></html>", encoding="utf-8")
    (tmp_path / "lesson-data.js").write_text("window.LESSON_DATA = {};", encoding="utf-8")
    slide = {
        "title": "Prova",
        "narration": "Spiegazione",
        "blocks": [{"quiz": {"q": "2+2?", "opts": [{"t": "3"}, {"t": "4", "ok": True}]}}],
    }
    if audio:
        # traccia finta: la validazione controlla esistenza e durata
        (tmp_path / "a.mp3").write_bytes(b"x")
        (tmp_path / "a.vtt").write_text("WEBVTT\n\n00:00.000 --> 00:01.000\nciao\n",
                                        encoding="utf-8")
        slide.update({"audio": "./a.mp3", "duration": 1.0, "caption": "./a.vtt",
                      "words": [[0.0, 0.5, "ciao"]]})
    return [slide]


def test_senza_voce_la_validazione_non_pretende_audio(tmp_path):
    ok, errs, stats = validate_lesson(tmp_path, _lezione(tmp_path, audio=False), voce=False)
    assert ok, errs
    assert stats["audio"] == 0
    assert not any("audio" in e for e in errs)


def test_con_voce_l_audio_mancante_resta_un_errore(tmp_path):
    ok, errs, _ = validate_lesson(tmp_path, _lezione(tmp_path, audio=False), voce=True)
    assert not ok
    assert any("audio mancante" in e for e in errs)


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
