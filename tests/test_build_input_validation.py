# -*- coding: utf-8 -*-
"""Regressione: input troppo corto va rifiutato prima di creare lock/file."""

import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def test_build_from_text_rifiuta_testo_troppo_corto():
    import new_lesson

    with pytest.raises(ValueError, match="troppo breve"):
        new_lesson.build_from_text("   ciao   ", title="x")


def test_build_from_topic_rifiuta_descrizione_troppo_corta():
    import new_lesson

    with pytest.raises(ValueError, match="troppo breve"):
        new_lesson.build_from_topic(" breve ")


def test_build_from_sources_tutte_fallite_errore_chiaro(monkeypatch):
    import new_lesson
    import sources

    monkeypatch.setattr(new_lesson, "_lock_build", lambda: True)
    monkeypatch.setattr(new_lesson, "_unlock_build", lambda: None)
    monkeypatch.setattr(new_lesson, "_set_progress", lambda *a, **k: None)

    def boom(_src):
        raise RuntimeError("rete giu")

    monkeypatch.setattr(sources, "extract_source", boom)

    with pytest.raises(ValueError, match="Nessuna delle fonti"):
        new_lesson.build_from_sources(["https://a.example/1", "https://b.example/2"])


def test_build_from_sources_parziale_continua(monkeypatch):
    import new_lesson
    import sources

    monkeypatch.setattr(new_lesson, "_lock_build", lambda: True)
    monkeypatch.setattr(new_lesson, "_unlock_build", lambda: None)
    monkeypatch.setattr(new_lesson, "_set_progress", lambda *a, **k: None)

    def fake_extract(src):
        if "bad" in src:
            raise RuntimeError("timeout")
        return {"title": f"Titolo {src}", "sections": [{"heading": "H", "paras": ["p"]}]}

    catturato = {}

    def fake_impl(*args, **kwargs):
        catturato["ext"] = kwargs.get("ext")
        catturato["display"] = kwargs.get("display")
        return "out", True

    monkeypatch.setattr(sources, "extract_source", fake_extract)
    monkeypatch.setattr(new_lesson, "_build_impl", fake_impl)

    out, ok = new_lesson.build_from_sources([
        "https://good.example/1",
        "https://bad.example/2",
        "https://good.example/3",
    ])

    assert ok is True
    assert out == "out"
    assert catturato["ext"]["title"]
    # la fonte fallita viene saltata ma le altre restano
    assert catturato["display"].startswith("2 fonti")
    assert len(catturato["ext"]["sections"]) == 2


def test_http_get_blocca_redirect(monkeypatch):
    from tools import sources

    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1): return b"ok"
        headers = {"Content-Type": "text/html"}

    def fake_open(req, timeout=None):
        # simuliamo il comportamento dell'opener stdlib: il redirect handler alza.
        raise ValueError("Redirect non consentito nel download")

    monkeypatch.setattr(sources, "_check_public_url", lambda url: url)
    monkeypatch.setattr(sources._OPENER, "open", fake_open)
    import pytest
    with pytest.raises(ValueError, match="Redirect non consentito"):
        sources._http_get("http://example.com")


def test_http_get_rifiuta_risposta_troppo_grande(monkeypatch):
    from tools import sources

    class FakeResp:
        headers = {"Content-Type": "text/plain"}
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1): return b"x" * 20

    monkeypatch.setattr(sources, "_check_public_url", lambda url: url)
    monkeypatch.setattr(sources._OPENER, "open", lambda req, timeout=None: FakeResp())
    import pytest
    with pytest.raises(ValueError, match="troppo grande"):
        sources._http_get("https://example.com", max_bytes=10)


def test_http_get_non_ritenta_su_errore_non_transitorio(monkeypatch):
    from tools import sources

    calls = {"n": 0}
    def fake_open(req, timeout=None):
        calls["n"] += 1
        raise ValueError("Indirizzo non pubblico (127.0.0.1): download rifiutato")

    monkeypatch.setattr(sources, "_check_public_url", lambda url: url)
    monkeypatch.setattr(sources._OPENER, "open", fake_open)
    monkeypatch.setattr(sources.time, "sleep", lambda *_a, **_k: None)
    import pytest
    with pytest.raises(ValueError, match="non pubblico"):
        sources._http_get("https://example.com")
    assert calls["n"] == 1


def test_http_get_ritenta_su_errore_transitorio(monkeypatch):
    from tools import sources

    calls = {"n": 0}
    class FakeResp:
        headers = {"Content-Type": "text/plain"}
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1): return b"ciao"

    def fake_open(req, timeout=None):
        calls["n"] += 1
        if calls["n"] < 2:
            raise OSError("timeout temporaneo")
        return FakeResp()

    monkeypatch.setattr(sources, "_check_public_url", lambda url: url)
    monkeypatch.setattr(sources._OPENER, "open", fake_open)
    monkeypatch.setattr(sources.time, "sleep", lambda *_a, **_k: None)
    data, ctype = sources._http_get("https://example.com")
    assert data == b"ciao"
    assert calls["n"] == 2


def test_check_public_url_blocca_localhost():
    from tools import sources
    import pytest
    with pytest.raises(ValueError, match="Host non pubblico"):
        sources._check_public_url("http://localhost:8080/x")


def test_check_public_url_blocca_schema_e_host_non_validi():
    from tools import sources
    import pytest
    with pytest.raises(ValueError, match="Schema non consentito"):
        sources._check_public_url("ftp://example.com/file")
    with pytest.raises(ValueError, match="URL senza host"):
        sources._check_public_url("http:///percorso")
    with pytest.raises(ValueError, match="Host non pubblico"):
        sources._check_public_url("http://printer.local/doc")


def test_check_public_url_blocca_dns_non_risolvibile(monkeypatch):
    from tools import sources
    import pytest
    import socket

    def boom(*a, **k):
        raise socket.gaierror("nope")
    monkeypatch.setattr(sources.socket, "getaddrinfo", boom)
    with pytest.raises(ValueError, match="Host non risolvibile"):
        sources._check_public_url("https://example.invalid/x")


def test_check_public_url_blocca_ip_privati(monkeypatch):
    from tools import sources
    import pytest

    def fake_getaddrinfo(host, port, *a, **k):
        return [(None, None, None, None, ("127.0.0.1", port))]
    monkeypatch.setattr(sources.socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(ValueError, match="Indirizzo non pubblico"):
        sources._check_public_url("https://example.com/")


def test_check_public_url_accetta_ip_pubblico(monkeypatch):
    from tools import sources

    def fake_getaddrinfo(host, port, *a, **k):
        return [(None, None, None, None, ("93.184.216.34", port))]
    monkeypatch.setattr(sources.socket, "getaddrinfo", fake_getaddrinfo)
    assert sources._check_public_url("https://example.com/") == "https://example.com/"
