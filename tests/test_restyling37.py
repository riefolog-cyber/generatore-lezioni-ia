# -*- coding: utf-8 -*-
"""Restyling 37: dialoghi in pagina (niente alert/confirm/prompt del browser),
modale esame del player, Esc/focus per badge e panoramica, tema iniziale da
config/sistema, ricerca nell'hub LAN, lockfile senza edge-tts.
"""
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")

_NATIVO = re.compile(r"(?<![\w.])((alert|confirm|prompt)\()")


def _senza_commenti(src):
    """Le righe-commento possono citare prompt()/confirm() per documentarli:
    contano solo le chiamate vere, quindi le righe di commento si escludono."""
    return "\n".join(l for l in src.splitlines()
                     if not l.strip().startswith(("//", "/*", "*")))


# --------------------------------------------------------------- pannello
def test_pannello_zero_dialoghi_di_sistema():
    pulito = _senza_commenti(PANEL_JS)
    assert not _NATIVO.search(pulito), [
        l.strip()[:100] for l in pulito.splitlines() if _NATIVO.search(l)]
    assert 'id="dlgOv"' in PANEL_HTML and 'id="dlgInp"' in PANEL_HTML
    assert "function dlgConferma(" in PANEL_JS
    assert "function dlgPrompt(" in PANEL_JS
    assert "function dlgMsg(" in PANEL_JS
    assert ".dlgbox" in PANEL_CSS and ".dlgmsg" in PANEL_CSS


def test_prompt_pin_e_password_e_dialoghi_chiusi_con_esc():
    corpo = PANEL_JS.split("async function askPin()")[1].split("\n}")[0]
    assert "dlgPrompt('Inserisci il PIN docente:', '', true)" in corpo
    assert "e.key === 'Escape'" in PANEL_JS
    assert "e.key === 'Tab'" in PANEL_JS  # trappola del focus nei dialoghi


def test_testo_stantio_voce_rimosso_dai_dialoghi():
    assert "voce legge questo testo" not in PANEL_JS
    assert "Audio, sottotitoli" not in PANEL_JS


def test_tema_pannello_segue_il_sistema():
    assert "prefers-color-scheme: light" in PANEL_JS
    assert "localStorage.getItem('panel-theme') || ''" in PANEL_JS


# --------------------------------------------------------------- player
def test_esame_senza_finestre_di_sistema():
    pulito = _senza_commenti(PLAYER_JS)
    assert not _NATIVO.search(pulito), [
        l.strip()[:100] for l in pulito.splitlines() if _NATIVO.search(l)]
    assert "function confermaEsame()" in PLAYER_JS
    assert "function avviaEsame()" in PLAYER_JS
    assert "#cfbox" in PLAYER_CSS and ".cfcard" in PLAYER_CSS
    # il bottone sicuro (Annulla) prende il focus: Invio non avvia per sbaglio
    assert "noB.focus();" in PLAYER_JS


def test_cfbox_nel_template(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova 37", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'id="cfbox"' in html and 'id="cfOk"' in html and 'id="cfNo"' in html


def test_badge_e_panoramica_chiusi_con_esc_e_trappola():
    corpo = PLAYER_JS.split("function openBadges()")[1].split("\nfunction ")[0]
    assert "e.key === 'Escape'" in corpo
    assert "e.key === 'Tab'" in corpo
    assert "aria-modal" in corpo
    # il bottone Badge del menu deve essere collegato (prima non lo era: morto)
    assert "_btnBadges.onclick = () => openBadges();" in PLAYER_JS
    # anche la panoramica trattiene il Tab
    ov = PLAYER_JS.split("(function overview()")[1].split("(function swipeNav()")[0]
    assert "e.key === 'Tab'" in ov


def test_tema_player_rispetta_quello_del_template():
    assert "document.documentElement.dataset.theme || 'dark'" in PLAYER_JS
    blocco = PLAYER_JS.split("let startTheme =")[1].split("applyTheme(startTheme)")[0]
    assert "prefers-color-scheme: light" in blocco


def test_innerhtml_player_solo_svuotamenti_o_letterali():
    """I testi delle slide passano da textContent/el(): nessun sink deve
    ricevere dati. Gli assegnamenti ammessi sono '' (svuotamento) o un
    letterale statico tra apici."""
    assert "innerHTML +=" not in PLAYER_JS
    righe = [l.strip() for l in PLAYER_JS.splitlines() if "innerHTML" in l and "=" in l]
    for r in righe:
        assert "${" not in r and "`" not in r, r


# --------------------------------------------------------------- hub + lock
def test_hub_con_ricerca():
    src = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    corpo = src.split("def _hub_page():")[1].split("\ndef serve(")[0]
    assert 'id="hubq"' in corpo and "addEventListener('input'" in corpo
    css = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
    assert ".search" in css


def test_lockfile_senza_edge_tts():
    lock = (BASE / "config" / "requirements.lock").read_text(encoding="utf-8")
    assert not re.search(r"^edge-tts==", lock, flags=re.M)
    assert "python-docx==1.2.0" in lock and "pypdf==" in lock
    # e nel codice non c'e' nessun import rimpianto
    for f in list(BASE.glob("*.py")) + list((BASE / "tools").rglob("*.py")):
        assert "edge_tts" not in f.read_text(encoding="utf-8", errors="ignore"), f
