# -*- coding: utf-8 -*-
"""Server locale per le lezioni: prova le porte 8341-8350, apre il browser.
Uso:
  python start_lesson.py [cartella_lezione]
  python start_lesson.py --list   (elenca le lezioni *_lesson)
"""
import functools
import gzip
import html
import http.server
import io
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
from collections import OrderedDict
from pathlib import Path

BASE = Path(__file__).resolve().parent


def _c(code, s):
    """Colore ANSI solo su terminale vero (come check_env/avvia/selftest)."""
    on = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    return f"\033[{code}m{s}\033[0m" if on else s

try:
    sys.path.insert(0, str(BASE / "tools"))
    from common import load_config
    from http_safety import safe_request_path
    DEFAULT_PORT = int(load_config().get("porta", 8341))
except Exception:
    DEFAULT_PORT = 8341
    safe_request_path = None  # guardia anti-traversal non disponibile


def list_lesson_dirs():
    """Cartelle *_lesson con l'index del player, anche se i dati non ci sono."""
    return sorted(p for p in BASE.glob("*_lesson") if p.is_dir() and (p / "index.html").exists())


def list_lessons():
    """Lezioni COMPLETE, cioè apribili.

    Serve anche `lesson-data.js`: il player lo carica per primo e, se manca,
    lo studente cade su un 404 e su una pagina bianca. Una build interrotta
    (Ctrl+C, rete caduta, errore in sintesi) scrive il player prima dell'audio
    e i dati solo alla fine: la cartella a meta' finiva cosi' nell'indice e
    nel pannello come se fosse pronta. Il pannello la mostra lo stesso, ma
    etichettata "incompleta" e senza link (vedi tools/lesson_admin.lesson_info).
    """
    return [p for p in list_lesson_dirs() if (p / "lesson-data.js").is_file()]


def find_port(start=DEFAULT_PORT, tries=10, host="127.0.0.1"):
    """Prima porta libera tra `start` e `start + tries`, provando a legarla
    davvero (bind): un semplice test di connessione può dare falsi positivi.
    Ritorna None se non c'è nessuna porta disponibile."""
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    return None


# ------------------------------------------------------------ gzip in cache
# La compressione era rifatta a ogni richiesta: con 30 tablet in classe lo
# stesso main.js veniva compresso 30 volte, e anche le rivalidazioni (304)
# pagavano il prezzo della compressione prima di scoprire che il file non era
# cambiato. La chiave include mtime_ns e dimensione, quindi una lezione
# rigenerata invalida da sola le voci vecchie; il tetto evita di tenere in RAM
# tutto il catalogo.
_GZ_CACHE = OrderedDict()
_GZ_LOCK = threading.Lock()
_GZ_MAX_BYTES = 8 * 1024 * 1024
_GZ_MAX_ENTRIES = 64


