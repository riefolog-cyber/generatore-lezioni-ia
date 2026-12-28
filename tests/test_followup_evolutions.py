# -*- coding: utf-8 -*-
"""Evoluzioni punto 8: ricerca full-text, streaming ZIP, icone PWA, a11y."""
import functools
import http.client
import http.server
import io
import json
import sys
import threading
import zipfile
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def _lezione(base, nome, titolo, slides):
    d = Path(base) / nome
    d.mkdir(parents=True)
    (d / "index.html").write_text("<h1>x</h1>", encoding="utf-8")
    (d / "lesson-data.js").write_text(
        "window.LESSON_DATA = " + json.dumps(
            {"titolo": titolo, "slides": slides, "profilo": {}}, ensure_ascii=False) + ";\n",
        encoding="utf-8")
    return d


# --------------------------------------------------------------- full-text
def test_ricerca_nel_contenuto_case_e_accenti(tmp_path):
    from tools.lesson_search import search_lessons

    _lezione(tmp_path, "Fotosintesi_lesson", "La fotosintesi", [
        {"title": "Fase luminosa", "blocks": [{"p": "I cloroplasti usano la clorofilla e la luce."}],
         "narration": "Riassunto sulla fotosintesi."},
        {"title": "Ciclo di Calvin", "blocks": [{"quiz": {
            "q": "Dove avviene il ciclo?", "opts": [{"t": "Nello stroma", "ok": True}]}}]},
    ])
    _lezione(tmp_path, "Citta_lesson", "La città ideale", [
        {"title": "Spazi verdi", "blocks": [{"p": "Una città con più alberi e trasporti pubblici."}]},
    ])
    r = search_lessons(tmp_path, "clorofilla e luce")
    assert r["results"] and r["results"][0]["lesson"] == "Fotosintesi_lesson"
    assert r["results"][0]["slide"] == 1
    assert "clorofilla" in r["results"][0]["snippet"].lower()
    # accenti ignorati e case-insensitive
    r = search_lessons(tmp_path, "CITTA")
    assert r["results"] and r["results"][0]["lesson"] == "Citta_lesson"
    # contenuto di un quiz
    r = search_lessons(tmp_path, "stroma")
    assert r["results"] and r["results"][0]["slide"] == 2
    # query troppo corta o senza risultati
    assert search_lessons(tmp_path, "a")["results"] == []
    assert search_lessons(tmp_path, "zanzara")["results"] == []
    # limite e forma risultato
    r = search_lessons(tmp_path, "fotosintesi", limit=1)
    assert len(r["results"]) == 1
    for campo in ("lesson", "title", "slide", "slide_title", "snippet", "score"):
        assert campo in r["results"][0]
    # lezione senza index.html ignorata
    d = tmp_path / "Rotta_lesson"
    d.mkdir()
    (d / "lesson-data.js").write_text(
        'window.LESSON_DATA = {"titolo":"Rotta","slides":[{"title":"x","blocks":[{"p":"zanzara"}]}]};',
        encoding="utf-8")
    assert search_lessons(tmp_path, "zanzara")["results"] == []


def test_ricerca_indice_si_aggiorna_dopo_modifica(tmp_path):
    from tools.lesson_search import search_lessons

    d = _lezione(tmp_path, "Prova_lesson", "Prova", [
        {"title": "A", "blocks": [{"p": "prima versione"}]},
    ])
    assert search_lessons(tmp_path, "prima versione")["results"]
    data = {"titolo": "Prova", "slides": [
        {"title": "A", "blocks": [{"p": "seconda edizione con vulcano"}]}], "profilo": {}}
    (d / "lesson-data.js").write_text(
        "window.LESSON_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n",
        encoding="utf-8")
    assert search_lessons(tmp_path, "prima versione")["results"] == []
    assert search_lessons(tmp_path, "vulcano")["results"]


