# -*- coding: utf-8 -*-
"""Test storici di restyling consolidati per tema.

File originali: test_restyling41.py, test_restyling55.py, test_restyling57.py, test_restyling65.py, test_restyling66.py, test_restyling67.py, test_restyling68.py, test_restyling69.py, test_restyling70.py, test_restyling77.py, test_restyling78.py, test_restyling79.py, test_restyling81.py, test_restyling82.py, test_restyling87.py, test_restyling88.py, test_restyling89.py, test_restyling90.py, test_restyling91.py, test_restyling95.py, test_restyling98.py.
Le sezioni restano autonome; eventuali nomi duplicati sono suffissati con _rNN.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import csv
import sys
from pathlib import Path
import functools
import http.server
import socket
import threading
import pytest
import common
import http.client
import re
import gzip
import io
from functools import partial
import os
import json
import time
import zipfile

from tools import class_report
from tools import report_style
from tools.common import write_report
import player_template as pt



# ============================================================
# Sezione originale: tests/test_restyling41.py
# ============================================================
# -*- coding: utf-8 -*-
"""Restyling 41: anti CSV-injection nel report di classe, restyling carta dei
report (classe e per-lezione) e del foglio di stampa del player, escaping
del titolo nell'h1 di stampa, trappola Tab su QR/picker, etichetta nome."""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def _report_r41(studente):
    return {"studente": studente, "lezione": "Prova_lesson", "punti": "8/10",
            "precisione": "80%", "errori": 2, "tempo_min": 12,
            "data": "2026-12-13",
            "risposte": [{"tipo": "quiz", "esito": True}, {"tipo": "quiz", "esito": False}]}


# --------------------------------------------------------------- CSV injection
def test_csv_neutralizza_le_formule(tmp_path):
    from tools import class_report
    out = tmp_path / "r.csv"
    class_report.build_csv([_report_r41("=2+5+cmd"), _report_r41("+Mario"), _report_r41("Anna")], out)
    righe = list(csv.reader(out.open(encoding="utf-8-sig"), delimiter=";"))
    studenti = [r[1] for r in righe[1:4]]
    assert "'=2+5+cmd" in studenti
    assert "'+Mario" in studenti
    assert "Anna" in studenti


def test_csv_safe_solo_prefissi_pericolosi():
    from tools.class_report import _csv_safe
    assert _csv_safe("=x") == "'=x"
    assert _csv_safe("-x") == "'-x"
    assert _csv_safe("@x") == "'@x"
    assert _csv_safe("Mario") == "Mario"
    assert _csv_safe("") == ""
    assert _csv_safe(None) == ""


# --------------------------------------------------------------- report restyle
def test_report_classe_struttura_e_stile(tmp_path):
    from tools import class_report
    out = tmp_path / "rc.html"
    class_report.build_html([_report_r41("Anna <b>"), _report_r41("Mario")], out)
    html = out.read_text(encoding="utf-8")
    assert 'name="viewport"' in html
    assert "Report di classe — Prova_lesson" in html
    assert "Indice" in html and "Punti deboli della classe" in html
    assert "<thead>" in html and 'border="1"' not in html
    assert "Anna &lt;b&gt;" in html and "<b>" not in html.split("Anna")[1].split("<")[0]


def test_write_report_carta_e_viewport(tmp_path):
    from tools.common import write_report
    write_report(tmp_path, [], {"slide": 4, "quiz": 2})
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert 'name="viewport"' in html
    assert "VALIDAZIONE OK" in html
    assert 'border="1"' not in html
    assert "#e5566f" in html


# --------------------------------------------------------------- stampa player
def test_stampa_h1_escapato_e_in_livrea():
    corpo = PLAYER_JS.split("function printLesson()")[1].split("const _bPrnt")[0]
    assert "<h1>' + escTitle" in corpo
    assert "<h1>' + document.title" not in corpo
    assert "#e5566f" in corpo


def test_template_player_cfbox_e_nmbox(tmp_path):
    import player_template as pt
    pt.write_player(tmp_path, "Prova 41", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'aria-label="Nome per il report dei risultati"' in html


# --------------------------------------------------------------- pannello
def test_trappola_tab_su_qr_e_picker():
    assert "e.key === 'Tab' && !$('#qrOv').hidden" in PANEL_JS
    assert "$('#focusOv').addEventListener('keydown'" in PANEL_JS
    assert "getClientRects().length" in PANEL_JS

# ============================================================
# Sezione originale: tests/test_restyling55.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 55: report e hub in livrea, corpo HTTP con confini validi.

I due report (lezione e classe) erano due documenti con lo stesso impianto
grafico copiato in due stringhe Python. Qui si verifica il foglio condiviso:
tema chiaro/scuro automatico, tabelle e stampa, escaping del titolo.

Inoltre: il Content-Length negativo faceva bloccare `rfile.read(-1)` fino
alla chiusura della socket (un thread appeso per ogni richiesta), e la
whitelist degli asset della lezione serviva ancora SVG/ICO, tipi che il
player non usa e che possono eseguire script sulla stessa origine.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))



def _report_r55(studente):
    return {"studente": studente, "lezione": "Prova_lesson", "punti": "8/10",
            "precisione": "80%", "errori": 2, "tempo_min": 12,
            "data": "2026-12-15",
            "risposte": [{"tipo": "quiz", "esito": True},
                         {"tipo": "quiz", "esito": False}]}


# --------------------------------------------------------------- report
def test_foglio_report_condiviso():
    css = report_style.REPORT_CSS
    compatto = css.replace(" ", "")
    assert "color-scheme:lightdark" in compatto
    assert "prefers-color-scheme:dark" in compatto
    assert "@mediaprint" in compatto
    assert "#e5566f" in css and "#ff8a3d" in css


def test_report_lezione_senza_errori(tmp_path):
    write_report(tmp_path, [], {"slide": 4, "quiz": 2})
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert report_style.REPORT_CSS in html
    assert 'name="viewport"' in html
    assert 'name="theme-color"' in html
    assert "Content-Security-Policy" in html and "default-src 'none'" in html
    assert "VALIDAZIONE OK" in html
    assert "Lezione pronta" in html
    assert 'class="stato"' in html
    assert "<thead>" in html and 'class="tablewrap"' in html


def test_report_lezione_con_avvisi(tmp_path):
    write_report(tmp_path, ["slide 1: prova"], {"slide": 1})
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "Generata con avvisi" in html
    assert 'class="stato warn"' in html
    assert "<li>slide 1: prova</li>" in html


def test_report_classe_livrea_comune(tmp_path):
    out = tmp_path / "rc.html"
    class_report.build_html([_report_r55("Anna <b>"), _report_r55("Mario")], out)
    html = out.read_text(encoding="utf-8")
    assert report_style.REPORT_CSS in html
    assert 'class="statgrid"' in html and 'class="stat"' in html
    assert "Precisione media" in html and "Errori totali" in html
    assert 'class="tablewrap"' in html and "<thead>" in html
    assert "Anna &lt;b&gt;" in html
    assert "Report di classe — Prova_lesson" in html


def test_titolo_report_classe_escapato(tmp_path):
    r = _report_r55("Anna")
    r["lezione"] = "</title><script>alert(1)</script>"
    out = tmp_path / "rc.html"
    class_report.build_html([r], out)
    html = out.read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;/title&gt;" in html


def test_punti_deboli_solo_se_ci_sono_errori(tmp_path):
    r = _report_r55("Anna")
    r["risposte"] = [{"tipo": "quiz", "esito": True}]
    out = tmp_path / "rc.html"
    class_report.build_html([r], out)
    html = out.read_text(encoding="utf-8")
    assert "Nessun punto debole" in html
    assert "da ripassare" not in html


# --------------------------------------------------------------- hub
def test_hub_ha_il_pulsante_del_tema(tmp_path, monkeypatch):
    import start_lesson as sl
    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<h1>lezione</h1>", encoding="utf-8")
    monkeypatch.setattr(sl, "list_lessons", lambda: [lez])
    html = sl._hub_page()
    assert 'id="btnHubTheme"' in html and 'class="themebtn"' in html
    assert "ic-sun" in html and "ic-moon" in html
    assert "localStorage.setItem('panel-theme'" in html
    assert "Passa al tema chiaro" in html and "Passa al tema scuro" in html
    assert "addEventListener('storage'" in html
    assert 'id="hubtheme"' in html
    css = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
    assert ".themebtn" in css
    assert 'html[data-theme="light"] .themebtn .ic-sun{display:none}' in css
    pjs = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    assert "addEventListener('storage'" in pjs


# --------------------------------------------------------------- asset
def test_asset_della_lezione_niente_svg_o_ico():
    import start_lesson as sl
    assert sl._player_file_allowed("/assets/img/foto.gif")
    assert not sl._player_file_allowed("/assets/img/icona.svg")
    assert not sl._player_file_allowed("/assets/img/favicon.ico")


# --------------------------------------------------------------- HTTP body
@pytest.fixture
def server(monkeypatch):
    """Pannello in ascolto su porta effimera, in 127.0.0.1."""
    import panel

    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: set())
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())

    handler = functools.partial(panel.PanelHandler, directory=str(BASE))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    panel.RUNTIME_PORT = httpd.server_address[1]
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()


def _raw_headers(port, payload, timeout=2.0):
    """Invia byte grezzi e legge fino alla fine delle intestazioni.

    Il timeout e' volutamente corto: prima della correzione il server
    restava appeso su `read(-1)` e il test deve fallire, non aspettare.
    """
    s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    try:
        s.sendall(payload)
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = s.recv(4096)
            if not chunk:
                break
            data += chunk
        return data
    finally:
        s.close()


@pytest.mark.parametrize("valore", ["-1", "abc", "1.5"])
def test_content_length_malformato_rifiutato_subito(server, valore):
    req = (f"POST /api/clear_history HTTP/1.1\r\n"
           f"Host: 127.0.0.1:{server}\r\n"
           f"Content-Length: {valore}\r\n"
           f"Connection: close\r\n\r\n").encode("ascii")
    data = _raw_headers(server, req)
    assert b" 400 " in data.split(b"\r\n", 1)[0], data[:200]


def test_content_length_duplicato_e_ambiguo(server):
    req = (f"POST /api/clear_history HTTP/1.1\r\n"
           f"Host: 127.0.0.1:{server}\r\n"
           "Content-Length: 0\r\nContent-Length: 5\r\n"
           "Connection: close\r\n\r\n").encode("ascii")
    data = _raw_headers(server, req)
    assert b" 400 " in data.split(b"\r\n", 1)[0], data[:200]


def test_transfer_encoding_non_supportato(server):
    req = (f"POST /api/clear_history HTTP/1.1\r\n"
           f"Host: 127.0.0.1:{server}\r\n"
           "Transfer-Encoding: chunked\r\n"
           "Connection: close\r\n\r\n0\r\n\r\n").encode("ascii")
    data = _raw_headers(server, req)
    assert b" 400 " in data.split(b"\r\n", 1)[0], data[:200]


def test_header_server_pulito(server):
    req = (f"GET /api/stato HTTP/1.1\r\n"
           f"Host: 127.0.0.1:{server}\r\n"
           "Connection: close\r\n\r\n").encode("ascii")
    data = _raw_headers(server, req)
    assert b"Server: Lezioni\r\n" in data


# ============================================================
# Sezione originale: tests/test_restyling57.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 57: pulizia e follow-up.

- Titolo lezione in un unico punto (`common.lesson_titolo`): hub e
  rigenerazione non possono più divergere sugli slug.
- `rigenera_player` reimpagina anche i report scritti dalle versioni
  precedenti (HTML semplice) nello stile attuale, conservando voci e testi.
- Il menu del player esporta/importa la progressione in un file: dove il
  browser non conserva la memoria locale (anteprime allegato, webview
  effimere) è l'unico modo permanente di non perdere le risposte.
- Pulsanti-icona del pannello con aria-label esplicite.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))



def _lesson_dir(tmp_path, titolo="Il Sistema Solare"):
    d = tmp_path / "Prova_lesson"
    d.mkdir()
    (d / "lesson-data.js").write_text(
        'window.LESSON_DATA = {"titolo": "%s", "slides": []};\n' % titolo,
        encoding="utf-8")
    return d


def test_titolo_condiviso_tra_hub_e_rigenera(tmp_path):
    import rigenera_player
    import start_lesson as sl
    d = _lesson_dir(tmp_path)
    assert common.lesson_titolo(d) == "Il Sistema Solare"
    assert sl._titolo_lezione(d) == "Il Sistema Solare"
    assert rigenera_player._titolo(d) == "Il Sistema Solare"


def test_titolo_ripiego_slug_leggibile(tmp_path):
    d = tmp_path / "IL_SISTEMA_SOLARE_lesson"
    d.mkdir()
    assert common.lesson_titolo(d) == "IL SISTEMA SOLARE"


