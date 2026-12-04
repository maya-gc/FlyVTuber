"""Monta e liga tudo: cérebro ao vivo + cópia de treino, fila, chat, Brain Link, demo, sessão.

Um processo só (o "monólito"): o painel/overlay e a API saem do mesmo servidor (web/server.py).
"""
from __future__ import annotations

import logging
import sys
import threading

import numpy as np

from . import config
from .live import reflexes as R
from .live.engine import PIPELINE, Engine
from .live.queue import ActionQueue
from .live.session import Session

log = logging.getLogger("app")


def lower_priority(level: str = "below_normal", cores: list[int] | None = None) -> str:
    """O cérebro cede CPU ao OBS e ao Warudo (Windows). Devolve o que foi feito."""
    if sys.platform != "win32":
        return "prioridade: só no Windows"
    import ctypes
    k = ctypes.windll.kernel32
    h = k.GetCurrentProcess()
    cls = {"normal": 0x20, "below_normal": 0x4000, "idle": 0x40}.get(level, 0x4000)
    k.SetPriorityClass(h, cls)
    msg = f"prioridade {level}"
    if cores:
        mask = 0
        for c in cores:
            mask |= 1 << int(c)
        if mask and k.SetProcessAffinityMask(h, ctypes.c_size_t(mask)):
            msg += f", núcleos {cores}"
    return msg


class App:
    def __init__(self, cfg: dict | None = None, say=print, with_bg: bool = True, warudo: bool = True):
        self.cfg = cfg or config.load()
        self.say = say
        self.with_bg = with_bg
        self.use_warudo = warudo
        self.link = None
        self.twitch = None
        self.demo = None
        self.engine: Engine | None = None
        self.warudo_state = {"state": "desligado", "detail": ""}

    # ------------------------------------------------------------------ montar
    def build(self) -> App:
        from .brain import atlas as A
        from .brain.brain import FlyBrain
        from .brain.plasticity import MBPlasticity
        from .brain.prepare import prepare
        from .brain.trainer import Trainer
        from .avatar.brainlink import BrainLink

        conn, groups, atlas_data = prepare(say=self.say)
        brain = FlyBrain(conn, groups)
        trainer = Trainer(brain, MBPlasticity(brain))
        if trainer.load_state():
            self.say(f"memória da mosca: {sorted(trainer.trained) or 'nada aprendido ainda'}")
        bg = None
        if self.with_bg:
            bbrain = FlyBrain(conn, groups, seed=1)
            bg = Trainer(bbrain, MBPlasticity(bbrain))
            bg.load_state()
        must = np.unique(np.concatenate(
            [brain.idx(g) for _, g, _, _ in PIPELINE if g not in ("KC", "upn", "DAN_reward")]
            + [brain.idx("KC")[::8], brain.idx("upn")[::2], brain.idx("DAN_reward")[::4]]))
        self.atlas = A.Atlas(atlas_data, must=must)
        self.store = R.ReflexStore(n_sample=len(self.atlas.sample))
        self.queue = ActionQueue(self.cfg)
        self.session = Session()
        self.link = BrainLink() if self.use_warudo else None
        self.engine = Engine(brain, trainer, atlas=self.atlas, bg_trainer=bg, store=self.store,
                             queue=self.queue, sink=self.link.send if self.link else None,
                             session=self.session, cfg=self.cfg)
        from .live.demo import Demo
        self.demo = Demo(self.engine, self.queue, self.cfg["demo"].get("interval_s", 6))
        self._atlas_json = None
        return self

    # ------------------------------------------------------------------ ligar
    def start(self) -> App:
        self.say(lower_priority(self.cfg["live"].get("priority", "below_normal"), self.cfg["live"].get("cpu_cores")))
        threading.Thread(target=self.engine.run, daemon=True, name="engine").start()
        threading.Thread(target=self.engine.record_reflexes, daemon=True, name="reflexes").start()
        if self.link:
            self.link.start()
        self.set_twitch(self.cfg["chat"].get("twitch_channel", ""))
        return self

    def stop(self) -> None:
        if self.engine:
            self.engine.stop()
        if self.link:
            self.link.stop()
        if self.twitch:
            self.twitch.stop()
        if self.demo:
            self.demo.stop()
        try:
            if self.session.summary()["actions"]:
                p = self.session.save()
                self.say(f"resumo da live: {p}")
        except Exception:
            log.exception("falha ao salvar o resumo")

    def set_twitch(self, channel: str) -> None:
        from .live.chat import TwitchChat
        if self.twitch:
            self.twitch.stop()
            self.twitch = None
        if channel:
            self.twitch = TwitchChat(channel, self.chat_event).start()

    # ------------------------------------------------------------------ chat
    def chat_event(self, ev: dict) -> dict:
        from .live.chat import to_action
        action = to_action(ev, self.cfg)
        if action is None:
            return {"ok": False, "reason": "não significa nada para a mosca"}
        src = "twitch" if ev.get("platform") == "twitch" else "chat"
        return self.queue.offer(action, user=str(ev.get("user") or "chat")[:32], source=src)

    # ------------------------------------------------------------------ atlas
    def atlas_json(self) -> dict:
        if self._atlas_json is None:
            d = self.atlas.describe(self.engine.pipe)
            d["pipeline"] = [{"stage": st, "group": g, "label": lb, "ref": ref} for st, g, lb, ref in PIPELINE]
            self._atlas_json = d
        return self._atlas_json

    def state(self) -> dict:
        s = self.engine.activity()
        s["queue"] = self.queue.snapshot()
        s["live"] = self.cfg["live"]
        s["chat"] = {"twitch_channel": self.cfg["chat"].get("twitch_channel", ""),
                     "twitch_connected": bool(self.twitch and self.twitch.connected),
                     "twitch_messages": self.twitch.messages if self.twitch else 0}
        s["warudo"] = {"connected": bool(self.link and self.link.connected),
                       "character": (self.link.status or {}).get("character") if self.link else None,
                       "expression": ((self.link.last_applied or {}).get("expression") if self.link else None),
                       **self.warudo_state}
        s["demo"] = {"running": bool(self.demo and self.demo.running), "step": self.demo.step if self.demo else 0}
        return s
