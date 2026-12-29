# -*- coding: utf-8 -*-
"""Elenco e cancellazione sicura di file temporanei/rigenerabili del progetto.

La scansione e' un'allowlist chiusa: solo percorsi generati dall'app o dalle
lavorazioni (temporanei, cache, report esportati, log residui in root). Non
tocca mai lezioni, config, archivio lezioni o sorgenti. La cancellazione
rilancia la stessa scansione sul server e non accetta percorsi dal client.
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT_PATTERNS = (
    ("_tmp*", "temporaneo", "file temporaneo di lavoro"),
    ("_incollato_*.txt", "temporaneo", "testo incollato non ripulito"),
    ("prova_*.py", "temporaneo", "script di prova"),
    ("*.err", "temporaneo", "stderr di processi in background"),
    ("out.json", "temporaneo", "output di prova"),
    ("report_classe.csv", "report", "report esportato (rigenerabile)"),
    ("report_classe.html", "report", "report esportato (rigenerabile)"),
    (".9router.log", "log/stato", "log residuo in root (migra in logs/)"),
)

ROOT_NAMES = (
    (".pytest_cache", "cache", "cache test (rigenerabile)"),
    (".ruff_cache", "cache", "cache lint (rigenerabile)"),
    (".mypy_cache", "cache", "cache type-check (rigenerabile)"),
    ("__pycache__", "cache", "bytecode Python (rigenerabile)"),
    (".coverage", "cache", "report coverage (rigenerabile)"),
    ("htmlcov", "cache", "report coverage HTML (rigenerabile)"),
    ("pytestdebug.log", "temporaneo", "log debug pytest (rigenerabile)"),
    (".cloud-attachments", "temporaneo", "allegati temporanei di sessione"),
    (".freebuff", "temporaneo", "file temporanei di sessione"),
)

PYCACHE_ROOTS = ("src", "tools", "tests", "config")
ARCHIVES = ("archivio_lezioni", "archivio_backup")


def path_safety_error(base, src):
    """None se `src` e' un percorso reale sotto `base`, altrimenti messaggio.

    Rifiuta symlink e percorsi risolti fuori dalla cartella progetto.
    """
    base = Path(base)
    src = Path(src)
    root = base.resolve()
    if src.is_symlink():
        return "collegamento simbolico ignorato"
    try:
        resolved = src.resolve()
    except OSError:
        resolved = src.absolute()
    if resolved == root or not resolved.is_relative_to(root):
        return "percorso fuori dalla cartella progetto"
    return None


def scan(base):
    """Restituisce gli elementi rigenerabili/temporanei trovati in `base`."""
    base = Path(base)
    items = []

    def add(path, category, note=""):
        try:
            if path.is_file():
                size = path.stat().st_size
            else:
                size = sum(f.stat().st_size for f in path.rglob("*")
                           if f.is_file())
        except OSError:
            size = None
        try:
            rel = str(path.relative_to(base))
        except ValueError:
            rel = str(path)
        items.append({"path": rel, "category": category,
                      "size": size, "note": note})

    for pattern, category, note in ROOT_PATTERNS:
        for p in sorted(base.glob(pattern)):
            if p.exists():
                add(p, category, note)
    for name, category, note in ROOT_NAMES:
        p = base / name
        if p.exists():
            add(p, category, note)
    for top in PYCACHE_ROOTS:
        root = base / top
        if root.exists():
            for p in sorted(root.rglob("__pycache__")):
                add(p, "cache", "bytecode Python (rigenerabile)")
    for name in ARCHIVES:
        p = base / name
        if p.exists():
            add(p, "export/archivio",
                "archivio esportato (controlla prima di eliminare)")
    seen = set()
    uniq = []
    for it in items:
        if it["path"] in seen:
            continue
        seen.add(it["path"])
        uniq.append(it)
    return uniq


def summarize(items):
    """Riepilogo: archivi sono mostrati ma non eliminati da delete_items."""
    deletable = [it for it in items if it.get("category") != "export/archivio"]
    kept = [it for it in items if it.get("category") == "export/archivio"]
    return {
        "count": len(items),
        "total_bytes": sum((it.get("size") or 0) for it in items),
        "deletable_count": len(deletable),
        "deletable_bytes": sum((it.get("size") or 0) for it in deletable),
        "kept_count": len(kept),
        "kept_bytes": sum((it.get("size") or 0) for it in kept),
    }


def output_summary(base):
    """Conteggi delle lezioni in root (legacy) e in lezioni/."""
    base = Path(base)
    lez_dir = base / "lezioni"
    return {
        "root_lessons": sorted(p.name for p in base.glob("*_lesson") if p.is_dir()),
        "root_singles": sorted(p.name for p in base.glob("*_singola.html") if p.is_file()),
        "lezioni_lessons": sorted(p.name for p in lez_dir.glob("*_lesson")
                                  if p.is_dir()) if lez_dir.is_dir() else [],
        "lezioni_singles": sorted(p.name for p in lez_dir.glob("*_singola.html")
                                  if p.is_file()) if lez_dir.is_dir() else [],
    }


def _trash_root(base):
    return Path(base) / "stato" / "_trash"


def _trash_latest_file(base):
    return _trash_root(base) / "latest.json"


def _safe_relpath(rel):
    rel = str(rel or "").replace("\\", "/").strip()
    if not rel or rel.startswith("/") or rel.startswith("../") or "/../" in f"/{rel}/":
        return None
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    return "/".join(parts)


def _read_json(path, default):
    try:
        import json
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path, data):
    import json
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def trash_info(base):
    """Info sull'ultimo cestino ripristinabile (se presente)."""
    base = Path(base)
    info = _read_json(_trash_latest_file(base), None)
    if not isinstance(info, dict):
        return None
    batch = str(info.get("batch") or "")
    if not batch or "/" in batch or "\\" in batch or ".." in batch:
        return None
    batch_dir = _trash_root(base) / batch
    manifest = _read_json(batch_dir / "manifest.json", None)
    if not batch_dir.exists() or not isinstance(manifest, dict):
        return None
    items = manifest.get("items") or []
    return {
        "batch": batch,
        "count": len(items),
        "bytes": sum((it.get("size") or 0) for it in items if isinstance(it, dict)),
        "created_at": manifest.get("created_at"),
    }


