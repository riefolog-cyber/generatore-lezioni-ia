
const $ = s => document.querySelector(s);
// ------------------------------------------------------------ guardie di compatibilità
// Se index.html è vecchio (cache del browser) e main.js è nuovo, gli elementi
// mancano: senza guardie il player resta una pagina bianca con pochi tasti.
const _btn = id => document.getElementById(id);
if (!_btn('slide') || !_btn('dots')) {
  document.body.innerHTML = '<div style="padding:40px;font-family:system-ui,sans-serif;color:#edf3fd;background:#090f1c;min-height:100vh;box-sizing:border-box">'
    + '<h2 style="font-family:Georgia,serif;border-bottom:2px solid #86a6ff;padding-bottom:10px">⚠ Pagina non aggiornata</h2>'
    + '<p>Il browser ha caricato una vecchia versione dalla cache.</p>'
    + '<button onclick="location.reload(true)" style="padding:12px 22px;font-size:16px;font-weight:800;cursor:pointer;background:linear-gradient(135deg,#86a6ff,#2b50e0);color:#071123;border:0;border-radius:12px">'
    + '🔄 Ricarica la pagina</button></div>';
  throw new Error('index.html obsoleto: ricaricare la pagina');
}
function _safe(id) {
  const n = _btn(id);
  if (!n) console.warn('elemento mancante (cache?):', id);
  return n;
}
const data = window.LESSON_DATA || { titolo: 'Lezione', slides: [] };
const slides = data.slides;
if (!slides.length) {
  document.body.innerHTML = '<div style="padding:40px;font-family:system-ui,sans-serif;color:#edf3fd;background:#090f1c;min-height:100vh;box-sizing:border-box">'
    + '<h2 style="font-family:Georgia,serif;border-bottom:2px solid #86a6ff;padding-bottom:10px">⚠ Dati della lezione non trovati</h2>'
    + '<p>Il file lesson-data.js è assente o non valido: rigenera la lezione.</p>'
    + '<button onclick="location.reload(true)" style="padding:12px 22px;font-size:16px;font-weight:800;cursor:pointer;background:linear-gradient(135deg,#86a6ff,#2b50e0);color:#071123;border:0;border-radius:12px">'
    + '🔄 Ricarica la pagina</button></div>';
  throw new Error('lesson-data.js vuoto o non valido');
}
// Impronta del contenuto DENTRO la chiave di ripresa: se la lezione viene
// rigenerata (stesso titolo, slide diverse) la posizione salvata della
// versione precedente non deve essere riapplicata — altrimenti il player
// riparte da metà percorso e la prima pagina "non si vede".
function _fingerprint(s2) {
  let hh = 5381;
  for (let j = 0; j < s2.length; j++) hh = ((hh << 5) + hh + s2.charCodeAt(j)) | 0;
  return (hh >>> 0).toString(36);
}
const DATA_KEY = 'lesson-' + (data.titolo || 'lezione') + '-'
  + slides.length + 's-'
  + _fingerprint(slides.map(s2 => s2.narration || '').join('|'));
// nome dello studente per il report del docente (una sola volta, poi salvato)
let studentName = '';
try { studentName = localStorage.getItem(DATA_KEY + '-nome') || ''; } catch (e) {}
let cur = 0, results = {};
// streak di risposte corrette consecutive: contatore della serie in corso e
// record personale persistito (per la lezione) in localStorage
var STREAK = { cur: 0, best: 0 };   // var: accessibile da console/test
try {
  const bs = JSON.parse(localStorage.getItem(DATA_KEY + '-streak') || 'null');
  if (bs && Number.isInteger(bs.best) && bs.best >= 0) STREAK.best = bs.best;
} catch (e) {}
function saveStreak() {
  try { localStorage.setItem(DATA_KEY + '-streak', JSON.stringify({ best: STREAK.best })); } catch (e) {}
}
// tempo di lezione + registro risposte (per l'export del docente)
let sessStart = Date.now(), sessMs = 0;
document.addEventListener('visibilitychange', () => {
  if (document.hidden) sessMs += Date.now() - sessStart; else sessStart = Date.now();
  if (document.hidden) saveProg();   // scheda coperta: salva prima che il browser possa chiuderla
  // scheda in secondo piano: aurora ferma, niente consumo a video acceso
  document.body.classList.toggle('idle', document.hidden || isIdle());
});
// --- gating dell'aurora: si riattiva a ogni interazione, si ferma dopo 2,5 s
let _idleTimer = null, _lastAct = Date.now();
function isIdle() { return Date.now() - _lastAct > 2500; }
function wake() {
  _lastAct = Date.now();
  document.body.classList.remove('idle');
  clearTimeout(_idleTimer);
  _idleTimer = setTimeout(() => document.body.classList.add('idle'), 2500);
}
['pointerdown', 'keydown', 'wheel', 'touchstart'].forEach(ev =>
  document.addEventListener(ev, wake, { passive: true }));
wake();
let slideEnteredAt = Date.now(), lastAnswerAt = 0;
var LOG = [];   // var: accessibile anche da console/test (window.LOG)
function logAnswer(slideIdx, tipo, esito) {
  askName();   // alla prima risposta, non all'apertura della pagina
  const now = Date.now();
  LOG.push({ studente: studentName, slide: slideIdx + 1, tipo,
             esito: !!esito,
             tempo: Math.round((now - (lastAnswerAt || slideEnteredAt)) / 1000) });
  lastAnswerAt = now;
  // Segnalibro automatico su errore. Prima la slide finiva nel percorso di
  // ripasso solo se lo studente premeva a mano 🔖: in una lezione da 40
  // attività, le slide in cui aveva sbagliato restavano fuori dal ripasso,
  // cioè il ripasso non guardava dove l'errore era avvenuto.
  if (!esito && tipiAttivita(slideIdx)) markReview(slideIdx, true);
  saveProg();
}
function tipiAttivita(i) {
  return (slides[i] && slides[i].blocks || []).some(b =>
    ACT_TYPES.some(t => b[t]) || (b.quiz && b.quiz.q));
}
// Qualcosa da fare su questa slide? Comprende anche le flashcard, che non
// sono conteggiate nel punteggio (sono esercizio facoltativo) ma sono comunque
// cliccabili. Non governa piu' l'avanzamento automatico (non esiste piu'):
// resta un informatore sul tipo di slide, usato dai test e a disposizione del
// docente.
function slideHaAttivita(i) {
  return (slides[i] && slides[i].blocks || []).some(b =>
    ACT_TYPES.some(t => b[t]) || b.flashcards || (b.quiz && b.quiz.q));
}
let animDir = 'init', celebrated = false;
var RIPASSO = [], RIPASSO_POS = 0;   // percorso di ripasso sulle slide segnalate 🔖
let lastSlideTime = null;            // per il tempo per slide del report docente
const slideTimes = {};               // slide (0-based) -> ms trascorsi
// riprendi da dove eri + segnalibri "da rivedere" (persistiti in localStorage)
var review = new Set();   // var: accessibile da console/test
try { review = new Set(JSON.parse(localStorage.getItem(DATA_KEY + '-review') || '[]')); } catch (e) {}
function saveReview() {
  try { localStorage.setItem(DATA_KEY + '-review', JSON.stringify([...review])); } catch (e) {}
}
// Parametro ?attivita=N: da quale slide parte il percorso. Va letto PRIMA di
// restorePos (che altrimenti riporterebbe l'alunno sulla slide memorizzata).
let FOCUS_SLIDE = -1;
try {
  const m = /[?&]attivita=(\d+)/.exec(location.search || '');
  if (m) {
    const n = parseInt(m[1], 10);
    if (Number.isInteger(n) && n >= 0) FOCUS_SLIDE = n;
  }
} catch (e) {}
(function restorePos() {
  if (FOCUS_SLIDE >= 0) return;   // focus: si parte dall'attività, non dalla cronologia
  try {
    const saved = JSON.parse(localStorage.getItem(DATA_KEY) || 'null');
    if (saved && Number.isInteger(saved.slide) && saved.slide >= 0 && saved.slide < slides.length) {
      cur = saved.slide;
    }
  } catch (e) {}
})();
function savePos() {
  try { localStorage.setItem(DATA_KEY, JSON.stringify({ slide: cur })); } catch (e) {}
  saveProg();
}

// --- progressione completa (risposte incluse) ---------------------------
// Prima veniva salvata solo la posizione: chi chiudeva a meta' prova e
// riapriva ripartiva dalla slide giusta ma con TUTTE le risposte azzerate
// ("ricomincia dall'inizio"), su telefono e su PC. Ora si persiste anche
// registro risposte, risultati per slide, nome, tempo ed esame in corso.
function _progFp() {
  return _fingerprint(slides.map(function (s2) {
    const bl = (s2.blocks || []).map(function (b) {
      if (!b || typeof b !== 'object') return '?';
      const txt = String(b.p || b.h1 || b.h2 || (b.quiz && b.quiz.q) || '').slice(0, 40);
      return Object.keys(b).join(',') + ':' + txt;
    }).join(';');
    return (s2.title || '') + '|' + bl;
  }).join(';;') + '|' + slides.length);
}
// Appunti personali per slide: restano sul dispositivo e viaggiano con la
// progressione esportata/importata (così seguono lo studente su un altro PC).
let NOTES = {};
function _noteValide(n) {
  const out = {};
  if (!n || typeof n !== 'object' || Array.isArray(n)) return out;
  for (const k of Object.keys(n)) {
    const i = Number(k);
    if (!Number.isInteger(i) || i < 0 || i >= slides.length) continue;
    if (typeof n[k] !== 'string') continue;
    const v = n[k].slice(0, 4000);
    if (v.trim()) out[i] = v;
  }
  return out;
}
try { NOTES = _noteValide(JSON.parse(localStorage.getItem(DATA_KEY + '-notes') || 'null')); } catch (e) {}
var SAVED_PROG = null;
function progPayload() {
  if (FOCUS_SLIDE >= 0) return null;   // il percorso focus non sporca la progressione normale
  return {
    v: 1, fp: _progFp(), slide: cur, log: LOG, results: results,
    nome: studentName, mode: lessonMode, notes: NOTES,
    exam: examOrder.length ? { order: examOrder, pos: examPos, done: examDone, endsAt: examEndsAt } : null,
    ms: sessMs + (document.hidden ? 0 : Date.now() - sessStart)
  };
}
function saveProg() {
  try {
    const payload = progPayload();
    if (payload) localStorage.setItem(DATA_KEY + '-prog', JSON.stringify(payload));
  } catch (e) {}
}
(function restoreProg() {
  if (FOCUS_SLIDE >= 0) return;
  try {
    const p = JSON.parse(localStorage.getItem(DATA_KEY + '-prog') || 'null');
    if (!p || p.v !== 1 || p.fp !== _progFp()) return;
    SAVED_PROG = p;
    if (Array.isArray(p.log)) {
      LOG.length = 0;
      p.log.forEach(function (e2) { if (e2 && typeof e2 === 'object') LOG.push(e2); });
    }
    if (p.results && typeof p.results === 'object' && !Array.isArray(p.results)) results = p.results;
    if (p.notes !== undefined) NOTES = _noteValide(p.notes);
    if (typeof p.nome === 'string' && p.nome) studentName = p.nome;
    if (Number.isInteger(p.slide) && p.slide >= 0 && p.slide < slides.length) cur = p.slide;
    if (Number.isInteger(p.ms) && p.ms > 0) sessMs = p.ms;
  } catch (e) {}
})();
// Ancora #slide=N (o #sN, N in base 1) per aprire direttamente una slide
// condivisa: "Copia link" la include. Il percorso ?attivita=N ha la priorità,
// essendo il flusso "solo attività" riservato al docente.
let HASH_SLIDE = -1;
try {
  const hm = /^#(?:slide=|s)(\d+)$/.exec(location.hash || '');
  if (hm) {
    const n = parseInt(hm[1], 10) - 1;
    if (Number.isInteger(n) && n >= 0 && n < slides.length) HASH_SLIDE = n;
  }
} catch (e) {}
if (HASH_SLIDE >= 0 && FOCUS_SLIDE < 0) cur = HASH_SLIDE;
// Il telefono puo' uccidere la pagina senza preavviso (app in secondo
// piano): pagehide/beforeunload sono l'ultima occasione per salvare.
window.addEventListener('pagehide', saveProg);
window.addEventListener('beforeunload', saveProg);
const ACT_TYPES = ['quiz', 'match', 'vf', 'seq', 'compila', 'workbook',
                   'scenario', 'errore', 'classifica', 'multi', 'intruso',
                   'invertita', 'sondaggio'];
// Modalità "una sola attività": il docente condivide ?attivita=N e gli alunni
// vedono SOLO il percorso che parte da quella slide (niente mappa, ricerca,
// esame né salti a slide esterne): cliccando Avanti si prosegue il modulo.
let focusAct = (FOCUS_SLIDE >= 0 && FOCUS_SLIDE < slides.length) ? FOCUS_SLIDE : -1;
const FOCUS = focusAct >= 0;
// Percorso dell'alunno in focus: dalla slide dell'attività fino alla fine.
const FOCUS_STOP = FOCUS ? focusAct : -1;
const activeIdx = slides.map((s, i) =>
  (s.blocks || []).some(b => ACT_TYPES.some(k => b[k])) ? i : -1).filter(i => i >= 0);
// slide di apertura dei moduli: alimentano la barra di navigazione dei moduli
const MODNAV = slides.map((s, i) => {
  const cb = (s.blocks || []).find(x => x.callout && /^Modulo\s*\d+\s*di/i.test(x.callout));
  if (!cb) return null;
  const n = (cb.callout.match(/^Modulo\s*(\d+)\s*di/i) || [0, '1'])[1];
  const label = (s.title || '').replace(/^Modulo\s*\d+\s*[-–—]\s*/i, '').trim() || ('Modulo ' + n);
  return { i, n: +n, label };
}).filter(Boolean);
const LAST = slides.length - 1;

// Modalità operative: studente (predefinita) ed esame.
let lessonMode = 'student';
let examOrder = [], examPos = 0, examTimer = null, examEndsAt = 0, examDone = false;
function setLessonMode(next) {
  lessonMode = next === 'exam' ? 'exam' : 'student';
  document.documentElement.dataset.mode = lessonMode;
  try { localStorage.setItem(DATA_KEY + '-mode', lessonMode); } catch (e) {}
  const eb = _safe('btnModeExam');
  if (eb) eb.setAttribute('aria-pressed', lessonMode === 'exam' ? 'true' : 'false');
  const banner = _safe('examBanner'), timer = _safe('examTimer');
  if (lessonMode !== 'exam') {
    if (timer) timer.hidden = true;
    if (banner) banner.hidden = true;
    if (examTimer) { clearInterval(examTimer); examTimer = null; }
  }
}
function _examClock(txt) {
  const v = document.getElementById('examTimerVal');
  if (v) { v.textContent = txt; return; }
  const t2 = _safe('examTimer'); if (t2) t2.textContent = txt;
}
function fmtExam(ms) {
  const s = Math.max(0, Math.ceil(ms / 1000));
  return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');
}
function chipMsg(txt, ms) {
  const chip = _btn('rvw');
  if (!chip) return;
  chip.hidden = false;
  chip.textContent = txt;
  clearTimeout(chip._t);
  chip._t = setTimeout(() => { chip.hidden = true; }, ms || 2200);
}
function confermaEsame() {
  const box = _btn('cfbox'), okB = _btn('cfOk'), noB = _btn('cfNo');
  if (!box || !okB || !noB) return Promise.resolve(false);
  const prima = document.activeElement;
  box.hidden = false;
  return new Promise(res => {
    const chiudi = v => {
      box.hidden = true;
      okB.onclick = noB.onclick = box.onclick = box.onkeydown = null;
      if (prima && prima.focus) prima.focus();
      res(v);
    };
    okB.onclick = () => chiudi(true);
    noB.onclick = () => chiudi(false);
    box.onclick = e => { if (e.target === box) chiudi(false); };
    box.onkeydown = e => {
      if (e.key === 'Escape') { e.stopPropagation(); chiudi(false); }
      else if (e.key === 'Tab') {
        const f = [noB, okB];
        if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[1].focus(); }
        else if (!e.shiftKey && document.activeElement === f[1]) { e.preventDefault(); f[0].focus(); }
      }
    };
    noB.focus();   // default sicuro: Invio non avvia l'esame per sbaglio
  });
}
function startExam() {
  if (!activeIdx.length) { chipMsg('Questa lezione non contiene attività interattive.'); return; }
  confermaEsame().then(ok => { if (ok) avviaEsame(); });
}
function avviaEsame() {
  setLessonMode('exam');
  results = {}; celebrated = false; examDone = false; examOrder = shuffle(activeIdx.slice());
  examPos = 0; examEndsAt = Date.now() + 15 * 60 * 1000;
  const timer = _safe('examTimer'), banner = _safe('examBanner');
  if (timer) { timer.hidden = false; } _examClock('15:00');
  if (banner) { banner.hidden = false; banner.textContent = 'Esame: un tentativo, ordine casuale e feedback nascosto fino alla fine.'; }
  go(examOrder[0]);
  if (examTimer) clearInterval(examTimer);
  examTimer = setInterval(() => {
    const left = examEndsAt - Date.now();
    _examClock(fmtExam(left));
    if (left <= 0 && !examDone) finishExam();
  }, 1000);
}
function finishExam() {
  if (examDone) return;
  examDone = true;
  if (examTimer) { clearInterval(examTimer); examTimer = null; }
  const timer = _safe('examTimer'), banner = _safe('examBanner');
  _examClock('00:00');
  if (banner) { banner.hidden = false; banner.textContent = 'Esame terminato. Il punteggio è disponibile nel riepilogo.'; }
  go(LAST);
}
function goExam(delta) {
  if (lessonMode !== 'exam' || !examOrder.length) return go(cur + delta);
  const next = examPos + delta;
  if (delta > 0 && next >= examOrder.length) { finishExam(); return; }
  examPos = (next + examOrder.length) % examOrder.length;
  go(examOrder[examPos]);
}

// ------------------------------------------------------------ tema
const btnTheme = _safe('btnTheme') || el('div');
function applyTheme(tt) {
  document.documentElement.dataset.theme = tt;
  try { localStorage.setItem('lesson-theme', tt); } catch (e) {}
  const mc = document.querySelector('meta[name="theme-color"]');
  if (mc) mc.setAttribute('content', tt === 'light' ? '#edf1f7' : '#090f1c');
  if (btnTheme) { const _ic = btnTheme.querySelector('.ic'); if (_ic) _ic.textContent = tt === 'dark' ? '☀️' : '🌙'; }
}
// scelta salvata > tema scritto nel template (da config) > sistema.
// Prima il default era sempre 'dark': una lezione con tema chiaro da config
// veniva scurita dal JS al primo caricamento (e salvata dark).
let startTheme = document.documentElement.dataset.theme || 'dark';
try { startTheme = localStorage.getItem('lesson-theme') || startTheme; } catch (e) {}
if (startTheme !== 'light' && startTheme !== 'dark')
  startTheme = (window.matchMedia && matchMedia('(prefers-color-scheme: light)').matches) ? 'light' : 'dark';
applyTheme(startTheme);
if (btnTheme) btnTheme.onclick = () =>
  applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');

