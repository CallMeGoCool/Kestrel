"""
Kestrel Shorts - Pacing: is there enough time on screen to READ what is shown?
==============================================================================

Two uses, one set of rules:

  1. inside the scene compiler (plan_beat): before a beat is compiled, shots whose content cannot be read in the time the
     narration gives them are fixed by code, cheapest fix first, and every fix is written to the scene notes:
       a. a shot that is left with nothing readable (only a blurred background) is MERGED into its neighbour, which
          gets its time;
       b. text appears at once instead of after its entrance delay (flag "fast");
       c. a shot may start up to 0.5 s BEFORE its cue (the picture leads the voice), or keep up to 0.4 s of the next shot,
          only from a neighbour that has time to spare;
       d. what still does not fit is cut: explanatory text first, then a list is trimmed to the steps that best match the
          narration, then dropped.
     KEY CONTENT is never cut: a table, chart, stat or any element the narration talks about gets time instead (longer lead,
     more of the next shot, and as a last resort a neighbouring shot is absorbed). A flow or list that the narration does not
     mention is decoration and is cut first.
     Human changes win: "pacing": false leaves a shot alone, "protect" / "expendable" (the supervisor writes these) set how
     its content is treated, and a list you already trimmed (element override) is never touched.
  2. as a report on compiled scenes (this file's command line), to check the result by eye:

         python -m engines.video.pacing --from-run <shared_context.json> [--beat beat_2]

All numbers below are starting assumptions: tune them against your own eye.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

FPS = 30
READ_WPS = 3.0            # words per second a viewer reads while also listening
ENTRANCE_S = 0.3          # a block of content needs this long to arrive and be noticed
TEXT_BASE_S = 0.4         # per text block: find it and start reading
STEP_BASE_S = 0.3         # per step of a flow or list
BLOCK_EXTRA_S = 0.5       # an element that is not a list (table, chart, ...): time to take its shape in
PICTURE_S = 0.8           # a single picture needs this long to register
PICTURE_EXTRA_S = 0.3     # each further picture of a stack, grid or sequence
LEAD_MAX_S = 0.5          # a shot may start this much before its cue word
BORROW_MAX_S = 0.4        # a shot may keep this much of the next shot's time
MIN_SHOT_S = 1.5          # a neighbour never gives away time below this
TOLERANCE_S = 0.15        # a shortfall this small is not worth a fix or a note
KEY_LEAD_S, KEY_BORROW_S = 1.0, 0.8       # key content may take more time from its neighbours
LIST_KINDS = {"flow", "list", "labels"}   # decoration unless the narration talks about them; every other element is key
COVERED = 0.5             # a list whose words appear this much in the narration around it is key
ABSORB_FIX = 0.75         # a neighbour is only absorbed when that gets key content at least this close to the time it needs
TEXT_DELAY_S = {"attention": 0.15, "explanatory": 0.7}      # the compiler's normal entrance delays
ELEMENT_DELAY_S = 0.3
FAST_TEXT_S, FAST_ELEMENT_S = 0.05, 0.1                     # with the "fast" flag
STOP = set("a an the and or of to in on at is are was were it its this that with for as by from into like".split())


def _count(text: Any) -> int:
    return len(str(text).split())


def _strings(value: Any) -> List[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def _tokens(text: str) -> set:
    return {t for t in re.findall(r"[a-z0-9]+", str(text).lower()) if t not in STOP}


# ----------------------------------------------------------------------
# How long does content need?
# ----------------------------------------------------------------------

def reading_need(attention: List[int], explanatory: List[int], items: List[str], block_words: int) -> float:
    total = sum(TEXT_BASE_S + n / READ_WPS for n in attention + explanatory)
    if items:
        total += STEP_BASE_S * len(items) + sum(_count(x) for x in items) / READ_WPS
    if block_words:
        total += TEXT_BASE_S + BLOCK_EXTRA_S + block_words / READ_WPS
    return ENTRANCE_S + total if total else 0.0


def picture_need(n: int) -> float:
    return PICTURE_S + PICTURE_EXTRA_S * (n - 1) if n else 0.0


def need_of(f: Dict[str, Any]) -> float:
    return max(reading_need(f["attention"], f["explanatory"], f["items"], f["block"]), picture_need(f["pictures"]))


def has_content(f: Dict[str, Any]) -> bool:
    return bool(f["attention"] or f["explanatory"] or f["items"] or f["block"])


def first_delay(f: Dict[str, Any], fast: bool) -> float:
    delays = []
    if f["attention"]:
        delays.append(FAST_TEXT_S if fast else TEXT_DELAY_S["attention"])
    if f["explanatory"]:
        delays.append(FAST_TEXT_S if fast else TEXT_DELAY_S["explanatory"])
    if f["items"] or f["block"]:
        delays.append(FAST_ELEMENT_S if fast else ELEMENT_DELAY_S)
    return min(delays) if delays else 0.0


def _list_items(content: Dict[str, Any]) -> List[str]:
    listed = content.get("steps") or content.get("items") or []
    return [str(x) for x in listed] if listed and all(isinstance(x, str) for x in listed) else []


# ----------------------------------------------------------------------
# What to cut when time is not enough (cheapest first)
# ----------------------------------------------------------------------

def decide(f: Dict[str, Any], avail: float, around: str, can_trim: bool = True, protect: bool = False) -> Dict[str, Any]:
    """Cuts that make the shot's content fit `avail` seconds. Returns {drop_text: [original text indices],
    element: None | {"keep": [step indices]} | {"drop": True}, notes, need (after the cuts), left (content remains)}."""
    att, exp = list(f["attention"]), list(f["explanatory"])
    items, block = list(f["items"]), f["block"]
    pics = picture_need(f["pictures"])
    out: Dict[str, Any] = {"drop_text": [], "element": None, "notes": []}

    def need() -> float:
        return max(reading_need(att, exp, items, block), pics)
    if need() > avail and exp:
        out["drop_text"] = list(f.get("exp_index", []))
        out["notes"].append(f"dropped {len(exp)} explanatory text(s)")
        exp = []
    if need() > avail and items:
        if protect:
            out["notes"].append(f"kept the {len(items)}-step list: it is key content, so it gets time instead of cuts")
        elif can_trim:
            wanted = _tokens(around)
            score = [len(_tokens(x) & wanted) / max(1, len(_tokens(x))) for x in items]
            ranked = sorted(range(len(items)), key=lambda i: -score[i])
            keep = len(items)
            while keep > 0 and max(reading_need(att, exp, [items[i] for i in sorted(ranked[:keep])], block), pics) > avail:
                keep -= 1
            if keep >= 2:
                chosen = sorted(ranked[:keep])
                out["element"] = {"keep": chosen}
                out["notes"].append(f"trimmed the list to {keep} of {len(items)} steps ({', '.join('#' + str(i + 1) for i in chosen)}, "
                                    "the best match to the narration)")
                items = [items[i] for i in chosen]
            else:
                out["element"] = {"drop": True}
                out["notes"].append(f"dropped the {len(items)}-step list: the narration covers one step at most")
                items = []
        else:
            out["notes"].append("the list is too long for its time (left alone: it is trimmed by a human override)")
    if need() > avail and block and protect:
        out["notes"].append("kept an element with a lot to take in: it is key content, so it gets time instead of cuts")
    elif need() > avail and block and can_trim:
        out["element"] = {"drop": True}
        out["notes"].append("dropped an element with too much to take in")
        block = 0
    out["over"] = need() > avail
    out["need"] = need()
    out["left"] = bool(att or exp or items or block)
    return out


# ----------------------------------------------------------------------
# Inside the compiler
# ----------------------------------------------------------------------

def plan_facts(sid: str, seconds: float, applied: Dict[str, Any], kept: List[int], narration: str) -> Dict[str, Any]:
    """Facts about one shot AFTER the overrides, from the plan's shot. `kept` maps the applied texts to their original index."""
    attention: List[int] = []
    explanatory: List[int] = []
    exp_index: List[int] = []
    for index, t in zip(kept, applied.get("text") or []):
        content = str(t.get("content", "")).strip()
        if not content:
            continue
        if t.get("kind") == "attention":
            attention.append(_count(content))
        else:
            explanatory.append(_count(content))
            exp_index.append(index)
    items: List[str] = []
    block = 0
    elements = applied.get("elements") or []
    for e in elements:
        content = e.get("content") or {}
        listed = _list_items(content)
        if listed:
            items += listed
        else:
            block += sum(_count(s) for s in _strings(content))
    return {"id": sid, "seconds": seconds, "attention": attention, "explanatory": explanatory, "exp_index": exp_index,
            "items": items, "block": block, "elements": len(elements), "pictures": len(applied.get("media") or []),
            "kinds": [str(e.get("kind")) for e in elements], "element_text": " ".join(_strings([e.get("content") or {} for e in elements])),
            "narration": narration, "exempt": False}


