"""Motor ao vivo: estímulo → LIF do conectoma → comportamento → comando do avatar, em tempo real.

- Um cérebro AO VIVO roda em blocos de 100 ms, nunca mais rápido que o relógio.
- Ações chegam pela fila (painel, chat, demo) e rodam uma por vez.
- Reflexos gravados (quando existem) tocam na hora; senão o LIF calcula ao vivo.
- Treino, extinção, avaliação e gravação de reflexos rodam numa SEGUNDA cópia do cérebro,
  em segundo plano: o avatar nunca trava. No fim, a memória nova passa para o cérebro ao vivo.
"""
from __future__ import annotations

import base64
import logging
import threading
import time

import numpy as np

from ..brain.behavior import REF_HZ, decode
from ..brain.brain import NAMED_STIMULI
from ..brain.command import CommandSmoother, to_command
from ..brain.plasticity import valence as mb_valence
from . import reflexes as R

log = logging.getLogger("engine")

BLOCK_MS = 100.0
ACTIVITY_REF_HZ = 0.5      # taxa média do cérebro inteiro que conta como "muito ativo"
HISTORY = 90

# Grupos mostrados no painel/overlay (sentido → aprendizado → comando), com Hz de referência
PIPELINE = [
    ("sense", "sugar", "Açúcar (GRN doce)", 150), ("sense", "bitter", "Amargo (GRN)", 150),
    ("sense", "looming_l", "Ameaça esq. (LC4/LPLC2)", 60), ("sense", "looming_r", "Ameaça dir. (LC4/LPLC2)", 60),
    ("sense", "antenna_touch", "Toque antena (JO-F)", 150), ("sense", "upn", "Cheiro (PN do lobo antenal)", 40),
    ("learn", "KC", "Kenyon (código da pista)", 20), ("learn", "DAN_reward", "Dopamina recompensa (PAM)", 60),
    ("learn", "DAN_punish", "Dopamina punição (PPL1)", 60), ("learn", "MBON_approach", "MBON aproximar", 40),
    ("learn", "MBON_avoid", "MBON evitar", 40),
    ("motor", "escape", "Fuga · Giant Fiber (DNp01)", REF_HZ["escape"]),
    ("motor", "turn_l", "Virar esq. (DNa01/02)", REF_HZ["turn"]), ("motor", "turn_r", "Virar dir. (DNa01/02)", REF_HZ["turn"]),
    ("motor", "feed", "Comer · probóscide (MN9)", REF_HZ["feed"]), ("motor", "groom", "Limpar (DNg84)", REF_HZ["groom"]),
    ("motor", "orient", "Orientar (DNb05)", REF_HZ["orient"]), ("motor", "walk", "Andar (DNp09)", REF_HZ["walk"]),
    ("motor", "fly", "Voar (DNg02)", REF_HZ["fly"]), ("motor", "backward", "Ré (MDN)", 40),
]

FEELING = {   # comportamento → frase para o overlay
    "idle": "tranquila", "walk": "explorando", "turn_l": "virando para a esquerda",
    "turn_r": "virando para a direita", "escape": "assustada — fugindo!", "feed": "comendo, feliz",
    "reject": "que nojo — rejeitou", "groom": "se limpando", "fly": "voando!", "orient": "farejando algo",
    "attracted": "gostou! se aproximando", "averse": "não gostou — evitando",
}


def pipe_indices(brain) -> dict:
    out = {}
    for _, g, _, _ in PIPELINE:
        try:
            ix = brain.idx(g)
        except Exception:
            continue
        if ix is not None and len(ix):
            out[g] = ix
    return out


def stim_items(brain, enc, action: dict) -> list:
    """Ação → itens do LIF [(índices, Hz)]."""
    if action["kind"] == "stimulus":
        grp, hz = NAMED_STIMULI[action["name"]]
        return [(brain.idx(grp), hz * float(action.get("level", 1.0)))]
    if action["kind"] == "event":
        return enc.encode(event=action["name"])
    return []


def simulate(brain, items, block_ms, atlas=None, pipe=None, naive=None) -> dict:
    """Um bloco do LIF → frame (o que o painel, o overlay e o avatar precisam)."""
    res = brain.run(block_ms, items)
    rates = brain.group_rates(res)
    val = mb_valence(rates, naive) if naive else None
    beh = decode(rates, valence=val)
    r = res.rates
    activity = min(1.0, float(r.mean()) / ACTIVITY_REF_HZ)
    frame = {
        "behavior": beh.name,
        "scores": {k: round(float(v), 3) for k, v in (beh.scores or {}).items()},
        "valence": None if val is None else round(float(val), 3),
        "cmd": to_command(beh, activity=activity),
        "activity": round(float(r.mean()), 4),
        "groups": {g: round(float(r[ix].mean()), 2) for g, ix in (pipe or {}).items() if ix.max() < len(r)},
        "replay": False,
    }
    if atlas is not None and len(r) == len(atlas.region):
        frame["regions"] = atlas.region_rates(r)
        frame["sample_bytes"] = atlas.sample_activity(r)
    return frame