// ------------------------------------------------------------ helper DOM
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
// Escape HTML per l'UNICO punto in cui il player scrive markup costruito
// (la stampa del report). Tutto il resto passa da el() -> textContent, quindi
// non è iniettabile: qui invece si concatena dentro document.write, e i dati
// (titolo della slide generato dall'LLM, nome dello studente da localStorage)
// arrivano da sorgenti esterne.
function escHtml(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
// Cella CSV: neutralizza la formula injection (= + - @ iniziali).
function csvCell(v) {
  let s = String(v == null ? '' : v);
  if (s && '=+-@\t\r'.indexOf(s[0]) >= 0) s = "'" + s;
  return '"' + s.replace(/"/g, '""') + '"';
}
function shuffle(a) {
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}
// Ordine delle opzioni STABILE fra le visite alla stessa slide.
// Prima shuffle() veniva rieseguito a ogni render(): lo studente rispondeva,
// premeva Indietro e poi Avanti, e le opzioni erano in ordine diverso —
// rispondeva alla posizione, non al contenuto.
const ORDER_CACHE = new Map();
const ORDER_CACHE_MAX = 400;   // tetto di memoria: oltre, si scarta la voce piu' vecchia
function stableOrder(idx, bidx, kind, n, factory) {
  const key = idx + ':' + bidx + ':' + kind + ':' + n;
  let v = ORDER_CACHE.get(key);
  if (v === undefined) {
    v = factory();
    ORDER_CACHE.set(key, v);
    // tetto di memoria: 400 voci sono ~400 array di 4-8 interi, qualche KB.
    // NON si svuota a ogni cambio slide: farlo rimescolava le opzioni a ogni
    // visita (il test `test_ordine_opzioni_stabile` lo intercetta).
    if (ORDER_CACHE.size > ORDER_CACHE_MAX) {
      ORDER_CACHE.delete(ORDER_CACHE.keys().next().value);
    }
  }
  return v;
}
function shuffleOpts(opts) {
  const order = shuffle(opts.map((o, k) => k));
  // La risposta corretta non viene mai mostrata per prima: evita il pattern
  // "la risposta giusta è sempre A", senza cambiare il testo delle opzioni.
  const good = opts.findIndex(o => !!o.ok);
  if (order.length > 1 && order[0] === good) {
    const alt = order.findIndex(k => k !== good);
    [order[0], order[alt]] = [order[alt], order[0]];
  }
  return order;
}

// ------------------------------------------------------------ dots + stat
const dots = $('#dots');
// I pallini di navigazione erano <span> con onclick: irraggiungibili con la
// tastiera, quindi la lezione non si poteva percorrere senza mouse. Ora sono
// <button> con "roving tabindex": Tab entra nel gruppo una volta sola e le
// frecce muovono la selezione, come in uno slider.
slides.forEach((s, i) => {
  const d = document.createElement('button');
  d.type = 'button';
  d.title = (s.icon || '') + ' ' + s.title;
  d.setAttribute('aria-label', 'Vai a: ' + (s.title || ('slide ' + (i + 1))));
  d.tabIndex = i === cur ? 0 : -1;
  d.onclick = () => go(i);
  dots.appendChild(d);
});
dots.addEventListener('keydown', e => {
  const k = e.key;
  if (k !== 'ArrowRight' && k !== 'ArrowLeft' && k !== 'Home' && k !== 'End') return;
  e.preventDefault();
  let n = cur;
  if (k === 'ArrowRight') n = Math.min(slides.length - 1, cur + 1);
  else if (k === 'ArrowLeft') n = Math.max(0, cur - 1);
  else if (k === 'Home') n = 0;
  else n = slides.length - 1;
  go(n);
  const d = dots.children[cur];
  if (d) { d.tabIndex = 0; d.focus(); }
});
function doneCount() {
  let n = 0;
  for (const i of activeIdx) if (results[i]) n++;
  return n;
}
function paintDots() {
  [...dots.children].forEach((d, i) => {
    d.className = i === cur ? 'on' : (results[i] ? 'done' : '');
    d.tabIndex = i === cur ? 0 : -1;
    // stato corrente anche per i lettori di schermo (non solo colore)
    if (i === cur) d.setAttribute('aria-current', 'step');
    else d.removeAttribute('aria-current');
    if (review.has(i)) d.classList.add('rv');
  });
  // la riga dei pallini e' UNA sola e scorrevole (su una lezione da 35 slide
  // andava a tre righe e la barra in basso rubava mezzo schermo): quindi il
  // pallino corrente va portato in vista, altrimenti su slide alte resterebbe
  // fuori dal visibile
  const att = dots.children[cur];
  if (att && dots.scrollWidth > dots.clientWidth + 4) {
    const want = att.offsetLeft - (dots.clientWidth - att.offsetWidth) / 2;
    dots.scrollLeft = Math.max(0, want);
  }
  const n = doneCount();
  const st = _safe('stat');
  if (st) {
    if (n > 0 && activeIdx.length) {
      st.hidden = false;
      st.textContent = '✓ ' + n + '/' + activeIdx.length;
    } else st.hidden = true;
  }
  paintScore();
}

// ------------------------------------------------------------ punteggio
function blankCount(it) {
  return Math.max(1, String(it.frase).split('___').length - 1);
}
function slideTotal(i) {
  let t = 0;
  for (const b of slides[i].blocks || []) {
    if (b.quiz || b.scenario || b.seq || b.errore || b.match || b.flashcards
        || b.multi || b.intruso || b.invertita || b.sondaggio) t += 1;
    else if (b.classifica) t += (b.classifica.items || []).length;
    else if (b.vf) t += b.vf.length;
    else if (b.compila) t += b.compila.reduce((n, it) => n + blankCount(it), 0);
    else if (b.workbook) t += (b.workbook || []).length;
  }
  return t;
}
function attempted(i) {
  return !!results[i] && Object.keys(results[i]).length > 0;
}
function grade(i) {
  const r = results[i] || {};
  let e = 0;
  const log = (tipo, esito) => {
    if (!r._logged) r._logged = {};
    if (r._logged[tipo]) return;
    r._logged[tipo] = true;
    logAnswer(i, tipo, esito);
  };
  for (const b of slides[i].blocks || []) {
    if (b.quiz && r.quiz !== undefined) { e += r.quiz ? 1 : 0; log('quiz', r.quiz); }
    else if (b.scenario && r.scenario !== undefined) { e += r.scenario ? 1 : 0; log('scenario', r.scenario); }
    else if (b.seq && r.seq !== undefined) { e += r.seq === true ? 1 : 0; log('sequenza', r.seq === true); }
    else if (b.errore && r.errore === true) { e += 1; log('errore', true); }
    else if (b.match && r.match !== undefined) { e += r.match === true ? 1 : 0; log('abbinamenti', r.match === true); }
    else if (b.flashcards && r.flash !== undefined) { e += r.flash === true ? 1 : 0; log('flashcards', r.flash === true); }
    else if (b.classifica && r.classifica !== undefined) {
      e += r.classifica;
      log('classifica', r.classifica === (b.classifica.items || []).length);
    }
    else if (b.vf && Array.isArray(r.vf)) {
      const got = r.vf.slice(0, b.vf.length).filter(Boolean).length;
      e += got;
      log('verofalso', b.vf.length === 0 || got === b.vf.length);
    }     else if (b.multi && r.multi !== undefined) { e += r.multi ? 1 : 0; log('multi', r.multi); }
    else if (b.intruso && r.intruso !== undefined) { e += r.intruso ? 1 : 0; log('intruso', r.intruso); }
    else if (b.invertita && r.invertita !== undefined) { e += r.invertita ? 1 : 0; log('trova la domanda', r.invertita); }
    else if (b.sondaggio && r.sondaggio !== undefined) { e += 1; log('sondaggio', true); }
    else if (b.compila && Array.isArray(r.compila)) {
      const tot = b.compila.reduce((n, it) => n + blankCount(it), 0);
      const got = r.compila.slice(0, tot).filter(Boolean).length;
      e += got;
      log('compila', tot === 0 || got === tot);
    } else if (b.workbook && Array.isArray(r.workbook)) {
      const tot = b.workbook.length;
      const got = r.workbook.slice(0, tot).filter(Boolean).length;
      e += got;
      log('workbook', tot === 0 || got === tot);
    }
  }
  return { e, t: slideTotal(i) };
}
// ------------------------------------------------------------ progress hook
// Punto d'aggancio per integrazioni esterne: non invia nulla di per sé.
// Un adattatore può sostituire questo hook quando richiesto.
function reportProgress(_p) { /* nessun invio esterno predefinito */ }
// Punteggio HONESTO: il denominatore è SEMPRE il totale delle attività.
//
// Prima le attività saltate venivano escluse dal denominatore
// (`if (!attempted(i)) continue`): rispondere correttamente a 3 attività su 10
// e ignorare le altre 7 dava 3/3 = 100% di precisione, medaglia d'oro e 5
// stelle. Il numero che il docente leggeva come voto premiava la selezione,
// non l'apprendimento. Ora:
//   punti     = e / t   (t fisso: saltare costa 0 punti)
//   precisione = e / tSvolte  (come va letta: "di quelle che hai provato")
//   copertura  = tSvolte / t  (quanto hai percorso)
function scoreMetrics() {
  let e = 0, t = 0, tSvolte = 0, svolte = 0;
  for (const i of activeIdx) {
    const g = grade(i);
    t += g.t;
    if (attempted(i)) { e += g.e; tSvolte += g.t; svolte++; }
  }
  return {
    e: e, t: t, tSvolte: tSvolte, svolte: svolte, totaleAtt: activeIdx.length,
    pct: t ? Math.round(e / t * 100) : 0,
    pctSvolte: tSvolte ? Math.round(e / tSvolte * 100) : 0,
    copertura: t ? Math.round(tSvolte / t * 100) : 0,
    completo: activeIdx.length > 0 && svolte >= activeIdx.length
  };
}
// esito dell'esame finale, calcolato davvero (prima era solo una stringa
// "soglia 70%" scritta nella slide, mai confrontata con nulla)
function examMetrics() {
  const idx = examIdx();
  if (!idx.length) return null;
  let e = 0, t = 0;
  idx.forEach(i => { const g = grade(i); e += g.e; t += g.t; });
  const svolte = idx.filter(i => attempted(i)).length;
  const soglia = Math.ceil(t * 0.7);
  return { e: e, t: t, svolte: svolte, totale: idx.length, soglia: soglia,
           pct: t ? Math.round(e / t * 100) : 0, superato: e >= soglia };
}
function examIdx() {
  const out = [];
  for (let i = 0; i < slides.length; i++) {
    if ((slides[i].blocks || []).some(b => b.quiz && b.quiz.exam)) out.push(i);
  }
  return out;
}
function paintScore() {
  SCORE_REV++;
  const M = scoreMetrics();
  const st = $('#score');
  if (st && M.t > 0) { st.hidden = false; st.textContent = '⭐ ' + M.e + '/' + M.t; }
  else if (st) st.hidden = true;
  reportProgress(buildProgress());
  // streak: si aggiorna SOLO quando la slide completa è stata corretta (esito
  // affidabile); una slide errata o incompleta azzera la serie
  const sc = _safe('streak');
  if (sc) {
    if (M.tSvolte > 0) {
      STREAK.cur = M.e === M.tSvolte ? STREAK.cur + 1 : 0;
      if (STREAK.cur > STREAK.best) { STREAK.best = STREAK.cur; saveStreak(); }
    }
    if (STREAK.cur >= 2) { sc.hidden = false; sc.textContent = '🔥 ' + STREAK.cur + ' di fila'; }
    else sc.hidden = true;
  }
  checkBadges();
}

// ------------------------------------------------------------ barra moduli
function modnavBar(curI) {
  const bar = el('div', 'modnav');
  bar.appendChild(el('span', 'mnlabel', 'Moduli'));
  MODNAV.forEach(m => {
    const b = el('button', m.i === curI ? 'on' : '', m.n + ' · ' + m.label);
    b.onclick = () => go(m.i);
    bar.appendChild(b);
  });
  return bar;
}

// ------------------------------------------------------------ ripasso segnalibri
function goRipasso() {
  RIPASSO = [...review].sort((a, b) => a - b);
  RIPASSO_POS = 0;
  go(RIPASSO[0]);
  const chip = _btn('rvw');
  if (chip) {
    chip.hidden = false;
    chip.textContent = '🎯 ripasso: ' + RIPASSO.length + ' slide';
    clearTimeout(chip._t);
    chip._t = setTimeout(() => { chip.hidden = true; }, 2600);
  }
}

// L'utente ha chiesto meno movimento? Allora niente animazioni in JS, niente
// confetti, niente re-layout per misurare. Prima questa preferenza era rispettata
// solo dal CSS: i confetti (JavaScript) partivano comunque, e il fallback
// dell'animazione di ingresso forzava un reflow di tutti i blocchi a ogni slide.
const REDUCED_MOTION = !!(window.matchMedia
  && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

// ------------------------------------------------------------ confetti
function confetti() {
  // 90 coriandoli a schermo intero, lanciati a ogni ritorno al pannello
  // finale (il pannello si ri-costruiva a ogni visita).
  if (REDUCED_MOTION || confetti._t) return;
  confetti._t = true;
  const colors = ['#ffd166', '#ff6b6b', '#3ddc84', '#4d9fff', '#b983ff', '#ff9f43'];
  for (let i = 0; i < 90; i++) {
    const c = el('div', 'confetti');
    c.style.left = (Math.random() * 100) + 'vw';
    c.style.background = colors[i % colors.length];
    c.style.animationDuration = (2.2 + Math.random() * 2.4) + 's';
    c.style.animationDelay = (Math.random() * 0.7) + 's';
    c.style.transform = 'rotate(' + Math.floor(Math.random() * 360) + 'deg)';
    document.body.appendChild(c);
    setTimeout(() => c.remove(), 6500);
  }
}

// ------------------------------------------------------------ mappa del percorso
// Le "stazioni" sono le aperture dei moduli (stesse di modnavBar): verde =
// raggiunta, lampeggiante = dove sei ora. Un tacco su una stazione porta lì.
// Le stazioni sono costruite UNA volta sola: la struttura non cambia mai,
// cambiano solo le classi .reached/.now. Prima venivano ricreate a ogni
// navigazione (~21 nodi + 8 closure per cambio slide).
let _mapBuilt = false, _mapStations = null;
function paintMap() {
  const map = _safe('map');
  if (!map) return;
  if (!_mapBuilt) {
    _mapBuilt = true;
    _mapStations = [];
    if (MODNAV.length && slides.length >= 6) {
      MODNAV.forEach(m => {
        const st = el('button', 'st');
        st.type = 'button';
        st.appendChild(el('div', 'stico', (slides[m.i] && slides[m.i].icon) || '📘'));
        // etichetta breve: la mappa sta nella barra in basso accanto ai pallini
        st.appendChild(el('div', 'stlab', 'M' + m.n));
        st.onclick = () => go(m.i);
        st.title = 'Modulo ' + m.n + ': ' + m.label;
        st.setAttribute('aria-label', st.title);
        map.appendChild(st);
        _mapStations.push({ el: st, i: m.i });
      });
      const stEnd = el('button', 'st');
      stEnd.type = 'button';
      stEnd.appendChild(el('div', 'stico', '🏁'));
      stEnd.appendChild(el('div', 'stlab', 'Fine'));
      stEnd.onclick = () => go(LAST);
      stEnd.title = 'Vai alla fine della lezione';
      stEnd.setAttribute('aria-label', 'Vai alla fine della lezione');
      map.appendChild(stEnd);
      _mapStations.push({ el: stEnd, i: LAST });
    }
    return;
  }
  if (!_mapStations || !_mapStations.length) return;
  const finito = activeIdx.length > 0 && doneCount() === activeIdx.length;
  // stazione "corrente": l'ultimo modulo gia' iniziato (non solo la sua
  // prima slide: col confronto esatto l'evidenziazione spariva per tutto il
  // resto del modulo — e con essa, su mobile, l'etichetta del modulo)
  let nowK = -1;
  for (let k = 0; k < _mapStations.length; k++) {
    if (_mapStations[k].i <= cur) nowK = k;
  }
  for (let k = 0; k < _mapStations.length; k++) {
    const s = _mapStations[k];
    s.el.classList.toggle('now', k === nowK);
    s.el.classList.toggle('reached', s.i === LAST ? (cur === LAST || finito) : (cur >= s.i));
  }
}

// ------------------------------------------------------------ badge collezionabili
// Sbloccati in base a come giochi, persistiti per lezione in localStorage.
const BADGES = [
  { id: 'primo',   ico: '🌟', nome: 'Prima risposta',  desc: 'Hai risposto alla prima attività' },
  { id: 'serie3',  ico: '🔥', nome: 'In serie',        desc: '3 risposte esatte di fila' },
  { id: 'serie5',  ico: '⚡', nome: 'Fuoco',           desc: '5 risposte esatte di fila' },
  { id: 'metà',    ico: '🌗', nome: 'A metà',          desc: 'Metà delle attività completate' },
  { id: 'tutte',   ico: '🎯', nome: 'Tutto svolto',    desc: 'Tutte le attività completate' },
  { id: 'perfetto',ico: '💎', nome: 'Perfetto',        desc: 'Tutte le attività con punteggio pieno' },
  { id: 'veloce',  ico: '⏱️', nome: 'Fulmine',         desc: 'Lezione completata in meno di 10 minuti' },
  { id: 'esploratore', ico: '🧭', nome: 'Esploratore', desc: 'Hai usato la ricerca (F)' },
  { id: 'ripasso', ico: '🔖', nome: 'Ripassatore',     desc: 'Hai segnato qualcosa da rivedere' },
  { id: 'sfida',   ico: '⚔️', nome: 'Sfida accettata', desc: 'Hai finito la Sfida lampo' }
];
const BD_KEY = DATA_KEY + '-badges';
let badges = {};
try { badges = JSON.parse(localStorage.getItem(BD_KEY) || '{}') || {}; } catch (e) {}
let badgeQueue = [];
function saveBadges() {
  try { localStorage.setItem(BD_KEY, JSON.stringify(badges)); } catch (e) {}
}
function unlockBadge(id) {
  if (badges[id] || !BADGES.some(b => b.id === id)) return;
  badges[id] = true;
  saveBadges();
  badgeQueue.push(id);
  if (badgeQueue.length === 1) showBadgeToast();
}
function showBadgeToast() {
  const b = BADGES.find(x => x.id === badgeQueue[0]);
  if (!b) { badgeQueue.shift(); if (badgeQueue.length) showBadgeToast(); return; }
  const t = el('div', 'badge-toast');
  t.appendChild(el('span', 'bicon', b.ico));
  const tx = el('div');
  tx.appendChild(el('div', 'btit', '🏅 Badge sbloccato: ' + b.nome));
  tx.appendChild(el('div', 'bdesc', b.desc));
  t.appendChild(tx);
  document.body.appendChild(t);
  setTimeout(() => { t.remove(); badgeQueue.shift(); if (badgeQueue.length) showBadgeToast(); }, 3200);
}
function badgesGrid() {
  const g = el('div', 'bdgrid');
  BADGES.forEach(b => {
    const c = el('div', 'bdcard' + (badges[b.id] ? ' got' : ''));
    c.appendChild(el('div', 'bdico', b.ico));
    c.appendChild(el('div', 'bdnome', b.nome));
    c.appendChild(el('div', 'bddesc', b.desc));
    g.appendChild(c);
  });
  return g;
}
function checkBadges() {
  const done = activeIdx.filter(i => attempted(i));
  // I badge che misuravano solo NAVIGAZIONE premiavano il click, non
  // l'apprendimento: "prima risposta" si sblocava anche sbagliando, "a metà
  // percorso" bastava aprire 5 attività, "fulmine" ricompensava la velocità
  // (cioè l'andare a caso). Ora richiedono anche CORRETTEZZA.
  if (done.length >= 1 && done.some(i => { const g = grade(i); return g.t > 0 && g.e > 0; }))
    unlockBadge('primo');
  if (STREAK.cur >= 3) unlockBadge('serie3');
  if (STREAK.cur >= 5) unlockBadge('serie5');
  if (activeIdx.length && done.length >= Math.ceil(activeIdx.length / 2)) {
    // metà percorso: almeno metà delle attività svolte, e almeno la metà giuste
    let e = 0, t = 0;
    done.forEach(i => { const g = grade(i); e += g.e; t += g.t; });
    if (t > 0 && e >= t * 0.5) unlockBadge('metà');
  }
  if (activeIdx.length && done.length === activeIdx.length) {
    unlockBadge('tutte');
    const allOk = done.every(i => { const g = grade(i); return g.t > 0 && g.e === g.t; });
    if (allOk) unlockBadge('perfetto');
    // "veloce" solo se il percorso è stato anche capito: 10 minuti con tutte
    // le risposte corrette è padronanza, 10 minuti sbagliando è fortuna
    const totS = sessMs + (document.hidden ? 0 : Date.now() - sessStart);
    if (totS < 10 * 60 * 1000 && allOk) unlockBadge('veloce');
  }
}
function badgesSummary() {
  const got = BADGES.filter(b => badges[b.id]).length;
  if (!got) return null;
  const row = el('div', 'badgerow');
  row.appendChild(el('span', 'badgelab', '🏅 Badge:'));
  BADGES.filter(b => badges[b.id]).slice(-4).forEach(b => row.appendChild(el('span', 'badge', b.ico + ' ' + b.nome)));
  const more = el('button', 'abar', 'Tutti (' + got + '/' + BADGES.length + ')');
  more.onclick = () => openBadges();
  row.appendChild(more);
  return row;
}
function openBadges() {
  const ov = el('div', 'bdov');
  ov.setAttribute('role', 'dialog');
  ov.setAttribute('aria-modal', 'true');
  ov.setAttribute('aria-label', 'I tuoi badge');
  const box = el('div', 'bdbox');
  const got = BADGES.filter(b => badges[b.id]).length;
  box.appendChild(el('h2', null, '🏅 I tuoi badge — ' + got + '/' + BADGES.length));
  box.appendChild(badgesGrid());
  const cl = el('button', 'primary', 'Chiudi');
  const prima = document.activeElement;
  const chiudi = () => {
    ov.remove();
    document.removeEventListener('keydown', suTasti, true);
    if (prima && prima.focus) prima.focus();
  };
  const suTasti = e => {
    if (e.key === 'Escape') { e.stopPropagation(); chiudi(); }
    else if (e.key === 'Tab') {
      const f = [...box.querySelectorAll('button:not([hidden])')].filter(x => !x.disabled);
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  };
  cl.onclick = chiudi;
  ov.onclick = e => { if (e.target === ov) chiudi(); };
  document.addEventListener('keydown', suTasti, true);
  box.appendChild(cl);
  ov.appendChild(box);
  document.body.appendChild(ov);
  cl.focus();
}
// Il bottone "Badge" del menu esisteva nel template ma non era collegato:
// aperto solo dal "Tutti" del riepilogo finale. Ora il menu lo apre davvero.
const _btnBadges = _btn('btnBadges');
if (_btnBadges) _btnBadges.onclick = () => openBadges();
// Esporta/importa progressione: dove il browser non conserva la memoria
// locale (anteprime allegato, webview effimere), il file scaricato e' l'unico
// modo permanente di non perdere le risposte tra una chiusura e l'altra.
const _btnProgExp = _safe('btnProgExport');
if (_btnProgExp) _btnProgExp.onclick = () => {
  const p = progPayload();
  if (!p) { chipMsg('Esporta non disponibile in questo percorso.'); return; }
  downloadFile('progressione.json', JSON.stringify(p), 'application/json');
  chipMsg('Progressione esportata: conserva il file per riprendere più tardi.');
};
const _btnProgImp = _safe('btnProgImport');
const _progFile = _safe('progFile');
if (_btnProgImp && _progFile) _btnProgImp.onclick = () => _progFile.click();
if (_progFile) _progFile.onchange = () => {
  const f = _progFile.files && _progFile.files[0];
  _progFile.value = '';
  if (!f) return;
  const lettore = new FileReader();
  lettore.onload = () => {
    try {
      const p = JSON.parse(String(lettore.result || ''));
      if (!p || p.v !== 1 || p.fp !== _progFp()
          || !Number.isInteger(p.slide) || p.slide < 0 || p.slide >= slides.length
          || !Array.isArray(p.log) || !p.results || typeof p.results !== 'object'
          || Array.isArray(p.results)) {
        chipMsg('File di progressione non valido per questa lezione.');
        return;
      }
      try {
        localStorage.setItem(DATA_KEY + '-prog', JSON.stringify(p));
      } catch (e2) {
        chipMsg('Impossibile salvare la progressione: spazio di archiviazione non disponibile.');
        return;
      }
      chipMsg('Progressione importata: ricarico la lezione…');
      setTimeout(() => location.reload(), 450);
    } catch (e) { chipMsg('Impossibile leggere il file di progressione.'); }
  };
  lettore.readAsText(f);
};

// ------------------------------------------------------------ sfida lampo
function challengeWidget() {
  const pool = [];
  slides.forEach(s => (s.blocks || []).forEach(b => {
    if (b.quiz) pool.push({ q: b.quiz.q, opts: b.quiz.opts.map(o => ({ t: o.t, ok: !!o.ok })) });
    else if (b.vf) b.vf.forEach(v => pool.push({
      q: v.t, opts: [{ t: 'Vero', ok: !!v.ok }, { t: 'Falso', ok: !v.ok }]
    }));
  }));
  if (pool.length < 3) return null;
  const items = shuffle(pool).slice(0, 5);
  const w = el('div', 'chal');
  w.appendChild(el('div', 'callout', '🎯 Sfida lampo'));
  w.appendChild(el('p', null, 'Cinque domande pescate da tutto il percorso: quante ne azzecchi al primo colpo?'));
  const body = el('div');
  w.appendChild(body);
  const state = { k: 0, score: 0, started: false, lock: false };
  function stars5(n) {
    const s = el('div', 'stars');
    for (let i = 0; i < 5; i++) s.appendChild(el('span', i < n ? '' : 'off', '⭐'));
    return s;
  }
  function draw() {
    body.innerHTML = '';
    if (!state.started) {
      const b = el('button', 'start', '▶ Inizia la sfida');
      b.onclick = () => { state.started = true; draw(); };
      body.appendChild(b);
      return;
    }
    if (state.k >= items.length) {
      const pct = state.score / items.length;
      const fin = el('div', 'finish');
      fin.appendChild(stars5(pct >= 0.9 ? 5 : pct >= 0.6 ? 4 : pct >= 0.4 ? 3 : 2));
      const res = pct >= 0.9 ? 'Strepitoso! 🎉' : pct >= 0.6 ? 'Ottimo!' : pct >= 0.4 ? 'Buono, puoi fare meglio!' : 'Riprova per migliorare! 💪';
      fin.appendChild(el('div', 'res', state.score + ' / ' + items.length + ' — ' + res));
      unlockBadge('sfida');
      const again = el('button', 'start', '🔁 Rigioca la sfida');
      again.onclick = () => { state.k = 0; state.score = 0; state.started = false; state.lock = false; draw(); };
      fin.appendChild(again);
      body.appendChild(fin);
      return;
    }
    const it = items[state.k];
    const top = el('div', 'qtop');
    top.appendChild(el('span', 'sc', '⭐ ' + state.score));
    top.appendChild(el('span', 'qnum', 'Domanda ' + (state.k + 1) + ' / ' + items.length));
    body.appendChild(top);
    body.appendChild(el('q', null, it.q));
    const btns = [];
    const order = shuffleOpts(it.opts);
    order.forEach((k, pos) => {
      const o = it.opts[k];
      const btn = el('button', 'opt');
      btn.appendChild(el('span', 'letter', String.fromCharCode(65 + pos)));
      btn.appendChild(el('span', null, o.t));
      btns[k] = btn;
      btn.onclick = () => {
        if (state.lock) return;
        state.lock = true;
        const good = !!o.ok;
        btns.forEach((b2, k2) => {
          const ok2 = it.opts[k2].ok;
          b2.classList.add(ok2 ? 'correct' : 'wrong');
          if (ok2) b2.querySelector('.letter').textContent = '✓';
        });
        btn.classList.add(good ? 'correct' : 'wrong');
        btn.querySelector('.letter').textContent = good ? '✓' : '✗';
        if (good) state.score++;
        const fb = el('div', 'fb ' + (good ? 'ok' : 'ko'));
        fb.appendChild(el('div', 'verdict', good ? '✓ Esatto!' : '✗ Era “' + it.opts.find(o2 => o2.ok).t + '”.'));
        body.appendChild(fb);
        setTimeout(() => { if (document.body.contains(body)) { state.lock = false; state.k++; draw(); } }, 1150);
      };
      body.appendChild(btn);
    });
  }
  draw();
  return w;
}

// ------------------------------------------------------------ export docente
function buildExport() {
  const doneS = activeIdx.filter(i => attempted(i));
  const M = scoreMetrics();
  const EX = examMetrics();
  const esameIdx = examIdx();
  let e = 0, t = 0;
  const perSlide = [];
  doneS.forEach(i => {
    const g = grade(i);
    e += g.e; t += g.t;
    perSlide.push({ slide: i + 1, titolo: slides[i].title || '', punti: g.e, totale: g.t });
  });
  const totMs = sessMs + (document.hidden ? 0 : Date.now() - sessStart);
  // errori più frequenti per tipo di attività: il dato didatticamente più utile
  // per il docente (su cosa sbaglia di più), prima assente dall'export
  const perTipo = {};
  LOG.forEach(r2 => {
    const k = r2.tipo || '?';
    perTipo[k] = perTipo[k] || { tipo: k, giuste: 0, sbagliate: 0 };
    if (r2.esito) perTipo[k].giuste++; else perTipo[k].sbagliate++;
  });
  const errori = Object.values(perTipo).sort((a, b) => b.sbagliate - a.sbagliate);
  return { lezione: data.titolo, studente: studentName || 'Studente',
           data: new Date().toISOString().slice(0, 10),
           attivita_svolte: M.svolte + '/' + M.totaleAtt,
           punti: M.e + '/' + M.t,
           // numero di risposte sbagliate: la classifica di classe e' la media
           // di questo e del tempo, quindi deve viaggiare con il report
           errori: LOG.filter(r2 => !r2.esito).length,
           precisione: (M.t ? Math.round(M.e / M.t * 100) : 0) + '%',
           precisione_sulle_svolte: (M.tSvolte ? Math.round(M.e / M.tSvolte * 100) : 0) + '%',
           copertura: M.copertura + '%',
           esame: EX ? { esito: EX.e + '/' + EX.t, pct: EX.pct + '%',
                         soglia: EX.soglia + '/' + EX.t,
                         superato: EX.superato, domande: EX.svolte + '/' + EX.totale } : null,
           esame_ripreso: esameIdx.some(i => { const b2 = (slides[i].blocks || [])
             .find(b3 => b3.quiz && b3.quiz.exam); return b2 && b2.quiz.ripresa; }),
           esame_ripete: esameIdx.some(i => { const b2 = (slides[i].blocks || [])
             .find(b3 => b3.quiz && b3.quiz.exam); return b2 && b2.quiz.duplicata; }),
           // segnalibri "da rivedere": non saputi dal docente, che è il vuoto
           // più grande dell'export
           segnalibri: [...review].map(i => ({ slide: i + 1,
             titolo: (slides[i] && slides[i].title) || '' })),
           errori_per_tipo: errori,
           streak_record: STREAK.best,
           // tempo reale: il minimo a 1 minuto gonfiava la classifica
           // (3 secondi e 2 minuti risultavano identici)
           tempo_min: Math.round(totMs / 60000 * 10) / 10,
           slide_corrente: cur + 1,
           per_slide: perSlide.map(p2 => {
             const ms = slideTimes[p2.slide - 1];
             return Object.assign(p2, { tempo_s: ms ? Math.round(ms / 1000) : 0 });
           }),
           risposte: LOG };
}
// Riepilogo compatto dei progressi, disponibile per adattatori esterni.
function buildProgress() {
  const M = scoreMetrics();
  const totMs = sessMs + (document.hidden ? 0 : Date.now() - sessStart);
  return { done: M.svolte, total: M.totaleAtt, punti: M.e, totale: M.t,
           pct: M.pct, pct_svolte: M.pctSvolte, copertura: M.copertura,
           esame: examMetrics(),
           completata: M.completo,
           // errori: la classifica di classe e' la MEDIA degli errori e del
           // tempo, quindi servono entrambi. Sono le risposte sbagliate registrate
           // (come in errori_per_tipo), non i punti persi: conta lo sbaglio, non
           // quanto valeva la domanda.
           errori: LOG.filter(r2 => !r2.esito).length,
           slide: cur + 1, di: slides.length,
           studente: studentName || 'Studente',
           tempo_s: Math.round(totMs / 1000) };
}
function downloadFile(name, content, mime) {
  const b = new Blob([content], { type: mime });
  const u = URL.createObjectURL(b);
  const a = document.createElement('a');
  a.href = u; a.download = name;
  // iOS Safari: senza target il blob viene aperto NELLA stessa scheda (la
  // lezione sparisce e sembra un errore); in una scheda nuova il file si
  // apre/scarica e la lezione resta dov'era.
  a.target = '_blank'; a.rel = 'noopener';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => { try { URL.revokeObjectURL(u); } catch (e) {} }, 4000);
}
function perSlideCsv(R) {
  // stesse celle sanificate dell'export risposte (csvCell): nome studente e
  // titolo slide sono testo libero e finiscono nella stessa cartella CSV
  return R.per_slide.map(p2 => [csvCell(R.studente), csvCell(p2.slide + ' (' + p2.titolo + ')'), csvCell('punti'),
    p2.totale ? Math.round(p2.punti / p2.totale * 100) : 0, p2.tempo_s || 0].join(';'));
}
function exportReport(kind) {
  const R = buildExport();
  if (kind === 'csv') {
    const csv = ['"studente";"slide";"tipo";"esito";"tempo_s"'].concat(
      R.risposte.map(r2 => [csvCell(r2.studente), csvCell(r2.slide), csvCell(r2.tipo),
                           r2.esito ? '1' : '0', csvCell(r2.tempo)].join(';')))
      .concat(perSlideCsv(R)).join('\n');
    downloadFile('report-' + R.studente.replace(/[^\w]+/g, '_') + '.csv', '﻿' + csv, 'text/csv;charset=utf-8');
  } else if (kind === 'json') {
    downloadFile('report-' + R.studente.replace(/[^\w]+/g, '_') + '.json',
      JSON.stringify(R, null, 2), 'application/json');
  } else if (kind === 'stampa') {
    const rows = R.per_slide.map(p2 => '<tr><td>' + escHtml(p2.slide) + '</td><td>'
      + escHtml(p2.titolo) + '</td><td>' + escHtml(p2.punti) + '/' + escHtml(p2.totale)
      + '</td></tr>').join('');
    const w = window.open('', '_blank');
    if (!w) { chipMsg('Il browser ha bloccato la finestra di stampa: consenti i popup per questa pagina.'); return; }
    try {
    w.document.write('<!DOCTYPE html><html lang="it"><head><meta charset="utf-8">'
      + '<meta name="viewport" content="width=device-width, initial-scale=1">'
      + '<title>Report - ' + escHtml(R.studente) + '</title><style>'
      + 'body{font-family:"Segoe UI",system-ui,sans-serif;padding:28px;color:#0e1726}'
      + 'h1{font-family:Georgia,serif;font-size:24px;margin:0 0 12px;padding-bottom:8px;border-bottom:2px solid #2b50e0}'
      + 'table{border-collapse:collapse;width:100%;margin-top:12px}'
      + 'td,th{border:1px solid #bcc8da;padding:7px 10px;font-size:13px;text-align:left}'
      + 'th{background:#e4eaf5;color:#0e1726;border-bottom:2px solid #2b50e0}'
      + 'tbody tr:nth-child(even){background:#f5f7fc}'
      + '.noprint button{background:#2b50e0;color:#fff;border:none;border-radius:10px;padding:10px 18px;font-size:14px;font-weight:700;cursor:pointer;box-shadow:none}'
      + '@media print{.noprint{display:none}}'
      + '</style></head><body>'
      + '<h1>Report lezione - ' + escHtml(R.lezione) + '</h1>'
      + '<p><b>Studente:</b> ' + escHtml(R.studente) + ' - <b>Data:</b> ' + escHtml(R.data)
      + ' - <b>Tempo:</b> ' + escHtml(R.tempo_min) + ' min</p>'
      + '<p><b>Attività svolte:</b> ' + escHtml(R.attivita_svolte) + ' - <b>Punti:</b> ' + escHtml(R.punti)
      + ' - <b>Errori:</b> ' + escHtml(R.errori)
      + ' - <b>Precisione:</b> ' + escHtml(R.precisione) + '</p>'
      + '<table><tr><th>Slide</th><th>Titolo</th><th>Punti</th></tr>' + rows + '</table>'
      + '<p class="noprint"><button onclick="window.print()">Stampa / Salva come PDF</button></p>'
      + '<script>setTimeout(() => window.print(), 350)<\/script></body></html>');
    w.document.close();
    } catch (e) { chipMsg('Impossibile aprire la stampa in questo browser.'); }
  }
}

// ------------------------------------------------------------ pannello finale
// Il pannello veniva ricostruito da zero a ogni visita all'ultima slide
// (~100 nodi, ricomputazione di tutti i punteggi). Viene riusato finche' i
// dati non cambiano: si invalida a ogni variazione di risultato.
let _finishCache = null, _finishKey = '';
// SCORE_REV aumenta a ogni ricalcolo del punteggio: la sola lunghezza di
// `results` non basta, perché un risultato può cambiare da errato a giusto
// senza che se ne aggiunga uno nuovo.
let SCORE_REV = 0;
function finishPanel() {
  const key = SCORE_REV + '|' + slides.length;
  if (_finishCache && _finishKey === key) return _finishCache;
  _finishKey = key;
  _finishCache = buildFinishPanel();
  return _finishCache;
}
function studyPlan() {
  const box = el('section', 'studyplan');
  box.id = 'studyplan';
  box.appendChild(el('div', 'callout', '🧭 Piano di studio'));
  const steps = [];
  const mancanti = activeIdx.filter(i => !attempted(i));
  if (mancanti.length) {
    steps.push({
      testo: 'Completa le ' + mancanti.length + ' attività ancora da svolgere per sbloccare medaglia e stelle.',
      label: '▶ Vai alla prima mancante',
      run: () => go(mancanti[0])
    });
  }
  if (review.size > 0) {
    steps.push({
      testo: 'Rivedi le ' + review.size + ' slide segnalate o sbagliate: il ripasso le riunisce in un percorso.',
      label: '🎯 Ripassa ora',
      run: () => goRipasso()
    });
  }
  const nNote = Object.keys(NOTES).filter(k => NOTES[k] && NOTES[k].trim()).length;
  if (nNote > 0) {
    steps.push({
      testo: 'Hai appunti su ' + nNote + ' slide: puoi scaricarli in Markdown.',
      label: '⬇ Scarica appunti',
      run: () => _scaricaAppunti()
    });
  }
  if (!steps.length) {
    steps.push({ testo: 'Percorso completo e nessuna slide da rivedere: rileggi gli appunti o prova la sfida lampo.', label: null });
  }
  const ol = el('ol', 'studyplan-list');
  steps.forEach(st => {
    const li = el('li');
    li.appendChild(el('span', null, st.testo));
    if (st.label) {
      const b = el('button', null, st.label);
      b.onclick = st.run;
      li.appendChild(b);
    }
    ol.appendChild(li);
  });
  box.appendChild(ol);
  return box;
}
function buildFinishPanel() {
  const wrap = el('div', 'fin');
  const chal = challengeWidget();
  if (chal) wrap.appendChild(chal);
  // metriche oneste: il denominatore è sempre il totale delle attività, e la
  // copertura è mostrata SEPARATAMENTE. Prima, saltare un'attività la escludeva
  // dal denominatore: 3 risposte giuste su 3 svolte (e 7 ignorate) davano 100%
  // di precisione, medaglia d'oro e 5 stelle.
  const M = scoreMetrics();
  const EX = examMetrics();
  const done = M.svolte, e = M.e, t = M.t, pct = M.pct;
  wrap.appendChild(el('div', 'callout', '🏁 Risultati del percorso'));
  if (activeIdx.length === 0) {
    wrap.appendChild(el('p', null, 'Questa lezione non ha attività interattive: navigala pure con Avanti.'));
    return wrap;
  }
  const row = el('div', 'sumrow');
  const c1 = el('div', 'sumcard');
  c1.appendChild(el('div', 'big', e + ' / ' + t));
  c1.appendChild(el('div', 'lab', 'punti conquistati'));
  const c2 = el('div', 'sumcard');
  c2.appendChild(el('div', 'big', pct + '%'));
  c2.appendChild(el('div', 'lab', 'precisione sul totale'));
  const c3 = el('div', 'sumcard');
  c3.appendChild(el('div', 'big', done + ' / ' + M.totaleAtt));
  c3.appendChild(el('div', 'lab', 'attività svolte'));
  row.appendChild(c1); row.appendChild(c2); row.appendChild(c3);
  // esame finale: esito e soglia calcolati davvero
  if (EX) {
    const cx = el('div', 'sumcard ' + (EX.superato ? 'ok' : 'ko'));
    cx.appendChild(el('div', 'big', EX.e + ' / ' + EX.t));
    cx.appendChild(el('div', 'lab', 'esame (soglia ' + EX.soglia + ')'));
    row.appendChild(cx);
  }
  // serie record personale (streak) accanto alle altre statistiche
  if (STREAK.best >= 2) {
    const c4 = el('div', 'sumcard');
    c4.appendChild(el('div', 'big', '🔥 ' + STREAK.best));
    c4.appendChild(el('div', 'lab', 'record di fila'));
    row.appendChild(c4);
  }
  wrap.appendChild(row);
  // medaglia e stelle solo se il percorso è stato davvero svolto tutto:
  // altrimenti premiano chi ha risposto a meno domande
  const completo = M.completo;
  const medal = el('div', 'medal',
    !completo ? '📖' : pct >= 90 ? '🥇' : pct >= 70 ? '🥈' : pct >= 50 ? '🥉' : '💪');
  wrap.appendChild(medal);
  const s = el('div', 'stars');
  const filled = !completo ? 0 : pct >= 90 ? 5 : pct >= 70 ? 4 : pct >= 50 ? 3 : 2;
  for (let i = 0; i < 5; i++) s.appendChild(el('span', i < filled ? '' : 'off', '⭐'));
  wrap.appendChild(s);
  const bsum = badgesSummary();
  if (bsum) wrap.appendChild(bsum);
  wrap.appendChild(el('p', null,
    !completo
      ? 'Hai svolto ' + done + ' attività su ' + M.totaleAtt + ' (' + M.copertura + '% del percorso). '
        + 'Le stelle e la medaglia si sbloccano svolgendole tutte: tornare indietro e '
        + 'completare le mancanti aumenta il punteggio.'
      : (pct >= 90 ? 'Percorso completo e ottimo: padroni del tema! 🎉'
                   : 'Percorso completo: hai svolto tutte le attività. '
                     + 'Rileggi i moduli e riprova per un punteggio migliore.')));
  // Piano di studio: prossimi passi concreti dai dati reali dello studente
  wrap.appendChild(studyPlan());
  const acts = el('div', 'actrow');
  const again = el('button', 'primary', '🔄 Rigioca il percorso');
  if (again) again.onclick = () => { if (lessonMode === 'exam') return; results = {}; celebrated = false; const sc = _btn('score'); if (sc) sc.hidden = true; go(0); };
  const back = el('button', null, '⬅ Torna all\'inizio');
  back.onclick = () => go(0);
  acts.appendChild(again); acts.appendChild(back);
  // export risultati per il docente + ripasso dei segnalibri
  if (done > 0) {
    const exp = el('div', 'exprow');
    exp.appendChild(el('span', 'explab', '📄 Report per il docente (' + (studentName || 'nome non impostato — tasto U') + '):'));
    const bCsv = el('button', null, '⬇ CSV'); bCsv.onclick = () => exportReport('csv');
    const bJs = el('button', null, '⬇ JSON'); bJs.onclick = () => exportReport('json');
    const bPr = el('button', null, '🖨 Stampa'); bPr.onclick = () => exportReport('stampa');
    exp.appendChild(bCsv); exp.appendChild(bJs); exp.appendChild(bPr);
    wrap.appendChild(exp);
  }
  if (review.size > 0) {
    const rip = el('button', null, '🎯 Ripassa le slide segnalate (' + review.size + ')');
    rip.onclick = () => goRipasso();
    acts.appendChild(rip);
  }
  // nome studente sempre visibile/modificabile nel pannello finale
  const nmrow = el('div', 'namerow');
  nmrow.appendChild(el('span', null, 'Studente:'));
  const nmIn = el('input');
  nmIn.type = 'text'; nmIn.value = studentName; nmIn.placeholder = 'il tuo nome';
  nmIn.maxLength = 40;
  nmIn.oninput = () => {
    studentName = nmIn.value.trim();
    try { localStorage.setItem(DATA_KEY + '-nome', studentName); } catch (e) {}
  };
  nmrow.appendChild(nmIn);
  wrap.appendChild(nmrow);
  wrap.appendChild(acts);
  // i coriandoli si scattano a percorso COMPLETO e con un punteggio
  // decente: prima bastava aver aperto tutte le slide, quindi uno studente
  // con 2 risposte giuste su 11 riceveva lo stesso spettacolo di chi ha
  // capito tutto
  if (done >= activeIdx.length && pct >= 50 && !celebrated) {
    celebrated = true;
    setTimeout(confetti, 350);
  }
  return wrap;
}
$('#prog').textContent = '1 / ' + slides.length;
const ttlEl = _safe('ttl');
if (ttlEl) ttlEl.textContent = data.titolo;
// nome studente per il report: piccolo pannello INLINE (mai prompt():
// un dialogo modale blocca il rendering in headless e disturba lo studente)
function askName() {
  const box = _btn('nmbox');
  if (!box || studentName) return;
  try {
    if (localStorage.getItem(DATA_KEY + '-nome-chiesto')) return;
    localStorage.setItem(DATA_KEY + '-nome-chiesto', '1');
  } catch (e) {}
  box.hidden = false;
  const inp = _btn('nminput');
  if (inp) inp.focus();
}
function saveName() {
  const inp = _btn('nminput');
  const box = _btn('nmbox');
  if (inp) {
    studentName = (inp.value || '').trim().slice(0, 40);
    try { localStorage.setItem(DATA_KEY + '-nome', studentName); } catch (e) {}
  }
  if (box) box.hidden = true;
}
const _nmOk = _safe('nmok');
if (_nmOk) _nmOk.onclick = saveName;
const _nmInput = _safe('nminput');
if (_nmInput) _nmInput.addEventListener('keydown', e => {
  if (e.key === 'Enter') { e.preventDefault(); saveName(); }
  e.stopPropagation();
});

// ------------------------------------------------------------ menu compila (unica istanza)
const cmpMenu = el('div', 'cmpmenu');
document.body.appendChild(cmpMenu);
let openBlank = null;
function closeCmp() { cmpMenu.classList.remove('open'); openBlank = null; }
document.addEventListener('click', e => {
  if (cmpMenu.classList.contains('open') && !cmpMenu.contains(e.target) && e.target !== openBlank) closeCmp();
});

// ------------------------------------------------------------ render slide
function render(i) {
  const s = slides[i];
  const box = $('#slide');
  box.innerHTML = '';
  // copertina: la prima slide e' la «copertina» della lezione (titolo grande,
  // centrato — vedi #slide.cover nel CSS), come la prima pagina di un libro.
  box.classList.toggle('cover', i === 0);
  // sulle pagine attivita' lo sfondo aurora si attenua: il palco e' del quiz
  document.body.classList.toggle('actstage', activeIdx.includes(i));
  // numero fantasma in controluce (solo desktop, vedi .slidenum nel CSS):
  // orienta senza rubare spazio al testo.
  const num = el('div', 'slidenum');
  num.setAttribute('aria-hidden', 'true');
  num.textContent = String(i + 1).padStart(2, '0') + '/' + String(slides.length).padStart(2, '0');
  box.appendChild(num);
  // numero fantasma del modulo corrente, in controluce (vedi .modghost):
  // MODNAV conosce la prima slide di ogni modulo, basta l'ultima gia' vista.
  const _mn = MODNAV.filter(m => m.i <= i).pop();
  if (_mn) {
    const ghost = el('div', 'modghost', String(_mn.n).padStart(2, '0'));
    ghost.setAttribute('aria-hidden', 'true');
    box.appendChild(ghost);
  }
  closeCmp();
  try { window.__attivo = null; } catch (e) {}
  // riavvia l'animazione d'ingresso nella direzione di navigazione.
  // Con prefers-reduced-motion non c'e' nulla da animare: evitiamo il reflow
  // forzato (void offsetWidth) a ogni cambio slide.
  if (REDUCED_MOTION) {
    box.style.animation = 'none';
  } else {
    box.style.animation = 'none';
    void box.offsetWidth;
    box.style.animation = '';
    box.style.animationName = animDir === 'fwd' ? 'slideInF' : animDir === 'bwd' ? 'slideInB' : 'slideIn';
    box.style.animationDuration = '.45s';
    box.style.animationTimingFunction = 'cubic-bezier(.2, .7, .3, 1)';
  }
  if (s.icon) box.appendChild(el('div', 'icon', s.icon));
  if (s.banner) box.appendChild(el('div', 'banner', s.banner));
  // bidx = indice del blocco nella slide: serve a dare a ogni attività un
  // proprio ordine stabile fra le visite (vedi stableOrder).
  // I blocchi senza tipo riconosciuto restituiscono null: vanno scartati qui,
  // altrimenti `b.style` su un nodo non-Elemento fa eccezione.
  const blocks = (s.blocks || [])
    .map((b, bi) => renderBlock(b, i, bi))
    .filter(Boolean);
  blocks.forEach((b, k) => {
    // l'animazione di ingresso si applica solo se l'utente non ha chiesto
    // riduzione del movimento: sotto prefers-reduced-motion ogni blocco leggeva
    // offsetHeight (nel CSS `animation: none` faceva fallire l'animazione e il
    // fallback forzava un reflow di tutti i blocchi a ogni cambio slide)
    if (!REDUCED_MOTION) b.style.animationDelay = (k * 75) + 'ms';
    box.appendChild(b);
  });
  // i feedback delle attivita' (verdetti, messaggi) sono regioni live: senza
  // aria-live chi usa lo screen reader non sente mai l'esito della risposta
  box.querySelectorAll('.fb, .vffb, .seqmsg, .cmpmsg, .clmsg, .wbkmsg, .erra .msg, .match .msg')
    .forEach(n => n.setAttribute('aria-live', 'polite'));
  if (MODNAV.some(m => m.i === i)) {
    const nav = modnavBar(i);
    if (!REDUCED_MOTION) nav.style.animation = 'rise .4s both';
    box.insertBefore(nav, box.firstChild);
  }
  // La narrazione resta come testo da leggere sotto il contenuto della slide.
  if (s.narration) {
    const nar = el('div', 'narrazione');
    nar.appendChild(el('span', 'narlab', 'Spiegazione'));
    nar.appendChild(el('p', null, s.narration));
    box.appendChild(nar);
  }
  // Un guasto nel pannello risultati non deve bloccare la navigazione:
  // pulsanti e contatore si aggiornano DOPO questo punto, quindi una
  // eccezione qui lascerebbe Avanti/Fine morti sulla penultima slide.
  if (i === LAST) { try { box.appendChild(finishPanel()); } catch (e) {} }
  // annuncia SOLO il titolo della slide al lettore di schermo
  const ann = _safe('slideAnnounce');
  if (ann) ann.textContent = (s.title || ('Slide ' + (i + 1))) + ' — '
    + (i + 1) + ' di ' + slides.length;
  const bPrev = _btn('btnPrev'), bNext = _btn('btnNext');
  if (bPrev) bPrev.disabled = i === 0;
  if (bNext) {
    bNext.textContent = i === LAST ? '🏁 Vedi risultati' : 'Avanti →';
    bNext.disabled = false;
  }
  if (lessonMode === 'exam' && examOrder.length && i !== LAST) {
    const ep = examOrder.indexOf(i);
    if (ep >= 0) examPos = ep;
  }
  const prog = _btn('prog');
  if (prog) prog.textContent = (i + 1) + ' / ' + slides.length;
  document.title = (i + 1) + '/' + slides.length + ' · ' + (s.title || data.titolo || 'Lezione');
  const pf = _btn('pfill');
  if (pf) pf.style.transform = 'scaleX(' + ((i + 1) / slides.length) + ')';
  const pb = _btn('pbar');
  if (pb) pb.setAttribute('aria-valuenow', String(Math.round((i + 1) / slides.length * 100)));
  paintDots();
  savePos();
}

function renderBlock(b, idx, bidx) {
  if (b.callout) return el('div', 'callout', b.callout);
  if (b.h1) return el('h1', null, b.h1);
  if (b.h2) return el('h2', null, b.h2);
  if (b.p) return el('p', null, b.p);
  if (b.quote) {
    const w = document.createElement('div');
    w.appendChild(el('blockquote', null, b.quote));
    if (b.attr) w.appendChild(el('div', 'attr', '— ' + b.attr));
    return w;
  }
  if (b.img) {
    // foto del materiale caricata dal docente: solo data-URI (niente URL
    // esterni traccianti in lezione), didascalia come testo, mai HTML
    const src = (b.img && b.img.src) || '';
    if (!/^data:image\//i.test(src)) return null;
    const fig = el('figure', 'fig');
    const im = document.createElement('img');
    im.src = src;
    im.alt = b.img.cap || '';
    im.loading = 'lazy';
    im.decoding = 'async';
    fig.appendChild(im);
    if (b.img.cap) fig.appendChild(el('figcaption', null, b.img.cap));
    return fig;
  }
  if (b.list) {
    const ul = el('ul');
    b.list.forEach(it => ul.appendChild(el('li', null, it)));
    return ul;
  }
  if (b.quiz) return blockQuiz(b.quiz, idx, bidx);
  if (b.scenario) return blockScenario(b.scenario, idx, bidx);
  if (b.vf) return blockVf(b.vf, idx);
  if (b.seq) return blockSeq(b.seq, idx, bidx);
  if (b.compila) return blockCompila(b.compila, idx);
  if (b.workbook) return blockWorkbook(b.workbook, idx);
  if (b.errore) return blockErrore(b.errore, idx, bidx);
  if (b.match) return blockMatch(b.match, idx, bidx);
  if (b.flashcards) return blockFlashcards(b.flashcards, idx);
  if (b.classifica) return blockClassify(b.classifica, idx);
  if (b.multi) return blockMulti(b.multi, idx, bidx);
  if (b.intruso) return blockIntruso(b.intruso, idx, bidx);
  if (b.invertita) return blockInvertita(b.invertita, idx, bidx);
  if (b.sondaggio) return blockSondaggio(b.sondaggio, idx, bidx);
  // tipo di blocco sconosciuto (o vuoto): niente da mostrare.
  // Restituiva un TextNode vuoto, che in render() finiva in
  // `b.style.animationDelay` -> TypeError e slide BLANKCA.
  return null;
}

// Scaffold progressivo: l'aiuto cresce con gli errori invece di comparire
// tutto subito (o mai, com'era: esisteva solo in 1 attività su 11).
function scaffolding(nErrori) {
  const w = el('div', 'adapt');
  const msg = nErrori <= 1
    ? '💡 Quale parola della domanda ti ha tratto in inganno? Rileggila e prova di nuovo.'
    : '💡 Quale concetto chiede esattamente la domanda? Torna al modulo e trova quel passaggio.';
  w.appendChild(el('span', null, msg));
  return w;
}

function answerFeedback(good, okTxt, koTxt, fbTxt) {
  const f = el('div', 'fb ' + (good ? 'ok' : 'ko'));
  f.appendChild(el('div', 'verdict', good ? ('✓ ' + (okTxt || 'Esatto!')) : ('✗ ' + (koTxt || 'Non è corretto.'))));
  if (fbTxt) f.appendChild(el('div', 'item', fbTxt));
  return f;
}

function blockQuiz(q, idx, bidx) {
  const w = el('div', 'quiz');
  w.appendChild(el('q', null, q.q));
  // Il dataset conserva l'indice REALE in `q.opts`, quindi la valutazione
  // guarda l'opzione originaria, non la posizione mostrata.
  const shown = q.opts;
  // Ordine casuale coerente: la lettera segue la posizione mostrata e il
  // dataset conserva l'indice reale per valutare correttamente la risposta.
  // L'ordine è memorizzato per (slide, blocco): resta identico fra Indietro e
  // Avanti, così lo studente risponde al contenuto e non alla posizione.
  const order = stableOrder(idx, bidx, 'quiz', shown.length,
                            () => shuffleOpts(shown));
  order.forEach((k, pos) => {
    const o = shown[k];
    const btn = el('button', 'opt');
    btn.appendChild(el('span', 'letter', String.fromCharCode(65 + pos)));
    btn.appendChild(el('span', null, o.t));
    btn.dataset.k = k;
    w.appendChild(btn);
  });
  const fb = el('div', 'fb');
  w.appendChild(fb);
  // indice della risposta corretta fra le opzioni mostrate
  const giIdx = shown.findIndex(o => o && o.ok);
  const reveal = (btn) => {
    const k = +btn.dataset.k;
    const opt = shown[k];              // indice relativo a `shown`, non a q.opts
    const good = !!opt.ok;
    w.classList.add('revealed');
    w.querySelectorAll('.opt').forEach(b2 => b2.classList.remove('correct', 'wrong'));
    btn.classList.add(good ? 'correct' : 'wrong');
    btn.querySelector('.letter').textContent = good ? '✓' : '✗';
    if (!good) {
      const g = [...w.querySelectorAll('.opt')].find(x => +x.dataset.k === giIdx);
      if (g) { g.classList.add('correct'); g.querySelector('.letter').textContent = '✓'; }
    }
    fb.innerHTML = '';
    fb.appendChild(answerFeedback(good, q.ok, q.ko, opt.fb || ''));
    if (!good) {
      // LA RISPOSTA GIUSTA CON LA SUA MOTIVAZIONE. Prima si mostrava solo
      // il feedback dell'opzione sbagliata scelta: lo studente sapeva perché
      // la sua era errata, ma non perché quella giusta è giusta — che è
      // l'informazione che trasforma una risposta corretta in apprendimento.
      const fbOk = el('div', 'fb ok giusto');
      fbOk.appendChild(el('div', 'verdict', '✓ La risposta giusta: ' + shown[giIdx].t));
      if (shown[giIdx].fb) fbOk.appendChild(el('div', 'item', shown[giIdx].fb));
      fb.appendChild(fbOk);
      // scaffolding progressivo: l'aiuto cresce con gli errori
      fb.appendChild(scaffolding(1));
      // il pulsante torna al MODULO di questo quiz, non alla slide
      // precedente (dall'esame finale portava al glossario)
      const ad = el('div', 'adapt', '💡 Vuoi rivedere il passaggio? Torna al modulo, rileggi e poi riprova.');
      const back = el('button', 'abar', '← Rileggi il modulo');
      const dest = (typeof q.modulo_slide === 'number' && q.modulo_slide >= 0)
        ? q.modulo_slide : Math.max(0, idx - 1);
      back.onclick = (e) => { e.stopPropagation(); go(dest); };
      ad.appendChild(back);
      w.appendChild(ad);
    }
    results[idx] = results[idx] || {};
    results[idx].quiz = good;
    results[idx].quizK = k;
    paintDots();
  };
  w.querySelectorAll('.opt').forEach(btn => {
    btn.onclick = () => {
      if (w.classList.contains('revealed')) return;
      reveal(btn);
    };
  });
  // Ripresa: se la risposta era gia' stata data, ridisegna lo stato finale.
  // Senza, il quiz si ripresentava intatto e sembrava "non salvato" pur con
  // punteggio e registro gia' ripristinati.
  try {
    const rq = results[idx];
    if (rq && rq.quiz !== undefined) {
      const btns = [...w.querySelectorAll('.opt')];
      let cb = btns.find(x => +x.dataset.k === rq.quizK);
      if (!cb && rq.quiz) cb = btns.find(x => +x.dataset.k === giIdx);
      if (cb) reveal(cb);
      else w.classList.add('revealed');
    }
  } catch (e) {}
  return w;
}

function blockMulti(s, idx, bidx) {
  const w = el('div', 'quiz multi');
  w.appendChild(el('q', null, s.q));
  w.appendChild(el('p', 'multi-hint', 'Più di una risposta è corretta: selezionale tutte, poi controlla.'));
  const shown = s.opts || [];
  const order = stableOrder(idx, bidx, 'multi', shown.length,
                            () => shuffle(shown.map((_, k) => k)));
  const scelti = new Set();
  order.forEach((k, pos) => {
    const o = shown[k];
    const btn = el('button', 'opt');
    btn.type = 'button';
    btn.setAttribute('aria-pressed', 'false');
    btn.appendChild(el('span', 'letter', String.fromCharCode(65 + pos)));
    btn.appendChild(el('span', null, o.t));
    btn.dataset.k = k;
    btn.onclick = () => {
      if (w.classList.contains('revealed')) return;
      if (scelti.has(k)) scelti.delete(k); else scelti.add(k);
      btn.classList.toggle('selected', scelti.has(k));
      btn.setAttribute('aria-pressed', scelti.has(k) ? 'true' : 'false');
    };
    w.appendChild(btn);
  });
  const check = el('button', 'abar multi-check', 'Controlla');
  w.appendChild(check);
  const fb = el('div', 'fb');
  w.appendChild(fb);
  const reveal = () => {
    if (w.classList.contains('revealed')) return;
    w.classList.add('revealed');
    check.hidden = true;
    const good = shown.length > 0
      && shown.every((o, k) => (!!o.ok) === scelti.has(k));
    w.querySelectorAll('.opt').forEach(btn => {
      const k = +btn.dataset.k;
      const o = shown[k];
      const sel = scelti.has(k);
      btn.classList.remove('selected');
      if (o.ok) {
        btn.classList.add('correct');
        btn.querySelector('.letter').textContent = '✓';
      } else if (sel) {
        btn.classList.add('wrong');
        btn.querySelector('.letter').textContent = '✗';
      }
    });
    fb.innerHTML = '';
    const extra = shown.filter((o, k) => ((!!o.ok) !== scelti.has(k)) && o.fb)
      .map(o => o.fb).join(' ');
    fb.appendChild(answerFeedback(good, s.ok, s.ko, extra));
    if (!good) {
      const giuste = shown.filter(o => o.ok).map(o => o.t).join(' · ');
      fb.appendChild(el('div', 'fb ok giusto', '✓ Risposte corrette: ' + giuste));
    }
    results[idx] = results[idx] || {};
    results[idx].multi = good;
    results[idx].multiSel = [...scelti];
    paintDots();
  };
  check.onclick = reveal;
  try {
    const rm = results[idx];
    if (rm && rm.multi !== undefined) {
      (rm.multiSel || []).forEach(k => scelti.add(+k));
      w.querySelectorAll('.opt').forEach(btn => {
        const on = scelti.has(+btn.dataset.k);
        btn.classList.toggle('selected', on);
        btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      reveal();
    }
  } catch (e) {}
  return w;
}

function blockIntruso(s, idx, bidx) {
  const w = el('div', 'quiz intruso');
  w.appendChild(el('q', null, s.instr));
  const items = s.items || [];
  const order = stableOrder(idx, bidx, 'intruso', items.length,
                            () => shuffle(items.map((_, k) => k)));
  order.forEach((k, pos) => {
    const btn = el('button', 'opt');
    btn.type = 'button';
    btn.appendChild(el('span', 'letter', String.fromCharCode(65 + pos)));
    btn.appendChild(el('span', null, items[k]));
    btn.dataset.k = k;
    w.appendChild(btn);
  });
  const fb = el('div', 'fb');
  w.appendChild(fb);
  const reveal = (btn) => {
    const k = +btn.dataset.k;
    const good = k === s.ok;
    w.classList.add('revealed');
    w.querySelectorAll('.opt').forEach(b2 => b2.classList.remove('correct', 'wrong'));
    btn.classList.add(good ? 'correct' : 'wrong');
    btn.querySelector('.letter').textContent = good ? '✓' : '✗';
    if (!good) {
      const g = [...w.querySelectorAll('.opt')].find(x => +x.dataset.k === s.ok);
      if (g) { g.classList.add('correct'); g.querySelector('.letter').textContent = '✓'; }
    }
    fb.innerHTML = '';
    fb.appendChild(answerFeedback(good, "Esatto: è l'intruso!", 'Non è lui.', s.fb || ''));
    results[idx] = results[idx] || {};
    results[idx].intruso = good;
    results[idx].intrusoK = k;
    paintDots();
  };
  w.querySelectorAll('.opt').forEach(btn => {
    btn.onclick = () => {
      if (w.classList.contains('revealed')) return;
      reveal(btn);
    };
  });
  try {
    const ri = results[idx];
    if (ri && ri.intruso !== undefined) {
      const btns = [...w.querySelectorAll('.opt')];
      const cb = btns.find(x => +x.dataset.k === ri.intrusoK);
      if (cb) reveal(cb);
      else w.classList.add('revealed');
    }
  } catch (e) {}
  return w;
}

function blockInvertita(s, idx, bidx) {
  const w = el('div', 'quiz invertita');
  w.appendChild(el('q', null, s.instr || 'Quale domanda corrisponde a questa risposta?'));
  w.appendChild(el('blockquote', 'inv-risp', s.risposta || ''));
  const shown = s.opts || [];
  const order = stableOrder(idx, bidx, 'invertita', shown.length,
                            () => shuffleOpts(shown));
  order.forEach((k, pos) => {
    const o = shown[k];
    const btn = el('button', 'opt');
    btn.type = 'button';
    btn.appendChild(el('span', 'letter', String.fromCharCode(65 + pos)));
    btn.appendChild(el('span', null, o.t));
    btn.dataset.k = k;
    w.appendChild(btn);
  });
  const fb = el('div', 'fb');
  w.appendChild(fb);
  const giIdx = shown.findIndex(o => o && o.ok);
  const reveal = (btn) => {
    const k = +btn.dataset.k;
    const opt = shown[k];
    const good = !!opt.ok;
    w.classList.add('revealed');
    w.querySelectorAll('.opt').forEach(b2 => b2.classList.remove('correct', 'wrong'));
    btn.classList.add(good ? 'correct' : 'wrong');
    btn.querySelector('.letter').textContent = good ? '✓' : '✗';
    if (!good && giIdx >= 0) {
      const g = [...w.querySelectorAll('.opt')].find(x => +x.dataset.k === giIdx);
      if (g) { g.classList.add('correct'); g.querySelector('.letter').textContent = '✓'; }
    }
    fb.innerHTML = '';
    fb.appendChild(answerFeedback(good, s.ok, s.ko, opt.fb || ''));
    if (!good && giIdx >= 0) {
      const fbOk = el('div', 'fb ok giusto');
      fbOk.appendChild(el('div', 'verdict', '✓ La domanda giusta: ' + shown[giIdx].t));
      if (shown[giIdx].fb) fbOk.appendChild(el('div', 'item', shown[giIdx].fb));
      fb.appendChild(fbOk);
    }
    results[idx] = results[idx] || {};
    results[idx].invertita = good;
    results[idx].invertitaK = k;
    paintDots();
  };
  w.querySelectorAll('.opt').forEach(btn => {
    btn.onclick = () => {
      if (w.classList.contains('revealed')) return;
      reveal(btn);
    };
  });
  try {
    const ri = results[idx];
    if (ri && ri.invertita !== undefined) {
      const btns = [...w.querySelectorAll('.opt')];
      const cb = btns.find(x => +x.dataset.k === ri.invertitaK);
      if (cb) reveal(cb);
      else w.classList.add('revealed');
    }
  } catch (e) {}
  return w;
}

function blockSondaggio(s, idx, bidx) {
  const w = el('div', 'quiz sondaggio');
  w.appendChild(el('q', null, s.q));
  w.appendChild(el('p', 'multi-hint', 'Non ci sono risposte sbagliate: scegli quella che ti rappresenta.'));
  const items = s.opts || [];
  const order = stableOrder(idx, bidx, 'sondaggio', items.length,
                            () => shuffle(items.map((_, k) => k)));
  order.forEach((k, pos) => {
    const btn = el('button', 'opt');
    btn.type = 'button';
    btn.appendChild(el('span', 'letter', String.fromCharCode(65 + pos)));
    btn.appendChild(el('span', null, items[k]));
    btn.dataset.k = k;
    w.appendChild(btn);
  });
  const fb = el('div', 'fb');
  w.appendChild(fb);
  const scegli = (btn) => {
    if (w.classList.contains('revealed')) return;
    const k = +btn.dataset.k;
    w.classList.add('revealed');
    btn.classList.add('selected');
    btn.querySelector('.letter').textContent = '✓';
    fb.innerHTML = '';
    fb.appendChild(answerFeedback(true, 'Grazie per la tua opinione!', '', s.riflessione || ''));
    results[idx] = results[idx] || {};
    results[idx].sondaggio = k;
    results[idx].sondaggioK = k;
    paintDots();
  };
  w.querySelectorAll('.opt').forEach(btn => { btn.onclick = () => scegli(btn); });
  try {
    const rs = results[idx];
    if (rs && rs.sondaggio !== undefined) {
      const cb = [...w.querySelectorAll('.opt')].find(x => +x.dataset.k === rs.sondaggioK);
      if (cb) scegli(cb);
    }
  } catch (e) {}
  return w;
}

function blockScenario(s, idx, bidx) {
  const m = el('div', 'scn');
  m.appendChild(el('div', 'situ', s.situazione));
  const shown = s.opts;
  stableOrder(idx, bidx, 'scn', shown.length,
              () => shuffleOpts(shown)).forEach((k, pos) => {
    const o = shown[k];
    const btn = el('button', 'opt');
    btn.appendChild(el('span', 'letter', String.fromCharCode(65 + pos)));
    btn.appendChild(el('span', null, o.t));
    btn.dataset.ok = o.ok ? '1' : '';
    btn.dataset.fb = o.fb || '';
    btn.dataset.k = k;
    m.appendChild(btn);
  });
  const fb = el('div', 'fb');
  m.appendChild(fb);
  const reveal = (btn) => {
    const good = btn.dataset.ok === '1';
    m.classList.add('revealed');
    m.querySelectorAll('.opt').forEach(b2 => b2.classList.remove('correct', 'wrong'));
    btn.classList.add(good ? 'correct' : 'wrong');
    btn.querySelector('.letter').textContent = good ? '✓' : '✗';
    if (!good) {
      const g = [...m.querySelectorAll('.opt')].find(x => x.dataset.ok === '1');
      if (g) { g.classList.add('correct'); g.querySelector('.letter').textContent = '✓'; }
    }
    fb.innerHTML = '';
    fb.appendChild(answerFeedback(good, 'Ottima scelta.', 'Non la migliore.', btn.dataset.fb || ''));
    if (!good) {
      const ad = el('div', 'adapt', '💡 Suggerimento: rileggi la situazione e la conclusione qui sotto prima di continuare.');
      m.appendChild(ad);
    }
    if (s.conclusione) m.appendChild(el('div', 'expl', '💡 ' + s.conclusione));
    results[idx] = results[idx] || {};
    results[idx].scenario = good;
    if (btn.dataset.k !== undefined) results[idx].scenK = +btn.dataset.k;
    paintDots();
  };
  m.querySelectorAll('.opt').forEach(btn => {
    btn.onclick = () => {
      if (m.classList.contains('revealed')) return;
      reveal(btn);
    };
  });
  // Ripresa: ridisegna la scelta gia' data (vedi blockQuiz).
  try {
    const rs = results[idx];
    if (rs && rs.scenario !== undefined) {
      const btns = [...m.querySelectorAll('.opt')];
      let cb = btns.find(x => +x.dataset.k === rs.scenK);
      if (!cb && rs.scenario) cb = btns.find(x => x.dataset.ok === '1');
      if (cb) reveal(cb);
      else {
        m.classList.add('revealed');
        if (s.conclusione) m.appendChild(el('div', 'expl', '💡 ' + s.conclusione));
      }
    }
  } catch (e) {}
  return m;
}

function blockVf(items, idx) {
  const w = el('div', 'vf');
  items.forEach((item, n) => {
    const card = el('div', 'vfcard');
    card.appendChild(el('div', 'vfq', (n + 1) + '. ' + item.t));
    const row = el('div', 'vfrow');
    ['✓ Vero', '✗ Falso'].forEach(lbl => {
      const btn = el('button', 'vfbtn', lbl);
      btn.onclick = () => {
        if (card.classList.contains('answered')) return;
        card.classList.add('answered');
        const correct = (lbl.indexOf('Vero') >= 0) === !!item.ok;
        const other = [...row.querySelectorAll('.vfbtn')].find(x => x !== btn);
        btn.classList.add(correct ? 'ok' : 'ko');
        // data-ok: il simbolo ✓/✗ oltre al colore, cosic' l'esito si legge
        // anche per chi non distingue il rosso dal verde
        btn.dataset.ok = correct ? '1' : '0';
        if (!correct && other) { other.classList.add('ok'); other.dataset.ok = '1'; }
        results[idx] = results[idx] || {};
        results[idx].vf = results[idx].vf || [];
        results[idx].vf.push(correct);
        paintDots();
        const f = el('div', 'vffb ' + (correct ? 'ok' : 'ko'),
          (correct ? '✓ Esatto. ' : '✗ Non proprio. ') + (item.fb || ''));
        card.appendChild(f);
      };
      row.appendChild(btn);
    });
    card.appendChild(row);
    w.appendChild(card);
  });
  // Ripresa: ridisegna le carte gia' risposte (la scelta si ricava
  // dall'esito salvato: giusta = pulsante della verita' dell'affermazione).
  try {
    const rv = results[idx] && results[idx].vf;
    if (Array.isArray(rv)) {
      w.querySelectorAll('.vfcard').forEach((card, n) => {
        if (rv[n] === undefined) return;
        const item = items[n];
        const btns = [...card.querySelectorAll('.vfbtn')];
        if (btns.length !== 2) return;
        const correctBtn = !!item.ok ? btns[0] : btns[1];
        const chosen = rv[n] ? correctBtn : (correctBtn === btns[0] ? btns[1] : btns[0]);
        const other = chosen === btns[0] ? btns[1] : btns[0];
        card.classList.add('answered');
        chosen.classList.add(rv[n] ? 'ok' : 'ko');
        chosen.dataset.ok = rv[n] ? '1' : '0';
        if (!rv[n] && other) { other.classList.add('ok'); other.dataset.ok = '1'; }
        card.appendChild(el('div', 'vffb ' + (rv[n] ? 'ok' : 'ko'),
          (rv[n] ? '✓ Esatto. ' : '✗ Non proprio. ') + (item.fb || '')));
      });
    }
  } catch (e) {}
  return w;
}

function blockSeq(s, idx, bidx) {
  const m = el('div', 'seq');
  m.appendChild(el('p', null, s.instr || "Clicca i passaggi nell'ordine corretto."));
  const pool = el('div', 'seqpool');
  const line = el('div', 'seqline');
  line.appendChild(el('div', 'seqlabel', 'Il tuo ordine'));
  const order = stableOrder(idx, bidx, 'seq', s.passi.length,
                            () => shuffle(s.passi.map((p, k) => k)));
  let placed = 0, wrongTries = 0;
  order.forEach(k => {
    const c = el('button', 'seqchip', s.passi[k]);
    c.dataset.k = k;
    c.onclick = () => {
      if (c.classList.contains('ok')) return;
      if (+c.dataset.k === placed) {
        c.classList.add('ok');
        c.textContent = (placed + 1) + '. ' + c.textContent;
        line.appendChild(c);
        placed++;
        if (placed === s.passi.length) {
          results[idx] = results[idx] || {};
          results[idx].seq = wrongTries === 0;
          paintDots();
          m.appendChild(el('div', 'seqmsg', wrongTries === 0 ? 'Sequenza perfetta! ✓' : 'Sequenza completata! ✓ (riprova per farla senza errori)'));
        }
      } else {
        wrongTries++;
        results[idx] = results[idx] || {};
        results[idx].seq = false;
        c.classList.add('err');
        setTimeout(() => c.classList.remove('err'), 450);
      }
    };
    pool.appendChild(c);
  });
  m.appendChild(pool);
  m.appendChild(line);
  // Ripresa: sequenza gia' completata senza errori -> ridisegnala collocata.
  // (Con errori resta rifacibile, come quando si naviga via e si torna.)
  try {
    if (results[idx] && results[idx].seq === true) {
      for (let p2 = 0; p2 < s.passi.length; p2++) {
        const c = pool.querySelector('.seqchip[data-k="' + p2 + '"]');
        if (!c) break;
        c.classList.add('ok');
        c.textContent = (p2 + 1) + '. ' + c.textContent;
        line.appendChild(c);
      }
      placed = s.passi.length;
      m.appendChild(el('div', 'seqmsg', 'Sequenza perfetta! ✓'));
    }
  } catch (e) {}
  return m;
}

function idxOfBlank(w, blank) {
  return [...w.children].findIndex(n => n.contains && n.contains(blank));
}

function blockCompila(items, idx) {
  const w = el('div', 'cmp');
  items.forEach(item => {
    const fr = el('div', 'cmpfrase');
    const parts = String(item.frase).split('___');
    fr.appendChild(document.createTextNode(parts[0] || ''));
    const blank = el('button', 'cmpblank', '____');
    blank.dataset.risposta = item.risposta;
    blank.dataset.aiuto = (item.aiuto || []).join('\u0001');
    blank.onclick = ev => {
      ev.stopPropagation();
      if (blank.classList.contains('done')) return;
      openBlank = blank;
      const opts = shuffle([blank.dataset.risposta,
        ...blank.dataset.aiuto.split('\u0001').filter(Boolean)]);
      cmpMenu.innerHTML = '';
      opts.forEach(tt => {
        const b = el('button', null, tt);
        b.onclick = e2 => {
          e2.stopPropagation();
          blank.textContent = tt;
          const good = tt === blank.dataset.risposta;
          blank.classList.add('done', good ? 'ok' : 'ko');
          closeCmp();
          paintCompila(w, idx);
          // FEEDBACK DIDATTICO: quando sbaglia, il vuoto si riempie da solo con
          // la risposta corretta e spiega PERCHÉ. Prima restava la parola
          // sbagliata in rosso, senza sapere quale fosse giusta né perché:
          // lo studente registrava il proprio errore e chiudeva il menu.
          if (!good) {
            blank.textContent = blank.dataset.risposta;
            blank.classList.remove('ko');
            const fb = el('div', 'cmpfb',
              'La parola giusta è “' + blank.dataset.risposta + '”. '
              + 'Rileggi la frase con questa parola: che cosa cambia nel significato?');
            w.insertBefore(fb, w.children[idxOfBlank(w, blank) + 1] || null);
          }
        };
        cmpMenu.appendChild(b);
      });
      const r = blank.getBoundingClientRect();
      cmpMenu.classList.add('open');
      // Posiziona il menu DOPO averlo aperto (e quindi misurato): se sotto il
      // campo non c'e' abbastanza spazio, si apre sopra; in ogni caso resta
      // dentro il viewport, anche su iPhone con schermo basso.
      const menuHeight = cmpMenu.offsetHeight, menuWidth = cmpMenu.offsetWidth;
      const gap = 6, margin = 8;
      const below = window.innerHeight - r.bottom - gap;
      const above = r.top - gap;
      let top = r.bottom + gap;
      if (menuHeight > below && above > below) top = r.top - menuHeight - gap;
      top = Math.max(margin, Math.min(top, window.innerHeight - menuHeight - margin));
      const left = Math.max(margin, Math.min(r.left, window.innerWidth - menuWidth - margin));
      cmpMenu.style.left = left + 'px';
      cmpMenu.style.top = top + 'px';
    };
    fr.appendChild(blank);
    if (parts[1]) fr.appendChild(document.createTextNode(parts.slice(1).join('___')));
    w.appendChild(fr);
  });
  const msg = el('div', 'cmpmsg', 'Clicca ogni vuoto e scegli la parola giusta.');
  w.appendChild(msg);
  // Ripresa: ridisegna i vuoti gia' compilati col loro esito.
  try {
    const cv = results[idx] && results[idx].compilaVal;
    if (Array.isArray(cv)) {
      [...w.querySelectorAll('.cmpblank')].forEach((blank, bi) => {
        const v = cv[bi];
        if (!v) return;
        blank.classList.add('done');
        if (v.ok) { blank.textContent = v.t; blank.classList.add('ok'); }
        else {
          blank.textContent = blank.dataset.risposta;
          const fb = el('div', 'cmpfb',
            'La parola giusta è “' + blank.dataset.risposta + '”. '
            + 'Rileggi la frase con questa parola: che cosa cambia nel significato?');
          w.insertBefore(fb, w.children[idxOfBlank(w, blank) + 1] || null);
        }
      });
      paintCompila(w, idx);
    }
  } catch (e) {}
  return w;
}

function paintCompila(w, idx) {
  const all = [...w.querySelectorAll('.cmpblank')];
  const answered = all.filter(b2 => b2.classList.contains('done'));
  const msg = w.querySelector('.cmpmsg');
  const okList = answered.map(b2 => b2.classList.contains('ok'));
  results[idx] = results[idx] || {};
  results[idx].compila = okList;
  // valori per-vuoto allineati a TUTTI i vuoti: servono alla ripresa per
  // sapere quali erano gia' compilati (okList da solo non lo dice)
  results[idx].compilaVal = all.map(b2 => b2.classList.contains('done')
    ? { t: b2.textContent, ok: b2.classList.contains('ok') } : null);
  if (answered.length === all.length) {
    const allOk = okList.every(x => x);
    msg.textContent = allOk ? 'Frasi tutte complete! 🎉' : 'Hai completato: ripensa quelle in rosso.';
    msg.className = 'cmpmsg ' + (allOk ? 'ok' : 'ko');
  } else {
    msg.textContent = (answered.length + ' / ' + all.length + ' vuoti compilati');
    msg.className = 'cmpmsg';
  }
  paintDots();
}

// ------------------------------------------------------------ WORKBOOK
// Quaderno di esercizi: l'alunno SCRIVE la risposta a riga intera. Non
// confrontiamo mai le stringhe letterali: l'ordine delle parole cambia,
// i trattini/accenti variano e l'alfabeto del telefono è disordinato.
// La verifica guarda le PAROLE CHIAVE che l'LLM ha dichiarato obbligatorie.
function _normWb(s) {
  return String(s || '')
    .toLowerCase()
    // NFD + via i diacritici combinanti: così "città" e "citta" sono uguali
    .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9\s]/g, ' ')              // via punteggiatura
    .replace(/\s+/g, ' ')
    .trim();
}
// Confronto tollerante tra la parola scritta e la parola chiave.
// Non basta l'uguaglianza: l'alunno scrive "cellule" per "cellula",
// "clorofilliana" per "clorofilla", e sbagliare il plurale o usare un
// aggettivo derivato NON è un errore di comprensione. Regola: si confronta
// la radice (via la vocale finale, tipica del plurale italiano) e si
// accetta un derivato breve. Il limite di 5 caratteri evita i falsi positivi
// delle parole corte ("ora" dentro "orario", "casa" dentro "casale").
function _parolaCorrisponde(hay, needle) {
  if (hay === needle) return true;
  const base = w => (w.length > 4 && /[aeio]$/.test(w)) ? w.slice(0, -1) : w;
  const h2 = base(hay), n2 = base(needle);
  if (h2 === n2 && h2.length >= 5) return true;
  const [s, l] = h2.length <= n2.length ? [h2, n2] : [n2, h2];
  return s.length >= 5 && l.indexOf(s) === 0 && l.length - s.length <= 4;
}
// quante chiavi compaiono nella risposta data dall'alunno
function _chiaviTrovate(testo, chiavi) {
  const parole = _normWb(testo).split(' ').filter(Boolean);
  let ok = 0;
  (chiavi || []).forEach(k => {
    const parti = _normWb(k).split(' ').filter(Boolean);
    if (!parti.length) return;
    // una chiave di più parole: basta che compaia in sequenza
    for (let i = 0; i + parti.length <= parole.length; i++) {
      let uguale = true;
      for (let j = 0; j < parti.length; j++) {
        if (!_parolaCorrisponde(parole[i + j], parti[j])) { uguale = false; break; }
      }
      if (uguale) { ok++; return; }
    }
  });
  return ok;
}

function blockWorkbook(items, idx) {
  const w = el('div', 'wbk');
  const esiti = [];
  items.forEach((it, n) => {
    const riga = el('div', 'wbkitem');
    riga.appendChild(el('div', 'wbkq', (n + 1) + '. ' + it.q));
    if (it.ai) {
      const ai = el('button', 'wbkai', '💡 ' + it.ai);
      ai.onclick = ev => { ev.stopPropagation(); ai.classList.toggle('on'); };
      riga.appendChild(ai);
    }
    const ta = el('textarea', 'wbkta');
    ta.rows = 2;
    ta.placeholder = 'Scrivi qui la tua risposta…';
    ta.setAttribute('aria-label', 'Risposta alla domanda ' + (n + 1));
    riga.appendChild(ta);
    const az = el('div', 'wbkact');
    const bVerifica = el('button', 'wbkbtn', '✓ Verifica');
    bVerifica.onclick = ev => {
      ev.stopPropagation();
      const testo = ta.value.trim();
      if (!testo) {
        msg.className = 'wbkmsg ko';
        msg.textContent = 'Scrivi prima la risposta alla domanda ' + (n + 1) + '.';
        return;
      }
      const chiavi = it.k || [];
      const trovate = _chiaviTrovate(testo, chiavi);
      const good = trovate === chiavi.length;
      esiti[n] = good;
      results[idx] = results[idx] || {};
      results[idx].wbkTxt = results[idx].wbkTxt || {};
      results[idx].wbkTxt[n] = testo;
      ta.classList.add('done', good ? 'ok' : 'ko');
      ta.readOnly = true;              // una risposta verificata non si ricontrolla
      bVerifica.disabled = true;
      bVerifica.textContent = good ? '✓ Corretta' : '✗ Da rivedere';
      const fb = el('div', 'wbkfb ' + (good ? 'ok' : 'ko'),
        (good ? '✔ Esatto. ' : '✘ ' + (chiavi.length - trovate) + ' concett'
          + (chiavi.length - trovate === 1 ? 'o' : 'i') + ' mancante'
          + (chiavi.length - trovate === 1 ? 'e' : 'i') + '. ')
        + (it.sp || ('La risposta attesa conteneva: ' + (it.r || ''))));
      riga.appendChild(fb);
      paintWorkbook(w, idx, items.length, esiti);
    };
    az.appendChild(bVerifica);
    riga.appendChild(az);
    w.appendChild(riga);
  });
  const msg = el('div', 'wbkmsg', 'Scrivi le risposte e verifica una alla volta.');
  w.appendChild(msg);
  // Ripresa: ridisegna le risposte gia' verificate col loro testo, cosi'
  // lo studente ritrova cio' che aveva scritto, non campi vuoti.
  try {
    const wt = results[idx] && results[idx].wbkTxt;
    if (wt && typeof wt === 'object' && Object.keys(wt).length) {
      const righe = w.querySelectorAll('.wbkitem');
      const esiti2 = [];
      items.forEach((it, n) => {
        if (wt[n] === undefined) return;
        const riga = righe[n];
        if (!riga) return;
        const ta = riga.querySelector('.wbkta');
        const btn = riga.querySelector('.wbkbtn');
        const testo = String(wt[n]);
        const chiavi = it.k || [];
        const trovate = _chiaviTrovate(testo, chiavi);
        const good = trovate === chiavi.length;
        esiti2[n] = good;
        if (ta) { ta.value = testo; ta.classList.add('done', good ? 'ok' : 'ko'); ta.readOnly = true; }
        if (btn) { btn.disabled = true; btn.textContent = good ? '✓ Corretta' : '✗ Da rivedere'; }
        riga.appendChild(el('div', 'wbkfb ' + (good ? 'ok' : 'ko'),
          (good ? '✔ Esatto. ' : '✘ ' + (chiavi.length - trovate) + ' concett'
            + (chiavi.length - trovate === 1 ? 'o' : 'i') + ' mancante'
            + (chiavi.length - trovate === 1 ? 'e' : 'i') + '. ')
          + (it.sp || ('La risposta attesa conteneva: ' + (it.r || '')))));
      });
      paintWorkbook(w, idx, items.length, esiti2);
    }
  } catch (e) {}
  return w;
}

function paintWorkbook(w, idx, tot, esiti) {
  const risp = esiti.filter(x => x !== undefined);
  const ok = risp.filter(Boolean).length;
  results[idx] = results[idx] || {};
  results[idx].workbook = esiti.map(x => !!x);
  const msg = w.querySelector('.wbkmsg');
  if (risp.length === tot) {
    msg.textContent = ok === tot
      ? 'Tutte le risposte corrette! 🎉' : 'Hai risposto a tutte: rivedi quelle segnate in rosso.';
    msg.className = 'wbkmsg ' + (ok === tot ? 'ok' : 'ko');
  } else {
    msg.textContent = ok + ' / ' + tot + ' risposte corrette';
    msg.className = 'wbkmsg';
  }
  paintDots();
}

function blockMatch(s, idx, bidx) {
  const m = el('div', 'match');
  m.appendChild(el('p', null, s.instr || 'Abbina ogni concetto alla definizione corretta.'));
  const wrap = el('div', 'pairs');
  const left = el('div', 'col L'), right = el('div', 'col R');
  left.appendChild(el('div', 'collabel', 'Concetti'));
  right.appendChild(el('div', 'collabel', 'Definizioni'));
  const terms = stableOrder(idx, bidx, 'matchL', s.pairs.length,
                            () => shuffle(s.pairs.map((p, k) => ({ t: p.term, k }))));
  const defs = stableOrder(idx, bidx, 'matchR', s.pairs.length,
                           () => shuffle(s.pairs.map((p, k) => ({ t: p.def, k }))));
  terms.forEach(o => { const c = el('button', 'chip', o.t); c.dataset.k = o.k; c.dataset.side = 'L'; left.appendChild(c); });
  defs.forEach(o => { const c = el('button', 'chip', o.t); c.dataset.k = o.k; c.dataset.side = 'R'; right.appendChild(c); });
  wrap.appendChild(left); wrap.appendChild(right);
  m.appendChild(wrap);
  m.appendChild(el('div', 'msg', ''));
  const chips = [...m.querySelectorAll('.chip')];
  const msg = m.querySelector('.msg');
  let sel = null, solved = 0;
  chips.forEach(c => {
    c.onclick = () => {
      if (c.classList.contains('done')) return;
      if (!sel) { sel = c; c.classList.add('sel'); return; }
      if (sel === c) { sel.classList.remove('sel'); sel = null; return; }
      if (sel.dataset.side === c.dataset.side) {
        sel.classList.remove('sel'); sel = c; c.classList.add('sel'); return;
      }
      const a = +sel.dataset.k, b = +c.dataset.k;
      if (a === b) {
        sel.classList.remove('sel'); sel.classList.add('done'); c.classList.add('done');
        sel.disabled = c.disabled = true; solved++;
        msg.textContent = solved === s.pairs.length ? 'Tutti gli abbinamenti sono corretti! 🎉' : 'Corretto ✓';
        msg.style.color = 'var(--ok)';
        results[idx] = results[idx] || {};
        results[idx].match = solved === s.pairs.length;
        results[idx].matchPairs = results[idx].matchPairs || {};
        results[idx].matchPairs[a] = b;
        paintDots();
      } else {
        c.classList.add('err');
        setTimeout(() => c.classList.remove('err'), 500);
        msg.textContent = 'Non corrispondono: riprova.';
        msg.style.color = 'var(--ko)';
        results[idx] = results[idx] || {};
        results[idx].match = false;
      }
      sel.classList.remove('sel'); sel = null;
    };
  });
  // Ripresa: ridisegna gli abbinamenti gia' trovati.
  try {
    const mp = results[idx] && results[idx].matchPairs;
    if (mp && typeof mp === 'object') {
      Object.keys(mp).forEach(ka => {
        const kb = String(mp[ka]);
        const ca = chips.find(x => x.dataset.side === 'L' && x.dataset.k === ka);
        const cb = chips.find(x => x.dataset.side === 'R' && x.dataset.k === kb);
        if (ca && cb) {
          ca.classList.add('done'); cb.classList.add('done');
          ca.disabled = cb.disabled = true; solved++;
        }
      });
      if (solved) {
        msg.textContent = solved === s.pairs.length ? 'Tutti gli abbinamenti sono corretti! 🎉' : 'Corretto ✓';
        msg.style.color = 'var(--ok)';
      }
    }
  } catch (e) {}
  return m;
}

// ------------------------------------------------ attività: carte da girare
// Una carta mostra la definizione e TORNIA DA SOLA sulla faccia originale
// dopo qualche secondo: si rilegge cliccando di nuovo, ma il mazzo non
// resta girato e bloccato sul retro (il comportamento precedente, in cui la
// carta si girava una volta sola e restava cosi', non permetteva di
// rivedere la definizione senza uscire e rientrare nella slide).
const FLASH_VISIBLE_MS = 3000;

function blockFlashcards(f, idx) {
  const m = el('div', 'flash');
  m.appendChild(el('p', null, f.instr || 'Studia le carte, poi mettiti alla prova.'));
  const deck = el('div', 'fcdeck');
  const cards = [];
  let curC = -1;
  const dotsW = el('div', 'fcdots');
  f.cards.forEach((c, k) => {
    const card = el('div', 'fcard');
    card.tabIndex = 0;
    card.setAttribute('role', 'button');
    card.setAttribute('aria-label', 'Flashcard ' + (k + 1) + ': ' + c.t + '. Premi per girare.');
    const inner = el('div', 'fcinner');
    const front = el('div', 'fcface fcfront');
    front.appendChild(el('span', 'fclabel', 'Termine ' + (k + 1) + '/' + f.cards.length));
    front.appendChild(el('div', 'fcterm', c.t));
    const hint = el('div', 'fchint', 'clicca per girare');
    front.appendChild(hint);
    const back = el('div', 'fcface fcback');
    back.appendChild(el('span', 'fclabel', 'Definizione'));
    back.appendChild(el('div', 'fcdef', c.d));
    inner.appendChild(front); inner.appendChild(back);
    card.appendChild(inner);
    card.onclick = () => {
      if (curC !== k) {
        curC = k;
        [...dotsW.children].forEach((d2, j) => d2.classList.toggle('on', j === k));
      }
      // clicchi di fila: ogni click rivede la definizione, poi la carta
      // torna sulla faccia originale (il timer precedente va annullato, o
      // una carta cliccata due volte tornerebbe su al primo scadere)
      if (card.flipT) clearTimeout(card.flipT);
      card.classList.add('flip');
      hint.textContent = '✓ definizione mostrata · torna su';
      card.flipT = setTimeout(() => {
        card.flipT = 0;
        if (!card.isConnected) return;   // slide cambiata: non toccare il vecchio DOM
        card.classList.remove('flip');
        hint.textContent = 'clicca per girare';
      }, FLASH_VISIBLE_MS);
    };
    card.onkeydown = e => {
      if (e.target === card && (e.key === 'Enter' || e.key === ' ')) {
        e.preventDefault();
        card.click();
      }
    };
    cards.push(card);
    deck.appendChild(card);
    const d = el('span'); d.dataset.k = k; dotsW.appendChild(d);
    d.onclick = () => { if (cards[k]) cards[k].click(); };
  });
  if (dotsW.children[0]) dotsW.children[0].classList.add('on');
  m.appendChild(deck);
  m.appendChild(dotsW);
  const ctrl = el('div', 'fcctrl');
  const bFlip = el('button', null, '🔄 Gira');
  bFlip.onclick = () => {
    // stessa regola del tocco sulla carta: mostra e torna su da sola
    const c2 = cards[curC] || cards[0];
    if (c2) c2.click();
  };
  const bPrev = el('button', null, '←');
  bPrev.onclick = () => navC(-1);
  const bNext = el('button', null, '→');
  bNext.onclick = () => navC(1);
  function navC(d) {
    curC = Math.max(0, Math.min(cards.length - 1, (curC < 0 ? 0 : curC) + d));
    cards.forEach((c2, j) => c2.classList.toggle('fcon', j === curC));
    [...dotsW.children].forEach((d2, j) => d2.classList.toggle('on', j === curC));
  }
  ctrl.appendChild(bPrev); ctrl.appendChild(bFlip); ctrl.appendChild(bNext);
  m.appendChild(ctrl);
  // verifica: per ogni termine, scegli la definizione giusta tra TUTTE quelle del mazzo
  const v = el('div', 'fcverify');
  v.appendChild(el('p', null, 'Ora verifica: abbina ogni termine alla definizione giusta.'));
  let hits = 0;
  f.cards.forEach((c, k) => {
    const row = el('div', 'fcrow');
    row.appendChild(el('span', 'fcterm', c.t));
    const opts = f.cards.map((x, j) => ({ t: x.d, j }));
    for (let n = opts.length - 1; n > 0; n--) {
      const r = Math.floor(Math.random() * (n + 1));
      const tmp = opts[n]; opts[n] = opts[r]; opts[r] = tmp;
    }
    const ob = el('div', 'fcrowopts');
    opts.forEach(o => {
      const btn = el('button', 'opt small');
      btn.textContent = o.t;
      btn.onclick = () => {
        if (row.classList.contains('done')) return;
        const good = o.j === k;
        row.classList.add('done');
        btn.classList.add(good ? 'correct' : 'wrong');
        // evidenzia sempre la giusta (in verde)
        [...ob.children].forEach((x2, j2) => { if (opts[j2].j === k) x2.classList.add('correct'); });
        if (good) hits++;
        results[idx] = results[idx] || {};
        results[idx].flash = hits === f.cards.length;
        paintDots();
      };
      ob.appendChild(btn);
    });
    row.appendChild(ob);
    v.appendChild(row);
  });
  m.appendChild(v);
  return m;
}

// ------------------------------------------------ attività: trascina nella categoria
// Le "classifica" assegnano ogni elemento (pill) alla categoria giusta: click
// sulla pillola + click sulla zona (o drag & drop su desktop). Punteggio =
// numero di elementi classificati correttamente al primo collocamento.
function blockClassify(c, idx) {
  const items = (c.items || []).slice(0, 10);
  const cats = (c.cats || []).slice(0, 4);
  const m = el('div', 'classify');
  if (!items.length || cats.length < 2) return m;
  const catNames = cats.map(x => typeof x === 'string' ? x : (x.n || 'Categoria'));
  m.appendChild(el('p', null, c.instr || 'Trascina (o clicca) ogni elemento nella categoria giusta.'));
  const pool = el('div', 'clpool');
  const zones = el('div', 'clzones');
  const placed = {};        // itemIdx -> catIdx (primo collocamento conta per il punteggio)
  let solved = 0, sel = -1;
  const total = items.length;
  const doneMsg = () => {
    results[idx] = results[idx] || {};
    results[idx].classifica = solved;
    results[idx].classPlaced = Object.assign({}, placed);
    if (Object.keys(placed).length >= total) {
      m.appendChild(el('div', 'clmsg', solved === total ? 'Classificazione perfetta! ✓' : 'Completata: ' + solved + ' su ' + total + ' al primo collocamento. ✓'));
      zones.querySelectorAll('.clzone').forEach(z => z.classList.add('done'));
    }
    paintDots();
  };
  const zoneEls = catNames.map((nome, ci) => {
    const z = el('div', 'clzone');
    z.tabIndex = 0;
    z.setAttribute('role', 'button');
    z.setAttribute('aria-label', 'Categoria: ' + nome);
    z.appendChild(el('div', 'clzname', nome));
    const list = el('div', 'clzlist');
    z.appendChild(list);
    const drop = (ii) => {
      const p = document.querySelector('.clpill[data-i="' + ii + '"]');
      if (!p || placed[ii] !== undefined) return;
      placed[ii] = ci;
      if (+p.dataset.ok === ci) solved++;
      else {
        // segnala lo sbaglio (bordo + scossa): il colore da solo non basta
        p.classList.add('shake');
        setTimeout(() => p.classList.remove('shake'), 400);
      }
      p.classList.remove('sel');
      p.classList.add('in');
      p.draggable = false;
      list.appendChild(p);
      doneMsg();
    };
    z.onclick = () => { if (sel >= 0) { const p2 = document.querySelector('.clpill[data-i="' + sel + '"]'); sel = -1; if (p2) drop(+p2.dataset.i); } };
    z.onkeydown = e => {
      if (e.target === z && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); z.click(); }
    };
    z.addEventListener('dragover', e => { e.preventDefault(); z.classList.add('over'); });
    z.addEventListener('dragleave', () => z.classList.remove('over'));
    z.addEventListener('drop', e => {
      e.preventDefault(); z.classList.remove('over');
      try {
        const ii = parseInt(String(e.dataTransfer.getData('text/plain') || '').replace(/[^0-9]/g, ''), 10);
        if (!Number.isNaN(ii) && ii >= 0) drop(ii);
      } catch (err) { /* alcuni browser limitano getData: il click resta disponibile */ }
    });
    zones.appendChild(z);
    return z;
  });
  const order = shuffle(items.map((x, k) => k));
  order.forEach(ii => {
    const it = items[ii];
    const p = el('button', 'clpill', String(it.t || ''));
    p.dataset.i = ii;
    p.dataset.ok = it.cat;
    p.onclick = () => {
      if (placed[ii] !== undefined) return;
      if (sel === ii) { sel = -1; p.classList.remove('sel'); return; }
      pool.querySelectorAll('.clpill').forEach(x2 => x2.classList.remove('sel'));
      sel = ii;
      p.classList.add('sel');
    };
    p.draggable = true;
    p.addEventListener('dragstart', e => {
      if (placed[ii] !== undefined) { e.preventDefault(); return; }
      e.dataTransfer.setData('text/plain', String(ii));
    });
    pool.appendChild(p);
  });
  m.appendChild(el('div', 'clhint', '💡 Clicca la pillola e poi la categoria (o trascinala sopra).'));
  m.appendChild(pool);
  m.appendChild(zones);
  // Ripresa: ridisegna le pillole gia' collocate, col punteggio del salvage.
  try {
    const cp = results[idx] && results[idx].classPlaced;
    if (cp && typeof cp === 'object' && Object.keys(cp).length) {
      Object.keys(cp).forEach(ii => {
        const ci = cp[ii];
        const p = pool.querySelector('.clpill[data-i="' + ii + '"]');
        const list = zoneEls[ci] && zoneEls[ci].querySelector('.clzlist');
        if (!p || !list) return;
        placed[ii] = ci;
        if (+p.dataset.ok === ci) solved++;
        p.classList.remove('sel');
        p.classList.add('in');
        p.draggable = false;
        list.appendChild(p);
      });
      doneMsg();
    }
  } catch (e) {}
  return m;
}

function blockErrore(s, idx, bidx) {
  const m = el('div', 'erra');
  const badPhrase = (s.sbagliato || '').trim();
  const norm = wd => wd.replace(/[.,;:!?»«()]/g, '').toLowerCase();
  const words = s.brano.split(/\s+/);
  // parole che compongono la frase sbagliata: cliccarne una qualsiasi vale
  // come individuare la parte esatta (le frasi sono multi-parola)
  const badWords = new Set(badPhrase.toLowerCase().replace(/[.,;:!?»«()]/g, '')
    .split(/\s+/).filter(wd => wd.length > 2));
  const isBadWord = wd => badWords.has(norm(wd));

  // barra dei passaggi 1-2-3: Leggi -> Individua -> Correggi
  const steps = el('div', 'steps');
  const nums = [1, 2, 3].map(n => {
    const sp = el('span', 'snum', String(n));
    sp.title = n === 1 ? 'Leggi il brano' : n === 2 ? 'Individua l\u2019errore' : 'Scegli la correzione';
    steps.appendChild(sp);
    return sp;
  });
  steps.appendChild(el('span', 'stxt', 'Leggi \u2192 Individua \u2192 Correggi'));

  // 1) il brano cliccabile
  const br = el('div', 'brano');
  let wrongPicks = 0;
  words.forEach(word => {
    const sp = el('span', 'w', word);
    sp.onclick = () => {
      if (br.classList.contains('lock')) return;
      br.querySelectorAll('.w').forEach(x => x.classList.remove('pick', 'miss'));
      sp.classList.add('pick');
      nums[0].classList.remove('cur'); nums[0].classList.add('done');
      nums[1].classList.add('cur');
      hint.textContent = 'Hai scelto: \u201c' + word + '\u201d. Ora scegli la correzione giusta (passaggio 3).';
      hint.style.color = '';
      if (!fix.classList.contains('show')) fix.classList.add('show');
    };
    br.appendChild(sp);
    br.appendChild(document.createTextNode(' '));
  });

  // messaggio-guida sotto il brano
  const hint = el('div', 'hint', badPhrase
    ? '\ud83d\udd0d Leggi il brano e clicca una parola della parte SBAGLIATA (passaggio 2).'
    : '\ud83d\udd0d Clicca la parte sbagliata del brano, poi scegli la correzione.');

  // 2) opzioni di correzione come pulsanti chiari (niente menu a tendina)
  const fix = el('div', 'fixbox');
  fix.appendChild(el('span', 'flab', '3. Correzione giusta:'));
  const _wordsAll = words.filter(wd => !isBadWord(wd) && wd.length > 3);
  const _nDistract = badPhrase ? 1 : 3;
  const distract = stableOrder(idx, bidx, 'errDist', _nDistract,
                               () => shuffle(_wordsAll).slice(0, _nDistract));
  const opts = stableOrder(idx, bidx, 'errOpts', _nDistract + 1,
                           () => shuffle([s.correzione, ...distract]));
  const expl = el('div', 'expl');
  const hintBox = el('div', 'why');
  hintBox.hidden = true;
  opts.forEach((tt, k) => {
    const b = el('button', 'flopt');
    b.appendChild(el('span', 'letter', String.fromCharCode(65 + k)));
    b.appendChild(el('span', null, tt));
    b.onclick = () => {
      if (br.classList.contains('lock')) return;
      const picked = br.querySelector('.pick');
      if (!picked) {
        hint.textContent = '\u26a0 Prima clicca la parte sbagliata nel brano (passaggio 2).';
        hint.style.color = 'var(--ko)';
        setTimeout(() => { hint.style.color = ''; }, 1400);
        return;
      }
      if (tt === s.correzione) {
        if (badPhrase && !isBadWord(picked.textContent)) {
          hint.textContent = '\u274c Quasi! La correzione \u00e8 giusta, ma va applicata a un altro punto: clicca la parte esatta nel brano.';
          hint.style.color = 'var(--ko)';
          picked.classList.remove('pick');
          setTimeout(() => { hint.style.color = ''; }, 1800);
          return;
        }
        br.classList.add('lock');
        nums.forEach(n2 => { n2.classList.remove('cur'); n2.classList.add('done'); });
        br.querySelectorAll('.w').forEach(x => x.classList.remove('pick', 'miss'));
        // evidenzia TUTTA la parte sbagliata, non solo la parola cliccata
        br.querySelectorAll('.w').forEach(x => { if (isBadWord(x.textContent)) x.classList.add('hit'); });
        picked.classList.add('hit');
        fix.classList.remove('show');
        hint.textContent = '\u2705 Errore trovato e corretto!';
        hint.style.color = 'var(--ok)';
        expl.textContent = '\u270f\ufe0f ' + (s.spiegazione || '');
        results[idx] = results[idx] || {};
        results[idx].errore = true;
        paintDots();
      } else {
        wrongPicks++;
        // resoconto: lo studente vede che gli errori contano e non
        // pensa di essere bloccato su un esercizio impossibile
        hint.textContent = '\u274c Non \u00e8 la combinazione giusta: riprova. '
          + '(tentativo ' + (wrongPicks + 1) + ')';
        hint.style.color = 'var(--ko)';
        setTimeout(() => {
          picked.classList.remove('miss');
          b.classList.remove('wrong');
          hint.style.color = '';
        }, 900);
        if (badPhrase && wrongPicks >= 1) {
          hintBox.textContent = '\ud83d\udca1 Suggerimento: la parte sbagliata \u00e8 \u201c'
            + badPhrase + '\u201d.';
          hintBox.hidden = false;
        }
      }
    };
    fix.appendChild(b);
  });
  m.appendChild(steps);
  m.appendChild(br);
  m.appendChild(hint);
  m.appendChild(fix);
  m.appendChild(hintBox);
  m.appendChild(expl);
  // Ripresa: errore gia' trovato e corretto -> ridisegna lo stato finale.
  try {
    if (results[idx] && results[idx].errore === true) {
      br.classList.add('lock');
      nums.forEach(n2 => { n2.classList.remove('cur'); n2.classList.add('done'); });
      br.querySelectorAll('.w').forEach(x => { if (isBadWord(x.textContent)) x.classList.add('hit'); });
      fix.classList.remove('show');
      hint.textContent = '✅ Errore trovato e corretto!';
      hint.style.color = 'var(--ok)';
      expl.textContent = '✏️ ' + (s.spiegazione || '');
    }
  } catch (e) {}
  return m;
}

const _btnModeExam = _safe('btnModeExam');
if (_btnModeExam) _btnModeExam.onclick = () => {
  if (lessonMode === 'exam') setLessonMode('student');
  else startExam();
};
try {
  const savedMode = localStorage.getItem(DATA_KEY + '-mode');
  if (savedMode === 'exam') setLessonMode('student');
  else setLessonMode('student');
  // Il service worker esiste solo nella cartella della lezione. In un file
  // singolo (LESSON_DIR vuoto) non c'è: registrarlo produrrebbe un 404.
  if (window.LESSON_DIR && 'serviceWorker' in navigator
      && location.protocol !== 'file:') {
    navigator.serviceWorker.register('./sw.js').catch(() => {});
  }
} catch (e) { setLessonMode('student'); }

function markReview(i, silenzioso) {
  if (review.has(i)) return;
  review.add(i); saveReview();
  const d = _btn('dots') && _btn('dots').children[i];
  if (d) d.classList.add('rv');
  if (!silenzioso) {
    const chip = _btn('rvw');
    if (chip) {
      chip.hidden = false;
      chip.textContent = '🔖 segnalato: da rivedere';
      clearTimeout(chip._t);
      chip._t = setTimeout(() => { chip.hidden = true; }, 2600);
    }
  }
}
function unmarkReview(i) {
  review.delete(i); saveReview();
  const d = _btn('dots') && _btn('dots').children[i];
  if (d) d.classList.remove('rv');
}
// La classifica di classe e il timer sincronizzato sono stati rimossi:
// il player non fa piu' alcuna chiamata al server.

// ------------------------------------------------ accessibility
const accMenu = _safe('accMenu');
const btnZoom = _safe('btnZoom');
let fsLvl = 0;
try { fsLvl = +(localStorage.getItem('lesson-fs') || 0); } catch (e) {}
function applyFs(n) {
  fsLvl = n;
  document.documentElement.dataset.fs = n ? String(n) : '';
  try { localStorage.setItem('lesson-fs', String(n)); } catch (e) {}
  if (btnZoom) btnZoom.textContent = ['A', 'A+', 'A++', 'A+++'][n] || 'A';
}
let zoomLock = false;
// Un solo punto per il ciclo di ingrandimento: lo usano il bottone A del menu
// Attività e la scorciatoia Z (prima il titolo del bottone citava F, che apre
// invece la ricerca).
function cycleZoom() {
  if (zoomLock) return;
  zoomLock = true;
  applyFs((fsLvl + 1) % 4);
  chipMsg('Testo: ' + ['normale', 'grande', 'più grande', 'massimo'][fsLvl]);
  setTimeout(() => { zoomLock = false; }, 250);
}
if (btnZoom) btnZoom.onclick = cycleZoom;
applyFs(fsLvl);
function applyContrast(on) {
  if (on) document.documentElement.dataset.contrast = '1';
  else delete document.documentElement.dataset.contrast;
  try { localStorage.setItem('lesson-contrast', on ? '1' : '0'); } catch (e) {}
}
function toggleContrast() {
  applyContrast(document.documentElement.dataset.contrast !== '1');
  paintContrastBtn();
}
(function restoreContrast() {
  let c = '0';
  try { c = localStorage.getItem('lesson-contrast') || '0'; } catch (e) {}
  if (c === '1') document.documentElement.dataset.contrast = '1';
})();
// L'Accessibilita' e' stata spostata dal menu header (☰) a un menu
// ATTIVITA' dedicato: nel menu header finiva in fondo alla lista, sotto
// Stampa/Tema, e sul telefono non si vedeva. `accMenu` resta il
// contenitore degli strumenti (testo, contrasto).
(function actMenu() {
  const b = _btn('btnAtt'), drop = _btn('actdrop');
  if (!b || !drop) return;
  const apri = on => {
    drop.hidden = !on;
    b.setAttribute('aria-expanded', on ? 'true' : 'false');
  };
  b.onclick = e => { e.stopPropagation(); apri(drop.hidden); };
  document.addEventListener('click', e => {
    if (!drop.hidden && !drop.contains(e.target) && e.target !== b) apri(false);
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !drop.hidden) { apri(false); b.focus(); }
  });
  // dopo aver usato uno strumento il menu si richiude: altrimenti copre
  // il testo mentre si guarda il risultato dell'ingrandimento
  drop.querySelectorAll('button').forEach(x =>
    x.addEventListener('click', () => setTimeout(() => apri(false), 60)));
})();
// L'alto contrasto era raggiungibile SOLO con Ctrl+Alt+T (una scorciatoia
// che né studenti né docenti conoscono). Ora c'è un bottone che dice cosa fa.
const btnContrast = _safe('btnContrast');
// Un solo punto ridipinge l'icona/titolo del bottone contrasto. Prima `paintC`
// girava solo all'avvio (il gancio `_apply` non esisteva da nessuna parte) e
// dopo il clic o Ctrl+Alt+T l'icona restava ◐ col titolo "non attivo".
function paintContrastBtn() {
  const b = btnContrast || _safe('btnContrast');
  if (!b) return;
  const on = document.documentElement.dataset.contrast === '1';
  b.textContent = on ? '◑' : '◐';
  b.classList.toggle('on', on);
  b.title = on ? 'Alto contrasto ATTIVO (clic per disattivare)' : 'Alto contrasto (Ctrl+Alt+T)';
}
if (btnContrast) {
  btnContrast.onclick = () => toggleContrast();
  paintContrastBtn();
}
// se il sistema chiede più contrasto, applicalo senza chiedere
try {
  if (window.matchMedia && window.matchMedia('(prefers-contrast: more)').matches
      && !localStorage.getItem('lesson-contrast')) {
    applyContrast(true);
    paintContrastBtn();
  }
} catch (e) {}

// contrasto e glossario vengono applicati piu' in basso.
// menu header (Stampa / Tema / Badge: l'Accessibilita' ora sta nel menu
// ATTIVITA', quindi qui basta chiudere il menu dopo ogni comando)
(function headerMenu() {
  const btn = _btn('btnMenu'), drop = _btn('hdrop');
  if (!btn || !drop) return;
  const apri = on => {
    drop.hidden = !on;
    btn.setAttribute('aria-expanded', on ? 'true' : 'false');
  };
  btn.setAttribute('aria-expanded', drop.hidden ? 'false' : 'true');
  btn.onclick = e => { e.stopPropagation(); apri(drop.hidden); };
  document.addEventListener('click', e => {
    if (!drop.hidden && !drop.contains(e.target) && e.target !== btn) apri(false);
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !drop.hidden) apri(false);
  });
  drop.querySelectorAll('button').forEach(b => {
    b.addEventListener('click', () => apri(false));
  });
})();

// Torna alla pagina iniziale (hub delle lezioni o pannello) quando la lezione
// è servita via HTTP dentro una sottocartella. Nel file singolo e nello ZIP
// (index.html nella radice) il pulsante resta nascosto.
(function homeLink() {
  const b = _btn('btnHome');
  if (!b) return;
  if (!/^https?:$/.test(location.protocol)) return;
  if (location.pathname.split('/').filter(Boolean).length < 2) return;
  b.hidden = false;
  b.onclick = () => { location.href = '/'; };
})();

// Ripiego con textarea quando navigator.clipboard non c'e' o è negato.
function _copyFallback(text, onOk) {
  try {
    const ta = document.createElement('textarea');
    ta.value = text; ta.setAttribute('readonly', '');
    ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    onOk(!!ok);
  } catch (e) { onOk(false); }
}

// Copia il link della lezione (solo se servita via HTTP): utile per condividerla
// con gli studenti. Ripiego con textarea se gli appunti non sono disponibili.
(function copyLink() {
  const b = _btn('btnCopyLink');
  if (!b) return;
  if (!/^https?:$/.test(location.protocol)) return;
  b.hidden = false;
  b.onclick = () => {
    // il link porta esattamente alla slide che si sta mostrando
    const link = location.href.split('#')[0] + '#slide=' + (cur + 1);
    const fatto = () => {
      // da localhost il link copiato funziona solo su questo PC: avvisa chi
      // vuole condividerlo con gli studenti
      const host = location.hostname;
      if (host === 'localhost' || host === '127.0.0.1' || host === '::1' || host === '[::1]') {
        chipMsg('Link copiato: vale solo su questo PC. Per la classe usa l’indirizzo di rete del pannello.');
      } else chipMsg('Link copiato negli appunti.');
    };
    const fallback = () => _copyFallback(link, ok => {
      if (ok) fatto();
      else chipMsg('Copia non riuscita: seleziona il link dalla barra del browser.');
    });
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(link).then(fatto).catch(fallback);
    } else fallback();
  };
})();