OLD_REPORT = (
    "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
    "<title>Report</title></head><body>"
    "<h1>✓ Lezione pronta</h1><h2>Prova_lesson</h2>"
    "<table><tr><td>slide</td><td>23</td></tr>"
    "<tr><td>quiz</td><td>8</td></tr></table>"
    "<h3>Dettagli</h3><p>VALIDAZIONE OK — nessun errore.</p>"
    "<p>Rubrica Bloom — obiettivo «auto»: quiz 8, vf 2.</p>"
    "<p>Apri <a href=\"index.html\">index.html</a> per vedere la lezione.</p>"
    "</body></html>"
)


def test_restyle_report_vecchio(tmp_path):
    d = _lesson_dir(tmp_path)
    (d / "report.html").write_text(OLD_REPORT, encoding="utf-8")
    assert common.restyle_report(d) is True
    out = (d / "report.html").read_text(encoding="utf-8")
    assert "tablewrap" in out
    assert "slide" in out and "<b>23</b>" in out
    assert "Rubrica Bloom" in out
    assert "VALIDAZIONE OK" in out
    # gia' in livrea: la seconda passata non tocca nulla
    assert common.restyle_report(d) is False


def test_restyle_report_con_errori(tmp_path):
    d = _lesson_dir(tmp_path)
    (d / "report.html").write_text(
        OLD_REPORT.replace(
            "<p>VALIDAZIONE OK — nessun errore.</p>",
            "<ul><li>quiz senza risposta corretta (slide 3)</li></ul>"),
        encoding="utf-8")
    assert common.restyle_report(d) is True
    out = (d / "report.html").read_text(encoding="utf-8")
    assert "Generata con avvisi" in out
    assert "quiz senza risposta corretta (slide 3)" in out


def test_restyle_report_assente_o_illeggibile(tmp_path):
    assert common.restyle_report(tmp_path) is False
    d = _lesson_dir(tmp_path)
    (d / "report.html").write_text("<html><body>ciao</body></html>", encoding="utf-8")
    assert common.restyle_report(d) is False
    assert (d / "report.html").read_text(encoding="utf-8") == "<html><body>ciao</body></html>"


def test_menu_progressione_nel_player(tmp_path):
    pt.write_player(tmp_path, "Prova", tema="dark")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'id="btnProgExport"' in html
    assert 'id="btnProgImport"' in html
    assert 'id="progFile"' in html
    assert 'accept=".json,application/json"' in html


def test_mainjs_esporta_importa_progressione():
    js = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
    assert "function progPayload()" in js
    assert "downloadFile('progressione.json'" in js
    assert "File di progressione non valido per questa lezione." in js
    assert "p.fp !== _progFp()" in js


def test_pannello_pulsanti_icona_con_etichetta():
    js = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    for label in ("Duplica lezione", "Rinomina lezione",
                  "Archivia lezione", "Elimina lezione"):
        assert 'aria-label="%s"' % label in js, label

# ============================================================
# Sezione originale: tests/test_restyling65.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 65: ripieghi senza color-mix per hub e pannello (Safari iOS < 16.2).

