# -*- coding: utf-8 -*-
"""Test storici di restyling consolidati per tema.

File originali: test_restyling36.py, test_restyling37.py, test_restyling44.py, test_restyling45.py, test_restyling46.py, test_restyling47.py, test_restyling48.py, test_restyling49.py, test_restyling51.py, test_restyling60.py, test_restyling64.py, test_restyling72.py, test_restyling73.py, test_restyling74.py, test_restyling75.py, test_restyling76.py, test_restyling83.py, test_restyling84.py, test_restyling85.py, test_restyling92.py.
Le sezioni restano autonome; eventuali nomi duplicati sono suffissati con _rNN.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import functools
import http.client
import http.server
import sys
import threading
from pathlib import Path
import re
import json
import pytest
import os
import shutil
import socket
import subprocess
import time
import hashlib
import tempfile




# ============================================================
# Sezione originale: tests/test_restyling36.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 36: scheda Genera a linguette, zero handler inline nel pannello
(delega data-act), header di sicurezza su tutte le risposte, refresh del
pannello senza re-render a stato invariato, "Prossima attività" del player.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")


# --------------------------------------------------------------- linguette
def test_scheda_genera_a_linguette():
    for tid, pid in (("tabFile", "panelFile"), ("tabLink", "panelLink"),
                     ("tabText", "panelText")):
        assert f'id="{tid}"' in PANEL_HTML and f'id="{pid}"' in PANEL_HTML
        assert f'aria-controls="{pid}"' in PANEL_HTML
    assert 'role="tablist"' in PANEL_HTML
    # una sola scheda Genera: le vecchie schede link/testo non esistono piu'
    assert "area-link" not in PANEL_HTML and "area-testo" not in PANEL_HTML
    assert 'class="alt"' not in PANEL_HTML
    # profilo e opzioni restano fuori dai pannelli (valgono per ogni metodo):
    # i selettori ci sono ancora e stanno dopo i pannelli nel markup
    assert PANEL_HTML.index('id="panelText"') < PANEL_HTML.index('id="profDurata"')
    assert "function attivaTab(" in PANEL_JS
    assert "panel-gen-tab" in PANEL_JS
    assert ".gentabs" in PANEL_CSS and '[aria-selected="true"]' in PANEL_CSS
    # la regola :has sulle schede alternate e' morta con la fusione
    assert ".card:has(> h2.alt)" not in PANEL_CSS
    # un file trascinato da qualunque linguetta torna alla linguetta File
    assert "attivaTab('tabFile')" in PANEL_JS


# --------------------------------------------------------------- zero inline
def test_pannello_senza_handler_inline():
    assert "onclick=" not in PANEL_HTML
    assert "oninput=" not in PANEL_HTML
    assert "onchange=" not in PANEL_HTML
    # ne' nei template JS che generano le righe
    assert 'onclick="' not in PANEL_JS
    # le azioni viaggiano come data-act/data-name + delega unica
    assert "data-act=" in PANEL_JS and "data-name=" in PANEL_JS
    assert "closest('[data-act]')" in PANEL_JS
    # il nome non finisce piu' in una stringa JS dentro l'attributo
    assert "gen('${" not in PANEL_JS
    assert "lessonAction('${" not in PANEL_JS


def test_pulsanti_statici_collegati_da_js():
    for bid in ("edClose", "edSave", "edBack", "edFwd", "edAdd", "edDel",
                "btnRefreshPlayer", "btnClearHist", "btnLogsDl"):
        assert f'id="{bid}"' in PANEL_HTML, bid
        assert f"$('#{bid}')" in PANEL_JS, bid
    assert "$('#lessonSearch').addEventListener" not in PANEL_JS  # forma con _lessonSearch
    assert "_lessonSearch.addEventListener('input', filterLessons)" in PANEL_JS
    assert "_edSel.addEventListener('change'" in PANEL_JS


# --------------------------------------------------------------- refresh
def test_refresh_salta_il_rerender_a_stato_invariato():
    assert "let _stateSig = '';" in PANEL_JS
    assert "if (sig === _stateSig) return true;" in PANEL_JS


# --------------------------------------------------------------- header
def test_header_di_sicurezza_su_tutte_le_risposte(tmp_path):
    """X-Frame-Options/Referrer-Policy viaggiano da _cache_headers, quindi
    coprono file statici delle lezioni, hub e (per ereditarieta') pannello."""
    import start_lesson
    (tmp_path / "index.html").write_text("<h1>prova</h1>", encoding="utf-8")
    handler = functools.partial(start_lesson._RangeHandler, directory=str(tmp_path))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
        c.request("GET", "/index.html")
        r = c.getresponse()
        r.read()
        nomi = [k.lower() for k, _ in r.getheaders()]
        vals = {k.lower(): v for k, v in r.getheaders()}
        c.close()
    finally:
        httpd.shutdown()
    assert vals.get("x-frame-options") == "DENY"
    assert vals.get("referrer-policy") == "no-referrer"
    assert vals.get("x-content-type-options") == "nosniff"
    dup = [n for n in set(nomi) if nomi.count(n) > 1]
    assert not dup, f"intestazioni duplicate: {dup}"


# --------------------------------------------------------------- player
def test_prossima_attivita_nel_player(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova 36", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'id="btnNextAct"' in html
    assert "prossima attività non svolta" in html
    assert "function vaiProssimaAttivita()" in PLAYER_JS
    assert "e.key === 'n'" in PLAYER_JS
    # in esame non salta: li' decide il percorso d'esame
    corpo = PLAYER_JS.split("function vaiProssimaAttivita()")[1].split("const _btnNextAct")[0]
    assert "lessonMode === 'exam'" in corpo
    # mai go() sulla slide corrente: rigenerandola si perderebbe il lavoro
    assert "if (target !== cur) go(target);" in corpo

# ============================================================
# Sezione originale: tests/test_restyling37.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 37: dialoghi in pagina (niente alert/confirm/prompt del browser),
modale esame del player, Esc/focus per badge e panoramica, tema iniziale da
config/sistema, ricerca nell'hub LAN, lockfile senza edge-tts.
"""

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

# ============================================================
# Sezione originale: tests/test_restyling44.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 44: titoli veri delle lezioni nell'hub (da lesson-data.js con
ripiego sullo slug), validazione IP rigorosa in impostazioni/diagnostica,
docstring classifica senza rinvii a un pannello che non la usa piu'.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def _lezione_r44(tmp_path, nome, titolo=None):
    d = tmp_path / nome
    d.mkdir()
    (d / "index.html").write_text("<html></html>", encoding="utf-8")
    if titolo is not None:
        import json
        (d / "lesson-data.js").write_text(
            "window.LESSON_DATA = " + json.dumps({"titolo": titolo, "slides": []}) + ";",
            encoding="utf-8")
    return d


def test_hub_mostra_i_titoli_veri(tmp_path, monkeypatch):
    import start_lesson
    dirs = [_lezione_r44(tmp_path, "IL_SISTEMA_SOLARE_lesson", "Il sistema solare"),
            _lezione_r44(tmp_path, "SENZA_DATi_lesson", None)]
    monkeypatch.setattr(start_lesson, "list_lessons", lambda: list(dirs))
    html = start_lesson._hub_page()
    assert "Il sistema solare" in html
    assert "IL_SISTEMA_SOLARE_lesson" not in html.split('class="nm"')[1].split("<")[0]


def test_hub_escapa_i_titoli(tmp_path, monkeypatch):
    import start_lesson
    dirs = [_lezione_r44(tmp_path, "Pericolosa_lesson", "<b>evil</b>")]
    monkeypatch.setattr(start_lesson, "list_lessons", lambda: list(dirs))
    html = start_lesson._hub_page()
    assert "&lt;b&gt;evil&lt;/b&gt;" in html
    assert "<b>evil</b>" not in html


def test_titolo_lezione_ripiega_sullo_slug(tmp_path):
    import start_lesson
    d = _lezione_r44(tmp_path, "La_storia_di_Roma_lesson", None)
    assert start_lesson._titolo_lezione(d) == "La storia di Roma"
    d2 = _lezione_r44(tmp_path, "Rotta_lesson", "   ")
    assert start_lesson._titolo_lezione(d2) == "Rotta"


def test_ip_settings_rigoroso():
    import pytest
    from tools.panel_settings import _validate
    assert _validate("lan_ip_fisso", "192.168.1.2") == "192.168.1.2"
    assert _validate("lan_ip_fisso", "") == ""
    with pytest.raises(ValueError):
        _validate("lan_ip_fisso", "192.168.1.999")
    with pytest.raises(ValueError):
        _validate("lan_ip_fisso", "non-un-ip")
    with pytest.raises(ValueError):
        _validate("lan_ip_fisso", "192.168.1")


def test_netdiag_usa_ipaddress():
    src = (BASE / "tools" / "netdiag.py").read_text(encoding="utf-8")
    assert "IPv4Address" in src


def test_classifica_docstring_senza_pannello():
    src = (BASE / "tools" / "classifica_score.py").read_text(encoding="utf-8")
    assert "riusabile dal pannello" not in src

# ============================================================
# Sezione originale: tests/test_restyling45.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 45: celle per-slide dell'export player sanificate come le
risposte (csvCell), starter ZIP con 404 in livrea e header di sicurezza,
LEGGIMI.txt dello ZIP aggiornato alla versione senza voce, font mono nel
log della GUI tkinter.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")


def test_per_slide_csv_usa_csvcell():
    corpo = PLAYER_JS.split("function perSlideCsv(R)")[1].split("function exportReport")[0]
    assert "csvCell(R.studente)" in corpo
    assert "csvCell(p2.slide" in corpo
    assert "csvCell('punti')" in corpo


def test_starter_zip_compila_e_in_livrea():
    from tools import export_zip
    compile(export_zip.AVVIA_PY, "avvia_qui.py", "exec")  # deve essere Python valido
    assert "def send_error" in export_zip.AVVIA_PY
    assert "X-Content-Type-Options" in export_zip.AVVIA_PY
    assert "Pagina non trovata" in export_zip.AVVIA_PY
    assert "isatty()" in export_zip.AVVIA_PY  # colori solo su tty


def test_leggimi_zip_senza_promesse_audio():
    from tools import export_zip
    txt = export_zip.LEGGIMI.format(name="Prova_lesson")
    assert "audio sincronizzato" not in txt
    assert "R riascolta" not in txt
    assert "ogni passaggio" not in txt
    assert "Spiegazione scritta" in txt
    assert "tasto O" in txt


def test_lesson_admin_docstring_senza_classifica():
    src = (BASE / "tools" / "lesson_admin.py").read_text(encoding="utf-8")
    assert "per inviare la classifica" not in src


def test_gui_log_font_mono():
    import tkinter as tk
    try:
        root = tk.Tk()
    except tk.TclError:
        import pytest
        pytest.skip("display non disponibile")
    try:
        import app as gui
        finestra = gui.App(root)
        assert "consolas" in str(finestra.out.cget("font")).lower()
    finally:
        root.destroy()

# ============================================================
# Sezione originale: tests/test_restyling46.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 46: il log del pannello ACCODA i delta del polling (prima ogni
batch sostituiva il testo e si vedevano solo le ultime righe), pulsante
"Vai in fondo", parser multipart che non mangia i CRLF finali dei file.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")


# --------------------------------------------------------------- multipart
def _body(files):
    bnd = "XBOUND"
    out = b""
    for nome, dati in files:
        out += (f'--{bnd}\r\nContent-Disposition: form-data; name="file"; '
                f'filename="{nome}"\r\n\r\n').encode() + dati + b"\r\n"
    out += f"--{bnd}--\r\n".encode()
    return out, f"multipart/form-data; boundary={bnd}"


def test_multipart_preserva_i_crlf_finali_del_file():
    from tools.multipart import parse_multipart
    body, ct = _body([("a.docx", b"DATA\r\n"), ("b.txt", b"ciao")])
    files = parse_multipart(body, ct)
    assert files == [("a.docx", b"DATA\r\n"), ("b.txt", b"ciao")]


def test_multipart_rifiuta_senza_boundary_e_vuoti():
    import pytest
    from tools.multipart import parse_multipart
    with pytest.raises(ValueError):
        parse_multipart(b"x", "text/plain")
    body, ct = _body([("vuoto.docx", b"")])
    with pytest.raises(ValueError):
        parse_multipart(body, ct)


# --------------------------------------------------------------- log pannello
def test_addlog_accoda_con_cursore_monotono():
    assert "function addLog(lines, accoda)" in PANEL_JS
    assert "el.textContent += lines.join" in PANEL_JS
    # il primo batch e i troncamenti sostituiscono, i delta accodano
    assert "!s.truncated && !primo" in PANEL_JS


def test_pulsante_vai_in_fondo():
    assert 'id="btnLogBottom"' in PANEL_HTML
    assert "btnLogBottom" in PANEL_JS and ".logbottom" in PANEL_CSS
    assert "_logEl.addEventListener('scroll'" in PANEL_JS

# ============================================================
# Sezione originale: tests/test_restyling47.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 47: avvia.py non genera piu' lezioni dai .md del progetto,
CLI `build --topic` (parita' con la linguetta del pannello), anteprime
ignorate da git, aria-label sui campi di ricerca.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def test_avvia_esclude_i_documenti_di_progetto(tmp_path):
    import avvia
    for nome in ("LEGGIMI.md", "GUIDA_RETE_CLASSE.md", "Materiale.md", "appunti.txt"):
        (tmp_path / nome).write_text("x", encoding="utf-8")
    (tmp_path / "nota.docx").write_bytes(b"x")
    trovati = [p.name for p in avvia.materiali_cartella(tmp_path)]
    assert trovati == ["appunti.txt", "Materiale.md", "nota.docx"], trovati
    assert "LEGGIMI.md" not in trovati


def test_cli_build_topic_chiama_build_from_topic(monkeypatch, tmp_path):
    import new_lesson as nl
    monkeypatch.setattr(nl, "BASE", tmp_path)
    catturato = {}
    monkeypatch.setattr(nl, "build_from_topic",
                        lambda topic, **kw: catturato.update(topic=topic, kw=kw))
    monkeypatch.setattr(nl, "build_from_source",
                        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("build_from_source non doveva partire")))
    monkeypatch.setattr(sys, "argv",
                        ["new_lesson.py", "build", "--topic=Il ciclo dell'acqua per bambini", "--bozza"])
    nl.main()
    assert catturato["topic"] == "Il ciclo dell'acqua per bambini"
    assert catturato["kw"]["bozza"] is True


def test_cli_topic_forma_con_valore_separato(monkeypatch, tmp_path):
    import new_lesson as nl
    monkeypatch.setattr(nl, "BASE", tmp_path)
    catturato = {}
    monkeypatch.setattr(nl, "build_from_topic",
                        lambda topic, **kw: catturato.update(topic=topic))
    monkeypatch.setattr(sys, "argv",
                        ["new_lesson.py", "build", "--topic", "Le frazioni per la quinta elementare"])
    nl.main()
    assert catturato["topic"] == "Le frazioni per la quinta elementare"


def test_anteprime_ignorate_da_git():
    gi = (BASE / ".gitignore").read_text(encoding="utf-8")
    assert "*_anteprima.json" in gi


def test_aria_label_sui_campi_di_ricerca(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova 47", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'aria-label="Cerca nella lezione"' in html
    panel = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    assert 'aria-label="Cerca una lezione"' in panel
    assert 'aria-label="Cerca una lezione da mostrare"' in panel

# ============================================================
# Sezione originale: tests/test_restyling48.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 48: esempi cliccabili + contatore nella linguetta Argomento,
Invio nella ricerca del player apre il primo risultato.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")


def test_chip_esempi_nella_linguetta_argomento():
    assert PANEL_HTML.count("topic-chip") >= 3
    assert 'id="topicCount"' in PANEL_HTML
    assert ".topic-chips" in PANEL_CSS
    assert "querySelectorAll('.topic-chip')" in PANEL_JS
    assert "ta.value = c.dataset.topic" in PANEL_JS
    assert "'/2000'" in PANEL_JS


def test_invio_ricerca_primo_risultato():
    corpo = PLAYER_JS.split("addEventListener('keydown', e => {\n  if (e.key !== 'Enter') return;")[1]
    assert "querySelector('#sres button')" in corpo.split("function runSearch")[0]

# ============================================================
# Sezione originale: tests/test_restyling49.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 49: colori CLI di rigenera_player solo lato terminale (mai nel
log del pannello), Ctrl+Invio genera nella linguetta Argomento.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def _lezione_r49(tmp_path):
    import player_template as pt
    d = tmp_path / "Prova_lesson"
    d.mkdir()
    pt.write_player(d, "Prova", tema="dark")
    (d / "lesson-data.js").write_text(
        'window.LESSON_DATA = {"titolo": "Prova", "slides": []};', encoding="utf-8")
    return d


def test_rigenera_colori_solo_se_richiesti(tmp_path):
    import rigenera_player as rp
    _lezione_r49(tmp_path)
    righe_grezze, righe_colori = [], []
    _ok1, msg1 = rp.rigenera(base=tmp_path, log=righe_grezze.append)
    _ok2, msg2 = rp.rigenera(base=tmp_path, log=righe_colori.append, color=True)
    assert not any("\x1b[" in r for r in righe_grezze)
    assert any("\x1b[" in r for r in righe_colori)
    # il messaggio restituito resta pulito per il pannello
    assert "\x1b[" not in msg2


def test_rigenera_docstring_senza_audio():
    src = (BASE / "src" / "rigenera_player.py").read_text(encoding="utf-8")
    assert "senza toccare audio" not in src.split('"""')[1]


def test_ctrl_invio_genera_dalla_descrizione():
    blocco = PANEL_JS.split("_topicTa.addEventListener('keydown'")[1].split("});")[0]
    assert "e.key === 'Enter' && (e.ctrlKey || e.metaKey)" in blocco
    assert "btnTopic" in blocco

# ============================================================
# Sezione originale: tests/test_restyling51.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 51: entita' HTML decodificate nei meta YouTube (fallback senza
trascrizione), guardia beforeunload del pannello durante i job, banner
watch a colori solo su tty.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def test_meta_youtube_decodifica_le_entita(monkeypatch):
    from tools import sources
    html = ('<html><head><title>Tom &amp; Jerry &#39;episodio&#39; - YouTube</title>'
            '<meta name="description" content="Pippo &amp; co. &quot;topi&quot;"></head></html>')
    monkeypatch.setattr(sources, "_http_get", lambda url, timeout=None: (html.encode(), "text/html"))
    meta = sources._youtube_meta("https://www.youtube.com/watch?v=x")
    assert meta["title"] == "Tom & Jerry 'episodio'"
    assert meta["description"] == 'Pippo & co. "topi"'


def test_beforeunload_solo_quando_busy():
    assert "window.addEventListener('beforeunload'" in PANEL_JS
    blocco = PANEL_JS.split("window.addEventListener('beforeunload'")[1].split("});")[0]
    assert "if (busy)" in blocco


def test_watch_banner_a_colori_su_tty():
    src = (BASE / "src" / "new_lesson.py").read_text(encoding="utf-8")
    corpo = src.split("def watch():")[1].split("\ndef ")[0]
    assert "isatty()" in corpo and "NO_COLOR" in corpo
    assert '_c("1;35"' in corpo

# ============================================================
# Sezione originale: tests/test_restyling60.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 60: pulizia del codice morto rimasto dall'era audio/glossario,
socket chiusi con `with`, CSS mancanti nel player, cronologia del pannello
a schede.

- `cache_max_mb` era l'impostazione della cache TTS: la voce non esiste piu'
  e nessuno la leggeva. Tolta da PUBLIC_FIELDS e dal confronto di restart.
- `build_glossary`/`glossary_term_count`/`_define_keyword` non sono piu'
  chiamate da nessuno (la slide del glossario e' stata eliminata): via
  anche i test che le tenevano in vita.
- start_lesson e il launcher di export_zip chiudono il socket con `with`
  (se connect() falliva restava aperto fino alla GC).
- base.css: `.sumcard.ok/.ko` (tessera esito esame, classi dal JS senza
  regola), `.cmpfb` (feedback "compila" senza stile), `.erra .lock .w`.
- pannello: cronologia di manutenzione a schede con pallino esito.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

BASE_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")


# ------------------------------------------------------------- codice morto
def test_cache_max_mb_non_e_piu_un_impostazione(monkeypatch, tmp_path):
    from tools import panel_settings
    assert "cache_max_mb" not in panel_settings.PUBLIC_FIELDS
    cfg = tmp_path / "config.json"
    cfg.write_text('{"cache_max_mb": 999}', encoding="utf-8")
    pub = panel_settings.public_config(cfg)
    assert "cache_max_mb" not in pub
    # un vecchio config che lo contiene non rompe nulla
    panel_settings.update_public({"porta": 8342}, cfg)
    assert '"porta": 8342' in cfg.read_text(encoding="utf-8")


def test_glossario_morto_rimosso_dal_pipeline():
    import new_lesson
    assert not hasattr(new_lesson, "build_glossary")
    assert not hasattr(new_lesson, "glossary_term_count")
    assert not hasattr(new_lesson, "_define_keyword")
    src = (BASE / "src" / "new_lesson.py").read_text(encoding="utf-8")
    assert "def build_glossary" not in src


# ------------------------------------------------------------------ socket
def test_start_lesson_chiude_il_socket():
    src = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    assert "with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as _s:" in src


def test_avvia_qui_dello_zip_chiude_il_socket():
    import export_zip
    assert "with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:" in export_zip.AVVIA_PY
    compile(export_zip.AVVIA_PY, "avvia_qui.py", "exec")


# ------------------------------------------------------------- CSS player
def test_base_css_classi_che_il_js_usa_ma_senza_regola():
    """`sumcard ok/ko` (esito esame), `cmpfb` (feedback compila) e il
    cursore del brano risolto non avevano una regola CSS."""
    assert ".sumcard.ok {" in BASE_CSS and ".sumcard.ko {" in BASE_CSS
    assert ".sumcard.ok .big {" in BASE_CSS
    assert ".cmpfb {" in BASE_CSS
    assert ".erra .lock .w { cursor: default; }" in BASE_CSS


# --------------------------------------------------------- cronologia pannello
def test_cronologia_di_manutenzione_a_schede():
    assert 'class="hrow${x.ok ? \'\' : \' ko\'}"' in PANEL_JS
    assert 'class="hdot"' in PANEL_JS
    assert 'class="hempty"' in PANEL_JS
    assert 'class="hempty"' in PANEL_HTML
    assert "#hist .hrow{" in PANEL_CSS
    assert "#hist .hdot{" in PANEL_CSS
    assert "#hist .hrow.ko .hdot{" in PANEL_CSS

# ============================================================
# Sezione originale: tests/test_restyling64.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 64: aggiornamento automatico di lezioni e HTML singoli.

Ogni generazione nuova usa già player/template aggiornati; qui si garantisce
che anche gli output già prodotti vengano riallineati senza intervento manuale:

- `rigenera_player.rigenera` aggiorna player delle cartelle `*_lesson`, copie
  `*_singola.html` dentro le lezioni, file unici nella radice (da cartella o
  ricostruiti dal LESSON_DATA incorporato se la cartella non esiste più);
- `ensure_updated` salta tutto se player/export non sono cambiati (impronta in
  .player_update.json) e viene chiamato all'avvio di pannello/hub/GUI;
- `new_lesson.save_lesson` (editor slide) riscrive player e copie singole
  esistenti con i fix correnti;
- `new_lesson._build_impl` riallinea un eventuale singolo già presente anche
  rigenerando solo la cartella.

In coda (stesso giro): le GET API con errori ora rispondono 400 JSON invece
di far cadere la connessione (come già facevano le POST), e la testata dei
report diventa una fascia con gradiente del marchio.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

DATA_BASE = {
    "titolo": "Prova",
    "slides": [
        {"title": "Apertura", "blocks": [{"h1": "Titolo"}, {"p": "Testo"}]},
        {"title": "Quiz", "blocks": [{"quiz": {
            "q": "Domanda?", "opts": [{"t": "Giusta", "ok": True},
                                      {"t": "Sbagliata"}]}}]},
    ],
}


def _lesson(tmp_path, name="Prova", data=None):
    import player_template as pt
    d = tmp_path / f"{name}_lesson"
    d.mkdir()
    pt.write_player(d, (data or DATA_BASE).get("titolo", "Prova"), tema="dark")
    (d / "lesson-data.js").write_text(
        "window.LESSON_DATA = " + json.dumps(data or DATA_BASE, ensure_ascii=False)
        + ";\n", encoding="utf-8")
    return d


def test_rigenera_aggiorna_tutte_le_copie_singole(tmp_path):
    import rigenera_player as rp
    lez = _lesson(tmp_path, "Prova")
    # una copia singola vecchia dentro la lezione e una nella radice
    (lez / "Prova_singola.html").write_text("<html>COPIA_OBSOLETA</html>", encoding="utf-8")
    (tmp_path / "Prova_singola.html").write_text("<html>COPIA_OBSOLETA</html>", encoding="utf-8")
    # un file unico rimasto senza cartella (prodotto con --single senza
    # --keep-folder): l'unica copia dei dati e' LESSON_DATA incorporato
    vecchia = tmp_path / "Vecchia_singola.html"
    vecchia.write_text(
        '<html><body><script>window.LESSON_DATA = '
        + json.dumps({"titolo": "Vecchia", "slides": [
            {"title": "Solo", "blocks": [{"p": "contenuto conservato"}]}]})
        + ';</script></body></html>', encoding="utf-8")
    # un finto file singolo non-lezione non deve essere toccato
    altro = tmp_path / "NonLezione_singola.html"
    altro.write_text("<html>non toccare</html>", encoding="utf-8")

    ok, msg = rp.rigenera(base=tmp_path, log=lambda *a, **k: None)
    assert ok, msg
    assert "HTML singoli aggiornati" in msg
    for p in (lez / "Prova_singola.html", tmp_path / "Prova_singola.html"):
        out = p.read_text(encoding="utf-8")
        assert "COPIA_OBSOLETA" not in out
        assert "window.LESSON_DATA" in out
        assert 'id="iph-fallback"' in out
        assert "-webkit-mask-image" in out
        assert "function vaiAlRiepilogo()" in out
    out = vecchia.read_text(encoding="utf-8")
    assert out.startswith("<!DOCTYPE html>")
    assert "contenuto conservato" in out
    assert "Vecchia" in out
    assert 'id="iph-fallback"' in out
    assert 'id="iph-noscript-hide"' in out
    assert "function vaiAlRiepilogo()" in out
    assert altro.read_text(encoding="utf-8") == "<html>non toccare</html>"
    assert (tmp_path / "stato" / ".player_update.json").is_file()


def test_rigenera_scansiona_anche_sottocartella_lezioni(tmp_path):
    """Le lezioni in lezioni/ (output attuale) si aggiornano come quelle di root.

    Prima il refresh globbava solo base/*_lesson: le lezioni nuove nella
    sottocartella restavano col player vecchio (e senza i fix mobile/grafici).
    """
    import rigenera_player as rp
    lez_root = _lesson(tmp_path, "Root")
    lez_dir = tmp_path / "lezioni"
    lez_dir.mkdir()
    lez_sub = _lesson(lez_dir, "Sotto")
    singolo = lez_dir / "Sotto_singola.html"
    singolo.write_text(
        '<!-- COPIA_OBSOLETA --><html><body><script>window.LESSON_DATA = '
        + json.dumps({"titolo": "Sotto", "slides": [
            {"title": "S", "blocks": [{"p": "testo"}]}]})
        + ';</script></body></html>', encoding="utf-8")
    for d in (lez_root, lez_sub):
        (d / "main.css").write_text("/* player vecchio */", encoding="utf-8")

    ok, msg = rp.rigenera(base=tmp_path, log=lambda *a, **k: None)
    assert ok, msg
    assert "2 lezioni" in msg, msg
    assert "Rinascita" in (lez_root / "main.css").read_text(encoding="utf-8")
    assert "Rinascita" in (lez_sub / "main.css").read_text(encoding="utf-8")
    out = singolo.read_text(encoding="utf-8")
    assert "COPIA_OBSOLETA" not in out
    assert "window.LESSON_DATA" in out and "iph-fallback" in out


def test_ensure_updated_una_sola_volta(tmp_path):
    import rigenera_player as rp
    _lesson(tmp_path, "Prova")
    righe = []
    ok, _ = rp.ensure_updated(tmp_path, log=righe.append)
    assert ok
    assert righe, "il primo avvio dopo un fix deve aggiornare"
    assert (tmp_path / "stato" / ".player_update.json").is_file()
    righe2 = []
    ok2, msg2 = rp.ensure_updated(tmp_path, log=righe2.append)
    assert ok2
    assert msg2 == "Player già aggiornato."
    assert righe2 == [], "con impronta uguale non deve rifare nulla"


def test_save_lesson_riallinea_player_e_singole(tmp_path):
    import new_lesson
    from export_single import export_single
    lez = _lesson(tmp_path, "Prova")
    dati = json.loads(json.dumps(DATA_BASE))
    sing_lez = lez / "Prova_singola.html"
    sing_rad = tmp_path / "Prova_singola.html"
    export_single(lez, out_path=sing_lez)
    sing_rad.write_bytes(sing_lez.read_bytes())
    # simula copie prodotte da un player vecchio
    for p in (sing_lez, sing_rad):
        p.write_text("<html>COPIA_OBSOLETA</html>", encoding="utf-8")
    dati["titolo"] = "Titolo aggiornato"
    dati["slides"][0]["blocks"][0]["h1"] = "Titolo nuovo"
    new_lesson.save_lesson(lez, dati)
    css = (lez / "main.css").read_text(encoding="utf-8")
    js = (lez / "main.js").read_text(encoding="utf-8")
    assert "-webkit-mask-image" in css
    assert "function vaiAlRiepilogo()" in js
    assert "Titolo aggiornato" in (lez / "lesson-data.js").read_text(encoding="utf-8")
    for p in (sing_lez, sing_rad):
        out = p.read_text(encoding="utf-8")
        assert "COPIA_OBSOLETA" not in out
        assert "Titolo aggiornato" in out
        assert 'id="iph-fallback"' in out
        assert "function vaiAlRiepilogo()" in out


def test_entrypoint_chiamano_aggiornamento_automatico():
    for nome in ("panel.py", "start_lesson.py", "app.py"):
        src = (BASE / "src" / nome).read_text(encoding="utf-8")
        assert "rigenera_player.ensure_updated" in src, nome


# --------------------------- GET API: errori gestiti (400 JSON, non caduta)
@pytest.fixture
def panel_server_r64(monkeypatch):
    import functools
    import http.server
    import threading

    import panel
    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: set())
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())
    handler = functools.partial(panel.PanelHandler, directory=str(BASE))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    panel.RUNTIME_PORT = httpd.server_address[1]
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    panel._STATE_CACHE.update(at=0.0, data=None)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()
        panel._STATE_CACHE.update(at=0.0, data=None)


