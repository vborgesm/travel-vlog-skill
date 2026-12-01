"""Etapa 4 (modo automatico): gera edit_plan.json a partir da decupagem.

Estrutura narrativa pensada para retencao no YouTube: gancho (montagem rapida e acelerada dos
melhores planos) -> take do titulo -> capitulos cronologicos (plano de estabelecimento, falas
intercaladas com b-roll, cutaways sobre falas longas) -> encerramento calmo para a tela final.
Nenhum lettering e escrito aqui: o plano lista em 'lettering_slots' os pontos onde cabe texto,
sempre sobre um take do contexto, e o Claude pergunta ao usuario o texto de cada um.
Quando o Claude escreve o plano manualmente (modo assistido), este script nao e usado,
mas serve de ponto de partida (--draft).
"""
import argparse
from datetime import datetime
from pathlib import Path

from common import load_json, load_style, log, save_json

MESES = ["JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"]


def fmt_date(iso):
    d = datetime.fromisoformat(iso)
    return f"{d.day:02d} {MESES[d.month - 1]} {d.year}"


def shot_item(cd, clip, style, length=None, role="broll"):
    e = style["edit"]
    speed = e["slowmo_speed"] if clip["slowmo"] else 1.0
    src_len = cd["out"] - cd["in"]
    if length is not None:
        src_len = min(src_len, length * speed)
    mid = (cd["in"] + cd["out"]) / 2
    t0 = max(cd["in"], mid - src_len / 2)
    return {
        "type": "shot", "role": role, "source": cd["id"], "clip": cd["clip"],
        "in": round(t0, 2), "out": round(t0 + src_len, 2), "speed": speed,
        "audio": "mute" if clip["slowmo"] else "ambient",
        "stabilize": bool(style["stabilize"]["enabled"] and cd["shake"] > style["stabilize"]["shake_threshold"]),
        "fade_in": 0.0, "fade_out": 0.0, "title": None,
    }


def focus_candidates(proj, cands, clips, max_len):
    """Com analysis/subject_track.json (subject_track.py), marca em cada candidato a fracao do
    tempo em que a pessoa-foco aparece ('presence'), soma isso a nota e acrescenta como candidatos
    os trechos em que ela aparece e que a decupagem generica nao cobriu. Sem o arquivo, nada muda."""
    track = load_json(proj / "analysis" / "subject_track.json")
    if not track:
        return cands, False

    def presence(clip_id, t0, t1):
        rows = [r for r in track["clips"].get(clip_id, []) if t0 - 0.5 <= r["t"] <= t1 - 0.5]
        return sum(r["present"] for r in rows) / len(rows) if rows else 0.0

    tail = 0.5  # trechos com a camera sendo manuseada ja chegam marcados como ausentes (subject_track)
    for c in cands:
        near_end = c["out"] > clips[c["clip"]]["duration"] - tail
        c["presence"] = 0.0 if near_end else round(presence(c["clip"], c["in"], c["out"]), 2)
        c["score"] = round(c["score"] + 0.5 * c["presence"], 3)
    k = 0
    for run_ in track.get("runs", []):
        t, end = max(0.5, float(run_["in"])), min(float(run_["out"]), clips[run_["clip"]]["duration"] - tail)
        while end - t >= 2.0:
            t1 = min(end, t + max_len)
            if not any(c["clip"] == run_["clip"] and c["in"] < t1 and c["out"] > t and c.get("presence", 0) >= 0.5
                       for c in cands):
                k += 1
                cands.append({"id": f"{run_['clip']}p{k}", "clip": run_["clip"], "in": round(t, 2),
                              "out": round(t1, 2), "score": 1.1, "shake": 0.0, "motion": 0.0, "voice": 0.0,
                              "presence": 1.0, "slowmo": False})
            t = t1
    log(f"Pessoa-foco: {sum(c['presence'] >= 0.5 for c in cands)} trechos com ela ({k} acrescentados).")
    return cands, True


def out_len(item):
    if item["type"] == "card":
        return item["duration"]
    return (item["out"] - item["in"]) / item.get("speed", 1.0)


