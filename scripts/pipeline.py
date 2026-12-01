"""Orquestrador: executa todas as etapas em sequencia.

Uso:
  python3 pipeline.py <pasta_videos> <pasta_projeto> --title "Italia 2026" [--auto] [--draft]
  python3 pipeline.py <pasta_projeto> --album "Italia 2026" --title "Italia 2026" --resolution 4k --fps 60

Sem --auto, o pipeline para depois da decupagem para o Claude revisar as folhas de contato e
escrever os roteiros (edit_plan.json e reel_plan.json); depois rode com --render-only.
O render gera sempre os dois formatos: YouTube (16:9, 4K 60 fps) e Reels do Instagram (9:16, 4K 60 fps).
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def step(script, *args):
    print(f"\n=== {script} ===", flush=True)
    r = subprocess.run([sys.executable, str(HERE / script), *map(str, args)],
                       env={**os.environ, "PYTHONUTF8": "1"})
    if r.returncode != 0:
        sys.exit(f"Etapa {script} falhou.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+", help="[pasta_videos] pasta_projeto")
    ap.add_argument("--title", default=None)
    ap.add_argument("--auto", action="store_true", help="Gera o roteiro automaticamente e renderiza")
    ap.add_argument("--draft", action="store_true", help="Renderiza previa rapida em 720p")
    ap.add_argument("--render-only", action="store_true")
    ap.add_argument("--album", action="append", help="Album do app Fotos (em vez de pasta)")
    ap.add_argument("--from", dest="date_from", help="Data inicial no Fotos (AAAA-MM-DD)")
    ap.add_argument("--to", dest="date_to", help="Data final no Fotos (AAAA-MM-DD)")
    ap.add_argument("--resolution", default=None, help="4k, 1080p ou LxA")
    ap.add_argument("--fps", default=None, help="24, 30, 60, 59.94 ou auto")
    ap.add_argument("--subject-color", action="append",
                    help="Cor da roupa da pessoa-foco (ex.: verde-limao); ativa subject_track.py")
    args = ap.parse_args()
    args.footage, proj = (args.paths[0], Path(args.paths[1])) if len(args.paths) > 1 else (None, Path(args.paths[0]))
    if not args.render_only:
        if args.album or args.date_from:
            if sys.platform != "darwin":
                sys.exit("--album/--from leem o app Fotos, que so existe no macOS. Informe a pasta de videos.")
            args.footage = proj / "footage"
            extra = sum([["--album", a] for a in (args.album or [])], [])
            if args.date_from:
                extra += ["--from", args.date_from]
            if args.date_to:
                extra += ["--to", args.date_to]
            step("photos_import.py", args.footage, *extra)
        if not args.footage:
            sys.exit("Informe a pasta de videos ou --album/--from.")
        step("ingest.py", args.footage, proj)
        step("analyze.py", proj)
        if args.subject_color:
            step("subject_track.py", proj, *sum([["--color", c] for c in args.subject_color], []))
        step("transcribe.py", proj)
        if not args.auto:
            step("auto_plan.py", proj, "--out", "draft_plan.json", *(["--title", args.title] if args.title else []))
            print("\nDecupagem concluida. Revise sheets/, talks.json, draft_plan.json e draft_reel_plan.json "
                  "e salve edit_plan.json e reel_plan.json.")
            return
        step("auto_plan.py", proj, *(["--title", args.title] if args.title else []))
    rargs = (["--draft"] if args.draft else []) + (["--resolution", args.resolution] if args.resolution else []) \
        + (["--fps", args.fps] if args.fps else [])
    step("render.py", proj, *rargs)
    if (proj / "reel_plan.json").exists():
        step("render.py", proj, "--format", "reel", *(["--draft"] if args.draft else []))


if __name__ == "__main__":
    main()
