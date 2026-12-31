# -*- coding: utf-8 -*-
"""Livrea condivisa dai report (lezione e classe).

I due report erano due documenti con lo stesso impianto grafico copiato in
due stringhe Python: un restyling toccava un file e lasciava l'altro
indietro. Qui c'e' un solo foglio, in livrea del pannello: superfici a
livelli, gradiente del marchio, tabelle leggibili anche in stampa.

Il tema segue la preferenza del sistema (chiaro/scuro): il report viene
aperto dal docente sul suo PC, non c'e' un interruttore da sincronizzare.
In stampa i colori tornano sempre su carta bianca.
"""
import html

REPORT_CSS = """
:root{
  color-scheme:light dark;
  /* Restyling 100 "Rinascita": carta avorio e inchiostro di seppia. */
  --d0:#f7f1e2; --card:#fffdf5; --card2:#f4ead3;
  --ink:#2a2010; --ink2:#6d5d3d; --hair:#e3d5b4;
  --accent:#e5566f; --accent2:#ff8a3d; --accent-text:#b02542;
  --ok:#0b6b39; --warn:#8a5a00;
  --brand:linear-gradient(135deg,var(--accent),var(--accent2));
  --wash:rgba(229,86,111,.08);
  --wash:color-mix(in srgb,var(--accent) 8%,transparent);
  --shadow:0 2px 14px rgba(96,70,24,.12);
  --r:14px;
  --font:'Segoe UI Variable Text','Segoe UI Variable Display','Segoe UI',system-ui,-apple-system,sans-serif;
}
@media (prefers-color-scheme:dark){:root{
  --d0:#1a150d; --card:#221a10; --card2:#302514;
  --ink:#f8f0df; --ink2:#c4b493; --hair:#40341f;
  --accent-text:#ffab91; --ok:#57d38c; --warn:#ffc46b;
  --shadow:0 2px 16px rgba(0,0,0,.45);
}}
*{box-sizing:border-box}
body{
  margin:0 auto;max-width:860px;padding:32px 22px 56px;
  font-family:var(--font);font-size:15px;line-height:1.55;color:var(--ink);
  background:var(--d0);
  background-image:radial-gradient(760px 380px at 8% -12%,var(--wash),transparent 70%);
  background-repeat:no-repeat;
  -webkit-font-smoothing:antialiased;
  transition:background-color .3s ease,color .3s ease;
}
.top{display:flex;align-items:center;gap:14px;margin:0 0 20px;
  padding:16px 18px;border:1px solid var(--hair);border-radius:var(--r);
  background:var(--card2);
  background:linear-gradient(120deg,color-mix(in srgb,var(--accent) 15%,var(--card)),var(--card) 65%);
  box-shadow:var(--shadow)}
.mk{flex:0 0 auto;width:40px;height:40px;border-radius:12px;background:var(--brand);
  display:grid;place-items:center;color:#fff;
  box-shadow:0 6px 18px rgba(229,86,111,.30);
  box-shadow:0 6px 18px color-mix(in srgb,var(--accent) 35%,transparent)}
.mk svg{width:24px;height:24px}
.head{min-width:0}
h1{font-size:24px;line-height:1.15;margin:0;letter-spacing:-.02em}
.sub{margin:3px 0 0;color:var(--ink2);font-size:13px}
h2{font-size:16px;margin:28px 0 10px;padding-left:10px;letter-spacing:-.01em;
  border-left:4px solid var(--accent)}
p,li{font-size:14px}
a{color:var(--accent-text);font-weight:700;text-decoration-thickness:1.5px;
  text-underline-offset:2px}
a:hover{text-decoration-thickness:3px}
.stato{display:inline-flex;align-items:center;gap:8px;margin:0 0 16px;
  padding:8px 14px;border-radius:999px;font-size:13.5px;font-weight:700;
  color:var(--ok);border:1px solid var(--ok);background:rgba(11,107,57,.10);
  border:1px solid color-mix(in srgb,var(--ok) 45%,var(--hair));
  background:color-mix(in srgb,var(--ok) 12%,var(--card))}
.stato.warn{color:var(--warn);border-color:var(--warn);background:rgba(138,90,0,.10);
  border-color:color-mix(in srgb,var(--warn) 50%,var(--hair));
  background:color-mix(in srgb,var(--warn) 14%,var(--card))}
.tablewrap{overflow-x:auto;border-radius:var(--r);box-shadow:var(--shadow)}
table{border-collapse:collapse;width:100%;background:var(--card)}
th,td{padding:9px 13px;text-align:left;font-size:13.5px;
  border-bottom:1px solid var(--hair);overflow-wrap:anywhere}
tbody tr:last-child td{border-bottom:0}
thead th{background:linear-gradient(90deg,var(--accent),var(--accent2));
  color:#1b1226;font-size:11.5px;text-transform:uppercase;letter-spacing:.06em}
tbody tr:nth-child(even){background:var(--card2)}
tbody tr:hover{background:var(--card2);
  background:color-mix(in srgb,var(--accent) 7%,var(--card))}
td b{color:var(--accent-text)}
.note{font-size:13px;color:var(--ink2);max-width:75ch}
.statgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
  gap:10px;margin:0 0 6px}
.stat{padding:12px 14px;border:1px solid var(--hair);border-radius:var(--r);
  background:linear-gradient(180deg,var(--card2),var(--card))}
.stat .k{display:block;font-size:11.5px;text-transform:uppercase;
  letter-spacing:.06em;color:var(--ink2)}
.stat b{display:block;margin-top:3px;font-size:19px;letter-spacing:-.01em}
.foot{margin-top:28px;padding-top:14px;border-top:1px solid var(--hair);
  color:var(--ink2);font-size:13px}
ul{padding-left:22px}
::selection{background:rgba(229,86,111,.25)}
::selection{background:color-mix(in srgb,var(--accent) 28%,transparent)}
a:focus-visible{outline:2px solid var(--ink);outline-offset:2px;border-radius:4px}
/* ---- restyling 67 — Luce & Vetro --------------------------------------- */
body{
  max-width:900px;padding:36px 24px 64px;line-height:1.6;
  background-color:var(--d0);
  background-image:
    radial-gradient(820px 420px at 8% -12%,rgba(229,86,111,.12),transparent 70%),
    radial-gradient(720px 420px at 104% 0%,rgba(255,138,61,.10),transparent 72%);
}
.top{
  gap:15px;margin-bottom:24px;padding:18px 20px;border-radius:20px;
  border-color:rgba(148,163,184,.22);
  box-shadow:0 16px 36px rgba(28,50,95,.12),0 1px 0 rgba(255,255,255,.5) inset;
}
.mk{width:46px;height:46px;border-radius:14px;box-shadow:0 8px 22px rgba(229,86,111,.36)}
.mk svg{width:26px;height:26px}
h1{font-size:26px;letter-spacing:-.03em}
.sub{font-size:12px;letter-spacing:.08em;text-transform:uppercase;font-weight:700;margin-top:4px}
h2{
  font-size:17px;margin:32px 0 12px;padding:8px 0 8px 14px;
  border-left:4px solid var(--accent);border-radius:0 12px 12px 0;
  letter-spacing:-.015em;
  background:linear-gradient(90deg,rgba(229,86,111,.08),transparent 70%);
}
p,li{font-size:14px;line-height:1.66}
.stato{gap:9px;padding:9px 16px;border-radius:999px;box-shadow:0 6px 18px rgba(11,107,57,.10)}
.stato::before{content:'';width:8px;height:8px;border-radius:50%;background:currentColor}
.tablewrap{
  border:1px solid rgba(148,163,184,.24);border-radius:18px;
  box-shadow:0 14px 34px rgba(28,50,95,.10);background:var(--card);
}
th,td{padding:11px 14px}
thead th{font-size:11px;letter-spacing:.09em}
tbody tr{transition:background .15s ease}
.statgrid{gap:12px;margin-bottom:10px}
.stat{
  position:relative;overflow:hidden;padding:15px 16px;border-radius:16px;
  border-color:rgba(148,163,184,.24);
  box-shadow:0 10px 24px rgba(28,50,95,.08);
}
.stat::before{
  content:'';position:absolute;left:0;top:0;right:0;height:3px;
  background:var(--brand);
}
.stat .k{font-size:11px;letter-spacing:.09em}
.stat b{margin-top:6px;font-size:22px;letter-spacing:-.02em}
.note{
  max-width:none;padding:13px 16px;border-radius:14px;line-height:1.6;
  border:1px solid rgba(148,163,184,.24);
  background:linear-gradient(180deg,var(--card2),var(--card));
}
.foot{margin-top:34px;padding-top:16px;border-top:1px solid rgba(148,163,184,.24);
  font-size:12px;letter-spacing:.01em}
@media (max-width:640px){
  body{padding:26px 16px 48px}
  .top{padding:14px 15px;border-radius:17px}
  .mk{width:40px;height:40px;border-radius:12px}
  h1{font-size:22px}
  h2{font-size:16px;margin-top:26px}
  .statgrid{grid-template-columns:repeat(auto-fit,minmax(132px,1fr))}
}
@media print{
  .top{box-shadow:none!important;background:var(--card)!important;border-color:var(--hair)!important}
  .stat{box-shadow:none!important;border-color:#ccc!important}
  .note{border-color:#ccc!important;background:#fff!important}
}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
@page{margin:14mm}
@media print{
  :root{color-scheme:light;
    --d0:#fff; --card:#fff; --card2:#f7f9fe; --ink:#111; --ink2:#555;
    --hair:#ddd; --shadow:none; --wash:transparent;
    --ok:#0b6b39; --warn:#8a5a00; --accent-text:#b02542}
  body{max-width:none;padding:0;background:#fff;background-image:none}
  .top{background:var(--card);border:none;border-bottom:1px solid var(--hair);
    border-radius:0;padding:0 0 14px;box-shadow:none}
  .tablewrap{overflow:visible;box-shadow:none}
  tbody tr{break-inside:avoid}
  thead th{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  a{color:inherit;text-decoration:underline}
}

/* ---- restyling 68 — Orizzonte ------------------------------------------ */
/* Fascia del marchio in cima alla testata, sfondo a due luci, pallino di
   stato. Riusa i token e le superfici del livello 67. */
body{
  padding:38px 26px 68px;
  background-color:var(--d0);
  background-image:
    linear-gradient(180deg,var(--card2) 0,var(--d0) 300px),
    radial-gradient(840px 440px at 8% -12%,rgba(229,86,111,.12),transparent 70%),
    radial-gradient(740px 440px at 104% 0%,rgba(255,138,61,.10),transparent 72%);
}
.top{
  position:relative;overflow:hidden;
  padding:20px 22px;border-radius:24px;border-color:rgba(148,163,184,.24);
  box-shadow:0 20px 46px rgba(28,50,95,.14),inset 0 1px 0 rgba(255,255,255,.5);
}
.top::before{
  content:'';position:absolute;left:0;top:0;right:0;height:4px;
  background:var(--brand);
}
.stato::before{content:'';width:8px;height:8px;border-radius:50%;background:currentColor}
@media (max-width:640px){
  body{padding:26px 15px 50px}
  .top{padding:16px;border-radius:19px}
}
@media print{
  body{padding:0;background:#fff;background-image:none}
  .top{
    overflow:visible;padding:0 0 14px;border-radius:0;border:none;
    border-bottom:1px solid var(--hair);
    box-shadow:none!important;background:var(--card)!important;
  }
  .top::before{display:none}
}

/* ---- restyling 69 — Faro ----------------------------------------------- */
/* Trave diagonale, fascia del marchio piu' netta, titoli con filo corto.
   Stesso foglio chiaro/scuro, con reset di stampa in coda. */
body{
  padding:34px 26px 64px;
  background-color:var(--d0);
  background-image:
    linear-gradient(118deg,transparent 0 55%,rgba(28,50,95,.025) 55% 55.4%,transparent 55.4%),
    linear-gradient(180deg,var(--card2) 0,var(--d0) 280px),
    radial-gradient(760px 420px at 10% -10%,rgba(229,86,111,.10),transparent 70%),
    radial-gradient(680px 400px at 104% 0,rgba(255,138,61,.10),transparent 72%);
}
.top{
  padding:18px 20px;border-radius:20px;
  box-shadow:0 16px 38px rgba(28,50,95,.13),inset 0 1px 0 rgba(255,255,255,.5);
}
.top::before{right:auto;width:124px;border-radius:0 0 4px 0}
.stato{gap:9px}
h2{
  margin:26px 0 9px;padding:5px 0 5px 12px;
  border-left-width:3px;border-radius:0 8px 8px 0;
}
.note{border-radius:12px}
.stat{border-radius:14px}
@media (max-width:640px){
  body{padding:24px 15px 48px}
  .top{padding:15px;border-radius:17px}
  h2{margin-top:24px}
}
@media print{
  body{padding:0;background:#fff;background-image:none}
  .top{
    padding:0 0 14px;border-radius:0;border:none;
    border-bottom:1px solid var(--hair);
    box-shadow:none!important;background:var(--card)!important;
  }
  .top::before{display:none}
  h2{margin:20px 0 8px;padding:4px 0 4px 10px;border-radius:0;background:none!important}
}

/* ---- restyling 77 — Inchiostro ----------------------------------------- */
/* Stessa identità editoriale di player, pannello e hub: titoli con grazie,
   carta piatta, filetti d'accento. Nessun token nuovo. */
body{
  padding:32px 24px 62px;
  background-color:var(--d0);
  background-image:linear-gradient(180deg,var(--card2) 0,var(--d0) 260px);
}
.top{
  padding:18px 20px;border-radius:12px;border:1px solid var(--hair);
  border-bottom:2px solid var(--accent);
  background:var(--card);box-shadow:none;
}
.top::before{display:none}
h1{font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;font-size:27px;letter-spacing:0}
h2{
  margin:30px 0 10px;padding:0 0 6px;border-left:0;border-bottom:1px solid var(--hair);
  border-radius:0;font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;
  font-size:21px;letter-spacing:0;background:none;
}
thead th{
  background:var(--card2);color:var(--ink2);
  border-bottom:2px solid var(--accent);letter-spacing:.12em;font-weight:800;
}
.tablewrap{border-radius:10px;border:1px solid var(--hair);box-shadow:none}
.stat{
  border-radius:8px;border:1px solid var(--hair);border-top:2px solid var(--accent);
  background:var(--card);box-shadow:none;
}
.stat::before{display:none}
.stat b{font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;font-size:23px;letter-spacing:0}
.note{
  border-radius:8px;border:1px solid var(--hair);border-left:3px solid var(--accent);
  background:var(--card2);box-shadow:none;
}
.stato{border-radius:8px;box-shadow:none}
.foot{margin-top:32px;border-top:1px solid var(--hair)}
@media (max-width:640px){
  body{padding:24px 15px 46px}
  .top{padding:15px;border-radius:10px}
  h2{font-size:19px;margin-top:26px}
}
@media print{
  body{padding:0;background:#fff;background-image:none}
  .top{
    padding:0 0 12px;border-radius:0;border:none;border-bottom:2px solid var(--accent);
    box-shadow:none!important;background:var(--card)!important;
  }
  .top::before{display:none}
  h2{margin:20px 0 8px;padding:0 0 4px;border-radius:0;border-left:0;border-bottom:1px solid var(--hair);background:none!important}
  thead th{background:var(--card2)!important;color:var(--ink)!important;border-bottom:2px solid var(--accent)!important}
  .stat,.note,.tablewrap{border-radius:0;box-shadow:none!important}
}

/* ---- restyling 78 — Inchiostro, finiture ------------------------------- */
li::marker{color:var(--accent)}
h2 + p{margin-top:0}
.foot a{color:var(--accent-text)}
@media print{
  li::marker{color:#111}
}

/* ---- restyling 82 — Carta ----------------------------------------------- */
html{font-kerning:normal;text-rendering:optimizeLegibility}

/* ---- restyling 87 — Vetro ----------------------------------------------- */
/* Superfici leggermente traslucide, angoli più dolci, ombre morbide.
   Nessun token nuovo, nessuna animazione. */
.card,.panel,.box{
  -webkit-backdrop-filter:blur(6px);
  backdrop-filter:blur(6px);
}
@media (max-width:760px){
  .card,.panel,.box{padding:14px 12px}
}
@media print{
  .card,.panel,.box{
    -webkit-backdrop-filter:none;
    backdrop-filter:none;
  }
}
@media (prefers-contrast:more){
  .stat,.note,.tablewrap{border-color:var(--ink2)}
}
@media print{
  a{color:inherit!important;text-decoration:underline}
}

/* ---- restyling 88 — Quarzo ----------------------------------------------- */
/* Report in linea con player, pannello e hub: carta piena, filetto
   d'accento, tabelle leggibili, nessuna ombra profonda. Riusa i token
   esistenti e resta su carta bianca in stampa. */
body{
  padding:34px 24px 66px;line-height:1.62;
  background-color:var(--d0);
  background-image:
    radial-gradient(820px 420px at 8% -12%,rgba(229,86,111,.12),transparent 70%),
    radial-gradient(700px 400px at 104% 0,rgba(255,138,61,.10),transparent 72%),
    linear-gradient(180deg,var(--card2) 0,var(--d0) 300px);
}
.top{
  padding:20px 22px;border-radius:18px;border:1px solid var(--hair);
  border-bottom:2px solid var(--accent);background:var(--card);box-shadow:none;
}
.top::before{display:none}
.mk{width:44px;height:44px;border-radius:12px;background:var(--brand);box-shadow:none}
h1{font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;font-size:27px;letter-spacing:0}
h2{
  margin:30px 0 10px;padding:0 0 6px;border-left:0;border-bottom:1px solid var(--hair);
  border-radius:0;background:none;
  font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;
  font-size:21px;letter-spacing:0;
}
.tablewrap{border:1px solid var(--hair);border-radius:14px;box-shadow:none}
th,td{padding:11px 14px}
thead th{
  background:var(--card2);color:var(--ink);border-bottom:2px solid var(--accent);
  letter-spacing:.10em;font-size:11px;
}
tbody tr:hover{background:var(--card2)}
.statgrid{gap:12px;margin-bottom:10px}
.stat{
  border-radius:14px;border:1px solid var(--hair);border-top:3px solid var(--accent);
  background:var(--card);box-shadow:none;padding:15px 16px;
}
.stat::before{display:none}
.stat b{
  font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;
  font-size:23px;letter-spacing:0;
}
.stato{border-radius:999px;box-shadow:none}
.note{
  max-width:none;padding:13px 16px;border-radius:12px;
  border:1px solid var(--hair);border-left:3px solid var(--accent);
  background:var(--card2);box-shadow:none;
}
.foot{margin-top:32px;border-top:1px solid var(--hair)}
@media (max-width:640px){
  body{padding:24px 15px 48px}
  .top{padding:16px;border-radius:14px}
  h1{font-size:23px}
  h2{font-size:19px;margin-top:26px}
}
@media (prefers-contrast:more){
  .stat,.note,.tablewrap,.top{border-color:var(--ink2)}
}
@media print{
  body{padding:0;background:#fff;background-image:none}
  .top{
    padding:0 0 12px;border-radius:0;border:none;border-bottom:2px solid var(--accent);
    box-shadow:none!important;background:var(--card)!important;
  }
  .top::before{display:none}
  h2{margin:20px 0 8px;padding:0 0 4px;border-radius:0;border-left:0;border-bottom:1px solid var(--hair);background:none!important}
  thead th{background:var(--card2)!important;color:var(--ink)!important;border-bottom:2px solid var(--accent)!important}
  .stat,.note,.tablewrap{border-radius:0;box-shadow:none!important}
}

/* ---- restyling 89 — Bottega ---------------------------------------------- */
/* Report in linea con l'atelier: testata con filetto doppio, titoli con
   filetto d'accento a sinistra, tabelle e tessere squadrate con ombra
   stampata. Riusa i token esistenti e resta su carta bianca in stampa. */
body{
  padding:34px 24px 66px;line-height:1.62;
  background-color:var(--d0);
  background-image:
    linear-gradient(180deg,var(--card2) 0,var(--d0) 300px),
    radial-gradient(740px 380px at 10% -12%,rgba(229,86,111,.11),transparent 72%);
}
.top{
  padding:20px 22px;border-radius:12px;border:1px solid var(--hair);
  border-bottom:3px double var(--accent);background:var(--card);
  box-shadow:5px 5px 0 var(--hair);
}
.top::before{display:none}
.mk{width:44px;height:44px;border-radius:8px;background:var(--brand);box-shadow:2px 2px 0 rgba(0,0,0,.22)}
h1{font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;font-size:28px;letter-spacing:-.01em}
h2{
  margin:30px 0 10px;padding:2px 0 2px 12px;
  border-left:4px double var(--accent);border-bottom:0;border-radius:0;background:none;
  font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;
  font-size:22px;letter-spacing:0;
}
.tablewrap{border:1px solid var(--hair);border-radius:8px;box-shadow:4px 4px 0 var(--hair)}
th,td{padding:11px 14px}
thead th{
  background:var(--card2);color:var(--ink);border-bottom:2px solid var(--hair2);
  letter-spacing:.11em;font-size:11px;
}
tbody tr:hover{background:var(--card2)}
.statgrid{gap:12px;margin-bottom:10px}
.stat{
  border-radius:8px;border:1px solid var(--hair);border-left:4px solid var(--accent);
  background:var(--card);box-shadow:none;padding:15px 16px;
}
.stat::before{display:none}
.stat b{
  font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;
  font-size:24px;letter-spacing:0;
}
.stato{border-radius:4px;box-shadow:none}
.note{
  max-width:none;padding:13px 16px;border-radius:6px;
  border:1px solid var(--hair);border-left:4px double var(--accent);
  background:var(--card2);box-shadow:none;
}
.foot{margin-top:32px;border-top:3px double var(--hair)}
@media (max-width:640px){
  body{padding:24px 15px 48px}
  .top{padding:16px;border-radius:10px;box-shadow:3px 3px 0 var(--hair)}
  h1{font-size:23px}
  h2{font-size:19px;margin-top:26px}
  .tablewrap,.stat{border-radius:6px}
  .tablewrap{box-shadow:2px 2px 0 var(--hair)}
}
@media (prefers-contrast:more){
  .stat,.note,.tablewrap,.top{border-color:var(--ink2)}
}
@media print{
  body{padding:0;background:#fff;background-image:none}
  .top{
    padding:0 0 12px;border-radius:0;border:none;border-bottom:2px solid var(--accent);
    box-shadow:none!important;background:var(--card)!important;
  }
  .top::before{display:none}
  h2{margin:20px 0 8px;padding:0 0 4px 10px;border-radius:0;border-left:3px solid var(--accent);border-bottom:0;background:none!important}
  thead th{background:var(--card2)!important;color:var(--ink)!important;border-bottom:2px solid var(--accent)!important}
  .stat,.note,.tablewrap{border-radius:0;box-shadow:none!important}
}

/* ---- restyling 90 — Grafite ---------------------------------------------- */
/* Report in stile scheda tecnica: piatto, filetto d'accento, etichette
   monospaziali maiuscole e tabelle essenziali. Riusa i token esistenti e
   resta su carta bianca in stampa. */
body{
  padding:32px 24px 64px;line-height:1.62;
  background-color:var(--d0);
  background-image:
    linear-gradient(180deg,var(--card2) 0,var(--d0) 280px),
    repeating-linear-gradient(0deg,transparent 0 31px,var(--hair) 31px 32px);
}
.top{
  padding:18px 20px;border-radius:3px;border:1px solid var(--hair);
  border-bottom:3px solid var(--accent);background:var(--card);box-shadow:none;
}
.top::before{display:none}
.mk{width:42px;height:42px;border-radius:2px;background:var(--brand);box-shadow:none}
h1{font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;font-size:27px;letter-spacing:0}
h2{
  margin:30px 0 10px;padding:0 0 5px;
  border-left:0;border-bottom:1px solid var(--hair2);border-radius:0;background:none;
  font-family:ui-monospace,Consolas,"Courier New",monospace;
  font-size:15px;font-weight:700;letter-spacing:.10em;text-transform:uppercase;
}
.tablewrap{border:1px solid var(--hair);border-radius:3px;box-shadow:none}
th,td{padding:10px 13px}
thead th{
  background:var(--card2);color:var(--ink);border-bottom:2px solid var(--accent);
  letter-spacing:.09em;font-size:10.5px;font-family:ui-monospace,Consolas,monospace;
  text-transform:uppercase;
}
tbody tr:hover{background:var(--card2)}
.statgrid{gap:10px;margin-bottom:10px}
.stat{
  border-radius:3px;border:1px solid var(--hair);border-left:3px solid var(--accent);
  background:var(--card);box-shadow:none;padding:14px 15px;
}
.stat::before{display:none}
.stat b{
  font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;
  font-size:23px;letter-spacing:0;
}
.stato{border-radius:2px;box-shadow:none;font-family:ui-monospace,Consolas,monospace;font-size:11px}
.note{
  max-width:none;padding:12px 15px;border-radius:3px;
  border:1px solid var(--hair);border-left:3px solid var(--accent);
  background:var(--card2);box-shadow:none;
}
.foot{margin-top:30px;border-top:1px solid var(--hair)}
@media (max-width:640px){
  body{padding:22px 15px 46px}
  .top{padding:15px;border-radius:2px}
  h1{font-size:23px}
  h2{font-size:13.5px;margin-top:26px}
}
@media (prefers-contrast:more){
  .stat,.note,.tablewrap,.top{border-color:var(--ink2)}
}
@media print{
  body{padding:0;background:#fff;background-image:none}
  .top{padding:0 0 12px;border-radius:0;border:none;border-bottom:2px solid var(--accent);box-shadow:none!important;background:var(--card)!important}
  .top::before{display:none}
  h2{margin:20px 0 8px;padding:0 0 4px;border-radius:0;border-left:0;border-bottom:1px solid var(--hair);background:none!important}
  thead th{background:var(--card2)!important;color:var(--ink)!important;border-bottom:2px solid var(--accent)!important}
  .stat,.note,.tablewrap{border-radius:0;box-shadow:none!important}
}

/* ---- restyling 91 — Velluto ---------------------------------------------- */
/* Report in velluto: testata e tabelle morbide, sfumatura del marchio sotto
   i titoli, ombre diffuse dal token del tema. Resta su carta bianca in
   stampa, senza gradienti né ombre. */
body{
  padding:32px 24px 64px;line-height:1.64;
  background-color:var(--d0);
  background-image:
    radial-gradient(820px 420px at 50% -14%,var(--wash),transparent 68%),
    linear-gradient(180deg,var(--card2) 0,var(--d0) 300px);
}
.top{
  padding:20px 22px;border-radius:16px;border:1px solid var(--hair);
  border-top:2px solid var(--accent);
  background:linear-gradient(180deg,var(--card),var(--card2));
  box-shadow:var(--shadow);
}
.top::before{display:none}
.mk{width:44px;height:44px;border-radius:13px;background:var(--brand);box-shadow:0 6px 16px rgba(229,86,111,.26)}
h1{font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;font-size:27px;letter-spacing:-.01em}
h2{
  margin:30px 0 10px;padding:5px 0 5px 13px;border-left:4px solid var(--accent);
  border-bottom:0;border-radius:4px;background:linear-gradient(90deg,var(--wash),transparent 64%);
  font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;
  font-size:22px;letter-spacing:-.01em;
}
.tablewrap{border:1px solid var(--hair);border-radius:12px;box-shadow:var(--shadow)}
th,td{padding:11px 14px}
thead th{
  background:linear-gradient(90deg,var(--wash),var(--card2) 72%);
  color:var(--ink);border-bottom:2px solid var(--hair2);
  letter-spacing:.10em;font-size:11px;
}
tbody tr:hover{background:var(--card2)}
.statgrid{gap:12px;margin-bottom:10px}
.stat{
  border-radius:12px;border:1px solid var(--hair);border-left:3px solid var(--accent);
  background:linear-gradient(180deg,var(--card),var(--card2));
  box-shadow:var(--shadow);padding:15px 16px;
}
.stat::before{display:none}
.stat b{
  font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;
  font-size:24px;letter-spacing:0;
}
.stato{border-radius:999px;box-shadow:none}
.note{
  max-width:none;padding:14px 17px;border-radius:12px;
  border:1px solid var(--hair);border-left:3px solid var(--accent);
  background:var(--card2);box-shadow:none;
}
.foot{margin-top:32px;border-top:1px solid var(--hair)}
@media (max-width:640px){
  body{padding:24px 15px 48px}
  .top{padding:16px;border-radius:14px}
  h1{font-size:23px}
  h2{font-size:19px;margin-top:26px}
  .tablewrap,.stat{border-radius:10px}
}
@media (prefers-contrast:more){
  .stat,.note,.tablewrap,.top{border-color:var(--ink2)}
}
@media print{
  body{padding:0;background:#fff;background-image:none}
  .top{padding:0 0 12px;border-radius:0;border:none;border-bottom:2px solid var(--accent);box-shadow:none!important;background:var(--card)!important}
  .top::before{display:none}
  h2{margin:20px 0 8px;padding:0 0 4px;border-radius:0;border-left:0;border-bottom:1px solid var(--hair);background:none!important}
  thead th{background:var(--card2)!important;color:var(--ink)!important;border-bottom:2px solid var(--accent)!important}
  .stat,.note,.tablewrap{border-radius:0;box-shadow:none!important;background:var(--card)!important}
}

/* ---- restyling 95 — Progetto --------------------------------------------- */
/* Report in stile progetto tecnico: carta millimetrata, titoli monospaziali
   maiuscoli con filetto d'accento, tabelle essenziali e nessuna ombra.
   Riusa i token esistenti e resta su carta bianca in stampa. */
body{
  padding:32px 24px 64px;line-height:1.62;
  background-color:var(--d0);
  background-image:
    repeating-linear-gradient(0deg,transparent 0 23px,var(--hair) 23px 24px),
    repeating-linear-gradient(90deg,transparent 0 23px,var(--hair) 23px 24px),
    linear-gradient(180deg,var(--card2) 0,var(--d0) 280px);
}
.top{
  padding:18px 20px;border-radius:3px;border:1.5px solid var(--hair2);
  border-bottom:4px solid var(--accent);background:var(--card);box-shadow:none;
}
.top::before{display:none}
.mk{width:42px;height:42px;border-radius:2px;background:var(--brand);box-shadow:none}
h1{font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;font-size:27px;letter-spacing:0}
h2{
  margin:30px 0 10px;padding:0 0 5px;
  border-left:0;border-bottom:3px solid var(--accent);border-radius:0;background:none;
  font-family:ui-monospace,Consolas,"Courier New",monospace;
  font-size:15px;font-weight:700;letter-spacing:.10em;text-transform:uppercase;
}
.tablewrap{border:1.5px solid var(--hair2);border-radius:2px;box-shadow:none}
th,td{padding:10px 13px}
thead th{
  background:var(--card2);color:var(--ink);border-bottom:2px solid var(--hair2);
  letter-spacing:.09em;font-size:10.5px;font-family:ui-monospace,Consolas,monospace;
  text-transform:uppercase;
}
tbody tr:hover{background:var(--card2)}
.statgrid{gap:10px;margin-bottom:10px}
.stat{
  border-radius:2px;border:1.5px solid var(--hair);border-top:3px solid var(--accent);
  background:var(--card);box-shadow:none;padding:14px 15px;
}
.stat::before{display:none}
.stat b{
  font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;
  font-size:23px;letter-spacing:0;
}
.stato{border-radius:2px;box-shadow:none;font-family:ui-monospace,Consolas,monospace;font-size:11px}
.note{
  max-width:none;padding:12px 15px;border-radius:2px;
  border:1px solid var(--hair);border-left:4px solid var(--accent);
  background:var(--card2);box-shadow:none;
}
.foot{margin-top:30px;border-top:3px solid var(--accent)}
@media (max-width:640px){
  body{padding:22px 15px 46px}
  .top{padding:15px;border-radius:2px}
  h1{font-size:23px}
  h2{font-size:13.5px;margin-top:26px}
}
@media (prefers-contrast:more){
  .stat,.note,.tablewrap,.top{border-color:var(--ink2)}
}
@media print{
  body{padding:0;background:#fff;background-image:none}
  .top{padding:0 0 12px;border-radius:0;border:none;border-bottom:2px solid var(--accent);box-shadow:none!important;background:var(--card)!important}
  .top::before{display:none}
  h2{margin:20px 0 8px;padding:0 0 4px;border-radius:0;border-left:0;border-bottom:1px solid var(--hair);background:none!important}
  thead th{background:var(--card2)!important;color:var(--ink)!important;border-bottom:2px solid var(--accent)!important}
  .stat,.note,.tablewrap{border-radius:0;box-shadow:none!important;background:var(--card)!important}
}

/* ---- restyling 97 — Rivista ---------------------------------------------- */
/* Report in impaginazione da rivista: testata con banda d'accento, titoli
   serif corsivi con filetto, tabelle e tessere morbide. Riusa i token
   esistenti e resta su carta bianca in stampa. */
body{
  padding:32px 24px 64px;line-height:1.64;
  background-color:var(--d0);
  background-image:
    radial-gradient(820px 420px at 100% -12%,var(--wash),transparent 66%),
    linear-gradient(180deg,var(--card2) 0,var(--d0) 300px);
}
.top{
  padding:20px 22px;border-radius:12px;border:1px solid var(--hair);
  background:
    linear-gradient(90deg,var(--accent),var(--accent2)) left bottom / 100% 4px no-repeat,
    var(--card);
  box-shadow:var(--shadow);
}
.top::before{display:none}
.mk{width:44px;height:44px;border-radius:999px;background:var(--brand);box-shadow:0 4px 14px rgba(229,86,111,.24)}
h1{font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;font-size:28px;font-style:italic;letter-spacing:-.01em}
h2{
  margin:30px 0 10px;padding:4px 0 4px 12px;border-left:4px solid var(--accent);
  border-bottom:0;border-radius:0;background:linear-gradient(90deg,var(--wash),transparent 62%);
  font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;
  font-size:23px;font-style:italic;letter-spacing:-.01em;
}
.tablewrap{border:1px solid var(--hair);border-radius:10px;box-shadow:var(--shadow)}
th,td{padding:11px 14px}
thead th{
  background:var(--card2);color:var(--ink);border-bottom:2px solid var(--hair2);
  letter-spacing:.10em;font-size:11px;
}
tbody tr:hover{background:var(--card2)}
.statgrid{gap:12px;margin-bottom:10px}
.stat{
  border-radius:10px;border:1px solid var(--hair);border-left:4px solid var(--accent);
  background:var(--card);box-shadow:var(--shadow);padding:15px 16px;
}
.stat::before{display:none}
.stat b{
  font-family:Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua","Times New Roman",serif;
  font-size:24px;letter-spacing:0;
}
.stato{border-radius:999px;box-shadow:none}
.note{
  max-width:none;padding:14px 17px;border-radius:10px;
  border:1px solid var(--hair);border-left:4px solid var(--accent);
  background:var(--card2);box-shadow:none;
}
.foot{margin-top:32px;border-top:3px solid var(--accent)}
@media (max-width:640px){
  body{padding:24px 15px 48px}
  .top{padding:16px;border-radius:10px}
  h1{font-size:23px}
  h2{font-size:20px;margin-top:26px}
  .tablewrap,.stat{border-radius:8px}
}
@media (prefers-contrast:more){
  .stat,.note,.tablewrap,.top{border-color:var(--ink2)}
}
@media print{
  body{padding:0;background:#fff;background-image:none}
  .top{padding:0 0 12px;border-radius:0;border:none;border-bottom:2px solid var(--accent);box-shadow:none!important;background:var(--card)!important}
  .top::before{display:none}
  h2{margin:20px 0 8px;padding:0 0 4px;border-radius:0;border-left:0;border-bottom:1px solid var(--hair);background:none!important}
  thead th{background:var(--card2)!important;color:var(--ink)!important;border-bottom:2px solid var(--accent)!important}
  .stat,.note,.tablewrap{border-radius:0;box-shadow:none!important;background:var(--card)!important}
}

/* ---- restyling 98 — Quiete ----------------------------------------------- */
/* Report piu' calmo: colonna centrata, tinte piu' sobrie, righe alternate
   leggibili e stampa essenziale. Riusa i token esistenti. */
body{
  max-width:1040px;margin:0 auto;padding:32px 24px 64px;
  background-image:
    radial-gradient(820px 400px at 50% -12%,var(--wash),transparent 66%),
    linear-gradient(180deg,var(--card2) 0,var(--d0) 300px);
}
.top{border-bottom-width:3px;border-radius:14px;box-shadow:var(--shadow)}
.mk{width:42px;height:42px}
h1{font-size:28px}
h2{font-size:22px;margin:28px 0 10px}
.tablewrap{border-radius:10px;box-shadow:none}
tbody tr:nth-child(even){background:rgba(148,163,184,.06)}
tbody tr:hover{background:var(--card2)}
.note{border-radius:10px;border-left-width:4px}
.foot{border-top:2px solid var(--hair)}
@media (max-width:640px){
  body{padding:22px 15px 46px}
  h1{font-size:23px}
  h2{font-size:20px}
}
@media (prefers-contrast:more){
  .stat,.note,.tablewrap,.top{border-color:var(--ink2)}
}
@media print{
  body{max-width:none;margin:0;padding:0;background:#fff;background-image:none}
  .top{border-radius:0;box-shadow:none!important}
  .tablewrap,.stat,.note{border-radius:0;box-shadow:none!important}
  tbody tr:nth-child(even){background:none}
  .foot{border-top:1px solid var(--hair)}
}

/* ============================================================================
   restyling 100 — Rinascita (report docente e report di classe)
   Documento caldo carta/inchiostro coerente con pannello, hub e player:
   testata a tessera, tabelle leggibili, statistiche come tessere, stampa
   essenziale. Nessuna miscela colore tramite funzione, nessun movimento
   nuovo, parentesi bilanciate.
   ============================================================================ */
body{
  max-width:1060px;padding:40px 26px 70px;
  background-image:
    radial-gradient(880px 420px at 92% -14%,rgba(229,86,111,.10),transparent 62%),
    linear-gradient(180deg,var(--card2) 0,var(--d0) 320px);
}
.top{
  border:1px solid var(--hair);border-bottom:3px solid var(--accent);
  border-radius:20px;padding:22px 24px;
  background:linear-gradient(150deg,var(--card2),var(--card) 72%);
  box-shadow:var(--shadow);
}
.mk{
  width:48px;height:48px;border-radius:14px;color:#2e1206;
  background:linear-gradient(140deg,var(--accent),var(--accent2));
  box-shadow:0 8px 20px rgba(214,64,84,.30);
}
h1{
  font-family:var(--font);font-style:normal;font-weight:850;font-size:30px;
  letter-spacing:-.03em;
}
.sub{font-size:12px;font-weight:800;letter-spacing:.12em;text-transform:uppercase}
h2{
  font-family:var(--font);font-style:normal;text-transform:none;
  font-size:20px;font-weight:850;letter-spacing:-.015em;
  border-left:5px solid var(--accent);border-radius:0 13px 13px 0;
  padding:10px 0 10px 15px;
  background:linear-gradient(90deg,rgba(229,86,111,.10),transparent 72%);
}
.stat b{font-family:var(--font);font-style:normal;font-weight:850}
.stato{
  border-radius:999px;padding:8px 16px;font-weight:800;
}
.tablewrap{
  border:1px solid var(--hair);border-radius:16px;
  box-shadow:0 10px 28px rgba(60,42,12,.10);
}
table{background:var(--card)}
thead th{
  font-size:11px;letter-spacing:.10em;text-transform:uppercase;
  padding:12px 15px;
}
tbody tr:nth-child(even){background:rgba(150,116,58,.07)}
tbody tr:hover{background:rgba(229,86,111,.07)}
th,td{padding:11px 15px}
.statgrid{gap:13px}
.stat{
  border:1px solid var(--hair);border-radius:16px;
  background:linear-gradient(180deg,var(--card2),var(--card));
  box-shadow:0 6px 18px rgba(60,42,12,.08);padding:15px 17px;
}
.stat .k{font-size:10.5px;letter-spacing:.12em;font-weight:800}
.stat b{font-size:23px;font-weight:850;letter-spacing:-.02em}
.note{
  border:1px solid var(--hair);border-left:4px solid var(--accent);
  border-radius:13px;background:var(--card2);padding:14px 17px;
}
.foot{border-top:2px solid var(--hair);color:var(--ink2)}
a{color:var(--accent-text)}
@media (max-width:640px){
  body{padding:24px 14px 48px}
  .top{padding:18px 17px;border-radius:16px}
  h1{font-size:23px}
  h2{font-size:19px}
  th,td{padding:9px 11px;font-size:12.5px}
}
@media (prefers-contrast:more){
  .stat,.note,.tablewrap,.top{border-color:var(--ink2)}
}
@media print{
  body{max-width:none;padding:0;background:#fff;background-image:none}
  .top{
    border:1px solid #ccc;border-bottom:3px solid #e5566f;border-radius:0;
    background:#fff;box-shadow:none;
  }
  .mk{box-shadow:none}
  h2{background:none;border-left-color:#e5566f}
  .tablewrap{border:1px solid #bbb;border-radius:0;box-shadow:none}
  .stat{border:1px solid #bbb;border-radius:0;box-shadow:none;background:#fff}
  .note{border:1px solid #bbb;border-left:4px solid #e5566f;border-radius:0;background:#fff}
  tbody tr:nth-child(even){background:#f6f1e6}
  thead th{background:#e5566f!important;-webkit-print-color-adjust:exact;print-color-adjust:exact}
}
"""

