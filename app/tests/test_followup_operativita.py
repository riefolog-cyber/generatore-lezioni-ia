# -*- coding: utf-8 -*-
"""Test dei follow-up operativi: anteprima prompt, ripresa generazione,
gestione cache LLM, backup automatici e rotazione dei log."""
import os
import sys
import time
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))


def _ext(testo="Il ciclo dell'acqua: evaporazione, condensazione, precipitazione. " * 80):
    return {"title": "Il ciclo dell'acqua",
            "sections": [{"heading": None, "paras": [testo]}]}


# --------------------------------------------------------- anteprima prompt
def test_anteprima_prompt_stima_senza_chiamare_llm():
    import new_lesson as nl
    from common import normalize_profilo
    prof = normalize_profilo({"durata": "standard", "livello": "intermedio",
                              "obiettivo": "comprensione"})
    st = nl.anteprima_prompt(_ext(), profilo=prof)
    assert st["modalita"] in ("due_fasi", "unica")
    assert st["moduli_min"] <= st["moduli_stimati"] <= st["moduli_max"]
    assert st["caratteri_materiale"] > 0
    assert st["caratteri_prompt"] > st["caratteri_materiale"] > 0
    assert st["token_ingresso_stimati"] > 0
    assert st["token_uscita_stimati"] > 0
    assert st["tempo_stimato_s"] > 0
    assert st["modello"]


def test_anteprima_prompt_argomento_conta_espansione():
    import new_lesson as nl
    from common import normalize_profilo
    prof = normalize_profilo({"durata": "breve"})
    base = nl.anteprima_prompt(_ext("x" * 500), profilo=prof)
    topic = nl.anteprima_prompt({"title": "T", "sections": [{"heading": None, "paras": ["x" * 100]}]},
                                profilo=prof, espandi_argomento=True)
    assert topic["chiamate_stimate"] == base["chiamate_stimate"] + 1
    assert topic["tempo_stimato_s"] > base["tempo_stimato_s"]


# ---------------------------------------------------------- cache LLM
def test_cache_llm_statistiche_e_svuotamento(monkeypatch, tmp_path):
    import new_lesson as nl
    cache = tmp_path / ".llm_cache"
    cache.mkdir()
    monkeypatch.setattr(nl, "LLM_CACHE_DIR", cache)
    (cache / "a.json").write_text('{"struct": {}}', encoding="utf-8")
    (cache / "b.json").write_text('{"struct": {"x": 1}}', encoding="utf-8")
    (cache / "nota.txt").write_text("tengo", encoding="utf-8")
    st = nl.llm_cache_stats()
    assert st["entries"] == 2
    assert st["bytes"] > 0
    assert st["max"] == nl.LLM_CACHE_MAX
    res = nl.llm_cache_clear()
    assert res["removed"] == 2
    assert res["freed_bytes"] == st["bytes"]
    assert nl.llm_cache_stats()["entries"] == 0
    assert (cache / "nota.txt").exists()


def test_cache_llm_statistiche_su_cartella_assente(monkeypatch, tmp_path):
    import new_lesson as nl
    monkeypatch.setattr(nl, "LLM_CACHE_DIR", tmp_path / "non_esiste")
    assert nl.llm_cache_stats()["entries"] == 0
    assert nl.llm_cache_clear() == {"removed": 0, "freed_bytes": 0}


# ----------------------------------------------------- ripresa generazione
def test_llm_structure_riprende_da_checkpoint_parziale(monkeypatch, tmp_path):
    import new_lesson as nl
    from common import normalize_profilo
    monkeypatch.setattr(nl, "LLM_CACHE_DIR", tmp_path / ".llm_cache")
    monkeypatch.setattr(nl, "LLM_MODO", "due_fasi")
    monkeypatch.setattr(nl, "resolve_llm_models", lambda _c: ["m1"])
    monkeypatch.setattr(nl, "_llm_chain_candidates", lambda: ["m1"])
    prof = normalize_profilo({"durata": "breve"})
    struct = {"titolo": "T", "moduli": [
        {"titolo": f"M{i}", "testo": "testo", "punti": ["p"], "keywords": ["k"],
         "narrazione": "n", "bloom": "comprensione"} for i in range(3)]}
    chiamate = {"json": 0, "att": 0}

    def fake_json(prompt, models, max_tokens=None, timeout=None):
        chiamate["json"] += 1
        return dict(struct), "m1"

    def att_fallisce(*a, **k):
        chiamate["att"] += 1
        raise nl.LLMIndisponibile("timeout attività")

    monkeypatch.setattr(nl, "_llm_json", fake_json)
    monkeypatch.setattr(nl, "_llm_attivita_moduli", att_fallisce)
    ext = _ext()
    with pytest.raises(nl.LLMIndisponibile):
        nl.llm_structure(ext, use_cache=True, profilo=prof)
    assert chiamate == {"json": 1, "att": 1}
    key = nl._llm_cache_key(ext, prof)
    parziale = nl._llm_cache_get_raw(key)
    assert parziale and parziale.get("parziale") is True

    # Secondo tentativo: la struttura non si richiede al modello, si completano
    # solo le attività (i moduli già fatti sono nella cache per-modulo).
    monkeypatch.setattr(nl, "_llm_attivita_moduli", lambda *a, **k: [])
    out, via = nl.llm_structure(ext, use_cache=True, profilo=prof)
    assert via == "ripresa"
    assert chiamate["json"] == 1
    assert len(out["moduli"]) == 3
    completato = nl._llm_cache_get_raw(key)
    assert completato and not completato.get("parziale")
    # Terzo tentativo: cache completa, nessuna chiamata.
    out2, via2 = nl.llm_structure(ext, use_cache=True, profilo=prof)
    assert via2 == "cache"
    assert out2["titolo"] == "T"