def _gzip_cached(path):
    """Byte gzip del file, riusando il risultato se il file non è cambiato."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (os.path.normcase(os.path.abspath(path)), st.st_mtime_ns, st.st_size)
    with _GZ_LOCK:
        cached = _GZ_CACHE.get(key)
        if cached is not None:
            _GZ_CACHE.move_to_end(key)
            return cached
    try:
        with open(path, "rb") as f:
            body = f.read()
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=6, mtime=0) as gz:
            gz.write(body)
        payload = buf.getvalue()
    except OSError:
        return None
    # su file piccoli il gzip può essere più grande: non serve
    if len(payload) >= len(body):
        return None
    with _GZ_LOCK:
        _GZ_CACHE[key] = payload
        _GZ_CACHE.move_to_end(key)
        totale = sum(len(v) for v in _GZ_CACHE.values())
        while len(_GZ_CACHE) > _GZ_MAX_ENTRIES or totale > _GZ_MAX_BYTES:
            _, vecchio = _GZ_CACHE.popitem(last=False)
            totale -= len(vecchio)
    return payload


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    """Come SimpleHTTPRequestHandler ma senza log per ogni richiesta, con
    compressione gzip e intestazioni di cache coerenti col versioning.

    Tre livelli, per non confondere "cambia spesso" con "cambia sempre":

    - `index.html` → `no-store`: non può mai arrivare stantio, perché è il
      documento che decide quali versioni di css/js caricare;
    - file con `?v=<sha1>` → `immutable` per un anno: l'hash cambia a ogni
      rigenerazione, quindi l'URL cambia e la cache può essere tenuta per
      sempre (seconda apertura della stessa lezione: 0 byte, prima li rileggeva
      tutti con un 304 ciascuno);
    - tutto il resto → `no-cache`: si rivalida, ma senza scaricare di nuovo
      se il file non è cambiato.
    """

    _GZIP_TYPES = {".html", ".css", ".js", ".json", ".svg", ".webmanifest", ".vtt"}
    _IMMUTABLE = (".css", ".js", ".webmanifest")

    def log_message(self, *args):
        pass

    def log_error(self, *args):
        pass

    def _cache_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        # niente framing (clickjacking sul pannello) e niente Referer verso
        # l'esterno: copre lezioni, hub e — via ereditarieta' — il pannello
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Permissions-Policy",
                         "camera=(), microphone=(), geolocation=()")
        # CSP: il player e il pannello usano CSS/JS inline per scelta (un solo
        # file, nessuna richiesta extra), quindi `unsafe-inline` resta; il
        # resto chiude plugin, <base> iniettati, form esterni e — soprattutto —
        # l'esfiltrazione verso altri host se un contenuto riuscisse a
        # iniettare markup. `frame-ancestors` raddoppia X-Frame-Options per i
        # browser che lo preferiscono.
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "media-src 'self' blob:; connect-src 'self'; "
                         "font-src 'self'; object-src 'none'; base-uri 'none'; "
                         "form-action 'self'; frame-ancestors 'none'")
        path = (getattr(self, "path", "") or "").split("?", 1)[0].lower()
        if path.endswith(".mp3"):
            self.send_header("Cache-Control", "private, no-cache")
            return
        ext = os.path.splitext(path)[1]
        if ext in self._IMMUTABLE and "?v=" in (getattr(self, "path", "") or ""):
            # URL content-hashed: la cache può essere tenuta, cambia l'URL al cambio
            self.send_header("Cache-Control", "private, max-age=31536000, immutable")
            return
        if path.endswith((".html", "/")) or not ext:
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
            return
        self.send_header("Cache-Control", "private, no-cache")

    def _vuole_gzip(self, ext):
        try:
            enc = (self.headers.get("Accept-Encoding") or "").lower()
            return "gzip" in enc and ext in self._GZIP_TYPES
        except Exception:
            return False

    def send_header(self, keyword, value):
        # Una sola Cache-Control e un solo nosniff per risposta: il pannello
        # (che eredita questo handler) ne manda gia' una sua via _json, e due
        # intestazioni omonime finivano ai client come valori duplicati.
        low = keyword.lower()
        if low in ("cache-control", "x-content-type-options",
                   "x-frame-options", "referrer-policy", "permissions-policy",
                   "content-security-policy"):
            sent = getattr(self, "_hdr_sent", None)
            if sent is None:
                sent = self._hdr_sent = set()
            if low in sent:
                return
            sent.add(low)
        # Con il gzip attivo Content-Length deve valere la lunghezza del corpo
        # COMPRESSO, non quella del file. Si corregge qui, sul percorso
        # standard di SimpleHTTPRequestHandler: costruire le intestazioni a
        # mano produceva una risposta che Chrome rifiutava per i fogli di stile
        # (caricati ma con ZERO regole → pagina bianca e disordinata).
        if keyword == 'Content-Length' and getattr(self, "_gz", None) is not None:
            value = str(len(self._gz))
        super().send_header(keyword, value)

    def end_headers(self):
        self._cache_headers()
        if getattr(self, "_gz", None) is None:
            # Accept-Ranges ha senso solo su risposte non compresse: i byte
            # citati dai Range sarebbero quelli codificati, non quelli del file
            self.send_header("Accept-Ranges", "bytes")
        else:
            self.send_header("Accept-Ranges", "none")
        if getattr(self, "_gz", None) is not None:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        super().end_headers()

    def send_error(self, code, message=None, explain=None):
        """Pagina di errore in livrea (mai la pagina di fabbrica dello stdlib,
        viola e in inglese): stesso foglio dell'hub, un solo sorgente di
        stile. Vale per lezioni, hub e — per ereditarieta' — pannello."""
        try:
            # lo stdlib passa il suo motivo inglese come messaggio esplicito
            # ("File not found"): per i codici in mappa vince l'italiano,
            # i nostri messaggi (gia' italiani) restano intatti
            _msg = str(message or "")
            _it = _ERROR_IT.get(code)
            _en = ("file not found", "not found", "forbidden", "bad request",
                   "unsupported method", "internal server error",
                   "range not satisfiable", "request range")
            if _it and (not _msg or _msg.strip().lower().startswith(_en)):
                reason = _it
            else:
                reason = _msg or self.responses.get(code, ("Errore",))[0]
        except Exception:
            reason = "Errore"
        reason = reason.replace("\r", " ").replace("\n", " ")
        body = _error_page(code, reason).encode("utf-8")
        self.send_response(code, reason)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_head(self):
        """Comprime i tipi testuali se il client accetta gzip.

        main.css (57 KB) + main.js (107 KB) + lesson-data.js (22 KB) +
        index.html sono ~192 KB di testo quasi incomprimibile: gzip li porta a
        ~47 KB. Su una classe da 30 tablet è la differenza fra una lezione che
        si apre subito e una che arranca sul Wi-Fi.

        Il corpo viene compresso PRIMA di `super().send_head()`, così
        Content-Length riflette la lunghezza reale.
        """
        self._gz = None
        path = (getattr(self, "path", "") or "").split("?", 1)[0].lower()
        ext = os.path.splitext(path)[1]
        if self._vuole_gzip(ext):
            file_path = self._file_for_gzip()
            if file_path is not None:
                self._gz = _gzip_cached(file_path)
        return super().send_head()

    def copyfile(self, source, outputfile):
        if getattr(self, "_gz", None) is not None:
            outputfile.write(self._gz)
            return
        super().copyfile(source, outputfile)

    def _file_for_gzip(self):
        """File che SimpleHTTPRequestHandler servirebbe, senza leggerlo.

        Nessun path traversal: translate_path è già vincolata.
        """
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            path = os.path.join(path, "index.html")
        return path if os.path.isfile(path) else None


