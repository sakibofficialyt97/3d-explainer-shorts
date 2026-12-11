import React, { useMemo } from "react";
import { AbsoluteFill, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Brand, CaptionWord } from "./types";

const MAX_WORDS = 3;
const MAX_CHUNK_SECONDS = 1.6;

/** Group words into 1–3 word chunks that pop on screen one after another. */
const chunkWords = (words: CaptionWord[]) => {
  const chunks: CaptionWord[][] = [];
  let current: CaptionWord[] = [];
  for (const w of words) {
    const tooLong = current.length > 0 && w.end - current[0].start > MAX_CHUNK_SECONDS;
    const endsSentence = current.length > 0 && /[.,!?;:]$/.test(current[current.length - 1].text);
    if (current.length >= MAX_WORDS || tooLong || endsSentence) {
      chunks.push(current);
      current = [];
    }
    current.push(w);
  }
  if (current.length) chunks.push(current);
  return chunks;
};

export const Captions: React.FC<{ words: CaptionWord[]; brand: Brand }> = ({ words, brand }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const chunks = useMemo(() => chunkWords(words), [words]);

  const index = chunks.findIndex(
    (c, i) => t >= c[0].start && t < (chunks[i + 1]?.[0].start ?? c[c.length - 1].end + 0.3),
  );
  if (index === -1) return null;
  const chunk = chunks[index];

  const pop = spring({
    frame: frame - Math.round(chunk[0].start * fps),
    fps,
    config: { damping: 12, stiffness: 220, mass: 0.6 },
  });

  return (
    <AbsoluteFill style={{ justifyContent: "flex-start", alignItems: "center" }}>
      <div
        style={{
          position: "absolute",
          // Above the Shorts UI (title/buttons cover the bottom ~25%).
          top: "64%",
          width: "86%",
          // Flex-wrap so long chunks break onto two lines instead of running off-frame.
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          columnGap: "0.28em",
          transform: `scale(${0.7 + 0.3 * pop})`,
          fontFamily: brand.font,
          fontSize: 84,
          lineHeight: 1.05,
          textTransform: "uppercase",
          letterSpacing: 1,
        }}
      >
        {chunk.map((w, i) => {
          const active = t >= w.start && t < w.end;
          return (
            <span
              key={i}
              style={{
                color: active ? brand.captionHighlight : brand.captionColor,
                WebkitTextStroke: `14px ${brand.captionStroke}`,
                paintOrder: "stroke fill",
                textShadow: "0 8px 18px rgba(0,0,0,0.45)",
              }}
            >
              {w.text.replace(/[.,;:]$/, "")}
            </span>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
