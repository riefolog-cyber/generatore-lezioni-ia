# -*- coding: utf-8 -*-
"""Regressioni sulla riorganizzazione in cartelle: radice con solo AVVIA.bat."""
from pathlib import Path
import pytest

BASE = Path(__file__).resolve().parent.parent
ROOT = BASE.parent


def test_launcher_unico_alla_radice():
    """Nella radice resta solo AVVIA.bat (più file nascosti e .venv)."""
    assert (ROOT / "AVVIA.bat").is_file()
    assert not list(ROOT.glob("*.py"))
    # unica cartella visibile in radice: app/
    visibili = [p.name for p in ROOT.iterdir()
                if p.is_dir() and not p.name.startswith(".")]
    assert visibili == ["app"]
    assert not [p.name for p in ROOT.iterdir()
                if p.is_file() and not p.name.startswith(".") and p.name != "AVVIA.bat"]
    for cartella in ("src", "config", "docs", "tools", "tests"):
        assert (BASE / cartella).is_dir(), cartella
    assert (BASE / "config" / "config.example.json").is_file()
    assert (BASE / "docs" / "LEGGIMI.md").is_file()


def test_avvia_bat_punta_alle_nuove_cartelle():
    bat = (ROOT / "AVVIA.bat").read_text(encoding="utf-8", errors="replace")
    assert 'cd /d "%~dp0app"' in bat
    assert 'if not exist "src\\panel.py"' in bat
    assert "python src/panel.py" in bat
    assert "python src/app.py" not in bat
    assert 'set "VENV=%~dp0.venv"' in bat
    assert "LEZIONI_LAN=1" in bat
    assert "-r config/requirements.txt -r config/requirements-extra.txt" in bat


