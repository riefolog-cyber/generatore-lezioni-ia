# -*- coding: utf-8 -*-
"""Runner delle generazioni: stato, coda FIFO e log in memoria."""
from __future__ import annotations

import collections
import contextlib
import io
import sys
import threading
import time


class LogWriter:
    """Writer che instrada stdout/stderr del job nel log del pannello.

    Implementa l'intero protocollo text-stream, non solo `write`:
    con la classe ridotta a `write` il job moriva a metà generazione
    (audio neurale, slide 13) con
    `AttributeError: 'LogWriter' object has no attribute 'flush'`,
    perché `print(..., flush=True)` — usato in new_lesson.generate_audio,
    nelle barre di avanzamento e nei worker TTS — chiama `flush()`.
    Lo stesso valeva per `logging.StreamHandler(sys.stdout)` (tools.common
    flusha a ogni record) e per tqdm, che chiede `isatty()`/`fileno()`.
    """

    encoding = "utf-8"
    errors = "replace"
    newlines = None
    closed = False

    def __init__(self, log):
        self.log = log
        self._bufs = {}

    def _pending(self):
        key = threading.get_ident()
        return key, self._bufs.get(key, "")

    def _emit(self, line):
        stripped = line.rstrip()
        if stripped:
            with self.log.lock:
                self.log.append(stripped)

    def write(self, text):
        # contratto file-like: restituire i caratteri davvero scritti.
        # Prima si restituiva len(text)+1 DOPO il rstrip, cioè un numero
        # diverso dai caratteri emessi: trappola per chi riusa la classe.
        if not text:
            return 0
        # print() scrive un argomento alla volta: senza bufferare i frammenti
        # `print("slide", 3, "ok", flush=True)` finiva sul pannello come tre
        # righe separate ("slide", "3", "ok"). Si emette solo la riga
        # completa, e il buffer è per-thread perché i worker della sintesi
        # scrivono in parallelo sullo stesso redirect globale.
        key, buf = self._pending()
        parts = (buf + text).split("\n")
        self._bufs[key] = parts[-1]
        for part in parts[:-1]:
            self._emit(part)
        return len(text)

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        """Svuota la riga parziale del THREAD CORRENTE.

        Il log in memoria è già visibile al pannello: flush non serve per
        la durata, ma `print(..., flush=True)` senza newline finale deve
        comunque comparire.

        Solo il buffer del thread corrente: con `flush_all()` qui, un worker
        della sintesi che stampava con flush=True emetteva la riga a metà di
        un ALTRO worker, e il resto di quella riga arrivava come voce separata
        — esattamente la riga spezzata che il buffer per-thread evita.
        """
        key = threading.get_ident()
        buf = self._bufs.pop(key, "")
        if buf:
            self._emit(buf)
        return None

    def flush_all(self):
        """Svuota i buffer di ogni thread che ha scritto.

        Chiamato a fine job: un worker che muore con `print(..., end="")`
        lascia la riga a metà nel suo thread-local, invisibile per gli altri.
        """
        for key in list(self._bufs):
            buf = self._bufs.pop(key, "")
            if buf:
                self._emit(buf)

    def isatty(self):
        # False di proposito: tqdm/progress bar senza TTY smettono di
        # emettere ANSI e non ripuliscono la riga a metà log.
        return False

    def fileno(self):
        # Nessun fd: `os.fstat(sys.stdout.fileno())` deve poter fallire
        # in modo pulito invece di trovarsi un attributo inesistente.
        raise io.UnsupportedOperation("LogWriter non è un file reale")

    def readable(self):
        return False

    def writable(self):
        return True

    def seekable(self):
        return False

    def close(self):
        # Il redirect non "chiude" lo stream: chiudere qui lascerebbe
        # bloccate le print successive del pannello stesso.
        return None


class PanelLog(collections.deque):
    """Log circolare con contatore assoluto di righe emesse.

    Il contatore (`n_lines`) è un CURSORE MONOTONO: il client lo usa come
    posizione assoluta. Con il vecchio schema (indice dentro la finestra
    scorrevole) le righe saltavano o si duplicavano appena il deque scorreva
    oltre i 500 elementi, cioè in tutte le build lunghe.
    """

    def __init__(self):
        super().__init__(maxlen=500)
        self.lock = threading.RLock()
        self.n_lines = 0

    def append(self, item):
        super().append(item)
        self.n_lines += 1

    def since(self, cursor, limit=200):
        """Righe emesse dopo `cursor`, con il nuovo cursore.

        Se il cursore è troppo vecchio (oltre la finestra) si restituisce
        comunque tutto quello che resta, con un flag `truncated` che il client
        può ignorare: nessuna riga viene inventata o contata due volte.
        """
        with self.lock:
            total = self.n_lines
            if cursor is None or cursor < 0:
                return list(self)[-limit:], total, False
            have = len(self)
            oldest = total - have            # cursore assoluto del primo elem.
            if cursor >= total:
                return [], total, False
            if cursor < oldest:
                return list(self)[-limit:], total, True
            start = cursor - oldest
            return list(self)[start:start + limit], total, False


