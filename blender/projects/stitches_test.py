"""
Quality-test scene: "How stitches heal a cut" (original build, own script and design).

    blender --background --python blender/projects/stitches_test.py

Builds blender/scenes/stitches-test.blend from studio/public/projects/stitches-test/shots.json:
  * a procedural limb (dense mesh, skin shader with SSS, pores, body hair)
  * a Geometry Nodes wound: open groove that zips shut as stitches go in, swelling
  * a curved needle that rotates through the tissue, 7 interrupted stitches with knots
  * a cross-section block for shot 3: skin layers, collagen fibres, growing vessels
  * one camera per shot (CAM_S01..), bound to timeline markers

Then render with the normal pipeline:
    blender --background --python blender/pipeline.py -- render --project stitches-test --engine cycles
"""

import json
import math
import os
import sys

import bmesh
import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import pipeline as P  # noqa: E402

PROJECT = "stitches-test"
DATA = json.load(open(os.path.join(P.PROJECTS_DIR, PROJECT, "shots.json"), encoding="utf-8"))
FPS = DATA["fps"]
SHOTS = {s["id"]: s for s in DATA["shots"]}
SR = lambda sid: P.shot_frames(SHOTS[sid], FPS)  # noqa: E731
F = lambda sec: round(sec * FPS) + 1  # noqa: E731  (seconds -> frame, frame 1 = 0 s)

# Limb geometry ---------------------------------------------------------------
WOUND_HALF = 1.3          # half length of the cut along Z
STITCH_Z = [1.05 - k * 0.35 for k in range(7)]
STITCH_T = [0.45 + k * 0.72 for k in range(7)]   # seconds (shot 1)
STITCH_HALF = 0.15        # stitch half width across the cut (arc length)
NEEDLE_R = 0.165


def radius(z):
    """Calf-like profile: slight bulge above the middle."""
    return 1.0 + 0.10 * np.exp(-((z - 0.6) / 1.6) ** 2)


def surface_point(s, z, lift=0.0):
    r = float(radius(z)) + lift
    phi = s / float(radius(z))
    return (r * math.sin(phi), -r * math.cos(phi), z)


# ---------------------------------------------------------------- materials

def node_mat(name):
    mat = bpy.data.materials.new(name)
    nt = P.ensure_nodes(mat)
    return mat, nt, nt.nodes.get("Principled BSDF")


def attr(nt, name):
    n = nt.nodes.new("ShaderNodeAttribute")
    n.attribute_name = name
    return n.outputs["Fac"]


def mix_color(nt, fac, a, b):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    for sock, v in ((n.inputs[0], fac),):
        if isinstance(v, (int, float)):
            sock.default_value = v
        else:
            nt.links.new(v, sock)
    for idx, v in ((6, a), (7, b)):
        if isinstance(v, tuple):
            n.inputs[idx].default_value = v
        else:
            nt.links.new(v, n.inputs[idx])
    return n.outputs[2]


