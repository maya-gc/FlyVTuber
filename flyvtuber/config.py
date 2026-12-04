"""Configuração editável (state/config.json), mesclada com os padrões abaixo.

O painel grava aqui (aba Live); editar o arquivo à mão também vale (reinicie).
"""
from __future__ import annotations

import copy
import json
import threading
from pathlib import Path

from . import STATE

PATH = STATE / "config.json"

DEFAULTS: dict = {
    "live": {
        "reflexes": True,          # reflexos gravados do próprio cérebro: reação em < 1 s
        "safe_mode": False,        # só reações leves (sem sustos nem amargo)
        "paused": False,           # pausa a entrada do chat
        "approve_chat": False,     # tudo do chat espera aprovação no painel
        "approve_training": True,  # treinos vindos do chat esperam aprovação
        "cooldown_user_s": 20,     # por pessoa
        "max_per_min": 12,         # limite global de ações do chat por minuto
        "queue_max": 20,
        "priority": "below_normal",  # prioridade do processo (normal | below_normal | idle)
        "cpu_cores": [],           # ex.: [4, 5, 6, 7] fixa o cérebro nesses núcleos (vazio = todos)
    },
    "chat": {
        "twitch_channel": "",      # leitura anônima do chat da Twitch (comandos e bits)
        "commands": {"!acucar": "sugar", "!açúcar": "sugar", "!limao": "bitter", "!limão": "bitter",
                     "!carinho": "touch", "!susto": "looming"},
        "rewards": {"dar açúcar": "sugar", "limão no açúcar": "bitter", "susto": "looming",
                    "carinho": "touch"},
        "bits_min": 50,            # bits/Super Chat a partir disso = susto (intensidade ∝ valor)
        "cue_commands": True,      # outros !palavra viram um "cheiro" (evento) para a mosca
        "cue_min_len": 3,
        "blocklist": [],           # palavras que nunca viram cheiro/treino (somam à lista padrão)
        "raid": "sugar",           # raid/hype train → banquete (açúcar forte)
    },
    "demo": {"interval_s": 6},
}

_lock = threading.Lock()


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load(path: Path = PATH) -> dict:
    try:
        user = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        user = {}
    return _merge(DEFAULTS, user)


def save(cfg: dict, path: Path = PATH) -> None:
    with _lock:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(path).with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)


def update(cfg: dict, patch: dict, path: Path = PATH) -> dict:
    """Aplica só chaves conhecidas (seções live/chat/demo) e grava."""
    for sec, vals in (patch or {}).items():
        if sec in DEFAULTS and isinstance(vals, dict):
            for k, v in vals.items():
                if k in DEFAULTS[sec]:
                    want = type(DEFAULTS[sec][k])
                    if want is float and isinstance(v, int):
                        v = float(v)
                    if want is int and isinstance(v, float) and v.is_integer():
                        v = int(v)
                    if isinstance(v, want):
                        cfg[sec][k] = v
    save(cfg, path)
    return cfg
