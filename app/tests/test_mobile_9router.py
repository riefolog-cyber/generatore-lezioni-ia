# -*- coding: utf-8 -*-
"""Visualizzazione mobile (pannello, hub, report) e generazione con 9router.

- il pannello su telefono rispetta le aree sicure, evita lo zoom di iOS sui
  campi (16px), usa bersagli tattili da 44px e dispone le linguette in 2x2;
- l'hub ha ricerca a 16px e sulla scheda il titolo resta largo, con "Apri"
  sotto invece che schiacciato in una terza colonna;
- il report rispetta le aree sicure e fa scorrere le tabelle larghe;
- con 9router i limiti di token/contesto vengono letti da /v1/models, il
  fallback senza response_format funziona anche su HTTP 400, Retry-After
  viene rispettato e il JSON finale si trova anche dopo esempi nel reasoning.
"""
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import new_lesson as nl  # noqa: E402
from tools import report_style  # noqa: E402


def _panel_css():
    return (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")


def _hub_css():
    return (BASE / "tools" / "hub.css").read_text(encoding="utf-8")


# ------------------------------------------------------------ mobile
def test_pannello_mobile_aree_sicure_e_zoom_ios():
    html = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    css = _panel_css()
    assert 'name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"' in html
    assert "env(safe-area-inset-top)" in css and "env(safe-area-inset-bottom)" in css
    assert "min-height:100dvh" in css
    assert '@media (max-width:700px), (pointer: coarse)' in css
    blocco = css.split("@media (max-width:700px), (pointer: coarse)", 1)[1].split("@media", 1)[0]
    assert "font-size:16px" in blocco
    assert "min-height:44px" in blocco


def test_pannello_mobile_linguette_menu_e_modal():
    css = _panel_css()
    mobile = css.rsplit("@media (max-width:700px)", 1)[1]
    assert "grid-template-columns:1fr 1fr" in mobile
    assert ".menulist{left:0; right:0; width:100%; min-width:0}" in mobile
    assert "max-height:92dvh" in mobile
    # i nomi dei modelli nel probe sono lunghi: devono andare a capo
    assert ".probeRow strong,.probeRow span{overflow-wrap:anywhere}" in css


def test_hub_mobile_ricerca_e_scheda():
    css = _hub_css()
    assert "min-height:100dvh" in css
    assert "font-size:16px" in css
    mobile = css.rsplit("@media (max-width:560px)", 1)[1]
    assert "grid-template-columns:auto minmax(0,1fr)" in mobile
    assert ".grid .card .op{grid-column:2" in mobile


def test_report_mobile_aree_sicure_e_tabella_scorrevole():
    css = report_style.REPORT_CSS
    head = report_style.page_head("Prova")
    assert 'viewport-fit=cover' in head
    assert css.count("env(safe-area-inset-top)") >= 2
    assert "-webkit-overflow-scrolling:touch" in css
    assert "table{min-width:540px}" in css


# ------------------------------------------------------------ 9router
class _Risposta:
    def __init__(self, data):
        self._data = json.dumps(data).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_metadati_9router_limitano_token_e_prompt(monkeypatch):
    monkeypatch.setattr(nl, "LLM_URL", "http://router.test/v1")
    monkeypatch.setattr(nl, "_LLM_MODEL_META", {"at": 0.0, "url": None, "data": {}})
    modelli = {"data": [{
        "id": "comboact", "context_length": 24000, "max_completion_tokens": 8192,
        "capabilities": {"contextWindow": 24000, "maxOutput": 262144, "vision": True},
    }]}
    monkeypatch.setattr(nl.urllib.request, "urlopen", lambda url, timeout=4: _Risposta(modelli))
    try:
        assert nl._llm_model_max_tokens("comboact", 8000) == 8000
        assert nl._llm_model_max_tokens("comboact", 12000) == 8192
        assert nl._llm_model_max_tokens("sconosciuto", 12000) == 12000
        limite = nl._llm_prompt_limit("comboact", 8192)
        assert 2000 <= limite < nl.LLM_MAX_PROMPT_CHARS
        meta = nl._llm_model_meta("comboact")
        assert meta["vision"] is True and meta["context"] == 24000
    finally:
        nl._LLM_MODEL_META.update(at=0.0, url=None, data={})


def test_llm_json_ripiega_senza_response_format_su_http_400(monkeypatch):
    chiamate = []

    def finto(payload, timeout=None):
        chiamate.append(dict(payload))
        if "response_format" in payload:
            raise RuntimeError("HTTP 400: response_format json_object is not supported")
        return {"choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}]}

    monkeypatch.setattr(nl, "_llm_richiesta", finto)
    monkeypatch.setattr(nl, "_llm_model_meta",
                        lambda model: {"max_tokens": 8192, "context": 24000})
    monkeypatch.setattr(nl, "_backoff_sleep", lambda *a, **k: None)
    nl._LLM_MORTE.clear()
    out, modello = nl._llm_json("prompt", ["comboact"], max_tokens=12000)
    assert out == {"ok": True} and modello == "comboact"
    assert len(chiamate) == 2
    assert "response_format" in chiamate[0]
    assert "response_format" not in chiamate[1]
    assert chiamate[0]["max_tokens"] == 8192


def test_llm_json_riduce_prompt_per_contesto_piccolo(monkeypatch):
    visti = []

    def finto(payload, timeout=None):
        visti.append(payload)
        return {"choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}]}

    monkeypatch.setattr(nl, "_llm_richiesta", finto)
    monkeypatch.setattr(nl, "_llm_model_meta", lambda model: {"max_tokens": 4096, "context": 5000})
    nl._LLM_MORTE.clear()
    prompt = "x" * 12000
    out, _ = nl._llm_json(prompt, ["piccolo"], max_tokens=4096)
    assert out == {"ok": True}
    inviato = visti[0]["messages"][-1]["content"]
    assert len(inviato) <= nl._llm_prompt_limit("piccolo", 4096) + 200
    assert inviato != prompt


def test_retry_after_viene_rispettato(monkeypatch):
    assert nl._retry_after_seconds("HTTP 429: x | retry-after=2.5") == 2.5
    assert nl._retry_after_seconds("HTTP 429: x | retry-after=999") == 30.0
    assert nl._retry_after_seconds("HTTP 429: x") is None

    chiamate = []
    sospensioni = []

    def finto(payload, timeout=None):
        chiamate.append(dict(payload))
        if len(chiamate) == 1:
            raise RuntimeError("HTTP 429: rate limit | retry-after=2.5")
        return {"choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}]}

    monkeypatch.setattr(nl, "_llm_richiesta", finto)
    monkeypatch.setattr(nl, "_llm_model_meta", lambda model: {})
    monkeypatch.setattr(nl.time, "sleep", lambda s: sospensioni.append(s))
    nl._LLM_MORTE.clear()
    out, _ = nl._llm_json("prompt", ["comboact"], max_tokens=1000)
    assert out == {"ok": True}
    assert sospensioni == [2.5]


def test_parse_json_trova_il_vero_oggetto_dopo_esempi_nel_reasoning():
    testo = ('Penso a un esempio {"bozza": true} e poi decido.\n'
             'Risposta finale:\n{"titolo": "Lezione", "moduli": [{"titolo": "A"}]}\n'
             'Nota con altre graffe {non json}.')
    obj = nl.parse_json(testo)
    assert obj["titolo"] == "Lezione" and obj["moduli"][0]["titolo"] == "A"
