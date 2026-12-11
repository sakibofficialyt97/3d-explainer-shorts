#!/usr/bin/env node
// Create a new video project from a plain script.
//   node tools/new_project.mjs ear-pop "Why Your Ears Pop On A Plane 😲" script.txt
//
// script.txt: one line per shot, in this form (type, camera and angle are optional):
//   macro | auto | 3/4 high | The narration sentence for this shot.
// camera: auto (house rules), action (fast action, camera nearly still) or a preset name.
// Timing is estimated at 2.4 words/second. Fix start/end once the real voiceover exists
// (or run tools/transcribe.py and adjust to the word timings).
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const WPS = 2.4;
const TYPES = ["wide", "medium", "close", "macro", "cross_section", "product"];
// Camera: "auto" (default) picks a move from studio/src/house-style.json; "action" = auto,
// but the shot is a fast action that must read, so the camera stays nearly still.
const MOVES = Object.keys(JSON.parse(readFileSync(new URL("../studio/src/house-style.json", import.meta.url), "utf8")).camera.presets);

const [slug, title, scriptFile] = process.argv.slice(2);
if (!slug || !title || !scriptFile) {
  console.error('Usage: node tools/new_project.mjs <slug> "<Title>" <script.txt>');
  process.exit(1);
}
if (!/^[a-z0-9-]+$/.test(slug)) {
  console.error("Slug: lowercase letters, digits and dashes only");
  process.exit(1);
}

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const dir = join(root, "studio", "public", "projects", slug);
if (existsSync(join(dir, "shots.json"))) {
  console.error(`${dir}/shots.json already exists`);
  process.exit(1);
}

const lines = readFileSync(scriptFile, "utf8").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
let t = 0;
const shots = lines.map((line, i) => {
  const parts = line.split("|").map((p) => p.trim());
  const vo = parts.pop();
  const type = TYPES.includes(parts[0]) ? parts[0] : i === 0 ? "medium" : "macro";
  const action = parts[1] === "action";
  const camera = MOVES.includes(parts[1]) ? parts[1] : "auto";
  const angle = parts[2] || "3/4";
  const words = vo.split(/\s+/).filter(Boolean).length;
  const dur = Math.max(1.2, +(words / WPS).toFixed(1));
  const shot = { id: i + 1, start: +t.toFixed(2), end: +(t + dur).toFixed(2), type, camera, ...(action ? { action: true } : {}), angle, asset: "", state: "", vo, note: "", sfx: [] };
  t += dur;
  return shot;
});

mkdirSync(join(dir, "sfx"), { recursive: true });
writeFileSync(
  join(dir, "shots.json"),
  JSON.stringify({ title, fps: 30, width: 1080, height: 1920, voiceover: "vo.wav", music: null, captions: true, brand: {}, shots }, null, 2) + "\n",
);
const words = shots.reduce((n, s) => n + s.vo.split(/\s+/).length, 0);
console.log(`Created ${dir}\\shots.json: ${shots.length} shots, ${words} words, ~${t.toFixed(1)} s`);
if (words < 55 || words > 80) console.log("Note: the format works best at 60–75 words (24–31 s).");
