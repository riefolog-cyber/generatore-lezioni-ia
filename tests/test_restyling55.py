# -*- coding: utf-8 -*-
"""Giro 55: report e hub in livrea, corpo HTTP con confini validi.

I due report (lezione e classe) erano due documenti con lo stesso impianto
grafico copiato in due stringhe Python. Qui si verifica il foglio condiviso:
tema chiaro/scuro automatico, tabelle e stampa, escaping del titolo.

Inoltre: il Content-Length negativo faceva bloccare `rfile.read(-1)` fino
alla chiusura della socket (un thread appeso per ogni richiesta), e la
whitelist degli asset della lezione serviva ancora SVG/ICO, tipi che il
player non usa e che possono eseguire script sulla stessa origine.
"""
import functools
import http.server
import socket
import sys
import threading
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

from tools import class_report  # noqa: E402
from tools import report_style  # noqa: E402
from tools.common import write_report  # noqa: E402


def _report(studente):
    return {"studente": studente, "lezione": "Prova_lesson", "punti": "8/10",
            "precisione": "80%", "errori": 2, "tempo_min": 12,
            "data": "2026-12-15",
            "risposte": [{"tipo": "quiz", "esito": True},
                         {"tipo": "quiz", "esito": False}]}


# --------------------------------------------------------------- report
def test_foglio_report_condiviso():
    css = report_style.REPORT_CSS
    compatto = css.replace(" ", "")
    assert "color-scheme:lightdark" in compatto
    assert "prefers-color-scheme:dark" in compatto
    assert "@mediaprint" in compatto
    assert "#e5566f" in css and "#ff8a3d" in css


def test_report_lezione_senza_errori(tmp_path):
    write_report(tmp_path, [], {"slide": 4, "quiz": 2})
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert report_style.REPORT_CSS in html
    assert 'name="viewport"' in html
    assert 'name="theme-color"' in html
    assert "Content-Security-Policy" in html and "default-src 'none'" in html
    assert "VALIDAZIONE OK" in html
    assert "Lezione pronta" in html
    assert 'class="stato"' in html
    assert "<thead>" in html and 'class="tablewrap"' in html


def test_report_lezione_con_avvisi(tmp_path):
    write_report(tmp_path, ["slide 1: prova"], {"slide": 1})
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "Generata con avvisi" in html
    assert 'class="stato warn"' in html
    assert "<li>slide 1: prova</li>" in html


def test_report_classe_livrea_comune(tmp_path):
    out = tmp_path / "rc.html"
    class_report.build_html([_report("Anna <b>"), _report("Mario")], out)
    html = out.read_text(encoding="utf-8")
    assert report_style.REPORT_CSS in html
    assert 'class="statgrid"' in html and 'class="stat"' in html
    assert "Precisione media" in html and "Errori totali" in html
    assert 'class="tablewrap"' in html and "<thead>" in html
    assert "Anna &lt;b&gt;" in html
    assert "Report di classe — Prova_lesson" in html


def test_titolo_report_classe_escapato(tmp_path):
    r = _report("Anna")
    r["lezione"] = "</title><script>alert(1)</script>"
    out = tmp_path / "rc.html"
    class_report.build_html([r], out)
    html = out.read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;/title&gt;" in html


def test_punti_deboli_solo_se_ci_sono_errori(tmp_path):
    r = _report("Anna")
    r["risposte"] = [{"tipo": "quiz", "esito": True}]
    out = tmp_path / "rc.html"
    class_report.build_html([r], out)
    html = out.read_text(encoding="utf-8")
    assert "Nessun punto debole" in html
    assert "da ripassare" not in html


# --------------------------------------------------------------- hub
def test_hub_ha_il_pulsante_del_tema(tmp_path, monkeypatch):
    import start_lesson as sl
    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<h1>lezione</h1>", encoding="utf-8")
    monkeypatch.setattr(sl, "list_lessons", lambda: [lez])
    html = sl._hub_page()
    assert 'id="btnHubTheme"' in html and 'class="themebtn"' in html
    assert "ic-sun" in html and "ic-moon" in html
    assert "localStorage.setItem('panel-theme'" in html
    assert "Passa al tema chiaro" in html and "Passa al tema scuro" in html
    assert "addEventListener('storage'" in html
    assert 'id="hubtheme"' in html
    css = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
    assert ".themebtn" in css
    assert 'html[data-theme="light"] .themebtn .ic-sun{display:none}' in css
    pjs = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    assert "addEventListener('storage'" in pjs


# --------------------------------------------------------------- asset
def test_asset_della_lezione_niente_svg_o_ico():
    import start_lesson as sl
    assert sl._player_file_allowed("/assets/img/foto.gif")
    assert not sl._player_file_allowed("/assets/img/icona.svg")
    assert not sl._player_file_allowed("/assets/img/favicon.ico")


# --------------------------------------------------------------- HTTP body
@pytest.fixture
def server(monkeypatch):
    """Pannello in ascolto su porta effimera, in 127.0.0.1."""
    import panel

    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: set())
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())

    handler = functools.partial(panel.PanelHandler, directory=str(BASE))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    panel.RUNTIME_PORT = httpd.server_address[1]
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()


def _raw_headers(port, payload, timeout=2.0):
    """Invia byte grezzi e legge fino alla fine delle intestazioni.

    Il timeout e' volutamente corto: prima della correzione il server
    restava appeso su `read(-1)` e il test deve fallire, non aspettare.
    """
    s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    try:
        s.sendall(payload)
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = s.recv(4096)
            if not chunk:
                break
            data += chunk
        return data
    finally:
        s.close()


@pytest.mark.parametrize("valore", ["-1", "abc", "1.5"])
def test_content_length_malformato_rifiutato_subito(server, valore):
    req = (f"POST /api/clear_history HTTP/1.1\r\n"
           f"Host: 127.0.0.1:{server}\r\n"
           f"Content-Length: {valore}\r\n"
           f"Connection: close\r\n\r\n").encode("ascii")
    data = _raw_headers(server, req)
    assert b" 400 " in data.split(b"\r\n", 1)[0], data[:200]


def test_content_length_duplicato_e_ambiguo(server):
    req = (f"POST /api/clear_history HTTP/1.1\r\n"
           f"Host: 127.0.0.1:{server}\r\n"
           "Content-Length: 0\r\nContent-Length: 5\r\n"
           "Connection: close\r\n\r\n").encode("ascii")
    data = _raw_headers(server, req)
    assert b" 400 " in data.split(b"\r\n", 1)[0], data[:200]


def test_transfer_encoding_non_supportato(server):
    req = (f"POST /api/clear_history HTTP/1.1\r\n"
           f"Host: 127.0.0.1:{server}\r\n"
           "Transfer-Encoding: chunked\r\n"
           "Connection: close\r\n\r\n0\r\n\r\n").encode("ascii")
    data = _raw_headers(server, req)
    assert b" 400 " in data.split(b"\r\n", 1)[0], data[:200]


def test_header_server_pulito(server):
    req = (f"GET /api/stato HTTP/1.1\r\n"
           f"Host: 127.0.0.1:{server}\r\n"
           "Connection: close\r\n\r\n").encode("ascii")
    data = _raw_headers(server, req)
    assert b"Server: Lezioni\r\n" in data