def record(brain, enc, atlas, pipe, action: dict, naive=None, stim_ms=R.STIM_MS, tail_ms=R.TAIL_MS,
           block_ms=BLOCK_MS, seed: int = 4242) -> R.Recording:
    """Grava a resposta do cérebro (cópia de treino) a uma ação, do repouso até a cauda."""
    brain.sim.reset(seed)
    items = stim_items(brain, enc, action)
    frames, samples, regions = [], [], []
    n_stim = int(round(stim_ms / block_ms))
    n_tail = int(round(tail_ms / block_ms))
    for i in range(n_stim + n_tail):
        f = simulate(brain, items if i < n_stim else [], block_ms, atlas, pipe, naive)
        samples.append(np.frombuffer(f.pop("sample_bytes", b""), dtype=np.uint8))
        regions.append(np.asarray(f.pop("regions", []) or [], dtype=np.float32))
        frames.append(f)
    S = np.stack(samples) if samples and samples[0].size else np.zeros((len(frames), 0), np.uint8)
    G = np.stack(regions) if regions and regions[0].size else np.zeros((len(frames), 0), np.float32)
    return R.Recording(frames=frames, samples=S, regions=G, stim_frames=n_stim,
                       meta={"action": action, "recorded": time.time()})


class Engine:
    def __init__(self, brain, trainer=None, atlas=None, bg_trainer=None, store: R.ReflexStore | None = None,
                 queue=None, sink=None, session=None, cfg: dict | None = None, block_ms: float = BLOCK_MS):
        from ..brain.stimuli import StimulusEncoder
        self.brain = brain
        self.trainer = trainer
        self.atlas = atlas
        self.bg_trainer = bg_trainer            # cópia de treino (outra FlyBrain); None = usa a ao vivo
        self.store = store
        self.queue = queue
        self.sink = sink
        self.session = session
        self.cfg = cfg if cfg is not None else {"live": {"reflexes": True}}
        self.block_ms = block_ms
        self.enc = trainer.enc if trainer else StimulusEncoder(brain)
        self.bg_enc = bg_trainer.enc if bg_trainer else self.enc
        self.pipe = pipe_indices(brain)
        self.bg_pipe = pipe_indices(bg_trainer.brain) if bg_trainer else self.pipe
        self.lock = threading.Lock()            # cérebro ao vivo
        self.bg_lock = threading.Lock()         # cérebro de treino
        self.sim_ms = 0.0
        self.compute_s = 0.0
        self.current: dict | None = None        # ação em curso
        self.last: dict = {"behavior": "idle", "cmd": {}, "groups": {}, "scores": {}, "valence": None,
                           "activity": 0.0, "replay": False}
        self.smoother = CommandSmoother(block_s=block_ms / 1000.0)
        self.shown: dict = {}                   # comando estabilizado que o avatar está fazendo
        self.history: list = []
        self.caption: dict | None = None        # legenda (demo) {text, until}
        self.job: dict = {"kind": None, "running": False}
        self.reflex_progress = {"done": 0, "total": 0, "running": False}
        self._stop = threading.Event()

    # ------------------------------------------------------------------ ações
    def _naive_for(self, event: str):
        tr = self.trainer
        if tr is None or event not in getattr(tr, "memory", {}):
            return None
        return tr._naive.get(event)

    def _start(self, item: dict) -> None:
        a = item["action"]
        ms = float(a.get("ms") or (R.STIM_MS if a["kind"] == "stimulus" else 2500.0))
        cur = {"item": item, "remaining": ms, "frames": None, "replay": False}
        if self.cfg["live"].get("reflexes", True) and self.store is not None:
            key = R.key_for(a["kind"], a["name"], a.get("level", 1.0))
            rec = self.store.get(key)
            if rec is not None:
                cur["frames"] = [rec.frame(i) for i in rec.playback(ms, self.block_ms)]
                cur["replay"] = True
        if not cur["frames"]:
            cur["items"] = stim_items(self.brain, self.enc, a)
            cur["naive"] = self._naive_for(a["name"]) if a["kind"] == "event" else None
            cur["tail"] = int(round(R.TAIL_MS / self.block_ms))
        self.current = cur
        if self.queue is not None:
            self.queue.mark_running(item)
        if self.session is not None:
            self.session.action(item, replay=cur["replay"])

    def _finish(self) -> None:
        if self.current and self.queue is not None:
            self.queue.mark_done(self.current["item"])
        self.current = None

    def _next_action(self) -> None:
        if self.current is not None or self.queue is None:
            return
        item = self.queue.next(skip_train=bool(self.job.get("running")))
        if item is None:
            return
        if item["action"]["kind"] == "train":
            self.start_job("train", item=item)
            self.queue.mark_done(item)
            return
        self._start(item)

    # ------------------------------------------------------------------ passo
    def step(self) -> dict:
        self._next_action()
        cur = self.current
        t0 = time.perf_counter()
        if cur and cur.get("frames"):
            frame = cur["frames"].pop(0)
            if not cur["frames"]:
                self._finish()
        else:
            items, naive = [], None
            if cur:
                if cur["remaining"] > 0:
                    items = cur["items"]
                    cur["remaining"] -= self.block_ms
                else:
                    cur["tail"] -= 1
                naive = cur.get("naive")
                if cur["remaining"] <= 0 and cur["tail"] <= 0:
                    self._finish()
            with self.lock:
                frame = simulate(self.brain, items, self.block_ms, self.atlas, self.pipe, naive)
        self.compute_s += time.perf_counter() - t0
        self.sim_ms += self.block_ms
        self._observe(frame)
        self.shown = self.smoother(frame["cmd"])
        if self.sink is not None:
            self.sink(self.shown)
        return frame["cmd"]

    def _observe(self, frame: dict) -> None:
        self.last = frame
        self.history.append({"t": self.sim_ms, "b": frame["behavior"], "a": frame.get("activity", 0.0),
                             "r": frame.get("regions"), "replay": frame.get("replay", False)})
        del self.history[:-HISTORY]
        if self.session is not None:
            self.session.observe(frame)

    def run(self) -> None:
        """Loop em tempo real (thread)."""
        while not self._stop.is_set():
            t0 = time.perf_counter()
            try:
                self.step()
            except Exception:
                log.exception("erro no passo do cérebro")
                self._stop.wait(1.0)
            rest = self.block_ms / 1000.0 - (time.perf_counter() - t0)
            if rest > 0:
                self._stop.wait(rest)

    def stop(self) -> None:
        self._stop.set()

    # ------------------------------------------------------------------ estado
    def say(self, text: str | None, seconds: float = 6.0) -> None:
        self.caption = {"text": text, "until": time.time() + seconds} if text else None

    def activity(self) -> dict:
        f = self.last
        cur = self.current
        shown = self.shown.get("behavior") or f["behavior"]
        cap = self.caption if self.caption and self.caption["until"] > time.time() else None
        out = {
            "sim_ms": self.sim_ms,
            "load": round(self.compute_s * 1000.0 / self.sim_ms, 3) if self.sim_ms else None,
            "behavior": f["behavior"], "feeling": FEELING.get(shown, shown), "shown": shown,
            "command": f.get("cmd", {}), "groups": f.get("groups", {}), "scores": f.get("scores", {}),
            "valence": f.get("valence"), "replay": bool(f.get("replay")),
            "current": None if not cur else {**cur["item"]["public"], "replay": cur["replay"]},
            "history": self.history, "job": self.job, "caption": cap and cap["text"],
            "reflexes": self.reflex_progress,
            "trained": sorted(getattr(self.trainer, "trained", []) or []),
        }
        if f.get("regions") is not None:
            out["regions"] = f["regions"]
        if f.get("sample_bytes"):
            out["sample"] = base64.b64encode(f["sample_bytes"]).decode()
        return out

    # ------------------------------------------------------------------ segundo plano
    def start_job(self, kind: str, item: dict | None = None, **kw) -> dict:
        """Treino/extinção/avaliação na cópia de treino (thread). Erro se já houver um."""
        if self.job.get("running"):
            raise RuntimeError("já existe um treino rodando")
        a = (item or {}).get("action", {})
        params = {**a, **kw}
        job = {"kind": kind, "running": True, "curve": [], "error": None, "result": None,
               "started": time.time(), "event": params.get("name") or params.get("event"),
               "target": params.get("target"), "n": params.get("trials") or params.get("n_trials"),
               "by": (item or {}).get("user")}
        self.job = job
        threading.Thread(target=self._job, args=(job, kind, params, item), daemon=True, name="job").start()
        return job

    def _job(self, job: dict, kind: str, p: dict, item: dict | None) -> None:
        bg = self.bg_trainer or self.trainer
        lock = self.bg_lock if self.bg_trainer else self.lock

        def on_trial(rec):
            job["curve"].append({"trial": rec["trial"], "valence": rec["valence"],
                                 "mbon_avoid": rec.get("mbon_avoid"), "mbon_approach": rec.get("mbon_approach")})
        try:
            with lock:
                ev = job["event"]
                if kind == "train":
                    job["result"] = bg.train(ev, p["target"], int(p.get("trials") or p.get("n_trials") or 5),
                                             us_hz=float(p.get("us_hz", 150.0)), on_trial=on_trial)
                elif kind == "extinction":
                    job["result"] = bg.extinguish(ev, int(p.get("n_trials") or 5), on_trial=on_trial)
                elif kind == "evaluate":
                    job["result"] = bg.evaluate(p["expected"], n_tests=int(p.get("n_tests", 3)))
                else:
                    raise ValueError(f"job desconhecido: {kind}")
            if kind in ("train", "extinction"):
                self._sync_memory(bg)
                self._record_event(ev)
                if self.session is not None and kind == "train":
                    self.session.learned_event(ev, p.get("target"), bg.memory.get(ev, {}).get("valence"), job.get("by"))
                if p.get("present_after") and self.queue is not None:
                    self.queue.offer({"kind": "event", "name": ev, "ms": 3000}, user="mosca", source="auto",
                                     label=f"testando {ev}")
        except Exception as exc:  # noqa: BLE001 — erro vai para o painel
            log.exception("job %s falhou", kind)
            job["error"] = str(exc)
        finally:
            job["running"] = False
            job["ended"] = time.time()

    def _sync_memory(self, bg) -> None:
        if bg is self.trainer:
            bg.save_state()
            return
        with self.lock:
            self.trainer.copy_from(bg)
        bg.save_state()

    def forget(self, event: str) -> None:
        for tr, lock in ((self.trainer, self.lock), (self.bg_trainer, self.bg_lock)):
            if tr is not None:
                with lock:
                    tr.forget_all() if event == "*" else tr.forget(event)
        (self.bg_trainer or self.trainer).save_state()
        if self.store is not None:
            for ev in ([event] if event != "*" else list(self._event_keys())):
                self.store.drop(R.key_for("event", ev))

    def _event_keys(self):
        d = self.store.dir if self.store else None
        if not d or not d.exists():
            return []
        return [p.stem.split("__", 1)[1] for p in d.glob("event__*.npz")]

    def _record_event(self, event: str) -> None:
        """Regrava a resposta ao evento com a memória nova (cópia de treino)."""
        if self.store is None or self.atlas is None:
            return
        bg = self.bg_trainer or self.trainer
        lock = self.bg_lock if self.bg_trainer else self.lock
        with lock:
            naive = bg._naive.get(event) if event in bg.memory else None
            rec = record(bg.brain, self.bg_enc, self.atlas, self.bg_pipe, {"kind": "event", "name": event},
                         naive=naive, stim_ms=2500.0)
        self.store.put(R.key_for("event", event), rec)

    def record_reflexes(self, names=None) -> None:
        """Grava os reflexos inatos que faltam (thread de baixa prioridade, cópia de treino)."""
        if self.store is None or self.atlas is None:
            return
        names = names or sorted(NAMED_STIMULI)
        keys = self.store.innate_keys(names)
        bg = self.bg_trainer or self.trainer
        if bg is None:
            return
        lock = self.bg_lock if self.bg_trainer else self.lock
        prog = self.reflex_progress
        prog.update(total=len(keys), done=sum(1 for k, _, _ in keys if self.store.has(k)), running=True)
        try:
            for key, name, lv in keys:
                if self._stop.is_set():
                    break
                if self.store.has(key):
                    continue
                while self.job.get("running") and not self._stop.is_set():
                    self._stop.wait(2.0)            # treino tem prioridade
                with lock:
                    rec = record(bg.brain, self.bg_enc, self.atlas, self.bg_pipe,
                                 {"kind": "stimulus", "name": name, "level": lv})
                self.store.put(key, rec)
                prog["done"] += 1
                log.info("reflexo gravado: %s (%d/%d)", key, prog["done"], prog["total"])
            for ev in sorted(getattr(bg, "memory", {}) or {}):     # eventos aprendidos sem gravação
                if not self._stop.is_set() and not self.store.has(R.key_for("event", ev)):
                    self._record_event(ev)
        finally:
            prog["running"] = False
