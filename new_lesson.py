# -*- coding: utf-8 -*-
"""Pipeline automatica: metti un materiale (docx/pdf/txt/md/html o URL di sito/YouTube)
nella cartella -> lezione interattiva completa.

Uso:
  python new_lesson.py watch                    # osserva la cartella e genera al volo
  python new_lesson.py build <file.docx>        # genera da un singolo file
  python new_lesson.py build <file.pdf|.txt|.md|.html>
  python new_lesson.py build https://esempio.it/pagina
  python new_lesson.py build https://www.youtube.com/watch?v=...
  python new_lesson.py build <file.docx> --bozza  # senza LLM (struttura dal docx)
  python new_lesson.py build <file.docx> --no-cache  # salta la cache LLM (nuovi contenuti)
  python new_lesson.py build <file.docx> --single  # SOLO file HTML unico (senza cartella)
  python new_lesson.py build <file.docx> --single --keep-folder  # file unico + cartella
  python new_lesson.py preview <file|URL>       # anteprima struttura (nessun audio)
  python new_lesson.py reaudio <cartella_lesson>  # rigenera audio/VTT/player (senza LLM)

Flusso di build:
  1. estrae il contenuto dalla fonte (docx/pdf/txt/md/html/URL/YouTube)
  2. 9router (LLM) struttura il materiale in moduli, quiz e abbinamenti (JSON)
     con retry su più modelli; fallback strutturale senza LLM
  3. costruisce le SLIDE della lezione: ogni slide ha DENTRO la sua narrazione,
     così l'audio è sempre sincronizzato con il passaggio mostrato
  4. genera audio neurale edge-tts (cache, fallback Piper, loudness
     normalizzata via ffmpeg) + sottotitoli VTT sincronizzati
     con word boundary reali e durate misurate (ffprobe)
  5. scrive il player autogenerato (player_template.py: tema e palette si
     adattano a config/theme e al titolo — nessuna cartella template_player)
  6. valida il pacchetto e scrive report.html

Configurazione (config.json): llm_url, llm_model, voice, theme, porta.
"""
from concurrent.futures import ThreadPoolExecutor

import contextlib
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import wave
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / "tools"))
# UTF-8 sul PRIMO import, non solo in main(): questo modulo viene importato
# anche da panel.py e dai test, dove main() non passa. Senza, bastava una
# console cp1252 (il default di PowerShell) per far esplodere un print con
# "✓" dentro ensure_llm() con UnicodeEncodeError: l'avvio automatico di
# 9router partiva e subito dopo il crash cancellava il messaggio di successo.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
from common import (load_config, resolve_voice, setup_logging, validate_lesson,
                     write_report, write_text_atomic)
from player_template import write_player, bust_cache
from sources import extract_source, is_url, SUPPORTED_EXT

CONFIG = load_config()
LLM_URL = CONFIG.get("llm_url", "http://localhost:20128/v1").rstrip("/")
LLM_MODEL = CONFIG.get("llm_model")
VOICE, CACHE = resolve_voice()
STATE = BASE / "_generated.json"
LOCK = BASE / ".generazione.lock"      # blocco anti-concorrenza tra build
FLATTEN_LIMIT = int(CONFIG.get("llm_contesto_caratteri", 18000))
CACHE_MAX_MB = int(CONFIG.get("cache_max_mb", 300))
TTS_WORKERS = int(CONFIG.get("tts_workers", 4))
TTS_RETRIES = int(CONFIG.get("tts_retries", 2))
LLM_API_KEY = CONFIG.get("llm_api_key") or ""

MIN_MODULI = int(CONFIG.get("num_moduli_min", 4))
MAX_MODULI = int(CONFIG.get("num_moduli_max", 7))
CACHE_VERSION = "v4"  # bump: lettura streaming/SSE + fallback su reasoning (v3: bug 1-modulo)
_FFMPEG_OK = None
AUDIO_DUAL_PASS = bool(CONFIG.get("audio_loudnorm_dual", False))

# Parametri audio in config.json: prima erano numeri magici ripetuti in quattro
# punti diversi (2.8 parole/sec compariva 4 volte), e i filtri ffmpeg erano
# scritti tre volte con lo stesso testo. Cambiare il target di normalizzazione
# richiedeva di cercare in tutto il file.
PAROLE_PER_SECONDO = float(CONFIG.get("parole_per_secondo", 2.8))
DURATA_MINIMA_S = float(CONFIG.get("audio_durata_minima_s", 2.0))
AUDIO_LUFS = float(CONFIG.get("audio_lufs", -17))
AUDIO_TRUE_PEAK = float(CONFIG.get("audio_true_peak", -1.5))
AUDIO_LRA = float(CONFIG.get("audio_lra", 9))
AUDIO_FADE_IN_S = float(CONFIG.get("audio_fade_in_s", 0.04))


def _durata_stimata_slide(testo):
    """Durata di una slide in assenza di audio reale (slide muta, fallback).

    Stima a parole lette al secondo. Era `max(2.0, len(text.split()) / 2.8)`
    scritto identico in quattro punti.
    """
    return max(DURATA_MINIMA_S, len(str(testo or "").split()) / PAROLE_PER_SECONDO)


def _filtro_loudnorm(misurati=None):
    """Filtro ffmpeg di normalizzazione, con o senza valori misurati."""
    base = (f"loudnorm=I={AUDIO_LUFS:g}:TP={AUDIO_TRUE_PEAK:g}:LRA={AUDIO_LRA:g}")
    if misurati:
        base += (f":measured_I={misurati['measured_I']}"
                 f":measured_TP={misurati['measured_TP']}"
                 f":measured_LRA={misurati['measured_LRA']}"
                 f":measured_thresh={misurati['measured_thresh']}"
                 f":offset={misurati['offset']}"
                 f":linear=true:print_format=summary")
    return base + f",afade=t=in:st=0:d={AUDIO_FADE_IN_S:g}"


def _ffmpeg_ok():
    """Cache del check ffmpeg: evita decine di spawn falliti quando manca."""
    global _FFMPEG_OK
    if _FFMPEG_OK is None:
        _FFMPEG_OK = bool(shutil.which("ffmpeg"))
    return _FFMPEG_OK


def _jitter_sleep(base):
    time.sleep(base + random.uniform(0, 1.0))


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


def pick_model():
    if LLM_MODEL:
        return LLM_MODEL
    try:
        with urllib.request.urlopen(f"{LLM_URL}/models", timeout=8) as r:
            data = json.loads(r.read().decode())
        ids = [m.get("id", "") for m in data.get("data", [])]
        for pref in ("gpt-4o-mini", "gpt-4o", "claude", "gemini/gemini-3", "comboact"):
            for i in ids:
                if pref in i:
                    return i
        if ids:
            return ids[0]
    except Exception:
        pass
    return "comboact"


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
    return json.loads(c[start:end + 1])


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
            for campo, dest in (("content", contenuto), ("reasoning", ragionamento)):
                for testo in (delta.get(campo), msg.get(campo)):
                    if isinstance(testo, str) and testo:
                        dest.append(testo)
            if ch.get("finish_reason"):
                finish = ch["finish_reason"]
        if obj.get("usage"):
            uso = obj["usage"]
    return {"id": "sse", "usage": uso or {},
            "choices": [{"index": 0, "finish_reason": finish,
                         "message": {"role": "assistant",
                                     "content": "".join(contenuto),
                                     "reasoning": "".join(ragionamento)}}]}


def _extract_api_body(body):
    """Estrae la risposta API: oggetto JSON intero oppure streaming SSE accumulato."""
    if not body or not body.strip():
        raise ValueError("risposta vuota dal router")
    prima = next((r.strip() for r in body.splitlines() if r.strip()), "")
    if prima.startswith("data:"):
        out = _sse_answer(body)
        if not _risposta_testo(out):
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


def _risposta_testo(out):
    """Testo utile della risposta. I modelli reasoning (gpt-oss via router)
    possono lasciare "content" vuoto e scrivere tutto in "reasoning": lì dentro
    c'è il JSON, quindi va letto anche quello."""
    try:
        msg = out["choices"][0].get("message") or {}
    except (KeyError, IndexError, TypeError):
        return ""
    for campo in ("content", "reasoning"):
        txt = msg.get(campo)
        if isinstance(txt, str) and txt.strip():
            return txt
    return ""


