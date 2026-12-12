"""
"How Chameleons Change Color 😮" (original script and design).

    blender --background --python blender/projects/chameleon_color.py

Cast and places chosen for this story:
  * two panther-style chameleons (procedural, blender/animals.py) on mossy branches in a Madagascar rainforest:
    the green hero spots a rival, its turret eye swivels and its skin flushes orange with dark bands (1)
  * an imagined glowing paint tube squeezes orange paint onto its back (2), then vanishes and the camera pushes
    into the bare, bumpy skin (3)
  * cut-away block of chameleon skin: yellow pigment cells on top, cells packed with tiny crystals in a neat grid
    below (4); packed tight, the crystals bounce back blue light that turns green through the yellow layer (5);
    spread apart, they reflect orange and the surface turns orange (6)
  * back on the branches the orange hero stares down the rival, which darkens and backs away; slow pull-out (7)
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

PROJECT = "chameleon-color"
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


# ------------------------------------------------------------------ chameleon project
import animals as AN  # noqa: E402

FO_O = Vector((0.0, 0.0, 0.0))      # rainforest branch (real scale, metres): hero on a branch along Y, top z 0
SK_O = Vector((2000.0, 0.0, 0.0))   # cut-away skin block (4 m wide model)
RIVAL_Y = 0.10
RIVAL_Z = 0.14


def ss(u):
    return smooth01(u)


def bump01(u):
    return math.sin(math.pi * min(1.0, max(0.0, u)))


def leaf_mesh(name, length, width, fold=0.35, curl=0.25, segs=10):
    """A pointed leaf along +Y from the origin, folded along the midrib and curled down at the tip."""
    bm = bmesh.new()
    rows = []
    for i in range(segs + 1):
        u = i / segs
        w = width * math.sin(math.pi * u ** 0.8) * (1.0 - 0.15 * u)
        y = length * u
        zc = -curl * length * u * u
        row = []
        for j in (-1.0, -0.5, 0.0, 0.5, 1.0):
            x = j * w
            z = zc + abs(j) * w * fold
            row.append(bm.verts.new((x, y, z)))
        rows.append(row)
    for i in range(segs):
        for j in range(4):
            a, b, c, d = rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j]
            if len({a, b, c, d}) == 4:
                bm.faces.new((a, b, c, d))
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return me


def leaf_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    g = AN.NB(nt)
    b = nt.nodes["Principled BSDF"]
    oi = g.node("ShaderNodeObjectInfo")
    c = g.mix(oi.outputs["Random"], (0.06, 0.20, 0.03), (0.28, 0.45, 0.07))
    g.set(b.inputs["Base Color"], c)
    g.set(b.inputs["Roughness"], 0.45)
    P.set_input(b, ["Subsurface Weight", "Subsurface"], 0.15)
    P.set_input(b, ["Coat Weight", "Clearcoat"], 0.3)
    return m


def moss_bark(name):
    return ramp_mat(name, [(0.25, (0.10, 0.07, 0.045)), (0.45, (0.24, 0.17, 0.10)), (0.58, (0.20, 0.26, 0.08)),
                           (0.75, (0.12, 0.30, 0.06)), (0.9, (0.30, 0.24, 0.14))],
                    scale=40.0, detail=6.0, bump=0.6, bump_scale=120.0, rough=0.85)


def gobo_mat(name):
    """Canopy shadow-caster: opaque leafy blotches with gaps (invisible to the camera)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for x in list(nt.nodes):
        if x.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(x)
    g = AN.NB(nt)
    tc = g.node("ShaderNodeTexCoord")
    nz = g.node("ShaderNodeTexNoise", Scale=5.0, Detail=4.0)
    g.set(nz.inputs["Vector"], tc.outputs["Object"])
    holes = g.ramp01(nz.outputs["Fac"], 0.52, 0.56)
    tr = g.node("ShaderNodeBsdfTransparent")
    df = g.node("ShaderNodeBsdfDiffuse")
    g.set(df.inputs["Color"], (0.05, 0.12, 0.03))
    mx = g.node("ShaderNodeMixShader")
    g.set(mx.inputs[0], holes)
    g.set(mx.inputs[1], df.outputs[0])
    g.set(mx.inputs[2], tr.outputs[0])
    nt.links.new(mx.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def build_forest():
    col = new_col("FOREST")
    lights = P.get_collection("FO_LIGHTS", P.get_collection("LIGHTS"))
    rnd = random.Random(5)
    bark = moss_bark("FO_BARK")
    main = [Vector((0.0, -1.1, -0.06)), Vector((0.0, -0.5, -0.035)), Vector((0.0, 0.0, -0.03)),
            Vector((0.005, 0.45, -0.035)), Vector((0.03, 1.1, -0.09))]
    K.smooth_tube("FO_BRANCH", col, main, 0.03, bark)
    riv = [Vector((-1.2, RIVAL_Y + 0.05, RIVAL_Z - 0.07)), Vector((-0.6, RIVAL_Y + 0.01, RIVAL_Z - 0.03)),
           Vector((-0.16, RIVAL_Y, RIVAL_Z - 0.022)), Vector((-0.05, RIVAL_Y - 0.005, RIVAL_Z - 0.03))]
    K.smooth_tube("FO_BRANCH2", col, riv, 0.022, bark)
    twigs = []
    for i in range(9):
        y = rnd.uniform(-0.9, 0.9)
        if abs(y) < 0.25:
            continue
        a = rnd.choice((-1, 1))
        p0 = Vector((0.0, y, -0.03))
        p1 = p0 + Vector((a * rnd.uniform(0.15, 0.35), rnd.uniform(-0.1, 0.1), rnd.uniform(0.05, 0.25)))
        K.smooth_tube(f"FO_TWIG{i}", col, [p0, p0.lerp(p1, 0.5) + Vector((0, 0, 0.03)), p1], 0.008, bark)
        twigs.append(p1)
    lm = leaf_mat("FO_LEAF")
    meshes = [leaf_mesh(f"FO_LEAFME{i}", 1.0, 0.32 + 0.06 * i, fold=0.3, curl=0.2 + 0.05 * i) for i in range(4)]
    for me in meshes:
        me.materials.append(lm)

    def leaf(name, loc, size, yaw, pitch, roll=0.0):
        ob = link(bpy.data.objects.new(name, rnd.choice(meshes)), col)
        ob.location, ob.scale = loc, (size, size, size)
        ob.rotation_euler = (pitch, roll, yaw)
        return ob
    n = 0
    for p in twigs:
        for _ in range(6):
            leaf(f"FO_LEAF{n}", p + Vector((rnd.uniform(-0.04, 0.04), rnd.uniform(-0.04, 0.04), rnd.uniform(-0.02, 0.03))),
                 rnd.uniform(0.06, 0.12), rnd.uniform(0, math.tau), rnd.uniform(-0.4, 0.5), rnd.uniform(-0.3, 0.3))
            n += 1
    for _ in range(520):
        while True:
            x, y, z = rnd.uniform(-3.5, 3.5), rnd.uniform(-2.5, 4.0), rnd.uniform(-1.2, 1.8)
            d = Vector((x, y, z)).length
            if d > 0.6:
                break
        leaf(f"FO_LEAF{n}", Vector((x, y, z)), rnd.uniform(0.15, 0.45), rnd.uniform(0, math.tau), rnd.uniform(-0.6, 0.6),
             rnd.uniform(-0.5, 0.5))
        n += 1
    k = E.Kit(col, Vector((0, 0, 0)), 0.0)
    for i, (x, y, r, tilt) in enumerate(((-2.6, 3.4, 0.22, 0.08), (2.2, 4.4, 0.30, -0.12), (-4.0, -1.2, 0.25, 0.15),
                                         (-1.2, 5.6, 0.35, -0.05))):
        k.cyl(f"FO_TRUNK{i}", (x, y, 0.0), r, 9.0, bark, segs=24, rot=(tilt, tilt * 0.5, 0))
    for o in col.objects:
        if o.type == "CURVE":
            o.data.use_fill_caps = True
    sky_dome(col, FO_O, 30.0, horizon=(0.55, 0.72, 0.30), zenith=(0.85, 0.95, 0.65), below=(0.10, 0.20, 0.06),
             strength=1.1, name="FO")
    sun = bpy.data.lights.new("FO_SUN", "SUN")
    sun.energy = 4.5
    sun.color = (1.0, 0.92, 0.72)
    sun.angle = math.radians(2.0)
    so = link(bpy.data.objects.new("FO_SUN", sun), lights)
    so.rotation_euler = Vector((-0.55, 0.45, -1.0)).normalized().to_track_quat("-Z", "Y").to_euler()
    gm = gobo_mat("FO_GOBOM")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=2, y_segments=2, size=1.5)
    gobo = A.mesh_obj("FO_GOBO", col, bm, gm, smooth=False)
    gobo.location = (0.45, -0.35, 0.75)
    gobo.visible_camera = False
    gobo.visible_diffuse = False
    gobo.visible_glossy = False
    fill = A.area("FO_FILL", lights, Vector((0.6, -0.8, 0.4)), Vector((0, -0.05, 0.07)), 25, (0.85, 1.0, 0.8), 0.8)
    fill.visible_camera = False
    return {"col": col, "lights": [so, fill]}


