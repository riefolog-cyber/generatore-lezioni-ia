# -*- coding: utf-8 -*-
"""Restyling 45: celle per-slide dell'export player sanificate come le
risposte (csvCell), starter ZIP con 404 in livrea e header di sicurezza,
LEGGIMI.txt dello ZIP aggiornato alla versione senza voce, font mono nel
log della GUI tkinter.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")


def test_per_slide_csv_usa_csvcell():
    corpo = PLAYER_JS.split("function perSlideCsv(R)")[1].split("function exportReport")[0]
    assert "csvCell(R.studente)" in corpo
    assert "csvCell(p2.slide" in corpo
    assert "csvCell('punti')" in corpo


def test_starter_zip_compila_e_in_livrea():
    from tools import export_zip
    compile(export_zip.AVVIA_PY, "avvia_qui.py", "exec")  # deve essere Python valido
    assert "def send_error" in export_zip.AVVIA_PY
    assert "X-Content-Type-Options" in export_zip.AVVIA_PY
    assert "Pagina non trovata" in export_zip.AVVIA_PY
    assert "isatty()" in export_zip.AVVIA_PY  # colori solo su tty


def test_leggimi_zip_senza_promesse_audio():
    from tools import export_zip
    txt = export_zip.LEGGIMI.format(name="Prova_lesson")
    assert "audio sincronizzato" not in txt
    assert "R riascolta" not in txt
    assert "ogni passaggio" not in txt
    assert "Spiegazione scritta" in txt
    assert "tasto O" in txt


def test_lesson_admin_docstring_senza_classifica():
    src = (BASE / "tools" / "lesson_admin.py").read_text(encoding="utf-8")
    assert "per inviare la classifica" not in src


def test_gui_log_font_mono():
    import tkinter as tk
    try:
        root = tk.Tk()
    except tk.TclError:
        import pytest
        pytest.skip("display non disponibile")
    try:
        import app as gui
        finestra = gui.App(root)
        assert "consolas" in str(finestra.out.cget("font")).lower()
    finally:
        root.destroy()
