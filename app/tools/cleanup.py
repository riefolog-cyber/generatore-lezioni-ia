# -*- coding: utf-8 -*-
"""Elenco e cancellazione sicura di file temporanei/rigenerabili del progetto.

La scansione e' un'allowlist chiusa: solo percorsi generati dall'app o dalle
lavorazioni (temporanei, cache, report esportati, log residui in root). Non
tocca mai lezioni, config, archivio lezioni o sorgenti. La cancellazione
rilancia la stessa scansione sul server e non accetta percorsi dal client.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

try:  # importato come tools.cleanup
    from .common import config_path
except ImportError:  # tools/ e' in sys.path
    from common import config_path  # type: ignore[no-redef]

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


ALLOWED_ONLY = {"cache", "temp"}


def scan(base, only=None):
    """Restituisce gli elementi rigenerabili/temporanei trovati in `base`.

    `only="cache"` limita alle sole cache (nessun report/temporaneo/archivio).
    """
    base = Path(base)
    only = str(only or "").strip().lower() or None
    if only and only not in ALLOWED_ONLY:
        raise ValueError(f"Filtro pulizia non valido: {only}")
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
        cat = it.get("category")
        if only == "cache" and cat != "cache":
            continue
        if only == "temp" and cat in {"cache", "export/archivio"}:
            continue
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


def _trash_policy(base):
    keep_batches = 2
    keep_days = 30
    auto_prune = True
    try:
        cfg = json.loads(config_path(base).read_text(encoding="utf-8"))
        keep_batches = max(1, min(20, int(cfg.get("trash_keep_batches", keep_batches))))
        keep_days = max(1, min(365, int(cfg.get("trash_keep_days", keep_days))))
        ap = cfg.get("trash_auto_prune", auto_prune)
        if isinstance(ap, str):
            ap = ap.strip().lower() in {"1", "true", "yes", "on"}
        auto_prune = bool(ap)
    except Exception:
        pass
    return keep_batches, keep_days, auto_prune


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
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path, data):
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
    total_bytes, batches = _trash_totals(base)
    return {
        "batch": batch,
        "count": len(items),
        "bytes": sum((it.get("size") or 0) for it in items if isinstance(it, dict)),
        "created_at": manifest.get("created_at"),
        "total_bytes": total_bytes,
        "batches": batches,
    }


def _trash_totals(base):
    root = _trash_root(Path(base))
    if not root.exists():
        return 0, 0
    total = 0
    batches = 0
    for p in root.iterdir():
        if not p.is_dir():
            continue
        batches += 1
        try:
            total += sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
        except OSError:
            pass
    return total, batches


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

def _prune_trash(base, keep_latest=None):
    base = Path(base)
    keep_batches, keep_days, _auto = _trash_policy(base)
    root = _trash_root(base)
    if not root.exists():
        return
    latest = _read_json(_trash_latest_file(base), {})
    latest_batch = str((latest or {}).get("batch") or "")
    batches = [p for p in root.iterdir() if p.is_dir()]
    batches.sort(key=lambda p: p.name, reverse=True)
    now = __import__("time").time()
    keep = set()
    for idx, p in enumerate(batches[:keep_batches]):
        keep.add(p.name)
    if keep_latest:
        keep.add(keep_latest)
    if latest_batch:
        keep.add(latest_batch)
    for idx, p in enumerate(batches):
        name = p.name
        age_days = None
        try:
            age_days = (now - p.stat().st_mtime) / 86400
        except OSError:
            age_days = None
        too_old = age_days is not None and age_days > keep_days
        over_count = name not in keep and idx >= keep_batches
        if too_old or over_count:
            _remove_trash_batch(base, name)
    # rivaluta latest
    latest = _read_json(_trash_latest_file(base), {})
    latest_batch = str((latest or {}).get("batch") or "")
    if latest_batch and not (_trash_root(base) / latest_batch).exists():
        remaining = [p for p in _trash_root(base).iterdir() if p.is_dir()] if _trash_root(base).exists() else []
        remaining.sort(key=lambda p: p.name, reverse=True)
        if remaining:
            mf = _read_json(remaining[0] / "manifest.json", {})
            _write_json(_trash_latest_file(base), {"batch": remaining[0].name,
                        "created_at": (mf or {}).get("created_at")})
        else:
            try:
                _trash_latest_file(base).unlink()
            except OSError:
                pass



def delete_items(base, only=None):
    """Sposta nel cestino gli elementi di `scan(base)` tranne gli archivi.

    Nessun percorso arriva dal client: si ricalcola l'allowlist sul server.
    I collegamenti simbolici vengono ignorati per non seguire mai un bersaglio
    esterno alla cartella del progetto. Mantiene batch secondo policy
    (trash_keep_batches/trash_keep_days) e consente undo dell'ultimo.
    """
    import time
    base = Path(base)
    only = str(only or "").strip().lower() or None
    if only and only not in ALLOWED_ONLY:
        raise ValueError(f"Filtro pulizia non valido: {only}")
    deleted = []
    kept = []
    errors = []
    removed_bytes = 0
    moved_items = []
    batch = time.strftime("%Y%m%d-%H%M%S")
    batch_dir = _trash_root(base) / batch
    planned = []
    for it in scan(base, only=only):
        rel = it["path"]
        if it["category"] == "export/archivio":
            kept.append(rel)
            continue
        planned.append(it)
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
    _keep_b, _keep_d, auto_prune = _trash_policy(base)
    if moved_items:
        manifest = {"schema": 1, "batch": batch, "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "items": moved_items, "only": only}
        _write_json(batch_dir / "manifest.json", manifest)
        _write_json(_trash_latest_file(base), {"batch": batch, "created_at": manifest["created_at"]})
        trash = {"batch": batch, "count": len(moved_items)}
        if auto_prune:
            _prune_trash(base, keep_latest=batch)
    else:
        try:
            if batch_dir.exists() and not any(batch_dir.iterdir()):
                batch_dir.rmdir()
        except OSError:
            pass
        if auto_prune:
            _prune_trash(base)
    invalidate_space_summary_cache()
    return {"deleted": deleted, "moved_to_trash": deleted, "kept": kept, "errors": errors,
            "removed_bytes": removed_bytes, "trash": trash,
            "undo_available": trash_info(base) is not None, "only": only}


def list_trash_batches(base):
    base = Path(base)
    _keep_b, _keep_d, auto_prune = _trash_policy(base)
    if auto_prune:
        _prune_trash(base)
    root = _trash_root(base)
    out = []
    if not root.exists():
        return out
    for p in sorted(root.iterdir(), reverse=True):
        if not p.is_dir():
            continue
        mf = _read_json(p / "manifest.json", {})
        items = (mf or {}).get("items") or []
        out.append({"batch": p.name, "created_at": (mf or {}).get("created_at"),
                    "count": len(items),
                    "bytes": sum((it.get("size") or 0) for it in items if isinstance(it, dict)),
                    "only": (mf or {}).get("only") or ""})
    return out


def empty_trash(base):
    base = Path(base)
    root = _trash_root(base)
    removed = 0
    errors = []
    malformed = []
    if root.exists():
        for p in sorted(root.iterdir()):
            if p.is_dir():
                mf = _read_json(p / "manifest.json", None)
                ok_m, _err = _valid_manifest(mf)
                if not ok_m:
                    malformed.append(p.name)
                try:
                    _remove_trash_batch(base, p.name)
                    removed += 1
                except Exception as e:  # noqa: BLE001
                    errors.append({"path": p.name, "error": str(e)[:120]})
        try:
            latest = _trash_latest_file(base)
            if latest.exists():
                latest.unlink()
        except OSError:
            pass
    invalidate_space_summary_cache()
    return {"ok": not errors, "removed_batches": removed, "errors": errors,
            "malformed_batches": malformed,
            "undo_available": trash_info(base) is not None}


def _safe_batch_name(batch):
    batch = str(batch or "")
    if not batch or "/" in batch or "\\" in batch or ".." in batch:
        return None
    import re
    if not re.fullmatch(r"[A-Za-z0-9._-]+", batch):
        return None
    return batch


def _valid_manifest(manifest):
    if not isinstance(manifest, dict):
        return False, "Manifest cestino mancante o non valido."
    schema = manifest.get("schema")
    if schema is not None and schema not in (1,):
        return False, "Schema manifest cestino non supportato."
    items = manifest.get("items")
    if not isinstance(items, list):
        return False, "Manifest cestino non valido (items)."
    for it in items:
        if not isinstance(it, dict):
            return False, "Manifest cestino non valido (item)."
        if not isinstance(it.get("path"), str) or not it.get("path"):
            return False, "Manifest cestino non valido (path)."
    return True, "" 


def trash_batch_detail(base, batch, limit=None, only=None):
    """Dettaglio read-only di un batch cestino (nessuna modifica)."""
    base = Path(base)
    batch = _safe_batch_name(batch)
    if not batch:
        return {"ok": False, "error": "Riferimento cestino non valido."}
    batch_dir = _trash_root(base) / batch
    manifest = _read_json(batch_dir / "manifest.json", None)
    ok, err = _valid_manifest(manifest)
    if not ok:
        return {"ok": False, "error": err}
    only = str(only or "").strip().lower()
    if only and only not in {"conflicts", "missing"}:
        return {"ok": False, "error": "Filtro dettaglio cestino non valido."}
    try:
        limit_n = max(1, min(1000, int(limit))) if limit is not None and str(limit) != "" else None
    except (TypeError, ValueError):
        return {"ok": False, "error": "Limite dettaglio cestino non valido."}
    items = []
    conflicts = 0
    missing = 0
    for it in manifest.get("items") or []:
        if not isinstance(it, dict):
            continue
        rel = _safe_relpath(it.get("path"))
        if not rel:
            continue
        entry = {"path": rel, "category": it.get("category"), "size": it.get("size")}
        src = batch_dir / rel
        dst = base / rel
        entry["in_trash"] = src.exists() and not src.is_symlink()
        entry["conflict"] = dst.exists() or dst.is_symlink()
        if entry["conflict"]:
            conflicts += 1
        if not entry["in_trash"]:
            missing += 1
        if only == "conflicts" and not entry["conflict"]:
            continue
        if only == "missing" and entry["in_trash"]:
            continue
        items.append(entry)
    total = len(items)
    if limit_n is not None:
        items = items[:limit_n]
    return {"ok": True, "batch": batch, "created_at": manifest.get("created_at"),
            "only": manifest.get("only") or "", "count": total, "items": items,
            "shown": len(items), "truncated": total > len(items),
            "conflicts": conflicts, "missing": missing,
            "schema": manifest.get("schema"), "filter": only}


def preview_undo(base, batch=None):
    """Preflight ripristino: nessuna modifica."""
    base = Path(base)
    if batch:
        batch = _safe_batch_name(batch)
        if not batch:
            return {"ok": False, "error": "Riferimento cestino non valido."}
    else:
        info = _read_json(_trash_latest_file(base), None)
        if not isinstance(info, dict) or not info.get("batch"):
            return {"ok": False, "error": "Nessuna pulizia da annullare."}
        batch = _safe_batch_name(info.get("batch"))
        if not batch:
            return {"ok": False, "error": "Riferimento cestino non valido."}
    detail = trash_batch_detail(base, batch)
    if not detail.get("ok"):
        return detail
    conflicts = [it for it in detail["items"] if it.get("conflict")]
    missing = [it for it in detail["items"] if not it.get("in_trash")]
    restorable = [it for it in detail["items"] if it.get("in_trash") and not it.get("conflict")]
    return {"ok": True, "batch": batch, "count": detail["count"],
            "restorable": len(restorable), "conflicts": conflicts,
            "missing": [it["path"] for it in missing],
            "items": detail["items"]}


_SPACE_CACHE = {"at": 0.0, "key": None, "data": None}

def invalidate_space_summary_cache():
    _SPACE_CACHE.update(at=0.0, key=None, data=None)


def space_summary(base, ttl_s=15):
    """Riepilogo read-only spazio recuperabile/gestibile (nessuna modifica)."""
    import time as _t
    base = Path(base)
    key = str(base)
    now = _t.time()
    c = _SPACE_CACHE
    if c.get("data") is not None and c.get("key") == key and (now - float(c.get("at") or 0)) < ttl_s:
        return dict(c["data"])
    data = _space_summary_uncached(base)
    _SPACE_CACHE.update(at=now, key=key, data=data)
    return dict(data)


def _space_summary_uncached(base):
    """Riepilogo read-only spazio recuperabile/gestibile (nessuna modifica)."""
    base = Path(base)
    items = scan(base)
    preview = summarize(items)
    trash_bytes, trash_batches = _trash_totals(base)
    # count elementi da manifest (read-only, no prune)
    trash_count = 0
    root = _trash_root(base)
    if root.exists():
        for p in root.iterdir():
            if not p.is_dir():
                continue
            mf = _read_json(p / "manifest.json", {})
            its = (mf or {}).get("items") or []
            trash_count += len(its)
    archive_items = []
    for p in sorted(base.glob("*_export.zip")):
        archive_items.append(p)
    for name in ("report_classe.csv", "report_classe.html"):
        pp = base / name
        if pp.exists():
            archive_items.append(pp)
    arc = base / "archivio_backup"
    if arc.exists():
        archive_items.append(arc)
    arc_bytes = 0
    for src in archive_items:
        try:
            arc_bytes += src.stat().st_size if src.is_file() else sum(f.stat().st_size for f in src.rglob("*") if f.is_file())
        except OSError:
            pass
    return {"ok": True,
            "cleanup": {"count": preview.get("count", 0), "total_bytes": preview.get("total_bytes", 0),
                        "deletable_count": preview.get("deletable_count", 0), "deletable_bytes": preview.get("deletable_bytes", 0)},
            "trash": {"batches": trash_batches, "total_bytes": trash_bytes, "total_count": trash_count},
            "archives": {"count": len(archive_items), "total_bytes": arc_bytes}}


def undo_last_cleanup(base, batch=None):
    """Ripristina un batch di pulizia dal cestino (default: ultimo)."""
    base = Path(base)
    if batch:
        batch = _safe_batch_name(batch)
        if not batch:
            return {"ok": False, "error": "Riferimento cestino non valido."}
    else:
        info = _read_json(_trash_latest_file(base), None)
        if not isinstance(info, dict) or not info.get("batch"):
            return {"ok": False, "error": "Nessuna pulizia da annullare."}
        batch = _safe_batch_name(info.get("batch"))
        if not batch:
            return {"ok": False, "error": "Riferimento cestino non valido."}
    batch_dir = _trash_root(base) / batch
    manifest = _read_json(batch_dir / "manifest.json", None)
    ok, err = _valid_manifest(manifest)
    if not ok:
        return {"ok": False, "error": err}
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
            if src.is_symlink():
                errors.append({"path": rel, "error": "rifiutato: symlink nel cestino"})
                continue
            if not src.exists():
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
        # aggiorna latest al batch piu recente rimasto
        remaining_batches = list_trash_batches(base)
        latest = _trash_latest_file(base)
        if remaining_batches:
            _write_json(latest, {"batch": remaining_batches[0]["batch"],
                                 "created_at": remaining_batches[0].get("created_at")})
        elif latest.exists():
            latest.unlink()
    except OSError:
        pass
    remaining = trash_info(base)
    invalidate_space_summary_cache()
    return {"ok": True, "restored": restored, "errors": errors,
            "batch": batch, "undo_available": remaining is not None,
            "batches": list_trash_batches(base)}
