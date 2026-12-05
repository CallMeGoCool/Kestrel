"""
Kestrel Shorts - Motion Director
================================

The finishing agent of the motion_graphics style (see engines/video/styles.py). The frame supervisor edits what is
ON the screen (crops, avatars, what to keep); the Motion Director gives the video its playful movement: how each shot
arrives, what moves behind it, how its text appears, a light overlay, an occasional kinetic caption.

It never invents anything. For every beat it is given the Voice Director's ENERGY for that beat (hush ... peak),
which narrows its options to a tier of the style's vocabulary: calm beats get fades and soft waves, high-energy
beats get whip pans, flashes, bold backdrops. It answers by choosing names; code checks every answer (valid names,
no transition twice in a row, a cap on loud ones, the first shot only cuts or fades, a number-only motion only on
text that has a number...) and writes scenes/overrides_<beat>.motion.json, the same override format as everything
else, so a human file (overrides_<beat>.human.json) still wins. Re-running replaces only its own file.

    python -m agents.motion_director --from-run <shared_context.json> [--beat beat_1] [--dry] [--rules-only] [--energy peak]

--rules-only skips the model: the same guards pick names from the tier lists in a fixed rotation (good for testing
the Remotion side, and the fallback when Ollama is not running).
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core import llm
from engines.video import scene_compiler as sc
from engines.video import styles

STAGE = "motion_director"
KINETIC_MIN_SHOT_S = 1.5
BACKDROP_COLOR = {"gradient": "surface", "spotlight": "surface", "circle": "surface", "noise": "surface", "waves": "surface",
                  "flat": "background", "dots": "background", "grid": "background", "stripes": "background", "blueprint": "background"}
EXPLANATORY_MOTIONS = {"slide_up", "fade", "pop", "word_by_word", "typewriter"}      # a number-counting or shaking panel looks wrong
OVERLAY_SHARE = 0.4                                                                  # at most this share of shots get an extra overlay


# ----------------------------------------------------------------------
# The brief: facts about the compiled beat (after pacing and the supervisor)
# ----------------------------------------------------------------------

def build_brief(beat_id: str, scene: Dict[str, Any], arc: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    arc = arc or {}
    shots = []
    for index, shot in enumerate(scene["shots"]):
        layers = shot["layers"]
        sharp = [l for l in layers if l["type"] == "image" and not l.get("blur") and not l["cutout"]]
        texts = [{"kind": l["kind"], "has_number": any(ch.isdigit() for ch in l["content"]), "words": len(l["content"].split())}
                 for l in layers if l["type"] == "text"]
        shots.append({"id": shot["shot_id"], "index": index, "seconds": round(shot["frames"] / sc.FPS, 1), "layout": shot["layout"],
                      "intent": str(shot.get("intent", ""))[:80], "sharp_pictures": len(sharp),
                      "cutouts": sum(1 for l in layers if l["type"] == "image" and l["cutout"]),
                      "texts": texts, "elements": [l["kind"] for l in layers if l["type"] == "element"],
                      "transition": shot["transition_in"]["type"], "subtitles": shot["subtitles"]["style"],
                      "overlays": list(shot["overlays"]), "backdrop": shot["backdrop"]["type"]})
    return {"beat_id": beat_id, "role": arc.get("role", ""), "energy": arc.get("energy", "steady"), "note": str(arc.get("note", ""))[:100],
            "shots": shots}


# ----------------------------------------------------------------------
# The question and the answer's shape
# ----------------------------------------------------------------------

def _enum(values: List[str]) -> Dict[str, Any]:
    return {"type": "string", "enum": list(values)}


def build_schema(brief: Dict[str, Any], opts: Dict[str, Any]) -> Dict[str, Any]:
    item = {"type": "object", "properties": {
        "shot_id": _enum([s["id"] for s in brief["shots"]]), "transition": _enum(opts["transitions"]),
        "backdrop": _enum(opts["backdrops"]), "attention_motion": _enum(opts["text_motions"]),
        "explanatory_motion": _enum(opts["text_motions"]), "overlay": _enum(["none"] + opts["overlays"]),
        "kinetic": {"type": "boolean"}, "why": {"type": "string"}},
        "required": ["shot_id", "transition", "backdrop", "why"]}
    return {"type": "object", "properties": {"shots": {"type": "array", "items": item, "minItems": len(brief["shots"]),
                                                       "maxItems": len(brief["shots"])}}, "required": ["shots"]}


def build_prompt(brief: Dict[str, Any], opts: Dict[str, Any], style: Dict[str, Any], topic: str) -> str:
    lines = []
    for s in brief["shots"]:
        content = [f"{len([t for t in s['texts'] if t['kind'] == 'attention'])} heading, {len([t for t in s['texts'] if t['kind'] != 'attention'])} panel"
                   + (" (heading has a number)" if any(t["has_number"] and t["kind"] == "attention" for t in s["texts"]) else "")]
        content += s["elements"] + ([f"{s['sharp_pictures']} picture(s)"] if s["sharp_pictures"] else ["no full picture (the backdrop shows)"])
        lines.append(f"{s['id']} ({s['seconds']} s): {s['intent']} | " + ", ".join(content))
    loud = ", ".join(style.get("loud_transitions", [])) or "none"
    return f"""Task: you are the motion designer of a short, playful explainer video. Beat {brief['beat_id']} ({brief['role'] or 'no role'}) has voice energy "{brief['energy']}" ({brief['note']}). Choose how each shot MOVES. Choose ONLY from the options.

