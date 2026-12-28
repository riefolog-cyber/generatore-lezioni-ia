# -*- coding: utf-8 -*-
"""Restyling 38: keyframe direzionali del player (c'erano solo nel JS),
titolo della scheda per slide, stampa completa (narrazione e tutti i tipi
di attività), dropzone accessibile con vero bottone Sfoglia, log che non
strappa lo scroll, hub con le più recenti in cima, docstring export_single.
"""
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")


# --------------------------------------------------------------- player
def test_keyframe_direzionali_esistono():
    assert "@keyframes slideInF" in PLAYER_CSS
    assert "@keyframes slideInB" in PLAYER_CSS
    # il JS li assegna davvero (prima puntava a keyframes inesistenti)
    assert "slideInF" in PLAYER_JS and "slideInB" in PLAYER_JS


def test_titolo_scheda_per_slide():
    assert "document.title = (i + 1) + '/' + slides.length" in PLAYER_JS


def test_stampa_include_tutti_i_blocchi():
    corpo = PLAYER_JS.split("function printLesson()")[1].split("const w = window.open")[0]
    for pezzo in ("b.match", "b.scenario", "b.errore", "b.workbook", "b.img",
                  "s.narration", "risposta corretta", "Correzione:"):
        assert pezzo in corpo, pezzo
    # i contenuti delle slide restano escapati anche nei rami nuovi
    assert "esc(pr.term" in corpo and "esc(b.errore.brano" in corpo


# --------------------------------------------------------------- pannello
def test_dropzone_senza_role_button_annidato():
    assert 'id="upzone" role="button"' not in PANEL_HTML
    assert 'id="btnBrowse"' in PANEL_HTML
    assert "_btnBrowse.onclick = () => upFile.click();" in PANEL_JS
    # niente piu' gestore tastiera sulla zona (ora c'e' un bottone vero)
    assert "upZone.addEventListener('keydown'" not in PANEL_JS


def test_log_rispetta_lo_scroll_del_lettore():
    assert "const vicino = el.scrollHeight - el.scrollTop - el.clientHeight < 48;" in PANEL_JS
    assert "if (vicino) el.scrollTop = el.scrollHeight;" in PANEL_JS


def test_picker_lezione_ripristina_il_focus():
    assert "_focusPrev = document.activeElement;" in PANEL_JS
    assert "if (_focusPrev && _focusPrev.focus) _focusPrev.focus();" in PANEL_JS


# --------------------------------------------------------------- hub
def test_hub_le_piu_recenti_in_cima(tmp_path, monkeypatch):
    import start_lesson
    dirs = []
    for nome, eta in (("Vecchia_lesson", 3000), ("Nuova_lesson", 10), ("Media_lesson", 1500)):
        d = tmp_path / nome
        d.mkdir()
        (d / "index.html").write_text("<html></html>", encoding="utf-8")
        (d / "lesson-data.js").write_text("//", encoding="utf-8")
        t = time.time() - eta
        (d / "index.html").touch()
        import os
        os.utime(d / "index.html", (t, t))
        dirs.append(d)
    monkeypatch.setattr(start_lesson, "list_lessons", lambda: list(dirs))
    html = start_lesson._hub_page()
    assert (html.index("Nuova_lesson") < html.index("Media_lesson")
            < html.index("Vecchia_lesson"))
    assert "Aggiornata il" in html


# --------------------------------------------------------------- export
def test_docstring_export_single_senza_audio_stantio():
    src = (BASE / "tools" / "export_single.py").read_text(encoding="utf-8")
    doc = src.split('"""')[1]
    assert "tracce audio incorporate in base64, se la lezione ne ha" not in doc
    assert "qualche MB" not in doc
    assert "data-URI" in doc
