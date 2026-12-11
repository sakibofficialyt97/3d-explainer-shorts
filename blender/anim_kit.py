"""
Reusable animation helpers for project scripts (MPFB rig posing, cameras, shake, lights).
First used by falling_elevator.py; kidney_stones.py has older copies of the same ideas.

    import anim_kit as A
    R = A.Rig(arm); R.measure_all()
    A.pose_keys(R, frame, spine=10, head_down=20, arm_down=45)
"""

import math
import random

import bmesh
import bpy
from mathutils import Vector

import pipeline as P
from scene_kit import empty, key_bone_rot, link, pose_bone

SENSOR_H = 36.0 * 1080 / 1920   # sensor height used by pipeline.build_camera for a 9:16 frame


# ------------------------------------------------------------------ small keyframe helpers
def key_scale(ob, frame, s):
    ob.scale = (s, s, s) if isinstance(s, (int, float)) else s
    ob.keyframe_insert("scale", frame=frame)


def key_socket(sock, frame, v):
    sock.default_value = v
    sock.keyframe_insert("default_value", frame=frame)


def key_energy(light_ob, frame, w):
    light_ob.data.energy = w
    light_ob.data.keyframe_insert("energy", frame=frame)


def set_interp(idblock, kind="CONSTANT", paths=None):
    ad = idblock.animation_data
    if ad and ad.action:
        for fc in P.iter_fcurves(ad.action):
            if paths is None or fc.data_path in paths:
                for kp in fc.keyframe_points:
                    kp.interpolation = kind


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


def az_el(v):
    v = Vector(v).normalized()
    return math.degrees(math.atan2(v.x, -v.y)), math.degrees(math.asin(max(-1, min(1, v.z))))


def no_camera(ob):
    """Wall the camera sits behind: invisible to camera rays, still blocks light and shows in reflections."""
    ob.visible_camera = False
    return ob


# ------------------------------------------------------------------ cameras
def camera(shots, fps, moves, sid, focus_loc, lens, frame_width, az, el, fstop=0):
    col = P.get_collection("CAMERAS")
    focus = empty(f"FOCUS_S{sid:02d}", focus_loc, col, 0.005)
    return P.build_camera(shots[sid], fps, focus, col, moves[sid], lens=lens, frame_width=frame_width,
                          az=az, el=el, fstop=fstop)


def camera_at(shots, fps, moves, sid, cam_pos, focus_loc, lens, fstop=0):
    """Camera placed by position + look-at point (the pipeline wants focus/frame width/az/el)."""
    v = Vector(cam_pos) - Vector(focus_loc)
    az, el = az_el(v)
    fw = v.length * SENSOR_H / lens
    return camera(shots, fps, moves, sid, focus_loc, lens, fw, az, el, fstop)


def add_shake(cam, f0, f1, amp, freq=9.0, decay=0.0, seed=1, fps=30):
    """Hand-held / impact shake added on top of the camera's baked per-frame location keys."""
    rnd = random.Random(seed)
    ph = [rnd.uniform(0, 100) for _ in range(6)]
    act = cam.animation_data.action
    curves = {fc.array_index: fc for fc in P.iter_fcurves(act) if fc.data_path == "location"}
    for fc in curves.values():
        for kp in fc.keyframe_points:
            f = kp.co.x
            if f0 <= f <= f1:
                t = (f - f0) / fps
                a = amp * (math.exp(-decay * t) if decay else 1.0)
                i = fc.array_index
                n = (math.sin(t * freq * 6.283 + ph[i]) * 0.6 + math.sin(t * freq * 2.7 * 6.283 + ph[i + 3]) * 0.4)
                kp.co.y += a * n
                kp.handle_left.y += a * n
                kp.handle_right.y += a * n


# ------------------------------------------------------------------ lights
def area(name, col, loc, aim, power, color=(1, 1, 1), size=1.0, size_y=None):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy, ld.color, ld.size = power, color, size
    if size_y:
        ld.shape, ld.size_y = "RECTANGLE", size_y
    lo = link(bpy.data.objects.new(name, ld), col)
    lo.location = loc
    lo.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return lo


def point(name, col, loc, power, color=(1, 1, 1), size=0.1):
    ld = bpy.data.lights.new(name, "POINT")
    ld.energy, ld.color, ld.shadow_soft_size = power, color, size
    lo = link(bpy.data.objects.new(name, ld), col)
    lo.location = loc
    return lo


def spot(name, col, loc, aim, power, color=(1, 1, 1), angle=30, blend=0.3, size=0.1):
    ld = bpy.data.lights.new(name, "SPOT")
    ld.energy, ld.color, ld.shadow_soft_size = power, color, size
    ld.spot_size, ld.spot_blend = math.radians(angle), blend
    lo = link(bpy.data.objects.new(name, ld), col)
    lo.location = loc
    lo.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return lo