def _dettagli_risposta(out):
    """(finish_reason, token di uscita) per log e diagnosi."""
    try:
        ch = out["choices"][0]
    except (KeyError, IndexError, TypeError):
        return None, None
    return ch.get("finish_reason"), (out.get("usage") or {}).get("completion_tokens")


def _ripara_json(txt):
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
    if not isinstance(obj, dict) or not obj.get("moduli"):
        raise ValueError("JSON troncato senza moduli recuperabili")
    return obj


# Parametri LLM tarati sulle rotte gratuite del router: una richiesta enorme
# (prompt lungo + tetto output alto) viene rifiutata con 503/429 e la fase LLM
# finisce in timeout. Sovrascrivibili da config.json.
LLM_REQUEST_TIMEOUT = int(CONFIG.get("llm_timeout", 120))    # secondi per singola richiesta
LLM_TOTAL_DEADLINE = int(CONFIG.get("llm_deadline", 240))    # secondi totali per la fase LLM
LLM_MAX_TOKENS = int(CONFIG.get("llm_max_tokens", 8000))     # tetto output per richiesta
LLM_PARALLEL = max(1, int(CONFIG.get("llm_parallel", 4)))    # attività generate in parallelo
# "due_fasi" = scheletro + attività modulo per modulo (regge i tetti di token
# delle rotte gratuite); "unica" = una sola richiesta con il pacchetto completo.
LLM_MODO = str(CONFIG.get("llm_modo", "due_fasi")).lower()

# Rotte risultate non disponibili (cooldown/quota) durante la build corrente:
# ritentarle a ogni modulo costa minuti di attesa senza possibilità di riuscita.
# `set` e `dict` non sono thread-safe: i worker LLM e i modelli Whisper
# li toccano in parallelo (aggiunte e letture si sovrappongono).
# Non porta a corruzione, ma perde scritture.
_LLM_MORTE = set()
_LLM_MORTE_LOCK = threading.Lock()


def _llm_headers():
    h = {"Content-Type": "application/json"}
    if LLM_API_KEY:
        h["Authorization"] = f"Bearer {LLM_API_KEY}"
    return h


