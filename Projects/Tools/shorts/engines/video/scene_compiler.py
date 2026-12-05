"""
Kestrel Shorts - Scene compiler
===============================

The code half of the Frame Supervisor. It turns everything the directors decided into one SCENE FILE per beat,
the only thing Remotion has to read: no guessing, no layout maths and no decisions left for the renderer.

  Time        every shot starts when its cue phrase is spoken (found in the real word times of the voice track);
              a shot without a found cue is spaced evenly between its neighbours; none is shorter than
              MIN_SHOT_SECONDS. Shots and the beat are in frames (30 per second) counted from the start of the beat;
              layers inside a shot count from the start of that shot.
  Space       every rectangle comes from engines/visual/layout_spec.py (safe area, image slots, text fitting,
              the avatar's visible pixels, the subtitle strip), so Remotion never decides where anything goes.
  Pictures    from the asset analyzer: where the eye goes (focus) so crops land on the subject, and whether a
              landscape picture becomes a framed card instead of a heavy crop of a portrait screen.
  Sound       the voice file of the beat, music and ambience beds (with a loudness point per sentence), and the sound
              effects, all as frames.
  Notes       anything the compiler had to compromise on (an overloaded shot, an avatar with no free corner).

Human changes arrive later as an overrides file per beat; the scene is always rebuilt from plan + overrides.

    python -m engines.video.scene_compiler --from-run <shared_context.json> [--beat beat_1] [--no-stage]

Writes runs/<run>/scenes/scene_<beat>.json, scene_index.json and preview_<beat>.png (a wireframe of every shot).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from core import config
from core.geometry import Rect
from engines.visual import asset_analyzer as aa
from engines.visual import layout_spec as ls

FPS = 30
MIN_SHOT_SECONDS = 1.2
TRANSITION_FRAMES = {"cut": 0, "fade": 10, "slide": 12, "wipe": 12}
TRANSITION_FALLBACK = {"page_tear": "wipe"}                                # not drawn yet
MOTION_TRANSITION_FRAMES = {"zoom_through": 14, "flip": 16, "clock_wipe": 18, "whip_pan": 10, "flash": 10, "iris": 18, "glitch": 12}
TRANSITION_TIMING = {**TRANSITION_FRAMES, **MOTION_TRANSITION_FRAMES}      # frames of every transition Remotion draws
CARD_MAX_WORDS, CARD_MAX_CHARS, KINETIC_MAX_WORDS = 3, 18, 2
CARD_TAIL_FRAMES = 6                                                       # a card stays a moment after its last word
TEXT_DELAY_S = {"attention": 0.15, "explanatory": 0.7}                     # appears this long after the shot starts
TEXT_HOLD_S = {"attention": 2.8, "explanatory": 5.0}                       # and stays at most this long
BAND_GAP = 10                                                              # between full-screen pictures of a stack or grid
SCRIM = {"top": 0.5, "bottom": 0.62}                                       # darkening at the screen's edges over pictures
BACKFILL_BLUR, BACKFILL_DIM = 36, 0.5                                      # the blurred copy behind a wide picture
ELEMENT_FILL_BLUR, ELEMENT_FILL_DIM = 44, 0.66                            # a picture of the beat, blurred, behind a shot with no picture
STAGGER_FRAMES = 6                                                         # between pictures of a stack or grid
CARD_ASPECT = 0.85                                                         # wider pictures become framed cards
TEXT_PAD = 28
MIN_ELEMENT_HEIGHT = 420                                                    # an element needs at least this much height
AVATAR_ANCHORS = (("bottom_right", "lower_right", "bottom_left"), ("bottom_left", "lower_left", "bottom_right"))
IMAGE_MOTION: Dict[str, Dict[str, Any]] = {           # the catalog's subject motions plus camera moves
    "static": {"scale": (1.0, 1.0), "pan": ((0, 0), (0, 0))},
    "shake_light": {"scale": (1.03, 1.03), "pan": ((0, 0), (0, 0)), "shake": 0.004},
    "wobble": {"scale": (1.0, 1.0), "pan": ((0, 0), (0, 0)), "wobble": 2.0},
    "bob": {"scale": (1.0, 1.0), "pan": ((0, 0), (0, 0)), "bob": 0.012},
    "float": {"scale": (1.0, 1.04), "pan": ((0, 0.01), (0, -0.01)), "bob": 0.008},
    "pop_in": {"scale": (1.0, 1.0), "pan": ((0, 0), (0, 0)), "enter": "pop_in"},
    "slide_in": {"scale": (1.0, 1.0), "pan": ((0, 0), (0, 0)), "enter": "slide_in"},
    "slow_zoom_in": {"scale": (1.0, 1.12), "pan": ((0, 0), (0, 0))},
    "slow_zoom_out": {"scale": (1.12, 1.0), "pan": ((0, 0), (0, 0))},
    "pan_left": {"scale": (1.12, 1.12), "pan": ((0.03, 0), (-0.03, 0))},
    "pan_right": {"scale": (1.12, 1.12), "pan": ((-0.03, 0), (0.03, 0))},
    "pan_up": {"scale": (1.12, 1.12), "pan": ((0, 0.03), (0, -0.03))},
    "pan_down": {"scale": (1.12, 1.12), "pan": ((0, -0.03), (0, 0.03))},
    "drift": {"scale": (1.06, 1.1), "pan": ((-0.012, 0.01), (0.012, -0.01))},
}
DEFAULT_PALETTE = {"background": "#14161B", "surface": "#1F2229", "accent": "#E3A93B", "accent_alt": "#4FA3A5",
                   "highlight": "#F2F2F2", "text": "#F4F1EA", "text_dark": "#14161B"}


class SceneError(RuntimeError):
    pass


def _norm(word: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(word).lower())


FOCUS_ANCHORS: Dict[str, Tuple[float, float]] = {"top": (0.5, 0.18), "upper": (0.5, 0.34), "center": (0.5, 0.5), "lower": (0.5, 0.66),
                                                  "left": (0.22, 0.5), "right": (0.78, 0.5)}      # where a crop should land ("auto" = analyzer)
ZOOMS = (1.0, 1.1, 1.2, 1.3)
TRANSITIONS = tuple(TRANSITION_FRAMES)
TEXT_ZONES = ("top", "middle", "lower")


def _deep_merge(target: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _deep_merge(target[key], value)
        else:
            target[key] = value
    return target


def load_overrides(scenes_dir: Path, beat_id: str, include_supervisor: bool = True, include_motion: bool = True) -> Dict[str, Any]:
    """The changes laid over the plan for one beat. overrides_<beat>.json is the supervisor's; overrides_<beat>.human.json is
    yours (the review page writes it) and is read last, so a human choice always wins and a new supervisor run never erases it.
    Shape: {"shots": {shot_id: {transition, subtitles, avatar, start_word, shift_frames,
                               text: {drop: [i], edit: {i: "new text"}, zone},
                               pictures: {media_id: {zoom, focus, motion, src}}}}}"""
    merged: Dict[str, Any] = {"shots": {}}
    names = ([f"overrides_{beat_id}.json"] if include_supervisor else []) + \
            ([f"overrides_{beat_id}.motion.json"] if include_supervisor and include_motion else []) + [f"overrides_{beat_id}.human.json"]
    for name in names:
        path = Path(scenes_dir) / name
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            raise SceneError(f"{path} is not valid JSON: {exc}") from exc
        for shot_id, change in (data.get("shots") or {}).items():
            _deep_merge(merged["shots"].setdefault(shot_id, {}), change)
    return merged


def _apply_shot_overrides(shot: Dict[str, Any], ov: Dict[str, Any]) -> Dict[str, Any]:
    """A changed copy of the plan's shot. Text indices count the plan's text list as it was written."""
    shot = dict(shot)
    if ov.get("transition"):
        shot["transition_in"] = ov["transition"]
    if ov.get("subtitles"):
        shot["subtitle_style"] = ov["subtitles"]
    if ov.get("avatar") is False:
        shot["avatar"] = None
    text_ov = ov.get("text") or {}
    items = [dict(t) for t in (shot.get("text") or [])]
    for index, content in (text_ov.get("edit") or {}).items():
        if 0 <= int(index) < len(items):
            items[int(index)]["content"] = content
    for kind, motion in (text_ov.get("motion_by_kind") or {}).items():       # the Motion Director's choice, by kind of text
        for item in items:
            if item.get("kind") == kind or (kind == "explanatory" and item.get("kind") != "attention"):
                item["motion"] = motion
    dropped = {int(i) for i in (text_ov.get("drop") or [])}
    shot["text"] = [t for i, t in enumerate(items) if i not in dropped]
    shot["_zone"] = text_ov.get("zone")
    shot["_fast"] = bool(ov.get("fast"))
    shot["_nudges"] = ov.get("layers") or {}
    if ov.get("backdrop"):
        shot["backdrop"] = dict(ov["backdrop"])
    if ov.get("overlays") is not None:
        shot["overlays"] = list(ov["overlays"])
    element_ov = ov.get("element") or {}                  # from the pacing pass or from you: drop it, or keep only some steps
    if element_ov.get("drop"):
        shot["elements"] = []
    elif element_ov.get("keep") is not None:
        trimmed = []
        for element in shot.get("elements") or []:
            element = dict(element)
            body = dict(element.get("content") or {})
            for key in ("steps", "items"):
                if isinstance(body.get(key), list):
                    body[key] = [x for i, x in enumerate(body[key]) if i in element_ov["keep"]]
            element["content"] = body
            trimmed.append(element)
        shot["elements"] = trimmed
    pictures = ov.get("pictures") or {}
    media = []
    for m in shot.get("media") or []:
        m = dict(m)
        if (pictures.get(m["media_id"]) or {}).get("motion"):
            m["motion"] = pictures[m["media_id"]]["motion"]
        media.append(m)
    shot["media"] = media
    shot["_pictures"] = pictures
    return shot


def _rect(r: Rect) -> Dict[str, float]:
    return {"x": round(r.x, 1), "y": round(r.y, 1), "w": round(r.width, 1), "h": round(r.height, 1)}


# ----------------------------------------------------------------------
# Time: words and shot starts
# ----------------------------------------------------------------------

def beat_words(timing: Dict[str, Any], voice_lines: Dict[str, Dict[str, Any]], beat_id: str) -> List[Dict[str, Any]]:
    words: List[Dict[str, Any]] = []
    for unit in timing["units"]:
        if unit["beat_id"] != beat_id:
            continue
        lean = {_norm(w) for phrase in (voice_lines.get(unit["unit_id"], {}).get("emphasis") or []) for w in phrase.split()}
        for w in unit["words"]:
            words.append({"text": w["text"], "norm": _norm(w["text"]), "start": w["start"], "end": w["end"],
                          "unit_id": unit["unit_id"], "emphasis": _norm(w["text"]) in lean})
    return words


def _find_cue(words: List[Dict[str, Any]], cue: str, after: int) -> Optional[Tuple[int, int]]:
    """(index of the first word, number of words matched) of the cue in the narration, searching from `after`.
    The whole phrase is tried first, then its first three words, then its first two."""
    want = [t for t in (_norm(x) for x in cue.split()) if t]
    for size in dict.fromkeys((len(want), min(3, len(want)), min(2, len(want)))):
        part = want[:size]
        if not part:
            continue
        for i in range(after, len(words) - len(part) + 1):
            if [w["norm"] for w in words[i:i + len(part)]] == part:
                return i, len(part)
    return None


def shot_starts(shots: List[Dict[str, Any]], words: List[Dict[str, Any]], start_s: float, end_s: float,
                notes: List[str], forced: Optional[Dict[int, int]] = None) -> List[float]:
    n = len(shots)
    starts: List[Optional[float]] = [None] * n
    starts[0] = start_s
    cursor = 0
    for i in range(1, n):
        cue = str(shots[i].get("cue") or "").strip()
        if not cue:
            continue
        found = _find_cue(words, cue, cursor)
        if found is None:
            notes.append(f"{shots[i].get('shot_id')}: cue {cue!r} not found in the narration, shot spaced evenly")
        else:
            starts[i] = words[found[0]]["start"]
            cursor = found[0] + found[1]
    for index, word in (forced or {}).items():                           # a start chosen by the supervisor or by you wins
        if 0 < index < n and 0 <= word < len(words):
            starts[index] = words[word]["start"]
    i = 1
    while i < n:
        if starts[i] is not None:
            i += 1
            continue
        j = i
        while j < n and starts[j] is None:
            j += 1
        left = starts[i - 1]
        right = starts[j] if j < n else end_s
        for k in range(i, j):
            starts[k] = left + (right - left) * (k - i + 1) / (j - i + 1)
        i = j
    out = [float(s) for s in starts]                                    # type: ignore[arg-type]
    if (end_s - start_s) < MIN_SHOT_SECONDS * n:                         # too short for every shot: spread evenly
        return [start_s + (end_s - start_s) * k / n for k in range(n)]
    for k in range(1, n):
        out[k] = max(out[k], out[k - 1] + MIN_SHOT_SECONDS)
    for k in range(n - 1, 0, -1):
        limit = (out[k + 1] if k + 1 < n else end_s) - MIN_SHOT_SECONDS
        out[k] = min(out[k], limit)
    for k in range(1, n):
        out[k] = max(out[k], out[k - 1] + 0.001)
    return out


# ----------------------------------------------------------------------
# Pictures
# ----------------------------------------------------------------------

def _owner(media_id: str, by_id: Dict[str, Dict[str, Any]]) -> str:
    seen: set = set()
    while by_id.get(media_id, {}).get("source") == "reuse" and by_id[media_id].get("ref") in by_id and media_id not in seen:
        seen.add(media_id)
        media_id = by_id[media_id]["ref"]
    return media_id


def _image_file(images_dir: Path, owner_id: str, cutout: bool) -> Optional[Path]:
    files = sorted(images_dir.glob(f"{owner_id}_*.png"))
    cut = [f for f in files if f.stem.endswith("_cutout")]
    plain = [f for f in files if not f.stem.endswith("_cutout")]
    if cutout and cut:
        return cut[0]
    return plain[0] if plain else (cut[0] if cut else None)


def _motion(name: str, tile: bool, easing: str, hold: int) -> Dict[str, Any]:
    spec = IMAGE_MOTION.get(name, IMAGE_MOTION["static"])
    (s0, s1), (p0, p1) = spec["scale"], spec["pan"]
    k = 0.5 if tile else 1.0                                              # smaller moves on small pictures
    out = {"name": name if name in IMAGE_MOTION else "static", "scale": [round(1 + (s0 - 1) * k, 3), round(1 + (s1 - 1) * k, 3)],
           "pan": [[round(p0[0] * k, 4), round(p0[1] * k, 4)], [round(p1[0] * k, 4), round(p1[1] * k, 4)]],
           "easing": easing, "frames": hold}
    out.update({key: spec[key] for key in ("bob", "wobble", "shake") if key in spec})
    return out


def _full_slots(kind: str, n: int) -> List[Rect]:
    """Pictures bleed over the whole screen, which is more immersive than leaving the bottom third empty. The apps may
    cover the lowest part, so the subject is kept in the safe area by the crop focus. A stack is full-width bands; a
    grid is two columns (an odd last picture takes the full width)."""
    canvas = ls.CANVAS
    if kind == "grid" and n >= 3:
        cols, rows = 2, -(-n // 2)
    elif kind == "stack":
        cols, rows = 1, n
    else:
        return [canvas] * n
    cell_w = (canvas.width - BAND_GAP * (cols - 1)) / cols
    cell_h = (canvas.height - BAND_GAP * (rows - 1)) / rows
    rects: List[Rect] = []
    for i in range(n):
        r, c = divmod(i, cols)
        rects.append(Rect(c * (cell_w + BAND_GAP), r * (cell_h + BAND_GAP), cell_w, cell_h))
    if cols == 2 and n % 2 == 1:
        last = rects[-1]
        rects[-1] = Rect(0, last.y, canvas.width, last.height)
    return rects


def _cutout_rect(analysis: Dict[str, Any]) -> Rect:
    """Where the whole PNG goes so that its visible part is centred in the content area, about 80% of its width."""
    content = ls.content_rect()
    x0, y0, x1, y1 = analysis["alpha_box"]
    vis_w, vis_h = (x1 - x0), (y1 - y0)
    width_px, height_px = analysis["size"]
    scale = min(content.width * 0.8 / (vis_w * width_px), content.height * 0.7 / (vis_h * height_px))
    w, h = width_px * scale, height_px * scale
    cx, cy = content.x + content.width / 2, content.y + content.height * 0.46
    return Rect(cx - (x0 + vis_w / 2) * w, cy - (y0 + vis_h / 2) * h, w, h)


# ----------------------------------------------------------------------
# Subtitles
# ----------------------------------------------------------------------

def make_cards(words: List[Dict[str, Any]], shot_from: int, shot_frames: int, beat_start_s: float, style: str) -> List[Dict[str, Any]]:
    limit = KINETIC_MAX_WORDS if style == "kinetic" else CARD_MAX_WORDS
    groups: List[List[Dict[str, Any]]] = []
    current: List[Dict[str, Any]] = []
    for w in words:
        current.append(w)
        text_len = sum(len(x["text"]) for x in current) + len(current) - 1
        if len(current) >= limit or text_len > CARD_MAX_CHARS or (len(current) >= 2 and re.search(r"[.,;:?!\u2014]$", w["text"])):
            groups.append(current)
            current = []
    if current:
        groups.append(current)

    def frame(t: float) -> int:
        return round((t - beat_start_s) * FPS) - shot_from

    cards = []
    for i, group in enumerate(groups):
        begin = max(0, frame(group[0]["start"]))
        nxt = frame(groups[i + 1][0]["start"]) if i + 1 < len(groups) else frame(group[-1]["end"]) + CARD_TAIL_FRAMES
        end = max(begin + 3, min(nxt, shot_frames))
        cards.append({"from": begin, "to": end, "words": [
            {"text": w["text"], "from": max(0, frame(w["start"])), "to": max(0, frame(w["end"])), "emphasis": w["emphasis"]} for w in group]})
    return cards


# ----------------------------------------------------------------------
# One shot
# ----------------------------------------------------------------------

def _nudge_rect(rect: Dict[str, float], n: Dict[str, Any], pivot: Tuple[float, float]) -> None:
    """Scale a rectangle about a point, then move it. Rectangles are {x, y, w, h} in canvas pixels."""
    scale = float(n.get("scale") or 1.0)
    px, py = pivot
    rect["x"] = round(px + (rect["x"] - px) * scale + float(n.get("dx") or 0.0), 1)
    rect["y"] = round(py + (rect["y"] - py) * scale + float(n.get("dy") or 0.0), 1)
    rect["w"] = round(rect["w"] * scale, 1)
    rect["h"] = round(rect["h"] * scale, 1)


def _apply_nudges(sid: str, layers: List[Dict[str, Any]], subtitles: Dict[str, Any], nudges: Dict[str, Any]) -> None:
    """Gives every layer of a shot a stable `uid` (what a click in the review page names) and applies the human nudges
    {uid: {dx, dy, scale, hidden}}: move by pixels, scale about the layer's own centre, or hide. Changes the lists in place."""
    seen: Dict[str, int] = {}
    for layer in layers:
        if layer["type"] == "image":
            uid = f"{sid}/{layer['id']}"
        elif layer["type"] == "text":
            uid = f"{sid}/text:{layer['kind']}"
        elif layer["type"] == "element":
            uid = f"{sid}/element:{layer.get('id')}"
        else:
            uid = f"{sid}/avatar"
        seen[uid] = seen.get(uid, 0) + 1
        layer["uid"] = uid if seen[uid] == 1 else f"{uid}#{seen[uid]}"
    subtitles["uid"] = f"{sid}/subtitles"
    kept = []
    for layer in layers:
        n = nudges.get(layer["uid"]) or {}
        if n.get("hidden"):
            continue
        if n.get("dx") or n.get("dy") or (n.get("scale") and float(n["scale"]) != 1.0):
            r = layer["rect"]
            pivot = (r["x"] + r["w"] / 2, r["y"] + r["h"] / 2)
            _nudge_rect(r, n, pivot)
            if layer.get("visible"):                                       # an avatar: its visible pixels move with the picture
                _nudge_rect(layer["visible"], n, pivot)
            if layer.get("font_px"):
                layer["font_px"] = round(layer["font_px"] * float(n.get("scale") or 1.0))
        kept.append(layer)
    layers[:] = kept
    n = nudges.get(subtitles["uid"]) or {}
    if n.get("dx") or n.get("dy"):
        subtitles["rect"]["x"] = round(subtitles["rect"]["x"] + float(n.get("dx") or 0.0), 1)
        subtitles["rect"]["y"] = round(subtitles["rect"]["y"] + float(n.get("dy") or 0.0), 1)


