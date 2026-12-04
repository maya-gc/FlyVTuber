# flyvtuber/brain/brain.py — fachada: conectoma + grupos + LIF + código olfativo.
from __future__ import annotations

import numpy as np

from . import connectome as C
from . import neurons as N
from .lif import LIFBrain, SimResult

# Grupos lidos pelo decoder (saídas motoras + sensoriais relevantes + MB).
READOUT = ["escape", "turn_l", "turn_r", "feed", "walk", "groom", "fly", "orient",
           "backward", "bitter", "sugar", "MBON_approach", "MBON_avoid"]

# Estímulos nomeados → (grupo, Hz). Looming é lateralizado (bilateral satura inibição).
NAMED_STIMULI = {
    "sugar": ("sugar", 150.0),
    "bitter": ("bitter", 150.0),
    "looming_l": ("looming_l", 100.0),
    "looming_r": ("looming_r", 100.0),
    "touch": ("antenna_touch", 150.0),
}
KC_FRACTION = 0.05   # inibição APL modelada como k-WTA (5% dos KC ativos por odor)
KC_RATE = 100.0      # Hz do Poisson nos KC do código


class FlyBrain:
    def __init__(self, conn: C.Connectome | None = None, groups: dict | None = None,
                 seed: int = 0, params: dict | None = None):
        self.conn = conn or C.load()
        self.groups = groups or N.load_groups(self.conn)
        self.sim = LIFBrain(self.conn.W, params=params, seed=seed)
        self._idx: dict[str, np.ndarray] = {}
        self._Wkp = None

    def idx(self, name: str) -> np.ndarray:
        if name not in self._idx:
            self._idx[name] = N.indices(self.conn, self.groups, name)
        return self._idx[name]

    # --- código olfativo (PN uniglomerular → KC, k-WTA) ---
    def kc_code(self, glomeruli: list[str], frac: float = KC_FRACTION) -> np.ndarray:
        kc = self.idx("KC")
        gl = self.groups["pn_glomeruli"]["glomeruli"]
        if self._Wkp is None:
            self._pn_order = sorted(gl)
            self._pn_cols = [self.conn.index_of(gl[g]) for g in self._pn_order]
            Wr = self.conn.W.tocsr()[kc]
            self._Wkp = np.column_stack(
                [np.asarray(Wr[:, cols].sum(axis=1)).ravel() for cols in self._pn_cols])
        x = np.array([1.0 if g in glomeruli else 0.0 for g in self._pn_order])
        drive = self._Wkp @ x
        k = max(1, int(frac * len(kc)))
        top = np.argsort(-drive)[:k]
        return np.sort(kc[top[drive[top] > 0]])

    # --- simulação ---
    def stimulus(self, items) -> list:
        """items: lista de nomes de NAMED_STIMULI, (nome, Hz), ou (índices, Hz)."""
        out = []
        for it in items or []:
            if isinstance(it, str):
                grp, hz = NAMED_STIMULI[it]
                out.append((self.idx(grp), hz))
            else:
                key, hz = it
                if isinstance(key, str):
                    grp = NAMED_STIMULI.get(key, (key, hz))[0]
                    out.append((self.idx(grp), float(hz)))
                else:
                    out.append((np.asarray(key, dtype=np.int64), float(hz)))
        return out

    def run(self, ms: float, items=None) -> SimResult:
        return self.sim.run(ms, stim=self.stimulus(items))

    def group_rates(self, res: SimResult, names=READOUT) -> dict[str, float]:
        r = res.rates
        return {n: float(r[self.idx(n)].mean()) if self.idx(n).size else 0.0 for n in names}
