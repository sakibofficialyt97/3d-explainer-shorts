"""
"Why Woodpeckers Don't Get Headaches 🤔" (original script and design).

    blender --background --python blender/projects/woodpecker_headaches.py

Cast and places chosen for this story:
  * Lucas (mid 20s), a hiker in an autumn forest in the morning, watches a woodpecker drum on a big oak (1),
    tries knocking his own forehead on the trunk and staggers back dazed (2), and at the end sits on a fallen
    log rubbing his forehead while the bird keeps drumming (9, slow pull-out, soft ending)
  * close-up of the woodpecker drumming, chips flying (3)
  * cut-away of the woodpecker's head: the wrong idea of a soft cushion (4), the stiff skull like a hammer (5),
    the small brain (6) packed so tightly it barely moves while shock rings pass (7)
  * cut-away of a human head: the bigger brain floats in fluid and slams into the skull on impact (8)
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
from scene_kit import blink, empty, key_loc, key_rot, key_vis, link, principled  # noqa: E402

PROJECT = "woodpecker-headaches"
DATA = json.load(open(os.path.join(P.PROJECTS_DIR, PROJECT, "shots.json"), encoding="utf-8"))
FPS = DATA["fps"]
SHOTS = {s["id"]: s for s in DATA["shots"]}
SR = lambda sid: P.shot_frames(SHOTS[sid], FPS)  # noqa: E731
F = lambda sec: round(sec * FPS) + 1  # noqa: E731
RNG = random.Random(77)
MOVES = {}

FOR_O = Vector((0.0, 0.0, 0.0))        # autumn forest, ground z 0, the big oak at (0, -0.75)
BX_O = Vector((2000.0, 0.0, 0.0))      # woodpecker head cut-away (cut face x 0, beak toward -Y)
HX_O = Vector((2100.0, 0.0, 0.0))      # human head cut-away
TREE = Vector((0.0, -0.75, 0.0))
TREE_R = 0.42


def ranges(*sids):
    return [SR(s) for s in sids]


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


def smooth01(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


# ------------------------------------------------------------------ materials
def find_input(node, names):
    for n in names:
        if n in node.inputs:
            return node.inputs[n]
    raise KeyError(names)


def math_node(nt, op, a=None, b=None):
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


def emit_mat(name, color, strength):
    return principled(name, color, rough=0.5, emit=strength, emit_color=color)


def key_emit(mat, frame, strength):
    A.key_socket(find_input(mat.node_tree.nodes["Principled BSDF"], ["Emission Strength"]), frame, strength)


def sky_mat(name, horizon, zenith, below, strength=1.0):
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
    e = el.new(0.60)
    e.color = (*[h * 0.6 + z * 0.4 for h, z in zip(horizon, zenith)], 1)
    zn = math_node(nt, "ADD", math_node(nt, "MULTIPLY", sep.outputs["Z"], 0.5), 0.5)
    nt.links.new(zn, ramp.inputs["Fac"])
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = strength
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def sky_dome(col, origin, radius, horizon, zenith, below, strength=1.0, name="SKY"):
    k = E.Kit(col, origin, 0.0)
    return k.sphere(f"{name}_DOME", (0, 0, 0), radius, sky_mat(f"{name}_SKY", horizon, zenith, below, strength),
                    subdiv=4)


def soft_glow(name, color, strength):
    """Soft round sprite: emission fading to transparent at the rim. Nodes 'GLOW' (emission) and
    'FADE' (overall opacity 0..1) are keyable. Build the mesh with radius 1 and scale the object."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for x in list(nt.nodes):
        if x.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(x)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    gr = nt.nodes.new("ShaderNodeTexGradient")
    gr.gradient_type = "SPHERICAL"
    nt.links.new(tc.outputs["Object"], gr.inputs["Vector"])
    em = nt.nodes.new("ShaderNodeEmission")
    em.name = "GLOW"
    em.inputs["Color"].default_value = (*color, 1)
    em.inputs["Strength"].default_value = strength
    fade = nt.nodes.new("ShaderNodeValue")
    fade.name = "FADE"
    fade.outputs[0].default_value = 1.0
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    fac = math_node(nt, "MULTIPLY", math_node(nt, "POWER", gr.outputs["Fac"], 1.4), fade.outputs[0])
    nt.links.new(fac, mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def snow_mat(name, color=(0.90, 0.93, 0.98)):
    m = principled(name, color, rough=0.55, sss=0.15)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 6.0
    nz.inputs["Detail"].default_value = 8.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    nt.links.new(nz.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], find_input(b, ["Normal"]))
    return m


def snow_capped(name, base, snow=(0.88, 0.91, 0.97), up=0.55):
    """Base colour on the sides, snow on faces that point up (world normal z > up)."""
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Roughness"], 0.7)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sep.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 3.0
    edge = math_node(nt, "ADD", sep.outputs["Z"], math_node(nt, "MULTIPLY", nz.outputs["Fac"], 0.3))
    fac = math_node(nt, "GREATER_THAN", edge, up + 0.15)
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(fac, mix.inputs["Factor"])
    mix.inputs[6].default_value = (*base, 1)
    mix.inputs[7].default_value = (*snow, 1)
    nt.links.new(mix.outputs[2], find_input(b, ["Base Color"]))
    return m


def window_grid(name, lit=(1.0, 0.72, 0.42), wall=(0.42, 0.40, 0.40), cell=(1.4, 1.5), density=0.45):
    """Facade with a grid of windows, some lit (object coords, x/z)."""
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Roughness"], 0.8)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / cell[0], 1 / cell[0], 1 / cell[1])
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(mp.outputs["Vector"], sep.inputs["Vector"])
    fx = math_node(nt, "FRACT", math_node(nt, "ADD", sep.outputs["X"], sep.outputs["Y"]))
    fz = math_node(nt, "FRACT", sep.outputs["Z"])
    inx = math_node(nt, "MULTIPLY", math_node(nt, "GREATER_THAN", fx, 0.25), math_node(nt, "LESS_THAN", fx, 0.75))
    inz = math_node(nt, "MULTIPLY", math_node(nt, "GREATER_THAN", fz, 0.25), math_node(nt, "LESS_THAN", fz, 0.8))
    win = math_node(nt, "MULTIPLY", inx, inz)
    cellid = nt.nodes.new("ShaderNodeTexWhiteNoise")
    cellid.noise_dimensions = "3D"
    fl = nt.nodes.new("ShaderNodeVectorMath")
    fl.operation = "FLOOR"
    nt.links.new(mp.outputs["Vector"], fl.inputs[0])
    nt.links.new(fl.outputs[0], cellid.inputs["Vector"])
    lit_on = math_node(nt, "LESS_THAN", cellid.outputs["Value"], density)
    glow = math_node(nt, "MULTIPLY", win, lit_on)
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(win, mix.inputs["Factor"])
    mix.inputs[6].default_value = (*wall, 1)
    mix.inputs[7].default_value = (0.05, 0.06, 0.08, 1)
    nt.links.new(mix.outputs[2], find_input(b, ["Base Color"]))
    P.set_input(b, ["Emission Color"], (*lit, 1))
    nt.links.new(math_node(nt, "MULTIPLY", glow, 2.5), find_input(b, ["Emission Strength"]))
    return m


def skin_surface_mat(name, color=(0.86, 0.66, 0.54)):
    m = principled(name, color, rough=0.45, sss=0.25)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "DISTANCE_TO_EDGE"
    vor.inputs["Scale"].default_value = 0.9
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 9.0
    nz.inputs["Detail"].default_value = 6.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    lines = math_node(nt, "MINIMUM", math_node(nt, "MULTIPLY", vor.outputs["Distance"], 12.0), 1.0)
    h = math_node(nt, "ADD", math_node(nt, "MULTIPLY", lines, 0.6), math_node(nt, "MULTIPLY", nz.outputs["Fac"], 0.4))
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.07
    bump.inputs["Distance"].default_value = 0.02
    nt.links.new(h, bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], find_input(b, ["Normal"]))
    return m


