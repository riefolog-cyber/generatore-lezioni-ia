# -*- coding: utf-8 -*-
"""Giro 56: iPhone, CSP nel documento e campi touch.

Il file unico per iPhone ha bisogno del ripiego statico, ma la lezione
servita in classe no: qui si verifica che il player dichiari la CSP anche
quando viene aperto da `file://`, che i campi sui telefoni stiano a 16px
(Safari non deve ingrandire la pagina al focus) e che il messaggio
`noscript` descriva il ripiego invece di sconsigliare l'anteprima mail.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import player_template as pt  # noqa: E402
from tools import report_style  # noqa: E402


def test_player_dichiara_la_csp_anche_nel_documento(tmp_path):
    pt.write_player(tmp_path, "Prova CSP", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'http-equiv="Content-Security-Policy"' in html
    assert "default-src 'self'" in html
    assert "media-src 'self' blob: data:" in html
    assert "object-src 'none'" in html
    assert 'name="format-detection"' in html


def test_campi_touch_a_16px():
    css = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    assert "@media (hover: none), (pointer: coarse)" in css
    assert "input, select, textarea { font-size: 16px; }" in css


def test_tema_chiaro_ha_ripieghi_senza_color_mix():
    css = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    assert "@supports not (color: color-mix(in srgb, red 50%, blue))" in css
    blocco = css.split('@supports not (color: color-mix(in srgb, red 50%, blue))', 1)[1]
    assert '[data-theme="light"]' in blocco
    assert "--d-1: #e7ecf5" in blocco


def test_ripieghi_color_mix_per_stati_e_titoli():
    """Safari iOS < 16.2 scarta le dichiarazioni color-mix: i titoli a
    gradiente (color:transparent) sparirebbero e gli esiti perderebbero
    sfondi/bordi. Il blocco @supports finale deve coprirli."""
    css = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    parti = css.split('@supports not (color: color-mix(in srgb, red 50%, blue))')
    assert len(parti) == 2, "un solo blocco @supports finale, senza copie superate"
    blocco = parti[1]
    assert "#slide h1, header h1, #slide h2" in blocco
    assert "-webkit-text-fill-color: var(--text)" in blocco
    assert ".opt.correct { background: rgba(40,180,100,.12); }" in blocco
    assert ".bdov { background: rgba(0,0,0,.62); }" in blocco
    # i token derivati sono ridichiarati pieni (il color-mix in una custom
    # property puo' sopravvivere come token e invalidarsi all'uso via var())
    assert "--d1: #101a2a" in blocco
    assert "--d-1: #e7ecf5" in blocco
    assert "#slide .quiz" in blocco and "background: var(--d-1)" in blocco


def test_noscript_descrive_il_ripiego(tmp_path):
    pt.write_player(tmp_path, "Prova", tema="light")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "attività compilabili" in html
    assert "non usare l'anteprima della mail" not in html


def test_report_css_ha_ripieghi_per_safari_vecchi():
    css = report_style.REPORT_CSS
    assert "--wash:rgba(229,86,111,.08)" in css
    assert "box-shadow:0 6px 18px rgba(229,86,111,.30)" in css
    assert "overflow-wrap:anywhere" in css


def test_lezioni_e_hub_sono_solo_lettura():
    import start_lesson as sl
    assert hasattr(sl._RangeHandler, "do_POST")


def _main_js():
    return (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")


def test_progressi_completi_salvati_e_ripristinati():
    """Chiudere a meta' prova non deve azzerare le risposte (bug Android/iPhone)."""
    js = _main_js()
    assert "DATA_KEY + '-prog'" in js
    assert "function saveProg()" in js
    assert "function _progFp()" in js
    assert "log: LOG, results: results" in js
    assert "addEventListener('pagehide', saveProg)" in js
    assert "addEventListener('beforeunload', saveProg)" in js
    # salvataggio a ogni risposta e a scheda nascosta
    assert js.count("saveProg();") >= 3
    # l'esame in corso viene ripristinato prima del primo render
    assert "SAVED_PROG && SAVED_PROG.exam" in js


def test_fine_percorso_non_blocca_la_navigazione():
    """Un guasto nel pannello finale non deve lasciare Avanti/Fine morti."""
    js = _main_js()
    assert "try { box.appendChild(finishPanel()); } catch (e) {}" in js
    assert "try { paintMap(); } catch (e) {}" in js


def test_download_e_stampa_sicuri_su_ios():
    """iOS: download blob in scheda nuova; stampa con popup assente gestita."""
    js = _main_js()
    assert "a.target = '_blank'" in js
    assert "a.rel = 'noopener'" in js
    assert "Impossibile aprire la stampa in questo browser." in js
    # sonda storage: il player avvisa se il browser non salva i progressi
    assert "lesson-probe" in js
    assert "questo browser non salva i progressi" in js


def test_risposte_ripristinate_si_rivedono():
    """Al ripristino le attivita' ridisegnano lo stato finale.

    Salvare log/punteggio non basta: senza ridisegno il quiz si ripresenta
    intatto e lo studente vede "risposte non salvate" (segnalazione utente).
    """
    js = _main_js()
    # la scelta fatta viene memorizzata insieme all'esito
    assert "results[idx].quizK = k" in js
    assert "results[idx].scenK = +btn.dataset.k" in js
    assert "results[idx].wbkTxt[n] = testo" in js
    assert "results[idx].compilaVal = all.map" in js
    assert "results[idx].matchPairs[a] = b" in js
    assert "results[idx].classPlaced = Object.assign({}, placed)" in js
    # i builder si ridipingono da results prima di restituire il nodo
    assert "rq.quiz !== undefined" in js
    assert "rs.scenario !== undefined" in js
    assert "results[idx].seq === true" in js
    assert "results[idx].errore === true" in js
    assert "const rv = results[idx] && results[idx].vf" in js
    assert "const cv = results[idx] && results[idx].compilaVal" in js
    assert "const wt = results[idx] && results[idx].wbkTxt" in js
    assert "const mp = results[idx] && results[idx].matchPairs" in js
    assert "const cp = results[idx] && results[idx].classPlaced" in js
