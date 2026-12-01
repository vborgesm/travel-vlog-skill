"""Etapa 2: decupagem tecnica.

Para cada clipe mede nitidez, exposicao, cor, movimento de camera, tremor, cortes de cena e
presenca de voz. Depois gera segmentos candidatos pontuados e folhas de contato por capitulo
para revisao visual pelo Claude.
"""
import argparse
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from common import (load_json, load_style, log, need_bin, project_dirs, save_json, tonemap_chain)


def frame_dims(clip, width):
    h = int(round(width * clip["height"] / clip["width"] / 2) * 2)
    return width, max(h, 2)


def read_frames(clip, sfps, width):
    w, h = frame_dims(clip, width)
    cmd = ["ffmpeg", "-v", "error", "-i", clip["path"], "-an",
           "-vf", f"fps={sfps},scale={w}:{h}:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    n = len(raw) // (w * h * 3)
    return np.frombuffer(raw[: n * w * h * 3], np.uint8).reshape(n, h, w, 3)


def read_audio(clip, sr=16000):
    if not clip["has_audio"]:
        return None
    cmd = ["ffmpeg", "-v", "error", "-i", clip["path"], "-vn", "-ac", "1", "-ar", str(sr),
           "-f", "f32le", "-"]
    raw = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    return np.frombuffer(raw, np.float32) if raw else None


def colorfulness(img):
    r, g, b = [img[..., i].astype(np.float32) for i in range(3)]
    rg, yb = np.abs(r - g), np.abs(0.5 * (r + g) - b)
    return float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))


