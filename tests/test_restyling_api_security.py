# -*- coding: utf-8 -*-
"""Test storici di restyling consolidati per tema.

File originali: test_restyling42.py, test_restyling53.py, test_restyling54.py, test_restyling58.py, test_restyling59.py, test_restyling61.py, test_restyling62.py, test_restyling71.py, test_restyling86.py.
Le sezioni restano autonome; eventuali nomi duplicati sono suffissati con _rNN.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import functools
import http.client
import http.server
import subprocess
import sys
import threading
from pathlib import Path
import gzip
import hashlib
import os
import shutil
import tempfile
import pytest
import json
import base64
import re
from http_safety import same_origin_post




# ============================================================
# Sezione originale: tests/test_restyling42.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 42: pagine di errore HTTP in livrea (override send_error),
colori ANSI solo su tty in check_env/avvia (NO_COLOR rispettato),
<noscript> esplicativo nel player, accento hover sui risultati di ricerca.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def _server(tmp_path):
    import start_lesson
    (tmp_path / "index.html").write_text("<h1>ok</h1>", encoding="utf-8")
    handler = functools.partial(start_lesson._RangeHandler, directory=str(tmp_path))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def test_404_in_livrea_con_header_unici(tmp_path):
    httpd = _server(tmp_path)
    try:
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
        c.request("GET", "/pagina-che-non-esiste")
        r = c.getresponse()
        body = r.read().decode("utf-8", "replace")
        nomi = [k.lower() for k, _ in r.getheaders()]
        vals = {k.lower(): v for k, v in r.getheaders()}
        c.close()
    finally:
        httpd.shutdown()
    assert r.status == 404
    assert "404 — Pagina non trovata" in body
    assert "Torna all'elenco delle lezioni" in body
    assert 'class="empty"' in body  # stessa livrea dell'hub
    assert vals.get("x-frame-options") == "DENY"
    dup = [n for n in set(nomi) if nomi.count(n) > 1]
    assert not dup, f"intestazioni duplicate: {dup}"


def test_errore_head_senza_body_ma_con_length(tmp_path):
    httpd = _server(tmp_path)
    try:
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
        c.request("HEAD", "/pagina-che-non-esiste")
        r = c.getresponse()
        body = r.read()
        clen = int(r.getheader("Content-Length"))
        c.close()
    finally:
        httpd.shutdown()
    assert r.status == 404
    assert body == b"" and clen > 0


def test_pagina_errore_escapa_il_motivo():
    import start_lesson
    html = start_lesson._error_page(500, "<b>boom</b>")
    assert "&lt;b&gt;boom&lt;/b&gt;" in html
    assert "<b>boom</b>" not in html


def test_check_env_senza_colori_in_pipe():
    r = subprocess.run([sys.executable, str(BASE / "src" / "check_env.py")],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60, cwd=str(BASE))
    assert "\x1b[" not in r.stdout
    # 9router è un requisito bloccante: su CI/macchine senza 9router l'esito
    # è "MANCA...", su una macchina configurata è "PRONTO". In entrambi i casi
    # lo status deve essere esplicito e senza codici colore.
    assert ("PRONTO" in r.stdout) or ("MANCA QUALCOSA DI ESSENZIALE" in r.stdout)


def test_colori_cli_solo_su_tty():
    for nome in ("check_env.py", "avvia.py"):
        src = (BASE / "src" / nome).read_text(encoding="utf-8")
        assert "isatty()" in src and "NO_COLOR" in src, nome


def test_noscript_nel_player(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova 42", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "<noscript>" in html and "serve JavaScript" in html
    css = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    assert ".noscript-msg" in css


def test_risultati_ricerca_con_accento():
    css = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    assert "#sres button:hover" in css and "border-left-color:var(--accent)" in css

# ============================================================
# Sezione originale: tests/test_restyling53.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 53: cache della compressione gzip (stesso payload per tutti i tablet,
invalidato da mtime/dimensione), CSP e Permissions-Policy su ogni risposta,
bind LAN di start_lesson solo su richiesta esplicita, campo morto rimosso
dall'estrattore HTML.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def test_gzip_cache_riusa_e_si_invalida_col_file(tmp_path):
    import start_lesson as sl

    f = tmp_path / "a.css"
    f.write_bytes(b"body{color:red}\n" * 300)
    with sl._GZ_LOCK:
        sl._GZ_CACHE.clear()

    primo = sl._gzip_cached(str(f))
    secondo = sl._gzip_cached(str(f))
    assert primo and primo is secondo, "la seconda richiesta ha ricompresso il file"
    assert gzip.decompress(primo).startswith(b"body{color:red}")

    vecchio_mtime = f.stat().st_mtime_ns
    f.write_bytes(b"body{color:blue}\n" * 400)
    os.utime(f, ns=(vecchio_mtime, vecchio_mtime + 2_000_000_000))
    terzo = sl._gzip_cached(str(f))
    assert terzo is not primo, "il file cambiato ha riusato il gzip vecchio"
    assert gzip.decompress(terzo).startswith(b"body{color:blue}")


def test_csp_e_permessi_su_ogni_risposta():
    import start_lesson as sl

    root = Path(tempfile.mkdtemp())
    (root / "a.css").write_bytes(b"body{color:red}\n" * 200)
    handler = functools.partial(sl._RangeHandler, directory=str(root))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/a.css", headers={"Accept-Encoding": "gzip"})
        r = c.getresponse()
        r.read()
        testate = [(k.lower(), v) for k, v in r.getheaders()]
        c.close()
    finally:
        httpd.shutdown()
        shutil.rmtree(root, ignore_errors=True)

    valori = dict(testate)
    nomi = [k for k, _ in testate]
    csp = valori.get("content-security-policy", "")
    assert "default-src 'self'" in csp
    assert "object-src 'none'" in csp
    assert "base-uri 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert valori.get("permissions-policy") == "camera=(), microphone=(), geolocation=()"
    assert nomi.count("content-security-policy") == 1
    assert nomi.count("x-frame-options") == 1


def test_lan_solo_su_richiesta_esplicita():
    src = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    corpo = src.split("def serve(")[1]
    assert 'host = "0.0.0.0" if os.environ.get("LEZIONI_LAN") == "1" else "127.0.0.1"' in corpo
    assert "find_port(host=host)" in corpo
    assert "ThreadingHTTPServer((host, port)" in corpo
    assert 'if host == "0.0.0.0":' in corpo


class _RispostaFinta:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def read(self, n=-1):
        if n < 0:
            n = len(self.data) - self.pos
        pezzo = self.data[self.pos:self.pos + n]
        self.pos += len(pezzo)
        return pezzo

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_whisper_download_verificato_con_sha256(tmp_path, monkeypatch):
    from tools import whisper_cpp as w

    data = b"x" * 1_000_001
    monkeypatch.setattr(w, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(w.urllib.request, "urlopen",
                        lambda url, timeout: _RispostaFinta(data))
    monkeypatch.setitem(w._MODEL_SHA256, "tiny", hashlib.sha256(data).hexdigest())
    p = w.model_path("tiny")
    assert p.read_bytes() == data


def test_whisper_download_manomesso_rifiutato(tmp_path, monkeypatch):
    from tools import whisper_cpp as w

    data = b"y" * 1_000_001
    monkeypatch.setattr(w, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(w.urllib.request, "urlopen",
                        lambda url, timeout: _RispostaFinta(data))
    monkeypatch.setitem(w._MODEL_SHA256, "tiny", "0" * 64)
    with pytest.raises(RuntimeError, match="SHA-256"):
        w.model_path("tiny")
    assert not (tmp_path / "ggml-tiny.bin").exists()
    assert not (tmp_path / "ggml-tiny.part").exists()


def test_upload_non_puo_usurpare_il_nome_di_un_export(tmp_path):
    from tools.uploads import save_upload
    with pytest.raises(ValueError, match="riservato"):
        save_upload(tmp_path, "male_singola.html", b"<script>alert(1)</script>",
                    {".html"}, 1000)
    assert not (tmp_path / "male_singola.html").exists()


def test_estrattore_html_senza_campo_morto():
    from tools.sources import _HtmlExtractor
    h = _HtmlExtractor()
    assert not hasattr(h, "sections")
    assert h._head_buf == ""
    h.feed("<h2>Titolo</h2><p>Testo</p>")
    h.close()
    assert h.paras == [{"heading": "Titolo", "paras": ["Testo"]}]

# ============================================================
# Sezione originale: tests/test_restyling54.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 54: il server delle lezioni non è più un file manager.

Prima l'hub e la modalità "una lezione" servivano QUALSIASI file dentro una
cartella lezione: report.html (le valutazioni del docente), le copie
*_singola.html e gli elenchi delle sottocartelle. In più mancava il controllo
dell'header Host e ogni file apriva una connessione TCP nuova.

Qui si verifica il contratto nuovo: solo i file del player, niente elenchi,
Host di questa macchina, keep-alive HTTP/1.1 con intestazioni non duplicate.
"""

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
    assert "#f7f1e2" in PANEL_JS and "#1a150d" in PANEL_JS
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

