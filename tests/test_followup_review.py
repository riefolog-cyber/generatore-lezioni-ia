# -*- coding: utf-8 -*-
"""Regressioni emerse dalla revisione del commit 4d8704f..HEAD.

Ognuno di questi test descrive un difetto vero, non uno stile:

  - `LogWriter.flush()` svuotava i buffer di TUTTI i thread, quindi un worker
    della sintesi emetteva la riga a metà di un altro (la riga spezzata che il
    buffer per-thread doveva evitare);
  - `classifica_score.punta()` accettava un indice unico per tutte le righe;
  - `_verifica_prodotto()` si fidava della flag `ok` della build e annunciava
    un successo anche senza `lesson-data.js`;
  - `lezione_in_classe.json` era leggi-modifica-scrivi senza lock: condividere
    una lezione mentre si avvia il timer perdeva uno dei due campi;
  - `player_version()` deve cambiare quando cambia CSS o JS del player, altrimenti
    il service worker continua a servire la grafica vecchia;
  - un archivio creato senza la colonna `errori` (chi aggiorna da una versione
    vecchia) e la copia di sicurezza prima di un reset irreversibile.
"""
import inspect
import threading
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
import sys

sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE))


class _LogFinto:
    """Il minimo che LogWriter usa: lock + append."""

    def __init__(self):
        self.lines = []
        self.lock = threading.RLock()

    def append(self, line):
        self.lines.append(line)


def test_flush_non_emette_la_riga_parziale_di_un_altro_thread():
    """`print(..., flush=True)` di un worker non deve spezzare la riga altrui.

    Il buffer è per-thread perché i worker TTS scrivono in parallelo sullo
    stesso redirect: se flush() svuota tutti i buffer, la riga a metà del
    thread principale finisce nel log e il resto arriva come voce separata.
    """
    from tools.jobs import LogWriter

    log = _LogFinto()
    w = LogWriter(log)
    w.write("slide 3 in corso")            # riga non ancora terminata (main thread)

    t = threading.Thread(target=w.flush)   # un altro worker fa flush
    t.start()
    t.join()
    assert log.lines == [], f"flush di un altro thread ha emesso: {log.lines!r}"

    w.write("\n")
    assert log.lines == ["slide 3 in corso"]


def test_flush_del_thread_corrente_emette_la_sua_riga():
    from tools.jobs import LogWriter

    log = _LogFinto()
    w = LogWriter(log)
    w.write("anteprima senza a capo")
    w.flush()
    assert log.lines == ["anteprima senza a capo"]


def test_punta_non_accetta_un_indice_unico_per_tutti():
    """Un `punteggio` unico avrebbe assegnato lo stesso indice a ogni studente."""
    from classifica_score import punta

    assert "punteggio" not in inspect.signature(punta).parameters
    with pytest.raises(TypeError):
        punta([], punteggio=77)


def test_verifica_prodotto_non_crede_alla_flag_ok(tmp_path):
    """Senza `lesson-data.js` la build NON ha prodotto una lezione.

    Prima c'era `if ok: return`: un percorso che restituiva ok=True senza
    scrivere niente annunciava "JOB COMPLETATO" a vuoto.
    """
    import panel

    out = tmp_path / "Rotta_lesson"
    out.mkdir()
    with pytest.raises(RuntimeError, match="Nessuna lezione generata"):
        panel._verifica_prodotto(str(out), False, False)

    (out / "lesson-data.js").write_text("window.LESSON_DATA = {};\n",
                                        encoding="utf-8")
    panel._verifica_prodotto(str(out), False, False)   # ora il prodotto esiste


def test_lezione_condivisa_non_si_perde_con_scritture_concorrenti(tmp_path):
    """`set_shared` e' leggi-modifica-scrivi dello stesso file: due scritture
    concorrenti non devono corrompere lo stato (lock+scrittura atomica)."""
    from tools import shared_lesson

    for n in ("Lez_lesson", "Altra_lesson"):
        d = tmp_path / n
        d.mkdir()
        (d / "index.html").write_text("<html></html>", encoding="utf-8")

    barriera = threading.Barrier(2)
    errori = []

    def condividi_a():
        barriera.wait()
        try:
            for _ in range(50):
                shared_lesson.set_shared(tmp_path, "Lez_lesson")
        except Exception as e:  # noqa: BLE001
            errori.append(e)

    def condividi_b():
        barriera.wait()
        try:
            for _ in range(50):
                shared_lesson.set_shared(tmp_path, "Altra_lesson")
        except Exception as e:  # noqa: BLE001
            errori.append(e)

    fili = [threading.Thread(target=condividi_a), threading.Thread(target=condividi_b)]
    for f in fili:
        f.start()
    for f in fili:
        f.join()

    assert not errori, errori
    assert shared_lesson.get_shared(tmp_path) in ("Lez_lesson", "Altra_lesson")


