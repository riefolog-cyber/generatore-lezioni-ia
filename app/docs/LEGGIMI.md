# Generatore lezioni — dal materiale alla lezione interattiva

Applicazione locale per il docente: carica un documento, un link, un testo o
un argomento e ottiene una lezione HTML interattiva (spiegazioni scritte,
attività con correzione automatica, punteggio e riepilogo finale).

## Avvio

Fai doppio clic su **`AVVIA.bat`** nella cartella principale del progetto.
Lo script:

1. crea o ripara l'ambiente `.venv` nella cartella principale (preferisce
   Python 3.15, altrimenti usa il `python` del PATH);
2. installa le dipendenze da `app/config/requirements.txt` alle versioni
   bloccate in `app/config/requirements.lock`;
3. avvia il pannello del docente e apre il browser;
4. attiva di default la **rete di classe** (`LEZIONI_LAN=1`), così PC e
   tablet sulla stessa Wi-Fi possono aprire le lezioni.

Per avviare solo in locale: imposta `LEZIONI_LAN=0` prima di lanciare lo
script. `LEZIONI_NO_BROWSER=1` avvia il server senza aprire il browser.

## Struttura del progetto

```
AVVIA.bat            unico file visibile in radice: avvia tutto
app/
  src/               pannello (panel.py), generazione (new_lesson.py), server (start_lesson.py)
  tools/             player, export, import, sicurezza, UI del pannello (panel_ui/)
  config/            requirements, requirements.lock (versioni bloccate), config.example.json, ruff.toml, mypy.ini
  docs/              questo file
  tests/             suite pytest
  lezioni/           lezioni generate (*_lesson/) e file unici (*_singola.html)
  logs/  stato/      log e file di stato runtime (creati all'avvio)
  config.json        configurazione locale (non finisce su GitHub)
```

## Il pannello del docente

La pagina mostra tre passi, nell'ordine:

1. **Genera la lezione** — quattro linguette: *Da file* (trascina qui
   documenti, immagini, presentazioni, EPUB o audio), *Da link* (siti e
   YouTube, anche più link per riga: diventano una sola lezione), *Da testo*
   (testo incollato, almeno 50 caratteri), *Da argomento* (descrizione breve
   espansa dal modello).
   Subito sotto le linguette si sceglie la **Durata** (Breve, Standard o
   Approfondita); accanto compare il tempo stimato in classe e un avviso per
   le combinazioni *Approfondita + Avanzato*. Livello, obiettivo,
   rigenerazione, file unico e trascrizione Whisper stanno in
   **Opzioni avanzate** (chiuse di default).
   **Anteprima prompt** mostra, senza chiamare il modello, quanto materiale
   entra nel prompt, i token stimati, le chiamate LLM e il tempo stimato.
   Se la stima supera 4 minuti il pannello chiede conferma prima di partire.
2. **Lezioni generate** — schede con **Apri**, **Mostra in classe** e menu
   **Azioni** (modifica slide, HTML singolo, ZIP, duplica, rinomina, archivia,
   elimina). La ricerca cerca nel titolo e nel contenuto. Archivio e file
   unici compaiono solo quando esistono.
3. **Condividi in classe** — QR e link per far aprire la lezione a tablet e
   telefoni sulla stessa Wi-Fi. Se la rete di classe non è attiva compare il
   pulsante **Riavvia per la classe**. **Scegli la lezione da mostrare**
   imposta la lezione condivisa: gli studenti la vedono intera.

Nell'indice delle lezioni (hub) il tasto `/` porta alla ricerca e **Invio**
apre la prima lezione trovata.

In fondo c'è il blocco chiuso **Strumenti tecnici e assistenza**:
ambiente e dipendenze, registro di generazione, impostazioni (porta, upload,
Whisper, IP fisso, PIN, cestino), modello LLM (scelta modello, probe, storici),
manutenzione (aggiorna player, cronologia, import ZIP, backup automatici
con **Ripristina backup**), diagnostica di rete, pulizia file temporanei e
cestino. Nel blocco del modello LLM c'è **Svuota cache LLM** con l'uso
corrente della cache.

### Sicurezza

- Le API `/api/*` rispondono solo dal PC del docente (loopback); dalla LAN si
  vedono unicamente indice e lezioni.
- Host e Origin vengono controllati contro DNS-rebinding e CSRF.
- Se impostato un PIN docente, serve per ogni operazione che modifica dati.
- I file del progetto (config, sorgenti, log) non vengono mai serviti.
- La condivisione in classe è consentita solo dal PC del docente.

### Cosa vedono gli studenti in classe (LAN)

Con `LEZIONI_LAN=1` (predefinito in `AVVIA.bat`) l'indice e le lezioni sono
raggiungibili da tablet e telefoni sulla stessa Wi-Fi; tutto il resto no.

- Gli studenti vedono l'indice (`/`) con l'elenco delle lezioni e possono
  aprire qualsiasi lezione dell'elenco, non solo quella scelta per la classe.
  La lezione scelta è evidenziata con «In classe».
- In una lezione il server serve solo i file del player (`index.html`,
  `main.css`, `main.js`, `lesson-data.js`, `manifest.json`, `sw.js`) e gli
  asset ammessi in `assets/` (audio, sottotitoli, immagini).
- `report.html` (le valutazioni del docente), il file `*_singola.html`, i
  materiali, `config.json`, sorgenti, log, stato e `.git` rispondono 404,
  anche dalla LAN.
