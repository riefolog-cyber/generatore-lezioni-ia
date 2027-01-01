# -*- coding: utf-8 -*-
"""Esporta una lezione già generata in UN SOLO file HTML autonomo.

Il file risultante contiene TUTTO: CSS, JavaScript e i dati della lezione
(le immagini sono gia' data-URI nei dati; le vecchie lezioni con tracce audio
mp3 non le incorporano: il player e' di testo e non le riproduce — i campi
audio vengono tolti dai dati inline). Si apre con un doppio clic in qualsiasi
browser, funziona anche da pendrive o via email, senza server ne' Internet.
Manifest e service worker vengono rimossi: un file singolo non li puo' usare
(il registratore SW del player e' comunque spento, LESSON_DIR="").

Nel file singolo viene anche incorporato un ripiego STATICO dentro #slide
(tutte le slide gia' renderizzate, attivita' come controlli nativi
radio/tendine/testo): se JavaScript non parte — e' il caso dell'anteprima
allegato di Gmail/Mail su iPhone, che non esegue JS — la lezione resta
leggibile e compilabile invece di mostrare una slide vuota. Nel browser
il player sostituisce il ripiego al primo render (box.innerHTML = '').

Uso:
  python tools/export_single.py <cartella_lesson> [--out file.html]
  python src/new_lesson.py single <cartella_lesson>

Nota: il file cresce con la lezione (testo di tutte le slide piu' eventuali
immagini incorporate in data-URI, ~4/3 della dimensione in base64).
"""
import html as _html
import json
import re
import sys
import tempfile
from pathlib import Path

from common import write_text_atomic

# UTF-8 sul PRIMO import, non solo in main(): il pannello chiama
# export_single() come libreria, senza passare da main(), e su una console
# cp1252 un messaggio con caratteri non-ASCII moriva con UnicodeEncodeError.
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')  # type: ignore[union-attr]
except Exception:
    pass

BASE = Path(__file__).resolve().parent.parent


# ------------------------------------------------------------ ripiego iPhone
# L'anteprima allegato di Gmail/Mail su iOS (QuickLook) NON esegue JavaScript:
# il player, che costruisce le slide da LESSON_DATA, resta una pagina vuota
# (header statico, slide vuota, pulsanti) mentre su Android lo stesso file si
# apre in Chrome e funziona. Per questo il file singolo incorpora anche una
# copia STATICA di tutte le slide dentro #slide, con le attivita' rese come
# controlli nativi (radio, tendine, campi di testo, <details> per le
# flashcards): senza JS la lezione si legge e si compila comunque; con JS il
# primo render del player svuota #slide (box.innerHTML = '') e il ripiego
# sparisce da solo. Le risposte corrette NON vengono marcate nel ripiego.

