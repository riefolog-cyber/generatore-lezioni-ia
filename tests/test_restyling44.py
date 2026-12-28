# -*- coding: utf-8 -*-
"""Restyling 44: titoli veri delle lezioni nell'hub (da lesson-data.js con
ripiego sullo slug), validazione IP rigorosa in impostazioni/diagnostica,
docstring classifica senza rinvii a un pannello che non la usa piu'.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def _lezione(tmp_path, nome, titolo=None):
    d = tmp_path / nome
    d.mkdir()
    (d / "index.html").write_text("<html></html>", encoding="utf-8")
    if titolo is not None:
        import json
        (d / "lesson-data.js").write_text(
            "window.LESSON_DATA = " + json.dumps({"titolo": titolo, "slides": []}) + ";",
            encoding="utf-8")
    return d


def test_hub_mostra_i_titoli_veri(tmp_path, monkeypatch):
    import start_lesson
    dirs = [_lezione(tmp_path, "IL_SISTEMA_SOLARE_lesson", "Il sistema solare"),
            _lezione(tmp_path, "SENZA_DATi_lesson", None)]
    monkeypatch.setattr(start_lesson, "list_lessons", lambda: list(dirs))
    html = start_lesson._hub_page()
    assert "Il sistema solare" in html
    assert "IL_SISTEMA_SOLARE_lesson" not in html.split('class="nm"')[1].split("<")[0]


def test_hub_escapa_i_titoli(tmp_path, monkeypatch):
    import start_lesson
    dirs = [_lezione(tmp_path, "Pericolosa_lesson", "<b>evil</b>")]
    monkeypatch.setattr(start_lesson, "list_lessons", lambda: list(dirs))
    html = start_lesson._hub_page()
    assert "&lt;b&gt;evil&lt;/b&gt;" in html
    assert "<b>evil</b>" not in html


def test_titolo_lezione_ripiega_sullo_slug(tmp_path):
    import start_lesson
    d = _lezione(tmp_path, "La_storia_di_Roma_lesson", None)
    assert start_lesson._titolo_lezione(d) == "La storia di Roma"
    d2 = _lezione(tmp_path, "Rotta_lesson", "   ")
    assert start_lesson._titolo_lezione(d2) == "Rotta"


def test_ip_settings_rigoroso():
    import pytest
    from tools.panel_settings import _validate
    assert _validate("lan_ip_fisso", "192.168.1.2") == "192.168.1.2"
    assert _validate("lan_ip_fisso", "") == ""
    with pytest.raises(ValueError):
        _validate("lan_ip_fisso", "192.168.1.999")
    with pytest.raises(ValueError):
        _validate("lan_ip_fisso", "non-un-ip")
    with pytest.raises(ValueError):
        _validate("lan_ip_fisso", "192.168.1")


def test_netdiag_usa_ipaddress():
    src = (BASE / "tools" / "netdiag.py").read_text(encoding="utf-8")
    assert "IPv4Address" in src


def test_classifica_docstring_senza_pannello():
    src = (BASE / "tools" / "classifica_score.py").read_text(encoding="utf-8")
    assert "riusabile dal pannello" not in src
