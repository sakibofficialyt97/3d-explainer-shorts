"""
Procedural animals for the explainer Shorts (MPFB only makes humans).

An animal is a list of body *parts* (tapered capsules and ellipsoids, each tied to a bone). The parts are
unioned into one smooth skin with a voxel remesh, a simple armature is built from bone specs, and every skin
vertex is weighted to the bones of the parts it lies on (signed-distance blend), so joints bend cleanly.
The rest position is stored in a "rest" attribute, so pattern shaders stick to the skin while it moves.

    import animals as AN
    g = AN.build_giraffe(col, origin=Vector((0, 0, 0)), yaw=0.0)
    AN.key_pose(g["arm"], frame, AN.GIRAFFE_POSES["drink"])

Poses are {bone: [(axis, degrees), ...]}: a rotation about the armature axes, applied in the parent bone's
already-posed frame (so a child keeps its parent's rotation and adds its own).
"""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

import pipeline as P
from scene_kit import empty, link, principled


# ------------------------------------------------------------------ parts -> skin
def cap(a, ra, b, rb, bone):
    return {"t": "cap", "a": Vector(a), "ra": ra, "b": Vector(b), "rb": rb, "bone": bone}


def ell(c, r, bone, rot=(0.0, 0.0, 0.0)):
    return {"t": "ell", "c": Vector(c), "r": Vector(r), "rot": Euler(rot).to_matrix(), "bone": bone}


def chain(pts, bones):
    """pts = [(point, radius), ...]; bones = one bone name per segment (or one name for all)."""
    if isinstance(bones, str):
        bones = [bones] * (len(pts) - 1)
    return [cap(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], bones[i]) for i in range(len(pts) - 1)]


def mirror(parts):
    """The +X (left) parts again on the -X (right) side, bones '.L' -> '.R'."""
    out = []
    for p in parts:
        q = dict(p)
        q["bone"] = p["bone"].replace(".L", ".R")
        if p["t"] == "cap":
            q["a"] = Vector((-p["a"].x, p["a"].y, p["a"].z))
            q["b"] = Vector((-p["b"].x, p["b"].y, p["b"].z))
        else:
            q["c"] = Vector((-p["c"].x, p["c"].y, p["c"].z))
            e = p["rot"].to_euler()
            q["rot"] = Euler((e.x, -e.y, -e.z)).to_matrix()
        out.append(q)
    return out


def parts_bmesh(parts, segs=24):
    bm = bmesh.new()
    for p in parts:
        if p["t"] == "cap":
            a, b = p["a"], p["b"]
            d = b - a
            q = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix().to_4x4()
            bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=p["ra"], radius2=p["rb"],
                                  depth=d.length, matrix=Matrix.Translation((a + b) / 2) @ q)
            for c, r in ((a, p["ra"]), (b, p["rb"])):
                bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=segs // 2, radius=r,
                                          matrix=Matrix.Translation(c))
        else:
            m = Matrix.Translation(p["c"]) @ p["rot"].to_4x4() @ Matrix.Diagonal((*p["r"], 1.0))
            bmesh.ops.create_uvsphere(bm, u_segments=segs * 2, v_segments=segs, radius=1.0, matrix=m)
    return bm


def store_rest(me):
    attr = me.attributes.get("rest") or me.attributes.new("rest", "FLOAT_VECTOR", "POINT")
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    attr.data.foreach_set("vector", co)


def skin_from_parts(name, col, parts, voxel=0.015, smooth=6, segs=24):
    """One watertight smooth mesh from the union of the parts (local coordinates)."""
    bm = parts_bmesh(parts, segs)
    raw_me = bpy.data.meshes.new(name + "_raw")
    bm.to_mesh(raw_me)
    bm.free()
    raw = link(bpy.data.objects.new(name + "_raw", raw_me), col)
    rm = raw.modifiers.new("remesh", "REMESH")
    rm.mode = "VOXEL"
    rm.voxel_size = voxel
    rm.adaptivity = 0.0
    if smooth:
        sm = raw.modifiers.new("smooth", "SMOOTH")
        sm.factor = 0.5
        sm.iterations = smooth
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(raw.evaluated_get(dg))
    me.name = name
    bpy.data.objects.remove(raw)
    bpy.data.meshes.remove(raw_me)
    for poly in me.polygons:
        poly.use_smooth = True
    store_rest(me)
    return link(bpy.data.objects.new(name, me), col)


def _part_sdf(pts, p):
    if p["t"] == "cap":
        a, b = np.array(p["a"]), np.array(p["b"])
        ba, pa = b - a, pts - a
        h = np.clip(pa @ ba / (ba @ ba), 0.0, 1.0)
        return np.linalg.norm(pa - np.outer(h, ba), axis=1) - (p["ra"] + (p["rb"] - p["ra"]) * h)
    R = np.array(p["rot"])
    r = np.array(p["r"])
    q = ((pts - np.array(p["c"])) @ R) / r
    return (np.linalg.norm(q, axis=1) - 1.0) * r.min()