class JobManager:
    def __init__(self, history_append, invalidate_cache, file_log):
        self.log = PanelLog()
        self.state = {"running": False, "kind": None, "source": None,
                      "error": None, "done_at": None, "ok": None,
                      "started_at": None, "progress": ""}
        self.queue = collections.deque(maxlen=5)
        self.lock = threading.RLock()
        self.history_append = history_append
        self.invalidate_cache = invalidate_cache
        self.file_log = file_log

    def _log(self, text):
        with self.log.lock:
            self.log.append(str(text).rstrip())

    def snapshot(self):
        """Copia coerente di stato + coda, sotto lock.

        Senza, /api/log leggeva JOB e QUEUE senza lock e faceva due letture
        indipendenti di QUEUE: poteva rispondere "coda: 3" a coda vuota.
        """
        with self.lock:
            s = dict(self.state)
            q = list(self.queue)
        s["queue"] = [item[2] for item in q]
        return s

    def pending_source(self, source_name):
        with self.lock:
            return (self.state["running"] and self.state["source"] == source_name) or any(
                str(item[2]) == source_name for item in self.queue)

    def start(self, fn, kind, source):
        with self.lock:
            if self.state["running"]:
                if len(self.queue) >= self.queue.maxlen:
                    return False, False
                self.queue.append((fn, kind, source))
                self._log(f"⏳ in coda [{kind}] {source} (posizione {len(self.queue)})")
                return True, True
            job = self._arm_locked(fn, kind, source)
        self._spawn(job)
        return True, False

    def _arm_locked(self, fn, kind, source):
        """Passa il job a 'in corso' con il lock già tenuto.

        Prima il finally del job precedente rilasciava il lock, registrava la
        cronologia e solo dopo chiamava run_next(): in quella finestra una
        nuova start() vedeva running=False e partiva subito, scavalcando la
        coda; poi run_next() ripescava il primo in coda mentre il nuovo era
        già in esecuzione. Ora la scelta del prossimo job e il passaggio di
        consegna avvengono nello stesso blocco critico: la coda resta FIFO.
        """
        self.state.update(running=True, kind=kind, source=source, error=None,
                          done_at=None, ok=None, started_at=time.time(), progress="")
        return {"fn": fn, "kind": kind, "source": source,
                "started": self.state["started_at"]}

    def _spawn(self, job):
        fn, j_kind, j_source = job["fn"], job["kind"], job["source"]
        j_started = job["started"]
        self._log(f"▶ [{j_kind}] {j_source}")

        def work():
            # kind/source/ok/started_at catturati SUBITO: nel finally precedente
            # venivano riletti da self.state DOPO aver rilasciato il lock, e un
            # altro thread poteva aver già avviato il job successivo: la
            # cronologia registrava kind/source del job sbagliato.
            j_ok = None
            try:
                try:
                    from sources import begin_transcription
                    begin_transcription()
                except Exception as e:  # noqa: BLE001
                    self.file_log(f"begin_transcription non riuscito: "
                                  f"{type(e).__name__}: {str(e)[:160]}\n")
                writer = LogWriter(self.log)
                # NB: contextlib.redirect_stdout è GLOBALE al processo, non
                # thread-local. Per tutta la durata della generazione (minuti)
                # qualsiasi altro thread che stampa finisce qui — compreso
                # l'errore "disco pieno" di _flog, che è proprio il caso in cui
                # servirebbe leggerlo in console. Ripristinato sempre nel finally.
                old_out, old_err = sys.stdout, sys.stderr
                try:
                    with contextlib.redirect_stdout(writer), contextlib.redirect_stderr(writer):
                        fn()
                finally:
                    writer.flush_all()
                    sys.stdout, sys.stderr = old_out, old_err
                j_ok = True
                with self.lock:
                    self.state["ok"] = True
                self._log("✔ JOB COMPLETATO")
            except Exception as exc:  # noqa: BLE001
                j_ok = False
                with self.lock:
                    self.state["error"] = str(exc)
                    self.state["ok"] = False
                self._log(f"✗ ERRORE: {exc}")
                try:
                    import traceback
                    self.file_log(f"JOB {j_kind} {j_source} failed: {exc}\n{traceback.format_exc()}")
                except Exception:
                    pass
            finally:
                with self.lock:
                    self.state["running"] = False
                    self.state["done_at"] = time.time()
                    j_done = self.state["done_at"]
                    nxt = None
                    if self.queue:
                        nxt = self._arm_locked(*self.queue.popleft())
                try:
                    self.history_append(j_kind, j_source, j_ok, j_done - j_started)
                except Exception as e:  # noqa: BLE001
                    self.file_log(f"cronologia non salvata: "
                                  f"{type(e).__name__}: {str(e)[:160]}\n")
                self.invalidate_cache()
                if nxt is not None:
                    self._spawn(nxt)

        threading.Thread(target=work, daemon=True).start()

    def run_next(self):
        with self.lock:
            if self.state["running"] or not self.queue:
                return
            job = self._arm_locked(*self.queue.popleft())
        self._spawn(job)

    def cancel_queue(self):
        with self.lock:
            count = len(self.queue)
            self.queue.clear()
        if count:
            self._log(f"✕ coda svuotata ({count} job rimossi)")
        return count