def math_node(nt, op, a, b=None, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    for sock, v in ((n.inputs[0], a), (n.inputs[1], b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            sock.default_value = v
        else:
            nt.links.new(v, sock)
    return n.outputs[0]


def value_node(nt, name, v):
    n = nt.nodes.new("ShaderNodeValue")
    n.name = n.label = name
    n.outputs[0].default_value = v
    return n


def skin_bump(nt, strength, mask_inv=None):
    tex = nt.nodes.new("ShaderNodeTexCoord")
    pores = nt.nodes.new("ShaderNodeTexNoise")
    P.set_input(pores, ["Scale"], 260.0)
    P.set_input(pores, ["Detail"], 4.0)
    nt.links.new(tex.outputs["Object"], pores.inputs["Vector"])
    cells = nt.nodes.new("ShaderNodeTexVoronoi")
    P.set_input(cells, ["Scale"], 38.0)
    nt.links.new(tex.outputs["Object"], cells.inputs["Vector"])
    if "feature" in dir(cells):
        cells.feature = "DISTANCE_TO_EDGE"
    height = math_node(nt, "ADD", pores.outputs["Fac"], math_node(nt, "MULTIPLY", cells.outputs["Distance"], 0.6))
    bump = nt.nodes.new("ShaderNodeBump")
    if mask_inv is not None:
        nt.links.new(math_node(nt, "MULTIPLY", mask_inv, strength), bump.inputs["Strength"])
    else:
        P.set_input(bump, ["Strength"], strength)
    P.set_input(bump, ["Distance"], 0.02)
    nt.links.new(height, bump.inputs["Height"])
    return bump.outputs["Normal"]


def limb_material():
    mat, nt, bsdf = node_mat("LIMB_SKIN")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    tone = nt.nodes.new("ShaderNodeTexNoise")
    P.set_input(tone, ["Scale"], 3.0)
    P.set_input(tone, ["Detail"], 3.0)
    nt.links.new(tex.outputs["Object"], tone.inputs["Vector"])
    base = mix_color(nt, tone.outputs["Fac"], (0.83, 0.52, 0.38, 1), (0.74, 0.42, 0.31, 1))

    inflame = value_node(nt, "Inflame", 0.0)
    scar = value_node(nt, "Scar", 0.0)
    red = math_node(nt, "MULTIPLY", attr(nt, "redmask"), inflame.outputs[0], clamp=True)
    col = mix_color(nt, red, base, (0.80, 0.22, 0.18, 1))
    # Scar: thin pink line along the closed cut.
    s_abs = math_node(nt, "ABSOLUTE", attr(nt, "s"))
    scar_line = math_node(nt, "MULTIPLY",
                          math_node(nt, "EXPONENT", math_node(nt, "MULTIPLY", math_node(nt, "POWER", math_node(nt, "DIVIDE", s_abs, 0.03), 2.0), -1.0)),
                          attr(nt, "env"))
    col = mix_color(nt, math_node(nt, "MULTIPLY", scar_line, scar.outputs[0], clamp=True), col, (0.86, 0.45, 0.45, 1))
    flesh = attr(nt, "flesh")
    col = mix_color(nt, flesh, col, (0.40, 0.03, 0.035, 1))
    nt.links.new(col, bsdf.inputs["Base Color"])

    rough = nt.nodes.new("ShaderNodeMapRange")
    nt.links.new(flesh, rough.inputs[0])
    rough.inputs[3].default_value = 0.48
    rough.inputs[4].default_value = 0.14
    nt.links.new(rough.outputs[0], bsdf.inputs["Roughness"])

    P.set_input(bsdf, ["Subsurface Weight", "Subsurface"], 0.3)
    P.set_input(bsdf, ["Subsurface Radius"], (1.0, 0.32, 0.16))
    P.set_input(bsdf, ["Subsurface Scale"], 0.05)
    P.set_input(bsdf, ["Specular IOR Level"], 0.45)
    inv = math_node(nt, "SUBTRACT", 1.0, flesh)
    nt.links.new(skin_bump(nt, 0.22, inv), bsdf.inputs["Normal"])
    return mat


def simple_mat(name, color, rough=0.5, sss=0.0, metal=0.0, emit=0.0, bump=0.0, bump_scale=40.0):
    mat, nt, bsdf = node_mat(name)
    P.set_input(bsdf, ["Base Color"], color)
    P.set_input(bsdf, ["Roughness"], rough)
    P.set_input(bsdf, ["Metallic"], metal)
    if sss:
        P.set_input(bsdf, ["Subsurface Weight", "Subsurface"], sss)
        P.set_input(bsdf, ["Subsurface Radius"], (1.0, 0.35, 0.2))
        P.set_input(bsdf, ["Subsurface Scale"], 0.03)
    if emit:
        P.set_input(bsdf, ["Emission Color", "Emission"], color)
        P.set_input(bsdf, ["Emission Strength"], emit)
    if bump:
        tex = nt.nodes.new("ShaderNodeTexCoord")
        vor = nt.nodes.new("ShaderNodeTexVoronoi")
        P.set_input(vor, ["Scale"], bump_scale)
        nt.links.new(tex.outputs["Object"], vor.inputs["Vector"])
        b = nt.nodes.new("ShaderNodeBump")
        P.set_input(b, ["Strength"], bump)
        nt.links.new(vor.outputs["Distance"], b.inputs["Height"])
        nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


# ------------------------------------------------------------------- limb mesh

def build_limb(col):
    nphi, nz = 640, 400
    u = (np.arange(nphi) / nphi) * 2 * np.pi - np.pi
    phi = u - 0.72 * np.sin(u)                       # dense near the front (phi = 0)
    w = np.linspace(-1.0, 1.0, nz)
    z = 3.6 * (w - 0.62 / np.pi * np.sin(np.pi * w))  # dense near the wound (z = 0)
    PHI, Z = np.meshgrid(phi, z)                     # (nz, nphi)
    R = radius(Z)
    X = R * np.sin(PHI)
    Y = -R * np.cos(PHI)
    verts = np.stack([X, Y, Z], axis=-1).reshape(-1, 3)

    i = np.arange(nz - 1)[:, None] * nphi
    j = np.arange(nphi)[None, :]
    jn = (j + 1) % nphi
    a, b, c, d = i + j, i + jn, i + nphi + jn, i + nphi + j
    faces = np.stack([a, b, c, d], axis=-1).reshape(-1, 4)

    me = bpy.data.meshes.new("LIMB")
    me.from_pydata(verts.tolist(), [], faces.tolist())
    me.update()
    for p in me.polygons:
        p.use_smooth = True
    s = (R * PHI).ravel().astype(np.float32)
    for name, arr in (("s", s), ("wz", Z.ravel().astype(np.float32))):
        a_ = me.attributes.new(name, "FLOAT", "POINT")
        a_.data.foreach_set("value", arr)
    obj = bpy.data.objects.new("LIMB", me)
    col.objects.link(obj)
    obj.data.materials.append(limb_material())

    # Hair density: none on and right next to the cut.
    env = np.clip((WOUND_HALF + 0.4 - np.abs(Z.ravel())) / 0.3, 0, 1)
    dens = 1 - np.exp(-(s / 0.28) ** 2) * env
    vg = obj.vertex_groups.new(name="hair")
    for level in np.linspace(0.1, 1.0, 10):
        idx = np.nonzero(np.abs(dens - level) <= 0.05)[0].tolist()
        if idx:
            vg.add(idx, float(level), "REPLACE")
    return obj


def add_hair(obj):
    try:
        mod = obj.modifiers.new("Hair", "PARTICLE_SYSTEM")
        ps = mod.particle_system
        st = ps.settings
        st.type = "HAIR"
        st.count = 2300
        st.use_advanced_hair = True
        # Leg hair lies down along the limb: small normal push, mostly pointing -Z.
        st.normal_factor = 0.03
        st.object_align_factor = (0.0, 0.0, -0.05)
        st.factor_random = 0.02
        st.brownian_factor = 0.004
        ps.vertex_group_density = "hair"
        for attr_name, v in (("root_radius", 0.0026), ("tip_radius", 0.0003), ("radius_scale", 1.0)):
            if hasattr(st, attr_name):
                setattr(st, attr_name, v)
        st.display_step = 3
        st.render_step = 4
        hair_mat = simple_mat("HAIR", (0.20, 0.12, 0.07, 1), rough=0.4)
        obj.data.materials.append(hair_mat)
        st.material = len(obj.data.materials)
        # Lay the hairs down: gravity-like comb toward -Z by a negative Z field.
        st.effector_weights.gravity = 0.0
        st.kink = "NO"
        print("[stitches] body hair added")
    except Exception as e:  # particle hair may change between Blender versions
        print(f"[stitches] body hair skipped: {e}")


# ----------------------------------------------------------- geometry nodes

class GN:
    """Tiny helper to wire Geometry Nodes from Python."""

    def __init__(self, name):
        self.ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
        self.n = self.ng.nodes
        self.l = self.ng.links

    def sock(self, name, kind, inout="INPUT", default=None):
        it = self.ng.interface.new_socket(name=name, in_out=inout, socket_type=kind)
        if default is not None and hasattr(it, "default_value"):
            it.default_value = default
        return it

    def _in(self, sock, v):
        if isinstance(v, (int, float)):
            sock.default_value = v
        elif v is not None:
            self.l.new(v, sock)

    def m(self, op, a, b=None, c=None):
        node = self.n.new("ShaderNodeMath")
        node.operation = op
        self._in(node.inputs[0], a)
        self._in(node.inputs[1], b)
        if c is not None:
            self._in(node.inputs[2], c)
        return node.outputs[0]

    def maprange(self, v, fmin, fmax, tmin, tmax, smooth=True):
        node = self.n.new("ShaderNodeMapRange")
        node.interpolation_type = "SMOOTHSTEP" if smooth else "LINEAR"
        node.clamp = True
        for i, x in enumerate((v, fmin, fmax, tmin, tmax)):
            self._in(node.inputs[i], x)
        return node.outputs[0]

    def named(self, name):
        node = self.n.new("GeometryNodeInputNamedAttribute")
        node.data_type = "FLOAT"
        node.inputs["Name"].default_value = name
        return node.outputs["Attribute"]


def wound_modifier(obj):
    g = GN("WoundDeform")
    g.sock("Geometry", "NodeSocketGeometry")
    g.sock("Front", "NodeSocketFloat", default=2.0)
    g.sock("Open", "NodeSocketFloat", default=1.0)
    g.sock("Swell", "NodeSocketFloat", default=0.0)
    g.sock("Geometry", "NodeSocketGeometry", "OUTPUT")
    gin = g.n.new("NodeGroupInput")
    gout = g.n.new("NodeGroupOutput")

    s = g.named("s")
    wz = g.named("wz")
    s_abs = g.m("ABSOLUTE", s)
    z_abs = g.m("ABSOLUTE", wz)
    env = g.maprange(z_abs, WOUND_HALF - 0.2, WOUND_HALF + 0.1, 1.0, 0.0)
    env_soft = g.maprange(z_abs, 0.9, 2.2, 1.0, 0.0)
    front = gin.outputs["Front"]
    openz = g.maprange(wz, g.m("SUBTRACT", front, 0.14), g.m("ADD", front, 0.14), 1.0, 0.0)
    op = g.m("MULTIPLY", g.m("MULTIPLY", openz, gin.outputs["Open"]), env)

    hw = g.m("ADD", 0.012, g.m("MULTIPLY", op, 0.10))
    depth = g.m("MULTIPLY", env, g.m("ADD", 0.012, g.m("MULTIPLY", op, 0.15)))
    prof = g.m("MAXIMUM", g.m("SUBTRACT", 1.0, g.m("DIVIDE", s_abs, hw)), 0.0)
    groove = g.m("MULTIPLY", g.m("POWER", prof, 1.6), g.m("MULTIPLY", depth, -1.0))
    # Fleshy lips at the edges of the open cut.
    lip_x = g.m("DIVIDE", g.m("SUBTRACT", s_abs, hw), 0.045)
    lip = g.m("MULTIPLY", g.m("MULTIPLY", op, 0.022),
              g.m("EXPONENT", g.m("MULTIPLY", g.m("POWER", lip_x, 2.0), -1.0)))
    gauss_s = g.m("EXPONENT", g.m("MULTIPLY", g.m("POWER", g.m("DIVIDE", s, 0.42), 2.0), -1.0))
    swell = g.m("MULTIPLY", g.m("MULTIPLY", gin.outputs["Swell"], 0.03), g.m("MULTIPLY", gauss_s, env_soft))
    disp = g.m("ADD", g.m("ADD", groove, lip), swell)

    pos = g.n.new("GeometryNodeInputPosition")
    sep = g.n.new("ShaderNodeSeparateXYZ")
    g.l.new(pos.outputs[0], sep.inputs[0])
    comb = g.n.new("ShaderNodeCombineXYZ")
    g.l.new(sep.outputs[0], comb.inputs[0])
    g.l.new(sep.outputs[1], comb.inputs[1])
    norm = g.n.new("ShaderNodeVectorMath")
    norm.operation = "NORMALIZE"
    g.l.new(comb.outputs[0], norm.inputs[0])
    scale = g.n.new("ShaderNodeVectorMath")
    scale.operation = "SCALE"
    g.l.new(norm.outputs[0], scale.inputs[0])
    g.l.new(disp, scale.inputs["Scale"])
    setpos = g.n.new("GeometryNodeSetPosition")
    g.l.new(gin.outputs["Geometry"], setpos.inputs["Geometry"])
    g.l.new(scale.outputs[0], setpos.inputs["Offset"])

    # Masks for the shader.
    flesh = g.m("MULTIPLY",
                g.maprange(s_abs, g.m("MULTIPLY", hw, 0.95), g.m("MULTIPLY", hw, 0.35), 0.0, 1.0),
                g.m("MULTIPLY", env, g.m("ADD", 0.55, g.m("MINIMUM", g.m("MULTIPLY", op, 6.0), 0.45))))
    redmask = g.m("MULTIPLY", g.m("EXPONENT", g.m("MULTIPLY", g.m("POWER", g.m("DIVIDE", s, 0.36), 2.0), -1.0)), env_soft)
    geo = setpos.outputs["Geometry"]
    for name, val in (("flesh", flesh), ("redmask", redmask), ("env", env)):
        st = g.n.new("GeometryNodeStoreNamedAttribute")
        st.data_type = "FLOAT"
        st.domain = "POINT"
        g.l.new(geo, st.inputs["Geometry"])
        st.inputs["Name"].default_value = name
        g.l.new(val, st.inputs["Value"])
        geo = st.outputs["Geometry"]
    g.l.new(geo, gout.inputs[0])

    mod = obj.modifiers.new("Wound", "NODES")
    mod.node_group = g.ng
    ids = {it.name: it.identifier for it in g.ng.interface.items_tree
           if getattr(it, "in_out", None) == "INPUT" and it.socket_type != "NodeSocketGeometry"}
    return mod, ids


def key_mod(obj, mod, ident, frame, value):
    """Keyframe a Geometry Nodes modifier input (Blender 5.x API, with 4.x fallback)."""
    props = getattr(mod, "properties", None)
    if props is not None and hasattr(props.inputs, ident):
        sock = getattr(props.inputs, ident)
        sock.value = value
        obj.keyframe_insert(data_path=sock.path_from_id("value"), frame=frame)
    else:
        mod[ident] = value
        obj.keyframe_insert(data_path=f'modifiers["{mod.name}"]["{ident}"]', frame=frame)


# ------------------------------------------------------------------ curves

def poly_curve(name, pts, bevel, mat, col, closed=False, resolution=12):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = bevel
    cu.bevel_resolution = 4
    cu.use_fill_caps = True
    cu.resolution_u = resolution
    sp = cu.splines.new("NURBS")
    sp.points.add(len(pts) - 1)
    for p, co in zip(sp.points, pts):
        p.co = (co[0], co[1], co[2], 1.0)
    sp.use_endpoint_u = True
    sp.order_u = 4 if len(pts) >= 4 else len(pts)
    sp.use_cyclic_u = closed
    ob = bpy.data.objects.new(name, cu)
    col.objects.link(ob)
    ob.data.materials.append(mat)
    return ob


def key_grow(curve_obj, f0, f1):
    cu = curve_obj.data
    cu.bevel_factor_end = 0.0
    cu.keyframe_insert("bevel_factor_end", frame=f0)
    cu.bevel_factor_end = 1.0
    cu.keyframe_insert("bevel_factor_end", frame=f1)


def key_scale(obj, frame, v):
    obj.scale = (v, v, v)
    obj.keyframe_insert("scale", frame=frame)


# ----------------------------------------------------------- needle+stitches

def build_needle(col):
    steel = simple_mat("STEEL", (0.85, 0.86, 0.88, 1), rough=0.18, metal=1.0)
    pts = []
    for k in range(25):
        th = math.radians(150 * k / 24)
        pts.append((NEEDLE_R * math.cos(th), NEEDLE_R * math.sin(th), 0.0))
    needle = poly_curve("NEEDLE", pts, 0.0105, steel, col)
    # Taper to a point at the tip (start of the curve).
    taper = bpy.data.curves.new("NEEDLE_TAPER", "CURVE")
    tsp = taper.splines.new("POLY")
    tsp.points.add(3)
    for p, co in zip(tsp.points, ((0, 0.0), (0.12, 0.8), (0.4, 1.0), (1.0, 1.0))):
        p.co = (co[0], co[1], 0, 1)
    tobj = bpy.data.objects.new("NEEDLE_TAPER", taper)
    col.objects.link(tobj)
    tobj.hide_render = True
    tobj.hide_viewport = True
    needle.data.taper_object = tobj

    pivot = bpy.data.objects.new("NEEDLE_PIVOT", None)
    col.objects.link(pivot)
    needle.parent = pivot

    def place(frame, k, angle_deg, out=0.0, up=0.0):
        x, y, z = surface_point(0.0, STITCH_Z[k])
        pivot.location = (x, y - out, z + up)
        pivot.rotation_euler = (0, 0, math.radians(angle_deg))
        pivot.keyframe_insert("location", frame=frame)
        pivot.keyframe_insert("rotation_euler", frame=frame)

    place(1, 0, 215, out=0.15, up=0.35)
    for k, t0 in enumerate(STITCH_T):
        a0 = 200 - 360 * k
        place(F(t0), k, a0)
        place(F(t0 + 0.42), k, a0 - 370)
    last = len(STITCH_T) - 1
    place(F(STITCH_T[-1] + 0.75), last, 200 - 360 * last - 400, out=0.9, up=0.8)
    return [pivot, needle]


def build_stitches(col):
    nylon = bpy.data.materials.get("NYLON")
    groups = []
    for k, z in enumerate(STITCH_Z):
        root = bpy.data.objects.new(f"STITCH_{k + 1}", None)
        col.objects.link(root)
        root.location = surface_point(0.0, z)
        pts = []
        for i in range(16):
            u = i / 15
            s = -STITCH_HALF + 2 * STITCH_HALF * u
            lift = 0.05 * math.sin(math.pi * u) ** 0.8 - 0.012
            p = surface_point(s, z + 0.012 * math.sin(math.pi * u), lift)
            pts.append(tuple(np.subtract(p, root.location)))
        arc = poly_curve(f"STITCH_{k + 1}_ARC", pts, 0.0105, nylon, col)
        arc.parent = root
        t_done = STITCH_T[k] + 0.42
        key_grow(arc, F(STITCH_T[k] + 0.25), F(t_done))

        knot_c = np.subtract(surface_point(0.05, z, 0.05), root.location)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=1, segments=16, ring_count=10, location=(0, 0, 0))
        knot = bpy.context.active_object
        knot.name = f"STITCH_{k + 1}_KNOT"
        for c in knot.users_collection:
            c.objects.unlink(knot)
        col.objects.link(knot)
        knot.data.materials.append(nylon)
        bpy.ops.object.shade_smooth()
        knot.parent = root
        knot.location = tuple(knot_c)
        knot.scale = (0.0, 0.0, 0.0)
        knot.keyframe_insert("scale", frame=F(t_done))
        knot.scale = (0.026, 0.02, 0.022)
        knot.keyframe_insert("scale", frame=F(t_done + 0.08))
        ends = []
        for sgn in (1, -1):
            tail = [tuple(knot_c),
                    tuple(np.add(knot_c, (0.018, -0.02, 0.012 * sgn))),
                    tuple(np.add(knot_c, (0.04, -0.03, 0.026 * sgn)))]
            e = poly_curve(f"STITCH_{k + 1}_END{sgn}", tail, 0.0085, nylon, col)
            e.parent = root
            key_grow(e, F(t_done), F(t_done + 0.1))
            ends.append(e)

        # Shot 4: pop off one by one.
        s4 = SHOTS[4]["start"]
        tp = s4 + 0.75 + k * 0.2
        root.keyframe_insert("location", frame=F(tp))
        key_scale(root, F(tp), 1.0)
        x, y, z0 = root.location
        root.location = (x, y - 0.45, z0 + 0.15)
        root.keyframe_insert("location", frame=F(tp + 0.25))
        key_scale(root, F(tp + 0.25), 0.0)
        groups.append([root, arc, knot] + ends)
    return groups


# ----------------------------------------------------------- cross-section

def build_section(col):
    objs = []
    epi = simple_mat("SEC_EPIDERMIS", (0.84, 0.53, 0.38, 1), rough=0.5, sss=0.2, bump=0.15, bump_scale=60)
    der = simple_mat("SEC_DERMIS", (0.86, 0.40, 0.42, 1), rough=0.55, sss=0.25, bump=0.25, bump_scale=25)
    fat = simple_mat("SEC_FAT", (0.95, 0.66, 0.12, 1), rough=0.35, sss=0.25, bump=0.9, bump_scale=9)
    clot = simple_mat("SEC_CLOT", (0.30, 0.02, 0.03, 1), rough=0.2, sss=0.3)
    layers = [("EPIDERMIS", epi, 0.55, 0.66), ("DERMIS", der, 0.0, 0.55), ("FAT", fat, -0.7, 0.0)]

    # Notch (lens-shaped wound channel) that shrinks to let tissue fill in.
    hwz = lambda zz: 0.03 + 0.10 * math.sin(math.pi * min(1.0, max(0.0, (0.70 - zz) / 0.62)))  # noqa: E731
    outline = [(-hwz(zz), zz) for zz in np.linspace(0.70, 0.08, 14)] + \
              [(hwz(zz), zz) for zz in np.linspace(0.08, 0.70, 14)]
    pivot = bpy.data.objects.new("NOTCH_PIVOT", None)
    col.objects.link(pivot)
    pivot.location = (0, 0, 0.70)

    def prism(name, y0, y1, shrink=1.0, ztop=0.70):
        n = len(outline)
        verts = [(x * shrink, y0, min(zz, ztop) - 0.70) for x, zz in outline] +                 [(x * shrink, y1, min(zz, ztop) - 0.70) for x, zz in outline]
        faces = [list(range(n))[::-1], list(range(n, 2 * n))]
        faces += [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
        me = bpy.data.meshes.new(name)
        me.from_pydata(verts, [], faces)
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)  # outward normals or the boolean does nothing
        bm.to_mesh(me)
        bm.free()
        me.update()
        ob = bpy.data.objects.new(name, me)
        col.objects.link(ob)
        ob.parent = pivot
        return ob

    cutter = prism("NOTCH_CUTTER", -0.8, 0.25)
    cutter.hide_render = True
    cutter.display_type = "WIRE"
    clot_ob = prism("NOTCH_CLOT", -0.47, 0.25, shrink=0.97, ztop=0.6)
    clot_ob.data.materials.append(clot)
    objs.append(clot_ob)

    for name, mat, z0, z1 in layers:
        bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, (z0 + z1) / 2))
        ob = bpy.context.active_object
        ob.name = f"SEC_{name}"
        ob.scale = (3.2, 1.0, z1 - z0)
        bpy.ops.object.transform_apply(scale=True)
        P.link_to(col, ob)
        ob.data.materials.append(mat)
        bool_mod = ob.modifiers.new("Notch", "BOOLEAN")
        bool_mod.operation = "DIFFERENCE"
        bool_mod.object = cutter
        if hasattr(bool_mod, "solver"):
            try:
                bool_mod.solver = "EXACT"
            except TypeError:
                pass
        bev = ob.modifiers.new("Bevel", "BEVEL")
        bev.width = 0.01
        bev.segments = 2
        objs.append(ob)

    s3a, s3b = SHOTS[3]["start"], SHOTS[3]["end"]
    pivot.scale = (1, 1, 1)
    pivot.keyframe_insert("scale", frame=F(s3a + 0.6))
    pivot.scale = (1, 1, 0.04)
    pivot.keyframe_insert("scale", frame=F(s3b - 0.3))

    yf = -0.506
    rng = np.random.default_rng(3)
    collagen = simple_mat("COLLAGEN", (0.97, 0.90, 0.72, 1), rough=0.4, emit=0.25)
    vessel = simple_mat("VESSEL", (0.78, 0.04, 0.05, 1), rough=0.3, emit=0.15, sss=0.2)
    vein = simple_mat("VEIN", (0.25, 0.12, 0.45, 1), rough=0.3)
    nylon = bpy.data.materials.get("NYLON")
    hair_m = bpy.data.materials.get("HAIR") or simple_mat("HAIR", (0.12, 0.07, 0.04, 1), rough=0.4)

    # Collagen fibres bridging the gap, bottom first.
    zs = np.sort(rng.uniform(0.12, 0.64, 46))
    for i, zz in enumerate(zs):
        half = hwz(zz) + 0.05
        pts = [(x, yf, zz + 0.012 * math.sin(9 * x + i)) for x in np.linspace(-half, half, 7)]
        fib = poly_curve(f"COLLAGEN_{i}", pts, 0.0055, collagen, col)
        t0 = s3a + 0.5 + 2.6 * i / len(zs)
        key_grow(fib, F(t0), F(t0 + 0.5))
        objs.append(fib)

    # Vessels growing up from the deep dermis into the healing area.
    for i, x0 in enumerate((-0.42, 0.05, 0.45)):
        trunk = [(x0, yf, 0.02)]
        x, zz = x0, 0.02
        for step in range(6):
            zz += 0.075
            x += (0.0 - x) * 0.16 + rng.uniform(-0.025, 0.025)
            trunk.append((x, yf, zz))
        v = poly_curve(f"VESSEL_{i}", trunk, 0.013, vessel, col)
        t0 = s3a + 0.7 + 0.25 * i
        key_grow(v, F(t0), F(t0 + 2.0))
        objs.append(v)
        for b in range(2):
            k = 2 + 2 * b
            bx, _, bz = trunk[k]
            sgn = 1 if (b + i) % 2 else -1
            br = [(bx, yf, bz), (bx + 0.04 * sgn, yf, bz + 0.05), (bx + 0.07 * sgn, yf, bz + 0.11)]
            bo = poly_curve(f"VESSEL_{i}_B{b}", br, 0.007, vessel, col)
            tb = t0 + 2.0 * k / 6
            key_grow(bo, F(tb), F(tb + 0.9))
            objs.append(bo)

    # Existing anatomy: horizontal vessels, hair follicles.
    for i, (zz, mat) in enumerate(((0.12, vessel), (0.18, vein), (-0.05, vessel))):
        pts = [(x, yf, zz + 0.03 * math.sin(3 * x + i)) for x in np.linspace(-1.6, 1.6, 12)]
        objs.append(poly_curve(f"PLEXUS_{i}", pts, 0.016, mat, col))
    for i, x0 in enumerate((-0.95, -0.6, 0.55, 0.9)):
        pts = [(x0 + 0.07, yf, 0.80), (x0 + 0.04, yf, 0.66), (x0 - 0.03, yf, 0.40), (x0 - 0.06, yf, 0.28)]
        objs.append(poly_curve(f"FOLLICLE_{i}", pts, 0.012, hair_m, col))

    # Fat globules: flattened spheres half-embedded in the cut face.
    globule_mat = simple_mat("SEC_GLOBULE", (1.0, 0.72, 0.10, 1), rough=0.25, sss=0.25)
    for i in range(70):
        gx, gz = rng.uniform(-1.5, 1.5), rng.uniform(-0.66, -0.05)
        rad = rng.uniform(0.05, 0.09)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=rad, segments=20, ring_count=12, location=(gx, -0.5, gz))
        gob = bpy.context.active_object
        gob.name = f"GLOBULE_{i}"
        gob.scale = (1.0, 0.35, 0.85)
        bpy.ops.object.shade_smooth()
        P.link_to(col, gob)
        gob.data.materials.append(globule_mat)
        objs.append(gob)

    # The stitch seen in section: a loop through the tissue under the cut.
    loop = []
    for k in range(20):
        a = math.pi * k / 19
        loop.append((-0.2 * math.cos(a), yf - 0.002, 0.66 - 0.36 * math.sin(a)))
    loop += [(0.12, yf - 0.002, 0.70), (0.0, yf - 0.002, 0.72), (-0.12, yf - 0.002, 0.70)]
    objs.append(poly_curve("SECTION_STITCH", loop, 0.011, nylon, col, closed=True))
    return objs + [cutter, pivot]


