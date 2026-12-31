# -*- coding: utf-8 -*-
import http.server
import threading
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))
import e2e_harness as eh


def test_cleanup_preview_button_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    (tmp_path / "_tmp_demo.txt").write_text("x", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    _click('btnCleanupPreview');
    await _wait(1200);
    const txt = _text('diagnostica');
    await _done({ok: txt.includes('Solo anteprima'), hasTmp: txt.includes('_tmp_demo.txt'), hasOutput: txt.includes('Output root:') && txt.includes('Output lezioni/:')});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=30000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("ok") is True
    assert done.get("hasTmp") is True
    assert done.get("hasOutput") is True


def test_cleanup_delete_niente_da_eliminare_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    (tmp_path / "archivio_lezioni").mkdir()
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    _click('btnCleanupDelete');
    await _wait(1200);
    const txt = _text('diagnostica');
    await _done({ok: txt.includes('Nessun file temporaneo da spostare nel cestino'), dialogHidden: document.getElementById('dlgOv').hidden});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=30000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("ok") is True
    assert done.get("dialogHidden") is True


def test_cleanup_undo_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    (tmp_path / "_tmp_undo.txt").write_text("ripristina", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    _click('btnCleanupDelete');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    _click('dlgOk');
    await _wait(1500);
    // ora annulla
    for (let i=0;i<30;i++){ const b=document.getElementById('btnCleanupUndo'); if(b && !b.hidden) break; await _wait(100); }
    _click('btnCleanupUndo');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    _click('dlgOk');
    await _wait(1500);
    const txt = _text('diagnostica');
    await _done({ok: txt.includes('Ripristino completato'), restored: txt.includes('_tmp_undo.txt')});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=45000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("ok") is True
    assert done.get("restored") is True
    assert (tmp_path / "_tmp_undo.txt").exists()


def test_archive_export_confirm_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    (tmp_path / "Demo_export.zip").write_text("zip", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    _click('btnArchiveExports');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    _click('dlgOk');
    await _wait(1200);
    const txt = _text('diagnostica');
    await _done({ok: txt.includes('Archiviazione export completata'), moved: txt.includes('Demo_export.zip')});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=30000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("ok") is True
    assert done.get("moved") is True


def test_archive_export_cancel_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    (tmp_path / "Demo_export.zip").write_text("zip", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    _click('btnArchiveExports');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    _click('dlgNo');
    await _wait(800);
    const txt = _text('diagnostica');
    await _done({cancelled: !txt.includes('Archiviazione export completata'), dialogClosed: document.getElementById('dlgOv').hidden});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=30000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("cancelled") is True
    assert done.get("dialogClosed") is True


def test_output_root_badge_visible_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    d = tmp_path / "Vecchia_lesson"
    d.mkdir(); (d / "index.html").write_text("x", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    await _wait(1200);
    const b = document.getElementById('outputRootWarn');
    await _done({hidden: b.hidden, text: (b.textContent||'').trim()});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=30000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("hidden") is False
    assert "Output in root" in (done.get("text") or "")


def test_output_root_badge_hidden_when_clean_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    await _wait(1200);
    const b = document.getElementById('outputRootWarn');
    await _done({hidden: b.hidden, text: (b.textContent||'').trim()});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=30000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("hidden") is True


def test_diag_output_warn_badge_visible_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    d = tmp_path / "Vecchia_lesson"
    d.mkdir(); (d / "index.html").write_text("x", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    await _wait(1200);
    const b = document.getElementById('diagOutputWarn');
    await _done({hidden: b.hidden, text: (b.textContent||'').trim()});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=30000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("hidden") is False
    assert "Output in root" in (done.get("text") or "")

def test_cleanup_delete_confirm_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    (tmp_path / "_tmp_e2e.txt").write_text("x", encoding="utf-8")
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    _click('btnCleanupDelete');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    _click('dlgOk');
    await _wait(1200);
    const txt = _text('diagnostica');
    await _done({ok: txt.includes('Pulizia completata'), deleted: txt.includes('_tmp_e2e.txt')});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=30000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("ok") is True
    assert done.get("deleted") is True
    assert not (tmp_path / "_tmp_e2e.txt").exists()
    assert (tmp_path / "config.json").exists()


def test_cleanup_cache_only_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    # cache + temp: solo cache deve sparire
    cache = tmp_path / ".pytest_cache"
    cache.mkdir()
    (cache / "v").write_text("x", encoding="utf-8")
    (tmp_path / "_tmp_keep.txt").write_text("keep", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    _click('btnCleanupCache');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    _click('dlgOk');
    await _wait(1500);
    const txt = _text('diagnostica');
    const trash = document.getElementById('trashStatus');
    const trashTxt = trash ? trash.textContent : '';
    const trashVisible = !!(trash && !trash.hidden && trashTxt.includes('Cestino pulizia'));
    await _done({ok: txt.includes('.pytest_cache'), kept: !txt.includes('_tmp_keep.txt'), trashVisible, trashTxt});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=45000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("ok") is True
    assert done.get("kept") is True
    assert done.get("trashVisible") is True
    assert not (tmp_path / ".pytest_cache").exists()
    assert (tmp_path / "_tmp_keep.txt").exists()


def test_cleanup_undo_preflight_conflict_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    (tmp_path / "_tmp_conf.txt").write_text("originale", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    for (let i=0;i<30;i++){ const b=document.getElementById('btnCleanupUndo'); if(b && !b.hidden) break; await _wait(100); }
    _click('btnCleanupUndo');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    const msg = _text('dlgMsg');
    _click('dlgNo');
    await _done({hasConflict: msg.toLowerCase().includes('conflitt'), hasCount: msg.includes('Ripristinabili'), msg});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # crea batch nel cestino, poi ricrea conflitto
        from tools.cleanup import delete_items
        delete_items(tmp_path)
        (tmp_path / "_tmp_conf.txt").write_text("nuovo", encoding="utf-8")
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=45000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("hasConflict") is True
    assert done.get("hasCount") is True
    assert (tmp_path / "_tmp_conf.txt").read_text(encoding="utf-8") == "nuovo"


def test_trash_empty_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    (tmp_path / "_tmp_trash.txt").write_text("x", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    _click('btnCleanupDelete');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    _click('dlgOk');
    await _wait(1500);
    // apri svuota cestino
    for (let i=0;i<30;i++){ const b=document.getElementById('btnTrashEmpty'); if(b && !b.hidden) break; await _wait(100); }
    _click('btnTrashEmpty');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    const preflight = _text('dlgMsg');
    _click('dlgOk');
    await _wait(1500);
    const txt = _text('diagnostica');
    await _done({ok: txt.includes('Cestino svuotato'), preflightHasBatch: preflight.toLowerCase().includes('batch'), preflightHasByte: preflight.toLowerCase().includes('byte')});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=45000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("preflightHasBatch") is True
    assert done.get("preflightHasByte") is True
    assert done.get("ok") is True


def test_archive_conflict_rename_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    (tmp_path / "Mia_export.zip").write_text("nuovo", encoding="utf-8")
    dest = tmp_path / "archivio_lezioni"
    dest.mkdir()
    (dest / "Mia_export.zip").write_text("vecchio", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    _click('btnArchiveExports');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    // dialog conflitti: OK = rinomina
    _click('dlgOk');
    await _wait(800);
    const txt = _text('diagnostica');
    await _done({ok: txt.includes('Archiviazione export completata'), txt});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=45000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("ok") is True
    # vecchio resta, nuovo rinominato
    assert (dest / "Mia_export.zip").read_text(encoding="utf-8") == "vecchio"
    moved = [p for p in dest.iterdir() if p.name != "Mia_export.zip"]
    assert len(moved) == 1
    assert moved[0].read_text(encoding="utf-8") == "nuovo"


def test_archive_conflict_skip_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    (tmp_path / "Mia_export.zip").write_text("nuovo", encoding="utf-8")
    dest = tmp_path / "archivio_lezioni"
    dest.mkdir()
    (dest / "Mia_export.zip").write_text("vecchio", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    _click('btnArchiveExports');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    // dialog conflitti: Extra = salta conflitti
    _click('dlgExtra');
    await _wait(800);
    const txt = _text('diagnostica');
    await _done({ok: txt.includes('Archiviazione export completata'), txt});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=45000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("ok") is True
    # conflitto saltato: vecchio resta, nuovo resta in root
    assert (dest / "Mia_export.zip").read_text(encoding="utf-8") == "vecchio"
    assert (tmp_path / "Mia_export.zip").read_text(encoding="utf-8") == "nuovo"


def test_archive_conflict_cancel_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    (tmp_path / "Mia_export.zip").write_text("nuovo", encoding="utf-8")
    dest = tmp_path / "archivio_lezioni"
    dest.mkdir()
    (dest / "Mia_export.zip").write_text("vecchio", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    _click('btnArchiveExports');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    // Annulla
    _click('dlgNo');
    await _wait(800);
    const txt = _text('diagnostica');
    await _done({cancelled: !txt.includes('Archiviazione export completata'), txt});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=45000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("cancelled") is True
    assert (tmp_path / "Mia_export.zip").exists()
    assert (dest / "Mia_export.zip").read_text(encoding="utf-8") == "vecchio"


def test_trash_detail_filter_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    from tools.cleanup import delete_items
    (tmp_path / "_tmp_a.txt").write_text("A", encoding="utf-8")
    (tmp_path / "_tmp_b.txt").write_text("B", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    for (let i=0;i<30;i++){ const b=document.getElementById('btnTrashDetail'); if(b && !b.hidden) break; await _wait(100); }
    // crea conflitto per A (il file B resta solo in cestino)
    const sel = document.getElementById('trashDetailFilter');
    if (sel) { sel.value = 'conflicts'; }
    _click('btnTrashDetail');
    await _wait(1200);
    const txt = _text('diagnostica');
    await _done({hasConflict: txt.includes('CONFLITTO'), hasB: txt.includes('_tmp_b.txt'), txt});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        delete_items(tmp_path)
        # ricrea solo A => A in conflitto, B no
        (tmp_path / "_tmp_a.txt").write_text("A2", encoding="utf-8")
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=45000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("hasConflict") is True
    # con filtro conflicts, B non deve comparire
    assert done.get("hasB") is False


def test_cleanup_delete_cancel_e2e(monkeypatch, tmp_path):
    eh.browser_or_skip()
    import panel, panel_ui
    (tmp_path / "_tmp_e2e.txt").write_text("x", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "CONFIG", {**panel.CONFIG, "pin_docente": ""})
    panel._STATE_CACHE.update(at=0.0, data=None)
    done = {}
    script = r'''
window.addEventListener('load', async () => {
  try {
    _click('btnCleanupDelete');
    for (let i=0;i<30;i++){ if(!document.getElementById('dlgOv').hidden) break; await _wait(100); }
    _click('dlgNo');
    await _wait(800);
    const txt = _text('diagnostica');
    await _done({cancelled: !txt.includes('Pulizia completata'), dialogClosed: document.getElementById('dlgOv').hidden});
  } catch(e) { await _done({error: String(e)}); }
});
'''
    html = eh.harness_html(panel_ui, script)
    csp = eh.harness_csp(panel_ui, script)

    class H(panel.PanelHandler):
        pass

    eh.install_harness_handler(H, html, csp)
    eh.install_done_handler(H, done)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    panel.RUNTIME_PORT = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        eh.run_chrome(f"http://127.0.0.1:{srv.server_port}/harness.html", timeout_ms=30000)
    finally:
        srv.shutdown()
    assert done.get("error") is None
    assert done.get("cancelled") is True
    assert done.get("dialogClosed") is True
    assert (tmp_path / "_tmp_e2e.txt").exists()
