# -*- coding: utf-8 -*-
"""Ripiego statico iPhone nel file singolo (export_single).

L'anteprima allegato di Gmail/Mail su iOS non esegue JavaScript: il player
resterebbe una slide vuota. Il file unico deve quindi contenere, dentro
#slide, tutte le slide gia' renderizzate con le attivita' come controlli
nativi (radio/tendine/testo/details). Con JS il primo render del player
svuota #slide e il ripiego sparisce. Le risposte corrette non vanno marcate
nel ripiego.
"""
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

from export_single import (  # noqa: E402
    _parse_lesson_data, export_single, inject_iphone_fallback)


def _lesson(tmp_path, data_js):
    (tmp_path / "index.html").write_text(
        '<html><head><link rel="stylesheet" href="main.css"></head><body>'
        '<main><div id="stage"><div id="slide">'
        '<noscript><div class="noscript-msg">serve JavaScript</div></noscript>'
        '</div></div></main>'
        '<script>window.LESSON_DIR = "prova_lesson";</script>'
        '<script src="lesson-data.js"></script>'
        '<script src="main.js"></script></body></html>',
        encoding="utf-8")
    (tmp_path / "main.css").write_text("body{}", encoding="utf-8")
    (tmp_path / "main.js").write_text("// PLAYER_MARKER", encoding="utf-8")
    (tmp_path / "lesson-data.js").write_text(data_js, encoding="utf-8")
    return tmp_path


def _data():
    slides = [
        {"title": "Apertura", "icon": "🚀", "narration": "Narrazione di prova",
         "blocks": [{"h1": "Titolo lezione"}, {"p": "Testo introduttivo."},
                    {"list": ["uno", "due"]}]},
        {"title": "Quiz modulo 1",
         "blocks": [{"quiz": {"q": "Domanda?", "modulo_slide": 0,
                              "opts": [{"t": "Giusta", "ok": True, "fb": "perché"},
                                       {"t": "Sbagliata", "fb": "no"}]}}]},
        {"title": "Vero o falso",
         "blocks": [{"vf": [{"t": "Affermazione vera", "ok": True}]}]},
        {"title": "Attivita varie",
         "blocks": [
             {"flashcards": {"cards": [{"t": "termine", "d": "definizione"}]}},
             {"match": {"pairs": [{"term": "A", "def": "da"},
                                  {"term": "B", "def": "db"}]}},
             {"workbook": [{"q": "Scrivi qualcosa", "k": "chiave"}]},
             {"errore": {"brano": "Il brano con errore.", "sbagliato": "errore",
                         "correzione": "giusto"}},
             {"scenario": {"situazione": "Situazione?", "conclusione": "Morale.",
                           "opts": [{"t": "scelta giusta", "ok": True},
                                    {"t": "scelta sbagliata"}]}},
             {"compila": [{"frase": "Il cielo e' ___.", "risposta": "blu",
                           "aiuto": ["rosso"]}]},
             {"seq": {"instr": "Ordina.", "passi": ["primo", "secondo", "terzo"]}},
             {"classifica": {"cats": ["Cat1", "Cat2"],
                             "items": [{"t": "cosa1", "cat": 0}]}},
         ]},
        {"title": "Foto grande",
         "blocks": [{"img": {"src": "data:image/png;base64," + "A" * 300001,
                             "cap": "foto grande"}}]},
        {"title": "Foto piccola",
         "blocks": [{"img": {"src": "data:image/png;base64,AAAA",
                             "cap": "foto piccola"}}]},
        {"title": "Titolo </script><script>alert(1)</script>",
         "blocks": [{"p": '<img src=x onerror="alert(1)">'}]},
    ]
    return "window.LESSON_DATA = " + json.dumps(
        {"titolo": "Prova", "slides": slides}) + ";\n"


def _fallback_segment(html):
    i = html.index('id="iph-fallback"')
    j = html.index("<script", i)
    return html[i:j]


def test_ripiego_static_iphone_nel_file_unico(tmp_path):
    _lesson(tmp_path, _data())
    out = export_single(tmp_path, tmp_path / "prova.html")
    html = out.read_text(encoding="utf-8")
    fb = _fallback_segment(html)
    # tutte le slide presenti gia' nel markup, senza attendere JavaScript
    for titolo in ("Apertura", "Titolo lezione", "Testo introduttivo.",
                   "Narrazione di prova", "Quiz modulo 1", "Domanda?"):
        assert titolo in fb, titolo
    # attivita' come controlli nativi compilabili
    assert 'type="radio"' in fb
    assert "<select" in fb
    assert "<details>" in fb
    assert 'name="iph-nome"' in fb
    assert 'autocomplete="name"' in fb
    assert 'loading="lazy"' in fb
    # il player resta incorporato per i browser veri
    assert "PLAYER_MARKER" in html
    assert "window.LESSON_DATA" in html
    assert 'id="iph-fallback-css"' in html


