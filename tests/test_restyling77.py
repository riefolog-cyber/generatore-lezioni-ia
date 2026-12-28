# -*- coding: utf-8 -*-
"""Giro 77: restyling "Inchiostro" su player/pannello/hub/report + review.

- layer grafico "Inchiostro" in coda ai quattro fogli: titoli con grazie,
  superfici piatte, filetti d'accento, angoli compatti; nessun color-mix o
  animazione nuovi (compatibilita' iPhone e costo zero sul telefono);
- performance: via backdrop-filter da testata pannello/hub/player e griglia
  di puntini fissa del player; documento del pannello e indice dell'hub
  compressi con gzip quando il browser lo accetta;
- iPhone: il layer 77 dell'hub rimette le aree sicure del notch (env) nei
  padding del corpo, che il layer 69 aveva sovrascritto;
- robustezza: load_config cache per nanosecondi e restituisce una copia;
  POST con JSON che non e' un oggetto rifiutata con 400 parlante.
"""
import functools
import gzip
import http.client
import http.server
import io
import re
import sys
import threading
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
MARK = "restyling 77 — Inchiostro"
MARK_HUB = "restyling 77 — Inchiostro"


def _layer(css, mark=MARK):
    assert mark in css
    parte = css.split(mark, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return re.sub(r"/\*.*?\*/", "", parte, flags=re.S)


def test_restyling_presente_sulle_quattro_superfici():
    from tools import report_style
    for css, mark in ((PLAYER_CSS, MARK), (PANEL_CSS, MARK),
                      (HUB_CSS, MARK_HUB), (report_style.REPORT_CSS, MARK)):
        coda = _layer(css, mark)
        assert coda.count("{") == coda.count("}"), "graffe sbilanciate nel layer 77"
        assert "@media print" in coda
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
    # titoli con grazie su tutte le superfici (tranne il report, dove stanno
    # nelle regole di h1/h2)
    assert "Georgia" in _layer(PLAYER_CSS)
    assert "Georgia" in _layer(PANEL_CSS)
    assert "Georgia" in _layer(HUB_CSS)
    assert "Georgia" in _layer(report_style.REPORT_CSS)


def test_identita_editoriale_e_reset():
    coda = _layer(PLAYER_CSS)
    assert "border-radius:14px" in coda  # slide di carta
    assert "#slide.cover{\n  padding:56px 40px 60px;" in coda
    assert "align-items:flex-start;text-align:left;" in coda
    assert "background:none;color:var(--text);-webkit-text-fill-color:var(--text);" in coda
    assert "@media (forced-colors:active)" in coda
    assert "header{\n    margin:0;border:0;border-bottom:1px solid #ddd;border-radius:0;" in coda
    coda = _layer(PANEL_CSS)
    assert "border-top:2px solid var(--accent)" in coda
    assert "@media (forced-colors:active){body::before{display:none}}" in coda
    assert "body::before{display:none!important}" in coda
    coda = _layer(HUB_CSS)
    assert "border-left:3px solid var(--accent)" in coda
    from tools import report_style
    coda = _layer(report_style.REPORT_CSS)
    assert ".top::before{display:none}" in coda
    assert "thead th{" in coda


def test_performance_via_blur_e_puntini():
    coda = _layer(PLAYER_CSS)
    assert "backdrop-filter:none;-webkit-backdrop-filter:none;" in coda
    assert "body::after{display:none}" in coda
    assert "will-change:auto" in coda
    for css in (PANEL_CSS, HUB_CSS):
        assert "backdrop-filter:none;-webkit-backdrop-filter:none;" in _layer(css)


def test_hub_aree_sicure_rimesse_nel_layer_77():
    coda = _layer(HUB_CSS)
    assert ("padding:calc(30px + env(safe-area-inset-top)) "
            "calc(18px + env(safe-area-inset-right)) "
            "calc(58px + env(safe-area-inset-bottom)) "
            "calc(18px + env(safe-area-inset-left));") in coda
    assert ("padding:calc(22px + env(safe-area-inset-top)) "
            "calc(12px + env(safe-area-inset-right)) "
            "calc(44px + env(safe-area-inset-bottom)) "
            "calc(12px + env(safe-area-inset-left))") in coda


def test_nessuna_regola_base_duplicata_dai_layer():
    pulito = re.sub(r"/\*.*?\*/", "", PANEL_CSS, flags=re.S)
    for sel in (r"^\.card\{", r"^\.mk\{", r"^\.upzone\{", r"^#log\{"):
        assert len(re.findall(sel, pulito, flags=re.M)) == 1, sel
    pulito = re.sub(r"/\*.*?\*/", "", PLAYER_CSS, flags=re.S)
    for sel in (r"^#pfill \{", r"^\.opt \{", r"^\.callout \{"):
        assert len(re.findall(sel, pulito, flags=re.M)) == 1, sel


def test_shell_version_e_titoli_con_grazie():
    assert 'SHELL_VERSION = "67"' in TEMPLATE
    assert '--font-display:Georgia' in PLAYER_CSS


# ------------------------------------------------------- gzip documento pannello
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


def _get(port, path, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request("GET", path, headers=headers or {})
        r = c.getresponse()
        body = r.read()
        vals = {k.lower(): v for k, v in r.getheaders()}
        nomi = [k.lower() for k, _ in r.getheaders()]
        return r.status, body, vals, nomi
    finally:
        c.close()


def test_pannello_html_compresso_con_gzip(panel_server):
    import panel
    status, body, vals, nomi = _get(panel_server, "/",
                                    {"Accept-Encoding": "gzip"})
    assert status == 200
    assert vals.get("content-encoding") == "gzip"
    assert vals.get("vary") == "Accept-Encoding"
    assert int(vals["content-length"]) == len(body)
    assert not [n for n in set(nomi) if nomi.count(n) > 1]
    html = gzip.decompress(body).decode("utf-8")
    assert html == panel.PANEL_HTML
    # senza gzip: testo semplice, stessa pagina
    status, body2, vals2, _ = _get(panel_server, "/")
    assert status == 200 and "content-encoding" not in vals2
    assert body2.decode("utf-8") == panel.PANEL_HTML


# --------------------------------------------------------------- gzip hub
def test_hub_html_compresso_con_gzip(tmp_path):
    import start_lesson as sl

    pagina = ("<!DOCTYPE html><html><head><style>body{color:#111}</style>"
              "</head><body><p>hub di prova</p>"
              "<script>1</script></body></html>")

    class Hub(sl._HubBaseHandler):
        hub_html = pagina
        allowed = frozenset()

    handler = functools.partial(Hub, directory=str(tmp_path))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    try:
        status, body, vals, nomi = _get(port, "/", {"Accept-Encoding": "gzip"})
        assert status == 200
        assert vals.get("content-encoding") == "gzip"
        assert vals.get("vary") == "Accept-Encoding"
        assert int(vals["content-length"]) == len(body)
        assert gzip.decompress(body).decode("utf-8") == pagina
        assert "sha256-" in vals.get("content-security-policy", "")
        assert not [n for n in set(nomi) if nomi.count(n) > 1]
        # HEAD: stesse intestazioni, nessun corpo
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            c.request("HEAD", "/", headers={"Accept-Encoding": "gzip"})
            r = c.getresponse()
            assert r.status == 200
            assert r.getheader("Content-Encoding") == "gzip"
            assert r.read() == b""
        finally:
            c.close()
    finally:
        httpd.shutdown()
        httpd.server_close()


# ------------------------------------------------------- json e configurazione
def test_read_json_body_rifiuta_non_oggetto():
    import panel

    class Headers:
        n = "2"

        def get_all(self, _k):
            return [self.n]

    h = panel.PanelHandler.__new__(panel.PanelHandler)
    h.headers = Headers()
    h.rfile = io.BytesIO(b"[]")
    with pytest.raises(ValueError, match="Corpo JSON non valido"):
        h._read_json_body()
    h.headers.n = "7"
    h.rfile = io.BytesIO(b'{"a":1}')
    assert h._read_json_body() == {"a": 1}


def test_load_config_cache_ns_e_copia(tmp_path, monkeypatch):
    import common
    monkeypatch.setattr(common, "BASE", tmp_path)
    monkeypatch.setattr(common, "_CFG_CACHE", None)
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text('{"theme": "light"}', encoding="utf-8")
    primo = common.load_config()
    assert primo["theme"] == "light"
    # chi chiama puo' modificare il proprio dizionario senza sporcare la cache
    primo["theme"] = "dark"
    assert common.load_config()["theme"] == "light"
    # riscrittura ravvicinata (stesso secondo): il mtime in ns la vede
    import os
    cfg_file.write_text('{"theme": "dark"}', encoding="utf-8")
    st = cfg_file.stat()
    os.utime(cfg_file, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    assert common.load_config()["theme"] == "dark"
