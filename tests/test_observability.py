# -*- coding: utf-8 -*-
"""I fallimenti silenziosi critici devono lasciare una traccia diagnostica
senza esporre contenuti o dati sensibili."""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import panel  # noqa: E402


def test_history_append_errore_viene_loggato_senza_dati_sensibili(tmp_path, monkeypatch):
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "HISTORY_FILE", tmp_path / "history.json")

    def disco_pieno(*_a, **_k):
        raise OSError("disco pieno")

    monkeypatch.setattr(panel, "write_text_atomic", disco_pieno)
    panel._history_append("build", "materiale-riservato.docx", True, 1.0)
    out = (tmp_path / "logs" / "panel_errors.log").read_text(encoding="utf-8")
    assert "cronologia non salvata" in out
    assert "OSError" in out
    assert "materiale-riservato" not in out
