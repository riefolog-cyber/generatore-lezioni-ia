# -*- coding: utf-8 -*-
"""Restyling 52: fallback offline del service worker (precedenza degli
operatori: CSS/JS non devono diventare index.html), activate che cancella
solo le cache della lezione corrente, tema sconosciuto normalizzato e
theme-color iniziale coerente col tema scelto.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

SW_OFFLINE_PROBE = r"""
if (typeof Response === 'undefined') { console.log('SKIP'); process.exit(2); }
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const handlers = {};
const css = new Response('/* CSS */', { status: 200 });
const index = new Response('<!-- INDEX -->', { status: 200 });
global.self = {
  addEventListener: (t, f) => { handlers[t] = f; },
  location: { origin: 'http://x' },
  skipWaiting() {},
  clients: { claim() {} },
};
global.fetch = () => Promise.reject(new Error('offline'));
global.caches = {
  open: async () => ({ addAll: async () => {}, put: async () => {} }),
  keys: async () => [],
  delete: async () => true,
  match: async (req) => {
    const url = typeof req === 'string' ? req : req.url;
    if (url.includes('index.html')) return index;
    if (url.includes('main.css')) return css;
    return null;
  },
};
vm.runInThisContext(src);
function chiama(url, mode) {
  const ev = {
    request: { method: 'GET', url, mode },
    respondWith(p) { this.response = p; },
  };
  handlers.fetch(ev);
  return ev.response;
}
Promise.all([
  chiama('http://x/les/main.css?v=abc', 'no-cors').then(r => r.text()),
  chiama('http://x/les/', 'navigate').then(r => r.text()),
]).then(([testo_css, testo_nav]) => {
  if (!testo_css.includes('CSS')) { console.log('ERRORE:CSS=' + testo_css); process.exit(1); }
  if (!testo_nav.includes('INDEX')) { console.log('ERRORE:NAV=' + testo_nav); process.exit(1); }
  console.log('OK:CSS-E-INDEX');
}).catch(e => { console.log('ERRORE:' + e.message); process.exit(1); });
"""

SW_ACTIVATE_PROBE = r"""
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const m = src.match(/const C="([^"]+)",P="([^"]+)",I="([^"]+)";/);
if (!m) { console.log('ERRORE:COSTANTI'); process.exit(1); }
const C = m[1], P = m[2], I = m[3];
const altra = 'aaaabbbb';
const keys = [
  C,
  P + 'ffffffff',
  'lesson-12345678-' + I,
  'lesson-' + altra + '-99999999',
  'lesson-99999999-' + altra,
  'unrelated-cache',
];
const deleted = [];
const handlers = {};
global.self = {
  addEventListener: (t, f) => { handlers[t] = f; },
  location: { origin: 'http://x' },
  skipWaiting() {},
  clients: { claim() {} },
};
global.caches = {
  keys: async () => keys,
  delete: async k => { deleted.push(k); return true; },
  open: async () => ({}),
  match: async () => undefined,
};
global.fetch = async () => { throw new Error('offline'); };
vm.runInThisContext(src);
const ev = { waitUntil(p) { this.p = p; } };
handlers.activate(ev);
Promise.resolve(ev.p).then(() => {
  const attese = [P + 'ffffffff', 'lesson-12345678-' + I].sort().join(',');
  const viste = deleted.slice().sort().join(',');
  if (viste !== attese) {
    console.log('ERRORE:CANCELLATE=' + viste);
    process.exit(1);
  }
  console.log('OK:SOLO-QUELLA-DELLA-LEZIONE');
}).catch(e => { console.log('ERRORE:' + e.message); process.exit(1); });
"""


def _lezione(tmp_path, tema="dark", titolo="Prova"):
    from player_template import write_player
    d = tmp_path / (titolo.replace(" ", "_") + "_lesson")
    write_player(d, titolo, tema)
    return d


def _node(tmp_path, nome, sorgente, sw):
    node = shutil.which("node")
    if not node:
        pytest.skip("node non disponibile")
    harness = tmp_path / nome
    harness.write_text(sorgente, encoding="utf-8")
    r = subprocess.run([node, str(harness), str(sw)], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=60)
    if r.returncode == 2:
        pytest.skip("node senza Response")
    assert r.returncode == 0, (r.stdout or "") + (r.stderr or "")
    return r.stdout


def test_offline_non_trasforma_gli_asset_in_index(tmp_path):
    d = _lezione(tmp_path)
    out = _node(tmp_path, "sw_offline.js", SW_OFFLINE_PROBE, d / "sw.js")
    assert "OK:CSS-E-INDEX" in out


def test_activate_cancella_solo_le_cache_della_lezione(tmp_path):
    d = _lezione(tmp_path)
    out = _node(tmp_path, "sw_activate.js", SW_ACTIVATE_PROBE, d / "sw.js")
    assert "OK:SOLO-QUELLA-DELLA-LEZIONE" in out


def test_tema_sconosciuto_normalizzato(tmp_path):
    d = _lezione(tmp_path, tema="arcobaleno")
    html = (d / "index.html").read_text(encoding="utf-8")
    assert 'data-theme="dark"' in html
    assert '<meta name="theme-color" content="#0b111d">' in html
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    assert man["theme_color"] == "#0b111d"


def test_theme_color_iniziale_coerente_col_tema_chiaro(tmp_path):
    d = _lezione(tmp_path, tema="light")
    html = (d / "index.html").read_text(encoding="utf-8")
    assert 'data-theme="light"' in html
    assert '<meta name="theme-color" content="#eef2fb">' in html
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    assert man["background_color"] == man["theme_color"] == "#eef2fb"


def test_link_nuova_scheda_del_pannello_con_noopener():
    src = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    righe = [r for r in src.splitlines() if 'target="_blank"' in r]
    assert righe, "attesi i link 'Apri' del pannello"
    assert all('rel="noopener"' in r for r in righe), righe
