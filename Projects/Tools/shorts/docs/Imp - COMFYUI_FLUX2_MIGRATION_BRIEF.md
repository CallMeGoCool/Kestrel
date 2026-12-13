# ComfyUI migration brief: SDXL -> FLUX.2 [klein] 4B (GGUF)

For: whichever chat edits the image code (chat 3 holds the newest versions of the image files and `app/pipeline.py`, so it should do the work; chat 2
wrote the original `comfyui_api.py`, `image_service.py`, `image_prompter.py`, `realism_lab.py` and can answer questions about their design).
Written from the user's description of the new ComfyUI install. Nothing in this brief has been run on the user's machine yet: the first job is to
collect facts with the two small scripts that come with it (`comfy_probe.py`, `flux_smoke.py`), then change the code.

## 0. How to relay this (the order of work)

1. User runs the probe and sends the printed report: `python -m engines.image.comfy_probe` (ComfyUI must be running). It prints the exact node class names, input names and
   drop-down choices of the new nodes (GGUF loaders, `EmptyFlux2LatentImage`, `ReferenceLatent`, the RMBG node, upscaler) and checks that the model files are visible.
2. User exports the working workflows from ComfyUI (menu Workflow -> Export (API)) and saves them in `engines\image\workflows\`:
   `flux2_t2i.json` (text to image), `flux2_edit.json` (with a reference image: variations / "change this picture with a note"),
   `rmbg_cutout.json` (LoadImage -> RMBG with background Alpha -> SaveImage), `upscale.json` (LoadImage -> 4x-UltraSharp -> downscale -> SaveImage).
   Before exporting, give the nodes the Kestrel titles (right-click a node -> Title): the prompt `CLIPTextEncode` = `K_PROMPT`, the sampler = `K_SAMPLER`,
   the empty latent = `K_LATENT`, the reference `LoadImage` = `K_REF_IMAGE`, the output `SaveImage` = `K_SAVE`. (The smoke test also finds them without titles.)
3. User runs the smoke test on each workflow to prove Kestrel can drive it: `python -m engines.image.flux_smoke --workflow engines\image\workflows\flux2_t2i.json --prompt "a brass camera on a wooden desk, soft window light" --size 832x1216 --runs 2` (run 1 includes model loading, run 2 shows the steady speed). Send the printed times.
4. Paste into chat 3 (inside the Kestrel project): this brief, the probe report, the smoke-test times, and the current versions of: `engines/image/comfyui_api.py`, `engines/image/image_service.py`,
   `agents/image_prompter.py`, `agents/image_reviser.py`, `engines/image/realism_lab.py`, the image part of `app/pipeline.py`, and (only the parts about images) `engines/visual/visual_rules.py`.
5. First message for chat 3:
   > Read COMFYUI_FLUX2_MIGRATION_BRIEF.md. The ComfyUI side moved from SDXL to FLUX.2 klein 4B GGUF. Here are the probe report, the exported workflows and the current image files. Do part 4 (the design) in the order given in part 7, give edits as Find/Replace or whole files, and tell me what to test after each step. Do not change anything outside the image side without asking.
6. Afterwards update `KESTREL_SYSTEM_REPORT.md` (parts listed in section 9) and the project notes.

## 1. The new stack (as the user reported it)

| Piece | New | Node / loader | Notes |
|---|---|---|---|
| Diffusion model | `flux-2-klein-4b-Q5_K_M.gguf` (`models/diffusion_models`) | `UnetLoaderGGUF` | step- and guidance-distilled |
| Text encoder | `Qwen3-4B-Q4_K_M.gguf` (`models/text_encoders`) | `CLIPLoaderGGUF`, `type = "flux2"` | understands natural sentences |
| VAE | `flux2-vae.safetensors` | `VAELoader` | 16-channel latent |
| LoRAs | `ExcellentFullNude_F2K4B_1`, `FLUX_NSFW_Fix`, `merged-breasts-3-001` (`models/loras`) | `LoraLoaderModelOnly`, strength 0.65-0.85 | ALL THREE ARE ADULT: see section 5 |
| Upscaler | `4x-UltraSharp.pth` | `UpscaleModelLoader` + `ImageUpscaleWithModel` | optional stage |
| Background removal | RMBG-2.0 via ComfyUI-RMBG | node "Remove Background (RMBG)", `background = "Alpha"` | replaces InspyrenetRembg; confirm the class name with the probe (probably `RMBG`) |
| Latent | `EmptyFlux2LatentImage` | 1024x1024, 832x1216, 1216x832 | sizes must be multiples of 16 |
| Sampler | `KSampler`: steps 4, cfg 1.0, sampler `euler`, scheduler `simple` | | 25-30 steps or a higher cfg ruin the output |
| Prompting | natural English sentences with camera/lighting detail; NEGATIVE PROMPT EMPTY (ignored at cfg 1.0) | | no tag spam |
| Reference images | `LoadImage` -> `VAEEncode` (flux2-vae) -> `ReferenceLatent` into the sampler's `positive` | | replaces IP-Adapter and CLIP Vision |
| VRAM | 6 GB: one heavy model at a time | | Ollama must be unloaded (`keep_alive: 0`) before queueing; upscale/RMBG must be switchable for fast drafts |

What goes away: the SDXL checkpoint `CyberRealisticXLPlay_V9.0_FP16`, the LoRAs `Touch_of_Realism_SDXL_V2` and `add-detail-xl` (SDXL only), the IP-Adapter and CLIP Vision files and the
`comfyui_ipadapter_plus` / `comfyui-inspyrenet-rembg` nodes (unless kept installed).

## 2. What the SDXL-era code does today (so the changes make sense)

- `engines/image/comfyui_api.py`: `ImageJob` (positive, negative, output_path, width, height, seed, checkpoint, loras[(file, strength)], steps, cfg, sampler_name, scheduler,
  source_image, denoise); `build_graph()` builds the SDXL graph in code (CheckpointLoaderSimple, LoraLoader chain, two CLIPTextEncode, EmptyLatentImage or LoadImage+VAEEncode for image-to-image,
  KSampler, VAEDecode, SaveImage); `generate(job)`; `cutout(src, out)` (InspyrenetRembg with `torchscript_jit`); `free()`; `installed()` (checks checkpoint/LoRA/node files); `_upload()`.
- `engines/image/image_service.py`: resource tables CHECKPOINT, LORAS (hint/strength/rating), SAMPLER (25 steps, cfg 6.5, euler_ancestral/normal), DENOISE (small .35 / medium .50 / large .65),
  BUCKETS (SDXL sizes), NEGATIVE_FLOOR + SAFETY_NEGATIVE + `with_floor()`, `_cfg_for()` (4.5 objects / 6.5 people), `CUTOUT_ASPECT`; `adult_allowed()` + `lora_menu()` (code-only adult gate);
  `collect/build_jobs/is_done/run/image_files`; job signature (positive, negative, width, height, seed, denoise, cutout, cfg); timing history `runtime/image_timing.json`; CLI `--from-run --go --only --limit --use-briefs`.
- `agents/image_prompter.py`: one "look" sentence per video + per-chunk prompts: positive "subject, look" tag-style, a NEGATIVE prompt per image, 0-2 LoRAs from the allowed menu, variations written as "same composition" + the change with
  opposite terms in the negative; stores `subject`, `brief`, `concern`, `blocked` per media id in the `image_prompts` stage.
- `agents/image_reviser.py` (written by chat 3, not seen by chat 2): picture revision with a note. `app/pipeline.py` (chat 3): calls image_prompter / image_service in the pipeline.
- `engines/image/realism_lab.py`: six SDXL recipes (sampler / cfg / LoRA / photo words) on one seed, contact sheet.
- `engines/visual/visual_rules.py`: `check_image_prompts` (blocked/missing prompts, cast names, writing words, combined subjects, drift from the brief, near-twin pictures), anatomy and "hard for a photo generator" warnings, `repair_cutouts`.
- Remotion, the scene compiler, the asset analyzer, the voice and the supervisor only read the finished pictures (`images\m<N>_<slug>.png`, `_cutout.png`): they do NOT change.

## 3. Things that will break SILENTLY (look for these first)

1. NEGATIVE PROMPTS NOW DO NOTHING (cfg 1.0). The mandatory safety negatives (`SAFETY_NEGATIVE`, `with_floor`) no longer protect anything. The safety layer for non-18+ videos must be rebuilt (section 5). The prompter's whole "negative" half (and the rule "opposite era/lighting in the negative" for variations) is dead weight.
2. THE PICTURE SIGNATURE DOES NOT KNOW THE ENGINE. A saved `.json` sidecar matches when positive/negative/size/seed/denoise/cutout/cfg match; old SDXL pictures with an identical prompt would be reported "already on disk". Add an `engine` value (for example `flux2-klein-4b-q5`) and the new fields (LoRA set, reference image hash, upscale flag) to the signature, and regenerate. Also delete `runtime/image_timing.json` (its estimates are SDXL times).
3. `_cfg_for()` / `CFG_OBJECT`/`CFG_PEOPLE` and the realism-lab verdicts (R0..R5, guidance 4.5/6.5, euler_ancestral) are obsolete. Sampler values become constants: steps 4, cfg 1.0, euler, simple.
4. The LoRA menu. `add-detail-xl` and `Touch_of_Realism_SDXL_V2` cannot load on FLUX.2. For general videos there are NO LoRAs now; the three new LoRAs are all adult-rated and may only appear in the prompter's menu when `adult_allowed(...)` is true. The prompter's "loras" field becomes (almost) always `[]`.
5. `BUCKETS` (SDXL sizes such as 768x1344) and `pick_bucket()`: FLUX.2 wants multiples of 16 near 1 megapixel. Keep the aspect-matching idea, change the table (suggested start: 1024x1024, 832x1216, 1216x832, and test 768x1344 / 1344x768 for the 9:16 full-bleed pictures; check quality, the user listed only the first three).
6. `denoise` as the strength of an image-to-image variation (0.65 recipe) has no equivalent: variations become REFERENCE-conditioned edits (`LoadImage` -> `VAEEncode` -> `ReferenceLatent`), starting from an empty latent. The prompt describes the new picture ("same composition, same objects, now at night"); the old rule "restate the whole scene" may no longer be needed (test).
7. Cut-outs: node, parameters and output differ (RMBG-2.0, `background = "Alpha"`; the node's class name must come from the probe). The cut-out rule "plain contrasting background" in the prompter may become unnecessary (test) but is harmless. Output must still be an RGBA PNG saved as `m<N>_<slug>_cutout.png` next to the plain picture.
8. `installed()` checks SDXL file names and the Inspyrenet node. Rewrite it to ask ComfyUI (`/object_info`) for the nodes and file choices (the probe shows how) and give a clear message ("install ComfyUI-GGUF / ComfyUI-RMBG", "file not in models/...").
9. Prompt style. The prompter writes comma-separated tags plus a "look" tag list ("sharp focus, documentary feel, grain-free..."). FLUX.2 wants sentences: subject, setting, camera/lens, light, mood, in 1-3 natural sentences. Word limits (10-70 words) and validators ("No..." negatives, cast names, writing words, media ids, "same composition") need revisiting; a longer prompt (up to about 120 words) is fine for this text encoder.
10. Model switching on a 6 GB card: UNET (about 3 GB), text encoder (about 2.5 GB), VAE. ComfyUI may reload parts between prompts; measure the real time per picture and per batch before trusting the estimates. The `llm.unload_model()` call before ComfyUI work stays mandatory; `comfyui_api.free()` after a batch stays.
11. Docs and notes that now say SDXL/IP-Adapter/Inspyrenet (section 9).

## 4. Proposed design for the new image side (for chat 3 to confirm and implement)

A. TEMPLATE WORKFLOWS instead of graphs built in code. Keep the four exported API-format JSONs in `engines/image/workflows/` and let `comfyui_api.py` load a template and fill fields by node title/class
   (the same logic as `flux_smoke.py`: follow the sampler's `positive` input back to the prompt node; set seed; set the latent size; set the reference image; set LoRA nodes). Reason: custom-node input names are exactly what the user's ComfyUI says, and a workflow
   that works in the editor works through the API. LoRAs: let the code INSERT `LoraLoaderModelOnly` nodes (a core node with stable inputs `model`, `lora_name`, `strength_model`) between the model loader and the sampler instead of keeping a fixed chain.
B. `ImageJob` (new fields): `mode` (`t2i` | `edit` | `cutout` | `upscale`), `references` (list of paths), `loras`, `size`, `seed`, `draft` (skip upscale and RMBG), `upscale` (bool), `engine` (string stored in the signature). Remove: `checkpoint`, `negative` (keep the field but ignore/empty), `steps`/`cfg`/`sampler`/`scheduler` (constants), `denoise`.
C. Stages per picture: generate (4 steps) -> optional upscale (4x-UltraSharp, then scale DOWN to a sensible target: a 4x of 832x1216 is 3328x4864, far more than a 1080x1920 video needs; scale to about 1.5-2x of the slot) -> optional cut-out (RMBG). `--draft` skips the optional stages for fast tests (also available in `app/pipeline.py`).
D. Variations and revisions: `edit` mode with the base picture as reference and a short instruction prompt; this is also the natural implementation of `image_reviser.py` ("change picture m4 with this note": same reference, new instruction, new seed, versioned file `m4_v2.png`).
E. Prompter rules for FLUX.2: sentences, concrete camera and light ("shot on a 35 mm camera, soft window light from the left, shallow depth of field, natural film grain"), no tag lists, no negative prompt, no LoRAs unless adult-gated; the per-video "look" becomes ONE style sentence added to every prompt; keep: no cast names, no writing/diagram words, no media ids, "same composition" for variations (as an instruction to the edit), cut-out subjects described plainly.
F. Reproducibility: seed stays derived from media id + prompt, so reruns match; signature gets `engine`, `loras`, `refs`, `upscale`, `draft`.
G. Safety (section 5) lives in code: the adult gate, a minors block, optional picture classifier.
H. `realism_lab.py` is rewritten for FLUX: recipes become prompt-style variants (plain sentence / + camera and lens / + film grain and imperfections / + upscale), step count 4 vs 6, with and without the upscaler, same contact sheet. Re-test eyes, objects, people, and the 3D/biology prompts (FLUX.2 may make the "anatomy is not a photo subject" rule unnecessary: decide from the sheet, then relax `_NOT_A_PHOTO`/`check_brief` accordingly).

## 5. Safety and licences (do not skip)

SAFETY. With negatives ignored, the old protection (a mandatory safety negative on every non-18+ picture) is gone. The new rules, all in CODE, none left to the model:
 - The three LoRAs are adult-rated. They may be offered or loaded ONLY when `adult_allowed(content_rating, family_id, audience_override)` is true: the user's own prompt explicitly says 18+ (content_rating `adult`), never on children's channels. Keep `lora_menu()` as the single place that decides.
 - Add a MINORS BLOCK: adult LoRAs are never loaded when the brief/prompt contains words about minors (child, kid, boy, girl, teen, young, school, baby...) or when the channel's cast includes the young avatars (`guests` family: boy/girl). A refused combination is recorded like a blocked prompt.
 - For non-adult videos prefer prompts that describe clothed people in their setting (the prompter already forbids people unless the brief names them) and consider an AUTOMATIC post-check of each picture (a small classifier run on the CPU or in ComfyUI's Python, a decision for the user: roughly a 350 MB model) because a prompt can no longer say "no nudity" in a negative.
 - Never enable an adult LoRA by default; never let an LLM decide the gate.
LICENCES (the user plans to earn money from the videos; verify each current licence yourself, these are recollections, not legal advice): RMBG-2.0 weights have been published for non-commercial use (commercial use needs a licence from the publisher); 4x-UltraSharp is, as far as I recall, non-commercial (CC BY-NC-SA); F5-TTS pretrained weights are non-commercial (trained on the Emilia dataset); FLUX.2 klein 4B was released under a permissive licence (Apache-2.0) while the larger klein model is non-commercial: check which file you hold; Qwen3-4B is Apache-2.0; Kokoro Apache-2.0; Inter OFL; Remotion needs a company licence above its free tier. If a licence blocks commercial use, alternatives already known to this project: InSPyReNet (the previous cut-out node, permissive licence) or BiRefNet (MIT) for cut-outs.

## 6. Data that stays the same (do not change)

`image_prompts` stage: `{media_id: {positive, negative, loras, subject, brief, concern?, blocked?}}` (negative may be empty; add `engine`); pictures at `runs/<run>/images/m<N>_<slug>.png` with a `.json` sidecar and `_cutout.png`; the scene compiler, asset analyzer, supervisor, Remotion renderer read those files only. `image_service --from-run $old --go` keeps working as the user-facing command. `comfyui_api.free()` and the Ollama unload before ComfyUI work stay.

## 7. Suggested order of work and acceptance tests

1. Probe + exported workflows + smoke test (user). Done when: each workflow runs through `flux_smoke` and the steady-state time per picture is known.
2. `comfyui_api.py`: template loader, `ImageJob` v2, `generate` for t2i, `installed()` via `/object_info`, clear errors. Test: `python -m engines.image.comfyui_api "a brass camera"` makes a picture; `--draft` skips post stages.
3. Cut-out and upscale modes. Test: `--cutout file.png` returns an RGBA PNG with sensible edges (compare with the old Inspyrenet result on `m2`).
4. `image_service.py`: new tables, constants, signature with `engine`, sizes, `--draft`, timing reset, adult gate + minors block, remove the safety-negative code or mark it inert. Test: a preview and `--limit 3 --go` on the eye run; old pictures are NOT reused.
5. `image_prompter.py`: sentence style, no negative, LoRA field gated; update validators. Test: run on the eye run, read five prompts, generate them.
6. Edit mode (variations + `image_reviser.py` + `--revise-image`): Test: change one picture with a note; the other pictures are untouched; versioned file.
7. `realism_lab.py` for FLUX, then decide which SDXL-era rules to relax (anatomy as photo, combined subjects, cut-out background).
8. Full run on a new topic (history topic recommended) in draft and in full quality; compare time and look with the SDXL run.

## 8. Open questions for the user

 - Keep the SDXL files and nodes installed as a fallback, or remove them? (Recommendation: keep until step 8 passes.)
 - Which sizes do you want as the default portrait bucket (832x1216 as listed, or 768x1344 if it looks good)?
 - Do you want the automatic NSFW/quality classifier for non-adult videos (section 5)?
 - Are RMBG-2.0 and 4x-UltraSharp acceptable for monetised videos, or should cut-outs go back to a permissive model?
 - Should the three adult LoRAs stay at all? (The earlier decision was to decide at the very end of the project.)

## 9. Documents to update afterwards

`KESTREL_SYSTEM_REPORT.md`: part 2 (the ComfyUI rows: checkpoint, LoRAs, IP-Adapter, background removal), part 6 (Image Prompter row), part 7.1 (whole section), part 13 (the "Pictures" decisions: guidance, safety negatives, LoRAs, cut-out background, anatomy rule),
part 14 (picture problems), part 17 (new `workflows\` folder, `comfy_probe.py`, `flux_smoke.py`). Project notes: replace the ComfyUI inventory line (SDXL checkpoint, LoRAs, IP-Adapter, Inspyrenet) with the FLUX.2 stack.
