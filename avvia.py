# -*- coding: utf-8 -*-
"""Avvio unico automatico: controlla ambiente -> installa dipendenze ->
genera le lezioni mancanti dai .docx -> apre la lezione nel browser.

Uso:  python avvia.py          (tutto in automatico)
      python avvia.py gui      (apre la GUI invece del flusso automatico)
"""
import os
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE))


def have(module):
    """La libreria e' installata? find_spec non la esegue (importare
    python-docx per il solo controllo pesava ~0,4 s all'avvio)."""
    try:
        import importlib.util
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def materiali_cartella(base=BASE):
    """File generabili nella cartella di avvio.

    Esclude i documenti del progetto (LEGGIMI.md, GUIDA_RETE_CLASSE.md):
    senza, il flusso automatico li scambiava per materiale e generava
    lezioni-spazzatura dal README a ogni avvio.
    """
    from sources import SUPPORTED_EXT
    esclusi = {"LEGGIMI.md", "GUIDA_RETE_CLASSE.md"}
    return sorted(p for p in Path(base).iterdir()
                  if p.suffix.lower() in SUPPORTED_EXT and p.is_file()
                  and p.name not in esclusi)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    if len(sys.argv) > 1 and sys.argv[1].lower() == "gui":
        import app
        app.main()
        return

    # colore solo su terminale vero (in pipe/log restano codici ANSI sporchi)
    def _c(code, s):
        return f"\033[{code}m{s}\033[0m" if (sys.stdout.isatty()
                                           and not os.environ.get("NO_COLOR")) else s

    print(_c("1;35", "=" * 62))
    print(_c("1;35", "  SIMULATORE MINDSMITH — avvio automatico"))
    print(_c("1;35", "=" * 62))

    # 1. dipendenze Python (auto-install)
    if not have("docx"):
        print("[1/4] Installo dipendenze mancanti (python-docx)…")
        subprocess.run([sys.executable, "-m", "pip", "install", "-r",
                        str(BASE / "requirements.txt")], check=False)
        if not have("docx"):
            print(_c("31", "✗ python-docx ancora mancante. Esegui a mano: pip install -r requirements.txt"))
            sys.exit(1)
    print("[1/4] python-docx OK")

    # 2. 9router: lo avvio davvero se manca, altrimenti la lezione esce in
    # bozza (senza quiz). Prima qui c'era solo un messaggio che prometteva
    # "lo avvio se serve" senza avviarlo: la lezione partiva ridotta.
    from new_lesson import ensure_llm
    print("[2/4] " + ("9router raggiungibile (lezione completa)" if ensure_llm(timeout=45)
                      else "○ 9router non disponibile: lezione in modalità ridotta, "
                           "senza attività (avvialo a mano con: 9router)"))

    # 3. genera le lezioni mancanti (una sola alla volta: blocco anti-concorrenza)
    from new_lesson import sanitize_stem, build_from_source
    from common import setup_logging
    log = setup_logging()
    docs = materiali_cartella()
    failures = 0
    new_ok = 0
    if not docs:
        print("[3/4] Nessun file di materiale (.docx, .pdf, .txt, .md, .html): "
              "mettine uno in questa cartella e rilancia AVVIA. "
              "Per un link (sito/YouTube) usa: python new_lesson.py build <URL>")
    else:
        for d in docs:
            out = BASE / f"{sanitize_stem(d.stem)}_lesson"
            if out.exists() and (out / "index.html").exists():
                print(f"[3/4] {out.name} già pronta, salto.")
                continue
            print(f"[3/4] Genero {out.name} da {d.name}…")
            try:
                risultato, ok = build_from_source(d, force=True)
                if risultato is None:
                    failures += 1
                    print(_c("31", f"✗ Generazione saltata per {d.name}: un'altra generazione è in corso."))
                elif not ok:
                    failures += 1
                    print(_c("33", f"○ {d.name}: generazione non completata (già esistente o saltata)."))
                else:
                    new_ok += 1
            except Exception as e:  # noqa: BLE001
                failures += 1
                print(_c("31", f"✗ Errore su {d.name}: {e}"))
                log.error(f"avvia: {d.name}: {e}")

    # 4. apri la prima lezione disponibile
    from start_lesson import list_lessons, serve
    lessons = list_lessons()
    if not lessons:
        print(_c("31", "[4/4] Nessuna lezione generata. Controlla gli errori sopra."))
        sys.exit(1)
    if failures and new_ok == 0:
        print(_c("31", "[4/4] Nessuna nuova lezione valida generata (errori durante la generazione)."))
        sys.exit(1)
    print(f"[4/4] Apro {lessons[0].name}…")
    serve(lessons[0].name)


if __name__ == "__main__":
    main()