def _llm_richiesta(payload, timeout=None):
    """POST a /chat/completions con lettura della risposta (JSON o streaming)."""
    req = urllib.request.Request(
        f"{LLM_URL}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers=_llm_headers())
    with urllib.request.urlopen(req, timeout=timeout or LLM_REQUEST_TIMEOUT) as r:
        return _extract_api_body(r.read().decode("utf-8", "replace"))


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


def _llm_json(prompt, models, max_tokens=None, timeout=None):
    """Chiama i modelli in catena finché una risposta è un JSON valido.

    Salta le rotte già risultate non disponibili (cooldown del router: minuti)
    e, dopo un errore di rete/HTTP, non ritenta la stessa rotta senza
    response_format: raddoppierebbe l'attesa senza cambiare l'esito."""
    ultimo = None
    t0 = time.time()
    attempt = 0
    while time.time() - t0 < LLM_TOTAL_DEADLINE:
        attempt += 1
        for model in models:
            if model in _LLM_MORTE:
                continue
            if time.time() - t0 > LLM_TOTAL_DEADLINE:
                break
            print(f"  LLM tentativo {attempt}: modello {model}…", flush=True)
            payload = {"model": model, "temperature": 0.3,
                       "max_tokens": max_tokens or LLM_MAX_TOKENS,
                       "messages": [{"role": "system", "content": "Rispondi SOLO con JSON valido."},
                                    {"role": "user", "content": prompt}]}
            for use_rf in ((True, False) if attempt == 1 else (False,)):
                p = dict(payload)
                if use_rf:
                    p["response_format"] = {"type": "json_object"}
                t_req = time.time()
                out = None
                try:
                    out = _llm_richiesta(p, timeout=timeout)
                    content = _risposta_testo(out)
                    if not content.strip():
                        raise ValueError("risposta senza contenuto (content e reasoning vuoti)")
                    try:
                        return parse_json(content), model
                    except ValueError:
                        # tetto di token raggiunto: si recupera il recuperabile
                        obj = _ripara_json(content)
                        print("  JSON troncato: riparato e accettato", flush=True)
                        return obj, model
                except Exception as e:  # noqa: BLE001
                    ultimo = e
                    fin, tok = _dettagli_risposta(out) if out else (None, None)
                    extra = f", finish={fin}" if fin else ""
                    if tok:
                        extra += f", tok={tok}"
                    print(f"  scarto {model} in {time.time() - t_req:.0f}s{extra}: "
                          f"{str(e)[:110]}", flush=True)
                    if not isinstance(e, ValueError) and _rotta_morta(str(e)):
                        with _LLM_MORTE_LOCK:
                            _LLM_MORTE.add(model)
                        print(f"  rotta {model} non disponibile: la salto nei tentativi successivi",
                              flush=True)
                        break
                    if _errore_trasporto(str(e)) or not _is_retryable(str(e)):
                        break
        if _LLM_MORTE and len(_LLM_MORTE) >= len(models):
            raise RuntimeError("tutte le rotte LLM non disponibili o in cooldown "
                               f"({', '.join(sorted(_LLM_MORTE))}): {ultimo}")
        if time.time() - t0 < LLM_TOTAL_DEADLINE:
            _jitter_sleep(min(2 * attempt, 10))
    raise RuntimeError(f"LLM non disponibile entro {LLM_TOTAL_DEADLINE}s: {ultimo}")


def _llm_attivita_moduli(struct, testo, regole, profilo, models):
    """Genera le attività modulo per modulo, in parallelo.

    Una richiesta unica con tutti i moduli e tutte le attività supera il tetto
    di token di molte rotte gratuite: il modello risponde troncato (o con un
    solo modulo) e la risposta va buttata. Chiedendo le attività di UN modulo
    per volta ogni risposta resta piccola e completa; le chiamate viaggiano in
    parallelo, quindi il tempo complessivo non cresce. Se un modulo fallisce,
    la lezione resta valida senza quelle attività."""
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
            att, _m = _llm_json(prompt, models, max_tokens=min(LLM_MAX_TOKENS, 4000))
        except Exception as e:  # noqa: BLE001
            print(f"  attività modulo {posizione + 1} non generate: {str(e)[:80]}", flush=True)
            return
        # successo parziale persiste: un retry non rifà i moduli già OK
        if key:
            _llm_cache_put_raw(key, {"att": att})
        for campo in campi:
            if att.get(campo) not in (None, [], ""):
                modulo[campo] = att[campo]

    with ThreadPoolExecutor(max_workers=LLM_PARALLEL) as pool:
        list(pool.map(lambda p: una(*p), list(enumerate(moduli))))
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


def llm_structure(ext, use_cache=True, profilo=None):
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
    catena = CONFIG.get("llm_modelli_fallback")
    if not isinstance(catena, list) or not catena:
        catena = ["groq/openai/gpt-oss-120b", "comboact"]
    models = []
    for m in [LLM_MODEL or pick_model(), *catena]:
        if m and m not in models:
            models.append(m)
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
    struct, modello = _llm_json(prompt, models)
    struct.setdefault("moduli", [])
    if not struct.get("titolo"):
        struct["titolo"] = ext["title"]
    _check_struct(struct)
    nm = len(struct.get("moduli", []))
    if nm < nmin:
        try:
            struct = _complete_modules(testo, struct, nmin, profilo)
            nm = len(struct.get("moduli", []))
        except Exception:  # noqa: BLE001
            pass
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


def _llm_cache_key(ext, profilo=None):
    """Chiave: hash del testo appiattito + parametri che influenzano il prompt
    (modello, URL del router, numero moduli, limite contesto, profilo)."""
    txt = _flatten(ext)
    p = profilo if isinstance(profilo, dict) else {}
    payload = "\x1f".join([
        txt, LLM_URL, str(LLM_MODEL or ""),
        str(MIN_MODULI), str(MAX_MODULI), str(FLATTEN_LIMIT),
        str(p.get("durata", "")), str(p.get("livello", "")), str(p.get("obiettivo", "")),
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
        CACHE_VERSION + "|att",
    ])
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _llm_cache_get_raw(key):
    try:
        return json.loads((LLM_CACHE_DIR / f"{key}.json").read_text(encoding="utf-8"))
    except Exception:
        return None


def _llm_cache_put_raw(key, data):
    try:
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


def fallback_structure(ext):
    """Senza LLM: moduli dai titoli delle sezioni, senza quiz (lezione ridotta)."""
    moduli = []
    for i, s in enumerate(ext["sections"]):
        tit = s["heading"] or f"Sezione {i + 1}"
        paras = s["paras"] or ["Contenuto della sezione."]
        # flashcards di riserva: dal titolo e dai primi punti della sezione
        fc = []
        for j, p in enumerate(paras[:2]):
            pw = p.strip().split()
            if len(pw) >= 3:
                fc.append({"termine": (tit if j == 0 else " ".join(pw[:4])).strip()[:40],
                           "definizione": p.strip()[:110]})
        moduli.append({
            "titolo": tit[:60], "testo": " ".join(paras)[:900],
            "punti": [p[:140] for p in paras[:5]],
            "keywords": [], "frase_chiave": tit[:55],
            "narrazione": " ".join(paras)[:300] or f"Parliamo di {tit}.",
            "quiz_narrazione": f"Ora verifica le tue conoscenze sulla sezione {i + 1}.",
            "quiz": None, "abbinamenti": [], "flashcards": fc,
        })
    return {"titolo": ext["title"], "sottotitolo": "Percorso interattivo basato sul documento.",
            "intro": f"Benvenuti. In questo percorso esploreremo {ext['title']}.",
            "outro": "Hai completato il percorso: ricorda i concetti principali.",
            "citazione": "La conoscenza cresce quando la condividi e la verifichi.",
            "moduli": [{**m, "vero_falso": [], "sequenza": None, "compila": [],
                        "scenari": None, "errori": [], "classificazione": None,
                        "workbook": []} for m in moduli]}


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


def _define_keyword(kw, m):
    """Definizione REALE di una keyword: la prima frase di testo/punti/narrazione
    del modulo che la contiene (niente definizioni inventate). Ritorna None se
    il modulo non la definisce davvero."""
    kwl = kw.lower()
    if len(kw) < 3:
        return None
    corpus = [m.get("testo") or "", m.get("narrazione") or ""] + list(m.get("punti") or [])
    for para in corpus:
        for sent in re.split(r"(?<=[.!?])\s+", str(para)):
            s = sent.strip()
            if len(s) >= 40 and kwl in s.lower():
                return s[:180]
    return None


def build_glossary(moduli):
    """Glossario strutturato per modulo: [{"modulo": titolo, "slide": None,
    "terms": [{"t": termine, "d": definizione}, ...]}, ...].

    Priorità definizioni: flashcards/abbinamenti dell'LLM, poi frase reale del
    modulo che contiene la keyword. Le keyword senza definizione vera vengono
    SCARTATE (meglio un glossario corto e affidabile che voci inventate).
    Termini ordinati alfabeticamente dentro ogni gruppo."""
    groups = []
    seen = set()
    for mi, m in enumerate(moduli):
        i = mi
        title = (m.get("titolo") or f"Modulo {i + 1}")[:80]
        terms, local = [], set()
        for fc in (m.get("flashcards") or [])[:3]:
            if isinstance(fc, dict) and fc.get("termine") and fc.get("definizione"):
                k = str(fc["termine"]).strip()
                if k and k.lower() not in seen and k.lower() not in local:
                    seen.add(k.lower()); local.add(k.lower())
                    terms.append({"t": k, "d": str(fc["definizione"])[:180]})
        for ab in (m.get("abbinamenti") or [])[:2]:
            if isinstance(ab, dict) and ab.get("termine") and ab.get("definizione"):
                k = str(ab["termine"]).strip()
                if k and k.lower() not in seen and k.lower() not in local:
                    seen.add(k.lower()); local.add(k.lower())
                    terms.append({"t": k, "d": str(ab["definizione"])[:180]})
        for kw in (m.get("keywords") or [])[:4]:
            k = str(kw).strip().strip(",;.")
            if not k or k.lower() in seen or k.lower() in local:
                continue
            d = _define_keyword(k, m)
            if d:
                seen.add(k.lower()); local.add(k.lower())
                terms.append({"t": k, "d": d})
        if terms:
            terms.sort(key=lambda t: t["t"].lower())
            # `mod_idx` = indice del MODULO. Prima mancava e il link alla slide
            # usava l'indice del GRUPPO: se il modulo 0 non produceva termi,
            # gloss[0] (che è il modulo 1) veniva linkato alla slide del
            # modulo 0. Vale anche per il troncamento a 8 gruppi.
            groups.append({"modulo": title, "mod_idx": mi, "slide": None, "terms": terms[:6]})
    return groups[:8]


def glossary_term_count(groups):
    return sum(len(g.get("terms", [])) for g in groups)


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


def build_slides(struct, draft=False, profilo=None):
    """Costruisce le slide CON la narrazione dentro: audio sincronizzato per costruzione.
    Ogni slide = un passaggio del percorso; la voce legge esattamente ciò che si vede."""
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
    if draft:
        blocks.insert(0, {"banner": "BOZZA generata senza 9router: quiz e abbinamenti da completare"})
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


# ================================================================== 4. audio + VTT

# ---------------------------------------------------------------- motore TTS
# Motore primario: edge-tts (voci neurali Microsoft, alta qualità, word boundary
# reali per sottotitoli sincronizzati). Serve la connessione; offline si ripiega
# su Piper locale, infine sul silenzio (l'audio non è mai assente).
EDGE_VOICE = CONFIG.get("edge_voice", "it-IT-GiuseppeMultilingualNeural")
EDGE_RATE = CONFIG.get("edge_rate", "-4%")
EDGE_BITRATE = f"{int(CONFIG.get('audio_bitrate', 96))}k"  # post-produzione a 44.1 kHz
# Voce secondaria per le DOMANDE (voci alternate): se configurata (es.
# "it-IT-ElsaNeural"), i passaggi di verifica usano una voce diversa da quella
# della narrazione: la lezione suona come un dialogo tra due voci.
EDGE_VOICE_Q = (CONFIG.get("edge_voice_domande") or "").strip()
_TTS_Q_HINTS = ("?", "verifica", "domanda", "quiz", "abbina", "mettiti alla prova",
                "ordina", "trascina", "scegli", "classifica", "giudica", "sfida")


def voice_for_text(text):
    """Voce edge per questo testo: la voce 'domande' se configurata e il testo
    lo suggerisce (punto interrogativo o verbi di verifica), altrimenti la voce
    principale della narrazione. Con Piper/silenzio non cambia nulla."""
    if EDGE_VOICE_Q and EDGE_VOICE_Q != EDGE_VOICE:
        t = (text or "").strip().lower()
        if t.endswith("?") or any(h in t for h in _TTS_Q_HINTS):
            return EDGE_VOICE_Q
    return EDGE_VOICE


def _ffmpeg_probe(path):
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True, text=True, timeout=15)
        return float(probe.stdout.strip())
    except Exception:
        return None


def _atomic_write_bytes(path, data):
    import tempfile as _tf
    fd, tmp = _tf.mkstemp(dir=str(path.parent), prefix="." + path.name + ".", suffix=".tmp")
    try:
        os.write(fd, data)
    finally:
        os.close(fd)
    os.replace(tmp, path)


