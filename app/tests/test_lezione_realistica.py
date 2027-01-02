# -*- coding: utf-8 -*-
"""Regressione su una lezione realistica (tests/data/lezione_realistica.json).

La fixture ha 3 moduli con tutte le attività previste dal registro, come una
lezione vera generata dall'LLM. I test coprono il percorso completo:
validazione dei contenuti, costruzione delle slide, validate_lesson, e la
correzione mirata (solo i moduli con problemi vengono rigenerati).
"""
import copy
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

import activity_types as act  # noqa: E402
import new_lesson as nl  # noqa: E402
from common import validate_lesson  # noqa: E402

FIXTURE = BASE / "tests" / "data" / "lezione_realistica.json"
META_MODULO = ("titolo", "testo", "punti", "keywords", "narrazione", "bloom")


def _lezione():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _attivita(modulo):
    return {k: copy.deepcopy(v) for k, v in modulo.items() if k not in META_MODULO}


def _valida(tmp_path, struct, profilo):
    nl._check_struct(struct)
    slides = nl.build_slides(struct, profilo=profilo)
    out = tmp_path / "realistica_lesson"
    out.mkdir(exist_ok=True)
    (out / "index.html").write_text("x", encoding="utf-8")
    (out / "lesson-data.js").write_text("x", encoding="utf-8")
    ok, errs, stats = validate_lesson(out, slides)
    return ok, errs, stats


def test_lezione_realistica_si_valida_senza_errori(tmp_path):
    struct = _lezione()
    profilo = {"obiettivo": "auto"}
    nl._check_struct(struct)
    assert act.problemi_moduli_attivita(struct["moduli"], profilo) == {}
    ok, errs, stats = _valida(tmp_path, struct, profilo)
    assert ok, errs
    for tipo in ("quiz", "vf", "seq", "compila", "workbook", "scenario",
                 "errore", "classifica", "flashcards", "matching",
                 "multi", "intruso", "invertita", "sondaggio"):
        assert stats[tipo] >= 1, tipo


def test_correzione_mirata_solo_sui_moduli_danneggiati(tmp_path, monkeypatch):
    """Danneggiati 2 moduli su 3, ricevono una richiesta correttiva solo loro."""
    struct = _lezione()
    profilo = {"obiettivo": "auto"}
    # modulo 2 (indice 1): manca l'attività abbinamenti (prevista sempre)
    struct["moduli"][1].pop("abbinamenti")
    # modulo 3 (indice 2): il quiz ripete quello del modulo 1
    struct["moduli"][2]["quiz"] = copy.deepcopy(struct["moduli"][0]["quiz"])
    nl._check_struct(struct)
    problemi = act.problemi_moduli_attivita(struct["moduli"], profilo)
    assert set(problemi) == {1, 2}, problemi
    assert "abbinamenti" in problemi[1]["mancanti"]
    assert "quiz" in problemi[2]["duplicati"]

    originali = _lezione()["moduli"]
    chiamate = []

    def finto(prompt, models, max_tokens=None, timeout=None):
        chiamate.append(prompt)
        correzione = "SCHEMA JSON DELLE ATTIVITÀ DA CORREGGERE" in prompt
        for i, modulo in enumerate(originali):
            if '"%s"' % modulo["titolo"] not in prompt:
                continue
            att = _attivita(modulo)
            if not correzione:
                # il modello ripete lo stesso difetto della prima passata
                if i == 1:
                    att.pop("abbinamenti")
                elif i == 2:
                    att["quiz"] = copy.deepcopy(originali[0]["quiz"])
            return att, "modello"
        raise AssertionError("prompt senza modulo riconosciuto: " + prompt[:200])

    monkeypatch.setattr(nl, "_llm_json", finto)
    monkeypatch.setitem(nl.CONFIG, "llm_cache_attivita", False)
    avvisi = nl._llm_attivita_moduli(struct, "materiale di prova " * 60,
                                     "- regole", profilo, ["modello"])
    assert avvisi == []
    # 3 prime passate (una per modulo) + 2 correzioni (moduli 2 e 3)
    assert len(chiamate) == 5
    correttivi = [p for p in chiamate
                  if "SCHEMA JSON DELLE ATTIVITÀ DA CORREGGERE" in p]
    assert len(correttivi) == 2
    mod2 = next(p for p in correttivi if '"La condensazione"' in p)
    mod3 = next(p for p in correttivi if '"La precipitazione"' in p)
    assert "MANCANTE" in mod2 and "abbinamenti" in mod2
    assert "DUPLICATO (quiz)" in mod3
    # il modulo sano non ha ricevuto correzioni
    assert not any('"L\'evaporazione"' in p for p in correttivi)
    assert act.problemi_moduli_attivita(struct["moduli"], profilo) == {}
    ok, errs, _stats = _valida(tmp_path, struct, profilo)
    assert ok, errs
