# Mecânica do LIF numa rede sintética (rápido, sem dados).
import numpy as np

from flyvtuber.brain.lif import DEFAULT_PARAMS, LIFBrain


def test_sem_estimulo_silencio(tiny_W):
    r = LIFBrain(tiny_W).run(200)
    assert r.counts.sum() == 0


def test_excitacao_propaga(tiny_W):
    r = LIFBrain(tiny_W, seed=1).run(500, stim=np.array([0]))
    assert r.rates[0] > 100          # Poisson 150 Hz força disparo
    assert r.rates[1] > 10           # 40 sinapses × 0.275 mV > limiar
    assert r.counts[2] == 0


def test_inibicao_bloqueia(tiny_W):
    b = LIFBrain(tiny_W, seed=1)
    so_exc = b.run(500, stim=np.array([0])).counts[1]
    b.reset()
    com_inib = b.run(500, stim=[(np.array([0]), 150.0), (np.array([2]), 150.0)]).counts[1]
    assert com_inib < so_exc


def test_deterministico_por_seed(tiny_W):
    a = LIFBrain(tiny_W, seed=7).run(300, stim=np.array([0])).counts
    b = LIFBrain(tiny_W, seed=7).run(300, stim=np.array([0])).counts
    assert np.array_equal(a, b)


def test_refratario_limita_taxa(tiny_W):
    r = LIFBrain(tiny_W, seed=0).run(500, stim=np.array([0]), rate_hz=1000)
    max_hz = 1000.0 / (DEFAULT_PARAMS["t_rfc"] + DEFAULT_PARAMS["t_dly"] * 0)
    assert r.rates[1] <= max_hz


def test_blocos_continuos_equivalem(tiny_W):
    a = LIFBrain(tiny_W, seed=3)
    inteiro = a.run(400, stim=np.array([0])).counts
    b = LIFBrain(tiny_W, seed=3)
    partes = b.run(200, stim=np.array([0])).counts + b.run(200, stim=np.array([0])).counts
    assert np.array_equal(inteiro, partes)
