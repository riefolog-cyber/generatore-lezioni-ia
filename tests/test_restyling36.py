# -*- coding: utf-8 -*-
"""Restyling 36: scheda Genera a linguette, zero handler inline nel pannello
(delega data-act), header di sicurezza su tutte le risposte, refresh del
pannello senza re-render a stato invariato, "Prossima attività" del player.
"""
import functools
import http.client
import http.server
import sys
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")


# --------------------------------------------------------------- linguette
def test_scheda_genera_a_linguette():
    for tid, pid in (("tabFile", "panelFile"), ("tabLink", "panelLink"),
                     ("tabText", "panelText")):
        assert f'id="{tid}"' in PANEL_HTML and f'id="{pid}"' in PANEL_HTML
        assert f'aria-controls="{pid}"' in PANEL_HTML
    assert 'role="tablist"' in PANEL_HTML
    # una sola scheda Genera: le vecchie schede link/testo non esistono piu'
    assert "area-link" not in PANEL_HTML and "area-testo" not in PANEL_HTML
    assert 'class="alt"' not in PANEL_HTML
    # profilo e opzioni restano fuori dai pannelli (valgono per ogni metodo):
    # i selettori ci sono ancora e stanno dopo i pannelli nel markup
    assert PANEL_HTML.index('id="panelText"') < PANEL_HTML.index('id="profDurata"')
    assert "function attivaTab(" in PANEL_JS
    assert "panel-gen-tab" in PANEL_JS
    assert ".gentabs" in PANEL_CSS and '[aria-selected="true"]' in PANEL_CSS
    # la regola :has sulle schede alternate e' morta con la fusione
    assert ".card:has(> h2.alt)" not in PANEL_CSS
    # un file trascinato da qualunque linguetta torna alla linguetta File
    assert "attivaTab('tabFile')" in PANEL_JS


# --------------------------------------------------------------- zero inline
def test_pannello_senza_handler_inline():
    assert "onclick=" not in PANEL_HTML
    assert "oninput=" not in PANEL_HTML
    assert "onchange=" not in PANEL_HTML
    # ne' nei template JS che generano le righe
    assert 'onclick="' not in PANEL_JS
    # le azioni viaggiano come data-act/data-name + delega unica
    assert "data-act=" in PANEL_JS and "data-name=" in PANEL_JS
    assert "closest('[data-act]')" in PANEL_JS
    # il nome non finisce piu' in una stringa JS dentro l'attributo
    assert "gen('${" not in PANEL_JS
    assert "lessonAction('${" not in PANEL_JS


def test_pulsanti_statici_collegati_da_js():
    for bid in ("edClose", "edSave", "edBack", "edFwd", "edAdd", "edDel",
                "btnRefreshPlayer", "btnClearHist", "btnLogsDl"):
        assert f'id="{bid}"' in PANEL_HTML, bid
        assert f"$('#{bid}')" in PANEL_JS, bid
    assert "$('#lessonSearch').addEventListener" not in PANEL_JS  # forma con _lessonSearch
    assert "_lessonSearch.addEventListener('input', filterLessons)" in PANEL_JS
    assert "_edSel.addEventListener('change'" in PANEL_JS


# --------------------------------------------------------------- refresh
def test_refresh_salta_il_rerender_a_stato_invariato():
    assert "let _stateSig = '';" in PANEL_JS
    assert "if (sig === _stateSig) return true;" in PANEL_JS


# --------------------------------------------------------------- header
def test_header_di_sicurezza_su_tutte_le_risposte(tmp_path):
    """X-Frame-Options/Referrer-Policy viaggiano da _cache_headers, quindi
    coprono file statici delle lezioni, hub e (per ereditarieta') pannello."""
    import start_lesson
    (tmp_path / "index.html").write_text("<h1>prova</h1>", encoding="utf-8")
    handler = functools.partial(start_lesson._RangeHandler, directory=str(tmp_path))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
        c.request("GET", "/index.html")
        r = c.getresponse()
        r.read()
        nomi = [k.lower() for k, _ in r.getheaders()]
        vals = {k.lower(): v for k, v in r.getheaders()}
        c.close()
    finally:
        httpd.shutdown()
    assert vals.get("x-frame-options") == "DENY"
    assert vals.get("referrer-policy") == "no-referrer"
    assert vals.get("x-content-type-options") == "nosniff"
    dup = [n for n in set(nomi) if nomi.count(n) > 1]
    assert not dup, f"intestazioni duplicate: {dup}"


# --------------------------------------------------------------- player
def test_prossima_attivita_nel_player(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova 36", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'id="btnNextAct"' in html
    assert "prossima attività non svolta" in html
    assert "function vaiProssimaAttivita()" in PLAYER_JS
    assert "e.key === 'n'" in PLAYER_JS
    # in esame non salta: li' decide il percorso d'esame
    corpo = PLAYER_JS.split("function vaiProssimaAttivita()")[1].split("const _btnNextAct")[0]
    assert "lessonMode === 'exam'" in corpo
    # mai go() sulla slide corrente: rigenerandola si perderebbe il lavoro
    assert "if (target !== cur) go(target);" in corpo
