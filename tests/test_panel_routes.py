# -*- coding: utf-8 -*-
"""Il registro delle rotte del pannello deve combaciare con i metodi reali.

Storia: `panel.py` instradava le richieste con due catene di `if path == ...`
(una per GET, una per POST). Ogni endpoint era definito in un solo punto ma le
due liste potevano divergere: una rotta dimenticata in una delle due catene
rispondeva "404 API sconosciuta" invece di un errore esplicito, e le guardie
(localhost / PIN docente) erano implicite nella POSIZIONE dell'`if` invece che
dichiarate.

Ora `tools/panel_routes.py` è l'unica fonte di verità. Questi test verificano
che ogni rotta dichiarata abbia davvero il metodo corrispondente su
PanelHandler: è il controllo che mancava e che rendeva le due catene fragili.
"""
import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import panel  # noqa: E402
from tools import panel_routes  # noqa: E402


# ------------------------------------------------------------- completezza
@pytest.mark.parametrize("metodo", ["GET", "POST"])
def test_ogni_rotta_ha_il_suo_metodo(metodo):
    """Ogni rotta dichiarata deve avere il metodo che il dispatch invoca."""
    mancanti = []
    for path, rotta in (panel_routes.GET_ROUTES if metodo == "GET"
                        else panel_routes.POST_ROUTES).items():
        if rotta.guardia == panel_routes.PUBBLICA:
            continue          # gestita in do_POST, chiama _classifica_post()
        prefisso = "_api_" if metodo == "GET" else "_post_"
        nome = prefisso + rotta.method
        if not callable(getattr(panel.PanelHandler, nome, None)):
            mancanti.append(f"{path} -> {nome}")
    assert not mancanti, "rotte senza implementazione: " + ", ".join(mancanti)


def test_nessun_metodo_di_rotta_e_orfano():
    """Un metodo _api_*/_post_* che non è nel registro non verrebbe mai chiamato."""
    dichiarati = {"_api_" + r.method for r in panel_routes.GET_ROUTES.values()}
    dichiarati |= {"_post_" + r.method for r in panel_routes.POST_ROUTES.values()}
    # metodi con contratto proprio, non passano dal dispatch generico
    propri = {"_post_api", "_post_settings", "_post_refresh_player",
              "_post_upload", "_post_cancel_queue", "_post_cancel_job",
              "_post_clear_history"}
    orfani = set()
    for nome in dir(panel.PanelHandler):
        if not (nome.startswith("_api_") or nome.startswith("_post_")):
            continue
        if nome in propri or nome in dichiarati:
            continue
        if callable(getattr(panel.PanelHandler, nome, None)):
            orfani.add(nome)
    assert not orfani, f"metodi che nessuna rotta chiama: {sorted(orfani)}"


# ------------------------------------------------------------------ guardie

def test_nessuna_rotta_per_classifica_o_timer():
    """Classifica di classe e timer sincronizzato sono stati rimossi: il
    player non chiama il server, quindi nessuna rotta deve esistere per loro."""
    for tabella in (panel_routes.GET_ROUTES, panel_routes.POST_ROUTES):
        for path in ("/api/classifica", "/api/classifica_export",
                     "/api/reset_classifica", "/api/class_timer"):
            assert path not in tabella, path
    # e nessuna rotta chiede guardie speciali: tutto e' solo-localhost
    assert all(r.guardia == panel_routes.LOCALHOST
               for r in panel_routes.GET_ROUTES.values())
    assert all(r.guardia == panel_routes.LOCALHOST
               for r in panel_routes.POST_ROUTES.values())



def test_tutte_le_api_sono_riservate_a_localhost():
    """Configurazione, filesystem e QR non escono mai dal PC del docente:
    lista chiusa, nessuna eccezione (classifica e timer rimossi)."""
    for path, rotta in panel_routes.GET_ROUTES.items():
        assert rotta.guardia == panel_routes.LOCALHOST, f"{path} non e' localhost-only"
    for path, rotta in panel_routes.POST_ROUTES.items():
        assert rotta.guardia == panel_routes.LOCALHOST, f"{path} POST non e' localhost-only"