def test_get_api_con_errore_risponde_400_json(panel_server_r64):
    """`GET /api/build` senza corpo alzava ValueError dentro il gestore (le
    POST hanno il try in _post_api, le GET no): il server chiudeva la
    connessione senza risposta (RemoteDisconnected) invece di un 400."""
    import http.client

    def get(path):
        c = http.client.HTTPConnection("127.0.0.1", panel_server_r64, timeout=10)
        try:
            c.request("GET", path, headers={"Host": f"127.0.0.1:{panel_server_r64}"})
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    status, body = get("/api/build")
    assert status == 400
    dato = json.loads(body)
    assert dato["ok"] is False and dato["error"]
    status, body = get("/api/build?source=nessuno.docx")
    assert status == 400 and json.loads(body)["ok"] is False
    status, _ = get("/api/history")
    assert status == 200


# ---------------------------------------------- report: testata a fascia
def test_report_testata_a_fascia(tmp_path):
    from tools import report_style
    from tools.common import write_report
    css = report_style.REPORT_CSS
    assert "linear-gradient(120deg,color-mix(in srgb,var(--accent) 15%,var(--card))" in css
    assert "background:var(--card2);" in css          # ripiego senza color-mix
    assert ".top{background:var(--card);border:none;border-bottom:1px solid var(--hair);" in css
    write_report(tmp_path, [], {"slide": 2})
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert report_style.REPORT_CSS in html


