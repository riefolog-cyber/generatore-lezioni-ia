# -*- coding: utf-8 -*-
"""Genera il player completo della lezione (index.html + main.css + main.js)
senza alcuna cartella template_player: il player è scritto qui e adattato alla
lezione (titolo, tema, palette accent, numero di moduli/attività) a ogni build.

Attività supportate nelle slide:
  {"quiz": {...}}     scelta multipla
  {"match": {...}}    abbinamenti termine/definizione
  {"vf": [...]}       affermazioni Vero/Falso con spiegazione
  {"seq": {...}}      ordina la sequenza di passaggi
  {"compila": [...]}  compila il vuoto (menu di scelta)
  {"scenario": {...}} scenario decisionale "cosa faresti?"
  {"errore": {...}}   trova l'errore nel brano + correzione

Uso:  write_player(out_dir, titolo, tema='dark'|'light')
"""
import colorsys
import hashlib
import html
import json
import re
from pathlib import Path

from common import write_text_atomic


# ------------------------------------------------------------- palette temi
# Entrambe le palette finiscono nel CSS: il toggle del player cambia
# data-theme su <html> al volo (con persistenza in localStorage).
THEMES = {
    # Identità "Atlante" 2027: ardesia e nebbia chiara (blu notte in notte,
    # grigio-azzurro in chiaro), indaco e acqua come accenti, in sintonia con
    # pannello, hub e report. I contrasti testo/superfici restano >= 4.5:1
    # (test_contrasto legge proprio questi valori).
    'dark': {
        'bg': '#090f1c', 'bg2': '#060a14', 'card': '#111a2c', 'card2': '#19253c',
        'text': '#edf3fd', 'muted': '#a7b6ce', 'line': '#26334c',
        'cardsh': 'rgba(0, 0, 0, .55)',
        'dot': 'rgba(134, 166, 255, .08)',
        'ok': '#6fe3a6', 'ko': '#ff9b90', 'warn': '#f5d17a',
    },
    'light': {
        'bg': '#edf1f7', 'bg2': '#d9e1ee', 'card': '#ffffff', 'card2': '#dfe6f1',
        'text': '#0e1726', 'muted': '#44546c', 'line': '#bcc8da',
        'cardsh': 'rgba(14, 23, 38, .16)',
        'dot': 'rgba(43, 80, 224, .08)',
        'ok': '#0f7a4a', 'ko': '#b3261e', 'warn': '#8a5600',
    },
}


def _srgb_lum(hexcolor):
    """Luminanza relativa WCAG di un colore esadecimale."""
    c = hexcolor.lstrip('#')
    if len(c) == 3:
        c = ''.join(ch * 2 for ch in c)
    try:
        rgb = [int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    except ValueError:
        rgb = [0.5, 0.5, 0.5]
    out = []
    for v in rgb:
        out.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]


