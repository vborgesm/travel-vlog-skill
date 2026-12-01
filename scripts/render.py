"""Etapa 5: renderiza edit_plan.json no video final.

Cada item vira um segmento intermediario (mesma resolucao, fps e audio), com conversao HDR->SDR,
enquadramento 16:9 (ou 2.39:1 a pedido), estabilizacao opcional, color grading, titulos, fades e mixagem.
Lettering so e desenhado sobre um take do contexto e com texto aprovado pelo usuario
(ver lettering_rules); ao final gera youtube_chapters.txt para a descricao do video.
Os segmentos sao cacheados por hash: ao ajustar o plano, so o que mudou e re-renderizado.
"""
import argparse
import hashlib
import json
import math
import shutil
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import (resolve_lut, find_font, has_filter, load_json, load_style, log, need_bin, project_dirs, run,
                    save_json, tonemap_chain, video_encoder_args)

AUDIO_ARGS = ["-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]


def out_format(manifest, style, draft):
    o = style["output"]
    if draft:
        W, H = (720, 1280) if o["aspect"] < 1 else (1280, 720)
    elif o["resolution"] == "auto":
        big = sum(max(c["width"], c["height"]) >= 3000 for c in manifest["clips"])
        W, H = (3840, 2160) if big >= len(manifest["clips"]) / 2 else (1920, 1080)
    else:
        W, H = map(int, str(o["resolution"]).lower().split("x"))
    fps = o["fps"]
    if fps == "auto":
        rates = [c["fps"] for c in manifest["clips"] if not c["slowmo"]] or [30]
        f = Counter(round(r, 2) for r in rates).most_common(1)[0][0]
        fps = {23.98: "24000/1001", 29.97: "30000/1001", 59.94: "60000/1001"}.get(f, str(int(round(f))))
    fps = {"23.976": "24000/1001", "29.97": "30000/1001", "59.94": "60000/1001"}.get(str(fps), str(fps))
    img_h = int(round(W / o["aspect"] / 2) * 2)
    if not o["letterbox_in_16x9"]:
        H = img_h
    return W, H, min(img_h, H), str(fps)


def spaced(text, style):
    t = style["titles"]
    s = text.upper() if t["uppercase"] else text
    if t["letter_spacing"] > 0:
        s = "  ".join(" ".join(list(w)) for w in s.split(" "))
    return s


def fps_value(fps):
    n, _, d = str(fps).partition("/")
    return float(n) / float(d or 1)


def slowmo_speed(speed, clip, fps):
    """Em saida de 60 fps, 120 fps de origem a 40% duplicaria quadros: limita a out_fps/src_fps."""
    if clip.get("slowmo") and speed < 1.0:
        return round(max(speed, fps_value(fps) / clip["fps"]), 4)
    return speed


def grade_chain(style, tag="g"):
    """Cadeia de cor: LUT -> look (eq, colorbalance, curves) -> halation -> nitidez -> vinheta -> grao.
    tag deixa os rotulos internos da halation unicos quando ha varias cadeias no mesmo grafo."""
    look = style["looks"][style["look"]]
    f = []
    if style.get("_lut_path"):  # resolvido em main() por resolve_lut (nome, pasta e intensidade)
        f.append(f"lut3d=file='{style['_lut_path']}':interp=tetrahedral")
    if look.get("eq"):
        f.append(f"eq={look['eq']}")
    if look.get("colorbalance"):
        f.append(f"colorbalance={look['colorbalance']}")
    if look.get("curves"):
        f.append(f"curves={look['curves']}")
    if look.get("halation"):
        # halation de pelicula: brilho avermelhado e difuso so em volta das altas luzes (lampadas,
        # janelas, reflexos), somado em modo screen. Feito em RGB para nao deslocar a cor.
        h = look["halation"]
        sig = max(6, int(h.get("radius", 0.012) * 3840))
        f.append(f"format=gbrp,split[ha{tag}][hb{tag}];"
                 f"[hb{tag}]curves=all='0/0 {h.get('threshold', 0.72):.2f}/0 1/1',gblur=sigma={sig},"
                 f"colorchannelmixer=rr=1:gg=0.35:bb=0.12[hc{tag}];"
                 f"[ha{tag}][hc{tag}]blend=all_mode=screen:all_opacity={h.get('opacity', 0.18):.2f}")
    if look.get("sharpen"):
        f.append(f"unsharp=5:5:{look['sharpen']}:5:5:0")
    if look.get("vignette"):
        f.append(f"vignette=angle=PI/{max(2.0, 6 - 4 * look['vignette']):.2f}")
    if look.get("grain"):
        f.append(f"noise=c0s={look['grain']}:c0f=t+u")
    return ",".join(f)


def fit_chain(label_in, label_out, clip, W, Hi, n, crop_x=0.5, dur=None, crop_y=0.5, zoom=1.0, rotate=0):
    """Enquadra no formato de saida (16:9 no YouTube, 9:16 no Reels). Verticais em quadro
    horizontal ganham fundo desfocado; horizontais em quadro vertical sao recortados, com o
    centro do recorte em crop_x (0 = esquerda, 1 = direita) para seguir o assunto. crop_x como
    lista [inicio, fim] faz um pan suave do recorte ao longo do plano (panoramas no Reels).
    crop_y faz o mesmo na vertical (0 = topo, 1 = base), util para 4:3 em 16:9 com rostos no alto.
    zoom > 1 aproxima o plano (punch-in de react/jump cut); crop_x/crop_y escolhem para onde.
    rotate (90/180/270, sentido horario) corrige a orientacao de clipes com metadado errado, como a
    camera virada de cabeca para baixo dentro da mochila."""
    rot = int(rotate or 0) % 360
    pre = {90: "transpose=1,", 180: "hflip,vflip,", 270: "transpose=2,"}.get(rot, "")
    if rot in (90, 270):
        clip = dict(clip, width=clip["height"], height=clip["width"],
                    orientation="portrait" if clip["width"] > clip["height"] else "landscape")
    # so material vertical de verdade ganha fundo desfocado; horizontais (16:9, 4:3 da DJI/GoPro)
    # sempre preenchem o quadro por recorte
    src_portrait = clip["orientation"] == "portrait" or clip["width"] < clip["height"]
    if src_portrait and W > Hi:
        return (f"[{label_in}]{pre}split=2[bg{n}][fg{n}];"
                f"[bg{n}]scale={W}:{Hi}:force_original_aspect_ratio=increase,crop={W}:{Hi},"
                f"boxblur=40:3,eq=brightness=-0.12:saturation=0.8[bgb{n}];"
                f"[fg{n}]scale=-2:{Hi}[fgs{n}];"
                f"[bgb{n}][fgs{n}]overlay=(W-w)/2:0,setsar=1[{label_out}]")
    if isinstance(crop_x, (list, tuple)) and dur:
        a, b = (min(1.0, max(0.0, float(v))) for v in crop_x)
        # easing seno (acelera e desacelera) para o pan nao parecer mecanico
        x = f"(iw-{W})*({a:.3f}+({b - a:.3f})*(1-cos(PI*min(1,t/{dur:.3f})))/2)"
    else:
        x = f"(iw-{W})*{min(1.0, max(0.0, float(crop_x[0] if isinstance(crop_x, (list, tuple)) else crop_x))):.3f}"
    z = max(1.0, float(zoom or 1.0))
    sw, sh = int(round(W * z / 2) * 2), int(round(Hi * z / 2) * 2)
    return (f"[{label_in}]{pre}scale={sw}:{sh}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={W}:{Hi}:'{x}':(ih-{Hi})*{min(1.0, max(0.0, float(crop_y))):.3f},setsar=1[{label_out}]")


def title_filters(title, start, end, W, H, style, font, tmpdir, key):
    if not title or not font:
        return []
    t = style["titles"]
    fade = 0.6
    alpha = (f"if(lt(t,{start}),0,if(lt(t,{start + fade}),(t-{start})/{fade},"
             f"if(lt(t,{end - fade}),1,if(lt(t,{end}),({end}-t)/{fade},0))))")
    out = []
    base = min(W, H)
    main_sz = int(base * t["main_size_ratio"])
    sub_sz = int(base * t["sub_size_ratio"])
    # lower_third: legenda informativa (lugar, distancia, horario) no terco inferior da imagem.
    # No vertical (Reels) fica a ~62% da altura, acima da area coberta pela legenda e botoes do app.
    off = 0
    if title.get("position") == "lower_third":
        off = 0.12 * H if H > W else 0.3 * min(H, W / style["output"]["aspect"])
    if off:
        main_sz, sub_sz = int(main_sz * 0.6), int(sub_sz * 0.85)
    # reduz a fonte quando o texto espacado nao cabe em 88% da largura (comum no Reels 9:16)
    from PIL import ImageFont
    fit = 1.0
    for txt, sz in ((title.get("text"), main_sz), (title.get("subtext"), sub_sz)):
        if txt:
            fit = min(fit, 0.88 * W / ImageFont.truetype(font, sz).getlength(spaced(txt, style)))
    main_sz, sub_sz = int(main_sz * fit), int(sub_sz * fit)
    lines = [(title.get("text"), main_sz, off - main_sz * 0.35), (title.get("subtext"), sub_sz, off + main_sz * 0.75)]
    if not has_filter("drawtext"):
        return title_overlay(lines, start, end, fade, W, H, style, font, tmpdir, key)
    for i, (txt, sz, dy) in enumerate(lines):
        if not txt:
            continue
        tf = Path(tmpdir) / f"{key}_{i}.txt"
        tf.write_text(spaced(txt, style), encoding="utf-8")
        out.append(f"drawtext=fontfile='{font}':textfile='{tf}':fontsize={sz}:fontcolor={t['color']}:"
                   f"x=(w-text_w)/2:y=(h-text_h)/2+{dy:.0f}:alpha='{alpha}':"
                   f"shadowcolor=black@0.35:shadowx=0:shadowy=2")
    return out


def title_overlay(lines, start, end, fade, W, H, style, font, tmpdir, key):
    """Fallback para ffmpeg sem drawtext (sem libfreetype): desenha o titulo em PNG com Pillow
    e sobrepoe com fade de alpha. Retorna um unico 'filtro' que abre um subgrafo na cadeia."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d, ds = ImageDraw.Draw(img), ImageDraw.Draw(shadow)
    for txt, sz, dy in lines:
        if not txt:
            continue
        f = ImageFont.truetype(font, sz)
        s = spaced(txt, style)
        l, tp, r, b = d.textbbox((0, 0), s, font=f)
        x, y = (W - (r - l)) / 2 - l, (H - (b - tp)) / 2 + dy - tp
        ds.text((x, y + max(1, sz // 20)), s, font=f, fill=(0, 0, 0, 170), stroke_width=max(1, sz // 12),
                stroke_fill=(0, 0, 0, 170))
        d.text((x, y), s, font=f, fill=style["titles"]["color"])
    # sombra suave e desfocada: mantem o texto legivel sobre ceu e paredes claras sem caixa de fundo
    shadow = shadow.filter(ImageFilter.GaussianBlur(max(2, min(W, H) // 90)))
    png = Path(tmpdir) / f"{key}_title.png"
    Image.alpha_composite(shadow, img).save(png)
    return [f"null[{key}in];movie='{png}',loop=loop=-1:size=1,setpts=N/TB/60,format=rgba,"
            f"fade=t=in:st={start}:d={fade}:alpha=1,fade=t=out:st={end - fade}:d={fade}:alpha=1[{key}tt];"
            f"[{key}in][{key}tt]overlay=shortest=1:eof_action=pass"]


_AUDIO_TRACK = {}


def audio_track(path):
    """Indice da primeira faixa de audio decodificavel. iPhones recentes gravam Audio Espacial
    (apple_apac, sem decoder no ffmpeg) como primeira faixa e uma copia AAC estereo depois."""
    if path not in _AUDIO_TRACK:
        info = json.loads(run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                               "stream=codec_name", "-of", "json", path], capture=True).stdout)
        names = [s.get("codec_name") for s in info.get("streams", [])]
        _AUDIO_TRACK[path] = next((i for i, n in enumerate(names) if n != "apple_apac"), 0)
    return _AUDIO_TRACK[path]


def keep_exprs(item):
    """Expressoes de selecao e de deslocamento de tempo para falas enxugadas (_keep, tighten.py).
    Video e audio usam o mesmo mapa de tempo, entao a sincronia labial nao escorrega."""
    keep = item.get("_keep")
    if not keep:
        return None
    rel = [(a - item["in"], b - item["in"]) for a, b in keep]
    sel = "+".join(f"between(t,{a:.4f},{b:.4f})" for a, b in rel)
    gaps = [rel[0][0]] + [rel[k][0] - rel[k - 1][1] for k in range(1, len(rel))]
    off = "+".join(f"gte(T,{a:.4f})*{g:.4f}" for (a, _), g in zip(rel, gaps))
    return sel, off, sum(b - a for a, b in rel)


def audio_chain(item, clip, L, style, idx):
    a = style["audio"]
    fi, fo, edge = item.get("fade_in", 0), item.get("fade_out", 0), a["edge_fade_s"]
    mode = item.get("audio", "ambient")
    if mode == "mute" or not clip or not clip["has_audio"]:
        src = f"anullsrc=r=48000:cl=stereo,atrim=0:{L:.3f}"
        return f"{src}[aout]", False
    ke = keep_exprs(item)
    head = f"aselect='{ke[0]}',asetpts='PTS-({ke[1]})/TB'" if ke else "asetpts=PTS-STARTPTS"
    f = [f"[{idx}:a:{audio_track(clip['path'])}]{head}", f"highpass=f={a['highpass_hz']}"]
    sp = item.get("speed", 1.0)
    if abs(sp - 1) > 1e-3:
        f.append(f"atempo={max(0.5, min(2.0, sp))}")
    if mode == "full" and a.get("talk_denoise") and has_filter("afftdn"):
        f.append("afftdn=nf=-25")
    f.append(f"volume={a['talk_db'] if mode == 'full' else a['broll_ambient_db']}dB")
    f.append("aformat=sample_rates=48000:channel_layouts=stereo")
    f.append(f"apad,atrim=0:{L:.3f}")
    f.append(f"afade=t=in:st=0:d={max(fi, edge):.3f}")
    f.append(f"afade=t=out:st={L - max(fo, edge):.3f}:d={max(fo, edge):.3f}")
    return ",".join(f) + "[aout]", True


def render_item(item, i, ctx):
    W, H, Hi, fps, style, clips, segdir, font = (ctx[k] for k in
                                                ("W", "H", "Hi", "fps", "style", "clips", "segdir", "font"))
    key = hashlib.sha1(json.dumps([item, W, H, fps, style], sort_keys=True, default=str).encode()).hexdigest()[:12]
    out = segdir / f"seg_{i:04d}_{key}.mov"
    if out.exists() and out.stat().st_size > 0:
        return out
    bar = (H - Hi) // 2
    pad = f"pad={W}:{H}:0:{bar}:black" if H > Hi else "null"
    grade = grade_chain(style)
    fi, fo = item.get("fade_in", 0), item.get("fade_out", 0)

    if item["type"] == "black":  # tela preta curta de finalizacao, sem texto
        L = float(item.get("duration", 1.0))
        graph = (f"color=black:s={W}x{H}:r={fps}:d={L:.3f},format=yuv420p[vout];"
                 f"anullsrc=r=48000:cl=stereo,atrim=0:{L:.3f}[aout]")
        run(["ffmpeg", "-v", "error", "-y", "-filter_complex", graph, "-map", "[vout]", "-map", "[aout]",
             "-t", f"{L:.3f}", "-r", fps] + video_encoder_args() + AUDIO_ARGS + [str(out)])
        return out

    if item["type"] == "still":
        return render_still(item, out, ctx)

    clip = clips[item["clip"]]
    sp = slowmo_speed(item.get("speed", 1.0), clip, fps)
    src_len = item["out"] - item["in"]
    L = src_len / sp
    inputs = ["-ss", f"{item['in']:.3f}", "-t", f"{src_len:.3f}", "-i", clip["path"]]
    ke = keep_exprs(item)
    if ke:  # fala enxugada: corta silencios/hesitacoes mantendo audio e video no mesmo mapa de tempo
        L = ke[2]
        tpts = f"select='{ke[0]}',setpts='PTS-({ke[1]})/TB'"
    else:
        tpts = f"setpts=(PTS-STARTPTS)/{sp}"
    pre = f"[0:v]{tonemap_chain(clip)},{tpts},fps={fps}[v0];" + \
          fit_chain("v0", "vfit", clip, W, Hi, 0, item.get("crop_x", 0.5), L, item.get("crop_y", 0.5), item.get("zoom", 1.0), item.get("rotate", 0))

    stab = ""
    if item.get("stabilize") and has_filter("vidstabdetect") and item["type"] == "shot":
        trf = segdir / f"seg_{i:04d}_{key}.trf"
        det = pre + f";[vfit]vidstabdetect=shakiness=6:accuracy=12:result='{trf}'[vd]"
        run(["ffmpeg", "-v", "error", "-y"] + inputs + ["-filter_complex", det, "-map", "[vd]", "-f", "null", "-"])
        sm = style["stabilize"]["smoothing"]
        stab = f"vidstabtransform=input='{trf}':smoothing={sm}:zoom=4:optzoom=0:interpol=bicubic,"

    # temperature: balanco de branco por plano (K; abaixo de 6500 aquece, acima esfria) para
    # igualar clipes gravados sob luzes diferentes antes do look
    temp = f"colortemperature=temperature={int(item['temperature'])}," if item.get("temperature") else ""
    graph = pre + f";[vfit]{stab}{temp}{grade or 'null'}[vg]"
    last = "vg"
    for j, cw in enumerate(item.get("cutaways", []) or [], 1):
        cclip = clips[cw["clip"]]
        csp = slowmo_speed(cw.get("speed", 1.0), cclip, fps)
        clen = cw["out"] - cw["in"]
        inputs += ["-ss", f"{cw['in']:.3f}", "-t", f"{clen:.3f}", "-i", cclip["path"]]
        graph += (f";[{j}:v]{tonemap_chain(cclip)},setpts=(PTS-STARTPTS)/{csp},fps={fps}[c{j}r];"
                  + fit_chain(f"c{j}r", f"c{j}f", cclip, W, Hi, j, cw.get("crop_x", 0.5), clen / csp, cw.get("crop_y", 0.5), cw.get("zoom", 1.0), cw.get("rotate", 0))
                  + f";[c{j}f]{grade_chain(style, f'c{j}') or 'null'},setpts=PTS+{cw.get('_at', cw['at'])}/TB[c{j}g];"
                  f"[{last}][c{j}g]overlay=eof_action=pass:repeatlast=0[o{j}]")
        last = f"o{j}"
    post = [pad, f"trim=0:{L:.3f}", "setpts=PTS-STARTPTS"]
    if item.get("title"):
        ts = float(item["title"].get("start", 0.6))
        te = min(L - 0.1, float(item["title"].get("end", ts + style["titles"]["chapter_title_s"])))
        post += title_filters(item["title"], ts, te, W, H, style, font, segdir, f"s{i}")
    if fi > 0:
        post.append(f"fade=t=in:st=0:d={fi:.3f}")
    if fo > 0:
        post.append(f"fade=t=out:st={L - fo:.3f}:d={fo:.3f}")
    post.append("format=yuv420p")
    graph += f";[{last}]" + ",".join(post) + "[vout]"
    achain, from_input = audio_chain(item, clip, L, style, 0)
    graph += ";" + achain
    cmd = (["ffmpeg", "-v", "error", "-y"] + inputs + ["-filter_complex", graph, "-map", "[vout]",
           "-map", "[aout]", "-t", f"{L:.3f}", "-r", fps] + video_encoder_args() + AUDIO_ARGS + [str(out)])
    run(cmd)
    return out


def render_still(item, out, ctx):
    """Foto em movimento (Ken Burns): zoom lento com easing, centrado em 'focus' (x, y de 0 a 1),
    recortada para preencher o quadro e com o mesmo look, lettering e fades dos outros planos."""
    from PIL import Image, ImageOps
    W, H, Hi, fps, style, segdir, font = (ctx[k] for k in ("W", "H", "Hi", "fps", "style", "segdir", "font"))
    src = Path(item["path"])
    if not src.is_absolute():
        src = ctx["project"] / src
    norm = segdir / f"{src.stem}_upright.jpg"  # aplica a orientacao EXIF antes do ffmpeg
    if not norm.exists():
        ImageOps.exif_transpose(Image.open(src)).convert("RGB").save(norm, quality=95)
    iw, ih = Image.open(norm).size
    L = float(item.get("duration", 3.5))
    z0, z1 = item.get("zoom", [1.0, 1.12])
    fx, fy = item.get("focus", [0.5, 0.5])
    # a foto e ampliada para 2x o quadro (folga de 1.5% contra arredondamento) e recortada no
    # formato; o zoompan aproxima com easing preso ao ponto de foco, sem tremer nem escorregar
    base = max(W / iw, Hi / ih) * 2 * 1.015
    n = max(2, int(round(L * fps_value(fps))))
    z = f"{z0}+({z1 - z0})*(1-cos(PI*min(1,on/{n - 1})))/2"
    temp = f"colortemperature=temperature={int(item['temperature'])}," if item.get("temperature") else ""
    vf = [f"scale={int(iw * base) // 2 * 2}:-2:flags=lanczos",
          f"crop={2 * W}:{2 * Hi}:(in_w-{2 * W})*{fx}:(in_h-{2 * Hi})*{fy}",
          f"zoompan=z='{z}':x='(iw-iw/zoom)*{fx}':y='(ih-ih/zoom)*{fy}':d=1:s={W}x{Hi}:fps={fps}", "setsar=1",
          temp + (grade_chain(style) or "null"),
          f"pad={W}:{H}:0:{(H - Hi) // 2}:black" if H > Hi else "null", f"trim=0:{L:.3f}", "setpts=PTS-STARTPTS"]
    if item.get("title"):
        ts = float(item["title"].get("start", 0.6))
        te = min(L - 0.1, float(item["title"].get("end", ts + style["titles"]["chapter_title_s"])))
        vf += title_filters(item["title"], ts, te, W, H, style, font, segdir, f"p{out.stem[-12:]}")
    if item.get("fade_in"):
        vf.append(f"fade=t=in:st=0:d={item['fade_in']:.3f}")
    if item.get("fade_out"):
        vf.append(f"fade=t=out:st={L - item['fade_out']:.3f}:d={item['fade_out']:.3f}")
    vf.append("format=yuv420p")
    graph = "[0:v]" + ",".join(vf) + f"[vout];anullsrc=r=48000:cl=stereo,atrim=0:{L:.3f}[aout]"
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", fps, "-t", f"{L:.3f}", "-i", str(norm),
         "-filter_complex", graph, "-map", "[vout]", "-map", "[aout]", "-t", f"{L:.3f}", "-r", fps]
        + video_encoder_args() + AUDIO_ARGS + [str(out)])
    return out


def qa_sheet(final, outdir, n=12, name="qa_contact_sheet.jpg"):
    from PIL import Image
    info = json.loads(run(["ffprobe", "-v", "error", "-show_format", "-print_format", "json", str(final)],
                          capture=True).stdout)
    dur = float(info["format"]["duration"])
    frames = []
    for k in range(n):
        t = dur * (k + 0.5) / n
        p = outdir / f"qa_{k:02d}.jpg"
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(final), "-frames:v", "1",
             "-vf", "scale='if(gt(iw,ih),480,270)':-2", str(p)])
        if p.exists():
            frames.append(Image.open(p))
    if not frames:
        return None
    w, h = frames[0].size
    cols = 4 if w > h else 6
    sheet = Image.new("RGB", (cols * w, math.ceil(len(frames) / cols) * h))
    for k, im in enumerate(frames):
        sheet.paste(im, ((k % cols) * w, (k // cols) * h))
        im.close()
    out = outdir / name
    sheet.save(out, quality=85)
    for p in outdir.glob("qa_[0-9]*.jpg"):
        p.unlink()
    return out


def subject_cx(track, clip_id, t0, t1):
    """Centro horizontal mediano da pessoa-foco entre t0 e t1 (segundos do clipe), ou None."""
    xs = [r["cx"] for r in track.get("clips", {}).get(clip_id, [])
          if r.get("present") and r.get("cx") is not None and t0 - 0.5 <= r["t"] <= t1 + 0.5]
    return round(sorted(xs)[len(xs) // 2], 3) if xs else None


def auto_crop(timeline, track):
    """No Reels, preenche crop_x dos planos (e cutaways) sem enquadramento manual com a posicao da
    pessoa-foco medida por subject_track.py. Antes do hash do segmento, para o cache acompanhar."""
    n = 0
    for it in timeline:
        if "clip" not in it:
            continue
        for r in [it] + list(it.get("cutaways") or []):
            if "crop_x" not in r:
                cx = subject_cx(track, r["clip"], r["in"], r["out"])
                if cx is not None:
                    r["crop_x"] = cx
                    n += 1
    return n


def lettering_rules(timeline):
    """Lettering nunca vai em tela preta e so entra com texto aprovado pelo usuario.
    Cartelas com 'background' viram um shot do contexto com o titulo por cima; sem fundo, saem.
    Titulos sem 'approved': true sao removidos (o Claude deve perguntar o texto antes)."""
    out = []
    for i, it in enumerate(timeline):
        if it.get("type") == "card":
            bg = it.get("background")
            if not bg:
                log(f"Item {i}: cartela em tela preta nao e permitida; informe 'background' com um take "
                    f"do contexto. Item ignorado.")
                continue
            it = {"type": "shot", "role": "lettering", "source": bg.get("source", bg["clip"]),
                  "clip": bg["clip"], "in": bg["in"], "out": bg["out"], "speed": bg.get("speed", 1.0),
                  "audio": bg.get("audio", "ambient"), "stabilize": bg.get("stabilize", False),
                  "fade_in": it.get("fade_in", 0), "fade_out": it.get("fade_out", 0),
                  "chapter": it.get("chapter"),
                  "title": {"text": it.get("text"), "subtext": it.get("subtext"),
                            "position": it.get("position", "center"), "approved": it.get("approved", False)}}
        if it.get("title") and not it["title"].get("approved"):
            log(f"Item {i}: lettering '{it['title'].get('text')}' sem aprovacao do usuario; omitido.")
            it = dict(it, title=None)
        out.append(it)
    return out


def youtube_chapters(timeline, durations, path, min_s=10.0):
    """Gera os timestamps de capitulos para a descricao do YouTube a partir de 'chapter' nos itens.
    Regras do YouTube: primeiro em 0:00, no minimo 3 capitulos, cada um com 10 s ou mais."""
    marks, t = [], 0.0
    for it, d in zip(timeline, durations):
        if it.get("chapter"):
            marks.append([t, it["chapter"]])
        t += d
    if not marks:
        return None
    if 0 < marks[0][0] < min_s:  # abertura curta (take do titulo): o 1o capitulo comeca em 0:00
        marks[0][0] = 0.0
    if marks[0][0] > 0:
        marks.insert(0, [0.0, "Intro"])
    marks[0][0] = 0.0
    ends = [m[0] for m in marks[1:]] + [t]
    merged = []
    for (s, name), e in zip(marks, ends):
        if merged and e - s < min_s:
            continue
        merged.append((s, name))
    if len(merged) < 3:
        log("Capitulos do YouTube: menos de 3 capitulos com 10 s ou mais; arquivo nao gerado.")
        return None
    fmt = lambda s: f"{int(s // 60)}:{int(s % 60):02d}"
    Path(path).write_text("".join(f"{fmt(s)} {n}\n" for s, n in merged), encoding="utf-8")
    return path


def seg_duration(path):
    return float(json.loads(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json",
                                 str(path)], capture=True).stdout)["format"]["duration"])


def validate(timeline, clips):
    """Corrige limites fora do clipe e descarta itens invalidos, avisando no log."""
    ok = []
    for i, it in enumerate(lettering_rules(timeline)):
        if it.get("type") == "black":
            ok.append(it)
            continue
        if it.get("type") == "still":
            if not it.get("path"):
                log(f"Item {i}: foto sem 'path'; item ignorado.")
            else:
                ok.append(it)
            continue
        refs = [it] + list(it.get("cutaways") or [])
        bad = False
        for r in refs:
            c = clips.get(r.get("clip"))
            if not c:
                log(f"Item {i}: clipe '{r.get('clip')}' inexistente; item ignorado.")
                bad = True
                break
            r["in"] = max(0.0, float(r["in"]))
            r["out"] = min(float(r["out"]), c["duration"] - 0.05)
            if r["out"] - r["in"] < 0.3:
                log(f"Item {i}: intervalo invalido em {r['clip']}; item ignorado.")
                bad = True
                break
        if not bad:
            ok.append(it)
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--format", choices=["youtube", "reel"], default="youtube",
                    help="youtube: 16:9 cheio (edit_plan.json); reel: 9:16 Instagram (reel_plan.json)")
    ap.add_argument("--plan", default=None)
    ap.add_argument("--draft", action="store_true", help="Previa rapida em 720p")
    ap.add_argument("--name", default=None, help="Nome do arquivo final (sem extensao)")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--resolution", default=None, help="4k, 1080p ou LxA (ex.: 3840x2160)")
    ap.add_argument("--fps", default=None, help="24, 25, 30, 50, 60, 29.97, 59.94 ou auto")
    args = ap.parse_args()
    need_bin("ffmpeg")
    proj = Path(args.project)
    dirs = project_dirs(proj)
    reel = args.format == "reel"
    plan = load_json(proj / (args.plan or ("reel_plan.json" if reel else "edit_plan.json")))
    style = load_style(plan.get("style_overrides"))
    if reel:
        r = style["reel"]
        style["output"].update(aspect=r["aspect"], letterbox_in_16x9=False, resolution=r["resolution"], fps=r["fps"])
    manifest = load_json(proj / "manifest.json")
    if args.resolution:
        style["output"]["resolution"] = {"4k": "3840x2160", "1080p": "1920x1080"}.get(args.resolution.lower(), args.resolution)
    if args.fps:
        style["output"]["fps"] = args.fps
    W, H, Hi, fps = out_format(manifest, style, args.draft)
    if args.draft and str(fps) in ("60", "60000/1001", "50"):
        fps = "30" if fps == "60" else ("30000/1001" if fps == "60000/1001" else "25")
    style["_lut_path"] = resolve_lut(style, dirs["analysis"] / "luts")
    if style["_lut_path"]:
        log(f"LUT: {Path(style['_lut_path']).name}")
    font = find_font(style)
    if not font:
        log("Aviso: nenhuma fonte encontrada; titulos serao omitidos.")
    segdir = dirs["segments"] / (("reel_" if reel else "") + ("draft" if args.draft else "full"))
    segdir.mkdir(parents=True, exist_ok=True)
    ctx = {"W": W, "H": H, "Hi": Hi, "fps": fps, "style": style, "font": font, "segdir": segdir, "project": proj,
           "clips": {c["id"]: c for c in manifest["clips"]}}
    tl = validate(plan["timeline"], ctx["clips"])
    from tighten import apply_to_timeline
    nt, saved = apply_to_timeline(tl, load_json(proj / "transcripts.json", {}), style["edit"],
                                  lambda cid: fps_value(ctx["clips"][cid].get("fps") or 24))
    if nt:
        log(f"Falas enxugadas: {nt} item(ns), {saved:.1f}s de silencios/hesitacoes cortados.")
    track = load_json(dirs["analysis"] / "subject_track.json")
    if reel and track:
        n = auto_crop(tl, track)
        if n:
            log(f"Recorte 9:16 centralizado na pessoa-foco em {n} plano(s) (subject_track.json).")
    log(f"Renderizando {len(tl)} itens em {W}x{H} ({fps} fps), look '{style['look']}'.")

    def job(a):
        i, item = a
        try:
            return render_item(item, i, ctx)
        except Exception as e:
            log(f"Item {i} ({item.get('source', item['type'])}) falhou e sera ignorado: {str(e)[:300]}")
            return None

    with ThreadPoolExecutor(args.workers) as ex:
        segs = list(ex.map(job, enumerate(tl)))
    kept = [(it, s) for it, s in zip(tl, segs) if s]
    segs = [s for _, s in kept]
    yt = style.get("youtube", {})
    chapters = None
    if yt.get("chapters", True) and not reel:
        chapters = youtube_chapters([it for it, _ in kept], [seg_duration(s) for s in segs],
                                    dirs["output"] / "youtube_chapters.txt", yt.get("chapter_min_s", 10))
    lst = segdir / "concat.txt"
    lst.write_text("".join(f"file '{s.resolve()}'\n" for s in segs), encoding="utf-8")
    joined = segdir / "joined.mov"
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(joined)])
    name = args.name or ("".join(ch for ch in plan.get("title", "vlog") if ch.isalnum() or ch in " -_").strip()
                         .replace(" ", "_") or "vlog")
    final = dirs["output"] / f"{name}{'_reel' if reel else ''}{'_preview' if args.draft else ''}.mp4"
    lufs = style["output"]["loudness_lufs"]
    run(["ffmpeg", "-v", "error", "-y", "-i", str(joined)]
        + video_encoder_args(final=True, quality="draft" if args.draft else style["output"]["quality"])
        + ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-af", f"loudnorm=I={lufs}:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
           "-movflags", "+faststart", str(final)])
    joined.unlink(missing_ok=True)
    qa = qa_sheet(final, dirs["output"], name="qa_reel_sheet.jpg" if reel else "qa_contact_sheet.jpg")
    save_json(dirs["output"] / ("render_report_reel.json" if reel else "render_report.json"),
              {"final": str(final), "segments": len(segs), "skipped": len(tl) - len(segs),
               "resolution": f"{W}x{H}", "fps": fps, "qa_sheet": str(qa) if qa else None,
               "youtube_chapters": str(chapters) if chapters else None})
    log(f"Video final: {final}")
    if chapters:
        log(f"Capitulos do YouTube: {chapters}")
    if qa:
        log(f"Folha de QA: {qa}")


if __name__ == "__main__":
    main()
