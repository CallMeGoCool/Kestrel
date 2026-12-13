"""
Kestrel Shorts - Vision check
=============================

Looks at every picture a run has drawn, next to the brief it was drawn for, with the local multimodal model, and says
which ones a human should look at: they do not match the brief (a 0 to 10 score), show visible text or a watermark, look
distorted (melted shapes, extra or missing parts), or, on a period channel, contain modern objects.

It is a FLAGGER: it changes no picture and deletes nothing. The flags go to the review (`stages/image_check.json`, shown at
the beat-review gate) so a human can decide, and then redo a picture with --revise-image. A wrong flag costs a glance; a
missed one is what the human review is for.

    python -m engines.image.vision_check --from-run <shared_context.json> [--only m1,m3] [--limit 8] [--model NAME] [--write]

--write saves the result as the run's `image_check` stage (the pipeline does this). Pictures are shrunk to 768 px on the
long side before sending, and the model answers with a fixed seed and temperature 0, so the same picture gets the same
verdict. Ollama must be running.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from core import config

MAX_SIDE = 768
OFF_BRIEF_AT = 4                 # a match score at or below this is flagged
SCHEMA = {"type": "object", "properties": {
    "what_it_shows": {"type": "string"},
    "match_score": {"type": "integer"},
    "visible_text_or_watermark": {"type": "boolean"},
    "distorted_or_artifacts": {"type": "boolean"},
    "modern_objects": {"type": "boolean"},
    "problems": {"type": "string"}},
    "required": ["what_it_shows", "match_score", "visible_text_or_watermark", "distorted_or_artifacts", "modern_objects", "problems"]}


def encode(path: Path) -> str:
    """The picture as base64, shrunk so the model gets fewer image tokens."""
    try:
        from PIL import Image
        with Image.open(path) as img:
            img = img.convert("RGB")
            img.thumbnail((MAX_SIDE, MAX_SIDE))
            buffer = io.BytesIO()
            img.save(buffer, format="JPEG", quality=88)
            return base64.b64encode(buffer.getvalue()).decode("ascii")
    except ImportError:
        return base64.b64encode(path.read_bytes()).decode("ascii")


def period_strict(ctx: Any) -> bool:
    """True when the channel's or world's visual identity says 'no modern objects' (a period channel)."""
    root = Path(config.SHORTS_ROOT) / "core" / "registry"
    text = ""
    for rel in (f"channels/{ctx.channel_id}.json", f"worlds/{ctx.world_id}.json"):
        path = root / rel
        if path.is_file():
            try:
                text += " " + str(json.loads(path.read_text(encoding="utf-8-sig")).get("visual_identity", ""))
            except ValueError:
                pass
    return "no modern" in text.lower()


def ask(model: str, brief: str, image_b64: str, period: bool) -> Dict[str, Any]:
    prompt = (f"You are checking one generated picture for a short explainer video. It was meant to show: \"{brief}\".\n"
              "Look at the picture and answer honestly:\n"
              "- what_it_shows: what you actually see, in at most 25 words.\n"
              "- match_score: 0 to 10, how well the picture shows what was asked (10 = exactly, 5 = partly, 0 = something else).\n"
              "- visible_text_or_watermark: any letters, words, captions or watermark in the picture?\n"
              "- distorted_or_artifacts: anything that looks broken (melted shapes, extra or missing parts, garbled objects)?\n"
              + ("- modern_objects: anything modern (cars, plastic, power lines, modern clothes)? This is a period video, so be strict.\n"
                 if period else "- modern_objects: always false for this video.\n")
              + "- problems: one short sentence about the PICTURE itself (never about how the brief is worded), or an empty string if none.\nReturn JSON only.")
    return chat(model, prompt, image_b64, SCHEMA)


LOOK_SCHEMA = {"type": "object", "properties": {"what_it_shows": {"type": "string"}, "what_is_wrong": {"type": "string"}},
               "required": ["what_it_shows", "what_is_wrong"]}


def look(model: str, brief: str, note: str, image_b64: str) -> Dict[str, Any]:
    """For the revise loop: what the picture shows now, and what is wrong with it given the brief and the human's note."""
    prompt = (f"A human reviewing a video asked to change this generated picture. It was meant to show: \"{brief}\". "
              f"The human said: \"{note}\".\nLook at the picture.\n"
              "- what_it_shows: what you actually see, in at most 25 words.\n"
              "- what_is_wrong: in one sentence, what is wrong or missing compared with the brief and the human's note.\nReturn JSON only.")
    return chat(model, prompt, image_b64, LOOK_SCHEMA)


