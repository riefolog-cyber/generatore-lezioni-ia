# -*- coding: utf-8 -*-
"""Giro 90: restyling "Grafite" + review e follow-up.

- layer 90 sui quattro fogli: scheda tecnica piatta, angoli netti, filetti
  d'accento, etichette monospaziali, nessuna ombra;
- review: shared_lesson scrive con write_text_atomic (niente .tmp fisso),
  valida i percorsi risolti dentro BASE; lesson_admin usa lo stesso helper
  atomico per index.html;
- follow-up: "Copia testo slide" nel menu del player con fallback condiviso.
"""
import sys
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT_CSS = (BASE / "tools" / "report_style.py").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK = "restyling 90 — Grafite"


def _layer(testo):
    return testo.split(MARK, 1)[1]


# ------------------------------------------------------------------ grafica
def test_grafite_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK in testo
    assert "Restyling 90" in LEGGIMI and "Grafite" in LEGGIMI


def test_layer_90_pulito_e_stampabile():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _layer(testo)
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        pref = coda.count("-webkit-backdrop-filter")
        non_pref = coda.count("backdrop-filter") - pref
        assert pref == non_pref, (pref, non_pref)


def test_grafite_ha_una_identita_propria():
    player = _layer(PLAYER_CSS)
    panel = _layer(PANEL_CSS)
    hub = _layer(HUB_CSS)
    report = _layer(REPORT_CSS)
    for coda in (player, panel, hub, report):
        assert "repeating-linear-gradient" in coda
        assert "box-shadow:none" in coda
        assert "border-radius:2px" in coda or "border-radius:3px" in coda
    assert "border-top:3px solid var(--accent)" in player
    assert "font-family:var(--font-mono)" in player
    assert "text-transform:uppercase" in player
    assert "font-family:var(--font-mono)" in panel
    assert "border-left:4px solid var(--accent)" in panel
    assert "border-left:3px solid var(--accent)" in hub
    assert "text-transform:uppercase" in report


# ------------------------------------------------------------------- review
def test_shared_lesson_scrive_atomico(tmp_path):
    from tools import shared_lesson

    src = (BASE / "tools" / "shared_lesson.py").read_text(encoding="utf-8")
    assert "write_text_atomic(p, json.dumps(stato, ensure_ascii=False))" in src
    assert ".with_suffix(\".tmp\")" not in src
    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("x", encoding="utf-8")
    errori = []

    def scrivi(n):
        try:
            shared_lesson.set_shared(tmp_path, "Prova_lesson" if n % 2 else "")
        except Exception as e:  # pragma: no cover
            errori.append(e)

    fili = [threading.Thread(target=scrivi, args=(n,)) for n in range(12)]
    for t in fili:
        t.start()
    for t in fili:
        t.join()
    assert not errori
    assert not list(tmp_path.glob("*.tmp"))
    if (tmp_path / "lezione_in_classe.json").exists():
        import json
        json.loads((tmp_path / "lezione_in_classe.json").read_text(encoding="utf-8"))


def test_shared_lesson_rifiuta_percorsi_strani(tmp_path):
    from tools import shared_lesson

    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("x", encoding="utf-8")
    assert shared_lesson._nome_valido(tmp_path, "Prova_lesson")
    assert not shared_lesson._nome_valido(tmp_path, "../Prova_lesson")
    assert not shared_lesson._nome_valido(tmp_path, "sub/Prova_lesson")
    assert not shared_lesson._nome_valido(tmp_path, "x\x00y")
    assert not shared_lesson._nome_valido(tmp_path, "")


def test_lesson_admin_indice_atomico():
    src = (BASE / "tools" / "lesson_admin.py").read_text(encoding="utf-8")
    assert "write_text_atomic(index, text.replace(old, new, 1))" in src
    assert 'with_suffix(".html.tmp")' not in src


# ---------------------------------------------------------------- follow-up
def test_copia_testo_slide():
    assert 'id="btnCopySlide"' in TEMPLATE
    assert "Copia testo slide" in TEMPLATE
    assert "function _copyFallback(text, onOk)" in PLAYER_JS
    assert "function copySlideText()" in PLAYER_JS
    assert "navigator.clipboard.writeText(text)" in PLAYER_JS
    assert "Testo della slide copiato negli appunti." in PLAYER_JS
    # il comportamento preesistente di Copia link resta invariato
    assert "navigator.clipboard.writeText(link)" in PLAYER_JS
    assert "document.execCommand('copy')" in PLAYER_JS
