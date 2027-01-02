# -*- coding: utf-8 -*-
"""Registro unico dei tipi di attività della lezione.

Ogni tipo (quiz, vero/falso, sequenza, compila, quaderno, scenario, trova
l'errore, classifica, flashcards, abbinamenti, scelta multipla, trova
l'intruso, trova la domanda, sondaggio) è definito QUI una volta sola:
schema JSON per il prompt, normalizzazione della risposta LLM, soglia di
utilizzabilità, costruzione del blocco per il player, validazione e conteggio
per il report. Prima le stesse regole erano ripetute in cinque punti diversi
(new_lesson, build_slides, _modulo_ha, common.validate_lesson, prompt), con il
rischio continuo che una soglia cambiata in un punto non valesse negli altri.

Il modulo è puro (niente I/O, niente config): lo usano la pipeline
(new_lesson.py), la validazione (common.py), il ripiego statico iPhone
(export_single.py) e i test.
"""
from __future__ import annotations

import copy
import difflib
import html as _html
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional


# --------------------------------------------------------------- opzioni
def norm_opts(raw, maxn=4):
    """Opzioni LLM pulite: distinte (case-insensitive), max `maxn`,
    con esattamente una corretta (la prima) e almeno una. Conserva le
    chiavi extra (feedback/conseguenza) presenti nell'input."""
    seen = set()
    out = []
    for o in raw or []:
        if not isinstance(o, dict) or not str(o.get("testo") or "").strip():
            continue
        t = str(o["testo"]).strip()
        key = t.lower()
        if key in seen:
            continue
        seen.add(key)
        item = dict(o)
        item["testo"] = t
        item["corretta"] = bool(o.get("corretta"))
        out.append(item)
    if not out:
        return []
    first_correct = next((o for o in out if o["corretta"]), None)
    if first_correct is None:
        out[0]["corretta"] = True
        first_correct = out[0]
    for o in out:
        if o is not first_correct:
            o["corretta"] = False
    if len(out) > maxn:
        out = [first_correct] + [o for o in out if o is not first_correct][:maxn - 1]
    if len(out) < 2 and out and out[0]["corretta"]:
        out.append({"testo": "Nessuna delle precedenti.", "corretta": False,
                    "feedback": "Rileggi il modulo e prova di nuovo."})
    return out


def extra_max(profilo: Any) -> int:
    """Quante attività extra mostrare per modulo, in base alla durata.

    breve: 3 · standard: 4 · approfondita: 5. Prima erano sempre 4, quindi
    una lezione da 6-8 moduli diventava lunghissima e una breve troppo densa.
    """
    durata = (profilo or {}).get("durata", "standard") if isinstance(profilo, dict) else "standard"
    if durata == "breve":
        return 3
    if durata == "approfondita":
        return 5
    return EXTRA_MAX


def max_opzioni(profilo: Any) -> int:
    """Numero massimo di opzioni per domanda."""
    return 4


def taglia_opzioni(opts, maxn):
    """Riduce le opzioni a `maxn` senza perdere quella corretta."""
    if len(opts) <= maxn:
        return opts
    giusta = next((o for o in opts if o.get("ok")), None)
    altre = [o for o in opts if o is not giusta]
    if giusta is None:
        return opts[:maxn]
    return [giusta] + altre[:maxn - 1]


# --------------------------------------------------------------- normalizzatori
def _norm_quiz(value):
    q = value
    if not (isinstance(q, dict) and q.get("domanda")):
        return None
    opts = norm_opts(q.get("opzioni") if isinstance(q.get("opzioni"), list) else [])
    if len(opts) < 2:
        return None
    return {"domanda": str(q["domanda"]), "opzioni": opts,
            "ok": str(q.get("ok") or ""), "ko": str(q.get("ko") or "")}


def _norm_multi(value):
    """Scelta multipla con PIÙ risposte corrette: almeno 2 giuste e 1 errata."""
    if not (isinstance(value, dict) and value.get("domanda")):
        return None
    raw = value.get("opzioni") if isinstance(value.get("opzioni"), list) else []
    visti = set()
    opts = []
    for o in raw:
        if not isinstance(o, dict) or not str(o.get("testo") or "").strip():
            continue
        t = str(o["testo"]).strip()
        if t.lower() in visti:
            continue
        visti.add(t.lower())
        opts.append({"testo": t, "corretta": bool(o.get("corretta")),
                     "feedback": str(o.get("feedback") or "")})
    if len(opts) > 5:
        giuste = [o for o in opts if o["corretta"]][:3]
        sbagliate = [o for o in opts if not o["corretta"]][:2]
        opts = [o for o in opts if o in giuste or o in sbagliate]
    n_ok = sum(1 for o in opts if o["corretta"])
    if len(opts) < 3 or n_ok < 2 or n_ok == len(opts):
        return None
    return {"domanda": str(value["domanda"]), "opzioni": opts,
            "ok": str(value.get("ok") or ""), "ko": str(value.get("ko") or "")}


def _norm_intruso(value):
    """Trova l'intruso: 4-5 elementi, uno non appartiene al gruppo."""
    if not (isinstance(value, dict) and isinstance(value.get("elementi"), list)):
        return None
    visti = set()
    items = []
    for x in value["elementi"]:
        t = " ".join(str(x).split())[:80]
        if not t or t.lower() in visti:
            continue
        visti.add(t.lower())
        items.append(t)
    items = items[:5]
    intruso = " ".join(str(value.get("intruso") or "").split())
    match = next((x for x in items if x.lower() == intruso.lower()), None)
    if len(items) < 4 or not match:
        return None
    return {"istruzione": str(value.get("istruzione") or
                              "Quale elemento non appartiene al gruppo?"),
            "elementi": items, "intruso": match,
            "spiegazione": str(value.get("spiegazione") or "")}


def _norm_invertita(value):
    """Trova la domanda: data una risposta, scegli la domanda che le corrisponde."""
    if not (isinstance(value, dict) and value.get("risposta")):
        return None
    raw = value.get("opzioni") if isinstance(value.get("opzioni"), list) else []
    opts = norm_opts(raw, maxn=4)
    if len(opts) < 2:
        return None
    return {"risposta": str(value["risposta"]), "opzioni": opts,
            "ok": str(value.get("ok") or ""), "ko": str(value.get("ko") or "")}


def _norm_sondaggio(value):
    """Sondaggio di opinione: domanda aperta a tutti, nessuna risposta giusta."""
    if not (isinstance(value, dict) and value.get("domanda")):
        return None
    raw = value.get("opzioni") if isinstance(value.get("opzioni"), list) else []
    opts = []
    visti = set()
    for o in raw:
        t = " ".join(str(o.get("testo") if isinstance(o, dict) else o or "").split())[:140]
        if not t or t.lower() in visti:
            continue
        visti.add(t.lower())
        opts.append(t)
    if len(opts) < 2:
        return None
    return {"domanda": str(value["domanda"])[:220], "opzioni": opts[:4],
            "riflessione": str(value.get("riflessione") or "")[:300]}


def _norm_abbinamenti(value):
    if not isinstance(value, list):
        return []
    return [a for a in value if isinstance(a, dict)]


def _norm_vf(value):
    if not isinstance(value, list):
        return []
    good = []
    visti = set()
    for v in value:
        if (isinstance(v, dict) and v.get("affermazione")
                and isinstance(v.get("vero"), bool)):
            testo = str(v["affermazione"])
            chiave = testo.strip().lower()
            if chiave in visti:
                continue
            visti.add(chiave)
            good.append({"affermazione": testo,
                         "vero": v["vero"],
                         "spiegazione": str(v.get("spiegazione") or "")})
    return good[:4]


def _norm_seq(value):
    if not (isinstance(value, dict) and isinstance(value.get("passi"), list)):
        return None
    passi = []
    visti = set()
    for p in value["passi"]:
        t = str(p).strip()
        if t and t.lower() not in visti:
            visti.add(t.lower())
            passi.append(t)
    if len(passi) < 3:
        return None
    return {"istruzione": str(value.get("istruzione") or ""), "passi": passi[:6]}


def _norm_compila(value):
    if not isinstance(value, list):
        return []
    good = []
    for c in value:
        if not (isinstance(c, dict) and c.get("frase")
                and "___" in str(c["frase"]) and c.get("risposta")):
            continue
        risp = str(c["risposta"]).strip()
        aiuto_raw = c.get("aiuto") if isinstance(c.get("aiuto"), list) else []
        aiuti = [str(a).strip() for a in aiuto_raw
                 if str(a).strip() and str(a).strip() != risp]
        good.append({"frase": str(c["frase"]), "risposta": risp,
                     "aiuto": aiuti[:3]})
    return good[:4]


def _norm_scenario(value):
    # idempotente: accetta anche la forma già normalizzata (un oggetto), cosi'
    # normalizzare due volte (es. _check_struct e poi il validatore) non perde
    # l'attività.
    if isinstance(value, dict) and value.get("situazione"):
        value = [value]
    if not (isinstance(value, list) and value and isinstance(value[0], dict)):
        return None
    s0 = value[0]
    raw_opts = s0.get("opzioni") if isinstance(s0.get("opzioni"), list) else []
    opts = norm_opts(raw_opts)
    for o in opts:
        o.setdefault("conseguenza", "")
    if not (s0.get("situazione") and len(opts) >= 2):
        return None
    return {"situazione": str(s0["situazione"]), "opzioni": opts[:3],
            "conclusione": str(s0.get("conclusione") or "")}


def _norm_errori(value):
    if not isinstance(value, list):
        return []
    good = []
    visti = set()
    for e0 in value:
        if not (isinstance(e0, dict) and e0.get("brano") and e0.get("correzione")):
            continue
        chiave = str(e0["brano"]).strip().lower()
        if chiave in visti:
            continue
        visti.add(chiave)
        # "sbagliato" e' la chiave della forma gia' normalizzata: cosi'
        # normalizzare due volte non perde la parola sbagliata.
        wrong = str(e0.get("errore") or e0.get("sbagliato") or "").strip()
        if wrong:
            bw = set(w.lower().strip(".,;:!?»«()")
                     for w in wrong.split() if len(w) > 2)
            brw = set(w.lower().strip(".,;:!?»«()")
                      for w in str(e0["brano"]).split())
            if not bw or not bw.issubset(brw):
                wrong = ""
        good.append({"brano": str(e0["brano"]), "sbagliato": wrong,
                     "correzione": str(e0["correzione"]),
                     "spiegazione": str(e0.get("spiegazione") or "")})
    return good[:2]


