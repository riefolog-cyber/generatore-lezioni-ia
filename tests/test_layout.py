# -*- coding: utf-8 -*-
"""Regressioni sulla riorganizzazione in cartelle: radice con solo AVVIA.bat."""
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def test_launcher_unico_alla_radice():
    """Nella radice non restano script Python: solo AVVIA.bat li richiama."""
    assert (BASE / "AVVIA.bat").is_file()
    assert not list(BASE.glob("*.py"))
    for cartella in ("src", "config", "docs", "tools", "tests"):
        assert (BASE / cartella).is_dir(), cartella
    assert (BASE / "config" / "config.example.json").is_file()
    assert (BASE / "docs" / "LEGGIMI.md").is_file()


def test_avvia_bat_punta_alle_nuove_cartelle():
    bat = (BASE / "AVVIA.bat").read_text(encoding="utf-8", errors="replace")
    assert 'cd /d "%~dp0"' in bat
    assert 'if not exist "src\\panel.py"' in bat
    assert "python src/panel.py" in bat
    assert "python src/app.py" in bat
    assert "-r config/requirements.txt -r config/requirements-extra.txt" in bat


def test_ci_usa_i_nuovi_percorsi():
    ci = (BASE / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    assert "permissions:\n  contents: read" in ci
    assert "timeout-minutes: 30" in ci
    assert "-r config/requirements.txt -r config/requirements-extra.txt -r config/requirements-dev.txt" in ci
    assert "python src/check_env.py --allow-no-llm" in ci
    assert "python -m pyflakes src tools tests" in ci
    assert "python -m ruff check --config config/ruff.toml ." in ci
    assert "python -m mypy --config-file config/mypy.ini ." in ci


def test_nessun_percorso_doppia_cartella():
    """Dopo la riorganizzazione nessun percorso poteva restare "config" /
    "config/..." o "src" / "src/..." (bug trovato in avvia.py)."""
    bad = ('config" / "config/', 'src" / "src/', 'docs" / "docs/',
           '"config/config/', '"src/src/', '"docs/docs/')
    for f in list((BASE / "src").glob("*.py")) + list((BASE / "tools").rglob("*.py")):
        src = f.read_text(encoding="utf-8")
        for b in bad:
            assert b not in src, f"{f}: trovato {b}"
