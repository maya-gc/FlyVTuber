"""Ferramentas de diagnóstico (rodam pelo FlyVTuber.exe ou `python -m flyvtuber <comando>`).

  galeria        foto de cada expressão/emoção no Warudo → logs/expressoes/<personagem>/
  diagnostico    blend shapes ativos depois de cada expressão (prova de que nada empilha)
  bench          mede o peso do cérebro: tempo de CPU por segundo simulado, parado e estimulado
  personagens    baixa 5 VRM livres e testa cada um (perfil + Warudo de verdade com --warudo)
"""
from __future__ import annotations

import json
import shutil
import time
import urllib.request
import zipfile
from pathlib import Path

from . import DATA, LOGS


# ---------------------------------------------------------------------- galeria / diagnóstico

def gallery(emotions: bool = False, delay: float = 1.2, say=print) -> Path | None:
    from .avatar import capture as C
    from .avatar import profile as cp
    from .avatar.warudo import EMOTIONS, Link
    with Link() as link:
        st = link.ask({"type": "hello"}, "status") or {}
        name = st.get("character") or "personagem"
        out = LOGS / "expressoes" / cp.safe_name(name)
        if emotions:
            prof = cp.update_from_character(name, st.get("expressions") or [])
            targets = [(e, {"type": "apply", "id": i, "emotion": e, "candidates": prof.candidates(e),
                            "force": True, "gesture": "none"}) for i, e in enumerate(EMOTIONS, 1)]
        else:
            targets = [("sem_expressao", {"type": "exit_all"})] + [
                (e, {"type": "set_expression", "name": e}) for e in st.get("expressions") or []]
        shots = []
        for label, msg in targets:
            link.send(msg)
            time.sleep(delay)
            img = C.capture("Warudo")
            if img is None:
                say("janela do Warudo não encontrada (só funciona no Windows com o Warudo aberto)")
                return None
            C.write_png(out / f"{cp.safe_name(label)}.png", img)
            shots.append(img)
            say(f"  {label}")
        link.send({"type": "exit_all"})
    p = C.write_png(out / ("emocoes.png" if emotions else "galeria.png"), C.mosaic(shots))
    say(f"mosaico: {p}")
    return p


def probe(sequence: list[str], say=print) -> list[dict]:
    """Aplica uma sequência ('-' = sair de todas) e mostra os blend shapes ≠ 0 depois de cada passo."""
    from .avatar.warudo import Link
    rep = []
    with Link() as link:
        for i, name in enumerate(["-"] + sequence):
            if name == "-":
                link.ask({"type": "exit_all"}, "applied")
            else:
                link.ask({"type": "set_expression", "name": name}, "applied")
            time.sleep(1.5)
            d = link.ask({"type": "debug", "id": i}, "debug") or {}
            on = {m["name"]: m["bs"] for m in d.get("meshes", []) if m.get("bs")}
            say(f"{i:02d} {'sair' if name == '-' else name}: ativas={d.get('active')} {json.dumps(on, ensure_ascii=False)[:400]}")
            rep.append({"step": name, **d})
    out = LOGS / "diagnostico.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    return rep


# ---------------------------------------------------------------------- bench