# --------------------------------------------------------- backup automatici
def _crea_lezione(base, nome="Prova_lesson"):
    d = base / "lezioni" / nome
    d.mkdir(parents=True)
    (d / "index.html").write_text("<html><title>Prova</title></html>", encoding="utf-8")
    (d / "lesson-data.js").write_text('window.LESSON_DATA = {"titolo": "Prova", "slides": []};',
                                      encoding="utf-8")
    return d


def test_backup_automatico_prima_di_rinomina_ed_eliminazione(tmp_path):
    from tools import backup, lesson_admin
    d = _crea_lezione(tmp_path)
    nuovo = lesson_admin.rename_lesson(tmp_path, d.name, "Prova nuova")
    assert "rename" in [b["reason"] for b in backup.list_backups(tmp_path)]
    lesson_admin.delete_lesson(tmp_path, nuovo)
    assert "delete" in [b["reason"] for b in backup.list_backups(tmp_path)]


def test_backup_automatico_prima_di_archiviazione_e_ripristino(tmp_path):
    from tools import backup, lesson_admin
    d = _crea_lezione(tmp_path)
    lesson_admin.archive_lesson(tmp_path, d.name)
    bs = backup.list_backups(tmp_path)
    assert "archive" in [b["reason"] for b in bs]
    res = backup.restore_backup(tmp_path, bs[0]["file"])
    assert res["ok"] and (tmp_path / "lezioni" / res["name"]).is_dir()


def test_backup_non_tocca_file_fuori_e_limita_le_copie(tmp_path):
    from tools import backup
    d = _crea_lezione(tmp_path, "Prova_lesson")
    for _ in range(6):
        backup.snapshot_lesson(tmp_path, d, "test")
    assert len(backup.list_backups(tmp_path)) <= backup.PER_LEZIONE
    assert backup.snapshot_lesson(tmp_path, tmp_path / "non_esiste", "test") is None
    assert backup.snapshot_lesson(tmp_path, tmp_path, "test") is None


def test_ripristino_backup_rifiuta_nomi_e_percorsi_insicuri(tmp_path):
    from tools import backup
    with pytest.raises(ValueError):
        backup.restore_backup(tmp_path, "../fuori.zip")
    with pytest.raises(ValueError):
        backup.restore_backup(tmp_path, "manca.zip")
    root = tmp_path / "stato" / "backup"
    root.mkdir(parents=True)
    import zipfile
    with zipfile.ZipFile(root / "cattivo.zip", "w") as zf:
        zf.writestr("../fuori.txt", "x")
    with pytest.raises(ValueError):
        backup.restore_backup(tmp_path, "cattivo.zip")


# ------------------------------------------------------------- rotazione log
def test_rotate_log_file_ruota_e_conserva_le_copie(tmp_path):
    from common import rotate_log_file
    p = tmp_path / "app.log"
    p.write_text("vecchio\n" * 100, encoding="utf-8")
    assert rotate_log_file(p, max_bytes=50, backup=2) is True
    assert not p.exists()
    assert (tmp_path / "app.log.1").is_file()
    p.write_text("nuovo\n" * 100, encoding="utf-8")
    assert rotate_log_file(p, max_bytes=50, backup=2) is True
    assert (tmp_path / "app.log.1").is_file()
    assert (tmp_path / "app.log.2").is_file()
    assert "nuovo" in (tmp_path / "app.log.1").read_text(encoding="utf-8")
    assert "vecchio" in (tmp_path / "app.log.2").read_text(encoding="utf-8")


def test_rotate_logs_pulisce_le_copie_vecchie(tmp_path):
    from common import rotate_logs
    logs = tmp_path / "logs"
    logs.mkdir()
    p = logs / "panel_errors.log"
    p.write_text("x" * 200, encoding="utf-8")
    old = logs / "panel_errors.log.2"
    old.write_text("vecchio", encoding="utf-8")
    vecchio = time.time() - 40 * 86400
    os.utime(old, (vecchio, vecchio))
    ruotati = rotate_logs(tmp_path, max_bytes=50, backup=3, max_age_days=30)
    assert "panel_errors.log" in ruotati
    assert (logs / "panel_errors.log.1").is_file()
    assert not old.exists()


def test_flog_esistente_resta_compatibile(tmp_path, monkeypatch):
    import panel
    monkeypatch.setattr(panel, "BASE", tmp_path)
    panel._flog("prova")
    assert "prova" in (tmp_path / "logs" / "panel_errors.log").read_text(encoding="utf-8")


def test_lezione_copia_con_parentesi_si_gestisce_e_si_salva_in_backup(tmp_path):
    """Le copie "Nome (2)_lesson" devono restare rinominabili e salvabili.

    Prima le parentesi non erano ammesse nel nome: una copia non si poteva
    rinominare, archiviare, eliminare e non entrava nei backup automatici.
    """
    from tools import backup, lesson_admin
    _crea_lezione(tmp_path, "Prova copia_lesson")
    _crea_lezione(tmp_path, "Prova copia copia_lesson")
    seconda = lesson_admin.duplicate_lesson(tmp_path, "Prova copia_lesson")
    assert seconda == "Prova copia copia (2)_lesson"
    assert lesson_admin._valid_dir_name(seconda)
    assert backup.snapshot_lesson(tmp_path, tmp_path / "lezioni" / seconda, "test") is not None
    for _ in range(3):
        backup.snapshot_lesson(tmp_path, tmp_path / "lezioni" / seconda, "test")
    bs = backup.list_backups(tmp_path)
    assert bs and all(b["reason"] == "test" for b in bs)
    nuovo = lesson_admin.rename_lesson(tmp_path, seconda, "Prova copia rinominata")
    assert (tmp_path / "lezioni" / nuovo).is_dir()
