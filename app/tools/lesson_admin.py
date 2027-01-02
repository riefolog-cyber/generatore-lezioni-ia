# -*- coding: utf-8 -*-
"""Operazioni sicure sulle cartelle lezione (rinomina, copia, archivio).

Tutte le funzioni accettano solo directory reali poste direttamente nella
cartella dell'app (o nel suo archivio). Questo evita cancellazioni o spostamenti
verso percorsi esterni tramite nomi inseriti dall'utente.
"""
import html
import json

from backup import snapshot_lesson
from common import estrai_lesson_data, write_text_atomic
import re
import shutil
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def _valid_dir_name(name):
    # \w in modalità testo comprende anche le lettere accentuate: senza, una
    # lezione con "à" o "è" (es. Saman_Abbas_..._libertà_lesson) risultava
    # "non valida" e non si poteva più rinominare, archiviare o eliminare.
    return bool(re.fullmatch(r"\w[\w \-]{0,99}_lesson", name or ""))


def _safe_lesson(base, name, parent):
    if not _valid_dir_name(name):
        raise ValueError("Nome lezione non valido: usa lettere, numeri, spazi o _.")
    lesson = (base / name).resolve()
    root = parent.resolve()
    if lesson.parent != root or not lesson.is_dir():
        raise ValueError("Lezione non trovata.")
    return lesson


def safe_lesson(base, name):
    """Restituisce una lezione attiva dopo tutti i controlli di sicurezza."""
    base = Path(base)
    try:
        return _safe_lesson(base, name, base)
    except ValueError:
        lez = base / "lezioni"
        if lez.is_dir():
            return _safe_lesson(lez, name, lez)
        raise


def safe_archived(base, name):
    archive = Path(base) / "archivio_lezioni"
    return _safe_lesson(archive, name, archive)


def unique_destination(parent, name):
    """Nome libero mantenendo _lesson; es. Prova_lesson -> Prova (2)_lesson."""
    parent = Path(parent)
    if not (parent / name).exists():
        return parent / name
    stem, suffix = name[:-7], "_lesson"
    for n in range(2, 1000):
        candidate = f"{stem} ({n}){suffix}"
        if not (parent / candidate).exists():
            return parent / candidate
    raise ValueError("Esistono già troppe copie con questo nome.")


def lesson_info(base, name):
    """Metadati economici per la lista, senza importare la pipeline LLM."""
    lesson = safe_lesson(base, name)
    size = 0
    for p in lesson.rglob("*"):
        try:
            if p.is_file():
                size += p.stat().st_size
        except OSError:
            pass
    title = lesson.name[:-7]
    duration = 0.0
    try:
        raw = (lesson / "lesson-data.js").read_text(encoding="utf-8")
        payload = estrai_lesson_data(raw)
        if isinstance(payload, dict):
            title = str(payload.get("titolo") or title)[:120]
            duration = sum(float(s.get("duration") or 0) for s in payload.get("slides") or [])
    except (OSError, ValueError, TypeError):
        pass
    return {
        "name": lesson.name,
        "title": title,
        "size": size,
        "duration": round(duration, 1),
        "modified": lesson.stat().st_mtime,
        # cartella a meta': il player c'e' ma i dati no. Il pannello non la
        # mostra come apribile e non la offre agli alunni (start_lesson.
        # list_lessons la esclude dall'indice e dal server).
        "incompleta": not (lesson / "lesson-data.js").is_file(),
    }


def _update_lesson_dir(lesson, old_name, new_name):
    """Aggiorna window.LESSON_DIR nell'index: e' il nome cartella che il
    player usa per registrare il service worker (e che lo spegne nei file
    singoli esportati)."""
    index = lesson / "index.html"
    if not index.exists():
        return
    text = index.read_text(encoding="utf-8")
    old = f'window.LESSON_DIR = "{old_name}";'
    new = f'window.LESSON_DIR = "{new_name}";'
    if old not in text:
        return
    # stesso helper atomico usato per lesson-data.js: niente file temporaneo fisso
    write_text_atomic(index, text.replace(old, new, 1))


