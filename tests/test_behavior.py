# Decoder DN → comportamento (rápido, sintético).
import pytest

from flyvtuber.brain.behavior import THRESHOLD, decode

CASOS = [
    ({}, "idle"),
    ({"feed": 0.05}, "idle"),
    ({"feed": 80}, "feed"),
    ({"escape": 50, "turn_r": 40, "feed": 80}, "escape"),
    ({"groom": 80}, "groom"),
    ({"turn_l": 30}, "turn_l"),
    ({"turn_r": 30}, "turn_r"),
    ({"walk": 40}, "walk"),
    ({"fly": 40}, "fly"),
    ({"orient": 150}, "orient"),
    ({"bitter": 150}, "reject"),
]


@pytest.mark.parametrize("rates,esperado", CASOS)
def test_tabela(rates, esperado):
    assert decode(rates).name == esperado


def test_valencia_aprendida():
    assert decode({}, valence=0.9).name == "attracted"
    assert decode({}, valence=-0.9).name == "averse"
    assert decode({}, valence=0.1).name == "idle"


def test_fuga_tem_direcao():
    b = decode({"escape": 60, "turn_r": 40, "turn_l": 0})
    assert b.steer > 0.9


def test_limiar_e_confianca():
    b = decode({"feed": 60})
    assert 0 <= b.confidence <= 1 and 0 <= b.intensity <= 1
    assert THRESHOLD > 0