def test_nessuna_api_pubblica_in_lettura():
    pubbliche = [p for p, r in panel_routes.GET_ROUTES.items()
                 if r.guardia == panel_routes.PUBBLICA]
    assert pubbliche == [], pubbliche



def test_timer_rimosso_dal_pannello_e_dal_modulo():
    import panel
    from tools import shared_lesson
    assert not hasattr(panel.PanelHandler, "_api_class_timer")
    assert not hasattr(panel.PanelHandler, "_post_class_timer")
    assert not hasattr(shared_lesson, "get_timer")
    assert not hasattr(shared_lesson, "set_timer")



def test_nessuna_rotta_aperta_alla_rete():
    """Ogni rotta pubblica significherebbe dati del docente sulla Wi-Fi:
    elenco chiuso (vuoto da quando classifica e timer sono stati rimossi)."""
    pubbliche = [p for p, r in panel_routes.POST_ROUTES.items()
                 if r.guardia == panel_routes.PUBBLICA]
    assert pubbliche == [], pubbliche
    for tabella, nome in ((panel_routes.GET_ROUTES, "GET"),
                          (panel_routes.POST_ROUTES, "POST")):
        for path, rotta in tabella.items():
            assert rotta.guardia == panel_routes.LOCALHOST,                 f"{nome} {path}: guardia {rotta.guardia!r}"


# ------------------------------------------------------------ rate limiting
def test_solo_le_generazioni_hanno_il_freno_anti_abusi():
    """Il rate limit serve alle rotte costose: metterlo ovunque blocca il pannello."""
    con_freno = {p for p, r in panel_routes.POST_ROUTES.items() if r.rate_limit}
    assert con_freno == {"/api/build", "/api/build_text", "/api/build_topic"}, con_freno


# ------------------------------------------------------------- contratti
def test_la_forma_dell_errore_e_dichiarata():
    """Le due forme esistono perché il pannello le legge in modo diverso."""
    for path, rotta in panel_routes.POST_ROUTES.items():
        assert rotta.err in ("started", "ok", None), f"{path}: err={rotta.err!r}"
    assert panel_routes.POST_ROUTES["/api/build"].err == "started"
    assert panel_routes.POST_ROUTES["/api/add_slide"].err == "ok"


def test_le_rotte_con_contratto_proprio_ricevono_il_parsed():
    """`err=None` = la rotta gestisce da se ogni errore: il metodo riceve `parsed`.

    Il dispatcher chiama `_post_<method>(parsed)` per queste rotte e senza
    argomenti per le altre. Un metodo con la firma sbagliata non fallisce nei
    test (basta che esista) ma a runtime, con un TypeError e una risposta vuota:
    è successo con il timer di classe.
    """
    import inspect
    for path, rotta in panel_routes.POST_ROUTES.items():
        nome = "_post_" + rotta.method
        metodo = getattr(panel.PanelHandler, nome, None)
        if not callable(metodo):
            continue
        posizionali = [p for p in inspect.signature(metodo).parameters.values()
                      if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        if rotta.err is None:
            assert len(posizionali) == 2, f"{path}: {nome} deve ricevere parsed"
        elif rotta.query:
            assert len(posizionali) == 2, f"{path}: {nome} deve ricevere la query"
        else:
            assert len(posizionali) == 1, f"{path}: {nome} non deve ricevere argomenti"



def test_nessuna_rotta_dichiarata_e_ignorata():
    """Un path presente in entrambe le liste deve chiamare lo stesso metodo."""
    get = panel_routes.declared("GET")
    post = panel_routes.declared("POST")
    for path in get & post:
        a, b = panel_routes.GET_ROUTES[path], panel_routes.POST_ROUTES[path]
        assert a.method == b.method, f"{path}: GET e POST chiamano metodi diversi"
    assert "/api/classifica" not in post and "/api/classifica" not in get


