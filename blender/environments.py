"""
Realistic, story-matched sets for the human shots (procedural, no downloads).

The competitor puts its people in real places (a kitchen, a mountain, an operating room) rather than
on a flat backdrop. Every set here is fully enclosed (walls + ceiling, or a sky dome outdoors), so the
transparent render never shows the Remotion gradient behind a person.

Convention (same as the characters): the person stands at `origin` facing -Y, and the camera usually
sits on the -Y side looking +Y. So the back wall is at +Y and the sides at +/-X.

    import environments as E
    env = E.build("kitchen", collection, origin=(0, 0, 0), variant=2)
    env["lights"]   -> the set's own lights (hide the studio lights in shots that use the set)
    env["anchors"]  -> named points, e.g. env["anchors"]["counter_top"]

Sets so far: kitchen, living_room, bathroom, bedroom, office, clinic, park. These are building blocks,
not a fixed menu: the story decides the location. When it happens somewhere else (a mountain, a car,
a pool, a school, a street), write a new set_<name>(k, pal) with the Kit helpers and add it to BUILDERS.
`variant` picks the palette (wall paint, wood, fabric), so the same kind of room looks different
from video to video. Check USED before choosing, and don't repeat the last video's set + variant.

Test:  blender --background --python blender/environments.py -- <set|all> [--variant N] [--with <character>]
       writes output/_environments/env_<set>.png
"""
import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETS = ["kitchen", "living_room", "bathroom", "bedroom", "office", "clinic", "park"]

# Videos already made, with their set. contact-lens and bruise-color were on the plain teal backdrop.
USED = {"contact-lens": None, "bruise-color": None,
        "kidney-stones": [("kitchen", 1), ("bathroom", 2), ("clinic", 0), "kidney interior", "ureter section"],
        "falling-elevator": ["modern lift car", "lift shaft + safety gear", "office building cut-away",
                             "machine room governor", "1945 Art Deco skyline at dusk", "1945 brick shaft + wreck"],
        "airplane-windows": ["modern airliner cabin at golden hour", "1954 jet over clouds at dusk",
                             "cut-away fuselage", "macro aluminium skin panels", "jet exterior over sunset clouds"],
        "goosebumps": ["snowy apartment balcony over a city at sunrise", "forearm skin macro",
                       "skin cross-section with follicles", "fur cross-section", "snowy pine forest at sunrise"],
        "woodpecker-headaches": ["autumn oak forest at golden hour", "woodpecker head cut-away against a trunk",
                                 "human head cut-away hitting a trunk"],
        "diver-bends": ["sunlit coral reef underwater with a boat and anchor line", "blood vessel cut-away",
                        "soda bottle studio"],
        "giraffe-blood": ["African savanna waterhole at golden hour with acacias", "x-ray giraffe vs human heart studio",
                          "neck vein valve cut-away", "rete mirabile vessel net under the brain"],
        "chameleon-color": ["Madagascar rainforest branches with a rival chameleon", "skin cut-away block with crystal lattice"]}

PALETTES = [
    # wall, accent wall, wood, fabric, cabinet, metal
    {"wall": (0.82, 0.78, 0.70), "accent": (0.42, 0.52, 0.45), "wood": (0.42, 0.25, 0.13),
     "fabric": (0.30, 0.36, 0.45), "cabinet": (0.88, 0.87, 0.84), "metal": (0.75, 0.75, 0.74)},
    {"wall": (0.72, 0.76, 0.78), "accent": (0.20, 0.28, 0.40), "wood": (0.60, 0.43, 0.27),
     "fabric": (0.62, 0.45, 0.30), "cabinet": (0.24, 0.32, 0.30), "metal": (0.80, 0.70, 0.50)},
    {"wall": (0.90, 0.86, 0.80), "accent": (0.70, 0.45, 0.35), "wood": (0.25, 0.15, 0.09),
     "fabric": (0.55, 0.55, 0.52), "cabinet": (0.55, 0.62, 0.70), "metal": (0.20, 0.20, 0.21)},
    {"wall": (0.80, 0.74, 0.62), "accent": (0.55, 0.30, 0.25), "wood": (0.50, 0.32, 0.18),
     "fabric": (0.25, 0.40, 0.32), "cabinet": (0.93, 0.92, 0.88), "metal": (0.70, 0.71, 0.72)},
]


# ---------------------------------------------------------------- materials
def _mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    return m, nt, nt.nodes["Principled BSDF"]


def _sock(node, name, kind=None, out=False):
    socks = node.outputs if out else node.inputs
    for s in socks:
        if s.name == name and (kind is None or s.type == kind) and s.enabled:
            return s
    for s in socks:
        if s.name == name:
            return s
    raise KeyError(f"{node.name}: {name}")


def _mix(nt, a, b, fac):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    n.inputs[0].default_value = fac if isinstance(fac, float) else 0.5
    if not isinstance(fac, float):
        nt.links.new(fac, n.inputs[0])
    for val, sock in ((a, _sock(n, "A", "RGBA")), (b, _sock(n, "B", "RGBA"))):
        if isinstance(val, tuple):
            sock.default_value = (*val[:3], 1)
        else:
            nt.links.new(val, sock)
    return _sock(n, "Result", "RGBA", out=True)


def _noise(nt, scale, detail=6.0, coord=None, stretch=None):
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    if coord is None:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        coord = tc.outputs["Object"]
    if stretch:
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = stretch
        nt.links.new(coord, mp.inputs["Vector"])
        coord = mp.outputs["Vector"]
    nt.links.new(coord, n.inputs["Vector"])
    return n.outputs["Fac"]


def _bump(nt, bsdf, height, strength):
    b = nt.nodes.new("ShaderNodeBump")
    b.inputs["Strength"].default_value = strength
    nt.links.new(height, b.inputs["Height"])
    nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])


