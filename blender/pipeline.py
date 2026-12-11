"""
Blender side of the explainer-shorts pipeline.

It reads the same shots.json that the Remotion editor uses, so camera cuts,
timing and asset states line up with the voiceover.

  BUILD  (creates the studio scene: lights, one camera per shot, camera moves,
          camera-bound timeline markers, assets from the library or placeholders)

    blender --background --python blender/pipeline.py -- build --project pilot-blister

  RENDER (renders every shot, or only some, to transparent PNG sequences in
          output/<project>/renders/shotNN/####.png; studio/public/projects/<project>/renders
          is a junction to that folder, so Remotion sees the frames)

    blender --background --python blender/pipeline.py -- render --project pilot-blister
    blender --background --python blender/pipeline.py -- render --project pilot-blister --shots 2,3 --engine eevee --scale 50

The render step opens blender/scenes/<project>.blend, so animate your assets in
that file between BUILD and RENDER. Run BUILD again only with --force: it
overwrites the scene.

Conventions
  * Frame numbering: frame 1 = 0.0 s. A shot covers frames
    round(start*fps)+1 .. round(end*fps). Remotion uses the same formula.
  * Background is transparent. The brand gradient is composited in Remotion,
    so every shot gets the exact same backdrop.
  * Assets: blender/assets/library.blend, one COLLECTION per asset name
    (e.g. "foot", "skin_section"). Missing assets get a placeholder.
  * States: if an object in the asset has a shape key named like shot.state,
    BUILD animates it 0 -> 1 over that shot.
"""

import argparse
import json
import math
import os
import sys

import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS_DIR = os.path.join(ROOT, "studio", "public", "projects")
# Everything generated (frames, previews, logs, final MP4s) lives in output/<project>/.
# Deleting output/ (or running CLEAN_OUTPUT.bat) never harms a project: only renders are lost,
# and the render command makes them again.
OUTPUT_DIR = os.path.join(ROOT, "output")


def output_dir(project, *parts):
    path = os.path.join(OUTPUT_DIR, project, *parts)
    os.makedirs(path, exist_ok=True)
    return path


def link_renders(project):
    """studio/public/projects/<p>/renders is a junction to output/<p>/renders, so Remotion
    reads the frames without copying them. Recreated whenever output/ was deleted."""
    target = output_dir(project, "renders")
    link = os.path.join(PROJECTS_DIR, project, "renders")
    try:
        is_junction = os.path.isjunction(link)
    except AttributeError:
        is_junction = False
    if is_junction or os.path.islink(link):
        if os.path.realpath(link) == os.path.realpath(target) and os.path.exists(link):
            return target
        os.unlink(link) if os.path.islink(link) else os.rmdir(link)
    elif os.path.isdir(link):
        # old layout: real folder inside public -> move its frames to output/ first
        import shutil
        for name in os.listdir(link):
            dst = os.path.join(target, name)
            if os.path.exists(dst):
                sys.exit(f"{dst} already exists; move {os.path.join(link, name)} by hand, then render again")
            shutil.move(os.path.join(link, name), dst)
        os.rmdir(link)  # empty now; never deletes frames
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(target, link)
    else:
        os.symlink(target, link, target_is_directory=True)
    return target


SCENES_DIR = os.path.join(ROOT, "blender", "scenes")
LIBRARY = os.path.join(ROOT, "blender", "assets", "library.blend")
# House style shared with Remotion: camera presets + the "auto" camera rules.
HOUSE_STYLE = os.path.join(ROOT, "studio", "src", "house-style.json")

# Shot type -> (lens mm, frame width in scene units at the subject, DoF f-stop or None).
# The camera distance is computed from the lens so the subject fills the vertical
# 9:16 frame the same way whatever the lens (subjects are modelled ~2 units wide).
SHOT_TYPES = {
    "wide": (28, 6.0, None),
    "medium": (50, 3.4, 4.0),
    "close": (85, 2.4, 2.8),
    "macro": (100, 1.5, 1.8),
    "cross_section": (70, 3.0, None),
    "product": (85, 2.8, 2.8),
}

