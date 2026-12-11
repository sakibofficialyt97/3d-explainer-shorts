"""
"Can A Contact Lens Get Lost Behind Your Eye? 😨" (original script and design).

    blender --background --python blender/projects/contact_lens.py

Builds blender/scenes/contact-lens.blend from studio/public/projects/contact-lens/shots.json:
  * Maya (blender/characters.py, MPFB2 human): inserts a lens, blinks, eye drops
  * a real-size soft contact lens (14 mm, handling tint) on her fingertip / cornea
  * an x-ray head for the "lost inside your head" fear (shots 3-4)
  * an eye cross-section with the conjunctiva and its fornix pocket (shots 4-8)
  * one camera per shot with the house camera moves (pipeline.build_camera)

Render with the normal pipeline:
    blender --background --python blender/pipeline.py -- render --project contact-lens --engine cycles
"""

import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import characters as C  # noqa: E402
import pipeline as P  # noqa: E402

PROJECT = "contact-lens"
DATA = json.load(open(os.path.join(P.PROJECTS_DIR, PROJECT, "shots.json"), encoding="utf-8"))
FPS = DATA["fps"]
SHOTS = {s["id"]: s for s in DATA["shots"]}
SR = lambda sid: P.shot_frames(SHOTS[sid], FPS)  # noqa: E731
T0 = lambda sid: SHOTS[sid]["start"]  # noqa: E731
F = lambda sec: round(sec * FPS) + 1  # noqa: E731  (seconds -> frame, frame 1 = 0 s)
FS = lambda sid, sec: F(T0(sid) + sec)  # noqa: E731  (seconds into a shot -> frame)

# Maya's right eye (the one she puts the lens in), from the MPFB rig.
EYE_C = Vector((-0.0279, -0.1048, 1.4155))   # rotation centre of the eyeball
EYE_R = 0.0152                                # sclera radius
CORNEA_R = 0.0163                             # cornea apex distance from the centre
LENS_DIAM = 0.0140
LENS_CURVE = 0.0086                           # base curve radius


# ----------------------------------------------------------------------- helpers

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


# ------------------------------------------------------------------------- lens

def lens_mesh(name, col, mat, curve=LENS_CURVE, diam=LENS_DIAM, thick=0.00018, fit_curve=None, half_x=False):
    """Soft lens: spherical cap, apex at the origin pointing -Y, concave side towards +Y.
    fit_curve adds a shape key "fit": the same lens relaxed to a flatter curve (lying on the
    white of the eye instead of the cornea). half_x keeps only x <= 0 (for the cut-away)."""
    rings, segs = 16, 72

    def cap(c):
        pts = [(0.0, 0.0, 0.0)]
        for i in range(1, rings + 1):
            rho = (diam / 2) * i / rings
            y = c - math.sqrt(max(c * c - rho * rho, 0.0))
            for j in range(segs):
                a = 2 * math.pi * j / segs
                pts.append((rho * math.cos(a), y, rho * math.sin(a)))
        return pts
    base = cap(curve)
    me = bpy.data.meshes.new(name)
    faces = []
    for j in range(segs):
        faces.append((0, 1 + (j + 1) % segs, 1 + j))
    for i in range(rings - 1):
        for j in range(segs):
            a = 1 + i * segs + j
            b = 1 + i * segs + (j + 1) % segs
            faces.append((a, b, b + segs, a + segs))
    me.from_pydata(base, [], faces)
    for p in me.polygons:
        p.use_smooth = True
    ob = link(bpy.data.objects.new(name, me), col)
    if fit_curve:
        ob.shape_key_add(name="Basis")
        sk = ob.shape_key_add(name="fit")
        for v, co in zip(sk.data, cap(fit_curve)):
            v.co = co
    if half_x:
        # hide the +x half with a boolean-free trick: a Bisect via Geometry is overkill; delete faces
        # whose centre is at x > 0 (the mesh is symmetric, an even segment count keeps the cut clean)
        import bmesh as _bm
        if not fit_curve:
            bm = _bm.new()
            bm.from_mesh(me)
            _bm.ops.delete(bm, geom=[f for f in bm.faces if f.calc_center_median().x > 1e-9], context="FACES")
            bm.to_mesh(me)
            bm.free()
        else:
            mask = ob.vertex_groups.new(name="keep")
            mask.add([v.index for v in me.vertices if v.co.x <= 1e-9], 1.0, "REPLACE")
            mm = ob.modifiers.new("half", "MASK")
            mm.vertex_group = "keep"
    sol = ob.modifiers.new("thick", "SOLIDIFY")
    sol.thickness = thick
    sol.offset = 1.0
    ob.modifiers.new("smooth", "SUBSURF").levels = 1
    ob.data.materials.append(mat)
    return ob


def key_fit(ob, frame, v):
    kb = ob.data.shape_keys.key_blocks["fit"]
    kb.value = v
    kb.keyframe_insert("value", frame=frame)


