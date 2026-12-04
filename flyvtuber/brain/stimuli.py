# flyvtuber/brain/stimuli.py — eventos do mundo VTuber → padrões sensoriais da mosca.
#
# Evento arbitrário (comando do chat, som, tecla) vira um "odor": conjunto fixo de
# glomérulos escolhido por hash estável do nome → código KC esparso (brain.kc_code).
# Estímulos inatos (açúcar, amargo, looming, toque) vêm de brain.NAMED_STIMULI.
from __future__ import annotations

import hashlib

import numpy as np

from .brain import KC_RATE, NAMED_STIMULI, FlyBrain

N_GLOMERULI = 3


def event_glomeruli(event: str, glomeruli: list[str], k: int = N_GLOMERULI) -> list[str]:
    """Mesmo evento → mesmos glomérulos (hash SHA-256, independente de execução)."""
    seed = int.from_bytes(hashlib.sha256(event.strip().lower().encode()).digest()[:8], "big")
    rng = np.random.default_rng(seed)
    return sorted(rng.choice(sorted(glomeruli), size=k, replace=False).tolist())


class StimulusEncoder:
    def __init__(self, brain: FlyBrain):
        self.brain = brain
        self._cache: dict[str, np.ndarray] = {}

    @property
    def glomeruli(self) -> list[str]:
        return sorted(self.brain.groups["pn_glomeruli"]["glomeruli"])

    def event_code(self, event: str) -> np.ndarray:
        if event not in self._cache:
            self._cache[event] = self.brain.kc_code(event_glomeruli(event, self.glomeruli))
        return self._cache[event]

    def encode(self, event: str | None = None, named: list[str] | None = None,
               hz: float | None = None) -> list:
        """→ itens para FlyBrain.run: [(índices, Hz), ...]."""
        items = []
        for n in named or []:
            if n not in NAMED_STIMULI:
                raise KeyError(f"estímulo desconhecido: {n}")
            grp, base_hz = NAMED_STIMULI[n]
            items.append((self.brain.idx(grp), hz or base_hz))
        if event:
            items.append((self.event_code(event), KC_RATE))
        return items


def overlap(a: np.ndarray, b: np.ndarray) -> float:
    """Jaccard entre dois códigos."""
    u = np.union1d(a, b).size
    return np.intersect1d(a, b).size / u if u else 0.0