// Copia il testo visibile della slide corrente: appunti, email, dispense.
// Funziona anche dal file singolo (fallback textarea), non solo via HTTP.
(function copySlideText() {
  const b = _btn('btnCopySlide');
  if (!b) return;
  b.onclick = () => {
    const sl = _btn('slide');
    if (!sl) return;
    const text = (sl.innerText || '').trim();
    if (!text) { chipMsg('Nessun testo da copiare in questa slide.'); return; }
    const fatto = ok => chipMsg(ok
      ? 'Testo della slide copiato negli appunti.'
      : 'Copia non riuscita: seleziona il testo manualmente.');
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => fatto(true)).catch(() => _copyFallback(text, fatto));
    } else _copyFallback(text, fatto);
  };
})();

// Esporta tutti gli appunti in Markdown (slide in ordine, solo quelle con
// testo): comodo per stampare o riprendere gli appunti su un altro dispositivo.
function _appuntiMarkdown() {
  const righe = ['# Appunti — ' + (data.titolo || 'Lezione'), ''];
  for (let i = 0; i < slides.length; i++) {
    const n = NOTES[i];
    if (!n || !n.trim()) continue;
    righe.push('## ' + (i + 1) + '. ' + (slides[i].title || 'Slide'), '', n.trim(), '');
  }
  return righe.join('\n').trim() + '\n';
}
function _scaricaAppunti() {
  const md = _appuntiMarkdown();
  if (!/^## /m.test(md)) { chipMsg('Nessun appunto da esportare.'); return; }
  const slug = String(data.titolo || 'lezione').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40);
  downloadFile('appunti-' + (slug || 'lezione') + '.md', md, 'text/markdown;charset=utf-8');
  chipMsg('Appunti scaricati in formato Markdown.');
}

