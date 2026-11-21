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
    il service worker continua a servire la grafica vecchia.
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
        panel._verifica_prodotto(str(out), False)

    (out / "lesson-data.js").write_text("window.LESSON_DATA = {};\n",
                                        encoding="utf-8")
    panel._verifica_prodotto(str(out), False)   # ora il prodotto esiste


def test_lezione_condivisa_e_timer_non_si_perdono_con_scritture_concorrenti(tmp_path):
    """`set_shared` e `set_timer` sono leggi-modifica-scrivi dello stesso file."""
    from tools import shared_lesson

    lezione = tmp_path / "Lez_lesson"
    lezione.mkdir()
    (lezione / "index.html").write_text("<html></html>", encoding="utf-8")

    barriera = threading.Barrier(2)
    errori = []

    def condividi():
        barriera.wait()
        try:
            for _ in range(50):
                shared_lesson.set_shared(tmp_path, "Lez_lesson")
        except Exception as e:  # noqa: BLE001
            errori.append(e)

    def timer():
        barriera.wait()
        try:
            for _ in range(50):
                shared_lesson.set_timer(tmp_path, 10)
        except Exception as e:  # noqa: BLE001
            errori.append(e)

    fili = [threading.Thread(target=condividi), threading.Thread(target=timer)]
    for f in fili:
        f.start()
    for f in fili:
        f.join()

    assert not errori, errori
    assert shared_lesson.get_shared(tmp_path) == "Lez_lesson"
    assert shared_lesson.get_timer(tmp_path)["minuti"] == 10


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