def bind(ob, arm, parts, k=0.03):
    """Weight every vertex of ob (local coords == armature rest coords) to the bones of the parts it lies on."""
    me = ob.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    names = sorted({p["bone"] for p in parts})
    D = np.full((len(names), len(co)), 1e9)
    for p in parts:
        i = names.index(p["bone"])
        D[i] = np.minimum(D[i], _part_sdf(co, p))
    W = np.exp(-(D - D.min(axis=0)) / k)
    W[W < 0.02] = 0.0
    W /= W.sum(axis=0)
    for i, n in enumerate(names):
        vg = ob.vertex_groups.new(name=n)
        idx = np.nonzero(W[i])[0]
        # group equal weights to keep the number of API calls down
        wq = np.round(W[i, idx], 3)
        for w in np.unique(wq):
            vg.add(idx[wq == w].tolist(), float(w), "REPLACE")
    mod = ob.modifiers.new("ARMATURE", "ARMATURE")
    mod.object = arm
    ob.parent = arm
    return ob


# ------------------------------------------------------------------ armature + poses
def make_armature(name, col, bones):
    """bones = [(name, head, tail, parent or None), ...] in armature space."""
    data = bpy.data.armatures.new(name)
    arm = link(bpy.data.objects.new(name, data), col)
    vl = bpy.context.view_layer
    for o in vl.objects:
        o.select_set(False)
    vl.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = {}
    for n, h, t, par in bones:
        b = data.edit_bones.new(n)
        b.head, b.tail, b.roll = Vector(h), Vector(t), 0.0
        if par:
            b.parent = eb[par]
        eb[n] = b
    bpy.ops.object.mode_set(mode="OBJECT")
    arm.select_set(False)
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    arm.data.display_type = "STICK"
    arm.hide_render = True
    return arm


def rot_of(spec):
    R = Matrix.Identity(3)
    for axis, deg in spec:
        R = R @ Matrix.Rotation(math.radians(deg), 3, axis)
    return R


def mix_pose(a, b, u):
    """A pose part-way from a to b (per bone, rotations blended by spec angles)."""
    out = {}
    for n in set(a) | set(b):
        sa, sb = a.get(n, []), b.get(n, [])
        if [x for x, _ in sa] == [x for x, _ in sb]:
            out[n] = [(x, da + (db - da) * u) for (x, da), (_, db) in zip(sa, sb)]
        else:
            out[n] = [(x, d * (1 - u)) for x, d in sa] + [(x, d * u) for x, d in sb]
    return out


def add_pose(a, b):
    out = {n: list(v) for n, v in a.items()}
    for n, v in b.items():
        out[n] = out.get(n, []) + list(v)
    return out


def apply_pose(arm, pose):
    for pb in arm.pose.bones:
        M = pb.bone.matrix_local.to_3x3()
        pb.rotation_quaternion = (M.inverted() @ rot_of(pose.get(pb.name, [])) @ M).to_quaternion()


def key_pose(arm, frame, pose):
    apply_pose(arm, pose)
    for pb in arm.pose.bones:
        prev = pb.get("_q")
        q = pb.rotation_quaternion.copy()
        if prev is not None and q.dot(Vector(prev)) < 0:
            q.negate()
            pb.rotation_quaternion = q
        pb["_q"] = list(q)
        pb.keyframe_insert("rotation_quaternion", frame=frame)


def bone_point(arm, bone, rest_point):
    """World position of an armature-rest point carried by a bone in the current pose."""
    pb = arm.pose.bones[bone]
    local = pb.bone.matrix_local.inverted() @ Vector(rest_point)
    return arm.matrix_world @ (pb.matrix @ local)


def bone_parent(ob, arm, bone):
    bpy.context.view_layer.update()
    mw = ob.matrix_world.copy()
    ob.parent = arm
    ob.parent_type = "BONE"
    ob.parent_bone = bone
    bpy.context.view_layer.update()
    ob.matrix_world = mw
    return ob