// Appunti personali per slide: pannello sotto la slide, salvato sul
// dispositivo a ogni modifica e incluso nell'export della progressione.
function _sincronizzaNota() {
  const box = _safe('slideNote'), ta = _safe('slideNoteText'), num = _safe('slideNoteNum');
  if (num) num.textContent = (cur + 1) + ' / ' + slides.length;
  if (!box || !ta || box.hidden) return;
  const v = NOTES[cur] || '';
  if (ta.value !== v) ta.value = v;
}
(function slideNotes() {
  const b = _safe('btnNote');
  if (!b) return;
  let box = null, ta = null, hintT = null, saveT = null;
  b.setAttribute('aria-pressed', 'false');
  function salvaLocal() {
    try { localStorage.setItem(DATA_KEY + '-notes', JSON.stringify(NOTES)); } catch (e) {}
  }
  function costruisci() {
    if (box) return;
    box = document.createElement('section');
    box.id = 'slideNote'; box.className = 'slide-note'; box.hidden = true;
    box.setAttribute('aria-label', 'Appunti personali sulla slide');
    const lab = document.createElement('label');
    lab.setAttribute('for', 'slideNoteText');
    lab.appendChild(document.createTextNode('Appunti personali · slide '));
    const num = document.createElement('span'); num.id = 'slideNoteNum';
    lab.appendChild(num);
    ta = document.createElement('textarea');
    ta.id = 'slideNoteText'; ta.maxLength = 4000;
    ta.placeholder = 'Scrivi qui i tuoi appunti su questa slide: restano solo sul tuo dispositivo.';
    ta.addEventListener('input', () => {
      const v = ta.value.slice(0, 4000);
      if (v.trim()) NOTES[cur] = v; else delete NOTES[cur];
      salvaLocal();
      // salvaLocal conserva subito gli appunti; la progressione intera (log,
      // risultati, note) si riscrive a fine battitura per non serializzarla
      // a ogni tasto premuto.
      clearTimeout(saveT);
      saveT = setTimeout(saveProg, 350);
      if (hintT) {
        hintT.textContent = 'Salvato';
        clearTimeout(hintT._t);
        hintT._t = setTimeout(() => { hintT.textContent = 'Salvati automaticamente sul dispositivo'; }, 1200);
      }
    });
    const bar = document.createElement('div'); bar.className = 'slide-note-bar';
    const hint = document.createElement('span'); hint.className = 'hint';
    hint.textContent = 'Salvati automaticamente sul dispositivo'; hintT = hint;
    const scarica = document.createElement('button');
    scarica.type = 'button'; scarica.className = 'btn'; scarica.id = 'slideNoteExport';
    scarica.textContent = 'Scarica appunti';
    scarica.title = 'Scarica tutti i tuoi appunti in un file Markdown';
    scarica.onclick = _scaricaAppunti;
    const chiudi = document.createElement('button');
    chiudi.type = 'button'; chiudi.className = 'btn'; chiudi.id = 'slideNoteClose';
    chiudi.textContent = 'Chiudi';
    chiudi.onclick = () => { box.hidden = true; b.setAttribute('aria-pressed', 'false'); };
    bar.appendChild(hint); bar.appendChild(scarica); bar.appendChild(chiudi);
    box.appendChild(lab); box.appendChild(ta); box.appendChild(bar);
    const slide = _safe('slide');
    if (slide && slide.parentNode) slide.parentNode.insertBefore(box, slide.nextSibling);
    else document.body.appendChild(box);
  }
  b.onclick = () => {
    costruisci();
    const apri = box.hidden;
    box.hidden = !apri;
    b.setAttribute('aria-pressed', apri ? 'true' : 'false');
    if (apri) { _sincronizzaNota(); try { ta.focus(); } catch (e) {} }
  };
})();

