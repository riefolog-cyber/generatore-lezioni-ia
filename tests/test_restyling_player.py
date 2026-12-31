# -*- coding: utf-8 -*-
"""Test storici di restyling consolidati per tema.

File originali: test_restyling35.py, test_restyling38.py, test_restyling39.py, test_restyling40.py, test_restyling43.py, test_restyling50.py, test_restyling52.py, test_restyling56.py, test_restyling63.py, test_restyling80.py, test_restyling93.py, test_restyling94.py, test_restyling96.py, test_restyling97.py, test_restyling99.py.
Le sezioni restano autonome; eventuali nomi duplicati sono suffissati con _rNN.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import io
import re
import sys
from pathlib import Path
import time
import json
import shutil
import subprocess
import pytest
import functools
import http.server
import os
import tempfile
import threading
import urllib.parse

import player_template as pt
from tools import report_style



# ============================================================
# Sezione originale: tests/test_restyling35.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 35: panoramica + swipe del player, spazio di lavoro del pannello,
hub in livrea, consolidamenti CSS e tetto al download del modello Whisper.

Come gli altri test di questo progetto, le asserzioni sono sulle stringhe dei
sorgenti/finito generato: sono le guardie che impediscono di tornare indietro
(rimozione accidentale di una regola, riassunzione di un duplicato).
"""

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

# ============================================================
# Sezione originale: tests/test_restyling38.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 38: keyframe direzionali del player (c'erano solo nel JS),
titolo della scheda per slide, stampa completa (narrazione e tutti i tipi
di attività), dropzone accessibile con vero bottone Sfoglia, log che non
strappa lo scroll, hub con le più recenti in cima, docstring export_single.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")


# --------------------------------------------------------------- player
def test_keyframe_direzionali_esistono():
    assert "@keyframes slideInF" in PLAYER_CSS
    assert "@keyframes slideInB" in PLAYER_CSS
    # il JS li assegna davvero (prima puntava a keyframes inesistenti)
    assert "slideInF" in PLAYER_JS and "slideInB" in PLAYER_JS


def test_titolo_scheda_per_slide():
    assert "document.title = (i + 1) + '/' + slides.length" in PLAYER_JS


def test_stampa_include_tutti_i_blocchi():
    corpo = PLAYER_JS.split("function printLesson()")[1].split("const w = window.open")[0]
    for pezzo in ("b.match", "b.scenario", "b.errore", "b.workbook", "b.img",
                  "s.narration", "risposta corretta", "Correzione:"):
        assert pezzo in corpo, pezzo
    # i contenuti delle slide restano escapati anche nei rami nuovi
    assert "esc(pr.term" in corpo and "esc(b.errore.brano" in corpo


# --------------------------------------------------------------- pannello
def test_dropzone_senza_role_button_annidato():
    assert 'id="upzone" role="button"' not in PANEL_HTML
    assert 'id="btnBrowse"' in PANEL_HTML
    assert "_btnBrowse.onclick = () => upFile.click();" in PANEL_JS
    # niente piu' gestore tastiera sulla zona (ora c'e' un bottone vero)
    assert "upZone.addEventListener('keydown'" not in PANEL_JS


def test_log_rispetta_lo_scroll_del_lettore():
    assert "const vicino = el.scrollHeight - el.scrollTop - el.clientHeight < 48;" in PANEL_JS
    assert "if (vicino) el.scrollTop = el.scrollHeight;" in PANEL_JS


def test_picker_lezione_ripristina_il_focus():
    assert "_focusPrev = document.activeElement;" in PANEL_JS
    assert "if (_focusPrev && _focusPrev.focus) _focusPrev.focus();" in PANEL_JS


# --------------------------------------------------------------- hub
def test_hub_le_piu_recenti_in_cima(tmp_path, monkeypatch):
    import start_lesson
    dirs = []
    for nome, eta in (("Vecchia_lesson", 3000), ("Nuova_lesson", 10), ("Media_lesson", 1500)):
        d = tmp_path / nome
        d.mkdir()
        (d / "index.html").write_text("<html></html>", encoding="utf-8")
        (d / "lesson-data.js").write_text("//", encoding="utf-8")
        t = time.time() - eta
        (d / "index.html").touch()
        os.utime(d / "index.html", (t, t))
        dirs.append(d)
    monkeypatch.setattr(start_lesson, "list_lessons", lambda: list(dirs))
    html = start_lesson._hub_page()
    assert (html.index("Nuova_lesson") < html.index("Media_lesson")
            < html.index("Vecchia_lesson"))
    assert "Aggiornata il" in html


# --------------------------------------------------------------- export
def test_docstring_export_single_senza_audio_stantio():
    src = (BASE / "tools" / "export_single.py").read_text(encoding="utf-8")
    doc = src.split('"""')[1]
    assert "tracce audio incorporate in base64, se la lezione ne ha" not in doc
    assert "qualche MB" not in doc
    assert "data-URI" in doc

# ============================================================
# Sezione originale: tests/test_restyling39.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 39: modalita' Concentrazione del player, aria-live sui feedback
delle attivita', media query forced-colors/reduced-transparency, Copia log
nel pannello, testo GUI senza residui vocali.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")


