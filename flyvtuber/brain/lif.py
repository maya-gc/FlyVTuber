# flyvtuber/brain/lif.py — LIF do cérebro inteiro (modelo Shiu et al. 2024), event-driven.
#
#   dv/dt = (v_0 - v + g) / t_mbr     dg/dt = -g / tau
#   spike: v > v_th → v = v_rst, g = 0, refratário t_rfc
#   sinapse: g_post += W * w_syn após atraso t_dly
#   estímulo: Poisson r_poi Hz, cada evento soma w_syn * f_poi em v (refratário 0)
# Integração exata do sistema linear por passo dt (equivalente ao método 'linear' do Brian2).
# Otimização: só neurônios fora do repouso (conjunto ativo) são atualizados a cada passo.
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp

DEFAULT_PARAMS = {
    "v_0": -52.0,     # mV
    "v_rst": -52.0,   # mV
    "v_th": -45.0,    # mV
    "t_mbr": 20.0,    # ms
    "tau": 5.0,       # ms
    "t_rfc": 2.2,     # ms
    "t_dly": 1.8,     # ms
    "w_syn": 0.275,   # mV por sinapse
    "r_poi": 150.0,   # Hz
    "f_poi": 250.0,   # escala do peso Poisson
    "dt": 0.1,        # ms
}
_EPS = 1e-3  # mV: abaixo disso o neurônio volta ao repouso exato e sai do conjunto ativo


@dataclass
class SimResult:
    counts: np.ndarray       # spikes por neurônio
    duration_ms: float
    raster: list = field(default_factory=list)  # (passo, índices) se record=True

    @property
    def rates(self) -> np.ndarray:
        """Taxa média em Hz."""
        return self.counts / (self.duration_ms / 1000.0)


class LIFBrain:
    """Simulador com estado (pode rodar em blocos contínuos)."""

    def __init__(self, W: sp.csc_matrix, params: dict | None = None, seed: int = 0):
        self.p = {**DEFAULT_PARAMS, **(params or {})}
        self.W = W.tocsc().astype(np.float32)
        self.n = self.W.shape[0]
        self.seed = seed
        p = self.p
        dt = p["dt"]
        self._decay_v = np.exp(-dt / p["t_mbr"])
        self._decay_g = np.exp(-dt / p["tau"])
        # u(t) = u0 e^{-t/tm} + g0 * k (e^{-t/tau} - e^{-t/tm}),  k = tau / (tau - tm)
        self._k_gv = p["tau"] / (p["tau"] - p["t_mbr"]) * (self._decay_g - self._decay_v)
        self._delay_steps = max(1, int(round(p["t_dly"] / dt)))
        self._rfc_steps = int(round(p["t_rfc"] / dt))
        self.reset()

    def reset(self, seed: int | None = None) -> None:
        p = self.p
        self.rng = np.random.default_rng(self.seed if seed is None else seed)
        self.v = np.full(self.n, p["v_0"], dtype=np.float64)
        self.g = np.zeros(self.n, dtype=np.float64)
        self.rfc = np.zeros(self.n, dtype=np.int32)
        self.active = np.empty(0, dtype=np.int64)
        self._in_act = np.zeros(self.n, dtype=bool)
        self._buf = [[] for _ in range(self._delay_steps + 1)]
        self._t = 0

    def _propagate(self, spk: np.ndarray):
        """Colunas W[:, spk] → (índices pós, peso mV) não agregados."""
        W = self.W
        starts, ends = W.indptr[spk], W.indptr[spk + 1]
        lens = ends - starts
        tot = int(lens.sum())
        if tot == 0:
            return None
        pos = np.repeat(starts - np.cumsum(np.r_[0, lens[:-1]]), lens) + np.arange(tot)
        return W.indices[pos].astype(np.int64), W.data[pos].astype(np.float64) * self.p["w_syn"]

    def run(self, duration_ms: float, stim=None, rate_hz: float | None = None,
            record: bool = False) -> SimResult:
        """Roda `duration_ms`. `stim`: array de índices (taxa r_poi ou `rate_hz`) ou
        lista/dict [(índices, Hz), ...]. Retorna contagem de spikes no bloco."""
        p = self.p
        v0, vth, vrst = p["v_0"], p["v_th"], p["v_rst"]
        steps = int(round(duration_ms / p["dt"]))
        stim_idx, stim_prob = self._stim_arrays(stim, rate_hz)
        poi_w = p["w_syn"] * p["f_poi"]
        counts = np.zeros(self.n, dtype=np.int64)
        raster = []
        nb = len(self._buf)
        v, g, rfc = self.v, self.g, self.rfc
        is_stim = np.zeros(self.n, dtype=bool)
        is_stim[stim_idx] = True
        for _ in range(steps):
            slot = self._t % nb
            new = []
            if self._buf[slot]:
                idx = np.concatenate([a for a, _ in self._buf[slot]])
                w = np.concatenate([b for _, b in self._buf[slot]])
                self._buf[slot] = []
                np.add.at(g, idx, w)
                new.append(idx)
            hit = None
            if stim_idx.size:
                hit = stim_idx[self.rng.random(stim_idx.size) < stim_prob]
                if hit.size:
                    new.append(hit)
            act = self.active
            if new:
                nw = np.concatenate(new)
                nw = nw[~self._in_act[nw]]
                if nw.size:
                    nw = np.unique(nw)
                    self._in_act[nw] = True
                    act = np.concatenate([act, nw])
            if act.size:
                # integra só os não refratários (refratários congelados, como no Brian2)
                free = act[rfc[act] <= 0]
                u = v[free] - v0
                gf = g[free]
                v[free] = v0 + u * self._decay_v + gf * self._k_gv
                g[free] = gf * self._decay_g
                if hit is not None and hit.size:
                    v[hit] += poi_w
                    rfc[hit] = 0
                rfc[act] -= 1
                spk = act[v[act] > vth]
                if spk.size:
                    counts[spk] += 1
                    v[spk] = vrst
                    g[spk] = 0.0
                    rfc[spk] = self._rfc_steps
                    if stim_idx.size:
                        rfc[spk[is_stim[spk]]] = 0
                    out = self._propagate(spk)
                    if out is not None:
                        self._buf[(self._t + self._delay_steps) % nb].append(out)
                    if record:
                        raster.append((self._t, spk.copy()))
                # poda: volta ao repouso quem está quieto
                quiet = (np.abs(v[act] - v0) < _EPS) & (np.abs(g[act]) < _EPS) & (rfc[act] <= 0)
                if quiet.any():
                    q = act[quiet]
                    v[q] = v0
                    g[q] = 0.0
                    rfc[q] = 0
                    self._in_act[q] = False
                    act = act[~quiet]
            self.active = act
            self._t += 1
        return SimResult(counts=counts, duration_ms=steps * p["dt"], raster=raster)

    def _stim_arrays(self, stim, rate_hz):
        dt_s = self.p["dt"] / 1000.0
        if stim is None:
            return np.empty(0, dtype=np.int64), np.empty(0)
        if isinstance(stim, dict):
            pairs = list(stim.items())
        elif isinstance(stim, np.ndarray) or (len(stim) and np.isscalar(list(stim)[0])):
            pairs = [(stim, rate_hz or self.p["r_poi"])]
        else:
            pairs = list(stim)
        idx, prob = [], []
        for k, hz in pairs:
            a = np.asarray(k, dtype=np.int64).ravel()
            idx.append(a)
            prob.append(np.full(a.size, float(hz) * dt_s))
        if not idx:
            return np.empty(0, dtype=np.int64), np.empty(0)
        return np.concatenate(idx), np.concatenate(prob)
