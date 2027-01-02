# -*- coding: utf-8 -*-
"""Rigenera il PLAYER (index.html, main.css, main.js, manifest, sw.js) delle
lezioni esistenti, senza toccare contenuti e dati (lesson-data.js), e
riallinea gli HTML singoli già prodotti (dentro le lezioni, nella radice e
quelli senza più la cartella `*_lesson`).

Perche' serve: il player viene scritto come file statici dentro ogni cartella
`*_lesson`, quindi NON si aggiorna da solo quando si modifica
`tools/player_template.py` o `tools/player_assets/`. Senza questo passaggio le
lezioni continuano a servire il vecchio player (e' gia' successo: dopo un
aggiornamento del player gli studenti vedevano la grafica di una versione
precedente, o la pagina bianca se il vecchio service worker serviva file non
piu' compatibili). Lo stesso vale per gli HTML singoli esportati prima di un
fix (es. compatibilita' iPhone): vengono ricostruiti con il template attuale.

Usato dal pannello ("Aggiorna il player di tutte le lezioni"), all'avvio
dell'app (ensure_updated, solo se il player/export e' cambiato) e dalla linea
di comando:  python src/rigenera_player.py
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

from common import lesson_roots, lesson_titolo, load_config, refresh_report, write_text_atomic  # noqa: E402
from player_template import bust_cache, player_version, write_player  # noqa: E402

_STAMP_NAME = "stato/.player_update.json"
_UPDATE_SCHEMA = 2


def _fingerprint_aggiornamento():
    """Impronta di player + export + questo script: cambia a ogni fix."""
    h = hashlib.sha1()
    h.update(str(_UPDATE_SCHEMA).encode("utf-8"))
    for p in (Path(__file__).resolve(),
              BASE / "tools" / "player_template.py",
              BASE / "tools" / "export_single.py",
              BASE / "tools" / "player_assets" / "base.css",
              BASE / "tools" / "player_assets" / "main.js"):
        try:
            h.update(p.read_bytes())
        except OSError:
            pass
    return h.hexdigest()[:16]


def _stamp_letto(base):
    try:
        data = json.loads((base / _STAMP_NAME).read_text(encoding="utf-8"))
        return data.get("fingerprint")
    except Exception:  # noqa: BLE001
        return None


def _stamp_scritto(base, fp=None):
    try:
        # atomico: due avvii contemporanei (GUI + pannello) non devono leggere
        # un .player_update.json a meta' e rilanciare la rigenerazione
        (base / "stato").mkdir(parents=True, exist_ok=True)
        write_text_atomic(
            base / _STAMP_NAME,
            json.dumps({"fingerprint": fp or _fingerprint_aggiornamento(),
                        "player": player_version(),
                        "quando": time.strftime("%Y-%m-%d %H:%M:%S")}))
    except OSError:
        pass


def lezioni(base=None):
    """Elenco delle lezioni generate (cartelle *_lesson con i dati).

    Le lezioni vivono nella root (installazioni vecchie e test) oppure in
    lezioni/ (output attuale): si scandiscono entrambe le radici, come fa
    start_lesson.list_lesson_dirs. Senza la seconda radice il pulsante
    "Aggiorna player" e l'aggiornamento automatico non toccavano le lezioni
    nuove nella sottocartella (e quindi non ricevevano ne' la grafica nuova
    ne' i fix del player).
    """
    base = Path(base) if base else BASE
    out = []
    visti = set()
    for root in lesson_roots(base):
        for d in sorted(root.glob("*_lesson")):
            if d in visti:
                continue
            if d.is_dir() and (d / "lesson-data.js").is_file() and (d / "index.html").is_file():
                visti.add(d)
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
    # gli HTML singoli "sciolti" stanno nella root legacy oppure in lezioni/
    singole_radice = []
    _singoli_visti = set()
    for root in lesson_roots(base):
        for p in sorted(root.glob("*_singola.html")):
            if p.is_file() and p not in _singoli_visti:
                _singoli_visti.add(p)
                singole_radice.append(p)
    if not trovate and not singole_radice:
        _stamp_scritto(base)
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
            try:
                from backup import snapshot_lesson
                snapshot_lesson(base, d, "player")
            except Exception:  # noqa: BLE001 - il backup non deve bloccare
                pass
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
    # HTML singoli: quelli dentro le cartelle lezione e quelli nella radice
    # (prodotti con --single o esportati dal pannello). Un singolo senza la
    # cartella corrispondente viene ricostruito dal LESSON_DATA incorporato.
    sing_fatte = 0
    try:
        from export_single import export_single, rebuild_single_from_file
    except Exception:  # noqa: BLE001
        export_single = rebuild_single_from_file = None
    if export_single is not None:
        for d in trovate:
            for single in sorted(d.glob("*_singola.html")):
                if not single.is_file():
                    continue
                try:
                    export_single(d, out_path=single)
                    sing_fatte += 1
                    log(_c("32", f"  + {d.name}/{single.name}: HTML singolo aggiornato"))
                except Exception as e:  # noqa: BLE001
                    log(_c("31", f"  - {d.name}/{single.name}: {e}"))
                    saltate += 1
        per_lezione = {}
        for d in trovate:
            stem = d.name[:-len("_lesson")] if d.name.endswith("_lesson") else d.name
            per_lezione[stem + "_singola.html"] = d
        for single in singole_radice:
            try:
                d = per_lezione.get(single.name)
                if d is not None:
                    export_single(d, out_path=single)
                else:
                    p = rebuild_single_from_file(single)
                    if p is None:
                        continue   # non è un HTML lezione: lascialo com'è
                sing_fatte += 1
                log(_c("32", f"  + {single.name}: HTML singolo aggiornato"))
            except Exception as e:  # noqa: BLE001
                log(_c("31", f"  - {single.name}: {e}"))
                saltate += 1
    msg = f"Player aggiornato in {fatte} lezioni."
    if sing_fatte:
        msg += f" {sing_fatte} HTML singoli aggiornati."
    if saltate:
        msg += f" {saltate} falliti."
    if saltate == 0:
        _stamp_scritto(base)
    return saltate == 0, msg


def ensure_updated(base=None, log=print):
    """Aggiorna automaticamente player e HTML singoli se necessario.

    Chiamata all'avvio di pannello/hub: se il player, il template o l'export
    non sono cambiati dall'ultima volta (impronta in .player_update.json) non
    fa nulla; altrimenti riallinea tutte le lezioni e gli HTML singoli già
    prodotti, così i fix di compatibilità iPhone arrivano anche a chi non
    rigenera a mano. Non solleva mai eccezioni: l'app deve partire comunque.
    """
    base = Path(base) if base else BASE
    try:
        if _stamp_letto(base) == _fingerprint_aggiornamento():
            return True, "Player già aggiornato."
        return rigenera(base, log=log)
    except Exception as e:  # noqa: BLE001
        try:
            log(f"○ aggiornamento automatico player non riuscito: {e}")
        except Exception:  # noqa: BLE001
            pass
        return False, str(e)


def main():
    color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    ok, msg = rigenera(color=color)
    if color:
        msg = f"\033[{'1;32' if ok else '1;31'}m{msg}\033[0m"
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
