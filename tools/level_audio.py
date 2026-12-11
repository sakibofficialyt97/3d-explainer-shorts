"""
Level every audio file to the house reference, so the dB values in
studio/src/house-style.json -> mix mean the same thing for every sound.

    python tools/level_audio.py all <project>     # voice + music + every SFX the project can use
    python tools/level_audio.py sfx               # studio/public/sfx/*.wav (+ projects/*/sfx/*.wav)
    python tools/level_audio.py music             # studio/public/music/*
    python tools/level_audio.py voice <project>   # the project's voiceover
    python tools/level_audio.py report <project>  # measure only, change nothing

Reference:
  voice, music  -> -16 LUFS integrated (ffmpeg ebur128), true peak kept under -1 dBFS
  SFX           -> loudest 100 ms window = -12 dBFS RMS (= the narrator's loud syllables at -16 LUFS)

Originals are copied to an _orig/ folder next to the file the first time it is changed,
and are always levelled from that copy, so running this again never stacks gain.
Needs ffmpeg on PATH and numpy.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC = os.path.join(ROOT, "studio", "public")
SR = 48000
VOICE_LUFS = -16.0
SFX_PEAK_RMS_DB = -12.0
CEILING_DB = -1.0
AUDIO_EXT = (".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac")


def decode(path):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32).astype(np.float64)


def peak_window_rms_db(x, window=0.1, hop=0.01):
    w, h = int(SR * window), int(SR * hop)
    if len(x) <= w:
        return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12)
    c = np.concatenate([[0.0], np.cumsum(x ** 2)])
    idx = np.arange(0, len(x) - w, h)
    return 20 * np.log10(np.sqrt((c[idx + w] - c[idx]) / w).max() + 1e-12)


def peak_db(x):
    return 20 * np.log10(np.abs(x).max() + 1e-12)


def integrated_lufs(path):
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", path, "-af", "ebur128", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", out)
    return float(found[-1]) if found else None


def _signature(path):
    st = os.stat(path)
    return f"{st.st_size}:{int(st.st_mtime)}"


def original_of(path):
    """Return the untouched copy in _orig/, creating it on first use.

    If the file was replaced since we last levelled it (new voiceover, new SFX from a
    library), the new file becomes the original: the stamp next to the backup records
    what our own levelled output looked like.
    """
    folder, name = os.path.split(path)
    orig = os.path.join(folder, "_orig", name)
    stamp = orig + ".stamp"
    replaced = os.path.exists(stamp) and open(stamp).read().strip() != _signature(path)
    if not os.path.exists(orig) or replaced or not os.path.exists(stamp):
        if os.path.exists(orig) and not os.path.exists(stamp) and not replaced:
            return orig  # backup from before stamps existed: keep it
        os.makedirs(os.path.dirname(orig), exist_ok=True)
        shutil.copy2(path, orig)
    return orig


def mark_levelled(path):
    folder, name = os.path.split(path)
    with open(os.path.join(folder, "_orig", name + ".stamp"), "w") as f:
        f.write(_signature(path))


def write_wav(path, x):
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def level_sfx_array(x):
    """Gain so the loudest 100 ms = SFX_PEAK_RMS_DB, never past the ceiling. Returns (y, note)."""
    gain = SFX_PEAK_RMS_DB - peak_window_rms_db(x)
    headroom = CEILING_DB - peak_db(x)
    note = ""
    if gain > headroom:
        note = f" (peak-limited: {gain - headroom:.1f} dB short)"
        gain = headroom
    return x * 10 ** (gain / 20), note


def level_sfx(path, dry=False):
    if not path.lower().endswith(".wav"):
        print(f"  skip (not .wav): {path}")
        return
    src = path if dry else original_of(path)
    x = decode(src)
    if dry:
        print(f"  {os.path.relpath(path, PUBLIC):40s} loudest100ms {peak_window_rms_db(x):6.1f} dBFS  (target {SFX_PEAK_RMS_DB})")
        return
    y, note = level_sfx_array(x)
    write_wav(path, y)
    mark_levelled(path)
    print(f"  {os.path.relpath(path, PUBLIC):40s} -> {peak_window_rms_db(y):6.1f} dBFS{note}")


def level_long(path, dry=False):
    """Voice or music to VOICE_LUFS, same container as before."""
    src = path if dry else original_of(path)
    lufs = integrated_lufs(src)
    if lufs is None:
        print(f"  could not measure {path}")
        return
    if dry:
        print(f"  {os.path.relpath(path, PUBLIC):40s} {lufs:6.1f} LUFS  (target {VOICE_LUFS})")
        return
    gain = VOICE_LUFS - lufs
    limit = 10 ** (CEILING_DB / 20)
    args = ["ffmpeg", "-v", "error", "-y", "-i", src, "-af", f"volume={gain:.2f}dB,alimiter=limit={limit:.3f}:level=false"]
    if path.lower().endswith(".mp3"):
        args += ["-c:a", "libmp3lame", "-b:a", "192k"]
    tmp = path + ".tmp" + os.path.splitext(path)[1]
    subprocess.run(args + [tmp], check=True)
    os.replace(tmp, path)
    mark_levelled(path)
    print(f"  {os.path.relpath(path, PUBLIC):40s} {lufs:6.1f} -> {integrated_lufs(path):6.1f} LUFS")


def files_in(folder):
    if not os.path.isdir(folder):
        return []
    return sorted(os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith(AUDIO_EXT))


def project_voice(project):
    with open(os.path.join(PUBLIC, "projects", project, "shots.json"), encoding="utf8") as f:
        vo = json.load(f).get("voiceover")
    path = os.path.join(PUBLIC, "projects", project, vo) if vo else None
    return path if path and os.path.exists(path) else None


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("all", "sfx", "music", "voice", "report"):
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    project = sys.argv[2] if len(sys.argv) > 2 else None
    if cmd in ("all", "voice", "report") and not project:
        sys.exit(f"{cmd} needs a project name")
    dry = cmd == "report"

    if cmd in ("all", "voice", "report"):
        print("voice:")
        vo = project_voice(project)
        if vo:
            level_long(vo, dry)
        else:
            print("  (no voiceover file)")
    if cmd in ("all", "music", "report"):
        print("music:")
        for f in files_in(os.path.join(PUBLIC, "music")):
            level_long(f, dry)
    if cmd in ("all", "sfx", "report"):
        print("sfx:")
        folders = [os.path.join(PUBLIC, "sfx")]
        if project:
            folders.append(os.path.join(PUBLIC, "projects", project, "sfx"))
        else:
            folders += [os.path.join(PUBLIC, "projects", p, "sfx") for p in sorted(os.listdir(os.path.join(PUBLIC, "projects")))]
        for folder in folders:
            for f in files_in(folder):
                level_sfx(f, dry)


if __name__ == "__main__":
    main()
