// Tema chiaro/scuro pannello (icona in alto, persistente)
function applyPanelTheme(tt){
  document.documentElement.dataset.theme = tt;
  try{localStorage.setItem('panel-theme', tt);}catch(e){}
  const b = document.querySelector('#btnTheme');
  const sun = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.1M12 19.4v2.1M2.5 12v0h2.1M19.4 12h2.1M5.2 5.2l1.5 1.5M17.3 17.3l1.5 1.5M18.8 5.2l-1.5 1.5M6.7 17.3l-1.5 1.5"/></svg>';
  const moon = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M20.5 14.2A8.6 8.6 0 1 1 9.8 3.5 7 7 0 0 0 20.5 14.2z"/></svg>';
  if (b) {
    b.innerHTML = tt === 'dark' ? sun : moon;
    // l'etichetta dice cosa succede premendo, non lo stato attuale
    const label = tt === 'light' ? 'Passa al tema scuro' : 'Passa al tema chiaro';
    b.setAttribute('aria-label', label);
    b.title = label;
  }
  const m = document.querySelector('meta[name="theme-color"]');
  if (m) m.content = tt === 'light' ? '#edf1f7' : '#090f1c';
}
let _startTheme = 'dark';
try { _startTheme = localStorage.getItem('panel-theme') || ''; } catch(e) {}
if (_startTheme !== 'light' && _startTheme !== 'dark')
  _startTheme = (window.matchMedia && matchMedia('(prefers-color-scheme: light)').matches) ? 'light' : 'dark';
applyPanelTheme(_startTheme);
// Se il tema viene cambiato da un'altra scheda (pannello o hub), allinea
// questa senza ricaricare: la scelta resta una sola, `panel-theme`.
window.addEventListener('storage', e => {
  if (e.key === 'panel-theme' && (e.newValue === 'light' || e.newValue === 'dark'))
    applyPanelTheme(e.newValue);
});
const $ = s => document.querySelector(s);
let busy = false;
let serverRetryAt = 0;
let serverRetryStep = 0;
let _stateSig = '';
let _autoUpdChiuso = false;   // avviso di aggiornamento all'avvio chiuso con un clic
// Chiudere la scheda a meta' generazione uccide il job in corso (il worker
// vive nel processo del pannello): almeno il browser chiede conferma.
window.addEventListener('beforeunload', e => {
  if (busy) { e.preventDefault(); e.returnValue = ''; }
});
const esc = s => String(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
const escAttr = s => esc(s).replace(/`/g,'&#96;');

// ---------------------------------------------------------------- PIN docente
// Il PIN protegge TUTTE le operazioni che modificano qualcosa (non solo due
// endpoint): viene mandato su ogni richiesta al pannello e, se il server lo
// rifiuta, chiesto una volta sola e ricordato per la sessione.
let TEACHER_PIN = '';
try { TEACHER_PIN = sessionStorage.getItem('teacher-pin') || ''; } catch (e) {}

function withPin(opts) {
  opts = opts || {};
  if (!TEACHER_PIN) return opts;
  const h = Object.assign({}, opts.headers || {}, {'X-Teacher-Pin': TEACHER_PIN});
  return Object.assign({}, opts, {headers: h});
}

// Dialoghi in pagina (niente piu' alert/confirm/prompt del browser: si
// bloccavano, non si potevano stilizzare e in questa interfaccia stonavano).
// Promise-based: dlgConferma -> bool, dlgPrompt -> stringa|null (null =
// annullato, come prompt()), dlgMsg -> si chiude con OK/Esc. Esc e clic sullo
// sfondo valgono come annullo; il Tab resta dentro la finestra.
function _dlgApri(titolo, testo, opts) {
  const ov = $('#dlgOv'), tit = $('#dlgTit'), msg = $('#dlgMsg'),
        inp = $('#dlgInp'), ok = $('#dlgOk'), no = $('#dlgNo'), extra = $('#dlgExtra');
  if (!ov || !ok || !no) return Promise.resolve(opts && opts.prompt ? null : false);
  const prima = document.activeElement;
  const promptMode = !!(opts && opts.prompt), msgOnly = !!(opts && opts.msgOnly);
  const extraMode = !!(opts && opts.extraLabel);
  tit.textContent = titolo || (msgOnly ? 'Avviso' : 'Conferma');
  msg.textContent = testo || '';
  msg.hidden = !testo;
  inp.hidden = !promptMode;
  if (promptMode) { inp.type = (opts && opts.password) ? 'password' : 'text'; inp.value = opts.def || ''; }
  ok.textContent = (opts && opts.ok) || (msgOnly ? 'Ho capito' : 'OK');
  no.textContent = (opts && opts.noLabel) || 'Annulla';
  no.hidden = msgOnly;
  if (extra) { extra.hidden = !extraMode; extra.textContent = (opts && opts.extraLabel) || ''; }
  ov.hidden = false;
  return new Promise(res => {
    const chiudi = v => {
      ov.hidden = true;
      ov.removeEventListener('keydown', suTasti, true);
      ok.onclick = no.onclick = inp.onkeydown = ov.onclick = null;
      if (extra) extra.onclick = null;
      no.textContent = 'Annulla';
      if (extra) { extra.hidden = true; extra.textContent = ''; }
      if (prima && prima.focus) prima.focus();
      res(v);
    };
    const suTasti = e => {
      if (e.key === 'Escape') { e.stopPropagation(); chiudi(promptMode ? null : (extraMode ? (opts.cancelValue ?? null) : false)); }
      else if (e.key === 'Tab') {
        const f = [inp, no, extra, ok].filter(x => x && !x.hidden && !x.disabled);
        if (!f.length) return;
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    ov.addEventListener('keydown', suTasti, true);
    ok.onclick = () => chiudi(promptMode ? inp.value : (opts && opts.okValue !== undefined ? opts.okValue : true));
    no.onclick = () => chiudi(promptMode ? null : (opts && opts.noValue !== undefined ? opts.noValue : false));
    if (extra) extra.onclick = () => chiudi(opts.extraValue);
    inp.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); ok.click(); } };
    ov.onclick = e => { if (e.target === ov) chiudi(promptMode ? null : (extraMode ? (opts.cancelValue ?? null) : false)); };
    setTimeout(() => {
      if (promptMode) { inp.focus(); inp.select(); }
      else if (msgOnly) ok.focus();
      else no.focus();
    }, 0);
  });
}
function dlgConferma(testo, okLabel) { return _dlgApri('Conferma', testo, {ok: okLabel}); }
function dlgPrompt(testo, def, password) { return _dlgApri('Inserisci', testo, {prompt: true, def: def, password: password}); }
function dlgMsg(testo) { return _dlgApri('Avviso', testo, {msgOnly: true}); }

async function askPin() {
  const pin = await dlgPrompt('Inserisci il PIN docente:', '', true);
  if (pin === null) throw new Error('Operazione annullata.');
  TEACHER_PIN = pin;
  try { sessionStorage.setItem('teacher-pin', pin); } catch (e) {}
  return pin;
}

async function pfetch(path, opts) {
  // fetch con PIN + retry una volta se il server chiede il PIN.
  opts = withPin(opts);
  let r = await fetch(path, opts);
  if (r.status !== 403) return r;
  let msg = '';
  try { msg = (await r.clone().json()).error || ''; } catch (e) {}
  if (!/PIN docente/.test(msg)) return r;
  await askPin();
  opts = withPin(opts);
  return fetch(path, opts);
}

async function api(path, opts) {
  let r;
  try {
    r = await pfetch('/api/' + path, opts);
  } catch (e) {
    const err = new Error('Server non raggiungibile. Riavvia AVVIA.bat e attendi alcuni secondi.');
    err.offline = true;
    throw err;
  }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.reason || j.error || ('Errore ' + r.status));
  if (j.ok === false) throw new Error(j.error || 'Operazione non riuscita.');
  return j;
}

function fmtSize(n) {
  if (n < 1024) return n + ' B';
  if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
  return (n / 1048576).toFixed(1) + ' MB';
}

function depChips(d) {
  const map = [
    ['python_docx', 'python-docx (.docx)'],
    ['pypdf', 'pypdf (.pdf)'],
    ['youtube_transcript_api', 'youtube-transcript-api (YouTube)'],
    ['whisper', 'Whisper (trascrizione audio locale)'],
    ['ffmpeg', 'ffmpeg (audio)'],
    ['ocr_immagini', 'OCR immagini (Tesseract)'],
  ];
  return map.map(([k, label]) =>
    `<span class="chip ${d[k] ? 'ok' : 'no'}">${d[k] ? '✓' : '✗'} ${label}</span>`).join('');
}

async function teacherPost(path, body) {
  return api(path, { method: 'POST', headers: {'Content-Type': 'application/json'},
                     body: JSON.stringify(body || {}) }); }

async function loadSettings() {
  try {
    const j = await api('settings'), s = j.settings || {};
    $('#setPorta').value = s.porta || 8341;
    $('#setUpload').value = s.max_upload_mb || 100;
    $('#setWhisper').value = s.whisper_model || 'base';
    $('#setLanIp').value = s.lan_ip_fisso || '';
    $('#setPin').value = s.pin_configured ? '••••' : '';
    $('#setPin').placeholder = s.pin_configured ? 'Lascia invariato per non rimuoverlo' : 'Nessun PIN';
    $('#clearPin').checked = false;
    if ($('#setTrashBatches')) $('#setTrashBatches').value = s.trash_keep_batches ?? 2;
    if ($('#setTrashDays')) $('#setTrashDays').value = s.trash_keep_days ?? 30;
    if ($('#setTrashAutoPrune')) {
      $('#setTrashAutoPrune').checked = !!s.trash_auto_prune;
      $('#setTrashAutoPrune').onchange = () => {
        const n = $('#trashAutoPruneNote');
        if (n) n.textContent = $('#setTrashAutoPrune').checked ? '' : 'Auto-pulizia cestino disattivata: i batch vecchi restano finché non svuoti il cestino.';
      };
    }
    const _tapn = $('#trashAutoPruneNote');
    if (_tapn) _tapn.textContent = s.trash_auto_prune ? '' : 'Auto-pulizia cestino disattivata: i batch vecchi restano finché non svuoti il cestino.';
    if ($('#setTrashWarnBatches')) $('#setTrashWarnBatches').value = s.trash_warn_batches ?? 10;
    if ($('#setTrashWarnMb')) $('#setTrashWarnMb').value = s.trash_warn_mb ?? 200;
    window._trashWarnBatches = +(s.trash_warn_batches ?? 10);
    window._trashWarnMb = +(s.trash_warn_mb ?? 200);
  } catch (e) { /* conserva i valori già inseriti */ }
}
$('#btnSaveSettings').onclick = async () => {
  const msg = $('#settingsMsg');
  msg.textContent = 'Salvataggio…'; msg.className = 'upmsg';
  try {
    const body = { porta:+$('#setPorta').value, max_upload_mb:+$('#setUpload').value,
      whisper_model:$('#setWhisper').value,
      lan_ip_fisso:$('#setLanIp').value.trim(),
      trash_keep_batches: +($('#setTrashBatches')?.value || 2),
      trash_keep_days: +($('#setTrashDays')?.value || 30),
      trash_auto_prune: !!$('#setTrashAutoPrune')?.checked,
      trash_warn_batches: +($('#setTrashWarnBatches')?.value || 10),
      trash_warn_mb: +($('#setTrashWarnMb')?.value || 200) };
    const pin = $('#setPin').value.trim();
    if ($('#clearPin').checked) body.pin_docente = '';
    else if (pin && pin !== '••••') body.pin_docente = pin;
    const j = await teacherPost('settings', body);
    if (body.pin_docente !== undefined) TEACHER_PIN = body.pin_docente || '';
    else if (pin && pin !== '••••') TEACHER_PIN = pin;
    try { sessionStorage.setItem('teacher-pin', TEACHER_PIN); } catch (e) {}
    msg.textContent = j.restart_required ? 'Salvate: riavvia per applicare la porta.' : '✓ Impostazioni salvate';
    msg.className = 'upmsg ok';
    refresh();
  } catch (e) { msg.textContent = '✗ ' + e.message; msg.className = 'upmsg err'; }
};

function lessonRow(l) {
  if (l.incompleta) {
    // build interrotta: il player c'e' ma i dati no, quindi aprire la lezione
    // darebbe un 404 su lesson-data.js. Resta in elenco (per non lasciare
    // cartelle fantasma) ma senza "Apri": si puo' solo eliminare, oppure
    // rigenerare il materiale dalla sezione 1/2.
    return `<div class="row" data-lesson-search="${escAttr(((l.title || '') + ' ' + l.name).toLowerCase())}">
      <span class="name">${esc(l.title)}<div class="meta">⚠ generazione interrotta: nessun contenuto salvato.
        Rigenera il materiale dalla sezione 1 o 2.</div></span>
      <span class="badge warn">incompleta</span>
      <button class="mini ghost" data-act="delete" data-name="${escAttr(l.name)}" title="Elimina lezione" aria-label="Elimina lezione">🗑</button>
    </div>`;
  }
  const mins = Math.max(1, Math.round((l.duration || 0) / 60));
  const inClasse = window._lanState && window._lanState.shared === l.name;
  return `<article class="lesson-card" data-lesson-search="${escAttr(((l.title || '') + ' ' + l.name).toLowerCase())}">
    <div class="lesson-head">
      <span class="ltile" aria-hidden="true">${esc((l.title || '?').trim().charAt(0).toUpperCase() || '?')}</span>
      <span class="name">${esc(l.title)}${inClasse ? ' <span class="badge exists">in classe</span>' : ''}<div class="meta">${fmtSize(l.size)} · ${mins} min</div></span>
    </div>
    <div class="lesson-actions">
      <a class="apri" href="${escAttr(l.url || ('/' + l.name + '/index.html'))}" target="_blank" rel="noopener">Apri →</a>
      <button class="mini" data-act="share" data-name="${escAttr(l.name)}" title="Scegli questa lezione da mostrare alla classe">Mostra in classe</button>
      <details class="menu">
        <summary aria-label="Altre azioni per questa lezione">⋯ Azioni</summary>
        <div class="menulist">
          <button class="mini ghost" data-act="editor" data-name="${escAttr(l.name)}">Modifica slide</button>
          <button class="mini ghost" data-act="single" data-name="${escAttr(l.name)}">HTML singolo</button>
          <button class="mini ghost" data-act="zip" data-name="${escAttr(l.name)}">Scarica ZIP</button>
          <button class="mini ghost" data-act="duplicate" data-name="${escAttr(l.name)}">Duplica</button>
          <button class="mini ghost" data-act="rename" data-name="${escAttr(l.name)}">Rinomina</button>
          <button class="mini ghost" data-act="archive" data-name="${escAttr(l.name)}">Archivia</button>
          <button class="mini ghost danger" data-act="delete" data-name="${escAttr(l.name)}">Elimina</button>
        </div>
      </details>
    </div>
  </article>`;
}
function filterLessons() {
  const q = ($('#lessonSearch')?.value || '').trim().toLowerCase();
  document.querySelectorAll('#lessons [data-lesson-search]').forEach(row => {
    row.hidden = q && !row.dataset.lessonSearch.includes(q);
  });
}
const _lessonSearch = $('#lessonSearch');
let _searchTimer = null, _searchSeq = 0;
async function cercaContenuto(q) {
  const box = $('#contentResults');
  if (!box) return;
  const testo = (q || '').trim();
  if (testo.length < 2) { box.hidden = true; box.innerHTML = ''; return; }
  const seq = ++_searchSeq;
  try {
    const r = await api('search?q=' + encodeURIComponent(testo));
    if (seq !== _searchSeq) return;
    const hits = r.results || [];
    if (!hits.length) {
      box.innerHTML = '<div class="empty">Nessun risultato nel contenuto delle lezioni.</div>';
    } else {
      box.innerHTML = hits.map(h => `<a class="sres" href="${escAttr((h.url || ('/' + h.lesson + '/index.html')) + '#slide=' + (Number(h.slide) || 1))}">
        <strong>${esc(h.title)}</strong>
        <span class="sres-slide">Slide ${Number(h.slide) || 1} · ${esc(h.slide_title || '')}</span>
        <span class="sres-snip">${esc(h.snippet || '')}</span></a>`).join('');
    }
    box.hidden = false;
  } catch (e) {
    if (seq !== _searchSeq) return;
    box.hidden = false;
    box.innerHTML = '<div class="empty">' + esc('Ricerca non disponibile: ' + e.message) + '</div>';
  }
}
if (_lessonSearch) _lessonSearch.addEventListener('input', filterLessons);
if (_lessonSearch) _lessonSearch.addEventListener('input', () => {
  clearTimeout(_searchTimer);
  _searchTimer = setTimeout(() => cercaContenuto(_lessonSearch.value), 250);
});

// Importa una lezione esportata in ZIP: il backend estrae solo dati e asset
// e ricostruisce il player con i file fidati del progetto.
const _btnImportZip = $('#btnImportZip');
const _importZipFile = $('#importZipFile');
if (_btnImportZip && _importZipFile) {
  _btnImportZip.onclick = () => _importZipFile.click();
  _importZipFile.onchange = async () => {
    const f = _importZipFile.files && _importZipFile.files[0];
    _importZipFile.value = '';
    if (!f) return;
    const msg = $('#importMsg');
    if (msg) { msg.hidden = false; msg.className = 'upmsg'; msg.textContent = 'Importazione della lezione…'; }
    if (!/\.zip$/i.test(f.name)) {
      if (msg) { msg.className = 'upmsg err'; msg.textContent = '✗ Scegli un file .zip'; }
      return;
    }
    const fd = new FormData();
    fd.append('file', f, f.name);
    try {
      const j = await api('import_lesson', { method: 'POST', body: fd });
      if (msg) {
        msg.className = 'upmsg ok';
        msg.textContent = '✔ Lezione importata: ' + (j.title || j.name) +
          (j.assets ? ' (' + j.assets + ' asset)' : '');
      }
      await refresh();
    } catch (e) {
      if (msg) { msg.className = 'upmsg err'; msg.textContent = '✗ ' + e.message; }
    }
  };
}
// Azioni sulle righe (lezioni, materiali, archivio): delega unica con
// data-act/data-name. Prima erano onclick inline con il nome dentro una
// stringa JS ('${nome}'): l'HTML decodifica &#39; in apostrofo PRIMA di
// compilare il gestore, quindi un nome come l'acqua.docx cadeva con
// SyntaxError e il bottone non faceva nulla. Con dataset il nome torna
// integro qualunque cosa contenga.
document.addEventListener('click', e => {
  const b = e.target.closest ? e.target.closest('[data-act]') : null;
  if (!b) return;
  const name = b.dataset.name || '', act = b.dataset.act;
  if (act === 'gen') gen(name);
  else if (act === 'editor') openEditor(name);
  else if (act === 'single') single(name);
  else if (act === 'zip') zipLesson(name);
  else lessonAction(name, act);
});

async function _refreshNow() {
  if (Date.now() < serverRetryAt) return false;
  try {
    const s = await api('state');
    window._stateLessons = s.lessons || [];
    window._stateSingles = s.singles || [];
    window._stateMaterials = s.materials || [];
    serverRetryAt = 0;
    serverRetryStep = 0;
    // Se l'ultima risposta era un errore la pillola di stato mostra il
    // messaggio, non i dati: si forza il ridisegno anche a firma invariata.
    if ($('#statusline').classList.contains('off')) _stateSig = '';
    // Il polling gira ogni 4s e il server mette lo stato in cache per 15s:
    // se la firma non cambia, rifare innerHTML di elenchi e chip e' lavoro
    // sprecato (e sostituisce nodi sotto il cursore). Il progresso del job
    // resta aggiornato da refreshProg, che e' separato.
    const sig = JSON.stringify(s);
    if (sig === _stateSig) return true;
    _stateSig = sig;
    const stale = $('#stale');
    if (stale) stale.hidden = !s.pipeline_stantia;
    // avviso di riallineamento automatico fatto all'avvio (chiuso con un clic)
    const au = $('#autoupd');
    if (au) {
      if (s.auto_update && !_autoUpdChiuso) {
        const txt = '✔ ' + s.auto_update + ' — clic per chiudere';
        if (au.textContent !== txt) au.textContent = txt;
        au.hidden = false;
      } else {
        au.hidden = true;
      }
    }
    // server raggiunto: via lo stato "offline" dalla pillola di stato
    $('#statusline').classList.remove('off');
    $('#statusline').innerHTML =
      `Porta ${esc(s.port)} · server locale` +
      (s.lan_bind && s.lan_ip ? ` · da tablet/telefono: <span id="lan">http://${esc(s.lan_ip)}:${esc(s.port)}/</span>`
        : ' · solo su questo PC · rete di classe non attiva');
    $('#deps').innerHTML = depChips(s.deps);
    const stL = $('#statLessons'); if (stL) stL.textContent = (s.lessons || []).filter(l => !l.incompleta).length;
    const orw = $('#outputRootWarn');
    const drw = $('#diagOutputWarn');
    const nRoot = Number(s.output_root || 0);
    if (orw) {
      if (nRoot > 0) { orw.hidden = false; orw.textContent = 'Output in root: ' + nRoot; orw.className = 'badge warn'; orw.title = 'Output generati ancora nella root (verranno migrati in lezioni/ al prossimo avvio).'; }
      else { orw.hidden = true; orw.textContent = ''; }
    }
    if (drw) {
      if (nRoot > 0) { drw.hidden = false; drw.textContent = 'Output in root: ' + nRoot; drw.className = 'badge warn'; }
      else { drw.hidden = true; drw.textContent = ''; }
    }
    const stM = $('#statMats'); if (stM) stM.textContent = (s.materials || []).length;
    const stP = $('#statPort'); if (stP) stP.textContent = s.port || '–';
    $('#uptxt').textContent = 'Più file insieme · documenti, .png/.jpg/.webp/.gif (immagini, max 10 MB) · massimo ' +
      (s.max_upload_mb || 100) + ' MB per file';

    const mats = s.materials;
    $('#materials').innerHTML = mats.length ? mats.map(m => {
      const exists = s.lessons.some(l => l.name === m.lesson && !l.incompleta);
      return `<div class="row">
        <span class="name">${esc(m.name)}</span>
        <span class="meta">${fmtSize(m.size)}</span>
        <span class="badge ${exists ? 'exists' : ''}">${exists ? 'lezione esistente' : 'caricato'}</span>
        <button class="mini" data-act="gen" data-name="${escAttr(m.name)}">Genera</button>
      </div>`;
    }).join('') : '<div class="empty">Nessun file caricato: trascina qui sopra o usa Sfoglia, poi premi «Carica e genera».</div>';

    $('#lessons').innerHTML = s.lessons.length ? s.lessons.map(lessonRow).join('')
      : '<div class="empty">Nessuna lezione generata ancora.</div>';
    filterLessons();
    const archived = s.archived || [];
    const ab = $('#archiveBox');
    if (ab) { ab.hidden = !archived.length; if (!archived.length) ab.open = false; }
    const ac = $('#archiveCount'); if (ac) ac.textContent = archived.length;
    const arch = $('#archived');
    if (arch) arch.innerHTML = archived.length ? archived.map(n =>
      `<div class="row"><span class="name">${esc(n.replace(/_lesson$/, ''))}</span>
       <button class="mini" data-act="restore" data-name="${escAttr(n)}">↩ Ripristina</button></div>`).join('')
      : '';

    const singles = s.singles || [];
    const sw = $('#singlesWrap');
    if (sw) sw.hidden = !singles.length;
    const sg = $('#singles');
    if (sg) sg.innerHTML = singles.map(f => {
      const inClasse = window._lanState && window._lanState.shared === f.name;
      return `<div class="row">
        <span class="name">${esc(lessonTitle(f.stem || f.name))}${inClasse ? ' <span class="badge exists">in classe</span>' : ''}</span>
        <span class="meta">${fmtSize(f.size)}</span>
        <a class="apri" href="${escAttr(f.url || ('/' + f.name))}" target="_blank" rel="noopener" download="${escAttr(f.name)}">Apri / salva →</a>
        <button class="mini" data-act="share" data-name="${escAttr(f.name)}" title="Scegli questa lezione da mostrare alla classe">Mostra in classe</button>
      </div>`;
    }).join('');
    return true;
  } catch (e) {
    $('#statusline').textContent = e.message;
    $('#statusline').classList.add('off');
    if (e.offline) {
      const delays = [5000, 10000, 20000, 30000];
      const wait = delays[Math.min(serverRetryStep, delays.length - 1)];
      serverRetryStep++;
      serverRetryAt = Date.now() + wait;
    }
    return false;
  }
}
// Il polling ogni 4s non deve accavallare due refresh se il server e' lento
// (o la rete locale e' intasata): una sola richiesta di stato per volta.
async function refresh() {
  if (refresh._busy) return false;
  refresh._busy = true;
  try { return await _refreshNow(); } finally { refresh._busy = false; }
}

