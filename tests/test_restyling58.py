# -*- coding: utf-8 -*-
"""Giro 58: review e rifiniture.

- /api/lan non rifà una richiesta HTTP verso sé stesso a ogni chiamata: il
  selftest LAN ha una cache breve (per ip+porta).
- Le GET sulle API passano lo stesso controllo Origin/Sec-Fetch-Site del POST:
  una <img> o una fetch no-cors da un sito esterno non può innescare
  /api/export_single (che scrive un file) né leggere lo stato.
- Il file unico non incorpora più gli mp3 delle lezioni vecchie: il player è
  senza voce e non li riproduce (~2,5 MB in meno per le lezioni con audio).
- netdiag: socket chiuso anche in errore, disco e porta calcolati una volta.
- QR in cache: /api/qr rigenerava il PNG a ogni richiesta del pannello.
- Rifiniture grafiche: barre di scorrimento a tema e focus visibile anche sui
  link nel pannello e nell'hub, numerazione dei passi coerente (1-2-3).
"""
import http.client
import json
import sys
import threading
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")


# ------------------------------------------------------------ selftest LAN
def test_selftest_lan_in_cache(monkeypatch):
    """`/api/lan` chiama il selftest a ogni richiesta: senza cache ogni giro
    apriva una richiesta HTTP verso il proprio IP LAN (timeout 4 s)."""
    import panel
    chiamate = []

    def finto(ip, port):
        chiamate.append((ip, port))
        return {"ok": True, "detail": "ok", "url": f"http://{ip}:{port}/"}

    monkeypatch.setattr(panel, "_lan_selftest", finto)
    panel._SELFTEST_CACHE.update(key=None, at=0.0, res=None)
    try:
        a = panel._lan_selftest_cached("10.0.0.2", 8341)
        b = panel._lan_selftest_cached("10.0.0.2", 8341)
        assert a == b and len(chiamate) == 1
        # porta diversa: la cache non vale, il selftest si rifà
        panel._lan_selftest_cached("10.0.0.2", 8342)
        assert len(chiamate) == 2
    finally:
        panel._SELFTEST_CACHE.update(key=None, at=0.0, res=None)


# ------------------------------------------------------- GET API e origine
@pytest.fixture
def server(monkeypatch):
    """Pannello in ascolto su porta effimera, in 127.0.0.1."""
    import functools
    import http.server

    import panel

    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: set())
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())

    handler = functools.partial(panel.PanelHandler, directory=str(BASE))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    panel.RUNTIME_PORT = httpd.server_address[1]
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()