# ------------------------------------------------------------------ shader helpers
class NB:
    """Tiny node-graph builder."""

    def __init__(self, nt):
        self.nt = nt

    def node(self, kind, **inputs):
        n = self.nt.nodes.new(kind)
        for k, v in inputs.items():
            self.set(n.inputs[k], v)
        return n

    def set(self, sock, v):
        if hasattr(v, "is_output") or (hasattr(v, "links") and hasattr(v, "node")):
            self.nt.links.new(v, sock)
        elif isinstance(v, (tuple, list)) and len(v) == 3 and sock.type == "RGBA":
            sock.default_value = (*v, 1.0)
        else:
            sock.default_value = v

    def math(self, op, a, b=None, clamp=False):
        n = self.nt.nodes.new("ShaderNodeMath")
        n.operation = op
        n.use_clamp = clamp
        self.set(n.inputs[0], a)
        if b is not None:
            self.set(n.inputs[1], b)
        return n.outputs[0]

    def mix(self, fac, a, b):
        n = self.nt.nodes.new("ShaderNodeMix")
        n.data_type = "RGBA"
        self.set(n.inputs["Factor"], fac)
        self.set(n.inputs[6], a)
        self.set(n.inputs[7], b)
        return n.outputs[2]

    def ramp01(self, x, lo, hi):
        """smoothstep(lo, hi, x)"""
        n = self.nt.nodes.new("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        self.set(n.inputs["Value"], x)
        n.inputs["From Min"].default_value = lo
        n.inputs["From Max"].default_value = hi
        return n.outputs["Result"]

    def value(self, name, v):
        n = self.nt.nodes.new("ShaderNodeValue")
        n.name = name
        n.outputs[0].default_value = v
        return n.outputs[0]

    def xyz(self, vec):
        n = self.nt.nodes.new("ShaderNodeSeparateXYZ")
        self.set(n.inputs[0], vec)
        return n.outputs


def key_value(mat, name, frame, v):
    sock = mat.node_tree.nodes[name].outputs[0]
    sock.default_value = v
    sock.keyframe_insert("default_value", frame=frame)


# ------------------------------------------------------------------ giraffe
GIRAFFE_NECK0 = Vector((0.0, -0.68, 2.78))
GIRAFFE_NECKDIR = Vector((0.0, -0.42, 0.907)).normalized()
GIRAFFE_NECKLEN = 1.9
GIRAFFE_MUZZLE = Vector((0.0, -2.07, 4.19))       # nose tip (rest)
GIRAFFE_HEAD_C = Vector((0.0, -1.70, 4.42))       # middle of the head (rest)
GIRAFFE_HEART = Vector((0.0, -0.38, 2.05))        # heart (rest)
GIRAFFE_BRAIN = Vector((0.0, -1.55, 4.53))


def _neck(s):
    return GIRAFFE_NECK0 + GIRAFFE_NECKDIR * s


def giraffe_parts():
    n = [(_neck(s), r) for s, r in ((0.0, 0.31), (0.63, 0.21), (1.27, 0.165), (1.9, 0.135))]
    N3 = n[-1][0]
    p = [
        ell((0, 0.10, 2.33), (0.40, 0.95, 0.47), "body", rot=(math.radians(-8), 0, 0)),
        ell((0, -0.45, 2.45), (0.39, 0.50, 0.55), "body"),
        ell((0, 0.78, 2.28), (0.36, 0.40, 0.42), "body"),
        ell((0, -0.38, 2.78), (0.21, 0.42, 0.22), "body", rot=(math.radians(-15), 0, 0)),
        ell((0, -0.82, 2.98), (0.25, 0.30, 0.38), "neck1", rot=(math.radians(-25), 0, 0)),
    ]
    p += chain(n, ["neck1", "neck2", "neck3"])
    p += [
        ell((0, -1.56, 4.52), (0.135, 0.17, 0.15), "head"),
        cap((0, -1.62, 4.48), 0.125, (0, -1.99, 4.24), 0.075, "head"),
        cap((0, -1.62, 4.40), 0.095, (0, -1.96, 4.17), 0.068, "head"),
        ell((0, -2.00, 4.215), (0.074, 0.08, 0.082), "head"),
        cap((0.055, -1.50, 4.62), 0.042, (0.075, -1.47, 4.80), 0.032, "head"),
        cap(N3 + Vector((0, 0.02, -0.06)), 0.13, (0, -1.56, 4.52), 0.12, "head"),
    ]
    leg_f = [
        cap((0.20, -0.50, 2.25), 0.21, (0.24, -0.44, 1.75), 0.13, "fl_up.L"),
        cap((0.24, -0.44, 1.75), 0.13, (0.24, -0.50, 1.02), 0.083, "fl_up.L"),
        ell((0.24, -0.50, 1.02), (0.088, 0.094, 0.10), "fl_lo.L"),
        cap((0.24, -0.50, 1.02), 0.078, (0.24, -0.52, 0.30), 0.058, "fl_lo.L"),
        cap((0.24, -0.52, 0.30), 0.064, (0.24, -0.60, 0.09), 0.072, "fl_ft.L"),
        ell((0.24, -0.62, 0.06), (0.085, 0.10, 0.06), "fl_ft.L"),
    ]
    leg_h = [
        cap((0.20, 0.72, 2.18), 0.25, (0.25, 0.55, 1.62), 0.17, "hl_up.L"),
        cap((0.25, 0.55, 1.62), 0.15, (0.24, 0.95, 0.98), 0.083, "hl_up.L"),
        ell((0.24, 0.95, 0.98), (0.085, 0.10, 0.09), "hl_lo.L"),
        cap((0.24, 0.95, 0.98), 0.078, (0.24, 0.84, 0.30), 0.058, "hl_lo.L"),
        cap((0.24, 0.84, 0.30), 0.064, (0.24, 0.78, 0.09), 0.072, "hl_ft.L"),
        ell((0.24, 0.76, 0.06), (0.085, 0.10, 0.06), "hl_ft.L"),
    ]
    p += leg_f + mirror(leg_f) + leg_h + mirror(leg_h)
    p += [cap((0, 1.08, 2.40), 0.07, (0, 1.16, 1.90), 0.04, "tail"),
          cap((0, 1.16, 1.90), 0.04, (0, 1.20, 1.35), 0.024, "tail")]
    p += [cap((-0.055, -1.50, 4.62), 0.042, (-0.075, -1.47, 4.80), 0.032, "head")]
    return p


def giraffe_bones():
    N = [_neck(s) for s in (0.0, 0.63, 1.27, 1.9)]
    b = [("body", (0, 0.85, 2.35), (0, -0.55, 2.60), None),
         ("neck1", N[0], N[1], "body"), ("neck2", N[1], N[2], "neck1"), ("neck3", N[2], N[3], "neck2"),
         ("head", N[3], (0, -1.98, 4.24), "neck3"),
         ("tail", (0, 1.08, 2.40), (0, 1.20, 1.35), "body")]
    for s, x in (("L", 1), ("R", -1)):
        b += [(f"fl_up.{s}", (0.22 * x, -0.50, 2.30), (0.24 * x, -0.50, 1.02), "body"),
              (f"fl_lo.{s}", (0.24 * x, -0.50, 1.02), (0.24 * x, -0.52, 0.30), f"fl_up.{s}"),
              (f"fl_ft.{s}", (0.24 * x, -0.52, 0.30), (0.24 * x, -0.64, 0.02), f"fl_lo.{s}"),
              (f"hl_up.{s}", (0.22 * x, 0.72, 2.20), (0.24 * x, 0.95, 0.98), "body"),
              (f"hl_lo.{s}", (0.24 * x, 0.95, 0.98), (0.24 * x, 0.84, 0.30), f"hl_up.{s}"),
              (f"hl_ft.{s}", (0.24 * x, 0.84, 0.30), (0.24 * x, 0.74, 0.02), f"hl_lo.{s}")]
    return b


def giraffe_mat(name):
    """Reticulated coat on the rest coordinates. Keyable values: XRAY (0 coat .. 1 ghost),
    FLOOD (red glow in the head)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for x in list(nt.nodes):
        if x.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(x)
    g = NB(nt)
    rest = g.node("ShaderNodeAttribute")
    rest.attribute_name = "rest"
    P_ = rest.outputs["Vector"]
    nz = g.node("ShaderNodeTexNoise", Vector=P_, Scale=2.2, Detail=3.0)
    off = g.node("ShaderNodeVectorMath")
    off.operation = "SUBTRACT"
    g.set(off.inputs[0], nz.outputs["Color"])
    off.inputs[1].default_value = (0.5, 0.5, 0.5)
    sc = g.node("ShaderNodeVectorMath")
    sc.operation = "SCALE"
    g.set(sc.inputs[0], off.outputs[0])
    sc.inputs["Scale"].default_value = 0.16
    pp = g.node("ShaderNodeVectorMath")
    pp.operation = "ADD"
    g.set(pp.inputs[0], P_)
    g.set(pp.inputs[1], sc.outputs[0])
    Pd = pp.outputs[0]
    x, y, z = g.xyz(P_)
    head = g.math("MULTIPLY", g.ramp01(z, 4.05, 4.30), g.ramp01(g.math("MULTIPLY", y, -1.0), 1.42, 1.62))
    vscale = g.math("ADD", 3.3, g.math("MULTIPLY", head, 1.5))
    edge = g.node("ShaderNodeTexVoronoi", Vector=Pd)
    edge.feature = "DISTANCE_TO_EDGE"
    g.set(edge.inputs["Scale"], vscale)
    cell = g.node("ShaderNodeTexVoronoi", Vector=Pd)
    g.set(cell.inputs["Scale"], vscale)
    width = g.math("ADD", 0.035, g.math("MULTIPLY", g.ramp01(z, 2.0, 1.0), 0.05))
    line = g.math("SUBTRACT", 1.0, g.ramp01(g.math("SUBTRACT", edge.outputs["Distance"], width), 0.0, 0.025))
    cs = g.xyz(cell.outputs["Color"])
    patch = g.mix(cs[0], (0.30, 0.13, 0.045), (0.46, 0.22, 0.07))
    patch = g.mix(g.math("MULTIPLY", cs[1], 0.5), patch, (0.22, 0.09, 0.03))
    cream = (0.86, 0.74, 0.52)
    col = g.mix(line, patch, cream)
    legs = g.ramp01(z, 1.25, 0.55)
    col = g.mix(g.math("MULTIPLY", legs, 0.85), col, (0.84, 0.75, 0.58))
    col = g.mix(g.math("MULTIPLY", head, 0.8), col, (0.68, 0.48, 0.26))
    belly = g.math("MULTIPLY", g.ramp01(z, 2.05, 1.88), g.ramp01(g.math("MULTIPLY", y, -1.0), -0.8, -0.2))
    col = g.mix(g.math("MULTIPLY", belly, 0.5), col, cream)
    mz = g.node("ShaderNodeVectorMath")
    mz.operation = "DISTANCE"
    g.set(mz.inputs[0], P_)
    mz.inputs[1].default_value = tuple(GIRAFFE_MUZZLE)
    col = g.mix(g.math("MULTIPLY", g.ramp01(mz.outputs["Value"], 0.16, 0.07), 0.8), col, (0.22, 0.14, 0.09))
    hoof = g.ramp01(z, 0.15, 0.115)
    col = g.mix(hoof, col, (0.045, 0.038, 0.032))
    bsdf = g.node("ShaderNodeBsdfPrincipled", Roughness=0.62)
    g.set(bsdf.inputs["Base Color"], col)
    P.set_input(bsdf, ["Sheen Weight", "Sheen"], 0.45)
    P.set_input(bsdf, ["Sheen Roughness"], 0.4)
    fur = g.node("ShaderNodeTexNoise", Vector=Pd, Scale=180.0, Detail=2.0)
    bump = g.node("ShaderNodeBump", Strength=0.06)
    g.set(bump.inputs["Height"], fur.outputs["Fac"])
    g.set(bsdf.inputs["Normal"], bump.outputs["Normal"])
    flood = g.value("FLOOD", 0.0)
    brain = g.node("ShaderNodeVectorMath")
    brain.operation = "DISTANCE"
    g.set(brain.inputs[0], P_)
    brain.inputs[1].default_value = tuple(GIRAFFE_HEAD_C)
    fmask = g.math("MULTIPLY", g.ramp01(brain.outputs["Value"], 0.42, 0.1), flood)
    g.set(bsdf.inputs["Emission Color"], (1.0, 0.06, 0.03))
    g.set(bsdf.inputs["Emission Strength"], g.math("MULTIPLY", fmask, 3.0))
    # ghost (x-ray) look
    lw = g.node("ShaderNodeLayerWeight", Blend=0.35)
    em = g.node("ShaderNodeEmission", Strength=1.4)
    g.set(em.inputs["Color"], (0.75, 0.88, 1.0))
    tr = g.node("ShaderNodeBsdfTransparent")
    ghost = g.node("ShaderNodeMixShader")
    g.set(ghost.inputs[0], g.math("POWER", lw.outputs["Facing"], 2.2))
    g.set(ghost.inputs[1], tr.outputs[0])
    g.set(ghost.inputs[2], em.outputs[0])
    xr = g.value("XRAY", 0.0)
    out = g.node("ShaderNodeMixShader")
    g.set(out.inputs[0], xr)
    g.set(out.inputs[1], bsdf.outputs[0])
    g.set(out.inputs[2], ghost.outputs[0])
    nt.links.new(out.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def ghost_mat(name, color=(0.70, 0.86, 1.0), strength=1.3, blend=0.35, power=2.2):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for x in list(nt.nodes):
        if x.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(x)
    g = NB(nt)
    lw = g.node("ShaderNodeLayerWeight", Blend=blend)
    em = g.node("ShaderNodeEmission", Strength=strength)
    g.set(em.inputs["Color"], color)
    tr = g.node("ShaderNodeBsdfTransparent")
    mx = g.node("ShaderNodeMixShader")
    g.set(mx.inputs[0], g.math("POWER", lw.outputs["Facing"], power))
    g.set(mx.inputs[1], tr.outputs[0])
    g.set(mx.inputs[2], em.outputs[0])
    nt.links.new(mx.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def tube_mesh(name, col, pts, radius, mat, flat=1.0):
    """A smooth tube through pts as a real mesh (so it can be weighted); flat < 1 squashes it sideways (x)."""
    from scene_kit import smooth_tube
    cu = smooth_tube(name + "_cu", col, pts, radius, mat)
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(cu.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    me.name = name
    data = cu.data
    bpy.data.objects.remove(cu)
    bpy.data.curves.remove(data)
    if flat != 1.0:
        me.transform(Matrix.Diagonal((flat, 1.0, 1.0, 1.0)))
    if not me.materials:
        me.materials.append(mat)
    return link(bpy.data.objects.new(name, me), col)


def _sphere(name, col, center, scale, mat, segs=32, rot=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=segs // 2, radius=1.0)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(mat)
    ob = link(bpy.data.objects.new(name, me), col)
    ob.location, ob.scale, ob.rotation_euler = Vector(center), Vector(scale), Euler(rot)
    return ob


def _lid_mesh(name, r):
    """Upper half of a sphere shell (z >= 0), the eyelid."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=r)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -1e-4], context="VERTS")
    bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=r * 0.12)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return me