let _logIniziato = false;
function addLog(lines, accoda) {
  const el = $('#log');
  // scorri in fondo solo se ci sei gia' vicino: chi sta rileggendo il log
  // piu' su non deve essere riportato giu' a ogni aggiornamento
  const vicino = el.scrollHeight - el.scrollTop - el.clientHeight < 48;
  if (accoda && _logIniziato) {
    // pollLog riceve i DELTA (cursore monotono): vanno ACCODATI, non
    // sostituiti — prima ogni batch cancellava le righe precedenti e in
    // generazione si vedeva solo l'ultima manciata di righe
    el.textContent += lines.join('\n') + (lines.length ? '\n' : '');
    const righe = el.textContent.split('\n');
    if (righe.length > 620) el.textContent = righe.slice(-520).join('\n');
  } else {
    el.textContent = lines.join('\n') + (lines.length ? '\n' : '');
  }
  _logIniziato = true;
  if (vicino) el.scrollTop = el.scrollHeight;
  const bb = $('#btnLogBottom');
  if (bb) bb.hidden = vicino;
}

// La barra in fondo e' tenuta bassa per lasciare spazio alle lezioni: si
// ingrandisce solo quando il docente chiede di leggere il dettaglio.
function toggleLog() {
  const el = $('#log');
  el.classList.toggle('big');
  $('#btnLogBig').textContent = el.classList.contains('big') ? '⤡' : '⤢';
  el.scrollTop = el.scrollHeight;
}
$('#btnLogBig').onclick = toggleLog;
const _logEl = $('#log');
if (_logEl) _logEl.addEventListener('scroll', () => {
  const bb = $('#btnLogBottom');
  if (bb) bb.hidden = (_logEl.scrollHeight - _logEl.scrollTop - _logEl.clientHeight < 48);
});
const _btnLogBottom = $('#btnLogBottom');
if (_btnLogBottom) _btnLogBottom.onclick = () => {
  const el = $('#log');
  if (el) el.scrollTop = el.scrollHeight;
  _btnLogBottom.hidden = true;
};
const _btnCopyLog = $('#btnCopyLog');
if (_btnCopyLog) _btnCopyLog.onclick = async () => {
  const txt = ($('#log') || {}).textContent || '';
  try { await navigator.clipboard.writeText(txt); }
  catch (e) {
    const ta = document.createElement('textarea');
    ta.value = txt; document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); } catch (e2) {}
    ta.remove();
  }
  const vecchio = _btnCopyLog.textContent;
  _btnCopyLog.textContent = 'Copiato ✓';
  setTimeout(() => { _btnCopyLog.textContent = vecchio; }, 1500);
};

async function pollLog() {
  // cursore MONOTONO assoluto fornito dal server: prima si indicizzava
  // s.lines (finestra scorrevole di 200 righe dentro un deque di 500), quindi
  // in ogni build lunga le righe saltavano o comparivano due volte.
  let cursor = -1;
  let primo = true;
  for (;;) {
    const s = await api('log?from=' + cursor);
    // primo batch (finestra corrente del server) e troncamenti sostituiscono;
    // i delta successivi si accodano a quanto gia' mostrato
    if (s.lines && s.lines.length) { addLog(s.lines, !s.truncated && !primo); primo = false; }
    if (s.cursor != null) cursor = s.cursor;
    const info = [];
    if (s.running && s.elapsed != null) info.push(s.elapsed + 's');
    if (s.queued) info.push('coda: ' + s.queued + (s.queue && s.queue[0] ? ' (' + s.queue[0] + ')' : ''));
    $('#jobinfo').textContent = info.length ? '· ' + info.join(' · ') : '';
    $('#btnCancelQ').hidden = !s.queued;
    $('#btnCancelJob').hidden = !s.running;
    if (!s.running) {
      busy = false;
      document.querySelectorAll('button').forEach(b => b.disabled = false);
      if (s.error) addLog(['✗ ' + s.error], true);
      refreshProg(true);   // stato finale della fase, non quello lasciato a meta'
      refresh();
      refreshLlmCache();
      loadBackups();
      return;
    }
    await new Promise(r => setTimeout(r, 1200));
  }
}

async function startJob(path, payload) {
  busy = true;
  addLog(['— nuova richiesta: ' + path]);
  try {
    const j = await api(path, { method: 'POST', headers: {'Content-Type': 'application/json'},
                     body: JSON.stringify(payload) });
    if (j.merged) addLog(['▶ una lezione che unisce ' + (j.sources || []).length + ' fonti: ' + (j.sources || []).join(' · ')]);
    else if (j.queued) addLog(['⏳ accodato: partirà dopo quello in corso']);
    // link rifiutati (gia' in coda, coda piena, non utilizzabili): la richiesta
    // puo' essere partita lo stesso, quindi non sono un errore della chiamata
    (j.skipped || []).forEach(s => addLog(['✗ ' + s.source + ': ' + s.reason]));
    // pollLog gira comunque, anche in coda: senza questo `busy` restava true
    // per sempre e i pulsanti "Svuota coda" / "Annulla" morivano.
    await pollLog();
    return true;
  } catch (e) { addLog(['✗ ' + e.message]); busy = false; await refresh(); return false; }
}


$('#btnCancelQ').onclick = async () => {
  // l'esito (o l'errore) finisce nel log: prima un rifiuto del server
  // restava muto e la coda sembrava svuotata lo stesso
  try {
    const j = await api('cancel_queue', { method: 'POST' });
    addLog(['— coda svuotata (' + (j.removed || 0) + ' richieste)'], true);
    refresh();
  } catch (e) { addLog(['✗ ' + e.message], true); }
};
$('#btnCancelJob').onclick = async () => {
  if (!await dlgConferma('Annullare la trascrizione audio attuale?', 'Sì, annulla')) return;
  try { await api('cancel_job', {method:'POST'}); addLog(['— annullamento trascrizione richiesto'], true); }
  catch (e) { addLog(['✗ ' + e.message], true); }
};

function profilo() {
  return { durata: $('#profDurata').value, livello: $('#profLivello').value,
           obiettivo: $('#profObiettivo').value };
}

