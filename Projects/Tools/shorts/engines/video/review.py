"""
Kestrel Shorts - Review state and human edits
=============================================

The backend of the per-beat review gate: the page (and today, your keyboard) uses these to record what a human decided
before the final render. Nothing here draws anything.

  Approval    scenes/review.json keeps one status per beat: pending, changed (edited since it was last approved, or never
              looked at after an edit) or approved. master.py --require-approved refuses to render until every beat is approved.
  Edits       every change a human makes is a small patch merged into scenes/overrides_<beat>.human.json, the file that
              always wins over the supervisor, the Motion Director and pacing, and that no agent ever overwrites.
              A moved, scaled or hidden layer is  shots.<shot_id>.layers.<layer uid>: {dx, dy, scale, hidden}
              (dx, dy in canvas pixels, scale about the layer's own centre). Layer uids are written into every scene
              file by the compiler: "<shot>/<media id>", "<shot>/text:attention", "<shot>/element:<id>", "<shot>/avatar",
              and "<shot>/subtitles" for the caption strip.
  After an edit the scenes must be compiled again (scene_compiler) before the preview shows it.

    python -m engines.video.review --from-run <shared_context.json> status
    python -m engines.video.review --from-run <...> nudge beat_1 beat_1_s2 beat_1_s2/text:attention --dy 220 [--dx 0] [--scale 1.0] [--hide]
    python -m engines.video.review --from-run <...> unnudge beat_1 beat_1_s2 beat_1_s2/text:attention
    python -m engines.video.review --from-run <...> approve beat_1      (or: reset beat_1, approve-all)
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

STATUSES = ("pending", "changed", "approved")


class ReviewError(RuntimeError):
    pass


def _scenes_dir(run_dir: Path) -> Path:
    return Path(run_dir) / "scenes"


def _read(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise ReviewError(f"{path} is not valid JSON: {exc}") from exc


def _write(path: Path, data: Any) -> None:
    """Atomic: a crash while writing never leaves a half-written file the compiler would choke on."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def beat_ids(run_dir: Path) -> List[str]:
    index = _read(_scenes_dir(run_dir) / "scene_index.json", None)
    if not index:
        raise ReviewError(f"No scene_index.json in {_scenes_dir(run_dir)}: compile the run first.")
    return [b["beat_id"] for b in index["beats"]]


def load(run_dir: Path) -> Dict[str, Any]:
    state = _read(_scenes_dir(run_dir) / "review.json", {"beats": {}})
    beats = state.setdefault("beats", {})
    for beat in beat_ids(run_dir):                       # a new beat (the run was compiled again with more) starts pending
        beats.setdefault(beat, {"status": "pending"})
    return state


