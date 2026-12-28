# -*- coding: utf-8 -*-
import base64, hashlib, http.server, json, os, subprocess, sys, threading, urllib.parse
from pathlib import Path
import pytest
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))
from tools.selftest import _find_chrome, chrome_args  # noqa: E402
CHROME = _find_chrome()
CI_BROWSER = os.environ.get("CI_BROWSER_REQUIRED") == "1"


def _browser():
    if not CHROME and CI_BROWSER:
        pytest.fail("CI_BROWSER_REQUIRED=1 ma nessun Chrome/Edge trovato")
    if not CHROME:
        pytest.skip("Chrome/Edge non trovato")
    return CHROME


def test_panel_llm_badges(monkeypatch, tmp_path):
    _browser()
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
    harness_html = panel_ui.build_html().replace("</body>", "<script>" + script + "</script></body>")
    hash_script = "sha256-" + base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
    harness_csp = panel_ui.PANEL_CSP.replace("script-src 'self' ", "script-src 'self' '" + hash_script + "' ", 1)

    class H(panel.PanelHandler):
        def do_GET(self):
            if urllib.parse.urlparse(self.path).path == "/harness.html":
                body = harness_html.encode("utf-8")
                self._csp_override = harness_csp
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            return super().do_GET()

        def do_POST(self):
            p = urllib.parse.urlparse(self.path).path
            if p == "/__done":
                ln = int(self.headers.get("Content-Length") or 0)
                done.update(json.loads(self.rfile.read(ln).decode("utf-8")))
                body = b"{}"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if p == "/api/llm_probe":
                body = json.dumps({"ok": True, "started": False, **self._LLM_PROBE_JOB}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            return super().do_POST()

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{srv.server_port}/harness.html"
    try:
        proc = subprocess.Popen(chrome_args(20000, ["--window-size=1280,900", "--disable-gpu", url]), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for _ in range(30):
            if done:
                break
            __import__("time").sleep(0.3)
        try:
            proc.terminate()
        except Exception:
            pass
        try:
            proc.wait(timeout=3)
        except Exception:
            pass
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("htmlHasBadge") is True
    assert done.get("timeout") is True
    assert done.get("auth") is True
    assert done.get("model_missing") is True
    assert done.get("router_down") is True
