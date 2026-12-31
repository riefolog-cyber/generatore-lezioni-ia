# -*- coding: utf-8 -*-
"""Mini GUI (tkinter, solo standard library) per generare e avviare lezioni.

- Verifica ambiente
- Anteprima veloce del docx (moduli/quiz, senza audio)
- Generazione completa
- Apri lezione nel browser
- Esporta ZIP

Nota tecnica: ogni comando gira in un thread separato; tutte le modifiche ai
widget avvengono sul thread principale via root.after (tkinter non è thread-safe).
"""
import shutil
import subprocess
import sys
import threading
from pathlib import Path
import tkinter as tk
from tkinter import Tk, Button, Listbox, Text, Label, END, SINGLE, Checkbutton, BooleanVar
from tkinter import filedialog, messagebox

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

# livrea Rinascita (restyling 100): stessa carta/inchiostro caldi del
# pannello web, senza ombre ne' angoli tondi; i bottoni sono piatti e
# "Genera" e' quello d'accento con testo in inchiostro scuro (contrasto AA).
BG = "#1a150d"
CARD = "#221a10"
HAIR = "#40341f"
INK = "#f8f0df"
INK2 = "#c4b493"
ACCENT = "#e5566f"
ACCENT_INK = "#2e1206"
LOG_BG = "#120e08"
FONT_UI = ("Segoe UI", 10)
FONT_HEAD = ("Segoe UI", 10, "bold")
FONT_DISPLAY = ("Segoe UI", 15, "bold")
_LB = dict(bg=BG, fg=INK, selectbackground=ACCENT, selectforeground=ACCENT_INK,
           highlightthickness=1, highlightbackground=HAIR, highlightcolor=ACCENT,
           relief="flat", bd=0, activestyle="none")
_BTN = dict(bg=CARD, fg=INK, activebackground="#3a2d18", activeforeground=INK,
            relief="flat", bd=0, highlightthickness=0, padx=10, pady=6,
            cursor="hand2", font=FONT_UI)
_BTN_ACCENT = dict(_BTN, bg=ACCENT, activebackground="#c9455e",
                   fg=ACCENT_INK, activeforeground=ACCENT_INK)
_ENTRY = dict(bg=CARD, fg=INK, insertbackground=INK, relief="flat", bd=0,
              highlightthickness=1, highlightbackground=HAIR,
              highlightcolor=ACCENT, font=FONT_UI)


def docx_files():
    return sorted(p.name for p in BASE.glob("*.docx"))


def lesson_dirs():
    roots = [BASE, BASE / "lezioni"]
    names = set()
    for root in roots:
        if not root.is_dir():
            continue
        for p in root.glob("*_lesson"):
            if p.is_dir() and (p / "index.html").exists():
                names.add(p.name)
    return sorted(names)


