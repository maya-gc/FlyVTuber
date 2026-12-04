"""Pipeline do Warudo: deixa o Warudo pronto para o cérebro da mosca (qualquer personagem).

Cada passo é idempotente e verificado:
  1. acha o Warudo (WARUDO_DIR → Steam do registro → libraryfolders.vdf → caminho padrão)
  2. instala/atualiza o script Playground "FlyVTuber Brain Link" (o Warudo compila sozinho)
  3. (opcional) troca o personagem: copia o .vrm/.warudo para Characters e põe na cena
  4. garante na cena um blueprint com o node Brain Link ligado ao personagem
     (só edita a cena com o Warudo fechado; restart=True fecha e reabre; sempre faz backup)
  5. abre o Warudo se preciso e espera a porta 18989
  6. handshake: lê personagem + expressões → perfil em state/personagens/
  7. autoteste: cada emoção aplicada e conferida (uma expressão por vez, nada empilhado)
Relatório em logs/warudo.json.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import time
import uuid
from pathlib import Path

from .. import LOGS, STATE, WARUDO_PORT

PLAYGROUND_SRC = Path(__file__).with_name("FlyVTuberBridge.cs")
NODE_TYPE = "flyvtuber.bridge.v2"
CHAR_TYPE = "Warudo.Plugins.Core.Assets.Character.CharacterAsset"
PORT = WARUDO_PORT
DEFAULT_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Warudo")
REPORT = LOGS / "warudo.json"
EMOTIONS = ["neutral", "happy", "sad", "confused", "excited", "thinking", "surprised", "confident"]


# ---------------------------------------------------------------------------
# 1. localizar Warudo
# ---------------------------------------------------------------------------

def steam_libraries() -> list[Path]:
    libs: list[Path] = []
    steam = None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except (ImportError, OSError):
        pass
    if steam:
        libs.append(steam)
        vdf = steam / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore")):
                libs.append(Path(m.group(1).replace("\\\\", "\\")))
    return libs


def find_warudo() -> Path:
    cands = []
    if os.environ.get("WARUDO_DIR"):
        cands.append(Path(os.environ["WARUDO_DIR"]))
    cands += [lib / "steamapps" / "common" / "Warudo" for lib in steam_libraries()]
    cands.append(DEFAULT_DIR)
    for c in cands:
        if (c / "Warudo_Data" / "StreamingAssets").is_dir():
            return c
    raise FileNotFoundError("Warudo não encontrado. Instale pela Steam ou defina WARUDO_DIR.")


def assets_dir(warudo: Path) -> Path:
    return warudo / "Warudo_Data" / "StreamingAssets"


# ---------------------------------------------------------------------------
# 2. script Playground
# ---------------------------------------------------------------------------

def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else ""


def install_playground(warudo: Path, src: Path = PLAYGROUND_SRC) -> bool:
    """Copia o .cs para Playground/. Retorna True se mudou (Warudo recompila)."""
    dst = assets_dir(warudo) / "Playground" / src.name
    dst.parent.mkdir(parents=True, exist_ok=True)
    if sha(dst) == sha(src):
        return False
    shutil.copyfile(src, dst)
    return True


# ---------------------------------------------------------------------------
# 3/4. cena (funções puras sobre o JSON da cena — testáveis)
# ---------------------------------------------------------------------------

def characters_in(scene: dict) -> list[dict]:
    return [a for a in scene.get("assets", []) if a.get("typeId") and _is_character(a)]


def _is_character(asset: dict) -> bool:
    di = asset.get("dataInputs", {})
    return "Source" in di and "Expressions" in di


def character_source(asset: dict) -> str | None:
    try:
        return json.loads(asset["dataInputs"]["Source"]["value"])
    except (KeyError, TypeError, ValueError):
        return None


EXPR_SNAP = STATE / "personagens" / "_cena_warudo"


def _snap_path(source: str) -> Path:
    return EXPR_SNAP / (re.sub(r"[^\w.-]+", "_", source.split("/")[-1]) + ".json")


def set_character_source(asset: dict, source: str) -> None:
    """Troca a fonte do personagem. As expressões configuradas na cena pertencem ao
    personagem antigo: guarda-as (para voltar depois) e restaura as do novo, se houver;
    senão deixa vazio e o Brain Link importa as expressões do VRM."""
    di = asset["dataInputs"]
    old = character_source(asset)
    ex = di.get("Expressions")
    if ex is not None and old:
        EXPR_SNAP.mkdir(parents=True, exist_ok=True)
        _snap_path(old).write_text(json.dumps(ex, ensure_ascii=False), encoding="utf-8")
    di["Source"]["value"] = json.dumps(source)
    if ex is not None:
        snap = _snap_path(source)
        if snap.exists():
            di["Expressions"] = json.loads(snap.read_text(encoding="utf-8"))
        else:
            ex["value"] = "[]"


def bridge_nodes(scene: dict) -> list[tuple[dict, dict]]:
    out = []
    for g in scene.get("graphs", []):
        nodes = g.get("nodes", {})
        for n in (nodes.values() if isinstance(nodes, dict) else nodes):
            if n.get("typeId") == NODE_TYPE:
                out.append((g, n))
    return out


def _char_ref(asset: dict) -> str:
    return json.dumps({"id": asset["id"], "name": asset.get("name", "Character")})


def _node(asset: dict) -> dict:
    return {
        "typeId": NODE_TYPE, "name": "FlyVTuber Brain Link",
        "dataOutputs": {}, "flowInputs": {}, "flowOutputs": {},
        "x": 0.0, "y": 0.0, "id": str(uuid.uuid4()), "version": 0,
        "dataInputs": {"Character": {
            "type": CHAR_TYPE, "typeKind": "Asset", "defaultValue": None, "value": _char_ref(asset),
            "properties": {"transient": False, "typeProperties": {}, "order": 50.0, "hidden": False,
                           "disabled": False, "label": "Character", "description": None,
                           "sectionTitle": None, "sectionHidden": False},
            "key": "Character"}},
        "triggers": {},
    }


def ensure_bridge(scene: dict) -> list[str]:
    """Garante 1 node Brain Link ligado ao 1º personagem ativo. Retorna lista de mudanças."""
    changes: list[str] = []
    chars = characters_in(scene)
    if not chars:
        raise ValueError("a cena não tem personagem (adicione um Character no Warudo)")
    char = next((c for c in chars if c.get("active", True)), chars[0])
    found = bridge_nodes(scene)
    if found:
        for g, n in found:
            ref = n.setdefault("dataInputs", {}).setdefault("Character", _node(char)["dataInputs"]["Character"])
            try:
                cur = json.loads(ref.get("value") or "null")
            except ValueError:
                cur = None
            if not cur or cur.get("id") not in {c["id"] for c in chars}:
                ref["value"] = _char_ref(char)
                changes.append("node Brain Link religado ao personagem")
            if not g.get("enabled", True):
                g["enabled"] = True
                changes.append("blueprint do Brain Link reativado")
        return changes
    template_props = scene["graphs"][0]["properties"] if scene.get("graphs") else None
    props = json.loads(json.dumps(template_props)) if template_props else {
        "header": None, "collapsed": False, "version": 0, "dataInputs": {}, "triggers": {}}
    props["id"] = str(uuid.uuid4())
    node = _node(char)
    gid = str(uuid.uuid4())
    scene.setdefault("graphs", []).append({
        "id": gid, "enabled": True, "name": "FlyVTuber Brain", "order": len(scene["graphs"]),
        "group": None, "panningX": 0.0, "panningY": 0.0, "scaling": 1.0,
        "nodes": {node["id"]: node}, "dataConnections": [], "flowConnections": [], "properties": props,
    })
    h = scene.setdefault("graphHierarchy", {"collapsed": False, "key": "", "children": []})
    h.setdefault("children", []).append({"collapsed": False, "key": gid, "children": None})
    changes.append("blueprint 'FlyVTuber Brain' criado com o node Brain Link")
    return changes


def scenes(warudo: Path) -> list[Path]:
    return sorted((assets_dir(warudo) / "Scenes").glob("*.json"))


def write_scene(path: Path, scene: dict) -> Path:
    bak = path.with_suffix(f".json.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copyfile(path, bak)
    path.write_text(json.dumps(scene, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return bak


def install_character(warudo: Path, file: Path) -> str:
    if file.suffix.lower() not in (".vrm", ".warudo"):
        raise ValueError("personagem deve ser .vrm ou .warudo")
    dst = assets_dir(warudo) / "Characters" / file.name
    if sha(dst) != sha(file):
        shutil.copyfile(file, dst)
    return f"character://data/Characters/{file.name}"


# ---------------------------------------------------------------------------
# 5. processo / porta
# ---------------------------------------------------------------------------

def warudo_running() -> bool:
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Warudo.exe"], capture_output=True, text=True).stdout
        return "Warudo.exe" in out
    except OSError:
        return False


def close_warudo(timeout: float = 30) -> None:
    subprocess.run(["taskkill", "/IM", "Warudo.exe"], capture_output=True)
    t0 = time.time()
    while warudo_running() and time.time() - t0 < timeout:
        time.sleep(1)
    if warudo_running():
        subprocess.run(["taskkill", "/F", "/IM", "Warudo.exe"], capture_output=True)
        time.sleep(3)


def launch_warudo(warudo: Path) -> None:
    subprocess.Popen([str(warudo / "Warudo.exe")], cwd=str(warudo),
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))


def port_open(port: int = PORT, host: str = "127.0.0.1") -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def wait_port(port: int = PORT, timeout: float = 240) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if port_open(port):
            return True
        time.sleep(2)
    return False


# ---------------------------------------------------------------------------
# 6/7. handshake + autoteste
# ---------------------------------------------------------------------------

class Link:
    """Conversa síncrona com o Brain Link (setup, galeria, diagnóstico)."""

    def __init__(self, url: str | None = None, timeout: float = 5.0):
        from websockets.sync.client import connect
        self.ws = connect(url or f"ws://127.0.0.1:{PORT}", open_timeout=timeout, close_timeout=1)

    def ask(self, msg: dict, want: str, timeout: float = 5.0) -> dict | None:
        self.ws.send(json.dumps(msg, ensure_ascii=False))
        end = time.time() + timeout
        while time.time() < end:
            try:
                r = json.loads(self.ws.recv(timeout=max(0.05, end - time.time())))
            except TimeoutError:
                return None
            if r.get("type") == want and (want != "applied" or "id" not in msg or r.get("id") == msg.get("id")):
                return r
        return None

    def send(self, msg: dict) -> None:
        self.ws.send(json.dumps(msg, ensure_ascii=False))

    def close(self) -> None:
        self.ws.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def handshake_and_selftest(selftest: bool = True, url: str | None = None) -> dict:
    from . import profile as cp
    from .brainlink import build_apply

    rep: dict = {"connected": False}
    with Link(url) as link:
        rep["connected"] = True
        st = link.ask({"type": "hello"}, "status")
        for _ in range(20):   # VRM recém-trocado: o Brain Link importa as expressões em ~1-3 s
            if not st or st.get("expressions") or not str(st.get("source") or "").lower().endswith(".vrm"):
                break
            time.sleep(1.0)
            st = link.ask({"type": "hello"}, "status") or st
        rep["status"] = st
        if not st or not st.get("character"):
            rep["error"] = "Brain Link respondeu sem personagem" if st else "Brain Link não respondeu"
            return rep
        prof = cp.update_from_character(st["character"], st.get("expressions") or [])
        rep["profile"] = prof.to_json()
        rep["coverage"] = prof.coverage()
        if not selftest:
            return rep
        results = {}
        for i, emo in enumerate(EMOTIONS, start=1):
            msg = build_apply({"emotion": emo, "gesture": "nod", "steer_direction": 2,
                               "wing_beat_intensity": 0.0, "energy": 0.6}, prof, 1000 + i)
            msg["force"] = True   # sem o tempo mínimo do plugin: cada emoção na hora
            r = link.ask(msg, "applied")
            time.sleep(0.8)
            act = link.ask({"type": "active", "id": 3000 + i}, "active")   # depois do fade
            results[emo] = {"expected": prof.coverage().get(emo), "applied": r and r.get("expression"),
                            "active": act.get("active") if act else None}
        link.ask({"type": "apply", "id": 1999, "emotion": "neutral",
                  "candidates": prof.candidates("neutral"), "gesture": "none", "force": True}, "applied")
        rep["selftest"] = results
    return rep


def judge(rep: dict) -> tuple[bool, list[str]]:
    problems = []
    if not rep.get("connected"):
        problems.append("sem conexão com o Brain Link (porta 18989)")
    if rep.get("error"):
        problems.append(rep["error"])
    st = rep.get("selftest") or {}
    for emo, r in st.items():
        if r["expected"] and r["applied"] != r["expected"]:
            problems.append(f"{emo}: esperado {r['expected']}, aplicado {r['applied']}")
        act = r.get("active")
        if act is not None and sorted(act) != sorted([r["applied"]] if r["applied"] else []):
            problems.append(f"{emo}: expressões empilhadas {act} (deveria ser só {r['applied']})")
    mapped = sum(1 for r in st.values() if r["applied"])
    if st and mapped < 2:
        problems.append(f"só {mapped} emoções têm expressão no personagem (calibre no painel)")
    return (not problems), problems


# ---------------------------------------------------------------------------
# pipeline completa
# ---------------------------------------------------------------------------

def plan(character: Path | None = None) -> tuple[Path, list[str]]:
    """O que a cena precisa mudar (sem gravar nada). Devolve (warudo, mudanças)."""
    warudo = find_warudo()
    source = f"character://data/Characters/{Path(character).name}" if character else None
    changes: list[str] = []
    for sp in scenes(warudo):
        scene = json.loads(sp.read_text(encoding="utf-8-sig"))
        chars = characters_in(scene)
        if source and chars and character_source(chars[0]) != source:
            changes.append(f"personagem da cena → {source}")
        try:
            changes += ensure_bridge(json.loads(json.dumps(scene)))
        except ValueError as exc:
            changes.append(str(exc))
    return warudo, changes


class NeedsRestart(RuntimeError):
    """A cena precisa mudar e o Warudo está aberto (rode de novo com restart=True)."""


def setup(character: Path | None = None, restart: bool = False, launch: bool = True,
          verify_only: bool = False, selftest: bool = True, wait_s: float = 240, say=print) -> dict:
    """Roda a pipeline. Levanta FileNotFoundError (sem Warudo) ou NeedsRestart."""
    rep: dict = {"steps": []}

    def step(s: str) -> None:
        rep["steps"].append(s)
        say(s)

    warudo = find_warudo()
    step(f"Warudo em {warudo}")
    if not verify_only:
        step("script Brain Link atualizado (o Warudo recompila)" if install_playground(warudo)
             else "script Brain Link em dia")
        source = install_character(warudo, Path(character)) if character else None
        if source:
            step(f"personagem copiado: {source}")
        pending = []
        for sp in scenes(warudo):
            scene = json.loads(sp.read_text(encoding="utf-8-sig"))
            ch = []
            if source:
                chars = characters_in(scene)
                if chars and character_source(chars[0]) != source:
                    set_character_source(chars[0], source)
                    ch.append(f"personagem da cena → {source}")
            ch += ensure_bridge(scene)
            if ch:
                pending.append((sp, scene, ch))
        if pending:
            if warudo_running():
                if not restart:
                    raise NeedsRestart("; ".join(c for _, _, cs in pending for c in cs))
                step("fechando o Warudo para editar a cena")
                close_warudo()
            for sp, scene, ch in pending:
                bak = write_scene(sp, scene)
                step(f"cena {sp.name}: {'; '.join(ch)} (backup {bak.name})")
        else:
            step("cena já configurada")
    if not port_open():
        if not warudo_running():
            if not launch:
                rep["error"] = "Warudo fechado"
                return _finish(rep)
            launch_warudo(warudo)
            step("Warudo aberto")
        if not wait_port(timeout=wait_s):
            rep["error"] = "a porta 18989 não abriu (veja os erros do Playground no Warudo)"
            return _finish(rep)
    step("Brain Link respondendo na porta 18989")
    time.sleep(1.0)
    try:
        rep.update(handshake_and_selftest(selftest=selftest))
    except Exception as exc:
        rep["error"] = f"falha no handshake: {exc}"
    return _finish(rep)


def _finish(rep: dict) -> dict:
    ok, problems = judge(rep)
    rep["ok"], rep["problems"] = ok, problems
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    return rep