// ------------------------------------------------- schermo intero
// Sul telefono la lezione si legge meglio a tutto schermo: via i bordi del
// browser e lo schermo diventa tutto attivita'.
//
// "In automatico" finisce sul PRIMO TOCCO, non al caricamento. Motivo: la
// Fullscreen API accetta la richiesta solo dentro un gesto reale dell'utente
// (user activation). Chiamarla senza gesto viene ignorata da ogni browser,
// quindi un vero auto-fullscreen all'avvio e' impossibile e provarlo produrrebbe
// solo un errore in console. Il primo tocco e' l'attimo lecito: per lo
// studente il risultato e' lo stesso, cioe' la lezione che si apre gia' a
// schermo intero.
//
// Se lo studente esce a meta' perche' gli da fastidio, non lo riportiamo piu'
// dentro (scelta salvata sul dispositivo), altrimenti sarebbe una gabbia.
(function fullscreenAuto() {
  const root = document.documentElement;
  const btnFull = _safe('btnFullTop');
  const entering = () => root.requestFullscreen
    || root.webkitRequestFullscreen || root.msRequestFullscreen;
  const uscita = () => document.exitFullscreen || document.webkitExitFullscreen
    || document.msExitFullscreen;
  const attivo = () => !!(document.fullscreenElement || document.webkitFullscreenElement
    || document.msFullscreenElement);
  const isStandalone = () => window.matchMedia('(display-mode: standalone)').matches
    || window.navigator.standalone === true;
  const KEY = DATA_KEY + '-fullscreen';
  // solo telefono/tablet: sul PC non deve scattare nulla all'avvio
  const schermoPiccolo = () => window.matchMedia('(max-width: 900px), (pointer: coarse)').matches;
  let rinunciato = false;
  try { rinunciato = localStorage.getItem(KEY) === 'no'; } catch (e) {}

  // avviso: riuso lo stile del toast dei badge (nessun popup di sistema)
  function avviso(tit, desc) {
    const t = el('div', 'badge-toast');
    t.appendChild(el('span', 'bicon', '\u26f6'));
    const tx = el('div');
    tx.appendChild(el('div', 'btit', tit));
    tx.appendChild(el('div', 'bdesc', desc));
    t.appendChild(tx);
    document.body.appendChild(t);
    setTimeout(() => t.remove(), 5200);
  }

  function aggiorna() {
    const on = attivo();
    if (!btnFull) return;
    btnFull.setAttribute('aria-pressed', on ? 'true' : 'false');
    const lab = btnFull.querySelector('.lbl');
    if (lab) lab.textContent = on ? 'Esci' : 'Schermo';
  }

  // entra davvero: ritorna true se siamo a schermo intero (o la promessa va)
  function entra() {
    const r = entering();
    if (!r) return false;
    try {
      const p = r.call(root);
      // Chrome/Firefox restituiscono una promessa: se il browser rifiuta
      // (nessuna activation, gesto consumato) non dobbiamo insistere
      if (p && p.catch) p.catch(() => {});
      return true;
    } catch (err) { return false; }
  }

  function primaVolta() {
    if (attivo() || rinunciato || isStandalone()) return;
    if (!schermoPiccolo()) return;
    if (!entering()) {
      // iPhone: la Fullscreen API non esiste su Safari mobile. Li' l'unica
      // strada e' l'app installata, quindi si spiega invece di fallire
      // in silenzio (il banner resta, non e' un blocco).
      try {
        if (!localStorage.getItem(KEY + '-hint')) {
          localStorage.setItem(KEY + '-hint', '1');
          avviso('Per vedere tutto: aggiungi l\'app',
            'Condividi \u2192 "Aggiungi alla schermata Home", poi apri la lezione '
            + 'dalla sua icona: spariscono le barre del browser.');
        }
      } catch (e) {}
      return;
    }
    // il primo tocco e' il momento lecito: aggancio e vado subito a schermo intero
    const armi = e => {
      document.removeEventListener('pointerdown', armi, true);
      document.removeEventListener('touchstart', armi, true);
      document.removeEventListener('click', armi, true);
      document.removeEventListener('keydown', armi, true);
      entra();
      aggiorna();
    };
    document.addEventListener('pointerdown', armi, true);
    document.addEventListener('touchstart', armi, true);
    document.addEventListener('click', armi, true);
    document.addEventListener('keydown', armi, true);
  }

  // Un solo handler per il pulsante in testata.
  const avvia = () => {
    if (attivo()) {
      // uscita VOLUNTARIA: da qui in avanti non ripartiamo piu' da soli
      try { localStorage.setItem(KEY, 'no'); } catch (e) {}
      const e2 = uscita();
      if (e2) { try { e2.call(document); } catch (err) {} }
      return;
    }
    if (entra()) { aggiorna(); return; }
    if (isStandalone()) {
      avviso('Gi\u00e0 a schermo intero',
        'La lezione occupa tutto lo schermo: esci con la freccia di iOS.');
    } else {
      avviso('Schermo intero',
        'Su questo telefono: Condividi \u2192 "Aggiungi alla schermata Home".'
        + ' Poi apri la lezione dalla sua icona: niente barre, solo attivit\u00e0.');
    }
  };
  if (btnFull) btnFull.onclick = avvia;

  aggiorna();
  ['fullscreenchange', 'webkitfullscreenchange'].forEach(ev =>
    document.addEventListener(ev, aggiorna));
  primaVolta();
})();

