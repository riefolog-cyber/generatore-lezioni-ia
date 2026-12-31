# Report — Restyling 100 «Rinascita»

Data: 31/12/2026 · Ramo: `senza-voce` · Baseline: `d2f76cd`

Intervento autonomo di **restyling grafico completo**, pulizia del codice,
review e fix di follow-up su tutto il repository.

---

## 1. Baseline (prima delle modifiche)

- Suite completa: **868 test passati, 5 saltati** (≈3 min).
- `pyflakes src tools tests`: pulito; `ruff` (policy F) e `mypy`: puliti.
- Il prodotto aveva accumulato **11 layer di restyling** (dal 67 al 98)
  sovrapposti sugli stessi quattro fogli: l'identità visiva risultava stratificata
  (navy/blu, serif corsivo da rivista, mono maiuscolo da Grafite, angoli ora
  netti ora molto arrotondati).
- Palette blu-navy `#0d1628 / #131e33 / #eef3ff`, accento storico
  rosa→ambra `#e5566f → #ff8a3d`.

## 2. Nuova identità: «Rinascita»

Cambio di **sistema**, non semplice ritocco: i neutri passano dal blu freddo a
una scala **calda carta/inchiostro**, mantenendo invariato il marchio
rosa→ambra (vincolo di riconoscibilità e di test).

- **Tema scuro «caffè/inchiostro»**: sfondo `#1a150d`, superfici
  `#221a10 / #302514`, testo `#f8f0df`, secondario `#c4b493`, linee calde.
- **Tema chiaro «avorio/carta»**: sfondo `#f7f1e2`, carta `#fffdf5 / #f4ead3`,
  inchiostro `#2a2010`, secondario `#6d5d3d`.
- **Tipografia**: abbandonati il serif corsivo (Georgia) e il mono ovunque:
  grotesk di sistema (`Segoe UI Variable`, `system-ui`) con titoli 850,
  crenatura e interlinea dedicate; il mono resta solo a log, codice e contatori.
- **Forme**: schede a 20 px, controlli a 10-12 px, pillole solo per chip/badge;
  tessere-icona **squircle** con lettera in inchiostro scuro sul gradiente.
- **Pulsante primario**: gradiente del marchio con **testo in inchiostro scuro**
  `#2e1206` (contrasto 4.9:1 sul rosa e 7.5:1 sull'ambra: il bianco sul lato
  ambra dava solo 2.35:1).

### Superfici coinvolte (le «quattro superfici» + GUI)

1. **Pannello docente** (`tools/panel_ui/panel.css`, `index.html`, `panel.js`):
   testata, hero con statistiche, **linguette della generazione ridisegnate come
   controllo segmentato**, zona di caricamento, schede lezione con tessere
   lettera e pillola «Apri», registro/log, impostazioni, diagnostica,
   finestre modali e QR, stato, scrollbar, focus ring, stampa, mobile,
   `prefers-contrast`/`forced-colors`.
2. **Player della lezione** (`tools/player_assets/base.css`, `main.js`,
   `player_template.py`): testata e chip, mappa moduli a squircle, **foglio
   slide** con linea d'accento superiore, copertina, domande e opzioni,
   narrazione, attività (quiz, V/F, sequenza, abbinamenti, compila, scenario,
   trova-errore, classificazione, flashcard), navigazione a pillola con dot,
   menu, ricerca, panoramica, modali, riepilogo, badge, stampa, mobile.
3. **Hub LAN** (`tools/hub.css`, `src/start_lesson.py`): testata, ricerca,
   griglia lezioni con tessere e azione «Apri», stato vuoto, stampa.
4. **Report docente/classe** (`tools/report_style.py`): testata a tessera,
   statistiche, tabelle con righe alternate calde, note, stampa.
5. **GUI classica tkinter** (`src/app.py`): stessa palette calda e font grotesk.

I `theme-color` di pannello, player, hub, manifest PWA e report sono stati
allineati ai nuovi colori (`#1a150d` scuro / `#f7f1e2` chiaro); aggiornati anche
i colori delle pagine di errore integrate nel player e nel server ZIP.

## 3. Accessibilità e verifiche di layout

- **Contrasto WCAG AA** mantenuto e verificato dai test che leggono i colori
  direttamente dai token (`tests/test_contrasto.py`): tutte le coppie
  testo/sfondo (incluso il secondario) sono ≥ 4.5:1 in entrambi i temi
  (valori misurati: minimo ~5.2:1 sul chiaro, ~7.4:1 sullo scuro).
- **Mobile reale**: audit con Chrome headless a larghezze **390 / 360 / 320 px**
  con **dati veri (4 lezioni)** e proxy delle API: nessun overflow orizzontale;
  le linguette diventano a tutta larghezza; i filtri del profilo e i gruppi
  «etichetta + controllo» si impilano e non debordano.
- Bersagli touch da 44 px, focus visibile, `prefers-reduced-motion`,
  `prefers-contrast: more`, `forced-colors: active` e stampa tutti aggiornati.
- I test browser della suite (rendering CSS, grading, a11y smoke, E2E pannello)
  girano con Chrome/Edge reale e sono rimasti verdi.

## 4. Pulizia e codice morto

- Rimossa la costante JavaScript **`IS_LOCAL_FILE`** in `main.js`: dichiarata
  ma mai usata (verifica con scanner AST/regex su Python e JS + grep).