# ----------------------------------------------------------------- cameras

def make_camera(sid, target, frame_width, lens, az0, az1, el, push=1.0, fstop=None, zoom=1.0):
    first, last = SR(sid)
    data = bpy.data.cameras.new(f"CAM_S{sid:02d}")
    cam = bpy.data.objects.new(data.name, data)
    bpy.context.scene.collection.objects.link(cam)
    data.sensor_width = 36
    data.clip_start = 0.01
    data.lens = lens
    focus = bpy.data.objects.new(f"FOCUS_S{sid:02d}", None)
    bpy.context.scene.collection.objects.link(focus)
    focus.location = target
    if fstop:
        data.dof.use_dof = True
        data.dof.focus_object = focus
        data.dof.aperture_fstop = fstop
    tr = cam.constraints.new("TRACK_TO")
    tr.target = focus
    tr.track_axis = "TRACK_NEGATIVE_Z"
    tr.up_axis = "UP_Y"
    dist = frame_width * lens / 20.25
    for frame, az, d, ln in ((first, az0, dist, lens), (last, az1, dist * push, lens * zoom)):
        a, e = math.radians(az), math.radians(el)
        cam.location = (target[0] + d * math.cos(e) * math.sin(a),
                        target[1] - d * math.cos(e) * math.cos(a),
                        target[2] + d * math.sin(e))
        cam.keyframe_insert("location", frame=frame)
        data.lens = ln
        data.keyframe_insert("lens", frame=frame)
    m = bpy.context.scene.timeline_markers.new(f"S{sid:02d}", frame=first)
    m.camera = cam
    for k in ("vo", "note"):
        cam[k] = SHOTS[sid][k]
    return cam


