"""Modo demonstração: um roteiro de ~2 minutos para gravar vídeo ou mostrar o projeto.

Simula um chat (pessoas fictícias, marcadas como demo), mostra cada caminho do cérebro com
legendas no overlay e termina com a mosca aprendendo ao vivo e lembrando o que aprendeu.
"""
from __future__ import annotations

import threading
import time

# (legenda, usuário fictício, ação | None, segundos de espera depois)
SCRIPT = [
    ("Esta mosca é um cérebro de verdade: 134 mil neurônios do conectoma FlyWire.", None, None, 5),
    ("@ana dá açúcar → neurônios do gosto doce → a mosca come.", "ana",
     {"kind": "stimulus", "name": "sugar", "level": 1.0, "ms": 2500}, 2),
    ("@leo põe limão no açúcar → o amargo inibe a probóscide.", "leo",
     {"kind": "stimulus", "name": "bitter", "level": 1.0, "ms": 2500}, 2),
    ("@bia assusta pela esquerda → Giant Fiber → fuga para o outro lado.", "bia",
     {"kind": "stimulus", "name": "looming_l", "level": 1.0, "ms": 2000}, 2),
    ("@caio assusta pela direita → ela vira para a esquerda.", "caio",
     {"kind": "stimulus", "name": "looming_r", "level": 1.0, "ms": 2000}, 2),
    ("@duda faz carinho na antena → órgão de Johnston → ela se limpa.", "duda",
     {"kind": "stimulus", "name": "touch", "level": 1.0, "ms": 2500}, 2),
    ("Enquete do chat: a mosca deve GOSTAR de !pizza? Venceu “gostar”.", "chat",
     {"kind": "train", "name": "!pizza", "target": "attracted", "trials": 5, "present_after": False}, 1),
    ("Aprendendo: cheiro de pizza + dopamina de recompensa, 5 vezes, no corpo cogumelo.", None, "wait_job", 1),
    ("@eva digita !pizza → ela lembra e se aproxima, feliz.", "eva",
     {"kind": "event", "name": "!pizza", "ms": 3000}, 3),
    ("Tudo isso é o conectoma decidindo — nada é sorteado.", None, None, 5),
]


class Demo:
    def __init__(self, engine, queue, interval_s: float = 6.0):
        self.engine = engine
        self.queue = queue
        self.interval = interval_s
        self.running = False
        self.step = 0
        self._stop = threading.Event()

    def start(self) -> bool:
        if self.running:
            return False
        self._stop.clear()
        self.running = True
        threading.Thread(target=self._run, daemon=True, name="demo").start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def _wait_idle(self, timeout: float = 120) -> None:
        t0 = time.time()
        while not self._stop.is_set() and time.time() - t0 < timeout:
            mine = any(it["source"] == "demo" for it in self.queue.items)
            if not mine and self.engine.current is None:
                return
            self._stop.wait(0.3)

    def _wait_job(self, timeout: float = 600) -> None:
        t0 = time.time()
        self._stop.wait(0.5)
        while not self._stop.is_set() and time.time() - t0 < timeout and self.engine.job.get("running"):
            j = self.engine.job
            n, k = j.get("n") or 5, len(j.get("curve") or [])
            self.engine.say(f"Aprendendo !pizza… ensaio {k}/{n}", 3)
            self._stop.wait(1.0)

    def _wait_reflexes(self, timeout: float = 900) -> None:
        """Sem os reflexos gravados o LIF roda 2–3× mais lento que o relógio e o boneco engasga."""
        t0 = time.time()
        while not self._stop.is_set() and time.time() - t0 < timeout:
            p = self.engine.reflex_progress
            if not p.get("total") and time.time() - t0 < 3:     # gravação ainda nem começou
                self._stop.wait(0.5)
                continue
            if not p.get("running") and p.get("done", 0) >= p.get("total", 0):
                return
            self.engine.say(f"Preparando os reflexos da mosca ({p.get('done', 0)}/{p.get('total', 0)})… "
                            "só na primeira vez", 5)
            self._stop.wait(1.0)

    def _run(self) -> None:
        try:
            self._wait_reflexes()
            for i, (text, user, action, after) in enumerate(SCRIPT):
                if self._stop.is_set():
                    break
                self.step = i + 1
                self._wait_idle()
                self.engine.say(text, 120)          # fica até a próxima legenda
                if action == "wait_job":
                    self._wait_job()
                elif action:
                    self.queue.offer(action, user=user or "demo", source="demo")
                    self._stop.wait(0.5)
                    self._wait_idle()
                self._stop.wait(after if action else self.interval * 0.8)
        finally:
            self.engine.say(None)
            self.running = False
            self.step = 0
