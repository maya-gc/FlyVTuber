"""FlyVTuber — linha de comando (o FlyVTuber.exe chama `python -m flyvtuber <comando>`).

  (sem comando) / iniciar   liga tudo e abre o painel           [--demo] [--sem-warudo] [--sem-navegador]
  demo                      igual, já rodando a demonstração (para gravar vídeo)
  setup                     confere dados, Warudo (com autoteste) e roda os testes rápidos
  warudo                    só a pipeline do Warudo              [--reiniciar] [--so-verificar]
  personagem ARQUIVO        troca o personagem (.vrm/.warudo)    [--reiniciar]
  testes                    testes automatizados                 [completo]
  bench                     mede o peso do cérebro na CPU
  galeria                   fotos de cada expressão no Warudo    [--emocoes]
  diagnostico [EXPR ...]    blend shapes ativos depois de cada expressão
  personagens               testa 5 VRM livres                   [--warudo] [--so NOME ...]
"""
from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import threading
import time
import webbrowser

from . import LOGS, PORT, ROOT, __version__, setup_logging

BAR = "─" * 60


def say(msg: str) -> None:
    print(msg, flush=True)


def ask_yes(question: str, default: bool = True) -> bool:
    if not sys.stdin or not sys.stdin.isatty():
        return default
    try:
        ans = input(f"{question} [{'S/n' if default else 's/N'}] ").strip().lower()
    except EOFError:
        return default
    return default if not ans else ans.startswith("s") or ans.startswith("y")


# ---------------------------------------------------------------------- warudo

def warudo_background(app, restart: bool) -> None:
    """Instala/verifica o Brain Link e abre o Warudo sem travar o painel."""
    from .avatar import warudo as W
    st = app.warudo_state
    try:
        st.update(state="configurando", detail="")
        rep = W.setup(restart=restart, selftest=False, say=lambda s: logging.getLogger("warudo").info(s))
        if rep.get("ok"):
            ch = (rep.get("status") or {}).get("character")
            st.update(state="pronto", detail=f"personagem {ch}")
            say(f"  ✓ Warudo pronto · personagem {ch}")
        else:
            st.update(state="problema", detail="; ".join(rep.get("problems") or [rep.get("error", "")]))
            say(f"  ! Warudo: {st['detail']} (veja logs/warudo.json)")
    except FileNotFoundError:
        st.update(state="ausente", detail="Warudo não instalado — painel e overlay funcionam sem ele")
        say("  ! Warudo não encontrado: o painel e o overlay funcionam sem ele")
    except W.NeedsRestart as exc:
        st.update(state="reiniciar", detail=str(exc))
        say(f"  ! o Warudo precisa reiniciar uma vez ({exc}). Feche o Warudo e abra o FlyVTuber de novo.")
    except Exception as exc:  # noqa: BLE001
        st.update(state="problema", detail=str(exc))
        say(f"  ! Warudo: {exc}")


def decide_restart() -> bool:
    from .avatar import warudo as W
    try:
        _, changes = W.plan()
    except Exception:
        return False
    if changes and W.warudo_running():
        say("  O Warudo está aberto e a cena precisa do Brain Link: " + "; ".join(changes))
        return ask_yes("  Posso fechar e reabrir o Warudo agora?")
    return False


# ---------------------------------------------------------------------- iniciar

def cmd_start(a) -> int:
    from .app import App
    from .web.server import serve
    say(BAR)
    say(f" FlyVTuber {__version__} — o cérebro de uma mosca dirigindo o seu VTuber")
    say(BAR)
    say("[1/3] Cérebro: dados FlyWire, conectoma (134 mil neurônios), memória ...")
    t0 = time.time()
    app = App(say=lambda s: say("  " + s), warudo=not a.sem_warudo).build()
    say(f"  ✓ cérebro pronto em {time.time() - t0:.0f} s")
    restart = False
    if not a.sem_warudo:
        say("[2/3] Warudo + Brain Link ...")
        restart = decide_restart()
    app.start()
    if not a.sem_warudo:
        threading.Thread(target=warudo_background, args=(app, restart), daemon=True).start()
    port = a.porta or PORT
    try:
        httpd = serve(app, port)
    except OSError:
        say(f"  ! a porta {port} já está em uso — o FlyVTuber já está aberto? Feche a outra janela.")
        app.stop()
        return 2
    base = f"http://127.0.0.1:{port}"
    say("[3/3] Painel no ar")
    say(BAR)
    say(f"  Painel ....... {base}/")
    say(f"  Overlay OBS .. {base}/overlay      (Fonte → Navegador, 1920×1080)")
    say(f"  Streamer.bot . {base}/api/chat?user=%user%&type=reward&name=%rewardName%")
    say("  Os reflexos do cérebro são gravados em segundo plano na primeira vez (~5 min).")
    say("  Para sair: feche esta janela (a memória da mosca fica salva).")
    say(BAR)
    if not a.sem_navegador:
        webbrowser.open(base + "/")
    if a.demo:
        threading.Timer(4.0, app.demo.start).start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        say("encerrando ...")
        httpd.shutdown()
        app.stop()
    return 0


# ---------------------------------------------------------------------- outros comandos

