# -*- coding: utf-8 -*-
"""Giro 54: il server delle lezioni non è più un file manager.

Prima l'hub e la modalità "una lezione" servivano QUALSIASI file dentro una
cartella lezione: report.html (le valutazioni del docente), le copie
*_singola.html e gli elenchi delle sottocartelle. In più mancava il controllo
dell'header Host e ogni file apriva una connessione TCP nuova.

Qui si verifica il contratto nuovo: solo i file del player, niente elenchi,
Host di questa macchina, keep-alive HTTP/1.1 con intestazioni non duplicate.
"""
import functools
import http.client
import http.server
import sys
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

CSS_PANEL = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")


# --------------------------------------------------------------- whitelist
def test_player_file_allowed_solo_file_del_player():
    import start_lesson as sl
    for path in ("/index.html", "/main.css", "/main.js", "/lesson-data.js",
                 "/manifest.json", "/sw.js", "/main.css?v=abc",
                 "/assets/audio/narration-01.mp3",
                 "/assets/captions/narration-01.vtt",
                 "/assets/img/copertina.webp", "/"):
        assert sl._player_file_allowed(path), path
    for path in ("/report.html", "/Lezione_singola.html", "/materiali/testo.docx",
                 "/assets/", "/assets/audio/", "/assets/.nascosto",
                 "/assets/audio/../../config.json", "/config.json",
                 "/%2e%2e/config.json", "/assets/audio/traccia.exe"):
        assert not sl._player_file_allowed(path), path
    # l'hub gestisce "/" da solo: un path di soli slash non deve passare la
    # guardia e finire sulla radice del progetto
    assert not sl._is_safe_request_path("/", {"Prova_lesson"})
    assert not sl._is_safe_request_path("//", {"Prova_lesson"})
    assert not sl._is_safe_request_path("/%2f", {"Prova_lesson"})


# --------------------------------------------------------- server lezione
def _lesson_tree(root):
    lez = root / "Prova_lesson"
    (lez / "assets" / "audio").mkdir(parents=True)
    (lez / "index.html").write_text("<h1>lezione</h1>", encoding="utf-8")
    (lez / "main.css").write_text("body{color:#fff}", encoding="utf-8")
    (lez / "lesson-data.js").write_text("window.LESSON_DATA={};", encoding="utf-8")
    (lez / "report.html").write_text("<h1>valutazioni</h1>", encoding="utf-8")
    (lez / "Prova_singola.html").write_text("<h1>copia</h1>", encoding="utf-8")
    (lez / "assets" / "audio" / "narration-01.mp3").write_bytes(b"ID3" + b"\x00" * 64)
    return lez


