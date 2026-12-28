# -*- coding: utf-8 -*-
"""Giro 92: review, performance e follow-up (senza nuovo layer grafico).

- whisper.cpp: un solo download del modello alla volta, temporaneo univoco,
  processo figlio riatteso dopo il kill e stderr chiuso;
- build da testo incollato: se mkstemp fallisce il lock anti-concorrenza
  viene rilasciato (prima restava del processo vivo e bloccava tutte le build);
- follow-up: il pannello ricorda le opzioni avanzate di generazione.
"""
import hashlib
import sys
import tempfile
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
WHISPER_SRC = (BASE / "tools" / "whisper_cpp.py").read_text(encoding="utf-8")
LEGGIMI = (BASE / "docs" / "LEGGIMI.md").read_text(encoding="utf-8")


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


# ------------------------------------------------------------------- review
def test_whisper_un_solo_download_concorrente(tmp_path, monkeypatch):
    from tools import whisper_cpp as w

    data = b"w" * 1_000_001
    monkeypatch.setattr(w, "MODEL_DIR", tmp_path)
    monkeypatch.setitem(w._MODEL_SHA256, "tiny", hashlib.sha256(data).hexdigest())
    chiamate = []
    lock = threading.Lock()

    def finto_urlopen(url, timeout=180):
        with lock:
            chiamate.append(url)
        time.sleep(0.05)
        return _RispostaFinta(data)

    monkeypatch.setattr(w.urllib.request, "urlopen", finto_urlopen)
    risultati, errori = [], []

    def scarica():
        try:
            risultati.append(w.model_path("tiny"))
        except Exception as e:  # pragma: no cover
            errori.append(e)

    fili = [threading.Thread(target=scarica) for _ in range(4)]
    for t in fili:
        t.start()
    for t in fili:
        t.join()
    assert not errori
    assert len(risultati) == 4
    assert risultati[0] == tmp_path / "ggml-tiny.bin"
    assert len(chiamate) == 1, "il modello è stato scaricato più di una volta"
    assert not list(tmp_path.glob("*.part"))
    assert "tmp.replace(target)" in WHISPER_SRC


def test_whisper_kill_riattende_e_chiude_stderr():
    assert WHISPER_SRC.count("proc.wait(timeout=5)") >= 2
    assert 'getattr(getattr(proc, "stderr", None), "close", None)' in WHISPER_SRC


def test_build_da_testo_rilascia_il_lock_se_mkstemp_fallisce(tmp_path, monkeypatch):
    import new_lesson as nl

    lock_file = tmp_path / ".build.lock"
    monkeypatch.setattr(nl, "LOCK", lock_file)
    monkeypatch.setattr(nl, "BASE", tmp_path)

    def mkstemp_rotto(*a, **kw):
        raise OSError("disco pieno")

    monkeypatch.setattr(tempfile, "mkstemp", mkstemp_rotto)
    try:
        nl.build_from_text("x" * 80)
        raise AssertionError("mkstemp doveva fallire")
    except OSError as e:
        assert "disco pieno" in str(e)
    assert not lock_file.exists(), "il lock è rimasto acquisito dopo l'errore"


# ---------------------------------------------------------------- follow-up
def test_pannello_ricorda_le_opzioni_avanzate():
    assert "const OPT_KEY = 'panel-opzioni';" in PANEL_JS
    assert "const OPT_IDS = ['forceAll', 'singleAll', 'whisperAudio'];" in PANEL_JS
    assert "function _caricaOpzioni()" in PANEL_JS
    assert "function _salvaOpzioni()" in PANEL_JS
    assert "_caricaOpzioni();" in PANEL_JS
    assert "if (e.key === OPT_KEY) _caricaOpzioni();" in PANEL_JS
    assert "Restyling 92" in LEGGIMI or "Giro 92" in LEGGIMI
