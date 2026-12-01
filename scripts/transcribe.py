"""Etapa 3: transcricao local das falas (mlx-whisper no Apple Silicon ou faster-whisper).

Gera transcripts.json e talks.json (trechos de fala para camera, com inicio/fim limpos).
Nenhum audio sai do computador.
"""
import argparse
import os
import subprocess
import tempfile
import wave
from pathlib import Path

from common import SETUP, load_json, load_style, log, save_json


# prompt com hesitacoes faz o Whisper transcrever "eh", "hmm" etc. em vez de omiti-los, o que
# permite ao tighten.py localizar e cortar esses trechos (as palavras vem com tempo de inicio/fim)
FILLER_PROMPT = "Ahn... eh, então, hmm, é... tipo, né? Ééé, hum, aí, bom."


def load_backend(model_size):
    try:
        import mlx_whisper  # Apple Silicon

        repo = {"tiny": "mlx-community/whisper-tiny", "base": "mlx-community/whisper-base-mlx",
                "small": "mlx-community/whisper-small-mlx",
                "medium": "mlx-community/whisper-medium-mlx",
                "large": "mlx-community/whisper-large-v3-turbo"}.get(model_size, model_size)

        def run(wav, lang):
            out = mlx_whisper.transcribe(wav, path_or_hf_repo=repo, language=lang,
                                         condition_on_previous_text=False, word_timestamps=True,
                                         initial_prompt=FILLER_PROMPT)
            return [(s["start"], s["end"], s["text"].strip(), s.get("no_speech_prob", 0),
                     s.get("compression_ratio", 1.0),
                     [[w["word"].strip(), round(w["start"], 2), round(w["end"], 2)] for w in s.get("words", [])])
                    for s in out["segments"]]
        return "mlx-whisper", run
    except ImportError:
        pass
    try:
        import numpy as np
        from faster_whisper import WhisperModel

        state = {"model": None}

        def transcribe(wav, lang, device):
            if state["model"] is None:
                state["model"] = WhisperModel(model_size, device=device, compute_type="int8")
            with wave.open(wav, "rb") as w:  # WAV ja vem mono 16 kHz; evita depender da versao do PyAV
                audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
            segs, _ = state["model"].transcribe(audio, language=lang, vad_filter=True, word_timestamps=True,
                                                initial_prompt=FILLER_PROMPT)
            return list(segs)

        def run(wav, lang):
            try:
                segs = transcribe(wav, lang, "auto")
            except (RuntimeError, OSError, ValueError) as e:  # placa NVIDIA sem as bibliotecas CUDA
                log(f"Whisper na placa falhou; usando a CPU. {str(e)[:120]}")
                state["model"] = None
                segs = transcribe(wav, lang, "cpu")
            return [(s.start, s.end, s.text.strip(), s.no_speech_prob, s.compression_ratio,
                     [[w.word.strip(), round(w.start, 2), round(w.end, 2)] for w in (s.words or [])])
                    for s in segs]
        return "faster-whisper", run
    except ImportError:
        return None, None


def plausible(text, compression_ratio):
    """Descarta alucinacoes comuns do Whisper sobre musica ou ruido: texto muito repetitivo
    ("que e que e que e...") ou com taxa de compressao alta (mesmo criterio do Whisper)."""
    words = text.lower().split()
    if compression_ratio > 2.4:
        return False
    return len(words) < 8 or len(set(words)) / len(words) >= 0.35


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    args = ap.parse_args()
    style = load_style()
    cfg, e = style["transcription"], style["edit"]
    proj = Path(args.project)
    manifest = load_json(proj / "manifest.json")
    cands = load_json(proj / "candidates.json", {"clip_stats": {}})
    transcripts = load_json(proj / "transcripts.json", {})
    if not cfg["enabled"]:
        log("Transcricao desativada em style.json.")
        save_json(proj / "talks.json", [])
        return
    name, run = load_backend(cfg["model"])
    if run is None:
        log("Nenhum backend Whisper instalado; seguindo sem transcricao (" + SETUP + " instala).")
        save_json(proj / "talks.json", [])
        return
    log(f"Transcrevendo com {name} ({cfg['model']}).")
    for c in manifest["clips"]:
        if c["id"] in transcripts or not c["has_audio"] or c["slowmo"]:
            continue
        # selfies e falas curtas (ate 30 s) sempre sao transcritas: a deteccao de voz da decupagem
        # falha quando ha musica ou barulho de academia por baixo da fala
        if c["duration"] > 30 and cands["clip_stats"].get(c["id"], {}).get("voice_ratio", 1) < 0.05:
            transcripts[c["id"]] = []
            continue
        with tempfile.TemporaryDirectory() as tmp:  # no Windows um arquivo aberto nao pode ser regravado
            wav = os.path.join(tmp, "audio.wav")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", c["path"], "-vn", "-ac", "1",
                            "-ar", "16000", wav], check=True, stdin=subprocess.DEVNULL)
            segs = run(wav, cfg["language"])
        transcripts[c["id"]] = [{"start": round(s, 2), "end": round(t, 2), "text": x, "words": w}
                                for s, t, x, nsp, cr, w in segs if x and nsp < 0.6 and plausible(x, cr)]
        save_json(proj / "transcripts.json", transcripts)
        log(f"{c['id']}: {len(transcripts[c['id']])} falas")
    save_json(proj / "transcripts.json", transcripts)

    talks = []
    for c in manifest["clips"]:
        segs = transcripts.get(c["id"], [])
        groups = []
        for s in segs:
            if groups and s["start"] - groups[-1]["end"] < 1.2:
                groups[-1]["end"] = s["end"]
                groups[-1]["text"] += " " + s["text"]
            else:
                groups.append(dict(s))
        for g in groups:
            t0 = max(0.0, g["start"] - e["talk_pad_s"])
            t1 = min(c["duration"], g["end"] + e["talk_pad_s"])
            if t1 - t0 >= e["talk_min_s"] and len(g["text"].split()) >= 4:
                talks.append({"id": f"{c['id']}t{len(talks) + 1}", "clip": c["id"],
                              "in": round(t0, 2), "out": round(min(t1, t0 + e["talk_max_s"]), 2),
                              "text": g["text"].strip()})
    save_json(proj / "talks.json", talks)
    log(f"{len(talks)} trechos de fala identificados.")


if __name__ == "__main__":
    main()
