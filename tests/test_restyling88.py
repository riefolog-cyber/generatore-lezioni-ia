# -*- coding: utf-8 -*-
"""Giro 88: restyling "Quarzo" + review + follow-up.

- layer 88 sui quattro fogli: superfici piene, raggi generosi, testata e
  navigazione staccate, niente sfocature residue dal layer 87, niente nuovi
  token o color-mix, stampa azzerata;
- review: consegna FIFO atomica in JobManager (niente scavalcamenti tra il
  finally di un job e run_next), cache di load_config legata anche agli
  override d'ambiente, impostazioni che svuotano subito le cache del pannello,
  _flog serializzato e atomico, porta obbligatoria anche per gli IP in LAN,
  SSRF con is_global, U+2028/U+2029 escapati nel file unico;
- follow-up: il pannello ricorda il profilo scelto, Ctrl+Invio genera anche
  dal testo incollato, l'hub evidenzia la lezione "In classe".
"""
import functools
import http.client
import http.server
import json
import sys
import threading
import time
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT = (BASE / "tools" / "report_style.py").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK = "restyling 88 — Quarzo"


def _layer(testo):
    return testo.split(MARK, 1)[1]


# ------------------------------------------------------------------ grafica
def test_layer_88_presente_sui_quattro_fogli():
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, REPORT):
        assert MARK in testo
    assert "Restyling 88" in LEGGIMI


def test_layer_88_pulito_e_stampabile():
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, REPORT):
        coda = _layer(testo)
        # nessuna delle difese dei giri precedenti viene reintrodotta
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        prefissati = coda.count("-webkit-backdrop-filter")
        non_prefissati = coda.count("backdrop-filter") - prefissati
        assert prefissati == non_prefissati, (prefissati, non_prefissati)


def test_layer_88_ha_una_identita_propria():
    assert "border-radius:22px" in _layer(PLAYER_CSS)
    assert "border-top:2px solid var(--accent)" in _layer(PANEL_CSS)
    assert ".grid .card .clstag" in _layer(HUB_CSS)
    assert "border-bottom:2px solid var(--accent)" in _layer(REPORT)
    # la sfocatura del layer 87 non resta sui componenti
    assert "-webkit-backdrop-filter:none" in _layer(HUB_CSS)


# ------------------------------------------------------------------- review
def test_job_manager_consegna_fifo_senza_scavalcamenti():
    """Durante il finally del job 1 una nuova start() non deve superare il
    job 2 già in coda: prima partiva subito e run_next poteva avviarne un
    terzo in parallelo."""
    from tools.jobs import JobManager

    eventi = []
    history = []
    lock = threading.Lock()
    attivi = {"n": 0, "max": 0}

    def esegui(nome):
        with lock:
            attivi["n"] += 1
            attivi["max"] = max(attivi["max"], attivi["n"])
            eventi.append(nome)
        time.sleep(0.02)
        with lock:
            attivi["n"] -= 1

    manager = JobManager(lambda *a: history.append(a), lambda: None, lambda t: None)
    invalidi = []

    def invalida():
        invalidi.append(1)
        if len(invalidi) == 1:
            manager.start(lambda: esegui("tre"), "k", "tre")

    manager.invalidate_cache = invalida
    assert manager.start(lambda: esegui("uno"), "k", "uno") == (True, False)
    assert manager.start(lambda: esegui("due"), "k", "due") == (True, True)
    for _ in range(400):
        with manager.lock:
            finito = not manager.state["running"] and not manager.queue
        if finito and len(history) >= 3:
            break
        time.sleep(0.01)
    assert eventi == ["uno", "due", "tre"]
    assert attivi["max"] == 1
    assert [h[1] for h in history] == ["uno", "due", "tre"]


def test_load_config_ricaivia_sugli_override_ambiente(tmp_path, monkeypatch):
    import common

    monkeypatch.setattr(common, "BASE", tmp_path)
    monkeypatch.setattr(common, "_CFG_CACHE", None)
    (tmp_path / "config.json").write_text('{"llm_model":"da-file"}', encoding="utf-8")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    assert common.load_config()["llm_model"] == "da-file"
    monkeypatch.setenv("LLM_MODEL", "da-ambiente")
    assert common.load_config()["llm_model"] == "da-ambiente"
    monkeypatch.delenv("LLM_MODEL")
    assert common.load_config()["llm_model"] == "da-file"


def test_impostazioni_svuotano_le_cache_subito(monkeypatch):
    import panel
    from tools import panel_settings

    monkeypatch.setattr(panel_settings, "update_public",
                        lambda data, path=None: {"porta": 9000})
    monkeypatch.setattr(panel, "CONFIG", {"porta": 8341, "max_upload_mb": 100})
    monkeypatch.setattr(panel, "load_config",
                        lambda: {"porta": 9000, "max_upload_mb": 120})
    monkeypatch.setattr(panel, "MAX_UPLOAD_MB", 100)
    monkeypatch.setattr(panel, "MAX_UPLOAD_BYTES", 100 * 1024 * 1024)
    monkeypatch.setattr(panel, "_STATE_CACHE", {"at": 999.0, "data": {"vecchio": True}})
    monkeypatch.setattr(panel, "_LAN_CACHE", {"at": 999.0, "ip": "10.0.0.9", "warn": None})
    monkeypatch.setattr(panel, "_HOSTS_CACHE", {"at": 999.0, "hosts": {"vecchio"}})
    monkeypatch.setattr(panel, "_SELFTEST_CACHE", {"key": "x", "at": 999.0, "res": {"ok": True}})

    class Finta:
        def _require_teacher(self):
            return True

        def _read_json_body(self):
            return {}

        def _json(self, data, code=200):
            self.risposta = (data, code)

    finta = Finta()
    panel.PanelHandler._post_settings(finta, {})
    dati, code = finta.risposta
    assert code == 200 and dati["ok"] is True and dati["restart_required"] is True
    assert panel._STATE_CACHE["data"] is None
    assert panel._LAN_CACHE["ip"] is None
    assert panel._HOSTS_CACHE["hosts"] is None
    assert panel._SELFTEST_CACHE["res"] is None


