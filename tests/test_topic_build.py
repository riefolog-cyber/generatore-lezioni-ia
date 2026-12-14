# -*- coding: utf-8 -*-
"""Generazione da descrizione di argomento (linguetta "Da argomento"):
rotta+handler nel registro, validazione, espansione LLM con ripiego,
build bozza end-to-end in tmp, presenza della linguetta nel pannello.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE))

PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def test_rotta_build_topic_dichiarata_con_rate_limit():
    from tools import panel_routes
    rotta = panel_routes.lookup("POST", "/api/build_topic")
    assert rotta is not None
    assert rotta.rate_limit is True
    assert rotta.err == "started"
    assert hasattr(__import__("panel").PanelHandler, "_post_build_topic")


def test_linguetta_argomento_nel_pannello():
    for needle in ('id="tabTopic"', 'id="panelTopic"', 'id="topicText"',
                   'id="btnTopic"', "build_topic"):
        hay = PANEL_HTML if needle.startswith("id=") else PANEL_JS
        assert needle in hay, needle
    assert "'tabTopic'" in PANEL_JS  # la linguetta entra nella navigazione


def test_build_from_topic_valida_la_lunghezza():
    import new_lesson as nl
    import pytest
    with pytest.raises(ValueError):
        nl.build_from_topic("corto")
    with pytest.raises(ValueError):
        nl.build_from_topic("   ")


def test_espandi_argomento_ripiega_senza_llm(monkeypatch):
    import new_lesson as nl
    monkeypatch.setattr(nl, "ensure_llm", lambda timeout=15: True)
    def boom(payload, timeout=None):
        raise RuntimeError("rete giu'")
    monkeypatch.setattr(nl, "_llm_richiesta", boom)
    assert nl._espandi_argomento("Il ciclo dell'acqua per bambini") is None


def test_espandi_argomento_usa_la_risposta_del_modello(monkeypatch):
    import new_lesson as nl
    monkeypatch.setattr(nl, "ensure_llm", lambda timeout=15: True)
    monkeypatch.setattr(nl, "_llm_richiesta", lambda payload, timeout=None: {"ok": 1})
    monkeypatch.setattr(nl, "_risposta_testo", lambda out: "materiale " * 60)
    espanso = nl._espandi_argomento("Il ciclo dell'acqua per bambini")
    assert espanso is not None and len(espanso) >= 300


def test_build_from_topic_bozza_produce_la_lezione(tmp_path, monkeypatch):
    import new_lesson as nl
    monkeypatch.setattr(nl, "BASE", tmp_path)
    monkeypatch.setattr(nl, "PROGRESS_FILE", tmp_path / ".progress.json")
    out, _ok = nl.build_from_topic(
        "Il ciclo dell'acqua spiegato a ragazzi di 11 anni, "
        "con esempi quotidiani ed esperimenti semplici da descrivere.",
        bozza=True)
    assert out is not None and (out / "lesson-data.js").is_file()
    assert out.name.endswith("_lesson")
    dati = (out / "lesson-data.js").read_text(encoding="utf-8")
    assert "ciclo" in dati.lower()