def tissue_mat(name, epi=(0.90, 0.70, 0.58), dermis=(0.90, 0.50, 0.50), fat=(0.98, 0.84, 0.50),
               z_epi=-0.15, z_fat=-2.6, z_min=-6.0, z_max=1.0):
    """Layers by object-space height: epidermis / dermis (fibres) / fat (cells)."""
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Roughness"], 0.55)
    P.set_input(b, ["Subsurface Weight", "Subsurface"], 0.08)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
    zmap = lambda z: (z - z_min) / (z_max - z_min)  # noqa: E731
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.0, (*fat, 1)
    el[1].position, el[1].color = zmap(z_fat), (*dermis, 1)
    e = el.new(zmap(z_epi))
    e.color = (*epi, 1)
    e = el.new(zmap(z_epi) - 0.006)
    e.color = (*[c * 0.7 for c in epi], 1)
    zn = math_node(nt, "DIVIDE", math_node(nt, "SUBTRACT", sep.outputs["Z"], z_min), z_max - z_min)
    nt.links.new(zn, ramp.inputs["Fac"])
    # texture: fibres in the dermis, cells in the fat
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "DISTANCE_TO_EDGE"
    vor.inputs["Scale"].default_value = 2.4
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    cells = math_node(nt, "GREATER_THAN", vor.outputs["Distance"], 0.05)
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.inputs["Scale"].default_value = 3.0
    wave.inputs["Distortion"].default_value = 6.0
    nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])
    in_fat = math_node(nt, "LESS_THAN", sep.outputs["Z"], z_fat)
    in_derm = math_node(nt, "MULTIPLY", math_node(nt, "GREATER_THAN", sep.outputs["Z"], z_fat),
                        math_node(nt, "LESS_THAN", sep.outputs["Z"], z_epi))
    shade = math_node(nt, "SUBTRACT", 1.0, math_node(nt, "ADD",
                      math_node(nt, "MULTIPLY", in_fat, math_node(nt, "MULTIPLY", math_node(nt, "SUBTRACT", 1.0, cells), 0.35)),
                      math_node(nt, "MULTIPLY", in_derm, math_node(nt, "MULTIPLY", wave.outputs["Fac"], 0.18))))
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    nt.links.new(ramp.outputs["Color"], mul.inputs[6])
    cmb = nt.nodes.new("ShaderNodeCombineXYZ")
    for i in range(3):
        nt.links.new(shade, cmb.inputs[i])
    nt.links.new(cmb.outputs[0], mul.inputs[7])
    nt.links.new(mul.outputs[2], find_input(b, ["Base Color"]))
    return m


def banded_mat(name, stops, rough=0.35):
    """Colour along the strand: UV.x 0 (root) -> 1 (tip); stops = [(pos, rgb), ...]."""
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Roughness"], rough)
    uv = nt.nodes.new("ShaderNodeUVMap")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = stops[0][0], (*stops[0][1], 1)
    el[1].position, el[1].color = stops[-1][0], (*stops[-1][1], 1)
    for pos, c in stops[1:-1]:
        e = el.new(pos)
        e.color = (*c, 1)
    nt.links.new(sep.outputs["X"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], find_input(b, ["Base Color"]))
    return m


# ------------------------------------------------------------------ geometry helpers
def strands(name, col, items, mat, sides=5, segs=4):
    """Tapered strands (hairs, quills) as one mesh. items = [(root, dir_rest, dir_up, length, radius,
    lift)], lift = per-strand (group_name, dz) or None. Basis = rest; shape key 'UP' = raised direction,
    shape keys 'LIFT_<group>' move a strand up by dz. UV.x runs root -> tip."""
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new("UVMap")
    per = []
    for root, d0, d1, length, radius, lift in items:
        vs = []
        for j in range(segs + 1):
            u = j / segs
            r = radius * (1 - u) + radius * 0.08 * u
            for i in range(sides):
                vs.append(bm.verts.new(root))
        tip = bm.verts.new(root)
        vs.append(tip)
        rings = [vs[j * sides:(j + 1) * sides] for j in range(segs + 1)]
        for j in range(segs):
            for i in range(sides):
                i2 = (i + 1) % sides
                f = bm.faces.new((rings[j][i], rings[j][i2], rings[j + 1][i2], rings[j + 1][i]))
                for lp, uu in zip(f.loops, (j / segs, j / segs, (j + 1) / segs, (j + 1) / segs)):
                    lp[uvl].uv = (uu, 0.5)
        for i in range(sides):
            f = bm.faces.new((rings[segs][i], rings[segs][(i + 1) % sides], tip))
            for lp in f.loops:
                lp[uvl].uv = (1.0, 0.5)
        per.append((vs, root, d0, d1, length, radius, lift))

    def place(vs, root, d, length, radius, sides_, segs_):
        d = Vector(d).normalized()
        side = d.cross(Vector((0, 0, 1)))
        if side.length < 1e-4:
            side = d.cross(Vector((1, 0, 0)))
        side.normalize()
        up = side.cross(d).normalized()
        out = []
        for j in range(segs_ + 1):
            u = j / segs_
            r = radius * (1 - u) + radius * 0.08 * u
            c = Vector(root) + d * (length * u)
            for i in range(sides_):
                a = math.tau * i / sides_
                out.append(c + (side * math.cos(a) + up * math.sin(a)) * r)
        out.append(Vector(root) + d * (length * 1.08))
        return out

    for vs, root, d0, d1, length, radius, lift in per:
        for v, co in zip(vs, place(vs, root, d0, length, radius, sides, segs)):
            v.co = co
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    ob = link(bpy.data.objects.new(name, me), col)
    ob.shape_key_add(name="Basis")
    up_key = ob.shape_key_add(name="UP", from_mix=False)
    idx = 0
    groups = {}
    for vs, root, d0, d1, length, radius, lift in per:
        n = len(vs)
        for k, co in enumerate(place(vs, root, d1, length, radius, sides, segs)):
            up_key.data[idx + k].co = co
        if lift:
            groups.setdefault(lift[0], []).append((idx, n, lift[1]))
        idx += n
    for g, lst in groups.items():
        key = ob.shape_key_add(name=f"LIFT_{g}", from_mix=False)
        for i0, n, dz in lst:
            for k in range(n):
                key.data[i0 + k].co = me.vertices[i0 + k].co + Vector((0, 0, dz))
    for p in me.polygons:
        p.use_smooth = True
    return ob


def key_shape(ob, name, frame, v):
    kb = ob.data.shape_keys.key_blocks[name]
    kb.slider_max = 2.0
    kb.value = v
    kb.keyframe_insert("value", frame=frame)


def bump_field(points, x, y):
    """Sum of gaussian bumps: points = [(px, py, radius, height)]."""
    z = 0.0
    for px, py, r, h in points:
        d2 = (x - px) ** 2 + (y - py) ** 2
        if d2 < 9 * r * r:
            z += h * math.exp(-d2 / (r * r))
    return z


