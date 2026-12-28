# -*- coding: utf-8 -*-
"""Restyling 64: aggiornamento automatico di lezioni e HTML singoli.

Ogni generazione nuova usa già player/template aggiornati; qui si garantisce
che anche gli output già prodotti vengano riallineati senza intervento manuale:

- `rigenera_player.rigenera` aggiorna player delle cartelle `*_lesson`, copie
  `*_singola.html` dentro le lezioni, file unici nella radice (da cartella o
  ricostruiti dal LESSON_DATA incorporato se la cartella non esiste più);
- `ensure_updated` salta tutto se player/export non sono cambiati (impronta in
  .player_update.json) e viene chiamato all'avvio di pannello/hub/GUI;
- `new_lesson.save_lesson` (editor slide) riscrive player e copie singole
  esistenti con i fix correnti;
- `new_lesson._build_impl` riallinea un eventuale singolo già presente anche
  rigenerando solo la cartella.

In coda (stesso giro): le GET API con errori ora rispondono 400 JSON invece
di far cadere la connessione (come già facevano le POST), e la testata dei
report diventa una fascia con gradiente del marchio.
"""
import json
import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

DATA_BASE = {
    "titolo": "Prova",
    "slides": [
        {"title": "Apertura", "blocks": [{"h1": "Titolo"}, {"p": "Testo"}]},
        {"title": "Quiz", "blocks": [{"quiz": {
            "q": "Domanda?", "opts": [{"t": "Giusta", "ok": True},
                                      {"t": "Sbagliata"}]}}]},
    ],
}


def _lesson(tmp_path, name="Prova", data=None):
    import player_template as pt
    d = tmp_path / f"{name}_lesson"
    d.mkdir()
    pt.write_player(d, (data or DATA_BASE).get("titolo", "Prova"), tema="dark")
    (d / "lesson-data.js").write_text(
        "window.LESSON_DATA = " + json.dumps(data or DATA_BASE, ensure_ascii=False)
        + ";\n", encoding="utf-8")
    return d


def test_rigenera_aggiorna_tutte_le_copie_singole(tmp_path):
    import rigenera_player as rp
    lez = _lesson(tmp_path, "Prova")
    # una copia singola vecchia dentro la lezione e una nella radice
    (lez / "Prova_singola.html").write_text("<html>COPIA_OBSOLETA</html>", encoding="utf-8")
    (tmp_path / "Prova_singola.html").write_text("<html>COPIA_OBSOLETA</html>", encoding="utf-8")
    # un file unico rimasto senza cartella (prodotto con --single senza
    # --keep-folder): l'unica copia dei dati e' LESSON_DATA incorporato
    vecchia = tmp_path / "Vecchia_singola.html"
    vecchia.write_text(
        '<html><body><script>window.LESSON_DATA = '
        + json.dumps({"titolo": "Vecchia", "slides": [
            {"title": "Solo", "blocks": [{"p": "contenuto conservato"}]}]})
        + ';</script></body></html>', encoding="utf-8")
    # un finto file singolo non-lezione non deve essere toccato
    altro = tmp_path / "NonLezione_singola.html"
    altro.write_text("<html>non toccare</html>", encoding="utf-8")

    ok, msg = rp.rigenera(base=tmp_path, log=lambda *a, **k: None)
    assert ok, msg
    assert "HTML singoli aggiornati" in msg
    for p in (lez / "Prova_singola.html", tmp_path / "Prova_singola.html"):
        out = p.read_text(encoding="utf-8")
        assert "COPIA_OBSOLETA" not in out
        assert "window.LESSON_DATA" in out
        assert 'id="iph-fallback"' in out
        assert "-webkit-mask-image" in out
        assert "function vaiAlRiepilogo()" in out
    out = vecchia.read_text(encoding="utf-8")
    assert out.startswith("<!DOCTYPE html>")
    assert "contenuto conservato" in out
    assert "Vecchia" in out
    assert 'id="iph-fallback"' in out
    assert 'id="iph-noscript-hide"' in out
    assert "function vaiAlRiepilogo()" in out
    assert altro.read_text(encoding="utf-8") == "<html>non toccare</html>"
    assert (tmp_path / "stato" / ".player_update.json").is_file()


