# -*- coding: utf-8 -*-
"""Test delle nuove funzionalità (nessuna rete, nessun LLM)."""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE))

import new_lesson
from new_lesson import (build_final_exam, build_glossary, build_slides,
                        bloom_rubric_text, glossary_term_count)
from sources import extract_text_raw


def _mod(titolo="M1"):
    tag = "".join(ch for ch in titolo if ch.isalnum())
    return {"titolo": titolo, "testo": "Testo.", "punti": ["p1"],
            "keywords": [f"chiave1{tag}", f"chiave2{tag}"], "narrazione": "Narr.",
            "quiz": {"domanda": "D?", "opzioni": [
                {"testo": "giusta", "corretta": True, "feedback": "ok"},
                {"testo": "sbagliata", "corretta": False, "feedback": "ko"}],
                "ok": "ok", "ko": "ko"},
            "abbinamenti": [{"termine": f"T1{tag}", "definizione": "D1"}],
            "flashcards": [{"termine": f"F1{tag}", "definizione": "def uno due tre"}],
            "vero_falso": [], "sequenza": None, "compila": [],
            "scenari": None, "errori": []}


def test_glossary_dedup():
    groups = build_glossary([_mod("A"), _mod("B")])
    assert glossary_term_count(groups) >= 3
    names = [t["t"].lower() for g in groups for t in g["terms"]]
    assert len(names) == len(set(names))


def test_glossary_grouped_sorted():
    groups = build_glossary([_mod("B"), _mod("A")])
    assert len(groups) == 2
    assert groups[0]["modulo"] == "B" and groups[1]["modulo"] == "A"
    for g in groups:
        titles = [t["t"].lower() for t in g["terms"]]
        assert titles == sorted(titles)


def test_glossary_real_definitions_only():
    m = _mod("A")
    m["testo"] = ("La fotosintesi è il processo con cui le piante producono "
                  "nutrimento dalla luce del sole e dalla clorofilla.")
    m["keywords"] = ["fotosintesi", "parolainventataxyz"]
    m["flashcards"] = []
    m["abbinamenti"] = []
    groups = build_glossary([m])
    assert glossary_term_count(groups) == 1
    t = groups[0]["terms"][0]
    assert t["t"] == "fotosintesi"
    assert "piante" in t["d"]            # frase reale del modulo
    assert "Concetto chiave" not in t["d"]  # mai definizioni inventate


def test_il_glossario_non_e_piu_una_slide():
    """La lezione non genera piu' la slide del glossario.

    Era una slide intera di sola consultazione piu' un bottone nel menu che
    portava li': toglieva una slide dal percorso senza aggiungere esercizio.
    """
    struct = {"titolo": "T", "sottotitolo": "s", "intro": "i",
              "outro": "o", "citazione": "c",
              "moduli": [_mod(f"M{i}") for i in range(4)]}
    slides = build_slides(struct)
    titles = [s["title"] for s in slides]
    assert not any(t.startswith("Glossario") for t in titles), (
        "la slide del glossario e' stata riaggiunta")
    for s in slides:
        for b in s.get("blocks", []):
            assert "glossario" not in b, "resta un blocco glossario"


def test_nel_player_non_c_e_piu_il_glossario():
    """Niente glossario nel player: nemmeno il bottone nel menu.

    Tolto il glossario, il bottone sarebbe un salto a una slide inesistente
    (il suo handler finiva sull'ultima slide quando non trovava quella giusta).
    """
    import player_template as pt
    from player_assets import base_css, main_js

    assert "btnGloss" not in str(pt.THEMES), "il bottone resta nelle stringhe"
    assert "btnGloss" not in main_js(), "il bottone del glossario e' ancora cablato"
    assert "blockGlossario" not in main_js(), "il blocco glossario e' ancora nel player"
    assert "glosearch" not in base_css(), "il CSS del glossario e' rimasto"


