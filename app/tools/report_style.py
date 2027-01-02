# -*- coding: utf-8 -*-
"""Livrea condivisa dai report (lezione e classe) — identità "Atlante" 2027.

Un solo foglio per entrambi i documenti: superfici di carta leggibili,
tabelle chiare anche in stampa, tema chiaro/scuro automatico. Nessuno
script, nessuna risorsa esterna (la CSP resta come rete di sicurezza).
"""
import html

REPORT_CSS = """
/* Report — identità Atlante 2027 */
:root{
  color-scheme:light dark;
  --d0:#edf1f7; --card:#ffffff; --card2:#dfe6f1;
  --ink:#0e1726; --ink2:#44546c; --hair:#bcc8da;
  --accent:#2b50e0; --accent2:#0e7c74; --accent-text:#2b50e0; --accent-ink:#ffffff;
  --ok:#0f7a4a; --warn:#8a5600;
  --wash:rgba(43,80,224,.08);
  --shadow:0 10px 30px rgba(14,23,38,.12);
  --r:18px;
  --font:ui-sans-serif,system-ui,"Segoe UI Variable","Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
  --serif:"Sitka Display","Sitka Text","Palatino Linotype","Iowan Old Style",Georgia,serif;
}
@media (prefers-color-scheme:dark){:root{
  color-scheme:dark;
  --d0:#090f1c; --card:#111a2c; --card2:#19253c;
  --ink:#edf3fd; --ink2:#a7b6ce; --hair:#26334c;
  --accent:#86a6ff; --accent2:#5fe3cd; --accent-text:#86a6ff; --accent-ink:#071123;
  --ok:#6fe3a6; --warn:#f5d17a;
  --wash:rgba(134,166,255,.12);
  --shadow:0 12px 34px rgba(0,0,0,.50);
}}
*{box-sizing:border-box}
body{
  margin:0 auto; max-width:880px;
  padding:calc(34px + env(safe-area-inset-top)) calc(22px + env(safe-area-inset-right)) calc(58px + env(safe-area-inset-bottom)) calc(22px + env(safe-area-inset-left));
  font-family:var(--font); font-size:15px; line-height:1.58; color:var(--ink);
  background:var(--d0);
  background-image:radial-gradient(820px 420px at 8% -12%,var(--wash),transparent 70%),radial-gradient(640px 360px at 100% 0%,rgba(95,227,205,.07),transparent 60%);
  background-repeat:no-repeat; -webkit-font-smoothing:antialiased;
  -webkit-text-size-adjust:100%; text-size-adjust:100%;
  -webkit-tap-highlight-color:transparent;
}
.top{
  display:flex; align-items:center; gap:14px; margin:0 0 22px;
  padding:16px 18px; border:1px solid var(--hair); border-radius:18px;
  background:var(--card); box-shadow:var(--shadow);
  border-top:3px solid transparent;
  border-image:linear-gradient(90deg,var(--accent),var(--accent2)) 1;
}
.mk{
  flex:0 0 auto; width:44px; height:44px; border-radius:15px;
  background:linear-gradient(135deg,var(--accent),var(--accent2));
  display:grid; place-items:center; color:var(--accent-ink);
}
.mk svg{width:25px; height:25px}
.head{min-width:0}
h1{font-family:var(--serif); font-size:25px; line-height:1.15; margin:0; letter-spacing:.1px}
.sub{margin:4px 0 0; color:var(--ink2); font-size:12.5px; font-weight:600}
h2{
  font-family:var(--serif); font-size:18px; margin:28px 0 11px; padding-left:12px;
  letter-spacing:.1px; border-left:4px solid var(--accent);
}
p,li{font-size:14px}
a{color:var(--accent-text); font-weight:700; text-underline-offset:2px}
.stato{
  display:inline-flex; align-items:center; gap:8px; margin:0 0 16px;
  padding:7px 13px; border-radius:999px; font-size:13px; font-weight:700;
  color:var(--ok); border:1px solid var(--ok); background:var(--card);
}
.stato.warn{color:var(--warn); border-color:var(--warn)}
.tablewrap{overflow-x:auto; -webkit-overflow-scrolling:touch; overscroll-behavior-x:contain; border-radius:var(--r); border:1px solid var(--hair); box-shadow:var(--shadow)}
table{border-collapse:collapse; width:100%; background:var(--card)}
th,td{padding:10px 13px; text-align:left; font-size:13.5px; border-bottom:1px solid var(--hair); overflow-wrap:anywhere}
tbody tr:last-child td{border-bottom:0}
thead th{
  background:linear-gradient(90deg,var(--accent),var(--accent2)); color:var(--accent-ink);
  font-size:11.5px; text-transform:uppercase; letter-spacing:.06em;
}
tbody tr:nth-child(even){background:var(--card2)}
td b{color:var(--accent-text)}
.note{
  font-size:13px; color:var(--ink2); max-width:75ch; padding:12px 15px;
  border:1px solid var(--hair); border-left:4px solid var(--accent);
  border-radius:12px; background:var(--card);
}
.statgrid{display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:10px; margin:0 0 8px}
.stat{padding:12px 14px; border:1px solid var(--hair); border-radius:14px; background:var(--card)}
.stat .k{display:block; font-size:11px; text-transform:uppercase; letter-spacing:.08em; color:var(--ink2); font-weight:700}
.stat b{display:block; margin-top:3px; font-size:21px; letter-spacing:-.01em}
.foot{margin-top:28px; padding-top:14px; border-top:1px solid var(--hair); color:var(--ink2); font-size:13px}
ul{padding-left:22px}
::selection{background:var(--accent); color:var(--accent-ink)}
a:focus-visible{outline:2px solid var(--ink); outline-offset:2px; border-radius:4px}
@media (max-width:640px){
  body{padding:calc(20px + env(safe-area-inset-top)) calc(14px + env(safe-area-inset-right)) calc(46px + env(safe-area-inset-bottom)) calc(14px + env(safe-area-inset-left))}
  .top{padding:15px 14px; border-radius:16px; gap:11px}
  .mk{width:40px; height:40px}
  h1{font-size:21px}
  h2{font-size:18px}
  p,li{font-size:14.5px}
  table{min-width:540px}
  th,td{padding:10px 11px; font-size:13px}
  .statgrid{grid-template-columns:repeat(auto-fit,minmax(140px,1fr))}
}
@media (prefers-contrast:more){
  .stat,.note,.tablewrap,.top{border-color:var(--ink2)}
}
@media print{
  body{max-width:none; padding:0; background:#fff; background-image:none}
  .top{border:1px solid #ccc; border-top:3px solid #2b50e0; border-radius:0; background:#fff; box-shadow:none}
  .mk{background:#2b50e0; box-shadow:none}
  h2{border-left-color:#2b50e0}
  .tablewrap{border:1px solid #bbb; border-radius:0; box-shadow:none}
  .stat{border:1px solid #bbb; border-radius:0; box-shadow:none; background:#fff}
  .note{border:1px solid #bbb; border-left:4px solid #2b50e0; border-radius:0; background:#fff}
  tbody tr:nth-child(even){background:#eef2f9}
  thead th{background:#2b50e0 !important; color:#fff !important; -webkit-print-color-adjust:exact; print-color-adjust:exact}
}
"""