def skin_block(name, col, x0, x1, y0, y1, z_bot, nx, ny, mat, bump_groups):
    """Solid block with a gridded top: front face (y = y0) is the cut face. bump_groups = {name: [(px, py,
    radius, height)]} become shape keys on the top surface."""
    bm = bmesh.new()
    top = [[bm.verts.new((x0 + (x1 - x0) * i / nx, y0 + (y1 - y0) * j / ny, 0.0)) for i in range(nx + 1)]
           for j in range(ny + 1)]
    for j in range(ny):
        for i in range(nx):
            bm.faces.new((top[j][i], top[j][i + 1], top[j + 1][i + 1], top[j + 1][i]))

    def wall(edge):
        bot = [bm.verts.new((v.co.x, v.co.y, z_bot)) for v in edge]
        for i in range(len(edge) - 1):
            bm.faces.new((edge[i + 1], edge[i], bot[i], bot[i + 1]))
        return bot

    b_front = wall(top[0])
    b_right = wall([top[j][nx] for j in range(ny + 1)])
    b_back = wall(top[ny][::-1])
    b_left = wall([top[j][0] for j in range(ny + 1)][::-1])
    bm.faces.new((b_front[0], b_front[-1], b_back[0], b_back[-1])[::-1] if False else
                 (b_front[-1], b_front[0], b_back[-1], b_back[0]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    ob = link(bpy.data.objects.new(name, me), col)
    ob.shape_key_add(name="Basis")
    ntop = (nx + 1) * (ny + 1)
    for g, pts in bump_groups.items():
        key = ob.shape_key_add(name=f"BUMP_{g}", from_mix=False)
        cell = max(p[2] for p in pts) * 3.0
        grid = {}
        for p in pts:
            grid.setdefault((int(math.floor(p[0] / cell)), int(math.floor(p[1] / cell))), []).append(p)
        for vi in range(ntop):
            co = me.vertices[vi].co
            cx, cy = int(math.floor(co.x / cell)), int(math.floor(co.y / cell))
            near = [p for dx in (-1, 0, 1) for dy in (-1, 0, 1) for p in grid.get((cx + dx, cy + dy), ())]
            key.data[vi].co = (co.x, co.y, bump_field(near, co.x, co.y))
    for p in me.polygons:
        p.use_smooth = True
    return ob


def capsule_unit(name, col, radius, mat):
    """Capsule along +Z from 0 to 1 (scale Z = length)."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=16, radius1=radius, radius2=radius, depth=1.0,
                          matrix=Matrix.Translation((0, 0, 0.5)))
    for z in (0.0, 1.0):
        bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=8, radius=radius,
                                  matrix=Matrix.Translation((0, 0, z)) @ Matrix.Diagonal((1, 1, 0.5 / radius * radius * 2, 1)))
    ob = A.mesh_obj(name, col, bm, mat, smooth=True)
    return ob


def stretch_between(ob, frame, a, b, thick=1.0, base_len=1.0):
    d = b - a
    ob.location = a
    ob.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    ob.scale = (thick, thick, d.length / base_len)
    ob.keyframe_insert("location", frame=frame)
    ob.keyframe_insert("rotation_euler", frame=frame)
    ob.keyframe_insert("scale", frame=frame)


def snowfall(name, col, center, size, count, mat, seed=5, flake=0.012):
    rnd = random.Random(seed)
    bm = bmesh.new()
    for _ in range(count):
        p = Vector((rnd.uniform(-size[0] / 2, size[0] / 2), rnd.uniform(-size[1] / 2, size[1] / 2),
                    rnd.uniform(0, size[2])))
        s = flake * rnd.uniform(0.6, 1.5)
        bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0,
                                   matrix=Matrix.Translation(p) @ Matrix.Diagonal((s, s, s, 1)))
    ob = A.mesh_obj(name, col, bm, mat, smooth=True)
    ob.location = center
    return ob



# ------------------------------------------------------------------ extra materials
def ramp_mat(name, stops, scale=2.0, detail=4.0, bump=0.3, bump_scale=20.0, rough=0.6, sss=0.0, mapping=None):
    """Colour from a noise texture through a colour ramp (object coords), with a voronoi bump."""
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Roughness"], rough)
    if sss:
        P.set_input(b, ["Subsurface Weight", "Subsurface"], sss)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    vec = tc.outputs["Object"]
    if mapping:
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = mapping
        nt.links.new(vec, mp.inputs["Vector"])
        vec = mp.outputs["Vector"]
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = detail
    nt.links.new(vec, nz.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = stops[0][0], (*stops[0][1], 1)
    el[1].position, el[1].color = stops[-1][0], (*stops[-1][1], 1)
    for pos, c in stops[1:-1]:
        e = el.new(pos)
        e.color = (*c, 1)
    nt.links.new(nz.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], find_input(b, ["Base Color"]))
    if bump:
        bz = nt.nodes.new("ShaderNodeTexVoronoi")
        bz.feature = "DISTANCE_TO_EDGE"
        bz.inputs["Scale"].default_value = bump_scale
        nt.links.new(vec, bz.inputs["Vector"])
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        nt.links.new(bz.outputs["Distance"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], find_input(b, ["Normal"]))
    return m


def bark_mat(name):
    return ramp_mat(name, [(0.25, (0.07, 0.055, 0.045)), (0.55, (0.20, 0.17, 0.14)), (0.8, (0.33, 0.30, 0.26))],
                    scale=3.0, detail=8.0, bump=0.9, bump_scale=6.0, rough=0.85, mapping=(5.0, 5.0, 0.7))


def litter_mat(name):
    return ramp_mat(name, [(0.30, (0.20, 0.09, 0.03)), (0.45, (0.55, 0.20, 0.04)), (0.58, (0.78, 0.45, 0.08)),
                           (0.70, (0.45, 0.12, 0.05)), (0.85, (0.28, 0.20, 0.08))],
                    scale=9.0, detail=6.0, bump=0.45, bump_scale=14.0, rough=0.75)


def foliage_mat(name):
    return ramp_mat(name, [(0.30, (0.55, 0.12, 0.03)), (0.45, (0.85, 0.36, 0.04)), (0.60, (0.90, 0.62, 0.10)),
                           (0.75, (0.60, 0.20, 0.04)), (0.88, (0.30, 0.34, 0.08))],
                    scale=1.6, detail=5.0, bump=0.6, bump_scale=9.0, rough=0.6, sss=0.08)


def barred_mat(name, dark=(0.015, 0.015, 0.02), light=(0.88, 0.86, 0.82), scale=24.0):
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Roughness"], 0.45)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    wv = nt.nodes.new("ShaderNodeTexWave")
    wv.wave_type = "BANDS"
    wv.bands_direction = "Z"
    wv.inputs["Scale"].default_value = scale
    nt.links.new(tc.outputs["Object"], wv.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.0, (*dark, 1)
    el[1].position, el[1].color = 0.9, (*light, 1)
    nt.links.new(wv.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], find_input(b, ["Base Color"]))
    return m


def brain_mat(name, color=(0.90, 0.58, 0.58), gyri=True):
    m = principled(name, color, rough=0.45, sss=0.2, emit=0.001, emit_color=(1.0, 0.75, 0.55))
    if gyri:
        nt = m.node_tree
        b = nt.nodes["Principled BSDF"]
        tc = nt.nodes.new("ShaderNodeTexCoord")
        wv = nt.nodes.new("ShaderNodeTexWave")
        wv.inputs["Scale"].default_value = 2.2
        wv.inputs["Distortion"].default_value = 14.0
        wv.inputs["Detail"].default_value = 3.0
        nt.links.new(tc.outputs["Object"], wv.inputs["Vector"])
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = 0.8
        nt.links.new(wv.outputs["Fac"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], find_input(b, ["Normal"]))
    return m


def fade_emit_mat(name, color, strength, alpha=1.0):
    """Emission mixed with transparency; the Value node 'FADE' (0..1) is keyable."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for x in list(nt.nodes):
        if x.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(x)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*color, 1)
    em.inputs["Strength"].default_value = strength
    fade = nt.nodes.new("ShaderNodeValue")
    fade.name = "FADE"
    fade.outputs[0].default_value = alpha
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(fade.outputs[0], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def key_fade(mat, frame, v):
    A.key_socket(mat.node_tree.nodes["FADE"].outputs[0], frame, v)


# ------------------------------------------------------------------ cut-away geometry
def ell(center, scale, u=48, v=31):
    """Ellipsoid maker with its poles along X (no vertex lands exactly on the x = const cut)."""
    def mk(bm):
        mat = Matrix.Translation(center) @ Matrix.Diagonal((*scale, 1.0)) @ Matrix.Rotation(math.radians(90), 4, "Y")
        bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=1.0, matrix=mat)
    return mk


def cone(center, axis, r1, r2, depth, segs=40):
    """Cone/cylinder maker: r1 at the back, r2 at the front end along axis ('-Y', '+X' or '-Z')."""
    rot = {"-Y": Matrix.Rotation(math.radians(90), 4, "X"), "+X": Matrix.Rotation(math.radians(90), 4, "Y"),
           "-Z": Matrix.Rotation(math.radians(180), 4, "X")}[axis]

    def mk(bm):
        mat = Matrix.Translation(center) @ rot @ Matrix.Rotation(math.pi / segs, 4, "Z")
        bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r1, radius2=r2, depth=depth, matrix=mat)
    return mk


def boxm(lo, hi):
    def mk(bm):
        c = (Vector(lo) + Vector(hi)) / 2
        s = Vector(hi) - Vector(lo)
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(c) @ Matrix.Diagonal((*s, 1.0)))
    return mk


def sliced(name, col, maker, mat, cap_mat, cut=0.0):
    """Closed shape cut by the plane x = cut: the +X part is removed and the opening capped with cap_mat
    (the camera looks at the cut from +X)."""
    bm = bmesh.new()
    maker(bm)
    geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
    res = bmesh.ops.bisect_plane(bm, geom=geom, dist=1e-6, plane_co=(cut, 0, 0), plane_no=(1, 0, 0),
                                 clear_outer=True)
    edges = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
    caps = bmesh.ops.holes_fill(bm, edges=edges, sides=0)["faces"]
    for f in bm.faces:
        f.smooth = True
    for f in caps:
        f.material_index = 1
        f.smooth = False
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    me.materials.append(cap_mat)
    return link(bpy.data.objects.new(name, me), col)


def ring_obj(name, col, mat, R=1.0, r=0.03, seg=64, side=8):
    """Torus in the Y-Z plane (facing the +X camera)."""
    bm = bmesh.new()
    rings = []
    for i in range(seg):
        a = math.tau * i / seg
        radial = Vector((0, math.cos(a), math.sin(a)))
        rings.append([bm.verts.new(radial * (R + r * math.cos(math.tau * j / side)) +
                                   Vector((r * math.sin(math.tau * j / side), 0, 0))) for j in range(side)])
    for i in range(seg):
        for j in range(side):
            a, b = rings[i], rings[(i + 1) % seg]
            bm.faces.new((a[j], b[j], b[(j + 1) % side], a[(j + 1) % side]))
    return A.mesh_obj(name, col, bm, mat, smooth=True)


