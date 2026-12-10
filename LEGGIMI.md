# Simulatore Mindsmith — genera lezioni interattive da Word

## Versione semplificata: solo testo, un file, nessun server

Dal ramo `senza-voce` il progetto gira così:

1. **Voce disattivata** (`"voce": false` in config.json, predefinito). La
   build salta edge-tts, Piper, ffmpeg e la cache audio: la generazione dura
   pochi secondi. Il testo che la voce leggeva resta **scritto** su ogni
   slide, nel riquadro 📖 **Spiegazione**. Per riaverla: `"voce": true` in
   config.json oppure `python new_lesson.py build file.docx --con-voce`.
2. **Niente classifica né timer di classe** (`"classe": false`). Le funzioni
   che richiedevano il server non compaiono nel player.
3. **Il pannello ascolta solo su questo computer** (`127.0.0.1`): non espone
   nulla sulla rete. Per la vecchia modalità LAN: avvia con `LEZIONI_LAN=1`.
4. **File HTML unico** predefinito: la lezione è UN file (circa 200 KB),
   senza cartella né audio. Doppio clic, oppure invialo a chi vuoi.

**La correzione resta automatica.** Ogni attività si corregge nel browser
(verde/rosso, risposta giusta, suggerimenti, punti, badge). Alla fine lo
studente ha punteggio, precisione, attività svolte, tempo e registro delle
risposte: lo scarica in **CSV/JSON** o lo **stampa in PDF**. Per raccogliere
i risultati ti basta ricevere quei file: non serve un server.

Le lezioni già generate prima di questo cambio continuano a funzionare come
prima (hanno il loro player, audio compreso).

---

## Avvio (un solo file)

Doppio clic su **`AVVIA.bat`**: crea/usa l'ambiente virtuale `.venv`,
installa le dipendenze, parte il server locale e si apre nel browser
il **pannello di controllo** (pagina grafica), con cui puoi:
1. caricare il **materiale**: trascinalo nella zona tratteggiata del pannello
   o usa "Sfoglia" (documenti, `.pptx`, `.epub`, `.mp3`, `.m4a`, `.wav`) e premi
   **Carica e genera**;
2. generare da **link** (sito web o video YouTube): ne puoi incollare **più di
   uno**, uno per riga, e allora viene generata **una sola lezione che ne unisce
   i contenuti** (fino a 10 link per richiesta);
3. impostare il **profilo lezione**: durata (breve/standard/approfondita),
   livello (base/intermedio/avanzato), obiettivo Bloom
   (conoscenza/comprensione/applicazione/analisi) e accessibilità
   (standard oppure **BES/DSA**, con meno opzioni e meno attività);
4. impostare le **opzioni**: rigenera anche le lezioni esistenti (`--force`),
   bozza senza LLM (`--bozza`), rigenera solo l'audio di una lezione,
   generare come **file HTML unico** (senza cartella) e attivare la
   **trascrizione audio locale con Whisper**;
5. **mostrare in classe**: scegli la lezione con «📚 Scegli la lezione da
   mostrare» e, se serve, armare il **timer di attività** (il conto alla
   rovescia compare in alto sulla pagina degli studenti);
6. usare le **impostazioni** del pannello per porta, limite upload, cache,
   modello Whisper, IP e PIN docente;
7. in **Manutenzione**, «Aggiorna il player» per riscrivere grafica e script
   delle lezioni già generate (serve dopo un aggiornamento del player: senza,
   le lezioni continuano a servire la versione precedente);
8. **modificare** le slide dopo la generazione (titolo, narrazione, quiz)
   con rigenerazione audio della singola slide;
