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
                     "errore", "classifica", "flashcards", "match", "esame",
                     "multi", "intruso", "invertita", "sondaggio"}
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
        "multi": {"multi": {
            "domanda": "Quali sono proprietà dell'acqua?",
            "opzioni": [{"testo": "Liquida a 20 gradi", "corretta": True},
                        {"testo": "Incolore", "corretta": True},
                        {"testo": "Infiammabile", "corretta": False}],
            "ok": "Esatto", "ko": "Riprova"}},
        "intruso": {"intruso": {
            "elementi": ["mela", "pera", "banana", "martello"],
            "intruso": "martello", "spiegazione": "gli altri sono frutti"}},
        "invertita": {"trova_domanda": {
            "risposta": "E' il passaggio dallo stato liquido a quello gassoso.",
            "opzioni": [{"testo": "Che cos'e' l'evaporazione?", "corretta": True},
                        {"testo": "Che cos'e' la fusione?", "corretta": False}],
            "ok": "Esatto", "ko": "Riprova"}},
        "sondaggio": {"sondaggio": {
            "domanda": "Dove hai visto evaporare l'acqua?",
            "opzioni": ["In cucina", "In giardino"],
            "riflessione": "L'evaporazione avviene anche a casa."}},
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
                   "classificazione", "workbook", "sequenza", "multi"):
        assert atteso in campi
    for escluso in ("flashcards", "compila", "vero_falso", "scenari",
                    "intruso"):
        assert escluso not in campi
    schema = act.schema_modulo(campi)
    assert '"errori":' in schema and '"flashcards":' not in schema


def test_piano_attivita_ricco_e_variato():
    """Ogni modulo riceve 4 attività extra (+1 di riserva) e i tipi variano."""
    assert act.EXTRA_MAX == 4
    assert act.extra_max({}) == 4
    p0 = act.planned_extra_keys(0, {"obiettivo": "auto"}, {})
    p1 = act.planned_extra_keys(1, {"obiettivo": "auto"}, {})
    assert len(p0) == 5 and len(p1) == 5
    assert len(set(p0) | set(p1)) >= 8
    for bloom in ("conoscenza", "comprensione", "applicazione", "analisi"):
        assert set(act.ROT_PER_BLOOM[bloom]) == set(act.EXTRA_ROTATION)
    schema = act.schema_modulo(["quiz"])
    assert schema.count('"corretta": true') == 1
    assert schema.count('"corretta": false') == 3


def test_extra_max_segue_la_durata():
    """Lezione breve: 3 extra per modulo; standard 4; approfondita 5."""
    assert act.extra_max({"durata": "breve"}) == 3
    assert act.extra_max({"durata": "standard"}) == 4
    assert act.extra_max({"durata": "approfondita"}) == 5
    assert act.extra_max({}) == 4


def test_piano_rispetta_il_mix_di_famiglie():
    """Nelle attività extra di un modulo al massimo 2 per famiglia 
    (es. non 3 scelte di fila)."""
    base = {"quiz_narrazione", "quiz", "abbinamenti", "quiz_esame"}
    per_campo = {sp.schema_field: sp.key for sp in act.EXTRA_SPECS.values()}
    moduli = [_modulo_con(bloom="analisi") for _ in range(3)]
    piano = act.piano_moduli(moduli, {"obiettivo": "analisi"})
    for campi in piano:
        famiglie = {}
        for c in set(campi) - base:
            k = per_campo.get(c, c)
            fam = act.FAMIGLIA.get(k, k)
            famiglie[fam] = famiglie.get(fam, 0) + 1
        assert max(famiglie.values()) <= act.FAMILY_CAP, famiglie


def test_varieta_attivita_conta_i_tipi_diversi():
    stats = {"quiz": 2, "vf": 1, "multi": 0, "sondaggio": 1}
    n, etichette = act.varieta_attivita(stats)
    assert n == 3 and len(etichette) == 3
    assert any("sondaggio" in e for e in etichette)


