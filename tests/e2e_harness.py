# -*- coding: utf-8 -*-
"""Harness condivisa per i test E2E browser (un solo flusso per i test
che montano il pannello in Chrome con uno script personalizzato).

Ogni test mantiene il proprio script JS e i propri mock API; questo modulo
fornisce solo la parte identica in tutti: browser skip/fail, costruzione
dell'HTML del pannello con lo script, la CSP aggiornata, il handler HTTP
con la risposta per `/__done` e l'avvio di Chrome headless.
"""
import base64
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

from tools.selftest import _find_chrome, chrome_args  # noqa: E402

CHROME = _find_chrome()
CI_BROWSER = os.environ.get("CI_BROWSER_REQUIRED") == "1"

# Minimo preludio JS condiviso da tutti gli script E2E: evita di ripetere in
# ogni file attesa, click, testo e invio del risultato al server di test.
_JS_PRELUDE = r"""
const _wait = (ms) => new Promise(r => setTimeout(r, ms));
const _click = (id) => { const el = document.getElementById(id);
  if (!el) throw new Error('elemento mancante: ' + id); el.click(); };
const _text = (id) => { const el = document.getElementById(id);
  return el ? el.textContent : ''; };
const _done = (obj) => fetch('/__done', {method: 'POST', body: JSON.stringify(obj)});
window.addEventListener('error', e => _done({error: String(e.message || e)}));
"""


def _full_script(script):
    return _JS_PRELUDE + "\n" + script


def browser_or_skip():
    if not CHROME and CI_BROWSER:
        pytest.fail("CI_BROWSER_REQUIRED=1 ma nessun Chrome/Edge trovato")
    if not CHROME:
        pytest.skip("Chrome/Edge non trovato")
    return CHROME


def harness_html(panel_ui, script):
    """Pannello completo + preludio condiviso + script personalizzato."""
    return panel_ui.build_html().replace(
        "</body>", "<script>" + _full_script(script) + "</script></body>")


def harness_csp(panel_ui, script):
    code = _full_script(script)
    hash_script = "sha256-" + base64.b64encode(hashlib.sha256(code.encode("utf-8")).digest()).decode("ascii")
    return panel_ui.PANEL_CSP.replace("script-src 'self' ", "script-src 'self' '" + hash_script + "' ", 1)


def install_harness_handler(H, harness_html, harness_csp, extra_get=None,
                            req_log=None, cache_control=False):
    """do_GET per /harness.html; ogni altra richiesta passa al comportamento di
    default, ma `extra_get(self)` può gestire una rotta specifica e restituire
    True se ha già risposto. Se `req_log` è una lista, registra le richieste."""
    def do_GET(self):
        if req_log is not None:
            req_log.append(("GET", self.path))
        p = urllib.parse.urlparse(self.path).path
        if p == "/harness.html":
            body = harness_html.encode("utf-8")
            self._csp_override = harness_csp
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            if cache_control:
                self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if extra_get is not None and extra_get(self):
            return
        return super(H, self).do_GET()

    H.do_GET = do_GET


def install_done_handler(H, done, extra_post=None, req_log=None):
    """do_POST per /__done (salva il payload nel dict) e log_message silenzioso.
    `extra_post(self)` puo' gestire una rotta POST specifica restituendo True."""
    def do_POST(self):
        if req_log is not None:
            req_log.append(("POST", self.path))
        p = urllib.parse.urlparse(self.path).path
        if p == "/__done":
            ln = int(self.headers.get("Content-Length") or 0)
            done.update(json.loads(self.rfile.read(ln).decode("utf-8")))
            body = b"{}"
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if extra_post is not None and extra_post(self):
            return
        return super(H, self).do_POST()

    def log_message(self, *a):
        pass

    H.do_POST = do_POST
    H.log_message = log_message
    if req_log is not None:
        def do_HEAD(self):
            req_log.append(("HEAD", self.path))
            return super(H, self).do_HEAD()
        H.do_HEAD = do_HEAD


def run_chrome(url, timeout_ms=20000, wait_s=15.0):
    """Lancia Chrome headless su url e attende il termine del processo."""
    proc = subprocess.Popen(
        chrome_args(timeout_ms, ["--window-size=1280,900", "--disable-gpu", url]),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    deadline = time.time() + wait_s
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    try:
        proc.terminate()
    except Exception:
        pass
    try:
        proc.wait(timeout=3)
    except Exception:
        pass
    return proc
