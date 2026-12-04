# flyvtuber/brain/connectome.py — carrega o conectoma FlyWire 783 numa matriz esparsa.
#
# W[post, pre] = sinal(nt) * soma(syn_count) dos pares pre→post (todos os neuropilos).
# Sinal por neurotransmissor (Shiu et al. 2024): GABA/GLUT inibitórios (−1);
# ACH e modulatórios (DA/SER/OCT) excitatórios (+1).
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp

from .. import CACHE, DATA

PROJECT_DATA_DIR = DATA / "flywire"
CACHE_DIR = CACHE
INHIBITORY = {"GABA", "GLUT"}
MIN_SYN = 5  # limiar padrão FlyWire p/ conexão confiável


def data_dir() -> Path:
    """FLYWIRE_DIR (opcional) > data/flywire dentro do projeto (baixado no setup)."""
    if os.environ.get("FLYWIRE_DIR"):
        return Path(os.environ["FLYWIRE_DIR"])
    return PROJECT_DATA_DIR


def find_table(name: str, base: Path | None = None) -> Path:
    """Acha `<name>` como parquet (se pyarrow existir) ou csv.gz.
    Procura em base/, base/parquet/, base/raw/."""
    base = Path(base or data_dir())
    candidates = []
    try:
        import pyarrow  # noqa: F401
        candidates += [base / "parquet" / f"{name}.csv.parquet", base / f"{name}.csv.parquet"]
    except ImportError:
        pass
    candidates += [base / "raw" / f"{name}.csv.gz", base / f"{name}.csv.gz", base / f"{name}.csv"]
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError(f"Tabela FlyWire '{name}' não achada em {base} (defina FLYWIRE_DIR)")


def read_table(name: str, base: Path | None = None, **kw) -> pd.DataFrame:
    path = find_table(name, base)
    if path.suffix == ".parquet":
        return pd.read_parquet(path, **{k: v for k, v in kw.items() if k == "columns"})
    return pd.read_csv(path, **kw)


@dataclass
class Connectome:
    root_ids: np.ndarray          # int64, índice → root_id
    W: sp.csc_matrix              # float32 [post, pre], syn_count com sinal

    @property
    def n(self) -> int:
        return len(self.root_ids)

    def index_of(self, ids) -> np.ndarray:
        """root_ids → índices (ignora ids ausentes)."""
        lut = pd.Index(self.root_ids)
        idx = lut.get_indexer(np.asarray(list(ids), dtype=np.int64))
        return idx[idx >= 0]


def build(base: Path | None = None, min_syn: int = MIN_SYN) -> Connectome:
    con = read_table(
        "connections", base,
        usecols=["pre_root_id", "post_root_id", "syn_count", "nt_type"],
        dtype={"nt_type": "category"},
    )
    # sinal por linha (pre, post, neuropilo) e soma por par → peso líquido
    sign = np.where(con.nt_type.astype(str).isin(INHIBITORY), -1, 1)
    con = con.assign(signed=sign * con.syn_count.values)
    pairs = con.groupby(["pre_root_id", "post_root_id"], observed=True).agg(
        syn=("syn_count", "sum"), signed=("signed", "sum")).reset_index()
    pairs = pairs[pairs.syn >= min_syn]
    root_ids = np.unique(np.concatenate([pairs.pre_root_id.values, pairs.post_root_id.values]))
    pre = np.searchsorted(root_ids, pairs.pre_root_id.values)
    post = np.searchsorted(root_ids, pairs.post_root_id.values)
    w = pairs.signed.values.astype(np.float32)
    W = sp.csc_matrix((w, (post, pre)), shape=(len(root_ids), len(root_ids)))
    W.eliminate_zeros()  # sinais mistos que se anulam
    return Connectome(root_ids=root_ids.astype(np.int64), W=W)


def load(base: Path | None = None, min_syn: int = MIN_SYN, cache_dir: Path | None = None) -> Connectome:
    """Carrega do cache npz; se não houver, constrói e salva."""
    cache_dir = Path(cache_dir or CACHE_DIR)
    cache = cache_dir / f"W_783_min{min_syn}.npz"
    if cache.exists():
        z = np.load(cache)
        W = sp.csc_matrix((z["data"], z["indices"], z["indptr"]), shape=tuple(z["shape"]))
        return Connectome(root_ids=z["root_ids"], W=W)
    c = build(base, min_syn)
    cache_dir.mkdir(parents=True, exist_ok=True)
    np.savez(cache, data=c.W.data, indices=c.W.indices, indptr=c.W.indptr,
             shape=np.array(c.W.shape), root_ids=c.root_ids)
    return c
