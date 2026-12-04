# Treino → valência certa acima do acaso (lento, precisa dos dados).
import pytest

from conftest import needs_data

pytestmark = [needs_data, pytest.mark.data, pytest.mark.slow]


def test_aprende_atracao_e_aversao(brain, tmp_path):
    from flyvtuber.brain.trainer import Trainer
    tr = Trainer(brain, log_path=tmp_path / "train.jsonl")
    tr.train("!pizza", "attracted", n_trials=5)
    tr.train("!aranha", "averse", n_trials=5)
    ev = tr.evaluate({"!pizza": "attracted", "!aranha": "averse", "!oi": "neutral"}, n_tests=4)
    assert ev["accuracy"] > 0.7
    assert ev["p_value"] < 0.01
    assert (tmp_path / "train.jsonl").read_text().count("\n") >= 11


def test_alvo_invalido(brain):
    from flyvtuber.brain.trainer import Trainer
    with pytest.raises(ValueError):
        Trainer(brain, log_path=None).train("!x", "dançar", 1)


def test_intensidade_extincao_esquecer_e_memoria(brain, tmp_path):
    from flyvtuber.brain.trainer import Trainer
    tr = Trainer(brain, log_path=None)
    tr.memory_dir = tmp_path / "memoria"
    curva = []
    h = tr.train("!sino", "attracted", n_trials=4, us_hz=150, on_trial=curva.append)
    assert len(curva) == 4 and h[-1]["valence"] > 0.5 and "mbon_avoid" in h[-1]
    forte = h[-1]["valence"]
    ext = tr.extinguish("!sino", n_trials=4, rate=0.4)
    assert ext[-1]["valence"] < forte - 0.3          # sem reforço a memória enfraquece
    m = tr.memory["!sino"]
    assert m["trials"] == 8 and [p["k"] for p in m["curve"]].count("extinction") == 4
    tr.save_state()
    assert (tmp_path / "memoria" / "pesos_mb.npz").exists()
    tr2 = Trainer(brain, log_path=None)
    tr2.load_state(tmp_path / "memoria")
    assert tr2.memory["!sino"]["trials"] == 8
    tr.forget("!sino")
    assert "!sino" not in tr.trained and "!sino" not in tr.memory
    assert (tr.mb.f[tr._code_mask("!sino")] == 1.0).all()      # sinapses da pista = conectoma original
    assert abs(tr.valence_of("!sino")) < forte


def test_copia_de_treino_passa_memoria(brain, conn, groups, tmp_path):
    """Treino numa segunda FlyBrain; a ao vivo recebe os pesos sem retreinar."""
    from flyvtuber.brain.brain import FlyBrain
    from flyvtuber.brain.trainer import Trainer
    bg = Trainer(FlyBrain(conn, groups, seed=1), log_path=None)
    live = Trainer(brain, log_path=None)
    bg.train("!bolo", "attracted", n_trials=3)
    assert live.valence_of("!bolo") < 0.25            # ao vivo ainda não sabe
    live.copy_from(bg)
    assert "!bolo" in live.trained and (live.mb.f == bg.mb.f).all()
    assert live.valence_of("!bolo") > 0.25
