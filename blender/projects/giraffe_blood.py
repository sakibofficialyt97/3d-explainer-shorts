"""
"Why Giraffes Don't Pass Out 🤔" (original script and design).

    blender --background --python blender/projects/giraffe_blood.py

Cast and places chosen for this story:
  * a giraffe (procedural, blender/animals.py) at a golden-hour savanna waterhole: it splays its front legs and
    swings its head four metres down to drink (1); an imagined red flood of blood pours down its x-rayed neck into
    its head (2); it swings straight back up, calm (3)
  * x-ray: a ghost giraffe with its huge heart and long artery next to a ghost human (Kwame) for scale; both hearts
    beat, the giraffe's pulses are bigger and race all the way up the neck (4)
  * cut-away of a neck vein: blood starts to slide back down and two valve flaps snap shut (5)
  * the sponge of tiny vessels below the brain soaks up a pressure surge; the brain stays calm (6)
  * back at the waterhole at sunset the giraffe drinks and swings right back up, slow pull-out (7)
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

PROJECT = "giraffe-blood"
DATA = json.load(open(os.path.join(P.PROJECTS_DIR, PROJECT, "shots.json"), encoding="utf-8"))
FPS = DATA["fps"]
SHOTS = {s["id"]: s for s in DATA["shots"]}
SR = lambda sid: P.shot_frames(SHOTS[sid], FPS)  # noqa: E731
F = lambda sec: round(sec * FPS) + 1  # noqa: E731
RNG = random.Random(77)
MOVES = {}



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



# ------------------------------------------------------------------ dive materials
def bubble_mat(name, rim=(0.85, 0.97, 1.0), strength=1.6):
    """Air bubble: clear in the middle, bright rim (layer weight)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for x in list(nt.nodes):
        if x.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(x)
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*rim, 1)
    em.inputs["Strength"].default_value = strength
    gl = nt.nodes.new("ShaderNodeBsdfGlossy")
    gl.inputs["Roughness"].default_value = 0.03
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(em.outputs[0], add.inputs[0])
    nt.links.new(gl.outputs[0], add.inputs[1])
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(math_node(nt, "POWER", lw.outputs["Facing"], 2.2), mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(add.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def water_volume_mat(name, color=(0.12, 0.52, 0.66), density=0.085, absorb=(0.25, 0.70, 0.85)):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for x in list(nt.nodes):
        if x.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(x)
    pv = nt.nodes.new("ShaderNodeVolumePrincipled")
    pv.inputs["Color"].default_value = (*color, 1)
    pv.inputs["Density"].default_value = density
    pv.inputs["Absorption Color"].default_value = (*absorb, 1)
    nt.links.new(pv.outputs[0], nt.nodes["Material Output"].inputs["Volume"])
    return m


def add_caustics(m, frame_end, scale=1.2, strength=0.9, color=(0.85, 1.0, 0.95)):
    """Animated caustic web (4D voronoi edges, object XY) added as emission."""
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0, 1.0, 0.15)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    vo = nt.nodes.new("ShaderNodeTexVoronoi")
    vo.voronoi_dimensions = "4D"
    vo.feature = "DISTANCE_TO_EDGE"
    vo.inputs["Scale"].default_value = scale
    nt.links.new(mp.outputs["Vector"], vo.inputs["Vector"])
    w = vo.inputs["W"]
    w.default_value = 0.0
    w.keyframe_insert("default_value", frame=1)
    w.default_value = frame_end / FPS * 0.32
    w.keyframe_insert("default_value", frame=frame_end)
    A.set_interp(nt, "LINEAR")
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = 0.07
    mr.inputs["To Min"].default_value = strength
    mr.inputs["To Max"].default_value = 0.0
    nt.links.new(vo.outputs["Distance"], mr.inputs["Value"])
    P.set_input(b, ["Emission Color"], (*color, 1))
    nt.links.new(mr.outputs["Result"], find_input(b, ["Emission Strength"]))
    return m


def surface_mat(name, frame_end):
    """Water surface seen from below: bright, rippled, drifting."""
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Base Color"], (0.7, 0.9, 0.95, 1))
    P.set_input(b, ["Roughness"], 0.08)
    P.set_input(b, ["Emission Color"], (0.78, 0.96, 1.0, 1))
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    loc = mp.inputs["Location"]
    loc.default_value = (0, 0, 0)
    loc.keyframe_insert("default_value", frame=1)
    loc.default_value = (frame_end / FPS * 0.25, frame_end / FPS * 0.12, 0)
    loc.keyframe_insert("default_value", frame=frame_end)
    A.set_interp(nt, "LINEAR")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.9
    nz.inputs["Detail"].default_value = 6.0
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.35
    mr.inputs["From Max"].default_value = 0.65
    mr.inputs["To Min"].default_value = 1.2
    mr.inputs["To Max"].default_value = 4.0
    nt.links.new(nz.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], find_input(b, ["Emission Strength"]))
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.5
    nt.links.new(nz.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], find_input(b, ["Normal"]))
    return m


def seabed_z(x, y):
    return (0.3 * math.sin(x * 0.33 + 0.4) * math.cos(y * 0.27) + 0.09 * math.sin(x * 1.7 + y * 1.1)
            + 0.04 * math.sin(x * 4.1 - y * 3.3))


def open_tube(name, col, center, radius, depth, mat, segs=64):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=segs, radius1=radius, radius2=radius, depth=depth)
    ob = A.mesh_obj(name, col, bm, mat, smooth=True)
    ob.location = center
    return ob


def lathe(name, col, prof, mat, segs=64):
    """Surface of revolution about Z from a (r, z) profile."""
    bm = bmesh.new()
    vs = [bm.verts.new((r, 0.0, z)) for r, z in prof]
    es = [bm.edges.new((vs[i], vs[i + 1])) for i in range(len(vs) - 1)]
    bmesh.ops.spin(bm, geom=vs + es, cent=(0, 0, 0), axis=(0, 0, 1), angle=math.tau, steps=segs, use_merge=True)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return A.mesh_obj(name, col, bm, mat, smooth=True)


def bone_parent(ob, arm, bone):
    """Parent to an armature bone keeping the current world transform."""
    bpy.context.view_layer.update()
    mw = ob.matrix_world.copy()
    ob.parent = arm
    ob.parent_type = "BONE"
    ob.parent_bone = bone
    bpy.context.view_layer.update()
    ob.matrix_world = mw
    return ob


def ico_mesh(name, subdiv=2):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return me


# ------------------------------------------------------------------ set: coral reef (1-3, 8)

