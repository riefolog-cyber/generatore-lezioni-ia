# -*- coding: utf-8 -*-
"""Importazione lezione da ZIP: roundtrip, sicurezza e integrazione pannello."""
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

DATI_MIN = json.dumps({
    "titolo": "Lezione Importata",
    "slides": [{"title": "Apertura", "blocks": [{"h1": "Ciao"}], "narration": "Ciao"}],
    "profilo": {},
}, ensure_ascii=False)


def _zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dati in entries:
            z.writestr(nome, dati)
    return buf.getvalue()


def _lezione_export(tmp_path):
    from tools import export_zip
    import player_template as pt

    base = tmp_path / "base"
    lez = base / "Prova_lesson"
    pt.write_player(lez, "Prova di esportazione", tema="light")
    (lez / "lesson-data.js").write_text(
        "window.LESSON_DATA = " + json.dumps({
            "titolo": "Prova di esportazione",
            "slides": [{"title": "Apertura", "blocks": [{"h1": "Ciao"}]}],
            "profilo": {},
        }, ensure_ascii=False) + ";\n", encoding="utf-8")
    (lez / "assets").mkdir()
    (lez / "assets" / "foto.png").write_bytes(b"\x89PNG\r\n\x1a\nfinta")
    (lez / "assets" / "voce.mp3").write_bytes(b"ID3finta")
    pt.bust_cache(lez)
    return export_zip.zip_bytes("Prova_lesson", base=base), base


def test_roundtrip_export_import(tmp_path):
    from tools.import_zip import import_lesson_zip

    dati, base_export = _lezione_export(tmp_path)
    base = tmp_path / "destinazione"
    base.mkdir()
    res = import_lesson_zip(base, dati, filename="Prova_lesson_export.zip")
    assert res["name"] == "Prova_di_esportazione_lesson"
    assert res["title"] == "Prova di esportazione"
    assert res["assets"] == 2
    dest = base / res["name"]
    for nome in ("index.html", "main.css", "main.js", "lesson-data.js", "manifest.json"):
        assert (dest / nome).is_file(), nome
    html = (dest / "index.html").read_text(encoding="utf-8")
    assert '<html lang="it" data-theme="light">' in html
    assert "window.LESSON_DIR = \"Prova_di_esportazione_lesson\";" in html
    assert (dest / "assets" / "foto.png").read_bytes() == b"\x89PNG\r\n\x1a\nfinta"
    assert (dest / "assets" / "voce.mp3").read_bytes() == b"ID3finta"
    # launcher e file di servizio dello ZIP non vengono copiati
    assert not (dest / "avvia_qui.py").exists()
    assert not (dest / "start_lesson.bat").exists()
    # secondo import: nome libero con (2)
    res2 = import_lesson_zip(base, dati, filename="Prova_lesson_export.zip")
    assert res2["name"] == "Prova_di_esportazione (2)_lesson"
    assert (base / res2["name"] / "index.html").is_file()


def test_import_non_si_fida_di_html_e_script_dello_zip(tmp_path):
    from tools.import_zip import import_lesson_zip

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Lezione_lesson/index.html",
                   '<html><body><script>alert("INJECT")</script></body></html>')
        z.writestr("Lezione_lesson/lesson-data.js",
                   "window.LESSON_DATA = " + DATI_MIN + ";\n")
        z.writestr("Lezione_lesson/main.js", "alert('INJECT');")
        z.writestr("Lezione_lesson/assets/foto.png", b"\x89PNG\r\n\x1a\nok")
    base = tmp_path / "base"
    base.mkdir()
    res = import_lesson_zip(base, buf.getvalue(), filename="x.zip")
    dest = base / res["name"]
    html = (dest / "index.html").read_text(encoding="utf-8")
    assert "INJECT" not in html
    js = (dest / "main.js").read_text(encoding="utf-8")
    assert "INJECT" not in js
    assert "Content-Security-Policy" in html
    assert (dest / "assets" / "foto.png").is_file()


