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


def test_panel_diag_last_from_cache(monkeypatch, tmp_path):
    _browser()
    import panel, panel_ui, new_lesson as nl
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    monkeypatch.setattr(nl, "_LLM_HISTORY_FILE", tmp_path / "llm_probe_history.json")
    done = {}
    calls = {"n": 0}
    script = r"""
window.addEventListener('load', async () => {
  try {
    await new Promise(r=>setTimeout(r, 500));
    document.getElementById('btnDiagLast').click();
    await new Promise(r=>setTimeout(r, 1000));
    const box = document.getElementById('diagnostica');
    const txt = box ? box.textContent : '';
    fetch('/__done', {method:'POST', body: JSON.stringify({
      hasNet: txt.includes('[RETE]'),
      hasLlm: txt.includes('[LLM]'),
      hasBudget: txt.includes('budget='),
      hasCached: txt.includes('(cache)')
    })});
  } catch(e) { fetch('/__done', {method:'POST', body: JSON.stringify({error:String(e)})}); }
});
"""
    harness_html = panel_ui.build_html().replace("</body>", "<script>" + script + "</script></body>")
    hash_script = "sha256-" + base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
    harness_csp = panel_ui.PANEL_CSP.replace("script-src 'self' ", "script-src 'self' '" + hash_script + "' ", 1)

    class H(panel.PanelHandler):
        def do_GET(self):
            p = urllib.parse.urlparse(self.path).path
            if p == "/harness.html":
                body = harness_html.encode("utf-8")
                self._csp_override = harness_csp
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if p == "/api/diagnostica_rapida":
                calls["n"] += 1
                body = json.dumps({"ok": True, "cached": True, "duration_ms": 0,
                                   "net": {"ip": "127.0.0.1", "port": 8080},
                                   "llm": {"active": "comboact", "configured": "comboact", "probe_timeout": 12, "probe_budget_s": 45},
                                   "check_env": {"exit_code": 0}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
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
    assert done.get("hasNet") is True
    assert done.get("hasLlm") is True
    assert done.get("hasBudget") is True
    assert done.get("hasCached") is True
    assert calls["n"] == 1
