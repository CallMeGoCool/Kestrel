"""
Kestrel Shorts - Frame Supervisor
=================================

The editor's eye on top of the scene compiler. The compiler places everything by rule; this agent makes the judgement
calls a human editor would make, and writes them as OVERRIDES, the same small file format the review page will use for
your own changes, so the scene is always rebuilt from the plan plus overrides and anything can be undone.

How it works
  1. The compiler builds the beat from the plan (plus only YOUR overrides). That scene is the baseline.
  2. The agent reads a brief made from it: for every shot its duration, what is said, each picture (what it shows, how much
     of it the slot crops away, where the subject is, how sharp, how light), each on-screen text (and whether it only repeats
     the narration), the elements, the avatar, the transition, and any note the compiler left (a cue it could not find).
     The local model is text-only, so it works from these measured facts, never from the pixels.
  3. It answers, per shot, ONLY by choosing from fixed options: the transition, subtitle style, avatar shown or hidden, which
     texts to keep, where the text block sits, each picture's zoom, crop focus and motion, and, for a shot whose cue was not
     found, which clause of the narration it starts at.
  4. Code checks every answer (valid options, variety, caps, order), removes anything that changes nothing, and writes
     scenes/overrides_<beat>.json. The scene is compiled again with it. A coordinate is never chosen by the model.

Your own changes live in scenes/overrides_<beat>.human.json and always win; running the supervisor again never erases them.

    python -m agents.frame_supervisor --from-run <shared_context.json> [--beat beat_1] [--dry] [--no-llm] [--no-stage]
"""
from __future__ import annotations

import argparse
import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core import llm
from engines.video import scene_compiler as sc
from engines.visual import asset_analyzer as aa

logger = logging.getLogger(__name__)

STAGE = "frame_supervisor"
SUBTITLE_STYLES = ("regular", "kinetic")
PRIORITIES = ("auto", "protect", "expendable")           # how the pacing pass treats a shot's content
KINETIC_MIN_SHOT_S = 1.5
DEFAULT_KINETIC_SHARE = 0.2
MAX_CANDIDATES = 14
MIN_REPEAT_TO_DROP = 0.45                      # a text is dropped only when this share of its words is already in the narration
MIN_FOCUS_MOVE = 0.15                          # a crop focus must move at least this far from the measured one to count


# ----------------------------------------------------------------------
# The brief: measured facts about a compiled beat
# ----------------------------------------------------------------------

def _tokens(text: str) -> List[str]:
    return [t for t in (sc._norm(w) for w in str(text).split()) if t]


def _overlap(a: str, b: str) -> float:
    ta, tb = set(_tokens(a)), set(_tokens(b))
    return len(ta & tb) / len(ta) if ta else 0.0


def _candidates(words: List[Dict[str, Any]], beat_start: float) -> List[Dict[str, Any]]:
    """Places where a clause or sentence begins: the natural moments for a shot to start."""
    found = []
    for i, w in enumerate(words):
        if i == 0 or re.search(r"[.,;:?!\u2014]$", words[i - 1]["text"]):
            found.append({"i": i, "t": round(w["start"] - beat_start, 1), "text": " ".join(x["text"] for x in words[i:i + 6])})
    return found[:MAX_CANDIDATES]


