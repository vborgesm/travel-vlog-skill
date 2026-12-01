"""Etapa opcional: localiza a pessoa-foco do video pela cor da roupa.

Quando o usuario descreve o que vestia ("camiseta verde-limao", "jaqueta vermelha"), este script
amostra 1 quadro por segundo de cada clipe, mede a maior mancha continua daquela cor e o centro
horizontal dela e grava analysis/subject_track.json:

  {"colors": [...], "threshold": 0.002,
   "clips": {"c003": [{"t": 0, "frac": 0.003, "cx": 0.56, "present": true}, ...]},
   "runs": [{"clip": "c003", "in": 3, "out": 48, "cx": 0.56, "peak": 0.031}, ...]}

'frac' e a area da maior mancha (fracao do quadro): uma pessoa forma um bloco coeso, enquanto
folhagem, reflexos e madeira deixam pontos espalhados. Pixels da cor que ficam no mesmo lugar em
quase todos os quadros (placas, paredes) sao descartados antes da medida.

O auto_plan usa os trechos para priorizar a pessoa e o render usa 'cx' para centralizar o recorte
9:16 do Reels nela. As folhas analysis/subject_<clip>.jpg mostram cada quadro com a fracao medida
(verde = presente) e uma linha na posicao detectada, para o Claude conferir visualmente.

Uso: subject_track.py <projeto> --color lime [--color "dark green"] [--hsv 28,66,75,95]
"""
import argparse
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from common import load_json, log, project_dirs, run, save_json

# faixas em HSV do Pillow (0-255): (h_min, h_max, s_min, v_min, v_max)
COLORS = {
    "red": [(0, 10, 110, 80, 255), (245, 255, 110, 80, 255)],
    "orange": [(11, 24, 110, 90, 255)],
    "yellow": [(25, 42, 90, 100, 255)],
    "lime": [(26, 48, 90, 90, 255)],  # verde-limao/amarelo neon; folhagem ao sol 49-62, madeira 23-27
    "green": [(60, 110, 80, 60, 255)],
    "dark green": [(60, 115, 60, 25, 120)],
    "cyan": [(110, 135, 80, 70, 255)],
    "blue": [(135, 180, 90, 50, 255)],
    "purple": [(180, 215, 70, 50, 255)],
    "pink": [(215, 245, 70, 90, 255)],
    "white": [(0, 255, 0, 215, 255)],  # faixa de matiz completa = cor sem saturacao (ver mask_of)
}
ALIASES = {"verde-limao": "lime", "verde limao": "lime", "neon": "lime", "amarelo": "yellow",
           "vermelho": "red", "laranja": "orange", "verde": "green", "verde escuro": "dark green",
           "azul": "blue", "roxo": "purple", "rosa": "pink", "branco": "white", "ciano": "cyan"}


def color_ranges(colors, hsv):
    ranges = []
    for c in colors or []:
        key = ALIASES.get(c.lower(), c.lower())
        if key not in COLORS:
            raise SystemExit(f"Cor '{c}' desconhecida. Use: {', '.join(COLORS)} ou --hsv.")
        ranges += COLORS[key]
    if hsv:
        h0, h1, s0, v0 = map(int, hsv.split(","))
        ranges.append((h0, h1, s0, v0, 255))
    if not ranges:
        raise SystemExit("Informe --color ou --hsv.")
    return ranges


def mask_of(img, ranges):
    a = np.asarray(img.convert("HSV")).astype(np.int16)
    h, s, v = a[..., 0], a[..., 1], a[..., 2]
    m = np.zeros(h.shape, bool)
    for h0, h1, s0, v0, v1 in ranges:
        sat = (s >= s0) if h1 - h0 < 255 else (s <= 40)  # branco: pouca saturacao
        m |= (h >= h0) & (h <= h1) & sat & (v >= v0) & (v <= v1)
    return m


