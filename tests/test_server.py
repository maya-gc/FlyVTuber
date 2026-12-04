# Servidor HTTP (stdlib): painel, overlay e API com um App montado sobre o cérebro falso.
import json
import urllib.error
import urllib.request

import pytest

from flyvtuber import config
from flyvtuber.app import App
from flyvtuber.live.demo import Demo
from flyvtuber.live.queue import ActionQueue
from flyvtuber.live.session import Session
from flyvtuber.web.server import serve
from test_engine import FakeBrain, FakeTrainer
from flyvtuber.live.engine import Engine


@pytest.fixture()
def srv(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PATH", tmp_path / "config.json")
    cfg = config._merge(config.DEFAULTS, {"live": {"cooldown_user_s": 0}})
    app = App(cfg=cfg, warudo=False)
    b = FakeBrain()
    app.queue = ActionQueue(cfg)
    app.session = Session()
    app.engine = Engine(b, FakeTrainer(b), bg_trainer=FakeTrainer(FakeBrain()), queue=app.queue,
                        session=app.session, cfg=cfg)
    app.store = None
    app.demo = Demo(app.engine, app.queue)
    app.atlas_json = lambda: {"x": [], "regions": []}
    monkeypatch.setattr(config, "save", lambda c, path=None: None)
    httpd = serve(app, 0)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    yield app, base
    httpd.shutdown()


def call(base, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_paginas(srv):
    _, base = srv
    for p, txt in (("/", "FlyVTuber · Painel"), ("/overlay", "FlyVTuber · Overlay")):
        with urllib.request.urlopen(base + p) as r:
            assert r.status == 200 and txt in r.read().decode()
    assert call(base, "/nada")[0] == 404


def test_estimulo_evento_e_estado(srv):
    app, base = srv
    assert call(base, "/api/stimulus", {"name": "sugar", "level": 1.2})[1]["ok"]
    assert call(base, "/api/stimulus", {"name": "laser"})[0] == 422
    assert call(base, "/api/stimulus", {"name": "sugar", "level": 9})[0] == 422
    assert call(base, "/api/event", {"name": "Pizza"})[1]["ok"]
    assert call(base, "/api/event", {"name": "!a b c"})[0] == 422
    app.engine.step()
    st = call(base, "/api/state")[1]
    assert st["behavior"] == "feed" and st["current"]["source"] == "panel"
    assert st["queue"]["waiting"][0]["label"] == "mostrou !pizza"
    assert st["warudo"]["connected"] is False and st["demo"]["running"] is False


def test_chat_get_streamerbot_e_post(srv):
    app, base = srv
    s, r = call(base, "/api/chat?user=ana&type=reward&name=Dar%20a%C3%A7%C3%BAcar")
    assert s == 200 and r["ok"]
    assert call(base, "/api/chat", {"user": "leo", "type": "bits", "amount": 500})[1]["ok"]
    assert not call(base, "/api/chat", {"user": "bia", "type": "command", "text": "oi"})[1]["ok"]
    labels = [it["label"] for it in app.queue.snapshot()["waiting"]]
    assert labels[0] == "deu açúcar" and labels[1].startswith("assustou")


def test_fila_aprovar_pular_limpar(srv):
    app, base = srv
    app.cfg["live"]["approve_chat"] = True
    i = call(base, "/api/chat?user=ana&type=command&text=!carinho")[1]["id"]
    assert call(base, "/api/queue/approve", {"id": i})[1]["ok"]
    assert call(base, "/api/queue/skip", {"id": i})[1]["ok"]
    assert call(base, "/api/queue/clear", {})[1]["removed"] == 0


def test_treino_esquecer_avaliar(srv):
    app, base = srv
    assert call(base, "/api/train", {"event": "!x", "target": "dançar"})[0] == 422
    s, r = call(base, "/api/train", {"event": "pizza", "target": "attracted", "n_trials": 3})
    assert s == 200 and r["job"]["event"] == "!pizza"
    import time
    for _ in range(100):
        if not app.engine.job["running"]:
            break
        time.sleep(0.01)
    assert call(base, "/api/memory")[1]["trained"] == ["!pizza"]
    assert call(base, "/api/train/extinguish", {"event": "!nunca"})[0] == 422
    assert call(base, "/api/train/evaluate", {"n_tests": 2})[1]["ok"]
    for _ in range(100):
        if not app.engine.job["running"]:
            break
        time.sleep(0.01)
    assert call(base, "/api/train/forget", {"event": "!pizza"})[1]["trained"] == []


def test_config_demo_sessao_e_sem_warudo(srv):
    app, base = srv
    r = call(base, "/api/config", {"live": {"safe_mode": True}})[1]
    assert r["config"]["live"]["safe_mode"] is True
    assert call(base, "/api/avatar")[1]["connected"] is False
    assert call(base, "/api/avatar/preview", {"name": "Joy"})[0] == 409
    assert call(base, "/api/demo/start", {})[1]["ok"]
    assert call(base, "/api/demo/stop", {})[1]["ok"]
    s = call(base, "/api/session")[1]
    assert "markdown" in s and s["actions"] >= 0
