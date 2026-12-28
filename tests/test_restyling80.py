# -*- coding: utf-8 -*-
"""Giro 80: iPhone — arrivati alla fine della lezione non si andava avanti
e il riepilogo non si vedeva.

Cause e correzioni:
- su iPhone lo scorrimento interno di #stage (flex + height:100%) si fermava
  prima del riepilogo e "Vedi risultati" sembrava morto. Sul telefono ora
  scorre la pagina intera (height:auto, #stage senza ritaglio, barra sticky)
  e Desktop resta col suo scorrimento interno;
- il JS di "Vedi risultati" cercava solo #stage e usava lo scorrimento fluido
  (che Safari iOS su un contenitore annidato ignora o interrompe): ora sceglie
  il contenitore che scorre davvero, sul tattile salta subito e ha una rete di
  sicurezza con scrollIntoView senza "smooth";
- lo swipe verso sinistra sull'ultima slide fa la stessa cosa del pulsante
  (prima non faceva nulla).
"""
import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
CHROME = __import__("tools.selftest", fromlist=["_find_chrome"])._find_chrome()
CI_BROWSER = os.environ.get("CI_BROWSER_REQUIRED") == "1"
MARK = "iPhone fine lezione"


def _layer(css, mark=MARK):
    assert mark in css
    parte = css.split(mark, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return re.sub(r"/\*.*?\*/", "", parte, flags=re.S)


def test_layer_mobile_scorre_la_pagina():
    coda = _layer(PLAYER_CSS)
    assert coda.count("{") == coda.count("}")
    assert "@media (max-width:760px), (hover:none) and (pointer:coarse)" in coda
    assert "html{height:auto}" in coda
    assert "body{height:auto;overflow-x:hidden;overflow-x:clip}" in coda
    assert "main{display:block;flex:1 0 auto;min-height:0}" in coda
    assert "#stage{display:block;overflow:visible;padding:14px 22px 20px}" in coda
    assert "#stage #slide{margin:0 auto}" in coda
    assert "nav{position:sticky;bottom:0;z-index:10}" in coda
    assert "color-mix" not in coda
    assert "@keyframes" not in coda and "animation" not in coda


def test_js_sceglie_il_contenitore_e_ha_la_rete_di_sicurezza():
    assert "function vaiAlRiepilogo()" in PLAYER_JS
    assert "const usaStage = !!(stage && stage.scrollHeight > stage.clientHeight + 4);" in PLAYER_JS
    assert "window.scrollTo(0, top)" in PLAYER_JS
    assert "matchMedia('(pointer: coarse)')" in PLAYER_JS
    assert "fin.scrollIntoView();" in PLAYER_JS
    # contratti dei giri scorsi (test_restyling63) ancora rispettati
    assert "stage.scrollTo({ top: top, behavior: REDUCED_MOTION ? 'auto' : 'smooth' })" in PLAYER_JS
    assert "stage.scrollTop = top" in PLAYER_JS
    assert "const f = document.querySelector('#slide .fin')" not in PLAYER_JS


def test_pulsante_e_swipe_usano_la_stessa_azione():
    assert "function vaiAvanti()" in PLAYER_JS
    assert "else vaiAlRiepilogo();" in PLAYER_JS
    assert "if (_bNext) _bNext.onclick = vaiAvanti;" in PLAYER_JS
    assert "if (dx < 0) { vaiAvanti(); }" in PLAYER_JS
    assert "_bNext.onclick = () =>" not in PLAYER_JS


# ------------------------------------------------ prova vera in Chrome mobile
PROBE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{margin:0}iframe{width:390px;height:760px;border:0}
</style></head><body><iframe id="f" src="/index.html"></iframe><pre id="out"></pre>
<script>
window.addEventListener('load', function(){
  var f = document.getElementById('f');
  function wait(ms){ return new Promise(function(r){ setTimeout(r, ms); }); }
  (async function(){
    var esito = {};
    try {
      await wait(1400);
      var w = f.contentWindow, d = f.contentDocument;
      var dots = d.querySelectorAll('#dots button');
      esito.n = dots.length;
      dots[dots.length - 1].click();
      await wait(400);
      var st = d.getElementById('stage');
      esito.stage_overflow_visibile = st.scrollHeight > st.clientHeight + 4;
      esito.stage_overflow_y = w.getComputedStyle(st).overflowY;
      esito.nav_position = w.getComputedStyle(d.querySelector('nav')).position;
      esito.fin_prima = !!d.querySelector('#slide .fin');
      d.getElementById('btnNext').click();
      await wait(1300);
      var sc = d.scrollingElement || d.documentElement;
      esito.win_scroll = Math.round(w.pageYOffset || sc.scrollTop || 0);
      var fin = d.querySelector('#slide .fin');
      if (fin) {
        var r = fin.getBoundingClientRect();
        esito.fin_top = Math.round(r.top);
        esito.fin_visibile = r.top >= -5 && r.top < w.innerHeight - 40;
      }
    } catch (e) { esito.errore = String(e && e.message || e); }
    document.getElementById('out').textContent = JSON.stringify(esito);
  })();
});
</script></body></html>"""


class _Handler(http.server.SimpleHTTPRequestHandler):
    probe = PROBE

    def log_message(self, *a):
        pass

    def do_GET(self):
        if urllib.parse.urlparse(self.path).path == "/__probe.html":
            body = self.probe.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()


def test_mobile_ultima_slide_vede_il_riepilogo():
    if not CHROME:
        if CI_BROWSER:
            pytest.fail("CI_BROWSER_REQUIRED=1 ma nessun Chrome/Edge trovato")
        pytest.skip("Chrome/Edge non trovato")
    import player_template as pt
    from tools.selftest import chrome_args, cleanup_chrome_profile

    tmp = Path(tempfile.mkdtemp())
    try:
        pt.write_player(tmp, "Prova Fine", tema="dark")
        (tmp / "lesson-data.js").write_text(
            "window.LESSON_DATA = " + json.dumps({
                "titolo": "Prova Fine", "profilo": {},
                "slides": [
                    {"title": "Apertura", "blocks": [{"h1": "Ciao"}]},
                    {"title": "Quiz", "blocks": [{"quiz": {
                        "q": "Quanto fa 2+2?", "opts": [
                            {"t": "4", "ok": True}, {"t": "5", "ok": False}]}}]},
                    {"title": "Conclusione", "blocks":
                        [{"h1": "Fine"}, {"p": "Grazie per aver partecipato."}]
                        + [{"p": ("Riga di testo della conclusione numero %d. " % i) * 6}
                           for i in range(14)]},
                ]}, ensure_ascii=False) + ";\n", encoding="utf-8")
        pt.bust_cache(tmp)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Handler, directory=str(tmp)))
        srv.daemon_threads = True
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            r = subprocess.run(chrome_args(9000, ["--dump-dom", "--window-size=500,900",
                                                  f"http://127.0.0.1:{port}/__probe.html"]),
                               capture_output=True, timeout=90)
        finally:
            srv.shutdown()
            srv.server_close()
            cleanup_chrome_profile()
        dom = r.stdout.decode("utf-8", "replace")
        m = re.search(r'<pre id="out">(.*?)</pre>', dom, re.S)
        assert m, "sonda non eseguita"
        import html as _h
        esito = json.loads(_h.unescape(m.group(1)))
        assert not esito.get("errore"), esito
        assert esito["n"] == 3
        # su schermo stretto il riquadro #stage non scorre: scorre la pagina
        assert esito["stage_overflow_visibile"] is False, esito
        assert esito["stage_overflow_y"] == "visible", esito
        assert esito["nav_position"] == "sticky", esito
        assert esito["fin_prima"] is True, esito
        # "Vedi risultati" porta davvero al riepilogo
        assert esito["win_scroll"] > 0, esito
        assert esito["fin_visibile"] is True, esito
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
