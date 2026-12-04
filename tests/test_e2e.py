# Ponta a ponta com o conectoma real: App montado → fila → LIF → comando do avatar; treino na cópia.
import time

import pytest

from conftest import needs_data

pytestmark = [needs_data, pytest.mark.data, pytest.mark.slow]


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    from flyvtuber import config
    from flyvtuber.app import App
    cfg = config._merge(config.DEFAULTS, {"live": {"reflexes": False, "cooldown_user_s": 0}})
    a = App(cfg=cfg, say=lambda s: None, warudo=False).build()
    d = tmp_path_factory.mktemp("memoria")
    a.engine.trainer.memory_dir = a.engine.bg_trainer.memory_dir = d
    a.engine.trainer.forget_all()
    a.engine.bg_trainer.forget_all()
    return a


def run(app, action, n):
    app.queue.offer(action, "teste", "panel")
    return [app.engine.step() for _ in range(n)]


def test_acucar_vira_feliz(app):
    cmds = run(app, {"kind": "stimulus", "name": "sugar", "level": 1.0, "ms": 500}, 6)
    assert any(c["emotion"] == "happy" and c["gesture"] == "nod" for c in cmds)
    assert app.state()["regions"] and app.state()["sample"]


def test_ameaca_esquerda_foge_para_a_direita(app):
    cmds = run(app, {"kind": "stimulus", "name": "looming_l", "level": 1.0, "ms": 500}, 6)
    fuga = [c for c in cmds if c["emotion"] == "surprised"]
    assert fuga and fuga[0]["wing_beat_intensity"] == 1.0 and fuga[0]["steer_direction"] >= 3


def test_treino_na_copia_e_evento_vira_atracao(app):
    e = app.engine
    e.start_job("train", name="!pizza", target="attracted", trials=5)
    t0 = time.time()
    while e.job["running"] and time.time() - t0 < 600:
        e.step()                                           # o avatar segue vivo durante o treino
    assert e.job["error"] is None and "!pizza" in e.trainer.trained
    cmds = run(app, {"kind": "event", "name": "!pizza", "ms": 300}, 4)
    assert any(c["emotion"] == "happy" and c["gesture"] == "wave" for c in cmds)