# Studio look (key warm, fill cool, strong rim), matching the decode report.
LIGHTS = [
    # name, location, color, power (W), size
    ("KEY", (-3.0, -3.0, 3.5), (1.0, 0.9, 0.78), 450, 2.5),
    ("FILL", (3.5, -2.0, 1.2), (0.74, 0.85, 1.0), 90, 3.0),
    ("RIM", (0.5, 3.5, 3.0), (1.0, 1.0, 1.0), 700, 1.5),
]


# --------------------------------------------------------------------------- utils

def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(prog="pipeline.py")
    p.add_argument("command", choices=["build", "render"])
    p.add_argument("--project", required=True, help="folder name in studio/public/projects")
    p.add_argument("--shots", default="", help="comma list of shot ids to render, e.g. 1,3")
    p.add_argument("--engine", choices=["eevee", "cycles"], default="eevee")
    p.add_argument("--samples", type=int, default=0, help="0 = engine default for the preset")
    p.add_argument("--scale", type=int, default=100, help="resolution percentage (50 for previews)")
    p.add_argument("--force", action="store_true", help="BUILD: overwrite an existing scene")
    p.add_argument("--resume", action="store_true",
                   help="RENDER: skip frames already on disk (continue a stopped render)")
    p.add_argument("--still", type=int, default=0,
                   help="RENDER: only this frame, to output/<project>/previews/<project>_<frame>.png")
    return p.parse_args(argv)


def load_shots(project):
    path = os.path.join(PROJECTS_DIR, project, "shots.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data["shots"].sort(key=lambda s: s["start"])
    return data


def shot_frames(shot, fps):
    """Inclusive Blender frame range for a shot (frame 1 = 0.0 s).
    Python round() (half to even); studio/src/load-project.ts pyRound() mirrors it."""
    first = round(shot["start"] * fps) + 1
    last = round(shot["end"] * fps)
    return first, last


def set_input(node, names, value):
    """Set the first existing input (socket names differ between Blender versions)."""
    for n in names:
        if n in node.inputs:
            node.inputs[n].default_value = value
            return True
    return False


def ensure_nodes(block):
    """Node trees are always on from Blender 5.0; older versions need use_nodes."""
    if getattr(block, "node_tree", None) is None:
        block.use_nodes = True
    return block.node_tree


def eevee_engine_id():
    items = bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items.keys()
    for candidate in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        if candidate in items:
            return candidate
    return "CYCLES"


def link_to(collection, obj):
    for c in obj.users_collection:
        c.objects.unlink(obj)
    collection.objects.link(obj)


def get_collection(name, parent=None):
    col = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    parent = parent or bpy.context.scene.collection
    if col.name not in parent.children:
        parent.children.link(col)
    return col


# ----------------------------------------------------------------------- materials

def skin_material(name="SKIN", color=(0.78, 0.40, 0.27, 1.0)):
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    nt = ensure_nodes(mat)
    bsdf = nt.nodes.get("Principled BSDF")
    set_input(bsdf, ["Base Color"], color)
    set_input(bsdf, ["Subsurface Weight", "Subsurface"], 0.35)
    set_input(bsdf, ["Subsurface Radius"], (1.0, 0.35, 0.2))
    set_input(bsdf, ["Subsurface Scale"], 0.05)
    set_input(bsdf, ["Roughness"], 0.45)
    # Pores: fine noise into a bump.
    noise = nt.nodes.new("ShaderNodeTexNoise")
    set_input(noise, ["Scale"], 180.0)
    set_input(noise, ["Detail"], 6.0)
    bump = nt.nodes.new("ShaderNodeBump")
    set_input(bump, ["Strength"], 0.08)
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def flat_material(name, color, sss=0.2, roughness=0.5, emission=0.0):
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    bsdf = ensure_nodes(mat).nodes.get("Principled BSDF")
    set_input(bsdf, ["Base Color"], color)
    set_input(bsdf, ["Subsurface Weight", "Subsurface"], sss)
    set_input(bsdf, ["Roughness"], roughness)
    if emission:
        set_input(bsdf, ["Emission Color", "Emission"], color)
        set_input(bsdf, ["Emission Strength"], emission)
    return mat


# ------------------------------------------------------------------------- assets

def append_from_library(name, target):
    if not os.path.exists(LIBRARY):
        return None
    with bpy.data.libraries.load(LIBRARY, link=False) as (src, dst):
        if name not in src.collections:
            return None
        dst.collections = [name]
    col = dst.collections[0]
    if col.name not in target.children:
        target.children.link(col)
    return col


def placeholder_asset(name, shot_type, target):
    """Simple stand-in so the pipeline runs before real assets exist."""
    col = bpy.data.collections.new(name)
    target.children.link(col)
    if shot_type == "cross_section":
        layers = [
            ("EPIDERMIS", (0.80, 0.45, 0.30, 1), 0.18, 0.55),
            ("DERMIS", (0.72, 0.16, 0.20, 1), 0.55, 0.20),
            ("FAT", (0.95, 0.70, 0.12, 1), 0.70, -0.45),
        ]
        for lname, color, height, z in layers:
            bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, z))
            obj = bpy.context.active_object
            obj.name = f"{name}_{lname}"
            obj.scale = (2.4, 1.2, height)
            bpy.ops.object.transform_apply(scale=True)
            bevel = obj.modifiers.new("Bevel", "BEVEL")
            bevel.width = 0.04
            bevel.segments = 3
            obj.data.materials.append(flat_material(f"MAT_{lname}", color, sss=0.3))
            link_to(col, obj)
    else:
        bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, segments=64, ring_count=32)
        obj = bpy.context.active_object
        obj.name = f"{name}_PLACEHOLDER"
        obj.scale = (1.0, 0.8, 0.9)
        bpy.ops.object.shade_smooth()
        obj.data.materials.append(skin_material())
        link_to(col, obj)
    col["placeholder"] = True
    return col


