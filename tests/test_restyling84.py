# -*- coding: utf-8 -*-
"""Giro 84: review — cache del pannello sotto lock, upload veri, ZIP più stretto.

- pannello: cache host e IP LAN protette da un lock (una sola ricostruzione
  alla volta); stato del job e log letti sotto lock;
- upload: i flag "replaced"/"copy" vengono da save_upload, non dal numero
  di file;
- hub: il lock sul foglio CSS e il nome lezione quotato in modo stretto;
- ZIP: anche avvia_qui.py rifiuta le POST (405) e non elenca le cartelle;
- follow-up: "Copia link" avvisa quando il link è localhost.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
START = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
ZIP_SRC = (BASE / "tools" / "export_zip.py").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_cache_host_e_lan_sotto_lock():
    assert "_HOSTS_LOCK = threading.Lock()" in PANEL
    assert "_LAN_LOCK = threading.Lock()" in PANEL
    assert "with _HOSTS_LOCK:" in PANEL
    assert "with _LAN_LOCK:" in PANEL
    # la cache viene riletta dentro il lock (doppio controllo)
    blocco = PANEL.split("with _HOSTS_LOCK:", 1)[1].split("return hosts", 1)[0]
    assert '_HOSTS_CACHE["hosts"]' in blocco
    blocco = PANEL.split("with _LAN_LOCK:", 1)[1].split("return ip", 1)[0]
    assert '_LAN_CACHE["ip"]' in blocco


def test_job_e_log_letti_sotto_lock():
    assert "with _JOBS.lock:\n            data[\"job_running\"] = bool(JOB[\"running\"])" in PANEL
    assert "with LOG_LOCK:\n            righe = list(LOG)[-500:]" in PANEL
    assert "with _JOBS.lock:\n            in_corso = bool(JOB[\"running\"])" in PANEL


def test_upload_restituisce_flag_veri():
    import panel
    src = PANEL
    assert "return final_name, replaced, copied" in src
    assert "nome, replaced, copied = self._save_uploaded_file(raw_name, data)" in src
    assert '"replaced": sostituiti, "copy": copie' in src
    assert "self._save_uploaded_file" in src
    assert hasattr(panel, "_state")


def test_hub_css_sotto_lock_e_quote_stretto():
    assert "_HUB_CSS_LOCK = threading.Lock()" in START
    assert "with _HUB_CSS_LOCK:" in START
    # quote stretto: il nome va codificato (ora dentro common.lesson_url)
    common_src = (BASE / "tools" / "common.py").read_text(encoding="utf-8")
    assert 'urllib.parse.quote(' in START or 'urllib.parse.quote(' in common_src
    assert 'safe=""' in START or 'safe=""' in common_src


def test_avvia_qui_rifiuta_post_e_elenchi():
    from tools import export_zip
    codice = export_zip.AVVIA_PY
    compile(codice, "avvia_qui.py", "exec")
    assert "def do_POST(self):" in codice
    assert "def list_directory(self, path):" in codice
    assert '405: "Metodo non consentito"' in codice
    ns = {"__file__": str(BASE / "avvia_qui.py")}
    exec(compile(codice, "avvia_qui.py", "exec"), ns)
    cls = ns["_Silenzioso"]
    assert hasattr(cls, "do_POST") and hasattr(cls, "list_directory")


def test_followup_copia_link_avvisa_localhost():
    assert "vale solo su questo PC" in PLAYER_JS
    assert "location.hostname" in PLAYER_JS
    assert "Link copiato negli appunti." in PLAYER_JS


def test_leggimi_menziona_review_84():
    assert "Restyling 84" in LEGGIMI
