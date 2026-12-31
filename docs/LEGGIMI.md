# Simulatore Mindsmith — genera lezioni interattive da Word

## Versione semplificata: solo testo, un file, nessun server

Questa è la versione **senza voce e senza classifica**: tutto quello che serve
allo studente sta in un unico file HTML.

1. **La voce è stata eliminata** (non è una spunta da riaccendere): niente
   edge-tts, Piper, ffmpeg, MP3 o cache audio. La generazione dura pochi
   secondi. Il testo che prima veniva letto resta **scritto** su ogni slide,
   nel riquadro 📖 **Spiegazione**.
2. **Niente classifica né timer di classe**: erano le uniche funzioni che
   richiedevano il server, e non ci sono più nel player.
3. **Il pannello ascolta solo su questo computer** (127.0.0.1): non espone
   nulla sulla rete. Per la vecchia modalità LAN: avvia con LEZIONI_LAN=1.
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

Doppio clic su **`AVVIA.bat`**: crea/usa l'ambiente virtuale `.venv`
(preferisce Python 3.15 del launcher `py`, altrimenti il `python` del PATH;
se `.venv` è rotto — es. interprete rimosso — lo ricrea da solo),
installa le dipendenze, parte il server locale e si apre nel browser
il **pannello di controllo** (pagina grafica), con cui puoi:
1. caricare il **materiale**: trascinalo nella zona tratteggiata del pannello
   o usa "Sfoglia" (documenti, `.pptx`, `.epub`, `.mp3`, `.m4a`, `.wav`) e premi
   **Carica e genera**. Le vie di generazione (file, link, testo incollato,
   argomento) stanno in un'unica scheda «Genera la lezione» con quattro
   **linguette** (Da file / Da link / Da testo / Da argomento, frecce ←/→ per
   cambiare; la scelta si ricorda). Con **Da argomento** descrivi tu il tema
   (anche poche righe: livello, focus, esempi desiderati): il modello prima
   espande la descrizione in un testo di studio, poi costruisce moduli e
   attività come dagli altri metodi — senza un LLM funzionante la generazione
   si blocca con errore esplicito; sotto il campo ci sono esempi cliccabili per
   partire (con contatore dei caratteri, max 2000);
2. generare da **link** (sito web o video YouTube): ne puoi incollare **più di
   uno**, uno per riga, e allora viene generata **una sola lezione che ne unisce
   i contenuti** (fino a 10 link per richiesta);
3. impostare il **profilo lezione**: durata (breve/standard/approfondita),
   livello (base/intermedio/avanzato), obiettivo Bloom
   (conoscenza/comprensione/applicazione/analisi) e accessibilità
   (standard oppure **BES/DSA**, con meno opzioni e meno attività);
4. impostare le **opzioni**: rigenera anche le lezioni esistenti (--force),
   generare come **file HTML unico** (senza cartella) e attivare la
   **trascrizione audio locale con Whisper**; la generazione richiede sempre
   un LLM funzionante (niente modalità BOZZA senza IA);
5. **mostrare in classe**: scegli la lezione con «Scegli la lezione da mostrare»;
6. usare le **impostazioni** del pannello per porta, limite upload,
   modello Whisper, IP e PIN docente. Su schermo largo il pannello si dispone
   a **due colonne**: percorso di generazione a sinistra, lezioni/registro/
   condivisione a destra (sotto i 1180 px resta la colonna singola);
7. in **Manutenzione**, «Aggiorna il player» per riscrivere subito grafica e
   script delle lezioni e degli HTML singoli già generati: all'avvio di
   pannello, hub e GUI il riallineamento parte da solo quando player o export
   sono cambiati (il pulsante serve per forzarlo senza riavviare);
8. **modificare** le slide dopo la generazione (titolo, spiegazione, quiz);
9. seguire il **log** in tempo reale (errori anche in logs/panel_errors.log): il
   log si accumula per intero durante la generazione e, se sei risalito a
   leggere le righe vecchie, il pulsante «Vai in fondo» ti riporta in fondo;
