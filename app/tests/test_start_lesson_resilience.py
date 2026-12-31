# -*- coding: utf-8 -*-
"""Regressione: il server non deve tracciare eccezioni se il client chiude."""

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

from start_lesson import _QuietHandler


class _FakeWfile:
    def write(self, _b):
        raise BrokenPipeError("client disconnesso")


class _FakeHandler:
    command = "GET"
    close_connection = False
    _status_code = None
    _has_content_length = False
    _hdr_sent = None
    responses = {400: ("Bad Request", ""), 500: ("Internal Server Error", "")}
    wfile = _FakeWfile()

    def send_response(self, code, message=None):
        self._status_code = code

    def send_header(self, _k, _v):
        pass

    def end_headers(self):
        pass


def test_send_error_non_esplode_su_broken_pipe():
    h = _FakeHandler()
    # prima del fix alzava BrokenPipeError fino a socketserver (traceback in log)
    _QuietHandler.send_error(h, 400, "Bad request syntax ('\\x16\\x03...')")
    assert h.close_connection is True


def test_copyfile_non_esplode_su_broken_pipe():
    h = _FakeHandler()
    h._gz = b"contenuto compresso"
    _QuietHandler.copyfile(h, None, h.wfile)


def test_panel_json_non_esplode_su_broken_pipe():
    import panel

    class H:
        close_connection = False
        wfile = _FakeWfile()
        def send_response(self, *_a, **_k): pass
        def send_header(self, *_a, **_k): pass
        def end_headers(self): pass

    h = H()
    panel.PanelHandler._json(h, {"ok": True})
    assert h.close_connection is True


def test_panel_qr_non_esplode_su_broken_pipe(monkeypatch):
    import panel

    class H:
        close_connection = False
        wfile = _FakeWfile()
        def send_response(self, *_a, **_k): pass
        def send_header(self, *_a, **_k): pass
        def end_headers(self): pass
    h = H()
    monkeypatch.setattr("tools.qr.qr_png_bytes", lambda *a, **k: b"png")
    panel.PanelHandler._qr(h, {"url": ["http://127.0.0.1:1/"]})
    assert h.close_connection is True


def test_panel_logs_download_non_esplode_su_broken_pipe(monkeypatch):
    import panel

    class H:
        close_connection = False
        wfile = _FakeWfile()
        def send_response(self, *_a, **_k): pass
        def send_header(self, *_a, **_k): pass
        def end_headers(self): pass
    h = H()
    panel.PanelHandler._logs_download(h, tipo="tutto")
    assert h.close_connection is True


def test_gzip_cached_salta_file_grandi(tmp_path, monkeypatch):
    import start_lesson

    big = tmp_path / "big.js"
    big.write_bytes(b"a" * 32)
    monkeypatch.setattr(start_lesson, "_GZ_MAX_BYTES", 16)
    start_lesson._GZ_CACHE.clear()
    assert start_lesson._gzip_cached(str(big)) is None


def test_gzip_cached_comprime_file_piccoli(tmp_path, monkeypatch):
    import start_lesson

    small = tmp_path / "small.css"
    small.write_bytes(b"body{color:black;}" * 200)
    monkeypatch.setattr(start_lesson, "_GZ_MAX_BYTES", 10_000)
    start_lesson._GZ_CACHE.clear()
    out = start_lesson._gzip_cached(str(small))
    assert out is not None
    assert out.startswith(b"\x1f\x8b")

