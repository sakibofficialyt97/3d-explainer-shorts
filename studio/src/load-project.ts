import { staticFile } from "remotion";
import { OUTRO, dbToGain, mixFor, resolveCameras } from "./house-style";
import type {
  Brand,
  CaptionWord,
  ProjectFile,
  ResolvedProps,
  ResolvedShot,
} from "./types";

export const DEFAULT_BRAND: Brand = {
  // Own look: teal studio void (deliberately not the competitor's sky blue).
  bgInner: "#4fd1c5",
  bgOuter: "#0f6f73",
  captionColor: "#ffffff",
  captionStroke: "#000000",
  captionHighlight: "#ffd23f",
  font: '"Arial Black", "Segoe UI Black", Impact, sans-serif',
};

export const pad4 = (n: number) => String(n).padStart(4, "0");
export const projectPath = (project: string, file: string) =>
  `projects/${project}/${file}`;
export const shotFolder = (id: number) =>
  `renders/shot${String(id).padStart(2, "0")}`;

const exists = async (path: string): Promise<boolean> => {
  try {
    const res = await fetch(staticFile(path), { method: "HEAD" });
    return res.ok;
  } catch {
    return false;
  }
};

const sfxPath = (project: string, file: string) =>
  file.startsWith("shared/")
    ? `sfx/${file.slice("shared/".length)}`
    : projectPath(project, `sfx/${file}`);

/** Spread each shot's narration words over the shot, weighted by word length. */
const captionsFromShots = (data: ProjectFile): CaptionWord[] => {
  const words: CaptionWord[] = [];
  for (const shot of data.shots) {
    const parts = (shot.vo ?? "").split(/\s+/).filter(Boolean);
    if (parts.length === 0) continue;
    const weights = parts.map((w) => w.length + 2);
    const total = weights.reduce((a, b) => a + b, 0);
    let t = shot.start;
    parts.forEach((w, i) => {
      const len = ((shot.end - shot.start) * weights[i]) / total;
      words.push({ text: w, start: t, end: t + len });
      t += len;
    });
  }
  return words;
};

