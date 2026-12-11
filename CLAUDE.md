# CLAUDE.md: how to make a video in this repo

This repo makes **original 3D "How X Works" YouTube Shorts** (9:16, ~30–45 s): realistic 3D people in story-specific places, cut-aways of what happens inside, a narrated voiceover, word-by-word captions and a quiet sound bed. Blender 5.3 (Cycles, GPU) draws the frames, Remotion assembles the video.
The format follows the biggest 3D-explainer Shorts channels (analysis in `CHANNEL_ANALYSIS.md` and `DECODE_REPORT.md`), but every topic, script, design and title is new. Never copy another channel's video, script, characters, title or branding.

Talk to the user in their language and keep English technical terms.

## 1. A new video starts with titles, and the user picks one

When the user asks for a new topic or title:
1. Find 5 fresh topics following `CHANNEL_ANALYSIS.md` §7. The topic priority is body/medical, then danger/survival, then animals/emotion, then everyday things with a hidden reason. Each topic must pass 4 tests:
   - it happens to everyone;
   - the inside change can be shown in 3D;
   - it has a "you'd think X, but actually Y" twist;
   - it carries a light thrill or "ew".
2. Make sure none was already made by the reference channel. Search its channel page in a browser: `https://www.youtube.com/@zackdfilms/search?query=<keyword>`. Try several keywords, and drop close matches too.
3. Write each title as 4–7 words in Title Case with one emoji at the end, and never put the answer in the title. Give the 5 options, each with a one-line description of the story and visuals, then **stop and wait for the user to choose**.

Once a title is chosen, run the whole pipeline (§2) end to end on your own. Don't ask for approvals along the way. At the end, deliver the MP4 and say honestly what is weak in it.

## 2. Pipeline (slug = kebab-case project name, e.g. `diver-bends`)

Blender: `B="/c/Program Files/Blender Foundation/Blender 5.3/blender.exe"` (or `tools/blender.ps1`).

1. **Script.** Write `scripts/<slug>.txt` with one line per shot: `type | camera | angle | narration`.
   - Use 60–75 words in 5 beats: Hook → Expectation → "But" → "You see," + mechanism → payoff. No intro or outro.
   - Make every noun something you can see. Keep the facts true, hedge disputed numbers, and give no medical advice.
   - `type` is one of `wide`, `medium`, `macro`, `cross_section`. `camera` is `auto`, `action` or `pull_out` (always use `pull_out` on the last shot).
2. **Create the project:** `node tools/new_project.mjs <slug> "<Title>" scripts/<slug>.txt`. This writes `studio/public/projects/<slug>/shots.json`.
3. **Voiceover:** `python -X utf8 tools/voiceover.py <slug>`.
   - It uses the ai33 TTS with the voice in `.env` at speed 1.05 with 0.25 s pauses.
   - It writes `vo.mp3` and `captions.json` (word timings), re-times every shot to the voice, and makes the last shot end 2.2 s after the last word (soft ending).
   - Read the word times from `captions.json`. Every animation beat is keyed to them.
4. **Shot notes and SFX.** In `shots.json`, give each shot a `note` and `sfx` entries `{"at": <sec from shot start>, "file": "shared/<name>.wav", "role": "bed|action|hero|detail|transition"}`.
   - The mix levels come from the roles in `studio/src/house-style.json`. Never set raw volumes.
   - Use at most 2 cues per second, and soft sounds.
   - Shared sounds live in `studio/public/sfx/`. Make new ones procedurally as a kit in `tools/make_sfx.py` (`python tools/make_sfx.py <kit>`), never by downloading.
5. **Blender project script:** `blender/projects/<slug_with_underscores>.py`.
   - Start from the newest finished project (e.g. `diver_bends.py`). The top of the file holds the shared helpers; replace the docstring, constants, set builders and `main()`.
   - Build each set at its own origin (x = 0, 2000, 2100, …).
   - Use `key_vis` so each set shows only in its shots.
   - Use one `cam_at` per shot, or per-frame camera keys for tracking and pull-out shots.
   - Save to `blender/scenes/<slug>.blend`:
     ```
     "$B" --background --python blender/projects/<file>.py > output/<slug>/logs/build.log 2>&1
     ```
