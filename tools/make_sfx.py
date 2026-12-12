"""
Synthesize the studio's basic sound-effect kit (royalty free: made from noise and sines).

    python tools/make_sfx.py

Writes 48 kHz mono WAVs to studio/public/sfx/, levelled to the house reference. Use them in shots.json as "shared/<name>.wav".
Replace any of them with library sounds later; the names are what shots.json refers to.
"""

import os
import wave

import numpy as np

from level_audio import level_sfx_array

SR = 48000
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "studio", "public", "sfx")
rng = np.random.default_rng(7)


def t(sec):
    return np.arange(int(SR * sec)) / SR


def env(n, attack, release, shape=2.0):
    """Attack/release envelope in seconds."""
    e = np.ones(n)
    a = max(1, int(attack * SR))
    r = max(1, int(release * SR))
    e[:a] = np.linspace(0, 1, a) ** shape
    e[-r:] *= np.linspace(1, 0, r) ** shape
    return e


def lowpass(x, cutoff):
    """One-pole low-pass; cutoff may be an array (time-varying)."""
    cutoff = np.broadcast_to(cutoff, x.shape)
    a = np.exp(-2 * np.pi * cutoff / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc = (1 - a[i]) * x[i] + a[i] * acc
        y[i] = acc
    return y


def highpass(x, cutoff):
    return x - lowpass(x, cutoff)


def save(name, x):
    # House reference (tools/level_audio.py): loudest 100 ms = -12 dBFS RMS, so the
    # mix levels in studio/src/house-style.json apply the same way to every sound.
    x, _ = level_sfx_array(x / (np.max(np.abs(x)) + 1e-9) * 0.5)
    pcm = (x * 32767).astype(np.int16)
    path = os.path.join(OUT, name)
    stale = os.path.join(OUT, "_orig", name)  # level_audio.py's backup of the old version
    if os.path.exists(stale):
        os.remove(stale)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(f"{name:18s} {len(x) / SR:.2f}s")


def whoosh(sec=0.7):
    n = len(t(sec))
    noise = rng.standard_normal(n)
    sweep = np.interp(np.arange(n), [0, n * 0.55, n], [300, 4200, 900])
    x = highpass(lowpass(noise, sweep), 120)
    return x * env(n, sec * 0.55, sec * 0.45, 1.6)


def needle_pierce(sec=0.28):
    tt = t(sec)
    n = len(tt)
    click = rng.standard_normal(n) * np.exp(-tt * 260)
    click = lowpass(highpass(click, 2000), 5000)
    squish = lowpass(rng.standard_normal(n), 900) * np.exp(-((tt - 0.06) / 0.05) ** 2) * 2.5
    body = np.sin(2 * np.pi * (180 - 400 * tt) * tt) * np.exp(-tt * 30) * 0.4
    return (click * 0.25 + squish + body) * env(n, 0.004, 0.08)


def thread_pull(sec=0.45):
    tt = t(sec)
    n = len(tt)
    grain = rng.standard_normal(n)
    # Friction: noise amplitude-modulated by fast irregular stick-slip pulses.
    rate = 55 + 40 * tt / sec
    pulses = (np.sin(2 * np.pi * np.cumsum(rate) / SR) > 0.6).astype(float)
    pulses = lowpass(pulses, 400)
    x = lowpass(highpass(grain, 1200), 4000) * (0.35 + pulses)
    return x * env(n, 0.04, 0.18)


def swell(sec=1.4):
    tt = t(sec)
    n = len(tt)
    wob = 1 + 0.25 * np.sin(2 * np.pi * 7 * tt)
    tone = np.sin(2 * np.pi * np.cumsum(70 + 50 * tt / sec * wob) / SR)
    squelch = lowpass(rng.standard_normal(n), 500 + 300 * np.sin(2 * np.pi * 3 * tt) ** 2)
    return (tone * 0.7 + squelch * 2.0) * env(n, 0.25, 0.5)


def bubbles(sec=2.6):
    n = len(t(sec))
    x = np.zeros(n)
    for _ in range(46):
        start = rng.uniform(0, sec - 0.12)
        f0 = rng.uniform(500, 1400) * (1 + start / sec * 0.6)
        dur = rng.uniform(0.03, 0.08)
        bt = t(dur)
        blip = np.sin(2 * np.pi * f0 * (1 + 2.5 * bt / dur) * bt) * np.exp(-bt / (dur * 0.35))
        i = int(start * SR)
        x[i:i + len(blip)] += blip * rng.uniform(0.3, 1.0)
    bed = lowpass(rng.standard_normal(n), 700) * 0.5
    return (x + bed) * env(n, 0.3, 0.6, 1.2)


def sub_thump(sec=0.7):
    tt = t(sec)
    f = 38 + 60 * np.exp(-tt * 18)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 6)
    air = lowpass(rng.standard_normal(len(tt)), 300) * np.exp(-tt * 20) * 0.6
    return x + air


