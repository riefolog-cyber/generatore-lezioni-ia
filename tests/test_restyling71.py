# -*- coding: utf-8 -*-
"""Giro 71: review — same-origin con la PORTA, non solo l'host; chip messaggi
annunciato dagli screen reader.

- `same_origin_post` confrontava l'host dell'Origin/Referer con gli host
  ammessi ignorando la porta: una pagina servita da un'altra porta di
  localhost (stessa macchina, origine diversa) passava il controllo anti-CSRF
  del pannello. Ora la porta effettiva dell'origine (assente = 80/443 dello
  schema) deve combaciare con quella del pannello; senza `port` il
  comportamento resta quello di prima.
- `#rvw` (chip dei messaggi transitori del player: segnalibro, testo
  ingrandito...) diventa role=status / aria-live=polite: prima chi usa lo
  screen reader non sentiva nulla.
"""
import functools
import http.client
import http.server
import sys
import threading
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

from http_safety import same_origin_post  # noqa: E402

ALLOWED = {"localhost", "127.0.0.1", "::1", "[::1]"}


def test_origin_con_porta_diversa_rifiutata():
    assert same_origin_post({"Origin": "http://localhost:9999",
                             "Sec-Fetch-Site": "same-site"}, ALLOWED, 8341) is False
    assert same_origin_post({"Origin": "http://localhost:8341",
                             "Sec-Fetch-Site": "same-site"}, ALLOWED, 8341) is True
    # senza porta = porta di default dello schema (80): diversa da 8341
    assert same_origin_post({"Origin": "http://localhost"}, ALLOWED, 8341) is False


def test_referer_con_porta_diversa_rifiutata():
    h = {"Sec-Fetch-Site": "same-site",
         "Referer": "http://localhost:9999/index.html"}
    assert same_origin_post(h, ALLOWED, 8341) is False
    h["Referer"] = "http://localhost:8341/index.html"
    assert same_origin_post(h, ALLOWED, 8341) is True


def test_senza_porta_il_comportamento_resta_quello_di_prima():
    assert same_origin_post({"Origin": "http://localhost:9999"}, ALLOWED) is True
    assert same_origin_post({"Origin": "https://evil.example.com"}, ALLOWED, 8341) is False
    assert same_origin_post({}, ALLOWED, 8341) is True   # curl/script: nessun header


@pytest.fixture
def panel_server(monkeypatch):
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


def test_pannello_rifiuta_post_da_altra_porta(panel_server, monkeypatch):
    import panel
    monkeypatch.setattr(panel, "_history_clear", lambda: None)

    def post(origin):
        c = http.client.HTTPConnection("127.0.0.1", panel_server, timeout=10)
        try:
            c.request("POST", "/api/clear_history", body=b"",
                      headers={"Host": f"127.0.0.1:{panel_server}",
                               "Origin": origin,
                               "Sec-Fetch-Site": "same-site"})
            r = c.getresponse()
            r.read()
            return r.status
        finally:
            c.close()

    assert post("http://127.0.0.1:9") == 403        # stesso host, altra porta
    assert post(f"http://127.0.0.1:{panel_server}") == 200


def test_chip_messaggi_annunciato(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'id="rvw"' in html
    assert 'role="status"' in html and 'aria-live="polite"' in html
    riga = [r for r in html.splitlines() if 'id="rvw"' in r][0]
    assert "role=\"status\"" in riga and "aria-live=\"polite\"" in riga
