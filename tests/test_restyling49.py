# -*- coding: utf-8 -*-
"""Restyling 49: colori CLI di rigenera_player solo lato terminale (mai nel
log del pannello), Ctrl+Invio genera nella linguetta Argomento.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def _lezione(tmp_path):
    import player_template as pt
    d = tmp_path / "Prova_lesson"
    d.mkdir()
    pt.write_player(d, "Prova", tema="dark")
    (d / "lesson-data.js").write_text(
        'window.LESSON_DATA = {"titolo": "Prova", "slides": []};', encoding="utf-8")
    return d


def test_rigenera_colori_solo_se_richiesti(tmp_path):
    import rigenera_player as rp
    _lezione(tmp_path)
    righe_grezze, righe_colori = [], []
    _ok1, msg1 = rp.rigenera(base=tmp_path, log=righe_grezze.append)
    _ok2, msg2 = rp.rigenera(base=tmp_path, log=righe_colori.append, color=True)
    assert not any("\x1b[" in r for r in righe_grezze)
    assert any("\x1b[" in r for r in righe_colori)
    # il messaggio restituito resta pulito per il pannello
    assert "\x1b[" not in msg2


def test_rigenera_docstring_senza_audio():
    src = (BASE / "src" / "rigenera_player.py").read_text(encoding="utf-8")
    assert "senza toccare audio" not in src.split('"""')[1]


def test_ctrl_invio_genera_dalla_descrizione():
    blocco = PANEL_JS.split("_topicTa.addEventListener('keydown'")[1].split("});")[0]
    assert "e.key === 'Enter' && (e.ctrlKey || e.metaKey)" in blocco
    assert "btnTopic" in blocco