def _retitle_lesson(lesson, new_title):
    """Aggiorna il titolo VISTO dal pannello e dal player.

    Il pannello mostra il campo 'titolo' di lesson-data.js, non il nome della
    cartella: senza questo passaggio una rinomina lasciava due nomi diversi e il
    docente credeva che il comando non avesse funzionato.
    """
    title = str(new_title or "").strip()[:120]
    if not title:
        return
    esc = html.escape(title, quote=False)
    data = lesson / "lesson-data.js"
    try:
        raw = data.read_text(encoding="utf-8")
        new_raw = re.sub(r'("titolo"\s*:\s*)"(?:[^"\\]|\\.)*"',
                         lambda m: m.group(1) + json.dumps(title, ensure_ascii=False),
                         raw, count=1)
        if new_raw != raw:
            write_text_atomic(data, new_raw)
    except OSError:
        pass
    index = lesson / "index.html"
    try:
        html_text = index.read_text(encoding="utf-8")
        html_text = re.sub(r"<title>.*?</title>",
                           lambda _m: f"<title>{esc}</title>", html_text, count=1, flags=re.S)
        html_text = re.sub(r'(<h1 id="ttl">).*?(</h1>)',
                           lambda m: f"{m.group(1)}{esc}{m.group(2)}", html_text, count=1, flags=re.S)
        write_text_atomic(index, html_text)
    except OSError:
        pass
    manifest = lesson / "manifest.json"
    try:
        m = json.loads(manifest.read_text(encoding="utf-8"))
        m["name"] = title
        m["short_name"] = title[:12]
        write_text_atomic(manifest, json.dumps(m, ensure_ascii=False))
    except (OSError, ValueError):
        pass


def rename_lesson(base, name, new_title):
    base = Path(base)
    lesson = safe_lesson(base, name)
    # slug che conserva le lettere accentuate ("Gisèle", non "Gis_le")
    clean = re.sub(r"[^\w]+", "_", str(new_title or "").strip(), flags=re.UNICODE).strip("_")
    if not clean:
        raise ValueError("Scrivi un nome per la lezione.")
    new_name = f"{clean[:100]}_lesson"
    old_name = lesson.name
    # la copia/rinomina resta nella stessa cartella (radice o lezioni/)
    dest = unique_destination(lesson.parent, new_name)
    if dest.name != old_name:
        snapshot_lesson(base, lesson, "rename")
        lesson.rename(dest)
        _update_lesson_dir(dest, old_name, dest.name)
    # anche a parità di cartella il titolo del pannello va aggiornato
    _retitle_lesson(dest, new_title)
    return dest.name


def duplicate_lesson(base, name):
    base = Path(base)
    lesson = safe_lesson(base, name)
    stem = lesson.name[:-7]
    dest = unique_destination(lesson.parent, f"{stem} copia_lesson")
    shutil.copytree(lesson, dest)
    _update_lesson_dir(dest, name, dest.name)
    return dest.name


def archive_lesson(base, name):
    base = Path(base)
    lesson = safe_lesson(base, name)
    archive = base / "archivio_lezioni"
    archive.mkdir(exist_ok=True)
    snapshot_lesson(base, lesson, "archive")
    dest = unique_destination(archive, lesson.name)
    shutil.move(str(lesson), str(dest))
    return dest.name


def list_archived(base):
    archive = Path(base) / "archivio_lezioni"
    if not archive.is_dir():
        return []
    return sorted(p.name for p in archive.glob("*_lesson")
                  if p.is_dir() and (p / "index.html").exists())


def restore_lesson(base, name):
    base = Path(base)
    lesson = safe_archived(base, name)
    # le lezioni nuove vivono in lezioni/: il ripristino le rimette lì
    lez = base / "lezioni"
    dest = unique_destination(lez if lez.is_dir() else base, lesson.name)
    shutil.move(str(lesson), str(dest))
    return dest.name


def delete_lesson(base, name):
    base = Path(base)
    lesson = safe_lesson(base, name)
    snapshot_lesson(base, lesson, "delete")
    shutil.rmtree(lesson)
    return name