def contrast_ratio(fg, bg):
    """Rapporto di contrasto WCAG tra due colori esadecimali (1.0-21.0)."""
    a, b = _srgb_lum(fg), _srgb_lum(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def _accent_from_title(titolo):
    """Palette accent derivata dal titolo: ogni lezione ha la sua tinta.

    Restituisce tre valori:
      accent     — il colore decorativo: filetti, gradienti, bordi, bagliori
      accent2    — la tinta complementare per i gradienti
      accent-ink — il colore di TESTO da mettere SOPRA l'accent

    La tinta non e' libera su tutto il cerchio cromatico: l'hash sceglie
    solo DENTRO la famiglia fredda del marchio Atlante (azzurro -> indaco,
    come l'accento del pannello: #2b50e0 -> #0e7c74). Prima ogni lezione
    usciva con un colore a caso e player e pannello non sembravano lo
    stesso prodotto. Ora la variazione resta (ogni lezione ha la sua
    posizione nella famiglia), ma la gamma e' una sola.

    Il principio: **la vivacità dipende dalla saturazione, la leggibilità dalla
    luminosità**. Le due cose vanno regolate separatamente. Prima la versione
    corretta del contrasto fissava anche la saturazione a 0,5 durante
    l'aggiustamento, e il verde acceso della lezione originale diventava
    verdolino spento; l'altra estremità (saturation 0,88 fisso) dava pulsanti con
    testo bianco a 1,53:1, illeggibili.

    Qui si parte da una saturazione alta e si tocca SOLO la luminosità finché
    il testo non raggiunge 4,5:1, scegliendo tra bianco e nero pieno (il nero
    pieno dà più margine del grigio-azzurro del tema, quindi serve meno
    schiacciamento del colore).
    """
    h = int(hashlib.sha1((titolo or 'lezione').encode('utf-8')).hexdigest(), 16)
    hue = 198 + (h % 50)             # famiglia Atlante: 198..247 (azzurro -> indaco)
    sat = 0.68                       # ricco, ma non neon: niente frange sui proiettori
    lum = 0.42
    r, g, b = colorsys.hls_to_rgb((hue % 360) / 360, lum, sat)
    a = '#%02x%02x%02x' % (int(r * 255), int(g * 255), int(b * 255))
    r2, g2, b2 = colorsys.hls_to_rgb(((hue + 14) % 360) / 360, lum - 0.06, sat * 0.92)
    a2 = '#%02x%02x%02x' % (int(r2 * 255), int(g2 * 255), int(b2 * 255))

    def _coppia(c1, c2):
        """Tinta di testo leggibile su ENTRAMBI gli accenti: bianco o nero."""
        w = min(contrast_ratio('#ffffff', c1), contrast_ratio('#ffffff', c2))
        k = min(contrast_ratio('#000000', c1), contrast_ratio('#000000', c2))
        return ('#ffffff', w) if w >= k else ('#000000', k)

    ink, best = _coppia(a, a2)
    # Se nessuna delle due tinte raggiunge 4,5:1 si regola la LUMINOSITA' (e
    # solo quella) finché non la raggiunge: la saturazione resta intatta, quindi
    # il colore resta vivo.
    for _ in range(24):
        if best >= 4.5:
            break
        # ogni passo allontana la luminosità dal punto di equilibrio (0,18)
        lum = lum * 0.86 if lum > 0.18 else lum * 1.30
        lum = min(0.94, max(0.04, lum))
        r, g, b = colorsys.hls_to_rgb(hue / 360, lum, sat)
        a = '#%02x%02x%02x' % (int(r * 255), int(g * 255), int(b * 255))
        r2, g2, b2 = colorsys.hls_to_rgb(((hue + 14) % 360) / 360,
                                         max(0.04, lum - 0.06), sat * 0.92)
        a2 = '#%02x%02x%02x' % (int(r2 * 255), int(g2 * 255), int(b2 * 255))
        ink, best = _coppia(a, a2)
    return a, a2, ink


def _esc(s):
    return html.escape(s or '', quote=True)


# Da incrementare quando cambiano l'HTML qui sotto o il service worker:
# non finiscono in _js()/_css(), ma devono invalidare le cache delle lezioni
# già generate (il nome della cache porta l'impronta del player).
SHELL_VERSION = "69"
ICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 192 192'>"
    "<rect width='192' height='192' rx='48' fill='#090f1c'/>"
    "<path fill='none' stroke='#86a6ff' stroke-width='14' stroke-linecap='round' stroke-linejoin='round' "
    "d='M40 54c20-5 39-2 56 9 17-11 36-14 56-9v84c-20-5-39-2-56 9-17-11-36-14-56-9z'/>"
    "<path fill='none' stroke='#5fe3cd' stroke-width='12' stroke-linecap='round' d='M96 63v84'/>"
    "</svg>\n"
)


def player_version():
    """Impronta del player (JS + CSS + temi + shell): cambia a ogni modifica.

    Serve al service worker: il nome della cache porta questo numero, quindi a
    ogni aggiornamento del player la vecchia cache viene eliminata invece di
    continuare a servire una lezione (o un index.html) superati.

    Il CSS entra nell'impronta con temi neutri, non con l'accent della lezione:
    altrimenti ogni lezione avrebbe una cache diversa, e soprattutto un
    ritocco di stile (che qui è successo: il contrasto dei pulsanti) non
    cambierebbe nulla e la vecchia grafica resterebbe in cache.
    """
    global _PLAYER_VERSION
    if _PLAYER_VERSION is None:
        h = hashlib.sha1()
        h.update(_js().encode('utf-8'))
        h.update(repr(THEMES).encode('utf-8'))
        h.update(_css(dict(THEMES['dark'], accent='#808080', accent2='#808080',
                           accentink='#ffffff')).encode('utf-8'))
        h.update(SHELL_VERSION.encode('utf-8'))
        _PLAYER_VERSION = h.hexdigest()[:8]
    return _PLAYER_VERSION


