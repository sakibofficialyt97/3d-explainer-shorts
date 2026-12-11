"""
"Why A Bruise Changes Color 🤔" (original script and design).

    blender --background --python blender/projects/bruise_color.py

Builds blender/scenes/bruise-color.blend from studio/public/projects/bruise-color/shots.json:
  * Maya bangs her forearm on a table; a bruise blooms on her skin and ages purple -> green ->
    yellow -> gone (a mask mixed into her MPFB skin colour, so pores and SSS stay real)
  * a skin cross-section: the hit dents the skin, capillaries tear, red blood cells spill,
    macrophages crawl in and swallow them (shots 5-6)
  * one macrophage up close: the swallowed blood turns into red -> green -> yellow pigment
  * x-ray Maya: the yellow pigment travels to the liver, then kidneys -> bladder (shots 9-10)
Every beat is timed to the word timings in captions.json.
"""

import json
import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import characters as C  # noqa: E402
import pipeline as P  # noqa: E402
import scene_kit as K  # noqa: E402
from scene_kit import (blink, ease_all, empty, glow_material, key_bone_rot, key_glow, key_loc,  # noqa: E402
                       key_vis, link, pose_bone, principled, smooth_tube, uv_sphere)

PROJECT = "bruise-color"
DATA = json.load(open(os.path.join(P.PROJECTS_DIR, PROJECT, "shots.json"), encoding="utf-8"))
FPS = DATA["fps"]
SHOTS = {s["id"]: s for s in DATA["shots"]}
SR = lambda sid: P.shot_frames(SHOTS[sid], FPS)  # noqa: E731
F = lambda sec: round(sec * FPS) + 1  # noqa: E731  (absolute seconds -> frame, frame 1 = 0 s)
RNG = random.Random(7)

SEC_O = Vector((3.0, 0.0, 1.0))   # skin cross-section (top surface centre)
SEC_W, SEC_D = 0.80, 0.36         # block width (x) and depth (y); the cut face is at y = -SEC_D/2
FACE_Y = SEC_O.y - SEC_D / 2
CELL_O = Vector((6.0, 0.0, 1.0))  # macrophage close-up
VIEW = Vector((-0.45, -1.0, 0.6)).normalized()   # where the bruise is seen from (front-right, above)


# ------------------------------------------------------------------- node helpers

def sock(node, name, typ, out=False):
    socks = node.outputs if out else node.inputs
    return next(s for s in socks if s.name == name and s.type == typ)


def mix_rgb(nt, fac, a, b):
    """ShaderNodeMix in RGBA mode. fac/a/b: a socket or a constant."""
    m = nt.nodes.new("ShaderNodeMix")
    m.data_type = "RGBA"
    for target, val in ((m.inputs[0], fac), (sock(m, "A", "RGBA"), a), (sock(m, "B", "RGBA"), b)):
        if isinstance(val, bpy.types.NodeSocket):
            nt.links.new(val, target)
        else:
            target.default_value = val
    return sock(m, "Result", "RGBA", out=True)


def math_node(nt, op, a, b=None, clamp=False):
    m = nt.nodes.new("ShaderNodeMath")
    m.operation = op
    m.use_clamp = clamp
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, m.inputs[i])
        else:
            m.inputs[i].default_value = v
    return m.outputs[0]


def map_range(nt, src, f0, f1, t0, t1, smooth=True):
    m = nt.nodes.new("ShaderNodeMapRange")
    if smooth:
        m.interpolation_type = "SMOOTHSTEP"
    nt.links.new(src, m.inputs["Value"])
    m.inputs["From Min"].default_value, m.inputs["From Max"].default_value = f0, f1
    m.inputs["To Min"].default_value, m.inputs["To Max"].default_value = t0, t1
    return m.outputs["Result"]


def value_node(nt, name, v):
    n = nt.nodes.new("ShaderNodeValue")
    n.name = n.label = name
    n.outputs[0].default_value = v
    return n


def rgb_node(nt, name, c):
    n = nt.nodes.new("ShaderNodeRGB")
    n.name = n.label = name
    n.outputs[0].default_value = (*c, 1)
    return n


def key_value(node, frame, v):
    node.outputs[0].default_value = v
    node.outputs[0].keyframe_insert("default_value", frame=frame)


def key_rgb(node, frame, c):
    node.outputs[0].default_value = (*c, 1)
    node.outputs[0].keyframe_insert("default_value", frame=frame)


def radial_mask(nt, anchor, radii, distort=0.5, noise_scale=1.6):
    """0..1 distance field around an empty (its scale grows the mask): returns the length socket."""
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.object = anchor
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = tuple(1.0 / r for r in radii)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = noise_scale
    nz.inputs["Detail"].default_value = 3.0
    nt.links.new(mp.outputs[0], nz.inputs["Vector"])
    sub = nt.nodes.new("ShaderNodeVectorMath")
    sub.operation = "SUBTRACT"
    sub.inputs[1].default_value = (0.5, 0.5, 0.5)
    nt.links.new(nz.outputs["Color"], sub.inputs[0])
    sc = nt.nodes.new("ShaderNodeVectorMath")
    sc.operation = "SCALE"
    sc.inputs["Scale"].default_value = distort
    nt.links.new(sub.outputs[0], sc.inputs[0])
    add = nt.nodes.new("ShaderNodeVectorMath")
    add.operation = "ADD"
    nt.links.new(mp.outputs[0], add.inputs[0])
    nt.links.new(sc.outputs[0], add.inputs[1])
    ln = nt.nodes.new("ShaderNodeVectorMath")
    ln.operation = "LENGTH"
    nt.links.new(add.outputs[0], ln.inputs[0])
    return ln.outputs["Value"], mp


# ------------------------------------------------------------------------- bruise