def pop(sec=0.16):
    tt = t(sec)
    f = 900 * np.exp(-tt * 35) + 180
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 40)
    return x + highpass(rng.standard_normal(len(tt)), 3000) * np.exp(-tt * 400) * 0.4


def chime(sec=1.3):
    tt = t(sec)
    x = sum(a * np.sin(2 * np.pi * f * tt) * np.exp(-tt * d)
            for f, a, d in ((1318.5, 1.0, 4.0), (1975.5, 0.5, 5.5), (2637.0, 0.25, 7.0)))
    return x * env(len(tt), 0.005, 0.3)


def wet_slide(sec=0.6):
    """Soft, wet glide (a lens slipping over the eye): band-limited noise with a slow sweep."""
    tt = t(sec)
    n = len(tt)
    sweep = 500 + 900 * np.sin(np.pi * tt / sec)
    x = lowpass(highpass(rng.standard_normal(n), 250), sweep)
    smack = lowpass(rng.standard_normal(n), 700) * np.exp(-((tt - 0.05) / 0.03) ** 2) * 1.5
    return (x + smack) * env(n, 0.05, 0.3, 1.5)


def drip(sec=0.35):
    """Single water drop: falling-pitch blip plus a tiny splash."""
    tt = t(sec)
    f = 600 + 1400 * np.exp(-tt * 45)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 28)
    splash = lowpass(highpass(rng.standard_normal(len(tt)), 1500), 6000) * np.exp(-tt * 90) * 0.25
    return (x + splash) * env(len(tt), 0.002, 0.1)


def soft_bump(sec=0.4):
    """Muffled bump against a soft wall."""
    tt = t(sec)
    f = 90 + 120 * np.exp(-tt * 30)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 14)
    pad = lowpass(rng.standard_normal(len(tt)), 400) * np.exp(-tt * 35) * 0.8
    return (x + pad) * env(len(tt), 0.003, 0.15)


def shimmer(sec=1.3):
    """Airy glassy sweep for an x-ray / highlight reveal."""
    tt = t(sec)
    n = len(tt)
    x = sum(np.sin(2 * np.pi * f * tt + 3 * np.sin(2 * np.pi * 0.7 * tt)) * a
            for f, a in ((1760, 0.5), (2217, 0.35), (2637, 0.3), (3520, 0.15)))
    x *= 0.6 + 0.4 * np.sin(2 * np.pi * 9 * tt)
    air = lowpass(highpass(rng.standard_normal(n), 3000), 9000) * 0.6
    return (x * 0.5 + air) * env(n, sec * 0.45, sec * 0.5, 1.5)


def blink(sec=0.14):
    """Barely-there soft tick of an eyelid."""
    tt = t(sec)
    x = lowpass(rng.standard_normal(len(tt)), 1200) * np.exp(-tt * 45)
    return x * env(len(tt), 0.004, 0.06)


# ---- metal / machine kit (falling-elevator) ----
def metal_ring(tt, base, decay, partials=(1.0, 2.76, 5.40, 8.93)):
    """Inharmonic struck-metal partials (bar/bell-like)."""
    return sum(np.sin(2 * np.pi * base * r * tt) * np.exp(-tt * decay * (1 + 0.5 * i)) / (1 + i)
               for i, r in enumerate(partials))


