"""Utilitarios compartilhados do pipeline travel-vlog."""
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

VIDEO_EXT = {".mov", ".mp4", ".m4v"}
SKILL_DIR = Path(__file__).resolve().parent.parent
PACK_DIR = SKILL_DIR / "luts"  # pacote de LUTs livre (CC0) que acompanha a skill
IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"
SETUP = "setup_windows.ps1" if IS_WINDOWS else ("setup_mac.sh" if IS_MAC else "setup_linux.sh")

for _s in (sys.stdout, sys.stderr):  # acentos e nomes de arquivo no terminal do Windows
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

if IS_WINDOWS and not shutil.which("ffmpeg"):  # winget recem-instalado ainda fora do PATH do app
    _links = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links"
    if _links.is_dir():
        os.environ["PATH"] = f"{_links}{os.pathsep}{os.environ.get('PATH', '')}"


def log(msg):
    print(f"[travel-vlog] {msg}", flush=True)


def run(cmd, check=True, capture=False):
    res = subprocess.run(cmd, stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                         stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                         **({"encoding": "utf-8", "errors": "replace"} if capture else {}))
    if check and res.returncode != 0:
        err = res.stderr if isinstance(res.stderr, str) else res.stderr.decode("utf-8", "ignore")
        raise RuntimeError(f"Falha ao executar: {' '.join(map(str, cmd))[:400]}\n{err[-2000:]}")
    return res


def need_bin(name):
    if not shutil.which(name):
        sys.exit(f"'{name}' nao encontrado. Execute scripts/{SETUP} primeiro.")


def load_json(p, default=None):
    p = Path(p)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def save_json(p, data):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_style(overrides=None):
    style = load_json(SKILL_DIR / "config" / "style.json")
    if overrides:
        deep_update(style, overrides)
    return style


def deep_update(base, upd):
    for k, v in upd.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            deep_update(base[k], v)
        else:
            base[k] = v
    return base


def ffprobe(path):
    res = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format",
               "-show_streams", str(path)], capture=True)
    return json.loads(res.stdout)


@lru_cache(maxsize=None)
def ffmpeg_filters():
    res = run(["ffmpeg", "-hide_banner", "-filters"], capture=True)
    names = set()
    for line in res.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and re.match(r"^[.A-Z|]{3}$", parts[0]):
            names.add(parts[1])
    return names


@lru_cache(maxsize=None)
def ffmpeg_encoders():
    res = run(["ffmpeg", "-hide_banner", "-encoders"], capture=True)
    return {l.split()[1] for l in res.stdout.splitlines() if len(l.split()) > 1 and l.startswith(" V")}


def has_filter(name):
    return name in ffmpeg_filters()


def _encoder_works(args):
    """O ffmpeg lista encoders de placa que o computador pode nao ter: testa com um video minusculo."""
    r = run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=640x360:r=24:d=0.2", *args,
             "-f", "null", "-"], check=False)
    return r.returncode == 0


def _software_final(quality):
    if "libx265" in ffmpeg_encoders():
        crf = {"high": 20, "max": 17, "draft": 26}[quality]
        return ["-c:v", "libx265", "-preset", "medium", "-crf", str(crf), "-tag:v", "hvc1",
                "-pix_fmt", "yuv420p", "-x265-params", "log-level=error"]
    crf = {"high": 18, "max": 15, "draft": 24}[quality]
    return ["-c:v", "libx264", "-preset", "slow", "-crf", str(crf), "-pix_fmt", "yuv420p"]