Il player aveva gia' il blocco @supports di ripiego (sez. 41): pannello e
hub no. Senza color-mix un box-shadow che lo usa dentro una lista invalida
TUTTA la dichiarazione (la scheda perdeva anche il filo d'accento), la
topbar di vetro restava senza sfondo e i token derivati (--wash) restavano
invalidi. Qui si verifica che i blocchi esistano e coprano i punti chiave.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")


def _blocco(css):
    """Il testo che segue l'ultimo `@supports not color-mix` del foglio."""
    parti = css.split("@supports not (color: color-mix(in srgb, red 50%, blue))")
    return parti[-1] if len(parti) > 1 else ""


def test_hub_ripieghi_senza_color_mix():
    b = _blocco(HUB_CSS)
    assert b, "manca il blocco @supports per l'hub"
    assert "--wash: rgba(229, 86, 111, .12)" in b
    assert "--wash2: rgba(255, 138, 61, .12)" in b
    assert ".mk { box-shadow: 0 6px 18px rgba" in b
    assert ".search:focus { box-shadow: 0 0 0 4px rgba" in b
    assert ".ic { box-shadow: 0 6px 18px rgba" in b
    assert ".empty { " in b and "::selection { background: rgba" in b


def test_pannello_ripieghi_senza_color_mix():
    b = _blocco(PANEL_CSS)
    assert b, "manca il blocco @supports per il pannello"
    assert "--wash: rgba(229, 86, 111, .12)" in b
    # la scheda tiene il filo d'accento anche senza color-mix
    assert ".card { box-shadow: inset 3px 0 0 var(--accent)," in b
    assert ".topbar { background: var(--d0); }" in b
    assert ".hero { background: linear-gradient(120deg, rgba(229, 86, 111, .30)," in b
    assert ".qrOv, #focusOv { background: var(--d-1); }" in b
    assert "button.primary { box-shadow: 0 6px 20px rgba" in b
    assert '.gentabs [role="tab"][aria-selected="true"] {' in b
    assert ".chip.ok, .chip.no, .badge.exists, .badge.link, .badge.warn {" in b

# ============================================================
# Sezione originale: tests/test_restyling66.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 66: ripieghi :focus-visible (:focus su Safari < 15.4) e LEGGIMI allineato.

- Safari iOS < 15.4 non conosce :focus-visible: player, pannello e hub hanno
  ora un blocco `@supports not selector(:focus-visible)` che ridà l'anello di
  tastiera con :focus semplice. Nel pannello serviva di piu': li' i campi
  hanno `outline:none` su :focus, quindi la tastiera perdeva il punto.
- LEGGIMI riallineato: auto-aggiornamento all'avvio del player e degli HTML
  singoli, e via `cache_max_mb` (rimossa dal codice nel giro 60, era rimasta
  nella lista dei campi di config.json).
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_ripiego_focus_visible_player():
    parti = PLAYER_CSS.split("@supports not selector(:focus-visible)")
    assert len(parti) == 2, "manca il blocco di ripiego nel player"
    b = parti[1]
    assert "button:focus" in b and "outline: 2px solid var(--text);" in b


def test_ripiego_focus_visible_pannello():
    parti = PANEL_CSS.split("@supports not selector(:focus-visible)")
    assert len(parti) == 2, "manca il blocco di ripiego nel pannello"
    b = parti[1]
    assert "input:focus" in b and "outline: 2px solid var(--ink);" in b
    assert "#lanQr:focus, #focusQr:focus" in b


def test_ripiego_focus_visible_hub():
    parti = HUB_CSS.split("@supports not selector(:focus-visible)")
    assert len(parti) == 2, "manca il blocco di ripiego nell'hub"
    b = parti[1]
    assert ".card:focus" in b and "outline: 2px solid var(--ink);" in b


def test_leggimi_allineato_al_codice():
    assert "cache_max_mb" not in LEGGIMI
    assert "riallineamento parte da solo" in LEGGIMI
    assert ".player_update.json" in LEGGIMI

# ============================================================
# Sezione originale: tests/test_restyling67.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 67: restyling "Luce & Vetro", hardening e micro-ottimizzazioni.

- nuovo layer grafico coerente su player, pannello, hub e report, con reset
  per stampa/alto contrasto/riduzione del movimento;
- header Cross-Origin-Resource-Policy su tutte le risposte dei server;
- CSP dell'hub in cache (lru_cache) per non ricalcolare gli SHA-256 a ogni
  richiesta;
- polling del pannello senza richieste sovrapposte e senza riscritture DOM
  inutili; player senza reflow forzato con prefers-reduced-motion;
- pallini del player con aria-current, immagini lazy decodificate async,
  contatore live nella ricerca dell'hub.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
START = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")


def test_restyling_presente_sulle_quattro_superfici_r67():
    from tools import report_style
    assert "restyling 67 — Luce & Vetro" in PLAYER_CSS
    assert "restyling 67 — Luce & Vetro" in PANEL_CSS
    assert "restyling 67 — Luce & Vetro" in HUB_CSS
    assert "restyling 67 — Luce & Vetro" in report_style.REPORT_CSS
    assert PLAYER_CSS.rfind("@supports not (color: color-mix") < PLAYER_CSS.find("restyling 67")


def test_reset_stampa_e_accessibilita():
    assert "padding: 0 0 18px !important" in PLAYER_CSS
    assert "@media print{" in PLAYER_CSS and "43.5" in PLAYER_CSS
    assert "@media (prefers-contrast:more)" in PANEL_CSS
    assert "@media (prefers-contrast:more)" in HUB_CSS
    assert "prefers-reduced-motion:reduce" in PANEL_CSS
    assert "backdrop-filter:none!important" in PANEL_CSS
    assert ".helpbox" not in PANEL_CSS and ".settingsgrid" not in PANEL_CSS


def test_header_corp_su_tutte_le_risposte():
    assert '"Cross-Origin-Resource-Policy", "same-origin"' in START
    blocco = START.split("def _cache_headers(self):")[1].split("def _vuole_gzip")[0]
    assert "Cross-Origin-Resource-Policy" in blocco
    assert '"cross-origin-resource-policy"' in START


def test_hub_csp_in_cache():
    import start_lesson as sl
    sl.hub_csp.cache_clear()
    html = "<html><head><style>a{}</style></head><body><script>1</script></body></html>"
    a = sl.hub_csp(html)
    b = sl.hub_csp(html)
    assert a == b and "sha256-" in a
    info = sl.hub_csp.cache_info()
    assert info.hits >= 1 and info.maxsize == 8


def test_polling_pannello_senza_sovrapposizioni():
    assert "if (refreshProg._busy) { if (force) refreshProg._again = true; return; }" in PANEL_JS
    assert "if (refresh._busy) return false;" in PANEL_JS
    assert "async function _refreshNow()" in PANEL_JS
    assert "try { return await _refreshNow(); } finally { refresh._busy = false; }" in PANEL_JS
    assert "if (t.textContent !== testo) t.textContent = testo;" in PANEL_JS


def test_player_performance_e_accessibilita():
    assert "d.setAttribute('aria-current', 'step')" in PLAYER_JS
    assert "if (REDUCED_MOTION) {" in PLAYER_JS
    assert "im.decoding = 'async';" in PLAYER_JS
    blocco = PLAYER_JS.split("// Con prefers-reduced-motion non c'e' nulla da animare")[1].split("if (s.icon)")[0]
    assert "if (REDUCED_MOTION) {" in blocco and "void box.offsetWidth;" in blocco


def test_hub_contatore_live_ricerca():
    import start_lesson as sl
    html = sl._hub_page()
    assert 'id="hubcount"' in html and 'aria-live="polite"' in html
    assert "hubcount" in html
    assert ".sr{" in HUB_CSS


# -------------------- review 67: refresh_player riporta l'esito vero
@pytest.fixture
def panel_server_r67(monkeypatch):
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


def _post_refresh(port):
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request("POST", "/api/refresh_player", body=b"{}",
                  headers={"Host": f"127.0.0.1:{port}",
                           "Content-Type": "application/json"})
        r = c.getresponse()
        return r.status, r.read()
    finally:
        c.close()


def test_refresh_player_riporta_un_fallimento(panel_server_r67, monkeypatch):
    """Prima `_post_refresh_player` rispondeva sempre ok=True "Player
    aggiornato": anche quando rigenera tornava ok=False (file falliti)."""
    import json
    import rigenera_player
    monkeypatch.setattr(rigenera_player, "rigenera",
                        lambda *a, **k: (False, "1 falliti."))
    status, body = _post_refresh(panel_server_r67)
    dato = json.loads(body)
    assert status == 200
    assert dato["ok"] is False and "falliti" in dato["error"]


def test_refresh_player_riporta_il_messaggio_di_riuscita(panel_server_r67, monkeypatch):
    import json
    import rigenera_player
    monkeypatch.setattr(rigenera_player, "rigenera",
                        lambda *a, **k: (True, "Player aggiornato in 3 lezioni. 3 HTML singoli aggiornati."))
    status, body = _post_refresh(panel_server_r67)
    dato = json.loads(body)
    assert status == 200 and dato["ok"] is True
    assert "3 HTML singoli aggiornati" in dato["messaggio"]


# ============================================================
# Sezione originale: tests/test_restyling68.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 68: restyling "Orizzonte" su player/pannello/hub/report + review.

- layer grafico "Orizzonte" compatto in coda ai quattro fogli: riusa i token
  del livello 67, ha reset di stampa (e di accessibilita' dove serve);
- player: scorciatoia Z per ingrandire il testo (il titolo del bottone A
  citava F, che apre la ricerca) e guida tastiera aggiornata;
- pannello: "/" porta alla ricerca lezioni, Esc la svuota (un solo
  ascoltatore keydown globale); polling del progresso adattivo (ogni 8 s a
  job fermo, subito a fine job); "Svuota coda" riporta l'esito nel log;
- sicurezza: header Cross-Origin-Opener-Policy su tutte le risposte e link
  dell'hub con nome codificato;
- performance: foglio dell'hub in cache per mtime.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
START = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
MARK_r68 = "restyling 68 — Orizzonte"


def _coda_r68(css):
    """Solo il layer 68 (dopo il marcatore), senza commenti."""
    assert MARK_r68 in css
    parte = css.split(MARK_r68, 1)[1]
    return re.sub(r"/\*.*?\*/", "", parte, flags=re.S)


def test_restyling_presente_sulle_quattro_superfici_r68():
    from tools import report_style
    assert MARK_r68 in PLAYER_CSS and MARK_r68 in PANEL_CSS
    assert MARK_r68 in HUB_CSS and MARK_r68 in report_style.REPORT_CSS
    # il layer 68 sta DOPO i ripieghi senza color-mix e dopo il 67
    assert PLAYER_CSS.rfind("@supports not (color: color-mix") < PLAYER_CSS.find(MARK_r68)
    assert PLAYER_CSS.find("restyling 67 — Luce & Vetro") < PLAYER_CSS.find(MARK_r68)
    assert PANEL_CSS.find("restyling 67 — Luce & Vetro") < PANEL_CSS.find(MARK_r68)
    assert HUB_CSS.find("restyling 67 — Luce & Vetro") < HUB_CSS.find(MARK_r68)


def test_css_68_compatto_con_reset_stampa():
    for css, etichetta in ((PLAYER_CSS, "player"), (PANEL_CSS, "pannello"),
                           (HUB_CSS, "hub")):
        coda = _coda_r68(css)
        assert coda.count("{") == coda.count("}"), f"graffe sbilanciate: {etichetta}"
        assert "@media print" in coda.replace(": ", ":"), f"manca il reset di stampa: {etichetta}"
        # il layer 68 non inventa token nuovi: riusa --glass-edge / --glass-edge-soft
        assert "--o-" not in coda, f"token duplicati nel layer 68: {etichetta}"
        assert "--glass-edge" in coda, f"token del 67 non riusati: {etichetta}"
    # linea d'orizzonte fissa in cima a pannello e hub; sparisce in stampa
    assert "body::before{" in _coda_r68(PANEL_CSS)
    assert "body::before{display:none!important}" in _coda_r68(PANEL_CSS)
    assert "body::before{display:none}" in _coda_r68(PANEL_CSS)  # forced-colors
    assert "body::after{" in _coda_r68(HUB_CSS)
    assert "body::after,.grid .card::before,.grid .card::after{display:none!important}" in _coda_r68(HUB_CSS)
    # nell'hub la linea d'orizzonte resta anche con trasparenza ridotta
    # (e' un gradiente pieno, non un effetto di trasparenza)
    assert "prefers-reduced-transparency" not in _coda_r68(HUB_CSS)
    # il player conserva le safe-area di iPhone nella testata rifatta
    assert "calc(9px + env(safe-area-inset-top))" in _coda_r68(PLAYER_CSS)
    # sulla copertina l'elenco moduli e' allineato a sinistra, non centrato riga per riga
    assert "#slide.cover ul{text-align:left}" in _coda_r68(PLAYER_CSS)
    assert "@media (max-width:760px)" in _coda_r68(PLAYER_CSS)
    from tools import report_style
    coda = report_style.REPORT_CSS.split(MARK_r68, 1)[1]
    assert coda.count("{") == coda.count("}")
    assert "@media print" in coda
    assert ".top::before{display:none}" in re.sub(r"\s+", "", coda)
    assert ".stato::before{" in coda


def test_player_scorciatoia_z_e_guida():
    assert "function cycleZoom()" in PLAYER_JS
    assert "if (btnZoom) btnZoom.onclick = cycleZoom;" in PLAYER_JS
    assert "(e.key === 'z' || e.key === 'Z')" in PLAYER_JS
    assert "cycleZoom();" in PLAYER_JS
    # la guida e il titolo del bottone non citano più F per lo zoom
    assert "Dimensione del testo (Z)" in TEMPLATE
    assert '<span class="kkey">Z</span><span>testo più grande / normale</span>' in TEMPLATE
    assert "Dimensione del testo (F)" not in TEMPLATE
    assert 'SHELL_VERSION = "67"' in TEMPLATE


def test_pannello_scorciatoia_ricerca_e_polling_adattivo():
    # un solo ascoltatore keydown globale: la scorciatoia sta in quello storico
    assert PANEL_JS.count("document.addEventListener('keydown'") == 1
    assert "e.key === '/' && !modale" in PANEL_JS
    assert "t !== 'INPUT' && t !== 'TEXTAREA' && t !== 'SELECT'" in PANEL_JS
    assert "e.target.id === 'lessonSearch'" in PANEL_JS
    assert "async function refreshProg(force)" in PANEL_JS
    assert "if (!force && !busy && Date.now() < _progNext) return;" in PANEL_JS
    assert "_progNext = p.job_running ? 0 : Date.now() + 8000;" in PANEL_JS
    assert "refreshProg(true);   // stato finale della fase" in PANEL_JS
    # il contratto storico del polling resta (la richiesta forzata non si perde)
    assert "if (refreshProg._busy) { if (force) refreshProg._again = true; return; }" in PANEL_JS
    assert "if (visibile()) refreshProg();" in PANEL_JS


def test_pannello_svuota_coda_riporta_esito():
    assert "await pfetch('/api/cancel_queue', { method: 'POST' });" not in PANEL_JS
    assert "const j = await api('cancel_queue', { method: 'POST' });" in PANEL_JS
    assert "coda svuotata" in PANEL_JS and "catch (e) { addLog(['✗ ' + e.message], true); }" in PANEL_JS


def test_header_coop_su_tutte_le_risposte():
    assert '"Cross-Origin-Opener-Policy", "same-origin"' in START
    blocco = START.split("def _cache_headers(self):")[1].split("def _vuole_gzip")[0]
    assert "Cross-Origin-Opener-Policy" in blocco
    assert '"cross-origin-opener-policy"' in START


@pytest.fixture
def quiet_server(tmp_path):
    import start_lesson
    (tmp_path / "index.html").write_text("<!DOCTYPE html><title>x</title>ok", encoding="utf-8")
    handler = functools.partial(start_lesson._QuietHandler, directory=str(tmp_path))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_risposta_ha_coop_senza_duplicati(quiet_server):
    c = http.client.HTTPConnection("127.0.0.1", quiet_server, timeout=10)
    try:
        c.request("GET", "/index.html")
        r = c.getresponse()
        r.read()
        nomi = [k.lower() for k, _ in r.getheaders()]
        vals = {k.lower(): v for k, v in r.getheaders()}
    finally:
        c.close()
    assert r.status == 200
    assert vals.get("cross-origin-opener-policy") == "same-origin"
    assert vals.get("cross-origin-resource-policy") == "same-origin"
    assert not [n for n in set(nomi) if nomi.count(n) > 1]


def test_hub_css_in_cache_per_mtime(tmp_path, monkeypatch):
    import os

    import start_lesson as sl
    f = tmp_path / "hub.css"
    f.write_text("/* uno */ a{}", encoding="utf-8")
    monkeypatch.setattr(sl, "_HUB_CSS_FILE", f)
    monkeypatch.setattr(sl, "_HUB_CSS_CACHE", {"mtime": None, "css": ""})
    prima = sl._hub_css()
    assert prima == "/* uno */ a{}" and sl._HUB_CSS_CACHE["mtime"] is not None
    # seconda lettura: stesso oggetto dalla cache, senza rileggere il disco
    assert sl._hub_css() is prima
    # se il file cambia (mtime nuovo) la cache si aggiorna
    f.write_text("/* due */ b{color:red}", encoding="utf-8")
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    assert sl._hub_css() == "/* due */ b{color:red}"
    # il foglio reale contiene il layer 68
    monkeypatch.undo()
    assert MARK_r68 in sl._hub_css()


def test_hub_link_codifica_il_nome(tmp_path, monkeypatch):
    import start_lesson as sl
    lez = tmp_path / "Lezione con spazi_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<h1>x</h1>", encoding="utf-8")
    monkeypatch.setattr(sl, "list_lessons", lambda: [lez])
    html = sl._hub_page()
    assert 'href="/Lezione%20con%20spazi_lesson/index.html"' in html
    assert "Lezione con spazi_lesson/index.html" not in html.split("href=")[1].split('"')[1]

# ============================================================
# Sezione originale: tests/test_restyling69.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 69: restyling "Faro", pulizia e micro-ottimizzazioni.

- layer 69 coerente su player, pannello, hub e report: trave di luce
  diagonale, fascio d'accento breve, angoli più netti; reset di stampa e
  nessuna animazione nuova (il resto resta ai livelli 67-68);
- rimossi i token CSS rimasti senza uso (--r-hero, --r-xl, --panel-bg1,
  --r-xs, --wash2 del pannello, --shadow-deep dell'hub);
- stampa del player: immagini caricate in modo pigro e decodificate async;
- hub: Esc svuota la ricerca; PIN docente: pausa dopo troppi tentativi
  sbagliati (test in test_panel_http).
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
START = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
MARK_r69 = "restyling 69 — Faro"


def _coda_r69(css):
    assert MARK_r69 in css
    parte = css.split(MARK_r69, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return re.sub(r"/\*.*?\*/", "", parte, flags=re.S)


def _senza_commenti_r69(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def test_restyling_presente_sulle_quattro_superfici_r69():
    from tools import report_style
    for css in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _coda_r69(css)
        assert coda.count("{") == coda.count("}"), "graffe sbilanciate nel layer 69"
        assert "@media print" in coda
        # il layer 69 non aggiunge color-mix (compatibile iOS < 16.2) ne'
        # animazioni (niente lavoro extra sul telefono)
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda


def test_reset_stampa_e_accessibilita_del_layer_69():
    coda = _coda_r69(PLAYER_CSS)
    assert "border-radius:26px" in coda
    assert "padding:40px 46px 44px" in coda
    assert "@media (forced-colors:active)" in coda
    assert "header{margin:0;border:0;border-radius:0}" in coda
    assert "body{background:#fff;background-image:none}" in coda
    assert "body::before{" in _coda_r69(PANEL_CSS)
    assert "body::before{display:none!important}" in _coda_r69(PANEL_CSS)
    assert "body::after{" in _coda_r69(HUB_CSS)
    from tools import report_style
    assert ".top::before{display:none}" in _coda_r69(report_style.REPORT_CSS)


def test_token_css_tutti_usati():
    def definiti(css):
        return set(re.findall(r"(--[A-Za-z][\w-]*)\s*:", _senza_commenti_r69(css)))

    def mancanti(css, consumatori):
        blob = "\n".join(consumatori)
        return sorted(v for v in definiti(css)
                      if not re.search(r"var\(\s*" + re.escape(v) + r"\b", blob))

    assert mancanti(PLAYER_CSS, [PLAYER_CSS, TEMPLATE, PLAYER_JS]) == []
    assert mancanti(PANEL_CSS, [PANEL_CSS, PANEL_HTML, PANEL_JS]) == []
    assert mancanti(HUB_CSS, [HUB_CSS, START]) == []
    from tools import report_style
    assert mancanti(report_style.REPORT_CSS, [report_style.REPORT_CSS]) == []


def test_shell_version_e_stampa_immagini():
    assert 'SHELL_VERSION = "67"' in TEMPLATE
    assert ('<img alt="" loading="lazy" decoding="async" '
            'style="max-width:100%"') in PLAYER_JS


def test_hub_esc_svuota_la_ricerca():
    assert "if(e.key==='Escape'&&q.value)" in START
    assert "q.dispatchEvent(new Event('input'))" in START

# ============================================================
# Sezione originale: tests/test_restyling70.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 70: review e rifiniture dopo "Orizzonte e Faro".

- Nel percorso focus (?attivita=N) la tastiera ignorava Z (dimensione del
  testo) e Ctrl+Alt+T (alto contrasto): sono strumenti di accessibilita' e
  restano attivi come nel percorso normale.
- refreshProg(true) — chiamato a fine job e al ritorno in primo piano — veniva
  ignorato se un poll era ancora in volo: la lettura forzata ora si segna
  (`_again`) e parte appena la precedente si chiude, cosi' lo stato finale
  della fase non arriva con fino a 8 s di ritardo.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")


def test_focus_consente_zoom_e_contrasto():
    blocco = PLAYER_JS.split("if (FOCUS) {")[1].split(
        "if (e.key === 'ArrowRight' && !inField) { go(cur + 1);")[0]
    assert "cycleZoom()" in blocco
    assert "toggleContrast()" in blocco


def test_refreshprog_forzato_non_si_perde():
    assert "if (refreshProg._busy) { if (force) refreshProg._again = true; return; }" in PANEL_JS
    assert "if (refreshProg._again) { refreshProg._again = false; refreshProg(true); }" in PANEL_JS

# ============================================================
# Sezione originale: tests/test_restyling77.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 77: restyling "Inchiostro" su player/pannello/hub/report + review.

- layer grafico "Inchiostro" in coda ai quattro fogli: titoli con grazie,
  superfici piatte, filetti d'accento, angoli compatti; nessun color-mix o
  animazione nuovi (compatibilita' iPhone e costo zero sul telefono);
- performance: via backdrop-filter da testata pannello/hub/player e griglia
  di puntini fissa del player; documento del pannello e indice dell'hub
  compressi con gzip quando il browser lo accetta;
- iPhone: il layer 77 dell'hub rimette le aree sicure del notch (env) nei
  padding del corpo, che il layer 69 aveva sovrascritto;
- robustezza: load_config cache per nanosecondi e restituisce una copia;
  POST con JSON che non e' un oggetto rifiutata con 400 parlante.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
MARK_r77 = "restyling 77 — Inchiostro"
MARK_HUB_r77 = "restyling 77 — Inchiostro"


def _layer_r77(css, mark=MARK_r77):
    assert mark in css
    parte = css.split(mark, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return re.sub(r"/\*.*?\*/", "", parte, flags=re.S)


def test_restyling_presente_sulle_quattro_superfici_r77():
    from tools import report_style
    for css, mark in ((PLAYER_CSS, MARK_r77), (PANEL_CSS, MARK_r77),
                      (HUB_CSS, MARK_HUB_r77), (report_style.REPORT_CSS, MARK_r77)):
        coda = _layer_r77(css, mark)
        assert coda.count("{") == coda.count("}"), "graffe sbilanciate nel layer 77"
        assert "@media print" in coda
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
    # titoli con grazie su tutte le superfici (tranne il report, dove stanno
    # nelle regole di h1/h2)
    assert "Georgia" in _layer_r77(PLAYER_CSS)
    assert "Georgia" in _layer_r77(PANEL_CSS)
    assert "Georgia" in _layer_r77(HUB_CSS)
    assert "Georgia" in _layer_r77(report_style.REPORT_CSS)


def test_identita_editoriale_e_reset():
    coda = _layer_r77(PLAYER_CSS)
    assert "border-radius:14px" in coda  # slide di carta
    assert "#slide.cover{\n  padding:56px 40px 60px;" in coda
    assert "align-items:flex-start;text-align:left;" in coda
    assert "background:none;color:var(--text);-webkit-text-fill-color:var(--text);" in coda
    assert "@media (forced-colors:active)" in coda
    assert "header{\n    margin:0;border:0;border-bottom:1px solid #ddd;border-radius:0;" in coda
    coda = _layer_r77(PANEL_CSS)
    assert "border-top:2px solid var(--accent)" in coda
    assert "@media (forced-colors:active){body::before{display:none}}" in coda
    assert "body::before{display:none!important}" in coda
    coda = _layer_r77(HUB_CSS)
    assert "border-left:3px solid var(--accent)" in coda
    from tools import report_style
    coda = _layer_r77(report_style.REPORT_CSS)
    assert ".top::before{display:none}" in coda
    assert "thead th{" in coda


def test_performance_via_blur_e_puntini():
    coda = _layer_r77(PLAYER_CSS)
    assert "backdrop-filter:none;-webkit-backdrop-filter:none;" in coda
    assert "body::after{display:none}" in coda
    assert "will-change:auto" in coda
    for css in (PANEL_CSS, HUB_CSS):
        assert "backdrop-filter:none;-webkit-backdrop-filter:none;" in _layer_r77(css)


def test_hub_aree_sicure_rimesse_nel_layer_77():
    coda = _layer_r77(HUB_CSS)
    assert ("padding:calc(30px + env(safe-area-inset-top)) "
            "calc(18px + env(safe-area-inset-right)) "
            "calc(58px + env(safe-area-inset-bottom)) "
            "calc(18px + env(safe-area-inset-left));") in coda
    assert ("padding:calc(22px + env(safe-area-inset-top)) "
            "calc(12px + env(safe-area-inset-right)) "
            "calc(44px + env(safe-area-inset-bottom)) "
            "calc(12px + env(safe-area-inset-left))") in coda


def test_nessuna_regola_base_duplicata_dai_layer():
    pulito = re.sub(r"/\*.*?\*/", "", PANEL_CSS, flags=re.S)
    for sel in (r"^\.card\{", r"^\.mk\{", r"^\.upzone\{", r"^#log\{"):
        assert len(re.findall(sel, pulito, flags=re.M)) == 1, sel
    pulito = re.sub(r"/\*.*?\*/", "", PLAYER_CSS, flags=re.S)
    for sel in (r"^#pfill \{", r"^\.opt \{", r"^\.callout \{"):
        assert len(re.findall(sel, pulito, flags=re.M)) == 1, sel


def test_shell_version_e_titoli_con_grazie():
    assert 'SHELL_VERSION = "67"' in TEMPLATE
    assert '--font-display:Georgia' in PLAYER_CSS


# ------------------------------------------------------- gzip documento pannello
@pytest.fixture
def panel_server_r77(monkeypatch):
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


def _get_r77(port, path, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request("GET", path, headers=headers or {})
        r = c.getresponse()
        body = r.read()
        vals = {k.lower(): v for k, v in r.getheaders()}
        nomi = [k.lower() for k, _ in r.getheaders()]
        return r.status, body, vals, nomi
    finally:
        c.close()


def test_pannello_html_compresso_con_gzip(panel_server_r77):
    import panel
    status, body, vals, nomi = _get_r77(panel_server_r77, "/",
                                    {"Accept-Encoding": "gzip"})
    assert status == 200
    assert vals.get("content-encoding") == "gzip"
    assert vals.get("vary") == "Accept-Encoding"
    assert int(vals["content-length"]) == len(body)
    assert not [n for n in set(nomi) if nomi.count(n) > 1]
    html = gzip.decompress(body).decode("utf-8")
    assert html == panel.PANEL_HTML
    # senza gzip: testo semplice, stessa pagina
    status, body2, vals2, _ = _get_r77(panel_server_r77, "/")
    assert status == 200 and "content-encoding" not in vals2
    assert body2.decode("utf-8") == panel.PANEL_HTML


# --------------------------------------------------------------- gzip hub
def test_hub_html_compresso_con_gzip(tmp_path):
    import start_lesson as sl

    pagina = ("<!DOCTYPE html><html><head><style>body{color:#111}</style>"
              "</head><body><p>hub di prova</p>"
              "<script>1</script></body></html>")

    class Hub(sl._HubBaseHandler):
        hub_html = pagina
        allowed = frozenset()

    handler = functools.partial(Hub, directory=str(tmp_path))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    try:
        status, body, vals, nomi = _get_r77(port, "/", {"Accept-Encoding": "gzip"})
        assert status == 200
        assert vals.get("content-encoding") == "gzip"
        assert vals.get("vary") == "Accept-Encoding"
        assert int(vals["content-length"]) == len(body)
        assert gzip.decompress(body).decode("utf-8") == pagina
        assert "sha256-" in vals.get("content-security-policy", "")
        assert not [n for n in set(nomi) if nomi.count(n) > 1]
        # HEAD: stesse intestazioni, nessun corpo
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            c.request("HEAD", "/", headers={"Accept-Encoding": "gzip"})
            r = c.getresponse()
            assert r.status == 200
            assert r.getheader("Content-Encoding") == "gzip"
            assert r.read() == b""
        finally:
            c.close()
    finally:
        httpd.shutdown()
        httpd.server_close()


# ------------------------------------------------------- json e configurazione
def test_read_json_body_rifiuta_non_oggetto():
    import panel

    class Headers:
        n = "2"

        def get_all(self, _k):
            return [self.n]

    h = panel.PanelHandler.__new__(panel.PanelHandler)
    h.headers = Headers()
    h.rfile = io.BytesIO(b"[]")
    with pytest.raises(ValueError, match="Corpo JSON non valido"):
        h._read_json_body()
    h.headers.n = "7"
    h.rfile = io.BytesIO(b'{"a":1}')
    assert h._read_json_body() == {"a": 1}


def test_load_config_cache_ns_e_copia(tmp_path, monkeypatch):
    import common
    monkeypatch.setattr(common, "BASE", tmp_path)
    monkeypatch.setattr(common, "_CFG_CACHE", None)
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text('{"theme": "light"}', encoding="utf-8")
    primo = common.load_config()
    assert primo["theme"] == "light"
    # chi chiama puo' modificare il proprio dizionario senza sporcare la cache
    primo["theme"] = "dark"
    assert common.load_config()["theme"] == "light"
    # riscrittura ravvicinata (stesso secondo): il mtime in ns la vede
    import os
    cfg_file.write_text('{"theme": "dark"}', encoding="utf-8")
    st = cfg_file.stat()
    os.utime(cfg_file, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    assert common.load_config()["theme"] == "dark"

# ============================================================
# Sezione originale: tests/test_restyling78.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 78: restyling "Inchiostro, finiture" + review e follow-up.

- layer 78 in coda ai quattro fogli: attività con filetto d'accento a
  sinistra, opzioni e flashcard piatte, mappa e pallini senza bagliori,
  tessere e frecce squadrate; niente color-mix o animazioni nuove;
- performance: via le due animazioni infinite rimaste (icona che fluttua nel
  player, medaglia del riepilogo) e il pulsante di stato del pannello che
  animava box-shadow a ogni frame (repaint continuo);
- accessibilita': terra principale dichiarata su pannello (role=main) e hub
  (<main class="grid">); il tasto "/" porta alla ricerca dell'hub;
- test: contiene anche le verifiche dei contratti dei giri precedenti.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
START = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
MARK_r78 = "restyling 78 — Inchiostro, finiture"
MARK_HUB_r78 = "restyling 78 — Inchiostro, finiture"


def _layer_r78(css, mark=MARK_r78):
    assert mark in css
    parte = css.split(mark, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return re.sub(r"/\*.*?\*/", "", parte, flags=re.S)


def test_restyling_78_presente_sulle_quattro_superfici():
    from tools import report_style
    for css, mark in ((PLAYER_CSS, MARK_r78), (PANEL_CSS, MARK_r78),
                      (HUB_CSS, MARK_HUB_r78), (report_style.REPORT_CSS, MARK_r78)):
        coda = _layer_r78(css, mark)
        assert coda.count("{") == coda.count("}"), "graffe sbilanciate nel layer 78"
        assert "@media print" in coda
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda


def test_finiture_player_piatte():
    coda = _layer_r78(PLAYER_CSS)
    assert "#slide .classify{border-left:3px solid var(--accent)}" in coda
    assert ".flash::before, #slide .classify::before{display:none}" in coda
    assert ".opt{background:var(--card);box-shadow:none}" in coda
    assert ".opt.correct:hover{background:rgba(40,180,100,.12);border-color:var(--ok)}" in coda
    assert ".opt.wrong:hover{background:rgba(230,70,70,.10);border-color:var(--ko)}" in coda
    assert ".fcard .fcfront{background:var(--card)}" in coda
    assert "#dots button.done.on{background-image:none;background-color:var(--accent)}" in coda
    assert "#map .stico{border-radius:8px;background:var(--card);border:1px solid var(--hair);box-shadow:none}" in coda
    assert "@media (forced-colors:active)" in coda


def test_finiture_pannello_hub_report():
    coda = _layer_r78(PANEL_CSS)
    assert ".ltile{border-radius:6px;background:var(--accent);box-shadow:none;" in coda
    assert ".chip{border-radius:6px;background:var(--card2)}" in coda
    assert "#deps .chip{border-radius:6px}" in coda
    assert ".bigbtn{border-radius:10px;background:var(--accent);box-shadow:none;filter:none}" in coda
    coda = _layer_r78(HUB_CSS)
    assert ".grid .card::after{\n  width:26px;height:26px;border-radius:6px;" in coda
    assert ".grid .card:hover{transform:none}" in coda
    from tools import report_style
    coda = _layer_r78(report_style.REPORT_CSS)
    assert "li::marker{color:var(--accent)}" in coda


def test_animazioni_infinite_rimosse():
    # l'icona della slide e la medaglia del riepilogo non fluttuano piu'
    assert "floaty" not in PLAYER_CSS
    assert "animation: rise .5s both;" in PLAYER_CSS
    # la pillola di stato del pannello non anima box-shadow a ogni frame
    assert "statusPulse" not in PANEL_CSS
    assert "@keyframes statusPulse" not in PANEL_CSS


def test_terra_principale_e_scorciatoia_hub():
    assert '<div class="wrap" role="main">' in PANEL_HTML
    import start_lesson as sl
    html = sl._hub_page()
    assert '<main class="grid">' in html and "</main>" in html
    assert 'aria-keyshortcuts="/"' in html
    assert "Premi / per cercare" in html
    assert ("if(e.key==='/'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&document.activeElement!==q){"
            in START)
    assert "e.preventDefault();q.focus();}});" in START
    # la pagina di errore ha lo stesso riferimento principale
    err = sl._error_page(404, "Non trovata")
    assert '<main class="grid">' in err and "</main>" in err


def test_hub_scorciatoia_non_rompe_esc_e_csp():
    import start_lesson as sl
    html = sl._hub_page()
    # i contratti dei giri scorsi restano validi
    assert "if(e.key==='Escape'&&q.value)" in html
    assert "q.dispatchEvent(new Event('input'))" in html
    csp = sl.hub_csp(html)
    assert "sha256-" in csp and "'unsafe-inline'" not in csp

# ============================================================
# Sezione originale: tests/test_restyling79.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 79: "Inchiostro" sulle ultime superfici + review e follow-up.

- livrea editoriale anche nei fogli di stampa del player (report studente e
  versione stampabile), nel ripiego iPhone, nelle pagine di errore del player
  e dello ZIP, e nella GUI classica tkinter (bottoni piatti, "Genera" d'accento);
- performance: documento del pannello e indice dell'hub compressi una volta
  sola e riusati dalla cache (prima si ricomprimevano a ogni caricamento);
- robustezza: un Range con cifre enormi non fa piu' esplodere il server;
- pulizia: via la guardia morta PIN_CLASSE dal registro delle rotte;
- follow-up: nell'hub il tasto Invio apre la prima lezione visibile.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
APP_SRC = (BASE / "src" / "app.py").read_text(encoding="utf-8")
ZIP_SRC = (BASE / "tools" / "export_zip.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def test_stampe_del_player_in_livrea():
    # report studente ("stampa")
    report = PLAYER_JS.split("function exportReport(kind)")[1].split("\nfunction ")[0]
    assert "font-family:Georgia,serif" in report
    assert "border-bottom:2px solid #e5566f" in report
    assert "background:#e5566f" in report
    assert "border-radius:8px" in report
    assert "linear-gradient(135deg,#e5566f" not in report
    # versione stampabile dell'intera lezione
    stampa = PLAYER_JS.split("function printLesson()")[1].split("const _bPrnt")[0]
    assert "Georgia" in stampa
    assert "background:#e5566f" in stampa
    assert "border-radius:8px" in stampa
    assert "border-radius:999px" not in stampa
    assert "linear-gradient(135deg,#e5566f,#ff8a3d)" not in stampa
    assert "#e5566f" in stampa


def test_pagine_errore_del_player_in_livrea():
    assert "⚠ Pagina non aggiornata" in PLAYER_JS
    assert "⚠ Dati della lezione non trovati" in PLAYER_JS
    assert PLAYER_JS.count("font-family:Georgia,serif") >= 2
    assert PLAYER_JS.count("background:#e5566f") >= 2
    assert "font-family:sans-serif" not in PLAYER_JS


def test_ripiego_iphone_in_livrea():
    from tools import export_single
    css = export_single._IPH_FALLBACK_CSS
    assert "Georgia" in css
    assert "border-radius:999px" not in css
    assert "border-left:3px solid #e5566f" in css
    assert "var(--card,#131e30)" in css
    assert "#slide:has(> .iph-fallback){animation:none}" in css


def test_errore_dello_zip_in_livrea():
    assert "Georgia" in ZIP_SRC
    assert "#ff9db0" in ZIP_SRC


def test_gui_classica_piatta():
    # Restyling 100 "Rinascita": anche la GUI tkinter usa il grotesk di sistema
    assert 'FONT_DISPLAY = ("Segoe UI", 15, "bold")' in APP_SRC
    assert "_BTN_ACCENT = dict(_BTN" in APP_SRC
    assert "(_BTN_ACCENT if key == \"build\" else _BTN)" in APP_SRC
    assert 'relief="flat"' in APP_SRC
    assert 'cursor="hand2"' in APP_SRC
    assert 'text="Generatore lezioni"' in APP_SRC


def test_documento_pannello_compresso_una_volta():
    import panel
    panel._gz_doc.cache_clear()
    doc = b"<html><body>" + b"x" * 4000 + b"</body></html>"
    primo = panel._gz_doc(doc)
    secondo = panel._gz_doc(doc)
    assert primo is not None and primo is secondo
    assert gzip.decompress(primo) == doc
    assert panel._gz_doc(b"corto") is None
    assert panel._gz_doc.cache_info().hits >= 1


def test_hub_compresso_e_csp_in_cache():
    import start_lesson as sl
    sl._hub_payload.cache_clear()
    html = "<!DOCTYPE html><html><body><p>prova " + "y" * 3000 + "</p></body></html>"
    body, gz, csp = sl._hub_payload(html)
    assert body == html.encode("utf-8")
    assert gz is not None and gzip.decompress(gz) == body
    assert "'sha256-" in csp or "script-src 'self'" in csp
    assert sl._hub_payload(html) == (body, gz, csp)
    assert sl._hub_payload.cache_info().hits >= 1


def test_range_con_cifre_enormi_non_esplode(tmp_path):
    import start_lesson as sl
    (tmp_path / "a.mp3").write_bytes(b"x" * 10)
    srv = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(sl._RangeHandler, directory=str(tmp_path)))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/a.mp3", headers={"Range": "bytes=" + "9" * 5000 + "-"})
        r = c.getresponse()
        corpo = r.read()
        assert r.status == 200 and corpo == b"x" * 10
        c.request("GET", "/a.mp3", headers={"Range": "bytes=100-200"})
        r = c.getresponse()
        r.read()
        assert r.status == 416
        c.close()
    finally:
        srv.shutdown()
        srv.server_close()


def test_guardia_morta_rimossa_dal_registro():
    from tools import panel_routes
    assert not hasattr(panel_routes, "PIN_CLASSE")
    assert panel_routes.PUBBLICA == "pubblica"
    assert all(r.guardia == panel_routes.LOCALHOST
               for r in panel_routes.GET_ROUTES.values())
    assert all(r.guardia == panel_routes.LOCALHOST
               for r in panel_routes.POST_ROUTES.values())


def test_hub_invio_apre_la_prima_lezione():
    import start_lesson as sl
    html = sl._hub_page()
    assert "if(e.key==='Enter')" in html
    assert ".grid .card:not([hidden])" in html
    assert "v2.click()" in html
    # Esc e ricerca restano al loro posto
    assert "if(e.key==='Escape'&&q.value)" in html
    csp = sl.hub_csp(html)
    assert "'sha256-" in csp and "unsafe-inline" not in csp
    assert "Invio" in LEGGIMI or "Restyling 79" in LEGGIMI

# ============================================================
# Sezione originale: tests/test_restyling81.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 81: \"Penna\" — rifinitura tipografica e accessibilità.

- selezione d'accento, contorno di focus visibile, numeri tabulari per
  punteggi e contatori, scorrimento fluido che rispetta la preferenza di
  riduzione del movimento;
- nessuna animazione nuova (compatibilità iPhone invariata).
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")
MARK_r81 = "81 · Penna"


def _layer_r81(css, mark=MARK_r81):
    assert mark in css
    parte = css.split(mark, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return parte


def test_layer_penna_presente_e_pulito():
    coda = _layer_r81(PLAYER_CSS)
    assert coda.count("{") == coda.count("}")
    assert "::selection{background:rgba(229,86,111,.24)}" in coda
    assert ":focus-visible{outline:2px solid var(--accent,#e5566f);outline-offset:2px}" in coda
    assert ".num,.dot,#dots button{font-variant-numeric:tabular-nums}" in coda
    assert "html{scroll-behavior:smooth}" in coda
    assert "@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}}" in coda
    assert "color-mix" not in coda
    assert "@keyframes" not in coda and "animation" not in coda
    assert "--o-" not in coda


def test_stampa_presente_nel_codino():
    coda = PLAYER_CSS.split("restyling 69 — Faro", 1)[1]
    assert "@media print" in coda


def test_leggimi_menziona_penna():
    assert "Restyling 81" in LEGGIMI and "Penna" in LEGGIMI

# ============================================================
# Sezione originale: tests/test_restyling82.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 82: "Carta" — rifinitura leggibile, review, performance e sicurezza.

- finitura di carta su player, pannello, hub e report: crenatura tipografica,
  comandi tattili piu' comodi, bordi rinforzati con piu' contrasto richiesto,
  collegamenti leggibili in stampa;
- performance: l'hub legge una sola volta la data di ogni lezione;
- sicurezza: i collegamenti simbolici non fanno uscire dalla cartella servita
  ne' finiscono nello ZIP di esportazione;
- follow-up: dalla lezione servita via HTTP si torna alla pagina iniziale.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
START = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
PANEL = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
ZIP_SRC = (BASE / "tools" / "export_zip.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


def _layer_r82(css, mark="82 · Carta"):
    assert mark in css
    parte = css.split(mark, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return parte


def test_carta_sul_player_senza_vincoli_vietati():
    coda = _layer_r82(PLAYER_CSS)
    assert coda.count("{") == coda.count("}")
    assert "font-kerning:normal" in coda
    assert "text-rendering:optimizeLegibility" in coda
    assert "@media (pointer:coarse)" in coda
    assert "min-height:44px" in coda
    assert "@media (prefers-contrast:more)" in coda
    assert "@media print" in coda
    assert "color-mix" not in coda
    assert "@keyframes" not in coda and "animation" not in coda
    assert "--o-" not in coda


def test_carta_sugli_altri_fogli():
    for css, mark in ((HUB_CSS, "restyling 82 — Carta"),
                      (PANEL_CSS, "restyling 82 — Carta")):
        coda = _layer_r82(css, mark)
        assert coda.count("{") == coda.count("}")
        assert "font-kerning:normal" in coda
        assert "@media (prefers-contrast:more)" in coda
        assert "@media print" in coda
        assert "a{color:inherit!important;text-decoration:underline}" in coda
    from tools import report_style
    coda = _layer_r82(report_style.REPORT_CSS, "restyling 82 — Carta")
    assert coda.count("{") == coda.count("}")
    assert "font-kerning:normal" in coda
    assert "@media print" in coda
    assert "a{color:inherit!important;text-decoration:underline}" in coda


def test_hub_legge_una_sola_volta_la_data():
    assert "recenti = {}" in START
    assert "if p in recenti:" in START
    assert "recenti[p] = ts" in START


def test_albero_legge_una_sola_volta_lo_stat():
    assert "import stat\n" in PANEL
    assert "stat.S_ISDIR(st.st_mode)" in PANEL
    assert "e.is_dir(follow_symlinks=False)" not in PANEL


def test_translate_path_blocca_i_symlink(tmp_path):
    import start_lesson
    radice = tmp_path / "radice"
    radice.mkdir()
    dentro = radice / "ok.txt"
    dentro.write_text("ok", encoding="utf-8")
    fuori = tmp_path / "segreto.txt"
    fuori.write_text("segreto", encoding="utf-8")
    collegamento = radice / "link.txt"
    try:
        os.symlink(fuori, collegamento)
    except (OSError, NotImplementedError):
        pytest.skip("collegamenti simbolici non disponibili")
    h = object.__new__(start_lesson._QuietHandler)
    h.directory = str(radice)
    assert h.translate_path("/ok.txt").endswith("ok.txt")
    assert h.translate_path("/link.txt").endswith("__fuori_radice__")


def test_zip_non_segue_i_symlink():
    assert "if f.is_file() and not f.is_symlink():" in ZIP_SRC


def test_followup_pagina_iniziale():
    assert 'id="btnHome" hidden' in TEMPLATE
    assert "function homeLink()" in PLAYER_JS
    assert "location.pathname.split('/').filter(Boolean).length < 2" in PLAYER_JS
    assert "location.href = '/'" in PLAYER_JS
    assert "Pagina iniziale" in TEMPLATE


def test_leggimi_menziona_carta():
    assert "Restyling 82" in LEGGIMI and "Carta" in LEGGIMI

# ============================================================
# Sezione originale: tests/test_restyling87.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 87: restyling "Vetro" — superfici traslucide, angoli dolci, ombre morbide.

- layer 87 coerente su player, pannello, hub e report: backdrop-filter
  prefissato, nessuna animazione, nessun color-mix nel layer;
- parentesi bilanciate, @media print presente, niente --o-;
- token usati, niente prefers-reduced-transparency nell'hub.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")
MARK_r87 = "restyling 87 — Vetro"


def _coda_r87(css):
    assert MARK_r87 in css
    parte = css.split(MARK_r87, 1)[1]
    if "*/" in parte:
        parte = parte.split("*/", 1)[1]
    return re.sub(r"/\*.*?\*/", "", parte, flags=re.S)


def _senza_commenti_r87(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def test_restyling_presente_sulle_quattro_superfici_r87():
    for css in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _coda_r87(css)
        assert coda.count("{") == coda.count("}"), "graffe sbilanciate nel layer 87"
        assert "@media print" in coda
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda


def test_backdrop_filter_prefissato():
    for css in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _coda_r87(css)
        assert coda.count("-webkit-backdrop-filter") >= coda.count("backdrop-filter") - coda.count("-webkit-backdrop-filter"), "backdrop-filter non prefissato"


def test_no_o_token():
    for css in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _coda_r87(css)
        assert "--o-" not in coda


def test_hub_no_prefers_reduced_transparency():
    assert "prefers-reduced-transparency" not in _coda_r87(HUB_CSS)


def test_leggimi_menziona_vetro():
    assert "Restyling 87" in LEGGIMI and "Vetro" in LEGGIMI

# ============================================================
# Sezione originale: tests/test_restyling88.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 88: restyling "Quarzo" + review + follow-up.

- layer 88 sui quattro fogli: superfici piene, raggi generosi, testata e
  navigazione staccate, niente sfocature residue dal layer 87, niente nuovi
  token o color-mix, stampa azzerata;
- review: consegna FIFO atomica in JobManager (niente scavalcamenti tra il
  finally di un job e run_next), cache di load_config legata anche agli
  override d'ambiente, impostazioni che svuotano subito le cache del pannello,
  _flog serializzato e atomico, porta obbligatoria anche per gli IP in LAN,
  SSRF con is_global, U+2028/U+2029 escapati nel file unico;
- follow-up: il pannello ricorda il profilo scelto, Ctrl+Invio genera anche
  dal testo incollato, l'hub evidenzia la lezione "In classe".
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT = (BASE / "tools" / "report_style.py").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK_r88 = "restyling 88 — Quarzo"


def _layer_r88(testo):
    return testo.split(MARK_r88, 1)[1]


# ------------------------------------------------------------------ grafica
def test_layer_88_presente_sui_quattro_fogli():
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, REPORT):
        assert MARK_r88 in testo
    assert "Restyling 88" in LEGGIMI


def test_layer_88_pulito_e_stampabile():
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, REPORT):
        coda = _layer_r88(testo)
        # nessuna delle difese dei giri precedenti viene reintrodotta
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        prefissati = coda.count("-webkit-backdrop-filter")
        non_prefissati = coda.count("backdrop-filter") - prefissati
        assert prefissati == non_prefissati, (prefissati, non_prefissati)


def test_layer_88_ha_una_identita_propria():
    assert "border-radius:22px" in _layer_r88(PLAYER_CSS)
    assert "border-top:2px solid var(--accent)" in _layer_r88(PANEL_CSS)
    assert ".grid .card .clstag" in _layer_r88(HUB_CSS)
    assert "border-bottom:2px solid var(--accent)" in _layer_r88(REPORT)
    # la sfocatura del layer 87 non resta sui componenti
    assert "-webkit-backdrop-filter:none" in _layer_r88(HUB_CSS)


# ------------------------------------------------------------------- review
def test_job_manager_consegna_fifo_senza_scavalcamenti():
    """Durante il finally del job 1 una nuova start() non deve superare il
    job 2 già in coda: prima partiva subito e run_next poteva avviarne un
    terzo in parallelo."""
    from tools.jobs import JobManager

    eventi = []
    history = []
    lock = threading.Lock()
    attivi = {"n": 0, "max": 0}

    def esegui(nome):
        with lock:
            attivi["n"] += 1
            attivi["max"] = max(attivi["max"], attivi["n"])
            eventi.append(nome)
        time.sleep(0.02)
        with lock:
            attivi["n"] -= 1

    manager = JobManager(lambda *a: history.append(a), lambda: None, lambda t: None)
    invalidi = []

    def invalida():
        invalidi.append(1)
        if len(invalidi) == 1:
            manager.start(lambda: esegui("tre"), "k", "tre")

    manager.invalidate_cache = invalida
    assert manager.start(lambda: esegui("uno"), "k", "uno") == (True, False)
    assert manager.start(lambda: esegui("due"), "k", "due") == (True, True)
    for _ in range(400):
        with manager.lock:
            finito = not manager.state["running"] and not manager.queue
        if finito and len(history) >= 3:
            break
        time.sleep(0.01)
    assert eventi == ["uno", "due", "tre"]
    assert attivi["max"] == 1
    assert [h[1] for h in history] == ["uno", "due", "tre"]


def test_load_config_ricaivia_sugli_override_ambiente(tmp_path, monkeypatch):
    import common

    monkeypatch.setattr(common, "BASE", tmp_path)
    monkeypatch.setattr(common, "_CFG_CACHE", None)
    (tmp_path / "config.json").write_text('{"llm_model":"da-file"}', encoding="utf-8")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    assert common.load_config()["llm_model"] == "da-file"
    monkeypatch.setenv("LLM_MODEL", "da-ambiente")
    assert common.load_config()["llm_model"] == "da-ambiente"
    monkeypatch.delenv("LLM_MODEL")
    assert common.load_config()["llm_model"] == "da-file"


def test_impostazioni_svuotano_le_cache_subito(monkeypatch):
    import panel
    from tools import panel_settings

    monkeypatch.setattr(panel_settings, "update_public",
                        lambda data, path=None: {"porta": 9000})
    monkeypatch.setattr(panel, "CONFIG", {"porta": 8341, "max_upload_mb": 100})
    monkeypatch.setattr(panel, "load_config",
                        lambda: {"porta": 9000, "max_upload_mb": 120})
    monkeypatch.setattr(panel, "MAX_UPLOAD_MB", 100)
    monkeypatch.setattr(panel, "MAX_UPLOAD_BYTES", 100 * 1024 * 1024)
    monkeypatch.setattr(panel, "_STATE_CACHE", {"at": 999.0, "data": {"vecchio": True}})
    monkeypatch.setattr(panel, "_LAN_CACHE", {"at": 999.0, "ip": "10.0.0.9", "warn": None})
    monkeypatch.setattr(panel, "_HOSTS_CACHE", {"at": 999.0, "hosts": {"vecchio"}})
    monkeypatch.setattr(panel, "_SELFTEST_CACHE", {"key": "x", "at": 999.0, "res": {"ok": True}})

    class Finta:
        def _require_teacher(self):
            return True

        def _read_json_body(self):
            return {}

        def _json(self, data, code=200):
            self.risposta = (data, code)

    finta = Finta()
    panel.PanelHandler._post_settings(finta, {})
    dati, code = finta.risposta
    assert code == 200 and dati["ok"] is True and dati["restart_required"] is True
    assert panel._STATE_CACHE["data"] is None
    assert panel._LAN_CACHE["ip"] is None
    assert panel._HOSTS_CACHE["hosts"] is None
    assert panel._SELFTEST_CACHE["res"] is None


def test_flog_serializzato(tmp_path, monkeypatch):
    import panel

    monkeypatch.setattr(panel, "BASE", tmp_path)
    errori = []

    def scrivi(n):
        try:
            for i in range(10):
                panel._flog(f"thread-{n}-{i}")
        except Exception as e:  # pragma: no cover
            errori.append(e)

    fili = [threading.Thread(target=scrivi, args=(n,)) for n in range(8)]
    for t in fili:
        t.start()
    for t in fili:
        t.join()
    assert not errori
    righe = (tmp_path / "logs" / "panel_errors.log").read_text(encoding="utf-8").splitlines()
    assert len(righe) == 80
    assert all(" | thread-" in r for r in righe)
    assert "_FLOG_LOCK" in PANEL


def _serve_player(tmp_path):
    import start_lesson as sl

    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<h1>lezione</h1>", encoding="utf-8")
    handler = functools.partial(sl._PlayerHandler, directory=str(lez))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return sl, httpd, httpd.server_address[1]


def test_lan_rifiuta_ip_con_porta_sbagliata(tmp_path, monkeypatch):
    sl, httpd, port = _serve_player(tmp_path)
    monkeypatch.setenv("LEZIONI_LAN", "1")
    monkeypatch.setattr(sl, "_LISTEN_PORT", port)

    def get(host):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            c.request("GET", "/index.html", headers={"Host": host})
            r = c.getresponse()
            r.read()
            return r.status
        finally:
            c.close()

    try:
        assert get(f"192.168.1.50:{port}") == 200
        assert get(f"192.168.1.50:{port + 1}") == 403
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_get_build_ha_il_freno_anti_abusi(tmp_path, monkeypatch):
    import panel
    from tools import panel_routes

    assert panel_routes.GET_ROUTES["/api/build"].rate_limit is True
    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: set())
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())
    handler = functools.partial(panel.PanelHandler, directory=str(BASE))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    monkeypatch.setattr(panel, "RUNTIME_PORT", port)
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(panel, "_rate_ok", lambda ip: False)
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            c.request("GET", "/api/build", headers={"Host": f"127.0.0.1:{port}"})
            r = c.getresponse()
            corpo = r.read()
        finally:
            c.close()
        assert r.status == 429
        assert json.loads(corpo)["started"] is False
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_ssrf_blocca_indirizzi_non_globali():
    from sources import _check_public_url

    with pytest.raises(ValueError):
        _check_public_url("http://100.64.0.1/")
    with pytest.raises(ValueError):
        _check_public_url("http://[::ffff:127.0.0.1]/")


def test_export_single_escapa_u2028(tmp_path):
    from export_single import export_single

    d = tmp_path / "Prova_lesson"
    d.mkdir()
    (d / "main.css").write_text("body{}", encoding="utf-8")
    (d / "main.js").write_text("// js", encoding="utf-8")
    (d / "index.html").write_text(
        '<link rel="stylesheet" href="main.css">'
        '<script src="lesson-data.js"></script>'
        '<script src="main.js"></script>', encoding="utf-8")
    (d / "lesson-data.js").write_text(
        'window.LESSON_DATA={"titolo":"T\\u2028X\\u2029Y","slides":[]};',
        encoding="utf-8")
    out = export_single(d, out_path=tmp_path / "Prova_singola.html")
    html = out.read_text(encoding="utf-8")
    assert "\u2028" not in html and "\u2029" not in html
    assert "\\u2028" in html and "\\u2029" in html


# ---------------------------------------------------------------- follow-up
def test_pannello_ricorda_il_profilo():
    assert "panel-profilo" in PANEL_JS
    assert "function _caricaProfilo()" in PANEL_JS
    assert "function _salvaProfilo()" in PANEL_JS
    assert "PROF_KEY" in PANEL_JS


def test_ctrl_invio_anche_nel_testo():
    blocco = PANEL_JS.split("const _txtTa = $('#txtBody');", 1)[1].split("});", 1)[0]
    assert "e.key === 'Enter' && (e.ctrlKey || e.metaKey)" in blocco
    assert "$('#btnText')" in blocco


def test_hub_evidenzia_la_lezione_in_classe(tmp_path, monkeypatch):
    import shared_lesson
    import start_lesson as sl

    dirs = []
    for nome in ("Una_lesson", "Due_lesson"):
        d = tmp_path / nome
        d.mkdir()
        (d / "index.html").write_text("<h1>x</h1>", encoding="utf-8")
        dirs.append(d)
    monkeypatch.setattr(sl, "list_lessons", lambda: list(dirs))
    monkeypatch.setattr(shared_lesson, "get_shared", lambda base: "Due_lesson")
    html = sl._hub_page()
    assert html.count('class="clstag">In classe</span>') == 1
    assert "In classe" in html
    assert ".grid .card .clstag" in HUB_CSS

# ============================================================
# Sezione originale: tests/test_restyling89.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 89: restyling "Bottega" + review, pulizia, performance e follow-up.

- layer 89 sui quattro fogli: atelier editoriale con filetti doppi, ombre
  nette "stampate", angoli compatti e controlli squadrati; rimossi i selettori
  generici morti .card/.panel/.box del layer 87/88;
- review: cache LLM protetta da lock e chiavi che includono l'accessibilita',
  voce negativa nella cache gzip per i file non comprimibili, fsync sulle
  impostazioni, gestione errori nelle chiamate fetch del pannello;
- follow-up: download ZIP della lezione dal pannello (in memoria, senza file
  temporanei) con pulsante nella riga lezione.
"""


BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT_CSS = (BASE / "tools" / "report_style.py").read_text(encoding="utf-8")
PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK_r89 = "restyling 89 — Bottega"


def _layer_r89(testo):
    return testo.split(MARK_r89, 1)[1]


def _senza_commenti_r89(css):
    import re
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


# ------------------------------------------------------------------ grafica
def test_bottega_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK_r89 in testo
    assert "Restyling 89" in LEGGIMI and "Bottega" in LEGGIMI


def test_layer_89_pulito_e_stampabile():
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, REPORT_CSS):
        coda = _senza_commenti_r89(_layer_r89(testo))
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        pref = coda.count("-webkit-backdrop-filter")
        non_pref = coda.count("backdrop-filter") - pref
        assert pref == non_pref, (pref, non_pref)


def test_bottega_ha_una_identita_propria():
    assert "border-bottom:3px double var(--accent)" in _layer_r89(PLAYER_CSS)
    assert "box-shadow:6px 6px 0 var(--hair)" in _layer_r89(PLAYER_CSS)
    assert "text-transform:uppercase" in _layer_r89(PLAYER_CSS)
    assert "box-shadow:4px 4px 0 var(--hair)" in _layer_r89(PANEL_CSS)
    assert "border-top:3px double var(--accent)" in _layer_r89(PANEL_CSS)
    assert "border-left:4px double var(--accent)" in _layer_r89(HUB_CSS)
    assert "border-left:4px double var(--accent)" in _layer_r89(REPORT_CSS)


def test_selettori_generici_morti_rimossi():
    for css in (PLAYER_CSS, PANEL_CSS, HUB_CSS):
        assert ".card,.panel,.box" not in css
    assert "rimossi nel giro 89" in PLAYER_CSS


# ------------------------------------------------------------------- review
def test_cache_llm_con_lock_e_accessibilita(tmp_path, monkeypatch):
    import new_lesson as nl

    ext = {"title": "T", "sections": [{"heading": "H", "paras": ["x"]}]}
    assert nl._llm_cache_key(ext) != nl._llm_cache_key(
        ext, {"durata": "standard", "livello": "intermedio",
              "obiettivo": "auto", "accessibilita": "bes"})
    mod = {"titolo": "M", "testo": "testo", "punti": ["a"], "keywords": ["k"]}
    assert nl._llm_cache_key_attivita(mod, {"accessibilita": "standard"}, []) != \
        nl._llm_cache_key_attivita(mod, {"accessibilita": "bes"}, [])
    assert isinstance(nl.LLM_CACHE_LOCK, type(threading.RLock()))
    monkeypatch.setattr(nl, "LLM_CACHE_DIR", tmp_path)
    key = nl._llm_cache_key(ext)
    assert nl._llm_cache_put(key, {"ok": True}) is True
    assert nl._llm_cache_get(key) == {"ok": True}


def test_gzip_memorizza_anche_la_voce_negativa(tmp_path):
    import gzip

    import start_lesson as sl

    piccolo = tmp_path / "piccolo.js"
    piccolo.write_bytes(b"x=1;")
    with sl._GZ_LOCK:
        sl._GZ_CACHE.clear()
    assert sl._gzip_cached(str(piccolo)) is None
    assert sl._gzip_cached(str(piccolo)) is None
    with sl._GZ_LOCK:
        assert len(sl._GZ_CACHE) == 1
        assert list(sl._GZ_CACHE.values()) == [b""]
    # il file cambia: la voce negativa si invalida come quelle positive
    piccolo.write_bytes(b"body{color:red}\n" * 300)
    gz = sl._gzip_cached(str(piccolo))
    assert gz is not None and gzip.decompress(gz).startswith(b"body{color:red}")


def test_impostazioni_fanno_fsync():
    src = (BASE / "tools" / "panel_settings.py").read_text(encoding="utf-8")
    assert "os.fsync(f.fileno())" in src


def test_fetch_del_pannello_gestisce_gli_errori():
    assert "Esportazione fallita: ' + e.message" in PANEL_JS
    assert "Editor fallito: ' + e.message" in PANEL_JS
    assert "Impossibile salvare la progressione" in PLAYER_JS


def test_zip_bytes_valida_e_include_i_launcher(tmp_path):
    from tools import export_zip

    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<h1>ciao</h1>", encoding="utf-8")
    (lez / "lesson-data.js").write_text("window.LESSON_DATA={};", encoding="utf-8")
    dati = export_zip.zip_bytes("Prova_lesson", base=tmp_path)
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        nomi = set(z.namelist())
        assert "Prova_lesson/index.html" in nomi
        assert "Prova_lesson/lesson-data.js" in nomi
        assert "Prova_lesson/avvia_qui.py" in nomi
        assert "Prova_lesson/start_lesson.bat" in nomi
        assert "Prova_lesson/LEGGIMI.txt" in nomi
    for cattivo in ("../fuori", "a/b", "", "x\x00y"):
        with pytest.raises(ValueError):
            export_zip.zip_bytes(cattivo, base=tmp_path)
    # nessuno ZIP scritto su disco nella cartella base
    assert not list(tmp_path.glob("*_export.zip"))


@pytest.fixture
def pannello_zip(tmp_path, monkeypatch):
    import panel

    lez = tmp_path / "Prova_lesson"
    (lez / "assets").mkdir(parents=True)
    (lez / "index.html").write_text("<h1>ciao</h1>", encoding="utf-8")
    (lez / "lesson-data.js").write_text("window.LESSON_DATA={};", encoding="utf-8")
    (lez / "assets" / "foto.txt").write_text("asset", encoding="utf-8")
    monkeypatch.setattr(panel, "BASE", tmp_path)
    monkeypatch.setattr(panel, "RUNTIME_PORT", 0)
    monkeypatch.setattr(panel, "_allowed_lesson_names", lambda: {lez.name})
    monkeypatch.setattr(panel, "_allowed_single_names", lambda: set())
    handler = functools.partial(panel.PanelHandler, directory=str(tmp_path))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    monkeypatch.setattr(panel, "RUNTIME_PORT", port)
    panel._HOSTS_CACHE.update(at=0.0, hosts=None)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield port, tmp_path
    finally:
        httpd.shutdown()
        httpd.server_close()


def _get_r89(port, path):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request("GET", path, headers={"Host": f"127.0.0.1:{port}"})
        r = c.getresponse()
        return r.status, r.read(), dict((k.lower(), v) for k, v in r.getheaders())
    finally:
        c.close()


def test_api_export_zip_dal_pannello(pannello_zip):
    port, tmp_path = pannello_zip
    status, body, hdr = _get_r89(port, "/api/export_zip?lesson=Prova_lesson")
    assert status == 200
    assert hdr["content-type"] == "application/zip"
    assert "attachment" in hdr["content-disposition"]
    assert "Prova_lesson_export.zip" in hdr["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        nomi = set(z.namelist())
        assert "Prova_lesson/index.html" in nomi
        assert "Prova_lesson/avvia_qui.py" in nomi
        assert "Prova_lesson/assets/foto.txt" in nomi
    assert not list(tmp_path.glob("*_export.zip"))
    status, body, _ = _get_r89(port, "/api/export_zip?lesson=../fuori")
    assert status == 400 and json.loads(body)["ok"] is False


# ---------------------------------------------------------------- follow-up
def test_pulsante_zip_nella_riga_lezione():
    assert 'data-act="zip"' in PANEL_JS
    assert "async function zipLesson(lesson)" in PANEL_JS
    assert "/api/export_zip?lesson=" in PANEL_JS
    assert "a.download = lesson + '_export.zip'" in PANEL_JS
    assert "else if (act === 'zip') zipLesson(name);" in PANEL_JS

# ============================================================
# Sezione originale: tests/test_restyling90.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 90: restyling "Grafite" + review e follow-up.

- layer 90 sui quattro fogli: scheda tecnica piatta, angoli netti, filetti
  d'accento, etichette monospaziali, nessuna ombra;
- review: shared_lesson scrive con write_text_atomic (niente .tmp fisso),
  valida i percorsi risolti dentro BASE; lesson_admin usa lo stesso helper
  atomico per index.html;
- follow-up: "Copia testo slide" nel menu del player con fallback condiviso.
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
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK_r90 = "restyling 90 — Grafite"


def _layer_r90(testo):
    return testo.split(MARK_r90, 1)[1]


# ------------------------------------------------------------------ grafica
def test_grafite_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK_r90 in testo
    assert "Restyling 90" in LEGGIMI and "Grafite" in LEGGIMI


def test_layer_90_pulito_e_stampabile():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _layer_r90(testo)
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        pref = coda.count("-webkit-backdrop-filter")
        non_pref = coda.count("backdrop-filter") - pref
        assert pref == non_pref, (pref, non_pref)


def test_grafite_ha_una_identita_propria():
    player = _layer_r90(PLAYER_CSS)
    panel = _layer_r90(PANEL_CSS)
    hub = _layer_r90(HUB_CSS)
    report = _layer_r90(REPORT_CSS)
    for coda in (player, panel, hub, report):
        assert "repeating-linear-gradient" in coda
        assert "box-shadow:none" in coda
        assert "border-radius:2px" in coda or "border-radius:3px" in coda
    assert "border-top:3px solid var(--accent)" in player
    assert "font-family:var(--font-mono)" in player
    assert "text-transform:uppercase" in player
    assert "font-family:var(--font-mono)" in panel
    assert "border-left:4px solid var(--accent)" in panel
    assert "border-left:3px solid var(--accent)" in hub
    assert "text-transform:uppercase" in report


# ------------------------------------------------------------------- review
def test_shared_lesson_scrive_atomico(tmp_path):
    from tools import shared_lesson

    src = (BASE / "tools" / "shared_lesson.py").read_text(encoding="utf-8")
    assert "write_text_atomic(p, json.dumps(stato, ensure_ascii=False))" in src
    assert ".with_suffix(\".tmp\")" not in src
    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("x", encoding="utf-8")
    errori = []

    def scrivi(n):
        try:
            shared_lesson.set_shared(tmp_path, "Prova_lesson" if n % 2 else "")
        except Exception as e:  # pragma: no cover
            errori.append(e)

    fili = [threading.Thread(target=scrivi, args=(n,)) for n in range(12)]
    for t in fili:
        t.start()
    for t in fili:
        t.join()
    assert not errori
    assert not list(tmp_path.glob("*.tmp"))
    if (tmp_path / "lezione_in_classe.json").exists():
        import json
        json.loads((tmp_path / "lezione_in_classe.json").read_text(encoding="utf-8"))


def test_shared_lesson_rifiuta_percorsi_strani(tmp_path):
    from tools import shared_lesson

    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("x", encoding="utf-8")
    assert shared_lesson._nome_valido(tmp_path, "Prova_lesson")
    assert not shared_lesson._nome_valido(tmp_path, "../Prova_lesson")
    assert not shared_lesson._nome_valido(tmp_path, "sub/Prova_lesson")
    assert not shared_lesson._nome_valido(tmp_path, "x\x00y")
    assert not shared_lesson._nome_valido(tmp_path, "")


def test_lesson_admin_indice_atomico():
    src = (BASE / "tools" / "lesson_admin.py").read_text(encoding="utf-8")
    assert "write_text_atomic(index, text.replace(old, new, 1))" in src
    assert 'with_suffix(".html.tmp")' not in src


# ---------------------------------------------------------------- follow-up
def test_copia_testo_slide():
    assert 'id="btnCopySlide"' in TEMPLATE
    assert "Copia testo slide" in TEMPLATE
    assert "function _copyFallback(text, onOk)" in PLAYER_JS
    assert "function copySlideText()" in PLAYER_JS
    assert "navigator.clipboard.writeText(text)" in PLAYER_JS
    assert "Testo della slide copiato negli appunti." in PLAYER_JS
    # il comportamento preesistente di Copia link resta invariato
    assert "navigator.clipboard.writeText(link)" in PLAYER_JS
    assert "document.execCommand('copy')" in PLAYER_JS

# ============================================================
# Sezione originale: tests/test_restyling91.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 91: restyling "Velluto" + review e follow-up.

- layer 91 sui quattro fogli: raggi morbidi, gradienti del marchio, ombre
  diffuse, bordi luminosi; nessuna sfocatura e nessun token nuovo;
- review: upload rifiuta cartelle/symlink con lo stesso nome del file,
  rigenera_player scrive lo stamp in modo atomico;
- follow-up: link condivisibile con ancora #slide=N (o #sN) e "Copia link"
  che include la slide corrente.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT_CSS = (BASE / "tools" / "report_style.py").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK_r91 = "restyling 91 — Velluto"


def _layer_r91(testo):
    return testo.split(MARK_r91, 1)[1]


# ------------------------------------------------------------------ grafica
def test_velluto_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK_r91 in testo
    assert "Restyling 91" in LEGGIMI and "Velluto" in LEGGIMI


def test_layer_91_pulito_e_stampabile():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _layer_r91(testo)
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        pref = coda.count("-webkit-backdrop-filter")
        non_pref = coda.count("backdrop-filter") - pref
        assert pref == non_pref, (pref, non_pref)


def test_velluto_ha_una_identita_propria():
    player = _layer_r91(PLAYER_CSS)
    panel = _layer_r91(PANEL_CSS)
    hub = _layer_r91(HUB_CSS)
    report = _layer_r91(REPORT_CSS)
    for coda in (player, panel, hub, report):
        assert "linear-gradient(135deg,var(--accent),var(--accent2))" in coda or \
               "linear-gradient(180deg,var(--card),var(--card2))" in coda or \
               "linear-gradient(90deg,var(--accent),var(--accent2)" in coda or \
               "background:var(--brand)" in coda or "var(--shadow)" in coda
        assert "border-radius:999px" in coda or "border-radius:12px" in coda or \
               "border-radius:14px" in coda
    assert "0 22px 48px rgba(2,6,18,.28)" in player
    assert "background:linear-gradient(135deg,var(--accent),var(--accent2));" in player
    assert "border-radius:20px" in panel
    assert "box-shadow:0 12px 30px rgba(2,6,18,.20)" in hub
    assert "box-shadow:var(--shadow)" in report


# ------------------------------------------------------------------- review
def test_upload_rifiuta_cartelle_e_collegamenti(tmp_path):
    from tools.uploads import save_upload

    (tmp_path / "materiale.txt").mkdir()
    try:
        save_upload(tmp_path, "materiale.txt", b"x", {".txt"}, 100)
        raise AssertionError("una cartella con lo stesso nome deve essere rifiutata")
    except ValueError as e:
        assert "cartella" in str(e) or "collegamento" in str(e)
    # un file normale continua a funzionare e viene sostituito
    (tmp_path / "materiale.txt").rmdir()
    name, replaced, copied = save_upload(tmp_path, "cartella.txt", b"ok", {".txt"}, 100)
    assert name == "cartella.txt" and not replaced and not copied
    name, replaced, copied = save_upload(tmp_path, "cartella.txt", b"ok2", {".txt"}, 100)
    assert name == "cartella.txt" and replaced and not copied
    src = (BASE / "tools" / "uploads.py").read_text(encoding="utf-8")
    assert "if dest.is_dir() or dest.is_symlink():" in src


def test_stamp_rigenera_atomico():
    src = (BASE / "src" / "rigenera_player.py").read_text(encoding="utf-8")
    assert "refresh_report, write_text_atomic" in src
    assert "write_text_atomic(\n            base / _STAMP_NAME," in src
    assert "(base / _STAMP_NAME).write_text(" not in src


# ---------------------------------------------------------------- follow-up
def test_link_alla_slide_corrente():
    assert "let HASH_SLIDE = -1;" in PLAYER_JS
    assert r"/^#(?:slide=|s)(\d+)$/" in PLAYER_JS
    assert "if (HASH_SLIDE >= 0 && FOCUS_SLIDE < 0) cur = HASH_SLIDE;" in PLAYER_JS
    assert "location.href.split('#')[0] + '#slide=' + (cur + 1)" in PLAYER_JS
    # il percorso riservato ?attivita=N resta prioritario
    assert "FOCUS_SLIDE < 0" in PLAYER_JS

# ============================================================
# Sezione originale: tests/test_restyling95.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 95: restyling "Progetto" + review e follow-up.

- layer 95 sui quattro fogli: carta millimetrata, bordi netti, etichette
  monospaziali, filetti d'accento, nessuna ombra;
- review: `panel._deps()` non reinserisce più `tools` in `sys.path` a ogni
  chiamata (prima accumulava duplicati a ogni rigenerazione dello stato);
- follow-up: "Scarica appunti" esporta tutti gli appunti delle slide in
  Markdown dal pannello appunti del player.
"""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT_CSS = (BASE / "tools" / "report_style.py").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
PANEL_SRC = (BASE / "src" / "panel.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK_r95 = "restyling 95 — Progetto"


def _layer_r95(testo):
    return testo.split(MARK_r95, 1)[1]


def test_progetto_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK_r95 in testo
    assert "Restyling 95" in LEGGIMI and "Progetto" in LEGGIMI


def test_layer_95_pulito_e_stampabile():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _layer_r95(testo)
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        pref = coda.count("-webkit-backdrop-filter")
        non_pref = coda.count("backdrop-filter") - pref
        assert pref == non_pref, (pref, non_pref)


def test_progetto_ha_una_identita_propria():
    player = _layer_r95(PLAYER_CSS)
    panel = _layer_r95(PANEL_CSS)
    hub = _layer_r95(HUB_CSS)
    report = _layer_r95(REPORT_CSS)
    for coda in (player, panel, hub, report):
        assert "repeating-linear-gradient" in coda
        assert "box-shadow:none" in coda
    assert "border-bottom:4px solid var(--accent)" in player
    assert "font-family:var(--font-mono)" in player
    assert "border-top:4px solid var(--accent)" in panel
    assert "border-bottom:4px solid var(--accent)" in panel
    assert "border-left:5px solid var(--accent)" in hub
    assert "border-bottom:3px solid var(--accent)" in report
    assert "text-transform:uppercase" in report


def test_deps_non_duplica_sys_path():
    import panel
    tools_dir = str(panel.BASE / "tools")
    prima = sys.path.count(tools_dir)
    panel._deps()
    dopo_uno = sys.path.count(tools_dir)
    panel._deps()
    dopo_due = sys.path.count(tools_dir)
    assert dopo_uno <= max(prima, 1)
    assert dopo_due == dopo_uno
    assert "if tools_dir not in sys.path:" in PANEL_SRC


def test_scarica_appunti_markdown():
    assert "function _appuntiMarkdown()" in PLAYER_JS
    assert "function _scaricaAppunti()" in PLAYER_JS
    assert "'# Appunti — ' + (data.titolo || 'Lezione')" in PLAYER_JS
    assert "Nessun appunto da esportare." in PLAYER_JS
    assert "downloadFile('appunti-'" in PLAYER_JS
    assert "text/markdown;charset=utf-8" in PLAYER_JS
    assert "slideNoteExport" in PLAYER_JS
    assert "Scarica appunti" in PLAYER_JS
    assert "Scarica tutti i tuoi appunti in un file Markdown" in PLAYER_JS

# ============================================================
# Sezione originale: tests/test_restyling98.py
# ============================================================
# -*- coding: utf-8 -*-
"""Giro 98: restyling "Quiete" — rifinitura calma e leggibile."""

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
HUB_CSS = (BASE / "tools" / "hub.css").read_text(encoding="utf-8")
REPORT_CSS = (BASE / "tools" / "report_style.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")

MARK_r98 = "restyling 98 — Quiete"


def _layer_r98(testo):
    return testo.split(MARK_r98, 1)[1]


def test_quiete_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK_r98 in testo
    assert "Restyling 98" in LEGGIMI and "Quiete" in LEGGIMI


def test_layer_98_pulito_e_stampabile():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _layer_r98(testo)
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        pref = coda.count("-webkit-backdrop-filter")
        non_pref = coda.count("backdrop-filter") - pref
        assert pref == non_pref, (pref, non_pref)


def test_quiete_migliora_lettura_touch_e_stati():
    player = _layer_r98(PLAYER_CSS)
    panel = _layer_r98(PANEL_CSS)
    hub = _layer_r98(HUB_CSS)
    report = _layer_r98(REPORT_CSS)
    # colonna centrata e misura di lettura
    assert "#slide{\n  max-width:900px;margin:0 auto" in player
    assert "#slide p{max-width:72ch;line-height:1.82}" in player
    assert "header{\n  width:calc(100% - 24px);max-width:900px;margin:10px auto 0" in player
    assert "nav{\n  width:calc(100% - 24px);max-width:900px;margin:12px auto 12px" in player
    # contrasto della lettera opzione + stati disabled/focus
    assert ".opt .letter{color:var(--ink)" in player
    assert "button:disabled,.opt:disabled" in player
    assert ".hbtn:focus-visible" in player
    # bersagli tactili piu' comodi
    assert "@media (pointer:coarse)" in player
    assert "min-height:44px" in player
    # pannello e hub centrati, con focus e disabled
    assert ".wrap{max-width:980px}" in panel
    assert "body button:not(:disabled){cursor:pointer}" in panel
    assert ".mini{min-height:32px" in panel
    assert "button:disabled,input:disabled" in panel
    assert ".top{\n  max-width:900px;border-radius:14px;" in hub
    assert ".search:focus-visible,.themebtn:focus-visible,.grid .card:focus-visible" in hub
    # report centrato e leggibile, con stampa azzerata
    assert "body{\n  max-width:1040px;margin:0 auto" in report
    assert "tbody tr:nth-child(even){background:rgba(148,163,184,.06)}" in report
    assert "body{max-width:none;margin:0;padding:0" in report


# ============================================================
# Restyling 100 — Rinascita (livrea completa "carta e inchiostro caldi")
# ============================================================
# Giro 100: restyling totale su player, pannello, hub e report. I neutri
# passano dal blu-navy al caldo carta/inchiostro (avorio in chiaro, caffe' in
# scuro), la tipografia abbandona il serif corsivo per un grotesk di sistema
# deciso, geometria e componenti sono ridisegnati in modo coerente. Il marchio
# rosa->ambra e gli accenti derivati dal titolo restano invariati; i layer
# storici restano nel file (i loro test li richiedono) e il layer 100, in coda,
# vince la cascata.

MARK_r100 = "restyling 100 — Rinascita"


def _layer_r100(testo):
    return testo.split(MARK_r100, 1)[1]


def test_rinascita_presente_sui_quattro_fogli():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        assert MARK_r100 in testo
    assert "Restyling 100" in LEGGIMI and "Rinascita" in LEGGIMI


def test_layer_100_pulito_e_stampabile():
    from tools import report_style
    for testo in (PLAYER_CSS, PANEL_CSS, HUB_CSS, report_style.REPORT_CSS):
        coda = _layer_r100(testo)
        assert "color-mix" not in coda
        assert "@keyframes" not in coda and "animation" not in coda
        assert "--o-" not in coda
        assert "@media print" in coda
        assert coda.count("{") == coda.count("}")
        pref = coda.count("-webkit-backdrop-filter")
        non_pref = coda.count("backdrop-filter") - pref
        assert pref == non_pref, (pref, non_pref)


def test_rinascita_ha_una_identita_propria():
    from tools import report_style
    player = _layer_r100(PLAYER_CSS)
    panel = _layer_r100(PANEL_CSS)
    hub = _layer_r100(HUB_CSS)
    report = _layer_r100(report_style.REPORT_CSS)
    # tipografia grotesk e titoli non piu' corsivi
    assert "--font-display:'Segoe UI Variable Display'" in player
    assert "font-style:normal" in player and "font-style:normal" in panel
    # player: foglio-slide ampio, arrotondato, con linea d'accento superiore
    assert "max-width:940px" in player
    assert "border-radius:24px" in player
    assert "background-size:100% 4px" in player
    # pannello: controllo segmentato e tessere statistiche con ID dedicato
    assert '[role="tab"][aria-selected="true"]' in panel
    assert "#statOpen" in panel
    assert "border-radius:20px" in panel
    # hub: tessere con icona-squircle e freccia riquadrata
    assert ".grid .card .ic" in hub
    assert "border-radius:18px" in hub
    # report: testata a tessera e righe alternate calde
    assert "border-radius:20px" in report
    assert "rgba(150,116,58,.07)" in report


def test_rinascita_palette_calda_nei_token_canonici():
    import player_template as pt
    # i token radice di pannello e hub portano il nuovo inchiostro caldo
    assert "--d0:#1a150d" in PANEL_CSS.replace(" ", "")
    assert "--d0:#1a150d" in HUB_CSS.replace(" ", "")
    # i temi del player (letti anche dal test di contrasto) sono i nuovi
    assert pt.THEMES["dark"]["bg"] == "#1a150d"
    assert pt.THEMES["light"]["bg"] == "#f7f1e2"
    from tools import report_style
    report_compatto = report_style.REPORT_CSS.replace(" ", "")
    assert "--d0:#f7f1e2" in report_compatto
    assert "--d0:#1a150d" in report_compatto


def test_rinascita_theme_color_allineati_da_tutte_le_parti():
    panel_js = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    player_js = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
    start = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    template = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
    for blob in (panel_js, player_js, start, template):
        assert "#1a150d" in blob and "#f7f1e2" in blob


def test_rinascita_rimuove_la_costante_morta_is_local_file():
    # IS_LOCAL_FILE era dichiarata in main.js ma non mai usata: codice morto
    player_js = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
    assert "IS_LOCAL_FILE" not in player_js