BRAND_MARK = (
    '<span class="mk" aria-hidden="true"><svg viewBox="0 0 24 24" '
    'fill="currentColor"><path d="M12 1.6c.9 5.1 3.4 7.6 8.5 8.5'
    '-5.1.9-7.6 3.4-8.5 8.5-.9-5.1-3.4-7.6-8.5-8.5'
    'C9.8 3.4 11.1 6.7 12 1.6z"/></svg></span>'
)

# Il report e' un documento statico: niente script, niente risorse esterne.
# La CSP resta come rete di sicurezza se un campo sfuggisse all'escaping.
_CSP = ("default-src 'none'; style-src 'unsafe-inline'; "
        "base-uri 'none'; form-action 'none'")


def page_head(title):
    """Apre il documento con viewport, tema e foglio condiviso.

    `title` arriva gia' leggibile: l'escaping avviene qui, cosi' i due report
    non possono dimenticarlo.
    """
    t = html.escape(str(title), quote=True)
    return (
        '<!DOCTYPE html><html lang="it"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<meta http-equiv="Content-Security-Policy" content="{_CSP}">'
        '<meta name="theme-color" content="#f7f1e2" '
        'media="(prefers-color-scheme: light)">'
        '<meta name="theme-color" content="#1a150d" '
        'media="(prefers-color-scheme: dark)">'
        f"<title>{t}</title><style>{REPORT_CSS}</style></head><body>"
    )