def lens_material(name="LENS", glow=2.5):
    """Clear soft lens with the faint blue handling tint real lenses have, bright rim."""
    m, nt = node_mat(name)
    n = nt.nodes
    b = n["Principled BSDF"]
    P.set_input(b, ["Base Color"], (0.70, 0.88, 1.0, 1))
    P.set_input(b, ["Roughness"], 0.03)
    P.set_input(b, ["IOR"], 1.42)
    P.set_input(b, ["Transmission Weight", "Transmission"], 1.0)
    P.set_input(b, ["Coat Weight", "Clearcoat"], 0.3)
    # Rim glint so the thin lens reads on screen (the competitor exaggerates small props).
    lw = n.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.45
    ramp = n.new("ShaderNodeMath")
    ramp.operation = "POWER"
    nt.links.new(lw.outputs["Facing"], ramp.inputs[0])
    ramp.inputs[1].default_value = 2.0
    em = n.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.65, 0.85, 1.0, 1)
    em.inputs["Strength"].default_value = glow
    mix = n.new("ShaderNodeMixShader")
    nt.links.new(ramp.outputs[0], mix.inputs[0])
    nt.links.new(b.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    out = n["Material Output"]
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    m["rim_mix"] = mix.name
    return m


# ------------------------------------------------------------------------- Maya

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


def setup_arm_ik(arm, col):
    """Right hand on an IK target (elbow kept low by the pole). The hand's orientation comes from
    HAND_ORIENT, an empty whose rotation is solved so the index finger points along the approach
    direction with the palm turned up (see orient_hand)."""
    tgt = empty("IK_HAND_R", (-0.2, -0.3, 1.1), col)
    pole = empty("POLE_R", (-0.30, -0.45, 0.55), col)
    ik = arm.pose.bones["lowerarm02.R"].constraints.new("IK")
    ik.target = tgt
    ik.pole_target = pole
    ik.pole_angle = math.radians(-90)
    ik.chain_count = 4
    orient = empty("HAND_ORIENT", (0, 0, 0), col)
    orient.rotation_mode = "QUATERNION"
    cr = arm.pose.bones["wrist.R"].constraints.new("COPY_ROTATION")
    cr.target = orient
    # Index straight, other fingers curled into the palm (+X curls towards the palm), thumb resting.
    for f, curl in ((2, 0.0), (3, 1.0), (4, 1.05), (5, 1.1), (1, 0.35)):
        for j in (1, 2, 3):
            pose_bone(arm, f"finger{f}-{j}.R").rotation_euler = (math.radians(75 * curl), 0, 0)
    return tgt, orient


def frame_from(a, b):
    a = a.normalized()
    b = (b - a * b.dot(a)).normalized()
    return Matrix((a, b, a.cross(b))).transposed()


def orient_hand(arm, orient, finger_dir, palm_dir):
    """Rotation for the wrist bone so its index finger points along finger_dir, palm towards palm_dir."""
    bones = arm.data.bones
    wrist = bones["wrist.R"].matrix_local.to_3x3()
    f_world_rest = (bones["finger2-3.R"].tail_local - bones["metacarpal2.R"].head_local).normalized()
    p_world_rest = bones["metacarpal2.R"].matrix_local.to_3x3().col[2].normalized()
    inv = wrist.inverted()
    f_local, p_local = inv @ f_world_rest, inv @ p_world_rest
    rot = frame_from(finger_dir, palm_dir) @ frame_from(f_local, p_local).transposed()
    orient.rotation_quaternion = rot.to_quaternion()


def fingertip(arm):
    bpy.context.view_layer.update()
    pb = arm.pose.bones["finger2-3.R"]
    return arm.matrix_world @ pb.tail


def solve_hand(arm, tgt, want, iters=6):
    """Move the IK target until the index fingertip sits at `want`."""
    for _ in range(iters):
        err = want - fingertip(arm)
        if err.length < 0.0005:
            break
        tgt.location += err


# ------------------------------------------------------------------------ x-ray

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


def revolve_profile(name, col, pts_ur, center, mat, steps=96):
    """Surface of revolution around the eye's forward axis (-Y through center).
    pts_ur: list of (u forward, rho radial)."""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    rings = []
    for (u, rho) in pts_ur:
        row = []
        for j in range(steps):
            a = 2 * math.pi * j / steps
            row.append(bm.verts.new((center.x + rho * math.cos(a), center.y - u, center.z + rho * math.sin(a))))
        rings.append(row)
    for i in range(len(rings) - 1):
        for j in range(steps):
            bm.faces.new((rings[i][j], rings[i][(j + 1) % steps], rings[i + 1][(j + 1) % steps], rings[i + 1][j]))
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = link(bpy.data.objects.new(name, me), col)
    ob.data.materials.append(mat)
    return ob


# -------------------------------------------------------------- cross-section
# A cut through the eye and both eyelids, seen from the side, 10x real size so the thin layers read.

SEC_O = Vector((1.0, 0.0, 1.0))   # eyeball centre of the section model
RS = 0.12                         # eyeball radius
G = 0.012                         # pocket gap between eyeball and lid (exaggerated)
LIMBUS = 35.0                     # cornea/sclera border, degrees from the front
UM, LM = 16.0, -12.0              # lid margins
UF, LF = 100.0, -86.0             # fornix angles (the pocket's dead end)


def polar(deg, r):
    a = math.radians(deg)
    return (r * math.cos(a), r * math.sin(a))          # (u forward, v up)


def to_world(u, v, x=None):
    return Vector((SEC_O.x if x is None else x, SEC_O.y - u, SEC_O.z + v))


def pocket_w(deg):
    """1 inside the pocket, falling smoothly to 0 just past the fornix."""
    if deg >= 0:
        if deg <= UF - 6:
            return 1.0
        if deg >= UF + 6:
            return 0.0
        return 0.5 * (1 + math.cos(math.pi * (deg - (UF - 6)) / 12))
    if deg >= LF + 6:
        return 1.0
    if deg <= LF - 6:
        return 0.0
    return 0.5 * (1 + math.cos(math.pi * ((LF + 6) - deg) / 12))


def arc(d0, d1, rfun, n=None):
    n = n or max(4, int(abs(d1 - d0) / 1.5))
    return [polar(d0 + (d1 - d0) * i / n, rfun(d0 + (d1 - d0) * i / n)) for i in range(n + 1)]


def slab(name, col, pts_uv, depth, mats, x_front=None, z_off=0.0):
    """Extrude a 2D profile (u, v) along -X. Face 0 = cut face (+X, mats[0]), sides mats[1]."""
    x0 = (SEC_O.x if x_front is None else x_front)
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    fr = [bm.verts.new(to_world(u, v, x0)) for u, v in pts_uv]
    bk = [bm.verts.new(to_world(u, v, x0 - depth)) for u, v in pts_uv]
    front = bm.faces.new(fr)
    bm.normal_update()
    if front.normal.x < 0:
        front.normal_flip()
        fr.reverse()
        bk.reverse()
    front.material_index = 0
    back = bm.faces.new(list(reversed(bk)))
    back.material_index = 1
    n = len(fr)
    for i in range(n):
        f = bm.faces.new((fr[i], bk[i], bk[(i + 1) % n], fr[(i + 1) % n]))
        f.material_index = 1
    bm.normal_update()
    for f in bm.faces:
        if f.material_index == 1 and f is not back:
            c = f.calc_center_median()
            # side faces must point outwards from the profile
            pass
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(me)
    bm.free()
    ob = link(bpy.data.objects.new(name, me), col)
    for m in mats:
        ob.data.materials.append(m)
    return ob


def half_mesh(name, col, bm, mats, x_cut):
    """Cut a closed bmesh at x = x_cut, keep x <= x_cut, cap the cut (material 1)."""
    geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
    bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(x_cut, 0, 0), plane_no=(1, 0, 0), clear_outer=True)
    edges = [e for e in bm.edges if e.is_boundary]
    ret = bmesh.ops.holes_fill(bm, edges=edges, sides=0)
    for f in ret["faces"]:
        f.material_index = 1
        f.smooth = False
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        if p.material_index == 0:
            p.use_smooth = True
    ob = link(bpy.data.objects.new(name, me), col)
    for m in mats:
        ob.data.materials.append(m)
    return ob