def test_ripiego_non_rivela_le_risposte(tmp_path):
    _lesson(tmp_path, _data())
    out = export_single(tmp_path, tmp_path / "prova.html")
    fb = _fallback_segment(out.read_text(encoding="utf-8"))
    assert "risposta corretta" not in fb
    assert "data-ok" not in fb
    assert "perché" not in fb
    # compila: la parola giusta NON e' la prima opzione del menu
    # (con il vecchio elenco rovesciato lo era sempre: fuga sistematica)
    seg = fb.split("Il cielo e", 1)[1]
    prima_opzione = seg.split('<option value="', 1)[1].split('"')[0]
    assert prima_opzione != "blu", prima_opzione
    # workbook: le parole chiave di scoring non sono mostrate nel ripiego
    # (nel player sono nascoste: mostrarle darebbe la risposta)
    assert "parole chiave" not in fb
    assert "chiave" not in fb


def test_iniezione_con_style_esistente_sulla_slide():
    """Se #slide ha gia' uno style, animation:none va ACCODATO, non perso."""
    html = ('<html><head></head><body><div id="slide" style="color:red">'
            '</div></body></html>')
    out = inject_iphone_fallback(html, {"slides": [{"title": "X", "blocks": []}]})
    assert 'style="color:red;animation:none"' in out
    assert 'id="iph-fallback"' in out


def test_ripiego_non_duplica_immagini_grandi_e_non_rompe_lo_script(tmp_path):
    _lesson(tmp_path, _data())
    out = export_single(tmp_path, tmp_path / "prova.html")
    html = out.read_text(encoding="utf-8")
    fb = _fallback_segment(html)
    # immagine grande: niente duplicazione base64 nel ripiego, resta la didascalia
    assert "foto grande" in fb
    assert "immagine non inclusa nella versione statica" in fb
    assert "A" * 1000 not in fb
    # contenuto ostile: nessun </script> letterale fuori dagli script veri,
    # nel JSON inline e' escapato in <\/script> (stesso valore, pagina intatta)
    assert "</script><script>alert(1)" not in html
    assert "<\\/script>" in html
    assert "&lt;/script&gt;" in fb
    # anche gli attributi nel testo sono testo, non markup
    assert "<img src=x" not in fb
    assert "&lt;img src=x" in fb
    # nessun blocco immagine non-data finisce nel ripiego
    assert "stringa non dizionario" not in fb


def test_senza_slide_l_export_resta_quello_di_prima(tmp_path):
    _lesson(tmp_path, "window.LESSON_DATA = {};\n")
    out = export_single(tmp_path, tmp_path / "prova.html")
    html = out.read_text(encoding="utf-8")
    assert "iph-fallback" not in html
    assert "noscript-msg" in html


def test_dati_illeggibili_non_fanno_fallire_l_export(tmp_path):
    _lesson(tmp_path, "window.LESSON_DATA = {non json;;;\n")
    out = export_single(tmp_path, tmp_path / "prova.html")
    assert out.exists()
    assert "iph-fallback" not in out.read_text(encoding="utf-8")


def test_iniezione_idempotente(tmp_path):
    """Riesportare o reiniettare non deve duplicare fallback e CSS."""
    _lesson(tmp_path, _data())
    out = export_single(tmp_path, tmp_path / "prova.html")
    html = out.read_text(encoding="utf-8")
    data = _parse_lesson_data(_data())
    again = inject_iphone_fallback(html, data)
    assert again.count('id="iph-fallback"') == 1
    assert again.count('id="iph-fallback-css"') == 1
    assert again.count("<!-- iph-fallback:start -->") == 1


def test_slide_malformate_non_azzera_il_ripiego(tmp_path):
    """Una slide/blocco storto viene saltato, il resto resta leggibile."""
    slides = [
        {"title": "Prima", "blocks": [{"quiz": "rotto"},
                                      {"workbook": [None, {"q": "Domanda valida"}]},
                                      {"img": "stringa non dizionario"},
                                      {"list": 5},
                                      {"seq": {"passi": 3}}]},
        {"title": "Blocchi strani", "blocks": "non una lista"},
        "slide non dizionario",
        42,
        {"title": "Dopo", "blocks": [{"vf": [{"t": "Affermazione"}]}]},
    ]
    _lesson(tmp_path, "window.LESSON_DATA = " + json.dumps({"slides": slides}) + ";\n")
    out = export_single(tmp_path, tmp_path / "prova.html")
    fb = _fallback_segment(out.read_text(encoding="utf-8"))
    assert "Prima" in fb and "Domanda valida" in fb and "Dopo" in fb
    assert "Affermazione" in fb


def test_rigenera_player_non_incorpora_il_ripiego(tmp_path):
    """La cartella servita in classe resta leggera: il ripiego e' solo nel file unico."""
    lez = tmp_path / "Prova_lesson"
    lez.mkdir()
    (lez / "index.html").write_text("<html></html>", encoding="utf-8")
    (lez / "lesson-data.js").write_text(
        'window.LESSON_DATA = {"titolo": "Prova", "slides": [{"title": "A", '
        '"blocks": [{"p": "testo"}]}]};\n', encoding="utf-8")
    import rigenera_player
    ok, msg = rigenera_player.rigenera(tmp_path, log=lambda *a, **k: None)
    assert ok, msg
    idx = (lez / "index.html").read_text(encoding="utf-8")
    assert "iph-fallback" not in idx
    assert "<noscript>" in idx
    assert (lez / "main.js").is_file()