export const loadProject = async (
  project: string,
): Promise<{ data: ProjectFile; resolved: NonNullable<ResolvedProps["resolved"]> }> => {
  const res = await fetch(staticFile(projectPath(project, "shots.json")));
  if (!res.ok) {
    throw new Error(
      `Could not load public/projects/${project}/shots.json (HTTP ${res.status})`,
    );
  }
  const data = (await res.json()) as ProjectFile;
  const warnings: string[] = [];
  const fps = data.fps;
  // Python's round(): halves go to the even number (430.5 -> 430). Math.round would give 431,
  // and a shot ending on a half frame would then ask for a PNG that Blender never rendered.
  const pyRound = (x: number) => {
    const f = Math.floor(x);
    return x - f === 0.5 ? (f % 2 === 0 ? f : f + 1) : Math.round(x);
  };

  const mix = mixFor(data.mix);
  const ordered = [...data.shots].sort((a, b) => a.start - b.start);
  const cameras = resolveCameras(ordered);
  // Absolute times of earlier cues per file, for the repeat rule.
  const seen = new Map<string, number[]>();
  const cueTimes: number[] = [];
  let cueIndex = 0;

  const shots: ResolvedShot[] = [];
  for (const [shotIndex, shot] of ordered.entries()) {
    // Must match blender/pipeline.py shot_frames(), which names the PNG files.
    const fromFrame = pyRound(shot.start * fps);
    const durationInFrames = pyRound(shot.end * fps) - fromFrame;
    if (durationInFrames <= 0) {
      warnings.push(`Shot ${shot.id}: end must be after start`);
      continue;
    }
    const firstFrame = projectPath(
      project,
      `${shotFolder(shot.id)}/${pad4(fromFrame + 1)}.png`,
    );
    const hasRender = await exists(firstFrame);
    if (!hasRender) warnings.push(`Shot ${shot.id}: no render yet, using placeholder`);

    const sfxResolved: ResolvedShot["sfxResolved"] = [];
    for (const cue of [...(shot.sfx ?? [])].sort((a, b) => a.at - b.at)) {
      const path = sfxPath(project, cue.file);
      if (!(await exists(path))) {
        warnings.push(`Shot ${shot.id}: SFX missing: ${path}`);
        continue;
      }
      const at = shot.start + cue.at;
      const role = cue.role ?? mix.defaultRole;
      // Repeats of the same sound close together get quieter and slightly re-pitched.
      const earlier = (seen.get(cue.file) ?? []).filter((t) => at - t <= mix.repeat.windowSec);
      const repeatDb = Math.max(mix.repeat.maxDb, earlier.length * mix.repeat.stepDb);
      seen.set(cue.file, [...(seen.get(cue.file) ?? []), at]);
      const jitter = earlier.length === 0 ? 0 : Math.sin(++cueIndex * 12.9898) * mix.repeat.pitchJitter;
      const db = (mix.roles[role] ?? mix.roles.action) + (cue.gainDb ?? 0) + mix.masterSfxDb + repeatDb;
      sfxResolved.push({
        fromFrame: fromFrame + Math.round(cue.at * fps),
        src: staticFile(path),
        volume: Math.min(1, dbToGain(db) * (cue.volume ?? 1)),
        playbackRate: 1 + jitter,
      });
      if (role !== "bed") cueTimes.push(at);
    }
    shots.push({ ...shot, camera: cameras[shotIndex], fromFrame, durationInFrames, hasRender, sfxResolved });
  }

  // Density check: the competitor stays around 1–2 SFX a second even in busy moments.
  cueTimes.sort((a, b) => a - b);
  for (let i = 0, j = 0; i < cueTimes.length; i++) {
    while (cueTimes[i] - cueTimes[j] >= 1) j++;
    if (i - j + 1 > mix.maxCuesPerSecond) {
      warnings.push(
        `SFX: ${i - j + 1} cues within 1 s around ${cueTimes[i].toFixed(2)}s (house max ${mix.maxCuesPerSecond}); drop some or make them "bed"`,
      );
      while (i + 1 < cueTimes.length && cueTimes[i + 1] - cueTimes[j] < 1) i++;
    }
  }

  let voiceoverSrc: string | null = null;
  if (data.voiceover) {
    const p = projectPath(project, data.voiceover);
    if (await exists(p)) voiceoverSrc = staticFile(p);
    else warnings.push(`Voiceover missing: ${p}`);
  }

  let music: { src: string; volume: number } | null = null;
  if (data.music?.file) {
    const p = data.music.file.startsWith("shared/")
      ? `music/${data.music.file.slice("shared/".length)}`
      : projectPath(project, data.music.file);
    if (await exists(p)) music = { src: staticFile(p), volume: data.music.volume ?? dbToGain(mix.musicDb) };
    else warnings.push(`Music missing: ${p}`);
  }

  let captions: CaptionWord[] = [];
  if (data.captions !== false) {
    // Prefer word timings from tools/transcribe.py (captions.json), else derive from shots.
    const capPath = projectPath(project, "captions.json");
    if (await exists(capPath)) {
      captions = (await (await fetch(staticFile(capPath))).json()) as CaptionWord[];
    } else {
      captions = captionsFromShots(data);
    }
  }

  // Soft ending (house-style.json "outro"): fade the last fadeSec, resolve sound after the last word.
  const o = { ...OUTRO, ...data.outro };
  const lastEnd = Math.max(...shots.map((s) => s.fromFrame + s.durationInFrames));
  const lastWord = captions.length > 0 ? captions[captions.length - 1].end : lastEnd / fps - OUTRO.tailSec;
  let outroSfx: { fromFrame: number; src: string; volume: number } | null = null;
  if (o.sfx) {
    const path = sfxPath(project, o.sfx);
    const fromFrame = Math.round((lastWord + o.sfxDelay) * fps);
    if (!(await exists(path))) warnings.push(`Outro SFX missing: ${path}`);
    else if (fromFrame < lastEnd - fps * 0.5)
      outroSfx = { fromFrame, src: staticFile(path), volume: Math.min(1, dbToGain((mix.roles[o.sfxRole] ?? mix.roles.detail) + mix.masterSfxDb)) };
  }
  if (lastEnd / fps - lastWord < 1.0)
    warnings.push(`Ending: only ${(lastEnd / fps - lastWord).toFixed(2)}s after the last word; re-run tools/voiceover.py or extend the last shot (house tail ${OUTRO.tailSec}s)`);

  return {
    data,
    resolved: {
      title: data.title,
      brand: { ...DEFAULT_BRAND, ...data.brand },
      shots,
      voiceoverSrc,
      voiceVolume: Math.min(1, dbToGain(mix.voiceDb)),
      music,
      captions,
      outro: { fadeFrames: Math.round(o.fadeSec * fps), fadeTo: o.fadeTo, sfx: outroSfx },
      warnings,
    },
  };
};