def test_flashcards_la_carta_torna_sulla_faccia_originale():
    """La definizione si vede e POI la carta torna sul termine.

    Prima la carta si girava una volta sola e RESTAVA girata: per rivedere la
    definizione bisognava uscire e rientrare nella slide, e con piu' carte
    girate il mazzo sembrava bloccato. Ora ogni click mostra la definizione e
    un timer la riporta sulla faccia del termine; il click successivo la
    rivede. La verifica sotto resta in pagina, quindi l'attivita' non viene
    saltata.
    """
    from player_assets import main_js
    js = main_js()
    assert "FLASH_VISIBLE_MS" in js, "manca la durata di lettura della definizione"
    assert "card.classList.add('flip');" in js
    assert "card.classList.remove('flip');" in js, (
        "la carta deve tornare sul termine, non restare girata")
    assert "if (card.flipT) clearTimeout(card.flipT);" in js, (
        "clicchi di fila: senza annullare il timer precedente la carta torna su "
        "al primo scadere, non dopo l'ultimo click")
    assert "if (!girata) {" not in js, "il blocco 'gira una volta sola' e' ancora"
    assert "!c2.classList.contains('flip')" not in js, (
        "il bottone Gira deve poter rivedere la carta mostrata")


def test_trova_l_errore_mostra_presto_il_suggerimento():
    """Il suggerimento compare al primo errore, col numero di tentativo.

    Il brano e' una frase di 15-25 parole cliccabili: senza un appiglio
    presto lo studente clicca a caso e resta fermo sull'esercizio.
    """
    from player_assets import main_js
    js = main_js()
    assert "wrongPicks >= 1" in js, (
        "il suggerimento arriva troppo tardi: dopo 2 errori si arriva al terzo")
    assert "tentativo" in js, "manca il resoconto dei tentativi"


def test_final_exam_limit():
    mods = [_mod(f"M{i}") for i in range(7)]
    exam = build_final_exam(mods)
    assert 1 <= len(exam) <= 5


def test_build_slides_ha_esame_e_conclusione():
    struct = {"titolo": "T", "sottotitolo": "s", "intro": "i",
              "outro": "o", "citazione": "c",
              "moduli": [_mod(f"M{i}") for i in range(4)]}
    slides = build_slides(struct)
    titles = [s["title"] for s in slides]
    assert any(t.startswith("Esame finale") for t in titles)
    assert titles[-1] == "Conclusione"


def test_rubric_text():
    r = bloom_rubric_text({"durata": "standard", "livello": "base",
                           "obiettivo": "comprensione"}, {"quiz": 4})
    assert "comprensione" in r and "quiz 4" in r


def test_extract_text_raw():
    ext = extract_text_raw("Riga uno.\nRiga due, un po' più lunga per il test. " * 5,
                           title="Mio titolo")
    assert ext["title"] == "Mio titolo" and ext["sections"]


def test_extract_text_raw_too_short():
    try:
        extract_text_raw("ciao")
        assert False, "doveva fallire"
    except ValueError:
        pass


def test_move_delete_add_slide(tmp_path):
    payload = {"titolo": "T", "slides": [
        {"title": f"S{i}", "blocks": [], "narration": "n"} for i in range(5)]}
    (tmp_path / "lesson-data.js").write_text(
        "window.LESSON_DATA = " + __import__("json").dumps(payload) + ";",
        encoding="utf-8")
    (tmp_path / "index.html").write_text("<html></html>", encoding="utf-8")
    assert new_lesson.move_slide(str(tmp_path), 0, 2) == 5
    _, p2 = new_lesson.load_lesson(str(tmp_path))
    assert p2["slides"][2]["title"] == "S0"
    pos = new_lesson.add_slide(str(tmp_path), "Nuova", "narr")
    assert isinstance(pos, int)
    n = new_lesson.delete_slide(str(tmp_path), 0)
    assert n == 5


# ==================================================================
# Nuove funzionalità: classifica (drag & drop), voci alternate, badge,
# mappa percorso, classifica di classe
# ==================================================================

def _mod_cl():
    m = _mod("C1")
    m["classificazione"] = {
        "istruzione": "Assegna ogni elemento.",
        "categorie": ["Animali", "Piante"],
        "elementi": [{"testo": "Gatto", "categoria": "Animali"},
                     {"testo": "Rosa", "categoria": "Piante"},
                     {"testo": "Delfino", "categoria": "Animali"},
                     {"testo": "Quercia", "categoria": "Piante"}],
    }
    return m


