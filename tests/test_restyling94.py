# -*- coding: utf-8 -*-
"""Giro 94: due nuove funzionalità del player + review.

- Appunti personali per slide: pannello sotto la slide, salvataggio locale,
  inclusi nella progressione esportata/importata e sanitizzati al ripristino;
- Ascolta slide: lettura ad alta voce con SpeechSynthesis del browser, voce
  italiana se disponibile, stop automatico al cambio slide e ripiego nascosto
  se l'API non c'è;
- Review: l'HTML singolo del pannello apre la scheda subito (dentro il gesto
  dell'utente) invece di farlo dopo gli await, dove il browser la blocca.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK = "restyling 94 — Appunti"


# ------------------------------------------------------------------ grafica
def test_layer_appunti_pulito_e_stampabile():
    assert MARK in PLAYER_CSS
    coda = PLAYER_CSS.split(MARK, 1)[1]
    assert "color-mix" not in coda
    assert "@keyframes" not in coda and "animation" not in coda
    assert "--o-" not in coda
    assert "@media print" in coda and ".slide-note{display:none!important}" in coda
    assert coda.count("{") == coda.count("}")
    pref = coda.count("-webkit-backdrop-filter")
    non_pref = coda.count("backdrop-filter") - pref
    assert pref == non_pref
    assert ".slide-note" in coda and ".slide-note[hidden]{display:none}" in coda
    assert ".slide-note textarea" in coda


# --------------------------------------------------------- appunti personali
def test_appunti_personal_per_slide():
    assert 'id="btnNote"' in TEMPLATE
    assert "Appunti slide" in TEMPLATE
    assert "let NOTES = {};" in PLAYER_JS
    assert "function _noteValide(n)" in PLAYER_JS
    assert "notes: NOTES," in PLAYER_JS
    assert "if (p.notes !== undefined) NOTES = _noteValide(p.notes);" in PLAYER_JS
    assert "function _sincronizzaNota()" in PLAYER_JS
    assert "localStorage.getItem(DATA_KEY + '-notes')" in PLAYER_JS
    assert "localStorage.setItem(DATA_KEY + '-notes'" in PLAYER_JS
    assert "ta.maxLength = 4000;" in PLAYER_JS
    assert "slide.parentNode.insertBefore(box, slide.nextSibling);" in PLAYER_JS
    assert "if (ta.value !== v) ta.value = v;" in PLAYER_JS
    # gli appunti seguono la progressione esportata/importata
    assert "slide: cur, log: LOG, results: results," in PLAYER_JS
    assert "Restyling 94" in LEGGIMI or "Giro 94" in LEGGIMI


# ------------------------------------------------------------- ascolta slide
def test_ascolta_slide_con_sintesi_vocale():
    assert 'id="btnSpeak"' in TEMPLATE
    assert "Ascolta slide" in TEMPLATE
    assert "function speakSlide()" in PLAYER_JS
    assert "window.speechSynthesis" in PLAYER_JS
    assert "new SpeechSynthesisUtterance(" in PLAYER_JS
    assert "if (!synth || typeof SpeechSynthesisUtterance === 'undefined') { b.hidden = true; return; }" in PLAYER_JS
    assert "u.lang = document.documentElement.lang || 'it';" in PLAYER_JS
    assert "/^it([-_]|$)/i.test(v.lang || '')" in PLAYER_JS
    assert "if (SPEAK_STOP) SPEAK_STOP();" in PLAYER_JS
    assert "b.setAttribute('aria-pressed', on ? 'true' : 'false');" in PLAYER_JS
    assert "Ferma lettura" in PLAYER_JS
    assert "window.addEventListener('pagehide', stop);" in PLAYER_JS
    assert "text.slice(0, 6000)" in PLAYER_JS


# ------------------------------------------------------------------- review
def test_html_singolo_apre_la_scheda_dentro_il_gesto():
    blocco = PANEL_JS.split("async function single(lesson) {", 1)[1].split(
        "async function zipLesson", 1)[0]
    assert "const w = window.open('', '_blank');" in blocco
    assert blocco.index("window.open('', '_blank')") < blocco.index("await fetch(")
    assert "w.location.href = j.url;" in blocco
    assert "w.close()" in blocco
    assert "Il browser ha bloccato la nuova scheda" in blocco
