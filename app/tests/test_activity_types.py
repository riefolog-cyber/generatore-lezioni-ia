# -*- coding: utf-8 -*-
"""Contratto del registro attività e della generazione mirata per modulo.

Verifica che ogni tipo di attività:
- abbia schema, normalizzatore, soglia, costruttore e validatore nello stesso
  registro (activity_types.py);
- sopravviva al giro completo _check_struct -> build_slides -> validate_lesson;
- venga chiesto al modello solo quando serve, con lo schema ridotto.
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import activity_types as act  # noqa: E402
import new_lesson as nl  # noqa: E402
from common import validate_lesson  # noqa: E402


def _modulo_con(**extra):
    m = {"titolo": "Modulo di prova", "testo": "Testo del modulo.",
         "punti": ["punto"], "keywords": ["chiave"], "narrazione": "N.",
         "quiz": {"domanda": "Domanda?", "opzioni": [
             {"testo": "giusta", "corretta": True, "feedback": "ok"},
             {"testo": "sbagliata", "corretta": False, "feedback": "ko"}],
             "ok": "Esatto", "ko": "Riprova"}}
    m.update(extra)
    return m


def _struttura(**extra):
    return {"titolo": "Lezione di prova", "sottotitolo": "S",
            "intro": "I", "outro": "O", "citazione": "C",
            "moduli": [_modulo_con(**extra)]}


def test_registro_completo_e_coerente():
    """Tutti i tipi del player/generatore sono nel registro una volta sola."""
    chiavi_attese = {"quiz", "vf", "seq", "compila", "workbook", "scenario",
                     "errore", "classifica", "flashcards", "match", "esame"}
    assert set(act.SPECS) == chiavi_attese
    # ogni campo dello schema modulo ha un frammento
    for campo in act.SCHEMA_ORDER:
        assert campo in act.SCHEMA_FRAGMENTS
    # lo schema completo è valido come JSON una volta riempito di esempio?
    # qui basta che i frammenti siano coerenti e che il registro li componga
    schema = act.schema_modulo()
    assert '"quiz":' in schema and '"quiz_esame":' in schema
    assert '"workbook":' in schema and '"flashcards":' in schema
    # le attività extra in rotazione hanno tutte un costruttore di slide
    for chiave, spec in act.EXTRA_SPECS.items():
        assert spec.build is not None, chiave
        assert spec.field in act.SCHEMA_FRAGMENTS, chiave
        assert spec in act.SPECS.values()


def test_ogni_attivita_arriva_alla_slide_e_si_valida(tmp_path):
    """Giro completo per ciascun tipo extra: il blocco generato è valido."""
    casi = {
        "vf": {"vero_falso": [
            {"affermazione": "Uno", "vero": True, "spiegazione": "sì"},
            {"affermazione": "Due", "vero": False, "spiegazione": "no"}]},
        "seq": {"sequenza": {"istruzione": "Ordina",
                             "passi": ["primo", "secondo", "terzo"]}},
        "compila": {"compila": [
            {"frase": "La ___ è rossa.", "risposta": "mela", "aiuto": ["pera"]},
            {"frase": "Il ___ è blu.", "risposta": "mare", "aiuto": ["cielo"]}]},
        "workbook": {"workbook": [
            {"domanda": "Definisci A?", "risposta": "unità base della vita",
             "chiavi": ["unita", "vita"]},
            {"domanda": "Definisci B?", "risposta": "processo delle piante",
             "chiavi": ["processo", "piante"]}]},
        "scenario": {"scenari": [{"situazione": "Caso",
                                  "opzioni": [
                                      {"testo": "giusta", "corretta": True},
                                      {"testo": "sbagliata", "corretta": False}],
                                  "conclusione": "fine"}]},
        "errore": {"errori": [{"brano": "La terra e piatta oggi",
                               "errore": "piatta", "correzione": "rotonda",
                               "spiegazione": "perché"}]},
        "classifica": {"classificazione": {
            "categorie": ["A", "B"],
            "elementi": [{"testo": "uno", "categoria": "A"},
                         {"testo": "due", "categoria": "B"},
                         {"testo": "tre", "categoria": "A"},
                         {"testo": "quattro", "categoria": "B"}]}},
        "flashcards": {"flashcards": [
            {"termine": "Uno", "definizione": "Primo"},
            {"termine": "Due", "definizione": "Secondo"}]},
    }
    for tipo, extra in casi.items():
        struct = _struttura(**extra)
        nl._check_struct(struct)
        slides = nl.build_slides(struct, profilo={"obiettivo": "auto"})
        titoli = " ".join(s["title"] for s in slides)
        assert tipo in titoli.lower() or any(tipo in b for s in slides for b in s["blocks"]), \
            f"{tipo} non è arrivato alle slide: {titoli}"
        out = tmp_path / f"{tipo}_lesson"
        out.mkdir()
        (out / "index.html").write_text("x", encoding="utf-8")
        (out / "lesson-data.js").write_text("x", encoding="utf-8")
        ok, errs, stats = validate_lesson(out, slides)
        assert ok, f"{tipo}: {errs}"
        assert stats[tipo if tipo != "match" else "matching"] >= 1 or tipo == "workbook"


def test_abbinamenti_finiscono_nel_riepilogo_e_si_validano(tmp_path):
    struct = _struttura(abbinamenti=[
        {"termine": "A", "definizione": "prima"},
        {"termine": "B", "definizione": "seconda"}])
    nl._check_struct(struct)
    slides = nl.build_slides(struct)
    assert any(b.get("match") for s in slides for b in s["blocks"])
    out = tmp_path / "match_lesson"
    out.mkdir()
    (out / "index.html").write_text("x", encoding="utf-8")
    (out / "lesson-data.js").write_text("x", encoding="utf-8")
    ok, errs, stats = validate_lesson(out, slides)
    assert ok, errs
    assert stats["matching"] == 1


def test_normalizzazione_dedup_e_scarta_duplicati():
    m = _modulo_con(
        vero_falso=[{"affermazione": "Uguale", "vero": True},
                    {"affermazione": "uguale", "vero": False},
                    {"affermazione": "Altra", "vero": False}],
        flashcards=[{"termine": "A", "definizione": "uno"},
                    {"termine": "a", "definizione": "due"},
                    {"termine": "B", "definizione": "tre"}],
        workbook=[{"domanda": "Stessa?", "risposta": "unita base della vita"},
                  {"domanda": "stessa?", "risposta": "processo delle piante"},
                  {"domanda": "Altra?", "risposta": "processo delle piante"}],
        sequenza={"passi": ["a", "a", "b", "c"]})
    nl._check_struct({"moduli": [m]})
    assert len(m["vero_falso"]) == 2
    assert len(m["flashcards"]) == 2
    assert len(m["workbook"]) == 2
    assert m["sequenza"]["passi"] == ["a", "b", "c"]


def test_check_struct_normalizza_quiz_esame():
    m = _modulo_con(quiz_esame={
        "domanda": "Sintesi?",
        "opzioni": [{"testo": "A", "corretta": True},
                    {"testo": "a", "corretta": False},
                    {"testo": "B", "corretta": False}]})
    nl._check_struct({"moduli": [m]})
    q = m["quiz_esame"]
    assert q and len(q["opzioni"]) == 2
    assert sum(1 for o in q["opzioni"] if o["corretta"]) == 1


def test_piano_attivita_segue_il_bloom_e_taglia_lo_schema():
    analisi = {"obiettivo": "analisi"}
    campi = act.planned_fields(0, analisi, {})
    for atteso in ("quiz", "quiz_esame", "abbinamenti", "errori",
                   "classificazione", "workbook", "sequenza"):
        assert atteso in campi
    for escluso in ("flashcards", "compila", "scenari", "vero_falso"):
        assert escluso not in campi
    schema = act.schema_modulo(campi)
    assert '"errori":' in schema and '"flashcards":' not in schema


def test_piano_attivita_ricco_e_variato():
    """Ogni modulo riceve 3 attività extra e la rotazione copre più tipi."""
    assert act.EXTRA_MAX == 3
    assert act.extra_max({}) == 3
    p0 = act.planned_extra_keys(0, {"obiettivo": "auto"}, {})
    p1 = act.planned_extra_keys(1, {"obiettivo": "auto"}, {})
    assert len(p0) == 4 and len(p1) == 4
    assert len(set(p0) | set(p1)) >= 6
    for bloom in ("conoscenza", "comprensione", "applicazione", "analisi"):
        assert set(act.ROT_PER_BLOOM[bloom]) == set(act.EXTRA_ROTATION)
    schema = act.schema_modulo(["quiz"])
    assert schema.count('"corretta": true') == 1
    assert schema.count('"corretta": false') == 3


def test_prompt_modulo_chiede_solo_le_attivita_previste(monkeypatch):
    """La fase 2 non chiede più tutte e 8 le attività per ogni modulo."""
    prompts = []

    def finto_llm_json(prompt, models, max_tokens=None, timeout=None):
        prompts.append(prompt)
        return ({"quiz": {"domanda": "Q?", "opzioni": [
                    {"testo": "A", "corretta": True},
                    {"testo": "B", "corretta": False}]},
                 "quiz_esame": {"domanda": "E?", "opzioni": [
                    {"testo": "A", "corretta": True},
                    {"testo": "B", "corretta": False}]}}, "modello")

    monkeypatch.setattr(nl, "_llm_json", finto_llm_json)
    monkeypatch.setitem(nl.CONFIG, "llm_cache_attivita", False)
    struct = {"titolo": "T", "moduli": [
        _modulo_con(bloom="analisi"), _modulo_con(titolo="Secondo", bloom="analisi")]}
    nl._llm_attivita_moduli(struct, "testo abbastanza lungo " * 50,
                            "- regole vecchie", {"obiettivo": "analisi"}, ["modello"])
    assert len(prompts) == 2
    for p in prompts:
        assert "ATTIVITÀ RICHIESTE PER QUESTO MODULO" in p
        assert "TAGLIO DI QUESTO MODULO:" in p
        assert '"flashcards": [' not in p
    # moduli consecutivi: tipi diversi, non lo stesso elenco ripetuto
    assert '"errori": [' in prompts[0] and '"sequenza": {' in prompts[0]
    assert '"compila": [' not in prompts[0]
    assert '"scenari": [' in prompts[1] and '"compila": [' in prompts[1]
    assert all(m.get("quiz") and m.get("quiz_esame") for m in struct["moduli"])


def test_validazione_regole_di_attivita_e_glossario_legacy():
    slides = [{"title": "S", "blocks": [
        {"quiz": {"q": "Q?", "opts": [{"t": "A", "ok": True},
                                       {"t": "B", "ok": False}]}},
        {"vf": [{"t": "Uno", "ok": True}]},
        {"classifica": {"cats": ["A", "B"], "items": [{"t": "x", "cat": 0}]}},
        {"glossario": {"groups": [{"terms": [
            {"t": "a", "d": "1"}, {"t": "b", "d": "2"},
            {"t": "c", "d": "3"}]}]}},
        "blocco-non-valido",
    ]}]
    errs, stats = act.validate_slides_activities(slides)
    assert stats["quiz"] == 1 and stats["vf"] == 1
    assert stats["classifica"] == 1 and stats["glossario"] == 3
    assert any("vero/falso con meno di 2" in e for e in errs)
    assert any("classifica con meno di 4" in e for e in errs)
    assert any("blocco non valido (str)" in e for e in errs)
    assert not any("glossario" in e for e in errs)


def test_ripiego_statico_gestito_dal_registro():
    """Anche il ripiego iPhone senza JavaScript usa il registro attività."""
    payloads = {
        "quiz": {"q": "Domanda?", "opts": [
            {"t": "A", "ok": True}, {"t": "B", "ok": False}]},
        "match": {"pairs": [{"term": "A", "def": "da"},
                            {"term": "B", "def": "db"}]},
        "vf": [{"t": "Uno", "ok": True}, {"t": "Due", "ok": False}],
        "seq": {"instr": "Ordina", "passi": ["a", "b", "c"]},
        "compila": [{"frase": "La ___ è blu", "risposta": "mela",
                     "aiuto": ["pera"]}],
        "scenario": {"situazione": "Caso", "opts": [
            {"t": "Giusta", "ok": True}, {"t": "Sbagliata", "ok": False}],
            "conclusione": "fine"},
        "errore": {"brano": "Brano con errore", "correzione": "giusta"},
        "flashcards": {"cards": [{"t": "Termine", "d": "Definizione"}]},
        "classifica": {"cats": ["A", "B"], "items": [{"t": "x", "cat": 0}]},
        "workbook": [{"q": "Scrivi", "ai": "aiuto"}],
    }
    for chiave, payload in payloads.items():
        spec = act.SPECS[chiave]
        assert spec.fallback is not None, chiave
        html = act.render_fallback_block({spec.block_key: payload}, "iph0_1", 0, 1)
        assert html and "<" in html, chiave
        assert "data-ok" not in html
    # un blocco normale non passa dal ripiego attività
    assert act.render_fallback_block({"p": "testo"}, "iph0_0", 0, 0) is None
    # escape del contenuto ostile
    ostile = act.render_fallback_block(
        {"quiz": {"q": "<script>x</script>", "opts": []}}, "n", 0, 0)
    assert "&lt;script&gt;" in ostile and "<script>" not in ostile


def test_esame_che_ripete_il_quiz_viene_segnalato(tmp_path):
    """La domanda d'esame uguale al quiz del modulo deve emergere."""
    q = {"domanda": "Cos'è l'acqua?", "opzioni": [
        {"testo": "Sostanza", "corretta": True},
        {"testo": "Colore", "corretta": False}],
        "ok": "Sì", "ko": "No"}
    q_esame = {"domanda": "[Modulo di prova] cos e l'acqua", "opzioni": [
        {"testo": "Sostanza", "corretta": True},
        {"testo": "Colore", "corretta": False}],
        "ok": "Sì", "ko": "No"}
    struct = _struttura(quiz=q, quiz_esame=q_esame)
    nl._check_struct(struct)
    slides = nl.build_slides(struct, profilo={"obiettivo": "auto"})
    esame = nl.build_final_exam(struct["moduli"])
    assert esame and esame[0].get("duplicata") is True
    assert esame[0].get("ripresa") is False
    callout = [b["callout"] for s in slides for b in s["blocks"]
               if isinstance(b.get("callout"), str) and "Esame finale" in b["callout"]]
    assert any("ripete il quiz del modulo" in c for c in callout)
    out = tmp_path / "dup_lesson"
    out.mkdir()
    (out / "index.html").write_text("x", encoding="utf-8")
    (out / "lesson-data.js").write_text("x", encoding="utf-8")
    ok, errs, _stats = validate_lesson(out, slides)
    assert not ok
    assert any("la domanda d'esame ripete il quiz del modulo" in e for e in errs)


def test_esame_diverso_dal_quiz_non_viene_segnalato(tmp_path):
    q_esame = {"domanda": "Domanda di sintesi su tutto il modulo?", "opzioni": [
        {"testo": "Sostanza", "corretta": True},
        {"testo": "Colore", "corretta": False}],
        "ok": "Sì", "ko": "No"}
    struct = _struttura(quiz_esame=q_esame)
    nl._check_struct(struct)
    slides = nl.build_slides(struct, profilo={"obiettivo": "auto"})
    esame = nl.build_final_exam(struct["moduli"])
    assert esame and esame[0].get("duplicata") is False
    out = tmp_path / "ok_lesson"
    out.mkdir()
    (out / "index.html").write_text("x", encoding="utf-8")
    (out / "lesson-data.js").write_text("x", encoding="utf-8")
    ok, errs, _stats = validate_lesson(out, slides)
    assert ok, errs
