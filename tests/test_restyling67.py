# -*- coding: utf-8 -*-
"""Giro 67: restyling "Luce & Vetro", hardening e micro-ottimizzazioni.

- nuovo layer grafico coerente su player, pannello, hub e report, con reset
  per stampa/alto contrasto/riduzione del movimento;
- header Cross-Origin-Resource-Policy su tutte le risposte dei server;
- CSP dell'hub in cache (lru_cache) per non ricalcolare gli SHA-256 a ogni
  richiesta;
- polling del pannello senza richieste sovrapposte e senza riscritture DOM
  inutili; player senza reflow forzato con prefers-reduced-motion;
- pallini del player con aria-current, immagini lazy decodificate async,
  contatore live nella ricerca dell'hub.
"""
import sys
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


def test_restyling_presente_sulle_quattro_superfici():
    from tools import report_style
    assert "restyling 67 — Luce & Vetro" in PLAYER_CSS
    assert "restyling 67 — Luce & Vetro" in PANEL_CSS
    assert "restyling 67 — Luce & Vetro" in HUB_CSS
    assert "restyling 67 — Luce & Vetro" in report_style.REPORT_CSS
    assert PLAYER_CSS.rfind("@supports not (color: color-mix") < PLAYER_CSS.find("restyling 67")


def test_reset_stampa_e_accessibilita():
    assert "padding: 0 0 18px !important" in PLAYER_CSS
    assert "@media print{" in PLAYER_CSS and "43.5" in PLAYER_CSS
    assert "@media (prefers-contrast:more)" in PANEL_CSS
    assert "@media (prefers-contrast:more)" in HUB_CSS
    assert "prefers-reduced-motion:reduce" in PANEL_CSS
    assert "backdrop-filter:none!important" in PANEL_CSS
    assert ".helpbox" not in PANEL_CSS and ".settingsgrid" not in PANEL_CSS


def test_header_corp_su_tutte_le_risposte():
    assert '"Cross-Origin-Resource-Policy", "same-origin"' in START
    blocco = START.split("def _cache_headers(self):")[1].split("def _vuole_gzip")[0]
    assert "Cross-Origin-Resource-Policy" in blocco
    assert '"cross-origin-resource-policy"' in START


def test_hub_csp_in_cache():
    import start_lesson as sl
    sl.hub_csp.cache_clear()
    html = "<html><head><style>a{}</style></head><body><script>1</script></body></html>"
    a = sl.hub_csp(html)
    b = sl.hub_csp(html)
    assert a == b and "sha256-" in a
    info = sl.hub_csp.cache_info()
    assert info.hits >= 1 and info.maxsize == 8


def test_polling_pannello_senza_sovrapposizioni():
    assert "if (refreshProg._busy) { if (force) refreshProg._again = true; return; }" in PANEL_JS
    assert "if (refresh._busy) return false;" in PANEL_JS
    assert "async function _refreshNow()" in PANEL_JS
    assert "try { return await _refreshNow(); } finally { refresh._busy = false; }" in PANEL_JS
    assert "if (t.textContent !== testo) t.textContent = testo;" in PANEL_JS


def test_player_performance_e_accessibilita():
    assert "d.setAttribute('aria-current', 'step')" in PLAYER_JS
    assert "if (REDUCED_MOTION) {" in PLAYER_JS
    assert "im.decoding = 'async';" in PLAYER_JS
    blocco = PLAYER_JS.split("// Con prefers-reduced-motion non c'e' nulla da animare")[1].split("if (s.icon)")[0]
    assert "if (REDUCED_MOTION) {" in blocco and "void box.offsetWidth;" in blocco


def test_hub_contatore_live_ricerca():
    import start_lesson as sl
    html = sl._hub_page()
    assert 'id="hubcount"' in html and 'aria-live="polite"' in html
    assert "hubcount" in html
    assert ".sr{" in HUB_CSS


# -------------------- review 67: refresh_player riporta l'esito vero
@pytest.fixture
def panel_server(monkeypatch):
    import functools
    import http.server
    import threading

    import panel
    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: set())
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())
    handler = functools.partial(panel.PanelHandler, directory=str(BASE))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    panel.RUNTIME_PORT = httpd.server_address[1]
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    panel._STATE_CACHE.update(at=0.0, data=None)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()
        panel._STATE_CACHE.update(at=0.0, data=None)


def _post_refresh(port):
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request("POST", "/api/refresh_player", body=b"{}",
                  headers={"Host": f"127.0.0.1:{port}",
                           "Content-Type": "application/json"})
        r = c.getresponse()
        return r.status, r.read()
    finally:
        c.close()


def test_refresh_player_riporta_un_fallimento(panel_server, monkeypatch):
    """Prima `_post_refresh_player` rispondeva sempre ok=True "Player
    aggiornato": anche quando rigenera tornava ok=False (file falliti)."""
    import json
    import rigenera_player
    monkeypatch.setattr(rigenera_player, "rigenera",
                        lambda *a, **k: (False, "1 falliti."))
    status, body = _post_refresh(panel_server)
    dato = json.loads(body)
    assert status == 200
    assert dato["ok"] is False and "falliti" in dato["error"]


def test_refresh_player_riporta_il_messaggio_di_riuscita(panel_server, monkeypatch):
    import json
    import rigenera_player
    monkeypatch.setattr(rigenera_player, "rigenera",
                        lambda *a, **k: (True, "Player aggiornato in 3 lezioni. 3 HTML singoli aggiornati."))
    status, body = _post_refresh(panel_server)
    dato = json.loads(body)
    assert status == 200 and dato["ok"] is True
    assert "3 HTML singoli aggiornati" in dato["messaggio"]