def ghost_glow_mat(name, color=(1.0, 0.78, 0.38), strength=1.6, alpha=0.85):
    m = principled(name, color, rough=0.4, emit=strength, emit_color=color)
    P.set_input(m.node_tree.nodes["Principled BSDF"], ["Alpha"], alpha)
    return m


def build_paint(col):
    gm = AN.ghost_mat("FO_GHOST", (1.0, 0.82, 0.45), 2.0, blend=0.3, power=1.6)
    tube = empty("FO_TUBE", Vector((0.0, 0.035, 0.205)), col, 0.02)
    tube.rotation_euler = (math.radians(-35), 0, 0)
    k = E.Kit(col, Vector((0, 0, 0)), 0.0)
    parts = [k.cyl("FO_TUBEBODY", (0, 0, 0.03), 0.020, 0.085, gm, segs=32),
             k.box("FO_TUBECRIMP", (0, 0, 0.078), (0.046, 0.006, 0.014), gm, bevel=0.002),
             k.cyl("FO_TUBENECK", (0, 0, -0.018), 0.012, 0.014, gm, radius2=0.007, segs=24),
             k.cyl("FO_TUBENOZ", (0, 0, -0.03), 0.006, 0.012, gm, segs=20)]
    for p in parts:
        child(p, tube)
    paint = principled("FO_PAINT", (0.98, 0.36, 0.02), rough=0.12, coat=1.0, emit=0.25, emit_color=(1.0, 0.4, 0.05))
    blob = k.sphere("FO_BLOB", (0, 0, 0), 1.0, paint, subdiv=4)
    smear = k.sphere("FO_SMEAR", (0, 0, 0), 1.0, paint, subdiv=4, wobble=0.12)
    puff = k.sphere("FO_PUFF", (0, 0.0, 0.17), 1.0, soft_glow("FO_PUFFM", (1.0, 0.95, 0.85), 3.0), subdiv=3)
    return {"tube": tube, "tube_parts": parts, "blob": blob, "smear": smear, "puff": puff}