// ---------------------------------------------------------------- nav
function go(i) {
  // `prev` serve per la direzione dell'animazione e per il tempo per slide
  const prev = cur;
  cur = Math.max(0, Math.min(LAST, i));
  try { _sincronizzaNota(); } catch (e) {}
  try { paintMap(); } catch (e) {}   // la mappa non deve mai bloccare la navigazione
  // tempo passato sulla slide appena lasciata (per il report docente)
  if (lastSlideTime !== null) {
    slideTimes[prev] = (slideTimes[prev] || 0) + Date.now() - lastSlideTime;
  }
  lastSlideTime = Date.now();
  // nel percorso di ripasso la direzione segue l'ordine dei segnalibri
  if (RIPASSO.length) {
    const k = RIPASSO.indexOf(cur);
    if (k >= 0) {
      animDir = k > RIPASSO_POS ? 'fwd' : k < RIPASSO_POS ? 'bwd' : 'init';
      RIPASSO_POS = k;
    } else animDir = cur > prev ? 'fwd' : cur < prev ? 'bwd' : 'init';
  } else {
    animDir = cur > prev ? 'fwd' : cur < prev ? 'bwd' : 'init';
  }
  render(cur);
  savePos();
}

// ---------------------------------------------------------------- panoramica + swipe
// Panoramica: griglia di tutte le slide (titolo, tipo, stato). In modalita'
// FOCUS (percorso ?attivita=N) non si apre: quel percorso vieta i salti alle
// slide esterne e la griglia sarebbe un varco. Le tessere si costruiscono a
// ogni apertura, cosi' riflettono risultati e segnalibri correnti. I testi
// passano da el()/textContent: i titoli vengono dal materiale, mai innerHTML.
const OV_LABELS = {quiz: 'Quiz', match: 'Abbinamenti', vf: 'Vero / falso',
  seq: 'Ordina la sequenza', compila: 'Compila il vuoto', workbook: 'Quaderno',
  scenario: 'Cosa faresti?', errore: "Trova l'errore", classifica: 'Smista',
  flashcards: 'Flashcard', multi: 'Più risposte corrette',
  intruso: "Trova l'intruso", invertita: 'Trova la domanda',
  sondaggio: 'La tua opinione'};
