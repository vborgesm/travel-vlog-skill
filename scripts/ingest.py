"""Etapa 1: inventario das filmagens (metadados, HDR, GPS, ordem cronologica e capitulos)."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from common import (VIDEO_EXT, fps_of, ffprobe, haversine_km, load_json, load_style, log, need_bin,
                    parse_iso6709, parse_time, project_dirs, rotation_of, save_json)


def probe_clip(path):
    info = ffprobe(path)
    fmt_tags = {k.lower(): v for k, v in (info.get("format", {}).get("tags") or {}).items()}
    v = next((s for s in info["streams"] if s.get("codec_type") == "video"
              and not (s.get("disposition") or {}).get("attached_pic")), None)
    if v is None:
        return None
    a = next((s for s in info["streams"] if s.get("codec_type") == "audio"), None)
    rot = rotation_of(v)
    w, h = int(v["width"]), int(v["height"])
    if rot in (90, 270):
        w, h = h, w
    transfer = v.get("color_transfer", "")
    created = (parse_time(fmt_tags.get("com.apple.quicktime.creationdate"))
               or parse_time(fmt_tags.get("creation_time"))
               or parse_time((v.get("tags") or {}).get("creation_time")))
    if created is None:
        created = datetime.fromtimestamp(Path(path).stat().st_mtime, tz=timezone.utc)
    fps = fps_of(v)
    gps = parse_iso6709(fmt_tags.get("com.apple.quicktime.location.iso6709", ""))
    return {
        "path": str(Path(path).resolve()),
        "name": Path(path).stem,
        "duration": float(info["format"].get("duration") or v.get("duration") or 0),
        "width": w,
        "height": h,
        "rotation": rot,
        "orientation": "portrait" if h > w else "landscape",
        "fps": round(fps, 3),
        "slowmo": fps >= 100,
        "hdr": transfer in ("arib-std-b67", "smpte2084"),
        "color_transfer": transfer,
        "color_primaries": v.get("color_primaries", ""),
        "codec": v.get("codec_name"),
        "has_audio": a is not None,
        "created_at": created.isoformat(),
        "gps": gps,
        "device": fmt_tags.get("com.apple.quicktime.model", ""),
    }


def build_chapters(clips, style):
    gap_h = style["edit"]["chapter_gap_hours"]
    dist_km = style["edit"]["chapter_distance_km"]
    chapters, cur, last = [], None, None
    for c in clips:
        t = datetime.fromisoformat(c["created_at"])
        new = cur is None
        if last is not None:
            lt = datetime.fromisoformat(last["created_at"])
            if (t - lt).total_seconds() / 3600 > gap_h or t.date() != lt.date():
                new = True
            elif c["gps"] and last["gps"] and haversine_km(c["gps"], last["gps"]) > dist_km:
                new = True
        if new:
            cur = {"id": f"ch{len(chapters) + 1:02d}", "clips": [], "date": t.date().isoformat(),
                   "gps": c["gps"], "label": None}
            chapters.append(cur)
        cur["clips"].append(c["id"])
        if not cur["gps"] and c["gps"]:
            cur["gps"] = c["gps"]
        last = c
    by_id = {c["id"]: c for c in clips}
    for ch in chapters:
        cities = Counter(by_id[cid].get("city") for cid in ch["clips"] if by_id[cid].get("city"))
        if cities:
            ch["label"] = cities.most_common(1)[0][0]
    days = sorted({ch["date"] for ch in chapters})
    for ch in chapters:
        ch["day_index"] = days.index(ch["date"]) + 1
    return chapters


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("footage", help="Pasta com os videos do iPhone")
    ap.add_argument("project", help="Pasta de trabalho do projeto")
    args = ap.parse_args()
    need_bin("ffprobe")
    style = load_style()
    project_dirs(args.project)
    files = sorted(p for p in Path(args.footage).rglob("*")
                   if p.suffix.lower() in VIDEO_EXT and not p.name.startswith("."))
    if not files:
        raise SystemExit("Nenhum video encontrado na pasta informada.")
    photos_index = load_json(Path(args.footage) / "_photos_index.json", {})
    clips = []
    for f in files:
        try:
            c = probe_clip(f)
            meta = photos_index.get(str(f.relative_to(args.footage)), {}) if c else {}
            if c:
                c["city"], c["country"] = meta.get("city"), meta.get("country")
                c["favorite"] = bool(meta.get("favorite"))
                c["photos_title"] = meta.get("title")
        except Exception as e:  # arquivo corrompido nao deve parar o pipeline
            log(f"Ignorando {f.name}: {e}")
            continue
        if c and c["duration"] >= 1.0:
            clips.append(c)
    clips.sort(key=lambda c: c["created_at"])
    for i, c in enumerate(clips, 1):
        c["id"] = f"c{i:03d}"
    chapters = build_chapters(clips, style)
    manifest = {"footage": str(Path(args.footage).resolve()), "clips": clips, "chapters": chapters}
    save_json(Path(args.project) / "manifest.json", manifest)
    total = sum(c["duration"] for c in clips)
    log(f"{len(clips)} clipes, {total / 60:.1f} min de material, {len(chapters)} capitulos, "
        f"{sum(c['hdr'] for c in clips)} em HDR, {sum(c['slowmo'] for c in clips)} em slow motion, "
        f"{sum(c['orientation'] == 'portrait' for c in clips)} verticais.")


if __name__ == "__main__":
    main()