- Audit completo di funzioni/classi/moduli Python: **nessun modulo o funzione
  top-level morta** (tutti i moduli `tools/` sono importati; le funzioni
  apparentemente «solo test» sono API pubbliche o helper di test). `pyflakes`
  e `ruff` (policy F) confermano zero inutilizzati/indefiniti.
- Pulizia dei miei artefatti di verifica (demo lezione, report/hub temporanei,
  pagine sonda) e delle cache rigenerabili (`__pycache__`, `.pytest_cache`,
  `.mypy_cache`, `.ruff_cache`); i dati utente in `lezioni/` **non** sono stati
  cancellati.

## 5. Review e fix di follow-up (oltre al restyling)

### 5.1 Menu «Compila il vuoto» su iPhone/schermi bassi

Il menu a tendina delle alternative poteva aprirsi oltre il bordo inferiore
dello schermo, con opzioni lunghe irraggiungibili (problema già risolto sul
ramo parallelo `cf55b0c`, non presente in questo). Fix applicato:

- CSS `.cmpmenu`: `max-width: calc(100vw - 16px)`,
  `max-height: calc(100vh/100dvh - 32px)`, scorrimento interno con
  `overscroll-behavior: contain` e momentum iOS.
- JS: il menu si **misura dopo l'apertura**, si ribalta sopra il campo quando
  sotto non c'è spazio e viene sempre clampato nel viewport.
- Nuovo test browser dedicato in `tests/test_player_css.py`
  (`test_menu_compila_accessibile_e_completabile_su_viewport_mobile`,
  viewport 360×320, 6 opzioni, menu completabile).

### 5.2 «Aggiorna player» e auto-aggiornamento non raggiungevano `lezioni/`

Con la migrazione dell'output in `lezioni/`, `rigenera_player` globbava solo
`base/*_lesson` e `base/*_singola.html`: trovava **zero** elementi nella root,
ma scriveva comunque lo stamp di «aggiornato», così il pulsante
**Aggiorna il player** e l'aggiornamento automatico all'avvio non aggiornavano
le lezioni realmente presenti nella sottocartella (restando alla grafica e ai
fix vecchi). Ora la scansione usa `common.lesson_roots()` (root legacy **e**
`lezioni/`), con dedup; anche gli HTML singoli sciolti in entrambe le radici
vengono riallineati. Aggiunto test di regressione
`test_rigenera_scansiona_anche_sottocartella_lezioni`.

Di conseguenza sono stati **rigenerati con il player 100** i contenuti locali:
3 cartelle lezione, l'HTML singolo dentro la lezione e i 2 HTML singoli sciolti
in `lezioni/` (file generati, non tracciati da git).

## 6. Verifica finale

- Suite completa: **876 test passati, 5 saltati** (baseline 868: +8 test nuovi
  tra Restyling 100, menu Compila mobile e refresh `lezioni/`).
- `pyflakes src tools tests`: 0 · `ruff check`: All checks passed ·
  `mypy --config-file config/mypy.ini .`: Success (83 file).
- Verifiche visive con browser reale su pannello (temi scuro/chiaro), player
  (copertina, quiz con esiti, temi), hub e report; audit overflow mobile
  390/360/320 px con dati reali.

## 7. Rispondere alla domanda su iPhone

Su iPhone le attività «non si vedono bene» di solito **non** dipende dal CSP
(di fatto autorizza gli script del player: `'self' 'unsafe-inline'`):

- **Anteprima di Mail/File/WhatsApp (QuickLook)**: per sicurezza iOS **non
  esegue JavaScript** nell'anteprima dell'allegato. Le attività interattive
  (correzione automatica, punteggi, menu personalizzati) quindi non funzionano
  nell'anteprima; il file singolo incorpora però un **ripiego statico** con
  controlli nativi (radio, menu, campi, `<details>`) per leggere e compilare.
  Per l'esperienza completa bisogna **aprire il file in Safari**
  (condividi → «Apri in Safari», oppure Salva in File e poi aprilo con Safari),
  o meglio usare il **link http://...** servito dal pannello/hub sulla stessa
  Wi-Fi (l'indirizzo LAN e il QR sono nel pannello).
- **Se aperto in Safari e il problema è un menu che esce dallo schermo**: era
  il bug del menu Compila, ora corretto (§5.1); le lezioni già generate vanno
  aggiornate con «Aggiorna il player» (oppure sono già state rigenerate in
  questa sessione).
- **Vecchia cache/service worker**: il player usa cache con impronta di
  versione e `bust_cache`; se una pagina sembra vecchia, ricaricare o usare
  «Aggiorna il player».
- Funzioni che richiedono gesto/secure-context (audio automatico, appunti,
  download di file) su iOS funzionano solo dopo un tocco e in Safari; la
  sintesi vocale e i download dei report sono pensati per quel contesto.

## 8. File modificati (18 file tracciati + il presente report)

- Grafica: `tools/panel_ui/panel.css`, `tools/hub.css`,
  `tools/player_assets/base.css`, `tools/report_style.py`.
- Temi/colori: `tools/player_template.py`, `src/app.py`, `src/start_lesson.py`,
  `tools/export_zip.py`, `tools/panel_ui/index.html`, `tools/panel_ui/panel.js`,
  `tools/player_assets/main.js`.
- Manutenzione: `src/rigenera_player.py` (scan `lezioni/`).
- Test: `tests/test_restyling_visual.py`, `tests/test_restyling_panel.py`,
  `tests/test_restyling_player.py`, `tests/test_restyling_api_security.py`,
  `tests/test_player_css.py`.
- Documentazione: `docs/LEGGIMI.md`, `docs/REPORT_RESTYLING_100.md`.