def test_rebuild_singola_senza_cartella_roundtrip(tmp_path):
    from export_single import export_single, rebuild_single_from_file
    lez = _lesson(tmp_path, "Prova")
    single = export_single(lez, out_path=tmp_path / "Prova_singola.html")
    prima = single.read_text(encoding="utf-8")
    # simula un file vecchio togliendo i marcatori dei fix iPhone
    vecchio = prima.replace("-webkit-mask-image", "mask-image-vecchia").replace(
        "function vaiAlRiepilogo()", "function vecchia()")
    single.write_text(vecchio, encoding="utf-8")
    out = rebuild_single_from_file(single)
    assert out == single
    nuovo = single.read_text(encoding="utf-8")
    assert "-webkit-mask-image" in nuovo
    assert "function vaiAlRiepilogo()" in nuovo
    assert "Titolo" in nuovo
    assert 'id="iph-fallback"' in nuovo


# ============================================================
# Sezione originale: tests/test_restyling72.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 72: smoke test end-to-end di `panel.main()` + avvio senza browser.

- Nuova variabile `LEZIONI_NO_BROWSER=1`: pannello e hub partono senza aprire
  il browser (servizi, avvio automatico, test). Prima `webbrowser.open`
  scattava sempre.
- `tests/test_restyling72.py` avvia davvero `panel.py --port <libera>` in una
  copia minima del progetto (cartella temporanea, nessuna lezione) con
  `LEZIONI_NO_BROWSER=1` e `LLM_URL` su un host non locale (cosi' non prova ad
  avviare 9router): wait fino al 200 su `/`, controlla la pagina e la CSP a
  hash nel documento, poi `/api/state` risponde JSON. Copre in un colpo
  `panel.main()`, `ensure_updated` all'avvio, il server e le intestazioni.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def _porta_libera():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _copia_minima(dst):
    shutil.copy2(BASE / "AVVIA.bat", dst / "AVVIA.bat")
    (dst / "src").mkdir(exist_ok=True)
    for p in (BASE / "src").glob("*.py"):
        if p.name in ("app.py", "avvia.py", "check_env.py"):
            continue
        shutil.copy2(p, dst / "src" / p.name)
    for cartella in ("tools", "config", "docs"):
        shutil.copytree(BASE / cartella, dst / cartella,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def _attendi_http(port, timeout=25.0):
    scadenza = time.time() + timeout
    ultimo = None
    while time.time() < scadenza:
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            c.request("GET", "/", headers={"Host": f"127.0.0.1:{port}"})
            r = c.getresponse()
            body = r.read()
            csp = r.getheader("Content-Security-Policy") or ""
            c.close()
            return r.status, body, csp
        except Exception as e:  # noqa: BLE001
            ultimo = e
            time.sleep(0.3)
    raise AssertionError(f"il pannello non ha risposto entro {timeout}s: {ultimo}")


def test_avvio_pannello_senza_browser_e_csp(tmp_path):
    _copia_minima(tmp_path)
    port = _porta_libera()
    env = dict(os.environ)
    env["LEZIONI_NO_BROWSER"] = "1"
    env["LLM_URL"] = "http://192.0.2.1:9/v1"   # host non locale: niente 9router
    env.pop("LEZIONI_LAN", None)
    proc = subprocess.Popen([sys.executable, "src/panel.py", "--port", str(port)],
                            cwd=str(tmp_path), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        status, body, csp = _attendi_http(port)
        assert status == 200
        testo = body.decode("utf-8", "replace")
        assert "Generatore lezioni" in testo
        assert "sha256-" in csp and "unsafe-inline" not in csp
        # le API rispondono JSON (loopback)
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/api/state", headers={"Host": f"127.0.0.1:{port}"})
        r = c.getresponse()
        dato = json.loads(r.read())
        c.close()
        assert r.status == 200 and "lessons" in dato
        # l'avvio automatico ha lasciato la sua impronta, nessuna lezione da fare
        assert (tmp_path / "stato" / ".player_update.json").is_file()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_guardia_no_browser_negli_entrypoint():
    for nome in ("panel.py", "start_lesson.py"):
        src = (BASE / "src" / nome).read_text(encoding="utf-8")
        assert 'os.environ.get("LEZIONI_NO_BROWSER") != "1"' in src, nome


def test_have_non_importa_le_librerie():
    """`have("docx")` usava __import__: eseguiva python-docx (~0,4 s) solo per
    sapere se c'e'. Ora usa find_spec (come _deps)."""
    for nome in ("panel.py", "avvia.py"):
        src = (BASE / "src" / nome).read_text(encoding="utf-8")
        assert "__import__(m)" not in src and "__import__(module)" not in src, nome
        assert "find_spec" in src, nome

# ============================================================
# Sezione originale: tests/test_restyling73.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 73: avviso in cima al pannello quando l'avvio ha riallineato player e
HTML singoli.

- `aggiorna_all_avvio()` in panel.py chiama ensure_updated e ritorna il
  messaggio da mostrare SOLO per riallineamenti veri (non "Player già
  aggiornato." né "Nessuna lezione da aggiornare."); `panel.main()` lo salva
  in `_AUTO_UPDATE_NOTE` ed `_state()` lo espone in `auto_update`.
- il pannello ha un banner `#autoupd` (role=status) in cima, si chiude con un
  clic, resta fuori dalla stampa e ha il ripiego senza color-mix.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def test_aggiorna_all_avvio_solo_su_riallineamento_vero(monkeypatch):
    import panel
    import rigenera_player
    monkeypatch.setattr(
        rigenera_player, "ensure_updated",
        lambda base, log=None: (True, "Player aggiornato in 2 lezioni. 1 HTML singoli aggiornati."))
    assert panel.aggiorna_all_avvio() == \
        "Player aggiornato in 2 lezioni. 1 HTML singoli aggiornati."
    monkeypatch.setattr(rigenera_player, "ensure_updated",
                        lambda base, log=None: (True, "Player già aggiornato."))
    assert panel.aggiorna_all_avvio() == ""
    monkeypatch.setattr(rigenera_player, "ensure_updated",
                        lambda base, log=None: (True, "Nessuna lezione da aggiornare."))
    assert panel.aggiorna_all_avvio() == ""


def test_aggiorna_all_avvio_non_solleva(monkeypatch):
    import panel
    import rigenera_player

    def boom(*a, **k):
        raise RuntimeError("disco pieno")

    monkeypatch.setattr(rigenera_player, "ensure_updated", boom)
    righe = []
    assert panel.aggiorna_all_avvio(log=righe.append) == ""
    assert righe and "non riuscito" in righe[0]


@pytest.fixture
def panel_server_r73(monkeypatch):
    import panel
    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: set())
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())
    handler = functools.partial(panel.PanelHandler, directory=str(BASE))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    panel.RUNTIME_PORT = httpd.server_address[1]
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    panel._STATE_CACHE.update(at=0.0, data=None)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()
        panel._STATE_CACHE.update(at=0.0, data=None)


def test_state_espone_auto_update(panel_server_r73, monkeypatch):
    import panel
    monkeypatch.setattr(panel, "_AUTO_UPDATE_NOTE", "Player aggiornato in 2 lezioni.")
    c = http.client.HTTPConnection("127.0.0.1", panel_server_r73, timeout=10)
    try:
        c.request("GET", "/api/state", headers={"Host": f"127.0.0.1:{panel_server_r73}"})
        r = c.getresponse()
        dato = json.loads(r.read())
    finally:
        c.close()
    assert r.status == 200
    assert dato["auto_update"] == "Player aggiornato in 2 lezioni."


def test_banner_autoupd_nel_pannello():
    assert 'id="autoupd"' in PANEL_HTML and 'role="status"' in PANEL_HTML
    assert "#autoupd{" in PANEL_CSS
    assert "@media print{ #autoupd{display:none!important} }" in PANEL_CSS
    # solo token: la coda del foglio resta senza color-mix (guardia giro 69)
    coda = PANEL_CSS.split("#autoupd{")[1].split("}")[0]
    assert "color-mix" not in coda and "var(--ok)" in coda and "var(--card)" in coda
    assert "s.auto_update" in PANEL_JS and "_autoUpdChiuso" in PANEL_JS
    assert "if (_auEl) _auEl.onclick" in PANEL_JS

# ============================================================
# Sezione originale: tests/test_restyling74.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 74: review — selftest senza browser non esplode; history clear sotto lock.

- `tools/selftest.py`: `check_render` faceva `Path(CHROME).exists()` ma CHROME
  puo' essere None (nessun Chrome/Edge trovato): TypeError e selftest morto
  invece dell'avviso "Chrome non trovato: salto il test di rendering".
- `panel._history_clear` ora prende `_HISTORY_LOCK` come `_history_append`:
  un append in corso non puo' riscrivere la cronologia appena svuotata.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def test_selftest_senza_chrome_avvisa_non_crasha(monkeypatch):
    from tools import selftest
    monkeypatch.setattr(selftest, "CHROME", None)
    errs = []
    selftest.check_render(Path("."), 3, errs)   # prima: TypeError su Path(None)
    assert errs and "Chrome non trovato" in errs[0]
    # anche con un percorso che non esiste
    monkeypatch.setattr(selftest, "CHROME", "C:/non/esiste/chrome.exe")
    errs2 = []
    selftest.check_render(Path("."), 3, errs2)
    assert errs2 and "Chrome non trovato" in errs2[0]


def test_history_clear_sotto_lock():
    src = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
    blocco = src.split("def _history_clear")[1].split("\nclass ")[0]
    assert "with _HISTORY_LOCK:" in blocco
    assert "_history_path()" in blocco
    assert "write_text_atomic(path" in blocco

# ============================================================
# Sezione originale: tests/test_restyling75.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 75: review — il log della GUI classica ha un tetto (non cresceva mai).

`app.App.put()` inseriva righe nel widget Text senza mai potarle: una
generazione lunga (centinaia di righe) e piu' comandi di seguito facevano
crescere memoria e tempo di ridisegno per tutta la sessione. Oltre 4000 righe
ora restano le ultime 3000.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def test_app_put_pota_il_log(monkeypatch):
    pytest.importorskip("tkinter")
    import app

    class Root:
        def __init__(self):
            self.coda = []

        def after(self, _ms, fn):
            self.coda.append(fn)

    class Out:
        def __init__(self):
            self.ops = []

        def insert(self, *a):
            self.ops.append(("insert",) + a)

        def see(self, *a):
            self.ops.append(("see",))

        def index(self, _spec):
            return "5001.0"          # oltre il tetto di 4000 righe

        def delete(self, a, b):
            self.ops.append(("delete", a, b))

    istanza = app.App.__new__(app.App)
    istanza.root = Root()
    out = Out()
    istanza.out = out
    istanza.put("ciao")
    for fn in istanza.root.coda:
        fn()
    assert ("delete", "1.0", "2001.0") in out.ops     # tiene le ultime 3000
    # sotto il tetto non pota nulla: fake senza index non deve esplodere
    class OutCorto:
        def __init__(self):
            self.ops = []

        def insert(self, *a):
            self.ops.append(("insert",))

        def see(self, *a):
            self.ops.append(("see",))
    corto = OutCorto()
    istanza.out = corto
    istanza.put("di nuovo")
    for fn in istanza.root.coda:
        fn()
    assert not any(op[0] == "delete" for op in corto.ops if isinstance(op, tuple))

# ============================================================
# Sezione originale: tests/test_restyling76.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 76: Ctrl+Invio anche nel campo dei link del pannello.

Il campo «Da argomento» gia' inviava con Ctrl+Invio; il campo dei link (la
scheda più usata) no. Ora la scorciatoia vale per entrambi, con il
suggerimento nel testo e nel title del pulsante.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")