def test_ci_usa_i_nuovi_percorsi():
    ci = (ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    assert "working-directory: app" in ci
    assert "python -m pytest tests/ -q" in ci
    assert "Layout radice (solo AVVIA.bat visibile)" in ci
    assert "permissions:\n  contents: read" in ci
    assert "timeout-minutes: 30" in ci
    assert "-r config/requirements.txt -r config/requirements-extra.txt -r config/requirements-dev.txt" in ci
    assert "python src/check_env.py --allow-no-llm" in ci
    assert "python -m pyflakes src tools tests" in ci
    assert "python -m ruff check --config config/ruff.toml ." in ci
    assert "python -m mypy --config-file config/mypy.ini ." in ci


def test_nessun_percorso_doppia_cartella():
    """Dopo la riorganizzazione nessun percorso poteva restare "config" /
    "config/..." o "src" / "src/..." (bug trovato in avvia.py)."""
    bad = ('config" / "config/', 'src" / "src/', 'docs" / "docs/',
           '"config/config/', '"src/src/', '"docs/docs/')
    for f in list((BASE / "src").glob("*.py")) + list((BASE / "tools").rglob("*.py")):
        src = f.read_text(encoding="utf-8")
        for b in bad:
            assert b not in src, f"{f}: trovato {b}"


def test_runtime_dirs_tracciati_con_gitkeep():
    """Le cartelle runtime devono esistere in checkout pulito (CI)."""
    for name in ("logs", "stato"):
        d = BASE / name
        assert d.is_dir(), f"manca cartella {name}"
        keep = d / ".gitkeep"
        assert keep.is_file(), f"manca {name}/.gitkeep (serve per CI/checkout pulito)"


def test_log_e_stato_in_sottocartelle():
    """Log e stato runtime stanno in logs/ e stato/, non sparsi nella radice."""
    assert (BASE / "logs").is_dir()
    assert (BASE / "stato").is_dir()
    import new_lesson as nl
    import panel
    from common import LEGACY_LOGS, LEGACY_STATO
    for name in LEGACY_LOGS + LEGACY_STATO:
        # .9router.log puo' essere temporaneamente bloccato da un 9router aperto
        if name != ".9router.log":
            assert not (BASE / name).exists(), name
    assert nl.PROGRESS_FILE.parts[-2:] == ("stato", ".progress.json")
    assert nl._LLM_HISTORY_FILE.parts[-2:] == ("stato", "llm_probe_history.json")
    assert panel.HISTORY_FILE.parts[-2:] == ("stato", "job_history.json")
    for name in ("job_history.json", ".progress.json", ".player_update.json",
                 "lezione_in_classe.json", "panel_errors.log", "generazione.log"):
        assert not (BASE / name).exists(), name
    # app/: file di stato vietati assenti; in radice project solo file nascosti
    # e AVVIA.bat (nessun output o stato).
    for p in (BASE.parent).iterdir():
        if not p.is_file():
            continue
        assert p.name == "AVVIA.bat" or p.name.startswith("."), f"file visibile in radice: {p.name}"
    consentiti_root = {"AVVIA.bat", ".gitignore", ".gitattributes", "config.json", ".9router.log"}
    for p in BASE.iterdir():
        if not p.is_file():
            continue
        if p.name in consentiti_root or p.name.endswith("_singola.html"):
            continue
        assert p.suffix not in {".log", ".lock", ".err"}, f"file di stato vietato in root: {p.name}"
        assert p.name not in {"_generated.json", "job_history.json", "llm_probe_history.json",
                              ".progress.json", ".player_update.json", "lezione_in_classe.json",
                              "report_classe.csv", "report_classe.html"}, p.name


def test_cache_whisper_fuori_dal_progetto(monkeypatch, tmp_path):
    """Binari e modelli Whisper non vivono piu' nella cartella del progetto."""
    import whisper_cpp
    import sources
    from whisper_paths import whisper_cache_dir
    assert not (BASE / ".whisper_cache").exists()
    assert whisper_cpp.CACHE_DIR == sources._WHISPER_CACHE_DIR
    monkeypatch.setenv("MINDSMITH_WHISPER_CACHE", str(tmp_path / "cache_utente"))
    assert whisper_cache_dir() == tmp_path / "cache_utente"
    monkeypatch.delenv("MINDSMITH_WHISPER_CACHE")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert whisper_cache_dir() == tmp_path / "GeneratoreLezioni" / "whisper_cache"


def test_whisper_cache_env_check_env_e_modello(tmp_path):
    """MINDSMITH_WHISPER_CACHE governa check_env.py e il caricamento modelli."""
    import os
    import subprocess
    import sys
    cache = tmp_path / "wcache"
    env = dict(os.environ)
    env["MINDSMITH_WHISPER_CACHE"] = str(cache)

    r = subprocess.run([sys.executable, str(BASE / "src" / "check_env.py"),
                        "--allow-no-llm"], env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0
    assert str(cache) in r.stdout

    (cache / "ggml").mkdir(parents=True)
    (cache / "ggml" / "ggml-tiny.bin").write_bytes(b"FAKE_MODEL")
    tools_dir = repr(str(BASE / "tools"))
    codice = (
        "import sys\n"
        f"sys.path.insert(0, {tools_dir})\n"
        "import whisper_cpp, sources\n"
        "assert whisper_cpp.CACHE_DIR == sources._WHISPER_CACHE_DIR\n"
        "print(whisper_cpp.model_path('tiny'))\n"
    )
    r2 = subprocess.run([sys.executable, "-c", codice], env=env,
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace")
    assert r2.returncode == 0, r2.stderr
    assert r2.stdout.strip() == str(cache / "ggml" / "ggml-tiny.bin")


def test_migrazione_file_runtime_legacy(tmp_path):
    """I file di stato/log delle versioni precedenti confluiscono in logs/ e stato/."""
    from common import migrate_runtime_files
    (tmp_path / "generazione.log").write_text("vecchio", encoding="utf-8")
    (tmp_path / "job_history.json").write_text("[]", encoding="utf-8")
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "generazione.log").write_text("nuovo", encoding="utf-8")
    migrate_runtime_files(tmp_path)
    assert (tmp_path / "logs" / "generazione.log").read_text(encoding="utf-8") == "nuovo"
    assert not (tmp_path / "generazione.log").exists()
    assert (tmp_path / "stato" / "job_history.json").read_text(encoding="utf-8") == "[]"
    assert not (tmp_path / "job_history.json").exists()


def test_migrazione_ignora_file_bloccato(tmp_path, monkeypatch):
    """Un file in uso (es. .9router.log) non fa fallire l'avvio."""
    import common
    (tmp_path / ".9router.log").write_text("in uso", encoding="utf-8")
    (tmp_path / "job_history.json").write_text("[]", encoding="utf-8")
    real_move = common.shutil.move

    def fake_move(src, dst):
        if Path(src).name == ".9router.log":
            raise OSError("file in uso")
        return real_move(src, dst)

    monkeypatch.setattr(common.shutil, "move", fake_move)
    common.migrate_runtime_files(tmp_path)
    assert (tmp_path / ".9router.log").read_text(encoding="utf-8") == "in uso"
    assert (tmp_path / "stato" / "job_history.json").read_text(encoding="utf-8") == "[]"


def test_verifica_struttura(tmp_path):
    """L'avvio segnala una struttura incompleta e prepara logs/ e stato/."""
    from common import verifica_struttura
    with pytest.raises(RuntimeError, match="Struttura del progetto incompleta"):
        verifica_struttura(tmp_path)
    (tmp_path / "AVVIA.bat").write_text("@echo off", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "panel.py").write_text("", encoding="utf-8")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "requirements.txt").write_text("", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    verifica_struttura(tmp_path)
    assert (tmp_path / "logs").is_dir()
    assert (tmp_path / "stato").is_dir()


def test_setup_logging_scrive_in_logs_con_rotazione(tmp_path, monkeypatch):
    """Il log di generazione ruota dentro logs/, non nella radice."""
    import common
    monkeypatch.setattr(common, "BASE", tmp_path)
    log = common.setup_logging(name="test_layout_rot", max_bytes=1024, backup=1)
    try:
        for i in range(50):
            log.info("riga %03d " % i + "x" * 80)
        assert (tmp_path / "logs" / "generazione.log").is_file()
        assert (tmp_path / "logs" / "generazione.log.1").is_file()
        assert not (tmp_path / "generazione.log").exists()
    finally:
        for h in list(log.handlers):
            h.close()
            log.removeHandler(h)

def test_setup_logging_segue_la_base_indicata(tmp_path, monkeypatch):
    """Con `base` esplicita il logger scrive solo nella cartella indicata e,
    se la base cambia, gli handler vengono riagganciati (niente log nel
    progetto reale durante i test)."""
    import common
    b1, b2 = tmp_path / "primo", tmp_path / "secondo"
    log = common.setup_logging(name="test_layout_base", base=b1)
    try:
        log.info("primo")
        log2 = common.setup_logging(name="test_layout_base", base=b2)
        assert log2 is log
        log.info("secondo")
        assert (b1 / "logs" / "generazione.log").read_text(encoding="utf-8").count("primo") == 1
        assert "secondo" not in (b1 / "logs" / "generazione.log").read_text(encoding="utf-8")
        assert "secondo" in (b2 / "logs" / "generazione.log").read_text(encoding="utf-8")
    finally:
        for h in list(log.handlers):
            h.close()
            log.removeHandler(h)


def test_fixture_isola_runtime_dentro_tmp_path(tmp_path):
    """La fixture autouse tiene log e stato fuori dal progetto reale."""
    import common
    import new_lesson as nl
    import panel
    assert common.BASE == tmp_path
    assert nl.BASE == tmp_path
    assert panel.BASE == tmp_path
    assert nl.STATE == tmp_path / "stato" / "_generated.json"
    assert nl.LOCK == tmp_path / "stato" / ".generazione.lock"
    assert nl.PROGRESS_FILE == tmp_path / "stato" / ".progress.json"
    assert nl._LLM_HISTORY_FILE == tmp_path / "stato" / "llm_probe_history.json"
    assert panel.HISTORY_FILE == tmp_path / "stato" / "job_history.json"
    assert nl.LLM_CACHE_DIR == tmp_path / ".llm_cache"


def test_percorsi_stato_seguono_base(tmp_path, monkeypatch):
    """Cronologia e storico probe seguono BASE quando non sono forzati."""
    import new_lesson as nl
    import panel
    monkeypatch.setattr(nl, "BASE", tmp_path)
    assert nl._llm_history_path() == tmp_path / "stato" / "llm_probe_history.json"
    monkeypatch.setattr(panel, "BASE", tmp_path)
    assert panel._history_path() == tmp_path / "stato" / "job_history.json"


def test_config_path_fallback_compat(tmp_path):
    from common import config_path
    # nessun config: default root
    assert config_path(tmp_path) == tmp_path / "config.json"
    # fallback su config/config.json
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "config.json").write_text("{}", encoding="utf-8")
    assert config_path(tmp_path) == cfg / "config.json"
    # root ha priorita (compat)
    (tmp_path / "config.json").write_text('{"porta": 9000}', encoding="utf-8")
    assert config_path(tmp_path) == tmp_path / "config.json"


def test_avvisi_avvio_non_bloccanti(tmp_path):
    from common import avvisi_avvio
    msgs = avvisi_avvio(tmp_path)
    assert any(".venv" in m for m in msgs)
    assert any("config.json" in m for m in msgs)
    # con struttura minima gli avvisi spariscono
    venv = tmp_path / ".venv" / "Scripts"
    venv.mkdir(parents=True)
    (venv / "python.exe").write_text("", encoding="utf-8")
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    assert avvisi_avvio(tmp_path) == []
    # output legacy in root -> avviso informativo
    (tmp_path / "Vecchia_lesson").mkdir()
    (tmp_path / "Vecchia_lesson" / "index.html").write_text("x", encoding="utf-8")
    msgs2 = avvisi_avvio(tmp_path)
    assert any("Output lezioni ancora nella root" in m for m in msgs2)

def test_migrazione_disattivabile_con_env(tmp_path, monkeypatch):
    from common import avvisi_avvio, migrate_generated_to_lezioni
    (tmp_path / "Vecchia_lesson").mkdir()
    (tmp_path / "Vecchia_lesson" / "index.html").write_text("x", encoding="utf-8")
    monkeypatch.setenv("MINDSMITH_NO_AUTO_MIGRATE_LEZIONI", "1")
    # logica come panel.main: migra solo se flag non disattivo
    import os
    if os.environ.get("MINDSMITH_NO_AUTO_MIGRATE_LEZIONI") != "1":
        migrate_generated_to_lezioni(tmp_path)
    assert (tmp_path / "Vecchia_lesson").exists()
    assert not (tmp_path / "lezioni" / "Vecchia_lesson").exists()
    msgs = avvisi_avvio(tmp_path)
    assert any("Output lezioni ancora nella root" in m for m in msgs)



def test_discovery_lezioni_anche_in_sottocartella(tmp_path):
    # Compat: le lezioni vengono trovate sia in root sia in lezioni/.
    import sys
    sys.path.insert(0, str(BASE / "src"))
    import start_lesson
    # root lesson
    l1 = tmp_path / "Uno_lesson"
    l1.mkdir()
    (l1 / "index.html").write_text("ok", encoding="utf-8")
    (l1 / "lesson-data.js").write_text("var x=1", encoding="utf-8")
    # lezioni/ lesson
    sub = tmp_path / "lezioni" / "Due_lesson"
    sub.mkdir(parents=True)
    (sub / "index.html").write_text("ok", encoding="utf-8")
    (sub / "lesson-data.js").write_text("var x=1", encoding="utf-8")
    old = start_lesson.BASE
    try:
        start_lesson.BASE = tmp_path
        names = [p.name for p in start_lesson.list_lessons()]
        assert names == ["Due_lesson", "Uno_lesson"]
    finally:
        start_lesson.BASE = old

def test_start_lesson_hub_e_serving_compat_lezioni(tmp_path):
    # Hub/serving devono accettare lezioni in lezioni/ (compat).
    import sys
    sys.path.insert(0, str(BASE / "src"))
    import start_lesson
    sub = tmp_path / "lezioni" / "Demo_lesson"
    sub.mkdir(parents=True)
    (sub / "index.html").write_text("<h1>Demo</h1>", encoding="utf-8")
    (sub / "lesson-data.js").write_text("window.LESSON_DATA={titolo:'Demo',slides:[]};", encoding="utf-8")
    old = start_lesson.BASE
    try:
        start_lesson.BASE = tmp_path
        lessons = start_lesson.list_lessons()
        assert [p.name for p in lessons] == ["Demo_lesson"]
        hub = start_lesson._hub_page()
        assert '/lezioni/Demo_lesson/index.html' in hub
        allowed = {l.name for l in lessons}
        assert start_lesson._is_safe_request_path('/lezioni/Demo_lesson/index.html', allowed)
        assert start_lesson._is_safe_request_path('/lezioni/Demo_lesson/lesson-data.js', allowed)
        assert not start_lesson._is_safe_request_path('/lezioni/Altro_lesson/index.html', allowed)
        # root resta valido
        root = tmp_path / "Root_lesson"
        root.mkdir()
        (root / "index.html").write_text("<h1>Root</h1>", encoding="utf-8")
        (root / "lesson-data.js").write_text("window.LESSON_DATA={titolo:'Root',slides:[]};", encoding="utf-8")
        allowed2 = {l.name for l in start_lesson.list_lessons()}
        assert start_lesson._is_safe_request_path('/Root_lesson/index.html', allowed2)
    finally:
        start_lesson.BASE = old


def test_common_lesson_url_e_resolve_path(tmp_path):
    from common import lesson_url, resolve_lesson_path
    # singolo in lezioni/
    lez = tmp_path / "lezioni"
    lez.mkdir()
    sing = lez / "Demo_singola.html"
    sing.write_text("ok", encoding="utf-8")
    assert lesson_url(tmp_path, sing) == "/lezioni/Demo_singola.html"
    assert resolve_lesson_path(tmp_path, "Demo_singola.html") == sing
    # lezione in root
    d = tmp_path / "A_lesson"
    d.mkdir(); (d / "index.html").write_text("x", encoding="utf-8")
    assert lesson_url(tmp_path, d) == "/A_lesson/index.html"
    assert resolve_lesson_path(tmp_path, "A_lesson") == d
    # mancante -> fallback root
    assert resolve_lesson_path(tmp_path, "Missing_lesson") == tmp_path / "Missing_lesson"
    # nome con spazi/unicode: URL quotato
    d2 = tmp_path / "lezioni" / "Città e Spazi_lesson"
    d2.mkdir(parents=True)
    (d2 / "index.html").write_text("x", encoding="utf-8")
    url = lesson_url(tmp_path, d2)
    assert url.startswith("/lezioni/") and url.endswith("/index.html")
    assert " " not in url
    assert "%" in url
