# -*- coding: utf-8 -*-
"""Importazione sicura di una lezione esportata in ZIP.

Il pacchetto arriva dall'esterno: NON ci si fida di HTML, CSS, JS o launcher
contenuti nello ZIP. Si estraggono solo i dati della lezione (lesson-data.js)
e gli asset multimediali ammessi, poi si ricostruisce il player con i file
fidati del progetto (`player_template.write_player`). Così un archivio
manomesso non può iniettare script nella stessa origine del pannello.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path

try:  # importato come tools.import_zip
    from .common import estrai_lesson_data
except ImportError:  # script: tools/ è in sys.path
    from common import estrai_lesson_data  # type: ignore[no-redef]

MAX_ENTRIES = 2000
MAX_ASSET_BYTES = 100 * 1024 * 1024       # singolo asset
MAX_DATA_BYTES = 20 * 1024 * 1024         # lesson-data.js
MAX_TOTAL_DECLARED = 300 * 1024 * 1024    # somma dichiarata nello ZIP
MAX_RATIO = 300                            # rapporto massimo compresso/estratto

ASSET_EXT = frozenset({
    ".png", ".jpg", ".jpeg", ".webp", ".gif",
    ".mp3", ".m4a", ".wav", ".ogg", ".vtt",
})


class ImportLessonError(ValueError):
    """ZIP non valido, non sicuro o non riconosciuto come lezione."""


def _player_module():
    try:
        import player_template
        return player_template
    except ImportError:
        from tools import player_template
        return player_template


def _parts_sicuri(nome):
    if not isinstance(nome, str) or "\x00" in nome:
        raise ImportLessonError("ZIP non valido: nome file non sicuro.")
    n = nome.replace("\\", "/")
    if n.startswith("/") or re.match(r"^[A-Za-z]:", n):
        raise ImportLessonError("ZIP non valido: percorso assoluto.")
    parts = [p for p in n.split("/") if p not in ("", ".")]
    if not parts:
        return []
    if any(p == ".." for p in parts):
        raise ImportLessonError("ZIP non valido: percorso con '..'.")
    if any(p.startswith(".") for p in parts):
        raise ImportLessonError("ZIP non valido: file nascosto nel percorso.")
    return parts


def _leggi_limitato(zf, info, cap):
    out = bytearray()
    with zf.open(info) as f:
        while True:
            pezzo = f.read(256 * 1024)
            if not pezzo:
                break
            if len(out) + len(pezzo) > cap:
                raise ImportLessonError(
                    "File troppo grande nello ZIP: importazione interrotta.")
            out.extend(pezzo)
    return bytes(out)


def _estrai_asset(zf, info, target, cap):
    """Estrae un asset in streaming sul disco con tetto e controllo di
    compressione anomala (difesa zip-bomb senza tenere il file in memoria)."""
    rapporto = max(1024 * 1024, int(info.compress_size or 0) * MAX_RATIO)
    scritti = 0
    with zf.open(info) as src, open(target, "wb") as out:
        while True:
            pezzo = src.read(256 * 1024)
            if not pezzo:
                break
            scritti += len(pezzo)
            if scritti > cap:
                raise ImportLessonError("Asset troppo grande nello ZIP: importazione interrotta.")
            if scritti > rapporto:
                raise ImportLessonError(
                    "ZIP sospetto: compressione anomala su un asset (zip-bomb?).")
            out.write(pezzo)


def _parse_lesson_data(raw):
    try:
        testo = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ImportLessonError("lesson-data.js non è UTF-8 valido.") from exc
    try:
        data = estrai_lesson_data(testo)
    except (ValueError, TypeError) as exc:
        raise ImportLessonError(f"lesson-data.js illeggibile: {exc}") from exc
    if data is None:
        raise ImportLessonError("lesson-data.js non valido: manca window.LESSON_DATA.")
    if not isinstance(data, dict) or not isinstance(data.get("slides"), list):
        raise ImportLessonError("lesson-data.js non valido: manca l'elenco delle slide.")
    if not data["slides"]:
        raise ImportLessonError("La lezione nello ZIP non contiene slide.")
    if len(data["slides"]) > 500:
        raise ImportLessonError("La lezione nello ZIP ha troppe slide (massimo 500).")
    if not all(isinstance(s, dict) for s in data["slides"]):
        raise ImportLessonError("lesson-data.js non valido: slide malformate.")
    return data


def _dest_libero(base, nome):
    candidato = base / nome
    if not candidato.exists():
        return candidato
    stem = nome[:-len("_lesson")] if nome.endswith("_lesson") else nome
    for n in range(2, 1000):
        c = base / f"{stem} ({n})_lesson"
        if not c.exists():
            return c
    raise ImportLessonError("Esistono già troppe copie con questo nome.")


def import_lesson_zip(base, zip_data, filename="", tema="dark"):
    """Importa una lezione da ZIP. Ritorna {"name", "title", "slides", "assets"}."""
    base = Path(base)
    if not zip_data:
        raise ImportLessonError("ZIP vuoto.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_data))
    except (zipfile.BadZipFile, OSError) as exc:
        raise ImportLessonError("Il file non è uno ZIP valido.") from exc

    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_ENTRIES:
            raise ImportLessonError(
                f"ZIP con troppi file ({len(infos)}): massimo {MAX_ENTRIES}.")
        dichiarato = 0
        voci = []
        visti = set()
        for info in infos:
            if info.flag_bits & 0x1:
                raise ImportLessonError("ZIP protetto da password: non supportato.")
            mode = (info.external_attr >> 16) & 0o170000
            if mode and mode not in (stat.S_IFREG, stat.S_IFDIR):
                raise ImportLessonError(
                    "ZIP non valido: contiene collegamenti simbolici o file speciali.")
            parts = _parts_sicuri(info.filename)
            if not parts:
                continue
            if parts[0] == "__MACOSX" or any(p == ".DS_Store" for p in parts):
                continue
            key = "/".join(parts)
            if key in visti:
                raise ImportLessonError(f"ZIP non valido: file duplicato ({key}).")
            visti.add(key)
            if info.file_size > MAX_ASSET_BYTES:
                raise ImportLessonError(f"File troppo grande nello ZIP: {key}")
            dichiarato += info.file_size
            if dichiarato > MAX_TOTAL_DECLARED:
                raise ImportLessonError("ZIP troppo grande da estrarre.")
            voci.append((parts, info))

        if not voci:
            raise ImportLessonError("ZIP vuoto o senza file utilizzabili.")

        # Se tutto sta sotto un'unica cartella (formato export di questo
        # progetto), la si toglie: la cartella finale nasce dal titolo.
        if all(len(p) >= 2 for p, _ in voci) and len({p[0] for p, _ in voci}) == 1:
            voci = [(p[1:], info) for p, info in voci]

        radice = {"/".join(p).lower(): (p, info) for p, info in voci if len(p) == 1}
        voce_dati = radice.get("lesson-data.js")
        if not voce_dati:
            raise ImportLessonError(
                "ZIP non valido: manca lesson-data.js (non sembra una lezione esportata).")
        if voce_dati[1].file_size > MAX_DATA_BYTES:
            raise ImportLessonError("lesson-data.js troppo grande nello ZIP.")
        data = _parse_lesson_data(_leggi_limitato(zf, voce_dati[1], MAX_DATA_BYTES))

        titolo = str(data.get("titolo") or "").strip()[:120]
        if not titolo:
            titolo = Path(filename or "Lezione").stem[:80] or "Lezione importata"
            data["titolo"] = titolo
        slug = re.sub(r"[^\w]+", "_", titolo, flags=re.UNICODE).strip("_")[:80]
        slug = slug or "Lezione_importata"

        tema_zip = tema if tema in ("dark", "light") else "dark"
        voce_index = radice.get("index.html")
        if voce_index:
            try:
                html_zip = _leggi_limitato(zf, voce_index[1], 256 * 1024).decode(
                    "utf-8", "replace")
                m = re.search(r'data-theme="(light|dark)"', html_zip)
                if m:
                    tema_zip = m.group(1)
            except Exception:
                pass

        assets = []
        for parts, info in voci:
            if parts[0] != "assets" or len(parts) < 2:
                continue
            rel = Path(*parts[1:])
            if rel.suffix.lower() not in ASSET_EXT:
                continue
            assets.append((rel, info))

        staging = Path(tempfile.mkdtemp(prefix=".import_lesson_", dir=str(base)))
        try:
            pt = _player_module()
            pt.write_player(staging, titolo, tema=tema_zip)
            dati_sicuri = (json.dumps(data, ensure_ascii=False)
                           .replace("</", "<\\/")
                           .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
            (staging / "lesson-data.js").write_text(
                "window.LESSON_DATA = " + dati_sicuri + ";\n", encoding="utf-8")

            copiati = 0
            for rel, info in assets:
                target = staging / "assets" / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    target.resolve().relative_to(staging.resolve())
                except Exception:
                    raise ImportLessonError("ZIP non valido: asset fuori cartella.")
                _estrai_asset(zf, info, target, MAX_ASSET_BYTES)
                copiati += 1

            dest = _dest_libero(base, f"{slug}_lesson")
            idx = staging / "index.html"
            current_name = staging.name

            def _scrivi_dir(nuovo):
                nonlocal current_name
                try:
                    html = idx.read_text(encoding="utf-8")
                    vecchio = "window.LESSON_DIR = " + json.dumps(current_name) + ";"
                    nuovo_val = "window.LESSON_DIR = " + json.dumps(nuovo) + ";"
                    if vecchio in html:
                        idx.write_text(html.replace(vecchio, nuovo_val), encoding="utf-8")
                except OSError:
                    pass
                current_name = nuovo

            _scrivi_dir(dest.name)
            pt.bust_cache(staging)
            if dest.exists():
                dest = _dest_libero(base, f"{slug}_lesson")
                _scrivi_dir(dest.name)
                pt.bust_cache(staging)
            staging.rename(dest)
            return {"name": dest.name, "title": titolo,
                    "slides": len(data["slides"]), "assets": copiati}
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
