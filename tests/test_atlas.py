# Atlas do painel: posições + regiões por neurônio.
import numpy as np
import pytest

from flyvtuber.brain import atlas as A
from conftest import needs_data


def _fake(n=600):
    rng = np.random.default_rng(1)
    return {"xyz": rng.normal(500, 100, (n, 3)).astype(np.float32),
            "region": (np.arange(n) % len(A.REGIONS)).astype(np.int8),
            "side": np.where(np.arange(n) % 2, 1, -1).astype(np.int8)}


def test_neuropilo_para_regiao():
    assert A.REGIONS[A.neuropil_region("MB_CA_L")][0] == "MB"
    assert A.REGIONS[A.neuropil_region("ME_R")][0] == "OL"
    assert A.REGIONS[A.neuropil_region("GNG")][0] == "GNG"
    assert A.REGIONS[A.neuropil_region("XYZ")][0] == "INP"     # desconhecido → inferiores


def test_atlas_descreve_e_agrega():
    at = A.Atlas(_fake(), n_sample=200, must=np.array([599]))
    d = at.describe({"feed": np.array([3, 4])})
    assert d["n_total"] == 600 and 599 in at.sample and len(d["x"]) == d["n_sample"]
    assert len(d["regions"]) == len(A.REGIONS) and "label" in d["regions"][0]
    assert max(abs(v) for v in d["x"]) <= 1.0 and d["groups"]["feed"]["n"] == 2
    rates = np.zeros(600); rates[at.region == 3] = 150.0
    rr = at.region_rates(rates)
    assert rr[3] == pytest.approx(150.0) and rr[0] == 0
    b = at.sample_activity(rates)
    assert len(b) == len(at.sample) and max(b) > 200 and min(b) == 0


@needs_data
@pytest.mark.data
def test_atlas_real(conn, tmp_path):
    a = A.load(conn, path=tmp_path / "atlas.npz")
    assert a["xyz"].shape == (conn.n, 3) and not np.isnan(a["xyz"]).any()
    counts = np.bincount(a["region"], minlength=len(A.REGIONS))
    assert counts[A.REGION_KEYS.index("OL")] > 50000 and counts[A.REGION_KEYS.index("MB")] > 2000
    assert (tmp_path / "atlas.npz").exists()
