# -*- coding: utf-8 -*-
"""Esporta la lezione come ZIP pronta da condividere:
cartella lezione + avvia_qui.py + start_lesson.bat + LEGGIMI.txt.

Il destinatario NON deve installare nulla:
  - doppio clic su start_lesson.bat  (apre un server locale + la lezione nel browser)
  - oppure apre direttamente index.html (funziona anche offline)

Uso: python tools/export_zip.py [nome_lezione]
"""
import io
import os
import sys, zipfile
from pathlib import Path

# UTF-8 sul PRIMO import, non solo in main(): questo modulo viene importato
# anche da panel.py e dagli altri moduli importati, dove main() non passa. Senza, su una console
# cp1252 (il default di PowerShell) bastava la freccia "→" del messaggio
# finale per far esplodere export() con UnicodeEncodeError DOPO aver creato
# lo ZIP: l'utente vedeva un'eccezione invece di "Export OK".
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')  # type: ignore[union-attr]
except Exception:
    pass

BASE = Path(__file__).resolve().parent.parent

try:  # importato come script o dal pannello/tests
    from common import lesson_roots, resolve_lesson_path
except ImportError:  # importato come tools.export_zip
    from tools.common import lesson_roots, resolve_lesson_path

AVVIA_PY = '''# -*- coding: utf-8 -*-
"""Avvia la lezione esportata: server locale su una porta libera + browser.
Nessuna dipendenza esterna: solo standard library."""
import html
import http.server
import os
import socket
import sys
import webbrowser

os.chdir(os.path.dirname(os.path.abspath(__file__)))

_IT = {403: "Accesso negato", 404: "Pagina non trovata",
       405: "Metodo non consentito"}


def _porta_libera():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Silenzioso(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def log_error(self, *args):
        pass

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "media-src 'self' blob:; connect-src 'self'; font-src 'self'; "
                         "object-src 'none'; base-uri 'none'; form-action 'self'; "
                         "frame-ancestors 'none'")
        super().end_headers()

    def _host_ok(self):
        # come nel server delle lezioni: un dominio esterno che punta a
        # 127.0.0.1 (DNS-rebinding) non deve leggere la cartella esportata
        h = (self.headers.get("Host") or "").strip().lower()
        if h.startswith("["):
            h = h.split("]", 1)[0] + "]"
        elif ":" in h:
            h = h.split(":", 1)[0]
        return h in ("localhost", "127.0.0.1", "[::1]")

    def do_GET(self):
        if not self._host_ok():
            self.send_error(403, "Host non consentito.")
            return
        super().do_GET()

    def do_HEAD(self):
        if not self._host_ok():
            self.send_error(403, "Host non consentito.")
            return
        super().do_HEAD()

    def do_POST(self):
        # sola lettura, come il server delle lezioni: non leggere un corpo che
        # non serve e chiudere la connessione
        self.close_connection = True
        self.send_error(405, "Metodo non consentito")

    def list_directory(self, path):
        # niente elenchi di cartelle: le sottocartelle della lezione non
        # devono mostrare l'albero dei file
        self.send_error(404, "Pagina non trovata")
        return None

    def send_error(self, code, message=None, explain=None):
        # pagina in livrea anche qui: mai la pagina di fabbrica in inglese
        reason = str(message or "Errore").replace("\\r", " ").replace("\\n", " ")
        if code in _IT and reason.lower().startswith(
                ("file not found", "not found", "forbidden")):
            reason = _IT[code]
        corpo = ("<!DOCTYPE html><html lang=\\"it\\"><head><meta charset=\\"utf-8\\">"
                 "<title>Lezione</title><style>"
                 "body{font-family:'Segoe UI',system-ui,sans-serif;background:#14110d;"
                 "color:#f8f0df;max-width:560px;margin:0 auto;padding:56px 22px;line-height:1.6}"
                 "h1{font-family:Georgia,'Times New Roman',serif;font-size:26px;"
                 "border-bottom:2px solid #f0a35e;padding-bottom:10px}"
                 "a{color:#ff9db0;font-weight:700}</style></head><body>"
                 f"<h1>{code} — {html.escape(reason)}</h1>"
                 "<p>La pagina richiesta non è disponibile.</p>"
                 "<p><a href=\\"/index.html\\">Torna alla lezione</a></p>"
                 "</body></html>").encode("utf-8")
        self.send_response(code, reason)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(corpo)
            except OSError:
                pass


def _c(code, s):
    on = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    return f"\\033[{code}m{s}\\033[0m" if on else s


def main():
    porta = _porta_libera()
    url = f"http://localhost:{porta}/index.html"
    print(_c("1;35", "=" * 56), flush=True)
    print(_c("1;35", "  Lezione Mindsmith"), flush=True)
    print(_c("1;35", f"  URL: {url}"), flush=True)
    print(_c("1;35", "  Chiudi questa finestra per fermare il server."), flush=True)
    print(_c("1;35", "=" * 56), flush=True)
    try:
        webbrowser.open(url)
    except Exception:
        pass
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", porta), _Silenzioso)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\\nServer fermato.")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except Exception:
        pass
    main()
'''

BAT = """@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
title Lezione Mindsmith
where python >nul 2>nul
if errorlevel 1 (
  echo Python non trovato.
  echo Apri direttamente index.html nel browser: funziona lo stesso.
  pause
  exit /b 1
)
python avvia_qui.py
pause
"""

