"""
Kestrel Shorts - Pipeline: from a prompt to the final video, in one command
===========================================================================

Drives the whole chain and remembers where it is, so a run can be stopped (Ctrl+C), fail, or wait for you, and be
continued with the same command.

  1. orchestrator ... story_director   your existing WorkflowRunner (app/workflow_runner.py), unchanged. It still asks
                                       a clarification question when the request is unclear.
  2. everything after                  the stages below, tracked in the same shared_context.json (stage_results, and a
                                       "pipeline" block in `workflow` for the status and the gates).

  visual_director   the visual plan
  reviewer          the draft review, and the creative loop: when it finds grave problems (or the visual plan asks the
                    Story Director to split a crowded beat), the script and/or the plan are revised, at most
                    MAX_NEGOTIATION_ROUNDS times
  script_gate       HUMAN GATE 1: you read the script and the plan, then approve, suggest a change, or reject
  voice_director, voice, image_prompter, images
  image_check       the local vision model looks at every picture next to its brief and flags the doubtful ones (advice only:
                    it never changes a picture, and it is skipped with a warning if the model or Ollama cannot do it)
  scenes            the scene compiler;  frame_supervisor;  motion_director (only if the channel's style uses it)
  beat_review       HUMAN GATE 2: you review every beat (the review page, or engines/video/review.py)
  master            the final render with loudness (engines/video/master.py --require-approved)

Heavy engines run as their own processes (python -m ...): the GPU is freed when each one ends, an engine's own caches
make a rerun cheap, and Ctrl+C stops it cleanly. Before a stage that needs a service, the pipeline checks it is running.

    python -m app.run "explain how Roman roads were built, in about 45 seconds"
    python -m app.run --latest                          continue the newest run
    python -m app.run --latest --gate script approve    ...and so on (see app/run.py)
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app.workflow_runner import WorkflowRunner
from core import config
from core.run_context import RunContext, utc_now

EARLY = ("orchestrator", "researcher", "architect", "script_refiner", "story_director")
STAGES = ("visual_director", "reviewer", "script_gate", "voice_director", "voice", "image_prompter", "images", "image_check",
          "scenes", "frame_supervisor", "motion_director", "beat_review", "master")
GATE_STAGE = {"script": "script_gate", "beat_review": "beat_review"}
DONE = ("completed", "completed_with_warnings")


class PipelineError(RuntimeError):
    pass


class StageProcessError(PipelineError):
    pass


class PreflightError(PipelineError):
    pass


class GatePause(Exception):
    """Raised by a gate stage that is still waiting for the human."""

    def __init__(self, name: str, info: Dict[str, Any]) -> None:
        super().__init__(name)
        self.name, self.info = name, info


# ----------------------------------------------------------------------
# Helpers: services and engine processes
# ----------------------------------------------------------------------

def _reachable(url: str, timeout: float = 3.0) -> bool:
    try:
        urllib.request.urlopen(url, timeout=timeout)
        return True
    except urllib.error.HTTPError:
        return True                                         # it answered, which is all we need
    except (urllib.error.URLError, OSError):
        return False


_PERCENT, _FRACTION = re.compile(r"(\d+)%"), re.compile(r"(\d+)/(\d+)")
_PROGRESS = ("Bundling", "Copying public dir", "Rendered ", "Encoded ", "Rendering ")


def _is_repeat(text: str, seen: Dict[str, int]) -> bool:
    """True for a progress line (Remotion prints one per frame) that does not add anything to the one already shown."""
    if not text.startswith(_PROGRESS):
        return False
    percent, fraction = _PERCENT.search(text), _FRACTION.search(text)
    if percent:
        bucket = int(percent.group(1)) // 20
    elif fraction and int(fraction.group(2)):
        bucket = int(fraction.group(1)) * 10 // int(fraction.group(2))
    else:
        seen["_n"] = seen.get("_n", 0) + 1
        bucket = seen["_n"] // 8
    key = text.split()[0]
    if seen.get(key) == bucket:
        return True
    seen[key] = bucket
    return False


def run_module(module: str, args: List[str]) -> List[str]:
    """Run `python -m <module> <args>` from the project folder, showing its output live. Returns the last lines."""
    cmd = [sys.executable, "-u", "-m", module, *args]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    proc = subprocess.Popen(cmd, cwd=str(config.SHORTS_ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", env=env)
    tail: List[str] = []
    seen: Dict[str, int] = {}
    try:
        for line in proc.stdout:                            # type: ignore[union-attr]
            if not _is_repeat(line.rstrip(), seen):
                print(line, end="")
            tail = (tail + [line.rstrip()])[-40:]
        proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        raise
    if proc.returncode != 0:
        raise StageProcessError(f"{module} exited with code {proc.returncode}:\n  " + "\n  ".join(tail[-12:]))
    return tail


def _feedback(issues: List[Dict[str, Any]], source: str) -> Dict[str, Any]:
    """Revision feedback in the shape the Story Director and the Visual Director accept."""
    return {"source": source, "status": "revision_requested", "suggestions": [],
            "issues": [{"id": str(i.get("id") or f"{source[:1]}{n}"), "from": source, "beat_id": i.get("beat_id") or "any",
                        "problem": str(i.get("problem", "")), "suggestion": str(i.get("suggestion", ""))}
                       for n, i in enumerate(issues, 1)]}


# ----------------------------------------------------------------------
# The pipeline
# ----------------------------------------------------------------------

class KestrelPipeline:
    def __init__(self, context_path: Path | str) -> None:
        self.path = Path(context_path).resolve()
        self.ctx = RunContext.load(self.path)

    @classmethod
    def create(cls, prompt: str, preferences: Optional[Dict[str, Any]] = None,
               constraints: Optional[List[str]] = None) -> "KestrelPipeline":
        runner = WorkflowRunner.create(prompt, preferences, constraints)
        return cls(runner.controller.context_path)

    # ---- state ------------------------------------------------------

    def _reload(self) -> None:
        self.ctx = RunContext.load(self.path)

    def _save(self) -> None:
        self.ctx.save(self.path)

    def _pipe(self) -> Dict[str, Any]:
        pipe = self.ctx.workflow.setdefault("pipeline", {"status": "created", "gates": {}})
        pipe.setdefault("gates", {})
        return pipe

    def _entry(self, stage: str) -> Dict[str, Any]:
        return self.ctx.stage_results.get(stage, {})

    def _done(self, stage: str) -> bool:
        return self._entry(stage).get("status") in DONE

    def _early_done(self) -> bool:
        return all(self._done(s) for s in EARLY)

    def _ensure_stage_files(self) -> None:
        """Every early stage's full result as a file in stages/, which is where the later agents read it."""
        for stage in EARLY:
            inline = self._entry(stage).get("result")
            if inline is not None and self.ctx.read_stage_output(stage) is None:
                self.ctx.write_stage_output(stage, inline)

    def style(self) -> Dict[str, Any]:
        from engines.video import styles
        return styles.resolve(self.ctx.channel_id or "")

    def status(self) -> Dict[str, Any]:
        ctx = self.ctx
        pipe = ctx.workflow.get("pipeline") or {}
        rows = [{"stage": s, "status": ctx.stage_results.get(s, {}).get("status", "pending")} for s in EARLY + STAGES]
        if not self._early_done():
            state = ctx.workflow.get("status")
            reason = ctx.workflow.get("clarification_reason") or ctx.workflow.get("failure_reason")
        else:
            state, reason = pipe.get("status", "created"), pipe.get("reason")
        return {"run_id": ctx.run_id, "context_path": str(self.path), "state": state, "reason": reason,
                "stages": rows, "gate": pipe.get("gate"), "video": ctx.finalization.get("video_artifact")}

    # ---- running ----------------------------------------------------

    def _advance_early(self) -> Dict[str, Any]:
        runner = WorkflowRunner.resume(self.path)
        workflow = runner.context.workflow
        state = workflow.get("status")
        if state == "running":                                              # stopped in the middle of a stage (Ctrl+C, a crash)
            current = workflow.get("current_stage")
            if runner.context.stage_results.get(current, {}).get("status") == "running":
                runner.controller.recover_interrupted_stage()
                runner.context.stage_results[current]["status"] = "failed"  # resume_after_failure() only accepts "failed"
                runner.controller._persist()
                state = "failed"
        if state == "failed":
            return runner.resume_after_failure()
        return runner.run()

    def answer_clarification(self, text: str) -> Dict[str, Any]:
        self._reload()
        if self.ctx.workflow.get("status") != "awaiting_clarification":
            raise PipelineError("The run is not waiting for an answer to a question (--answer is only for the Orchestrator's "
                                "clarification question). Use --status to see what it is waiting for.")
        runner = WorkflowRunner.resume(self.path)
        runner.resolve_clarification(text)
        return self.advance()

    def advance(self, until: str = "") -> Dict[str, Any]:
        """Run everything that can run, until a gate, a failure, `until` (a stage name) or the end."""
        if until and until not in EARLY + STAGES:
            raise PipelineError(f"Unknown stage {until!r} (stages: {', '.join(EARLY + STAGES)}).")
        self._reload()
        if self._pipe().get("status") == "completed":
            return self.status()
        if not self._early_done():
            try:
                self._advance_early()
            except KeyboardInterrupt:
                print("\nInterrupted. Continue later with the same command.")
                self._reload()
                return self.status()
            except Exception as exc:                                        # the runner already recorded the failure in the context
                print(f"\nStopped at an early stage: {exc}")
            self._reload()
            if not self._early_done():
                return self.status()
        self._ensure_stage_files()
        if until in EARLY:
            return self.status()
        for stage in STAGES:
            if self._done(stage):
                if until == stage:
                    return self.status()
                continue
            outcome = self._run_stage(stage)
            if outcome != "ok" or until == stage:
                return self.status()
        self._finalize()
        return self.status()

    def _run_stage(self, stage: str) -> str:
        entry = dict(self._entry(stage))
        entry.update(status="running", started_at=utc_now(), finished_at=None, error=None, attempt_count=int(entry.get("attempt_count", 0)) + 1)
        entry.pop("waiting_for", None)
        self.ctx.stage_results[stage] = entry
        pipe = self._pipe()
        pipe.update(status="running", current_stage=stage)                  # "running" only while a stage really runs
        pipe.pop("reason", None)                                            # running again is the retry
        self._save()
        print(f"\n=== {stage} ===")
        try:
            result = HANDLERS[stage](self)
            done = dict(self._entry(stage))
            done.update(status="completed_with_warnings" if isinstance(result, dict) and result.get("warnings") else "completed",
                        finished_at=utc_now(), error=None, result=result)
            self.ctx.stage_results[stage] = done
            pipe = self._pipe()
            if (pipe.get("gate") or {}).get("stage") == stage:
                pipe.pop("gate")
            self._save()
            return "ok"
        except GatePause as pause:
            waiting = dict(self._entry(stage))
            waiting.update(status="pending", finished_at=None, waiting_for=pause.name)
            self.ctx.stage_results[stage] = waiting
            self._pipe().update(status="awaiting_gate", gate={"name": pause.name, "stage": stage, "info": pause.info, "since": utc_now()})
            self._save()
            print(f"\nWaiting for you at the {pause.name!r} gate.")
            return "paused"
        except KeyboardInterrupt:
            self._mark_failed(stage, "interrupted", "Interrupted by the user (Ctrl+C).")
            print("\nInterrupted. Continue with the same command; the stage runs again from its own cache.")
            return "failed"
        except Exception as exc:
            self._mark_failed(stage, "failed", f"{type(exc).__name__}: {exc}")
            print(f"\nStage {stage!r} failed:\n  {exc}\nFix the cause, then run the same command again to retry it.")
            return "failed"

    def _mark_failed(self, stage: str, status: str, error: str) -> None:
        failed = dict(self._entry(stage))
        failed.update(status=status, finished_at=utc_now(), error=error)
        self.ctx.stage_results[stage] = failed
        self._pipe().update(status="failed", reason=f"{stage}: {error}")
        self._save()

    def _finalize(self) -> None:
        video = (self._entry("master").get("result") or {}).get("video")
        now = utc_now()
        self.ctx.finalization.update(status="completed", video_artifact=video, completed_at=now)
        self.ctx.workflow.update(status="completed", finished_at=now)
        self._pipe().update(status="completed")
        self._pipe().pop("gate", None)
        self._save()
        print(f"\nDone. Final video: {video}")

    # ---- reset ------------------------------------------------------

    def reset_from(self, stage: str, keep_approvals: bool = False) -> None:
        """Forget `stage` and everything after it (the engines' own caches keep what is still valid) so it runs again."""
        order = EARLY + STAGES
        if stage not in order:
            raise PipelineError(f"Unknown stage {stage!r} (stages: {', '.join(order)}).")
        self._reload()
        dropped = order[order.index(stage):]
        for s in dropped:
            self.ctx.stage_results.pop(s, None)
        workflow = self.ctx.workflow
        workflow["completed_stages"] = [s for s in workflow.get("completed_stages", []) if s not in dropped]
        workflow["failed_stages"] = [s for s in workflow.get("failed_stages", []) if s not in dropped]
        pipe = self._pipe()
        pipe.update(status="created")
        pipe.pop("gate", None)
        pipe.pop("reason", None)
        pipe["gates"] = {k: v for k, v in pipe["gates"].items() if GATE_STAGE.get(k) not in dropped}
        if stage in EARLY:                                                   # re-open the existing runner at that stage
            workflow.update(status="created", current_stage=stage)
            workflow.pop("failure_reason", None)
            workflow.pop("finished_at", None)
        self.ctx.finalization.update(status="pending", video_artifact=None, completed_at=None)
        self._save()
        if "beat_review" in dropped and not keep_approvals:
            self.forget_approvals()

    # ---- the gates --------------------------------------------------

    def answer_gate(self, name: str, action: str, text: str = "", force: bool = False) -> Dict[str, Any]:
        self._reload()
        gate = self._pipe().get("gate") or {}
        if gate.get("name") != name:
            raise PipelineError(f"The pipeline is not waiting at the {name!r} gate (it is waiting at {gate.get('name') or 'no gate'}).")
        if name == "script":
            return self._answer_script_gate(action, text, force)
        if name == "beat_review":
            from engines.video import review
            run_dir = self.ctx.run_directory
            if action == "approve-all":
                for beat in review.beat_ids(run_dir):
                    review.approve(run_dir, beat)
            elif action.startswith("approve:"):
                review.approve(run_dir, action.split(":", 1)[1])
            else:
                raise PipelineError("The beat review is answered with approve-all or approve:<beat> (or the review page).")
            return {"ok": True, "message": f"next to review: {review.next_pending(run_dir) or '(all approved)'}"}
        raise PipelineError(f"Unknown gate {name!r}.")

    def _answer_script_gate(self, action: str, text: str, force: bool) -> Dict[str, Any]:
        if action == "approve":
            review = self.review(final=True)
            grave = [i for i in review.get("issues", []) if i.get("severity") == "grave"]
            if review.get("verdict") == "grave_error" and not force:
                return {"ok": False, "message": "The final review still finds grave problems. Fix them with `suggest`, or approve anyway with --force.",
                        "issues": [i.get("problem", "") for i in grave]}
            pipe = self._pipe()
            pipe["gates"]["script"] = {"action": "approve", "text": text, "at": utc_now(), "forced": bool(force and grave)}
            pipe.pop("gate", None)
            pipe["status"] = "running"
            self._save()
            return {"ok": True, "message": "Script approved."}
        if action == "suggest":
            if not text.strip():
                raise PipelineError("suggest needs your note, for example: --gate script suggest \"add why the roads were straight\"")
            self.revise_story(_feedback([{"id": "h1", "problem": text.strip(), "beat_id": "any"}], "human"))
            self.reset_from("visual_director")
            return {"ok": True, "message": "The Story Director revised the script; the plan and the review run again."}
        if action == "reject":
            pipe = self._pipe()
            pipe.update(status="failed", reason=f"rejected at the script gate: {text.strip() or 'no reason given'}")
            pipe.pop("gate", None)
            self._save()
            return {"ok": True, "message": "Rejected. Start again with --reset-from story_director (or another stage), or a new prompt."}
        raise PipelineError("The script gate is answered with approve, suggest or reject.")

    # ---- services and engines --------------------------------------

    def require_ollama(self) -> None:
        if not _reachable(config.OLLAMA_BASE_URL + "/api/tags"):
            raise PreflightError(f"Ollama is not running at {config.OLLAMA_BASE_URL}. Start it, then run the same command again.")

    def require_comfy(self) -> None:
        if not _reachable(config.COMFYUI_URL + "/system_stats"):
            raise PreflightError(f"ComfyUI is not running at {config.COMFYUI_URL}. Start it, then run the same command again.")

    def forget_approvals(self) -> bool:
        """Delete the per-beat approvals (scenes/review.json). Returns True if there were any."""
        path = Path(self.ctx.run_directory) / "scenes" / "review.json"
        existed = path.is_file()
        path.unlink(missing_ok=True)
        return existed

    def run(self, module: str, extra: Optional[List[str]] = None) -> List[str]:
        self._save()
        lines = run_module(module, ["--from-run", str(self.path), *(extra or [])])
        self._reload()                                                     # the engine may have saved the context
        return lines

    def need_file(self, stage_file: str) -> Any:
        data = self.ctx.read_stage_output(stage_file)
        if data is None:
            raise StageProcessError(f"The stage should have written stages/{stage_file}.json, but it is missing.")
        return data

    def revise_image(self, media_id: str, note: str, with_dependents: bool = True) -> Dict[str, Any]:
        """The human's "this picture is wrong": a new prompt from the note, only the affected pictures redrawn, the scenes
        compiled again, and the beats that show them marked for review. Other beats keep their approval."""
        self._reload()
        if not self._done("images"):
            raise PipelineError("The pictures are not drawn yet. Until then, change things with: --gate script suggest \"your note\"")
        self.require_ollama()
        self.require_comfy()
        self.run("agents.image_reviser", ["--media", media_id, "--note", note] + ([] if with_dependents else ["--no-dependents"]))
        record = self.need_file("image_revisions")[-1]
        self.run("engines.image.image_service", ["--go", "--only", ",".join(record["redo"])])
        try:                                                                 # did the change fix it? (advice only)
            self.run("engines.image.vision_check", ["--only", ",".join(record["redo"]), "--write"])
        except PipelineError as exc:
            print(f"[Pipeline] the picture check did not run: {exc}")
        self.run("engines.video.scene_compiler")
        from engines.video import review
        for beat in record["beats"]:
            review.mark_changed(self.ctx.run_directory, beat)
        if self._done("master") or self._pipe().get("status") == "completed":
            self.reset_from("beat_review", keep_approvals=True)
        return record

    def make_visual_plan(self, phase: str = "draft", feedback: Optional[Dict[str, Any]] = None,
                         previous: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        from agents.visual_director import run_visual_director
        from core.models.script import Script
        self.require_ollama()
        script = Script(**self.need_file("story_director"))
        kwargs: Dict[str, Any] = {} if phase == "draft" else {"phase": phase, "revision_feedback": feedback, "previous_plan": previous}
        plan = run_visual_director(script, context=self.ctx, **kwargs)
        self.ctx.write_stage_output("visual_plan", plan)
        self._save()
        return plan

    def revise_story(self, feedback: Dict[str, Any]) -> None:
        """One revision round of the Story Director, through the existing runner's own input building."""
        self.require_ollama()
        runner = WorkflowRunner.resume(self.path)
        runner.handler_kwargs["story_director"] = {"phase": "revision", "revision_feedback": feedback,
                                                   "previous_script": self.need_file("story_director")}
        result = runner._normalize_result(runner._run_story_director(**runner._build_story_director_inputs()))
        runner._store_stage_context("story_director", result)
        runner.context.stage_results.setdefault("story_director", {})["result"] = result
        runner.context.write_stage_output("story_director", result)
        runner.context.save(runner.controller.context_path)
        self._reload()

    def review(self, final: bool) -> Dict[str, Any]:
        self.require_ollama()
        self.run("agents.reviewer", ["--final"] if final else [])
        return self.need_file("review_final" if final else "review_draft")


# ----------------------------------------------------------------------
# Stage handlers
# ----------------------------------------------------------------------

def _stage_visual_director(p: KestrelPipeline) -> Dict[str, Any]:
    plan = p.make_visual_plan("draft")
    return {"stage_file": "visual_plan", "shots": len(plan.get("shots", [])), "script_requests": len(plan.get("script_requests", []))}


def _stage_reviewer(p: KestrelPipeline) -> Dict[str, Any]:
    """The draft review and the creative loop: revise, at most MAX_NEGOTIATION_ROUNDS times, then hand what is left to the gate."""
    from agents.visual_director import script_requests_as_feedback
    rounds, history = 0, []
    while True:
        review = p.review(final=False)
        plan = p.need_file("visual_plan")
        grave = [i for i in review.get("issues", []) if i.get("severity") == "grave"]
        requests = plan.get("script_requests") or []
        history.append({"round": rounds, "verdict": review.get("verdict"), "grave": len(grave), "script_requests": len(requests)})
        print(f"[Pipeline] review round {rounds}: {review.get('verdict')}, {len(grave)} grave issue(s), "
              f"{len(requests)} request(s) to the Story Director")
        story = [i for i in grave if i.get("target") in ("story_director", "both")]
        visual = [i for i in grave if i.get("target") in ("visual_director", "both")]
        if (review.get("verdict") != "grave_error" and not requests) or rounds >= config.MAX_NEGOTIATION_ROUNDS:
            break
        rounds += 1
        if story or requests:
            feedback = _feedback(story, "reviewer")
            feedback["issues"] += script_requests_as_feedback(plan)["issues"]
            print(f"[Pipeline] round {rounds}: the Story Director revises the script ({len(feedback['issues'])} point(s)), then the plan is made again")
            p.revise_story(feedback)
            p.make_visual_plan("draft")
        else:
            print(f"[Pipeline] round {rounds}: the Visual Director revises the plan ({len(visual)} point(s))")
            p.make_visual_plan("revision", _feedback(visual, "reviewer"), plan)
    left = [i.get("problem", "") for i in review.get("issues", []) if i.get("severity") == "grave"]
    result: Dict[str, Any] = {"verdict": review.get("verdict"), "rounds": rounds, "history": history, "stage_file": "review_draft"}
    if review.get("verdict") == "grave_error":
        result["warnings"] = [f"{len(left)} grave issue(s) remain after {rounds} round(s); you decide at the script gate"]
        result["unresolved"] = left
    return result


def _stage_script_gate(p: KestrelPipeline) -> Dict[str, Any]:
    answer = p._pipe()["gates"].get("script")
    if answer and answer.get("action") == "approve":
        return {"approved": True, "forced": bool(answer.get("forced")), "at": answer.get("at")}
    review = p.ctx.read_stage_output("review_draft") or {}
    script = p.ctx.read_stage_output("story_director") or {}
    plan = p.ctx.read_stage_output("visual_plan") or {}
    raise GatePause("script", {
        "read": [str(p.ctx.stage_output_path("story_director")), str(p.ctx.stage_output_path("visual_plan"))],
        "script_lines": len(script.get("sections", [])), "shots": len(plan.get("shots", [])), "review_verdict": review.get("verdict"),
        "unresolved": [i.get("problem", "") for i in review.get("issues", []) if i.get("severity") == "grave"],
        "suggestions": [f"{i.get('check')} {i.get('beat_id')}: {i.get('problem')}" for i in review.get("issues", [])
                        if i.get("severity") == "suggestion"][:10],
        "answer_with": ["python -m app.run --latest --gate script approve", "python -m app.run --latest --gate script suggest \"your note\"",
                        "python -m app.run --latest --gate script reject \"why\""]})


def _stage_voice_director(p: KestrelPipeline) -> Dict[str, Any]:
    p.require_ollama()
    p.run("agents.voice_director")
    p.need_file("voice_plan")
    return {"stage_file": "voice_plan"}


def _stage_voice(p: KestrelPipeline) -> Dict[str, Any]:
    p.run("engines.voice.voice_engine", ["--go"])
    timing = p.need_file("voice_timing")
    return {"stage_file": "voice_timing", "seconds": timing.get("duration")}


def _stage_image_prompter(p: KestrelPipeline) -> Dict[str, Any]:
    p.require_ollama()
    p.run("agents.image_prompter")
    prompts = p.need_file("image_prompts")
    blocked = [f"{m}: {v.get('blocked')}" for m, v in prompts.items() if v.get("blocked")]
    if blocked:
        raise PipelineError("These pictures cannot be drawn as planned (the Visual Director must change them):\n  " + "\n  ".join(blocked)
                            + "\nUse --reset-from visual_director to plan again, or --gate script suggest \"note\" before the script gate.")
    return {"stage_file": "image_prompts"}


def _stage_images(p: KestrelPipeline) -> Dict[str, Any]:
    p.require_comfy()
    p.run("engines.image.image_service", ["--go"])
    folder = Path(p.ctx.images_directory)
    pictures = len(list(folder.glob("*.png"))) if folder.is_dir() else 0
    if not pictures:
        raise StageProcessError("The image service finished but there are no pictures in the run's images folder.")
    return {"pictures": pictures}


def _stage_image_check(p: KestrelPipeline) -> Dict[str, Any]:
    """Advice for the human review, never a blocker: a missing service or a model without vision gives a warning."""
    if os.environ.get("KESTREL_SKIP_IMAGE_CHECK"):
        return {"skipped": "KESTREL_SKIP_IMAGE_CHECK is set"}
    try:
        p.require_ollama()
        p.run("engines.image.vision_check", ["--write"])
    except PipelineError as exc:
        print(f"[Pipeline] the picture check did not run: {exc}")
        return {"warnings": [f"the picture check did not run: {exc}"]}
    data = p.ctx.read_stage_output("image_check") or {}
    return {"stage_file": "image_check", "checked": data.get("checked"), "flagged": len(data.get("flagged", []))}


def _stage_scenes(p: KestrelPipeline) -> Dict[str, Any]:
    p.run("engines.video.scene_compiler")
    if not (Path(p.ctx.run_directory) / "scenes" / "scene_index.json").is_file():
        raise StageProcessError("The scene compiler did not write scenes/scene_index.json.")
    if p.forget_approvals():
        print("[Pipeline] the scenes were rebuilt, so every beat has to be reviewed again")
    return {"scenes": str(Path(p.ctx.run_directory) / "scenes")}


def _stage_frame_supervisor(p: KestrelPipeline) -> Dict[str, Any]:
    p.require_ollama()
    p.run("agents.frame_supervisor")
    return {"done": True}


def _stage_motion_director(p: KestrelPipeline) -> Dict[str, Any]:
    style = p.style()
    if "motion_director" not in style.get("agents", []):
        print(f"[Pipeline] the style {style['style_id']!r} does not use the Motion Director: skipped")
        return {"skipped": f"style {style['style_id']}"}
    p.require_ollama()
    p.run("agents.motion_director")
    return {"style": style["style_id"]}


def _stage_beat_review(p: KestrelPipeline) -> Dict[str, Any]:
    from engines.video import review
    run_dir = p.ctx.run_directory
    status = review.status(run_dir)
    if review.all_approved(run_dir):
        return {"beats": len(status)}
    check = p.ctx.read_stage_output("image_check") or {}
    flagged = [f"{r['media_id']} ({r.get('beat_id', '')}): {' '.join(r['flags'])}. {(r.get('problems') or r.get('what_it_shows') or '').strip()}"
               for r in check.get("flagged", [])]
    raise GatePause("beat_review", {
        "beats": [f"{s['beat_id']}: {s['status']}" for s in status], "next": review.next_pending(run_dir), "flagged_pictures": flagged,
        "answer_with": ["python -m app.run --latest --revise-image <image> <what should change>",
                        "python -m app.run --latest --gate beat approve-all", "python -m engines.video.review --from-run <context> approve <beat>",
                        "or the review page, once it exists"]})


def _stage_master(p: KestrelPipeline) -> Dict[str, Any]:
    lines = p.run("engines.video.master", ["--require-approved"])
    video = next((l.split("done:", 1)[1].strip() for l in reversed(lines) if "[Master] done:" in l), None)
    if not video:
        raise StageProcessError("The master render did not report a finished file.")
    return {"video": video}


HANDLERS: Dict[str, Callable[[KestrelPipeline], Dict[str, Any]]] = {
    "visual_director": _stage_visual_director, "reviewer": _stage_reviewer, "script_gate": _stage_script_gate,
    "voice_director": _stage_voice_director, "voice": _stage_voice, "image_prompter": _stage_image_prompter, "images": _stage_images,
    "image_check": _stage_image_check, "scenes": _stage_scenes, "frame_supervisor": _stage_frame_supervisor, "motion_director": _stage_motion_director,
    "beat_review": _stage_beat_review, "master": _stage_master}
