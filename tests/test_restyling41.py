# -*- coding: utf-8 -*-
"""Restyling 41: anti CSV-injection nel report di classe, restyling carta dei
report (classe e per-lezione) e del foglio di stampa del player, escaping
del titolo nell'h1 di stampa, trappola Tab su QR/picker, etichetta nome."""
import csv
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def _report(studente):
    return {"studente": studente, "lezione": "Prova_lesson", "punti": "8/10",
            "precisione": "80%", "errori": 2, "tempo_min": 12,
            "data": "2026-12-13",
            "risposte": [{"tipo": "quiz", "esito": True}, {"tipo": "quiz", "esito": False}]}


# --------------------------------------------------------------- CSV injection
def test_csv_neutralizza_le_formule(tmp_path):
    from tools import class_report
    out = tmp_path / "r.csv"
    class_report.build_csv([_report("=2+5+cmd"), _report("+Mario"), _report("Anna")], out)
    righe = list(csv.reader(out.open(encoding="utf-8-sig"), delimiter=";"))
    studenti = [r[1] for r in righe[1:4]]
    assert "'=2+5+cmd" in studenti
    assert "'+Mario" in studenti
    assert "Anna" in studenti


def test_csv_safe_solo_prefissi_pericolosi():
    from tools.class_report import _csv_safe
    assert _csv_safe("=x") == "'=x"
    assert _csv_safe("-x") == "'-x"
    assert _csv_safe("@x") == "'@x"
    assert _csv_safe("Mario") == "Mario"
    assert _csv_safe("") == ""
    assert _csv_safe(None) == ""


# --------------------------------------------------------------- report restyle
def test_report_classe_struttura_e_stile(tmp_path):
    from tools import class_report
    out = tmp_path / "rc.html"
    class_report.build_html([_report("Anna <b>"), _report("Mario")], out)
    html = out.read_text(encoding="utf-8")
    assert 'name="viewport"' in html
    assert "Report di classe — Prova_lesson" in html
    assert "Indice" in html and "Punti deboli della classe" in html
    assert "<thead>" in html and 'border="1"' not in html
    assert "Anna &lt;b&gt;" in html and "<b>" not in html.split("Anna")[1].split("<")[0]


def test_write_report_carta_e_viewport(tmp_path):
    from tools.common import write_report
    write_report(tmp_path, [], {"slide": 4, "quiz": 2})
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert 'name="viewport"' in html
    assert "VALIDAZIONE OK" in html
    assert 'border="1"' not in html
    assert "#e5566f" in html


# --------------------------------------------------------------- stampa player
def test_stampa_h1_escapato_e_in_livrea():
    corpo = PLAYER_JS.split("function printLesson()")[1].split("const _bPrnt")[0]
    assert "<h1>' + escTitle" in corpo
    assert "<h1>' + document.title" not in corpo
    assert "#e5566f" in corpo


def test_template_player_cfbox_e_nmbox(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova 41", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'aria-label="Nome per il report dei risultati"' in html


# --------------------------------------------------------------- pannello
def test_trappola_tab_su_qr_e_picker():
    assert "e.key === 'Tab' && !$('#qrOv').hidden" in PANEL_JS
    assert "$('#focusOv').addEventListener('keydown'" in PANEL_JS
    assert "getClientRects().length" in PANEL_JS
