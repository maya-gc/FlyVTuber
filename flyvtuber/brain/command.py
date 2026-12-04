# flyvtuber/brain/command.py — comportamento da mosca → comando do avatar (emoção, gesto, asas, direção).
from __future__ import annotations

from .behavior import Behavior

# comportamento → (emotion, gesture)  — tabela do SPEC
TABLE = {
    "idle":      ("neutral",   "idle_breathing"),
    "walk":      ("confident", "none"),
    "turn_l":    ("thinking",  "look_left"),
    "turn_r":    ("thinking",  "look_right"),
    "escape":    ("surprised", "shake_head"),
    "feed":      ("happy",     "nod"),
    "reject":    ("sad",       "shake_head"),
    "groom":     ("confused",  "shrug"),
    "fly":       ("excited",   "celebrate"),
    "orient":    ("confident", "point"),
    "attracted": ("happy",     "wave"),
    "averse":    ("sad",       "shake_head"),
}


def _c(x: float) -> float:
    return round(max(0.0, min(1.0, float(x))), 3)


def steer_index(steer: float) -> int:
    """−1..+1 → 0..4 (0 = esquerda total, 2 = frente, 4 = direita total)."""
    return int(max(0, min(4, round(2 + 2 * steer))))


def to_command(b: Behavior, activity: float = 0.0) -> dict:
    """activity: atividade total do cérebro normalizada 0..1."""
    emotion, gesture = TABLE.get(b.name, TABLE["idle"])
    steer = b.steer
    if b.name == "turn_l":
        steer = min(steer, -0.5)
    elif b.name == "turn_r":
        steer = max(steer, 0.5)
    energy = 0.15 if b.name == "idle" else 0.4 + 0.6 * b.intensity
    wing = 1.0 if b.name == "escape" else (b.intensity if b.name == "fly" else 0.1 * b.intensity)
    return {
        "behavior": b.name,
        "emotion": emotion,
        "gesture": gesture,
        "energy": _c(1.0 if b.name == "escape" else energy),
        "wing_beat_intensity": _c(wing),
        "steer": round(max(-1.0, min(1.0, steer)), 3),
        "steer_direction": steer_index(steer),
        "confidence": _c(b.confidence),
        "activity": _c(activity),
    }


class CommandSmoother:
    """Deixa o movimento contínuo: o cérebro decide a cada 100 ms, o corpo não deve "piscar".

    - um comportamento novo só entra depois de aparecer `confirm` blocos seguidos (fuga entra na hora);
    - cada comportamento fica no mínimo `hold_s` (fuga pode interromper);
    - voltar ao repouso pede `idle_confirm` blocos de silêncio;
    - direção, energia e asas passam por média móvel exponencial.
    """

    def __init__(self, block_s: float = 0.1, confirm: int = 2, idle_confirm: int = 4, hold_s: float = 0.8,
                 alpha: float = 0.3):
        self.block_s = block_s
        self.confirm = confirm
        self.idle_confirm = idle_confirm
        self.hold_s = hold_s
        self.alpha = alpha
        self.shown: dict | None = None      # comando em exibição
        self.since = 0.0                    # há quanto tempo (s) o comportamento atual está em exibição
        self._cand: tuple | None = None
        self._streak = 0
        self._cont = {"steer": 0.0, "energy": 0.15, "wing_beat_intensity": 0.0}

    def __call__(self, cmd: dict) -> dict:
        key = (cmd.get("emotion"), cmd.get("gesture"))
        self.since += self.block_s
        if self.shown is None:
            self.shown, self.since = dict(cmd), 0.0
        elif key == (self.shown.get("emotion"), self.shown.get("gesture")):
            self._cand, self._streak = None, 0
            self.shown = dict(cmd)
        else:
            self._streak = self._streak + 1 if key == self._cand else 1
            self._cand = key
            idle = cmd.get("gesture") in ("idle_breathing", "none") and cmd.get("emotion") == "neutral"
            need = 1 if self._urgent(cmd) else (self.idle_confirm if idle else self.confirm)
            can = self._urgent(cmd) or self.since >= self.hold_s
            if self._streak >= need and can:
                self.shown, self.since, self._cand, self._streak = dict(cmd), 0.0, None, 0
        a = 0.6 if self._urgent(self.shown) else self.alpha
        for k in self._cont:
            target = float(self.shown.get(k, cmd.get(k, self._cont[k])))
            if k == "steer" and "steer" not in self.shown:
                target = (int(self.shown.get("steer_direction", 2)) - 2) / 2.0
            self._cont[k] += a * (target - self._cont[k])
        out = dict(self.shown)
        out.update({k: round(v, 3) for k, v in self._cont.items()})
        out["steer_direction"] = steer_index(out["steer"])
        return out

    @staticmethod
    def _urgent(cmd: dict) -> bool:
        return cmd.get("gesture") == "shake_head" and cmd.get("emotion") == "surprised"
