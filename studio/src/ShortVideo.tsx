import React from "react";
import {
  AbsoluteFill,
  Easing,
  Html5Audio,
  Img,
  Sequence,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { Captions } from "./Captions";
import { Placeholder } from "./Placeholder";
import { pad4, projectPath, shotFolder } from "./load-project";
import type { Brand, ResolvedProps, ResolvedShot } from "./types";

const StudioBackground: React.FC<{ brand: Brand }> = ({ brand }) => (
  <AbsoluteFill
    style={{
      background: `radial-gradient(circle at 50% 42%, ${brand.bgInner} 0%, ${brand.bgOuter} 78%)`,
    }}
  />
);

const ShotLayer: React.FC<{ project: string; shot: ResolvedShot; brand: Brand }> = ({
  project,
  shot,
  brand,
}) => {
  const frame = useCurrentFrame(); // local to the Sequence
  const zoom = interpolate(frame, [0, shot.durationInFrames], [1, 1 + (shot.postZoom ?? 0)], {
    easing: Easing.inOut(Easing.cubic),
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill style={{ transform: `scale(${zoom})` }}>
      {shot.hasRender ? (
        // Blender renders transparent PNGs named by global frame number (frame 1 = t 0).
        <Img
          src={staticFile(
            projectPath(project, `${shotFolder(shot.id)}/${pad4(shot.fromFrame + 1 + frame)}.png`),
          )}
          style={{ width: "100%", height: "100%", objectFit: "cover" }}
        />
      ) : (
        <Placeholder shot={shot} brand={brand} />
      )}
    </AbsoluteFill>
  );
};

export const ShortVideo: React.FC<ResolvedProps> = ({ project, resolved }) => {
  if (!resolved) return null;
  const { brand, shots, voiceoverSrc, voiceVolume, music, captions, outro } = resolved;
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  // Soft ending: everything on screen (and the music) eases out over the last fadeFrames.
  const fade = (f: number) =>
    interpolate(f, [durationInFrames - outro.fadeFrames, durationInFrames - 1], [1, 0], {
      easing: Easing.inOut(Easing.quad),
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    });

  return (
    <AbsoluteFill style={{ backgroundColor: outro.fadeTo }}>
    <AbsoluteFill style={{ backgroundColor: brand.bgOuter, opacity: fade(frame) }}>
      <StudioBackground brand={brand} />

      {/* Hard cuts only: each shot is its own Sequence, back to back. */}
      {shots.map((shot) => (
        <Sequence
          key={shot.id}
          from={shot.fromFrame}
          durationInFrames={shot.durationInFrames}
          name={`Shot ${shot.id} · ${shot.type}`}
        >
          <ShotLayer project={project} shot={shot} brand={brand} />
        </Sequence>
      ))}

      {captions.length > 0 && <Captions words={captions} brand={brand} />}
    </AbsoluteFill>

      {/* Levels come from house-style.json -> mix (voice leads; music and SFX sit well under it). */}
      {voiceoverSrc && <Html5Audio src={voiceoverSrc} volume={voiceVolume} name="Voiceover" />}
      {music && <Html5Audio src={music.src} volume={(f) => music.volume * fade(f)} loop name="Music" />}
      {outro.sfx && (
        <Sequence from={outro.sfx.fromFrame} name="Outro resolve">
          <Html5Audio src={outro.sfx.src} volume={outro.sfx.volume} />
        </Sequence>
      )}
      {shots.flatMap((shot) =>
        shot.sfxResolved.map((cue, i) => (
          <Sequence key={`${shot.id}-sfx-${i}`} from={cue.fromFrame} name={`SFX ${shot.id}.${i + 1}`}>
            <Html5Audio src={cue.src} volume={cue.volume} playbackRate={cue.playbackRate} />
          </Sequence>
        )),
      )}
    </AbsoluteFill>
  );
};