function _ovTipo(i) {
  for (const b of (slides[i].blocks || []))
    for (const k in OV_LABELS) if (b && b[k]) return OV_LABELS[k];
  return i === 0 ? 'Copertina' : (i === LAST ? 'Conclusione' : 'Slide');
}
(function overview() {
  const box = _safe('ovbox'), grid = _safe('ovgrid'), chiudi = _safe('ovClose');
  const apriBtn = _safe('btnOverview');
  if (!box || !grid || !apriBtn) return;
  let primaFocus = null;
  function chiudiOv() {
    box.hidden = true;
    if (primaFocus && primaFocus.focus) primaFocus.focus();
  }
  function apriOv() {
    if (FOCUS) return;
    primaFocus = document.activeElement;
    grid.innerHTML = '';
    slides.forEach((s, i) => {
      const t = el('button', 'ovtile' + (i === cur ? ' on' : '')
        + (results[i] ? ' done' : '') + (review.has(i) ? ' rv' : ''));
      t.type = 'button';
      t.setAttribute('aria-label', 'Vai a: ' + (s.title || ('slide ' + (i + 1))));
      t.appendChild(el('span', 'ovn', String(i + 1).padStart(2, '0') + ' · ' + _ovTipo(i)));
      t.appendChild(el('span', 'ovt', (s.icon ? s.icon + ' ' : '') + (s.title || ('Slide ' + (i + 1)))));
      if (results[i]) t.appendChild(el('span', 'ovk', '✓ svolta'));
      else if (review.has(i)) t.appendChild(el('span', 'ovk', '🔖 da rivedere'));
      t.onclick = () => { chiudiOv(); go(i); };
      grid.appendChild(t);
    });
    box.hidden = false;
    if (chiudi) chiudi.focus();
  }
  apriBtn.onclick = () => { box.hidden ? apriOv() : chiudiOv(); };
  if (chiudi) chiudi.onclick = chiudiOv;
  box.addEventListener('click', e => { if (e.target === box) chiudiOv(); });
  // da aperta, frecce/Home/End non devono far scorrere la lezione dietro:
  // la panoramica si attraversa con Tab e si esce con Esc o un tap su tessera
  document.addEventListener('keydown', e => {
    if (box.hidden) return;
    if (e.key === 'Escape') { e.stopPropagation(); chiudiOv(); }
    else if (e.key === 'Tab') {
      const f = [...box.querySelectorAll('button:not([hidden])')].filter(x => !x.disabled);
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
    else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft'
             || e.key === 'Home' || e.key === 'End') e.stopPropagation();
  }, true);
})();
// Prossima attivita' non svolta: per chi proietta o ha perso il filo, salta
// alla prima slide di attivita' senza risultato dopo quella corrente (o la
// prima in assoluto). Se sei gia' su quella slide non fa nulla: go()
// rigenererebbe la slide azzerando il lavoro a meta'. In esame e' disattiva.
function vaiProssimaAttivita() {
  if (lessonMode === 'exam') return;
  const cand = activeIdx.filter(i => !results[i] && (!FOCUS || i >= FOCUS_STOP));
  const dest = cand.find(i => i > cur);
  const target = dest !== undefined ? dest : cand[0];
  if (target === undefined) { chipMsg('🎉 tutte le attività già svolte!'); return; }
  if (target !== cur) go(target);
}
const _btnNextAct = _btn('btnNextAct');
if (_btnNextAct) _btnNextAct.onclick = vaiProssimaAttivita;
// Concentrazione: via header/mappa/navigazione per leggere o proiettare.
// Niente in esame (il timer deve restare visibile). Si esce con Esc o la pillola.
function vaiConcentrazione(on) {
  const h = document.documentElement;
  const vuol = on === undefined ? !h.classList.contains('calm') : on;
  if (vuol && lessonMode === 'exam') { chipMsg('In esame la barra resta visibile: mostra il timer.'); return; }
  const ex = _btn('btnCalmExit');
  h.classList.toggle('calm', vuol);
  if (ex) { ex.hidden = !vuol; if (vuol) ex.focus(); }
}
const _btnCalm = _btn('btnCalm');
if (_btnCalm) _btnCalm.onclick = () => vaiConcentrazione(true);
const _btnCalmExit = _btn('btnCalmExit');
if (_btnCalmExit) _btnCalmExit.onclick = () => vaiConcentrazione(false);
// Swipe orizzontale sullo stage: avanti/indietro col dito, come le frecce.
// Non scatta su pulsanti, campi ne' controlli trascinabili (classifica,
// sequenza, flashcard, parole di "trova l'errore"): li' il gesto serve a loro.
(function swipeNav() {
  const stage = _btn('stage');
  if (!stage) return;
  let x0 = 0, y0 = 0, t0 = 0, attivo = false;
  const vietato = n => !!(n && n.closest && n.closest(
    'button, input, textarea, select, a, [draggable="true"], .clpill, .seqchip, .fcard, .cmpmenu, .wbkta, .erra .w, #ovbox'));
  stage.addEventListener('touchstart', e => {
    attivo = e.touches.length === 1 && !vietato(e.target);
    if (!attivo) return;
    x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; t0 = Date.now();
  }, { passive: true });
  stage.addEventListener('touchend', e => {
    if (!attivo) return;
    attivo = false;
    const ov = _btn('ovbox');
    if (ov && !ov.hidden) return;
    const t = e.changedTouches[0];
    if (!t) return;
    const dx = t.clientX - x0, dy = t.clientY - y0;
    if (Date.now() - t0 > 450 || Math.abs(dx) < 64 || Math.abs(dx) < Math.abs(dy) * 1.6) return;
    if (dx < 0) { vaiAvanti(); }
    else if (!FOCUS || cur > FOCUS_STOP) go(cur - 1);
  }, { passive: true });
})();

