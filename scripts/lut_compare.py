"""Folha de comparacao (opcional): aplica cada arquivo .cube do usuario (style.json > lut_dir) e
do pacote da skill (luts/) a quadros representativos do projeto, com o look escolhido por cima. Ver README.md.

Gera analysis/lut_compare.jpg (colunas = arquivos, linhas = quadros; a primeira coluna e o original).

Uso: lut_compare.py <projeto> [--variant TEXTO] [--strength 0.8] [--look natural] [--frames 3]
"""
import argparse
import json
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from common import PACK_DIR, filter_path, load_json, load_style, log, project_dirs, resolve_lut, run, tonemap_chain


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--variant", default="", help="so arquivos cujo nome contem este texto")
    ap.add_argument("--strength", type=float, default=None)
    ap.add_argument("--look", default="natural")
    ap.add_argument("--frames", type=int, default=3)
    args = ap.parse_args()
    proj = Path(args.project)
    dirs = project_dirs(proj)
    style = load_style()
    lut_dir = Path(style["lut_dir"]).expanduser()
    found = {}
    for d in (PACK_DIR, lut_dir):  # os do usuario substituem os do pacote com o mesmo nome
        for p in d.glob("*.cube"):
            if args.variant.lower() in p.stem.lower():
                found[p.stem.lower()] = p
    luts = sorted(found.values(), key=lambda p: (p.parent != PACK_DIR, p.stem.lower()))
    if not luts:
        raise SystemExit(f"Nenhum arquivo .cube em {lut_dir} nem em {PACK_DIR}" + (f" com '{args.variant}' no nome" if args.variant else "") + ".")
    manifest = load_json(proj / "manifest.json")
    cands = load_json(proj / "candidates.json", {"candidates": []})["candidates"]
    clips = {c["id"]: c for c in manifest["clips"]}
    best = sorted(cands, key=lambda c: -c["score"])
    picks, used = [], set()
    for c in best:  # quadros de clipes diferentes, os de melhor nota
        if c["clip"] not in used:
            used.add(c["clip"])
            picks.append((c["clip"], (c["in"] + c["out"]) / 2))
        if len(picks) >= args.frames:
            break
    if not picks:
        picks = [(c["id"], c["duration"] / 2) for c in manifest["clips"][: args.frames]]

    tmp = Path(tempfile.mkdtemp(dir=dirs["analysis"]))
    cols = [("ORIGINAL", None)] + [(p.stem, p) for p in luts]
    tiles = []
    for cid, t in picks:
        clip = clips[cid]
        row = []
        for name, lut in cols:
            st = json.loads(json.dumps(style))
            st["look"] = args.look
            st["lut_file"] = str(lut) if lut else None
            st["lut"] = None
            if args.strength is not None:
                st["lut_strength"] = args.strength
            path = resolve_lut(st, dirs["analysis"] / "luts") if lut else None
            vf = f"{tonemap_chain(clip)},scale=360:-2"
            if path:
                vf += f",lut3d=file={filter_path(path)}:interp=tetrahedral"
            look = st["looks"][args.look]
            for k in ("eq", "colorbalance", "curves"):
                if look.get(k):
                    vf += f",{k}={look[k]}"
            out = tmp / f"{cid}_{len(row)}.jpg"
            run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", clip["path"], "-frames:v", "1",
                 "-vf", vf, str(out)])
            im = Image.open(out).convert("RGB")
            d = ImageDraw.Draw(im)
            d.rectangle([0, 0, im.width, 16], fill=(0, 0, 0))
            d.text((4, 2), f"{name}  {cid}", fill=(255, 255, 0))
            row.append(im)
        tiles.append(row)
    w = max(i.width for r in tiles for i in r)
    h = max(i.height for r in tiles for i in r)
    sheet = Image.new("RGB", (w * len(cols), h * len(tiles)))
    for y, r in enumerate(tiles):
        for x, im in enumerate(r):
            sheet.paste(im, (x * w, y * h))
    dest = dirs["analysis"] / "lut_compare.jpg"
    sheet.save(dest, quality=85)
    for f in tmp.glob("*"):
        f.unlink()
    tmp.rmdir()
    log(f"{len(luts)} LUTs comparados em {dest}")


if __name__ == "__main__":
    main()