_IPH_FALLBACK_CSS = """
/* livrea Inchiostro (giro 79): grazie nei titoli, angoli compatti, filetto
   d'accento sui riquadri; stessi colori e ripieghi di prima. */
.iph-fallback{font-size:19px;line-height:1.55;width:100%;overflow-wrap:anywhere}
.iph-banner{background:#131e30;background:var(--card,#131e30);border:1px solid #26365a;
border-color:var(--line,#332a21);border-left:3px solid #a8401c;border-radius:8px;padding:14px 16px;margin:0 0 18px}
.iph-banner b{color:#ffb199;color:var(--accent,#ffb199)}
.iph-slide{border-top:2px solid #26365a;border-color:var(--line,#332a21);margin:26px 0;padding-top:8px}
.iph-slide h2,.iph-slide h3,.iph-slide h4{font-family:Georgia,"Times New Roman",serif;font-weight:700}
.iph-slide h2{font-size:23px;line-height:1.3;margin:8px 0 10px}
.iph-slide h3{font-size:24px;line-height:1.3;margin:12px 0 8px}
.iph-slide h4{font-size:20px;margin:12px 0 6px}
.iph-call{display:inline-block;font-size:13px;font-weight:700;text-transform:uppercase;
letter-spacing:.08em;border:1px solid #e4734d;border-radius:4px;padding:4px 10px;margin:10px 0 4px}
.iph-narr{background:#1e1914;background:var(--card,#1e1914);border-left:3px solid #a8401c;
border-radius:8px;padding:10px 14px}
.iph-fallback fieldset{border:1px solid #26365a;border-color:var(--line,#332a21);
border-radius:8px;margin:14px 0;padding:12px 14px;min-width:0}
.iph-fallback legend{font-size:19px;padding:0 6px}
.iph-opt{display:block;padding:12px 10px;margin:8px 0;background:#29221b;
background:var(--card2,#29221b);border:1px solid #26365a;border-color:var(--line,#332a21);
border-radius:6px;font-size:19px}
.iph-vf{display:inline-block;padding:10px 14px;margin:4px 8px 10px 0;background:#29221b;
background:var(--card2,#29221b);border:1px solid #26365a;border-color:var(--line,#332a21);
border-radius:6px}
.iph-fallback input[type=radio]{width:22px;height:22px;vertical-align:middle;accent-color:var(--accent,#a8401c)}
.iph-fallback input[type=text],.iph-fallback input[type=number],.iph-fallback select{
width:100%;box-sizing:border-box;font-size:17px;padding:12px;margin-top:6px;
border-radius:6px;border:1px solid #d9ccb6;background:#fffcf5;color:#201a14}
.iph-fallback input[type=number]{width:auto;min-width:88px;display:inline-block;
margin:0 6px 0 0;vertical-align:middle}
.iph-fallback select.iph-inline{width:auto;display:inline-block;min-width:140px;margin:0 4px;vertical-align:middle}
.iph-fallback details{background:#29221b;background:var(--card2,#29221b);
border:1px solid #26365a;border-color:var(--line,#332a21);border-radius:8px;padding:12px 14px;margin:10px 0}
.iph-fallback summary{font-size:20px;padding:6px 0;cursor:pointer}
.iph-fallback figure{margin:12px 0}
.iph-fallback blockquote{margin:12px 0;padding:6px 0 6px 14px;
border-left:3px solid var(--accent,#a8401c)}
.iph-fallback img{max-width:100%;height:auto;border-radius:6px}
.iph-fallback figcaption{text-align:center;font-size:16px}
/* se l'anteprima non esegue le animazioni, la slide non deve restare a
   opacity:0: l'ingresso animato viene spento solo finché c'è il ripiego. */
#slide:has(> .iph-fallback){animation:none}
"""

# Marcatori: permettono di aggiornare il ripiego senza duplicarlo se il file
# viene riesportato (o se una vecchia cartella conteneva già una copia).
_FB_START = "<!-- iph-fallback:start -->"
_FB_END = "<!-- iph-fallback:end -->"

# Con JavaScript disattivato (anteprima Mail/QuickLook) i controlli del player
# non esistono: meglio nasconderli, altrimenti restano bottoni e "1 / 0" inerti
# sopra e sotto la copia statica. <noscript> in <head> e' valido e non tocca
# la versione interattiva. L'id dedicato evita che un re-export lo scambi per
# il <noscript> del corpo e lo sostituisca col ripiego.
_IPH_NOSCRIPT_HIDE = """<noscript id="iph-noscript-hide"><style>
#prog,#stat,#score,#streak,#rvw,#examTimer,#btnModeExam,#btnFullTop,
#actmenu,#btnSearch,#hmenu,#pbar,#map,nav,#sbox,#nmbox,#examBanner,
#ovbox,#cfbox,#btnCalmExit,#kbd,.resume-bar{display:none!important}
</style></noscript>
"""


def _parse_lesson_data(data_js):
    """Estrae LESSON_DATA da lesson-data.js; None se assente/illegibile
    (il ripiego e' best-effort: mai far fallire l'export per colpa sua)."""
    try:
        m = re.search(r"window\.LESSON_DATA\s*=\s*(\{.*\})\s*;?\s*$",
                      (data_js or "").strip(), re.S)
        if not m:
            return None
        data = json.loads(m.group(1))
        if isinstance(data, dict) and data.get("slides"):
            return data
    except Exception:
        return None
    return None