# ------------------------------------------------------------------- build

def main():
    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    scene.name = PROJECT
    scene.render.fps = FPS
    scene.render.resolution_x, scene.render.resolution_y = DATA["width"], DATA["height"]
    frame_end = max(SR(i)[1] for i in SHOTS)
    scene.frame_start, scene.frame_end = 1, frame_end
    scene.render.film_transparent = True
    for vt in ("AgX", "Filmic"):
        try:
            scene.view_settings.view_transform = vt
            break
        except TypeError:
            pass
    for look in ("AgX - Punchy", "Punchy", "AgX - Medium High Contrast"):
        try:
            scene.view_settings.look = look
            break
        except TypeError:
            pass

    world = bpy.data.worlds.new("STUDIO_WORLD")
    bg = P.ensure_nodes(world).nodes.get("Background")
    P.set_input(bg, ["Color"], (0.55, 0.62, 0.68, 1))
    P.set_input(bg, ["Strength"], 0.18)
    scene.world = world

    focus = bpy.data.objects.new("FOCUS", None)
    scene.collection.objects.link(focus)
    focus.location = (0, -0.6, 0.2)
    lights = P.get_collection("STUDIO_LIGHTS")
    for name, loc, color, power, size in P.LIGHTS:
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy, ld.color, ld.size = power, color, size
        lo = bpy.data.objects.new(name, ld)
        lights.objects.link(lo)
        lo.location = loc
        c = lo.constraints.new("TRACK_TO")
        c.target = focus
        c.track_axis, c.up_axis = "TRACK_NEGATIVE_Z", "UP_Y"

    simple_mat("NYLON", (0.025, 0.03, 0.07, 1), rough=0.32)

    limb_col = P.get_collection("LIMB")
    limb = build_limb(limb_col)
    mod, ids = wound_modifier(limb)
    add_hair(limb)

    # Wound timeline: open -> zipped shut by the stitches (shot 1), swelling (2, 4).
    key_mod(limb, mod, ids["Front"], 1, WOUND_HALF + 0.4)
    key_mod(limb, mod, ids["Front"], F(STITCH_T[0]), WOUND_HALF + 0.4)
    for k, t0 in enumerate(STITCH_T):
        key_mod(limb, mod, ids["Front"], F(t0 + 0.45), STITCH_Z[k] - 0.17)
    key_mod(limb, mod, ids["Front"], F(STITCH_T[-1] + 0.8), -WOUND_HALF - 0.4)
    s2, s4 = SHOTS[2]["start"], SHOTS[4]["start"]
    key_mod(limb, mod, ids["Swell"], F(s2 + 0.2), 0.0)
    key_mod(limb, mod, ids["Swell"], F(s2 + 4.2), 1.0)
    key_mod(limb, mod, ids["Swell"], F(s4 + 0.1), 1.0)
    key_mod(limb, mod, ids["Swell"], F(s4 + 2.0), 0.0)

    nodes = limb.data.materials[0].node_tree.nodes

    def key_val(node_name, frame, v):
        sock = nodes[node_name].outputs[0]
        sock.default_value = v
        sock.keyframe_insert("default_value", frame=frame)

    key_val("Inflame", F(s2 + 0.2), 0.0)
    key_val("Inflame", F(s2 + 3.6), 1.0)
    key_val("Inflame", F(s4 + 0.1), 1.0)
    key_val("Inflame", F(s4 + 2.6), 0.0)
    key_val("Scar", F(s4 + 0.1), 0.0)
    key_val("Scar", F(s4 + 1.2), 0.9)
    key_val("Scar", F(s4 + 4.0), 0.35)

    tools = P.get_collection("TOOLS")
    needle_objs = build_needle(tools)
    stitch_groups = build_stitches(tools)
    section = build_section(P.get_collection("SECTION"))

    # Visibility per shot.
    limb_ranges = [SR(1), SR(2), SR(4)]
    P.key_visibility([limb], limb_ranges, frame_end)
    P.key_visibility(needle_objs, [SR(1)], frame_end)
    for grp in stitch_groups:
        P.key_visibility(grp, limb_ranges, frame_end)
    P.key_visibility([o for o in section if o.name != "NOTCH_CUTTER"], [SR(3)], frame_end)

    # Cameras: target points sit on the wound line (front of the limb).
    cams = [
        make_camera(1, (0.0, -1.06, 0.0), 2.7, 70, 18, 12, 10, push=0.86, fstop=5.6),
        make_camera(2, (0.0, -1.08, 0.25), 1.25, 100, -24, -18, 22, fstop=2.8, zoom=1.15),
        make_camera(3, (0.0, -0.5, 0.08), 1.35, 60, 0, 0, 6, push=0.85),
        make_camera(4, (0.0, -1.06, 0.05), 2.2, 85, -22, 16, 12, fstop=4.0),
    ]
    scene.camera = cams[0]

    os.makedirs(P.SCENES_DIR, exist_ok=True)
    out = os.path.join(P.SCENES_DIR, f"{PROJECT}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"[stitches] saved {out} ({frame_end} frames)")


main()
