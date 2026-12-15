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
sys.path.insert(0, str(BASE))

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
    blocco = css.split('@supports not (color: color-mix', 1)[1].split("}", 1)[0]
    assert '[data-theme="light"]' in blocco
    assert "--d-1: #e7ecf5" in css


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
