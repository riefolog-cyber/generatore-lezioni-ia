# -*- coding: utf-8 -*-
"""Giro 89: restyling "Bottega" + review, pulizia, performance e follow-up.

- layer 89 sui quattro fogli: atelier editoriale con filetti doppi, ombre
  nette "stampate", angoli compatti e controlli squadrati; rimossi i selettori
  generici morti .card/.panel/.box del layer 87/88;
- review: cache LLM protetta da lock e chiavi che includono l'accessibilita',
  voce negativa nella cache gzip per i file non comprimibili, fsync sulle
  impostazioni, gestione errori nelle chiamate fetch del pannello;
- follow-up: download ZIP della lezione dal pannello (in memoria, senza file
  temporanei) con pulsante nella riga lezione.
"""
import functools
import http.client
import http.server
import io
import json
import sys
import threading
import zipfile
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT_CSS = (BASE / "tools" / "report_style.py").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK = "restyling 89 — Bottega"


def _layer(testo):
    return testo.split(MARK, 1)[1]


def _senza_commenti(css):
    import re
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


# ------------------------------------------------------------------ grafica
def test_bottega_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK in testo
    assert "Restyling 89" in LEGGIMI and "Bottega" in LEGGIMI


def test_layer_89_pulito_e_stampabile():
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, REPORT_CSS):
        coda = _senza_commenti(_layer(testo))
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        pref = coda.count("-webkit-backdrop-filter")
        non_pref = coda.count("backdrop-filter") - pref
        assert pref == non_pref, (pref, non_pref)


def test_bottega_ha_una_identita_propria():
    assert "border-bottom:3px double var(--accent)" in _layer(PLAYER_CSS)
    assert "box-shadow:6px 6px 0 var(--hair)" in _layer(PLAYER_CSS)
    assert "text-transform:uppercase" in _layer(PLAYER_CSS)
    assert "box-shadow:4px 4px 0 var(--hair)" in _layer(PANEL_CSS)
    assert "border-top:3px double var(--accent)" in _layer(PANEL_CSS)
    assert "border-left:4px double var(--accent)" in _layer(HUB_CSS)
    assert "border-left:4px double var(--accent)" in _layer(REPORT_CSS)


def test_selettori_generici_morti_rimossi():
    for css in (PLAYER_CSS, PANEL_CSS, HUB_CSS):
        assert ".card,.panel,.box" not in css
    assert "rimossi nel giro 89" in PLAYER_CSS


# ------------------------------------------------------------------- review
def test_cache_llm_con_lock_e_accessibilita(tmp_path, monkeypatch):
    import new_lesson as nl

    ext = {"title": "T", "sections": [{"heading": "H", "paras": ["x"]}]}
    assert nl._llm_cache_key(ext) != nl._llm_cache_key(
        ext, {"durata": "standard", "livello": "intermedio",
              "obiettivo": "auto", "accessibilita": "bes"})
    mod = {"titolo": "M", "testo": "testo", "punti": ["a"], "keywords": ["k"]}
    assert nl._llm_cache_key_attivita(mod, {"accessibilita": "standard"}, []) != \
        nl._llm_cache_key_attivita(mod, {"accessibilita": "bes"}, [])
    assert isinstance(nl.LLM_CACHE_LOCK, type(threading.RLock()))
    monkeypatch.setattr(nl, "LLM_CACHE_DIR", tmp_path)
    key = nl._llm_cache_key(ext)
    assert nl._llm_cache_put(key, {"ok": True}) is True
    assert nl._llm_cache_get(key) == {"ok": True}


def test_gzip_memorizza_anche_la_voce_negativa(tmp_path):
    import gzip

    import start_lesson as sl

    piccolo = tmp_path / "piccolo.js"
    piccolo.write_bytes(b"x=1;")
    with sl._GZ_LOCK:
        sl._GZ_CACHE.clear()
    assert sl._gzip_cached(str(piccolo)) is None
    assert sl._gzip_cached(str(piccolo)) is None
    with sl._GZ_LOCK:
        assert len(sl._GZ_CACHE) == 1
        assert list(sl._GZ_CACHE.values()) == [b""]
    # il file cambia: la voce negativa si invalida come quelle positive
    piccolo.write_bytes(b"body{color:red}\n" * 300)
    gz = sl._gzip_cached(str(piccolo))
    assert gz is not None and gzip.decompress(gz).startswith(b"body{color:red}")


