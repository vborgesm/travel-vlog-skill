"""Gera o pacote de LUTs da skill travel-vlog (Rec709 -> Rec709, cubo 33x33x33).

Cada LUT e definido so por parametros escritos a mao (curva de tom, balanco de branco,
tonalizacao por faixa de brilho e ajustes por matiz). Nada e derivado de LUTs de terceiros.
Uso: python build_luts.py [pasta_de_saida]  (padrao: a pasta deste script)
Requer numpy.
"""
import sys
from pathlib import Path

import numpy as np

N = 33
KR, KB = 0.2126, 0.0722
KG = 1 - KR - KB


def luma(rgb):
    return rgb[..., 0] * KR + rgb[..., 1] * KG + rgb[..., 2] * KB


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def monotone_curve(points):
    """Interpolacao cubica monotona (Fritsch-Carlson) entre pontos (entrada, saida)."""
    xs = np.array([p[0] for p in points], float)
    ys = np.array([p[1] for p in points], float)
    d = np.diff(ys) / np.diff(xs)
    m = np.empty_like(ys)
    m[0], m[-1] = d[0], d[-1]
    m[1:-1] = np.where(d[:-1] * d[1:] > 0, 2 / (1 / d[:-1] + 1 / d[1:]), 0)

    def f(x):
        x = np.clip(x, 0, 1)
        i = np.clip(np.searchsorted(xs, x) - 1, 0, len(xs) - 2)
        h = xs[i + 1] - xs[i]
        t = (x - xs[i]) / h
        h00 = 2 * t**3 - 3 * t**2 + 1
        h10 = t**3 - 2 * t**2 + t
        h01 = -2 * t**3 + 3 * t**2
        h11 = t**3 - t**2
        return h00 * ys[i] + h10 * h * m[i] + h01 * ys[i + 1] + h11 * h * m[i + 1]

    return f


def to_ycc(rgb):
    y = luma(rgb)
    cb = (rgb[..., 2] - y) / (2 * (1 - KB))
    cr = (rgb[..., 0] - y) / (2 * (1 - KR))
    return y, cb, cr


def from_ycc(y, cb, cr):
    r = y + 2 * (1 - KR) * cr
    b = y + 2 * (1 - KB) * cb
    g = (y - KR * r - KB * b) / KG
    return np.stack([r, g, b], -1)


def hue_of(rgb):
    _, cb, cr = to_ycc(np.array(rgb, float))
    return np.degrees(np.arctan2(cr, cb))


# matizes de referencia (no plano CbCr) para os ajustes por cor
HUES = {
    "vermelho": hue_of([0.8, 0.15, 0.15]),
    "pele": hue_of([0.85, 0.62, 0.5]),
    "amarelo": hue_of([0.8, 0.75, 0.2]),
    "verde": hue_of([0.25, 0.6, 0.2]),
    "ciano": hue_of([0.2, 0.65, 0.7]),
    "azul": hue_of([0.3, 0.5, 0.9]),
    "magenta": hue_of([0.7, 0.25, 0.7]),
}


def tint(r, g, b):
    """Desvio de cor sem alterar o brilho (soma zero em luma)."""
    v = np.array([r, g, b], float)
    return v - (v @ [KR, KG, KB])


def grade(rgb, p):
    rgb = rgb * np.array(p.get("gains", (1, 1, 1)))

    # curva de tom: metade preservando matiz (sobre a luma), metade por canal (efeito pelicula)
    curve = monotone_curve(p["curve"])
    y = luma(rgb)
    cy = curve(y)
    # brilho pela curva; croma acompanha o ganho, limitado para nao explodir perto do preto
    k = np.clip(cy / np.maximum(y, 1e-6), 0.6, 1.25)
    by_luma = cy[..., None] + (rgb - y[..., None]) * k[..., None]
    by_channel = curve(rgb)
    mix = p.get("channel_mix", 0.5)
    rgb = by_luma * (1 - mix) + by_channel * mix

    # tonalizacao por faixa
    y = luma(rgb)[..., None]
    w_sh = (1 - smoothstep(0.0, 0.45, y)) ** 1.5
    w_hi = smoothstep(0.5, 1.0, y)
    w_mid = np.clip(1 - w_sh - w_hi, 0, 1)
    rgb = rgb + w_sh * tint(*p.get("shadows", (0, 0, 0))) \
              + w_mid * tint(*p.get("mids", (0, 0, 0))) \
              + w_hi * tint(*p.get("highlights", (0, 0, 0)))

    # saturacao e ajustes por matiz no plano CbCr (mantem a luma)
    y, cb, cr = to_ycc(rgb)
    chroma = np.hypot(cb, cr)
    hue = np.degrees(np.arctan2(cr, cb))
    sat = np.full_like(y, p.get("sat", 1.0))
    sat *= 1 - p.get("sat_highlights", 0.0) * smoothstep(0.6, 1.0, y)
    sat *= 1 - p.get("sat_shadows", 0.0) * (1 - smoothstep(0.0, 0.3, y))
    shift = np.zeros_like(y)
    for name, (dh, sm, width) in p.get("hues", {}).items():
        dist = (hue - HUES[name] + 180) % 360 - 180
        w = np.exp(-0.5 * (dist / width) ** 2) * smoothstep(0.01, 0.06, chroma)
        shift += w * dh
        sat *= 1 + w * (sm - 1)
    hue = np.radians(hue + shift)
    chroma = chroma * sat
    rgb = from_ycc(y, chroma * np.cos(hue), chroma * np.sin(hue))
    return np.clip(rgb, 0, 1)