def _polish_mp3(src, bitrate="96k"):
    """Post-produzione ffmpeg: loudness uniforme tra le slide (niente salti di
    volume), micro-fade d'ingresso anti-pop e rimux a 44.1 kHz. Se ffmpeg manca
    il file resta com'è: nessun fallimento."""
    if not _ffmpeg_ok():
        return False
    try:
        import tempfile as _tf2
        fd2, tmp = _tf2.mkstemp(dir=str(src.parent), prefix="." + src.name + ".pol.", suffix=".mp3")
        os.close(fd2)
        tmp = Path(tmp)
        try:
            Path(tmp).unlink(missing_ok=True)
        except OSError:
            pass
        filt = _filtro_loudnorm()
        if AUDIO_DUAL_PASS:
            # Dual-pass: misura poi applica (qualità superiore, ~2x tempo)
            meas = subprocess.run(
                ["ffmpeg", "-y", "-i", str(src), "-af",
                 f"loudnorm=I={AUDIO_LUFS:g}:TP={AUDIO_TRUE_PEAK:g}:"
                 f"LRA={AUDIO_LRA:g}:print_format=json",
                 "-f", "null", "-"],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                text=True, timeout=120, check=False)
            m = re.search(r"\{[^}]*measured_[^}]+\}", meas.stderr or "", re.S)
            if m:
                try:
                    vals = json.loads(m.group(0))
                    filt = _filtro_loudnorm({
                        "measured_I": vals["measured_I"],
                        "measured_TP": vals["measured_TP"],
                        "measured_LRA": vals["measured_LRA"],
                        "measured_thresh": vals["measured_thresh"],
                        "offset": vals.get("target_offset", 0)})
                except Exception:
                    pass
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(src), "-af", filt,
             "-ar", "44100", "-codec:a", "libmp3lame", "-b:a", bitrate,
             str(tmp)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=120, check=False)
        if tmp.exists() and tmp.stat().st_size > 1000:
            os.replace(tmp, src)
            return True
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    except Exception:
        pass
    return False


def _try_edge_tts(text, mp3_path, voice=None):
    """Sintesi con edge-tts. Ritorna (ok, words, retryable).

    `voice` permette la voce secondaria (voci alternate per le domande).
    `retryable` è restituito invece di essere appeso come attributo della
    funzione: i worker TTS sono thread paralleli e un attributo condiviso
    faceva sì che il thread B dicesse al thread A di non ritentare (401 su una
    voce) o il contrario, rendendo il comportamento non deterministico.
    """
    try:
        import asyncio
        import edge_tts

        async def _run():
            comm = edge_tts.Communicate(text, voice or EDGE_VOICE, rate=EDGE_RATE,
                                        boundary="WordBoundary")
            mp3 = bytearray()
            words = []
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    mp3.extend(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    words.append((chunk["offset"] / 1e7,
                                  (chunk["offset"] + chunk["duration"]) / 1e7,
                                  chunk["text"]))
            return bytes(mp3), words

        mp3, words = asyncio.run(_run())
        if len(mp3) > 1000:
            _atomic_write_bytes(mp3_path, mp3)
            return True, words, True
        return False, [], True
    except Exception as e:  # noqa: BLE001
        print(f"  edge-tts non disponibile ({str(e)[:80]})", flush=True)
        return False, [], _is_retryable(str(e))


_PIPER = None
_PIPER_LOCK = threading.Lock()


def _piper_voice():
    """PiperVoice caricato UNA volta per processo (singleton thread-safe).

    Prima il modello ONNX (~60 MB) veniva ricaricato per ogni slide: 30 slide
    = 15-60 secondi sprecati. E Piper è il fallback di edge-tts, quindi il
    caricamento avveniva proprio quando la rete era giù, cioè nel momento
    peggiore. In più `sys.path.insert` duplicava la stessa voce a ogni traccia.
    """
    global _PIPER
    with _PIPER_LOCK:
        if _PIPER is None:
            p = str(BASE / ".tools" / "piper")
            if p not in sys.path:
                sys.path.insert(0, p)
            from piper.voice import PiperVoice
            _PIPER = PiperVoice.load(str(VOICE))
    return _PIPER


def _try_piper(text, mp3_path):
    """Fallback locale: Piper + ffmpeg in mp3. Ritorna (ok, words=[])."""
    try:
        voice = _piper_voice()
        wav = mp3_path.with_suffix(".tmp.wav")
        ok = False
        for _ in (1, 2):
            try:
                with wave.open(str(wav), "wb") as f:
                    voice.synthesize_wav(text, f)
                if wav.exists() and wav.stat().st_size > 1000:
                    ok = True
                    break
            except Exception:
                try:
                    wav.unlink()
                except OSError:
                    pass
        if ok:
            if not _ffmpeg_ok():
                return False, []
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(wav), "-codec:a", "libmp3lame",
                 "-b:a", EDGE_BITRATE, "-ar", "44100", "-ac", "1", str(mp3_path)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=120, check=False)
            try:
                wav.unlink()
            except OSError:
                pass
            return mp3_path.exists() and mp3_path.stat().st_size > 1000, []
    except Exception as e:  # noqa: BLE001
        print(f"  piper non disponibile ({str(e)[:80]})", flush=True)
    return False, []


# ----------------------------------------------------------------- testo parlato
# Sigle e abbreviazioni che il TTS leggerebbe male ("es." -> "e s"...) e
# ritocchi di prosodia: il testo pulito rende la voce molto più naturale.
_TTS_ABBR = {
    "es.": "esempio", "etc.": "eccetera", "ecc.": "eccetera",
    "art.": "articolo", "artt.": "articoli", "par.": "paragrafo",
    "parr.": "paragrafi", "cap.": "capitolo", "nr.": "numero",
    "n.": "numero", "nn.": "numeri", "pag.": "pagina", "pagg.": "pagine",
    "cfr.": "confronta", "vs.": "contro", "e.g.": "ad esempio",
    "i.e.": "cioè", "prof.": "professore", "dott.": "dottore",
    "dott.ssa": "dottoressa", "d.ssa": "dottoressa",
    "avv.": "avvocato", "ing.": "ingegnere",
}


def _tts_text(raw):
    """Testo ripulito per la sintesi: niente abbreviazioni/sigle leggibili male,
    punteggiatura di pausa normalizzata, niente spazi doppi. È questo testo
    (più pulito) che viene letto e i cui timing sono sincronizzati."""
    t = (raw or "").strip()
    t = (t.replace("\u2019", "'").replace("\u2018", "'")
         .replace("\u201c", '"').replace("\u201d", '"'))
    for abbr, full in _TTS_ABBR.items():
        pat = r"(?<![A-Za-zÀ-ÿ])" + re.escape(abbr) + r"(?![A-Za-zÀ-ÿ])"
        t = re.sub(pat, full, t, flags=re.IGNORECASE)
    t = t.replace("…", ".").replace("...", ".").replace("—", ", ")
    # simboli: il TTS li salta o li legge male
    t = (t.replace("%", " percento").replace("€", " euro")
          .replace("&", " e ").replace("→", " porta a")
          .replace("≥", " uguale o maggiore di ")
          .replace("≤", " uguale o minore di "))
    t = re.sub(r"\s+([.,;:!?])", r"\1", t)   # niente spazio prima della punteggiatura
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip()


def _weighted_words(text, dur):
    """Timing parole stimati quando l'engine non fornisce i word boundary:
    ogni parola pesata sulla lunghezza, distribuite sulla durata reale."""
    ws = (text or "").split()
    if not ws:
        return []
    weights = [max(len(w) + 2, 3) for w in ws]
    wsum = sum(weights) or 1
    cur = 0.0
    words = []
    for wi, w in enumerate(ws):
        d = max(dur * weights[wi] / wsum, 0.12)
        end = min(cur + d, dur) if wi < len(ws) - 1 else dur
        words.append((cur, end, w))
        cur = end
    return words


def _silent_mp3(path, seconds):
    """Ultimo recurso: mp3 silenzioso (l'audio non è mai assente)."""
    if not _ffmpeg_ok():
        # Senza ffmpeg: placeholder minimo (verrà stimata la durata)
        path.write_bytes(b"\x00" * 2048)
        return
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
             "-t", str(max(1.0, seconds)), "-codec:a", "libmp3lame", "-b:a", "32k",
             str(path)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=60, check=False)
    except Exception:
        pass


def _cache_key_audio(text, voice):
    """Chiave della cache audio: hash di tutto cio' che cambia l'audio."""
    return hashlib.sha1(
        f"{CACHE_VERSION}|edge|{voice}|{EDGE_RATE}|{EDGE_BITRATE}|{text}".encode("utf-8")
    ).hexdigest()