// Il profilo scelto (durata, livello, obiettivo) resta al ricaricamento:
// prima il docente lo rimetteva a mano a ogni apertura del pannello. Stessa
// chiave condivisa fra schede, valori validati contro le option presenti.
const PROF_KEY = 'panel-profilo';
function _caricaProfilo() {
  try {
    const p = JSON.parse(localStorage.getItem(PROF_KEY) || 'null') || {};
    ['profDurata', 'profLivello', 'profObiettivo'].forEach(id => {
      const el = document.getElementById(id);
      if (!el || !p[id]) return;
      if (Array.prototype.some.call(el.options, o => o.value === p[id])) el.value = p[id];
    });
  } catch (e) {}
}
function _salvaProfilo() {
  try {
    const p = profilo();
    localStorage.setItem(PROF_KEY, JSON.stringify({
      profDurata: p.durata, profLivello: p.livello, profObiettivo: p.obiettivo }));
  } catch (e) {}
}
_caricaProfilo();
function aggiornaTempo() {
  const el = $('#tempoStimato');
  if (!el) return;
  const d = $('#profDurata') ? $('#profDurata').value : 'standard';
  const lv = $('#profLivello') ? $('#profLivello').value : 'intermedio';
  const stime = { breve: 'circa 30-40 minuti', standard: 'circa 1 ora', approfondita: 'circa 1 ora e mezza' };
  let testo = 'Tempo stimato in classe: ' + (stime[d] || 'circa 1 ora');
  if (d === 'approfondita' && lv === 'avanzato') {
    testo += ' · lezione molto densa: controlla il tempo prima di generare';
    el.className = 'tempo warn';
  } else {
    el.className = 'tempo';
  }
  el.textContent = testo;
}
['profDurata', 'profLivello', 'profObiettivo'].forEach(id => {
  const el = document.getElementById(id);
  if (el) el.addEventListener('change', () => { _salvaProfilo(); aggiornaTempo(); });
});
aggiornaTempo();
window.addEventListener('storage', e => {
  if (e.key === PROF_KEY) _caricaProfilo();
});

// ------------------------------------------------- anteprima prompt e stime
// Calcola lato server (nessuna chiamata LLM) quanto materiale entra nel prompt,
// quanti token servono e quanto tempo ci vorra'. Serve a decidere prima di
// lanciare una generazione che puo' durare minuti.
function _previewParamsFromTab() {
  const params = new URLSearchParams();
  const prof = profilo();
  params.set('durata', prof.durata);
  params.set('livello', prof.livello);
  params.set('obiettivo', prof.obiettivo);
  const active = document.querySelector('.gentabs [role="tab"][aria-selected="true"]');
  const tab = active ? active.id : 'tabFile';
  if (tab === 'tabText') {
    const t = ($('#txtBody')?.value || '').trim();
    if (t.length < 50) return { error: 'Incolla almeno 50 caratteri di testo.' };
    params.set('text', t);
    params.set('title', ($('#txtTitle')?.value || '').trim() || 'Materiale incollato');
  } else if (tab === 'tabTopic') {
    const t = ($('#topicText')?.value || '').trim();
    if (t.length < 10) return { error: 'Descrizione troppo breve: aggiungi argomento, livello o focus desiderato.' };
    params.set('topic', t);
  } else if (tab === 'tabLink') {
    const urls = parseLinks($('#url')?.value || '');
    if (!urls.length) return { error: 'Incolla almeno un indirizzo completo (https://…).' };
    params.set('source', urls[0]);
  } else {
    const mats = window._stateMaterials || [];
    if (!mats.length) return { error: 'Carica prima un file: l’anteprima lavora sui materiali caricati.' };
    params.set('source', mats[0].name);
  }
  return { params };
}
async function anteprimaPrompt() {
  const box = $('#promptPreview');
  const btn = $('#btnPromptPreview');
  const sel = _previewParamsFromTab();
  if (sel.error) {
    if (box) { box.hidden = false; box.textContent = sel.error; }
    return;
  }
  _busy(btn, true);
  if (box) { box.hidden = false; box.textContent = 'Calcolo della stima…'; }
  try {
    const d = await api('prompt_preview?' + sel.params.toString());
    const min = Math.max(1, Math.round((d.tempo_stimato_s || 0) / 60));
    const lines = [
      'Anteprima (nessuna chiamata LLM): ' + (d.modalita || ''),
      'Modello: ' + (d.modello || '-') + ' · moduli stimati: ' + (d.moduli_stimati || 0) + ' (' + (d.moduli_min || 0) + '-' + (d.moduli_max || 0) + ')',
      'Materiale: ' + (d.caratteri_materiale || 0) + ' caratteri · prompt: ' + (d.caratteri_prompt || 0) + ' caratteri',
      'Token stimati: ~' + (d.token_ingresso_stimati || 0) + ' ingresso + ~' + (d.token_uscita_stimati || 0) + ' uscita · ' + (d.chiamate_stimate || 0) + ' chiamate LLM',
      'Tempo stimato: circa ' + (d.tempo_stimato_s || 0) + ' s (' + min + ' min)' + (d.cache_struttura ? ' · struttura già in cache (più veloce)' : ''),
    ];
    if (box) box.textContent = lines.join('\n');
  } catch (e) {
    if (box) box.textContent = 'Anteprima non disponibile: ' + e.message;
  } finally { _busy(btn, false); }
}
const _btnPP = $('#btnPromptPreview');
if (_btnPP) _btnPP.onclick = anteprimaPrompt;

// Conferma esplicita quando la stima supera 4 minuti: l'anteprima e' gia'
// calcolata dal server, qui si mostra il costo prima di partire davvero.
async function confermaStimata(path, payload) {
  try {
    const prof = payload.profilo || profilo();
    const params = new URLSearchParams({durata: prof.durata, livello: prof.livello, obiettivo: prof.obiettivo});
    if (path === 'build_text') { params.set('text', payload.text || ''); params.set('title', payload.title || ''); }
    else if (path === 'build_topic') { params.set('topic', payload.topic || ''); }
    else if (path === 'build' && payload.source) { params.set('source', payload.source); }
    else return true;
    const d = await api('prompt_preview?' + params.toString());
    if (!d || d.ok === false) return true;
    if ((d.tempo_stimato_s || 0) < 240) return true;
    const min = Math.round(d.tempo_stimato_s / 60);
    return await dlgConferma(
      'Stima prima di partire: circa ' + min + ' minuti, ~' + (d.token_ingresso_stimati || 0) +
      ' token di prompt, ' + (d.chiamate_stimate || 0) + ' chiamate LLM (modello ' + (d.modello || '-') + ').\n\nGenerare adesso?', 'Genera');
  } catch (e) { return true; }
}

// Anche le opzioni avanzate della generazione (forza, file unico,
// Whisper) restano memorizzate: il docente le sceglie una volta e le ritrova
// a ogni riapertura del pannello, come per il profilo.
const OPT_KEY = 'panel-opzioni';
const OPT_IDS = ['forceAll', 'singleAll', 'whisperAudio'];
function _caricaOpzioni() {
  try {
    const p = JSON.parse(localStorage.getItem(OPT_KEY) || 'null') || {};
    OPT_IDS.forEach(id => {
      const el = document.getElementById(id);
      if (el && typeof p[id] === 'boolean') el.checked = p[id];
    });
    // «File unico» è l'opzione predefinita: si ripristina a ogni apertura,
    // così il docente non deve spuntarla a mano ogni volta.
    const _su = document.getElementById('singleAll');
    if (_su) _su.checked = true;
  } catch (e) {}
}
function _salvaOpzioni() {
  try {
    const p = {};
    OPT_IDS.forEach(id => {
      const el = document.getElementById(id);
      if (el) p[id] = !!el.checked;
    });
    localStorage.setItem(OPT_KEY, JSON.stringify(p));
  } catch (e) {}
}
_caricaOpzioni();
OPT_IDS.forEach(id => {
  const el = document.getElementById(id);
  if (el) el.addEventListener('change', _salvaOpzioni);
});
window.addEventListener('storage', e => {
  if (e.key === OPT_KEY) _caricaOpzioni();
});

async function gen(name) {
  if (/\.(mp3|m4a|wav)$/i.test(name) && !$('#whisperAudio').checked) {
    upMsg('Per generare da audio devi spuntare «Trascrizione audio con Whisper».', false);
    return;
  }
  const payload = { source: name, force: $('#forceAll').checked,
                    single: $('#singleAll').checked,
                    whisper: $('#whisperAudio').checked, profilo: profilo() };
  if (!await confermaStimata('build', payload)) return;
  startJob('build', payload);
}

// ------------------------------------------------- lezione da mostrare agli alunni
// Un'unica finestra con tutte le lezioni: il docente sceglie QUALE lezione far
// vedere e gli alunni la ricevono intera (dall'inizio alla fine), non a pezzi.
let _focusSel = null;

function focusLabel(l) { return l.title || lessonTitle(l.name); }
function lessonTitle(name) {
  return (name || '').replace(/_singola\.html$/i, '').replace(/_lesson$/, '').replace(/_/g, ' ');
}
function _shareLessons() {
  // Cartelle lezione + file HTML singoli: entrambi si possono mostrare in classe.
  const normali = (window._stateLessons || []).filter(l => !l.incompleta);
  const singoli = (window._stateSingles || []).map(f => ({
    name: f.name,
    title: f.title || lessonTitle(f.stem || f.name),
    url: f.url || ('/' + f.name),
    duration: 0, single: true, size: f.size,
  }));
  return normali.concat(singoli);
}
function renderFocusList() {
  const box = $('#focusList');
  if (!box) return;
  const q = ($('#focusSearch').value || '').trim().toLowerCase();
  // niente lezioni incomplete: non si aprono, quindi condividerle mostrerebbe
  // agli studenti una pagina bianca
  const all = _shareLessons();
  const hits = all.filter(l => !q
    || ((l.title || '') + ' ' + l.name).toLowerCase().includes(q));
  if (!hits.length) {
    box.innerHTML = '<div class="fempty">' +
      (all.length ? 'Nessuna lezione trovata.' : 'Nessuna lezione generata ancora.') + '</div>';
    return;
  }
  box.innerHTML = hits.map(l => {
    const mins = l.duration ? Math.max(1, Math.round(l.duration / 60)) : null;
    const sel = _focusSel && _focusSel.name === l.name;
    const lettera = esc(((l.title || lessonTitle(l.name)).trim().charAt(0) || '?').toUpperCase());
    const extra = [mins ? mins + ' min' : '', l.single ? 'HTML singolo' : ''].filter(Boolean);
    return '<button type="button" data-lesson="' + escAttr(l.name) + '" class="' + (sel ? 'sel' : '') + '">'
      + '<span class="ltile" aria-hidden="true">' + lettera + '</span>'
      + '<span class="ftitle">' + esc(l.title || lessonTitle(l.name))
      + (extra.length ? ' · ' + extra.join(' · ') : '') + '</span></button>';
  }).join('');
  box.querySelectorAll('button[data-lesson]').forEach(b => {
    b.onclick = () => selectFocus(b.dataset.lesson);
  });
}
async function selectFocus(name) {
  const l = _shareLessons().find(x => x.name === name);
  if (!l) return;
  // la lezione scelta diventa anche quella "in classe": il QR principale
  // della card Condividi punterà a lei, così alunni e docente sono allineati
  try {
    const r = await pfetch('/api/lesson_action', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lesson: name, action: 'share' })
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || j.ok === false) { await dlgMsg('Condivisione fallita: ' + (j.error || r.status)); return; }
  } catch (e) { await dlgMsg('Condivisione fallita: ' + e.message); return; }
  _focusSel = l;
  renderFocusList();
  closeFocusPicker();   // scelta fatta: la finestra si chiude da sola
  loadLan();            // ricarica link/QR principali (ora puntano alla lezione)
  updateFocusQr();
}
function updateFocusQr() {
  const url = $('#focusUrl'), qr = $('#focusQr');
  if (!url || !qr) return;
  const ls = window._lanState || {};
  const lanBind = !!ls.lan_bind;
  const base = (lanBind && ls.lan_ip) ? ('http://' + ls.lan_ip + ':' + (ls.port || '')) : '';
  const link = (_focusSel && base) ? (base + (_focusSel.url || ('/' + _focusSel.name + '/index.html'))) : '';
  if (!lanBind) {
    url.value = _focusSel
      ? ('Lezione scelta: ' + focusLabel(_focusSel) + '. Riavvia in modalita rete di classe per ottenere il link.')
      : 'Rete di classe non attiva.';
    qr.hidden = true; qr.removeAttribute('src');
  } else {
    url.value = link || (_focusSel ? 'LAN non disponibile (collega il PC alla stessa Wi-Fi della classe).' : 'Scegli una lezione dalla lista.');
    if (link) {
      qr.src = '/api/qr?scale=10&url=' + encodeURIComponent(link) + '&t=' + Date.now();
      qr.hidden = false;
      qr.onerror = () => {
        qr.hidden = true;
        url.value = link + '  (QR non caricato: copia il link con il pulsante Copia link)';
      };
    } else { qr.hidden = true; qr.removeAttribute('src'); }
  }
  const now = $('#focusNow');
  if (now) {
    if (link) {
      now.textContent = 'Lezione scelta per la classe: ' + focusLabel(_focusSel) + ' - ' + link;
      now.className = 'upmsg sm mt10 ok';
    } else if (_focusSel && !lanBind) {
      now.textContent = 'Lezione scelta: ' + focusLabel(_focusSel) + '. Per farla aprire dal cellulare devi prima riavviare in modalita rete di classe.';
      now.className = 'upmsg sm mt10 err';
    } else if (_focusSel) {
      now.textContent = 'Lezione scelta: ' + focusLabel(_focusSel) + '. Collega il PC alla stessa Wi-Fi della classe per ottenere link e QR.';
      now.className = 'upmsg sm mt10';
    } else {
      now.textContent = 'Nessuna lezione scelta: premi il tasto per sceglierne una.';
      now.className = 'upmsg sm mt10 err';
    }
    now.hidden = false;
  }
}
async function single(lesson) {
  // Apriamo la scheda SUBITO, dentro il gesto dell'utente: dopo gli await il
  // browser considera scaduta l'attivazione e bloccherebbe la nuova finestra.
  const w = window.open('', '_blank');
  if (w) {
    try {
      w.opener = null;
      w.document.title = 'Preparazione HTML singolo…';
      w.document.body.textContent = 'Preparazione HTML singolo in corso…';
    } catch (e) {}
  }
  try {
    const r = await fetch('/api/export_single?lesson=' + encodeURIComponent(lesson));
    const j = await r.json().catch(() => ({}));
    if (!r.ok) {
      if (w) { try { w.close(); } catch (e) {} }
      await dlgMsg('Esportazione fallita: ' + (j.error || r.status));
      return;
    }
    const mb = (j.size / 1048576).toFixed(1);
    await dlgMsg('HTML singolo pronto (' + mb + ' MB): si apre in una nuova scheda. ' +
          'Puoi salvarlo e usarlo anche senza server (pendrive/email).');
    let aperta = false;
    if (w && !w.closed) {
      try { w.location.href = j.url; aperta = true; } catch (e) {}
    }
    if (!aperta) await dlgMsg('Il browser ha bloccato la nuova scheda: apri ' + j.url + ' manualmente.');
  } catch (e) {
    if (w) { try { w.close(); } catch (e2) {} }
    await dlgMsg('Esportazione fallita: ' + e.message);
  }
}

async function zipLesson(lesson) {
  try {
    const r = await fetch('/api/export_zip?lesson=' + encodeURIComponent(lesson));
    if (!r.ok) {
      const j = await r.json().catch(() => ({}));
      throw new Error(j.error || ('Errore ' + r.status));
    }
    const blob = await r.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = lesson + '_export.zip';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  } catch (e) { await dlgMsg('Esportazione ZIP fallita: ' + e.message); }
}

async function lessonAction(lesson, action) {
  if (action === 'delete' && !await dlgConferma('Eliminare definitivamente «' + lesson + '»? È consigliato archiviarla.', 'Elimina')) return;
  let extra = {};
  if (action === 'rename') {
    const title = await dlgPrompt('Nuovo nome della lezione:', lesson.replace(/_lesson$/, ''));
    if (!title) return;
    extra = {title: title};
  }
  const data = Object.assign({lesson: lesson, action: action}, extra);
  if (action === 'delete') data.confirm = lesson;
  try {
    await api('lesson_action', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)});
    if (action === 'share') {
      document.querySelectorAll('details.menu[open]').forEach(d => { d.open = false; });
      const l = _shareLessons().find(x => x.name === lesson);
      if (l) _focusSel = l;
      loadLan();
    }
    await refresh();
    loadBackups();
  } catch (e) { await dlgMsg(e.message); }
}