def cable_snap(sec=1.4):
    """Steel cable parting: sharp crack, then a falling twang as the strand whips."""
    tt = t(sec)
    n = len(tt)
    crack = highpass(rng.standard_normal(n), 1800) * np.exp(-tt * 70) * 1.4
    f = 420 * np.exp(-tt * 1.8) + 90
    twang = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 3.5) * (1 + 0.4 * np.sin(2 * np.pi * 23 * tt))
    ring = metal_ring(tt, 310, 4.0) * 0.5
    return (crack + twang * 0.8 + ring) * env(n, 0.001, 0.4)


def metal_screech(sec=1.6):
    """Brake shoes grinding on a steel rail: squealing partials over gritty noise."""
    tt = t(sec)
    n = len(tt)
    wob = 1 + 0.03 * np.sin(2 * np.pi * 7 * tt)
    sq = sum(a * np.sin(2 * np.pi * np.cumsum(f * wob) / SR)
             for f, a in ((2150, 0.6), (3370, 0.35), (4810, 0.2)))
    grit = lowpass(highpass(rng.standard_normal(n), 900), 5000) * (0.6 + 0.4 * np.abs(np.sin(2 * np.pi * 31 * tt)))
    return (sq * 0.6 + grit) * env(n, 0.03, 0.5, 1.5)


def elevator_ding(sec=1.6):
    """Two-note lobby chime."""
    tt = t(sec)
    a = metal_ring(tt, 880, 2.2, (1.0, 2.0, 3.0)) * env(len(tt), 0.003, 0.4)
    b = np.zeros_like(tt)
    k = int(0.32 * SR)
    b[k:] = metal_ring(tt[: len(tt) - k], 698.5, 2.2, (1.0, 2.0, 3.0))
    return (a + b) * env(len(tt), 0.003, 0.4)


def crash(sec=1.5):
    """Heavy metal box hitting the pit: deep boom, clang and debris."""
    tt = t(sec)
    n = len(tt)
    f = 45 + 90 * np.exp(-tt * 15)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 3.5) * 1.3
    clang = metal_ring(tt, 190, 5.0) * 0.7
    debris = lowpass(rng.standard_normal(n), 2500) * np.exp(-tt * 6) * (0.5 + 0.5 * (rng.random(n) > 0.995))
    return (boom + clang + debris * 0.6) * env(n, 0.001, 0.5)


def fall_rumble(sec=3.0):
    """Rushing air and shaking cab while falling (bed)."""
    tt = t(sec)
    n = len(tt)
    rush = lowpass(highpass(rng.standard_normal(n), 120), 300 + 900 * tt / sec)
    shake = np.sin(2 * np.pi * 34 * tt) * (0.5 + 0.5 * np.sin(2 * np.pi * 5 * tt)) * 0.3
    return (rush + shake) * env(n, 0.3, 0.6, 1.2)


def governor_spin(sec=1.8):
    """Governor sheave spinning up until the trip clicks."""
    tt = t(sec)
    n = len(tt)
    rate = 6 + 34 * (tt / sec) ** 1.5
    clicks = (np.sin(2 * np.pi * np.cumsum(rate) / SR) > 0.97).astype(float)
    clicks = highpass(lowpass(clicks, 6000), 1500) * 3
    whirr = np.sin(2 * np.pi * np.cumsum(120 + 260 * tt / sec) / SR) * 0.25
    trip = np.zeros(n)
    k = int((sec - 0.25) * SR)
    trip[k:] = metal_ring(tt[: n - k], 1250, 25.0) * 1.2
    return (clicks + whirr + trip) * env(n, 0.05, 0.12)


METAL_KIT = {"cable_snap.wav": cable_snap, "metal_screech.wav": metal_screech, "elevator_ding.wav": elevator_ding,
             "crash.wav": crash, "fall_rumble.wav": fall_rumble, "governor_spin.wav": governor_spin}