def _salva_in_cache_audio(mp3, text, voice, words, cached_mp3, cached_meta):
    """Mette una traccia in cache e restituisce la durata (0 se non nota).

    Era scritto identico in due punti (generate_audio e regen_slide_audio), con
    il rischio che le due copie divergessero: infatti `regen_slide_audio`
    usava EDGE_VOICE invece della voce alternativa, e la cache salvata con
    quell'hash non veniva piu' riusata da nessuno.

    Ritorna anche la durata, che viene salvata a fianco dei word boundary:
    cosi' la build successiva evita un ffprobe per traccia (50-120 ms seriali
    ciascuno su Windows, ~2 s su 30 slide).
    """
    import tempfile as _tf
    try:
        # scrittura atomica con nome unico: piu' worker scrivono in parallelo
        fd_c, p_c = _tf.mkstemp(dir=str(CACHE), prefix=".cache-", suffix=".mp3")
        os.close(fd_c)
        Path(p_c).unlink(missing_ok=True)
        shutil.copyfile(mp3, p_c)
        os.replace(p_c, cached_mp3)
        dur = _ffmpeg_probe(mp3) or 0.0
        write_text_atomic(cached_meta, json.dumps(
            {"words": words, "dur": round(dur, 3)}, ensure_ascii=False))
        return dur
    except OSError:
        return 0.0


def _sintetizza(mp3, text, voice, _track_una_corretta=None):
    """Cascata TTS completa: edge-tts (con retry) -> Piper -> silenzio.

    Ritorna (engine, words). Unica implementazione: prima la sequenza era
    scritta tre volte (generate_audio, regen_slide_audio, e la forma ridotta
    del reaudio), e ogni copia aveva la sua variante di bug.
    """
    ok, words = False, []
    # retry con backoff + jitter: solo errori transienti (timeout/429/5xx)
    for attempt in range(TTS_RETRIES + 1):
        ok, words, retryable = _try_edge_tts(text, mp3, voice)
        if ok:
            break
        if not retryable:
            break  # 401/403/voce errata: inutile riprovare
        if attempt < TTS_RETRIES:
            _jitter_sleep(2 * (attempt + 1))
    if ok:
        return "edge", words
    ok, words = _try_piper(text, mp3)
    if ok:
        return "piper", words
    _silent_mp3(mp3, _durata_stimata_slide(text))
    return "silenzio", []


def generate_audio(out_dir, slides):
    """Audio per OGNI slide, motore a cascata edge-tts -> Piper -> silenzio.
    Durata misurata con ffprobe; word boundary reali dall'engine quando dati,
    altrimenti pesati sulla durata reale. Cache per testo+voce.
    Ritorna (n_cached, durate): le durate misurate vengono riusate dalla
    validazione per evitare una seconda chiamata ffprobe per ogni traccia."""
    AUDIO = out_dir / "assets" / "audio"
    AUDIO.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)

    cached = 0
    durations = {}
    todo = []   # (i, text, mp3, cached_mp3, cached_meta) da sintetizzare
    engines = {}
    for i, s in enumerate(slides):
        # _tts_text fa 24 re.sub: calcolato UNA volta e riusato da audio,
        # durata e sottotitoli (prima tre volte per slide)
        text = _tts_text(s.get("narration")) or "Fine di questa parte."
        s["_spoken"] = text
        v = voice_for_text(text)   # voci alternate: la cache distingue per voce
        h = hashlib.sha1(
            f"{CACHE_VERSION}|edge|{v}|{EDGE_RATE}|{EDGE_BITRATE}|{text}".encode("utf-8")
        ).hexdigest()
        mp3 = AUDIO / f"narration-{i + 1:02d}.mp3"
        cached_mp3 = CACHE / f"{h}.mp3"
        cached_meta = CACHE / f"{h}.json"
        engines[i] = "cache"

        # una traccia in cache corrotta (0 byte, disco pieno, antivirus) veniva
        # propagata e non rimossa: la build restava rotta per SEMPRE, anche con
        # --force, perché l'hash riservava la stessa voce a ogni tentativo.
        if cached_mp3.exists() and cached_mp3.stat().st_size > 1000:
            try:
                shutil.copyfile(cached_mp3, mp3)
            except OSError:
                todo.append((i, text, mp3, cached_mp3, cached_meta))
                engines[i] = "rigenerato"
                continue
            _words = []
            _dur = 0.0
            if cached_meta.exists():
                try:
                    meta = json.loads(cached_meta.read_text(encoding="utf-8"))
                    _words = [tuple(w) for w in meta.get("words", [])]
                    _dur = float(meta.get("dur") or 0.0)
                except Exception:
                    _words, _dur = [], 0.0
            s["_words"] = _words
            # la durata è in cache: niente ffprobe sulle voci riusate
            if _dur > 0:
                durations[i] = round(_dur, 2)
            cached += 1
        else:
            if cached_mp3.exists():
                try:      # auto-guarigione: voce corrotta -> si rifà
                    cached_mp3.unlink()
                except OSError:
                    pass
            todo.append((i, text, mp3, cached_mp3, cached_meta))

    if todo:
        # sintesi IN PARALLELO: edge-tts è un servizio di rete, poche richieste
        # insieme accorciano molto il tempo totale; la cascata di fallback
        # (edge -> Piper -> silenzio) resta identica per ogni traccia.

        def _track(item):
            # Un'eccezione non prevista in un worker PROPAGAVA al primo
            # `pool.map` e uccideva l'intera build dopo 29 tracce su 40 gia'
            # sintetizzate. Qui ogni traccia e' isolata: peggio una slide
            # muta, che le altre 39.
            try:
                return _track_sintetizza(item)
            except Exception as e:  # noqa: BLE001
                print(f"  slide {item[0] + 1}: sintesi fallita ({str(e)[:70]}), uso silenzio",
                      flush=True)
                try:
                    _silent_mp3(item[2], _durata_stimata_slide(item[1]))
                except Exception:
                    pass
                return item, "silenzio", [], 0.0

        def _track_sintetizza(item):
            i, text, mp3, cached_mp3, cached_meta = item
            voice = voice_for_text(text)
            engine, words = _sintetizza(mp3, text, voice)
            if engine == "silenzio":
                return item, engine, words
            # post-produzione: loudness uniforme tra le slide + fade + 44.1 kHz
            _polish_mp3(mp3, EDGE_BITRATE)
            dur = _salva_in_cache_audio(mp3, text, voice, words, cached_mp3, cached_meta)
            return item, engine, words, dur

        workers = min(TTS_WORKERS, len(todo))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for (i, text, mp3, _cm, _cj), engine, words, dur in pool.map(_track, todo):
                engines[i] = engine
                slides[i]["_words"] = words
                if dur > 0:
                    durations[i] = round(dur, 2)
                if engine == "silenzio":
                    print(f"  ⚠ slide {i + 1}: audio sostituito da silenzio", flush=True)
                else:
                    print(f"  sintesi slide {i + 1} [{engine}] ok", flush=True)

    for i, s in enumerate(slides):
        # riusa il testo già ripulito (era ricalcolato qui per la terza volta)
        text = s.get("_spoken") or _tts_text(s.get("narration")) or "Fine di questa parte."
        mp3 = AUDIO / f"narration-{i + 1:02d}.mp3"
        words = s.pop("_words", [])
        engine = engines.get(i, "?")

        dur = durations.get(i) or _ffmpeg_probe(mp3)
        if not dur or dur <= 0:
            dur = _durata_stimata_slide(text)
        durations[i] = round(dur, 2)
        # timing parole: reali se l'engine li ha forniti, altrimenti pesati
        if not words:
            words = _weighted_words(text, dur)
        s["audio"] = f"./assets/audio/narration-{i + 1:02d}.mp3"
        s["duration"] = round(dur, 2)
        s["caption"] = f"./assets/captions/narration-{i + 1:02d}.vtt"
        s["words"] = [[round(a, 2), round(b, 2), t] for a, b, t in words]
        print(f"  audio {i + 1}/{len(slides)} [{engine}]: {dur:.1f}s — {text[:44]}…", flush=True)
    # cache: se supera il limite, elimina le voci più vecchie (mp3 + json)
    try:
        files = sorted(CACHE.glob("*.mp3"), key=lambda p: _safe_mtime(p))
        total = sum(_safe_size(f) for f in files) / 1048576
        if total > CACHE_MAX_MB:
            for f in files:
                if total <= CACHE_MAX_MB * 0.7:
                    break
                sz = _safe_size(f) / 1048576
                try:
                    f.unlink()
                    f.with_suffix(".json").unlink(missing_ok=True)
                    # il contatore scende SOLO se il file e' davvero sparito:
                    # prima `total -= sz` stava fuori dal try, quindi un
                    # errore di cancellazione (file aperto, antivirus) lasciava
                    # la cache sopra il limite dichiarato
                    total -= sz
                except OSError:
                    pass
            print(f"  cache audio ridotta: ora ~{total:.0f} MB (limite {CACHE_MAX_MB} MB)")
    except Exception:
        pass
    return cached, durations