def test_ctrl_invio_nel_campo_link():
    blocco = PANEL_JS.split("const _urlTa = $('#url');")[1].split("});")[0]
    assert "e.ctrlKey || e.metaKey" in blocco
    assert "$('#btnUrl')" in blocco
    assert "b.click()" in blocco


def test_suggerimento_e_title_del_link():
    assert "Ctrl+Invio nel campo genera direttamente." in PANEL_HTML
    assert 'title="Genera da link (Ctrl+Invio nel campo)"' in PANEL_HTML

# ============================================================
# Sezione originale: tests/test_restyling83.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 83: review — cache del pannello sotto lock, ZIP più sicuro, copia link.

- pannello: lo snapshot di /api/state e la sua invalidazione condividono un
  lock; le whitelist restituiscono copie e l'hub non viene ricostruito due
  volte da richieste concorrenti;
- sicurezza: il server incluso nello ZIP controlla Host, manda CSP e le
  intestazioni di isolamento;
- follow-up: dalla lezione servita via HTTP il menu copia il link.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
ZIP_SRC = (BASE / "tools" / "export_zip.py").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_pannello_cache_sotto_lock():
    assert "_STATE_LOCK = threading.RLock()" in PANEL
    assert "with _STATE_LOCK:" in PANEL
    assert "with _LESSONS_CACHE_LOCK:\n        _bump_lessons_cache()\n        return set(" in PANEL
    assert "with _LESSONS_CACHE_LOCK:\n        _bump_lessons_cache()\n        if _lessons_cache[\"hub\"] is None:" in PANEL
    # l'invalidazione non può essere coperta da una build partita prima
    assert ("with _STATE_LOCK:\n        _STATE_CACHE.update(at=0.0, data=None)\n"
            "        _LESSON_INFO_CACHE.clear()") in PANEL


