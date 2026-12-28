# -*- coding: utf-8 -*-
"""Test locali (senza rete) sui flussi di estrazione di tools/sources.py.

Copre i rami HTML/testo/YouTube e il dispatch di extract_source, che prima
erano esercitati solo indirettamente (o con rete reale).
"""
import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

from tools import sources  # noqa: E402


def test_parse_html_estrae_titolo_sezioni_e_ignora_script():
    doc = """<html><head><title>Lezione &amp; energia</title>
    <style>.x{color:red}</style><script>var a = "<p>rumore</p>";</script></head>
    <body><h2>Introduzione</h2><p>Primo paragrafo.</p>
    <p>Secondo paragrafo.</p></body></html>"""
    out = sources.parse_html(doc)
    assert out["title"] == "Lezione & energia"
    assert out["sections"] == [{
        "heading": "Introduzione",
        "paras": ["Primo paragrafo.", "Secondo paragrafo."],
    }]


def test_parse_html_senza_titolo_usa_primo_heading_o_default():
    out = sources.parse_html("<html><body><h1>Titolo dal corpo</h1><p>Testo.</p></body></html>")
    assert out["title"] == "Titolo dal corpo"
    assert sources.parse_html("<html><body><p>Solo testo.</p></body></html>")["title"] == \
        "Materiale dal sito web"


def test_parse_html_malformato_non_esplode():
    out = sources.parse_html("<html><p>aperta <h2>heading</h2>")
    assert isinstance(out["sections"], list)


def test_fetch_url_html_e_testo(monkeypatch):
    monkeypatch.setattr(sources, "_check_public_url", lambda url: url)
    monkeypatch.setattr(sources, "_http_get",
                        lambda url: (b"<title>Pagina</title><h1>Capo</h1><p>Corpo</p>",
                                     "text/html; charset=utf-8"))
    out = sources.fetch_url("https://example.com")
    assert out["title"] == "Pagina"
    assert out["sections"][0]["paras"] == ["Corpo"]

    monkeypatch.setattr(sources, "_http_get",
                        lambda url: (b"1. Primo punto\nTesto del punto.", "text/plain"))
    plain = sources.fetch_url("https://example.com/note.txt")
    assert plain["sections"][0]["heading"] == "1. Primo punto"
    assert plain["sections"][0]["paras"] == ["Testo del punto."]


def test_fetch_url_avvolge_errore_di_validazione(monkeypatch):
    def boom(_url):
        raise ValueError("Indirizzo non pubblico")
    monkeypatch.setattr(sources, "_http_get", boom)
    with pytest.raises(ValueError, match="Pagina non scaricabile"):
        sources.fetch_url("http://127.0.0.1/segreti")


def test_extract_source_dispatch_url_file_e_errori(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "fetch_url", lambda url: {"title": "Web", "sections": []})
    monkeypatch.setattr(sources, "extract_text", lambda path: {"title": path.name, "sections": []})
    assert sources.extract_source("https://example.com")["title"] == "Web"

    f = tmp_path / "appunti.txt"
    f.write_text("contenuto", encoding="utf-8")
    assert sources.extract_source(str(f))["title"] == "appunti.txt"

    with pytest.raises(ValueError, match="File non trovato"):
        sources.extract_source(str(tmp_path / "mancante.txt"))
    bad = tmp_path / "file.zip"
    bad.write_bytes(b"x")
    with pytest.raises(ValueError, match="Formato non supportato"):
        sources.extract_source(str(bad))


def test_extract_text_raw_limiti():
    with pytest.raises(ValueError, match="troppo corto"):
        sources.extract_text_raw("breve")
    with pytest.raises(ValueError, match="troppo lungo"):
        sources.extract_text_raw("a" * 200001)
    out = sources.extract_text_raw("Titolo del materiale incollato\n" + "Paragrafo di prova. " * 5)
    assert out["title"] == "Materiale incollato"
    assert out["sections"]


def test_youtube_video_id_e_title_oeembed_con_fallback(monkeypatch):
    assert sources._youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert sources._youtube_video_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert sources._youtube_video_id("https://example.com") is None

    calls = []
    def fake_get(url, timeout=None):
        calls.append(url)
        if "oembed" in url:
            return b'{"title": "Titolo oEmbed"}', "application/json"
        return (b"<title>Titolo pagina - YouTube</title>"
                b'<meta name="description" content="Descrizione &amp; nota">'), "text/html"

    monkeypatch.setattr(sources, "_check_public_url", lambda url: url)
    monkeypatch.setattr(sources, "_http_get", fake_get)
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert sources._youtube_title(url) == "Titolo oEmbed"
    assert len(calls) == 1

    def fail_oembed(u, timeout=None):
        if "oembed" in u:
            raise OSError("oembed down")
        return fake_get(u, timeout=timeout)
    monkeypatch.setattr(sources, "_http_get", fail_oembed)
    assert sources._youtube_title(url) == "Titolo pagina"
    assert sources._youtube_meta(url) == {"title": "Titolo pagina", "description": "Descrizione & nota"}


def test_extract_youtube_fallback_descrizione_e_errore(monkeypatch):
    monkeypatch.setattr(sources, "_fetch_transcript_lines", lambda vid: [])
    monkeypatch.setattr(sources, "_youtube_title", lambda url: "Video YouTube")
    monkeypatch.setattr(sources, "_youtube_meta",
                        lambda url: {"title": "Titolo", "description": "1. Punto uno\nTesto."})
    out = sources.extract_youtube("https://youtu.be/dQw4w9WgXcQ")
    assert out["title"] == "Titolo"
    assert out["sections"]

    monkeypatch.setattr(sources, "_youtube_meta", lambda url: {"title": None, "description": ""})
    with pytest.raises(ValueError, match="Trascrizione non disponibile"):
        sources.extract_youtube("https://youtu.be/dQw4w9WgXcQ")
    with pytest.raises(ValueError, match="URL YouTube non riconosciuto"):
        sources.extract_youtube("https://example.com/video")
