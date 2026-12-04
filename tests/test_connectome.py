# Conectoma FlyWire 783 (precisa dos dados).
import time

import numpy as np
import pytest

from flyvtuber.brain import connectome as C
from conftest import needs_data

pytestmark = [needs_data, pytest.mark.data]


def test_tamanho_e_sinais(conn):
    assert 130_000 < conn.n < 140_000          # 134 181 neurônios c/ sinapse no 783
    assert conn.W.nnz > 2_000_000
    assert (conn.W.data < 0).any() and (conn.W.data > 0).any()
    assert np.all(conn.W.data != 0)


def test_cache_rapido(conn):
    t = time.perf_counter()
    c2 = C.load()
    assert time.perf_counter() - t < 5.0
    assert c2.n == conn.n


def test_index_of_ignora_ausentes(conn):
    idx = conn.index_of([int(conn.root_ids[0]), 1])
    assert list(idx) == [0]
