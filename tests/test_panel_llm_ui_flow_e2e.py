# -*- coding: utf-8 -*-
"""Flow browser reale pannello LLM con mock 9router locale (Chrome/Edge headless)."""
import http.server
import json
from pathlib import Path
import sys
import threading
import time
import e2e_harness as eh

BASE = Path(__file__).resolve().parent.parent


class MockRouter(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/v1/models":
            body = json.dumps({"data":[{"id":"comboact"},{"id":"alt-model"}]}).encode()
            self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
        else:
            self.send_response(404); self.end_headers()
    def do_POST(self):
        ln = int(self.headers.get("Content-Length") or 0)
        _ = self.rfile.read(ln)
        body = json.dumps({"choices":[{"message":{"content":"OK"}}]}).encode()
        self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass


def test_panel_llm_flow(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui, new_lesson as nl, common

    router = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MockRouter)
    threading.Thread(target=router.serve_forever, daemon=True).start()
    router_url = f"http://127.0.0.1:{router.server_port}/v1"

    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": "", "llm_url": router_url, "llm_model":"comboact", "llm_history_max_kb":256, "llm_audit_max_kb":256})
    monkeypatch.setattr(nl, "BASE", tmp_path)
    monkeypatch.setattr(nl, "CONFIG", {**nl.CONFIG, "llm_url": router_url, "llm_model":"comboact"})
    monkeypatch.setattr(nl, "LLM_URL", router_url)
    monkeypatch.setattr(nl, "LLM_MODEL", "comboact")
    monkeypatch.setattr(nl, "_LLM_HISTORY_FILE", tmp_path / "llm_probe_history.json")
    monkeypatch.setattr(common, "save_config", lambda cfg: None, raising=False)
    monkeypatch.setattr(common, "load_config", lambda: {**panel.CONFIG})
    sys.modules['common'] = common
    with nl._LLM_VERIFIED_LOCK:
        nl._LLM_VERIFIED.update({"at": 0.0, "models": [], "active": None, "error": None})
    nl._LLM_METRICS["history"] = []
    panel.PanelHandler._LLM_PROBE_LAST = 0.0
    panel.PanelHandler._LLM_PROBE_JOB = {"running": False, "result": None, "error": None, "started_at": None, "finished_at": None}

    done = {}
    script = r"""
async function post(path, body){ const r=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})}); return r.json(); }
async function get(path){ const r=await fetch('/api/'+path); return {status:r.status, text: await r.text()}; }
window.addEventListener('load', async () => {
  try {
    // salva config
    document.getElementById('llmModel').innerHTML = '<option value="comboact">comboact</option>';
    document.getElementById('llmTtl').value = '120';
    document.getElementById('llmProbeTimeout').value = '5';
    document.getElementById('llmHistoryMaxKb').value = '64';
    document.getElementById('llmAuditMaxKb').value = '64';
    document.getElementById('btnLlmSave').click();
    await new Promise(r=>setTimeout(r, 800));
    // avvia probe
    document.getElementById('btnLlmProbe').click();
    await new Promise(r=>setTimeout(r, 1200));
    const report = await get('diagnostic_report?mode=tech');
    const status = await get('llm_status');
    let statusJson=null; try{ statusJson=JSON.parse(status.text);}catch(_e){ statusJson={parseError:String(_e),text:status.text.slice(0,200)}; }
    fetch('/__done',{method:'POST',body:JSON.stringify({ok:true, reportStatus:report.status, reportHasConfig: report.text.includes('llm_api_key_configurata'), status: statusJson, saveClicked:true, probeClicked:true})});
  } catch(e) {
    fetch('/__done',{method:'POST',body:JSON.stringify({ok:false,error:String(e)})});
  }
});
"""
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)
    req_log = []

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp, req_log=req_log)
    eh.install_done_handler(H, done, req_log=req_log)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/harness.html"
    try:
        eh.run_chrome(url, timeout_ms=30000, wait_s=30.0)
    finally:
        srv.shutdown()
        router.shutdown()

    assert done.get("ok") is True, (done, req_log[-30:])
    assert done["reportStatus"] == 200
    assert done["reportHasConfig"] is True
    assert done.get("saveClicked") is True
    assert done.get("probeClicked") is True
    # polling deterministico lato test (stato job server-side)
    probe = None
    for _ in range(60):
        with panel.PanelHandler._LLM_PROBE_LOCK:
            probe = dict(panel.PanelHandler._LLM_PROBE_JOB)
        if probe.get("started_at") and not probe.get("running"):
            break
        time.sleep(0.25)
    assert probe is not None
    assert probe.get("running") is False
    assert (probe.get("result") or {}).get("active") == "comboact"