def collection_objects(col):
    return list(col.all_objects)


def key_visibility(objs, visible_ranges, frame_end):
    """Show objects only during the given (first, last) frame ranges."""
    for obj in objs:
        frames = {1, frame_end + 1}
        for a, b in visible_ranges:
            frames.update({a, b + 1})
        for f in sorted(frames):
            vis = any(a <= f <= b for a, b in visible_ranges)
            obj.hide_render = not vis
            obj.hide_viewport = not vis
            obj.keyframe_insert("hide_render", frame=f)
            obj.keyframe_insert("hide_viewport", frame=f)
        if obj.animation_data and obj.animation_data.action:
            set_constant_interpolation(obj.animation_data.action)


def iter_fcurves(action):
    """F-curves of an action, for both legacy and slotted (Blender 4.4+) actions."""
    if hasattr(action, "fcurves") and len(getattr(action, "fcurves", [])):
        yield from action.fcurves
        return
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", []):
                yield from bag.fcurves


def set_constant_interpolation(action):
    for fc in iter_fcurves(action):
        if fc.data_path.startswith("hide"):
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"


def animate_state(col, state, first, last):
    for obj in collection_objects(col):
        keys = getattr(obj.data, "shape_keys", None) if obj.type == "MESH" else None
        if not keys or state not in keys.key_blocks:
            continue
        kb = keys.key_blocks[state]
        kb.value = 0.0
        kb.keyframe_insert("value", frame=first)
        kb.value = 1.0
        kb.keyframe_insert("value", frame=last)


# ----------------------------------------------------------------------- cameras

def camera_angles(angle_text):
    """Turn free text like '3/4 high', 'side', '45 high', 'front low' into (azimuth, elevation)."""
    t = (angle_text or "").lower()
    az = 0.0
    if "3/4" in t:
        az = 35.0
    if "side" in t or "profile" in t:
        az = 80.0
    el = 8.0
    if "high" in t or "45" in t:
        el = 38.0
    if "top" in t:
        el = 70.0
    if "low" in t:
        el = -8.0
    return math.radians(az), math.radians(el)


def place(cam, focus, distance, az, el):
    offset = Vector((
        distance * math.cos(el) * math.sin(az),
        -distance * math.cos(el) * math.cos(az),
        distance * math.sin(el),
    ))
    cam.location = focus.location + offset


_HOUSE_STYLE = None


def load_house_style():
    global _HOUSE_STYLE
    if _HOUSE_STYLE is None:
        with open(HOUSE_STYLE, encoding="utf8") as f:
            _HOUSE_STYLE = json.load(f)
    return _HOUSE_STYLE


