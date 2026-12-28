# -*- coding: utf-8 -*-
"""Giro 79: "Inchiostro" sulle ultime superfici + review e follow-up.

- livrea editoriale anche nei fogli di stampa del player (report studente e
  versione stampabile), nel ripiego iPhone, nelle pagine di errore del player
  e dello ZIP, e nella GUI classica tkinter (bottoni piatti, "Genera" d'accento);
- performance: documento del pannello e indice dell'hub compressi una volta
  sola e riusati dalla cache (prima si ricomprimevano a ogni caricamento);
- robustezza: un Range con cifre enormi non fa piu' esplodere il server;
- pulizia: via la guardia morta PIN_CLASSE dal registro delle rotte;
- follow-up: nell'hub il tasto Invio apre la prima lezione visibile.
"""
import gzip
import http.client
import http.server
import sys
import threading
from functools import partial
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
APP_SRC = (BASE / "src" / "app.py").read_text(encoding="utf-8")
ZIP_SRC = (BASE / "tools" / "export_zip.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_stampe_del_player_in_livrea():
    # report studente ("stampa")
    report = PLAYER_JS.split("function exportReport(kind)")[1].split("\nfunction ")[0]
    assert "font-family:Georgia,serif" in report
    assert "border-bottom:2px solid #e5566f" in report
    assert "background:#e5566f" in report
    assert "border-radius:8px" in report
    assert "linear-gradient(135deg,#e5566f" not in report
    # versione stampabile dell'intera lezione
    stampa = PLAYER_JS.split("function printLesson()")[1].split("const _bPrnt")[0]
    assert "Georgia" in stampa
    assert "background:#e5566f" in stampa
    assert "border-radius:8px" in stampa
    assert "border-radius:999px" not in stampa
    assert "linear-gradient(135deg,#e5566f,#ff8a3d)" not in stampa
    assert "#e5566f" in stampa


def test_pagine_errore_del_player_in_livrea():
    assert "⚠ Pagina non aggiornata" in PLAYER_JS
    assert "⚠ Dati della lezione non trovati" in PLAYER_JS
    assert PLAYER_JS.count("font-family:Georgia,serif") >= 2
    assert PLAYER_JS.count("background:#e5566f") >= 2
    assert "font-family:sans-serif" not in PLAYER_JS


def test_ripiego_iphone_in_livrea():
    from tools import export_single
    css = export_single._IPH_FALLBACK_CSS
    assert "Georgia" in css
    assert "border-radius:999px" not in css
    assert "border-left:3px solid #e5566f" in css
    assert "var(--card,#131e30)" in css
    assert "#slide:has(> .iph-fallback){animation:none}" in css


def test_errore_dello_zip_in_livrea():
    assert "Georgia" in ZIP_SRC
    assert "#ff9db0" in ZIP_SRC


def test_gui_classica_piatta():
    assert 'FONT_DISPLAY = ("Georgia", 15, "bold")' in APP_SRC
    assert "_BTN_ACCENT = dict(_BTN" in APP_SRC
    assert "(_BTN_ACCENT if key == \"build\" else _BTN)" in APP_SRC
    assert 'relief="flat"' in APP_SRC
    assert 'cursor="hand2"' in APP_SRC
    assert 'text="Generatore lezioni"' in APP_SRC


def test_documento_pannello_compresso_una_volta():
    import panel
    panel._gz_doc.cache_clear()
    doc = b"<html><body>" + b"x" * 4000 + b"</body></html>"
    primo = panel._gz_doc(doc)
    secondo = panel._gz_doc(doc)
    assert primo is not None and primo is secondo
    assert gzip.decompress(primo) == doc
    assert panel._gz_doc(b"corto") is None
    assert panel._gz_doc.cache_info().hits >= 1


def test_hub_compresso_e_csp_in_cache():
    import start_lesson as sl
    sl._hub_payload.cache_clear()
    html = "<!DOCTYPE html><html><body><p>prova " + "y" * 3000 + "</p></body></html>"
    body, gz, csp = sl._hub_payload(html)
    assert body == html.encode("utf-8")
    assert gz is not None and gzip.decompress(gz) == body
    assert "'sha256-" in csp or "script-src 'self'" in csp
    assert sl._hub_payload(html) == (body, gz, csp)
    assert sl._hub_payload.cache_info().hits >= 1


def test_range_con_cifre_enormi_non_esplode(tmp_path):
    import start_lesson as sl
    (tmp_path / "a.mp3").write_bytes(b"x" * 10)
    srv = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(sl._RangeHandler, directory=str(tmp_path)))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/a.mp3", headers={"Range": "bytes=" + "9" * 5000 + "-"})
        r = c.getresponse()
        corpo = r.read()
        assert r.status == 200 and corpo == b"x" * 10
        c.request("GET", "/a.mp3", headers={"Range": "bytes=100-200"})
        r = c.getresponse()
        r.read()
        assert r.status == 416
        c.close()
    finally:
        srv.shutdown()
        srv.server_close()


def test_guardia_morta_rimossa_dal_registro():
    from tools import panel_routes
    assert not hasattr(panel_routes, "PIN_CLASSE")
    assert panel_routes.PUBBLICA == "pubblica"
    assert all(r.guardia == panel_routes.LOCALHOST
               for r in panel_routes.GET_ROUTES.values())
    assert all(r.guardia == panel_routes.LOCALHOST
               for r in panel_routes.POST_ROUTES.values())


def test_hub_invio_apre_la_prima_lezione():
    import start_lesson as sl
    html = sl._hub_page()
    assert "if(e.key==='Enter')" in html
    assert ".grid .card:not([hidden])" in html
    assert "v2.click()" in html
    # Esc e ricerca restano al loro posto
    assert "if(e.key==='Escape'&&q.value)" in html
    csp = sl.hub_csp(html)
    assert "'sha256-" in csp and "unsafe-inline" not in csp
    assert "Invio" in LEGGIMI or "Restyling 79" in LEGGIMI