def add_bruise(mat, anchor):
    """Mix a bruise into the MPFB skin group's colour (pores, SSS and gloss stay). Returns the
    nodes to animate: AMT (0..1), SIZE (mask radius scale), CORE and RIM colours."""
    nt = mat.node_tree
    length, mp = radial_mask(nt, anchor, (0.030, 0.020, 0.020), distort=0.4)
    size = value_node(nt, "BRUISE_SIZE", 1.0)
    r = math_node(nt, "DIVIDE", length, size.outputs[0])
    core = map_range(nt, r, 0.10, 1.1, 1.0, 0.0)
    rim = map_range(nt, r, 0.25, 0.85, 0.0, 1.0)
    nz2 = nt.nodes.new("ShaderNodeTexNoise")
    nz2.inputs["Scale"].default_value = 3.0
    nt.links.new(mp.outputs[0], nz2.inputs["Vector"])
    mottle = map_range(nt, nz2.outputs["Fac"], 0.3, 0.7, 0.86, 1.06, smooth=False)
    amt = value_node(nt, "BRUISE_AMT", 0.0)
    fac = math_node(nt, "MULTIPLY", math_node(nt, "MULTIPLY", core, mottle), amt.outputs[0], clamp=True)
    core_c = rgb_node(nt, "BRUISE_CORE", (0.40, 0.05, 0.07))
    rim_c = rgb_node(nt, "BRUISE_RIM", (0.45, 0.08, 0.08))
    col = mix_rgb(nt, rim, core_c.outputs[0], rim_c.outputs[0])
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(col, bsdf.inputs["Base Color"])
    P.set_input(bsdf, ["Roughness"], 0.5)
    P.set_input(bsdf, ["Subsurface Weight", "Subsurface"], 0.25)
    P.set_input(bsdf, ["Subsurface Radius"], (1.0, 0.3, 0.15))
    P.set_input(bsdf, ["Subsurface Scale"], 0.002)
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    src = out.inputs["Surface"].links[0].from_socket
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(math_node(nt, "MULTIPLY", fac, 1.0, clamp=True), mix.inputs[0])
    nt.links.new(src, mix.inputs[1])
    nt.links.new(bsdf.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return amt, size, core_c, rim_c


def masked_principled(name, color, mask_color, anchor, radii, rough=0.5, sss=0.0, extra=None):
    """Principled material whose base colour turns mask_color inside a growing blob around anchor."""
    m = principled(name, color, rough=rough, sss=sss)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    base = extra(nt) if extra else (*color, 1)
    length, _ = radial_mask(nt, anchor, radii, distort=0.45, noise_scale=2.2)
    blob = map_range(nt, length, 0.55, 1.0, 1.0, 0.0)
    amt = value_node(nt, f"{name}_AMT", 0.0)
    fac = math_node(nt, "MULTIPLY", blob, amt.outputs[0], clamp=True)
    nt.links.new(mix_rgb(nt, fac, base, (*mask_color, 1)), b.inputs["Base Color"])
    return m, amt


# ------------------------------------------------------------------------- meshes

def box(name, col, size, loc, mat, bevel=0.0):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    bm.to_mesh(me)
    bm.free()
    ob = link(bpy.data.objects.new(name, me), col)
    ob.location = loc
    me.materials.append(mat)
    if bevel:
        md = ob.modifiers.new("bevel", "BEVEL")
        md.width = bevel
        md.segments = 3
        md.limit_method = "ANGLE"
    return ob


def torus(name, col, mat, major=1.0, minor=0.05, seg=64, rs=12):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    rings = []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        c, s = math.cos(a), math.sin(a)
        row = []
        for j in range(rs):
            b = 2 * math.pi * j / rs
            r = major + minor * math.cos(b)
            row.append(bm.verts.new((r * c, r * s, minor * math.sin(b))))
        rings.append(row)
    for i in range(seg):
        for j in range(rs):
            bm.faces.new((rings[i][j], rings[(i + 1) % seg][j], rings[(i + 1) % seg][(j + 1) % rs], rings[i][(j + 1) % rs]))
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = link(bpy.data.objects.new(name, me), col)
    me.materials.append(mat)
    return ob


def grid_slab(name, col, x0, x1, y0, y1, z, thick, mat, nx=96, ny=24, dent=None):
    """Flat grid solidified downwards; dent=(depth, width, x) adds a shape key 'dent' (a groove along y)."""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    vs = [[bm.verts.new((x0 + (x1 - x0) * i / nx, y0 + (y1 - y0) * j / ny, z)) for j in range(ny + 1)] for i in range(nx + 1)]
    for i in range(nx):
        for j in range(ny):
            bm.faces.new((vs[i][j], vs[i + 1][j], vs[i + 1][j + 1], vs[i][j + 1]))
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = link(bpy.data.objects.new(name, me), col)
    me.materials.append(mat)
    sol = ob.modifiers.new("solid", "SOLIDIFY")
    sol.thickness = thick
    sol.offset = -1.0
    sol.use_even_offset = True
    if dent:
        depth, width, xc = dent
        ob.shape_key_add(name="Basis")
        k = ob.shape_key_add(name="dent")
        for i, d in enumerate(k.data):
            x = me.vertices[i].co.x - xc
            d.co.z -= depth * math.exp(-(x / width) ** 2)
    return ob


def key_shape(ob, frame, v, name="dent"):
    kb = ob.data.shape_keys.key_blocks[name]
    kb.value = v
    kb.keyframe_insert("value", frame=frame)


def rbc_mesh():
    """Red blood cell: a biconcave disc (thin centre, thick rim), radius 1."""
    me = bpy.data.meshes.new("RBC")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=1.0)
    for v in bm.verts:
        rho = min(1.0, math.hypot(v.co.x, v.co.y))
        v.co.z *= 0.24 + 0.62 * rho ** 2
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return me


def blob(name, col, loc, radius, mat, wobble_col, strength=0.22, noise=0.55):
    """Bumpy living cell: a sphere displaced by clouds that drift with an animated empty."""
    ob = uv_sphere(name, col, loc, 1.0, mat, segs=64, rings=32)
    ob.scale = (radius, radius, radius)
    tex = bpy.data.textures.new(f"{name}_TEX", "CLOUDS")
    tex.noise_scale = noise
    drv = empty(f"{name}_WOBBLE", (0, 0, 0), wobble_col, 0.01)
    drv.parent = ob
    md = ob.modifiers.new("bumps", "DISPLACE")
    md.texture = tex
    md.texture_coords = "OBJECT"
    md.texture_coords_object = drv
    md.strength = strength
    md.mid_level = 0.5
    ob.modifiers.new("smooth", "SUBSURF").levels = 1
    return ob, drv


def cell_material(name, color, center_alpha=0.22, edge_alpha=0.95):
    m = principled(name, color, rough=0.35, sss=0.25, coat=0.3)
    nt = m.node_tree
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    nt.links.new(map_range(nt, lw.outputs["Facing"], 0.0, 1.0, center_alpha, edge_alpha), nt.nodes["Principled BSDF"].inputs["Alpha"])
    return m


def catmull(pts, n=80):
    """Smooth path through pts, resampled by arc length to n points."""
    dense = []
    ext = [pts[0] * 2 - pts[1]] + list(pts) + [pts[-1] * 2 - pts[-2]]
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for k in range(20):
            t = k / 20
            dense.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                                + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    dense.append(pts[-1].copy())
    acc = [0.0]
    for a, b in zip(dense, dense[1:]):
        acc.append(acc[-1] + (b - a).length)
    out = []
    for i in range(n):
        s = acc[-1] * i / (n - 1)
        j = max(0, min(len(acc) - 2, next((k for k in range(len(acc) - 1) if acc[k + 1] >= s), len(acc) - 2)))
        t = (s - acc[j]) / max(1e-9, acc[j + 1] - acc[j])
        out.append(dense[j].lerp(dense[j + 1], t))
    return out