def test_piano_lezione_alterna_i_tipi_tra_i_moduli():
    """Il piano dell'intera lezione non ripete lo stesso mix nei moduli vicini
    e, già con due moduli, copre tutti gli 8 tipi extra."""
    moduli = [_modulo_con(bloom=b) for b in ("analisi", "analisi", "analisi")]
    piano = act.piano_moduli(moduli, {"obiettivo": "analisi"})
    assert len(piano) == 3
    base = {"quiz_narrazione", "quiz", "abbinamenti", "quiz_esame"}
    extras = [set(c) - base for c in piano]
    for e in extras:
        assert len(e) == 5, e  # 4 attività extra + 1 di riserva
    assert extras[0] != extras[1] and extras[1] != extras[2]
    assert len(extras[0] | extras[1] | extras[2]) == len(act.EXTRA_ROTATION)
    assert len(act.EXTRA_ROTATION) == 12
    # ogni campo del piano esiste nello schema del modulo
    for campi in piano:
        assert all(c in act.SCHEMA_ORDER for c in campi)
    # un modulo senza Bloom usa l'obiettivo del profilo, non va in errore
    piano_auto = act.piano_moduli([_modulo_con()], {"obiettivo": "conoscenza"})
    assert piano_auto and len(piano_auto[0]) >= 4


def test_problemi_segnala_contenuti_ripetuti_tra_moduli():
    """La stessa affermazione o lo stesso termine in due moduli è segnalato,
    così la correzione mirata chiede contenuti nuovi."""
    m1 = _modulo_con(vero_falso=[
        {"affermazione": "Il sole scalda l'acqua", "vero": True, "spiegazione": "s\u00ec"},
        {"affermazione": "La terra e piatta", "vero": False, "spiegazione": "no"}],
        flashcards=[{"termine": "Evaporazione", "definizione": "passaggio"},
                    {"termine": "Condensazione", "definizione": "passaggio"}])
    m2 = _modulo_con(titolo="Secondo", vero_falso=[
        {"affermazione": "Il sole scalda l'acqua", "vero": True, "spiegazione": "s\u00ec"},
        {"affermazione": "Il mare e salato", "vero": True, "spiegazione": "s\u00ec"}],
        flashcards=[{"termine": "evaporazione", "definizione": "passaggio"},
                    {"termine": "Pioggia", "definizione": "caduta"}])
    problemi = act.problemi_moduli_attivita([m1, m2], {"obiettivo": "auto"})
    assert 1 in problemi, problemi
    assert any("modulo 1" in m for m in problemi[1]["duplicati"].get("vero_falso", []))
    assert any("modulo 1" in m for m in problemi[1]["duplicati"].get("flashcards", []))
    assert "vero_falso" in problemi[1]["campi"]
    assert "flashcards" in problemi[1]["campi"]


def test_prompt_modulo_chiede_solo_le_attivita_previste(monkeypatch):
    """La fase 2 non chiede più tutte e 8 le attività per ogni modulo."""
    prompts = []

    def finto_llm_json(prompt, models, max_tokens=None, timeout=None):
        prompts.append(prompt)
        if '"Secondo"' in prompt:
            att = _att_completa(domanda="Qual e' la capitale della Francia?",
                                esame="Descrivi il sistema solare.", variante="Secondo")
        else:
            att = _att_completa(domanda="Cos'e' l'acqua?",
                                esame="Spiega il ciclo dell'acqua.", variante="Primo")
        return att, "modello"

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
    # moduli consecutivi: mix di tipi diversi, non lo stesso elenco ripetuto
    assert '"errori": [' in prompts[0] and '"sequenza": {' in prompts[0]
    assert '"multi": {' in prompts[0]
    assert '"scenari": [' not in prompts[0]
    assert '"flashcards": [' not in prompts[0]
    assert '"compila": [' not in prompts[0]
    # il secondo modulo riceve i tipi rimasti (intruso, scenari, flashcards…)
    assert '"flashcards": [' in prompts[1] and '"compila": [' in prompts[1]
    assert '"intruso": {' in prompts[1] and '"sondaggio": {' in prompts[1]
    assert '"scenari": [' in prompts[1]
    assert '"sequenza": {' not in prompts[1]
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
        "multi": {"q": "Quali?", "opts": [
            {"t": "A", "ok": True}, {"t": "B", "ok": True},
            {"t": "C", "ok": False}]},
        "intruso": {"instr": "Quale non c'entra?", "items": ["a", "b", "c", "d"],
                    "ok": 3, "fb": "perché"},
        "invertita": {"instr": "Quale domanda corrisponde?",
                      "risposta": "E' il vapore.", "opts": [
                          {"t": "Che cos'e'?",
                          "ok": True}, {"t": "Chi lo fa?", "ok": False}],
                      "ok": "Esatto", "ko": "Riprova"},
        "sondaggio": {"q": "Dove l'hai visto?", "opts": ["A casa", "A scuola"],
                      "riflessione": "Succede ovunque."},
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