def test_flog_serializzato(tmp_path, monkeypatch):
    import panel

    monkeypatch.setattr(panel, "BASE", tmp_path)
    errori = []

    def scrivi(n):
        try:
            for i in range(10):
                panel._flog(f"thread-{n}-{i}")
        except Exception as e:  # pragma: no cover
            errori.append(e)

    fili = [threading.Thread(target=scrivi, args=(n,)) for n in range(8)]
    for t in fili:
        t.start()
    for t in fili:
        t.join()
    assert not errori
    righe = (tmp_path / "logs" / "panel_errors.log").read_text(encoding="utf-8").splitlines()
    assert len(righe) == 80
    assert all(" | thread-" in r for r in righe)
    assert "_FLOG_LOCK" in PANEL


def _serve_player(tmp_path):
    import start_lesson as sl

    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<h1>lezione</h1>", encoding="utf-8")
    handler = functools.partial(sl._PlayerHandler, directory=str(lez))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return sl, httpd, httpd.server_address[1]


def test_lan_rifiuta_ip_con_porta_sbagliata(tmp_path, monkeypatch):
    sl, httpd, port = _serve_player(tmp_path)
    monkeypatch.setenv("LEZIONI_LAN", "1")
    monkeypatch.setattr(sl, "_LISTEN_PORT", port)

    def get(host):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            c.request("GET", "/index.html", headers={"Host": host})
            r = c.getresponse()
            r.read()
            return r.status
        finally:
            c.close()

    try:
        assert get(f"192.168.1.50:{port}") == 200
        assert get(f"192.168.1.50:{port + 1}") == 403
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_get_build_ha_il_freno_anti_abusi(tmp_path, monkeypatch):
    import panel
    from tools import panel_routes

    assert panel_routes.GET_ROUTES["/api/build"].rate_limit is True
    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: set())
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())
    handler = functools.partial(panel.PanelHandler, directory=str(BASE))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    monkeypatch.setattr(panel, "RUNTIME_PORT", port)
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(panel, "_rate_ok", lambda ip: False)
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            c.request("GET", "/api/build", headers={"Host": f"127.0.0.1:{port}"})
            r = c.getresponse()
            corpo = r.read()
        finally:
            c.close()
        assert r.status == 429
        assert json.loads(corpo)["started"] is False
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_ssrf_blocca_indirizzi_non_globali():
    from sources import _check_public_url

    with pytest.raises(ValueError):
        _check_public_url("http://100.64.0.1/")
    with pytest.raises(ValueError):
        _check_public_url("http://[::ffff:127.0.0.1]/")


def test_export_single_escapa_u2028(tmp_path):
    from export_single import export_single

    d = tmp_path / "Prova_lesson"
    d.mkdir()
    (d / "main.css").write_text("body{}", encoding="utf-8")
    (d / "main.js").write_text("// js", encoding="utf-8")
    (d / "index.html").write_text(
        '<link rel="stylesheet" href="main.css">'
        '<script src="lesson-data.js"></script>'
        '<script src="main.js"></script>', encoding="utf-8")
    (d / "lesson-data.js").write_text(
        'window.LESSON_DATA={"titolo":"T\\u2028X\\u2029Y","slides":[]};',
        encoding="utf-8")
    out = export_single(d, out_path=tmp_path / "Prova_singola.html")
    html = out.read_text(encoding="utf-8")
    assert "\u2028" not in html and "\u2029" not in html
    assert "\\u2028" in html and "\\u2029" in html


# ---------------------------------------------------------------- follow-up
def test_pannello_ricorda_il_profilo():
    assert "panel-profilo" in PANEL_JS
    assert "function _caricaProfilo()" in PANEL_JS
    assert "function _salvaProfilo()" in PANEL_JS
    assert "PROF_KEY" in PANEL_JS


def test_ctrl_invio_anche_nel_testo():
    blocco = PANEL_JS.split("const _txtTa = $('#txtBody');", 1)[1].split("});", 1)[0]
    assert "e.key === 'Enter' && (e.ctrlKey || e.metaKey)" in blocco
    assert "$('#btnText')" in blocco


def test_hub_evidenzia_la_lezione_in_classe(tmp_path, monkeypatch):
    import shared_lesson
    import start_lesson as sl

    dirs = []
    for nome in ("Una_lesson", "Due_lesson"):
        d = tmp_path / nome
        d.mkdir()
        (d / "index.html").write_text("<h1>x</h1>", encoding="utf-8")
        dirs.append(d)
    monkeypatch.setattr(sl, "list_lessons", lambda: list(dirs))
    monkeypatch.setattr(shared_lesson, "get_shared", lambda base: "Due_lesson")
    html = sl._hub_page()
    assert html.count('class="clstag">In classe</span>') == 1
    assert "In classe" in html
    assert ".grid .card .clstag" in HUB_CSS