def extract_frames(clip, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    if not any(out_dir.glob("*.jpg")):
        run(["ffmpeg", "-v", "error", "-y", "-i", clip["path"], "-vf", "fps=1,scale=320:-2", "-q:v", "4",
             str(out_dir / "%04d.jpg")])
    return sorted(out_dir.glob("*.jpg"))


def runs_of(rows, cid, min_len=2):
    out, cur = [], None
    for r in rows + [{"t": None, "present": False}]:
        if r["present"]:
            cur = cur or {"clip": cid, "in": r["t"], "xs": [], "peak": 0.0}
            cur["out"] = r["t"] + 1
            if r["cx"] is not None:
                cur["xs"].append(r["cx"])
            cur["peak"] = max(cur["peak"], r["frac"])
        elif cur:
            if cur["out"] - cur["in"] >= min_len:
                cur["cx"] = round(float(np.median(cur["xs"])), 2) if cur["xs"] else 0.5
                cur["peak"] = round(cur["peak"], 4)
                del cur["xs"]
                out.append(cur)
            cur = None
    return out


def sheet(rows, frames, path, cid, cols=8):
    sel = list(zip(rows, frames))
    if len(sel) > 48:
        sel = sel[::2]
    ims = []
    for r, f in sel:
        im = Image.open(f).convert("RGB")
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, im.width, 15], fill=(0, 0, 0))
        d.text((3, 2), f"{cid} {r['t']}s {r['frac'] * 100:.1f}%", fill=(0, 255, 0) if r["present"] else (255, 90, 90))
        if r["present"] and r["cx"] is not None:
            x = r["cx"] * im.width
            d.line([x, 17, x, im.height], fill=(0, 255, 0), width=2)
        ims.append(im)
    if not ims:
        return
    w, h = max(i.width for i in ims), max(i.height for i in ims)
    out = Image.new("RGB", (cols * w, -(-len(ims) // cols) * h))
    for k, im in enumerate(ims):
        out.paste(im, ((k % cols) * w, (k // cols) * h))
    out.save(path, quality=80)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--color", action="append", help="Cor da roupa (lime, yellow, red, ... ou em portugues)")
    ap.add_argument("--hsv", default=None, help="Faixa propria: h_min,h_max,s_min,v_min (HSV 0-255 do Pillow)")
    ap.add_argument("--min-frac", type=float, default=0.003,
                    help="Area minima da mancha (fracao do quadro) para contar presenca")
    args = ap.parse_args()
    proj = Path(args.project)
    dirs = project_dirs(proj)
    manifest = load_json(proj / "manifest.json")
    ranges = color_ranges(args.color, args.hsv)

    data = {}
    for c in manifest["clips"]:
        frames = extract_frames(c, dirs["analysis"] / "frames1s" / c["id"])
        masks = [mask_of(Image.open(f), ranges) for f in frames]
        # objetos fixos da mesma cor (placas, pinturas) aparecem no mesmo lugar em quase todo quadro:
        # sao removidos para que fracao e centro reflitam so a pessoa
        if len(masks) >= 10 and len({m.shape for m in masks}) == 1:
            static = np.mean(masks, axis=0) > 0.9
            masks = [m & ~static for m in masks]
        # camera sendo pega ou girada: a imagem muda bruscamente de um segundo para o outro
        grays = [np.asarray(Image.open(f).convert("L"), dtype=np.float32) / 255 for f in frames]
        diffs = [0.0] + [float(np.abs(a - b).mean()) if a.shape == b.shape else 1.0
                         for a, b in zip(grays, grays[1:])]
        # pegar a camera: >=0.19 por 2 s ou mais; acao perto da lente (sled, chegada) fica abaixo disso
        jolt = max(0.19, 5 * float(np.median(diffs))) if len(diffs) > 2 else 1.0
        big = [d > jolt for d in diffs]
        shaky = [b and ((k > 0 and big[k - 1]) or (k + 1 < len(big) and big[k + 1])) for k, b in enumerate(big)]
        shaky = [s or (k + 1 < len(shaky) and shaky[k + 1]) for k, s in enumerate(shaky)]
        rows = []
        kernel = np.ones((3, 3), np.uint8)
        for k, m in enumerate(masks):
            m8 = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, kernel)
            n, _, stats, cents = cv2.connectedComponentsWithStats(m8, connectivity=8)
            if n > 1:
                b = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
                area, cx = stats[b, cv2.CC_STAT_AREA] / m.size, cents[b][0] / m.shape[1]
            else:
                area, cx = 0.0, None
            rows.append({"t": k, "frac": round(float(area), 4), "cx": None if cx is None else round(float(cx), 2),
                         "shaky": shaky[k]})
        data[c["id"]] = (rows, frames)

    # o fundo de alguns lugares tem manchas da cor (madeira, placas): o limiar acompanha o ruido
    # tipico do material todo (mediana global das maiores manchas), sem cair abaixo de --min-frac
    allf = [r["frac"] for rows, _ in data.values() for r in rows]
    thr = max(args.min_frac, 2 * float(np.median(allf)) if allf else 0)
    result = {"colors": args.color or [], "hsv": args.hsv, "threshold": round(thr, 4), "clips": {}, "runs": []}
    for cid, (rows, frames) in data.items():
        hit = [r["frac"] >= thr for r in rows]
        for k, r in enumerate(rows):  # falhas de ate 2 s (bola na frente, agachamento) nao quebram o trecho
            r["present"] = (hit[k] or (any(hit[max(0, k - 2):k]) and any(hit[k + 1:k + 3]))) and not r["shaky"]
        result["clips"][cid] = rows
        runs = runs_of(rows, cid)
        # objeto do cenario que fica sempre no mesmo ponto (nos quadros sem a pessoa a mancha ocupa
        # a mesma posicao): trechos centrados ali sao descartados
        bg = [r["cx"] for r in rows if not r["present"] and r["cx"] is not None]
        bx = float(np.median(bg)) if bg else 0.0
        if len(bg) >= 30 and np.mean([abs(x - bx) < 0.04 for x in bg]) >= 0.6:
            drop = [r for r in runs if abs(r["cx"] - bx) < 0.05]
            if drop:
                log(f"{cid}: {len(drop)} trecho(s) em x={bx:.2f} descartados (objeto fixo do cenario).")
            runs = [r for r in runs if r not in drop]
        result["runs"] += runs
        sheet(rows, frames, dirs["analysis"] / f"subject_{cid}.jpg", cid)
    save_json(dirs["analysis"] / "subject_track.json", result)
    total = sum(r["out"] - r["in"] for r in result["runs"])
    log(f"Pessoa-foco ({', '.join(args.color or [args.hsv])}): mancha minima {thr * 100:.2f}% do quadro, "
        f"{len(result['runs'])} trechos, {total} s no total.")
    for r in result["runs"]:
        log(f"  {r['clip']} {r['in']}-{r['out']} s  centro x={r['cx']}  pico {r['peak'] * 100:.1f}%")
    log(f"Confira as folhas em {dirs['analysis']}/subject_*.jpg")


if __name__ == "__main__":
    main()