def _att_completa(domanda="Cos'e' l'acqua?", esame="Spiega il ciclo dell'acqua.",
                  variante=""):
    """Risposta attività completa e valida (per i test della correzione mirata).

    Con `variante` i contenuti cambiano da un modulo all'altro, come nella
    realtà: così i controlli anti-duplicato tra moduli non scattano a torto.
    """
    v = (" " + variante) if variante else ""
    # sondaggio e trova la domanda: contenuti davvero diversi per variante,
    # così il controllo anti-duplicato tra moduli non scatta a torto
    sond = {
        "Primo": ("Dove prepari di solito lo zaino?", ["In cameretta", "In cucina", "In salotto"]),
        "Secondo": ("Quale attivita preferisci in classe?", ["Leggere", "Disegnare", "Spiegare"]),
    }.get(variante, ("Dove hai visto l'acqua evaporare?", ["In cucina", "In giardino"]))
    risposta_dom = {
        "Primo": "E' il passaggio da liquido a vapore",
        "Secondo": "Le nuvole sono fatte di goccioline",
    }.get(variante, "E' il passaggio da liquido a vapore")
    return {
        "quiz_narrazione": "Ora verifica le tue conoscenze.",
        "quiz": {"domanda": domanda, "opzioni": [
            {"testo": "Risposta giusta", "corretta": True},
            {"testo": "Risposta sbagliata", "corretta": False}],
            "ok": "Esatto", "ko": "Riprova"},
        "quiz_esame": {"domanda": esame, "opzioni": [
            {"testo": "Risposta giusta", "corretta": True},
            {"testo": "Risposta sbagliata", "corretta": False}],
            "ok": "Esatto", "ko": "Riprova"},
        "abbinamenti": [
            {"termine": "Termine A", "definizione": "Definizione A"},
            {"termine": "Termine B", "definizione": "Definizione B"}],
        "vero_falso": [
            {"affermazione": "Il sole e' caldo" + v, "vero": True, "spiegazione": "si'"},
            {"affermazione": "La terra e' piatta" + v, "vero": False, "spiegazione": "no"}],
        "sequenza": {"istruzione": "Ordina i passi",
                     "passi": ["primo", "secondo", "terzo"]},
        "compila": [
            {"frase": "La ___ e' blu" + v, "risposta": "acqua", "aiuto": ["fuoco"]},
            {"frase": "Il ___ e' giallo" + v, "risposta": "sole", "aiuto": ["mare"]}],
        "scenari": [{"situazione": "Caso pratico" + v, "opzioni": [
            {"testo": "Azione giusta", "corretta": True},
            {"testo": "Azione sbagliata", "corretta": False}],
            "conclusione": "Fine."}],
        "errori": [{"brano": "La terra e piatta oggi", "errore": "piatta",
                    "correzione": "rotonda", "spiegazione": "perche'"}],
        "classificazione": {
            "istruzione": "Classifica", "categorie": ["A", "B"],
            "elementi": [{"testo": "uno", "categoria": "A"},
                         {"testo": "due", "categoria": "B"},
                         {"testo": "tre", "categoria": "A"},
                         {"testo": "quattro", "categoria": "B"}]},
        "flashcards": [
            {"termine": "Termine " + (variante or "uno") + " A", "definizione": "Definizione uno"},
            {"termine": "Termine " + (variante or "due") + " B", "definizione": "Definizione due"}],
        "workbook": [
            {"domanda": "Definisci A?" + v, "risposta": "unita base della vita",
             "chiavi": ["unita", "vita"], "spiegazione": "perche'", "aiuto": "suggerimento"},
            {"domanda": "Definisci B?" + v, "risposta": "processo delle piante",
             "chiavi": ["processo", "piante"], "spiegazione": "perche'", "aiuto": "suggerimento"}],
        "multi": {
            "domanda": "Quali affermazioni sono vere?" + v,
            "opzioni": [{"testo": "Giusta uno" + v, "corretta": True},
                        {"testo": "Giusta due" + v, "corretta": True},
                        {"testo": "Sbagliata" + v, "corretta": False}],
            "ok": "Esatto", "ko": "Riprova"},
        "intruso": {
            "elementi": ["uno", "due", "tre", "intruso" + v],
            "intruso": "intruso" + v,
            "spiegazione": "gli altri sono del gruppo"},
        "trova_domanda": {
            "risposta": risposta_dom + v,
            "opzioni": [{"testo": "Che cos'e' l'evaporazione?" + v, "corretta": True},
                        {"testo": "Che cos'e' la fusione?" + v, "corretta": False}],
            "ok": "Esatto", "ko": "Riprova"},
        "sondaggio": {
            "domanda": sond[0] + v,
            "opzioni": [o + v for o in sond[1]],
            "riflessione": "L'esperienza personale aiuta a capire il concetto."},
    }