class _RangeHandler(_QuietHandler):
    """Serve i file MP3 con supporto Range (richieste parziali): senza, alcuni
    browser non permettono di spostare il cursore della traccia né di riprendere
    il download. Solo per l'audio, il resto va bene così com'è."""

    def do_GET(self):
        # anti-traversal prima di qualsiasi translate_path (guardia condivisa
        # con panel.py: la conclusiva del pannello non deve vivere in questo file)
        if safe_request_path is None:
            self.send_error(500, "Guardia anti-traversal non disponibile")
            return
        try:
            parsed = urllib.parse.urlparse(self.path)
            if safe_request_path(parsed.path, BASE) is None:
                self.send_error(404, "Non disponibile")
                return
        except Exception:
            self.send_error(404, "Non disponibile")
            return
        if not self.translate_path(self.path).lower().endswith(".mp3"):
            return super().do_GET()
        rng = self.headers.get("Range")
        if not rng:
            return super().do_GET()
        try:
            f = open(self.translate_path(self.path), "rb")
        except OSError:
            return super().do_GET()
        with f:
            f.seek(0, 2)
            size = f.tell()
            if size == 0:
                # file vuoto: qualunque 206 prometterebbe piu' byte di quanti
                # esistano e il browser (che si aspetta l'audio) si bloccherebbe
                # aspettando dati che non arriveranno
                self.send_error(416, "File vuoto")
                return
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
            if not m:
                return super().do_GET()
            primo, secondo = m.group(1), m.group(2)
            if primo == "" and secondo == "":
                return super().do_GET()
            if primo == "":
                # suffisso: "bytes=-500" = ULTIMI 500 byte. Prima partiva da 0
                # e serviva 0-500, cioe' l'inizio del file invece della coda.
                n = int(secondo)
                if n <= 0:
                    self.send_error(416, "Range non soddisfacibile")
                    return
                start = max(0, size - n)
                end = size - 1
            else:
                start = int(primo)
                end = int(secondo) if secondo else size - 1
                if start >= size:
                    self.send_error(416, "Range non soddisfacibile")
                    return
                end = min(end, size - 1)
            if end < start:
                self.send_error(416, "Range non soddisfacibile")
                return
            f.seek(start)
            self.send_response(206)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            if self.command != "HEAD":
                remaining = end - start + 1
                while remaining > 0:
                    chunk = f.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)


