// Typed access to house-style.json: the mix levels and camera grammar every video follows.
// blender/pipeline.py implements the same camera rules in Python (keep the two in step).
import style from "./house-style.json";
import type { CameraMove, MixOverrides, ResolvedShot, Shot, SfxRole } from "./types";

type Move = Exclude<CameraMove, "auto">;

export interface CameraPreset {
  push?: number;
  arc?: number;
  tilt?: number;
  pan?: number;
  lensZoom?: number;
  hold?: number;
  duration?: number | null;
  ease?: "inOut" | "out" | "linear";
}

export const CAMERA_PRESETS = style.camera.presets as Record<Move, CameraPreset>;

export interface Outro {
  tailSec: number;
  fadeSec: number;
  fadeTo: string;
  sfx: string | null;
  sfxRole: SfxRole;
  sfxDelay: number;
}

export const OUTRO = style.outro as Outro;

export const dbToGain = (db: number) => Math.pow(10, db / 20);

export interface Mix {
  voiceDb: number;
  musicDb: number;
  masterSfxDb: number;
  roles: Record<SfxRole, number>;
  defaultRole: SfxRole;
  repeat: { windowSec: number; stepDb: number; maxDb: number; pitchJitter: number };
  maxCuesPerSecond: number;
}

export const mixFor = (overrides?: MixOverrides): Mix => {
  const m = style.mix;
  return {
    voiceDb: overrides?.voiceDb ?? m.voiceDb,
    musicDb: overrides?.musicDb ?? m.musicDb,
    masterSfxDb: overrides?.masterSfxDb ?? m.masterSfxDb,
    roles: { ...(m.roles as Record<SfxRole, number>), ...overrides?.roles },
    defaultRole: m.defaultRole as SfxRole,
    repeat: m.repeat,
    maxCuesPerSecond: m.maxCuesPerSecond,
  };
};

/** Resolve camera: "auto" from the house rules (first/last/action/by type, no repeats). */
export const resolveCameras = (shots: Shot[]): Move[] => {
  const rules = style.camera.auto;
  const out: Move[] = [];
  shots.forEach((shot, i) => {
    if (shot.camera !== "auto" && shot.camera in CAMERA_PRESETS) {
      out.push(shot.camera as Move);
      return;
    }
    const prev = out[i - 1];
    const options = (rules.byType as Record<string, string[]>)[shot.type] ?? ["push_in"];
    let pick: string;
    if (shot.action) pick = rules.action;
    else if (i === 0) pick = rules.first;
    else if (i === shots.length - 1 && !rules.lastSkipTypes.includes(shot.type)) pick = rules.last;
    else pick = options.find((o) => o !== prev) ?? options[0];
    out.push(pick as Move);
  });
  return out;
};

const easeFns = {
  linear: (p: number) => p,
  out: (p: number) => 1 - Math.pow(1 - p, 3),
  inOut: (p: number) => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2),
};

/** 0..1 progress of a shot's camera move at a local frame, honouring hold/duration/ease. */
export const moveProgress = (shot: ResolvedShot, frame: number, fps: number): number => {
  const preset = CAMERA_PRESETS[shot.camera] ?? {};
  const t = frame / fps;
  const hold = shot.cameraHold ?? preset.hold ?? 0;
  const total = shot.durationInFrames / fps;
  const duration = Math.max(0.01, (shot.cameraDuration ?? preset.duration ?? total - hold));
  const p = Math.min(1, Math.max(0, (t - hold) / duration));
  return easeFns[preset.ease ?? "inOut"](p);
};