10. **aprire** le lezioni generate (anche da tablet/telefono sulla stessa rete
    Wi-Fi: l'indirizzo LAN è mostrato nel pannello).

`AVVIA.bat gui` → vecchia GUI desktop (tkinter: anteprima, genera, esporta ZIP).
`python src/avvia.py` → flusso automatico da terminale (senza pannello).

In alternativa al pannello, da terminale: `python src/new_lesson.py build <file|URL>`.

## Fonti di partenza

La pipeline accetta qualsiasi di queste fonti (stessa struttura interna):

- **File**: `.docx`, `.pdf`, `.txt`, `.md`, `.html`, `.pptx`, `.epub`;
  inoltre `.mp3`, `.m4a`, `.wav` vengono trascritti localmente con Whisper.
  Dal pannello si caricano con drag & drop o pulsante
  "Carica e genera": il file atterra nella cartella del progetto.
- **Immagini**: `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif` (massimo 10 MB).
  La foto viene incorporata nella lezione e, con 9router attivo, il LLM la
  guarda con la visione e costruisce i contenuti su ciò che si vede
  (oggetti, testi scritti, schemi); senza LLM la generazione si blocca con
  errore esplicito. Vale anche da terminale:
  `python src/new_lesson.py build foto.png`. Se la foto contiene testo
  (pagina scansionata, foto della lavagna) e **Tesseract** è installato,
  il testo viene letto con OCR e usato come materiale vero; si trova in
  automatico, oppure si indica con la variabile `TESSERACT_PATH`.
  Da terminale restano validi file locali e `watch`:
  `python src/new_lesson.py build <file|URL>` (con `--durata= --livello=
  --obiettivo=` per il profilo).
- **Sito web**: `python src/new_lesson.py build https://esempio.it/pagina`
- **Video YouTube**: `python src/new_lesson.py build https://www.youtube.com/watch?v=...`
  (usa la trascrizione automatica via `youtube-transcript-api`; se manca o non
  è disponibile, ripiega su titolo + descrizione).
- **Anteprima** veloce: `python src/new_lesson.py preview <file|URL>`.

Dipendenze opzionali (PDF, YouTube e Whisper): `pip install -r config/requirements-extra.txt`.

## Cosa genera

- **Player autogenerato**: niente cartelle template da mantenere — a ogni
  richiesta il codice scrive il player (HTML/CSS/JS) adattando **grafica e
  numero di attività** al tema (`theme` in config.json) e al contenuto del
  documento. La tinta d'accento deriva dal titolo della lezione.
- Slide: apertura → moduli (contenuto con spiegazione scritta) → attività
  interattive a rotazione (quiz, Vero/Falso, Compila il vuoto, Ordina la
  sequenza, Cosa faresti?, Trova l'errore — con passaggi guidati
  Leggi→Individua→Correggi, opzioni come pulsanti e suggerimento dopo due
  errori, abbinamenti) → conclusione
- **Gamification nel player**: ogni attività assegna punti (chip ⭐ in alto),
  le slide dei moduli hanno una barra di navigazione rapida, la conclusione
  mostra medaglia/stelle/confetti con riepilogo del percorso, una **Sfida
  lampo** (5 domande miste pescate dalla lezione) e il pulsante "Rigioca".
  **Riprendi da dove eri**: riaprendo la lezione si riparte dalla slide
  salvata — ma solo della STESSA versione della lezione: se la lezione viene
  rigenerata (slide diverse) si riparte sempre dalla prima pagina, e se si
  riprende a metà percorso compare un avviso con "⏮ Ricomincia dall'inizio".
  **Panoramica** (menu ☰ o tasto **O**): griglia di tutte le slide con titolo,
  tipo di attività e stato (svolta / da rivedere), tap per saltare alla slide;
  non si apre nel percorso a singola attività (`?attivita=`). Sul telefono si
  cambia slide anche con uno **swipe orizzontale** sullo stage (mai sopra
  pulsanti o controlli trascinabili, dove il gesto serve a loro).
  **Prossima attività** (menu ☰ o tasto **N**): salta alla prima attività non
  ancora svolta dopo la slide corrente. **Concentrazione** (menu ☰ o tasto
  **C**, Esc per uscire): nasconde intestazione, mappa e navigazione per
  leggere/proiettare a tutto schermo slide; resta la barra di avanzamento.
  Non si attiva in esame (timer visibile) né in BES/DSA. La **stampa/PDF** della lezione
  include ora anche narrazione (Spiegazione), abbinamenti, scenari,
  trova-l'errore, quaderno e foto: prima quei blocchi sparivano dalla
  versione cartacea senza avviso.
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
- **Accessibilità**: pulsante ♿ con ingrandimento testo (4 livelli, anche col
  tasto **Z**) e tema ad alto contrasto (Ctrl+Alt+T), feedback announced via aria-live,
  navigazione da tastiera che ignora i campi di testo. Anche i controlli
  nativi del browser (barre di scorrimento, menu dei campi) seguono il tema
  chiaro/scuro scelto per la lezione.
- **Cache-busting automatico**: i riferimenti a css/js/dati portano l'hash
  del file (es. `main.js?v=f43f460fef`): il browser ricarica sempre la
  versione giusta, niente più pagine bianche da cache.
- **Hub multi-lezione**: con più lezioni generate, il server apre una pagina
  indice da cui scegliere quale lezione avviare, con campo di ricerca per
  filtrare l'elenco mentre si scrive. Le lezioni più recenti stanno in cima
  (data di aggiornamento visibile sulla scheda; il nome mostrato è il
  titolo vero della lezione, non quello della cartella), con tessera-lettera
  del marchio e la stessa livrea del pannello: tema scuro o chiaro
  sincronizzato con la scelta del pannello (altrimenti con quella del
  sistema; un pulsante ☀/☾ in alto permette di cambiarlo anche dall'hub),
  colori del marchio, schede e anello di focus visibile. Stessa
  favicon su hub, pannello e lezioni. Anche le pagine di errore
  (404 e simili) sono in livrea, con ritorno all'elenco — mai la pagina viola
  di fabbrica del server.
- **Self-test**: `python tools/selftest.py` verifica in un colpo solo file,
  dati, server e rendering headless (zero errori JS).
- **File unico "HTML singolo"**: con `python src/new_lesson.py build <file> --single`
  (o la casella **"Genera come file HTML unico"** nel pannello) la build produce
  un solo `Nome_singola.html` auto-contenuto — CSS, script e dati incorporati —
  e rimuove la cartella: basta un doppio clic per aprirlo su
  qualsiasi computer, anche da pendrive o via email, senza server né internet.
  Gli eventuali mp3 delle lezioni vecchie non vengono incorporati: il player è
  di testo e non li riproduce (il file unico resta leggero, non cresce di MB).
  `--keep-folder` conserva anche la cartella. I file unici generati compaiono
  nel pannello sotto "File unici" con il link per aprirli/salvarli.
- **Ripiego iPhone/iPad nel file unico**: il file contiene anche tutte le slide
  già renderizzate e le attività come controlli nativi (radio, tendine, campi,
  flashcards). Nell'anteprima allegato di Gmail/Mail, dove JavaScript non parte,
  la lezione resta leggibile e compilabile; nel browser parte il player e il
  ripiego sparisce. Il ripiego sta **solo** nel file unico: la cartella servita
  in classe resta leggera e identica alla versione interattiva. I campi sui
  dispositivi touch usano 16px, così Safari non ingrandisce la pagina al focus.
  Dopo un aggiornamento del player, riesporta il file unico per rigenerarlo.
  Player e hub rispettano le aree sicure del notch (`safe-area-inset`), i
  prefissi `-webkit-` e i ripieghi per Safari iOS < 16.2 (`color-mix`) e < 15.4
  (`:focus-visible`); `tests/test_iphone_compat.py` controlla che restino così.
- **Progressi salvati sul dispositivo**: rispondendo, il player conserva
  posizione, risposte, nome, punteggio ed eventuale esame in corso; chiudendo
  e riaprendo la lezione nel browser si riprende da dove si era (con il
  pulsante "Ricomincia dall'inizio" per azzerare). Nell'anteprima allegato
  della mail JavaScript è spento: lì la lezione si legge e si compila ma non
  salva nulla — per conservare le risposte va aperta in Safari/Chrome. Se il
  browser rifiuta del tutto la memoria locale, il player lo segnala invece di
  far perdere le risposte in silenzio. Dal menu ☰ del player si può anche
  **esportare la progressione** in un file JSON e **importarla** alla
  riapertura: è il modo permanente di conservarla dove il browser non salva
  (anteprime allegato, webview effimere). Con «Aggiorna il player» anche i
  report delle lezioni generate con versioni precedenti vengono reimpaginati
  nello stile attuale.
- Nessun video: niente clip da generare (build molto più rapida).
- `report.html` in ogni lezione con l'esito della validazione, in livrea
  (chiaro/scuro automatico, tabelle leggibili e stampa su carta bianca);
  stesso foglio per il report di classe di `tools/class_report.py`.

## Struttura

```
AVVIA.bat            unico file di lancio nella radice (tutto automatico, o
                     "gui" per la vecchia GUI desktop)
src/                 codice sorgente
  avvia.py           flusso automatico: dipendenze -> build mancanti -> serve
  panel.py           pannello di controllo web: upload materiale (solo upload,
                     niente scansione cartella), profilo lezione,
                     editor slide, genera da file/link, coda job, log live,
                     apre le lezioni
  app.py             GUI: verifica, anteprima, genera, apri, esporta
                     (tema scuro in livrea col pannello web)
  new_lesson.py      pipeline: watch | build | preview
  start_lesson.py    server locale con porta libera (8341-8350);
                     senza argomenti serve la prima lezione, con più
                     lezioni apre l'indice per scegliere; serve solo i file
                     del player (non report.html, le copie *_singola.html
                     interne o gli elenchi di cartelle); per condividerla
                     sulla rete di classe va avviato con LEZIONI_LAN=1
                     (altrimenti ascolta solo su 127.0.0.1). Con
                     LEZIONI_NO_BROWSER=1 non apre il browser all'avvio
                     (vale anche per il pannello: servizi, avvio automatico)
  check_env.py       controllo ambiente
  rigenera_player.py riscrive il player (grafica e script) delle lezioni già
                     generate e riallinea gli HTML singoli (anche quelli
                     rimasti senza cartella), senza toccare i contenuti.
                     All'avvio di pannello/hub/GUI parte da solo se player o
                     export sono cambiati (impronta in stato/.player_update.json);
                     a mano: pulsante «Aggiorna il player» o riga di comando.
config/              configurazione e dipendenze
  config.example.json  template della config locale
  requirements.txt     python-docx (documenti .docx)
  requirements.lock    versioni esatte testate (pip install -r config/requirements.lock)
  requirements-extra.txt  pypdf (.pdf) e YouTube (trascrizioni video)
  requirements-dev.txt    pytest, pyflakes, ruff, mypy (test e controlli CI)
  mypy.ini, ruff.toml     configurazioni dei controlli statici
docs/                LEGGIMI.md, GUIDA_RETE_CLASSE.md
logs/                log runtime (generazione, .9router, errori pannello,
                     audit LLM, debug richieste)
stato/               stato runtime (progressi, cronologia job, impronta
                     player, lezione in classe, storico probe LLM)
tools/               common, report_style (livrea dei report),
                     player_template (player autogenerato),
                     sources (fonti e Whisper), export_zip, export_single,
                     class_report, selftest (QA), netdiag, qr, jobs,
                     multipart, uploads, panel_ui, panel_settings,
                     lesson_admin, http_safety
tests/               suite pytest (unitaria, API e E2E browser)
.github/workflows/   CI (test e rendering browser)

config.json (nella radice)  SOLO locale (non va su GitHub: puo' contenere chiave
                     LLM e PIN). Per crearla: copia config/config.example.json
                     e modifica la copia. Campi: llm_url, llm_model,
                     llm_api_key (opzionale), theme,
                     num_moduli_min/max, porta,
                     profilo_durata/livello/obiettivo,
                     llm_modo (due_fasi|unica),
                     llm_modelli_fallback, llm_max_tokens, llm_timeout,
                     llm_deadline, llm_parallel, llm_cache_attivita
```

## Checklist prima demo (manuale)

1. Avvia AVVIA.bat e verifica che il pannello si apra senza errori bloccanti.
2. Controlla “Dipendenze” nel pannello: LLM attivo (nessuna BOZZA/ridotta).
3. Genera/importa una lezione di prova e aprila dal pannello (link /lezioni/...).
4. Apri l’hub/indice studenti e verifica che la lezione si apra.
5. Premi “Pulizia (solo elenco)”: deve mostrare solo anteprima (nessuna cancellazione) e il riepilogo output root/lezioni.
6. Se ci sono export, prova “Archivia export”: annulla (nessuna modifica), poi conferma (solo export/report/archivi spostati).
7. Se restano output in root, riavvia il pannello: devono migrare in lezioni/ (salvo MINDSMITH_NO_AUTO_MIGRATE_LEZIONI=1).

## Note

- **9router** si avvia da solo quando apri il pannello (o generando da
  riga di comando) e resta attivo anche chiudendo il pannello; se è già
  attivo non viene riavviato. Se non parte, l'errore e' in `logs/.9router.log`.
  Senza di lui la generazione delle lezioni si **blocca** con errore esplicito
  (nessuna lezione BOZZA incompleta): avvialo e riprova.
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
- **Cache LLM** (`.llm_cache/`): rigenerando con `--force` la stessa fonte e lo
  stesso modello configurato, la struttura dei contenuti si riusa al posto di
  rifare la chiamata LLM (risparmio di minuti). Con `--no-cache` si forza una
  nuova strutturazione. Autolimitata a 200 voci (le più vecchie vengono rimosse).
- Log in `logs/generazione.log`, errori API del pannello in `logs/panel_errors.log`.
  Rigenera con `python src/new_lesson.py build file.docx --force`.
- **Migrazione automatica**: all'avvio del pannello o della pipeline i file di
  stato/log delle versioni precedenti rimasti nella radice (`generazione.log`,
  `.progress.json`, `job_history.json`, `.player_update.json`, ...) vengono
  spostati in `logs/` e `stato/` senza sovrascrivere i file già presenti; un
  file in uso (es. `.9router.log` mentre 9router è attivo) viene spostato al
  riavvio successivo.
- **Cache Whisper fuori dal progetto**: binari `whisper.cpp` e modelli GGML
  stanno in `%LOCALAPPDATA%\GeneratoreLezioni\whisper_cache` (su altri sistemi
  `~/.cache/generatore-lezioni/whisper_cache`); per scegliere un'altra cartella
  imposta la variabile d'ambiente `MINDSMITH_WHISPER_CACHE` prima di avviare il
  programma. Così la cartella del progetto resta pulita e i file pesanti non
  finiscono in copie o sincronizzazioni.
- **Variabili utili**: MINDSMITH_WHISPER_CACHE (cache Whisper), MINDSMITH_LLM_NO_PROBE=1 (salta probe LLM), MINDSMITH_NO_AUTO_MIGRATE_LEZIONI=1 (non sposta automaticamente le lezioni dalla root a lezioni/).

- **Output lezioni in lezioni/**: le nuove lezioni (*_lesson/) e gli HTML
  singoli (*_singola.html) vengono creati in lezioni/. Le lezioni già
  presenti nella root restano leggibili (compatibilità); all'avvio del pannello
  vengono migrate in lezioni/ solo se la destinazione è libera (disattivabile
  con MINDSMITH_NO_AUTO_MIGRATE_LEZIONI=1).
- **Config locale**: config.json può stare in root (compat) oppure in
  config/config.json (fallback). Le chiavi restano solo locali (gitignored).
- **Pulizia/archivio dal pannello**: “Pulizia (solo elenco)” mostra file
  temporanei/rigenerabili senza cancellare; “Archivia export” sposta con
  conferma solo export/report/archivi in rchivio_lezioni/.
- **Codice modulare**: `panel.py` contiene logica HTTP e compatibilità API;
  interfaccia, coda/job, upload, impostazioni e rete vivono in moduli
  `tools/` separati e testati.
- **Niente pagina bianca da cache**: il server della lezione invia intestazioni
  no-cache e i file sono caricati con versione (`main.js?v=<hash>`); il server
  comprime inoltre CSS, script e dati (gzip, circa il 70% in meno sulla rete) e
  i file con versione sono dichiarati `immutable`. Le risposte usano HTTP/1.1
  con keep-alive: il browser riapre una connessione TCP sola per index, CSS,
  script, dati, manifest e service worker, invece di una per file. Il corpo
  compresso resta in cache per (file, mtime, dimensione): con una classe intera
  lo stesso `main.js` non viene ricompresso per ogni tablet né per ogni
  rivalidazione 304. Il download dei modelli Whisper verifica lo SHA-256
  ufficiale prima di salvarli.
  Il service worker usa una
  strategia **network-first** con la cache solo come ripiego offline, e il nome
  della cache porta l'impronta della lezione e del player (JavaScript, fogli di
  stile, HTML e service worker): prima era una costante fissa, e continuava a
  servire la lezione precedente a chiunque avesse già aperto il player. Ogni
  lezione cancella solo le proprie cache vecchie: aprire la lezione B non
  elimina più quella offline della lezione A. Se il browser usa comunque
  un `index.html` vecchio, il player mostra un messaggio con il pulsante
  "Ricarica la pagina" invece di restare bianco. Il foglio dell'hub resta in
  memoria finché il file non cambia (mtime). Nel pannello il progresso si
  interroga ogni 8 s a job fermo (subito quando un job finisce), «Svuota coda»
  riporta l'esito nel log e il tasto `/` porta alla ricerca delle lezioni.
- `check_env.py` distingue i blocchi veri (Python/python-docx) dagli avvisi:
  una dipendenza facoltativa mancante (pypdf, Whisper) NON impedisce di
  generare: `avvia.py` prosegue e segnala.
- **Policy dipendenze**: `requirements.lock` fissa le versioni runtime testate
  (più pytest) e si aggiorna solo a mano, dopo una suite verde completa e un
  controllo `check_env.py`; gli strumenti di qualità stanno in
  `requirements-dev.txt` e non entrano nel lock. Nessun aggiornamento
  automatico delle versioni: un cambio di major/minor richiede decisione
  esplicita e verifica in CI (`pytest`, `pyflakes`, `ruff`, `mypy`, browser).
- L'export ZIP (`tools/export_zip.py`) ora include `start_lesson.bat` +
  `avvia_qui.py` funzionanti: il destinatario estrae, fa doppio clic sul .bat
  (o apre `index.html`) e la lezione parte senza installare nulla.
- Anteprima veloce: `python src/new_lesson.py preview file.docx`.
- Rigenerare solo la grafica (dopo un cambio di tema in config.json):
  `python src/rigenera_player.py`, oppure «Aggiorna il player» nel pannello.
- File HTML unico senza cartella: `python src/new_lesson.py build file.docx --single`.
- **Trascrizione audio con Whisper**: carica un `.mp3`, `.m4a` o `.wav`,
  spunta l'opzione nel pannello e premi «Carica e genera». La trascrizione avviene
  localmente; il testo ottenuto crea la lezione con il flusso normale.
  Usa il modello Whisper `base` con accelerazione multi-core: la qualità
  resta invariata, ma su computer con 8 core la trascrizione è circa 7 volte
  più rapida. Il modello si cambia in **Impostazioni** (`tiny`, `base`, `small`).
  La trascrizione viene salvata nella cache Whisper fuori dal progetto
  (`%LOCALAPPDATA%\GeneratoreLezioni\whisper_cache`, o nella cartella
  indicata da `MINDSMITH_WHISPER_CACHE`): rigenerare lo stesso
  file con lo stesso modello la riutilizza immediatamente. Durante il lavoro
  il pannello mostra percentuale e tempo residuo stimato e permette di
  annullare la trascrizione.
- **Trascina nella categoria**: nuova attività interattiva (l'LLM la crea solo
  quando il materiale offre categorie nette): elementi da smistare su 2-3
  colonne con drag & drop o tap; punteggio al primo collocamento. Valida dal
  validatore e visualizzata nel player.
- **Mappa del percorso**: sotto la barra di avanzamento le stazioni dei moduli
  (verde = raggiunta, lampeggiante = dove sei): tap per saltare al modulo.
- **Badge collezionabili**: 10 badge sbloccati in base a come giochi (serie,
  precisione, velocità, esplorazione) con toast di sblocco e armadietto nel
  menu ☰; persistiti per lezione nel browser.
- **Restyling 69 — Faro**: trave di luce diagonale e fascio d'accento breve su
  player, pannello, hub e report; angoli più netti, reset di stampa e nessuna
  animazione nuova. Rimossi i token CSS rimasti senza uso. La stampa del player
  carica le immagini in modo pigro (`loading="lazy"`, `decoding="async"`),
  l'hub si svuota con Esc e il PIN docente va in pausa dopo 5 tentativi
  sbagliati. `tests/test_contrasto.py` controlla il contrasto dei testi nei temi
  chiaro e scuro.
- **Restyling 77 — Inchiostro**: nuova identità editoriale su player, pannello,
  hub e report: titoli con grazie, superfici di carta piatte, filetti
  d'accento al posto dei bagliori, angoli compatti. Nessuna animazione o
  `color-mix` nuovo (compatibilità iPhone invariata). Performance: via il
  filtro di sfondo sfocato dalle testate di player, pannello e hub e la
  griglia di puntini fissa del player; il documento del pannello e l'indice
  dell'hub viaggiano compressi (gzip) quando il browser li accetta. L'hub
  rimette le aree sicure del notch nei padding del corpo. La configurazione
  in cache si invalida sui nanosecondi e restituisce una copia; una POST con
  JSON che non è un oggetto risponde 400 con un messaggio chiaro.
  `tests/test_restyling_visual.py` controlla il layer e queste correzioni.
- **Restyling 78 — Inchiostro, finiture**: anche attività, opzioni,
  flashcard, mappa e controlli del player diventano piatti (filetto d'accento
  a sinistra sulle attività, niente bagliori); tessere e frecce squadrate nel
  pannello e nell'hub, elenchi del report con pallini d'accento. Performance:
  tolte le animazioni infinite rimaste (icona della slide, medaglia del
  riepilogo, pulsante di stato del pannello che ridisegnava l'ombra a ogni
  frame). Accessibilità: terra principale (`role="main"`) su pannello e hub e
  tasto `/` che porta alla ricerca dell'hub. `tests/test_restyling_visual.py`
  controlla il layer e queste correzioni.
- **Restyling 79 — Inchiostro sulle ultime superfici**: stessa livrea
  editoriale (titoli con grazie, bottoni piatti d'accento, angoli compatti)
  anche nelle stampe del player (report studente e versione stampabile),
  nel ripiego iPhone degli HTML singoli, nelle pagine di errore di player e
  ZIP e nella GUI classica tkinter ("Genera" è il bottone d'accento).
  Performance: documento del pannello e indice dell'hub compressi una volta
  sola e riusati dalla cache; un Range HTTP con cifre enormi non blocca più
  il server; rimossa la guardia morta `pin_classe` dal registro delle rotte.
  Nell'hub il tasto Invio apre la prima lezione visibile. Test:
  `tests/test_restyling_visual.py`.
- **Restyling 81 — Penna**: rifinitura tipografica su tutto il player:
  selezione d'accento, contorno di focus visibile, numeri tabulari per
  punteggi e contatori, scorrimento fluido che rispetta la preferenza di
  riduzione del movimento. Nessuna animazione nuova (compatibilità iPhone
  invariata). Test: `tests/test_restyling_visual.py`.
- **Restyling 82 — Carta**: crenatura tipografica e comandi tattili più
  comodi sul player, bordi rinforzati quando il sistema chiede più contrasto,
  collegamenti leggibili in stampa su player, pannello, hub e report. Review:
  l'hub legge una sola volta la data di ogni lezione; i collegamenti
  simbolici non fanno più uscire dalla cartella servita né finiscono nello
  ZIP. Follow-up: dalla lezione servita via HTTP il menu offre "Pagina
  iniziale" per tornare all'elenco delle lezioni o al pannello. Test:
  `tests/test_restyling_visual.py`.
- **Restyling 83 — Review**: lo snapshot del pannello e la sua invalidazione
  condividono un lock (niente build doppie né dati vecchi dopo una
  generazione); le whitelist restituiscono copie. Il server locale incluso
  nello ZIP controlla l'header Host e manda CSP e intestazioni di isolamento.
  Follow-up: dalla lezione servita via HTTP il menu ha "Copia link". Test:
  `tests/test_restyling_panel.py`.
- **Restyling 84 — Review**: cache degli host e dell'IP LAN del pannello sotto
  lock (una sola ricostruzione alla volta); stato del job e log letti sotto
  lock; l'upload riporta i veri flag "sostituito"/"copia"; il foglio CSS
  dell'hub è protetto da un lock e il nome lezione è quotato in modo stretto.
  Anche `avvia_qui.py` dello ZIP rifiuta le POST (405) e non elenca le
  cartelle. Follow-up: "Copia link" avvisa se il link è localhost (vale solo
  su quel PC). Test: `tests/test_restyling_panel.py`.
- **Restyling 85 — Review**: `UPLOADED` e la cache delle info lezioni del
  pannello sono protetti da lock (una sola scrittura/lettura alla volta);
  `_resolve_source` registra il materiale sotto lock. `logs/panel_errors.log`
  ruota quando supera 1 MB (si tiene la coda). Test:
  `tests/test_restyling_panel.py`.
- **Restyling 86 — Review**: i globali di `sources.py` (`_OCR_LINGUE`,
  `_WHISPER_MODEL`/`_WHISPER_BACKEND`, `_TRANSCRIBE_PROGRESS`) sono protetti
  da lock: una sola esecuzione di Tesseract alla volta e niente scritture
  sovrapposte da job paralleli. Test: `tests/test_restyling_api_security.py`.
- **Follow-up — Note docente per slide**: nel pannello, nell'editor delle
  slide, c'è ora un campo "Note private del docente" (max 2000 caratteri)
  salvato nella lezione (campo `note` in `lesson-data.js`) e non mostrato
  agli studenti. Validato in `new_lesson.validate_slide_edit`.
- **Restyling 87 — Vetro**: nuovo layer su player, pannello, hub e report:
  superfici leggermente traslucide (backdrop-filter), angoli più dolci,
  ombre morbide; nessun token nuovo, nessuna animazione. Test:
  `tests/test_restyling_visual.py`.
- **Follow-up — Download log filtrato**: il pulsante "Scarica log per
  assistenza" ha ora un selettore (Tutti / Solo errori / Solo recenti)
  che filtra il contenuto dello ZIP scaricato (`/api/logs_download?tipo=...`).
- **Fix iPhone — fine lezione**: su iPhone, arrivati all'ultima slide,
  "Vedi risultati" poteva non portare al riepilogo. Sul telefono ora scorre
  la pagina intera (la barra di navigazione resta in fondo) e il pulsante
  sceglie il contenitore che scorre davvero, con salto diretto e una rete di
  sicurezza; anche lo swipe a sinistra sull'ultima slide apre il riepilogo.
  Test: `tests/test_restyling_player.py` (prova anche in Chrome mobile).
- **Sicurezza del pannello e delle lezioni**: le API sono raggiungibili solo
  da localhost (le vecchie eccezioni per la classifica e per il timer di classe
  non esistono più:
  il player dello studente non chiama il server). L'header `Host` deve essere
  un indirizzo di questa macchina (blocca il DNS-rebinding) e le POST con origine
  esterna vengono rifiutate. Le POST con `Content-Length` negativo o ambiguo,
  o con `Transfer-Encoding` (che `http.server` non decodifica), vengono
  rifiutate con 400 e la connessione viene chiusa: il confine del corpo non
  può far leggere una richiesta al posto di un'altra. Il server delle lezioni e
  l'hub accettano solo GET/HEAD: una POST risponde 405 e chiude la connessione.
  Da una cartella lezione si
  scaricano solo i file che il
  player chiede davvero (index, CSS, JS, dati, manifest, service worker e asset
  audio/immagini): `report.html` con le valutazioni, le copie `*_singola.html`
  interne e gli elenchi delle cartelle rispondono 404. Se imposti un **PIN
  docente** in Impostazioni, è richiesto per ogni operazione che modifica
  qualcosa — non solo per le
  impostazioni. Con PIN vuoto l'unica protezione è il controllo di loopback.
  Tutte le risposte (pannello, lezioni, hub) portano anche
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `X-Frame-Options: DENY`, `Cross-Origin-Opener-Policy: same-origin`,
  `Permissions-Policy` (niente camera/microfono/
  posizione) e una `Content-Security-Policy` che consente solo risorse locali
  (più `data:` per le immagini incorporate e `'unsafe-inline'` per gli script
  e gli stili che il player e il pannello costruiscono in pagina): niente
  plugin, niente `<base>` iniettati, niente esfiltrazione verso altri host.
  Il player dichiara una CSP equivalente anche nel documento (`<meta>`): il file
  unico conserva la difesa pure aperto da `file://`, senza le intestazioni del
  server.
  Il suffisso `_singola.html` è riservato agli export del pannello: un
  materiale caricato non può prendersi quel nome e venire servito dalla stessa
  origine delle API. Il CSV del report di classe (`tools/class_report.py`) neutralizza
  anche le celle che iniziano con `=`/`+`/`-`/`@`: un nome studente non può
  diventare una formula quando il docente apre il file in Excel (stessa
  neutralizzazione nelle celle per-slide dell'export del player). Nel pannello
  non ci sono più gestori inline (`onclick` nell'HTML):
  le azioni delle righe viaggiano come `data-act`/`data-name`, così un nome
  file con apostrofo (`l'acqua.docx`) non rompe più i bottoni Genera/Modifica.
  Anche i dialoghi del pannello (conferme, PIN, rinomina, editor) e l'avvio
  della modalità esame nel player sono **finestre in pagina**, non più
  `alert`/`prompt` di sistema; le finestre modali si chiudono con Esc e
  trattengono il Tab. Il tema iniziale segue scelta salvata → tema da
  `config.json` → preferenza di sistema, invece di forzare sempre lo scuro;
  la barra colorata del browser (`theme-color`) si aggiorna con il tema.
- **Restyling 88 — Quarzo**: nuovo layer su player, pannello, hub e report:
  superfici piene dai raggi generosi, testata e barra di navigazione staccate
  come schede, gerarchia tipografica più ariosa, controlli a pillola; rimossa
  la sfocatura residua del layer 87, nessun token o `color-mix` nuovo,
  nessuna animazione nuova, stampa azzerata. Test: `tests/test_restyling_visual.py`.
- **Restyling 88 — Review**: consegna dei job FIFO atomica in `JobManager`
  (la coda non può più essere scavalcata tra la fine di un lavoro e il
  successivo), cache di `load_config` legata anche agli override d'ambiente,
  salvataggio impostazioni che svuota subito stato/IP/host/selftest, log
  errori del pannello serializzato con lock e riscritto in modo atomico,
  porta obbligatoria anche per gli IP letterali in LAN, controllo SSRF basato
  su `is_global`, freno anti-abusi anche sulla GET retrocompatibile
  `/api/build`, U+2028/U+2029 escapati anche nel file unico.
- **Follow-up — Profilo ricordato, Ctrl+Invio nel testo, badge "In classe"**:
  il pannello conserva durata/livello/obiettivo scelti (localStorage, condiviso
  fra schede); Ctrl+Invio genera anche dal campo "Da testo"; nell'hub la
  lezione condivisa per la classe porta il badge "In classe".
- **Restyling 89 — Bottega**: nuovo layer su player, pannello, hub e report:
  atelier editoriale con filetti doppi, ombre nette stampate, angoli compatti
  e controlli squadrati; rimossi i selettori generici morti `.card/.panel/.box`
  dei layer 87-88 (la sfocatura era già annullata). Test: `tests/test_restyling_visual.py`.
- **Restyling 89 — Review**: cache LLM protetta da lock e chiavi che includono
  l'accessibilità del profilo; voce negativa in cache gzip per i file che non
  conviene comprimere; `fsync` sul salvataggio impostazioni; errori di rete
  gestiti nelle chiamate fetch dell'editor/HTML singolo del pannello; errore
  di quota distinto nell'import della progressione del player.
- **Follow-up — Scarica ZIP dal pannello**: nuova rotta locale
  `GET /api/export_zip?lesson=...` che costruisce lo ZIP in memoria (senza
  file temporanei) con player, launcher e LEGGIMI, più il pulsante `ZIP`
  nella riga di ogni lezione.
- **Restyling 90 — Grafite**: nuovo layer su player, pannello, hub e report:
  scheda tecnica piatta, angoli netti, filetti d'accento, etichette
  monospaziali maiuscole e nessuna ombra. Test: `tests/test_restyling_visual.py`.
- **Restyling 90 — Review**: `shared_lesson` scrive con `write_text_atomic`
  (niente `.tmp` fisso condiviso tra schede) e valida i percorsi risolti dentro
  `BASE`; `lesson_admin` usa lo stesso helper atomico per aggiornare
  `index.html` dopo una rinomina.
- **Follow-up — Copia testo slide**: nel menu del player nuova voce che copia
  il testo visibile della slide corrente (con fallback `textarea` anche dal
  file singolo); il ripiego di copia è ora un helper condiviso con "Copia link".
- **Restyling 91 — Velluto**: nuovo layer su player, pannello, hub e report:
  raggi morbidi, gradienti del marchio, ombre diffuse e bordi luminosi.
  Test: `tests/test_restyling_visual.py`.
- **Restyling 91 — Review**: il salvataggio dei materiali rifiuta cartelle o
  collegamenti con lo stesso nome del file e non segue i symlink nel `chmod`;
  `rigenera_player` scrive lo stamp `stato/.player_update.json` in modo atomico.
- **Follow-up — Link alla slide**: lezione condivisibile con ancora
  `#slide=N` (o `#sN`, base 1); "Copia link" include la slide corrente e
  all'apertura si atterra lì (il percorso `?attivita=N` resta prioritario).
- **Giro 92 — Review e follow-up**: whisper.cpp scarica il modello una sola
  volta alla volta in un temporaneo univoco, riattende il figlio dopo il kill
  e chiude lo stderr; la build da testo incollato rilascia il lock se
  `mkstemp` fallisce. Il pannello ora ricorda anche le opzioni avanzate di
  generazione (forza, file unico, Whisper). Test: `tests/test_restyling_panel.py`.
- **Giro 93 — Review service worker**: lo SW della lezione ora intercetta e
  mette in cache solo le richieste sotto lo scope della lezione, non più
  qualsiasi GET same-origin (es. `/api/state` del pannello). Test:
  `tests/test_restyling_player.py`.
- **Giro 94 — Appunti personali e Ascolta slide**: nel menu del player due
  nuove funzioni. "Appunti slide" apre un pannello sotto la slide, salva gli
  appunti sul dispositivo e li include nella progressione esportata/importata;
  "Ascolta slide" legge il testo con la sintesi vocale del browser (voce
  italiana se disponibile), si ferma al cambio slide e si nasconde se l'API
  non c'è. Review: "HTML singolo" del pannello apre la nuova scheda dentro il
  gesto dell'utente (niente più popup bloccati dopo gli await). Test:
  `tests/test_restyling_player.py`.
- **Restyling 95 — Progetto**: nuovo layer su player, pannello, hub e report:
  carta millimetrata, bordi netti, etichette monospaziali maiuscole, filetti
  d'accento e nessuna ombra. Test: `tests/test_restyling_visual.py`.
- **Giro 95 — Review e follow-up**: `panel._deps()` non duplica più `tools` in
  `sys.path` a ogni chiamata; nel pannello appunti del player c'è "Scarica
  appunti" che esporta tutte le note in un file Markdown ordinato per slide.
- **Giro 96 — Piano di studio**: nel pannello finale del player un riquadro
  "Piano di studio" propone i prossimi passi reali (attività mancanti, slide
  da rivedere, appunti da scaricare) con pulsanti diretti. Gli appunti
  salvano subito la nota locale ma rimandano di 350 ms il salvataggio
  dell'intera progressione (meno serializzazioni mentre si digita). Test:
  `tests/test_restyling_player.py`.
- **Restyling 97 — Rivista**: nuovo layer su player, pannello, hub e report:
  impaginazione editoriale con testata a banda d'accento, titoli serif
  corsivi, goccia sul primo paragrafo, schede con filetto laterale e
  paginazione a pillola. Test: `tests/test_restyling_player.py`.
- **Giro 97 — Ascolta lezione e review**: nuova voce "Ascolta lezione" che
  legge dalla slide corrente fino alla fine avanzando da sola (salta le slide
  senza testo, si ferma cambiando slide o premendo di nuovo); il download dei
  log invia `Cache-Control: no-store`.
- **Restyling 98 — Quiete**: rifinitura calma e leggibile su player, pannello,
  hub e report: colonna centrata (900/980/1040 px), misura di lettura a 72ch,
  lettere opzione ad alto contrasto, stati disabled e focus espliciti,
  bersagli tactili da 44px su puntatori grossi, righe alternate nel report.
  Test: `tests/test_restyling_visual.py`.
- **Evoluzioni punto 8**: ricerca full-text nel contenuto delle lezioni dal
  pannello (`GET /api/search`, indice in memoria, accenti ignorati); import ZIP
  con estrazione asset in streaming e controllo anti zip-bomb; icone PWA
  (`icon.svg` + manifest) e skip-link/aria-label per l'accessibilità; test E2E
  browser sul vero flusso di import ZIP e test automatico di layout mobile/
  tablet senza overflow. Test: `tests/test_followup_evolutions.py`,
  `tests/test_browser_e2e.py`.
- **Giro 99 — Velocità di lettura e review**: nel menu del player, accanto ad
  "Ascolta slide/lezione", una tendina sceglie la velocità della sintesi
  vocale (0.75×, 1×, 1.25×, 1.5×): la scelta è ricordata sul dispositivo e
  vale per ogni lettura (anche da una slide all'altra in "Ascolta lezione").
  Review: l'hub definisce `--font-mono` (usato dalle etichette ma mai
  dichiarato: cadeva sul font di ripiego); l'estratto della ricerca nel
  contenuto ora si posiziona sul termine trovato anche quando la query è
  senza accenti e il testo no ("citta" trova "città"). Test:
  `tests/test_restyling_player.py`.
- **Restyling 100 — Rinascita**: restyling grafico **completo e totale** su
  tutte e quattro le superfici (player della lezione, pannello docente, hub
  LAN, report docente/classe) e sulla GUI classica tkinter. I neutri blu-navy
  lasciano il posto a una livrea calda "carta e inchiostro" (avorio in tema
  chiaro, caffè/inchiostro in quello scuro), con il marchio storico
  rosa→ambra invariato; la tipografia abbandona il serif corsivo dei giri
  77/97 per un grotesk di sistema deciso e ben gerarchizzato. Nuova geometria
  coerente: schede arrotondate con ombre calde, linguette del pannello
  ridisegnate come controllo segmentato, tessere-statistica con numeri
  tabellari, lettere-quadrate (squircle) per le icone di lezione e modulo,
  foglio-slide con linea d'accento superiore, attività come schede,
  navigazione e menu riordinati; focus visibile, bersagli touch da 44 px,
  `prefers-contrast`/`forced-colors` e stampa tutti aggiornati. I contrasti
  testo/sfondo restano verificati ≥ 4.5:1 dal test dedicato; i `theme-color`
  di pannello, player, hub, manifest e report seguono la nuova palette.
  Pulizia: rimossa la costante JavaScript morta `IS_LOCAL_FILE` (mai usata).
  Test: `tests/test_restyling_visual.py` (sezione Restyling 100).
- **Restyling 100 — Review e follow-up**: il menu a tendina di «Compila il
  vuoto» ora resta dentro il viewport anche sugli iPhone con schermo basso
  (`max-height` con scorrimento, `overscroll-behavior`, e posizionamento che
  si apre sopra il campo quando sotto non c'è spazio): prima le opzioni
  lunghe potevano uscire dallo schermo ed essere irraggiungibili.
  `rigenera_player` (pulsante «Aggiorna il player» e aggiornamento automatico
  all'avvio) ora scandisce anche la sottocartella `lezioni/`, oltre alla root
  legacy: con la migrazione delle lezioni in `lezioni/` il refresh globale
  trovava zero cartelle e scriveva comunque lo stamp di «aggiornato», lasciando
  i player esistenti alla grafica vecchia. Aggiornati di conseguenza player,
  report e HTML singoli delle lezioni presenti. Test:
  `tests/test_player_css.py` (menu mobile Compila),
  `tests/test_restyling_panel.py` (refresh da `lezioni/`).

## Diagnostica LLM (pannello)

- Il pannello mostra lo stato LLM (modello attivo/configurato, ultimo probe, timeout/TTL, budget, riepilogo categorie, storico e fallback).
- "Prova modello ora" esegue un probe per-candidato (OK/errore/categoria: timeout, auth, modello assente, risposta vuota, router down) e salva lo storico locale; il budget globale (`llm_probe_budget_s`, 10-120s) limita la durata totale del probe multi-modello.
- "Report diagnostico" esporta un JSON redatto (solo tecnico o con log redatti) per supporto.
- "Diagnostica rapida" aggrega rete + stato LLM + esito `check_env`.
- La generazione resta bloccata se nessun modello LLM risponde; in caso di degrado prova fallback automatico su modello attivo.