# --------------------------------------------------------------- concentrazione
def test_concentrazione_nel_template_e_nel_js(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova 39", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'id="btnCalm"' in html and 'id="btnCalmExit"' in html
    assert "concentrazione (Esc per uscire)" in html
    assert "function vaiConcentrazione(on)" in PLAYER_JS
    assert "e.key === 'c'" in PLAYER_JS
    # due guardie: esame (timer visibile) e BES/DSA (menu a portata di mano)
    corpo = PLAYER_JS.split("function vaiConcentrazione(on)")[1].split("const _btnCalm")[0]
    assert "lessonMode === 'exam'" in corpo
    assert "&& BES" in corpo


def test_css_concentrazione_nasconde_anche_da_tastiera():
    assert "html.calm header" in PLAYER_CSS
    # visibility (non solo opacity): i bottoni nascosti escono dalla tab order
    blocco = PLAYER_CSS.split("html.calm header")[1].split("}")[0]
    assert "visibility: hidden" in blocco
    assert "pointer-events: none" in blocco
    assert "#btnCalmExit" in PLAYER_CSS


def test_esc_esce_dalla_concentrazione_in_entrambi_i_rami():
    assert PLAYER_JS.count("vaiConcentrazione(false)") >= 2


# --------------------------------------------------------------- aria-live
def test_feedback_annunciati_agli_screen_reader():
    assert "setAttribute('aria-live', 'polite')" in PLAYER_JS
    sweep = PLAYER_JS.split("setAttribute('aria-live', 'polite')")[0].split("querySelectorAll('.fb")[-1]
    for cls in (".vffb", ".seqmsg", ".cmpmsg", ".clmsg", ".wbkmsg"):
        assert cls in sweep, cls


# --------------------------------------------------------------- media a11y
def test_media_accessibilita_di_sistema():
    assert "@media (forced-colors: active)" in PLAYER_CSS
    assert "-webkit-text-fill-color: CanvasText" in PLAYER_CSS
    assert "@media (prefers-reduced-transparency: reduce)" in PLAYER_CSS
    assert "@media (forced-colors: active)" in PANEL_CSS
    assert "@media (prefers-reduced-transparency: reduce)" in PANEL_CSS
    hub = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
    assert "forced-colors:active" in hub


# --------------------------------------------------------------- pannello/gui
def test_copia_log_nel_pannello():
    html = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    assert 'id="btnCopyLog"' in html
    assert "navigator.clipboard.writeText" in PANEL_JS


def test_gui_senza_residui_vocali():
    src = (BASE / "src" / "app.py").read_text(encoding="utf-8")
    assert "(profilo, voce," not in src

# ============================================================
# Sezione originale: tests/test_restyling40.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 40: focus restituito alla chiusura di ricerca e QR a schermo
intero, meta theme-color sincronizzato col tema, guardia popup in stampa,
GUI tkinter in livrea scura, conteggio lezioni nell'hub.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


# --------------------------------------------------------------- player
def test_ricerca_chiude_con_focus_al_bottone():
    assert "function chiudiSearch()" in PLAYER_JS
    corpo = PLAYER_JS.split("function chiudiSearch()")[1].split("if (sbox && _btnSearch)")[0]
    assert "_btnSearch.focus()" in corpo
    # tutti i percorsi di chiusura passano da li'
    assert PLAYER_JS.count("chiudiSearch()") >= 4


def test_meta_theme_color_sincronizzato():
    corpo = PLAYER_JS.split("function applyTheme(tt)")[1].split("\n}")[0]
    assert 'meta[name="theme-color"]' in corpo
    assert "#f7f1e2" in corpo and "#1a150d" in corpo


def test_stampa_avvisa_se_popup_bloccato():
    corpo = PLAYER_JS.split("function printLesson()")[1].split("document.write")[0]
    assert "if (!w)" in corpo
    assert "popup" in corpo


# --------------------------------------------------------------- pannello
def test_qr_schermo_intero_restituisce_il_focus():
    assert "_qrPrev = document.activeElement;" in PANEL_JS
    assert "if (_qrPrev && _qrPrev.focus) _qrPrev.focus();" in PANEL_JS


# --------------------------------------------------------------- hub
def test_hub_mostra_il_numero_di_lezioni(tmp_path, monkeypatch):
    import start_lesson
    dirs = []
    for nome in ("Uno_lesson", "Due_lesson"):
        d = tmp_path / nome
        d.mkdir()
        (d / "index.html").write_text("<html></html>", encoding="utf-8")
        dirs.append(d)
    monkeypatch.setattr(start_lesson, "list_lessons", lambda: list(dirs))
    html = start_lesson._hub_page()
    assert "2 lezioni · scegli la lezione da aprire" in html


# --------------------------------------------------------------- GUI
def test_gui_in_livrea_scura():
    import tkinter as tk
    try:
        root = tk.Tk()
    except tk.TclError:
        import pytest
        pytest.skip("display non disponibile")
    try:
        import app as gui
        finestra = gui.App(root)
        assert str(root.cget("bg")).lower() == "#1a150d"
        assert finestra.lb_docx.cget("background").lower() == "#1a150d"
    finally:
        root.destroy()

# ============================================================
# Sezione originale: tests/test_restyling43.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 43: stazioni della mappa come veri bottoni (da tastiera),
picker lezioni con tessera-lettera, favicon del marchio ovunque, manifest
a tema, risultati di ricerca numerati, CLI selftest a colori su tty.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")


# --------------------------------------------------------------- player
def test_stazioni_mappa_sono_bottoni():
    assert "el('button', 'st')" in PLAYER_JS
    assert "el('div', 'st')" not in PLAYER_JS


def test_risultati_ricerca_numerati():
    assert "String(e.i + 1).padStart(2, '0')" in PLAYER_JS


def test_favicon_e_manifest_a_tema(tmp_path):
    import json
    import player_template as pt
    pt.write_player(tmp_path, "Prova 43", tema="light")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'rel="icon"' in html and "data:image/svg+xml" in html
    man = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert man["theme_color"] == "#f7f1e2" and man["background_color"] == "#f7f1e2"


def test_manifest_dark_resta_scuro(tmp_path):
    import json
    import player_template as pt
    pt.write_player(tmp_path, "Prova 43b", tema="dark")
    man = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert man["theme_color"] == "#1a150d"


# --------------------------------------------------------------- pannello
def test_picker_con_tessera_lettera():
    corpo = PANEL_JS.split("function renderFocusList()")[1].split("async function selectFocus")[0]
    assert 'class="ltile"' in corpo
    assert "fkind" not in corpo
    assert "#focusList .fkind" not in PANEL_CSS  # la regola vecchia e' via
    assert "#focusList .ltile" in PANEL_CSS


def test_favicon_pannello_e_hub():
    html = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    assert 'rel="icon"' in html
    src = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    assert 'rel=\\"icon\\"' in src or 'rel="icon"' in src


# --------------------------------------------------------------- CLI/GUI
def test_selftest_colori_e_niente_audio_stantio():
    src = (BASE / "tools" / "selftest.py").read_text(encoding="utf-8")
    assert "isatty()" in src and "NO_COLOR" in src
    assert "stats.get('audio'" not in src
    assert "file audio e sottotitoli" not in src


def test_gui_dimensioni_minime():
    assert "root.minsize(640, 480)" in (BASE / "src" / "app.py").read_text(encoding="utf-8")

# ============================================================
# Sezione originale: tests/test_restyling50.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 50: banner di ripresa con token del tema (niente inline scuro
ne' bottoni senza classi), scroll rispettosi di reduced-motion, messaggio
hub a filtro vuoto, banner CLI di start_lesson a colori su tty.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def test_banner_ripresa_usa_i_token():
    assert "rip.className = 'resume-bar'" in PLAYER_JS
    assert "rip.style.cssText" not in PLAYER_JS
    assert "#1d2b45" not in PLAYER_JS
    assert "daCapo.className = 'btn primary'" in PLAYER_JS
    assert ".resume-bar" in PLAYER_CSS
    assert "background:var(--d0)" in PLAYER_CSS.split(".resume-bar{")[1].split("}")[0]


def test_scroll_rispetta_reduced_motion():
    assert "REDUCED_MOTION ? 'auto' : 'smooth'" in PLAYER_JS
    assert "prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'" in PANEL_JS


def test_hub_messaggio_a_filtro_vuoto():
    src = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    corpo = src.split("def _hub_page():")[1].split("\ndef serve(")[0]
    assert "hubnone" in corpo
    assert "Nessuna lezione trovata" in corpo


def test_banner_serve_colorati_su_tty():
    src = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    assert '_c("1;35"' in src
    assert "isatty()" in src and "NO_COLOR" in src

# ============================================================
# Sezione originale: tests/test_restyling52.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 52: fallback offline del service worker (precedenza degli
operatori: CSS/JS non devono diventare index.html), activate che cancella
solo le cache della lezione corrente, tema sconosciuto normalizzato e
theme-color iniziale coerente col tema scelto.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

