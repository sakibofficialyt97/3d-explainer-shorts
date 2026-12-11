"""
"Why Divers Surface So Slowly 😱" (original script and design).

    blender --background --python blender/projects/diver_bends.py

Cast and places chosen for this story:
  * Zara, a scuba diver over a sunlit coral reef, checks her gauge and the needle drops into the red (1),
    panics and kicks straight for the surface (2), and just under it curls up with aching joints (3)
  * cut-away of a blood vessel: water pressure pushes nitrogen into the blood, where it dissolves (4),
    and later fizzes into bubbles that jam the blood cells (7)
  * a sealed soda bottle: gas hidden in the drink (5), the cap popped and the soda fizzing (6)
  * Zara holds the anchor line at a safety stop, breathing out slow bubbles, the boat above (8, slow pull-out)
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

PROJECT = "diver-bends"
DATA = json.load(open(os.path.join(P.PROJECTS_DIR, PROJECT, "shots.json"), encoding="utf-8"))
FPS = DATA["fps"]
SHOTS = {s["id"]: s for s in DATA["shots"]}
SR = lambda sid: P.shot_frames(SHOTS[sid], FPS)  # noqa: E731
F = lambda sec: round(sec * FPS) + 1  # noqa: E731
RNG = random.Random(77)
MOVES = {}

REEF_O = Vector((0.0, 0.0, 0.0))     # coral reef: seabed z ~0, water surface z SURF_Z
VX_O = Vector((2000.0, 0.0, 0.0))    # blood vessel cut-away (cut face x 0, flow toward +Y)
SD_O = Vector((2100.0, 0.0, 0.0))    # soda bottle studio
SURF_Z = 16.0
ROPE = Vector((-3.0, -6.0, 0.0))     # vertical anchor line for the safety stop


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
def build_reef(frame_end):
    col = new_col("REEF")
    lights = P.get_collection("REEF_LIGHTS", P.get_collection("LIGHTS"))
    k = E.Kit(col, REEF_O, 0.0)
    rnd = random.Random(12)
    sand = add_caustics(ramp_mat("REEF_SAND", [(0.3, (0.52, 0.43, 0.29)), (0.55, (0.66, 0.56, 0.40)),
                                               (0.8, (0.58, 0.49, 0.34))], scale=3.0, detail=6, bump=0.25,
                                 bump_scale=6.0, rough=0.9), frame_end, strength=0.35, scale=0.8)
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=240, y_segments=240, size=70.0)
    for v in bm.verts:
        v.co.z = seabed_z(v.co.x, v.co.y)
    A.mesh_obj("REEF_SEABED", col, bm, sand, smooth=True)
    rockm = add_caustics(ramp_mat("REEF_ROCK", [(0.3, (0.20, 0.19, 0.16)), (0.6, (0.34, 0.33, 0.27)),
                                               (0.85, (0.24, 0.32, 0.20))], scale=2.5, bump=0.8, bump_scale=5,
                                  rough=0.85), frame_end, strength=0.5)
    for i in range(40):
        x, y = rnd.uniform(-14, 14), rnd.uniform(-18, 12)
        if abs(x) < 1.0 and -0.5 < y < 3.8:
            continue
        r = rnd.uniform(0.35, 1.6)
        k.sphere(f"REEF_ROCK_{i}", (x, y, seabed_z(x, y) - r * 0.2), r, rockm, scale=(1.3, 1.0, 0.65), subdiv=3,
                 wobble=0.18)
    palette = [(0.85, 0.18, 0.45), (0.95, 0.45, 0.12), (0.55, 0.25, 0.80), (0.95, 0.80, 0.25),
               (0.20, 0.65, 0.70), (0.90, 0.30, 0.25)]
    cm = [ramp_mat(f"REEF_CORAL_{i}", [(0.3, tuple(c * 0.6 for c in pc)), (0.7, pc)], scale=6, bump=0.35,
                   bump_scale=30, rough=0.55, sss=0.1) for i, pc in enumerate(palette)]
    dark = principled("REEF_HOLE", (0.04, 0.02, 0.03), rough=0.9)

    keep_clear = [Vector((2.9, 0.6, 0)), Vector((1.6, -0.3, 0)), Vector((1.2, 1.0, 0)), Vector((0.6, -0.5, 0))]

    def spot():
        while True:
            if rnd.random() < 0.7:
                x, y = rnd.uniform(-5, 5), rnd.uniform(-3, 9)
            else:
                x, y = rnd.uniform(-10, 10), rnd.uniform(-14, 10)
            if all((Vector((x, y, 0)) - c).length > 1.1 for c in keep_clear):
                return x, y

    for c in range(65):                      # branching corals
        x, y = spot()
        base = Vector((x, y, seabed_z(x, y) - 0.05))
        mat = cm[rnd.randrange(len(cm))]
        size = rnd.uniform(0.7, 1.5)
        for j in range(rnd.randint(8, 14)):
            d = Vector((rnd.uniform(-0.7, 0.7), rnd.uniform(-0.7, 0.7), 1.0)).normalized()
            L = size * rnd.uniform(0.5, 1.0)
            k.cyl(f"REEF_BR_{c}_{j}", tuple(base + d * (L / 2)), size * 0.06, L, mat, radius2=size * 0.025, segs=10,
                  rot=d.to_track_quat("Z", "Y").to_euler())
            if rnd.random() < 0.6:
                d2 = (d + Vector((rnd.uniform(-0.8, 0.8), rnd.uniform(-0.8, 0.8), 0.3))).normalized()
                p = base + d * L * rnd.uniform(0.4, 0.7)
                L2 = L * 0.5
                k.cyl(f"REEF_BR_{c}_{j}b", tuple(p + d2 * L2 / 2), size * 0.035, L2, mat, radius2=size * 0.016,
                      segs=8, rot=d2.to_track_quat("Z", "Y").to_euler())
    for c in range(32):                      # brain corals
        x, y = spot()
        r = rnd.uniform(0.35, 0.95)
        k.sphere(f"REEF_BRAIN_{c}", (x, y, seabed_z(x, y) + r * 0.25), r,
                 brain_mat(f"REEF_BRAINM_{c}", color=rnd.choice([(0.72, 0.60, 0.34), (0.55, 0.62, 0.30),
                                                                   (0.80, 0.55, 0.35)])),
                 scale=(1, 1, 0.6), subdiv=4, wobble=0.04)
    for c in range(26):                      # sea fans
        x, y = spot()
        s = rnd.uniform(0.6, 1.2)
        fan = k.sphere(f"REEF_FAN_{c}", (x, y, seabed_z(x, y) + 0.6 * s), s, cm[rnd.choice([0, 2, 5])],
                       scale=(0.035, 0.75, 0.65), subdiv=3, wobble=0.08)
        fan.rotation_euler = (0, 0, rnd.uniform(0, math.pi))
    for c in range(36):                      # tube sponges
        x, y = spot()
        mat = cm[rnd.choice([1, 2, 3])]
        for j in range(rnd.randint(2, 4)):
            r = rnd.uniform(0.07, 0.15)
            h = rnd.uniform(0.4, 1.1)
            px, py = x + rnd.uniform(-0.25, 0.25), y + rnd.uniform(-0.25, 0.25)
            z0 = seabed_z(px, py)
            k.cyl(f"REEF_TUBE_{c}_{j}", (px, py, z0 + h / 2), r, h, mat, segs=16)
            k.cyl(f"REEF_TUBEH_{c}_{j}", (px, py, z0 + h / 2 + 0.006), r * 0.75, h, dark, segs=16)
    # fish schools: each fish = empty + body + tail
    schools = []
    for si, (colr, (L, W, H), center, R, w) in enumerate((
            ((0.95, 0.78, 0.10), (0.12, 0.035, 0.065), Vector((-3.0, 5.5, 2.0)), 1.6, 0.45),
            ((0.10, 0.30, 0.95), (0.15, 0.04, 0.085), Vector((-5.5, 1.5, 5.5)), 2.4, -0.32),
            ((0.75, 0.80, 0.85), (0.10, 0.025, 0.035), Vector((-2.2, -4.2, 9.6)), 2.4, 0.38))):
        fm = principled(f"REEF_FISH_{si}", colr, rough=0.3, metal=0.2 if si == 2 else 0.0)
        fish = []
        for i in range(20):
            root = empty(f"REEF_FISH_{si}_{i}", Vector((0, 0, 0)), col, 0.05)
            child(k.sphere(f"REEF_FISHB_{si}_{i}", (0, 0, 0), 1.0, fm, scale=(L, W, H), subdiv=2), root).location = (0, 0, 0)
            tail = child(k.cyl(f"REEF_FISHT_{si}_{i}", (0, 0, 0), H * 0.9, L * 0.55, fm, radius2=0.002, segs=4,
                               rot=(0, math.radians(90), 0)), root)
            tail.location = (-L * 1.05, 0, 0)
            tail.scale = (1, 0.25, 1)
            fish.append((root, rnd.uniform(-0.5, 0.5), rnd.uniform(-0.45, 0.45), rnd.uniform(0, math.tau),
                         rnd.uniform(-0.35, 0.35)))
        schools.append((fish, center, R, w))
    for fish, center, R, w in schools:
        for root, dr, dz, ph, da in fish:
            for f in range(1, frame_end + 1, 3):
                tt = (f - 1) / FPS
                a = w * tt + da
                pos = center + Vector(((R + dr) * math.cos(a), (R + dr) * math.sin(a), dz + 0.08 * math.sin(3 * tt + ph)))
                key_loc(root, f, pos)
                yaw = a + (math.pi / 2 if w > 0 else -math.pi / 2) + 0.12 * math.sin(5 * tt + ph)
                key_rot(root, f, (0, 0, yaw))
            A.set_interp(root, "LINEAR")
    # water surface, boat, anchor line
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=160, y_segments=160, size=45.0)
    for v in bm.verts:
        v.co.z = 0.12 * math.sin(v.co.x * 0.9 + v.co.y * 0.4) + 0.07 * math.sin(v.co.y * 1.7 - v.co.x * 0.6)
    surf = A.mesh_obj("REEF_SURFACE", col, bm, surface_mat("REEF_SURFM", frame_end), smooth=True)
    surf.location = (0, 0, SURF_Z)
    hull = principled("REEF_HULL", (0.40, 0.14, 0.09), rough=0.6)
    k.sphere("REEF_BOAT", (ROPE.x, ROPE.y + 3.2, SURF_Z + 0.15), 1.0, hull, scale=(1.15, 4.3, 0.6), subdiv=4)
    k.box("REEF_KEEL", (ROPE.x, ROPE.y + 3.4, SURF_Z - 0.75), (0.08, 5.0, 0.3), hull, bevel=0.02)
    rope = principled("REEF_ROPEM", (0.78, 0.66, 0.42), rough=0.8)
    gz = seabed_z(ROPE.x, ROPE.y)
    k.cyl("REEF_ROPE", (ROPE.x, ROPE.y, (gz + SURF_Z - 0.6) / 2), 0.02, SURF_Z - 0.6 - gz, rope, segs=10)
    steel = principled("REEF_STEEL", (0.30, 0.31, 0.32), rough=0.5, metal=0.8)
    k.cyl("REEF_ANCHOR", (ROPE.x, ROPE.y, gz + 0.35), 0.04, 0.7, steel, segs=12)
    k.cyl("REEF_ANCHOR_ARM", (ROPE.x, ROPE.y, gz + 0.08), 0.03, 0.8, steel, segs=12, rot=(0, math.radians(90), 0.4))
    # light shafts
    shafts = []
    for i, (x, y) in enumerate(((0.5, 1.0), (-1.5, 3.0), (2.0, -1.5), (-2.5, -0.5), (1.0, 4.5),
                                (ROPE.x + 1.5, ROPE.y), (ROPE.x - 1.0, ROPE.y - 2.0), (ROPE.x + 0.5, ROPE.y + 2.5))):
        g = k.sphere(f"REEF_SHAFT_{i}", (x, y, SURF_Z - 6.5), 1.0, soft_glow(f"REEF_SHAFTM_{i}", (0.75, 0.95, 1.0), 0.45),
                     subdiv=3)
        g.scale = (0.45 + 0.3 * rnd.random(), 0.45 + 0.3 * rnd.random(), 8.0)
        for f, a in ((1, -1), (300, 1), (600, -1), (900, 1), (frame_end, -1)):
            key_rot(g, f, (math.radians(10 + 2 * a), math.radians(6 - 2 * a), 0))
        shafts.append(g)
    # marine snow (one object per cloud)
    snow = emit_mat("REEF_SNOWM", (0.85, 0.92, 0.9), 0.6)
    clouds = []
    for ci, (c0, half) in enumerate(((Vector((0, 1.5, 6.0)), Vector((5, 6, 6))), (ROPE + Vector((0, 0, 10.5)), Vector((5, 6, 4))))):
        bm = bmesh.new()
        for i in range(450):
            p = c0 + Vector((rnd.uniform(-1, 1) * half.x, rnd.uniform(-1, 1) * half.y, rnd.uniform(-1, 1) * half.z))
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=rnd.uniform(0.004, 0.012), matrix=Matrix.Translation(p))
        cl = A.mesh_obj(f"REEF_SNOW_{ci}", col, bm, snow, smooth=False)
        key_loc(cl, 1, Vector((0, 0, 0)))
        key_loc(cl, frame_end, Vector((0.6, -0.4, 0.9)))
        A.set_interp(cl, "LINEAR")
        clouds.append(cl)
    sky_dome(col, REEF_O, 300.0, horizon=(0.05, 0.28, 0.38), zenith=(0.55, 0.85, 0.95),
             below=(0.01, 0.05, 0.09), strength=1.0, name="REEF")
    k.box("REEF_WATER", (0, -3, (SURF_Z - 0.3 - 1.5) / 2), (160, 160, SURF_Z - 0.3 + 1.5), water_volume_mat("REEF_WATERM"),
          bevel=0)
    sd = bpy.data.lights.new("REEF_SUN", "SUN")
    sd.energy, sd.color, sd.angle = 9.0, (1.0, 0.97, 0.9), math.radians(3)
    sun = link(bpy.data.objects.new("REEF_SUN", sd), lights)
    sun.rotation_euler = Vector((0.25, 0.35, -1.0)).to_track_quat("-Z", "Y").to_euler()
    return {"col": col, "lights": [sun]}


# ------------------------------------------------------------------ set: blood vessel cut-away (4, 7)
SITES = [(Vector((-0.45, -2.1, 0.25)), 0.45), (Vector((-0.40, -0.2, -0.28)), 0.60),
         (Vector((-0.50, 1.6, 0.22)), 0.50), (Vector((-0.38, 3.2, -0.25)), 0.38)]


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


def build_vessel():
    col = new_col("VESSEL")
    lights = P.get_collection("VX_LIGHTS", P.get_collection("LIGHTS"))
    rnd = random.Random(4)
    wall = principled("VX_WALL", (0.72, 0.16, 0.18), rough=0.32, sss=0.2, emit=0.001, emit_color=(1.0, 0.15, 0.1))
    rim = principled("VX_RIM", (0.92, 0.56, 0.55), rough=0.5, sss=0.1)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=72, radius1=1.0, radius2=1.0, depth=13.0,
                          matrix=Matrix.Rotation(math.radians(90), 4, "X") @ Matrix.Rotation(math.pi / 72, 4, "Z"))
    bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-6, plane_co=(0, 0, 0),
                           plane_no=(1, 0, 0), clear_outer=True)
    ves = A.mesh_obj("VX_VESSEL", col, bm, wall, smooth=True)
    ves.data.materials.append(rim)
    sol = ves.modifiers.new("SOL", "SOLIDIFY")
    sol.thickness, sol.offset, sol.use_rim, sol.material_offset_rim = 0.16, 1.0, True, 1
    ves.location = VX_O
    cellm = principled("VX_CELL", (0.70, 0.04, 0.05), rough=0.35, sss=0.3)
    cme = rbc_mesh("VX_CELLMESH")
    cme.materials.append(cellm)
    cells = []
    for i in range(90):
        ob = link(bpy.data.objects.new(f"VX_CELL_{i}", cme), col)
        ob.scale = (0.2, 0.2, 0.2)
        while True:
            x, z = rnd.uniform(-0.78, 0.02), rnd.uniform(-0.72, 0.72)
            if x * x + z * z < 0.7:
                break
        cells.append((ob, Vector((x, rnd.uniform(-6.5, 6.5), z)), Vector((rnd.uniform(0, 6), rnd.uniform(0, 6), rnd.uniform(0, 6))),
                      Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-1, 1))) * 1.5))
    dotm = emit_mat("VX_N2", (0.45, 0.95, 1.0), 3.0)
    dme = ico_mesh("VX_DOTMESH", 2)
    dme.materials.append(dotm)
    dots_a, dots_b = [], []
    for i in range(110):
        ob = link(bpy.data.objects.new(f"VX_DOTA_{i}", dme), col)
        side = 1 if i % 2 else -1
        start = Vector((rnd.uniform(-0.9, 0.3), rnd.uniform(-4.5, 3.5), side * rnd.uniform(1.5, 3.2)))
        while True:
            x, z = rnd.uniform(-0.75, 0.0), rnd.uniform(-0.65, 0.65)
            if x * x + z * z < 0.6:
                break
        tgt = Vector((x, start.y + rnd.uniform(-0.3, 0.3), z))
        dots_a.append((ob, start, tgt, rnd.uniform(10.9, 12.2), rnd.uniform(0, 6)))
    for i in range(110):
        ob = link(bpy.data.objects.new(f"VX_DOTB_{i}", dme), col)
        while True:
            x, z = rnd.uniform(-0.75, 0.0), rnd.uniform(-0.65, 0.65)
            if x * x + z * z < 0.6:
                break
        dots_b.append((ob, Vector((x, rnd.uniform(-5.0, 4.0), z)), rnd.uniform(0, 0.5), rnd.uniform(0, 6)))
    bubm = bubble_mat("VX_BUBBLE", strength=2.2)
    bubbles = []
    for i, (c, r) in enumerate(SITES):
        b = E.Kit(col, VX_O, 0.0).sphere(f"VX_BUB_{i}", tuple(c), 1.0, bubm, subdiv=4)
        bubbles.append(b)
    pains = []
    for i, (c, r) in enumerate(SITES):
        g = E.Kit(col, VX_O, 0.0).sphere(f"VX_PAIN_{i}", tuple(c), 1.0, soft_glow(f"VX_PAINM_{i}", (1.0, 0.1, 0.05), 3.0),
                                         subdiv=3)
        pains.append(g)
    arrm = emit_mat("VX_ARROWM", (0.35, 0.75, 1.0), 2.5)
    arrows = []
    for i, y in enumerate((-2.6, -1.3, 0.0, 1.3, 2.6)):
        for side in (1, -1):
            a = A.arrow(f"VX_ARROW_{i}_{side}", col, arrm, 1.1, 0.34)
            a.rotation_euler = (math.pi if side > 0 else 0.0, 0, math.pi / 2)
            arrows.append((a, Vector((0.0, y, 0)), side))
    sky_dome(col, VX_O, 60.0, horizon=(0.03, 0.12, 0.22), zenith=(0.08, 0.30, 0.45), below=(0.01, 0.04, 0.08),
             strength=1.0, name="VX")
    key = A.area("VX_KEY", lights, VX_O + Vector((7, -4, 5)), VX_O + Vector((-0.4, 0, 0)), 2600, (1.0, 0.95, 0.9), 5.0)
    fill = A.area("VX_FILL", lights, VX_O + Vector((6, 5, -2)), VX_O, 900, (0.7, 0.85, 1.0), 5.0)
    for lo in (key, fill):
        lo.visible_camera = False
    return {"col": col, "lights": [key, fill], "cells": cells, "dots_a": dots_a, "dots_b": dots_b,
            "bubbles": bubbles, "pains": pains, "arrows": arrows, "wall": wall}


# ------------------------------------------------------------------ set: soda bottle studio (5, 6)
def build_soda():
    col = new_col("SODA")
    lights = P.get_collection("SD_LIGHTS", P.get_collection("LIGHTS"))
    k = E.Kit(col, SD_O, 0.0)
    rnd = random.Random(9)
    glass = principled("SD_GLASS", (0.90, 1.0, 0.93), rough=0.03, transmission=1.0, ior=1.45)
    liquid = principled("SD_LIQUID", (0.80, 0.96, 0.50), rough=0.02, transmission=1.0, ior=1.33, emit=0.35,
                        emit_color=(0.62, 0.9, 0.35))
    prof = [(0.0, 0.0), (0.26, 0.0), (0.32, 0.03), (0.34, 0.12), (0.34, 1.30), (0.31, 1.55), (0.20, 1.80),
            (0.125, 2.0), (0.12, 2.20), (0.14, 2.21), (0.14, 2.24), (0.12, 2.25), (0.12, 2.32)]
    bottle = lathe("SD_BOTTLE", col, prof, glass)
    sol = bottle.modifiers.new("SOL", "SOLIDIFY")
    sol.thickness, sol.offset = 0.012, 0.0
    bottle.location = SD_O
    lprof = [(0.0, 0.02), (0.25, 0.02), (0.31, 0.045), (0.327, 0.13), (0.327, 1.30), (0.298, 1.54), (0.19, 1.79),
             (0.132, 1.95), (0.0, 1.95)]
    lathe("SD_LIQ", col, lprof, liquid).location = SD_O
    label = principled("SD_LABELM", (0.08, 0.32, 0.78), rough=0.45)
    open_tube("SD_LABEL", col, SD_O + Vector((0, 0, 0.82)), 0.348, 0.5, label)
    stripe = principled("SD_STRIPE", (0.95, 0.95, 0.92), rough=0.45)
    open_tube("SD_STRIPE", col, SD_O + Vector((0, 0, 0.82)), 0.350, 0.07, stripe)
    capm = principled("SD_CAPM", (0.82, 0.06, 0.05), rough=0.35)
    piv = empty("SD_CAPPIV", SD_O + Vector((0, 0, 2.33)), col, 0.05)
    cap = child(k.cyl("SD_CAP", (0, 0, 0), 0.142, 0.17, capm, segs=40), piv)
    cap.location = (0, 0, 0.07)
    k.cyl("SD_RING", (0, 0, 2.27), 0.143, 0.03, capm, segs=40)
    k.cyl("SD_TABLE", (0, 0, -0.05), 3.0, 0.1, principled("SD_TABLEM", (0.04, 0.07, 0.11), rough=0.15), segs=64)
    back = k.sphere("SD_BACKGLOW", (-1.5, 2.9, 1.3), 1.0, soft_glow("SD_BACKGLOWM", (0.75, 0.95, 1.0), 6.0), subdiv=4)
    back.scale = (3.4, 0.05, 4.0)
    back.rotation_euler = (0, 0, 0.48)
    gasm = emit_mat("SD_GASM", (0.95, 1.0, 0.95), 1.0)
    gme = ico_mesh("SD_GASMESH", 1)
    gme.materials.append(gasm)
    bubm = bubble_mat("SD_BUBM", rim=(0.95, 1.0, 0.95), strength=1.2)
    bme = ico_mesh("SD_BUBMESH", 2)
    bme.materials.append(bubm)
    gas = []
    for i in range(160):
        while True:
            x, y = rnd.uniform(-0.29, 0.29), rnd.uniform(-0.29, 0.29)
            if x * x + y * y < 0.08:
                break
        p = Vector((x, y, rnd.uniform(0.1, 1.65)))
        gob = link(bpy.data.objects.new(f"SD_GAS_{i}", gme), col)
        bob = link(bpy.data.objects.new(f"SD_FZ_{i}", bme), col)
        gas.append((gob, bob, p, rnd.uniform(0.0, 0.9), rnd.uniform(0.012, 0.03), rnd.uniform(0, 6)))
    for i in range(140):
        a = rnd.uniform(0, math.tau)
        if rnd.random() < 0.35:
            r = rnd.uniform(0, 0.28)
            p = Vector((r * math.cos(a), r * math.sin(a), 0.05))
        else:
            p = Vector((0.315 * math.cos(a), 0.315 * math.sin(a), rnd.uniform(0.15, 1.25)))
        bob = link(bpy.data.objects.new(f"SD_NUC_{i}", bme), col)
        gas.append((None, bob, p, rnd.uniform(0.05, 1.1), rnd.uniform(0.01, 0.025), rnd.uniform(0, 6)))
    foamm = principled("SD_FOAMM", (0.95, 0.97, 0.92), rough=0.4, sss=0.2)
    fme = ico_mesh("SD_FOAMMESH", 2)
    fme.materials.append(foamm)
    foam = []
    for i in range(55):
        ob = link(bpy.data.objects.new(f"SD_FOAM_{i}", fme), col)
        a = rnd.uniform(0, math.tau)
        foam.append((ob, a, rnd.uniform(0.0, 0.17), rnd.uniform(0.1, 0.38), rnd.uniform(0.025, 0.055), rnd.uniform(0, 0.7)))
    puff = k.sphere("SD_PUFF", (0, 0, 2.45), 1.0, soft_glow("SD_PUFFM", (0.92, 0.98, 1.0), 1.6), subdiv=3)
    sky_dome(col, SD_O, 60.0, horizon=(0.22, 0.55, 0.70), zenith=(0.06, 0.22, 0.36), below=(0.03, 0.07, 0.11),
             strength=1.0, name="SD")
    key = A.area("SD_KEY", lights, SD_O + Vector((-2.5, -3.0, 3.5)), SD_O + Vector((0, 0, 1.2)), 700, (1.0, 0.97, 0.92), 2.5)
    rim = A.area("SD_RIM", lights, SD_O + Vector((2.2, 2.5, 2.5)), SD_O + Vector((0, 0, 1.2)), 900, (0.75, 0.9, 1.0), 2.0)
    for lo in (key, rim):
        lo.visible_camera = False
    return {"col": col, "lights": [key, rim], "piv": piv, "gas": gas, "foam": foam, "puff": puff}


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

    reef = build_reef(frame_end)
    vx = build_vessel()
    sd = build_soda()

    # ------------------------------------------------ Zara, scuba diver
    chars = P.get_collection("CHARACTERS")
    zcol = C.append_character("zara", chars)
    zobjs = C.objects_of(zcol)
    C.tune_character(zobjs, "zara")
    arm = zobjs["zara"]
    R = A.Rig(arm)
    print("[dive] signs", R.measure_all())
    neo = principled("DIV_NEOPRENE", (0.018, 0.02, 0.026), rough=0.55)
    suit = zobjs["zara.female_casualsuit02"]
    suit.data.materials.clear()
    suit.data.materials.append(neo)
    for nm in ("zara.shoes02",):
        if nm in zobjs:
            zobjs[nm].hide_render = True
            zobjs[nm].hide_viewport = True
    bpy.context.view_layer.update()
    hip = (R.world("upperleg01.L", tail=False) + R.world("upperleg01.R", tail=False)) / 2
    root = empty("DIV_ROOT", hip, rigc, 0.2)
    parent_keep(arm, root)
    gear = P.get_collection("DIV_GEAR", chars)
    kg = E.Kit(gear, Vector((0, 0, 0)), 0.0)
    emid = (R.world("eye.L", tail=False) + R.world("eye.R", tail=False)) / 2
    black = principled("DIV_BLACK", (0.02, 0.02, 0.022), rough=0.45)
    glassm = principled("DIV_MASKGLASS", (0.85, 0.95, 1.0), rough=0.02, transmission=1.0, ior=1.04)
    props = []
    fz = emid.y - 0.058
    props.append(kg.box("DIV_MASKGLASS", (emid.x, fz, emid.z + 0.004), (0.15, 0.006, 0.066), glassm, bevel=0.002))
    for nm, c, s in (("T", (0, 0.016, 0.040), (0.168, 0.038, 0.014)), ("B", (0, 0.016, -0.034), (0.168, 0.038, 0.014)),
                     ("SL", (0.081, 0.016, 0.003), (0.014, 0.038, 0.08)), ("SR", (-0.081, 0.016, 0.003), (0.014, 0.038, 0.08)),
                     ("N", (0, 0.004, -0.04), (0.045, 0.03, 0.03))):
        props.append(kg.box(f"DIV_MASK_{nm}", (emid.x + c[0], fz + c[1], emid.z + c[2]), s, black, bevel=0.004))
    strap = ring_obj("DIV_STRAP", gear, black, R=1.0, r=0.12)
    strap.location = (emid.x, emid.y + 0.035, emid.z + 0.012)
    strap.rotation_euler = (0, math.radians(90), 0)
    strap.scale = (0.09, 0.098, 0.09)
    props.append(strap)
    regm = principled("DIV_REGM", (0.12, 0.13, 0.14), rough=0.4)
    props.append(kg.cyl("DIV_MOUTH", (emid.x, emid.y - 0.06, emid.z - 0.072), 0.016, 0.04, black, segs=16,
                        rot=(math.radians(90), 0, 0)))
    reg = kg.sphere("DIV_REG", (emid.x, emid.y - 0.088, emid.z - 0.078), 0.03, regm, scale=(1, 0.8, 1), subdiv=3)
    props.append(reg)
    props.append(kg.box("DIV_REGEX", (emid.x, emid.y - 0.085, emid.z - 0.105), (0.075, 0.03, 0.022), black, bevel=0.006))
    sp = R.world("spine03", tail=False)
    tank_c = Vector((sp.x, sp.y + 0.19, sp.z + 0.02))
    yellow = principled("DIV_TANKM", (0.95, 0.72, 0.08), rough=0.35, metal=0.3)
    chrome = principled("DIV_CHROME", (0.8, 0.8, 0.82), rough=0.2, metal=1.0)
    tank = [kg.cyl("DIV_TANK", tuple(tank_c), 0.09, 0.62, yellow, segs=32),
            kg.sphere("DIV_TANKTOP", tuple(tank_c + Vector((0, 0, 0.31))), 0.09, yellow, scale=(1, 1, 0.5), subdiv=3),
            kg.cyl("DIV_VALVE", tuple(tank_c + Vector((0, 0, 0.38))), 0.025, 0.08, chrome, segs=16),
            kg.cyl("DIV_KNOB", tuple(tank_c + Vector((0.035, 0, 0.4))), 0.022, 0.02, black, segs=16,
                   rot=(0, math.radians(90), 0))]
    for sx in (-0.09, 0.09):
        tank.append(kg.box(f"DIV_STRAPS_{sx}", (sp.x + sx, sp.y - 0.0, sp.z + 0.2), (0.04, 0.26, 0.02), black, bevel=0.005))
    hose = K.smooth_tube("DIV_HOSE", gear, [emid + Vector((-0.035, -0.09, -0.08)), emid + Vector((-0.11, -0.03, -0.13)),
                                           emid + Vector((-0.12, 0.08, -0.17)), tank_c + Vector((-0.03, 0, 0.4))], 0.009, black)
    props.append(hose)
    fin_m = principled("DIV_FINM", (0.04, 0.22, 0.75), rough=0.4)
    fins = []
    for s in ("L", "R"):
        fh, ft = R.world(f"foot.{s}", tail=False), R.world(f"foot.{s}", tail=True)
        d = (ft - fh).normalized()
        fn = kg.box(f"DIV_FIN_{s}", tuple(fh + d * 0.3 + Vector((0, 0, -0.02))), (0.17, 0.55, 0.012), fin_m, bevel=0.004,
                    rot=Vector((0, -1, 0)).rotation_difference(d).to_euler())
        pocket = kg.box(f"DIV_FINP_{s}", tuple(fh + d * 0.08 + Vector((0, 0, 0.01))), (0.11, 0.2, 0.08), fin_m, bevel=0.02,
                        rot=Vector((0, -1, 0)).rotation_difference(d).to_euler())
        fins.append((s, fn, pocket))
    knees, elbows = {}, {}
    for s in ("L", "R"):
        knees[s] = R.world(f"lowerleg01.{s}", tail=False)
        elbows[s] = R.world(f"lowerarm01.{s}", tail=False)
    for p in props:
        bone_parent(p, arm, "head")
    for p in tank:
        bone_parent(p, arm, "spine03")
    for s, fn, pocket in fins:
        bone_parent(fn, arm, f"foot.{s}")
        bone_parent(pocket, arm, f"foot.{s}")
    glows = []
    for s in ("L", "R"):
        for nm, pos, bone in (("K", knees[s], f"lowerleg01.{s}"), ("E", elbows[s], f"lowerarm01.{s}")):
            g = kg.sphere(f"DIV_ACHE_{nm}{s}", tuple(pos), 1.0, soft_glow(f"DIV_ACHEM_{nm}{s}", (1.0, 0.08, 0.04), 4.0), subdiv=3)
            bone_parent(g, arm, bone)
            glows.append(g)
    # gauge on the left IK target
    ik_l = child(empty("IK_L", Vector((0, 0, 0)), rigc, 0.03), root)
    pole_l = child(empty("POLE_L", Vector((0.5, 0.05, 0.15)), rigc, 0.03), root)
    ik_r = child(empty("IK_R", Vector((0, 0, 0)), rigc, 0.03), root)
    pole_r = child(empty("POLE_R", Vector((-0.5, 0.05, 0.15)), rigc, 0.03), root)
    gauge = child(empty("DIV_GAUGE", Vector((-0.03, -0.035, 0.06)), gear, 0.02), ik_l)
    gauge.rotation_euler = Vector((0, -1, 0)).rotation_difference(Vector((0, -0.35, 1.0)).normalized()).to_euler()
    face = principled("DIV_GFACE", (0.92, 0.92, 0.88), rough=0.4, emit=0.3, emit_color=(0.92, 0.92, 0.88))
    redz = emit_mat("DIV_GRED", (1.0, 0.08, 0.05), 2.0)
    kz = E.Kit(gear, Vector((0, 0, 0)), 0.0)
    gparts = [kz.cyl("DIV_GBODY", (0, 0.006, 0), 0.042, 0.022, black, segs=32, rot=(math.radians(90), 0, 0)),
              kz.cyl("DIV_GFACEO", (0, -0.006, 0), 0.035, 0.003, face, segs=32, rot=(math.radians(90), 0, 0))]
    for j in range(4):
        a = math.radians(-150 + j * 12)
        rz = kz.box(f"DIV_GRED_{j}", (0.026 * math.sin(a), -0.0085, 0.026 * math.cos(a)), (0.008, 0.002, 0.006), redz, bevel=0)
        rz.rotation_euler = (0, a, 0)
        gparts.append(rz)
    needle_piv = child(empty("DIV_NEEDLEPIV", Vector((0, -0.009, 0)), gear, 0.01), gauge)
    needle = child(kz.box("DIV_NEEDLE", (0, 0, 0.012), (0.003, 0.0015, 0.026), principled("DIV_NEEDLEM", (0.02, 0.02, 0.02)),
                          bevel=0), needle_piv)
    needle.location = (0, 0, 0.011)
    for p in gparts:
        child(p, gauge)
    for sec, a in ((0.0, 55), (1.0, 50), (1.2, 40), (1.5, -150), (1.62, -138), (1.75, -146), (3.22, -144)):
        key_rot(needle_piv, F(sec), (0, math.radians(a), 0))
    ik_lc = A.add_ik(arm, "lowerarm02.L", ik_l, pole_l)
    ik_rc = A.add_ik(arm, "lowerarm02.R", ik_r, pole_r)

    # ------------------------------------------------ diver motion (root)
    s1, s2, s3, s8 = SR(1), SR(2), SR(3), SR(8)
    HOLD = ROPE + Vector((0.42, 0.30, 11.0))

    def root_state(t):
        if t < 3.30:
            return Vector((0.0, 3.2 - 1.6 * t / 3.3, 2.2 + 0.04 * math.sin(t * 2.1))), 88 + 2 * math.sin(t * 1.7), 0.0
        if t < 6.04:
            u = t - 3.30
            th = 88 - 58 * smooth01(u / 0.8)
            return Vector((0.0, 1.6 - 0.25 * u, 2.2 + 0.25 * smooth01(u / 0.8) + 0.55 * u * u)), th, 0.0
        if t < 8.80:
            u = t - 6.04
            z = 12.6 + 1.4 * (1 - (1 - min(u / 1.3, 1.0)) ** 2) + 0.05 * max(0.0, u - 1.3)
            th = 30 - 8 * smooth01(u / 1.0) + 18 * smooth01((t - 7.15) / 0.4)
            return Vector((0.0, 0.9 - 0.1 * u, z)), th, 14 * smooth01(u / 2.7)
        return HOLD + Vector((0, 0, 0.035 * math.sin(t * 1.3))), 12 + 2 * math.sin(t * 0.9), 0.0

    for a, b in (s1, s2, s3, s8):
        for f in list(range(a, b + 1, 2)) + [b]:
            p, th, yaw = root_state((f - 1) / FPS)
            key_loc(root, f, p)
            key_rot(root, f, (math.radians(th), 0, math.radians(yaw)))
    A.set_interp(root, "LINEAR")

    # ------------------------------------------------ upper body poses
    SWIM = dict(arm_down=78, head_down=-40, spine=-6)
    A.pose_keys(R, 1, **SWIM)
    A.pose_keys(R, F(0.8), **dict(SWIM, head_down=-22))
    A.pose_keys(R, F(1.3), **dict(SWIM, head_down=-12))
    A.pose_keys(R, F(2.1), **dict(SWIM, head_down=-14))
    A.pose_keys(R, F(2.7), **dict(SWIM, head_down=-58))
    A.pose_keys(R, F(3.3), **dict(SWIM, head_down=-58))
    PANIC = dict(arm_down=80, head_down=-45, spine=-12)
    A.pose_keys(R, F(3.75), **PANIC)
    A.pose_keys(R, F(5.0), **dict(PANIC, head_down=-50))
    A.pose_keys(R, s2[1], **dict(PANIC, head_down=-48))
    A.pose_keys(R, s3[0], **dict(PANIC, head_down=-40))
    A.pose_keys(R, F(7.15), **dict(PANIC, head_down=-30, spine=-4))
    CURL = dict(arm_down=60, head_down=30, spine=45)
    A.pose_keys(R, F(7.5), **CURL)
    A.pose_keys(R, F(8.2), **dict(CURL, spine=50, head_down=36))
    A.pose_keys(R, s3[1], **dict(CURL, spine=47, head_down=33))
    RELAX = dict(arm_down=70, head_down=-5, spine=4)
    A.pose_keys(R, s8[0], **RELAX)
    A.pose_keys(R, F(28.0), **dict(RELAX, head_down=-28))
    A.pose_keys(R, F(29.6), **dict(RELAX, head_down=-4))
    A.pose_keys(R, F(31.2), **dict(RELAX, head_down=-20, head_right=-10))
    A.pose_keys(R, s8[1], **dict(RELAX, head_down=-14, head_right=-6))
    # right arm reaching for the surface in the panic climb (overrides the pose keys of those frames)
    sR = R.sign["armR_down"]
    for f, a in ((F(3.3), 78), (F(3.75), -60), (F(5.0), -72), (s2[1], -70), (s3[0], -66), (F(7.15), -40)):
        K.key_bone_rot(arm, "upperarm01.R", f, (0, 0, math.radians(a) * sR))

    # ------------------------------------------------ legs: flutter kick, curl
    act = arm.animation_data.action
    for fc in list(P.iter_fcurves(act)):
        if fc.data_path.endswith("rotation_euler") and any(f'"{b}' in fc.data_path for b in ("upperleg01", "lowerleg01")):
            while len(fc.keyframe_points):
                fc.keyframe_points.remove(fc.keyframe_points[0])

    def leg_params(t):
        """(period, amplitude, thigh bias, knee min, knee max)"""
        if t < 3.3:
            return 1.0, 10, 0, 8, 22
        if t < 6.04:
            u = smooth01((t - 3.3) / 0.4)
            return 1.0 - 0.58 * u, 10 + 18 * u, 0, 10, 22 + 23 * u
        if t < 8.8:
            c = smooth01((t - 7.15) / 0.35)
            return 0.5, 22 * (1 - c), 85 * c, 12 + 100 * c, 40 + 75 * c
        return 1.6, 6, 8, 15, 30

    for a, b in (s1, s2, s3, s8):
        ph = 0.0
        for f in range(a, b + 1):
            t = (f - 1) / FPS
            per, amp, bias, k0, k1 = leg_params(t)
            ph += math.tau / FPS / per
            if (f - a) % 2 and f != b:
                continue
            for sd_, sg in (("L", 1), ("R", -1)):
                th = bias + amp * math.sin(ph) * sg
                kn = k0 + (k1 - k0) * (0.5 + 0.5 * math.sin(ph * 1.0 + (1.2 if sg > 0 else 1.2 + math.pi)))
                K.key_bone_rot(arm, f"upperleg01.{sd_}", f, (math.radians(th) * R.sign[f"thigh{sd_}_fwd"], 0, 0))
                K.key_bone_rot(arm, f"lowerleg01.{sd_}", f, (math.radians(kn) * R.sign[f"knee{sd_}_back"], 0, 0))

    # ------------------------------------------------ eyes
    for s in ("L", "R"):
        for sec, a3, a4 in ((7.2, 0, 0), (7.35, -32, 6), (8.80, -30, 6), (26.76, 0, 0)):
            K.key_bone_rot(arm, f"orbicularis03.{s}", F(sec), (math.radians(a3), 0, 0))
            K.key_bone_rot(arm, f"orbicularis04.{s}", F(sec), (math.radians(a4), 0, 0))
    blink(arm, F(0.4), close_frames=3, hold=1)
    blink(arm, F(28.9), close_frames=3, hold=1)
    blink(arm, F(32.3), close_frames=3, hold=2)

    # ------------------------------------------------ IK: gauge (1), knees (3), rope (8)
    key_loc(ik_l, 1, Vector((0.10, -0.34, 0.40)))
    key_loc(pole_l, 1, Vector((0.5, 0.05, 0.15)))
    for c, f, v in ((ik_lc, 1, 0.0), (ik_lc, F(0.45), 0.0), (ik_lc, F(0.95), 1.0), (ik_lc, F(3.3), 1.0), (ik_lc, F(3.6), 0.0),
                    (ik_rc, 1, 0.0), (ik_rc, F(7.2), 0.0)):
        A.key_influence(c, f, v)
    scene.frame_set(F(7.6))
    bpy.context.view_layer.update()
    inv = root.matrix_world.inverted()
    for tgt, pole, s, sx in ((ik_l, pole_l, "L", 1), (ik_r, pole_r, "R", -1)):
        kn = inv @ R.world(f"lowerleg01.{s}", tail=False)
        key_loc(tgt, s3[0], kn + Vector((0.05 * sx, -0.07, 0.02)))
        key_loc(pole, s3[0], Vector((0.55 * sx, 0.1, 0.2)))
    for c in (ik_lc, ik_rc):
        A.key_influence(c, F(7.25), 0.0)
        A.key_influence(c, F(7.6), 1.0)
        A.key_influence(c, s3[1], 1.0)
    A.key_influence(ik_lc, s8[0], 0.0)
    scene.frame_set(s8[0] + 5)
    bpy.context.view_layer.update()
    inv = root.matrix_world.inverted()
    sh = R.world("upperarm01.R", tail=False)
    grip = Vector((ROPE.x + 0.035, ROPE.y + 0.035, sh.z + 0.12))
    key_loc(ik_r, s8[0], inv @ grip)
    key_loc(pole_r, s8[0], Vector((-0.6, 0.2, 0.1)))
    A.key_influence(ik_rc, s8[0], 1.0)
    A.key_influence(ik_rc, s8[1], 1.0)
    for ob in (ik_l, ik_r, pole_l, pole_r):
        A.set_interp(ob, "CONSTANT")
    A.curl_fingers(arm, "R", 40)
    A.curl_fingers(arm, "L", 30)
    # aching joints
    for g in glows:
        A.key_scale(g, 1, 0.0)
        A.key_scale(g, F(7.2), 0.0)
        for sec, s in ((7.3, 0.16), (7.6, 0.11), (7.95, 0.17), (8.3, 0.1), (8.6, 0.15), (8.8, 0.12)):
            A.key_scale(g, F(sec), s)

    # ------------------------------------------------ evaluate the diver: regulator + face per frame
    regpos, facepos, hippos, gaugepos = {}, {}, {}, {}
    for a, b in (s1, s2, s3, s8):
        for f in range(a, b + 1):
            scene.frame_set(f)
            regpos[f] = reg.matrix_world.translation.copy()
            facepos[f] = root.matrix_world @ Vector((0, -0.06, 0.62))
            hippos[f] = root.matrix_world.translation.copy()
            gaugepos[f] = gauge.matrix_world.translation.copy()

    def reg_at(f):
        if f in regpos:
            return regpos[f]
        ks = [k_ for k_ in regpos if k_ <= f]
        return regpos[max(ks)] if ks else regpos[min(regpos)]

    bme = ico_mesh("DIV_BUBMESH", 2)
    bme.materials.append(bubble_mat("DIV_BUBM"))
    bubbles = []
    for bi, tb in enumerate((0.3, 2.7, 3.5, 4.2, 4.9, 5.6, 6.2, 6.9, 27.2, 30.9, 33.0)):
        rnd = random.Random(100 + bi)
        for i in range(16):
            f0 = F(tb + rnd.uniform(0, 0.4))
            src = reg_at(f0) + Vector((rnd.uniform(-0.04, 0.04), rnd.uniform(-0.02, 0.02), rnd.uniform(-0.01, 0.02)))
            ob = link(bpy.data.objects.new(f"DIV_BUB_{bi}_{i}", bme), gear)
            r = rnd.uniform(0.008, 0.028)
            vz = rnd.uniform(0.7, 1.2)
            ph = rnd.uniform(0, 6.28)
            drift = Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), 0)) * 0.08
            A.key_scale(ob, 1, 0.0)
            A.key_scale(ob, f0 - 1, 0.0)
            life = int(2.4 * FPS)
            for j in range(0, life + 1, 2):
                tt = j / FPS
                key_loc(ob, f0 + j, src + Vector((0.03 * math.sin(tt * 9 + ph), 0.03 * math.cos(tt * 7 + ph),
                                                  vz * tt + 0.15 * tt * tt)) + drift * tt)
                A.key_scale(ob, f0 + j, r * (1 + 0.4 * tt))
            A.key_scale(ob, f0 + life + 1, 0.0)
            bubbles.append(ob)

    # ------------------------------------------------ vessel: blood flow, nitrogen, bubbles (4, 7)
    s4, s7 = SR(4), SR(7)

    def flow7(t):
        if t < 24.6:
            return t - 22.75
        u = min(t, 25.6) - 24.6
        d = 24.6 - 22.75 + u - 0.4 * u * u
        return d + max(0.0, t - 25.6) * 0.2

    def bub_r(i, t):
        return SITES[i][1] * smooth01((t - 23.95 - 0.15 * i) / 1.5)

    for ob, p0, r0, w in vx["cells"]:
        for a, b, dist in ((s4[0], s4[1], lambda t: t - 8.8), (s7[0], s7[1], flow7)):
            for f in range(a, b + 1):
                t = (f - 1) / FPS
                y = (p0.y + 6.5 + dist(t)) % 13.0 - 6.5
                p = Vector((p0.x, y, p0.z))
                if a == s7[0]:
                    for i, (c, _) in enumerate(SITES):
                        rb = bub_r(i, t)
                        if rb > 0.01:
                            d = p - c
                            if d.length < rb + 0.17:
                                p = c + d.normalized() * (rb + 0.17)
                    rr = math.hypot(p.x, p.z)
                    if rr > 0.84:
                        p.x, p.z = p.x * 0.84 / rr, p.z * 0.84 / rr
                key_loc(ob, f, VX_O + p)
                key_rot(ob, f, tuple(r0 + w * t))
        A.set_interp(ob, "LINEAR")
    for ob, start, tgt, t0, ph in vx["dots_a"]:
        for f in range(s4[0], s4[1] + 1, 2):
            t = (f - 1) / FPS
            u = smooth01((t - t0) / 1.2)
            p = start.lerp(tgt, u) + Vector((0.02 * math.sin(t * 3 + ph), 0, 0.02 * math.cos(t * 2.5 + ph)))
            if t > t0 + 1.2:
                p.y += (t - t0 - 1.2) * 0.6
            key_loc(ob, f, VX_O + p)
            grow = smooth01((t - 9.3 - ph * 0.08) / 0.5)
            A.key_scale(ob, f, 0.055 * grow * (1 - 0.7 * smooth01((t - t0 - 1.0) / 0.5)))
    for ob, p0, dl, ph in vx["dots_b"]:
        best = min(range(len(SITES)), key=lambda i: (SITES[i][0] - p0).length)
        site = SITES[best][0]
        for f in range(s7[0], s7[1] + 1, 2):
            t = (f - 1) / FPS
            p = p0 + Vector((0.02 * math.sin(t * 3 + ph), flow7(min(t, 23.82)) * 0.6, 0.02 * math.cos(t * 2.5 + ph)))
            u = smooth01((t - 23.82 - dl) / 0.6)
            p = p.lerp(site, u)
            key_loc(ob, f, VX_O + p)
            A.key_scale(ob, f, 0.017 * (1 - smooth01((t - 23.82 - dl - 0.45) / 0.2)))
    for i, b in enumerate(vx["bubbles"]):
        A.key_scale(b, 1, 0.0)
        for f in range(s7[0], s7[1] + 1, 2):
            t = (f - 1) / FPS
            r = bub_r(i, t)
            b.scale = (r * (1 + 0.04 * math.sin(t * 7 + i)), r, r * (1 + 0.04 * math.cos(t * 6 + i)))
            b.keyframe_insert("scale", frame=f)
    for g in vx["pains"]:
        A.key_scale(g, 1, 0.0)
        A.key_scale(g, F(25.6), 0.0)
        for sec, s in ((25.85, 1.3), (26.1, 0.9), (26.35, 1.4), (26.76, 1.0)):
            A.key_scale(g, F(sec), s)
    for sec, e in ((25.6, 0.0), (25.85, 1.2), (26.1, 0.3), (26.35, 1.4), (26.76, 0.6)):
        key_emit(vx["wall"], F(sec), e)
    for ob, base, side in vx["arrows"]:
        far = Vector((0, 0, 3.6 * side))
        near = Vector((0, 0, 2.55 * side))
        press = Vector((0, 0, 2.25 * side))
        for sec, v in ((8.8, far), (10.9, far), (11.3, near), (11.6, near), (11.75, press), (12.05, near),
                       (12.7, near), (12.85, press), (13.15, near)):
            key_loc(ob, F(sec), VX_O + base + v)

    # ------------------------------------------------ soda: still gas, cap twist + pop, fizz, foam (5, 6)
    piv = sd["piv"]
    base_piv = SD_O + Vector((0, 0, 2.33))
    key_loc(piv, 1, base_piv)
    key_rot(piv, 1, (0, 0, 0))
    key_rot(piv, F(20.85), (0, 0, 0))
    key_loc(piv, F(20.85), base_piv)
    key_rot(piv, F(21.5), (0, 0, -1.4 * math.pi))
    key_loc(piv, F(21.5), base_piv + Vector((0, 0, 0.03)))
    key_loc(piv, F(21.58), base_piv + Vector((0, 0, 0.05)))
    key_rot(piv, F(21.58), (0, 0, -1.45 * math.pi))
    key_loc(piv, F(21.95), base_piv + Vector((0.35, -0.1, 1.7)))
    key_rot(piv, F(21.95), (math.radians(400), 0, -1.6 * math.pi))
    key_loc(piv, F(22.4), base_piv + Vector((0.55, -0.15, 2.6)))
    key_rot(piv, F(22.4), (math.radians(700), 0, -1.7 * math.pi))
    T_POP = 21.6
    for gob, bob, p, dl, rmax, ph in sd["gas"]:
        tb = T_POP + dl
        for f in range(SR(5)[0], SR(6)[1] + 1, 2):
            t = (f - 1) / FPS
            if gob:
                q = p + Vector((0.004 * math.sin(t * 1.3 + ph), 0.004 * math.cos(t * 1.1 + ph), 0))
                key_loc(gob, f, SD_O + q)
                A.key_scale(gob, f, 0.005 * (1 - smooth01((t - tb) / 0.15)))
            if t < tb:
                A.key_scale(bob, f, 0.0)
                key_loc(bob, f, SD_O + p)
                continue
            u = t - tb
            z = p.z + 0.2 * u + 1.2 * u * u
            r = rmax * min(1.0, 0.3 + u * 2.0)
            gone = z > 1.93
            q = Vector((p.x + 0.01 * math.sin(u * 15 + ph), p.y + 0.01 * math.cos(u * 13 + ph), min(z, 1.93)))
            key_loc(bob, f, SD_O + q)
            A.key_scale(bob, f, 0.0 if gone else r)
    for ob, a, rr, h, r, dl in sd["foam"]:
        for f in range(SR(6)[0], SR(6)[1] + 1, 2):
            t = (f - 1) / FPS
            u = smooth01((t - T_POP - 0.05 - dl) / 0.6)
            p = Vector((rr * u * math.cos(a), rr * u * math.sin(a), 2.28 + h * u))
            key_loc(ob, f, SD_O + p)
            A.key_scale(ob, f, r * u)
    puff = sd["puff"]
    A.key_scale(puff, 1, 0.0)
    A.key_scale(puff, F(T_POP) - 1, 0.0)
    A.key_scale(puff, F(T_POP + 0.05), 0.35)
    A.key_scale(puff, F(T_POP + 0.5), 0.75)
    pm = puff.data.materials[0]
    key_fade(pm, F(T_POP), 1.0)
    key_fade(pm, F(T_POP + 0.55), 0.0)

    # ------------------------------------------------ visibility
    diver_objs = [o for o in zobjs.values() if o.type == "MESH" and not o.hide_render] + objs_in(gear)
    key_vis(objs_in(reef["col"]) + reef["lights"] + diver_objs, ranges(1, 2, 3, 8), frame_end)
    key_vis(objs_in(vx["col"]) + vx["lights"], ranges(4, 7), frame_end)
    key_vis(objs_in(sd["col"]) + sd["lights"], ranges(5, 6), frame_end)

    # ------------------------------------------------ cameras
    cam_at(1, Vector((1.6, -1.0, 2.6)), Vector((0, 2.0, 2.4)), 26)
    cam_at(2, Vector((2.8, 0.6, 2.0)), Vector((0, 1.2, 3.0)), 24)
    cam_at(3, Vector((1.4, -1.6, 13.6)), Vector((0.0, 0.75, 14.25)), 30)
    cam_at(4, VX_O + Vector((6.2, -0.4, 0.5)), VX_O + Vector((-0.35, 0, 0)), 30)
    cam_at(5, SD_O + Vector((2.0, -3.7, 1.5)), SD_O + Vector((0, 0, 1.2)), 36)
    cam_at(6, SD_O + Vector((1.35, -2.6, 1.95)), SD_O + Vector((0, 0, 1.85)), 40)
    cam_at(7, VX_O + Vector((4.3, 0.6, 0.35)), VX_O + Vector((-0.4, 0.4, 0.0)), 34)
    cam_at(8, HOLD + Vector((2.2, -2.4, 0.4)), HOLD + Vector((0, 0, 0.4)), 30)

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

    def cam1(f, a, b):
        e = smooth01(((f - a) / FPS - 0.2) / ((b - a) / FPS - 0.2))
        fc = facepos[f]
        return (fc + Vector((1.25, -2.3, 0.2)).lerp(Vector((0.55, -0.95, 0.02)), e),
                fc.lerp(gaugepos[f], 0.25 + 0.4 * e), 28 + 8 * e)

    def cam2(f, a, b):
        lag = max(a, f - 5)
        h = hippos[lag]
        return Vector((2.0, h.y - 0.8, h.z - 0.75)), hippos[f] + Vector((0, 0, 0.5)), 24

    def cam8(f, a, b):
        e = smooth01(((f - a) / FPS - 0.6) / ((b - a) / FPS - 0.6))
        return (HOLD + Vector((2.2, -2.4, 0.4)).lerp(Vector((5.2, -7.2, -1.4)), e),
                HOLD + Vector((0, 0, 0.4)).lerp(Vector((-0.3, 0.6, 1.8)), e), 30 - 8 * e)

    track(1, cam1)
    track(2, cam2)
    track(8, cam8)
    h3 = hippos[F(7.5)]
    c3, f3 = bpy.data.objects["CAM_S03"], bpy.data.objects["FOCUS_S03"]
    for f in range(s3[0], s3[1] + 1):
        e = smooth01((f - s3[0]) / (s3[1] - s3[0]))
        c3.location = h3 + Vector((1.5, -2.5, -0.7)).lerp(Vector((1.1, -1.9, -0.55)), e)
        c3.keyframe_insert("location", frame=f)
        f3.location = hippos[f] + Vector((0, 0, 0.25))
        f3.keyframe_insert("location", frame=f)
    for sid in SHOTS:
        bpy.data.objects[f"CAM_S{sid:02d}"].data.clip_end = 1000.0
    Cm = lambda sid: bpy.data.objects[f"CAM_S{sid:02d}"]  # noqa: E731
    A.add_shake(Cm(2), F(3.4), F(6.0), 0.012, 6, decay=0.0, seed=2)
    A.add_shake(Cm(3), F(7.25), F(7.9), 0.02, 10, decay=3.0, seed=3)
    A.add_shake(Cm(6), F(21.58), F(22.3), 0.02, 12, decay=4.0, seed=6)
    A.add_shake(Cm(7), F(25.82), F(26.5), 0.015, 10, decay=3.0, seed=7)

    scene.camera = Cm(1)
    os.makedirs(P.SCENES_DIR, exist_ok=True)
    out = os.path.join(P.SCENES_DIR, f"{PROJECT}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"[dive] saved {out} ({frame_end} frames)")


main()
