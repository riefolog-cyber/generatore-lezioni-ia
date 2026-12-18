# -*- coding: utf-8 -*-
"""Rigenera il PLAYER (index.html, main.css, main.js, manifest, sw.js) delle
lezioni esistenti, senza toccare contenuti e dati (lesson-data.js).

Perche' serve: il player viene scritto come file statici dentro ogni cartella
`*_lesson`, quindi NON si aggiorna da solo quando si modifica
`tools/player_template.py`. Senza questo passaggio le lezioni continuano a
servire il vecchio player (e' gia' successo: dopo un aggiornamento del player
gli studenti vedevano la grafica di una versione precedente, o la pagina
 bianca se il vecchio service worker serviva file non piu' compatibili).

Usato dal pannello ("Aggiorna il player di tutte le lezioni") e dalla linea di
comando:  python rigenera_player.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE))

from common import lesson_titolo, load_config, refresh_report  # noqa: E402
from player_template import bust_cache, player_version, write_player  # noqa: E402


def lezioni(base=None):
    """Elenco delle lezioni generate (cartelle *_lesson con i dati)."""
    base = Path(base) if base else BASE
    out = []
    for d in sorted(base.glob("*_lesson")):
        if d.is_dir() and (d / "lesson-data.js").is_file() and (d / "index.html").is_file():
            out.append(d)
    return out


def _titolo(lesson_dir):
    # unico punto con l'hub: common.lesson_titolo ( prima qui si parsava
    # l'intero lesson-data.js solo per il titolo)
    return lesson_titolo(lesson_dir)


def rigenera(base=None, log=print, color=False):
    """Rigenera il player di tutte le lezioni. Ritorna (ok, messaggio).

    `color` solo per la CLI interattiva: dal pannello il log finisce nel
    browser, dove i codici ANSI si vedrebbero come spazzatura.
    """
    def _c(code, s):
        return f"\033[{code}m{s}\033[0m" if color else s

    base = Path(base) if base else BASE
    trovate = lezioni(base)
    if not trovate:
        return True, "Nessuna lezione da aggiornare."
    # il tema viene dalla configurazione: era "dark" scritto a mano, quindi il
    # pulsante del pannello riportava ogni lezione al tema scuro anche con
    # theme: "light" nelle impostazioni
    try:
        tema = load_config().get("theme", "dark")
    except Exception:
        tema = "dark"
    log(_c("1", f"Impronta del player: {player_version()} (tema {tema})"))
    fatte = saltate = 0
    for d in trovate:
        sw = d / "sw.js"
        prima = sw.read_text(encoding="utf-8").splitlines()[0] if sw.exists() else "(assente)"
        try:
            write_player(d, _titolo(d), tema=tema)
            # Il ripiego iPhone vive SOLO nel file unico: iniettarlo anche
            # nell'index servito in classe duplicherebbe testi e immagini in
            # ogni richiesta (e al successivo export finirebbe due volte nel
            # singolo HTML). Qui si rigenera il player, non il file unico.
            bust_cache(d)
            # report.html delle lezioni vecchie reimpaginato in livrea attuale
            # (legacy o CSS precedente); best-effort: un report illeggibile
            # non deve bloccare il player
            try:
                refresh_report(d)
            except Exception:
                pass
        except Exception as e:  # noqa: BLE001
            log(_c("31", f"  ✗ {d.name}: {e}"))
            saltate += 1
            continue
        dopo = sw.read_text(encoding="utf-8").splitlines()[0] if sw.exists() else "(assente)"
        if prima == dopo:
            log(f"  · {d.name}: gia' aggiornata")
        else:
            log(_c("32", f"  + {d.name}: {dopo}"))
        fatte += 1
    msg = f"Player aggiornato in {fatte} lezioni."
    if saltate:
        msg += f" {saltate} fallite."
    return saltate == 0, msg


def main():
    color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    ok, msg = rigenera(color=color)
    if color:
        msg = f"\033[{'1;32' if ok else '1;31'}m{msg}\033[0m"
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
