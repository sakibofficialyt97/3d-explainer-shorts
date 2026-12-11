"""
Shared scene-building helpers for project scripts (blender/projects/*.py): materials, keyframes,
visibility, Maya's face/limb keys, x-ray mixing, simple meshes, studio lights.
Copied from the contact-lens build so new projects reuse the same proven pieces.
"""

import math

import bmesh
import bpy
from mathutils import Matrix, Vector  # noqa: F401

import pipeline as P

def node_mat(name):
    m = bpy.data.materials.new(name)
    P.ensure_nodes(m)
    return m, m.node_tree


def principled(name, color, rough=0.5, sss=0.0, metal=0.0, emit=0.0, emit_color=None, alpha=1.0,
               transmission=0.0, ior=1.45, coat=0.0):
    m, nt = node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Base Color"], (*color[:3], 1))
    P.set_input(b, ["Roughness"], rough)
    P.set_input(b, ["Metallic"], metal)
    P.set_input(b, ["IOR"], ior)
    if sss:
        P.set_input(b, ["Subsurface Weight", "Subsurface"], sss)
        P.set_input(b, ["Subsurface Radius"], (1.0, 0.35, 0.2))
        P.set_input(b, ["Subsurface Scale"], 0.002)
    if transmission:
        P.set_input(b, ["Transmission Weight", "Transmission"], transmission)
    if coat:
        P.set_input(b, ["Coat Weight", "Clearcoat"], coat)
    if emit:
        P.set_input(b, ["Emission Color", "Emission"], (*(emit_color or color)[:3], 1))
        P.set_input(b, ["Emission Strength"], emit)
    if alpha < 1.0:
        P.set_input(b, ["Alpha"], alpha)
    return m


def key_vis(objs, ranges, frame_end):
    """Show objects only in the given frame ranges. Only the hide_* curves become constant,
    so the objects' own animation keeps its easing."""
    for obj in objs:
        frames = {1, frame_end + 1}
        for a, b in ranges:
            frames.update({a, b + 1})
        for f in sorted(frames):
            vis = any(a <= f <= b for a, b in ranges)
            obj.hide_render = obj.hide_viewport = not vis
            obj.keyframe_insert("hide_render", frame=f)
            obj.keyframe_insert("hide_viewport", frame=f)
        for fc in P.iter_fcurves(obj.animation_data.action):
            if fc.data_path.startswith("hide_"):
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT"


def link(obj, col):
    col.objects.link(obj)
    return obj


def empty(name, loc, col, size=0.01):
    e = bpy.data.objects.new(name, None)
    e.empty_display_size = size
    e.location = loc
    return link(e, col)


def key_loc(obj, frame, loc):
    obj.location = loc
    obj.keyframe_insert("location", frame=frame)


def key_rot(obj, frame, rot):
    obj.rotation_euler = rot
    obj.keyframe_insert("rotation_euler", frame=frame)


def ease_all(obj):
    """Bezier auto-clamped keys = smooth in/out for every key of an object/bone."""
    ad = obj.animation_data
    if ad and ad.action:
        for fc in P.iter_fcurves(ad.action):
            for kp in fc.keyframe_points:
                kp.interpolation = "BEZIER"
                kp.handle_left_type = kp.handle_right_type = "AUTO_CLAMPED"


def tune_maya(objs):
    """Warmer, livelier skin and a plain grey t-shirt (her fixed look in every shot)."""
    body = objs["maya.body"]
    for n in body.data.materials[0].node_tree.nodes:
        if n.type == "GROUP":
            vals = {"colorMixIn": (0.86, 0.50, 0.40, 1.0), "colorMixInStrength": 0.12,
                    "SSS strength": 0.35, "Roughness": 0.42, "Pore strength": 0.25}
            for k, v in vals.items():
                if k in n.inputs:
                    n.inputs[k].default_value = v
    shirt = objs["maya.female_casualsuit01"]
    shirt.data.materials.clear()
    shirt.data.materials.append(principled("SHIRT", (0.30, 0.32, 0.35), rough=0.85))
    hair = objs["maya.ponytail01"]
    hair.visible_shadow = True


def pose_bone(arm, name):
    pb = arm.pose.bones[name]
    pb.rotation_mode = "XYZ"
    return pb


def key_bone_rot(arm, name, frame, rot):
    pb = pose_bone(arm, name)
    pb.rotation_euler = rot
    pb.keyframe_insert("rotation_euler", frame=frame)