def jet_hum(sec=4.0):
    """Airliner cabin at cruise: steady broadband air roar + a low engine drone (a bed under the voice)."""
    tt = t(sec)
    n = len(tt)
    roar = lowpass(rng.standard_normal(n), 900) * 0.9
    drone = (np.sin(2 * np.pi * 92 * tt) * 0.25 + np.sin(2 * np.pi * 184.6 * tt) * 0.1) * (1 + 0.1 * np.sin(2 * np.pi * 0.7 * tt))
    return (roar + drone) * env(n, 0.4, 0.8)


def cabin_chime(sec=1.8):
    """Two-tone seat-belt style chime: high then low soft bell."""
    tt = t(sec)
    n = len(tt)
    a = metal_ring(tt, 1046, 2.6, partials=(1.0, 2.0, 3.0)) * (tt < 0.5)
    tt2 = np.clip(tt - 0.45, 0, None)
    b = metal_ring(tt2, 784, 2.2, partials=(1.0, 2.0, 3.0)) * (tt >= 0.45)
    return (a + b) * 0.6 * env(n, 0.003, 0.3)


def air_hiss(sec=2.6):
    """Air pumped in through vents: rising filtered hiss."""
    tt = t(sec)
    n = len(tt)
    x = highpass(rng.standard_normal(n), 1500) * 0.5 + lowpass(rng.standard_normal(n), 600) * 0.3
    return x * env(n, 0.5, 0.7) * (0.6 + 0.4 * tt / sec)


def metal_creak(sec=1.3):
    """Aluminium skin straining: slow groaning creak with rough grain."""
    tt = t(sec)
    n = len(tt)
    f = 140 + 60 * np.sin(2 * np.pi * 0.8 * tt)
    grain = (np.sign(np.sin(2 * np.pi * 38 * tt + 3 * np.sin(2 * np.pi * 5 * tt))) * 0.5 + 0.5)
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * grain
    return lowpass(tone + 0.3 * rng.standard_normal(n), 2400) * 0.7 * env(n, 0.15, 0.4)


def metal_tick(sec=0.35):
    """A crack ticking forward: short dry snap with a tiny ring."""
    tt = t(sec)
    n = len(tt)
    snap = highpass(rng.standard_normal(n), 2500) * np.exp(-tt * 90)
    return (snap + metal_ring(tt, 2300, 18.0) * 0.3) * env(n, 0.0005, 0.1)


def metal_rip(sec=1.6):
    """Metal skin tearing open + air rushing out."""
    tt = t(sec)
    n = len(tt)
    tear = highpass(rng.standard_normal(n), 900) * (0.6 + 0.4 * np.sign(np.sin(2 * np.pi * 55 * tt))) * np.exp(-tt * 3.0)
    blast = lowpass(rng.standard_normal(n), 700) * np.exp(-tt * 1.6) * 1.1
    ring = metal_ring(tt, 520, 5.0) * 0.4
    return (tear + blast + ring) * env(n, 0.002, 0.5)


AIR_KIT = {"jet_hum.wav": jet_hum, "cabin_chime.wav": cabin_chime, "air_hiss.wav": air_hiss,
           "metal_creak.wav": metal_creak, "metal_tick.wav": metal_tick, "metal_rip.wav": metal_rip}


def winter_wind(sec=5.0):
    """Cold outdoor wind: slow gusting band-passed noise with a faint whistle."""
    tt = t(sec)
    n = len(tt)
    gust = 0.55 + 0.45 * np.sin(2 * np.pi * 0.35 * tt) * np.sin(2 * np.pi * 0.13 * tt + 1.0)
    air = highpass(lowpass(rng.standard_normal(n), 1400), 180) * gust
    whistle = np.sin(2 * np.pi * np.cumsum(820 + 120 * np.sin(2 * np.pi * 0.3 * tt)) / SR) * 0.05 * gust
    return (air + whistle) * env(n, 0.8, 1.0)