let _progNext = 0;
async function refreshProg(force) {
  // il polling gira ogni 2s: se la risposta precedente e' ancora in volo
  // (server occupato da una build) non si accavallano altre richieste; una
  // richiesta FORZATA (fine job, ritorno in primo piano) pero' non deve
  // andare persa: si segna e parte appena la precedente si chiude, cosi' lo
  // stato finale non aspetta fino a 8 s.
  if (refreshProg._busy) { if (force) refreshProg._again = true; return; }
  // a job fermo il progresso cambia di rado: si interroga ogni 8 s invece
  // di 2 (force = true lo rilegge subito, es. alla fine di un job)
  if (!force && !busy && Date.now() < _progNext) return;
  refreshProg._busy = true;
  try {
    const p = await api('progress');
    if (!p) return;
    _progNext = p.job_running ? 0 : Date.now() + 8000;
    const t = $('#progTxt');
    const gp = $('#genProgress');
    const gphase = $('#genProgressPhase');
    const gpct = $('#genProgressPct');
    const gfill = $('#genProgressFill');
    const gextra = $('#genProgressExtra');
    // nessun job in corso: la riga NON deve restare ferma sulla fase
    // intermediate letta 3 minuti fa ("strutturazione LLM — 15%") mentre la
    // lezione era gia' finita. Il polling del progresso parte infatti solo a
    // job aperto (setInterval su `busy`), quindi finiva senza mai rifrescare.
    let testo;
    if (!p.job_running) {
      const j = p.job || {};
      if (j.done_at) {
        testo = j.ok ? 'Ultima generazione completata.'
          : 'Ultima generazione non riuscita: ' + (j.error || 'controlla il registro');
      } else {
        testo = '';
      }
      if (gp) gp.hidden = true;
    } else {
      const pct = Math.max(0, Math.min(100, Number(p.pct) || 0));
      const fase = p.fase || 'generazione';
      const extra = p.extra || '';
      testo = 'Fase: ' + fase + ' — ' + pct + '% ' + extra;
      if (gp) {
        gp.hidden = false;
        if (gphase) gphase.textContent = fase.charAt(0).toUpperCase() + fase.slice(1);
        if (gpct) gpct.textContent = pct + '%';
        if (gfill) gfill.style.width = pct + '%';
        if (gextra) gextra.textContent = extra;
      }
    }
    // scrive nel DOM solo se il testo e' cambiato: meno layout/paint inutili
    if (t.textContent !== testo) t.textContent = testo;
    const cj = $('#btnCancelJob');
    if (cj) {
      const mostra = !!p.job_running && (p.fase || '').toLowerCase().includes('whisper');
      if (cj.hidden === mostra) cj.hidden = !mostra;
    }
  } catch (e) { /* ignora */ } finally {
    refreshProg._busy = false;
    if (refreshProg._again) { refreshProg._again = false; refreshProg(true); }
  }
}
async function clearHistory() {
  if (!await dlgConferma('Cancellare la cronologia generazioni?', 'Sì, cancella')) return;
  await pfetch('/api/clear_history', { method: 'POST' });
  loadLan();
}
async function refreshPlayer() {
  if (!await dlgConferma('Riscrivere il player (grafica, script) di tutte le lezioni?\n\n'
             + 'Contenuti e dati delle lezioni non vengono toccati.', 'Aggiorna il player')) return;
  const m = $('#maintMsg');
  const btn = $('#btnRefreshPlayer');
  _busy(btn, true);
  m.textContent = 'Aggiorno il player…';
  try {
    const j = await teacherPost('refresh_player', {});
    m.textContent = j.messaggio || 'Player aggiornato.';
    refresh();
    loadBackups();
  } catch (e) { m.textContent = 'Errore: ' + e.message; }
  finally { _busy(btn, false); }
}
function visibile() { return !document.hidden; }
// il refresh del progresso e' continuo (vedi fondo file): deve valere anche a
// job fermo, altrimenti la riga resta con la fase intermedia

$('#btnText').onclick = async () => {
  const t = $('#txtBody').value.trim();
  if (t.length < 50) { await dlgMsg('Incolla almeno 50 caratteri di testo.'); return; }
  const payload = { text: t, title: $('#txtTitle').value.trim() || 'Materiale incollato',
    force: $('#forceAll').checked,
    single: $('#singleAll').checked, profilo: profilo() };
  if (!await confermaStimata('build_text', payload)) return;
  startJob('build_text', payload);
};

function _topicCount() {
  const ta = $('#topicText'), n = $('#topicCount');
  if (ta && n) n.textContent = (ta.value || '').length + '/2000';
}
const _topicTa = $('#topicText');
if (_topicTa) {
  _topicTa.addEventListener('input', _topicCount);
  _topicTa.addEventListener('keydown', e => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      const b = $('#btnTopic');
      if (b) b.click();
    }
  });
}
_topicCount();
// Ctrl+Invio nel campo dei link genera subito, come nel campo argomento
const _urlTa = $('#url');
if (_urlTa) _urlTa.addEventListener('keydown', e => {
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    const b = $('#btnUrl');
    if (b) b.click();
  }
});
// Ctrl+Invio anche nel testo incollato: stesso gesto degli altri campi
const _txtTa = $('#txtBody');
if (_txtTa) _txtTa.addEventListener('keydown', e => {
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    const b = $('#btnText');
    if (b) b.click();
  }
});
document.querySelectorAll('.topic-chip').forEach(c => c.addEventListener('click', () => {
  const ta = $('#topicText');
  if (!ta) return;
  ta.value = c.dataset.topic || '';
  ta.focus();
  _topicCount();
}));

$('#btnTopic').onclick = async () => {
  const topic = ($('#topicText').value || '').trim();
  const tm = $('#topicMsg');
  if (topic.length < 10) {
    if (tm) { tm.textContent = 'Descrizione troppo breve: aggiungi argomento, livello o focus desiderato.'; tm.hidden = false; tm.className = 'upmsg err'; }
    return;
  }
  if (tm) tm.hidden = true;
  const payload = { topic,
    force: $('#forceAll').checked,
    single: $('#singleAll').checked, profilo: profilo() };
  if (!await confermaStimata('build_topic', payload)) return;
  const ok = await startJob('build_topic', payload);
  if (ok) $('#topicText').value = '';
};

async function loadLan() {
  // lan e cronologia partono INSIEME.
  try {
    const histP = api('history').catch(() => null);
    const j = await api('lan');
    const lanBind = !!j.lan_bind;
    const url = j.url || '';
    const st = $('#lanState');
    const off = $('#lanOffBox');
    const qr = $('#lanQr');
    const warn = $('#lanWarn');
    const inp = $('#lanUrl');

    if (!lanBind) {
      if (off) off.hidden = false;
      if (st) { st.textContent = 'Stato: NON attiva. Il QR non funzionera dal cellulare finche non riavvii in modalita rete di classe.'; st.className = 'upmsg sm err'; }
      if (inp) inp.value = 'Rete di classe non attiva: riavvia con il pulsante qui sopra.';
      if (qr) { qr.hidden = true; qr.removeAttribute('src'); }
      if (warn) {
        const ip = j.lan_ip ? ('IP rilevato: ' + j.lan_ip + '. ') : '';
        warn.textContent = ip + 'Il server e attivo solo su questo PC (localhost). Il cellulare non puo collegarsi.';
        warn.hidden = false; warn.className = 'upmsg sm err';
      }
    } else {
      if (off) off.hidden = true;
      if (st) {
        const ip = j.lan_ip ? ('IP: ' + j.lan_ip) : 'IP non rilevato';
        st.textContent = 'Stato: ATTIVA (rete di classe). ' + ip + ' - porta ' + (j.port || '') + '.';
        st.className = 'upmsg sm ok';
      }
      if (inp) inp.value = url || (j.lan_ip ? 'Scegli una lezione da mostrare.' : 'LAN non disponibile (collega il PC al Wi-Fi della classe).');
      if (url) {
        qr.src = '/api/qr?scale=8&url=' + encodeURIComponent(url) + '&t=' + Date.now();
        qr.hidden = false;
        qr.onerror = () => {
          qr.hidden = true;
          if (inp) inp.value = url + '  (QR non caricato: copia il link con il pulsante Copia link)';
        };
      } else {
        qr.hidden = true;
        qr.removeAttribute('src');
      }
      const msgs = [];
      if (!j.shared) msgs.push('Nessuna lezione selezionata: premi "Scegli la lezione da mostrare" prima di far inquadrare il QR.');
      if (j.warning) msgs.push(j.warning);
      if (j.selftest && !j.selftest.ok) msgs.push('Controllo rete: ' + j.selftest.detail);
      if (j.firewall_hint) msgs.push(j.firewall_hint);
      if (msgs.length) { warn.textContent = msgs.join(' '); warn.hidden = false; warn.className = 'upmsg sm ' + (!j.shared ? 'err' : ''); }
      else { warn.hidden = true; warn.className = 'upmsg sm'; }
    }

    // la lezione in classe scelta prima (persistita dal server)
    if (j.shared && !(_focusSel && _focusSel.name === j.shared)) {
      const l = _shareLessons().find(x => x.name === j.shared);
      if (l) _focusSel = l;
      else {
        const base = (lanBind && j.lan_ip) ? ('http://' + j.lan_ip + ':' + (j.port || '')) : '';
        const rel = (j.lesson_url && base && j.lesson_url.startsWith(base))
          ? j.lesson_url.slice(base.length)
          : ('/' + j.shared + (/\.html$/i.test(j.shared) ? '' : '/index.html'));
        _focusSel = { name: j.shared, title: '', url: rel, single: /\.html$/i.test(j.shared) };
      }
    }
    window._lanState = j;
  } catch (e) {
    const inp = $('#lanUrl');
    if (inp) inp.value = 'LAN non disponibile';
    const st = $('#lanState');
    if (st) { st.textContent = 'Impossibile leggere lo stato di rete: ' + e.message; st.className = 'upmsg sm err'; }
  }
  updateFocusQr();
  try {
    const h = await histP;
    if (h) {
      const rows = (h.history || []).slice(-8).reverse();
      $('#hist').innerHTML = rows.length ? rows.map(x =>
        `<div class="hrow${x.ok ? '' : ' ko'}">
          <span class="hdot" aria-hidden="true"></span>
          <span class="hmain">${esc(x.kind)} · ${esc(x.source)}</span>
          <span class="hmeta">${x.ok ? '✓' : '✗'} ${esc(x.t)} · ${esc(x.secs)}s</span>
        </div>`).join('')
        : '<div class="hempty">Nessun job ancora.</div>';
    }
  } catch (e) { /* resta il placeholder */ }
}

let _qrPrev = null;
function closeQrFullscreen() {
  const ov = $('#qrOv');
  if (ov) ov.hidden = true;
  if (_qrPrev && _qrPrev.focus) _qrPrev.focus();
}
function openQrFullscreen() {
  _qrPrev = document.activeElement;
  const qr = $('#lanQr');
  const fq = $('#focusQr');
  // Se il QR dell'attività singola è visibile, ingrandisce quello
  const src = (fq && !fq.hidden && fq.src) ? fq.src : (qr && !qr.hidden && qr.src ? qr.src : '');
  const label = (fq && !fq.hidden && fq.src) ? ($('#focusUrl').value || '') : ($('#lanUrl').value || '');
  if (!src) return;
  $('#qrOvImg').src = src;
  $('#qrOvUrl').textContent = label;
  $('#qrOv').hidden = false;
  $('#qrOvClose').focus();
}
$('#lanQr').onclick = openQrFullscreen;
$('#lanQr').onkeydown = e => {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openQrFullscreen(); }
};
$('#focusQr').onclick = openQrFullscreen;
$('#focusQr').onkeydown = e => {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openQrFullscreen(); }
};
$('#qrOvClose').onclick = closeQrFullscreen;
$('#qrOv').onclick = e => { if (e.target === e.currentTarget) closeQrFullscreen(); };
document.addEventListener('keydown', e => {
  if (e.key === 'Tab' && !$('#qrOv').hidden) {
    // un solo controllo focusingabile: il Tab resta li' invece di andare
    // alla pagina dietro la finestra
    e.preventDefault();
    $('#qrOvClose').focus();
    return;
  }
  const modale = ['#qrOv', '#focusOv', '#dlgOv'].some(s => {
    const n = $(s); return n && !n.hidden;
  });
  if (e.key === 'Escape') {
    if (!$('#qrOv').hidden) { closeQrFullscreen(); return; }
    if ($('#focusOv') && !$('#focusOv').hidden) { closeFocusPicker(); return; }
    // Esc nella ricerca lezioni la svuota
    if (!modale && e.target && e.target.id === 'lessonSearch' && e.target.value) {
      e.target.value = '';
      filterLessons();
    }
    return;
  }
  // "/" come nella ricerca del player: porta il cursore nella ricerca lezioni
  const t = (e.target && e.target.tagName) || '';
  if (e.key === '/' && !modale && t !== 'INPUT' && t !== 'TEXTAREA' && t !== 'SELECT'
      && !e.ctrlKey && !e.metaKey && !e.altKey) {
    const s = $('#lessonSearch');
    if (s) { e.preventDefault(); s.focus(); s.select(); }
  }
});