def compile_shot(shot: Dict[str, Any], frames: int, from_frame: int, ctx: Dict[str, Any], words: List[Dict[str, Any]],
                 beat_start_s: float, notes: List[str]) -> Dict[str, Any]:
    palette, plan_by_id, images_dir = ctx["palette"], ctx["media_by_id"], ctx["images_dir"]
    layout = str(shot.get("layout") or "single")
    kind = layout.split("_")[0]
    easing = shot.get("easing") or "ease_in_out_cubic"
    sid = str(shot.get("shot_id"))
    shot = _apply_shot_overrides(shot, ctx.get("shot_overrides", {}).get(sid, {}))
    layers: List[Dict[str, Any]] = []
    blockers: List[Rect] = []                                            # text and elements: subtitles must not cover them

    # ---- backdrop
    backdrop = shot.get("backdrop")
    if not backdrop:                                                     # no picture behind: a shaped backdrop, not a blank screen
        number = int((re.findall(r"\d+", sid) or ["0"])[-1])
        backdrop = {"type": "gradient" if number % 2 else "spotlight", "color": "surface"} if not shot.get("media") else \
                   {"type": "flat", "color": "background"}
    color_name = backdrop.get("color", "background")
    shot_backdrop = {"type": backdrop.get("type") or backdrop.get("kind", "flat"), "color": palette.get(color_name, palette["background"]),
                     "color_alt": palette.get("accent_alt", palette.get("accent", "#E3A93B"))}

    # ---- text, measured and placed from the top of the content area
    content = ls.content_rect()
    texts = [t for t in (shot.get("text") or []) if str(t.get("content", "")).strip()]
    cursor_y = content.y
    text_layers: List[Dict[str, Any]] = []
    for item in sorted(texts, key=lambda t: 0 if t.get("kind") == "attention" else 1):
        tkind = "attention" if item.get("kind") == "attention" else "explanatory"
        region = Rect(content.x, cursor_y, content.width, min(content.height * (0.2 if tkind == "attention" else 0.16), content.bottom - cursor_y))
        fit = ls.fit_text(str(item["content"]).strip(), tkind, region)
        width = min(region.width, fit["width"] + 2 * TEXT_PAD)
        box = ls.anchor_rect("top_center", width, min(region.height, fit["height"] + 2 * TEXT_PAD), region)
        if not fit["fits"]:
            notes.append(f"{sid}: the {tkind} text does not fit at its smallest size")
        delay = round((0.05 if shot.get("_fast") else TEXT_DELAY_S[tkind]) * FPS)
        text_layers.append({"type": "text", "kind": tkind, "content": str(item["content"]).strip(), "lines": fit["lines"],
                            "font_px": fit["font_px"], "rect": _rect(box), "from": min(delay, max(0, frames - 6)),
                            "frames": min(round(TEXT_HOLD_S[tkind] * FPS), frames), "motion": item.get("motion") or "fade",
                            "panel": tkind == "explanatory"})
        blockers.append(box)
        cursor_y = box.bottom + ls.GUTTER

    zone = shot.get("_zone")
    if zone in ("middle", "lower") and text_layers and not shot.get("elements"):     # the supervisor or you moved the text block
        first_top = min(l["rect"]["y"] for l in text_layers)
        block = max(l["rect"]["y"] + l["rect"]["h"] for l in text_layers) - first_top
        target = content.y + (content.height - block) / 2 if zone == "middle" else content.bottom - block
        dy = target - first_top
        for l in text_layers:
            l["rect"]["y"] = round(l["rect"]["y"] + dy, 1)
        blockers = [Rect(b.x, b.y + dy, b.width, b.height) for b in blockers]
        cursor_y += dy

    # ---- avatar: placed before the elements, so an element never lands under it
    avatar = shot.get("avatar")
    avatar_layer: Optional[Dict[str, Any]] = None
    bottom_limit = content.bottom
    if avatar and ctx.get("avatar_loader"):
        try:
            geometry, path = ctx["avatar_loader"](avatar["character_id"], avatar.get("pose_id"))
            order = ctx["cast"].index(avatar["character_id"]) if avatar["character_id"] in ctx["cast"] else 0
            placed = None
            sizes = [str(avatar.get("size") or "medium")]
            if "small" not in sizes:
                sizes.append("small")                                   # text or an element needs room: try a smaller avatar
            for size in sizes:
                for anchor in AVATAR_ANCHORS[order % 2]:
                    p = ls.avatar_placement(geometry, anchor, size)
                    if any(p["visible"].intersects(b) for b in blockers):
                        continue
                    if shot.get("elements") and p["visible"].y - ls.GUTTER - cursor_y < MIN_ELEMENT_HEIGHT:
                        continue
                    placed = (anchor, p)
                    break
                if placed:
                    break
            if placed is None:
                notes.append(f"{sid}: no free corner or no room beside the element, avatar left out")
            else:
                anchor, p = placed
                if shot.get("elements"):
                    bottom_limit = p["visible"].y - ls.GUTTER
                if placed is not None:
                    avatar_layer = {"type": "avatar", "character_id": avatar["character_id"], "pose_id": avatar.get("pose_id"),
                                    "src": str(path), "rect": _rect(p["canvas"]), "visible": _rect(p["visible"]), "anchor": anchor,
                                    "motion": "bob", "from": 0, "frames": frames}
        except Exception as exc:
            notes.append(f"{sid}: avatar skipped ({type(exc).__name__}: {exc})")

    # ---- elements below the text
    elements: List[Dict[str, Any]] = []
    for element in shot.get("elements") or []:
        region = Rect(content.x, cursor_y, content.width, max(MIN_ELEMENT_HEIGHT, bottom_limit - cursor_y))
        entry = {"type": "element", "kind": element.get("kind"), "id": element.get("element_id") or element.get("id"),
                 "content": element.get("content") or {}, "rect": _rect(region), "from": round((0.1 if shot.get("_fast") else 0.3) * FPS), "frames": frames,
                 "easing": easing}
        body = entry["content"]
        items = body.get("steps") or body.get("items") or []
        if items and hasattr(ls, "list_fit"):
            try:
                fit = ls.list_fit([str(x) for x in items], region)
                entry["font_px"], entry["fits"] = fit.get("font_px"), fit.get("fits", True)
                if not fit.get("fits", True):
                    notes.append(f"{sid}: the {element.get('kind')} element does not fit its area")
            except Exception as exc:                                    # a measuring problem must not stop the compile
                notes.append(f"{sid}: could not measure the {element.get('kind')} element ({exc})")
        elements.append(entry)
        blockers.append(region)

    # ---- pictures
    media = list(shot.get("media") or [])
    picture_layers: List[Dict[str, Any]] = []
    prepared: List[Tuple[Dict[str, Any], Path, Dict[str, Any], bool]] = []
    for m in media:
        owner = _owner(m["media_id"], plan_by_id)
        cut = bool(plan_by_id.get(owner, {}).get("cutout"))
        path = _image_file(images_dir, owner, cut)
        if path is None:
            notes.append(f"{sid}: no picture file for {m['media_id']} (made from {owner})")
            continue
        prepared.append((m, path, aa.analyze(path), cut))
    aspects = [a["aspect"] for _, _, a, _ in prepared] or [2 / 3]
    if prepared:
        mean_aspect = sum(aspects) / len(aspects)
        if kind in ("stack", "grid") and len(prepared) > 1:
            slots = [{"rect": r, "rotation": 0.0} for r in _full_slots(kind, len(prepared))]
        else:
            slots = ls.slots(layout, len(prepared), mean_aspect)
        tile = kind in ("stack", "grid", "scatter", "inset") and len(prepared) > 1
        for i, (m, path, analysis, cut) in enumerate(prepared):
            slot = slots[min(i, len(slots) - 1)]
            rect, fit_mode, card = slot["rect"], "cover", False
            if cut:
                rect, fit_mode = _cutout_rect(analysis), "contain"
            elif kind == "single" and analysis["aspect"] >= CARD_ASPECT:
                # a wide picture would lose most of its sides on a tall screen: a blurred copy fills the screen and the
                # sharp picture sits at full width in the safe area (where the apps do not cover it)
                safe = ls.safe_rect()
                width = ls.CANVAS.width
                height = min(safe.height, width / analysis["aspect"])
                picture_layers.append({"type": "image", "id": m["media_id"] + "_fill", "src": str(path), "rect": _rect(ls.CANVAS), "rotation": 0.0,
                                       "fit": "cover", "card": False, "cutout": False, "focus": analysis["focus"],
                                       "motion": _motion("slow_zoom_in", False, easing, frames), "from": 0, "frames": frames, "enter": "fade",
                                       "tone": analysis["tone"], "blur": BACKFILL_BLUR, "dim": BACKFILL_DIM})
                rect = ls.anchor_rect("center", width, height, safe)
                card = True
            motion_name = str(m.get("motion") or "static")
            if motion_name not in IMAGE_MOTION:
                notes.append(f"{sid}: picture motion {motion_name!r} is not drawn yet, using static")
            start = 0
            span = frames
            if kind == "sequence" and len(prepared) > 1:
                span = frames // len(prepared)
                start = i * span
                span = frames - start if i == len(prepared) - 1 else span + STAGGER_FRAMES
            elif tile:
                start = min(i * STAGGER_FRAMES, max(0, frames - 6))
                span = frames - start
            layer = {"type": "image", "id": m["media_id"], "src": str(path), "rect": _rect(rect), "rotation": slot.get("rotation", 0.0),
                     "fit": fit_mode, "card": card, "cutout": cut, "focus": analysis["focus"],
                     "motion": _motion(motion_name, tile or card, easing, span),
                     "from": start, "frames": span,
                     "enter": IMAGE_MOTION.get(motion_name, {}).get("enter") or ("pop_in" if cut else "fade"),
                     "tone": analysis["tone"]}
            change = (shot.get("_pictures") or {}).get(m["media_id"]) or {}
            if change.get("focus") in FOCUS_ANCHORS:
                layer["focus"] = list(FOCUS_ANCHORS[change["focus"]])
            if change.get("zoom") and not cut and float(change["zoom"]) in ZOOMS:
                layer["zoom"] = float(change["zoom"])
            if change.get("src") and Path(change["src"]).is_file():            # you swapped the picture
                layer["src"] = str(change["src"])
                if change.get("focus") not in FOCUS_ANCHORS:
                    layer["focus"] = aa.analyze(change["src"])["focus"]
            picture_layers.append(layer)
    fill_path = None if ctx.get("style", {}).get("no_picture_fill") else ctx.get("fill_for", {}).get(sid)
    if not any(not l["cutout"] for l in picture_layers) and fill_path is not None:   # only a cut-out or nothing: never a blank screen
        fill = aa.analyze(fill_path)
        picture_layers.insert(0, {"type": "image", "id": f"{sid}_fill", "src": str(fill_path), "rect": _rect(ls.CANVAS), "rotation": 0.0,
                               "fit": "cover", "card": False, "cutout": False, "focus": fill["focus"],
                               "motion": _motion("slow_zoom_in", False, easing, frames), "from": 0, "frames": frames, "enter": "fade",
                               "tone": "dark", "blur": ELEMENT_FILL_BLUR, "dim": ELEMENT_FILL_DIM})
        notes.append(f"{sid}: no sharp picture of its own, a blurred picture of the beat fills the background")
    layers = picture_layers + text_layers + elements + ([avatar_layer] if avatar_layer else [])

    # ---- subtitles
    style = shot.get("subtitle_style") or "regular"
    slot = ls.kinetic_rect() if style == "kinetic" else ls.subtitle_slot(blockers)
    if slot is None:
        slot = ls.subtitle_rect()
        notes.append(f"{sid}: no free strip for the subtitles, the shot is overloaded (they will lie over content)")
    in_shot = [w for w in words if from_frame <= round((w["start"] - beat_start_s) * FPS) < from_frame + frames]
    subtitles = {"style": style, "rect": _rect(slot), "cards": make_cards(in_shot, from_frame, frames, beat_start_s, style)}

    _apply_nudges(sid, layers, subtitles, shot.get("_nudges") or {})
    transition = shot.get("transition_in") or "cut"
    transition = TRANSITION_FALLBACK.get(transition, transition)
    return {"shot_id": sid, "from": from_frame, "frames": frames, "layout": layout, "intent": shot.get("intent", ""),
            "transition_in": {"type": transition, "frames": min(TRANSITION_TIMING.get(transition, 10), frames // 3)},
            "backdrop": shot_backdrop, "layers": layers, "subtitles": subtitles, "overlays": list(shot.get("overlays") or []),
            "easing": easing,
            "scrim": SCRIM if any(l["type"] == "image" and not l["cutout"] and not l.get("blur") for l in layers) else None}


# ----------------------------------------------------------------------
# Audio of a beat
# ----------------------------------------------------------------------

def _audio_src(kind: str, file: str) -> str:
    """The path of a library sound relative to Remotion's public folder (a bare file name lives in audio/<kind>/)."""
    if not file or "/" in file or "\\" in file:
        return file
    return f"audio/{kind}/{file}"


def beat_audio(timing: Dict[str, Any], beat_id: str, total_frames: int, beat_order: List[str], run_dir: Path) -> Dict[str, Any]:
    beat = timing["beats"][beat_id]
    start_s, end_s = beat["start"], beat["end"]
    events = timing.get("events", {})
    index = beat_order.index(beat_id)

    def frame(t: float) -> int:
        return round((t - start_s) * FPS)

    def beds(kind: str) -> List[Dict[str, Any]]:
        out = []
        for run in events.get(kind, []):
            if beat_order.index(run["from_beat"]) <= index <= beat_order.index(run["to_beat"]):
                out.append({"asset": run["asset"], "src": _audio_src(kind, run.get("file", "")), "offset_s": round(start_s - run["start"], 3),
                            "fade_in": run["fade_in"] if run["from_beat"] == beat_id else 0.0,
                            "fade_out": run["fade_out"] if run["to_beat"] == beat_id else 0.0})
        return out
    music = beds("music")
    points = [{"frame": max(0, frame(u["start"])), "db": timing["music_db"].get(u["unit_id"], -24.0)}
              for u in timing["units"] if u["beat_id"] == beat_id]
    voice_file = str(run_dir / beat["file"]) if beat.get("file") else ""
    return {"voice": {"src": voice_file, "db": timing.get("mix", {}).get("voice_db", -3.0)},
            "music": music, "ambience": beds("ambience"), "music_curve": points,
            "duck_db": timing.get("mix", {}).get("duck_db", -9.0),
            "sfx": [{"asset": e["asset"], "src": _audio_src("sfx", e.get("file", "")), "at": frame(e["at"]), "db": e.get("db", -24.0)}
                    for e in events.get("sfx", []) if start_s <= e["at"] < end_s],
            "dynamics": [{"type": e["type"], "at": frame(e["at"]), "frames": round(e["seconds"] * FPS), "db": e["db"]}
                         for e in events.get("dynamics", []) if start_s <= e["at"] < end_s]}


# ----------------------------------------------------------------------
# A whole beat, and a whole run
# ----------------------------------------------------------------------

def compile_beat(beat_id: str, plan: Dict[str, Any], timing: Dict[str, Any], voice_plan: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    shots = [s for s in plan["shots"] if s.get("beat_id") == beat_id]
    if not shots:
        raise SceneError(f"Beat {beat_id} has no shots in the visual plan.")
    voice_lines = {l["unit_id"]: l for l in voice_plan.get("lines", [])}
    words = beat_words(timing, voice_lines, beat_id)
    beat = timing["beats"][beat_id]
    start_s, end_s = beat["start"], beat["end"]
    total = round((end_s - start_s) * FPS)
    notes: List[str] = []
    changes = load_overrides(Path(ctx["run_dir"]) / "scenes", beat_id, ctx.get("use_supervisor", True), ctx.get("use_motion", True))["shots"]
    ctx["shot_overrides"] = changes
    forced = {i: int(changes[str(sh.get("shot_id"))]["start_word"]) for i, sh in enumerate(shots)
              if "start_word" in changes.get(str(sh.get("shot_id")), {})}
    starts = shot_starts(shots, words, start_s, end_s, notes, forced)
    froms = [round((s - start_s) * FPS) for s in starts]
    for i, sh in enumerate(shots):                                       # a nudge in frames, from you
        nudge = int(changes.get(str(sh.get("shot_id")), {}).get("shift_frames", 0))
        if nudge and i > 0:
            lower = froms[i - 1] + round(MIN_SHOT_SECONDS * FPS)
            upper = (froms[i + 1] if i + 1 < len(froms) else total) - round(MIN_SHOT_SECONDS * FPS)
            froms[i] = max(lower, min(upper, froms[i] + nudge))
    if ctx.get("pacing", True):
        from engines.video import pacing
        shots, froms = pacing.plan_beat(shots, froms, total, changes, words, start_s, notes, _apply_shot_overrides)
    pictures: List[Optional[Path]] = []
    for shot in shots:
        found = None
        for m in shot.get("media") or []:
            owner = _owner(m["media_id"], ctx["media_by_id"])
            if not ctx["media_by_id"].get(owner, {}).get("cutout"):
                found = _image_file(ctx["images_dir"], owner, False)
                if found:
                    break
        pictures.append(found)
    ctx["fill_for"] = {}
    for i, shot in enumerate(shots):
        if pictures[i] is not None:                                   # it has a sharp picture of its own
            continue
        near = next((pictures[j] for j in sorted(range(len(shots)), key=lambda k: abs(k - i)) if pictures[j]), None)
        if near is not None:
            ctx["fill_for"][str(shot.get("shot_id"))] = near
    compiled = []
    for i, shot in enumerate(shots):
        end_frame = froms[i + 1] if i + 1 < len(shots) else total
        compiled.append(compile_shot(shot, max(1, end_frame - froms[i]), froms[i], ctx, words, start_s, notes))
    return {"version": 1, "run_id": ctx["run_id"], "beat_id": beat_id, "fps": FPS, "width": ls.CANVAS.width, "height": ls.CANVAS.height,
            "start_s": round(start_s, 3), "frames": total, "theme": ctx["theme_subset"], "layout": ls.spec(),
            "shots": compiled, "audio": beat_audio(timing, beat_id, total, ctx["beat_order"], Path(ctx["run_dir"])), "notes": notes}


def stage_assets(scene: Dict[str, Any], run_id: str, public_dir: Path) -> None:
    """Copy the files a scene uses into Remotion's public folder and point `src` at them (relative, for staticFile)."""
    target = public_dir / "runs" / run_id
    for shot in scene["shots"]:
        for layer in shot["layers"]:
            if layer.get("type") in ("image", "avatar") and layer.get("src") and Path(layer["src"]).is_file():
                folder = "images" if layer["type"] == "image" else "avatars"
                (target / folder).mkdir(parents=True, exist_ok=True)
                shutil.copy2(layer["src"], target / folder / Path(layer["src"]).name)
                layer["src"] = f"runs/{run_id}/{folder}/{Path(layer['src']).name}"
    voice = scene["audio"]["voice"]
    if voice.get("src") and Path(voice["src"]).is_file():
        (target / "audio").mkdir(parents=True, exist_ok=True)
        shutil.copy2(voice["src"], target / "audio" / Path(voice["src"]).name)
        voice["src"] = f"runs/{run_id}/audio/{Path(voice['src']).name}"


def compile_run(plan: Dict[str, Any], timing: Dict[str, Any], voice_plan: Dict[str, Any], ctx: Dict[str, Any],
                only: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    scenes = {}
    for beat_id in timing["beats"]:
        if only and beat_id != only:
            continue
        scenes[beat_id] = compile_beat(beat_id, plan, timing, voice_plan, ctx)
    return scenes


# ----------------------------------------------------------------------
# Wireframe preview: see the layout of every shot without rendering anything
# ----------------------------------------------------------------------

def _mix(a: str, b: str, t: float) -> Tuple[int, int, int]:
    ca = tuple(int(a[i:i + 2], 16) for i in (1, 3, 5))
    cb = tuple(int(b[i:i + 2], 16) for i in (1, 3, 5))
    return tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))              # type: ignore[return-value]


def _paint_backdrop(size: Tuple[int, int], backdrop: Dict[str, Any]):
    from PIL import Image
    color, alt, kind = backdrop["color"], backdrop.get("color_alt", backdrop["color"]), backdrop.get("type", "flat")
    base = Image.new("RGB", size, color)
    if kind == "gradient":
        ramp = Image.linear_gradient("L").resize(size)
        return Image.composite(Image.new("RGB", size, _mix(color, alt, 0.22)), base, ramp)
    if kind == "spotlight":
        ramp = Image.radial_gradient("L").resize(size)                          # dark centre, light edges
        return Image.composite(Image.new("RGB", size, _mix(color, "#000000", 0.45)), Image.new("RGB", size, _mix(color, "#FFFFFF", 0.10)), ramp)
    return base


def preview(scene: Dict[str, Any], out: Path, scale: float = 0.3) -> None:
    """A wireframe of every shot, drawn from the scene file: where each picture, text, element, avatar and the subtitle
    strip will be. Text is wrapped like the renderer wraps it; the real fonts and animation are Remotion's."""
    import textwrap

    from PIL import Image, ImageDraw
    W, H = round(scene["width"] * scale), round(scene["height"] * scale)
    shots = scene["shots"]
    sheet = Image.new("RGB", (len(shots) * (W + 10) + 10, H + 56), (12, 12, 14))

    def px(r: Dict[str, float]) -> Tuple[int, int, int, int]:
        return round(r["x"] * scale), round(r["y"] * scale), round((r["x"] + r["w"]) * scale), round((r["y"] + r["h"]) * scale)

    for i, shot in enumerate(shots):
        panel = _paint_backdrop((W, H), shot["backdrop"])
        draw = ImageDraw.Draw(panel)
        for layer in shot["layers"]:
            box = px(layer["rect"])
            if layer["type"] == "image" and Path(layer["src"]).is_file():
                picture = Image.open(layer["src"]).convert("RGBA").resize((max(1, box[2] - box[0]), max(1, box[3] - box[1])))
                if layer["fit"] == "cover":
                    full = Image.open(layer["src"]).convert("RGBA")
                    ratio = max((box[2] - box[0]) / full.width, (box[3] - box[1]) / full.height)
                    resized = full.resize((round(full.width * ratio), round(full.height * ratio)))
                    fx, fy = layer["focus"]
                    left = round(min(max(0, fx * resized.width - (box[2] - box[0]) / 2), resized.width - (box[2] - box[0])))
                    top = round(min(max(0, fy * resized.height - (box[3] - box[1]) / 2), resized.height - (box[3] - box[1])))
                    picture = resized.crop((left, top, left + box[2] - box[0], top + box[3] - box[1]))
                if layer.get("blur"):
                    from PIL import ImageEnhance, ImageFilter
                    picture = ImageEnhance.Brightness(picture.filter(ImageFilter.GaussianBlur(layer["blur"] * scale / 2))).enhance(1 - layer.get("dim", 0))
                panel.paste(picture.convert("RGB"), box[:2], picture.split()[3])
                draw.rectangle(box, outline=(90, 160, 90))
            elif layer["type"] == "text":
                draw.rectangle(box, fill=(40, 40, 46) if layer["panel"] else None, outline=(230, 190, 60))
                wrapped = "\n".join(textwrap.wrap(layer["content"], max(8, (box[2] - box[0]) // 6)))
                draw.multiline_text((box[0] + 5, box[1] + 4), wrapped, fill=(255, 255, 255))
            elif layer["type"] == "element":
                steps = [str(x) for x in (layer["content"].get("steps") or layer["content"].get("items") or [])]
                draw.rectangle(box, outline=(90, 150, 230))
                if steps:
                    gap = 8
                    card_h = max(14, (box[3] - box[1] - gap * (len(steps) - 1)) // len(steps))
                    for k, step in enumerate(steps):
                        top = box[1] + k * (card_h + gap)
                        draw.rounded_rectangle((box[0] + 4, top, box[2] - 4, top + card_h), 6, fill=(34, 40, 56), outline=(90, 150, 230))
                        draw.text((box[0] + 10, top + 3), "\n".join(textwrap.wrap(f"{k + 1}. {step}", max(8, (box[2] - box[0]) // 6))[:2]), fill=(190, 215, 255))
                        if k + 1 < len(steps):
                            draw.text(((box[0] + box[2]) // 2 - 3, top + card_h - 1), "v", fill=(230, 190, 60))
                else:
                    draw.text((box[0] + 5, box[1] + 4), str(layer["kind"]), fill=(150, 190, 250))
            elif layer["type"] == "avatar":
                vb = px(layer["visible"])
                if Path(layer["src"]).is_file():
                    pose = Image.open(layer["src"]).convert("RGBA").resize((max(1, box[2] - box[0]), max(1, box[3] - box[1])))
                    panel.paste(pose.convert("RGB"), box[:2], pose.split()[3])
                draw.rectangle(vb, outline=(220, 90, 90))
        sb = px(shot["subtitles"]["rect"])
        draw.rectangle(sb, outline=(240, 240, 240))
        if shot["subtitles"]["cards"]:
            draw.text((sb[0] + 4, sb[1] + 4), " ".join(w["text"] for w in shot["subtitles"]["cards"][0]["words"]), fill=(255, 255, 255))
        sf = ls.safe_rect()
        draw.rectangle((round(sf.x * scale), round(sf.y * scale), round(sf.right * scale), round(sf.bottom * scale)), outline=(80, 80, 90))
        sheet.paste(panel, (10 + i * (W + 10), 8))
        d2 = ImageDraw.Draw(sheet)
        d2.text((12 + i * (W + 10), H + 14), f"{shot['shot_id']}  {shot['from'] / FPS:.1f}s +{shot['frames'] / FPS:.1f}s  {shot['layout']}", fill=(220, 220, 220))
        d2.text((12 + i * (W + 10), H + 30), f"in: {shot['transition_in']['type']}  subs: {shot['subtitles']['style']}  bg: {shot['backdrop']['type']}", fill=(150, 150, 160))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)


# ----------------------------------------------------------------------
# Command line
# ----------------------------------------------------------------------

def _summary(scene: Dict[str, Any]) -> None:
    print(f"\n== {scene['beat_id']}: {scene['frames']} frames ({scene['frames'] / FPS:.1f} s)")
    for shot in scene["shots"]:
        kinds = ", ".join(f"{l['type']}{':' + l['kind'] if l.get('kind') else ''}" for l in shot["layers"])
        print(f"  {shot['shot_id']:<12}{shot['from'] / FPS:>5.1f}s +{shot['frames'] / FPS:>4.1f}s  {shot['layout']:<9}in {shot['transition_in']['type']:<6}"
              f"subs {shot['subtitles']['style']} y={shot['subtitles']['rect']['y']:.0f} ({len(shot['subtitles']['cards'])} cards)  [{kinds}]")
    a = scene["audio"]
    print(f"  audio: voice {a['voice']['src'] or '-'}, music {[m['asset'] for m in a['music']] or '-'}, sfx {len(a['sfx'])}, dynamics {len(a['dynamics'])}")
    for note in scene["notes"]:
        print("  NOTE:", note)


def prepare(from_run: str, use_supervisor: bool = True) -> Dict[str, Any]:
    """Everything needed to compile a run, loaded once (the supervisor uses this too)."""
    from agents._common import read_brief
    from core.registry_loader import RegistryLoader
    from core.run_context import RunContext
    from engines.visual import asset_geometry as ag

    run = RunContext.load(from_run)
    plan, timing, voice_plan = run.read_stage_output("visual_plan"), run.read_stage_output("voice_timing"), run.read_stage_output("voice_plan")
    if not (plan and timing and voice_plan):
        raise SceneError("The run needs a visual_plan, a voice_plan and a voice_timing (run the Voice Director and the voice engine).")
    info = read_brief(run)
    registry = RegistryLoader()
    channel_id = info["channel_id"]
    theme = registry.get_theme(registry.get_channel(channel_id).get("theme_id")) or {}
    palette = {**DEFAULT_PALETTE, **(theme.get("palette") or {})}
    cast = [m["id"] for m in registry.character_menu(channel_id)]

    def avatar_loader(character_id: str, pose_id: Optional[str]):
        avatar = registry.get_avatar(registry.get_character(character_id)["avatar_id"])
        path = ag.pose_path(avatar, pose_id or avatar["default_pose"])
        return ag.measure(path), path

    run_dir = Path(run.run_directory)
    ctx = {"run_id": run_dir.name, "run_dir": run_dir, "palette": palette, "images_dir": run_dir / "images", "cast": cast,
           "avatar_loader": avatar_loader, "use_supervisor": use_supervisor,
           "media_by_id": {m["media_id"]: m for s in plan["shots"] for m in (s.get("media") or [])},
           "beat_order": list(timing["beats"]),
           "theme_subset": {k: theme.get(k) for k in ("palette", "typography", "motion", "subtitles", "image_treatment", "overlays") if k in theme}}
    ctx["theme_subset"]["palette"] = palette
    from engines.video import styles
    ctx["style"] = styles.resolve(channel_id)
    return {"run": run, "plan": plan, "timing": timing, "voice_plan": voice_plan, "ctx": ctx, "theme": theme, "info": info}


def write_scenes(scenes: Dict[str, Dict[str, Any]], ctx: Dict[str, Any], stage: bool = True) -> Path:
    out_dir = Path(ctx["run_dir"]) / "scenes"
    out_dir.mkdir(exist_ok=True)
    public = Path(getattr(config, "REMOTION_PUBLIC_DIR", r"C:\AI_Studio\Projects\Remotion\public"))
    index_file = out_dir / "scene_index.json"
    known = {b["beat_id"]: b for b in json.loads(index_file.read_text(encoding="utf-8"))["beats"]} if index_file.exists() else {}
    for beat_id, scene in scenes.items():
        preview(scene, out_dir / f"preview_{beat_id}.png")               # before staging: it needs the real file paths
        if stage:
            stage_assets(scene, ctx["run_id"], public)
        (out_dir / f"scene_{beat_id}.json").write_text(json.dumps(scene, indent=1), encoding="utf-8")
        known[beat_id] = {"beat_id": beat_id, "file": f"scene_{beat_id}.json", "frames": scene["frames"], "start_s": scene["start_s"]}
    ordered = [known[b] for b in ctx["beat_order"] if b in known]
    index_file.write_text(json.dumps({"run_id": ctx["run_id"], "fps": FPS, "beats": ordered}, indent=1), encoding="utf-8")
    return out_dir


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-run", required=True)
    parser.add_argument("--beat", default="")
    parser.add_argument("--no-stage", action="store_true", help="do not copy files into Remotion's public folder")
    parser.add_argument("--no-supervisor", action="store_true", help="ignore the supervisor's overrides (yours still apply)")
    parser.add_argument("--no-pacing", action="store_true", help="skip the pacing pass (no merges, cuts or timing moves)")
    args = parser.parse_args()
    loaded = prepare(args.from_run, use_supervisor=not args.no_supervisor)
    ctx = loaded["ctx"]
    ctx["pacing"] = not args.no_pacing
    scenes = compile_run(loaded["plan"], loaded["timing"], loaded["voice_plan"], ctx, args.beat or None)
    out_dir = write_scenes(scenes, ctx, stage=not args.no_stage)
    for scene in scenes.values():
        _summary(scene)
    print(f"\nScenes and wireframe previews: {out_dir}")


if __name__ == "__main__":
    main()