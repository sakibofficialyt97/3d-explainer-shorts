import React from "react";
import { Composition, type CalculateMetadataFunction } from "remotion";
import { ShortVideo } from "./ShortVideo";
import { loadProject } from "./load-project";
import type { ResolvedProps } from "./types";

const calculateMetadata: CalculateMetadataFunction<ResolvedProps> = async ({ props }) => {
  const { data, resolved } = await loadProject(props.project);
  for (const w of resolved.warnings) console.warn(`[${props.project}] ${w}`);
  const lastEnd = Math.max(...resolved.shots.map((s) => s.fromFrame + s.durationInFrames));
  return {
    durationInFrames: Math.max(1, lastEnd),
    fps: data.fps,
    width: data.width,
    height: data.height,
    props: { ...props, resolved },
  };
};

export const RemotionRoot: React.FC = () => (
  <Composition
    id="Short"
    component={ShortVideo}
    // Placeholders; calculateMetadata replaces them from shots.json.
    durationInFrames={30}
    fps={30}
    width={1080}
    height={1920}
    defaultProps={{ project: "pilot-blister" } as ResolvedProps}
    calculateMetadata={calculateMetadata}
  />
);