def cmd_setup(a) -> int:
    from .brain.prepare import prepare
    say("[1/3] Dados FlyWire + conectoma + atlas ...")
    prepare(say=lambda s: say("  " + s))
    say("[2/3] Warudo (instala o Brain Link, cena, autoteste de expressões) ...")
    code = cmd_warudo(argparse.Namespace(reiniciar=a.reiniciar or decide_restart(), so_verificar=False))
    say("[3/3] Testes rápidos ...")
    t = cmd_tests(argparse.Namespace(nivel="rapido"))
    say("PRONTO." if code in (0, 4) and t == 0 else "Terminou com avisos — veja acima.")
    return 0 if t == 0 else 1


def cmd_warudo(a) -> int:
    from .avatar import warudo as W
    try:
        rep = W.setup(restart=a.reiniciar, verify_only=a.so_verificar, say=lambda s: say("  " + s))
    except FileNotFoundError as exc:
        say(f"  ! {exc}")
        return 4
    except W.NeedsRestart as exc:
        say(f"  ! a cena precisa mudar ({exc}) e o Warudo está aberto: feche-o ou use --reiniciar")
        return 3
    st = rep.get("status") or {}
    say(f"  personagem: {st.get('character')} ({len(st.get('expressions') or [])} expressões)")
    for emo, r in (rep.get("selftest") or {}).items():
        say(f"    {emo:10s} → {r['applied'] or 'rosto padrão'}")
    for p in rep.get("problems") or []:
        say(f"  PROBLEMA: {p}")
    say("  ✓ Warudo pronto" if rep.get("ok") else "  ✗ veja logs/warudo.json")
    return 0 if rep.get("ok") else 1


def cmd_character(a) -> int:
    from pathlib import Path
    from .avatar import warudo as W
    from .avatar.vrm import inspect
    f = Path(a.arquivo).expanduser().resolve()
    if not f.exists():
        say(f"arquivo não existe: {f}")
        return 2
    if f.suffix.lower() == ".vrm":
        info = inspect(f)
        say(f"VRM {info['vrm']} · {len(info['expressions'])} expressões · ossos ok={info['bones_ok']}")
        say("perfil: " + ", ".join(f"{k}→{v or 'rosto padrão'}" for k, v in info["coverage"].items()))
    try:
        rep = W.setup(character=f, restart=a.reiniciar, say=lambda s: say("  " + s))
    except W.NeedsRestart:
        say("  ! o Warudo está aberto: feche-o ou use --reiniciar")
        return 3
    return 0 if rep.get("ok") else 1


def cmd_tests(a) -> int:
    args = [sys.executable, "-m", "pytest", str(ROOT / "tests"), "-q"]
    if a.nivel != "completo":
        args += ["-m", "not slow"]
    return subprocess.call(args, cwd=str(ROOT))


def main(argv=None) -> int:
    setup_logging("WARNING")
    LOGS.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(LOGS / "flyvtuber.log", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname).1s %(name)s: %(message)s"))
    fh.setLevel(logging.INFO)
    logging.getLogger().addHandler(fh)
    logging.getLogger().setLevel(logging.INFO)
    for h in logging.getLogger().handlers:
        if h is not fh:
            h.setLevel(logging.WARNING)

    ap = argparse.ArgumentParser(prog="FlyVTuber", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    for name in ("iniciar", "demo"):
        p = sub.add_parser(name)
        p.add_argument("--demo", action="store_true")
        p.add_argument("--sem-warudo", action="store_true")
        p.add_argument("--sem-navegador", action="store_true")
        p.add_argument("--porta", type=int)
    p = sub.add_parser("setup")
    p.add_argument("--reiniciar", action="store_true")
    p = sub.add_parser("warudo")
    p.add_argument("--reiniciar", action="store_true")
    p.add_argument("--so-verificar", action="store_true")
    p = sub.add_parser("personagem")
    p.add_argument("arquivo")
    p.add_argument("--reiniciar", action="store_true")
    p = sub.add_parser("testes")
    p.add_argument("nivel", nargs="?", default="rapido", choices=["rapido", "completo"])
    sub.add_parser("bench")
    p = sub.add_parser("galeria")
    p.add_argument("--emocoes", action="store_true")
    p = sub.add_parser("diagnostico")
    p.add_argument("expressoes", nargs="*")
    p = sub.add_parser("personagens")
    p.add_argument("--warudo", action="store_true")
    p.add_argument("--so", nargs="*")
    a = ap.parse_args(argv)

    cmd = a.cmd or "iniciar"
    if cmd in ("iniciar", "demo"):
        if a.cmd is None:
            a = argparse.Namespace(demo=False, sem_warudo=False, sem_navegador=False, porta=None)
        if cmd == "demo":
            a.demo = True
        return cmd_start(a)
    if cmd == "setup":
        return cmd_setup(a)
    if cmd == "warudo":
        return cmd_warudo(a)
    if cmd == "personagem":
        return cmd_character(a)
    if cmd == "testes":
        return cmd_tests(a)
    from . import diag
    if cmd == "bench":
        diag.bench(say=say)
        return 0
    if cmd == "galeria":
        return 0 if diag.gallery(emotions=a.emocoes, say=say) else 1
    if cmd == "diagnostico":
        diag.probe(a.expressoes or ["Joy", "-", "Sorrow", "-"], say=say)
        return 0
    if cmd == "personagens":
        return 0 if diag.test_characters(warudo=a.warudo, only=a.so, say=say)["_fails"] == 0 else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