def _norm_classifica(value):
    if not isinstance(value, dict):
        return None
    cats_raw = value.get("categorie") if isinstance(value.get("categorie"), list) else []
    cats = [str(x).strip()[:40] for x in cats_raw if str(x).strip()][:3]
    items_raw = value.get("elementi") if isinstance(value.get("elementi"), list) else []
    items = []
    visti = set()
    for it in items_raw:
        if not isinstance(it, dict):
            continue
        t = str(it.get("testo") or "").strip()[:60]
        cat = str(it.get("categoria") or "").strip()
        if not t or cat not in cats or (t.lower(), cat) in visti:
            continue
        visti.add((t.lower(), cat))
        items.append({"testo": t, "categoria": cat})
    if len(cats) >= 2 and len(items) >= 4 and \
            all(any(i["categoria"] == c for i in items) for c in cats):
        return {"istruzione": str(value.get("istruzione") or
                                  "Assegna ogni elemento alla categoria giusta."),
                "categorie": cats, "elementi": items[:6]}
    return None


def _norm_flashcards(value):
    if not isinstance(value, list):
        return []
    good = []
    visti = set()
    for f0 in value:
        if isinstance(f0, dict) and f0.get("termine") and f0.get("definizione"):
            termine = str(f0["termine"])
            chiave = termine.strip().lower()
            if chiave in visti:
                continue
            visti.add(chiave)
            good.append({"termine": termine,
                         "definizione": str(f0["definizione"])})
    return good[:4]