def radial_material(name, bands, front_color=None, front_deg=LIMBUS, center=None):
    """Colour by distance from the eye centre (object origin): bands = [(r/RS, color), ...] ascending.
    Within front_deg of the forward axis use front_color (aqueous / iris)."""
    m, nt = node_mat(name)
    n = nt.nodes
    b = n["Principled BSDF"]
    P.set_input(b, ["Roughness"], 0.45)
    P.set_input(b, ["Subsurface Weight", "Subsurface"], 0.15)
    P.set_input(b, ["Subsurface Scale"], 0.01)
    tc = n.new("ShaderNodeTexCoord")
    ln = n.new("ShaderNodeVectorMath")
    ln.operation = "LENGTH"
    nt.links.new(tc.outputs["Object"], ln.inputs[0])
    dv = n.new("ShaderNodeMath")
    dv.operation = "DIVIDE"
    dv.inputs[1].default_value = RS
    nt.links.new(ln.outputs["Value"], dv.inputs[0])
    ramp = n.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    els = ramp.color_ramp.elements
    els[0].position, els[0].color = 0.0, (*bands[0][1], 1)
    els[1].position, els[1].color = bands[1][0], (*bands[1][1], 1)
    for pos, c in bands[2:]:
        e = els.new(pos)
        e.color = (*c, 1)
    nt.links.new(dv.outputs[0], ramp.inputs["Fac"])
    color = ramp.outputs["Color"]
    if front_color:
        nrm = n.new("ShaderNodeVectorMath")
        nrm.operation = "NORMALIZE"
        nt.links.new(tc.outputs["Object"], nrm.inputs[0])
        sep = n.new("ShaderNodeSeparateXYZ")
        nt.links.new(nrm.outputs["Vector"], sep.inputs[0])
        neg = n.new("ShaderNodeMath")
        neg.operation = "MULTIPLY"
        neg.inputs[1].default_value = -1.0
        nt.links.new(sep.outputs["Y"], neg.inputs[0])
        gt = n.new("ShaderNodeMath")
        gt.operation = "GREATER_THAN"
        gt.inputs[1].default_value = math.cos(math.radians(front_deg))
        nt.links.new(neg.outputs[0], gt.inputs[0])
        mix = n.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        nt.links.new(gt.outputs[0], mix.inputs["Factor"])
        nt.links.new(color, mix.inputs["A"])
        mix.inputs["B"].default_value = (*front_color, 1)
        color = mix.outputs["Result"]
    nt.links.new(color, b.inputs["Base Color"])
    return m


def tissue_material():
    """Cut tissue: pink muscle/connective tissue with soft mottling."""
    m, nt = node_mat("SEC_TISSUE")
    n = nt.nodes
    b = n["Principled BSDF"]
    P.set_input(b, ["Roughness"], 0.5)
    P.set_input(b, ["Subsurface Weight", "Subsurface"], 0.25)
    P.set_input(b, ["Subsurface Scale"], 0.01)
    P.set_input(b, ["Coat Weight", "Clearcoat"], 0.25)
    noise = n.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 18.0
    noise.inputs["Detail"].default_value = 6.0
    ramp = n.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.62, 0.20, 0.20, 1)
    ramp.color_ramp.elements[1].color = (0.86, 0.42, 0.40, 1)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    return m


def sclera_material():
    """White of the eye with faint veins; iris + pupil in front (seen through the cornea)."""
    m, nt = node_mat("SEC_SCLERA")
    n = nt.nodes
    b = n["Principled BSDF"]
    P.set_input(b, ["Roughness"], 0.25)
    P.set_input(b, ["Subsurface Weight", "Subsurface"], 0.2)
    P.set_input(b, ["Subsurface Scale"], 0.01)
    P.set_input(b, ["Coat Weight", "Clearcoat"], 0.6)
    tc = n.new("ShaderNodeTexCoord")
    wave = n.new("ShaderNodeTexNoise")
    wave.inputs["Scale"].default_value = 9.0
    wave.inputs["Detail"].default_value = 8.0
    wave.inputs["Distortion"].default_value = 2.0
    nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])
    vr = n.new("ShaderNodeValToRGB")
    e = vr.color_ramp.elements
    e[0].position, e[0].color = 0.3, (0.90, 0.74, 0.70, 1)
    e[1].position, e[1].color = 0.7, (0.95, 0.93, 0.90, 1)
    nt.links.new(wave.outputs["Fac"], vr.inputs["Fac"])
    # front: iris (brown) and pupil (black)
    nrm = n.new("ShaderNodeVectorMath")
    nrm.operation = "NORMALIZE"
    nt.links.new(tc.outputs["Object"], nrm.inputs[0])
    sep = n.new("ShaderNodeSeparateXYZ")
    nt.links.new(nrm.outputs["Vector"], sep.inputs[0])
    neg = n.new("ShaderNodeMath")
    neg.operation = "MULTIPLY"
    neg.inputs[1].default_value = -1
    nt.links.new(sep.outputs["Y"], neg.inputs[0])
    fr = n.new("ShaderNodeValToRGB")
    fr.color_ramp.interpolation = "CONSTANT"
    f = fr.color_ramp.elements
    f[0].position, f[0].color = 0.0, (0, 0, 0, 0)
    f[1].position, f[1].color = math.cos(math.radians(LIMBUS)), (0.36, 0.17, 0.06, 1)
    f.new(math.cos(math.radians(14))).color = (0.02, 0.02, 0.02, 1)
    nt.links.new(neg.outputs[0], fr.inputs["Fac"])
    mix = n.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(fr.outputs["Alpha"], mix.inputs["Factor"])
    nt.links.new(vr.outputs["Color"], mix.inputs["A"])
    nt.links.new(fr.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], b.inputs["Base Color"])
    return m


