"""Enxugamento de falas: corta silencios longos e hesitacoes ("eeeh", "hmm", "ahn"...) mantendo o
ritmo natural da fala.

Usa os tempos por palavra de transcripts.json (transcribe.py grava 'words' em cada trecho). Para um
item de fala [in, out] devolve a lista de trechos a manter (segundos absolutos do clipe):

- pausas entre palavras maiores que `max_gap_s` sao encurtadas, deixando um respiro natural:
  `breath_s` no meio da frase e `sentence_breath_s` depois de ponto final/interrogacao/exclamacao;
- hesitacoes transcritas (eh, ahn, hmm, hum, "é..." alongado etc.) sao removidas com o respiro curto;
- cortes que economizariam menos que `min_cut_s` sao ignorados (evita jump cuts sem ganho);
- as bordas sao alinhadas aos quadros do video para o audio nao escorregar em relacao a imagem.

O render aplica automaticamente nos itens 'talk' com 8 s ou mais (style.edit.tighten_talks);
"tighten": false no item desliga, e "keep": [[a, b], ...] no item define os trechos a mao.

Uso direto (relatorio do quanto cada fala encolhe): tighten.py <projeto> [--plan edit_plan.json]
"""
import re
from pathlib import Path

from common import load_json, log

FILLER_RE = re.compile(r"^(e+h+|é{2,}|e{2,}|a+h+n*|ã+h*|h+m+|hu+m+|u+m{2,}|m{2,}|uh+|ahm+|éh+|ehm+)$")


def _norm(w):
    return re.sub(r"[^\wáéíóúâêôãõç]", "", w.lower())


def is_filler(word, start, end):
    n = _norm(word)
    if not n:
        return False
    if FILLER_RE.match(n):
        return True
    # "é" / "e" / "a" alongados ("é...") sao hesitacao; curtos sao verbo/conjuncao
    if n in ("é", "e", "a", "ah", "eh", "hum", "hm") and (end - start >= 0.45 or word.strip().endswith("...")):
        return True
    return False


def words_in(transcripts, clip_id, t0, t1):
    ws = []
    for seg in transcripts.get(clip_id, []):
        for w in seg.get("words") or []:
            text, s, e = w[0], float(w[1]), float(w[2])
            if e > t0 and s < t1 and e > s:
                ws.append((text, max(s, t0), min(e, t1)))
    return sorted(ws, key=lambda x: x[1])


def compute_keep(words, t0, t1, cfg, fps=24.0):
    """Trechos a manter dentro de [t0, t1]. Sem palavras com tempo, mantem tudo."""
    if not words:
        return [[t0, t1]]
    max_gap = cfg.get("tighten_max_gap_s", 0.6)
    breath = cfg.get("tighten_breath_s", 0.28)
    s_breath = cfg.get("tighten_sentence_breath_s", 0.45)
    min_cut = cfg.get("tighten_min_cut_s", 0.25)
    speech = [w for w in words if not is_filler(*w)]
    if not speech:
        return [[t0, t1]]
    cuts = []
    prev = None
    for w in speech:
        if prev is not None:
            gap_start, gap_end = prev[2], w[1]
            had_filler = any(prev[2] <= f[1] < w[1] for f in words if is_filler(*f))
            end_sentence = prev[0].rstrip().endswith((".", "?", "!"))
            keep_pause = s_breath if end_sentence else breath
            if gap_end - gap_start > max_gap or (had_filler and gap_end - gap_start > keep_pause + min_cut):
                # respiro dividido: um pouco mais depois da palavra anterior (decaimento da voz)
                a = gap_start + keep_pause * 0.55
                b = gap_end - keep_pause * 0.45
                if b - a >= min_cut:
                    cuts.append((a, b))
        prev = w
    keep, cur = [], t0
    for a, b in cuts:
        keep.append([cur, a])
        cur = b
    keep.append([cur, t1])
    snap = lambda x: round(round(x * fps) / fps, 4)  # alinha aos quadros: audio e video juntos
    out = []
    for a, b in keep:
        a, b = snap(a), snap(b)
        if b - a >= 2 / fps:
            out.append([a, b])
    return out or [[t0, t1]]


def map_time(keep, t_src):
    """Converte instante absoluto do clipe em instante da saida enxugada."""
    acc = 0.0
    for a, b in keep:
        if t_src < a:
            return acc
        if t_src <= b:
            return acc + (t_src - a)
        acc += b - a
    return acc


def apply_to_timeline(timeline, transcripts, cfg, fps_of):
    """Preenche _keep nos itens de fala e remapeia o 'at' dos cutaways (dado em tempo do clipe,
    relativo ao 'in' do item) para o tempo enxugado. Retorna (itens enxugados, segundos poupados)."""
    n, saved = 0, 0.0
    if not cfg.get("tighten_talks", True):
        return n, saved
    for it in timeline:
        if it.get("type") != "talk" or it.get("tighten") is False or "clip" not in it:
            continue
        if "keep" in it:
            keep = [[float(a), float(b)] for a, b in it["keep"]]
        else:
            if it["out"] - it["in"] < cfg.get("tighten_min_talk_s", 8.0):
                continue
            keep = compute_keep(words_in(transcripts, it["clip"], it["in"], it["out"]), it["in"], it["out"],
                                cfg, fps_of(it["clip"]))
        total = sum(b - a for a, b in keep)
        if len(keep) <= 1 and abs(total - (it["out"] - it["in"])) < 0.05:
            continue
        it["_keep"] = keep
        for cw in it.get("cutaways") or []:
            cw["_at"] = round(map_time(keep, it["in"] + float(cw["at"])), 3)
        n += 1
        saved += (it["out"] - it["in"]) - total
    return n, saved


if __name__ == "__main__":
    import argparse

    from common import load_style

    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--plan", default="edit_plan.json")
    a = ap.parse_args()
    proj = Path(a.project)
    plan = load_json(proj / a.plan)
    tr = load_json(proj / "transcripts.json", {})
    clips = {c["id"]: c for c in load_json(proj / "manifest.json")["clips"]}
    cfg = load_style(plan.get("style_overrides"))["edit"]
    fps_of = lambda cid: float(clips[cid].get("fps") or 24)
    n, saved = apply_to_timeline(plan["timeline"], tr, cfg, fps_of)
    for it in plan["timeline"]:
        if "_keep" in it:
            k = it["_keep"]
            log(f"{it['clip']} {it['in']}-{it['out']}: {len(k) - 1} cortes, "
                f"{it['out'] - it['in']:.1f}s -> {sum(b - a for a, b in k):.1f}s")
    log(f"{n} falas enxugadas, {saved:.1f}s de silencio/hesitacao removidos.")
