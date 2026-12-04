"""Presets de personalidade: a "mosca" inteira num nome (memória + perfil de expressões + regras do chat).

Trocar de preset = trocar de humor/personagem sem refazer treino. Ficam em state/presets/<nome>/.
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from .. import STATE

DIR = STATE / "presets"


def safe(name: str) -> str:
    s = re.sub(r"[^\w -]+", "", name, flags=re.U).strip().replace(" ", "_")
    if not s:
        raise ValueError("nome inválido")
    return s[:40]


def list_presets(directory: Path = DIR) -> list[dict]:
    out = []
    for d in sorted(directory.glob("*/")) if directory.exists() else []:
        meta = d / "preset.json"
        try:
            m = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            m = {}
        out.append({"name": d.name, "saved": m.get("saved"), "events": m.get("events", [])})
    return out


def save(name: str, trainer, profile, cfg: dict, directory: Path = DIR) -> Path:
    d = directory / safe(name)
    d.mkdir(parents=True, exist_ok=True)
    trainer.save_state(d / "memoria")
    (d / "perfil.json").write_text(json.dumps(profile.to_json(), indent=2, ensure_ascii=False), encoding="utf-8")
    (d / "chat.json").write_text(json.dumps(cfg.get("chat", {}), indent=2, ensure_ascii=False), encoding="utf-8")
    (d / "preset.json").write_text(json.dumps({"saved": time.strftime("%Y-%m-%d %H:%M"),
                                               "events": sorted(trainer.memory)}, ensure_ascii=False),
                                   encoding="utf-8")
    return d


def load(name: str, trainers: list, link=None, cfg: dict | None = None, directory: Path = DIR) -> dict:
    """Carrega a memória em todos os trainers (ao vivo + cópia), o perfil e as regras do chat."""
    d = directory / safe(name)
    if not d.is_dir():
        raise FileNotFoundError(f"preset '{name}' não existe")
    for tr in trainers:
        if tr is not None:
            tr.forget_all()
            tr.load_state(d / "memoria")
    if trainers and trainers[0] is not None:
        trainers[0].save_state()                 # vira a memória atual
    if link is not None and (d / "perfil.json").exists():
        from ..avatar import profile as cp
        prof = cp.CharacterProfile.from_json(json.loads((d / "perfil.json").read_text(encoding="utf-8")))
        if not link.status or link.status.get("character") in (None, prof.name):
            link.profile = prof
            cp.save(prof, link.characters_dir)
    if cfg is not None and (d / "chat.json").exists():
        from .. import config
        cfg["chat"].update(json.loads((d / "chat.json").read_text(encoding="utf-8")))
        config.save(cfg)
    return {"name": d.name, "events": sorted(trainers[0].memory) if trainers and trainers[0] else []}


def delete(name: str, directory: Path = DIR) -> None:
    shutil.rmtree(directory / safe(name), ignore_errors=True)
