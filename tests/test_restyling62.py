# -*- coding: utf-8 -*-
"""Giro 62: CSP a hash anche per l'hub, isolamento del fixture HTTP,
badge "incompleta" colorato, focus/selection nei report.

- L'hub (`_hub_page()`) e' un documento unico con <script> inline (tema,
  ricerca, pulsante tema) e <style> inline: `hub_csp()` cita l'hash sha256
  esatto di quei blocchi, niente 'unsafe-inline'. Vale sia per `serve()`
  (`_HubBaseHandler._write_hub`) sia per la pagina servita dal pannello ai
  client della rete di classe.
"""
import base64
import functools
import hashlib
import http.client
import http.server
import re
import sys
import threading
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def _sha(testo):
    return "'sha256-" + base64.b64encode(
        hashlib.sha256(testo.encode("utf-8")).digest()).decode("ascii") + "'"


# ------------------------------------------------------------------ hub CSP
def test_hub_csp_cita_gli_hash_dei_blocchi_inline(tmp_path, monkeypatch):
    import start_lesson as sl
    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<h1>lezione</h1>", encoding="utf-8")
    monkeypatch.setattr(sl, "list_lessons", lambda: [lez])
    html = sl._hub_page()
    csp = sl.hub_csp(html)
    assert "'unsafe-inline'" not in csp
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    styles = re.findall(r"<style>(.*?)</style>", html, re.S)
    assert len(scripts) >= 2 and len(styles) >= 1
    for corpo in scripts + styles:
        assert _sha(corpo) in csp


def test_hub_csp_senza_blocchi_inline():
    import start_lesson as sl
    csp = sl.hub_csp("<html><body>niente script</body></html>")
    assert "unsafe-inline" not in csp
    assert "script-src 'self';" in csp
    assert "sha256-" not in csp


def test_risposta_dell_hub_ha_la_csp_a_hash(tmp_path, monkeypatch):
    import start_lesson as sl
    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<h1>lezione</h1>", encoding="utf-8")
    monkeypatch.setattr(sl, "list_lessons", lambda: [lez])

    class Hub(sl._HubBaseHandler):
        hub_html = sl._hub_page()
        allowed = frozenset({lez.name})

    handler = functools.partial(Hub, directory=str(tmp_path))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/", headers={"Host": f"127.0.0.1:{port}"})
        r = c.getresponse()
        r.read()
        testate = [k.lower() for k, _ in r.getheaders()]
        csp = r.getheader("Content-Security-Policy") or ""
        c.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert "sha256-" in csp and "unsafe-inline" not in csp
    assert testate.count("content-security-policy") == 1


@pytest.fixture
def server(monkeypatch):
    import panel
    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: set())
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())
    handler = functools.partial(panel.PanelHandler, directory=str(BASE))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    panel.RUNTIME_PORT = httpd.server_address[1]
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    panel._STATE_CACHE.update(at=0.0, data=None)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()
        panel._STATE_CACHE.update(at=0.0, data=None)


def test_pannello_serve_hub_con_csp_a_hash(server, monkeypatch):
    """Dalla rete di classe il pannello mostra l'hub: anche li' CSP a hash."""
    import panel
    monkeypatch.setattr(panel, "_loopback", lambda _h: False)
    c = http.client.HTTPConnection("127.0.0.1", server, timeout=10)
    try:
        c.request("GET", "/", headers={"Host": f"127.0.0.1:{server}"})
        r = c.getresponse()
        body = r.read().decode("utf-8", "replace")
        csp = r.getheader("Content-Security-Policy") or ""
    finally:
        c.close()
    assert r.status == 200
    assert "Lezioni disponibili" in body
    assert "sha256-" in csp and "unsafe-inline" not in csp


# ------------------------------------------------------------- restyling 62
def test_badge_incompleta_colorato():
    js = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    css = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
    assert 'class="badge warn">incompleta' in js
    assert ".badge.warn{" in css
    assert ".hstat:hover{" in css


def test_report_selection_e_focus():
    from tools import report_style
    css = report_style.REPORT_CSS
    assert "::selection" in css
    assert "a:focus-visible" in css
