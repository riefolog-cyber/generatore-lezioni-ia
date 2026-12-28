# -*- coding: utf-8 -*-
"""Giro 72: smoke test end-to-end di `panel.main()` + avvio senza browser.

- Nuova variabile `LEZIONI_NO_BROWSER=1`: pannello e hub partono senza aprire
  il browser (servizi, avvio automatico, test). Prima `webbrowser.open`
  scattava sempre.
- `tests/test_restyling72.py` avvia davvero `panel.py --port <libera>` in una
  copia minima del progetto (cartella temporanea, nessuna lezione) con
  `LEZIONI_NO_BROWSER=1` e `LLM_URL` su un host non locale (cosi' non prova ad
  avviare 9router): wait fino al 200 su `/`, controlla la pagina e la CSP a
  hash nel documento, poi `/api/state` risponde JSON. Copre in un colpo
  `panel.main()`, `ensure_updated` all'avvio, il server e le intestazioni.
"""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def _porta_libera():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _copia_minima(dst):
    shutil.copy2(BASE / "AVVIA.bat", dst / "AVVIA.bat")
    (dst / "src").mkdir(exist_ok=True)
    for p in (BASE / "src").glob("*.py"):
        if p.name in ("app.py", "avvia.py", "check_env.py"):
            continue
        shutil.copy2(p, dst / "src" / p.name)
    for cartella in ("tools", "config", "docs"):
        shutil.copytree(BASE / cartella, dst / cartella,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def _attendi_http(port, timeout=25.0):
    scadenza = time.time() + timeout
    ultimo = None
    while time.time() < scadenza:
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            c.request("GET", "/", headers={"Host": f"127.0.0.1:{port}"})
            r = c.getresponse()
            body = r.read()
            csp = r.getheader("Content-Security-Policy") or ""
            c.close()
            return r.status, body, csp
        except Exception as e:  # noqa: BLE001
            ultimo = e
            time.sleep(0.3)
    raise AssertionError(f"il pannello non ha risposto entro {timeout}s: {ultimo}")


def test_avvio_pannello_senza_browser_e_csp(tmp_path):
    _copia_minima(tmp_path)
    port = _porta_libera()
    env = dict(os.environ)
    env["LEZIONI_NO_BROWSER"] = "1"
    env["LLM_URL"] = "http://192.0.2.1:9/v1"   # host non locale: niente 9router
    env.pop("LEZIONI_LAN", None)
    proc = subprocess.Popen([sys.executable, "src/panel.py", "--port", str(port)],
                            cwd=str(tmp_path), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        status, body, csp = _attendi_http(port)
        assert status == 200
        testo = body.decode("utf-8", "replace")
        assert "Generatore lezioni" in testo
        assert "sha256-" in csp and "unsafe-inline" not in csp
        # le API rispondono JSON (loopback)
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/api/state", headers={"Host": f"127.0.0.1:{port}"})
        r = c.getresponse()
        dato = json.loads(r.read())
        c.close()
        assert r.status == 200 and "lessons" in dato
        # l'avvio automatico ha lasciato la sua impronta, nessuna lezione da fare
        assert (tmp_path / "stato" / ".player_update.json").is_file()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_guardia_no_browser_negli_entrypoint():
    for nome in ("panel.py", "start_lesson.py"):
        src = (BASE / "src" / nome).read_text(encoding="utf-8")
        assert 'os.environ.get("LEZIONI_NO_BROWSER") != "1"' in src, nome


def test_have_non_importa_le_librerie():
    """`have("docx")` usava __import__: eseguiva python-docx (~0,4 s) solo per
    sapere se c'e'. Ora usa find_spec (come _deps)."""
    for nome in ("panel.py", "avvia.py"):
        src = (BASE / "src" / nome).read_text(encoding="utf-8")
        assert "__import__(m)" not in src and "__import__(module)" not in src, nome
        assert "find_spec" in src, nome