9. provare le **voci** neurali (anteprima audio) prima di generare;
10. seguire il **log** in tempo reale (errori anche in `panel_errors.log`);
11. **aprire** le lezioni generate (anche da tablet/telefono sulla stessa rete
    Wi-Fi: l'indirizzo LAN è mostrato nel pannello).

`AVVIA.bat gui` → vecchia GUI desktop (tkinter: anteprima, genera, esporta ZIP).
`python avvia.py` → flusso automatico da terminale (senza pannello).

In alternativa al pannello, da terminale: `python new_lesson.py build <file|URL>`.

## Fonti di partenza

La pipeline accetta qualsiasi di queste fonti (stessa struttura interna):

- **File**: `.docx`, `.pdf`, `.txt`, `.md`, `.html`, `.pptx`, `.epub`;
  inoltre `.mp3`, `.m4a`, `.wav` vengono trascritti localmente con Whisper.
  Dal pannello si caricano con drag & drop o pulsante
  "Carica e genera": il file atterra nella cartella del progetto.
  Da terminale restano validi file locali e `watch`:
  `python new_lesson.py build <file|URL>` (con `--durata= --livello=
  --obiettivo=` per il profilo).
- **Sito web**: `python new_lesson.py build https://esempio.it/pagina`
- **Video YouTube**: `python new_lesson.py build https://www.youtube.com/watch?v=...`
  (usa la trascrizione automatica via `youtube-transcript-api`; se manca o non
  è disponibile, ripiega su titolo + descrizione).
- **Anteprima** senza audio: `python new_lesson.py preview <file|URL>`.

Dipendenze opzionali (PDF, YouTube e Whisper): `pip install -r requirements-extra.txt`.

## Cosa genera

- **Player autogenerato**: niente cartelle template da mantenere — a ogni
  richiesta il codice scrive il player (HTML/CSS/JS) adattando **grafica e
  numero di attività** al tema (`theme` in config.json) e al contenuto del
  documento. La tinta d'accento deriva dal titolo della lezione.
- Slide: apertura → moduli (contenuto narrato) → attività interattive a
  rotazione (quiz, Vero/Falso, Compila il vuoto, Ordina la sequenza, Cosa
  faresti?, Trova l'errore — con passaggi guidati Leggi→Individua→Correggi,
  opzioni come pulsanti e suggerimento dopo due errori, abbinamenti) → conclusione
- **Audio neurale sempre presente e sincronizzato**: ogni slide contiene la
  propria narrazione, quindi la voce legge esattamente il passaggio mostrato.
  Motore primario edge-tts (voci neurali Microsoft, `edge_voice` in
  config.json) con word boundary reali al millisecondo per i sottotitoli;
  fallback Piper locale e infine silenzio della durata stimata — l'audio non
  manca mai. **Post-produzione ffmpeg** su ogni traccia: loudness uniformata
  tra le slide (`loudnorm`), micro-fade anti-pop e ricodifica a 44.1 kHz /
  96 kbps (`audio_bitrate` in config.json). Il player mostra la didascalia a
  frasi naturali durante la lettura e offre controlli: ▶/pausa (Spazio),
  riascolta ⟲ (R), velocità 0.8×/1×/1.25×. **Non c'è auto-avanti**: quando
  l'audio finisce il player resta sulla slide e a proseguire si sceglie con il
  pulsante **Avanti →** o con la freccia destra. Il testo letto viene ripulito
  prima della sintesi (abbreviazioni espanse, simboli %/€/→ detti a parole,
  punteggiatura normalizzata) per una voce più naturale.
- **Gamification nel player**: ogni attività assegna punti (chip ⭐ in alto),
  le slide dei moduli hanno una barra di navigazione rapida, la conclusione
  mostra medaglia/stelle/confetti con riepilogo del percorso, una **Sfida
  lampo** (5 domande miste pescate dalla lezione) e il pulsante "Rigioca".
  **Riprendi da dove eri**: riaprendo la lezione si riparte dalla slide
  salvata — ma solo della STESSA versione della lezione: se la lezione viene
  rigenerata (slide diverse) si riparte sempre dalla prima pagina, e se si
  riprende a metà percorso compare un avviso con "⏮ Ricomincia dall'inizio".
  **Segnalibri "da rivedere"** (tasto S): il dot della slide riceve
  un segnalino 🔖 persistente. **Ricerca nella lezione** (tasto F o 🔍):
  salta subito alla slide che contiene il testo cercato. Guida completa
  delle scorciatoie con il tasto **?**. Transizioni animate avanti/indietro.
- **Report per il docente**: nel pannello finale lo studente inserisce il
  proprio nome (pannello inline, mai finestre di sistema) e può scaricare il
  report in **CSV**, **JSON** o **stamparlo**: attività svolte, punti,
  precisione, tempo totale e per slide, registro delle risposte. Tutto
  locale nel browser, nessun dato inviato altrove.
- **Modalità ripasso**: dal pannello finale il pulsante "🎯 Ripassa le slide
  segnalate" ripercorre solo i segnalibri; a fine percorso suggerisce di
  riprovarci tra 3 giorni (ripetizione dilazionata).
- **Accessibilità**: pulsante ♿ con ingrandimento testo (4 livelli) e tema
  ad alto contrasto (Ctrl+Alt+T), feedback announced via aria-live,
  navigazione da tastiera che ignora i campi di testo.
- **Cache-busting automatico**: i riferimenti a css/js/dati portano l'hash
  del file (es. `main.js?v=f43f460fef`): il browser ricarica sempre la
  versione giusta, niente più pagine bianche da cache.
- **Hub multi-lezione**: con più lezioni generate, il server apre una pagina
  indice da cui scegliere quale lezione avviare.
- **Self-test**: `python tools/selftest.py` verifica in un colpo solo file,
  dati, audio, sottotitoli, server e rendering headless (zero errori JS).
- **File unico "HTML singolo"**: con `python new_lesson.py build <file> --single`
  (o la casella **"Genera come file HTML unico"** nel pannello) la build produce
  un solo `Nome_singola.html` auto-contenuto — CSS, script, dati e TUTTO l'audio
  incorporato — e rimuove la cartella: basta un doppio clic per aprirlo su
  qualsiasi computer, anche da pendrive o via email, senza server né internet.
  `--keep-folder` conserva anche la cartella. I file unici generati compaiono
  nel pannello sotto "File unici" con il link per aprirli/salvarli.
- Nessun video: niente clip da generare (build molto più rapida).
- `report.html` in ogni lezione con l'esito della validazione.

## Struttura

```
AVVIA.bat            avvio unico (tutto automatico, o interfaccia con "gui")
avvia.py             flusso automatico: dipendenze -> build mancanti -> serve
panel.py             pannello di controllo web: upload materiale (solo upload,
                      niente scansione cartella), profilo lezione, voci,
                      editor slide, genera da file/link, coda job, log live,
                      apre le lezioni
app.py               GUI: verifica, anteprima, genera, apri, esporta
new_lesson.py        pipeline: watch | build | preview | reaudio
start_lesson.py      server locale con porta libera (8341-8350);
                     senza argomenti serve la prima lezione, con più
                     lezioni apre l'indice per scegliere
check_env.py         controllo ambiente
config.json          llm_url, llm_model, llm_api_key (opzionale), voice,
                     edge_voice, edge_voice_domande (opzionale: voci alternate),
                     edge_rate, audio_bitrate, audio_lufs, audio_true_peak,
                     audio_lra, audio_fade_in_s, audio_durata_minima_s,
                     parole_per_secondo, theme,
                     num_moduli_min/max, porta, cache_max_mb,
                     tts_workers, tts_retries, profilo_durata/livello/obiettivo/
                     accessibilita, llm_modo (due_fasi|unica),
                     llm_modelli_fallback, llm_max_tokens, llm_timeout,
                     llm_deadline, llm_parallel, llm_cache_attivita
classifica.sqlite3   archivio SQLite locale della classifica (rigenerabile;
                     classifica.json è la copia di compatibilità)
rigenera_player.py   riscrive il player (grafica e script) delle lezioni già
                     generate, senza toccare audio o contenuti. Serve dopo un
                     aggiornamento del player: nel pannello c'è il pulsante
                     «Aggiorna il player», altrimenti da riga di comando.
generatore-lezioni-mappa.html   mappa interattiva del sistema (Archify):
                     apri nel browser per esplorare componenti e percorsi
generatore-lezioni-mappa.json   sorgente dell'IR per rigenerare la mappa
requirements.txt     python-docx, edge-tts (ffmpeg serve per durata/fallback)
requirements.lock    versioni esatte testate (pip install -r requirements.lock)
requirements-extra.txt  pypdf, YouTube e faster-whisper (audio locale)
requirements-dev.txt    pytest (test unitari)
tools/               common, player_template (player autogenerato),
                     sources (fonti e Whisper), export_zip, export_single,
                     class_report, selftest (QA), netdiag, qr, jobs,
                     multipart, uploads, panel_ui, panel_settings,
                     class_repository, classifica_score, lesson_admin, http_safety
assets/voice/        modello Piper + cache audio
```

## Note

- **9router** viene avviato da solo se non è attivo; senza di lui la lezione
  esce in modalità ridotta (banner BOZZA, senza quiz).
- **LLM in due fasi** (default `llm_modo: "due_fasi"`): prima la struttura
  (titolo, testi e scaletta dei moduli), poi le attività **modulo per modulo in
  parallelo** (`llm_parallel`, default 4). Chiedere tutto in una richiesta sola
  supera il tetto di token delle rotte gratuite: il modello risponde troncato (o
  con un solo modulo) e la risposta va buttata — è il caso che faceva finire la
  fase LLM in timeout con una lezione degradata. Con `"unica"` si torna alla
  richiesta singola (schema completo), utile solo con modelli che completano
  output lunghi.
- **Client LLM tollerante**: legge anche le risposte in streaming (chunk
  `data:`), usa il campo `reasoning` quando `content` è vuoto (modelli
  reasoning come gpt-oss), ripara un JSON tagliato a metà conservando i moduli
  completi. Le rotte in cooldown/quota (503/404/429) vengono marcate e saltate
  per il resto della build, senza aspettare `llm_deadline` (default 240 s) a vuoto.
- **Anti-concorrenza**: un blocco (`.generazione.lock`) evita che watch, GUI e
  riga di comando generino due lezioni insieme; un blocco "vecchio" (oltre 30
  minuti) viene considerato abbandonato e sostituito.
- **Cache audio** in `assets/voice/cache`: riusa le tracce per lo stesso
  testo+voce e si autolimita a `cache_max_mb` (default 300 MB) eliminando le
  voci più vecchie.
- **Cache LLM** (`.llm_cache/`): rigenerando con `--force` la stessa fonte e lo
  stesso modello configurato, la struttura dei contenuti si riusa al posto di
  rifare la chiamata LLM (risparmio di minuti). Con `--no-cache` si forza una
  nuova strutturazione. Autolimitata a 200 voci (le più vecchie vengono rimosse).
- **Timer di classe**: accanto al pulsante «📚 Scegli la lezione da mostrare» c'è
  «⏱ Timer attività» (nessuno / 5 / 10 / 15 / 20 / 30 / 45 minuti) con
  **▶ Avvia** e **⏹ Ferma**. Il conto alla rovescia compare in alto sulla pagina
  degli studenti, con chip `⏱ mm:ss` e banner con l'ora di fine, e resta
  leggibile anche su telefono. La scadenza è un **istante assoluto** salvato dal
  server: tutti gli alunni vedono la stessa fine, anche se aprono la lezione in
  momenti diversi. Il pannello mostra il proprio conto e lo risincronizza ogni
  15 s, così il docente può prolungare o fermare mentre la classe sta già
  leggendo. **Non blocca nulla**: allo scadere restano l'avviso e la lezione
  utilizzabile (un orologio che blocca la pagina lascia gli studenti fermi davanti
  alle risposte). Dopo gli ultimi 60 secondi il chip passa al rosso.
  Il timer è indipendente dalla lezione scelta e sopravvive al riavvio del
  pannello (`lezione_in_classe.json`).
  È l'unica API in lettura aperta alla rete di classe:
  `/api/class_timer` espone solo `{minuti, scadenza, attivo, residuo}` — un
  orario di fine, nessun dato del docente — e **solo in lettura**; avviarlo o
  fermarlo è riservato al PC del docente (`tests/test_panel_routes.py` lo blocca).
  Su un file aperto dal disco o su una lezione servita da `start_lesson.py` il
  timer semplicemente non compare: non c'è il pannello a riceverlo.
- Log in `generazione.log`, errori API del pannello in `panel_errors.log`.
  Rigenera con `python new_lesson.py build file.docx --force`.
- **Codice modulare**: `panel.py` contiene logica HTTP e compatibilità API;
  interfaccia, coda/job, upload, impostazioni, rete e
  classifica vivono in moduli `tools/` separati e testati.
- **Niente pagina bianca da cache**: il server della lezione invia intestazioni
  no-cache e i file sono caricati con versione (`main.js?v=<hash>`); il server
  comprime inoltre CSS, script e dati (gzip, circa il 70% in meno sulla rete) e
  i file con versione sono dichiarati `immutable`. Il service worker usa una
  strategia **network-first** con la cache solo come ripiego offline, e il nome
  della cache porta l'impronta del player (JavaScript **e** fogli di stile) e
  della lezione: prima era una costante fissa, e continuava a servire la lezione
  precedente a chiunque avesse già aperto il player. Se il browser usa comunque
  un `index.html` vecchio, il player mostra un messaggio con il pulsante
  "Ricarica la pagina" invece di restare bianco.
- `check_env.py` distingue i blocchi veri (Python/python-docx) dagli avvisi:
  edge-tts, voce Piper e ffmpeg mancanti NON impediscono di generare (l'audio
  degrada a Piper/silenzio), avvia.py prosegue e segnala.
- L'export ZIP (`tools/export_zip.py`) ora include `start_lesson.bat` +
  `avvia_qui.py` funzionanti: il destinatario estrae, fa doppio clic sul .bat
  (o apre `index.html`) e la lezione parte senza installare nulla.
- Anteprima veloce senza audio: `python new_lesson.py preview file.docx`.
- Riaudio/riplayer senza rifare l'LLM (dopo aver cambiato voce o tema in
  config.json): `python new_lesson.py reaudio Nome_Lezione_lesson`.