def _safe_mtime(p):
    """mtime di un file, 0 se non esiste piu'.

    Nella pulizia della cache un file puo' sparire fra la glob e la stat (le
    voci vengono cancellate dalla build precedente, altri thread generano):
    l'eccezione abortiva l'intera operazione di pulizia.
    """
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def _safe_size(p):
    """Dimensione di un file, 0 se non esiste piu'."""
    try:
        return p.stat().st_size
    except OSError:
        return 0


def vtt_ts(ts):
    """Timestamp WebVTT da secondi float: HH:MM:SS,mmm

    Aritmetica intera di proposito: `f"{ss:06.3f}"` arrotondava e poteva
    produrre "00:00:60,000" quando `ts % 60 >= 59.9995` — un timestamp
    INVALIDO secondo la spec. Con i boundary di edge-tts a 7 decimali e
    ~1500 parole per lezione la probabilità di un cue malformato per build
    era ~0,75 (una volta su due build).
    """
    ms = int(round(float(ts) * 1000))
    if ms < 0:
        ms = 0
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_vtt(out_dir, slides):
    """Sottotitoli parola-per-parola: usa i timing reali dell'engine
    (slide['words']) se presenti, altrimenti pesa le parole sulla durata."""
    CAP = out_dir / "assets" / "captions"
    CAP.mkdir(parents=True, exist_ok=True)

    fmt = vtt_ts

    for i, s in enumerate(slides):
        total = s.get("duration") or 1.0
        wdata = s.get("words") or []
        if wdata:
            lines = [(float(a), float(b), t) for a, b, t in wdata]
        else:
            # testo ripulito (quello realmente pronunciato), non quello grezzo:
            # altrimenti i sottotitoli mostravano "art." e "%" che la voce
            # non pronuncia mai, con un conteggio parole diverso
            lines = _weighted_words(s.get("_spoken") or s.get("narration") or " ", total)
        out = "WEBVTT\n\n" + "\n\n".join(
            f"{n}\n{fmt(a)} --> {fmt(b)}\n{t}" for n, (a, b, t) in enumerate(lines, 1))
        write_text_atomic(CAP / f"narration-{i + 1:02d}.vtt", out)


# ================================================================== 5. build
def _validate_audio(out_dir, slides, durations=None):
    """Controllo finale: ogni traccia deve esistere, essere leggibile e durare
    quanto dichiarato (tolleranza 0.6s). Le durate già misurate durante la
    sintesi (`durations`) evitano una seconda chiamata ffprobe per ogni file."""
    durations = durations or {}
    problems = []
    AUDIO = out_dir / "assets" / "audio"
    for i, s in enumerate(slides):
        mp3 = AUDIO / f"narration-{i + 1:02d}.mp3"
        if not mp3.exists() or mp3.stat().st_size < 1000:
            problems.append(f"slide {i + 1}: traccia audio assente o vuota")
            continue
        real = durations.get(i)
        if real is None:
            real = _ffmpeg_probe(mp3)
        if not real or real <= 0:
            problems.append(f"slide {i + 1}: traccia illeggibile (ffprobe)")
            continue
        declared = s.get("duration") or 0
        if declared and abs(real - declared) > 0.6:
            # la durata dichiarata è quella misurata: uno scarto grande indica
            # un file riscritto a metà generazione
            problems.append(f"slide {i + 1}: durata {real:.1f}s != dichiarata {declared:.1f}s")
    return problems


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
                    single=False, keep_folder=False, profilo=None, voce=None):
    """Avvia la generazione (con blocco anti-concorrenza: una alla volta).
    `path` può essere un file (.docx/.pdf/.txt/.md/.html) oppure un URL
    (sito web o video YouTube). no_cache=True salta la cache LLM.
    single=True: resta UN SOLO file HTML completo e la cartella temporanea
    viene rimossa (keep_folder=True la conserva).
    voce=False (default da config `voce`): nessuna sintesi audio, lezione di
    solo testo. profilo: dict {durata, livello, obiettivo} (validato)."""
    if not _lock_build():
        print(f"  ⚠ Un'altra generazione è già in corso ({LOCK.name} presente): salto {path}.")
        return None, False
    try:
        return _build_impl(path, force=force, bozza=bozza, no_cache=no_cache,
                           single=single, keep_folder=keep_folder, profilo=profilo,
                           voce=voce)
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
    return {"title": titolo_lezione, "sections": sections, "fonti": list(fonti)}


def build_from_sources(sources, force=False, bozza=False, no_cache=False,
                       single=False, keep_folder=False, profilo=None, voce=None):
    """UNA lezione che unisce il contenuto di piu' fonti (link o file).

    Usata dalla sezione "genera da link" del pannello quando gli indirizzi
    sono piu' di uno: i materiali vengono letti uno alla volta (cosi' il
    log dice quale link sta leggendo) e poi uniti in un solo documento.
    """
    sources = [str(s) for s in (sources or []) if str(s or "").strip()]
    if not sources:
        raise ValueError("Nessuna fonte da generare.")
    if not _lock_build():
        print(f"  ⚠ Un'altra generazione è già in corso ({LOCK.name} presente): "
              "salto la lezione multi-fonte.")
        return None, False
    try:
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
        return _build_impl(None, force=force, bozza=bozza, no_cache=no_cache,
                           single=single, keep_folder=keep_folder, profilo=profilo,
                           voce=voce, ext=est,
                           display=f"{len(estrazioni)} fonti ({etichette})")
    finally:
        try:
            from sources import set_transcription_progress
            set_transcription_progress(None)
        except Exception:
            pass
        _unlock_build()


PROGRESS_FILE = BASE / ".progress.json"


def _set_progress(fase, pct, extra=""):
    """Progress % reale della build (letto dal pannello via /api/progress).

    Scrittura atomica: il pannello lo legge ogni 2 s e un file troncato a
    metà faceva lampeggiare la barra ("inattiva") a ogni passaggio.
    """
    try:
        write_text_atomic(PROGRESS_FILE, json.dumps(
            {"fase": fase, "pct": pct, "extra": extra, "t": time.time()},
            ensure_ascii=False))
    except OSError:
        pass


def _complete_modules(testo, struct, nmin, profilo):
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
    for model in ([LLM_MODEL or pick_model(), "comboact"]):
        if not model:
            continue
        try:
            out = _llm_richiesta({"model": model, "temperature": 0.3,
                                  "max_tokens": LLM_MAX_TOKENS,
                                  "messages": [{"role": "user", "content": mini_prompt}]})
            testo_risposta = _risposta_testo(out)
            try:
                add = parse_json(testo_risposta)
            except ValueError:
                add = _ripara_json(testo_risposta)
            for m in add.get("moduli", [])[:need]:
                if isinstance(m, dict) and m.get("titolo"):
                    struct.setdefault("moduli", []).append(m)
            _check_struct(struct)
            print(f"  retry parziale ok: ora {len(struct['moduli'])} moduli", flush=True)
            return struct
        except Exception as e:  # noqa: BLE001
            print(f"  retry parziale fallito su {model}: {str(e)[:80]}", flush=True)
    return struct


