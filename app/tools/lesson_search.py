# -*- coding: utf-8 -*-
"""Ricerca nel contenuto testuale delle lezioni (slide, attività, narrazione).

Indice in memoria per lezione, invalidato automaticamente da mtime+dimensione
di lesson-data.js: nessun file di indice su disco, nessuna dipendenza.
Il confronto è case-insensitive e ignora gli accenti ("citta" trova "città").
"""
from __future__ import annotations

import logging
import re
import threading
import unicodedata
from pathlib import Path

try:  # importato come tools.lesson_search
    from .common import estrai_lesson_data
except ImportError:  # tools/ e' in sys.path
    from common import estrai_lesson_data  # type: ignore[no-redef]

_log = logging.getLogger(__name__)

_CACHE: dict = {}
_CACHE_LOCK = threading.Lock()
_MAX_CHARS_SLIDE = 20000
_MAX_TERMS = 6


def _norm(testo):
    s = unicodedata.normalize("NFKD", str(testo or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s).casefold()


def _raccogli(valore, out, budget):
    """Accumula stringhe testuali utili da un blocco JSON della lezione."""
    if budget[0] <= 0:
        return
    if isinstance(valore, str):
        v = valore.strip()
        if not v or v.startswith("data:") or v.startswith("assets/"):
            return
        if len(v) > budget[0]:
            v = v[:budget[0]]
        out.append(v)
        budget[0] -= len(v)
    elif isinstance(valore, dict):
        for k, v in valore.items():
            if k in ("icon", "img", "image", "src", "audio", "file"):
                continue
            _raccogli(v, out, budget)
    elif isinstance(valore, list):
        for v in valore:
            _raccogli(v, out, budget)


def _costruisci_indice(percorso):
    try:
        stat = percorso.stat()
        chiave = (str(percorso), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return None
    nome_lezione = percorso.parent.name
    with _CACHE_LOCK:
        vecchio = _CACHE.get(nome_lezione)
        if vecchio and vecchio["chiave"] == chiave:
            return vecchio
    try:
        raw = percorso.read_text(encoding="utf-8")
        data = estrai_lesson_data(raw)
        if data is None:
            return None
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("slides"), list):
        return None
    slides = []
    for i, s in enumerate(data["slides"], 1):
        if not isinstance(s, dict):
            continue
        titolo = str(s.get("title") or "").strip()
        pezzi = [titolo]
        budget = [_MAX_CHARS_SLIDE]
        _raccogli(s.get("blocks"), pezzi, budget)
        _raccogli(s.get("narration"), pezzi, budget)
        testo = re.sub(r"\s+", " ", " ".join(pezzi)).strip()
        slides.append({
            "n": i,
            "titolo": titolo or f"Slide {i}",
            "testo": testo,
            "hay": _norm(testo),
            "hay_titolo": _norm(titolo),
        })
    voce = {
        "chiave": chiave,
        "titolo": str(data.get("titolo") or nome_lezione).strip()[:120],
        "slides": slides,
    }
    with _CACHE_LOCK:
        _CACHE[nome_lezione] = voce
    return voce


def _mappa_norm(testo):
    """Testo normalizzato come `_norm` (senza accenti ne' maiuscole) e, per
    ogni carattere normalizzato, la posizione nel testo originale. Serve a
    posizionare l'estratto quando la query non ha accenti ma il testo si'. """
    out, mappa = [], []
    for i, ch in enumerate(testo):
        for b in unicodedata.normalize("NFKD", ch):
            if unicodedata.combining(b):
                continue
            for c in b.casefold():
                out.append(c)
                mappa.append(i)
    return "".join(out), mappa


def _estratto(testo, termini):
    if not testo:
        return ""
    # Si cerca nel testo NORMALIZZATO: i termini arrivano da _norm(query),
    # quindi chi cerca "citta" deve trovare "città" anche per posizionare il
    # frammento. Prima si cercava in testo.lower() (con gli accenti): se il
    # termine accentato non combaciava, il frammento partiva sempre da
    # l'inizio della slide invece che dal punto trovato.
    norm, mappa = _mappa_norm(testo)
    pos = -1
    for t in termini:
        p = norm.find(t)
        if p >= 0:
            pos = mappa[p] if p < len(mappa) else 0
            break
    if pos < 0:
        pos = 0
    start = max(0, pos - 60)
    end = min(len(testo), pos + 140)
    frammento = re.sub(r"\s+", " ", testo[start:end]).strip()
    return ("…" if start > 0 else "") + frammento + ("…" if end < len(testo) else "")


def search_lessons(base, query, limit=20):
    """Cerca `query` nel testo delle lezioni. Ritorna {"query", "results"}."""
    q = _norm(query)
    if len(q) < 2:
        return {"query": str(query or ""), "results": []}
    termini = [t for t in q.split(" ") if t][:_MAX_TERMS]
    if not termini:
        return {"query": str(query or ""), "results": []}
    base = Path(base)
    risultati = []
    trovate = set()
    from common import lesson_roots
    cartelle = []
    for root in lesson_roots(base):
        try:
            cartelle.extend(sorted(p for p in root.glob("*_lesson") if p.is_dir()))
        except OSError:
            pass
    for lez in cartelle:
        if lez.name in trovate:
            continue
        dati = lez / "lesson-data.js"
        if not (lez / "index.html").is_file() or not dati.is_file():
            continue
        trovate.add(lez.name)
        voce = _costruisci_indice(dati)
        if not voce:
            _log.debug("lesson_search: skip indice non disponibile: %s", lez.name)
            continue
        try:
            from common import lesson_url
            url = lesson_url(base, lez)
        except Exception:
            url = f"/{lez.name}/index.html"
        for s in voce["slides"]:
            hay = s["hay"]
            if not all(t in hay for t in termini):
                continue
            punteggio = sum(hay.count(t) for t in termini)
            if all(t in s["hay_titolo"] for t in termini):
                punteggio += 8
            if all(t in _norm(voce["titolo"]) for t in termini):
                punteggio += 4
            risultati.append({
                "lesson": lez.name,
                "title": voce["titolo"],
                "slide": s["n"],
                "slide_title": s["titolo"],
                "snippet": _estratto(s["testo"], termini),
                "score": punteggio,
                "url": url,
            })
    # pota le voci di lezioni sparite
    with _CACHE_LOCK:
        for nome in list(_CACHE):
            if nome not in trovate:
                _CACHE.pop(nome, None)
    risultati.sort(key=lambda r: (-r["score"], r["title"].lower(), r["slide"]))
    return {"query": str(query or ""), "results": risultati[:max(1, min(int(limit or 20), 50))]}
