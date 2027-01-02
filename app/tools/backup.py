# -*- coding: utf-8 -*-
"""Backup automatici delle lezioni prima delle operazioni distruttive.

Prima di rinomina, archiviazione, eliminazione, rigenerazione del player o
rigenerazione della lezione, la cartella viene salvata in uno ZIP dentro
`stato/backup/`. Cosi' un errore o una scelta sbagliata si puo' annullare
senza perdere il lavoro. I backup sono limitati: si tengono gli ultimi
`PER_LEZIONE` per ogni lezione e al massimo `MAX_BACKUP` in totale.

Il backup non deve mai bloccare l'operazione principale: ogni funzione e'
best-effort e, in caso di errore, lascia fare l'operazione.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
import zipfile
from pathlib import Path

MAX_BACKUP = 40
PER_LEZIONE = 3


def _backup_root(base):
    return Path(base) / "stato" / "backup"


def _safe_lesson_name(name):
    return bool(re.fullmatch(r"\w[\w \-]{0,99}_lesson", str(name or "")))


def _recenti(root):
    """Coppie (percorso, stat) dei backup ZIP, dal piu' recente."""
    out = []
    try:
        with os.scandir(root) as it:
            for e in it:
                try:
                    if e.name.endswith(".zip") and e.is_file():
                        out.append((Path(e.path), e.stat()))
                except OSError:
                    pass
    except OSError:
        return []
    out.sort(key=lambda x: x[1].st_mtime, reverse=True)
    return out


def _prune(root):
    """Tiene gli ultimi PER_LEZIONE backup per lezione e MAX_BACKUP totali."""
    per_lesson = {}
    rimasti = 0
    for p, _ in _recenti(root):
        lezione = p.name.split("__", 1)[0]
        per_lesson[lezione] = per_lesson.get(lezione, 0) + 1
        if per_lesson[lezione] > PER_LEZIONE or rimasti >= MAX_BACKUP:
            try:
                p.unlink()
            except OSError:
                pass
        else:
            rimasti += 1


def snapshot_lesson(base, lesson_dir, reason="auto"):
    """Salva la cartella lezione in uno ZIP. Ritorna il percorso o None."""
    path = None
    try:
        base = Path(base)
        lesson_dir = Path(lesson_dir)
        if not lesson_dir.is_dir() or not _safe_lesson_name(lesson_dir.name):
            return None
        try:
            lesson_dir.resolve().relative_to(base.resolve())
        except (OSError, ValueError):
            return None
        motivo = re.sub(r"[^a-z0-9]+", "_", str(reason or "auto").lower()).strip("_")[:20] or "auto"
        root = _backup_root(base)
        root.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = root / f"{lesson_dir.name}__{stamp}__{motivo}.zip"
        n = 2
        while path.exists():
            path = root / f"{lesson_dir.name}__{stamp}__{motivo}-{n}.zip"
            n += 1
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(lesson_dir.rglob("*")):
                if p.is_file() and not p.is_symlink():
                    zf.write(p, str(Path(lesson_dir.name) / p.relative_to(lesson_dir)))
        _prune(root)
        return path
    except Exception:  # noqa: BLE001 - il backup non deve bloccare l'operazione
        try:
            if path is not None:
                path.unlink(missing_ok=True)
        except OSError:
            pass
        return None


def list_backups(base):
    """Elenco dei backup dal piu' recente, con metadati leggeri."""
    out = []
    for p, st in _recenti(_backup_root(base)):
        parti = p.stem.split("__")
        out.append({
            "file": p.name,
            "lesson": parti[0] if parti else "",
            "created": st.st_mtime,
            "reason": parti[2] if len(parti) > 2 else "",
            "size": st.st_size,
        })
    return out


def _unique_destination(parent, name):
    parent = Path(parent)
    if not (parent / name).exists():
        return parent / name
    stem = name[:-7] if name.endswith("_lesson") else name
    for n in range(2, 1000):
        cand = f"{stem} ({n})_lesson"
        if not (parent / cand).exists():
            return parent / cand
    raise ValueError("Esistono gia' troppe copie con questo nome.")


def restore_backup(base, backup_name):
    """Ripristina un backup in lezioni/ (o in radice se lezioni/ non esiste).

    Ritorna {"ok": True, "name": ...}. Solleva ValueError se il backup non
    esiste o il contenuto non e' valido.
    """
    base = Path(base)
    name = str(backup_name or "")
    if not name or "/" in name or "\\" in name or ".." in name or not name.endswith(".zip"):
        raise ValueError("Riferimento backup non valido.")
    src = _backup_root(base) / name
    if not src.is_file():
        raise ValueError("Backup non trovato.")
    tmp = Path(tempfile.mkdtemp(prefix=".restore_backup_", dir=str(base / "stato")))
    try:
        with zipfile.ZipFile(src) as zf:
            for info in zf.infolist():
                arc = info.filename.replace("\\", "/")
                parts = [p for p in arc.strip("/").split("/") if p]
                if not parts or any(p in ("..", ".") for p in parts) or ":" in parts[0]:
                    raise ValueError("Backup non valido: percorso non sicuro.")
                dest = (tmp / Path(*parts)).resolve()
                dest.relative_to(tmp.resolve())
                if info.is_dir():
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as fin, open(dest, "wb") as fout:
                    shutil.copyfileobj(fin, fout)
        cartelle = [p for p in tmp.iterdir() if p.is_dir() and p.name.endswith("_lesson")]
        if len(cartelle) != 1:
            raise ValueError("Backup non valido: manca la cartella della lezione.")
        lezione = cartelle[0]
        lez = base / "lezioni"
        destinazione = lez if lez.is_dir() else base
        destinazione.mkdir(parents=True, exist_ok=True)
        out = _unique_destination(destinazione, lezione.name)
        shutil.move(str(lezione), str(out))
        return {"ok": True, "name": out.name, "from": name}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


__all__ = ["snapshot_lesson", "list_backups", "restore_backup",
           "MAX_BACKUP", "PER_LEZIONE"]
