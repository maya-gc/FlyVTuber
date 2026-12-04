# flyvtuber/brain/atlas.py — mapa anatômico do conectoma para o painel.
#
# Cada neurônio ganha posição 3D (média dos pontos de `coordinates`, em µm) e um
# neurópilo dominante (onde tem mais sinapses de entrada+saída em `connections`).
# Os 78 neurópilos FlyWire são agrupados em 12 regiões "de livro" (lobo óptico,
# corpo cogumelo, complexo central...). Resultado em cache/atlas.npz (prepare.py).
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .connectome import CACHE_DIR, Connectome, read_table

ATLAS_PATH = CACHE_DIR / "atlas.npz"

# chave, nome, cor, neurópilos (sem _L/_R), o que faz
REGIONS = [
    ("OL", "Lobo óptico", "#5b8def", ["ME", "LO", "LOP", "LA", "AME"], "visão: movimento, looming, cor"),
    ("VLNP", "Ventrolateral", "#7a6ff0", ["AVLP", "PVLP", "PLP", "WED", "AOTU"], "integração visual e auditiva; detecta ameaça"),
    ("AL", "Lobo antenal", "#f2b33d", ["AL"], "olfato: glomérulos recebem os ORN"),
    ("MB", "Corpo cogumelo", "#ef6f6c", ["MB_CA", "MB_PED", "MB_VL", "MB_ML"], "memória e aprendizado (KC→MBON, dopamina)"),
    ("LH", "Corno lateral", "#f08a4b", ["LH"], "olfato inato (atração/repulsa sem aprender)"),
    ("SNP", "Protocérebro superior", "#c46fd6", ["SMP", "SLP", "SIP"], "integração, decisões, saída do MB"),
    ("INP", "Neurópilos inferiores", "#9a8fb0", ["CRE", "ICL", "SCL", "IB", "ATL"], "conexões entre centros"),
    ("CX", "Complexo central", "#3fc1a5", ["FB", "EB", "PB", "NO"], "navegação e orientação (bússola)"),
    ("LX", "Complexo lateral", "#5fd38a", ["LAL", "BU", "GA"], "comando de virar e andar"),
    ("VMNP", "Ventromedial", "#8fb5d9", ["VES", "EPA", "GOR", "SPS", "IPS"], "comandos descendentes (fuga, voo)"),
    ("PENP", "Mecanossensorial", "#d9c56f", ["SAD", "AMMC", "FLA", "CAN", "PRW"], "antena (toque, som) e gustação"),
    ("GNG", "Gânglio gnatal", "#e86fa8", ["GNG", "OCG", "UNASGD"], "paladar, alimentação, saída motora"),
]
REGION_KEYS = [r[0] for r in REGIONS]


def neuropil_region(np_name: str) -> int:
    base = np_name[:-2] if np_name[-2:] in ("_L", "_R") else np_name
    for i, r in enumerate(REGIONS):
        if base in r[3]:
            return i
    return REGION_KEYS.index("INP")


def _positions(col: pd.Series) -> np.ndarray:
    """Coluna `position`: texto "[x y z]" (csv) ou lista/array (parquet) → (n, 3) nm."""
    first = col.iloc[0] if len(col) else ""
    if isinstance(first, str):
        return col.str.strip("[]").str.split(expand=True).iloc[:, :3].astype(np.float64).values
    return np.stack([np.asarray(v, dtype=np.float64)[:3] for v in col.values])


def build(conn: Connectome, base: Path | None = None) -> dict:
    """Posição + neurópilo dominante por neurônio (índices do conectoma)."""
    n = conn.n
    lut = pd.Index(conn.root_ids)
    # --- neurópilo dominante (entrada + saída) ---
    con = read_table("connections", base, usecols=["pre_root_id", "post_root_id", "neuropil", "syn_count"],
                     dtype={"neuropil": "category"})
    con["neuropil"] = con.neuropil.astype("category")      # parquet ignora dtype=
    nps = list(con.neuropil.cat.categories)
    codes = con.neuropil.cat.codes.values.astype(np.int64)
    K = len(nps)
    score = np.zeros(n * K, np.float64)
    for col in ("pre_root_id", "post_root_id"):
        idx = lut.get_indexer(con[col].values)
        ok = idx >= 0
        score += np.bincount(idx[ok] * K + codes[ok], weights=con.syn_count.values[ok], minlength=n * K)
    score = score.reshape(n, K)
    dom = score.argmax(axis=1)
    has = score.max(axis=1) > 0
    np_region = np.array([neuropil_region(x) for x in nps], np.int8)
    region = np.where(has, np_region[dom], REGION_KEYS.index("INP")).astype(np.int8)
    side = np.array([1 if x.endswith("_R") else -1 if x.endswith("_L") else 0 for x in nps], np.int8)[dom]
    # --- posição (µm): média dos pontos do neurônio ---
    xyz = np.full((n, 3), np.nan, np.float32)
    try:
        co = read_table("coordinates", base, usecols=["root_id", "position"])
        pos = _positions(co.position) / 1000.0
        idx = lut.get_indexer(co.root_id.values)
        ok = idx >= 0
        c = np.bincount(idx[ok], minlength=n).astype(np.float64)
        s = np.column_stack([np.bincount(idx[ok], weights=pos[ok, j], minlength=n) for j in range(3)])
        got = c > 0
        xyz[got] = (s[got] / c[got, None]).astype(np.float32)
    except FileNotFoundError:
        pass
    # sem coordenada → centro do neurópilo dominante (+ ruído) ou do cérebro
    miss = np.isnan(xyz[:, 0])
    if miss.any():
        rng = np.random.default_rng(0)
        center = np.nanmean(xyz, axis=0) if (~miss).any() else np.array([500, 250, 100], np.float32)
        for k in np.unique(dom[miss]):
            m = miss & (dom == k)
            ref = (~miss) & (dom == k)
            c0 = xyz[ref].mean(axis=0) if ref.any() else center
            xyz[m] = c0 + rng.normal(0, 8, (m.sum(), 3))
    return {"xyz": xyz, "region": region, "side": side, "neuropil": dom.astype(np.int16),
            "neuropils": np.array(nps)}