def analyze_clip(clip, style):
    a = style["analysis"]
    sfps = a["sample_fps"]
    frames = read_frames(clip, sfps, a["analysis_width"])
    n = len(frames)
    if n == 0:
        return None
    sharp, bright, color, shifts, cuts = [], [], [], [(0.0, 0.0)], []
    prev_gray, prev_hist = None, None
    win = None
    for i, f in enumerate(frames):
        gray = cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)
        sharp.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))
        bright.append(float(gray.mean() / 255.0))
        color.append(colorfulness(f))
        hsv = cv2.cvtColor(f, cv2.COLOR_RGB2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [32, 16], [0, 180, 0, 256])
        cv2.normalize(hist, hist)
        g32 = gray.astype(np.float32)
        if prev_gray is not None:
            if win is None:
                win = cv2.createHanningWindow(g32.shape[::-1], cv2.CV_32F)
            (dx, dy), _ = cv2.phaseCorrelate(prev_gray, g32, win)
            shifts.append((dx, dy))
            if cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL) < 0.45:
                cuts.append(round(i / sfps, 2))
        prev_gray, prev_hist = g32, hist
    sh = np.array(shifts) / frames.shape[2]  # fracao da largura por amostra
    motion = np.hypot(sh[:, 0], sh[:, 1])
    # tremor = componente de alta frequencia do movimento (desvio do movimento suavizado)
    k = 5
    smooth = np.vstack([np.convolve(np.pad(sh[:, j], (k // 2, k // 2), mode="edge"),
                                    np.ones(k) / k, mode="valid") for j in range(2)]).T
    jitter = np.hypot(*(sh - smooth).T)

    voice = np.zeros(n)
    loud = np.zeros(n)
    audio = read_audio(clip)
    if audio is not None and len(audio):
        hop = int(16000 / sfps)
        for i in range(n):
            seg = audio[i * hop:(i + 1) * hop]
            if len(seg) < 256:
                continue
            rms = float(np.sqrt(np.mean(seg ** 2)) + 1e-9)
            loud[i] = 20 * np.log10(rms)
            spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
            freqs = np.fft.rfftfreq(len(seg), 1 / 16000)
            band = spec[(freqs > 250) & (freqs < 3400)].sum() / (spec.sum() + 1e-12)
            voice[i] = band
        floor = np.percentile(loud[loud < 0], 20) if np.any(loud < 0) else -60
        voice = ((voice > 0.62) & (loud > floor + 12)).astype(float)

    return {
        "id": clip["id"], "n": n, "sample_fps": sfps,
        "sharp": sharp, "bright": bright, "color": color,
        "motion": motion.round(5).tolist(), "jitter": jitter.round(5).tolist(),
        "voice": voice.tolist(), "loud_db": np.round(loud, 1).tolist(), "cuts": cuts,
    }


def pct_rank(values, ref):
    ref = np.sort(np.asarray(ref))
    return np.searchsorted(ref, values, side="right") / max(len(ref), 1)


def build_candidates(manifest, raws, style):
    e, a = style["edit"], style["analysis"]
    all_sharp = np.concatenate([r["sharp"] for r in raws.values()])
    all_color = np.concatenate([r["color"] for r in raws.values()])
    all_jit = np.concatenate([r["jitter"] for r in raws.values()])
    jit_ref = np.percentile(all_jit, 95) + 1e-6
    cands, clip_stats = [], {}
    for clip in manifest["clips"]:
        r = raws.get(clip["id"])
        if not r:
            continue
        sfps = r["sample_fps"]
        sp = pct_rank(r["sharp"], all_sharp)
        cp = pct_rank(r["color"], all_color)
        jit = np.clip(np.array(r["jitter"]) / jit_ref, 0, 1.5)
        br = np.array(r["bright"])
        expo = np.where((br < a["dark_threshold"]) | (br > a["bright_threshold"]), 0.0, 1.0)
        q = 0.45 * sp + 0.25 * cp + 0.20 * (1 - np.clip(jit, 0, 1)) + 0.10 * expo
        q = np.where(sp < a["min_sharpness_pct"], q * 0.5, q)
        voice = np.array(r["voice"])
        clip_stats[clip["id"]] = {"quality": round(float(q.mean()), 3),
                                  "voice_ratio": round(float(voice.mean()), 3),
                                  "shake": round(float(np.clip(jit, 0, 1).mean()), 3)}
        dur = clip["duration"]
        bounds = [0.0] + [c for c in r["cuts"] if 0.5 < c < dur - 0.5] + [dur]
        seg_no = 0
        for s0, s1 in zip(bounds[:-1], bounds[1:]):
            lo, hi = s0 + (0.4 if s0 == 0 else 0.1), s1 - (0.4 if s1 == dur else 0.1)
            span = hi - lo
            if span < e["broll_min_s"] * (e["slowmo_speed"] if clip["slowmo"] else 1):
                continue
            L = min(span, e["broll_max_s"] * (e["slowmo_speed"] if clip["slowmo"] else 1))
            # ate 3 janelas nao sobrepostas por cena
            taken = []
            for _ in range(3 if span > 3 * L else (2 if span > 2 * L else 1)):
                best, best_t = -1, None
                t = lo
                while t + L <= hi + 1e-6:
                    if all(t + L <= x0 or t >= x1 for x0, x1 in taken):
                        i0, i1 = int(t * sfps), max(int((t + L) * sfps), int(t * sfps) + 1)
                        sc = float(q[i0:i1].mean()) if i1 <= len(q) else -1
                        if sc > best:
                            best, best_t = sc, t
                    t += 0.25
                if best_t is None:
                    # tenta uma janela menor no maior espaco livre restante
                    edges = sorted([lo, hi] + [x for tk in taken for x in tk])
                    gaps = [(edges[g], edges[g + 1]) for g in range(0, len(edges) - 1, 2)]
                    g0, g1 = max(gaps, key=lambda g: g[1] - g[0])
                    min_len = e["broll_min_s"] * (e["slowmo_speed"] if clip["slowmo"] else 1)
                    if g1 - g0 < min_len:
                        break
                    i0, i1 = int(g0 * sfps), max(int(g1 * sfps), int(g0 * sfps) + 1)
                    best, best_t, L = float(q[i0:i1].mean()), g0, g1 - g0
                if best_t is None:
                    break
                taken.append((best_t, best_t + L))
                i0, i1 = int(best_t * sfps), max(int((best_t + L) * sfps), int(best_t * sfps) + 1)
                seg_no += 1
                if clip.get("favorite"):
                    best = min(1.0, best + 0.12)
                cands.append({
                    "id": f"{clip['id']}s{seg_no}", "clip": clip["id"],
                    "in": round(best_t, 2), "out": round(best_t + L, 2),
                    "score": round(best, 3),
                    "shake": round(float(np.clip(jit[i0:i1], 0, 1).mean()), 3),
                    "motion": round(float(np.mean(r["motion"][i0:i1])), 4),
                    "voice": round(float(voice[i0:i1].mean()), 2),
                    "brightness": round(float(br[i0:i1].mean()), 3),
                    "slowmo": clip["slowmo"], "orientation": clip["orientation"],
                })
    return cands, clip_stats


def grab_frame(clip, t, out, width=480):
    w = width
    h = int(round(w * clip["height"] / clip["width"] / 2) * 2)
    vf = f"scale={w}:{h}," + tonemap_chain(clip) if clip["hdr"] else f"scale={w}:{h}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", clip["path"],
                    "-frames:v", "1", "-vf", vf, "-q:v", "4", str(out)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def contact_sheets(manifest, cands, dirs, per_sheet=24, cols=6):
    from PIL import Image, ImageDraw, ImageFont
    clips = {c["id"]: c for c in manifest["clips"]}
    thumbs = dirs["sheets"] / "thumbs"
    thumbs.mkdir(exist_ok=True)
    jobs = []
    for cd in cands:
        out = thumbs / f"{cd['id']}.jpg"
        if not out.exists():
            jobs.append((clips[cd["clip"]], (cd["in"] + cd["out"]) / 2, out))
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda j: grab_frame(*j), jobs))
    try:
        font = ImageFont.load_default(size=18)
    except TypeError:
        font = ImageFont.load_default()
    sheets = []
    by_ch = {}
    clip_ch = {cid: ch["id"] for ch in manifest["chapters"] for cid in ch["clips"]}
    for cd in cands:
        by_ch.setdefault(clip_ch[cd["clip"]], []).append(cd)
    tw, th = 320, 180
    for ch_id, items in by_ch.items():
        for k in range(0, len(items), per_sheet):
            chunk = items[k:k + per_sheet]
            rows = (len(chunk) + cols - 1) // cols
            sheet = Image.new("RGB", (cols * tw, rows * (th + 26)), (18, 18, 18))
            d = ImageDraw.Draw(sheet)
            for i, cd in enumerate(chunk):
                x, y = (i % cols) * tw, (i // cols) * (th + 26)
                p = thumbs / f"{cd['id']}.jpg"
                if p.exists():
                    im = Image.open(p).convert("RGB")
                    im.thumbnail((tw - 4, th - 4))
                    sheet.paste(im, (x + (tw - im.width) // 2, y + (th - im.height) // 2))
                tag = f"{cd['id']}  q{cd['score']:.2f}" + ("  VOZ" if cd["voice"] > 0.4 else "") + \
                      ("  SLO" if cd["slowmo"] else "")
                d.text((x + 6, y + th + 3), tag, fill=(235, 235, 235), font=font)
            out = dirs["sheets"] / f"{ch_id}_{k // per_sheet + 1}.jpg"
            sheet.save(out, quality=82)
            sheets.append(str(out))
    return sheets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    need_bin("ffmpeg")
    style = load_style()
    proj = Path(args.project)
    dirs = project_dirs(proj)
    manifest = load_json(proj / "manifest.json")
    raws = {}
    todo = []
    for c in manifest["clips"]:
        cache = dirs["analysis"] / f"{c['id']}.json"
        cached = load_json(cache)
        if cached and cached.get("path") == c["path"]:
            raws[c["id"]] = cached
        else:
            todo.append(c)

    def work(c):
        r = analyze_clip(c, style)
        if r:
            r["path"] = c["path"]
            save_json(dirs["analysis"] / f"{c['id']}.json", r)
        return c["id"], r

    for i, (cid, r) in enumerate(ThreadPoolExecutor(args.workers).map(work, todo), 1):
        if r:
            raws[cid] = r
        log(f"Analisado {cid} ({i}/{len(todo)})")
    cands, stats = build_candidates(manifest, raws, style)
    save_json(proj / "candidates.json", {"candidates": cands, "clip_stats": stats})
    sheets = contact_sheets(manifest, cands, dirs)
    log(f"{len(cands)} segmentos candidatos; {len(sheets)} folhas de contato em {dirs['sheets']}")


if __name__ == "__main__":
    main()
