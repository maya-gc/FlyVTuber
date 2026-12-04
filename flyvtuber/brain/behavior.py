# flyvtuber/brain/behavior.py — decodifica taxas de DN (+ valência do MB) em comportamento.
#
# Cada saída tem taxa de referência (Hz) que equivale a "comportamento pleno".
# score = taxa / referência; vence o maior score ≥ THRESHOLD, senão idle.
from __future__ import annotations

from dataclasses import dataclass, field

# Hz de referência por grupo (calibrado no LIF: sugar→MN9 ~90 Hz, looming→GF ~40–75 Hz)
REF_HZ = {
    "escape": 40.0, "feed": 60.0, "groom": 60.0, "orient": 120.0,
    "walk": 40.0, "fly": 40.0, "turn": 30.0,
}
THRESHOLD = 0.15
TURN_FLOOR_HZ = 20.0   # abaixo disso a diferença esq/dir é ruído de 1 spike, não uma virada
BITTER_REF = 100.0     # taxa GRN amargo p/ rejeição plena
VALENCE_MIN = 0.25     # |valência| mínima para virar comportamento aprendido

BEHAVIORS = ["idle", "walk", "turn_l", "turn_r", "escape", "feed", "reject",
             "groom", "fly", "orient", "attracted", "averse"]


@dataclass
class Behavior:
    name: str
    confidence: float                 # margem vencedor vs 2º, 0..1
    intensity: float                  # score do vencedor, 0..1
    steer: float                      # −1 (esq) .. +1 (dir)
    scores: dict = field(default_factory=dict)


def _clip(x: float) -> float:
    return max(0.0, min(1.0, x))


def decode(rates: dict[str, float], valence: float | None = None) -> Behavior:
    """rates: taxas médias por grupo (ver brain.READOUT). valence: −1..1 do MB (opcional)."""
    g = lambda k: float(rates.get(k, 0.0))
    tl, tr = g("turn_l"), g("turn_r")
    steer = (tr - tl) / max(tr + tl, TURN_FLOOR_HZ)
    s = {
        "escape": g("escape") / REF_HZ["escape"],
        "feed": g("feed") / REF_HZ["feed"],
        "groom": g("groom") / REF_HZ["groom"],
        "orient": g("orient") / REF_HZ["orient"],
        "walk": g("walk") / REF_HZ["walk"],
        "fly": g("fly") / REF_HZ["fly"],
        "turn_l": tl / REF_HZ["turn"],
        "turn_r": tr / REF_HZ["turn"],
        # amargo presente sem alimentação → rejeição (retração da probóscide)
        "reject": max(0.0, g("bitter") / BITTER_REF - g("feed") / REF_HZ["feed"]),
    }
    if valence is not None and abs(valence) >= VALENCE_MIN:
        s["attracted" if valence > 0 else "averse"] = abs(valence)
    # fuga domina (Giant Fiber é comando de alta prioridade)
    if s["escape"] >= THRESHOLD:
        s["escape"] += 1.0
    ranked = sorted(s.items(), key=lambda kv: kv[1], reverse=True)
    best, top = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    if top < THRESHOLD:
        return Behavior("idle", confidence=_clip(1.0 - top / THRESHOLD), intensity=0.0,
                        steer=steer, scores=s)
    return Behavior(best, confidence=_clip((top - second) / max(top, 1e-9)),
                    intensity=_clip(top if best != "escape" else top - 1.0), steer=steer, scores=s)