def door_slide(sec=0.9):
    """Glass balcony door rolling open on its track."""
    tt = t(sec)
    n = len(tt)
    roll = lowpass(rng.standard_normal(n), 500) * (1 + 0.5 * np.sin(2 * np.pi * 31 * tt))
    clunk = np.sin(2 * np.pi * 110 * tt) * np.exp(-np.clip(tt - 0.7, 0, None) * 25) * (tt > 0.7)
    return (roll * 0.8 + clunk * 0.6) * env(n, 0.05, 0.12)


def nerve_zap(sec=0.9):
    """Electric signal racing along a nerve: rising buzzy sweep."""
    tt = t(sec)
    n = len(tt)
    f = 300 + 1500 * (tt / sec) ** 1.5
    buzz = np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * 0.25
    return lowpass(buzz, 3500) * env(n, 0.02, 0.25)


def quill_rattle(sec=1.2):
    """Porcupine quills shaking: dense dry clicks."""
    tt = t(sec)
    n = len(tt)
    x = np.zeros(n)
    for _ in range(140):
        i = int(rng.uniform(0, 0.85) * n)
        k = np.arange(n - i)
        x[i:] += highpass(rng.standard_normal(min(400, n - i)), 3000).sum() * 0 + np.exp(-k / 90.0) * rng.uniform(-1, 1)
    x = highpass(x, 2000)
    return x / (np.abs(x).max() + 1e-9) * 0.8 * env(n, 0.01, 0.25)


SKIN_KIT = {"winter_wind.wav": winter_wind, "door_slide.wav": door_slide, "nerve_zap.wav": nerve_zap,
            "quill_rattle.wav": quill_rattle}


def wood_knock(tt, f0=900.0, decay=55.0):
    """One dry knock on hard wood."""
    body = np.sin(2 * np.pi * f0 * tt) * 0.6 + np.sin(2 * np.pi * f0 * 2.3 * tt) * 0.25
    click = highpass(rng.standard_normal(len(tt)), 2500) * np.exp(-tt * 400) * 0.5
    return (body * np.exp(-tt * decay) + click)


def peck_drum(sec=1.0, rate=17.0):
    """Woodpecker drumming: a fast roll of knocks that slows slightly at the end."""
    tt = t(sec)
    n = len(tt)
    x = np.zeros(n)
    k = 0.0
    while k < sec * 0.92:
        i = int(k * SR)
        seg = t(min(0.08, sec - k))
        hit = wood_knock(seg, rng.uniform(820, 980))
        x[i:i + len(hit)] += hit[:n - i] * rng.uniform(0.75, 1.0)
        k += 1.0 / (rate * (1.0 - 0.25 * (k / sec) ** 2))
    return x / (np.abs(x).max() + 1e-9) * 0.85


def peck_tap(sec=0.25):
    """A single slow-motion peck: knock plus a low body thump."""
    tt = t(sec)
    x = wood_knock(tt, 700.0, 30.0) + np.sin(2 * np.pi * 120 * tt) * np.exp(-tt * 22) * 0.7
    return x / (np.abs(x).max() + 1e-9) * 0.85


def head_bonk(sec=0.7):
    """A head hitting a tree trunk: dull thud, wood knock and a short low rumble."""
    tt = t(sec)
    thud = np.sin(2 * np.pi * np.cumsum(140 - 70 * tt / sec) / SR) * np.exp(-tt * 9)
    x = thud + wood_knock(tt, 420.0, 25.0) * 0.6 + lowpass(rng.standard_normal(len(tt)), 300) * np.exp(-tt * 6) * 0.5
    return x / (np.abs(x).max() + 1e-9) * 0.9


def forest_bed(sec=6.0):
    """Autumn forest morning: soft wind in leaves and a few distant bird chirps."""
    tt = t(sec)
    n = len(tt)
    leaves = highpass(lowpass(rng.standard_normal(n), 3000), 600) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.2 * tt) ** 2) * 0.25
    x = leaves
    for c in np.sort(rng.uniform(0.3, sec - 0.5, 6)):
        i = int(c * SR)
        seg = t(0.18)
        f = 3200 + 1200 * np.sin(2 * np.pi * 9 * seg)
        ch = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-seg * 14) * 0.12
        x[i:i + len(ch)] += ch[:n - i]
    return x * env(n, 0.8, 1.0)


