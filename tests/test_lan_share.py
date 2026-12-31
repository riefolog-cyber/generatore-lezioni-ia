# -*- coding: utf-8 -*-
import json, os, threading, urllib.request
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
    srv = ThreadingHTTPServer(("127.0.0.1", 0), panel.PanelHandler)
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