LUTS = {
    # Interiores com luz de janela: contraste baixo, pretos levantados, realces cremosos.
    "Creme": dict(
        curve=[(0, 0.05), (0.12, 0.15), (0.3, 0.31), (0.55, 0.54), (0.8, 0.76), (0.93, 0.85), (1, 0.9)],
        gains=(1.015, 1.0, 0.975),
        shadows=(0.01, 0.006, -0.006), mids=(0.02, 0.008, -0.024), highlights=(0.026, 0.02, -0.04),
        sat=0.74, sat_highlights=0.4, sat_shadows=0.35,
        hues={"verde": (16, 0.6, 30), "azul": (-10, 0.65, 30), "ciano": (0, 0.75, 25),
              "pele": (0, 1.1, 18), "magenta": (0, 0.65, 30)},
    ),
    # Viagem em fim de tarde: meios-tons dourados, sombras levemente petroleo.
    "Dourado": dict(
        curve=[(0, 0.035), (0.1, 0.1), (0.3, 0.28), (0.55, 0.56), (0.8, 0.81), (0.94, 0.9), (1, 0.94)],
        gains=(1.04, 1.0, 0.945),
        shadows=(-0.02, 0.006, 0.024), mids=(0.032, 0.012, -0.04), highlights=(0.028, 0.014, -0.038),
        sat=0.92, sat_highlights=0.3, sat_shadows=0.25,
        hues={"verde": (20, 0.7, 30), "azul": (-14, 0.75, 30), "ciano": (-8, 0.8, 25),
              "pele": (0, 1.04, 18), "amarelo": (-4, 0.92, 22)},
    ),
    # Externas com cara de cinema: sombras azul-petroleo, pele quente e contraste moderado.
    "Petroleo": dict(
        curve=[(0, 0.025), (0.1, 0.075), (0.3, 0.25), (0.55, 0.57), (0.8, 0.84), (0.94, 0.92), (1, 0.95)],
        gains=(1.0, 1.0, 1.0),
        shadows=(-0.036, 0.01, 0.032), mids=(0.006, 0.0, -0.008), highlights=(0.026, 0.01, -0.026),
        sat=0.86, sat_highlights=0.35, sat_shadows=0.15,
        hues={"azul": (-20, 0.85, 30), "ciano": (0, 0.9, 25), "verde": (-14, 0.7, 30),
              "pele": (0, 1.06, 16), "amarelo": (-6, 0.85, 22), "magenta": (0, 0.65, 30)},
    ),
    # Dias nublados e litoral: imagem clara e arejada, realces menta, ceu ciano.
    "Maresia": dict(
        curve=[(0, 0.045), (0.12, 0.17), (0.3, 0.37), (0.55, 0.63), (0.8, 0.85), (0.93, 0.92), (1, 0.955)],
        gains=(0.99, 1.0, 1.0),
        shadows=(-0.012, 0.004, 0.018), mids=(0.016, 0.006, -0.016), highlights=(-0.024, 0.016, -0.006),
        sat=0.76, sat_highlights=0.45, sat_shadows=0.25,
        hues={"azul": (-26, 0.68, 32), "ciano": (0, 0.85, 25), "verde": (-14, 0.65, 30),
              "pele": (0, 1.1, 16), "amarelo": (0, 0.8, 22), "magenta": (0, 0.65, 30)},
    ),
    # Viagem de dia, natural com cara de pelicula: S suave, sombra levemente verde, pele viva.
    "Estrada": dict(
        curve=[(0, 0.03), (0.1, 0.085), (0.3, 0.27), (0.55, 0.57), (0.8, 0.83), (0.94, 0.92), (1, 0.955)],
        gains=(1.015, 1.0, 0.985),
        shadows=(-0.01, 0.013, -0.004), mids=(0.012, 0.005, -0.014), highlights=(0.018, 0.01, -0.02),
        channel_mix=0.7,
        sat=0.95, sat_highlights=0.3, sat_shadows=0.2,
        hues={"azul": (-12, 0.85, 30), "verde": (12, 0.82, 30), "amarelo": (-4, 0.9, 22),
              "vermelho": (8, 0.92, 20), "pele": (0, 1.03, 16)},
    ),
    # Noite e interiores com luz pratica: pretos firmes, luzes quentes, sombras frias.
    "Noturno": dict(
        curve=[(0, 0.018), (0.08, 0.058), (0.25, 0.21), (0.5, 0.5), (0.78, 0.81), (0.93, 0.9), (1, 0.94)],
        gains=(1.0, 1.0, 1.0),
        shadows=(-0.018, 0.0, 0.03), mids=(0.008, 0.002, -0.008), highlights=(0.032, 0.014, -0.034),
        sat=0.84, sat_highlights=0.3, sat_shadows=0.5,
        hues={"azul": (-14, 0.78, 30), "magenta": (0, 0.55, 30), "verde": (14, 0.65, 30),
              "pele": (0, 1.05, 16), "amarelo": (-6, 0.9, 22)},
    ),
}

def write_cube(path, name, params):
    g = np.linspace(0, 1, N)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")  # vermelho varia mais rapido
    rgb = np.stack([r, gg, b], -1).reshape(-1, 3)
    out = grade(rgb, params)
    with open(path, "w", newline="\n") as f:
        f.write(f'TITLE "travel-vlog {name} Rec709"\n')
        f.write("# Pacote de LUTs da skill travel-vlog. Licenca: CC0 1.0 (dominio publico).\n")
        f.write("# Entrada e saida: Rec709 (gama 2.4). Gerado por luts/build_luts.py.\n")
        f.write(f"LUT_3D_SIZE {N}\n")
        for v in out:
            f.write(f"{v[0]:.6f} {v[1]:.6f} {v[2]:.6f}\n")


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    dest.mkdir(parents=True, exist_ok=True)
    for name, params in LUTS.items():
        write_cube(dest / f"{name}.cube", name, params)
        print("ok", name)