def test_avvia_qui_dello_zip_piu_sicuro():
    from tools import export_zip
    codice = export_zip.AVVIA_PY
    compile(codice, "avvia_qui.py", "exec")  # deve restare Python valido
    assert "def _host_ok(self):" in codice
    assert "def do_GET(self):" in codice and "def do_HEAD(self):" in codice
    assert "Content-Security-Policy" in codice
    assert "Referrer-Policy" in codice
    assert "Cross-Origin-Resource-Policy" in codice
    ns = {"__file__": str(BASE / "avvia_qui.py")}
    exec(compile(codice, "avvia_qui.py", "exec"), ns)
    cls = ns["_Silenzioso"]

    def host_ok(valore):
        o = object.__new__(cls)
        o.headers = {"Host": valore}
        return o._host_ok()

    assert host_ok("localhost:8341")
    assert host_ok("127.0.0.1:9000")
    assert host_ok("[::1]:8341")
    assert not host_ok("evil.example:8341")
    assert not host_ok("")


def test_followup_copia_link():
    assert 'id="btnCopyLink" hidden' in TEMPLATE
    assert "function copyLink()" in PLAYER_JS
    assert "navigator.clipboard.writeText(link)" in PLAYER_JS
    assert "document.execCommand('copy')" in PLAYER_JS
    assert "Copia link" in TEMPLATE