def plan_beat(shots: List[Dict[str, Any]], froms: List[int], total: int, changes: Dict[str, Dict[str, Any]],
              words: List[Dict[str, Any]], beat_start_s: float, notes: List[str],
              apply: Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]], fps: int = FPS) -> Tuple[List[Dict[str, Any]], List[int]]:
    """Returns (shots, froms) after merging shots and moving boundaries; `changes` (the overrides, by shot id) gets the
    automatic cuts and the "fast" flags added in place; `notes` gets one line per decision."""
    shots, froms = list(shots), list(froms)

    def build() -> List[Dict[str, Any]]:
        facts = []
        for i, shot in enumerate(shots):
            end = froms[i + 1] if i + 1 < len(froms) else total
            sid = str(shot.get("shot_id"))
            ov = changes.get(sid, {})
            original = shot.get("text") or []
            dropped = {int(x) for x in (ov.get("text") or {}).get("drop") or []}
            kept = [k for k in range(len(original)) if k not in dropped]
            narration = " ".join(w["text"] for w in words if froms[i] <= round((w["start"] - beat_start_s) * fps) < end)
            f = plan_facts(sid, (end - froms[i]) / fps, apply(shot, ov), kept, narration)
            mode = ov.get("pacing")
            f["exempt"] = mode is False
            f["mode"] = mode if isinstance(mode, str) else ""
            f["trim_ok"] = not ov.get("element") and f["elements"] <= 1
            facts.append(f)
        for i, f in enumerate(facts):                       # key content: data elements, and anything the narration talks about
            f["near"] = " ".join(facts[j]["narration"] for j in (i - 1, i, i + 1) if 0 <= j < len(facts))
            tokens = _tokens(f["element_text"])
            f["coverage"] = len(tokens & _tokens(f["near"])) / len(tokens) if tokens else 0.0
            nonlist = any(k not in LIST_KINDS for k in f["kinds"])
            f["key"] = bool(f["kinds"]) and not f["exempt"] and (
                nonlist or f["mode"] == "protect" or (f["coverage"] >= COVERED and f["mode"] != "expendable"))
        return facts

    def donate_of(facts: List[Dict[str, Any]]) -> List[float]:
        return [0.0 if f["exempt"] else max(0.0, f["seconds"] - max(need_of(f), MIN_SHOT_S)) for f in facts]

    def potential(facts: List[Dict[str, Any]], i: int) -> float:
        """Time the content could be on screen with no entrance delay. Cuts are decided on this alone (no borrowing),
        so a neighbour's spare time is only ever used for timing, never to excuse a cut that is not made."""
        return facts[i]["seconds"] - first_delay(facts[i], True)

    # 1. merge shots that would be left with nothing readable (only the blurred background)
    for _ in range(len(shots)):
        facts = build()
        hollow = None
        for i, f in enumerate(facts):
            if f["exempt"] or len(shots) < 2 or f["pictures"] or not has_content(f):
                continue
            result = decide(f, potential(facts, i), f["near"], f["trim_ok"], f["key"])
            if not result["left"]:
                hollow = i
                break
        if hollow is None:
            break
        into = hollow - 1 if hollow > 0 else hollow + 1
        if facts[into]["exempt"]:
            break
        notes.append(f"pacing: {facts[hollow]['id']} had more than its {facts[hollow]['seconds']:.1f} s allows and nothing readable "
                     f"was left, merged into {facts[into]['id']} (its time and its narration go there)")
        if hollow == 0:
            froms[1] = froms[0]
        del shots[hollow]
        del froms[hollow]

    # 2. cuts for what still does not fit (never for key content)
    facts = build()
    for i, f in enumerate(facts):
        if f["exempt"] or not has_content(f):
            continue
        avail = potential(facts, i)
        if need_of(f) <= avail:
            continue
        result = decide(f, avail, f["near"], f["trim_ok"], f["key"])
        entry = changes.setdefault(f["id"], {})
        if result["drop_text"]:
            text = entry.setdefault("text", {})
            text["drop"] = sorted({int(x) for x in text.get("drop") or []} | set(result["drop_text"]))
        if result["element"]:
            entry["element"] = result["element"]
        for line in result["notes"]:
            notes.append(f"pacing: {f['id']}: {line}")

    # 2b. key content that even borrowing cannot fit absorbs ONE neighbour that has nothing key of its own
    absorbed: set = set()
    for _ in range(len(shots)):
        facts = build()
        donate = donate_of(facts)
        target = None
        for i, f in enumerate(facts):
            if f["exempt"] or not f["key"] or f["id"] in absorbed:
                continue
            have = (f["seconds"] - first_delay(f, True) + (min(KEY_LEAD_S, donate[i - 1]) if i > 0 else 0.0)
                    + (min(KEY_BORROW_S, donate[i + 1]) if i + 1 < len(facts) else 0.0))
            if need_of(f) <= have + TOLERANCE_S:
                continue
            options = []
            for j in (i - 1, i + 1):
                if not (0 <= j < len(facts)) or facts[j]["exempt"] or facts[j]["key"]:
                    continue
                other = i + 1 if j < i else i - 1                   # the neighbour on the far side still lends time
                gain = min(KEY_LEAD_S if other < i else KEY_BORROW_S, donate[other]) if 0 <= other < len(facts) else 0.0
                if f["seconds"] + facts[j]["seconds"] - first_delay(f, True) + gain >= ABSORB_FIX * need_of(f):
                    options.append(j)
            if options:
                target = (i, min(options, key=lambda j: need_of(facts[j])), have)
                break
        if target is None:
            break
        i, j, have = target
        absorbed.add(facts[i]["id"])
        notes.append(f"pacing: {facts[j]['id']} merged into {facts[i]['id']}: its key content ({', '.join(facts[i]['kinds'])}) needs "
                     f"{need_of(facts[i]):.1f} s and could only get {have:.1f} s")
        if j < i:
            froms[i] = froms[j]
        del shots[j]
        del froms[j]

    # 3. timing: no entrance delay, then lead the cue / keep a little of the next shot (more for key content)
    facts = build()
    needs = [need_of(f) for f in facts]
    donate = donate_of(facts)
    for i in sorted(range(len(facts)), key=lambda k: -(needs[k] - facts[k]["seconds"])):
        f = facts[i]
        if f["exempt"] or not has_content(f) or needs[i] <= f["seconds"] - first_delay(f, False):
            continue
        changes.setdefault(f["id"], {})["fast"] = True
        deficit = needs[i] - (f["seconds"] - first_delay(f, True))
        if deficit <= TOLERANCE_S:
            notes.append(f"pacing: {f['id']}: text appears at once (it needs {needs[i]:.1f} s of its {f['seconds']:.1f} s)")
            continue
        lead_cap, borrow_cap = (KEY_LEAD_S, KEY_BORROW_S) if f["key"] else (LEAD_MAX_S, BORROW_MAX_S)
        lead = min(lead_cap, deficit, donate[i - 1]) if i > 0 else 0.0
        borrow = min(borrow_cap, max(0.0, deficit - lead), donate[i + 1]) if i + 1 < len(facts) else 0.0
        if lead >= 0.1:
            froms[i] -= round(lead * fps)
            donate[i - 1] -= lead
        else:
            lead = 0.0
        if borrow >= 0.1:
            froms[i + 1] += round(borrow * fps)
            donate[i + 1] -= borrow
        else:
            borrow = 0.0
        has = f["seconds"] + lead + borrow
        left = needs[i] - (has - first_delay(f, True))
        kept = " It is key content, so it is kept anyway." if f["key"] else ""
        notes.append(f"pacing: {f['id']}: text appears at once"
                     + (f", starts {lead:.1f} s before its cue" if lead else "")
                     + (f", keeps {borrow:.1f} s of the next shot" if borrow else "")
                     + (f"; STILL SHORT by {left:.1f} s (needs {needs[i]:.1f} s, has {has:.1f} s):{kept} plan level, more narration or fewer items"
                        if left > TOLERANCE_S else f" (needs {needs[i]:.1f} s, has {has:.1f} s)"))
    return shots, froms