def rbc_mesh(name):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=1.0)
    for v in bm.verts:
        r2 = v.co.x ** 2 + v.co.y ** 2
        v.co.z *= 0.16 + 0.34 * r2
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return me




# ------------------------------------------------------------------ giraffe project
import animals as AN  # noqa: E402

SV_O = Vector((0.0, 0.0, 0.0))       # savanna waterhole (giraffe at the origin facing -Y)
XR_O = Vector((2000.0, 0.0, 0.0))    # x-ray: ghost giraffe + ghost human
VN_O = Vector((2100.0, 0.0, 0.0))    # neck vein cut-away with valves
RT_O = Vector((2200.0, 0.0, 0.0))    # rete: sponge of tiny vessels below the brain
WATER_Z = -0.22


def ss(u):
    return smooth01(u)


def bump01(u):
    return math.sin(math.pi * min(1.0, max(0.0, u)))


def ground_z(x, y, pond):
    c, rx, ry = pond
    q = ((x - c.x) / rx) ** 2 + ((y - c.y) / ry) ** 2
    if q >= 1.0:
        return 0.0
    return -0.42 * ss((1.0 - q) / 0.55)


def ground_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    g = AN.NB(nt)
    b = nt.nodes["Principled BSDF"]
    tc = g.node("ShaderNodeTexCoord")
    x, y, z = g.xyz(tc.outputs["Object"])
    nz = g.node("ShaderNodeTexNoise", Scale=0.35, Detail=6.0)
    g.set(nz.inputs["Vector"], tc.outputs["Object"])
    nz2 = g.node("ShaderNodeTexNoise", Scale=4.0, Detail=4.0)
    g.set(nz2.inputs["Vector"], tc.outputs["Object"])
    grass = g.mix(nz.outputs["Fac"], (0.40, 0.29, 0.13), (0.62, 0.49, 0.26))
    grass = g.mix(g.math("MULTIPLY", g.ramp01(nz2.outputs["Fac"], 0.45, 0.7), 0.5), grass, (0.36, 0.33, 0.16))
    mud = g.ramp01(z, -0.02, -0.12)
    col = g.mix(mud, grass, (0.14, 0.095, 0.06))
    g.set(b.inputs["Base Color"], col)
    g.set(b.inputs["Roughness"], g.math("SUBTRACT", 0.92, g.math("MULTIPLY", mud, 0.45)))
    vb = g.node("ShaderNodeTexVoronoi", Scale=9.0)
    g.set(vb.inputs["Vector"], tc.outputs["Object"])
    bp = g.node("ShaderNodeBump", Strength=0.35)
    g.set(bp.inputs["Height"], vb.outputs["Distance"])
    g.set(b.inputs["Normal"], bp.outputs["Normal"])
    return m


def grass_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    g = AN.NB(nt)
    b = nt.nodes["Principled BSDF"]
    tc = g.node("ShaderNodeTexCoord")
    x, y, z = g.xyz(tc.outputs["Object"])
    nz = g.node("ShaderNodeTexNoise", Scale=0.6, Detail=3.0)
    g.set(nz.inputs["Vector"], tc.outputs["Object"])
    c = g.mix(nz.outputs["Fac"], (0.50, 0.38, 0.17), (0.80, 0.66, 0.36))
    c = g.mix(g.ramp01(z, 0.0, 0.35), (0.30, 0.24, 0.10), c)
    g.set(b.inputs["Base Color"], c)
    g.set(b.inputs["Roughness"], 0.75)
    P.set_input(b, ["Subsurface Weight", "Subsurface"], 0.0)
    P.set_input(b, ["Transmission Weight", "Transmission"], 0.0)
    return m


def grass_tufts(name, col, mat, n, rnd, pick, keep_out, hmin=0.18, hmax=0.5):
    bm = bmesh.new()
    k = 0
    while k < n:
        x, y = pick()
        if keep_out(x, y):
            continue
        k += 1
        for _ in range(rnd.randint(4, 7)):
            h = rnd.uniform(hmin, hmax)
            w = rnd.uniform(0.010, 0.020)
            a = rnd.uniform(0, math.tau)
            lean = rnd.uniform(0.05, 0.4)
            ox, oy = x + rnd.uniform(-0.06, 0.06), y + rnd.uniform(-0.06, 0.06)
            dx, dy = math.cos(a), math.sin(a)
            px, py = -dy * w, dx * w
            v1 = bm.verts.new((ox + px, oy + py, -0.02))
            v2 = bm.verts.new((ox - px, oy - py, -0.02))
            v3 = bm.verts.new((ox + dx * lean * h, oy + dy * lean * h, h))
            bm.faces.new((v1, v2, v3))
    return A.mesh_obj(name, col, bm, mat, smooth=False)


def acacia(col, name, base, size, rnd, barkm, leafm):
    k = E.Kit(col, Vector((0, 0, 0)), 0.0)
    h = 3.2 * size
    lx, ly = rnd.uniform(-0.4, 0.4) * size, rnd.uniform(-0.4, 0.4) * size
    top = base + Vector((lx, ly, h))
    trunk = [base, base + Vector((lx * 0.3, ly * 0.3, h * 0.45)), top]
    K.smooth_tube(f"{name}_TRUNK", col, trunk, 0.12 * size, barkm)
    for i in range(5):
        a = rnd.uniform(0, math.tau)
        rr = rnd.uniform(0.9, 1.9) * size
        end = top + Vector((math.cos(a) * rr, math.sin(a) * rr, rnd.uniform(0.5, 1.0) * size))
        K.smooth_tube(f"{name}_BR{i}", col, [top, top.lerp(end, 0.5) + Vector((0, 0, 0.1 * size)), end],
                      0.05 * size, barkm)
    for i in range(10):
        a = rnd.uniform(0, math.tau)
        rr = rnd.uniform(0.0, 2.0) * size
        c = top + Vector((math.cos(a) * rr, math.sin(a) * rr, rnd.uniform(0.75, 1.15) * size))
        k.sphere(f"{name}_LEAF{i}", tuple(c), rnd.uniform(0.75, 1.15) * size, leafm,
                 scale=(1.0, 1.0, 0.33), subdiv=3, wobble=0.22)


def static_giraffe(col, name, skin, loc, yaw, scale):
    me = skin.data.copy()
    me.name = name
    me.materials.clear()
    me.materials.append(AN.giraffe_mat(name + "_COAT"))
    ob = link(bpy.data.objects.new(name, me), col)
    ob.location, ob.rotation_euler, ob.scale = loc, (0, 0, yaw), (scale,) * 3
    return ob


