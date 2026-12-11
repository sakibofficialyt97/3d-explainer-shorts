"""
Render several preview stills of a project in one Blender session (scene loads once).

    blender --background --python blender/preview_stills.py -- <project> <frame> [<frame> ...] [--scale 50] [--samples 32]

Each frame uses the camera of the shot it belongs to. Stills go to output/<project>/previews/<project>_<frame>.png
"""

import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline as P  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
project = argv[0]
scale = int(argv[argv.index("--scale") + 1]) if "--scale" in argv else 50
samples = int(argv[argv.index("--samples") + 1]) if "--samples" in argv else 32
frames = [int(a) for i, a in enumerate(argv[1:], 1) if a.isdigit() and argv[i - 1] not in ("--scale", "--samples")]


class Args:
    engine = "cycles"


Args.samples, Args.scale = samples, scale
data = P.load_shots(project)
fps = data["fps"]
bpy.ops.wm.open_mainfile(filepath=os.path.join(P.SCENES_DIR, f"{project}.blend"))
scene = bpy.context.scene
P.configure_engine(scene, Args)
out_dir = P.output_dir(project, "previews")
os.makedirs(out_dir, exist_ok=True)
for f in frames:
    shot = next((s for s in data["shots"] if P.shot_frames(s, fps)[0] <= f <= P.shot_frames(s, fps)[1]), None)
    if shot:
        scene.camera = bpy.data.objects.get(f"CAM_S{shot['id']:02d}") or scene.camera
    scene.frame_set(f)
    scene.render.filepath = os.path.join(out_dir, f"{project}_{f:04d}.png")
    bpy.ops.render.render(write_still=True, scene=scene.name)
    print(f"[preview] {scene.render.filepath}", flush=True)