def test_impostazioni_fanno_fsync():
    src = (BASE / "tools" / "panel_settings.py").read_text(encoding="utf-8")
    assert "os.fsync(f.fileno())" in src


def test_fetch_del_pannello_gestisce_gli_errori():
    assert "Esportazione fallita: ' + e.message" in PANEL_JS
    assert "Editor fallito: ' + e.message" in PANEL_JS
    assert "Impossibile salvare la progressione" in PLAYER_JS


def test_zip_bytes_valida_e_include_i_launcher(tmp_path):
    from tools import export_zip

    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<h1>ciao</h1>", encoding="utf-8")
    (lez / "lesson-data.js").write_text("window.LESSON_DATA={};", encoding="utf-8")
    dati = export_zip.zip_bytes("Prova_lesson", base=tmp_path)
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        nomi = set(z.namelist())
        assert "Prova_lesson/index.html" in nomi
        assert "Prova_lesson/lesson-data.js" in nomi
        assert "Prova_lesson/avvia_qui.py" in nomi
        assert "Prova_lesson/start_lesson.bat" in nomi
        assert "Prova_lesson/LEGGIMI.txt" in nomi
    for cattivo in ("../fuori", "a/b", "", "x\x00y"):
        with pytest.raises(ValueError):
            export_zip.zip_bytes(cattivo, base=tmp_path)
    # nessuno ZIP scritto su disco nella cartella base
    assert not list(tmp_path.glob("*_export.zip"))


@pytest.fixture
def pannello_zip(tmp_path, monkeypatch):
    import panel

    lez = tmp_path / "Prova_lesson"
    (lez / "assets").mkdir(parents=True)
    (lez / "index.html").write_text("<h1>ciao</h1>", encoding="utf-8")
    (lez / "lesson-data.js").write_text("window.LESSON_DATA={};", encoding="utf-8")
    (lez / "assets" / "foto.txt").write_text("asset", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: {lez.name})
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())
    handler = functools.partial(panel.PanelHandler, directory=str(tmp_path))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    monkeypatch.setattr(panel, "RUNTIME_PORT", port)
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield port, tmp_path
    finally:
        httpd.shutdown()
        httpd.server_close()


def _get(port, path):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request("GET", path, headers={"Host": f"127.0.0.1:{port}"})
        r = c.getresponse()
        return r.status, r.read(), dict((k.lower(), v) for k, v in r.getheaders())
    finally:
        c.close()


def test_api_export_zip_dal_pannello(pannello_zip):
    port, tmp_path = pannello_zip
    status, body, hdr = _get(port, "/api/export_zip?lesson=Prova_lesson")
    assert status == 200
    assert hdr["content-type"] == "application/zip"
    assert "attachment" in hdr["content-disposition"]
    assert "Prova_lesson_export.zip" in hdr["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        nomi = set(z.namelist())
        assert "Prova_lesson/index.html" in nomi
        assert "Prova_lesson/avvia_qui.py" in nomi
        assert "Prova_lesson/assets/foto.txt" in nomi
    assert not list(tmp_path.glob("*_export.zip"))
    status, body, _ = _get(port, "/api/export_zip?lesson=../fuori")
    assert status == 400 and json.loads(body)["ok"] is False


# ---------------------------------------------------------------- follow-up
def test_pulsante_zip_nella_riga_lezione():
    assert 'data-act="zip"' in PANEL_JS
    assert "async function zipLesson(lesson)" in PANEL_JS
    assert "/api/export_zip?lesson=" in PANEL_JS
    assert "a.download = lesson + '_export.zip'" in PANEL_JS
    assert "else if (act === 'zip') zipLesson(name);" in PANEL_JS
