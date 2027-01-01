# -*- coding: utf-8 -*-
"""Diagnostica rete di classe + salute sistema (solo stdlib, offline).

Usato dal pannello (/api/diagnostica) e da riga di comando:
    python tools/netdiag.py
Ritorna un dict JSON-serializzabile: IP, porta, disco, dipendenze.
"""
import importlib.util
import shutil
import socket
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

try:
    from common import lesson_roots
except ImportError:  # importato come tools.netdiag
    from tools.common import lesson_roots


def lan_ips():
    """Tutti gli IPv4 locali non-loopback (una per interfaccia)."""
    ips = set()
    # 1) hostname -> IPs
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                ips.add(ip)
    except Exception:
        pass
    # 2) IP di uscita verso internet (fallisce senza internet: ok, si ignora)
    try:
        # `with`: se connect() fallisce il socket veniva lasciato aperto fino
        # alla GC (stesso difetto gia' corretto in panel._local_ips).
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(1.5)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
        if not ip.startswith("127."):
            ips.add(ip)
    except Exception:
        pass
    return sorted(ips)


def configured_ip():
    """IP configurato (lan_ip_fisso) + rilevati."""
    try:
        from common import load_config
        fisso = str(load_config().get("lan_ip_fisso") or "").strip()
    except Exception:
        fisso = ""
    try:
        import ipaddress
        ipaddress.IPv4Address(fisso)
    except Exception:
        fisso = ""
    return fisso, lan_ips()


def port_free(port):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", int(port)))
        return True
    except Exception:
        return False


def disk_free_mb(path=None):
    try:
        total, used, free = shutil.disk_usage(str(path or BASE))
        return {"totale_mb": round(total / 1048576, 1),
                "liberi_mb": round(free / 1048576, 1)}
    except Exception:
        return {"totale_mb": 0, "liberi_mb": 0}


def diagnose(port=None):
    """Report completo per il pannello."""
    try:
        from common import load_config
        cfg = load_config()
    except Exception:
        cfg = {}
    port = int(port or cfg.get("porta", 8341))
    fisso, ips = configured_ip()
    primario = fisso or (ips[0] if ips else "")
    # disco e porta si calcolano UNA volta: disk_free_mb() e port_free()
    # venivano chiamati due volte a testa per riempire le chiavi alias.
    disco = disk_free_mb()
    libera = port_free(port)
    out = {
        "port": port, "porta": port,
        "port_free": libera, "porta_libera": libera,
        "lan_ip_fisso": fisso, "lan_ips": ips, "lan_ip": primario,
        "ip": primario, "url_locale": f"http://localhost:{port}/",
        "url_lan": f"http://{primario}:{port}/" if primario else None,
        "same_configured_ip": bool(fisso and fisso in ips),
        "stesso_ip_configurato": bool(fisso and fisso in ips),
        "wifi_ok": bool(primario), "firewall_ok": None,
        "disk_free_gb": round(disco["liberi_mb"] / 1024, 1),
        "disco": disco,
        "warnings": ([] if primario else ["Nessun indirizzo LAN rilevato: controlla Wi-Fi o configura lan_ip_fisso in config.json."]),
        "lezioni": sum(1 for root in lesson_roots(BASE)
                       for p in root.glob("*_lesson")
                       if p.is_dir() and (p / "index.html").exists()),
        "deps": {},
        "ok": bool(primario),
    }
    for mod in ("docx", "pypdf", "youtube_transcript_api"):
        # find_spec e non __import__: verificare la presenza di una libreria non
        # deve eseguirla, e la diagnostica viene aperta quando qualcosa non va.
        try:
            out["deps"][mod] = importlib.util.find_spec(mod) is not None
        except (ImportError, ValueError):
            out["deps"][mod] = False
    out["deps"]["ffmpeg"] = bool(shutil.which("ffmpeg"))
    return out


if __name__ == "__main__":
    import json
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except Exception:
        pass
    print(json.dumps(diagnose(), indent=2, ensure_ascii=False))
