"""
Kestrel Shorts - Master stitch
==============================

Joins the compiled beats into ONE video.

  1. master.json   every beat's scene file in order, with its start frame (`offset`, counted by adding up the beats'
                   lengths, so there is never a gap) and `lead`: how many frames its first shot's transition takes. The
                   Remotion composition KestrelMaster starts each beat `lead` frames early, over the end of the previous
                   one, so a whip_pan, flip, iris or fade BETWEEN beats works exactly like one between shots.
  2. render        npx remotion render ... KestrelMaster  -> <run>_raw.mp4 (full 1080x1920 unless --scale is given)
  3. loudness      ffmpeg loudnorm, two passes, to -14 LUFS (the usual level for Shorts), true peak -1.5 dB, video untouched
                   -> <run>_final.mp4

The files go to <outputs>/<run_id>/ (core/config.py OUTPUTS_DIR, default C:\\AI_Studio\\Outputs\\Shorts). The compiler must
have staged the pictures and audio into Remotion's public folder (its default: do not use --no-stage).

    python -m engines.video.master --from-run <shared_context.json> [--scale 0.5] [--no-render] [--no-loudnorm] [--require-approved] [--out-dir DIR]

--scale 0.5 makes a quick half-size preview (about a quarter of the render time); --no-render only writes master.json.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from core import config

REMOTION_DIR = Path(getattr(config, "REMOTION_DIR", r"C:\AI_Studio\Projects\Remotion"))
OUTPUT_ROOT = Path(getattr(config, "OUTPUTS_DIR", r"C:\AI_Studio\Outputs\Shorts"))
TARGET_LUFS, TARGET_TP, TARGET_LRA = -14.0, -1.5, 11.0
COMPOSITION = "KestrelMaster"
_ABSOLUTE = re.compile(r"^([A-Za-z]:|/|\\\\)")


class MasterError(RuntimeError):
    pass


# ----------------------------------------------------------------------
# master.json
# ----------------------------------------------------------------------

def load_scenes(run_dir: Path) -> List[Dict[str, Any]]:
    scenes_dir = run_dir / "scenes"
    index_file = scenes_dir / "scene_index.json"
    if not index_file.is_file():
        raise MasterError(f"No scene_index.json in {scenes_dir}: run the scene compiler (and the supervisor) first.")
    index = json.loads(index_file.read_text(encoding="utf-8-sig"))
    scenes = []
    for entry in index["beats"]:
        path = scenes_dir / entry["file"]
        if not path.is_file():
            raise MasterError(f"{path} is listed in the index but does not exist: compile the run again.")
        scenes.append(json.loads(path.read_text(encoding="utf-8-sig")))
    if not scenes:
        raise MasterError("The scene index has no beats.")
    return scenes


def check_staged(scenes: List[Dict[str, Any]], public_dir: Path) -> None:
    """Every picture, avatar and voice file must be a path inside Remotion's public folder that exists."""
    missing: List[str] = []
    for scene in scenes:
        sources = [layer["src"] for shot in scene["shots"] for layer in shot["layers"] if layer.get("src")]
        sources += [scene["audio"]["voice"]["src"]] if scene["audio"]["voice"].get("src") else []
        sources += [b["src"] for b in scene["audio"]["music"] + scene["audio"]["ambience"] if b.get("src")]
        sources += [s["src"] for s in scene["audio"]["sfx"] if s.get("src")]
        for src in sources:
            if _ABSOLUTE.match(src):
                raise MasterError(f"{scene['beat_id']}: {src!r} is an absolute path, so the scenes were compiled with --no-stage. "
                                  "Run the scene compiler again without it.")
            if not (public_dir / src).is_file():
                missing.append(f"{scene['beat_id']}: {src}")
    if missing:
        raise MasterError("These files are missing from Remotion's public folder (compile again, or the music/effects library lacks them):\n  "
                          + "\n  ".join(sorted(set(missing))[:12]))


def build_master(run_dir: Path) -> Dict[str, Any]:
    scenes = load_scenes(run_dir)
    fps, width, height = scenes[0]["fps"], scenes[0]["width"], scenes[0]["height"]
    beats, offset = [], 0
    for scene in scenes:
        if (scene["fps"], scene["width"], scene["height"]) != (fps, width, height):
            raise MasterError(f"{scene['beat_id']} has a different size or frame rate than the first beat.")
        first = scene["shots"][0]["transition_in"] if scene["shots"] else {"frames": 0}
        beats.append({"offset": offset, "lead": int(first.get("frames", 0)), "scene": scene})
        offset += scene["frames"]
    return {"version": 1, "run_id": scenes[0]["run_id"], "fps": fps, "width": width, "height": height, "frames": offset, "beats": beats}


