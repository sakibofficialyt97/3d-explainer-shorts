"""
"The Reason Airplane Windows Are Round 🤔" (original script and design).

    blender --background --python blender/projects/airplane_windows.py

Cast and places chosen for this story:
  * Nadia (about 40) flies home at golden hour in a modern airliner's window seat; Tom (about 75) sleeps
    beside her. She looks at the rounded window (1), traces its corner (2), turns back (3), and at the end
    rests her head by the window while the camera pulls out of the jet into the sunset (14, soft ending)
  * 1954: a silver first-generation jet airliner (original design, no real livery) over the clouds at dusk (4),
    its square-cornered windows (5), the fuselage tearing open in midair (6)
  * a cut-away modern fuselage: air pumped into the cabin (7), the ring swelling like a balloon (8)
  * macro on the aluminium skin: stress lines flow around a square window (9), bunch at the sharp corner (10),
    a crack ticks out flight after flight (11), the skin rips open (12); a round window spreads them evenly (13)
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
import anim_kit as A  # noqa: E402
import characters as C  # noqa: E402
import environments as E  # noqa: E402
import pipeline as P  # noqa: E402
import scene_kit as K  # noqa: E402
from scene_kit import blink, empty, key_bone_rot, key_loc, key_rot, key_vis, link, principled  # noqa: E402

PROJECT = "airplane-windows"
DATA = json.load(open(os.path.join(P.PROJECTS_DIR, PROJECT, "shots.json"), encoding="utf-8"))
FPS = DATA["fps"]
SHOTS = {s["id"]: s for s in DATA["shots"]}
SR = lambda sid: P.shot_frames(SHOTS[sid], FPS)  # noqa: E731
F = lambda sec: round(sec * FPS) + 1  # noqa: E731
RNG = random.Random(54)
MOVES = {}

CAB_O = Vector((0.0, 0.0, 0.0))         # modern jet: cabin floor at z 0, fuselage axis along Y (nose at -Y)
COM_O = Vector((6000.0, 0.0, 0.0))      # 1954 jet over the clouds (its own big sky dome)
CUT_O = Vector((14000.0, 0.0, 0.0))     # cut-away fuselage
PAN_O = Vector((17000.0, 0.0, 0.0))     # macro skin panel with the square window
RND_O = Vector((17040.0, 0.0, 0.0))     # macro skin panel with the round window

CZ = 0.75          # modern fuselage axis height above the cabin floor
R_IN, R_OUT = 1.85, 1.98
WIN_W, WIN_H, WIN_R, WIN_Z = 0.27, 0.37, 0.09, 1.2
WIN_YS = [-0.1 + 0.53 * k for k in range(-11, 12)]
ROW_YS = [0.8 * k for k in range(-6, 7)]
SEAT_XS = (0.42, 0.88, 1.34)


def ranges(*sids):
    return [SR(s) for s in sids]


def cam(sid, focus, lens, fw, az, el, fstop=0):
    return A.camera(SHOTS, FPS, MOVES, sid, focus, lens, fw, az, el, fstop)


def cam_at(sid, pos, focus, lens, fstop=0):
    return A.camera_at(SHOTS, FPS, MOVES, sid, pos, focus, lens, fstop)


def parent_keep(ob, par):
    bpy.context.view_layer.update()
    ob.parent = par
    ob.matrix_parent_inverse = par.matrix_world.inverted()
    return ob


def new_col(name, parent="SETS"):
    return P.get_collection(name, P.get_collection(parent))


def objs_in(col):
    return list(col.all_objects)


def apply_mods(ob):
    """Bake the modifier stack into the mesh (booleans are slow to re-evaluate every frame)."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(ev)
    for md in list(ob.modifiers):
        ob.modifiers.remove(md)
    old = ob.data
    ob.data = me
    if old.users == 0:
        bpy.data.meshes.remove(old)
    return ob


# ------------------------------------------------------------------ materials
def find_input(node, names):
    for n in names:
        if n in node.inputs:
            return node.inputs[n]
    raise KeyError(names)


def emit_mat(name, color, strength):
    return principled(name, color, rough=0.5, emit=strength, emit_color=color)


def key_emit(mat, frame, strength):
    b = mat.node_tree.nodes["Principled BSDF"]
    A.key_socket(find_input(b, ["Emission Strength"]), frame, strength)


def brushed(name, color, rough=0.3, aniso=0.5, metal=1.0):
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Base Color"], (*color, 1))
    P.set_input(b, ["Metallic"], metal)
    P.set_input(b, ["Roughness"], rough)
    P.set_input(b, ["Anisotropic"], aniso)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (2.0, 60.0, 2.0)
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 30.0
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    rr = nt.nodes.new("ShaderNodeMapRange")
    rr.inputs["To Min"].default_value = rough * 0.75
    rr.inputs["To Max"].default_value = rough * 1.3
    nt.links.new(nz.outputs["Fac"], rr.inputs["Value"])
    nt.links.new(rr.outputs["Result"], find_input(b, ["Roughness"]))
    return m


