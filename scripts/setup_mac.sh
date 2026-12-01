#!/usr/bin/env bash
# Instala as dependencias locais da skill travel-vlog no macOS (executar uma unica vez).
set -euo pipefail

if ! command -v brew >/dev/null 2>&1; then
  echo "Homebrew nao encontrado. Instale em https://brew.sh e rode este script novamente."
  exit 1
fi

brew list ffmpeg >/dev/null 2>&1 || brew install ffmpeg
brew list python@3.12 >/dev/null 2>&1 || brew install python@3.12

VENV="$HOME/.travel-vlog-venv"
if [ ! -d "$VENV" ]; then
  "$(brew --prefix python@3.12)/bin/python3.12" -m venv "$VENV"
fi
"$VENV/bin/pip" install --upgrade pip -q
"$VENV/bin/pip" install -q numpy opencv-python-headless pillow osxphotos

# Transcricao local: mlx-whisper no Apple Silicon, faster-whisper em Intel
if [ "$(uname -m)" = "arm64" ]; then
  "$VENV/bin/pip" install -q mlx-whisper
else
  "$VENV/bin/pip" install -q faster-whisper
fi

echo
echo "Verificando filtros do ffmpeg:"
for f in zscale tonemap vidstabdetect drawtext lut3d loudnorm; do
  if ffmpeg -hide_banner -filters 2>/dev/null | grep -q " $f "; then echo "  ok  $f"; else echo "  --  $f (opcional, sera contornado)"; fi
done
echo
echo "Pronto. Interpretador da skill: $VENV/bin/python"