def _slide_quiz(q, opts=None, exam=False):
    if opts is None:
        opts = [{"t": "Roma", "ok": True}, {"t": "Milano", "ok": False}]
    blocco = {"q": q, "opts": [dict(o) for o in opts]}
    if exam:
        blocco["exam"] = True
    return {"title": "S", "blocks": [{"quiz": blocco}]}


def test_validate_segnala_domande_duplicate_tra_moduli():
    slides = [
        _slide_quiz("Cos'e' l'acqua?"),
        _slide_quiz("Che cos'e' l'acqua?"),
    ]
    errs, _ = act.validate_slides_activities(slides)
    assert any("domanda duplicata tra moduli" in e for e in errs), errs
    # domande diverse sullo stesso argomento non devono essere confuse
    ok_slides = [
        _slide_quiz("Qual e' la capitale d'Italia?"),
        _slide_quiz("Qual e' la capitale della Francia?"),
    ]
    errs_ok, _ = act.validate_slides_activities(ok_slides)
    assert not any("duplicata" in e or "simile" in e for e in errs_ok), errs_ok


def test_validate_segnala_opzioni_ripetute():
    slides = [_slide_quiz("Qual e' la capitale?", [
        {"t": "Roma", "ok": True},
        {"t": "roma", "ok": False},
        {"t": "Milano", "ok": False},
    ])]
    errs, _ = act.validate_slides_activities(slides)
    assert any("opzioni ripetute" in e for e in errs), errs
    scenario = [{"title": "S", "blocks": [{"scenario": {
        "situazione": "Caso", "opts": [
            {"t": "Agisci subito", "ok": True},
            {"t": "agisci subito!", "ok": False},
        ]}}]}]
    errs_sc, _ = act.validate_slides_activities(scenario)
    assert any("opzioni ripetute" in e and "scenario" in e for e in errs_sc), errs_sc


def test_validate_segnala_esame_troppo_simile_al_quiz():
    slides = [
        _slide_quiz("Cos'e' la fotosintesi?"),
        _slide_quiz("Che cos'e' la fotosintesi?", exam=True),
    ]
    errs, _ = act.validate_slides_activities(slides)
    assert any("troppo simile" in e for e in errs), errs
    # due domande distinte non devono essere segnalate
    distinte = [
        _slide_quiz("Cos'e' la fotosintesi?"),
        _slide_quiz("Qual e' la capitale della Francia?", exam=True),
    ]
    errs_ok, _ = act.validate_slides_activities(distinte)
    assert not any("troppo simile" in e or "ripete il quiz" in e for e in errs_ok), errs_ok


def test_esame_simile_viene_marcato_duplicata():
    q = {"domanda": "Cos'e' la fotosintesi?", "opzioni": [
        {"testo": "Processo delle piante", "corretta": True},
        {"testo": "Colore", "corretta": False}], "ok": "ok", "ko": "ko"}
    q_esame = dict(q, domanda="Che cos'e' la fotosintesi?")
    esame = nl.build_final_exam([_modulo_con(quiz=q, quiz_esame=q_esame)])
    assert esame and esame[0].get("duplicata") is True


def test_validate_segnala_domande_senza_risposta_corretta():
    opts_false = [{"t": "A", "ok": False}, {"t": "B", "ok": False}]
    casi = [
        ([_slide_quiz("Q?", opts_false)], "quiz senza risposta corretta"),
        ([_slide_quiz("Q?", opts_false, exam=True)], "esame senza risposta corretta"),
        ([{"title": "S", "blocks": [{"scenario": {
            "situazione": "Caso", "opts": opts_false}}]}],
         "scenario senza risposta corretta"),
        ([{"title": "S", "blocks": [{"workbook": [
            {"q": "Domanda?", "k": ["chiave"]}]}]}],
         "quaderno senza risposta corretta"),
        ([{"title": "S", "blocks": [{"vf": [{"t": "Uno", "ok": None}]}]}],
         "senza risposta corretta"),
    ]
    for slides, atteso in casi:
        errs, _ = act.validate_slides_activities(slides)
        assert any(atteso in e for e in errs), (atteso, errs)
    # controllo positivo: un quiz con una corretta non genera l'errore
    ok_errs, _ = act.validate_slides_activities([_slide_quiz("Q?")])
    assert not any("senza risposta corretta" in e for e in ok_errs), ok_errs