// ---------------------------------------------------------------- ricerca
const sbox = _safe('sbox');
const _btnSearch = _safe('btnSearch');
// chiudiSearch: un solo punto di chiusura (bottone, click fuori, Esc,
// risultato scelto) che rimette il focus sulla lente: senza, Esc toglieva
// il focus al campo nascosto e la tastiera restava "persa" nel body.
function chiudiSearch() {
  if (!sbox || !sbox.classList.contains('open')) return;
  sbox.classList.remove('open');
  const r = _btn('sres'); if (r) r.innerHTML = '';
  if (_btnSearch) _btnSearch.focus();
}
if (sbox && _btnSearch) _btnSearch.onclick = () => {
  if (sbox.classList.contains('open')) { chiudiSearch(); return; }
  sbox.classList.add('open');
  $('#sinput').focus();
};
document.addEventListener('click', e => {
  if (sbox && sbox.classList.contains('open') && !sbox.contains(e.target) && e.target !== _btn('btnSearch')) chiudiSearch();
});
// Indice di ricerca costruito UNA volta: prima, a ogni keystroke si
// ricostruiva l'elenco dei testi di tutte le slide e si riapplicava
// toLowerCase() a tutto (30-80 ms di blocco main thread su lezioni lunghe).
const SEARCH_IDX = slides.map((s, i) => {
  const texts = [];
  (s.blocks || []).forEach(b => {
    ['p', 'h1', 'h2', 'quote', 'callout'].forEach(k => { if (b[k]) texts.push(b[k]); });
    if (b.list) texts.push(b.list.join(' '));
    if (b.quiz) texts.push(b.quiz.q + ' ' + b.quiz.opts.map(o => o.t).join(' '));
    if (b.classifica) (b.classifica.items || []).forEach(i2 => texts.push(i2.t));
    if (b.glossario) (b.glossario.groups || []).forEach(gr =>
      (gr.terms || []).forEach(t => texts.push(t.t + ' ' + t.d)));
  });
  return { i: i, icon: s.icon || '📄', title: s.title || ('Slide ' + (i + 1)),
           hay: ((s.title || '') + ' ' + texts.join(' ')).toLowerCase() };
});
let _searchDeb = null;
$('#sinput').addEventListener('input', e => {
  // stesso debounce (140 ms) già usato dal glossario: coerenza interna
  clearTimeout(_searchDeb);
  const raw = e.target.value;
  _searchDeb = setTimeout(() => runSearch(raw.trim().toLowerCase()), 140);
});
// Invio = vai al primo risultato: la ricerca si usa da tastiera (F, digiti,
// Invio) senza dover tabbare sui risultati
$('#sinput').addEventListener('keydown', e => {
  if (e.key !== 'Enter') return;
  const f = document.querySelector('#sres button');
  if (f) { e.preventDefault(); f.click(); }
});
function runSearch(q) {
  const res = $('#sres') || sbox;   // se manca #sres (cache), degrada su sbox
  res.innerHTML = '';
  if (q.length < 2) return;
  let hits = 0;
  for (let k = 0; k < SEARCH_IDX.length && hits < 8; k++) {
    const e = SEARCH_IDX[k];
    if (e.hay.includes(q)) {
      hits++;
      const btn = el('button', null, String(e.i + 1).padStart(2, '0') + ' · ' + e.icon + ' ' + e.title);
      btn.onclick = () => { go(e.i); res.innerHTML = ''; chiudiSearch(); };
      res.appendChild(btn);
    }
  }
  if (!hits) res.appendChild(el('div', 'nores', 'Nessun risultato'));
  else unlockBadge('esploratore');
}
// ------------------------------------------------------------ stampa / PDF
function printLesson() {
  const esc = escHtml;   // unica implementazione (vedi helper DOM)
  const printHead = (cls, txt) => '<' + cls + '>' + esc(txt) + '</' + cls + '>';
  let body = '';
  slides.forEach((s, i) => {
    body += '<div class="sl">';
    body += printHead('h2', (i + 1) + '. ' + (s.icon ? s.icon + ' ' : '') + (s.title || ''));
    (s.blocks || []).forEach(b => {
      if (b.callout) body += '<div class="call">' + esc(b.callout) + '</div>';
      else if (b.h1) body += printHead('h3', b.h1);
      else if (b.h2) body += printHead('h4', b.h2);
      else if (b.p) body += '<p>' + esc(b.p) + '</p>';
      else if (b.quote) body += '<blockquote>' + esc(b.quote) + (b.attr ? ' <i>— ' + esc(b.attr) + '</i>' : '') + '</blockquote>';
      else if (b.list) body += '<ul>' + b.list.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>';
      else if (b.quiz) body += '<p><b>Quiz:</b> ' + esc(b.quiz.q) + '<br><i>Risposta: '
        + esc(((b.quiz.opts || []).filter(o => o.ok).map(o => o.t).join(' | ') || '-')) + '</i></p>';
      else if (b.vf) body += '<p><b>Vero o falso:</b></p><ul>' + b.vf.map(v2 => '<li>' + esc(v2.t)
        + ' — <i>' + (v2.ok ? 'Vero' : 'Falso') + '</i></li>').join('') + '</ul>';
      else if (b.compila) body += '<p><b>Compila:</b> ' + b.compila.map(c2 => esc(c2.frase).replace(/___/g, '<u>' + esc(c2.risposta || '…') + '</u>')).join(' · ') + '</p>';
      else if (b.classifica) body += (b.classifica.cats || []).map((cat, ci) =>
        '<p><b>' + esc(cat) + ':</b> '
        + (((b.classifica.items || []).filter(i2 => i2.cat === ci).map(i2 => esc(i2.t)).join(', ')) || '-')
        + '</p>').join('');
      else if (b.seq) body += '<p><b>Sequenza:</b> ' + esc((b.seq.passi || []).join(' → ')) + '</p>';
      else if (b.flashcards) body += '<p><b>Flashcards:</b></p><ul>'
        + (b.flashcards.cards || []).map(c2 => '<li><b>' + esc(c2.t) + '</b>: ' + esc(c2.d) + '</li>').join('') + '</ul>';
      else if (b.glossario) body += '<p><b>Glossario:</b></p>' + (b.glossario.groups || []).map(gr =>
        '<p><i>' + esc(gr.modulo || 'Modulo') + '</i></p><ul>'
        + ((gr.terms || []).map(t2 => '<li><b>' + esc(t2.t) + '</b>: ' + esc(t2.d) + '</li>').join('')) + '</ul>').join('');
      else if (b.match) body += '<p><b>Abbinamenti:</b></p><ul>' + (b.match.pairs || []).map(pr =>
        '<li><b>' + esc(pr.term || '') + '</b> — ' + esc(pr.def || '') + '</li>').join('') + '</ul>';
      else if (b.scenario) body += '<p><b>Cosa faresti?</b> ' + esc(b.scenario.situazione || '') + '</p><ul>'
        + (b.scenario.opts || []).map(o => '<li>' + esc(o.t || '')
          + (o.ok ? ' <i>(risposta corretta)</i>' : '')
          + (o.fb ? ' — <i>' + esc(o.fb) + '</i>' : '') + '</li>').join('') + '</ul>';
      else if (b.errore) body += '<p><b>Trova l\'errore:</b> ' + esc(b.errore.brano || '') + '</p>'
        + '<p><i>Correzione: ' + esc(b.errore.correzione || '') + '</i></p>';
      else if (b.workbook) body += '<p><b>Quaderno:</b></p><ul>' + (b.workbook || []).map(w =>
        '<li>' + esc(w.q || '') + ' <i>(parole chiave: ' + esc(w.k || '') + ')</i></li>').join('') + '</ul>';
      else if (b.multi) body += '<p><b>Più risposte corrette:</b> ' + esc(b.multi.q || '') + '</p><ul>'
        + (b.multi.opts || []).map(o => '<li>' + esc(o.t || '')
          + (o.ok ? ' <i>(corretta)</i>' : '') + '</li>').join('') + '</ul>';
      else if (b.intruso) body += '<p><b>Trova l\'intruso:</b> ' + esc(b.intruso.instr || '') + '</p><ul>'
        + (b.intruso.items || []).map((x, k) => '<li>' + esc(x)
          + (k === b.intruso.ok ? ' <i>(intruso)</i>' : '') + '</li>').join('') + '</ul>';
      else if (b.invertita) body += '<p><b>Trova la domanda:</b> ' + esc(b.invertita.instr || '')
        + '</p><blockquote>' + esc(b.invertita.risposta || '') + '</blockquote><ul>'
        + (b.invertita.opts || []).map(o => '<li>' + esc(o.t || '')
          + (o.ok ? ' <i>(domanda corretta)</i>' : '') + '</li>').join('') + '</ul>';
      else if (b.sondaggio) body += '<p><b>La tua opinione:</b> ' + esc(b.sondaggio.q || '') + '</p><ul>'
        + (b.sondaggio.opts || []).map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>'
        + (b.sondaggio.riflessione ? '<p><i>Riflessione: ' + esc(b.sondaggio.riflessione) + '</i></p>' : '');
      else if (b.img && /^data:image\//i.test(b.img.src || ''))
        body += '<p><img alt="" loading="lazy" decoding="async" style="max-width:100%" src="' + esc(b.img.src) + '"></p>';
    });
    if (s.narration) body += '<p><i>Spiegazione:</i> ' + esc(s.narration) + '</p>';
    body += '</div>';
  });
  const w = window.open('', '_blank');
  if (!w) { chipMsg('Il browser ha bloccato la finestra di stampa: consenti i popup per questa pagina.'); return; }
  // il titolo della LEZIONE, non quello della scheda: render() lo cambia in
  // "N/M · titolo slide", quindi la versione stampabile usciva col titolo sbagliato
  const escTitle = escHtml(data.titolo || document.title);
  w.document.write('<!DOCTYPE html><html lang="it"><head><meta charset="utf-8">'
    + '<meta name="viewport" content="width=device-width, initial-scale=1">'
    + '<title>' + escTitle + ' — versione stampabile</title><style>'
    + 'body{font-family:"Segoe UI",system-ui,sans-serif;padding:34px 30px;color:#0e1726;max-width:820px;margin:auto;line-height:1.55}'
    + 'h1,h2,h3,h4{font-family:Georgia,"Times New Roman",serif;font-weight:700}'
    + 'h1{font-size:28px;letter-spacing:0;border-bottom:2px solid #2b50e0;padding-bottom:10px}'
    + 'h2{font-size:18px;margin:22px 0 6px;border-left:3px solid #2b50e0;padding-left:10px}'
    + 'h3{font-size:16px}h4{font-size:15px}.sl{page-break-inside:avoid;margin-bottom:12px}'
    + '.call{display:inline-block;font-size:11px;color:#2b50e0;font-weight:700;text-transform:uppercase;letter-spacing:.08em;border:1px solid #bcc8da;background:#e4eaf5;border-radius:999px;padding:3px 9px;margin-bottom:6px}'
    + 'blockquote{border-left:3px solid #2b50e0;margin:8px 0;padding:6px 14px;color:#44546c;font-style:italic;background:#edf1f7}'
    + 'td,th,li,p{font-size:13.5px;line-height:1.55}img{max-width:100%;border-radius:10px}'
    + '.noprint button{background:#2b50e0;color:#fff;border:none;border-radius:10px;padding:10px 18px;font-size:14px;font-weight:700;cursor:pointer;box-shadow:none}'
    + '@media print{.noprint{display:none}body{padding:0}}'
    + '</style></head><body><h1>' + escTitle + '</h1>' + body
    + '<p class="noprint"><button onclick="window.print()">Stampa / Salva come PDF</button></p>'
    + '<script>setTimeout(function(){window.print()},400)<\/script></body></html>');
  w.document.close();
}
const _bPrnt = _safe('btnPrint');
if (_bPrnt) _bPrnt.onclick = printLesson;
const _bPrev = _safe('btnPrev');
if (_bPrev) _bPrev.onclick = () => (lessonMode === 'exam' ? goExam(-1) : go(cur - 1));
const _bNext = _safe('btnNext');
// Vero se `el` si vede già dentro `box` (o nella finestra, se box manca).
function _inVista(el, box) {
  if (!el || !el.getBoundingClientRect) return false;
  const r = el.getBoundingClientRect();
  const b = box && box.getBoundingClientRect ? box.getBoundingClientRect() : null;
  const alto = b ? Math.max(b.top, 0) : 0;
  const basso = b ? Math.min(b.bottom, window.innerHeight || b.bottom)
    : (window.innerHeight || document.documentElement.clientHeight || 0);
  return r.top >= alto - 2 && r.top <= basso - 40;
}
// Alla fine del percorso il pulsante "Vedi risultati" deve portare al
// riepilogo. Su iPhone si scorre la PAGINA (il layer mobile 48 toglie lo
// scorrimento interno di #stage, che Safari iOS si fermava prima del
// riepilogo); sul desktop resta #stage. Si sceglie il contenitore che scorre
// davvero e sul tattile si salta subito, perché Safari iOS ignora o ferma a
// metà lo scorrimento fluido su un contenitore annidato.
function vaiAlRiepilogo() {
  const stage = _btn('stage');
  const box = _btn('slide');
  let fin = document.querySelector('#slide .fin') || document.querySelector('.fin');
  if (!fin && box && cur === LAST) {
    try { fin = finishPanel(); if (fin) box.appendChild(fin); } catch (e) {}
  }
  if (!fin) return;
  const usaStage = !!(stage && stage.scrollHeight > stage.clientHeight + 4);
  const scroller = document.scrollingElement || document.documentElement;
  const top = usaStage
    ? Math.max(0, stage.scrollTop + fin.getBoundingClientRect().top
        - stage.getBoundingClientRect().top - 10)
    : Math.max(0, (window.pageYOffset || scroller.scrollTop || 0)
        + fin.getBoundingClientRect().top - 10);
  const tattile = !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
  let smooth = false;
  if (!tattile && !REDUCED_MOTION && 'scrollBehavior' in document.documentElement.style) {
    try {
      if (usaStage && typeof stage.scrollTo === 'function') {
        stage.scrollTo({ top: top, behavior: REDUCED_MOTION ? 'auto' : 'smooth' });
        smooth = true;
      } else if (!usaStage && typeof window.scrollTo === 'function') {
        window.scrollTo({ top: top, behavior: 'smooth' });
        smooth = true;
      }
    } catch (e) { smooth = false; }
  }
  if (!smooth) {
    if (usaStage) stage.scrollTop = top;
    else window.scrollTo(0, top);
  }
  // Rete di sicurezza: se dopo mezzo secondo il riepilogo non si vede ancora
  // (e l'utente non ha toccato nulla), salto diretto con scrollIntoView,
  // senza scorrimento fluido (quello sì parte su iOS).
  let toccato = false;
  const segna = () => { toccato = true; };
  document.addEventListener('touchstart', segna, { passive: true, once: true });
  document.addEventListener('wheel', segna, { passive: true, once: true });
  setTimeout(() => {
    if (toccato || _inVista(fin, usaStage ? stage : null)) return;
    try {
      // scrollIntoView eredita scroll-behavior:smooth dal CSS: forziamo un
      // salto netto, affidabile anche sotto tempo virtuale di Chrome/iOS.
      const _sb = document.documentElement.style.scrollBehavior;
      document.documentElement.style.scrollBehavior = 'auto';
      fin.scrollIntoView();
      document.documentElement.style.scrollBehavior = _sb;
    } catch (e) {
      if (usaStage) stage.scrollTop = top;
      else window.scrollTo(0, top);
    }
  }, 500);
}
function vaiAvanti() {
  if (lessonMode === 'exam' && !examDone) { if (cur === LAST) finishExam(); else goExam(1); }
  else if (cur < LAST) go(cur + 1);
  else vaiAlRiepilogo();
}
if (_bNext) _bNext.onclick = vaiAvanti;
document.addEventListener('keydown', e => {
  const tag = (e.target && e.target.tagName) || '';
  const inField = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';
  if (FOCUS) {
    // In focus resta solo il percorso dell'attività: niente scorciatoie di
    // ricerca/esame; la navigazione resta limitata alle slide condivise.
    if (e.key === 'Escape') {
      if (document.documentElement.classList.contains('calm')) vaiConcentrazione(false);
      const kb = _btn('kbd'); if (kb) kb.classList.remove('open');
      const nb = _btn('nmbox'); if (nb) nb.hidden = true;
    }
    else if (e.key === 'ArrowRight' && !inField) {
      if (cur < LAST) { go(cur + 1); e.preventDefault(); }
    }
    else if (e.key === 'ArrowLeft' && !inField && cur > FOCUS_STOP) {
      go(cur - 1); e.preventDefault();
    }
    else if ((e.key === 'z' || e.key === 'Z') && !inField
             && !e.ctrlKey && !e.metaKey && !e.altKey) {
      // gli strumenti di accessibilità restano attivi anche nel percorso
      // focus: prima Z e alto contrasto erano ignorati qui
      e.preventDefault(); cycleZoom();
    }
    else if (e.ctrlKey && e.altKey && (e.key === 't' || e.key === 'T')) {
      e.preventDefault(); toggleContrast();
    }
    return;
  }
  if (e.key === 'ArrowRight' && !inField) { go(cur + 1); e.preventDefault(); }
  else if (e.key === 'ArrowLeft' && !inField) { go(cur - 1); e.preventDefault(); }
  else if (e.key === 'Home' && !inField) { go(0); e.preventDefault(); }
  else if (e.key === 'End' && !inField) { go(LAST); e.preventDefault(); }
  else if (e.key === '?' || (e.shiftKey && e.key === '/')) {
    const kb = _btn('kbd'); if (kb) kb.classList.toggle('open');
  }
  else if (e.key === 'p' || e.key === 'P') {
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    e.preventDefault();
    printLesson();
  }
  else if (e.key === 'f' || e.key === 'F') {
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    const bs = _btnSearch;
    if (bs && bs.onclick) bs.onclick();
  }
  else if ((e.key === 'z' || e.key === 'Z') && !inField && !e.ctrlKey && !e.metaKey && !e.altKey) {
    // Z: stesso ciclo del bottone A (normale → grande → più grande → massimo)
    e.preventDefault();
    cycleZoom();
  }
  else if (e.key === 's' || e.key === 'S') {
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    e.preventDefault();
    // durante il ripasso: S passa alla segnalata successiva, alla fine conclude
    if (RIPASSO.length) {
      if (RIPASSO_POS < RIPASSO.length - 1) { go(RIPASSO[RIPASSO_POS + 1]); return; }
      RIPASSO = []; RIPASSO_POS = 0;
      try { localStorage.setItem(DATA_KEY + '-ripasso', String(Date.now())); } catch (e) {}
      const chip = _btn('rvw');
      if (chip) {
        chip.hidden = false;
        chip.textContent = '🎉 ripasso finito! riprova tra 3 giorni';
        clearTimeout(chip._t);
        chip._t = setTimeout(() => { chip.hidden = true; }, 3200);
      }
      return;
    }
    review.has(cur) ? unmarkReview(cur) : markReview(cur);
    if (review.has(cur)) unlockBadge('ripasso');
    const chip = _btn('rvw');
    if (chip) {
      chip.hidden = false;
      chip.textContent = review.has(cur) ? 'segno rimosso' : '🔖 da rivedere';
      clearTimeout(chip._t);
      chip._t = setTimeout(() => { chip.hidden = true; }, 1800);
    }
  }
  else if ((e.ctrlKey && e.altKey && (e.key === 't' || e.key === 'T'))) {
    e.preventDefault(); toggleContrast();
  }
  else if ((e.key === 'o' || e.key === 'O') && !inField) {
    const bo = _btn('btnOverview');
    if (bo) bo.click();
  }
  else if ((e.key === 'n' || e.key === 'N') && !inField) {
    vaiProssimaAttivita();
  }
  else if ((e.key === 'c' || e.key === 'C') && !inField) {
    vaiConcentrazione();
  }
  else if (e.key === 'u' || e.key === 'U') {
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    e.preventDefault();
    const box = _btn('nmbox');
    if (box) { box.hidden = !box.hidden; const inp = _btn('nminput'); if (inp && !box.hidden) inp.focus(); }
  }
  else if (e.key === 'Escape') {
    if (document.documentElement.classList.contains('calm')) vaiConcentrazione(false);
    const kb = _btn('kbd'); if (kb) kb.classList.remove('open');
    const ovb = _btn('ovbox'); if (ovb) ovb.hidden = true;
    chiudiSearch();
    const nb = _btn('nmbox'); if (nb) nb.hidden = true;
  }
});

// --- ripristino esame in corso + sonda storage -------------------------
// Se lo studente chiude durante l'esame e riapre, l'esame salvato riprende
// (stesso ordine, stesso cronometro): senza, sembrava "ricomincia da zero".
try {
  const ex = SAVED_PROG && SAVED_PROG.exam;
  if (!FOCUS && ex && Array.isArray(ex.order) && ex.order.length
      && ex.order.every(function (i) { return Number.isInteger(i) && i >= 0 && i < slides.length; })) {
    examOrder = ex.order.slice();
    examPos = Number.isInteger(ex.pos) ? Math.max(0, Math.min(examOrder.length - 1, ex.pos)) : 0;
    setLessonMode('exam');
    const banner = _safe('examBanner');
    if (ex.done || !(Number.isInteger(ex.endsAt) && ex.endsAt > Date.now())) {
      examDone = true;
      if (banner) { banner.hidden = false; banner.textContent = 'Esame terminato. Il punteggio è disponibile nel riepilogo.'; }
    } else {
      examEndsAt = ex.endsAt;
      const timer = _safe('examTimer');
      if (timer) timer.hidden = false;
      if (banner) { banner.hidden = false; banner.textContent = 'Esame: un tentativo, ordine casuale e feedback nascosto fino alla fine.'; }
      _examClock(fmtExam(examEndsAt - Date.now()));
      if (examTimer) clearInterval(examTimer);
      examTimer = setInterval(function () {
        const left = examEndsAt - Date.now();
        _examClock(fmtExam(left));
        if (left <= 0 && !examDone) finishExam();
      }, 1000);
    }
  }
} catch (e) {}
// Sonda: se il browser rifiuta del tutto lo storage (contesti bloccati),
// avvisiamo una volta sola invece di far perdere le risposte in silenzio.
try {
  localStorage.setItem('lesson-probe', '1');
  localStorage.removeItem('lesson-probe');
} catch (e) {
  setTimeout(function () {
    try { chipMsg('Nota: questo browser non salva i progressi. Per conservare le risposte, apri la lezione in Safari o Chrome.', 6000); } catch (e2) {}
  }, 1500);
}
if (FOCUS) {
  // Percorso "solo attività": si parte dalla slide dell'attività e si può
  // proseguire (Avanti/Indietro, quiz) senza mai risalire prima di
  // quella slide né saltare altrove. Il riepilogo finale resta visibile.
  document.documentElement.dataset.focus = '1';
  try {
    const st = document.getElementById('map'); if (st) st.style.display = 'none';
    const pb = document.getElementById('pbar'); if (pb) pb.style.display = 'none';
    ['btnSearch', 'btnModeExam'].forEach(id => {
      const b = document.getElementById(id); if (b) b.style.display = 'none';
    });
    const dots = document.getElementById('dots');
    if (dots) dots.innerHTML = '<span class="stlab">🎯 Attività: si prosegue fino in fondo</span>';
    const chip = document.getElementById('prog');
    if (chip) chip.textContent = '🎯 Attività ' + (focusAct + 1) + ' / ' + slides.length;
  } catch (e) {}
  // Niente salti fuori dal percorso: Avanti/Indietro restano nel range
  // [focusAct .. ultima slide], quindi l'attività si svolge per intero.
  const _origGo = go;
  go = function(i) { _origGo(Math.max(FOCUS_STOP, Math.min(LAST, i))); };
  // la barra dei moduli porta agli altri moduli: nel percorso non serve
  const _origRender = render;
  render = function(i) {
    _origRender(i);
    try { document.querySelectorAll('.modnav').forEach(n => n.remove()); } catch (e) {}
  };
  go(focusAct);
} else if (cur > 0) {
  render(cur);
  // Ripresa a metà percorso: avviso chiaro e revocabile, così la prima
  // pagina resta sempre raggiungibile con un clic (e non sembra "sparita").
  const rip = document.createElement('div');
  rip.className = 'resume-bar';
  rip.setAttribute('role', 'status');
  const lbl = document.createElement('span');
  lbl.textContent = '⏵ Ripresa dalla slide ' + (cur + 1) + ' di ' + slides.length;
  const daCapo = document.createElement('button');
  daCapo.className = 'btn primary';
  daCapo.textContent = '⏮ Ricomincia dall\'inizio';
  daCapo.onclick = () => { go(0); rip.remove(); };
  const chiudi = document.createElement('button');
  chiudi.className = 'btn';
  chiudi.textContent = '✕';
  chiudi.setAttribute('aria-label', 'Chiudi avviso di ripresa');
  chiudi.onclick = () => rip.remove();
  rip.appendChild(lbl); rip.appendChild(daCapo); rip.appendChild(chiudi);
  document.body.appendChild(rip);
  setTimeout(() => { if (rip.parentNode) rip.remove(); }, 10000);
  } else {
    render(cur);   // percorso normale, prima slide
  }
  paintMap();    // mappa del percorso alla prima apertura

// ------------------------------------------------------------ superficie di test
// Esposta VOLUTAMENTE, come già fatto per LOG e review. Serve ai test per
// verificare la logica di valutazione (denominatore fisso, soglia d'esame,
// ordine stabile delle opzioni) che prima non aveva alcuna copertura: sono
// cambiamenti che incidono sui voti dello studente, e un errore lì non si vede
// guardando la pagina. Utile anche in console per il docente.
Object.defineProperty(window, 'LESSON_STATE', {
  get: function () {
    return { results: results, cur: cur, slides: slides, activeIdx: activeIdx,
             review: review, STREAK: STREAK, LOG: LOG, lessonMode: lessonMode };
  }
});
window.LESSON_API = {
  scoreMetrics: scoreMetrics, examMetrics: examMetrics, examIdx: examIdx,
  grade: grade, attempted: attempted, stableOrder: stableOrder,
  shuffleOpts: shuffleOpts, renderBlock: renderBlock,
  paintScore: paintScore, paintDots: paintDots, go: go,
  buildExport: buildExport, buildProgress: buildProgress,
  slideHaAttivita: slideHaAttivita,
};
