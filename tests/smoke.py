"""Teste de ponta a ponta com videos sinteticos (sem baixar modelos nem usar midias reais).

Uso: <python da skill> tests/smoke.py [--whisper]
Cobre nomes com espaco, acento e apostrofo, LUT, lettering, cutaway, foto, HDR, rotacao, estabilizacao,
Reels e lista de concat. --whisper tambem carrega o modelo 'tiny' e transcreve um audio.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import common  # noqa: E402


def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True)


def step(script, *a):
    r = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / script), *map(str, a)],
                       capture_output=True, encoding="utf-8", errors="replace")
    out = r.stdout + r.stderr
    print(out)
    assert r.returncode == 0, f"{script} saiu com {r.returncode}"
    return out


def probe(p):
    return json.loads(common.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(p)],
                                 capture=True).stdout)


def pixel(p, t):
    return subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(p), "-frames:v", "1", "-vf", "scale=1:1",
                           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, check=True).stdout


def main():
    tmp = Path(tempfile.mkdtemp(prefix="travel vlog "))
    base = tmp / "São João d'Oeste"
    src, proj, luts = base / "vídeos", base / "edição 1", base / "meus luts"
    for d in (src, proj / "photos", luts):
        d.mkdir(parents=True)
    try:
        x264 = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac"]
        for name, size in (("a praia d'água.mp4", "1280x720"), ("b vertical.mp4", "720x1280"), ("c 4x3.mp4", "960x720")):
            ff("-f", "lavfi", "-i", f"testsrc2=s={size}:r=24:d=8", "-f", "lavfi", "-i", "sine=440:d=8", *x264, src / name)
        ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=24:d=5", "-f", "lavfi", "-i", "sine=440:d=5",
           *x264, "-color_trc", "arib-std-b67", "-color_primaries", "bt2020", "-colorspace", "bt2020nc",
           "-x264-params", "transfer=arib-std-b67:colorprim=bt2020:colormatrix=bt2020nc", src / "d hdr.mp4")
        ff("-f", "lavfi", "-i", "color=orange:s=800x600:d=1", "-frames:v", "1", proj / "photos" / "pôr do sol.png")
        rows = [f"{1 - r} {1 - g} {1 - b}" for b in (0, 1) for g in (0, 1) for r in (0, 1)]
        (luts / "inverte d'água.cube").write_text('TITLE "t"\nLUT_3D_SIZE 2\n' + "\n".join(rows) + "\n", encoding="utf-8")

        pack = ROOT / "luts"  # o pacote publicado deve ser exatamente o que o script gera
        subprocess.run([sys.executable, str(pack / "build_luts.py"), str(base / "pack")], check=True,
                       capture_output=True)
        cubes = sorted(pack.glob("*.cube"))
        assert len(cubes) == 6, cubes
        def values(f):
            return [float(x) for ln in f.read_text().splitlines() if ln[:1].isdigit() for x in ln.split()]
        for cube in cubes:
            a, b = values(cube), values(base / "pack" / cube.name)
            assert len(a) == len(b) == 3 * 33 ** 3 and max(abs(x - y) for x, y in zip(a, b)) < 1e-5, cube.name
            assert 0 <= min(a) and max(a) <= 1, cube.name
        step("ingest.py", src, proj)
        step("analyze.py", proj)
        step("subject_track.py", proj, "--color", "red")
        clips = {c["name"]: c["id"] for c in common.load_json(proj / "manifest.json")["clips"]}
        assert len(clips) == 4, clips
        a, b, c, d = (clips[n] for n in ("a praia d'água", "b vertical", "c 4x3", "d hdr"))
        assert [x for x in common.load_json(proj / "manifest.json")["clips"] if x["id"] == d][0]["hdr"]
        if "--whisper" in sys.argv:
            import transcribe
            name, run = transcribe.load_backend("tiny")
            assert run, "nenhum backend Whisper"
            wav = base / "fala d'água.wav"
            ff("-i", src / "a praia d'água.mp4", "-vn", "-ac", "1", "-ar", "16000", wav)
            run(str(wav), "pt")
            print("whisper:", name)
        common.save_json(proj / "transcripts.json", {a: [], b: [], c: [], d: []})
        common.save_json(proj / "talks.json", [])
        step("auto_plan.py", proj, "--out", "draft_plan.json", "--title", "teste")

        def shot(clip, i, o, **k):
            return {"type": "shot", "clip": clip, "source": clip, "in": i, "out": o, "speed": 1.0, "audio": "full", **k}

        t = {"text": "Praia d'água: 100%", "subtext": "São João, dia 1", "position": "lower_third", "start": 0.2,
             "end": 2.8, "approved": True}
        tl = [shot(a, 0, 4, title=t, chapter="Praia", cutaways=[{"clip": c, "in": 0, "out": 1, "speed": 1.0, "at": 2}]),
              shot(b, 0, 2, rotate=270), shot(b, 0, 2), shot(c, 0, 2, stabilize=True, zoom=1.2), shot(d, 0, 2),
              {"type": "still", "path": "photos/pôr do sol.png", "duration": 1.5, "title": t},
              {"type": "black", "duration": 0.5}]
        plan = {"title": "Edição d'água", "timeline": tl}
        n = len(tl)

        def render(**style):
            p = {**plan, "style_overrides": style}
            common.save_json(proj / "edit_plan.json", p)
            common.save_json(proj / "reel_plan.json", {**p, "format": "reel"})
            out = step("render.py", proj, "--draft")
            rep = common.load_json(proj / "output" / "render_report.json")
            assert rep["segments"] == n and rep["skipped"] == 0, rep
            return Path(rep["final"]), out

        final, out = render(look="cinematic_film")
        assert "nenhuma fonte" not in out
        v = next(s for s in probe(final)["streams"] if s["codec_type"] == "video")
        assert (v["width"], v["height"]) == (1280, 720)
        assert abs(float(probe(final)["format"]["duration"]) - 14.0) < 0.6
        plain = pixel(final, 5)
        print("codec final:", v["codec_name"])
        final, out = render(look="natural", lut="inverte d'água", lut_dir=str(luts), lut_strength=0.8)
        assert "LUT: inverte" in out and pixel(final, 5) != plain
        final, out = render(look="natural", lut="Maresia", lut_dir=str(luts), lut_strength=1.0)
        assert "LUT: Maresia" in out and pixel(final, 5) != plain  # pacote incluso, achado pelo nome
        step("render.py", proj, "--format", "reel", "--draft")
        rep = common.load_json(proj / "output" / "render_report_reel.json")
        assert rep["segments"] == n, rep
        v = next(s for s in probe(rep["final"])["streams"] if s["codec_type"] == "video")
        assert (v["width"], v["height"]) == (720, 1280)
        os.environ["TRAVEL_VLOG_ENCODER"] = "software"
        shutil.rmtree(proj / "segments")
        render(look="natural")
        if sys.platform != "darwin":
            r = subprocess.run([sys.executable, str(ROOT / "scripts" / "pipeline.py"), str(proj), "--album", "x"],
                               capture_output=True, encoding="utf-8", errors="replace")
            assert r.returncode != 0 and "macOS" in r.stderr
        print("SMOKE OK", sys.platform, sys.version.split()[0], "| fonte:", common.find_font(common.load_style()))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
