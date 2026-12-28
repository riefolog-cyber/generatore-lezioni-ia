# -*- coding: utf-8 -*-
"""Restyling 42: pagine di errore HTTP in livrea (override send_error),
colori ANSI solo su tty in check_env/avvia (NO_COLOR rispettato),
<noscript> esplicativo nel player, accento hover sui risultati di ricerca.
"""
import functools
import http.client
import http.server
import subprocess
import sys
import threading
from pathlib import Path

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
