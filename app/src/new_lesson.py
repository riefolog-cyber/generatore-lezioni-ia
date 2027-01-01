# -*- coding: utf-8 -*-
"""Pipeline automatica: metti un materiale (docx/pdf/txt/md/html o URL di sito/YouTube)
nella cartella -> lezione interattiva completa.

Uso:
  python src/new_lesson.py watch                    # osserva la cartella e genera al volo
  python src/new_lesson.py build <file.docx>        # genera da un singolo file
  python src/new_lesson.py build <file.pdf|.txt|.md|.html>
  python src/new_lesson.py build https://esempio.it/pagina
  python src/new_lesson.py build https://www.youtube.com/watch?v=...
  # Generazione completa: richiede un LLM funzionante (9router); senza si blocca.
  python src/new_lesson.py build <file.docx> --no-cache  # salta la cache LLM (nuovi contenuti)
  python src/new_lesson.py build <file.docx> --single  # SOLO file HTML unico (senza cartella)
  python src/new_lesson.py build <file.docx> --single --keep-folder  # file unico + cartella
  python src/new_lesson.py build --topic "<descrizione argomento>"  # da briefing, senza materiale
  python src/new_lesson.py preview <file|URL>       # anteprima struttura (senza LLM)

Flusso di build:
  1. estrae il contenuto dalla fonte (docx/pdf/txt/md/html/URL/YouTube)
  2. 9router (LLM) struttura il materiale in moduli, quiz e abbinamenti (JSON)
     con retry su più modelli e fallback automatico tra modelli attivi
     (senza LLM funzionante la generazione si blocca, senza BOZZA)
  3. costruisce le SLIDE della lezione: ogni slide ha DENTRO la sua narrazione,
     che resta come testo da leggere (📖 Spiegazione)
  4. scrive il player autogenerato (player_template.py: tema e palette si
     adattano a config/theme e al titolo — nessuna cartella template_player)
  5. valida il pacchetto e scrive report.html

Nessuna sintesi vocale: la lezione è di testo, si apre come UN file HTML e
non richiede server, rete di classe, timer o classifica.

Configurazione (config.json): llm_url, llm_model, theme, porta.
"""
from concurrent.futures import ThreadPoolExecutor

import base64
import contextlib
import hashlib
import json
import logging
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
# UTF-8 sul PRIMO import, non solo in main(): questo modulo viene importato
# anche da panel.py e dai test, dove main() non passa. Senza, bastava una
# console cp1252 (il default di PowerShell) per far esplodere un print con
# "✓" dentro ensure_llm() con UnicodeEncodeError: l'avvio automatico di
# 9router partiva e subito dopo il crash cancellava il messaggio di successo.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
except Exception:
    pass
from common import (load_config, setup_logging, validate_lesson,
                     write_report, write_text_atomic)
from player_template import write_player, bust_cache
from sources import IMAGE_MIME, extract_source, is_url, SUPPORTED_EXT

CONFIG = load_config()
LLM_URL = CONFIG.get("llm_url", "http://localhost:20128/v1").rstrip("/")
LLM_MODEL = CONFIG.get("llm_model")
STATE = BASE / "stato" / "_generated.json"
LOCK = BASE / "stato" / ".generazione.lock"      # blocco anti-concorrenza tra build
FLATTEN_LIMIT = int(CONFIG.get("llm_contesto_caratteri", 18000))
LLM_API_KEY = CONFIG.get("llm_api_key") or ""


class LLMIndisponibile(RuntimeError):
    """Nessun LLM funzionante: la generazione si blocca, senza lezioni BOZZA."""


def _check_no_bozza(bozza):
    if bozza:
        raise ValueError(
            "Modalità BOZZA disattivata: sono richieste lezioni complete "
            "generate da un LLM funzionante. Rimuovi --bozza / l'opzione bozza.")

MIN_MODULI = int(CONFIG.get("num_moduli_min", 4))
MAX_MODULI = int(CONFIG.get("num_moduli_max", 7))
CACHE_VERSION = "v5"  # bump: risposte reasoning, riparazione JSON e prompt piu' sicuri


def _is_retryable(msg):
    """Solo errori transienti meritano retry: 429/5xx/timeout/connessione.
    401/403/400/404 (voce/modello errati) falliscono subito."""
    m = (msg or "").lower()
    if any(k in m for k in ("401", "403", "unauthorized", "forbidden",
                            "400", "bad request", "404", "not found",
                            "invalid voice", "invalid model")):
        return False
    return True


# ================================================================== 1. estrazione fonte
# L'estrazione dei contenuti (docx/pdf/txt/md/html/URL/YouTube) vive in
# tools/sources.py: extract_source() è il punto d'ingresso unico.


# ================================================================== 2. LLM (9router)
def llm_reachable():
    try:
        with urllib.request.urlopen(f"{LLM_URL}/models", timeout=4) as r:
            return r.status == 200
    except Exception:
        return False


_LLM_VERIFIED = {"at": 0.0, "models": [], "active": None, "error": None}
_LLM_VERIFIED_LOCK = threading.Lock()
_LLM_VERIFY_TTL = int(CONFIG.get("llm_verify_ttl", 300))
_LLM_METRICS = {"fallback_refresh": 0, "history": []}
_LLM_HISTORY_FILE = BASE / "stato" / "llm_probe_history.json"
_LLM_HISTORY_FILE_DEFAULT = _LLM_HISTORY_FILE


def _llm_history_path():
    """Percorso dello storico probe: segue BASE se non e' stato forzato."""
    if _LLM_HISTORY_FILE != _LLM_HISTORY_FILE_DEFAULT:
        return _LLM_HISTORY_FILE
    return BASE / "stato" / "llm_probe_history.json"


def _llm_history_load():
    try:
        path = _llm_history_path()
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data[-30:]
    except Exception:
        pass
    return []

def _llm_history_max():
    try:
        v = int(CONFIG.get("llm_history_max", 30))
    except Exception:
        v = 30
    return max(10, min(v, 200))