# ----------------------------------------------------------------------
# Report on compiled scenes
# ----------------------------------------------------------------------

def shot_facts(shot: Dict[str, Any]) -> Dict[str, Any]:
    layers = shot["layers"]
    texts = [l for l in layers if l["type"] == "text"]
    elements = [l for l in layers if l["type"] == "element"]
    pictures = [l for l in layers if l["type"] == "image" and not l.get("blur")]
    items: List[str] = []
    block = 0
    for e in elements:
        listed = _list_items(e.get("content") or {})
        if listed:
            items += listed
        else:
            block += sum(_count(s) for s in _strings(e.get("content") or {}))
    first = min([l["from"] for l in texts + elements], default=0)
    exp = [_count(t["content"]) for t in texts if t["kind"] != "attention"]
    return {"id": shot["shot_id"], "seconds": shot["frames"] / FPS, "visible": (shot["frames"] - first) / FPS,
            "attention": [_count(t["content"]) for t in texts if t["kind"] == "attention"], "explanatory": exp,
            "exp_index": list(range(len(exp))), "items": items, "block": block, "pictures": len(pictures),
            "narration": " ".join(w["text"] for c in shot["subtitles"]["cards"] for w in c["words"])}


def analyse_beat(scene: Dict[str, Any]) -> List[Dict[str, Any]]:
    facts = [shot_facts(s) for s in scene["shots"]]
    needs = [need_of(f) for f in facts]
    donate = [max(0.0, f["seconds"] - max(n, MIN_SHOT_S)) for f, n in zip(facts, needs)]
    result = []
    for i, f in enumerate(facts):
        lead = min(LEAD_MAX_S, donate[i - 1]) if i > 0 else 0.0
        borrow = min(BORROW_MAX_S, donate[i + 1]) if i + 1 < len(facts) else 0.0
        avail = f["seconds"] - first_delay(f, True) + lead + borrow
        status = "ok" if needs[i] <= f["visible"] else ("timing" if needs[i] <= avail else "trim")
        around = " ".join(facts[j]["narration"] for j in (i - 1, i, i + 1) if 0 <= j < len(facts))
        notes = []
        if status == "trim":
            cut = decide(f, avail, around)
            notes = cut["notes"] + (["still too much for this line (plan level)"] if cut["over"] else [])
        result.append({"id": f["id"], "seconds": f["seconds"], "visible": f["visible"], "need": needs[i], "avail": avail,
                       "status": status, "notes": notes, "facts": f})
    return result