def build_giraffe(col, prefix="GIR", voxel=0.014):
    """A giraffe at the armature origin facing -Y (left side +X). Move/rotate the returned 'arm' object to
    place it. Returns a dict with the armature, skin, materials and helper objects."""
    parts = giraffe_parts()
    arm = make_armature(f"{prefix}_ARM", col, giraffe_bones())
    skin = skin_from_parts(f"{prefix}_SKIN", col, parts, voxel=voxel)
    coat = giraffe_mat(f"{prefix}_COAT")
    skin.data.materials.append(coat)
    bind(skin, arm, parts)
    # mane along the back of the neck
    mane_pts = []
    back = Vector((0, 0.907, 0.42))
    for i in range(14):
        s = 0.05 + 1.80 * i / 13
        r = 0.31 + (0.135 - 0.31) * (s / 1.9) ** 0.8
        mane_pts.append(_neck(s) + back * (r * 0.88))
    mane_m = principled(f"{prefix}_MANE", (0.10, 0.05, 0.025), rough=0.8)
    mane = tube_mesh(f"{prefix}_MANE", col, mane_pts, 0.04, mane_m, flat=0.55)
    bind(mane, arm, parts)
    # rigid head pieces
    dark = principled(f"{prefix}_DARK", (0.05, 0.035, 0.025), rough=0.7)
    eye_m = principled(f"{prefix}_EYE", (0.012, 0.008, 0.006), rough=0.04, coat=1.0)
    ear_m = principled(f"{prefix}_EAR", (0.66, 0.48, 0.28), rough=0.7)
    lid_m = principled(f"{prefix}_LID", (0.45, 0.28, 0.13), rough=0.7)
    helpers = {"eyes": [], "lids": [], "ears": []}
    for sx in (1, -1):
        e = _sphere(f"{prefix}_EYE{sx:+d}", col, (0.108 * sx, -1.66, 4.535), (0.031,) * 3, eye_m)
        helpers["eyes"].append(bone_parent(e, arm, "head"))
        piv = empty(f"{prefix}_LIDPIV{sx:+d}", Vector((0.108 * sx, -1.66, 4.535)), col, 0.02)
        lid = link(bpy.data.objects.new(f"{prefix}_LID{sx:+d}", _lid_mesh(f"{prefix}_LID{sx:+d}", 0.034)), col)
        lid.data.materials.append(lid_m)
        lid.parent = piv
        bone_parent(piv, arm, "head")
        helpers["lids"].append((piv, sx))
        epiv = empty(f"{prefix}_EARPIV{sx:+d}", Vector((0.12 * sx, -1.47, 4.60)), col, 0.02)
        ear = _sphere(f"{prefix}_EAR{sx:+d}", col, (0.095 * sx, 0.035, -0.01), (0.115, 0.026, 0.042), ear_m,
                      rot=(0, math.radians(18 * sx), math.radians(30 * sx)))
        ear.parent = epiv
        bone_parent(epiv, arm, "head")
        helpers["ears"].append((epiv, sx))
        tip = _sphere(f"{prefix}_OSSI{sx:+d}", col, (0.077 * sx, -1.47, 4.812), (0.036, 0.036, 0.03), dark)
        bone_parent(tip, arm, "head")
    tuft = _sphere(f"{prefix}_TUFT", col, (0, 1.21, 1.22), (0.055, 0.055, 0.17), dark)
    bone_parent(tuft, arm, "tail")
    for pv, sx in helpers["lids"]:
        key_lid(pv, sx, None, 0.0)
    return {"arm": arm, "skin": skin, "coat": coat, "mane": mane, "parts": parts, **helpers}