def build_savanna(g, muzzle):
    col = new_col("SAVANNA")
    lights = P.get_collection("SV_LIGHTS", P.get_collection("LIGHTS"))
    rnd = random.Random(21)
    pond = (Vector((0.0, muzzle.y - 1.75)), 2.7, 2.05)
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=220, y_segments=220, size=22.0)
    for v in bm.verts:
        v.co.z = ground_z(v.co.x, v.co.y, pond)
    gm = ground_mat("SV_GROUND")
    A.mesh_obj("SV_GROUND_NEAR", col, bm, gm, smooth=True)
    bm = bmesh.new()
    inner = [bm.verts.new((10.8 * math.cos(a), 10.8 * math.sin(a), 0.0)) for a in (math.tau * i / 96 for i in range(96))]
    outer = [bm.verts.new((700 * math.cos(a), 700 * math.sin(a), 0.0)) for a in (math.tau * i / 96 for i in range(96))]
    for i in range(96):
        j = (i + 1) % 96
        bm.faces.new((inner[i], outer[i], outer[j], inner[j]))
    far = A.mesh_obj("SV_GROUND_FAR", col, bm, gm, smooth=True)
    far.location.z = -0.004
    # water
    wm = principled("SV_WATER", (0.035, 0.05, 0.045), rough=0.03, coat=0.0)
    wn = wm.node_tree
    wg = AN.NB(wn)
    nz = wg.node("ShaderNodeTexNoise", Scale=6.0, Detail=2.0)
    bp = wg.node("ShaderNodeBump", Strength=0.04)
    wg.set(bp.inputs["Height"], nz.outputs["Fac"])
    wg.set(wn.nodes["Principled BSDF"].inputs["Normal"], bp.outputs["Normal"])
    bm = bmesh.new()
    bmesh.ops.create_circle(bm, cap_ends=True, segments=96, radius=1.0)
    water = A.mesh_obj("SV_WATER", col, bm, wm, smooth=True)
    water.location = (pond[0].x, pond[0].y, WATER_Z)
    water.scale = (pond[1] * 0.93, pond[2] * 0.93, 1.0)
    # grass
    gmat = grass_mat("SV_GRASS")

    def near():
        return rnd.uniform(-16, 16), rnd.uniform(-16, 18)

    def far_pick():
        a = rnd.uniform(0, math.tau)
        r = rnd.uniform(16, 40)
        return math.cos(a) * r, math.sin(a) * r

    def keep(x, y):
        q = ((x - pond[0].x) / (pond[1] + 0.25)) ** 2 + ((y - pond[0].y) / (pond[2] + 0.25)) ** 2
        return q < 1.0 or (abs(x) < 1.4 and -1.0 < y < 1.2)
    grass_tufts("SV_GRASS_NEAR", col, gmat, 7000, rnd, near, keep)
    grass_tufts("SV_GRASS_FAR", col, gmat, 5000, rnd, far_pick, keep, 0.25, 0.7)
    # acacias, hills, other giraffes
    barkm = bark_mat("SV_BARK")
    leafm = ramp_mat("SV_LEAF", [(0.3, (0.10, 0.14, 0.04)), (0.6, (0.20, 0.24, 0.07)), (0.85, (0.30, 0.30, 0.10))],
                     scale=2.0, detail=4.0, bump=0.6, bump_scale=8.0, rough=0.8)
    for i, (x, y, s) in enumerate(((-8.0, 13.0, 1.0), (12.0, 21.0, 1.2), (-21.0, 31.0, 1.4), (29.0, 47.0, 1.6),
                                   (-46.0, 68.0, 2.0), (7.0, 86.0, 2.0), (62.0, 110.0, 2.4), (-14.0, -3.5, 1.2),
                                   (-27.0, 7.0, 1.5), (-40.0, -13.0, 1.7), (-62.0, 16.0, 2.2), (-95.0, -24.0, 2.6),
                                   (-30.0, -32.0, 1.6))):
        acacia(col, f"SV_ACACIA{i}", Vector((x, y, 0.0)), s, rnd, barkm, leafm)
    hill = principled("SV_HILL", (0.46, 0.36, 0.40), rough=1.0, emit=0.35, emit_color=(0.80, 0.55, 0.45))
    k = E.Kit(col, Vector((0, 0, 0)), 0.0)
    for i, (x, y, r) in enumerate(((-190, 40, 80), (-170, -70, 70), (120, 210, 90), (-60, 230, 90), (40, 260, 80),
                                   (-230, 140, 110))):
        k.sphere(f"SV_HILL{i}", (x, y, -r * 0.05), r, hill, scale=(1.0, 1.0, 0.18), subdiv=4, wobble=0.12)
    static_giraffe(col, "SV_GIRAFFE2", g["skin"], Vector((-7.0, 9.5, 0.0)), math.radians(35), 0.92)
    static_giraffe(col, "SV_GIRAFFE3", g["skin"], Vector((-12.5, -5.0, 0.0)), math.radians(-70), 0.86)
    # ripples
    ripm = []
    rips = []
    for i in range(8):
        m = fade_emit_mat(f"SV_RIPM{i}", (0.95, 0.85, 0.70), 0.6, alpha=0.0)
        r = ring_obj(f"SV_RIP{i}", col, m, R=1.0, r=0.012, seg=64, side=6)
        r.rotation_euler = (0, math.radians(90), 0)
        r.location = (muzzle.x, muzzle.y, WATER_Z + 0.004)
        rips.append(r)
        ripm.append(m)
    sky_dome(col, SV_O, 800.0, horizon=(1.0, 0.52, 0.22), zenith=(0.22, 0.40, 0.82), below=(0.45, 0.36, 0.22),
             strength=1.25, name="SV")
    sun = bpy.data.lights.new("SV_SUN", "SUN")
    sun.energy = 6.5
    sun.color = (1.0, 0.70, 0.40)
    sun.angle = math.radians(1.2)
    so = link(bpy.data.objects.new("SV_SUN", sun), lights)
    d = Vector((-1.0, 0.8, -0.34)).normalized()
    so.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    return {"col": col, "lights": [so], "rips": list(zip(rips, ripm)), "water": water}


