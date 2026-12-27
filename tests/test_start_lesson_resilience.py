# -*- coding: utf-8 -*-
"""Regressione: il server non deve tracciare eccezioni se il client chiude."""

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE))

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
