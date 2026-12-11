"""
Word-level timings for captions (and for setting shot start/end on real speech).

    pip install faster-whisper
    python tools/transcribe.py pilot-blister

Reads  studio/public/projects/<project>/vo.wav (or the file named in shots.json)
Writes studio/public/projects/<project>/captions.json  -> [{text, start, end}, ...]
and prints each sentence's start time so you can align shot boundaries.
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    if len(sys.argv) < 2:
        sys.exit("Usage: python tools/transcribe.py <project> [model=small.en]")
    project = sys.argv[1]
    model_name = sys.argv[2] if len(sys.argv) > 2 else "small.en"
    pdir = os.path.join(ROOT, "studio", "public", "projects", project)
    with open(os.path.join(pdir, "shots.json"), encoding="utf-8") as f:
        data = json.load(f)
    audio = os.path.join(pdir, data.get("voiceover") or "vo.wav")
    if not os.path.exists(audio):
        sys.exit(f"Voiceover not found: {audio}")

    try:
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit("faster-whisper is not installed. Run: pip install faster-whisper")

    model = WhisperModel(model_name, device="auto", compute_type="auto")
    segments, _ = model.transcribe(audio, word_timestamps=True, language="en")
    words = []
    for seg in segments:
        print(f"{seg.start:6.2f}s  {seg.text.strip()}")
        for w in seg.words or []:
            words.append({"text": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3)})

    out = os.path.join(pdir, "captions.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(words, f, indent=1)
    print(f"Wrote {len(words)} words -> {out}")


if __name__ == "__main__":
    main()
