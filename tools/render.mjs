#!/usr/bin/env node
// Render a project's final Short (or one still frame) with Remotion.
//   node tools/render.mjs pilot-blister
//   node tools/render.mjs pilot-blister --still 90      (frame 90 -> output/pilot-blister/pilot-blister-f90.png)
// Everything goes to output/<project>/ (the final MP4 too). Deleting output/ never harms a project.
import { spawnSync } from "node:child_process";
import { existsSync, lstatSync, mkdirSync, rmdirSync, symlinkSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const studio = join(root, "studio");
const args = process.argv.slice(2);
const project = args.find((a) => !a.startsWith("--") && !/^\d+$/.test(a));
if (!project) {
  console.error("Usage: node tools/render.mjs <project> [--still <frame>]");
  process.exit(1);
}
if (!existsSync(join(studio, "public", "projects", project, "shots.json"))) {
  console.error(`No studio/public/projects/${project}/shots.json`);
  process.exit(1);
}
const outDir = join(root, "output", project);
mkdirSync(join(outDir, "renders"), { recursive: true });

// studio/public/projects/<p>/renders -> junction to output/<p>/renders (Remotion forwards
// junctions into its bundle instead of copying gigabytes of frames).
const link = join(studio, "public", "projects", project, "renders");
let ok = false;
try {
  const st = lstatSync(link);
  if (st.isSymbolicLink()) {
    ok = existsSync(link);
    if (!ok) rmdirSync(link); // dangling: output/ was deleted
  } else if (st.isDirectory()) {
    console.error(`${link} is a real folder (old layout). Run the Blender render once (it moves the frames to output/) or move them by hand.`);
    process.exit(1);
  }
} catch {}
if (!ok) symlinkSync(join(outDir, "renders"), link, "junction");

// Props go through a file: JSON on the command line gets mangled by cmd.exe quoting.
writeFileSync(join(outDir, ".props.json"), JSON.stringify({ project }));
// Paths relative to studio/ (the cwd): the folder name has spaces, which shell quoting would split.
const rel = `../output/${project}`;
const props = `${rel}/.props.json`;

const stillIdx = args.indexOf("--still");
const cmd =
  stillIdx >= 0
    ? ["still", "Short", `${rel}/${project}-f${args[stillIdx + 1] ?? 0}.png`, `--frame=${args[stillIdx + 1] ?? 0}`]
    : ["render", "Short", `${rel}/${project}.mp4`];

const res = spawnSync("npx", ["remotion", ...cmd, `--props=${props}`], {
  cwd: studio,
  stdio: "inherit",
  shell: process.platform === "win32",
});
process.exit(res.status ?? 1);