def blink(arm, frame, close_frames=3, hold=1, side=("L", "R"), amount=1.0):
    """Upper lid down + lower lid up, then open. frame = moment the lids start to close."""
    for s in side:
        up, lo = f"orbicularis03.{s}", f"orbicularis04.{s}"
        for f, k in ((frame - 1, 0.0), (frame + close_frames, amount), (frame + close_frames + hold, amount),
                     (frame + 2 * close_frames + hold + 2, 0.0)):
            key_bone_rot(arm, up, f, (math.radians(-32 * k), 0, 0))
            key_bone_rot(arm, lo, f, (math.radians(6 * k), 0, 0))


def frame_from(a, b):
    a = a.normalized()
    b = (b - a * b.dot(a)).normalized()
    return Matrix((a, b, a.cross(b))).transposed()


def add_driver_fac(sock, ctrl, prop):
    fc = sock.driver_add("default_value")
    drv = fc.driver
    drv.type = "AVERAGE"
    var = drv.variables.new()
    var.type = "SINGLE_PROP"
    var.targets[0].id = ctrl
    var.targets[0].data_path = f'["{prop}"]'


def add_xray(mat, ctrl, color=(0.55, 0.9, 1.0), strength=1.6):
    """Mix the material into a glassy x-ray shell, driven by ctrl["xray"] (0 = normal, 1 = x-ray)."""
    nt = mat.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    if not out.inputs["Surface"].links:
        return
    src = out.inputs["Surface"].links[0].from_socket
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    pw = nt.nodes.new("ShaderNodeMath")
    pw.operation = "POWER"
    pw.inputs[1].default_value = 2.2
    nt.links.new(lw.outputs["Facing"], pw.inputs[0])
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*color, 1)
    em.inputs["Strength"].default_value = strength
    ghost = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(pw.outputs[0], ghost.inputs[0])
    nt.links.new(tr.outputs[0], ghost.inputs[1])
    nt.links.new(em.outputs[0], ghost.inputs[2])
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(src, mix.inputs[1])
    nt.links.new(ghost.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    add_driver_fac(mix.inputs[0], ctrl, "xray")


def uv_sphere(name, col, loc, radius, mat, scale=(1, 1, 1), segs=48, rings=24):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=rings, radius=radius)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = link(bpy.data.objects.new(name, me), col)
    ob.location = loc
    ob.scale = scale
    ob.data.materials.append(mat)
    return ob


def tube(name, col, pts, radius, mat, res=10):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 4
    cu.resolution_u = res
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for p, c in zip(sp.points, pts):
        p.co = (*c, 1)
    sp.use_smooth = True
    ob = link(bpy.data.objects.new(name, cu), col)
    ob.data.materials.append(mat)
    return ob


def smooth_tube(name, col, pts, radius, mat):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 4
    cu.resolution_u = 16
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(pts) - 1)
    for bp, c in zip(sp.bezier_points, pts):
        bp.co = c
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    ob = link(bpy.data.objects.new(name, cu), col)
    ob.data.materials.append(mat)
    return ob


def glow_material(name, color, strength, alpha_base=0.0):
    """Translucent glowing anatomy highlight (fresnel edges brighter)."""
    m, nt = node_mat(name)
    n = nt.nodes
    for x in list(n):
        if x.type != "OUTPUT_MATERIAL":
            n.remove(x)
    out = n["Material Output"]
    lw = n.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.4
    add = n.new("ShaderNodeMath")
    add.operation = "ADD"
    add.inputs[1].default_value = alpha_base
    nt.links.new(lw.outputs["Facing"], add.inputs[0])
    tr = n.new("ShaderNodeBsdfTransparent")
    em = n.new("ShaderNodeEmission")
    em.name = "GLOW"
    em.inputs["Color"].default_value = (*color, 1)
    em.inputs["Strength"].default_value = strength
    mix = n.new("ShaderNodeMixShader")
    nt.links.new(add.outputs[0], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return m


def key_glow(mat, frame, strength):
    sock = mat.node_tree.nodes["GLOW"].inputs["Strength"]
    sock.default_value = strength
    sock.keyframe_insert("default_value", frame=frame)


def studio_lights(col, target):
    t = Vector(target)
    specs = [("KEY", (-0.9, -1.1, 0.9), (1.0, 0.9, 0.8), 110, 0.8),
             ("FILL", (1.1, -0.8, 0.1), (0.75, 0.86, 1.0), 30, 1.0),
             ("RIM", (0.5, 1.1, 0.7), (1.0, 1.0, 1.0), 160, 0.6),
             ("RIM2", (-0.8, 0.9, 0.3), (0.85, 0.95, 1.0), 70, 0.6)]
    for name, off, color, power, size in specs:
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy, ld.color, ld.size = power, color, size
        lo = link(bpy.data.objects.new(name, ld), col)
        lo.location = t + Vector(off)
        lo.rotation_euler = (t - lo.location).to_track_quat("-Z", "Y").to_euler()
