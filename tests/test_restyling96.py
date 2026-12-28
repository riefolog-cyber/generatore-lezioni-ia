# -*- coding: utf-8 -*-
"""Giro 96: piano di studio personalizzato + performance appunti.

- nel pannello finale del player, "Piano di studio" calcola i prossimi passi
  dai dati reali (attività mancanti, slide da rivedere, appunti da scaricare)
  con pulsanti che portano direttamente all'azione;
- la scrittura degli appunti salva subito la nota locale ma rimanda di 350 ms
  il salvataggio dell'intera progressione (log + risultati + note), evitando
  una serializzazione a ogni tasto premuto.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_piano_di_studio_nel_pannello_finale():
    assert "function studyPlan()" in PLAYER_JS
    assert "wrap.appendChild(studyPlan());" in PLAYER_JS
    assert "box.id = 'studyplan';" in PLAYER_JS
    assert "🧭 Piano di studio" in PLAYER_JS
    assert "▶ Vai alla prima mancante" in PLAYER_JS
    assert "🎯 Ripassa ora" in PLAYER_JS
    assert "⬇ Scarica appunti" in PLAYER_JS
    assert "Percorso completo e nessuna slide da rivedere" in PLAYER_JS
    assert "run: () => go(mancanti[0])" in PLAYER_JS
    assert "run: () => goRipasso()" in PLAYER_JS
    assert "run: () => _scaricaAppunti()" in PLAYER_JS
    assert "Restyling 96" in LEGGIMI or "Giro 96" in LEGGIMI


def test_css_piano_di_studio_pulito():
    assert ".studyplan{" in PLAYER_CSS
    coda = PLAYER_CSS.split("piano di studio personalizzato", 1)[1]
    assert "color-mix" not in coda
    assert "@keyframes" not in coda and "animation" not in coda
    assert "--o-" not in coda
    assert coda.count("{") == coda.count("}")
    pref = coda.count("-webkit-backdrop-filter")
    non_pref = coda.count("backdrop-filter") - pref
    assert pref == non_pref


def test_salvataggio_appunti_non_serializza_a_ogni_tasto():
    assert "saveT = setTimeout(saveProg, 350);" in PLAYER_JS
    assert "clearTimeout(saveT);" in PLAYER_JS
    assert "salvaLocal(); saveProg();" not in PLAYER_JS
    # la pagina continua a salvare tutto prima di chiudersi
    assert "window.addEventListener('pagehide', saveProg);" in PLAYER_JS
    assert "window.addEventListener('beforeunload', saveProg);" in PLAYER_JS