SW_OFFLINE_PROBE = r"""
if (typeof Response === 'undefined') { console.log('SKIP'); process.exit(2); }
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const handlers = {};
const css = new Response('/* CSS */', { status: 200 });
const index = new Response('<!-- INDEX -->', { status: 200 });
global.self = {
  addEventListener: (t, f) => { handlers[t] = f; },
  location: { origin: 'http://x' },
  skipWaiting() {},
  clients: { claim() {} },
};
global.fetch = () => Promise.reject(new Error('offline'));
global.caches = {
  open: async () => ({ addAll: async () => {}, put: async () => {} }),
  keys: async () => [],
  delete: async () => true,
  match: async (req) => {
    const url = typeof req === 'string' ? req : req.url;
    if (url.includes('index.html')) return index;
    if (url.includes('main.css')) return css;
    return null;
  },
};
vm.runInThisContext(src);
function chiama(url, mode) {
  const ev = {
    request: { method: 'GET', url, mode },
    respondWith(p) { this.response = p; },
  };
  handlers.fetch(ev);
  return ev.response;
}
Promise.all([
  chiama('http://x/les/main.css?v=abc', 'no-cors').then(r => r.text()),
  chiama('http://x/les/', 'navigate').then(r => r.text()),
]).then(([testo_css, testo_nav]) => {
  if (!testo_css.includes('CSS')) { console.log('ERRORE:CSS=' + testo_css); process.exit(1); }
  if (!testo_nav.includes('INDEX')) { console.log('ERRORE:NAV=' + testo_nav); process.exit(1); }
  console.log('OK:CSS-E-INDEX');
}).catch(e => { console.log('ERRORE:' + e.message); process.exit(1); });
"""

SW_ACTIVATE_PROBE = r"""
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const m = src.match(/const C="([^"]+)",P="([^"]+)",I="([^"]+)";/);
if (!m) { console.log('ERRORE:COSTANTI'); process.exit(1); }
const C = m[1], P = m[2], I = m[3];
const altra = 'aaaabbbb';
const keys = [
  C,
  P + 'ffffffff',
  'lesson-12345678-' + I,
  'lesson-' + altra + '-99999999',
  'lesson-99999999-' + altra,
  'unrelated-cache',
];
const deleted = [];
const handlers = {};
global.self = {
  addEventListener: (t, f) => { handlers[t] = f; },
  location: { origin: 'http://x' },
  skipWaiting() {},
  clients: { claim() {} },
};
global.caches = {
  keys: async () => keys,
  delete: async k => { deleted.push(k); return true; },
  open: async () => ({}),
  match: async () => undefined,
};
global.fetch = async () => { throw new Error('offline'); };
vm.runInThisContext(src);
const ev = { waitUntil(p) { this.p = p; } };
handlers.activate(ev);
Promise.resolve(ev.p).then(() => {
  const attese = [P + 'ffffffff', 'lesson-12345678-' + I].sort().join(',');
  const viste = deleted.slice().sort().join(',');
  if (viste !== attese) {
    console.log('ERRORE:CANCELLATE=' + viste);
    process.exit(1);
  }
  console.log('OK:SOLO-QUELLA-DELLA-LEZIONE');
}).catch(e => { console.log('ERRORE:' + e.message); process.exit(1); });
"""


def _lezione_r52(tmp_path, tema="dark", titolo="Prova"):
    from player_template import write_player
    d = tmp_path / (titolo.replace(" ", "_") + "_lesson")
    write_player(d, titolo, tema)
    return d


def _node(tmp_path, nome, sorgente, sw):
    node = shutil.which("node")
    if not node:
        pytest.skip("node non disponibile")
    harness = tmp_path / nome
    harness.write_text(sorgente, encoding="utf-8")
    r = subprocess.run([node, str(harness), str(sw)], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=60)
    if r.returncode == 2:
        pytest.skip("node senza Response")
    assert r.returncode == 0, (r.stdout or "") + (r.stderr or "")
    return r.stdout


def test_offline_non_trasforma_gli_asset_in_index(tmp_path):
    d = _lezione_r52(tmp_path)
    out = _node(tmp_path, "sw_offline.js", SW_OFFLINE_PROBE, d / "sw.js")
    assert "OK:CSS-E-INDEX" in out


def test_activate_cancella_solo_le_cache_della_lezione(tmp_path):
    d = _lezione_r52(tmp_path)
    out = _node(tmp_path, "sw_activate.js", SW_ACTIVATE_PROBE, d / "sw.js")
    assert "OK:SOLO-QUELLA-DELLA-LEZIONE" in out


def test_tema_sconosciuto_normalizzato(tmp_path):
    d = _lezione_r52(tmp_path, tema="arcobaleno")
    html = (d / "index.html").read_text(encoding="utf-8")
    assert 'data-theme="dark"' in html
    assert '<meta name="theme-color" content="#1a150d">' in html
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    assert man["theme_color"] == "#1a150d"


def test_theme_color_iniziale_coerente_col_tema_chiaro(tmp_path):
    d = _lezione_r52(tmp_path, tema="light")
    html = (d / "index.html").read_text(encoding="utf-8")
    assert 'data-theme="light"' in html
    assert '<meta name="theme-color" content="#f7f1e2">' in html
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    assert man["background_color"] == man["theme_color"] == "#f7f1e2"


def test_link_nuova_scheda_del_pannello_con_noopener():
    src = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    righe = [r for r in src.splitlines() if 'target="_blank"' in r]
    assert righe, "attesi i link 'Apri' del pannello"
    assert all('rel="noopener"' in r for r in righe), righe

# ============================================================
# Sezione originale: tests/test_restyling56.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 56: iPhone, CSP nel documento e campi touch.

Il file unico per iPhone ha bisogno del ripiego statico, ma la lezione
servita in classe no: qui si verifica che il player dichiari la CSP anche
quando viene aperto da `file://`, che i campi sui telefoni stiano a 16px
(Safari non deve ingrandire la pagina al focus) e che il messaggio
`noscript` descriva il ripiego invece di sconsigliare l'anteprima mail.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))



