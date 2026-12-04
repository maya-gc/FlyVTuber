#!/bin/sh
# Compila o FlyVTuber.exe (Windows x64) a partir daqui, em qualquer sistema com Go 1.21+.
set -e
cd "$(dirname "$0")"
python3 mksyso.py flyvtuber.ico rsrc_windows_amd64.syso
[ -f go.mod ] || go mod init flyvtuber-launcher >/dev/null 2>&1
GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -ldflags "-s -w" -o ../FlyVTuber.exe .
echo "ok: ../FlyVTuber.exe"