def key_lid(piv, sx, frame, closed):
    """Eyelid: 0 open .. 1 closed (the lid shell swings down over the side-facing eye)."""
    a = math.radians(-60 + 150 * closed) * sx
    piv.rotation_euler = (0.0, a, 0.0)
    if frame is not None:
        piv.keyframe_insert("rotation_euler", frame=frame)


def giraffe_blink(g, frame, amount=1.0, hold=2):
    for pv, sx in g["lids"]:
        key_lid(pv, sx, frame - 1, 0.0)
        key_lid(pv, sx, frame + 2, amount)
        key_lid(pv, sx, frame + 2 + hold, amount)
        key_lid(pv, sx, frame + 6 + hold, 0.0)


STAND = {}


def giraffe_drink_pose(splay=36.0, neck=None, head=-80.0):
    """Front legs splayed sideways, body pitched forward, neck swung down to the ground."""
    drop = 2.28 * (1 - math.cos(math.radians(splay)))
    pitch = math.degrees(math.asin(min(0.9, drop / 1.35)))
    neck1 = neck if neck is not None else 95.0
    pose = {"body": [("X", pitch)],
            "neck1": [("X", neck1)], "neck2": [("X", 14.0)], "neck3": [("X", 12.0)],
            "head": [("X", head)],
            "fl_up.L": [("X", -pitch), ("Y", -splay)], "fl_up.R": [("X", -pitch), ("Y", splay)],
            "fl_ft.L": [("Y", splay * 0.6)], "fl_ft.R": [("Y", -splay * 0.6)],
            "hl_up.L": [("X", -pitch)], "hl_up.R": [("X", -pitch)],
            "tail": [("X", -pitch * 0.5)]}
    return pose


