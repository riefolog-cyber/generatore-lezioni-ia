# -*- coding: utf-8 -*-
"""Registro degli endpoint del pannello: un posto solo invece di due catene di if.

Storia: `panel.py` instradava le richieste con due lunghe catene di `if path ==
"/api/..."` (una per GET dentro `_api`, una per `elif parsed.path == ...` dentro
`do_POST`), sparse su ~150 righe. Ogni endpoint era definito in un punto diverso
e le due liste potevano divergere senza che nulla lo segnalasse: aggiungere una
API richiedeva di ricordarsi di aggiungerla in due posti, e una dimenticanza
significava "404 API sconosciuta" invece di un errore esplicito in sviluppo.

Qui ogni rotta è dichiarata una volta sola, con la sua guardia esplicita:

    GET_ROUTES = {
        "/api/state": Route(handler="_stato"),
        ...
    }

Le guardie non sono un dettaglio estetico, sono il contratto di sicurezza:

  - `localhost`     l'endpoint è riservato a chi è già sul PC del docente.
                    E' il default di quasi tutte le API.
  - `pubblica` esiste solo come valore riconosciuto dal registro: nessuna
    rotta attuale lo usa (classifica e timer rimossi).

La tabella è l'unica fonte di verità: `panel.py` la interroga e, se un path
risulta sconosciuto, il test `test_panel_routes.py` lo segnala.
"""
from __future__ import annotations

# ------------------------------------------------------------------ guardie
LOCALHOST = "localhost"      # solo dal PC del docente (loopback)
PUBBLICA = "pubblica"        # raggiungibile da chiunque sulla rete


class Route:
    """Una rotta del pannello: metodo da chiamare, guardia e forma dell'errore.

    `method` è il nome del metodo di PanelHandler (senza il `_`), così il
    registro non deve conoscere la classe e resta testabile da solo.

    `err` dice come il corpo di un'eccezione deve tornare al chiamante, perché
    non è uniforme e la differenza è parte del contratto:

      "started"  {"started": false, "reason": ...}   generazione rifiutata
      "ok"       {"ok": false, "error": ...}         operazione semplice
      None       la rotta gestisce da se ogni errore (upload, PIN, 409...)

    `query` True se il metodo riceve la query string oltre al body.
    `rate_limit` True per le rotte che avviano una generazione (le sole
    costose): senza il freno anti-abusi, un doppio click ripete una build.
    """

    __slots__ = ("method", "guardia", "doc", "err", "query", "rate_limit")

    def __init__(self, method, guardia=LOCALHOST, doc="", err="ok",
                 query=False, rate_limit=False):
        self.method = method
        self.guardia = guardia
        self.doc = doc
        self.err = err
        self.query = query
        self.rate_limit = rate_limit

    def __repr__(self):
        return f"Route({self.method!r}, {self.guardia!r})"


# Tutte le API del pannello lavorano sulla configurazione e sul filesystem
# del docente: solo localhost, nessuna eccezione sulla rete di classe.
LOCAL = LOCALHOST
GET_ROUTES = {
    "/api/state": Route("stato", LOCAL, "stato del lavoro in corso"),
    "/api/log": Route("log", LOCAL, "log in tempo reale"),
    "/api/build": Route("build", LOCAL, "genera da file/link", rate_limit=True),
    "/api/export_single": Route("export_single", LOCAL, "esporta file HTML unico"),
    "/api/export_zip": Route("export_zip", LOCAL, "esporta lezione in ZIP"),
    "/api/progress": Route("progresso", LOCAL, "avanzamento"),
    "/api/history": Route("history", LOCAL, "cronologia generazioni"),
    "/api/lan": Route("lan", LOCAL, "indirizzo LAN e lezione condivisa"),
    "/api/qr": Route("qr", LOCAL, "QR della lezione"),
    "/api/diagnostica": Route("diagnostica", LOCAL, "diagnostica"),
    "/api/diagnostica_rapida": Route("diagnostica_rapida", LOCAL, "diagnostica rapida"),
    "/api/llm_status": Route("llm_status", LOCAL, "stato probe LLM"),
    "/api/llm_models": Route("llm_models", LOCAL, "modelli LLM disponibili"),
    "/api/llm_probe": Route("llm_probe", LOCAL, "prova modelli LLM ora"),
    "/api/llm_cache": Route("llm_cache", LOCAL, "uso della cache LLM"),
    "/api/prompt_preview": Route("prompt_preview", LOCAL, "anteprima prompt e stime"),
    "/api/backups": Route("backups", LOCAL, "elenco backup automatici delle lezioni"),
    "/api/diagnostic_report": Route("diagnostic_report", LOCAL, "report diagnostico"),
    "/api/diagnostica_report": Route("diagnostic_report", LOCAL, "report diagnostico (alias)"),
    "/api/cleanup_preview": Route("cleanup_preview", LOCAL, "anteprima pulizia file temporanei"),
    "/api/archive_preview": Route("archive_preview", LOCAL, "anteprima archiviazione export/report"),
    "/api/trash_batches": Route("trash_batches", LOCAL, "batch cestino pulizia"),
    "/api/trash_detail": Route("trash_detail", LOCAL, "dettaglio batch cestino"),
    "/api/trash_undo_preview": Route("trash_undo_preview", LOCAL, "preflight ripristino cestino"),
    "/api/space_summary": Route("space_summary", LOCAL, "riepilogo spazio recuperabile"),
    "/api/maintenance_status": Route("maintenance_status", LOCAL, "stato manutenzione unificato"),
    "/api/logs_download": Route("logs_download", LOCAL, "scarica i log"),
    "/api/lesson_data": Route("lesson_data", LOCAL, "dati di una slide"),
    "/api/settings": Route("settings", LOCAL, "impostazioni pubbliche"),
    "/api/search": Route("search", LOCAL, "cerca nel contenuto delle lezioni"),
}

