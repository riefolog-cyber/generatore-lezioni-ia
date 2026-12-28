# -*- coding: utf-8 -*-
"""Giro 68: restyling "Orizzonte" su player/pannello/hub/report + review.

- layer grafico "Orizzonte" compatto in coda ai quattro fogli: riusa i token
  del livello 67, ha reset di stampa (e di accessibilita' dove serve);
- player: scorciatoia Z per ingrandire il testo (il titolo del bottone A
  citava F, che apre la ricerca) e guida tastiera aggiornata;
- pannello: "/" porta alla ricerca lezioni, Esc la svuota (un solo
  ascoltatore keydown globale); polling del progresso adattivo (ogni 8 s a
  job fermo, subito a fine job); "Svuota coda" riporta l'esito nel log;
- sicurezza: header Cross-Origin-Opener-Policy su tutte le risposte e link
  dell'hub con nome codificato;
- performance: foglio dell'hub in cache per mtime.
"""
import functools
import http.client
import http.server
import re
import sys
import threading
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
START = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
MARK = "restyling 68 — Orizzonte"


def _coda(css):
    """Solo il layer 68 (dopo il marcatore), senza commenti."""
    assert MARK in css
    parte = css.split(MARK, 1)[1]
    return re.sub(r"/\*.*?\*/", "", parte, flags=re.S)


def test_restyling_presente_sulle_quattro_superfici():
    from tools import report_style
    assert MARK in PLAYER_CSS and MARK in PANEL_CSS
    assert MARK in HUB_CSS and MARK in report_style.REPORT_CSS
    # il layer 68 sta DOPO i ripieghi senza color-mix e dopo il 67
    assert PLAYER_CSS.rfind("@supports not (color: color-mix") < PLAYER_CSS.find(MARK)
    assert PLAYER_CSS.find("restyling 67 — Luce & Vetro") < PLAYER_CSS.find(MARK)
    assert PANEL_CSS.find("restyling 67 — Luce & Vetro") < PANEL_CSS.find(MARK)
    assert HUB_CSS.find("restyling 67 — Luce & Vetro") < HUB_CSS.find(MARK)


def test_css_68_compatto_con_reset_stampa():
    for css, etichetta in ((PLAYER_CSS, "player"), (PANEL_CSS, "pannello"),
                           (HUB_CSS, "hub")):
        coda = _coda(css)
        assert coda.count("{") == coda.count("}"), f"graffe sbilanciate: {etichetta}"
        assert "@media print" in coda.replace(": ", ":"), f"manca il reset di stampa: {etichetta}"
        # il layer 68 non inventa token nuovi: riusa --glass-edge / --glass-edge-soft
        assert "--o-" not in coda, f"token duplicati nel layer 68: {etichetta}"
        assert "--glass-edge" in coda, f"token del 67 non riusati: {etichetta}"
    # linea d'orizzonte fissa in cima a pannello e hub; sparisce in stampa
    assert "body::before{" in _coda(PANEL_CSS)
    assert "body::before{display:none!important}" in _coda(PANEL_CSS)
    assert "body::before{display:none}" in _coda(PANEL_CSS)  # forced-colors
    assert "body::after{" in _coda(HUB_CSS)
    assert "body::after,.grid .card::before,.grid .card::after{display:none!important}" in _coda(HUB_CSS)
    # nell'hub la linea d'orizzonte resta anche con trasparenza ridotta
    # (e' un gradiente pieno, non un effetto di trasparenza)
    assert "prefers-reduced-transparency" not in _coda(HUB_CSS)
    # il player conserva le safe-area di iPhone nella testata rifatta
    assert "calc(9px + env(safe-area-inset-top))" in _coda(PLAYER_CSS)
    # sulla copertina l'elenco moduli e' allineato a sinistra, non centrato riga per riga
    assert "#slide.cover ul{text-align:left}" in _coda(PLAYER_CSS)
    assert "@media (max-width:760px)" in _coda(PLAYER_CSS)
    from tools import report_style
    coda = report_style.REPORT_CSS.split(MARK, 1)[1]
    assert coda.count("{") == coda.count("}")
    assert "@media print" in coda
    assert ".top::before{display:none}" in re.sub(r"\s+", "", coda)
    assert ".stato::before{" in coda