def solve_drink(g, target_z=0.06, splay=36.0, head=-80.0):
    """Find the neck swing that puts the muzzle at target_z (armature space, ground at z 0)."""
    arm = g["arm"]
    lo, hi = 40.0, 150.0
    for _ in range(18):
        mid = (lo + hi) / 2
        apply_pose(arm, giraffe_drink_pose(splay, mid, head))
        bpy.context.view_layer.update()
        z = (arm.matrix_world.inverted() @ bone_point(arm, "head", GIRAFFE_MUZZLE - Vector((0, 0, 0.08)))).z
        if z > target_z:
            lo = mid
        else:
            hi = mid
    apply_pose(arm, STAND)
    return giraffe_drink_pose(splay, (lo + hi) / 2, head)


# ------------------------------------------------------------------ chameleon
# Real scale (metres): about 0.45 m nose to tail coil. Faces -Y, standing on a branch along Y whose top is at
# z = 0 (branch radius ~0.03, centre z -0.03). Left side is +X.
CHAM_EYE = Vector((0.025, -0.112, 0.098))     # left eye turret centre (right: x mirrored)
CHAM_TAILC = Vector((0.045, 0.172, -0.040))   # centre of the tail coil


def _crest_z(y):
    return 0.07 + 0.052 * math.sqrt(max(0.0, 1.0 - (y / 0.084) ** 2))


