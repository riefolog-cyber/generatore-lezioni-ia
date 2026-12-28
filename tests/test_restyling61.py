# -*- coding: utf-8 -*-
"""Giro 61: CSP a hash per il pannello (niente 'unsafe-inline'), stamp delle
lezioni con os.scandir, migrazione del glossario legacy, micro-interazioni.

- La pagina del pannello e' un documento unico con <style> e <script> inline:
  la sua CSP cita l'hash sha256 esatto di quei due blocchi invece di
  concedere 'unsafe-inline' a tutta la pagina. Un markup iniettato non puo'
  eseguire script ne' stili propri. Lezioni/hub restano sulla CSP default.
- `_tree_mtime` replica lo stamp di `rglob` con os.scandir (~11x piu' veloce).
"""
import base64
import functools
import hashlib
import http.client
import http.server
import sys
import threading
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def _sha(text):
    return "sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode("ascii")


# ---------------------------------------------------------------- CSP pannello
def test_panel_csp_cita_gli_hash_dei_blocchi_inline():
    import re
    import panel_ui
    csp = panel_ui.PANEL_CSP
    assert "'unsafe-inline'" not in csp
    assert "script-src 'self' 'sha256-" in csp
    assert "style-src 'self' 'sha256-" in csp
    html = panel_ui.PANEL_HTML
    css = re.search(r"<style>(.*?)</style>", html, re.S).group(1)
    js = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    assert _sha(css) in csp
    assert _sha(js) in csp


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


def _csp_di(port, path):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request("GET", path, headers={"Host": f"127.0.0.1:{port}"})
        r = c.getresponse()
        r.read()
        return r.status, r.getheader("Content-Security-Policy") or ""
    finally:
        c.close()


def test_pagina_del_pannello_ha_la_csp_a_hash(server):
    status, csp = _csp_di(server, "/")
    assert status == 200
    assert "sha256-" in csp and "'unsafe-inline'" not in csp
    assert "frame-ancestors 'none'" in csp
    # le API (JSON) restano sulla CSP predefinita, che non e' quella a hash
    status, csp_api = _csp_di(server, "/api/history")
    assert status == 200
    assert "unsafe-inline" in csp_api


# ----------------------------------------------------------- stamp lezione
def test_tree_mtime_uguale_a_rglob(tmp_path):
    import panel
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "b.txt").write_text("uno", encoding="utf-8")
    (tmp_path / "c.txt").write_text("due", encoding="utf-8")
    atteso = max((p.stat().st_mtime for p in tmp_path.rglob("*")), default=0.0)
    assert panel._tree_mtime(tmp_path) == pytest.approx(atteso)
    # un file annidato toccato aggiorna lo stamp
    import os
    import time
    futuro = time.time() + 50
    os.utime(tmp_path / "a" / "b.txt", (futuro, futuro))
    assert panel._tree_mtime(tmp_path) == pytest.approx(futuro)
    # cartella inesistente: 0.0, mai un'eccezione
    assert panel._tree_mtime(tmp_path / "manca") == 0.0


# ------------------------------------------------------- micro-interazioni 61
def test_micro_interazioni():
    pccs = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
    bcss = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    assert "#lessons .row:hover{" in pccs and "translateY(-1px)" in pccs
    assert "transform var(--dur)" in bcss
    assert "transform:translateY(-2px)" in bcss  # .ovtile:hover (layer 67)
    assert ".fcard:hover .fcinner" in bcss