def _static_fallback_html(data):
    """HTML statico di tutte le slide, da mettere dentro #slide quando
    JavaScript non parte (anteprima allegato iOS). Nessuna risposta marcata."""
    esc = lambda s: _html.escape("" if s is None else str(s))

    def _dicts(seq):
        return [x for x in (seq or []) if isinstance(x, dict)]

    out = ['<div class="iph-fallback" id="iph-fallback">']
    out.append('<div class="iph-banner"><b>📱 iPhone/iPad:</b> questa è la versione '
               'senza JavaScript della lezione — l\'anteprima della mail non avvia '
               'le attività interattive. Qui sotto trovi già tutte le slide: '
               'rispondi con radio, tendine e campi di testo. Se si vede piccolo, '
               'allarga con due dita (pinch). Nel browser (Safari/Chrome) la '
               'versione interattiva parte da sola.</div>')
    out.append('<p><label><b>Nome e classe:</b><br>'
               '<input type="text" name="iph-nome" autocomplete="name" '
               'autocapitalize="words" spellcheck="false" '
               'placeholder="Il tuo nome e la classe">'
               '</label></p>')
    for idx, s in enumerate(_dicts(data.get("slides"))):
        out.append(f'<section class="iph-slide" id="iph-s{idx + 1}">')
        icon = str(s.get("icon") or "").strip()
        out.append(f"<h2>{idx + 1}. {esc((icon + ' ') if icon else '')}"
                   f"{esc(s.get('title') or '')}</h2>")
        if s.get("banner"):
            out.append(f"<p><b>{esc(s['banner'])}</b></p>")
        blocks = s.get("blocks") if isinstance(s.get("blocks"), list) else []
        for bidx, b in enumerate(blocks):
            if not isinstance(b, dict):
                continue
            nm = f"iph{idx}_{bidx}"
            if b.get("callout"):
                out.append(f'<div class="iph-call">{esc(b["callout"])}</div>')
            elif b.get("h1"):
                out.append(f"<h3>{esc(b['h1'])}</h3>")
            elif b.get("h2"):
                out.append(f"<h4>{esc(b['h2'])}</h4>")
            elif b.get("p"):
                out.append(f"<p>{esc(b['p'])}</p>")
            elif b.get("quote"):
                attr = f" <i>— {esc(b['attr'])}</i>" if b.get("attr") else ""
                out.append(f"<blockquote>{esc(b['quote'])}{attr}</blockquote>")
            elif b.get("list"):
                items = b["list"] if isinstance(b["list"], list) else []
                out.append("<ul>" + "".join(f"<li>{esc(x)}</li>" for x in items) + "</ul>")
            elif b.get("img"):
                img = b["img"] if isinstance(b["img"], dict) else {}
                src = str(img.get("src") or "")
                if not src.startswith("data:image/"):
                    continue
                cap = (f"<figcaption>{esc(img.get('cap') or '')}</figcaption>"
                       if img.get('cap') else "")
                if len(src) > 300000:
                    # la stessa immagine viaggia gia' in LESSON_DATA: non
                    # duplicarla in base64 nel ripiego (peso raddoppiato)
                    out.append(f"<figure>{cap}<p><i>[immagine non inclusa nella "
                               "versione statica: aprilo nel browser per vederla]"
                               "</i></p></figure>")
                else:
                    out.append(f'<figure><img loading="lazy" decoding="async" '
                               f'alt="{esc(img.get("cap") or "")}" '
                               f'src="{esc(src)}">{cap}</figure>')
            elif b.get("quiz"):
                q = b["quiz"] if isinstance(b["quiz"], dict) else {}
                out.append(f"<fieldset><legend><b>Quiz:</b> {esc(q.get('q') or '')}</legend>")
                for oi, o in enumerate(_dicts(q.get("opts"))):
                    out.append(f'<label class="iph-opt"><input type="radio" name="{nm}" '
                               f'value="{chr(65 + oi)}"> {chr(65 + oi)}) {esc(o.get("t") or "")}</label>')
                out.append("</fieldset>")
            elif b.get("scenario"):
                sc = b["scenario"] if isinstance(b["scenario"], dict) else {}
                out.append(f"<p><b>Cosa faresti?</b> {esc(sc.get('situazione') or '')}</p>"
                           "<fieldset><legend>Scegli una risposta</legend>")
                for oi, o in enumerate(_dicts(sc.get("opts"))):
                    out.append(f'<label class="iph-opt"><input type="radio" name="{nm}" '
                               f'value="{chr(65 + oi)}"> {chr(65 + oi)}) {esc(o.get("t") or "")}</label>')
                out.append("</fieldset>")
                if sc.get("conclusione"):
                    out.append(f"<details><summary>Conclusione</summary><p>{esc(sc['conclusione'])}</p></details>")
            elif b.get("vf"):
                out.append("<fieldset><legend><b>Vero o falso:</b> scegli V oppure F</legend>")
                for vi, v in enumerate(_dicts(b["vf"])):
                    out.append(f"<p>{esc(v.get('t') or '')}</p>"
                               f'<label class="iph-vf"><input type="radio" name="{nm}v{vi}" value="V"> Vero</label>'
                               f'<label class="iph-vf"><input type="radio" name="{nm}v{vi}" value="F"> Falso</label>')
                out.append("</fieldset>")
            elif b.get("seq"):
                sq = b["seq"] if isinstance(b["seq"], dict) else {}
                instr = sq.get("instr") or "Scrivi il numero d'ordine accanto a ogni passaggio."
                out.append(f"<p><b>Sequenza:</b> {esc(instr)}</p>")
                passi = sq.get("passi") if isinstance(sq.get("passi"), list) else []
                for pi, passo in enumerate(reversed(passi)):
                    out.append(f'<p><label><input type="number" min="1" max="{max(1, len(passi))}" '
                               f'name="{nm}p{pi}" placeholder="posizione" '
                               f'aria-label="Posizione del passaggio"> {esc(passo)}</label></p>')
            elif b.get("compila"):
                out.append("<p><b>Completa le frasi:</b></p>")
                for ci, item in enumerate(_dicts(b["compila"])):
                    frase = str(item.get("frase") or "")
                    head, _, tail = frase.partition("___")
                    opts = list(item.get("aiuto") or []) + [item.get("risposta") or ""]
                    # MAI la risposta giusta come prima opzione (con il
                    # vecchio reversed lo era sempre: fuga della soluzione).
                    # Rotazione deterministica dal testo della frase, con la
                    # giusta in posizione 1..n-1 (mai in testa).
                    if len(opts) > 1:
                        _pos = 1 + (sum(ord(c) for c in frase) % (len(opts) - 1))
                        _rot = (len(opts) - 1 - _pos) % len(opts)
                        opts = opts[_rot:] + opts[:_rot]
                    sel = (f'<select class="iph-inline" name="{nm}c{ci}" aria-label="Parola mancante">'
                           '<option value="">_____</option>'
                           + "".join(f'<option value="{esc(o)}">{esc(o)}</option>' for o in opts)
                           + "</select>")
                    out.append(f"<p>{esc(head)}{sel}{esc(tail.replace('___', '_____'))}</p>")
            elif b.get("workbook"):
                out.append("<p><b>Quaderno:</b> scrivi la risposta.</p>")
                for wi, w in enumerate(_dicts(b["workbook"])):
                    # niente parole chiave: nel player sono la chiave di
                    # scoring (nascoste); mostrarle nel ripiego darebbe
                    # la risposta. Resta l'aiuto (💡), come nel player.
                    ai = (f"<details><summary>💡 Aiuto</summary><p>{esc(w['ai'])}</p></details>"
                          if w.get("ai") else "")
                    out.append(f"<p>{esc(w.get('q') or '')}{ai}<br>"
                               f'<input type="text" name="{nm}w{wi}" '
                               f'placeholder="Scrivi la risposta" aria-label="Risposta"></p>')
            elif b.get("errore"):
                e = b["errore"] if isinstance(b["errore"], dict) else {}
                out.append(f"<p><b>Trova l'errore:</b> {esc(e.get('brano') or '')}</p>"
                           f'<p>Parola o frase sbagliata: <input type="text" name="{nm}e1" '
                           f'placeholder="..." aria-label="Parola o frase sbagliata"></p>'
                           f'<p>Correzione: <input type="text" name="{nm}e2" '
                           f'placeholder="..." aria-label="Correzione"></p>')
            elif b.get("match"):
                mt = b["match"] if isinstance(b["match"], dict) else {}
                pairs = _dicts(mt.get("pairs"))
                # definizioni ruotate (non specchiate): lo specchio metteva
                # la giusta sempre in posizione simmetrica, prevedibile
                _rotm = (idx + bidx) % len(pairs) if pairs else 0
                defs = pairs[_rotm:] + pairs[:_rotm] if pairs else []
                out.append("<p><b>Abbinamenti:</b> collega ogni termine alla definizione giusta.</p>")
                for mi, pr in enumerate(pairs):
                    opts = '<option value="">— scegli —</option>' + "".join(
                        f'<option value="{chr(65 + di)}">{chr(65 + di)}) {esc(d.get("def") or "")}</option>'
                        for di, d in enumerate(defs))
                    out.append(f'<p><label><b>{mi + 1}. {esc(pr.get("term") or "")}</b><br>'
                               f'<select name="{nm}m{mi}">{opts}</select></label></p>')
            elif b.get("flashcards"):
                fl = b["flashcards"] if isinstance(b["flashcards"], dict) else {}
                out.append("<p><b>Flashcards:</b> tocca un termine per vedere la definizione.</p>")
                for c in _dicts(fl.get("cards")):
                    out.append(f"<details><summary><b>{esc(c.get('t') or '')}</b></summary>"
                               f"<p>{esc(c.get('d') or '')}</p></details>")
            elif b.get("classifica"):
                cl = b["classifica"] if isinstance(b["classifica"], dict) else {}
                cats = []
                for x in (cl.get("cats") or [])[:4]:
                    if isinstance(x, str):
                        cats.append(x)
                    elif isinstance(x, dict):
                        cats.append(x.get("n") or "Categoria")
                    else:
                        cats.append("Categoria")
                out.append(f"<p><b>Classifica:</b> {esc(cl.get('instr') or 'Scegli la categoria giusta per ogni elemento.')}</p>")
                for ci, it in enumerate(_dicts(cl.get("items"))[:10]):
                    opts = '<option value="">— scegli —</option>' + "".join(
                        f'<option value="{k}">{esc(cn)}</option>' for k, cn in enumerate(cats))
                    out.append(f'<p><label>{esc(it.get("t") or "")}<br>'
                               f'<select name="{nm}k{ci}">{opts}</select></label></p>')
            elif b.get("glossario"):
                gl = b["glossario"] if isinstance(b["glossario"], dict) else {}
                out.append("<p><b>Glossario:</b></p>")
                for gr in _dicts(gl.get("groups")):
                    out.append(f"<p><i>{esc(gr.get('modulo') or 'Modulo')}</i></p><ul>"
                               + "".join(f"<li><b>{esc(t.get('t') or '')}</b>: {esc(t.get('d') or '')}</li>"
                                         for t in _dicts(gr.get("terms"))) + "</ul>")
            elif b.get("attr"):
                out.append(f"<p><i>{esc(b['attr'])}</i></p>")
        if s.get("narration"):
            out.append(f'<p class="iph-narr"><i>Spiegazione:</i> {esc(s["narration"])}</p>')
        out.append("</section>")
    out.append("</div>")
    return "".join(out)