def load(conn: Connectome, base: Path | None = None, path: Path = ATLAS_PATH) -> dict:
    path = Path(path)
    if path.exists():
        z = np.load(path, allow_pickle=False)
        if z["xyz"].shape[0] == conn.n:
            return {k: z[k] for k in z.files}
    a = build(conn, base)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **a)
    return a


class Atlas:
    """Amostra de neurônios para desenhar + agregação por região."""

    def __init__(self, data: dict, n_sample: int = 24000, must: np.ndarray | None = None, seed: int = 0):
        self.xyz = data["xyz"]
        self.region = data["region"].astype(np.int64)
        self.side = data["side"]
        n = len(self.region)
        rng = np.random.default_rng(seed)
        # lobo óptico tem ~60% dos neurônios: amostra menos dele para o centro aparecer
        w = np.where(self.region == REGION_KEYS.index("OL"), 0.35, 1.0)
        k = min(n, n_sample)
        pick = rng.choice(n, size=k, replace=False, p=w / w.sum())
        if must is not None and len(must):
            pick = np.union1d(pick, must)
        self.sample = np.sort(pick)
        self.counts = np.bincount(self.region, minlength=len(REGIONS))
        # normaliza para caixa −1..1 (x: esq→dir, y: dorsal→ventral, z: ant→post)
        c = np.nanmedian(self.xyz, axis=0)
        s = float(np.nanmax(np.abs(self.xyz - c))) or 1.0
        self.center, self.scale = c, s

    def norm(self, idx) -> np.ndarray:
        return (self.xyz[idx] - self.center) / self.scale

    def describe(self, groups: dict[str, np.ndarray] | None = None) -> dict:
        p = self.norm(self.sample)
        regions = []
        for i, (key, name, color, nps, what) in enumerate(REGIONS):
            m = self.region == i
            cen = self.norm(np.flatnonzero(m)).mean(axis=0).round(3).tolist() if m.any() else [0, 0, 0]
            # rótulo: regiões pareadas usam o centro de UM lado (senão caem todas no meio)
            one = m & (self.side == 1)
            label = self.norm(np.flatnonzero(one)).mean(axis=0).round(3).tolist() if one.sum() > 50 else cen
            regions.append({"key": key, "name": name, "color": color, "neuropils": nps, "what": what,
                            "count": int(self.counts[i]), "center": cen, "label": label})
        out = {"n_total": int(len(self.region)), "n_sample": int(len(self.sample)), "regions": regions,
               "x": np.round(p[:, 0], 3).tolist(), "y": np.round(p[:, 1], 3).tolist(),
               "z": np.round(p[:, 2], 3).tolist(), "r": self.region[self.sample].tolist()}
        if groups:
            out["groups"] = {g: {"center": self.norm(ix).mean(axis=0).round(3).tolist(), "n": int(len(ix))}
                             for g, ix in groups.items() if len(ix)}
        return out

    def region_rates(self, rates: np.ndarray) -> list[float]:
        s = np.bincount(self.region, weights=rates, minlength=len(REGIONS))
        return (s / np.maximum(self.counts, 1)).round(3).tolist()

    def sample_activity(self, rates: np.ndarray) -> bytes:
        """Atividade dos neurônios amostrados → 0..255 (log), 1 byte cada."""
        r = rates[self.sample]
        v = np.clip(np.log1p(r) / np.log1p(200.0), 0, 1) * 255
        return v.astype(np.uint8).tobytes()
