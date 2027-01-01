# -*- coding: utf-8 -*-
import json, threading, time, urllib.request, urllib.error
from http.server import ThreadingHTTPServer


def _start_server(monkeypatch, tmp_path):
    import panel
    import new_lesson as nl
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    monkeypatch.setattr(nl, "_LLM_HISTORY_FILE", tmp_path / "llm_probe_history.json")
    nl._LLM_METRICS["history"] = []
    with nl._LLM_VERIFIED_LOCK:
        nl._LLM_VERIFIED.update({"at": 1000.0, "models": ["comboact"], "active": "comboact", "error": None})
    panel._RATE.clear()
    panel._STATE_CACHE.update(at=0.0, data=None)
    panel.PanelHandler._LLM_PROBE_LAST = 0.0
    panel.PanelHandler._LLM_CLEAR_LAST = 0.0
    panel.PanelHandler._DIAG_RAPIDA_CACHE = {}
    srv = ThreadingHTTPServer(("127.0.0.1", 0), panel.PanelHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


def _get(url):
    req = urllib.request.Request(url, headers={"Host": "127.0.0.1"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, r.headers.get("Content-Type", ""), r.read()


def _post(url, body, pin=""):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Host": "127.0.0.1", "Content-Type": "application/json", "X-Teacher-Pin": pin})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_llm_status_models_and_probe(monkeypatch, tmp_path):
    import new_lesson as nl
    import panel
    srv, base = _start_server(monkeypatch, tmp_path)
    panel.PanelHandler._LLM_PROBE_LAST = 0.0
    panel.PanelHandler._LLM_PROBE_JOB = {"running": False, "result": None, "error": None, "started_at": None, "finished_at": None}
    try:
        status, ct, body = _get(base + "/api/llm_status")
        assert status == 200
        j = json.loads(body)
        assert j["active"] == "comboact"
        assert "metrics" in j

        monkeypatch.setattr(nl, "available_llm_models", lambda: ["comboact", "alt"])
        status, ct, body = _get(base + "/api/llm_models")
        j = json.loads(body)
        assert j["ok"] is True
        assert "comboact" in j["models"]

        def fake_probe(force=True):
            return {"active": "comboact", "configured": "comboact", "ttl": 300,
                    "results": [{"model": "comboact", "ok": True, "ms": 5, "reply": "OK", "error": None}]}
        monkeypatch.setattr(nl, "probe_llm_candidates", fake_probe)
        code, j = _post(base + "/api/llm_probe", {})
        assert code == 200 and j["ok"] is True
        for _ in range(30):
            _, _, body = _get(base + "/api/llm_probe")
            st = json.loads(body)
            if not st.get("running"):
                break
            time.sleep(0.1)
        assert st["result"]["active"] == "comboact"
    finally:
        srv.shutdown()


def test_llm_config_post_and_pin(monkeypatch, tmp_path):
    import panel
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        from tools import panel_settings
        monkeypatch.setattr(panel_settings, "update_public", lambda values, path=None: {**panel.CONFIG, **values})
        code, j = _post(base + "/api/llm_config", {"llm_model": "comboact", "llm_verify_ttl": 120})
        assert code == 200 and j["ok"] is True
        assert j["llm_verify_ttl"] == 120

        code, j = _post(base + "/api/llm_config", {"llm_model": "comboact", "llm_verify_ttl": 5})
        assert code == 200 and j["ok"] is False
        assert "TTL" in j["error"]

        # PIN enforced
        panel.CONFIG["pin_docente"] = "1234"
        code, j = _post(base + "/api/llm_config", {"llm_model": "x", "llm_verify_ttl": 120}, pin="")
        assert code == 403
        code, j = _post(base + "/api/llm_config", {"llm_model": "x", "llm_verify_ttl": 120}, pin="1234")
        assert code == 200 and j["ok"] is True
    finally:
        panel.CONFIG["pin_docente"] = ""
        srv.shutdown()


def test_llm_config_verifica_diretta_e_modello_usato(monkeypatch, tmp_path):
    import panel
    import new_lesson as nl
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        from tools import panel_settings
        monkeypatch.setattr(panel_settings, "update_public", lambda values, path=None: {**panel.CONFIG, **values})
        monkeypatch.delenv("MINDSMITH_LLM_NO_PROBE", raising=False)

        def boom(*a, **k):
            raise AssertionError("available_llm_models non deve essere chiamato in salvataggio")

        monkeypatch.setattr(nl, "available_llm_models", boom)
        visti = []

        def fake_detail(model, timeout=None):
            visti.append((model, timeout))
            return True, {"model": model, "used": "qwen/qwen3.8-27b", "ok": True,
                          "ms": 1, "reply": "OK", "error": None, "category": None}

        monkeypatch.setattr(nl, "probe_llm_model_detail", fake_detail)
        monkeypatch.setattr(nl, "_LLM_VERIFIED", {"at": 0.0, "models": [], "active": None, "error": None})
        monkeypatch.setattr(nl, "_LLM_LAST_USED", {"requested": "comboact", "actual": "qwen/qwen3.8-27b", "at": 123.0})
        code, j = _post(base + "/api/llm_config", {"llm_model": "comboact", "llm_verify_ttl": 120, "llm_probe_timeout": 7})
        assert code == 200 and j["ok"] is True, j
        assert visti == [("comboact", None)]
        assert j.get("used_model") == "qwen/qwen3.8-27b"
        assert nl._LLM_VERIFIED["active"] == "comboact"
        code, st, body = _get(base + "/api/llm_status")
        sj = json.loads(body)
        assert sj["active"] == "comboact"
        assert sj["last_used"] == "qwen/qwen3.8-27b"
        assert sj["used_model"] == "qwen/qwen3.8-27b"
    finally:
        srv.shutdown()


def test_llm_config_probe_budget(monkeypatch, tmp_path):
    import panel
    import new_lesson as nl
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        from tools import panel_settings
        monkeypatch.setattr(panel_settings, "update_public", lambda values, path=None: {**panel.CONFIG, **values})
        code, j = _post(base + "/api/llm_config", {"llm_model": "comboact", "llm_verify_ttl": 300, "llm_probe_budget_s": 60})
        assert code == 200 and j["ok"] is True, j
        assert j["llm_probe_budget_s"] == 60
        assert nl.CONFIG["llm_probe_budget_s"] == 60
        code, st, body = _get(base + "/api/llm_status")
        assert code == 200
        assert json.loads(body)["probe_budget_s"] == 60
        code, j = _post(base + "/api/llm_config", {"llm_model": "comboact", "llm_verify_ttl": 300, "llm_probe_budget_s": 5})
        assert code == 200 and j["ok"] is False
        assert "Budget" in j["error"]
        code, j = _post(base + "/api/llm_config", {"llm_model": "comboact", "llm_verify_ttl": 300, "llm_probe_budget_s": 999})
        assert code == 200 and j["ok"] is False
    finally:
        nl.CONFIG.pop("llm_probe_budget_s", None)
        panel.CONFIG.pop("llm_probe_budget_s", None)
        srv.shutdown()


def test_llm_endpoints_security(monkeypatch, tmp_path):
    import panel
    import new_lesson as nl
    srv, base = _start_server(monkeypatch, tmp_path)
    panel.RUNTIME_PORT = srv.server_port
    panel.PanelHandler._LLM_PROBE_LAST = 0.0
    panel.PanelHandler._LLM_PROBE_JOB = {"running": False, "result": None, "error": None, "started_at": None, "finished_at": None}
    try:
        # host non consentito
        req = urllib.request.Request(base + "/api/llm_status", headers={"Host": "evil.example"})
        try:
            urllib.request.urlopen(req, timeout=5)
            assert False, "doveva fallire"
        except urllib.error.HTTPError as e:
            assert e.code == 403

        # POST senza origine consentita
        data = json.dumps({"llm_model":"comboact","llm_verify_ttl":120}).encode("utf-8")
        req = urllib.request.Request(base + "/api/llm_config", data=data, method="POST",
                                     headers={"Host":"127.0.0.1","Content-Type":"application/json","Origin":"http://evil.example"})
        try:
            urllib.request.urlopen(req, timeout=5)
            assert False, "doveva fallire"
        except urllib.error.HTTPError as e:
            assert e.code == 403

        # rate limit probe
        monkeypatch.setattr(nl, "probe_llm_candidates", lambda force=True: {"active":"comboact","configured":"comboact","ttl":300,"results":[]})
        code, j = _post(base + "/api/llm_probe", {})
        assert code == 200
        code2, j2 = _post(base + "/api/llm_probe", {})
        assert code2 in (200, 429)
        # second call should be rate-limited or report already running; accept 429 or started False
        assert code2 == 429 or j2.get("started") is False or j2.get("ok") is False
    finally:
        srv.shutdown()


def test_clear_history_and_rotation(monkeypatch, tmp_path):
    import panel
    import new_lesson as nl
    srv, base = _start_server(monkeypatch, tmp_path)
    panel.PanelHandler._LLM_CLEAR_LAST = 0.0
    try:
        # history clear endpoint
        nl._llm_history_add({"kind": "probe", "ok": True, "active": "comboact"})
        assert nl.llm_probe_status()["metrics"]["history"]
        code, j = _post(base + "/api/llm_history_clear", {})
        assert code == 200 and j["ok"] is True
        assert nl.llm_probe_status()["metrics"]["history"] == []
    finally:
        srv.shutdown()

    # direct audit rotation
    old = panel.CONFIG.get("llm_audit_max_kb")
    panel.CONFIG["llm_audit_max_kb"] = 32
    try:
        p = tmp_path / "logs" / "llm_audit.log"
        p.write_bytes(b"y" * (40 * 1024))
        h = object.__new__(panel.PanelHandler)
        h._audit_llm("test", "detail")
        assert p.exists()
        assert p.stat().st_size < 40 * 1024
    finally:
        if old is None:
            panel.CONFIG.pop("llm_audit_max_kb", None)
        else:
            panel.CONFIG["llm_audit_max_kb"] = old


def test_diagnostica_rapida_and_probe_poll(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        # repeated GET poll should be stable
        for _ in range(5):
            status, ct, body = _get(base + "/api/llm_probe")
            assert status == 200
            j = json.loads(body)
            assert "running" in j

        # diagnostica rapida
        status, ct, body = _get(base + "/api/diagnostica_rapida")
        assert status == 200
        j = json.loads(body)
        assert "llm" in j
        assert "net" in j
        assert "check_env" in j
    finally:
        srv.shutdown()


def test_diagnostica_rapida_skip_cache(monkeypatch, tmp_path):
    import subprocess
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        import tools.netdiag as netdiag
        monkeypatch.setattr(netdiag, "diagnose", lambda port: {"ip": "127.0.0.1", "port": port, "qr": True})
        calls = {"n": 0}
        def fake_run(*a, **k):
            calls["n"] += 1
            class R: returncode=0; stdout="token=SECRET123"; stderr=""
            return R()
        monkeypatch.setattr(subprocess, "run", fake_run)
        status, ct, body = _get(base + "/api/diagnostica_rapida")
        assert status == 200
        j = json.loads(body)
        assert j["net"]["ip"] == "127.0.0.1"
        assert "llm" in j
        assert j["check_env"]["exit_code"] == 0
        assert "SECRET123" not in json.dumps(j)
        assert j["cached"] is False
        assert "duration_ms" in j
        # cached
        status, ct, body = _get(base + "/api/diagnostica_rapida")
        j2 = json.loads(body)
        assert j2["cached"] is True
        assert isinstance(j2.get("cache_age_s"), int) and j2["cache_age_s"] >= 0
        assert calls["n"] == 1
        # il report include anche l'eta' della voce in cache
        status, ct, body = _get(base + "/api/diagnostic_report?mode=tech")
        jrep = json.loads(body)
        entry = jrep["diagnostica_rapida"]["full"]
        assert isinstance(entry.get("cache_age_s"), int) and entry["cache_age_s"] >= 0
        # skip_check_env
        status, ct, body = _get(base + "/api/diagnostica_rapida?skip_check_env=1")
        j3 = json.loads(body)
        assert j3["check_env"]["skipped"] is True
    finally:
        srv.shutdown()


def test_redact_sensitive_text_policy(monkeypatch):
    import panel, os
    home = os.path.expanduser("~")
    user = os.environ.get("USERNAME") or os.environ.get("USER") or "user"
    s = f"api_key=SUPERSECRET token=abc Authorization: Bearer xyz sk-ABCDEFGHIJKL12345 AIzaABCDEFGH1234567890 nvapi-ABCDE12345 {home}\\secret.txt user={user}"
    out = panel.redact_sensitive_text(s)
    assert "SUPERSECRET" not in out
    assert "ABCDEFGHIJKL12345" not in out
    assert "AIzaABCDEFGH1234567890" not in out
    assert "nvapi-ABCDE12345" not in out
    assert home not in out
    if len(user) > 2:
        assert user not in out


def test_diagnostic_report_redacts(monkeypatch, tmp_path):
    import subprocess
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "logs").mkdir(exist_ok=True)
        (tmp_path / "logs" / "panel_errors.log").write_text("Authorization: Bearer sk-SECRET1234567890\nuser=C:\\Users\\giova\\secret\n", encoding="utf-8")
        (tmp_path / "logs" / "generazione.log").write_text("ok", encoding="utf-8")
        import tools.common as common
        monkeypatch.setattr(common, "load_config", lambda: {"llm_api_key": "REALKEY", "pin_docente": "9999", "llm_model": "comboact", "llm_url": "http://localhost:20128/v1"})
        import sys; sys.modules['common'] = common
        def fake_run(*a, **k):
            class R: returncode=0; stdout="token=abc123 SECRET"; stderr=""
            return R()
        monkeypatch.setattr(subprocess, "run", fake_run)
        status, ct, body = _get(base + "/api/diagnostic_report?mode=full")
        assert status == 200
        assert "application/json" in ct
        text = body.decode("utf-8")
        data = json.loads(text)
        assert data["config"]["llm_api_key_configurata"] is True
        assert data["config"]["pin_docente_configurato"] is True
        assert "REALKEY" not in text
        assert '"pin_docente_configurato": true' in text
        assert '"9999"' not in text
        assert "sk-SECRET" not in text
        assert "Bearer <redatto>" in text or "<redatto>" in text
    finally:
        srv.shutdown()


def test_schema_api_state_diagnostica_rapida_e_report(monkeypatch, tmp_path):
    """Contratto JSON delle principali API lette dal pannello."""
    import subprocess
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        def fake_run(*a, **k):
            class R: returncode = 0; stdout = "OK"; stderr = ""
            return R()
        monkeypatch.setattr(subprocess, "run", fake_run)

        status, ct, body = _get(base + "/api/state")
        assert status == 200 and "application/json" in ct
        state = json.loads(body)
        for k in ("materials", "lessons", "archived", "singles", "deps",
                  "lan_ip", "port", "lan_bind", "lan_warning", "max_upload_mb",
                  "pipeline_stantia", "auto_update", "config", "output_root", "output_lezioni"):
            assert k in state, k
        assert isinstance(state["output_root"], int)
        assert isinstance(state["output_lezioni"], int)
        assert isinstance(state["lessons"], list)
        assert isinstance(state["materials"], list)
        assert isinstance(state["singles"], list)
        assert isinstance(state["deps"], dict)
        assert isinstance(state["config"], dict)
        assert isinstance(state["port"], int)
        assert isinstance(state["pipeline_stantia"], bool)

        status, ct, body = _get(base + "/api/diagnostica_rapida")
        assert status == 200 and "application/json" in ct
        d = json.loads(body)
        for k in ("ok", "cached", "skip_check_env", "duration_ms", "net", "llm", "check_env", "output"):
            assert k in d, k
        assert isinstance(d["net"], dict) and isinstance(d["llm"], dict)
        assert isinstance(d["check_env"], dict)
        assert isinstance(d["cached"], bool) and isinstance(d["duration_ms"], int)
        assert d["cached"] is False and "cache_age_s" not in d
        assert isinstance(d["output"], dict)
        for k in ("root_lessons", "root_singles", "lezioni_lessons", "lezioni_singles"):
            assert isinstance(d["output"][k], int)

        status, ct, body = _get(base + "/api/diagnostica_rapida")
        d2 = json.loads(body)
        assert d2["cached"] is True and isinstance(d2["cache_age_s"], int)

        status, ct, body = _get(base + "/api/diagnostic_report?mode=tech")
        rep = json.loads(body)
        for k in ("generated_at", "platform", "python", "base", "config",
                  "llm_probe", "check_env", "diagnostica_rapida", "logs_tail", "output"):
            assert k in rep, k
        assert isinstance(rep["output"], dict)
        assert isinstance(rep.get("output_root"), int)
        assert isinstance(rep.get("output_lezioni"), int)
        assert rep["logs_tail"] == {"omessi": "usa mode=full per includere log redatti"}
        entry = rep["diagnostica_rapida"]["full"]
        assert {"at", "duration_ms", "cached", "skip_check_env", "cache_age_s"} <= entry.keys()
    finally:
        srv.shutdown()


def test_diagnostic_report_redazione_logs_in_sottocartella(monkeypatch, tmp_path):
    """I log spostati in logs/ vengono redatti prima di finire nel report."""
    import subprocess
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        logs = tmp_path / "logs"
        logs.mkdir(exist_ok=True)
        (logs / "panel_errors.log").write_text(
            "Authorization: Bearer sk-LOGSECRET1234567890\napi_key=PANELSECRET\n",
            encoding="utf-8")
        (logs / "generazione.log").write_text(
            "llm_api_key=GENSECRET token=Bearer ABCDEF1234567890\n",
            encoding="utf-8")

        def fake_run(*a, **k):
            class R: returncode = 0; stdout = "OK"; stderr = ""
            return R()
        monkeypatch.setattr(subprocess, "run", fake_run)

        status, ct, body = _get(base + "/api/diagnostic_report?mode=full")
        assert status == 200
        text = body.decode("utf-8")
        for segreto in ("sk-LOGSECRET1234567890", "PANELSECRET",
                        "GENSECRET", "ABCDEF1234567890"):
            assert segreto not in text, segreto
        assert "<redatto>" in text
        rep = json.loads(text)
        assert "Authorization=<redatto>" in rep["logs_tail"]["panel_errors.log"]
        assert "api_key=<redatto>" in rep["logs_tail"]["generazione.log"]
    finally:
        srv.shutdown()

def test_diagnostica_rapida_conta_output_root_e_lezioni(monkeypatch, tmp_path):
    import subprocess
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "A_lesson").mkdir()
        (tmp_path / "A_lesson" / "index.html").write_text("x", encoding="utf-8")
        (tmp_path / "A_singola.html").write_text("x", encoding="utf-8")
        (tmp_path / "lezioni" / "B_lesson").mkdir(parents=True)
        (tmp_path / "lezioni" / "B_lesson" / "index.html").write_text("x", encoding="utf-8")
        (tmp_path / "lezioni" / "B_singola.html").write_text("x", encoding="utf-8")

        def fake_run(*a, **k):
            class R: returncode = 0; stdout = "OK"; stderr = ""
            return R()
        monkeypatch.setattr(subprocess, "run", fake_run)
        status, ct, body = _get(base + "/api/diagnostica_rapida?skip_check_env=1")
        assert status == 200
        d = json.loads(body)
        assert d["output"]["root_lessons"] == 1
        assert d["output"]["root_singles"] == 1
        assert d["output"]["lezioni_lessons"] == 1
        assert d["output"]["lezioni_singles"] == 1
    finally:
        srv.shutdown()

def test_state_output_root_e_lezioni_counts(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "A_lesson").mkdir()
        (tmp_path / "A_lesson" / "index.html").write_text("x", encoding="utf-8")
        (tmp_path / "A_singola.html").write_text("x", encoding="utf-8")
        (tmp_path / "lezioni" / "B_lesson").mkdir(parents=True)
        (tmp_path / "lezioni" / "B_lesson" / "index.html").write_text("x", encoding="utf-8")
        (tmp_path / "lezioni" / "B_singola.html").write_text("x", encoding="utf-8")
        status, ct, body = _get(base + "/api/state")
        assert status == 200
        st = json.loads(body)
        assert st["output_root"] == 2
        assert st["output_lezioni"] == 2
    finally:
        srv.shutdown()


def test_diagnostic_report_include_output(monkeypatch, tmp_path):
    import subprocess
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "Root_lesson").mkdir()
        (tmp_path / "Root_lesson" / "index.html").write_text("x", encoding="utf-8")
        (tmp_path / "lezioni" / "L_lesson").mkdir(parents=True)
        (tmp_path / "lezioni" / "L_lesson" / "index.html").write_text("x", encoding="utf-8")

        def fake_run(*a, **k):
            class R: returncode = 0; stdout = "OK"; stderr = ""
            return R()
        monkeypatch.setattr(subprocess, "run", fake_run)
        status, ct, body = _get(base + "/api/diagnostic_report?mode=tech")
        assert status == 200
        rep = json.loads(body)
        assert rep["output"]["root_lessons"] == 1
        assert rep["output"]["lezioni_lessons"] == 1
        assert rep["output_root"] == 1
        assert rep["output_lezioni"] == 1
    finally:
        srv.shutdown()

