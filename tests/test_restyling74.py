# -*- coding: utf-8 -*-
"""Giro 74: review — selftest senza browser non esplode; history clear sotto lock.

- `tools/selftest.py`: `check_render` faceva `Path(CHROME).exists()` ma CHROME
  puo' essere None (nessun Chrome/Edge trovato): TypeError e selftest morto
  invece dell'avviso "Chrome non trovato: salto il test di rendering".
- `panel._history_clear` ora prende `_HISTORY_LOCK` come `_history_append`:
  un append in corso non puo' riscrivere la cronologia appena svuotata.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def test_selftest_senza_chrome_avvisa_non_crasha(monkeypatch):
    from tools import selftest
    monkeypatch.setattr(selftest, "CHROME", None)
    errs = []
    selftest.check_render(Path("."), 3, errs)   # prima: TypeError su Path(None)
    assert errs and "Chrome non trovato" in errs[0]
    # anche con un percorso che non esiste
    monkeypatch.setattr(selftest, "CHROME", "C:/non/esiste/chrome.exe")
    errs2 = []
    selftest.check_render(Path("."), 3, errs2)
    assert errs2 and "Chrome non trovato" in errs2[0]


def test_history_clear_sotto_lock():
    src = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
    blocco = src.split("def _history_clear")[1].split("\nclass ")[0]
    assert "with _HISTORY_LOCK:" in blocco
    assert "write_text_atomic(HISTORY_FILE" in blocco