def hammer_clink(sec=0.6):
    """Hammer striking a nail: bright metallic tink."""
    tt = t(sec)
    x = metal_ring(tt, 2400.0, 9.0) + highpass(rng.standard_normal(len(tt)), 4000) * np.exp(-tt * 300) * 0.4
    return x / (np.abs(x).max() + 1e-9) * 0.8


def brain_slosh(sec=0.6):
    """Soft wet squish of a brain hitting the inside of the skull."""
    tt = t(sec)
    x = lowpass(rng.standard_normal(len(tt)), 700) * np.exp(-tt * 7) + np.sin(2 * np.pi * 90 * tt) * np.exp(-tt * 12) * 0.6
    return x / (np.abs(x).max() + 1e-9) * 0.8


WOOD_KIT = {"peck_drum.wav": peck_drum, "peck_tap.wav": peck_tap, "head_bonk.wav": head_bonk,
            "forest_bed.wav": forest_bed, "hammer_clink.wav": hammer_clink, "brain_slosh.wav": brain_slosh}


def underwater_bed(sec=6.0):
    """Underwater ambience: deep muffled rumble with slow swells and faint distant clicks."""
    tt = t(sec)
    n = len(tt)
    rumble = lowpass(lowpass(rng.standard_normal(n), 220), 160) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.17 * tt) ** 2)
    x = rumble * 3.0
    for c in rng.uniform(0.2, sec - 0.2, 18):
        i = int(c * SR)
        seg = t(0.01)
        x[i:i + len(seg)] += highpass(rng.standard_normal(len(seg)), 2500)[:n - i] * 0.05
    return x * env(n, 1.0, 1.2)


def regulator_breath(sec=2.6):
    """Scuba breath: hissing inhale through the regulator, then a burbling exhale of bubbles."""
    n = len(t(sec))
    x = np.zeros(n)
    ni = int(SR * 0.9)
    inhale = highpass(lowpass(rng.standard_normal(ni), 5000), 1500) * env(ni, 0.35, 0.3, 1.4) * 0.5
    x[:ni] += inhale
    for _ in range(40):
        start = rng.uniform(1.1, sec - 0.15)
        f0 = rng.uniform(180, 520)
        dur = rng.uniform(0.04, 0.1)
        bt = t(dur)
        blip = np.sin(2 * np.pi * f0 * (1 + 1.8 * bt / dur) * bt) * np.exp(-bt / (dur * 0.4))
        i = int(start * SR)
        x[i:i + len(blip)] += blip[:n - i] * rng.uniform(0.3, 1.0)
    ne = n - int(SR * 1.05)
    x[-ne:] += lowpass(rng.standard_normal(ne), 400) * env(ne, 0.1, 0.6) * 0.8
    return x


def gauge_tick(sec=0.25):
    """Small dry needle tick of a pressure gauge."""
    tt = t(sec)
    return metal_ring(tt, 3100.0, 40.0) * 0.5 + highpass(rng.standard_normal(len(tt)), 3500) * np.exp(-tt * 500) * 0.5


def soda_pop(sec=1.8):
    """Cap twisted off a soda bottle: sharp gas pop followed by a fizzing hiss."""
    tt = t(sec)
    n = len(tt)
    burst = highpass(rng.standard_normal(n), 1200) * np.exp(-tt * 60)
    thump = np.sin(2 * np.pi * np.cumsum(500 * np.exp(-tt * 30) + 120) / SR) * np.exp(-tt * 30) * 0.6
    hiss = highpass(lowpass(rng.standard_normal(n), 9000), 2500) * np.exp(-tt * 1.6) * 0.35
    return burst + thump + hiss * env(n, 0.02, 0.6)