def _is_safe_request_path(path, allowed_names):
    """Anti-traversal: decodifica %2e, blocca .. e verifica che il path risolto resti dentro allowed.

    Usa la guardia condivisa `http_safety.safe_request_path`: la stessa
    logica era prima implementata qui E in panel.py, con criteri leggermente
    diversi (drift garantito). In più la conclusiva del pannello viveva in
    questo file, che ha una responsibility completamente diversa.
    """
    try:
        dec = urllib.parse.unquote(path)
    except Exception:
        return False
    parts = [p for p in dec.strip("/").split("/") if p]
    if not parts:
        return True  # "/" o "/index.html" gestiti prima
    if safe_request_path is None:
        return False
    first = parts[0]
    if first not in allowed_names:
        return False
    target = safe_request_path(path, BASE)
    if target is None:
        return False
    try:
        # deve restare dentro BASE/first
        target.relative_to((BASE / first).resolve())
        (BASE / first).resolve().relative_to(BASE.resolve())
    except Exception:
        return False
    return True


_HUB_CSS_FILE = Path(__file__).resolve().parent / "tools" / "hub.css"


# Motivi italiani per i codici che lo stdlib segnala da solo (file mancante,
# metodo non supportato): senza, la riga del titolo uscirebbe in inglese.
_ERROR_IT = {
    400: "Richiesta non valida",
    403: "Accesso negato",
    404: "Pagina non trovata",
    416: "Intervallo non soddisfacibile",
    500: "Errore del server",
    501: "Metodo non supportato",
}


def _error_page(code, reason):
    """Pagina di errore in livrea dell'hub (usata da send_error)."""
    titolo = f"{code} — {html.escape(str(reason))}"
    return ("<!DOCTYPE html><html lang=\"it\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>{titolo} · Lezioni</title><style>"
            + _hub_css()
            + "</style></head><body>"
            '<div class="grid"><p class="empty">'
            f"<b>{titolo}</b><br>La pagina richiesta non è disponibile.<br>"
            '<a class="op" href="/">Torna all\'elenco delle lezioni →</a>'
            "</p></div></body></html>")


def _hub_css():
    """Stili della pagina indice.

    Erano ~15 regole CSS dentro una stringa Python: non formattate, non
    ispezionabili, e un errore di sintassi non poteva essere rilevato da
    nessuno. Ora stanno in `tools/hub.css`.
    """
    try:
        return _HUB_CSS_FILE.read_text(encoding="utf-8")
    except OSError:
        # senza il file la pagina resta usabile, solo senza stile
        return "body{font-family:system-ui,sans-serif}"


