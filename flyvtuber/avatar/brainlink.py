"""Cliente do Brain Link (script Playground no Warudo, ws://127.0.0.1:18989).

Para cada comando do cérebro manda um "apply" já resolvido para o personagem atual:
  {"type":"apply","emotion":"happy","candidates":["Joy"],"gesture":"nod","gesture_expr":[],
   "steer":-1..1,"wing":0..1,"energy":0..1,"id":n}
Ao conectar manda {"type":"hello"}; o plugin responde "status" (personagem + expressões)
e o perfil emoção→expressão é criado/atualizado sozinho (state/personagens/).
Roda numa thread própria, nunca bloqueia o cérebro; reconecta com espera de 5 s.
"""
from __future__ import annotations

import json
import logging
import queue
import threading
import time

from .. import WARUDO_PORT
from . import profile as cp

log = logging.getLogger("brainlink")


def build_apply(cmd: dict, profile: cp.CharacterProfile, msg_id: int = 0) -> dict:
    """Comando do cérebro → mensagem "apply" resolvida para o personagem do perfil."""
    emotion = str(cmd.get("emotion", "neutral"))
    gesture = str(cmd.get("gesture", "none"))
    steer = float(cmd["steer"]) if "steer" in cmd else (int(cmd.get("steer_direction", 2)) - 2) / 2.0
    return {
        "type": "apply",
        "id": msg_id,
        "emotion": emotion,
        "candidates": profile.candidates(emotion),
        "gesture": gesture,
        "gesture_expr": profile.gestures.get(gesture, []),
        "steer": max(-1.0, min(1.0, steer)),
        "wing": float(cmd.get("wing_beat_intensity", 0.0)),
        "energy": float(cmd.get("energy", 0.5)),
    }


class BrainLink:
    """Envia comandos ao Warudo; só o comando mais recente importa (fila de 1)."""

    def __init__(self, url: str | None = None, characters_dir=None, retry_s: float = 5.0):
        self.url = url or f"ws://127.0.0.1:{WARUDO_PORT}"
        self.characters_dir = characters_dir or cp.CHARACTERS_DIR
        self.profile = cp.load_active(self.characters_dir) or cp.generic()
        self.status: dict | None = None        # último "status" do plugin
        self.last_applied: dict | None = None
        self.connected = False
        self.retry_s = retry_s
        self._out: queue.Queue = queue.Queue(maxsize=1)
        self._extra: queue.Queue = queue.Queue()   # mensagens que não podem ser descartadas
        self._preview_until = 0.0
        self._id = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---------- API usada pelo motor/painel ----------
    def send(self, cmd: dict) -> None:
        """Comando do cérebro (descarta o anterior se ainda não saiu)."""
        try:
            self._out.get_nowait()
        except queue.Empty:
            pass
        try:
            self._out.put_nowait(cmd)
        except queue.Full:
            pass

    def preview(self, name: str, seconds: float = 3.0) -> bool:
        """Mostra uma expressão (ou o rosto padrão) e segura por `seconds` (calibração)."""
        msg = {"type": "set_expression", "name": name} if name else {"type": "exit_all"}
        self._extra.put(msg)
        self._preview_until = time.monotonic() + seconds
        return self.connected

    def set_mapping(self, emotion: str, expressions: list[str]) -> dict:
        self.profile.emotions[emotion] = [e for e in expressions if e]
        self.profile.auto = False
        cp.save(self.profile, self.characters_dir)
        return self.profile.emotions

    def info(self) -> dict:
        st = self.status or {}
        return {
            "connected": self.connected,
            "profile": self.profile.name,
            "character": st.get("character"),
            "humanoid": st.get("humanoid"),
            "expressions": len(st.get("expressions") or []),
            "expression_names": st.get("expressions") or self.profile.expressions,
            "emotions": self.profile.emotions,
            "gestures": self.profile.gestures,
            "auto": self.profile.auto,
            "last_applied": self.last_applied,
        }

    # ---------- mensagens do plugin ----------
    def handle_message(self, raw: str) -> None:
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        if msg.get("type") == "status":
            self.status = msg
            name, exprs = msg.get("character"), msg.get("expressions") or []
            if name:
                self.profile = cp.update_from_character(name, exprs, self.characters_dir)
                log.info("personagem '%s' com %d expressões", name, len(exprs))
        elif msg.get("type") == "applied":
            self.last_applied = msg

    def message_for(self, cmd: dict) -> dict:
        self._id += 1
        msg = build_apply(cmd, self.profile, self._id)
        if time.monotonic() < self._preview_until:      # calibrando: não troca a expressão
            msg["candidates"], msg["gesture_expr"], msg["keep_expression"] = [], [], True
        return msg

    # ---------- thread ----------
    def start(self) -> BrainLink:
        self._thread = threading.Thread(target=self._run, name="brainlink", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            from websockets.sync.client import connect
        except ImportError:  # pragma: no cover
            log.warning("pacote websockets ausente: Brain Link desligado")
            return
        while not self._stop.is_set():
            try:
                with connect(self.url, open_timeout=2, close_timeout=1) as ws:
                    self.connected = True
                    ws.send(json.dumps({"type": "hello"}))
                    while not self._stop.is_set():
                        self._pump(ws)
            except Exception as exc:  # Warudo fechado / caiu
                if self.connected:
                    log.info("Brain Link desconectado (%s)", exc)
                self.connected = False
                self._stop.wait(self.retry_s)

    def _pump(self, ws) -> None:
        while not self._extra.empty():
            ws.send(json.dumps(self._extra.get_nowait(), ensure_ascii=False))
        try:
            cmd = self._out.get(timeout=0.05)
            ws.send(json.dumps(self.message_for(cmd), ensure_ascii=False))
        except queue.Empty:
            pass
        while True:
            try:
                raw = ws.recv(timeout=0)
            except TimeoutError:
                break
            self.handle_message(raw)
