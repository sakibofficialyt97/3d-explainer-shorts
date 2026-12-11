"""
Make a project's voiceover with the ai33.pro (OpenSpeaker) API, in the channel's own cloned voice.

    python tools/voiceover.py <project>                 # make vo.mp3 + captions.json, re-time the shots
    python tools/voiceover.py <project> --speed 1.0     # one-off speed (house default 1.05, range 0.5-1.5)
    python tools/voiceover.py <project> --dry-run       # show the text and the estimated cost only
    python tools/voiceover.py <project> --no-retime     # keep the shots' start/end as they are
    python tools/voiceover.py --credits                 # show the account balance
    python tools/voiceover.py <project> --task <id>     # download a finished task again (no new charge)

What it does
  1. Joins every shot's "vo" line from studio/public/projects/<project>/shots.json into one script.
  2. Sends it to POST /v3/text-to-speech with the voice in .env (AI33_VOICE_ID) and word timings on.
  3. Polls GET /v1/task/<id> until done (the API sometimes answers "server_busy": it just retries).
  4. Saves vo.mp3 (an existing one is kept as vo.<time>.mp3) and captions.json (word timings).
  5. Re-times every shot so each cut lands just before the first word of that shot's line,
     and the last shot ends shortly after the last word. SFX "at" values are relative to the
     shot, so they move with it.
  5b. Tightens long silences: the TTS leaves 0.6-1.1 s between sentences, the competitor about
     0.3-0.4 s. Every gap between two words longer than MAX_GAP is cut down to MAX_GAP
     (--max-gap, 0 = keep as spoken); the word timings move with the audio.
  6. Levels the voice to -16 LUFS (tools/level_audio.py), the reference the house mix assumes.

Secrets: the API key is read from .env in the project root (AI33_API_KEY=...). Never commit .env.
"""

import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from level_audio import level_long  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = os.path.join(ROOT, "studio", "public", "projects")
API = "https://api.ai33.pro"
CREDITS_PER_CHAR = 1.5          # measured: 205 credits for 140 chars incl. word timings
CUT_LEAD = 0.08                 # cut at least this early before a shot's first word (mid-pause if longer)
TAIL = json.load(open(os.path.join(ROOT, "studio", "src", "house-style.json"), encoding="utf8"))["outro"]["tailSec"]
                                # last shot runs this long after the last word (soft ending, house style)
MAX_GAP = 0.4                   # longest silence kept between two words (competitor ~0.3-0.4 s)
LEAD_IN = 0.12                  # silence kept before the first word
XFADE = 0.012                   # crossfade at every cut, no clicks
SR = 48000


# ------------------------------------------------------------------------- config

def load_env():
    env = {}
    path = os.path.join(ROOT, ".env")
    if os.path.exists(path):
        for line in open(path, encoding="utf8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    env.update({k: v for k, v in os.environ.items() if k.startswith("AI33_")})
    if not env.get("AI33_API_KEY"):
        sys.exit("AI33_API_KEY missing: put it in .env in the project root")
    return env


# --------------------------------------------------------------------------- http

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) explainer-pipeline/1.0"}