def flood_tube(g, col):
    """Red 'flooding blood' core inside the neck, skinned like the neck; FRONT (0..1) is how far down it reached."""
    pts = [AN._neck(s) for s in (0.15, 0.6, 1.0, 1.4, 1.75, 1.9)] + [Vector((0, -1.62, 4.47)), Vector((0, -1.80, 4.36))]
    m = bpy.data.materials.new("GIR_FLOODM")
    m.use_nodes = True
    nt = m.node_tree
    for x in list(nt.nodes):
        if x.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(x)
    gg = AN.NB(nt)
    at = gg.node("ShaderNodeAttribute")
    at.attribute_name = "u"
    at.attribute_type = "GEOMETRY"
    front = gg.value("FRONT", 0.0)
    on = gg.ramp01(gg.math("SUBTRACT", front, at.outputs["Fac"]), -0.04, 0.02)
    em = gg.node("ShaderNodeEmission", Strength=5.0)
    gg.set(em.inputs["Color"], (1.0, 0.05, 0.03))
    tr = gg.node("ShaderNodeBsdfTransparent")
    mx = gg.node("ShaderNodeMixShader")
    gg.set(mx.inputs[0], on)
    gg.set(mx.inputs[1], tr.outputs[0])
    gg.set(mx.inputs[2], em.outputs[0])
    nt.links.new(mx.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    ob = AN.tube_mesh("GIR_FLOOD", col, pts, 0.075, m)
    me = ob.data
    co = [v.co.copy() for v in me.vertices]
    # u = arc-length parameter of the nearest point on the polyline
    seg = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    lens = [(b - a).length for a, b in seg]
    tot = sum(lens)
    us = []
    for p in co:
        best, bu, acc = 1e9, 0.0, 0.0
        for (a, b), L in zip(seg, lens):
            h = max(0.0, min(1.0, (p - a).dot(b - a) / (L * L)))
            d = (a + (b - a) * h - p).length
            if d < best:
                best, bu = d, (acc + h * L) / tot
            acc += L
        us.append(bu)
    attr = me.attributes.new("u", "FLOAT", "POINT")
    attr.data.foreach_set("value", us)
    AN.bind(ob, g["arm"], g["parts"])
    return ob, m


# ------------------------------------------------------------------ set: x-ray (4)
def path_point(pts, u):
    lens = [(pts[i + 1] - pts[i]).length for i in range(len(pts) - 1)]
    tot = sum(lens)
    d = max(0.0, min(1.0, u)) * tot
    for i, L in enumerate(lens):
        if d <= L or i == len(lens) - 1:
            return pts[i].lerp(pts[i + 1], min(1.0, d / max(L, 1e-6)))
        d -= L
    return pts[-1]


def build_xray(g):
    col = new_col("XRAY")
    lights = P.get_collection("XR_LIGHTS", P.get_collection("LIGHTS"))
    ghost = AN.ghost_mat("XR_GHOST", (0.62, 0.82, 1.0), 1.25)
    me = g["skin"].data.copy()
    me.name = "XR_GIRAFFE"
    me.materials.clear()
    me.materials.append(ghost)
    gob = link(bpy.data.objects.new("XR_GIRAFFE", me), col)
    gob.location = XR_O
    heart_m = principled("XR_HEARTM", (0.80, 0.07, 0.08), rough=0.35, sss=0.15, emit=0.001, emit_color=(1.0, 0.15, 0.1))
    k = E.Kit(col, XR_O, 0.0)
    heart = k.sphere("XR_HEART", tuple(AN.GIRAFFE_HEART), 1.0, heart_m, subdiv=4)
    heart.scale = (0.17, 0.20, 0.27)
    heart.rotation_euler = (math.radians(-20), 0, 0)
    art_m = principled("XR_ARTM", (0.85, 0.08, 0.06), rough=0.4, emit=1.2, emit_color=(1.0, 0.12, 0.08))
    H = AN.GIRAFFE_HEART
    apts = [H + Vector((0, -0.02, 0.22)), Vector((0, -0.55, 2.55)), AN._neck(0.35), AN._neck(0.95), AN._neck(1.55),
            AN._neck(1.9) + Vector((0, -0.03, 0.0)), Vector((0, -1.60, 4.50))]
    art = AN.tube_mesh("XR_ARTERY", col, apts, 0.035, art_m)
    art.location = XR_O
    brain = k.sphere("XR_BRAIN", tuple(AN.GIRAFFE_BRAIN + Vector((0, -0.02, -0.03))), 1.0,
                     soft_glow("XR_BRAINM", (1.0, 0.35, 0.25), 2.0), subdiv=3)
    brain.scale = (0.09, 0.11, 0.08)
    pulses = []
    for i in range(7):
        pm = soft_glow(f"XR_PULSEM{i}", (1.0, 0.22, 0.10), 5.0)
        pulses.append(k.sphere(f"XR_PULSE{i}", (0, 0, 0), 1.0, pm, subdiv=3))
    # ghost human for scale (Kwame)
    chars = P.get_collection("CHARACTERS")
    hcol = C.append_character("kwame", chars)
    hobjs = C.objects_of(hcol)
    harm = hobjs["kwame"]
    hghost = AN.ghost_mat("XR_HGHOST", (0.70, 0.90, 1.0), 1.1)
    hmeshes = []
    for o in hobjs.values():
        if o.type == "MESH":
            o.data.materials.clear()
            o.data.materials.append(hghost)
            hmeshes.append(o)
    HUM = XR_O + Vector((0.55, -2.55, 0.0))
    harm.location = HUM
    harm.rotation_euler = (0, 0, math.radians(90))
    hheart_l = Vector((0.0, 0.0, 1.33))
    hhead_l = Vector((0.0, 0.0, 1.66))
    hheart = k.sphere("XR_HHEART", tuple(HUM + hheart_l - XR_O + Vector((0.03, 0.03, 0))), 1.0, heart_m, subdiv=3)
    hheart.scale = (0.055, 0.05, 0.065)
    hart = AN.tube_mesh("XR_HARTERY", col, [HUM + hheart_l + Vector((0.02, 0.03, 0.05)), HUM + Vector((0.02, 0.0, 1.52)),
                                            HUM + hhead_l], 0.014, art_m)
    hpulses = []
    for i in range(7):
        pm = soft_glow(f"XR_HPULSEM{i}", (1.0, 0.25, 0.12), 4.0)
        hpulses.append(k.sphere(f"XR_HPULSE{i}", (0, 0, 0), 1.0, pm, subdiv=3))
    sky_dome(col, XR_O, 60.0, horizon=(0.07, 0.11, 0.20), zenith=(0.02, 0.04, 0.09), below=(0.02, 0.03, 0.06),
             strength=1.0, name="XR")
    floor = principled("XR_FLOOR", (0.05, 0.08, 0.14), rough=0.4)
    k.cyl("XR_FLOOR", (0, -0.8, -0.03), 6.0, 0.05, floor, segs=96)
    key = A.area("XR_KEY", lights, XR_O + Vector((6, -3, 5)), XR_O + Vector((0, -0.5, 2.0)), 900, (1.0, 0.95, 0.9), 4.0)
    key.visible_camera = False
    return {"col": col, "lights": [key], "heart": heart, "heart_m": heart_m, "apts": [XR_O + p for p in apts],
            "pulses": pulses, "brain": brain, "hheart": hheart, "hpts": [HUM + hheart_l, HUM + hhead_l],
            "hpulses": hpulses, "human": hmeshes, "harm": harm, "hcol": hcol}


# ------------------------------------------------------------------ set: neck vein with valves (5)
VALVE_ANG = 55.0


def build_vein():
    col = new_col("VEIN")
    lights = P.get_collection("VN_LIGHTS", P.get_collection("LIGHTS"))
    rnd = random.Random(8)
    wall = principled("VN_WALL", (0.42, 0.10, 0.20), rough=0.33, sss=0.2)
    rim = principled("VN_RIM", (0.85, 0.50, 0.58), rough=0.5, sss=0.1)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=72, radius1=1.0, radius2=1.0, depth=11.0,
                          matrix=Matrix.Rotation(math.pi / 72, 4, "Z"))
    bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-6, plane_co=(0, 0, 0),
                           plane_no=(1, 0, 0), clear_outer=True)
    ves = A.mesh_obj("VN_VEIN", col, bm, wall, smooth=True)
    ves.data.materials.append(rim)
    sol = ves.modifiers.new("SOL", "SOLIDIFY")
    sol.thickness, sol.offset, sol.use_rim, sol.material_offset_rim = 0.16, 1.0, True, 1
    ves.location = VN_O
    leaf = principled("VN_LEAF", (0.80, 0.36, 0.44), rough=0.4, sss=0.25)
    leafcap = principled("VN_LEAFCAP", (0.72, 0.28, 0.36), rough=0.5, sss=0.2)
    flaps = []
    for side in (-1, 1):
        piv = empty(f"VN_VALVEPIV{side:+d}", VN_O + Vector((0, side * 0.96, 0.0)), col, 0.1)
        fl = sliced(f"VN_VALVE{side:+d}", col, ell((0, 0, 0.62), (0.97, 0.10, 0.62)), leaf, leafcap, 0.0)
        child(fl, piv)
        flaps.append((piv, side))
    cellm = principled("VN_CELL", (0.55, 0.03, 0.05), rough=0.35, sss=0.3)
    cme = rbc_mesh("VN_CELLMESH")
    cme.materials.append(cellm)
    cells = []
    for i in range(95):
        ob = link(bpy.data.objects.new(f"VN_CELL_{i}", cme), col)
        ob.scale = (0.19, 0.19, 0.19)
        x = rnd.uniform(-0.72, -0.12)
        ylim = math.sqrt(max(0.0, 1.0 - x * x)) - 0.22
        y = rnd.uniform(-ylim, ylim)
        z = rnd.uniform(-4.6, 4.6)
        cells.append({"ob": ob, "p": Vector((x, y, z)), "rot": Vector((rnd.uniform(0, 6), rnd.uniform(0, 6), rnd.uniform(0, 6))),
                      "spin": Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-1, 1))) * 1.2,
                      "ph": rnd.uniform(0, 6)})
    sky_dome(col, VN_O, 60.0, horizon=(0.20, 0.05, 0.08), zenith=(0.32, 0.10, 0.16), below=(0.07, 0.02, 0.04),
             strength=1.0, name="VN")
    key = A.area("VN_KEY", lights, VN_O + Vector((7, -4, 5)), VN_O + Vector((-0.4, 0, 0)), 2600, (1.0, 0.95, 0.9), 5.0)
    fill = A.area("VN_FILL", lights, VN_O + Vector((6, 5, -2)), VN_O, 900, (0.8, 0.85, 1.0), 5.0)
    for lo in (key, fill):
        lo.visible_camera = False
    return {"col": col, "lights": [key, fill], "flaps": flaps, "cells": cells}


