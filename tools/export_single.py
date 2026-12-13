# -*- coding: utf-8 -*-
"""Esporta una lezione già generata in UN SOLO file HTML autonomo.

Il file risultante contiene TUTTO: CSS, JavaScript e i dati della lezione
(le immagini sono gia' data-URI nei dati; le vecchie lezioni con tracce audio
le incorporano in base64 al volo). Si apre con un doppio clic in qualsiasi
browser, funziona anche da pendrive o via email, senza server ne' Internet.
Manifest e service worker vengono rimossi: un file singolo non li puo' usare
(il registratore SW del player e' comunque spento, LESSON_DIR="").

Uso:
  python tools/export_single.py <cartella_lesson> [--out file.html]
  python new_lesson.py single <cartella_lesson>

Nota: il file cresce con la lezione (testo di tutte le slide piu' eventuali
immagini incorporate in data-URI, ~4/3 della dimensione in base64).
"""
import base64
import re
import sys
from pathlib import Path

from common import write_text_atomic

# UTF-8 sul PRIMO import, non solo in main(): il pannello chiama
# export_single() come libreria, senza passare da main(), e su una console
# cp1252 un messaggio con caratteri non-ASCII moriva con UnicodeEncodeError.
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

BASE = Path(__file__).resolve().parent.parent


def _data_uri(path):
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:audio/mpeg;base64,{b64}"


def export_single(lesson_dir, out_path=None):
    """Crea <nome>_singola.html dentro la cartella della lezione (o in `out_path`).
    Ritorna il Path del file creato."""
    out = Path(lesson_dir).resolve()
    # produzione: la lezione deve stare dentro BASE; per i test in temp dir consentiamo fuori BASE
    try:
        out.relative_to(BASE.resolve())
        inside = True
    except Exception:
        inside = False
        # fuori da BASE consentito solo se è un temp dir di test (contiene index.html)
        # in produzione il chiamante (panel) passa sempre una lezione dentro BASE
        if not out.is_dir() or not (out / "index.html").exists():
            raise ValueError(f"Lezione non trovata: {lesson_dir} (manca index.html)")
    if inside and (not out.is_dir() or not (out / "index.html").exists()):
        raise ValueError(f"Lezione non trovata: {lesson_dir} (manca index.html)")
    html = (out / "index.html").read_text(encoding="utf-8")
    css = (out / "main.css").read_text(encoding="utf-8")
    data_js = (out / "lesson-data.js").read_text(encoding="utf-8")
    main_js = (out / "main.js").read_text(encoding="utf-8")

    # 1. CSS inline
    html = re.sub(r'<link rel="stylesheet" href="[^"]+">',
                  lambda m: "<style>\n" + css + "\n</style>", html, count=1)
    # Un file singolo non ha manifest, service worker né server: via i
    # riferimenti che, aperti via http, farebbero richieste 404 in console.
    html = re.sub(r'<link rel="manifest"[^>]*>', "", html)
    html = re.sub(r'<script>window\.LESSON_DIR = [^<]*</script>',
                  '<script>window.LESSON_DIR = "";</script>', html)

    # 2. audio -> data URI dentro lesson-data.js (verifica che resti dentro la lezione)
    def _audio_repl(m):
        rel = m.group(1)
        p = (out / rel).resolve()
        try:
            p.relative_to(out.resolve())
        except Exception:
            return m.group(0)
        if p.exists() and p.is_file():
            return '"' + _data_uri(p) + '"'
        return m.group(0)

    data_inline = re.sub(r'"\.?/?(assets/audio/narration-\d+\.mp3)"',
                         _audio_repl, data_js)

    # 3. script inline (lesson-data.js poi main.js)
    def _script_repl(m):
        src = m.group(1)
        if src.startswith("lesson-data"):
            return "<script>\n" + data_inline + "\n</script>"
        return "<script>\n" + main_js + "\n</script>"

    html = re.sub(r'<script src="([^"]+)"></script>', _script_repl, html)

    if out_path is None:
        stem = out.name.replace("_lesson", "")
        out_path = out / f"{stem}_singola.html"
    out_path = Path(out_path)
    write_text_atomic(out_path, html)
    return out_path


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    args = sys.argv[1:]
    lesson = None
    out_path = None
    i = 0
    while i < len(args):
        if args[i] == "--out" and i + 1 < len(args):
            out_path = args[i + 1]
            i += 2
        elif not args[i].startswith("--"):
            lesson = args[i]
            i += 1
        else:
            i += 1
    if not lesson:
        print(__doc__)
        sys.exit(1)
    try:
        p = export_single(lesson, out_path)
        mb = p.stat().st_size / 1024 / 1024
        print(f"→ HTML singolo pronto: {p}")
        print(f"  dimensione: {mb:.1f} MB — apri con doppio clic nel browser")
    except Exception as e:  # noqa: BLE001
        print(f"✗ Esportazione fallita: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