def test_leggimi_menziona_review_83():
    assert "Restyling 83" in LEGGIMI and "Copia link" in LEGGIMI

# ============================================================
# Sezione originale: tests/test_restyling84.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 84: review — cache del pannello sotto lock, upload veri, ZIP più stretto.

- pannello: cache host e IP LAN protette da un lock (una sola ricostruzione
  alla volta); stato del job e log letti sotto lock;
- upload: i flag "replaced"/"copy" vengono da save_upload, non dal numero
  di file;
- hub: il lock sul foglio CSS e il nome lezione quotato in modo stretto;
- ZIP: anche avvia_qui.py rifiuta le POST (405) e non elenca le cartelle;
- follow-up: "Copia link" avvisa quando il link è localhost.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
START = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
ZIP_SRC = (BASE / "tools" / "export_zip.py").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_cache_host_e_lan_sotto_lock():
    assert "_HOSTS_LOCK = threading.Lock()" in PANEL
    assert "_LAN_LOCK = threading.Lock()" in PANEL
    assert "with _HOSTS_LOCK:" in PANEL
    assert "with _LAN_LOCK:" in PANEL
    # la cache viene riletta dentro il lock (doppio controllo)
    blocco = PANEL.split("with _HOSTS_LOCK:", 1)[1].split("return hosts", 1)[0]
    assert '_HOSTS_CACHE["hosts"]' in blocco
    blocco = PANEL.split("with _LAN_LOCK:", 1)[1].split("return ip", 1)[0]
    assert '_LAN_CACHE["ip"]' in blocco


