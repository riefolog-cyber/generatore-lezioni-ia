# -*- coding: utf-8 -*-
"""Smoke browser UI pannello LLM (Chrome/Edge headless, dump-dom)."""
import http.server, os, subprocess, sys, threading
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


def test_panel_llm_controls_present(monkeypatch, tmp_path):
    _browser()
    import panel, new_lesson as nl
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    monkeypatch.setattr(nl, "_LLM_HISTORY_FILE", tmp_path / "llm_probe_history.json")
    with nl._LLM_VERIFIED_LOCK:
        nl._LLM_VERIFIED.update({"at": 1.0, "models": ["comboact"], "active": "comboact", "error": None})

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), panel.PanelHandler)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    url = f"http://127.0.0.1:{srv.server_port}/"
    try:
        out = subprocess.run(chrome_args(15000, ["--window-size=1280,900", "--dump-dom", url]),
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        dom = out.stdout or ""
    finally:
        srv.shutdown()
    for needle in ["llmModel", "llmTtl", "llmProbeTimeout", "btnLlmSave", "btnLlmProbe", "btnDiagReport", "llmStatus", "llmHistory", "btnLlmClearHistory"]:
        assert needle in dom, needle
    assert "Prova modello ora" in dom
    assert "Svuota storico" in dom