def chameleon_parts():
    p = [
        ell((0, 0.0, 0.07), (0.026, 0.083, 0.052), "body", rot=(-0.10, 0, 0)),
        ell((0, 0.0, 0.042), (0.017, 0.062, 0.030), "body"),
        cap((0, -0.060, 0.080), 0.022, (0, -0.086, 0.088), 0.020, "head"),
        ell((0, -0.105, 0.090), (0.022, 0.040, 0.030), "head"),
        cap((0, -0.115, 0.087), 0.018, (0, -0.148, 0.082), 0.009, "head"),
        ell((0, -0.112, 0.074), (0.019, 0.040, 0.016), "head"),
        ell((0, -0.082, 0.113), (0.011, 0.030, 0.020), "head", rot=(0.5, 0, 0)),
    ]
    for i in range(11):
        y = -0.062 + 0.0125 * i
        zt = _crest_z(y) - 0.004
        p.append(cap((0, y, zt), 0.0042, (0, y + 0.004, zt + 0.0075), 0.0012, "body"))
    left = [
        cap((0.016, -0.125, 0.104), 0.0055, (0.011, -0.145, 0.094), 0.0035, "head"),
        cap((0.018, -0.045, 0.055), 0.0105, (0.040, -0.055, 0.035), 0.0078, "fl_up.L"),
        cap((0.040, -0.055, 0.035), 0.0078, (0.031, -0.070, 0.004), 0.0060, "fl_lo.L"),
        cap((0.031, -0.070, 0.004), 0.0058, (0.035, -0.071, -0.019), 0.0048, "fl_lo.L"),
        cap((0.031, -0.070, 0.004), 0.0050, (0.010, -0.077, 0.004), 0.0040, "fl_lo.L"),
        cap((0.018, 0.055, 0.055), 0.0115, (0.042, 0.068, 0.040), 0.0082, "hl_up.L"),
        cap((0.042, 0.068, 0.040), 0.0082, (0.031, 0.085, 0.004), 0.0062, "hl_lo.L"),
        cap((0.031, 0.085, 0.004), 0.0058, (0.035, 0.087, -0.019), 0.0048, "hl_lo.L"),
        cap((0.031, 0.085, 0.004), 0.0050, (0.010, 0.080, 0.004), 0.0040, "hl_lo.L"),
    ]
    p += left + mirror(left)
    tail = [((0, 0.072, 0.070), 0.0130, "tail1"), ((0, 0.108, 0.055), 0.0100, "tail1"),
            ((0.012, 0.138, 0.034), 0.0082, "tail2"), ((0.034, 0.158, 0.010), 0.0068, "tail2")]
    c = CHAM_TAILC
    n = 26
    for i in range(n + 1):
        u = i / n
        phi = math.radians(10 + 520 * u)
        R = 0.034 + (0.008 - 0.034) * u
        tail.append((c + Vector((0.0, R * math.sin(phi), R * math.cos(phi))), 0.0062 + (0.0025 - 0.0062) * u, "tail3"))
    for i in range(len(tail) - 1):
        p.append(cap(tail[i][0], tail[i][1], tail[i + 1][0], tail[i + 1][1], tail[i + 1][2]))
    return p


def chameleon_bones():
    b = [("body", (0, 0.06, 0.07), (0, -0.05, 0.08), None),
         ("head", (0, -0.065, 0.085), (0, -0.150, 0.085), "body"),
         ("tail1", (0, 0.072, 0.070), (0, 0.108, 0.055), "body"),
         ("tail2", (0, 0.108, 0.055), (0.034, 0.158, 0.010), "tail1"),
         ("tail3", (0.034, 0.158, 0.010), tuple(CHAM_TAILC), "tail2")]
    for s, x in (("L", 1), ("R", -1)):
        b += [(f"fl_up.{s}", (0.018 * x, -0.045, 0.055), (0.040 * x, -0.055, 0.035), "body"),
              (f"fl_lo.{s}", (0.040 * x, -0.055, 0.035), (0.031 * x, -0.070, 0.004), f"fl_up.{s}"),
              (f"hl_up.{s}", (0.018 * x, 0.055, 0.055), (0.042 * x, 0.068, 0.040), "body"),
              (f"hl_lo.{s}", (0.042 * x, 0.068, 0.040), (0.031 * x, 0.085, 0.004), f"hl_up.{s}")]
    return b


CHAM_CALM = {"base": (0.20, 0.55, 0.12), "band": (0.08, 0.34, 0.10), "stripe": (0.82, 0.90, 0.55),
             "speck": (0.10, 0.55, 0.50), "belly": (0.55, 0.75, 0.40)}
CHAM_HOT = {"base": (0.95, 0.32, 0.03), "band": (0.50, 0.03, 0.03), "stripe": (1.0, 0.86, 0.42),
            "speck": (0.20, 0.45, 0.85), "belly": (1.0, 0.70, 0.35)}


