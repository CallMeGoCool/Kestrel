"""
Kestrel Shorts - Image Reviser
==============================

The human's "this picture is wrong" button. Given an image id and a note ("make it a Roman soldier laying stones",
"no modern objects", "wider, from above"), it:

  1. writes a new prompt for that ONE image with the same rules and the same look as the others (it reuses the Image
     Prompter's own writer, so the cast, writing and modern-object checks apply), keeping the note in the record;
  2. moves the old picture files into images/_replaced/<time>/ (nothing is lost, and the compiler cannot pick the old
     file by accident);
  3. lists what else is affected: pictures made from it by image-to-image (dependents, which should be redrawn so the
     video stays consistent) and every beat that shows it (including where it is reused).

It does not run ComfyUI. The pipeline (python -m app.run --revise-image ...) then redraws just those pictures with the
Image Service and compiles the scenes again.

    python -m agents.image_reviser --from-run <shared_context.json> --media m4 --note "a Roman soldier laying stones" [--no-dependents]
"""
from __future__ import annotations

import argparse
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from agents import image_prompter as ip
from agents._common import read_brief
from core.registry_loader import RegistryLoader
from engines.image.image_service import collect, lora_menu, slot_aspect


class ReviseError(RuntimeError):
    pass


def _owner(media_id: str, refs: Dict[str, str]) -> str:
    """The image a chain of reuses finally shows (m7 reuses m3 reuses m1 -> m1)."""
    seen = set()
    while media_id in refs and media_id not in seen:
        seen.add(media_id)
        media_id = refs[media_id]
    return media_id


def affected(plan: Dict[str, Any], media_id: str) -> Dict[str, List[str]]:
    """Beats that show `media_id` (directly or as a reuse) and the images drawn from it (variations, transitively)."""
    reuse_refs: Dict[str, str] = {}
    base_of: Dict[str, str] = {}
    for shot in plan.get("shots", []):
        for m in shot.get("media") or []:
            if m.get("source") == "reuse" and m.get("ref"):
                reuse_refs[m["media_id"]] = m["ref"]
            elif m.get("source") == "variation" and m.get("ref"):
                base_of[m["media_id"]] = _owner(m["ref"], reuse_refs)
    dependents: List[str] = []
    frontier = [media_id]
    while frontier:
        parent = frontier.pop()
        for child, base in base_of.items():
            if base == parent and child not in dependents:
                dependents.append(child)
                frontier.append(child)
    shown = {media_id, *dependents}
    beats = sorted({shot.get("beat_id", "") for shot in plan.get("shots", []) for m in shot.get("media") or []
                    if _owner(m["media_id"], reuse_refs) in shown})
    return {"dependents": dependents, "beats": beats}


def _banned(registry: RegistryLoader, channel_id: Optional[str], identity: Dict[str, str]) -> List[str]:
    banned = ["avatar"]
    for member in (registry.character_menu(channel_id) if channel_id else []):
        banned.append(member["id"].lower())
        if member.get("name"):
            banned.append(str(member["name"]).lower())
        banned += [str(p["pose_id"]).lower() for p in registry.pose_menu(member["id"]) if p.get("pose_id")]
    if "no modern" in f"{identity['channel']} {identity['world']}".lower():       # a period channel
        banned += ["modern", "contemporary"]
    return banned


def _look(ctx: Any, media_id: str, brief: str, note: str) -> Dict[str, str]:
    """What the vision model sees in the CURRENT picture and what it thinks is wrong. {} when it cannot look (advice only)."""
    try:
        from core import config
        from engines.image import vision_check as vc
        picture = vc.find_picture(Path(ctx.images_directory), media_id)
        if picture is None:
            return {}
        return vc.look(getattr(config, "OLLAMA_MODEL", ""), brief, note, vc.encode(picture))
    except Exception as exc:
        print(f"[Image Reviser] could not look at the picture ({exc}); using your note only.")
        return {}