_PLAYER_VERSION = None


def _theme_block(name, t, accent, scheme):
    """Un blocco CSS di variabili per un tema. `accent` è condiviso dai due temi.

    `accent[2]` è `--accent-ink`: il colore di testo che garantisce almeno
    4,5:1 sul pulsante con sfondo accent. Senza, il testo era bianco fisso e
    su certi titoli il contrasto scendeva a 1,53:1.

    `scheme` dichiara al browser se il tema è chiaro o scuro: così scrollbar,
    menu dei campi e controlli nativi seguono la lezione invece di restare
    chiari (o scuri) per conto loro.
    """
    m = dict(t, accent=accent[0], accent2=accent[1], accentink=accent[2])
    return (name + " {\n"
            + "  color-scheme:%s;\n" % scheme
            + "  --bg:%(bg)s; --bg2:%(bg2)s; --card:%(card)s; --card2:%(card2)s;\n"
              "  --ink:%(text)s; --ink2:%(muted)s; --text:%(text)s; --muted:%(muted)s;\n"
              "  --line:%(line)s; --cardsh:%(cardsh)s;\n"
              "  --dot:%(dot)s; --ok:%(ok)s; --ko:%(ko)s; --warn:%(warn)s;\n"
              "  --accent:%(accent)s; --accent2:%(accent2)s; --accent-ink:%(accentink)s;\n"
            "}") % m


def _css(t):
    """Foglio di stile della lezione: blocchi di tema (generati qui, perché
    l'accent dipende dal titolo) + corpo stabile letto da tools/player_assets/base.css."""
    from player_assets import base_css
    dark, light = THEMES['dark'], THEMES['light']
    acc = (t['accent'], t['accent2'], t.get('accentink') or '#ffffff')
    return (_theme_block(":root, [data-theme=\"dark\"]", dark, acc, "dark")
            + "\n"
            + _theme_block("[data-theme=\"light\"]", light, acc, "light")
            + "\n"
            + base_css())


def _js():
    """Script del player: letto da tools/player_assets/main.js.

    Era una stringa Python di ~2.450 righe dentro questo file: nessun editor di
    sintassi la poteva controllare e un errore JavaScript arrivava in produzione
    senza essere notato. Ora è un file reale, validato anche con `node --check`.
    """
    from player_assets import main_js
    return main_js()


