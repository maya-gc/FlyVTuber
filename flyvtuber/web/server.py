"""Servidor HTTP único (stdlib): painel, overlay do OBS e a API JSON.

  /            painel (Ao vivo · Live · Treino · Personagem)
  /overlay     fonte de navegador do OBS (fundo transparente)
  /api/...     estado, estímulos, treino, fila, chat (Streamer.bot), personagem, presets, demo
"""
from __future__ import annotations

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import config

log = logging.getLogger("web")
WEB = Path(__file__).parent
STIMULI = {"sugar", "bitter", "looming_l", "looming_r", "touch"}
EMOTIONS = {"neutral", "happy", "sad", "confused", "excited", "thinking", "surprised", "confident"}


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def _num(d: dict, key: str, default: float, lo: float, hi: float) -> float:
    try:
        v = float(d.get(key, default))
    except (TypeError, ValueError):
        raise ApiError(422, f"{key} deve ser número") from None
    if not lo <= v <= hi:
        raise ApiError(422, f"{key} fora de {lo}..{hi}")
    return v


def _text(d: dict, key: str, max_len: int = 60, required: bool = True) -> str:
    v = str(d.get(key) or "").strip()
    if required and not v:
        raise ApiError(422, f"informe {key}")
    if len(v) > max_len:
        raise ApiError(422, f"{key} longo demais")
    return v


def build_routes(app) -> dict:
    eng, q = app.engine, app.queue

    def need_link():
        if not app.link:
            raise ApiError(409, "Warudo desligado nesta execução")
        return app.link

    def stimulus(d):
        name = _text(d, "name")
        if name not in STIMULI:
            raise ApiError(422, f"estímulo desconhecido: {name}")
        return q.offer({"kind": "stimulus", "name": name, "level": _num(d, "level", 1.0, 0.3, 2.0),
                        "ms": _num(d, "ms", 2000, 100, 60000)}, user="painel", source="panel")

    def event(d):
        from ..live.chat import clean_cue
        cue = clean_cue(_text(d, "name", 30), app.cfg)
        if not cue:
            raise ApiError(422, "evento inválido (use uma palavra, ex.: !pizza)")
        return q.offer({"kind": "event", "name": cue, "ms": _num(d, "ms", 2500, 100, 60000)},
                       user="painel", source="panel")

    def start(kind, **kw):
        try:
            return {"ok": True, "job": eng.start_job(kind, **kw)}
        except RuntimeError as exc:
            raise ApiError(409, str(exc)) from None

    def train(d):
        from ..live.chat import clean_cue
        ev = clean_cue(_text(d, "event", 30), app.cfg)
        target = _text(d, "target")
        if not ev:
            raise ApiError(422, "evento inválido (use uma palavra, ex.: !pizza)")
        if target not in ("attracted", "averse"):
            raise ApiError(422, "alvo deve ser attracted ou averse")
        return start("train", name=ev, target=target, trials=int(_num(d, "n_trials", 5, 1, 50)),
                     us_hz=_num(d, "us_hz", 150, 10, 400), present_after=bool(d.get("present_after")))

    def extinguish(d):
        ev = _text(d, "event", 30)
        if ev not in eng.trainer.memory and ev not in eng.trainer.trained:
            raise ApiError(422, f"'{ev}' não foi treinado")
        return start("extinction", name=ev, n_trials=int(_num(d, "n_trials", 5, 1, 50)))

    def forget(d):
        ev = _text(d, "event", 30)
        if eng.job.get("running"):
            raise ApiError(409, "espere o treino acabar")
        eng.forget(ev)
        return {"ok": True, "trained": sorted(eng.trainer.trained)}

    def evaluate(d):
        expected = {ev: m.get("target") for ev, m in eng.trainer.memory.items() if m.get("target")}
        for n in d.get("neutral") or ["!controle"]:
            expected.setdefault(str(n), "neutral")
        if not any(v != "neutral" for v in expected.values()):
            raise ApiError(422, "nada treinado ainda")
        return start("evaluate", expected=expected, n_tests=int(_num(d, "n_tests", 3, 1, 10)))

    def chat(d):
        return app.chat_event(d)

    def cfg_update(d):
        old = app.cfg["chat"].get("twitch_channel", "")
        config.update(app.cfg, d)
        if app.cfg["chat"].get("twitch_channel", "") != old:
            app.set_twitch(app.cfg["chat"]["twitch_channel"])
        return {"ok": True, "config": app.cfg}

    def preview(d):
        return {"ok": need_link().preview(_text(d, "name", 120, required=False), _num(d, "seconds", 3, 0.5, 30))}

    def mapping(d):
        emo = _text(d, "emotion")
        if emo not in EMOTIONS:
            raise ApiError(422, "emoção desconhecida")
        exprs = d.get("expressions") or []
        if not isinstance(exprs, list) or len(exprs) > 12:
            raise ApiError(422, "expressions deve ser uma lista")
        return {"ok": True, "emotions": need_link().set_mapping(emo, [str(x) for x in exprs])}

    def avatar(_):
        if not app.link:
            return {"connected": False, "profile": None, "expression_names": [], "emotions": {}}
        return app.link.info()

    def presets_save(d):
        from ..live import presets
        prof = app.link.profile if app.link else None
        if prof is None:
            from ..avatar.profile import generic
            prof = generic()
        p = presets.save(_text(d, "name", 40), eng.trainer, prof, app.cfg)
        return {"ok": True, "name": p.name}

    def presets_load(d):
        from ..live import presets
        if eng.job.get("running"):
            raise ApiError(409, "espere o treino acabar")
        try:
            r = presets.load(_text(d, "name", 40), [eng.trainer, eng.bg_trainer], app.link, app.cfg)
        except FileNotFoundError as exc:
            raise ApiError(404, str(exc)) from None
        for ev in list(eng._event_keys()):
            app.store.drop("event:" + ev)
        for ev in eng.trainer.memory:
            threading.Thread(target=eng._record_event, args=(ev,), daemon=True).start()
        return {"ok": True, **r}

    def presets_delete(d):
        from ..live import presets
        presets.delete(_text(d, "name", 40))
        return {"ok": True}

    def presets_list(_):
        from ..live import presets
        return {"presets": presets.list_presets()}

    def demo_start(_):
        return {"ok": app.demo.start()}

    def demo_stop(_):
        app.demo.stop()
        eng.say(None)
        return {"ok": True}

    def session_save(_):
        return {"ok": True, "file": str(app.session.save()), "markdown": app.session.markdown()}

    return {
        ("GET", "/api/state"): lambda d: app.state(),
        ("GET", "/api/atlas"): lambda d: app.atlas_json(),
        ("GET", "/api/memory"): lambda d: {"memory": eng.trainer.memory, "trained": sorted(eng.trainer.trained)},
        ("GET", "/api/avatar"): avatar,
        ("GET", "/api/config"): lambda d: app.cfg,
        ("GET", "/api/presets"): presets_list,
        ("GET", "/api/session"): lambda d: {**app.session.summary(), "markdown": app.session.markdown()},
        ("GET", "/api/chat"): chat,
        ("POST", "/api/chat"): chat,
        ("POST", "/api/stimulus"): stimulus,
        ("POST", "/api/event"): event,
        ("POST", "/api/train"): train,
        ("POST", "/api/train/extinguish"): extinguish,
        ("POST", "/api/train/forget"): forget,
        ("POST", "/api/train/evaluate"): evaluate,
        ("POST", "/api/queue/approve"): lambda d: {"ok": q.approve(int(_num(d, "id", 0, 0, 1e9)))},
        ("POST", "/api/queue/skip"): lambda d: {"ok": q.skip(int(_num(d, "id", 0, 0, 1e9)))},
        ("POST", "/api/queue/clear"): lambda d: {"ok": True, "removed": q.clear()},
        ("POST", "/api/config"): cfg_update,
        ("POST", "/api/avatar/preview"): preview,
        ("POST", "/api/avatar/profile"): mapping,
        ("POST", "/api/demo/start"): demo_start,
        ("POST", "/api/demo/stop"): demo_stop,
        ("POST", "/api/presets/save"): presets_save,
        ("POST", "/api/presets/load"): presets_load,
        ("POST", "/api/presets/delete"): presets_delete,
        ("POST", "/api/session/save"): session_save,
    }


