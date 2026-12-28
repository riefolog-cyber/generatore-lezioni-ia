# -*- coding: utf-8 -*-
"""Giro 73: avviso in cima al pannello quando l'avvio ha riallineato player e
HTML singoli.

- `aggiorna_all_avvio()` in panel.py chiama ensure_updated e ritorna il
  messaggio da mostrare SOLO per riallineamenti veri (non "Player già
  aggiornato." né "Nessuna lezione da aggiornare."); `panel.main()` lo salva
  in `_AUTO_UPDATE_NOTE` ed `_state()` lo espone in `auto_update`.
- il pannello ha un banner `#autoupd` (role=status) in cima, si chiude con un
  clic, resta fuori dalla stampa e ha il ripiego senza color-mix.
"""
import functools
import http.client
import http.server
import json
import sys
import threading
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def test_aggiorna_all_avvio_solo_su_riallineamento_vero(monkeypatch):
    import panel
    import rigenera_player
    monkeypatch.setattr(
        rigenera_player, "ensure_updated",
        lambda base, log=None: (True, "Player aggiornato in 2 lezioni. 1 HTML singoli aggiornati."))
    assert panel.aggiorna_all_avvio() == \
        "Player aggiornato in 2 lezioni. 1 HTML singoli aggiornati."
    monkeypatch.setattr(rigenera_player, "ensure_updated",
                        lambda base, log=None: (True, "Player già aggiornato."))
    assert panel.aggiorna_all_avvio() == ""
    monkeypatch.setattr(rigenera_player, "ensure_updated",
                        lambda base, log=None: (True, "Nessuna lezione da aggiornare."))
    assert panel.aggiorna_all_avvio() == ""


def test_aggiorna_all_avvio_non_solleva(monkeypatch):
    import panel
    import rigenera_player

    def boom(*a, **k):
        raise RuntimeError("disco pieno")

    monkeypatch.setattr(rigenera_player, "ensure_updated", boom)
    righe = []
    assert panel.aggiorna_all_avvio(log=righe.append) == ""
    assert righe and "non riuscito" in righe[0]


@pytest.fixture
def panel_server(monkeypatch):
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


def test_state_espone_auto_update(panel_server, monkeypatch):
    import panel
    monkeypatch.setattr(panel, "_AUTO_UPDATE_NOTE", "Player aggiornato in 2 lezioni.")
    c = http.client.HTTPConnection("127.0.0.1", panel_server, timeout=10)
    try:
        c.request("GET", "/api/state", headers={"Host": f"127.0.0.1:{panel_server}"})
        r = c.getresponse()
        dato = json.loads(r.read())
    finally:
        c.close()
    assert r.status == 200
    assert dato["auto_update"] == "Player aggiornato in 2 lezioni."


def test_banner_autoupd_nel_pannello():
    assert 'id="autoupd"' in PANEL_HTML and 'role="status"' in PANEL_HTML
    assert "#autoupd{" in PANEL_CSS
    assert "@media print{ #autoupd{display:none!important} }" in PANEL_CSS
    # solo token: la coda del foglio resta senza color-mix (guardia giro 69)
    coda = PANEL_CSS.split("#autoupd{")[1].split("}")[0]
    assert "color-mix" not in coda and "var(--ok)" in coda and "var(--card)" in coda
    assert "s.auto_update" in PANEL_JS and "_autoUpdChiuso" in PANEL_JS
    assert "if (_auEl) _auEl.onclick" in PANEL_JS
