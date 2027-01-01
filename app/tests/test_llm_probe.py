# -*- coding: utf-8 -*-
"""Controllo automatico modelli LLM (probe) - senza rete reale."""
import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import new_lesson as nl  # noqa: E402


@pytest.fixture(autouse=True)
def _isola_storico_probe(tmp_path, monkeypatch):
    """Lo storico probe e' un file di stato: ogni test parte da una cartella
    temporanea e non lascia voci (ne' memoria condivisa) al test successivo."""
    monkeypatch.setattr(nl, "_LLM_HISTORY_FILE",
                        tmp_path / "llm_probe_history.json")
    vecchio = list(nl._LLM_METRICS.get("history", []))
    nl._LLM_METRICS["history"] = []
    yield
    nl._LLM_METRICS["history"] = vecchio


def test_resolve_llm_models_skip_probe_env(monkeypatch):
    monkeypatch.setenv("MINDSMITH_LLM_NO_PROBE", "1")
    out = nl.resolve_llm_models(["a", "b", "a", ""])
    assert out == ["a", "b"]


def test_probe_llm_model_true_false(monkeypatch):
    monkeypatch.setattr(nl, "_llm_richiesta", lambda payload, timeout=None: {
        "choices": [{"message": {"content": "OK"}}]})
    assert nl.probe_llm_model("comboact") is True

    monkeypatch.setattr(nl, "_llm_richiesta", lambda payload, timeout=None: (_ for _ in ()).throw(RuntimeError("boom")))
    assert nl.probe_llm_model("comboact") is False


def test_resolve_llm_models_sceglie_primo_attivo(monkeypatch):
    monkeypatch.delenv("MINDSMITH_LLM_NO_PROBE", raising=False)
    monkeypatch.setattr(nl, "available_llm_models", lambda: ["m1", "m2", "m3"])
    chiamati = []

    def fake_probe(model, timeout=12):
        chiamati.append(model)
        return model == "m2"

    monkeypatch.setattr(nl, "probe_llm_model", fake_probe)
    # azzera cache
    monkeypatch.setattr(nl, "_LLM_VERIFIED", {"at": 0.0, "models": []})
    out = nl.resolve_llm_models(["m1", "m2", "m3"], force=True)
    assert out[0] == "m2"
    assert "m1" in out and "m3" in out
    # si ferma al primo attivo
    assert chiamati == ["m1", "m2"]


def test_resolve_llm_models_nessuno_attivo(monkeypatch):
    monkeypatch.delenv("MINDSMITH_LLM_NO_PROBE", raising=False)
    monkeypatch.setattr(nl, "available_llm_models", lambda: ["m1"])
    monkeypatch.setattr(nl, "probe_llm_model", lambda model, timeout=12: False)
    monkeypatch.setattr(nl, "_LLM_VERIFIED", {"at": 0.0, "models": []})
    assert nl.resolve_llm_models(["m1"], force=True) == []


def test_resolve_llm_models_salta_non_presenti(monkeypatch):
    monkeypatch.delenv("MINDSMITH_LLM_NO_PROBE", raising=False)
    monkeypatch.setattr(nl, "available_llm_models", lambda: ["m2"])
    chiamati = []
    monkeypatch.setattr(nl, "probe_llm_model", lambda model, timeout=12: chiamati.append(model) or True)
    monkeypatch.setattr(nl, "_LLM_VERIFIED", {"at": 0.0, "models": []})
    out = nl.resolve_llm_models(["m-missing", "m2"], force=True)
    assert out[0] == "m2"
    assert chiamati == ["m2"]