- Le API `/api/*` (pannello, modifiche, upload, diagnostica) rispondono solo
  dal PC del docente (loopback). Un PIN docente, se attivo, protegge comunque
  ogni operazione che modifica dati.
- Per usare il PC solo in locale: `LEZIONI_LAN=0` prima di avviare.
- Se `lan_ip_fisso` è vuoto, l'IP mostrato è quello del PC sulla rete: chi è
  sulla stessa Wi-Fi lo può aprire. Durante la spiegazione conviene mostrare
  solo la lezione scelta.

## Generazione e LLM

La generazione richiede un LLM raggiungibile (predefinito 9Router locale su
`http://localhost:20128/v1`, modello `comboact`). I valori predefiniti in
`app/config/config.example.json` e in `tools/common.py` sono tarati sulle
rotte gratuite:

- `llm_timeout`: 240 s (valori ammessi 180–300)
- `llm_deadline`: 600 s
- `llm_parallel`: 2 richieste concorrenti (valori ammessi 1–3)
- `llm_reasoning_effort`: `low` (valori ammessi `low`, `medium`, `high`; riduce i tempi con i modelli che ragionano)
- `llm_disable_token_saver`: `true` (invia gli header `X-Token-Saver: off`; `token_saver` non viene messo nel body perché 9router lo rifiuta con HTTP 400. Se un router lo rifiuta, l'app ritenta senza il parametro e lo ricorda per le chiamate successive)
- `llm_modelli_fallback`: lista di modelli di riserva
- `llm_probe_timeout`: 12 s (minimo effettivo 10 s, con un nuovo tentativo su timeout)

Copia `app/config/config.example.json` in `app/config.json` per personalizzare
URL, modello, chiave o parametri. La configurazione locale non va su git.

Le attività di verifica sono pianificate per modulo in base al livello Bloom:
il prompt chiede solo i tipi previsti, con uno schema ridotto e un taglio
specifico per ogni modulo; ogni modulo riceve attività extra (3 per una
lezione breve, 4 standard, 5 approfondita), scelte lungo la lezione tra i 12
tipi previsti (vero/falso, compila il vuoto, sequenza, classificazione, trova
l'errore, scenario, flashcards, quaderno, scelta multipla con più risposte
corrette, trova l'intruso, trova la domanda, sondaggio di opinione) in modo
che non si ripetano tra moduli vicini e con al massimo 2 attività della stessa
famiglia per modulo, più una di riserva, con più elementi per esercizio. Il
report docente mostra la varietà: quanti tipi diversi compaiono nella lezione.
La correzione
mirata segnala anche affermazioni, frasi, termini, situazioni e domande
ripetute tra moduli. Il registro
unico `app/tools/activity_types.py` definisce schema, normalizzazione, soglie,
costruzione della slide e validazione di ogni tipo.

### Ripresa, backup e log

- Se una generazione si interrompe dopo lo scheletro, un nuovo tentativo
  riprende da lì: completa solo le attività mancanti (le parti già fatte
  restano in cache).
- Prima di rinomina, archiviazione, eliminazione, rigenerazione della
  lezione o del player, la lezione viene salvata in uno ZIP in
  `app/stato/backup/`. Si tengono gli ultimi 3 backup per lezione e al
  massimo 40 in totale. **Ripristina backup** rimette lo ZIP in `lezioni/`
  come nuova lezione.
- I log in `app/logs/` ruotano quando superano 2 MB (3 copie) e le copie
  più vecchie di 30 giorni vengono cancellate; `generazione.log` resta
  gestito dal logger.

## Cosa viene generato

- **Lezione** in `app/lezioni/Nome_lesson/` (o file unico
  `Nome_singola.html`): apertura, moduli con spiegazione scritta, attività
  interattive (quiz, vero/falso, completa, ordina, casi pratici, trova
  l'errore, trova l'intruso, trova la domanda, sondaggio di opinione,
  scelta multipla con più risposte corrette, abbinamenti), conclusione e
  riepilogo.
- Il player è autogenerato: tema chiaro/scuro, tinta d'accento derivata dal
  titolo, correzione locale, punteggi, salvataggio della progressione,
  stampa/PDF, report scaricabile in CSV/JSON, appunti per slide.
- I file HTML unici funzionano senza server (doppio clic o invio via email).

## Da terminale (dalla cartella `app/`)

```bash
python src/panel.py                  # pannello del docente
python src/new_lesson.py build documento.docx
python src/new_lesson.py build https://esempio.it/pagina
python src/new_lesson.py build --topic="Il ciclo dell'acqua"
python src/new_lesson.py preview documento.docx
python src/start_lesson.py           # hub o lezione
python src/rigenera_player.py        # riallinea player e HTML singoli
python src/check_env.py --allow-no-llm
python -m pytest tests/ -q
```

Dipendenze opzionali per PDF, YouTube e Whisper:
`pip install -r config/requirements-extra.txt`.

## Identità grafica

Pannello, hub, report e player condividono l'identità **Atlante**: nebbia
chiara e ardesia nel tema chiaro, blu notte nel tema scuro, accento indaco
con tocchi acqua, angoli morbidi, ombre profonde, titoli con grazie
(Sitka/Palatino/Georgia) e interfaccia sans. La tinta d'accento di ogni
lezione resta nella famiglia fredda del marchio (azzurro → indaco). I
contrasti testo/superficie rispettano WCAG AA (4.5:1) e sono verificati da
`tests/test_contrasto.py`.