# ============================================================
# Sezione originale: tests/test_restyling58.py
# ============================================================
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
def server_r58(monkeypatch):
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


def test_get_api_cross_site_rifiutata(server_r58):
    """Una GET "semplice" cross-site non fa preflight: il browser la esegue.
    Le API di lettura restano locali ma /api/export_single scrive un file."""
    status, body = _req(server_r58, "GET", "/api/state",
                        headers={"Sec-Fetch-Site": "cross-site",
                                 "Origin": "https://evil.example.com"})
    assert status == 403
    assert json.loads(body)["ok"] is False


def test_get_api_same_origin_e_client_senza_header_ok(server_r58):
    status, _ = _req(server_r58, "GET", "/api/state",
                     headers={"Sec-Fetch-Site": "same-origin"})
    assert status == 200
    # curl/script: nessun Origin/Sec-Fetch-Site, non è un vettore CSRF
    status, _ = _req(server_r58, "GET", "/api/state")
    assert status == 200


# ------------------------------------------------------- root/HEAD dedupe
def test_root_e_favicon_per_get_e_head(server_r58):
    status, body = _req(server_r58, "GET", "/")
    assert status == 200 and b"Generatore lezioni" in body
    status, body = _req(server_r58, "HEAD", "/")
    assert status == 200 and body == b""
    for metodo in ("GET", "HEAD"):
        status, body = _req(server_r58, metodo, "/favicon.ico")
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

