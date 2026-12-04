# flyvtuber/brain/plasticity.py — aprendizado do corpo cogumelo (único lugar plástico).
#
# Só sinapses KC→MBON mudam. Regra (depressão dopaminérgica, Hige 2015 / Aso 2016):
#   f_kj ← clip(f_kj − η · a_k · d_j + ρ · (1 − f_kj), f_min, 1)
#   a_k = KC k pertence ao código da pista (0/1); d_j = sinal de ensino do MBON j
#   d_j = Σ_d A[j,d] · taxa_DAN_d (A = |W DAN→MBON| normalizado) / máx
# Peso efetivo = peso_conectoma × f. Resto do conectoma fixo.
from __future__ import annotations

from pathlib import Path

import numpy as np

from .brain import FlyBrain
from .lif import SimResult



class MBPlasticity:
    def __init__(self, brain: FlyBrain, eta: float = 0.3, rho: float = 0.0, f_min: float = 0.0):
        self.brain, self.eta, self.rho, self.f_min = brain, eta, rho, f_min
        W = brain.sim.W
        n = W.shape[0]
        kc, mb = brain.idx("KC"), brain.idx("MBON")
        iskc = np.zeros(n, bool); iskc[kc] = True
        ismb = np.zeros(n, bool); ismb[mb] = True
        col = np.repeat(np.arange(n), np.diff(W.indptr))
        row = W.indices
        self.pos = np.flatnonzero(iskc[col] & ismb[row])     # posições em W.data
        self.pre = col[self.pos]                               # índice KC
        self.mb = mb
        self.mb_of = np.searchsorted(mb, row[self.pos])        # índice local MBON
        self.base = W.data[self.pos].copy()
        self.f = np.ones(self.pos.size)
        self.dans = np.concatenate([brain.idx("DAN_reward"), brain.idx("DAN_punish")])
        Wr = brain.conn.W.tocsr()
        A = abs(Wr[mb][:, self.dans]).toarray()
        self.A = A / (A.sum(axis=1, keepdims=True) + 1e-9)

    def apply(self) -> None:
        self.brain.sim.W.data[self.pos] = self.base * self.f

    def update(self, res: SimResult, kc_code=None) -> float:
        """Aplica a regra com o resultado de um ensaio. Retorna |Δf| médio.
        kc_code: KCs da pista (código k-WTA). No LIF a atividade KC se espalha de forma
        inespecífica (sem APL/junções gap realistas), então a elegibilidade usa o código."""
        if kc_code is not None:
            a = np.isin(self.pre, kc_code).astype(float)
        else:
            a = (res.counts[self.pre] > 0).astype(float)
        teach = self.A @ res.rates[self.dans]
        mx = teach.max()
        if mx <= 0:
            return 0.0
        d = (teach / mx)[self.mb_of]
        old = self.f.copy()
        self.f = np.clip(self.f - self.eta * a * d + self.rho * (1 - self.f), self.f_min, 1.0)
        self.apply()
        return float(np.abs(self.f - old).mean())

    def reset(self) -> None:
        self.f[:] = 1.0
        self.apply()

    def save(self, path: Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        np.savez(path, f=self.f, pos=self.pos)

    def load(self, path: Path) -> bool:
        path = Path(path)
        if not path.exists():
            return False
        z = np.load(path)
        if z["pos"].shape != self.pos.shape or not np.array_equal(z["pos"], self.pos):
            return False
        self.f = z["f"].astype(float)
        self.apply()
        return True


def mbon_response(rates: dict[str, float]) -> tuple[float, float]:
    return rates.get("MBON_avoid", 0.0), rates.get("MBON_approach", 0.0)


def valence(now: dict[str, float], naive: dict[str, float]) -> float:
    """Valência aprendida −1..1: queda relativa de MBON_avoid (→ atração) menos
    queda relativa de MBON_approach (→ aversão), vs resposta ingênua à mesma pista."""
    av0, ap0 = mbon_response(naive)
    av, ap = mbon_response(now)
    d_av = (av0 - av) / av0 if av0 > 0 else 0.0
    d_ap = (ap0 - ap) / ap0 if ap0 > 0 else 0.0
    return float(max(-1.0, min(1.0, 2.0 * (d_av - d_ap))))