def child(ob, par):
    ob.parent = par
    return ob


# ------------------------------------------------------------------ set: autumn forest + woodpecker
BIRD_N = Vector((0.15, 1.0, 0.0)).normalized()   # direction from the oak's axis to the bird
BIRD_Z = 2.3


def trunk_r(z):
    return TREE_R * (1.0 - 0.3 * z / 12.0)


def build_forest():
    col = new_col("FOREST")
    lights = P.get_collection("FOR_LIGHTS", P.get_collection("LIGHTS"))
    k = E.Kit(col, FOR_O, 0.0)
    rnd = random.Random(31)
    bark = bark_mat("FOR_BARK")
    leaves = foliage_mat("FOR_FOLIAGE")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=160, y_segments=160, size=45.0)
    for v in bm.verts:
        x, y = v.co.x, v.co.y
        v.co.z = 0.08 * math.sin(x * 0.6) * math.cos(y * 0.45) + 0.03 * math.sin(x * 2.1 + y * 1.3)
        if (x * x + y * y) < 9:
            v.co.z *= 0.15
    ground = A.mesh_obj("FOR_GROUND", col, bm, litter_mat("FOR_LITTER"), smooth=True)
    ground.location = FOR_O
    # the big oak
    k.cyl("OAK_TRUNK", tuple(TREE + Vector((0, 0, 6.0))), TREE_R, 12.0, bark, radius2=TREE_R * 0.7, segs=48)
    for i in range(6):
        a = math.tau * i / 6 + 0.3
        d = Vector((math.cos(a), math.sin(a), 0))
        k.cyl(f"OAK_ROOT_{i}", tuple(TREE + d * (TREE_R + 0.12) + Vector((0, 0, 0.12))), 0.14, 0.5, bark,
              radius2=0.02, segs=12, rot=(math.radians(70) * -d.y, math.radians(70) * d.x, 0))
    for i, (a, z, L) in enumerate(((2.2, 6.0, 4.5), (4.3, 7.2, 4.0), (0.8, 8.4, 3.5))):
        d = Vector((math.cos(a), math.sin(a), 0.55)).normalized()
        c = TREE + Vector((0, 0, z)) + d * (L / 2)
        k.cyl(f"OAK_BRANCH_{i}", tuple(c), 0.16, L, bark, radius2=0.06, segs=16,
              rot=d.to_track_quat("Z", "Y").to_euler())
    for i in range(9):
        a = rnd.uniform(0, math.tau)
        c = TREE + Vector((math.cos(a) * rnd.uniform(1.5, 4.0), math.sin(a) * rnd.uniform(1.5, 4.0), rnd.uniform(6.0, 11)))
        k.sphere(f"OAK_CANOPY_{i}", tuple(c), rnd.uniform(2.0, 3.2), leaves, scale=(1, 1, 0.7), subdiv=3, wobble=0.25)
    # the forest around
    for i in range(80):
        a = rnd.uniform(0, math.tau)
        dist = rnd.uniform(3.5, 38)
        x, y = math.cos(a) * dist, math.sin(a) * dist
        r = rnd.uniform(0.15, 0.42)
        h = rnd.uniform(11, 16)
        k.cyl(f"FOR_TRUNK_{i}", (x, y, h / 2), r, h, bark, radius2=r * 0.6, segs=16)
        for j in range(rnd.randint(4, 7)):
            c = (x + rnd.uniform(-2.2, 2.2), y + rnd.uniform(-2.2, 2.2), h * rnd.uniform(0.38, 0.85))
            k.sphere(f"FOR_CANOPY_{i}_{j}", c, rnd.uniform(1.8, 3.4), leaves, scale=(1, 1, 0.7), subdiv=3, wobble=0.35)
    for i in range(40):
        a = rnd.uniform(0, math.tau)
        dist = rnd.uniform(2.5, 25)
        c = (math.cos(a) * dist, math.sin(a) * dist, 0.1)
        if abs(c[0]) < 3 and -4 < c[1] < 2:
            continue
        k.sphere(f"FOR_BUSH_{i}", c, rnd.uniform(0.4, 1.1), leaves, scale=(1, 1, 0.6), subdiv=2, wobble=0.3)
    log = k.cyl("FOR_LOG", (0.9, 0.95, 0.22), 0.22, 1.9, bark, segs=24, rot=(0, math.radians(90), 0))
    stone = E.mat_stone("FOR_STONE", (0.42, 0.40, 0.37))
    for i in range(6):
        a = rnd.uniform(0, math.tau)
        dist = rnd.uniform(1.4, 5)
        k.sphere(f"FOR_ROCK_{i}", (math.cos(a) * dist, math.sin(a) * dist - 1.0, 0.02), rnd.uniform(0.08, 0.25),
                 stone, scale=(1.3, 1, 0.6), wobble=0.04)
    sky_dome(col, FOR_O, 300.0, horizon=(1.0, 0.86, 0.66), zenith=(0.34, 0.54, 0.86),
             below=(0.45, 0.36, 0.28), strength=1.3, name="FOR")
    sd = bpy.data.lights.new("FOR_SUN", "SUN")
    sd.energy, sd.color, sd.angle = 3.2, (1.0, 0.80, 0.56), math.radians(1.5)
    sun = link(bpy.data.objects.new("FOR_SUN", sd), lights)
    sun.rotation_euler = Vector((-0.62, 0.48, -0.55)).to_track_quat("-Z", "Y").to_euler()
    fill = A.area("FOR_FILL", lights, FOR_O + Vector((2.5, -2.5, 2.2)), FOR_O + Vector((0.2, -0.3, 1.3)), 160,
                  (0.85, 0.9, 1.0), 2.0)
    fill.visible_camera = False
    # falling leaves
    leaf_m = ramp_mat("FOR_LEAF", [(0.3, (0.8, 0.3, 0.04)), (0.7, (0.9, 0.6, 0.1))], scale=40, bump=0, rough=0.6, sss=0.1)
    fallers = []
    for i in range(34):
        lf = k.sphere(f"FOR_FALLLEAF_{i}", (0, 0, 0), 1.0, leaf_m, scale=(0.035, 0.025, 0.003), subdiv=1)
        fallers.append((lf, Vector((rnd.uniform(-3.5, -0.7), rnd.uniform(-4.0, 1.5), 0)), rnd.uniform(0.25, 0.45),
                        rnd.uniform(0, 6), rnd.uniform(0, math.tau)))
    return {"col": col, "lights": [sun, fill], "fallers": fallers, "log": log}


def build_bird(col):
    """An original woodpecker: black back, barred wings, cream belly, white cheek stripe, red crown.
    Local +X points into the trunk, +Z up."""
    k = E.Kit(col, Vector((0, 0, 0)), 0.0)
    root = empty("BIRD_ROOT", TREE + BIRD_N * (trunk_r(BIRD_Z) + 0.062) + Vector((0, 0, BIRD_Z)), col, 0.05)
    d = -BIRD_N
    root.rotation_euler = (0, 0, math.atan2(d.y, d.x))
    black = principled("BIRD_BLACK", (0.012, 0.012, 0.016), rough=0.4)
    cream = principled("BIRD_CREAM", (0.80, 0.76, 0.66), rough=0.6)
    white = principled("BIRD_WHITE", (0.92, 0.92, 0.90), rough=0.5)
    red = principled("BIRD_RED", (0.75, 0.03, 0.02), rough=0.45)
    grey = principled("BIRD_BEAK", (0.22, 0.21, 0.20), rough=0.35)
    eye = principled("BIRD_EYE", (0.005, 0.005, 0.005), rough=0.05)
    barred = barred_mat("BIRD_WING", scale=34.0)
    parts = [k.sphere("BIRD_BODY", (-0.012, 0, -0.01), 1.0, black, scale=(0.042, 0.038, 0.085), subdiv=4),
             k.sphere("BIRD_BELLY", (0.010, 0, -0.02), 1.0, cream, scale=(0.032, 0.033, 0.07), subdiv=4),
             k.sphere("BIRD_TAIL", (0.035, 0, -0.125), 1.0, black, scale=(0.012, 0.024, 0.065), subdiv=3)]
    parts[-1].rotation_euler = (0, math.radians(-25), 0)
    for sy in (-1, 1):
        parts.append(k.sphere(f"BIRD_WING_{sy}", (-0.014, sy * 0.034, -0.005), 1.0, barred, scale=(0.034, 0.011, 0.068),
                              subdiv=3))
        parts.append(k.sphere(f"BIRD_FOOT_{sy}", (0.06, sy * 0.018, -0.035), 1.0, grey, scale=(0.016, 0.007, 0.007),
                              subdiv=2))
    for p in parts:
        child(p, root)
    hp = child(empty("BIRD_HEADPIV", Vector((-0.005, 0, 0.072)), col, 0.02), root)
    hparts = [k.sphere("BIRD_HEAD", (0.012, 0, 0.028), 1.0, black, scale=(0.034, 0.03, 0.032), subdiv=4),
              k.sphere("BIRD_CREST", (-0.002, 0, 0.052), 1.0, red, scale=(0.03, 0.022, 0.02), subdiv=3),
              k.cyl("BIRD_BEAK", (0.068, 0, 0.024), 0.009, 0.05, grey, radius2=0.0012, segs=16,
                    rot=(0, math.radians(90), 0))]
    for sy in (-1, 1):
        hparts.append(k.sphere(f"BIRD_CHEEK_{sy}", (0.016, sy * 0.027, 0.016), 1.0, white, scale=(0.022, 0.006, 0.007),
                               subdiv=2))
        hparts.append(k.sphere(f"BIRD_EYE_{sy}", (0.030, sy * 0.026, 0.034), 0.0062, eye, subdiv=2))
    for p in hparts:
        child(p, hp)
    return root, hp


