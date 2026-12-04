# Live: fila (regras do chat), tradução do chat, IRC da Twitch, sessão, config, presets.
import json

import pytest

from flyvtuber import config
from flyvtuber.live import chat, presets
from flyvtuber.live.queue import ActionQueue
from flyvtuber.live.session import Session


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def cfg(**live):
    c = config._merge(config.DEFAULTS, {})
    c["live"].update(live)
    return c


SUGAR = {"kind": "stimulus", "name": "sugar", "level": 1.0, "ms": 2000}
LOOM = {"kind": "stimulus", "name": "looming_l", "level": 1.0, "ms": 2000}


def test_fila_cooldown_por_pessoa_e_limite_por_minuto():
    clk = Clock()
    q = ActionQueue(cfg(cooldown_user_s=20, max_per_min=3), clock=clk)
    assert q.offer(SUGAR, "ana", "chat")["ok"]
    r = q.offer(SUGAR, "ANA", "chat")
    assert not r["ok"] and "espere" in r["reason"]           # sem distinção de maiúsculas
    assert q.offer(SUGAR, "leo", "chat")["ok"] and q.offer(SUGAR, "bia", "chat")["ok"]
    assert not q.offer(SUGAR, "caio", "chat")["ok"]          # 3 por minuto
    clk.t += 61
    assert q.offer(SUGAR, "caio", "chat")["ok"]
    assert q.offer(SUGAR, "x", "panel")["ok"]                # painel ignora regras


def test_painel_fura_fila_e_ordem():
    q = ActionQueue(cfg(cooldown_user_s=0), clock=Clock())
    q.offer(SUGAR, "ana", "chat")
    q.offer(LOOM, "eu", "panel")
    q.offer(SUGAR, "demo", "demo")
    assert [q.next()["source"] for _ in range(3)] == ["panel", "demo", "chat"]
    assert q.next() is None and q.idle()


def test_modo_seguro_pausa_e_aprovacao():
    q = ActionQueue(cfg(safe_mode=True, cooldown_user_s=0), clock=Clock())
    assert not q.offer(LOOM, "ana", "chat")["ok"]
    assert q.offer(SUGAR, "ana", "chat")["ok"]
    q.cfg["live"]["paused"] = True
    assert q.offer(SUGAR, "leo", "chat")["reason"] == "interações pausadas"
    q.cfg["live"].update(paused=False, approve_chat=True)
    r = q.offer(SUGAR, "bia", "chat")
    assert r["status"] == "approval"
    q.next()                                                  # tira o açúcar da ana
    assert q.next() is None                                   # o da bia espera aprovação
    assert q.approve(r["id"]) and q.next()["user"] == "bia"


def test_treino_do_chat_pede_aprovacao_e_espera_job():
    q = ActionQueue(cfg(cooldown_user_s=0), clock=Clock())
    r = q.offer({"kind": "train", "name": "!x", "target": "attracted"}, "ana", "chat")
    assert r["status"] == "approval" and q.approve(r["id"])
    assert q.next(skip_train=True) is None and q.next()["action"]["kind"] == "train"


def test_skip_clear_e_snapshot():
    q = ActionQueue(cfg(cooldown_user_s=0), clock=Clock())
    a = q.offer(SUGAR, "ana", "chat")["id"]
    q.offer(SUGAR, "leo", "chat")
    assert q.skip(a) and not q.skip(999)
    it = q.next()
    q.mark_running(it)
    assert q.snapshot()["running"]["user"] == "leo"
    q.mark_done(it)
    assert q.snapshot()["done"][0]["label"] == "deu açúcar" and q.clear() == 0


@pytest.mark.parametrize("ev, want", [
    ({"type": "reward", "name": "Dar Açúcar"}, ("stimulus", "sugar")),
    ({"type": "reward", "name": "Carinho"}, ("stimulus", "touch")),
    ({"type": "reward", "name": "nada a ver"}, None),
    ({"type": "command", "text": "!limao agora"}, ("stimulus", "bitter")),
    ({"type": "command", "text": "!Pizza"}, ("event", "!pizza")),
    ({"type": "command", "text": "oi tudo bem"}, None),
    ({"type": "command", "text": "!ab"}, None),                          # curto demais
    ({"type": "command", "text": "!caralho"}, None),                     # bloqueado
    ({"type": "bits", "amount": 10}, None),
    ({"type": "poll", "name": "brocolis", "choice": "Odiar"}, ("train", "!brocolis")),
    ({"type": "poll", "name": "brocolis", "choice": "talvez"}, None),
    ({"type": "raid", "user": "x"}, ("stimulus", "sugar")),
])
def test_chat_para_acao(ev, want):
    a = chat.to_action(ev, cfg())
    assert (a and (a["kind"], a["name"])) == want if want else a is None