function _cntOutput(v){ return Array.isArray(v) ? v.length : (Number(v) || 0); }
function _outputSummary(o){
  o = o || {};
  const rl = _cntOutput(o.root_lessons), rs = _cntOutput(o.root_singles);
  const ll = _cntOutput(o.lezioni_lessons), ls = _cntOutput(o.lezioni_singles);
  return {rl, rs, ll, ls, rootTotal: rl + rs, lezioniTotal: ll + ls};
}
function _cacheAgeTxt(d){
  if (!d || !d.cached) return '';
  const age = Math.max(0, Number(d.cache_age_s) || 0);
  return ' (cache) ' + age + 's fa';
}
function _renderDiagRapida(d){
  const box = $('#diagnostica'); if (!box) return;
  d = d || {};
  const lines = [];
  const net = d.net || {};
  if (net.error) lines.push('[RETE] errore=' + net.error);
  else lines.push('[RETE] ip=' + (net.ip || '-') + ' porta=' + (net.port || '-') + (net.ok === false ? ' non raggiungibile' : ' ok'));
  const llm = d.llm || {};
  if (llm.error) lines.push('[LLM] errore=' + llm.error);
  else lines.push('[LLM] attivo=' + (llm.active || '-') + ' configurato=' + (llm.configured || '-') + ' usato=' + (llm.used_model || '-') + (llm.token_saver_body_unsupported ? ' token_saver_body=non supportato (gestito)' : '') + ' probe_timeout=' + (llm.probe_timeout || '-') + 's budget=' + (llm.probe_budget_s || '-') + 's');
  const ce = d.check_env || {};
  if (ce.skipped) lines.push('[CHECK_ENV] saltato');
  else if (ce.error) lines.push('[CHECK_ENV] errore=' + ce.error);
  else {
    lines.push('[CHECK_ENV] exit=' + (ce.exit_code == null ? '?' : ce.exit_code) + (ce.exit_code === 0 ? ' ok' : ' da verificare'));
    if (ce.output_tail) lines.push(String(ce.output_tail).trimEnd());
  }
  const o = _outputSummary(d.output || {});
  lines.push('[OUTPUT] root=' + o.rootTotal + ' (lezioni ' + o.rl + ', singoli ' + o.rs + ') lezioni/=' + o.lezioniTotal + ' (lezioni ' + o.ll + ', singoli ' + o.ls + ')');
  const sp = d.space || {};
  if (sp && !sp.error) {
    const cl = sp.cleanup || {}, tr = sp.trash || {}, ar = sp.archives || {};
    lines.push('[SPAZIO] eliminabili=' + (cl.deletable_count || 0) + ' (' + (cl.deletable_bytes || 0) + ' B) cestino=' + (tr.batches || 0) + ' batch/' + (tr.total_count || 0) + ' elementi export=' + (ar.count || 0));
  }
  lines.push('[TEMPO] ' + (d.duration_ms || 0) + ' ms' + _cacheAgeTxt(d));
  box.hidden = false;
  box.textContent = lines.join('\n');
}
async function runDiagRapida() {
  const box = $('#diagnostica');
  const btn = $('#btnDiagRapida');
  if (box) { box.hidden = false; box.textContent = 'Diagnostica rapida in corso...'; }
  if (btn) btn.disabled = true;
  try {
    const skip = $('#diagSkipCheck')?.checked ? '?skip_check_env=1' : '';
    const d = await api('diagnostica_rapida' + skip);
    _renderDiagRapida(d);
  } catch (e) {
    if (box) box.textContent = 'Diagnostica rapida non disponibile: ' + e.message;
  } finally {
    if (btn) btn.disabled = false;
  }
}
const _btnDrp = $('#btnDiagRapida');
if (_btnDrp) _btnDrp.onclick = runDiagRapida;
const _btnDl = $('#btnDiagLast');
if (_btnDl) _btnDl.onclick = async () => {
  try {
    const d = await api('diagnostica_rapida');
    _renderDiagRapida(d);
  } catch (e) {
    const box = $('#diagnostica'); if (box) { box.hidden=false; box.textContent = 'Nessun risultato disponibile: ' + e.message; }
  }
};
const _btnCd = $('#btnCopyDiag');
if (_btnCd) _btnCd.onclick = async () => {
  try {
    const d = await api('diagnostica_rapida?skip_check_env=1');
    const osum = _outputSummary(d.output || {});
    const sp = (d.space && d.space.ok) ? d.space : null;
    const lines = [
      'LLM attivo=' + (d.llm && d.llm.active || '-'),
      'LLM configurato=' + (d.llm && d.llm.configured || '-'),
      'LLM usato=' + (d.llm && d.llm.used_model || '-'),
      'Probe timeout=' + (d.llm && d.llm.probe_timeout || '-') + 's',
      'Rete ip=' + (d.net && d.net.ip || '-') + ' porta=' + (d.net && d.net.port || '-'),
      'Output root=' + osum.rl + ' lezioni/' + osum.rs + ' singoli (totale ' + osum.rootTotal + '), lezioni/=' + osum.ll + '/' + osum.ls + ' (totale ' + osum.lezioniTotal + ')',
      (osum.rootTotal > 0 ? 'ATTENZIONE=output in root presenti' : 'ATTENZIONE=nessuna'),
      (sp ? ('Spazio cache/eliminabili=' + ((sp.cleanup||{}).deletable_count||0) + ' (' + ((sp.cleanup||{}).deletable_bytes||0) + 'B) cestino=' + ((sp.trash||{}).batches||0) + 'b/' + ((sp.trash||{}).total_count||0) + 'elem (' + ((sp.trash||{}).total_bytes||0) + 'B) export=' + ((sp.archives||{}).count||0) + ' (' + ((sp.archives||{}).total_bytes||0) + 'B)') : 'Spazio=n/d'),
      'Durata=' + (d.duration_ms || 0) + 'ms' + _cacheAgeTxt(d)
    ];
    const text = lines.join('\n');
    try {
      await navigator.clipboard.writeText(text);
    } catch (_e) {
      const ta = document.createElement('textarea'); ta.value = text; document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove();
    }
    const st = $('#llmStatus'); if (st) { st.textContent = 'Riepilogo diagnostico copiato.'; st.className='upmsg ok'; }
  } catch (e) {
    const st = $('#llmStatus'); if (st) { st.textContent = 'Copia riepilogo non riuscita: ' + e.message; st.className='upmsg err'; }
  }
};

const _btnClean = $('#btnCleanupPreview');
if (_btnClean) _btnClean.onclick = async () => {
  const box = $('#diagnostica');
  if (box) { box.hidden = false; box.textContent = 'Analisi file temporanei/rigenerabili…'; }
  _busy(_btnClean, true);
  try {
    const d = await api('cleanup_preview');
    const lines = ['Pulizia (solo elenco, nessuna cancellazione)'];
    lines.push('Eliminabili ora: ' + (d.deletable_count ?? d.count ?? 0) + ' elementi, ' + (d.deletable_bytes ?? d.total_bytes ?? 0) + ' byte');
    lines.push('Archivi conservati: ' + (d.kept_count || 0) + ' elementi, ' + (d.kept_bytes || 0) + ' byte (non toccati da "Esegui pulizia")');
    lines.push('Totale mostrato: ' + (d.count || 0) + ' elementi, ' + (d.total_bytes || 0) + ' byte');
    lines.push('');
    const osum = _outputSummary(d.output || {});
    lines.push('Output root: ' + osum.rl + ' lezioni, ' + osum.rs + ' singoli');
    lines.push('Output lezioni/: ' + osum.ll + ' lezioni, ' + osum.ls + ' singoli');
    lines.push('');
    for (const it of (d.items || [])) {
      const tag = it.category === 'export/archivio' ? 'archivio/conservato' : (it.category || '?');
      lines.push('- [' + tag + '] ' + (it.path || '') + ' (' + (it.size == null ? '?' : it.size + ' B') + ') ' + (it.note || ''));
    }
    if (!d.items || !d.items.length) lines.push('Nessun file temporaneo/rigenerabile trovato.');
    lines.push('', d.note || '');
    if (d.undo_available) lines.push('Cestino: ultimo batch ' + (d.undo_available.count||0) + ' elementi (' + (d.undo_available.bytes||0) + ' byte), totale cestino ' + (d.undo_available.batches||0) + ' batch (' + (d.undo_available.total_bytes||0) + ' byte).');
    if (box) box.textContent = lines.join('\n');
    _showUndo(d.undo_available || null);
    _setActionReport('cleanup', d);
  } catch (e) {
    if (box) box.textContent = 'Anteprima pulizia non riuscita: ' + e.message;
  } finally {
    _busy(_btnClean, false);
  }
};

function _busy(btn, v){ if(!btn) return; btn.disabled = !!v; btn.setAttribute('aria-busy', v ? 'true' : 'false'); }
let _lastActionReport = null;
function _setActionReport(kind, payload){
  _lastActionReport = {kind, at: new Date().toISOString(), payload};
  const b = $('#btnActionReport'); if (b) b.hidden = false;
}
const _btnActionReport = $('#btnActionReport');
if (_btnActionReport) _btnActionReport.onclick = () => {
  if (!_lastActionReport) return;
  const blob = new Blob([JSON.stringify(_lastActionReport, null, 2)], {type:'application/json'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'mindsmith-action-report.json';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href), 1000);
};
function _showTrash(info){
  const el = $('#trashStatus');
  if (!el) return;
  if (!info) { el.hidden = true; el.textContent = ''; return; }
  const parts = ['Cestino pulizia: ultimo batch ' + (info.count || 0) + ' elementi (' + (info.bytes || 0) + ' byte).'];
  if (info.total_bytes != null) parts.push('Totale cestino: ' + (info.batches || 0) + ' batch, ' + (info.total_bytes || 0) + ' byte.');
  const warnMb = +(window._trashWarnMb || 200);
  const warnBatches = +(window._trashWarnBatches || 10);
  const big = (info.total_bytes || 0) > warnMb * 1024 * 1024 || (info.batches || 0) > warnBatches;
  if (big) parts.push('Avviso: cestino grande, puoi usare "Svuota cestino" dopo aver verificato.');
  el.hidden = false; el.textContent = parts.join(' ');
  el.className = 'upmsg' + (big ? ' warn' : '');
}
const _btnCleanUndo = $('#btnCleanupUndo');
const _btnTrashEmpty = $('#btnTrashEmpty');
const _trashBatchSel = $('#trashBatch');
async function _refreshTrashBatches() {
  try {
    const d = await api('trash_batches');
    const batches = d.batches || [];
    if (_trashBatchSel) {
      _trashBatchSel.innerHTML = '';
      for (const b of batches) {
        const o = document.createElement('option');
        o.value = b.batch || '';
        o.textContent = (b.batch || '') + ' (' + (b.count||0) + ' file, ' + (b.bytes||0) + ' B)';
        _trashBatchSel.appendChild(o);
      }
      _trashBatchSel.hidden = batches.length === 0;
    }
    if (_btnTrashEmpty) _btnTrashEmpty.hidden = batches.length === 0;
    const _btnTrashDetail = $('#btnTrashDetail');
    if (_btnTrashDetail) _btnTrashDetail.hidden = batches.length === 0;
    const _tdf = $('#trashDetailFilter');
    if (_tdf) _tdf.hidden = batches.length === 0;
    _showUndo(d.undo_available || (batches[0] || null));
    return d;
  } catch (_e) { return null; }
}
function _showUndo(info) {
  if (!_btnCleanUndo) return;
  const ok = !!(info && (info.count || info.batch));
  _btnCleanUndo.hidden = !ok;
  _btnCleanUndo.title = ok ? 'Ripristina il batch selezionato dal cestino' : 'Nessuna pulizia da annullare';
  if (_btnTrashEmpty && !ok) _btnTrashEmpty.hidden = !(_trashBatchSel && _trashBatchSel.options.length > 0);
  const _btnTrashDetail = $('#btnTrashDetail');
  if (_btnTrashDetail && !ok) _btnTrashDetail.hidden = !(_trashBatchSel && _trashBatchSel.options.length > 0);
  const _tdf = $('#trashDetailFilter');
  if (_tdf && !ok) _tdf.hidden = !(_trashBatchSel && _trashBatchSel.options.length > 0);
  _showTrash(info || null);
}
async function _runCleanup(only) {
  const box = $('#diagnostica');
  const btn = only === 'cache' ? $('#btnCleanupCache') : (only === 'temp' ? $('#btnCleanupTemp') : _btnCleanDel);
  _busy(btn, true);
  try {
    const q = only ? ('?only=' + encodeURIComponent(only)) : '';
    let preview = null;
    try { preview = await api('cleanup_preview' + q); } catch (_e) { preview = null; }
    const n = preview ? (preview.deletable_count ?? preview.count ?? 0) : null;
    const bytes = preview ? (preview.deletable_bytes ?? preview.total_bytes ?? 0) : null;
    if (preview && preview.undo_available) _showUndo(preview.undo_available);
    if (n === 0) {
      if (box) {
        box.hidden = false;
        const kept = (preview && preview.kept_count) || 0;
        box.textContent = only === 'cache'
          ? 'Nessuna cache da spostare nel cestino.'
          : (only === 'temp'
            ? 'Nessun file temporaneo (non-cache) da spostare nel cestino.'
            : (kept
              ? 'Nessun file temporaneo da spostare nel cestino. Archivi conservati: ' + kept + ' (usa Archivia export se vuoi spostarli).'
              : 'Nessun file temporaneo/rigenerabile da spostare nel cestino.'));
      }
      return;
    }
    const what = only === 'cache' ? 'cache rigenerabili' : (only === 'temp' ? 'file temporanei (non cache)' : 'file temporanei/rigenerabili');
    const msg = n == null
      ? 'Spostare nel cestino i ' + what + ' elencati? Lezioni, config e archivi non vengono toccati. Potrai annullare l\'ultima pulizia.'
      : 'Spostare nel cestino ' + n + ' ' + what + ' (' + bytes + ' byte)? Lezioni, config e archivi non vengono toccati. Potrai annullare l\'ultima pulizia.';
    if (!await dlgConferma(msg, 'Sposta nel cestino')) return;
    if (box) { box.hidden = false; box.textContent = 'Spostamento nel cestino in corso...'; }
    const body = {confirm:true};
    if (only) body.only = only;
    const r = await pfetch('/api/cleanup', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
    const d = await r.json();
    if (!r.ok || d.ok === false) throw new Error(d.error || ('HTTP ' + r.status));
    const deleted = d.deleted || [];
    const kept = d.kept || [];
    const lines = [deleted.length ? 'Pulizia completata (file nel cestino, annullabile)' : 'Nessun file eliminabile trovato',
      'Spostati nel cestino: ' + deleted.length + ' (' + (d.removed_bytes || 0) + ' byte)',
      'Archivi conservati: ' + kept.length];
    for (const name of deleted) lines.push('- ' + name);
    if (kept.length) { lines.push('', 'Conservati (archivi, non toccati):'); for (const name of kept) lines.push('- ' + name); }
    if (d.errors && d.errors.length) { lines.push('', 'Errori:'); for (const e of d.errors) lines.push('- ' + (e.path || '') + ': ' + (e.error || '')); }
    if (d.undo_available) lines.push('', 'Puoi annullare quest\'ultima pulizia con "Annulla ultima pulizia".');
    lines.push('', d.note || '');
    if (box) box.textContent = lines.join('\n');
    _showUndo(d.undo_available || null);
  } catch (e) {
    if (box) box.textContent = 'Pulizia non riuscita: ' + e.message;
  } finally {
    _busy(btn, false);
  }
}
const _btnCleanDel = $('#btnCleanupDelete');
if (_btnCleanDel) _btnCleanDel.onclick = () => _runCleanup('');
const _btnCleanCache = $('#btnCleanupCache');
if (_btnCleanCache) _btnCleanCache.onclick = () => _runCleanup('cache');
const _btnCleanTemp = $('#btnCleanupTemp');
if (_btnCleanTemp) _btnCleanTemp.onclick = () => _runCleanup('temp');
if (_btnCleanUndo) _btnCleanUndo.onclick = async () => {
  const box = $('#diagnostica');
  const batch = _trashBatchSel && !_trashBatchSel.hidden && _trashBatchSel.value ? _trashBatchSel.value : null;
  let label = batch ? ('Ripristinare il batch "' + batch + '" dal cestino?') : "Ripristinare l'ultima pulizia dal cestino?";
  try {
    const q = batch ? ('?batch=' + encodeURIComponent(batch)) : '';
    const pvw = await api('trash_undo_preview' + q);
    if (pvw && pvw.ok) {
      const conf = (pvw.conflicts || []).length;
      const miss = (pvw.missing || []).length;
      label = 'Ripristinare batch ' + (pvw.batch||batch||'') + '?\nRipristinabili: ' + (pvw.restorable||0) + '/' + (pvw.count||0) +
        (conf ? '\nConflitti (verranno saltati): ' + conf : '') +
        (miss ? '\nMancanti nel cestino: ' + miss : '');
      if (conf) {
        const names = (pvw.conflicts||[]).slice(0,5).map(x=>x.path).join(', ');
        if (names) label += '\n' + names;
      }
    }
  } catch (_e) {}
  if (!await dlgConferma(label, 'Ripristina')) return;
  _busy(_btnCleanUndo, true);
  try {
    const body = {confirm:true};
    if (batch) body.batch = batch;
    const r = await pfetch('/api/cleanup_undo', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
    const d = await r.json();
    if (!r.ok || d.ok === false) throw new Error(d.error || ('HTTP ' + r.status));
    const lines = ['Ripristino completato', 'Ripristinati: ' + ((d.restored || []).length) + ' file'];
    for (const n of (d.restored || [])) lines.push('- ' + n);
    if (d.errors && d.errors.length) { lines.push('', 'Errori:'); for (const e of d.errors) lines.push('- ' + (e.path || '') + ': ' + (e.error || '')); }
    if (box) { box.hidden = false; box.textContent = lines.join('\n'); }
    await _refreshTrashBatches();
    _setActionReport('cleanup_undo', d);
  } catch (e) {
    if (box) { box.hidden = false; box.textContent = 'Ripristino non riuscito: ' + e.message; }
  } finally {
    _busy(_btnCleanUndo, false);
  }
};
if (_btnTrashEmpty) _btnTrashEmpty.onclick = async () => {
  const box = $('#diagnostica');
  let msg = 'Svuotare definitivamente il cestino delle pulizie? I file nel cestino non saranno pi\u00f9 ripristinabili.';
  try {
    const d = await api('trash_batches');
    const batches = d.batches || [];
    const totalBytes = batches.reduce((a,b)=>a + (b.bytes||0), 0);
    const totalCount = batches.reduce((a,b)=>a + (b.count||0), 0);
    if (batches.length) msg = 'Svuotare definitivamente il cestino?\nBatch: ' + batches.length + '\nElementi: ' + totalCount + '\nSpazio: ' + totalBytes + ' byte\n\nI file nel cestino non saranno pi\u00f9 ripristinabili.';
    else { if (box) { box.hidden=false; box.textContent='Cestino gi\u00e0 vuoto.'; } await _refreshTrashBatches(); return; }
  } catch (_e) {}
  if (!await dlgConferma(msg, 'Svuota cestino')) return;
  _busy(_btnTrashEmpty, true);
  try {
    const r = await pfetch('/api/trash_empty', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({confirm:true})});
    const d = await r.json();
    if (!r.ok || d.ok === false) throw new Error(d.error || ('HTTP ' + r.status));
    if (box) { box.hidden = false; box.textContent = 'Cestino svuotato. Batch rimossi: ' + (d.removed_batches || 0) + '.'; }
    await _refreshTrashBatches();
    _setActionReport('trash_empty', d);
  } catch (e) {
    if (box) { box.hidden = false; box.textContent = 'Svuotamento cestino non riuscito: ' + e.message; }
  } finally {
    _busy(_btnTrashEmpty, false);
  }
};
const _btnTrashDetail = $('#btnTrashDetail');
if (_btnTrashDetail) _btnTrashDetail.onclick = async () => {
  const box = $('#diagnostica');
  const batch = _trashBatchSel && !_trashBatchSel.hidden && _trashBatchSel.value ? _trashBatchSel.value : null;
  if (!batch) { if (box) { box.hidden=false; box.textContent='Nessun batch cestino selezionato.'; } return; }
  _busy(_btnTrashDetail, true);
  try {
    const only = ($('#trashDetailFilter') && $('#trashDetailFilter').value) || '';
    const d = await api('trash_detail?batch=' + encodeURIComponent(batch) + '&limit=200' + (only ? '&only=' + encodeURIComponent(only) : ''));
    const items = d.items || [];
    const conflicts = items.filter(it => it.conflict).length;
    const missing = items.filter(it => !it.in_trash).length;
    const lines = ['Dettaglio cestino (solo lettura)', 'Batch: ' + (d.batch||batch), 'Creato: ' + (d.created_at||'-'),
      'Elementi: ' + (d.count||0) + '  Conflitti: ' + conflicts + '  Mancanti: ' + missing];
    const show = items.slice(0, 200);
    for (const it of show) {
      const flags = [];
      if (it.conflict) flags.push('CONFLITTO');
      if (!it.in_trash) flags.push('MANCANTE');
      lines.push('- ' + (it.path||'') + ' (' + (it.size||0) + ' B)' + (flags.length ? ' ['+flags.join(', ')+']' : ''));
    }
    if (items.length > show.length) lines.push('... (' + (items.length - show.length) + ' altri non mostrati)');
    if (box) { box.hidden=false; box.textContent = lines.join('\n'); }
  } catch (e) {
    if (box) { box.hidden=false; box.textContent = 'Dettaglio cestino non disponibile: ' + e.message; }
  } finally { _busy(_btnTrashDetail, false); }
};
const _btnSpace = $('#btnSpaceSummary');
if (_btnSpace) _btnSpace.onclick = async () => {
  const box = $('#diagnostica');
  _busy(_btnSpace, true);
  try {
    const d = await api('maintenance_status');
    const sp = d.space || d;
    const c = sp.cleanup || {}, t = sp.trash || {}, a = sp.archives || {};
    const undo = (d.trash && d.trash.undo_available) || null;
    const lines = [
      'Riepilogo manutenzione (solo lettura)',
      'Cache/temporanei eliminabili: ' + (c.deletable_count||0) + ' (' + (c.deletable_bytes||0) + ' byte)',
      'Totale candidati pulizia: ' + (c.count||0) + ' (' + (c.total_bytes||0) + ' byte)',
      'Cestino pulizia: ' + (t.batches||0) + ' batch, ' + (t.total_count||0) + ' elementi (' + (t.total_bytes||0) + ' byte)',
      'Export/report archiviabili: ' + (a.count||0) + ' (' + (a.total_bytes||0) + ' byte)',
      'Ultimo undo disponibile: ' + (undo ? ((undo.batch||'sì') + ' (' + (undo.count||0) + ' elem)') : 'no'),
      '',
      'Nessun file è stato modificato.'
    ];
    if (box) { box.hidden=false; box.textContent = lines.join('\n'); }
    if (d.trash && d.trash.undo_available) _showUndo(d.trash.undo_available);
    _setActionReport('maintenance_status', d);
  } catch (e) {
    if (box) { box.hidden=false; box.textContent = 'Riepilogo manutenzione non disponibile: ' + e.message; }
  } finally { _busy(_btnSpace, false); }
};

const _btnArchive = $('#btnArchiveExports');
if (_btnArchive) _btnArchive.onclick = async () => {
  const box = $('#diagnostica');
  _busy(_btnArchive, true);
  try {
    let preview = null;
    try { preview = await api('archive_preview'); } catch (_e) { preview = null; }
    const n = preview ? (preview.count ?? 0) : null;
    const bytes = preview ? (preview.total_bytes ?? 0) : null;
    if (n === 0) {
      if (box) { box.hidden = false; box.textContent = 'Nessun export/report/archivio da spostare.'; }
      return;
    }
    const conflicts = (preview && preview.conflicts) || 0;
    const names = (preview && preview.items ? preview.items.slice(0, 8).map(x => (x.path || '') + (x.conflict ? ' [CONFLITTO]' : '')).filter(Boolean) : []);
    const more = (preview && preview.items && preview.items.length > 8) ? (' (+' + (preview.items.length - 8) + ' altri)') : '';
    const detail = names.length ? ('\n' + names.join(', ') + more) : '';
    const conflictNote = conflicts ? ('\nAttenzione: ' + conflicts + ' elementi esistono gi\u00e0 in archivio_lezioni.') : '';
    const msg = n == null
      ? 'Spostare export/report/archivi in archivio_lezioni/? (nessuna lezione o config viene toccata)'
      : 'Spostare ' + n + ' elementi (' + bytes + ' byte) in archivio_lezioni/? (nessuna lezione o config viene toccata)' + conflictNote + detail;
    let onConflict = (localStorage.getItem('mindsmith_archive_conflict') === 'rename') ? 'rename' : 'skip';
    if (conflicts > 0) {
      const last = onConflict;
      const choice = await _dlgApri('Conflitti archivio',
        'Trovati ' + conflicts + ' conflitti in archivio_lezioni.\n' + msg + '\n\nScegli come gestire i conflitti:' + '\n(ultima scelta: ' + (last === 'rename' ? 'rinomina' : 'salta') + ')',
        {ok:'Rinomina conflitti', okValue:'rename', extraLabel:'Salta conflitti', extraValue:'skip', noLabel:'Annulla', noValue:null, cancelValue:null});
      if (!choice) return;
      onConflict = choice;
      try { localStorage.setItem('mindsmith_archive_conflict', onConflict); } catch (_e) {}
    } else {
      if (!await dlgConferma(msg, 'Archivia')) return;
    }
    if (box) { box.hidden = false; box.textContent = 'Archiviazione export in corso\u2026'; }
    const r = await pfetch('/api/archive_exports', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({confirm:true, on_conflict:onConflict})});
    const d = await r.json();
    if (!r.ok || d.ok === false) throw new Error(d.error || ('HTTP ' + r.status));
    const lines = ['Archiviazione export completata', 'Spostati: ' + (d.moved || []).length, 'Destinazione: ' + (d.dest || 'archivio_lezioni')];
    for (const name of (d.moved || [])) lines.push('- ' + name);
    if (d.errors && d.errors.length) { lines.push('', 'Errori:'); for (const e of d.errors) lines.push('- ' + (e.path || '') + ': ' + (e.error || '')); }
    lines.push('', d.note || '');
    if (box) box.textContent = lines.join('\n');
    _setActionReport('archive_exports', d);
  } catch (e) {
    if (box) box.textContent = 'Archiviazione export non riuscita: ' + e.message;
  } finally {
    _busy(_btnArchive, false);
  }
};