def fizz(sec=2.6):
    """Carbonated fizz: dense tiny crackles over a soft hiss."""
    n = len(t(sec))
    x = highpass(rng.standard_normal(n), 4000) * 0.08
    for _ in range(900):
        i = int(rng.uniform(0, sec - 0.01) * SR)
        bt = t(0.004)
        x[i:i + len(bt)] += np.sin(2 * np.pi * rng.uniform(2500, 7000) * bt) * np.exp(-bt * 1500) * rng.uniform(0.1, 0.6)
    return x * env(n, 0.05, 1.0, 1.2)


def joint_ache(sec=1.4):
    """Tense low ache: a dissonant throb with a grinding edge (pain)."""
    tt = t(sec)
    throb = (np.sin(2 * np.pi * 55 * tt) + np.sin(2 * np.pi * 58.3 * tt)) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * tt))
    grind = lowpass(rng.standard_normal(len(tt)), 900) * 0.6
    return (throb + grind) * env(len(tt), 0.08, 0.7)


DIVE_KIT = {"underwater_bed.wav": underwater_bed, "regulator_breath.wav": regulator_breath, "gauge_tick.wav": gauge_tick,
            "soda_pop.wav": soda_pop, "fizz.wav": fizz, "joint_ache.wav": joint_ache}


def savanna_bed(sec=6.0):
    """Evening savanna: warm dry wind in grass, a cicada shimmer and a few far-off bird calls."""
    tt = t(sec)
    n = len(tt)
    wind = highpass(lowpass(rng.standard_normal(n), 1800), 200) * (0.55 + 0.45 * np.sin(2 * np.pi * 0.13 * tt) ** 2) * 0.3
    cicada = highpass(rng.standard_normal(n), 6000) * (0.5 + 0.5 * np.sin(2 * np.pi * 38 * tt)) * 0.05
    x = wind + cicada
    for c in np.sort(rng.uniform(0.5, sec - 0.8, 4)):
        i = int(c * SR)
        seg = t(0.35)
        f = 1400 - 500 * seg / 0.35
        call = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * seg / 0.35) * 0.06
        x[i:i + len(call)] += call[:n - i]
    return x * env(n, 0.8, 1.0)


def water_lap(sec=1.6):
    """Animal lapping water: a few soft wet laps."""
    n = len(t(sec))
    x = np.zeros(n)
    for k in range(4):
        i = int((0.1 + k * 0.36) * SR)
        bt = t(0.16)
        lap = lowpass(rng.standard_normal(len(bt)), 1400) * np.sin(np.pi * bt / 0.16) ** 2
        lap += np.sin(2 * np.pi * (300 + 900 * bt / 0.16) * bt) * np.exp(-bt * 25) * 0.4
        x[i:i + len(bt)] += lap[:n - i]
    return x


def heart_beat(sec=1.0):
    """Deep, soft lub-dub of a big heart."""
    tt = t(sec)
    n = len(tt)
    x = np.zeros(n)
    for start, f, a in ((0.0, 52.0, 1.0), (0.24, 64.0, 0.7)):
        i = int(start * SR)
        bt = t(0.3)
        thump = np.sin(2 * np.pi * f * bt) * np.exp(-bt * 14) * a + lowpass(rng.standard_normal(len(bt)), 180) * np.exp(-bt * 20) * a * 0.5
        x[i:i + len(bt)] += thump[:n - i]
    return x


def valve_snap(sec=0.35):
    """Soft fleshy snap of a valve closing: a muted wet click."""
    tt = t(sec)
    return lowpass(rng.standard_normal(len(tt)), 1800) * np.exp(-tt * 45) + np.sin(2 * np.pi * 170 * tt) * np.exp(-tt * 30) * 0.5


def soak(sec=1.2):
    """Spongy soak: a pressure surge that softens into a damp hush."""
    tt = t(sec)
    n = len(tt)
    surge = lowpass(rng.standard_normal(n), 500 + 1500 * np.exp(-tt * 3)) * np.exp(-tt * 3.5)
    return surge * env(n, 0.06, 0.5)


SAVANNA_KIT = {"savanna_bed.wav": savanna_bed, "water_lap.wav": water_lap, "heart_beat.wav": heart_beat,
               "valve_snap.wav": valve_snap, "soak.wav": soak}


