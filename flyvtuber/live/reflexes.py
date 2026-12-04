"""Reflexos gravados: a resposta REAL do cérebro a cada estímulo, gravada uma vez e tocada na live.

O LIF do conectoma inteiro roda 3–11× mais devagar que o tempo real quando estimulado.
Para a live reagir em menos de 1 s, gravamos (numa cópia do cérebro, em segundo plano)
cada estímulo inato × intensidade e cada evento treinado, bloco a bloco: comportamento,
comando do avatar, taxas por região/grupo e a atividade dos neurônios do mapa.
Na live o motor toca a gravação — é o cérebro de verdade, só que gravado; o painel e o
overlay mostram "reflexo gravado". Eventos são regravados quando a memória muda.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import CACHE

VERSION = 2          # 2: direção sem ruído de 1 spike + nome do comportamento no comando
LEVELS = (1.0, 0.6, 1.5)          # ordem de gravação: o padrão primeiro
STIM_MS = 2000.0
TAIL_MS = 600.0
DIR = CACHE / "reflexos"


def level_bucket(level: float) -> float:
    return min(LEVELS, key=lambda lv: abs(lv - float(level)))


def key_for(kind: str, name: str, level: float = 1.0) -> str:
    if kind == "event":
        return "event:" + name.strip().lower()
    return f"stim:{name}@{level_bucket(level):.1f}"


def _fname(key: str) -> str:
    return re.sub(r"[^\w.@-]+", "_", key.replace(":", "__")) + ".npz"


@dataclass
class Recording:
    frames: list[dict]               # cada frame: behavior, cmd, groups, scores, valence, activity
    samples: np.ndarray              # (F, S) uint8 — atividade dos neurônios do mapa
    regions: np.ndarray              # (F, R) float32 — Hz médio por região
    stim_frames: int                 # quantos frames têm o estímulo ligado
    meta: dict = field(default_factory=dict)

    def frame(self, i: int) -> dict:
        f = dict(self.frames[i])
        f["sample_bytes"] = self.samples[i].tobytes() if self.samples.size else b""
        f["regions"] = self.regions[i].tolist() if self.regions.size else None
        f["replay"] = True
        return f

    def playback(self, ms: float, block_ms: float):
        """Índices de frame para durar `ms`: repete o trecho estável do estímulo e termina na cauda."""
        want = max(1, int(round(ms / block_ms)))
        n_stim = self.stim_frames
        steady = list(range(n_stim // 2, n_stim)) or [max(0, n_stim - 1)]
        idx = list(range(min(want, n_stim)))
        k = 0
        while len(idx) < want:
            idx.append(steady[k % len(steady)])
            k += 1
        return idx + list(range(n_stim, len(self.frames)))


class ReflexStore:
    def __init__(self, directory: Path = DIR, n_sample: int = 0):
        self.dir = Path(directory)
        self.n_sample = n_sample
        self._mem: dict[str, Recording] = {}

    def _path(self, key: str) -> Path:
        return self.dir / _fname(key)

    def get(self, key: str) -> Recording | None:
        if key in self._mem:
            return self._mem[key]
        p = self._path(key)
        if not p.exists():
            return None
        try:
            z = np.load(p, allow_pickle=False)
            meta = json.loads(str(z["meta"]))
            if meta.get("version") != VERSION or meta.get("n_sample") != self.n_sample:
                return None
            rec = Recording(frames=meta["frames"], samples=z["samples"], regions=z["regions"],
                            stim_frames=int(meta["stim_frames"]), meta=meta)
        except Exception:
            return None
        self._mem[key] = rec
        return rec

    def put(self, key: str, rec: Recording) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        meta = {**rec.meta, "version": VERSION, "n_sample": self.n_sample, "key": key,
                "frames": rec.frames, "stim_frames": rec.stim_frames}
        tmp = self._path(key).with_suffix(".tmp.npz")
        np.savez_compressed(tmp, samples=rec.samples, regions=rec.regions, meta=np.array(json.dumps(meta)))
        tmp.replace(self._path(key))
        self._mem[key] = rec

    def drop(self, key: str) -> None:
        self._mem.pop(key, None)
        self._path(key).unlink(missing_ok=True)

    def has(self, key: str) -> bool:
        return self.get(key) is not None

    def innate_keys(self, names) -> list[tuple[str, str, float]]:
        out = []
        for lv in LEVELS:
            for n in names:
                out.append((key_for("stim", n, lv), n, lv))
        return out

    def status(self, names) -> dict:
        keys = self.innate_keys(names)
        done = sum(1 for k, _, _ in keys if self.has(k))
        return {"done": done, "total": len(keys)}