def describe(f: Dict[str, Any]) -> str:
    parts = []
    if f["attention"] or f["explanatory"]:
        parts.append(f"{len(f['attention']) + len(f['explanatory'])} text(s), {sum(f['attention']) + sum(f['explanatory'])} words")
    if f["items"]:
        parts.append(f"list of {len(f['items'])} steps, {sum(_count(x) for x in f['items'])} words")
    if f["block"]:
        parts.append(f"element, {f['block']} words")
    if f["pictures"]:
        parts.append(f"{f['pictures']} picture(s)")
    return ", ".join(parts) or "background only"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-run", required=True, help="the run's shared_context.json (its folder holds scenes/)")
    parser.add_argument("--beat", default="")
    args = parser.parse_args()
    scenes_dir = Path(args.from_run).resolve().parent / "scenes"
    files = sorted(scenes_dir.glob("scene_beat_*.json"), key=lambda p: int(re.findall(r"\d+", p.stem)[-1]))
    totals = {"ok": 0, "timing": 0, "trim": 0}
    for path in files:
        scene = json.loads(path.read_text(encoding="utf-8-sig"))
        if args.beat and scene["beat_id"] != args.beat:
            continue
        print(f"\n== {scene['beat_id']} ({scene['frames'] / FPS:.1f} s)")
        for r in analyse_beat(scene):
            totals[r["status"]] += 1
            ratio = r["need"] / max(0.1, r["visible"])
            print(f"  {r['id']:<11}{r['seconds']:>4.1f} s on screen, needs {r['need']:>4.1f} s (x{ratio:.1f})  [{describe(r['facts'])}]  -> {r['status'].upper()}")
            for line in r["notes"]:
                print(f"      would cut: {line}")
        for note in scene.get("notes", []):
            if note.startswith("pacing:"):
                print("  " + note)
    print(f"\nshots: {totals['ok']} readable, {totals['timing']} readable with the timing fixes, {totals['trim']} still too full")


if __name__ == "__main__":
    main()