class App:
    """Tutta la GUI vive qui: stato + widget + comandi asincroni sicuri."""

    def __init__(self, root):
        self.root = root
        self.running = False
        self.actions = {}          # nome -> bottone (per abilitarli/disabilitarli)
        root.title("Simulatore Mindsmith — GUI classica (usa il pannello web: python src/panel.py)")
        root.geometry("780x640")
        root.minsize(640, 480)
        # stessa livrea del pannello web (inchiostro caldo + accento
        # rosa/arancio): le opzioni del database valgono per tutti i widget
        # classici creati dopo, senza doverle ripetere widget per widget
        root.configure(bg=BG)
        for _opt, _val in (
            ("*Font", ("Segoe UI", 10)),
            ("*background", BG),
            ("*foreground", INK),
            ("*insertBackground", INK),
            ("*activeBackground", CARD),
            ("*activeForeground", INK),
            ("*selectBackground", ACCENT),
            ("*selectForeground", ACCENT_INK),
            ("*highlightBackground", HAIR),
            ("*highlightColor", HAIR),
            ("*Text.font", ("Consolas", 10)),   # il log resta da terminale
        ):
            root.option_add(_opt, _val)

        head = tk.Frame(root, bg=BG)
        head.pack(fill="x", padx=10, pady=(10, 6))
        Label(head, text="Generatore lezioni", font=FONT_DISPLAY, bg=BG,
              fg=INK).pack(anchor="w")
        Label(head, text="GUI classica · il pannello web (python src/panel.py) ha più funzioni",
              font=FONT_UI, bg=BG, fg=INK2).pack(anchor="w")

        Label(root, text="1. Documento Word (.docx)", font=FONT_HEAD, bg=BG,
              fg=INK2).pack(anchor="w", padx=10, pady=(4, 2))
        self.lb_docx = Listbox(root, selectmode=SINGLE, height=4, **_LB)
        self.lb_docx.pack(fill="x", padx=10)

        Label(root, text="2. Lezioni generate (*_lesson)", font=FONT_HEAD, bg=BG,
              fg=INK2).pack(anchor="w", padx=10, pady=(8, 2))
        self.lb_lessons = Listbox(root, selectmode=SINGLE, height=4, **_LB)
        self.lb_lessons.pack(fill="x", padx=10)

        Label(root, text="3. Oppure genera da un link (sito web o video YouTube)",
              font=FONT_HEAD, bg=BG, fg=INK2).pack(anchor="w", padx=10, pady=(8, 2))
        url_row = tk.Frame(root, bg=BG)
        url_row.pack(fill="x", padx=10)
        self.url_var = tk.StringVar()
        tk.Entry(url_row, textvariable=self.url_var, **_ENTRY).pack(
            side="left", fill="x", expand=True, padx=(0, 4), ipady=4)
        tk.Button(url_row, text="Genera da link", command=self.do_build_url,
                  **_BTN).pack(side="left")

        self.force = BooleanVar(value=False)
        Checkbutton(root, text="Rigenera anche se esiste già (--force)",
                    variable=self.force, bg=BG, fg=INK, activebackground=BG,
                    activeforeground=INK, selectcolor=CARD,
                    highlightthickness=0).pack(anchor="w", padx=8, pady=(4, 0))

        self.out = Text(root, height=16, state="normal", bg=LOG_BG, fg="#e7d9bd",
                        insertbackground=INK, relief="flat", bd=0,
                        highlightthickness=1, highlightbackground=HAIR,
                        padx=10, pady=8)
        self.out.pack(fill="both", expand=True, padx=10, pady=(4, 10))

        self._build_bar()

        self.refresh()
        self.put("NOTA: GUI classica — il pannello web (python src/panel.py) ha più funzioni "
                 "(profilo, linguette, editor, HTML unico e trascrizione Whisper).\n")
        self.put("Pronto. 1) Verifica ambiente  2) Anteprima  3) Genera  4) Apri lezione.\n")

    # ------------------------------------------------------------ UI
    def _build_bar(self):
        bar = tk.Frame(self.root, bg=BG)
        bar.pack(fill="x", padx=10)
        entries = [
            ("Verifica ambiente", "check", self.do_check),
            ("Anteprima", "preview", self.do_preview),
            ("Genera", "build", self.do_build),
            ("Apri lezione", "open", self.do_open),
            ("Esporta ZIP", "export", self.do_export),
            ("Sfoglia/copia docx", "browse", self.do_browse),
            ("Aggiorna", "refresh", self.do_refresh),
        ]
        for txt, key, fn in entries:
            b = Button(bar, text=txt, command=fn,
                       **(_BTN_ACCENT if key == "build" else _BTN))
            b.pack(side="left", padx=(0, 4), pady=4)
            self.actions[key] = b

    def put(self, text):
        """Inserimento sicuro: sempre sul thread principale."""
        def _p():
            self.out.insert(END, text)
            # tetto al log: una generazione lunga stampa centinaia di righe e
            # il widget non veniva mai potato (memoria e ridisegno crescevano
            # per tutta la sessione). Oltre 4000 righe si tengono le ultime 3000.
            try:
                righe = int(str(self.out.index("end-1c")).split(".")[0])
                if righe > 4000:
                    self.out.delete("1.0", f"{righe - 3000}.0")
            except Exception:  # noqa: BLE001 - doppioni finti usati dai test
                pass
            self.out.see(END)
        self.root.after(0, _p)

    def set_busy(self, busy):
        def _p():
            self.running = busy
            state = "disabled" if busy else "normal"
            for b in self.actions.values():
                b.config(state=state)
        self.root.after(0, _p)

    def refresh(self):
        def _p():
            for lb, items in ((self.lb_docx, docx_files()), (self.lb_lessons, lesson_dirs())):
                lb.delete(0, END)
                for it in items:
                    lb.insert(END, it)
        self.root.after(0, _p)

    def selected(self, lb):
        s = lb.curselection()
        return lb.get(s[0]) if s else None

    def run(self, cmd):
        """Esegue un comando in un thread; output nel widget, UI mai bloccata."""
        if self.running:
            return
        self.running = True
        self.set_busy(True)
        self.put(f"\n$ {' '.join(cmd)}\n")
        display = " ".join(cmd)

        def work():
            try:
                p = subprocess.Popen(cmd, cwd=str(BASE), stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace")
                for line in p.stdout:
                    self.put(line)
                p.wait()
                self.put(f"[exit {p.returncode}]" +
                         ("" if p.returncode == 0 else "  ⚠ comando terminato con errore") + "\n")
            except Exception as e:  # noqa: BLE001
                self.put(f"ERRORE: {e}\n")
            finally:
                self.set_busy(False)
                self.refresh()
                self.put("— fine " + display + "\n")

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ azioni
    def do_check(self):
        self.run([sys.executable, str(BASE / "src" / "check_env.py")])

    def do_preview(self):
        f = self.selected(self.lb_docx)
        if not f:
            messagebox.showinfo("Anteprima",
                                "Seleziona prima un file .docx (o trascinalo nella cartella e premi Aggiorna).")
            return
        self.run([sys.executable, str(BASE / "src" / "new_lesson.py"), "preview", f])

    def do_build(self):
        f = self.selected(self.lb_docx)
        if not f:
            messagebox.showinfo("Genera", "Seleziona prima un file .docx.")
            return
        cmd = [sys.executable, str(BASE / "src" / "new_lesson.py"), "build", f]
        if self.force.get():
            cmd.append("--force")
        if messagebox.askyesno("Genera", f"Genero la lezione da {f}? Può durare diversi minuti."):
            self.run(cmd)

    def do_build_url(self):
        u = self.url_var.get().strip()
        if not u.lower().startswith(("http://", "https://")):
            messagebox.showinfo("Genera da link",
                                "Incolla un indirizzo completo (https://…).")
            return
        if messagebox.askyesno("Genera da link",
                               f"Genero la lezione da:\n{u}\n\nPuò durare diversi minuti."):
            self.run([sys.executable, str(BASE / "src" / "new_lesson.py"), "build", u])

    def do_open(self):
        l = self.selected(self.lb_lessons)
        if not l:
            messagebox.showinfo("Apri", "Seleziona prima una lezione.")
            return
        self.run([sys.executable, str(BASE / "src" / "start_lesson.py"), l])

    def do_export(self):
        l = self.selected(self.lb_lessons)
        if not l:
            messagebox.showinfo("Esporta", "Seleziona prima una lezione.")
            return
        self.run([sys.executable, str(BASE / "tools" / "export_zip.py"), l])

    def do_refresh(self):
        self.refresh()
        self.put("Liste aggiornate.\n")

    def do_browse(self):
        f = filedialog.askopenfilename(filetypes=[("Word", "*.docx")])
        if f:
            shutil.copy2(f, BASE / Path(f).name)
            self.refresh()


def main():
    # All'avvio riallinea automaticamente player e HTML singoli già prodotti
    # se il player/export è cambiato (fix di compatibilità compresi).
    try:
        import rigenera_player
        rigenera_player.ensure_updated(BASE, log=print)
    except Exception:  # noqa: BLE001
        pass
    root = Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
