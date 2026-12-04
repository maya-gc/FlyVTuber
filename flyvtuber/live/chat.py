"""Chat → cérebro: regras de tradução e leitura anônima do chat da Twitch.

Entradas aceitas (todas viram ações na fila):
  - Streamer.bot / qualquer bot (Twitch, YouTube, Kick): GET ou POST /api/chat
      ?user=ana&type=reward&name=Dar açúcar      pontos do canal
      ?user=leo&type=bits&amount=100             bits / Super Chat → susto (intensidade ∝ valor)
      ?user=bia&type=command&text=!pizza         comando no chat
      ?type=poll&name=!brocolis&choice=gostar    enquete → treino (gostar/odiar)
      ?type=raid&user=canalx                     raid / hype train
  - Twitch direto (sem login): config "chat.twitch_channel" → lê comandos e bits.
"""
from __future__ import annotations

import itertools
import logging
import re
import socket
import ssl
import threading
import unicodedata

log = logging.getLogger("chat")

STIMULI = {"sugar", "bitter", "looming", "looming_l", "looming_r", "touch"}
# palavras que nunca viram cheiro/treino (somadas à lista do config)
BLOCK_DEFAULT = {"nazi", "hitler", "estupro", "pedo", "suicidio", "suicídio", "racista", "nigger", "viado",
                 "puta", "caralho", "porra", "buceta", "fuck", "shit", "bitch", "cunt"}
GOSTAR = {"gostar", "gosta", "amar", "ama", "like", "sim", "yes", "attracted", "👍"}
ODIAR = {"odiar", "odeia", "evitar", "evita", "nao", "não", "no", "dislike", "averse", "👎"}

_side = itertools.cycle(["looming_l", "looming_r"])


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower().strip())
    return "".join(c for c in s if not unicodedata.combining(c))


def clean_cue(word: str, cfg: dict) -> str | None:
    """'!Pizza' → '!pizza' se for uma pista aceitável (tamanho, caracteres, lista de bloqueio)."""
    w = word.strip().lower()
    if not w.startswith("!"):
        w = "!" + w
    body = w[1:]
    if not re.fullmatch(r"[\wÀ-ÿ]{1,24}", body):
        return None
    if len(body) < int(cfg["chat"].get("cue_min_len", 3)):
        return None
    blocked = {_norm(x) for x in BLOCK_DEFAULT | set(cfg["chat"].get("blocklist") or [])}
    nb = _norm(body)
    if any(b and b in nb for b in blocked):
        return None
    return w


def _stimulus(name: str, level: float = 1.0) -> dict:
    if name == "looming":
        name = next(_side)
    return {"kind": "stimulus", "name": name, "level": round(max(0.5, min(1.8, level)), 2), "ms": 2000}


def to_action(ev: dict, cfg: dict) -> dict | None:
    """Evento de chat → ação da fila (ou None se não significa nada para a mosca)."""
    c = cfg["chat"]
    kind = (ev.get("type") or "command").lower()
    if kind in ("reward", "redeem", "channelpoints"):
        name = _norm(ev.get("name") or "")
        rewards = {_norm(k): v for k, v in (c.get("rewards") or {}).items()}
        stim = rewards.get(name)
        return _stimulus(stim) if stim in STIMULI else None
    if kind in ("bits", "cheer", "superchat", "tip", "donation"):
        amount = float(ev.get("amount") or 0)
        if amount < float(c.get("bits_min", 50)):
            return None
        return _stimulus("looming", 0.8 + min(1.0, amount / 1000.0))
    if kind in ("raid", "hype", "hypetrain"):
        stim = c.get("raid") or "sugar"
        return _stimulus(stim, 1.5) if stim in STIMULI else None
    if kind == "poll":
        cue = clean_cue(ev.get("name") or "", cfg)
        ch = _norm(ev.get("choice") or "")
        target = "attracted" if ch in {_norm(x) for x in GOSTAR} else "averse" if ch in {_norm(x) for x in ODIAR} else None
        if not cue or not target:
            return None
        return {"kind": "train", "name": cue, "target": target, "trials": 5, "present_after": True}
    if kind in ("command", "message", "chat"):
        text = (ev.get("text") or ev.get("name") or "").strip()
        if not text.startswith("!"):
            return None
        word = text.split()[0].lower()
        cmds = {k.lower(): v for k, v in (c.get("commands") or {}).items()}
        if word in cmds and cmds[word] in STIMULI:
            return _stimulus(cmds[word])
        if c.get("cue_commands", True):
            cue = clean_cue(word, cfg)
            if cue:
                return {"kind": "event", "name": cue, "ms": 2500}
    return None


# ---------------------------------------------------------------------- Twitch (IRC anônimo)

def parse_irc(line: str) -> dict | None:
    """Linha IRC da Twitch → evento {type, user, text, amount} (só PRIVMSG e raid)."""
    tags = {}
    rest = line
    if rest.startswith("@"):
        raw, rest = rest[1:].split(" ", 1)
        for kv in raw.split(";"):
            k, _, v = kv.partition("=")
            tags[k] = v.replace("\\s", " ")
    m = re.match(r":(\w+)!\S+ PRIVMSG #\w+ :(.*)", rest)
    if m:
        user = tags.get("display-name") or m.group(1)
        text = m.group(2).strip()
        if tags.get("bits"):
            return {"type": "bits", "user": user, "amount": int(tags["bits"]), "text": text}
        if tags.get("custom-reward-id"):
            return {"type": "command", "user": user, "text": text, "reward_id": tags["custom-reward-id"]}
        return {"type": "command", "user": user, "text": text}
    if " USERNOTICE " in rest and tags.get("msg-id") == "raid":
        return {"type": "raid", "user": tags.get("msg-param-displayName") or tags.get("login") or "raid",
                "amount": int(tags.get("msg-param-viewerCount") or 0)}
    return None


class TwitchChat:
    """Lê o chat de um canal sem login (justinfan) e entrega eventos a `on_event`."""

    HOST, PORT = "irc.chat.twitch.tv", 6697

    def __init__(self, channel: str, on_event):
        self.channel = channel.lower().lstrip("#")
        self.on_event = on_event
        self.connected = False
        self.messages = 0
        self._stop = threading.Event()

    def start(self) -> TwitchChat:
        threading.Thread(target=self._run, daemon=True, name="twitch").start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                raw = socket.create_connection((self.HOST, self.PORT), timeout=15)
                with ssl.create_default_context().wrap_socket(raw, server_hostname=self.HOST) as s:
                    s.sendall(b"CAP REQ :twitch.tv/tags twitch.tv/commands\r\n"
                              b"PASS SCHMOOPIIE\r\nNICK justinfan58213\r\n"
                              + f"JOIN #{self.channel}\r\n".encode())
                    s.settimeout(300)
                    self.connected = True
                    log.info("lendo o chat da Twitch: #%s", self.channel)
                    buf = b""
                    while not self._stop.is_set():
                        data = s.recv(4096)
                        if not data:
                            break
                        buf += data
                        *lines, buf = buf.split(b"\r\n")
                        for ln in lines:
                            text = ln.decode("utf-8", "replace")
                            if text.startswith("PING"):
                                s.sendall(b"PONG :tmi.twitch.tv\r\n")
                                continue
                            ev = parse_irc(text)
                            if ev:
                                self.messages += 1
                                ev["platform"] = "twitch"
                                self.on_event(ev)
            except Exception as exc:
                log.info("chat da Twitch caiu (%s); tentando de novo", exc)
            self.connected = False
            self._stop.wait(10)