def chameleon_mat(name, calm=CHAM_CALM, hot=CHAM_HOT, dark=(0.10, 0.075, 0.05)):
    """Granular chameleon skin on the rest coordinates. Keyable: MOOD (0 calm green .. 1 excited orange),
    DARK (0 .. 1 dull brown, a backing-down rival)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for x in list(nt.nodes):
        if x.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(x)
    g = NB(nt)
    rest = g.node("ShaderNodeAttribute")
    rest.attribute_name = "rest"
    P_ = rest.outputs["Vector"]
    x, y, z = g.xyz(P_)
    mood = g.value("MOOD", 0.0)
    darkv = g.value("DARK", 0.0)
    tub = g.node("ShaderNodeTexVoronoi", Vector=P_, Scale=560.0)
    tubc = g.xyz(tub.outputs["Color"])
    nz = g.node("ShaderNodeTexNoise", Vector=P_, Scale=40.0, Detail=2.0)
    band_s = g.math("SINE", g.math("ADD", g.math("MULTIPLY", y, 75.0), g.math("MULTIPLY", nz.outputs["Fac"], 3.0)))
    band = g.ramp01(band_s, 0.35, 0.85)
    stripe = g.math("MULTIPLY", g.ramp01(g.math("ABSOLUTE", g.math("SUBTRACT", z, g.math("ADD", 0.052,
                                                                                            g.math("MULTIPLY", y, -0.12)))),
                                          0.0055, 0.0025),
                    g.ramp01(g.math("ABSOLUTE", y), 0.085, 0.06))
    stripe = g.math("MULTIPLY", stripe, 0.55)
    speck = g.math("MULTIPLY", g.ramp01(tubc[0], 0.93, 0.97), 0.8)
    belly = g.ramp01(z, 0.032, 0.018)

    def layer(c):
        col = g.mix(g.math("MULTIPLY", band, 0.85), c["base"], c["band"])
        col = g.mix(speck, col, c["speck"])
        col = g.mix(stripe, col, c["stripe"])
        col = g.mix(g.math("MULTIPLY", belly, 0.7), col, c["belly"])
        return col
    col = g.mix(mood, layer(calm), layer(hot))
    col = g.mix(g.math("MULTIPLY", tubc[1], 0.25), col, (0.0, 0.0, 0.0))
    col = g.mix(darkv, col, dark)
    bsdf = g.node("ShaderNodeBsdfPrincipled", Roughness=0.42)
    g.set(bsdf.inputs["Base Color"], col)
    P.set_input(bsdf, ["Subsurface Weight", "Subsurface"], 0.12)
    P.set_input(bsdf, ["Subsurface Radius"], (1.0, 0.6, 0.3))
    P.set_input(bsdf, ["Subsurface Scale"], 0.002)
    P.set_input(bsdf, ["Coat Weight", "Clearcoat"], 0.25)
    bump = g.node("ShaderNodeBump", Strength=0.55, Distance=0.00035)
    g.set(bump.inputs["Height"], g.ramp01(tub.outputs["Distance"], 0.5, 0.05))
    g.set(bsdf.inputs["Normal"], bump.outputs["Normal"])
    nt.links.new(bsdf.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def _turret_mesh(name, center, r):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=20, radius=r)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    attr = me.attributes.new("rest", "FLOAT_VECTOR", "POINT")
    attr.data.foreach_set("vector", [c for v in me.vertices for c in (v.co + center)])
    return me


def build_chameleon(col, prefix="CHM", voxel=0.0012, calm=CHAM_CALM, hot=CHAM_HOT):
    parts = chameleon_parts()
    arm = make_armature(f"{prefix}_ARM", col, chameleon_bones())
    skin = skin_from_parts(f"{prefix}_SKIN", col, parts, voxel=voxel, smooth=4, segs=20)
    mat = chameleon_mat(f"{prefix}_SKINM", calm, hot)
    skin.data.materials.append(mat)
    bind(skin, arm, parts, k=0.004)
    pupil = principled(f"{prefix}_PUPIL", (0.01, 0.01, 0.01), rough=0.05, coat=1.0)
    ring = principled(f"{prefix}_IRIS", (0.75, 0.62, 0.18), rough=0.3)
    eyes = []
    for sx in (1, -1):
        c = Vector((CHAM_EYE.x * sx, CHAM_EYE.y, CHAM_EYE.z))
        piv = empty(f"{prefix}_EYEPIV{sx:+d}", c, col, 0.005)
        tur = link(bpy.data.objects.new(f"{prefix}_TURRET{sx:+d}", _turret_mesh(f"{prefix}_TURRET{sx:+d}", c, 0.0145)), col)
        tur.data.materials.append(mat)
        tur.parent = piv
        # pupil sits on the turret's local +X (outward) axis; the pivot aims it
        tur.scale = (1.18, 1.0, 1.0)
        ir = _sphere(f"{prefix}_IRIS{sx:+d}", col, (0.0158, 0, 0), (0.0030, 0.0068, 0.0068), ring)
        pu = _sphere(f"{prefix}_PUPIL{sx:+d}", col, (0.0172, 0, 0), (0.0018, 0.0036, 0.0036), pupil)
        for o in (ir, pu):
            o.parent = piv
        if sx < 0:
            for o in (ir, pu):
                o.location.x *= -1
        bone_parent(piv, arm, "head")
        eyes.append((piv, sx))
    return {"arm": arm, "skin": skin, "mat": mat, "eyes": eyes, "parts": parts}


def aim_eye(piv, sx, frame, yaw, pitch=0.0):
    """Eye turret: yaw (deg) swings the pupil forward (+) / back (-), pitch up (+) / down (-)."""
    piv.rotation_euler = (0.0, math.radians(-pitch * sx), math.radians(-yaw * sx))
    if frame is not None:
        piv.keyframe_insert("rotation_euler", frame=frame)