@lru_cache(maxsize=None)
def _final_args(quality):
    enc = ffmpeg_encoders()
    force_sw = os.environ.get("TRAVEL_VLOG_ENCODER", "").lower() == "software"
    if "hevc_videotoolbox" in enc and not force_sw:
        q = {"high": 68, "max": 78, "draft": 50}[quality]
        return ["-c:v", "hevc_videotoolbox", "-q:v", str(q), "-tag:v", "hvc1", "-pix_fmt", "yuv420p"]
    if not force_sw:  # placas NVIDIA, Intel e AMD
        q = str({"high": 21, "max": 18, "draft": 28}[quality])
        for name, opts in (
                ("hevc_nvenc", ["-preset", "p5", "-rc", "vbr", "-cq", q, "-b:v", "0", "-pix_fmt", "yuv420p"]),
                ("hevc_qsv", ["-global_quality", q, "-pix_fmt", "nv12"]),
                ("hevc_amf", ["-rc", "cqp", "-qp_i", q, "-qp_p", q, "-pix_fmt", "yuv420p"])):
            args = ["-c:v", name, *opts, "-tag:v", "hvc1"]
            if name in enc and _encoder_works(args):
                return args
    return _software_final(quality)


def video_encoder_args(final=False, quality="high", software=False):
    """Encoder do video. No final usa a placa quando ela funciona (VideoToolbox, NVENC, Quick Sync,
    AMF) e software nos demais casos; TRAVEL_VLOG_ENCODER=software desliga a placa."""
    if final:
        return _software_final(quality) if software else list(_final_args(quality))
    # intermediarios: alta qualidade, parametros identicos para concat
    if "h264_videotoolbox" in ffmpeg_encoders() and os.environ.get("TRAVEL_VLOG_ENCODER", "").lower() != "software":
        return ["-c:v", "h264_videotoolbox", "-q:v", "80", "-pix_fmt", "yuv420p", "-profile:v", "high",
                "-allow_sw", "1"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", "-profile:v", "high"]


def tonemap_chain(clip):
    """Converte HDR (HLG/Dolby Vision do iPhone) para SDR Rec.709."""
    if not clip.get("hdr"):
        return "format=yuv420p"
    if has_filter("zscale") and has_filter("tonemap"):
        hlg = clip.get("color_transfer") == "arib-std-b67"
        npl = 100 if hlg else 203
        tin = "arib-std-b67" if hlg else "smpte2084"
        return (f"zscale=tin={tin}:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl={npl},"
                "format=gbrpf32le,zscale=p=bt709,"
                "tonemap=tonemap=mobius:param=0.35:desat=0,"
                "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
    # fallback sem zimg: converte primarias; transferencia aproximada
    return "colorspace=all=bt709:iall=bt2020:fast=1,eq=gamma=0.92:saturation=1.05,format=yuv420p"


def parse_iso6709(s):
    m = re.match(r"([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)", s or "")
    if not m:
        return None
    return {"lat": float(m.group(1)), "lon": float(m.group(2))}


def parse_time(s):
    if not s:
        return None
    s = s.strip().replace("Z", "+00:00")
    s = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", s)
    for fmt in (None,):
        try:
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            pass
    return None


def fps_of(stream):
    for key in ("avg_frame_rate", "r_frame_rate"):
        v = stream.get(key, "0/0")
        try:
            n, d = v.split("/")
            if float(d) > 0 and float(n) > 0:
                return float(n) / float(d)
        except ValueError:
            continue
    return 30.0


def rotation_of(stream):
    for sd in stream.get("side_data_list", []) or []:
        if "rotation" in sd:
            return int(round(float(sd["rotation"]))) % 360
    rot = (stream.get("tags") or {}).get("rotate")
    return int(rot) % 360 if rot else 0


def haversine_km(a, b):
    from math import asin, cos, radians, sin, sqrt
    lat1, lon1, lat2, lon2 = map(radians, [a["lat"], a["lon"], b["lat"], b["lon"]])
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * asin(sqrt(h))


def find_font(style):
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    cands = [style.get("titles", {}).get("font"),
             "/System/Library/Fonts/Avenir Next.ttc",
             "/System/Library/Fonts/HelveticaNeue.ttc",
             "/System/Library/Fonts/Helvetica.ttc",
             "/Library/Fonts/Arial.ttf"]
    if IS_WINDOWS:
        cands += [str(win / f) for f in ("segoeuib.ttf", "segoeui.ttf", "arialbd.ttf", "arial.ttf")]
    for d in ("truetype/montserrat", "truetype/dejavu", "dejavu", "dejavu-sans-fonts", "TTF"):
        cands += [f"/usr/share/fonts/{d}/{f}" for f in ("Montserrat-SemiBold.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf")]
    cands += ["/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
              "/usr/share/fonts/liberation-sans/LiberationSans-Bold.ttf"]
    for c in cands:
        if c and os.path.exists(os.path.expanduser(c)):
            return os.path.expanduser(c)
    if shutil.which("fc-match"):
        f = run(["fc-match", "-f", "%{file}", "sans:bold"], check=False, capture=True).stdout.strip()
        if f.lower().endswith((".ttf", ".otf", ".ttc")) and os.path.exists(f):
            return f
    return None


def filter_path(p):
    """Caminho pronto para opcao de filtro do ffmpeg (ja entre aspas): barras normais e escape de
    ':' (C:/...) e de apostrofo, nos dois niveis de leitura do filtergraph."""
    s = str(p)
    if IS_WINDOWS:
        s = s.replace("\\", "/")
    s = s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    return "'" + s.replace("'", "'\\''") + "'"


def concat_line(p):
    """Linha do arquivo de lista do concat."""
    return "file '" + Path(p).resolve().as_posix().replace("'", "'\\''") + "'\n"


def resolve_lut(style, cache_dir=None):
    """Caminho do LUT .cube a aplicar, ou None. Aceita 'lut_file' (caminho) ou 'lut' (nome do
    arquivo, com ou sem .cube, procurado em 'lut_dir' e depois no pacote da skill em luts/).
    Com 'lut_strength' < 1 gera (e guarda em cache_dir) um .cube misturado com a identidade,
    para aplicar o LUT com menos intensidade."""
    path = style.get("lut_file")
    if not path and style.get("lut"):
        name = style["lut"] if style["lut"].lower().endswith(".cube") else style["lut"] + ".cube"
        path = os.path.join(os.path.expanduser(style.get("lut_dir") or ""), name)
        if not os.path.exists(path) and (PACK_DIR / name).exists():
            path = str(PACK_DIR / name)
    if not path:
        return None
    path = os.path.expanduser(path)
    if not os.path.exists(path):
        log(f"Aviso: LUT nao encontrado ({path}); seguindo sem LUT.")
        return None
    k = float(style.get("lut_strength", 1.0))
    if k >= 0.999 or not cache_dir:
        return path
    out = Path(cache_dir) / f"{Path(path).stem}_{int(round(k * 100))}.cube"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        size, rows, head = 0, [], []
        for line in open(path, encoding="utf-8", errors="ignore"):
            t = line.strip()
            if t.startswith("LUT_3D_SIZE"):
                size = int(t.split()[1])
            parts = t.split()
            if len(parts) == 3 and not t[0].isalpha() and not t.startswith("#"):
                try:
                    rows.append(tuple(map(float, parts)))
                    continue
                except ValueError:
                    pass
            if t and not t.startswith("#") and not t.startswith("DOMAIN"):
                head.append(t)
        if not size or len(rows) != size ** 3:
            log(f"Aviso: LUT {path} em formato inesperado; aplicando com intensidade total.")
            return path
        lines, i, d = [h for h in head if h.startswith(("TITLE", "LUT_3D_SIZE"))], 0, size - 1
        for b in range(size):          # ordem .cube: r varia mais rapido, depois g, depois b
            for g in range(size):
                for r in range(size):
                    lr, lg, lb = rows[i]
                    i += 1
                    lines.append(f"{r / d + k * (lr - r / d):.6f} {g / d + k * (lg - g / d):.6f} "
                                 f"{b / d + k * (lb - b / d):.6f}")
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(out)


def project_dirs(project):
    p = Path(project)
    d = {k: p / k for k in ("analysis", "sheets", "segments", "output", "logs")}
    for v in d.values():
        v.mkdir(parents=True, exist_ok=True)
    return d
