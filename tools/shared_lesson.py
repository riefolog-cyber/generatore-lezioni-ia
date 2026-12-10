# -*- coding: utf-8 -*-
"""Lezione mostrata in classe: quale lezione vedono gli alunni via LAN.

Il docente sceglie UNA lezione dal pannello; il QR/pagina LAN rimanda
diretto a quella (completa, tutti i moduli). File atomico + robusto:
se manca o non è valido -> nessuna lezione condivisa (hub normale).

(Il timer di classe sincronizzato è stato rimosso: il player non chiama il
server e il conto alla rovescia non avrebbe modo di arrivare agli studenti.)
"""
import json
from pathlib import Path

def _path(base: Path) -> Path:
    return Path(base) / "lezione_in_classe.json"


def _leggi(base: Path) -> dict:
    """Stato grezzo dal file; `{}` se manca, illeggibile o non è un oggetto."""
    try:
        raw = json.loads(_path(base).read_text(encoding="utf-8"))
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def _scrivi(base: Path, stato: dict) -> None:
    tmp = _path(base).with_suffix(".tmp")
    tmp.write_text(json.dumps(stato, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_path(base))


def _nome_valido(base: Path, name: str) -> bool:
    name = str(name or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name:
        return False
    lesson = Path(base) / name
    try:
        return lesson.is_dir() and (lesson / "index.html").is_file()
    except Exception:
        return False


def get_shared(base: Path):
    """Nome della lezione condivisa, o '' se nessuna / non valida."""
    name = str(_leggi(base).get("lesson") or "").strip()
    return name if _nome_valido(base, name) else ""


def set_shared(base: Path, name: str):
    """Imposta (o azzera con '') la lezione condivisa. Ritorna il nome attivo."""
    name = (name or "").strip()
    if name and not _nome_valido(base, name):
        raise ValueError("Lezione non trovata.")
    stato = _leggi(base)
    stato["lesson"] = name
    _scrivi(base, stato)
    return name
