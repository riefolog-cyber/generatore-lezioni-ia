# -*- coding: utf-8 -*-
import json, threading, urllib.request, http.server
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def _start_server(monkeypatch, tmp_path):
    import sys, importlib
    (tmp_path / "lezioni").mkdir(exist_ok=True)
    monkeypatch.chdir(tmp_path)
    for m in list(sys.modules):
        if m == "panel" or m.startswith("tools."):
            sys.modules.pop(m, None)
    sys.path.insert(0, str(BASE / "tools"))
    sys.path.insert(0, str(BASE / "src"))
    import panel
    importlib.reload(panel)
    monkeypatch.setattr(panel, "BASE", tmp_path)
    class H(panel.PanelHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    monkeypatch.setattr(panel, "RUNTIME_PORT", port)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{port}"


def _get(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.status, r.read()


def test_cleanup_preview_solo_elenco(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_prova.txt").write_text("x", encoding="utf-8")
        (tmp_path / "out.json").write_text("{}", encoding="utf-8")
        status, body = _get(base + "/api/cleanup_preview")
        assert status == 200
        data = json.loads(body.decode("utf-8"))
        assert data["ok"] is True
        assert data["note"].startswith("Solo anteprima")
        assert "output" in data
        assert "root_lessons" in data["output"]
        assert "lezioni_lessons" in data["output"]
        paths = [it["path"] for it in data["items"]]
        assert "_tmp_prova.txt" in paths
        assert "out.json" in paths
        # nessuna cancellazione
        assert (tmp_path / "_tmp_prova.txt").exists()
        assert (tmp_path / "out.json").exists()
    finally:
        srv.shutdown()
