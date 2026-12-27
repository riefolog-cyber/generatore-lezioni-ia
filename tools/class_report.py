# -*- coding: utf-8 -*-
"""Report di classe: aggrega i file JSON esportati dal player della lezione.

Il docente fa scaricare a ogni studente il report JSON (pannello finale ->
⬇ JSON), raccoglie i file in una cartella e lancia:

  python tools/class_report.py cartella_con_i_report
  python tools/class_report.py report1.json report2.json ...

Produce in output:
  - report_classe.csv   (una riga per studente, apribile in Excel)
  - report_classe.html  (riepilogo con classifica e punti deboli per attività)
"""
import csv
import html
import json
import re
import statistics
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:  # importato come tools.class_report
    from .report_style import BRAND_MARK, page_head
except ImportError:  # eseguito come script: tools/ in sys.path
    from report_style import BRAND_MARK, page_head  # type: ignore[no-redef]
from classifica_score import ordina, punta  # noqa: E402


def _errori(rep):
    """Numero di risposte sbagliate.

    Il player lo scrive gia' nel report; per i report generati da una versione
    precedente il campo non c'e', quindi si conta da `risposte` (la stessa
    fonte da cui nasce `errori_per_tipo`).
    """
    n = rep.get("errori")
    if isinstance(n, (int, float)):
        return int(n)
    return sum(1 for r in rep.get("risposte", []) if not r.get("esito"))


def _punti(r):
    """(punti, totale, pct) da un report: i punti sono una stringa "8/10"."""
    pt, tot = 0, 0
    grezzo = str(r.get("punti") or "")
    m = re.match(r"\s*(\d+)\s*/\s*(\d+)\s*$", grezzo)
    if m:
        pt, tot = int(m.group(1)), int(m.group(2))
    pct = _numero(r.get("precisione"), 0.0)
    return pt, tot, int(pct if pct else (round(pt / tot * 100) if tot else 0))


def _riga(rep):
    """Una riga di classifica nella stessa forma del pannello."""
    pt, tot, pct = _punti(rep)
    return {"studente": rep.get("studente") or "Anonimo",
            "lezione": rep.get("lezione") or "",
            "punti": pt, "totale": tot, "pct": pct,
            "errori": _errori(rep),
            "tempo_min": _numero(rep.get("tempo_min"), 0.0),
            "completata": True,
            "t": rep.get("data") or "",
            # il report di origine: serve per il dettaglio per tipo di attivita'
            "rep": rep}


def classifica(reports):
    """Stessa regola del pannello: media degli errori e del tempo.

    Un solo file per studente (i report sono uno per invio), quindi non serve
    la scelta del "tentativo migliore": l'indice basta a ordinarli.
    """
    return ordina(punta([_riga(r) for r in reports]), per_studente=False)


def _load(paths):
    """Carica i report JSON validi (uno o più file, oppure una cartella)."""
    files = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            files.extend(sorted(p.glob("*.json")))
        elif p.is_file():
            files.append(p)
    reports = []
    for f in files:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(d, dict) and "risposte" in d and "lezione" in d:
                d["_file"] = f.name
                reports.append(d)
        except Exception as e:  # noqa: BLE001
            print(f"  ⚠ {f.name}: ignorato ({str(e)[:60]})")
    return reports


def _pct(e, t):
    return round(e / t * 100) if t else 0


def _per_tipo(rep):
    """Per ogni tipo di attività: (corrette, totali) dal registro risposte."""
    stats = {}
    for r in rep.get("risposte", []):
        tipo = r.get("tipo") or "?"
        c, t = stats.get(tipo, (0, 0))
        stats[tipo] = (c + (1 if r.get("esito") else 0), t + 1)
    return stats


def _csv_safe(v):
    """Anti CSV-injection: il nome studente e' testo libero e il CSV finisce
    in Excel/Sheets del docente. Una cella che inizia con = + - @ | viene
    eseguita come formula: anteporre ' la forza a testo."""
    s = str(v if v is not None else "")
    if s[:1] in ("=", "+", "-", "@", "|", "\t", "\r"):
        return "'" + s
    return s


def build_csv(reports, out_path):
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["posizione", "studente", "indice", "media_errori_tempo",
                    "errori", "tempo_min", "lezione", "data", "punti",
                    "precisione_%", "dettaglio_per_tipo"])
        for pos, r in enumerate(classifica(reports), start=1):
            tipo_txt = "; ".join(f"{k}: {c}/{t}" for k, (c, t)
                                 in sorted(_per_tipo(r["rep"]).items()))
            w.writerow([pos, _csv_safe(r.get("studente")), r.get("indice"), r.get("media"),
                        r.get("errori"), r.get("tempo_min"), _csv_safe(r.get("lezione")),
                        _csv_safe(r.get("t")), f'{r.get("punti", 0)}/{r.get("totale", 0)}',
                        r.get("pct", 0), _csv_safe(tipo_txt)])
        precs, tempi = _aggregate(reports)
        w.writerow([])
        w.writerow(["STATISTICHE DI CLASSE"])
        if precs:
            w.writerow(["precisione media %", f"{statistics.mean(precs):.0f}"])
            w.writerow(["precisione mediana %", f"{statistics.median(precs):.0f}"])
            w.writerow(["precisione min %", f"{min(precs)}"])
            w.writerow(["precisione max %", f"{max(precs)}"])
        if tempi:
            w.writerow(["tempo medio min", f"{statistics.mean(tempi):.1f}"])
            w.writerow(["tempo mediano min", f"{statistics.median(tempi):.1f}"])
        indici = [r.get("indice", 0) for r in classifica(reports)]
        if indici:
            w.writerow(["indice medio (errori+tempo)",
                        f"{statistics.mean(indici):.0f}"])


