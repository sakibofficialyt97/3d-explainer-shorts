"""
"How Kidney Stones Leave Your Body 😨" (original script and design).

    blender --background --python blender/projects/kidney_stones.py

Cast and sets were chosen for this story (nothing reused from earlier videos):
  * Omar (40s, office worker) in his kitchen: drinks soda instead of water (1), doubles over
    with flank pain (7), x-ray: the stone steps down his ureter into the bladder (8),
    lies on a treatment table in a clinic while Dr. Priya aims the shock-wave head (10)
  * inside the kidney: crystals in yellow urine snap together (2), grow into a spiky stone (3),
    it cracks free and tumbles into the ureter (4), a big one is blasted into sand (11)
  * ureter cut open: the stone stretches the tube (5), muscle waves squeeze it down (6)
  * bathroom: the stone plinks into the toilet water (9)
Every beat is timed to the word timings in captions.json.
"""

import json
import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector, noise

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import characters as C  # noqa: E402
import environments as E  # noqa: E402
import pipeline as P  # noqa: E402
import scene_kit as K  # noqa: E402
from scene_kit import (blink, ease_all, empty, glow_material, key_bone_rot, key_glow, key_loc,  # noqa: E402
                       key_vis, link, pose_bone, principled, smooth_tube, uv_sphere)

PROJECT = "kidney-stones"
DATA = json.load(open(os.path.join(P.PROJECTS_DIR, PROJECT, "shots.json"), encoding="utf-8"))
FPS = DATA["fps"]
SHOTS = {s["id"]: s for s in DATA["shots"]}
SR = lambda sid: P.shot_frames(SHOTS[sid], FPS)  # noqa: E731
F = lambda sec: round(sec * FPS) + 1  # noqa: E731
RNG = random.Random(11)

KITCHEN_O = Vector((0.0, -0.75, 0.0))   # Omar stands at the world origin, counter behind him
BATH_O = Vector((20.0, 0.0, 0.0))
CLINIC_O = Vector((40.0, 0.0, 0.0))
KID_O = Vector((60.0, 0.0, 1.5))        # inside the kidney (cavity centre)
URE_O = Vector((80.0, 0.0, 1.0))        # ureter section (centre)
MOVES = {}


# ------------------------------------------------------------------ helpers
def ranges(*sids):
    return [SR(s) for s in sids]


def camera(sid, focus_loc, lens, frame_width, az, el, fstop=0):
    col = P.get_collection("CAMERAS")
    focus = empty(f"FOCUS_S{sid:02d}", focus_loc, col, 0.005)
    return P.build_camera(SHOTS[sid], FPS, focus, col, MOVES[sid], lens=lens, frame_width=frame_width,
                          az=az, el=el, fstop=fstop)


def az_el(v):
    v = v.normalized()
    return math.degrees(math.atan2(v.x, -v.y)), math.degrees(math.asin(max(-1, min(1, v.z))))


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


def point_light(name, col, loc, energy, color, size=0.1):
    ld = bpy.data.lights.new(name, "POINT")
    ld.energy, ld.color, ld.shadow_soft_size = energy, color, size
    lo = link(bpy.data.objects.new(name, ld), col)
    lo.location = loc
    return lo


def key_scale(ob, frame, s):
    ob.scale = (s, s, s) if isinstance(s, (int, float)) else s
    ob.keyframe_insert("scale", frame=frame)


def key_socket(sock, frame, v):
    sock.default_value = v
    sock.keyframe_insert("default_value", frame=frame)


def constant(ob):
    if ob.animation_data and ob.animation_data.action:
        for fc in P.iter_fcurves(ob.animation_data.action):
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"


def mesh_obj(name, col, bm, mat, smooth=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    if mat:
        me.materials.append(mat)
    return link(bpy.data.objects.new(name, me), col)


def stone_meshes(name, seed):
    """Calcium-oxalate style stone: a lumpy core and a separate mesh of sharp spikes (radius 1)."""
    rnd = random.Random(seed)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=4, radius=1.0)
    off = Vector((rnd.uniform(0, 50), rnd.uniform(0, 50), rnd.uniform(0, 50)))
    for v in bm.verts:
        d = v.co.normalized()
        n = noise.noise(d * 2.2 + off) * 0.22 + noise.noise(d * 6.0 + off) * 0.07
        v.co = d * (0.88 + n)
    core = bpy.data.meshes.new(name + "_core")
    bm.to_mesh(core)
    bm.free()
    for p in core.polygons:
        p.use_smooth = True
    bm = bmesh.new()
    for i in range(46):
        d = Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1))).normalized()
        length = rnd.uniform(0.35, 0.75)
        rad = rnd.uniform(0.07, 0.13)
        mat = Matrix.Translation(d * (0.75 + length / 2)) @ d.to_track_quat("Z", "Y").to_matrix().to_4x4()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=6, radius1=rad, radius2=0.0, depth=length, matrix=mat)
    spikes = bpy.data.meshes.new(name + "_spikes")
    bm.to_mesh(spikes)
    bm.free()
    return core, spikes


