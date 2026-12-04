# Motor ao vivo com cérebro falso (rápido): fila → ação → frames → comando; reflexos gravados; jobs.
import time

import numpy as np
import pytest

from flyvtuber import config
from flyvtuber.brain.lif import SimResult
from flyvtuber.live import reflexes as R
from flyvtuber.live.engine import Engine, record
from flyvtuber.live.queue import ActionQueue
from flyvtuber.live.session import Session


class FakeSim:
    def reset(self, seed=None):
        pass


class FakeBrain:
    """'sugar' ativo → MN9 (feed) a 80 Hz; nada → repouso."""
    groups = {"pn_glomeruli": {"glomeruli": {}}}

    def __init__(self):
        self.calls = []
        self.sim = FakeSim()

    def idx(self, name):
        return np.array([0])

    def run(self, ms, items):
        self.calls.append(items)
        return SimResult(counts=np.zeros(10, dtype=int), duration_ms=ms)

    def group_rates(self, res):
        return {"feed": 80.0 if self.calls[-1] else 0.0}


class FakeTrainer:
    def __init__(self, brain):
        from flyvtuber.brain.stimuli import StimulusEncoder
        self.brain, self.enc = brain, StimulusEncoder(brain)
        self.memory, self.trained, self._naive, self.saved = {}, set(), {}, 0

    def train(self, event, target, n_trials=5, us_hz=150.0, on_trial=None, stop=None):
        for i in range(n_trials):
            on_trial and on_trial({"trial": i, "valence": 0.3 * (i + 1)})
        self.memory[event] = {"target": target, "valence": 0.9, "trials": n_trials}
        self.trained.add(event)
        return []

    def extinguish(self, event, n_trials=5, on_trial=None, stop=None):
        return []

    def evaluate(self, expected, n_tests=3):
        return {"accuracy": 1.0}

    def forget(self, ev):
        self.memory.pop(ev, None)
        self.trained.discard(ev)

    def forget_all(self):
        self.memory, self.trained = {}, set()

    def copy_from(self, other):
        self.memory, self.trained = dict(other.memory), set(other.trained)

    def save_state(self, d=None):
        self.saved += 1


def make(bg=True, **live):
    cfg = config._merge(config.DEFAULTS, {"live": {"cooldown_user_s": 0, **live}})
    b = FakeBrain()
    tr = FakeTrainer(b)
    bgt = FakeTrainer(FakeBrain()) if bg else None
    q = ActionQueue(cfg)
    sent = []
    e = Engine(b, tr, bg_trainer=bgt, queue=q, sink=sent.append, session=Session(), cfg=cfg, block_ms=100)
    return e, q, sent


def test_acao_vira_comportamento_e_termina():
    e, q, sent = make()
    q.offer({"kind": "stimulus", "name": "sugar", "level": 1.0, "ms": 300}, "ana", "chat")
    emos = [e.step()["emotion"] for _ in range(12)]
    assert emos[:3] == ["happy"] * 3 and emos[-1] == "neutral"
    assert e.current is None and q.snapshot()["done"][0]["user"] == "ana"
    assert len(sent) == 12 and e.activity()["history"][-1]["b"] == "idle"
    assert e.session.summary()["actions"] == 1


def test_estado_para_painel():
    e, q, _ = make()
    q.offer({"kind": "stimulus", "name": "sugar", "level": 1.0, "ms": 500}, "ana", "chat")
    e.step()
    a = e.activity()
    assert a["behavior"] == "feed" and a["feeling"] == "comendo, feliz"
    assert a["current"]["user"] == "ana" and a["current"]["replay"] is False
    e.say("olá", 5)
    assert e.activity()["caption"] == "olá"


def test_reflexo_gravado_toca_sem_lif(tmp_path):
    e, q, _ = make()
    e.store = R.ReflexStore(tmp_path, n_sample=0)
    rec = record(FakeBrain(), e.enc, None, {}, {"kind": "stimulus", "name": "sugar"}, stim_ms=500, tail_ms=200)
    assert rec.stim_frames == 5 and len(rec.frames) == 7
    e.store.put(R.key_for("stimulus", "sugar", 1.0), rec)
    e.store._mem.clear()                                         # força ler do disco
    q.offer({"kind": "stimulus", "name": "sugar", "level": 1.1, "ms": 900}, "x", "panel")
    calls0 = len(e.brain.calls)
    beh = [None]
    for _ in range(11):
        e.step()
        beh.append(e.last["behavior"])
    assert len(e.brain.calls) == calls0                          # nenhuma conta do LIF
    assert e.last["replay"] and beh.count("feed") == 9           # estímulo esticado p/ 900 ms
    e.cfg["live"]["reflexes"] = False                            # desligado → LIF ao vivo
    q.offer({"kind": "stimulus", "name": "sugar", "level": 1.0, "ms": 200}, "x", "panel")
    e.step()
    assert not e.last["replay"] and len(e.brain.calls) == calls0 + 1


def test_playback_indices():
    rec = R.Recording(frames=[{}] * 7, samples=np.zeros((7, 0), np.uint8), regions=np.zeros((7, 0)), stim_frames=5)
    assert rec.playback(300, 100) == [0, 1, 2, 5, 6]
    assert rec.playback(800, 100) == [0, 1, 2, 3, 4, 2, 3, 4, 5, 6]
    assert R.level_bucket(1.2) == 1.0 and R.level_bucket(1.4) == 1.5
    assert R.key_for("event", "!Pizza") == "event:!pizza"


def test_store_rejeita_gravacao_de_outra_versao(tmp_path):
    s = R.ReflexStore(tmp_path, n_sample=3)
    rec = R.Recording(frames=[{"behavior": "feed"}], samples=np.ones((1, 3), np.uint8), regions=np.ones((1, 2)), stim_frames=1)
    s.put("stim:sugar@1.0", rec)
    assert R.ReflexStore(tmp_path, n_sample=3).get("stim:sugar@1.0").frame(0)["sample_bytes"] == b"\x01\x01\x01"
    assert R.ReflexStore(tmp_path, n_sample=4).get("stim:sugar@1.0") is None    # atlas mudou
    s.drop("stim:sugar@1.0")
    assert not s.has("stim:sugar@1.0")


def _wait(e):
    for _ in range(200):
        if not e.job.get("running"):
            return e.job
        time.sleep(0.01)
    raise AssertionError("job não terminou")


def test_treino_na_copia_nao_trava_e_passa_memoria():
    e, q, _ = make()
    r = q.offer({"kind": "train", "name": "!pizza", "target": "attracted", "trials": 3, "present_after": True},
                "chat", "demo")
    assert r["ok"]
    e.step()                                                      # despacha o treino
    j = _wait(e)
    assert j["error"] is None and len(j["curve"]) == 3
    assert "!pizza" in e.trainer.trained and e.bg_trainer.saved == 1
    assert any(it["action"]["kind"] == "event" for it in q.items)   # apresenta depois
    with pytest.raises(RuntimeError):
        e.job["running"] = True
        e.start_job("train", name="!x", target="attracted")
    e.job["running"] = False
    e.forget("!pizza")
    assert "!pizza" not in e.trainer.trained and "!pizza" not in e.bg_trainer.trained


def test_sem_copia_usa_o_trainer_ao_vivo():
    e, q, _ = make(bg=False)
    e.start_job("train", name="!bolo", target="averse", trials=2)
    assert _wait(e)["error"] is None and "!bolo" in e.trainer.trained and e.trainer.saved == 1
