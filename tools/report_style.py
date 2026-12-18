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
  --d0:#eef2fb; --card:#ffffff; --card2:#f7f9fe;
  --ink:#17233b; --ink2:#5a6a8a; --hair:#d7e0f1;
  --accent:#e5566f; --accent2:#ff8a3d; --accent-text:#b02542;
  --ok:#0b6b39; --warn:#8a5a00;
  --brand:linear-gradient(135deg,var(--accent),var(--accent2));
  --wash:rgba(229,86,111,.08);
  --wash:color-mix(in srgb,var(--accent) 8%,transparent);
  --shadow:0 2px 14px rgba(28,50,95,.10);
  --r:14px;
  --font:'Segoe UI Variable Display','Segoe UI',system-ui,-apple-system,sans-serif;
}
@media (prefers-color-scheme:dark){:root{
  --d0:#0d1628; --card:#131e33; --card2:#18253c;
  --ink:#eef3ff; --ink2:#9db0d0; --hair:#25355a;
  --accent-text:#ff9db0; --ok:#57d38c; --warn:#ffc46b;
  --shadow:0 2px 16px rgba(0,0,0,.35);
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
        '<meta name="theme-color" content="#eef2fb" '
        'media="(prefers-color-scheme: light)">'
        '<meta name="theme-color" content="#0d1628" '
        'media="(prefers-color-scheme: dark)">'
        f"<title>{t}</title><style>{REPORT_CSS}</style></head><body>"
    )