# ------------------------------------------------------------------ MPFB rig posing
class Rig:
    """Posing helpers for an MPFB 'default' rig. Rotation signs are measured, never assumed."""

    def __init__(self, arm):
        self.arm = arm
        self.sign = {}

    def world(self, bone, tail=True):
        bpy.context.view_layer.update()
        pb = self.arm.pose.bones[bone]
        return self.arm.matrix_world @ (pb.tail if tail else pb.head)

    def measure(self, key, bone, axis, probe, test):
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

    def measure_all(self):
        fwd = lambda b, a: a.y < b.y  # noqa: E731  (toward -Y = the character's front, in rest pose)
        self.measure("spine_fwd", "spine03", 0, "head", fwd)
        self.measure("head_down", "head", 0, "eye.R", lambda b, a: a.z < b.z)
        self.measure("head_right", "head", 1, "eye.R", lambda b, a: a.x < b.x)
        self.measure("armL_down", "upperarm01.L", 2, "wrist.L", lambda b, a: a.z < b.z)
        self.measure("armR_down", "upperarm01.R", 2, "wrist.R", lambda b, a: a.z < b.z)
        self.measure("thighL_fwd", "upperleg01.L", 0, "lowerleg01.L", fwd)
        self.measure("thighR_fwd", "upperleg01.R", 0, "lowerleg01.R", fwd)
        self.measure("kneeL_back", "lowerleg01.L", 0, "foot.L", lambda b, a: a.y > b.y)
        self.measure("kneeR_back", "lowerleg01.R", 0, "foot.R", lambda b, a: a.y > b.y)
        return self.sign


def pose_keys(R, frame, spine=0.0, head_down=0.0, head_right=0.0, arm_down=30.0, eyes_down=0.0,
              thigh=0.0, knee=0.0, thigh_spread=0.0):
    """Key a full-body pose. thigh = degrees the thighs swing forward, knee = degrees the shins fold back."""
    s = R.sign
    for b, w in (("spine05", 0.25), ("spine04", 0.3), ("spine03", 0.3), ("spine02", 0.15)):
        key_bone_rot(R.arm, b, frame, (math.radians(spine * w) * s["spine_fwd"], 0, 0))
    key_bone_rot(R.arm, "head", frame, (math.radians(head_down) * s["head_down"], math.radians(head_right) * s["head_right"], 0))
    key_bone_rot(R.arm, "neck02", frame, (math.radians(head_down * 0.4) * s["head_down"], 0, 0))
    key_bone_rot(R.arm, "upperarm01.L", frame, (0, 0, math.radians(arm_down) * s["armL_down"]))
    key_bone_rot(R.arm, "upperarm01.R", frame, (0, 0, math.radians(arm_down) * s["armR_down"]))
    for sd in ("L", "R"):
        key_bone_rot(R.arm, f"eye.{sd}", frame, (math.radians(-eyes_down), 0, 0))
        spread = math.radians(thigh_spread) * (1 if sd == "L" else -1)
        key_bone_rot(R.arm, f"upperleg01.{sd}", frame, (math.radians(thigh) * s[f"thigh{sd}_fwd"], 0, spread))
        key_bone_rot(R.arm, f"lowerleg01.{sd}", frame, (math.radians(knee) * s[f"knee{sd}_back"], 0, 0))


def foot_drop(R, frame):
    """Lowest foot height (world z) in the current evaluated pose (call scene.frame_set first)."""
    bpy.context.view_layer.update()
    z = min(R.world("foot.L", tail=False).z, R.world("foot.R", tail=False).z)
    return z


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


# ------------------------------------------------------------------ simple geometry
def arrow(name, col, mat, length, width, head=0.32):
    """Flat 3D arrow pointing +Z from the origin (scale Z to grow it)."""
    bm = bmesh.new()
    hl = length * head
    sl = length - hl
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector((width * 0.45, width * 0.25, sl)), verts=bm.verts)
    bmesh.ops.translate(bm, vec=Vector((0, 0, sl / 2)), verts=bm.verts)
    m = bmesh.ops.create_cone(bm, cap_ends=True, segments=3, radius1=width, radius2=0.0, depth=hl)
    bmesh.ops.scale(bm, vec=Vector((1, 0.25, 1)), verts=m["verts"])
    bmesh.ops.translate(bm, vec=Vector((0, 0, sl + hl / 2)), verts=m["verts"])
    return mesh_obj(name, col, bm, mat, smooth=False)


def burst(name, col, mat, center, count, speed, f0, fps, life=0.6, gravity=-6.0, size=0.006, seed=3,
          spread=Vector((1, 1, 1)), bias=Vector((0, 0, 0))):
    """Keyframed spark / debris burst: small spheres flying out from `center` with gravity, shrinking to 0."""
    rnd = random.Random(seed)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    objs = []
    steps = 6
    for i in range(count):
        ob = link(bpy.data.objects.new(f"{name}_{i}", me), col)
        d = Vector((rnd.gauss(0, 1) * spread.x, rnd.gauss(0, 1) * spread.y, rnd.gauss(0, 1) * spread.z)).normalized()
        v = (d + bias) * speed * rnd.uniform(0.4, 1.0)
        lf = life * rnd.uniform(0.6, 1.2)
        start = f0 + rnd.randint(0, 2)
        s0 = size * rnd.uniform(0.6, 1.4)
        ob.scale = (0, 0, 0)
        ob.location = center
        ob.keyframe_insert("scale", frame=start - 1)
        ob.keyframe_insert("location", frame=start - 1)
        for k in range(steps + 1):
            t = lf * k / steps
            p = Vector(center) + v * t + Vector((0, 0, 0.5 * gravity * t * t))
            ob.location = p
            ob.keyframe_insert("location", frame=start + round(t * fps))
            sc = s0 * (1 - k / steps) if k else s0
            ob.scale = (sc, sc, sc * 2.5) if k else (s0, s0, s0)
            ob.keyframe_insert("scale", frame=start + round(t * fps))
        objs.append(ob)
    return objs
