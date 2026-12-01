#!/usr/bin/env bash
# Instala as dependencias locais da skill travel-vlog no Linux (executar uma unica vez).
set -euo pipefail

SUDO=""
if [ "$(id -u)" -ne 0 ]; then SUDO="sudo"; fi

if ! command -v ffmpeg >/dev/null 2>&1 || ! python3 -c 'import venv, ensurepip' >/dev/null 2>&1 \
   || ! command -v fc-match >/dev/null 2>&1; then
  echo "Instalando ffmpeg, Python e fontes pelo gerenciador de pacotes (pode pedir a sua senha)."
  if command -v apt-get >/dev/null 2>&1; then
    $SUDO apt-get update -q
    $SUDO apt-get install -y -q ffmpeg python3 python3-venv python3-pip fontconfig fonts-dejavu-core
  elif command -v dnf >/dev/null 2>&1; then
    $SUDO dnf install -y python3 python3-pip fontconfig dejavu-sans-fonts
    command -v ffmpeg >/dev/null 2>&1 || $SUDO dnf install -y ffmpeg || $SUDO dnf install -y ffmpeg-free
  elif command -v pacman >/dev/null 2>&1; then
    $SUDO pacman -Sy --needed --noconfirm ffmpeg python python-pip fontconfig ttf-dejavu
  elif command -v zypper >/dev/null 2>&1; then
    $SUDO zypper --non-interactive install ffmpeg python3 python3-pip fontconfig dejavu-fonts
  else
    echo "Gerenciador de pacotes nao reconhecido. Instale ffmpeg, python3 (com venv) e fontconfig e rode de novo."
    exit 1
  fi
fi

if ! ffmpeg -hide_banner -encoders 2>/dev/null | grep " libx264 " >/dev/null; then
  echo "Este ffmpeg nao tem libx264. No Fedora, instale a versao completa pelo RPM Fusion e rode de novo:"
  echo '  sudo dnf install -y "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm"'
  echo '  sudo dnf install -y ffmpeg --allowerasing'
  exit 1
fi

VENV="$HOME/.travel-vlog-venv"
if [ ! -x "$VENV/bin/python" ]; then
  PYBIN=""
  for c in python3 python3.12 python3.13 python3.11 python3.10; do
    if command -v "$c" >/dev/null 2>&1 && \
       "$c" -c 'import sys, venv, ensurepip; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 13))' >/dev/null 2>&1; then
      PYBIN="$c"; break
    fi
  done
  if [ -n "$PYBIN" ]; then
    "$PYBIN" -m venv "$VENV"
  else
    echo "O Python do sistema nao serve para o Whisper (precisa ser 3.10 a 3.13). Baixando um Python 3.12 isolado com o uv."
    TMPV="$(mktemp -d)"
    python3 -m venv "$TMPV"
    "$TMPV/bin/pip" install -q uv
    "$TMPV/bin/uv" venv --seed --python 3.12 "$VENV"
    rm -rf "$TMPV"
  fi
fi
"$VENV/bin/pip" install --upgrade pip -q
"$VENV/bin/pip" install -q numpy opencv-python-headless pillow faster-whisper

echo
echo "Verificando filtros do ffmpeg:"
for f in zscale tonemap vidstabdetect lut3d loudnorm; do
  if ffmpeg -hide_banner -filters 2>/dev/null | grep " $f " >/dev/null; then echo "  ok  $f"; else echo "  --  $f (opcional, sera contornado)"; fi
done
echo
echo "Pronto. Interpretador da skill: $VENV/bin/python"
