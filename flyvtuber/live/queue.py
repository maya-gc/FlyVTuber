"""Fila única de ações: protege a live de spam e do custo do cérebro.

Regras (state/config.json → "live"): cooldown por pessoa, limite de ações do chat por minuto,
tamanho máximo, pausa, modo seguro (sem sustos nem amargo) e aprovação manual.
Ações do painel e da demo furam a fila (vão para a frente) e ignoram as regras do chat.
"""
from __future__ import annotations

import itertools
import threading
import time
from collections import deque

CHAT_SOURCES = {"chat", "twitch", "streamerbot"}
UNSAFE = {"looming_l", "looming_r", "bitter"}

LABELS = {
    "sugar": "deu açúcar", "bitter": "jogou limão", "looming_l": "assustou pela esquerda",
    "looming_r": "assustou pela direita", "touch": "fez carinho",
}


def describe(action: dict) -> str:
    k = action["kind"]
    if k == "stimulus":
        return LABELS.get(action["name"], action["name"])
    if k == "event":
        return f"mostrou {action['name']}"
    if k == "train":
        verb = "gostar de" if action.get("target") == "attracted" else "odiar"
        return f"ensinou a {verb} {action['name']}"
    return k


class ActionQueue:
    def __init__(self, cfg: dict, clock=time.time):
        self.cfg = cfg
        self.clock = clock
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self.items: list[dict] = []            # esperando / aguardando aprovação
        self.running: dict | None = None
        self.done: deque = deque(maxlen=30)
        self._last_by_user: dict[str, float] = {}
        self._chat_times: deque = deque()
        self.rejected = 0

    @property
    def rules(self) -> dict:
        return self.cfg["live"]

    def _check(self, action: dict, user: str, source: str) -> str | None:
        r = self.rules
        if source not in CHAT_SOURCES:
            return None
        if r.get("paused"):
            return "interações pausadas"
        if r.get("safe_mode") and action["kind"] == "stimulus" and action["name"] in UNSAFE:
            return "modo seguro: sem sustos nem amargo"
        now = self.clock()
        last = self._last_by_user.get(user.lower())
        if last is not None and now - last < float(r.get("cooldown_user_s", 20)):
            return f"@{user} espere {int(float(r['cooldown_user_s']) - (now - last)) + 1} s"
        while self._chat_times and now - self._chat_times[0] > 60:
            self._chat_times.popleft()
        if len(self._chat_times) >= int(r.get("max_per_min", 12)):
            return "muitas ações neste minuto"
        if sum(1 for it in self.items if it["source"] in CHAT_SOURCES) >= int(r.get("queue_max", 20)):
            return "fila cheia"
        return None

    def offer(self, action: dict, user: str = "painel", source: str = "panel", label: str | None = None) -> dict:
        """Coloca na fila. Devolve {"ok": bool, "id"?, "reason"?, "status"?}."""
        with self._lock:
            why = self._check(action, user, source)
            if why:
                self.rejected += 1
                return {"ok": False, "reason": why}
            needs = source in CHAT_SOURCES and (self.rules.get("approve_chat")
                                                or (action["kind"] == "train" and self.rules.get("approve_training")))
            item = {"id": next(self._ids), "action": action, "user": user, "source": source,
                    "ts": self.clock(), "status": "approval" if needs else "queued",
                    "label": label or describe(action)}
            item["public"] = {k: item[k] for k in ("id", "user", "source", "label", "status")}
            if source in CHAT_SOURCES:
                self._last_by_user[user.lower()] = self.clock()
                self._chat_times.append(self.clock())
                self.items.append(item)
            else:                                  # painel / demo / auto: vai para a frente
                pos = next((i for i, it in enumerate(self.items) if it["source"] in CHAT_SOURCES), len(self.items))
                self.items.insert(pos, item)
            return {"ok": True, "id": item["id"], "status": item["status"]}

    def next(self, skip_train: bool = False) -> dict | None:
        """Próxima ação pronta (treinos esperam se já houver um rodando)."""
        with self._lock:
            for i, it in enumerate(self.items):
                if it["status"] == "queued" and not (skip_train and it["action"]["kind"] == "train"):
                    return self.items.pop(i)
            return None

    def mark_running(self, item: dict) -> None:
        item["status"] = item["public"]["status"] = "running"
        self.running = item

    def mark_done(self, item: dict) -> None:
        item["status"] = item["public"]["status"] = "done"
        if self.running is item:
            self.running = None
        self.done.appendleft(item["public"])

    def approve(self, item_id: int) -> bool:
        with self._lock:
            for it in self.items:
                if it["id"] == item_id and it["status"] == "approval":
                    it["status"] = it["public"]["status"] = "queued"
                    return True
        return False

    def skip(self, item_id: int) -> bool:
        with self._lock:
            for i, it in enumerate(self.items):
                if it["id"] == item_id:
                    self.items.pop(i)
                    return True
        return False

    def clear(self) -> int:
        with self._lock:
            n = len(self.items)
            self.items.clear()
            return n

    def snapshot(self) -> dict:
        with self._lock:
            return {"waiting": [it["public"] for it in self.items],
                    "running": self.running and self.running["public"],
                    "done": list(self.done)[:10], "rejected": self.rejected}

    def idle(self) -> bool:
        return self.running is None and not any(it["status"] == "queued" for it in self.items)
