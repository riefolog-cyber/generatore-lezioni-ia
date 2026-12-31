# -*- coding: utf-8 -*-
"""Smoke test per check_env: non deve crashare (regressione CACHE_DIR)."""
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def test_check_env_allow_no_llm_runs():
    """check_env --allow-no-llm deve terminare senza NameError/traceback."""
    r = subprocess.run(
        [sys.executable, str(BASE / "src" / "check_env.py"), "--allow-no-llm"],
        cwd=str(BASE),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    out = (r.stdout or "") + (r.stderr or "")
    assert "Traceback" not in out, out[-2000:]
    assert "NameError" not in out, out[-2000:]
    assert r.returncode == 0, out[-2000:]
    assert "Controllo ambiente" in out
