# -*- coding: utf-8 -*-
"""Restyling 35: panoramica + swipe del player, spazio di lavoro del pannello,
hub in livrea, consolidamenti CSS e tetto al download del modello Whisper.

Come gli altri test di questo progetto, le asserzioni sono sulle stringhe dei
sorgenti/finito generato: sono le guardie che impediscono di tornare indietro
(rimozione accidentale di una regola, riassunzione di un duplicato).
"""
import io
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")


def _player(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova Restyling", tema="dark")
    return (tmp_path / "index.html").read_text(encoding="utf-8")


# --------------------------------------------------------------- panoramica
def test_panoramica_esiste_in_template_js_e_css(tmp_path):
    html = _player(tmp_path)
    assert 'id="btnOverview"' in html and 'id="ovbox"' in html and 'id="ovgrid"' in html
    assert "function overview()" in PLAYER_JS
    assert "_ovTipo" in PLAYER_JS and "OV_LABELS" in PLAYER_JS
    assert "#ovbox" in PLAYER_CSS and ".ovtile" in PLAYER_CSS
    # il tasto O e la riga nella guida tastiera
    assert "e.key === 'o'" in PLAYER_JS
    assert "panoramica di tutte le slide" in html


def test_panoramica_rispetta_la_modalita_focus():
    """Nel percorso ?attivita=N non esistono salti alle slide esterne: la
    griglia non deve aprirsi (sarebbe un varco intorno alla restrizione)."""
    corpo = PLAYER_JS.split("(function overview()")[1].split("apriBtn.onclick")[0]
    assert "if (FOCUS) return;" in corpo
    # i titoli passano da textContent (el()); l'unico innerHTML consentito e'
    # lo svuotamento della griglia a ogni apertura, mai dati delle slide
    assert "t.appendChild(el('span', 'ovt'" in corpo
    assegnazioni = re.findall(r"innerHTML\s*=\s*[^;\n]+", corpo)
    assert assegnazioni == ["innerHTML = ''"], assegnazioni


def test_swipe_col_dito_guarda_i_controlli_trascinabili():
    assert "(function swipeNav()" in PLAYER_JS
    for protetto in (".clpill", ".seqchip", ".fcard", ".wbkta"):
        assert protetto in PLAYER_JS, f"lo swipe non protegge {protetto}"
    # in focus, indietro non scende sotto la prima slide del percorso
    assert "cur > FOCUS_STOP" in PLAYER_JS


# --------------------------------------------------------------- consolidamenti
def test_css_player_senza_duplicati_di_cascata():
    """Solo #slide in stampa/media puo' ripetersi per i contesti; le regole
    base non devono essere ridefinite in coda al file."""
    pulito = re.sub(r"/\*.*?\*/", "", PLAYER_CSS, flags=re.S)
    for sel in (r"^#pfill \{", r"^\.opt \{", r"^\.opt \.letter \{", r"^\.callout \{"):
        occ = re.findall(sel, pulito, flags=re.M)
        assert len(occ) == 1, f"{sel}: {len(occ)} definizioni base (attesa 1)"


def test_animazioni_inutili_o_costose_rimosse():
    # progshine animava background-position su un gradiente fermo, per sempre
    assert "progshine" not in PLAYER_CSS
    # stpulse animava box-shadow (repaint a ogni frame) in parallelo a pulseS
    assert "stpulse" not in PLAYER_CSS
    assert "pulseS" in PLAYER_CSS  # resta l'impulso sul pseudo-elemento


def test_css_pannello_senza_standard_duplicati():
    pulito = re.sub(r"/\*.*?\*/", "", PANEL_CSS, flags=re.S)
    for sel in (r"^\.card\{", r"^\.mk\{", r"^\.upzone\{", r"^#log\{"):
        occ = re.findall(sel, pulito, flags=re.M)
        assert len(occ) == 1, f"{sel}: {len(occ)} definizioni (attesa 1)"


# --------------------------------------------------------------- pannello a due colonne
def test_pannello_due_colonne_su_schermo_largo():
    assert "@media (min-width:1180px)" in PANEL_CSS
    assert "grid-template-areas" in PANEL_CSS
    for area in ("area-gen", "area-lez", "area-log", "area-sh", "area-set"):
        assert area in PANEL_HTML, f"manca la classe {area} in index.html"
        assert f".{area}{{grid-area:" in PANEL_CSS.replace(" ", ""), area
    # in stampa la griglia si scioglie: niente aree su carta
    assert ".wrap{display:block" in PANEL_CSS.replace(" ", "")


# --------------------------------------------------------------- hub in livrea
def test_hub_css_in_livrea_del_marchio():
    hub = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
    assert ".card" in hub and ":focus-visible" in hub
    assert "#e5566f" in hub and "#ff8a3d" in hub  # gradiente del marchio
    regole = re.sub(r"/\*.*?\*/", "", hub, flags=re.S)
    assert "#5b7bd5" not in regole  # il blu estraneo non e' piu' usato


# --------------------------------------------------------------- sicurezza
def test_download_modello_whisper_ha_un_tetto():
    src = (BASE / "tools" / "whisper_cpp.py").read_text(encoding="utf-8")
    assert "_MODEL_MAX_BYTES" in src
    corpo = src.split("def model_path")[1].split("def _to_wav16k")[0]
    assert "scaricati > _MODEL_MAX_BYTES" in corpo
    assert "copyfileobj(resp, fh)" not in corpo  # copia senza limite rimossa


def test_nessun_escape_invalido_nelle_docstring_node():
    """`%LOCALAPPDATA%\\Programs` in una docstring normale e' un escape
    invalido (\\P): Python lo segnala come DeprecationWarning a ogni run."""
    for nome in ("new_lesson.py",):
        src = io.open(BASE / "src" / nome, encoding="utf-8").read()
        assert 'def _find_node():\n    r"""' in src