def bench(seconds: float = 3.0, say=print) -> dict:
    """Custo do LIF: segundos de CPU por segundo simulado (1.0 = exatamente tempo real)."""
    from .brain.brain import NAMED_STIMULI, FlyBrain
    from .brain.prepare import prepare
    conn, groups, _ = prepare(say=lambda *_: None)
    brain = FlyBrain(conn, groups)
    out = {}
    for label, items in [("parado", [])] + [(n, [n]) for n in sorted(NAMED_STIMULI)]:
        brain.sim.reset(0)
        t0 = time.process_time()
        brain.run(seconds * 1000.0, items)
        cpu = time.process_time() - t0
        out[label] = round(cpu / seconds, 2)
        say(f"  {label:10s} {out[label]:5.2f} s de CPU por 1 s de mosca")
    out["reflexo_gravado"] = 0.0
    rep = {"seconds": seconds, "cpu_per_sim_s": out,
           "nota": "com reflexos gravados a live toca a resposta pronta (custo ~0); o LIF só calcula o que não foi gravado"}
    (LOGS / "bench.json").parent.mkdir(parents=True, exist_ok=True)
    (LOGS / "bench.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    return rep


# ---------------------------------------------------------------------- vários personagens

MODELS_DIR = DATA / "modelos"
OGA = "https://opengameart.org/sites/default/files/"
MODELS = [
    ("AvatarSample_E", "CC0 (VRoid, opengameart)", [OGA + "avatarsample_e.zip"]),
    ("Sendagaya_Shino", "CC0 (VRoid, opengameart)", [OGA + "sendagaya_shino.zip"]),
    ("Sakurada_Fumiriya", "CC0 (VRoid, opengameart)", [OGA + "sakurada_fumiriya.zip"]),
    ("Seed-san", "VRM 1.0 sample (vrm-c)", [
        "https://raw.githubusercontent.com/vrm-c/vrm-specification/master/samples/Seed-san/vrm/Seed-san.vrm"]),
    ("AliciaSolid", "VRM 0.x sample (UniVRM, licença VRM)", [
        "https://raw.githubusercontent.com/vrm-c/UniVRM/master/Tests/Models/Alicia_vrm-0.51/AliciaSolid_vrm-0.51.vrm"]),
]


def download_model(name: str, urls: list[str], say=print) -> Path | None:
    d = MODELS_DIR / name
    found = sorted(d.glob("**/*.vrm")) if d.exists() else []
    if found:
        return found[0]
    d.mkdir(parents=True, exist_ok=True)
    for url in urls:
        try:
            tmp = d / Path(url).name
            req = urllib.request.Request(url, headers={"User-Agent": "FlyVTuber/2"})
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
            if tmp.suffix == ".zip":
                with zipfile.ZipFile(tmp) as z:
                    for m in z.namelist():   # só .vrm, sem caminhos
                        if m.lower().endswith(".vrm") and ".." not in m:
                            (d / Path(m).name).write_bytes(z.read(m))
                tmp.unlink()
            found = sorted(d.glob("*.vrm"))
            if found and found[0].read_bytes()[:4] == b"glTF":
                return found[0]
        except Exception as exc:
            say(f"   download falhou ({url}): {exc}")
    return None


def current_character_file() -> Path | None:
    from .avatar import warudo as W
    try:
        w = W.find_warudo()
        for sp in W.scenes(w):
            chars = W.characters_in(json.loads(sp.read_text(encoding="utf-8-sig")))
            if chars:
                src = W.character_source(chars[0]) or ""
                if src.startswith("character://data/Characters/"):
                    return W.assets_dir(w) / "Characters" / src.split("/")[-1]
    except Exception:
        pass
    return None


def test_characters(warudo: bool = False, only: list[str] | None = None, say=print) -> dict:
    from .avatar import warudo as W
    from .avatar.vrm import inspect
    original = current_character_file() if warudo else None
    report, fails = {}, 0
    try:
        for name, lic, urls in MODELS:
            if only and name not in only:
                continue
            say(f"\n=== {name}  [{lic}]")
            path = download_model(name, urls, say)
            if not path:
                report[name] = {"ok": False, "error": "download falhou"}
                fails += 1
                continue
            r = {"license": lic, **inspect(path)}
            say(f"   VRM {r['vrm']} · {len(r['expressions'])} expressões · ossos ok={r['bones_ok']}")
            say("   perfil: " + ", ".join(f"{k}→{v}" for k, v in r["coverage"].items()))
            if warudo:
                rep = W.setup(character=path, restart=True, say=lambda s: say("   " + s))
                try:
                    gallery(emotions=True, say=lambda s: None)
                except Exception as exc:
                    say(f"   galeria indisponível: {exc}")
                r["warudo"] = {"ok": rep.get("ok"), "problems": rep.get("problems"),
                               "selftest": {k: v.get("applied") for k, v in (rep.get("selftest") or {}).items()}}
                say(f"   Warudo: ok={rep.get('ok')} autoteste={r['warudo']['selftest']}")
                for p in rep.get("problems") or []:
                    say("   PROBLEMA: " + p)
            mapped = sum(1 for v in r["coverage"].values() if v)
            r["ok"] = bool(r["bones_ok"] and mapped >= 3 and (r.get("warudo", {}).get("ok") is not False))
            fails += not r["ok"]
            report[name] = r
    finally:
        if warudo and original and original.exists():
            say(f"\n=== voltando ao personagem original: {original.name}")
            report["_restore"] = W.setup(character=original, restart=True, say=lambda s: None).get("ok")
        out = LOGS / "personagens.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    say(f"\n{len([k for k in report if not k.startswith('_')]) - fails} ok, {fails} com problema")
    report["_fails"] = fails
    return report
