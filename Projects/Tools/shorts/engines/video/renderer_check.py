"""
Kestrel Shorts - Renderer check
===============================

The agents choose NAMES from the catalogs (creative/catalogs/visual_catalog.py); the scene compiler and Remotion give
those names meaning. This report shows, for every vocabulary, which names nothing draws yet, so a plan never asks for
something the renderer ignores. It also lists what the active themes use that is not drawn, which is what matters first.

  Remotion   a name counts as drawn when it appears in quotes in the Remotion file(s) that draw that kind of thing
             (see DOMAINS: add a file there when you add a component). catalog.generated.ts is never scanned.
  Compiler   transitions need a frame count in scene_compiler.TRANSITION_FRAMES; picture motions need an entry in
             scene_compiler.IMAGE_MOTION; a name in TRANSITION_FALLBACK is replaced by another one.

    python -m engines.video.renderer_check              report
    python -m engines.video.renderer_check --write-ts   also write Remotion\\src\\kestrel\\catalog.generated.ts
                                                        (every name as a TypeScript type, so `npx tsc --noEmit` flags
                                                        each switch that does not handle a new name)
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core import config
from creative.catalogs import visual_catalog as vc

REMOTION_DIR = Path(getattr(config, "REMOTION_DIR", r"C:\AI_Studio\Projects\Remotion"))
SRC = REMOTION_DIR / "src" / "kestrel"
GENERATED = "catalog.generated.ts"
THEMES_DIR = Path(config.SHORTS_ROOT) / "core" / "registry" / "themes"

# vocabulary -> (catalog, the Remotion files that draw it)
DOMAINS: Dict[str, Tuple[Dict[str, Any], List[str]]] = {
    "element kinds": (vc.ELEMENT_KINDS, ["Layers.tsx", "Elements.tsx"]),
    "text motions": (vc.TEXT_MOTIONS, ["Layers.tsx", "TextMotion.tsx"]),
    "transitions": (vc.TRANSITIONS, ["Beat.tsx", "Transitions.tsx"]),
    "backdrops": (vc.BACKDROPS, ["Backdrop.tsx"]),
    "overlays": (vc.OVERLAYS, ["Backdrop.tsx"]),
    "easings": (vc.EASINGS, ["util.ts"]),
    "avatar motions": (vc.AVATAR_MOTIONS, ["Layers.tsx"]),
    "particle motions": (vc.PARTICLE_MOTIONS, ["Particles.tsx"]),
}
# names that are the default branch of their component (drawn without ever being written in quotes)
IMPLICIT = {"text motions": {"fade"}, "backdrops": {"flat"}, "easings": {"ease_in_out_cubic"}, "avatar motions": {"static"},
            "transitions": {"cut"}}
TYPE_NAMES = {"element kinds": ("ELEMENT_KINDS", "ElementKind"), "text motions": ("TEXT_MOTIONS", "TextMotion"),
              "transitions": ("TRANSITIONS", "TransitionName"), "backdrops": ("BACKDROPS", "BackdropName"),
              "overlays": ("OVERLAYS", "OverlayName"), "easings": ("EASINGS", "EasingName"),
              "avatar motions": ("AVATAR_MOTIONS", "AvatarMotion"), "particle motions": ("PARTICLE_MOTIONS", "ParticleMotion")}


def _sources(files: List[str]) -> Tuple[str, List[str]]:
    found = [f for f in files if (SRC / f).is_file() and f != GENERATED]
    return "\n".join((SRC / f).read_text(encoding="utf-8-sig") for f in found), found


def _drawn(name: str, text: str) -> bool:
    return re.search(rf"[\"'`]{re.escape(name)}[\"'`]", text) is not None


def _compiler() -> Optional[Any]:
    try:
        from engines.video import scene_compiler as sc
        return sc
    except Exception as exc:                                  # the report must still work without the compiler's libraries
        print(f"(the scene compiler could not be imported, so its tables are not checked: {type(exc).__name__}: {exc})")
        return None


def _themes() -> List[Dict[str, Any]]:
    out = []
    for path in sorted(THEMES_DIR.glob("*.json")):
        try:
            out.append(json.loads(path.read_text(encoding="utf-8-sig")))
        except ValueError as exc:
            print(f"(theme {path.name} is not valid JSON: {exc})")
    return out


def check() -> Dict[str, Any]:
    result: Dict[str, Any] = {"domains": {}, "compiler": {}, "themes": []}
    for label, (catalog, files) in DOMAINS.items():
        text, found = _sources(files)
        result["domains"][label] = {"files": found, "missing_files": [f for f in files if f not in found],
                                    "drawn": [n for n in catalog if _drawn(n, text) or (found and n in IMPLICIT.get(label, ()))],
                                    "not_drawn": [n for n in catalog if not (_drawn(n, text) or (found and n in IMPLICIT.get(label, ())))]}
    sc = _compiler()
    if sc is not None:
        frames = getattr(sc, "TRANSITION_TIMING", getattr(sc, "TRANSITION_FRAMES", {}))
        fallback = getattr(sc, "TRANSITION_FALLBACK", {})
        result["compiler"]["transitions without a frame count"] = [n for n in vc.TRANSITIONS if n not in frames and n not in fallback]
        motions = getattr(sc, "IMAGE_MOTION", {})
        result["compiler"]["picture motions the compiler does not know"] = [n for n in {**vc.IMAGE_MOTIONS, **vc.SUBJECT_MOTIONS} if n not in motions]
    for theme in _themes():
        motion = theme.get("motion") or {}
        used = {"text motions": motion.get("text", []), "transitions": theme.get("transitions", []), "overlays": theme.get("overlays", [])}
        gaps = []
        for label, names in used.items():
            not_drawn = set(result["domains"][label]["not_drawn"])
            gaps += [f"{label[:-1] if label.endswith('s') else label} {n!r}" for n in names if n in not_drawn]
        gaps += [f"picture motion {n!r}" for n in motion.get("image", []) if sc is not None and n not in getattr(sc, "IMAGE_MOTION", {})]
        result["themes"].append({"theme": theme.get("theme_id", "?"), "gaps": gaps})
    return result


def write_ts(result: Dict[str, Any]) -> Path:
    lines = ["// Generated by engines/video/renderer_check.py --write-ts. Do not edit.", ""]
    for label, (catalog, _files) in DOMAINS.items():
        const, type_name = TYPE_NAMES[label]
        lines += [f"export const {const} = [{', '.join(json.dumps(n) for n in catalog)}] as const;",
                  f"export type {type_name} = (typeof {const})[number];", ""]
    path = SRC / GENERATED
    SRC.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-ts", action="store_true")
    args = parser.parse_args()
    if not SRC.is_dir():
        raise SystemExit(f"Remotion's src/kestrel folder was not found: {SRC} (set REMOTION_DIR in core/config.py)")
    result = check()
    print("Drawn by Remotion, per vocabulary (a name counts when it appears in quotes in the files that draw it):")
    for label, info in result["domains"].items():
        total = len(info["drawn"]) + len(info["not_drawn"])
        files = ", ".join(info["files"]) or "no file yet"
        print(f"\n  {label}: {len(info['drawn'])}/{total} drawn   [{files}]")
        if info["not_drawn"]:
            print("    not drawn: " + ", ".join(info["not_drawn"]))
    for label, names in result["compiler"].items():
        if names:
            print(f"\n  {label}: {', '.join(names)}")
    print("\nUsed by the themes but not drawn:")
    for t in result["themes"]:
        print(f"  {t['theme']}: " + ("; ".join(t["gaps"]) if t["gaps"] else "nothing, everything it uses is drawn"))
    if args.write_ts:
        print(f"\nWrote {write_ts(result)}")


if __name__ == "__main__":
    main()