def _llm_history_add(event):
    try:
        ev = dict(event)
        for k in ("error", "reply"):
            if isinstance(ev.get(k), str) and len(ev[k]) > 160:
                ev[k] = ev[k][:160]
        ev.setdefault("at", time.time())
        limit = _llm_history_max()
        with _LLM_VERIFIED_LOCK:
            h = _LLM_METRICS.setdefault("history", [])
            if not h:
                h.extend(_llm_history_load())
            h.append(ev)
            if len(h) > limit:
                del h[:-limit]
            snap = list(h)
        text = json.dumps(snap, ensure_ascii=False, indent=1)
        # rotazione dimensione (limite configurabile, default 256 KB)
        try:
            max_kb = int(CONFIG.get("llm_history_max_kb", 256))
        except Exception:
            max_kb = 256
        max_kb = max(32, min(max_kb, 2048))
        if len(text.encode("utf-8")) > max_kb * 1024:
            snap = snap[-max(10, limit // 2):]
            text = json.dumps(snap, ensure_ascii=False, indent=1)
        path = _llm_history_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(path, text)
    except Exception:
        pass


def available_llm_models():
    try:
        with urllib.request.urlopen(f"{LLM_URL}/models", timeout=8) as r:
            data = json.loads(r.read().decode())
        return [m.get("id", "") for m in data.get("data", []) if m.get("id")]
    except Exception:
        return []


def _probe_timeout():
    """Timeout del probe: almeno 10 s.

    Dietro comboact rispondono modelli di fornitori diversi e il primo token
    puo' arrivare dopo 5-8 s: un tetto di 3-5 s dava falsi negativi che
    bloccavano tutta la generazione ("nessun modello risponde al probe").
    """
    try:
        v = int(CONFIG.get("llm_probe_timeout", 12))
    except Exception:
        v = 12
    return max(10, min(v, 30))


def probe_llm_model(model, timeout=None):
    """Probe leggero: il modello deve rispondere davvero (non solo essere in lista)."""
    ok, _detail = probe_llm_model_detail(model, timeout=_probe_timeout() if timeout is None else timeout)
    return ok


def probe_llm_model_detail(model, timeout=None):
    """Probe con dettaglio per diagnostica UI.

    Un timeout o una risposta vuota isolati non decidono piu' che il modello
    non c'e': si riprova una volta (i modelli dietro comboact ruotano e il
    primo tentativo puo' cadere su una rotta lenta o momentaneamente vuota).
    """
    timeout = _probe_timeout() if timeout is None else max(3, min(int(timeout), 30))
    payload = {"model": model, "temperature": 0,
               "max_tokens": 32,
               "messages": [{"role": "user", "content": "Rispondi solo con: OK"}]}
    esito = None
    for tentativo in range(2):
        t0 = time.time()
        try:
            out = _llm_richiesta(payload, timeout=timeout)
            txt = _risposta_testo(out).strip()
            # Un modello reasoning può consumare tutto il budget in reasoning_content
            # (finish_reason=length, content vuoto): la chiamata è riuscita e il
            # modello ha generato token, quindi il router/modello è vivo. Lo
            # accettiamo come raggiungibile invece di falsamente "non risponde".
            vivo = False
            if not txt:
                try:
                    ch = (out.get("choices") or [{}])[0] or {}
                    msg = ch.get("message") or {}
                    fin = ch.get("finish_reason")
                    ha_reasoning = bool(str(msg.get("reasoning_content") or msg.get("reasoning") or "").strip())
                    ha_token = int(((out.get("usage") or {}).get("completion_tokens")) or 0) > 0
                    vivo = bool(ha_reasoning or (ha_token and fin in ("length", "stop")))
                except Exception:
                    vivo = False
            ok = bool(txt) or vivo
            err = None if ok else "risposta vuota"
            cat = None if ok else "empty_reply"
            reply = txt[:60] if txt else ("(reasoning-only)" if vivo else "")
            esito = (ok, {"model": model, "ok": ok, "ms": int((time.time() - t0) * 1000),
                          "reply": reply, "error": err, "category": cat})
        except Exception as e:  # noqa: BLE001
            msg = f"{type(e).__name__}: {str(e)[:140]}"
            low = msg.lower()
            if "timeout" in low or "timed out" in low:
                cat = "timeout"
            elif "401" in low or "403" in low or "unauthorized" in low or "forbidden" in low:
                cat = "auth"
            elif "404" in low or "not found" in low or ("model" in low and "non" in low):
                cat = "model_missing"
            elif "connection" in low or "unreachable" in low or "refused" in low or "winerror" in low or "non raggiungibile" in low:
                cat = "router_down"
            else:
                cat = "error"
            esito = (False, {"model": model, "ok": False, "ms": int((time.time() - t0) * 1000),
                             "reply": "", "error": msg, "category": cat})
        if esito[0] or esito[1].get("category") not in ("timeout", "empty_reply"):
            break
        if tentativo == 0:
            time.sleep(0.4)
    return esito


def resolve_llm_models(candidates, force=False):
    """Seleziona modelli realmente raggiungibili (probe rapido, cache breve).

    Mantiene l'ordine dei candidati; mette prima i modelli che rispondono.
    Non tocca la DB di 9router: solo selezione lato progetto.
    """
    if os.environ.get("MINDSMITH_LLM_NO_PROBE") == "1":
        cand = []
        for m in candidates:
            if m and m not in cand:
                cand.append(m)
        return cand
    cand = []
    for m in candidates:
        if m and m not in cand:
            cand.append(m)
    if not cand:
        return []
    now = time.time()
    with _LLM_VERIFIED_LOCK:
        if not force and _LLM_VERIFIED["models"] and (now - _LLM_VERIFIED["at"]) < _LLM_VERIFY_TTL:
            cached = [m for m in _LLM_VERIFIED["models"] if m in cand]
            if cached:
                return cached + [m for m in cand if m not in cached]
    available = set(available_llm_models())
    present = [m for m in cand if (not available or m in available)]
    missing = [m for m in cand if available and m not in available]
    if missing:
        print(f"  modelli non presenti in 9router (saltati): {', '.join(missing[:5])}", flush=True)
    good, bad = [], []
    for m in (present or cand):
        if probe_llm_model(m):
            good.append(m)
            print(f"  modello LLM attivo: {m}", flush=True)
            # primo attivo trovato: usalo come primario, tieni gli altri come fallback
            # (senza probe completo per non rallentare/rate-limitare)
            rest = [x for x in (present or cand) if x != m]
            result = [m] + rest
            with _LLM_VERIFIED_LOCK:
                _LLM_VERIFIED["at"] = time.time()
                _LLM_VERIFIED["models"] = result
                _LLM_VERIFIED["active"] = m
                _LLM_VERIFIED["error"] = None
            return result
        bad.append(m)
        print(f"  modello LLM non raggiungibile: {m}", flush=True)
    # nessun modello ha risposto al probe
    with _LLM_VERIFIED_LOCK:
        _LLM_VERIFIED["at"] = time.time()
        _LLM_VERIFIED["models"] = []
        _LLM_VERIFIED["active"] = None
        _LLM_VERIFIED["error"] = "nessun modello ha risposto al probe"
    return []


def llm_probe_status():
    """Stato ultimo probe (per UI/diagnostica)."""
    with _LLM_VERIFIED_LOCK:
        snap = dict(_LLM_VERIFIED)
        metrics = dict(_LLM_METRICS)
        hist = list(metrics.get("history") or [])
        if not hist:
            hist = _llm_history_load()
            _LLM_METRICS["history"] = hist
        metrics["history"] = hist[-10:]
    snap["ttl"] = _LLM_VERIFY_TTL
    snap["configured"] = LLM_MODEL or "comboact"
    snap["probe_timeout"] = _probe_timeout()
    try:
        snap["probe_budget_s"] = max(10, min(int(CONFIG.get("llm_probe_budget_s", 45)), 120))
    except Exception:
        snap["probe_budget_s"] = 45
    try:
        snap["history_max_kb"] = int(CONFIG.get("llm_history_max_kb", 256))
    except Exception:
        snap["history_max_kb"] = 256
    try:
        snap["audit_max_kb"] = int(CONFIG.get("llm_audit_max_kb", 256))
    except Exception:
        snap["audit_max_kb"] = 256
    # aggregati rapidi
    hist_all = list(metrics.get("history") or [])
    agg = {"probe_ok": 0, "probe_fail": 0, "fallback_refresh": 0, "categories": {}}
    for ev in hist_all[-30:]:
        if ev.get("kind") == "fallback_refresh":
            agg["fallback_refresh"] += 1
        elif ev.get("kind") == "probe":
            if ev.get("ok"): agg["probe_ok"] += 1
            else: agg["probe_fail"] += 1
            for r in (ev.get("results") or []):
                c = r.get("category")
                if c: agg["categories"][c] = agg["categories"].get(c, 0) + 1
    metrics["aggregate"] = agg
    snap["metrics"] = metrics
    return snap


def probe_llm_candidates(force=True):
    """Probe dettagliato per-candidato (per UI)."""
    catena = CONFIG.get("llm_modelli_fallback")
    if not isinstance(catena, list) or not catena:
        catena = ["comboact"]
    cand = []
    for m in [LLM_MODEL or "comboact", *catena, "comboact"]:
        if m and m not in cand:
            cand.append(m)
    available = set(available_llm_models())
    results = []
    active = None
    t0 = time.time()
    try:
        budget = int(CONFIG.get("llm_probe_budget_s", 45))
    except Exception:
        budget = 45
    budget = max(10, min(budget, 120))
    for m in cand:
        if time.time() - t0 > budget:
            results.append({"model": m, "ok": False, "ms": 0, "reply": "", "error": "budget probe esaurito", "category": "timeout"})
            continue
        present = (not available) or (m in available)
        if not present:
            results.append({"model": m, "ok": False, "ms": 0, "reply": "", "error": "non presente in /v1/models", "category": "model_missing"})
            continue
        ok, detail = probe_llm_model_detail(m)
        results.append(detail)
        if ok and active is None:
            active = m
    with _LLM_VERIFIED_LOCK:
        _LLM_VERIFIED["at"] = time.time()
        _LLM_VERIFIED["models"] = ([active] + [m for m in cand if m != active]) if active else []
        _LLM_VERIFIED["active"] = active
        _LLM_VERIFIED["error"] = None if active else "nessun modello ha risposto al probe"
    _llm_history_add({"kind": "probe", "active": active, "ok": bool(active),
                      "models": [r.get("model") for r in results],
                      "results": results})
    return {"active": active, "configured": LLM_MODEL or "comboact", "ttl": _LLM_VERIFY_TTL,
            "results": results}


def pick_model():
    models = resolve_llm_models([LLM_MODEL or "comboact", "comboact"])
    if models:
        return models[0]
    if LLM_MODEL:
        return LLM_MODEL
    try:
        ids = available_llm_models()
        for pref in ("comboact", "gpt-4o-mini", "gpt-4o", "claude", "gemini/gemini-3"):
            for i in ids:
                if pref in i:
                    return i
        if ids:
            return ids[0]
    except Exception:
        pass
    return "comboact"


_VISION_MODELS = None  # cache dei modelli con visione noti a 9router (una per processo)


def _vision_models():
    """Modelli con visione (capabilities.vision) offerti da 9router, poi la
    catena abituale: con un'immagine allegata un modello senza occhi
    risponderebbe 400 e farebbe perdere tempo a tutta la catena.

    Prima i modelli configurati (se vedono le immagini), poi un numero
    limitato di alternative: con 500+ modelli vision il probe ne provava a
    decine, uno dopo l'altro, prima di trovarne uno vivo."""
    global _VISION_MODELS
    if _VISION_MODELS is None:
        metas = _llm_models_meta()
        _VISION_MODELS = [mid for mid, info in metas.items()
                          if isinstance(info, dict) and info.get("vision")]
    catena = _llm_chain_candidates()
    modelli = []
    for m in catena:
        meta = _llm_model_meta(m)
        if m and (m in _VISION_MODELS or (isinstance(meta, dict) and meta.get("vision"))):
            if m not in modelli:
                modelli.append(m)
    extra = 0
    for m in _VISION_MODELS:
        if m and m not in modelli:
            modelli.append(m)
            extra += 1
            if extra >= 6:
                break
    return modelli


def _parti_contenuto_immagine(ext, profilo=None):
    """Parti OpenAI-style (testo + image_url in data-URI) per strutturare una
    lezione da una foto: il prompt resta quello abituale, con una riga che
    dice al modello che il materiale e' l'immagine allegata e che deve
    costruire la lezione solo su cio' che si vede."""
    meta = ext.get("image") or {}
    path = Path(meta.get("path") or "")
    dati = path.read_bytes()
    if len(dati) > 10 * 1024 * 1024:
        raise ValueError(f"immagine troppo grande per la visione ({path.name}: "
                         "massimo 10 MB), uso la struttura ridotta")
    mime = meta.get("mime") or IMAGE_MIME.get(path.suffix.lower(), "image/png")
    uri = "data:" + mime + ";base64," + base64.b64encode(dati).decode("ascii")
    testo = _flatten(ext)
    # la lunghezza del testo-segnaposto (il nome file) non dice nulla sulla
    # ricchezza dell'immagine: si finge un materiale medio, cosi' il numero
    # di moduli segue il profilo scelto e non il nome del file
    regole, nmin, nmax = _regole_adattive(max(len(testo), 6000), profilo)
    if LLM_MODO == "unica":
        prompt = PROMPT_TMPL.format(nmin=nmin, nmax=nmax, regole=regole,
                                    profilo_istruzioni=profilo_istruzioni(profilo),
                                    schema=SCHEMA, testo=testo)
    else:
        prompt = PROMPT_SCHELETRO.format(nmin=nmin, nmax=nmax, regole=regole,
                                         profilo_istruzioni=profilo_istruzioni(profilo),
                                         obiettivo=(profilo or {}).get("obiettivo", "auto"),
                                         schema=SCHEMA_SCHELETRO, testo=testo)
    prompt = ("Il materiale di questa lezione e' l'immagine allegata "
              f"({path.name}): descrivi e spiega cio' che si vede nell'immagine "
              "(oggetti, persone, testi scritti, schemi) e costruisci la lezione "
              "solo su quello, senza inventare contenuti non visibili.\n\n" + prompt)
    return [{"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": uri}}]


SCHEMA = """{
  "titolo": "Titolo della lezione (dal documento)",
  "sottotitolo": "Una frase che introduce il percorso",
  "intro": "Narrazione di apertura, 2 frasi, tono naturale e parlato",
  "outro": "Narrazione di conclusione, 2 frasi",
  "citazione": "Una frase memorabile dal documento, breve",
  "moduli": [
    {
      "titolo": "Titolo del modulo (max 60 caratteri)",
      "testo": "2-3 frasi che spiegano il concetto chiave, fedeli al documento",
      "punti": ["elenco puntato 1", "elenco puntato 2", "elenco puntato 3"],
      "keywords": ["parola1", "parola2", "parola3"],
      "narrazione": "1-2 frasi parlate per la slide del modulo",
      "quiz_narrazione": "1 frase parlata che introduce il quiz",
      "quiz": {
        "domanda": "domanda a scelta multipla sul modulo",
        "opzioni": [
          {"testo": "risposta corretta", "corretta": true, "feedback": "perché è giusta"},
          {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"},
          {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"},
          {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"}
        ],
        "ok": "feedback globale quando la risposta è corretta",
        "ko": "feedback globale quando la risposta è errata"
      },
      "abbinamenti": [
        {"termine": "concetto 1", "definizione": "definizione corretta"},
        {"termine": "concetto 2", "definizione": "definizione corretta"},
        {"termine": "conetto 3", "definizione": "definizione corretta"}
      ],
      "vero_falso": [
        {"affermazione": "frase da giudicare Vero o Falso, fedele o contraria al documento",
         "vero": true, "spiegazione": "perché è vero/falso, 1 frase"},
        {"affermazione": "seconda affermazione", "vero": false, "spiegazione": "perché"},
        {"affermazione": "terza affermazione", "vero": true, "spiegazione": "perché"}
      ],
      "sequenza": {
        "istruzione": "Metti in ordine i passaggi di…",
        "passi": ["passo 1 del processo", "passo 2", "passo 3", "passo 4"]
      },
      "compila": [
        {"frase": "frase con una ___ al posto della parola chiave",
         "risposta": "parola corretta",
         "aiuto": ["parola plausibile ma sbagliata", "altra parola sbagliata"]},
        {"frase": "seconda frase con ___", "risposta": "parola corretta",
         "aiuto": ["distrattore"]}
      ],
      "scenari": [
        {"situazione": "caso concreto breve da risolvere",
         "opzioni": [
           {"testo": "azione più corretta", "corretta": true, "conseguenza": "cosa succede e perché"},
           {"testo": "azione sbagliata", "corretta": false, "conseguenza": "rischio o problema"},
           {"testo": "azione sbagliata", "corretta": false, "conseguenza": "rischio o problema"}
         ],
         "conclusione": "morale del caso, 1 frase"}
      ],
      "errori": [
        {"brano": "frase di 15-25 parole che contiene UN errore concettuale",
         "errore": "esatta parte sbagliata del brano",
         "correzione": "versione corretta di quella parte",
         "spiegazione": "perché è un errore, 1 frase"}
      ],
      "flashcards": [
        {"termine": "concetto chiave", "definizione": "spiegazione chiara in max 15 parole"},
        {"termine": "secondo concetto", "definizione": "spiegazione"},
        {"termine": "terzo concetto", "definizione": "spiegazione"}
      ],
      "classificazione": {
        "istruzione": "Assegna ogni elemento alla categoria giusta.",
        "categorie": ["prima categoria", "seconda categoria"],
        "elementi": [
          {"testo": "elemento da classificare", "categoria": "prima categoria"},
          {"testo": "altro elemento", "categoria": "seconda categoria"},
          {"testo": "terzo elemento", "categoria": "prima categoria"},
          {"testo": "quarto elemento", "categoria": "seconda categoria"}
        ]
      }
    }
  ]
}"""

PROMPT_TMPL = """Sei un esperto di instructional design. Trasforma il materiale didattico qui sotto
in una lezione interattiva strutturata. Regole:
- Dividi il materiale in {nmin}-{nmax} moduli logici e coesi (mai meno di {nmin}).
- RISPOSTA COMPATTA: "testo" max 2 frasi, "punti" max 3, spiegazioni e feedback
  max 12 parole ciascuno. Nessun testo fuori dal JSON.
{regole}
{profilo_istruzioni}
- Se il materiale lo consente aggiungi anche "sequenza" (3-5 passi); altrimenti null/vuoto.
- Sii fedele al documento: nessuna invenzione.
- Le narrazioni devono suonare naturali e parlate, in italiano.
- Rispondi SOLO con un JSON valido, senza testo fuori dal JSON, con questa struttura esatta:

{schema}

MATERIALE DIDATTICO:
{testo}"""


def profilo_istruzioni(profilo):
    """Istruzioni LLM dal profilo (durata/livello/obiettivo Bloom/accessibilità)."""
    if not isinstance(profilo, dict):
        return ""
    durata = profilo.get("durata", "standard")
    livello = profilo.get("livello", "intermedio")
    obiettivo = profilo.get("obiettivo", "comprensione")
    bes = profilo.get("accessibilita") == "bes"
    liv = {"base": "linguaggio semplice, definisci ogni termine tecnico, esempi concreti",
           "intermedio": "linguaggio chiaro ma preciso, collegamenti tra concetti",
           "avanzato": "dettagli, casi limite, distinzioni sottili, niente banalizzazioni"}.get(livello, "")
    if obiettivo == "auto":
        ob = ("scegli il livello Bloom più adatto per ogni modulo: "
              "Conoscenza per definizioni/fatti, "
              "Comprensione per concetti da spiegare, "
              "Applicazione per casi pratici/esercizi, "
              "Analisi per confronti/scomposizione/errori")
    else:
        ob = {"conoscenza": "verifica il ricordo: definizioni, fatti, termini chiave",
              "comprensione": "verifica la comprensione: spiega con parole tue, esempi, confronti",
              "applicazione": "verifica l'uso: casi concreti, cosa faresti, errori tipici",
              "analisi": "verifica l'analisi: confronta, scomponi, trova relazioni ed errori"}.get(obiettivo, "")
    # Il profilo BES/DSA ora cambia il GENERE del materiale, non solo la riga
    # di istruzioni: prima cambiava una frase e il resto restava identico
    # (stesse 4 opzioni, stesse 10 attività, stessi termini non spiegati).
    if bes:
        return (f"- PROFILO LEZIONE: durata {durata}, livello {livello} ({liv}). "
                f"Obiettivo Bloom: {obiettivo} ({ob}). "
                f"ACCESSIBILITÀ BES/DSA ATTIVA: massimo 3 opzioni per domanda, "
                f"frasi brevi (max 12 parole), nessun termine tecnico senza "
                f"definizione fra parentesi, massimo 1 attività di verifica per "
                f"modulo, distrattori molto diversi dalla risposta corretta "
                f"(niente quasi-synonimi), e una sola sequenza di passi.")
    return (f"- PROFILO LEZIONE: durata {durata}, livello {livello} ({liv}). "
            f"Obiettivo Bloom: {obiettivo} ({ob}).")


def profilo_moduli(profilo):
    """Range moduli dal profilo durata (None = usa config)."""
    d = (profilo or {}).get("durata", "standard") if isinstance(profilo, dict) else "standard"
    if d == "breve":
        return (3, 4)
    if d == "approfondita":
        return (6, 8)
    return (MIN_MODULI, MAX_MODULI)


def _accetta_moduli(nm, nmin, nmax):
    """Accetta la struttura LLM se il numero di moduli rientra nel range del
    profilo richiesto (tolleranza +1 sul massimo). Il vecchio controllo
    `nm < MIN_MODULI globale su materiale lungo` è stato rimosso: con profilo
    "breve" (3-4) scartava strutture CORRETTE da 3 moduli perché il config
    aveva num_moduli_min=4, e la lezione finiva nel fallback degradato."""
    try:
        return int(nmin) <= int(nm) <= int(nmax) + 1
    except (TypeError, ValueError):
        return False


def _regole_adattive(nchars, profilo=None):
    """Regole per l'LLM proporzionate alla quantità di materiale: con poco
    testo chiediamo meno attività (e MAI inventare), con molto tutto il
    pacchetto. Ritorna (regole, nmin, nmax). Il profilo durata può restringere
    o estendere il range moduli."""
    if nchars < 3500:
        return ("""- Ogni quiz ha ESATTAMENTE 4 opzioni, una sola corretta (se il materiale
  non basta a 4 opzioni serie, usa 3 opzioni: mai distrattori inventati).
- Ogni modulo ha 2 abbinamenti termine/definizione (se il materiale lo consente).
- Ogni modulo ha ESATTAMENTE 2 affermazioni vero/falso (mischiare vere e false)
  con una breve spiegazione.
- Ogni modulo ha ESATTAMENTE 1 frase "compila" (___ = parola chiave mancante;
  "aiuto" = 2 parole plausibili ma SBAGLIATE, mai la risposta).
- Ogni modulo ha ESATTAMENTE 1 scenario decisionale (3 opzioni, una sola corretta).
- Ogni modulo ha ESATTAMENTE 1 "errore" da trovare (brano 15-25 parole;
  "errore" riporta ESATTAMENTE le parole sbagliate del brano).
- Ogni modulo ha ESATTAMENTE 3 "flashcards" termine/definizione sui concetti
  chiave (definizioni brevi, definizioni diverse tra loro).
- Ogni modulo ha 1 "quiz_esame": domanda di SINTESI (mette insieme piu' concetti
  del modulo), diversa dal "quiz" di questo modulo.
- Ogni modulo ha 2 "workbook" (risposta libera breve, 3-12 parole, con 2-3
  "chiavi" obbligatorie): una di definizione, una di applicazione. Se il
  modulo non offre niente da far scrivere, riducile a 1.
- SOLO se il materiale offre concetti raggruppabili in 2-3 CATEGORIE nette
  (es. cause/effetti, vero/mito, tipi), aggiungi anche "classificazione":
  2-3 categorie, 4-6 elementi (testo breve max 6 parole, categoria esistente).
  Se le categorie non sono nette, ometti del tutto "classificazione".
- MATERIALE SCARSO: se un'attività richiede contenuti che nel documento non
  esistono, omettila o rendila più semplice (3 opzioni, 1 abbinamento, 2
  flashcards) piuttosto che inventare.""", 3, 4)
    return ("""- Ogni quiz ha ESATTAMENTE 4 opzioni, una sola corretta.
- Ogni modulo ha 2-3 abbinamenti termine/definizione.
- Ogni modulo ha ESATTAMENTE 3 affermazioni vero/falso (mischiare vere e false)
  con una breve spiegazione.
- Ogni modulo ha ESATTAMENTE 2 frasi "compila" (___ = parola chiave mancante;
  "aiuto" = 2 parole plausibili ma SBAGLIATE, mai la risposta).
- Ogni modulo ha ESATTAMENTE 1 scenario decisionale (3 opzioni, una sola corretta).
- Ogni modulo ha ESATTAMENTE 1 "errore" da trovare (brano 15-25 parole;
  "errore" riporta ESATTAMENTE le parole sbagliate del brano).
- Ogni modulo ha ESATTAMENTE 3 "flashcards" termine/definizione sui concetti
  chiave (definizioni brevi, definizioni diverse tra loro).
- Ogni modulo ha 1 "quiz_esame": domanda di SINTESI (mette insieme piu' concetti
  del modulo), diversa dal "quiz" di questo modulo.
- Ogni modulo ha 2 "workbook" (risposta libera breve, 3-12 parole, con 2-3
  "chiavi" obbligatorie): una di definizione/spiegazione, una di applicazione.
- SOLO se il materiale offre concetti raggruppabili in 2-3 CATEGORIE nette
  (es. cause/effetti, vero/mito, tipi), aggiungi anche "classificazione":
  2-3 categorie, 4-6 elementi (testo breve max 6 parole, categoria esistente).
  Se le categorie non sono nette, ometti del tutto "classificazione".""",
            *profilo_moduli(profilo))


def parse_json(content):
    # niente regex: il pattern `\s*```$` non ancorato fa backtracking O(N^2)
    # su una risposta LLM troncata composta da molti spazi (5-10 s di CPU con
    # il lock anti-concorrenza in mano, su input influenzabile dal documento).
    c = content.strip()
    if c.startswith("```"):
        c = c[3:]
        if c[:4].lower() == "json":
            c = c[4:]
        c = c.rstrip("`")
    start, end = c.find("{"), c.rfind("}")
    if start < 0 or end < start:
        raise ValueError("JSON non trovato nella risposta LLM")
    try:
        return json.loads(c[start:end + 1])
    except ValueError as primo_errore:
        # Un modello reasoning puo' lasciare nel testo esempi o pensieri con
        # graffe prima del JSON finale: prova gli oggetti completi, dall'ultimo.
        pila, in_str, esc, inizio = 0, False, False, -1
        candidati = []
        for i, ch in enumerate(c):
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                if pila == 0:
                    inizio = i
                pila += 1
            elif ch == "}" and pila > 0:
                pila -= 1
                if pila == 0 and inizio >= 0:
                    candidati.append(c[inizio:i + 1])
        for testo in reversed(candidati):
            try:
                obj = json.loads(testo)
                if isinstance(obj, dict):
                    return obj
            except ValueError:
                continue
        raise primo_errore


def _sse_answer(body):
    """Accumula una risposta in streaming.

    Il router (9router) risponde a chunk `data: {...}` per alcune rotte anche
    senza `stream: true`: senza accumulare i delta si perde tutto il contenuto
    e una risposta valida verrebbe scartata."""
    contenuto, ragionamento = [], []
    finish, uso = None, None
    for riga in body.splitlines():
        riga = riga.strip()
        if not riga.startswith("data:"):
            continue
        pezzo = riga[5:].strip()
        if pezzo in ("", "[DONE]"):
            continue
        try:
            obj = json.loads(pezzo)
        except ValueError:
            continue
        for ch in obj.get("choices") or []:
            delta = ch.get("delta") or {}
            msg = ch.get("message") or {}
            # content: accumula delta.content (e fallback message.content)
            for testo in (delta.get("content"), msg.get("content")):
                if isinstance(testo, str) and testo:
                    contenuto.append(testo)
            # reasoning: accumula delta.reasoning_content/reasoning/thinking
            # (alcuni router usano reasoning_content, altri reasoning)
            preso = False
            for src in (delta, msg):
                for campo in ("reasoning_content", "reasoning", "thinking"):
                    val = src.get(campo)
                    if isinstance(val, str) and val:
                        ragionamento.append(val)
                        preso = True
                        break
                if preso:
                    break
            if ch.get("finish_reason"):
                finish = ch["finish_reason"]
        if obj.get("usage"):
            uso = obj["usage"]
    rag = "".join(ragionamento)
    return {"id": "sse", "usage": uso or {},
            "choices": [{"index": 0, "finish_reason": finish,
                         "message": {"role": "assistant",
                                     "content": "".join(contenuto),
                                     "reasoning": rag,
                                     "reasoning_content": rag}}]}


def _extract_api_body(body):
    """Estrae la risposta API: oggetto JSON intero oppure streaming SSE accumulato."""
    if not body or not body.strip():
        raise ValueError("risposta vuota dal router")
    body = body.lstrip("\ufeff")
    righe = body.splitlines()
    prima = next((r.strip() for r in righe if r.strip()), "")
    # SSE puo' iniziare con un evento ("event: ...") o con spazi/BOM prima di
    # "data:": guardiamo le prime righe, non solo la prima.
    if not prima.startswith("{") and any(r.lstrip().startswith("data:") for r in righe[:6]):
        out = _sse_answer(body)
        if not _risposta_testi(out):
            raise ValueError("streaming senza contenuto utile")
        return out
    start = body.find("{")
    if start < 0:
        raise ValueError("JSON non trovato nel body della risposta")
    # `raw_decode` legge un solo oggetto JSON e ignora quel che segue: il router
    # può accodare chunk `data: {...}` dopo il JSON intero (prima il taglio al
    # primo "data:" includeva anche la "d" e la risposta veniva scartata).
    try:
        obj, _fine = json.JSONDecoder().raw_decode(body[start:])
        return obj
    except ValueError:
        end = body.rfind("}")
        if end > start:
            return json.loads(body[start:end + 1])
        raise ValueError("JSON non valido nel body della risposta")


def _risposta_testi(out):
    """Tutti i testi utili della risposta, in ordine di preferenza.

    I modelli reasoning (gpt-oss via router) possono lasciare "content"
    vuoto e scrivere tutto in "reasoning" (o "reasoning_content",
    "thinking"): il JSON va cercato in ciascuno, content per primo."""
    try:
        msg = out["choices"][0].get("message") or {}
    except (KeyError, IndexError, TypeError):
        return []
    testi = []
    for campo in ("content", "reasoning", "reasoning_content", "thinking"):
        txt = msg.get(campo)
        if isinstance(txt, str) and txt.strip() and txt not in testi:
            testi.append(txt)
    return testi


def _risposta_testo(out):
    """Primo testo utile della risposta (content, poi reasoning)."""
    testi = _risposta_testi(out)
    return testi[0] if testi else ""


def _testo_espansione(out):
    """Testo finale per l'espansione argomento.

    Il solo reasoning (pensiero interno) non e' materiale di studio: si usa
    solo se il messaggio non contiene altro (compatibile con i test che
    simulano la risposta con _risposta_testo)."""
    try:
        msg = out["choices"][0].get("message") or {}
    except (KeyError, IndexError, TypeError):
        msg = {}
    content = msg.get("content")
    if isinstance(content, str) and content.strip():
        return content.strip()
    if any(msg.get(k) for k in ("reasoning", "reasoning_content", "thinking")):
        return ""
    return (_risposta_testo(out) or "").strip()


def _dettagli_risposta(out):
    """(finish_reason, token di uscita) per log e diagnosi."""
    try:
        ch = out["choices"][0]
    except (KeyError, IndexError, TypeError):
        return None, None
    return ch.get("finish_reason"), (out.get("usage") or {}).get("completion_tokens")


def _ripara_json(txt, richiedi_moduli=True):
    """Ripara un JSON tagliato a metà (finish_reason="length"): scarta l'ultima
    voce incompleta e chiude stringhe, array e oggetti rimasti aperti. Su rotte
    con tetto di token basso capita spesso: riparare evita di buttare tutto.

    Le risposte troncate sono sempre un PREFISSO valido di JSON; se invece la
    risposta è corrotta (chiusura non combaciante) ci si ferma all'ultimo punto
    sicuro: il risultato è sempre JSON parsabile o ValueError, mai un oggetto
    semi-valido."""
    testo = txt.strip()
    inizio = testo.find("{")
    if inizio < 0:
        raise ValueError("JSON non trovato nella risposta LLM")
    testo = testo[inizio:]
    pila, in_str, esc = [], False, False
    ultimo_completo = 0
    for i, c in enumerate(testo):
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c in "{[":
            pila.append(c)
        elif c in "}]":
            # chiusura che non combacia con l'apertura = risposta corrotta
            # (non solo troncata): niente pop cieco, altrimenti un `}` finirebbe
            # a chiudere un array e il prodotto non parserebbe. Ci si ferma
            # all'ultimo punto sicuro.
            if not pila or (c == "}" and pila[-1] != "{") or (c == "]" and pila[-1] != "["):
                break
            pila.pop()
            ultimo_completo = i + 1
            if not pila:
                break
        elif c == "," and len(pila) <= 1:
            ultimo_completo = i
    troncato = testo[:ultimo_completo].rstrip().rstrip(",")
    if "{" not in troncato:
        raise ValueError("JSON troncato: nulla di recuperabile")
    aperti, in_str, esc = [], False, False
    for c in troncato:
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c in "{[":
            aperti.append(c)
        elif c in "}]" and aperti:
            if ((c == "}" and aperti[-1] != "{")
                    or (c == "]" and aperti[-1] != "[")):
                break
            aperti.pop()
    coda = '"' if in_str else ""
    for a in reversed(aperti):
        coda += "}" if a == "{" else "]"
    obj = json.loads(troncato + coda)
    if not isinstance(obj, dict):
        raise ValueError("JSON troncato senza contenuti recuperabili")
    if richiedi_moduli:
        if not obj.get("moduli"):
            raise ValueError("JSON troncato senza moduli recuperabili")
    elif not any(obj.get(k) for k in ("moduli", "quiz", "quiz_esame", "abbinamenti",
                                       "vero_falso", "sequenza", "compila", "scenari",
                                       "errori", "classificazione", "flashcards",
                                       "workbook", "quiz_narrazione")):
        raise ValueError("JSON troncato senza contenuti recuperabili")
    return obj


def _ripara_risposta(testi):
    """Prova a riparare una risposta JSON troncata (scheletro o attività)."""
    for testo in testi:
        for richiedi_moduli in (True, False):
            try:
                obj = _ripara_json(testo, richiedi_moduli=richiedi_moduli)
            except (ValueError, TypeError):
                continue
            if isinstance(obj, dict) and obj:
                return obj
    return None


# Parametri LLM tarati sulle rotte gratuite del router (9router/comboact).
# Timeout lungo (180-300s) per generazioni lente; max_tokens generoso per
# sezione; concorrenza bassa (2-3) con coda per evitare 429/risposte vuote.
# Sovrascrivibili da config.json.
LLM_REQUEST_TIMEOUT = max(180, min(int(CONFIG.get("llm_timeout", 240)), 300))  # s per richiesta
LLM_TOTAL_DEADLINE = max(120, int(CONFIG.get("llm_deadline", 600)))           # s totali per fase
LLM_MAX_TOKENS = max(2000, min(int(CONFIG.get("llm_max_tokens", 8000)), 16000))  # tetto output
LLM_PARALLEL = max(1, min(int(CONFIG.get("llm_parallel", 2)), 3))  # max 2-3 richieste concorrenti
# guardrail: prompt totale sotto ~16-20k token (stima conservativa ~3.5 char/token)
LLM_MAX_PROMPT_CHARS = max(8000, int(CONFIG.get("llm_max_prompt_chars", 56000)))
# "due_fasi" = scheletro + attività modulo per modulo (regge i tetti di token
# delle rotte gratuite); "unica" = una sola richiesta con il pacchetto completo.
LLM_MODO = str(CONFIG.get("llm_modo", "due_fasi")).lower()
# A/B test: disattiva Token Saver (Caveman/Ponytail/REA) lato router per le
# richieste dell'app, perché può comprimere/alterare istruzioni e favorire
# risposte vuote o troppo corte. Default: disattivato (piu' fedele al prompt).
LLM_DISABLE_TOKEN_SAVER = bool(CONFIG.get("llm_disable_token_saver", True))
# Semaforo globale: limita davvero le richieste LLM concorrenti (coda).
_LLM_SEMA = threading.BoundedSemaphore(LLM_PARALLEL)

# Rotte risultate non disponibili (cooldown/quota) durante la build corrente:
# ritentarle a ogni modulo costa minuti di attesa senza possibilità di riuscita.
# `set` e `dict` non sono thread-safe: i worker LLM e i modelli Whisper
# li toccano in parallelo (aggiunte e letture si sovrappongono).
# Non porta a corruzione, ma perde scritture.
_LLM_MORTE = set()
_LLM_MORTE_LOCK = threading.Lock()


def _llm_headers():
    h = {"Content-Type": "application/json"}
    # invia comunque la chiave (9router locale puo' ignorarla, ma l'app la manda sempre)
    h["Authorization"] = f"Bearer {LLM_API_KEY or 'nokey'}"
    # A/B test: disattiva Token Saver (Caveman/Ponytail/REA) per evitare che
    # comprima/alteri le istruzioni dell'app producendo risposte vuote o corte.
    if LLM_DISABLE_TOKEN_SAVER:
        h["X-Token-Saver"] = "off"
        h["X-9Router-Token-Saver"] = "off"
    return h


_LLM_MODEL_META: dict[str, object] = {"at": 0.0, "url": None, "data": {}}
_LLM_MODEL_META_LOCK = threading.Lock()
_LLM_MODEL_META_TTL = 60


def _llm_models_meta():
    """Metadati dei modelli di 9router (token di uscita, contesto, visione).

    /v1/models di 9router dichiara max_completion_tokens e context_length:
    usarli evita richieste oltre il tetto della rotta e troncamenti inutili.
    Il risultato resta in cache breve; se il router non risponde si usano i
    limiti sicuri del progetto.
    """
    now = time.time()
    with _LLM_MODEL_META_LOCK:
        if (_LLM_MODEL_META.get("url") == LLM_URL
                and now - float(_LLM_MODEL_META.get("at") or 0.0) < _LLM_MODEL_META_TTL):
            return dict(_LLM_MODEL_META.get("data") or {})
    data = {}
    try:
        with urllib.request.urlopen(f"{LLM_URL}/models", timeout=3) as r:
            raw = json.loads(r.read().decode("utf-8"))
        for m in raw.get("data", []):
            if not isinstance(m, dict) or not m.get("id"):
                continue
            caps = m.get("capabilities") if isinstance(m.get("capabilities"), dict) else {}
            try:
                ctx = int(m.get("context_length") or caps.get("contextWindow") or 0)
            except (TypeError, ValueError):
                ctx = 0
            try:
                maxout = int(m.get("max_completion_tokens")
                             or caps.get("maxOutput")
                             or m.get("max_output_tokens") or 0)
            except (TypeError, ValueError):
                maxout = 0
            data[str(m["id"])] = {"context": max(0, ctx), "max_tokens": max(0, maxout),
                                   "vision": bool(caps.get("vision")),
                                   "reasoning": bool(caps.get("reasoning"))}
    except Exception:
        data = {}
    with _LLM_MODEL_META_LOCK:
        _LLM_MODEL_META.update(at=time.time(), url=LLM_URL, data=data)
    return dict(data)


def _llm_model_meta(model):
    return _llm_models_meta().get(str(model or ""), {}) or {}


def _llm_model_max_tokens(model, requested, meta=None):
    """Tetto di uscita per il modello: minore tra richiesta e capacita' 9router."""
    req = max(256, int(requested or LLM_MAX_TOKENS))
    if meta is None:
        meta = _llm_model_meta(model)
    cap = int((meta or {}).get("max_tokens") or 0)
    return min(req, cap) if cap >= 256 else req


def _llm_prompt_limit(model, max_out, meta=None):
    """Caratteri di prompt ammessi dal contesto del modello (stima prudente).

    Su comboact il router aggiunge ~2000 token di prompt di sistema anche a
    messaggi minimi: senza riservarli il prompt sembrava stare nel contesto
    ma il router lo rifiutava o troncava."""
    limit = LLM_MAX_PROMPT_CHARS
    if meta is None:
        meta = _llm_model_meta(model)
    ctx = int((meta or {}).get("context") or 0)
    if ctx > 0:
        budget_tokens = max(1024, ctx - max(256, int(max_out or 0)) - 2000)
        limit = min(limit, int(budget_tokens * 3.0))
    return max(2000, limit)


def _llm_reasoning_effort(model, meta=None):
    """Sforzo di ragionamento da chiedere a 9router (None = non inviarlo).

    Sui modelli reasoning dietro comboact il pensiero consuma il tetto di
    token e la risposta arriva troncata (finish_reason=length, content
    vuoto). Con "low" restano token per il JSON e la risposta arriva in
    pochi secondi. Lo inviamo solo ai modelli dichiarati reasoning."""
    val = str(CONFIG.get("llm_reasoning_effort", "low") or "").strip().lower()
    if val in ("", "auto", "default"):
        return None
    if val not in ("none", "minimal", "low", "medium", "high"):
        val = "low"
    if meta is None:
        meta = _llm_model_meta(model)
    if not isinstance(meta, dict) or not meta.get("reasoning"):
        return None
    return val


def _llm_chain_candidates():
    """Catena dei modelli configurati (primario, fallback, comboact)."""
    catena = CONFIG.get("llm_modelli_fallback")
    if not isinstance(catena, list) or not catena:
        catena = [LLM_MODEL or "comboact", "comboact"]
    cand = []
    for m in [LLM_MODEL or "comboact", *catena, "comboact"]:
        if m and m not in cand:
            cand.append(m)
    return cand


def _modelli_alternativi(escludi=(), limite=4):
    """Modelli diretti di 9router da provare se la catena configurata e' morta."""
    metas = _llm_models_meta()
    cand = []
    for mid, info in metas.items():
        if not mid or mid in escludi or mid == "comboact" or not isinstance(info, dict):
            continue
        if int(info.get("context") or 0) < 32000 or int(info.get("max_tokens") or 0) < 4000:
            continue
        nome = str(mid).lower()
        if any(k in nome for k in ("embed", "whisper", "tts", "image", "dall", "flux",
                                    "video", "audio", "rerank", "moderation")):
            continue
        score = 0
        if "flash" in nome:
            score += 40
        if "lite" in nome:
            score += 15
        if "mini" in nome:
            score += 8
        if info.get("reasoning"):
            score += 4
        if info.get("vision"):
            score += 2
        cand.append((-score, len(nome), mid))
    cand.sort()
    return [mid for _, _, mid in cand[:max(1, int(limite))]]


def _trova_modello_alternativo(escludi=(), limite=4, timeout=8):
    """Probe rapido su modelli diretti finche' uno risponde (per fallback)."""
    for mid in _modelli_alternativi(escludi=escludi, limite=limite):
        try:
            if probe_llm_model(mid, timeout=timeout):
                print(f"  modello alternativo attivo: {mid}", flush=True)
                with _LLM_VERIFIED_LOCK:
                    _LLM_VERIFIED.update(at=time.time(), models=[mid], active=mid, error=None)
                return mid
            print(f"  alternativa non utilizzabile: {mid}", flush=True)
        except Exception:
            continue
    return None


def _errore_formato_json(msg):
    """La rotta rifiuta response_format/json_object (HTTP 400/422)."""
    m = str(msg or "").lower()
    return any(k in m for k in ("response_format", "json_object", "json mode", "json schema",
                                "http 400", "http 422", "bad request", "unprocessable"))


def _retry_after_seconds(msg):
    """Secondi indicati da Retry-After (0..30), oppure None."""
    m = re.search(r"retry-after\s*=\s*(\d+(?:\.\d+)?)", str(msg or ""), re.I)
    if not m:
        return None
    try:
        return max(0.0, min(float(m.group(1)), 30.0))
    except ValueError:
        return None


def _llm_log(model_req, out, t0, err=None, status=None):
    """Log diagnostico per ogni chiamata LLM (richiesto per debug router/modelli)."""
    ms = int((time.time() - t0) * 1000)
    model_out = None
    finish = None
    clen = 0
    if isinstance(out, dict):
        model_out = out.get("model")
        try:
            ch = (out.get("choices") or [{}])[0] or {}
            finish = ch.get("finish_reason")
            msg = ch.get("message") or {}
            parts = [msg.get("content"), msg.get("reasoning"), msg.get("reasoning_content"), msg.get("thinking")]
            clen = sum(len(p) for p in parts if isinstance(p, str))
        except Exception:
            pass
    ts = time.strftime("%Y-%m-%dT%H:%M:%S")
    if status is None and err is not None:
        status = getattr(err, "code", None) or type(err).__name__
    if status is None:
        status = "ok"
    print(f"  [llm] ts={ts} req={model_req} got={model_out} ms={ms} finish={finish} len={clen} code={status}", flush=True)


def _llm_richiesta(payload, timeout=None):
    """POST a /chat/completions con lettura risposta (JSON o streaming SSE).

    - stream=true: accumula delta.content + delta.reasoning_content.
    - concorrenza limitata a LLM_PARALLEL (coda/semaforo globale).
    - timeout client lungo (default LLM_REQUEST_TIMEOUT, 180-300s).
    - logga timestamp, modello richiesto/restituito, latenza, finish_reason,
      lunghezza contenuto e codice errore.
    """
    payload = dict(payload)
    payload.setdefault("stream", True)
    # A/B Token Saver: chiedi anche lato payload di non comprimere le istruzioni.
    if LLM_DISABLE_TOKEN_SAVER:
        payload.setdefault("token_saver", False)
    model_req = payload.get("model")
    t0 = time.time()
    out = None
    err = None
    status = None
    _LLM_SEMA.acquire()
    try:
        req = urllib.request.Request(
            f"{LLM_URL}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=_llm_headers())
        try:
            with urllib.request.urlopen(req, timeout=timeout or LLM_REQUEST_TIMEOUT) as r:
                raw = r.read().decode("utf-8", "replace")
                status = getattr(r, "status", 200)
            out = _extract_api_body(raw)
            return out
        except urllib.error.HTTPError as e:
            err = e
            status = e.code
            # leggi body per diagnosi (puo' contenere messaggio utile)
            try:
                body = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                body = ""
            retry_after = ""
            try:
                hdr = e.headers.get("Retry-After") if e.headers else None
                if hdr is not None and str(hdr).strip():
                    retry_after = f" | retry-after={str(hdr).strip()[:16]}"
            except Exception:
                retry_after = ""
            raise RuntimeError(f"HTTP {e.code}: {body or e.reason}{retry_after}") from e
        except Exception as e:
            err = e
            raise
        finally:
            _llm_log(model_req, out, t0, err=err, status=status)
    finally:
        _LLM_SEMA.release()


def _rotta_morta(msg):
    """Errore della rotta, non della richiesta: modello inesistente o non
    autorizzato, quota/rate limit esaurito. Ritentarla nella stessa build è
    tempo perso (il cooldown del router dura minuti)."""
    m = str(msg).lower()
    return any(k in m for k in ("503", "502", "504", "404", "429", "service unavailable",
                                "rate limit", "does not exist", "do not have access",
                                "insufficient_quota", "unavailable", "quota"))


def _errore_trasporto(msg):
    """Errore di rete/HTTP: ritentare subito senza response_format non cambia
    nulla e costa un altro timeout intero."""
    m = str(msg).lower()
    return any(k in m for k in ("timed out", "timeout", "urlopen error", "connection",
                                "refused", "reset", "http error", "risposta vuota",
                                "json non trovato nel body", "streaming senza contenuto"))


SCHEMA_SCHELETRO = """{
  "titolo": "Titolo della lezione (dal documento)",
  "sottotitolo": "Una frase che introduce il percorso",
  "intro": "Narrazione di apertura, 2 frasi, tono naturale e parlato",
  "outro": "Narrazione di conclusione, 2 frasi",
  "citazione": "Una frase memorabile dal documento, breve",
  "moduli": [
    {
      "titolo": "Titolo del modulo (max 60 caratteri)",
      "testo": "2-3 frasi che spiegano il concetto chiave, fedeli al documento",
      "punti": ["elenco puntato 1", "elenco puntato 2", "elenco puntato 3"],
      "keywords": ["parola1", "parola2", "parola3"],
      "narrazione": "1-2 frasi parlate per la slide del modulo",
      "bloom": "conoscenza|comprensione|applicazione|analisi"
    }
  ]
}"""

PROMPT_SCHELETRO = """Sei un esperto di instructional design. Trasforma il materiale qui sotto
nella STRUTTURA di una lezione interattiva: titolo, testi e scaletta dei moduli.
Le attività di verifica (quiz, vero/falso, flashcards…) NON servono adesso:
vengono generate dopo, modulo per modulo. Regole:
- Dividi il materiale in {nmin}-{nmax} moduli logici e coesi (mai meno di {nmin}).
- Per ogni modulo indica "bloom": il livello più adatto a QUEL modulo
  (conoscenza per definizioni e fatti, comprensione per spiegare e confrontare,
  applicazione per usare una regola, analisi per distinguere e scomporre).
  Con obiettivo "{obiettivo}" il livello si colloca attorno a quello, salvo
  che il modulo funzioni meglio su un altro.
- RISPOSTA COMPATTA: "testo" max 2 frasi, "punti" max 3, "narrazione" 1-2 frasi.
{regole}
{profilo_istruzioni}
- Sii fedele al documento: nessuna invenzione.
- Rispondi SOLO con il JSON dello schema, nessun testo fuori dal JSON.

SCHEMA JSON (esatto, rispetta i nomi dei campi):
{schema}

MATERIALE DIDATTICO:
{testo}"""

SCHEMA_MODULO = """{
  "quiz_narrazione": "1 frase parlata che introduce il quiz",
  "quiz": {
    "domanda": "domanda a scelta multipla sul modulo",
    "opzioni": [
      {"testo": "risposta corretta", "corretta": true, "feedback": "perché è giusta"},
      {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"}
    ],
    "ok": "feedback quando la risposta è corretta",
    "ko": "feedback quando la risposta è errata"
  },
  "abbinamenti": [{"termine": "concetto", "definizione": "definizione corretta"}],
  "vero_falso": [{"affermazione": "frase da giudicare Vero o Falso", "vero": true,
                  "spiegazione": "perché è vero/falso, 1 frase"}],
  "sequenza": {"istruzione": "Metti in ordine i passaggi di…",
               "passi": ["passo 1", "passo 2", "passo 3"]},
  "compila": [{"frase": "frase con una ___ al posto della parola chiave",
               "risposta": "parola corretta", "aiuto": ["distrattore", "distrattore"]}],
  "scenari": [{"situazione": "caso concreto breve da risolvere",
               "opzioni": [{"testo": "azione più corretta", "corretta": true,
                            "conseguenza": "cosa succede e perché"}],
               "conclusione": "morale del caso, 1 frase"}],
  "errori": [{"brano": "frase di 15-25 parole con UN errore concettuale",
              "errore": "esatta parte sbagliata del brano",
              "correzione": "versione corretta di quella parte",
              "spiegazione": "perché è un errore, 1 frase"}],
  "classificazione": {"istruzione": "Assegna ogni elemento alla categoria giusta",
                      "categorie": ["categoria 1", "categoria 2", "categoria 3"],
                      "elementi": [{"testo": "concetto breve", "categoria": "categoria 1",
                                    "spiegazione": "perché finisce lì, 1 frase"}]},
  "flashcards": [{"termine": "concetto chiave", "definizione": "spiegazione in max 15 parole"}],
  "workbook": [
    {"domanda": "domanda che chiede una RISPOSTA LIBERA in una riga",
     "risposta": "risposta attesa, 3-12 parole",
     "chiavi": ["parola", "altra parola"],
     "spiegazione": "perché questa è la risposta, 1 frase",
     "aiuto": "suggerimento mostrato prima di rispondere, 1 frase breve"}
  ],
  "quiz_esame": {
    "domanda": "domanda di SINTESI, mai identica a quella del quiz del modulo",
    "opzioni": [
      {"testo": "risposta corretta", "corretta": true, "feedback": "perché è giusta"},
      {"testo": "distrattore", "corretta": false, "feedback": "perché è sbagliata"}
    ],
    "ok": "feedback quando la risposta è corretta",
    "ko": "feedback quando la risposta è errata"
  }
}"""

PROMPT_ATTIVITA = """Sei un esperto di instructional design. Genera le ATTIVITÀ DI VERIFICA
per UN SOLO modulo (il {indice} di {totale}) della lezione.

MODULO:
{modulo}
{profilo_istruzioni}
{regole}
- Ogni attività deve riferirsi SOLO al contenuto del modulo qui sopra.
- "quiz_esame" è la domanda che verrà posta a FINE percorso: deve mettere
  insieme più concetti del modulo (sintesi, confronto, trasferimento) e NON
  può essere uguale al campo "quiz". È l'unica attività da generare sempre.
- "workbook": 2-4 domande con RISPOSTA LIBERA (definisci, spiega, elenca,
  confronta). La risposta attesa deve essere BREVE (3-12 parole) e verificabile:
  indica in "chiavi" le parole che DEVONO comparire nella risposta corretta
  (2-3 parole chiave, mai la risposta intera). Non porre domande con risposta
  sì/no, che si risolvono con un quiz.
- Rispondi SOLO con il JSON dello schema, nessun testo fuori dal JSON.

SCHEMA JSON DELLE ATTIVITÀ (esatto, rispetta i nomi dei campi):
{schema_modulo}

MATERIALE DI RIFERIMENTO (solo per il lessico: non aggiungere contenuti nuovi):
{contesto}"""


def _backoff_sleep(attempt, base=1.5, cap=30):
    # backoff esponenziale con jitter (429/502/vuoto/length)
    delay = min(cap, base * (2 ** max(0, attempt - 1)))
    delay = delay + random.uniform(0, min(1.5, delay / 2))
    time.sleep(delay)


def _prompt_piu_corto(prompt, fattore=0.75):
    """Riduce il prompt per retry su finish_reason=length: taglia la parte
    centrale (di solito materiale) mantenendo inizio e fine (istruzioni/schema)."""
    if len(prompt) <= 6000:
        return prompt
    keep = int(len(prompt) * fattore)
    head = int(keep * 0.65)
    tail = keep - head
    return (prompt[:head]
            + "\n\n[...materiale compresso per retry: rispondi in modo piu' compatto...]\n\n"
            + prompt[-tail:])


def _llm_json(prompt, models, max_tokens=None, timeout=None):
    """Chiama i modelli in catena finché una risposta è un JSON valido.

    - retry su 429/502/contenuto vuoto/timeout con backoff esponenziale+jitter
    - finish_reason=length: ritenta con prompt piu' corto o max_tokens maggiore,
      poi fallback a riparazione JSON come ultima risorsa
    - response_format JSON con fallback senza response_format e parsing/riparazione
    - coda di concorrenza gestita in _llm_richiesta (semaforo)
    """
    ultimo = None
    t0 = time.time()
    attempt = 0
    cur_prompt = prompt
    cur_max = max_tokens or LLM_MAX_TOKENS
    models = list(models or [])
    # guardrail: mantieni prompt totale sotto ~16-20k token
    if isinstance(cur_prompt, str) and len(cur_prompt) > LLM_MAX_PROMPT_CHARS:
        cur_prompt = _prompt_piu_corto(cur_prompt, fattore=LLM_MAX_PROMPT_CHARS / max(1, len(cur_prompt)))
    troncati = {}
    while time.time() - t0 < LLM_TOTAL_DEADLINE:
        attempt += 1
        for model in list(models):
            if model in _LLM_MORTE:
                continue
            if time.time() - t0 > LLM_TOTAL_DEADLINE:
                break
            print(f"  LLM tentativo {attempt}: modello {model}…", flush=True)
            # Limiti della rotta scelta: mai oltre max_completion_tokens ne' il
            # contesto dichiarati da 9router in /v1/models.
            meta = _llm_model_meta(model)
            model_max = _llm_model_max_tokens(model, cur_max, meta=meta)
            model_prompt = cur_prompt
            if isinstance(model_prompt, str):
                prompt_limit = _llm_prompt_limit(model, model_max, meta=meta)
                if len(model_prompt) > prompt_limit:
                    model_prompt = _prompt_piu_corto(
                        model_prompt, fattore=prompt_limit / max(1, len(model_prompt)))
                    print(f"  prompt ridotto a {len(model_prompt)} caratteri per il contesto di {model}",
                          flush=True)
            payload = {"model": model, "temperature": 0.3,
                       "max_tokens": model_max,
                       "messages": [{"role": "system", "content": "Rispondi SOLO con JSON valido."},
                                    {"role": "user", "content": model_prompt}]}
            sforzo = _llm_reasoning_effort(model, meta=meta)
            if sforzo:
                payload["reasoning_effort"] = sforzo
            # JSON mode prima, poi fallback senza (piu' compatibile)
            for use_rf in (True, False):
                p = dict(payload)
                if use_rf:
                    p["response_format"] = {"type": "json_object"}
                t_req = time.time()
                out = None
                try:
                    out = _llm_richiesta(p, timeout=timeout)
                    testi = _risposta_testi(out)
                    if not testi:
                        raise ValueError("risposta senza contenuto (content e reasoning vuoti)")
                    fin, tok = _dettagli_risposta(out)
                    # JSON valido: content per primo, poi reasoning/reasoning_content.
                    for testo in testi:
                        try:
                            obj = parse_json(testo)
                        except ValueError:
                            continue
                        if isinstance(obj, dict):
                            return obj, model
                    # JSON non valido o troncato: prova a recuperare la parte completa.
                    riparato = _ripara_risposta(testi)
                    if riparato is not None:
                        if fin == "length":
                            print(f"  risposta troncata (length, tok={tok}): recuperata la parte completa",
                                  flush=True)
                        else:
                            print("  JSON non valido/troncato: riparato e accettato", flush=True)
                        return riparato, model
                    if fin == "length":
                        n_tr = troncati.get(model, 0) + 1
                        troncati[model] = n_tr
                        ultimo = ValueError(f"risposta troncata (finish_reason=length, tok={tok})")
                        print(f"  risposta troncata (length, tok={tok}): ritento con prompt piu' corto/max_tokens maggiore",
                              flush=True)
                        tetto = _llm_model_max_tokens(model, 12000, meta=meta)
                        nuovo_max = min(12000, cur_max + 2000, tetto)
                        if nuovo_max > cur_max:
                            cur_max = nuovo_max
                        elif isinstance(cur_prompt, str):
                            nuovo = _prompt_piu_corto(cur_prompt)
                            if nuovo != cur_prompt:
                                cur_prompt = nuovo
                        if n_tr >= 3:
                            with _LLM_MORTE_LOCK:
                                _LLM_MORTE.add(model)
                        break
                    raise ValueError("JSON non valido nella risposta LLM")
                except Exception as e:  # noqa: BLE001
                    ultimo = e
                    fin, tok = _dettagli_risposta(out) if out else (None, None)
                    extra = f", finish={fin}" if fin else ""
                    if tok:
                        extra += f", tok={tok}"
                    print(f"  scarto {model} in {time.time() - t_req:.0f}s{extra}: "
                          f"{str(e)[:160]}", flush=True)
                    msg = str(e)
                    low = msg.lower()
                    # reasoning_effort rifiutato da una rotta: toglilo e riprova
                    if "reasoning_effort" in low and "reasoning_effort" in payload:
                        payload.pop("reasoning_effort", None)
                        print(f"  {model}: reasoning_effort non supportato, riprovo senza",
                              flush=True)
                    # JSON mode rifiutato dalla rotta (HTTP 400/422): prova
                    # subito senza response_format, senza perdere il modello.
                    if use_rf and _errore_formato_json(msg):
                        print(f"  {model}: response_format non supportato, riprovo senza JSON mode",
                              flush=True)
                        continue
                    # 429/502/contenuto vuoto/timeout: backoff e riprova
                    retryable_status = any(k in low for k in ("429", "502", "503", "504", "rate limit", "empty", "contenuto vuot", "senza contenuto", "timeout", "timed out"))
                    if not isinstance(e, ValueError) and _rotta_morta(msg) and not retryable_status:
                        with _LLM_MORTE_LOCK:
                            _LLM_MORTE.add(model)
                        print(f"  rotta {model} non disponibile: la salto nei tentativi successivi",
                              flush=True)
                        break
                    if retryable_status:
                        attesa = _retry_after_seconds(msg)
                        if attesa is not None:
                            time.sleep(attesa)
                        else:
                            _backoff_sleep(attempt)
                        # su 429 resta sullo stesso modello (puo' riprendersi) ma lascia spazio agli altri
                        continue
                    if _errore_trasporto(msg) or not _is_retryable(msg):
                        break
        if _LLM_MORTE and len(_LLM_MORTE) >= len(models):
            # fallback automatico: un modello diretto di 9router, oppure
            # riseleziona la catena se il probe precedente era vecchio.
            freschi = []
            alt = None
            try:
                alt = _trova_modello_alternativo(escludi=set(models) | set(_LLM_MORTE))
            except Exception:
                alt = None
            if alt:
                freschi = [alt]
            else:
                try:
                    freschi = resolve_llm_models(models, force=True)
                except Exception:
                    freschi = []
            if freschi and any(m not in _LLM_MORTE for m in freschi):
                print(f"  fallback automatico: modelli attivi {freschi[:3]}", flush=True)
                with _LLM_MORTE_LOCK:
                    _LLM_MORTE.clear()
                models = list(dict.fromkeys(freschi + models))
                _LLM_METRICS["fallback_refresh"] = _LLM_METRICS.get("fallback_refresh", 0) + 1
                _llm_history_add({"kind": "fallback_refresh", "active": freschi[0] if freschi else None,
                                  "models": freschi[:5]})
                continue
            raise RuntimeError("tutte le rotte LLM non disponibili o in cooldown "
                               f"({', '.join(sorted(_LLM_MORTE))}): {ultimo}")
        if time.time() - t0 < LLM_TOTAL_DEADLINE:
            _backoff_sleep(attempt)
    raise RuntimeError(f"LLM non disponibile entro {LLM_TOTAL_DEADLINE}s: {ultimo}")


def _llm_attivita_moduli(struct, testo, regole, profilo, models):
    """Genera le attività modulo per modulo, in parallelo.

    Una richiesta unica con tutti i moduli e tutte le attività supera il tetto
    di token di molte rotte gratuite: il modello risponde troncato (o con un
    solo modulo) e la risposta va buttata. Chiedendo le attività di UN modulo
    per volta ogni risposta resta piccola e completa; le chiamate viaggiano in
    parallelo, quindi il tempo complessivo non cresce. Se un modulo fallisce
    la generazione si blocca: non si consegnano lezioni incomplete."""
    moduli = [m for m in struct.get("moduli", []) if isinstance(m, dict)]
    if not moduli:
        return
    campi = ("quiz_narrazione", "quiz", "quiz_esame", "abbinamenti", "vero_falso",
             "sequenza", "compila", "scenari", "errori", "classificazione",
             "flashcards", "workbook")
    # istruzioni di profilo calcolate UNA volta, non una per modulo
    istruzioni = profilo_istruzioni(profilo)
    reuse = CONFIG.get("llm_cache_attivita", True)
    n_cache = 0

    errori = []

    def una(posizione, modulo):
        nonlocal n_cache
        key = _llm_cache_key_attivita(modulo, profilo, models) if reuse else None
        if key:
            hit = _llm_cache_get_raw(key)
            if isinstance(hit, dict) and isinstance(hit.get("att"), dict):
                n_cache += 1
                for campo in campi:
                    if hit["att"].get(campo) not in (None, [], ""):
                        modulo[campo] = hit["att"][campo]
                return
        # contesto: finestra attorno al modulo, non la TESTA del documento.
        # testo[:1500] era identico per ogni modulo E già inviato per intero
        # nella chiamata di fase 1: 1500 caratteri ridondanti per modulo.
        # il livello Bloom del modulo entra nel prompt: e' lui che decide quali
        # attività servono (ricordare per una comprensione, analizzare per
        # un'analisi) e senza questo il modello rispondeva sempre con lo
        # stesso mix, indipendentemente dall'obiettivo del modulo
        bloom = _bloom_valido(modulo.get("bloom"))
        obiettivo_modulo = (
            f"- Livello Bloom di QUESTO modulo: {bloom}. Scegli le attività "
            f"adatte a {BLOOM_LABEL.get(bloom, bloom)}: "
            f"{_ATTIVITA_PER_BLOOM.get(bloom, '')}\n" if bloom else "")
        prompt = PROMPT_ATTIVITA.format(
            indice=posizione + 1, totale=len(moduli),
            modulo=json.dumps({k: modulo.get(k) for k in ("titolo", "testo", "punti", "keywords")},
                              ensure_ascii=False),
            regole=regole + "\n" + obiettivo_modulo,
            schema_modulo=SCHEMA_MODULO,
            profilo_istruzioni=istruzioni,
            contesto=_contesto_modulo(testo, modulo, posizione, len(moduli)))
        try:
            att, _m = _llm_json(prompt, models, max_tokens=LLM_MAX_TOKENS)
        except Exception as e:  # noqa: BLE001
            msg = f"modulo {posizione + 1}: {str(e)[:100]}"
            errori.append(msg)
            print(f"  attività {msg} non generate", flush=True)
            return
        # successo parziale persiste: un retry non rifà i moduli già OK
        if key:
            _llm_cache_put_raw(key, {"att": att})
        for campo in campi:
            if att.get(campo) not in (None, [], ""):
                modulo[campo] = att[campo]

    with ThreadPoolExecutor(max_workers=LLM_PARALLEL) as pool:
        list(pool.map(lambda p: una(*p), list(enumerate(moduli))))
    if errori:
        raise LLMIndisponibile(
            "Attività LLM non completate per tutti i moduli (lezione bloccata, "
            "nessuna bozza): " + "; ".join(errori))
    print(f"  attività per {len(moduli)} moduli "
          f"(quiz: {sum(1 for m in moduli if m.get('quiz'))}"
          + (f", {n_cache} dalla cache" if n_cache else "") + ")", flush=True)


def _contesto_modulo(testo, modulo, posizione, totale):
    """Finestra di contesto attorno al modulo, non la testa del documento.

    Il materiale utile per il modulo i è attorno a metà del testo (i moduli sono
    nello stesso ordine dei paragrafi della fonte), non all'inizio.
    """
    n = len(testo)
    if n <= 1500:
        return testo
    # il modulo i occupa la porzione [i/totale, (i+1)/total) del documento
    centro = int(n * (posizione + 0.5) / max(1, totale))
    return testo[max(0, centro - 750):centro + 750]


def llm_structure(ext, use_cache=True, profilo=None, primo_contenuto=None):
    """Chiama 9router e restituisce (struttura, via).
    via è "cache" se la struttura viene riusata da una chiamata precedente
    sulla stessa fonte (stesso hash testo+modello+parametri+profilo), altrimenti "llm".
    Con use_cache (default), rigenerare lo stesso materiale non rifà la chiamata
    LLM (che può durare minuti): si usa --no-cache per forzare contenuti nuovi."""
    key = _llm_cache_key(ext, profilo) if use_cache else None
    if key:
        hit = _llm_cache_get(key)
        if hit is not None:
            print("  cache LLM: struttura riusata (fonte, modello e profilo invariati; "
                  "--no-cache per rigenerarla)", flush=True)
            return hit, "cache"
    testo = _flatten(ext)
    regole, nmin, nmax = _regole_adattive(len(testo), profilo)
    if (nmin, nmax) != profilo_moduli(profilo):
        print(f"  materiale corto ({len(testo)} caratteri): moduli {nmin}-{nmax} "
              "e attività ridotte per non inventare contenuti", flush=True)
    print(f"  profilo: {((profilo or {}).get('durata', '?'))}/"
          f"{((profilo or {}).get('livello', '?'))}/"
          f"{((profilo or {}).get('obiettivo', '?'))} -> moduli {nmin}-{nmax}", flush=True)
    if primo_contenuto is not None:
        # materiale immagine: solo modelli con visione
        candidati = _vision_models()
    else:
        candidati = _llm_chain_candidates()
    # Controllo automatico: usa solo modelli realmente raggiungibili (cache breve).
    models = resolve_llm_models(candidati)
    if not models and primo_contenuto is None:
        alt = _trova_modello_alternativo(escludi=set(candidati) | {"comboact"})
        if alt:
            models = [alt]
    if not models:
        raise LLMIndisponibile(
            "Nessun modello LLM raggiungibile al probe: " + ", ".join(candidati[:6]))
    _LLM_MORTE.clear()
    if LLM_MODO == "unica":
        # una sola richiesta con tutte le attività: regge solo con modelli che
        # completano output lunghi (le rotte gratuite spesso li troncano)
        prompt = PROMPT_TMPL.format(nmin=nmin, nmax=nmax, regole=regole,
                                    profilo_istruzioni=profilo_istruzioni(profilo),
                                    schema=SCHEMA, testo=testo)
    else:
        # PRIMA FASE: scheletro (titolo, testi, scaletta dei moduli). Richiesta
        # piccola: anche le rotte con tetto di token basso la completano.
        # NB: `obiettivo` e `accessibilita` vanno passati esplicitamente: il
        # prompt li contiene e una dimenticanza qui faceva fallire TUTTA la
        # fase 1 con KeyError, poi mascherata dal fallback (lezione senza
        # moduli e senza quiz invece di un errore chiaro).
        prompt = PROMPT_SCHELETRO.format(nmin=nmin, nmax=nmax, regole=regole,
                                         profilo_istruzioni=profilo_istruzioni(profilo),
                                         obiettivo=(profilo or {}).get("obiettivo", "auto"),
                                         schema=SCHEMA_SCHELETRO, testo=testo)
    struct, modello = _llm_json(
        primo_contenuto if primo_contenuto is not None else prompt, models)
    struct.setdefault("moduli", [])
    if not struct.get("titolo"):
        struct["titolo"] = ext["title"]
    _check_struct(struct)
    nm = len(struct.get("moduli", []))
    if nm < nmin:
        try:
            struct = _complete_modules(testo, struct, nmin, profilo, models)
            nm = len(struct.get("moduli", []))
        except Exception as e:  # noqa: BLE001
            raise LLMIndisponibile(
                f"completamento moduli non riuscito: {type(e).__name__}: {str(e)[:160]}") from e
    # L'autorità è il range del PROFILO richiesto: il minimo globale
    # (config num_moduli_min) vale per il profilo standard ma NON deve
    # scartare una risposta conforme a "breve" (3-4 moduli) o "approfondita".
    if not _accetta_moduli(nm, nmin, nmax):
        raise RuntimeError(f"struttura scartata: {nm} moduli (ne servono {nmin}-{nmax})")
    print(f"  struttura da {modello}: {nm} moduli", flush=True)
    if LLM_MODO != "unica":
        # SECONDA FASE: attività di verifica, un modulo per chiamata (in parallelo)
        _llm_attivita_moduli(struct, testo, regole, profilo, models)
        _check_struct(struct)
    if key:
        _llm_cache_put(key, struct)
    return struct, "llm"


def _norm_opts(raw, maxn=4):
    """Opzioni LLM pulite: distinte (case-insensitive), max `maxn`,
    con esattamente una corretta (la prima) e almeno una. Conserva le
    chiavi extra (feedback/conseguenza) presenti nell'input."""
    seen = set()
    out = []
    for o in raw:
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
    # BUG: `out[:maxn` eliminava la risposta corretta quando l'LLM la metteva
    # oltre la 4a posizione: il quiz risultava con 4 opzioni TUTTE sbagliate,
    # irrisolvibile, e la build lo pubblicava lo stesso (validate_lesson è
    # solo un avviso). Ora la troncatura scarta sempre le DISTRATTRICI, e se
    # non ne basta aggiunge un riempimento plausibile, così la risposta
    # corretta resta sempre presente.
    if len(out) > maxn:
        tenute = [first_correct]
        tenute += [o for o in out if o is not first_correct][:maxn - 1]
        out = tenute
    if len(out) < 2:
        # una sola opzione: nessuna scelta possibile, quiz inutilizzabile
        filler = {"testo": "Nessuna delle precedenti.", "corretta": False,
                  "feedback": "Rileggi il modulo e prova di nuovo."}
        if out and out[0]["corretta"]:
            out.append(filler)
    return out


def _check_struct(struct):
    """Valida e normalizza la struttura LLM (quiz, abbinamenti, vf, sequenze)."""
    mods = struct.get("moduli")
    if not isinstance(mods, list) or not mods:
        raise ValueError("risposta senza moduli")
    for m in mods:
        if not isinstance(m, dict) or not m.get("titolo"):
            raise ValueError("modulo malformato (non è un oggetto con titolo)")
    for m in mods:
        q = m.get("quiz")
        if isinstance(q, dict) and q.get("domanda"):
            opts = _norm_opts(q.get("opzioni") if isinstance(q.get("opzioni"), list) else [])
            if len(opts) >= 2:
                m["quiz"] = {"domanda": str(q["domanda"]), "opzioni": opts,
                             "ok": str(q.get("ok") or ""), "ko": str(q.get("ko") or "")}
            else:
                m["quiz"] = None
        else:
            m["quiz"] = None
        ab = m.get("abbinamenti")
        if ab is not None and not isinstance(ab, list):
            m["abbinamenti"] = []
        if isinstance(m.get("abbinamenti"), list):
            m["abbinamenti"] = [a for a in m["abbinamenti"] if isinstance(a, dict)]
        # vero/falso: max 3 affermazioni ben formate
        vf = m.get("vero_falso")
        if not isinstance(vf, list):
            vf = []
        good = []
        for v in vf:
            if (isinstance(v, dict) and v.get("affermazione")
                    and isinstance(v.get("vero"), bool)):
                good.append({"affermazione": str(v["affermazione"]),
                             "vero": v["vero"],
                             "spiegazione": str(v.get("spiegazione") or "")})
        m["vero_falso"] = good[:3]
        # sequenza: almeno 3 passi
        seq = m.get("sequenza")
        if isinstance(seq, dict) and isinstance(seq.get("passi"), list):
            passi = [str(p).strip() for p in seq["passi"] if str(p).strip()]
            if len(passi) >= 3:
                m["sequenza"] = {"istruzione": str(seq.get("istruzione") or ""),
                                 "passi": passi[:6]}
            else:
                m["sequenza"] = None
        else:
            m["sequenza"] = None
        # compila: frasi con ___ + risposta + distrattori (mai la risposta negli aiuti)
        cp = m.get("compila")
        good_cp = []
        if isinstance(cp, list):
            for c in cp:
                if (isinstance(c, dict) and c.get("frase") and "___" in str(c["frase"])
                        and c.get("risposta")):
                    risp = str(c["risposta"]).strip()
                    aiuti = [str(a).strip() for a in (c.get("aiuto") or [])
                             if str(a).strip() and str(a).strip() != risp]
                    good_cp.append({"frase": str(c["frase"]), "risposta": risp,
                                    "aiuto": aiuti[:3]})
        m["compila"] = good_cp[:3]
        # scenari: 1 scenario, 2-3 opzioni, almeno una corretta
        sc = m.get("scenari")
        m["scenari"] = None
        if isinstance(sc, list) and sc and isinstance(sc[0], dict):
            s0 = sc[0]
            raw_opts = s0.get("opzioni") if isinstance(s0.get("opzioni"), list) else []
            opts = _norm_opts(raw_opts)
            for o in opts:
                o.setdefault("conseguenza", "")
            if s0.get("situazione") and len(opts) >= 2:
                m["scenari"] = {"situazione": str(s0["situazione"]), "opzioni": opts[:3],
                                "conclusione": str(s0.get("conclusione") or "")}
        # flashcards: termini chiave con definizioni distinte (studio + verifica)
        fc = m.get("flashcards")
        good_fc = []
        if isinstance(fc, list):
            for f0 in fc:
                if isinstance(f0, dict) and f0.get("termine") and f0.get("definizione"):
                    good_fc.append({"termine": str(f0["termine"]),
                                    "definizione": str(f0["definizione"])})
        m["flashcards"] = good_fc[:3]
        # classificazione: 2-3 categorie, elementi brevi con categoria esistente
        cl = m.get("classificazione")
        m["classificazione"] = None
        if isinstance(cl, dict):
            cats_raw = cl.get("categorie") if isinstance(cl.get("categorie"), list) else []
            cats = [str(x).strip()[:40] for x in cats_raw
                    if str(x).strip()][:3]
            items_raw = cl.get("elementi") if isinstance(cl.get("elementi"), list) else []
            items = []
            for it in items_raw:
                if not isinstance(it, dict):
                    continue
                t = str(it.get("testo") or "").strip()[:60]
                cat = str(it.get("categoria") or "").strip()
                if not t or cat not in cats:
                    continue
                items.append({"testo": t, "categoria": cat})
            # ogni categoria deve avere almeno un elemento, altrimenti è inutile
            if len(cats) >= 2 and len(items) >= 4 and \
                    all(any(i["categoria"] == c for i in items) for c in cats):
                m["classificazione"] = {"istruzione": str(cl.get("istruzione") or
                                        "Assegna ogni elemento alla categoria giusta."),
                                        "categorie": cats, "elementi": items[:6]}
        # errori: brano + correzione; "errore" (parte esatta sbagliata) viene
        # propagato come "sbagliato" per la verifica del punto esatto nel player
        er = m.get("errori")
        good_er = []
        if isinstance(er, list):
            for e0 in er:
                if isinstance(e0, dict) and e0.get("brano") and e0.get("correzione"):
                    wrong = str(e0.get("errore") or "").strip()
                    if wrong:
                        bw = set(w.lower().strip(".,;:!?»«()")
                                 for w in wrong.split() if len(w) > 2)
                        brw = set(w.lower().strip(".,;:!?»«()")
                                  for w in str(e0["brano"]).split())
                        if not bw or not bw.issubset(brw):
                            wrong = ""   # "errore" non coerente col brano: ignoralo
                    good_er.append({"brano": str(e0["brano"]),
                                    "sbagliato": wrong,
                                    "correzione": str(e0["correzione"]),
                                    "spiegazione": str(e0.get("spiegazione") or "")})
        m["errori"] = good_er[:2]
        # workbook: risposta libera breve. Le `chiavi` (parole che devono
        # comparire nella risposta) sono il cuore della verifica: senza di
        # esse l'esercizio sarebbe segnato sempre sbagliato, perché l'alunno
        # non può sapere la formulazione esatta attesa. Se l'LLM non le dà
        # (o le dà inutili) si ricavano dalle parole piene della risposta.
        wb = m.get("workbook")
        good_wb = []
        if isinstance(wb, list):
            for w0 in wb:
                if not isinstance(w0, dict) or not w0.get("domanda") or not w0.get("risposta"):
                    continue
                risp = " ".join(str(w0["risposta"]).split())[:200]
                if not risp:
                    continue
                parole_risposta = risp.split()
                # una chiave utile e' una parola o una coppia: se e' lunga
                # quanto tutta la risposta, servirebbe copiare il testo esatto
                limite = max(1, len(parole_risposta) // 2)
                chiavi = []
                for k in (w0.get("chiavi") or []):
                    k = " ".join(str(k).split()).lower()
                    if k and len(k.split()) <= limite and k not in chiavi:
                        chiavi.append(k)
                if not chiavi:
                    parole = [p.lower() for p in parole_risposta if len(p) > 3]
                    # se la risposta e' una sola parola, basta quella
                    chiavi = (parole or [p.lower() for p in parole_risposta])[:2]
                if not chiavi:
                    continue
                good_wb.append({"domanda": str(w0["domanda"])[:220],
                                "risposta": risp,
                                "chiavi": chiavi,
                                "spiegazione": str(w0.get("spiegazione") or ""),
                                "aiuto": str(w0.get("aiuto") or "")})
        m["workbook"] = good_wb[:4]


def _flatten(ext, limit=None):
    limit = FLATTEN_LIMIT if limit is None else limit
    out = [f'TITOLO: {ext["title"]}']
    for s in ext["sections"]:
        if s["heading"]:
            out.append(f'\n## {s["heading"]}')
        out.extend(s["paras"])
    txt = "\n".join(out)
    if len(txt) > limit:
        # Testa + coda (non solo testa): intro e conclusione restano visibili
        head = int(limit * 0.67)
        tail = limit - head
        txt = (txt[:head] + "\n\n[...omissis: parte centrale tagliata per limite contesto...]\n\n"
               + txt[len(txt) - tail:])
        print(f"  [!] materiale lungo: l'LLM vede testa+coda ({limit} caratteri). "
              "Valuta di spezzare il documento in piu' lezioni.", flush=True)
        return txt
    return txt


# ---------------------------------------------------------------- cache LLM
# La strutturazione dei contenuti dipende dal testo di partenza e dal modello:
# se la fonte non è cambiata (stesso hash), riusare l'ultima struttura buona
# salva una chiamata LLM di minuti. Disattivabile con --no-cache.
LLM_CACHE_DIR = BASE / ".llm_cache"
LLM_CACHE_MAX = 200        # oltre questo numero di voci si eliminano le più vecchie
# I worker delle attività scrivono la cache in parallelo: senza lock due prune
# contemporanei potevano contare/scegliere gli stessi file o cancellare una
# voce appena scritta da un altro modulo.
LLM_CACHE_LOCK = threading.RLock()


def _llm_cache_key(ext, profilo=None):
    """Chiave: hash del testo appiattito + parametri che influenzano il prompt
    (modello, URL del router, numero moduli, limite contesto, profilo)."""
    txt = _flatten(ext)
    p = profilo if isinstance(profilo, dict) else {}
    payload = "\x1f".join([
        txt, LLM_URL, str(LLM_MODEL or ""),
        str(MIN_MODULI), str(MAX_MODULI), str(FLATTEN_LIMIT),
        str(p.get("durata", "")), str(p.get("livello", "")), str(p.get("obiettivo", "")),
        str(p.get("accessibilita", "")),
        CACHE_VERSION,
    ])
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _llm_cache_key_attivita(modulo, profilo, modelli):
    """Chiave della cache delle attività di UN singolo modulo.

    Senza questo, la cache delle attività esisteva solo a fine processo: se un
    modulo su sette falliva, al retry venivano rifatte tutte e sette le
    chiamate. Con la cache per-modulo i quattro moduli riusciti sopravvivono.
    """
    payload = "\x1f".join([
        json.dumps({k: modulo.get(k) for k in
                    ("titolo", "testo", "punti", "keywords")},
                   ensure_ascii=False, sort_keys=True),
        json.dumps(list(modelli or []), ensure_ascii=False),
        str((profilo or {}).get("durata", "")), str((profilo or {}).get("livello", "")),
        str((profilo or {}).get("obiettivo", "")),
        str((profilo or {}).get("accessibilita", "")),
        CACHE_VERSION + "|att",
    ])
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _llm_cache_get_raw(key):
    try:
        with LLM_CACHE_LOCK:
            return json.loads((LLM_CACHE_DIR / f"{key}.json").read_text(encoding="utf-8"))
    except Exception:
        return None


def _llm_cache_put_raw(key, data):
    try:
        with LLM_CACHE_LOCK:
            LLM_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            write_text_atomic(LLM_CACHE_DIR / f"{key}.json",
                              json.dumps(data, ensure_ascii=False))
            _llm_cache_prune()
        return True
    except Exception:
        return False


def _llm_cache_get(key):
    data = _llm_cache_get_raw(key)
    return data.get("struct") if isinstance(data, dict) else None


def _llm_cache_put(key, struct):
    return _llm_cache_put_raw(key, {"struct": struct})


def _llm_cache_prune():
    """Autolimite: oltre LLM_CACHE_MAX voci, elimina le più vecchie per mtime.

    Prima faceva `sorted(glob(...), key=stat)` a OGNI scrittura in cache, quindi
    una build da 7 moduli (7+ put) pagava 7 volte un sort con una stat() per
    file: 32 ms misurati con 400 file, tutto per scoprire quasi sempre che la
    cache era ancora sotto il limite. Ora conta prima con os.scandir (molto
    piu' economico di glob + stat) e solo se il limite e' superato fa il sort
    e cancella. Stesso risultato, costo nullo nel caso normale.
    """
    try:
        with LLM_CACHE_LOCK:
            try:
                n = sum(1 for e in os.scandir(LLM_CACHE_DIR)
                        if e.name.endswith(".json") and e.is_file())
            except (OSError, FileNotFoundError):
                return
            if n <= LLM_CACHE_MAX:
                return
            files = sorted(LLM_CACHE_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime)
            for p in files[:max(0, len(files) - LLM_CACHE_MAX)]:
                try:
                    p.unlink()
                except OSError:
                    pass
    except Exception:
        pass


# ================================================================== 3. slide
ICONS = {
    "open": "🚀",
    "mod": ["📘", "🧭", "🔬", "💡", "🗺️", "⚙️", "🎯"],
    "quiz": "❓",
    "vf": "⚖️",
    "seq": "🔢",
    "match": "🧩",
    "compila": "✏️",
    "workbook": "📝",
    "scenario": "🎬",
    "flash": "🃏",
    "errore": "🔍",
    "gloss": "📖",
    "exam": "🎓",
    "classifica": "🗂️",
    "end": "🏁",
}


def build_final_exam(moduli, max_q=5):
    """Esame finale: un quiz per modulo (round-robin), max `max_q` domande.

    Preferisce `quiz_esame` (domande di sintesi dedicate, generate in fase 2);
    in mancanza usa `quiz_2`; solo come ultima risorsa riusa `quiz`, che è la
    stessa domanda già posta nel modulo: prima questo era l'unico percorso,
    cioè metà del punteggio della lezione era la stessa domanda due volte e
    l'esame non misurava nulla di nuovo (lo studente aveva la risposta in
    memoria di lavoro).
    """
    out = []
    for i, m in enumerate(moduli):
        for chiave in ("quiz_esame", "quiz_2", "quiz"):
            q = m.get(chiave)
            if not (isinstance(q, dict) and q.get("domanda")
                    and isinstance(q.get("opzioni"), list)):
                continue
            opts = _norm_opts(q["opzioni"], maxn=4)
            if len(opts) < 2:
                continue
            out.append({"modulo": m.get("titolo") or f"Modulo {i + 1}",
                        "domanda": str(q["domanda"]),
                        "opzioni": [{"t": str(o["testo"])[:300],
                                     "ok": bool(o.get("corretta")),
                                     "fb": str(o.get("feedback") or "")} for o in opts],
                        "ok": str(q.get("ok") or "Esatto!"),
                        "ko": str(q.get("ko") or "Rileggi il modulo e riprova."),
                        "ripresa": chiave == "quiz"})
            break
        if len(out) >= max_q:
            break
    return out


BLOOM_VALIDI = ("conoscenza", "comprensione", "applicazione", "analisi")
BLOOM_LABEL = {"conoscenza": "Conoscenza", "comprensione": "Comprensione",
               "applicazione": "Applicazione", "analisi": "Analisi"}

# Quale attività favorisce quale livello Bloom. Le rotazioni sotto servono a
# SCEGLIERE le slide; questa mappa arriva anche al prompt, così il modello
# genera attività adatte all'obiettivo del singolo modulo e non sempre lo
# stesso mix di quattro tipi.
_ATTIVITA_PER_BLOOM = {
    "conoscenza": "ricordare e riconoscere: vero/falso, compila il vuoto, flashcards.",
    "comprensione": "spiegare e collegare: vero/falso, sequenza, scenario, workbook.",
    "applicazione": "usare una regola o una procedura: scenario, sequenza, workbook, compila.",
    "analisi": "distinguere e valutare: trova l'errore, classificazione, workbook.",
}


def _bloom_valido(v):
    """Normalizza un livello Bloom dichiarato dall'LLM, o None."""
    s = str(v or "").strip().lower()
    return s if s in BLOOM_VALIDI else None


def bloom_rubric_text(profilo, stats):
    """Riga di rubrica Bloom per il report docente: obiettivo vs attività prodotte."""
    if not isinstance(profilo, dict):
        return ""
    ob = profilo.get("obiettivo", "?")
    # conteggio dei livelli Bloom dichiarati per modulo: prima la scelta
    # dell'LLM andava e non tornava, e il report non poteva dire quale modulo
    # era a Conoscenza e quale ad Analisi
    per_modulo = stats.get("bloom_per_modulo") or {}
    if per_modulo:
        from collections import Counter
        dist = ", ".join(f"{BLOOM_LABEL.get(k, k)} {v}"
                         for k, v in sorted(Counter(per_modulo.values()).items(),
                                            key=lambda kv: BLOOM_VALIDI.index(kv[0])
                                            if kv[0] in BLOOM_VALIDI else 9))
        return (f"Rubrica Bloom — obiettivo «{ob}». Livelli per modulo: {dist}. "
                f"Attività: quiz {stats.get('quiz', 0)}, "
                f"V/F {stats.get('vf', 0)}, sequenze {stats.get('seq', 0)}, "
                f"compila {stats.get('compila', 0)}, scenari {stats.get('scenario', 0)}, "
                f"errori {stats.get('errore', 0)}, "
                f"classifica {stats.get('classifica', 0)}, "
                f"flashcards {stats.get('flashcards', 0)}, "
                f"glossario {stats.get('glossario', 0)} termini, "
                f"abbinamenti {stats.get('matching', 0)}. "
                f"Profilo: {profilo.get('durata', '?')}/{profilo.get('livello', '?')}/{ob}.")
    return (f"Rubrica Bloom — obiettivo «{ob}»: quiz {stats.get('quiz', 0)}, "
            f"V/F {stats.get('vf', 0)}, sequenze {stats.get('seq', 0)}, "
            f"compila {stats.get('compila', 0)}, scenari {stats.get('scenario', 0)}, "
            f"errori {stats.get('errore', 0)}, flashcards {stats.get('flashcards', 0)}, "
            f"glossario {stats.get('glossario', 0)} termini, "
            f"abbinamenti {stats.get('matching', 0)}. "
            f"Profilo: {profilo.get('durata', '?')}/{profilo.get('livello', '?')}/{ob}.")

# Rotazione: ogni modulo ha SEMPRE il quiz, più 2 attività prese a giro
# da queste, così i tipi si alternano da un modulo all'altro.
# La classifica (trascina nella categoria) entra nella rotazione dalle slide
# successive: compare circa ogni 4 moduli (es. al 5°), così il tipo resta una
# sorpresa e non affolla i primi moduli.
EXTRA_ROTATION_CLASS = ["vf", "compila", "seq", "classifica", "errore", "scenario",
                         "flashcards", "workbook"]

# Priorità di profondità: quando un modulo ha PIÙ attività di quante ne
# mostriamo, si tiene la più profonda (analisi > applicazione > comprensione >
# conoscenza). Prima la rotazione ciclica poteva assegnare `seq` a un modulo
# senza sequenze (sprecando un intero turno) e, con 8+ moduli, finiva sempre
# sulle stesse due voci.
# `match` NON e' qui: e' l'unico tipo senza slide propria (vive solo nel
# riepilogo finale), quindi metterlo in rotazione consumava un turno che
# poi non produceva nulla.
EXTRA_PRIORITY = ["classifica", "errore", "scenario", "seq",
                  "workbook", "compila", "vf", "flashcards"]

# Rotazioni per obiettivo Bloom: l'obiettivo scelto dal docente cambia
# DAVVERO il tipo di attività, non solo il testo del prompt. Vale per
# l'obiettivo della lezione E per il livello Bloom dichiarato da ogni
# modulo (vedi `_extra_keys`). "auto" mantiene la rotazione ampia, con
# garanzia di copertura.
ROT_PER_BLOOM = {
    "conoscenza":   ["vf", "compila", "flashcards", "workbook", "seq"],
    "comprensione": ["vf", "flashcards", "workbook", "scenario", "seq"],
    "applicazione": ["scenario", "seq", "errore", "workbook", "compila", "vf"],
    "analisi":      ["errore", "classifica", "workbook", "seq", "scenario"],
    "auto":         EXTRA_ROTATION_CLASS,
}

# Quante attività extra mostrare per modulo (oltre al quiz e all'esame)
EXTRA_MAX = 2


def _extra_max(profilo):
    """Quante attività extra per modulo: nel profilo BES/DSA una sola.

    Con 2 attività per modulo il carico cognitivo raddoppia per uno studente
    che proprio non lo regge: il profilo BES riduce il volume, non solo il
    linguaggio.
    """
    return 1 if (profilo or {}).get("accessibilita") == "bes" else EXTRA_MAX


def _max_opzioni(profilo):
    """Numero massimo di opzioni: 3 in BES/DSA (era sempre 4)."""
    return 3 if (profilo or {}).get("accessibilita") == "bes" else 4


def _taglia_opzioni(opts, maxn):
    """Riduce le opzioni a `maxn` SENZA perdere quella corretta.

    Una troncatura cieca (`opts[:3]`) produceva quiz irrisolvibili quando la
    corretta era oltre il limite: lo studente vedeva solo distrattori.
    """
    if len(opts) <= maxn:
        return opts
    giusta = next((o for o in opts if o.get("ok")), None)
    altre = [o for o in opts if o is not giusta]
    if giusta is None:
        return opts[:maxn]
    return [giusta] + altre[:maxn - 1]


# La rotazione ragiona in TIPI di attività; i campi del modulo hanno nomi
# diversi. Senza questa mappa `_modulo_ha(m, "vf")` guardava `m["vf"]` (che non
# esiste) e la rotazione scartava SEMPRE le attività che invece c'erano.
CAMPO_DI = {"vf": "vero_falso", "scenario": "scenari", "match": "abbinamenti",
            "errore": "errori", "classifica": "classificazione",
            # "seq" mancava: la rotazione guardava `m["seq"]`, campo che non
            # esiste, e le sequenze non venivano MAI scelte (rilevato dai test)
            "seq": "sequenza"}


def _modulo_ha(modulo, tipo):
    """True se l'LLM ha prodotto qualcosa di UTILIZZABILE per quel tipo.

    Le soglie replicano esattamente i gate di `_check_struct` e di
    `build_slides`: se sono più permissive, la rotazione assegnerebbe un turno
    a un'attività che poi il costruttore scarterebbe (è esattamente ciò che
    faceva la rotazione cieca: `seq` a un modulo senza sequenze).
    """
    chiave = CAMPO_DI.get(tipo, tipo)
    v = modulo.get(chiave)
    if chiave in ("flashcards",):
        # build_slides pretende almeno 2 carte: con 1 sola il modulo passava
        # il gate e non produceva nessuna slide (turno sprecato)
        return isinstance(v, list) and len(v) >= 2
    if chiave in ("abbinamenti",):
        return isinstance(v, list) and len(v) >= 2
    if chiave in ("vero_falso",):
        # build_slides richiede >= 2 affermazioni
        return isinstance(v, list) and len(v) >= 2
    if chiave in ("compila",):
        return isinstance(v, list) and len(v) >= 2
    if chiave in ("workbook",):
        # build_slides richiede >= 2 domande con risposta
        return isinstance(v, list) and len(v) >= 2 and all(
            isinstance(x, dict) and x.get("risposta") and x.get("chiavi")
            for x in v)
    if chiave in ("sequenza",):
        # _check_struct richiede >= 3 passi
        return isinstance(v, dict) and len(v.get("passi") or []) >= 3
    if chiave == "errori":
        return isinstance(v, list) and len(v) >= 1
    if chiave == "scenari":
        # _check_struct tiene il PRIMO scenario e lo lascia come dizionario:
        # guardando solo `isinstance(list)` il tipo non entrava MAI nella
        # rotazione e "Cosa faresti?" non compariva in nessuna lezione,
        # nonostante il player sappia disegnarlo e il contatore lo dichiarasse
        if isinstance(v, dict):
            return bool(v.get("situazione"))
        return isinstance(v, list) and len(v) >= 1
    if chiave in ("classificazione",):
        # chiave normalizzata `elementi`, >= 4 elementi su >= 2 categorie
        return isinstance(v, dict) and len(v.get("elementi") or []) >= 4
    return bool(v)


def _extra_keys(i, modulo=None, profilo=None, usati=()):
    """Le attività extra per il modulo i: rotazione per obiettivo Bloom, ma
    SENZA sprecare turni su attività che l'LLM non ha prodotto per quel modulo
    e SENZA ripetere sempre le stesse.

    Ordine di scelta:
      1. attività disponibili in questo modulo e ancora USATE ZERO volte nella
         lezione, nell'ordine della rotazione;
      2. se sono esaurite, le già usate (meglio ripetere che lasciare il
         modulo senza attività);
      3. se la rotazione non offre nulla, qualsiasi attività realmente
         prodotta, dalla più profonda.

    Senza il passo 1 la varietà non esiste: con 6 tipi in rotazione e 4 moduli
    da 2 attività, la finestra si chiude su sé stessa e finivano sempre
    "Trova l'errore" ovunque (misurato su una build reale). Con il passo 1, su
    una lezione in cui l'LLM ha prodotto 8 tipi diversi, ogni tipo compare una
    volta sola finché ce ne sono.

    La rotazione segue il livello Bloom che il modello ha dichiarato per
    QUEL modulo, non solo l'obiettivo generale della lezione: un modulo di
    Conoscenza non merita un'analisi crittica, e viceversa. Il modello può
    sbagliare il livello dichiarato: in quel caso il gate `disponibili` (che
    richiede che l'attività esista davvero nel modulo) impedisce comunque di
    proporre qualcosa che il materiale non contiene.
    """
    obiettivo = _bloom_valido((modulo or {}).get("bloom")) or \
        (profilo or {}).get("obiettivo") or "auto"
    rot = ROT_PER_BLOOM.get(obiettivo) or EXTRA_ROTATION_CLASS
    maxn = _extra_max(profilo)
    if modulo is None:
        return [rot[(i * maxn + k) % len(rot)] for k in range(maxn)]
    # ciclo intero dalla posizione del modulo: la varietà viene dalla rotazione
    ordine = [rot[(i * maxn + k) % len(rot)] for k in range(len(rot))]
    for k in EXTRA_PRIORITY:            # poi le altre, se la rotazione è corta
        if k not in ordine:
            ordine.append(k)
    disp = [k for k in ordine if _modulo_ha(modulo, k)]
    if not disp:
        return []
    gia = set(usati)
    nuove = [k for k in disp if k not in gia]
    vecchie = [k for k in disp if k in gia]
    return (nuove + vecchie)[:maxn]


def _inserisci_immagine(slides, ext):
    """Incorpora la foto del materiale nella prima slide di contenuto.

    La foto viaggia in data-URI dentro lesson-data.js: funziona identica
    nella cartella e nel FILE HTML singolo, senza file esterni da portare
    dietro. Oltre 10 MB si salta (il file esploderebbe) e il motivo resta
    nel log."""
    meta = (ext or {}).get("image") or {}
    path = Path(meta.get("path") or "")
    if not slides or not path.is_file():
        return
    dati = path.read_bytes()
    if len(dati) > 10 * 1024 * 1024:
        print(f"  \u26a0 {path.name}: immagine oltre 10 MB, non la incorporo nella lezione",
              flush=True)
        return
    mime = meta.get("mime") or IMAGE_MIME.get(path.suffix.lower(), "image/png")
    nome = path.stem.replace("_", " ").replace("-", " ").strip() or path.name
    blocco = {"img": {"src": "data:" + mime + ";base64," + base64.b64encode(dati).decode("ascii"),
                      "cap": f"Immagine fornita dal docente: {nome}"}}
    bersaglio = next((s for s in slides if (s.get("title") or "").startswith("Modulo 1")),
                     slides[1] if len(slides) > 1 else slides[0])
    blocchi = bersaglio.setdefault("blocks", [])
    pos = next((i + 1 for i, b in enumerate(blocchi) if b.get("h1")), len(blocchi))
    blocchi.insert(pos, blocco)


def build_slides(struct, profilo=None):
    """Costruisce le slide CON la narrazione dentro.
    Ogni slide = un passaggio del percorso; la narrazione resta come testo."""
    slides = []
    moduli = struct.get("moduli", [])
    # il profilo serve a scegliere le attività: senza, `build_slides` non poteva
    # sapere quale obiettivo Bloom aveva scelto il docente
    profilo = profilo or struct.get("_profilo") or {}

    def add(title, blocks, narration, icon=None):
        s = {"title": title, "blocks": blocks, "narration": narration}
        if icon:
            s["icon"] = icon
        slides.append(s)
        return len(slides) - 1

    # apertura
    blocks = [{"h1": struct["titolo"]}]
    if struct.get("sottotitolo"):
        blocks.append({"p": struct["sottotitolo"]})
    if moduli:
        blocks.append({"list": [f'Modulo {i + 1}: {m["titolo"]}' for i, m in enumerate(moduli)]})
    add("Apertura", blocks,
        struct.get("intro") or f"Benvenuti. In questo percorso esploreremo {struct['titolo']}.",
        ICONS["open"])

    # moduli: contenuto + attività come passaggi separati e narrati
    usati_extra = set()   # tipi di attività già comparsi, per variare
    for i, m in enumerate(moduli):
        tit = (m.get("titolo") or f"Modulo {i + 1}")[:120]
        narr = (m.get("narrazione") or "").strip()
        if not narr and m.get("testo"):
            narr = m["testo"][:300]
        blocks = [{"callout": f"Modulo {i + 1} di {len(moduli)}"},
                  {"h1": tit},
                  {"p": m.get("testo") or ""}]
        if m.get("punti"):
            blocks.append({"list": [p for p in m["punti"] if p]})
        if m.get("keywords"):
            kws = [str(k).strip().strip(",;.") for k in m["keywords"][:4] if str(k).strip()]
            if kws:
                blocks.append({"callout": "🔑 Parole chiave: " + " • ".join(kws)})
        # livello Bloom dichiarato per questo modulo: visibile al docente nel
        # titolo e nel report, e resta valido anche se l'LLM lo omette
        liv = _bloom_valido(m.get("bloom"))
        if liv:
            blocks[0] = {"callout": f"Modulo {i + 1} di {len(moduli)} · {BLOOM_LABEL[liv]}"}
        add(f"Modulo {i + 1} – {tit}", blocks,
            narr or f"Parliamo di {tit}.", ICONS["mod"][i % len(ICONS["mod"])])
        slide_modulo = len(slides) - 1   # serve a "Rileggi il modulo"

        # ---- quiz: sempre presente (una per modulo)
        q = m.get("quiz")
        if q and q.get("domanda") and q.get("opzioni"):
            opts = []
            for o in q["opzioni"]:
                if not isinstance(o, dict) or not o.get("testo"):
                    continue
                opts.append({"t": o["testo"], "ok": bool(o.get("corretta")),
                             "fb": o.get("feedback") or ""})
            if len(opts) >= 2:
                qn = (m.get("quiz_narrazione")
                      or f"Ora verifica le tue conoscenze sul modulo {i + 1}.")
                add(f"Quiz modulo {i + 1}",
                    [{"callout": f"Quiz {i + 1}"},
                     {"quiz": {"q": q["domanda"],
                               "opts": _taglia_opzioni(opts, _max_opzioni(profilo)),
                               "ok": q.get("ok") or "Esatto!",
                               "ko": q.get("ko") or "Rileggi il modulo e riprova.",
                               # il pulsante "Rileggi il modulo" torna qui, non
                               # alla slide precedente (dall'esame finiva sul
                               # glossario)
                               "modulo_slide": slide_modulo}}],
                    qn, ICONS["quiz"])

        # ---- attività extra: solo ciò che l'LLM ha davvero prodotto per questo
        # modulo, privilegiando i tipi ancora non usati nella lezione
        extras = _extra_keys(i, modulo=m, profilo=profilo, usati=usati_extra)
        usati_extra.update(extras)

        if "vf" in extras:
            vf = m.get("vero_falso") or []
            if len(vf) >= 2:
                items = [{"t": v["affermazione"], "ok": v["vero"],
                          "fb": v.get("spiegazione") or ""} for v in vf[:3]]
                add(f"Vero o falso — modulo {i + 1}",
                    [{"callout": "Vero o falso"},
                     {"vf": items}],
                    "Ora un gioco rapido: giudica se queste affermazioni sono vere o false.",
                    ICONS["vf"])

        if "compila" in extras:
            cp = m.get("compila") or []
            if len(cp) >= 2:
                items = [{"frase": c["frase"], "risposta": c["risposta"],
                          "aiuto": c.get("aiuto") or [""]} for c in cp[:3]]
                add(f"Compila il vuoto — modulo {i + 1}",
                    [{"callout": "Compila il vuoto"},
                     {"compila": items}],
                    "Completa le frasi: clicca il vuoto e scegli la parola giusta tra le opzioni.",
                    ICONS["compila"])

        if "workbook" in extras:
            wb = m.get("workbook") or []
            if len(wb) >= 2:
                items = [{"q": w["domanda"], "r": w["risposta"],
                          "k": w.get("chiavi") or [],
                          "sp": w.get("spiegazione") or "",
                          "ai": w.get("aiuto") or ""} for w in wb[:4]]
                add(f"Quaderno — modulo {i + 1}",
                    [{"callout": "Quaderno di esercizi"},
                     {"workbook": items}],
                    "Ora rispondi per iscritto: scrivi la risposta a ogni domanda.",
                    ICONS["workbook"])

        if "seq" in extras:
            seq = m.get("sequenza")
            if isinstance(seq, dict) and len(seq.get("passi", [])) >= 3:
                add(f"Metti in ordine — modulo {i + 1}",
                    [{"callout": "Sequenza"},
                     {"seq": {"instr": seq.get("istruzione")
                              or "Clicca i passaggi nell'ordine corretto.",
                              "passi": seq["passi"]}}],
                    "Rimetti in ordine i passaggi: cliccali nella sequenza corretta.",
                    ICONS["seq"])

        if "scenario" in extras:
            sc = m.get("scenari")
            if isinstance(sc, dict) and sc.get("situazione"):
                opts = [{"t": o["testo"], "ok": o["corretta"],
                         "fb": o.get("conseguenza") or ""} for o in sc["opzioni"]]
                add(f"Cosa faresti? — modulo {i + 1}",
                    [{"callout": "Scenario"},
                     {"scenario": {"situazione": sc["situazione"], "opts": opts,
                                   "conclusione": sc.get("conclusione") or ""}}],
                    "Mettiti alla prova con un caso concreto: scegli l'azione più corretta.",
                    ICONS["scenario"])

        if "flashcards" in extras:
            fc = m.get("flashcards") or []
            if len(fc) >= 2:
                cards = [{"t": c["termine"], "d": c["definizione"]} for c in fc[:4]]
                add(f"Flashcards — modulo {i + 1}",
                    [{"callout": "Flashcards"},
                     {"flashcards": {"instr": "Studia le carte: clicca per girarle, poi mettiti alla prova.",
                                     "cards": cards}}],
                    "Ecco le carte di studio: girale per memorizzare i concetti chiave, poi verifica te stesso.",
                    ICONS["flash"])

        if "errore" in extras:
            er = m.get("errori") or []
            if er:
                e0 = er[0]
                add(f"Trova l'errore — modulo {i + 1}",
                    [{"callout": "Trova l'errore"},
                     {"errore": {"brano": e0["brano"], "sbagliato": e0.get("sbagliato") or "",
                                 "correzione": e0["correzione"],
                                 "spiegazione": e0.get("spiegazione") or ""}}],
                    "Caccia all'errore: leggi il brano, individua la parte sbagliata e correggila.",
                    ICONS["errore"])

        if "classifica" in extras:
            cl = m.get("classificazione")
            if isinstance(cl, dict) and cl.get("categorie") and cl.get("elementi"):
                items = [{"t": e2["testo"], "cat": cl["categorie"].index(e2["categoria"])}
                         for e2 in cl["elementi"] if e2.get("categoria") in cl["categorie"]]
                if len(items) >= 4:
                    add(f"Trascina nella categoria — modulo {i + 1}",
                        [{"callout": "Trascina nella categoria"},
                         {"classifica": {"instr": cl.get("istruzione") or
                                         "Trascina ogni elemento nella categoria giusta.",
                                         "cats": cl["categorie"], "items": items}}],
                        "Ora ordina gli elementi: trascina o clicca ciascuno nella categoria giusta.",
                        ICONS["classifica"])

    # abbinamento riepilogo (una sola attività, presa da tutti i moduli):
    # ora 2 coppie per modulo e non 1, altrimenti il riepilogo pesava una
    # frazione minima del materiale della lezione
    pairs = []
    for m in moduli:
        n = 0
        for ab in m.get("abbinamenti", []):
            if ab.get("termine") and ab.get("definizione"):
                coppia = {"term": ab["termine"], "def": ab["definizione"]}
                if coppia not in pairs:
                    pairs.append(coppia)
                    n += 1
            if n >= 2:
                break
        if len(pairs) >= 8:
            break
    if len(pairs) >= 2:
        add("Mettiti alla prova: abbina",
            [{"callout": "Riepilogo"},
             {"match": {"instr": "Abbina ogni concetto alla definizione corretta.",
                        "pairs": pairs}}],
            "Mettiti alla prova: abbina ogni concetto alla definizione corretta.",
            ICONS["match"])

    # Il glossario riepilogativo e' stato eliminato: aggiungeva una slide
    # intera di sola consultazione, piu' un bottone nel menu che portava
    # li'. I termini chiave restano gia' nelle flashcard e nei quiz di
    # ogni modulo, quindi la lezione non perde contenuto utile.

    # indice di ogni modulo -> slide: serve all'esame finale per il pulsante
    # "Rileggi il modulo". Viveva dentro il blocco del glossario, che e' stato
    # rimosso: senza ricostruirlo qui l'esame finale crashing con NameError.
    mod_slide_idx = {}
    for si, s in enumerate(slides):
        for i in range(len(moduli)):
            if s["title"].startswith(f"Modulo {i + 1} –"):
                mod_slide_idx[i] = si

    # esame finale: domande dedicate di sintesi (non la copia dei quiz).
    # il tetto di 5 domande lasciava fuori gli ultimi moduli di una lezione
    # da 7-8 moduli: ora copre tutti i moduli, con un massimo per non
    # trasformare la fine del percorso in un interrogatorio.
    exam = build_final_exam(moduli, max_q=min(len(moduli), 8))
    for j, eq in enumerate(exam):
        # la soglia è calcolata sul totale REALE delle domande emesse e
        # mostrata al docente nel report; il player la ricalcola e la applica
        add(f"Esame finale {j + 1}/{len(exam)}",
            [{"callout": (f"Esame finale — domanda {j + 1} di {len(exam)}"
                          + (" (ripresa dal quiz del modulo)" if eq.get("ripresa")
                             else " (sintesi)"))},
             {"quiz": {"q": f"[{eq['modulo'][:50]}] {eq['domanda']}",
                       "opts": eq["opzioni"], "ok": eq["ok"], "ko": eq["ko"],
                       "exam": True, "ripresa": bool(eq.get("ripresa")),
                       "modulo_slide": mod_slide_idx.get(
                           next((k for k, mm in enumerate(moduli)
                                 if (mm.get("titolo") or "") == eq["modulo"]), -1), -1)
                       if mod_slide_idx else -1}}],
            f"Domanda {j + 1} dell'esame finale, dal modulo {eq['modulo'][:60]}.",
            ICONS["exam"])
    if exam:
        riprese = sum(1 for eq in exam if eq.get("ripresa"))
        if riprese:
            print(f"  ⚠ esame: {riprese}/{len(exam)} domande riprese dai quiz di modulo "
                  "(l'LLM non ha prodotto domande d'esame dedicate)")

    # conclusione
    add("Conclusione",
        [{"h1": "Complimenti!"},
         {"p": struct.get("outro") or "Hai completato il percorso."},
         {"quote": struct.get("citazione") or "La conoscenza cresce quando la verifichi.",
          "attr": struct["titolo"]}],
        struct.get("outro") or "Hai completato il percorso.",
        ICONS["end"])
    return slides


def sanitize_stem(stem):
    # rimuove caratteri non validi su Windows (CON, PRN, AUX, NUL, COM1-9, LPT1-9)
    s = re.sub(r"^[\d\s_\-\.]+", "", stem)
    s = re.sub(r"[^\w\s\-]", "", s, flags=re.UNICODE)
    s = re.sub(r"\s+", "_", s.strip())[:40].strip(" .")
    s = s or "Lezione"
    reserved = {"CON","PRN","AUX","NUL"} | {f"COM{i}" for i in range(1,10)} | {f"LPT{i}" for i in range(1,10)}
    if s.upper() in reserved:
        s = f"_{s}"
    return s


def _pid_alive(pid):
    """True se il processo esiste ancora.

    Su Windows NON si usa os.kill(pid, 0): lì os.kill chiama TerminateProcess
    per qualsiasi segnale diverso da CTRL_C/CTRL_BREAK, quindi "verificare se
    è vivo" ucciderebbe il processo. Si usa OpenProcess + GetExitCodeProcess,
    che è una syscall di sola lettura e costa microsecondi (tasklist, invece,
    costa 300-800 ms perché è WMI-backed: era un costo per ogni build).
    """
    try:
        pid = int(pid)
    except Exception:
        return False
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True          # esiste ma non è nostro
        except Exception:
            return False
    try:
        import ctypes
        SYNCHRONIZE, STILL_ACTIVE = 0x00100000, 259
        h = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not h:
            return False        # processo terminato (o non esiste)
        code = ctypes.c_ulong()
        try:
            ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == STILL_ACTIVE
    except Exception:
        return False


def _lock_info():
    """(pid, t) del lock, oppure (None, None) se il file è illeggibile.

    Un file vuoto o non parsabile NON lascia pid=None con lock considerato
    fresco: sarebbe un blocco di 30 minuti con nessun modo di sbloccarlo.
    """
    raw = LOCK.read_text(encoding="utf-8").strip()
    if not raw:
        return None, None
    try:
        info = json.loads(raw)
        if isinstance(info, dict):
            return info.get("pid"), info.get("t")
        if isinstance(info, int):
            return info, None
    except Exception:
        pass
    try:
        return int(raw), None
    except Exception:
        return None, None


def _lock_build():
    """Acquisisce il blocco atomico con O_EXCL. Ritorna True se acquisito."""
    # pulizia stale prima del tentativo atomico
    if LOCK.exists():
        try:
            pid, _t = _lock_info()
            mtime = LOCK.stat().st_mtime
            # file vuoto/illeggibile = stale: è il caso di un crash tra
            # os.open e os.write, che prima bloccava il sistema per 30 minuti
            unreadable = pid is None
            stale = unreadable or (time.time() - mtime > 30 * 60) \
                or (not unreadable and not _pid_alive(pid))
            if stale:
                try:
                    LOCK.unlink()
                except OSError:
                    pass
        except OSError:
            pass
        except Exception:
            pass
    payload = json.dumps({"pid": os.getpid(), "t": time.time()}).encode("utf-8")
    try:
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(LOCK), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        try:
            os.write(fd, payload)
        finally:
            os.close(fd)
        return True
    except FileExistsError:
        return False
    except OSError:
        # fallback: se O_EXCL non disponibile, prova write con check
        try:
            if not LOCK.exists():
                LOCK.write_text(payload.decode("utf-8"), encoding="utf-8")
                return True
        except OSError:
            pass
        return False


def _unlock_build():
    try:
        # cancella solo se siamo proprietari
        pid, _t = _lock_info()
        if pid == os.getpid():
            LOCK.unlink()
    except Exception:
        # file sparito o illeggibile: se è sparito non c'è nulla da fare. Non
        # si cancella alla cieca: il lock potrebbe essere di un altro processo.
        pass


def build_from_source(path, force=False, bozza=False, no_cache=False,
                    single=False, keep_folder=False, profilo=None):
    """Avvia la generazione (con blocco anti-concorrenza: una alla volta).
    `path` può essere un file (.docx/.pdf/.txt/.md/.html) oppure un URL
    (sito web o video YouTube). no_cache=True salta la cache LLM.
    single=True: resta UN SOLO file HTML completo e la cartella temporanea
    viene rimossa (keep_folder=True la conserva).
    profilo: dict {durata, livello, obiettivo} (validato)."""
    _check_no_bozza(bozza)
    if not _lock_build():
        print(f"  ⚠ Un'altra generazione è già in corso ({LOCK.name} presente): salto {path}.")
        return None, False
    try:
        return _build_con_progress(lambda: _build_impl(
            path, force=force, bozza=bozza, no_cache=no_cache,
            single=single, keep_folder=keep_folder, profilo=profilo))
    finally:
        try:
            from sources import set_transcription_progress
            set_transcription_progress(None)
        except Exception:
            pass
        _unlock_build()


def _merge_sources(estrazioni, fonti=()):
    """Unisce piu' estrazioni in UN solo materiale didattico.

    Il docente che incolla tre link vuole UNA lezione che li metta insieme,
    non tre lezioni: qui le sezioni di ogni fonte vengono accodate con
    l'intestazione della fonte, cosi' il LLM vede un unico documento e sa
    dire quale link sta usando per ogni modulo.
    """
    n = len(estrazioni)
    titoli, sections = [], []
    for i, ext in enumerate(estrazioni, 1):
        titolo = (ext.get("title") or "").strip() or f"Fonte {i}"
        titoli.append(titolo)
        gruppo = f"Fonte {i} — {titolo}" if n > 1 else titolo
        for j, sec in enumerate(ext.get("sections") or []):
            paras = list(sec.get("paras") or [])
            if not paras:
                continue
            # ogni sezione senza intestazione propria porta il nome del gruppo:
            # cosi' il LLM sa da quale link arriva, anche in mezzo al testo
            heading = sec.get("heading") or (gruppo if n > 1 else None)
            sections.append({"heading": heading, "paras": paras})
    titolo_lezione = (" — ".join(t[:60] for t in titoli) if n <= 2
                      else f"{titoli[0][:50]} — +{n - 1} altre fonti")
    unito = {"title": titolo_lezione, "sections": sections, "fonti": list(fonti)}
    img = next((e.get("image") for e in estrazioni if e.get("image")), None)
    if img:
        # senza questo passaggio, in una lezione multi-fonte la foto si
        # perderebbe: viene incorporata nella prima slide del modulo 1
        unito["image"] = img
    return unito


def build_from_sources(sources, force=False, bozza=False, no_cache=False,
                       single=False, keep_folder=False, profilo=None):
    """UNA lezione che unisce il contenuto di piu' fonti (link o file).

    Usata dalla sezione "genera da link" del pannello quando gli indirizzi
    sono piu' di uno: i materiali vengono letti uno alla volta (cosi' il
    log dice quale link sta leggendo) e poi uniti in un solo documento.
    """
    _check_no_bozza(bozza)
    sources = [str(s) for s in (sources or []) if str(s or "").strip()]
    if not sources:
        raise ValueError("Nessuna fonte da generare.")
    if not _lock_build():
        print(f"  ⚠ Un'altra generazione è già in corso ({LOCK.name} presente): "
              "salto la lezione multi-fonte.")
        return None, False
    try:
        return _build_sources_impl(sources, force=force, bozza=bozza, no_cache=no_cache,
                                   single=single, keep_folder=keep_folder, profilo=profilo)
    except Exception as e:  # noqa: BLE001
        _set_progress("errore", 100, f"{type(e).__name__}: {str(e)[:120]}")
        raise
    finally:
        try:
            from sources import set_transcription_progress
            set_transcription_progress(None)
        except Exception:
            pass
        _unlock_build()


def _build_sources_impl(sources, force=False, bozza=False, no_cache=False,
                        single=False, keep_folder=False, profilo=None):
    from sources import extract_source
    estrazioni = []
    for i, src in enumerate(sources, 1):
        display = src if is_url(src) else Path(src).name
        _set_progress("lettura materiale", 3, f"fonte {i}/{len(sources)}: {display}")
        print(f"\n[fonte {i}/{len(sources)}] {display}", flush=True)
        try:
            estrazioni.append(extract_source(src))
        except Exception as exc:  # noqa: BLE001
            # una fonte irraggiungibile non annulla le altre: la lezione
            # esce con i materiali che sono arrivati, e il motivo resta
            # nel log
            print(f"  ⚠ fonte {i} non utilizzabile ({str(exc)[:140]}): "
                  "la lezione continua con le altre", flush=True)
    if not estrazioni:
        raise ValueError("Nessuna delle fonti indicate è utilizzabile.")
    if len(estrazioni) < len(sources):
        print(f"  → lezione costruita su {len(estrazioni)}/{len(sources)} fonti.",
              flush=True)
    est = _merge_sources(estrazioni, fonti=sources)
    etichette = ", ".join((e.get("title") or "")[:48] for e in estrazioni)
    return _build_con_progress(lambda: _build_impl(
        None, force=force, bozza=bozza, no_cache=no_cache,
        single=single, keep_folder=keep_folder, profilo=profilo,
        ext=est, display=f"{len(estrazioni)} fonti ({etichette})"))


def _espandi_argomento(testo):
    """Espande la descrizione in testo di studio con UNA chiamata LLM.

    Il resto della pipeline lavora su materiali esistenti: senza questo
    passaggio il modello strutturerebbe le poche righe del docente cosi'
    come sono, invece di sviluppare l'argomento. Solleva LLMIndisponibile
    se il modello non risponde: nessuna lezione ridotta.
    """
    require_llm(timeout=15)
    prompt = (
        "Scrivi un breve testo di studio (600-900 parole) sull'argomento "
        "seguente, adatto a studenti: definizioni chiare, spiegazioni passo "
        "passo, esempi concreti ed eventuali passaggi chiave. Solo il testo "
        "continuo, niente titoli ne' markdown.\n\nARGOMENTO:\n" + testo)
    candidati = _llm_chain_candidates()
    models = resolve_llm_models(candidati)
    if not models:
        alt = _trova_modello_alternativo(escludi=set(candidati) | {"comboact"})
        if alt:
            models = [alt]
    if not models:
        models = candidati[:1]
    ultimo = None
    for model in models:
        if not model:
            continue
        meta = _llm_model_meta(model)
        payload = {"model": model, "temperature": 0.4,
                   "max_tokens": _llm_model_max_tokens(model, 3500, meta=meta),
                   "messages": [{"role": "user", "content": prompt}]}
        sforzo = _llm_reasoning_effort(model, meta=meta)
        if sforzo:
            payload["reasoning_effort"] = sforzo
        for tentativo in range(2):
            try:
                out = _llm_richiesta(payload, timeout=LLM_REQUEST_TIMEOUT)
                espanso = (_testo_espansione(out) or "").strip()
                if len(espanso) >= 300:
                    print(f"  argomento espanso in {len(espanso)} caratteri "
                          f"di materiale ({model})", flush=True)
                    return espanso
                ultimo = f"testo troppo corto ({len(espanso)} caratteri)"
                print(f"  espansione troppo corta su {model} ({len(espanso)} caratteri)", flush=True)
            except Exception as e:  # noqa: BLE001
                ultimo = e
                low = str(e).lower()
                print(f"  espansione argomento fallita su {model}: {str(e)[:100]}",
                      flush=True)
                if "reasoning_effort" in low and "reasoning_effort" in payload:
                    payload.pop("reasoning_effort", None)
                    continue
                if not any(k in low for k in ("timeout", "timed out", "empty", "vuot",
                                              "429", "502", "503", "504")):
                    break
            if tentativo == 0:
                _backoff_sleep(1, base=0.8, cap=2)
    raise LLMIndisponibile(
        f"espansione dell'argomento non riuscita con alcun modello: {str(ultimo)[:160]}")


def build_from_topic(topic, force=False, bozza=False, no_cache=False,
                     single=False, keep_folder=False, profilo=None):
    """Genera da una DESCRIZIONE di argomento, senza materiale di partenza.

    Il docente scrive cosa vuole (tema, livello, focus): il modello prima
    espande il briefing in testo di studio, poi la pipeline normale lo
    struttura in moduli e attivita'. Richiede un LLM funzionante: senza
    si blocca, senza generare bozze.
    """
    _check_no_bozza(bozza)
    testo = str(topic or "").strip()
    if len(testo) < 10:
        raise ValueError("Descrizione troppo breve (min 10 caratteri): "
                         "aggiungi argomento, livello o focus desiderato.")
    if len(testo) > 2000:
        print(f"  ⚠ descrizione lunga ({len(testo)} caratteri): "
              "uso i primi 2000", flush=True)
        testo = testo[:2000]
    prima = testo.split("\n")[0].strip()
    titolo = prima
    if len(titolo) > 70:
        taglio = titolo[:70].rsplit(" ", 1)[0]
        titolo = (taglio or titolo[:70]).rstrip(".,;:") + "…"
    if not _lock_build():
        print("  ⚠ Un'altra generazione è già in corso: salto l'argomento.")
        return None, False
    try:
        _set_progress("argomento", 5, titolo)
        espanso = _espandi_argomento(testo)
        est = {"title": titolo,
               "sections": [{"heading": titolo, "paras": [espanso or testo]}]}
        return _build_con_progress(lambda: _build_impl(
            None, force=force, bozza=bozza, no_cache=no_cache,
            single=single, keep_folder=keep_folder,
            profilo=profilo, ext=est, display=f"argomento: {titolo}"))
    except Exception as e:  # noqa: BLE001
        _set_progress("errore", 100, f"{type(e).__name__}: {str(e)[:120]}")
        raise
    finally:
        try:
            from sources import set_transcription_progress
            set_transcription_progress(None)
        except Exception:
            pass
        _unlock_build()


PROGRESS_FILE = BASE / "stato" / ".progress.json"


def _set_progress(fase, pct, extra=""):
    """Progress % reale della build (letto dal pannello via /api/progress).

    Scrittura atomica: il pannello lo legge ogni 2 s e un file troncato a
    metà faceva lampeggiare la barra ("inattiva") a ogni passaggio.
    """
    try:
        PROGRESS_FILE.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(PROGRESS_FILE, json.dumps(
            {"fase": fase, "pct": pct, "extra": extra, "t": time.time()},
            ensure_ascii=False))
    except OSError:
        pass


def _build_con_progress(fn):
    """Esegue la build; se fallisce lascia nel progress file la fase "errore"
    cosi' il pannello smette di mostrare "generazione in corso"."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        _set_progress("errore", 100, f"{type(e).__name__}: {str(e)[:120]}")
        raise


def _complete_modules(testo, struct, nmin, profilo, models=None):
    """Retry parziale LLM: se mancano moduli, ne chiede solo la differenza
    invece di scartare tutta la risposta (risparmia minuti)."""
    have = len(struct.get("moduli", []))
    need = max(0, nmin - have)
    if need <= 0:
        return struct
    print(f"  retry parziale: ho {have} moduli, ne chiedo altri {need}…", flush=True)
    mini_prompt = (
        "Aggiungi ESATTAMENTE {need} moduli didattici sullo stesso materiale, "
        "stesso schema JSON dei moduli "
        "(titolo/testo/punti/keywords/narrazione/quiz_narrazione/quiz/quiz_esame/"
        "abbinamenti/vero_falso/sequenza/compila/scenari/errori/classificazione/"
        "flashcards/workbook). "
        # NB: le graffe del JSON sono raddoppiate "{{" / "}}". Con una sola
        # coppia, `.format()` le leggeva come placeholder: il retry parziale
        # moriva subito con KeyError('"moduli"') e la lezione restava con
        # moduli mancanti invece di essere completata.
        "Rispondi SOLO con un JSON {{\"moduli\": [...]}}.\n\nMATERIALE:\n{testo}"
    ).format(need=need, testo=testo[:FLATTEN_LIMIT])
    catena = list(models or []) or _llm_chain_candidates()
    try:
        add, modello = _llm_json(mini_prompt, catena, max_tokens=LLM_MAX_TOKENS)
        for m in (add or {}).get("moduli", [])[:need]:
            if isinstance(m, dict) and m.get("titolo"):
                struct.setdefault("moduli", []).append(m)
        _check_struct(struct)
        print(f"  retry parziale ok ({modello}): ora {len(struct['moduli'])} moduli", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"  retry parziale fallito: {str(e)[:100]}", flush=True)
    return struct


def _build_impl(source, force=False, bozza=False, no_cache=False,
                single=False, keep_folder=False, profilo=None, ext=None, display=None):
    log = setup_logging(base=BASE)
    src = str(source or "")
    if display is None:
        display = src if is_url(src) else (Path(src).name if src else "materiale")

    t0 = time.time()
    _times = {}
    msg = f"=== GENERO LA LEZIONE DA: {display} ==="
    print(f"\n{msg}")
    log.info(msg)
    _set_progress("avvio", 2, display)
    try:
        from common import normalize_profilo as _np
        _cfg_prof = {"durata": CONFIG.get("profilo_durata"),
                     "livello": CONFIG.get("profilo_livello"),
                     "obiettivo": CONFIG.get("profilo_obiettivo")}
        profilo = _np({**_cfg_prof, **(profilo or {})})
    except Exception:
        profilo = {"durata": "standard", "livello": "intermedio", "obiettivo": "comprensione"}
    if Path(src).suffix.lower() in (".mp3", ".m4a", ".wav"):
        _set_progress("trascrizione audio Whisper", 5,
                      f"{display} — l'operazione può durare qualche minuto")
    else:
        _set_progress("lettura materiale", 5, display)
    from sources import set_transcription_progress
    def _transcription_progress(pct, left, duration, cached, model_name):
        overall = min(14, 5 + int(round(pct * 0.09)))
        if cached:
            extra = f"{display} — trascrizione recuperata dalla cache"
        else:
            eta = f", circa {left}s rimanenti" if left else ""
            extra = (f"{display} — modello {model_name}, {pct}% trascritto"
                     f"{eta}")
        _set_progress("trascrizione audio Whisper", overall, extra)
    set_transcription_progress(_transcription_progress)
    t_read = time.time()
    if ext is None:
        ext = extract_source(src)
    _times["lettura"] = round(time.time() - t_read, 1)
    print(f'[1/6] Materiale letto ({len(ext["sections"])} sezioni), '
          f'titolo: {ext["title"][:60]}')

    nome_base = Path(src).stem if (src and not is_url(src)) else ext["title"]
    stem = sanitize_stem(nome_base)
    if len(ext.get("fonti") or []) > 1:
        # piu' fonti unite: il nome preso dal primo titolo non distingue due
        # insiemi diversi che iniziano dallo stesso link (A+B e poi A+C finivano
        # nella stessa cartella, la seconda build diceva "esiste gia'"), quindi
        # il nome porta l'impronta breve dell'insieme di link
        impronta = hashlib.sha1("|".join(ext["fonti"]).encode("utf-8")).hexdigest()[:6]
        stem = f"{stem[:33]}_{impronta}"
    out_root = BASE / "lezioni"
    out_root.mkdir(parents=True, exist_ok=True)
    out_dir = out_root / f"{stem}_lesson"
    # compat: lezione già presente in root (vecchia posizione) -> riusa quella
    legacy = BASE / f"{stem}_lesson"
    if not out_dir.exists() and legacy.exists():
        out_dir = legacy
    if out_dir.exists() and not force and (out_dir / "lesson-data.js").is_file():
        print(f"  → {out_dir.name} esiste già, salto (usa --force per rigenerare)")
        return out_dir, False
    if out_dir.exists():
        # cartella a meta' (build interrotta: il player c'e', i dati no). Non e'
        # una lezione, quindi non deve BLOCCARE la nuova generazione: il
        # Professore riscriveva la lezione e si trovava davanti un "esiste
        # gia', salto" con la lezione mai generata, e in pannello una cartella
        # vuota. Qui la cartella viene raddoppiata con `rmtree` piu' sotto.
        print(f"  → {out_dir.name} incompleta (generazione interrotta): "
              "la ricostruisco", flush=True)

    _set_progress("strutturazione LLM", 15,
                  "il modello struttura i contenuti: può durare qualche minuto")
    t_llm = time.time()
    _check_no_bozza(bozza)
    require_llm()
    print("[2/6] 9router raggiungibile: strutturazione contenuti (LLM)…")
    try:
        if ext.get("image"):
            parti = _parti_contenuto_immagine(ext, profilo)
            struct, _via = llm_structure(ext, use_cache=False, profilo=profilo,
                                         primo_contenuto=parti)
        else:
            struct, _via = llm_structure(ext, use_cache=not no_cache, profilo=profilo)
        if _via == "cache":
            print("  (struttura dalla cache LLM: stessa fonte e modello)", flush=True)
    except LLMIndisponibile:
        raise
    except Exception as e:  # noqa: BLE001
        raise LLMIndisponibile(
            f"strutturazione LLM fallita: {type(e).__name__}: {str(e)[:160]}") from e
    _times["llm"] = round(time.time() - t_llm, 1)

    moduli = struct.get("moduli", [])
    n_quiz = sum(1 for m in moduli if m.get("quiz"))
    n_ab = sum(1 for m in moduli if m.get("abbinamenti"))
    n_vf = sum(1 for m in moduli if m.get("vero_falso"))
    n_seq = sum(1 for m in moduli if m.get("sequenza"))
    n_cp = sum(1 for m in moduli if m.get("compila"))
    n_sc = sum(1 for m in moduli if m.get("scenari"))
    n_er = sum(1 for m in moduli if m.get("errori"))
    n_fc = sum(1 for m in moduli if m.get("flashcards"))
    n_cl = sum(1 for m in moduli if m.get("classificazione"))
    n_wb = sum(1 for m in moduli if m.get("workbook"))
    n_ex = sum(1 for m in moduli if m.get("quiz_esame"))
    print(f"  Moduli: {len(moduli)} | Quiz: {n_quiz} | V/F: {n_vf} | Sequenze: {n_seq} | "
          f"Compila: {n_cp} | Scenari: {n_sc} | Errori: {n_er} | Abbinamenti: {n_ab} | "
          f"Flashcards: {n_fc} | Classifica: {n_cl} | Quaderno: {n_wb} | "
          f"Domande d'esame: {n_ex}")

    _set_progress("costruzione slide", 55)
    print("[3/6] Costruisco le slide (narrazione dentro ogni passaggio)…")
    t_sl = time.time()
    slides = build_slides(struct, profilo=profilo)
    _inserisci_immagine(slides, ext)
    _times["slide"] = round(time.time() - t_sl, 1)

    if out_dir.exists():
        if force and (out_dir / "lesson-data.js").is_file():
            # rigenerazione esplicita su una lezione gia' buona: lo dice, cosi'
            # il docente non crede di aver generato una lezione nuova
            print(f"  → rigenero {out_dir.name} (sostituisco la lezione esistente)")
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    tema = CONFIG.get("theme", "dark")
    print(f"[4/6] Player autogenerato (tema {tema}, si adatta al titolo)…")
    write_player(out_dir, struct["titolo"], tema=tema)

    _set_progress("senza voce", 70, "lezione di testo, nessun audio")
    print("[5/6] Nessuna voce: la lezione è di testo (niente TTS, ffmpeg, cache audio).")

    data = {"titolo": struct["titolo"], "slides": slides, "profilo": profilo}
    # atomico + escape di U+2028/U+2029 (vedi dumps_js)
    write_text_atomic(out_dir / "lesson-data.js",
                      "window.LESSON_DATA = " + dumps_js(data) + ";\n")
    bust_cache(out_dir)   # versiona i riferimenti con l'hash dei file

    print("[6/6] Validazione…")
    ok, errs, stats = validate_lesson(out_dir, slides)
    print(f'Slide: {stats["slide"]} | Quiz: {stats["quiz"]} | V/F: {stats.get("vf", 0)} | '
          f'Sequenze: {stats.get("seq", 0)} | Compila: {stats.get("compila", 0)} | '
          f'Scenari: {stats.get("scenario", 0)} | Errori: {stats.get("errore", 0)} | '
          f'Matching: {stats["matching"]} | Flashcards: {stats.get("flashcards", 0)} | '
          f'Classifica: {stats.get("classifica", 0)} | Quaderno: {stats.get("workbook", 0)}')
    if errs:
        print("ERRORI:")
        for err in errs:
            print(" -", err)
    else:
        print("VALIDAZIONE OK")
    _set_progress("validazione", 95)
    try:
        # livelli Bloom dichiarati per modulo (mostrati nel report al docente)
        stats["bloom_per_modulo"] = {i: v for i, v in enumerate(
            f"{i + 1}: {_bloom_valido(m.get('bloom')) or 'n.d.'}"
            for i, m in enumerate(moduli))}
        rub = bloom_rubric_text(profilo, stats)
        tempi = "Tempi fasi (s): " + ", ".join(f"{k}={v}" for k, v in _times.items())
        extra = rub + " " + tempi
        write_report(out_dir, errs, stats, extra)
        print(f"  report scritto in {out_dir.name}/report.html")
        print(f"  {tempi}")
    except Exception as e:  # noqa: BLE001
        log.warning("report non scritto: %s: %s", type(e).__name__, str(e)[:160])
    print(f"→ LEZIONE PRONTA: {out_dir}  ({time.time() - t0:.0f}s)\n")
    _set_progress("completata", 100, out_dir.name)
    if not ok:
        print("⚠ La lezione è stata generata ma la validazione ha segnalato problemi.\n")

    # Se esiste già un HTML unico di questa lezione (esportato con --single),
    # tienilo aggiornato anche quando si rigenera solo la cartella.
    if not single:
        single_name = f"{out_dir.name.replace('_lesson', '')}_singola.html"
        out_single_esistente = BASE / "lezioni" / single_name
        if not out_single_esistente.is_file():
            legacy_single = BASE / single_name
            if legacy_single.is_file():
                out_single_esistente = legacy_single
        if out_single_esistente.is_file():
            try:
                from export_single import export_single
                export_single(out_dir, out_path=out_single_esistente)
                print(f"→ File unico aggiornato: {out_single_esistente}", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"  ⚠ File unico non aggiornato ({e})", flush=True)

    # modalità "file unico": esporta CSS, JS e dati in un solo HTML
    # auto-contenuto e, se richiesto, rimuove la cartella temporanea
    if single:
        try:
            from export_single import export_single
            (BASE / "lezioni").mkdir(parents=True, exist_ok=True)
            single_name = f"{out_dir.name.replace('_lesson', '')}_singola.html"
            out_single = BASE / "lezioni" / single_name
            legacy_single = BASE / single_name
            if legacy_single.is_file() and not out_single.exists():
                out_single = legacy_single
            export_single(out_dir, out_path=out_single)
            mb = out_single.stat().st_size / 1024 / 1024
            print(f"→ FILE UNICO PRONTO: {out_single} ({mb:.1f} MB — "
                  "ha tutto dentro: testi, attività, report; "
                  "ripiego statico per iPhone senza JavaScript)", flush=True)
            if not keep_folder:
                shutil.rmtree(out_dir, ignore_errors=True)
                print(f"  cartella {out_dir.name} rimossa: basta il file unico.\n",
                      flush=True)
            return out_single, ok
        except Exception as e:  # noqa: BLE001
            print(f"  ⚠ File unico non creato ({e}): resta la cartella {out_dir.name}\n",
                  flush=True)
            return out_dir, ok
    return out_dir, ok


def build_from_text(text, title=None, force=False, bozza=False, no_cache=False,
                    single=False, keep_folder=False, profilo=None):
    """Genera da testo incollato (pannello): scrive un .txt temporaneo e riusa la build.

    Il file temporaneo ha un nome UNIVOCO (mkstemp): con il nome deterministico
    `_incollato_<titolo>.txt` due richieste con lo stesso titolo si
    sovrascrivevano e la prima generava una lezione con il testo della seconda.
    Inoltre il lock ora viene preso PRIMA di scrivere: prima era preso dentro
    build_from_docx, quindi la scrittura avveniva fuori da qualunque lock.
    """
    _check_no_bozza(bozza)
    import tempfile as _tf
    from sources import extract_text_raw
    testo = str(text or "").strip()
    if len(testo) < 10:
        raise ValueError("Testo troppo breve (min 10 caratteri).")
    ext = extract_text_raw(testo, title=title)
    stem = sanitize_stem(ext["title"])
    if not _lock_build():
        print("  ⚠ Un'altra generazione è già in corso: salto il testo incollato.")
        return None, False
    try:
        fd, tmp_name = _tf.mkstemp(dir=str(BASE), prefix=f"_incollato_{stem}_", suffix=".txt")
    except BaseException:
        # mkstemp può fallire (disco pieno, permessi): senza questo il lock
        # restava di proprietà del processo vivo e ogni build successiva
        # veniva saltata come "già in corso" fino al riavvio.
        _unlock_build()
        raise
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(testo)
        return _build_con_progress(lambda: _build_impl(
            str(tmp), force=force, bozza=bozza, no_cache=no_cache,
            single=single, keep_folder=keep_folder, profilo=profilo))
    finally:
        try:
            from sources import set_transcription_progress
            set_transcription_progress(None)
        except Exception:
            pass
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        _unlock_build()


def preview_from_source(path, out_name=None, no_cache=False, profilo=None):
    """Anteprima veloce: solo struttura moduli/quiz, senza generare la lezione.
    Accetta un file oppure un URL (sito web / YouTube)."""
    ext = extract_source(str(path))
    # Stesso profilo del build: senza questo la chiave cache era diversa e
    # l'anteprima "veloce" spendeva 1-4 minuti di LLM che il build rifaceva.
    # NB: l'import è LOCALE e obbligatorio. `normalize_profilo` sta in
    # tools/common.py ma non è nel pacchetto importato in testa al modulo, e
    # qui si usa col suo nome semplice: senza questa riga l'anteprima moriva
    # subito con "name 'normalize_profilo' is not defined" (la funzione è
    # usata solo a runtime, quindi nessun test la copriva).
    from common import normalize_profilo as _np_preview
    profilo = _np_preview({**CONFIG, **(profilo or {})})
    require_llm(timeout=15)
    try:
        struct, _via = llm_structure(ext, use_cache=not no_cache, profilo=profilo)
        via = "cache LLM" if _via == "cache" else "LLM 9router"
    except Exception as e:  # noqa: BLE001
        raise LLMIndisponibile(
            f"anteprima LLM fallita: {type(e).__name__}: {str(e)[:160]}") from e
    slides = build_slides(struct)
    stem = sanitize_stem(ext["title"])
    out = BASE / (out_name or f"{stem}_anteprima.json")
    write_text_atomic(out, json.dumps(struct, ensure_ascii=False, indent=1))
    print(f"Anteprima ({via}): {len(slides)} slide → {out.name}")
    for i, s in enumerate(slides, 1):
        if any("quiz" in b for b in s["blocks"]):
            att = "quiz ✓"
        elif any("match" in b for b in s["blocks"]):
            att = "abbinamenti ✓"
        elif any("vf" in b for b in s["blocks"]):
            att = "vero/falso ✓"
        elif any("seq" in b for b in s["blocks"]):
            att = "sequenza ✓"
        else:
            att = "—"
        print(f'  {i}. {s["title"][:60]} [{att}]')
    return out


# ================================================================== ensure LLM + watch
NINE_ROUTER_START_TIMEOUT = 90


def _find_node():
    r"""Trova l'eseguibile di Node.js anche quando NON è nel PATH.

    Su questa macchina `node` non risulta in PATH (il `where node` di cmd e'
    vuoto): il vecchio codice restituiva ["node", cli.js] alla cieca e
    Popen moriva con WinError 2, quindi l'avvio automatico di 9router non
    e' MAI partito davvero — la generazione ricadeva in "struttura ridotta".
    Ordine: PATH, installazione standard, Node impacchettato dentro le app
    desktop in %LOCALAPPDATA%\Programs (es. risorse di un'altra app).
    """
    import os
    trovato = shutil.which("node")
    if trovato:
        return trovato
    candidati = []
    pf = os.environ.get("ProgramFiles", "")
    if pf:
        candidati.append(Path(pf) / "nodejs" / "node.exe")
    la = os.environ.get("LOCALAPPDATA", "")
    if la:
        base = Path(la) / "Programs"
        candidati.append(base / "nodejs" / "node.exe")
        if base.is_dir():
            candidati += sorted(base.glob("*/resources/node/node.exe"))
            candidati += sorted(base.glob("*/node.exe"))
    for c in candidati:
        if c.exists():
            return str(c)
    return None


def _find_9router_cli():
    import os
    appdata = os.environ.get("APPDATA", "")
    js = Path(appdata) / "npm" / "node_modules" / "9router" / "cli.js"
    if js.exists():
        node = _find_node()
        # Senza Node la CLI non parte: meglio None (messaggio chiaro in
        # start_9router) che un ["node", ...] destinato a WinError 2.
        return [node, str(js)] if node else None
    exe = shutil.which("9router")
    if exe:
        return [exe]
    return None


def start_9router():
    cmd = _find_9router_cli()
    if not cmd:
        print("  ⚠ 9router o Node.js non trovati: installa Node.js (nodejs.org) e avvialo manualmente (comando: 9router)")
        return False
    args9 = ["-n", "--skip-update", "-t"]
    # NB: niente `shell=True`. Su Windows con shell=True la lista viene
    # passata a `cmd.exe /c`, e il percorso deriva da %APPDATA%: un valore
    # contenente `&` o `^` diventerebbe esecuzione di comandi arbitrari. Il
    # secondo giro con shell=True che c'era prima era anche inutile: il primo
    # tentativo (shell=False) e' quello corretto e, se fallisce, fallisce
    # anche l'altro.
    # SGANCIO DALLA CONSOLE: senza DETACHED_PROCESS il router condivide la
    # console del pannello (AVVIA.bat) e muore quando quella finestra si
    # chiude — sintomo riportato: "9router non si avvia" a sessione avviata.
    # Output su .9router.log (non DEVNULL): se si chiude subito, la causa
    # si legge li' invece di sparire.
    log = None
    try:
        (BASE / "logs").mkdir(parents=True, exist_ok=True)
        log = open(BASE / "logs" / ".9router.log", "ab", buffering=0)
        kw = dict(cwd=str(BASE), stdin=subprocess.DEVNULL,
                  stdout=log, stderr=log, shell=False)
        det = (getattr(subprocess, "DETACHED_PROCESS", 0)
               | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        if det:
            kw["creationflags"] = det
        subprocess.Popen(cmd + args9, **kw)
        return True
    except Exception as e:
        print(f"  ⚠ Impossibile avviare 9router: {e}")
        return False
    finally:
        if log is not None:
            log.close()


def require_llm(timeout=NINE_ROUTER_START_TIMEOUT):
    """Gate obbligatorio di generazione: senza LLM raggiungibile si blocca.

    Non ripiega mai su strutture ridotte/BOZZA: l'utente deve avere una
    lezione completa o un errore esplicito che dice come riattivare 9router.
    """
    if not ensure_llm(timeout=timeout):
        raise LLMIndisponibile(
            "LLM non disponibile: generazione bloccata (nessuna lezione BOZZA). "
            "Avvia 9router (comando: 9router; dettagli in .9router.log), "
            "controlla il modello in config.json e riprova.")
    # Controllo automatico a ogni avvio/generazione: almeno un modello deve
    # rispondere davvero (non solo comparire in /v1/models).
    candidati = [LLM_MODEL or "comboact", "comboact"]
    catena = CONFIG.get("llm_modelli_fallback")
    if isinstance(catena, list):
        candidati.extend(catena)
    models = resolve_llm_models(candidati)
    if not models:
        alt = _trova_modello_alternativo(escludi=set(candidati))
        if alt:
            return
        raise LLMIndisponibile(
            "Nessun modello LLM risponde al controllo automatico: "
            + ", ".join(dict.fromkeys(candidati))
            + ". Controlla 9router/comboact e riprova.")


def ensure_llm(timeout=NINE_ROUTER_START_TIMEOUT):
    if llm_reachable():
        return True
    print("9router non è in esecuzione: provo ad avviarlo automaticamente…")
    started = start_9router()
    waited = 0
    while waited < timeout:
        time.sleep(3)
        waited += 3
        if llm_reachable():
            print("✓ 9router avviato e raggiungibile.")
            return True
    if started:
        print(f"⚠ 9router avviato ma non ancora raggiungibile dopo {timeout}s.")
    else:
        print("⚠ 9router non disponibile. Avvialo manualmente (comando: 9router).")
    return False


def load_state():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_state(state):
    # atomico: un _generated.json troncato faceva ripartire da zero la
    # tracciatura di tutti i file già generati
    STATE.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(STATE, json.dumps(state, ensure_ascii=False, indent=1))


def watch():
    log = setup_logging(base=BASE)
    state = load_state()
    def _c(code, s):
        on = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
        return f"\033[{code}m{s}\033[0m" if on else s

    print(_c("1;35", "=" * 62))
    print(_c("1;35", "  OSSERVO LA CARTELLA: appena metti un file .docx qui"))
    print(_c("1;35", "  parte automaticamente la generazione della lezione."))
    print(_c("1;35", "  (Ctrl+C per fermarmi — log in generazione.log)"))
    print(_c("1;35", "=" * 62))
    log.info("watch avviato")
    while not ensure_llm():
        print(_c("33", "⏸ 9router non pronto: riprovo tra 10s… (Ctrl+C per uscire)"))
        time.sleep(10)
    while True:
        try:
            docs = sorted(p for p in BASE.iterdir()
                          if p.suffix.lower() in SUPPORTED_EXT and p.is_file())
        except OSError as e:
            print(_c("31", f"✗ scansione cartella fallita: {e}"))
            time.sleep(4)
            continue
        # attesa di stabilità: una volta sola, non per file (prima erano 2 s
        # seriali per ogni file non-ok, con 20 file erano 40 s di sonno)
        try:
            size = {f: f.stat().st_size for f in docs}
        except OSError:
            size = {}
        if size:
            time.sleep(2)
        for f in docs:
            st = state.get(f.name, {})
            if st.get("status") == "ok":
                continue
            try:
                # `status` "warning"/"error" è TERMINALE: senza questo, un file
                # con un problema di validazione permanente veniva rigenerato
                # all'infinito (rmtree + rebuild ogni ~6 s, per sempre).
                if st.get("status") in ("warning", "error"):
                    continue
                if f not in size or f.stat().st_size != size[f]:
                    continue          # file ancora in arrivo
                out, ok = build_from_source(f, force=True)
                if out is None:      # lock occupato: si riprova al giro dopo
                    continue
                state[f.name] = {"status": "ok" if ok else "warning",
                                 "out": out.name, "time": time.strftime("%Y-%m-%d %H:%M")}
                save_state(state)
            except FileNotFoundError:
                continue              # il file è sparito: niente log-errore
            except Exception as e:  # noqa: BLE001
                print(f"✗ ERRORE su {f.name}: {str(e)[:200]}")
                log.error(f"{f.name}: {e}")
                state[f.name] = {"status": "error", "error": str(e)[:200]}
                save_state(state)
        time.sleep(4)


def load_lesson(lesson_dir):
    """Carica lesson-data.js di una lezione. Ritorna (out_dir, payload)."""
    out = Path(lesson_dir)
    js = out / "lesson-data.js"
    if not (out.is_dir() and js.is_file() and (out / "index.html").is_file()):
        raise ValueError(f"Lezione non trovata: {lesson_dir}")
    payload = json.loads(re.sub(r"^window\.LESSON_DATA\s*=\s*", "",
                                js.read_text(encoding="utf-8")).rstrip().rstrip(";"))
    if not isinstance(payload.get("slides"), list):
        raise ValueError("lesson-data.js senza slide")
    return out, payload


def save_lesson(out_dir, payload):
    """Scrive lesson-data.js + riallinea player e HTML singoli (nessun LLM).

    Il player viene riscritto con `write_player` a ogni salvataggio: così le
    lezioni già prodotte e modificate dal pannello (slide, quiz, riordino…)
    ereditano SUBITO i fix di compatibilità del player, senza aspettare il
    pulsante "Aggiorna il player" (o l'aggiornamento automatico all'avvio).
    Le copie HTML singole già esistenti (dentro la lezione e nella cartella
    madre) vengono riesportate con gli stessi dati aggiornati.

    Scrittura atomica: se il processo muore a metà, il file precedente resta
    integro invece di essere troncato (una lezione troncata non si apre più e
    non è recuperabile, perché il file buono è già stato sovrascritto).
    """
    out = Path(out_dir)
    write_text_atomic(out / "lesson-data.js",
                      "window.LESSON_DATA = " + dumps_js(payload) + ";\n")
    tema = "dark"
    try:
        m = re.search(r'data-theme="(light|dark)"',
                      (out / "index.html").read_text(encoding="utf-8"))
        if m:
            tema = m.group(1)
    except OSError:
        pass
    try:
        write_player(out, str(payload.get("titolo") or "Lezione"), tema=tema)
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "rigenerazione player non riuscita: %s: %s",
            type(e).__name__, str(e)[:160])
    bust_cache(out)
    try:
        from export_single import export_single
        copie = [p for p in out.glob("*_singola.html") if p.is_file()]
        stem = out.name[:-len("_lesson")] if out.name.endswith("_lesson") else out.name
        madre = out.parent / f"{stem}_singola.html"
        if madre.is_file():
            copie.append(madre)
        for single in copie:
            try:
                export_single(out, out_path=single)
            except Exception as e:  # noqa: BLE001
                logging.getLogger(__name__).warning(
                    "aggiornamento HTML singolo non riuscito (%s): %s: %s",
                    single.name, type(e).__name__, str(e)[:160])
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "aggiornamento export singoli non riuscito: %s: %s",
            type(e).__name__, str(e)[:160])


def dumps_js(data):
    """JSON per un file .js caricato dal browser.

    `ensure_ascii=False` lascia passare grezzi U+2028/U+2029, che sono
    LineTerminator in JavaScript: dentro una stringa sono un SyntaxError su
    ogni motore precedente a ES2019, e l'intero lesson-data.js diventerebbe
    non parsabile ("Dati della lezione non trovati"). Escono da un .docx o da
    un PDF copiato, quindi il caso è reale.
    """
    return (json.dumps(data, ensure_ascii=False)
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def validate_slide_edit(index, patch):
    """Valida una patch {title?, narration?, quiz?, note?} per la slide index.
    Ritorna dict pulito {title?, narration?, quiz?, note?} o solleva ValueError."""
    clean = {}
    if "title" in patch:
        t = str(patch["title"] or "").strip()[:200]
        if not t:
            raise ValueError("Titolo vuoto")
        clean["title"] = t
    if "narration" in patch:
        n = str(patch["narration"] or "").strip()
        if not n:
            raise ValueError("Narrazione vuota")
        if len(n) > 3000:
            raise ValueError("Narrazione troppo lunga (max 3000 caratteri)")
        clean["narration"] = n
    if "note" in patch:
        # note private del docente: non mostrate agli studenti, solo nel pannello
        nt = str(patch["note"] or "").strip()
        if len(nt) > 2000:
            raise ValueError("Nota troppo lunga (max 2000 caratteri)")
        clean["note"] = nt
    if "quiz" in patch:
        q = patch["quiz"]
        if q is None:
            clean["quiz"] = None
        elif isinstance(q, dict):
            domanda = str(q.get("domanda") or q.get("q") or "").strip()
            raw_opts = q.get("opzioni") or q.get("opts") or []
            opts = []
            for o in raw_opts:
                if isinstance(o, dict):
                    t = str(o.get("testo") or o.get("t") or "").strip()
                    if t:
                        opts.append({"testo": t[:300], "corretta": bool(o.get("corretta") or o.get("ok"))})
            if not domanda:
                raise ValueError("Domanda quiz vuota")
            if len(opts) < 2:
                raise ValueError("Il quiz deve avere almeno 2 opzioni")
            if len(opts) > 6:
                opts = opts[:6]
            if not any(o["corretta"] for o in opts):
                opts[0]["corretta"] = True
            # una sola corretta
            first = next(o for o in opts if o["corretta"])
            for o in opts:
                if o is not first:
                    o["corretta"] = False
            clean["quiz"] = {"domanda": domanda[:500], "opzioni": opts}
        else:
            raise ValueError("Quiz malformato")
    if not clean:
        raise ValueError("Nessuna modifica valida")
    return clean


@contextlib.contextmanager
def _lesson_lock():
    """Lock sulle modifiche di una lezione (editor slide).

    Senza, un reordino delle slide mentre un'altra modifica riscrive lo stesso
    lesson-data.js produce un lost update: il secondo scrittore sovrascrive
    le modifiche ricalcolate dall'altro e i dati finiscono disallineati.
    """
    if not _lock_build():
        raise RuntimeError("Un'altra generazione è in corso: riprova dopo.")
    try:
        yield
    finally:
        _unlock_build()


def move_slide(lesson_dir, frm, to):
    """Sposta la slide `frm` in posizione `to` (riordino docente)."""
    with _lesson_lock():
        out, payload = load_lesson(lesson_dir)
        slides = payload["slides"]
        if not (0 <= frm < len(slides)) or not (0 <= to < len(slides)):
            raise ValueError("Indice slide fuori range")
        s = slides.pop(frm)
        slides.insert(to, s)
        save_lesson(str(out), payload)
    return len(slides)


def delete_slide(lesson_dir, index):
    """Elimina una slide (min 3 slide restanti)."""
    with _lesson_lock():
        out, payload = load_lesson(lesson_dir)
        slides = payload["slides"]
        if len(slides) <= 3:
            raise ValueError("Minimo 3 slide: impossibile eliminare")
        if not (0 <= index < len(slides)):
            raise ValueError("Indice slide fuori range")
        slides.pop(index)
        save_lesson(str(out), payload)
    return len(slides)


def add_slide(lesson_dir, title, narration):
    """Aggiunge una slide contenuto in fondo (prima di glossario/esame/conclusione)."""
    with _lesson_lock():
        out, payload = load_lesson(lesson_dir)
        slides = payload["slides"]
        t = str(title or "").strip()[:200] or "Nuova slide"
        n = str(narration or "").strip()[:3000] or "Nuovo contenuto della lezione."
        # inserisci prima delle slide speciali finali (glossario/esame/conclusione)
        pos = len(slides) - 1
        for i, s in enumerate(slides):
            if str(s.get("title", "")).startswith(("Glossario", "Esame finale", "Conclusione")):
                pos = i
                break
        slides.insert(pos, {"title": t, "blocks": [{"h1": t}, {"p": n}], "narration": n})
        save_lesson(str(out), payload)
    return pos


# Alias storici: le funzioni non accettano solo .docx ma anche URL, PDF,
# .txt, .md, .html e audio. Il nome "docx" induceva a credere il
# contrario; gli alias restano per non rompere script esistenti.
build_from_docx = build_from_source
preview_from_docx = preview_from_source

def _parse_cli(argv):
    """Parsing puro degli argomenti CLI: nessun effetto collaterale.

    Ritorna (posizionali, topic, getter delle opzioni `--chiave=valore`, flag).
    Conserva la semantica storica: `--topic` e `--topic=` sono entrambi validi,
    e i valori delle opzioni non compaiono tra gli argomenti posizionali.
    """
    args = [a for a in argv if not a.startswith("--")]
    topic = None
    for a in argv:
        if a.startswith("--topic="):
            topic = a.split("=", 1)[1]
    if topic is None and "--topic" in argv:
        i = argv.index("--topic")
        if i + 1 < len(argv):
            topic = argv[i + 1]

    def opt(name):
        for a in argv:
            if a.startswith(name + "="):
                return a.split("=", 1)[1]
        return None

    flags = {name: ("--" + name) in argv
             for name in ("force", "bozza", "no-cache", "single", "keep-folder")}
    return args, topic, opt, flags


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except Exception:
        pass
    args, _topic, _opt, _flags = _parse_cli(sys.argv[1:])
    log = setup_logging(base=BASE)

    def need_file(p, label):
        f = Path(p)
        if not f.exists():
            print(f"✗ {label}: file non trovato: {p}")
            sys.exit(1)
        return f

    if len(args) >= 1 and args[0] == "watch":
        watch()
    elif len(args) >= 1 and args[0] == "build" and (len(args) >= 2 or _topic is not None):
        if _topic is not None:
            f = f"argomento: {_topic[:60]}"
        elif is_url(args[1]):
            f = args[1]
        else:
            f = need_file(args[1], "Genera lezione")
        try:
            from common import normalize_profilo as _npc
            _cli_prof = _npc({"durata": _opt("--durata"), "livello": _opt("--livello"),
                              "obiettivo": _opt("--obiettivo")})
            _kw = dict(force=_flags["force"], bozza=_flags["bozza"],
                       no_cache=_flags["no-cache"],
                       single=_flags["single"],
                       keep_folder=_flags["keep-folder"],
                       profilo=_cli_prof)
            if _topic is not None:
                build_from_topic(_topic, **_kw)
            else:
                build_from_source(f, **_kw)
        except Exception as e:  # noqa: BLE001
            print(f"✗ Generazione fallita: {e}")
            log.error(f"build {f if isinstance(f, str) else f.name}: {e}")
            sys.exit(1)
    elif len(args) >= 2 and args[0] == "preview":
        src = args[1]
        if is_url(src):
            f = src
        else:
            f = need_file(args[1], "Anteprima")
        try:
            preview_from_source(f, no_cache="--no-cache" in sys.argv)
        except Exception as e:  # noqa: BLE001
            print(f"✗ Anteprima fallita: {e}")
            sys.exit(1)
    elif len(args) >= 2 and args[0] in ("single", "export"):
        d = need_file(args[1], "HTML singolo")
        from export_single import export_single
        try:
            p = export_single(d)
            mb = p.stat().st_size / 1024 / 1024
            print(f"→ HTML singolo pronto: {p}")
            print(f"  dimensione: {mb:.1f} MB — apri con doppio clic nel browser")
        except Exception as e:  # noqa: BLE001
            print(f"✗ Esportazione fallita: {e}")
            sys.exit(1)
    elif len(args) >= 1 and args[0] == "check":
        import runpy
        runpy.run_path(str(BASE / "src" / "check_env.py"), run_name="__main__")
    else:
        print(__doc__)
        print("Esempi:")
        print("  python src/new_lesson.py watch")
        print("  python src/new_lesson.py build 02_Regolamento_IA_Revisionato.docx")
        print("  python src/new_lesson.py build https://it.wikipedia.org/wiki/Energia")
        print("  python src/new_lesson.py build https://www.youtube.com/watch?v=VIDEO_ID")
        print("  python src/new_lesson.py build --topic \"Il ciclo dell'acqua per ragazzi di 11 anni\"")
        print("  python src/new_lesson.py preview 02_Regolamento_IA_Revisionato.docx")
        print("  python src/new_lesson.py single <cartella_lesson>   # HTML unico, tutto incluso")
        sys.exit(1)


if __name__ == "__main__":
    main()
