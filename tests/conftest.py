# tests/conftest.py — fixtures: conectoma real (se os dados FlyWire existirem) e rede sintética.
import sys
from pathlib import Path

import numpy as np
import pytest
import scipy.sparse as sp

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from flyvtuber.brain import connectome as C  # noqa: E402


def _has_data() -> bool:
    try:
        C.find_table("connections")
        return True
    except FileNotFoundError:
        return False


HAS_DATA = _has_data()
needs_data = pytest.mark.skipif(not HAS_DATA, reason="dados FlyWire ausentes (defina FLYWIRE_DIR)")


@pytest.fixture(scope="session")
def conn():
    if not HAS_DATA:
        pytest.skip("dados FlyWire ausentes")
    return C.load()


@pytest.fixture(scope="session")
def groups(conn):
    from flyvtuber.brain import neurons as N
    return N.load_groups(conn)


@pytest.fixture()
def brain(conn, groups):
    from flyvtuber.brain.brain import FlyBrain
    return FlyBrain(conn, groups, seed=0)


@pytest.fixture()
def tiny_W():
    """3 neurônios: 0 → 1 excitatório forte (40 sinapses), 2 → 1 inibitório (−80)."""
    rows, cols, vals = [1, 1], [0, 2], [40.0, -80.0]
    return sp.csc_matrix((vals, (rows, cols)), shape=(3, 3), dtype=np.float32)
