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


def delete_items(base):
    """Elimina gli elementi di `scan(base)` tranne gli archivi.

    Nessun percorso arriva dal client: si ricalcola l'allowlist sul server.
    I collegamenti simbolici vengono ignorati per non seguire mai un bersaglio
    esterno alla cartella del progetto.
    """
    base = Path(base)
    deleted = []
    kept = []
    errors = []
    removed_bytes = 0
    for it in scan(base):
        rel = it["path"]
        if it["category"] == "export/archivio":
            kept.append(rel)
            continue
        src = base / rel
        try:
            if not src.exists() and not src.is_symlink():
                # gia' sparito tra scansione e cancellazione: niente da fare
                continue
            err = path_safety_error(base, src)
            if err:
                errors.append({"path": rel, "error": err})
                continue
            if not src.exists():
                continue
            if src.is_dir():
                shutil.rmtree(src)
            else:
                src.unlink()
            deleted.append(rel)
            removed_bytes += it.get("size") or 0
        except OSError as e:
            errors.append({"path": rel, "error": str(e)[:120]})
    return {"deleted": deleted, "kept": kept, "errors": errors,
            "removed_bytes": removed_bytes}
