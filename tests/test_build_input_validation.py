# -*- coding: utf-8 -*-
"""Regressione: input troppo corto va rifiutato prima di creare lock/file."""

import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE))


def test_build_from_text_rifiuta_testo_troppo_corto():
    import new_lesson

    with pytest.raises(ValueError, match="troppo breve"):
        new_lesson.build_from_text("   ciao   ", title="x")


def test_build_from_topic_rifiuta_descrizione_troppo_corta():
    import new_lesson

    with pytest.raises(ValueError, match="troppo breve"):
        new_lesson.build_from_topic(" breve ")