def test_classificazione_check_and_slides():
    from new_lesson import _check_struct, build_slides
    struct = {"titolo": "T", "sottotitolo": "s", "intro": "i",
              "outro": "o", "citazione": "c", "moduli": [_mod_cl(), _mod("B"), _mod("D")]}
    _check_struct(struct)
    cl = struct["moduli"][0]["classificazione"]
    assert cl and len(cl["categorie"]) == 2 and len(cl["elementi"]) == 4
    # categoria inesistente scartata
    struct["moduli"][0]["classificazione"]["elementi"][0]["categoria"] = "Minerali"
    _check_struct(struct)
    assert struct["moduli"][0]["classificazione"] is None
    # slide di classifica generata quando la rotazione la assegna (modulo 5, i=4):
    # servono almeno 5 moduli
    struct2 = {"titolo": "T", "sottotitolo": "s", "intro": "i",
               "outro": "o", "citazione": "c",
               "moduli": [_mod("A"), _mod("B"), _mod("C"), _mod("D"), _mod_cl(), _mod("E")]}
    _check_struct(struct2)
    slides = build_slides(struct2)
    cl_slides = [s for s in slides if any("classifica" in b for b in s["blocks"])]
    assert len(cl_slides) == 1 and "Trascina" in cl_slides[0]["title"]
    items = next(b for b in cl_slides[0]["blocks"] if "classifica" in b)["classifica"]["items"]
    assert all(0 <= it["cat"] < 2 for it in items)


def test_classifica_validation_and_handout(tmp_path):
    slides = [{"title": "Classifica",
               "blocks": [{"classifica": {"cats": ["A", "B"],
                                          "items": [{"t": "x1", "cat": 0},
                                                    {"t": "x2", "cat": 1},
                                                    {"t": "x3", "cat": 0},
                                                    {"t": "x4", "cat": 1}]}}]}]
    out = tmp_path / "L2_lesson"
    out.mkdir()
    (out / "index.html").write_text("<html></html>", encoding="utf-8")
    (out / "lesson-data.js").write_text("window.LESSON_DATA = {};", encoding="utf-8")
    from common import validate_lesson
    ok, errs, stats = validate_lesson(out, slides)
    assert ok, errs
    assert stats["classifica"] == 1


def test_player_contains_new_features(tmp_path):
    from player_template import write_player
    out = tmp_path / "P_lesson"
    out.mkdir()
    write_player(out, "Test Nuove Funzioni")
    js = (out / "main.js").read_text(encoding="utf-8")
    html = (out / "index.html").read_text(encoding="utf-8")
    css = (out / "main.css").read_text(encoding="utf-8")
    # nessuna chiamata al server: la lezione e' un file autonomo
    assert "/api/classifica" not in js and "sendbtn" not in js
    # F3: attività classifica
    assert "blockClassify" in js and "clzone" in css
    # F4: mappa del percorso
    assert 'id="map"' in html and "paintMap" in js
    # F5: badge
    assert "BADGES" in js and "btnBadges" in html and "badge-toast" in css
    # hook di avanzamento disponibile per adattatori esterni
    assert "reportProgress" in js