EASES = {
    "linear": lambda p: p,
    "out": lambda p: 1 - (1 - p) ** 3,
    "inOut": lambda p: 4 * p ** 3 if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2,
}


def resolve_cameras(shots):
    """camera: "auto" -> a move from the house rules. Same logic as studio/src/house-style.ts."""
    style = load_house_style()["camera"]
    presets, rules = style["presets"], style["auto"]
    out = []
    for i, shot in enumerate(shots):
        move = shot.get("camera", "auto")
        if move != "auto" and move in presets:
            out.append(move)
            continue
        prev = out[-1] if out else None
        options = rules["byType"].get(shot["type"], ["push_in"])
        if shot.get("action"):
            pick = rules["action"]
        elif i == 0:
            pick = rules["first"]
        elif i == len(shots) - 1 and shot["type"] not in rules["lastSkipTypes"]:
            pick = rules["last"]
        else:
            pick = next((o for o in options if o != prev), options[0])
        out.append(pick)
    return out


def build_camera(shot, fps, focus, cams_col, move, lens=None, frame_width=None, az=None, el=None, fstop=None):
    """One camera for a shot. lens/frame_width/az/el/fstop (degrees for az, el) override the
    shot-type defaults, for scenes not modelled at the ~2-unit library scale (real-size humans)."""
    first, last = shot_frames(shot, fps)
    d_lens, d_width, d_fstop = SHOT_TYPES.get(shot["type"], SHOT_TYPES["medium"])
    lens = lens or d_lens
    frame_width = frame_width or d_width
    fstop = d_fstop if fstop is None else (fstop or None)
    r = bpy.context.scene.render
    # Sensor fit AUTO puts the 36 mm sensor on the longer (vertical) side of a 9:16 frame.
    sensor_h = 36.0 * r.resolution_x / r.resolution_y
    dist = (frame_width / 2.0) * lens / (sensor_h / 2.0)
    d_az, d_el = camera_angles(shot.get("angle"))
    az = d_az if az is None else math.radians(az)
    el = d_el if el is None else math.radians(el)

    data = bpy.data.cameras.new(f"CAM_S{shot['id']:02d}")
    cam = bpy.data.objects.new(data.name, data)
    cams_col.objects.link(cam)
    data.lens = lens
    data.sensor_width = 36
    data.clip_start = min(0.01, dist / 20)
    if fstop:
        data.dof.use_dof = True
        data.dof.focus_object = focus
        data.dof.aperture_fstop = fstop

    track = cam.constraints.new("TRACK_TO")
    track.target = focus
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    # Camera move from the house-style preset, evaluated per frame so hold, easing and
    # true arcs come out exactly as designed (studio/src/house-style.json -> camera).
    preset = load_house_style()["camera"]["presets"].get(move, {})
    k = float(shot.get("cameraScale", 1.0))
    push = preset.get("push", 0.0) * k
    arc = math.radians(preset.get("arc", 0.0) * k)
    tilt = preset.get("tilt", 0.0) * k
    pan = preset.get("pan", 0.0) * k
    lens_zoom = preset.get("lensZoom", 0.0) * k
    hold = shot.get("cameraHold", preset.get("hold", 0.0))
    total = (last - first + 1) / fps
    duration = max(0.01, shot.get("cameraDuration") or preset.get("duration") or (total - hold))
    ease = EASES[preset.get("ease", "inOut")]

    for frame in range(first, last + 1):
        t = (frame - first) / fps
        p = ease(min(1.0, max(0.0, (t - hold) / duration)))
        place(cam, focus, dist * (1.0 - push * p), az - arc / 2 + arc * p, el)
        cam.keyframe_insert("location", frame=frame)
        data.lens = lens * (1.0 + lens_zoom * p)
        data.keyframe_insert("lens", frame=frame)
        data.shift_x = pan * (2 * p - 1)
        data.shift_y = tilt * (2 * p - 1)
        data.keyframe_insert("shift_x", frame=frame)
        data.keyframe_insert("shift_y", frame=frame)
    for action in (cam.animation_data.action, data.animation_data.action):
        for fc in iter_fcurves(action):
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
    cam["move"] = move

    # Notes for the animator, visible in the camera's Custom Properties panel.
    for key in ("type", "camera", "angle", "asset", "state", "vo", "note"):
        if shot.get(key):
            cam[key] = str(shot[key])

    marker = bpy.context.scene.timeline_markers.new(f"S{shot['id']:02d}", frame=first)
    marker.camera = cam
    return cam


