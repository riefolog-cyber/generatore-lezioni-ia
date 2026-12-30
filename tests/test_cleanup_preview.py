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


def _get(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.status, r.read()


def _post(url, body):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
        headers={"Content-Type": "application/json", "Origin": url.rsplit('/', 1)[0],
                 "Host": url.split('/')[2]})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_cleanup_preview_solo_elenco(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_prova.txt").write_text("x", encoding="utf-8")
        (tmp_path / "out.json").write_text("{}", encoding="utf-8")
        status, body = _get(base + "/api/cleanup_preview")
        assert status == 200
        data = json.loads(body.decode("utf-8"))
        assert data["ok"] is True
        assert data["note"].startswith("Solo anteprima")
        assert "output" in data
        assert "root_lessons" in data["output"]
        assert "lezioni_lessons" in data["output"]
        paths = [it["path"] for it in data["items"]]
        assert "_tmp_prova.txt" in paths
        assert "out.json" in paths
        # riepilogo: elementi eliminabili vs archivi conservati
        assert data["deletable_count"] == data["count"]
        assert data["kept_count"] == 0
        assert data["deletable_bytes"] == data["total_bytes"]
        # nessuna cancellazione
        assert (tmp_path / "_tmp_prova.txt").exists()
        assert (tmp_path / "out.json").exists()
    finally:
        srv.shutdown()


def test_cleanup_endpoint_richiede_conferma_e_rispetta_allowlist(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_prova.txt").write_text("x", encoding="utf-8")
        (tmp_path / "out.json").write_text("{}", encoding="utf-8")
        cache = tmp_path / ".pytest_cache"
        cache.mkdir()
        (cache / "stato").write_text("cache", encoding="utf-8")
        archivio = tmp_path / "archivio_lezioni"
        archivio.mkdir()
        (archivio / "vecchio.zip").write_text("zip", encoding="utf-8")
        backup = tmp_path / "archivio_backup"
        backup.mkdir()
        (backup / "nota.txt").write_text("x", encoding="utf-8")
        # Intoccabili
        (tmp_path / "config.json").write_text('{"porta":8341}', encoding="utf-8")
        (tmp_path / "appunti.txt").write_text("note", encoding="utf-8")
        lezione = tmp_path / "Lezione_lesson"
        lezione.mkdir()
        (lezione / "index.html").write_text("ok", encoding="utf-8")
        (tmp_path / "lezioni" / "Gia_lesson").mkdir(parents=True)
        (tmp_path / "lezioni" / "Gia_lesson" / "index.html").write_text("ok", encoding="utf-8")

        # Senza conferma non cancella nulla
        status, data = _post(base + "/api/cleanup", {})
        assert status == 400
        assert data["ok"] is False
        assert (tmp_path / "_tmp_prova.txt").exists()
        assert (tmp_path / "out.json").exists()
        assert cache.exists()

        # Con conferma elimina solo i rigenerabili, conserva archivi e dati utente
        status, data = _post(base + "/api/cleanup", {"confirm": True})
        assert status == 200
        assert data["ok"] is True
        assert "_tmp_prova.txt" in data["deleted"]
        assert "out.json" in data["deleted"]
        assert ".pytest_cache" in data["deleted"]
        assert data["removed_bytes"] > 0
        assert "archivio_lezioni" in data["kept"]
        assert "archivio_backup" in data["kept"]
        assert data["errors"] == []
        assert data["undo_available"] is True
        assert not (tmp_path / "_tmp_prova.txt").exists()
        assert not (tmp_path / "out.json").exists()
        assert not cache.exists()
        assert (archivio / "vecchio.zip").exists()
        assert (backup / "nota.txt").exists()
        assert (tmp_path / "config.json").exists()
        assert (tmp_path / "appunti.txt").exists()
        assert (lezione / "index.html").exists()
        assert (tmp_path / "lezioni" / "Gia_lesson" / "index.html").exists()
    finally:
        srv.shutdown()


def test_cleanup_ignora_percorsi_inviati_dal_client(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "config.json").write_text("{}", encoding="utf-8")
        (tmp_path / "Lezione_lesson").mkdir()
        (tmp_path / "Lezione_lesson" / "index.html").write_text("ok", encoding="utf-8")
        (tmp_path / "lezioni" / "Altra_lesson").mkdir(parents=True)
        (tmp_path / "lezioni" / "Altra_lesson" / "index.html").write_text("ok", encoding="utf-8")
        (tmp_path / "_tmp_elimina.txt").write_text("x", encoding="utf-8")
        body = {"confirm": True,
                "paths": ["../../config.json", "config.json",
                          "Lezione_lesson/index.html", "lezioni/Altra_lesson"]}
        status, data = _post(base + "/api/cleanup", body)
        assert status == 200
        assert data["ok"] is True
        assert "_tmp_elimina.txt" in data["deleted"]
        assert not (tmp_path / "_tmp_elimina.txt").exists()
        assert (tmp_path / "config.json").exists()
        assert (tmp_path / "Lezione_lesson" / "index.html").exists()
        assert (tmp_path / "lezioni" / "Altra_lesson" / "index.html").exists()
    finally:
        srv.shutdown()


def test_cleanup_preview_include_pattern_sicuri_comuni(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / ".coverage").write_text("cov", encoding="utf-8")
        (tmp_path / "htmlcov").mkdir()
        (tmp_path / "htmlcov" / "index.html").write_text("<h1>cov</h1>", encoding="utf-8")
        (tmp_path / "pytestdebug.log").write_text("dbg", encoding="utf-8")
        status, body = _get(base + "/api/cleanup_preview")
        assert status == 200
        data = json.loads(body.decode("utf-8"))
        paths = {it["path"] for it in data["items"]}
        assert ".coverage" in paths
        assert "htmlcov" in paths
        assert "pytestdebug.log" in paths
        assert data["deletable_count"] >= 3
    finally:
        srv.shutdown()


def test_archive_preview_elenca_candidati(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "Mia_export.zip").write_text("zip", encoding="utf-8")
        (tmp_path / "report_classe.csv").write_text("csv", encoding="utf-8")
        status, body = _get(base + "/api/archive_preview")
        assert status == 200
        data = json.loads(body.decode("utf-8"))
        assert data["ok"] is True
        assert data["count"] == 2
        assert data["conflicts"] == 0
        names = {it["path"] for it in data["items"]}
        assert "Mia_export.zip" in names
        assert "report_classe.csv" in names
        assert data["note"].startswith("Solo anteprima")
        # nessuno spostamento
        assert (tmp_path / "Mia_export.zip").exists()
        assert (tmp_path / "report_classe.csv").exists()
    finally:
        srv.shutdown()


def test_archive_preview_segnala_conflitti(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "Mia_export.zip").write_text("nuovo", encoding="utf-8")
        dest = tmp_path / "archivio_lezioni"
        dest.mkdir()
        (dest / "Mia_export.zip").write_text("vecchio", encoding="utf-8")
        status, body = _get(base + "/api/archive_preview")
        assert status == 200
        data = json.loads(body.decode("utf-8"))
        assert data["conflicts"] == 1
        item = [it for it in data["items"] if it["path"] == "Mia_export.zip"][0]
        assert item["conflict"] is True
        assert "esistente" in item["conflict_reason"]
    finally:
        srv.shutdown()


def test_cleanup_rispetta_trash_auto_prune_false(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        # disabilita auto-prune
        cfg = {"trash_auto_prune": False, "trash_keep_batches": 1, "trash_keep_days": 30}
        (tmp_path / "config.json").write_text(json.dumps(cfg), encoding="utf-8")

        from tools import cleanup
        (tmp_path / "_tmp_a.txt").write_text("A", encoding="utf-8")
        cleanup.delete_items(tmp_path)
        # secondo batch con nome diverso
        (tmp_path / "_tmp_b.txt").write_text("B", encoding="utf-8")
        # forza nome batch diverso patchando time.strftime
        real = __import__('time').strftime
        monkeypatch.setattr(__import__('time'), 'strftime', lambda fmt, *a: '20990101-000000' if 'H' in fmt else real(fmt, *a))
        cleanup.delete_items(tmp_path)

        status, body = _get(base + "/api/trash_batches")
        info = json.loads(body.decode("utf-8"))
        assert info["ok"] is True
        # con auto_prune false deve mantenere entrambi i batch (oltre keep_batches)
        assert len(info["batches"]) >= 2
    finally:
        srv.shutdown()


def test_cleanup_temp_only_non_tocca_cache(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_prova.txt").write_text("x", encoding="utf-8")
        (tmp_path / ".pytest_cache").mkdir()
        (tmp_path / ".pytest_cache" / "x").write_text("y", encoding="utf-8")
        status, body = _get(base + "/api/cleanup_preview?only=temp")
        data = json.loads(body.decode("utf-8"))
        paths = {it["path"] for it in data["items"]}
        assert "_tmp_prova.txt" in paths
        assert ".pytest_cache" not in paths

        status, data = _post(base + "/api/cleanup", {"confirm": True, "only": "temp"})
        assert status == 200
        assert data["ok"] is True
        assert "_tmp_prova.txt" in data["deleted"]
        assert ".pytest_cache" not in data["deleted"]
        assert not (tmp_path / "_tmp_prova.txt").exists()
        assert (tmp_path / ".pytest_cache").exists()
    finally:
        srv.shutdown()


def test_cleanup_cache_only_non_tocca_temporanei(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_prova.txt").write_text("x", encoding="utf-8")
        (tmp_path / ".pytest_cache").mkdir()
        (tmp_path / ".pytest_cache" / "x").write_text("y", encoding="utf-8")
        status, body = _get(base + "/api/cleanup_preview?only=cache")
        data = json.loads(body.decode("utf-8"))
        paths = {it["path"] for it in data["items"]}
        assert ".pytest_cache" in paths
        assert "_tmp_prova.txt" not in paths

        status, data = _post(base + "/api/cleanup", {"confirm": True, "only": "cache"})
        assert status == 200
        assert data["ok"] is True
        assert ".pytest_cache" in data["deleted"]
        assert "_tmp_prova.txt" not in data["deleted"]
        assert not (tmp_path / ".pytest_cache").exists()
        assert (tmp_path / "_tmp_prova.txt").exists()
    finally:
        srv.shutdown()


def test_cleanup_preview_separa_archivi_da_eliminabili(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_prova.txt").write_text("x", encoding="utf-8")
        (tmp_path / "archivio_lezioni").mkdir()
        (tmp_path / "archivio_backup").mkdir()
        status, body = _get(base + "/api/cleanup_preview")
        assert status == 200
        data = json.loads(body.decode("utf-8"))
        assert data["ok"] is True
        assert data["count"] == 3
        assert data["deletable_count"] == 1
        assert data["kept_count"] == 2
        assert data["kept_bytes"] >= 0
        cats = {it["path"]: it["category"] for it in data["items"]}
        assert cats["_tmp_prova.txt"] == "temporaneo"
        assert cats["archivio_lezioni"] == "export/archivio"
        # niente cancellazioni
        assert (tmp_path / "_tmp_prova.txt").exists()
        assert (tmp_path / "archivio_lezioni").exists()
    finally:
        srv.shutdown()


def test_cleanup_undo_ripristina_ultimo_batch(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_prova.txt").write_text("contenuto", encoding="utf-8")
        (tmp_path / "out.json").write_text("{}", encoding="utf-8")
        status, data = _post(base + "/api/cleanup", {"confirm": True})
        assert status == 200
        assert data["ok"] is True
        assert data["undo_available"] is True
        assert not (tmp_path / "_tmp_prova.txt").exists()
        assert not (tmp_path / "out.json").exists()
        # file nel cestino
        trash = tmp_path / "stato" / "_trash"
        assert trash.exists()

        status, data = _post(base + "/api/cleanup_undo", {"confirm": True})
        assert status == 200
        assert data["ok"] is True
        assert "_tmp_prova.txt" in data["restored"]
        assert "out.json" in data["restored"]
        assert (tmp_path / "_tmp_prova.txt").read_text(encoding="utf-8") == "contenuto"
        assert (tmp_path / "out.json").read_text(encoding="utf-8") == "{}"
    finally:
        srv.shutdown()


def test_cleanup_delete_ignora_symlink(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        reale = tmp_path / "_tmp_reale.txt"
        reale.write_text("x", encoding="utf-8")
        link = tmp_path / "_tmp_link.txt"
        try:
            link.symlink_to(reale)
        except (OSError, NotImplementedError) as e:
            import pytest
            pytest.skip(f"symlink non disponibile: {e}")
        status, data = _post(base + "/api/cleanup", {"confirm": True})
        assert status == 200
        assert data["ok"] is True
        assert "_tmp_link.txt" not in data["deleted"]
        assert any(e["path"] == "_tmp_link.txt" and "simbolico" in e["error"]
                   for e in data["errors"])
        # il file reale viene pulito normalmente
        assert "_tmp_reale.txt" in data["deleted"]
        assert not reale.exists()
        assert link.is_symlink()
    finally:
        srv.shutdown()


def test_trash_empty_e_undo_batch_selettivo(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_a.txt").write_text("A", encoding="utf-8")
        status, data = _post(base + "/api/cleanup", {"confirm": True})
        assert data["ok"] is True
        (tmp_path / "_tmp_b.txt").write_text("B", encoding="utf-8")
        status, data = _post(base + "/api/cleanup", {"confirm": True})
        assert data["ok"] is True

        status, body = _get(base + "/api/trash_batches")
        info = json.loads(body.decode("utf-8"))
        assert info["ok"] is True
        assert len(info["batches"]) >= 1
        # ripristina selettivo (ultimo/qualsiasi batch valido)
        batch = info["batches"][0]["batch"]
        status, data = _post(base + "/api/cleanup_undo", {"confirm": True, "batch": batch})
        assert status == 200
        assert data["ok"] is True

        # svuota cestino
        status, data = _post(base + "/api/trash_empty", {"confirm": True})
        assert status == 200
        assert data["ok"] is True
        assert data["undo_available"] is False
    finally:
        srv.shutdown()


def test_trash_manifest_malformato_rifiutato(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_prova.txt").write_text("ciao", encoding="utf-8")
        status, data = _post(base + "/api/cleanup", {"confirm": True})
        assert data["ok"] is True
        trash = tmp_path / "stato" / "_trash"
        batch = [p for p in trash.iterdir() if p.is_dir()][0]
        # manifest rotto
        (batch / "manifest.json").write_text('{"schema":1,"items":[{"path": 123}]}', encoding="utf-8")
        status, data = _post(base + "/api/cleanup_undo", {"confirm": True, "batch": batch.name})
        assert status == 400
        assert data["ok"] is False
        assert "Manifest" in (data.get("error") or "")
    finally:
        srv.shutdown()


def test_cleanup_undo_batch_inesistente(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        status, data = _post(base + "/api/cleanup_undo", {"confirm": True, "batch": "nope"})
        assert status == 400
        assert data["ok"] is False
        assert "Manifest" in (data.get("error") or "") or "Nessuna" in (data.get("error") or "")
    finally:
        srv.shutdown()


def test_cleanup_undo_symlink_nel_cestino_rifiutato(monkeypatch, tmp_path):
    import pytest
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_real.txt").write_text("x", encoding="utf-8")
        status, data = _post(base + "/api/cleanup", {"confirm": True})
        assert data["ok"] is True
        trash = tmp_path / "stato" / "_trash"
        batches = [p for p in trash.iterdir() if p.is_dir()]
        assert batches
        batch = batches[0]
        payload = None
        for f in batch.rglob("*"):
            if f.is_file() and f.name == "_tmp_real.txt":
                payload = f
                break
        if payload is None:
            pytest.skip("payload non trovato")
        target_outside = tmp_path / "outside_target.txt"
        target_outside.write_text("outside", encoding="utf-8")
        payload.unlink()
        try:
            payload.symlink_to(target_outside)
        except (OSError, NotImplementedError):
            pytest.skip("symlink non supportato")
        status, data = _post(base + "/api/cleanup_undo", {"confirm": True, "batch": batch.name})
        assert status == 200
        assert data["ok"] is True
        assert any("symlink" in (e.get("error") or "").lower() for e in (data.get("errors") or []))
        assert not (tmp_path / "_tmp_real.txt").exists()
    finally:
        srv.shutdown()


def test_trash_detail_filtri_limit(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_a.txt").write_text("A", encoding="utf-8")
        (tmp_path / "_tmp_b.txt").write_text("B", encoding="utf-8")
        status, data = _post(base + "/api/cleanup", {"confirm": True})
        assert data["ok"] is True
        status, body = _get(base + "/api/trash_batches")
        batch = json.loads(body.decode("utf-8"))["batches"][0]["batch"]

        # limit
        status, body = _get(base + f"/api/trash_detail?batch={batch}&limit=1")
        d = json.loads(body.decode("utf-8"))
        assert status == 200
        assert d["ok"] is True
        assert d["shown"] == 1
        assert d["truncated"] is True

        # crea conflitto per uno
        (tmp_path / "_tmp_a.txt").write_text("nuovo", encoding="utf-8")
        status, body = _get(base + f"/api/trash_detail?batch={batch}&only=conflicts")
        d = json.loads(body.decode("utf-8"))
        assert d["ok"] is True
        assert d["conflicts"] == 1
        assert all(it["conflict"] for it in d["items"])

        status, body = _get(base + f"/api/trash_detail?batch={batch}&only=missing")
        d = json.loads(body.decode("utf-8"))
        assert d["ok"] is True
        # missing = elementi non più presenti nel cestino; qui nessuno
        assert all(not it["in_trash"] for it in d["items"])

        # filtro invalido
        req = urllib.request.Request(base + f"/api/trash_detail?batch={batch}&only=nope")
        try:
            urllib.request.urlopen(req, timeout=10)
            status = 200
        except urllib.error.HTTPError as e:
            status = e.code
        assert status == 400
    finally:
        srv.shutdown()


def test_trash_detail_batch_invalido(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        for bad in ["../x", "..\\x", "a/b", "a\\b", ""]:
            url = base + "/api/trash_detail?batch=" + bad.replace('\\','%5C')
            req = urllib.request.Request(url)
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    status, data = r.status, json.loads(r.read().decode('utf-8'))
            except urllib.error.HTTPError as e:
                status, data = e.code, json.loads(e.read().decode('utf-8'))
            assert status == 400
            assert data["ok"] is False
    finally:
        srv.shutdown()


def test_trash_detail_e_undo_preview(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_prova.txt").write_text("ciao", encoding="utf-8")
        status, data = _post(base + "/api/cleanup", {"confirm": True})
        assert data["ok"] is True
        status, body = _get(base + "/api/trash_batches")
        info = json.loads(body.decode("utf-8"))
        batch = info["batches"][0]["batch"]

        status, body = _get(base + "/api/trash_detail?batch=" + batch)
        d = json.loads(body.decode("utf-8"))
        assert status == 200
        assert d["ok"] is True
        assert d["batch"] == batch
        assert any(it["path"] == "_tmp_prova.txt" for it in d["items"])

        status, body = _get(base + "/api/trash_undo_preview?batch=" + batch)
        pvw = json.loads(body.decode("utf-8"))
        assert status == 200
        assert pvw["ok"] is True
        assert pvw["restorable"] >= 1
        assert pvw["conflicts"] == []

        # crea conflitto poi preview deve segnalarlo
        (tmp_path / "_tmp_prova.txt").write_text("nuovo", encoding="utf-8")
        status, body = _get(base + "/api/trash_undo_preview?batch=" + batch)
        pvw = json.loads(body.decode("utf-8"))
        assert pvw["ok"] is True
        assert len(pvw["conflicts"]) == 1
    finally:
        srv.shutdown()


def test_maintenance_status_endpoint(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_a.txt").write_text("x", encoding="utf-8")
        status, body = _get(base + "/api/maintenance_status")
        d = json.loads(body.decode("utf-8"))
        assert status == 200
        assert d["ok"] is True
        assert "space" in d
        assert "trash" in d
        assert "archives" in d
        assert "warning" in d["trash"]
    finally:
        srv.shutdown()


def test_space_summary_endpoint(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_a.txt").write_text("x", encoding="utf-8")
        (tmp_path / "Mia_export.zip").write_text("zip", encoding="utf-8")
        status, body = _get(base + "/api/space_summary")
        d = json.loads(body.decode("utf-8"))
        assert status == 200
        assert d["ok"] is True
        assert d["cleanup"]["deletable_count"] >= 1
        assert d["archives"]["count"] >= 1
        # read-only
        assert (tmp_path / "_tmp_a.txt").exists()
        assert (tmp_path / "Mia_export.zip").exists()
    finally:
        srv.shutdown()


def test_cleanup_undo_conflitto_non_sovrascrive(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        (tmp_path / "_tmp_prova.txt").write_text("originale", encoding="utf-8")
        status, data = _post(base + "/api/cleanup", {"confirm": True})
        assert status == 200 and data["ok"] is True
        # ricrea file diverso nello stesso percorso
        (tmp_path / "_tmp_prova.txt").write_text("nuovo", encoding="utf-8")
        status, data = _post(base + "/api/cleanup_undo", {"confirm": True})
        assert status == 200
        assert data["ok"] is True
        assert any(e["path"] == "_tmp_prova.txt" and "esistente" in e["error"] for e in data["errors"])
        assert (tmp_path / "_tmp_prova.txt").read_text(encoding="utf-8") == "nuovo"
    finally:
        srv.shutdown()


def test_cleanup_undo_senza_batch_restituisce_errore(monkeypatch, tmp_path):
    srv, base = _start_server(monkeypatch, tmp_path)
    try:
        status, data = _post(base + "/api/cleanup_undo", {"confirm": True})
        assert status == 400
        assert data["ok"] is False
    finally:
        srv.shutdown()


def test_cleanup_delete_items_registra_errori_senza_interrompere(monkeypatch, tmp_path):
    from tools import cleanup

    (tmp_path / "_tmp_ok.txt").write_text("x", encoding="utf-8")
    (tmp_path / ".pytest_cache").mkdir()
    (tmp_path / ".pytest_cache" / "a").write_text("x", encoding="utf-8")
    reale_move = cleanup.shutil.move

    def move_bloccato(src, dst, *a, **kw):
        if Path(src).name == ".pytest_cache":
            raise PermissionError("in uso")
        return reale_move(src, dst, *a, **kw)

    monkeypatch.setattr(cleanup.shutil, "move", move_bloccato)
    scansione = cleanup.scan(tmp_path)
    scansione.append({"path": "sparito.txt", "category": "temporaneo",
                      "size": 1, "note": ""})
    monkeypatch.setattr(cleanup, "scan", lambda base, only=None: scansione)

    res = cleanup.delete_items(tmp_path)
    assert "_tmp_ok.txt" in res["deleted"]
    assert not (tmp_path / "_tmp_ok.txt").exists()
    assert (tmp_path / ".pytest_cache").exists()
    assert any(e["path"] == ".pytest_cache" and "in uso" in e["error"]
               for e in res["errors"])
    # file gia' sparito: ignorato senza errore (race innocua)
    assert not any(e["path"] == "sparito.txt" for e in res["errors"])