def test_player_classroom_modes_and_service_worker(tmp_path):
    from player_template import write_player
    out = tmp_path / "Classroom_lesson"
    out.mkdir()
    write_player(out, "Modalità classe")
    html = (out / "index.html").read_text(encoding="utf-8")
    js = (out / "main.js").read_text(encoding="utf-8")
    css = (out / "main.css").read_text(encoding="utf-8")
    sw = (out / "sw.js").read_text(encoding="utf-8")
    assert 'id="btnModeTeacher"' not in html and 'id="btnModeExam"' in html
    assert 'id="examTimer"' in html and 'id="examBanner"' in html
    assert "btnModeTeacher" not in js and "data-mode=\"teacher\"" not in css
    # L'ordine delle opzioni resta stabile fra Indietro e Avanti, così lo
    # studente risponde al contenuto e non alla posizione. La chiave di
    # memorizzazione porta un suffisso quando il set mostrato cambia (BES/DSA
    # ne mostra meno): senza, l'ordine salvato per 4 opzioni sarebbe
    # riutilizzato su 3 e l'opzione mostrata non corrisponderebbe a quella
    # salvata.
    assert "stableOrder(idx, bidx, 'quiz' + (BES ? 'B' : ''), shown.length," in js
    assert "function shuffleOpts(opts)" in js
    assert "function stableOrder(idx, bidx, kind, n, factory)" in js
    assert "String.fromCharCode(65 + pos)" in js
    assert "setLessonMode" in js and "startExam" in js and "goExam" in js
    assert "navigator.serviceWorker.register('./sw.js')" in js
    # Il nome della cache NON può essere una costante fissa: altrimenti il
    # service worker continua a servire agli alunni una lezione vecchia e
    # l'activate non cancella mai nulla. Deve portare l'impronta del player.
    assert "const C=" in sw and "caches.open" in sw
    assert "lesson-v4" not in sw
    assert "ignoreSearch:true" in sw          # i ?v=<hash> matchano la precache
    # activate elimina solo le cache vecchie della stessa lezione: prima una
    # lezione appena aperta cancellava anche la cache offline delle altre.
    assert "ks.filter(k=>k!==C&&k.indexOf('lesson-')===0" in sw
    assert "k.indexOf(P)===0" in sw and "k.slice(-9)==='-'+I" in sw
    assert "'./manifest.json'" in sw          # precache anche il manifest PWA
    assert "fetch(req).then" in sw            # strategia network-first
    assert "self.skipWaiting()" in sw

def test_player_lesson_dir_is_valid_js(tmp_path):
    """Regressione: lo script inline window.LESSON_DIR non deve contenere
    entità HTML (&quot;/&amp;): dentro <script> le entità NON vengono
    decodificate e il browser solleva `Uncaught SyntaxError:
    Unexpected token '&'` (visto come about:srcdoc)."""
    from player_template import write_player
    out = tmp_path / "La_Repubblica_14_Settembre_2026_lesson"
    out.mkdir()
    write_player(out, "Prova & Titolo con 'apostrofo'")
    html = (out / "index.html").read_text(encoding="utf-8")
    line = next(l for l in html.splitlines() if "LESSON_DIR" in l)
    assert "&quot;" not in line and "&amp;" not in line and "&#x27;" not in line
    assert line.strip() == \
        '<script>window.LESSON_DIR = "La_Repubblica_14_Settembre_2026_lesson";</script>'



def test_indice_report_media_errori_e_tempo():
    """Formula del report di classe (tools/classifica_score.py, riusata da
    tools/class_report.py): indice = 100 - media(penalita' errori, penalita' tempo)."""
    from tools import classifica_score
    rows = [
        {"studente": "Carl", "punti": 10, "totale": 10, "completata": True,
         "tempo_min": 10, "errori": 0},
        {"studente": "Alice", "punti": 6, "totale": 10, "completata": True,
         "tempo_min": 2, "errori": 4},
    ]
    # Carl: 0 errori in 10 minuti -> penalita' 0 e 100, indice 50.
    # Alice: 4 errori in 2 minuti  -> penalita' 100 e 20, indice 40.
    ranked = classifica_score.ordina(classifica_score.punta(rows))
    assert [(r["studente"], r["indice"]) for r in ranked] == [("Carl", 50.0), ("Alice", 40.0)]
    assert classifica_score.indice(0, 0, 0, 0) == 100.0
    assert classifica_score.punta([]) == []
    assert classifica_score.ordina([]) == []



def test_indice_incompleti_in_coda_e_best_per_studente():
    """Chi non ha finito resta in coda e non fa da termometro; di ogni
    studente conta il tentativo migliore."""
    from tools import classifica_score
    rows = [
        {"studente": "Dan", "punti": 1, "totale": 10, "completata": False,
         "tempo_min": 1, "errori": 0},
        {"studente": "Eva", "punti": 5, "totale": 10, "completata": True,
         "tempo_min": 5, "errori": 3},
        {"studente": "Eva", "punti": 9, "totale": 10, "completata": True,
         "tempo_min": 4, "errori": 1},
    ]
    ranked = classifica_score.ordina(classifica_score.punta(rows))
    assert ranked[-1]["studente"] == "Dan"
    eva = [r for r in ranked if r["studente"] == "Eva"]
    assert len(eva) == 1 and eva[0]["punti"] == 9



