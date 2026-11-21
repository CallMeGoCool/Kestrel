\# Kestrel Shorts: state of the system (handoff)



A local pipeline that turns one prompt into a faceless vertical explainer video (1080x1920, 9:16, up to 180 s),

Vox-style. Everything runs on one Windows laptop (Lenovo LOQ, Ryzen 5 7235HS, 24 GB RAM, RTX 3050 6 GB). Kestrel Studio

(long horizontal videos) is a later copy of this project.



\## How we work

\- Design first, then code. Changes to existing files are given as "Find ... / Replace ..." edits; new or long files are

&#x20; given as downloads. Commands are PowerShell, run from `C:\\AI\_Studio\\Projects\\Tools\\shorts` with the venv active.

\- A test run is used for everything: `$old = "runtime\\runs\\20261024\_explain-the-main-parts-of-the-hu\_7b13fc\\shared\_context.json"`

&#x20; (topic: the parts of the human eye, 4 beats, about 38 s). It is an anatomy topic on a history channel, a known mismatch.

\- Important files are backed up on GitHub; commit after each working step.



\## Machine and paths

\- Project: `C:\\AI\_Studio\\Projects\\Tools\\shorts` (venv: `C:\\AI\_Studio\\Projects\\Tools\\venv`, Python 3.11).

\- Remotion: `C:\\AI\_Studio\\Projects\\Remotion` (Remotion 4.0.536, React 19, Node 24). Components in `src\\kestrel\\`,

&#x20; per-run assets copied to `public\\runs\\<run>\\`, fonts in `public\\fonts\\static` (Inter), audio library in `public\\audio\\{music,sfx,ambience}`,

&#x20; overlay/line/texture/particle/transition folders in `public\\kestrel\\`.

\- Models: `C:\\AI\_Studio\\Models` (F5-TTS with its Hugging Face cache and `ref\_voices`, Kokoro, Whisper). ComfyUI:

&#x20; `D:\\AI Tools\\ComfyUI\_windows\_portable` (its embedded Python 3.13 has torch and F5-TTS; F5 runs there through a worker process).

&#x20; Shared FFmpeg DLLs for TorchCodec: `D:\\AI Tools\\FFmpeg\_Shared\\bin`.

\- LLM: Ollama `qwen3:8b` (about 10-14 tokens/s, text only). Per-stage options in `core\\config.py` -> `LLM\_STAGES`.

\- Search service: `C:\\AI\_Studio\\Projects\\ResearchAssistant\\search\_service.py` (port 8000).



\## The pipeline (stage -> file -> what it makes)

| Stage | File | Result (stage name in the run) |

|---|---|---|

| Understand the request | `app\\orchestrator.py` | interpretation (duration, style, audience, content\_rating) |

| Research | `agents\\researcher.py` | findings, claims, hook candidates |

| Plan the story | `agents\\architect.py` | beats, factual caveats |

| Script | `agents\\script\_refiner.py`, `agents\\story\_director.py` | script (`story\_director`): beats, lines, speakers |

| Review | `agents\\reviewer.py` | draft/final verdict; uses `engines\\visual\\visual\_rules.py` and `engines\\audio\\audio\_rules.py` |

| Visuals | `agents\\visual\_director.py` | `visual\_plan`: shots, pictures, text, elements, avatar, motion, transitions |

| Image prompts | `agents\\image\_prompter.py` | `image\_prompts` |

| Pictures | `engines\\image\\image\_service.py` (+ `comfyui\_api.py`, `realism\_lab.py`) | `runs\\<run>\\images\\` (cut-outs as `\_cutout.png`) |

| Sound plan | `agents\\voice\_director.py` | `voice\_plan`: per sentence pace/tone/pause/emphasis, music, ambience, effects, dynamics |

| Voice | `engines\\voice\\voice\_engine.py` (+ `f5\_worker.py`, `alignment.py`) | `voice\_timing`, `audio\\voice.wav`, `audio\\beats\\beat\_N.wav`, per-sentence cache |

| Picture facts | `engines\\visual\\asset\_analyzer.py` | focus, tone, quiet zones, colours (cached) |

| Scenes | `engines\\video\\scene\_compiler.py` | `scenes\\scene\_beat\_N.json` + wireframe `preview\_beat\_N.png` |

| Judgement | `agents\\frame\_supervisor.py` | `scenes\\overrides\_beat\_N.json` (human edits: `overrides\_beat\_N.human.json`, always win) |

| Render | Remotion composition `KestrelBeat` | `out\\beat\_N.mp4` |