def write_player(out_dir: Path, titolo: str, tema: str = 'dark') -> None:
    """Scrive index.html, main.css, main.js adattati alla lezione.
    Il tema (dark/light) è il predefinito; l'utente può cambiarlo al volo dal
    player e la tinta accent deriva dal titolo. lesson-data.js viene scritto
    a parte dalla pipeline."""
    # Contratto registro attività -> player: fallisce subito (prima di
    # scrivere file) se un tipo o un campo non e' conosciuto dal player.
    errori_contratto = activity_contract_errors(_js())
    if errori_contratto:
        raise RuntimeError("Player non allineato al registro attività: "
                           + "; ".join(errori_contratto))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # Un tema sconosciuto (CLI, config scritta a mano) non deve finire
    # nell'attributo data-theme: il CSS userebbe il blocco scuro mentre
    # manifest e tema-color racconterebbero un'altra storia.
    tema = tema if tema in THEMES else 'dark'
    t = dict(THEMES[tema])
    t['accent'], t['accent2'], t['accentink'] = _accent_from_title(titolo)
    colore_tema = '#edf1f7' if tema == 'light' else '#090f1c'
    html = f"""<!DOCTYPE html>
<html lang="it" data-theme="{_esc(tema)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob: data:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'">
<meta name="format-detection" content="telephone=no">
<title>{_esc(titolo)}</title>
<meta name="theme-color" content="{colore_tema}">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><rect width='24' height='24' rx='7' fill='%232b50e0'/><path fill='%23ffffff' d='M6 5.5h5.2c1.7 0 2.8.9 2.8 2.5v9.5c-.5-.7-1.3-1.1-2.4-1.1H6zm12 0h-2.6c-.6 0-1.1.1-1.4.4V17.5c.5-.7 1.3-1.1 2.4-1.1H18z'/></svg>">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="{_esc(titolo[:12])}">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<link rel="manifest" href="manifest.json">
<link rel="stylesheet" href="main.css?v=4">
<script>window.LESSON_DIR = {json.dumps(out_dir.name)};</script>
</head>
<body>
<a class="skip-link" href="#slide">Salta al contenuto</a>
<header>
  <div class="mk" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 5.5c2.7-.7 5.3-.3 8 1.2 2.7-1.5 5.3-1.9 8-1.2v12c-2.7-.7-5.3-.3-8 1.2-2.7-1.5-5.3-1.9-8-1.2z"/><path d="M12 6.7v12"/></svg></div>
  <h1 id="ttl">{_esc(titolo)}</h1>
  <span id="prog" class="hchip">1 / 0</span>
  <span id="stat" class="hchip" hidden>✓</span>
  <span id="score" class="hchip" hidden>⭐ 0/0</span>
  <span id="streak" class="hchip streak" hidden>🔥</span>
  <span id="rvw" class="hchip" role="status" aria-live="polite" hidden>🔖</span>
  <span id="examTimer" class="hchip" hidden><span class="ico"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M9 2h6"/><path d="M12 2v3"/><circle cx="12" cy="14" r="8"/><path d="M12 10v4l2.5 2.5"/></svg></span><span id="examTimerVal">--:--</span></span>
  <button id="btnModeExam" class="hbtn" title="Modalità esame: domande casuali e timer"><span class="ico"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M9 2h6"/><path d="M12 2v3"/><circle cx="12" cy="14" r="8"/><path d="M12 10v4l2.5 2.5"/></svg></span><span class="lbl">Esame</span></button>
  <button id="btnFullTop" class="hbtn" title="Schermo intero (F11)" aria-pressed="false"><span class="ico"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M8 3H5a2 2 0 0 0-2 2v3"/><path d="M16 3h3a2 2 0 0 1 2 2v3"/><path d="M8 21H5a2 2 0 0 1-2-2v-3"/><path d="M16 21h3a2 2 0 0 0 2-2v-3"/></svg></span><span class="lbl">Schermo</span></button>
  <div id="actmenu">
    <button id="btnAtt" class="hbtn" title="Accessibilità e strumenti di lavoro" aria-haspopup="true" aria-expanded="false"><span class="ico"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M4 21v-7"/><path d="M4 10V3"/><path d="M12 21v-9"/><path d="M12 8V3"/><path d="M20 21v-5"/><path d="M20 12V3"/><path d="M1 14h6"/><path d="M9 8h6"/><path d="M17 16h6"/></svg></span><span class="lbl">Attività</span><span class="caret">▾</span></button>
    <div id="actdrop" hidden>
      <div id="accMenu">
        <div class="accLab">Accessibilità</div>
        <button id="btnZoom" class="abar" title="Dimensione del testo (Z)">A</button>
        <button id="btnContrast" class="abar" title="Alto contrasto (Ctrl+Alt+T)">◐</button>
      </div>
    </div>
  </div>
  <button id="btnSearch" class="hbtn" title="Cerca nella lezione (F)" aria-label="Cerca nella lezione"><span class="ico"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></svg></span></button>
  <div id="hmenu">
    <button id="btnMenu" class="hbtn" title="Altre azioni: stampa, tema, badge" aria-label="Altre azioni" aria-haspopup="true" aria-expanded="false"><span class="ico"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M4 7h16"/><path d="M4 12h16"/><path d="M4 17h16"/></svg></span><span class="caret">▾</span></button>
    <div id="hdrop" hidden>
      <button id="btnOverview" title="Panoramica: tutte le slide in una griglia (tasto O)"><span class="ic">▦</span><span>Panoramica</span></button>
      <button id="btnHome" hidden title="Torna alla pagina iniziale (elenco lezioni o pannello)"><span class="ic">⌂</span><span>Pagina iniziale</span></button>
      <button id="btnCopyLink" hidden title="Copia il link di questa lezione"><span class="ic">🔗</span><span>Copia link</span></button>
      <button id="btnCopySlide" title="Copia il testo di questa slide negli appunti"><span class="ic">⧉</span><span>Copia testo slide</span></button>
      <button id="btnNote" title="Appunti personali su questa slide (salvati sul dispositivo e inclusi nella progressione esportata)"><span class="ic">📝</span><span>Appunti slide</span></button>
      <button id="btnNextAct" title="Vai alla prossima attività non ancora svolta (tasto N)"><span class="ic">◎</span><span>Prossima attività</span></button>
      <button id="btnCalm" title="Concentrazione: nasconde barra, mappa e navigazione per leggere o proiettare (tasto C, Esc per uscire)"><span class="ic">◐</span><span>Concentrazione</span></button>
      <button id="btnPrint" title="Stampa / PDF della lezione intera"><span class="ic">🖨</span><span>Stampa / PDF</span></button>
      <button id="btnTheme" title="Tema chiaro / scuro"><span class="ic">☀️</span><span>Tema chiaro / scuro</span></button>
      <button id="btnBadges" title="I tuoi badge collezionabili"><span class="ic">🏅</span><span>Badge</span></button>
      <button id="btnProgExport" title="Scarica un file con la tua progressione (utile se il browser non la conserva)"><span class="ic">⤓</span><span>Esporta progressione</span></button>
      <button id="btnProgImport" title="Riprendi da un file di progressione esportato in precedenza"><span class="ic">⤒</span><span>Importa progressione</span></button>
      <input type="file" id="progFile" accept=".json,application/json" hidden>
    </div>
  </div>
</header>
<div id="sbox">
  <input id="sinput" type="text" placeholder="Cerca nella lezione…" autocomplete="off" aria-label="Cerca nella lezione">
  <div id="sres"></div>
</div>
<div id="nmbox" hidden role="group" aria-label="Nome per il report dei risultati">
  <span>Come ti chiami? (per il report dei risultati)</span>
  <input id="nminput" type="text" maxlength="40" placeholder="il tuo nome" autocomplete="off">
  <button id="nmok">OK</button>
</div>
<div id="examBanner" hidden></div>
<div id="pbar" role="progressbar" aria-label="Avanzamento lezione" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><div id="pfill"></div></div>
<main><div id="stage"><div id="slide" tabindex="-1"><noscript><div class="noscript-msg">Per svolgere la lezione serve JavaScript: aprila in un browser moderno (Chrome, Edge, Firefox, Safari) con JavaScript attivo. Il file unico inviato per email, nell'anteprima senza JavaScript, mostra comunque tutte le slide e le attività compilabili.</div></noscript></div></div></main>
<!-- regione live DEDICATA: prima era aria-live sul contenitore della slide,
     quindi il lettore di schermo annunciava l'intero testo del capitolo a ogni
     cambio (oltre 100 parole, interrotto a metà) invece del titolo. -->
<div id="slideAnnounce" class="sr" aria-live="polite" aria-atomic="true"></div>
<nav>
  <div id="map"></div>
  <button id="btnPrev">← Indietro</button>
  <div id="dots"></div>
  <button id="btnNext" class="primary">Avanti →</button>
</nav>
<div id="ovbox" hidden role="dialog" aria-modal="true" aria-label="Panoramica della lezione">
  <div class="ovhead"><h2>Panoramica</h2><button id="ovClose" class="hbtn" type="button">Chiudi (Esc)</button></div>
  <div id="ovgrid"></div>
</div>
<div id="cfbox" hidden role="dialog" aria-modal="true" aria-labelledby="cfTit">
  <div class="cfcard">
    <h2 id="cfTit">Modalità esame</h2>
    <p class="cftxt">Le attività verranno mescolate e il tempo sarà di 15 minuti. Durante l'esame il feedback resta nascosto fino alla fine.</p>
    <div class="cfbtns">
      <button type="button" id="cfNo" class="btn">Annulla</button>
      <button type="button" id="cfOk" class="btn primary">Avvia l'esame</button>
    </div>
  </div>
</div>
<button id="btnCalmExit" type="button" hidden>✕ Esci (Esc)</button>
<script src="lesson-data.js?v=4"></script>
<script src="main.js?v=4"></script>
<div id="kbd">
  <div class="ktitle">Scorciatoie da tastiera</div>
  <div class="krow"><span class="kkey">→</span><span>slide successiva</span></div>
  <div class="krow"><span class="kkey">←</span><span>slide precedente</span></div>
  <div class="krow"><span class="kkey">S</span><span>segna “da rivedere”</span></div>
  <div class="krow"><span class="kkey">F</span><span>cerca nella lezione</span></div>
  <div class="krow"><span class="kkey">Z</span><span>testo più grande / normale</span></div>
  <div class="krow"><span class="kkey">O</span><span>panoramica di tutte le slide</span></div>
  <div class="krow"><span class="kkey">N</span><span>prossima attività non svolta</span></div>
  <div class="krow"><span class="kkey">C</span><span>concentrazione (Esc per uscire)</span></div>
  <div class="krow"><span class="kkey">P</span><span>stampa / PDF della lezione</span></div>
  <div class="krow"><span class="kkey">Home</span><span>prima slide</span></div>
  <div class="krow"><span class="kkey">End</span><span>ultima slide</span></div>
  <div class="krow"><span class="kkey">?</span><span>questo aiuto</span></div>
  <div class="krow"><span class="kkey">U</span><span>imposta il tuo nome (report)</span></div>
  <div class="krow"><span class="kkey">Ctrl+Alt+T</span><span>alto contrasto</span></div>
  <div class="krow"><span class="kkey">Esc</span><span>chiudi finestre</span></div>
</div>
</body>
</html>"""
    write_text_atomic(out_dir / 'index.html', html)
    write_text_atomic(out_dir / 'main.css', _css(t))
    write_text_atomic(out_dir / 'main.js', _js())
    # PWA offline: manifest + service worker (cachizza la lezione aperta)
    try:
        write_text_atomic(out_dir / 'icon.svg', ICON_SVG)
        manifest = {
            "name": titolo, "short_name": titolo[:12], "display": "standalone",
            "start_url": "./index.html", "background_color": colore_tema,
            "theme_color": colore_tema,
            "icons": [{"src": "./icon.svg", "sizes": "any",
                       "type": "image/svg+xml", "purpose": "any"}],
        }
        write_text_atomic(out_dir / 'manifest.json',
                          json.dumps(manifest, ensure_ascii=False))
        # NB: il nome della cache porta l'impronta della lezione e quella del
        # player, così (a) a ogni aggiornamento del player la cache vecchia
        # viene eliminata, (b) due lezioni non condividono lo stesso bucket.
        # L'id della lezione sta anche all'inizio del nome: l'activate può
        # riconoscere e cancellare le sole cache vecchie di QUESTA lezione.
        # Prima cancellava tutte le cache dell'origine: aprire la lezione B
        # buttava via quella offline appena scaricata della lezione A.
        # Soprattutto: la strategia è NETWORK-FIRST, quindi il service worker
        # non può continuare a servire un index.html precedente annullando
        # bust_cache(); la cache serve solo da ripiego quando la rete (o il
        # server locale) non risponde.
        lesson_id = hashlib.sha1((titolo or "lezione").encode("utf-8")).hexdigest()[:8]
        cache_name = "lesson-%s-%s" % (lesson_id, player_version())
        cache_prefix = "lesson-%s-" % lesson_id
        write_text_atomic(out_dir / 'sw.js',
            "const C=%s,P=%s,I=%s;\n" % (
                json.dumps(cache_name), json.dumps(cache_prefix), json.dumps(lesson_id))
            + "self.addEventListener('install',e=>{e.waitUntil(caches.open(C).then(c=>c.addAll("
            "['./index.html','./main.css','./main.js','./lesson-data.js','./manifest.json','./icon.svg'])"
            ".catch(()=>{}))"
            ".then(()=>self.skipWaiting()));});\n"
            # solo le cache di questa lezione, nel formato nuovo (prefisso) o
            # vecchio (`lesson-<player>-<id>`, riconosciuto dal suffisso).
            "self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all("
            "ks.filter(k=>k!==C&&k.indexOf('lesson-')===0&&(k.indexOf(P)===0"
            "||k.slice(-9)==='-'+I)).map(k=>caches.delete(k)))));self.clients.claim();});\n"
            # network-first: la rete (o il server) ha la precedenza, la cache
            # è il ripiego offline. ignoreSearch matcha './main.js?v=<hash>'
            # con la voce precaricata './main.js'.
            # Il ripiego è scritto con un `if` esplicito: `r||cond?A:B`
            # significa `(r||cond)?A:B`, quindi anche un CSS trovato in cache
            # veniva sostituito da index.html, e offline il player restava
            # senza stile e senza script.
            "self.addEventListener('fetch',e=>{const req=e.request; if(req.method!=='GET') return;\n"
            "const u=new URL(req.url); const same=u.origin===self.location.origin; if(!same) return;\n"
            # solo la cartella della lezione (scope dello SW): senza questo il
            # service worker intercettava e metteva in cache anche le GET
            # same-origin fuori lezione (es. /api/state del pannello) e offline
            # poteva servire risposte API stantie al posto di un errore.
            "const scope=new URL('./',self.location.href||(self.location.origin+'/')).pathname;\n"
            "if(u.pathname.indexOf(scope)!==0) return;\n"
            "e.respondWith(fetch(req).then(res=>{if(res&&res.ok&&res.type==='basic'){"
            "const copy=res.clone();caches.open(C).then(c=>c.put(req,copy)).catch(()=>{});} return res;})"
            ".catch(()=>caches.match(req,{ignoreSearch:true}).then(r=>{\n"
            "if(r) return r;\n"
            "return req.mode==='navigate'"
            "?caches.match('./index.html',{ignoreSearch:true}):Response.error();\n"
            "})));});\n")
    except OSError:
        pass