def test_history_clear_svuota_la_cronologia(tmp_path, monkeypatch):
    import json as _j
    import panel
    monkeypatch.setattr(panel, "HISTORY_FILE", tmp_path / "job_history.json")
    panel._history_append("generazione", "prova", True, 1.5)
    assert len(_j.loads((tmp_path / "job_history.json").read_text(encoding="utf-8"))) == 1
    panel._history_clear()
    assert _j.loads((tmp_path / "job_history.json").read_text(encoding="utf-8")) == []




def test_zip_bomba_documento_rifiutato(tmp_path):
    """Un .pptx da pochi KB compressi ma 26 MB decompressi non deve essere
    aperto in memoria: _zip_guard controlla le dimensioni decompresse."""
    import zipfile

    import sources

    fake = tmp_path / "bomba.pptx"
    with zipfile.ZipFile(str(fake), "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ppt/slides/slide1.xml", b"x" * (26 * 1024 * 1024))
    assert fake.stat().st_size < 1024 * 1024  # compresso e' piccolo: e' questo il trucco
    try:
        sources.extract_pptx(fake)
        raise AssertionError("la zip bomba deve essere rifiutata prima della lettura")
    except ValueError as e:
        assert "troppo grande" in str(e)


def test_numero_fantasma_e_timeline_nella_mappa():
    """Restyling v3: il JS crea .slidenum a ogni slide; il CSS lo disegna in
    controluce solo da desktop e traccia la linea della timeline."""
    from player_assets import base_css, main_js

    assert "slidenum" in main_js()
    css = base_css()
    assert "#slide .slidenum" in css
    assert "#map::before" in css
    assert "min-width: 761px" in css
    assert "var(--accent) 15%" in css  # aurora ammorbidita


