# -*- coding: utf-8 -*-
import http.server
from pathlib import Path
import sys
import threading
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))
import e2e_harness as eh


def test_panel_llm_clear_history_click(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui, new_lesson as nl
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    monkeypatch.setattr(nl, "_LLM_HISTORY_FILE", tmp_path / "llm_probe_history.json")
    nl._LLM_METRICS["history"] = [{"kind": "probe", "ok": True, "active": "comboact", "at": 1}]
    panel.PanelHandler._LLM_CLEAR_LAST = 0.0
    done = {}
    script = r"""
window.addEventListener('load', async () => {
  try {
    await new Promise(r=>setTimeout(r, 800));
    document.getElementById('btnLlmClearHistory').click();
    await new Promise(r=>setTimeout(r, 1000));
    const r = await fetch('/api/llm_status');
    const s = await r.json();
    const hist = (s.metrics && s.metrics.history) ? s.metrics.history : [];
    fetch('/__done', {method:'POST', body: JSON.stringify({historyLen: hist.length})});
  } catch(e) { fetch('/__done', {method:'POST', body: JSON.stringify({error:String(e)})}); }
});
"""
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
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
    assert done.get("historyLen") == 0