LEGGIMI = """LEZIONE: {name}

COME AVVIARLA (2 modi)
  1) Doppio clic su start_lesson.bat
     -> apre un piccolo server locale e la lezione nel browser
        (serve Python installato)
  2) Apri direttamente index.html con un doppio clic
     -> funziona anche senza Python e offline

CONTENUTO DELLA LEZIONE
  - Player interattivo di sole slide di testo: ogni slide ha la sua
    Spiegazione scritta, piu' attivita' con correzione automatica
  - Attività: quiz, Vero/Falso, Compila il vuoto, Ordina la sequenza,
    Cosa faresti?, Trova l'errore, abbinamenti, smista nelle categorie,
    flashcard, quaderno, sfida finale lampo
  - Punteggio, stelle, medaglia e badge; tema chiaro/scuro, modalita'
    esame, panoramica di tutte le slide (tasto O), accessibilita'
  - A fine lezione lo studente scarica il proprio report (CSV/JSON/PDF):
    nessun dato viene inviato a un server
  - Non serve internet e non serve installare niente per vederla

CONSIGLI PER IL DOCENTE
  - In classe: proiettare e rispondere insieme, oppure far avanzare gli
    studenti in autonomia.
  - Tastiera: frecce per cambiare slide, O panoramica, N prossima
    attivita', C concentrazione (Esc per uscire), S segnalibro,
    F cerca nella lezione, P stampa/PDF, ? scorciatoie.
"""


def list_lessons():
    """Nomi delle lezioni esportabili: in radice (compat) e in lezioni/."""
    seen = set()
    for root in lesson_roots(BASE):
        for p in sorted(root.glob('*_lesson')):
            if p.is_dir() and (p / 'index.html').exists():
                seen.add(p.name)
    return sorted(seen)


def _scrivi_lezione(z, lesson_name, src):
    top = lesson_name
    for f in sorted(src.rglob('*')):
        # un collegamento simbolico dentro la lezione non deve portare
        # nello ZIP file esterni alla cartella
        if f.is_file() and not f.is_symlink():
            z.write(f, f'{top}/{f.relative_to(src).as_posix()}')
    # launcher autocontenuti dentro la stessa cartella lezione
    z.writestr(f'{top}/avvia_qui.py', AVVIA_PY)
    z.writestr(f'{top}/start_lesson.bat', BAT)
    z.writestr(f'{top}/LEGGIMI.txt', LEGGIMI.format(name=lesson_name))


def zip_bytes(lesson_name, base=None):
    """ZIP della lezione in memoria (per il download dal pannello).

    Stesse garanzie di `export()`: nome validato, percorso confinato dentro
    BASE, symlink esclusi e launcher autocontenuti inclusi. `base` permette
    al pannello di passare la propria cartella (e ai test la tmp_path).
    """
    base = Path(base) if base else BASE
    if (not lesson_name or "\x00" in lesson_name or "/" in lesson_name
            or "\\" in lesson_name or ".." in lesson_name):
        raise ValueError("Nome lezione non valido.")
    src = resolve_lesson_path(base, lesson_name)
    if not src.exists() or not src.is_dir():
        raise ValueError("Lezione non trovata.")
    src = src.resolve()
    try:
        src.relative_to(base.resolve())
    except Exception:
        raise ValueError("Percorso lezione fuori da BASE.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        _scrivi_lezione(z, lesson_name, src)
    return buf.getvalue()


def export(lesson_name=None):
    if not lesson_name:
        lessons = list_lessons()
        if not lessons:
            print('ERRORE: nessuna cartella *_lesson trovata')
            return None
        lesson_name = lessons[0]
        if len(lessons) > 1:
            print('Lezioni disponibili: ' + ', '.join(lessons))
            print(f"Uso la prima: {lesson_name} (passa il nome per sceglierne un'altra)")
    if "\x00" in lesson_name or "/" in lesson_name or "\\" in lesson_name or ".." in lesson_name:
        print(f'ERRORE: nome lezione non valido: {lesson_name}')
        return None
    src = resolve_lesson_path(BASE, lesson_name)
    if not src.exists() or not src.is_dir():
        print(f'ERRORE: cartella {lesson_name} non trovata')
        return None
    src = src.resolve()
    try:
        src.relative_to(BASE.resolve())
    except Exception:
        print(f'ERRORE: percorso lezione fuori da BASE: {lesson_name}')
        return None
    out = BASE / f'{lesson_name}_export.zip'
    # .part + os.replace: un'interruzione lasciava uno ZIP con CRC valido solo
    # per meta', che sembra utilizzabile ma non e'.
    tmp = out.with_suffix('.zip.part')
    try:
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
            _scrivi_lezione(z, lesson_name, src)
        os.replace(tmp, out)   # publish atomico: mai uno ZIP a meta'
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    mb = out.stat().st_size / 1024 / 1024
    print(f'Export OK: {out.name} ({mb:.1f} MB)')
    print(f'  → apri {lesson_name}/start_lesson.bat oppure {lesson_name}/index.html')
    return out


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')  # type: ignore[union-attr]
    except Exception:
        pass
    if len(sys.argv) > 1 and sys.argv[1] in ('--list', '-l'):
        for n in list_lessons():
            print(n)
    else:
        name = sys.argv[1] if len(sys.argv) > 1 else None
        export(name)