def test_domande_simili_confronto_prudente():
    assert act.domande_simili("Che cos'e' l'acqua?", "Cos'e' l'acqua?") is True
    assert act.domanda_ripetuta("[Modulo] cos e l'acqua", "Cos'e' l'acqua?") is True
    assert act.domande_simili("Qual e' la capitale d'Italia?",
                              "Qual e' la capitale della Francia?") is False
    assert act.domande_simili("Cos'e' l'acqua?", "Cos'e' l'aria?") is False
    assert act.domande_simili("Cos'e' la fotosintesi?",
                              "Che cos'e' la fotosintesi clorofilliana?") is True
    assert act.domande_simili("Domanda?",
                              "Domanda di sintesi su tutto il modulo?") is False


def test_validate_lesson_segnala_quiz_duplicato_tra_moduli(tmp_path):
    q = {"domanda": "Cos'e' la fotosintesi?", "opzioni": [
        {"testo": "Processo delle piante", "corretta": True},
        {"testo": "Colore", "corretta": False}], "ok": "ok", "ko": "ko"}
    m1 = _modulo_con(quiz=q)
    m2 = _modulo_con(titolo="Secondo", quiz=dict(q))
    struct = _struttura()
    struct["moduli"] = [m1, m2]
    nl._check_struct(struct)
    slides = nl.build_slides(struct, profilo={"obiettivo": "auto"})
    out = tmp_path / "dup_moduli_lesson"
    out.mkdir()
    (out / "index.html").write_text("x", encoding="utf-8")
    (out / "lesson-data.js").write_text("x", encoding="utf-8")
    ok, errs, _ = validate_lesson(out, slides)
    assert not ok
    assert any("domanda duplicata tra moduli" in e for e in errs), errs


def test_correzione_mirata_recupera_attivita_mancante(monkeypatch, capsys):
    """Se l'LLM salta un'attività prevista, una sola richiesta la recupera."""
    calls = []

    def finto(prompt, models, max_tokens=None, timeout=None):
        calls.append(prompt)
        if len(calls) == 1:
            att = _att_completa()
            del att["workbook"]
            return att, "modello"
        return _att_completa(), "modello"

    monkeypatch.setattr(nl, "_llm_json", finto)
    monkeypatch.setitem(nl.CONFIG, "llm_cache_attivita", False)
    struct = {"titolo": "T", "moduli": [_modulo_con()]}
    profilo = {"obiettivo": "applicazione"}
    nl._llm_attivita_moduli(struct, "testo del modulo", "- regole", profilo, ["modello"])
    out = capsys.readouterr().out
    assert len(calls) == 2, "deve fare una sola richiesta correttiva"
    assert "correzione mirata modulo 1: workbook" in out
    assert "MANCANTE" in calls[1] and "workbook" in calls[1]
    assert '"workbook":' in calls[1]
    assert "avviso modulo" not in out
    assert struct["moduli"][0].get("workbook")
    assert act.problemi_moduli_attivita(struct["moduli"], profilo) == {}


