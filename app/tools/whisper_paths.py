# -*- coding: utf-8 -*-
"""Cartella cache di Whisper, fuori dalla cartella del progetto.

I binari whisper.cpp e i modelli GGML pesano oltre 150 MB: tenerli nella
radice del repository sporcava la cartella di lavoro e rischiava di finire
in una copia/sincronizzazione del progetto. Si può scegliere una cartella
personalizzata con MINDSMITH_WHISPER_CACHE; in default su Windows si usa
%LOCALAPPDATA%\\GeneratoreLezioni\\whisper_cache, altrove ~/.cache/.
"""
import os
from pathlib import Path


def whisper_cache_dir():
    env = os.environ.get("MINDSMITH_WHISPER_CACHE", "").strip()
    if env:
        return Path(env).expanduser()
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "GeneratoreLezioni" / "whisper_cache"
    return Path.home() / ".cache" / "generatore-lezioni" / "whisper_cache"