# ------------------------------------------------------------------ set: skin block (4-6)
def crystal_mesh(name, center, n=(5, 5, 4), step=(0.19, 0.19, 0.17), size=(0.11, 0.11, 0.032), spread=1.42):
    bm = bmesh.new()
    offs = []
    for i in range(n[0]):
        for j in range(n[1]):
            for kz in range(n[2]):
                o = Vector(((i - (n[0] - 1) / 2) * step[0], (j - (n[1] - 1) / 2) * step[1], (kz - (n[2] - 1) / 2) * step[2]))
                res = bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(o) @ Matrix.Diagonal((*size, 1.0)))
                offs.append((o, res["verts"]))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    order = []
    for o, vs in offs:
        for v in vs:
            order.append((v.index, o))
    bm.free()
    ob_center = center
    return me, order, spread, ob_center


def crystal_mat(name):
    m, nt = K.node_mat(name)
    g = AN.NB(nt)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Base Color"], (0.80, 0.90, 1.0, 1))
    P.set_input(b, ["Metallic"], 0.55)
    P.set_input(b, ["Roughness"], 0.12)
    tint = g.value("TINT", 0.0)
    glow = g.value("GLOW", 0.25)
    g.set(b.inputs["Emission Color"], g.mix(tint, (0.03, 0.30, 1.0), (1.0, 0.35, 0.02)))
    g.set(b.inputs["Emission Strength"], glow)
    return m


