# -*- coding: utf-8 -*-
"""Restyling 51: entita' HTML decodificate nei meta YouTube (fallback senza
trascrizione), guardia beforeunload del pannello durante i job, banner
watch a colori solo su tty.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def test_meta_youtube_decodifica_le_entita(monkeypatch):
    from tools import sources
    html = ('<html><head><title>Tom &amp; Jerry &#39;episodio&#39; - YouTube</title>'
            '<meta name="description" content="Pippo &amp; co. &quot;topi&quot;"></head></html>')
    monkeypatch.setattr(sources, "_http_get", lambda url, timeout=None: (html.encode(), "text/html"))
    meta = sources._youtube_meta("https://www.youtube.com/watch?v=x")
    assert meta["title"] == "Tom & Jerry 'episodio'"
    assert meta["description"] == 'Pippo & co. "topi"'


def test_beforeunload_solo_quando_busy():
    assert "window.addEventListener('beforeunload'" in PANEL_JS
    blocco = PANEL_JS.split("window.addEventListener('beforeunload'")[1].split("});")[0]
    assert "if (busy)" in blocco


def test_watch_banner_a_colori_su_tty():
    src = (BASE / "src" / "new_lesson.py").read_text(encoding="utf-8")
    corpo = src.split("def watch():")[1].split("\ndef ")[0]
    assert "isatty()" in corpo and "NO_COLOR" in corpo
    assert '_c("1;35"' in corpo
