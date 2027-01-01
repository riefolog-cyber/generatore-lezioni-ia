# -*- coding: utf-8 -*-
"""Lezione mostrata in classe: quale lezione vedono gli alunni via LAN.

Il docente sceglie UNA lezione dal pannello; il QR/pagina LAN rimanda
diretto a quella (completa, tutti i moduli). File atomico + robusto:
se manca o non è valido -> nessuna lezione condivisa (hub normale).

(Il timer di classe sincronizzato è stato rimosso: il player non chiama il
server e il conto alla rovescia non avrebbe modo di arrivare agli studenti.)
"""
import json
import threading
from pathlib import Path

try:
    from common import write_text_atomic
except ImportError:  # importato come pacchetto tools.shared_lesson
    from tools.common import write_text_atomic

# read-modify-write serializzato: due schede che cambiano la lezione insieme
# non devono perdere l'aggiornamento dell'altra (e su Windows due replace
# contemporanei dello stesso file danno PermissionError).
_STATO_LOCK = threading.RLock()


def _path(base: Path) -> Path:
    return Path(base) / "stato" / "lezione_in_classe.json"


def _leggi(base: Path) -> dict:
    """Stato grezzo dal file; `{}` se manca, illeggibile o non è un oggetto."""
    try:
        with _STATO_LOCK:
            raw = json.loads(_path(base).read_text(encoding="utf-8"))
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def _scrivi(base: Path, stato: dict) -> None:
    # write_text_atomic: temp univoco, fsync e replace atomico. Prima il file
    # .tmp aveva nome fisso: due schede che condividevano insieme potevano
    # sovrascriversi il temporaneo e lasciare un JSON troncato o un residuo.
    with _STATO_LOCK:
        p = _path(base)
        p.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(p, json.dumps(stato, ensure_ascii=False))


def _lesson_path(base: Path, name: str):
    """Cartella lezione o file HTML singolo in radice o in lezioni/."""
    name = str(name or "").strip()
    if not name or "\x00" in name or "/" in name or "\\" in name or ".." in name:
        return None
    root = Path(base).resolve()
    roots = [root]
    sub = root / "lezioni"
    if sub.is_dir():
        roots.append(sub)
    for parent in roots:
        try:
            lesson = (parent / name).resolve()
            # niente symlink o scorciatoie che escono dalla cartella del progetto
            if lesson.parent != parent.resolve() or lesson.is_symlink():
                continue
            if lesson.is_dir() and (lesson / "index.html").is_file():
                return lesson
            if lesson.is_file() and lesson.name.endswith("_singola.html"):
                return lesson
        except Exception:
            continue
    return None


def _lesson_dir(base: Path, name: str):
    """Cartella della lezione in radice o in lezioni/, o None se non valida."""
    lesson = _lesson_path(base, name)
    return lesson if lesson is not None and lesson.is_dir() else None


def _nome_valido(base: Path, name: str) -> bool:
    return _lesson_path(base, name) is not None


def get_shared(base: Path):
    """Nome della lezione condivisa, o '' se nessuna / non valida."""
    name = str(_leggi(base).get("lesson") or "").strip()
    return name if _nome_valido(base, name) else ""


def set_shared(base: Path, name: str):
    """Imposta (o azzera con '') la lezione condivisa. Ritorna il nome attivo."""
    name = (name or "").strip()
    if name and not _nome_valido(base, name):
        raise ValueError("Lezione non trovata.")
    with _STATO_LOCK:
        stato = _leggi(base)
        stato["lesson"] = name
        _scrivi(base, stato)
    return name