def _build_impl(source, force=False, bozza=False, no_cache=False,
                single=False, keep_folder=False, profilo=None, ext=None, display=None,
                voce=None):
    log = setup_logging()
    if voce is None:
        # default del progetto semplificato: niente voce. `voce: true` in
        # config.json (o --con-voce da riga di comando) la riattiva.
        voce = bool(CONFIG.get("voce", True))
    voce = bool(voce)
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
    out_dir = BASE / f"{stem}_lesson"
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
    if bozza:
        print("[2/6] Modalità BOZZA: salto LLM, struttura dal docx (senza quiz).")
        struct, via_llm = fallback_structure(ext), False
    elif ensure_llm():
        print("[2/6] 9router raggiungibile: strutturazione contenuti (LLM)…")
        try:
            struct, _via = llm_structure(ext, use_cache=not no_cache, profilo=profilo)
            via_llm = True
            if _via == "cache":
                print("  (struttura dalla cache LLM: stessa fonte e modello)", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"  ⚠ LLM fallito ({str(e)[:120]}): uso struttura ridotta dal docx")
            struct, via_llm = fallback_structure(ext), False
    else:
        print(f"[2/6] ⚠ 9router non raggiungibile ({LLM_URL}). Uso struttura ridotta (senza quiz).")
        struct, via_llm = fallback_structure(ext), False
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
    slides = build_slides(struct, draft=not via_llm, profilo=profilo)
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

    audio_probs = []
    if voce:
        _set_progress("audio neurale", 70, f"{len(slides)} slide")
        print("[5/6] Audio neurale edge-tts per ogni slide (cache) + sottotitoli sincronizzati…")
        t_au = time.time()
        cached, measured = generate_audio(out_dir, slides)
        write_vtt(out_dir, slides)
        _times["audio"] = round(time.time() - t_au, 1)
        audio_probs = _validate_audio(out_dir, slides, measured)
        print(f"  cache audio: {cached}/{len(slides)} tracce riusate")
    else:
        # Modalità senza voce: niente TTS, niente ffmpeg, niente cache audio.
        # Le slide restano testo + attività, e il player nasconde i comandi
        # dell'audio e le funzioni che richiedono il server (timer/classifica).
        _set_progress("senza voce", 70, "salto la sintesi audio")
        print("[5/6] Voce disattivata: nessuna sintesi audio (lezione di testo).")

    data = {"titolo": struct["titolo"], "slides": slides, "profilo": profilo,
            "voce": voce, "classe": bool(CONFIG.get("classe", True))}
    # atomico + escape di U+2028/U+2029 (vedi dumps_js)
    write_text_atomic(out_dir / "lesson-data.js",
                      "window.LESSON_DATA = " + dumps_js(data) + ";\n")
    bust_cache(out_dir)   # versiona i riferimenti con l'hash dei file

    print("[6/6] Validazione…")
    ok, errs, stats = validate_lesson(out_dir, slides, voce=voce)
    errs.extend(audio_probs)   # problemi audio emersi dopo la sintesi
    print(f'Slide: {stats["slide"]} | Quiz: {stats["quiz"]} | V/F: {stats.get("vf", 0)} | '
          f'Sequenze: {stats.get("seq", 0)} | Compila: {stats.get("compila", 0)} | '
          f'Scenari: {stats.get("scenario", 0)} | Errori: {stats.get("errore", 0)} | '
          f'Matching: {stats["matching"]} | Flashcards: {stats.get("flashcards", 0)} | '
          f'Classifica: {stats.get("classifica", 0)} | Quaderno: {stats.get("workbook", 0)} | '
          f'Audio: {stats["audio"]}')
    if errs:
        print("ERRORI:")
        for e in errs:
            print(" -", e)
    else:
        print("VALIDAZIONE OK")
    _set_progress("validazione", 95)
    try:
        extra = None
        if not via_llm:
            extra = "BOZZA senza quiz: avvia 9router e rigenera per la versione completa."
        # livelli Bloom dichiarati per modulo (mostrati nel report al docente)
        stats["bloom_per_modulo"] = {i: v for i, v in enumerate(
            f"{i + 1}: {_bloom_valido(m.get('bloom')) or 'n.d.'}"
            for i, m in enumerate(moduli))}
        rub = bloom_rubric_text(profilo, stats)
        tempi = "Tempi fasi (s): " + ", ".join(f"{k}={v}" for k, v in _times.items())
        extra = ((extra + " ") if extra else "") + rub + " " + tempi
        write_report(out_dir, errs, stats, extra)
        print(f"  report scritto in {out_dir.name}/report.html")
        print(f"  {tempi}")
    except Exception:
        pass
    print(f"→ LEZIONE PRONTA: {out_dir}  ({time.time() - t0:.0f}s)\n")
    _set_progress("completata", 100, out_dir.name)
    if not ok:
        print("⚠ La lezione è stata generata ma la validazione ha segnalato problemi.\n")

    # modalità "file unico": esporta tutto (audio compreso) in un solo HTML
    # auto-contenuto e, se richiesto, rimuove la cartella temporanea
    if single:
        try:
            from export_single import export_single
            out_single = BASE / f"{out_dir.name.replace('_lesson', '')}_singola.html"
            export_single(out_dir, out_path=out_single)
            mb = out_single.stat().st_size / 1024 / 1024
            print(f"→ FILE UNICO PRONTO: {out_single} ({mb:.1f} MB — "
                  "ha tutto dentro: testi, attività, report)", flush=True)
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
    import tempfile as _tf
    from sources import extract_text_raw
    ext = extract_text_raw(text, title=title)
    stem = sanitize_stem(ext["title"])
    if not _lock_build():
        print("  ⚠ Un'altra generazione è già in corso: salto il testo incollato.")
        return None, False
    fd, tmp_name = _tf.mkstemp(dir=str(BASE), prefix=f"_incollato_{stem}_", suffix=".txt")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        return _build_impl(str(tmp), force=force, bozza=bozza, no_cache=no_cache,
                           single=single, keep_folder=keep_folder, profilo=profilo)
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
    """Anteprima veloce: solo struttura moduli/quiz, senza audio.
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
    if ensure_llm(timeout=15):
        try:
            struct, via = llm_structure(ext, use_cache=not no_cache, profilo=profilo)
            via = "cache LLM" if via == "cache" else "LLM 9router"
        except Exception as e:  # noqa: BLE001
            struct, via = fallback_structure(ext), f"fallback (LLM errore: {e})"
    else:
        struct, via = fallback_structure(ext), "fallback (9router non raggiungibile)"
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


def _find_9router_cli():
    import os
    appdata = os.environ.get("APPDATA", "")
    js = Path(appdata) / "npm" / "node_modules" / "9router" / "cli.js"
    if js.exists():
        return ["node", str(js)]
    exe = shutil.which("9router")
    if exe:
        return [exe]
    return None


def start_9router():
    cmd = _find_9router_cli()
    if not cmd:
        print("  ⚠ Comando 9router non trovato: avvialo manualmente (comando: 9router)")
        return False
    flags = ["-n", "--skip-update", "-t"]
    # NB: niente `shell=True`. Su Windows con shell=True la lista viene
    # passata a `cmd.exe /c`, e il percorso deriva da %APPDATA%: un valore
    # contenente `&` o `^` diventerebbe esecuzione di comandi arbitrari. Il
    # secondo giro con shell=True che c'era prima era anche inutile: il primo
    # tentativo (shell=False) e' quello corretto e, se fallisce, fallisce
    # anche l'altro.
    try:
        subprocess.Popen(cmd + flags, cwd=str(BASE),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         shell=False)
        return True
    except Exception as e:
        print(f"  ⚠ Impossibile avviare 9router: {e}")
        return False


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
    write_text_atomic(STATE, json.dumps(state, ensure_ascii=False, indent=1))


def watch():
    log = setup_logging()
    state = load_state()
    print("=" * 62)
    print("  OSSERVO LA CARTELLA: appena metti un file .docx qui")
    print("  parte automaticamente la generazione della lezione.")
    print("  (Ctrl+C per fermarmi — log in generazione.log)")
    print("=" * 62)
    log.info("watch avviato")
    while not ensure_llm():
        print("⏸ 9router non pronto: riprovo tra 10s… (Ctrl+C per uscire)")
        time.sleep(10)
    while True:
        try:
            docs = sorted(p for p in BASE.iterdir()
                          if p.suffix.lower() in SUPPORTED_EXT and p.is_file())
        except OSError as e:
            print(f"✗ scansione cartella fallita: {e}")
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


def regen_audio_lesson(lesson_dir):
    """Rigenera audio (voce/config correnti), sottotitoli e player di una lezione
    già generata, senza toccare la struttura dei contenuti (niente LLM).
    Protetto dal lock anti-concorrenza: niente collisioni con una build in corso."""
    if not _lock_build():
        print(f"  ⚠ Un'altra generazione è già in corso ({LOCK.name} presente): salto {lesson_dir}.")
        return
    try:
        _regen_audio_impl(lesson_dir)
    finally:
        _unlock_build()


def _regen_audio_impl(lesson_dir):
    out = Path(lesson_dir)
    js = out / "lesson-data.js"
    if not (out.exists() and js.exists()):
        print(f"  ⚠ {lesson_dir!r} non contiene una lezione generata (manca lesson-data.js).")
        return
    payload = json.loads(re.sub(r"^window\.LESSON_DATA\s*=\s*", "",
                                js.read_text(encoding="utf-8")).rstrip().rstrip(";"))
    slides = payload.get("slides") or []
    if not slides:
        print("  ⚠ lesson-data.js senza slide.")
        return
    t0 = time.time()
    print(f"\n=== RIGENERO AUDIO PER: {out.name} ({len(slides)} slide) ===")
    print(f"  voce: {EDGE_VOICE} @ {EDGE_RATE}")
    write_player(out, payload.get("titolo") or out.name, tema=CONFIG.get("theme", "dark"))
    cached, measured = generate_audio(out, slides)
    write_vtt(out, slides)
    audio_probs = _validate_audio(out, slides, measured)
    js.write_text("window.LESSON_DATA = " + dumps_js(payload) + ";\n", encoding="utf-8")
    bust_cache(out)   # versiona i riferimenti con l'hash dei file
    print(f"  cache: {cached}/{len(slides)} tracce riusate")
    ok, errs, stats = validate_lesson(out, slides)
    errs.extend(audio_probs)
    print(f"  VALIDAZIONE: {'OK' if ok and not audio_probs else 'PROBLEMI'}")
    if errs:
        for e in errs:
            print("  -", e)
    print(f"→ AUDIO + PLAYER AGGIORNATI ({time.time() - t0:.0f}s)\n")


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
    """Scrive lesson-data.js + bust cache (nessun TTS/LLM).

    Non riscrive il player: il CSS/JS del player viene scritto da `write_player`
    durante la build e da `regen_audio_lesson` durante il reaudio. Per le
    lezioni generate PRIMA di un aggiornamento di `tools/player_template.py` il
    rimedio è il pulsante "Aggiorna il player" del pannello (oppure
    `python rigenera_player.py`): senza, quelle lezioni continuano a servire la
    versione precedente.

    Scrittura atomica: se il processo muore a metà, il file precedente resta
    integro invece di essere troncato (una lezione troncata non si apre più e
    non è recuperabile, perché il file buono è già stato sovrascritto).
    """
    out = Path(out_dir)
    write_text_atomic(out / "lesson-data.js",
                      "window.LESSON_DATA = " + dumps_js(payload) + ";\n")
    bust_cache(out)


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
    """Valida una patch {title?, narration?, quiz?} per la slide index.
    Ritorna dict pulito {title?, narration?, quiz?} o solleva ValueError."""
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

    Senza, un reordino delle slide mentre un `reaudio` riscrive lo stesso
    lesson-data.js produce un lost update: il secondo scrittore sovrascrive
    le durate ricalcolate dall'altro e audio e testo finiscono disallineati.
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
        slides.insert(pos, {"title": t, "blocks": [{"h1": t}, {"p": n}], "narration": n,
                            "audio": None, "duration": 0})
        save_lesson(str(out), payload)
    return pos


def regen_slide_audio(lesson_dir, index):
    """Rigenera audio+VTT della SOLA slide `index` (voce/config correnti).
    Aggiorna duration/words in lesson-data.js. Ritorna (durata, engine)."""
    if not _lock_build():
        raise RuntimeError("Un'altra generazione è in corso: riprova dopo.")
    try:
        out, payload = load_lesson(lesson_dir)
        slides = payload["slides"]
        if not (0 <= index < len(slides)):
            raise ValueError(f"Slide {index} fuori range (0-{len(slides) - 1})")
        s = slides[index]
        text = _tts_text(s.get("narration")) or "Fine di questa parte."
        mp3 = out / "assets" / "audio" / f"narration-{index + 1:02d}.mp3"
        mp3.parent.mkdir(parents=True, exist_ok=True)
        # stessa voce di generate_audio: senza voice_for_text le domande
        # rigenerate usavano EDGE_VOICE invece della voce alternativa e la
        # cache salvata con quell'hash non veniva più riusata da nessuno.
        _voice = voice_for_text(text)
        engine, words = _sintetizza(mp3, text, _voice)
        if engine != "silenzio":
            _polish_mp3(mp3, EDGE_BITRATE)
            # stessa cache di generate_audio, stessa funzione: le due copie
            # erano gia' divergenti (questa usava la formula inline)
            _h = _cache_key_audio(text, _voice)
            _salva_in_cache_audio(mp3, text, _voice, words,
                                  CACHE / f"{_h}.mp3", CACHE / f"{_h}.json")
        dur = _ffmpeg_probe(mp3) or _durata_stimata_slide(text)
        if not words:
            words = _weighted_words(text, dur)
        s["duration"] = round(dur, 2)
        s["words"] = [[round(a, 2), round(b, 2), t] for a, b, t in words]
        # VTT della sola slide (stesso formato di write_vtt)
        cap_dir = out / "assets" / "captions"
        cap_dir.mkdir(parents=True, exist_ok=True)

        _fmt = vtt_ts

        lines = [(float(a), float(b), t) for a, b, t in s["words"]]
        vtt = "WEBVTT\n\n" + "\n\n".join(
            f"{n}\n{_fmt(a)} --> {_fmt(b)}\n{t}" for n, (a, b, t) in enumerate(lines, 1))
        write_text_atomic(cap_dir / f"narration-{index + 1:02d}.vtt", vtt)
        save_lesson(out, payload)
        return round(dur, 2), engine
    finally:
        _unlock_build()



# Alias storici: le funzioni non accettano solo .docx ma anche URL, PDF,
# .txt, .md, .html e audio. Il nome "docx" induceva a credere il
# contrario; gli alias restano per non rompere script esistenti.
build_from_docx = build_from_source
preview_from_docx = preview_from_source

def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    log = setup_logging()

    def need_file(p, label):
        f = Path(p)
        if not f.exists():
            print(f"✗ {label}: file non trovato: {p}")
            sys.exit(1)
        return f

    if len(args) >= 1 and args[0] == "watch":
        watch()
    elif len(args) >= 2 and args[0] == "build":
        src = args[1]
        if is_url(src):
            f = src
        else:
            f = need_file(args[1], "Genera lezione")
        try:
            def _opt(name):
                for a in sys.argv:
                    if a.startswith(name + "="):
                        return a.split("=", 1)[1]
                return None
            from common import normalize_profilo as _npc
            _cli_prof = _npc({"durata": _opt("--durata"), "livello": _opt("--livello"),
                              "obiettivo": _opt("--obiettivo")})
            build_from_source(f, force="--force" in sys.argv, bozza="--bozza" in sys.argv,
                            no_cache="--no-cache" in sys.argv,
                            single="--single" in sys.argv,
                            keep_folder="--keep-folder" in sys.argv,
                            profilo=_cli_prof,
                            voce=True if "--con-voce" in sys.argv else None)
        except Exception as e:  # noqa: BLE001
            print(f"✗ Generazione fallita: {e}")
            log.error(f"build {f if isinstance(f, str) else f.name}: {e}")
            sys.exit(1)
    elif len(args) >= 2 and args[0] == "reaudio":
        d = need_file(args[1], "Riaudio/riplayer")
        try:
            regen_audio_lesson(d)
        except Exception as e:  # noqa: BLE001
            print(f"✗ Riaudio fallito: {e}")
            log.error(f"reaudio {d.name}: {e}")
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
        runpy.run_path(str(BASE / "check_env.py"), run_name="__main__")
    else:
        print(__doc__)
        print("Esempi:")
        print("  python new_lesson.py watch")
        print("  python new_lesson.py build 02_Regolamento_IA_Revisionato.docx")
        print("  python new_lesson.py build https://it.wikipedia.org/wiki/Energia")
        print("  python new_lesson.py build https://www.youtube.com/watch?v=VIDEO_ID")
        print("  python new_lesson.py preview 02_Regolamento_IA_Revisionato.docx")
        print("  python new_lesson.py single <cartella_lesson>   # HTML unico, tutto incluso")
        sys.exit(1)


if __name__ == "__main__":
    main()