# ------------------------------------------------------------------ set: rete under the brain (6)
def build_rete():
    col = new_col("RETE")
    lights = P.get_collection("RT_LIGHTS", P.get_collection("LIGHTS"))
    rnd = random.Random(31)
    vm = principled("RT_VESSEL", (0.72, 0.09, 0.09), rough=0.35, sss=0.2, emit=0.001, emit_color=(1.0, 0.28, 0.12))
    big = principled("RT_ART", (0.72, 0.08, 0.08), rough=0.35, sss=0.2, emit=0.001, emit_color=(1.0, 0.25, 0.1))
    AN.tube_mesh("RT_IN", col, [RT_O + Vector((0, 0, -5.0)), RT_O + Vector((0, 0.05, -2.5)), RT_O + Vector((0, 0, -0.95))],
                 0.24, big)
    paths = []
    for i in range(64):
        a = rnd.uniform(0, math.tau)
        r0 = rnd.uniform(0.0, 0.18)
        p0 = Vector((math.cos(a) * r0, math.sin(a) * r0, -0.95))
        mids = []
        for z in (-0.5, 0.0, 0.5):
            while True:
                x, y = rnd.uniform(-1.3, 1.3), rnd.uniform(-0.9, 0.9)
                if (x / 1.3) ** 2 + (y / 0.9) ** 2 < 1.0:
                    break
            mids.append(Vector((x, y, z + rnd.uniform(-0.15, 0.15))))
        side = 1 if i % 2 else -1
        p4 = Vector((side * 0.35 + rnd.uniform(-0.08, 0.08), rnd.uniform(-0.08, 0.08), 1.12))
        pts = [RT_O + p for p in [p0] + mids + [p4]]
        K.smooth_tube(f"RT_NET{i}", col, pts, rnd.uniform(0.026, 0.042), vm)
        paths.append(pts)
    for side in (-1, 1):
        AN.tube_mesh(f"RT_OUT{side:+d}", col, [RT_O + Vector((side * 0.35, 0, 1.1)), RT_O + Vector((side * 0.33, 0, 1.45)),
                                              RT_O + Vector((side * 0.28, 0, 1.85))], 0.12, big)
    brain = E.Kit(col, RT_O, 0.0).sphere("RT_BRAIN", (0, 0, 2.55), 1.0, brain_mat("RT_BRAINM", color=(0.70, 0.36, 0.40)), subdiv=5)
    brain.scale = (1.35, 1.05, 0.82)
    bnt = brain.data.materials[0].node_tree
    for nd in bnt.nodes:
        if nd.type == "TEX_WAVE":
            nd.inputs["Scale"].default_value = 6.5
        if nd.type == "BUMP":
            nd.inputs["Strength"].default_value = 1.0
            nd.inputs["Distance"].default_value = 0.08
    k = E.Kit(col, RT_O, 0.0)
    surge = k.sphere("RT_SURGE", (0, 0, -4.5), 1.0, soft_glow("RT_SURGEM", (1.0, 0.30, 0.08), 6.0), subdiv=3)
    sparks = []
    for i in range(48):
        m = soft_glow(f"RT_SPARKM{i}", (1.0, 0.40, 0.12), 5.0)
        sparks.append((k.sphere(f"RT_SPARK{i}", (0, 0, 0), 1.0, m, subdiv=2), m, paths[i % len(paths)], rnd.uniform(0, 0.35)))
    calm = []
    for side in (-1, 1):
        m = soft_glow(f"RT_CALMM{side:+d}", (0.55, 0.85, 1.0), 3.0)
        calm.append((k.sphere(f"RT_CALM{side:+d}", (side * 0.35, 0, 1.1), 1.0, m, subdiv=2), m, side))
    sky_dome(col, RT_O, 60.0, horizon=(0.05, 0.15, 0.20), zenith=(0.10, 0.28, 0.36), below=(0.02, 0.05, 0.08),
             strength=1.0, name="RT")
    key = A.area("RT_KEY", lights, RT_O + Vector((6, -5, 5)), RT_O + Vector((0, 0, 0.8)), 1500, (1.0, 0.95, 0.9), 5.0)
    fill = A.area("RT_FILL", lights, RT_O + Vector((-5, -4, -1)), RT_O, 900, (0.7, 0.85, 1.0), 5.0)
    for lo in (key, fill):
        lo.visible_camera = False
    return {"col": col, "lights": [key, fill], "vm": vm, "surge": surge, "sparks": sparks, "calm": calm,
            "brain": brain}