def test_player_version_cambia_con_css_e_js(monkeypatch):
    """Il nome della cache del service worker deve seguire il player.

    `player_version()` entra nel nome della cache: se non cambia, il service
    worker continua a servire il CSS/JS precedente e un ritocco grafico non
    arriva mai agli studenti.
    """
    import player_assets as pa
    import player_template as pt

    monkeypatch.setattr(pt, "_PLAYER_VERSION", None)
    base = pt.player_version()

    css_reale = pa.base_css
    monkeypatch.setattr(pa, "base_css", lambda: css_reale() + "\n/* ritocco */\n")
    monkeypatch.setattr(pt, "_PLAYER_VERSION", None)
    con_css = pt.player_version()
    assert con_css != base

    js_reale = pa.main_js
    monkeypatch.setattr(pa, "main_js", lambda: js_reale() + "\n// ritocco\n")
    monkeypatch.setattr(pt, "_PLAYER_VERSION", None)
    assert pt.player_version() != con_css


def test_migrazione_archivio_vecchio_aggiunge_la_colonna_errori(tmp_path):
    """Un DB creato prima della classifica su errori non deve rompersi.

    `CREATE TABLE IF NOT EXISTS` non tocca una tabella esistente: senza la
    migrazione, il primo invio di uno studente dopo l'aggiornamento moriva con
    "no such column: errori" e la classifica smetteva di funzionare in classe.
    """
    import sqlite3

    from tools import class_repository as repo

    json_path = tmp_path / "classifica.json"
    conn = sqlite3.connect(str(repo.db_path_for(json_path)))
    try:
        conn.executescript("""
            CREATE TABLE risultati (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                t TEXT NOT NULL, lesson TEXT NOT NULL, studente TEXT NOT NULL,
                punti INTEGER NOT NULL, totale INTEGER NOT NULL,
                pct INTEGER NOT NULL, completata INTEGER NOT NULL,
                tempo_min REAL NOT NULL
            );
        """)
        conn.execute("INSERT INTO risultati"
                     "(t, lesson, studente, punti, totale, pct, completata, tempo_min) "
                     "VALUES('2026-01-01 10:00', 'Vecchia_lesson', 'Old', 7, 10, 70, 1, 4.0)")
        conn.commit()
    finally:
        conn.close()

    repo.add_result(json_path, "Vecchia_lesson", "Alice", 9, 10, True, 2.5, 3)
    righe = {r["studente"]: r for r in repo.list_results(json_path)}
    assert righe["Old"]["errori"] == 0          # migrata, non persa
    assert righe["Alice"]["errori"] == 3
    assert righe["Alice"]["tempo_min"] == 2.5


def test_reset_classifica_salva_una_copia_prima_di_azzerare(tmp_path):
    """Il reset è irreversibile: la copia deve esistere e contenere i dati."""
    import sqlite3
    from tools import class_repository as repo

    json_path = tmp_path / "classifica.json"
    repo.add_result(json_path, "X_lesson", "Alice", 9, 10, True, 2.0, 1)

    copie = repo.backup(json_path, tmp_path / "backup")
    db_backup = [p for p in copie if p.suffix == ".sqlite3"]
    assert db_backup, "il reset non ha conservato il database"
    conn = sqlite3.connect(str(db_backup[0]))
    try:
        assert conn.execute("SELECT COUNT(*) FROM risultati").fetchone()[0] == 1
    finally:
        conn.close()
    repo.reset(json_path)
    assert repo.list_results(json_path) == []


def test_backup_tiene_solo_le_ultime_copie(tmp_path):
    """La cartella di backup non deve crescere senza limite."""
    from tools import class_repository as repo

    json_path = tmp_path / "classifica.json"
    repo.add_result(json_path, "L", "A", 1, 2, True, 1.0, 0)
    dest = tmp_path / "backup"
    for _ in range(4):
        repo.backup(json_path, dest, keep=2)
    assert len(list(dest.glob("classifica-*.sqlite3"))) == 2
    assert len(list(dest.glob("classifica-*.json"))) == 2