def build_brief(beat_id: str, scene: Dict[str, Any], plan: Dict[str, Any], words: List[Dict[str, Any]], ctx: Dict[str, Any]) -> Dict[str, Any]:
    by_shot = {str(s.get("shot_id")): s for s in plan["shots"]}
    missing = {n.split(":")[0] for n in scene["notes"] if "not found in the narration" in n}
    shots = []
    for index, shot in enumerate(scene["shots"]):
        sid = shot["shot_id"]
        original = by_shot.get(sid, {})
        narration = " ".join(w["text"] for card in shot["subtitles"]["cards"] for w in card["words"])
        pictures = []
        for layer in shot["layers"]:
            if layer["type"] != "image" or layer.get("blur"):
                continue
            media = ctx["media_by_id"].get(layer["id"], {})
            owner = sc._owner(layer["id"], ctx["media_by_id"])
            analysis = aa.analyze(layer["src"])
            slot = layer["rect"]["w"] / max(1.0, layer["rect"]["h"])
            seen = min(analysis["aspect"] / slot, slot / analysis["aspect"]) if layer["fit"] == "cover" else 1.0
            quiet = {name: sum(1 for cell in analysis["grid"][row] if cell["quiet"]) for row, name in enumerate(("top", "middle", "lower"))}
            pictures.append({"quiet": quiet, "id": layer["id"], "what": str(media.get("brief") or ctx["media_by_id"].get(owner, {}).get("brief", ""))[:90],
                             "cutout": layer["cutout"], "crop_loss": round(1 - seen, 2), "tone": analysis["tone"], "soft": analysis["soft"],
                             "focus": layer["focus"], "motion": layer["motion"]["name"]})
        texts = [{"kind": t.get("kind"), "content": str(t.get("content", ""))[:70],
                  "repeats_narration": round(_overlap(str(t.get("content", "")), narration), 2)} for t in (original.get("text") or [])]
        elements = [{"kind": l["kind"], "items": len(l["content"].get("steps") or l["content"].get("items") or []),
                     "peek": " | ".join(str(x)[:36] for x in (l["content"].get("steps") or l["content"].get("items") or [])[:6]) or str(l["content"])[:160]}
                    for l in shot["layers"] if l["type"] == "element"]
        shots.append({"id": sid, "index": index, "seconds": round(shot["frames"] / sc.FPS, 1), "layout": shot["layout"],
                      "intent": str(original.get("intent", ""))[:90], "says": narration[:140], "transition": shot["transition_in"]["type"],
                      "subtitles": shot["subtitles"]["style"], "avatar": any(l["type"] == "avatar" for l in shot["layers"]),
                      "pictures": pictures, "texts": texts, "elements": elements, "cue_missing": sid in missing})
    return {"beat_id": beat_id, "seconds": round(scene["frames"] / sc.FPS, 1), "shots": shots,
            "candidates": _candidates(words, scene["start_s"]) if missing else []}


# ----------------------------------------------------------------------
# The prompt and the answer's shape
# ----------------------------------------------------------------------

def _enum(values: Any) -> Dict[str, Any]:
    return {"type": "string", "enum": list(values)}


def build_schema(brief: Dict[str, Any]) -> Dict[str, Any]:
    pic_ids = [p["id"] for s in brief["shots"] for p in s["pictures"]] or ["none"]
    candidate_ids = [-1] + [c["i"] for c in brief["candidates"]]
    picture = {"type": "object", "properties": {
        "id": _enum(pic_ids), "zoom": {"type": "number", "enum": list(sc.ZOOMS)},
        "focus": _enum(["auto", *sc.FOCUS_ANCHORS]), "motion": _enum(sc.IMAGE_MOTION)},
        "required": ["id", "zoom", "focus", "motion"]}
    item = {"type": "object", "properties": {
        "shot_id": _enum([s["id"] for s in brief["shots"]]), "transition": _enum(sc.TRANSITIONS),
        "subtitles": _enum(SUBTITLE_STYLES), "avatar": {"type": "boolean"}, "priority": _enum(PRIORITIES),
        "text_keep": {"type": "array", "items": {"type": "boolean"}}, "text_zone": _enum(sc.TEXT_ZONES),
        "pictures": {"type": "array", "items": picture}, "start_word": {"type": "integer", "enum": candidate_ids},
        "why": {"type": "string"}},
        "required": ["shot_id", "transition", "subtitles", "priority", "why"]}
    return {"type": "object", "properties": {"shots": {"type": "array", "items": item, "minItems": len(brief["shots"]),
                                                       "maxItems": len(brief["shots"])}}, "required": ["shots"]}