def _serve(handler_cls, directory):
    handler = functools.partial(handler_cls, directory=str(directory))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def _get(port, path, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", path, headers=headers or {})
        r = conn.getresponse()
        return r, r.read(), conn
    except Exception:
        conn.close()
        raise


def test_una_lezione_non_espone_report_ne_elenchi(tmp_path):
    import start_lesson as sl
    lez = _lesson_tree(tmp_path)
    httpd = _serve(sl._PlayerHandler, lez)
    port = httpd.server_address[1]
    try:
        r, body, c = _get(port, "/index.html")
        c.close()
        assert r.status == 200 and b"lezione" in body
        for path in ("/report.html", "/Prova_singola.html", "/assets/",
                     "/assets/audio/", "/materiali/"):
            r, body, c = _get(port, path)
            c.close()
            assert r.status == 404, (path, r.status)
            assert b"valutazioni" not in body
        r, body, c = _get(port, "/assets/audio/narration-01.mp3")
        c.close()
        assert r.status == 200 and body.startswith(b"ID3")
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_head_non_scavalca_la_whitelist(tmp_path):
    import start_lesson as sl
    lez = _lesson_tree(tmp_path)
    httpd = _serve(sl._PlayerHandler, lez)
    port = httpd.server_address[1]
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("HEAD", "/report.html")
        r = c.getresponse()
        assert r.status == 404
        assert r.read() == b""
        c.close()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_host_esterno_rifiutato_dal_server_lezione(tmp_path):
    import start_lesson as sl
    lez = _lesson_tree(tmp_path)
    httpd = _serve(sl._PlayerHandler, lez)
    port = httpd.server_address[1]
    try:
        r, body, c = _get(port, "/index.html", headers={"Host": "evil.example.com"})
        c.close()
        assert r.status == 403 and b"lezione" not in body
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_host_con_porta_sbagliata_rifiutato(tmp_path, monkeypatch):
    """La porta nell'header Host deve essere quella su cui il server ascolta:
    un rebinding non deve poter riusare un'altra porta locale."""
    import start_lesson as sl
    lez = _lesson_tree(tmp_path)
    httpd = _serve(sl._PlayerHandler, lez)
    port = httpd.server_address[1]
    monkeypatch.setattr(sl, "_LISTEN_PORT", port + 1)
    try:
        r, _body, c = _get(port, "/index.html",
                           headers={"Host": "127.0.0.1:%d" % port})
        c.close()
        assert r.status == 403
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_in_lan_accetta_ip_ma_non_domini(tmp_path, monkeypatch):
    """Con LEZIONI_LAN=1 i tablet arrivano con un IP letterale (anche di una
    scheda di rete non rilevata), ma un dominio resta rifiutato: il
    DNS-rebinding usa un nome, non un IP."""
    import start_lesson as sl
    lez = _lesson_tree(tmp_path)
    httpd = _serve(sl._PlayerHandler, lez)
    port = httpd.server_address[1]
    monkeypatch.setenv("LEZIONI_LAN", "1")
    try:
        r, body, c = _get(port, "/index.html",
                          headers={"Host": "192.168.1.50:%d" % port})
        c.close()
        assert r.status == 200 and b"lezione" in body
        r, _body, c = _get(port, "/index.html", headers={"Host": "evil.example.com"})
        c.close()
        assert r.status == 403
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_keep_alive_riusa_la_connessione_e_non_duplica_header(tmp_path):
    import start_lesson as sl
    lez = _lesson_tree(tmp_path)
    httpd = _serve(sl._PlayerHandler, lez)
    port = httpd.server_address[1]
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/index.html")
        r1 = c.getresponse()
        b1 = r1.read()
        h1 = [(k.lower(), v) for k, v in r1.getheaders()]
        c.request("GET", "/main.css")
        r2 = c.getresponse()
        b2 = r2.read()
        h2 = [(k.lower(), v) for k, v in r2.getheaders()]
        c.close()
        assert r1.status == r2.status == 200
        assert b1 and b2
        assert r1.version == 11 and r2.version == 11  # HTTP/1.1
        for testate in (h1, h2):
            nomi = [k for k, _ in testate]
            assert nomi.count("content-security-policy") == 1
            assert nomi.count("x-frame-options") == 1
            assert dict(testate).get("connection") != "close"
    finally:
        httpd.shutdown()
        httpd.server_close()


# ------------------------------------------------------------------- hub
def test_hub_serve_solo_file_del_player(tmp_path):
    import start_lesson as sl
    lez = _lesson_tree(tmp_path)

    class Hub(sl._HubBaseHandler):
        hub_html = "<!DOCTYPE html><html><body>hub</body></html>"
        allowed = frozenset({lez.name})

    httpd = _serve(Hub, tmp_path)
    port = httpd.server_address[1]
    try:
        r, body, c = _get(port, "/")
        c.close()
        assert r.status == 200 and b"hub" in body
        r, body, c = _get(port, "/%s/index.html" % lez.name)
        c.close()
        assert r.status == 200 and b"lezione" in body
        for path in ("/%s/report.html" % lez.name,
                     "/%s/Prova_singola.html" % lez.name,
                     "/%s/assets/" % lez.name,
                     "/config.json", "/../config.json"):
            r, body, c = _get(port, path)
            c.close()
            assert r.status == 404, (path, r.status)
        r, body, c = _get(port, "/%s/assets/audio/narration-01.mp3" % lez.name)
        c.close()
        assert r.status == 200 and body.startswith(b"ID3")
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_keep_alive_non_riusa_il_gzip_della_risposta_precedente(tmp_path):
    """Con keep-alive lo stesso handler serve più richieste: il gzip calcolato
    per main.css non deve finire su un MP3 con Range (che non è compresso)."""
    import start_lesson as sl
    lez = _lesson_tree(tmp_path)
    (lez / "main.css").write_text("body{color:#fff}\n" * 200, encoding="utf-8")
    httpd = _serve(sl._PlayerHandler, lez)
    port = httpd.server_address[1]
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/main.css", headers={"Accept-Encoding": "gzip"})
        r1 = c.getresponse()
        b1 = r1.read()
        assert r1.status == 200
        assert r1.getheader("Content-Encoding") == "gzip"
        assert b1.startswith(b"\x1f\x8b")
        c.request("GET", "/assets/audio/narration-01.mp3",
                  headers={"Range": "bytes=0-9"})
        r2 = c.getresponse()
        b2 = r2.read()
        c.close()
        assert r2.status == 206
        assert r2.getheader("Content-Encoding") is None
        assert b2 == b"ID3" + b"\x00" * 7
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_redirect_directory_ha_content_length_e_riusa_la_connessione(tmp_path):
    """`/lezione` senza slash finale: il 301 dello stdlib non dichiara la
    lunghezza del corpo. Con HTTP/1.1 il client resterebbe appeso sulla
    connessione keep-alive, quindi la risposta deve dire Content-Length: 0."""
    import start_lesson as sl
    lez = _lesson_tree(tmp_path)

    class Hub(sl._HubBaseHandler):
        hub_html = "<!DOCTYPE html><html><body>hub</body></html>"
        allowed = frozenset({lez.name})

    httpd = _serve(Hub, tmp_path)
    port = httpd.server_address[1]
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/%s" % lez.name)
        r = c.getresponse()
        assert r.status == 301
        assert r.getheader("Content-Length") == "0"
        assert r.read() == b""
        # la stessa connessione deve restare utilizzabile
        c.request("GET", "/%s/index.html" % lez.name)
        r2 = c.getresponse()
        assert r2.status == 200 and b"lezione" in r2.read()
        c.close()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_pannello_blocca_report_e_singole_interne(tmp_path, monkeypatch):
    import panel
    lez = _lesson_tree(tmp_path)
    (tmp_path / "Esterna_singola.html").write_text("ok", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: {lez.name})
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: {"Esterna_singola.html"})
    ammesso = panel.PanelHandler._static_allowed
    assert ammesso(None, "/%s/index.html" % lez.name)
    assert ammesso(None, "/%s/assets/audio/narration-01.mp3" % lez.name)
    assert ammesso(None, "/Esterna_singola.html")
    assert not ammesso(None, "/%s/report.html" % lez.name)
    assert not ammesso(None, "/%s/Prova_singola.html" % lez.name)
    assert not ammesso(None, "/%s/assets/" % lez.name)
    assert not ammesso(None, "/%s/index.html/altro" % lez.name)
    assert not ammesso(None, "/Esterna_singola.html/altro")
    assert not ammesso(None, "/config.json")
    assert not ammesso(None, "//")
    assert not ammesso(None, "/%2f")


