"""FlyVTuber — o cérebro real de uma mosca (conectoma FlyWire 783) dirigindo qualquer VTuber.

Pacote único: cérebro (`brain`), personagem/Warudo (`avatar`), live/chat (`live`) e
painel/overlay (`web`). Entrada: `python -m flyvtuber` (ou FlyVTuber.exe).
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

__version__ = "2.0.0"

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"            # baixado/gerado: dados FlyWire, caches, modelos de teste
STATE = ROOT / "state"          # o que é seu: memória da mosca, perfis, presets, config
LOGS = ROOT / "logs"
CACHE = DATA / "cache"

PORT = int(os.environ.get("FLYVTUBER_PORT", "8002"))
WARUDO_PORT = 18989


def setup_logging(level: str | None = None) -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    logging.basicConfig(level=level or os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname).1s %(name)s: %(message)s", datefmt="%H:%M:%S")