def math_node(nt, op, a=None, b=None, v1=None):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    for i, x in enumerate((a, b)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            n.inputs[i].default_value = x
        else:
            nt.links.new(x, n.inputs[i])
    return n.outputs[0]


def fuselage_paint(name, inner, upper, lower, stripe, stripe_z=(-0.2, -0.1), belly_z=-0.75):
    """One material for a solidified fuselage shell (object origin on the axis): the cabin side gets
    `inner`, the outside a paint scheme by height (white top, stripe, grey belly)."""
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Roughness"], 0.35)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
    sepn = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sepn.inputs["Vector"])
    dot = math_node(nt, "ADD", math_node(nt, "MULTIPLY", sepn.outputs["X"], sep.outputs["X"]),
                    math_node(nt, "MULTIPLY", sepn.outputs["Z"], sep.outputs["Z"]))
    outside = math_node(nt, "GREATER_THAN", dot, 0.0)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    el = ramp.color_ramp.elements
    zmap = lambda z: z * 0.25 + 0.5  # noqa: E731  (z -2..2 -> 0..1)
    el[0].position, el[0].color = 0.0, (*lower, 1)
    el[1].position, el[1].color = zmap(belly_z), (*upper, 1)
    e = el.new(zmap(stripe_z[0]))
    e.color = (*stripe, 1)
    e = el.new(zmap(stripe_z[1]))
    e.color = (*upper, 1)
    zn = math_node(nt, "ADD", math_node(nt, "MULTIPLY", sep.outputs["Z"], 0.25), 0.5)
    nt.links.new(zn, ramp.inputs["Fac"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(outside, mix.inputs["Factor"])
    mix.inputs[6].default_value = (*inner, 1)
    nt.links.new(ramp.outputs["Color"], mix.inputs[7])
    nt.links.new(mix.outputs[2], find_input(b, ["Base Color"]))
    rough = nt.nodes.new("ShaderNodeMix")
    rough.data_type = "FLOAT"
    nt.links.new(outside, rough.inputs["Factor"])
    rough.inputs[2].default_value = 0.55
    rough.inputs[3].default_value = 0.22
    nt.links.new(rough.outputs[0], find_input(b, ["Roughness"]))
    return m


def sky_mat(name, horizon, zenith, below, strength=1.0):
    """Sky dome by direction from its centre: `below` under the horizon, horizon -> zenith above."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nrm = nt.nodes.new("ShaderNodeVectorMath")
    nrm.operation = "NORMALIZE"
    nt.links.new(tc.outputs["Object"], nrm.inputs[0])
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(nrm.outputs[0], sep.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.40, (*below, 1)
    el[1].position, el[1].color = 0.95, (*zenith, 1)
    e = el.new(0.50)
    e.color = (*horizon, 1)
    e = el.new(0.47)
    e.color = (*[min(1, c * 1.15) for c in horizon], 1)
    zn = math_node(nt, "ADD", math_node(nt, "MULTIPLY", sep.outputs["Z"], 0.5), 0.5)
    nt.links.new(zn, ramp.inputs["Fac"])
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = strength
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def cloud_mat(name, color=(1.0, 0.97, 0.94), scale=0.006, cover=0.52, glow=0.25):
    """Flat procedural cloud deck (seen from above). Node 'MAP' location is keyed to scroll it."""
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Base Color"], (*color, 1))
    P.set_input(b, ["Roughness"], 1.0)
    P.set_input(b, ["Emission Color"], (*color, 1))
    P.set_input(b, ["Emission Strength"], glow)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.name = "MAP"
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = 10.0
    nz.inputs["Roughness"].default_value = 0.62
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = cover
    ramp.color_ramp.elements[1].position = cover + 0.1
    nt.links.new(nz.outputs["Fac"], ramp.inputs["Fac"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.6
    nt.links.new(nz.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], find_input(b, ["Normal"]))
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(ramp.outputs["Color"], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(b.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m, mp


def stress_mat(name, corners, color=(0.2, 0.85, 1.0), hot=(1.0, 0.18, 0.05)):
    """Glowing stress lines. Moving dashes along X (node 'PHASE' keyed), red near the `corners`
    scaled by node 'HEAT' (keyed). Node 'GAIN' scales the whole glow."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs["Vector"])
    phase = nt.nodes.new("ShaderNodeValue")
    phase.name = "PHASE"
    heat = nt.nodes.new("ShaderNodeValue")
    heat.name = "HEAT"
    gain = nt.nodes.new("ShaderNodeValue")
    gain.name = "GAIN"
    gain.outputs[0].default_value = 1.0
    wave = math_node(nt, "SINE", math_node(nt, "ADD", math_node(nt, "MULTIPLY", sep.outputs["X"], 9.0), phase.outputs[0]))
    dash = math_node(nt, "ADD", math_node(nt, "MULTIPLY", wave, 0.35), 0.75)
    hotf = None
    if corners:
        dmin = None
        for c in corners:
            vm = nt.nodes.new("ShaderNodeVectorMath")
            vm.operation = "DISTANCE"
            nt.links.new(geo.outputs["Position"], vm.inputs[0])
            vm.inputs[1].default_value = c
            d = vm.outputs["Value"]
            dmin = d if dmin is None else math_node(nt, "MINIMUM", dmin, d)
        near = nt.nodes.new("ShaderNodeMapRange")
        near.inputs["From Min"].default_value = 0.03
        near.inputs["From Max"].default_value = 0.38
        near.inputs["To Min"].default_value = 1.0
        near.inputs["To Max"].default_value = 0.0
        nt.links.new(dmin, near.inputs["Value"])
        hotf = math_node(nt, "MULTIPLY", near.outputs["Result"], heat.outputs[0])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value = (*color, 1)
    mix.inputs[7].default_value = (*hot, 1)
    if hotf is not None:
        nt.links.new(hotf, mix.inputs["Factor"])
    else:
        mix.inputs["Factor"].default_value = 0.0
    strength = math_node(nt, "MULTIPLY", dash, gain.outputs[0])
    if hotf is not None:
        strength = math_node(nt, "MULTIPLY", strength, math_node(nt, "ADD", math_node(nt, "MULTIPLY", hotf, 3.0), 1.0))
    strength = math_node(nt, "MULTIPLY", strength, 4.0)
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(mix.outputs[2], em.inputs["Color"])
    nt.links.new(strength, em.inputs["Strength"])
    nt.links.new(em.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def node_val(mat, name):
    return mat.node_tree.nodes[name].outputs[0]


def radial_glow(name, color_in, color_out, strength):
    """Soft spherical glow sprite, transparent at the rim. Node 'GLOW' = emission."""
    m, nt = K.node_mat(name)
    for x in list(nt.nodes):
        if x.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(x)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    gr = nt.nodes.new("ShaderNodeTexGradient")
    gr.gradient_type = "SPHERICAL"
    nt.links.new(tc.outputs["Object"], gr.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*color_out, 1)
    ramp.color_ramp.elements[1].color = (*color_in, 1)
    ramp.color_ramp.elements[1].position = 0.8
    nt.links.new(gr.outputs["Fac"], ramp.inputs["Fac"])
    em = nt.nodes.new("ShaderNodeEmission")
    em.name = "GLOW"
    em.inputs["Strength"].default_value = strength
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    pw = math_node(nt, "POWER", gr.outputs["Fac"], 0.7)
    nt.links.new(pw, mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def glass_mat(name, tint=(0.9, 0.95, 1.0), rough=0.03):
    m = principled(name, tint, rough=rough)
    b = m.node_tree.nodes["Principled BSDF"]
    P.set_input(b, ["Transmission Weight", "Transmission"], 1.0)
    P.set_input(b, ["IOR"], 1.05)
    return m


# ------------------------------------------------------------------ geometry helpers
def rr_points(w, h, r, seg=8):
    """Rounded rectangle outline (u, v), counter-clockwise, 4*(seg+1) points. r=0 gives sharp corners."""
    pts = []
    for cu, cv, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180),
                       (w / 2 - r, -h / 2 + r, 270)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((cu + r * math.cos(a), cv + r * math.sin(a)))
    return pts


def to3(axis, u, v, d):
    """Profile point (u, v) at depth d along `axis` ('X' or 'Y')."""
    return Vector((d, u, v)) if axis == "X" else Vector((u, d, v))


def prism(bm, pts, axis, d0, d1, matrix=Matrix()):
    """Closed prism of a 2D outline between depths d0..d1 along axis."""
    a = [bm.verts.new(matrix @ to3(axis, u, v, d0)) for u, v in pts]
    b = [bm.verts.new(matrix @ to3(axis, u, v, d1)) for u, v in pts]
    n = len(pts)
    faces = [bm.faces.new(a[::-1]), bm.faces.new(b)]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((a[i], a[j], b[j], b[i])))
    return faces


def ring(bm, outer, inner, axis, d0, d1, matrix=Matrix()):
    """Solid frame between two outlines with the same point count."""
    n = len(outer)
    lo = [[bm.verts.new(matrix @ to3(axis, u, v, d)) for u, v in pts] for pts, d in
          ((outer, d0), (inner, d0), (outer, d1), (inner, d1))]
    o0, i0, o1, i1 = lo
    faces = []
    for i in range(n):
        j = (i + 1) % n
        faces += [bm.faces.new((o0[j], o0[i], i0[i], i0[j])), bm.faces.new((o1[i], o1[j], i1[j], i1[i])),
                  bm.faces.new((o0[i], o0[j], o1[j], o1[i])), bm.faces.new((i0[j], i0[i], i1[i], i1[j]))]
    return faces


def tube_shell(name, col, radius, y0, y1, mat, thickness, segs=96, arc=(0, 360)):
    """Open cylinder (or arc of one) along Y around the object origin, solidified (centred)."""
    bm = bmesh.new()
    n = segs
    full = (arc[1] - arc[0]) >= 360
    cnt = n if full else n + 1
    rows = []
    for y in (y0, y1):
        row = []
        for i in range(cnt):
            a = math.radians(arc[0] + (arc[1] - arc[0]) * i / n)
            row.append(bm.verts.new((radius * math.cos(a), y, radius * math.sin(a))))
        rows.append(row)
    for i in range(n):
        j = (i + 1) % cnt if full else i + 1
        bm.faces.new((rows[0][i], rows[0][j], rows[1][j], rows[1][i]))
    ob = A.mesh_obj(name, col, bm, mat, smooth=True)
    sd = ob.modifiers.new("solid", "SOLIDIFY")
    sd.thickness, sd.offset, sd.use_even_offset = thickness, 0.0, True
    return ob


def multi_box(name, col, parts, mats, bevel=0.012):
    """One object from several boxes: parts = (center, size, mat_index, rot_x_degrees)."""
    bm = bmesh.new()
    for c, s, mi, rx in parts:
        mtx = Matrix.Translation(Vector(c)) @ Matrix.Rotation(math.radians(rx), 4, "X") @ Matrix.Diagonal((*s, 1))
        res = bmesh.ops.create_cube(bm, size=1.0, matrix=mtx)
        for f in {f for v in res["verts"] for f in v.link_faces}:
            f.material_index = mi
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    ob = link(bpy.data.objects.new(name, me), col)
    if bevel:
        md = ob.modifiers.new("bevel", "BEVEL")
        md.width, md.segments, md.limit_method = bevel, 2, "ANGLE"
        ob.modifiers.new("wn", "WEIGHTED_NORMAL")
    for p in me.polygons:
        p.use_smooth = True
    return ob


def polygon_slab(name, col, pts, plane, thickness, mat, offset=0.0):
    """Flat extruded polygon: plane 'XY' (pts are x,y; extruded in z) or 'YZ' (pts y,z; extruded in x)."""
    bm = bmesh.new()
    t = thickness / 2
    if plane == "XY":
        lo = [bm.verts.new((x, y, offset - t)) for x, y in pts]
        hi = [bm.verts.new((x, y, offset + t)) for x, y in pts]
    else:
        lo = [bm.verts.new((offset - t, y, z)) for y, z in pts]
        hi = [bm.verts.new((offset + t, y, z)) for y, z in pts]
    n = len(pts)
    bm.faces.new(lo[::-1])
    bm.faces.new(hi)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    ob = A.mesh_obj(name, col, bm, mat, smooth=False)
    md = ob.modifiers.new("bevel", "BEVEL")
    md.width, md.segments, md.limit_method = min(0.04, thickness * 0.3), 2, "ANGLE"
    return ob


def sky_dome(col, origin, radius, horizon, zenith, below, strength=1.0, name="SKY"):
    k = E.Kit(col, origin, 0.0)
    return k.sphere(f"{name}_DOME", (0, 0, 0), radius, sky_mat(f"{name}_SKY", horizon, zenith, below, strength),
                    subdiv=4)


def sun(name, col, travel, energy, color, angle=2.0):
    sd = bpy.data.lights.new(name, "SUN")
    sd.energy, sd.color, sd.angle = energy, color, math.radians(angle)
    lo = link(bpy.data.objects.new(name, sd), col)
    lo.rotation_euler = Vector(travel).normalized().to_track_quat("-Z", "Y").to_euler()
    return lo


# ------------------------------------------------------------------ set: modern jet (cabin + exterior)
def seat_mesh(col, fabric, cover, plastic, metal):
    parts = [((0, 0.0, 0.45), (0.44, 0.47, 0.12), 0, 0),
             ((0, 0.27, 0.83), (0.44, 0.09, 0.66), 0, -12),
             ((0, 0.335, 0.83), (0.44, 0.04, 0.64), 2, -12),
             ((0, 0.30, 1.04), (0.40, 0.105, 0.17), 1, -12),
             ((0.245, 0.0, 0.63), (0.05, 0.44, 0.05), 2, 0),
             ((-0.245, 0.0, 0.63), (0.05, 0.44, 0.05), 2, 0),
             ((0, -0.04, 0.2), (0.36, 0.05, 0.36), 3, 0),
             ((0, 0.30, 0.25), (0.38, 0.04, 0.05), 3, 0)]
    ob = multi_box("SEAT_PROTO", col, parts, [fabric, cover, plastic, metal], bevel=0.015)
    return ob


def build_jet():
    col = new_col("JET")
    lights = P.get_collection("JET_LIGHTS", P.get_collection("LIGHTS"))
    k = E.Kit(col, CAB_O, 0.0)
    shell_m = fuselage_paint("JET_SHELL", inner=(0.80, 0.78, 0.74), upper=(0.92, 0.93, 0.94),
                             lower=(0.55, 0.58, 0.62), stripe=(0.05, 0.42, 0.50))
    paint = principled("JET_PAINT", (0.92, 0.93, 0.94), rough=0.25)
    belly = principled("JET_BELLY", (0.55, 0.58, 0.62), rough=0.3, metal=0.3)
    teal = principled("JET_TAIL", (0.05, 0.42, 0.50), rough=0.3)
    dark = principled("JET_DARK", (0.02, 0.02, 0.025), rough=0.3)
    bezel_m = principled("WIN_BEZEL", (0.86, 0.85, 0.82), rough=0.42)
    shade_m = principled("WIN_SHADE", (0.78, 0.77, 0.74), rough=0.5)
    glass = glass_mat("WIN_GLASS")
    carpet = E.mat_fabric("CAB_CARPET", (0.10, 0.12, 0.16))
    bins = principled("CAB_BINS", (0.88, 0.87, 0.84), rough=0.4)
    cove = emit_mat("CAB_COVE", (1.0, 0.82, 0.6), 3.0)
    fabric = E.mat_fabric("SEAT_FABRIC", (0.06, 0.10, 0.20))
    cover = E.mat_fabric("SEAT_COVER", (0.82, 0.82, 0.80))
    plastic = principled("SEAT_PLASTIC", (0.16, 0.16, 0.17), rough=0.45)
    metal = principled("SEAT_METAL", (0.5, 0.5, 0.52), rough=0.3, metal=1.0)

    # pressure shell with the window holes (cut once, then baked)
    shell = tube_shell("JET_SHELL", col, (R_IN + R_OUT) / 2, -9.0, 9.0, shell_m, R_OUT - R_IN)
    shell.location = CAB_O + Vector((0, 0, CZ))
    cut_bm = bmesh.new()
    win = rr_points(WIN_W, WIN_H, WIN_R)
    for y in WIN_YS:
        for sx in (-1, 1):
            prism(cut_bm, win, "X", min(sx * 1.6, sx * 2.3), max(sx * 1.6, sx * 2.3),
                  Matrix.Translation((0, y, WIN_Z - CZ)))
    cutter = A.mesh_obj("JET_WIN_CUTTER", col, cut_bm, dark, smooth=False)
    cutter.location = shell.location
    bo = shell.modifiers.new("windows", "BOOLEAN")
    bo.operation, bo.solver, bo.object = "DIFFERENCE", "EXACT", cutter
    apply_mods(shell)
    bpy.data.objects.remove(cutter)

    # window reveals, panes, shades
    frame_bm, glass_bm, shade_bm = bmesh.new(), bmesh.new(), bmesh.new()
    outer = rr_points(WIN_W + 0.13, WIN_H + 0.15, WIN_R + 0.07)
    for y in WIN_YS:
        for sx in (-1, 1):
            x_in = sx * math.sqrt(R_IN ** 2 - (WIN_Z - CZ) ** 2)
            mtx = Matrix.Translation((0, y, WIN_Z))
            def span(d0, d1):
                return min(x_in + sx * d0, x_in + sx * d1), max(x_in + sx * d0, x_in + sx * d1)
            ring(frame_bm, outer, win, "X", *span(-0.035, 0.01), mtx)
            ring(frame_bm, rr_points(WIN_W + 0.012, WIN_H + 0.012, WIN_R + 0.006), win, "X", *span(0.0, 0.14), mtx)
            prism(glass_bm, win, "X", *span(0.10, 0.105), mtx)
            prism(shade_bm, rr_points(WIN_W - 0.01, 0.07, 0.0), "X", *span(0.025, 0.035),
                  Matrix.Translation((0, y, WIN_Z + WIN_H / 2 - 0.04)))
    frames = A.mesh_obj("WIN_FRAMES", col, frame_bm, bezel_m, smooth=False)
    panes = A.mesh_obj("WIN_PANES", col, glass_bm, glass, smooth=False)
    shades = A.mesh_obj("WIN_SHADES", col, shade_bm, shade_m, smooth=False)
    for ob in (frames, panes, shades):
        ob.location = CAB_O

    # cabin: floor, bins, ceiling cove, end walls
    half_floor = math.sqrt(R_IN ** 2 - CZ ** 2)
    k.box("CAB_FLOOR", (0, 0, -0.03), (2 * half_floor, 18.0, 0.06), carpet, bevel=0)
    k.box("CAB_FLOOR_UNDER", (0, 0, -0.45), (2 * half_floor, 18.0, 0.7), dark, bevel=0)
    for sx in (-1, 1):
        k.box(f"CAB_BIN_{sx}", (sx * 1.22, 0, 1.98), (0.62, 13.0, 0.38), bins, bevel=0.05,
              rot=(0, math.radians(sx * 16), 0))
        k.box(f"CAB_BINLIP_{sx}", (sx * 0.93, 0, 1.75), (0.06, 13.0, 0.05), cove, bevel=0)
        k.box(f"CAB_PSU_{sx}", (sx * 1.05, 0, 1.73), (0.42, 13.0, 0.03), bins, bevel=0.01)
    k.box("CAB_CEIL", (0, 0, 2.30), (1.5, 13.0, 0.05), bins, bevel=0.02)
    k.box("CAB_CEIL_COVE", (0, 0, 2.27), (0.4, 13.0, 0.01), cove, bevel=0)
    for y in (-6.6, 6.6):
        k.box(f"CAB_BULKHEAD_{y}", (0, y, 1.1), (3.8, 0.1, 2.6), bins, bevel=0.02)
    # seats
    proto = seat_mesh(col, fabric, cover, plastic, metal)
    seats = {}
    for y in ROW_YS:
        for sx in (-1, 1):
            for x in SEAT_XS:
                s = proto.copy()
                link(s, col)
                s.location = CAB_O + Vector((sx * x, y, 0))
                seats[(sx, x, y)] = s
    bpy.data.objects.remove(proto)
    # the row in front of Nadia is between the camera and her: hidden from camera rays only
    for x in SEAT_XS:
        A.no_camera(seats[(1, x, -0.8)])

    # exterior: nose, tail, wings, engines, fin
    ext = []
    nose = k.sphere("JET_NOSE", (0, -9.0, CZ), R_OUT, shell_m, scale=(1, 2.3, 1), subdiv=5)
    ext.append(nose)
    for i, sx in enumerate((-1, 1)):
        ext.append(k.box(f"JET_COCKPIT_{i}", (sx * 0.72, -12.2, CZ + 1.08), (0.75, 0.55, 0.24), dark, bevel=0.03,
                         rot=(math.radians(-38), 0, math.radians(sx * 28))))
    tail = k.cyl("JET_TAILCONE", (0, 14.0, CZ + 0.45), R_OUT, 10.0, shell_m, radius2=0.45, segs=64,
                 rot=(math.radians(-90 + 5.5), 0, 0))
    ext.append(tail)
    fin = polygon_slab("JET_FIN", col, [(12.0, 2.0), (18.2, 2.0), (20.6, 8.2), (18.4, 8.2)], "YZ", 0.3, teal)
    fin.location = CAB_O
    ext.append(fin)
    for sx in (-1, 1):
        wing = polygon_slab(f"JET_WING_{sx}", col, [(sx * 1.6, -0.2), (sx * 17.0, 5.6), (sx * 17.0, 7.1),
                                                    (sx * 1.6, 5.4)], "XY", 0.32, paint, offset=-0.55)
        wing.location = CAB_O
        stab = polygon_slab(f"JET_STAB_{sx}", col, [(sx * 0.5, 15.6), (sx * 6.2, 18.6), (sx * 6.2, 19.6),
                                                    (sx * 0.5, 19.0)], "XY", 0.18, paint, offset=CZ + 0.9)
        stab.location = CAB_O
        nac = k.cyl(f"JET_NACELLE_{sx}", (sx * 5.8, 1.9, -1.75), 0.95, 3.8, paint, radius2=0.75, segs=48,
                    rot=(math.radians(90), 0, 0))
        fan = k.cyl(f"JET_FAN_{sx}", (sx * 5.8, -0.02, -1.75), 0.82, 0.05, dark, segs=48,
                    rot=(math.radians(90), 0, 0))
        pylon = k.box(f"JET_PYLON_{sx}", (sx * 5.8, 2.6, -0.78), (0.22, 3.2, 0.3), paint, bevel=0.03)
        ext += [wing, stab, nac, fan, pylon]

    # outside: sky dome + cloud deck far below
    sky = sky_dome(col, CAB_O, 1200.0, horizon=(1.0, 0.66, 0.42), zenith=(0.16, 0.30, 0.62),
                   below=(0.85, 0.62, 0.48), strength=1.0, name="JET")
    cm, cmap = cloud_mat("JET_CLOUDS", color=(1.0, 0.86, 0.72), scale=0.005, cover=0.48, glow=0.35)
    clouds = k.plane("JET_CLOUDS", (0, 0, -320), (5000, 5000), cm)

    # lights: low sun through the +X windows, warm cabin
    sn = sun("JET_SUN", lights, (-0.92, 0.32, -0.2), 4.0, (1.0, 0.62, 0.36), angle=1.5)
    ceil = A.area("JET_CEIL", lights, CAB_O + Vector((0, 0, 2.2)), CAB_O + Vector((0, 0, 0)), 260,
                  (1.0, 0.85, 0.68), 1.0, 12.0)
    read = A.spot("JET_READ", lights, CAB_O + Vector((1.15, 0.1, 1.7)), CAB_O + Vector((1.35, -0.05, 1.0)), 18,
                  (1.0, 0.86, 0.7), angle=40, blend=0.8, size=0.08)
    fill = A.area("JET_FILL", lights, CAB_O + Vector((0.2, -1.5, 1.4)), CAB_O + Vector((1.3, 0, 1.1)), 25,
                  (0.9, 0.92, 1.0), 0.8)
    for lo in (ceil, fill):
        lo.visible_camera = False
    return {"col": col, "lights": [sn, ceil, read, fill], "cloud_map": cmap, "exterior": ext, "sky": sky,
            "clouds": clouds}


# ------------------------------------------------------------------ set: 1954 jet over the clouds
def build_comet():
    col = new_col("COMET")
    lights = P.get_collection("COM_LIGHTS", P.get_collection("LIGHTS"))
    k = E.Kit(col, COM_O, 0.0)
    skin = fuselage_paint("COM_SKIN", inner=(0.2, 0.2, 0.2), upper=(0.90, 0.90, 0.88), lower=(0.62, 0.64, 0.66),
                          stripe=(0.08, 0.16, 0.40), stripe_z=(-0.14, -0.02), belly_z=-0.5)
    nt = skin.node_tree
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Metallic"], 0.35)
    silver = brushed("COM_SILVER", (0.72, 0.73, 0.75), rough=0.25, aniso=0.3)
    white = principled("COM_WHITE", (0.90, 0.90, 0.88), rough=0.3)
    dark = principled("COM_DARK", (0.015, 0.015, 0.02), rough=0.4)
    win_glow = emit_mat("COM_WINLIGHT", (1.0, 0.72, 0.42), 1.6)
    frame_m = principled("COM_FRAME", (0.75, 0.76, 0.78), rough=0.2, metal=1.0)
    RC = 1.5
    front, rear = [], []

    def tube(name, y0, y1):
        t = tube_shell(name, col, RC, y0, y1, skin, 0.06, segs=80)
        t.location = COM_O
        return t

    front.append(tube("COM_TUBE_F", -13.0, -2.75))
    rear.append(tube("COM_TUBE_R", -2.75, 12.0))
    front.append(k.sphere("COM_NOSE", (0, -13.0, 0), RC, skin, scale=(1, 3.1, 1), subdiv=5))
    for i, sx in enumerate((-1, 1)):
        front.append(k.box(f"COM_COCKPIT_{i}", (sx * 0.45, -15.8, 0.92), (0.55, 0.5, 0.2), dark, bevel=0.02,
                           rot=(math.radians(-30), 0, math.radians(sx * 24))))
    rear.append(k.cyl("COM_TAILCONE", (0, 16.5, 0.25), RC, 9.0, skin, radius2=0.32, segs=64,
                      rot=(math.radians(-90 + 3.2), 0, 0)))
    fin = polygon_slab("COM_FIN", col, [(14.5, 1.0), (20.4, 1.0), (21.6, 6.2), (19.7, 6.2)], "YZ", 0.26, white)
    fin.location = COM_O
    rear.append(fin)
    for sx in (-1, 1):
        wing = polygon_slab(f"COM_WING_{sx}", col, [(sx * 1.2, -3.2), (sx * 17.5, 2.9), (sx * 17.5, 4.8),
                                                    (sx * 1.2, 4.6)], "XY", 0.36, silver, offset=-0.95)
        wing.location = COM_O
        stab = polygon_slab(f"COM_STAB_{sx}", col, [(sx * 0.4, 17.2), (sx * 5.8, 19.6), (sx * 5.8, 20.6),
                                                    (sx * 0.4, 20.3)], "XY", 0.18, silver, offset=0.9)
        stab.location = COM_O
        rear += [wing, stab]
        for j, x in enumerate((2.3, 3.5)):
            yl = -3.2 + (x - 1.2) * (6.1 / 16.3)
            rear.append(k.cyl(f"COM_INTAKE_{sx}{j}", (sx * x, yl - 0.25, -0.92), 0.42, 0.6, silver,
                              rot=(math.radians(90), 0, 0)))
            rear.append(k.cyl(f"COM_INTAKE_D_{sx}{j}", (sx * x, yl - 0.56, -0.92), 0.33, 0.04, dark,
                              rot=(math.radians(90), 0, 0)))
            rear.append(k.cyl(f"COM_EXHAUST_{sx}{j}", (sx * x, 4.8, -0.92), 0.32, 0.5, dark,
                              rot=(math.radians(90), 0, 0)))
    # square-cornered windows along both sides (+ the two little roof windows)
    wins = {}
    zc = 0.32
    phi = math.asin(zc / RC)
    for i, y in enumerate([-10.4 + 1.15 * n for n in range(18)]):
        if -3.3 < y < -2.2:
            continue
        for sx in (-1, 1):
            x = sx * (math.sqrt(RC ** 2 - zc ** 2) + 0.005)
            fr = k.box(f"COM_WINFRAME_{sx}_{i}", (x, y, zc), (0.03, 0.56, 0.62), frame_m, bevel=0,
                       rot=(0, sx * -phi if sx > 0 else phi, 0))
            gl = k.box(f"COM_WIN_{sx}_{i}", (x - sx * 0.006, y, zc), (0.03, 0.46, 0.52), win_glow, bevel=0,
                       rot=(0, sx * -phi if sx > 0 else phi, 0))
            (front if y < -2.75 else rear).extend([fr, gl])
            wins[(sx, round(y, 2))] = gl
    for j, y in enumerate((-4.2, -3.55)):
        rf = k.box(f"COM_ROOFWIN_{j}", (0, y, RC + 0.005), (0.42, 0.42, 0.03), dark, bevel=0)
        front.append(rf)
    # sky, clouds, sea
    sky = sky_dome(col, COM_O, 3200.0, horizon=(1.0, 0.55, 0.30), zenith=(0.10, 0.16, 0.38),
                   below=(0.55, 0.36, 0.30), strength=1.0, name="COM")
    cm, cmap = cloud_mat("COM_CLOUDS", color=(1.0, 0.78, 0.62), scale=0.004, cover=0.5, glow=0.3)
    clouds = k.plane("COM_CLOUDS", (0, 0, -520), (9000, 9000), cm)
    sea = k.plane("COM_SEA", (0, 0, -2400), (9000, 9000), principled("COM_SEA", (0.02, 0.05, 0.09), rough=0.15))
    sn = sun("COM_SUN", lights, (0.55, 0.82, -0.12), 3.5, (1.0, 0.56, 0.30), angle=1.5)
    rim = A.area("COM_RIM", lights, COM_O + Vector((-12, -20, 8)), COM_O, 900, (0.75, 0.82, 1.0), 10.0)
    rim.visible_camera = False
    return {"col": col, "front": front, "rear": rear, "wins": wins, "cloud_map": cmap,
            "lights": [sn, rim], "extra": [sky, clouds, sea], "white": white, "dark": dark, "silver": silver}


# ------------------------------------------------------------------ set: cut-away fuselage (7, 8)
def build_cutaway():
    col = new_col("CUTAWAY")
    lights = P.get_collection("CUT_LIGHTS", P.get_collection("LIGHTS"))
    k = E.Kit(col, CUT_O, 0.0)
    shell_m = fuselage_paint("CUT_SHELL", inner=(0.82, 0.80, 0.76), upper=(0.92, 0.93, 0.94),
                             lower=(0.55, 0.58, 0.62), stripe=(0.05, 0.42, 0.50))
    cut_edge = principled("CUT_EDGE", (0.95, 0.35, 0.12), rough=0.5)
    dark = principled("CUT_DARK", (0.05, 0.05, 0.06), rough=0.6)
    carpet = E.mat_fabric("CUT_CARPET", (0.10, 0.12, 0.16))
    fabric = E.mat_fabric("CUT_SEAT", (0.06, 0.10, 0.20))
    cover = E.mat_fabric("CUT_COVER", (0.82, 0.82, 0.80))
    plastic = principled("CUT_PLASTIC", (0.16, 0.16, 0.17), rough=0.45)
    metal = principled("CUT_METAL", (0.5, 0.5, 0.52), rough=0.3, metal=1.0)
    duct = principled("CUT_DUCT", (0.25, 0.65, 0.95), rough=0.35, emit=0.6, emit_color=(0.3, 0.7, 1.0))
    # half shell (far side kept) for the side view, full tube for the end-on view
    half = tube_shell("CUT_HALF", col, (R_IN + R_OUT) / 2, -7.0, 7.0, shell_m, R_OUT - R_IN, arc=(-100, 100))
    half.location = CUT_O + Vector((0, 0, CZ))
    full = tube_shell("CUT_FULL", col, (R_IN + R_OUT) / 2, -7.0, 7.0, shell_m, R_OUT - R_IN)
    full.location = CUT_O + Vector((0, 0, CZ))
    # orange rim on the cut faces of the full tube (end-on view): a thin ring just in front of it
    rim_bm = bmesh.new()
    ro = [(R_OUT * math.cos(math.radians(a * 4)), R_OUT * math.sin(math.radians(a * 4))) for a in range(90)]
    ri = [(R_IN * math.cos(math.radians(a * 4)), R_IN * math.sin(math.radians(a * 4))) for a in range(90)]
    ring(rim_bm, ro, ri, "Y", -7.02, -7.0)
    rim = A.mesh_obj("CUT_RIM", col, rim_bm, cut_edge, smooth=True)
    rim.location = full.location
    parent_keep(rim, full)
    half_floor = math.sqrt(R_IN ** 2 - CZ ** 2)
    floor = [k.box("CUT_FLOOR", (0, 0, -0.03), (2 * half_floor, 14.0, 0.06), carpet, bevel=0),
             k.box("CUT_BEAMS", (0, 0, -0.14), (2 * half_floor, 14.0, 0.16), dark, bevel=0)]
    proto = seat_mesh(col, fabric, cover, plastic, metal)
    seats = []
    for y in [0.8 * n for n in range(-8, 9)]:
        for sx in (-1, 1):
            for x in SEAT_XS:
                s = proto.copy()
                link(s, col)
                s.location = CUT_O + Vector((sx * x, y, 0))
                seats.append(s)
    bpy.data.objects.remove(proto)
    # the air riser: from the packs under the floor, up the far wall to the ceiling outlets
    riser_pts = [CUT_O + Vector(p) for p in ((0.4, 0.0, -0.9), (1.2, 0.0, -0.6), (1.75, 0.0, 0.5),
                                              (1.45, 0.0, 1.85), (0.8, 0.0, 2.2))]
    riser = K.smooth_tube("CUT_RISER", col, riser_pts, 0.09, duct)
    outlet = k.box("CUT_OUTLET", (0.8, 0, 2.22), (0.2, 13.0, 0.04), duct, bevel=0)
    pack = k.box("CUT_PACK", (0.0, 0.0, -0.95), (1.2, 1.6, 0.45), metal, bevel=0.04)
    sky = sky_dome(col, CUT_O, 1200.0, horizon=(1.0, 0.70, 0.48), zenith=(0.18, 0.34, 0.68),
                   below=(0.85, 0.66, 0.52), strength=1.0, name="CUT")
    cm, cmap = cloud_mat("CUT_CLOUDS", color=(1.0, 0.88, 0.76), scale=0.005, cover=0.48, glow=0.35)
    clouds = k.plane("CUT_CLOUDS", (0, 0, -320), (5000, 5000), cm)
    sn = sun("CUT_SUN", lights, (0.6, 0.55, -0.55), 3.2, (1.0, 0.75, 0.55))
    key = A.area("CUT_KEY", lights, CUT_O + Vector((-6, -5, 5)), CUT_O + Vector((0.6, 0, 0.8)), 1400,
                 (1.0, 0.95, 0.9), 4.0)
    inner = A.area("CUT_INNER", lights, CUT_O + Vector((0.0, 0, 2.15)), CUT_O + Vector((0.3, 0, 0)), 320,
                   (1.0, 0.88, 0.72), 1.2, 12.0)
    for lo in (key, inner):
        lo.visible_camera = False
    return {"col": col, "half": half, "full": full, "rim": rim, "floor": floor, "seats": seats,
            "riser": [riser, outlet, pack], "lights": [sn, key, inner], "cloud_map": cmap,
            "extra": [sky, clouds], "riser_pts": riser_pts}


# ------------------------------------------------------------------ set: macro skin panels (9 - 13)
SQ_A, SQ_B = 0.25, 0.30          # half width / half height of the square window
RD_R = 0.31                      # round window radius
FLAP = (0.75, 0.85)              # the piece that rips open (top-right of the square window)


def boundary_sq(x):
    m = 0.025
    a, b = SQ_A + m, SQ_B + m
    ax = abs(x)
    if ax <= a:
        return b
    t = min(1.0, (ax - a) / 0.42)
    return b * (1 - t) ** 2


def boundary_rd(x):
    r = RD_R + 0.03
    ax = abs(x)
    if ax < r:
        return math.sqrt(r * r - ax * ax)
    return 0.0


def stream_pts(z0, bfun, band=1.25, xs=2.4, n=220, smooth=0.0):
    pts = []
    s = 1 if z0 >= 0 else -1
    for i in range(n + 1):
        x = -xs + 2 * xs * i / n
        if abs(z0) < band:
            hb = bfun(x)
            z = s * (hb + abs(z0) * (band - hb) / band)
        else:
            z = z0
        pts.append((x, z))
    if smooth:
        for _ in range(int(smooth)):
            pts = [pts[0]] + [(pts[i][0], (pts[i - 1][1] + 2 * pts[i][1] + pts[i + 1][1]) / 4)
                              for i in range(1, len(pts) - 1)] + [pts[-1]]
    return pts


def build_panels():
    col = new_col("PANELS")
    lights = P.get_collection("PAN_LIGHTS", P.get_collection("LIGHTS"))
    alu = brushed("PAN_ALU", (0.50, 0.52, 0.55), rough=0.32, aniso=0.4)
    alu2 = brushed("PAN_ALU2", (0.60, 0.62, 0.65), rough=0.26, aniso=0.4)
    rivet_m = principled("PAN_RIVET", (0.70, 0.71, 0.73), rough=0.25, metal=1.0)
    glass = glass_mat("PAN_GLASS", tint=(0.75, 0.82, 0.9), rough=0.05)
    cabin = emit_mat("PAN_CABIN", (1.0, 0.78, 0.55), 0.8)
    crack_m = principled("PAN_CRACK", (0.01, 0.005, 0.0), rough=0.9, emit=0.001, emit_color=(1.0, 0.22, 0.02))
    T = 0.025

    out = {"col": col}
    # ---- square window panel
    k = E.Kit(col, PAN_O, 0.0)
    a, b = SQ_A, SQ_B
    S = 2.4
    fx, fz = FLAP
    sq = []
    blocks = {"L": ((-S, -a), (-S, S)), "R_LOW": ((a, S), (-S, b)), "MID_T": ((-a, a), (b, S)),
              "MID_B": ((-a, a), (-S, -b)), "TR_TOP": ((a, S), (b + fz, S)), "TR_RIGHT": ((a + fx, S), (b, b + fz)),
              "FLAP": ((a, a + fx), (b, b + fz))}
    for nm, ((x0, x1), (z0, z1)) in blocks.items():
        ob = k.box(f"PAN_{nm}", ((x0 + x1) / 2, T / 2, (z0 + z1) / 2), (x1 - x0, T, z1 - z0), alu, bevel=0)
        blocks[nm] = ob
        sq.append(ob)
    # doubler frame around the opening (the top-right corner piece belongs to the flap)
    w = 0.09
    fr = [k.box("PAN_FR_T", (-w / 2, -0.006, b + w / 2), (2 * a + w, 0.012, w), alu2, bevel=0.002),
          k.box("PAN_FR_B", (0, -0.006, -b - w / 2), (2 * a + 2 * w, 0.012, w), alu2, bevel=0.002),
          k.box("PAN_FR_L", (-a - w / 2, -0.006, 0), (w, 0.012, 2 * b), alu2, bevel=0.002),
          k.box("PAN_FR_R", (a + w / 2, -0.006, 0), (w, 0.012, 2 * b), alu2, bevel=0.002)]
    fr_corner = k.box("PAN_FR_TR", (a + w / 2, -0.006, b + w / 2), (w, 0.012, w), alu2, bevel=0.002)
    sq += fr + [fr_corner]
    gl = k.box("PAN_GLASS", (0, 0.012, 0), (2 * a, 0.01, 2 * b), glass, bevel=0)
    back = k.plane("PAN_CABIN", (0, 0.9, 0), (6, 6), cabin, rot=(math.radians(90), 0, 0))
    sq += [gl, back]
    # rivets: rows around the frame and along a few panel seams
    rv_bm, rv_flap_bm = bmesh.new(), bmesh.new()

    def rivet(bm_, x, z):
        bmesh.ops.create_icosphere(bm_, subdivisions=1, radius=1.0,
                                   matrix=Matrix.Translation((x, -0.012, z)) @ Matrix.Diagonal((0.009, 0.004, 0.009, 1)))

    def in_flap(x, z):
        return a - 0.001 <= x <= a + fx and b - 0.001 <= z <= b + fz

    pts = []
    d = w / 2
    n_x, n_z = int((2 * a + 2 * w) / 0.055), int((2 * b + 2 * w) / 0.055)
    for i in range(n_x + 1):
        x = -a - d + (2 * a + 2 * d) * i / n_x
        pts += [(x, b + d), (x, -b - d)]
    for i in range(1, n_z):
        z = -b - d + (2 * b + 2 * d) * i / n_z
        pts += [(a + d, z), (-a - d, z)]
    for zz in (-1.05, 1.15):
        for i in range(60):
            pts.append((-2.3 + 4.6 * i / 59, zz))
    for xx in (-1.0, 1.25):
        for i in range(60):
            pts.append((xx, -2.3 + 4.6 * i / 59))
    for x, z in pts:
        rivet(rv_flap_bm if in_flap(x, z) else rv_bm, x, z)
    rv = A.mesh_obj("PAN_RIVETS", col, rv_bm, rivet_m, smooth=True)
    rvf = A.mesh_obj("PAN_RIVETS_FLAP", col, rv_flap_bm, rivet_m, smooth=True)
    for ob in (rv, rvf):
        ob.location = PAN_O
    sq += [rv, rvf]
    # the flap hinges on its right edge
    hinge = empty("PAN_HINGE", PAN_O + Vector((a + fx, 0, b + fz / 2)), col, 0.05)
    for ob in (blocks["FLAP"], fr_corner, rvf):
        parent_keep(ob, hinge)
    # stress lines
    corners = [tuple(PAN_O + Vector((sx * a, -0.015, sz * b))) for sx in (-1, 1) for sz in (-1, 1)]
    st_sq = stress_mat("STRESS_SQ", corners)
    lines_sq = []
    z0s = [s * (0.05 + 0.085 * i) for i in range(20) for s in (1, -1)]
    for j, z0 in enumerate(z0s):
        p = stream_pts(z0, boundary_sq, smooth=2)
        ob = K.tube(f"PAN_LINE_{j}", col, [PAN_O + Vector((x, -0.018, z)) for x, z in p], 0.0045, st_sq, res=2)
        lines_sq.append(ob)
    # the crack: up the flap's left edge, then along its top (keyed bevel end = growth)
    cr_pts = [(a, b)]
    zz = b
    while zz < b + fz - 0.05:
        zz += 0.07
        cr_pts.append((a + 0.012 + RNG.uniform(-0.012, 0.014), zz))
    xx = a
    while xx < a + fx - 0.08:
        xx += 0.08
        cr_pts.append((xx, b + fz + RNG.uniform(-0.012, 0.012)))
    crack = K.tube("PAN_CRACK", col, [PAN_O + Vector((x, -0.02, z)) for x, z in cr_pts], 0.008, crack_m, res=1)
    crack.data.bevel_factor_mapping_end = "SPLINE"
    glow_m = radial_glow("PAN_HOTSPOT", (1.0, 0.35, 0.08), (1.0, 0.05, 0.0), 0.0)
    hot = []
    for sx in (-1, 1):
        for sz in (-1, 1):
            g = k.sphere(f"PAN_HOT_{sx}{sz}", (sx * a, -0.03, sz * b), 1.0, glow_m, scale=(1, 0.2, 1), subdiv=3)
            g.scale = (0.0, 0.0, 0.0)
            hot.append(g)
    out.update(square=sq, lines_sq=lines_sq, st_sq=st_sq, hinge=hinge, crack=crack, crack_m=crack_m,
               hot=hot, hot_m=glow_m, flap=blocks["FLAP"])

    # ---- round window panel
    k2 = E.Kit(col, RND_O, 0.0)
    plate = k2.box("RND_PLATE", (0, T / 2, 0), (2 * S, T, 2 * S), alu, bevel=0)
    cut = k2.cyl("RND_CUT", (0, 0, 0), RD_R, 0.4, alu, segs=96, rot=(math.radians(90), 0, 0))
    cut.modifiers.clear()
    bo = plate.modifiers.new("hole", "BOOLEAN")
    bo.operation, bo.solver, bo.object = "DIFFERENCE", "EXACT", cut
    apply_mods(plate)
    bpy.data.objects.remove(cut)
    c_out = [((RD_R + w) * math.cos(math.radians(i * 3.75)), (RD_R + w) * math.sin(math.radians(i * 3.75)))
             for i in range(96)]
    c_in = [(RD_R * math.cos(math.radians(i * 3.75)), RD_R * math.sin(math.radians(i * 3.75))) for i in range(96)]
    rbm = bmesh.new()
    ring(rbm, c_out, c_in, "Y", -0.012, 0.0)
    rframe = A.mesh_obj("RND_FRAME", col, rbm, alu2, smooth=False)
    rframe.location = RND_O
    rgl = k2.cyl("RND_GLASS", (0, 0.012, 0), RD_R, 0.01, glass, segs=96, rot=(math.radians(90), 0, 0))
    rback = k2.plane("RND_CABIN", (0, 0.9, 0), (6, 6), cabin, rot=(math.radians(90), 0, 0))
    rr_bm = bmesh.new()
    for i in range(44):
        aa = math.radians(i * 360 / 44)
        rivet(rr_bm, (RD_R + d) * math.cos(aa), (RD_R + d) * math.sin(aa))
    for zz in (-1.05, 1.15):
        for i in range(60):
            rivet(rr_bm, -2.3 + 4.6 * i / 59, zz)
    for xx in (-1.0, 1.25):
        for i in range(60):
            rivet(rr_bm, xx, -2.3 + 4.6 * i / 59)
    rrv = A.mesh_obj("RND_RIVETS", col, rr_bm, rivet_m, smooth=True)
    rrv.location = RND_O
    st_rd = stress_mat("STRESS_RD", [], color=(0.25, 0.95, 0.85))
    lines_rd = []
    for j, z0 in enumerate(z0s):
        p = stream_pts(z0, boundary_rd, smooth=3)
        lines_rd.append(K.tube(f"RND_LINE_{j}", col, [RND_O + Vector((x, -0.018, z)) for x, z in p], 0.0045,
                               st_rd, res=2))
    out.update(round=[plate, rframe, rgl, rback, rrv], lines_rd=lines_rd, st_rd=st_rd)

    sky = sky_dome(col, (PAN_O + RND_O) / 2, 150.0, horizon=(1.0, 0.72, 0.5), zenith=(0.2, 0.36, 0.7),
                   below=(0.5, 0.45, 0.42), strength=0.8, name="PAN")
    key = A.area("PAN_KEY", lights, PAN_O + Vector((-2.5, -3.0, 3.0)), PAN_O, 260, (1.0, 0.86, 0.7), 2.0)
    key2 = A.area("RND_KEY", lights, RND_O + Vector((-2.5, -3.0, 3.0)), RND_O, 260, (1.0, 0.86, 0.7), 2.0)
    for lo in (key, key2):
        lo.visible_camera = False
    out.update(lights=[key, key2], extra=[sky])
    return out


# ------------------------------------------------------------------ characters
def seat_character(name, chars, seat_xy, hip_z, rot_z=0.0):
    col = C.append_character(name, chars)
    objs = C.objects_of(col)
    C.tune_character(objs, name)
    arm = objs[name]
    R = A.Rig(arm)
    print(f"[windows] {name} signs", R.measure_all())
    arm.rotation_euler = (0, 0, rot_z)
    return col, objs, arm, R


SIT = dict(thigh=86, knee=88, spine=-6, arm_down=66, thigh_spread=6)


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
    if scene.world is None:
        scene.world = bpy.data.worlds.new("World")
    bg = scene.world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.6, 0.6, 0.62, 1)
    bg.inputs["Strength"].default_value = 0.05
    ordered = sorted(DATA["shots"], key=lambda s: s["start"])
    for s, m in zip(ordered, P.resolve_cameras(ordered)):
        MOVES[s["id"]] = m
    rigc = P.get_collection("RIG")
    fx = P.get_collection("FX")

    jet = build_jet()
    com = build_comet()
    cut = build_cutaway()
    pan = build_panels()

    # ------------------------------------------------ visibility per shot
    key_vis(objs_in(jet["col"]) + jet["lights"], ranges(1, 2, 3, 14), frame_end)
    key_vis(objs_in(com["col"]) + com["lights"], ranges(4, 5, 6), frame_end)
    key_vis([o for o in objs_in(cut["col"]) if o not in (cut["half"], cut["full"], cut["rim"])] + cut["lights"],
            ranges(7, 8), frame_end)
    key_vis([cut["half"]], ranges(7), frame_end)
    key_vis([cut["full"], cut["rim"]], ranges(8), frame_end)
    key_vis(pan["square"] + pan["lines_sq"] + pan["hot"] + [pan["lights"][0]], ranges(9, 10, 11, 12), frame_end)
    key_vis(pan["round"] + pan["lines_rd"] + [pan["lights"][1]], ranges(13), frame_end)
    key_vis(pan["extra"], ranges(9, 10, 11, 12, 13), frame_end)

    # ------------------------------------------------ clouds drift past (the planes fly toward -Y)
    end_f = frame_end
    for mp, speed in ((jet["cloud_map"], 70.0), (com["cloud_map"], 110.0), (cut["cloud_map"], 60.0)):
        sock = mp.inputs["Location"]
        sock.default_value = (0, 0, 0)
        sock.keyframe_insert("default_value", frame=1)
        sock.default_value = (0, -speed * end_f / FPS, 0)
        sock.keyframe_insert("default_value", frame=end_f)
    for m in ("JET_CLOUDS", "COM_CLOUDS", "CUT_CLOUDS"):
        A.set_interp(bpy.data.materials[m].node_tree, "LINEAR")

    # ------------------------------------------------ Nadia (window seat) and Tom (middle seat, asleep)
    chars = P.get_collection("CHARACTERS")
    ncol, nobjs, narm, RN = seat_character("nadia", chars, None, None)
    tcol, tobjs, tarm, RT = seat_character("tom", chars, None, None)

    def place_seated(arm, R, x, y, hip_z, **pose):
        A.pose_keys(R, 1, **pose)
        scene.frame_set(1)
        bpy.context.view_layer.update()
        hl, hr = R.world("upperleg01.L", tail=False), R.world("upperleg01.R", tail=False)
        hip = (hl + hr) / 2
        arm.location += Vector((x, y, hip_z)) - hip

    place_seated(narm, RN, CAB_O.x + 1.34, CAB_O.y + 0.07, 0.60, head_right=-38, **SIT)
    place_seated(tarm, RT, CAB_O.x + 0.88, CAB_O.y + 0.09, 0.60, head_down=26, head_right=14,
                 **dict(SIT, arm_down=70, spine=-10))
    key_vis([o for o in nobjs.values() if o.type == "MESH"] + [o for o in tobjs.values() if o.type == "MESH"],
            ranges(1, 2, 3, 14), frame_end)

    # Tom: eyes shut, slow breathing
    for s in ("L", "R"):
        key_bone_rot(tarm, f"orbicularis03.{s}", 1, (math.radians(-32), 0, 0))
        key_bone_rot(tarm, f"orbicularis04.{s}", 1, (math.radians(6), 0, 0))
    for i, sec in enumerate([0.0 + 1.9 * n for n in range(23)]):
        A.pose_keys(RT, F(sec), head_down=26 + (2 if i % 2 else 0), head_right=14,
                    **dict(SIT, arm_down=70, spine=-10 + (1.5 if i % 2 else 0)))

    # Nadia: looks out (1), traces the corner (2), turns back (3), rests by the window (14)
    def npose(sec, **kw):
        A.pose_keys(RN, F(sec), **dict(SIT, **kw))

    npose(0.0, head_right=-38, head_down=2)
    npose(1.4, head_right=-42, head_down=4, eyes_down=2)
    npose(2.61, head_right=-46, head_down=8, eyes_down=4)
    npose(4.68, head_right=-46, head_down=8, eyes_down=4)
    npose(5.3, head_right=-30, head_down=4)
    npose(6.1, head_right=-6, head_down=0)
    npose(7.46, head_right=-4, head_down=-2)
    npose(37.33, head_right=-40, head_down=6, eyes_down=2)
    npose(39.5, head_right=-44, head_down=9, eyes_down=4)
    npose(42.1, head_right=-46, head_down=10, eyes_down=5)
    blink(narm, F(0.9), close_frames=3, hold=1)
    blink(narm, F(6.4), close_frames=3, hold=1)
    blink(narm, F(38.6), close_frames=4, hold=4)
    blink(narm, F(41.0), close_frames=5, hold=6)

    # shot 2: the window one row ahead (its seats are hidden from camera); a glow traces its rounded corner
    wy = WIN_YS[10]
    cy, cz = wy + (WIN_W / 2 - WIN_R), WIN_Z + (WIN_H / 2 - WIN_R)
    x_glass = math.sqrt(R_IN ** 2 - (WIN_Z - CZ) ** 2) - 0.005
    t0, t1 = 3.0, 4.2
    # the glow trace along the corner
    trace_m = emit_mat("TRACE", (0.45, 0.9, 1.0), 6.0)
    tr_pts = [CAB_O + Vector((x_glass - 0.004, cy + (WIN_R - 0.004) * math.cos(math.radians(a)),
                              cz + (WIN_R - 0.004) * math.sin(math.radians(a)))) for a in range(110, -12, -4)]
    trace = K.tube("CORNER_TRACE", fx, tr_pts, 0.0035, trace_m, res=2)
    trace.data.bevel_factor_mapping_end = "SPLINE"
    trace.data.bevel_factor_end = 0.0
    trace.data.keyframe_insert("bevel_factor_end", frame=F(t0))
    trace.data.bevel_factor_end = 1.0
    trace.data.keyframe_insert("bevel_factor_end", frame=F(t1))
    key_vis([trace], ranges(2), frame_end)

    # ------------------------------------------------ 1954: square corners light up (5), tear apart (6)
    mark_m = emit_mat("MARK", (1.0, 0.12, 0.06), 9.0)
    wy5 = min((y for (sx, y) in com["wins"] if sx == -1), key=lambda y: abs(y - (-6.95)))
    RC = 1.5
    zc = 0.32
    xw = -(math.sqrt(RC ** 2 - zc ** 2) + 0.03)
    marks = []
    for i, (sy, sz) in enumerate(((-1, 1), (1, 1), (-1, -1), (1, -1))):
        cyw, czw = COM_O.y + wy5 + sy * 0.28, zc + sz * 0.31
        for j, (dy, dz, ly, lz) in enumerate(((-sy * 0.07, 0, 0.16, 0.022), (0, -sz * 0.07, 0.022, 0.16))):
            bmk = E.Kit(fx, Vector((COM_O.x, 0, COM_O.z)), 0.0).box(
                f"MARK_{i}_{j}", (xw, cyw + dy, czw + dz), (0.02, ly, lz), mark_m, bevel=0)
            marks.append(bmk)
        sec = 10.14 if i < 2 else 10.62
        for m in marks[-2:]:
            A.key_scale(m, F(sec) - 1, 0.0)
            A.key_scale(m, F(sec) + 4, 1.25)
            A.key_scale(m, F(sec) + 7, 1.0)
    key_vis(marks, ranges(5), frame_end)

    # breakup: front section pitches down and falls away, rear section pitches up
    t_b = 12.22
    froot = empty("COM_FRONT_ROOT", COM_O + Vector((0, -2.75, 0)), rigc, 0.3)
    rroot = empty("COM_REAR_ROOT", COM_O + Vector((0, -2.75, 0)), rigc, 0.3)
    for ob in com["front"]:
        parent_keep(ob, froot)
    for ob in com["rear"]:
        parent_keep(ob, rroot)
    for f in range(1, frame_end + 1):
        t = max(0.0, (f - 1) / FPS - t_b)
        if f in (1, F(t_b) - 1) or SR(6)[0] <= f <= SR(6)[1]:
            key_loc(froot, f, COM_O + Vector((0.15 * t, -2.75 - 3.0 * t, -1.6 * t * t)))
            key_rot(froot, f, (math.radians(min(48, 30 * t * t + 6 * t)), math.radians(-14 * t), math.radians(4 * t)))
            key_loc(rroot, f, COM_O + Vector((-0.1 * t, -2.75 + 2.0 * t, -0.7 * t * t)))
            key_rot(rroot, f, (math.radians(-max(0, 14 * t)), math.radians(9 * t), 0))
    debris_m = principled("DEBRIS", (0.75, 0.76, 0.78), rough=0.3, metal=1.0)
    vapor_m = principled("VAPOR", (1.0, 1.0, 1.0), rough=1.0, emit=0.6, emit_color=(1.0, 0.85, 0.7))
    bp = COM_O + Vector((0, -2.75, 0.9))
    deb = A.burst("COM_DEBRIS", fx, debris_m, bp, 70, 9.0, F(t_b), FPS, life=2.0, gravity=-5.0, size=0.12,
                  seed=6, spread=Vector((1, 0.6, 1)), bias=Vector((0, 0, 0.6)))
    vap = A.burst("COM_VAPOR", fx, vapor_m, bp, 90, 6.0, F(t_b), FPS, life=1.2, gravity=0.0, size=0.28, seed=8,
                  spread=Vector((1, 0.4, 1)))
    roof = E.Kit(fx, COM_O, 0.0).box("COM_ROOF_PIECE", (0, -2.75, RC), (1.4, 1.2, 0.05), com["white"], bevel=0.01)
    for f in range(SR(6)[0], SR(6)[1] + 1):
        t = max(0.0, (f - 1) / FPS - t_b)
        key_loc(roof, f, COM_O + Vector((0.6 * t, -2.75 + 4.5 * t, RC + 7.0 * t - 2.5 * t * t)))
        key_rot(roof, f, (7.0 * t, 3.0 * t, 1.5 * t))
    key_vis(deb + vap + [roof], ranges(6), frame_end)

    # ------------------------------------------------ cut-away: air pumped in (7), the ring swells (8)
    air_m = emit_mat("AIR", (0.35, 0.75, 1.0), 5.0)
    dots = []
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    dme = bpy.data.meshes.new("AIR_DOT")
    bm.to_mesh(dme)
    bm.free()
    dme.materials.append(air_m)
    rp = cut["riser_pts"]
    for i in range(190):
        ob = link(bpy.data.objects.new(f"AIR_{i}", dme), fx)
        y = RNG.uniform(-6.2, 6.2)
        t_in = RNG.uniform(15.4, 18.2)
        sc = RNG.uniform(0.018, 0.032)
        start = list(rp) + [CUT_O + Vector((0.8, y, 2.2))]
        dest = CUT_O + Vector((RNG.uniform(-1.5, 1.4), y + RNG.uniform(-0.4, 0.4), RNG.uniform(0.25, 2.0)))
        A.key_scale(ob, 1, 0.0)
        A.key_scale(ob, F(t_in) - 1, 0.0)
        A.key_scale(ob, F(t_in), sc)
        path = [(t_in + 0.1 * j, start[j]) for j in range(len(rp))] + [(t_in + 0.4 + abs(y) * 0.05, start[-1]),
                                                                       (t_in + 1.0 + abs(y) * 0.05 + RNG.uniform(0.2, 0.7), dest)]
        key_loc(ob, 1, start[0])
        for sec, p in path:
            key_loc(ob, F(sec), p)
        drift = dest + Vector((RNG.uniform(-0.15, 0.15), RNG.uniform(-0.15, 0.15), RNG.uniform(-0.1, 0.1)))
        key_loc(ob, SR(8)[1], drift)
        A.key_scale(ob, SR(8)[1], sc)
        dots.append(ob)
    key_vis(dots, ranges(7, 8), frame_end)
    full = cut["full"]
    for sec, s in ((18.46, 1.0), (19.2, 1.0), (19.9, 1.10), (20.25, 1.135), (20.5, 1.12), (21.16, 1.125)):
        full.scale = (s, 1.0, s)
        full.keyframe_insert("scale", frame=F(sec))
    arr_m = emit_mat("PUSH", (1.0, 0.32, 0.08), 7.0)
    arrows = []
    for i in range(12):
        a = math.radians(i * 30 + 15)
        if math.sin(a) < -0.55:      # none through the floor of the hold
            continue
        ar = A.arrow(f"PUSH_{i}", fx, arr_m, 0.75, 0.22)
        dirv = Vector((math.cos(a), 0, math.sin(a)))
        base = CUT_O + Vector((0, -7.05, CZ)) + dirv * 2.15
        ar.location = base
        ar.rotation_euler = (0, math.atan2(dirv.x, dirv.z), 0)
        A.key_scale(ar, F(19.0), 0.0)
        A.key_scale(ar, F(19.5), 1.0)
        key_loc(ar, F(19.5), base)
        key_loc(ar, F(20.3), base + dirv * 0.32)
        key_loc(ar, SR(8)[1], base + dirv * 0.32)
        arrows.append(ar)
    key_vis(arrows, ranges(8), frame_end)

    # ------------------------------------------------ the skin panel: flow (9), squeeze (10), crack (11), rip (12)
    st = pan["st_sq"]
    ph, ht, gn = node_val(st, "PHASE"), node_val(st, "HEAT"), node_val(st, "GAIN")
    A.key_socket(ph, SR(9)[0], 0.0)
    A.key_socket(ph, SR(12)[1], -1.6 * (SR(12)[1] - SR(9)[0]) / FPS * 6)
    for sec, h in ((21.16, 0.0), (24.3, 0.0), (25.2, 0.7), (26.0, 1.0), (27.5, 1.6), (28.27, 1.6)):
        A.key_socket(ht, F(sec), h)
    pulses = (28.46, 29.43, 30.24, 30.78)
    A.key_socket(ht, F(28.3), 1.2)
    for p in pulses:
        A.key_socket(ht, F(p) - 2, 1.0)
        A.key_socket(ht, F(p) + 2, 2.4)
        A.key_socket(ht, F(p) + 9, 1.2)
    A.key_socket(ht, F(32.6), 1.8)
    A.key_socket(ht, F(33.0), 2.8)
    A.key_socket(ht, F(33.3), 0.6)
    A.key_socket(gn, F(21.16), 0.0)
    A.key_socket(gn, F(21.9), 1.0)
    A.key_socket(gn, F(33.0), 1.0)
    A.key_socket(gn, F(33.4), 0.35)
    A.set_interp(st.node_tree, "LINEAR")
    gl = pan["hot_m"].node_tree.nodes["GLOW"].inputs["Strength"]
    for sec, g in ((21.16, 0.0), (24.5, 0.0), (25.5, 1.5), (27.5, 4.0), (28.27, 4.0), (31.71, 5.0), (33.0, 8.0),
                   (33.4, 1.0)):
        A.key_socket(gl, F(sec), g)
    for i, g in enumerate(pan["hot"]):
        big = i == 3      # (+x, +z): top right, where the crack starts
        A.key_scale(g, 1, 0.0)
        A.key_scale(g, F(24.3), 0.0)
        A.key_scale(g, F(24.6), 0.05)
        A.key_scale(g, F(27.5), 0.2 if big else 0.12)
        A.key_scale(g, F(32.9), 0.26 if big else 0.12)
        A.key_scale(g, F(33.3), 0.06)
    cr = pan["crack"].data
    cr.bevel_factor_end = 0.0
    cr.keyframe_insert("bevel_factor_end", frame=F(28.4))
    for p, v in zip(pulses, (0.18, 0.4, 0.62, 0.82)):
        cr.bevel_factor_end = cr.bevel_factor_end
        cr.keyframe_insert("bevel_factor_end", frame=F(p))
        cr.bevel_factor_end = v
        cr.keyframe_insert("bevel_factor_end", frame=F(p) + 3)
    cr.bevel_factor_end = 1.0
    cr.keyframe_insert("bevel_factor_end", frame=F(32.6))
    for f, e in ((F(28.4), 2.5), (F(31.0), 3.0), (F(32.9), 5.0), (F(33.05), 0.0)):
        key_emit(pan["crack_m"], f, e)
    t_r = 32.98
    hinge = pan["hinge"]
    for sec, a in ((31.71, 0), (t_r - 0.02, 0), (t_r + 0.12, 58), (t_r + 0.3, 92), (t_r + 0.45, 84), (t_r + 0.7, 90),
                   (34.31, 91)):
        key_rot(hinge, F(sec), (0, 0, math.radians(a)))
    key_vis([pan["crack"]], [(SR(9)[0], F(t_r) + 2)], frame_end)
    rip_deb = A.burst("RIP_DEBRIS", fx, principled("CHIP", (0.8, 0.8, 0.82), rough=0.3, metal=1.0),
                      PAN_O + Vector((SQ_A + 0.3, 0.02, SQ_B + 0.4)), 40, 4.0, F(t_r), FPS, life=1.0, gravity=-3.0,
                      size=0.02, seed=12, spread=Vector((1, 0.4, 1)), bias=Vector((0, -1.2, 0.2)))
    rip_air = A.burst("RIP_AIR", fx, principled("RIP_AIR", (1, 1, 1), rough=1.0, emit=1.2, emit_color=(0.9, 0.95, 1.0)),
                      PAN_O + Vector((SQ_A + 0.3, 0.1, SQ_B + 0.4)), 70, 5.0, F(t_r), FPS, life=0.9, gravity=0.0,
                      size=0.05, seed=13, spread=Vector((0.8, 0.3, 0.8)), bias=Vector((0, -1.6, 0)))
    key_vis(rip_deb + rip_air, ranges(12), frame_end)
    # round window: calm even flow
    sr_ = pan["st_rd"]
    A.key_socket(node_val(sr_, "PHASE"), SR(13)[0], 0.0)
    A.key_socket(node_val(sr_, "PHASE"), SR(13)[1], -1.6 * (SR(13)[1] - SR(13)[0]) / FPS * 6)
    A.key_socket(node_val(sr_, "GAIN"), SR(13)[0], 0.0)
    A.key_socket(node_val(sr_, "GAIN"), F(34.9), 1.0)
    A.set_interp(sr_.node_tree, "LINEAR")

    # ------------------------------------------------ cameras
    cam_at(1, CAB_O + Vector((0.78, -1.0, 1.30)), CAB_O + Vector((1.42, -0.02, 1.08)), 28, fstop=2.8)
    cam_at(2, CAB_O + Vector((1.22, -1.0, 1.29)), CAB_O + Vector((1.80, -0.63, 1.23)), 30, fstop=4.0)
    cam_at(3, CAB_O + Vector((1.0, -0.88, 1.22)), CAB_O + Vector((1.38, -0.02, 1.12)), 35, fstop=2.8)
    cam_at(4, COM_O + Vector((-26.0, -34.0, 5.0)), COM_O + Vector((0.0, -2.0, 0.0)), 35)
    cam_at(5, COM_O + Vector((-5.2, -10.0, 0.9)), COM_O + Vector((-1.5, -6.95, 0.32)), 40, fstop=4.0)
    cam_at(6, COM_O + Vector((-30.0, -24.0, 4.0)), COM_O + Vector((0.0, -3.0, -0.5)), 35)
    cam_at(7, CUT_O + Vector((-7.6, -6.2, 3.2)), CUT_O + Vector((0.4, 0.0, 0.85)), 30)
    cam_at(8, CUT_O + Vector((0.0, -16.0, 0.95)), CUT_O + Vector((0.0, -7.0, 0.8)), 35)
    cam_at(9, PAN_O + Vector((0.2, -3.2, 0.1)), PAN_O + Vector((0.0, 0.0, 0.0)), 35)
    cam_at(10, PAN_O + Vector((0.55, -2.0, 0.55)), PAN_O + Vector((0.2, 0.0, 0.22)), 35)
    cam_at(11, PAN_O + Vector((0.75, -1.3, 0.95)), PAN_O + Vector((SQ_A + 0.28, 0.0, SQ_B + 0.36)), 35, fstop=8.0)
    cam_at(12, PAN_O + Vector((1.1, -2.4, 0.5)), PAN_O + Vector((SQ_A + 0.35, -0.2, SQ_B + 0.3)), 30)
    cam_at(13, RND_O + Vector((0.2, -3.2, 0.1)), RND_O + Vector((0.0, 0.0, 0.0)), 35)
    cam_at(14, CAB_O + Vector((5.2, -1.6, 1.25)), CAB_O + Vector((1.5, 0.0, 1.1)), 50, fstop=4.0)

    # shot 14: a long, slowing pull-out from Nadia's window to the whole jet over the clouds
    c14 = bpy.data.objects["CAM_S14"]
    foc14 = bpy.data.objects["FOCUS_S14"]
    s14 = SR(14)
    p0, p1 = CAB_O + Vector((3.0, -0.8, 1.36)), CAB_O + Vector((30.0, -34.0, 7.5))
    q0, q1 = CAB_O + Vector((1.42, -0.05, 1.27)), CAB_O + Vector((0.0, 2.0, 0.6))
    for f in range(s14[0], s14[1] + 1):
        u = max(0.0, ((f - s14[0]) / FPS - 0.9) / ((s14[1] - s14[0]) / FPS - 0.9))
        e = u * u * (3 - 2 * u)
        side = math.sin(math.pi * e) * 4.0
        c14.location = p0.lerp(p1, e) + Vector((0, -side, side * 0.3))
        c14.keyframe_insert("location", frame=f)
        foc14.location = q0.lerp(q1, min(1.0, e * 1.15))
        foc14.keyframe_insert("location", frame=f)
        c14.data.lens = 50 - 18 * e
        c14.data.keyframe_insert("lens", frame=f)
    c14.data.dof.aperture_fstop = 8.0
    for sid in SHOTS:
        bpy.data.objects[f"CAM_S{sid:02d}"].data.clip_end = 8000.0
    C_ = lambda sid: bpy.data.objects[f"CAM_S{sid:02d}"]  # noqa: E731
    A.add_shake(C_(1), SR(1)[0], SR(1)[1], 0.002, 3, seed=1)
    A.add_shake(C_(3), SR(3)[0], SR(3)[1], 0.002, 3, seed=3)
    A.add_shake(C_(6), F(12.2), SR(6)[1], 0.25, 9, decay=1.5, seed=6)
    A.add_shake(C_(12), F(32.98), SR(12)[1], 0.03, 12, decay=3.0, seed=12)

    scene.camera = bpy.data.objects["CAM_S01"]
    os.makedirs(P.SCENES_DIR, exist_ok=True)
    out = os.path.join(P.SCENES_DIR, f"{PROJECT}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"[windows] saved {out} ({frame_end} frames)")


main()
