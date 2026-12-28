# -*- coding: utf-8 -*-
"""Test E2E nel browser reale (Chrome/Edge headless).

1. Import ZIP dal pannello: carica l'HTML reale del pannello, seleziona il file
   con DataTransfer sul vero input #importZipFile, aspetta il messaggio di
   esito e verifica che la lezione sia stata scritta su disco.
2. Layout responsive: misura scrollWidth/innerWidth del player a 390 e 820 px.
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
import urllib.parse
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

from tools.selftest import _find_chrome, chrome_args  # noqa: E402

CHROME = _find_chrome()
CI_BROWSER = os.environ.get("CI_BROWSER_REQUIRED") == "1"


def _browser():
    if not CHROME and CI_BROWSER:
        pytest.fail("CI_BROWSER_REQUIRED=1 ma nessun Chrome/Edge trovato")
    if not CHROME:
        pytest.skip("Chrome/Edge non trovato")
    return CHROME


def _zip_lezione(tmp_path):
    from tools import export_zip
    import player_template as pt

    base = tmp_path / "sorgente"
    lez = base / "Prova_lesson"
    pt.write_player(lez, "Lezione di prova E2E", tema="dark")
    (lez / "lesson-data.js").write_text(
        "window.LESSON_DATA = " + json.dumps({
            "titolo": "Lezione di prova E2E",
            "slides": [{"title": "Apertura", "blocks": [{"h1": "Ciao"}],
                        "narration": "Ciao"}],
            "profilo": {},
        }, ensure_ascii=False) + ";\n", encoding="utf-8")
    pt.bust_cache(lez)
    return export_zip.zip_bytes("Prova_lesson", base=base)


def test_e2e_import_zip_dal_pannello_nel_browser(tmp_path, monkeypatch):
    _browser()
    import panel
    import panel_ui

    base = tmp_path / "base"
    base.mkdir()
    zip_bytes = _zip_lezione(tmp_path)
    b64 = base64.b64encode(zip_bytes).decode("ascii")

    script = """(function(){
  const B64 = %s;
  function decode(){const bin=atob(B64);const u=new Uint8Array(bin.length);
    for(let i=0;i<bin.length;i++)u[i]=bin.charCodeAt(i);return u;}
  function report(obj){let pre=document.getElementById('e2e-result');
    if(!pre){pre=document.createElement('pre');pre.id='e2e-result';document.body.appendChild(pre);}
    pre.textContent=JSON.stringify(obj);}
  window.addEventListener('load',()=>{
    let tentativi=0;
    const t=setInterval(()=>{
      const inp=document.getElementById('importZipFile');
      const btn=document.getElementById('btnImportZip');
      if(!inp||!btn){if(++tentativi>80){clearInterval(t);report({ok:false,why:'controlli assenti'});}return;}
      clearInterval(t);
      try{
        const file=new File([decode()],'Prova_lesson_export.zip',{type:'application/zip'});
        const dt=new DataTransfer();dt.items.add(file);
        inp.files=dt.files;
        inp.dispatchEvent(new Event('change',{bubbles:true}));
      }catch(e){report({ok:false,why:String(e)});return;}
      let giri=0;
      const w=setInterval(()=>{
        const msg=document.getElementById('importMsg');
        const txt=(msg&&!msg.hidden)?msg.textContent:'';
        if(txt.startsWith('✔')||txt.startsWith('✗')){
          clearInterval(w);
          const rows=[...document.querySelectorAll('#lessons .row')].map(r=>r.textContent.trim());
          report({ok:txt.startsWith('✔'),msg:txt,rows:rows.length,
                  hasLesson:rows.some(x=>x.includes('Lezione di prova E2E')),
                  cls:msg.className});
        }else if(++giri>250){clearInterval(w);report({ok:false,why:'timeout',msg:txt});}
      },100);
    },100);
  });
})();""" % json.dumps(b64)
    harness_html = panel_ui.build_html().replace(
        "</body>", "<script>" + script + "</script></body>")
    hash_script = "sha256-" + base64.b64encode(
        hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
    harness_csp = panel_ui.PANEL_CSP.replace(
        "script-src 'self' ", "script-src 'self' '" + hash_script + "' ", 1)

    class HarnessHandler(panel.PanelHandler):
        def do_GET(self):
            if urllib.parse.urlparse(self.path).path == "/harness.html":
                body = harness_html.encode("utf-8")
                self._csp_override = harness_csp
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            return super().do_GET()

    monkeypatch.setattr(panel, "BASE", base)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names",
                        lambda: {p.name for p in base.glob("*_lesson")})
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())
    panel._invalidate_lessons_cache()
    handler = functools.partial(HarnessHandler, directory=str(base))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    monkeypatch.setattr(panel, "RUNTIME_PORT", port)
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        r = subprocess.run(
            chrome_args(15000, ["--window-size=1280,900", "--dump-dom",
                                f"http://127.0.0.1:{port}/harness.html"]),
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=90)
    finally:
        httpd.shutdown()
        httpd.server_close()
    dom = r.stdout or ""
    m = re.search(r'<pre id="e2e-result">(.*?)</pre>', dom, re.S)
    assert m, "nessun esito E2E nel DOM: " + dom[:300]
    esito = json.loads(_html.unescape(m.group(1)))
    assert esito.get("ok"), esito
    assert "Lezione di prova E2E" in esito.get("msg", "")
    assert (base / "Lezione_di_prova_E2E_lesson" / "index.html").is_file()
    assert (base / "Lezione_di_prova_E2E_lesson" / "lesson-data.js").is_file()


def test_player_senza_overflow_mobile_e_tablet(tmp_path):
    _browser()
    import player_template as pt
    import start_lesson

    root = tmp_path / "web"
    lez = root / "Prova_lesson"
    pt.write_player(lez, "Prova layout", tema="dark")
    (lez / "lesson-data.js").write_text(
        "window.LESSON_DATA = " + json.dumps({
            "titolo": "Prova layout",
            "slides": [
                {"title": "Copertina", "blocks": [{"h1": "Titolo lungo di prova per il layout"}],
                 "narration": "Copertina."},
                {"title": "Contenuto", "blocks": [
                    {"callout": "Modulo 1"},
                    {"h1": "Contenuto"},
                    {"p": "Testo di prova. " * 30}], "narration": "Testo."},
            ], "profilo": {},
        }, ensure_ascii=False) + ";\n", encoding="utf-8")
    pt.bust_cache(lez)
    idx = (lez / "index.html").read_text(encoding="utf-8")
    probe = """<pre id="__probe">pending</pre>
