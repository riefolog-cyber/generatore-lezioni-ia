# -*- coding: utf-8 -*-
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import common  # noqa: E402


def test_default_config_has_llm_diagnostics_keys():
    for k in ("llm_verify_ttl", "llm_probe_timeout", "llm_probe_budget_s",
              "llm_history_max_kb", "llm_audit_max_kb", "profilo_accessibilita"):
        assert k in common.DEFAULT_CONFIG


def test_load_config_clamps_llm_diagnostics_and_accessibilita(monkeypatch, tmp_path):
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({
        "llm_verify_ttl": 99999,
        "llm_probe_timeout": 1,
        "llm_probe_budget_s": 999,
        "llm_history_max_kb": 1,
        "llm_audit_max_kb": 999999,
        "profilo_accessibilita": "INVALIDA",
        "llm_max_tokens": 1,
        "llm_timeout": 1,
        "llm_deadline": 1,
        "llm_parallel": 0,
        "llm_modo": "sconosciuto",
    }), encoding="utf-8")

    monkeypatch.setattr(common, "config_path", lambda base=None: cfg_path)
    monkeypatch.setattr(common, "_CFG_CACHE", None)
    cfg = common.load_config()
    assert cfg["llm_verify_ttl"] == 3600
    assert cfg["llm_probe_timeout"] == 3
    assert cfg["llm_probe_budget_s"] == 120
    assert cfg["llm_history_max_kb"] == 32
    assert cfg["llm_audit_max_kb"] == 2048
    assert cfg["profilo_accessibilita"] == "standard"
    assert cfg["llm_max_tokens"] == 256
    assert cfg["llm_timeout"] == 180
    assert cfg["llm_deadline"] == 240
    assert cfg["llm_parallel"] == 1
    assert cfg["llm_modo"] == "due_fasi"


def test_normalize_profilo_invalid_accessibilita_defaults():
    p = common.normalize_profilo({"profilo_accessibilita": "NOPE"})
    assert p["accessibilita"] == "standard"

def test_save_config_roundtrip(monkeypatch, tmp_path):
    monkeypatch.setattr(common, "_CFG_CACHE", None)
    p = common.save_config({"porta": 9000, "theme": "dark"}, base=tmp_path)
    assert p.exists()
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["porta"] == 9000