def test_ensure_updated_una_sola_volta(tmp_path):
    import rigenera_player as rp
    _lesson(tmp_path, "Prova")
    righe = []
    ok, _ = rp.ensure_updated(tmp_path, log=righe.append)
    assert ok
    assert righe, "il primo avvio dopo un fix deve aggiornare"
    assert (tmp_path / "stato" / ".player_update.json").is_file()
    righe2 = []
    ok2, msg2 = rp.ensure_updated(tmp_path, log=righe2.append)
    assert ok2
    assert msg2 == "Player già aggiornato."
    assert righe2 == [], "con impronta uguale non deve rifare nulla"


def test_save_lesson_riallinea_player_e_singole(tmp_path):
    import new_lesson
    from export_single import export_single
    lez = _lesson(tmp_path, "Prova")
    dati = json.loads(json.dumps(DATA_BASE))
    sing_lez = lez / "Prova_singola.html"
    sing_rad = tmp_path / "Prova_singola.html"
    export_single(lez, out_path=sing_lez)
    sing_rad.write_bytes(sing_lez.read_bytes())
    # simula copie prodotte da un player vecchio
    for p in (sing_lez, sing_rad):
        p.write_text("<html>COPIA_OBSOLETA</html>", encoding="utf-8")
    dati["titolo"] = "Titolo aggiornato"
    dati["slides"][0]["blocks"][0]["h1"] = "Titolo nuovo"
    new_lesson.save_lesson(lez, dati)
    css = (lez / "main.css").read_text(encoding="utf-8")
    js = (lez / "main.js").read_text(encoding="utf-8")
    assert "-webkit-mask-image" in css
    assert "function vaiAlRiepilogo()" in js
    assert "Titolo aggiornato" in (lez / "lesson-data.js").read_text(encoding="utf-8")
    for p in (sing_lez, sing_rad):
        out = p.read_text(encoding="utf-8")
        assert "COPIA_OBSOLETA" not in out
        assert "Titolo aggiornato" in out
        assert 'id="iph-fallback"' in out
        assert "function vaiAlRiepilogo()" in out


def test_entrypoint_chiamano_aggiornamento_automatico():
    for nome in ("panel.py", "start_lesson.py", "app.py"):
        src = (BASE / "src" / nome).read_text(encoding="utf-8")
        assert "rigenera_player.ensure_updated" in src, nome


# --------------------------- GET API: errori gestiti (400 JSON, non caduta)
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


def test_get_api_con_errore_risponde_400_json(panel_server):
    """`GET /api/build` senza corpo alzava ValueError dentro il gestore (le
    POST hanno il try in _post_api, le GET no): il server chiudeva la
    connessione senza risposta (RemoteDisconnected) invece di un 400."""
    import http.client

    def get(path):
        c = http.client.HTTPConnection("127.0.0.1", panel_server, timeout=10)
        try:
            c.request("GET", path, headers={"Host": f"127.0.0.1:{panel_server}"})
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    status, body = get("/api/build")
    assert status == 400
    dato = json.loads(body)
    assert dato["ok"] is False and dato["error"]
    status, body = get("/api/build?source=nessuno.docx")
    assert status == 400 and json.loads(body)["ok"] is False
    status, _ = get("/api/history")
    assert status == 200


# ---------------------------------------------- report: testata a fascia
def test_report_testata_a_fascia(tmp_path):
    from tools import report_style
    from tools.common import write_report
    css = report_style.REPORT_CSS
    assert "linear-gradient(120deg,color-mix(in srgb,var(--accent) 15%,var(--card))" in css
    assert "background:var(--card2);" in css          # ripiego senza color-mix
    assert ".top{background:var(--card);border:none;border-bottom:1px solid var(--hair);" in css
    write_report(tmp_path, [], {"slide": 2})
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert report_style.REPORT_CSS in html


def test_rebuild_singola_senza_cartella_roundtrip(tmp_path):
    from export_single import export_single, rebuild_single_from_file
    lez = _lesson(tmp_path, "Prova")
    single = export_single(lez, out_path=tmp_path / "Prova_singola.html")
    prima = single.read_text(encoding="utf-8")
    # simula un file vecchio togliendo i marcatori dei fix iPhone
    vecchio = prima.replace("-webkit-mask-image", "mask-image-vecchia").replace(
        "function vaiAlRiepilogo()", "function vecchia()")
    single.write_text(vecchio, encoding="utf-8")
    out = rebuild_single_from_file(single)
    assert out == single
    nuovo = single.read_text(encoding="utf-8")
    assert "-webkit-mask-image" in nuovo
    assert "function vaiAlRiepilogo()" in nuovo
    assert "Titolo" in nuovo
    assert 'id="iph-fallback"' in nuovo