def build_prompt(brief: Dict[str, Any], info: Dict[str, Any], theme: Dict[str, Any]) -> str:
    share = (theme.get("subtitles") or {}).get("kinetic_max_share", DEFAULT_KINETIC_SHARE)
    shots = []
    for s in brief["shots"]:
        lines = [f"{s['id']}  ({s['seconds']} s, layout {s['layout']}, now: transition {s['transition']}, subtitles {s['subtitles']}, "
                 f"avatar {'shown' if s['avatar'] else 'none'})", f"  intent: {s['intent']}", f"  says: \"{s['says']}\""]
        for p in s["pictures"]:
            crop = "cut-out" if p["cutout"] else "crop loses " + str(round(p["crop_loss"] * 100)) + "%"
            soft = ", soft" if p["soft"] else ""
            space = ", ".join(f"{name} {count}/3" for name, count in p["quiet"].items())
            lines.append(f"  picture {p['id']}: {p['what']} | {crop}, {p['tone']}{soft}, subject near x{p['focus'][0]} y{p['focus'][1]}, "
                         f"calm space for text: {space}, motion {p['motion']}")
        for i, t in enumerate(s["texts"]):
            repeat = str(round(t["repeats_narration"] * 100))
            lines.append(f"  text {i} ({t['kind']}): \"{t['content']}\"  repeats the narration: {repeat}%")
        for e in s["elements"]:
            lines.append(f"  element: {e['kind']} with {e['items']} item(s): {e['peek']}")
        for note in s.get("pacing", []):
            lines.append(f"  AUTOMATIC PACING: {note}")
        if s["cue_missing"]:
            lines.append("  START NOT FOUND: choose start_word (a clause below) where this shot's idea begins, or -1 to keep the even spacing")
        shots.append("\n".join(lines))
    candidates = "\n".join(f"  {c['i']}: at {c['t']} s  \"{c['text']}\"" for c in brief["candidates"]) or "  (none needed)"
    return f"""Task: you are the editor of a short vertical explainer video. A program has laid out beat {brief['beat_id']} ({brief['seconds']} s) by rule. Make the judgement calls an editor would make. Choose ONLY from the options; the default is to leave a shot as it is, so change something only when it clearly helps.

Topic: {info.get('topic', '')}
Shots, in order:
{chr(10).join(shots)}

Clauses a shot may start at (for shots whose start was not found):
{candidates}

Options per shot:
- transition: cut | fade | slide | wipe. The first shot: cut or fade. The same idea continuing: cut or fade. A new idea: slide or wipe. Never the same slide or wipe twice in a row.
- subtitles: regular | kinetic. Kinetic (big single words) only for one short, punchy peak per beat (at most {round(share * 100)}% of shots, never the first, never under {KINETIC_MIN_SHOT_S} s).
- avatar: true or false. Hide it (false) when the shot carries a lot (an element plus text) or crowds the picture; the avatar should be rare.
- text_keep: one true/false per text, in the order listed. Drop (false) ONLY a text whose 'repeats the narration' is high (the subtitles already show it); keep every text that adds a label, a number or a term.
- text_zone: top | middle | lower, where the kept text sits. Leave it at top unless another zone has clearly more calm space for the picture; not used when the shot has an element.
- pictures: for each picture, zoom 1.0 | 1.1 | 1.2 | 1.3 (zoom more when the picture is soft, or the subject is small; 1.0 when the crop already loses a lot or it is a cut-out), focus auto | top | upper | center | lower | left | right (auto uses the measured point; choose another only when the subject is clearly somewhere else), and motion from the list (vary it between neighbouring shots; short shots stay still).
- start_word: only where it says START NOT FOUND, otherwise -1.
- priority: auto | protect | expendable. The lines marked AUTOMATIC PACING show what the program will do when a shot holds more than a viewer can read in its time (merge it into a neighbour, drop a text, trim or drop a list). protect: this shot's element, number or text IS the point of this part of the story (the narration talks about it, or it carries data), so it is kept and given time instead of being cut; use it sparingly. expendable: a list or flow that only decorates and the narration does not mention. Otherwise auto (the default).
- why: at most 12 words.
Every shot gets an entry, in order. Return JSON only."""


# ----------------------------------------------------------------------
# From the answer to overrides (code decides what is allowed)
# ----------------------------------------------------------------------