def _remove_trash_batch(base, batch):
    base = Path(base)
    batch = str(batch or "")
    if not batch or "/" in batch or "\\" in batch or ".." in batch:
        return
    batch_dir = _trash_root(base) / batch
    root = _trash_root(base).resolve()
    try:
        if batch_dir.exists():
            resolved = batch_dir.resolve()
            if resolved == root or not resolved.is_relative_to(root):
                return
            if batch_dir.is_symlink():
                batch_dir.unlink()
            else:
                shutil.rmtree(batch_dir)
    except OSError:
        return


def delete_items(base):
    """Sposta nel cestino gli elementi di `scan(base)` tranne gli archivi.

    Nessun percorso arriva dal client: si ricalcola l'allowlist sul server.
    I collegamenti simbolici vengono ignorati per non seguire mai un bersaglio
    esterno alla cartella del progetto. Un solo livello di undo: il batch
    precedente viene rimosso quando ne viene creato uno nuovo.
    """
    import time
    base = Path(base)
    deleted = []
    kept = []
    errors = []
    removed_bytes = 0
    moved_items = []
    batch = time.strftime("%Y%m%d-%H%M%S")
    batch_dir = _trash_root(base) / batch
    planned = []
    for it in scan(base):
        rel = it["path"]
        if it["category"] == "export/archivio":
            kept.append(rel)
            continue
        planned.append(it)
    prev = _read_json(_trash_latest_file(base), None)
    if isinstance(prev, dict) and prev.get("batch"):
        _remove_trash_batch(base, prev.get("batch"))
    for it in planned:
        rel = it["path"]
        src = base / rel
        safe_rel = _safe_relpath(rel)
        try:
            if not src.exists() and not src.is_symlink():
                # gia' sparito tra scansione e cancellazione: niente da fare
                continue
            err = path_safety_error(base, src)
            if err:
                errors.append({"path": rel, "error": err})
                continue
            if not safe_rel:
                errors.append({"path": rel, "error": "percorso non valido"})
                continue
            if not src.exists():
                continue
            dst = batch_dir / safe_rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists() or dst.is_symlink():
                errors.append({"path": rel, "error": "destinazione cestino gia' esistente"})
                continue
            shutil.move(str(src), str(dst))
            deleted.append(rel)
            removed_bytes += it.get("size") or 0
            moved_items.append({"path": rel, "size": it.get("size"), "category": it.get("category")})
        except OSError as e:
            errors.append({"path": rel, "error": str(e)[:120]})
    trash = None
    if moved_items:
        manifest = {"batch": batch, "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "items": moved_items}
        _write_json(batch_dir / "manifest.json", manifest)
        _write_json(_trash_latest_file(base), {"batch": batch, "created_at": manifest["created_at"]})
        trash = {"batch": batch, "count": len(moved_items)}
    else:
        # nessun elemento spostato: non lasciare cartella vuota
        try:
            if batch_dir.exists() and not any(batch_dir.iterdir()):
                batch_dir.rmdir()
        except OSError:
            pass
    return {"deleted": deleted, "moved_to_trash": deleted, "kept": kept, "errors": errors,
            "removed_bytes": removed_bytes, "trash": trash, "undo_available": trash_info(base) is not None}


def undo_last_cleanup(base):
    """Ripristina l'ultimo batch di pulizia dal cestino."""
    base = Path(base)
    info = _read_json(_trash_latest_file(base), None)
    if not isinstance(info, dict) or not info.get("batch"):
        return {"ok": False, "error": "Nessuna pulizia da annullare."}
    batch = str(info.get("batch") or "")
    if "/" in batch or "\\" in batch or ".." in batch:
        return {"ok": False, "error": "Riferimento cestino non valido."}
    batch_dir = _trash_root(base) / batch
    manifest = _read_json(batch_dir / "manifest.json", None)
    if not isinstance(manifest, dict):
        return {"ok": False, "error": "Manifest cestino mancante o non valido."}
    restored = []
    errors = []
    for it in manifest.get("items") or []:
        if not isinstance(it, dict):
            continue
        rel = _safe_relpath(it.get("path"))
        if not rel:
            errors.append({"path": str(it.get("path") or ""), "error": "percorso non valido"})
            continue
        src = batch_dir / rel
        dst = base / rel
        try:
            err = path_safety_error(base, dst)
            if err:
                errors.append({"path": rel, "error": err})
                continue
            if not src.exists() and not src.is_symlink():
                errors.append({"path": rel, "error": "elemento nel cestino non trovato"})
                continue
            if dst.exists() or dst.is_symlink():
                errors.append({"path": rel, "error": "destinazione gia' esistente"})
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            restored.append(rel)
        except OSError as e:
            errors.append({"path": rel, "error": str(e)[:120]})
    # pulizia batch se vuoto
    try:
        if batch_dir.exists():
            # rimuovi manifest e cartelle vuote
            mf = batch_dir / "manifest.json"
            if mf.exists():
                mf.unlink()
            for p in sorted(batch_dir.rglob("*"), reverse=True):
                if p.is_dir():
                    try:
                        p.rmdir()
                    except OSError:
                        pass
            try:
                batch_dir.rmdir()
            except OSError:
                pass
        latest = _trash_latest_file(base)
        if latest.exists():
            latest.unlink()
    except OSError:
        pass
    remaining = trash_info(base)
    return {"ok": True, "restored": restored, "errors": errors,
            "batch": batch, "undo_available": remaining is not None}