def mat_plain(name, color, rough=0.6, metal=0.0, grain=0.04, bump=0.05, sss=0.0):
    """Painted / plastic surface with a little colour variation so it doesn't look CG-flat."""
    m, nt, b = _mat(name)
    n = _noise(nt, 18.0)
    lo = tuple(c * (1 - grain) for c in color)
    hi = tuple(min(1, c * (1 + grain)) for c in color)
    nt.links.new(_mix(nt, lo, hi, n), b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if sss:
        b.inputs["Subsurface Weight"].default_value = sss
    if bump:
        _bump(nt, b, _noise(nt, 90.0, 4), bump)
    return m


def mat_wood(name, color, plank=True):
    """Wood: stretched noise grain, optional plank seams (for floors)."""
    m, nt, b = _mat(name)
    tc = nt.nodes.new("ShaderNodeTexCoord").outputs["Object"]
    grain = _noise(nt, 6.0, 10, coord=tc, stretch=(14.0, 1.0, 1.0))
    dark = tuple(c * 0.55 for c in color)
    col = _mix(nt, dark, color, grain)
    if plank:
        br = nt.nodes.new("ShaderNodeTexBrick")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(90))
        nt.links.new(tc, mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], br.inputs["Vector"])
        br.inputs["Scale"].default_value = 1.0
        br.inputs["Brick Width"].default_value = 1.2
        br.inputs["Row Height"].default_value = 0.14
        br.inputs["Mortar Size"].default_value = 0.002
        br.inputs["Color1"].default_value = (1, 1, 1, 1)
        br.inputs["Color2"].default_value = (0.82, 0.82, 0.82, 1)
        br.inputs["Mortar"].default_value = (0.25, 0.25, 0.25, 1)
        mul = nt.nodes.new("ShaderNodeMix")
        mul.data_type, mul.blend_type = "RGBA", "MULTIPLY"
        mul.inputs[0].default_value = 1.0
        nt.links.new(col, _sock(mul, "A", "RGBA"))
        nt.links.new(br.outputs["Color"], _sock(mul, "B", "RGBA"))
        col = _sock(mul, "Result", "RGBA", out=True)
        _bump(nt, b, br.outputs["Fac"], 0.15)
    nt.links.new(col, b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.38 if plank else 0.5
    if "Coat Weight" in b.inputs and plank:
        b.inputs["Coat Weight"].default_value = 0.25
    return m


def mat_tiles(name, color, size=0.15, grout=(0.6, 0.6, 0.58), gloss=0.12, vertical=False):
    m, nt, b = _mat(name)
    tc = nt.nodes.new("ShaderNodeTexCoord").outputs["Object"]
    if vertical:   # wall tiles: brick texture works in XY, so turn the XZ wall into XY
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Rotation"].default_value = (math.radians(90), 0.0, 0.0)
        nt.links.new(tc, mp.inputs["Vector"])
        tc = mp.outputs["Vector"]
    br = nt.nodes.new("ShaderNodeTexBrick")
    nt.links.new(tc, br.inputs["Vector"])
    br.offset = 0.0
    br.inputs["Scale"].default_value = 1.0 / size
    br.inputs["Brick Width"].default_value = 1.0
    br.inputs["Row Height"].default_value = 1.0
    br.inputs["Mortar Size"].default_value = 0.025
    br.inputs["Color1"].default_value = (*color, 1)
    br.inputs["Color2"].default_value = (*(c * 0.94 for c in color), 1)
    br.inputs["Mortar"].default_value = (*grout, 1)
    nt.links.new(br.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = gloss
    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.inputs[0].default_value = 1.0
    nt.links.new(br.outputs["Fac"], inv.inputs[1])
    _bump(nt, b, inv.outputs[0], 0.3)
    return m


def mat_stone(name, color):
    """Countertop / marble-ish stone."""
    m, nt, b = _mat(name)
    n = _noise(nt, 3.0, 12, stretch=(1.0, 3.0, 1.0))
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.45, 0.55
    ramp.color_ramp.elements[0].color = (*color, 1)
    ramp.color_ramp.elements[1].color = (*(c * 0.7 for c in color), 1)
    nt.links.new(n, ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.18
    return m


def mat_fabric(name, color):
    m, nt, b = _mat(name)
    n = _noise(nt, 260.0, 2)
    nt.links.new(_mix(nt, tuple(c * 0.85 for c in color), color, n), b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.92
    if "Sheen Weight" in b.inputs:
        b.inputs["Sheen Weight"].default_value = 0.4
    _bump(nt, b, n, 0.08)
    return m


def mat_leaf(name, color=(0.10, 0.28, 0.07)):
    m, nt, b = _mat(name)
    n = _noise(nt, 30.0, 4)
    nt.links.new(_mix(nt, tuple(c * 0.6 for c in color), color, n), b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.55
    b.inputs["Subsurface Weight"].default_value = 0.15
    _bump(nt, b, _noise(nt, 60.0, 3), 0.4)
    return m


def mat_emit(name, color, strength):
    m, nt, b = _mat(name)
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Emission Color"].default_value = (*color, 1)
    b.inputs["Emission Strength"].default_value = strength
    return m


def mat_sky(name, horizon=(0.80, 0.88, 0.95), zenith=(0.25, 0.48, 0.85), strength=1.0):
    """Emission gradient by height: used for the window view and the outdoor sky dome."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.45, 0.95
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (*horizon, 1), (*zenith, 1)
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = strength
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


# ---------------------------------------------------------------- geometry
class Kit:
    def __init__(self, col, origin, rot_z):
        self.col, self.o, self.rot = col, Vector(origin), rot_z

    def _place(self, ob, loc, rot=(0, 0, 0)):
        self.col.objects.link(ob)
        p = Vector(loc)
        p.rotate(_rz(self.rot))
        ob.location = self.o + p
        ob.rotation_euler = (rot[0], rot[1], rot[2] + self.rot)
        return ob

    def _mesh(self, name, bm, mat):
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(mat)
        for p in me.polygons:
            p.use_smooth = True
        return bpy.data.objects.new(name, me)

    def box(self, name, center, size, mat, bevel=0.008, rot=(0, 0, 0)):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
        ob = self._place(self._mesh(name, bm, mat), center, rot)
        if bevel:
            md = ob.modifiers.new("bevel", "BEVEL")
            md.width, md.segments, md.limit_method = bevel, 2, "ANGLE"
            ob.modifiers.new("wn", "WEIGHTED_NORMAL")
        return ob

    def cyl(self, name, center, radius, depth, mat, radius2=None, segs=32, rot=(0, 0, 0)):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=radius,
                              radius2=radius if radius2 is None else radius2, depth=depth)
        ob = self._place(self._mesh(name, bm, mat), center, rot)
        md = ob.modifiers.new("bevel", "BEVEL")
        md.width, md.segments, md.limit_method = min(radius, depth) * 0.08, 2, "ANGLE"
        return ob

    def sphere(self, name, center, radius, mat, scale=(1, 1, 1), subdiv=3, wobble=0.0):
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=radius)
        bmesh.ops.scale(bm, vec=Vector(scale), verts=bm.verts)
        ob = self._place(self._mesh(name, bm, mat), center)
        if wobble:
            tex = bpy.data.textures.new(name + "_n", "CLOUDS")
            tex.noise_scale = radius * 0.6
            md = ob.modifiers.new("disp", "DISPLACE")
            md.texture, md.strength, md.texture_coords = tex, wobble, "GLOBAL"
        return ob

    def plane(self, name, center, size, mat, rot=(0, 0, 0)):
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
        bmesh.ops.scale(bm, vec=Vector((size[0], size[1], 1)), verts=bm.verts)
        return self._place(self._mesh(name, bm, mat), center, rot)

    def light(self, name, kind, loc, energy, color=(1, 1, 1), size=1.0, aim=None, size_y=None):
        ld = bpy.data.lights.new(name, kind)
        ld.energy, ld.color = energy, color
        if kind == "AREA":
            ld.size = size
            if size_y:
                ld.shape, ld.size_y = "RECTANGLE", size_y
        elif kind in ("POINT", "SPOT"):
            ld.shadow_soft_size = size
        elif kind == "SUN":
            ld.angle = math.radians(size)
        ob = self._place(bpy.data.objects.new(name, ld), loc)
        if aim is not None:
            t = Vector(aim)
            t.rotate(_rz(self.rot))
            ob.rotation_euler = (self.o + t - ob.location).to_track_quat("-Z", "Y").to_euler()
        return ob

    def world_point(self, p):
        v = Vector(p)
        v.rotate(_rz(self.rot))
        return tuple(self.o + v)


def _rz(a):
    from mathutils import Matrix
    return Matrix.Rotation(a, 3, "Z")


# ---------------------------------------------------------------- shared pieces
def room_shell(k, pal, w=5.0, d=5.0, h=2.7, back=1.9, floor=None, wall=None, back_wall=None):
    """Floor, ceiling, 4 walls, skirting. The person stands at (0,0); back wall at y=back."""
    front = back - d
    cy = (back + front) / 2
    floor = floor or mat_wood("floor_wood", pal["wood"])
    wall = wall or mat_plain("wall_paint", pal["wall"], rough=0.8)
    back_wall = back_wall or wall
    k.box("floor", (0, cy, -0.02), (w, d, 0.04), floor, bevel=0)
    k.box("ceiling", (0, cy, h + 0.02), (w, d, 0.04), mat_plain("ceiling", (0.9, 0.9, 0.88), rough=0.9), bevel=0)
    k.box("wall_back", (0, back + 0.05, h / 2), (w, 0.1, h), back_wall, bevel=0)
    k.box("wall_front", (0, front - 0.05, h / 2), (w, 0.1, h), wall, bevel=0)
    k.box("wall_left", (-w / 2 - 0.05, cy, h / 2), (0.1, d, h), wall, bevel=0)
    k.box("wall_right", (w / 2 + 0.05, cy, h / 2), (0.1, d, h), wall, bevel=0)
    k.light("room_fill", "AREA", (0, front + 0.6, h - 0.15), 120, (1.0, 0.97, 0.93), size=2.5,
            aim=(0, back, 1.0))
    skirt = mat_plain("skirting", (0.92, 0.91, 0.88), rough=0.4)
    k.box("skirt_back", (0, back - 0.008, 0.05), (w, 0.016, 0.1), skirt, bevel=0.002)
    k.box("skirt_left", (-w / 2 + 0.008, cy, 0.05), (0.016, d, 0.1), skirt, bevel=0.002)
    k.box("skirt_right", (w / 2 - 0.008, cy, 0.05), (0.016, d, 0.1), skirt, bevel=0.002)
    return {"back": back, "front": front, "w": w, "h": h}


def window(k, x_side, y, z, width=1.2, height=1.3, view="sky"):
    """Window in a side wall (x_side = -1 left / +1 right) with an outside view and daylight."""
    sx = x_side * 2.5
    frame = mat_plain("window_frame", (0.95, 0.95, 0.94), rough=0.35)
    k.box("win_frame_t", (sx - x_side * 0.01, y, z + height / 2), (0.08, width + 0.1, 0.06), frame)
    k.box("win_frame_b", (sx - x_side * 0.03, y, z - height / 2), (0.14, width + 0.1, 0.05), frame)
    k.box("win_frame_l", (sx - x_side * 0.01, y - width / 2, z), (0.08, 0.06, height), frame)
    k.box("win_frame_r", (sx - x_side * 0.01, y + width / 2, z), (0.08, 0.06, height), frame)
    k.box("win_frame_m", (sx - x_side * 0.01, y, z), (0.06, 0.04, height), frame)
    # outside: sky + a soft band of distant trees/buildings
    out = k.plane("win_view", (sx + x_side * 0.6, y, z + 0.4), (3.0, 3.2),
                  mat_sky("window_sky", horizon=(0.92, 0.95, 0.97), zenith=(0.45, 0.65, 0.92), strength=2.2),
                  rot=(0, math.radians(90 * x_side), 0))
    k.sphere("win_trees", (sx + x_side * 0.5, y + 0.2, z - 0.55), 0.9, mat_leaf("far_trees", (0.10, 0.22, 0.08)),
             scale=(0.3, 1.6, 0.5), subdiv=3, wobble=0.25)
    # cut the opening: hide the wall behind the window with a boolean
    wall = bpy.data.objects.get("wall_left" if x_side < 0 else "wall_right")
    if wall:
        cutter = k.box("win_cut", (sx, y, z), (0.4, width, height), frame, bevel=0)
        cutter.hide_render = cutter.hide_viewport = True
        cutter.display_type = "WIRE"
        md = wall.modifiers.new("win", "BOOLEAN")
        md.object, md.operation, md.solver = cutter, "DIFFERENCE", "EXACT"
    glass = bpy.data.materials.new("window_glass")
    glass.use_nodes = True
    gb = glass.node_tree.nodes["Principled BSDF"]
    gb.inputs["Transmission Weight"].default_value = 1.0
    gb.inputs["Roughness"].default_value = 0.0
    gb.inputs["IOR"].default_value = 1.05
    g = k.plane("win_glass", (sx - x_side * 0.01, y, z), (width, height), glass, rot=(0, math.radians(90), 0))
    g.visible_shadow = False
    sun = k.light("win_light", "AREA", (sx + x_side * 0.3, y, z), 260, (1.0, 0.96, 0.9), size=width,
                  size_y=height, aim=(0, y, z - 0.3))
    sky = k.light("win_sun", "SUN", (sx + x_side * 2, y, z + 2), 3.2, (1.0, 0.93, 0.82), size=3,
                  aim=(0, y - 0.6, 0.6))
    return [sun, sky]


def plant(k, loc, pal, size=1.0, name="plant"):
    pot = mat_plain(f"{name}_pot", (0.78, 0.45, 0.30) if pal["wall"][0] < 0.85 else (0.18, 0.18, 0.18), rough=0.7)
    x, y, z = loc
    k.cyl(f"{name}_pot", (x, y, z + 0.14 * size), 0.13 * size, 0.28 * size, pot, radius2=0.16 * size)
    leaf = mat_leaf(f"{name}_leaf")
    rnd = random.Random(hash(name) & 0xFFFF)
    for i in range(7):
        a = i / 7 * math.tau + rnd.uniform(-0.3, 0.3)
        r = rnd.uniform(0.05, 0.14) * size
        k.sphere(f"{name}_leaf{i}", (x + math.cos(a) * r, y + math.sin(a) * r, z + (0.42 + rnd.uniform(0, 0.35)) * size),
                 0.15 * size, leaf, scale=(1.0, 0.55, 0.35), subdiv=2, wobble=0.03 * size)


def picture(k, loc, size, pal, name="frame", rot_z=0.0):
    x, y, z = loc
    k.box(f"{name}_border", (x, y, z), (size[0], 0.03, size[1]), mat_plain(f"{name}_wood", pal["wood"], rough=0.4),
          rot=(0, 0, rot_z))
    art = bpy.data.materials.new(f"{name}_art")
    art.use_nodes = True
    nt = art.node_tree
    n = _noise(nt, 2.0, 3)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*pal["accent"], 1)
    ramp.color_ramp.elements[1].color = (0.92, 0.85, 0.72, 1)
    nt.links.new(n, ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
    k.box(f"{name}_canvas", (x, y - 0.018, z), (size[0] * 0.86, 0.01, size[1] * 0.86), art, bevel=0, rot=(0, 0, rot_z))


def ceiling_lamp(k, x, y, h, warm=True, name="lamp"):
    k.cyl(f"{name}_cord", (x, y, h - 0.25), 0.004, 0.5, mat_plain(f"{name}_cord", (0.05, 0.05, 0.05)))
    k.cyl(f"{name}_shade", (x, y, h - 0.55), 0.06, 0.18, mat_plain(f"{name}_shade", (0.1, 0.1, 0.1), rough=0.4, metal=0.6),
          radius2=0.02)
    k.sphere(f"{name}_bulb", (x, y, h - 0.62), 0.03, mat_emit(f"{name}_bulb", (1.0, 0.8, 0.55), 25))
    return k.light(f"{name}_light", "POINT", (x, y, h - 0.66), 40, (1.0, 0.78, 0.55) if warm else (1, 1, 1), size=0.05)


# ---------------------------------------------------------------- sets
def set_kitchen(k, pal):
    s = room_shell(k, pal, floor=mat_tiles("kitchen_floor", (0.75, 0.73, 0.70), size=0.4, grout=(0.5, 0.5, 0.48), gloss=0.3))
    b = s["back"]
    cab = mat_plain("cabinet", pal["cabinet"], rough=0.45)
    top = mat_stone("counter", (0.88, 0.87, 0.85))
    metal = mat_plain("steel", pal["metal"], rough=0.25, metal=1.0)
    # back run of base cabinets + counter + backsplash + uppers
    k.box("base_cab", (0, b - 0.31, 0.43), (3.6, 0.6, 0.86), cab)
    for i in range(6):
        x = -1.5 + i * 0.6
        k.box(f"door_gap{i}", (x + 0.3, b - 0.609, 0.43), (0.006, 0.004, 0.8), mat_plain("gap", (0.1, 0.1, 0.1)), bevel=0)
        k.box(f"handle{i}", (x + 0.2, b - 0.625, 0.74), (0.12, 0.015, 0.012), metal, bevel=0.003)
    k.box("counter_top", (0, b - 0.32, 0.88), (3.66, 0.64, 0.04), top)
    k.box("splash", (0, b - 0.005, 1.2), (3.6, 0.01, 0.6), mat_tiles("splash", (0.93, 0.93, 0.92), size=0.075, gloss=0.08, vertical=True), bevel=0)
    k.box("upper_cab", (0.6, b - 0.18, 1.88), (2.4, 0.35, 0.72), cab)
    k.box("hood", (-1.1, b - 0.25, 1.75), (0.7, 0.45, 0.2), metal)
    k.box("hob", (-1.1, b - 0.32, 0.905), (0.6, 0.5, 0.01), mat_plain("hob", (0.02, 0.02, 0.02), rough=0.1), bevel=0)
    k.box("sink", (0.6, b - 0.33, 0.9), (0.55, 0.42, 0.02), metal)
    k.cyl("tap", (0.6, b - 0.1, 1.05), 0.015, 0.3, metal)
    # fridge on the left, props on the counter
    k.box("fridge", (-2.1, b - 0.38, 0.92), (0.75, 0.72, 1.84), mat_plain("fridge", pal["metal"], rough=0.3, metal=0.8))
    k.cyl("kettle", (0.1, b - 0.3, 0.99), 0.08, 0.18, mat_plain("kettle", pal["accent"], rough=0.3), radius2=0.06)
    for i, c in enumerate([(0.85, 0.2, 0.15), (0.95, 0.75, 0.2), (0.3, 0.6, 0.2)]):
        k.sphere(f"fruit{i}", (1.4 + i * 0.07, b - 0.3, 0.94), 0.04, mat_plain(f"fruit{i}", c, rough=0.4))
    k.cyl("bowl", (1.47, b - 0.3, 0.92), 0.13, 0.05, mat_plain("bowl", (0.92, 0.92, 0.9), rough=0.2), radius2=0.09)
    plant(k, (-1.6, b - 0.3, 0.9), pal, size=0.6, name="herb")
    lights = window(k, 1, b - 1.3, 1.45)
    lights += [ceiling_lamp(k, -0.5, -0.2, s["h"], name="pendant1"), ceiling_lamp(k, 0.5, -0.2, s["h"], name="pendant2")]
    return lights, {"counter_top": k.world_point((0, b - 0.32, 0.9)), "sink": k.world_point((0.6, b - 0.33, 0.9))}


def set_living_room(k, pal):
    s = room_shell(k, pal, back_wall=mat_plain("accent_wall", pal["accent"], rough=0.85))
    b = s["back"]
    fab = mat_fabric("sofa", pal["fabric"])
    k.box("sofa_base", (0, b - 0.5, 0.22), (2.2, 0.9, 0.44), fab, bevel=0.04)
    k.box("sofa_back", (0, b - 0.12, 0.62), (2.2, 0.2, 0.5), fab, bevel=0.06)
    k.box("sofa_arm_l", (-1.05, b - 0.5, 0.52), (0.18, 0.9, 0.3), fab, bevel=0.06)
    k.box("sofa_arm_r", (1.05, b - 0.5, 0.52), (0.18, 0.9, 0.3), fab, bevel=0.06)
    for i in range(3):
        k.box(f"cushion{i}", (-0.66 + i * 0.66, b - 0.55, 0.5), (0.64, 0.75, 0.14), fab, bevel=0.05)
    k.box("pillow", (-0.7, b - 0.28, 0.7), (0.4, 0.12, 0.38), mat_fabric("pillow", (0.85, 0.75, 0.55)), bevel=0.05,
          rot=(0, math.radians(8), 0))
    k.box("rug", (0, -0.2, 0.005), (2.6, 1.9, 0.01), mat_fabric("rug", (0.78, 0.72, 0.62)), bevel=0)
    wood = mat_wood("table_wood", pal["wood"], plank=False)
    k.box("coffee_table", (0, b - 1.45, 0.38), (1.1, 0.55, 0.05), wood)
    for sx in (-0.5, 0.5):
        for sy in (-0.22, 0.22):
            k.box(f"ct_leg{sx}{sy}", (sx, b - 1.45 + sy, 0.18), (0.04, 0.04, 0.36), wood)
    k.cyl("mug", (0.25, b - 1.45, 0.45), 0.04, 0.09, mat_plain("mug", (0.9, 0.9, 0.88), rough=0.2))
    k.box("book", (-0.2, b - 1.4, 0.42), (0.22, 0.16, 0.03), mat_plain("book", pal["accent"], rough=0.7))
    # bookshelf right, floor lamp left, pictures above sofa
    k.box("shelf", (2.05, b - 0.9, 0.95), (0.35, 1.2, 1.9), wood)
    rnd = random.Random(7)
    for r in range(4):
        for i in range(8):
            c = rnd.choice([(0.6, 0.15, 0.1), (0.15, 0.3, 0.5), (0.85, 0.75, 0.5), (0.2, 0.35, 0.2), (0.9, 0.9, 0.85)])
            hgt = rnd.uniform(0.22, 0.3)
            k.box(f"bk{r}_{i}", (1.9, b - 1.38 + i * 0.07 + rnd.uniform(0, 0.02), 0.22 + r * 0.45 + hgt / 2),
                  (0.22, 0.045, hgt), mat_plain(f"bk{r}{i}", c, rough=0.7), bevel=0.003)
    metal = mat_plain("lamp_metal", (0.1, 0.1, 0.1), rough=0.3, metal=0.9)
    k.cyl("floor_lamp_pole", (-1.6, b - 0.4, 0.8), 0.015, 1.6, metal)
    k.cyl("floor_lamp_shade", (-1.6, b - 0.4, 1.62), 0.2, 0.3, mat_fabric("shade", (0.95, 0.9, 0.8)), radius2=0.14)
    lamp = k.light("floor_lamp", "POINT", (-1.6, b - 0.4, 1.58), 60, (1.0, 0.75, 0.5), size=0.1)
    picture(k, (-0.5, b - 0.02, 1.55), (0.6, 0.45), pal, "art1")
    picture(k, (0.35, b - 0.02, 1.5), (0.4, 0.55), pal, "art2")
    plant(k, (-2.0, b - 0.5, 0.0), pal, size=1.4, name="ficus")
    lights = window(k, -1, b - 2.0, 1.35) + [lamp]
    return lights, {"sofa_seat": k.world_point((0, b - 0.55, 0.57)), "coffee_table": k.world_point((0, b - 1.45, 0.41))}


def set_bathroom(k, pal):
    tile = mat_tiles("bath_tile", (0.92, 0.93, 0.93), size=0.2, gloss=0.08, vertical=True)
    s = room_shell(k, pal, w=4.0, floor=mat_tiles("bath_floor", (0.35, 0.37, 0.38), size=0.3, gloss=0.3),
                   wall=mat_plain("bath_paint", pal["wall"], rough=0.6), back_wall=tile)
    b = s["back"]
    k.box("vanity", (0, b - 0.25, 0.4), (1.2, 0.5, 0.8), mat_plain("vanity", pal["cabinet"], rough=0.4))
    k.box("vanity_top", (0, b - 0.26, 0.82), (1.24, 0.54, 0.04), mat_stone("vanity_top", (0.95, 0.95, 0.94)))
    k.cyl("basin", (0, b - 0.28, 0.88), 0.22, 0.1, mat_plain("porcelain", (0.97, 0.97, 0.96), rough=0.08), radius2=0.18)
    metal = mat_plain("chrome", (0.9, 0.9, 0.9), rough=0.05, metal=1.0)
    k.cyl("tap", (0, b - 0.06, 0.98), 0.014, 0.24, metal)
    mirror = bpy.data.materials.new("mirror")
    mirror.use_nodes = True
    mb = mirror.node_tree.nodes["Principled BSDF"]
    mb.inputs["Metallic"].default_value, mb.inputs["Roughness"].default_value = 1.0, 0.02
    k.box("mirror", (0, b - 0.015, 1.55), (0.9, 0.02, 0.8), mirror, bevel=0.004)
    k.box("mirror_light", (0, b - 0.03, 2.0), (0.7, 0.03, 0.04), mat_emit("mirror_led", (1.0, 0.95, 0.88), 18))
    k.box("towel_bar", (1.3, b - 0.04, 1.2), (0.5, 0.02, 0.02), metal)
    k.box("towel", (1.3, b - 0.06, 0.98), (0.4, 0.04, 0.5), mat_fabric("towel", pal["accent"]), bevel=0.02)
    k.box("tub", (-1.25, b - 0.75, 0.28), (1.4, 0.75, 0.56), mat_plain("tub", (0.97, 0.97, 0.96), rough=0.08), bevel=0.05,
          rot=(0, 0, math.radians(90)))
    k.cyl("soap", (0.45, b - 0.2, 0.88), 0.03, 0.12, mat_plain("soap", (0.9, 0.85, 0.7), rough=0.2))
    plant(k, (0.5, b - 0.2, 0.84), pal, size=0.4, name="bath_plant")
    lights = [k.light("bath_ceiling", "AREA", (0, -0.3, s["h"] - 0.05), 220, (1.0, 0.96, 0.9), size=0.8, aim=(0, -0.3, 0)),
              k.light("mirror_glow", "AREA", (0, b - 0.25, 2.0), 60, (1.0, 0.95, 0.88), size=0.7, aim=(0, -0.5, 1.4))]
    lights += window(k, 1, b - 1.6, 1.7, width=0.7, height=0.6)
    return lights, {"sink": k.world_point((0, b - 0.28, 0.93)), "mirror": k.world_point((0, b - 0.02, 1.55))}


def set_bedroom(k, pal):
    s = room_shell(k, pal, back_wall=mat_plain("bed_wall", pal["accent"], rough=0.85))
    b = s["back"]
    wood = mat_wood("bed_wood", pal["wood"], plank=False)
    k.box("headboard", (0, b - 0.05, 0.6), (1.7, 0.08, 1.2), mat_fabric("headboard", pal["fabric"]), bevel=0.03)
    k.box("bed_frame", (0, b - 1.05, 0.2), (1.65, 2.0, 0.3), wood)
    k.box("mattress", (0, b - 1.05, 0.45), (1.6, 1.95, 0.22), mat_fabric("sheet", (0.93, 0.92, 0.9)), bevel=0.06)
    k.box("duvet", (0, b - 1.35, 0.58), (1.68, 1.4, 0.1), mat_fabric("duvet", pal["fabric"]), bevel=0.05)
    for sx in (-0.4, 0.4):
        k.box(f"pillow{sx}", (sx, b - 0.3, 0.64), (0.62, 0.38, 0.16), mat_fabric("pillowcase", (0.96, 0.95, 0.93)), bevel=0.07)
    for sx in (-1.15, 1.15):
        k.box(f"nightstand{sx}", (sx, b - 0.25, 0.27), (0.48, 0.42, 0.54), wood)
    k.cyl("lamp_base", (-1.15, b - 0.25, 0.65), 0.07, 0.22, mat_plain("lamp_base", (0.85, 0.82, 0.75), rough=0.3), radius2=0.05)
    k.cyl("lamp_shade", (-1.15, b - 0.25, 0.86), 0.16, 0.2, mat_fabric("bed_shade", (0.95, 0.9, 0.8)), radius2=0.12)
    lamp = k.light("bed_lamp", "POINT", (-1.15, b - 0.25, 0.85), 35, (1.0, 0.72, 0.45), size=0.08)
    k.box("wardrobe", (2.15, b - 1.6, 1.0), (0.6, 1.4, 2.0), mat_plain("wardrobe", pal["cabinet"], rough=0.5))
    k.box("alarm", (1.15, b - 0.25, 0.58), (0.12, 0.06, 0.08), mat_plain("alarm", (0.1, 0.1, 0.1), rough=0.3))
    picture(k, (0, b - 0.02, 1.65), (0.9, 0.5), pal, "bed_art")
    k.box("rug", (0, b - 1.3, 0.005), (2.4, 1.6, 0.01), mat_fabric("bed_rug", (0.8, 0.76, 0.7)), bevel=0)
    lights = window(k, -1, b - 1.4, 1.4) + [lamp]
    return lights, {"bed_edge": k.world_point((0, b - 2.0, 0.56)), "pillow": k.world_point((0, b - 0.3, 0.7))}


def set_office(k, pal):
    s = room_shell(k, pal)
    b = s["back"]
    wood = mat_wood("desk_wood", pal["wood"], plank=False)
    k.box("desk_top", (0, b - 0.45, 0.74), (1.6, 0.75, 0.04), wood)
    for sx in (-0.75, 0.75):
        k.box(f"desk_leg{sx}", (sx, b - 0.45, 0.36), (0.05, 0.7, 0.72), mat_plain("desk_leg", (0.12, 0.12, 0.12), metal=0.8, rough=0.3))
    dark = mat_plain("monitor", (0.02, 0.02, 0.02), rough=0.25)
    k.box("monitor", (0, b - 0.25, 1.08), (0.62, 0.03, 0.38), dark)
    k.box("screen", (0, b - 0.268, 1.08), (0.58, 0.004, 0.34), mat_emit("screen", (0.55, 0.7, 0.9), 2.5), bevel=0)
    k.box("stand", (0, b - 0.22, 0.85), (0.05, 0.05, 0.2), dark)
    k.box("keyboard", (0, b - 0.6, 0.77), (0.42, 0.14, 0.02), mat_plain("keyboard", (0.85, 0.85, 0.85), rough=0.4))
    k.cyl("mug", (0.45, b - 0.55, 0.81), 0.04, 0.1, mat_plain("office_mug", pal["accent"], rough=0.3))
    for i in range(3):
        k.box(f"shelf{i}", (-1.6, b - 0.13, 1.2 + i * 0.4), (0.9, 0.25, 0.03), wood)
        for j in range(5):
            k.box(f"binder{i}{j}", (-1.95 + j * 0.12, b - 0.13, 1.33 + i * 0.4), (0.06, 0.22, 0.24),
                  mat_plain(f"binder{i}{j}", [(0.2, 0.3, 0.5), (0.6, 0.2, 0.15), (0.85, 0.8, 0.7)][(i + j) % 3], rough=0.6))
    k.box("chair_seat", (0.2, b - 1.1, 0.48), (0.5, 0.5, 0.08), mat_fabric("chair", (0.1, 0.1, 0.11)), bevel=0.03)
    k.box("chair_back", (0.2, b - 1.36, 0.85), (0.48, 0.06, 0.6), mat_fabric("chair2", (0.1, 0.1, 0.11)), bevel=0.03)
    plant(k, (1.9, b - 0.4, 0.0), pal, size=1.2, name="office_plant")
    lights = window(k, 1, b - 1.6, 1.45, width=1.6)
    lights.append(k.light("office_panel", "AREA", (0, -0.6, s["h"] - 0.05), 180, (0.95, 0.97, 1.0), size=1.2, aim=(0, -0.6, 0)))
    return lights, {"desk_top": k.world_point((0, b - 0.6, 0.76)), "screen": k.world_point((0, b - 0.27, 1.08))}


def set_clinic(k, pal):
    s = room_shell(k, pal, floor=mat_plain("vinyl", (0.62, 0.66, 0.66), rough=0.3, grain=0.02),
                   wall=mat_plain("clinic_wall", (0.86, 0.9, 0.9), rough=0.7),
                   back_wall=mat_plain("clinic_back", (0.55, 0.72, 0.75), rough=0.7))
    b = s["back"]
    metal = mat_plain("clinic_steel", (0.8, 0.8, 0.8), rough=0.25, metal=1.0)
    k.box("exam_bed", (-1.2, b - 0.7, 0.6), (0.7, 1.9, 0.12), mat_plain("vinyl_pad", (0.2, 0.35, 0.45), rough=0.4), bevel=0.04)
    k.box("exam_paper", (-1.2, b - 0.7, 0.665), (0.5, 1.85, 0.005), mat_plain("paper", (0.96, 0.96, 0.95), rough=0.9), bevel=0)
    k.box("exam_base", (-1.2, b - 0.7, 0.28), (0.5, 1.5, 0.5), mat_plain("exam_base", (0.9, 0.9, 0.9), rough=0.4))
    k.box("cabinet", (1.1, b - 0.3, 0.45), (1.6, 0.55, 0.9), mat_plain("clinic_cab", (0.93, 0.93, 0.92), rough=0.4))
    k.box("cab_top", (1.1, b - 0.3, 0.92), (1.64, 0.58, 0.04), mat_stone("clinic_top", (0.85, 0.86, 0.86)))
    k.box("sink", (1.5, b - 0.3, 0.94), (0.45, 0.38, 0.02), metal)
    for i, c in enumerate([(0.9, 0.9, 0.9), (0.4, 0.6, 0.85), (0.9, 0.5, 0.4)]):
        k.cyl(f"bottle{i}", (0.55 + i * 0.12, b - 0.3, 1.02), 0.035, 0.16, mat_plain(f"bottle{i}", c, rough=0.2))
    k.box("glove_box", (0.95, b - 0.3, 0.99), (0.24, 0.12, 0.1), mat_plain("glove_box", (0.3, 0.55, 0.8), rough=0.6))
    k.box("chart", (1.1, b - 0.02, 1.6), (0.5, 0.01, 0.7), mat_plain("chart", (0.95, 0.95, 0.92), rough=0.8), bevel=0)
    k.cyl("stool", (0.3, b - 1.3, 0.3), 0.18, 0.06, mat_plain("stool", (0.15, 0.15, 0.15), rough=0.4))
    k.cyl("stool_leg", (0.3, b - 1.3, 0.15), 0.02, 0.3, metal)
    lights = [k.light("clinic_panel", "AREA", (0, -0.4, s["h"] - 0.05), 320, (0.96, 0.98, 1.0), size=1.4, aim=(0, -0.4, 0)),
              k.light("clinic_panel2", "AREA", (0, b - 0.8, s["h"] - 0.05), 160, (0.96, 0.98, 1.0), size=1.0, aim=(0, b - 0.8, 0))]
    return lights, {"exam_bed": k.world_point((-1.2, b - 0.7, 0.67)), "counter": k.world_point((1.1, b - 0.3, 0.94))}


def set_park(k, pal):
    ground = bpy.data.materials.new("grass")
    ground.use_nodes = True
    nt = ground.node_tree
    gb = nt.nodes["Principled BSDF"]
    n = _noise(nt, 4.0, 8)
    nt.links.new(_mix(nt, (0.10, 0.20, 0.05), (0.22, 0.32, 0.08), n), gb.inputs["Base Color"])
    gb.inputs["Roughness"].default_value = 0.9
    _bump(nt, gb, _noise(nt, 400.0, 2), 0.6)
    k.plane("ground", (0, 10, 0), (80, 80), ground)
    path = mat_plain("path", (0.48, 0.40, 0.30), rough=0.95, grain=0.25, bump=0.4)
    k.box("path", (0.0, 4.0, 0.005), (1.6, 30, 0.01), path, bevel=0)
    dome = k.sphere("sky_dome", (0, 0, 0), 60, mat_sky("sky", strength=1.0), subdiv=4)
    dome.visible_shadow = False
    for p in dome.data.polygons:
        p.use_smooth = True
    bark = mat_plain("bark", (0.22, 0.15, 0.10), rough=0.95, grain=0.15, bump=0.4)
    rnd = random.Random(11)
    trees = [(-4, 6), (5, 8), (-7, 13), (2.5, 16), (-2, 20), (8, 18), (-10, 8), (11, 11), (-5.5, 25), (6, 27)]
    for i, (x, y) in enumerate(trees):
        h = rnd.uniform(3.5, 5.5)
        k.cyl(f"trunk{i}", (x, y, h / 2), 0.18, h, bark, radius2=0.1, segs=12)
        leaf = mat_leaf(f"canopy{i}", (rnd.uniform(0.08, 0.16), rnd.uniform(0.22, 0.32), rnd.uniform(0.04, 0.08)))
        for j in range(14):
            k.sphere(f"canopy{i}_{j}", (x + rnd.uniform(-1.4, 1.4), y + rnd.uniform(-1.4, 1.4), h + rnd.uniform(-0.8, 1.2)),
                     rnd.uniform(0.7, 1.2), leaf, scale=(1, 1, 0.85), subdiv=4, wobble=0.9)
    wood = mat_wood("bench_wood", pal["wood"], plank=False)
    iron = mat_plain("iron", (0.05, 0.05, 0.05), rough=0.5, metal=0.8)
    for i in range(4):
        k.box(f"bench_slat{i}", (2.2, 2.8 + i * 0.11, 0.45), (1.6, 0.09, 0.03), wood)
    k.box("bench_back", (2.2, 3.28, 0.75), (1.6, 0.03, 0.35), wood)
    for sx in (-0.7, 0.7):
        k.box(f"bench_leg{sx}", (2.2 + sx, 2.95, 0.22), (0.05, 0.45, 0.45), iron)
    k.cyl("lamp_post", (-2.0, 4.5, 1.6), 0.05, 3.2, iron, segs=12)
    k.sphere("lamp_globe", (-2.0, 4.5, 3.25), 0.16, mat_plain("globe", (0.95, 0.95, 0.9), rough=0.3))
    for i in range(14):
        x, y = rnd.uniform(-6, 6), rnd.uniform(2, 12)
        if abs(x) < 1.2:
            continue
        k.sphere(f"bush{i}", (x, y, 0.25), rnd.uniform(0.35, 0.6), mat_leaf(f"bush{i}"), scale=(1.3, 1, 0.7), subdiv=3, wobble=0.15)
    grass_patch(k, (-3.05, 2.5, 0), (4.4, 10))    # left and right of the path
    grass_patch(k, (3.05, 2.5, 0), (4.4, 10))
    sun = k.light("sun", "SUN", (5, -5, 10), 4.0, (1.0, 0.94, 0.84), size=2, aim=(0, 0, 0))
    fill = k.light("sky_fill", "AREA", (0, -3, 4), 400, (0.75, 0.85, 1.0), size=6, aim=(0, 0, 1))
    return [sun, fill], {"bench_seat": k.world_point((2.2, 2.95, 0.47))}


def grass_patch(k, center, size, density=40000):
    """Real grass blades (hair particles) near the camera; the far ground stays a texture."""
    blade = bpy.data.materials.get("grass_blade") or mat_leaf("grass_blade", (0.16, 0.30, 0.07))
    pad = k.plane(f"grass_patch_{center[0]:+.0f}", (center[0], center[1], 0.002), size, blade)
    ps = pad.modifiers.new("grass", "PARTICLE_SYSTEM").particle_system
    st = ps.settings
    st.type = "HAIR"
    st.count = density
    st.normal_factor = 0.022         # measured: blade length ~= 4 x normal_factor (~9 cm)
    st.factor_random = 0.004         # random velocity makes blades much longer; keep it tiny
    st.use_advanced_hair = False
    st.brownian_factor = 0.02
    st.child_type = "INTERPOLATED"
    st.child_percent = 12
    st.rendered_child_count = 12
    st.root_radius, st.tip_radius = 1.0, 0.0
    st.radius_scale = 0.004
    st.material_slot = blade.name
    st.child_length_threshold = 0.0
    st.kink = "WAVE"
    st.kink_amplitude = 0.01
    st.roughness_2 = 0.03
    pad.show_instancer_for_render = True
    return pad


BUILDERS = {"kitchen": set_kitchen, "living_room": set_living_room, "bathroom": set_bathroom, "bedroom": set_bedroom,
            "office": set_office, "clinic": set_clinic, "park": set_park}


def build(name, parent_collection, origin=(0, 0, 0), rot_z=0.0, variant=0):
    """Build a set into a new collection ENV_<name>. Returns {"collection", "lights", "anchors"}."""
    col = bpy.data.collections.new(f"ENV_{name}")
    parent_collection.children.link(col)
    k = Kit(col, origin, rot_z)
    pal = PALETTES[variant % len(PALETTES)]
    lights, anchors = BUILDERS[name](k, pal)
    scene = bpy.context.scene
    if scene.world is None:
        scene.world = bpy.data.worlds.new("ENV_WORLD")
    w = scene.world
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.8, 0.85, 0.9, 1) if name == "park" else (0.6, 0.58, 0.55, 1)
        bg.inputs["Strength"].default_value = 0.3 if name == "park" else 0.08
    return {"collection": col, "lights": lights, "anchors": anchors}


# ---------------------------------------------------------------- test render
def test_still(name, variant, who=None):
    import characters as C
    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    env = build(name, scene.collection, variant=variant)
    if who:
        col = C.append_character(who, scene.collection)
        objs = C.objects_of(col)
        C.tune_character(objs, who)
        if name == "park":
            for o in objs.values():
                if o.parent is None:
                    o.location.y -= 0.0
    cam_d = bpy.data.cameras.new("CAM")
    cam_d.lens = 35
    cam = bpy.data.objects.new("CAM", cam_d)
    scene.collection.objects.link(cam)
    cam.location = (0.35, -2.2, 1.45)
    cam.rotation_euler = (Vector((0, 0.6, 1.15)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam_d.dof.use_dof = True
    cam_d.dof.focus_distance = (Vector((0, 0, 1.2)) - cam.location).length
    cam_d.dof.aperture_fstop = 2.8
    scene.camera = cam
    r = scene.render
    r.engine = "CYCLES"
    scene.cycles.device = "GPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == "OPTIX"
    scene.cycles.samples = 96
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_use_gpu = True
    r.resolution_x, r.resolution_y, r.resolution_percentage = 1080, 1920, 50
    r.film_transparent = False
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Punchy"
    except TypeError:
        pass
    out = os.path.join(ROOT, "output", "_environments")
    os.makedirs(out, exist_ok=True)
    r.filepath = os.path.join(out, f"env_{name}{'_' + who if who else ''}.png")
    bpy.ops.render.render(write_still=True)
    print(f"[env] still -> {r.filepath}", flush=True)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    names = SETS if argv and argv[0] == "all" else argv[:1]
    if not names or any(n not in BUILDERS for n in names):
        sys.exit(f"usage: ... -- <{'|'.join(SETS)}|all> [--variant N] [--with <character>]")
    variant = int(argv[argv.index("--variant") + 1]) if "--variant" in argv else 0
    who = argv[argv.index("--with") + 1] if "--with" in argv else None
    for i, n in enumerate(names):
        test_still(n, variant + i, who)