def test_player_dichiara_la_csp_anche_nel_documento(tmp_path):
    pt.write_player(tmp_path, "Prova CSP", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'http-equiv="Content-Security-Policy"' in html
    assert "default-src 'self'" in html
    assert "media-src 'self' blob: data:" in html
    assert "object-src 'none'" in html
    assert 'name="format-detection"' in html


def test_campi_touch_a_16px():
    css = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    assert "@media (hover: none), (pointer: coarse)" in css
    assert "input, select, textarea { font-size: 16px; }" in css


def test_tema_chiaro_ha_ripieghi_senza_color_mix():
    css = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    assert "@supports not (color: color-mix(in srgb, red 50%, blue))" in css
    blocco = css.split('@supports not (color: color-mix(in srgb, red 50%, blue))', 1)[1]
    assert '[data-theme="light"]' in blocco
    assert "--d-1: #e7ecf5" in blocco


def test_ripieghi_color_mix_per_stati_e_titoli():
    """Safari iOS < 16.2 scarta le dichiarazioni color-mix: i titoli a
    gradiente (color:transparent) sparirebbero e gli esiti perderebbero
    sfondi/bordi. Il blocco @supports finale deve coprirli."""
    css = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    parti = css.split('@supports not (color: color-mix(in srgb, red 50%, blue))')
    assert len(parti) == 2, "un solo blocco @supports finale, senza copie superate"
    blocco = parti[1]
    assert "#slide h1, header h1, #slide h2" in blocco
    assert "-webkit-text-fill-color: var(--text)" in blocco
    assert ".opt.correct { background: rgba(40,180,100,.12); }" in blocco
    assert ".bdov { background: rgba(0,0,0,.62); }" in blocco
    # i token derivati sono ridichiarati pieni (il color-mix in una custom
    # property puo' sopravvivere come token e invalidarsi all'uso via var())
    assert "--d1: #101a2a" in blocco
    assert "--d-1: #e7ecf5" in blocco
    assert "#slide .quiz" in blocco and "background: var(--d-1)" in blocco


def test_noscript_descrive_il_ripiego(tmp_path):
    pt.write_player(tmp_path, "Prova", tema="light")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "attività compilabili" in html
    assert "non usare l'anteprima della mail" not in html


def test_report_css_ha_ripieghi_per_safari_vecchi():
    css = report_style.REPORT_CSS
    assert "--wash:rgba(229,86,111,.08)" in css
    assert "box-shadow:0 6px 18px rgba(229,86,111,.30)" in css
    assert "overflow-wrap:anywhere" in css


def test_lezioni_e_hub_sono_solo_lettura():
    import start_lesson as sl
    assert hasattr(sl._RangeHandler, "do_POST")


def _main_js():
    return (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")


def test_progressi_completi_salvati_e_ripristinati():
    """Chiudere a meta' prova non deve azzerare le risposte (bug Android/iPhone)."""
    js = _main_js()
    assert "DATA_KEY + '-prog'" in js
    assert "function saveProg()" in js
    assert "function _progFp()" in js
    assert "log: LOG, results: results" in js
    assert "addEventListener('pagehide', saveProg)" in js
    assert "addEventListener('beforeunload', saveProg)" in js
    # salvataggio a ogni risposta e a scheda nascosta
    assert js.count("saveProg();") >= 3
    # l'esame in corso viene ripristinato prima del primo render
    assert "SAVED_PROG && SAVED_PROG.exam" in js


def test_fine_percorso_non_blocca_la_navigazione():
    """Un guasto nel pannello finale non deve lasciare Avanti/Fine morti."""
    js = _main_js()
    assert "try { box.appendChild(finishPanel()); } catch (e) {}" in js
    assert "try { paintMap(); } catch (e) {}" in js


def test_download_e_stampa_sicuri_su_ios():
    """iOS: download blob in scheda nuova; stampa con popup assente gestita."""
    js = _main_js()
    assert "a.target = '_blank'" in js
    assert "a.rel = 'noopener'" in js
    assert "Impossibile aprire la stampa in questo browser." in js
    # sonda storage: il player avvisa se il browser non salva i progressi
    assert "lesson-probe" in js
    assert "questo browser non salva i progressi" in js


def test_risposte_ripristinate_si_rivedono():
    """Al ripristino le attivita' ridisegnano lo stato finale.

    Salvare log/punteggio non basta: senza ridisegno il quiz si ripresenta
    intatto e lo studente vede "risposte non salvate" (segnalazione utente).
    """
    js = _main_js()
    # la scelta fatta viene memorizzata insieme all'esito
    assert "results[idx].quizK = k" in js
    assert "results[idx].scenK = +btn.dataset.k" in js
    assert "results[idx].wbkTxt[n] = testo" in js
    assert "results[idx].compilaVal = all.map" in js
    assert "results[idx].matchPairs[a] = b" in js
    assert "results[idx].classPlaced = Object.assign({}, placed)" in js
    # i builder si ridipingono da results prima di restituire il nodo
    assert "rq.quiz !== undefined" in js
    assert "rs.scenario !== undefined" in js
    assert "results[idx].seq === true" in js
    assert "results[idx].errore === true" in js
    assert "const rv = results[idx] && results[idx].vf" in js
    assert "const cv = results[idx] && results[idx].compilaVal" in js
    assert "const wt = results[idx] && results[idx].wbkTxt" in js
    assert "const mp = results[idx] && results[idx].matchPairs" in js
    assert "const cp = results[idx] && results[idx].classPlaced" in js

# ============================================================
# Sezione originale: tests/test_restyling63.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 63: compatibilità iPhone.

Correzioni emerse da un collaudo su iPhone (emulazione mobile):
- fine percorso: "Avanti" sembrava bloccato perche' scrollIntoView smooth
  dentro #stage (overflow:auto annidato) non parte su iOS; ora si scrolla
  direttamente il contenitore, con ripiego se lo smooth non parte;
- menu a discesa: a <=440px left:0 li faceva uscire fuori schermo e allargava
  il layout viewport;
- pallini di navigazione: width 9px + border 5px + border-box + padding-box
  lasciava il padding-box a 0 e i pallini non venivano dipinti;
- #sinput a 14.5px faceva zoomare iOS al focus (ora 16px);
- header a 320px in overflow (titolo collassato): regole <=360px;
- safe-area su pannelli fissi/overlay quando l'app e' installata in Home;
- -webkit-mask-image per Safari iOS < 15.4;
- fallback iOS < 16.2 mancanti per .modghost, #ovbox, #cfbox;
- stampa: titolo della lezione (non "N/M · slide"), charset/viewport/pulsante
  manuale anche nel report docente;
- fallback senza JS: controlli del player nascosti, banner con accenti corretti;
- status bar iOS 'default' (leggibile anche con tema chiaro)."""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
EXPORT = (BASE / "tools" / "export_single.py").read_text(encoding="utf-8")


def test_fine_percorso_scrolla_stage_senza_scrollintoview():
    assert "function vaiAlRiepilogo()" in PLAYER_JS
    assert "stage.scrollTo({ top: top, behavior: REDUCED_MOTION ? 'auto' : 'smooth' })" in PLAYER_JS
    assert "stage.scrollTop = top" in PLAYER_JS
    assert "else vaiAlRiepilogo();" in PLAYER_JS
    assert "'🏁 Vedi risultati'" in PLAYER_JS
    # il vecchio handler con scrollIntoView diretto non deve tornare
    assert "const f = document.querySelector('#slide .fin')" not in PLAYER_JS


def test_menu_mobile_non_esce_dallo_schermo():
    assert "#hdrop, #actdrop { right: auto; left: 0; }" not in PLAYER_CSS
    assert "#hdrop, #actdrop {" in PLAYER_CSS
    assert "position: absolute; right: 0; top: calc(100% + 8px);" in PLAYER_CSS


def test_pallini_visibili_e_input_senza_zoom():
    blocco = PLAYER_CSS.split("#dots button {")[1].split("}")[0]
    assert "width: 19px; height: 19px;" in blocco
    assert "border: 5px solid transparent;" in blocco
    assert "font-size: 16px" in PLAYER_CSS.split("#sinput {")[1].split("}")[0]


def test_header_320px_e_safe_area():
    assert "@media (max-width: 360px)" in PLAYER_CSS
    assert "#score { display: none; }" in PLAYER_CSS
    for calc in ("top: calc(50px + env(safe-area-inset-top))",
                 "top: calc(54px + env(safe-area-inset-top))",
                 "bottom: calc(80px + env(safe-area-inset-bottom))",
                 "bottom: calc(74px + env(safe-area-inset-bottom))",
                 "inset: auto calc(14px + env(safe-area-inset-right)) calc(74px + env(safe-area-inset-bottom)) auto"):
        assert calc in PLAYER_CSS, calc
    coarse = PLAYER_CSS.split("@media (pointer: coarse)")[1].split("@media")[0]
    assert ".hbtn::before" in coarse


def test_safari_ios_15_e_16_1():
    assert "-webkit-mask-image" in PLAYER_CSS
    sezione = PLAYER_CSS.rsplit("@supports not (color: color-mix", 1)[1]
    assert "#ovbox, #cfbox { background: var(--bg); }" in sezione
    assert "#slide .modghost { color: rgba(228, 115, 77, .11); }" in sezione


def test_js_accessibilita_e_stampe():
    assert "aria-expanded" in PLAYER_JS.split("function headerMenu()")[0] + PLAYER_JS.split("function headerMenu()")[1].split("})();")[0]
    assert "card.tabIndex = 0;" in PLAYER_JS and "card.setAttribute('role', 'button')" in PLAYER_JS
    assert "z.tabIndex = 0;" in PLAYER_JS
    assert "const escTitle = escHtml(data.titolo || document.title);" in PLAYER_JS
    assert "<meta charset=\"utf-8\">" in PLAYER_JS
    # report docente: pulsante stampa manuale anche nel popup
    assert "noprint" in PLAYER_JS.split("function exportReport")[1].split("function")[0]


def test_fallback_iphone_e_meta():
    assert "mobile-web-app-capable" in TEMPLATE
    assert 'apple-mobile-web-app-status-bar-style" content="default"' in TEMPLATE
    assert "black-translucent" not in TEMPLATE
    assert "_IPH_NOSCRIPT_HIDE" in EXPORT
    assert "iph-noscript-hide" in EXPORT
    assert "questa è la versione" in EXPORT
    assert "le attività interattive" in EXPORT


# ----------------------------------------------- report alla livrea attuale
def test_refresh_report_aggiorna_un_css_vecchio(tmp_path):
    """Un report gia' in livrea ma con CSS precedente viene riscritto con
    quello attuale, conservando statistiche e testo extra."""
    from tools import report_style
    from tools.common import refresh_report, write_report
    write_report(tmp_path, [], {"slide": 4, "quiz": 2}, "nota di prova")
    p = tmp_path / "report.html"
    raw = p.read_text(encoding="utf-8")
    assert report_style.REPORT_CSS in raw
    p.write_text(raw.replace(report_style.REPORT_CSS, "/* vecchio foglio */"),
                 encoding="utf-8")
    assert refresh_report(tmp_path) is True
    nuovo = p.read_text(encoding="utf-8")
    assert report_style.REPORT_CSS in nuovo
    assert "<b>4</b>" in nuovo and "nota di prova" in nuovo
    assert refresh_report(tmp_path) is False  # seconda passata: nulla da fare


def test_refresh_report_conserva_gli_errori(tmp_path):
    from tools import report_style
    from tools.common import refresh_report, write_report
    write_report(tmp_path, ["slide 1: prova"], {"slide": 1})
    p = tmp_path / "report.html"
    p.write_text(p.read_text(encoding="utf-8").replace(
        report_style.REPORT_CSS, "/* vecchio */"), encoding="utf-8")
    assert refresh_report(tmp_path) is True
    out = p.read_text(encoding="utf-8")
    assert "Generata con avvisi" in out
    assert "<li>slide 1: prova</li>" in out


def test_refresh_report_delega_il_formato_vecchio(tmp_path):
    """Sul formato semplice (pre-livrea) fa lo stesso lavoro di restyle_report."""
    from tools.common import refresh_report
    old = ('<html><body><h1>✓ Lezione pronta</h1><table><tr><td>slide</td>'
           '<td>3</td></tr></table><h3>Dettagli</h3><p>VALIDAZIONE OK.</p>'
           '</body></html>')
    (tmp_path / "report.html").write_text(old, encoding="utf-8")
    assert refresh_report(tmp_path) is True
    assert "tablewrap" in (tmp_path / "report.html").read_text(encoding="utf-8")


def test_rigenera_player_riporta_i_report_alla_livrea(tmp_path):
    import player_template as pt
    import rigenera_player
    from tools import report_style
    from tools.common import write_report
    d = tmp_path / "Prova_lesson"
    d.mkdir()
    (d / "lesson-data.js").write_text(
        'window.LESSON_DATA = {"titolo": "Prova", "slides": []};\n',
        encoding="utf-8")
    pt.write_player(d, "Prova", tema="dark")
    write_report(d, [], {"slide": 3})
    p = d / "report.html"
    p.write_text(p.read_text(encoding="utf-8").replace(
        report_style.REPORT_CSS, "/* vecchio */"), encoding="utf-8")
    ok, _msg = rigenera_player.rigenera(tmp_path, log=lambda _m: None)
    assert ok
    assert report_style.REPORT_CSS in p.read_text(encoding="utf-8")


# ============================================================
# Sezione originale: tests/test_restyling80.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 80: iPhone — arrivati alla fine della lezione non si andava avanti
e il riepilogo non si vedeva.

Cause e correzioni:
- su iPhone lo scorrimento interno di #stage (flex + height:100%) si fermava
  prima del riepilogo e "Vedi risultati" sembrava morto. Sul telefono ora
  scorre la pagina intera (height:auto, #stage senza ritaglio, barra sticky)
  e Desktop resta col suo scorrimento interno;
- il JS di "Vedi risultati" cercava solo #stage e usava lo scorrimento fluido
  (che Safari iOS su un contenitore annidato ignora o interrompe): ora sceglie
  il contenitore che scorre davvero, sul tattile salta subito e ha una rete di
  sicurezza con scrollIntoView senza "smooth";
- lo swipe verso sinistra sull'ultima slide fa la stessa cosa del pulsante
  (prima non faceva nulla).
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
CHROME = __import__("tools.selftest", fromlist=["_find_chrome"])._find_chrome()
CI_BROWSER = os.environ.get("CI_BROWSER_REQUIRED") == "1"
MARK_r80 = "iPhone fine lezione"


def _layer_r80(css, mark=MARK_r80):
    assert mark in css
    parte = css.split(mark, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return re.sub(r"/\*.*?\*/", "", parte, flags=re.S)


def test_layer_mobile_scorre_la_pagina():
    coda = _layer_r80(PLAYER_CSS)
    assert coda.count("{") == coda.count("}")
    assert "@media (max-width:760px), (hover:none) and (pointer:coarse)" in coda
    assert "html{height:auto}" in coda
    assert "body{height:auto;overflow-x:hidden;overflow-x:clip}" in coda
    assert "main{display:block;flex:1 0 auto;min-height:0}" in coda
    assert "#stage{display:block;overflow:visible;padding:14px 22px 20px}" in coda
    assert "#stage #slide{margin:0 auto}" in coda
    assert "nav{position:sticky;bottom:0;z-index:10}" in coda
    assert "color-mix" not in coda
    assert "@keyframes" not in coda and "animation" not in coda


def test_js_sceglie_il_contenitore_e_ha_la_rete_di_sicurezza():
    assert "function vaiAlRiepilogo()" in PLAYER_JS
    assert "const usaStage = !!(stage && stage.scrollHeight > stage.clientHeight + 4);" in PLAYER_JS
    assert "window.scrollTo(0, top)" in PLAYER_JS
    assert "matchMedia('(pointer: coarse)')" in PLAYER_JS
    assert "fin.scrollIntoView();" in PLAYER_JS
    # contratti dei giri scorsi (test_restyling63) ancora rispettati
    assert "stage.scrollTo({ top: top, behavior: REDUCED_MOTION ? 'auto' : 'smooth' })" in PLAYER_JS
    assert "stage.scrollTop = top" in PLAYER_JS
    assert "const f = document.querySelector('#slide .fin')" not in PLAYER_JS


def test_pulsante_e_swipe_usano_la_stessa_azione():
    assert "function vaiAvanti()" in PLAYER_JS
    assert "else vaiAlRiepilogo();" in PLAYER_JS
    assert "if (_bNext) _bNext.onclick = vaiAvanti;" in PLAYER_JS
    assert "if (dx < 0) { vaiAvanti(); }" in PLAYER_JS
    assert "_bNext.onclick = () =>" not in PLAYER_JS


# ------------------------------------------------ prova vera in Chrome mobile
PROBE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{margin:0}iframe{width:390px;height:760px;border:0}
</style></head><body><iframe id="f" src="/index.html"></iframe><pre id="out"></pre>
<script>
window.addEventListener('load', function(){
  var f = document.getElementById('f');
  function wait(ms){ return new Promise(function(r){ setTimeout(r, ms); }); }
  (async function(){
    var esito = {};
    try {
      await wait(1400);
      var w = f.contentWindow, d = f.contentDocument;
      var dots = d.querySelectorAll('#dots button');
      esito.n = dots.length;
      dots[dots.length - 1].click();
      await wait(400);
      var st = d.getElementById('stage');
      esito.stage_overflow_visibile = st.scrollHeight > st.clientHeight + 4;
      esito.stage_overflow_y = w.getComputedStyle(st).overflowY;
      esito.nav_position = w.getComputedStyle(d.querySelector('nav')).position;
      esito.fin_prima = !!d.querySelector('#slide .fin');
      d.getElementById('btnNext').click();
      await wait(1300);
      var sc = d.scrollingElement || d.documentElement;
      esito.win_scroll = Math.round(w.pageYOffset || sc.scrollTop || 0);
      var fin = d.querySelector('#slide .fin');
      if (fin) {
        var r = fin.getBoundingClientRect();
        esito.fin_top = Math.round(r.top);
        esito.fin_visibile = r.top >= -5 && r.top < w.innerHeight - 40;
      }
    } catch (e) { esito.errore = String(e && e.message || e); }
    document.getElementById('out').textContent = JSON.stringify(esito);
  })();
});
</script></body></html>"""


class _Handler(http.server.SimpleHTTPRequestHandler):
    probe = PROBE

    def log_message(self, *a):
        pass

    def do_GET(self):
        if urllib.parse.urlparse(self.path).path == "/__probe.html":
            body = self.probe.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()


def test_mobile_ultima_slide_vede_il_riepilogo():
    if not CHROME:
        if CI_BROWSER:
            pytest.fail("CI_BROWSER_REQUIRED=1 ma nessun Chrome/Edge trovato")
        pytest.skip("Chrome/Edge non trovato")
    import player_template as pt
    from tools.selftest import chrome_args, cleanup_chrome_profile

    tmp = Path(tempfile.mkdtemp())
    try:
        pt.write_player(tmp, "Prova Fine", tema="dark")
        (tmp / "lesson-data.js").write_text(
            "window.LESSON_DATA = " + json.dumps({
                "titolo": "Prova Fine", "profilo": {},
                "slides": [
                    {"title": "Apertura", "blocks": [{"h1": "Ciao"}]},
                    {"title": "Quiz", "blocks": [{"quiz": {
                        "q": "Quanto fa 2+2?", "opts": [
                            {"t": "4", "ok": True}, {"t": "5", "ok": False}]}}]},
                    {"title": "Conclusione", "blocks":
                        [{"h1": "Fine"}, {"p": "Grazie per aver partecipato."}]
                        + [{"p": ("Riga di testo della conclusione numero %d. " % i) * 6}
                           for i in range(14)]},
                ]}, ensure_ascii=False) + ";\n", encoding="utf-8")
        pt.bust_cache(tmp)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Handler, directory=str(tmp)))
        srv.daemon_threads = True
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            r = subprocess.run(chrome_args(9000, ["--dump-dom", "--window-size=500,900",
                                                  f"http://127.0.0.1:{port}/__probe.html"]),
                               capture_output=True, timeout=90)
        finally:
            srv.shutdown()
            srv.server_close()
            cleanup_chrome_profile()
        dom = r.stdout.decode("utf-8", "replace")
        m = re.search(r'<pre id="out">(.*?)</pre>', dom, re.S)
        assert m, "sonda non eseguita"
        import html as _h
        esito = json.loads(_h.unescape(m.group(1)))
        assert not esito.get("errore"), esito
        assert esito["n"] == 3
        # su schermo stretto il riquadro #stage non scorre: scorre la pagina
        assert esito["stage_overflow_visibile"] is False, esito
        assert esito["stage_overflow_y"] == "visible", esito
        assert esito["nav_position"] == "sticky", esito
        assert esito["fin_prima"] is True, esito
        # "Vedi risultati" porta davvero al riepilogo
        assert esito["win_scroll"] > 0, esito
        assert esito["fin_visibile"] is True, esito
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