6. **Previews.** Render stills and check them on a contact sheet. Fix and repeat until everything reads well: framing, contact between objects, nothing blocking the camera, the right set visible in each shot.
   ```
   "$B" --background --python blender/preview_stills.py -- <slug> <frame> <frame> ... --scale 40 --samples 24
   python tools/contact_sheet.py output/<slug>/previews/sheet.png output/<slug>/previews/<slug>_NNNN.png ...
   ```
   - Frame = `round(seconds*30)+1`.
   - Look at the images with the Read tool.
7. **Full render.** It runs on the GPU only, so run it in the background. `--resume` skips frames already done.
   ```
   "$B" --background --python blender/pipeline.py -- render --project <slug> --engine cycles --samples 64 --resume
   ```
   Then check each shot's frame count, `round(end*30) - round(start*30)`, and that every PNG opens (PIL verify).
8. **Compose:** `node tools/render.mjs <slug>` writes `output/<slug>/<slug>.mp4`. Then check:
   - the duration (`ffprobe`);
   - the loudness, about −16 LUFS (`ffmpeg -af ebur128`);
   - a contact sheet of grabbed frames (captions in sync, the ending fades out).
9. **Record the cast and sets.** Add the project's cast to `USED` in `blender/characters.py` and its sets to `USED` in `blender/environments.py`, so the next video doesn't repeat them.

Everything generated goes under `output/<slug>/`. Nothing generated belongs in `studio/` or `blender/` (except `blender/scenes`). `CLEAN_OUTPUT.bat` frees the space and keeps the MP4s.

## 3. House rules

- **The story decides the cast and the place.** Use new people every video (age, ethnicity and clothes fit the story) and the story's own realistic location.
  - Write a new spec in `blender/characters.py` `CHARACTERS` when the story needs someone new, and build it with `"$B" --background --python blender/characters.py -- <name>`.
  - Never sit a human on a plain backdrop. Abstract cut-aways can use a clean studio dome.
- **Sound.** The voice is on top, and SFX and music sit far below it (roles, see above).
- **Soft ending.** The last shot keeps moving through its 2.2 s tail (a slow pull-out, settling motion). Remotion fades to black.
- **GPU only** for Cycles. `pipeline.configure_engine` enforces this, along with the house speed settings.
- **Secrets.** `.env` holds `AI33_API_KEY` and `AI33_VOICE_ID`. Never print them, copy them or commit them.

## 4. Blender gotchas (learned the hard way)

**Scene setup**
- `film_transparent` is forced, so every set needs its own sky/backdrop **emission dome** (`sky_dome`).
- Call `key_vis` only once per object.

**Materials**
- `ob.shape_key_add(name, from_mix=False)`. The default `from_mix=True` copies the earlier keys and gives giant, doubled deformations.
- With `principled(..., emit=0)` the emission colour stays white. Pass `emit=0.001` when the emission strength will be keyed later.
- Glass:
  - Windows, masks and thin panes: transmission 1, IOR ~1.04. Real IOR makes ugly refraction rings.
  - Bottles and liquids: real IOR (1.45 glass, 1.33 liquid), plus a little emission or a back light so the liquid doesn't go dark.

**Characters (MPFB rig)**
- Signs come from `A.Rig(arm).measure_all()`. Characters face −Y, and their left (`.L`) is +X.
- Use `A.pose_keys(R, frame, spine, head_down, head_right, arm_down, eyes_down, thigh, knee, thigh_spread)`.
- Close the eyes with `orbicularis03.L/R` at −32° and `orbicularis04` at 6°.
- Hands: `A.add_ik(arm, "lowerarm02.R", target, pole)` with `A.key_influence`. Parent IK targets to the character root, so their positions are body-relative.
- For props on bones (mask, tank, fins), use `bone_parent()` while the character is still in its rest pose.

**Cut-aways**
- `sliced()` cuts at x = 0 and caps the opening, and the camera looks from +X.
- Stack inner layers at cut offsets 0.001, 0.002, … so their caps sit in front.

**Speed**
- Emissive meshes are not sampled as lights (house setting). Real lamps are area/sun/spot lights.
- A homogeneous Principled Volume (underwater fog) is cheap. Make the volume box larger than everything visible, or a hard horizon line appears.