def _js_function_body(js, name):
    """Estrae il corpo di una funzione top-level `function <name>(...) {…}`.

    Bilanciamento delle graffe con salto di stringhe e commenti: serve al
    controllo di contratto per verificare i campi letti dentro la funzione.
    """
    m = re.search(rf"(?m)^function\s+{re.escape(name)}\s*\([^)]*\)\s*\{{", js)
    if not m:
        return None
    i = m.end()
    inizio = i
    depth = 1
    stato = None
    while i < len(js) and depth > 0:
        c = js[i]
        nxt = js[i + 1] if i + 1 < len(js) else ""
        if stato == "line":
            if c == "\n":
                stato = None
        elif stato == "block":
            if c == "*" and nxt == "/":
                stato = None
                i += 2
                continue
        elif stato in ("'", '"', "`"):
            if c == "\\":
                i += 2
                continue
            if c == stato:
                stato = None
        else:
            if c == "/" and nxt == "/":
                stato = "line"
                i += 2
                continue
            if c == "/" and nxt == "*":
                stato = "block"
                i += 2
                continue
            if c in ("'", '"', "`"):
                stato = c
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return js[inizio:i]
        i += 1
    return None


def activity_contract_errors(player_js=None):
    """Controlla che il player conosca tutti i tipi e i campi del registro.

    Legge il registro attività (activity_types.SPECS): per ogni block_key
    verifica che renderBlock abbia il ramo giusto, che la funzione di resa
    esista, che i `player_fields` dichiarati siano letti dal player (dentro
    la funzione di resa, oppure altrove per i flag d'esame), e che il tipo
    sia gestito in ACT_TYPES, punteggio, panoramica e stampa.

    Ritorna una lista di errori leggibili (vuota = contratto rispettato).
    """
    if player_js is None:
        player_js = (Path(__file__).resolve().parent / "player_assets" / "main.js").read_text(encoding="utf-8")
    js = player_js
    try:
        from .activity_types import SPECS
    except ImportError:
        from activity_types import SPECS

    errori = []
    per_blocco = {}
    for spec in SPECS.values():
        per_blocco.setdefault(spec.block_key, []).append(spec)
        if not spec.player_fields:
            errori.append(f"tipo '{spec.key}': player_fields mancante nel registro attività")
    attesi = set(per_blocco)

    render_block = _js_function_body(js, "renderBlock") or ""
    dispatch = {}
    for m in re.finditer(
            r"if\s*\(\s*b\.([A-Za-z_$][\w$]*)\s*\)\s*return\s+"
            r"([A-Za-z_$][\w$]*)\s*\(", render_block):
        dispatch[m.group(1)] = m.group(2)
    for key in sorted(attesi - set(dispatch)):
        errori.append(f"tipo '{key}': manca il ramo in renderBlock")

    # Flag letti da esame/export e non dentro la funzione di resa del blocco.
    meta = {"exam", "ripresa", "duplicata"}
    for key in sorted(attesi):
        fn = dispatch.get(key)
        if not fn:
            continue
        corpo = _js_function_body(js, fn)
        if corpo is None:
            errori.append(f"tipo '{key}': manca la funzione {fn}()")
            continue
        campi = set()
        for spec in per_blocco[key]:
            campi.update(spec.player_fields)
        for campo in sorted(campi):
            if campo in meta:
                if not re.search(r"\." + re.escape(campo) + r"\b", js):
                    errori.append(f"tipo '{key}': il player non usa il campo '{campo}'")
            elif not re.search(r"\." + re.escape(campo) + r"\b", corpo):
                errori.append(f"tipo '{key}' ({fn}): il player non legge il campo '{campo}'")

    m_act = re.search(r"const\s+ACT_TYPES\s*=\s*\[(.*?)\];", js, re.S)
    if m_act is None:
        errori.append("manca l'elenco ACT_TYPES nel player")
    else:
        act_types = set(re.findall(r"['\"]([A-Za-z_$][\w$]*)['\"]", m_act.group(1)))
        # flashcards e' un'esercitazione facoltativa: non entra in ACT_TYPES
        # (non conta nel punteggio) ma e' comunque resa e stampata dal player.
        for key in sorted(attesi - act_types - {"flashcards"}):
            errori.append(f"tipo '{key}': manca in ACT_TYPES")

    slide_total = _js_function_body(js, "slideTotal") or ""
    grade = _js_function_body(js, "grade") or ""
    stampa = _js_function_body(js, "printLesson") or ""
    for key in sorted(attesi):
        for nome, corpo in (("slideTotal", slide_total), ("grade", grade),
                            ("printLesson", stampa)):
            if not re.search(r"\bb\." + re.escape(key) + r"\b", corpo):
                errori.append(f"tipo '{key}': manca in {nome}")

    m_ov = re.search(r"const\s+OV_LABELS\s*=\s*\{(.*?)\};\n", js, re.S)
    if m_ov is None:
        errori.append("manca OV_LABELS nel player")
    else:
        ov_keys = set(re.findall(r"(?:^|[{,\s])([A-Za-z_$][\w$]*)\s*:", m_ov.group(1)))
        for key in sorted(attesi - ov_keys):
            errori.append(f"tipo '{key}': manca in OV_LABELS")
    return errori


def bust_cache(out_dir: Path) -> None:
    """Versiona i riferimenti css/js/dati nell'index con l'hash del contenuto:
    il browser ricarica sempre la versione giusta, mai una cache stantia
    (niente più pagine bianche per index vecchio + js nuovo)."""
    out_dir = Path(out_dir)
    idx = out_dir / 'index.html'
    if not idx.exists():
        return
    try:
        html = idx.read_text(encoding='utf-8')
    except OSError:
        return
    for name in ('main.css', 'main.js', 'lesson-data.js'):
        p = out_dir / name
        if not p.exists():
            continue
        v = hashlib.sha1(p.read_bytes()).hexdigest()[:10]
        html = re.sub(rf'({re.escape(name)})(\?v=[0-9a-f]+)?', rf'\1?v={v}', html)
    # non riscrivere se il contenuto non cambia: evita di invalidare la mtime
    # (che farebbe rispondere 200 invece di 304) e di far rileggere index.html
    try:
        if idx.read_text(encoding='utf-8') == html:
            return
    except OSError:
        pass
    write_text_atomic(idx, html)
