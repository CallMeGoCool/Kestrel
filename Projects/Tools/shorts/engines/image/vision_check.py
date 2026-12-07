"""
Kestrel Shorts - Vision check
=============================

A probe: does the local model really SEE our pictures, and how well? It sends each generated picture of a run, with the
brief it was made for, to Ollama's multimodal chat and prints a small table of what the model says: does it match the
brief, is there visible text or a watermark, is anything distorted, are there modern objects.

It changes nothing in the run. Use it to judge the model on YOUR pictures before anything depends on it: a vision model
is a flagger (it points at pictures a human should look at), never a judge that deletes or regenerates by itself.

    python -m engines.image.vision_check --from-run <shared_context.json> [--only m1,m3] [--limit 8] [--model qwen3.5:4b]

Ollama must be running. Pictures are shrunk to 768 px on the long side before sending, to keep the image tokens (and the
time) small.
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
SCHEMA = {"type": "object", "properties": {
    "what_it_shows": {"type": "string"},
    "matches_brief": {"type": "boolean"},
    "visible_text_or_watermark": {"type": "boolean"},
    "distorted_or_artifacts": {"type": "boolean"},
    "modern_objects": {"type": "boolean"},
    "problems": {"type": "string"}},
    "required": ["what_it_shows", "matches_brief", "visible_text_or_watermark", "distorted_or_artifacts", "modern_objects", "problems"]}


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


def ask(model: str, brief: str, image_b64: str, period: bool) -> Dict[str, Any]:
    prompt = (f"You are checking one generated picture for a short explainer video. It was meant to show: \"{brief}\".\n"
              "Look at the picture and answer honestly:\n"
              "- what_it_shows: what you actually see, in at most 25 words.\n"
              "- matches_brief: does it show what was asked?\n"
              "- visible_text_or_watermark: any letters, words, captions or watermark in the picture?\n"
              "- distorted_or_artifacts: anything that looks broken (melted shapes, extra or missing parts, garbled objects)?\n"
              f"- modern_objects: anything modern (cars, plastic, power lines, modern clothes)?{' This is a period video, so be strict.' if period else ''}\n"
              "- problems: one short sentence, or an empty string if none.\nReturn JSON only.")
    body = {"model": model, "stream": False, "format": SCHEMA, "keep_alive": getattr(config, "LLM_KEEP_ALIVE", "30m"),
            "options": {"temperature": 0.1, "num_ctx": 4096}, "think": False,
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


def main() -> None:
    from core.run_context import RunContext
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-run", required=True)
    parser.add_argument("--only", default="", help="comma-separated image ids, for example m1,m3")
    parser.add_argument("--limit", type=int, default=8, help="how many pictures to check (default 8)")
    parser.add_argument("--model", default=getattr(config, "OLLAMA_MODEL", ""))
    args = parser.parse_args()

    ctx = RunContext.load(args.from_run)
    plan = ctx.read_stage_output("visual_plan") or {}
    briefs = {m["media_id"]: m.get("brief", "") for s in plan.get("shots", []) for m in s.get("media") or [] if m.get("source") != "reuse"}
    wanted = [m for m in args.only.split(",") if m] or list(briefs)
    period = bool(ctx.channel_id)                                                  # history: be strict about modern objects
    images_dir = Path(ctx.images_directory)
    rows, flagged = [], 0
    print(f"Model: {args.model}   (a vision model flags pictures for a human; it decides nothing)\n")
    for media_id in wanted[:args.limit]:
        path = find_picture(images_dir, media_id)
        if path is None:
            print(f"  {media_id:<5} no picture file yet")
            continue
        started = time.monotonic()
        try:
            verdict = ask(args.model, briefs.get(media_id, ""), encode(path), period)
        except Exception as exc:
            print(f"  {media_id:<5} FAILED: {exc}")
            continue
        seconds = time.monotonic() - started
        flags = [name for name, bad in (("TEXT", verdict["visible_text_or_watermark"]), ("DISTORTED", verdict["distorted_or_artifacts"]),
                                        ("MODERN", verdict["modern_objects"]), ("OFF-BRIEF", not verdict["matches_brief"])) if bad]
        flagged += bool(flags)
        print(f"  {media_id:<5} {seconds:4.1f}s  {'OK' if not flags else ' '.join(flags):<24} {verdict['what_it_shows']}")
        if verdict["problems"].strip():
            print(f"        -> {verdict['problems'].strip()}")
        rows.append({"media_id": media_id, **verdict})
    print(f"\n{len(rows)} picture(s) checked, {flagged} flagged. Compare with your own eye: does it catch what you see, and does it invent problems?")


if __name__ == "__main__":
    main()
