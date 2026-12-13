"""
Kestrel Shorts - one command from prompt to video
=================================================

    python -m app.run "explain how Roman roads were built, in about 45 seconds"      new run
    python -m app.run --latest                                                        continue the newest run
    python -m app.run --run <path to shared_context.json>                             continue a given run
    python -m app.run --latest --status                                               where is it?
    python -m app.run --latest --answer "the 45 second version"                       answer the Orchestrator's question
    python -m app.run --latest --gate script approve                                  human gate 1 (script and plan)
    python -m app.run --latest --gate script suggest "add why the roads were straight"
    python -m app.run --latest --gate script reject "wrong topic"
    python -m app.run --latest --gate beat approve-all                                human gate 2 (or the review page)
    python -m app.run --latest --reset-from visual_director                           run this stage and everything after it again
    python -m app.run --latest --until images                                         stop after a stage (to look at it)
    python -m app.run --latest --revise-image m4 a Roman soldier laying stones        redo one picture from your note
    python -m app.run --latest --reopen                                               open the beat review again (approvals stay)

It runs until it needs you (a question, a gate), fails, or finishes. Ctrl+C stops it safely; the same command continues.
Set $env:KESTREL_STYLE = "motion_graphics" first to try the other production style on a channel.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict

from app.pipeline import EARLY, STAGES, KestrelPipeline, PipelineError
from core import config

GATE_NAMES = {"script": "script", "beat": "beat_review", "beat_review": "beat_review"}
MARK = {"completed": "done", "completed_with_warnings": "done (warnings)", "running": "RUNNING", "failed": "FAILED",
        "interrupted": "INTERRUPTED", "pending": "-"}


def latest_context() -> Path:
    runs = sorted(Path(config.RUNS_DIR).glob("*/shared_context.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not runs:
        raise PipelineError(f"No runs found in {config.RUNS_DIR}.")
    return runs[0]


def show(status: Dict[str, Any]) -> None:
    print(f"\nRun {status['run_id']}   state: {status['state']}\n  {status['context_path']}")
    for row in status["stages"]:
        print(f"    {row['stage']:<18}{MARK.get(row['status'], row['status'])}")
    if status.get("reason"):
        print(f"\n  Reason: {status['reason']}")
    gate = status.get("gate")
    if gate:
        info = gate.get("info", {})
        print(f"\n  WAITING at the {gate['name']!r} gate.")
        for key in ("read", "script_lines", "shots", "review_verdict", "beats", "next"):
            if key in info and info[key] not in (None, [], ""):
                print(f"    {key}: {info[key]}")
        if info.get("flagged_pictures"):
            print("    pictures the vision check flagged (look at these first):")
            for line in info["flagged_pictures"]:
                print(f"      - {line}")
        if info.get("suggestions"):
            print("    the review suggests (you decide):")
            for line in info["suggestions"]:
                print(f"      - {line}")
        if info.get("unresolved"):
            print("    problems the review could not resolve:")
            for line in info["unresolved"]:
                print(f"      - {line}")
        print("    answer with:")
        for line in info.get("answer_with", []):
            print(f"      {line}")
    if status.get("video"):
        print(f"\n  FINAL VIDEO: {status['video']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("prompt", nargs="?", help="what the video is about (starts a new run)")
    parser.add_argument("--run", help="path to a run's shared_context.json")
    parser.add_argument("--latest", action="store_true", help="use the newest run")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--answer", help="your answer to the Orchestrator's clarification question")
    parser.add_argument("--gate", nargs="+", metavar=("NAME", "ACTION"), help="script approve|suggest \"note\"|reject \"why\"; beat approve-all")
    parser.add_argument("--force", action="store_true", help="approve the script even if the final review still finds grave problems")
    parser.add_argument("--revise-image", nargs="+", metavar=("IMAGE", "NOTE"),
                        help="redo one picture from your note, for example: --revise-image m4 a Roman soldier laying stones")
    parser.add_argument("--no-dependents", action="store_true", help="with --revise-image: do not redraw pictures made from it")
    parser.add_argument("--reopen", action="store_true", help="open the beat review again (your approvals stay) so the video can be rendered again")
    parser.add_argument("--reset-from", metavar="STAGE", help=f"one of: {', '.join(EARLY + STAGES)}")
    parser.add_argument("--until", default="", metavar="STAGE", help="stop after this stage")
    parser.add_argument("--no-continue", action="store_true", help="after a gate answer or a reset, do not run on")
    args = parser.parse_args()
    try:
        if args.prompt:
            pipe = KestrelPipeline.create(args.prompt)
            print(f"New run: {pipe.path}")
        else:
            pipe = KestrelPipeline(args.run or latest_context())
        if args.status:
            show(pipe.status())
            return
        if args.answer:
            show(pipe.answer_clarification(args.answer))
            return
        if args.revise_image:
            if len(args.revise_image) < 2:
                raise PipelineError("--revise-image needs the image id and your note, for example: --revise-image m4 a Roman soldier laying stones")
            record = pipe.revise_image(args.revise_image[0], " ".join(args.revise_image[1:]), with_dependents=not args.no_dependents)
            print(f"\nRedrew: {', '.join(record['redo'])}. Beats to review again: {', '.join(record['beats']) or '-'}.")
            print("Look at them, then approve (--gate beat approve-all) and run --latest again to render.")
            if args.no_continue:
                return
        if args.reopen:
            pipe.reset_from("beat_review", keep_approvals=True)
            print("Beat review reopened; your approvals are kept.")
        if args.reset_from:
            pipe.reset_from(args.reset_from)
            print(f"Reset from {args.reset_from}.")
            if args.no_continue:
                return
        if args.gate:
            name = GATE_NAMES.get(args.gate[0])
            if name is None or len(args.gate) < 2:
                raise PipelineError("--gate needs a name and an action, for example: --gate script approve")
            result = pipe.answer_gate(name, args.gate[1], " ".join(args.gate[2:]), args.force)
            print(result["message"])
            for line in result.get("issues", []):
                print(f"  - {line}")
            if not result["ok"] or args.no_continue:
                return
        show(pipe.advance(until=args.until))
    except PipelineError as exc:
        print(f"\n{exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
