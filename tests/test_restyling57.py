# -*- coding: utf-8 -*-
"""Giro 57: pulizia e follow-up.

- Titolo lezione in un unico punto (`common.lesson_titolo`): hub e
  rigenerazione non possono più divergere sugli slug.
- `rigenera_player` reimpagina anche i report scritti dalle versioni
  precedenti (HTML semplice) nello stile attuale, conservando voci e testi.
- Il menu del player esporta/importa la progressione in un file: dove il
  browser non conserva la memoria locale (anteprime allegato, webview
  effimere) è l'unico modo permanente di non perdere le risposte.
- Pulsanti-icona del pannello con aria-label esplicite.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import common  # noqa: E402
import player_template as pt  # noqa: E402


def _lesson_dir(tmp_path, titolo="Il Sistema Solare"):
    d = tmp_path / "Prova_lesson"
    d.mkdir()
    (d / "lesson-data.js").write_text(
        'window.LESSON_DATA = {"titolo": "%s", "slides": []};\n' % titolo,
        encoding="utf-8")
    return d


def test_titolo_condiviso_tra_hub_e_rigenera(tmp_path):
    import rigenera_player
    import start_lesson as sl
    d = _lesson_dir(tmp_path)
    assert common.lesson_titolo(d) == "Il Sistema Solare"
    assert sl._titolo_lezione(d) == "Il Sistema Solare"
    assert rigenera_player._titolo(d) == "Il Sistema Solare"


def test_titolo_ripiego_slug_leggibile(tmp_path):
    d = tmp_path / "IL_SISTEMA_SOLARE_lesson"
    d.mkdir()
    assert common.lesson_titolo(d) == "IL SISTEMA SOLARE"


OLD_REPORT = (
    "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
    "<title>Report</title></head><body>"
    "<h1>✓ Lezione pronta</h1><h2>Prova_lesson</h2>"
    "<table><tr><td>slide</td><td>23</td></tr>"
    "<tr><td>quiz</td><td>8</td></tr></table>"
    "<h3>Dettagli</h3><p>VALIDAZIONE OK — nessun errore.</p>"
    "<p>Rubrica Bloom — obiettivo «auto»: quiz 8, vf 2.</p>"
    "<p>Apri <a href=\"index.html\">index.html</a> per vedere la lezione.</p>"
    "</body></html>"
)


def test_restyle_report_vecchio(tmp_path):
    d = _lesson_dir(tmp_path)
    (d / "report.html").write_text(OLD_REPORT, encoding="utf-8")
    assert common.restyle_report(d) is True
    out = (d / "report.html").read_text(encoding="utf-8")
    assert "tablewrap" in out
    assert "slide" in out and "<b>23</b>" in out
    assert "Rubrica Bloom" in out
    assert "VALIDAZIONE OK" in out
    # gia' in livrea: la seconda passata non tocca nulla
    assert common.restyle_report(d) is False


def test_restyle_report_con_errori(tmp_path):
    d = _lesson_dir(tmp_path)
    (d / "report.html").write_text(
        OLD_REPORT.replace(
            "<p>VALIDAZIONE OK — nessun errore.</p>",
            "<ul><li>quiz senza risposta corretta (slide 3)</li></ul>"),
        encoding="utf-8")
    assert common.restyle_report(d) is True
    out = (d / "report.html").read_text(encoding="utf-8")
    assert "Generata con avvisi" in out
    assert "quiz senza risposta corretta (slide 3)" in out


def test_restyle_report_assente_o_illeggibile(tmp_path):
    assert common.restyle_report(tmp_path) is False
    d = _lesson_dir(tmp_path)
    (d / "report.html").write_text("<html><body>ciao</body></html>", encoding="utf-8")
    assert common.restyle_report(d) is False
    assert (d / "report.html").read_text(encoding="utf-8") == "<html><body>ciao</body></html>"


def test_menu_progressione_nel_player(tmp_path):
    pt.write_player(tmp_path, "Prova", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'id="btnProgExport"' in html
    assert 'id="btnProgImport"' in html
    assert 'id="progFile"' in html
    assert 'accept=".json,application/json"' in html


def test_mainjs_esporta_importa_progressione():
    js = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
    assert "function progPayload()" in js
    assert "downloadFile('progressione.json'" in js
    assert "File di progressione non valido per questa lezione." in js
    assert "p.fp !== _progFp()" in js


def test_pannello_pulsanti_icona_con_etichetta():
    js = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    for label in ("Duplica lezione", "Rinomina lezione",
                  "Archivia lezione", "Elimina lezione"):
        assert 'aria-label="%s"' % label in js, label
