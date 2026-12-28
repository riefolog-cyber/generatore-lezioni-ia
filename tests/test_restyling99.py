# -*- coding: utf-8 -*-
"""Giro 99: velocità di lettura ad alta voce + due fix di review.

- Nel menu del player, accanto ad «Ascolta slide/lezione», una tendina sceglie
  la velocità della sintesi vocale (0.75×..1.5×): scelta ricordata sul
  dispositivo (`lesson-speak-rate`) e applicata alle letture successive.
- `hub.css` usava `var(--font-mono)` (etichette `.clstag`) senza dichiararlo:
  cadeva sul font di ripiego.
- `lesson_search._estratto` cercava il termine in `testo.lower()` (con gli
  accenti): con una query senza accenti su testo accentato ("citta" →
  "città") il frammento partiva dall'inizio della slide. Ora si posiziona sul
  termine trovato nel testo normalizzato.
"""
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")


def test_velocita_lettura_template_e_js():
    assert 'id="speakRateWrap"' in TEMPLATE and 'class="hrow" hidden' in TEMPLATE
    assert 'id="speakRate"' in TEMPLATE
    for v in ('value="0.75"', 'value="1" selected', 'value="1.25"', 'value="1.5"'):
        assert v in TEMPLATE, v
    assert "const RATE_KEY = 'lesson-speak-rate';" in PLAYER_JS
    assert "localStorage.getItem(RATE_KEY" in PLAYER_JS
    assert "localStorage.setItem(RATE_KEY, String(speakRate))" in PLAYER_JS
    assert "u.rate = speakRate;" in PLAYER_JS
    assert "wrapRate.hidden = false;" in PLAYER_JS
    assert "selRate.addEventListener('change'" in PLAYER_JS
    # l'elemento nascosto resta nascosto finche' non c'e' la sintesi vocale
    assert "if (wrapRate) wrapRate.hidden = false;" in PLAYER_JS


def test_velocita_lettura_css():
    assert "#hdrop .hrow{" in PLAYER_CSS
    assert "#hdrop .hrow select{" in PLAYER_CSS
    assert "@media print{ #speakRateWrap{display:none!important} }" in PLAYER_CSS
    blocco = PLAYER_CSS.split("lettura ad alta voce: velocita'")[1]
    assert "color-mix" not in blocco and "animation" not in blocco
    assert blocco.count("{") == blocco.count("}")


def test_hub_font_mono_definito():
    assert "--font-mono:" in HUB_CSS
    usate = set(re.findall(r"var\(\s*(--[\w-]+)", HUB_CSS))
    definite = set(re.findall(r"(--[\w-]+)\s*:", HUB_CSS))
    assert not (usate - definite), f"var usate ma non definite: {usate - definite}"


def test_estratto_si_posiziona_anche_senza_accenti():
    from tools import lesson_search
    testo = ("premessa lunghissima " * 20) + "La città eterna è il simbolo di Roma. " + ("coda " * 40)
    out = lesson_search._estratto(testo, ["citta"])
    assert out.startswith("…") and "città" in out
    assert not out.startswith("…premessa"), "estratto rimasto in testa alla slide"
    # stesso comportamento con testo non accentato
    out2 = lesson_search._estratto(testo.replace("città", "citta"), ["citta"])
    assert "citta" in out2 and out2.startswith("…")


def test_ricerca_contenuto_accenti_end_to_end(tmp_path):
    from tools import lesson_search
    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<html></html>", encoding="utf-8")
    dati = {"titolo": "Prova", "slides": [
        {"title": "A", "blocks": [{"p": ("riempitivo " * 60) + "Nella città antica vivevano i poeti."}]}]}
    (lez / "lesson-data.js").write_text(
        "window.LESSON_DATA = " + json.dumps(dati, ensure_ascii=False) + ";\n", encoding="utf-8")
    res = lesson_search.search_lessons(tmp_path, "citta")
    assert res["results"], "la query senza accenti deve trovare il testo accentato"
    snip = res["results"][0]["snippet"]
    assert "città" in snip and snip.startswith("…")