# POST: ogni rotta e' una mutazione e passa dal controllo PIN del docente
# (impostato in `do_POST`). Le rotte con `err=None` gestiscono da se ogni
# errore, perché hanno un contratto proprio (413 sull'upload, 409 su
# cancel_job, doppio controllo del PIN su settings).
POST_ROUTES = {
    "/api/build": Route("build", LOCAL, "genera da file/link",
                        err="started", rate_limit=True),
    "/api/build_text": Route("build_text", LOCAL, "genera da testo incollato",
                             err="started", rate_limit=True),
    "/api/build_topic": Route("build_topic", LOCAL, "genera da descrizione di argomento",
                              err="started", rate_limit=True),
    "/api/move_slide": Route("move_slide", LOCAL, "sposta una slide"),
    "/api/add_slide": Route("add_slide", LOCAL, "aggiungi slide"),
    "/api/delete_slide": Route("delete_slide", LOCAL, "elimina slide"),
    "/api/lesson_action": Route("lesson_action", LOCAL, "share/rename/elimina lezione"),
    "/api/upload": Route("upload", LOCAL, "carica materiale", err=None),
    "/api/import_lesson": Route("import_lesson", LOCAL, "importa lezione da ZIP", err=None),
    "/api/cancel_queue": Route("cancel_queue", LOCAL, "svuota la coda", err=None),
    "/api/cancel_job": Route("cancel_job", LOCAL, "annulla il lavoro in corso", err=None),
    "/api/settings": Route("settings", LOCAL, "salva le impostazioni", err=None),
    "/api/llm_probe": Route("llm_probe", LOCAL, "avvia prova modelli LLM"),
    "/api/llm_config": Route("llm_config", LOCAL, "salva config LLM probe"),
    "/api/llm_history_clear": Route("llm_history_clear", LOCAL, "svuota storico probe"),
    "/api/llm_cache_clear": Route("llm_cache_clear", LOCAL, "svuota la cache LLM"),
    "/api/restore_backup": Route("restore_backup", LOCAL, "ripristina un backup di lezione"),
    "/api/save_slide": Route("save_slide", LOCAL, "salva una slide"),
    "/api/clear_history": Route("clear_history", LOCAL, "svuota la cronologia", err=None),
    "/api/archive_exports": Route("archive_exports", LOCAL, "archivia export/report", err=None),
    "/api/cleanup": Route("cleanup", LOCAL, "sposta nel cestino file temporanei/rigenerabili", err=None),
    "/api/cleanup_undo": Route("cleanup_undo", LOCAL, "ripristina pulizia da cestino", err=None),
    "/api/trash_empty": Route("trash_empty", LOCAL, "svuota cestino pulizia", err=None),
    "/api/refresh_player": Route("refresh_player", LOCAL, "aggiorna il player", err=None),
    "/api/restart_lan": Route("restart_lan", LOCAL, "riavvia il pannello in modalita' rete di classe", err=None),
}


def lookup(method, path):
    """Rotta per metodo e path, oppure None se il path non e' dichiarato."""
    return (GET_ROUTES if method == "GET" else POST_ROUTES).get(path)


def declared(method):
    """Elenco dei path dichiarati per un metodo (per i test)."""
    return set(GET_ROUTES if method == "GET" else POST_ROUTES)


__all__ = ["Route", "GET_ROUTES", "POST_ROUTES", "LOCALHOST",
           "PUBBLICA", "lookup", "declared"]
