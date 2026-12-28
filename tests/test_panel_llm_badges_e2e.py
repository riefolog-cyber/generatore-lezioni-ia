# -*- coding: utf-8 -*-
import http.server
import json
from pathlib import Path
import sys
import threading
import urllib.parse
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))
import e2e_harness as eh


def test_panel_llm_badges(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel.PanelHandler._LLM_PROBE_JOB = {"running": False, "result": {"active": "comboact", "configured": "comboact", "ttl": 300, "results": [
        {"model": "comboact", "ok": False, "ms": 10, "reply": "", "error": "timeout", "category": "timeout"},
        {"model": "m2", "ok": False, "ms": 5, "reply": "", "error": "forbidden", "category": "auth"},
        {"model": "m3", "ok": False, "ms": 5, "reply": "", "error": "missing", "category": "model_missing"},
        {"model": "m4", "ok": False, "ms": 5, "reply": "", "error": "conn refused", "category": "router_down"},
    ]}, "error": None, "started_at": 1, "finished_at": 2}
    done = {}
    script = r"""
window.addEventListener('load', async () => {
  try {
    document.getElementById('btnLlmProbe').click();
    await new Promise(r=>setTimeout(r, 1500));
    const out = document.getElementById('llmProbeOut');
    const html = out ? out.innerHTML : '';
    fetch('/__done', {method:'POST', body: JSON.stringify({htmlHasBadge: html.includes('badge'), timeout: html.includes('timeout'), auth: html.includes('auth'), model_missing: html.includes('modello assente') || html.includes('model_missing'), router_down: html.includes('router down') || html.includes('router_down')})});
  } catch(e) { fetch('/__done', {method:'POST', body: JSON.stringify({error:String(e)})}); }
});
"""
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    def extra_post(self):
        if urllib.parse.urlparse(self.path).path == "/api/llm_probe":
            body = json.dumps({"ok": True, "started": False, **self._LLM_PROBE_JOB}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return True
        return False

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done, extra_post=extra_post)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{srv.server_port}/harness.html"
    try:
        eh.run_chrome(url, timeout_ms=20000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("htmlHasBadge") is True
    assert done.get("timeout") is True
    assert done.get("auth") is True
    assert done.get("model_missing") is True
    assert done.get("router_down") is True