def test_correzione_mirata_recupera_quiz_duplicato(monkeypatch, capsys):
    """Tra due moduli uguali, solo il secondo riceve la correzione mirata."""
    calls = []

    def finto(prompt, models, max_tokens=None, timeout=None):
        calls.append(prompt)
        correzione = "SCHEMA JSON DELLE ATTIVITÀ DA CORREGGERE" in prompt
        if '"Secondo"' in prompt:
            if correzione:
                return _att_completa(domanda="Qual e' la capitale della Francia?",
                                     esame="Spiega il ciclo dell'acqua.",
                                     variante="Secondo"), "modello"
            return _att_completa(domanda="Cos'e' l'acqua?",
                                 esame="Spiega il ciclo dell'acqua.",
                                 variante="Secondo"), "modello"
        return _att_completa(domanda="Cos'e' l'acqua?",
                             esame="Descrivi il sistema solare.",
                             variante="Primo"), "modello"

    monkeypatch.setattr(nl, "_llm_json", finto)
    monkeypatch.setitem(nl.CONFIG, "llm_cache_attivita", False)
    struct = {"titolo": "T", "moduli": [
        _modulo_con(titolo="Primo"), _modulo_con(titolo="Secondo")]}
    profilo = {"obiettivo": "auto"}
    nl._llm_attivita_moduli(struct, "testo del modulo", "- regole", profilo, ["modello"])
    out = capsys.readouterr().out
    assert len(calls) == 3, "due iniziali + una sola correttiva per il modulo 2"
    correttivi = [p for p in calls if "SCHEMA JSON DELLE ATTIVITÀ DA CORREGGERE" in p]
    assert len(correttivi) == 1
    assert "DUPLICATO (quiz)" in correttivi[0]
    assert "correzione mirata modulo 2: quiz" in out
    assert "avviso modulo" not in out
    assert struct["moduli"][1]["quiz"]["domanda"] == "Qual e' la capitale della Francia?"
    assert struct["moduli"][0]["quiz"]["domanda"] == "Cos'e' l'acqua?"
    assert act.problemi_moduli_attivita(struct["moduli"], profilo) == {}


def test_correzione_mirata_recupera_esame_troppo_simile(monkeypatch, capsys):
    calls = []

    def finto(prompt, models, max_tokens=None, timeout=None):
        calls.append(prompt)
        if "SCHEMA JSON DELLE ATTIVITÀ DA CORREGGERE" in prompt:
            return _att_completa(domanda="Cos'e' la fotosintesi?",
                                 esame="Descrivi il sistema solare."), "modello"
        return _att_completa(domanda="Cos'e' la fotosintesi?",
                             esame="Che cos'e' la fotosintesi?"), "modello"

    monkeypatch.setattr(nl, "_llm_json", finto)
    monkeypatch.setitem(nl.CONFIG, "llm_cache_attivita", False)
    struct = {"titolo": "T", "moduli": [_modulo_con()]}
    profilo = {"obiettivo": "auto"}
    nl._llm_attivita_moduli(struct, "testo del modulo", "- regole", profilo, ["modello"])
    out = capsys.readouterr().out
    assert len(calls) == 2
    assert "DUPLICATO (quiz_esame)" in calls[1]
    assert "correzione mirata modulo 1: quiz_esame" in out
    assert struct["moduli"][0]["quiz_esame"]["domanda"] == "Descrivi il sistema solare."
    assert act.problemi_moduli_attivita(struct["moduli"], profilo) == {}


def test_correzione_mirata_una_sola_volta_poi_avviso(monkeypatch, capsys):
    """Se la correzione non basta, non ritenta e chiude con l'avviso."""
    calls = []

    def finto(prompt, models, max_tokens=None, timeout=None):
        calls.append(prompt)
        att = _att_completa()
        del att["workbook"]
        return att, "modello"

    monkeypatch.setattr(nl, "_llm_json", finto)
    monkeypatch.setitem(nl.CONFIG, "llm_cache_attivita", False)
    struct = {"titolo": "T", "moduli": [_modulo_con()]}
    profilo = {"obiettivo": "applicazione"}
    nl._llm_attivita_moduli(struct, "testo del modulo", "- regole", profilo, ["modello"])
    out = capsys.readouterr().out
    assert len(calls) == 2, "una iniziale + UNA correttiva, poi basta"
    assert "avviso modulo 1" in out and "workbook" in out
    assert "non risolte dopo una richiesta correttiva" in out
    assert "correzione modulo 1 non ha prodotto i campi attesi" in out


def test_correzione_mirata_fallita_non_blocca_la_build(monkeypatch, capsys):
    calls = []

    def finto(prompt, models, max_tokens=None, timeout=None):
        calls.append(prompt)
        if len(calls) == 1:
            att = _att_completa()
            del att["workbook"]
            return att, "modello"
        raise RuntimeError("rete giu'")

    monkeypatch.setattr(nl, "_llm_json", finto)
    monkeypatch.setitem(nl.CONFIG, "llm_cache_attivita", False)
    struct = {"titolo": "T", "moduli": [_modulo_con()]}
    profilo = {"obiettivo": "applicazione"}
    nl._llm_attivita_moduli(struct, "testo del modulo", "- regole", profilo, ["modello"])
    out = capsys.readouterr().out
    assert len(calls) == 2
    assert "correzione modulo 1 non riuscita" in out
    assert "avviso modulo 1" in out and "workbook" in out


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