- File HTML unico senza cartella: `python new_lesson.py build file.docx --single`.
- **Trascrizione audio con Whisper**: carica un `.mp3`, `.m4a` o `.wav`,
  spunta l'opzione nel pannello e premi «Carica e genera». La trascrizione avviene
  localmente; il testo ottenuto crea la lezione con il flusso normale.
  Usa il modello Whisper `base` con accelerazione multi-core: la qualità
  resta invariata, ma su computer con 8 core la trascrizione è circa 7 volte
  più rapida. Il modello si cambia in **Impostazioni** (`tiny`, `base`, `small`).
  La trascrizione viene salvata in `.whisper_cache/`: rigenerare lo stesso
  file con lo stesso modello la riutilizza immediatamente. Durante il lavoro
  il pannello mostra percentuale e tempo residuo stimato e permette di
  annullare la trascrizione.
- **Trascina nella categoria**: nuova attività interattiva (l'LLM la crea solo
  quando il materiale offre categorie nette): elementi da smistare su 2-3
  colonne con drag & drop o tap; punteggio al primo collocamento. Valida dal
  validatore e visualizzata nel player.
- **Voci alternate**: imposta `edge_voice_domande` in config.json (es.
  `it-IT-ElsaNeural`) e le domande/verifiche saranno lette da una seconda voce:
  la lezione suona come un dialogo. Cache audio distinta per voce.