def build_plan(proj, style, title=None):
    e = style["edit"]
    manifest = load_json(proj / "manifest.json")
    cands = load_json(proj / "candidates.json")["candidates"]
    talks = load_json(proj / "talks.json", [])
    clips = {c["id"]: c for c in manifest["clips"]}
    cands, focus = focus_candidates(proj, cands, clips, e["broll_max_s"])
    order = {c["id"]: i for i, c in enumerate(manifest["clips"])}
    clip_ch = {cid: ch["id"] for ch in manifest["chapters"] for cid in ch["clips"]}

    talk_spans = {}
    for t in talks:
        talk_spans.setdefault(t["clip"], []).append((t["in"], t["out"]))

    def overlaps_talk(cd):
        return any(cd["in"] < b and cd["out"] > a for a, b in talk_spans.get(cd["clip"], []))

    broll = [c for c in cands if c["voice"] < 0.5 and not overlaps_talk(c)]
    broll_all = broll
    if focus:  # pessoa-foco definida: o b-roll fica com ela; o take do titulo pode ser o lugar
        broll = [c for c in broll if c["presence"] >= 0.5] or broll
    total_src = sum(c["duration"] for c in manifest["clips"])
    budget = total_src * e["target_ratio"]
    if e.get("max_minutes"):
        budget = min(budget, e["max_minutes"] * 60)
    talk_total = sum(t["out"] - t["in"] for t in talks)
    broll_budget = max(budget - talk_total, len(manifest["chapters"]) * 20)

    used = set()
    plan = []
    # cold open
    pool = sorted([c for c in broll if c["shake"] < 0.5], key=lambda c: -c["score"])
    seen_clips, seen_ch = set(), {}
    for c in pool:
        if len(plan) >= e["cold_open_shots"]:
            break
        ch = clip_ch[c["clip"]]
        if c["clip"] in seen_clips or seen_ch.get(ch, 0) >= 2:
            continue
        seen_clips.add(c["clip"])
        seen_ch[ch] = seen_ch.get(ch, 0) + 1
        used.add(c["id"])
        plan.append(shot_item(c, clips[c["clip"]], style, length=e["cold_open_shot_s"], role="cold_open"))
    plan.sort(key=lambda p: -[c for c in cands if c["id"] == p["source"]][0]["score"])
    # gancho acelerando: planos cada vez mais curtos ate o take do titulo
    for k, p in enumerate(plan):
        ln = max(0.8, e["cold_open_shot_s"] * (1 - 0.1 * k))
        p["out"] = round(p["in"] + ln * p["speed"], 2)
    dates = sorted(ch["date"] for ch in manifest["chapters"])
    sub = fmt_date(dates[0]) if dates[0] == dates[-1] else f"{fmt_date(dates[0])}  -  {fmt_date(dates[-1])}"
    slots = []
    # take do titulo: plano aberto e estavel que ainda nao entrou no gancho
    wide = sorted([c for c in broll_all if c["id"] not in used and c["shake"] < 0.3],
                  key=lambda c: -(c["score"] - c["motion"] * 3))
    if wide:
        used.add(wide[0]["id"])
        it = shot_item(wide[0], clips[wide[0]["clip"]], style, length=e["title_shot_s"], role="title")
        slots.append({"item": len(plan), "context": "Titulo do video, logo apos o gancho",
                      "take": wide[0]["id"], "suggestion": {"text": title or "", "subtext": sub}})
        plan.append(it)

    ch_material = {ch["id"]: sum(clips[c]["duration"] for c in ch["clips"]) for ch in manifest["chapters"]}
    for ci, ch in enumerate(manifest["chapters"]):
        ch_budget = broll_budget * ch_material[ch["id"]] / total_src
        ch_broll = [c for c in broll if clip_ch[c["clip"]] == ch["id"] and c["id"] not in used]
        ch_talks = sorted([t for t in talks if clip_ch[t["clip"]] == ch["id"]],
                          key=lambda t: (order[t["clip"]], t["in"]))
        if not ch_broll and not ch_talks:
            continue
        items = []
        # plano de estabelecimento: melhor plano estavel no inicio cronologico do capitulo
        early = sorted(ch_broll, key=lambda c: (order[c["clip"]], c["in"]))[: max(3, len(ch_broll) // 3)]
        est = max(early, key=lambda c: c["score"] - c["motion"] * 3) if early else None
        if est:
            used.add(est["id"])
            it = shot_item(est, clips[est["clip"]], style, length=e["establishing_s"], role="establishing")
            label = ch.get("label")
            it["chapter"] = label or f"Dia {ch['day_index']}"
            slots.append({"item": len(plan) + len(items), "context": f"Abertura do capitulo {ch['id']} "
                          f"(dia {ch['day_index']}, {fmt_date(ch['date'])})", "take": est["id"],
                          "suggestion": {"text": label or f"DIA {ch['day_index']}",
                                         "subtext": f"DIA {ch['day_index']}  -  {fmt_date(ch['date'])}"}})
            items.append(it)
        # selecao de b-roll por qualidade dentro do orcamento, respeitando limite por clipe
        per_clip, chosen, acc = {}, [], 0.0
        for c in sorted(ch_broll, key=lambda c: -c["score"]):
            if c["id"] in used or per_clip.get(c["clip"], 0) >= e["max_shots_per_clip_per_chapter"]:
                continue
            if acc >= ch_budget:
                break
            per_clip[c["clip"]] = per_clip.get(c["clip"], 0) + 1
            chosen.append(c)
            acc += min(c["out"] - c["in"], e["broll_max_s"])
        chosen.sort(key=lambda c: (order[c["clip"]], c["in"]))
        events = [("b", c) for c in chosen] + [("t", t) for t in ch_talks]
        events.sort(key=lambda x: (order[x[1]["clip"]], x[1]["in"]))
        rhythm = [1.0, 0.65, 0.85, 0.75]
        k = 0
        spare = [c for c in ch_broll if c["id"] not in used and c not in chosen]
        for kind, ev in events:
            if kind == "b":
                used.add(ev["id"])
                ln = max(e["broll_min_s"], e["broll_max_s"] * rhythm[k % len(rhythm)])
                items.append(shot_item(ev, clips[ev["clip"]], style, length=ln))
                k += 1
            else:
                it = {"type": "talk", "role": "talk", "source": ev["id"], "clip": ev["clip"],
                      "in": ev["in"], "out": ev["out"], "speed": 1.0, "audio": "full",
                      "stabilize": False, "fade_in": 0.0, "fade_out": 0.0, "title": None,
                      "text": ev["text"], "cutaways": []}
                dur = ev["out"] - ev["in"]
                at = e["cutaway_after_s"]
                while at + e["cutaway_len_s"] < dur - 1.5 and spare:
                    near = min(spare, key=lambda c: abs(order[c["clip"]] - order[ev["clip"]]) - c["score"])
                    spare.remove(near)
                    used.add(near["id"])
                    ln = min(e["cutaway_len_s"], near["out"] - near["in"])
                    sp = e["slowmo_speed"] if clips[near["clip"]]["slowmo"] else 1.0
                    mid = (near["in"] + near["out"]) / 2
                    it["cutaways"].append({"source": near["id"], "clip": near["clip"],
                                           "in": round(mid - ln * sp / 2, 2), "out": round(mid + ln * sp / 2, 2),
                                           "speed": sp, "at": round(at, 2)})
                    at += e["cutaway_after_s"] + e["cutaway_len_s"]
                items.append(it)
        if items and e["chapter_transition"] == "dip_to_black":
            items[0]["fade_in"] = max(items[0]["fade_in"], e["dip_s"])
            items[-1]["fade_out"] = max(items[-1]["fade_out"], e["dip_s"])
        plan.extend(items)
    if plan:
        plan[-1]["fade_out"] = 1.5
    return {"title": title or "NOSSA VIAGEM", "style_overrides": {}, "timeline": plan,
            "lettering_slots": slots}


def build_reel(proj, style, title=None):
    """Roteiro do Reels (9:16): gancho forte nos 2 primeiros segundos, destaques da viagem em ordem
    cronologica com cortes rapidos e final seco que emenda no inicio (loop). Sem lettering:
    'lettering_slots' traz a sugestao para o Claude perguntar ao usuario."""
    r = style["reel"]
    manifest = load_json(proj / "manifest.json")
    cands = load_json(proj / "candidates.json")["candidates"]
    clips = {c["id"]: c for c in manifest["clips"]}
    cands, focus = focus_candidates(proj, cands, clips, r["shot_max_s"] * 2)
    if focus:  # Reels so com a pessoa-foco; o render centraliza o recorte 9:16 nela
        cands = [c for c in cands if c["presence"] >= 0.5] or cands
    order = {c["id"]: i for i, c in enumerate(manifest["clips"])}
    clip_ch = {cid: ch["id"] for ch in manifest["chapters"] for cid in ch["clips"]}

    def rank(c):  # verticais preenchem o quadro sem recorte; favoritos e planos estaveis primeiro
        cl = clips[c["clip"]]
        return c["score"] + 0.1 * (cl["orientation"] == "portrait") + 0.15 * bool(cl.get("favorite")) - c["shake"] * 0.3

    pool = sorted([c for c in cands if c["shake"] < 0.5], key=lambda c: -rank(c))
    if not pool:
        return None
    hook = pool[0]
    # rodizio entre capitulos (melhor plano de cada um por vez) para o Reels mostrar a viagem inteira
    by_ch = {}
    for c in pool[1:]:
        same = c["clip"] == hook["clip"]
        if not same or (focus and (c["out"] <= hook["in"] or c["in"] >= hook["out"])):
            by_ch.setdefault(clip_ch[c["clip"]], []).append(c)
    # com pessoa-foco o material costuma ser de poucos clipes longos: ate 4 planos por clipe
    per_clip, cap = {}, 4 if focus else 1
    picked, acc = [], r["hook_s"]
    while acc < r["target_s"] and any(by_ch.values()):
        for ch in [ch["id"] for ch in manifest["chapters"]]:
            q = by_ch.get(ch, [])
            while q and per_clip.get(q[0]["clip"], 0) >= cap:
                q.pop(0)
            if not q or acc >= r["target_s"]:
                continue
            c = q.pop(0)
            per_clip[c["clip"]] = per_clip.get(c["clip"], 0) + 1
            picked.append(c)
            acc += (r["shot_min_s"] + r["shot_max_s"]) / 2
    picked.sort(key=lambda c: (order[c["clip"]], c["in"]))
    rhythm = [0.8, 0.5, 1.0, 0.6, 0.4, 0.9]
    tl = [dict(shot_item(hook, clips[hook["clip"]], style, length=r["hook_s"], role="hook"))]
    for k, c in enumerate(picked):
        ln = r["shot_min_s"] + (r["shot_max_s"] - r["shot_min_s"]) * rhythm[k % len(rhythm)]
        tl.append(shot_item(c, clips[c["clip"]], style, length=ln))
    for it in tl:
        it["stabilize"] = False
    slots = [{"item": 0, "context": "Gancho do Reels (primeiros 2 s)", "take": hook["id"],
              "suggestion": {"text": title or "", "subtext": None}}]
    return {"title": title or "NOSSA VIAGEM", "format": "reel", "style_overrides": {}, "timeline": tl,
            "lettering_slots": slots}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--title", default=None)
    ap.add_argument("--out", default="edit_plan.json")
    args = ap.parse_args()
    proj = Path(args.project)
    style = load_style()
    plan = build_plan(proj, style, args.title)
    save_json(proj / args.out, plan)
    reel = build_reel(proj, style, args.title)
    if reel:
        rout = "draft_reel_plan.json" if args.out.startswith("draft") else "reel_plan.json"
        save_json(proj / rout, reel)
        log(f"Reels com {len(reel['timeline'])} planos, ~{sum(out_len(i) for i in reel['timeline']):.0f} s -> {proj / rout}")
    total = sum(out_len(i) for i in plan["timeline"])
    log(f"Plano com {len(plan['timeline'])} itens, duracao estimada {total / 60:.1f} min -> {proj / args.out}")


if __name__ == "__main__":
    main()