# ------------------------------------------------------------------ main
LEGB = {"body", "tail", "fl_up.L", "fl_up.R", "fl_lo.L", "fl_lo.R", "fl_ft.L", "fl_ft.R",
        "hl_up.L", "hl_up.R", "hl_lo.L", "hl_lo.R", "hl_ft.L", "hl_ft.R"}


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
    T = {s["id"]: (s["start"], s["end"]) for s in DATA["shots"]}

    # ------------------------------------------------ the giraffe
    gcol = P.get_collection("GIRAFFE", P.get_collection("CHARACTERS"))
    g = AN.build_giraffe(gcol)
    arm = g["arm"]
    DR = AN.solve_drink(g, target_z=WATER_Z + 0.02)
    AN.apply_pose(arm, DR)
    bpy.context.view_layer.update()
    muzzle = AN.bone_point(arm, "head", AN.GIRAFFE_MUZZLE - Vector((0, 0, 0.06)))
    AN.apply_pose(arm, AN.STAND)
    print("[giraffe] drink pose", DR, "muzzle", muzzle)
    fob, fmat = flood_tube(g, gcol)

    sv = build_savanna(g, muzzle)
    xr = build_xray(g)
    vn = build_vein()
    rt = build_rete()

    def lap(t, t0, t1):
        e = ss((t - t0) / 0.4) * (1 - ss((t - t1 + 0.4) / 0.4))
        return {"neck3": [("X", 2.5 * e * math.sin(math.tau * 1.6 * t))],
                "head": [("X", 3.5 * e * math.sin(math.tau * 1.6 * t + 0.7))]}

    def gpose(t):
        extra = {"tail": [("Y", 9.0 * math.sin(math.tau * 0.33 * t))]}
        if t < T[2][0]:
            ul, un = ss((t - 1.0) / 1.4), ss((t - 1.9) / 1.9)
            extra = AN.add_pose(extra, lap(t, 3.8, 9.0))
        elif t < T[3][0]:
            ul = un = 1.0
            extra = AN.add_pose(extra, lap(t, 3.0, 6.9))
            if t > 7.05:
                e = ss((t - 7.05) / 0.45)
                extra = AN.add_pose(extra, {"head": [("Z", 8.0 * e * math.sin(math.tau * 1.15 * (t - 7.05)))],
                                            "neck3": [("Y", 4.0 * e * math.sin(math.tau * 1.15 * (t - 7.05) + 1.2))]})
        elif t < T[4][0]:
            un = 1.0 - ss((t - 8.25) / 0.95)
            ul = 1.0 - ss((t - 8.9) / 1.1)
            extra = AN.add_pose(extra, {"head": [("X", -7.0 * bump01((t - 8.95) / 0.7))]})
        else:
            if t < 26.05:
                ul = un = 1.0
                extra = AN.add_pose(extra, lap(t, 23.0, 26.0))
            else:
                un = 1.0 - ss((t - 26.05) / 1.0)
                ul = 1.0 - ss((t - 26.7) / 1.2)
                e = ss((t - 27.5) / 1.1)
                extra = AN.add_pose(extra, {"head": [("X", -6.0 * bump01((t - 26.75) / 0.7)), ("Z", 14.0 * e)],
                                            "neck3": [("Z", 6.0 * e)]})
        pose = {}
        for n, v in DR.items():
            u = ul if n in LEGB else un
            pose[n] = [(x, d * u) for x, d in v]
        return AN.add_pose(pose, extra)

    for sid in (1, 2, 3, 7):
        a, b = SR(sid)
        for f in sorted(set(range(a, b + 1, 2)) | {b}):
            AN.key_pose(arm, f, gpose((f - 1) / FPS))
    # eyelids, ears
    for pv, sx in g["lids"]:
        AN.key_lid(pv, sx, 1, 0.0)
    for sec in (0.6, 9.62, 28.3):
        AN.giraffe_blink(g, F(sec))
    for pv, sx in g["lids"]:
        AN.key_lid(pv, sx, F(7.2), 0.0)
        AN.key_lid(pv, sx, F(7.6), 0.55)
        AN.key_lid(pv, sx, F(8.0), 0.45)
        AN.key_lid(pv, sx, F(8.07), 0.0)
    for ep, sx in g["ears"]:
        ep.rotation_euler = (0, 0, 0)
        ep.keyframe_insert("rotation_euler", frame=1)
        for sec in (1.6, 9.9, 28.8):
            for dt, ang in ((0.0, 0.0), (0.12, 0.45), (0.3, -0.1), (0.45, 0.0)):
                ep.rotation_euler = (0, ang * sx, 0)
                ep.keyframe_insert("rotation_euler", frame=F(sec + dt))
    # x-ray flood (2)
    key_value = AN.key_value
    for sec, v in ((1.0, 0.0), (4.85, 0.0), (5.25, 0.82), (T[3][0] - 1 / FPS, 0.82), (T[3][0], 0.0)):
        key_value(g["coat"], "XRAY", F(sec), v)
    for sec, v in ((1.0, 0.0), (5.25, 0.0), (6.55, 1.0)):
        key_value(fmat, "FRONT", F(sec), v)
    for sec, v in ((1.0, 0.0), (6.2, 0.0), (6.8, 1.0), (7.15, 1.35), (7.6, 0.9), (T[3][0] - 1 / FPS, 1.0),
                   (T[3][0], 0.0)):
        key_value(g["coat"], "FLOOD", F(sec), v)
    # ripples
    for i, (sec) in enumerate((3.75, 4.55, 5.4, 6.25, 7.1, 24.35, 25.15, 25.95)):
        rob, rm = sv["rips"][i]
        A.key_scale(rob, 1, 0.02)
        A.key_scale(rob, F(sec), 0.02)
        A.key_scale(rob, F(sec + 1.5), 1.1)
        key_fade(rm, 1, 0.0)
        key_fade(rm, F(sec), 0.0)
        key_fade(rm, F(sec + 0.15), 0.8)
        key_fade(rm, F(sec + 1.5), 0.0)

    # ------------------------------------------------ x-ray hearts (4)
    beats = [10.45, 11.3, 12.15, 13.0, 13.85, 14.6]
    hs = xr["heart"].scale.copy()
    A.key_scale(xr["heart"], 1, 1.0)
    xr["heart"].scale = hs
    xr["heart"].keyframe_insert("scale", frame=1)
    hh = xr["hheart"].scale.copy()
    xr["hheart"].keyframe_insert("scale", frame=1)
    key_emit(xr["heart_m"], 1, 0.15)
    for i, bt in enumerate(beats):
        strong = 1.0 if bt < 12.9 else 1.35
        for dt, s in ((-0.05, 1.0), (0.08, 1.0 + 0.16 * strong), (0.3, 1.0)):
            xr["heart"].scale = hs * s
            xr["heart"].keyframe_insert("scale", frame=F(bt + dt))
            xr["hheart"].scale = hh * (1.0 + (s - 1.0) * 0.6)
            xr["hheart"].keyframe_insert("scale", frame=F(bt + dt))
        key_emit(xr["heart_m"], F(bt - 0.05), 0.15)
        key_emit(xr["heart_m"], F(bt + 0.08), 1.6 * strong)
        key_emit(xr["heart_m"], F(bt + 0.35), 0.15)
        pob = xr["pulses"][i]
        hp = xr["hpulses"][i]
        a4, b4 = SR(4)
        for f in range(a4, b4 + 1):
            t = (f - 1) / FPS
            u = (t - bt) / 0.62
            key_loc(pob, f, path_point(xr["apts"], u))
            A.key_scale(pob, f, (0.16 * strong if -0.01 < u < 1.05 else 0.0) * (1.0 - 0.3 * max(0.0, u)))
            uh = (t - bt) / 0.22
            key_loc(hp, f, xr["hpts"][0].lerp(xr["hpts"][1], max(0.0, min(1.0, uh))))
            A.key_scale(hp, f, 0.065 if -0.01 < uh < 1.05 else 0.0)
    bm_ = xr["brain"].data.materials[0]
    key_fade(bm_, 1, 0.25)
    for bt in beats:
        key_fade(bm_, F(bt + 0.55), 0.25)
        key_fade(bm_, F(bt + 0.65), 0.9)
        key_fade(bm_, F(bt + 0.9), 0.25)

    # ------------------------------------------------ vein valves (5)
    a5, b5 = SR(5)
    for piv, side in vn["flaps"]:
        for sec, ang in ((T[5][0], 8.0), (16.45, 8.0), (16.68, VALVE_ANG + 5.0), (16.8, VALVE_ANG), (19.6, VALVE_ANG)):
            piv.rotation_euler = (math.radians(side * ang), 0, 0)
            piv.keyframe_insert("rotation_euler", frame=F(sec))

    def vel(t):
        if t < 15.75:
            return 0.55
        if t < 16.35:
            return 0.55 - 1.6 * ss((t - 15.75) / 0.6)
        return -1.05
    zs = [c["p"].z for c in vn["cells"]]
    above = [z > 0.25 for z in zs]
    dt = 1.0 / FPS
    pos = {i: c["p"].copy() for i, c in enumerate(vn["cells"])}
    for f in range(a5, b5 + 1):
        t = (f - 1) / FPS
        v = vel(t)
        for i, c in enumerate(vn["cells"]):
            p = pos[i]
            p.z += v * dt * (0.85 + 0.3 * math.sin(c["ph"]))
        order = sorted(range(len(vn["cells"])), key=lambda i: pos[i].z)
        placed = []
        for i in order:
            p = pos[i]
            if above[i] and t > 16.5:
                fl = 0.70 * (0.96 - abs(p.y)) + 0.19
                for j in placed:
                    q = pos[j]
                    if above[j] and (Vector((p.x, p.y)) - Vector((q.x, q.y))).length < 0.34:
                        fl = max(fl, q.z + 0.13)
                p.z = max(p.z, fl)
            if not above[i] and p.z > -0.25:
                p.z = -0.25
            placed.append(i)
        for i, c in enumerate(vn["cells"]):
            key_loc(c["ob"], f, VN_O + pos[i])
            c["ob"].rotation_euler = c["rot"] + c["spin"] * (t - T[5][0]) * (1.0 if t < 16.6 else 0.4)
            c["ob"].keyframe_insert("rotation_euler", frame=f)

    # ------------------------------------------------ rete surge (6)
    a6, b6 = SR(6)
    sg = rt["surge"]
    sgm = sg.data.materials[0]
    for f in range(a6, b6 + 1, 2):
        t = (f - 1) / FPS
        u = ss((t - 19.75) / 1.35)
        key_loc(sg, f, RT_O + Vector((0, 0, -4.6 + 3.75 * u)))
        A.key_scale(sg, f, 0.42 * (1.0 - 0.75 * ss((t - 21.0) / 0.6)))
    key_fade(sgm, 1, 1.0)
    key_fade(sgm, F(21.0), 1.0)
    key_fade(sgm, F(21.6), 0.0)
    for ob, m, pts, dl in rt["sparks"]:
        t0 = 21.0 + dl
        for f in range(a6, b6 + 1, 2):
            t = (f - 1) / FPS
            u = (t - t0) / 1.9
            key_loc(ob, f, path_point(pts, ss(u)))
            A.key_scale(ob, f, 0.11 if 0.0 <= u <= 1.2 else 0.0)
        key_fade(m, 1, 0.0)
        key_fade(m, F(t0), 0.0)
        key_fade(m, F(t0 + 0.15), 1.0)
        key_fade(m, F(t0 + 1.0), 0.45)
        key_fade(m, F(t0 + 1.9), 0.0)
    for sec, e in ((19.6, 0.05), (21.05, 0.05), (21.8, 1.6), (22.8, 0.7), (23.6, 0.12)):
        key_emit(rt["vm"], F(sec), e)
    for ob, m, side in rt["calm"]:
        for f in range(a6, b6 + 1, 2):
            t = (f - 1) / FPS
            u = ss((t - 23.0) / 1.0)
            key_loc(ob, f, RT_O + Vector((side * (0.35 - 0.07 * u), 0, 1.1 + 0.75 * u)))
            A.key_scale(ob, f, 0.13 if t > 22.95 else 0.0)
        key_fade(m, 1, 0.0)
        key_fade(m, F(22.95), 0.0)
        key_fade(m, F(23.2), 0.8)
        key_fade(m, F(24.2), 0.4)

    # ------------------------------------------------ visibility
    gobjs = [o for o in gcol.all_objects if o.type == "MESH" and o.name != "GIR_FLOOD"]
    key_vis(objs_in(sv["col"]) + sv["lights"] + gobjs, ranges(1, 2, 3, 7), frame_end)
    key_vis([fob], ranges(2), frame_end)
    key_vis(objs_in(xr["col"]) + xr["lights"] + xr["human"], ranges(4), frame_end)
    key_vis(objs_in(vn["col"]) + vn["lights"], ranges(5), frame_end)
    key_vis(objs_in(rt["col"]) + rt["lights"], ranges(6), frame_end)

    # ------------------------------------------------ cameras
    cam_at(1, Vector((6.2, -8.8, 2.2)), Vector((0, -0.7, 2.7)), 24)
    cam_at(2, Vector((4.4, -1.9, 1.25)), Vector((0, -1.0, 1.05)), 24)
    cam_at(3, Vector((1.4, -5.4, 0.45)), Vector((0, -1.0, 2.8)), 20)
    cam_at(4, XR_O + Vector((7.4, -0.85, 2.5)), XR_O + Vector((0, -0.85, 2.45)), 30)
    cam_at(5, VN_O + Vector((5.6, 0.0, 0.6)), VN_O + Vector((-0.4, 0, 0.35)), 30)
    cam_at(6, RT_O + Vector((4.3, -3.0, 0.9)), RT_O + Vector((0, 0, 0.5)), 30)
    cam_at(7, Vector((6.8, -4.6, 1.6)), Vector((0, -0.6, 1.8)), 26)

    def track(sid, fn):
        c, fo = bpy.data.objects[f"CAM_S{sid:02d}"], bpy.data.objects[f"FOCUS_S{sid:02d}"]
        a, b = SR(sid)
        for f in range(a, b + 1):
            p, q, lens = fn(f, a, b)
            c.location = p
            c.keyframe_insert("location", frame=f)
            fo.location = q
            fo.keyframe_insert("location", frame=f)
            c.data.lens = lens
            c.data.keyframe_insert("lens", frame=f)

    headpos = {}
    for sid in (1, 3):
        a, b = SR(sid)
        for f in range(a, b + 1):
            scene.frame_set(f)
            headpos[f] = AN.bone_point(arm, "head", AN.GIRAFFE_HEAD_C)

    def cam1(f, a, b):
        t = (f - 1) / FPS
        e = ss((t - 1.9) / 2.0)
        aim = Vector((0, -0.8, 2.6)).lerp(Vector((0, -1.3, 1.0)), e)
        return Vector((3.9, -6.3, 2.0)).lerp(Vector((3.3, -5.6, 1.5)), ss(t / 4.4)), aim, 24 + 2 * e

    def cam2(f, a, b):
        e = ss((f - a) / (b - a))
        return Vector((4.4, -1.9, 1.25)).lerp(Vector((3.8, -1.75, 1.15)), e), Vector((0, -1.0, 1.05)), 24

    def cam3(f, a, b):
        h = headpos[f]
        return Vector((1.4, -5.4, 0.45)), h.lerp(Vector((0, -0.9, 2.4)), 0.35), 20

    def cam4(f, a, b):
        e = ss((f - a) / (b - a))
        return (XR_O + Vector((7.4, -1.05, 2.45)).lerp(Vector((6.8, -1.05, 2.42)), e),
                XR_O + Vector((0, -1.05, 2.4)), 30)

    def cam5(f, a, b):
        e = ss((f - a) / (b - a))
        return VN_O + Vector((5.6, 0.0, 0.6)).lerp(Vector((4.9, 0.1, 0.75)), e), VN_O + Vector((-0.4, 0, 0.35)), 30

    def cam6(f, a, b):
        e = ss((f - a) / (b - a))
        return RT_O + Vector((4.6, -3.3, 0.7)).lerp(Vector((3.9, -2.7, 0.6)), e), RT_O + Vector((0, 0, 0.75)), 28

    def cam7(f, a, b):
        e = ss((f - a) / (b - a))
        return (Vector((5.6, -4.2, 1.4)).lerp(Vector((10.0, -8.0, 2.3)), e),
                Vector((0, -0.7, 1.6)).lerp(Vector((-0.3, -0.4, 2.5)), e), 26 - 3 * e)

    for sid, fn in ((1, cam1), (2, cam2), (3, cam3), (4, cam4), (5, cam5), (6, cam6), (7, cam7)):
        track(sid, fn)
    for sid in SHOTS:
        bpy.data.objects[f"CAM_S{sid:02d}"].data.clip_end = 2000.0
    Cm = lambda sid: bpy.data.objects[f"CAM_S{sid:02d}"]  # noqa: E731
    A.add_shake(Cm(5), F(16.6), F(17.1), 0.012, 12, decay=4.0, seed=5)
    A.add_shake(Cm(2), F(7.1), F(8.0), 0.01, 5, decay=0.0, seed=2)

    scene.camera = Cm(1)
    os.makedirs(P.SCENES_DIR, exist_ok=True)
    out = os.path.join(P.SCENES_DIR, f"{PROJECT}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"[giraffe] saved {out} ({frame_end} frames)")


main()