async function runDiagnostica() {
  const box = $('#diagnostica');
  const btn = $('#btnDiagnostica');
  // `hidden` e non uno stile inline: `box.hidden = false` NON annullerebbe
  // un eventuale `style="display:none"`, e il risultato resterebbe invisibile.
  box.hidden = false;
  box.textContent = 'Controllo in corso…';
  if (btn) btn.disabled = true;   // due clic = due richieste a /api/diagnostica
  try {
    const d = await api('diagnostica');
    const lines = [];
    lines.push(d.ok ? '✓ Computer pronto per la classe' : '⚠ Controlla i punti seguenti');
    if (d.url_lan) lines.push('• Indirizzo rete: ' + d.url_lan);
    else lines.push('• Indirizzo rete: non rilevato');
    lines.push('• Porta del server: ' + d.port);
    lines.push('• Wi-Fi: ' + (d.wifi_ok ? 'collegata' : 'non disponibile o da controllare'));
    // L'IP configurato che non coincide e' la causa numero 1 del telefono che
    // non si connette. `url_lan` e' costruito sull'IP configurato, quindi
    // riproporlo sarebbe inutile: qui si indica l'indirizzo REALE rilevato.
    if (d.same_configured_ip === false && d.lan_ip_fisso) {
      const reale = (d.lan_ips || [])[0];
      if (reale) {
        lines.push('• Attenzione: l\'IP configurato (' + d.lan_ip_fisso + ') non è su '
          + 'questo computer. Ora il pannello è su ' + reale + ': correggi '
          + '"IP fisso" nelle Impostazioni, altrimenti i telefoni non si collegano.');
      } else {
        lines.push('• Attenzione: l\'IP configurato (' + d.lan_ip_fisso + ') non è stato '
          + 'rilevato. Verifica la rete o lascia vuoto "IP fisso" nelle Impostazioni.');
      }
    }
    if (d.disk_free_gb != null) lines.push('• Spazio disco: ' + d.disk_free_gb + ' GB liberi');
    // Le dipendenze mancanti spiegano metà dei "non funziona": senza ffmpeg
    // non c'è audio, senza pypdf i PDF non si leggono. Erano calcolate dal
    // backend e mai mostrate: il docente non poteva sapere perché mancava.
    const nomi = { docx: 'documenti Word',
                   pypdf: 'file PDF', youtube_transcript_api: 'trascrizioni YouTube',
                   ffmpeg: 'audio (ffmpeg)' };
    const mancanti = Object.keys(d.deps || {}).filter(k => !d.deps[k]);
    if (mancanti.length) {
      lines.push('• Funzionalità limitate, manca: '
        + mancanti.map(k => nomi[k] || k).join(', '));
    } else {
      lines.push('• Tutte le funzionalità sono installate.');
    }
    if (d.lezioni === 0) {
      lines.push('• Nessuna lezione generata: la lista è vuota, gli studenti '
        + 'non hanno nulla da aprire.');
    } else {
      lines.push('• Lezioni disponibili: ' + d.lezioni);
    }
    lines.push('• Firewall: Windows/antivirus possono chiedere conferma alla prima apertura.');
    if (d.warnings && d.warnings.length) lines.push(...d.warnings.map(x => '• ' + x));
    box.textContent = lines.join('\n');
  } catch (e) {
    box.textContent = 'Diagnostica non disponibile: ' + e.message
      + '\nVerifica che il pannello sia ancora in esecuzione, poi riprova.';
  } finally {
    if (btn) btn.disabled = false;
  }
}
$('#btnDiagnostica').onclick = runDiagnostica;
function copyText(v, btn) {
  if (!v || v.startsWith('LAN')) return;
  const done = () => {
    if (!btn) return;
    const old = btn.textContent;
    btn.textContent = '✓ Copiato';
    setTimeout(() => { btn.textContent = old; }, 1600);
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(v).then(done).catch(() => {
      const inp = (btn && btn.id === 'btnFocusCopy') ? $('#focusUrl') : $('#lanUrl');
      if (inp) { inp.select(); document.execCommand('copy'); }
      done();
    });
  } else {
    const inp = (btn && btn.id === 'btnFocusCopy') ? $('#focusUrl') : $('#lanUrl');
    if (inp) { inp.select(); document.execCommand('copy'); }
    done();
  }
}
$('#btnLanCopy').onclick = () => copyText($('#lanUrl').value, $('#btnLanCopy'));

const _btnLan = $('#btnLan');
if (_btnLan) _btnLan.onclick = () => { loadLan(); };

const _btnRestartLan = $('#btnRestartLan');
if (_btnRestartLan) _btnRestartLan.onclick = async () => {
  const btn = _btnRestartLan;
  const msg = $('#lanRestartMsg');
  if (btn) { btn.disabled = true; btn.textContent = 'Riavvio in corso...'; }
  if (msg) msg.textContent = 'Sto riavviando il pannello in modalita rete di classe...';
  try {
    const r = await pfetch('/api/restart_lan', { method: 'POST' });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || j.ok === false) {
      const err = j.error || ('Errore ' + r.status);
      if (msg) msg.textContent = 'Riavvio non riuscito: ' + err + '. Puoi chiudere questa finestra e avviare AVVIA.bat (rete di classe).';
      if (btn) { btn.disabled = false; btn.textContent = 'Riavvia per la classe'; }
      return;
    }
    if (j.already) {
      if (msg) msg.textContent = 'La rete di classe e gia attiva. Aggiorno lo stato...';
      if (btn) { btn.disabled = false; btn.textContent = 'Riavvia per la classe'; }
      loadLan();
      return;
    }
    if (msg) msg.textContent = 'Riavvio avviato. Questa pagina si ricolleghera tra qualche secondo...';
    setTimeout(() => { location.reload(); }, 4000);
  } catch (e) {
    // Il server potrebbe essere appena ripartito: prova a ricaricare.
    if (msg) msg.textContent = 'Il pannello si sta riavviando. Se la pagina non torna da sola, ricaricala tra pochi secondi.';
    setTimeout(() => { location.reload(); }, 5000);
  }
};
$('#btnFocusCopy').onclick = () => copyText($('#focusUrl').value, $('#btnFocusCopy'));
$('#btnFocusOpen').onclick = () => {
  const u = $('#focusUrl').value || '';
  if (u.startsWith('http')) window.open(u, '_blank');
};
if ($('#focusSearch')) $('#focusSearch').oninput = renderFocusList;

// ---------------------------------------------------- tasto "lezione da mostrare"
let _focusPrev = null;
async function openFocusPicker() {
  const ov = $('#focusOv');
  if (!ov) return;
  _focusPrev = document.activeElement;
  ov.hidden = false;
  // se lo stato non e' ancora arrivato, caricalo ora (evita lista vuota/falso errore)
  if (!window._stateLessons || !window._stateSingles
      || (!window._stateLessons.length && !window._stateSingles.length)) {
    try {
      const r = await fetch('/api/state');
      const s = await r.json();
      window._stateLessons = s.lessons || [];
      window._stateSingles = s.singles || [];
    } catch (e) { /* renderizza comunque con cio' che abbiamo */ }
  }
  renderFocusList();
  const s = $('#focusSearch');
  if (s) setTimeout(() => s.focus(), 30);
}
function closeFocusPicker() {
  const ov = $('#focusOv');
  if (ov) ov.hidden = true;
  if (_focusPrev && _focusPrev.focus) _focusPrev.focus();
}
$('#btnFocusPick').onclick = openFocusPicker;
$('#focusOvClose').onclick = closeFocusPicker;
$('#focusOv').onclick = e => { if (e.target === e.currentTarget) closeFocusPicker(); };
// trappola Tab: la finestra resta modale anche da tastiera (come dlgOv)
$('#focusOv').addEventListener('keydown', e => {
  if (e.key !== 'Tab') return;
  const f = [...$('#focusOv').querySelectorAll('button:not([hidden]), input:not([hidden]), img[tabindex="0"]')]
    .filter(x => !x.disabled && x.getClientRects().length);
  if (!f.length) return;
  const first = f[0], last = f[f.length - 1];
  if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
});
$('#btnFocusQr').onclick = () => {
  if ($('#focusQr') && !$('#focusQr').hidden) openQrFullscreen();
  else openFocusPicker();
};