PAGES = {"/": "panel.html", "/painel": "panel.html", "/overlay": "overlay.html"}


def make_handler(routes: dict):
    class Handler(BaseHTTPRequestHandler):
        server_version = "FlyVTuber"

        def log_message(self, fmt, *args):  # silencioso (o painel faz polling)
            pass

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, obj) -> None:
            self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _handle(self, method: str) -> None:
            url = urlparse(self.path)
            if method == "GET" and url.path in PAGES:
                self._send(200, (WEB / PAGES[url.path]).read_bytes(), "text/html; charset=utf-8")
                return
            fn = routes.get((method, url.path))
            if fn is None:
                self._json(404, {"detail": "não encontrado"})
                return
            data = {k: v[-1] for k, v in parse_qs(url.query).items()}
            if method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                if n:
                    try:
                        body = json.loads(self.rfile.read(n) or b"{}")
                    except ValueError:
                        self._json(400, {"detail": "JSON inválido"})
                        return
                    if isinstance(body, dict):
                        data.update(body)
            try:
                self._json(200, fn(data))
            except ApiError as exc:
                self._json(exc.status, {"detail": exc.detail})
            except Exception as exc:  # noqa: BLE001
                log.exception("erro em %s %s", method, url.path)
                self._json(500, {"detail": str(exc)})

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

    return Handler


def serve(app, port: int, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer((host, port), make_handler(build_routes(app)))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True, name="http").start()
    return httpd