def jungle_bed(sec=6.0):
    """Humid rainforest: dense soft insects, dripping leaves and distant frogs."""
    tt = t(sec)
    n = len(tt)
    x = highpass(lowpass(rng.standard_normal(n), 4000), 900) * 0.12
    x += highpass(rng.standard_normal(n), 5000) * (0.5 + 0.5 * np.sin(2 * np.pi * 21 * tt)) * 0.04
    for c in rng.uniform(0.3, sec - 0.4, 10):
        i = int(c * SR)
        bt = t(0.08)
        frog = np.sin(2 * np.pi * 620 * bt) * np.sin(2 * np.pi * 35 * bt) * np.exp(-bt * 25) * 0.08
        x[i:i + len(bt)] += frog[:n - i]
    for c in rng.uniform(0.3, sec - 0.4, 5):
        i = int(c * SR)
        bt = t(0.12)
        d = np.sin(2 * np.pi * (1500 - 3000 * bt) * bt) * np.exp(-bt * 40) * 0.07
        x[i:i + len(bt)] += d[:n - i]
    return x * env(n, 0.8, 1.0)


def color_wash(sec=1.6):
    """Warm rising wash for a colour change: soft filtered noise swelling up with a glassy sheen."""
    tt = t(sec)
    n = len(tt)
    rise = lowpass(rng.standard_normal(n), 300 + 3000 * tt / sec) * np.sin(np.pi * tt / sec) ** 1.5
    sheen = sum(np.sin(2 * np.pi * f * tt) for f in (880, 1320, 1760)) * 0.04 * (tt / sec)
    return rise + sheen * env(n, 0.2, 0.5)


def crystal_tink(sec=1.0):
    """Tiny glassy crystal tinkles."""
    tt = t(sec)
    n = len(tt)
    x = np.zeros(n)
    for c in (0.0, 0.07, 0.16, 0.22, 0.35):
        i = int(c * SR)
        bt = t(0.5)
        f = rng.uniform(3000, 5200)
        ring = (np.sin(2 * np.pi * f * bt) + 0.4 * np.sin(2 * np.pi * f * 2.7 * bt)) * np.exp(-bt * 14) * rng.uniform(0.4, 1.0)
        x[i:i + len(bt)] += ring[:n - i]
    return x


def paint_squish(sec=0.8):
    """Thick paint squeezed out of a tube: a slow wet squelch."""
    tt = t(sec)
    n = len(tt)
    return lowpass(rng.standard_normal(n), 600 + 400 * np.sin(2 * np.pi * 3 * tt)) * env(n, 0.1, 0.35) + \
        np.sin(2 * np.pi * (120 + 60 * tt) * tt) * env(n, 0.1, 0.4) * 0.3


CHAMELEON_KIT = {"jungle_bed.wav": jungle_bed, "color_wash.wav": color_wash, "crystal_tink.wav": crystal_tink,
                 "paint_squish.wav": paint_squish}


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:   # only the named kit, e.g. `python tools/make_sfx.py metal`
        os.makedirs(OUT, exist_ok=True)
        kit = {"air": AIR_KIT, "skin": SKIN_KIT, "wood": WOOD_KIT, "dive": DIVE_KIT, "savanna": SAVANNA_KIT,
               "chameleon": CHAMELEON_KIT}.get(sys.argv[1], METAL_KIT)
        for name, fn in kit.items():
            save(name, fn())
        sys.exit(0)
    os.makedirs(OUT, exist_ok=True)
    save("whoosh.wav", whoosh())
    save("needle_pierce.wav", needle_pierce())
    save("thread_pull.wav", thread_pull())
    save("swell.wav", swell())
    save("bubbles.wav", bubbles())
    save("sub_thump.wav", sub_thump())
    save("pop.wav", pop())
    save("chime.wav", chime())
    save("wet_slide.wav", wet_slide())
    save("drip.wav", drip())
    save("soft_bump.wav", soft_bump())
    save("shimmer.wav", shimmer())
    save("blink.wav", blink())
