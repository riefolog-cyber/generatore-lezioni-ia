# -*- coding: utf-8 -*-
"""Giro 75: review — il log della GUI classica ha un tetto (non cresceva mai).

`app.App.put()` inseriva righe nel widget Text senza mai potarle: una
generazione lunga (centinaia di righe) e piu' comandi di seguito facevano
crescere memoria e tempo di ridisegno per tutta la sessione. Oltre 4000 righe
ora restano le ultime 3000.
"""
import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def test_app_put_pota_il_log(monkeypatch):
    pytest.importorskip("tkinter")
    import app

    class Root:
        def __init__(self):
            self.coda = []

        def after(self, _ms, fn):
            self.coda.append(fn)

    class Out:
        def __init__(self):
            self.ops = []

        def insert(self, *a):
            self.ops.append(("insert",) + a)

        def see(self, *a):
            self.ops.append(("see",))

        def index(self, _spec):
            return "5001.0"          # oltre il tetto di 4000 righe

        def delete(self, a, b):
            self.ops.append(("delete", a, b))

    istanza = app.App.__new__(app.App)
    istanza.root = Root()
    out = Out()
    istanza.out = out
    istanza.put("ciao")
    for fn in istanza.root.coda:
        fn()
    assert ("delete", "1.0", "2001.0") in out.ops     # tiene le ultime 3000
    # sotto il tetto non pota nulla: fake senza index non deve esplodere
    class OutCorto:
        def __init__(self):
            self.ops = []

        def insert(self, *a):
            self.ops.append(("insert",))

        def see(self, *a):
            self.ops.append(("see",))
    corto = OutCorto()
    istanza.out = corto
    istanza.put("di nuovo")
    for fn in istanza.root.coda:
        fn()
    assert not any(op[0] == "delete" for op in corto.ops if isinstance(op, tuple))