# ============================================================
# Sezione originale: tests/test_restyling59.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 59: code review del player (tre bug veri), upload più sicuri,
pannello senza stili inline, pillola di stato.

- main.js: `function aggiorna()` era duplicata con un blocco annidato: il
  richiamo esterno non faceva nulla e l'etichetta Schermo/Esci non si
  aggiornava mai. In più `span:not(.ic)` colpiva `.ico` (l'SVG) del bottone
  in testata: ora si cerca `.lbl` e poi il testo semplice del menu.
- main.js: `btnContrast._apply` non esisteva da nessuna parte: dopo il clic o
  Ctrl+Alt+T l'icona del contrasto restava ◐. Ora un solo `paintContrastBtn()`
  ridipinge icona, classe e titolo a ogni cambio.
- main.js: il suggerimento di «trova l'errore» era troncato a metà frase
  ("la parte sbagliata è “") per una concatenazione persa: torna `+ badPhrase`.
- uploads: nomi non scrivibili su Windows (caratteri vietati, punto finale,
  CON/NUL/COM1...) rifiutati con un messaggio chiaro invece di un OSError.
- pannello: via i 19 style="" dal markup (classi utility), statusline come
  pillola con indicatore verde/rosso, lan e cronologia caricate in parallelo.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")


# ------------------------------------------------------------- player: bug
def test_mainjs_aggiorna_non_duplicata():
    """La doppia `function aggiorna() {` annidava il corpo: il richiamo
    esterno dichiarava soltanto una funzione e non aggiornava nulla."""
    assert "function aggiorna() {\n  function aggiorna() {" not in PLAYER_JS
    assert PLAYER_JS.count("function aggiorna() {") == 1


def test_mainjs_etichetta_schermo_intero_non_colpisce_la_icona():
    """`span:not(.ic)` colpiva `.ico` (lo span dell'SVG) del bottone in
    testata: si cerca prima `.lbl`, poi il testo semplice del menu."""
    assert "n.querySelector('span:not(.ic)')" not in PLAYER_JS
    assert "n.querySelector('.lbl') || n.querySelector('span:not(.ic):not(.ico)')" in PLAYER_JS


def test_mainjs_contrasto_ridipinge_il_bottone():
    """`btnContrast._apply` non esisteva: dopo il clic l'icona restava ◐."""
    assert "btnContrast._apply" not in PLAYER_JS
    assert "function paintContrastBtn()" in PLAYER_JS
    assert "btnContrast.onclick = () => toggleContrast();" in PLAYER_JS
    assert PLAYER_JS.count("paintContrastBtn();") >= 3


def test_mainjs_suggerimento_errore_non_troncato():
    """Il testo si fermava a `“` senza la frase sbagliata né la chiusura."""
    assert "+ badPhrase + '\\u201d.';" in PLAYER_JS
    assert "Suggerimento: la parte sbagliata \\u00e8 \\u201c'" in PLAYER_JS


# --------------------------------------------------------------- uploads
def test_uploads_rifiuta_nomi_non_scrivibili(tmp_path):
    from tools.uploads import save_upload
    ext = {".txt"}
    for brutto in ("CON.txt", "nul.txt", "com1.txt", 'a<b>.txt',
                   'a|b.txt', 'a?b.txt', "nome" + chr(0) + ".txt"):
        with pytest.raises(ValueError):
            save_upload(tmp_path, brutto, b"x", ext, 100)
    # un nome con spazi e parentesi resta valido
    name, _, _ = save_upload(tmp_path, "lezione (2).txt", b"ok", ext, 100)
    assert name == "lezione (2).txt"


# ------------------------------------------------------------- pannello
def test_pannello_senza_style_inline():
    """Gli spazi e le dimensioni stavano in 19 style="" sparsi: ora sono
    classi utility in panel.css."""
    assert 'style="' not in PANEL_HTML
    for cls in ("upcenter", "sm", "mt8", "mt10", "mt14", "mt16", "mb8",
                "upcount", "chkline"):
        assert f".{cls}{{" in PANEL_CSS, f"manca la utility .{cls}"
        assert f"{cls}" in PANEL_HTML, f"la utility .{cls} non e' nel markup"


def test_statusline_a_pillola_con_indicatore():
    assert "#statusline::before" in PANEL_CSS
    assert "#statusline.off::before" in PANEL_CSS
    assert "classList.add('off')" in PANEL_JS
    assert "classList.remove('off')" in PANEL_JS
    # dopo un errore il ridisegno non deve restare bloccato dalla firma uguale
    assert "if ($('#statusline').classList.contains('off')) _stateSig = '';" in PANEL_JS


def test_loadlan_in_parallelo():
    """Lan e cronologia partivano con due await in fila."""
    assert "const histP = api('history').catch(() => null);" in PANEL_JS
    assert "const h = await histP;" in PANEL_JS

# ============================================================
# Sezione originale: tests/test_restyling61.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 61: CSP a hash per il pannello (niente 'unsafe-inline'), stamp delle
lezioni con os.scandir, migrazione del glossario legacy, micro-interazioni.

- La pagina del pannello e' un documento unico con <style> e <script> inline:
  la sua CSP cita l'hash sha256 esatto di quei due blocchi invece di
  concedere 'unsafe-inline' a tutta la pagina. Un markup iniettato non puo'
  eseguire script ne' stili propri. Lezioni/hub restano sulla CSP default.
- `_tree_mtime` replica lo stamp di `rglob` con os.scandir (~11x piu' veloce).
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def _sha_r61(text):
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
    assert _sha_r61(css) in csp
    assert _sha_r61(js) in csp


@pytest.fixture
def server_r61(monkeypatch):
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


def test_pagina_del_pannello_ha_la_csp_a_hash(server_r61):
    status, csp = _csp_di(server_r61, "/")
    assert status == 200
    assert "sha256-" in csp and "'unsafe-inline'" not in csp
    assert "frame-ancestors 'none'" in csp
    # le API (JSON) restano sulla CSP predefinita, che non e' quella a hash
    status, csp_api = _csp_di(server_r61, "/api/history")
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

# ============================================================
# Sezione originale: tests/test_restyling62.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 62: CSP a hash anche per l'hub, isolamento del fixture HTTP,
badge "incompleta" colorato, focus/selection nei report.

- L'hub (`_hub_page()`) e' un documento unico con <script> inline (tema,
  ricerca, pulsante tema) e <style> inline: `hub_csp()` cita l'hash sha256
  esatto di quei blocchi, niente 'unsafe-inline'. Vale sia per `serve()`
  (`_HubBaseHandler._write_hub`) sia per la pagina servita dal pannello ai
  client della rete di classe.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def _sha_r62(testo):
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
        assert _sha_r62(corpo) in csp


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
def server_r62(monkeypatch):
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


def test_pannello_serve_hub_con_csp_a_hash(server_r62, monkeypatch):
    """Dalla rete di classe il pannello mostra l'hub: anche li' CSP a hash."""
    import panel
    monkeypatch.setattr(panel, "_loopback", lambda _h: False)
    c = http.client.HTTPConnection("127.0.0.1", server_r62, timeout=10)
    try:
        c.request("GET", "/", headers={"Host": f"127.0.0.1:{server_r62}"})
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

# ============================================================
# Sezione originale: tests/test_restyling71.py
# ============================================================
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


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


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

# ============================================================
# Sezione originale: tests/test_restyling86.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 86: review — thread safety dei globali in sources.py.

- `_OCR_LINGUE` protetto da lock (una sola esecuzione di Tesseract alla volta);
- `_WHISPER_MODEL`/`_WHISPER_BACKEND` assegnati sotto il lock delle
  cache dei modelli Whisper (niente scritture sovrapposte da job paralleli);
- `_TRANSCRIBE_PROGRESS` protetto da lock (set atomico).
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

SOURCES = (BASE / "tools" / "sources.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_ocr_lingue_sotto_lock():
    assert "_OCR_LINGUE_LOCK = threading.Lock()" in SOURCES
    assert "with _OCR_LINGUE_LOCK:" in SOURCES


def test_whisper_globals_sotto_lock():
    # le assegnazioni di _WHISPER_MODEL/_WHISPER_BACKEND devono stare dentro
    # il blocco `with _WHISPER_MODELS_LOCK:`, non dopo
    for backend in ("faster-whisper", "whisper", "whisper-cpp"):
        blocco = SOURCES.split(f'_WHISPER_MODELS[name] = (model, "{backend}")', 1)[1]
        # la riga successiva (fino a return) deve contenere l'assegnazione
        righe = blocco.split("\n", 3)
        assert any("_WHISPER_MODEL, _WHISPER_BACKEND = model" in r for r in righe[:3]), backend


def test_transcribe_progress_sotto_lock():
    assert "_TRANSCRIBE_PROGRESS_LOCK = threading.Lock()" in SOURCES
    assert "with _TRANSCRIBE_PROGRESS_LOCK:" in SOURCES


def test_leggimi_menziona_review_86():
    assert "Restyling 86" in LEGGIMI
