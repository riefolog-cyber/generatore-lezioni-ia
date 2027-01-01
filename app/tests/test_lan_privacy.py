# -*- coding: utf-8 -*-
"""Privacy della condivisione in classe (LAN).

Dalla LAN si vedono solo l'indice e i file del player delle lezioni. I file di
progetto (config.json, sorgenti, log, stato), report.html, i materiali e il
file singolo della lezione restano fuori portata anche in LAN.
"""
import functools
import http.client
import http.server
import threading

SEGRETO = "VALORE-RISERVATO-DEL-DOCENTE"


def _progetto(tmp_path):
    (tmp_path / "config.json").write_text(
        '{"llm_api_key": "%s"}' % SEGRETO, encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "panel.py").write_text("# " + SEGRETO, encoding="utf-8")
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "app.log").write_text(SEGRETO, encoding="utf-8")
    (tmp_path / "stato").mkdir()
    (tmp_path / "stato" / "job_history.json").write_text(
        '{"nota": "%s"}' % SEGRETO, encoding="utf-8")
    lez = tmp_path / "lezioni" / "Demo_lesson"
    (lez / "assets" / "audio").mkdir(parents=True)
    (lez / "index.html").write_text("<h1>lezione</h1>", encoding="utf-8")
    (lez / "main.css").write_text("body{color:#fff}", encoding="utf-8")
    (lez / "main.js").write_text("// player", encoding="utf-8")
    (lez / "lesson-data.js").write_text("window.LESSON_DATA={};", encoding="utf-8")
    (lez / "report.html").write_text("<h1>valutazioni " + SEGRETO + "</h1>", encoding="utf-8")
    (lez / "Demo_singola.html").write_text("<h1>" + SEGRETO + "</h1>", encoding="utf-8")
    (lez / "assets" / "audio" / "narration-01.mp3").write_bytes(b"ID3" + b"\x00" * 32)
    return lez


def _serve(handler_cls, directory):
    handler = functools.partial(handler_cls, directory=str(directory))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def _get(port, path, host):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", path, headers={"Host": host})
        r = conn.getresponse()
        return r.status, r.read()
    finally:
        conn.close()


def test_in_lan_si_vedono_solo_indice_e_file_del_player(tmp_path, monkeypatch):
    import start_lesson as sl
    lez = _progetto(tmp_path)

    class Hub(sl._HubBaseHandler):
        hub_html = "<!DOCTYPE html><html><body>hub</body></html>"
        allowed = frozenset({lez.name})

    httpd = _serve(Hub, tmp_path)
    port = httpd.server_address[1]
    monkeypatch.setattr(sl, "BASE", tmp_path)
    monkeypatch.setattr(sl, "_LISTEN_PORT", port)
    monkeypatch.setenv("LEZIONI_LAN", "1")
    lan_host = "192.168.1.50:%d" % port
    try:
        status, body = _get(port, "/", lan_host)
        assert status == 200 and b"hub" in body
        status, body = _get(port, "/Demo_lesson/index.html", lan_host)
        assert status == 200 and b"lezione" in body
        status, body = _get(port, "/lezioni/Demo_lesson/index.html", lan_host)
        assert status == 200 and b"lezione" in body
        status, body = _get(
            port, "/lezioni/Demo_lesson/assets/audio/narration-01.mp3", lan_host)
        assert status == 200 and body.startswith(b"ID3")

        for path in (
            "/config.json",
            "/src/panel.py",
            "/logs/app.log",
            "/stato/job_history.json",
            "/lezioni/Demo_lesson/report.html",
            "/lezioni/Demo_lesson/Demo_singola.html",
            "/Demo_lesson/report.html",
            "/../config.json",
            "/%2e%2e/config.json",
        ):
            status, body = _get(port, path, lan_host)
            assert status == 404, (path, status)
            assert SEGRETO.encode() not in body, path

        # un nome di dominio resta rifiutato anche in LAN (anti DNS-rebinding)
        status, body = _get(port, "/", "evil.example.com")
        assert status == 403 and SEGRETO.encode() not in body
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_in_lan_una_lezione_non_espone_report_ne_file_singolo(tmp_path, monkeypatch):
    import start_lesson as sl
    lez = _progetto(tmp_path)
    httpd = _serve(sl._PlayerHandler, lez)
    port = httpd.server_address[1]
    monkeypatch.setattr(sl, "_LISTEN_PORT", port)
    monkeypatch.setenv("LEZIONI_LAN", "1")
    lan_host = "192.168.1.50:%d" % port
    try:
        status, body = _get(port, "/index.html", lan_host)
        assert status == 200 and b"lezione" in body
        for path in ("/report.html", "/Demo_singola.html", "/assets/"):
            status, body = _get(port, path, lan_host)
            assert status == 404, (path, status)
            assert SEGRETO.encode() not in body, path
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_la_lezione_condivisa_e_evidenziata_nell_hub(tmp_path, monkeypatch):
    """L'hub mostra «In classe» solo sulla lezione scelta dal docente."""
    import start_lesson as sl
    lez = _progetto(tmp_path)
    altra = tmp_path / "lezioni" / "Altra_lesson"
    altra.mkdir()
    (altra / "index.html").write_text("<h1>altra</h1>", encoding="utf-8")
    (altra / "lesson-data.js").write_text("window.LESSON_DATA={};", encoding="utf-8")
    from tools.shared_lesson import set_shared
    set_shared(tmp_path, lez.name)
    monkeypatch.setattr(sl, "BASE", tmp_path)
    page = sl._hub_page()
    assert "Demo_lesson" in page and "Altra_lesson" in page
    assert page.count("In classe") == 1