Topic: {topic}
Style: {style.get('name')}, {style.get('motion_level')} motion.
Shots, in order:
{chr(10).join(lines)}

Options for this energy:
- transition (how the shot arrives; for the first shot of a beat it is the transition from the previous beat): {', '.join(opts['transitions'])}. The very first shot of the video: fade only. Vary them; never the same twice in a row. Loud ones ({loud}): at most {style.get('max_loud_per_beat', 2)} in the beat, only on a real change of idea.
- backdrop (what moves behind the shot; only seen where there is no full picture): {', '.join(opts['backdrops'])}.
- attention_motion (the big heading): {', '.join(opts['text_motions'])}. count_up only for a heading with a number.
- explanatory_motion (the small panel): slide_up, fade, pop, word_by_word or typewriter; calm ones are best.
- overlay: none, or one of {', '.join(opts['overlays']) or 'nothing'}; at most {int(OVERLAY_SHARE * 100)}% of the shots.
- kinetic: true for ONE short punchy shot at most (big single-word captions), never the first.
- why: at most 10 words.
Every shot gets an entry, in order. Return JSON only."""


# ----------------------------------------------------------------------
# No model: the same options in a fixed rotation (for testing and as a fallback)
# ----------------------------------------------------------------------

def rules_pick(brief: Dict[str, Any], opts: Dict[str, Any], style: Dict[str, Any]) -> Dict[str, Any]:
    loud = set(style.get("loud_transitions", []))
    quiet = [t for t in opts["transitions"] if t not in loud] or list(opts["transitions"])
    answers = []
    for i, s in enumerate(brief["shots"]):
        pool = [t for t in opts["transitions"]] if (i % 3 == 2 and i > 0) else quiet
        motions = [m for m in opts["text_motions"] if m != "count_up" or any(t["has_number"] for t in s["texts"])]
        answers.append({"shot_id": s["id"], "transition": pool[i % len(pool)], "backdrop": opts["backdrops"][i % len(opts["backdrops"])],
                        "attention_motion": motions[i % len(motions)], "explanatory_motion": "slide_up",
                        "overlay": opts["overlays"][i % len(opts["overlays"])] if opts["overlays"] and i % 3 == 1 else "none",
                        "kinetic": False, "why": "fixed rotation"})
    return {"shots": answers}


# ----------------------------------------------------------------------
# From the answer to overrides (code decides what is allowed)
# ----------------------------------------------------------------------

def to_overrides(data: Dict[str, Any], brief: Dict[str, Any], opts: Dict[str, Any], style: Dict[str, Any],
                 first_beat: bool = True) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """first_beat: only the very first shot of the video must cut or fade; the first shot of a later beat is the transition
    BETWEEN beats (the master video overlaps it with the end of the previous beat), so it may use the whole tier."""
    answers = {a["shot_id"]: a for a in data.get("shots", []) if isinstance(a, dict)}
    shots_in = brief["shots"]
    loud = set(style.get("loud_transitions", []))
    loud_left = int(style.get("max_loud_per_beat", 2))
    kinetic_cap = max(0, int(round(float((style.get("kinetic") or {}).get("max_share", 0.2)) * len(shots_in))))
    kinetic_used = sum(1 for s in shots_in if s["subtitles"] == "kinetic")
    overlay_cap = max(1, math.ceil(OVERLAY_SHARE * len(shots_in)))
    overlay_used = shake_left = 0
    shake_left = 1
    prev_transition, prev_special, prev_kinetic = "", "", False
    out: Dict[str, Dict[str, Any]] = {}
    decisions: List[Dict[str, Any]] = []

    def pick_transition(want: str, first: bool) -> Tuple[str, List[str]]:
        fixes: List[str] = []
        allowed = [t for t in opts["transitions"] if t not in loud or loud_left > 0]
        t = want if want in opts["transitions"] else ""
        if first:
            if t not in ("cut", "fade"):
                fixes.append("first shot: fade")
            t = t if t in ("cut", "fade") else "fade"
            return t, fixes
        if t in loud and loud_left <= 0:
            fixes.append(f"{t}: too many loud transitions in this beat")
            t = ""
        if t and t == prev_transition:
            fixes.append("not the same transition twice")
            t = ""
        if not t:
            t = next((x for x in allowed if x != prev_transition and x not in loud), next((x for x in allowed if x != prev_transition), "fade"))
        return t, fixes

    for i, s in enumerate(shots_in):
        a = answers.get(s["id"])
        if a is None:
            prev_transition = s["transition"]
            continue
        change: Dict[str, Any] = {}
        fixes: List[str] = []
        transition, more = pick_transition(str(a.get("transition", "")), i == 0 and first_beat)
        fixes += more
        if transition in loud:
            loud_left -= 1
        if transition != s["transition"]:
            change["transition"] = transition
        prev_transition = transition
        # backdrop: only where it is seen (no full picture)
        backdrop = a.get("backdrop")
        if s["sharp_pictures"] == 0 and backdrop in opts["backdrops"] and backdrop != s["backdrop"]:
            change["backdrop"] = {"type": backdrop, "color": BACKDROP_COLOR.get(backdrop, "background")}
        # text motions, by kind
        motions: Dict[str, str] = {}
        kinds = {t["kind"] for t in s["texts"]}
        if "attention" in kinds:
            m = str(a.get("attention_motion", ""))
            number = any(t["has_number"] for t in s["texts"] if t["kind"] == "attention")
            if m not in opts["text_motions"]:
                m = ""
            elif m == "count_up" and not number:
                fixes.append("count_up needs a number")
                m = ""
            elif m == "shake" and (opts["tier"] != "high" or shake_left <= 0):
                fixes.append("shake only once, in a high-energy beat")
                m = ""
            elif m not in ("pop", "slide_up", "fade") and m == prev_special:
                fixes.append("not the same special motion twice in a row")
                m = ""
            if m:
                motions["attention"] = m
                if m == "shake":
                    shake_left -= 1
            prev_special = m if m not in ("", "pop", "slide_up", "fade") else ""
        if kinds - {"attention"}:
            m = str(a.get("explanatory_motion", ""))
            if m in EXPLANATORY_MOTIONS and m in opts["text_motions"]:
                motions["explanatory"] = m
        if motions:
            change["text"] = {"motion_by_kind": motions}
        # one extra overlay, kept to a share of the shots
        overlay = a.get("overlay", "none")
        if overlay in opts["overlays"] and overlay not in s["overlays"]:
            if overlay_used < overlay_cap:
                change["overlays"] = s["overlays"] + [overlay]
                overlay_used += 1
            else:
                fixes.append("overlay limit reached")
        # a kinetic caption now and then
        if a.get("kinetic") and s["subtitles"] != "kinetic":
            if i > 0 and s["seconds"] >= KINETIC_MIN_SHOT_S and kinetic_used < kinetic_cap and not prev_kinetic:
                change["subtitles"] = "kinetic"
                kinetic_used += 1
            else:
                fixes.append("kinetic not allowed here")
        prev_kinetic = change.get("subtitles", s["subtitles"]) == "kinetic"
        if change:
            out[s["id"]] = change
        decisions.append({"shot_id": s["id"], "why": str(a.get("why", "")).strip(), "changes": change, "fixes": fixes})
    return {"version": 1, "beat_id": brief["beat_id"], "source": "motion_director", "shots": out}, decisions


def _check_answer(data: Dict[str, Any]) -> Dict[str, Any]:
    if not [a for a in data.get("shots", []) if isinstance(a, dict)]:
        raise ValueError("shots must contain one entry per shot.")
    return data


# ----------------------------------------------------------------------
# Running it
# ----------------------------------------------------------------------

def run_motion_director(from_run: str, beat: str = "", dry: bool = False, use_llm: bool = True, energy: str = "") -> Dict[str, Any]:
    loaded = sc.prepare(from_run, use_supervisor=True)                      # the structure after pacing and the supervisor
    ctx, timing, plan, voice_plan = loaded["ctx"], loaded["timing"], loaded["plan"], loaded["voice_plan"]
    style = ctx["style"]
    if "motion_director" not in style.get("agents", []):
        print(f"[Motion Director] the style {style['style_id']!r} does not use this agent (agents: {', '.join(style.get('agents', []))}). "
              "Set $env:KESTREL_STYLE = \"motion_graphics\" to try it.")
        return {}
    ctx["use_motion"] = False                                                # the baseline: without its own earlier answer
    arcs = {a["beat_id"]: a for a in voice_plan.get("arc", [])}
    scenes_dir = Path(ctx["run_dir"]) / "scenes"
    scenes_dir.mkdir(exist_ok=True)
    outcome: Dict[str, Any] = {}
    for beat_id in timing["beats"]:
        if beat and beat_id != beat:
            continue
        scene = sc.compile_beat(beat_id, plan, timing, voice_plan, ctx)
        brief = build_brief(beat_id, scene, arcs.get(beat_id))
        if energy:                                                           # testing: pretend every beat has this energy
            brief["energy"] = energy
        opts = styles.options(style, brief["energy"])
        if use_llm:
            data = llm.generate_json(STAGE, build_prompt(brief, opts, style, loaded["info"].get("topic", "")), schema=build_schema(brief, opts),
                                     validate=_check_answer, retries=1)
        else:
            data = rules_pick(brief, opts, style)
        overrides, decisions = to_overrides(data, brief, opts, style, first_beat=(beat_id == next(iter(timing["beats"]))))
        outcome[beat_id] = {"brief": brief, "overrides": overrides, "decisions": decisions}
        print(f"[Motion Director] {beat_id}: energy {brief['energy']} ({opts['tier']}), {len(overrides['shots'])} of {len(brief['shots'])} shot(s) changed")
        for d in decisions:
            shown = json.dumps(d["changes"], ensure_ascii=False) if d["changes"] else "no change"
            print(f"  {d['shot_id']:<12}{d['why'] or '-'}\n               {shown}" + (f"   (code: {'; '.join(d['fixes'])})" if d["fixes"] else ""))
        if not dry:
            (scenes_dir / f"overrides_{beat_id}.motion.json").write_text(
                json.dumps({**overrides, "decisions": [{"shot_id": d["shot_id"], "why": d["why"]} for d in decisions]}, indent=1, ensure_ascii=False),
                encoding="utf-8")
    if not dry:
        ctx["use_motion"] = True
        scenes = sc.compile_run(plan, timing, voice_plan, ctx, beat or None)
        sc.write_scenes(scenes, ctx, stage=True)
        for scene in scenes.values():
            sc._summary(scene)
    return outcome


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-run", required=True)
    parser.add_argument("--beat", default="")
    parser.add_argument("--dry", action="store_true", help="show the decisions, write nothing")
    parser.add_argument("--rules-only", action="store_true", help="no model: fixed rotation through the tier's options")
    parser.add_argument("--energy", default="", choices=["", "hush", "calm", "steady", "rising", "intense", "peak"],
                        help="testing only: treat every beat as having this voice energy")
    args = parser.parse_args()
    run_motion_director(args.from_run, args.beat, dry=args.dry, use_llm=not args.rules_only, energy=args.energy)


if __name__ == "__main__":
    main()