# ------------------------------------------------------------------------ build

def build(args):
    data = load_shots(args.project)
    fps = data["fps"]
    os.makedirs(SCENES_DIR, exist_ok=True)
    blend_path = os.path.join(SCENES_DIR, f"{args.project}.blend")
    if os.path.exists(blend_path) and not args.force:
        sys.exit(f"{blend_path} exists. It may hold your animation work. Use --force to rebuild it.")

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    scene.name = args.project
    scene.render.fps = fps
    scene.render.resolution_x = data["width"]
    scene.render.resolution_y = data["height"]
    frame_end = max(shot_frames(s, fps)[1] for s in data["shots"])
    scene.frame_start, scene.frame_end = 1, frame_end

    # Look: transparent film (backdrop comes from Remotion), AgX if available.
    scene.render.film_transparent = True
    for transform in ("AgX", "Filmic"):
        try:
            scene.view_settings.view_transform = transform
            break
        except TypeError:
            continue
    for look in ("AgX - Punchy", "Punchy", "AgX - Medium High Contrast", "Medium High Contrast"):
        try:
            scene.view_settings.look = look
            break
        except TypeError:
            continue

    # Neutral world for soft ambient light (never seen by the camera).
    world = bpy.data.worlds.new("STUDIO_WORLD")
    bg = ensure_nodes(world).nodes.get("Background")
    set_input(bg, ["Color"], (0.55, 0.62, 0.68, 1))
    set_input(bg, ["Strength"], 0.15)
    scene.world = world

    focus = bpy.data.objects.new("FOCUS", None)
    scene.collection.objects.link(focus)
    focus.empty_display_type = "SPHERE"
    focus.empty_display_size = 0.15

    lights_col = get_collection("STUDIO_LIGHTS")
    for name, loc, color, power, size in LIGHTS:
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = power
        ld.color = color
        ld.size = size
        lo = bpy.data.objects.new(name, ld)
        lights_col.objects.link(lo)
        lo.location = loc
        c = lo.constraints.new("TRACK_TO")
        c.target = focus
        c.track_axis = "TRACK_NEGATIVE_Z"
        c.up_axis = "UP_Y"

    assets_col = get_collection("ASSETS")
    usage = {}
    for shot in data["shots"]:
        if shot.get("asset"):
            usage.setdefault(shot["asset"], []).append(shot)
    for name, shots in usage.items():
        col = append_from_library(name, assets_col)
        if col is None:
            print(f"[pipeline] asset '{name}' not in library, adding placeholder")
            col = placeholder_asset(name, shots[0]["type"], assets_col)
        ranges = [shot_frames(s, fps) for s in shots]
        key_visibility(collection_objects(col), ranges, frame_end)
        for s in shots:
            if s.get("state"):
                animate_state(col, s["state"], *shot_frames(s, fps))

    cams_col = get_collection("CAMERAS")
    ordered = sorted(data["shots"], key=lambda s: s["start"])
    moves = resolve_cameras(ordered)
    cams = [build_camera(s, fps, focus, cams_col, m) for s, m in zip(ordered, moves)]
    for s, m in zip(ordered, moves):
        print(f"[pipeline] shot {s['id']}: {s['type']} / {m}")
    scene.camera = cams[0]
    scene["project"] = args.project

    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print(f"[pipeline] built {len(cams)} shots, {frame_end} frames -> {blend_path}")


# ----------------------------------------------------------------------- render

