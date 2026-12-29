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


def test_search_ignora_lesson_data_malformato(tmp_path):
    from lesson_search import search_lessons
    d = tmp_path / "Broken_lesson"
    d.mkdir()
    (d / "index.html").write_text("<html></html>", encoding="utf-8")
    (d / "lesson-data.js").write_text("NOT JS AT ALL {{{", encoding="utf-8")
    _mk_lesson(tmp_path, "Ok_lesson", "Ok", "parola chiave presente")
    res = search_lessons(tmp_path, "chiave")
    assert any(r["lesson"] == "Ok_lesson" for r in res["results"])
    assert all(r["lesson"] != "Broken_lesson" for r in res["results"])


def test_search_ignora_cartella_senza_index(tmp_path):
    from lesson_search import search_lessons
    d = tmp_path / "NoIndex_lesson"
    d.mkdir()
    (d / "lesson-data.js").write_text("window.LESSON_DATA = {};", encoding="utf-8")
    res = search_lessons(tmp_path, "qualsiasi")
    assert res["results"] == []


def test_search_salta_cartella_illeggibile(tmp_path):
    import os, stat
    from lesson_search import search_lessons
    d = tmp_path / "NoPerm_lesson"
    d.mkdir()
    (d / "index.html").write_text("<html></html>", encoding="utf-8")
    (d / "lesson-data.js").write_text("window.LESSON_DATA = {};", encoding="utf-8")
    _mk_lesson(tmp_path, "Ok2_lesson", "Ok", "termine trovato")
    if os.name == "nt":
        # Windows: permessi POSIX non affidabili; verifica almeno nessun crash.
        res = search_lessons(tmp_path, "trovato")
        assert any(r["lesson"] == "Ok2_lesson" for r in res["results"])
        return
    os.chmod(d, 0)
    try:
        res = search_lessons(tmp_path, "trovato")
        assert any(r["lesson"] == "Ok2_lesson" for r in res["results"])
    finally:
        os.chmod(d, stat.S_IRWXU)


def test_search_nome_con_caratteri_url_sensitive_windows_safe(tmp_path):
    from lesson_search import search_lessons
    name = "L'arte (modulo 2)_lesson"
    _mk_lesson(tmp_path / "lezioni", name, "Arte", "pittura rinascimentale italiana")
    res = search_lessons(tmp_path, "rinascimentale")
    assert res["results"]
    url = res["results"][0]["url"]
    assert url.startswith("/lezioni/")
    assert url.endswith("/index.html")
    assert " " not in url
    assert "'" not in url


def test_search_normalizza_accenti_e_spazi(tmp_path):
    from lesson_search import search_lessons
    _mk_lesson(tmp_path, "Citta_lesson", "Città", "La città urbana cresce rapidamente")
    res = search_lessons(tmp_path, "  CITTÀ   URBANA  ")
    assert res["results"]
    assert res["results"][0]["lesson"] == "Citta_lesson"