def revise_image(ctx: Any, media_id: str, note: str, with_dependents: bool = True,
                 registry: Optional[RegistryLoader] = None, look: bool = True) -> Dict[str, Any]:
    note = " ".join(str(note).split())
    if not note:
        raise ReviseError("Say what should change, for example: --note \"a Roman soldier laying stones\".")
    plan = ctx.read_stage_output("visual_plan")
    prompts: Dict[str, Dict[str, Any]] = ctx.read_stage_output("image_prompts") or {}
    look_data = ctx.read_stage_output("image_look")
    if not plan or not look_data:
        raise ReviseError("This run has no visual plan or image look yet.")
    items = {i["media_id"]: i for i in collect(plan)}
    item = items.get(media_id)
    if item is None:
        raise ReviseError(f"There is no image {media_id!r} in this run (images: {', '.join(sorted(items))}).")
    if item["source"] == "reuse":
        raise ReviseError(f"{media_id} only shows {item['base']} again. Revise {item['base']} instead; the change shows everywhere it is used.")

    info = read_brief(ctx)
    registry = registry or RegistryLoader()
    channel_id = info["channel_id"]
    identity = ip._identity(registry, channel_id, ctx.world_id)
    interpretation = ctx.interpretation or {}
    menu = lora_menu(str(interpretation.get("content_rating") or "general"), identity["family_id"],
                     str(interpretation.get("audience_override") or ""))
    banned = _banned(registry, channel_id, identity)

    meta = {m["media_id"]: (shot.get("beat_id", ""), shot.get("intent", ""), m.get("framing", "medium"))
            for shot in plan.get("shots", []) for m in shot.get("media") or []}
    beat_id, intent, framing = meta[media_id]
    mode = "variation" if item["source"] == "variation" and item["base"] else "new"
    base = item["base"]
    base_text = (prompts.get(base, {}).get("subject") or "") if mode == "variation" else ""
    seen = _look(ctx, media_id, item["brief"], note) if look else {}
    seen_text = (f" The picture now shows: {seen['what_it_shows'].strip()} What is wrong: {seen['what_is_wrong'].strip()}" if seen.get("what_it_shows") else "")
    image = {"media_id": media_id, "mode": mode, "brief": f"{item['brief']} (requested change: {note}.{seen_text})",
             "shape": ip._shape(slot_aspect(item["layout"], item["slot"], item["count"])), "cutout": item["cutout"],
             "framing": framing, "intent": f"the human asked for this change: {note}", "change": item["change"], "base_text": base_text}
    script = ctx.read_stage_output("story_director")
    written = ip._prompt_chunk(info, beat_id, ip._beat_context(script).get(beat_id, {}), [image], look_data["look"], menu, banned)
    w = written[media_id]
    old = prompts.get(media_id, {})
    prompts[media_id] = {
        "positive": ip._dedupe(f"{w['subject']}, {look_data['look']}"),
        "negative": ip._bare(", ".join(x for x in (look_data.get("base_negative", ""), w["negative"]) if x)),
        "loras": w["loras"], "concern": w["concern"], "subject": w["subject"], "brief": item["brief"],   # the plan's brief: not "stale"
        "human_note": note, "previous_subject": old.get("subject", ""), "seen": seen}
    ctx.write_stage_output("image_prompts", prompts)

    effects = affected(plan, media_id)
    redo = [media_id] + (effects["dependents"] if with_dependents else [])
    images_dir = Path(ctx.images_directory)
    moved = 0
    stash = images_dir / "_replaced" / time.strftime("%Y%m%d_%H%M%S")
    for mid in redo:
        for f in sorted(images_dir.glob(f"{mid}_*")):
            stash.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), str(stash / f.name))
            moved += 1
    record = {"media_id": media_id, "note": note, "redo": redo, "beats": effects["beats"], "dependents": effects["dependents"],
              "files_moved": moved, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    seen_back = prompts[media_id].get("seen") or {}
    history = ctx.read_stage_output("image_revisions") or []
    ctx.write_stage_output("image_revisions", history + [record])
    return {**record, "prompt": prompts[media_id]["positive"], "seen": seen_back}


def main() -> None:
    from core.run_context import RunContext
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-run", required=True)
    parser.add_argument("--media", required=True, help="the image id, for example m4")
    parser.add_argument("--note", required=True, help="what should change")
    parser.add_argument("--no-dependents", action="store_true", help="do not redraw pictures made from this one")
    parser.add_argument("--no-look", action="store_true", help="do not let the vision model look at the current picture first")
    args = parser.parse_args()
    ctx = RunContext.load(args.from_run)
    try:
        result = revise_image(ctx, args.media, args.note, with_dependents=not args.no_dependents, look=not args.no_look)
    except ReviseError as exc:
        raise SystemExit(f"\n{exc}")
    print(f"[Image Reviser] new prompt for {result['media_id']}: {result['prompt']}")
    if result.get("seen"):
        print(f"[Image Reviser] the model saw: {result['seen'].get('what_it_shows')}  Wrong: {result['seen'].get('what_is_wrong')}")
    print(f"[Image Reviser] to redraw: {', '.join(result['redo'])}; beats affected: {', '.join(result['beats']) or '-'}; "
          f"{result['files_moved']} old file(s) moved to images/_replaced")
    if result["dependents"] and args.no_dependents:
        print(f"[Image Reviser] NOTE: {', '.join(result['dependents'])} were drawn from {result['media_id']} and now differ from it.")


if __name__ == "__main__":
    main()