def inject_iphone_fallback(html_text, data):
    """Inserisce (o aggiorna) il ripiego statico dentro #slide (+ CSS).

    Se lo shell non ha #slide/noscript lascia il file com'e'. La copia
    precedente, riconosciuta dai marcatori, viene sostituita: nessun
    contenuto duplicato se l'export viene ripetuto.
    """
    def _no_anim(m):
        tag = m.group(0)
        sm = re.search(r'style="([^"]*)"', tag)
        if sm:
            if "animation" in sm.group(1):
                return tag
            return tag[:sm.end(1)] + ";animation:none" + tag[sm.end(1):]
        return tag[:-1] + ' style="animation:none">'

    # via l'eventuale blocco <noscript> aggiunto da un export precedente
    html_text = re.sub(r'<noscript id="iph-noscript-hide">.*?</noscript>\s*',
                       "", html_text, count=1, flags=re.S)
    has_noscript = re.search(r"<noscript>.*?</noscript>", html_text, re.S)
    slide = re.search(r'<div id="slide"[^>]*>', html_text)
    if not has_noscript and not slide:
        return html_text
    if 'id="iph-fallback"' in html_text and _FB_START not in html_text:
        # ripiego di una versione precedente (senza marcatori): non
        # aggiungerne un secondo sopra quello già presente, ma evita che
        # la slide resti a opacity:0 se le animazioni non partono.
        return re.sub(r'<div id="slide"[^>]*>', _no_anim, html_text, count=1)
    html_text = re.sub(re.escape(_FB_START) + r".*?" + re.escape(_FB_END),
                       "", html_text, count=1, flags=re.S)
    html_text = re.sub(r'<style id="iph-fallback-css">.*?</style>\s*',
                       "", html_text, count=1, flags=re.S)
    fb = _FB_START + _static_fallback_html(data) + _FB_END
    if has_noscript:
        out = re.sub(r"<noscript>.*?</noscript>", lambda m: fb, html_text,
                     count=1, flags=re.S)
    else:
        m = re.search(r'<div id="slide"[^>]*>', html_text)
        if not m:
            return html_text
        out = html_text[:m.end()] + fb + html_text[m.end():]

    # L'anteprima statica non deve partire da opacity:0 (slideIn): se non
    # esegue le animazioni, il ripiego resterebbe invisibile. render() del
    # player azzera questo stile al primo disegno, quindi la lezione
    # interattiva continua ad animarsi normalmente.
    out = re.sub(r'<div id="slide"[^>]*>', _no_anim, out, count=1)
    css = '<style id="iph-fallback-css">\n' + _IPH_FALLBACK_CSS + "\n</style>\n"
    if re.search(r"</head>", out, re.I):
        out = re.sub(r"</head>", lambda m: css + _IPH_NOSCRIPT_HIDE + m.group(0),
                     out, count=1, flags=re.I)
    else:
        out = css + out
    return out


