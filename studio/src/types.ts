// Schema of a project's shots.json. Blender (blender/pipeline.py) reads the same file,
// so timing, cameras and assets stay in sync between the 3D renders and the edit.

export type ShotType =
  | "wide"
  | "medium"
  | "close"
  | "macro"
  | "cross_section"
  | "product";

/** Named moves; their numbers live in house-style.json -> camera.presets. */
export type CameraMove =
  | "auto"
  | "static"
  | "drift"
  | "hold_push"
  | "push_arc"
  | "push_tilt_up"
  | "push_tilt_down"
  | "reveal_pull_out"
  | "push_in"
  | "pull_out"
  | "slow_zoom"
  | "orbit"
  | "pan_left"
  | "pan_right"
  | "tilt_up"
  | "tilt_down";

export interface SfxCue {
  /** Seconds, relative to the start of the shot. */
  at: number;
  /** File in the project's sfx/ folder, or "shared/<name>" for studio/public/sfx/<name>. */
  file: string;
  /** Mix level from house-style.json -> mix.roles (default "action"). */
  role?: SfxRole;
  /** Fine trim in dB on top of the role, e.g. -3 or +2. */
  gainDb?: number;
  /** Legacy extra linear multiplier (default 1). Prefer role + gainDb. */
  volume?: number;
}

export type SfxRole = "hero" | "action" | "detail" | "transition" | "bed";

/** Per-project overrides of house-style.json -> mix (all values in dB). */
export interface MixOverrides {
  voiceDb?: number;
  musicDb?: number;
  masterSfxDb?: number;
  roles?: Partial<Record<SfxRole, number>>;
}

export interface Shot {
  id: number;
  /** Seconds on the voiceover timeline. */
  start: number;
  end: number;
  type: ShotType;
  /** A named move, or "auto" to pick one from the house-style rules. */
  camera: CameraMove;
  /** Multiplies the move's amount (push, arc, tilt), e.g. 0.5 = half as much. */
  cameraScale?: number;
  /** Seconds to wait / to move, overriding the camera preset's hold and duration. */
  cameraHold?: number;
  cameraDuration?: number;
  /** A fast action that must read clearly: "auto" keeps the camera nearly still. */
  action?: boolean;
  /** Free text for the animator, e.g. "3/4 high", "side profile". */
  angle?: string;
  /** Asset collection name in blender/assets/library.blend. */
  asset?: string;
  /** Which state of the asset (shape key / material preset) this shot shows. */
  state?: string;
  /** The narration line spoken during this shot (used for fallback captions). */
  vo?: string;
  /** Animator notes: what moves in this shot. */
  note?: string;
  /** Extra digital push-in applied in the edit, e.g. 0.04 = 4 %. */
  postZoom?: number;
  sfx?: SfxCue[];
}

export interface Brand {
  bgInner: string;
  bgOuter: string;
  captionColor: string;
  captionStroke: string;
  captionHighlight: string;
  font: string;
}

export interface ProjectFile {
  title: string;
  fps: number;
  width: number;
  height: number;
  /** File in the project folder, e.g. "vo.wav". */
  voiceover?: string | null;
  /** volume is a legacy linear override; normally the level comes from mix.musicDb. */
  music?: { file: string; volume?: number } | null;
  mix?: MixOverrides;
  captions?: boolean;
  brand?: Partial<Brand>;
  /** Overrides house-style.json "outro" (e.g. {"sfx": null} for no resolve sound). */
  outro?: { fadeSec?: number; fadeTo?: string; sfx?: string | null; sfxDelay?: number };
  shots: Shot[];
}

export interface CaptionWord {
  text: string;
  start: number;
  end: number;
}

/** What the composition receives after calculateMetadata has resolved files. */
export interface ResolvedShot extends Shot {
  fromFrame: number;
  durationInFrames: number;
  hasRender: boolean;
  /** The move after "auto" is resolved. */
  camera: Exclude<CameraMove, "auto">;
  sfxResolved: { fromFrame: number; src: string; volume: number; playbackRate: number }[];
}

export interface ShortProps {
  project: string;
  [key: string]: unknown;
}

export interface ResolvedProps extends ShortProps {
  resolved?: {
    title: string;
    brand: Brand;
    shots: ResolvedShot[];
    voiceoverSrc: string | null;
    voiceVolume: number;
    music: { src: string; volume: number } | null;
    captions: CaptionWord[];
    /** Soft ending: picture/captions/music fade over the last fadeFrames, plus a resolve sound. */
    outro: { fadeFrames: number; fadeTo: string; sfx: { fromFrame: number; src: string; volume: number } | null };
    warnings: string[];
  };
}