def build_section(col, lens_mat, frame_end):
    skin = principled("SEC_SKIN", (0.86, 0.58, 0.47), rough=0.45, sss=0.3)
    tissue = tissue_material()
    fat = principled("SEC_FAT", (0.95, 0.80, 0.38), rough=0.4, sss=0.2)
    bone = principled("SEC_BONE", (0.93, 0.88, 0.78), rough=0.6)
    sclera = sclera_material()
    eye_cut = radial_material("SEC_EYE_CUT", [(0.0, (0.50, 0.64, 0.72)), (0.90, (0.85, 0.35, 0.22)),
                                              (0.925, (0.35, 0.08, 0.08)), (0.955, (0.95, 0.94, 0.90))],
                              front_color=(0.45, 0.62, 0.74))
    objs = []

    # Eyelids + surrounding tissue: one profile with a notch for the eye and the two pockets.
    def inner_r(deg):
        dn = ((deg + 180.0) % 360.0) - 180.0
        return RS + G * pocket_w(dn)
    outline = []
    outline += [polar(UM, RS + G), polar(UM - 1.5, RS + G + 0.012), polar(UM, RS + G + 0.022)]
    outline += [polar(d, RS + G + 0.022 + 0.014 * math.sin(math.radians((d - UM) * 1.2))) for d in range(int(UM) + 4, 68, 4)]
    outline += [(0.085, 0.165), (0.115, 0.205), (0.128, 0.25), (0.118, 0.30), (0.105, 0.40), (0.10, 0.62)]
    outline += [(-0.55, 0.62), (-0.55, -0.62), (0.09, -0.62), (0.11, -0.40), (0.135, -0.27), (0.13, -0.19)]
    outline += [polar(d, RS + G + 0.02 + 0.012 * math.sin(math.radians((LM - d) * 1.4))) for d in range(-56, int(LM) - 3, 4)]
    outline += [polar(LM, RS + G + 0.018), polar(LM + 1.5, RS + G + 0.01)]
    # inner boundary: lower pocket, round the back of the eye, upper pocket back to the margin
    outline += arc(LM, UM - 360.0, inner_r, n=300)[:-1]
    tissue_ob = slab("SEC_TISSUE", col, outline, 0.30, [tissue, skin])
    objs.append(tissue_ob)

    eps = 0.0006
    # Fat behind the eye and the orbit bone above/below (thin overlays on the cut face).
    fat_pts = arc(118, 242, lambda d: RS + 0.004) + list(reversed(arc(118, 242, lambda d: RS + 0.11)))
    objs.append(slab("SEC_FAT", col, fat_pts, 0.0004, [fat, fat], x_front=SEC_O.x + eps))
    # Skin layer on the lids' outer surface.
    for nm, a0, a1, base in (("SEC_SKIN_UP", UM + 4, 64, 0.022), ("SEC_SKIN_LO", -56, LM - 3, 0.02)):
        if nm.endswith("UP"):
            rf = lambda d: RS + G + base + 0.014 * math.sin(math.radians((d - UM) * 1.2))  # noqa: E731
        else:
            rf = lambda d: RS + G + base + 0.012 * math.sin(math.radians((LM - d) * 1.4))  # noqa: E731
        pts = arc(a0, a1, rf) + list(reversed(arc(a0, a1, lambda d, rf=rf: rf(d) - 0.006)))
        objs.append(slab(nm, col, pts, 0.0004, [skin, skin], x_front=SEC_O.x + eps))

    # Eyeball: closed sphere cut in half, cap coloured by depth (sclera, choroid, retina, vitreous).
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=96, v_segments=48, radius=RS)
    bmesh.ops.translate(bm, verts=bm.verts, vec=SEC_O)
    eye = half_mesh("SEC_EYEBALL", col, bm, [sclera, eye_cut], SEC_O.x)
    eye.data.transform(Matrix.Translation(-SEC_O))
    eye.location = SEC_O
    objs.append(eye)

    # Iris and crystalline lens (overlays on the cut face).
    iris = principled("SEC_IRIS", (0.40, 0.19, 0.07), rough=0.5)
    for sgn in (1, -1):
        pts = [(0.092, sgn * 0.022), (0.098, sgn * 0.022), (0.103, sgn * 0.066), (0.095, sgn * 0.066)]
        objs.append(slab(f"SEC_IRIS_{'U' if sgn > 0 else 'L'}", col, pts, 0.0004, [iris, iris], x_front=SEC_O.x + eps))
    clens = principled("SEC_CLENS", (0.93, 0.85, 0.62), rough=0.15, sss=0.3)
    ell = [(0.068 + 0.021 * math.cos(2 * math.pi * i / 48), 0.046 * math.sin(2 * math.pi * i / 48)) for i in range(48)]
    objs.append(slab("SEC_CLENS", col, ell, 0.0004, [clens, clens], x_front=SEC_O.x + eps))

    # Cornea: clear dome in front of the iris, cut in half.
    lu, lv = polar(LIMBUS, RS)
    apex = RS * 1.085
    c = (apex ** 2 - lu ** 2 - lv ** 2) / (2 * (apex - lu))
    rc = apex - c
    tmax = math.asin(lv / rc)
    bm = bmesh.new()
    rings, segs = 24, 96
    th = 0.006
    outer, inner = [], []
    for i in range(rings + 1):
        t = tmax * i / rings
        ro, ri = [], []
        for j in range(segs):
            a = 2 * math.pi * j / segs
            for lst, r in ((ro, rc), (ri, rc - th)):
                u = c + r * math.cos(t)
                rho = r * math.sin(t)
                lst.append(bm.verts.new(to_world(u, rho * math.sin(a)) + Vector((rho * math.cos(a), 0, 0))))
        outer.append(ro)
        inner.append(ri)
    for grid, flip in ((outer, False), (inner, True)):
        for i in range(rings):
            for j in range(segs):
                q = (grid[i][j], grid[i][(j + 1) % segs], grid[i + 1][(j + 1) % segs], grid[i + 1][j])
                bm.faces.new(tuple(reversed(q)) if flip else q)
    for j in range(segs):
        bm.faces.new((outer[rings][j], outer[rings][(j + 1) % segs], inner[rings][(j + 1) % segs], inner[rings][j]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
    cornea_mat = principled("SEC_CORNEA", (0.80, 0.92, 1.0), rough=0.05, transmission=0.85, ior=1.37, coat=0.5)
    cornea_cut = principled("SEC_CORNEA_CUT", (0.70, 0.86, 0.95), rough=0.2, sss=0.2)
    objs.append(half_mesh("SEC_CORNEA", col, bm, [cornea_mat, cornea_cut], SEC_O.x))

    # Eyelashes at both margins.
    lash_mat = principled("SEC_LASH", (0.03, 0.02, 0.02), rough=0.5)
    for k in range(9):
        x = SEC_O.x - 0.01 - k * 0.03
        for up in (True, False):
            d = UM - 1.5 if up else LM + 1.5
            r0 = RS + G + 0.012
            u0, v0 = polar(d, r0)
            sgn = 1 if up else -1
            pts = [to_world(u0, v0, x), to_world(u0 + 0.025, v0 + sgn * 0.006, x),
                   to_world(u0 + 0.045, v0 + sgn * 0.022, x)]
            objs.append(smooth_tube(f"SEC_LASH_{k}_{'U' if up else 'L'}", col, pts, 0.0016, lash_mat))

    # Conjunctiva: clear membrane over the white of the eye that folds back to line the lids.
    conj_mat = glow_material("SEC_CONJ", (1.0, 0.30, 0.55), 2.5, alpha_base=0.85)
    conj = []
    for up in (True, False):
        sgn = 1 if up else -1
        fx = UF if up else LF
        d_end = UM if up else LM
        pts = [polar(sgn * d, RS + 0.0026) for d in range(int(LIMBUS), int(abs(fx)) - 2, 2)]
        fc_u, fc_v = polar(fx - sgn * 1.0, RS + G / 2)
        nrm = Vector((fc_u, fc_v)).normalized()
        tan = Vector((-nrm.y, nrm.x)) * sgn
        rr = G / 2 - 0.0026
        for k in range(1, 12):
            a = math.pi * k / 12
            p = Vector((fc_u, fc_v)) + (-nrm * math.cos(a) + tan * math.sin(a)) * rr
            pts.append((p.x, p.y))
        pts += [polar(sgn * d, RS + G - 0.0026) for d in range(int(abs(fx)) - 2, int(abs(d_end)) - 1, -2)]
        ob = smooth_tube(f"SEC_CONJ_{'U' if up else 'L'}", col,
                         [to_world(u, v, SEC_O.x + 0.004) for u, v in pts], 0.0024, conj_mat)
        ob.data.bevel_factor_mapping_end = "SPLINE"
        conj.append(ob)
    objs += conj

    # The pocket itself (gap between eyeball and lid), lit up in shot 7.
    pocket_mat = glow_material("SEC_POCKET", (1.0, 0.85, 0.3), 0.0, alpha_base=0.5)
    pockets = []
    for nm, a0, a1 in (("SEC_POCKET_U", UM + 1, UF + 5), ("SEC_POCKET_L", LM - 1, LF - 5)):
        pts = arc(a0, a1, lambda d: RS + 0.0035) + list(reversed(arc(a0, a1, lambda d: RS + G * pocket_w(d) - 0.0005)))
        ob = slab(nm, col, pts, 0.0004, [pocket_mat, pocket_mat], x_front=SEC_O.x + 2 * eps)
        pockets.append(ob)
    objs += pockets

    # Contact lens, 10x like the rest, cut in half; slides on a pivot round the eye centre.
    piv = empty("SEC_LENS_PIVOT", SEC_O, col, 0.02)
    piv.rotation_mode = "XYZ"
    sec_lens = lens_mesh("SEC_LENS", col, lens_mat, curve=rc + 0.0035, diam=0.13, thick=0.0065,
                         fit_curve=RS + G * 0.55, half_x=True)
    sec_lens.data.materials.append(lens_mat)
    sec_lens.parent = piv
    sec_lens.location = (0.009, -(apex + 0.0012), 0)
    objs.append(sec_lens)
    return objs, conj, pockets, conj_mat, pocket_mat, piv, sec_lens, apex


def dropper_bottle(col):
    """Small eye-drop bottle, nozzle pointing down (-Z), tip at the origin."""
    prof = [(0.0, 0.0), (0.0012, 0.0), (0.0016, 0.004), (0.0032, 0.009), (0.0048, 0.012),
            (0.0052, 0.016), (0.0105, 0.018), (0.0112, 0.022), (0.0112, 0.058), (0.0105, 0.062), (0.0, 0.063)]
    me = bpy.data.meshes.new("BOTTLE")
    bm = bmesh.new()
    segs = 48
    rings = []
    for (r, z) in prof:
        rings.append([bm.verts.new((r * math.cos(2 * math.pi * j / segs), r * math.sin(2 * math.pi * j / segs), z))
                      for j in range(segs)])
    for i in range(len(rings) - 1):
        for j in range(segs):
            bm.faces.new((rings[i][j], rings[i][(j + 1) % segs], rings[i + 1][(j + 1) % segs], rings[i + 1][j]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
        cz = sum(me.vertices[v].co.z for v in p.vertices) / len(p.vertices)
        p.material_index = 0 if cz < 0.017 else 1
    ob = link(bpy.data.objects.new("BOTTLE", me), col)
    ob.data.materials.append(principled("BOTTLE_TIP", (0.92, 0.94, 0.96), rough=0.25, transmission=0.3))
    ob.data.materials.append(principled("BOTTLE_BODY", (0.95, 0.96, 0.97), rough=0.35, sss=0.1))
    label = principled("BOTTLE_LABEL", (0.15, 0.45, 0.85), rough=0.4)
    band = bpy.data.meshes.new("BOTTLE_LABEL")
    bm = bmesh.new()
    r0 = 0.0114
    rows = [[bm.verts.new((r0 * math.cos(2 * math.pi * j / segs), r0 * math.sin(2 * math.pi * j / segs), z))
             for j in range(segs)] for z in (0.03, 0.05)]
    for j in range(segs):
        bm.faces.new((rows[0][j], rows[0][(j + 1) % segs], rows[1][(j + 1) % segs], rows[1][j]))
    bm.to_mesh(band)
    bm.free()
    lb = link(bpy.data.objects.new("BOTTLE_LABEL", band), col)
    lb.data.materials.append(label)
    lb.parent = ob
    return ob, lb


# ------------------------------------------------------------------------ cameras

def camera(sid, focus_loc, lens, frame_width, az, el, fstop=None):
    shot = SHOTS[sid]
    col = P.get_collection("CAMERAS")
    focus = empty(f"FOCUS_S{sid:02d}", focus_loc, col, 0.005)
    move = MOVES[sid]
    return P.build_camera(shot, FPS, focus, col, move, lens=lens, frame_width=frame_width,
                          az=az, el=el, fstop=fstop if fstop is not None else 0)


MOVES = {}


# ------------------------------------------------------------------------- build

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

    studio_lights(P.get_collection("STUDIO_LIGHTS"), EYE_C)
    rig_col = P.get_collection("RIG")

    # Maya -----------------------------------------------------------------
    maya_col = C.append_character("maya", P.get_collection("CHARACTERS"))
    objs = C.objects_of(maya_col)
    arm = objs["maya"]
    tune_maya(objs)
    maya_frames = [SR(1), SR(2), SR(3), SR(9), SR(10)]

    lens_mat = lens_material(glow=4.0)
    props = P.get_collection("PROPS")

    # Lens on the fingertip (shot 1), parented to the index finger's last bone.
    lens_finger = lens_mesh("LENS_FINGER", props, lens_mat)
    lens_finger.parent = arm
    lens_finger.parent_type = "BONE"
    lens_finger.parent_bone = "finger2-3.R"
    lens_finger.location = (0, 0.0028, 0)

    # Lens on the eye: pivots around the eyeball centre (slides up under the lid).
    pivot = empty("LENS_PIVOT", EYE_C, rig_col)
    pivot.rotation_mode = "XYZ"
    lens_eye = lens_mesh("LENS_EYE", props, lens_mat, thick=0.0003, fit_curve=EYE_R + 0.0012)
    lens_eye.parent = pivot
    lens_eye.location = (0, -(CORNEA_R + 0.0003), 0)

    # Shot 1: fingertip carries the lens in, touches the eye, blink, lens is gone. ---------
    tgt, orient = setup_arm_ik(arm, rig_col)
    eye_front = EYE_C + Vector((0, -CORNEA_R, 0))
    approach = Vector((-0.012, -0.08, -0.03))       # fingertip comes from in front, a little low/right
    finger_dir = (-approach).normalized()
    orient_hand(arm, orient, finger_dir, Vector((0.0, 0.25, 1.0)))
    t_touch = 2.7
    keys = [(0.0, 1.0), (1.2, 0.55), (t_touch, 0.0), (3.2, 0.0), (4.3, 1.4)]
    for sec, k in keys:
        f = FS(1, sec)
        want = eye_front + approach * k + finger_dir * -0.0035 + Vector((-0.004, 0, 0))
        solve_hand(arm, tgt, want)
        tgt.keyframe_insert("location", frame=f)
    ease_all(tgt)
    for c in (arm.pose.bones["lowerarm02.R"].constraints[0], arm.pose.bones["wrist.R"].constraints[0]):
        for f, v in ((SR(1)[1], 1.0), (SR(1)[1] + 1, 0.0)):
            c.influence = v
            c.keyframe_insert("influence", frame=f)
    for b, rot in (("upperarm01.R", (0, 0, math.radians(-25))), ("upperarm01.L", (0, 0, math.radians(25)))):
        key_bone_rot(arm, b, SR(1)[1] + 1, rot)
    f_touch = FS(1, t_touch)
    # Lens swaps from the finger to the eye at the touch.
    key_vis([lens_finger], [(SR(1)[0], f_touch - 1)], frame_end)

    # Eye lens: sits on the cornea, then the blink pushes it up under the upper lid.
    def lens_angle(frame, deg, radius=None):
        pivot.rotation_euler = (math.radians(-deg), 0, 0)
        pivot.keyframe_insert("rotation_euler", frame=frame)
        r = radius if radius is not None else (CORNEA_R + 0.0003 if deg < 22 else EYE_R + 0.0009)
        lens_eye.location = (0, -r, 0)
        lens_eye.keyframe_insert("location", frame=frame)
        key_fit(lens_eye, frame, 0.0 if deg < 22 else 1.0)

    blink(arm, FS(1, 3.25))
    lens_angle(f_touch, 0)
    lens_angle(FS(1, 3.3), 4)
    lens_angle(FS(1, 3.55), 30)
    lens_angle(FS(1, 4.0), 55)

    # Shot 2 (macro): replay the slip up close, then the eye darts around looking for it.
    lens_angle(SR(2)[0], 0)
    lens_angle(FS(2, 0.6), 2)
    lens_angle(FS(2, 1.1), 18)
    lens_angle(FS(2, 1.6), 38)
    lens_angle(FS(2, 2.2), 62)
    ease_all(pivot)
    ease_all(lens_eye)
    blink(arm, FS(2, 1.0))
    for s in ("L", "R"):
        eb = f"eye.{s}"
        key_bone_rot(arm, eb, FS(2, 2.0), (0, 0, 0))
        key_bone_rot(arm, eb, FS(2, 2.3), (math.radians(-10), 0, math.radians(-14)))
        key_bone_rot(arm, eb, FS(2, 2.9), (math.radians(-10), 0, math.radians(14)))
        key_bone_rot(arm, eb, FS(2, 3.4), (0, 0, 0))

    # ------------------------------------------------------------ shots 3-4: x-ray head
    ctrl = empty("XRAY_CTRL", (0, 0, 0), rig_col)
    ctrl["xray"] = 0.0

    def key_x(frame, v):
        ctrl["xray"] = v
        ctrl.keyframe_insert('["xray"]', frame=frame)
    for nm, ob in objs.items():
        if ob.type == "MESH" and nm != "maya.high-poly":
            for m in ob.data.materials:
                add_xray(m, ctrl)
    key_x(1, 0.0)
    key_x(FS(3, 0.7), 0.0)
    key_x(FS(3, 1.5), 1.0)
    key_x(SR(4)[1], 1.0)
    key_x(SR(4)[1] + 1, 0.0)

    xr = P.get_collection("XRAY")
    xsclera = sclera_material()
    xsclera.name = "XRAY_SCLERA"
    nerve = principled("XRAY_NERVE", (0.95, 0.83, 0.55), rough=0.4, sss=0.3)
    xray_objs = []
    for sx in (1, -1):
        c = Vector((sx * EYE_C.x, EYE_C.y, EYE_C.z))
        xray_objs.append(uv_sphere(f"XRAY_EYEBALL_{sx}", xr, c, EYE_R * 0.97, xsclera))
        xray_objs.append(smooth_tube(f"XRAY_NERVE_{sx}", xr, [c + Vector((0, EYE_R * 0.9, 0)),
                                     Vector((sx * 0.012, -0.068, 1.408)), Vector((0, -0.052, 1.404))], 0.0021, nerve))
        xray_objs.append(smooth_tube(f"XRAY_TRACT_{sx}", xr, [Vector((0, -0.052, 1.404)),
                                     Vector((sx * 0.016, -0.03, 1.405)), Vector((sx * 0.024, 0.0, 1.415))], 0.0017, nerve))
    brain_mat = glow_material("XRAY_BRAIN", (1.0, 0.55, 0.65), 0.6, alpha_base=0.1)
    xray_objs.append(uv_sphere("XRAY_BRAIN", xr, Vector((0, -0.012, 1.452)), 1.0, brain_mat, scale=(0.056, 0.072, 0.044)))
    key_vis(xray_objs, [(FS(3, 0.6), SR(4)[1])], frame_end)

    # Conjunctival sac (shot 4): the membrane the lens bumps into.
    memb_mat = glow_material("XRAY_MEMBRANE", (1.0, 0.4, 0.55), 0.4, alpha_base=0.03)
    prof = [(EYE_R + 0.0006) * Vector((math.cos(math.radians(d)), math.sin(math.radians(d)))) for d in range(36, 100, 3)]
    for k in range(1, 6):
        a = math.radians(100 + 4 * math.sin(math.pi * k / 6))
        r = EYE_R + 0.0006 + 0.0029 * k / 6
        prof.append(r * Vector((math.cos(a), math.sin(a))))
    prof += [(EYE_R + 0.0035) * Vector((math.cos(math.radians(d)), math.sin(math.radians(d)))) for d in range(100, 26, -3)]
    membrane = revolve_profile("XRAY_MEMBRANE", xr, [(p.x, p.y) for p in prof], EYE_C, memb_mat)
    key_vis([membrane], [SR(4)], frame_end)

    # The lens in the x-ray: glowing so it reads inside the head.
    glow_lens = lens_material("LENS_GLOW", glow=6.0)
    xpiv = empty("XRAY_LENS_PIVOT", EYE_C, rig_col)
    xpiv.rotation_mode = "XYZ"
    xlens = lens_mesh("XRAY_LENS", xr, glow_lens, fit_curve=EYE_R + 0.0012)
    xlens.parent = xpiv
    xlens.rotation_mode = "XYZ"

    def xkey(frame, deg, loc=None, spin=0.0):
        xpiv.rotation_euler = (math.radians(-deg), 0, 0)
        xpiv.keyframe_insert("rotation_euler", frame=frame)
        xpiv.location = loc if loc is not None else EYE_C
        xpiv.keyframe_insert("location", frame=frame)
        xlens.location = (0, -(CORNEA_R + 0.0004 if deg < 20 else EYE_R + 0.0012), 0)
        xlens.keyframe_insert("location", frame=frame)
        xlens.rotation_euler = (0, math.radians(spin), 0)
        xlens.keyframe_insert("rotation_euler", frame=frame)
        key_fit(xlens, frame, 0.0 if deg < 20 else 1.0)
    xkey(FS(3, 0.9), 0)
    xkey(FS(3, 1.5), 30)
    xkey(FS(3, 2.1), 95)
    xkey(FS(3, 2.6), 150)
    xkey(FS(3, 3.55), 175, EYE_C + Vector((0.008, 0.03, 0.022)), spin=70)
    xkey(SR(4)[0], 12)
    xkey(FS(4, 0.45), 72)
    xkey(FS(4, 0.75), 50)
    xkey(FS(4, 1.2), 62)
    xkey(SR(4)[1], 60)
    ease_all(xpiv)
    ease_all(xlens)
    key_vis([xlens], [(FS(3, 0.9), SR(4)[1])], frame_end)
    key_glow(memb_mat, SR(4)[0], 0.4)
    key_glow(memb_mat, FS(4, 0.40), 0.5)
    key_glow(memb_mat, FS(4, 0.50), 4.0)
    key_glow(memb_mat, FS(4, 1.3), 1.2)

    # Worried look while she imagines it (eyes up, quick blink).
    blink(arm, FS(3, 0.2))
    for s in ("L", "R"):
        key_bone_rot(arm, f"eye.{s}", SR(3)[0], (math.radians(6), 0, 0))
        key_bone_rot(arm, f"eye.{s}", FS(3, 0.9), (math.radians(10), 0, math.radians(6)))
        key_bone_rot(arm, f"eye.{s}", SR(4)[1], (math.radians(10), 0, math.radians(6)))
        key_bone_rot(arm, f"eye.{s}", SR(9)[0], (0, 0, 0))

    # ------------------------------------------------------- shots 5-8: cross-section
    sec_col = P.get_collection("SECTION")
    # In the cut-away the lens is seen edge-on, so it gets a solid, bright blue that reads at once.
    sec_lens_mat = principled("SEC_LENS", (0.15, 0.55, 1.0), rough=0.15, emit=2.6, emit_color=(0.3, 0.7, 1.0), coat=0.5)
    sec_objs, conj, pockets, conj_mat, pocket_mat, spiv, sec_lens, apex = build_section(sec_col, sec_lens_mat, frame_end)
    key_vis([o for o in sec_objs if o not in pockets and o is not sec_lens], [(SR(5)[0], SR(8)[1])], frame_end)
    key_vis(pockets, [(SR(7)[0], SR(8)[1])], frame_end)
    key_vis([sec_lens], [SR(8)], frame_end)
    for ob in conj:
        for f, v in ((SR(5)[0], 0.0), (FS(5, 1.0), 0.0), (FS(5, 4.6), 0.42), (FS(6, 0.6), 0.42), (FS(6, 5.0), 1.0)):
            ob.data.bevel_factor_end = v
            ob.data.keyframe_insert("bevel_factor_end", frame=f)
        ease_all(ob.data)
    key_glow(conj_mat, FS(6, 5.0), 2.5)
    key_glow(conj_mat, FS(7, 0.5), 4.0)
    key_glow(conj_mat, FS(7, 3.5), 2.5)
    for f, v in ((SR(7)[0], 0.0), (FS(7, 0.6), 2.5), (FS(7, 1.5), 0.9), (FS(7, 2.3), 2.5), (FS(7, 3.2), 1.0),
                 (FS(8, 3.0), 1.0), (FS(8, 3.25), 3.0), (FS(8, 4.0), 1.0)):
        key_glow(pocket_mat, f, v)

    def skey(frame, deg, fit):
        spiv.rotation_euler = (math.radians(-deg), 0, 0)
        spiv.keyframe_insert("rotation_euler", frame=frame)
        r = (apex + 0.0012) * (1 - fit) + (RS + G * 0.5) * fit
        sec_lens.location = (0.009, -r, 0)
        sec_lens.keyframe_insert("location", frame=frame)
        key_fit(sec_lens, frame, fit)
    skey(SR(8)[0], 0, 0.0)
    skey(FS(8, 0.5), 0, 0.0)
    skey(FS(8, 1.4), 24, 0.6)
    skey(FS(8, 2.9), 62, 1.0)
    skey(FS(8, 3.2), 66, 1.0)
    skey(FS(8, 3.6), 62, 1.0)
    ease_all(spiv)
    ease_all(sec_lens)
    if sec_lens.data.shape_keys.animation_data:
        for fc in P.iter_fcurves(sec_lens.data.shape_keys.animation_data.action):
            for kp in fc.keyframe_points:
                kp.interpolation = "BEZIER"

    sec_lights = P.get_collection("SECTION_LIGHTS")
    for name, off, color, power, size in (("SEC_KEY", (1.1, -0.7, 0.9), (1.0, 0.93, 0.85), 140, 0.9),
                                          ("SEC_FILL", (0.9, 0.8, -0.3), (0.75, 0.86, 1.0), 45, 1.2),
                                          ("SEC_RIM", (-0.5, -1.1, 0.8), (1.0, 1.0, 1.0), 90, 0.8)):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy, ld.color, ld.size = power, color, size
        lo = link(bpy.data.objects.new(name, ld), sec_lights)
        lo.location = SEC_O + Vector(off)
        lo.rotation_euler = (SEC_O - lo.location).to_track_quat("-Z", "Y").to_euler()
    key_vis(list(sec_lights.objects), [(SR(5)[0], SR(8)[1])], frame_end)
    key_vis(list(bpy.data.collections["STUDIO_LIGHTS"].objects), [(1, SR(4)[1]), (SR(9)[0], frame_end)], frame_end)

    for nm in ("maya.teeth_base", "maya.tongue01"):
        objs[nm].hide_render = True
    # Maya is off stage during the cross-section.
    key_vis([o for o in maya_col.all_objects if o.name not in ("maya.teeth_base", "maya.tongue01")], [(1, SR(4)[1]), (SR(9)[0], frame_end)], frame_end)

    # --------------------------------------------------------------- shot 9: eye drops
    head_pb = pose_bone(arm, "head")
    neck_pb = pose_bone(arm, "neck02")

    def eye_dir():
        bpy.context.view_layer.update()
        pb = arm.pose.bones["eye.R"]
        return (arm.matrix_world @ pb.tail - arm.matrix_world @ pb.head).normalized()
    head_pb.rotation_euler = (math.radians(10), 0, 0)
    up_pos = eye_dir().z
    head_pb.rotation_euler = (0, 0, 0)
    tilt_sign = 1 if up_pos > eye_dir().z else -1
    tilt = math.radians(30) * tilt_sign
    for f, k in ((SR(8)[1], 0.0), (SR(9)[0], 0.85), (FS(9, 1.0), 1.0), (SR(9)[1], 1.0), (SR(10)[0], 0.0)):
        key_bone_rot(arm, "head", f, (tilt * k, 0, 0))
        key_bone_rot(arm, "neck02", f, (tilt * 0.5 * k, 0, 0))
    for s in ("L", "R"):
        key_bone_rot(arm, f"eye.{s}", SR(9)[0], (math.radians(14), 0, 0))
        key_bone_rot(arm, f"eye.{s}", SR(10)[0], (0, 0, 0))
    scene.frame_set(FS(9, 1.0))
    bpy.context.view_layer.update()
    pb = arm.pose.bones["eye.R"]
    eye9 = arm.matrix_world @ pb.head
    cornea9 = eye9 + eye_dir() * CORNEA_R
    bottle, label = dropper_bottle(props)
    bottle.location = cornea9 + Vector((0.0, -0.004, 0.026))
    bottle.rotation_euler = (math.radians(-12), 0, 0)
    bpy.context.view_layer.update()
    tip = bottle.matrix_world @ Vector((0, 0, 0))
    key_vis([bottle, label], [SR(9)], frame_end)
    for f, sz in ((FS(9, 0.55), 1.0), (FS(9, 0.75), 0.96), (FS(9, 1.0), 1.0)):
        bottle.scale = (sz, sz, 1.0)
        bottle.keyframe_insert("scale", frame=f)
    water = principled("DROP", (0.9, 0.97, 1.0), rough=0.0, transmission=1.0, ior=1.33)
    drop = uv_sphere("DROP", props, tip, 0.0017, water, segs=32, rings=16)
    key_vis([drop], [(FS(9, 0.3), FS(9, 1.2))], frame_end)
    for f, loc, sc in ((FS(9, 0.3), tip + Vector((0, 0, -0.0005)), 0.25), (FS(9, 0.8), tip + Vector((0, 0, -0.0016)), 1.0),
                       (FS(9, 1.05), cornea9 + Vector((0, 0, 0.0012)), 1.0)):
        key_loc(drop, f, loc)
        drop.scale = (sc, sc, sc * 1.15)
        drop.keyframe_insert("scale", frame=f)
    drop.scale = (1.6, 1.6, 0.35)
    drop.keyframe_insert("scale", frame=FS(9, 1.15))
    key_loc(drop, FS(9, 1.15), cornea9 + Vector((0, 0, 0.0004)))
    blink(arm, FS(9, 1.15))
    blink(arm, FS(9, 1.8))

    # ------------------------------------------------- shot 10: lens slides back down
    lens_angle(SR(10)[0], 62)
    lens_angle(FS(10, 0.5), 60)
    lens_angle(FS(10, 1.1), 26)
    lens_angle(FS(10, 1.5), 3)
    lens_angle(FS(10, 1.8), 0)
    blink(arm, FS(10, 0.2))
    blink(arm, FS(10, 2.3))
    ease_all(pivot)
    ease_all(lens_eye)

    key_vis([lens_eye], [(f_touch, SR(1)[1]), SR(2), SR(10)], frame_end)

    # Cameras -------------------------------------------------------------------------
    head = EYE_C + Vector((0.028, 0.02, -0.02))
    camera(1, EYE_C + Vector((-0.012, -0.035, -0.03)), 70, 0.22, -50, 4, fstop=4.0)
    camera(2, eye_front + Vector((0, 0, 0.004)), 100, 0.055, -12, 4, fstop=5.6)
    camera(3, EYE_C + Vector((0.0, 0.03, 0.012)), 70, 0.20, -62, 8, fstop=0)
    camera(4, EYE_C + Vector((0.0, 0.0, 0.006)), 90, 0.075, -58, 10, fstop=0)
    camera(5, to_world(0.0, 0.0), 60, 0.46, 84, 4, fstop=0)
    camera(6, to_world(0.04, 0.02), 60, 0.40, 86, 3, fstop=0)
    camera(7, to_world(*polar(78, RS + 0.004)), 70, 0.26, 82, 5, fstop=0)
    camera(8, to_world(*polar(42, RS)), 60, 0.34, 84, 4, fstop=0)
    camera(9, cornea9 + Vector((0, -0.004, 0.012)), 85, 0.13, -82, 8, fstop=4.0)
    camera(10, eye_front + Vector((0, 0, 0.003)), 100, 0.055, -12, 4, fstop=5.6)

    scene.camera = bpy.data.objects["CAM_S01"]
    os.makedirs(P.SCENES_DIR, exist_ok=True)
    out = os.path.join(P.SCENES_DIR, f"{PROJECT}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"[contact-lens] saved {out} ({frame_end} frames)")


main()