def export_single(lesson_dir, out_path=None):
    """Crea <nome>_singola.html dentro la cartella della lezione (o in `out_path`).
    Ritorna il Path del file creato."""
    out = Path(lesson_dir).resolve()
    # produzione: la lezione deve stare dentro BASE; per i test in temp dir consentiamo fuori BASE
    try:
        out.relative_to(BASE.resolve())
        inside = True
    except Exception:
        inside = False
        # fuori da BASE consentito solo se è un temp dir di test (contiene index.html)
        # in produzione il chiamante (panel) passa sempre una lezione dentro BASE
        if not out.is_dir() or not (out / "index.html").exists():
            raise ValueError(f"Lezione non trovata: {lesson_dir} (manca index.html)")
    if inside and (not out.is_dir() or not (out / "index.html").exists()):
        raise ValueError(f"Lezione non trovata: {lesson_dir} (manca index.html)")
    html = (out / "index.html").read_text(encoding="utf-8")
    css = (out / "main.css").read_text(encoding="utf-8")
    data_js = (out / "lesson-data.js").read_text(encoding="utf-8")
    main_js = (out / "main.js").read_text(encoding="utf-8")

    # 1. CSS inline
    html = re.sub(r'<link rel="stylesheet" href="[^"]+">',
                  lambda m: "<style>\n" + css + "\n</style>", html, count=1)
    # Un file singolo non ha manifest, service worker né server: via i
    # riferimenti che, aperti via http, farebbero richieste 404 in console.
    html = re.sub(r'<link rel="manifest"[^>]*>', "", html)
    html = re.sub(r'<script>window\.LESSON_DIR = [^<]*</script>',
                  '<script>window.LESSON_DIR = "";</script>', html)

    # 2. audio: il player e' di testo e non riproduce gli mp3 (nessun motore
    # audio, la narrazione e' testo). Le lezioni vecchie citano ancora le
    # tracce narration-XX.mp3 in lesson-data.js: incorporarle in base64
    # gonfiava il file unico di ~2,5 MB senza che nulla le suonasse. Si tolgono
    # i campi audio (audio/words/caption) dai dati inline; il resto identico.
    _data = _parse_lesson_data(data_js)
    if _data is not None:
        for _s in _data.get("slides") or []:
            if isinstance(_s, dict):
                for _k in ("audio", "words", "caption"):
                    _s.pop(_k, None)
        data_inline = ("window.LESSON_DATA = "
                       + json.dumps(_data, ensure_ascii=False) + ";\n")
    else:
        data_inline = data_js
    # un testo della lezione (docx/LLM) con la sequenza </script> chiuderebbe
    # lo script inline e spezzerebbe il file: in JSON <\/script> vale
    # "</script>", il valore non cambia (sul .js esterno non serve, qui si').
    # Stessa cosa per U+2028/U+2029: in JS sono terminatori di riga, e
    # json.dumps(ensure_ascii=False) li lascia letterali (dumps_js li escapa).
    data_inline = (data_inline.replace("</script>", "<\\/script>")
                   .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))

    # 3. script inline (lesson-data.js poi main.js)
    def _script_repl(m):
        src = m.group(1)
        if src.startswith("lesson-data"):
            return "<script>\n" + data_inline + "\n</script>"
        return "<script>\n" + main_js + "\n</script>"

    html = re.sub(r'<script src="([^"]+)"></script>', _script_repl, html)

    # 4. ripiego statico per iPhone/iPad (anteprima allegato senza JavaScript):
    #    best-effort, non deve mai far fallire l'export. `_data` arriva gia'
    #    dal passo 2 (stesso LESSON_DATA, senza rileggere/riparsare).
    try:
        if _data:
            html = inject_iphone_fallback(html, _data)
    except Exception:
        pass

    if out_path is None:
        stem = out.name.replace("_lesson", "")
        out_path = out / f"{stem}_singola.html"
    out_path = Path(out_path)
    write_text_atomic(out_path, html)
    return out_path


