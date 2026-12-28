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


def test_panel_diag_last_from_cache(monkeypatch, tmp_path):
    eh.browser_or_skip()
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
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    def extra_get(self):
        p = urllib.parse.urlparse(self.path).path
        if p == "/api/diagnostica_rapida":
            calls["n"] += 1
            body = json.dumps({"ok": True, "cached": True, "duration_ms": 0,
                               "net": {"ip": "127.0.0.1", "port": 8080},
                               "llm": {"active": "comboact", "configured": "comboact", "probe_timeout": 12, "probe_budget_s": 45},
                               "check_env": {"exit_code": 0}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return True
        return False

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp, extra_get=extra_get)
    eh.install_done_handler(H, done)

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
    assert done.get("hasNet") is True
    assert done.get("hasLlm") is True
    assert done.get("hasBudget") is True
    assert done.get("hasCached") is True
    assert calls["n"] == 1
