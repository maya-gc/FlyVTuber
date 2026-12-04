"""Registro da live: quem fez o quê, o que a mosca aprendeu e quanto tempo passou em cada comportamento.

No fim (ou pelo botão do painel) vira um resumo em logs/sessoes/<data>.md — pronto para post ou corte.
"""
from __future__ import annotations

import time
from collections import Counter
from pathlib import Path

from .. import LOGS
from .engine import FEELING

DIR = LOGS / "sessoes"


class Session:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.started = clock()
        self.by_user: Counter = Counter()
        self.by_action: Counter = Counter()
        self.behavior_ms: Counter = Counter()
        self.learned: list[dict] = []
        self.events: list[dict] = []
        self.peak = {"activity": 0.0, "behavior": None, "at": None}
        self.replays = 0
        self._block_ms = 100.0

    def action(self, item: dict, replay: bool = False) -> None:
        if item["source"] in ("panel", "auto"):
            who = None
        else:
            who = item["user"]
        if who:
            self.by_user[who] += 1
        self.by_action[item["label"]] += 1
        self.replays += int(replay)
        self.events.append({"t": self.clock(), "user": item["user"], "label": item["label"], "source": item["source"]})
        del self.events[:-500]

    def learned_event(self, event: str, target: str | None, valence: float | None, by: str | None) -> None:
        self.learned.append({"event": event, "target": target, "valence": valence, "by": by, "t": self.clock()})

    def observe(self, frame: dict) -> None:
        self.behavior_ms[frame["behavior"]] += self._block_ms
        a = float(frame.get("activity") or 0.0)
        if a > self.peak["activity"]:
            self.peak = {"activity": a, "behavior": frame["behavior"], "at": self.clock()}

    def summary(self) -> dict:
        dur = self.clock() - self.started
        total = sum(self.behavior_ms.values()) or 1.0
        return {
            "duration_s": round(dur),
            "actions": sum(self.by_action.values()),
            "top_users": self.by_user.most_common(5),
            "top_actions": self.by_action.most_common(5),
            "learned": self.learned,
            "behavior_share": {b: round(ms / total, 3) for b, ms in self.behavior_ms.most_common()},
            "peak": self.peak,
            "replays": self.replays,
        }

    def markdown(self) -> str:
        s = self.summary()
        t0 = time.strftime("%d/%m/%Y %H:%M", time.localtime(self.started))
        lines = [f"# Live da mosca — {t0}", "",
                 f"Duração: {s['duration_s'] // 60} min · {s['actions']} interações · "
                 f"{s['replays']} reações com reflexo gravado", ""]
        if s["top_users"]:
            lines += ["## Quem mais interagiu", ""] + [f"- @{u}: {n}" for u, n in s["top_users"]] + [""]
        if s["top_actions"]:
            lines += ["## O que mais fizeram", ""] + [f"- {a}: {n}×" for a, n in s["top_actions"]] + [""]
        if s["learned"]:
            lines += ["## O que ela aprendeu", ""]
            for x in s["learned"]:
                verb = "gostar de" if x["target"] == "attracted" else "odiar"
                v = "" if x["valence"] is None else f" (valência {x['valence']:+.2f})"
                by = f", ensinado por @{x['by']}" if x.get("by") else ""
                lines.append(f"- {verb} {x['event']}{v}{by}")
            lines.append("")
        if s["behavior_share"]:
            lines += ["## Como ela passou a live", ""]
            for b, frac in list(s["behavior_share"].items())[:6]:
                lines.append(f"- {FEELING.get(b, b)}: {frac * 100:.0f}%")
            lines.append("")
        lines.append("Simulação do conectoma FlyWire 783 (CC BY 4.0) com o modelo LIF de Shiu et al. 2024.")
        return "\n".join(lines) + "\n"

    def save(self, directory: Path = DIR) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        p = directory / time.strftime("%Y-%m-%d_%H%M.md", time.localtime(self.started))
        p.write_text(self.markdown(), encoding="utf-8")
        return p