// ---------------------------------------------------- upload materiale
const upZone = $('#upzone'), upFile = $('#upfile');
let pendingFiles = [];

function upMsg(text, ok) {
  const el = $('#upmsg');
  el.textContent = text;
  el.hidden = !text;
  el.className = ok === null ? 'upmsg' : ok ? 'upmsg ok' : 'upmsg err';
}

function pickUpload(files) {
  attivaTab('tabFile');   // un file trascinato si vede nella linguetta File
  files = Array.from(files || []);
  if (!files.length) return;
  const bad = files.filter(f => !/\.(docx|pdf|txt|md|html?|pptx|epub|mp3|m4a|wav|png|jpe?g|webp|gif)$/i.test(f.name));
  if (bad.length) { upMsg('Formato non supportato: ' + bad.map(f => f.name).join(', '), false); return; }
  if (files.length > 10) { upMsg('Carica al massimo 10 file per volta.', false); return; }
  const imgBig = files.find(f => /\.(png|jpe?g|webp|gif)$/i.test(f.name) && f.size > 10 * 1024 * 1024);
  if (imgBig) { upMsg('Immagine troppo grande: ' + imgBig.name + ' (massimo 10 MB: oltre, la lezione diventerebbe enorme).', false); return; }
  pendingFiles = files;
  const total = files.reduce((n, f) => n + f.size, 0);
  $('#upname').textContent = files.length === 1 ? files[0].name : files.length + ' materiali';
  $('#upsize').textContent = fmtSize(total);
  $('#uprow').hidden = false;
  upMsg('', null);
}

function clearUpload() {
  pendingFiles = [];
  upFile.value = '';
  $('#uprow').hidden = true;
  upMsg('', null);
}

async function doUpload(andGenerate) {
  if (!pendingFiles.length) return [];
  const audioFiles = pendingFiles.filter(f => /\.(mp3|m4a|wav)$/i.test(f.name));
  if (andGenerate && audioFiles.length && !$('#whisperAudio').checked) {
    upMsg('Per gli audio spunta «Trascrizione audio con Whisper» prima di generare.', false);
    return [];
  }
  upMsg('Caricamento di ' + pendingFiles.length + ' file…', null);
  const fd = new FormData();
  pendingFiles.forEach(f => fd.append('file', f));
  try {
    const r = await pfetch('/api/upload', { method: 'POST', body: fd });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || ('Errore ' + r.status));
    const names = j.names || [j.name];
    upMsg('✔ Caricati: ' + names.join(', '), true);
    $('#uprow').hidden = true;
    pendingFiles = [];
    upFile.value = '';
    await refresh();
    if (andGenerate) {
      // Le richieste restano in coda sul server; non si attende la fine di ogni
      // generazione, così più materiali vengono preparati con una sola azione.
      busy = true;
      for (const name of names) {
        const res = await pfetch('/api/build', { method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({ source: name, force: $('#forceAll').checked,
            single: $('#singleAll').checked,
            whisper: $('#whisperAudio').checked, profilo: profilo() }) });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err.reason || err.error || ('Avvio generazione fallito: ' + res.status));
        }
      }
      await pollLog();
    }
    return names;
  } catch (e) {
    upMsg('✗ ' + e.message, false);
    return [];
  }
}

// la tessera "lezioni pronte" della hero apre l'ultima lezione generata
const _apriUltima = () => {
  const l = (window._stateLessons || []).filter(x => !x.incompleta)
    .sort((a, b) => (b.modified || 0) - (a.modified || 0))[0];
  if (l) window.open(l.url || ('/' + encodeURI(l.name) + '/index.html'), '_blank');
};
const _stOpen = $('#statOpen');
if (_stOpen) {
  _stOpen.addEventListener('click', _apriUltima);
  _stOpen.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') _apriUltima(); });
}

