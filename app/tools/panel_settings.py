# -*- coding: utf-8 -*-
"""Configurazione editabile dal pannello.

Scrive solo chiavi note e valide, in modo atomico. Non espone mai
``llm_api_key`` o altri segreti verso l'interfaccia.
"""
from __future__ import annotations

import ipaddress
import json
import os
import tempfile
import threading
from pathlib import Path

try:  # importato come tools.panel_settings
    from .common import config_path
except ImportError:  # tools/ e' in sys.path
    from common import config_path  # type: ignore[no-redef]

BASE = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE / "config.json"


def _default_path():
    """Stesso file letto dalla pipeline: config.json in radice o in config/."""
    return config_path(BASE)

_UPDATE_LOCK = threading.Lock()

PUBLIC_FIELDS = {
    "porta": ("number", 1024, 65535, 8341),
    "max_upload_mb": ("number", 1, 200, 100),
    # cache_max_mb (cache delle voci TTS) e' morta insieme alla voce: la
    # lezione e' di testo e non esiste piu' alcun file audio da mettere in
    # cache. Toglierla evita un'impostazione che non fa piu' nulla.
    "whisper_model": ("choice", ("tiny", "base", "small"), None, "base"),
    "pin_docente": ("text", 0, 12, ""),
    "lan_ip_fisso": ("text", 0, 15, ""),
    "theme": ("choice", ("dark", "light"), None, "dark"),
    "llm_model": ("text", 0, 120, "comboact"),
    "llm_verify_ttl": ("number", 30, 3600, 300),
    "llm_probe_timeout": ("number", 3, 30, 12),
    "llm_history_max_kb": ("number", 32, 2048, 256),
    "llm_audit_max_kb": ("number", 32, 2048, 256),
    "diag_check_timeout": ("number", 5, 60, 20),
    "llm_probe_budget_s": ("number", 10, 120, 45),
    "trash_keep_batches": ("number", 1, 20, 2),
    "trash_keep_days": ("number", 1, 365, 30),
    "trash_auto_prune": ("bool", None, None, True),
    "trash_warn_batches": ("number", 1, 500, 10),
    "trash_warn_mb": ("number", 10, 10240, 200),
}


def _validate(name, value):
    kind, lo, hi, default = PUBLIC_FIELDS[name]
    if kind == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            v = value.strip().lower()
            if v in {"1", "true", "yes", "on"}:
                return True
            if v in {"0", "false", "no", "off", ""}:
                return False
        raise ValueError(f"Valore non valido per {name}.")
    if kind == "number":
        try:
            clean = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"Valore non valido per {name}.")
        if not lo <= clean <= hi:
            raise ValueError(f"Valore fuori intervallo per {name}: {lo}-{hi}.")
        return clean
    if kind == "choice":
        clean = str(value or default)
        if clean not in lo:
            raise ValueError(f"Valore non valido per {name}.")
        return clean
    clean = str(value or "")[:hi]
    if name == "lan_ip_fisso" and clean:
        try:
            ipaddress.IPv4Address(clean)
        except ValueError:
            raise ValueError("Indirizzo IP non valido.")
    if name == "pin_docente" and clean and not clean.isdigit():
        raise ValueError("Il PIN deve contenere solo numeri.")
    return clean


def public_config(path=None):
    """Valori non sensibili pronti per la UI."""
    path = Path(path) if path else _default_path()
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            data = {}
    out = {}
    for name, (_, _, _, default) in PUBLIC_FIELDS.items():
        value = data.get(name, default)
        try:
            out[name] = _validate(name, value)
        except ValueError:
            out[name] = default
    # Non restituisce mai il PIN in chiaro; basta sapere se è impostato.
    out["pin_docente"] = ""
    out["pin_configured"] = bool(data.get("pin_docente"))
    return out


def update_public(values, path=None):
    """Valida e salva atomicamente; restituisce la configurazione pubblica.

    Il read-modify-write è sotto lock: due POST /api/settings contemporanei
    (due tab, o un click + un CSRF) facevano perdere uno dei due aggiornamenti
    (os.replace è atomico, quindi niente corruzione, ma perdita di dati).
    """
    if not isinstance(values, dict):
        raise ValueError("Configurazione non valida.")
    clean = {k: _validate(k, v) for k, v in values.items() if k in PUBLIC_FIELDS}
    path = Path(path) if path else _default_path()
    with _UPDATE_LOCK:
        current = {}
        if path.exists():
            try:
                current = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(current, dict):
                    current = {}
            except (OSError, ValueError, TypeError):
                current = {}
        current.update(clean)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".config-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(current, f, ensure_ascii=False, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            try:
                Path(tmp).unlink(missing_ok=True)
            except OSError:
                pass
    return public_config(path)
