# -*- coding: utf-8 -*-
import functools, json, threading, urllib.request
from http.server import ThreadingHTTPServer


def _start_server(monkeypatch, tmp_path, lan=False):
    import panel
    import src.new_lesson as nl
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    if lan:
        monkeypatch.setenv("LEZIONI_LAN", "1")
    else:
        monkeypatch.delenv("LEZIONI_LAN", raising=False)
    panel._RATE.clear()
    panel._STATE_CACHE.update(at=0.0, data=None)
    nl._LLM_METRICS["history"] = []
    handler = functools.partial(panel.PanelHandler, directory=str(tmp_path))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


def _get_json(url):
    req = urllib.request.Request(url, headers={"Host": "127.0.0.1"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def _post_json(url, body=None):
    data = json.dumps(body or {}).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Host": "127.0.0.1", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_api_lan_non_attiva_non_espone_qr_pronto(monkeypatch, tmp_path):
    """Se il server e' solo locale, non deve dare un URL LAN come pronto."""
    import panel
    monkeypatch.setattr(panel, "lan_ip", lambda: "192.168.68.57")
    srv, base = _start_server(monkeypatch, tmp_path, lan=False)
    try:
        status, j = _get_json(base + "/api/lan")
        assert status == 200
        assert j["lan_bind"] is False
        assert j["ready"] is False
        assert j["url"] is None
        assert j["lan_ip"] == "192.168.68.57"
    finally:
        srv.shutdown()


def test_api_lan_attiva_senza_lezione_non_pronta(monkeypatch, tmp_path):
    """Con LAN attiva ma senza lezione scelta, il QR non deve puntare a una lezione."""
    import panel
    monkeypatch.setattr(panel, "lan_ip", lambda: "192.168.68.57")
    srv, base = _start_server(monkeypatch, tmp_path, lan=True)
    try:
        status, j = _get_json(base + "/api/lan")
        assert status == 200
        assert j["lan_bind"] is True
        assert j["ready"] is True
        assert j["shared"] == ""
        assert j["url"] is None
        assert j["lesson_url"] is None
        assert j["hub_url"] == "http://192.168.68.57:%d/" % j["port"]
    finally:
        srv.shutdown()


def test_api_lan_attiva_con_lezione_selezionata(monkeypatch, tmp_path):
    """Con LAN attiva e lezione scelta, URL/QR devono puntare alla lezione."""
    lesson = tmp_path / "Prova_lesson"
    lesson.mkdir()
    (lesson / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    (tmp_path / "stato").mkdir(exist_ok=True)
    (tmp_path / "stato" / "lezione_in_classe.json").write_text(
        json.dumps({'lesson': 'Prova_lesson'}, ensure_ascii=False), encoding="utf-8")
    import panel
    monkeypatch.setattr(panel, "lan_ip", lambda: "192.168.68.57")
    srv, base = _start_server(monkeypatch, tmp_path, lan=True)
    try:
        status, j = _get_json(base + "/api/lan")
        assert status == 200
        assert j["lan_bind"] is True
        assert j["ready"] is True
        assert j["shared"] == "Prova_lesson"
        assert j["lesson_url"] == "http://192.168.68.57:%d/Prova_lesson/index.html" % j["port"]
        assert j["url"] == j["lesson_url"]
    finally:
        srv.shutdown()


def test_api_lan_con_lezione_in_lezioni(monkeypatch, tmp_path):
    """Le lezioni migrate in lezioni/ devono funzionare come condivise."""
    lesson = tmp_path / "lezioni" / "Prova_lesson"
    lesson.mkdir(parents=True)
    (lesson / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    import panel
    from tools.shared_lesson import set_shared, get_shared
    set_shared(tmp_path, "Prova_lesson")
    assert get_shared(tmp_path) == "Prova_lesson"
    monkeypatch.setattr(panel, "lan_ip", lambda: "192.168.68.57")
    srv, base = _start_server(monkeypatch, tmp_path, lan=True)
    try:
        status, j = _get_json(base + "/api/lan")
        assert status == 200
        assert j["shared"] == "Prova_lesson"
        assert j["url"] == j["lesson_url"]
        assert j["lesson_url"].endswith("/lezioni/Prova_lesson/index.html")
    finally:
        srv.shutdown()


def test_progress_espone_esito_job(monkeypatch, tmp_path):
    """A job fermo /api/progress dice se l'ultima generazione e' riuscita."""
    srv, base = _start_server(monkeypatch, tmp_path, lan=False)
    import panel
    try:
        with panel._JOBS.lock:
            panel.JOB.update(running=False, ok=False, error="LLM non disponibile",
                             source="prova.docx", done_at="2026-01-01 10:00:00")
        status, j = _get_json(base + "/api/progress")
        assert status == 200
        assert j["job_running"] is False
        assert j["job"]["ok"] is False
        assert j["job"]["error"] == "LLM non disponibile"
        assert j["job"]["done_at"]
    finally:
        srv.shutdown()


def test_restart_lan_gia_attivo_non_riavvia(monkeypatch, tmp_path):
    """Se LAN e' gia' attiva l'endpoint non deve riavviare il processo."""
    srv, base = _start_server(monkeypatch, tmp_path, lan=True)
    try:
        status, j = _post_json(base + "/api/restart_lan", {})
        assert status == 200
        assert j["ok"] is True
        assert j.get("already") is True
    finally:
        srv.shutdown()


def test_scegli_lezione_api_share_ok(monkeypatch, tmp_path):
    """Il flusso 'Scegli la lezione da mostrare' usa /api/lesson_action share."""
    lesson = tmp_path / "Prova_lesson"
    lesson.mkdir()
    (lesson / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    srv, base = _start_server(monkeypatch, tmp_path, lan=False)
    try:
        status, j = _post_json(base + "/api/lesson_action", {"action": "share", "lesson": "Prova_lesson"})
        assert status == 200
        assert j["ok"] is True
        assert j["name"] == "Prova_lesson"
        saved = json.loads((tmp_path / "stato" / "lezione_in_classe.json").read_text(encoding="utf-8"))
        assert saved['lesson'] == 'Prova_lesson'
    finally:
        srv.shutdown()


def test_scegli_file_singolo_come_lezione_condivisa(monkeypatch, tmp_path):
    """Un file HTML singolo si può scegliere e aprire dalla rete di classe."""
    import panel
    lez = tmp_path / "lezioni"
    lez.mkdir()
    single = lez / "Prova_singola.html"
    single.write_text("<!DOCTYPE html><html><body>lezione singola</body></html>",
                      encoding="utf-8")
    srv, base = _start_server(monkeypatch, tmp_path, lan=True)
    monkeypatch.setattr(panel, "lan_ip", lambda: "192.168.68.57")
    try:
        status, j = _post_json(base + "/api/lesson_action",
                               {"action": "share", "lesson": "Prova_singola.html"})
        assert status == 200
        assert j["ok"] is True
        assert j["name"] == "Prova_singola.html"
        status, lan = _get_json(base + "/api/lan")
        assert status == 200
        assert lan["shared"] == "Prova_singola.html"
        assert lan["lesson_url"].endswith("/lezioni/Prova_singola.html")
        assert lan["url"] == lan["lesson_url"]
        req = urllib.request.Request(base + "/lezioni/Prova_singola.html",
                                     headers={"Host": "127.0.0.1"})
        with urllib.request.urlopen(req, timeout=5) as r:
            assert r.status == 200
            assert b"lezione singola" in r.read()
    finally:
        srv.shutdown()


def test_shared_lesson_accetta_solo_file_singoli_validi(tmp_path):
    from tools import shared_lesson
    (tmp_path / "lezioni").mkdir()
    single = tmp_path / "lezioni" / "Prova_singola.html"
    single.write_text("ok", encoding="utf-8")
    assert shared_lesson._nome_valido(tmp_path, "Prova_singola.html")
    assert shared_lesson.set_shared(tmp_path, "Prova_singola.html") == "Prova_singola.html"
    assert shared_lesson.get_shared(tmp_path) == "Prova_singola.html"
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    assert not shared_lesson._nome_valido(tmp_path, "config.json")
    assert not shared_lesson._nome_valido(tmp_path, "../Prova_singola.html")


def test_selettore_lezione_include_file_singoli():
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    assert "function _shareLessons()" in js
    assert "window._stateSingles" in js
    assert "const all = _shareLessons();" in js
    assert "l.single ? 'HTML singolo'" in js
    assert 'data-act="share"' in js