# ------------------------------------------------------------------ set: woodpecker head cut-away (4-7)
def build_bird_xs():
    col = new_col("BIRDXS")
    lights = P.get_collection("BX_LIGHTS", P.get_collection("LIGHTS"))
    piv = empty("BX_PIV", BX_O, col, 0.2)
    feather = principled("BX_FEATHER", (0.015, 0.015, 0.02), rough=0.45)
    tissue = principled("BX_TISSUE", (0.80, 0.42, 0.40), rough=0.5, sss=0.15)
    redm = principled("BX_RED", (0.75, 0.03, 0.02), rough=0.45)
    redc = principled("BX_REDCAP", (0.55, 0.10, 0.08), rough=0.5)
    beak = principled("BX_BEAKM", (0.25, 0.24, 0.22), rough=0.35)
    beakc = principled("BX_BEAKCAP", (0.70, 0.64, 0.52), rough=0.5)
    bone = principled("BX_BONE", (0.93, 0.89, 0.80), rough=0.5, emit=0.001, emit_color=(1.0, 1.0, 1.0))
    fluid = principled("BX_FLUID", (0.40, 0.68, 1.0), rough=0.3, emit=0.4, emit_color=(0.4, 0.68, 1.0))
    brain = brain_mat("BX_BRAINM", gyri=False)
    cushion = principled("BX_CUSHIONM", (0.45, 0.75, 1.0), rough=0.6, emit=1.2, emit_color=(0.45, 0.75, 1.0))
    wood = E.mat_wood("BX_WOOD", (0.55, 0.38, 0.22), plank=False)
    barkm = bark_mat("BX_BARK")

    def add(n, mk, m, c, cut):
        return child(sliced(n, col, mk, m, c, cut), piv)

    fcap = principled("BX_FEATHERCAP", (0.05, 0.05, 0.06), rough=0.6)
    add("BX_FEATHERS", ell((0, 0, 0), (0.95, 1.05, 0.95)), feather, fcap, 0.0)
    add("BX_SKIN", ell((0, 0.02, 0.0), (0.9, 0.99, 0.89)), tissue, tissue, 0.0008)
    add("BX_NECK", ell((0, 0.6, -1.1), (0.62, 0.8, 1.0)), feather, fcap, 0.0)
    add("BX_NECKSKIN", ell((0, 0.6, -1.1), (0.56, 0.73, 0.93)), tissue, tissue, 0.0008)
    add("BX_CREST", ell((0, 0.2, 0.82), (0.55, 0.75, 0.32)), redm, redc, 0.0006)
    add("BX_BEAK", cone((0, -1.5, -0.1), "-Y", 0.34, 0.02, 1.7), beak, beakc, 0.001)
    cush = add("BX_CUSHION", ell((0, 0.05, 0.02), (0.88, 0.98, 0.86)), cushion, cushion, 0.002)
    skull = add("BX_SKULL", ell((0, 0.05, 0.02), (0.82, 0.92, 0.80)), bone, bone, 0.003)
    add("BX_FLUIDL", ell((0, 0.12, 0.06), (0.665, 0.745, 0.625)), fluid, fluid, 0.004)
    br = add("BX_BRAIN", ell((0, 0.12, 0.06), (0.64, 0.72, 0.60)), brain, brain, 0.005)
    sliced("BX_TRUNK", col, boxm((-3.0, -7.0, -4.5), (0.5, -2.4, 4.0)), barkm, wood, 0.0).location = BX_O
    # ghost hammer and nail (shot 5)
    ghost = principled("BX_GHOST", (1.0, 0.80, 0.40), rough=0.4, emit=1.6, emit_color=(1.0, 0.75, 0.35))
    P.set_input(ghost.node_tree.nodes["Principled BSDF"], ["Alpha"], 0.85)
    ham = empty("BX_HAMMER", BX_O + Vector((0.35, 0.3, -1.95)), col, 0.1)
    kk = E.Kit(col, Vector((0, 0, 0)), 0.0)
    for p in (kk.cyl("BX_HANDLE", (0, -0.75, 0), 0.06, 1.5, ghost, segs=16, rot=(math.radians(90), 0, 0)),
              kk.box("BX_HAMHEAD", (0, -1.55, 0.05), (0.22, 0.24, 0.75), ghost, bevel=0.02)):
        child(p, ham)
    nail = empty("BX_NAIL", BX_O + Vector((0.35, -2.4, -1.95)), col, 0.05)
    for p in (kk.cyl("BX_NAILSHAFT", (0, 0.1, 0), 0.02, 0.4, ghost, segs=12, rot=(math.radians(90), 0, 0)),
              kk.cyl("BX_NAILHEAD", (0, -0.03, 0), 0.07, 0.03, ghost, segs=20, rot=(math.radians(90), 0, 0))):
        child(p, nail)
    sky_dome(col, BX_O, 60.0, horizon=(0.58, 0.64, 0.74), zenith=(0.26, 0.33, 0.46),
             below=(0.30, 0.32, 0.38), strength=1.0, name="BX")
    key = A.area("BX_KEY", lights, BX_O + Vector((9, -4, 6)), BX_O + Vector((0, -0.6, 0)), 3200, (1.0, 0.96, 0.9), 6.0)
    fill = A.area("BX_FILL", lights, BX_O + Vector((7, 5, -3)), BX_O + Vector((0, 0, 0)), 1100, (0.75, 0.85, 1.0), 5.0)
    for lo in (key, fill):
        lo.visible_camera = False
    return {"col": col, "piv": piv, "cushion": cush, "skull": skull, "brain": br, "bone": bone,
            "cushion_m": cushion, "brain_m": brain, "ham": ham, "nail": nail, "lights": [key, fill]}


# ------------------------------------------------------------------ set: human head cut-away (8)
HEAD_TILT = math.radians(22)