def stone_material(name):
    m = principled(name, (0.62, 0.46, 0.22), rough=0.42, sss=0.15, emit=0.0, emit_color=(1.0, 0.55, 0.15))
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 9.0
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.30, 0.20, 0.08, 1)
    ramp.color_ramp.elements[1].color = (0.80, 0.64, 0.34, 1)
    nt.links.new(vor.outputs["Distance"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.5
    nt.links.new(vor.outputs["Distance"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m, b.inputs["Emission Strength"]


def make_stone(name, col, loc, radius, mat, seed, meshes=None):
    core_me, spike_me = meshes or stone_meshes(name, seed)
    for me in (core_me, spike_me):
        if not me.materials:
            me.materials.append(mat)
    core = link(bpy.data.objects.new(name, core_me), col)
    core.location = loc
    core.scale = (radius, radius, radius)
    spikes = link(bpy.data.objects.new(name + "_SPIKES", spike_me), col)
    spikes.parent = core
    return core, spikes


def tissue_material(name, base=(0.72, 0.28, 0.27), wet=0.22, world=False, scale=1.0):
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    if world:   # every ring of the ureter shares one continuous pattern
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (scale, scale, scale)
        nt.links.new(geo.outputs["Position"], mp.inputs["Vector"])

        class _TC:
            outputs = {"Object": mp.outputs["Vector"]}
        tc = _TC
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 3.0
    n.inputs["Detail"].default_value = 8.0
    nt.links.new(tc.outputs["Object"], n.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*(c * 0.6 for c in base), 1)
    ramp.color_ramp.elements[1].color = (*(min(1, c * 1.25) for c in base), 1)
    nt.links.new(n.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    P.set_input(b, ["Roughness"], wet)
    P.set_input(b, ["Subsurface Weight", "Subsurface"], 0.35)
    P.set_input(b, ["Subsurface Radius"], (1.0, 0.3, 0.2))
    P.set_input(b, ["Subsurface Scale"], 0.05)
    P.set_input(b, ["Coat Weight"], 0.35)
    n2 = nt.nodes.new("ShaderNodeTexNoise")
    n2.inputs["Scale"].default_value = 18.0
    nt.links.new(tc.outputs["Object"], n2.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    nt.links.new(n2.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def volume_material(name, color, density):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    v = nt.nodes.new("ShaderNodeVolumePrincipled")
    v.inputs["Color"].default_value = (*color, 1)
    v.inputs["Density"].default_value = density
    nt.links.new(v.outputs[0], nt.nodes["Material Output"].inputs["Volume"])
    return m


def ring_glow(name, col, mat, major, minor, seg=48):
    bm2 = bmesh.new()
    rs = 10
    verts = []
    for i in range(seg):
        a = i / seg * math.tau
        ring = []
        for j in range(rs):
            b = j / rs * math.tau
            p = Vector((math.cos(a) * (major + minor * math.cos(b)), math.sin(a) * (major + minor * math.cos(b)),
                        minor * math.sin(b)))
            ring.append(bm2.verts.new(p))
        verts.append(ring)
    for i in range(seg):
        for j in range(rs):
            bm2.faces.new((verts[i][j], verts[(i + 1) % seg][j], verts[(i + 1) % seg][(j + 1) % rs], verts[i][(j + 1) % rs]))
    return mesh_obj(name, col, bm2, mat)


# ------------------------------------------------------------------ characters
class Rig:
    """Posing helpers for an MPFB 'default' rig (signs are measured, not assumed)."""

    def __init__(self, arm):
        self.arm = arm
        self.sign = {}

    def world(self, bone, tail=True):
        bpy.context.view_layer.update()
        pb = self.arm.pose.bones[bone]
        return self.arm.matrix_world @ (pb.tail if tail else pb.head)

    def measure(self, key, bone, axis, probe, test):
        """Rotate `bone` +10 deg on `axis`, see whether test(before, after) holds for the probe bone."""
        pb = pose_bone(self.arm, bone)
        keep = pb.rotation_euler.copy()
        before = self.world(probe)
        r = [0.0, 0.0, 0.0]
        r[axis] = math.radians(10)
        pb.rotation_euler = r
        after = self.world(probe)
        pb.rotation_euler = keep
        bpy.context.view_layer.update()
        self.sign[key] = 1 if test(before, after) else -1
        return self.sign[key]


def setup_rig(name, objs):
    arm = objs[name]
    R = Rig(arm)
    fwd = lambda b, a: a.y < b.y  # noqa: E731  (moves toward -Y = forward)
    R.measure("spine_fwd", "spine03", 0, "head", fwd)
    R.measure("head_down", "head", 0, "eye.R", lambda b, a: a.z < b.z)
    R.measure("head_right", "head", 1, "eye.R", lambda b, a: a.x < b.x)
    R.measure("armL_down", "upperarm01.L", 2, "wrist.L", lambda b, a: a.z < b.z)
    R.measure("armR_down", "upperarm01.R", 2, "wrist.R", lambda b, a: a.z < b.z)
    return R


def pose_keys(R, frame, spine=0.0, head_down=0.0, head_right=0.0, arm_down=30.0, eyes_down=0.0):
    s = R.sign
    for b, w in (("spine05", 0.25), ("spine04", 0.3), ("spine03", 0.3), ("spine02", 0.15)):
        key_bone_rot(R.arm, b, frame, (math.radians(spine * w) * s["spine_fwd"], 0, 0))
    key_bone_rot(R.arm, "head", frame, (math.radians(head_down) * s["head_down"], math.radians(head_right) * s["head_right"], 0))
    key_bone_rot(R.arm, "neck02", frame, (math.radians(head_down * 0.4) * s["head_down"], 0, 0))
    key_bone_rot(R.arm, "upperarm01.L", frame, (0, 0, math.radians(arm_down) * s["armL_down"]))
    key_bone_rot(R.arm, "upperarm01.R", frame, (0, 0, math.radians(arm_down) * s["armR_down"]))
    for sd in ("L", "R"):
        key_bone_rot(R.arm, f"eye.{sd}", frame, (math.radians(-eyes_down), 0, 0))


def add_ik(arm, bone, target, pole, chain=4, pole_angle=-90):
    ik = arm.pose.bones[bone].constraints.new("IK")
    ik.target, ik.pole_target = target, pole
    ik.pole_angle = math.radians(pole_angle)
    ik.chain_count = chain
    return ik


def key_influence(con, frame, v):
    con.influence = v
    con.keyframe_insert("influence", frame=frame)


def curl_fingers(arm, side, amount=22):
    for f in range(1, 6):
        for j in (1, 2, 3):
            pose_bone(arm, f"finger{f}-{j}.{side}").rotation_euler = (math.radians(amount if f > 1 else amount * 0.5), 0, 0)


# ------------------------------------------------------------------ main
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
    ordered = sorted(DATA["shots"], key=lambda s: s["start"])
    for s, m in zip(ordered, P.resolve_cameras(ordered)):
        MOVES[s["id"]] = m
    rigc = P.get_collection("RIG")
    props = P.get_collection("PROPS")

    # ------------------------------------------------------------ sets (story locations)
    sets_col = P.get_collection("SETS")
    keep_hidden = ("win_cut", "stool")
    env_use = {}
    for name, origin, variant, shots in (("kitchen", KITCHEN_O, 1, (1, 7, 8)), ("bathroom", BATH_O, 2, (9,)),
                                         ("clinic", CLINIC_O, 0, (10,))):
        env = E.build(name, sets_col, origin=origin, variant=variant)
        env_use[name] = env
        objs = [o for o in env["collection"].all_objects]
        for o in objs:
            if any(o.name.startswith(k) for k in keep_hidden):
                o.hide_render = o.hide_viewport = True
        key_vis([o for o in objs if not any(o.name.startswith(k) for k in keep_hidden)], ranges(*shots), frame_end)
    world = scene.world
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.6, 0.58, 0.55, 1)
    bg.inputs["Strength"].default_value = 0.08

    # ------------------------------------------------------------ Omar
    chars = P.get_collection("CHARACTERS")
    ocol = C.append_character("omar", chars)
    oobjs = C.objects_of(ocol)
    C.tune_character(oobjs, "omar")
    oarm = oobjs["omar"]
    R = setup_rig("omar", oobjs)
    print("[kidney] omar signs", R.sign)

    # IK: right hand drinks (shot 1), left hand presses the sore flank (shot 7)
    tgt_r = empty("IK_HAND_R", (-0.06, -0.20, 1.30), rigc)
    pole_r = empty("POLE_R", (-0.45, 0.35, 1.05), rigc)
    ik_r = add_ik(oarm, "lowerarm02.R", tgt_r, pole_r)
    tgt_l = empty("IK_HAND_L", (0.17, 0.06, 1.07), rigc)
    pole_l = empty("POLE_L", (0.55, 0.45, 1.2), rigc)
    ik_l = add_ik(oarm, "lowerarm02.L", tgt_l, pole_l, pole_angle=-90)
    curl_fingers(oarm, "R", 30)

    # Omar's placement: kitchen (shots 1-8) / lying on the clinic table (shot 10)
    table_c = CLINIC_O + Vector((0.25, 0.35, 0.0))
    table_top = 0.74
    lie_loc = Vector((table_c.x - 0.86, table_c.y, table_top + 0.105))
    oarm.location = (0, 0, 0)
    oarm.rotation_euler = (0, 0, 0)
    oarm.keyframe_insert("location", frame=1)
    oarm.keyframe_insert("rotation_euler", frame=1)
    oarm.location = lie_loc
    oarm.rotation_euler = (math.radians(-90), 0, math.radians(-90))
    oarm.keyframe_insert("location", frame=SR(10)[0])
    oarm.keyframe_insert("rotation_euler", frame=SR(10)[0])
    for fc in P.iter_fcurves(oarm.animation_data.action):
        if fc.data_path in ("location", "rotation_euler"):
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"

    # shot 1: cracks a soda can and drinks it (ignores the water at the sink behind him)
    s1 = SR(1)
    key_influence(ik_r, 1, 1.0)
    key_influence(ik_l, 1, 0.0)
    pose_keys(R, 1, arm_down=48)
    chest = Vector((-0.10, -0.26, 1.22))
    mouth = Vector((-0.05, -0.25, 1.55))
    for sec, p in ((0.0, chest), (0.30, chest + Vector((0.0, -0.01, 0.02))), (0.68, mouth),
                   (1.6, mouth + Vector((0.0, 0.0, 0.01))), (2.16, mouth + Vector((0.0, 0.0, 0.015)))):
        key_loc(tgt_r, F(sec), p)
    pose_keys(R, F(0.5), arm_down=48, head_down=3)
    pose_keys(R, F(0.85), arm_down=48, head_down=-12, eyes_down=-4)
    pose_keys(R, s1[1], arm_down=48, head_down=-15, eyes_down=-6)
    blink(oarm, F(0.75), close_frames=3, hold=24, amount=0.75)

    # soda can in his right hand
    can_m = principled("SODA_CAN", (0.75, 0.05, 0.06), rough=0.25, metal=0.85)
    lid_m = principled("CAN_LID", (0.8, 0.8, 0.82), rough=0.2, metal=1.0)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=0.033, radius2=0.033, depth=0.122)
    can = mesh_obj("SODA", props, bm, can_m)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=0.029, radius2=0.029, depth=0.006)
    lid = mesh_obj("SODA_LID", props, bm, lid_m)
    lid.parent = can
    lid.location = (0, 0, 0.063)
    scene.frame_set(1)
    bpy.context.view_layer.update()
    pb = oarm.pose.bones["wrist.R"]
    can.parent = oarm
    can.parent_type = "BONE"
    can.parent_bone = "wrist.R"
    bpy.context.view_layer.update()
    wrist_m = oarm.matrix_world @ pb.matrix
    hand_c = wrist_m @ Vector((0.0, 0.05, -0.035))
    up = (wrist_m.to_3x3() @ Vector((0, 1, 0))).normalized()
    can.matrix_world = Matrix.Translation(hand_c) @ up.to_track_quat("Z", "Y").to_matrix().to_4x4() @ \
        Matrix.Rotation(math.radians(-80), 4, "X")
    key_vis([can, lid], [s1], frame_end)

    # shot 7: pain hits; he doubles over, left hand pressed on his lower back
    s7 = SR(7)
    key_influence(ik_r, s7[0] - 1, 1.0)
    key_influence(ik_r, s7[0], 0.0)
    key_influence(ik_l, s7[0] - 1, 0.0)
    key_influence(ik_l, s7[0], 1.0)
    flank = empty("FLANK_ANCHOR", (0, 0, 0), rigc)
    flank.parent = oarm
    flank.parent_type = "BONE"
    flank.parent_bone = "spine04"
    bpy.context.view_layer.update()
    flank.matrix_world = Matrix.Translation(Vector((0.12, 0.10, 1.08)))
    tgt_l.parent = flank
    tgt_l.matrix_world = Matrix.Translation(Vector((0.15, 0.10, 1.06)))
    pose_keys(R, s7[0], spine=4, arm_down=32)
    pose_keys(R, F(21.45), spine=30, head_down=22, head_right=-8, arm_down=24, eyes_down=8)
    pose_keys(R, F(22.6), spine=36, head_down=26, head_right=-10, arm_down=22, eyes_down=8)
    pose_keys(R, s7[1], spine=33, head_down=24, head_right=-9, arm_down=22, eyes_down=8)
    blink(oarm, F(21.3), close_frames=2, hold=round(2.2 * FPS), amount=1.0)
    curl_fingers(oarm, "L", 12)

    # shot 8: standing straight, x-ray
    s8 = SR(8)
    key_influence(ik_l, s8[0] - 1, 1.0)
    key_influence(ik_l, s8[0], 0.0)
    pose_keys(R, s8[0], spine=6, head_down=10, arm_down=40)
    pose_keys(R, s8[1], spine=8, head_down=12, arm_down=40)
    # shot 10: lying on the treatment table, arms at his sides, looking up
    s10 = SR(10)
    pose_keys(R, s10[0], head_down=-4, head_right=-12, arm_down=45, eyes_down=-10)
    pose_keys(R, s10[1], head_down=-4, head_right=-14, arm_down=45, eyes_down=-12)
    blink(oarm, F(31.4))
    for c in (ik_r, ik_l):
        for f in (s10[0], frame_end):
            key_influence(c, f, 0.0)
    constant_paths = ("influence",)
    for fc in P.iter_fcurves(oarm.animation_data.action):
        if any(fc.data_path.endswith(p) for p in constant_paths):
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"
    ease_all(tgt_r)
    omar_ranges = ranges(1, 7, 8, 10)
    key_vis([o for o in ocol.all_objects], omar_ranges, frame_end)
    for nm in ("omar.teeth_base", "omar.tongue01"):
        if nm in oobjs:
            oobjs[nm].animation_data_clear()
            oobjs[nm].hide_render = oobjs[nm].hide_viewport = True

    # soft face light for the kitchen shots (keeps his face readable against the window)
    face_l = area_lights("FACE", P.get_collection("FACE_LIGHTS"), Vector((0, -0.1, 1.45)),
                         [("KEY", (-0.9, -1.3, 0.5), (1.0, 0.92, 0.84), 55, 0.9),
                          ("RIM", (0.8, 0.9, 0.6), (0.85, 0.92, 1.0), 60, 0.6)])
    key_vis(face_l, ranges(1, 7, 8), frame_end)

    # shot 7: pain waves pulsing out of his left lower back
    pain_m = glow_material("PAIN_GLOW", (1.0, 0.12, 0.05), 0.0, alpha_base=0.2)
    pain_rings = []
    for i, t0 in enumerate((21.25, 21.9, 22.55, 23.2, 23.85)):
        r = ring_glow(f"PAIN_RING_{i}", props, pain_m, 1.0, 0.07)
        r.parent = flank
        r.location = (0.03, 0.035, -0.02)
        r.rotation_euler = (math.radians(70), 0, math.radians(30))
        key_scale(r, F(t0), 0.01)
        key_scale(r, F(t0 + 0.6), 0.14)
        pain_rings.append(r)
        key_vis([r], [(F(t0), F(t0 + 0.6))], frame_end)
    for t0 in (21.25, 21.9, 22.55, 23.2, 23.85):
        key_glow(pain_m, F(t0), 6.0)
        key_glow(pain_m, F(t0 + 0.6), 0.0)
    pain_core = uv_sphere("PAIN_CORE", props, (0, 0, 0), 0.035, glow_material("PAIN_CORE", (1.0, 0.2, 0.08), 0.0, 0.3))
    pain_core.parent = flank
    pain_core.location = (0.03, 0.03, -0.02)
    for t0 in (21.25, 21.9, 22.55, 23.2, 23.85):
        key_glow(pain_core.data.materials[0], F(t0), 5.0)
        key_glow(pain_core.data.materials[0], F(t0 + 0.45), 1.0)
    key_vis([pain_core], [s7], frame_end)

    # shot 8: x-ray Omar, the stone steps down the left ureter into the bladder
    ctrl = empty("XRAY_CTRL", (0, 0, 0), rigc)
    ctrl["xray"] = 0.0
    for nm, ob in oobjs.items():
        if ob.type == "MESH":
            for m in ob.data.materials:
                K.add_xray(m, ctrl)
    for f, v in ((1, 0.0), (s8[0] - 1, 0.0), (s8[0], 1.0), (s8[1] + 1, 0.0)):
        ctrl["xray"] = v
        ctrl.keyframe_insert('["xray"]', frame=f)
    constant(ctrl)
    xr = P.get_collection("XRAY")
    kid_m = glow_material("XRAY_KIDNEY", (0.95, 0.45, 0.38), 1.0, alpha_base=0.15)
    blad_m = glow_material("XRAY_BLADDER", (1.0, 0.82, 0.30), 0.5, alpha_base=0.08)
    ure_m = glow_material("XRAY_URETER", (1.0, 0.70, 0.45), 1.6, alpha_base=0.4)
    st_glow = glow_material("XRAY_STONE", (1.0, 0.55, 0.05), 6.0, alpha_base=0.9)
    kid_c = {s: Vector((s * 0.062, 0.035, 1.085)) for s in (-1, 1)}
    kidneys = [uv_sphere(f"XRAY_KIDNEY_{s}", xr, c, 1.0, kid_m, scale=(0.026, 0.018, 0.043)) for s, c in kid_c.items()]
    blad_c = Vector((0.0, -0.04, 0.865))
    bladder = uv_sphere("XRAY_BLADDER", xr, blad_c, 1.0, blad_m, scale=(0.042, 0.036, 0.034))
    ure_pts = {s: [kid_c[s] + Vector((-s * 0.016, -0.005, -0.03)), Vector((s * 0.045, 0.02, 0.98)),
                   Vector((s * 0.04, 0.01, 0.91)), blad_c + Vector((s * 0.026, 0.012, 0.016))] for s in (-1, 1)}
    ureters = [smooth_tube(f"XRAY_URETER_{s}", xr, pts, 0.0035, ure_m) for s, pts in ure_pts.items()]
    xstone = uv_sphere("XRAY_STONE", xr, ure_pts[1][0], 0.014, st_glow, segs=16, rings=8)
    path = [ure_pts[1][0], ure_pts[1][0].lerp(ure_pts[1][1], 0.6), ure_pts[1][1], ure_pts[1][2],
            ure_pts[1][2].lerp(ure_pts[1][3], 0.6), blad_c + Vector((0.012, 0.0, 0.0))]
    steps = [(24.53, 0), (24.75, 0), (25.1, 1), (25.6, 1), (26.0, 2), (26.45, 2), (26.85, 3), (27.0, 4), (27.3, 5), (28.1, 5)]
    for sec, i in steps:
        key_loc(xstone, F(sec), path[i])
    ease_all(xstone)
    for sec, g in ((24.53, 1.0), (24.9, 2.2), (25.4, 1.2)):
        key_glow(kid_m, F(sec), g)
    for sec, g in ((24.53, 0.5), (27.1, 0.5), (27.3, 3.0), (27.8, 1.6)):
        key_glow(blad_m, F(sec), g)
    key_vis(kidneys + [bladder, xstone] + ureters, [s8], frame_end)

    # ------------------------------------------------------------ clinic (shot 10)
    cl = P.get_collection("CLINIC_PROPS")
    steel = principled("LITHO_STEEL", (0.78, 0.79, 0.8), rough=0.25, metal=1.0)
    white = principled("LITHO_WHITE", (0.92, 0.93, 0.93), rough=0.35)
    pad = principled("LITHO_PAD", (0.15, 0.30, 0.42), rough=0.45)
    tparts = []

    def bx(name, loc, size, mat):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
        ob = mesh_obj(name, cl, bm, mat, smooth=False)
        ob.location = loc
        md = ob.modifiers.new("bevel", "BEVEL")
        md.width, md.segments = min(size) * 0.2, 3
        tparts.append(ob)
        return ob
    bx("TABLE_PAD", table_c + Vector((0, 0, table_top - 0.04)), (1.95, 0.62, 0.08), pad)
    bx("TABLE_BASE", table_c + Vector((0, 0, table_top - 0.14)), (1.9, 0.56, 0.12), white)
    bx("TABLE_COLUMN", table_c + Vector((0, 0.05, (table_top - 0.2) / 2)), (0.4, 0.35, table_top - 0.2), white)
    bx("TABLE_FOOT", table_c + Vector((0, 0.05, 0.03)), (0.9, 0.6, 0.06), white)
    # shock-wave head on an arm, pressed against his left flank from the camera side
    kid_l_world = lie_loc + Vector((1.085, -0.062, -0.035))
    head_c = kid_l_world + Vector((0.0, -0.20, -0.02))
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=40, radius1=0.11, radius2=0.075, depth=0.12)
    head = mesh_obj("LITHO_HEAD", cl, bm, white)
    head.location = head_c
    head.rotation_euler = (math.radians(90), 0, 0)
    tparts.append(head)
    cush = uv_sphere("LITHO_CUSHION", cl, head_c + Vector((0, 0.07, 0)), 1.0,
                     principled("LITHO_WATER", (0.55, 0.75, 0.9), rough=0.05, transmission=0.8), scale=(0.075, 0.03, 0.075))
    tparts.append(cush)
    arm_pts = [head_c + Vector((0, -0.06, 0)), head_c + Vector((0.05, -0.3, 0.05)), head_c + Vector((0.2, -0.45, -0.2)),
               Vector((head_c.x + 0.25, head_c.y - 0.5, 0.05))]
    tparts.append(smooth_tube("LITHO_ARM", cl, arm_pts, 0.03, steel))
    tparts.append(bx("LITHO_CART", Vector((head_c.x + 0.25, head_c.y - 0.5, 0.25)), (0.45, 0.4, 0.5), white))
    screen = bx("LITHO_SCREEN", Vector((table_c.x + 0.9, table_c.y + 0.55, 1.25)), (0.42, 0.03, 0.28),
                principled("LITHO_SCREEN", (0.02, 0.02, 0.02), rough=0.2))
    scr_glow = principled("LITHO_SCREEN_IMG", (0.2, 0.55, 0.65), emit=2.0, emit_color=(0.25, 0.65, 0.8))
    tparts.append(bx("LITHO_SCREEN_IMG", screen.location + Vector((0, -0.018, 0)), (0.38, 0.004, 0.24), scr_glow))
    tparts.append(smooth_tube("LITHO_SCREEN_POLE", cl, [screen.location - Vector((0, 0, 0.14)),
                                                         Vector((screen.location.x, screen.location.y, 0.0))], 0.02, steel))
    wave_m = glow_material("LITHO_WAVE", (0.45, 0.85, 1.0), 0.0, alpha_base=0.1)
    for i, t0 in enumerate((31.0, 31.45, 31.9)):
        w = ring_glow(f"LITHO_WAVE_{i}", cl, wave_m, 1.0, 0.05)
        w.location = head_c + Vector((0, 0.09, 0))
        w.rotation_euler = (math.radians(90), 0, 0)
        key_scale(w, F(t0), 0.09)
        key_scale(w, F(t0 + 0.45), 0.02)
        key_vis([w], [(F(t0), F(t0 + 0.45))], frame_end)
    for t0 in (31.0, 31.45, 31.9):
        key_glow(wave_m, F(t0), 4.0)
        key_glow(wave_m, F(t0 + 0.45), 0.5)
    key_vis(tparts, [s10], frame_end)

    # Dr. Priya behind the table, looking down at Omar
    pcol = C.append_character("priya", chars)
    pobjs = C.objects_of(pcol)
    C.tune_character(pobjs, "priya")
    parm = pobjs["priya"]
    PR = setup_rig("priya", pobjs)
    parm.location = table_c + Vector((0.55, 0.72, 0))
    parm.rotation_euler = (0, 0, math.radians(-12))
    pose_keys(PR, 1, spine=6, head_down=24, head_right=10, arm_down=36, eyes_down=10)
    pose_keys(PR, s10[1], spine=8, head_down=26, head_right=12, arm_down=36, eyes_down=12)
    blink(parm, F(31.8))
    key_vis([o for o in pcol.all_objects], [s10], frame_end)
    for nm in ("priya.teeth_base", "priya.tongue01"):
        if nm in pobjs:
            pobjs[nm].animation_data_clear()
            pobjs[nm].hide_render = pobjs[nm].hide_viewport = True

    # ------------------------------------------------------------ inside the kidney (2, 3, 4, 11)
    kc = P.get_collection("KIDNEY_INSIDE")
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=5, radius=1.0)
    for v in bm.verts:
        d = v.co.normalized()
        v.co = d * (1.45 + noise.noise(d * 1.6) * 0.28 + noise.noise(d * 5.0) * 0.06)
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    cav = mesh_obj("KID_CAVITY", kc, bm, tissue_material("KID_WALL", (0.58, 0.18, 0.17)))
    cav.location = KID_O
    vol = uv_sphere("KID_URINE", kc, KID_O, 1.05, volume_material("URINE", (1.0, 0.78, 0.22), 0.45), segs=32, rings=16)
    vol.visible_shadow = False
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()

    def wall_point(direction):
        inv = cav.matrix_world.inverted()
        hit, loc, nrm, _ = cav.ray_cast(inv @ KID_O, (inv.to_3x3() @ Vector(direction)).normalized(), depsgraph=dg)
        if not hit:
            sys.exit(f"wall ray missed {direction}")
        return cav.matrix_world @ loc
    G = wall_point((0.15, 0.75, -0.55))       # where the stone grows
    H = wall_point((0.75, 0.55, -0.85))       # opening of the ureter
    n_in = (KID_O - G).normalized()
    stone_r = 0.11
    stone_c = G + n_in * (stone_r * 0.8)
    st_m, st_emit = stone_material("STONE")
    meshes = stone_meshes("STONE", 3)
    stone, spikes = make_stone("STONE", kc, stone_c, stone_r, st_m, 3, meshes)
    # opening: dark hole with a soft rim
    n_h = (KID_O - H).normalized()
    hole_m = principled("URETER_HOLE", (0.02, 0.005, 0.005), rough=0.6)
    hole = uv_sphere("KID_HOLE", kc, H + n_h * 0.01, 1.0, hole_m, scale=(0.13, 0.13, 0.02), segs=32, rings=8)
    hole.rotation_euler = n_h.to_track_quat("Z", "Y").to_euler()
    rim = ring_glow("KID_HOLE_RIM", kc, tissue_material("KID_RIM", (0.78, 0.33, 0.30)), 0.13, 0.035)
    rim.location = H + n_h * 0.02
    rim.rotation_euler = hole.rotation_euler
    # crystals drifting in the urine (shot 2) that snap together at "together"
    cry_m = principled("CRYSTAL", (0.95, 0.90, 0.70), rough=0.12, transmission=0.4, emit=0.15, emit_color=(1, 0.9, 0.6))
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
    cry_me = bpy.data.meshes.new("CRYSTAL")
    bm.to_mesh(cry_me)
    bm.free()
    cry_me.materials.append(cry_m)
    crystals = []
    side = n_in.cross(Vector((0, 0, 1))).normalized()
    upv = side.cross(n_in).normalized()
    for i in range(44):
        ob = link(bpy.data.objects.new(f"CRYSTAL_{i}", cry_me), kc)
        start = stone_c + n_in * RNG.uniform(0.05, 0.45) + side * RNG.uniform(-0.45, 0.45) + upv * RNG.uniform(-0.35, 0.35)
        home = stone_c + Vector((RNG.gauss(0, 1), RNG.gauss(0, 1), RNG.gauss(0, 1))).normalized() * RNG.uniform(0.0, stone_r * 0.6)
        drift = start + Vector((RNG.uniform(-0.05, 0.05), RNG.uniform(-0.05, 0.05), RNG.uniform(-0.03, 0.03)))
        r = RNG.uniform(0.010, 0.022)
        ob.scale = (r, r * RNG.uniform(0.6, 1.0), r * RNG.uniform(1.0, 1.6))
        key_loc(ob, SR(2)[0], start)
        key_loc(ob, F(3.6 + RNG.uniform(-0.2, 0.2)), drift)
        key_loc(ob, F(4.25 + RNG.uniform(-0.05, 0.15)), home)
        ob.rotation_euler = (RNG.uniform(0, 6), RNG.uniform(0, 6), RNG.uniform(0, 6))
        ob.keyframe_insert("rotation_euler", frame=SR(2)[0])
        ob.rotation_euler = (RNG.uniform(0, 6), RNG.uniform(0, 6), RNG.uniform(0, 6))
        ob.keyframe_insert("rotation_euler", frame=F(4.4))
        ease_all(ob)
        crystals.append(ob)
    key_vis(crystals, [(SR(2)[0], F(6.9))], frame_end)
    # the clump grows into the stone (shot 3), spikes pop at "spiky"
    for sec, s in ((2.16, 0.0), (4.3, 0.0), (4.45, 0.35), (6.18, 0.42), (7.6, 0.75), (9.3, 1.0), (13.37, 1.0)):
        key_scale(stone, F(sec), stone_r * s)
    for sec, s in ((2.16, 0.6), (8.45, 0.6), (8.75, 1.08), (8.95, 1.0)):
        key_scale(spikes, F(sec), s)
    ease_all(stone)
    ease_all(spikes)
    # shot 4: sits on the wall, cracks free at "breaks", tumbles into the opening
    t_b = 12.29
    path4 = [stone_c, stone_c + n_in * 0.02, stone_c + n_in * 0.22 + (H - G) * 0.3, H + n_h * 0.25, H + n_h * 0.05, H - n_h * 0.2]
    for sec, p in ((10.14, stone_c), (t_b - 0.05, stone_c), (t_b + 0.08, path4[1]), (t_b + 0.45, path4[2]),
                   (12.95, path4[3]), (13.2, path4[4]), (13.37, path4[5])):
        key_loc(stone, F(sec), p)
    stone.rotation_euler = (0, 0, 0)
    stone.keyframe_insert("rotation_euler", frame=F(t_b))
    stone.rotation_euler = (math.radians(160), math.radians(70), math.radians(40))
    stone.keyframe_insert("rotation_euler", frame=F(13.37))
    ease_all(stone)
    for sec, s in ((13.0, stone_r), (13.37, stone_r * 0.7)):
        key_scale(stone, F(sec), s)
    # crack flash + chips
    for sec, e in ((t_b - 0.1, 0.0), (t_b, 3.0), (t_b + 0.35, 0.0)):
        key_socket(st_emit, F(sec), e)
    chips = []
    for i in range(14):
        ch = link(bpy.data.objects.new(f"CHIP_{i}", cry_me), kc)
        d = (n_in * 0.6 + Vector((RNG.gauss(0, 1), RNG.gauss(0, 1), RNG.gauss(0, 1))).normalized()).normalized()
        key_loc(ch, F(t_b), G + n_in * 0.02)
        key_loc(ch, F(t_b + 0.9), G + n_in * 0.02 + d * RNG.uniform(0.08, 0.22))
        for sec, s in ((t_b, 0.0), (t_b + 0.05, RNG.uniform(0.006, 0.012)), (t_b + 0.9, 0.004)):
            key_scale(ch, F(sec), s)
        chips.append(ch)
    key_vis(chips, [(F(t_b), SR(4)[1])], frame_end)
    key_vis([stone, spikes], [(SR(2)[0], SR(4)[1])], frame_end)

    # shot 11: a big stone, focused shock waves, shattered into sand
    G2 = wall_point((-0.55, 0.7, -0.35))
    n2 = (KID_O - G2).normalized()
    big_r = 0.2
    big_c = G2 + n2 * (big_r * 1.1)
    big_m, big_emit = stone_material("BIG_STONE")
    big, big_sp = make_stone("BIG_STONE", kc, big_c, big_r, big_m, 9)
    t_bl, t_sand = 33.25, 34.12
    for sec, dx in ((32.48, 0), (t_bl - 0.02, 0), (t_bl + 0.05, 0.012), (t_bl + 0.12, -0.01), (t_bl + 0.2, 0.008),
                    (33.75, -0.006), (33.85, 0.01), (34.0, -0.01)):
        key_loc(big, F(sec), big_c + Vector((dx, dx * 0.5, -dx * 0.3)))
    for sec, e in ((32.48, 0.0), (t_bl - 0.05, 0.0), (t_bl + 0.05, 2.5), (33.6, 0.6), (33.9, 1.5), (t_sand, 6.0)):
        key_socket(big_emit, F(sec), e)
    key_vis([big, big_sp], [(SR(11)[0], F(t_sand))], frame_end)
    sw_m = glow_material("SHOCKWAVE", (0.55, 0.85, 1.0), 0.0, alpha_base=0.03)
    waves = []
    for i, t0 in enumerate((32.55, 32.85, 33.05, 33.55, 33.8)):
        w = uv_sphere(f"SHOCKWAVE_{i}", kc, big_c, 1.0, sw_m, segs=48, rings=24)
        key_scale(w, F(t0), 0.9)
        key_scale(w, F(t0 + 0.32), big_r * 1.05)
        key_vis([w], [(F(t0), F(t0 + 0.32))], frame_end)
        waves.append(w)
    for t0 in (32.55, 32.85, 33.05, 33.55, 33.8):
        key_glow(sw_m, F(t0), 0.4)
        key_glow(sw_m, F(t0 + 0.3), 3.5)
        key_glow(sw_m, F(t0 + 0.33), 0.0)
    sand_m = principled("SAND", (0.70, 0.55, 0.30), rough=0.5, emit=0.2, emit_color=(1.0, 0.6, 0.2))
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
    for v in bm.verts:
        v.co *= RNG.uniform(0.8, 1.2)
    sand_me = bpy.data.meshes.new("SAND")
    bm.to_mesh(sand_me)
    bm.free()
    sand_me.materials.append(sand_m)
    grains = []
    for i in range(260):
        g = link(bpy.data.objects.new(f"SAND_{i}", sand_me), kc)
        d = Vector((RNG.gauss(0, 1), RNG.gauss(0, 1), RNG.gauss(0, 1))).normalized()
        p0 = big_c + d * RNG.uniform(0, big_r * 0.9)
        p1 = p0 + (d * 0.6 + n2 * 0.4).normalized() * RNG.uniform(0.05, 0.28) + Vector((0, 0, -RNG.uniform(0.0, 0.08)))
        key_loc(g, F(t_sand), p0)
        key_loc(g, SR(11)[1], p1)
        r = RNG.uniform(0.005, 0.013)
        key_scale(g, F(t_sand), r)
        g.rotation_euler = (RNG.uniform(0, 6), RNG.uniform(0, 6), 0)
        g.keyframe_insert("rotation_euler", frame=F(t_sand))
        g.rotation_euler = (RNG.uniform(0, 6), RNG.uniform(0, 6), RNG.uniform(0, 6))
        g.keyframe_insert("rotation_euler", frame=SR(11)[1])
        for fc in P.iter_fcurves(g.animation_data.action):
            for kp in fc.keyframe_points:
                kp.interpolation = "BEZIER"
                kp.easing = "EASE_OUT"
        grains.append(g)
    key_vis(grains, [(F(t_sand) + 1, SR(11)[1])], frame_end)
    kid_lights = [point_light("KID_LIGHT_A", kc, KID_O + Vector((-0.2, -0.3, 0.4)), 35, (1.0, 0.85, 0.7), 0.3),
                  point_light("KID_LIGHT_B", kc, KID_O + Vector((0.4, 0.2, -0.2)), 15, (1.0, 0.7, 0.5), 0.3),
                  point_light("KID_LIGHT_C", kc, KID_O + n_in * 0.4 + Vector((0, 0, 0.2)) + (G - KID_O) * 0.3, 18, (1.0, 0.95, 0.85), 0.2),
                  point_light("KID_LIGHT_D", kc, big_c + n2 * 0.55 + Vector((0.1, 0, 0.25)), 22, (1.0, 0.95, 0.85), 0.2)]
    kid_objs = [cav, vol, hole, rim] + kid_lights
    key_vis(kid_objs, ranges(2, 3, 4, 11), frame_end)

    # ------------------------------------------------------------ ureter section (5, 6)
    uc = P.get_collection("URETER")
    muc_m = tissue_material("URETER_MUCOSA", (0.86, 0.45, 0.45), wet=0.18, world=True, scale=4.0)
    mus_m = tissue_material("URETER_MUSCLE", (0.62, 0.14, 0.15), wet=0.35, world=True, scale=4.0)
    fat_m = principled("URETER_FAT", (0.95, 0.78, 0.40), rough=0.45, sss=0.2)
    r_in, r_mid, r_out = 0.075, 0.098, 0.15
    n_rings, z_top, z_bot = 60, 0.95, -0.95
    dz = (z_top - z_bot) / n_rings

    def half_annulus(name, r0, r1, h, mat):
        bm = bmesh.new()
        seg = 24
        rows = []
        for zz in (-h / 2, h / 2):
            ring = []
            for i in range(seg + 1):
                a = math.pi * i / seg
                for rr in (r0, r1):
                    ring.append(bm.verts.new((rr * math.cos(a), rr * math.sin(a), zz)))
            rows.append(ring)
        for i in range(seg):
            a0, a1 = 2 * i, 2 * (i + 1)
            lo, hi = rows
            for fv in ((lo[a0], lo[a1], hi[a1], hi[a0]), (lo[a0 + 1], hi[a0 + 1], hi[a1 + 1], lo[a1 + 1])):
                bm.faces.new(fv).smooth = True       # inner / outer wall: smooth
            for fv in ((lo[a0], lo[a0 + 1], lo[a1 + 1], lo[a1]), (hi[a0], hi[a1], hi[a1 + 1], hi[a0 + 1])):
                bm.faces.new(fv).smooth = False      # caps: flat, or they shade dark bands
        for j, a in ((0, 0), (2 * seg, 2 * seg)):
            lo, hi = rows
            bm.faces.new((lo[a], hi[a], hi[a + 1], lo[a + 1]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(mat)
        return me
    muc_me = half_annulus("URETER_MUC", r_in, r_mid, dz * 1.25, muc_m)
    mus_me = half_annulus("URETER_MUS", r_mid, r_out, dz * 1.25, mus_m)
    rings = []
    ure_objs = []
    for i in range(n_rings):
        z = z_top - (i + 0.5) * dz
        e = empty(f"URE_RING_{i:02d}", URE_O + Vector((0, 0, z)), uc, 0.01)
        a = link(bpy.data.objects.new(f"URE_MUC_{i:02d}", muc_me), uc)
        b = link(bpy.data.objects.new(f"URE_MUS_{i:02d}", mus_me), uc)
        a.parent = b.parent = e
        rings.append((e, z))
        ure_objs += [a, b]
    # fat around the tube (back half only) so the cut reads as tissue
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector((4.0, 0.35, 5.0)), verts=bm.verts)
    fat = mesh_obj("URETER_FAT", uc, bm, fat_m, smooth=False)
    fat.location = URE_O + Vector((0, 0.36, 0))
    ure_objs.append(fat)
    ust, ust_sp = make_stone("URE_STONE", uc, URE_O, 0.11, st_m, 3, meshes)
    ure_objs += [ust, ust_sp]
    irr_m = glow_material("URE_IRRITATION", (1.0, 0.15, 0.08), 0.0, alpha_base=0.0)
    irr = ring_glow("URE_IRRITATION", uc, irr_m, 0.125, 0.012)
    ure_objs.append(irr)

    # stone height over time (shots 5-6): slow creep, then a push with each muscle wave
    zs_keys = [(13.37, 0.42), (18.19, 0.30), (19.15, 0.30), (19.55, 0.16), (20.25, 0.16), (20.75, 0.0), (21.1, -0.02)]

    def zs_at(t):
        for (t0, z0), (t1, z1) in zip(zs_keys, zs_keys[1:]):
            if t0 <= t <= t1:
                u = (t - t0) / (t1 - t0)
                u = u * u * (3 - 2 * u)
                return z0 + (z1 - z0) * u
        return zs_keys[-1][1]
    waves_t = [(18.35, 19.55), (19.55, 20.75)]   # wave travels from the top down to the stone

    def wave_z(t):
        for t0, t1 in waves_t:
            if t0 <= t <= t1:
                u = (t - t0) / (t1 - t0)
                return z_top - (z_top - (zs_at(t1) + 0.16)) * u
        return None
    stone_fac = 0.11 / r_in
    for f in range(SR(5)[0], SR(6)[1] + 1, 2):
        t = (f - 1) / FPS
        zs = zs_at(t)
        wz = wave_z(t)
        for e, z in rings:
            s = 1.0 + (stone_fac * 0.98 - 1.0) * math.exp(-((z - zs) / 0.10) ** 2)
            if wz is not None:
                s -= 0.32 * math.exp(-((z - wz) / 0.07) ** 2)
            e.scale = (s, s, 1.0)
            e.keyframe_insert("scale", frame=f)
        ust.location = URE_O + Vector((0, 0, zs))
        ust.keyframe_insert("location", frame=f)
        irr.location = URE_O + Vector((0, 0.004, zs))   # a level band in the wall, not spinning with the stone
        irr.keyframe_insert("location", frame=f)
    for sec, rot in ((13.37, (0.3, 0.2, 0.0)), (21.1, (0.9, 0.7, 1.2))):
        ust.rotation_euler = rot
        ust.keyframe_insert("rotation_euler", frame=F(sec))
    for sec, g in ((13.37, 0.0), (14.9, 0.0), (15.3, 0.4), (19.4, 0.4), (19.55, 3.0), (19.9, 0.6), (20.6, 0.6),
                   (20.75, 3.5), (21.1, 1.0)):
        key_glow(irr_m, F(sec), g)
    # "a few millimeters wide": a measuring line across the empty tube below the stone
    dim_m = glow_material("DIM_LINE", (1.0, 1.0, 1.0), 0.0, alpha_base=1.0)
    dz_m = -0.42
    dim = [smooth_tube("DIM_LINE", uc, [URE_O + Vector((-r_in, -0.02, dz_m)), URE_O + Vector((r_in, -0.02, dz_m))], 0.005, dim_m)]
    for sx in (-1, 1):
        dim.append(smooth_tube(f"DIM_TICK_{sx}", uc, [URE_O + Vector((sx * r_in, -0.02, dz_m - 0.025)),
                                                       URE_O + Vector((sx * r_in, -0.02, dz_m + 0.025))], 0.0035, dim_m))
    for sec, g in ((16.75, 0.0), (17.0, 4.0), (18.0, 4.0), (18.19, 0.0)):
        key_glow(dim_m, F(sec), g)
    key_vis(dim, [(F(16.75), SR(5)[1])], frame_end)
    ure_lights = area_lights("URE", P.get_collection("URETER_LIGHTS"), URE_O + Vector((0, 0.05, 0.1)),
                             [("KEY", (-0.8, -1.2, 0.8), (1.0, 0.93, 0.86), 95, 0.9),
                              ("FILL", (1.0, -0.9, -0.2), (0.75, 0.86, 1.0), 30, 1.2),
                              ("TOP", (0.2, -0.3, 1.3), (1.0, 1.0, 1.0), 45, 0.8)])
    key_vis(ure_objs + ure_lights + [e for e, _ in rings], ranges(5, 6), frame_end)

    # ------------------------------------------------------------ toilet (shot 9)
    tc_ = P.get_collection("TOILET")
    bath_b = BATH_O + Vector((1.25, 1.9 - 0.45, 0))
    porc = principled("TOILET_PORCELAIN", (0.96, 0.96, 0.95), rough=0.07)
    tparts = []
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=48, radius1=0.12, radius2=0.19, depth=0.40)
    outer = mesh_obj("TOILET_OUTER", tc_, bm, porc)
    outer.location = bath_b + Vector((0, 0, 0.2))
    outer.scale = (0.85, 1.1, 1.0)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=48, radius1=0.05, radius2=0.165, depth=0.26)
    inner = mesh_obj("TOILET_INNER", tc_, bm, porc)
    inner.location = bath_b + Vector((0, 0, 0.27))
    inner.scale = (0.85, 1.1, 1.0)
    rim_t = ring_glow("TOILET_RIM", tc_, porc, 0.172, 0.022)
    rim_t.location = bath_b + Vector((0, 0, 0.40))
    rim_t.scale = (0.85, 1.1, 1.0)
    seat = ring_glow("TOILET_SEAT", tc_, principled("TOILET_SEAT", (0.97, 0.97, 0.97), rough=0.2), 0.175, 0.028)
    seat.location = bath_b + Vector((0, 0, 0.432))
    seat.scale = (0.85, 1.12, 0.45)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector((0.40, 0.17, 0.38)), verts=bm.verts)
    tank = mesh_obj("TOILET_TANK", tc_, bm, porc, smooth=False)
    tank.location = bath_b + Vector((0, 0.27, 0.62))
    md = tank.modifiers.new("bevel", "BEVEL")
    md.width, md.segments = 0.03, 4
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector((0.36, 0.42, 0.02)), verts=bm.verts)
    lid_t = mesh_obj("TOILET_LID", tc_, bm, principled("TOILET_LID", (0.97, 0.97, 0.97), rough=0.2), smooth=False)
    lid_t.location = bath_b + Vector((0, 0.17, 0.64))
    lid_t.rotation_euler = (math.radians(-80), 0, 0)
    md = lid_t.modifiers.new("bevel", "BEVEL")
    md.width, md.segments = 0.009, 3
    water_m = principled("TOILET_WATER", (0.80, 0.92, 0.95), rough=0.02, transmission=1.0, ior=1.33)
    bm = bmesh.new()
    bmesh.ops.create_circle(bm, cap_ends=True, segments=48, radius=0.115)
    water = mesh_obj("TOILET_WATER", tc_, bm, water_m)
    water_z = 0.30
    water.location = bath_b + Vector((0, -0.01, water_z))
    water.scale = (0.85, 1.05, 1.0)
    tparts += [outer, inner, rim_t, seat, tank, lid_t, water]
    t_pee = 30.05
    drop_c = bath_b + Vector((0.02, -0.02, water_z))
    pst, pst_sp = make_stone("PEE_STONE", tc_, drop_c + Vector((0, 0, 0.6)), 0.006, st_m, 3, meshes)
    for sec, z in ((28.1, 0.6), (t_pee - 0.25, 0.6), (t_pee, 0.0), (t_pee + 0.25, -0.05), (30.65, -0.06)):
        key_loc(pst, F(sec), drop_c + Vector((0, 0, z)))
    rip_m = principled("RIPPLE", (0.85, 0.93, 0.96), rough=0.02, transmission=1.0, ior=1.33)
    ripples = []
    for i, d in enumerate((0.0, 0.12, 0.24)):
        r = ring_glow(f"RIPPLE_{i}", tc_, rip_m, 1.0, 0.06)
        r.location = drop_c + Vector((0, 0, 0.001))
        key_scale(r, F(t_pee + d), (0.002, 0.002, 0.002))
        key_scale(r, F(t_pee + d + 0.55), (0.09, 0.11, 0.05))
        ripples.append(r)
        key_vis([r], [(F(t_pee + d), SR(9)[1])], frame_end)
    drops = []
    for i in range(9):
        dsp = uv_sphere(f"SPLASH_{i}", tc_, drop_c, 0.0035, rip_m, segs=12, rings=6)
        a = i / 9 * math.tau
        top = drop_c + Vector((math.cos(a) * 0.02, math.sin(a) * 0.02, RNG.uniform(0.04, 0.08)))
        end = drop_c + Vector((math.cos(a) * 0.05, math.sin(a) * 0.05, 0))
        key_loc(dsp, F(t_pee), drop_c)
        key_loc(dsp, F(t_pee + 0.15), top)
        key_loc(dsp, F(t_pee + 0.35), end)
        drops.append(dsp)
    key_vis(drops, [(F(t_pee), F(t_pee + 0.35))], frame_end)
    key_vis(tparts + [pst, pst_sp], [SR(9)], frame_end)
    bowl_light = area_lights("BOWL", P.get_collection("BOWL_LIGHTS"), drop_c,
                             [("KEY", (-0.4, -0.6, 0.9), (1.0, 0.96, 0.9), 40, 0.5)])
    key_vis(bowl_light, [SR(9)], frame_end)

    # ------------------------------------------------------------ cameras
    camera(1, Vector((-0.02, -0.08, 1.40)), 50, 0.95, -24, 4, fstop=2.8)
    az2, el2 = az_el(n_in * 0.85 + side * 0.25 + upv * 0.1)
    camera(2, stone_c + n_in * 0.12, 35, 0.62, az2, el2, fstop=2.8)
    camera(3, stone_c + n_in * 0.03, 50, 0.42, az2 - 8, el2 + 4, fstop=4.0)
    mid4 = stone_c.lerp(H, 0.5) + (n_in + n_h).normalized() * 0.18
    az4, el4 = az_el((n_in + n_h).normalized() * 0.8 + side * 0.4)
    camera(4, mid4, 30, 0.78, az4, el4, fstop=0)
    camera(5, URE_O + Vector((0, 0.04, 0.1)), 50, 0.95, -10, 6)
    camera(6, URE_O + Vector((0, 0.04, 0.15)), 50, 0.78, 8, 4)
    camera(7, Vector((0.05, -0.02, 1.22)), 45, 1.0, 38, 2, fstop=2.8)
    camera(8, Vector((0.0, 0.0, 1.0)), 50, 0.62, -10, 3, fstop=4.0)
    camera(9, drop_c + Vector((0, 0.01, 0.02)), 50, 0.36, -18, 52, fstop=4.0)
    camera(10, table_c + Vector((0.2, 0.15, 1.0)), 35, 2.3, -28, 10, fstop=4.0)
    az11, el11 = az_el(n2 * 0.85 + Vector((0.3, -0.2, 0.15)))
    camera(11, big_c, 35, 0.75, az11, el11, fstop=0)

    # cameras inside the kidney must stay inside the cavity
    for sid in (2, 3, 4, 11):
        cam = bpy.data.objects[f"CAM_S{sid:02d}"]
        for f in SR(sid):
            scene.frame_set(f)
            d = (cam.matrix_world.translation - KID_O).length
            print(f"[kidney] cam {sid} frame {f} dist from cavity centre {d:.2f}")

    scene.camera = bpy.data.objects["CAM_S01"]
    os.makedirs(P.SCENES_DIR, exist_ok=True)
    out = os.path.join(P.SCENES_DIR, f"{PROJECT}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"[kidney] saved {out} ({frame_end} frames)")


main()
