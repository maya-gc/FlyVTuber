// FlyVTuber.exe — dois cliques e tudo sobe.
//
// 1. Na primeira vez: acha o Python (3.11+), cria .venv e instala requirements.txt.
// 2. Sempre: reinstala as dependências só se requirements.txt mudou.
// 3. Roda `python -m flyvtuber <argumentos>` (sem argumentos = iniciar: cérebro, Warudo, painel).
//
// Atalhos úteis: arraste um .vrm em cima do FlyVTuber.exe para trocar de personagem.
// Compilar (Linux/Windows): veja launcher/build.sh.
package main

import (
	"bufio"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"unsafe"
)

func say(format string, a ...any) { fmt.Printf(format+"\n", a...) }

func pause() {
	fmt.Print("\nAperte Enter para fechar...")
	bufio.NewReader(os.Stdin).ReadString('\n')
}

func fail(format string, a ...any) {
	say("\n[ERRO] "+format, a...)
	pause()
	os.Exit(1)
}

func setupConsole() {
	if runtime.GOOS != "windows" {
		return
	}
	k := syscall.NewLazyDLL("kernel32.dll")
	k.NewProc("SetConsoleOutputCP").Call(65001)
	k.NewProc("SetConsoleCP").Call(65001)
	t, _ := syscall.UTF16PtrFromString("FlyVTuber — cérebro da mosca")
	k.NewProc("SetConsoleTitleW").Call(uintptr(unsafe.Pointer(t)))
}

func exists(p string) bool { _, err := os.Stat(p); return err == nil }

// findPython devolve o comando de um Python 3.11+ do sistema.
func findPython() []string {
	cands := [][]string{{"py", "-3.13"}, {"py", "-3.12"}, {"py", "-3.11"}, {"py", "-3"}, {"python"}, {"python3"}}
	for _, c := range cands {
		args := append(append([]string{}, c[1:]...), "-c", "import sys; print(sys.version_info >= (3, 11))")
		out, err := exec.Command(c[0], args...).Output()
		if err == nil && strings.TrimSpace(string(out)) == "True" {
			return c
		}
	}
	return nil
}

func run(dir string, env []string, name string, args ...string) int {
	cmd := exec.Command(name, args...)
	cmd.Dir = dir
	cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
	cmd.Env = append(os.Environ(), env...)
	if err := cmd.Run(); err != nil {
		if ee, ok := err.(*exec.ExitError); ok {
			return ee.ExitCode()
		}
		say("não consegui rodar %s: %v", name, err)
		return 1
	}
	return 0
}

func main() {
	setupConsole()
	exe, err := os.Executable()
	if err != nil {
		fail("%v", err)
	}
	root := filepath.Dir(exe)
	if !exists(filepath.Join(root, "flyvtuber", "__main__.py")) {
		fail("o FlyVTuber.exe precisa ficar na pasta do projeto (com a pasta flyvtuber ao lado).")
	}
	py := filepath.Join(root, ".venv", "Scripts", "python.exe")
	if runtime.GOOS != "windows" {
		py = filepath.Join(root, ".venv", "bin", "python")
	}
	env := []string{"PYTHONUTF8=1", "PYTHONIOENCODING=utf-8", "OMP_NUM_THREADS=2", "OPENBLAS_NUM_THREADS=2", "MKL_NUM_THREADS=2"}

	if !exists(py) {
		say("─────────────────────────────────────────────────────────────")
		say(" FlyVTuber — primeira vez: preparando tudo (5 a 10 minutos)")
		say("─────────────────────────────────────────────────────────────")
		base := findPython()
		if base == nil {
			say("Não achei o Python 3.11 ou mais novo.")
			say("Instale em https://www.python.org/downloads/ (marque \"Add python.exe to PATH\")")
			say("e abra o FlyVTuber.exe de novo.")
			exec.Command("cmd", "/c", "start", "https://www.python.org/downloads/").Start()
			pause()
			os.Exit(1)
		}
		say("[1/2] criando o ambiente Python (.venv) com %s ...", strings.Join(base, " "))
		if run(root, env, base[0], append(base[1:], "-m", "venv", filepath.Join(root, ".venv"))...) != 0 {
			fail("não consegui criar o .venv")
		}
	}

	req := filepath.Join(root, "requirements.txt")
	stamp := filepath.Join(root, ".venv", ".req_sha")
	if b, err := os.ReadFile(req); err == nil {
		sum := sha256.Sum256(b)
		want := hex.EncodeToString(sum[:])
		have, _ := os.ReadFile(stamp)
		if strings.TrimSpace(string(have)) != want {
			say("[2/2] instalando dependências (numpy, scipy, pandas, websockets) ...")
			if run(root, env, py, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", req) != 0 {
				fail("o pip falhou (veja acima). Confira a internet e tente de novo.")
			}
			os.WriteFile(stamp, []byte(want), 0o644)
		}
	}

	args := os.Args[1:]
	// arrastar um .vrm/.warudo em cima do exe = trocar de personagem
	if len(args) == 1 && (strings.HasSuffix(strings.ToLower(args[0]), ".vrm") || strings.HasSuffix(strings.ToLower(args[0]), ".warudo")) {
		args = []string{"personagem", args[0], "--reiniciar"}
	}
	code := run(root, env, py, append([]string{"-m", "flyvtuber"}, args...)...)
	if code != 0 {
		say("\nAlgo deu errado (código %d). Detalhes em logs\\flyvtuber.log", code)
		pause()
	}
	os.Exit(code)
}
