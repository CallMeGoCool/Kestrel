# Kestrel Shorts: handoff for a fresh chat

Paste or upload this first. Then the user will share the project tree and files. **The files the user shares are the source of truth.** The previous chat's workspace copies are not visible to you.

\---

## 0\. Instructions for the assistant in the new chat

**How the user likes to work**

* Discuss design first; write files only after the user agrees. Ask questions before big builds.
* Big changes: give a complete file. Small edits: give "find this, replace with that" snippets (fewer tokens).
* Be honest about what is verified and what is not. Search the web when unsure about facts that can change (versions, licences, limits).
* The user runs everything in PowerShell, from the project root, with `python -m ...` (never a bare script path).
* The user is not a programmer by trade and runs one-off tests per file. Give exact commands, say what output to expect, and ask for pasted output.

**Lessons learned (important)**

1. In the previous chat, files in the assistant's workspace differed from its memory three times. Always read the user's real file before giving a patch. Use exact "find" strings copied from it.
2. Every agent was tested only with a MOCKED LLM and mocked search. Real-Ollama verification is still pending for the newest files (section 5, status column).
3. Placeholders such as `<path>` in commands get pasted literally. Give real paths, or say plainly "replace this".
4. The mock tests lived in `/tmp` and were not delivered. Offer to deliver them as a `tests/` folder if the user wants.
5. Never write fallback "template" output when the LLM fails. Retry, then fail loudly with a clear message.

\---

## 1\. The project in one paragraph

Kestrel is a local, AI-assisted pipeline that turns a prompt into a YouTube video. The user is focusing on **Kestrel Shorts** (vertical 1080x1920, up to 180 s). **Kestrel Studio** (long, horizontal) will be a later clone of the finished Shorts project; do not mix the two. Output is a faceless, "Vox-style" explainer: researched facts, a scripted conversation between registered 2D/2.5D cartoon characters (no lip-sync, no 3D), ComfyUI-generated images, text, subtitles, motion and effects, assembled by **Remotion**. Several channels (history, science, mystery...) share one pipeline; each channel has worlds (sub-genres) and characters.

**Core principle:** LLM agents only produce text/JSON choices. Deterministic code owns every number (sizes, positions, speeds, durations, ComfyUI parameters). Agents pick *names* from catalogs; engines give names meaning.

\---

## 2\. Hardware, tools, paths

* Laptop: Lenovo LOQ, Ryzen 5 7235HS (4C/8T), 24 GB RAM, **RTX 3050 6 GB**, Windows, India (IST). Output tokens are the cost: about 11-17 tok/s with qwen3:8b.
* Ollama (`qwen3:8b`), ComfyUI (SDXL-class checkpoints), Open WebUI (integration later via a Pipe function plus a small FastAPI wrapper), F5-TTS (character voices) and Kokoro (fallback), faster-whisper (planned, CPU), Remotion (installed, not yet used).
* Ollama env vars set: `OLLAMA\_FLASH\_ATTENTION=1`, `OLLAMA\_KV\_CACHE\_TYPE=q8\_0` (GPU share rose from 70% to 75%; the model still partly runs on CPU). The GPU is shared, so work is **phased**: LLM phase, then unload Ollama (`llm.unload\_model()`), then ComfyUI (call `POST /free` afterwards), then voice, then render.
* Python venvs: shorts code uses `C:\\AI\_Studio\\Projects\\Tools\\venv`. The search service uses `C:\\AI\_Studio\\Venvs\\openwebui311-env\\Scripts\\python.exe`.
* Paths: project `C:\\AI\_Studio\\Projects\\Tools\\shorts`; models `C:\\AI\_Studio\\Models` (`F5-TTS\\ref\_voices`, `Kokoro`); outputs `C:\\AI\_Studio\\Outputs\\Shorts\\...`; run folders `shorts\\runtime\\runs\\<date>\_<topic-slug>\_<id>\\`; Remotion `C:\\AI\_Studio\\Projects\\Remotion` (default `create-video` project: `src\\Root.tsx` renders `<MyComposition />`, and `MyComponent` returns `null`). The earlier "benchmark 1.8 s" was a blank 60-frame 1280x720 composition, so it says nothing about real speed.
* Search service: `C:\\AI\_Studio\\Projects\\ResearchAssistant\\search\_service.py` (FastAPI, port 8000, shared with Studio/Open WebUI, holds the API keys). It returns `link`, `title`, `snippet` per result (no content field, **no publication dates**). `core/search.py` auto-starts it.