def _titolo_lezione(p):
    """Titolo leggibile per l'hub: il campo `titolo` in testa a lesson-data.js
    (bastano i primi 64KB), con ripiego sullo slug della cartella. Gli
    studenti vedono "Il sistema solare", non "IL_SISTEMA_SOLARE_lesson"."""
    try:
        with open(p / "lesson-data.js", encoding="utf-8", errors="replace") as f:
            testa = f.read(65536)
        m = re.search(r'"titolo"\s*:\s*"((?:[^"\\]|\\.)*)"', testa)
        if m:
            titolo = json.loads('"' + m.group(1) + '"').strip()
            if titolo:
                return titolo[:120]
    except Exception:
        pass
    return p.name.replace("_lesson", "").replace("_", " ")


def _hub_page():
    """Pagina indice che elenca tutte le lezioni disponibili (solo quelle,
    nient'altro del progetto è esposto)."""
    lessons = list_lessons()
    # le piu' recenti in cima: chi apre l'hub in classe cerca l'ultima lezione,
    # non una in ordine alfabetico. L'ordinamento e' solo di presentazione:
    # list_lessons()/list_lesson_dirs() restano stabili per API e pannello.
    def _recente(p):
        try:
            return (p / "index.html").stat().st_mtime
        except OSError:
            return 0
    lessons.sort(key=_recente, reverse=True)
    parti = []
    for l in lessons:
        try:
            quando = time.strftime("%d/%m/%Y", time.localtime(_recente(l)))
        except (OSError, ValueError):
            quando = ""
        titolo = f' title="Aggiornata il {quando}"' if quando else ""
        parti.append(
            f'<a class="card"{titolo} href="/{html.escape(l.name)}/index.html">'
            f'<span class="ic">🎓</span><span class="nm">{html.escape(_titolo_lezione(l))}</span>'
            f'<span class="op">Apri →</span></a>')
    items = "".join(parti)
    sottotitolo = (f"{len(lessons)} lezioni · scegli la lezione da aprire"
                   if lessons else "Scegli la lezione da aprire")
    if not items:
        items = '<p class="empty">Nessuna lezione generata: lancia AVVIA.bat per crearne una.</p>'
    return ("<!DOCTYPE html><html lang=\"it\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1, viewport-fit=cover\">"
            "<meta name=\"theme-color\" content=\"#0d1628\">"
            "<link rel=\"icon\" href=\"data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path fill='%23e5566f' d='M12 1.6c.9 5.1 3.4 7.6 8.5 8.5-5.1.9-7.6 3.4-8.5 8.5-.9-5.1-3.4-7.6-8.5-8.5C9.8 3.4 11.1 6.7 12 1.6z'/></svg>\">"
            "<title>Lezioni disponibili</title><style>"
            + _hub_css()
            + "</style></head><body>"
            f'<h1>🎓 Lezioni disponibili</h1><div class="sub">{html.escape(sottotitolo)}</div>'
            '<input class="search" id="hubq" type="search" autocomplete="off" '
            'placeholder="Cerca una lezione…" aria-label="Cerca una lezione">'
            f'<div class="grid">{items}'
            '<p class="empty" id="hubnone" style="display:none">Nessuna lezione trovata: prova a cancellare la ricerca.</p></div>'
            "<script>var q=document.getElementById('hubq');"
            "q.addEventListener('input',function(){var v=q.value.toLowerCase();var vis=0;"
            "var cards=document.querySelectorAll('.grid .card');"
            "cards.forEach(function(c){var on=c.textContent.toLowerCase().indexOf(v)>-1;"
            "c.style.display=on?'':'none';if(on)vis++;});"
            "document.getElementById('hubnone').style.display=(cards.length&&!vis)?'':'none';});</script>"
            '</body></html>')


