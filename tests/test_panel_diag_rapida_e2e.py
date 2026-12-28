# -*- coding: utf-8 -*-
import http.server
from pathlib import Path
import sys
import threading
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))
import e2e_harness as eh


def test_panel_diag_rapida_button(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui, new_lesson as nl
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    monkeypatch.setattr(nl, "_LLM_HISTORY_FILE", tmp_path / "llm_probe_history.json")
    done = {}
    script = r"""
window.addEventListener('load', async () => {
  try {
    document.getElementById('btnDiagRapida').click();
    await new Promise(r=>setTimeout(r, 1500));
    const box = document.getElementById('diagnostica');
    const txt = box ? box.textContent : '';
    fetch('/__done', {method:'POST', body: JSON.stringify({hasNet: txt.includes('[RETE]'), hasLlm: txt.includes('[LLM]'), hasCheck: txt.includes('[CHECK_ENV]')})});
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
        eh.run_chrome(url, timeout_ms=30000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("hasNet") is True
    assert done.get("hasLlm") is True
    assert done.get("hasCheck") is True
