"""
"Why You Get Goosebumps 😳" (original script and design).

    blender --background --python blender/projects/goosebumps.py

Cast and places chosen for this story:
  * Aiko (early 20s) steps out onto her snowy apartment balcony at sunrise in her workout clothes (1), shivers
    with her arms wrapped round herself (3), and at the end watches the sunrise over the snowy city while the
    camera pulls away (10, soft ending)
  * macro on her forearm skin: goosebumps pop up (2), the fine hairs rise (4)
  * skin cross-section: hair follicles with their arrector muscles (5), a nerve signal, the muscles squeeze (6),
    each hair is yanked upright and the skin rises into a bump (7)
  * thick animal fur in cross-section trapping a glowing layer of warm air (8)
  * a porcupine in a snowy pine forest at sunrise raising its quills (9)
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

PROJECT = "goosebumps"
DATA = json.load(open(os.path.join(P.PROJECTS_DIR, PROJECT, "shots.json"), encoding="utf-8"))
FPS = DATA["fps"]
SHOTS = {s["id"]: s for s in DATA["shots"]}
SR = lambda sid: P.shot_frames(SHOTS[sid], FPS)  # noqa: E731
F = lambda sec: round(sec * FPS) + 1  # noqa: E731
RNG = random.Random(77)
MOVES = {}

BAL_O = Vector((0.0, 0.0, 0.0))        # balcony floor at z 0, building wall at y 0, the city toward -Y
SURF_O = Vector((3000.0, 0.0, 0.0))    # skin surface macro (1 unit ~ 1 mm)
XS_O = Vector((3100.0, 0.0, 0.0))      # skin cross-section, cut face at y 0
FUR_O = Vector((3200.0, 0.0, 0.0))     # fur cross-section
POR_O = Vector((6000.0, 0.0, 0.0))     # pine forest, porcupine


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


# ------------------------------------------------------------------ set: snowy balcony at sunrise
def build_balcony():
    col = new_col("BALCONY")
    lights = P.get_collection("BAL_LIGHTS", P.get_collection("LIGHTS"))
    k = E.Kit(col, BAL_O, 0.0)
    concrete = E.mat_plain("BAL_CONCRETE", (0.62, 0.60, 0.58), rough=0.85, grain=0.08, bump=0.12)
    render_m = E.mat_plain("BAL_RENDER", (0.80, 0.74, 0.66), rough=0.9, grain=0.05, bump=0.08)
    metal = principled("BAL_RAIL", (0.12, 0.12, 0.13), rough=0.35, metal=0.9)
    frame_m = principled("BAL_FRAME", (0.85, 0.85, 0.84), rough=0.35)
    glass = principled("BAL_GLASS", (0.85, 0.9, 0.95), rough=0.03)
    P.set_input(glass.node_tree.nodes["Principled BSDF"], ["Transmission Weight", "Transmission"], 1.0)
    P.set_input(glass.node_tree.nodes["Principled BSDF"], ["IOR"], 1.04)
    snow = snow_mat("BAL_SNOW")
    warm = emit_mat("BAL_LAMP", (1.0, 0.75, 0.45), 6.0)
    wall_in = E.mat_plain("ROOM_WALL", (0.85, 0.80, 0.72), rough=0.9)
    wood = E.mat_wood("ROOM_FLOOR", (0.45, 0.30, 0.18))
    sofa = E.mat_fabric("ROOM_SOFA", (0.30, 0.38, 0.42))
    out = []
    # facade with the door opening (x -0.45..0.45) and the fixed pane (0.45..1.35)
    k.box("BAL_WALL_L", (-4.25, 0.15, 5.5), (7.6, 0.3, 12.0), render_m, bevel=0)
    k.box("BAL_WALL_R", (4.75, 0.15, 5.5), (6.7, 0.3, 12.0), render_m, bevel=0)
    k.box("BAL_WALL_TOP", (0.45, 0.15, 6.8), (1.9, 0.3, 9.4), render_m, bevel=0)
    for lvl in (1, 2):
        z = 3.2 * lvl
        k.box(f"UP_SLAB_{lvl}", (0.3, -0.85, z - 0.1), (3.4, 1.7, 0.2), concrete, bevel=0.01)
        k.box(f"UP_SNOW_{lvl}", (0.3, -0.85, z + 0.01), (3.36, 1.66, 0.04), snow, bevel=0.01)
        k.box(f"UP_RAIL_{lvl}", (0.3, -1.66, z + 1.0), (3.4, 0.06, 0.05), metal, bevel=0.01)
        k.box(f"UP_RAILSNOW_{lvl}", (0.3, -1.66, z + 1.045), (3.36, 0.07, 0.04), snow, bevel=0.015)
        k.box(f"UP_GLASS_{lvl}", (0.3, -1.66, z + 0.5), (3.3, 0.02, 0.95), glass, bevel=0)
        k.box(f"UP_DOOR_{lvl}", (0.45, 0.01, z + 1.06), (1.85, 0.04, 2.1), window_grid(f"UP_WIN_{lvl}", density=0.6,
              cell=(0.9, 2.1), wall=(0.85, 0.85, 0.84)), bevel=0)
    for sx in (-4.5, 5.2):
        for lvl in (0, 1, 2):
            k.box(f"SIDE_WIN_{sx}_{lvl}", (sx, -0.01, 3.2 * lvl + 1.3), (1.4, 0.04, 1.5),
                  window_grid(f"SIDE_WIN_{sx}_{lvl}", density=0.5, cell=(1.4, 1.5)), bevel=0)
    k.box("BAL_WALL_BOT", (0.45, 0.15, -0.4), (1.9, 0.3, 0.8), render_m, bevel=0)
    for x, w in ((-0.47, 0.04), (1.37, 0.04), (0.45, 0.05)):
        k.box(f"BAL_DOORFRAME_{x}", (x, 0.02, 1.06), (w, 0.08, 2.12), frame_m, bevel=0.004)
    k.box("BAL_DOORHEAD", (0.45, 0.02, 2.13), (1.9, 0.08, 0.05), frame_m, bevel=0.004)
    k.box("BAL_FIXED_PANE", (0.9, 0.06, 1.06), (0.86, 0.015, 2.06), glass, bevel=0)
    door = k.box("BAL_DOOR", (0.0, 0.0, 1.06), (0.84, 0.012, 2.0), glass, bevel=0)
    for nm, c, sz in (("L", (-0.43, 0, 1.06), (0.05, 0.045, 2.1)), ("R", (0.43, 0, 1.06), (0.05, 0.045, 2.1)),
                      ("T", (0, 0, 2.09), (0.9, 0.045, 0.05)), ("B", (0, 0, 0.04), (0.9, 0.045, 0.07))):
        bar = k.box(f"BAL_DOORBAR_{nm}", c, sz, frame_m, bevel=0.004)
        parent_keep(bar, door)
    # room behind (warm)
    k.box("ROOM_FLOOR", (0, 2.3, -0.02), (6.0, 4.4, 0.04), wood, bevel=0)
    k.box("ROOM_BACK", (0, 4.5, 1.5), (6.0, 0.1, 3.2), wall_in, bevel=0)
    k.box("ROOM_CEIL", (0, 2.3, 2.9), (6.0, 4.4, 0.1), wall_in, bevel=0)
    for x in (-3.0, 3.0):
        k.box(f"ROOM_SIDE_{x}", (x, 2.3, 1.5), (0.1, 4.4, 3.2), wall_in, bevel=0)
    k.box("ROOM_SOFA", (-1.2, 3.6, 0.35), (2.0, 0.9, 0.7), sofa, bevel=0.06)
    k.cyl("ROOM_LAMP", (1.2, 3.2, 2.6), 0.22, 0.25, warm)
    # balcony slab, snow, railing, planter
    k.box("BAL_SLAB", (0.3, -0.85, -0.1), (3.4, 1.7, 0.2), concrete, bevel=0.01)
    sg = k.sphere("BAL_SNOWLAYER", (0.3, -0.85, 0.0), 1.0, snow, scale=(1.68, 0.84, 0.04), subdiv=5, wobble=0.015)
    out.append(sg)
    for i, x in enumerate([-1.35 + 0.11 * n for n in range(31)]):
        k.box(f"BAL_BAR_{i}", (x, -1.66, 0.5), (0.018, 0.018, 0.95), metal, bevel=0)
    k.box("BAL_TOPRAIL", (0.3, -1.66, 1.0), (3.4, 0.06, 0.05), metal, bevel=0.01)
    k.box("BAL_RAILSNOW", (0.3, -1.66, 1.045), (3.36, 0.07, 0.04), snow, bevel=0.015)
    for sx in (-1.4, 2.0):
        k.box(f"BAL_SIDEWALL_{sx}", (sx, -0.85, 0.55), (0.1, 1.7, 1.1), concrete, bevel=0.01)
        k.box(f"BAL_SIDESNOW_{sx}", (sx, -0.85, 1.12), (0.12, 1.66, 0.05), snow, bevel=0.015)
    k.box("BAL_PLANTER", (1.55, -1.25, 0.22), (0.5, 0.35, 0.44), E.mat_plain("BAL_POT", (0.35, 0.22, 0.16)), bevel=0.02)
    k.box("BAL_PLANTER_SNOW", (1.55, -1.25, 0.46), (0.48, 0.33, 0.06), snow, bevel=0.02)
    # the street far below and the buildings opposite
    k.box("CITY_STREET", (0, -18, -12.1), (120, 40, 0.2), snow, bevel=0)
    k.box("BAL_BUILDING", (0.3, 1.0, -6.0), (14.0, 2.0, 12.0), render_m, bevel=0)
    facade = window_grid("CITY_FACADE", wall=(0.58, 0.52, 0.48), density=0.3)
    rnd = random.Random(3)
    for i in range(18):
        x = -55 + i * 6.5 + rnd.uniform(-1, 1)
        h = rnd.uniform(6, 18)
        w = rnd.uniform(5, 7)
        y = -30 - rnd.uniform(0, 8)
        k.box(f"CITY_B_{i}", (x, y, -12 + h / 2), (w, 6, h), facade, bevel=0)
        k.box(f"CITY_ROOF_{i}", (x, y, -12 + h + 0.15), (w + 0.2, 6.2, 0.3), snow, bevel=0)
    for i in range(14):
        x = -60 + i * 9 + rnd.uniform(-2, 2)
        h = rnd.uniform(14, 34)
        k.box(f"CITY_FAR_{i}", (x, -75 - rnd.uniform(0, 30), -12 + h / 2), (8, 8, h), facade, bevel=0)
        k.box(f"CITY_FARROOF_{i}", (x, -75 - rnd.uniform(0, 0), -12 + h + 0.15), (0.1, 0.1, 0.1), snow, bevel=0)
    sky = sky_dome(col, BAL_O, 600.0, horizon=(1.0, 0.58, 0.36), zenith=(0.30, 0.48, 0.82),
                   below=(0.80, 0.66, 0.60), strength=1.4, name="BAL")
    sun_dir = Vector((-0.55, -0.80, 0.10)).normalized()
    sun_glow = k.sphere("BAL_SUNDISC", tuple(sun_dir * 480), 1.0, soft_glow("BAL_SUNDISC", (1.0, 0.78, 0.5), 12.0), subdiv=3)
    sun_glow.scale = (45, 45, 45)
    sun_halo = k.sphere("BAL_SUNHALO", tuple(sun_dir * 470), 1.0, soft_glow("BAL_SUNHALO", (1.0, 0.55, 0.35), 1.6), subdiv=3)
    sun_halo.scale = (170, 170, 170)
    flake_m = principled("FLAKE", (1, 1, 1), rough=0.6, emit=0.4, emit_color=(1.0, 0.95, 0.92))
    flakes = snowfall("SNOWFALL", col, BAL_O + Vector((0.3, -6.0, -12.0)), (16, 14, 56), 4200, flake_m, flake=0.014)
    sn = A.area("BAL_SUNKEY", lights, BAL_O + Vector((-14, -18, 6)), BAL_O + Vector((0, -0.8, 1.0)), 9000,
                (1.0, 0.72, 0.5), 6.0)
    sd = bpy.data.lights.new("BAL_SUN", "SUN")
    sd.energy, sd.color, sd.angle = 2.2, (1.0, 0.70, 0.48), math.radians(2)
    sun = link(bpy.data.objects.new("BAL_SUN", sd), lights)
    sun.rotation_euler = Vector((0.55, 0.75, -0.3)).to_track_quat("-Z", "Y").to_euler()
    room = A.area("BAL_ROOM", lights, BAL_O + Vector((0.5, 2.0, 2.7)), BAL_O + Vector((0.5, 1.5, 0)), 220,
                  (1.0, 0.78, 0.55), 2.0)
    fill = A.area("BAL_FILL", lights, BAL_O + Vector((1.5, -3.5, 1.6)), BAL_O + Vector((0, -0.8, 1.3)), 60,
                  (0.75, 0.85, 1.0), 1.5)
    for lo in (sn, fill):
        lo.visible_camera = False
    return {"col": col, "door": door, "flakes": flakes, "lights": [sn, sun, room, fill], "sky": sky}


# ------------------------------------------------------------------ set: skin surface macro (2, 4)
def build_surface():
    col = new_col("SURFACE")
    lights = P.get_collection("SURF_LIGHTS", P.get_collection("LIGHTS"))
    rnd = random.Random(11)
    pts = []
    sp = 0.7
    for i in range(-11, 12):
        for j in range(-11, 12):
            pts.append((i * sp + rnd.uniform(-0.22, 0.22), j * sp + rnd.uniform(-0.22, 0.22), rnd.randint(0, 3)))
    groups = {g: [(x, y, 0.2, 0.085) for x, y, gg in pts if gg == g] for g in range(4)}
    skin = skin_surface_mat("SURF_SKIN")
    patch = skin_block("SURF_PATCH", col, -8.0, 8.0, -8.0, 8.0, -1.0, 240, 240, skin, groups)
    patch.location = SURF_O
    hair_m = banded_mat("SURF_HAIR", [(0.0, (0.28, 0.18, 0.11)), (1.0, (0.62, 0.50, 0.36))], rough=0.4)
    items = []
    for x, y, g in pts:
        az = math.radians(rnd.uniform(-25, 25))
        flat = Vector((math.cos(az), math.sin(az), 0.0))
        d0 = (flat + Vector((0, 0, 0.18))).normalized()
        d1 = (flat * 0.3 + Vector((0, 0, 1.0))).normalized()
        items.append((Vector((x, y, 0.0)), d0, d1, rnd.uniform(0.7, 1.0), 0.018, (g, 0.085)))
    hairs = strands("SURF_HAIRS", col, items, hair_m, sides=4, segs=5)
    hairs.location = SURF_O
    sky = sky_dome(col, SURF_O, 60.0, horizon=(0.55, 0.42, 0.36), zenith=(0.12, 0.12, 0.16),
                   below=(0.3, 0.22, 0.2), strength=0.6, name="SURF")
    key = A.area("SURF_KEY", lights, SURF_O + Vector((-9, -4, 2.2)), SURF_O, 1400, (1.0, 0.78, 0.6), 3.0)
    rim = A.area("SURF_RIM", lights, SURF_O + Vector((5, 9, 2.5)), SURF_O, 900, (0.7, 0.8, 1.0), 4.0)
    for lo in (key, rim):
        lo.visible_camera = False
    return {"col": col, "patch": patch, "hairs": hairs, "lights": [key, rim], "groups": list(groups)}


# ------------------------------------------------------------------ set: skin cross-section (5, 6, 7)
FOLL_X = (-1.6, 0.0, 1.6)
A_REST, A_UP = 40.0, 84.0        # hair angle above the surface (deg), at rest and pulled upright
FOLL_LEN, HAIR_OUT = 2.0, 2.4
BUMP_H, BUMP_R = 0.3, 0.6


def dir_deg(a):
    return Vector((math.cos(math.radians(a)), 0, math.sin(math.radians(a))))


def build_section():
    col = new_col("SECTION")
    lights = P.get_collection("XS_LIGHTS", P.get_collection("LIGHTS"))
    tissue = tissue_mat("XS_TISSUE")
    groups = {"all": [(x, 0.0, BUMP_R, BUMP_H) for x in FOLL_X]}
    block = skin_block("XS_BLOCK", col, -3.4, 3.4, 0.0, 2.5, -6.0, 220, 40, tissue, groups)
    block.location = XS_O
    sheath_m = principled("XS_SHEATH", (0.96, 0.78, 0.66), rough=0.5, sss=0.2)
    bulb_m = principled("XS_BULB", (0.85, 0.45, 0.42), rough=0.5, sss=0.2)
    gland_m = principled("XS_GLAND", (1.0, 0.86, 0.45), rough=0.4, sss=0.2)
    hair_m = principled("XS_HAIR", (0.10, 0.06, 0.04), rough=0.35)
    muscle_m = principled("XS_MUSCLE", (0.72, 0.16, 0.14), rough=0.45, emit=0.001, emit_color=(1.0, 0.25, 0.12))
    nerve_m = principled("XS_NERVE", (1.0, 0.85, 0.30), rough=0.4, emit=0.2, emit_color=(1.0, 0.85, 0.3))
    art_m = principled("XS_ARTERY", (0.75, 0.08, 0.08), rough=0.4)
    vein_m = principled("XS_VEIN", (0.20, 0.25, 0.65), rough=0.4)
    pulse_m = soft_glow("XS_PULSE", (1.0, 0.9, 0.45), 14.0)
    folls = []
    k = E.Kit(col, XS_O, 0.0)
    for i, x in enumerate(FOLL_X):
        pivot = empty(f"XS_PIVOT_{i}", XS_O + Vector((x, 0, 0)), col, 0.1)
        din = dir_deg(A_REST + 180)
        p0 = XS_O + Vector((x, 0, 0))
        parts = [K.smooth_tube(f"XS_SHEATH_{i}", col, [p0 + din * 0.02, p0 + din * FOLL_LEN * 0.5, p0 + din * FOLL_LEN],
                               0.15, sheath_m),
                 k.sphere(f"XS_BULB_{i}", tuple(Vector((x, 0, 0)) + din * FOLL_LEN), 0.24, bulb_m, scale=(1, 1, 1.0)),
                 K.smooth_tube(f"XS_HAIR_{i}", col, [p0 + din * (FOLL_LEN * 0.95), p0, p0 + dir_deg(A_REST) * HAIR_OUT],
                               0.05, hair_m)]
        gl_c = Vector((x, 0, 0)) + din * 0.75 + Vector((-0.2, 0, 0.18))
        parts.append(k.sphere(f"XS_GLAND_{i}", tuple(gl_c), 0.2, gland_m, scale=(1.2, 1, 0.8), wobble=0.04))
        for ob in parts:
            parent_keep(ob, pivot)
        muscle = capsule_unit(f"XS_MUSCLE_{i}", col, 0.09, muscle_m)
        anchor = XS_O + Vector((x + 0.62, 0, -0.22))
        bulge_rest = din * (FOLL_LEN * 0.55)
        nerve_pts = [XS_O + Vector((x + 1.25, 0, -2.4)), XS_O + Vector((x + 1.05, 0, -1.4)),
                     XS_O + Vector((x + 0.62, 0, -0.8)), XS_O + Vector((x + 0.15, 0, -0.62))]
        nerve = K.smooth_tube(f"XS_NERVE_{i}", col, nerve_pts, 0.035, nerve_m)
        pulse = k.sphere(f"XS_PULSE_{i}", (0, 0, 0), 1.0, pulse_m, subdiv=2)
        pulse.scale = (0, 0, 0)
        folls.append({"pivot": pivot, "muscle": muscle, "anchor": anchor, "bulge": bulge_rest, "x": x,
                      "nerve": nerve_pts, "pulse": pulse})
    # blood vessels in the deep dermis
    for name, z, m in (("XS_ARTERY", -2.15, art_m), ("XS_VEIN", -2.38, vein_m)):
        pts = [XS_O + Vector((-3.5 + 0.5 * i, 0.0, z + 0.06 * math.sin(i * 1.3))) for i in range(15)]
        K.smooth_tube(name, col, pts, 0.07, m)
    sky = sky_dome(col, XS_O, 60.0, horizon=(0.55, 0.72, 0.92), zenith=(0.12, 0.22, 0.42),
                   below=(0.2, 0.2, 0.25), strength=0.9, name="XS")
    key = A.area("XS_KEY", lights, XS_O + Vector((-4, -9, 5)), XS_O + Vector((0, 0, -1.5)), 2600, (1.0, 0.95, 0.9), 6.0)
    fill = A.area("XS_FILL", lights, XS_O + Vector((6, -6, -2)), XS_O + Vector((0, 0, -2)), 900, (0.8, 0.88, 1.0), 4.0)
    for lo in (key, fill):
        lo.visible_camera = False
    return {"col": col, "block": block, "folls": folls, "muscle_m": muscle_m, "lights": [key, fill]}


# ------------------------------------------------------------------ set: fur cross-section (8)
def build_fur():
    col = new_col("FUR")
    lights = P.get_collection("FUR_LIGHTS", P.get_collection("LIGHTS"))
    tissue = tissue_mat("FUR_TISSUE", epi=(0.62, 0.52, 0.50), dermis=(0.78, 0.50, 0.50), fat=(0.95, 0.82, 0.55))
    rnd = random.Random(21)
    roots = []
    for j in range(7):
        y = 0.05 + j * 0.32
        for i in range(34):
            roots.append((-3.2 + i * 0.19 + rnd.uniform(-0.06, 0.06), y + rnd.uniform(-0.05, 0.05)))
    block = skin_block("FUR_BLOCK", col, -3.4, 3.4, 0.0, 2.5, -6.0, 160, 30, tissue,
                       {"all": [(x, y, 0.14, 0.08) for x, y in roots]})
    block.location = FUR_O
    fur_m = banded_mat("FUR_HAIR", [(0.0, (0.10, 0.06, 0.04)), (0.55, (0.36, 0.22, 0.12)), (1.0, (0.80, 0.66, 0.48))],
                       rough=0.45)
    items = []
    for x, y in roots:
        lean = Vector((1.0, rnd.uniform(-0.15, 0.15), 0.0))
        d0 = (lean + Vector((0, 0, 0.22))).normalized()
        d1 = (lean * 0.28 + Vector((rnd.uniform(-0.1, 0.1), 0, 1.0))).normalized()
        items.append((FUR_O + Vector((x, y, 0.0)), d0, d1, rnd.uniform(1.9, 2.4), 0.035, ("all", 0.08)))
    fur = strands("FUR_HAIRS", col, items, fur_m, sides=5, segs=6)
    warm_m = soft_glow("FUR_WARM", (1.0, 0.45, 0.12), 2.2)
    warm = E.Kit(col, FUR_O, 0.0).sphere("FUR_WARM", (0, 1.2, 0.0), 1.0, warm_m, subdiv=4)
    warm.scale = (4.0, 1.6, 0.0)
    cold_m = soft_glow("FUR_COLD", (0.35, 0.65, 1.0), 1.0)
    cold = E.Kit(col, FUR_O, 0.0).sphere("FUR_COLD", (0, 1.2, 4.2), 1.0, cold_m, subdiv=4)
    cold.scale = (5.0, 2.0, 1.6)
    sky = sky_dome(col, FUR_O, 60.0, horizon=(0.45, 0.62, 0.85), zenith=(0.10, 0.18, 0.36),
                   below=(0.2, 0.2, 0.25), strength=0.9, name="FUR")
    key = A.area("FUR_KEY", lights, FUR_O + Vector((-5, -8, 6)), FUR_O + Vector((0, 0.5, 0)), 2600, (1.0, 0.92, 0.85), 6.0)
    rim = A.area("FUR_RIM", lights, FUR_O + Vector((4, 6, 5)), FUR_O + Vector((0, 0.5, 1)), 1500, (0.7, 0.85, 1.0), 4.0)
    for lo in (key, rim):
        lo.visible_camera = False
    return {"col": col, "block": block, "fur": fur, "warm": warm, "warm_m": warm_m, "cold": cold,
            "lights": [key, rim]}


# ------------------------------------------------------------------ set: snowy pine forest + porcupine (9)
def build_forest():
    col = new_col("FOREST")
    lights = P.get_collection("POR_LIGHTS", P.get_collection("LIGHTS"))
    k = E.Kit(col, POR_O, 0.0)
    snow = snow_mat("POR_SNOW")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=200, y_segments=200, size=60.0)
    for v in bm.verts:
        x, y = v.co.x, v.co.y
        v.co.z = 0.12 * math.sin(x * 0.7) * math.cos(y * 0.5) + 0.05 * math.sin(x * 2.3 + y * 1.7)
        if x * x + y * y < 1.2:
            v.co.z *= 0.2
    ground = A.mesh_obj("POR_GROUND", col, bm, snow, smooth=True)
    ground.location = POR_O
    needles = snow_capped("POR_NEEDLES", (0.06, 0.16, 0.10))
    bark = E.mat_plain("POR_BARK", (0.20, 0.13, 0.08), rough=0.9, bump=0.3)
    rnd = random.Random(8)
    for i in range(70):
        a = rnd.uniform(0, math.tau)
        d = rnd.uniform(3.5, 40)
        x, y = math.cos(a) * d, math.sin(a) * d
        if y < -1.0 and abs(x) < 3.0:
            continue
        h = rnd.uniform(5, 12)
        k.cyl(f"POR_TRUNK_{i}", (x, y, h * 0.2), 0.12 * h / 8, h * 0.4, bark)
        for t in range(4):
            z = h * (0.22 + 0.2 * t)
            r = h * 0.28 * (1 - t * 0.2)
            k.cyl(f"POR_TIER_{i}_{t}", (x, y, z + h * 0.12), r, h * 0.3, needles, radius2=0.02, segs=12)
    for i in range(10):
        a = rnd.uniform(0, math.tau)
        d = rnd.uniform(1.2, 6)
        k.sphere(f"POR_ROCK_{i}", (math.cos(a) * d, math.sin(a) * d + 1.5, 0.0), rnd.uniform(0.12, 0.35), snow,
                 scale=(1.3, 1, 0.6), wobble=0.04)
    sky = sky_dome(col, POR_O, 400.0, horizon=(1.0, 0.62, 0.45), zenith=(0.30, 0.45, 0.75),
                   below=(0.7, 0.62, 0.62), strength=1.0, name="POR")
    sd = bpy.data.lights.new("POR_SUN", "SUN")
    sd.energy, sd.color, sd.angle = 3.0, (1.0, 0.66, 0.42), math.radians(2)
    sun = link(bpy.data.objects.new("POR_SUN", sd), lights)
    sun.rotation_euler = Vector((-0.7, -0.55, -0.35)).to_track_quat("-Z", "Y").to_euler()
    fill = A.area("POR_FILL", lights, POR_O + Vector((-1.5, -2.5, 1.2)), POR_O + Vector((0, 0, 0.3)), 120,
                  (0.75, 0.85, 1.0), 1.5)
    fill.visible_camera = False

    # the porcupine (faces -Y)
    root = empty("POR_ROOT", POR_O, col, 0.2)
    fur = E.mat_plain("POR_FUR", (0.09, 0.06, 0.04), rough=0.8, bump=0.4)
    face = E.mat_plain("POR_FACE", (0.16, 0.11, 0.08), rough=0.75, bump=0.2)
    black = principled("POR_EYE", (0.005, 0.005, 0.005), rough=0.05)
    nose = principled("POR_NOSE", (0.03, 0.02, 0.02), rough=0.25)
    pk = E.Kit(col, POR_O, 0.0)
    BC, AX = Vector((0, 0.05, 0.27)), Vector((0.27, 0.42, 0.24))
    body = [pk.sphere("POR_BODY", tuple(BC), 1.0, fur, scale=tuple(AX), subdiv=4, wobble=0.0),
            pk.sphere("POR_HEAD", (0, -0.38, 0.24), 0.13, face, scale=(1, 1.1, 0.95), subdiv=4),
            pk.sphere("POR_SNOUT", (0, -0.49, 0.21), 0.07, face, scale=(1, 1.3, 0.85), subdiv=3),
            pk.sphere("POR_NOSE", (0, -0.575, 0.225), 0.028, nose, scale=(1.2, 0.8, 0.9), subdiv=3)]
    for sx in (-1, 1):
        body += [pk.sphere(f"POR_EYE_{sx}", (sx * 0.068, -0.46, 0.285), 0.019, black, subdiv=3),
                 pk.sphere(f"POR_EAR_{sx}", (sx * 0.1, -0.35, 0.33), 0.03, face, scale=(1, 0.6, 1), subdiv=2)]
        for fy in (-0.22, 0.25):
            body.append(pk.sphere(f"POR_FOOT_{sx}{fy}", (sx * 0.16, fy, 0.05), 0.06, face, scale=(1, 1.5, 0.7), subdiv=2))
    quill_m = banded_mat("POR_QUILL", [(0.0, (0.07, 0.05, 0.03)), (0.22, (0.88, 0.84, 0.74)), (0.8, (0.90, 0.86, 0.78)),
                                       (0.9, (0.05, 0.04, 0.03)), (1.0, (0.03, 0.03, 0.03))], rough=0.3)
    items = []
    back = Vector((0, 1, 0))
    for _ in range(1400):
        u = Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1))).normalized()
        if u.z < -0.15 or u.y < -0.55:
            continue
        p = BC + Vector((u.x * AX.x, u.y * AX.y, u.z * AX.z)) * 0.97
        n = Vector((u.x / AX.x, u.y / AX.y, u.z / AX.z)).normalized()
        top = max(0.0, n.z)
        length = rnd.uniform(0.10, 0.18) + 0.16 * top * (1 - abs(u.y) * 0.5)
        d0 = (back + n * 0.28).normalized()
        d1 = (n + back * 0.22 + Vector((rnd.uniform(-0.15, 0.15), rnd.uniform(-0.15, 0.15), 0))).normalized()
        items.append((POR_O + p, d0, d1, length, 0.0045, None))
    quills = strands("POR_QUILLS", col, items, quill_m, sides=5, segs=3)
    for ob in body + [quills]:
        parent_keep(ob, root)
    return {"col": col, "root": root, "quills": quills, "lights": [sun, fill]}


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
    fx = P.get_collection("FX")

    bal = build_balcony()
    surf = build_surface()
    xs = build_section()
    fur = build_fur()
    por = build_forest()

    key_vis(objs_in(bal["col"]) + bal["lights"], ranges(1, 3, 10), frame_end)
    key_vis(objs_in(surf["col"]) + surf["lights"], ranges(2, 4), frame_end)
    key_vis(objs_in(xs["col"]) + xs["lights"], ranges(5, 6, 7), frame_end)
    key_vis(objs_in(fur["col"]) + fur["lights"], ranges(8), frame_end)
    key_vis(objs_in(por["col"]) + por["lights"], ranges(9), frame_end)

    # ------------------------------------------------ balcony: door, snowfall
    door = bal["door"]
    key_loc(door, F(0.15), door.location.copy())
    key_loc(door, F(0.95), door.location + Vector((0.88, 0.07, 0)))
    fl = bal["flakes"]
    key_loc(fl, 1, fl.location.copy())
    key_loc(fl, frame_end, fl.location + Vector((0.8, 0, -0.95 * frame_end / FPS)))
    A.set_interp(fl, "LINEAR")

    # ------------------------------------------------ Aiko
    chars = P.get_collection("CHARACTERS")
    acol = C.append_character("aiko", chars)
    aobjs = C.objects_of(acol)
    C.tune_character(aobjs, "aiko")
    arm = aobjs["aiko"]
    R = A.Rig(arm)
    print("[goose] aiko signs", R.measure_all())
    aroot = empty("AIKO_ROOT", BAL_O, rigc, 0.2)
    parent_keep(arm, aroot)
    key_vis([o for o in aobjs.values() if o.type == "MESH"], ranges(1, 3, 10), frame_end)
    A.pose_keys(R, 1, arm_down=62)
    scene.frame_set(1)
    bpy.context.view_layer.update()
    # step out: from just inside the door to the middle of the balcony
    start, mid = BAL_O + Vector((0.0, 0.55, 0)), BAL_O + Vector((0.05, -0.55, 0))
    stand = BAL_O + Vector((0.1, -0.75, 0))
    key_loc(aroot, 1, start)
    key_loc(aroot, F(1.0), start)
    key_loc(aroot, F(2.3), mid)
    key_loc(aroot, SR(1)[1], mid + Vector((0, -0.05, 0)))
    key_loc(aroot, SR(3)[0], stand)
    key_loc(aroot, SR(3)[1], stand)
    key_loc(aroot, SR(10)[0], stand + Vector((0.05, -0.1, 0)))
    for sec, th in ((1.0, 0), (1.3, 22), (1.65, -10), (2.0, 20), (2.3, 0)):
        for sd, sgn in (("L", 1), ("R", -1)):
            K.key_bone_rot(arm, f"upperleg01.{sd}", F(sec), (math.radians(th * sgn) * R.sign[f"thigh{sd}_fwd"], 0, 0))
            K.key_bone_rot(arm, f"lowerleg01.{sd}", F(sec), (math.radians(max(0, th * sgn) * 1.2) * R.sign[f"knee{sd}_back"], 0, 0))

    # arms wrapped round herself: each hand to the opposite upper arm
    def bone_w(n, tail=False):
        return R.world(n, tail=tail)

    sh_l, sh_r = bone_w("upperarm01.L"), bone_w("upperarm01.R")
    el_l, el_r = bone_w("lowerarm01.L"), bone_w("lowerarm01.R")
    hugs = []
    for side, other_sh, other_el, sx in (("L", sh_r, el_r, 1), ("R", sh_l, el_l, -1)):
        tl = other_sh.lerp(other_el, 0.55) - arm.matrix_world.translation + Vector((0, -0.06, 0.0))
        tgt = empty(f"IK_HUG_{side}", aroot.location + tl, rigc, 0.03)
        pole = empty(f"POLE_HUG_{side}", aroot.location + Vector((sx * 0.25, -0.6, 0.9)), rigc, 0.03)
        parent_keep(tgt, aroot)
        parent_keep(pole, aroot)
        ik = A.add_ik(arm, f"lowerarm02.{side}", tgt, pole)
        A.curl_fingers(arm, side, 30)
        hugs.append(ik)
    for ik in hugs:
        A.key_influence(ik, 1, 0.0)
        A.key_influence(ik, F(2.1), 0.0)
        A.key_influence(ik, F(2.7), 1.0)
    # head and body: flinch at the cold, shiver, look at the sunrise
    A.pose_keys(R, F(0.0), arm_down=62, head_down=4)
    A.pose_keys(R, F(2.2), arm_down=62, head_down=0, spine=4)
    A.pose_keys(R, F(2.6), arm_down=62, head_down=6, spine=10, head_right=-6)
    A.pose_keys(R, SR(1)[1], arm_down=62, head_down=6, spine=10)
    A.pose_keys(R, SR(3)[0], arm_down=62, head_down=4, spine=8, head_right=10)
    A.pose_keys(R, SR(3)[1], arm_down=62, head_down=2, spine=8, head_right=6)
    A.pose_keys(R, SR(10)[0], arm_down=62, head_down=-2, spine=6, head_right=-14)
    A.pose_keys(R, F(33.5), arm_down=62, head_down=-6, spine=4, head_right=-18)
    A.pose_keys(R, SR(10)[1], arm_down=62, head_down=-7, spine=3, head_right=-20)
    # shiver: fast small rotations of the whole body (shot 3 strong, shot 10 faint)
    for f in range(SR(1)[0], SR(10)[1] + 1, 2):
        sec = (f - 1) / FPS
        if 2.4 <= sec <= 3.06:
            amp = 0.5
        elif SR(3)[0] <= f <= SR(3)[1]:
            amp = 1.4 if sec > 8.8 else 0.9
        elif f >= SR(10)[0]:
            amp = 0.25
        else:
            amp = 0.0
        s = 1 if (f // 2) % 2 else -1
        key_rot(aroot, f, (math.radians(amp * s * 0.5), 0, math.radians(amp * s)))
    blink(arm, F(0.6), close_frames=3, hold=1)
    blink(arm, F(2.4), close_frames=2, hold=2)
    blink(arm, F(8.2), close_frames=3, hold=1)
    blink(arm, F(32.6), close_frames=4, hold=3)
    blink(arm, F(35.0), close_frames=4, hold=3)

    # breath puffs
    head = R.world("head", tail=False)
    mouth_rel = head - arm.matrix_world.translation + Vector((0, -0.12, -0.02))
    puffs = []
    for i, t in enumerate((2.6, 7.4, 8.9, 31.6, 33.9)):
        m = soft_glow(f"BREATH_{i}", (0.95, 0.95, 1.0), 0.35)
        p = E.Kit(fx, Vector((0, 0, 0)), 0.0).sphere(f"BREATH_{i}", (0, 0, 0), 1.0, m, subdiv=3)
        base_root = stand if t > 5 else mid
        if t > 30:
            base_root = stand + Vector((0.05, -0.1, 0))
        b0 = base_root + mouth_rel
        A.key_scale(p, 1, 0.0)
        A.key_scale(p, F(t) - 1, 0.0)
        A.key_scale(p, F(t), 0.03)
        A.key_scale(p, F(t + 1.3), 0.22)
        key_loc(p, F(t), b0)
        key_loc(p, F(t + 1.3), b0 + Vector((0.04, -0.28, 0.12)))
        fd = m.node_tree.nodes["FADE"].outputs[0]
        A.key_socket(fd, F(t), 0.0)
        A.key_socket(fd, F(t + 0.25), 0.9)
        A.key_socket(fd, F(t + 1.3), 0.0)
        A.key_scale(p, F(t + 1.35), 0.0)
        puffs.append(p)
    key_vis(puffs, ranges(1, 3, 10), frame_end)

    # ------------------------------------------------ skin surface: bumps pop (2), hairs stand (4)
    patch, hairs = surf["patch"], surf["hairs"]
    for g, t in zip(range(4), (4.25, 4.8, 5.35, 5.85)):
        for ob, nm in ((patch, f"BUMP_{g}"), (hairs, f"LIFT_{g}")):
            key_shape(ob, nm, 1, 0.0)
            key_shape(ob, nm, F(t), 0.0)
            key_shape(ob, nm, F(t + 0.22), 1.12)
            key_shape(ob, nm, F(t + 0.4), 1.0)
    key_shape(hairs, "UP", 1, 0.0)
    key_shape(hairs, "UP", F(4.2), 0.0)
    key_shape(hairs, "UP", F(6.0), 0.25)
    key_shape(hairs, "UP", F(12.2), 0.25)
    key_shape(hairs, "UP", F(13.1), 1.0)
    key_shape(hairs, "UP", SR(4)[1], 1.02)

    # ------------------------------------------------ cross-section: highlight (5), signal + squeeze (6), upright (7)
    t_sq0, t_sq1, t_up = 20.2, 21.4, 22.9

    def raise_u(sec):
        """0 at rest -> 1 upright: a first tug on 'squeeze', the big yank on 'yanking'."""
        if sec < t_sq0:
            return 0.0
        if sec < t_sq1:
            return 0.25 * smooth01((sec - t_sq0) / 0.5)
        return 0.25 + 0.75 * smooth01((sec - t_sq1 - 0.15) / (t_up - t_sq1 - 0.15))

    block = xs["block"]
    for f in range(SR(5)[0], SR(7)[1] + 1):
        sec = (f - 1) / FPS
        u = raise_u(sec)
        key_shape(block, "BUMP_all", f, u)
        for fo in xs["folls"]:
            pv = fo["pivot"]
            lift = BUMP_H * u
            pv.location = XS_O + Vector((fo["x"], 0, lift))
            pv.keyframe_insert("location", frame=f)
            ang = (A_UP - A_REST) * u
            pv.rotation_euler = (0, -math.radians(ang), 0)
            pv.keyframe_insert("rotation_euler", frame=f)
            bulge = pv.location + Matrix.Rotation(-math.radians(ang), 3, "Y") @ fo["bulge"]
            squeeze = 1.0 + 0.45 * min(1.0, u * 3)
            stretch_between(fo["muscle"], f, bulge, fo["anchor"] + Vector((0, 0, lift * 0.5)), thick=squeeze)
    mm = xs["muscle_m"]
    for sec, e in ((13.81, 0.0), (16.2, 0.0), (16.5, 3.0), (17.1, 1.0), (17.48, 0.6), (19.6, 0.6), (19.9, 4.0),
                   (20.4, 3.0), (21.4, 2.5), (23.0, 1.5), (24.35, 1.2)):
        key_emit(mm, F(sec), e)
    for fo in xs["folls"]:
        pts = fo["nerve"]
        pu = fo["pulse"]
        A.key_scale(pu, 1, 0.0)
        A.key_scale(pu, F(18.35), 0.0)
        A.key_scale(pu, F(18.45), 0.16)
        segs = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        tot = sum((b - a).length for a, b in segs)
        t0, t1 = 18.4, 19.85
        for f in range(F(t0), F(t1) + 1):
            s = (f - F(t0)) / (F(t1) - F(t0)) * tot
            for a, b in segs:
                L = (b - a).length
                if s <= L:
                    key_loc(pu, f, a.lerp(b, s / L))
                    break
                s -= L
        A.key_scale(pu, F(t1), 0.2)
        A.key_scale(pu, F(t1) + 4, 0.0)

    # ------------------------------------------------ fur: stands up and traps warm air (8)
    fo_ = fur["fur"]
    key_shape(fo_, "UP", 1, 0.0)
    key_shape(fo_, "UP", F(25.0), 0.0)
    key_shape(fo_, "UP", F(26.3), 1.0)
    key_shape(fur["block"], "BUMP_all", 1, 0.0)
    key_shape(fur["block"], "BUMP_all", F(25.0), 0.0)
    key_shape(fur["block"], "BUMP_all", F(26.0), 1.0)
    key_shape(fo_, "LIFT_all", 1, 0.0)
    key_shape(fo_, "LIFT_all", F(25.0), 0.0)
    key_shape(fo_, "LIFT_all", F(26.0), 1.0)
    w = fur["warm"]
    for sec, sz in ((24.35, 0.45), (25.4, 0.6), (26.5, 1.6), (27.4, 2.1), (27.93, 2.2)):
        A.key_scale(w, F(sec), 1.0)
        w.scale = (4.0, 1.6, sz)
        w.keyframe_insert("scale", frame=F(sec))
    wg = fur["warm_m"].node_tree.nodes["GLOW"].inputs["Strength"]
    for sec, g in ((24.35, 0.6), (26.3, 1.2), (27.2, 2.6), (27.93, 2.4)):
        A.key_socket(wg, F(sec), g)

    # ------------------------------------------------ porcupine: quills up, puffs, turns (9)
    q = por["quills"]
    root = por["root"]
    key_shape(q, "UP", 1, 0.0)
    key_shape(q, "UP", F(28.55), 0.0)
    key_shape(q, "UP", F(28.95), 1.12)
    key_shape(q, "UP", F(29.15), 0.98)
    for i, sec in enumerate([29.3 + 0.07 * n for n in range(20)]):
        key_shape(q, "UP", F(sec), 1.0 + (0.05 if i % 2 else -0.04))
    key_shape(q, "UP", SR(9)[1], 1.0)
    for sec, s, rz in ((27.93, 1.0, 0), (28.55, 1.0, 0), (29.0, 1.1, 0), (29.6, 1.12, 14), (30.97, 1.12, 18)):
        A.key_scale(root, F(sec), s)
        key_rot(root, F(sec), (0, 0, math.radians(rz)))

    # ------------------------------------------------ cameras
    cam_at(1, BAL_O + Vector((-0.1, 2.7, 1.5)), BAL_O + Vector((0.25, -1.6, 1.15)), 22)
    cam_at(2, SURF_O + Vector((0.3, -2.2, 2.4)), SURF_O + Vector((0.0, 0.3, 0.0)), 40, fstop=2.0)
    cam_at(3, BAL_O + Vector((0.45, -2.45, 1.48)), BAL_O + Vector((0.1, -0.78, 1.3)), 40, fstop=2.8)
    cam_at(4, SURF_O + Vector((-0.3, -3.1, 0.45)), SURF_O + Vector((0.3, 0.0, 0.3)), 35, fstop=0.6)
    cam_at(5, XS_O + Vector((0.0, -9.6, -0.5)), XS_O + Vector((0.0, 0.0, -0.5)), 35)
    cam_at(6, XS_O + Vector((0.4, -8.0, -0.7)), XS_O + Vector((0.2, 0.0, -0.8)), 35)
    cam_at(7, XS_O + Vector((0.2, -6.2, 0.1)), XS_O + Vector((0.0, 0.0, -0.1)), 35)
    cam_at(8, FUR_O + Vector((-3.4, -7.2, 2.0)), FUR_O + Vector((0.0, 0.6, 0.5)), 35)
    cam_at(9, POR_O + Vector((0.8, -2.25, 0.34)), POR_O + Vector((0.0, -0.08, 0.3)), 35, fstop=2.8)
    cam_at(10, BAL_O + Vector((0.6, -0.2, 1.55)), BAL_O + Vector((-0.1, -2.4, 1.3)), 35, fstop=2.8)

    # shot 10: a long, slowing pull-out from Aiko to the snowy building and city
    c10 = bpy.data.objects["CAM_S10"]
    foc = bpy.data.objects["FOCUS_S10"]
    s10 = SR(10)
    p0, p1 = BAL_O + Vector((0.6, -0.2, 1.55)), BAL_O + Vector((0.2, 2.6, 1.5))
    q0, q1 = BAL_O + Vector((-0.1, -2.4, 1.3)), BAL_O + Vector((-0.2, -4.0, 1.25))
    for f in range(s10[0], s10[1] + 1):
        u = max(0.0, ((f - s10[0]) / FPS - 0.6) / ((s10[1] - s10[0]) / FPS - 0.6))
        e = smooth01(u)
        c10.location = p0.lerp(p1, e)
        c10.keyframe_insert("location", frame=f)
        foc.location = q0.lerp(q1, e)
        foc.keyframe_insert("location", frame=f)
        c10.data.lens = 35 - 9 * e
        c10.data.keyframe_insert("lens", frame=f)
    c10.data.dof.aperture_fstop = 4.0

    for sid in SHOTS:
        bpy.data.objects[f"CAM_S{sid:02d}"].data.clip_end = 3000.0
    C_ = lambda sid: bpy.data.objects[f"CAM_S{sid:02d}"]  # noqa: E731
    A.add_shake(C_(3), SR(3)[0], SR(3)[1], 0.004, 4, seed=3)
    A.add_shake(C_(9), F(28.9), SR(9)[1], 0.01, 10, decay=3.0, seed=9)

    scene.camera = bpy.data.objects["CAM_S01"]
    os.makedirs(P.SCENES_DIR, exist_ok=True)
    out = os.path.join(P.SCENES_DIR, f"{PROJECT}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"[goose] saved {out} ({frame_end} frames)")


main()