def test_bits_viram_susto_mais_forte_e_alternam_lado():
    c = cfg()
    a, b = chat.to_action({"type": "bits", "amount": 100}, c), chat.to_action({"type": "bits", "amount": 1000}, c)
    assert {a["name"], b["name"]} == {"looming_l", "looming_r"} and b["level"] > a["level"]
    p = chat.to_action({"type": "poll", "name": "!bolo", "choice": "gostar"}, c)
    assert p["target"] == "attracted" and p["present_after"]


def test_irc_twitch():
    msg = "@badge-info=;bits=150;display-name=Ana;id=1 :ana!ana@ana.tmi.twitch.tv PRIVMSG #canal :Cheer150 vai!"
    assert chat.parse_irc(msg) == {"type": "bits", "user": "Ana", "amount": 150, "text": "Cheer150 vai!"}
    cmd = "@display-name=Leo :leo!leo@leo.tmi.twitch.tv PRIVMSG #canal :!pizza"
    assert chat.parse_irc(cmd)["text"] == "!pizza"
    raid = "@msg-id=raid;msg-param-displayName=CanalX;msg-param-viewerCount=42 :tmi.twitch.tv USERNOTICE #canal"
    assert chat.parse_irc(raid) == {"type": "raid", "user": "CanalX", "amount": 42}
    assert chat.parse_irc(":tmi.twitch.tv 001 justinfan :Welcome") is None


def test_sessao_resumo():
    clk = Clock()
    s = Session(clock=clk)
    s.action({"source": "chat", "user": "ana", "label": "deu açúcar"})
    s.action({"source": "panel", "user": "painel", "label": "assustou pela esquerda"}, replay=True)
    for b in ["feed"] * 3 + ["idle"]:
        s.observe({"behavior": b, "activity": 0.2 if b == "feed" else 0.0})
    s.learned_event("!pizza", "attracted", 0.9, "bia")
    clk.t += 600
    sm = s.summary()
    assert sm["actions"] == 2 and sm["top_users"] == [("ana", 1)] and sm["replays"] == 1
    assert sm["behavior_share"]["feed"] == 0.75 and sm["peak"]["behavior"] == "feed"
    md = s.markdown()
    assert "gostar de !pizza" in md and "@bia" in md and "10 min" in md


def test_config_merge_e_update(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"live": {"cooldown_user_s": 5}, "lixo": 1}), encoding="utf-8")
    c = config.load(p)
    assert c["live"]["cooldown_user_s"] == 5 and c["live"]["max_per_min"] == 12
    config.update(c, {"live": {"safe_mode": True, "max_per_min": "x", "inventado": 1},
                      "chat": {"twitch_channel": "canal"}}, p)
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d["live"]["safe_mode"] is True and d["live"]["max_per_min"] == 12
    assert "inventado" not in d["live"] and d["chat"]["twitch_channel"] == "canal"


class FakeTrainer:
    def __init__(self):
        self.memory, self.trained = {"!bolo": {"target": "attracted"}}, {"!bolo"}

    def save_state(self, d=None):
        d.mkdir(parents=True, exist_ok=True)
        (d / "memoria.json").write_text(json.dumps({"memory": self.memory}))

    def forget_all(self):
        self.memory, self.trained = {}, set()

    def load_state(self, d=None):
        if d is not None:
            self.memory = json.loads((d / "memoria.json").read_text())["memory"]
        return True


def test_presets_salvar_listar_carregar(tmp_path):
    from flyvtuber.avatar.profile import CharacterProfile
    tr = FakeTrainer()
    prof = CharacterProfile.build("Maya", ["Joy"])
    presets.save("mosca gulosa", tr, prof, {"chat": {"bits_min": 7}}, directory=tmp_path)
    assert presets.list_presets(tmp_path)[0]["name"] == "mosca_gulosa"
    tr2 = FakeTrainer()
    tr2.memory = {}
    tr2.save_state = lambda d=None: None
    r = presets.load("mosca gulosa", [tr2], directory=tmp_path)
    assert r["events"] == ["!bolo"]
    with pytest.raises(FileNotFoundError):
        presets.load("nao existe", [tr2], directory=tmp_path)
    presets.delete("mosca gulosa", tmp_path)
    assert presets.list_presets(tmp_path) == []
