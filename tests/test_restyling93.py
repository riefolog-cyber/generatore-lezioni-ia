# -*- coding: utf-8 -*-
"""Giro 93: review sicurezza/performance sul service worker.

Il service worker della lezione intercettava qualsiasi GET same-origin, non
solo i file della lezione: su un'origine condivisa col pannello poteva
cachare anche risposte API (/api/state) e, offline, servirle al posto di un
errore. Ora gestisce solo i percorsi sotto lo scope della lezione.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE))

SW_SCOPE_PROBE = r"""
if (typeof Response === 'undefined') { console.log('SKIP'); process.exit(2); }
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const handlers = {};
global.self = {
  addEventListener: (t, f) => { handlers[t] = f; },
  location: { origin: 'http://x', href: 'http://x/Lesson/sw.js' },
  skipWaiting() {},
  clients: { claim() {} },
};
global.fetch = async () => new Response('ok', { status: 200 });
global.caches = {
  open: async () => ({ addAll: async () => {}, put: async () => {} }),
  keys: async () => [],
  delete: async () => true,
  match: async () => undefined,
};
vm.runInThisContext(src);
function chiama(url) {
  const ev = {
    request: { method: 'GET', url, mode: 'cors' },
    respondWith(p) { this.response = p; },
  };
  handlers.fetch(ev);
  return !!ev.response;
}
const dentro = chiama('http://x/Lesson/main.css?v=abc');
const fuoriScope = chiama('http://x/api/state');
const altraLezione = chiama('http://x/Altra/main.css');
const crossOrigin = chiama('http://y/Lesson/main.css');
if (!dentro) { console.log('ERRORE:IN-SCOPE-NON-GESTITO'); process.exit(1); }
if (fuoriScope) { console.log('ERRORE:API-INTERCETTATA'); process.exit(1); }
if (altraLezione) { console.log('ERRORE:ALTRA-LEZIONE-INTERCETTATA'); process.exit(1); }
if (crossOrigin) { console.log('ERRORE:CROSS-ORIGIN-INTERCETTATO'); process.exit(1); }
console.log('OK:SOLO-SCOPE');
"""


def _lezione(tmp_path):
    from player_template import write_player
    d = tmp_path / "Prova_lesson"
    write_player(d, "Prova")
    return d


def test_sw_limita_la_cache_allo_scope_della_lezione(tmp_path):
    from player_template import SHELL_VERSION
    d = _lezione(tmp_path)
    sw = (d / "sw.js").read_text(encoding="utf-8")
    assert "const scope=new URL('./'" in sw
    assert "if(u.pathname.indexOf(scope)!==0) return;" in sw
    # la versione del guscio resta stabile: il cambio di template cambia gia'
    # l'impronta di rigenera_player e aggiorna tutte le lezioni esistenti
    assert 'SHELL_VERSION = "66"' in (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
    node = shutil.which("node")
    if not node:
        pytest.skip("node non disponibile")
    harness = tmp_path / "sw_scope_probe.js"
    harness.write_text(SW_SCOPE_PROBE, encoding="utf-8")
    r = subprocess.run([node, str(harness), str(d / "sw.js")],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60)
    if r.returncode == 2:
        pytest.skip("node senza Response")
    assert r.returncode == 0, (r.stdout or "") + (r.stderr or "")
    assert "OK:SOLO-SCOPE" in r.stdout
