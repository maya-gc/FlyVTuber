# Comportamento → comando do avatar válido (rápido).
import pytest

from flyvtuber.brain.behavior import BEHAVIORS, Behavior
from flyvtuber.brain.command import TABLE, steer_index, to_command

EMOTIONS = {"neutral", "happy", "sad", "confused", "excited", "thinking", "surprised", "confident"}
GESTURES = {"none", "point", "wave", "celebrate", "shrug", "nod", "shake_head",
            "look_left", "look_right", "idle_breathing"}


@pytest.mark.parametrize("nome", BEHAVIORS)
def test_campos_no_contrato(nome):
    cmd = to_command(Behavior(nome, 0.8, 0.7, 0.0), activity=0.5)
    assert cmd["emotion"] in EMOTIONS and cmd["gesture"] in GESTURES
    for k in ("energy", "wing_beat_intensity", "activity", "confidence"):
        assert 0.0 <= cmd[k] <= 1.0
    assert 0 <= cmd["steer_direction"] <= 4


def test_tabela_cobre_todos():
    assert set(BEHAVIORS) == set(TABLE)


def test_mapeamentos_spec():
    assert TABLE["feed"] == ("happy", "nod")
    assert TABLE["escape"] == ("surprised", "shake_head")
    assert to_command(Behavior("escape", 1, 1, 0))["wing_beat_intensity"] == 1.0
    assert to_command(Behavior("turn_l", 1, 1, 0))["steer_direction"] <= 1
    assert to_command(Behavior("turn_r", 1, 1, 0))["steer_direction"] >= 3


def test_steer_index():
    assert [steer_index(s) for s in (-1, -0.5, 0, 0.5, 1)] == [0, 1, 2, 3, 4]


def _cmd(b, steer=0.0):
    c = to_command(Behavior(b, 1, 1, steer))
    return c


def test_suavizador_ignora_piscadas_e_segura_o_gesto():
    from flyvtuber.brain.command import CommandSmoother
    sm = CommandSmoother()
    seq = ["feed"] * 3 + ["turn_r"] + ["feed"] * 3 + ["idle"] * 2 + ["feed"] * 2
    shown = [sm(_cmd(b))["gesture"] for b in seq]
    assert set(shown) == {"nod"}                       # 1 bloco de virada e 2 de repouso não aparecem


def test_suavizador_fuga_entra_na_hora_e_direcao_e_continua():
    from flyvtuber.brain.command import CommandSmoother
    sm = CommandSmoother()
    for _ in range(3):
        sm(_cmd("feed"))
    out = sm(_cmd("escape", 1.0))
    assert out["gesture"] == "shake_head"               # reflexo de fuga não espera
    steers = [sm(_cmd("escape", 1.0))["steer"] for _ in range(6)]
    assert all(b >= a for a, b in zip(steers, steers[1:])) and 0.5 < steers[-1] <= 1.0
    flip = [sm(_cmd("feed", s))["steer"] for s in (-1, 1, -1, 1, -1, 1)]
    assert max(abs(b - a) for a, b in zip(flip, flip[1:])) < 0.7  # ruído esq/dir não vira chicote


def test_virada_de_um_spike_nao_vira_direcao():
    from flyvtuber.brain.behavior import decode
    assert abs(decode({"feed": 60, "turn_l": 5}).steer) <= 0.25
