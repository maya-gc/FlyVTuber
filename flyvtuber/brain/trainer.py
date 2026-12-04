# flyvtuber/brain/trainer.py — treino estilo mosca: condicionamento clássico no corpo cogumelo.
#
# Evento (pista/odor) pareado com dopamina:
#   alvo "attracted" → DAN_reward (PAM)  → MBON_avoid deprimido → pista vira atraente
#   alvo "averse"    → DAN_punish (PPL1) → MBON_approach deprimido → pista vira aversiva
# Mosca aprende VALÊNCIA (gostar/evitar), não truques arbitrários — limite biológico real.
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from .behavior import VALENCE_MIN
from .brain import FlyBrain
from .plasticity import MBPlasticity, valence
from .stimuli import StimulusEncoder

from .. import LOGS, STATE

LOG_PATH = LOGS / "treino.jsonl"
MEMORY_DIR = STATE / "memoria"          # memoria.json + pesos_mb.npz
US_GROUP = {"attracted": "DAN_reward", "averse": "DAN_punish"}
US_HZ = 150.0
LABELS = ["attracted", "averse", "neutral"]


class Trainer:
    def __init__(self, brain: FlyBrain, plasticity: MBPlasticity | None = None,
                 encoder: StimulusEncoder | None = None, trial_ms: float = 300.0,
                 log_path: Path | None = LOG_PATH):
        self.brain = brain
        self.mb = plasticity or MBPlasticity(brain)
        self.enc = encoder or StimulusEncoder(brain)
        self.trial_ms = trial_ms
        self.log_path = Path(log_path) if log_path else None
        self._naive: dict[str, dict] = {}
        self.trained: set[str] = set()
        self.memory: dict[str, dict] = {}   # evento → alvo, valência, nº ensaios, curva
        self.memory_dir = MEMORY_DIR

    def _log(self, rec: dict) -> None:
        if not self.log_path:
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def probe(self, event: str, seed: int = 0) -> dict:
        """Apresenta só a pista e devolve taxas por grupo."""
        self.brain.sim.reset(seed)
        res = self.brain.run(self.trial_ms, self.enc.encode(event=event))
        return self.brain.group_rates(res)

    def naive(self, event: str) -> dict:
        """Resposta ingênua (pesos KC→MBON originais), cacheada por evento."""
        if event not in self._naive:
            saved = self.mb.f.copy()
            self.mb.reset()
            self._naive[event] = self.probe(event, seed=12345)
            self.mb.f = saved
            self.mb.apply()
        return self._naive[event]

    def valence_of(self, event: str, seed: int = 0) -> float:
        return valence(self.probe(event, seed), self.naive(event))

    def train(self, event: str, target: str, n_trials: int = 5, seed0: int = 100,
              us_hz: float = US_HZ, on_trial=None, stop=None) -> list[dict]:
        """Condicionamento: pista + dopamina (`us_hz` = intensidade do reforço).
        on_trial(rec) é chamado a cada ensaio (curva ao vivo); stop() → interrompe."""
        if target not in US_GROUP:
            raise ValueError(f"alvo deve ser {list(US_GROUP)}")
        self.naive(event)
        us = (self.brain.idx(US_GROUP[target]), float(us_hz))
        mem = self.memory.setdefault(event, {"target": target, "trials": 0, "curve": []})
        if mem.get("target") != target:            # reversão: aprende o oposto por cima
            mem["target"] = target
        hist = []
        for i in range(n_trials):
            if stop and stop():
                break
            self.brain.sim.reset(seed0 + mem["trials"] + i)
            res = self.brain.run(self.trial_ms, self.enc.encode(event=event) + [us])
            df = self.mb.update(res, kc_code=self.enc.event_code(event))
            rates = self.probe(event, seed=seed0 + 1000 + mem["trials"] + i)
            v = valence(rates, self.naive(event))
            rec = {"ts": time.time(), "event": event, "target": target, "trial": mem["trials"] + i,
                   "kind": "train", "us_hz": us_hz, "delta_f": round(df, 5), "valence": round(v, 3),
                   "mbon_avoid": round(rates.get("MBON_avoid", 0.0), 2),
                   "mbon_approach": round(rates.get("MBON_approach", 0.0), 2)}
            hist.append(rec)
            self._remember(event, rec)
            self._log(rec)
            if on_trial:
                on_trial(rec)
        mem["trials"] += len(hist)
        self.trained.add(event)
        return hist

    def _remember(self, event: str, rec: dict) -> None:
        mem = self.memory.setdefault(event, {"target": rec.get("target"), "trials": 0, "curve": []})
        mem["valence"] = rec["valence"]
        mem["updated"] = rec["ts"]
        mem["curve"] = (mem.get("curve", []) + [{"t": rec["trial"], "v": rec["valence"], "k": rec["kind"]}])[-120:]

    def _code_mask(self, event: str) -> np.ndarray:
        return np.isin(self.mb.pre, self.enc.event_code(event))

    def extinguish(self, event: str, n_trials: int = 5, rate: float = 0.25, seed0: int = 700,
                   on_trial=None, stop=None) -> list[dict]:
        """Extinção: pista repetida SEM reforço → a memória enfraquece (as sinapses KC→MBON
        da pista recuperam uma fração `rate` por ensaio)."""
        if event not in self.memory and event not in self.trained:
            raise ValueError(f"'{event}' não foi treinado")
        m = self._code_mask(event)
        mem = self.memory.setdefault(event, {"target": None, "trials": 0, "curve": []})
        hist = []
        for i in range(n_trials):
            if stop and stop():
                break
            self.mb.f[m] += rate * (1.0 - self.mb.f[m])
            self.mb.apply()
            rates = self.probe(event, seed=seed0 + mem["trials"] + i)
            v = valence(rates, self.naive(event))
            rec = {"ts": time.time(), "event": event, "target": mem.get("target"), "trial": mem["trials"] + i,
                   "kind": "extinction", "valence": round(v, 3),
                   "mbon_avoid": round(rates.get("MBON_avoid", 0.0), 2),
                   "mbon_approach": round(rates.get("MBON_approach", 0.0), 2)}
            hist.append(rec)
            self._remember(event, rec)
            self._log(rec)
            if on_trial:
                on_trial(rec)
        mem["trials"] += len(hist)
        return hist

    def forget(self, event: str) -> None:
        """Apaga a memória de um evento (sinapses da pista voltam ao conectoma original)."""
        m = self._code_mask(event)
        self.mb.f[m] = 1.0
        self.mb.apply()
        self.trained.discard(event)
        self.memory.pop(event, None)

    def forget_all(self) -> None:
        self.mb.reset()
        self.trained.clear()
        self.memory.clear()

    def save_state(self, directory: Path | None = None) -> None:
        """Salva pesos do corpo cogumelo + memória por evento (sobrevive a reinício)."""
        d = Path(directory or self.memory_dir)
        d.mkdir(parents=True, exist_ok=True)
        self.mb.save(d / "pesos_mb.npz")
        (d / "memoria.json").write_text(json.dumps({"trained": sorted(self.trained), "memory": self.memory},
                                                   ensure_ascii=False, indent=1), encoding="utf-8")

    def load_state(self, directory: Path | None = None) -> bool:
        d = Path(directory or self.memory_dir)
        ok = self.mb.load(d / "pesos_mb.npz")
        f = d / "memoria.json"
        if f.exists():
            data = json.loads(f.read_text(encoding="utf-8"))
            self.trained = set(data.get("trained", []))
            self.memory = data.get("memory", {}) or {}
        return ok

    def copy_from(self, other: Trainer) -> None:
        """Recebe a memória de outro trainer (cópia de treino → cérebro ao vivo)."""
        self.mb.f = other.mb.f.copy()
        self.mb.apply()
        self.trained = set(other.trained)
        self.memory = json.loads(json.dumps(other.memory))
        self._naive.update(other._naive)

    @staticmethod
    def label(v: float) -> str:
        if v >= VALENCE_MIN:
            return "attracted"
        if v <= -VALENCE_MIN:
            return "averse"
        return "neutral"

    def evaluate(self, expected: dict[str, str], n_tests: int = 5, seed0: int = 5000) -> dict:
        """expected: evento → rótulo esperado (attracted|averse|neutral).
        Acerto vs acaso (1/3) por teste binomial unilateral."""
        hits = total = 0
        per = {}
        for ev, exp in expected.items():
            vals = [self.valence_of(ev, seed=seed0 + k) for k in range(n_tests)]
            labs = [self.label(v) for v in vals]
            ok = sum(lab == exp for lab in labs)
            per[ev] = {"expected": exp, "labels": labs, "valences": [round(v, 3) for v in vals]}
            hits += ok
            total += n_tests
        p = binomtest(hits, total, 1 / 3, alternative="greater").pvalue
        out = {"accuracy": hits / total, "hits": hits, "total": total, "p_value": float(p), "per_event": per}
        self._log({"ts": time.time(), "evaluate": {k: v for k, v in out.items() if k != "per_event"}})
        return out
