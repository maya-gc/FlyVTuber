# flyvtuber/avatar/profile.py — perfil de personagem: o cérebro vale para QUALQUER avatar.
#
# O cérebro só fala em emoções/gestos abstratos. Cada personagem tem nomes
# próprios de expressão (VRM: Joy/Sorrow/...; VRoid: Fcl_ALL_Joy; modelos JP: Nagomi,
# Guruguru...). O perfil mapeia emoção → lista ordenada de expressões do personagem.
# Gerado automaticamente a partir das expressões que o personagem tem (sinônimos);
# editável no painel (aba Personagem) ou em state/personagens/<nome>.json.
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import STATE

CHARACTERS_DIR = Path(os.environ.get("FLYVTUBER_CHARACTERS", STATE / "personagens"))

# emoção → sinônimos (ordem = preferência). Comparação sem caixa, por igualdade e "contém".
# Conservador: só expressões "inteiras" e leves. Neutro = rosto padrão (nenhuma expressão),
# pois nomes como Nagomi (olhos fechados) deformam o rosto em repouso. Expressões extremas
# (Guruguru, Awawa, >_<, Gao) nunca entram sozinhas; dá para pô-las à mão no perfil (auto:false).
SYNONYMS: dict[str, list[str]] = {
    "neutral":   [],
    "happy":     ["joy", "happy", "smile", "nikkori", "fun"],
    "sad":       ["sorrow", "sad", "kanashii", "cry"],
    "confused":  ["confused", "komari", "trouble", "musu"],
    "excited":   ["fun", "excited", "joy", "happy"],
    "thinking":  ["thinking", "think", "jitome", "serious"],
    "surprised": ["surprised", "surprise", "odoroki", "shock"],
    "confident": ["doya", "confident", "smug", "namaiki", "fun"],
}
# gesto → expressão extra (se o personagem tiver); o movimento em si é procedural nos ossos.
GESTURE_EXPRESSIONS: dict[str, list[str]] = {
    "wave": ["wink"],
    "celebrate": ["fun", "joy"],
}
# Nomes de expressão que não são emoção (roupa/acessório): nunca usar.
_IGNORE = re.compile(r"^(no|hide|show|toggle)[A-Z_ ]|^(no)(coat|hat|wings|shoes|tail|bandaid)", re.I)


def _norm(s: str) -> str:
    return re.sub(r"[\s_\-]+", "", s.lower())


def match(expressions: list[str], wanted: list[str]) -> list[str]:
    """Expressões do personagem que batem com os sinônimos, na ordem dos sinônimos."""
    usable = [e for e in expressions if not _IGNORE.search(e)]
    out: list[str] = []
    for w in wanted:
        nw = _norm(w)
        exact = [e for e in usable if _norm(e) == nw or _norm(e).endswith("all" + nw) or _norm(e).endswith(nw) and len(nw) > 2]
        part = [e for e in usable if len(nw) > 2 and nw in _norm(e)]
        for e in exact + part:
            if e not in out:
                out.append(e)
    return out


@dataclass
class CharacterProfile:
    name: str
    expressions: list[str] = field(default_factory=list)          # tudo que o personagem tem
    emotions: dict[str, list[str]] = field(default_factory=dict)  # emoção → candidatos
    gestures: dict[str, list[str]] = field(default_factory=dict)
    auto: bool = True                                             # False = editado à mão

    @classmethod
    def build(cls, name: str, expressions: list[str]) -> CharacterProfile:
        emo = {e: match(expressions, syn) for e, syn in SYNONYMS.items()}
        ges = {g: match(expressions, syn) for g, syn in GESTURE_EXPRESSIONS.items()}
        return cls(name=name, expressions=list(expressions), emotions=emo,
                   gestures={k: v for k, v in ges.items() if v})

    def candidates(self, emotion: str) -> list[str]:
        """Expressões a tentar para a emoção (perfil → sinônimos genéricos)."""
        if emotion in self.emotions and (self.expressions or not self.auto):
            return list(self.emotions[emotion])   # personagem conhecido: só o que ele tem
        return [s.capitalize() for s in SYNONYMS.get(emotion, [])]

    def coverage(self) -> dict[str, str | None]:
        return {e: (c[0] if c else None) for e, c in self.emotions.items()}

    def to_json(self) -> dict:
        return {"name": self.name, "auto": self.auto, "expressions": self.expressions,
                "emotions": self.emotions, "gestures": self.gestures}

    @classmethod
    def from_json(cls, d: dict) -> CharacterProfile:
        return cls(name=d["name"], expressions=d.get("expressions", []),
                   emotions=d.get("emotions", {}), gestures=d.get("gestures", {}),
                   auto=d.get("auto", True))


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_") or "personagem"


def save(profile: CharacterProfile, directory: Path = CHARACTERS_DIR, activate: bool = True) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{safe_name(profile.name)}.json"
    path.write_text(json.dumps(profile.to_json(), indent=2, ensure_ascii=False), encoding="utf-8")
    if activate:
        (directory / "active.json").write_text(json.dumps({"profile": path.name}, indent=2), encoding="utf-8")
    return path


def update_from_character(name: str, expressions: list[str], directory: Path = CHARACTERS_DIR) -> CharacterProfile:
    """Cria/atualiza o perfil. Perfil editado à mão (auto=false) é preservado; só a lista
    de expressões é atualizada."""
    path = directory / f"{safe_name(name)}.json"
    if path.exists():
        old = CharacterProfile.from_json(json.loads(path.read_text(encoding="utf-8")))
        if not old.auto:
            old.expressions = list(expressions)
            save(old, directory)
            return old
    prof = CharacterProfile.build(name, expressions)
    save(prof, directory)
    return prof


def load_active(directory: Path = CHARACTERS_DIR) -> CharacterProfile | None:
    try:
        ref = json.loads((directory / "active.json").read_text(encoding="utf-8"))["profile"]
        return CharacterProfile.from_json(json.loads((directory / ref).read_text(encoding="utf-8")))
    except (OSError, KeyError, ValueError):
        return None


def generic() -> CharacterProfile:
    """Perfil sem personagem conhecido: só sinônimos padrão VRM."""
    return CharacterProfile(name="generico", emotions={})