def configure_engine(scene, args):
    r = scene.render
    if args.engine == "cycles":
        r.engine = "CYCLES"
        scene.cycles.samples = args.samples or 96
        scene.cycles.use_denoising = True
        # Denoise on the GPU. Blender's default runs OpenImageDenoise on the CPU: ~5 s of a 7.5 s frame
        # (measured on the RTX 5070). Same OIDN network on the GPU = same look, 2.5-3.5x faster frames.
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        if hasattr(scene.cycles, "denoising_use_gpu"):
            scene.cycles.denoising_use_gpu = True
        r.use_persistent_data = True  # keep BVH/textures between frames: much faster animations
        # House speed settings (measured on the RTX 5070, diver-bends reef frame: 14 s -> 4.8 s, same look):
        # emissive meshes that are not meant as lamps (glows, caustic floors, water surfaces, sky domes stay)
        # must not be sampled as lights: with 100k+ emissive triangles in the light tree every path pays for it.
        c = scene.cycles
        c.max_bounces, c.diffuse_bounces, c.glossy_bounces = 6, 3, 3
        c.transmission_bounces, c.volume_bounces, c.transparent_max_bounces = 8, 0, 8
        c.caustics_reflective = c.caustics_refractive = False
        c.use_adaptive_sampling = True
        c.adaptive_threshold = 0.03
        for m in bpy.data.materials:
            mc = getattr(m, "cycles", None)
            if mc is not None and hasattr(mc, "emission_sampling") and "SKY" not in m.name.upper():
                mc.emission_sampling = "NONE"
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            for backend in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
                try:
                    prefs.compute_device_type = backend
                    prefs.get_devices()
                    if any(d.type == backend for d in prefs.devices):
                        # GPU only: the CPU must never join the render (hybrid CPU+GPU stalls the RTX)
                        for d in prefs.devices:
                            d.use = (d.type == backend)
                        scene.cycles.device = "GPU"
                        print(f"[pipeline] Cycles on GPU only ({backend}): "
                              f"{[d.name for d in prefs.devices if d.use]}", flush=True)
                        break
                except TypeError:
                    continue
        except KeyError:
            pass
    else:
        r.engine = eevee_engine_id()
        eevee = scene.eevee
        if hasattr(eevee, "taa_render_samples"):
            eevee.taa_render_samples = args.samples or 64

    r.resolution_percentage = args.scale
    r.film_transparent = True
    img = r.image_settings
    if hasattr(img, "media_type"):
        img.media_type = "IMAGE"
    img.file_format = "PNG"
    img.color_mode = "RGBA"
    img.color_depth = "8"
    img.compression = 15   # faster PNG writes, files still small
    r.use_file_extension = True


def render(args):
    data = load_shots(args.project)
    fps = data["fps"]
    blend_path = os.path.join(SCENES_DIR, f"{args.project}.blend")
    if not os.path.exists(blend_path):
        sys.exit(f"No scene at {blend_path}. Run the build command first.")
    bpy.ops.wm.open_mainfile(filepath=blend_path)
    scene = bpy.context.scene
    configure_engine(scene, args)

    if args.still:
        cam = next((bpy.data.objects.get(f"CAM_S{s['id']:02d}") for s in data["shots"]
                    if shot_frames(s, fps)[0] <= args.still <= shot_frames(s, fps)[1]), None)
        if cam:
            scene.camera = cam
        scene.frame_set(args.still)
        out = os.path.join(output_dir(args.project, "previews"), f"{args.project}_{args.still:04d}.png")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        scene.render.filepath = out
        bpy.ops.render.render(write_still=True, scene=scene.name)
        print(f"[pipeline] still -> {out}")
        return

    wanted = {int(x) for x in args.shots.split(",") if x.strip()} or None
    scene.render.use_overwrite = not args.resume
    out_root = link_renders(args.project)
    for shot in data["shots"]:
        if wanted and shot["id"] not in wanted:
            continue
        first, last = shot_frames(shot, fps)
        cam = bpy.data.objects.get(f"CAM_S{shot['id']:02d}")
        if cam is None:
            print(f"[pipeline] no camera for shot {shot['id']}, rebuild the scene")
            continue
        scene.camera = cam
        scene.frame_start, scene.frame_end = first, last
        folder = os.path.join(out_root, f"shot{shot['id']:02d}")
        os.makedirs(folder, exist_ok=True)
        scene.render.filepath = os.path.join(folder, "####")
        print(f"[pipeline] rendering shot {shot['id']} frames {first}-{last}")
        bpy.ops.render.render(animation=True, scene=scene.name)
    print("[pipeline] done")


if __name__ == "__main__":
    a = parse_args()
    build(a) if a.command == "build" else render(a)