def rebuild_single_from_file(path, out_path=None):
    """Ricostruisce un HTML singolo esistente che non ha più la cartella lezione.

    I file prodotti con `--single` senza `--keep-folder` sono l'unica copia dei
    dati: LESSON_DATA è incorporato nello script inline. Qui lo si estrae e si
    rigenera il file con il template/player correnti (quindi eredita anche i
    fix di compatibilità iPhone e il ripiego statico senza JavaScript).
    Ritorna il Path aggiornato, oppure None se il file non è un HTML lezione.
    """
    src = Path(path)
    try:
        html = src.read_text(encoding="utf-8")
    except OSError:
        return None
    i = html.find("window.LESSON_DATA")
    if i < 0:
        return None
    j = html.find("</script>", i)
    if j < 0:
        return None
    data = _parse_lesson_data(html[i:j])
    if not data:
        return None
    m = re.search(r'<html[^>]*data-theme="(light|dark)"', html)
    tema = m.group(1) if m else "dark"
    titolo = str(data.get("titolo") or src.stem)
    if src.name.endswith("_singola.html"):
        stem = src.name[:-len("_singola.html")]
    else:
        stem = src.stem
    from player_template import write_player
    with tempfile.TemporaryDirectory(prefix="lesson_single_") as td:
        lezione = Path(td) / (stem + "_lesson")
        lezione.mkdir()
        write_player(lezione, titolo, tema=tema)
        dati = (json.dumps(data, ensure_ascii=False)
                .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
        (lezione / "lesson-data.js").write_text(
            "window.LESSON_DATA = " + dati + ";\n", encoding="utf-8")
        return export_single(lezione, out_path=out_path or src)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except Exception:
        pass
    args = sys.argv[1:]
    lesson = None
    out_path = None
    i = 0
    while i < len(args):
        if args[i] == "--out" and i + 1 < len(args):
            out_path = args[i + 1]
            i += 2
        elif not args[i].startswith("--"):
            lesson = args[i]
            i += 1
        else:
            i += 1
    if not lesson:
        print(__doc__)
        sys.exit(1)
    try:
        p = export_single(lesson, out_path)
        mb = p.stat().st_size / 1024 / 1024
        print(f"→ HTML singolo pronto: {p}")
        print(f"  dimensione: {mb:.1f} MB — apri con doppio clic nel browser")
    except Exception as e:  # noqa: BLE001
        print(f"✗ Esportazione fallita: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