def _set(run_dir: Path, beat: str, status: str) -> None:
    if status not in STATUSES:
        raise ReviewError(f"status must be one of {STATUSES}")
    state = load(run_dir)
    if beat not in state["beats"]:
        raise ReviewError(f"Unknown beat {beat!r} (beats: {', '.join(state['beats'])}).")
    state["beats"][beat] = {"status": status, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    _write(_scenes_dir(run_dir) / "review.json", state)


def approve(run_dir: Path, beat: str) -> None:
    _set(run_dir, beat, "approved")


def reset(run_dir: Path, beat: str) -> None:
    _set(run_dir, beat, "pending")


def mark_changed(run_dir: Path, beat: str) -> None:
    """A beat whose pictures or scenes were rebuilt must be looked at again."""
    _set(run_dir, beat, "changed")


def status(run_dir: Path) -> List[Dict[str, str]]:
    state = load(run_dir)
    return [{"beat_id": b, **state["beats"][b]} for b in beat_ids(run_dir)]


def next_pending(run_dir: Path) -> Optional[str]:
    """The next beat the page should show: the first one that is not approved."""
    return next((s["beat_id"] for s in status(run_dir) if s["status"] != "approved"), None)


def all_approved(run_dir: Path) -> bool:
    return next_pending(run_dir) is None


# ----------------------------------------------------------------------
# Edits
# ----------------------------------------------------------------------

def _deep_merge(target: Dict[str, Any], patch: Dict[str, Any]) -> None:
    for key, value in patch.items():
        if value is None:
            target.pop(key, None)
        elif isinstance(value, dict) and isinstance(target.get(key), dict):
            _deep_merge(target[key], value)
        else:
            target[key] = value


def merge_override(run_dir: Path, beat: str, patch: Dict[str, Any]) -> Path:
    """Merge a patch of the override format into the beat's human file (a None value removes a key). The beat goes back to
    'changed': it must be compiled again and approved again."""
    if beat not in beat_ids(run_dir):
        raise ReviewError(f"Unknown beat {beat!r}.")
    path = _scenes_dir(run_dir) / f"overrides_{beat}.human.json"
    data = _read(path, {"shots": {}})
    data.setdefault("shots", {})
    _deep_merge(data, patch)
    _write(path, data)
    _set(run_dir, beat, "changed")
    return path


def nudge(run_dir: Path, beat: str, shot_id: str, uid: str, dx: float = 0.0, dy: float = 0.0, scale: Optional[float] = None,
          hidden: Optional[bool] = None, replace: bool = False) -> Dict[str, Any]:
    """Move a layer by dx, dy pixels (added to an earlier nudge unless replace=True), scale it about its centre, or hide it."""
    path = _scenes_dir(run_dir) / f"overrides_{beat}.human.json"
    current = (_read(path, {}).get("shots", {}).get(shot_id, {}).get("layers", {}).get(uid) or {})
    entry = dict(current)
    entry["dx"] = round((0.0 if replace else float(current.get("dx", 0.0))) + dx, 1)
    entry["dy"] = round((0.0 if replace else float(current.get("dy", 0.0))) + dy, 1)
    if scale is not None:
        if not 0.2 <= scale <= 3.0:
            raise ReviewError("scale must be between 0.2 and 3.0")
        entry["scale"] = round(scale, 3)
    if hidden is not None:
        entry["hidden"] = bool(hidden)
    merge_override(run_dir, beat, {"shots": {shot_id: {"layers": {uid: entry}}}})
    return entry


def unnudge(run_dir: Path, beat: str, shot_id: str, uid: str) -> None:
    merge_override(run_dir, beat, {"shots": {shot_id: {"layers": {uid: None}}}})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-run", required=True, help="the run's shared_context.json")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("approve-all")
    for name in ("approve", "reset"):
        sub.add_parser(name).add_argument("beat")
    n = sub.add_parser("nudge")
    n.add_argument("beat"); n.add_argument("shot"); n.add_argument("uid")
    n.add_argument("--dx", type=float, default=0.0); n.add_argument("--dy", type=float, default=0.0)
    n.add_argument("--scale", type=float, default=None); n.add_argument("--hide", action="store_true", default=None)
    n.add_argument("--replace", action="store_true", help="set the offset instead of adding to an earlier one")
    u = sub.add_parser("unnudge")
    u.add_argument("beat"); u.add_argument("shot"); u.add_argument("uid")
    args = parser.parse_args()
    run_dir = Path(args.from_run).resolve().parent
    if args.cmd == "status":
        for s in status(run_dir):
            print(f"  {s['beat_id']:<10}{s['status']:<10}{s.get('at', '')}")
        print("next to review:", next_pending(run_dir) or "(all approved)")
    elif args.cmd == "approve":
        approve(run_dir, args.beat)
    elif args.cmd == "reset":
        reset(run_dir, args.beat)
    elif args.cmd == "approve-all":
        for b in beat_ids(run_dir):
            approve(run_dir, b)
    elif args.cmd == "nudge":
        print(nudge(run_dir, args.beat, args.shot, args.uid, args.dx, args.dy, args.scale, args.hide, args.replace))
        print("Compile the run again (python -m engines.video.scene_compiler --from-run ...) to see it.")
    elif args.cmd == "unnudge":
        unnudge(run_dir, args.beat, args.shot, args.uid)
    if args.cmd in ("approve", "reset", "approve-all"):
        print("next to review:", next_pending(run_dir) or "(all approved)")


if __name__ == "__main__":
    main()