// La zona NON e' piu' role=button con bottoni annidati dentro (HTML invalido
// per gli screen reader): da tastiera si usa il vero bottone Sfoglia, col
// mouse resta il clic sull'intera zona (ma non sui suoi bottoni).
upZone.addEventListener('click', e => {
  if (e.target.closest && e.target.closest('button')) return;   // niente dialogo sui bottoni
  upFile.click();
});
const _btnBrowse = $('#btnBrowse');
if (_btnBrowse) _btnBrowse.onclick = () => upFile.click();
upZone.addEventListener('dragover', e => { e.preventDefault(); upZone.classList.add('drag'); });
// trascinamento su tutta la finestra: la zona si illumina dovunque si passi
// col file, e si puo' mollare anche fuori dalla zona (contatore per non
// sfarfallare entrando/uscendo dai figli). Il drop DENTRO la zona resta
// gestito dal listener della zona qui sopra.
let _dragDepth = 0;
const _fileDrag = e => !!(e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files'));
window.addEventListener('dragenter', e => {
  if (!_fileDrag(e)) return;
  _dragDepth++;
  upZone.classList.add('wldrag');
});
window.addEventListener('dragleave', () => {
  _dragDepth = Math.max(0, _dragDepth - 1);
  if (!_dragDepth) upZone.classList.remove('wldrag');
});
window.addEventListener('dragover', e => { if (_fileDrag(e)) e.preventDefault(); });
window.addEventListener('drop', e => {
  if (!_fileDrag(e) || !e.dataTransfer.files || !e.dataTransfer.files.length) return;
  _dragDepth = 0;
  upZone.classList.remove('wldrag');
  if (e.target.closest && e.target.closest('#upzone')) return;  // gia' gestito sopra
  e.preventDefault();
  pickUpload(e.dataTransfer.files);
});
upZone.addEventListener('dragleave', () => upZone.classList.remove('drag'));
upZone.addEventListener('drop', e => {
  e.preventDefault();
  upZone.classList.remove('drag');
  pickUpload(e.dataTransfer.files);
});
upFile.onchange = () => pickUpload(upFile.files);
$('#btnUp').onclick = () => doUpload(false);
$('#btnUpGen').onclick = () => doUpload(true);
$('#btnUpX').onclick = clearUpload;

// I link della sezione 2: uno per riga, o tutti incollati insieme separati da
// spazi/virgole. Stessa regex del server (tools/sources.split_links): se il
// browser trovasse piu' link del backend, la richiesta verrebbe rifiutata.
function parseLinks(text) {
  const out = [], visti = new Set();
  const re = /https?:\/\/[^\s<>"']+/gi;
  let m;
  while ((m = re.exec(text || ''))) {
    const u = m[0].replace(/[.,;:!?]+$/, '');
    const k = u.toLowerCase();
    if (u && !visti.has(k)) { visti.add(k); out.push(u); }
  }
  return out;
}

$('#btnUrl').onclick = async () => {
  const urls = parseLinks($('#url').value);
  const um = $('#urlMsg');
  if (!urls.length) {
    if (um) { um.textContent = 'Incolla almeno un indirizzo completo (https://…).'; um.hidden = false; um.className = 'upmsg err'; }
    return;
  }
  if (um) um.hidden = true;
  const opts = { force: $('#forceAll').checked, 
                 single: $('#singleAll').checked, profilo: profilo() };
  if (urls.length > 1) {
    if (!await dlgConferma(urls.length + ' link: verrà generata UNA lezione che ne unisce i contenuti.\nProcedere?', "Genera un'unica lezione")) return;
  }
  const payload = Object.assign(urls.length > 1 ? { sources: urls } : { source: urls[0] }, opts);
  if (urls.length === 1 && !await confermaStimata('build', payload)) return;
  // svuota il campo solo se la richiesta e' partita: se viene rifiutata
  // (coda piena, PIN, link non valido) i link restano da riprovare
  const campo = $('#url');
  startJob('build', payload).then((ok) => { if (ok) campo.value = ''; });
};

// ---------------------------------------------------------------- linguette Genera
// File / Link / Testo: pattern ARIA tabs (frecce per spostarsi, attivazione
// immediata, scelta ricordata). Profilo e opzioni avanzate restano fuori dai
// pannelli perche' valgono per tutti i metodi.
const _genTabs = ['tabFile', 'tabLink', 'tabText', 'tabTopic'].map(id => document.getElementById(id)).filter(Boolean);
function attivaTab(id, focus) {
  _genTabs.forEach(t => {
    const on = t.id === id;
    t.setAttribute('aria-selected', on ? 'true' : 'false');
    t.tabIndex = on ? 0 : -1;
    const p = document.getElementById(t.getAttribute('aria-controls'));
    if (p) p.hidden = !on;
    if (on && focus) t.focus();
  });
  try { localStorage.setItem('panel-gen-tab', id); } catch (e) {}
}
_genTabs.forEach((t, i) => {
  t.addEventListener('click', () => attivaTab(t.id));
  t.addEventListener('keydown', e => {
    let j = null;
    if (e.key === 'ArrowRight') j = (i + 1) % _genTabs.length;
    else if (e.key === 'ArrowLeft') j = (i - 1 + _genTabs.length) % _genTabs.length;
    else if (e.key === 'Home') j = 0;
    else if (e.key === 'End') j = _genTabs.length - 1;
    if (j === null) return;
    e.preventDefault();
    attivaTab(_genTabs[j].id, true);
  });
});
let _tabInizio = 'tabFile';
try { _tabInizio = localStorage.getItem('panel-gen-tab') || 'tabFile'; } catch (e) {}
if (_genTabs.some(t => t.id === _tabInizio)) attivaTab(_tabInizio);

// ---------------------------------------------------------------- editor
let ED = { lesson: null, slides: [], idx: 0 };
async function openEditor(lesson) {
  let r, j;
  try {
    r = await fetch('/api/lesson_data?lesson=' + encodeURIComponent(lesson));
    j = await r.json().catch(() => ({}));
  } catch (e) {
    await dlgMsg('Editor fallito: ' + e.message);
    return;
  }
  if (!r.ok || j.error) { await dlgMsg('Editor fallito: ' + (j.error || r.status)); return; }
  ED = { lesson, slides: j.slides || [], idx: 0 };
  if (!ED.slides.length) { await dlgMsg('Lezione senza slide.'); return; }
  renderEditor();
  $('#editor').hidden = false;
  $('#editor').scrollIntoView({
    behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
}
function renderEditor() {
  const s = ED.slides[ED.idx];
  $('#edSel').innerHTML = ED.slides.map((x, i) =>
    `<option value="${i}"${i === ED.idx ? ' selected' : ''}>${i + 1}. ${esc((x.title || '').slice(0, 50))}</option>`).join('');
  $('#edTitle').value = s.title || '';
  $('#edNarr').value = s.narration || '';
  const _edNote = $('#edNote'); if (_edNote) _edNote.value = s.note || '';
  const q = s.quiz || {};
  $('#edQuizQ').value = q.q || q.domanda || '';
  const opts = q.opts || q.opzioni || [];
  $('#edQuizOpts').value = opts.map(o => ((o.ok || o.corretta) ? '* ' : '') + (o.t || o.testo || '')).join('\n');
  $('#edMeta').textContent = `Slide ${ED.idx + 1}/${ED.slides.length}` +
    (s.quiz ? '' : ' · (nessun quiz: compila domanda+opzioni per aggiungerlo)');
  $('#edMsg').hidden = true;
}
function edErr(t) {
  const m = $('#edMsg');
  if (!m) return;
  m.textContent = t; m.hidden = false; m.className = 'upmsg err';
}
async function saveEditor() {
  const msg = $('#edMsg');
  const lines = $('#edQuizOpts').value.split('\n').map(x => x.trim()).filter(Boolean);
  let quiz = null;
  if ($('#edQuizQ').value.trim() || lines.length) {
    quiz = { domanda: $('#edQuizQ').value.trim(),
             opzioni: lines.map(l => l.startsWith('* ')
               ? { testo: l.slice(2).trim(), corretta: true }
               : { testo: l, corretta: false }) };
  }
  const body = { lesson: ED.lesson, index: ED.idx,
    patch: { title: $('#edTitle').value, narration: $('#edNarr').value,
             note: ($('#edNote') ? $('#edNote').value : ''),
             ...(quiz ? { quiz } : {}) } };
  msg.textContent = 'Salvataggio…'; msg.hidden = false; msg.className = 'upmsg';
  try {
    const r = await pfetch('/api/save_slide', { method: 'POST',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || !j.ok) throw new Error(j.error || ('Errore ' + r.status));
    msg.textContent = '✔ Salvato.';
    msg.className = 'upmsg ok';
    openEditor(ED.lesson);
  } catch (e) { msg.textContent = '✗ ' + e.message; msg.className = 'upmsg err'; }
}
async function moveEditor(d) {
  const to = ED.idx + d;
  if (to < 0 || to >= ED.slides.length) return;
  const r = await pfetch('/api/move_slide', { method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ lesson: ED.lesson, from: ED.idx, to }) });
  if (!r.ok) { edErr('Spostamento fallito'); return; }
  ED.idx = to; openEditor(ED.lesson);
}
async function addEditor() {
  const t = await dlgPrompt('Titolo nuova slide:'); if (t === null) return;
  const n = (await dlgPrompt('Spiegazione mostrata sotto la slide (può restare vuota):')) || '';
  const r = await pfetch('/api/add_slide', { method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ lesson: ED.lesson, title: t, narration: n }) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok || !j.ok) { edErr('Aggiunta fallita: ' + (j.error || r.status)); return; }
  ED.idx = j.pos || 0; openEditor(ED.lesson);
}
async function delEditor() {
  if (!await dlgConferma('Eliminare la slide ' + (ED.idx + 1) + '?', 'Elimina')) return;
  const r = await pfetch('/api/delete_slide', { method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ lesson: ED.lesson, index: ED.idx }) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok || !j.ok) { edErr('Eliminazione fallita: ' + (j.error || r.status)); return; }
  ED.idx = 0; openEditor(ED.lesson);
}
// Pulsanti statici prima collegati con onclick inline nell'HTML: ora un
// solo posto (qui) li collega. Le guardie null servono con HTML in cache
// vecchio, come nel player.
const _edSel = $('#edSel');
if (_edSel) _edSel.addEventListener('change', e => { ED.idx = +e.target.value; renderEditor(); });
const _edClose = $('#edClose');
if (_edClose) _edClose.onclick = () => { $('#editor').hidden = true; };
const _edSave = $('#edSave'); if (_edSave) _edSave.onclick = saveEditor;
const _edBack = $('#edBack'); if (_edBack) _edBack.onclick = () => moveEditor(-1);
const _edFwd = $('#edFwd'); if (_edFwd) _edFwd.onclick = () => moveEditor(1);
const _edAdd = $('#edAdd'); if (_edAdd) _edAdd.onclick = addEditor;
const _edDel = $('#edDel'); if (_edDel) _edDel.onclick = delEditor;
const _btnRp = $('#btnRefreshPlayer'); if (_btnRp) _btnRp.onclick = refreshPlayer;
const _btnCh = $('#btnClearHist'); if (_btnCh) _btnCh.onclick = clearHistory;
const _auEl = $('#autoupd');
if (_auEl) _auEl.onclick = () => { _autoUpdChiuso = true; _auEl.hidden = true; };
const _btnLd = $('#btnLogsDl');
if (_btnLd) _btnLd.onclick = () => { const f = document.getElementById('logsFilter'); const t = f ? f.value : 'tutto'; location.href = '/api/logs_download?tipo=' + encodeURIComponent(t); };
const _btnDr = $('#btnDiagReport');
if (_btnDr) _btnDr.onclick = () => { const m = ($('#diagMode')?.value || 'tech'); location.href = '/api/diagnostic_report?mode=' + encodeURIComponent(m); };

function _llmHint(cat) {
  const m = {
    timeout: 'Timeout: aumenta timeout probe o verifica carico/route 9router.',
    auth: 'Auth: controlla chiave/API 9router.',
    model_missing: 'Modello assente: scegli un modello presente in /v1/models.',
    router_down: '9router non raggiungibile: avvia/controlla 9router su localhost.',
    empty_reply: 'Risposta vuota: modello/route raggiunto ma non ha prodotto output utile.',
    error: 'Errore generico: apri il report diagnostico.'
  };
  return m[cat] || '';
}
function _esc(s){ return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function _catLabel(cat){
  const m = {timeout:'timeout', auth:'auth', model_missing:'modello assente', router_down:'router down', empty_reply:'risposta vuota', error:'errore'};
  return m[cat] || cat || 'errore';
}
function _badgeCat(cat, ok){
  if (ok) return '<span class="badge ok">OK</span>';
  const cls = (cat === 'timeout' || cat === 'model_missing' || cat === 'empty_reply') ? 'warn' : 'err';
  return '<span class="badge ' + cls + '">' + _esc(_catLabel(cat)) + '</span>';
}

function _renderLlmProbe(s) {
  const out = $('#llmProbeOut');
  if (!out) return;
  if (s.error && !s.result) { out.hidden = false; out.textContent = 'Errore probe: ' + s.error; return; }
  const r = s.result || s;
  if (r && r.results) {
    const topUsed = r.used || r.last_used || '';
    const topUsedTxt = (topUsed && topUsed !== r.active) ? ' <span class="probeHint">modello usato: ' + _esc(topUsed) + '</span>' : '';
    const rows = ['<div class="probeRow"><strong>Modello attivo:</strong> ' + _esc(r.active || '-') + topUsedTxt + ' <span class="probeHint">configurato: ' + _esc(r.configured || '-') + '</span></div>'];
    (r.results || []).forEach(x => {
      const hint = x.category ? _llmHint(x.category) : (x.ok ? '' : _llmHint('error'));
      const used = x.used || '';
      const usedTxt = (x.ok && used) ? '<span class="probeHint">usato: ' + _esc(used) + '</span>' : '';
      rows.push('<div class="probeRow">' + _badgeCat(x.category, !!x.ok) + '<strong>' + _esc(x.model || '-') + '</strong>' + usedTxt + '<span>' + _esc(String(x.ms || 0)) + 'ms</span>' + (x.error ? '<span class="probeHint">' + _esc(x.error) + '</span>' : (x.reply ? '<span class="probeHint">"' + _esc(x.reply) + '"</span>' : '')) + (hint ? '<span class="probeHint">→ ' + _esc(hint) + '</span>' : '') + '</div>');
    });
    out.hidden = false; out.innerHTML = rows.join('');
  }
}

async function runLlmProbe() {
  const out = $('#llmProbeOut');
  const btn = $('#btnLlmProbe');
  if (out) { out.hidden = false; out.textContent = 'Probe LLM in corso…'; }
  if (btn) btn.disabled = true;
  try {
    await teacherPost('llm_probe', {});
    for (let i = 0; i < 120; i++) {
      await new Promise(res => setTimeout(res, 1000));
      const s = await api('llm_probe');
      if (!s.running) { _renderLlmProbe(s); refreshLlmStatus(); return; }
      if (out) out.textContent = 'Probe LLM in corso… (' + (i + 1) + 's)';
    }
    if (out) out.textContent = 'Probe ancora in corso (timeout UI).';
  } catch (e) {
    if (out) out.textContent = 'Probe non disponibile: ' + e.message;
  } finally {
    if (btn) btn.disabled = false;
  }
}
const _btnLp = $('#btnLlmProbe');
if (_btnLp) _btnLp.onclick = runLlmProbe;
async function loadLlmModels() {
  const sel = $('#llmModel');
  if (!sel) return;
  try {
    const j = await api('llm_models');
    const models = (j && j.models) ? j.models : [];
    const current = sel.value || j.configured || '';
    sel.innerHTML = '';
    const add = (v) => { const o = document.createElement('option'); o.value = v; o.textContent = v; sel.appendChild(o); };
    if (!models.length && current) add(current);
    models.forEach(add);
    if (current && !models.includes(current)) { const o=document.createElement('option'); o.value=current; o.textContent=current+' (configurato, non in /v1/models)'; sel.insertBefore(o, sel.firstChild); }
    if (current) sel.value = current;
    const warn = $('#llmWarn');
    if (warn && current && models.length && !models.includes(current)) { warn.hidden = false; warn.className='upmsg warn'; warn.textContent = 'Attenzione: il modello configurato non risulta in /v1/models.'; }
  } catch (_e) { /* non bloccare UI */ }
}
const _btnLm = $('#btnLlmModels');
if (_btnLm) _btnLm.onclick = loadLlmModels;
const _selLm = $('#llmModel');
if (_selLm) _selLm.onchange = () => {
  const warn = $('#llmWarn'); if (!warn) return;
  const opt = _selLm.options[_selLm.selectedIndex];
  if (opt && /non in \/v1\/models/.test(opt.textContent || '')) { warn.hidden=false; warn.className='upmsg warn'; warn.textContent='⚠ Il modello selezionato non risulta in /v1/models.'; }
  else { warn.hidden=true; warn.textContent=''; }
};
async function refreshLlmCache() {
  const el = $('#llmCacheInfo');
  if (!el) return;
  try {
    const c = await api('llm_cache');
    el.textContent = 'Cache LLM: ' + (c.entries || 0) + '/' + (c.max || 0) + ' voci · ' + fmtSize(c.bytes || 0);
    el.className = 'upmsg sm';
  } catch (e) {
    el.textContent = 'Cache LLM: non disponibile (' + e.message + ')';
    el.className = 'upmsg sm err';
  }
}
const _btnLcc = $('#btnLlmCacheClear');
if (_btnLcc) _btnLcc.onclick = async () => {
  if (!await dlgConferma('Svuotare la cache LLM? Le prossime generazioni rifaranno le chiamate al modello.', 'Svuota cache')) return;
  try {
    const j = await teacherPost('llm_cache_clear', {});
    if (j.ok === false) throw new Error(j.error || 'errore');
    const info = $('#llmCacheInfo');
    if (info) {
      info.textContent = 'Cache LLM svuotata: ' + (j.removed || 0) + ' voci, ' + fmtSize(j.freed_bytes || 0) + ' liberati.';
      info.className = 'upmsg sm ok';
    }
    refreshLlmStatus();
  } catch (e) {
    const info = $('#llmCacheInfo');
    if (info) { info.textContent = 'Svuota cache non riuscita: ' + e.message; info.className = 'upmsg sm err'; }
  }
};

async function loadBackups() {
  const sel = $('#backupSel');
  if (!sel) return;
  try {
    const j = await api('backups');
    const bs = j.backups || [];
    sel.innerHTML = bs.length ? bs.map(b => {
      const d = b.created ? new Date(b.created * 1000).toLocaleString('it-IT') : '';
      return '<option value="' + escAttr(b.file) + '">' + esc(b.lesson.replace(/_lesson$/, '')) + ' · ' + esc(d) + ' · ' + esc(b.reason || '') + ' · ' + fmtSize(b.size || 0) + '</option>';
    }).join('') : '<option value="">Nessun backup</option>';
    sel.disabled = !bs.length;
  } catch (e) { /* ignora: il pannello resta usabile */ }
}
const _btnBR = $('#btnBackupRestore');
if (_btnBR) _btnBR.onclick = async () => {
  const sel = $('#backupSel');
  const file = sel ? sel.value : '';
  const msg = $('#backupMsg');
  if (!file) {
    if (msg) { msg.hidden = false; msg.className = 'upmsg sm err'; msg.textContent = 'Nessun backup da ripristinare.'; }
    return;
  }
  if (!await dlgConferma('Ripristinare il backup selezionato come nuova lezione?', 'Ripristina')) return;
  _busy(_btnBR, true);
  try {
    const j = await teacherPost('restore_backup', {backup: file});
    if (j.ok === false) throw new Error(j.error || 'errore');
    if (msg) { msg.hidden = false; msg.className = 'upmsg sm ok'; msg.textContent = '✔ Backup ripristinato: ' + j.name; }
    await refresh();
    loadBackups();
  } catch (e) {
    if (msg) { msg.hidden = false; msg.className = 'upmsg sm err'; msg.textContent = 'Ripristino non riuscito: ' + e.message; }
  } finally { _busy(_btnBR, false); }
};

const _btnLc = $('#btnLlmClearHistory');
if (_btnLc) _btnLc.onclick = async () => {
  try {
    const j = await teacherPost('llm_history_clear', {});
    if (j.ok === false) throw new Error(j.error || 'errore');
    refreshLlmStatus();
    const out = $('#llmHistory'); if (out) { out.hidden = true; out.textContent=''; }
  } catch (e) {
    const msg = $('#llmStatus'); if (msg) { msg.textContent = 'Errore svuota storico: ' + e.message; msg.className='upmsg err'; }
  }
};
const _btnLs = $('#btnLlmSave');
if (_btnLs) _btnLs.onclick = async () => {
  const msg = $('#llmStatus');
  try {
    const body = {llm_model: ($('#llmModel')?.value || '').trim(), llm_verify_ttl: Number($('#llmTtl')?.value || 300), llm_probe_timeout: Number($('#llmProbeTimeout')?.value || 12), llm_probe_budget_s: Number($('#llmProbeBudget')?.value || 45), llm_history_max_kb: Number($('#llmHistoryMaxKb')?.value || 256), llm_audit_max_kb: Number($('#llmAuditMaxKb')?.value || 256)};
    const j = await teacherPost('llm_config', body);
    if (j.ok === false) throw new Error(j.error || 'salvataggio fallito');
    const warn = $('#llmWarn');
    if (j.warning) { if (warn) { warn.hidden=false; warn.className='upmsg warn'; warn.textContent='⚠ ' + j.warning; } if (msg) { msg.textContent='Config salvata con avviso.'; msg.className='upmsg warn'; } }
    else { if (warn) { warn.hidden=true; warn.textContent=''; } if (msg) { msg.textContent = 'Config LLM salvata.'; msg.className = 'upmsg ok'; } }
    refreshLlmStatus();
  } catch (e) {
    if (msg) { msg.textContent = 'Errore salvataggio LLM: ' + e.message; msg.className = 'upmsg err'; }
  }
};

async function refreshLlmStatus() {
  const el = $('#llmStatus');
  if (!el) return;
  try {
    const s = await api('llm_status');
    const uEl = $('#llmUsed');
    if (s.error) {
      el.textContent = 'Stato LLM: non disponibile (' + s.error + ')';
      el.className = 'upmsg err';
      if (uEl) { uEl.textContent = 'Modello in uso: non disponibile'; uEl.className = 'upmsg warn'; }
      return;
    }
    const when = s.at ? new Date(s.at * 1000).toLocaleTimeString('it-IT') : 'mai';
    const active = s.active || '';
    const mod = active || s.configured || '-';
    const ok = !!active;
    const lastUsed = s.last_used || '';
    const reqLast = s.last_requested || '';
    const usedOk = lastUsed && (!reqLast || reqLast === active || lastUsed === active);
    const usedActual = (ok && usedOk) ? lastUsed : '';
    const usedShow = (usedActual && usedActual !== active) ? (active + ' → ' + usedActual) : active;
    const agg = (s.metrics && s.metrics.aggregate) ? s.metrics.aggregate : null;
    const fr = (s.metrics && s.metrics.fallback_refresh) ? (' · fallback: ' + s.metrics.fallback_refresh) : '';
    const cats = (s.metrics && s.metrics.history) ? s.metrics.history.filter(x=>x && x.kind==='probe' && x.category).reduce((acc,x)=>{acc[x.category]=(acc[x.category]||0)+1; return acc;},{}) : {};
    const catStr = Object.keys(cats).length ? (' · categorie: ' + Object.keys(cats).map(k=>_catLabel(k)+'='+cats[k]).join(', ')) : '';
    const ag = agg ? (' · probe ok/fail: ' + (agg.probe_ok||0) + '/' + (agg.probe_fail||0) + catStr) : '';
    const mismatch = active && s.configured && active !== s.configured;
    const mIn = $('#llmModel'); if (mIn && !mIn.value) { if (mIn.tagName === 'SELECT') { const o=document.createElement('option'); o.value=s.configured||''; o.textContent=s.configured||'-'; mIn.appendChild(o); mIn.value=s.configured||''; } else { mIn.value = s.configured || ''; } }
    const tIn = $('#llmTtl'); if (tIn && !tIn.value) tIn.value = s.ttl || 300;
    const pIn = $('#llmProbeTimeout'); if (pIn && !pIn.value) pIn.value = s.probe_timeout || 12;
    const bIn = $('#llmProbeBudget'); if (bIn && !bIn.value) bIn.value = s.probe_budget_s || 45;
    const hmk = $('#llmHistoryMaxKb'); if (hmk && !hmk.value) hmk.value = (s.history_max_kb || 256);
    const amk = $('#llmAuditMaxKb'); if (amk && !amk.value) amk.value = (s.audit_max_kb || 256);
    el.textContent = 'Stato LLM: ' + (ok ? 'attivo' : 'non verificato') + ' · modello: ' + mod + (ok && usedActual && usedActual !== active ? ' → ' + usedActual : '') + (mismatch ? ' (configurato: ' + s.configured + ')' : '') + ' · ultimo probe: ' + when + ' · TTL: ' + (s.ttl || 300) + 's · timeout probe: ' + (s.probe_timeout || 12) + 's' + fr + ag;
    el.className = 'upmsg ' + (mismatch ? 'warn' : (ok ? 'ok' : 'warn'));
    if (uEl) {
      if (ok) {
        uEl.textContent = 'Modello in uso: ' + usedShow;
        uEl.className = 'upmsg ' + (mismatch ? 'warn' : 'ok');
      } else {
        uEl.textContent = 'Modello in uso: non verificato (configurato: ' + (s.configured || '-') + ')';
        uEl.className = 'upmsg warn';
      }
    }
    const h = $('#llmHistory');
    const hist = (s.metrics && s.metrics.history) ? s.metrics.history : [];
    if (h) {
      if (!hist.length) { h.hidden = true; h.textContent=''; }
      else {
        const lines = ['Storico probe/fallback (ultimi):'];
        hist.slice(-8).reverse().forEach(ev => {
          const ts = ev.at ? new Date(ev.at * 1000).toLocaleTimeString('it-IT') : '-';
          lines.push(ts + '  ' + (ev.kind || 'probe') + '  attivo=' + (ev.active || '-') + (ev.used ? '  usato=' + ev.used : '') + (ev.ok===false?'  FAIL':''));
        });
        h.hidden = false; h.textContent = lines.join('\n');
      }
    }
  } catch (e) {
    el.textContent = 'Stato LLM: non disponibile (' + e.message + ')';
    el.className = 'upmsg err';
  }
}
document.querySelector('#btnTheme').onclick = () =>
  applyPanelTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
refresh();
loadLan();
loadSettings();
_refreshTrashBatches();
refreshProg();
refreshLlmStatus();
refreshLlmCache();
loadBackups();
loadLlmModels();
// il progresso si legge anche a job fermo: altrimenti la riga resta con la
// fase intermedia dell'ultima generazione ("strutturazione LLM — 15%")
setInterval(() => { if (visibile()) refreshProg(); }, 2000);
setInterval(() => { if (!busy && visibile()) refresh(); }, 4000);
setInterval(() => { if (visibile()) refreshLlmStatus(); }, 15000);
// tornando in primo piano l'elenco va ricaricato subito: con la scheda
// nascosta i timer sono throttlati e la lista potrebbe essere vecchia
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) { refresh(); refreshProg(true); refreshLlmStatus(); refreshLlmCache(); loadBackups(); }
});