def test_job_e_log_letti_sotto_lock():
    assert "with _JOBS.lock:\n            data[\"job_running\"] = bool(JOB[\"running\"])" in PANEL
    assert "with LOG_LOCK:\n            righe = list(LOG)[-500:]" in PANEL
    assert "with _JOBS.lock:\n            in_corso = bool(JOB[\"running\"])" in PANEL


def test_upload_restituisce_flag_veri():
    import panel
    src = PANEL
    assert "return final_name, replaced, copied" in src
    assert "nome, replaced, copied = self._save_uploaded_file(raw_name, data)" in src
    assert '"replaced": sostituiti, "copy": copie' in src
    assert "self._save_uploaded_file" in src
    assert hasattr(panel, "_state")


def test_hub_css_sotto_lock_e_quote_stretto():
    assert "_HUB_CSS_LOCK = threading.Lock()" in START
    assert "with _HUB_CSS_LOCK:" in START
    # quote stretto: il nome va codificato (ora dentro common.lesson_url)
    common_src = (BASE / "tools" / "common.py").read_text(encoding="utf-8")
    assert 'urllib.parse.quote(' in START or 'urllib.parse.quote(' in common_src
    assert 'safe=""' in START or 'safe=""' in common_src


def test_avvia_qui_rifiuta_post_e_elenchi():
    from tools import export_zip
    codice = export_zip.AVVIA_PY
    compile(codice, "avvia_qui.py", "exec")
    assert "def do_POST(self):" in codice
    assert "def list_directory(self, path):" in codice
    assert '405: "Metodo non consentito"' in codice
    ns = {"__file__": str(BASE / "avvia_qui.py")}
    exec(compile(codice, "avvia_qui.py", "exec"), ns)
    cls = ns["_Silenzioso"]
    assert hasattr(cls, "do_POST") and hasattr(cls, "list_directory")


