import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { CAMERA_PRESETS, moveProgress } from "./house-style";
import type { Brand, ResolvedShot } from "./types";

// Stand-in for a shot that Blender hasn't rendered yet: shows the shot card and
// mimics the planned camera move, so timing can be judged before any 3D work.

/** Mimic the shot's camera preset (house-style.json) in 2D. */
const cameraTransform = (shot: ResolvedShot, p: number): string => {
  const c = CAMERA_PRESETS[shot.camera] ?? {};
  const k = shot.cameraScale ?? 1;
  const push = (c.push ?? 0) * k;
  // Getting `push` closer shrinks the distance to (1 - push); apparent size grows by 1 / that.
  const scale = (1 / (1 - push * p)) * (1 + (c.lensZoom ?? 0) * k * p);
  const arc = (c.arc ?? 0) * k;
  const rotY = -arc / 2 + arc * p;
  const ty = -((c.tilt ?? 0) * k) * 1920 * (p - 0.5) * 2;
  const tx = -((c.pan ?? 0) * k) * 1080 * (p - 0.5) * 2;
  return `translate(${tx}px, ${ty}px) rotateY(${rotY}deg) scale(${scale})`;
};

export const Placeholder: React.FC<{ shot: ResolvedShot; brand: Brand }> = ({ shot, brand }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = moveProgress(shot, frame, fps);
  const isSection = shot.type === "cross_section";

  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", perspective: 1400 }}>
      <div style={{ transform: cameraTransform(shot, p), transformStyle: "preserve-3d" }}>
        {isSection ? (
          <div style={{ width: 640, borderRadius: 36, overflow: "hidden", boxShadow: "0 30px 80px rgba(0,0,0,0.35)" }}>
            <div style={{ height: 90, background: "#e8a987" }} />
            <div style={{ height: 230, background: "#d9737a" }} />
            <div style={{ height: 200, background: "#f3d36b" }} />
          </div>
        ) : (
          <div
            style={{
              width: 520,
              height: 520,
              borderRadius: "50%",
              background: "radial-gradient(circle at 35% 30%, #f6c7ad, #d98b6a 60%, #a95a45)",
              boxShadow: "0 40px 90px rgba(0,0,0,0.35)",
            }}
          />
        )}
      </div>

      <div
        style={{
          position: "absolute",
          top: 110,
          left: 60,
          right: 60,
          padding: "28px 34px",
          borderRadius: 24,
          background: "rgba(0,0,0,0.55)",
          color: "white",
          fontFamily: "Segoe UI, sans-serif",
          fontSize: 34,
          lineHeight: 1.35,
          border: `3px dashed ${brand.captionHighlight}`,
        }}
      >
        <div style={{ fontSize: 44, fontWeight: 800 }}>
          SHOT {shot.id} · {shot.type.toUpperCase()} · {shot.camera}
        </div>
        <div>
          {shot.start.toFixed(1)}s → {shot.end.toFixed(1)}s
          {shot.asset ? ` · asset: ${shot.asset}` : ""}
          {shot.state ? ` (${shot.state})` : ""}
        </div>
        {shot.note && <div style={{ opacity: 0.85, marginTop: 8 }}>{shot.note}</div>}
        <div style={{ opacity: 0.6, marginTop: 8, fontSize: 28 }}>PLACEHOLDER: not rendered in Blender yet</div>
      </div>
    </AbsoluteFill>
  );
};
