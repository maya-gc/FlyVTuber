# Condicionamento no corpo cogumelo (lento, precisa dos dados).
import pytest

from conftest import needs_data

pytestmark = [needs_data, pytest.mark.data, pytest.mark.slow]


def test_so_kc_mbon_plastico(brain):
    from flyvtuber.brain.plasticity import MBPlasticity
    mb = MBPlasticity(brain)
    pre = brain.conn.root_ids[mb.pre]
    assert set(pre) <= set(brain.groups["KC"]["root_ids"])
    assert mb.pos.size > 10_000


def test_cs_mais_recompensa_deprime_evitacao(brain, tmp_path):
    from flyvtuber.brain.plasticity import MBPlasticity
    from flyvtuber.brain.trainer import Trainer
    tr = Trainer(brain, MBPlasticity(brain), log_path=None)
    av_mais0 = tr.naive("!pizza")["MBON_avoid"]
    av_menos0 = tr.naive("!oi")["MBON_avoid"]
    tr.train("!pizza", "attracted", n_trials=4)
    assert tr.probe("!pizza", seed=12345)["MBON_avoid"] < 0.8 * av_mais0
    assert abs(tr.probe("!oi", seed=12345)["MBON_avoid"] - av_menos0) < 0.1 * av_menos0
    # persistência
    p = tmp_path / "mb.npz"
    tr.mb.save(p)
    mb2 = MBPlasticity(brain)
    assert mb2.load(p) and (mb2.f == tr.mb.f).all()