\---

## 3\. Architecture

Three lookup layers (the user's design):

* **Registry** (`core/registry/\*.json`): what exists. One file per thing, referencing others by ID.
* **Catalog** (`creative/catalogs/\*.py`): what an agent may choose from (names plus hints).
* **Shared context** (`RunContext`): what was decided in this run. Holds decisions and short summaries. Big outputs are saved as files in the run folder (`stages/<stage>.json`, `images/`, `audio/`, `clips/`). When a video is finished, `cleanup()` deletes everything except `report\_catchy.md` and `report\_summary.md`.

Registry hierarchy: Channel -> worlds\[] and available\_character\_ids\[]. Character -> voice\_profile\_id, avatar\_id. Avatar -> canonical image (identity only) plus an explicit `poses` list (scenes use poses; the default pose is the canonical image's twin). Voice -> F5-TTS reference clip (path relative to `F5\_TTS\_MODEL\_DIR`) plus `ref\_text`. The loader gives **menu views** (id, name, description) so each agent sees only a small slice.

Target pipeline:

`prompt -> orchestrator -> researcher -> architect -> script\_refiner (sketch + world choice) -> story\_director -> visual\_director -> reviewer (draft) <-> directors negotiate (max 2 rounds, MAX\_NEGOTIATION\_ROUNDS) -> reviewer (final) -> image-job builder + ComfyUI -> voice + alignment -> frame\_supervisor -> Remotion (per-scene previews, user approval) -> final render -> reports`

\---

## 4\. Rules and behaviours already implemented

**Duration (dynamic, 8-180 s):** `MIN\_VIDEO\_SECONDS=8`, `MAX\_VIDEO\_SECONDS=180`, `WORDS\_PER\_SECOND=2.4` (placeholder; recalibrate from real TTS), `WORD\_BUDGET\_TOLERANCE=0.15`. Priority: the user's requested length (read by regex in the orchestrator) wins; otherwise the Architect decides; the Story Director owns the final length (estimate = words/2.4 plus pause estimates); real TTS audio is the final truth. Architect: `seconds = 8 + points x {name 4.5, brief 13, detailed 22}`; the model chooses depth and structure, code computes seconds. Beats have **no fixed times**.

**Orchestrator extracts (in code, not by the 8B model):** requested length, freshness window (24h/7d/30d), audience override (kids/teens/beginners/experts), "faceless/no avatars" (avatar dial = none), visual style override (cartoon/realistic/documentary/infographic). The model picks the channel from an enum of registered channels, plus topic, angle, length style (none/brief/detailed), and a clarification question if truly unclear.

**Researcher:** staged "learning" (explore, plan from evidence, deep search, synthesize, optional follow-up). Max 6 queries. Claims cite evidence NUMBERS that code maps to real URLs (no invented sources; no source = "insufficient"). Evidence shown round-robin under a size cap. No evidence => `ResearchError` (never writes from memory). Raw searches are cached in the run folder. Newest additions (mock-tested only): `hook\_candidates` (surprising facts with sources; unsourced ones dropped) and `essentials` (the 4-8 main points an explainer must cover). The Researcher does NOT see the channel (channel theme previously hijacked the topic).

**Architect:** blueprint only (no narration): approach, hook (style from catalog, built on a hook candidate if one fits), beats (each with a `link`: opens/therefore/but/raises\_question/callback/example/and\_then), glossary (hard terms with plain words and an analogy to say first), assumed\_knowledge (not to be explained), conclusion beat (need not be last), depth, caveats (weak claims added automatically), up to 2 research requests (not yet looped back). `\_limits()` caps beats/key points by length style (brief is about 4 beats x 1-2 points).

**Script Refiner:** the "sketch": neutral, plain narration, one section per beat (`beat\_1a`...), within the word budget; also **chooses the world** from the channel's world menu (skips the LLM when there is one world). Code flags numbers not in the research (`unsupported\_numbers`). Length hard limits 45%-170% of budget; otherwise marked `length\_status` ok/short/long.

**Story Director (full rewrite, mock-tested):** writes a per-video **cast plan** (1-3 characters, each with an angle on this topic and a contribution; equals and experts; questions are for the viewer or hand-offs, never ignorance; humor from `personality.humor`, max one pun per video; may address the viewer). Per beat: title, role (hook/explanation/question/reaction/emphasis/example/data/conclusion/coda), link, intent, setting (what the beat is ABOUT, pictureable), mood, optional closing\_style for a coda (callback/question\_to\_viewer/reflection/light\_joke/teaser/none, chosen by context). Per line: ONE speaker, text, optional emphasis (exact substring, one per beat), pace (slow/natural/brisk), pause\_after (none/short/medium/long). Plain-language rules (analogy first, term only if needed again; do not explain famous people/basic ideas). Revision returns only the changed beats plus `feedback\_decisions` (accepted/partially\_accepted/rejected/unresolved). Word bounds 75-130% of budget when the user set a length, otherwise 50-150%.

**Visual Director (new, mock-tested):** one small LLM call per beat. Per shot: intent, focus (image/text/avatar/balanced), cue (phrase from the narration where the shot starts; checked by code), layout (single/inset/stack\_2/stack\_3/grid\_4/grid\_6/scatter/text\_only), media\[] (each: generate | reuse | variation (image-to-image with change small/medium/large), brief of 8-25 words, framing, motion), avatar (character, pose, anchor, size, motion) or none, subtitle\_style (regular/kinetic), text\[] (attention <= 8 words, explanatory <= 14 words, never subtitles), transition\_in, overlays. Zoom chains (body -> face -> eye) = consecutive shots with `zoom\_through`. Code repairs invalid choices (layout vs image count, poses, anchors, cues) and enforces the avatar dial and the image budget (`MAX\_GENERATED\_IMAGES=100`, `MAX\_SHOTS\_PER\_BEAT=8`, `MIN\_WORDS\_PER\_SHOT=6`). A reused image gets its own media\_id with `ref` to the earlier one (resolve chains to the original when building jobs). `script\_request` lets it ask the Story Director for changes. Revision redoes only the beats named in feedback, plus any later beat that referenced an image that changed. No ComfyUI prompts are written yet, only briefs.

**Avatar dial** (channel field `avatar\_presence`, default cameo, overridable by prompt): none = no avatars; cameo = only high-fit beats, at most 40% of beats, no runs over 2; frequent; constant. `beat\_role\_catalog` gives each role an `avatar\_fit`.

**Reviewer (rewritten, mock-tested):** the guard before anything expensive. Draft stage verdicts: cleared / cleared\_with\_suggestions / grave\_error. Final stage: cleared / grave\_error only (suggestions become notes). Code checks: missing beats, duplicate IDs, unregistered speakers, length bands (user-set: suggestion outside 85-115%, grave outside 70-130%; else 75-125% / 50-150%), numbers missing from the research (>=3 grave), exactly one conclusion and only a coda after it, weak links ("and\_then" > 40%), cast balance (a character under 25% of lines, or one asking every question), reading grade above the channel's target by more than 2 (suggestion only), repeated lines, hook/ending similarity. One LLM proof-read: does the script cover the request, which specific factual claims are unsupported/contradicted/overstated (>=4 unsupported = grave), continuity notes, jargon. Visual plan checks: every beat has a shot, layout vs image count, reuse refers only to earlier images, valid poses, image limit, narration cues exist, on-screen text numbers vs research, avatar dial limits, layout variety. `report.feedback\_for("story\_director" | "visual\_director")` produces input in the shape the directors accept as `revision\_feedback`.

\---

## 5\. Files: what they do, and status

Status key: **VERIFIED** = run on the user's machine with real Ollama/search. **MOCK** = written and tested with mocks only. **OLD** = the user's older file, not yet updated.

### core/

|File|Purpose|Status|
|-|-|-|
|`config.py`|Paths, services, `LLM\_STAGES` (per-agent num\_ctx/num\_predict/temperature), duration and visual limits, `now\_stamp()`, `LOCATION="Chennai, India"`, `ensure\_directories()` (nothing touches disk on import)|VERIFIED (visual limits MOCK)|
|`run\_context.py`|RunContext (schema "2.0"): atomic save, tolerant load, `select\_channel/select\_world/set\_duration`, `write\_stage\_output/read\_stage\_output`, `time\_line`, `plain\_summary/write\_reports/cleanup`|VERIFIED|
|`llm.py`|The only Ollama client: streaming with idle timeout, JSON-schema `format`, `generate\_json(stage, prompt, schema=, validate=, retries=)` with error-fed retries, token logging, `unload\_model()`, `loaded\_models()`|VERIFIED|
|`search.py`|Client for the search service (auto-starts it with the openwebui env), cache per run, `format\_evidence`|VERIFIED|
|`registry\_loader.py`|Menus, typed loaders, `resolve\_channel`, `validate\_all()` (`python -m core.registry\_loader`)|VERIFIED (0 errors, 2 warnings for empty `ref\_text`)|
|`models/` `\_serde.py` (strict recursive `from\_dict`), `channel`, `world`, `character`, `avatar`, `voice\_profile`, `research\_result`, `story\_plan`, `script`|Typed contracts; many compatibility accessors for older callers|mixed (older VERIFIED, newest fields MOCK)|
|registry JSON|channel `history`; world `ancient\_history`; characters `old\_man`, `old\_woman` (relationships to each other); avatars with explicit poses (`old\_man\_default`, `old\_man\_book`, `old\_woman\_default`); voices (F5, `ref\_voices/V06\_Husky\_Male.wav`, `ref\_voices/V03\_Professional\_Female.wav`)|VERIFIED|

### agents/

|File|Status|
|-|-|
|`\_common.py` (`read\_brief`: topic, angle, freshness, length wishes, audience, reading grade, avatar level, visual style, time line, channel line)|MOCK (partly VERIFIED)|
|`researcher.py`|VERIFIED (older); hook\_candidates/essentials MOCK|
|`architect.py`|VERIFIED (older); glossary/links/hook/conclusion MOCK|
|`script\_refiner.py`|VERIFIED (older); audience rules MOCK|
|`story\_director.py`|older version VERIFIED; **new rewrite MOCK**|
|`visual\_director.py`|**MOCK only**|
|`reviewer.py`|older VERIFIED; **new version MOCK**|
|`frame\_supervisor.py`|empty file; not written|

### app/

`orchestrator.py` (about 300 lines, one LLM call, `run\_orchestrator(context)` plus `apply\_to\_context`): VERIFIED (override extractors MOCK). `workflow\_controller.py`, `workflow\_runner.py`: **OLD, not updated** (see section 8).

### creative/catalogs/

New: `beat\_role\_catalog`, `narrative\_catalog` (hook styles, beat links, closing styles, audience levels), `visual\_catalog` (layouts, image/avatar/text motions, transitions, overlays, text kinds, 15 anchors, avatar sizes, media sources, change levels, focus, framings), `voice\_catalog` (trimmed to `pace` and `pause\_after`: F5/Kokoro cannot do emotion). Still used from the user's older set: `visual\_style\_catalog` (ids: cinematic\_realism, documentary, historical\_reconstruction, stylized\_illustration, mythological\_fantasy, scientific\_visualization, graphic\_conceptual...). Now unused/legacy: `text\_presentation\_catalog`, `visual\_effect\_catalog`, `visual\_content\_catalog`, `emphasis\_catalog`. `shot\_type\_catalog` is not imported (the director uses `visual\_catalog.FRAMINGS`).

### Engines and other old files (Phase B, not updated)

* `engines/comfyui\_api.py`: text-to-image only; ignores seed/steps/checkpoint from a plan; defaults to 1024x576; its default LoRA registry includes adult-content LoRAs (**remove before any kids channel**); returns "" on failure; no `/free`; `import config` loads an OLD shared config (names differ), so settings silently fall back to defaults. Good part: asks ComfyUI which LoRAs are installed and skips missing ones.
* `engines/pan\_zoom\_engine.py` (OpenCV, 8 motion types; multi-shot path holds all frames in RAM), `video\_stitcher.py` (NVENC with CPU fallback, concat, ASS burn-in; fine), `voice\_engine.py` (Kokoro only; expects `\[speed:]`/`\[pause:]` tags that no agent produces now; needs a full rewrite for F5-TTS), `whisper\_sub.py` (**not real Whisper**: subtitle timing is proportional by character count; ASS canvas is 1024x576).
* `composition/` (`layout\_engine.py` Rect plus 15 anchors plus avatar geometry, `composition\_rules.py`, `composition\_engine.py`, `visual\_modes.py`, `composition\_policy.py`), `text/typography\_engine.py`, `rendering/scene\_renderer.py`: several use flat imports (`from typography\_engine import ...`), `typography\_engine` has mixed indentation in `place\_at\_anchor` and duplicate Rect/anchors, uses Windows-only fonts, and the renderer draws only placeholders for images. **Keep the layout/measurement logic**: the Frame Supervisor will use it to measure; only the drawing moves to Remotion.
* `assets/asset\_geometry.py`, `asset\_analyzer.py`: NOT yet seen by the assistant; needed for the supervisor. `asset\_manager.py`, `avatar\_pose\_system.py`: redundant (registry replaced them).
* Legacy/ignore: `agents/legacy`, `tests/`, `diagnostics/`, old runs in `runtime/`. The user backs up replaced files into `legacy` subfolders.

\---

## 6\. Data contracts (what each stage saves in `stages/`)

* `researcher.json`: ResearchResult: summary, findings\[], claims\[{claim, source\_urls, strength}], hook\_candidates\[{fact, source\_urls, why}], essentials\[], uncertainties\[], sources\[], status (completed/completed\_with\_warnings), warnings, queries\_executed, researched\_at, location, freshness\_window. Plus `researcher\_trace.json`.
* `architect.json`: StoryPlan: title, premise, hook, hook\_style, hook\_fact, narrative\_goal, ending, narrative\_approach, beats\[{beat\_id, summary, purpose, key\_points, link}], conclusion\_beat\_id, glossary\[], assumed\_knowledge\[], duration{target\_seconds, depth, reason}, factual\_caveats\[], research\_requests\[].
* `script\_refiner.json` / `story\_director.json`: Script: title, target\_seconds, metadata (world\_id, word\_budget, word\_count, length\_status, unsupported\_numbers; Story Director adds cast\_plan, speakers, estimated\_seconds, feedback\_decisions), sections\[{section\_id (`beat\_2a`), beat\_id, beat\_title, beat\_role, speaker\_character\_id, text, emphasis, voice\_direction{pace, pause\_after}, narrative\_purpose (the beat's intent), setting\_context, atmosphere (mood), continuity\_from\_previous (the link), metadata{closing\_style}}]. `Script.beats` is a computed grouping by beat\_id (no timing).
* `visual\_plan.json`: {version, phase, style, avatar\_level, shots\[{shot\_id `beat\_2\_s1`, beat\_id, cue, intent, focus, layout, media\[{media\_id `m7`, shot\_id, beat\_id, source, ref, change, brief, framing, motion}], avatar{character\_id, pose\_id, anchor, size, motion}|null, subtitle\_style, text\[{kind, content, anchor, motion}], transition\_in, overlays\[]}], script\_requests\[], metadata}.
* `review\_draft.json` / `review\_final.json`: {stage, verdict, issues\[{id, severity grave|suggestion|note, check, problem, beat\_id, suggestion, target, source}], summary, metadata}.
* RunContext sections: `interpretation` (topic, angle, length\_style, freshness\_window, avatar\_presence, audience\_override, visual\_style\_override, original\_prompt), `channel\_selection` (channel\_id, world\_id, rationale), `research\_brief`, `duration` (target\_seconds, word\_budget, source user/architect/story\_director, reason), `clarification` {required, question}, `time\_context`.

\---

## 7\. Test commands (project root)

```
python -m core.registry\_loader
python -m core.llm
python -m core.search
python -m app.orchestrator "Explain how Roman roads were built in 30 seconds"
python -m agents.script\_refiner "Explain the main parts of the human eye, briefly"   # runs orchestrator, researcher, architect, refiner; prints "Saved run: ..."
python -m agents.story\_director --from-run "<run folder>\\shared\_context.json"
python -m agents.visual\_director --from-run "<run folder>\\shared\_context.json"
python -m agents.reviewer --from-run "<run folder>\\shared\_context.json"      # --final, --no-llm
```

Registry lines the user must add to their own JSON (they were NOT overwritten):

* `channels/history.json`: `"audience"`, `"reading\_grade": 8`, `"avatar\_presence": "cameo"` (the user's copy may already say "constant"), `"default\_visual\_style": "<a visual\_style\_catalog id>"`.
* Characters: inside `personality`, `"humor": "..."` (old\_man: gentle, rare, no puns; old\_woman: dry one-liners, light wordplay).

Old saved runs are unusable (schema 2.0; the `payoff` role was removed). Re-run the chain for a fresh run.

\---

## 8\. Runner and controller: required changes (not done)

`workflow\_runner.py` / `workflow\_controller.py` are still the old versions. Needed:

1. Add `orchestrator` as the first stage (handler calls `run\_orchestrator(context)`; after each stage call that module's `apply\_to\_context`: orchestrator, architect, script\_refiner, story\_director). Honour `requires\_clarification`.
2. `\_run\_script\_refiner`: just call `run\_script\_refiner(story\_plan, research, context=...)` (it chooses the world itself). The Story Director adapter works as is (it ignores the old `voice\_catalog` kwarg).
3. `\_determine\_stage\_status`: trust `result\["status"]` (the new Researcher reports completed / completed\_with\_warnings).
4. Add stages: visual\_director, reviewer (draft), negotiation loop (at most `MAX\_NEGOTIATION\_ROUNDS`=2: reviewer/visual `script\_requests` go to the Story Director as `revision\_feedback`, reviewer feedback to the Visual Director via `feedback\_for`), reviewer (final), then the engine stages.
5. Controller gaps found earlier: `recover\_interrupted\_stage` leaves a state `resume\_after\_failure` rejects; no way to re-run a completed stage (needs `reset\_from(stage)`); a clarification re-run is ignored; no stage-order check; large stage results sit inside `shared\_context.json` (use `ctx.write\_stage\_output` and keep summaries).
6. The Researcher's `research\_requests` from the Architect are recorded but never looped back (cap one extra round).
7. Open WebUI: a Pipe function calling a small FastAPI wrapper around the runner; clarification questions go back to the chat.

\---

## 9\. Known issues

* Real-Ollama behaviour of the newest prompts (cast plan, links, glossary, essentials, hook candidates, per-beat visual planning) is unverified; an 8B model follows style rules unevenly. Expect tuning.
* Earlier real run: the Researcher drifted to history/trivia for "parts of the eye" and the sketch covered only 2 parts; the essentials checklist is the fix, still to verify.
* The 8B model usually undershoots word budgets (a retry costs about a minute); the bounds were loosened.
* The Reviewer's proof-read once counted rhetorical lines as unsupported claims (threshold raised to 4; instructions tightened). Jargon detection is LLM-based and may false-alarm.
* The search service gives no publication dates, so "freshness" cannot be verified (possible later change: expose Tavily's published\_date).
* "Never show the cast in generated images" is a prompt rule only; nothing checks it.
* PowerShell shows curly quotes as garbage when printing JSON; Python handles them correctly.
* Remotion facts (from its docs, verify if relevant): free for individuals and companies of up to three people; renders by running a React app in headless Chromium frame by frame, then FFmpeg; default concurrency is half the CPU threads (`remotion benchmark` exists); heavy GPU-style CSS (blur, shadows) slows renders; Studio's drag-to-edit writes back to code only for values written inline in a component (not for JSON-generated scenes, which are edited through override files and previews); `TransitionSeries` supports built-in and custom transitions.

\---

## 10\. Decisions already made (do not re-ask)

* Shorts only now; Studio is a later clone. English only for now. No source credits on screen for now. Closings are dynamic (context-based), not fixed. Characters are interchangeable per video (1-3), no hierarchy, no stored specialities (the cast plan is generated per video). Humor lives in the character's personality. An audience override in the prompt wins over the channel default. Visual style default lives in the channel JSON; the prompt overrides it. No hardcoded ComfyUI checkpoint/LoRA values in code (they will come from channel/style data).
* Four text kinds: regular subtitles, kinetic subtitles, attention text, explanatory text. Subtitles follow the narration; the director only picks their style.
* Shots per beat are dynamic. Images per video up to 100; use reuse and image-to-image for similar scenes.
* Generated images show places, objects and diagrams, not the cast (avatars are separate 2D PNG poses).
* The Reviewer has 3 draft states and 2 final states. Engines run only after a final `cleared`.

\---

## 11\. Upcoming work, in order, with the agreed design

1. **Verify the new agents on the real machine** (story\_director, visual\_director, reviewer; the essentials fix). Add the registry lines in section 7. Paste outputs for review.
2. **Image-job builder (deterministic, no LLM) plus `comfyui\_api.py` update.** Input: the visual plan plus channel/style data. For each `generate`/`variation` media: positive prompt (brief + style wording + framing), negative prompt (channel/style data; always "no text, no watermark", discourage close-up faces), size from the layout slot's shape, derived seed, and for image-to-image the source file and a denoise level from `change` (small/medium/large; values to tune). Resolve reuse chains to the original image; skip pure reuse; per-image resume (skip files that exist); filename with a 2-3 word label. `comfyui\_api.py` accepts a job, raises on failure, calls `POST /free`, drops the adult LoRAs; unload Ollama first (`llm.unload\_model()`).
3. **Voice engine:** one interface for F5-TTS (reference clip plus `ref\_text`) with Kokoro as fallback; per-line audio and durations; `pace` -> speed, `pause\_after` -> inserted silence; faster-whisper (CPU, word timestamps) on the audio; map each shot's `cue` phrase to a time.
4. **One-scene Remotion test project** in `C:\\AI\_Studio\\Projects\\Remotion` (untested by the assistant, since it cannot run Node): image with slow zoom, avatar PNG with wobble, kinetic text, grain overlay, driven by a props JSON. This defines the scene-data format and gives real render timings at 1080x1920 (60 s = 1,800 frames).
5. **Frame Supervisor (LLM agent in `agents/`)**, the "final human editor". Runs after final Reviewer clearance, ComfyUI and audio. Contract:

   * It measures with code (asset\_geometry/analyzer, the Python layout engine, typography measuring): visible content of each PNG, text size in pixels, overlaps, element count, free space, the Shorts safe area.
   * It fine-tunes using NAMED adjustments applied by code in fixed steps and re-measured, at most 2 rounds (enlarge text one step, shrink an image, crop to the focal area, nudge along the element's own zone, reorder layers, add spacing). It never changes an anchor, layout, content or transition; elements never leave their region. The user explicitly said: image A top-left plus avatar top-left must not become bottom-left/bottom-right.
   * It adds finishing the director need not specify: a baked grade per visual style (desaturate toward natural, softer contrast, slight softness, subtle noise, done once per image in Python) plus Remotion overlays (grain, tear PNGs, textures, light leaks). It lists the Remotion options (zoom, pan, wobble...).
   * It may split a crowded shot into sub-shots following the narration timing, copying the first shot's template and only swapping the elements (e.g. 15 movies listed: a sub-shot per few titles), never creating new images.
   * Unresolvable scenes are reported to the user, never silently dropped.
6. **Preview, approval and final render:** each scene renders as a short half-resolution (540x960) clip with its voice for the user to fix and approve one at a time; fixes live in per-scene override files (preview in Remotion Studio, never overwritten by re-runs; an override naming a removed element is dropped and reported). When all scenes are approved, one master composition renders the video from the approved scene data (real transitions, no abrupt joins), then reports and `cleanup()`.
7. Runner/controller update (section 8), Open WebUI pipe, more channels, and the final catchy and plain reports (a small LLM call, stage `publisher`).

**More channels to add (JSON only, no code):** personal (one-off, non-YouTube videos; describe it clearly so the orchestrator can choose it), science, forge, mystery, mythology, survival, genius (tech-leaning), guests (kids/pre-teens, basics such as word pronunciation), dragons. Avatar art for most already exists on disk without registry entries. Each channel needs: one-sentence `description` (say what it is for, and what it is not for when channels overlap), `audience`, `reading\_grade`, `avatar\_presence` (suggested: none for personal; cameo for history/science/mystery; frequent for forge/genius; constant for guests/dragons), `default\_visual\_style`, world\_ids, available\_character\_ids.

\---

## 12\. Open questions for the user

1. Approval of a scene: a command (for example `approve scene\_3`) or a flag in a file? (The assistant leans toward a command.)
2. One grade preset per visual style, with the supervisor tuning only the intensity?
3. Do overlay assets (screen tear, grain, texture PNGs) already exist, or start with procedural grain plus a few PNGs?
4. Is about half resolution (540x960) fine for previews?
5. Please share `assets/asset\_geometry.py` and `assets/asset\_analyzer.py` (not yet seen).

\---

## 13\. First steps in the new chat

1. The user shares the project tree and the key files (at least everything in sections 5 and 6 that exists on disk, plus `assets/asset\_geometry.py` and `asset\_analyzer.py`).
2. Compare them with this document and report any mismatch before changing anything.
3. Ask the user to run `python -m core.registry\_loader`, and then the chain in section 7, and to paste outputs.
4. Then continue with section 11 in order, agreeing the design in chat before writing files.

