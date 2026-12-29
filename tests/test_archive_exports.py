# -*- coding: utf-8 -*-
import json, threading, urllib.request, http.server
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def _start_server(monkeypatch, tmp_path):
    import sys, importlib
    (tmp_path / "lezioni").mkdir(exist_ok=True)
    monkeypatch.chdir(tmp_path)
    for m in list(sys.modules):
        if m == "panel" or m.startswith("tools."):
            sys.modules.pop(m, None)
    sys.path.insert(0, str(BASE / "tools"))
    sys.path.insert(0, str(BASE / "src"))
    import panel
    importlib.reload(panel)
    monkeypatch.setattr(panel, "BASE", tmp_path)
    class H(panel.PanelHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    monkeypatch.setattr(panel, "RUNTIME_PORT", port)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{port}"


def _post(url, body):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
        headers={"Content-Type": "application/json", "Origin": url.rsplit('/', 1)[0], "Host": url.split('/')[2]})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_archive_exports_richiede_conferma_e_sposta_solo_export(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        # candidati da archiviare
        (tmp_path / "Mia_export.zip").write_text("zip", encoding="utf-8")
        (tmp_path / "report_classe.csv").write_text("csv", encoding="utf-8")
        (tmp_path / "archivio_backup").mkdir()
        (tmp_path / "archivio_backup" / "old.txt").write_text("x", encoding="utf-8")
        # NON devono essere toccati
        (tmp_path / "config.json").write_text('{"porta":8341}', encoding="utf-8")
        (tmp_path / "Lezione_lesson").mkdir()
        (tmp_path / "Lezione_lesson" / "index.html").write_text("ok", encoding="utf-8")
        (tmp_path / "lezioni" / "Gia_lesson").mkdir(parents=True)
        (tmp_path / "lezioni" / "Gia_lesson" / "index.html").write_text("ok", encoding="utf-8")

        # senza conferma: nessuno spostamento
        status, data = _post(base + "/api/archive_exports", {})
        assert status == 400
        assert data["ok"] is False
        assert (tmp_path / "Mia_export.zip").exists()

        # con conferma: sposta solo export/report/archivi
        status, data = _post(base + "/api/archive_exports", {"confirm": True})
        assert status == 200
        assert data["ok"] is True
        assert "Mia_export.zip" in data["moved"]
        assert "report_classe.csv" in data["moved"]
        assert "archivio_backup" in data["moved"]
        assert not (tmp_path / "Mia_export.zip").exists()
        assert not (tmp_path / "report_classe.csv").exists()
        assert not (tmp_path / "archivio_backup").exists()
        assert (tmp_path / "archivio_lezioni" / "Mia_export.zip").exists()
        assert (tmp_path / "archivio_lezioni" / "report_classe.csv").exists()
        assert (tmp_path / "archivio_lezioni" / "archivio_backup" / "old.txt").exists()
        # intoccati
        assert (tmp_path / "config.json").exists()
        assert (tmp_path / "Lezione_lesson" / "index.html").exists()
        assert (tmp_path / "lezioni" / "Gia_lesson" / "index.html").exists()
    finally:
        srv.shutdown()


def test_archive_exports_conflitto_non_sovrascrive(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "Mia_export.zip").write_text("nuovo", encoding="utf-8")
        dest = tmp_path / "archivio_lezioni"
        dest.mkdir()
        (dest / "Mia_export.zip").write_text("vecchio", encoding="utf-8")

        status, data = _post(base + "/api/archive_exports", {"confirm": True})
        assert status == 200
        assert data["ok"] is True
        assert data["moved"] == []
        assert any(e["path"] == "Mia_export.zip" for e in data["errors"])
        # nessuna sovrascrittura
        assert (tmp_path / "Mia_export.zip").read_text(encoding="utf-8") == "nuovo"
        assert (dest / "Mia_export.zip").read_text(encoding="utf-8") == "vecchio"
    finally:
        srv.shutdown()


def test_archive_exports_ignora_symlink(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        reale = tmp_path / "vero_export.zip"
        reale.write_text("zip", encoding="utf-8")
        link = tmp_path / "link_export.zip"
        try:
            link.symlink_to(reale)
        except (OSError, NotImplementedError) as e:
            import pytest
            pytest.skip(f"symlink non disponibile: {e}")
        status, data = _post(base + "/api/archive_exports", {"confirm": True})
        assert status == 200
        assert data["ok"] is True
        assert "link_export.zip" not in data["moved"]
        assert any(e["path"] == "link_export.zip" and "simbolico" in e["error"]
                   for e in data["errors"])
        # il file reale viene archiviato normalmente; il symlink no
        assert "vero_export.zip" in data["moved"]
        assert not reale.exists()
        assert (tmp_path / "archivio_lezioni" / "vero_export.zip").exists()
        assert link.is_symlink()
    finally:
        srv.shutdown()


def test_archive_exports_on_conflict_invalido(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "Mia_export.zip").write_text("x", encoding="utf-8")
        status, data = _post(base + "/api/archive_exports", {"confirm": True, "on_conflict": "boom"})
        assert status == 400
        assert data["ok"] is False
        assert "on_conflict" in (data.get("error") or "")
        assert (tmp_path / "Mia_export.zip").exists()
    finally:
        srv.shutdown()


def test_archive_exports_rinomina_conflitto(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "Mia_export.zip").write_text("nuovo", encoding="utf-8")
        dest = tmp_path / "archivio_lezioni"
        dest.mkdir()
        (dest / "Mia_export.zip").write_text("vecchio", encoding="utf-8")

        status, data = _post(base + "/api/archive_exports", {"confirm": True, "on_conflict": "rename"})
        assert status == 200
        assert data["ok"] is True
        assert len(data["moved"]) == 1
        assert data["moved"][0] != "Mia_export.zip"
        assert (dest / "Mia_export.zip").read_text(encoding="utf-8") == "vecchio"
        assert (dest / data["moved"][0]).read_text(encoding="utf-8") == "nuovo"
        assert not (tmp_path / "Mia_export.zip").exists()
    finally:
        srv.shutdown()


def test_archive_exports_ignora_file_fuori_allowlist(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "sorgente.zip").write_text("non export", encoding="utf-8")
        (tmp_path / "appunti.txt").write_text("note", encoding="utf-8")
        (tmp_path / "materiale.pdf").write_bytes(b"%PDF")
        status, data = _post(base + "/api/archive_exports", {"confirm": True})
        assert status == 200
        assert data["ok"] is True
        assert data["moved"] == []
        assert (tmp_path / "sorgente.zip").exists()
        assert (tmp_path / "appunti.txt").exists()
        assert (tmp_path / "materiale.pdf").exists()
    finally:
        srv.shutdown()