def serve(lesson_dir=None, port=None):
    if lesson_dir is None:
        lessons = list_lessons()
        if not lessons:
            print(_c("31", "Nessuna lezione trovata. Genera prima una lezione."))
            sys.exit(1)
        lesson_dir = lessons[0].name
        if len(lessons) > 1:
            print(f"  ({len(lessons)} lezioni trovate: la pagina iniziale è l'indice)")
            lesson_dir = None
    if lesson_dir is not None:
        lesson = BASE / lesson_dir
        if not lesson.exists():
            print(_c("31", f"ERRORE: cartella {lesson_dir} non trovata."))
            lessons = list_lessons()
            if lessons:
                print("Lezioni disponibili:")
                for l in lessons:
                    print(f"  - {l.name}")
            sys.exit(1)
    # Listen su tutte le interfacce solo se richiesto esplicitamente, come il
    # pannello: senza LEZIONI_LAN=1 il server resta irraggiungibile dalla rete.
    host = "0.0.0.0" if os.environ.get("LEZIONI_LAN") == "1" else "127.0.0.1"
    port = port or find_port(host=host)
    if port is None:
        print(f"ERRORE: nessuna porta libera tra {DEFAULT_PORT} e "
              f"{DEFAULT_PORT + 9} (tutte occupate). Chiudi gli altri server "
              "e riprova, oppure imposta un'altra porta in config.json.")
        sys.exit(1)
    if lesson_dir is None:
        # hub: indice delle lezioni, i link puntano alle singole cartelle.
        # Sicurezza: vengono esposte SOLO le cartelle *_lesson; qualsiasi altro
        # file del progetto (config.json, sorgenti, log, .git…) risponde 404.
        _allowed = {l.name for l in list_lessons()}
        url = f"http://localhost:{port}/"
        print(_c("1;35", "=" * 60))
        print(_c("1;35", "  Indice lezioni (hub)"))
        print(_c("1;35", f"  URL: {url}"))
        print(_c("1;35", "  Premi CTRL+C per fermare il server."))
        print(_c("1;35", "=" * 60))
        hub = _hub_page()

        class _HubHandler(_QuietHandler):
            def do_GET(self):
                if self.path in ("/", "/index.html"):
                    body = hub.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if not _is_safe_request_path(self.path, _allowed):
                    self.send_error(404, "Non disponibile")
                    return
                super().do_GET()


        handler_cls = _HubHandler
        directory = str(BASE)
    else:
        url = f"http://localhost:{port}/index.html"
        print(_c("1;35", "=" * 60))
        print(_c("1;35", f"  Lezione: {lesson_dir}"))
        print(_c("1;35", f"  URL: {url}"))
        print(_c("1;35", "  Premi CTRL+C per fermare il server."))
        print(_c("1;35", "=" * 60))
        handler_cls = _RangeHandler
        directory = str(BASE / lesson_dir)
    handler = functools.partial(handler_cls, directory=directory)
    # prima si lega la porta, poi si apre il browser: nessuna corsa al primo
    # caricamento (il server è già in ascolto quando la pagina viene aperta)
    httpd = http.server.ThreadingHTTPServer((host, port), handler)
    # Solo con il bind LAN l'indirizzo di rete è davvero raggiungibile: prima
    # veniva stampato comunque, ma il server ascoltava su 127.0.0.1 e i tablet
    # non si collegavano.
    if host == "0.0.0.0":
        try:
            _s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            _s.connect(("8.8.8.8", 80))
            _ip = _s.getsockname()[0]
            _s.close()
        except Exception:
            _ip = None
        if _ip and not _ip.startswith("127."):
            print(f"  Da tablet/telefono sulla stessa rete Wi-Fi: http://{_ip}:{port}/")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServer fermato.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    args = sys.argv[1:]
    if args and args[0] == "--list":
        for l in list_lessons():
            print(l.name)
    else:
        name = args[0] if args else None
        # senza argomento: se c'è una sola lezione la serve diretta,
        # con più lezioni mostra l'indice
        serve(name)