def test_probe_status_has_metrics_and_history(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDSMITH_LLM_NO_PROBE", "1")
    import new_lesson as nl
    monkeypatch.setattr(nl, "_LLM_HISTORY_FILE", tmp_path / "llm_probe_history.json")
    nl._LLM_METRICS["history"] = []
    nl._llm_history_add({"kind": "probe", "ok": True, "active": "comboact"})
    st = nl.llm_probe_status()
    assert "metrics" in st
    assert st["metrics"]["history"][-1]["kind"] == "probe"
    assert (tmp_path / "llm_probe_history.json").exists()


def test_probe_llm_candidates_detail(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDSMITH_LLM_NO_PROBE", "0")
    import new_lesson as nl
    monkeypatch.setattr(nl, "_LLM_HISTORY_FILE", tmp_path / "llm_probe_history.json")
    monkeypatch.setattr(nl, "LLM_MODEL", "comboact")
    monkeypatch.setattr(nl, "CONFIG", {**nl.CONFIG, "llm_modelli_fallback": ["comboact", "alt"]})
    monkeypatch.setattr(nl, "available_llm_models", lambda: ["comboact", "alt"])

    def fake_detail(model, timeout=12):
        if model == "comboact":
            return False, {"model": model, "ok": False, "ms": 10, "reply": "", "error": "boom"}
        return True, {"model": model, "ok": True, "ms": 20, "reply": "OK", "error": None}
    monkeypatch.setattr(nl, "probe_llm_model_detail", fake_detail)
    res = nl.probe_llm_candidates(force=True)
    assert res["active"] == "alt"
    assert res["results"][0]["ok"] is False
    assert res["results"][1]["ok"] is True
    st = nl.llm_probe_status()
    assert st["active"] == "alt"


def test_history_rotation_by_size(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDSMITH_LLM_NO_PROBE", "1")
    import new_lesson as nl
    monkeypatch.setattr(nl, "_LLM_HISTORY_FILE", tmp_path / "llm_probe_history.json")
    monkeypatch.setitem(nl.CONFIG, "llm_history_max_kb", 32)
    monkeypatch.setitem(nl.CONFIG, "llm_history_max", 50)
    nl._LLM_METRICS["history"] = []
    for i in range(60):
        nl._llm_history_add({"kind": "probe", "ok": True, "active": f"m{i}", "results": [{"model":"m","error":"x"*200}]})
    st = nl.llm_probe_status()
    assert len(st["metrics"]["history"]) <= 50
    assert (tmp_path / "llm_probe_history.json").exists()
    assert (tmp_path / "llm_probe_history.json").stat().st_size <= 40 * 1024


def test_probe_empty_reply_category(monkeypatch):
    monkeypatch.setenv("MINDSMITH_LLM_NO_PROBE", "0")
    import new_lesson as nl
    class Fake:
        def json(self):
            return {"choices":[{"message":{"content":"  "}}]}
    monkeypatch.setattr(nl, "_llm_richiesta", lambda payload, timeout=12: Fake())
    ok, detail = nl.probe_llm_model_detail("comboact", timeout=3)
    assert ok is False
    assert detail["category"] == "empty_reply"


def test_probe_budget_exhausted(monkeypatch):
    monkeypatch.setenv("MINDSMITH_LLM_NO_PROBE", "0")
    import new_lesson as nl
    monkeypatch.setattr(nl, "available_llm_models", lambda timeout=4: ["a", "b", "c"])
    monkeypatch.setattr(nl, "probe_llm_model_detail", lambda model, timeout=None: (False, {"model": model, "ok": False, "ms": 1, "reply": "", "error": "x", "category": "timeout"}))
    # t0=100, loop checks: 100 (ok) then 200 (budget exceeded) for rest
    times = iter([100.0, 100.0, 100.0, 200.0, 200.0, 200.0, 200.0, 200.0, 200.0])
    monkeypatch.setattr(nl.time, "time", lambda: next(times))
    old_model = nl.LLM_MODEL
    old_fb = nl.CONFIG.get("llm_modelli_fallback")
    old_budget = nl.CONFIG.get("llm_probe_budget_s")
    nl.LLM_MODEL = "a"
    nl.CONFIG["llm_modelli_fallback"] = ["b", "c"]
    nl.CONFIG["llm_probe_budget_s"] = 10
    try:
        r = nl.probe_llm_candidates(force=True)
    finally:
        nl.LLM_MODEL = old_model
        if old_fb is None: nl.CONFIG.pop("llm_modelli_fallback", None)
        else: nl.CONFIG["llm_modelli_fallback"] = old_fb
        if old_budget is None: nl.CONFIG.pop("llm_probe_budget_s", None)
        else: nl.CONFIG["llm_probe_budget_s"] = old_budget
    assert any(x.get("error") == "budget probe esaurito" for x in r["results"])

class _FakeResp:
    def __init__(self, data, status=200):
        self._data = json.dumps(data).encode("utf-8")
        self.status = status

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_sse_answer_conserva_modello_usato():
    body = ('data: {"model":"qwen/qwen3.8-27b","choices":[{"delta":{"content":"O"}}]}\n\n'
            'data: {"model":"qwen/qwen3.8-27b","choices":[{"delta":{"content":"K"},"finish_reason":"stop"}]}\n\n'
            'data: [DONE]\n')
    out = nl._extract_api_body(body)
    assert out["model"] == "qwen/qwen3.8-27b"
    assert out["choices"][0]["message"]["content"] == "OK"


def test_llm_richiesta_senza_token_saver_nel_body(monkeypatch):
    monkeypatch.setattr(nl, "_LLM_TOKEN_SAVER_BODY_UNSUPPORTED", False)
    monkeypatch.setattr(nl, "_LLM_LAST_USED", {"requested": None, "actual": None, "at": 0.0})
    calls = []

    def fake_urlopen(req, timeout=None):
        payload = json.loads(req.data.decode("utf-8"))
        headers = {k.lower(): v for k, v in req.header_items()}
        calls.append((payload, headers))
        return _FakeResp({"model": "qwen/qwen3.8-27b",
                          "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]})

    monkeypatch.setattr(nl.urllib.request, "urlopen", fake_urlopen)
    out = nl._llm_richiesta({"model": "comboact", "messages": []}, timeout=3)
    assert len(calls) == 1
    assert "token_saver" not in calls[0][0]
    assert calls[0][1].get("x-token-saver") == "off"
    assert out["model"] == "qwen/qwen3.8-27b"
    assert nl._LLM_LAST_USED["requested"] == "comboact"
    assert nl._LLM_LAST_USED["actual"] == "qwen/qwen3.8-27b"


def test_llm_richiesta_fallback_token_saver_400_e_memoria(monkeypatch):
    monkeypatch.setattr(nl, "_LLM_TOKEN_SAVER_BODY_UNSUPPORTED", False)
    monkeypatch.setattr(nl, "_LLM_LAST_USED", {"requested": None, "actual": None, "at": 0.0})
    calls = []

    def fake_urlopen(req, timeout=None):
        payload = json.loads(req.data.decode("utf-8"))
        calls.append(payload)
        if "token_saver" in payload:
            raise urllib.error.HTTPError(
                req.full_url, 400, "Bad Request", {},
                io.BytesIO(b'{"error":{"message":"Validation: Unsupported parameter(s): `token_saver`"}}'))
        return _FakeResp({"model": "qwen/qwen3.8-27b",
                          "choices": [{"message": {"content": "OK"}}]})

    monkeypatch.setattr(nl.urllib.request, "urlopen", fake_urlopen)
    out = nl._llm_richiesta({"model": "comboact", "token_saver": False, "messages": []}, timeout=3)
    assert len(calls) == 2
    assert calls[0].get("token_saver") is False
    assert "token_saver" not in calls[1]
    assert out["model"] == "qwen/qwen3.8-27b"
    assert nl._LLM_TOKEN_SAVER_BODY_UNSUPPORTED is True
    st = nl.llm_probe_status()
    assert st["token_saver_body_unsupported"] is True
    # chiamate successive: il parametro viene tolto subito
    calls.clear()
    nl._llm_richiesta({"model": "comboact", "token_saver": False, "messages": []}, timeout=3)
    assert len(calls) == 1
    assert "token_saver" not in calls[0]


def test_probe_detail_e_status_mostrano_modello_usato(monkeypatch):
    monkeypatch.setattr(nl, "_LLM_TOKEN_SAVER_BODY_UNSUPPORTED", False)
    monkeypatch.setattr(nl, "_LLM_LAST_USED", {"requested": None, "actual": None, "at": 0.0})

    def fake_urlopen(req, timeout=None):
        return _FakeResp({"model": "qwen/qwen3.8-27b",
                          "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]})

    monkeypatch.setattr(nl.urllib.request, "urlopen", fake_urlopen)
    ok, detail = nl.probe_llm_model_detail("comboact", timeout=3)
    assert ok is True
    assert detail["used"] == "qwen/qwen3.8-27b"
    st = nl.llm_probe_status()
    assert st["last_requested"] == "comboact"
    assert st["last_used"] == "qwen/qwen3.8-27b"
    assert st["used_model"] == "qwen/qwen3.8-27b"


def test_probe_candidates_salto_models_e_primo_attivo(monkeypatch):
    monkeypatch.setenv("MINDSMITH_LLM_NO_PROBE", "0")
    monkeypatch.setattr(nl, "LLM_MODEL", "comboact")
    monkeypatch.setattr(nl, "CONFIG", {**nl.CONFIG,
                                       "llm_modelli_fallback": ["alt", "terzo"],
                                       "llm_probe_budget_s": 45})
    monkeypatch.setattr(nl, "_LLM_LAST_USED", {"requested": None, "actual": None, "at": 0.0})

    def boom(*a, **k):
        raise AssertionError("available_llm_models non deve essere chiamato")

    monkeypatch.setattr(nl, "available_llm_models", boom)
    chiamati = []

    def fake_detail(model, timeout=None):
        chiamati.append(model)
        return True, {"model": model, "used": "reale/modello", "ok": True,
                      "ms": 5, "reply": "OK", "error": None, "category": None}

    monkeypatch.setattr(nl, "probe_llm_model_detail", fake_detail)
    res = nl.probe_llm_candidates(force=True)
    assert chiamati == ["comboact"]
    assert res["active"] == "comboact"
    assert res["used"] == "reale/modello"
    assert res["results"][0]["used"] == "reale/modello"
    st = nl.llm_probe_status()
    assert st["last_used"] == "reale/modello"
    assert st["used_model"] == "reale/modello"


def test_llm_json_fallback_automatico_e_modello_usato(monkeypatch, tmp_path):
    """Se tutte le rotte della catena sono morte, la build prova da sola un
    modello diretto di 9router e il pannello mostra quale ha risposto."""
    monkeypatch.setattr(nl, "_LLM_HISTORY_FILE", tmp_path / "llm_probe_history.json")
    monkeypatch.setitem(nl._LLM_METRICS, "fallback_refresh", 0)
    nl._LLM_METRICS["history"] = []
    nl._LLM_MORTE.clear()
    monkeypatch.setattr(nl, "_llm_model_meta", lambda model: {})
    monkeypatch.setattr(nl, "_backoff_sleep", lambda *a, **k: None)
    monkeypatch.setattr(nl, "_trova_modello_alternativo",
                        lambda escludi=(), limite=4, timeout=8: "diretto/modello")
    chiamate = []

    def finto(payload, timeout=None):
        chiamate.append(payload["model"])
        if payload["model"] == "primario":
            raise RuntimeError("HTTP 404: model does not exist")
        out = {"model": "reale/modello",
               "choices": [{"message": {"content": '{"ok": true}'},
                            "finish_reason": "stop"}]}
        nl._llm_note_used(payload["model"], out)
        return out

    monkeypatch.setattr(nl, "_llm_richiesta", finto)
    out, modello = nl._llm_json("prompt", ["primario"], max_tokens=1000)
    assert out == {"ok": True}
    assert modello == "diretto/modello"
    assert chiamate == ["primario", "diretto/modello"]
    st = nl.llm_probe_status()
    assert st["last_requested"] == "diretto/modello"
    assert st["last_used"] == "reale/modello"
    assert st["used_model"] == "reale/modello"
    assert st["metrics"]["fallback_refresh"] >= 1
    assert any(ev.get("kind") == "fallback_refresh"
               for ev in st["metrics"]["history"])
    assert "diretto/modello" not in nl._LLM_MORTE


def test_probe_reasoning_only_truncated_counts_as_alive(monkeypatch):
    """Un modello reasoning puo' consumare il budget in reasoning_content e
    restituire content vuoto con finish_reason=length: la chiamata e' riuscita
    e il modello ha generato token, quindi va considerato raggiungibile (non
    un falso negativo "non risponde" come capitava con comboact)."""
    monkeypatch.setenv("MINDSMITH_LLM_NO_PROBE", "0")
    import new_lesson as nl

    def fake(payload, timeout=12):
        return {
            "choices": [{"message": {"content": "", "reasoning_content": "The user says: \""},
                         "finish_reason": "length"}],
            "usage": {"completion_tokens": 5},
        }

    monkeypatch.setattr(nl, "_llm_richiesta", fake)
    ok, detail = nl.probe_llm_model_detail("comboact", timeout=3)
    assert ok is True
    assert detail["category"] is None
    assert detail["error"] is None
