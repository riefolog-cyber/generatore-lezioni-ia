# -*- coding: utf-8 -*-
"""Test integrazione: struttura valida -> slide -> validazione (LLM obbligatorio).

Esegui:  python -m pytest tests/ -q
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import new_lesson
from new_lesson import _flatten, build_slides
from common import validate_lesson


def _ext_fake():
    return {"title": "Lezione prova", "sections": [
        {"heading": "Intro", "paras": ["Prima frase. Seconda frase."]},
        {"heading": "Sviluppo", "paras": ["Terza frase con contenuto."]},
    ]}


def test_pipeline_struttura_valida_a_slides(tmp_path):
    """Senza fallback: una struttura completa (come prodotta da LLM) deve
    generare slide valide."""
    struct = {"titolo": "Lezione prova", "sottotitolo": "Sottotitolo",
              "intro": "Intro", "outro": "Outro", "citazione": "Cit.",
              "moduli": [
                  {"titolo": "M1", "testo": "Testo uno.", "punti": ["p1"],
                   "keywords": ["k"], "narrazione": "N",
                   "quiz_narrazione": "Qn",
                   "quiz": {"domanda": "D?", "ok": "ok", "ko": "ko",
                            "opzioni": [{"testo": "A", "corretta": True},
                                        {"testo": "B", "corretta": False}]},
                   "abbinamenti": [], "vero_falso": [], "sequenza": None,
                   "compila": [], "scenari": None, "errori": [],
                   "classificazione": None, "flashcards": [], "workbook": []},
                  {"titolo": "M2", "testo": "Testo due.", "punti": ["p2"],
                   "keywords": ["k2"], "narrazione": "N2",
                   "quiz_narrazione": "Qn2",
                   "quiz": {"domanda": "D2?", "ok": "ok", "ko": "ko",
                            "opzioni": [{"testo": "A", "corretta": True},
                                        {"testo": "B", "corretta": False}]},
                   "abbinamenti": [], "vero_falso": [], "sequenza": None,
                   "compila": [], "scenari": None, "errori": [],
                   "classificazione": None, "flashcards": [], "workbook": []},
              ]}
    slides = build_slides(struct, draft=False)
    assert slides[0]["title"] == "Apertura"
    assert slides[-1]["title"] == "Conclusione"
    out = tmp_path / "Lezione_lesson"
    out.mkdir()
    (out / "index.html").write_text("x", encoding="utf-8")
    (out / "lesson-data.js").write_text("x", encoding="utf-8")
    ok, errs, stats = validate_lesson(out, slides)
    assert ok, errs
    assert stats["slide"] == len(slides)


def test_flatten_testa_coda():
    ext = {"title": "T", "sections": [{"heading": "H", "paras": ["x" * 20000]}]}
    t = _flatten(ext, limit=1000)
    assert "omissis" in t
    assert len(t) <= 1200


def test_validate_segnala_quiz_senza_risposta(tmp_path):
    out = tmp_path / "L_lesson"
    out.mkdir()
    (out / "index.html").write_text("x", encoding="utf-8")
    (out / "lesson-data.js").write_text("x", encoding="utf-8")
    slides = [{"title": "S", "blocks": [{"quiz": {"q": "Domanda?",
               "opts": [{"t": "A", "ok": False}, {"t": "B", "ok": False}]}}]}]
    ok, errs, _ = validate_lesson(out, slides)
    assert not ok
    assert any("senza risposta corretta" in e for e in errs)


def test_profilo_moduli_e_istruzioni():
    assert new_lesson.profilo_moduli({"durata": "breve"}) == (3, 4)
    assert new_lesson.profilo_moduli({"durata": "approfondita"}) == (6, 8)
    std = new_lesson.profilo_moduli({"durata": "standard"})
    assert std[0] <= std[1]
    txt = new_lesson.profilo_istruzioni(
        {"durata": "breve", "livello": "avanzato", "obiettivo": "analisi"})
    assert "avanzato" in txt and "analisi" in txt


def test_profilo_cache_key_distinta():
    ext = {"title": "T", "sections": [{"heading": "H", "paras": ["x"]}]}
    assert new_lesson._llm_cache_key(ext) != new_lesson._llm_cache_key(
        ext, {"durata": "breve", "livello": "base", "obiettivo": "conoscenza"})


def test_normalize_profilo_fallback():
    from common import normalize_profilo
    assert normalize_profilo({}) == {"durata": "standard", "livello": "intermedio",
                                     "obiettivo": "auto", "accessibilita": "standard"}
    assert normalize_profilo({"durata": "xxx"})["durata"] == "standard"
    # profilo BES/DSA: valori validi, fallback sicuro su input errato
    assert normalize_profilo({"accessibilita": "bes"})["accessibilita"] == "bes"
    assert normalize_profilo({"accessibilita": "xxx"})["accessibilita"] == "standard"


def test_validate_slide_edit():
    clean = new_lesson.validate_slide_edit(0, {
        "title": "Nuovo titolo",
        "narration": "Nuova narrazione.",
        "quiz": {"domanda": "Quanto fa?", "opzioni": [
            {"testo": "A", "corretta": True}, {"testo": "B"}]}})
    assert clean["title"] == "Nuovo titolo"
    assert len(clean["quiz"]["opzioni"]) == 2
    try:
        new_lesson.validate_slide_edit(0, {"quiz": {"domanda": "Q", "opzioni": [
            {"testo": "solo-una"}]}})
    except ValueError:
        return
    raise AssertionError("doveva fallire con 1 sola opzione")