<script>
window.addEventListener('load', () => setTimeout(() => {
  const de = document.documentElement;
  const over = [...document.querySelectorAll('body *')].filter(el => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return cs.display !== 'none' && r.width > 0 && (r.right > innerWidth + 2 || r.left < -2);
  }).slice(0, 5).map(el => el.id ? '#' + el.id : el.tagName.toLowerCase());
  document.getElementById('__probe').textContent = JSON.stringify({
    innerW: innerWidth, scrollW: de.scrollWidth, overflow: de.scrollWidth > innerWidth + 2, over});
}, 900));
</script>"""
    (lez / "probe.html").write_text(idx.replace("</body>", probe + "\n</body>"), encoding="utf-8")

    handler = functools.partial(start_lesson._RangeHandler, directory=str(root))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    esiti = {}
    try:
        for nome, size in (("mobile", "390,844"), ("tablet", "820,1180")):
            r = subprocess.run(
                chrome_args(4500, [f"--window-size={size}", "--dump-dom",
                                   f"http://127.0.0.1:{port}/Prova_lesson/probe.html?x={nome}#slide=2"]),
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=60)
            m = re.search(r'<pre id="__probe">(.*?)</pre>', r.stdout or "", re.S)
            assert m, f"{nome}: probe non trovata"
            esiti[nome] = json.loads(_html.unescape(m.group(1)))
    finally:
        httpd.shutdown()
        httpd.server_close()
    for nome, esito in esiti.items():
        assert esito["overflow"] is False, (nome, esito)
        assert esito["over"] == [], (nome, esito)
        assert esito["scrollW"] <= esito["innerW"] + 2, (nome, esito)