| Checks | `engines\\video\\renderer\_check.py` | which names the renderer does not draw; `--write-ts` writes TypeScript types |



Shared helpers: `core\\geometry.py` (Rect), `engines\\visual\\layout\_spec.py` (safe area, slots, text fitting, subtitle strip),

`engines\\visual\\asset\_geometry.py` (avatar pose geometry), `creative\\catalogs\\\*` (visual, audio, asset vocabularies),

`core\\registry\\` (channels, themes, worlds, characters, voices, avatars as JSON).



\## Commands on the test run

```

python -m agents.visual\_director --from-run $old          # visual plan

python -m agents.image\_prompter --from-run $old           # prompts (rewrites stale ones)

python -m engines.image.image\_service --from-run $old --go    # ComfyUI must be running

python -m agents.voice\_director --from-run $old

python -m engines.voice.voice\_engine --from-run $old --go     # --set "beat\_1a.1 speed=0.9 seed=5" for one sentence

python -m engines.video.scene\_compiler --from-run $old        # --no-supervisor to ignore the supervisor

python -m agents.frame\_supervisor --from-run $old             # --dry, --no-llm, --beat beat\_1

cd C:\\AI\_Studio\\Projects\\Remotion

npx remotion render src/index.ts KestrelBeat out\\beat\_1.mp4 --props="<...>\\scenes\\scene\_beat\_1.json" --scale=0.5

```



\## Decisions that are settled

\- Production styles: `motion\_graphics` (main), `narrative\_story`, `code\_animation` (separate proof of concept: LLM writes a JSON spec,

&#x20; deterministic renderer draws it). The LLM never writes React or coordinates; it chooses names from catalogs and the code does the rest.

\- Subtitles overlay the video in the lowest strip of the safe area (y 1210-1400); safe area is 200 px top / 520 px bottom / 140 px sides.

&#x20; Pictures bleed to the full screen; wide pictures sit over a blurred copy; element-only and cut-out shots get a blurred picture of the beat behind them.

\- Image recipe: guidance 4.5 for objects/places/illustrations, 6.5 when people are named (chosen from the realism lab); safety negatives for

&#x20; every video that is not explicitly 18+. Adult LoRAs exist but are gated in code; deciding whether to keep them is deferred to the end.

\- Biology/anatomy is a weak spot of the photo model: use diagrams, 3D-illustration style, or (later) real public-domain images.

\- Voice: F5-TTS is the voice (reference clips, ref\_text required), Kokoro only a fallback; tone needs reference clips per tone (`styles`

&#x20; in a voice profile), otherwise recorded as a voice wish. Sentence cache is kept until the final stitch and is the hub for per-sentence tweaks.

\- Human review happens at two points: after the script, and per rendered beat (approve, or change something). All changes become overrides.

\- Avatars are to be rare: set `avatar\_presence` in the channel JSON to `cameo` or `none`, then rerun the Visual Director.



\## Known issues and small tweaks

\- The Visual Director repeats the same flow element in several shots and still uses photos for anatomy (only warned).

\- Cues the director guesses (for example "a camera lens") are sometimes not in the narration; the supervisor can pick a start clause.

\- Reviewer proof-read flags analogy sentences as unsupported (suggestions only).

\- Element components drawn so far: flow, list (others fall back to plain cards). Overlays drawn: grain, vignette. Transitions: cut, fade, slide, wipe.

\- Reference clips end with clipped last words; consider clean-ending clips or a per-voice tail.

\- `kestrel\_remotion` folder inside the Remotion project is empty and can be deleted.



\## What is left (rough order)

1\. Runner/controller: prompt to final video in one command, resume/reset per stage, story-visual-reviewer loop, pause points, interrupted runs.

2\. Remaining element components in Remotion (table, chart, stat, timeline, comparison, labels, counter, ranking, gauge, quote, headline, definition,

&#x20;  callout, lower\_third, equation), kinetic subtitle polish, more transitions and overlays; asset library content (music, effects, textures).

3\. Master stitch: all beats with real transitions and the full audio mix (music ducking, effects), final render.

4\. Local web page (chat box, script panel, per-beat review, image gate, voice tuning) writing the overrides files.

5\. History-topic end-to-end test; real-image sourcing for history and anatomy; realism work (grain, grade).

6\. Reviewer for the audio plan, Story Director cleanup (pace/pause now owned by the Voice Director), orchestrator/researcher polish.

7\. code\_animation proof of concept; Kestrel Studio.