def test_topbar_pannello_appiccicosa():
    root = Path(__file__).resolve().parent.parent
    css = (root / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
    assert "position:sticky" in css and "backdrop-filter" in css


def test_mappa_mobile_mostra_etichetta_del_modulo_corrente():
    """Su telefono le etichette della mappa sono nascoste (icone anonime), ma
    quella del modulo corrente resta visibile: e' l'ancora di orientamento."""
    from player_assets import base_css

    assert "#map .st.now .stlab { display: block; }" in base_css()


def test_panel_css_senza_classi_orfane_note():
    """Audit 2026-12: .helpbox e .settingsgrid erano definite ma mai usate
    in HTML/JS/Python (codice morto CSS). Devono restare fuori."""
    root = Path(__file__).resolve().parent.parent
    css = (root / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
    assert ".helpbox" not in css and ".settingsgrid" not in css


def test_mappa_evidenzia_il_modulo_corrente_non_solo_la_sua_prima_slide():
    """paintMap() marcava .now solo se cur == inizio modulo: per tutte le
    altre slide del modulo nessuna stazione era evidenziata (e su mobile
    spariva l'etichetta del modulo corrente). Ora vince l'ultimo modulo
    gia' iniziato."""
    from player_assets import main_js

    js = main_js()
    assert "_mapStations[k].i <= cur" in js
    assert "toggle('now', k === nowK)" in js


def test_pannello_sanifica_titoli_editor_e_poll_si_ferma_da_nascosto():
    """Audit: (1) i titoli slide nell'editor venivano interpolati in
    innerHTML senza esc() — l'unico punto non sanificato del pannello;
    (2) il polling del progresso (2 s) girava anche a scheda nascosta,
    a differenza di refresh() gia' protetto da visibile()."""
    root = Path(__file__).resolve().parent.parent
    js = (root / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    assert "esc((x.title || '').slice(0, 50))" in js
    assert "if (visibile()) refreshProg()" in js


def _png_finta(path, n=256):
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * n)
    return path


def test_estrazione_immagine(tmp_path, monkeypatch):
    """Un'immagine e' materiale valido: meta con percorso e MIME, titolo
    dal nome file, paragrafo-segnaposto (il contenuto vero lo legge il
    LLM con la visione, non l'estrattore locale). OCR azzerato via mock:
    sul PC del docente Tesseract puo' esserci davvero e leggere qualcosa
    finche' la PNG finta non e' un'immagine valida."""
    import sources as _s
    from sources import extract_source
    monkeypatch.setattr(_s, "_ocr_immagine", lambda p: "")
    p = _png_finta(tmp_path / "foto_gatto.png")
    ext = extract_source(str(p))
    assert ext["image"]["mime"] == "image/png"
    assert ext["image"]["name"] == "foto_gatto.png"
    assert "foto gatto" in ext["title"]
    assert "foto_gatto.png" in ext["sections"][0]["paras"][0]


def test_build_immagine_senza_llm_incorpora_la_foto(tmp_path, monkeypatch):
    """Senza 9router la lezione ridotta contiene comunque la foto in
    data-URI (niente file esterni da portare dietro)."""
    monkeypatch.setattr(new_lesson, "BASE", tmp_path)
    monkeypatch.setattr(new_lesson, "ensure_llm", lambda: False)
    p = _png_finta(tmp_path / "foto_gatto.png")
    out, _creata = new_lesson.build_from_source(str(p), force=True)
    dati = (out / "lesson-data.js").read_text(encoding="utf-8")
    assert "data:image/png;base64," in dati
    assert '"img"' in dati


def test_build_immagine_visione_in_fallback_se_llm_fallisce(tmp_path, monkeypatch):
    """9router raggiungibile ma LLM in errore sulla visione: la build non
    muore, ripiega sulla struttura ridotta e incorpora la foto."""
    monkeypatch.setattr(new_lesson, "BASE", tmp_path)
    monkeypatch.setattr(new_lesson, "ensure_llm", lambda: True)
    monkeypatch.setattr(new_lesson, "_vision_models", lambda: ["comboact"])
    monkeypatch.setattr(new_lesson, "pick_model", lambda: "comboact")

    def _boom(*a, **kw):
        raise RuntimeError("LLM giu")

    monkeypatch.setattr(new_lesson, "_llm_json", _boom)
    p = _png_finta(tmp_path / "schema_rombo.jpg")
    out, _creata = new_lesson.build_from_source(str(p), force=True)
    dati = (out / "lesson-data.js").read_text(encoding="utf-8")
    assert "data:image/jpeg;base64," in dati


def test_inserisci_immagine_dopo_il_titolo(tmp_path):
    """Il blocco foto finisce nella prima slide di modulo, subito dopo l'h1."""
    p = _png_finta(tmp_path / "a_b.png")
    slides = [{"title": "Apertura", "blocks": [{"h1": "T"}]},
              {"title": "Modulo 1 - X",
               "blocks": [{"callout": "Modulo 1 di 1"}, {"h1": "X"}, {"p": "testo"}]}]
    ext = {"image": {"path": str(p), "name": "a_b.png", "mime": "image/png"}}
    new_lesson._inserisci_immagine(slides, ext)
    blocchi = slides[1]["blocks"]
    assert blocchi[2]["img"]["src"].startswith("data:image/png;base64,")
    assert "a b" in blocchi[2]["img"]["cap"]
    assert all("img" not in b for b in slides[0]["blocks"])


def test_pannello_e_player_supportano_le_immagini():
    """Contratto statico: picker del pannello accetta le immagini con tetto
    10 MB, il player rende il blocco img solo da data-URI."""
    root = Path(__file__).resolve().parent.parent
    html = (root / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    js = (root / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    main = (root / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
    css = (root / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    assert ".png,.jpg,.jpeg,.webp,.gif" in html
    assert "png|jpe?g|webp|gif" in js
    assert "Immagine troppo grande" in js
    assert "b.img" in main and "data:image" in main
    assert ".fig img" in css


def test_ocr_immagine_con_testo_diventa_materiale(tmp_path, monkeypatch):
    """Foto con testo (pagina scansionata): se l'OCR legge abbastanza
    testo, le sezioni portano il testo vero (non il segnaposto) e la foto
    resta nel meta per essere incorporata nella lezione."""
    import sources as _s
    from sources import extract_source
    testo = "Il moto rettilineo uniforme ha velocita costante nel tempo. " * 3
    monkeypatch.setattr(_s, "_ocr_immagine", lambda p: testo)
    p = _png_finta(tmp_path / "pagina.png")
    ext = extract_source(str(p))
    assert ext["image"].get("ocr") is True
    uniti = " ".join(par for sec in ext["sections"] for par in sec["paras"])
    assert "moto rettilineo" in uniti
    assert "Immagine fornita dal docente" not in uniti


def test_find_tesseract_cerca_env_path_e_program_files(tmp_path, monkeypatch):
    """Ricerca del binario: TESSERACT_PATH vince, poi PATH, poi la cartella
    standard di installazione Windows (dove vive sul PC del docente,
    anche se non e' nel PATH)."""
    import sources as _s
    monkeypatch.setattr(_s.shutil, "which", lambda _x: None)
    monkeypatch.delenv("TESSERACT_PATH", raising=False)
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert _s._find_tesseract() == ""
    exe = tmp_path / "Tesseract-OCR" / "tesseract.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    assert _s._find_tesseract().endswith("tesseract.exe")
    altro = tmp_path / "mio_tesseract.exe"
    altro.touch()
    monkeypatch.setenv("TESSERACT_PATH", str(altro))
    assert _s._find_tesseract() == str(altro)


def test_scegli_lingue_ocr():
    """ita+eng quando entrambe ci sono, la singola disponibile altrimenti,
    eng come ultima spiaggia (mai stringa vuota: Tesseract rifiuta -l '')."""
    from sources import _scegli_lingue_ocr
    assert _scegli_lingue_ocr(["eng", "ita", "osd"]) == "ita+eng"
    assert _scegli_lingue_ocr(["ita"]) == "ita"
    assert _scegli_lingue_ocr(["eng"]) == "eng"
    assert _scegli_lingue_ocr(["fra"]) == "fra"
    assert _scegli_lingue_ocr([]) == "eng"


def test_restyling_hero_pannello_e_numero_fantasma_player():
    """Contratto statico del restyling: hero con statistiche nel pannello
    (riempite via textContent dai numeri dello stato), tessera-lettera
    delle lezioni, numero fantasma del modulo nel player."""
    root = Path(__file__).resolve().parent.parent
    html = (root / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    pjs = (root / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    pcss = (root / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
    mjs = (root / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
    css = (root / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    assert 'class="hero"' in html and 'id="statLessons"' in html
    assert "statLessons" in pjs and "ltile" in pjs
    assert ".hero" in pcss and ".ltile" in pcss
    assert "modghost" in mjs and ".modghost" in css


def test_restyling_copertina_player_griglia_pannello_e_drop_finestra():
    """Contratto statico del restyling: copertina del player (classe
    'cover' sulla prima slide), pannelli attivita' e stazione pulsante,
    griglia lezioni e trascinamento su tutta la finestra nel pannello,
    OCR dichiarato anche da check_env."""
    root = Path(__file__).resolve().parent.parent
    mjs = (root / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
    css = (root / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    pjs = (root / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    pcss = (root / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
    assert "classList.toggle('cover'" in mjs
    assert "#slide.cover" in css
    assert "#slide .quiz" in css and ".st.now .stico" in css
    assert "#lessons{display:grid" in pcss
    assert "wldrag" in pjs and "addEventListener('drop'" in pjs
    assert "Tesseract" in (root / "check_env.py").read_text(encoding="utf-8")


def test_player_titoli_gradiente_palco_e_dock():
    root = Path(__file__).resolve().parent.parent
    css = (root / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
    js = (root / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
    assert "actstage" in js and "body.actstage::before" in css
    assert "#slide h2" in css and "-webkit-text-fill-color" in css
    assert 'html[data-contrast="1"] #slide h2' in css
    assert "width: fit-content" in css and "min-width: 761px" in css


def test_panel_tessera_hero_apre_ultima_lezione():
    root = Path(__file__).resolve().parent.parent
    html = (root / "tools" / "panel_ui" / "index.html").read_text(encoding="utf-8")
    js = (root / "tools" / "panel_ui" / "panel.js").read_text(encoding="utf-8")
    css = (root / "tools" / "panel_ui" / "panel.css").read_text(encoding="utf-8")
    assert 'id="statOpen"' in html
    assert "_apriUltima" in js and "statOpen" in js
    assert ".hstat.link" in css
