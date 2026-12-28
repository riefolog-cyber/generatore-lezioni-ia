# -*- coding: utf-8 -*-
"""Smoke accessibilità/layout nel browser reale (Chrome/Edge headless).

Verifica su pannello e player, a larghezza desktop e mobile:
- lingua dichiarata (`<html lang>`);
- nessun overflow orizzontale;
- nomi accessibili su bottoni e campi visibili;
- nessun `id` duplicato;
- nel player, navigazione da tastiera con ArrowRight sulla mappa (`#dots`).

Non sostituisce una prova visiva manuale, ma blocca regressioni strutturali.
"""
import base64
import functools
import hashlib
import html as _html
import http.server
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

from tools.selftest import _find_chrome, chrome_args  # noqa: E402

CHROME = _find_chrome()
CI_BROWSER = os.environ.get("CI_BROWSER_REQUIRED") == "1"

PROBE = r"""
(function(){
  function vis(el){
    const cs=getComputedStyle(el), r=el.getBoundingClientRect();
    return cs.display!=='none' && cs.visibility!=='hidden' && r.width>0 && r.height>0;
  }
  function hasName(el){
    if((el.textContent||'').trim() || el.getAttribute('aria-label') || el.getAttribute('title')) return true;
    if(el.getAttribute('aria-labelledby')) return true;
    if(el.getAttribute('placeholder')) return true;
    if(el.closest('label')) return true;
    if(el.id && document.querySelector('label[for="'+CSS.escape(el.id)+'"]')) return true;
    return false;
  }
  window.addEventListener('load', ()=>setTimeout(()=>{
    const buttons=[...document.querySelectorAll('button')].filter(vis);
    const fields=[...document.querySelectorAll('input,select,textarea')]
      .filter(vis).filter(e=>e.type!=='hidden');
    const ids={}, dup=[];
    document.querySelectorAll('[id]').forEach(e=>{
      if(ids[e.id]) dup.push(e.id);
      ids[e.id]=1;
    });
    let keyNav=null;
    const dots=document.getElementById('dots');
    if(dots && dots.children.length>1){
      const before=[...dots.children].findIndex(d=>d.classList.contains('on'));
      const first=dots.children[Math.max(0,before)];
      first.focus();
      first.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}));
      const after=[...dots.children].findIndex(d=>d.classList.contains('on'));
      keyNav={before:before,after:after};
    }
    const de=document.documentElement;
    const out={lang:de.lang||'', overflow:de.scrollWidth>innerWidth+2,
      scrollW:de.scrollWidth, innerW:innerWidth,
      unnamedButtons:buttons.filter(e=>!hasName(e)).map(e=>e.id||e.className||e.tagName).slice(0,8),
      unnamedFields:fields.filter(e=>!hasName(e)).map(e=>e.id||e.name||e.type).slice(0,8),
      dupIds:dup.slice(0,8), buttonCount:buttons.length, fieldCount:fields.length,
      keyNav:keyNav};
    const pre=document.createElement('pre');
    pre.id='a11y-probe'; pre.textContent=JSON.stringify(out);
    document.body.appendChild(pre);
  }, 700));
})();"""


def _browser():
    if not CHROME and CI_BROWSER:
        pytest.fail("CI_BROWSER_REQUIRED=1 ma nessun Chrome/Edge trovato")
    if not CHROME:
        pytest.skip("Chrome/Edge non trovato")
    return CHROME


def _probe_hash():
    return "sha256-" + base64.b64encode(
        hashlib.sha256(PROBE.encode("utf-8")).digest()).decode("ascii")


def _serve(root, csp=None):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def end_headers(self):
            if csp and self.path.split("?")[0] == "/harness.html":
                self.send_header("Content-Security-Policy", csp)
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def log_message(self, *_a):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0),
                                            functools.partial(Handler, directory=str(root)))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def _dump(url, size):
    r = subprocess.run(chrome_args(6000, [f"--window-size={size}", "--dump-dom", url]),
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=60)
    m = re.search(r'<pre id="a11y-probe">(.*?)</pre>', r.stdout or "", re.S)
    assert m, "probe non trovata nel DOM: " + (r.stdout or "")[:300]
    return json.loads(_html.unescape(m.group(1)))


def _assert_common(out):
    assert out["lang"] == "it", out
    assert out["overflow"] is False, out
    assert out["scrollW"] <= out["innerW"] + 2, out
    assert out["unnamedButtons"] == [], out
    assert out["unnamedFields"] == [], out
    assert out["dupIds"] == [], out


@pytest.mark.parametrize("size", ("1280,900", "390,844"))
def test_pannello_accessibilita_e_layout(tmp_path, size):
    _browser()
    import panel_ui

    root = tmp_path / "panel"
    root.mkdir()
    csp = panel_ui.PANEL_CSP.replace(
        "script-src 'self' ", "script-src 'self' '" + _probe_hash() + "' ", 1)
    page = panel_ui.build_html().replace("</body>", "<script>" + PROBE + "</script></body>")
    (root / "harness.html").write_text(page, encoding="utf-8")
    for name in ("panel.css", "panel.js"):
        (root / name).write_bytes((Path(panel_ui.__file__).parent / name).read_bytes())
    (root / "index.html").write_text(page, encoding="utf-8")

    httpd = _serve(root, csp=csp)
    try:
        out = _dump(f"http://127.0.0.1:{httpd.server_address[1]}/harness.html", size)
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert out["buttonCount"] > 5, out
    _assert_common(out)


@pytest.mark.parametrize("size", ("1280,900", "390,844"))
def test_player_accessibilita_layout_e_tastiera(tmp_path, size):
    _browser()
    import player_template as pt

    root = tmp_path / "web"
    lez = root / "Prova_lesson"
    pt.write_player(lez, "Prova accessibilità", tema="dark")
    (lez / "lesson-data.js").write_text(
        "window.LESSON_DATA = " + json.dumps({
            "titolo": "Prova accessibilità",
            "slides": [
                {"title": "Copertina", "blocks": [{"h1": "Benvenuti"}], "narration": "Ciao."},
                {"title": "Seconda", "blocks": [{"p": "Testo di prova."}], "narration": "Avanti."},
            ], "profilo": {},
        }, ensure_ascii=False) + ";\n", encoding="utf-8")
    pt.bust_cache(lez)
    idx = (lez / "index.html").read_text(encoding="utf-8")
    (lez / "probe.html").write_text(
        idx.replace("</body>", "<script>" + PROBE + "</script></body>"), encoding="utf-8")

    httpd = _serve(root)
    try:
        out = _dump(f"http://127.0.0.1:{httpd.server_address[1]}/Prova_lesson/probe.html", size)
    finally:
        httpd.shutdown()
        httpd.server_close()
    _assert_common(out)
    assert out["keyNav"] == {"before": 0, "after": 1}, out
