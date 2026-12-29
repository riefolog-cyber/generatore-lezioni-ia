# -*- coding: utf-8 -*-
import json, sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))


def _mk_lesson(root, name, title, text):
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text("<html></html>", encoding="utf-8")
    data = {"title": title, "slides": [{"title": "Intro", "narration": text, "blocks": []}]}
    (d / "lesson-data.js").write_text("window.LESSON_DATA = " + json.dumps(data) + ";", encoding="utf-8")


def test_search_finds_lesson_in_lezioni_with_url(tmp_path):
    from lesson_search import search_lessons
    _mk_lesson(tmp_path / "lezioni", "Demo_lesson", "Demo", "energia solare fotovoltaico")
    res = search_lessons(tmp_path, "solare")
    assert res["results"]
    hit = res["results"][0]
    assert hit["lesson"] == "Demo_lesson"
    assert hit["url"] == "/lezioni/Demo_lesson/index.html"
    assert "solare" in hit["snippet"].lower()


def test_search_finds_root_lesson_compat(tmp_path):
    from lesson_search import search_lessons
    _mk_lesson(tmp_path, "Root_lesson", "Root", "acqua e ciclo idrologico")
    res = search_lessons(tmp_path, "acqua")
    assert res["results"][0]["url"] == "/Root_lesson/index.html"


def test_search_unicode_name_url_quoted(tmp_path):
    from lesson_search import search_lessons
    _mk_lesson(tmp_path / "lezioni", "Città e Spazi_lesson", "Città", "spazi urbani e periferie")
    res = search_lessons(tmp_path, "urbani")
    assert res["results"]
    url = res["results"][0]["url"]
    assert url.startswith("/lezioni/")
    assert url.endswith("/index.html")
    assert " " not in url