def test_api_search_e_ui(tmp_path, monkeypatch):
    import panel

    _lezione(tmp_path, "Fotosintesi_lesson", "La fotosintesi", [
        {"title": "Foglie", "blocks": [{"p": "Le foglie catturano la luce del sole."}]},
    ])
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: {"Fotosintesi_lesson"})
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())
    handler = functools.partial(panel.PanelHandler, directory=str(tmp_path))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    monkeypatch.setattr(panel, "RUNTIME_PORT", port)
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/api/search?q=luce", headers={"Host": f"127.0.0.1:{port}"})
        r = c.getresponse()
        body = json.loads(r.read())
        c.close()
        assert r.status == 200
        assert body["results"][0]["lesson"] == "Fotosintesi_lesson"
        assert body["results"][0]["slide"] == 1
    finally:
        httpd.shutdown()
        httpd.server_close()
    from tools import panel_routes
    assert panel_routes.GET_ROUTES["/api/search"].method == "search"
    index = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    js = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    css = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
    assert 'id="contentResults"' in index and "Cerca nel titolo o nel contenuto" in index
    assert "async function cercaContenuto(q)" in js
    assert "api('search?q='" in js
    assert "setTimeout(() => cercaContenuto(_lessonSearch.value), 250)" in js
    assert ".content-results" in css


# --------------------------------------------------------- streaming zip
def test_import_zip_rifiuta_zip_bomb_su_asset(tmp_path):
    from tools.import_zip import ImportLessonError, import_lesson_zip

    dati = {"titolo": "Bomba", "slides": [{"title": "A", "blocks": []}], "profilo": {}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("Bomba_lesson/lesson-data.js",
                   "window.LESSON_DATA = " + json.dumps(dati) + ";")
        z.writestr("Bomba_lesson/assets/bomba.vtt", b"\x00" * (3 * 1024 * 1024))
    base = tmp_path / "base"
    base.mkdir()
    with pytest.raises(ImportLessonError):
        import_lesson_zip(base, buf.getvalue(), filename="bomba.zip")
    assert not [p for p in base.iterdir()]


# ------------------------------------------------------------- PWA icons
def test_pwa_icona_e_manifest(tmp_path):
    import player_template as pt

    pt.write_player(tmp_path, "Prova Icona", tema="dark")
    icon = tmp_path / "icon.svg"
    assert icon.is_file() and "<svg" in icon.read_text(encoding="utf-8")
    man = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert man["icons"] and man["icons"][0]["src"] == "./icon.svg"
    assert man["icons"][0]["type"] == "image/svg+xml"
    sw = (tmp_path / "sw.js").read_text(encoding="utf-8")
    assert "./icon.svg" in sw


# -------------------------------------------------------------- a11y
def test_accessibilita_skip_link_e_aria():
    import player_template as pt
    template = Path(pt.__file__).read_text(encoding="utf-8")
    assert '<a class="skip-link" href="#slide">Salta al contenuto</a>' in template
    assert '<div id="slide" tabindex="-1">' in template
    assert 'aria-label="Cerca nella lezione"' in template
    assert 'aria-label="Altre azioni"' in template
    main_js = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
    assert "num.setAttribute('aria-hidden', 'true');" in main_js
    assert "ghost.setAttribute('aria-hidden', 'true');" in main_js
    index = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    assert 'class="skip-link" href="#main"' in index
    assert '<span id="main" tabindex="-1" class="skip-target"></span>' in index
    css_player = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    css_panel = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
    assert ".skip-link{" in css_player and ".skip-link{" in css_panel


def test_contrasto_testi_su_gradienti_del_marchio():
    import player_template as pt
    for i in range(120):
        titolo = f"Lezione di verifica {i}"
        accent, accent2, ink = pt._accent_from_title(titolo)
        assert pt.contrast_ratio(ink, accent) >= 4.5, titolo
        assert pt.contrast_ratio(ink, accent2) >= 4.5, titolo
