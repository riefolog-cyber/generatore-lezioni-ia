# -*- coding: utf-8 -*-
"""Giro 83: review — cache del pannello sotto lock, ZIP più sicuro, copia link.

- pannello: lo snapshot di /api/state e la sua invalidazione condividono un
  lock; le whitelist restituiscono copie e l'hub non viene ricostruito due
  volte da richieste concorrenti;
- sicurezza: il server incluso nello ZIP controlla Host, manda CSP e le
  intestazioni di isolamento;
- follow-up: dalla lezione servita via HTTP il menu copia il link.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
ZIP_SRC = (BASE / "tools" / "export_zip.py").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_pannello_cache_sotto_lock():
    assert "_STATE_LOCK = threading.RLock()" in PANEL
    assert "with _STATE_LOCK:" in PANEL
    assert "with _LESSONS_CACHE_LOCK:\n        _bump_lessons_cache()\n        return set(" in PANEL
    assert "with _LESSONS_CACHE_LOCK:\n        _bump_lessons_cache()\n        if _lessons_cache[\"hub\"] is None:" in PANEL
    # l'invalidazione non può essere coperta da una build partita prima
    assert ("with _STATE_LOCK:\n        _STATE_CACHE.update(at=0.0, data=None)\n"
            "        _LESSON_INFO_CACHE.clear()") in PANEL


def test_avvia_qui_dello_zip_piu_sicuro():
    from tools import export_zip
    codice = export_zip.AVVIA_PY
    compile(codice, "avvia_qui.py", "exec")  # deve restare Python valido
    assert "def _host_ok(self):" in codice
    assert "def do_GET(self):" in codice and "def do_HEAD(self):" in codice
    assert "Content-Security-Policy" in codice
    assert "Referrer-Policy" in codice
    assert "Cross-Origin-Resource-Policy" in codice
    ns = {"__file__": str(BASE / "avvia_qui.py")}
    exec(compile(codice, "avvia_qui.py", "exec"), ns)
    cls = ns["_Silenzioso"]

    def host_ok(valore):
        o = object.__new__(cls)
        o.headers = {"Host": valore}
        return o._host_ok()

    assert host_ok("localhost:8341")
    assert host_ok("127.0.0.1:9000")
    assert host_ok("[::1]:8341")
    assert not host_ok("evil.example:8341")
    assert not host_ok("")


def test_followup_copia_link():
    assert 'id="btnCopyLink" hidden' in TEMPLATE
    assert "function copyLink()" in PLAYER_JS
    assert "navigator.clipboard.writeText(link)" in PLAYER_JS
    assert "document.execCommand('copy')" in PLAYER_JS
    assert "Copia link" in TEMPLATE


def test_leggimi_menziona_review_83():
    assert "Restyling 83" in LEGGIMI and "Copia link" in LEGGIMI
