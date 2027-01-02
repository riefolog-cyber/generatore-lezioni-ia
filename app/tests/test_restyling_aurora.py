# -*- coding: utf-8 -*-
"""Identità "Atlante" 2027: pannello semplificato, hub/report/player coerenti."""
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
UI = BASE / "tools" / "panel_ui"


def _html():
    return (UI / "index.html").read_text(encoding="utf-8")


def _css():
    return (UI / "panel.css").read_text(encoding="utf-8")


def _js():
    return (UI / "panel.js").read_text(encoding="utf-8")


def test_pannello_tre_passi_e_strumenti_tecnici_chiusi():
    html = _html()
    assert 'class="hero"' not in html
    assert 'id="statOpen"' not in html
    # i tre passi visibili ci sono e nell'ordine giusto
    pos = [html.index(f'id="{x}"') for x in ("panelFile", "lessons", "lanState")]
    assert pos == sorted(pos)
    assert html.index('class="card area-gen') < html.index('class="card area-lez')
    assert html.index('class="card area-lez') < html.index('class="card area-sh')
    # strumenti tecnici in un blocco chiuso
    m = re.search(r'<details class="card tech" id="techTools">', html)
    assert m
    assert " open" not in html[m.start():m.start() + 120]
    tech = html[html.index('id="techTools"'):]
    for bid in ("deps", "log", "setPorta", "llmStatus", "btnDiagnostica",
                "btnRefreshPlayer", "btnCleanupPreview", "btnImportZip"):
        assert f'id="{bid}"' in tech, bid


def test_archivio_e_file_unici_nascosti_se_vuoti():
    html = _html()
    assert re.search(r'<div id="singlesWrap"[^>]*hidden', html)
    assert re.search(r'<details id="archiveBox"[^>]*hidden', html)
    js = _js()
    assert "sw.hidden = !singles.length" in js
    assert "ab.hidden = !archived.length" in js


def test_scheda_lezione_menu_azioni_etichette():
    js = _js()
    for label in ("Apri →", "Mostra in classe", "Modifica slide", "HTML singolo",
                  "Scarica ZIP", "Duplica", "Rinomina", "Archivia", "Elimina"):
        assert label in js, label
    assert 'data-act="share"' in js
    assert '<details class="menu">' in js
    assert "action === 'share'" in js


def test_scelta_durata_e_avviso_tempo():
    html = _html()
    # la durata è una scelta visibile sotto le linguette, non un pulsante fisso
    assert 'id="presetOra"' not in html and "Lezione di un'ora" not in html
    assert 'id="profDurata"' in html
    assert html.index('id="profDurata"') < html.index('Opzioni avanzate')
    for valore in ('value="breve"', 'value="standard"', 'value="approfondita"'):
        assert valore in html
    assert 'id="tempoStimato"' in html
    js = _js()
    assert "function aggiornaTempo()" in js
    assert "d === 'approfondita' && lv === 'avanzato'" in js
    assert "_presetOra" not in js


def test_progresso_a_job_fermo_usa_esito_vero():
    js = _js()
    blocco = js.split("let testo;")[1].split("} else {", 1)[0]
    assert "p.job" in blocco
    assert "j.done_at" in blocco and "j.ok" in blocco
    assert "Ultima generazione completata" in blocco
    assert "non riuscita" in blocco
    # niente più fase intermedia mostrata come se fosse lo stato finale
    assert "Ultima generazione: ' + (p.fase" not in js


def test_identita_lumen_sulle_quattro_superfici():
    from tools import report_style
    hub = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
    player_css = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    player_py = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
    assert "Atlante" in _css() and "Atlante" in hub and "Atlante" in report_style.REPORT_CSS
    assert "--accent:#2b50e0" in _css()
    assert "--accent:#86a6ff" in hub
    assert "#090f1c" in report_style.REPORT_CSS and "#edf1f7" in report_style.REPORT_CSS
    assert "'bg': '#090f1c'" in player_py
    assert "rgba(43, 80, 224" in player_css  # ripiego accento aggiornato
    start = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    assert "#090f1c" in start and "#edf1f7" in start
    assert "%232b50e0" in start and "%232b50e0" in _html()


def test_report_condiviso_tema_e_stampa():
    from tools import report_style
    css = report_style.REPORT_CSS
    assert "color-scheme:light dark" in css
    assert "@media (prefers-color-scheme:dark){:root{" in css
    assert "@media print" in css
    head = report_style.page_head("Prova <x>")
    assert "Content-Security-Policy" in head
    assert "Prova &lt;x&gt;" in head
    assert 'name="viewport"' in head


def test_scheda_genera_linguette_e_profilo():
    html = _html()
    for tid, pid in (("tabFile", "panelFile"), ("tabLink", "panelLink"),
                     ("tabText", "panelText"), ("tabTopic", "panelTopic")):
        assert f'id="{tid}"' in html and f'id="{pid}"' in html
        assert f'aria-controls="{pid}"' in html
    assert html.index('id="panelText"') < html.index('id="profDurata"')
    assert 'id="profAccess"' not in html
    assert 'role="tablist"' in html
    # le opzioni avanzate sono chiuse
    m = re.search(r'<details class="adv">', html)
    assert m and " open" not in m.group(0)


def test_documentazione_allineata_al_nuovo_layout():
    doc = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")
    assert "AVVIA.bat" in doc and "app/" in doc
    assert "Strumenti tecnici e assistenza" in doc
    assert "si sceglie la **Durata**" in doc
    assert "llm_timeout" in doc and "180–300" in doc
    assert "GUIDA_RETE_CLASSE" not in doc