def test_followup_copia_link_avvisa_localhost():
    assert "vale solo su questo PC" in PLAYER_JS
    assert "location.hostname" in PLAYER_JS
    assert "Link copiato negli appunti." in PLAYER_JS


def test_leggimi_menziona_review_84():
    assert "Restyling 84" in LEGGIMI

# ============================================================
# Sezione originale: tests/test_restyling85.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 85: review — thread safety di UPLOADED e cache info lezioni, rotazione log.

- pannello: UPLOADED e _LESSON_INFO_CACHE protetti da lock (una sola
  scrittura/lettura alla volta); _resolve_source registra sotto lock;
- pannello: panel_errors.log ruota quando supera il tetto (niente crescita
  senza limite su installazioni di lunga durata).
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_upload_e_cache_info_sotto_lock():
    assert "_UPLOADS_LOCK = threading.Lock()" in PANEL
    assert "with _UPLOADS_LOCK:" in PANEL
    assert "_LESSON_INFO_CACHE_LOCK = threading.Lock()" in PANEL
    assert "with _LESSON_INFO_CACHE_LOCK:" in PANEL


def test_flog_ruota_il_log():
    assert "_FLOG_MAX_BYTES" in PANEL
    assert "splitlines()[-1000:]" in PANEL


def test_leggimi_menziona_review_85():
    assert "Restyling 85" in LEGGIMI

# ============================================================
# Sezione originale: tests/test_restyling92.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 92: review, performance e follow-up (senza nuovo layer grafico).

- whisper.cpp: un solo download del modello alla volta, temporaneo univoco,
  processo figlio riatteso dopo il kill e stderr chiuso;
- build da testo incollato: se mkstemp fallisce il lock anti-concorrenza
  viene rilasciato (prima restava del processo vivo e bloccava tutte le build);
- follow-up: il pannello ricorda le opzioni avanzate di generazione.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
WHISPER_SRC = (BASE / "tools" / "whisper_cpp.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


class _RispostaFinta:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def read(self, n=-1):
        if n < 0:
            n = len(self.data) - self.pos
        pezzo = self.data[self.pos:self.pos + n]
        self.pos += len(pezzo)
        return pezzo

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# ------------------------------------------------------------------- review
def test_whisper_un_solo_download_concorrente(tmp_path, monkeypatch):
    from tools import whisper_cpp as w

    data = b"w" * 1_000_001
    monkeypatch.setattr(w, "MODEL_DIR", tmp_path)
    monkeypatch.setitem(w._MODEL_SHA256, "tiny", hashlib.sha256(data).hexdigest())
    chiamate = []
    lock = threading.Lock()

    def finto_urlopen(url, timeout=180):
        with lock:
            chiamate.append(url)
        time.sleep(0.05)
        return _RispostaFinta(data)

    monkeypatch.setattr(w.urllib.request, "urlopen", finto_urlopen)
    risultati, errori = [], []

    def scarica():
        try:
            risultati.append(w.model_path("tiny"))
        except Exception as e:  # pragma: no cover
            errori.append(e)

    fili = [threading.Thread(target=scarica) for _ in range(4)]
    for t in fili:
        t.start()
    for t in fili:
        t.join()
    assert not errori
    assert len(risultati) == 4
    assert risultati[0] == tmp_path / "ggml-tiny.bin"
    assert len(chiamate) == 1, "il modello è stato scaricato più di una volta"
    assert not list(tmp_path.glob("*.part"))
    assert "tmp.replace(target)" in WHISPER_SRC


def test_whisper_kill_riattende_e_chiude_stderr():
    assert WHISPER_SRC.count("proc.wait(timeout=5)") >= 2
    assert 'getattr(getattr(proc, "stderr", None), "close", None)' in WHISPER_SRC


def test_build_da_testo_rilascia_il_lock_se_mkstemp_fallisce(tmp_path, monkeypatch):
    import new_lesson as nl

    lock_file = tmp_path / ".build.lock"
    monkeypatch.setattr(nl, "LOCK", lock_file)
    monkeypatch.setattr(nl, "BASE", tmp_path)

    def mkstemp_rotto(*a, **kw):
        raise OSError("disco pieno")

    monkeypatch.setattr(tempfile, "mkstemp", mkstemp_rotto)
    try:
        nl.build_from_text("x" * 80)
        raise AssertionError("mkstemp doveva fallire")
    except OSError as e:
        assert "disco pieno" in str(e)
    assert not lock_file.exists(), "il lock è rimasto acquisito dopo l'errore"


# ---------------------------------------------------------------- follow-up
def test_pannello_ricorda_le_opzioni_avanzate():
    assert "const OPT_KEY = 'panel-opzioni';" in PANEL_JS
    assert "const OPT_IDS = ['forceAll', 'singleAll', 'whisperAudio'];" in PANEL_JS
    assert "function _caricaOpzioni()" in PANEL_JS
    assert "function _salvaOpzioni()" in PANEL_JS
    assert "_caricaOpzioni();" in PANEL_JS
    assert "if (e.key === OPT_KEY) _caricaOpzioni();" in PANEL_JS
    assert "Restyling 92" in LEGGIMI or "Giro 92" in LEGGIMI

def test_link_lezioni_usano_url_server_e_canonicalizzano_root_legacy():
    """I link lezione nel pannello devono usare l'URL dato dal server (che
    punta a /lezioni/<nome>/...), non un path root hardcoded; il server
    deve anche riscrivere i vecchi link /<nome>/... verso /lezioni/<nome>/...
    quando la cartella reale sta sotto lezioni/ (regressione: link rotti)."""
    from pathlib import Path
    base = Path(__file__).resolve().parent.parent
    js = (base / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    # card lezione e risultato ricerca usano l'url fornito dall'API
    assert "l.url || ('/' + l.name + '/index.html')" in js
    assert "h.url || ('/' + h.lesson + '/index.html')" in js
    # il server riscrive i path legacy root -> lezioni/
    srv = (base / "src" / "panel.py").read_text(encoding="utf-8")
    assert "def _canonical_lesson_path" in srv
    assert "_canonical_lesson_path(path)" in srv
    hub = (base / "src" / "start_lesson.py").read_text(encoding="utf-8")
    assert "def _canonical_lezione_path" in hub