def bust_mesh(objs, arm, fill):
    """Lucas' head (rest pose) as one mesh per source object, cut at the neck and down the middle (x = mid).
    Returns [(name, mesh, filled?)] in world space."""
    dg = bpy.context.evaluated_depsgraph_get()
    bpy.context.view_layer.update()
    neck_z = (arm.matrix_world @ arm.pose.bones["head"].head).z - 0.07
    mid = arm.matrix_world.translation.x
    out = []
    for name, ob in objs:
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
        me.transform(ob.matrix_world)
        bm = bmesh.new()
        bm.from_mesh(me)
        res = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-6,
                                     plane_co=(0, 0, neck_z), plane_no=(0, 0, 1), clear_inner=True)
        cuts = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        res = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-6,
                                     plane_co=(mid, 0, 0), plane_no=(1, 0, 0), clear_outer=True)
        cuts = [e for e in cuts if e.is_valid] + [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        caps = []
        if fill and cuts:
            caps = bmesh.ops.holes_fill(bm, edges=[e for e in cuts if e.is_valid and e.is_boundary], sides=0)["faces"]
        nmat = len(me.materials)
        for f in caps:
            f.material_index = nmat
            f.smooth = False
        bm.to_mesh(me)
        bm.free()
        out.append((name, me, fill))
    return out, mid


def build_human_xs(lobjs, arm):
    col = new_col("HUMXS")
    lights = P.get_collection("HX_LIGHTS", P.get_collection("LIGHTS"))
    piv = empty("HX_PIV", HX_O, col, 0.2)
    tilt = child(empty("HX_TILT", Vector((0, 0, 0)), col, 0.2), piv)
    tilt.rotation_euler = (HEAD_TILT, 0, 0)
    tissue = principled("HX_TISSUE", (0.80, 0.48, 0.44), rough=0.5, sss=0.15)
    bone = principled("HX_BONE", (0.93, 0.89, 0.80), rough=0.5)
    fluid = principled("HX_FLUID", (0.40, 0.68, 1.0), rough=0.3, emit=0.35, emit_color=(0.4, 0.68, 1.0))
    brain = brain_mat("HX_BRAINM")
    wood = E.mat_wood("HX_WOOD", (0.55, 0.38, 0.22), plank=False)
    barkm = bark_mat("HX_BARK")
    srcs = [("BODY", lobjs["lucas.body"], True), ("EYES", lobjs["lucas.high-poly"], False),
            ("BROWS", lobjs["lucas.eyebrow006"], False), ("LASH", lobjs["lucas.eyelashes02"], False),
            ("HAIR", lobjs["lucas.short01"], False)]
    meshes, mid = bust_mesh([(n, o) for n, o, _ in srcs], arm, True)
    body_me = meshes[0][1]
    zs = [v.co.z for v in body_me.vertices]
    ztop, zbot = max(zs), min(zs)
    eye_z = (arm.matrix_world @ arm.pose.bones["eye.R"].head).z
    S = 2.6 / (ztop - zbot)
    crown = [v.co for v in body_me.vertices if v.co.z > eye_z]
    ymin, ymax = min(c.y for c in crown), max(c.y for c in crown)
    origin = Vector((mid, (ymin + ymax) / 2, eye_z))
    T = Matrix.Scale(S, 4) @ Matrix.Translation(-origin)
    for (name, me, fill), (_, src, _) in zip(meshes, srcs):
        me.transform(T)
        if fill:
            me.materials.append(tissue)
        else:
            me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        child(link(bpy.data.objects.new(f"HX_{name}", me), col), tilt)
    # skull, fluid and brain fitted inside the crown
    H = (ztop - eye_z) * S
    D = (ymax - ymin) * S / 2
    skin = 0.07
    cy, cz = 0.02, 0.18 * H
    ry, rz = D - skin, H - cz - skin
    add = lambda n, mk, m, c, cut, par=tilt: child(sliced(n, col, mk, m, c, cut), par)  # noqa: E731
    add("HX_SKULL", ell((0, cy, cz), (ry * 0.82, ry, rz)), bone, bone, 0.002)
    add("HX_CSF", ell((0, cy, cz), (ry * 0.76, ry - 0.08, rz - 0.08)), fluid, fluid, 0.004)
    boff = child(empty("HX_BRAINOFF", Vector((0, 0, 0)), col, 0.1), tilt)
    by, bz, bry, brz = cy + 0.01, cz + 0.01, ry - 0.2, rz - 0.18
    add("HX_BRAIN", ell((0, by, bz), (bry * 0.85, bry, brz)), brain, brain, 0.006, boff)
    add("HX_CEREBELLUM", ell((0, by + bry * 0.62, bz - brz * 0.72), (0.3, 0.3, 0.2)), brain, brain, 0.006, boff)
    add("HX_STEM", cone((0, by + bry * 0.3, bz - brz - 0.3), "-Z", 0.13, 0.12, 1.0), brain, brain, 0.006, boff)
    # the trunk the head hits: placed against the front-most point of the tilted head
    bpy.context.view_layer.update()
    Rt = Matrix.Rotation(HEAD_TILT, 4, "X")
    front = min((Rt @ v.co).y for v in body_me.vertices)
    sliced("HX_TRUNK", col, boxm((-3.0, -6.0, -4.0), (0.5, front - 0.005, 4.0)), barkm, wood, 0.0).location = HX_O
    kk = E.Kit(col, Vector((0, 0, 0)), 0.0)
    glow_f = child(kk.sphere("HX_HITF", (0.08, by - bry * 0.85, bz + 0.15), 1.0,
                             soft_glow("HX_HITF", (1.0, 0.12, 0.05), 6.0), subdiv=3), tilt)
    glow_b = child(kk.sphere("HX_HITB", (0.08, by + bry * 0.88, bz), 1.0,
                             soft_glow("HX_HITB", (1.0, 0.25, 0.08), 4.0), subdiv=3), tilt)
    sky_dome(col, HX_O, 60.0, horizon=(0.58, 0.64, 0.74), zenith=(0.26, 0.33, 0.46),
             below=(0.30, 0.32, 0.38), strength=1.0, name="HX")
    key = A.area("HX_KEY", lights, HX_O + Vector((9, -5, 6)), HX_O + Vector((0, -0.3, 0)), 3200, (1.0, 0.96, 0.9), 6.0)
    fill = A.area("HX_FILL", lights, HX_O + Vector((7, 5, -3)), HX_O, 1100, (0.75, 0.85, 1.0), 5.0)
    for lo in (key, fill):
        lo.visible_camera = False
    return {"col": col, "piv": piv, "boff": boff, "fluid": fluid, "glow_f": glow_f, "glow_b": glow_b,
            "lights": [key, fill]}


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
    if scene.world is None:
        scene.world = bpy.data.worlds.new("World")
    ordered = sorted(DATA["shots"], key=lambda s: s["start"])
    for s, m in zip(ordered, P.resolve_cameras(ordered)):
        MOVES[s["id"]] = m
    rigc = P.get_collection("RIG")

    fo = build_forest()
    broot, bhead = build_bird(fo["col"])
    bx = build_bird_xs()

    # ------------------------------------------------ the woodpecker drumming (1, 2, 3, 9)
    bursts = [(0.5, 1.5), (2.4, 3.4), (5.9, 6.6), (7.2, 8.2), (8.5, 9.5), (30.3, 31.3), (32.0, 33.0)]
    REST, STRIKE = math.radians(-16), math.radians(12)
    hits = []
    key_rot(bhead, 1, (0, REST, 0))
    for a, b in bursts:
        key_rot(bhead, F(a) - 3, (0, REST, 0))
        f = F(a)
        n = 0
        while f < F(b):
            key_rot(bhead, f, (0, STRIKE if n % 2 == 0 else REST * 0.55, 0))
            if n % 2 == 0:
                hits.append(f)
            f += 1 if n % 2 == 0 else 2
            n += 1
        key_rot(bhead, F(b) + 2, (0, REST, 0))
    for sec, tilt in ((4.2, 10), (5.0, -8), (11.0, 0), (29.6, 12), (31.8, -10), (33.4, 14), (34.4, 4)):
        key_rot(bhead, F(sec), (math.radians(tilt * 0.3), REST, math.radians(tilt)))
    # hole and chips at the strike point
    hit_pt = TREE + BIRD_N * (trunk_r(BIRD_Z) - 0.004) + Vector((0, 0, BIRD_Z + 0.098))
    kf = E.Kit(fo["col"], Vector((0, 0, 0)), 0.0)
    hole = kf.sphere("OAK_HOLE", tuple(hit_pt), 1.0, principled("OAK_HOLEM", (0.05, 0.03, 0.02), rough=0.9), subdiv=3)
    hole.rotation_euler = BIRD_N.to_track_quat("Z", "Y").to_euler()
    for sec, s in ((0.0, 0.006), (3.4, 0.012), (8.2, 0.018), (9.5, 0.021), (33.0, 0.024)):
        hole.scale = (s, s * 1.2, s * 0.35)
        hole.keyframe_insert("scale", frame=F(sec))
    chip_m = principled("OAK_CHIP", (0.62, 0.48, 0.30), rough=0.7)
    rnd = random.Random(5)
    for i, f0 in enumerate(rnd.sample(hits, min(36, len(hits)))):
        c = kf.box(f"OAK_CHIP_{i}", tuple(hit_pt), (0.008, 0.005, 0.002), chip_m, bevel=0)
        side = Vector((-BIRD_N.y, BIRD_N.x, 0)) * rnd.uniform(-0.6, 0.6)
        vel = (BIRD_N * rnd.uniform(0.5, 1.0) + side + Vector((0, 0, rnd.uniform(0.2, 0.8)))) * rnd.uniform(0.9, 1.5)
        A.key_scale(c, 1, 0.0)
        A.key_scale(c, f0 - 1, 0.0)
        A.key_scale(c, f0, 1.0)
        for j in range(0, 22, 2):
            tt = j / FPS
            key_loc(c, f0 + j, hit_pt + vel * tt + Vector((0, 0, -4.9 * tt * tt)))
            key_rot(c, f0 + j, (j * 0.5, j * 0.3, j * 0.7))
        A.key_scale(c, f0 + 22, 1.0)
        A.key_scale(c, f0 + 23, 0.0)
    # falling leaves (looped)
    for lf, base, speed, z0, ph in fo["fallers"]:
        for f in range(1, frame_end + 1, 2):
            tt = (f - 1) / FPS
            z = 5.5 - ((z0 + speed * tt) % 5.5)
            lf.location = base + Vector((0.25 * math.sin(tt * 1.3 + ph), 0.2 * math.cos(tt * 0.9 + ph), z))
            lf.keyframe_insert("location", frame=f)
            lf.rotation_euler = (tt * 2.0 + ph, tt * 1.4, tt * 0.8)
            lf.keyframe_insert("rotation_euler", frame=f)
        A.set_interp(lf, "LINEAR")

    # ------------------------------------------------ Lucas
    chars = P.get_collection("CHARACTERS")
    lcol = C.append_character("lucas", chars)
    lobjs = C.objects_of(lcol)
    C.tune_character(lobjs, "lucas")
    arm = lobjs["lucas"]
    hx = build_human_xs(lobjs, arm)
    R = A.Rig(arm)
    print("[wood] lucas signs", R.measure_all())
    root = empty("LUC_ROOT", Vector((0, 0, 0)), rigc, 0.2)
    parent_keep(arm, root)
    key_vis(objs_in(fo["col"]) + fo["lights"], ranges(1, 2, 3, 9), frame_end)
    key_vis([o for o in lobjs.values() if o.type == "MESH"], ranges(1, 2, 9), frame_end)
    key_vis(objs_in(bx["col"]) + bx["lights"], ranges(4, 5, 6, 7), frame_end)
    key_vis(objs_in(hx["col"]) + hx["lights"], ranges(8), frame_end)

    LOOK = dict(arm_down=64, head_down=-32, head_right=-4)
    A.pose_keys(R, 1, **LOOK)
    A.pose_keys(R, F(1.6), **dict(LOOK, head_down=-36, head_right=2, spine=-3))
    A.pose_keys(R, F(3.2), **dict(LOOK, head_down=-30, head_right=-6))
    A.pose_keys(R, F(4.03), arm_down=62, head_down=-4, head_right=-4)
    A.pose_keys(R, F(4.3), arm_down=60, head_down=-10, spine=-10)
    A.pose_keys(R, F(4.55), arm_down=55, head_down=14, spine=30)
    A.pose_keys(R, F(4.8), arm_down=58, head_down=-12, spine=-6)
    A.pose_keys(R, F(5.3), arm_down=68, head_down=10, spine=8, thigh=6, knee=14)
    A.pose_keys(R, F(5.9), arm_down=68, head_down=16, spine=12, head_right=8, thigh=8, knee=18)
    A.pose_keys(R, F(6.92), arm_down=68, head_down=12, spine=10, head_right=-6, thigh=6, knee=14)
    # stand so the forehead meets the bark at the knock
    scene.frame_set(F(4.55))
    bpy.context.view_layer.update()
    top = R.world("head", tail=True)
    stand = Vector((0, (TREE.y + trunk_r(top.z)) - (top.y - 0.095), 0))
    key_loc(root, 1, stand)
    key_loc(root, F(4.6), stand)
    key_loc(root, F(5.0), stand + Vector((0, 0.14, 0)))
    key_loc(root, F(6.92), stand + Vector((0.05, 0.2, 0)))
    key_rot(root, 1, (0, 0, 0))
    key_rot(root, F(4.85), (0, 0, 0))
    for f in range(F(5.0), SR(2)[1] + 1, 4):
        sec = (f - 1) / FPS
        key_rot(root, f, (math.radians(2.5 * math.sin(sec * 7)), math.radians(3.5 * math.sin(sec * 5.3)), 0))
    key_rot(root, SR(9)[0], (0, 0, 0))
    for s in ("L", "R"):
        for sec, a3, a4 in ((4.5, 0, 0), (4.62, -32, 6), (5.95, -32, 6), (6.15, -12, 3), (6.4, -30, 6), (6.6, -6, 2)):
            K.key_bone_rot(arm, f"orbicularis03.{s}", F(sec), (math.radians(a3), 0, 0))
            K.key_bone_rot(arm, f"orbicularis04.{s}", F(sec), (math.radians(a4), 0, 0))
    blink(arm, F(1.2), close_frames=3, hold=1)
    blink(arm, F(3.5), close_frames=3, hold=1)

    # sitting on the log for the ending (9)
    SIT = dict(thigh=86, knee=88, spine=-4, arm_down=66, thigh_spread=8)
    s9 = SR(9)
    A.pose_keys(R, s9[0] - 1, arm_down=68, head_down=12, spine=10, thigh=6, knee=14)
    A.pose_keys(R, s9[0], **dict(SIT, head_down=4, head_right=6))
    A.pose_keys(R, F(31.6), **dict(SIT, head_down=0, head_right=-4))
    A.pose_keys(R, F(33.0), **dict(SIT, head_down=-6, head_right=-10))
    A.pose_keys(R, F(34.2), **dict(SIT, head_down=-26, head_right=12, spine=-6))
    A.pose_keys(R, s9[1], **dict(SIT, head_down=-28, head_right=14, spine=-6))
    key_loc(root, s9[0] - 1, stand + Vector((0.05, 0.2, 0)))
    key_loc(root, s9[0], stand + Vector((0.05, 0.2, 0)))
    scene.frame_set(s9[0])
    bpy.context.view_layer.update()
    hip = (R.world("upperleg01.L", tail=False) + R.world("upperleg01.R", tail=False)) / 2
    seat = Vector((0.9, 0.92, 0.52))
    root_now = stand + Vector((0.05, 0.2, 0))
    key_loc(root, s9[0], root_now + (seat - hip))
    key_loc(root, s9[1], root_now + (seat - hip))
    blink(arm, F(30.6), close_frames=3, hold=1)
    blink(arm, F(32.9), close_frames=3, hold=2)
    blink(arm, F(34.4), close_frames=4, hold=2)

    # right hand on the forehead: dazed (2) and rubbing it (9). IK target keyed in world space.
    tgt = empty("IK_RUB", Vector((0, 0, 0)), rigc, 0.03)
    pole = empty("POLE_RUB", Vector((0, 0, 0)), rigc, 0.03)
    ik = A.add_ik(arm, "lowerarm02.R", tgt, pole)
    A.curl_fingers(arm, "R", 12)
    A.key_influence(ik, 1, 0.0)
    A.key_influence(ik, F(5.15), 0.0)
    A.key_influence(ik, F(5.55), 1.0)
    A.key_influence(ik, SR(2)[1], 1.0)
    A.key_influence(ik, s9[0], 1.0)
    A.key_influence(ik, F(33.6), 1.0)
    A.key_influence(ik, F(34.3), 0.0)

    def forehead(f, rub=0.0):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        hh, ht = R.world("head", tail=False), R.world("head", tail=True)
        fwd = Vector((0, -1, 0))
        right = Vector((-1, 0, 0))
        fh = hh.lerp(ht, 0.5) + fwd * 0.1
        return (fh + fwd * 0.05 + right * (0.07 + rub * 0.02) + Vector((0, 0, rub * 0.015)),
                hh + right * 0.45 + fwd * 0.25 - Vector((0, 0, 0.3)))

    for f in list(range(F(5.1), SR(2)[1] + 1, 3)) + list(range(s9[0], F(34.4), 3)):
        rub = math.sin((f - 1) / FPS * 9.0) if f >= s9[0] else 0.0
        p, q = forehead(f, rub)
        key_loc(tgt, f, p)
        key_loc(pole, f, q)

    # ------------------------------------------------ woodpecker head cut-away: pecks, cushion, hammer, brain
    piv = bx["piv"]
    impacts = [11.0, 11.8, 12.6, 14.72, 15.76, 17.3, 18.1, 18.9, 19.7, 21.0, 22.0, 23.0, 23.6]
    key_loc(piv, 1, BX_O + Vector((0, 0.5, 0)))
    key_rot(piv, 1, (math.radians(-10), 0, 0))
    prev = 10.03
    rings = []
    for i, t in enumerate(impacts):
        back = max(prev + 0.14, t - 0.34)
        key_loc(piv, F(back), BX_O + Vector((0, 0.5, 0)))
        key_rot(piv, F(back), (math.radians(-10), 0, 0))
        key_loc(piv, F(t), BX_O)
        key_rot(piv, F(t), (0, 0, 0))
        key_loc(piv, F(t) + 3, BX_O + Vector((0, 0.07, 0)))
        key_rot(piv, F(t) + 3, (math.radians(-1.5), 0, 0))
        prev = t
        rm = fade_emit_mat(f"BX_RINGM_{i}", (1.0, 0.82, 0.5), 7.0, 0.0)
        ring = ring_obj(f"BX_RING_{i}", bx["col"], rm, R=1.0, r=0.03)
        ring.location = BX_O + Vector((0.08, -2.36, -0.1))
        A.key_scale(ring, 1, 0.05)
        A.key_scale(ring, F(t), 0.05)
        A.key_scale(ring, F(t + 0.5), 3.2)
        key_fade(rm, 1, 0.0)
        key_fade(rm, F(t) - 1, 0.0)
        key_fade(rm, F(t), 1.0)
        key_fade(rm, F(t + 0.5), 0.0)
        rings.append(ring)
    key_vis(rings, ranges(4, 5, 6, 7), frame_end)
    cush, cm = bx["cushion"], bx["cushion_m"]
    for sec, s in ((10.03, 0.9), (11.85, 0.9), (12.3, 1.0), (12.6, 1.0), (13.4, 1.0), (13.7, 0.88)):
        A.key_scale(cush, F(sec), s)
    cush.scale = (1.0, 0.93, 1.0)
    cush.keyframe_insert("scale", frame=F(12.62))
    A.key_scale(cush, F(12.8), 1.0)
    for sec, e in ((11.8, 0.0), (12.3, 1.6), (13.3, 1.4), (13.6, 3.0), (13.75, 0.0)):
        key_emit(cm, F(sec), e)
    for sec, e in ((13.9, 0.0), (14.72, 0.0), (14.8, 2.4), (15.3, 0.2), (15.76, 0.2), (15.82, 1.6), (16.3, 0.0)):
        key_emit(bx["bone"], F(sec), e)
    for sec, e in ((16.6, 0.0), (18.9, 0.0), (19.25, 1.8), (20.1, 0.9), (24.31, 0.7)):
        key_emit(bx["brain_m"], F(sec), e)
    ham, nail = bx["ham"], bx["nail"]
    for ob in (ham, nail):
        A.key_scale(ob, 1, 0.0)
        A.key_scale(ob, F(14.95), 0.0)
        A.key_scale(ob, F(15.2), 1.7)
        A.key_scale(ob, F(16.2), 1.7)
        A.key_scale(ob, F(16.5), 0.0)
    for sec, a in ((14.95, -20), (15.45, -38), (15.76, 0), (15.9, -4), (16.5, -4)):
        key_rot(ham, F(sec), (math.radians(a), 0, 0))
    key_loc(nail, F(15.7), BX_O + Vector((0.35, -2.15, -1.95)))
    key_loc(nail, F(15.78), BX_O + Vector((0.35, -2.4, -1.95)))

    # ------------------------------------------------ human head cut-away: floats, hits, brain slams (8)
    hp, boff = hx["piv"], hx["boff"]
    key_loc(hp, 1, HX_O + Vector((0, 1.3, 0)))
    key_loc(hp, F(24.31), HX_O + Vector((0, 1.3, 0)))
    key_loc(hp, F(26.9), HX_O + Vector((0, 1.15, 0)))
    key_loc(hp, F(27.62), HX_O)
    key_loc(hp, F(27.78), HX_O + Vector((0, 0.07, 0)))
    key_loc(hp, F(28.3), HX_O + Vector((0, 0.04, 0)))
    key_loc(hp, frame_end, HX_O + Vector((0, 0.04, 0)))
    for c in P.iter_fcurves(hp.animation_data.action):
        if c.data_path == "location":
            for kp in c.keyframe_points:
                if abs(kp.co.x - F(26.9)) < 0.5:
                    kp.interpolation = "QUAD"
                    kp.easing = "EASE_IN"
    for sec, dy, dz in ((24.31, 0, 0), (25.7, 0, 0.0), (26.1, 0, 0.025), (26.5, 0, -0.02), (26.9, 0, 0.0),
                        (27.4, 0.05, 0), (27.62, 0.02, 0), (27.72, -0.115, 0), (27.82, -0.09, 0), (27.98, 0.075, 0),
                        (28.25, -0.03, 0), (28.6, 0.01, 0), (29.49, 0, 0)):
        key_loc(boff, F(sec), Vector((0, dy, dz)))
    for sec, s in ((27.62, (1, 1, 1)), (27.72, (1.02, 0.93, 1.03)), (27.85, (1, 1, 1))):
        boff.scale = s
        boff.keyframe_insert("scale", frame=F(sec))
    fl = find_input(hx["fluid"].node_tree.nodes["Principled BSDF"], ["Emission Strength"])
    for sec, e in ((24.31, 0.35), (25.9, 0.35), (26.4, 1.8), (27.0, 0.5), (29.49, 0.4)):
        A.key_socket(fl, F(sec), e)
    for g, t, s in ((hx["glow_f"], 27.72, 0.55), (hx["glow_b"], 27.98, 0.35)):
        A.key_scale(g, 1, 0.0)
        A.key_scale(g, F(t) - 1, 0.0)
        A.key_scale(g, F(t), s)
        A.key_scale(g, F(t + 0.5), s * 0.6)
        A.key_scale(g, F(t + 0.9), 0.0)

    # ------------------------------------------------ cameras
    bpy.context.view_layer.update()
    bird_pos = broot.matrix_world.translation.copy()
    side = Vector((BIRD_N.y, -BIRD_N.x, 0)).normalized()
    if side.dot(Vector((0.3, 1, 0))) < 0:
        side = -side
    cam_at(1, FOR_O + Vector((2.6, -0.15, 1.45)), FOR_O + Vector((0.0, -0.2, 1.75)), 26)
    cam_at(2, FOR_O + Vector((1.75, stand.y - 0.2, 1.55)), FOR_O + Vector((0.0, stand.y - 0.2, 1.5)), 32)
    cam_at(3, bird_pos + side * 0.85 + Vector((0, 0, 0.12)), bird_pos + Vector((0, 0, 0.07)), 50, fstop=2.8)
    cam_at(4, BX_O + Vector((7.2, -0.7, -0.1)), BX_O + Vector((0, -0.7, -0.3)), 28)
    cam_at(5, BX_O + Vector((7.4, -0.8, -0.6)), BX_O + Vector((0, -0.8, -0.7)), 28)
    cam_at(6, BX_O + Vector((5.2, -0.2, 0.25)), BX_O + Vector((0, 0.05, 0.05)), 45)
    cam_at(7, BX_O + Vector((6.4, -0.7, 0.0)), BX_O + Vector((0, -0.6, -0.15)), 32)
    cam_at(8, HX_O + Vector((7.4, -1.2, 0.3)), HX_O + Vector((0, 0.1, -0.1)), 32)
    cam_at(9, FOR_O + Vector((2.3, -1.3, 1.2)), FOR_O + Vector((0.6, 0.6, 1.2)), 30)
    c9, f9 = bpy.data.objects["CAM_S09"], bpy.data.objects["FOCUS_S09"]
    p0, p1 = FOR_O + Vector((2.3, -1.3, 1.2)), FOR_O + Vector((3.7, -3.2, 1.75))
    q0, q1 = FOR_O + Vector((0.6, 0.6, 1.2)), FOR_O + Vector((0.5, 0.0, 1.55))
    dur = (s9[1] - s9[0]) / FPS
    for f in range(s9[0], s9[1] + 1):
        u = max(0.0, ((f - s9[0]) / FPS - 0.6) / (dur - 0.6))
        e = smooth01(u)
        c9.location = p0.lerp(p1, e)
        c9.keyframe_insert("location", frame=f)
        f9.location = q0.lerp(q1, e)
        f9.keyframe_insert("location", frame=f)
        c9.data.lens = 30 - 6 * e
        c9.data.keyframe_insert("lens", frame=f)
    for sid in SHOTS:
        bpy.data.objects[f"CAM_S{sid:02d}"].data.clip_end = 1000.0
    Cm = lambda sid: bpy.data.objects[f"CAM_S{sid:02d}"]  # noqa: E731
    A.add_shake(Cm(2), F(4.55), F(5.5), 0.025, 12, decay=4.0, seed=2)
    A.add_shake(Cm(8), F(27.62), F(28.4), 0.04, 12, decay=4.0, seed=8)

    scene.camera = Cm(1)
    os.makedirs(P.SCENES_DIR, exist_ok=True)
    out = os.path.join(P.SCENES_DIR, f"{PROJECT}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"[wood] saved {out} ({frame_end} frames)")


main()