def run_path(ob, path, f0, f1, jitter=0.0, step=2):
    """Key ob along a resampled path from frame f0 to f1 (smoothstep speed)."""
    off = Vector((RNG.uniform(-1, 1), RNG.uniform(-1, 1), RNG.uniform(-1, 1))) * jitter
    frames = list(range(f0, f1, step)) + [f1]
    for f in frames:
        u = (f - f0) / max(1, f1 - f0)
        u = u * u * (3 - 2 * u)
        x = u * (len(path) - 1)
        i = min(len(path) - 2, int(x))
        p = path[i].lerp(path[i + 1], x - i) + off * math.sin(math.pi * u)
        key_loc(ob, f, p)


# ------------------------------------------------------------------- materials

def wood_material():
    m = principled("WOOD", (0.3, 0.15, 0.07), rough=0.55)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0, 7.0, 7.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "Y"
    wave.inputs["Scale"].default_value = 2.2
    wave.inputs["Distortion"].default_value = 7.0
    wave.inputs["Detail"].default_value = 4.0
    nt.links.new(mp.outputs[0], wave.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.16, 0.07, 0.03, 1)
    ramp.color_ramp.elements[1].color = (0.36, 0.17, 0.08, 1)
    nt.links.new(wave.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    return m


def fat_base(nt):
    tc = nt.nodes.new("ShaderNodeTexCoord")
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "DISTANCE_TO_EDGE"
    vor.inputs["Scale"].default_value = 11.0
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    edge = map_range(nt, vor.outputs["Distance"], 0.0, 0.07, 1.0, 0.0)
    return mix_rgb(nt, edge, (1.0, 0.82, 0.38, 1), (0.82, 0.55, 0.20, 1))


def muscle_base(nt):
    tc = nt.nodes.new("ShaderNodeTexCoord")
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "Z"
    wave.inputs["Scale"].default_value = 22.0
    wave.inputs["Distortion"].default_value = 1.5
    nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])
    return mix_rgb(nt, wave.outputs["Fac"], (0.46, 0.07, 0.09, 1), (0.66, 0.13, 0.15, 1))


# ------------------------------------------------------------------------- scenes

def area_lights(name, col, target, specs):
    objs = []
    for nm, off, color, power, size in specs:
        ld = bpy.data.lights.new(f"{name}_{nm}", "AREA")
        ld.energy, ld.color, ld.size = power, color, size
        lo = link(bpy.data.objects.new(ld.name, ld), col)
        lo.location = target + Vector(off)
        lo.rotation_euler = (target - lo.location).to_track_quat("-Z", "Y").to_euler()
        objs.append(lo)
    return objs


def camera(sid, focus_loc, lens, frame_width, az, el, fstop=0):
    col = P.get_collection("CAMERAS")
    focus = empty(f"FOCUS_S{sid:02d}", focus_loc, col, 0.005)
    return P.build_camera(SHOTS[sid], FPS, focus, col, MOVES[sid], lens=lens, frame_width=frame_width,
                          az=az, el=el, fstop=fstop)


MOVES = {}


def az_el(v):
    return math.degrees(math.atan2(v.x, -v.y)), math.degrees(math.asin(max(-1, min(1, v.z))))


