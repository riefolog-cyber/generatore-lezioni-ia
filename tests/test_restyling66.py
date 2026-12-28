# -*- coding: utf-8 -*-
"""Giro 66: ripieghi :focus-visible (:focus su Safari < 15.4) e LEGGIMI allineato.

- Safari iOS < 15.4 non conosce :focus-visible: player, pannello e hub hanno
  ora un blocco `@supports not selector(:focus-visible)` che ridà l'anello di
  tastiera con :focus semplice. Nel pannello serviva di piu': li' i campi
  hanno `outline:none` su :focus, quindi la tastiera perdeva il punto.
- LEGGIMI riallineato: auto-aggiornamento all'avvio del player e degli HTML
  singoli, e via `cache_max_mb` (rimossa dal codice nel giro 60, era rimasta
  nella lista dei campi di config.json).
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_ripiego_focus_visible_player():
    parti = PLAYER_CSS.split("@supports not selector(:focus-visible)")
    assert len(parti) == 2, "manca il blocco di ripiego nel player"
    b = parti[1]
    assert "button:focus" in b and "outline: 2px solid var(--text);" in b


def test_ripiego_focus_visible_pannello():
    parti = PANEL_CSS.split("@supports not selector(:focus-visible)")
    assert len(parti) == 2, "manca il blocco di ripiego nel pannello"
    b = parti[1]
    assert "input:focus" in b and "outline: 2px solid var(--ink);" in b
    assert "#lanQr:focus, #focusQr:focus" in b


def test_ripiego_focus_visible_hub():
    parti = HUB_CSS.split("@supports not selector(:focus-visible)")
    assert len(parti) == 2, "manca il blocco di ripiego nell'hub"
    b = parti[1]
    assert ".card:focus" in b and "outline: 2px solid var(--ink);" in b


def test_leggimi_allineato_al_codice():
    assert "cache_max_mb" not in LEGGIMI
    assert "riallineamento parte da solo" in LEGGIMI
    assert ".player_update.json" in LEGGIMI