def write_master(run_dir: Path) -> Path:
    master = build_master(run_dir)
    check_staged([b["scene"] for b in master["beats"]], REMOTION_DIR / "public")
    path = run_dir / "scenes" / "master.json"
    path.write_text(json.dumps(master), encoding="utf-8")
    seconds = master["frames"] / master["fps"]
    print(f"[Master] {len(master['beats'])} beat(s), {master['frames']} frames ({seconds:.1f} s) -> {path}")
    for b in master["beats"]:
        print(f"  {b['scene']['beat_id']:<10} starts at {b['offset'] / master['fps']:6.1f} s, arrives with a {b['lead']}-frame transition "
              f"({b['scene']['shots'][0]['transition_in']['type'] if b['scene']['shots'] else '-'})")
    return path


# ----------------------------------------------------------------------
# Render and loudness
# ----------------------------------------------------------------------

def _tool(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise MasterError(f"{name} was not found on PATH.")
    return found


def render(master_json: Path, out_file: Path, scale: float = 1.0) -> None:
    cmd = [_tool("npx"), "remotion", "render", "src/index.ts", COMPOSITION, str(out_file), f"--props={master_json}"]
    if scale != 1.0:
        cmd.append(f"--scale={scale}")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    print(f"[Master] rendering {COMPOSITION} (scale {scale}) ...")
    started = time.monotonic()
    result = subprocess.run(cmd, cwd=str(REMOTION_DIR))
    if result.returncode != 0 or not out_file.is_file():
        raise MasterError(f"The Remotion render failed (exit code {result.returncode}). Scroll up for its message.")
    print(f"[Master] rendered {out_file} in {time.monotonic() - started:.0f} s")


def _measure(in_file: Path) -> Dict[str, str]:
    cmd = [_tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(in_file), "-vn",
           "-af", f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TP}:LRA={TARGET_LRA}:print_format=json", "-f", "null", "-"]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    blocks = re.findall(r"\{.*?\}", result.stderr, re.S)
    if result.returncode != 0 or not blocks:
        raise MasterError("ffmpeg could not measure the loudness: " + result.stderr[-400:])
    return json.loads(blocks[-1])


def loudnorm(in_file: Path, out_file: Path) -> Dict[str, str]:
    """Two-pass loudness normalisation: measure, then apply with the measured values. The picture is copied, not re-encoded."""
    m = _measure(in_file)
    flt = (f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TP}:LRA={TARGET_LRA}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
           f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    cmd = [_tool("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error", "-i", str(in_file), "-map", "0:v", "-map", "0:a",
           "-c:v", "copy", "-af", flt, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(out_file)]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise MasterError("ffmpeg could not apply the loudness: " + result.stderr[-400:])
    after = _measure(out_file)
    print(f"[Master] loudness {float(m['input_i']):.1f} LUFS -> {float(after['input_i']):.1f} LUFS "
          f"(target {TARGET_LUFS:.0f}), true peak {float(after['input_tp']):.1f} dB")
    return after


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-run", required=True, help="the run's shared_context.json")
    parser.add_argument("--scale", type=float, default=1.0, help="0.5 for a quick half-size preview")
    parser.add_argument("--no-render", action="store_true", help="only write scenes/master.json")
    parser.add_argument("--no-loudnorm", action="store_true", help="keep the render's own levels")
    parser.add_argument("--require-approved", action="store_true",
                        help="refuse to render until every beat is approved in the review (engines/video/review.py)")
    parser.add_argument("--out-dir", default="", help=f"default: {OUTPUT_ROOT}\\<run_id>")
    args = parser.parse_args()
    run_dir = Path(args.from_run).resolve().parent
    if args.require_approved:
        from engines.video import review
        pending = [x for x in review.status(run_dir) if x["status"] != "approved"]
        if pending:
            raise MasterError("These beats are not approved yet: " + ", ".join(f"{x['beat_id']} ({x['status']})" for x in pending))
    master_json = write_master(run_dir)
    if args.no_render:
        return
    run_id = run_dir.name
    out_dir = Path(args.out_dir) if args.out_dir else OUTPUT_ROOT / run_id
    suffix = "" if args.scale == 1.0 else f"_x{args.scale:g}"
    raw = out_dir / f"{run_id}{suffix}_raw.mp4"
    render(master_json, raw, args.scale)
    if args.no_loudnorm:
        print(f"[Master] done: {raw}")
        return
    final = out_dir / f"{run_id}{suffix}_final.mp4"
    loudnorm(raw, final)
    print(f"[Master] done: {final}")


if __name__ == "__main__":
    main()