def to_overrides(data: Dict[str, Any], brief: Dict[str, Any], scene: Dict[str, Any], theme: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    answers = {a["shot_id"]: a for a in data.get("shots", []) if isinstance(a, dict)}
    share = (theme.get("subtitles") or {}).get("kinetic_max_share", DEFAULT_KINETIC_SHARE)
    kinetic_left = max(1, int(round(share * len(brief["shots"]))))
    shots: Dict[str, Dict[str, Any]] = {}
    decisions: List[Dict[str, Any]] = []
    previous_transition, previous_kinetic = "cut", False
    protects_left = max(1, len(brief["shots"]) * 2 // 5)               # at most 40% of the shots may be protected
    start_of = {s["shot_id"]: s["from"] for s in scene["shots"]}
    for index, shot in enumerate(brief["shots"]):
        sid = shot["id"]
        a = None if sid in brief.get("merged", []) else answers.get(sid)           # no choices are spent on a shot that disappears
        change: Dict[str, Any] = {}
        fixes: List[str] = []
        current_transition = shot["transition"]
        if a:
            # transition
            transition = a.get("transition", current_transition)
            if index == 0 and transition not in ("cut", "fade"):
                transition = "fade"
                fixes.append("first shot: fade")
            if transition in ("slide", "wipe") and transition == previous_transition:
                transition = "fade"
                fixes.append("not the same transition twice")
            if transition != current_transition:
                change["transition"] = transition
            previous_transition = transition
            # subtitles
            style = a.get("subtitles", shot["subtitles"])
            if style == "kinetic" and (index == 0 or shot["seconds"] < KINETIC_MIN_SHOT_S or kinetic_left <= 0 or previous_kinetic):
                style = "regular"
                fixes.append("kinetic not allowed here")
            if style == "kinetic":
                kinetic_left -= 1
            previous_kinetic = style == "kinetic"
            if style != shot["subtitles"]:
                change["subtitles"] = style
            # avatar
            if a.get("avatar") is False and shot["avatar"]:
                change["avatar"] = False
            # priority: how the pacing pass treats this shot's content
            kinds = [e["kind"] for e in shot["elements"]]
            if a.get("priority") == "protect" and (kinds or shot["texts"]) and protects_left > 0:
                change["pacing"] = "protect"
                protects_left -= 1
            elif a.get("priority") == "expendable" and kinds and all(k in ("flow", "list", "labels") for k in kinds):
                change["pacing"] = "expendable"
            elif a.get("priority") in ("protect", "expendable"):
                fixes.append("priority left as auto")
            # text
            keep = a.get("text_keep") or []
            text_change: Dict[str, Any] = {}
            if len(keep) == len(shot["texts"]):
                dropped = []
                for i, k in enumerate(keep):
                    if k is False and shot["texts"][i]["repeats_narration"] >= MIN_REPEAT_TO_DROP:
                        dropped.append(i)
                    elif k is False:
                        fixes.append(f"text {i} kept: it adds information")
                if dropped:
                    text_change["drop"] = dropped
            zone = a.get("text_zone", "top")
            sharp = [p for p in shot["pictures"] if not p["cutout"]]
            if zone in ("middle", "lower") and not shot["elements"] and shot["texts"]:
                if len(sharp) == 1 and sharp[0]["quiet"][zone] > sharp[0]["quiet"]["top"]:
                    text_change["zone"] = zone
                else:
                    fixes.append(f"text stays at the top: {zone} has no calmer space")
            if text_change:
                change["text"] = text_change
            # pictures
            pictures: Dict[str, Any] = {}
            for p in a.get("pictures") or []:
                known = next((x for x in shot["pictures"] if x["id"] == p.get("id")), None)
                if known is None:
                    continue
                one: Dict[str, Any] = {}
                if p.get("zoom", 1.0) != 1.0 and not known["cutout"] and known["crop_loss"] < 0.5:
                    one["zoom"] = float(p["zoom"])
                if p.get("focus") in sc.FOCUS_ANCHORS:
                    ax, ay = sc.FOCUS_ANCHORS[p["focus"]]
                    if ((ax - known["focus"][0]) ** 2 + (ay - known["focus"][1]) ** 2) ** 0.5 >= MIN_FOCUS_MOVE:   # a real move only
                        one["focus"] = p["focus"]
                if p.get("motion") in sc.IMAGE_MOTION and p["motion"] != known["motion"]:
                    one["motion"] = p["motion"] if shot["seconds"] >= 2.0 else "static"
                if one:
                    pictures[known["id"]] = one
            if pictures:
                change["pictures"] = pictures
            # where a shot with a missing cue starts
            word = a.get("start_word", -1)
            if shot["cue_missing"] and word in [c["i"] for c in brief["candidates"]]:
                change["start_word"] = int(word)
            if change:
                shots[sid] = change
            decisions.append({"shot_id": sid, "why": str(a.get("why", "")).strip(), "changes": change, "fixes": fixes})
        else:
            previous_transition = current_transition
    return {"version": 1, "beat_id": brief["beat_id"], "source": "supervisor", "shots": shots}, decisions


def _check_answer(data: Dict[str, Any], brief: Dict[str, Any]) -> Dict[str, Any]:
    got = {a.get("shot_id") for a in data.get("shots", []) if isinstance(a, dict)}
    if not got:
        raise ValueError("shots must contain one entry per shot.")
    return data


# ----------------------------------------------------------------------
# Running it
# ----------------------------------------------------------------------

def supervise_beat(beat_id: str, loaded: Dict[str, Any], use_llm: bool = True, num_predict: Optional[int] = None) -> Dict[str, Any]:
    plan, timing, voice_plan, ctx, theme, info = (loaded[k] for k in ("plan", "timing", "voice_plan", "ctx", "theme", "info"))
    ctx["use_supervisor"] = False                                       # the baseline: the plan plus only YOUR overrides
    ctx["pacing"] = False                                               # the facts of every shot, before any pacing merge or cut
    scene = sc.compile_beat(beat_id, plan, timing, voice_plan, ctx)
    ctx["pacing"] = True                                                # what the pacing pass would do to it
    paced_notes = [n for n in sc.compile_beat(beat_id, plan, timing, voice_plan, ctx)["notes"] if n.startswith("pacing:")]
    lines = {l["unit_id"]: l for l in voice_plan.get("lines", [])}
    words = sc.beat_words(timing, lines, beat_id)
    brief = build_brief(beat_id, scene, plan, words, ctx)
    brief["merged"] = [n.split()[1] for n in paced_notes if " merged into " in n]       # shots the pacing pass will remove
    for entry in brief["shots"]:
        sid = entry["id"]
        entry["pacing"] = [n[len("pacing: "):] for n in paced_notes
                           if n.startswith((f"pacing: {sid} ", f"pacing: {sid}:")) or f"into {sid} " in n or f"into {sid}:" in n]
    result: Dict[str, Any] = {"brief": brief, "overrides": {"version": 1, "beat_id": beat_id, "source": "supervisor", "shots": {}}, "decisions": []}
    if use_llm:
        data = llm.generate_json(STAGE, build_prompt(brief, info, theme), schema=build_schema(brief),
                                 validate=lambda d: _check_answer(d, brief), retries=1, num_predict=num_predict)
        result["overrides"], result["decisions"] = to_overrides(data, brief, scene, theme)
    return result


def run_frame_supervisor(from_run: str, beat: str = "", dry: bool = False, use_llm: bool = True, stage: bool = True) -> Dict[str, Any]:
    loaded = sc.prepare(from_run, use_supervisor=False)
    ctx, timing = loaded["ctx"], loaded["timing"]
    scenes_dir = Path(ctx["run_dir"]) / "scenes"
    scenes_dir.mkdir(exist_ok=True)
    outcome: Dict[str, Any] = {}
    for beat_id in timing["beats"]:
        if beat and beat_id != beat:
            continue
        result = supervise_beat(beat_id, loaded, use_llm=use_llm)
        outcome[beat_id] = result
        changed = len(result["overrides"]["shots"])
        print(f"[Supervisor] {beat_id}: {len(result['brief']['shots'])} shot(s), {changed} with changes")
        for d in result["decisions"]:
            shown = json.dumps(d["changes"], ensure_ascii=False) if d["changes"] else "no change"
            print(f"  {d['shot_id']:<12}{d['why'] or '-'}\n               {shown}" + (f"   (code: {'; '.join(d['fixes'])})" if d["fixes"] else ""))
        if use_llm and not dry:
            (scenes_dir / f"overrides_{beat_id}.json").write_text(json.dumps({**result["overrides"], "decisions": [
                {"shot_id": d["shot_id"], "why": d["why"]} for d in result["decisions"]]}, indent=1, ensure_ascii=False), encoding="utf-8")
    if not dry:
        ctx["use_supervisor"] = True
        scenes = sc.compile_run(loaded["plan"], timing, loaded["voice_plan"], ctx, beat or None)
        sc.write_scenes(scenes, ctx, stage=stage)
        for scene in scenes.values():
            sc._summary(scene)
    return outcome


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-run", required=True)
    parser.add_argument("--beat", default="")
    parser.add_argument("--dry", action="store_true", help="show the decisions, write nothing")
    parser.add_argument("--no-llm", action="store_true", help="only print the brief the model would be given")
    parser.add_argument("--no-stage", action="store_true")
    args = parser.parse_args()
    outcome = run_frame_supervisor(args.from_run, args.beat, dry=args.dry or args.no_llm, use_llm=not args.no_llm, stage=not args.no_stage)
    if args.no_llm:
        for beat_id, result in outcome.items():
            print(json.dumps(result["brief"], indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()