def chat(model: str, prompt: str, image_b64: str, schema: Dict[str, Any]) -> Dict[str, Any]:
    body = {"model": model, "stream": False, "format": schema, "keep_alive": getattr(config, "LLM_KEEP_ALIVE", "30m"),
            "options": {"temperature": 0, "seed": 7, "num_ctx": 4096}, "think": False,
            "messages": [{"role": "user", "content": prompt, "images": [image_b64]}]}
    url = config.OLLAMA_BASE_URL + "/api/chat"
    response = requests.post(url, json=body, timeout=300)
    if response.status_code == 400 and "think" in response.text.lower():          # a model without a thinking switch
        body.pop("think")
        response = requests.post(url, json=body, timeout=300)
    if response.status_code != 200:
        raise RuntimeError(f"Ollama answered {response.status_code}: {response.text[:300]}")
    return json.loads(response.json()["message"]["content"])


def find_picture(images_dir: Path, media_id: str) -> Optional[Path]:
    files = sorted(images_dir.glob(f"{media_id}_*.png"))
    plain = [f for f in files if not f.stem.endswith("_cutout")]
    return (plain or files or [None])[0]


def flags_of(verdict: Dict[str, Any], period: bool) -> List[str]:
    flags = []
    if verdict.get("visible_text_or_watermark"):
        flags.append("TEXT")
    if verdict.get("distorted_or_artifacts"):
        flags.append("DISTORTED")
    if period and verdict.get("modern_objects"):
        flags.append("MODERN")
    if int(verdict.get("match_score", 10)) <= OFF_BRIEF_AT:
        flags.append("OFF-BRIEF")
    return flags


def check_run(ctx: Any, only: Optional[List[str]] = None, limit: int = 0, model: str = "") -> Dict[str, Any]:
    plan = ctx.read_stage_output("visual_plan") or {}
    briefs, beats = {}, {}
    for shot in plan.get("shots", []):
        for m in shot.get("media") or []:
            if m.get("source") != "reuse":
                briefs[m["media_id"]] = m.get("brief", "")
                beats[m["media_id"]] = shot.get("beat_id", "")
    wanted = [m for m in (only or list(briefs)) if m in briefs]
    wanted = wanted[:limit] if limit else wanted
    model = model or getattr(config, "OLLAMA_MODEL", "")
    period = period_strict(ctx)
    images_dir = Path(ctx.images_directory)
    rows: List[Dict[str, Any]] = []
    print(f"Model: {model}   period channel: {period}   (a flagger for a human; it decides nothing)\n")
    for media_id in wanted:
        path = find_picture(images_dir, media_id)
        if path is None:
            print(f"  {media_id:<5} no picture file yet")
            continue
        started = time.monotonic()
        try:
            verdict = ask(model, briefs[media_id], encode(path), period)
        except Exception as exc:
            print(f"  {media_id:<5} FAILED: {exc}")
            rows.append({"media_id": media_id, "beat_id": beats[media_id], "error": str(exc), "flags": []})
            continue
        flags = flags_of(verdict, period)
        print(f"  {media_id:<5} {time.monotonic() - started:4.1f}s  score {verdict.get('match_score', '?'):>2}  "
              f"{'OK' if not flags else ' '.join(flags):<22} {verdict['what_it_shows']}")
        if verdict["problems"].strip():
            print(f"        -> {verdict['problems'].strip()}")
        rows.append({"media_id": media_id, "beat_id": beats[media_id], "brief": briefs[media_id], "flags": flags, **verdict})
    failed = [r for r in rows if r.get("error")]
    flagged = [r for r in rows if r["flags"]]
    print(f"\n{len(rows) - len(failed)} picture(s) checked, {len(flagged)} flagged" + (f", {len(failed)} could not be checked" if failed else "") + ".")
    return {"model": model, "period_channel": period, "checked": len(rows) - len(failed), "flagged": flagged, "errors": len(failed), "rows": rows}


def main() -> None:
    from core.run_context import RunContext
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-run", required=True)
    parser.add_argument("--only", default="", help="comma-separated image ids, for example m1,m3")
    parser.add_argument("--limit", type=int, default=0, help="check at most this many pictures (default: all)")
    parser.add_argument("--model", default="")
    parser.add_argument("--write", action="store_true", help="save the result as the run's image_check stage")
    args = parser.parse_args()
    ctx = RunContext.load(args.from_run)
    result = check_run(ctx, [m for m in args.only.split(",") if m] or None, args.limit, args.model)
    if args.write:
        old = ctx.read_stage_output("image_check") or {}
        if args.only and old.get("rows"):                                   # only some pictures were checked again: keep the other rows
            fresh_ids = {r["media_id"] for r in result["rows"]}
            rows = [r for r in old["rows"] if r["media_id"] not in fresh_ids] + result["rows"]
            result = {**result, "rows": rows, "flagged": [r for r in rows if r["flags"]],
                      "checked": sum(1 for r in rows if not r.get("error")), "errors": sum(1 for r in rows if r.get("error"))}
        ctx.write_stage_output("image_check", result)
        print("Saved as the run's image_check stage.")
    if result["rows"] and result["errors"] == len(result["rows"]):
        raise SystemExit("None of the pictures could be checked (is Ollama running, and does the model accept images?).")


if __name__ == "__main__":
    main()
