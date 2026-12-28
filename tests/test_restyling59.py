# -*- coding: utf-8 -*-
"""Giro 59: code review del player (tre bug veri), upload più sicuri,
pannello senza stili inline, pillola di stato.

- main.js: `function aggiorna()` era duplicata con un blocco annidato: il
  richiamo esterno non faceva nulla e l'etichetta Schermo/Esci non si
  aggiornava mai. In più `span:not(.ic)` colpiva `.ico` (l'SVG) del bottone
  in testata: ora si cerca `.lbl` e poi il testo semplice del menu.
- main.js: `btnContrast._apply` non esisteva da nessuna parte: dopo il clic o
  Ctrl+Alt+T l'icona del contrasto restava ◐. Ora un solo `paintContrastBtn()`
  ridipinge icona, classe e titolo a ogni cambio.
- main.js: il suggerimento di «trova l'errore» era troncato a metà frase
  ("la parte sbagliata è “") per una concatenazione persa: torna `+ badPhrase`.
- uploads: nomi non scrivibili su Windows (caratteri vietati, punto finale,
  CON/NUL/COM1...) rifiutati con un messaggio chiaro invece di un OSError.
- pannello: via i 19 style="" dal markup (classi utility), statusline come
  pillola con indicatore verde/rosso, lan e cronologia caricate in parallelo.
"""
import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")


# ------------------------------------------------------------- player: bug
def test_mainjs_aggiorna_non_duplicata():
    """La doppia `function aggiorna() {` annidava il corpo: il richiamo
    esterno dichiarava soltanto una funzione e non aggiornava nulla."""
    assert "function aggiorna() {\n  function aggiorna() {" not in PLAYER_JS
    assert PLAYER_JS.count("function aggiorna() {") == 1


def test_mainjs_etichetta_schermo_intero_non_colpisce_la_icona():
    """`span:not(.ic)` colpiva `.ico` (lo span dell'SVG) del bottone in
    testata: si cerca prima `.lbl`, poi il testo semplice del menu."""
    assert "n.querySelector('span:not(.ic)')" not in PLAYER_JS
    assert "n.querySelector('.lbl') || n.querySelector('span:not(.ic):not(.ico)')" in PLAYER_JS


def test_mainjs_contrasto_ridipinge_il_bottone():
    """`btnContrast._apply` non esisteva: dopo il clic l'icona restava ◐."""
    assert "btnContrast._apply" not in PLAYER_JS
    assert "function paintContrastBtn()" in PLAYER_JS
    assert "btnContrast.onclick = () => toggleContrast();" in PLAYER_JS
    assert PLAYER_JS.count("paintContrastBtn();") >= 3


def test_mainjs_suggerimento_errore_non_troncato():
    """Il testo si fermava a `“` senza la frase sbagliata né la chiusura."""
    assert "+ badPhrase + '\\u201d.';" in PLAYER_JS
    assert "Suggerimento: la parte sbagliata \\u00e8 \\u201c'" in PLAYER_JS


# --------------------------------------------------------------- uploads
def test_uploads_rifiuta_nomi_non_scrivibili(tmp_path):
    from tools.uploads import save_upload
    ext = {".txt"}
    for brutto in ("CON.txt", "nul.txt", "com1.txt", 'a<b>.txt',
                   'a|b.txt', 'a?b.txt', "nome" + chr(0) + ".txt"):
        with pytest.raises(ValueError):
            save_upload(tmp_path, brutto, b"x", ext, 100)
    # un nome con spazi e parentesi resta valido
    name, _, _ = save_upload(tmp_path, "lezione (2).txt", b"ok", ext, 100)
    assert name == "lezione (2).txt"


# ------------------------------------------------------------- pannello
def test_pannello_senza_style_inline():
    """Gli spazi e le dimensioni stavano in 19 style="" sparsi: ora sono
    classi utility in panel.css."""
    assert 'style="' not in PANEL_HTML
    for cls in ("upcenter", "sm", "mt8", "mt10", "mt14", "mt16", "mb8",
                "upcount", "chkline"):
        assert f".{cls}{{" in PANEL_CSS, f"manca la utility .{cls}"
        assert f"{cls}" in PANEL_HTML, f"la utility .{cls} non e' nel markup"


def test_statusline_a_pillola_con_indicatore():
    assert "#statusline::before" in PANEL_CSS
    assert "#statusline.off::before" in PANEL_CSS
    assert "classList.add('off')" in PANEL_JS
    assert "classList.remove('off')" in PANEL_JS
    # dopo un errore il ridisegno non deve restare bloccato dalla firma uguale
    assert "if ($('#statusline').classList.contains('off')) _stateSig = '';" in PANEL_JS


def test_loadlan_in_parallelo():
    """Lan e cronologia partivano con due await in fila."""
    assert "const histP = api('history').catch(() => null);" in PANEL_JS
    assert "const h = await histP;" in PANEL_JS