def request(method, path, key, fields=None, retries=6):
    """JSON request with retries for network errors and the API's 'server_busy' answers."""
    url = API + path
    data, headers = None, {"xi-api-key": key, "Accept": "application/json", **UA}
    if fields is not None:
        boundary = uuid.uuid4().hex
        body = b"".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
            for k, v in fields.items()
        ) + f"--{boundary}--\r\n".encode()
        data = body
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=60) as r:
                out = json.loads(r.read().decode("utf8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            body = getattr(e, "read", lambda: b"")()
            if isinstance(e, urllib.error.HTTPError) and e.code in (400, 401, 402, 403, 404):
                sys.exit(f"API error {e.code} on {path}: {body.decode('utf8', 'replace')[:300]}")
            out = {"success": False, "code": "network", "message": str(e)}
        if out.get("code") in ("server_busy", "network") and attempt < retries - 1:
            time.sleep(2 + attempt * 2)
            continue
        return out
    return out


def download(url, path, retries=5):
    """The CDN rejects Python's default User-Agent (403), so send a normal one, and retry."""
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r,                     open(path, "wb") as f:
                shutil.copyfileobj(r, f)
            return
        except urllib.error.URLError:
            if attempt == retries - 1:
                raise
            time.sleep(2 + attempt * 2)


# ------------------------------------------------------------------------ timing

def norm(word):
    return re.sub(r"[^a-z0-9']", "", word.lower().replace("’", "'"))


def retime(shots, words, audio_seconds):
    """Give each shot the time span of its own line, using the TTS word timings."""
    script = []                      # (shot index, normalized token)
    for i, s in enumerate(shots):
        script += [(i, t) for t in (norm(w) for w in (s.get("vo") or "").split()) if t]
    spoken = [norm(w["text"]) for w in words]
    if not script or not spoken:
        return False
    # Map every script token to a spoken word index (numbers/hyphens may be read differently).
    sm = difflib.SequenceMatcher(a=[t for _, t in script], b=spoken, autojunk=False)
    to_spoken = [None] * len(script)
    for tag, a0, a1, b0, b1 in sm.get_opcodes():
        for k in range(a0, a1):
            if tag == "equal":
                to_spoken[k] = b0 + (k - a0)
            elif b1 > b0:
                to_spoken[k] = min(b1 - 1, b0 + int((k - a0) * (b1 - b0) / max(1, a1 - a0)))
    starts = []
    for i in range(len(shots)):
        idx = next((to_spoken[k] for k, (si, _) in enumerate(script) if si == i and to_spoken[k] is not None), None)
        if idx is None:
            starts.append(None)
            continue
        begin = words[idx]["start"]
        gap = begin - words[idx - 1]["end"] if idx > 0 else 0.0
        starts.append(begin - min(0.3, max(CUT_LEAD, gap / 2)))
    if starts[0] is None or any(s is None for s in starts):
        return False
    end_all = words[-1]["end"] + TAIL   # past the audio's end on purpose: the picture keeps going, then fades
    for i, s in enumerate(shots):
        start = 0.0 if i == 0 else max(0.0, starts[i])
        s["start"] = round(start, 2)
    for i, s in enumerate(shots):
        s["end"] = round(shots[i + 1]["start"] if i + 1 < len(shots) else max(end_all, s["start"] + 1.0), 2)
    return True


# ------------------------------------------------------------------------ pauses

def tighten(vo_path, words, max_gap):
    """Shorten every silence longer than max_gap (and the lead-in) in place. Returns new words."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", vo_path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.float32).astype(np.float64)
    cuts = []                                   # (from, to) seconds removed
    if words and words[0]["start"] > LEAD_IN + 0.02:
        cuts.append((0.0, words[0]["start"] - LEAD_IN))
    for a, b in zip(words, words[1:]):
        gap = b["start"] - a["end"]
        if gap > max_gap + 0.02:
            mid = a["end"] + gap / 2
            cuts.append((mid - (gap - max_gap) / 2, mid + (gap - max_gap) / 2))
    if not cuts:
        return words, 0.0
    fade = int(XFADE * SR)
    ramp = np.linspace(0.0, 1.0, fade)
    out, pos = np.zeros(0), 0
    for c0, c1 in cuts:
        i0, i1 = int(c0 * SR), int(c1 * SR)
        piece = x[pos:i0].copy()
        if len(out) >= fade and len(piece) >= fade:   # crossfade the join
            piece[:fade] = out[-fade:] * (1 - ramp) + piece[:fade] * ramp
            out = out[:-fade]
        out = np.concatenate([out, piece])
        pos = i1
    tail = x[pos:].copy()
    if len(out) >= fade and len(tail) >= fade:
        tail[:fade] = out[-fade:] * (1 - ramp) + tail[:fade] * ramp
        out = out[:-fade]
    out = np.concatenate([out, tail])

    def shift(t):
        return t - sum(min(c1, t) - c0 for c0, c1 in cuts if t > c0) - XFADE * sum(1 for c0, c1 in cuts if t >= c1 and c0 > 0)

    tmp = vo_path + ".tight.wav"
    pcm = (np.clip(out, -1, 1) * 32767).astype(np.int16)
    import wave
    with wave.open(tmp, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-c:a", "libmp3lame", "-b:a", "192k", vo_path], check=True)
    os.remove(tmp)
    removed = (len(x) - len(out)) / SR
    new = [dict(w, start=round(shift(w["start"]), 3), end=round(shift(w["end"]), 3)) for w in words]
    return new, removed


# --------------------------------------------------------------------------- main

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("project", nargs="?")
    p.add_argument("--speed", type=float, help="0.5-1.5 (default AI33_SPEED in .env, else 1.05)")
    p.add_argument("--pause", type=float, help="breath between shot lines in seconds (default AI33_PAUSE, else 0.25)")
    p.add_argument("--voice", help="override AI33_VOICE_ID, e.g. clone_1234567")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-retime", action="store_true")
    p.add_argument("--credits", action="store_true")
    p.add_argument("--task", help="finish an already generated task (download only, no new charge)")
    p.add_argument("--max-gap", type=float, default=None,
                   help=f"longest pause kept between words in seconds (default AI33_MAX_GAP, else {MAX_GAP}; 0 = off)")
    args = p.parse_args()

    env = load_env()
    key = env["AI33_API_KEY"]
    if args.credits:
        print("credits:", request("GET", "/v1/credits", key).get("credits"))
        return
    if not args.project:
        p.error("project name required")
    # House pace: speed 1.05, chosen by ear by the user (the competitor's narrator sounds a little
    # fast; 0.85 sounded slow). A short pause tag between shot lines gives each cut a breath.
    args.speed = args.speed if args.speed is not None else float(env.get("AI33_SPEED", 1.05))
    args.pause = args.pause if args.pause is not None else float(env.get("AI33_PAUSE", 0.25))
    if not 0.5 <= args.speed <= 1.5:
        p.error("--speed must be 0.5-1.5")
    voice = args.voice or env.get("AI33_VOICE_ID")
    if not voice:
        sys.exit("No voice: set AI33_VOICE_ID in .env or pass --voice")

    folder = os.path.join(PROJECTS, args.project)
    shots_path = os.path.join(folder, "shots.json")
    data = json.load(open(shots_path, encoding="utf8"))
    shots = sorted(data["shots"], key=lambda s: s["start"])
    lines = [(s.get("vo") or "").strip() for s in shots if (s.get("vo") or "").strip()]
    text = " ".join(lines)
    # MiniMax pause tag <#seconds#>: not spoken, not in the word timings.
    tts_text = (f"<#{args.pause:.2f}#> ".join(lines)) if args.pause > 0 else text
    if not text:
        sys.exit("No narration: every shot needs a \"vo\" line")
    words_n = len(text.split())
    print(f"{args.project}: {len(shots)} shots, {words_n} words, {len(text)} chars "
          f"(~{words_n / 2.3:.0f}s at the competitor's 2.3 words/s)")
    print(f"estimated cost: ~{len(text) * CREDITS_PER_CHAR:.0f} credits  ·  voice {voice}  ·  speed {args.speed}  ·  pause {args.pause}s")
    print("text:", text)
    if args.dry_run:
        return

    if args.task:
        task_id = args.task
    else:
        sub = request("POST", "/v3/text-to-speech", key, {
            "text": tts_text, "voice_id": voice, "speed": args.speed,
            "with_transcript": "true", "file_name": args.project,
        })
        if not sub.get("success"):
            sys.exit(f"submit failed: {sub}")
        task_id = sub["task_id"]
        print(f"(if anything fails after this, re-run with --task {task_id} to download without paying again)")
    print("task", task_id, end="", flush=True)

    deadline = time.time() + 600
    while True:
        t = request("GET", f"/v1/task/{task_id}", key)
        status = t.get("status")
        if status == "done":
            break
        if status == "error":
            sys.exit(f"\nTTS failed: {t.get('error_message')}")
        if time.time() > deadline:
            sys.exit(f"\nstill not done after 10 min; check task {task_id} later")
        print(".", end="", flush=True)
        time.sleep(3)
    meta = t["metadata"]
    print(f" done · {t.get('credit_cost')} credits")

    vo_path = os.path.join(folder, "vo.mp3")
    if os.path.exists(vo_path):
        keep = os.path.join(folder, f"vo.{datetime.now():%Y%m%d-%H%M%S}.mp3")
        os.replace(vo_path, keep)
        print("previous voiceover kept as", os.path.basename(keep))
    download(meta["audio_url"], vo_path)

    words = []
    if meta.get("json_url"):
        tmp = vo_path + ".words.json"
        download(meta["json_url"], tmp)
        segments = json.load(open(tmp, encoding="utf8"))
        os.remove(tmp)
        for seg in segments if isinstance(segments, list) else [segments]:
            words += [w for w in seg.get("words", []) if w.get("type") == "word" and w["text"].strip()]
    max_gap = args.max_gap if args.max_gap is not None else float(env.get("AI33_MAX_GAP", MAX_GAP))
    if words and max_gap > 0:
        words, removed = tighten(vo_path, words, max_gap)
        if removed:
            print(f"pauses tightened to <= {max_gap:.2f}s: {removed:.2f}s removed")
    if words:
        captions = [{"text": w["text"].strip(), "start": round(w["start"], 3), "end": round(w["end"], 3)} for w in words]
        json.dump(captions, open(os.path.join(folder, "captions.json"), "w", encoding="utf8"), indent=1)
        print(f"captions.json: {len(captions)} words")
    else:
        print("warning: no word timings returned; captions will be estimated from the shots")

    level_long(vo_path)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", vo_path],
                               capture_output=True, text=True).stdout or 0)

    data["voiceover"] = "vo.mp3"
    if words and not args.no_retime:
        if retime(shots, words, dur):
            data["shots"] = shots
            print("shots re-timed to the voice:")
            for s in shots:
                print(f"  shot {s['id']}: {s['start']:6.2f} -> {s['end']:6.2f}  {(s.get('vo') or '')[:60]}")
        else:
            print("warning: could not match the shots' lines to the spoken words; timing left as it was")
    json.dump(data, open(shots_path, "w", encoding="utf8"), indent=2, ensure_ascii=False)
    open(shots_path, "a", encoding="utf8").write("\n")
    print(f"voiceover: {dur:.1f}s, {words_n / max(dur, 0.1):.2f} words/s -> {os.path.relpath(vo_path, ROOT)}")


if __name__ == "__main__":
    main()