def _aggregate(reports):
    """Liste di (precisione %, tempo min) valide dai report."""
    precs, tempi = [], []
    for r in reports:
        p = str(r.get("precisione") or "").replace("%", "").strip()
        if p.replace(",", "").replace(".", "").isdigit():
            precs.append(float(p.replace(",", ".")))
        t = str(r.get("tempo_min") or "").replace(",", ".").strip()
        if t.replace(".", "").isdigit():
            tempi.append(float(t))
    return precs, tempi


def _numero(v, default=0.0):
    """Numero da una stringa che può avere la virgola decimale.

    Il report dello studente può arrivare con "85,5" (separatore italiano) o
    con "85.5". `int("85,5".replace("%",""))` sollevava ValueError: il CSV
    era gia' stato scritto, ma l'HTML moriva e il docente restava con un file
    a meta' senza saperlo.
    """
    s = str(v or "").replace("%", "").replace(",", ".").strip()
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def build_html(reports, out_path):
    esc = lambda s: html.escape(str(s), quote=True)
    classifica_rows = classifica(reports)
    rows = []
    for pos, r in enumerate(classifica_rows, start=1):
        rows.append(f"<tr><td>{pos}</td><td>{esc(r.get('studente', '?'))}</td>"
                    f"<td><b>{esc(r.get('indice', '-'))}</b></td>"
                    f"<td>{esc(r.get('errori', '-'))}</td>"
                    f"<td>{esc(r.get('tempo_min', '?'))} min</td>"
                    f"<td>{esc(r.get('punti', 0))}/{esc(r.get('totale', 0))}</td>"
                    f"<td>{esc(r.get('pct', 0))}%</td></tr>")
    # punti deboli della classe: tipo di attività con precisione media più bassa
    agg = {}
    for r in reports:
        for tipo, (c, t) in _per_tipo(r).items():
            cc, tt = agg.get(tipo, (0, 0))
            agg[tipo] = (cc + c, tt + t)
    weak = sorted(((tipo, c, t) for tipo, (c, t) in agg.items()
                   if t > 0 and c < t),
                  key=lambda x: x[1] / x[2])[:3]
    if weak:
        weak_html = "<ul>" + "".join(
            f"<li><b>{esc(tipo)}</b>: {c}/{t} corrette ({_pct(c, t)}%) — da ripassare</li>"
            for tipo, c, t in weak) + "</ul>"
    elif agg:
        weak_html = ("<p>Nessun punto debole: tutte le attività sono state "
                     "svolte senza errori.</p>")
    else:
        weak_html = "<p>Nessun dato sulle attività svolte.</p>"
    precs, tempi = _aggregate(reports)
    tiles = []
    if precs:
        tiles.append(("Precisione media", f"{statistics.mean(precs):.0f}%"))
        tiles.append(("Mediana", f"{statistics.median(precs):.0f}%"))
        tiles.append(("Min / max", f"{min(precs):.0f}% · {max(precs):.0f}%"))
    if tempi:
        tiles.append(("Tempo medio", f"{statistics.mean(tempi):.1f} min"))
        tiles.append(("Tempo mediano", f"{statistics.median(tempi):.1f} min"))
    if classifica_rows:
        indici = [r.get("indice", 0) for r in classifica_rows]
        errori_tot = sum(r.get("errori", 0) for r in classifica_rows)
        tiles.append(("Indice medio", f"{statistics.mean(indici):.0f}"))
        tiles.append(("Errori totali", str(errori_tot)))
    if tiles:
        stats_html = '<div class="statgrid">' + "".join(
            f'<div class="stat"><span class="k">{esc(k)}</span>'
            f"<b>{esc(v)}</b></div>" for k, v in tiles) + "</div>"
    else:
        stats_html = '<p class="note">Nessuna precisione valida.</p>'
    lezione = reports[0].get('lezione', '?') if reports else '?'
    oggi = date.today().isoformat()
    doc = (
        page_head(f"Report di classe — {lezione}")
        + f'<header class="top">{BRAND_MARK}<div class="head">'
        f"<h1>Report di classe — {esc(lezione)}</h1>"
        f'<p class="sub">{len(reports)} studenti · generato il {oggi}</p>'
        "</div></header>"
        "<h2>Statistiche di classe</h2>" + stats_html
        + "<h2>Classifica — media degli errori e del tempo</h2>"
        '<p class="note">Ordinata per <b>indice</b>: metà errori e metà tempo '
        "impiegato a concludere le attività, riportati al peggiore della classe "
        "(100 = nessun errore e il tempo più rapido).</p>"
        '<div class="tablewrap"><table><thead><tr>'
        '<th scope="col">#</th><th scope="col">Studente</th>'
        '<th scope="col">Indice</th><th scope="col">Errori</th>'
        '<th scope="col">Tempo</th><th scope="col">Punti</th>'
        '<th scope="col">Precisione</th>'
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
        "<h2>Punti deboli della classe</h2>" + weak_html
        + "</body></html>"
    )
    out_path.write_text(doc, encoding="utf-8")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 1
    reports = _load(args)
    if not reports:
        print("Nessun report JSON valido trovato.")
        return 1
    out_csv = Path("report_classe.csv")
    out_html = Path("report_classe.html")
    build_csv(reports, out_csv)
    build_html(reports, out_html)
    print(f"✓ {len(reports)} studenti aggregati")
    print(f"  → {out_csv}  (per Excel / registro)")
    print(f"  → {out_html} (riepilogo leggibile)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