BRAND_MARK = (
    '<span class="mk" aria-hidden="true"><svg viewBox="0 0 24 24" '
    'fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" '
    'stroke-linejoin="round"><path d="M4 5.5c2.7-.7 5.3-.3 8 1.2 2.7-1.5 5.3-1.9 '
    '8-1.2v12c-2.7-.7-5.3-.3-8 1.2-2.7-1.5-5.3-1.9-8-1.2z"/><path d="M12 6.7v12"/></svg></span>'
)

# Il report e' un documento statico: niente script, niente risorse esterne.
# La CSP resta come rete di sicurezza se un campo sfuggisse all'escaping.
_CSP = ("default-src 'none'; style-src 'unsafe-inline'; "
        "base-uri 'none'; form-action 'none'")


def page_head(title):
    """Apre il documento con viewport, tema e foglio condiviso."""
    t = html.escape(str(title), quote=True)
    return (
        '<!DOCTYPE html><html lang="it"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
        f'<meta http-equiv="Content-Security-Policy" content="{_CSP}">'
        '<meta name="theme-color" content="#edf1f7" '
        'media="(prefers-color-scheme: light)">'
        '<meta name="theme-color" content="#090f1c" '
        'media="(prefers-color-scheme: dark)">'
        f"<title>{t}</title><style>{REPORT_CSS}</style></head><body>"
    )