# ============================================================
# Sezione originale: tests/test_restyling93.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 93: review sicurezza/performance sul service worker.

Il service worker della lezione intercettava qualsiasi GET same-origin, non
solo i file della lezione: su un'origine condivisa col pannello poteva
cachare anche risposte API (/api/state) e, offline, servirle al posto di un
errore. Ora gestisce solo i percorsi sotto lo scope della lezione.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

SW_SCOPE_PROBE = r"""
if (typeof Response === 'undefined') { console.log('SKIP'); process.exit(2); }
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const handlers = {};
global.self = {
  addEventListener: (t, f) => { handlers[t] = f; },
  location: { origin: 'http://x', href: 'http://x/Lesson/sw.js' },
  skipWaiting() {},
  clients: { claim() {} },
};
global.fetch = async () => new Response('ok', { status: 200 });
global.caches = {
  open: async () => ({ addAll: async () => {}, put: async () => {} }),
  keys: async () => [],
  delete: async () => true,
  match: async () => undefined,
};
vm.runInThisContext(src);
function chiama(url) {
  const ev = {
    request: { method: 'GET', url, mode: 'cors' },
    respondWith(p) { this.response = p; },
  };
  handlers.fetch(ev);
  return !!ev.response;
}
const dentro = chiama('http://x/Lesson/main.css?v=abc');
const fuoriScope = chiama('http://x/api/state');
const altraLezione = chiama('http://x/Altra/main.css');
const crossOrigin = chiama('http://y/Lesson/main.css');
if (!dentro) { console.log('ERRORE:IN-SCOPE-NON-GESTITO'); process.exit(1); }
if (fuoriScope) { console.log('ERRORE:API-INTERCETTATA'); process.exit(1); }
if (altraLezione) { console.log('ERRORE:ALTRA-LEZIONE-INTERCETTATA'); process.exit(1); }
if (crossOrigin) { console.log('ERRORE:CROSS-ORIGIN-INTERCETTATO'); process.exit(1); }
console.log('OK:SOLO-SCOPE');
"""