@pytest.mark.parametrize("entries", [
    [("../evil.txt", "x"), ("Lezione_lesson/lesson-data.js", "window.LESSON_DATA = " + DATI_MIN + ";")],
    [("/assoluto.txt", "x"), ("Lezione_lesson/lesson-data.js", "window.LESSON_DATA = " + DATI_MIN + ";")],
    [("Lezione_lesson/lesson-data.js", "window.LESSON_DATA = " + DATI_MIN + ";"),
     ("Lezione_lesson/assets/../evil.png", "x")],
    [("Lezione_lesson/lesson-data.js", "window.LESSON_DATA = " + DATI_MIN + ";"),
     ("Lezione_lesson/.nascosto", "x")],
    [("Lezione_lesson/index.html", "x")],
    [("Lezione_lesson/lesson-data.js", "non-json")],
    [("Lezione_lesson/lesson-data.js", 'window.LESSON_DATA = {"titolo":"x","slides":[]};')],
])
def test_import_rifiuta_zip_non_sicuri(tmp_path, entries):
    from tools.import_zip import ImportLessonError, import_lesson_zip

    base = tmp_path / "base"
    base.mkdir()
    with pytest.raises(ImportLessonError):
        import_lesson_zip(base, _zip(entries), filename="male.zip")
    assert not (tmp_path / "evil.txt").exists()
    assert not [p for p in base.iterdir() if not p.name.startswith(".")]


def test_import_rifiuta_symlink_nello_zip(tmp_path):
    from tools.import_zip import ImportLessonError, import_lesson_zip

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Lezione_lesson/lesson-data.js", "window.LESSON_DATA = " + DATI_MIN + ";")
        info = zipfile.ZipInfo("Lezione_lesson/assets/link.png")
        info.external_attr = (0o120777 << 16)
        z.writestr(info, "bersaglio")
    base = tmp_path / "base"
    base.mkdir()
    with pytest.raises(ImportLessonError):
        import_lesson_zip(base, buf.getvalue(), filename="sym.zip")


def test_import_rifiuta_file_non_zip(tmp_path):
    from tools.import_zip import ImportLessonError, import_lesson_zip

    base = tmp_path / "base"
    base.mkdir()
    with pytest.raises(ImportLessonError):
        import_lesson_zip(base, b"questo non e uno zip", filename="finto.zip")


# ------------------------------------------------------------ integrazione HTTP
def _multipart(filename, data, boundary="BNDTEST"):
    return (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        "Content-Type: application/zip\r\n\r\n"
    ).encode("utf-8") + data + f"\r\n--{boundary}--\r\n".encode("utf-8")


@pytest.fixture
def pannello(tmp_path, monkeypatch):
    import panel

    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: set())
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


def _req(port, method, path, body=b"", headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        h = {"Host": f"127.0.0.1:{port}", "Origin": f"http://127.0.0.1:{port}",
             "Sec-Fetch-Site": "same-origin"}
        h.update(headers or {})
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        return r.status, r.read()
    finally:
        c.close()


def test_api_import_lesson_dal_pannello(pannello, tmp_path):
    from tools import panel_routes

    port, base = pannello
    assert "/api/import_lesson" in panel_routes.POST_ROUTES
    dati, _ = _lezione_export(tmp_path)
    body = _multipart("Prova_lesson_export.zip", dati)
    status, resp = _req(port, "POST", "/api/import_lesson", body=body,
                        headers={"Content-Type": "multipart/form-data; boundary=BNDTEST"})
    assert status == 200, resp
    j = json.loads(resp)
    assert j["ok"] is True and j["name"] == "Prova_di_esportazione_lesson"
    assert (base / j["name"] / "lesson-data.js").is_file()

    # file non ZIP rifiutato con 400 e messaggio JSON
    body = _multipart("brutto.zip", b"non uno zip")
    status, resp = _req(port, "POST", "/api/import_lesson", body=body,
                        headers={"Content-Type": "multipart/form-data; boundary=BNDTEST"})
    assert status == 400 and json.loads(resp)["ok"] is False

    # estensione sbagliata rifiutata
    body = _multipart("lezione.txt", dati)
    status, resp = _req(port, "POST", "/api/import_lesson", body=body,
                        headers={"Content-Type": "multipart/form-data; boundary=BNDTEST"})
    assert status == 400 and "ZIP" in json.loads(resp)["error"]


def test_ui_import_zip():
    index = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    js = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    assert 'id="btnImportZip"' in index and 'id="importZipFile"' in index
    assert 'id="importMsg"' in index
    assert "new FormData()" in js
    assert "api('import_lesson'" in js
    assert "Lezione importata:" in js
