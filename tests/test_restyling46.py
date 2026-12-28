# -*- coding: utf-8 -*-
"""Restyling 46: il log del pannello ACCODA i delta del polling (prima ogni
batch sostituiva il testo e si vedevano solo le ultime righe), pulsante
"Vai in fondo", parser multipart che non mangia i CRLF finali dei file.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PANEL_JS = (BASE / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
PANEL_HTML = (BASE / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
PANEL_CSS = (BASE / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")


# --------------------------------------------------------------- multipart
def _body(files):
    bnd = "XBOUND"
    out = b""
    for nome, dati in files:
        out += (f'--{bnd}\r\nContent-Disposition: form-data; name="file"; '
                f'filename="{nome}"\r\n\r\n').encode() + dati + b"\r\n"
    out += f"--{bnd}--\r\n".encode()
    return out, f"multipart/form-data; boundary={bnd}"


def test_multipart_preserva_i_crlf_finali_del_file():
    from tools.multipart import parse_multipart
    body, ct = _body([("a.docx", b"DATA\r\n"), ("b.txt", b"ciao")])
    files = parse_multipart(body, ct)
    assert files == [("a.docx", b"DATA\r\n"), ("b.txt", b"ciao")]


def test_multipart_rifiuta_senza_boundary_e_vuoti():
    import pytest
    from tools.multipart import parse_multipart
    with pytest.raises(ValueError):
        parse_multipart(b"x", "text/plain")
    body, ct = _body([("vuoto.docx", b"")])
    with pytest.raises(ValueError):
        parse_multipart(body, ct)


# --------------------------------------------------------------- log pannello
def test_addlog_accoda_con_cursore_monotono():
    assert "function addLog(lines, accoda)" in PANEL_JS
    assert "el.textContent += lines.join" in PANEL_JS
    # il primo batch e i troncamenti sostituiscono, i delta accodano
    assert "!s.truncated && !primo" in PANEL_JS


def test_pulsante_vai_in_fondo():
    assert 'id="btnLogBottom"' in PANEL_HTML
    assert "btnLogBottom" in PANEL_JS and ".logbottom" in PANEL_CSS
    assert "_logEl.addEventListener('scroll'" in PANEL_JS
