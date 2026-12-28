# -*- coding: utf-8 -*-
"""Giro 53: cache della compressione gzip (stesso payload per tutti i tablet,
invalidato da mtime/dimensione), CSP e Permissions-Policy su ogni risposta,
bind LAN di start_lesson solo su richiesta esplicita, campo morto rimosso
dall'estrattore HTML.
"""
import functools
import gzip
import hashlib
import http.client
import http.server
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def test_gzip_cache_riusa_e_si_invalida_col_file(tmp_path):
    import start_lesson as sl

    f = tmp_path / "a.css"
    f.write_bytes(b"body{color:red}\n" * 300)
    with sl._GZ_LOCK:
        sl._GZ_CACHE.clear()

    primo = sl._gzip_cached(str(f))
    secondo = sl._gzip_cached(str(f))
    assert primo and primo is secondo, "la seconda richiesta ha ricompresso il file"
    assert gzip.decompress(primo).startswith(b"body{color:red}")

    vecchio_mtime = f.stat().st_mtime_ns
    f.write_bytes(b"body{color:blue}\n" * 400)
    os.utime(f, ns=(vecchio_mtime, vecchio_mtime + 2_000_000_000))
    terzo = sl._gzip_cached(str(f))
    assert terzo is not primo, "il file cambiato ha riusato il gzip vecchio"
    assert gzip.decompress(terzo).startswith(b"body{color:blue}")


def test_csp_e_permessi_su_ogni_risposta():
    import start_lesson as sl

    root = Path(tempfile.mkdtemp())
    (root / "a.css").write_bytes(b"body{color:red}\n" * 200)
    handler = functools.partial(sl._RangeHandler, directory=str(root))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/a.css", headers={"Accept-Encoding": "gzip"})
        r = c.getresponse()
        r.read()
        testate = [(k.lower(), v) for k, v in r.getheaders()]
        c.close()
    finally:
        httpd.shutdown()
        shutil.rmtree(root, ignore_errors=True)

    valori = dict(testate)
    nomi = [k for k, _ in testate]
    csp = valori.get("content-security-policy", "")
    assert "default-src 'self'" in csp
    assert "object-src 'none'" in csp
    assert "base-uri 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert valori.get("permissions-policy") == "camera=(), microphone=(), geolocation=()"
    assert nomi.count("content-security-policy") == 1
    assert nomi.count("x-frame-options") == 1


def test_lan_solo_su_richiesta_esplicita():
    src = (BASE / "src" / "start_lesson.py").read_text(encoding="utf-8")
    corpo = src.split("def serve(")[1]
    assert 'host = "0.0.0.0" if os.environ.get("LEZIONI_LAN") == "1" else "127.0.0.1"' in corpo
    assert "find_port(host=host)" in corpo
    assert "ThreadingHTTPServer((host, port)" in corpo
    assert 'if host == "0.0.0.0":' in corpo


class _RispostaFinta:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def read(self, n=-1):
        if n < 0:
            n = len(self.data) - self.pos
        pezzo = self.data[self.pos:self.pos + n]
        self.pos += len(pezzo)
        return pezzo

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_whisper_download_verificato_con_sha256(tmp_path, monkeypatch):
    from tools import whisper_cpp as w

    data = b"x" * 1_000_001
    monkeypatch.setattr(w, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(w.urllib.request, "urlopen",
                        lambda url, timeout: _RispostaFinta(data))
    monkeypatch.setitem(w._MODEL_SHA256, "tiny", hashlib.sha256(data).hexdigest())
    p = w.model_path("tiny")
    assert p.read_bytes() == data


def test_whisper_download_manomesso_rifiutato(tmp_path, monkeypatch):
    from tools import whisper_cpp as w

    data = b"y" * 1_000_001
    monkeypatch.setattr(w, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(w.urllib.request, "urlopen",
                        lambda url, timeout: _RispostaFinta(data))
    monkeypatch.setitem(w._MODEL_SHA256, "tiny", "0" * 64)
    with pytest.raises(RuntimeError, match="SHA-256"):
        w.model_path("tiny")
    assert not (tmp_path / "ggml-tiny.bin").exists()
    assert not (tmp_path / "ggml-tiny.part").exists()


def test_upload_non_puo_usurpare_il_nome_di_un_export(tmp_path):
    from tools.uploads import save_upload
    with pytest.raises(ValueError, match="riservato"):
        save_upload(tmp_path, "male_singola.html", b"<script>alert(1)</script>",
                    {".html"}, 1000)
    assert not (tmp_path / "male_singola.html").exists()


def test_estrattore_html_senza_campo_morto():
    from tools.sources import _HtmlExtractor
    h = _HtmlExtractor()
    assert not hasattr(h, "sections")
    assert h._head_buf == ""
    h.feed("<h2>Titolo</h2><p>Testo</p>")
    h.close()
    assert h.paras == [{"heading": "Titolo", "paras": ["Testo"]}]
