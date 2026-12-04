# Eventos → padrões sensoriais.
import pytest

from flyvtuber.brain.stimuli import event_glomeruli, overlap
from conftest import needs_data

GLOM = [f"G{i}" for i in range(50)]


def test_hash_estavel():
    assert event_glomeruli("!pizza", GLOM) == event_glomeruli("  !PIZZA ", GLOM)
    assert event_glomeruli("!pizza", GLOM) != event_glomeruli("!aranha", GLOM)


@needs_data
@pytest.mark.data
def test_codigos_kc_distintos(brain):
    from flyvtuber.brain.stimuli import StimulusEncoder
    enc = StimulusEncoder(brain)
    evs = ["!pizza", "!aranha", "!oi", "!dança", "!sub"]
    codes = {e: enc.event_code(e) for e in evs}
    assert all(len(c) > 100 for c in codes.values())
    assert all(overlap(codes[a], codes[b]) < 0.2 for a in evs for b in evs if a < b)
    assert (codes["!pizza"] == enc.event_code("!pizza")).all()


@needs_data
@pytest.mark.data
def test_estimulo_desconhecido(brain):
    from flyvtuber.brain.stimuli import StimulusEncoder
    with pytest.raises(KeyError):
        StimulusEncoder(brain).encode(named=["laser"])