def surf_mat(name):
    m, nt = K.node_mat(name)
    g = AN.NB(nt)
    b = nt.nodes["Principled BSDF"]
    sv = g.value("SURF", 0.0)
    gl = g.value("SGLOW", 0.0)
    c = g.mix(sv, (0.22, 0.62, 0.14), (0.98, 0.40, 0.05))
    g.set(b.inputs["Base Color"], c)
    g.set(b.inputs["Emission Color"], c)
    g.set(b.inputs["Emission Strength"], gl)
    g.set(b.inputs["Roughness"], 0.35)
    P.set_input(b, ["Subsurface Weight", "Subsurface"], 0.2)
    P.set_input(b, ["Coat Weight", "Clearcoat"], 0.4)
    tc = g.node("ShaderNodeTexCoord")
    vb = g.node("ShaderNodeTexVoronoi", Scale=5.0)
    g.set(vb.inputs["Vector"], tc.outputs["Object"])
    bp = g.node("ShaderNodeBump", Strength=0.6)
    g.set(bp.inputs["Height"], g.ramp01(vb.outputs["Distance"], 0.5, 0.05))
    g.set(b.inputs["Normal"], bp.outputs["Normal"])
    return m


def build_skin():
    col = new_col("SKIN")
    lights = P.get_collection("SK_LIGHTS", P.get_collection("LIGHTS"))
    rnd = random.Random(14)
    k = E.Kit(col, SK_O, 0.0)
    dermis = principled("SK_DERMIS", (0.85, 0.52, 0.48), rough=0.5, sss=0.15)
    k.box("SK_DERMIS", (0, 0, -0.3), (4.0, 4.0, 0.6), dermis, bevel=0.02)
    mel = principled("SK_MEL", (0.16, 0.09, 0.05), rough=0.55)
    k.box("SK_MELLAYER", (0, 0, 0.2), (4.0, 4.0, 0.4), principled("SK_MELBASE", (0.45, 0.30, 0.22), rough=0.5), bevel=0.01)
    for i in range(5):
        for j in range(5):
            c = Vector((-1.6 + 0.8 * i + rnd.uniform(-0.1, 0.1), -1.6 + 0.8 * j + rnd.uniform(-0.1, 0.1), 0.22))
            k.sphere(f"SK_MELCELL{i}{j}", tuple(c), 0.22, mel, scale=(1.0, 1.0, 0.45), subdiv=3, wobble=0.15)
    # iridophore cells with crystal lattices
    envm = AN.ghost_mat("SK_CELLENV", (0.70, 0.88, 1.0), 0.7, blend=0.25, power=3.0)
    cmat = crystal_mat("SK_CRYSTAL")
    lattices = []
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            c = Vector((1.3 * i, 1.3 * j, 0.95))
            env = k.box(f"SK_CELL{i}{j}", tuple(c), (1.22, 1.22, 0.98), envm, bevel=0.12)
            me, order, spread, _ = crystal_mesh(f"SK_LATT{i}{j}", c)
            me.materials.append(cmat)
            ob = link(bpy.data.objects.new(f"SK_LATT{i}{j}", me), col)
            ob.location = SK_O + c
            ob.shape_key_add(name="Basis", from_mix=False)
            sk = ob.shape_key_add(name="spread", from_mix=False)
            for vi, o in order:
                sk.data[vi].co = me.vertices[vi].co + o * (spread - 1.0)
            lattices.append(ob)
    # yellow pigment cells
    yel = principled("SK_YELLOW", (0.95, 0.78, 0.08), rough=0.4, sss=0.2)
    k.box("SK_YELBASE", (0, 0, 1.56), (4.0, 4.0, 0.06), principled("SK_YELBASEM", (0.85, 0.70, 0.25), rough=0.5), bevel=0.01)
    for i in range(7):
        for j in range(7):
            c = (-1.7 + 0.567 * i, -1.7 + 0.567 * j, 1.76)
            k.sphere(f"SK_YEL{i}{j}", c, 0.30, yel, scale=(1.0, 1.0, 0.62), subdiv=3, wobble=0.06)
    sm = surf_mat("SK_SURF")
    k.box("SK_SURF", (0, 0, 2.0), (4.0, 4.0, 0.10), sm, bevel=0.02)
    # light beams
    beams = {}
    for nm, c in (("in", (1.0, 1.0, 1.0)), ("blue", (0.05, 0.30, 1.0)), ("green", (0.20, 1.0, 0.10)),
                  ("orange", (1.0, 0.35, 0.02)), ("in2", (1.0, 1.0, 1.0))):
        bmat = principled(f"SK_BEAMM_{nm}", c, rough=0.5, emit=10.0, emit_color=c)
        beams[nm] = capsule_unit(f"SK_BEAM_{nm}", col, 0.035, bmat)
    sky_dome(col, SK_O, 60.0, horizon=(0.05, 0.14, 0.18), zenith=(0.10, 0.26, 0.32), below=(0.02, 0.05, 0.07),
             strength=1.0, name="SK")
    key = A.area("SK_KEY", lights, SK_O + Vector((5, -6, 7)), SK_O + Vector((0, -0.5, 1.0)), 2600, (1.0, 0.96, 0.9), 6.0)
    fill = A.area("SK_FILL", lights, SK_O + Vector((-5, -5, 2)), SK_O + Vector((0, 0, 1)), 900, (0.75, 0.88, 1.0), 6.0)
    for lo in (key, fill):
        lo.visible_camera = False
    return {"col": col, "lights": [key, fill], "lattices": lattices, "cmat": cmat, "surf": sm, "beams": beams}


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
    T = {s["id"]: (s["start"], s["end"]) for s in DATA["shots"]}

    fo = build_forest()
    paint = build_paint(fo["col"])
    sk = build_skin()

    # ------------------------------------------------ the chameleons
    ccol = P.get_collection("CHAMS", P.get_collection("CHARACTERS"))
    hero = AN.build_chameleon(ccol, "HERO")
    rival_calm = {"base": (0.12, 0.45, 0.30), "band": (0.05, 0.28, 0.20), "stripe": (0.70, 0.85, 0.60),
                  "speck": (0.85, 0.75, 0.20), "belly": (0.50, 0.70, 0.50)}
    rival = AN.build_chameleon(ccol, "RIV", calm=rival_calm)
    rarm = rival["arm"]
    rarm.rotation_euler = (0, 0, math.radians(90))
    rarm.scale = (0.88, 0.88, 0.88)
    harm = hero["arm"]

    def hpose(t):
        sway = {"body": [("Y", 2.0 * math.sin(math.tau * 0.55 * t)), ("X", 1.2 * math.sin(math.tau * 0.4 * t + 1.0))]}
        if t < T[2][0]:
            look = ss((t - 1.05) / 0.5)
            disp = ss((t - 3.3) / 0.9)
            p = {"head": [("Z", -16.0 * look), ("X", -5.0 * disp)], "body": [("X", -3.0 * disp)],
                 "tail3": [("X", 12.0 * disp)]}
        elif t < T[4][0]:
            p = {"head": [("Z", -4.0 * math.sin(math.tau * 0.25 * t))]}
        else:
            p = {"head": [("Z", -16.0), ("X", -5.0)], "body": [("X", -3.0)], "tail3": [("X", 12.0 + 8.0 * ss((t - 27.0) / 1.5))]}
        return AN.add_pose(p, sway)

    def rpose(t):
        return {"body": [("Y", 1.5 * math.sin(math.tau * 0.5 * t + 2.0))],
                "head": [("Z", 6.0 * math.sin(math.tau * 0.2 * t))],
                "tail3": [("X", -10.0 * ss((t - 27.2) / 1.2))]}

    for sid in (1, 2, 3, 7):
        a, b = SR(sid)
        for f in sorted(set(range(a, b + 1, 2)) | {b}):
            t = (f - 1) / FPS
            AN.key_pose(harm, f, hpose(t))
            AN.key_pose(rarm, f, rpose(t))
            # rival walks in (1), backs away (7)
            if t < T[2][0]:
                rx = -0.40 + 0.18 * ss(t / 1.6)
            else:
                rx = -0.22 - 0.22 * ss((t - 27.9) / 2.6)
            bobz = 0.002 * abs(math.sin(math.tau * 1.4 * t)) * (1.0 if (t < 1.6 or 27.9 < t < 30.5) else 0.0)
            key_loc(rarm, f, Vector((rx, RIVAL_Y, RIVAL_Z + bobz)))
    # eyes
    for pv, sx in hero["eyes"]:
        AN.aim_eye(pv, sx, 1, 15, 0)
    L, R = (hero["eyes"][0], hero["eyes"][1])
    for sec, yaw, pitch in ((0.4, 30, 8), (0.9, 10, -5), (2.2, 35, 12), (3.4, 20, 0), (5.3, 25, 5), (6.4, 5, 15),
                            (8.3, 30, -6), (26.5, 10, 0), (28.5, 30, 10), (30.5, 0, -8)):
        AN.aim_eye(L[0], L[1], F(sec), yaw, pitch)
    for sec, yaw, pitch in ((0.5, 20, 0), (1.05, 20, 0), (1.3, -5, 4), (4.0, -8, 2), (5.3, 25, 10), (6.5, 40, 0),
                            (8.0, 15, -5), (26.5, -6, 3), (29.0, -14, 5)):
        AN.aim_eye(R[0], R[1], F(sec), yaw, pitch)
    for pv, sx in rival["eyes"]:
        AN.aim_eye(pv, sx, 1, 10, 0)
        AN.aim_eye(pv, sx, F(1.4), 25 if sx > 0 else 10, 0)
        AN.aim_eye(pv, sx, F(28.0), -20, -5)
    # colour
    hm, rm = hero["mat"], rival["mat"]
    kv = AN.key_value
    for sec, v in ((0.0, 0.0), (3.15, 0.0), (3.7, 0.55), (4.45, 1.0), (T[2][0] - 1 / FPS, 1.0), (T[2][0], 0.0),
                   (T[7][0] - 1 / FPS, 0.0), (T[7][0], 1.0)):
        kv(hm, "MOOD", F(sec), v)
    for sec, v in ((0.0, 0.15), (27.0, 0.15), (28.4, 0.0)):
        kv(rm, "MOOD", F(sec), v)
    for sec, v in ((0.0, 0.0), (27.0, 0.0), (28.6, 0.85)):
        kv(rm, "DARK", F(sec), v)

    # ------------------------------------------------ ghost paint tube (2, 3)
    tube, blob, smear, puff = paint["tube"], paint["blob"], paint["smear"], paint["puff"]
    key_loc(tube, 1, Vector((0.0, 0.035, 0.205)))
    for sec, sc in ((T[2][0], (0.0, 0.0, 0.0)), (5.35, (1.0, 1.0, 1.0)), (5.95, (1.0, 1.0, 1.0)), (6.8, (1.0, 0.45, 0.8)),
                    (7.95, (1.0, 0.45, 0.8)), (8.12, (0.0, 0.0, 0.0))):
        tube.scale = sc
        tube.keyframe_insert("scale", frame=F(sec))
    nozzle = Vector((0.0, 0.035, 0.205)) + Matrix.Rotation(math.radians(-35), 3, "X") @ Vector((0, 0, -0.037))
    back = Vector((0.0, 0.012, 0.126))
    for sec, loc, sc in ((T[2][0], nozzle, (0, 0, 0)), (6.0, nozzle, (0, 0, 0)), (6.5, nozzle + Vector((0, -0.005, -0.006)), (0.011,) * 3),
                         (6.85, back + Vector((0, 0, 0.006)), (0.012,) * 3), (7.05, back, (0.0,) * 3)):
        key_loc(blob, F(sec), loc)
        blob.scale = sc
        blob.keyframe_insert("scale", frame=F(sec))
    for sec, sc in ((T[2][0], (0, 0, 0)), (6.84, (0, 0, 0)), (7.05, (0.016, 0.02, 0.006)), (7.5, (0.022, 0.038, 0.007)),
                    (7.95, (0.022, 0.038, 0.007)), (8.12, (0.0, 0.0, 0.0))):
        key_loc(smear, F(sec), back + Vector((0.0, 0.0, -0.002)))
        smear.scale = sc
        smear.keyframe_insert("scale", frame=F(sec))
    pm = puff.data.materials[0]
    A.key_scale(puff, 1, 0.0)
    A.key_scale(puff, F(7.93), 0.0)
    A.key_scale(puff, F(8.0), 0.03)
    A.key_scale(puff, F(8.45), 0.09)
    key_fade(pm, 1, 1.0)
    key_fade(pm, F(8.0), 1.0)
    key_fade(pm, F(8.5), 0.0)

    # ------------------------------------------------ skin block: crystals, beams, colour (4-6)
    cm, sm = sk["cmat"], sk["surf"]
    for sec, v in ((0.0, 0.25), (12.45, 0.25), (12.7, 2.2), (13.2, 0.5), (14.2, 0.5), (14.45, 1.8), (14.9, 0.5), (16.9, 0.5), (17.2, 6.0), (18.4, 5.0), (19.5, 0.6),
                   (22.0, 0.5), (22.6, 1.5), (23.3, 0.6), (24.4, 0.6), (24.9, 5.0), (25.6, 3.5)):
        kv(cm, "GLOW", F(sec), v)
    for sec, v in ((0.0, 0.0), (24.3, 0.0), (25.0, 1.0)):
        kv(cm, "TINT", F(sec), v)
    for sec, v in ((0.0, 0.0), (24.8, 0.0), (25.7, 1.0)):
        kv(sm, "SURF", F(sec), v)
    for sec, v in ((0.0, 0.0), (19.5, 0.0), (20.0, 1.4), (20.84, 0.6), (24.8, 0.0), (25.4, 1.6), (26.2, 0.8)):
        kv(sm, "SGLOW", F(sec), v)
    for ob in sk["lattices"]:
        kb = ob.data.shape_keys.key_blocks["spread"]
        for sec, v in ((0.0, 0.0), (21.9, 0.0), (23.3, 1.0)):
            kb.value = v
            kb.keyframe_insert("value", frame=F(sec))
    Tg = SK_O + Vector((0.0, -1.3, 1.0))
    Ain = SK_O + Vector((-0.95, -1.55, 3.4))
    Bout = SK_O + Vector((0.95, -1.5, 3.4))
    Mid = Tg.lerp(Bout, (1.52 - 1.0) / (3.4 - 1.0))
    bm_ = sk["beams"]

    def grow(ob, a, b, t0, t1, frames):
        for f in frames:
            t = (f - 1) / FPS
            u = ss((t - t0) / (t1 - t0))
            if u <= 0.0:
                ob.scale = (0.0, 0.0, 0.0)
                ob.keyframe_insert("scale", frame=f)
                key_loc(ob, f, a)
                continue
            stretch_between(ob, f, a, a.lerp(b, u))
    f56 = list(range(SR(5)[0], SR(6)[1] + 1))
    f5 = list(range(SR(5)[0], SR(5)[1] + 1))
    f6 = list(range(SR(6)[0], SR(6)[1] + 1))
    grow(bm_["in"], Ain, Tg, 16.45, 16.95, f5)
    grow(bm_["blue"], Tg, Mid, 16.98, 17.35, f5)
    grow(bm_["green"], Mid, Bout, 18.55, 19.2, f5)
    grow(bm_["in2"], Ain, Tg, 21.05, 21.5, f6)
    grow(bm_["orange"], Tg, Bout, 24.25, 24.95, f6)
    for nm in ("in", "blue", "green"):
        for f in (SR(6)[0], SR(6)[1]):
            bm_[nm].scale = (0, 0, 0)
            bm_[nm].keyframe_insert("scale", frame=f)
    for nm in ("in2", "orange"):
        for f in (SR(4)[0], SR(5)[1]):
            bm_[nm].scale = (0, 0, 0)
            bm_[nm].keyframe_insert("scale", frame=f)
    _ = f56

    # ------------------------------------------------ visibility
    cobjs = [o for o in ccol.all_objects if o.type == "MESH"]
    pobjs = paint["tube_parts"] + [blob, smear, puff]
    key_vis([o for o in objs_in(fo["col"]) if o not in pobjs] + fo["lights"] + cobjs, ranges(1, 2, 3, 7), frame_end)
    key_vis(pobjs, ranges(2, 3), frame_end)
    key_vis(objs_in(sk["col"]) + sk["lights"], ranges(4, 5, 6), frame_end)

    # ------------------------------------------------ cameras
    cam_at(1, Vector((0.32, -0.46, 0.16)), Vector((-0.06, -0.05, 0.08)), 45, fstop=2.8)
    cam_at(2, Vector((0.42, -0.02, 0.13)), Vector((0.0, -0.01, 0.10)), 50, fstop=3.5)
    cam_at(3, Vector((0.30, -0.30, 0.14)), Vector((0.01, -0.02, 0.09)), 50, fstop=11.0)
    cam_at(4, SK_O + Vector((4.8, -5.4, 3.9)), SK_O + Vector((0, -0.4, 0.9)), 30)
    cam_at(5, SK_O + Vector((2.2, -3.4, 1.9)), SK_O + Vector((0.1, -1.3, 1.5)), 32)
    cam_at(6, SK_O + Vector((2.6, -3.9, 2.1)), SK_O + Vector((0.1, -1.2, 1.4)), 32)
    cam_at(7, Vector((0.30, -0.36, 0.12)), Vector((-0.08, -0.05, 0.08)), 40, fstop=4.0)

    def track(sid, fn):
        c, fo_ = bpy.data.objects[f"CAM_S{sid:02d}"], bpy.data.objects[f"FOCUS_S{sid:02d}"]
        a, b = SR(sid)
        for f in range(a, b + 1):
            p, q, lens = fn(f, a, b)
            c.location = p
            c.keyframe_insert("location", frame=f)
            fo_.location = q
            fo_.keyframe_insert("location", frame=f)
            c.data.lens = lens
            c.data.keyframe_insert("lens", frame=f)

    def lin(p0, p1, q0, q1, l0, l1, ease=True):
        def fn(f, a, b):
            e = ss((f - a) / (b - a)) if ease else (f - a) / (b - a)
            return Vector(p0).lerp(Vector(p1), e), Vector(q0).lerp(Vector(q1), e), l0 + (l1 - l0) * e
        return fn
    track(1, lin((0.32, -0.46, 0.16), (0.26, -0.40, 0.14), (-0.06, -0.05, 0.08), (-0.05, -0.06, 0.085), 45, 47))
    track(2, lin((0.42, -0.02, 0.13), (0.37, -0.01, 0.14), (0.0, -0.01, 0.10), (0.0, 0.005, 0.11), 50, 52))
    track(3, lin((0.30, -0.30, 0.14), (0.15, -0.11, 0.12), (0.01, -0.02, 0.09), (0.015, 0.0, 0.085), 50, 55))
    track(4, lin(SK_O + Vector((4.8, -5.4, 3.9)), SK_O + Vector((3.2, -3.8, 2.7)), SK_O + Vector((0, -0.4, 0.9)),
                 SK_O + Vector((0.1, -0.9, 1.1)), 30, 32))
    track(5, lin(SK_O + Vector((2.2, -3.4, 1.9)), SK_O + Vector((2.0, -3.1, 1.85)), SK_O + Vector((0.1, -1.3, 1.5)),
                 SK_O + Vector((0.1, -1.3, 1.6)), 32, 33))
    track(6, lin(SK_O + Vector((2.6, -3.9, 2.1)), SK_O + Vector((2.4, -3.6, 2.0)), SK_O + Vector((0.1, -1.2, 1.4)),
                 SK_O + Vector((0.1, -1.25, 1.55)), 32, 32))
    track(7, lin((0.30, -0.36, 0.12), (0.72, -0.85, 0.30), (-0.08, -0.05, 0.08), (-0.12, -0.03, 0.08), 40, 34))
    for sid in SHOTS:
        cam = bpy.data.objects[f"CAM_S{sid:02d}"]
        cam.data.clip_start = 0.005
        cam.data.clip_end = 500.0

    scene.camera = bpy.data.objects["CAM_S01"]
    os.makedirs(P.SCENES_DIR, exist_ok=True)
    out = os.path.join(P.SCENES_DIR, f"{PROJECT}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"[cham] saved {out} ({frame_end} frames)")


main()