def _norm_workbook(value):
    if not isinstance(value, list):
        return []
    good = []
    visti = set()
    for w0 in value:
        if not isinstance(w0, dict) or not w0.get("domanda") or not w0.get("risposta"):
            continue
        chiave = " ".join(str(w0["domanda"]).split()).lower()
        if chiave in visti:
            continue
        visti.add(chiave)
        risp = " ".join(str(w0["risposta"]).split())[:200]
        if not risp:
            continue
        parole_risposta = risp.split()
        limite = max(1, len(parole_risposta) // 2)
        chiavi = []
        for k in (w0.get("chiavi") or []):
            k = " ".join(str(k).split()).lower()
            if k and len(k.split()) <= limite and k not in chiavi:
                chiavi.append(k)
        if not chiavi:
            parole = [p.lower() for p in parole_risposta if len(p) > 3]
            chiavi = (parole or [p.lower() for p in parole_risposta])[:2]
        if not chiavi:
            continue
        good.append({"domanda": str(w0["domanda"])[:220],
                     "risposta": risp,
                     "chiavi": chiavi,
                     "spiegazione": str(w0.get("spiegazione") or ""),
                     "aiuto": str(w0.get("aiuto") or "")})
    return good[:4]


# --------------------------------------------------------------- soglie (gate)
def _usable_quiz(v):
    return bool(v)


def _usable_abbinamenti(v):
    return isinstance(v, list) and len(v) >= 2


def _usable_vf(v):
    return isinstance(v, list) and len(v) >= 2


def _usable_seq(v):
    return isinstance(v, dict) and len(v.get("passi") or []) >= 3


def _usable_compila(v):
    return isinstance(v, list) and len(v) >= 2


def _usable_scenario(v):
    if isinstance(v, dict):
        return bool(v.get("situazione"))
    return isinstance(v, list) and len(v) >= 1


def _usable_errori(v):
    return isinstance(v, list) and len(v) >= 1


def _usable_classifica(v):
    return isinstance(v, dict) and len(v.get("elementi") or []) >= 4


def _usable_flashcards(v):
    return isinstance(v, list) and len(v) >= 2


def _usable_workbook(v):
    return (isinstance(v, list) and len(v) >= 2 and all(
        isinstance(x, dict) and x.get("risposta") and x.get("chiavi")
        for x in v))


def _usable_multi(v):
    if not (isinstance(v, dict) and v.get("domanda")):
        return False
    opts = v.get("opzioni") or []
    n_ok = sum(1 for o in opts if isinstance(o, dict) and o.get("corretta"))
    return len(opts) >= 3 and n_ok >= 2 and n_ok < len(opts)


def _usable_intruso(v):
    return (isinstance(v, dict) and len(v.get("elementi") or []) >= 4
            and v.get("intruso") in (v.get("elementi") or []))


def _usable_invertita(v):
    return (isinstance(v, dict) and bool(v.get("risposta"))
            and len(v.get("opzioni") or []) >= 2)


def _usable_sondaggio(v):
    return (isinstance(v, dict) and bool(v.get("domanda"))
            and len(v.get("opzioni") or []) >= 2)


# --------------------------------------------------------------- costruttori slide
def _build_vf(v, i, ctx):
    if len(v) < 2:
        return None
    items = [{"t": x["affermazione"], "ok": x["vero"],
              "fb": x.get("spiegazione") or ""} for x in v[:4]]
    return (f"Vero o falso — modulo {i + 1}",
            [{"callout": "Vero o falso"}, {"vf": items}],
            "Ora un gioco rapido: giudica se queste affermazioni sono vere o false.",
            ctx["icons"]["vf"])


def _build_compila(v, i, ctx):
    if len(v) < 2:
        return None
    items = [{"frase": x["frase"], "risposta": x["risposta"],
              "aiuto": x.get("aiuto") or [""]} for x in v[:4]]
    return (f"Compila il vuoto — modulo {i + 1}",
            [{"callout": "Compila il vuoto"}, {"compila": items}],
            "Completa le frasi: clicca il vuoto e scegli la parola giusta tra le opzioni.",
            ctx["icons"]["compila"])


def _build_workbook(v, i, ctx):
    if len(v) < 2:
        return None
    items = [{"q": x["domanda"], "r": x["risposta"],
              "k": x.get("chiavi") or [],
              "sp": x.get("spiegazione") or "",
              "ai": x.get("aiuto") or ""} for x in v[:4]]
    return (f"Quaderno — modulo {i + 1}",
            [{"callout": "Quaderno di esercizi"}, {"workbook": items}],
            "Ora rispondi per iscritto: scrivi la risposta a ogni domanda.",
            ctx["icons"]["workbook"])


def _build_seq(v, i, ctx):
    if not (isinstance(v, dict) and len(v.get("passi", [])) >= 3):
        return None
    return (f"Metti in ordine — modulo {i + 1}",
            [{"callout": "Sequenza"},
             {"seq": {"instr": v.get("istruzione")
                      or "Clicca i passaggi nell'ordine corretto.",
                      "passi": v["passi"]}}],
            "Rimetti in ordine i passaggi: cliccali nella sequenza corretta.",
            ctx["icons"]["seq"])


def _build_scenario(v, i, ctx):
    if not (isinstance(v, dict) and v.get("situazione")):
        return None
    opts = [{"t": o["testo"], "ok": o["corretta"],
             "fb": o.get("conseguenza") or ""} for o in v.get("opzioni", [])]
    if not opts:
        return None
    return (f"Cosa faresti? — modulo {i + 1}",
            [{"callout": "Scenario"},
             {"scenario": {"situazione": v["situazione"], "opts": opts,
                           "conclusione": v.get("conclusione") or ""}}],
            "Mettiti alla prova con un caso concreto: scegli l'azione più corretta.",
            ctx["icons"]["scenario"])


def _build_flashcards(v, i, ctx):
    if len(v) < 2:
        return None
    cards = [{"t": c["termine"], "d": c["definizione"]} for c in v[:4]]
    return (f"Flashcards — modulo {i + 1}",
            [{"callout": "Flashcards"},
             {"flashcards": {"instr": "Studia le carte: clicca per girarle, poi mettiti alla prova.",
                             "cards": cards}}],
            "Ecco le carte di studio: girale per memorizzare i concetti chiave, poi verifica te stesso.",
            ctx["icons"]["flash"])


def _build_errori(v, i, ctx):
    if not v:
        return None
    e0 = v[0]
    return (f"Trova l'errore — modulo {i + 1}",
            [{"callout": "Trova l'errore"},
             {"errore": {"brano": e0["brano"], "sbagliato": e0.get("sbagliato") or "",
                         "correzione": e0["correzione"],
                         "spiegazione": e0.get("spiegazione") or ""}}],
            "Caccia all'errore: leggi il brano, individua la parte sbagliata e correggila.",
            ctx["icons"]["errore"])


def _build_multi(v, i, ctx):
    if not (isinstance(v, dict) and v.get("domanda")):
        return None
    opts = [{"t": o["testo"], "ok": bool(o["corretta"]),
             "fb": o.get("feedback") or ""} for o in v.get("opzioni", [])]
    if sum(1 for o in opts if o["ok"]) < 2 or all(o["ok"] for o in opts):
        return None
    return (f"Scegli tutte le risposte corrette — modulo {i + 1}",
            [{"callout": "Più risposte corrette"},
             {"multi": {"q": v["domanda"], "opts": opts,
                        "ok": v.get("ok") or "Esatto!",
                        "ko": v.get("ko") or "Rileggi e prova di nuovo."}}],
            "Qui più di una risposta è corretta: selezionale tutte e poi controlla.",
            ctx["icons"]["multi"])


def _build_intruso(v, i, ctx):
    if not (isinstance(v, dict) and len(v.get("elementi") or []) >= 4
            and v.get("intruso") in v["elementi"]):
        return None
    items = list(v["elementi"])
    return (f"Trova l'intruso — modulo {i + 1}",
            [{"callout": "Trova l'intruso"},
             {"intruso": {"instr": v.get("istruzione")
                          or "Quale elemento non appartiene al gruppo?",
                          "items": items, "ok": items.index(v["intruso"]),
                          "fb": v.get("spiegazione") or ""}}],
            "Uno di questi elementi non c'entra: individualo e leggi perché.",
            ctx["icons"]["intruso"])


def _build_invertita(v, i, ctx):
    if not (isinstance(v, dict) and v.get("risposta") and len(v.get("opzioni") or []) >= 2):
        return None
    opts = [{"t": o["testo"], "ok": bool(o["corretta"]),
             "fb": o.get("feedback") or ""} for o in v.get("opzioni", [])]
    if not any(o["ok"] for o in opts):
        return None
    return (f"Trova la domanda — modulo {i + 1}",
            [{"callout": "Trova la domanda"},
             {"invertita": {"instr": "Quale domanda corrisponde a questa risposta?",
                            "risposta": v["risposta"], "opts": opts,
                            "ok": v.get("ok") or "Esatto!",
                            "ko": v.get("ko") or "Rileggi e prova di nuovo."}}],
            "Data questa risposta, scegli la domanda che le corrisponde.",
            ctx["icons"]["invertita"])


def _build_sondaggio(v, i, ctx):
    if not (isinstance(v, dict) and v.get("domanda") and len(v.get("opzioni") or []) >= 2):
        return None
    return (f"La tua opinione — modulo {i + 1}",
            [{"callout": "Opinione"},
             {"sondaggio": {"q": v["domanda"], "opts": list(v["opzioni"]),
                            "riflessione": v.get("riflessione") or ""}}],
            "Non ci sono risposte sbagliate: scegli quella che ti rappresenta e leggi la riflessione.",
            ctx["icons"]["sondaggio"])


def _build_classifica(v, i, ctx):
    if not (isinstance(v, dict) and v.get("categorie") and v.get("elementi")):
        return None
    cats = v["categorie"]
    items = [{"t": e2["testo"], "cat": cats.index(e2["categoria"])}
             for e2 in v["elementi"] if e2.get("categoria") in cats]
    if len(items) < 4:
        return None
    return (f"Trascina nella categoria — modulo {i + 1}",
            [{"callout": "Trascina nella categoria"},
             {"classifica": {"instr": v.get("istruzione") or
                             "Trascina ogni elemento nella categoria giusta.",
                             "cats": cats, "items": items}}],
            "Ora ordina gli elementi: trascina o clicca ciascuno nella categoria giusta.",
            ctx["icons"]["classifica"])


# --------------------------------------------------------------- ripiego statico iPhone
def _fb_esc(value):
    return _html.escape("" if value is None else str(value))


def _fb_dicts(seq):
    return [x for x in (seq or []) if isinstance(x, dict)]


def _fb_quiz(block, nm, idx, bidx):
    q = block if isinstance(block, dict) else {}
    out = [f"<fieldset><legend><b>Quiz:</b> {_fb_esc(q.get('q') or '')}</legend>"]
    for oi, o in enumerate(_fb_dicts(q.get("opts"))):
        letter = chr(65 + oi)
        out.append(f'<label class="iph-opt"><input type="radio" name="{nm}" '
                   f'value="{letter}"> {letter}) {_fb_esc(o.get("t") or "")}</label>')
    out.append("</fieldset>")
    return "".join(out)


def _fb_scenario(block, nm, idx, bidx):
    sc = block if isinstance(block, dict) else {}
    out = [f"<p><b>Cosa faresti?</b> {_fb_esc(sc.get('situazione') or '')}</p>"
           "<fieldset><legend>Scegli una risposta</legend>"]
    for oi, o in enumerate(_fb_dicts(sc.get("opts"))):
        letter = chr(65 + oi)
        out.append(f'<label class="iph-opt"><input type="radio" name="{nm}" '
                   f'value="{letter}"> {letter}) {_fb_esc(o.get("t") or "")}</label>')
    out.append("</fieldset>")
    if sc.get("conclusione"):
        out.append(f"<details><summary>Conclusione</summary><p>{_fb_esc(sc['conclusione'])}</p></details>")
    return "".join(out)


def _fb_vf(block, nm, idx, bidx):
    out = ["<fieldset><legend><b>Vero o falso:</b> scegli V oppure F</legend>"]
    for vi, v in enumerate(_fb_dicts(block)):
        out.append(f"<p>{_fb_esc(v.get('t') or '')}</p>"
                   f'<label class="iph-vf"><input type="radio" name="{nm}v{vi}" value="V"> Vero</label>'
                   f'<label class="iph-vf"><input type="radio" name="{nm}v{vi}" value="F"> Falso</label>')
    out.append("</fieldset>")
    return "".join(out)


def _fb_seq(block, nm, idx, bidx):
    sq = block if isinstance(block, dict) else {}
    instr = sq.get("instr") or "Scrivi il numero d'ordine accanto a ogni passaggio."
    out = [f"<p><b>Sequenza:</b> {_fb_esc(instr)}</p>"]
    passi = sq.get("passi") if isinstance(sq.get("passi"), list) else []
    for pi, passo in enumerate(reversed(passi)):
        out.append(f'<p><label><input type="number" min="1" max="{max(1, len(passi))}" '
                   f'name="{nm}p{pi}" placeholder="posizione" '
                   f'aria-label="Posizione del passaggio"> {_fb_esc(passo)}</label></p>')
    return "".join(out)


def _fb_compila(block, nm, idx, bidx):
    out = ["<p><b>Completa le frasi:</b></p>"]
    for ci, item in enumerate(_fb_dicts(block)):
        frase = str(item.get("frase") or "")
        head, _, tail = frase.partition("___")
        opts = list(item.get("aiuto") or []) + [item.get("risposta") or ""]
        # MAI la risposta giusta come prima opzione: rotazione deterministica
        # dal testo della frase, con la giusta in posizione 1..n-1.
        if len(opts) > 1:
            _pos = 1 + (sum(ord(c) for c in frase) % (len(opts) - 1))
            _rot = (len(opts) - 1 - _pos) % len(opts)
            opts = opts[_rot:] + opts[:_rot]
        sel = (f'<select class="iph-inline" name="{nm}c{ci}" aria-label="Parola mancante">'
               '<option value="">_____</option>'
               + "".join(f'<option value="{_fb_esc(o)}">{_fb_esc(o)}</option>' for o in opts)
               + "</select>")
        out.append(f"<p>{_fb_esc(head)}{sel}{_fb_esc(tail.replace('___', '_____'))}</p>")
    return "".join(out)


def _fb_workbook(block, nm, idx, bidx):
    out = ["<p><b>Quaderno:</b> scrivi la risposta.</p>"]
    for wi, w in enumerate(_fb_dicts(block)):
        # niente parole chiave: sono la chiave di scoring nascosta nel player
        ai = (f"<details><summary>💡 Aiuto</summary><p>{_fb_esc(w['ai'])}</p></details>"
              if w.get("ai") else "")
        out.append(f"<p>{_fb_esc(w.get('q') or '')}{ai}<br>"
                   f'<input type="text" name="{nm}w{wi}" '
                   f'placeholder="Scrivi la risposta" aria-label="Risposta"></p>')
    return "".join(out)


def _fb_errore(block, nm, idx, bidx):
    e = block if isinstance(block, dict) else {}
    return (f"<p><b>Trova l'errore:</b> {_fb_esc(e.get('brano') or '')}</p>"
            f'<p>Parola o frase sbagliata: <input type="text" name="{nm}e1" '
            f'placeholder="..." aria-label="Parola o frase sbagliata"></p>'
            f'<p>Correzione: <input type="text" name="{nm}e2" '
            f'placeholder="..." aria-label="Correzione"></p>')


def _fb_match(block, nm, idx, bidx):
    mt = block if isinstance(block, dict) else {}
    pairs = _fb_dicts(mt.get("pairs"))
    # definizioni ruotate (non specchiate): lo specchio metteva la giusta
    # sempre in posizione simmetrica, prevedibile
    _rotm = (idx + bidx) % len(pairs) if pairs else 0
    defs = pairs[_rotm:] + pairs[:_rotm] if pairs else []
    out = ["<p><b>Abbinamenti:</b> collega ogni termine alla definizione giusta.</p>"]
    for mi, pr in enumerate(pairs):
        opts = '<option value="">— scegli —</option>' + "".join(
            f'<option value="{chr(65 + di)}">{chr(65 + di)}) {_fb_esc(d.get("def") or "")}</option>'
            for di, d in enumerate(defs))
        out.append(f'<p><label><b>{mi + 1}. {_fb_esc(pr.get("term") or "")}</b><br>'
                   f'<select name="{nm}m{mi}">{opts}</select></label></p>')
    return "".join(out)


def _fb_multi(block, nm, idx, bidx):
    mp = block if isinstance(block, dict) else {}
    out = [f"<fieldset><legend><b>Più risposte corrette:</b> {_fb_esc(mp.get('q') or '')}</legend>"]
    for oi, o in enumerate(_fb_dicts(mp.get("opts"))):
        out.append(f'<label class="iph-opt"><input type="checkbox" name="{nm}m{oi}"> '
                   f'{_fb_esc(o.get("t") or "")}</label>')
    out.append("</fieldset>")
    return "".join(out)


def _fb_intruso(block, nm, idx, bidx):
    it = block if isinstance(block, dict) else {}
    out = [f"<p><b>Trova l'intruso:</b> {_fb_esc(it.get('instr') or '')}</p>"]
    items = it.get("items") if isinstance(it.get("items"), list) else []
    out.append("<fieldset><legend>Scegli l'elemento che non c'entra</legend>")
    for ii, testo in enumerate(items):
        out.append(f'<label class="iph-opt"><input type="radio" name="{nm}i" '
                   f'value="{ii}"> {_fb_esc(testo)}</label>')
    out.append("</fieldset>")
    if it.get("fb"):
        out.append(f"<details><summary>Spiegazione</summary><p>{_fb_esc(it['fb'])}</p></details>")
    return "".join(out)


def _fb_invertita(block, nm, idx, bidx):
    iv = block if isinstance(block, dict) else {}
    out = [f"<p><b>Trova la domanda:</b> {_fb_esc(iv.get('instr') or '')}</p>",
           f"<p><i>{_fb_esc(iv.get('risposta') or '')}</i></p>",
           "<fieldset><legend>Scegli la domanda giusta</legend>"]
    for oi, o in enumerate(_fb_dicts(iv.get("opts"))):
        letter = chr(65 + oi)
        out.append(f'<label class="iph-opt"><input type="radio" name="{nm}" '
                   f'value="{letter}"> {letter}) {_fb_esc(o.get("t") or "")}</label>')
    out.append("</fieldset>")
    return "".join(out)


def _fb_sondaggio(block, nm, idx, bidx):
    sd = block if isinstance(block, dict) else {}
    out = [f"<p><b>La tua opinione:</b> {_fb_esc(sd.get('q') or '')}</p>",
           "<fieldset><legend>Scegli la risposta che ti rappresenta</legend>"]
    for oi, testo in enumerate(sd.get("opts") or []):
        out.append(f'<label class="iph-opt"><input type="radio" name="{nm}" '
                   f'value="{oi}"> {_fb_esc(testo)}</label>')
    out.append("</fieldset>")
    if sd.get("riflessione"):
        out.append(f"<details><summary>Riflessione</summary><p>{_fb_esc(sd['riflessione'])}</p></details>")
    return "".join(out)


def _fb_flashcards(block, nm, idx, bidx):
    fl = block if isinstance(block, dict) else {}
    out = ["<p><b>Flashcards:</b> tocca un termine per vedere la definizione.</p>"]
    for c in _fb_dicts(fl.get("cards")):
        out.append(f"<details><summary><b>{_fb_esc(c.get('t') or '')}</b></summary>"
                   f"<p>{_fb_esc(c.get('d') or '')}</p></details>")
    return "".join(out)


def _fb_classifica(block, nm, idx, bidx):
    cl = block if isinstance(block, dict) else {}
    cats = []
    for x in (cl.get("cats") or [])[:4]:
        if isinstance(x, str):
            cats.append(x)
        elif isinstance(x, dict):
            cats.append(x.get("n") or "Categoria")
        else:
            cats.append("Categoria")
    out = [f"<p><b>Classifica:</b> {_fb_esc(cl.get('instr') or 'Scegli la categoria giusta per ogni elemento.')}</p>"]
    for ci, it in enumerate(_fb_dicts(cl.get("items"))[:10]):
        opts = '<option value="">— scegli —</option>' + "".join(
            f'<option value="{k}">{_fb_esc(cn)}</option>' for k, cn in enumerate(cats))
        out.append(f'<p><label>{_fb_esc(it.get("t") or "")}<br>'
                   f'<select name="{nm}k{ci}">{opts}</select></label></p>')
    return "".join(out)


# --------------------------------------------------------------- validazione blocchi
def _opt_testo(o):
    if not isinstance(o, dict):
        return ""
    v = o.get("t")
    if v is None:
        v = o.get("testo")
    return str(v or "")


def _opt_corretta(o):
    if not isinstance(o, dict):
        return False
    if "ok" in o:
        return bool(o.get("ok"))
    return bool(o.get("corretta"))


def _opzioni_ripetute(opts):
    """Testi delle opzioni ripetute (confronto senza maiuscole/punteggiatura)."""
    visti = set()
    dup = []
    for o in opts if isinstance(opts, list) else []:
        testo = _opt_testo(o).strip()
        chiave = domanda_norm(testo)
        if not chiave:
            continue
        if chiave in visti:
            dup.append(testo)
        else:
            visti.add(chiave)
    return dup


def _val_quiz(block, slide_no):
    errs = []
    if not isinstance(block, dict):
        return [f"slide {slide_no}: quiz malformato"]
    etichetta = "esame" if block.get("exam") else "quiz"
    opts = block.get("opts") or []
    if len(opts) < 2:
        errs.append(f"slide {slide_no}: {etichetta} con meno di 2 opzioni")
    dup = _opzioni_ripetute(opts)
    if dup:
        errs.append(f"slide {slide_no}: opzioni ripetute nel {etichetta}: "
                    + ", ".join(repr(t[:60]) for t in dup))
    if not any(_opt_corretta(o) for o in opts if isinstance(o, dict)):
        errs.append(f"slide {slide_no}: {etichetta} senza risposta corretta")
    return errs


def _val_match(block, slide_no):
    if not isinstance(block, dict) or len(block.get("pairs") or []) < 2:
        return [f"slide {slide_no}: abbinamento con meno di 2 coppie"]
    return []


def _val_vf(block, slide_no):
    errs = []
    if not isinstance(block, list) or len(block) < 2:
        errs.append(f"slide {slide_no}: vero/falso con meno di 2 affermazioni")
    for v in (block if isinstance(block, list) else []):
        if not isinstance(v, dict) or not v.get("t"):
            errs.append(f"slide {slide_no}: affermazione vero/falso malformata")
            break
        if not isinstance(v.get("ok"), bool):
            errs.append(f"slide {slide_no}: affermazione vero/falso malformata "
                        "(senza risposta corretta)")
            break
    return errs


def _val_seq(block, slide_no):
    if not isinstance(block, dict) or len(block.get("passi") or []) < 3:
        return [f"slide {slide_no}: sequenza con meno di 3 passi"]
    return []


def _val_compila(block, slide_no):
    for c in (block if isinstance(block, list) else []):
        if (not isinstance(c, dict) or "___" not in str(c.get("frase", ""))
                or not c.get("risposta")):
            return [f"slide {slide_no}: frase compila malformata "
                    "(senza risposta corretta o senza ___)"]
    return []


def _val_scenario(block, slide_no):
    if not isinstance(block, dict) or not block.get("situazione") \
            or len(block.get("opts") or []) < 2:
        return [f"slide {slide_no}: scenario incompleto"]
    errs = []
    opts = block.get("opts") or []
    dup = _opzioni_ripetute(opts)
    if dup:
        errs.append(f"slide {slide_no}: opzioni ripetute nello scenario: "
                    + ", ".join(repr(t[:60]) for t in dup))
    if not any(_opt_corretta(o) for o in opts if isinstance(o, dict)):
        errs.append(f"slide {slide_no}: scenario senza risposta corretta "
                    "(senza opzione corretta)")
    return errs


def _val_errore(block, slide_no):
    if not isinstance(block, dict) or not block.get("brano") or not block.get("correzione"):
        return [f"slide {slide_no}: esercizio errore incompleto"]
    return []


def _val_flashcards(block, slide_no):
    errs = []
    if not isinstance(block, dict) or len(block.get("cards") or []) < 2:
        errs.append(f"slide {slide_no}: flashcards con meno di 2 carte")
    for c in (block.get("cards", []) if isinstance(block, dict) else []):
        if not isinstance(c, dict) or not c.get("t") or not c.get("d"):
            errs.append(f"slide {slide_no}: carta flashcards malformata")
            break
    return errs


def _val_classifica(block, slide_no):
    errs = []
    cl = block if isinstance(block, dict) else {}
    cats = cl.get("cats", []) if isinstance(cl, dict) else []
    items = cl.get("items", []) if isinstance(cl, dict) else []
    if len(cats) < 2:
        errs.append(f"slide {slide_no}: classifica con meno di 2 categorie")
    if len(items) < 4:
        errs.append(f"slide {slide_no}: classifica con meno di 4 elementi")
    for it in items:
        if (not isinstance(it, dict) or not it.get("t")
                or not isinstance(it.get("cat"), int)
                or not (0 <= it.get("cat", -1) < len(cats))):
            errs.append(f"slide {slide_no}: elemento classifica malformato")
            break
    return errs


def _val_multi(block, slide_no):
    errs = []
    if not isinstance(block, dict):
        return [f"slide {slide_no}: scelta multipla malformata"]
    opts = block.get("opts") or []
    if len(opts) < 3:
        errs.append(f"slide {slide_no}: scelta multipla con meno di 3 opzioni")
    dup = _opzioni_ripetute(opts)
    if dup:
        errs.append(f"slide {slide_no}: opzioni ripetute nella scelta multipla: "
                    + ", ".join(repr(t[:60]) for t in dup))
    n_ok = sum(1 for o in opts if isinstance(o, dict) and _opt_corretta(o))
    if n_ok < 2:
        errs.append(f"slide {slide_no}: scelta multipla con meno di 2 risposte corrette")
    if opts and n_ok == len(opts):
        errs.append(f"slide {slide_no}: scelta multipla senza distrattori")
    return errs


def _val_intruso(block, slide_no):
    if not isinstance(block, dict):
        return [f"slide {slide_no}: trova l'intruso malformato"]
    items = block.get("items") if isinstance(block.get("items"), list) else []
    ok = block.get("ok")
    if len(items) < 4:
        return [f"slide {slide_no}: trova l'intruso con meno di 4 elementi"]
    if not isinstance(ok, int) or not (0 <= ok < len(items)):
        return [f"slide {slide_no}: trova l'intruso senza elemento corretto"]
    return []


def _val_invertita(block, slide_no):
    errs = []
    if not isinstance(block, dict) or not block.get("risposta"):
        return [f"slide {slide_no}: trova la domanda senza risposta di partenza"]
    opts = block.get("opts") or []
    if len(opts) < 2:
        errs.append(f"slide {slide_no}: trova la domanda con meno di 2 opzioni")
    dup = _opzioni_ripetute(opts)
    if dup:
        errs.append(f"slide {slide_no}: opzioni ripetute in trova la domanda: "
                    + ", ".join(repr(t[:60]) for t in dup))
    if not any(_opt_corretta(o) for o in opts if isinstance(o, dict)):
        errs.append(f"slide {slide_no}: trova la domanda senza risposta corretta")
    return errs


def _val_sondaggio(block, slide_no):
    errs = []
    if not isinstance(block, dict) or not block.get("q"):
        return [f"slide {slide_no}: sondaggio senza domanda"]
    opts = block.get("opts") or []
    if len(opts) < 2:
        errs.append(f"slide {slide_no}: sondaggio con meno di 2 opzioni")
    visti = set()
    for t in opts:
        chiave = domanda_norm(str(t))
        if chiave and chiave in visti:
            errs.append(f"slide {slide_no}: opzioni ripetute nel sondaggio: {t!r}")
            break
        visti.add(chiave)
    return errs


def _val_workbook(block, slide_no):
    errs = []
    for w in (block if isinstance(block, list) else []):
        if not isinstance(w, dict) or not w.get("q") or not w.get("k"):
            return [f"slide {slide_no}: domanda di quaderno malformata "
                    "(manca la domanda o le parole chiavi)"]
        if not str(w.get("r") or "").strip():
            errs.append(f"slide {slide_no}: domanda di quaderno senza risposta corretta")
    return errs


# --------------------------------------------------------------- schemi per il prompt
SCHEMA_QUIZ = """{
    "domanda": "domanda a scelta multipla sul modulo",
    "opzioni": [
      {"testo": "risposta corretta", "corretta": true, "feedback": "perché è giusta"},
      {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"},
      {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"},
      {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"}
    ],
    "ok": "feedback quando la risposta è corretta",
    "ko": "feedback quando la risposta è errata"
  }"""

SCHEMA_FRAGMENTS = {
    "quiz_narrazione": '"quiz_narrazione": "1 frase parlata che introduce il quiz"',
    "quiz": '"quiz": ' + SCHEMA_QUIZ,
    "abbinamenti": '''"abbinamenti": [
      {"termine": "concetto 1", "definizione": "definizione corretta"},
      {"termine": "concetto 2", "definizione": "definizione corretta"},
      {"termine": "concetto 3", "definizione": "definizione corretta"},
      {"termine": "concetto 4", "definizione": "definizione corretta"}
    ],''',
    "vero_falso": '''"vero_falso": [
      {"affermazione": "frase vera da giudicare Vero o Falso", "vero": true,
       "spiegazione": "perché è vera, 1 frase"},
      {"affermazione": "frase falsa da giudicare Vero o Falso", "vero": false,
       "spiegazione": "perché è falsa, 1 frase"},
      {"affermazione": "seconda frase vera da giudicare", "vero": true,
       "spiegazione": "perché è vera, 1 frase"},
      {"affermazione": "seconda frase falsa da giudicare", "vero": false,
       "spiegazione": "perché è falsa, 1 frase"}
    ],''',
    "sequenza": '''"sequenza": {"istruzione": "Metti in ordine i passaggi di…",
      "passi": ["passo 1", "passo 2", "passo 3", "passo 4"]},''',
    "compila": '''"compila": [
      {"frase": "frase con una ___ al posto della parola chiave",
       "risposta": "parola corretta", "aiuto": ["distrattore", "distrattore"]},
      {"frase": "seconda frase con una ___",
       "risposta": "parola corretta", "aiuto": ["distrattore", "distrattore"]},
      {"frase": "terza frase con una ___",
       "risposta": "parola corretta", "aiuto": ["distrattore", "distrattore"]}
    ],''',
    "scenari": '''"scenari": [{"situazione": "caso concreto breve da risolvere",
      "opzioni": [
        {"testo": "azione più corretta", "corretta": true,
         "conseguenza": "cosa succede e perché"},
        {"testo": "azione sbagliata", "corretta": false,
         "conseguenza": "rischio o problema"},
        {"testo": "altra azione sbagliata", "corretta": false,
         "conseguenza": "rischio o problema"}
      ],
      "conclusione": "morale del caso, 1 frase"}],''',
    "errori": '''"errori": [{"brano": "frase di 20-30 parole con UN errore concettuale",
      "errore": "esatta parte sbagliata del brano",
      "correzione": "versione corretta di quella parte",
      "spiegazione": "perché è un errore, 1 frase"}],''',
    "classificazione": '''"classificazione": {"istruzione": "Assegna ogni elemento alla categoria giusta",
      "categorie": ["categoria 1", "categoria 2"],
      "elementi": [
        {"testo": "concetto breve", "categoria": "categoria 1",
         "spiegazione": "perché finisce lì, 1 frase"},
        {"testo": "altro concetto", "categoria": "categoria 2"},
        {"testo": "terzo concetto", "categoria": "categoria 1"},
        {"testo": "quarto concetto", "categoria": "categoria 2"},
        {"testo": "quinto concetto", "categoria": "categoria 1"},
        {"testo": "sesto concetto", "categoria": "categoria 2"}
      ]},''',
    "flashcards": '''"flashcards": [
      {"termine": "concetto chiave", "definizione": "spiegazione in max 15 parole"},
      {"termine": "secondo concetto", "definizione": "spiegazione in max 15 parole"},
      {"termine": "terzo concetto", "definizione": "spiegazione in max 15 parole"},
      {"termine": "quarto concetto", "definizione": "spiegazione in max 15 parole"}
    ],''',
    "workbook": '''"workbook": [
      {"domanda": "domanda che chiede una RISPOSTA LIBERA in una riga",
       "risposta": "risposta attesa, 3-12 parole",
       "chiavi": ["parola", "altra parola"],
       "spiegazione": "perché questa è la risposta, 1 frase",
       "aiuto": "suggerimento mostrato prima di rispondere, 1 frase breve"},
      {"domanda": "seconda domanda che chiede di applicare o spiegare",
       "risposta": "risposta attesa, 3-12 parole",
       "chiavi": ["parola", "altra parola"],
       "spiegazione": "perché questa è la risposta, 1 frase",
       "aiuto": "suggerimento breve"},
      {"domanda": "terza domanda di collegamento o confronto",
       "risposta": "risposta attesa, 3-12 parole",
       "chiavi": ["parola", "altra parola"],
       "spiegazione": "perché questa è la risposta, 1 frase",
       "aiuto": "suggerimento breve"}
    ],''',
    "multi": '''"multi": {
      "domanda": "domanda con PIÙ risposte corrette (es. quali di queste…?)",
      "opzioni": [
        {"testo": "risposta corretta 1", "corretta": true, "feedback": "perché è giusta"},
        {"testo": "risposta corretta 2", "corretta": true, "feedback": "perché è giusta"},
        {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"},
        {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"}
      ],
      "ok": "feedback quando la selezione è giusta",
      "ko": "feedback quando manca o avanza qualcosa"
    }''',
    "intruso": '''"intruso": {"istruzione": "Quale elemento non appartiene al gruppo?",
      "elementi": ["elemento del gruppo 1", "elemento del gruppo 2",
                   "elemento del gruppo 3", "elemento intruso"],
      "intruso": "elemento intruso",
      "spiegazione": "perché è l'intruso, 1 frase"},''',
    "trova_domanda": '''"trova_domanda": {
      "risposta": "risposta o esempio dato, 1 frase",
      "opzioni": [
        {"testo": "domanda che corrisponde a questa risposta", "corretta": true, "feedback": "perché è giusta"},
        {"testo": "domanda sbagliata", "corretta": false, "feedback": "perché è sbagliata"},
        {"testo": "altra domanda sbagliata", "corretta": false, "feedback": "perché è sbagliata"}
      ],
      "ok": "feedback quando la scelta è giusta",
      "ko": "feedback quando la scelta è errata"
    }''',
    "sondaggio": '''"sondaggio": {
      "domanda": "domanda di opinione o esperienza sul modulo, nessuna risposta sbagliata",
      "opzioni": ["prima opzione", "seconda opzione", "terza opzione"],
      "riflessione": "1 frase che collega l'opinione al concetto del modulo"
    }''',
    "quiz_esame": '''"quiz_esame": {
      "domanda": "domanda di SINTESI, mai identica a quella del quiz del modulo",
      "opzioni": [
        {"testo": "risposta corretta", "corretta": true, "feedback": "perché è giusta"},
        {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"},
        {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"},
        {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"}
      ],
      "ok": "feedback quando la risposta è corretta",
      "ko": "feedback quando la risposta è errata"
    }''',
}

# Ordine in cui i campi compaiono nello schema completo e nel prompt
SCHEMA_ORDER = ("quiz_narrazione", "quiz", "abbinamenti", "vero_falso",
                "sequenza", "compila", "scenari", "errori",
                "classificazione", "flashcards", "workbook", "multi",
                "intruso", "trova_domanda", "sondaggio", "quiz_esame")


def schema_modulo(campi: Optional[list[str]] = None) -> str:
    """Schema JSON del modulo, completo o limitato ai campi richiesti."""
    campi = list(SCHEMA_ORDER if campi is None else campi)
    ordine = [c for c in SCHEMA_ORDER if c in campi]
    # eventuali campi fuori ordine (non dovrebbero esserci) in coda
    ordine += [c for c in campi if c not in ordine]
    body = ",\n  ".join(SCHEMA_FRAGMENTS[c] for c in ordine if c in SCHEMA_FRAGMENTS)
    return "{\n  " + body + "\n}"


SCHEMA_MODULO = schema_modulo()


# --------------------------------------------------------------- registro tipi
@dataclass(frozen=True)
class ActivitySpec:
    key: str                       # nome breve usato da rotazione e slide
    field: str                     # campo nel modulo / nella risposta LLM
    block_key: str                 # chiave del blocco nel player
    label: str                     # etichetta italiana per prompt e report
    schema_field: Optional[str]    # chiave in SCHEMA_FRAGMENTS
    normalize: Callable[[Any], Any]
    usable: Callable[[Any], bool]
    build: Optional[Callable[[Any, int, dict], Any]]
    validate: Callable[[Any, int], list]
    stat: str                      # chiave nelle statistiche di validate_lesson
    fallback: Optional[Callable[[Any, str, int, int], str]] = None
    # Campi (anche annidati) del blocco slide che il player deve saper leggere.
    # Un nuovo tipo deve dichiararli qui: il controllo di contratto in
    # player_template.activity_contract_errors() verifica che main.js li usi.
    player_fields: tuple[str, ...] = ()


_SPECS_LIST = [
    ActivitySpec("quiz", "quiz", "quiz", "quiz", "quiz",
                 _norm_quiz, _usable_quiz, None, _val_quiz, "quiz",
                 fallback=_fb_quiz,
                 player_fields=("q", "opts", "t", "ok", "fb", "ko",
                                "modulo_slide")),
    ActivitySpec("match", "abbinamenti", "match", "abbinamenti", "abbinamenti",
                 _norm_abbinamenti, _usable_abbinamenti, None,
                 _val_match, "matching", fallback=_fb_match,
                 player_fields=("instr", "pairs", "term", "def")),
    ActivitySpec("vf", "vero_falso", "vf", "vero/falso", "vero_falso",
                 _norm_vf, _usable_vf, _build_vf, _val_vf, "vf",
                 fallback=_fb_vf,
                 player_fields=("t", "ok", "fb")),
    ActivitySpec("seq", "sequenza", "seq", "sequenza", "sequenza",
                 _norm_seq, _usable_seq, _build_seq, _val_seq, "seq",
                 fallback=_fb_seq,
                 player_fields=("instr", "passi")),
    ActivitySpec("compila", "compila", "compila", "compila il vuoto", "compila",
                 _norm_compila, _usable_compila, _build_compila, _val_compila,
                 "compila", fallback=_fb_compila,
                 player_fields=("frase", "risposta", "aiuto")),
    ActivitySpec("scenario", "scenari", "scenario", "scenario", "scenari",
                 _norm_scenario, _usable_scenario, _build_scenario,
                 _val_scenario, "scenario", fallback=_fb_scenario,
                 player_fields=("situazione", "opts", "t", "ok", "fb",
                                "conclusione")),
    ActivitySpec("errore", "errori", "errore", "trova l'errore", "errori",
                 _norm_errori, _usable_errori, _build_errori, _val_errore,
                 "errore", fallback=_fb_errore,
                 player_fields=("brano", "sbagliato", "correzione",
                                "spiegazione")),
    ActivitySpec("classifica", "classificazione", "classifica", "classificazione",
                 "classificazione", _norm_classifica, _usable_classifica,
                 _build_classifica, _val_classifica, "classifica",
                 fallback=_fb_classifica,
                 player_fields=("instr", "cats", "items", "t", "cat")),
    ActivitySpec("flashcards", "flashcards", "flashcards", "flashcards",
                 "flashcards", _norm_flashcards, _usable_flashcards,
                 _build_flashcards, _val_flashcards, "flashcards",
                 fallback=_fb_flashcards,
                 player_fields=("instr", "cards", "t", "d")),
    ActivitySpec("workbook", "workbook", "workbook", "quaderno", "workbook",
                 _norm_workbook, _usable_workbook, _build_workbook,
                 _val_workbook, "workbook", fallback=_fb_workbook,
                 player_fields=("q", "r", "k", "sp", "ai")),
    ActivitySpec("multi", "multi", "multi", "scelta multipla (più risposte)",
                 "multi", _norm_multi, _usable_multi, _build_multi,
                 _val_multi, "multi", fallback=_fb_multi,
                 player_fields=("q", "opts", "t", "ok", "ko", "fb")),
    ActivitySpec("intruso", "intruso", "intruso", "trova l'intruso", "intruso",
                 _norm_intruso, _usable_intruso, _build_intruso,
                 _val_intruso, "intruso", fallback=_fb_intruso,
                 player_fields=("instr", "items", "ok", "fb")),
    ActivitySpec("invertita", "trova_domanda", "invertita", "trova la domanda",
                 "trova_domanda", _norm_invertita, _usable_invertita,
                 _build_invertita, _val_invertita, "invertita",
                 fallback=_fb_invertita,
                 player_fields=("instr", "risposta", "opts", "t", "ok", "ko", "fb")),
    ActivitySpec("sondaggio", "sondaggio", "sondaggio", "opinione (sondaggio)",
                 "sondaggio", _norm_sondaggio, _usable_sondaggio,
                 _build_sondaggio, _val_sondaggio, "sondaggio",
                 fallback=_fb_sondaggio,
                 player_fields=("q", "opts", "riflessione")),
    ActivitySpec("esame", "quiz_esame", "quiz", "esame", "quiz_esame",
                 _norm_quiz, _usable_quiz, None, _val_quiz, "quiz",
                 fallback=_fb_quiz,
                 player_fields=("q", "opts", "t", "ok", "fb", "ko",
                                "modulo_slide", "exam", "ripresa",
                                "duplicata")),
]

# Specs con chiave -> oggetto (comprende i tipi che non vanno in rotazione)
SPECS = {s.key: s for s in _SPECS_LIST}
# Solo le attività extra che possono finire in una slide di modulo
EXTRA_SPECS = {s.key: s for s in _SPECS_LIST
               if s.key not in ("quiz", "match", "esame")}
# Ordine storico di precedenza nel ripiego statico iPhone
_FALLBACK_KEYS = ("quiz", "scenario", "vf", "seq", "compila", "workbook",
                  "errore", "match", "flashcards", "classifica",
                  "multi", "intruso", "invertita", "sondaggio")


def render_fallback_block(block, nm, idx, bidx):
    """HTML statico di un blocco attività per il ripiego iPhone (no JS)."""
    if not isinstance(block, dict):
        return None
    for key in _FALLBACK_KEYS:
        if key in block:
            spec = SPECS[key]
            if spec.fallback is not None:
                return spec.fallback(block[key], nm, idx, bidx)
            return None
    return None

# Campi copiati dalla risposta LLM nel modulo (ordine storico)
MODULE_ACTIVITY_FIELDS = (
    "quiz_narrazione", "quiz", "quiz_esame", "abbinamenti", "vero_falso",
    "sequenza", "compila", "scenari", "errori", "classificazione",
    "flashcards", "workbook", "multi", "intruso", "trova_domanda",
    "sondaggio",
)

# Tutti i campi con un normalizzatore, nell'ordine in cui _check_struct li tocca
MODULE_SPEC_FIELDS = [
    SPECS[k] for k in ("quiz", "match", "vf", "seq", "compila", "workbook",
                       "scenario", "errore", "classifica", "flashcards",
                       "multi", "intruso", "invertita", "sondaggio", "esame")
]

# Campo del modulo -> spec (normalizzazione, soglia, schema)
SPEC_PER_CAMPO = {s.field: s for s in MODULE_SPEC_FIELDS}

# Nome breve -> campo del modulo (per _modulo_ha e i test)
CAMPO_DI = {s.key: s.field for s in _SPECS_LIST}


def normalize_module(modulo: dict) -> dict:
    """Normalizza tutti i campi attività di un modulo (equivale al vecchio
    corpo di _check_struct, ma guidato dal registro)."""
    for spec in MODULE_SPEC_FIELDS:
        modulo[spec.field] = spec.normalize(modulo.get(spec.field))
    return modulo


# --------------------------------------------------------------- rotazione / Bloom
# Rotazione dei tipi extra (match non entra: vive solo nel riepilogo finale).
EXTRA_ROTATION = ["vf", "compila", "seq", "classifica", "errore", "scenario",
                  "flashcards", "workbook", "multi", "intruso", "invertita",
                  "sondaggio"]
EXTRA_PRIORITY = ["classifica", "errore", "scenario", "seq", "workbook",
                  "multi", "intruso", "invertita", "sondaggio", "compila",
                  "vf", "flashcards"]
ROT_PER_BLOOM = {
    "conoscenza":   ["vf", "compila", "flashcards", "intruso", "workbook", "seq", "classifica", "errore", "scenario", "multi", "invertita", "sondaggio"],
    "comprensione": ["vf", "flashcards", "workbook", "intruso", "scenario", "seq", "compila", "multi", "classifica", "errore", "invertita", "sondaggio"],
    "applicazione": ["scenario", "seq", "errore", "workbook", "multi", "intruso", "compila", "vf", "classifica", "flashcards", "invertita", "sondaggio"],
    "analisi":      ["errore", "classifica", "workbook", "seq", "multi", "intruso", "scenario", "compila", "vf", "flashcards", "invertita", "sondaggio"],
    "auto":         EXTRA_ROTATION,
}
# Tipo di interazione di ogni attività: nelle attività extra di un modulo non
# vogliamo più di FAMILY_CAP attività della stessa famiglia (es. 3 scelte
# multiple di fila). Prima la varietà dipendeva solo dall'ordine della
# rotazione; con questo vincolo ogni modulo ha forme di esercizio diverse.
FAMIGLIA = {
    "quiz": "quiz", "esame": "quiz", "vf": "scegli", "compila": "scegli",
    "multi": "scegli", "intruso": "scegli", "invertita": "scegli",
    "seq": "ordina", "classifica": "ordina", "scenario": "situazione",
    "errore": "correggi", "flashcards": "memorizza", "workbook": "scrivi",
    "match": "abbina", "sondaggio": "opinione",
}
FAMILY_CAP = 2


def _bilancia_famiglie(candidati: list[str], quanti: int) -> list[str]:
    """Prende i primi `quanti` candidati con al più FAMILY_CAP per famiglia.

    Se il vincolo non lascia abbastanza attività, completa con gli scartati:
    meglio un'attività in più della stessa famiglia che una slide in meno.
    """
    scelti: list[str] = []
    conta: dict[str, int] = {}
    scartati: list[str] = []
    for k in candidati:
        if len(scelti) >= quanti:
            break
        fam = FAMIGLIA.get(k, k)
        if conta.get(fam, 0) >= FAMILY_CAP:
            scartati.append(k)
            continue
        scelti.append(k)
        conta[fam] = conta.get(fam, 0) + 1
    for k in scartati:
        if len(scelti) >= quanti:
            break
        scelti.append(k)
    return scelti
FOCUS_ROTATION = (
    "definizioni e concetti chiave",
    "passaggi, cause ed effetti",
    "esempi concreti e casi pratici",
    "errori frequenti e distinzioni sottili",
    "confronti e relazioni tra concetti",
)
# Attività extra mostrate per modulo (oltre a quiz, abbinamenti, quiz d'esame e
# narrazione): 4 tipi diversi per modulo, più 1 di riserva chiesto al modello.
EXTRA_MAX = 4


def focus_modulo(i: int) -> str:
    """Taglio suggerito per il modulo i: varia esempi e formulazioni."""
    return FOCUS_ROTATION[int(i) % len(FOCUS_ROTATION)]


def modulo_ha(modulo: dict, tipo: str) -> bool:
    """True se il modulo contiene un'attività UTILIZZABILE per quel tipo.

    Usa le stesse soglie del normalizzatore e del costruttore: se fosse più
    permissiva, la rotazione assegnerebbe un turno a un'attività che poi
    verrebbe scartata.
    """
    spec = SPECS.get(tipo)
    campo = CAMPO_DI.get(tipo, tipo)
    v = modulo.get(campo)
    if spec is not None:
        return bool(spec.usable(v))
    return bool(v)


def extra_keys(i: int, modulo: Optional[dict] = None, profilo: Optional[dict] = None,
               usati: Iterable[str] = ()) -> list:
    """Le attività extra per il modulo i: rotazione per obiettivo/Bloom,
    senza sprecare turni su attività assenti e senza ripetere sempre le stesse."""
    obiettivo = _bloom_norm((modulo or {}).get("bloom")) \
        or _bloom_norm((profilo or {}).get("obiettivo")) or "auto"
    if obiettivo not in ROT_PER_BLOOM:
        obiettivo = "auto"
    rot = ROT_PER_BLOOM.get(obiettivo) or EXTRA_ROTATION
    maxn = extra_max(profilo)
    if modulo is None:
        return [rot[(i * maxn + k) % len(rot)] for k in range(maxn)]
    ordine = [rot[(i * maxn + k) % len(rot)] for k in range(len(rot))]
    for k in EXTRA_PRIORITY:
        if k not in ordine:
            ordine.append(k)
    disp = [k for k in ordine if modulo_ha(modulo, k)]
    if not disp:
        return []
    gia = set(usati)
    nuove = [k for k in disp if k not in gia]
    vecchie = [k for k in disp if k in gia]
    return _bilancia_famiglie(nuove + vecchie, maxn)


def _bloom_norm(value: Any) -> str:
    s = str(value or "").strip().lower()
    return s if s in ROT_PER_BLOOM else ""


def planned_extra_keys(i: int, profilo: Optional[dict] = None,
                       modulo: Optional[dict] = None) -> list:
    """Tipi extra da CHIEDERE all'LLM per il modulo i.

    Non dipende da cosa ha già prodotto il modello (siamo in fase di prompt):
    segue la stessa rotazione di `extra_keys` e chiede un tipo di riserva in
    più, così se il modello salta un'attività il costruttore ha comunque una
    scelta. I tipi richiesti sono solo quelli che finiranno davvero in slide
    (più la riserva), invece di far scrivere al modello tutte e 8 le attività
    per ogni modulo.
    """
    obiettivo = _bloom_norm((modulo or {}).get("bloom")) \
        or _bloom_norm((profilo or {}).get("obiettivo")) or "auto"
    if obiettivo not in ROT_PER_BLOOM:
        obiettivo = "auto"
    rot = ROT_PER_BLOOM.get(obiettivo) or EXTRA_ROTATION
    maxn = extra_max(profilo)
    quanti = min(len(rot), maxn + 1)
    ordine = [rot[(i * maxn + k) % len(rot)] for k in range(quanti)]
    # niente duplicati se la rotazione fosse più corta del previsto
    return list(dict.fromkeys(ordine))


def domanda_norm(value: Any) -> str:
    """Forma canonica di una domanda per confronti anti-duplicato."""
    testo = str(value or "").strip().lower()
    testo = re.sub(r"^(?:\[[^\]]*\]\s*)+", "", testo)
    testo = unicodedata.normalize("NFKD", testo)
    testo = "".join(ch for ch in testo if not unicodedata.combining(ch))
    testo = re.sub(r"[^\w\s]", " ", testo)
    return " ".join(testo.split())


# Parole che non distinguono due domande: servono solo a confrontare i concetti.
_STOP_DOMANDA = frozenset({
    "a", "al", "alla", "alle", "agli", "ai", "all", "allo",
    "che", "chi", "cosa", "cos", "come", "con", "da", "dai", "dagli",
    "dal", "dall", "dalla", "dalle", "dallo", "dei", "del", "dell",
    "della", "delle", "dello", "di", "e", "ed", "essere", "fra", "gli",
    "ha", "hanno", "i", "il", "in", "l", "la", "le", "lo", "loro",
    "molto", "nei", "nel", "nell", "nella", "nelle", "nello", "negli",
    "non", "o", "od", "per", "perche", "piu", "possono", "puo", "qual",
    "quale", "quali", "quando", "quanta", "quante", "quanti", "quanto",
    "questa", "queste", "questi", "questo", "quella", "quelle", "quelli",
    "quello", "si", "sono", "su", "sugli", "sui", "sull", "sulla",
    "sulle", "sullo", "sul", "tra", "tutta", "tutte", "tutti", "tutto",
    "un", "una", "uno", "vengono", "viene",
})


def _parole_domanda(testo_norm: str) -> set:
    return {w for w in testo_norm.split()
            if len(w) > 1 and w not in _STOP_DOMANDA}


def domande_simili(domanda_a: Any, domanda_b: Any) -> bool:
    """True se due domande coincidono o sono troppo simili.

    Confronta la forma canonica, le parole chiave (ignorando articoli e
    interrogativi) e, in ultima battuta, la somiglianza carattere per
    carattere per cogliere refusi e piccole variazioni.
    """
    na = domanda_norm(domanda_a)
    nb = domanda_norm(domanda_b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    ta = _parole_domanda(na)
    tb = _parole_domanda(nb)
    if ta and tb:
        comuni = ta & tb
        if comuni:
            jaccard = len(comuni) / len(ta | tb)
            if jaccard >= 0.65:
                return True
            # una domanda riprende quasi tutte le parole dell'altra
            # (almeno due concetti, per non scattare su domande generiche)
            if min(len(ta), len(tb)) >= 2:
                copertura = len(comuni) / min(len(ta), len(tb))
                if copertura >= 0.8 and jaccard >= 0.5:
                    return True
            # un solo concetto condiviso con un piccolo qualificatore
            # (es. "l'acqua" / "l'acqua potabile")
            elif (len(comuni) == 1 and min(len(ta), len(tb)) == 1
                    and max(len(ta), len(tb)) <= 2
                    and len(next(iter(comuni))) >= 4):
                return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.92


def domanda_ripetuta(domanda_esame: Any, domanda_quiz: Any) -> bool:
    """True se la domanda d'esame coincide o e' troppo simile al quiz."""
    return domande_simili(domanda_esame, domanda_quiz)


def piano_moduli(moduli: Any, profilo: Optional[dict] = None) -> list[list[str]]:
    """Piano attività dell'INTERA lezione: campi da chiedere per ogni modulo.

    Per ogni modulo sceglie le attività extra (EXTRA_MAX + 1 di riserva)
    partendo da quelle usate MENO nei moduli precedenti, così i tipi variano
    il più possibile lungo la lezione invece di ripetersi. A parità di uso
    vince l'ordine Bloom del modulo (il tipo più adatto al suo livello).
    """
    mods = [m if isinstance(m, dict) else {} for m in (moduli or [])]
    base = {"quiz_narrazione", "quiz", "abbinamenti", "quiz_esame"}
    maxn = extra_max(profilo)
    uso = {k: 0 for k in EXTRA_ROTATION}
    piano: list[list[str]] = []
    for m in mods:
        obiettivo = (_bloom_norm(m.get("bloom"))
                     or _bloom_norm((profilo or {}).get("obiettivo")) or "auto")
        rot = ROT_PER_BLOOM.get(obiettivo) or EXTRA_ROTATION
        quanti = min(len(rot), maxn + 1)
        ordine = sorted(range(len(rot)), key=lambda k: (uso.get(rot[k], 0), k))
        scelti = _bilancia_famiglie([rot[k] for k in ordine], quanti)
        for k in scelti:
            uso[k] = uso.get(k, 0) + 1
        campi_extra = {EXTRA_SPECS[k].schema_field for k in scelti if k in EXTRA_SPECS}
        piano.append([c for c in SCHEMA_ORDER if c in base or c in campi_extra])
    return piano


def planned_fields(i: int, profilo: Optional[dict] = None,
                   modulo: Optional[dict] = None,
                   piano: Optional[list[list[str]]] = None) -> list:
    """Campi dello schema modulo da chiedere all'LLM in fase 2.

    Con `piano` (da piano_moduli) usa il piano dell'intera lezione; senza,
    calcola il piano del solo modulo (compatibilità).
    """
    if piano is not None and 0 <= int(i) < len(piano):
        return list(piano[int(i)])
    extra = planned_extra_keys(i, profilo, modulo)
    campi_extra = {EXTRA_SPECS[k].schema_field for k in extra if k in EXTRA_SPECS}
    base = {"quiz_narrazione", "quiz", "abbinamenti", "quiz_esame"}
    return [c for c in SCHEMA_ORDER if c in base or c in campi_extra]


def richieste_label(i: int, profilo: Optional[dict] = None,
                    modulo: Optional[dict] = None) -> str:
    """Elenco leggibile delle attività richieste (per il prompt)."""
    campi = planned_fields(i, profilo, modulo)
    etichette = {
        "quiz_narrazione": "introduzione al quiz",
        "quiz": "quiz del modulo",
        "abbinamenti": "abbinamenti per il riepilogo",
        "quiz_esame": "domanda d'esame di sintesi",
    }
    for spec in EXTRA_SPECS.values():
        if spec.schema_field:
            etichette.setdefault(spec.schema_field, spec.label)
    return ", ".join(etichette.get(c, c) for c in campi)


def regole_attivita(campi: Any, scarso: bool = False) -> str:
    """Regole di qualità SOLO per le attività richieste a questo modulo.

    Prima il prompt riceveva le regole di tutte e 8 le attività anche quando
    lo schema ne chiedeva solo 2-3: il modello spreca token a produrle o
    resta confuso da istruzioni che contraddicono lo schema ridotto.
    """
    regole = []
    if "quiz" in campi:
        n = 3 if scarso else 4
        regole.append(f"- Quiz: esattamente {n} opzioni, una sola corretta, "
                      "con feedback per ogni opzione.")
    if "quiz_esame" in campi:
        regole.append("- quiz_esame: domanda di SINTESI su più concetti del modulo, "
                      "con 4 opzioni, una sola corretta, mai identica al quiz del modulo.")
    if "abbinamenti" in campi:
        n_ab = 3 if scarso else 4
        regole.append(f"- Abbinamenti: {n_ab} coppie termine/definizione brevi e distinte.")
    if "vero_falso" in campi:
        n = 3 if scarso else 4
        regole.append(f"- Vero/falso: {n} affermazioni, mescola vere e false, "
                      "con una spiegazione breve per ciascuna.")
    if "sequenza" in campi:
        passi = "3-4" if scarso else "4-6"
        regole.append(f"- Sequenza: {passi} passi in ordine logico, con un'istruzione chiara.")
    if "compila" in campi:
        n = 2 if scarso else 3
        regole.append(f"- Compila: {n} frasi con ___ e parola chiave; in 'aiuto' "
                      "2 parole plausibili ma sbagliate, mai la risposta.")
    if "scenari" in campi:
        regole.append("- Scenario: 1 caso concreto con 3 opzioni, una sola corretta, "
                      "conseguenza per ogni opzione e conclusione breve.")
    if "errori" in campi:
        regole.append("- Trova l'errore: brano di 20-30 parole con UN errore; in "
                      "'errore' riporta ESATTAMENTE le parole sbagliate del brano.")
    if "classificazione" in campi:
        n_class = "4-5" if scarso else "5-6"
        regole.append(f"- Classificazione: 2-3 categorie nette, {n_class} elementi brevi "
                      "assegnati a categorie esistenti; se le categorie non sono "
                      "nette ometti il campo.")
    if "flashcards" in campi:
        n = 3 if scarso else 4
        regole.append(f"- Flashcards: {n} carte termine/definizione, definizioni brevi "
                      "e diverse tra loro.")
    if "workbook" in campi:
        n = 2 if scarso else 3
        regole.append(f"- Quaderno: {n} domande con RISPOSTA LIBERA e breve "
                      "(3-12 parole), con 2-3 'chiavi' obbligatorie mai pari "
                      "all'intera risposta; niente domande sì/no.")
    if "multi" in campi:
        regole.append("- Scelta multipla (più risposte): 1 domanda di analisi/confronto "
                      "con 4-5 opzioni, ESATTAMENTE 2 o 3 corrette e almeno una "
                      "sbagliata, con feedback per ogni opzione.")
    if "intruso" in campi:
        regole.append("- Trova l'intruso: 4-5 elementi brevi che condividono un "
                      "criterio e UNO solo che non lo rispetta; 'intruso' deve "
                      "copiare ESATTAMENTE uno degli elementi, con una spiegazione breve.")
    if "trova_domanda" in campi:
        regole.append("- Trova la domanda: 1 risposta o esempio breve, poi 3-4 domande "
                      "candidate (UNA sola corretta) con feedback; le domande sbagliate "
                      "devono essere plausibili ma non corrispondere alla risposta.")
    if "sondaggio" in campi:
        regole.append("- Sondaggio: 1 domanda di opinione o esperienza personale "
                      "(mai di verifica), 3 opzioni brevi e distinte, nessuna corretta, "
                      "con 1 frase di riflessione che la collega al modulo.")
    if scarso:
        regole.append("- MATERIALE SCARSO: se un'attività richiede contenuti "
                      "che nel documento non esistono, rendila più semplice "
                      "piuttosto che inventare.")
    return "\n".join(regole)


def _testi_campo(modulo: dict, campo: str) -> list[str]:
    """Testi da confrontare tra i moduli per un tipo di attività extra."""
    v = modulo.get(campo)
    if campo == "vero_falso" and isinstance(v, list):
        testi = [x.get("affermazione") for x in v if isinstance(x, dict)]
    elif campo == "flashcards" and isinstance(v, list):
        testi = [x.get("termine") for x in v if isinstance(x, dict)]
    elif campo == "compila" and isinstance(v, list):
        testi = [x.get("frase") for x in v if isinstance(x, dict)]
    elif campo == "scenari" and isinstance(v, dict):
        testi = [v.get("situazione")]
    elif campo == "workbook" and isinstance(v, list):
        testi = [x.get("domanda") for x in v if isinstance(x, dict)]
    elif campo == "multi" and isinstance(v, dict):
        testi = [v.get("domanda")]
    elif campo == "intruso" and isinstance(v, dict):
        testi = [v.get("intruso")]
    elif campo == "trova_domanda" and isinstance(v, dict):
        testi = [v.get("risposta")]
    elif campo == "sondaggio" and isinstance(v, dict):
        testi = [v.get("domanda")]
    else:
        testi = []
    return [str(t).strip() for t in testi if t and str(t).strip()]


def problemi_moduli_attivita(moduli: Any, profilo: Optional[dict] = None,
                             piano: Optional[list[list[str]]] = None) -> dict:
    """Trova attività mancanti o domande duplicate/simili nei moduli.

    Guarda il piano attività del modulo (`planned_fields`): un campo previsto
    ma assente o non utilizzabile dopo la normalizzazione e' "mancante".
    Inoltre confronta le domande dei quiz tra moduli, l'esame col proprio quiz,
    e le domande d'esame tra loro.

    Ritorna {indice: {"mancanti": [campi], "duplicati": {campo: [motivi]},
    "campi": [campi da rigenerare]}} per i soli moduli con problemi.
    """
    mods = [m if isinstance(m, dict) else {} for m in (moduli or [])]
    norm: list[dict] = []
    for m in mods:
        cp = copy.deepcopy(m)
        normalize_module(cp)
        norm.append(cp)

    problemi: dict[int, dict] = {}

    def _issue(i):
        return problemi.setdefault(i, {"mancanti": [], "duplicati": {}})

    for i, m in enumerate(norm):
        mancanti = []
        for campo in planned_fields(i, profilo, m, piano=piano):
            if campo == "quiz_narrazione":
                continue  # narrazione, non attività di verifica
            spec = SPEC_PER_CAMPO.get(campo)
            if spec is None or not spec.usable(m.get(campo)):
                if campo not in mancanti:
                    mancanti.append(campo)
        if mancanti:
            _issue(i)["mancanti"] = mancanti

    # Domande quiz gia' viste, in ordine di modulo.
    quiz_testi: list[tuple[int, str]] = []  # (indice modulo, testo)
    for i, m in enumerate(norm):
        q = m.get("quiz")
        if not (isinstance(q, dict) and q.get("domanda")):
            continue
        testo = str(q["domanda"])
        for j, prev in quiz_testi:
            if domande_simili(testo, prev):
                _issue(i)["duplicati"].setdefault("quiz", []).append(
                    f"domanda simile a quella del modulo {j + 1}: {prev[:160]}")
                break
        quiz_testi.append((i, testo))

    # Esami: simili al quiz di un modulo o a un esame precedente.
    esami_testi: list[tuple[int, str]] = []  # (indice modulo, testo)
    for i, m in enumerate(norm):
        e = m.get("quiz_esame")
        if not (isinstance(e, dict) and e.get("domanda")):
            continue
        testo_e = str(e["domanda"])
        for j, testo_q in quiz_testi:
            if domande_simili(testo_e, testo_q):
                _issue(i)["duplicati"].setdefault("quiz_esame", []).append(
                    f"domanda d'esame simile al quiz del modulo {j + 1}: {testo_q[:160]}")
                break
        for j, prev in esami_testi:
            if domande_simili(testo_e, prev):
                _issue(i)["duplicati"].setdefault("quiz_esame", []).append(
                    f"domanda d'esame simile a quella del modulo {j + 1}: {prev[:160]}")
                break
        esami_testi.append((i, testo_e))

    # Attività extra: un'affermazione, una frase, un termine o una situazione
    # ripetuta (o troppo simile) in due moduli è contenuto ripetuto.
    for campo in ("vero_falso", "flashcards", "scenari", "compila", "workbook",
                  "multi", "intruso", "trova_domanda", "sondaggio"):
        visti_campo: list[tuple[int, str]] = []
        for i, m in enumerate(norm):
            testi = _testi_campo(m, campo)
            for testo in testi:
                for j, prev in visti_campo:
                    if domande_simili(testo, prev):
                        _issue(i)["duplicati"].setdefault(campo, []).append(
                            f"contenuto simile a quello del modulo {j + 1}: {prev[:160]}")
                        break
            visti_campo.extend((i, t) for t in testi)

    for issue in problemi.values():
        campi = list(issue["mancanti"])
        for campo in issue["duplicati"]:
            if campo not in campi:
                campi.append(campo)
        issue["campi"] = campi
        for campo, motivi in list(issue["duplicati"].items()):
            issue["duplicati"][campo] = list(dict.fromkeys(motivi))
    return problemi


def varieta_attivita(stats: Any) -> tuple:
    """Tipi di attività davvero presenti nella lezione, per il report docente.

    Ritorna (numero di tipi diversi, etichette in ordine di registro).
    """
    if not isinstance(stats, dict):
        return (0, [])
    visti_stat: set[str] = set()
    etichette: list[str] = []
    for spec in _SPECS_LIST:
        if spec.stat in visti_stat:
            continue
        visti_stat.add(spec.stat)
        if (stats.get(spec.stat) or 0) > 0:
            etichette.append(spec.label)
    return (len(etichette), etichette)


# --------------------------------------------------------------- validazione slide
def validate_slides_activities(slides: Any) -> tuple:
    """Valida tutti i blocchi attività delle slide e restituisce (errori, stats).

    stats contiene tutte le chiavi storiche (quiz, vf, seq, compila, scenario,
    errore, flashcards, classifica, workbook, glossario, matching) a zero
    quando non ci sono attività di quel tipo.
    """
    errs = []
    stats = {s.stat: 0 for s in _SPECS_LIST}
    stats["glossario"] = 0
    # domande dei quiz di modulo -> slide: servono per duplicati tra moduli
    # e per scoprire l'esame che ripete o imita il quiz.
    domande_modulo: dict[str, int] = {}
    domande_modulo_testi: list[tuple[str, str, int]] = []
    for i, s in enumerate(slides):
        for b in s.get("blocks", []):
            if not isinstance(b, dict):
                continue
            qb = b.get("quiz")
            if isinstance(qb, dict) and not qb.get("exam"):
                testo = str(qb.get("q") or "")
                chiave = domanda_norm(testo)
                if not chiave:
                    continue
                if chiave in domande_modulo:
                    errs.append(
                        f"slide {i + 1}: domanda duplicata tra moduli "
                        f"(slide {domande_modulo[chiave]})")
                else:
                    simile = next(
                        (m for m in domande_modulo_testi
                         if domande_simili(testo, m[1])), None)
                    if simile:
                        errs.append(
                            f"slide {i + 1}: domanda duplicata tra moduli "
                            f"(molto simile alla slide {simile[2]})")
                    domande_modulo[chiave] = i + 1
                domande_modulo_testi.append((chiave, testo, i + 1))
    visti_esame: list[tuple[str, str, int]] = []
    # ordine dei controlli identico a quello storico (e ordinato per blocco)
    ordine = [SPECS["quiz"], SPECS["match"], SPECS["vf"], SPECS["seq"],
              SPECS["compila"], SPECS["scenario"], SPECS["errore"],
              SPECS["flashcards"], SPECS["classifica"], SPECS["workbook"],
              SPECS["multi"], SPECS["intruso"], SPECS["invertita"],
              SPECS["sondaggio"]]
    for i, s in enumerate(slides):
        slide_no = i + 1
        for b in s.get("blocks", []):
            if not isinstance(b, dict):
                errs.append(f"slide {slide_no}: blocco non valido ({type(b).__name__})")
                continue
            for spec in ordine:
                if spec.block_key not in b:
                    continue
                payload = b[spec.block_key]
                stats[spec.stat] += 1
                errs.extend(spec.validate(payload, slide_no))
            qb = b.get("quiz")
            if (isinstance(qb, dict) and qb.get("exam")
                    and not qb.get("ripresa")):
                testo_esame = str(qb.get("q") or "")
                chiave = domanda_norm(testo_esame)
                esatto = next((m for m in domande_modulo_testi
                               if chiave and chiave == m[0]), None)
                if esatto:
                    errs.append(
                        f"slide {slide_no}: la domanda d'esame ripete il quiz "
                        f"del modulo (slide {esatto[2]})")
                else:
                    simile = next((m for m in domande_modulo_testi
                                   if domande_simili(testo_esame, m[1])), None)
                    if simile:
                        errs.append(
                            f"slide {slide_no}: la domanda d'esame è troppo "
                            f"simile al quiz del modulo (slide {simile[2]})")
                for m in visti_esame:
                    if (chiave and chiave == m[0]) or domande_simili(testo_esame, m[1]):
                        errs.append(
                            f"slide {slide_no}: domanda d'esame duplicata o "
                            f"troppo simile a quella della slide {m[2]}")
                        break
                visti_esame.append((chiave, testo_esame, slide_no))
            if "glossario" in b:
                gl = b["glossario"]
                groups = gl.get("groups", []) if isinstance(gl, dict) else []
                nterms = sum(len(gr.get("terms", [])) for gr in groups
                             if isinstance(gr, dict))
                stats["glossario"] += nterms
                if nterms < 3:
                    errs.append(f"slide {slide_no}: glossario con meno di 3 termini")
                for gr in groups:
                    if not isinstance(gr, dict) or not gr.get("terms"):
                        errs.append(f"slide {slide_no}: gruppo glossario vuoto o malformato")
                        break
                    for t in gr["terms"]:
                        if not isinstance(t, dict) or not t.get("t") or not t.get("d"):
                            errs.append(f"slide {slide_no}: voce di glossario malformata")
                            break
    return errs, stats