- **Mappa del percorso**: sotto la barra di avanzamento le stazioni dei moduli
  (verde = raggiunta, lampeggiante = dove sei): tap per saltare al modulo.
- **Badge collezionabili**: 10 badge sbloccati in base a come giochi (serie,
  precisione, velocità, esplorazione) con toast di sblocco e armadietto nel
  menu ☰; persistiti per lezione nel browser.
- **Classifica di classe**: dal pannello finale lo studente invia il risultato
  con un tap («🏆 Invia alla classifica»); il docente vede la classifica per
  lezione nella sezione 🏆 del pannello, con export CSV e inserimento manuale.
  Nessun servizio esterno: l'archivio è un SQLite locale (`classifica.sqlite3`),
  con `classifica.json` mantenuto come copia di compatibilità.
  **La classifica contiene dati di minori**: dalla rete di classe la sua
  consultazione e il CSV richiedono il **PIN docente**; in locale no.
  Lo studente può sempre inviare il proprio risultato.
  **L'ordine è la media degli errori e del tempo impiegato** a concludere le
  attività: ogni risultato riceve un indice 0-100
  (`indice = 100 − media(penalità errori, penalità tempo)`, metà e metà, con
  entrambe le componenti riportate al peggiore della classe → 100 = nessun
  errore e il tempo più rapido). Il player manda il numero di errori insieme
  al resto (`errori`); chi ha più tentativi mostra il migliore, chi non ha
  concluso il percorso resta in coda e non fa da termometro. Nell'inserimento
  manuale si possono indicare errori e minuti. Formula in
  `tools/classifica_score.py`; la colonna `errori` viene aggiunta in automatico
  a un archivio già in uso.
- **Sicurezza del pannello**: le API sono raggiungibili solo da localhost, con
  due eccezioni dichiarate e verificate nei test: l'invio del risultato da parte
  dello studente (`POST /api/classifica`) e la lettura del timer di classe
  (`GET /api/class_timer`, un orario e nient'altro). L'header `Host` deve essere
  un indirizzo di questa macchina (blocca il DNS-rebinding) e le POST con origine
  esterna vengono rifiutate. Se imposti un **PIN docente** in Impostazioni, è
  richiesto per ogni operazione che modifica qualcosa — non solo per le
  impostazioni. Con PIN vuoto l'unica protezione è il controllo di loopback.