def main():
    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    scene.name = PROJECT
    scene.render.fps = FPS
    scene.render.resolution_x, scene.render.resolution_y = DATA["width"], DATA["height"]
    frame_end = max(SR(s)[1] for s in SHOTS)
    scene.frame_start, scene.frame_end = 1, frame_end
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Punchy"
    except TypeError:
        pass
    world = bpy.data.worlds.new("STUDIO_WORLD")
    bg = P.ensure_nodes(world).nodes.get("Background")
    P.set_input(bg, ["Color"], (0.45, 0.62, 0.64, 1))
    P.set_input(bg, ["Strength"], 0.35)
    scene.world = world
    ordered = sorted(DATA["shots"], key=lambda s: s["start"])
    for s, m in zip(ordered, P.resolve_cameras(ordered)):
        MOVES[s["id"]] = m

    maya_shots = [(1, SR(4)[1]), (SR(9)[0], frame_end)]
    studio = area_lights("STUDIO", P.get_collection("STUDIO_LIGHTS"), Vector((-0.08, -0.15, 1.2)),
                         [("KEY", (-0.9, -1.1, 0.9), (1.0, 0.9, 0.8), 130, 0.9),
                          ("FILL", (1.1, -0.8, 0.1), (0.75, 0.86, 1.0), 35, 1.0),
                          ("RIM", (0.5, 1.1, 0.7), (1.0, 1.0, 1.0), 170, 0.7),
                          ("RIM2", (-0.8, 0.9, 0.3), (0.85, 0.95, 1.0), 80, 0.7)])
    key_vis(studio, maya_shots, frame_end)
    rig = P.get_collection("RIG")

    # ----------------------------------------------------------------- Maya
    maya_col = C.append_character("maya", P.get_collection("CHARACTERS"))
    objs = C.objects_of(maya_col)
    arm = objs["maya"]
    K.tune_maya(objs)
    for nm in ("maya.teeth_base", "maya.tongue01"):
        objs[nm].hide_render = True
    key_bone_rot(arm, "upperarm01.L", 1, (0, 0, math.radians(-28)))

    tgt = empty("IK_HAND_R", (-0.25, -0.07, 0.86), rig)
    pole = empty("POLE_R", (-0.40, 0.30, 0.70), rig)
    ik = arm.pose.bones["lowerarm02.R"].constraints.new("IK")
    ik.target, ik.pole_target = tgt, pole
    ik.pole_angle = math.radians(-90)
    ik.chain_count = 4
    for f in range(1, 6):
        for j in (1, 2, 3):
            pose_bone(arm, f"finger{f}-{j}.R").rotation_euler = (math.radians(22 if f > 1 else 10), 0, 0)

    REST = Vector((-0.25, -0.07, 0.86))
    LOOK = Vector((-0.04, -0.33, 1.05))
    IMPACT = Vector((-0.23, -0.27, 0.96))
    hand_keys = [(0.0, REST), (0.35, REST + Vector((-0.01, -0.03, 0.03))), (0.80, Vector((-0.25, -0.22, 1.13))),
                 (1.00, IMPACT), (1.10, IMPACT + Vector((0.004, 0.01, 0.035))), (1.35, IMPACT + Vector((0.01, 0.02, 0.02))),
                 (1.9, Vector((-0.15, -0.22, 0.99))), (2.6, LOOK), (8.5, LOOK + Vector((0.008, -0.006, 0.01))),
                 (13.56, LOOK + Vector((0.012, -0.01, 0.012)))]
    for sec, p in hand_keys:
        key_loc(tgt, F(sec), p)
    key_loc(tgt, SR(9)[0], REST)
    ease_all(tgt)

    def posed(bone, tail=False):
        pb = arm.pose.bones[bone]
        return arm.matrix_world @ (pb.tail if tail else pb.head)

    # Table: its near edge runs under the middle of the forearm at the impact frame.
    scene.frame_set(F(1.0))
    bpy.context.view_layer.update()
    elbow, wrist = posed("lowerarm01.R"), posed("lowerarm02.R", tail=True)
    mid = posed("lowerarm02.R")
    d = wrist - elbow
    d_h = Vector((d.x, d.y, 0)).normalized()
    top_z = mid.z - 0.027
    props = P.get_collection("PROPS")
    wood = wood_material()
    tbl = empty("TABLE", Vector((mid.x, mid.y, top_z)), props, 0.05)
    tbl.rotation_euler = (0, 0, math.atan2(d_h.y, d_h.x))
    parts = [box("TABLE_TOP", props, (0.7, 1.0, 0.045), (0.35, 0.0, -0.0225), wood, bevel=0.008)]
    for lx, ly in ((0.06, -0.44), (0.64, -0.44), (0.06, 0.44), (0.64, 0.44)):
        h = top_z - 0.045
        parts.append(box(f"TABLE_LEG_{len(parts)}", props, (0.05, 0.05, h), (lx, ly, -0.045 - h / 2), wood, bevel=0.004))
    for p in parts:
        p.parent = tbl
    key_vis(parts, [(1, SR(4)[1])], frame_end)

    # Face: wince at the hit, then look down at the arm.
    head_pb = pose_bone(arm, "head")

    def eye_dir():
        bpy.context.view_layer.update()
        pb = arm.pose.bones["eye.R"]
        return (arm.matrix_world @ pb.tail - arm.matrix_world @ pb.head).normalized()
    head_pb.rotation_euler = (0, 0, 0)
    e0 = eye_dir()
    head_pb.rotation_euler = (math.radians(10), 0, 0)
    pitch_down = 1 if eye_dir().z < e0.z else -1
    head_pb.rotation_euler = (0, math.radians(10), 0)
    yaw_right = 1 if eye_dir().x < e0.x else -1
    head_pb.rotation_euler = (0, 0, 0)

    def head(frame, down, right):
        key_bone_rot(arm, "head", frame, (math.radians(down) * pitch_down, math.radians(right) * yaw_right, 0))
        key_bone_rot(arm, "neck02", frame, (math.radians(down * 0.4) * pitch_down, math.radians(right * 0.4) * yaw_right, 0))

    def eyes(frame, down, right=0.0):
        for s in ("L", "R"):
            key_bone_rot(arm, f"eye.{s}", frame, (math.radians(-down), 0, math.radians(-right)))
    head(1, 0, 0)
    eyes(1, 0)
    head(F(0.9), 0, 2)
    head(F(1.12), 8, 12)
    blink(arm, F(1.02), close_frames=2, hold=9)
    head(F(2.3), 14, 12)
    eyes(F(2.0), 4)
    eyes(F(2.6), 18, 4)
    head(F(10.0), 16, 13)
    blink(arm, F(9.4))
    blink(arm, F(12.9))
    head(SR(9)[0] - 1, 16, 13)
    head(SR(9)[0], 0, 0)
    eyes(SR(9)[0] - 1, 18, 4)
    eyes(SR(9)[0], 0)
    ease_all(arm)

    # ------------------------------------------------------------- the bruise
    scene.frame_set(F(3.0))
    bpy.context.view_layer.update()
    elbow, wrist = posed("lowerarm01.R"), posed("lowerarm02.R", tail=True)
    mid = elbow.lerp(wrist, 0.55)
    fdir = (wrist - elbow).normalized()
    side = (VIEW - fdir * VIEW.dot(fdir)).normalized()
    body = objs["maya.body"]
    dg = bpy.context.evaluated_depsgraph_get()
    inv = body.matrix_world.inverted()
    o_loc = inv @ (mid + side * 0.15)
    hit, h_loc, h_nrm, _ = body.ray_cast(o_loc, (inv.to_3x3() @ -side).normalized(), depsgraph=dg)
    if not hit:
        sys.exit("bruise raycast missed the forearm")
    spot = body.matrix_world @ h_loc
    nrm = (body.matrix_world.to_3x3() @ h_nrm).normalized()
    ay = nrm.cross(fdir).normalized()
    ax = ay.cross(nrm).normalized()
    anchor = empty("BRUISE_ANCHOR", spot, rig, 0.01)
    anchor.parent = arm
    anchor.parent_type = "BONE"
    anchor.parent_bone = "lowerarm02.R"
    bpy.context.view_layer.update()
    anchor.matrix_world = Matrix.Translation(spot) @ Matrix((ax, ay, nrm)).transposed().to_4x4()
    bpy.context.view_layer.update()
    print(f"[bruise] spot {tuple(round(v, 3) for v in spot)} normal {tuple(round(v, 2) for v in nrm)}")

    amt, size, core, rim = add_bruise(body.data.materials[0], anchor)
    stages = [  # (seconds, amount, size, core, rim)
        (0.0, 0.0, 0.4, (0.36, 0.04, 0.06), (0.42, 0.07, 0.07)),
        (2.45, 0.0, 0.4, (0.40, 0.05, 0.07), (0.45, 0.08, 0.08)),
        (3.0, 0.6, 0.75, (0.36, 0.04, 0.07), (0.42, 0.07, 0.08)),
        (3.7, 0.9, 1.0, (0.10, 0.02, 0.09), (0.26, 0.04, 0.10)),
        (4.41, 1.0, 1.0, (0.09, 0.02, 0.09), (0.20, 0.04, 0.11)),
        (5.3, 1.0, 1.04, (0.06, 0.035, 0.14), (0.13, 0.05, 0.16)),
        (6.1, 1.0, 1.08, (0.09, 0.06, 0.10), (0.14, 0.26, 0.04)),
        (6.8, 1.0, 1.1, (0.09, 0.22, 0.03), (0.26, 0.36, 0.04)),
        (7.5, 1.0, 1.13, (0.24, 0.30, 0.04), (0.55, 0.45, 0.06)),
        (8.0, 1.0, 1.15, (0.42, 0.40, 0.03), (0.58, 0.42, 0.03)),
        (10.76, 0.95, 1.15, (0.45, 0.40, 0.03), (0.58, 0.43, 0.04)),
        (11.6, 0.65, 1.1, (0.55, 0.45, 0.10), (0.64, 0.50, 0.12)),
        (12.6, 0.18, 1.0, (0.64, 0.52, 0.18), (0.70, 0.56, 0.22)),
        (13.2, 0.0, 0.95, (0.66, 0.52, 0.18), (0.70, 0.56, 0.22)),
    ]
    for sec, a, s, c, r in stages:
        f = F(sec)
        key_value(amt, f, a)
        key_value(size, f, s)
        key_rgb(core, f, c)
        key_rgb(rim, f, r)

    # Healing shimmer (shot 4): a soft ring and a few rising sparkles over the fading spot.
    heal = glow_material("HEAL_GLOW", (1.0, 0.92, 0.7), 0.0, alpha_base=0.3)
    ring = torus("HEAL_RING", props, heal, major=1.0, minor=0.06)
    ring.parent = anchor
    ring.location = (0, 0, 0.002)
    for sec, sc in ((11.3, 0.006), (12.9, 0.03)):
        ring.scale = (sc * 1.4, sc, sc)
        ring.keyframe_insert("scale", frame=F(sec))
    for sec, g in ((11.2, 0.0), (11.7, 3.0), (12.4, 2.0), (12.95, 0.0)):
        key_glow(heal, F(sec), g)
    sparks = []
    for i in range(9):
        sp = uv_sphere(f"HEAL_SPARK_{i}", props, (0, 0, 0), 0.0012, heal, segs=12, rings=6)
        sp.parent = anchor
        a = RNG.uniform(0, 2 * math.pi)
        rr = RNG.uniform(0.004, 0.02)
        t0 = RNG.uniform(11.4, 12.2)
        key_loc(sp, F(t0), Vector((1.4 * rr * math.cos(a), rr * math.sin(a), 0.002)))
        key_loc(sp, F(t0 + 0.9), Vector((1.4 * rr * math.cos(a), rr * math.sin(a), RNG.uniform(0.012, 0.025))))
        sparks.append(sp)
    key_vis([ring] + sparks, [(F(11.2), SR(4)[1])], frame_end)

    # ------------------------------------------------------- shots 5-6: skin section
    sec = P.get_collection("SECTION")
    sb = empty("SEC_BRUISE", SEC_O + Vector((0, -SEC_D / 2, -0.10)), rig, 0.02)
    purple = (0.30, 0.03, 0.13)
    epi_m, epi_amt = masked_principled("SEC_EPIDERMIS", (0.86, 0.60, 0.48), (0.36, 0.08, 0.20), sb, (0.24, 0.30, 0.16), rough=0.55, sss=0.1)
    der_m, der_amt = masked_principled("SEC_DERMIS", (0.93, 0.55, 0.55), purple, sb, (0.24, 0.30, 0.16), rough=0.6, sss=0.1)
    fat_m, fat_amt = masked_principled("SEC_FAT", (1.0, 0.82, 0.38), purple, sb, (0.24, 0.30, 0.16), rough=0.5, extra=fat_base)
    mus_m = principled("SEC_MUSCLE", (0.6, 0.12, 0.14), rough=0.6)
    mus_m.node_tree.links.new(muscle_base(mus_m.node_tree), mus_m.node_tree.nodes["Principled BSDF"].inputs["Base Color"])
    hw, hd = SEC_W / 2, SEC_D / 2
    o = SEC_O
    epi = grid_slab("SEC_EPI", sec, o.x - hw, o.x + hw, o.y - hd, o.y + hd, o.z, 0.03, epi_m, dent=(0.045, 0.07, o.x))
    der = grid_slab("SEC_DER", sec, o.x - hw, o.x + hw, o.y - hd, o.y + hd, o.z - 0.03, 0.17, der_m, dent=(0.04, 0.075, o.x))
    fat = box("SEC_FAT", sec, (SEC_W, SEC_D, 0.20), o + Vector((0, 0, -0.30)), fat_m)
    mus = box("SEC_MUSCLE", sec, (SEC_W, SEC_D, 0.12), o + Vector((0, 0, -0.46)), mus_m)
    sec_objs = [epi, der, fat, mus]

    cap_m = principled("SEC_CAPILLARY", (0.78, 0.05, 0.07), rough=0.35, sss=0.2, emit=0.4, emit_color=(1.0, 0.1, 0.1))
    cap_emit = cap_m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    art_m = principled("SEC_ARTERY", (0.72, 0.06, 0.08), rough=0.35, sss=0.2)
    vein_m = principled("SEC_VEIN", (0.16, 0.24, 0.66), rough=0.35, sss=0.2)
    caps = []
    cap_z = [-0.065, -0.095, -0.125, -0.155]
    for i, z in enumerate(cap_z):
        for sgn in (-1, 1):
            pts = []
            for k in range(9):
                x = sgn * (0.006 + (hw - 0.006) * k / 8)
                pts.append(Vector((o.x + x, FACE_Y, o.z + z + 0.008 * math.sin(k * 1.3 + i))))
            if sgn < 0:
                pts.reverse()
            t = smooth_tube(f"SEC_CAP_{i}_{'L' if sgn < 0 else 'R'}", sec, pts, 0.0075, cap_m)
            t.data.bevel_factor_mapping_start = t.data.bevel_factor_mapping_end = "SPLINE"
            caps.append((t, sgn))
    sec_objs += [c for c, _ in caps]
    sec_objs.append(smooth_tube("SEC_ARTERY", sec, [o + Vector((x, -hd, -0.255 + 0.01 * math.sin(x * 9))) for x in (-hw, -0.2, 0, 0.2, hw)], 0.02, art_m))
    sec_objs.append(smooth_tube("SEC_VEIN", sec, [o + Vector((x, -hd, -0.315 + 0.01 * math.cos(x * 7))) for x in (-hw, -0.2, 0, 0.2, hw)], 0.024, vein_m))
    hair_m = principled("SEC_HAIR", (0.05, 0.035, 0.025), rough=0.4)
    sheath_m = principled("SEC_FOLLICLE", (0.95, 0.80, 0.70), rough=0.6, sss=0.2)
    for i, x in enumerate((-0.30, -0.14, 0.19, 0.32)):
        lean = math.radians(18 if x < 0 else -18)
        base = o + Vector((x, -hd + 0.002, -0.14))
        up = Vector((math.sin(lean), 0, math.cos(lean)))
        sec_objs.append(smooth_tube(f"SEC_SHEATH_{i}", sec, [base, base + up * 0.14], 0.009, sheath_m))
        sec_objs.append(smooth_tube(f"SEC_HAIR_{i}", sec, [base, base + up * 0.17, base + up * 0.27 + Vector((0.03 * (1 if x < 0 else -1), 0, 0))], 0.0032, hair_m))
        sec_objs.append(uv_sphere(f"SEC_BULB_{i}", sec, base, 0.014, sheath_m))

    # The hit: a table edge comes down, dents the skin, the capillaries tear.
    hammer = box("SEC_EDGE", sec, (0.16, SEC_D + 0.1, 0.16), o + Vector((0, 0, 0.5)), wood, bevel=0.012)
    hammer.rotation_euler = (0, math.radians(45), 0)
    corner = 0.16 * math.sqrt(2) / 2
    t_hit = 14.64
    for s_, z in ((13.56, 0.42), (t_hit - 0.35, 0.30), (t_hit, corner - 0.002), (t_hit + 0.12, corner - 0.045),
                  (t_hit + 0.45, corner + 0.02), (t_hit + 1.1, 0.55)):
        key_loc(hammer, F(s_), o + Vector((0, 0, z)))
    ease_all(hammer)
    key_vis([hammer], [(SR(5)[0], F(t_hit + 1.1))], frame_end)
    for ob, k in ((epi, 1.0), (der, 0.9)):
        for s_, v in ((t_hit, 0.0), (t_hit + 0.12, k), (t_hit + 0.5, 0.25 * k), (t_hit + 1.4, 0.08 * k)):
            key_shape(ob, F(s_), v)
    t_break = 14.95
    for t, sgn in caps:
        attr = "bevel_factor_end" if sgn < 0 else "bevel_factor_start"
        for s_, v in ((t_break - 0.05, 1.0 if sgn < 0 else 0.0), (t_break + 0.3, 0.955 if sgn < 0 else 0.045)):
            setattr(t.data, attr, v)
            t.data.keyframe_insert(attr, frame=F(s_))
    for s_, v in ((t_break - 0.1, 0.4), (t_break + 0.05, 4.0), (t_break + 0.8, 0.6)):
        cap_emit.default_value = v
        cap_emit.keyframe_insert("default_value", frame=F(s_))

    # Blood leaks out: red blood cells spill from the torn ends and spread through the tissue.
    rbc_me = rbc_mesh()
    rbc_mat = principled("RBC", (0.74, 0.05, 0.06), rough=0.32, sss=0.3, emit=0.35, emit_color=(0.9, 0.05, 0.05))
    rbc_me.materials.append(rbc_mat)
    cells = []
    for i, z in enumerate(cap_z):
        for k in range(18):
            ob = link(bpy.data.objects.new(f"SEC_RBC_{i}_{k}", rbc_me), sec)
            sgn = -1 if k % 2 else 1
            start = o + Vector((sgn * 0.004, -hd - 0.004, z))
            end = o + Vector((sgn * RNG.uniform(0.03, 0.27), -hd - RNG.uniform(0.006, 0.014),
                              max(-0.19, min(-0.04, z + RNG.uniform(-0.05, 0.05)))))
            t0 = RNG.uniform(t_break + 0.05, 16.4)
            t1 = min(19.9, t0 + RNG.uniform(1.8, 3.4))
            ob.scale = (0.011, 0.011, 0.011)
            key_loc(ob, F(t0), start)
            key_loc(ob, F(t1), end)
            ob.rotation_euler = (RNG.uniform(0, 6.3), RNG.uniform(0, 6.3), 0)
            ob.keyframe_insert("rotation_euler", frame=F(t0))
            ob.rotation_euler = (RNG.uniform(0, 6.3), RNG.uniform(0, 6.3), RNG.uniform(0, 6.3))
            ob.keyframe_insert("rotation_euler", frame=F(t1))
            cells.append({"ob": ob, "end": end, "t0": t0})
    # The bruise area spreads through the section as the blood pools.
    for s_, sc, a in ((t_break, 0.15, 0.0), (16.2, 0.55, 0.6), (19.9, 1.0, 0.9), (22.5, 0.95, 0.85), (24.1, 0.7, 0.55)):
        sb.scale = (sc, sc, sc)
        sb.keyframe_insert("scale", frame=F(s_))
        for node in (epi_amt, der_amt, fat_amt):
            key_value(node, F(s_), a * (0.75 if node is fat_amt else 1.0))

    # Shot 6: macrophages crawl in and swallow the trapped blood.
    wob = P.get_collection("WOBBLE")
    mac_m = cell_material("MACROPHAGE", (0.86, 0.82, 0.98), center_alpha=0.3)
    nuc_m = principled("NUCLEUS", (0.38, 0.22, 0.58), rough=0.4, sss=0.3)
    mac_targets = [Vector((-0.20, 0, -0.10)), Vector((-0.07, 0, -0.145)), Vector((0.08, 0, -0.085)), Vector((0.21, 0, -0.125))]
    macs = []
    for i, tv in enumerate(mac_targets):
        side_x = -0.58 if tv.x < 0 else 0.58
        start = o + Vector((side_x, -hd - 0.03, tv.z + RNG.uniform(-0.03, 0.03)))
        goal = o + Vector((tv.x, -hd - 0.03, tv.z))
        mac, drv = blob(f"SEC_MAC_{i}", sec, start, 0.036, mac_m, wob, strength=0.25)
        nuc = uv_sphere(f"SEC_NUC_{i}", sec, (0, 0, 0), 0.42, nuc_m, scale=(1.0, 0.8, 0.7))
        nuc.parent = mac
        nuc.location = (0.15, 0.1, 0.05)
        t_in = 20.66 + 0.15 * i
        key_loc(mac, F(t_in), start)
        key_loc(mac, F(21.9 + 0.1 * i), goal)
        key_loc(mac, F(24.12), goal + Vector((0.015 * (1 if i % 2 else -1), 0, 0.01)))
        ease_all(mac)
        key_loc(drv, F(20.6), Vector((0, 0, 0)))
        key_loc(drv, F(24.2), Vector((0.5, 0.35, 0.6)))
        for s_, sc in ((22.0, 0.036), (22.5, 0.041), (23.2, 0.039), (23.8, 0.043)):
            mac.scale = (sc, sc, sc)
            mac.keyframe_insert("scale", frame=F(s_) + i)
        macs.append((mac, goal))
        sec_objs += [mac, nuc]
    for c in cells:
        near = min(macs, key=lambda m: (m[1] - c["end"]).length)
        c["mac"] = near if (near[1] - c["end"]).length < 0.12 else None
    by_mac = {}
    for c in cells:
        if c["mac"]:
            by_mac.setdefault(c["mac"][0].name, []).append(c)
    for name, lst in by_mac.items():
        lst.sort(key=lambda c: (c["mac"][1] - c["end"]).length)
        for j, c in enumerate(lst[:14]):
            ob, goal = c["ob"], c["mac"][1]
            ts = 22.05 + 0.07 * j
            key_loc(ob, F(ts), c["end"])
            key_loc(ob, F(ts + 0.6), goal + Vector((RNG.uniform(-0.01, 0.01), -0.002, RNG.uniform(-0.01, 0.01))))
            for s_, sc in ((ts, 0.011), (ts + 0.6, 0.007), (ts + 1.4, 0.0)):
                ob.scale = (sc, sc, sc)
                ob.keyframe_insert("scale", frame=F(s_))
            c["eaten"] = True
    for c in cells:
        if not c.get("eaten"):
            for s_, sc in ((22.8, 0.011), (24.1, 0.008)):
                c["ob"].scale = (sc, sc, sc)
                c["ob"].keyframe_insert("scale", frame=F(s_))
        ease_all(c["ob"])
    key_vis([c["ob"] for c in cells], [(F(t_break), SR(6)[1])], frame_end)
    key_vis(sec_objs, [(SR(5)[0], SR(6)[1])], frame_end)
    sec_lights = area_lights("SEC", P.get_collection("SECTION_LIGHTS"), o + Vector((0, -hd, -0.15)),
                             [("KEY", (-0.7, -1.2, 0.9), (1.0, 0.93, 0.85), 150, 0.9),
                              ("FILL", (1.0, -0.9, 0.0), (0.75, 0.86, 1.0), 50, 1.2),
                              ("RIM", (0.3, 1.0, 0.9), (1.0, 1.0, 1.0), 90, 0.8)])
    key_vis(sec_lights, [(SR(5)[0], SR(6)[1])], frame_end)

    # ------------------------------------------------ shots 7-8: inside one macrophage
    cell_col = P.get_collection("CELL")
    big_m = cell_material("CELL_MEMBRANE", (0.84, 0.80, 0.98), center_alpha=0.07, edge_alpha=0.9)
    big, big_drv = blob("CELL_MAC", cell_col, CELL_O, 0.12, big_m, wob, strength=0.16, noise=0.7)
    key_loc(big_drv, SR(7)[0], Vector((0, 0, 0)))
    key_loc(big_drv, SR(8)[1], Vector((0.6, 0.4, 0.5)))
    nuc = uv_sphere("CELL_NUC", cell_col, CELL_O + Vector((0.045, 0.03, 0.03)), 0.05, nuc_m, scale=(1.0, 0.8, 0.75))
    pig = principled("PIGMENT", (0.40, 0.005, 0.01), rough=0.3, emit=0.35)
    pnt = pig.node_tree
    pig_rgb = rgb_node(pnt, "PIGMENT_RGB", (0.40, 0.005, 0.01))
    pb_ = pnt.nodes["Principled BSDF"]
    pnt.links.new(pig_rgb.outputs[0], pb_.inputs["Base Color"])
    P.set_input(pb_, ["Emission Strength"], 0.35)
    pnt.links.new(pig_rgb.outputs[0], next(i for i in pb_.inputs if i.name in ("Emission Color", "Emission")))
    cluster = CELL_O + Vector((-0.02, -0.06, -0.012))
    eaten = []
    for k in range(3):
        ob = link(bpy.data.objects.new(f"CELL_RBC_{k}", rbc_me), cell_col)
        ob.location = cluster + Vector((RNG.uniform(-0.02, 0.02), RNG.uniform(-0.01, 0.01), RNG.uniform(-0.02, 0.02)))
        ob.rotation_euler = (RNG.uniform(0, 3), RNG.uniform(0, 3), 0)
        for s_, sc in ((24.4, 0.024), (25.0, 0.0)):
            ob.scale = (sc, sc, sc)
            ob.keyframe_insert("scale", frame=F(s_))
        eaten.append(ob)
    key_vis(eaten, [(SR(7)[0], F(25.0))], frame_end)
    grains = []
    for k in range(28):
        g = uv_sphere(f"CELL_GRAIN_{k}", cell_col, (0, 0, 0), 1.0, pig, segs=16, rings=8)
        home = cluster + Vector((RNG.gauss(0, 0.016), RNG.gauss(0, 0.008), RNG.gauss(0, 0.016)))
        r = RNG.uniform(0.0055, 0.0095)
        t0 = RNG.uniform(24.45, 25.1)
        key_loc(g, F(t0), cluster.lerp(home, 0.3))
        key_loc(g, F(t0 + 0.7), home)
        key_loc(g, F(31.4), home + Vector((RNG.uniform(-0.004, 0.004), 0, RNG.uniform(-0.004, 0.004))))
        out = home + (home - CELL_O).normalized() * 0.04 + Vector((0.12 + RNG.uniform(0, 0.05), -0.02, 0.10 + RNG.uniform(0, 0.05)))
        key_loc(g, F(32.5), out)
        for s_, sc in ((t0, 0.0), (t0 + 0.5, r), (32.5, r)):
            g.scale = (sc, sc, sc)
            g.keyframe_insert("scale", frame=F(s_))
        ease_all(g)
        grains.append(g)
    for s_, c in ((24.1, (0.40, 0.005, 0.01)), (26.55, (0.40, 0.005, 0.01)), (27.15, (0.01, 0.25, 0.02)),
                  (30.05, (0.01, 0.25, 0.02)), (30.65, (0.65, 0.35, 0.0))):
        key_rgb(pig_rgb, F(s_), c)
    cell_objs = [big, nuc] + grains
    key_vis(cell_objs, [(SR(7)[0], SR(8)[1])], frame_end)
    cell_lights = area_lights("CELL", P.get_collection("CELL_LIGHTS"), CELL_O,
                              [("KEY", (-0.6, -1.0, 0.7), (1.0, 0.95, 0.88), 110, 0.8),
                               ("FILL", (0.9, -0.7, -0.1), (0.75, 0.86, 1.0), 40, 1.0),
                               ("RIM", (0.2, 0.9, 0.6), (0.9, 0.95, 1.0), 140, 0.8)])
    key_vis(cell_lights, [(SR(7)[0], SR(8)[1])], frame_end)

    # --------------------------------------------- shots 9-10: x-ray, liver -> bladder
    ctrl = empty("XRAY_CTRL", (0, 0, 0), rig)
    ctrl["xray"] = 0.0
    for nm, ob in objs.items():
        if ob.type == "MESH":
            for m in ob.data.materials:
                K.add_xray(m, ctrl)
    for f, v in ((1, 0.0), (SR(9)[0] - 1, 0.0), (SR(9)[0], 1.0)):
        ctrl["xray"] = v
        ctrl.keyframe_insert('["xray"]', frame=f)
    for fc in P.iter_fcurves(ctrl.animation_data.action):
        for kp in fc.keyframe_points:
            kp.interpolation = "CONSTANT"
    key_vis(list(maya_col.all_objects), maya_shots, frame_end)
    for nm in ("maya.teeth_base", "maya.tongue01"):
        objs[nm].hide_render = True
        if objs[nm].animation_data:
            objs[nm].animation_data_clear()
        objs[nm].hide_render = True

    xr = P.get_collection("XRAY")
    liver_m = glow_material("XRAY_LIVER", (0.95, 0.42, 0.30), 0.9, alpha_base=0.12)
    kid_m = glow_material("XRAY_KIDNEY", (0.95, 0.50, 0.42), 0.8, alpha_base=0.12)
    blad_m = glow_material("XRAY_BLADDER", (1.0, 0.86, 0.25), 0.2, alpha_base=0.05)
    ure_m = glow_material("XRAY_URETER", (1.0, 0.86, 0.25), 2.5, alpha_base=0.5)
    flow_m = glow_material("XRAY_BILIRUBIN", (1.0, 0.72, 0.05), 3.0, alpha_base=0.9)
    liver_c = Vector((-0.045, -0.035, 1.075))
    liver = uv_sphere("XRAY_LIVER", xr, liver_c, 1.0, liver_m, scale=(0.075, 0.048, 0.042))
    liver.rotation_euler = (0, math.radians(-12), math.radians(8))
    kid_c = {s: Vector((s * 0.048, 0.03, 1.005)) for s in (-1, 1)}
    kidneys = [uv_sphere(f"XRAY_KIDNEY_{s}", xr, c, 1.0, kid_m, scale=(0.020, 0.014, 0.032)) for s, c in kid_c.items()]
    blad_c = Vector((0.0, -0.05, 0.835))
    bladder = uv_sphere("XRAY_BLADDER", xr, blad_c, 1.0, blad_m, scale=(0.032, 0.028, 0.027))
    ureters = [smooth_tube(f"XRAY_URETER_{s}", xr, [c + Vector((-s * 0.012, 0, -0.022)), Vector((s * 0.03, 0.0, 0.93)),
                                                    blad_c + Vector((s * 0.018, 0.01, 0.012))], 0.0028, ure_m)
               for s, c in kid_c.items()]
    for u in ureters:
        for s_, v in ((SR(10)[0], 0.0), (36.2, 0.0), (37.0, 1.0)):
            u.data.bevel_factor_end = v
            u.data.keyframe_insert("bevel_factor_end", frame=F(s_))
    xray_objs = [liver, bladder] + kidneys + ureters

    scene.frame_set(SR(9)[0] + 2)
    bpy.context.view_layer.update()
    start = anchor.matrix_world.translation.copy()
    path_a = catmull([start, posed("lowerarm01.R") + Vector((0, 0.01, 0)), posed("upperarm02.R"),
                      posed("upperarm01.R") + Vector((0.01, 0, -0.01)), Vector((-0.08, -0.03, 1.15)), liver_c])
    path_b = catmull([liver_c + Vector((0.01, 0.02, -0.02)), Vector((-0.04, 0.02, 1.04)), kid_c[-1],
                      kid_c[-1] + Vector((0.012, 0, -0.022)), Vector((-0.03, 0.0, 0.93)), blad_c])
    flow = []
    for i in range(26):
        p = uv_sphere(f"XRAY_FLOW_A{i}", xr, start, 0.0055, flow_m, segs=12, rings=6)
        t0 = 32.55 + i * 0.075
        run_path(p, path_a, F(t0), F(t0 + 1.7), jitter=0.006)
        key_vis([p], [(F(t0), F(t0 + 1.7))], frame_end)
        flow.append(p)
    for i in range(26):
        p = uv_sphere(f"XRAY_FLOW_B{i}", xr, liver_c, 0.0055, flow_m, segs=12, rings=6)
        t0 = 35.4 + i * 0.065
        run_path(p, path_b, F(t0), F(t0 + 1.5), jitter=0.004)
        key_vis([p], [(F(t0), F(t0 + 1.5))], frame_end)
        flow.append(p)
    for s_, g in ((32.5, 0.9), (33.9, 0.9), (34.5, 3.2), (35.1, 1.6), (35.6, 1.4)):
        key_glow(liver_m, F(s_), g)
    for s_, g in ((35.33, 0.8), (35.9, 0.8), (36.3, 2.6), (36.9, 1.2)):
        key_glow(kid_m, F(s_), g)
    for s_, g in ((35.33, 0.2), (36.6, 0.4), (37.3, 3.5), (38.1, 4.2)):
        key_glow(blad_m, F(s_), g)
    key_vis(xray_objs, [(SR(9)[0], frame_end)], frame_end)

    # ------------------------------------------------------------------- cameras
    az_v, el_v = az_el((nrm * 0.7 + VIEW * 0.3).normalized())
    camera(1, Vector((-0.12, -0.20, 1.10)), 50, 0.85, -78, 5, fstop=0)
    camera(2, spot, 100, 0.12, az_v, el_v, fstop=5.6)
    camera(3, Vector((-0.04, -0.19, 1.22)), 70, 0.46, -26, 3, fstop=4.0)
    camera(4, spot, 100, 0.10, az_v + 8, el_v - 3, fstop=5.6)
    camera(5, SEC_O + Vector((0, -SEC_D / 2, -0.13)), 50, 0.88, -14, 15)
    camera(6, SEC_O + Vector((0, -SEC_D / 2, -0.11)), 60, 0.58, -8, 8)
    camera(7, CELL_O + Vector((-0.005, -0.04, -0.008)), 70, 0.32, -6, 6)
    camera(8, cluster, 85, 0.22, -18, 10)
    camera(9, Vector((-0.11, -0.05, 1.02)), 50, 0.62, -30, 6)
    camera(10, Vector((-0.02, -0.04, 0.95)), 50, 0.46, -18, 4)

    scene.camera = bpy.data.objects["CAM_S01"]
    os.makedirs(P.SCENES_DIR, exist_ok=True)
    out = os.path.join(P.SCENES_DIR, f"{PROJECT}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"[bruise-color] saved {out} ({frame_end} frames)")


main()
