# -*- coding: utf-8 -*-
"""Salvataggio atomico e sicuro dei materiali caricati dal pannello."""
from __future__ import annotations

import os
import re
import stat
import tempfile
import time
from pathlib import Path

# Nomi riservati dal sistema: su Windows il file non si crea (o, peggio,
# finisce su un dispositivo come la porta seriale). Ricontrollati in minuscolo.
_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)})


class UploadTooBig(ValueError):
    """File oltre il limite configurato."""


def save_upload(base, raw_name, data, supported_ext, max_bytes):
    """Salva un file e ritorna (nome Finale, sostituito,copiato).

    Scrittura atomica, retry su Windows e fallback `nome (2).ext` se il file
    è bloccato da un altro programma.
    """
    base = Path(base)
    safe = Path(raw_name or "").name.strip()
    if not safe:
        raise ValueError("Nome file non valido.")
    # Nomi che Windows non sa scrivere: caratteri vietati, punto/spazio finale
    # (Windows li toglie da solo) e nomi di dispositivo (CON, NUL, COM1...):
    # senza il controllo il salvataggio falliva con un OSError oscuro a metà
    # upload oppure il file spariva nel nulla.
    if re.search(r'[<>:"|?*\x00-\x1f]', safe) or safe[-1] in ". ":
        raise ValueError(f"Nome file non valido: {safe!r}")
    if safe.split(".", 1)[0].strip().upper() in _RESERVED_NAMES:
        raise ValueError(f"Nome file riservato dal sistema: {safe}")
    if Path(safe).suffix.lower() not in supported_ext:
        raise ValueError(
            f"Formato non supportato ({Path(safe).suffix or 'nessuna estensione'}): "
            "usa .docx, .pdf, .pptx, .epub, .txt, .md, .html, .mp3, .m4a, .wav "
            "o immagini .png/.jpg/.webp/.gif.")
    # Il pannello serve i soli export con questo suffisso dalla propria
    # origine: un HTML caricato come materiale non deve poter prendere il loro
    # posto (stessa origine = accesso alle API locali).
    if safe.lower().endswith("_singola.html"):
        raise ValueError(
            "Nome non consentito: il suffisso «_singola.html» è riservato "
            "agli export del pannello.")
    if not data:
        raise ValueError("Il file ricevuto è vuoto.")
    if len(data) > max_bytes:
        raise UploadTooBig(f"«{safe}» supera il limite di {max_bytes / 1048576:.0f} MB.")
    dest = base / safe
    # una cartella o un collegamento con lo stesso nome non va sostituito:
    # os.replace su una cartella fallisce e il chmod su un symlink segue il
    # bersaglio (cambiandone i permessi fuori dalla cartella materiali).
    if dest.is_dir() or dest.is_symlink():
        raise ValueError(
            f"Nome file non valido: esiste già una cartella o un collegamento «{safe}».")
    replaced = dest.exists()
    fd, tmp_path = tempfile.mkstemp(dir=str(base), prefix=".upload-", suffix=".tmp")
    try:
        # os.write() può scrivere PARZIALMENTE e non lo segnala: il risultato
        # era un file troncato senza alcun errore, da cui una lezione generata
        # su materiale incompleto e non diagnosticabile. os.fdopen+write
        # garantisce la scrittura completa o l'eccezione.
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    tmp = Path(tmp_path)
    saved = False
    try:
        try:
            if not dest.is_symlink():
                os.chmod(dest, stat.S_IWRITE)
        except OSError:
            pass
        for attempt in range(6):
            try:
                os.replace(tmp, dest)
                saved = True
                break
            except PermissionError:
                if attempt < 5:
                    time.sleep(0.5)
        if not saved:
            stem, ext = dest.stem, dest.suffix
            for number in range(2, 12):
                candidate = base / f"{stem} ({number}){ext}"
                if candidate.exists():
                    continue
                try:
                    os.replace(tmp, candidate)
                except PermissionError:
                    continue
                dest = candidate
                replaced = False
                saved = True
                break
        if not saved:
            raise ValueError(
                f"«{safe}» è bloccato da un altro programma (PDF/Word aperto?) "
                "e non riesco a salvarlo nemmeno come copia: chiudilo e riprova.")
        return dest.name, replaced, dest.name != safe
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