# --------------------------------------------------------------- grafica
def test_hub_ha_marchio_e_tema_coerenti(tmp_path, monkeypatch):
    import start_lesson as sl
    lez = _lesson_tree(tmp_path)
    monkeypatch.setattr(sl, "list_lessons", lambda: [lez])
    html = sl._hub_page()
    assert 'class="mk"' in html and "<svg" in html
    assert 'id="hubtheme"' in html
    assert "data-theme" in html and "prefers-color-scheme: light" in html
    assert "class=\"ic\"" in html and "class=\"body\"" in html
    assert ":focus-visible" in HUB_CSS
    assert "#e5566f" in HUB_CSS and "#ff8a3d" in HUB_CSS
    assert "color-scheme:light" in HUB_CSS.replace(" ", "")


def test_pannello_tema_nativo_e_meta_allineati():
    assert 'name="theme-color"' in PANEL_HTML
    assert "meta[name=\"theme-color\"]" in PANEL_JS
    assert "#eef2fb" in PANEL_JS and "#0d1628" in PANEL_JS
    assert "color-scheme:dark" in CSS_PANEL.replace(" ", "")
    assert "color-scheme:light" in CSS_PANEL.replace(" ", "")
    assert "outline:2px solid color-mix(in srgb,var(--accent) 60%,transparent)" \
        not in CSS_PANEL.replace(" ", "")


def test_avviso_codice_stantio_nascosto_finche_non_serve():
    """#stale era visibile anche con il codice aggiornato: il pannello lo
    mostrava a ogni avvio, allarmando il docente senza motivo."""
    assert 'id="stale" hidden' in PANEL_HTML
    assert "stale.hidden = !s.pipeline_stantia" in PANEL_JS


def test_player_dichiara_lo_scheme_di_colore(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova 54", tema="dark")
    css = (tmp_path / "main.css").read_text(encoding="utf-8")
    assert "color-scheme:dark" in css.replace(" ", "")
    pt.write_player(tmp_path, "Prova 54 chiara", tema="light")
    css = (tmp_path / "main.css").read_text(encoding="utf-8")
    assert "color-scheme:light" in css.replace(" ", "")
    assert pt.SHELL_VERSION == "67"