def test_player_scorciatoia_z_e_guida():
    assert "function cycleZoom()" in PLAYER_JS
    assert "if (btnZoom) btnZoom.onclick = cycleZoom;" in PLAYER_JS
    assert "(e.key === 'z' || e.key === 'Z')" in PLAYER_JS
    assert "cycleZoom();" in PLAYER_JS
    # la guida e il titolo del bottone non citano più F per lo zoom
    assert "Dimensione del testo (Z)" in TEMPLATE
    assert '<span class="kkey">Z</span><span>testo più grande / normale</span>' in TEMPLATE
    assert "Dimensione del testo (F)" not in TEMPLATE
    assert 'SHELL_VERSION = "67"' in TEMPLATE


def test_pannello_scorciatoia_ricerca_e_polling_adattivo():
    # un solo ascoltatore keydown globale: la scorciatoia sta in quello storico
    assert PANEL_JS.count("document.addEventListener('keydown'") == 1
    assert "e.key === '/' && !modale" in PANEL_JS
    assert "t !== 'INPUT' && t !== 'TEXTAREA' && t !== 'SELECT'" in PANEL_JS
    assert "e.target.id === 'lessonSearch'" in PANEL_JS
    assert "async function refreshProg(force)" in PANEL_JS
    assert "if (!force && !busy && Date.now() < _progNext) return;" in PANEL_JS
    assert "_progNext = p.job_running ? 0 : Date.now() + 8000;" in PANEL_JS
    assert "refreshProg(true);   // stato finale della fase" in PANEL_JS
    # il contratto storico del polling resta (la richiesta forzata non si perde)
    assert "if (refreshProg._busy) { if (force) refreshProg._again = true; return; }" in PANEL_JS
    assert "if (visibile()) refreshProg();" in PANEL_JS


def test_pannello_svuota_coda_riporta_esito():
    assert "await pfetch('/api/cancel_queue', { method: 'POST' });" not in PANEL_JS
    assert "const j = await api('cancel_queue', { method: 'POST' });" in PANEL_JS
    assert "coda svuotata" in PANEL_JS and "catch (e) { addLog(['✗ ' + e.message], true); }" in PANEL_JS


def test_header_coop_su_tutte_le_risposte():
    assert '"Cross-Origin-Opener-Policy", "same-origin"' in START
    blocco = START.split("def _cache_headers(self):")[1].split("def _vuole_gzip")[0]
    assert "Cross-Origin-Opener-Policy" in blocco
    assert '"cross-origin-opener-policy"' in START


@pytest.fixture
def quiet_server(tmp_path):
    import start_lesson
    (tmp_path / "index.html").write_text("<!DOCTYPE html><title>x</title>ok", encoding="utf-8")
    handler = functools.partial(start_lesson._QuietHandler, directory=str(tmp_path))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_risposta_ha_coop_senza_duplicati(quiet_server):
    c = http.client.HTTPConnection("127.0.0.1", quiet_server, timeout=10)
    try:
        c.request("GET", "/index.html")
        r = c.getresponse()
        r.read()
        nomi = [k.lower() for k, _ in r.getheaders()]
        vals = {k.lower(): v for k, v in r.getheaders()}
    finally:
        c.close()
    assert r.status == 200
    assert vals.get("cross-origin-opener-policy") == "same-origin"
    assert vals.get("cross-origin-resource-policy") == "same-origin"
    assert not [n for n in set(nomi) if nomi.count(n) > 1]


def test_hub_css_in_cache_per_mtime(tmp_path, monkeypatch):
    import os

    import start_lesson as sl
    f = tmp_path / "hub.css"
    f.write_text("/* uno */ a{}", encoding="utf-8")
    monkeypatch.setattr(sl, "_HUB_CSS_FILE", f)
    monkeypatch.setattr(sl, "_HUB_CSS_CACHE", {"mtime": None, "css": ""})
    prima = sl._hub_css()
    assert prima == "/* uno */ a{}" and sl._HUB_CSS_CACHE["mtime"] is not None
    # seconda lettura: stesso oggetto dalla cache, senza rileggere il disco
    assert sl._hub_css() is prima
    # se il file cambia (mtime nuovo) la cache si aggiorna
    f.write_text("/* due */ b{color:red}", encoding="utf-8")
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    assert sl._hub_css() == "/* due */ b{color:red}"
    # il foglio reale contiene il layer 68
    monkeypatch.undo()
    assert MARK in sl._hub_css()


def test_hub_link_codifica_il_nome(tmp_path, monkeypatch):
    import start_lesson as sl
    lez = tmp_path / "Lezione con spazi_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<h1>x</h1>", encoding="utf-8")
    monkeypatch.setattr(sl, "list_lessons", lambda: [lez])
    html = sl._hub_page()
    assert 'href="/Lezione%20con%20spazi_lesson/index.html"' in html
    assert "Lezione con spazi_lesson/index.html" not in html.split("href=")[1].split('"')[1]