def _req(port, method, path, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        h = {"Host": f"127.0.0.1:{port}"}
        h.update(headers or {})
        conn.request(method, path, headers=h)
        r = conn.getresponse()
        return r.status, r.read()
    finally:
        conn.close()


def test_get_api_cross_site_rifiutata(server):
    """Una GET "semplice" cross-site non fa preflight: il browser la esegue.
    Le API di lettura restano locali ma /api/export_single scrive un file."""
    status, body = _req(server, "GET", "/api/state",
                        headers={"Sec-Fetch-Site": "cross-site",
                                 "Origin": "https://evil.example.com"})
    assert status == 403
    assert json.loads(body)["ok"] is False


def test_get_api_same_origin_e_client_senza_header_ok(server):
    status, _ = _req(server, "GET", "/api/state",
                     headers={"Sec-Fetch-Site": "same-origin"})
    assert status == 200
    # curl/script: nessun Origin/Sec-Fetch-Site, non è un vettore CSRF
    status, _ = _req(server, "GET", "/api/state")
    assert status == 200


# ------------------------------------------------------- root/HEAD dedupe
def test_root_e_favicon_per_get_e_head(server):
    status, body = _req(server, "GET", "/")
    assert status == 200 and b"Generatore lezioni" in body
    status, body = _req(server, "HEAD", "/")
    assert status == 200 and body == b""
    for metodo in ("GET", "HEAD"):
        status, body = _req(server, metodo, "/favicon.ico")
        assert status == 204 and body == b""


# ------------------------------------------------------------------ netdiag
def test_netdiag_disco_e_porta_calcolati_una_volta(monkeypatch):
    from tools import netdiag
    conta = {"disco": 0, "porta": 0}

    def disco():
        conta["disco"] += 1
        return {"totale_mb": 1000.0, "liberi_mb": 512.0}

    def porta(_p):
        conta["porta"] += 1
        return True

    monkeypatch.setattr(netdiag, "disk_free_mb", disco)
    monkeypatch.setattr(netdiag, "port_free", porta)
    monkeypatch.setattr(netdiag, "configured_ip", lambda: ("", ["10.0.0.2"]))
    d = netdiag.diagnose(8341)
    assert conta == {"disco": 1, "porta": 1}
    assert d["disk_free_gb"] == 0.5
    assert d["port_free"] is True and d["porta_libera"] is True


def test_netdiag_chiude_il_socket():
    src = (BASE / "tools" / "netdiag.py").read_text(encoding="utf-8")
    assert "with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:" in src


# ---------------------------------------------------------------- QR in cache
def test_qr_png_in_cache():
    from tools import qr
    qr.qr_png_bytes.cache_clear()
    a = qr.qr_png_bytes("http://192.168.0.2:8341/", scale=6, border=4)
    info1 = qr.qr_png_bytes.cache_info()
    b = qr.qr_png_bytes("http://192.168.0.2:8341/", scale=6, border=4)
    info2 = qr.qr_png_bytes.cache_info()
    assert a == b and a.startswith(b"\x89PNG")
    assert info2.hits == info1.hits + 1


# --------------------------------------------------- file unico senza mp3
def test_file_unico_senza_mp3_morti(tmp_path):
    """Il player è senza voce: gli mp3 delle lezioni vecchie non servono e
    non devono gonfiare il file unico (prima finivano come data URI base64)."""
    from export_single import export_single
    d = tmp_path / "Prova_lesson"
    (d / "assets" / "audio").mkdir(parents=True)
    (d / "assets" / "audio" / "narration-01.mp3").write_bytes(b"ID3" + b"\x00" * 4000)
    (d / "main.css").write_text("body{}", encoding="utf-8")
    (d / "main.js").write_text("// js", encoding="utf-8")
    (d / "index.html").write_text(
        '<html><head><link rel="stylesheet" href="main.css">'
        '<script src="lesson-data.js"></script>'
        '<script src="main.js"></script></head><body></body></html>',
        encoding="utf-8")
    (d / "lesson-data.js").write_text(
        'window.LESSON_DATA = {"titolo": "Prova", "slides": ['
        '{"title": "Apertura", "audio": "./assets/audio/narration-01.mp3", '
        '"words": [["Ciao", 0, 1]], "caption": "./assets/captions/narration-01.vtt", '
        '"blocks": [{"h1": "Titolo"}], "narration": "Testo"}]};\n',
        encoding="utf-8")
    out = export_single(d, tmp_path / "Prova_singola.html")
    html = out.read_text(encoding="utf-8")
    assert "data:audio/mpeg;base64" not in html
    assert "assets/audio/narration-01.mp3" not in html
    assert '"audio"' not in html.split("window.LESSON_DATA", 1)[1][:600]
    assert '"title": "Apertura"' in html
    assert len(html) < 200000   # niente base64: il file resta leggero


# ------------------------------------------------------------- grafica 58
def test_passi_del_pannello_numerati_di_seguito():
    assert 'class="step">1</span> Genera la lezione' in PANEL_HTML
    assert 'class="step">2</span> Lezioni generate' in PANEL_HTML
    assert 'class="step">3</span> Condividi in classe' in PANEL_HTML
    assert 'class="step">4</span>' not in PANEL_HTML


def test_scrollbar_e_focus_nel_pannello_e_nell_hub():
    for css in (PANEL_CSS, HUB_CSS):
        assert "scrollbar-width:thin" in css
        assert "*::-webkit-scrollbar" in css
    assert "a:focus-visible" in PANEL_CSS
    assert "details summary::marker" in PANEL_CSS
    assert "::selection" in HUB_CSS
