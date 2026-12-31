# -*- coding: utf-8 -*-
"""Interfaccia del pannello: HTML, CSS e JavaScript in file reali.

Prima era una stringa Python di ~1120 righe dentro `panel_ui.py`: nessun
editor di sintassi poteva controllarla, nessun lint poteva segnalare un errore,
e un mistype nel JavaScript arrivava in produzione. Ora i tre pezzi sono file
separati e ispezionabili, e questo modulo li ricompone per chi chiama
`PANEL_HTML` (pannello e test non cambiano).

`PANEL_CSP` e' la Content-Security-Policy del documento del pannello: invece
di concedere `'unsafe-inline'` a tutta la pagina (che renderebbe eseguibile
qualunque markup iniettato), cita l'hash sha256 dei due blocchi inline esatti
(`<style>` e `<script>`): il browser li esegue perche' combaciano, e qualsiasi
altro script o stile iniettato viene rifiutato.

`panel.js` viene anche validato con `node --check` dalla suite di test.
"""
import base64
import hashlib
from pathlib import Path

_DIR = Path(__file__).resolve().parent


def _leggi(nome):
    return (_DIR / nome).read_text(encoding="utf-8")


def _csp_hash(testo):
    """Valore `sha256-…` per la CSP di un blocco inline (testo esatto)."""
    return "sha256-" + base64.b64encode(
        hashlib.sha256(testo.encode("utf-8")).digest()).decode("ascii")


def build_html():
    """Il pannello completo, identico a prima: gli stessi byte."""
    return (_leggi("index.html")
            .replace("@@CSS@@", "<style>\n" + _leggi("panel.css") + "\n</style>")
            .replace("@@JS@@", "<script>\n" + _leggi("panel.js") + "\n</script>"))


PANEL_HTML = build_html()

# Contenuto esatto dei blocchi inline così come finiscono in PANEL_HTML.
_CSS_INLINE = "\n" + _leggi("panel.css") + "\n"
_JS_INLINE = "\n" + _leggi("panel.js") + "\n"
PANEL_CSP = (
    "default-src 'self'; "
    f"script-src 'self' '{_csp_hash(_JS_INLINE)}'; "
    f"style-src 'self' '{_csp_hash(_CSS_INLINE)}'; "
    "img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; "
    "font-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'")

__all__ = ["PANEL_HTML", "PANEL_CSP", "build_html"]