def _lezione_r93(tmp_path):
    from player_template import write_player
    d = tmp_path / "Prova_lesson"
    write_player(d, "Prova")
    return d


def test_sw_limita_la_cache_allo_scope_della_lezione(tmp_path):
    d = _lezione_r93(tmp_path)
    sw = (d / "sw.js").read_text(encoding="utf-8")
    assert "const scope=new URL('./'" in sw
    assert "if(u.pathname.indexOf(scope)!==0) return;" in sw
    # la versione del guscio resta stabile: il cambio di template cambia gia'
    # l'impronta di rigenera_player e aggiorna tutte le lezioni esistenti
    assert 'SHELL_VERSION = "67"' in (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
    node = shutil.which("node")
    if not node:
        pytest.skip("node non disponibile")
    harness = tmp_path / "sw_scope_probe.js"
    harness.write_text(SW_SCOPE_PROBE, encoding="utf-8")
    r = subprocess.run([node, str(harness), str(d / "sw.js")],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60)
    if r.returncode == 2:
        pytest.skip("node senza Response")
    assert r.returncode == 0, (r.stdout or "") + (r.stderr or "")
    assert "OK:SOLO-SCOPE" in r.stdout

# ============================================================
# Sezione originale: tests/test_restyling94.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 94: due nuove funzionalità del player + review.

- Appunti personali per slide: pannello sotto la slide, salvataggio locale,
  inclusi nella progressione esportata/importata e sanitizzati al ripristino;
- Ascolta slide: lettura ad alta voce con SpeechSynthesis del browser, voce
  italiana se disponibile, stop automatico al cambio slide e ripiego nascosto
  se l'API non c'è;
- Review: l'HTML singolo del pannello apre la scheda subito (dentro il gesto
  dell'utente) invece di farlo dopo gli await, dove il browser la blocca.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK_r94 = "restyling 94 — Appunti"


# ------------------------------------------------------------------ grafica
def test_layer_appunti_pulito_e_stampabile():
    assert MARK_r94 in PLAYER_CSS
    coda = PLAYER_CSS.split(MARK_r94, 1)[1]
    assert "color-mix" not in coda
    assert "@keyframes" not in coda and "animation" not in coda
    assert "--o-" not in coda
    assert "@media print" in coda and ".slide-note{display:none!important}" in coda
    assert coda.count("{") == coda.count("}")
    pref = coda.count("-webkit-backdrop-filter")
    non_pref = coda.count("backdrop-filter") - pref
    assert pref == non_pref
    assert ".slide-note" in coda and ".slide-note[hidden]{display:none}" in coda
    assert ".slide-note textarea" in coda


# --------------------------------------------------------- appunti personali
def test_appunti_personal_per_slide():
    assert 'id="btnNote"' in TEMPLATE
    assert "Appunti slide" in TEMPLATE
    assert "let NOTES = {};" in PLAYER_JS
    assert "function _noteValide(n)" in PLAYER_JS
    assert "notes: NOTES," in PLAYER_JS
    assert "if (p.notes !== undefined) NOTES = _noteValide(p.notes);" in PLAYER_JS
    assert "function _sincronizzaNota()" in PLAYER_JS
    assert "localStorage.getItem(DATA_KEY + '-notes')" in PLAYER_JS
    assert "localStorage.setItem(DATA_KEY + '-notes'" in PLAYER_JS
    assert "ta.maxLength = 4000;" in PLAYER_JS
    assert "slide.parentNode.insertBefore(box, slide.nextSibling);" in PLAYER_JS
    assert "if (ta.value !== v) ta.value = v;" in PLAYER_JS
    # gli appunti seguono la progressione esportata/importata
    assert "slide: cur, log: LOG, results: results," in PLAYER_JS
    assert "Restyling 94" in LEGGIMI or "Giro 94" in LEGGIMI


# ------------------------------------------------------------- ascolta slide
def test_ascolta_slide_con_sintesi_vocale():
    assert 'id="btnSpeak"' in TEMPLATE
    assert "Ascolta slide" in TEMPLATE
    assert "function speakSlide()" in PLAYER_JS
    assert "window.speechSynthesis" in PLAYER_JS
    assert "new SpeechSynthesisUtterance(" in PLAYER_JS
    assert "if (!synth || typeof SpeechSynthesisUtterance === 'undefined') { b.hidden = true; return; }" in PLAYER_JS
    assert "u.lang = document.documentElement.lang || 'it';" in PLAYER_JS
    assert "/^it([-_]|$)/i.test(v.lang || '')" in PLAYER_JS
    assert "if (SPEAK_STOP) SPEAK_STOP();" in PLAYER_JS
    assert "b.setAttribute('aria-pressed', on ? 'true' : 'false');" in PLAYER_JS
    assert "Ferma lettura" in PLAYER_JS
    assert "window.addEventListener('pagehide', stop);" in PLAYER_JS
    assert "text.slice(0, 6000)" in PLAYER_JS


# ------------------------------------------------------------------- review
def test_html_singolo_apre_la_scheda_dentro_il_gesto():
    blocco = PANEL_JS.split("async function single(lesson) {", 1)[1].split(
        "async function zipLesson", 1)[0]
    assert "const w = window.open('', '_blank');" in blocco
    assert blocco.index("window.open('', '_blank')") < blocco.index("await fetch(")
    assert "w.location.href = j.url;" in blocco
    assert "w.close()" in blocco
    assert "Il browser ha bloccato la nuova scheda" in blocco

# ============================================================
# Sezione originale: tests/test_restyling96.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 96: piano di studio personalizzato + performance appunti.

- nel pannello finale del player, "Piano di studio" calcola i prossimi passi
  dai dati reali (attività mancanti, slide da rivedere, appunti da scaricare)
  con pulsanti che portano direttamente all'azione;
- la scrittura degli appunti salva subito la nota locale ma rimanda di 350 ms
  il salvataggio dell'intera progressione (log + risultati + note), evitando
  una serializzazione a ogni tasto premuto.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_piano_di_studio_nel_pannello_finale():
    assert "function studyPlan()" in PLAYER_JS
    assert "wrap.appendChild(studyPlan());" in PLAYER_JS
    assert "box.id = 'studyplan';" in PLAYER_JS
    assert "🧭 Piano di studio" in PLAYER_JS
    assert "▶ Vai alla prima mancante" in PLAYER_JS
    assert "🎯 Ripassa ora" in PLAYER_JS
    assert "⬇ Scarica appunti" in PLAYER_JS
    assert "Percorso completo e nessuna slide da rivedere" in PLAYER_JS
    assert "run: () => go(mancanti[0])" in PLAYER_JS
    assert "run: () => goRipasso()" in PLAYER_JS
    assert "run: () => _scaricaAppunti()" in PLAYER_JS
    assert "Restyling 96" in LEGGIMI or "Giro 96" in LEGGIMI


def test_css_piano_di_studio_pulito():
    assert ".studyplan{" in PLAYER_CSS
    coda = PLAYER_CSS.split("piano di studio personalizzato", 1)[1]
    assert "color-mix" not in coda
    assert "@keyframes" not in coda and "animation" not in coda
    assert "--o-" not in coda
    assert coda.count("{") == coda.count("}")
    pref = coda.count("-webkit-backdrop-filter")
    non_pref = coda.count("backdrop-filter") - pref
    assert pref == non_pref


def test_salvataggio_appunti_non_serializza_a_ogni_tasto():
    assert "saveT = setTimeout(saveProg, 350);" in PLAYER_JS
    assert "clearTimeout(saveT);" in PLAYER_JS
    assert "salvaLocal(); saveProg();" not in PLAYER_JS
    # la pagina continua a salvare tutto prima di chiudersi
    assert "window.addEventListener('pagehide', saveProg);" in PLAYER_JS
    assert "window.addEventListener('beforeunload', saveProg);" in PLAYER_JS

# ============================================================
# Sezione originale: tests/test_restyling97.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 97: restyling "Rivista" + ascolto continuo + review.

- layer 97 sui quattro fogli: impaginazione da rivista con testata a banda
  d'accento, titoli serif corsivi, goccia sul primo paragrafo, schede con
  filetto laterale e paginazione a pillola;
- nuova funzionalità "Ascolta lezione": legge dalla slide corrente fino alla
  fine, avanza da sola saltando le slide senza testo e si ferma cambiando
  slide o premendo di nuovo;
- review: il download dei log invia Cache-Control: no-store.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT_CSS = (BASE / "tools" / "report_style.py").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
PANEL_SRC = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK_r97 = "restyling 97 — Rivista"


def _layer_r97(testo):
    return testo.split(MARK_r97, 1)[1]


def test_rivista_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK_r97 in testo
    assert "Restyling 97" in LEGGIMI and "Rivista" in LEGGIMI


def test_layer_97_pulito_e_stampabile():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _layer_r97(testo)
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        pref = coda.count("-webkit-backdrop-filter")
        non_pref = coda.count("backdrop-filter") - pref
        assert pref == non_pref, (pref, non_pref)


def test_rivista_ha_una_identita_propria():
    player = _layer_r97(PLAYER_CSS)
    panel = _layer_r97(PANEL_CSS)
    hub = _layer_r97(HUB_CSS)
    report = _layer_r97(REPORT_CSS)
    assert "font-style:italic" in player and "font-style:italic" in panel
    assert "font-style:italic" in hub and "font-style:italic" in report
    assert "#slide > p:first-of-type::first-letter" in player
    assert "border-left:6px solid var(--accent)" in player
    assert "#dots button.on{width:24px" in player
    assert "border-left:6px solid var(--accent)" in panel
    assert "border-top:4px solid var(--accent)" in panel
    assert "border-left:5px solid var(--accent)" in hub
    assert "border-left:4px solid var(--accent)" in report


def test_ascolta_lezione_continua():
    assert 'id="btnListen"' in TEMPLATE
    assert "Ascolta lezione" in TEMPLATE
    assert "btnListen" in PLAYER_JS
    assert "const NOMI = { btnSpeak: 'Ascolta slide', btnListen: 'Ascolta lezione' };" in PLAYER_JS
    assert "if (bAll) bAll.hidden = false;" in PLAYER_JS
    assert "if (bAll) bAll.onclick = () => leggi(bAll, true);" in PLAYER_JS
    assert "function leggi(btn, continua)" in PLAYER_JS
    assert "function testoAvanti()" in PLAYER_JS
    assert "while (!text && cur < LAST)" in PLAYER_JS
    assert "SPEAK_STOP = null;" in PLAYER_JS
    assert "Lettura della lezione terminata." in PLAYER_JS
    assert "Lettura della lezione avviata: premi di nuovo per fermare." in PLAYER_JS
    # le garanzie del giro 94 restano
    assert "if (SPEAK_STOP) SPEAK_STOP();" in PLAYER_JS
    assert "if (!synth || typeof SpeechSynthesisUtterance === 'undefined') { b.hidden = true; return; }" in PLAYER_JS


def test_log_download_senza_cache():
    i = PANEL_SRC.find("def _logs_download")
    assert i > 0
    seg = PANEL_SRC[i:i + 7000]
    assert '"Content-Type", "application/zip"' in seg
    assert '"Cache-Control", "no-store"' in seg
    assert seg.index('"Cache-Control", "no-store"') < seg.index('"Content-Length"')

# ============================================================
# Sezione originale: tests/test_restyling99.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 99: velocità di lettura ad alta voce + due fix di review.

- Nel menu del player, accanto ad «Ascolta slide/lezione», una tendina sceglie
  la velocità della sintesi vocale (0.75×..1.5×): scelta ricordata sul
  dispositivo (`lesson-speak-rate`) e applicata alle letture successive.
- `hub.css` usava `var(--font-mono)` (etichette `.clstag`) senza dichiararlo:
  cadeva sul font di ripiego.
- `lesson_search._estratto` cercava il termine in `testo.lower()` (con gli
  accenti): con una query senza accenti su testo accentato ("citta" →
  "città") il frammento partiva dall'inizio della slide. Ora si posiziona sul
  termine trovato nel testo normalizzato.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")


def test_velocita_lettura_template_e_js():
    assert 'id="speakRateWrap"' in TEMPLATE and 'class="hrow" hidden' in TEMPLATE
    assert 'id="speakRate"' in TEMPLATE
    for v in ('value="0.75"', 'value="1" selected', 'value="1.25"', 'value="1.5"'):
        assert v in TEMPLATE, v
    assert "const RATE_KEY = 'lesson-speak-rate';" in PLAYER_JS
    assert "localStorage.getItem(RATE_KEY" in PLAYER_JS
    assert "localStorage.setItem(RATE_KEY, String(speakRate))" in PLAYER_JS
    assert "u.rate = speakRate;" in PLAYER_JS
    assert "wrapRate.hidden = false;" in PLAYER_JS
    assert "selRate.addEventListener('change'" in PLAYER_JS
    # l'elemento nascosto resta nascosto finche' non c'e' la sintesi vocale
    assert "if (wrapRate) wrapRate.hidden = false;" in PLAYER_JS


def test_velocita_lettura_css():
    assert "#hdrop .hrow{" in PLAYER_CSS
    assert "#hdrop .hrow select{" in PLAYER_CSS
    assert "@media print{ #speakRateWrap{display:none!important} }" in PLAYER_CSS
    blocco = PLAYER_CSS.split("lettura ad alta voce: velocita'")[1]
    assert "color-mix" not in blocco and "animation" not in blocco
    assert blocco.count("{") == blocco.count("}")


def test_hub_font_mono_definito():
    assert "--font-mono:" in HUB_CSS
    usate = set(re.findall(r"var\(\s*(--[\w-]+)", HUB_CSS))
    definite = set(re.findall(r"(--[\w-]+)\s*:", HUB_CSS))
    assert not (usate - definite), f"var usate ma non definite: {usate - definite}"


def test_estratto_si_posiziona_anche_senza_accenti():
    from tools import lesson_search
    testo = ("premessa lunghissima " * 20) + "La città eterna è il simbolo di Roma. " + ("coda " * 40)
    out = lesson_search._estratto(testo, ["citta"])
    assert out.startswith("…") and "città" in out
    assert not out.startswith("…premessa"), "estratto rimasto in testa alla slide"
    # stesso comportamento con testo non accentato
    out2 = lesson_search._estratto(testo.replace("città", "citta"), ["citta"])
    assert "citta" in out2 and out2.startswith("…")


def test_ricerca_contenuto_accenti_end_to_end(tmp_path):
    from tools import lesson_search
    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<html></html>", encoding="utf-8")
    dati = {"titolo": "Prova", "slides": [
        {"title": "A", "blocks": [{"p": ("riempitivo " * 60) + "Nella città antica vivevano i poeti."}]}]}
    (lez / "lesson-data.js").write_text(
        "window.LESSON_DATA = " + json.dumps(dati, ensure_ascii=False) + ";\n", encoding="utf-8")
    res = lesson_search.search_lessons(tmp_path, "citta")
    assert res["results"], "la query senza accenti deve trovare il testo accentato"
    snip = res["results"][0]["snippet"]
    assert "città" in snip and snip.startswith("…")
