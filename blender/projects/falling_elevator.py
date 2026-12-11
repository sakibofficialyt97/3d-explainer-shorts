"""
"Can You Survive A Falling Elevator? 😱" (original script and design).

    blender --background --python blender/projects/falling_elevator.py

Cast and places chosen for this story:
  * Malik (mid 20s, office worker) in a modern office lift: scrolls his phone (1), the car falls and he
    tries the "jump at the last second" (3, 4), backs into the wall (10), lies flat for the impact (11)
  * the shaft: ropes fray and snap (2), six ropes up to the sheave (5), five vanish and one still holds (6),
    the car drops (7), the safety gear bites the rail with sparks (9)
  * machine room: the governor spins up and trips (8)
  * the building cut open: the car streaks down, a huge red arrow (fall) next to a tiny green one (jump) (4)
  * 1945: a stepped Art Deco skyscraper at dusk (12), an old brick shaft seen from the pit as the car
    plunges (13), the wreck where Lou, the operator, slowly lifts her head, alive (14, soft ending)
Every beat is timed to the word timings in captions.json.
"""

import json
import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import anim_kit as A  # noqa: E402
import characters as C  # noqa: E402
import environments as E  # noqa: E402
import pipeline as P  # noqa: E402
import scene_kit as K  # noqa: E402
from scene_kit import blink, empty, key_loc, key_rot, key_vis, link, principled  # noqa: E402

PROJECT = "falling-elevator"
DATA = json.load(open(os.path.join(P.PROJECTS_DIR, PROJECT, "shots.json"), encoding="utf-8"))
FPS = DATA["fps"]
SHOTS = {s["id"]: s for s in DATA["shots"]}
SR = lambda sid: P.shot_frames(SHOTS[sid], FPS)  # noqa: E731
F = lambda sec: round(sec * FPS) + 1  # noqa: E731
RNG = random.Random(19)
MOVES = {}

CAB_O = Vector((0.0, 0.0, 0.0))        # modern car interior (floor at z 0) + the building cut-away around it
SH_O = Vector((40.0, 0.0, 0.0))        # modern shaft, car floor at z 0
GOV_O = Vector((60.0, 0.0, 0.0))       # machine room with the governor
S45_O = Vector((100.0, 0.0, 0.0))      # 1945 brick shaft, pit floor at z 0
T_O = Vector((5000.0, 0.0, 0.0))       # 1945 skyscraper (far away: its sky dome is huge)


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


# ------------------------------------------------------------------ materials
def brushed_steel(name, color=(0.72, 0.72, 0.74), rough=0.26, horizontal=True):
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Base Color"], (*color, 1))
    P.set_input(b, ["Metallic"], 1.0)
    P.set_input(b, ["Anisotropic"], 0.5)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (3, 260, 260) if horizontal else (260, 260, 3)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 1.0
    n.inputs["Detail"].default_value = 3.0
    nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = rough - 0.09
    mr.inputs["To Max"].default_value = rough + 0.09
    nt.links.new(n.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], b.inputs["Roughness"])
    return m


def rope_material(name, color=(0.52, 0.52, 0.54)):
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    P.set_input(b, ["Base Color"], (*color, 1))
    P.set_input(b, ["Metallic"], 1.0)
    P.set_input(b, ["Roughness"], 0.36)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    w = nt.nodes.new("ShaderNodeTexWave")
    w.wave_type, w.bands_direction = "BANDS", "DIAGONAL"
    w.inputs["Scale"].default_value = 42.0
    w.inputs["Distortion"].default_value = 0.5
    nt.links.new(tc.outputs["Object"], w.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.7
    nt.links.new(w.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def emit_mat(name, color, strength):
    """Emissive material whose strength can be keyed via key_emit()."""
    m = E.mat_emit(name, color, strength)
    return m


def key_emit(mat, frame, strength):
    sock = mat.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    sock.default_value = strength
    sock.keyframe_insert("default_value", frame=frame)


def uv_mapped_brick(name, brick_w, row_h, mortar, c1, c2, mortar_col, bias=0.0, rough=0.8,
                    emit_from_color=0.0, rough_glass=None, bump=0.25):
    """Brick / window-grid texture on walls facing X or Y: u = x + y, v = z (world-size units)."""
    m, nt = K.node_mat(name)
    b = nt.nodes["Principled BSDF"]
    geo = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Object"], sep.inputs["Vector"])
    add = nt.nodes.new("ShaderNodeMath")
    add.operation = "ADD"
    nt.links.new(sep.outputs["X"], add.inputs[0])
    nt.links.new(sep.outputs["Y"], add.inputs[1])
    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(add.outputs[0], comb.inputs["X"])
    nt.links.new(sep.outputs["Z"], comb.inputs["Y"])
    br = nt.nodes.new("ShaderNodeTexBrick")
    br.offset = 0.5 if not emit_from_color else 0.0
    nt.links.new(comb.outputs["Vector"], br.inputs["Vector"])
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Brick Width"].default_value = brick_w
    br.inputs["Row Height"].default_value = row_h
    br.inputs["Mortar Size"].default_value = mortar
    br.inputs["Bias"].default_value = bias
    br.inputs["Color1"].default_value = (*c1, 1)
    br.inputs["Color2"].default_value = (*c2, 1)
    br.inputs["Mortar"].default_value = (*mortar_col, 1)
    nt.links.new(br.outputs["Color"], b.inputs["Base Color"])
    if emit_from_color:
        inv = nt.nodes.new("ShaderNodeMath")
        inv.operation = "SUBTRACT"
        inv.inputs[0].default_value = 1.0
        nt.links.new(br.outputs["Fac"], inv.inputs[1])
        mul = nt.nodes.new("ShaderNodeMix")
        mul.data_type, mul.blend_type = "RGBA", "MULTIPLY"
        nt.links.new(inv.outputs[0], mul.inputs[0])
        nt.links.new(br.outputs["Color"], mul.inputs[6])
        mul.inputs[7].default_value = (0, 0, 0, 1)
        # windows (not mortar) emit their own colour: dark glass ~nothing, lit windows glow warm
        sel = nt.nodes.new("ShaderNodeMix")
        sel.data_type = "RGBA"
        nt.links.new(br.outputs["Fac"], sel.inputs[0])
        nt.links.new(br.outputs["Color"], sel.inputs[6])
        sel.inputs[7].default_value = (0, 0, 0, 1)
        nt.links.new(sel.outputs[2], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = emit_from_color
        rr = nt.nodes.new("ShaderNodeMapRange")
        rr.inputs["To Min"].default_value = rough_glass if rough_glass is not None else 0.15
        rr.inputs["To Max"].default_value = rough
        nt.links.new(br.outputs["Fac"], rr.inputs["Value"])
        nt.links.new(rr.outputs["Result"], b.inputs["Roughness"])
    else:
        b.inputs["Roughness"].default_value = rough
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = 9.0
        nt.links.new(geo.outputs["Object"], n.inputs["Vector"])
        dark = nt.nodes.new("ShaderNodeMix")
        dark.data_type, dark.blend_type = "RGBA", "MULTIPLY"
        dark.inputs[0].default_value = 0.35
        nt.links.new(br.outputs["Color"], dark.inputs[6])
        nt.links.new(n.outputs["Color"], dark.inputs[7])
        nt.links.new(dark.outputs[2], b.inputs["Base Color"])
    if bump:
        inv2 = nt.nodes.new("ShaderNodeMath")
        inv2.operation = "SUBTRACT"
        inv2.inputs[0].default_value = 1.0
        nt.links.new(br.outputs["Fac"], inv2.inputs[1])
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        nt.links.new(inv2.outputs[0], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])
    return m


def radial_glow(name, color_in, color_out, strength):
    """Soft elliptical glow (object-space spherical gradient), transparent at the rim. Node 'GLOW' = emission."""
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
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[1].position = 0.8
    nt.links.new(gr.outputs["Fac"], ramp.inputs["Fac"])
    em = nt.nodes.new("ShaderNodeEmission")
    em.name = "GLOW"
    em.inputs["Strength"].default_value = strength
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    pw = nt.nodes.new("ShaderNodeMath")
    pw.operation = "POWER"
    pw.inputs[1].default_value = 0.7
    nt.links.new(gr.outputs["Fac"], pw.inputs[0])
    nt.links.new(pw.outputs[0], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def volume_box(name, col, center, size, density, color=(1, 1, 1), aniso=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    v = nt.nodes.new("ShaderNodeVolumePrincipled")
    v.inputs["Color"].default_value = (*color, 1)
    v.inputs["Density"].default_value = density
    v.inputs["Anisotropy"].default_value = aniso
    nt.links.new(v.outputs[0], nt.nodes["Material Output"].inputs["Volume"])
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    ob = A.mesh_obj(name, col, bm, m, smooth=False)
    ob.location = center
    return ob, v.inputs["Density"]


def new_col(name, parent="SETS"):
    return P.get_collection(name, P.get_collection(parent))


def objs_in(col):
    return list(col.all_objects)


# ------------------------------------------------------------------ set: modern lift car (interior)
def build_cab():
    col = new_col("CAB")
    k = E.Kit(col, CAB_O, 0.0)
    steel = brushed_steel("CAB_STEEL")
    steel_v = brushed_steel("CAB_STEEL_V", horizontal=False)
    polished = principled("CAB_POLISHED", (0.85, 0.85, 0.87), rough=0.08, metal=1.0)
    seam = principled("CAB_SEAM", (0.03, 0.03, 0.035), rough=0.5)
    floor = E.mat_tiles("CAB_GRANITE", (0.10, 0.10, 0.11), size=0.5, grout=(0.05, 0.05, 0.05), gloss=0.2)
    ceil = E.mat_plain("CAB_CEIL", (0.85, 0.85, 0.84), rough=0.5)
    led = emit_mat("CAB_LED", (1.0, 0.97, 0.92), 2.2)
    red = emit_mat("CAB_RED", (1.0, 0.05, 0.03), 0.0)
    glass = principled("CAB_GLASS", (0.01, 0.01, 0.012), rough=0.05)
    btn_lit = emit_mat("CAB_BTN", (1.0, 0.55, 0.15), 3.0)
    car_paint = E.mat_plain("CAR_PAINT", (0.30, 0.32, 0.34), rough=0.5, metal=0.4)

    W, D, H = 2.0, 1.7, 2.5
    k.box("CAB_FLOOR", (0, 0, -0.04), (W + 0.12, D + 0.12, 0.08), floor, bevel=0)
    k.box("CAB_FLOOR_UNDER", (0, 0, -0.16), (W + 0.12, D + 0.12, 0.16), car_paint, bevel=0)
    # back wall: three brushed panels over a dark backing (the gaps read as seams)
    k.box("CAB_BACK_BACKING", (0, D / 2 + 0.045, H / 2), (W + 0.1, 0.03, H), seam, bevel=0)
    for i, x in enumerate((-0.67, 0.0, 0.67)):
        k.box(f"CAB_BACK_{i}", (x, D / 2 + 0.02, H / 2 + 0.05), (0.655, 0.02, H - 0.12), steel, bevel=0.002)
    for sx in (-1, 1):
        k.box(f"CAB_SIDE_BACKING_{sx}", (sx * (W / 2 + 0.045), 0, H / 2), (0.03, D + 0.1, H), seam, bevel=0)
        for i, y in enumerate((-0.565, 0.0, 0.565)):
            k.box(f"CAB_SIDE_{sx}_{i}", (sx * (W / 2 + 0.02), y, H / 2 + 0.05), (0.02, 0.555, H - 0.12), steel, bevel=0.002)
        # kick plate
        k.box(f"CAB_KICK_{sx}", (sx * (W / 2 + 0.005), 0, 0.06), (0.012, D, 0.12), seam, bevel=0)
    k.box("CAB_KICK_B", (0, D / 2 + 0.005, 0.06), (W, 0.012, 0.12), seam, bevel=0)
    # front wall with the closed doors: the camera sits behind it, so it is hidden from camera rays
    front = [k.box("CAB_FRONT_BACKING", (0, -D / 2 - 0.045, H / 2), (W + 0.1, 0.03, H), seam, bevel=0),
             k.box("CAB_DOOR_L", (-0.45, -D / 2 - 0.02, 1.05), (0.895, 0.02, 2.1), steel_v, bevel=0.002),
             k.box("CAB_DOOR_R", (0.45, -D / 2 - 0.02, 1.05), (0.895, 0.02, 2.1), steel_v, bevel=0.002),
             k.box("CAB_TRANSOM", (0, -D / 2 - 0.02, 2.3), (W, 0.02, 0.38), steel, bevel=0)]
    for ob in front:
        A.no_camera(ob)
    # ceiling, light panel, downlights
    k.box("CAB_CEILING", (0, 0, H + 0.02), (W + 0.1, D + 0.1, 0.04), ceil, bevel=0)
    led_panel = k.box("CAB_LED_PANEL", (0, 0.0, H - 0.008), (1.5, 1.15, 0.012), led, bevel=0)
    k.box("CAB_LED_FRAME", (0, 0.0, H - 0.004), (1.56, 1.21, 0.006), polished, bevel=0)
    red_strip = k.box("CAB_RED_STRIP", (0, 0.66, H - 0.02), (1.2, 0.03, 0.02), red, bevel=0)
    # handrails
    rails = [k.cyl("CAB_RAIL_B", (0, D / 2 - 0.05, 0.92), 0.019, W - 0.25, polished, rot=(0, math.radians(90), 0)),
             k.cyl("CAB_RAIL_L", (-W / 2 + 0.05, 0.05, 0.92), 0.019, D - 0.45, polished, rot=(math.radians(90), 0, 0)),
             k.cyl("CAB_RAIL_R", (W / 2 - 0.05, 0.05, 0.92), 0.019, D - 0.45, polished, rot=(math.radians(90), 0, 0))]
    for x in (-0.7, 0.0, 0.7):
        k.cyl(f"CAB_RAILPOST_B{x}", (x, D / 2 - 0.02, 0.92), 0.008, 0.06, polished, rot=(math.radians(90), 0, 0))
    for sx in (-1, 1):
        for y in (-0.4, 0.45):
            k.cyl(f"CAB_RAILPOST_{sx}{y}", (sx * (W / 2 - 0.02), y, 0.92), 0.008, 0.06, polished,
                  rot=(0, math.radians(90), 0))
    # button panel + floor display on the right wall near the door
    k.box("CAB_COP", (W / 2 - 0.005, -0.55, 1.2), (0.012, 0.2, 0.72), polished, bevel=0.003)
    for r in range(6):
        for c, y in enumerate((-0.585, -0.515)):
            lit = (r, c) in ((1, 0), (4, 1))
            k.cyl(f"CAB_BTN_{r}{c}", (W / 2 - 0.013, y, 0.96 + r * 0.085), 0.013, 0.006,
                  btn_lit if lit else polished, rot=(0, math.radians(90), 0))
    k.box("CAB_DISPLAY", (W / 2 - 0.012, -0.55, 1.68), (0.01, 0.16, 0.09), glass, bevel=0.002)
    arrow_m = emit_mat("CAB_ARROW", (1.0, 0.12, 0.05), 4.0)
    tri = A.arrow("CAB_DISPLAY_ARROW", col, arrow_m, 0.06, 0.025)
    tri.location = CAB_O + Vector((W / 2 - 0.019, -0.55, 1.71))
    tri.rotation_euler = (math.radians(180), 0, math.radians(90))
    # outside of the car (seen in the building cut-away): sling, crosshead, trailing broken ropes
    out = [k.box("CAR_STILE_L", (-W / 2 - 0.13, 0, 1.3), (0.08, 0.16, 3.1), car_paint),
           k.box("CAR_STILE_R", (W / 2 + 0.13, 0, 1.3), (0.08, 0.16, 3.1), car_paint),
           k.box("CAR_CROSSHEAD", (0, 0, H + 0.32), (W + 0.36, 0.2, 0.2), car_paint),
           k.box("CAR_PLANK", (0, 0, -0.32), (W + 0.36, 0.2, 0.16), car_paint),
           k.box("CAR_TOP", (0, 0, H + 0.08), (W + 0.12, D + 0.12, 0.08), car_paint, bevel=0)]
    rope_m = rope_material("CAB_ROPE")
    broken = []
    for i, y in enumerate((-0.125, -0.075, -0.025, 0.025, 0.075, 0.125)):
        pts = [CAB_O + Vector((0, y, H + 0.42)), CAB_O + Vector((0.08 * (i - 2.5), y * 3, H + 1.4)),
               CAB_O + Vector((0.2 * (i - 2.5), y * 6 + 0.1, H + 2.6))]
        broken.append(K.smooth_tube(f"CAR_BROKEN_ROPE_{i}", col, pts, 0.0085, rope_m))
    lights = P.get_collection("CAB_LIGHTS", P.get_collection("LIGHTS"))
    top = A.area("CAB_TOP", lights, CAB_O + Vector((0, 0, H - 0.08)), CAB_O + Vector((0, 0, 0)), 140,
                 (1.0, 0.96, 0.9), 1.4, 1.1)
    redl = A.point("CAB_EMERG", lights, CAB_O + Vector((0, 0.55, H - 0.12)), 0.0, (1.0, 0.08, 0.04), 0.15)
    fill = A.area("CAB_FILL", lights, CAB_O + Vector((0.4, -2.4, 1.5)), CAB_O + Vector((0, 0.3, 1.2)), 22,
                  (0.85, 0.9, 1.0), 1.2)
    for lo in (top, fill):
        lo.visible_camera = False
    return {"col": col, "led": led, "red": red, "top": top, "redl": redl, "fill": fill,
            "outside": out + broken, "broken": broken, "front": front}


# ------------------------------------------------------------------ set: the building cut open (shot 4)
def build_building():
    col = new_col("BUILDING")
    k = E.Kit(col, CAB_O, 0.0)
    root = empty("BLD_ROOT", CAB_O, col, 0.5)
    conc = E.mat_plain("BLD_CONCRETE", (0.42, 0.41, 0.40), rough=0.85, grain=0.1, bump=0.15)
    cut = E.mat_plain("BLD_CUT", (0.80, 0.78, 0.74), rough=0.9, grain=0.06)
    carpet = E.mat_fabric("BLD_CARPET", (0.20, 0.24, 0.30))
    wall = E.mat_plain("BLD_WALL", (0.82, 0.80, 0.76), rough=0.8)
    win = emit_mat("BLD_WINDOW", (0.35, 0.50, 0.85), 1.6)
    strip = emit_mat("BLD_STRIP", (1.0, 0.95, 0.85), 4.0)
    desk_m = E.mat_wood("BLD_DESK", (0.55, 0.40, 0.25), plank=False)
    chair_m = E.mat_plain("BLD_CHAIR", (0.08, 0.08, 0.09), rough=0.6)
    screen = emit_mat("BLD_SCREEN", (0.55, 0.75, 1.0), 2.0)
    leaf = E.mat_leaf("BLD_LEAF")
    rail_m = principled("BLD_RAIL", (0.22, 0.23, 0.24), rough=0.35, metal=1.0)
    speed = emit_mat("BLD_SPEED", (0.9, 0.95, 1.0), 3.0)
    objs = []
    FH = 3.6
    for i in range(-17, 4):
        z = i * FH
        for sx in (-1, 1):
            xc = sx * 4.9
            objs.append(k.box(f"BLD_SLAB_{i}_{sx}", (xc, 1.75, z - 0.16), (6.3, 5.5, 0.32), cut, bevel=0))
            objs.append(k.box(f"BLD_CARPET_{i}_{sx}", (xc, 1.75, z + 0.01), (6.3, 5.5, 0.02), carpet, bevel=0))
            objs.append(k.box(f"BLD_BACKWALL_{i}_{sx}", (xc, 4.45, z + FH / 2), (6.3, 0.2, FH), wall, bevel=0))
            objs.append(k.plane(f"BLD_WIN_{i}_{sx}", (xc, 4.34, z + 1.75), (5.2, 1.7), win,
                                rot=(math.radians(90), 0, 0)))
            for xs in (2.9, 5.6):
                objs.append(k.box(f"BLD_STRIP_{i}_{sx}_{xs}", (sx * xs, 1.75, z + FH - 0.34), (0.12, 4.6, 0.03),
                                  strip, bevel=0))
            for j, (dx, dy) in enumerate(((3.2, 1.0), (5.4, 2.6))):
                if RNG.random() < 0.85:
                    x = sx * dx
                    objs.append(k.box(f"BLD_DESK_{i}_{sx}_{j}", (x, dy, z + 0.74), (1.4, 0.7, 0.04), desk_m))
                    objs.append(k.box(f"BLD_DESKLEG_{i}_{sx}_{j}", (x, dy, z + 0.37), (1.3, 0.6, 0.72), chair_m,
                                      bevel=0))
                    objs.append(k.box(f"BLD_MON_{i}_{sx}_{j}", (x, dy + 0.2, z + 0.98), (0.55, 0.03, 0.34), screen))
                    objs.append(k.box(f"BLD_CHAIR_{i}_{sx}_{j}", (x + 0.1, dy - 0.6, z + 0.5), (0.5, 0.5, 0.08), chair_m))
            if RNG.random() < 0.5:
                objs.append(k.sphere(f"BLD_PLANT_{i}_{sx}", (sx * 7.2, 3.8, z + 0.7), 0.45, leaf, wobble=0.12))
    # shaft walls (cut), back wall, rails, joints
    for sx in (-1, 1):
        objs.append(k.box(f"BLD_SHAFTWALL_{sx}", (sx * 1.85, 0.2, -22.0), (0.2, 2.4, 80.0), conc, bevel=0))
        objs.append(k.box(f"BLD_RAIL_{sx}", (sx * 1.3, 0.0, -22.0), (0.06, 0.016, 80.0), rail_m, bevel=0))
    objs.append(k.box("BLD_SHAFTBACK", (0, 1.45, -22.0), (3.9, 0.2, 80.0), conc, bevel=0))
    for i in range(-17, 4):
        objs.append(k.box(f"BLD_JOINT_{i}", (0, 1.34, i * FH), (3.5, 0.01, 0.03), cut, bevel=0))
    # speed streaks beside the car
    for i in range(26):
        x = RNG.choice((-1, 1)) * RNG.uniform(1.15, 1.7)
        z = RNG.uniform(-60, 8)
        objs.append(k.box(f"BLD_STREAK_{i}", (x, RNG.uniform(-0.9, 0.6), z), (0.012, 0.012, RNG.uniform(0.8, 2.2)),
                          speed, bevel=0))
    for ob in objs:
        parent_keep(ob, root)
    # arrows: red = how fast the car falls, green = how fast he can jump
    red = emit_mat("ARROW_RED", (1.0, 0.08, 0.04), 6.0)
    green = emit_mat("ARROW_GREEN", (0.2, 1.0, 0.25), 6.0)
    a_red = A.arrow("ARROW_FALL", col, red, 3.0, 0.42)
    a_red.location = CAB_O + Vector((-1.5, -1.35, 3.0))
    a_red.rotation_euler = (math.radians(180), 0, 0)
    a_green = A.arrow("ARROW_JUMP", col, green, 0.42, 0.16)
    a_green.location = CAB_O + Vector((1.45, -1.35, 0.55))
    lights = P.get_collection("BLD_LIGHTS", P.get_collection("LIGHTS"))
    fl = A.area("BLD_FRONT", lights, CAB_O + Vector((0, -9, 4)), CAB_O + Vector((0, 0, 1.0)), 2600,
                (1.0, 0.96, 0.9), 10.0)
    fl.visible_camera = False
    return {"col": col, "root": root, "a_red": a_red, "a_green": a_green, "lights": [fl]}


# ------------------------------------------------------------------ set: modern shaft (car outside)
def build_shaft():
    col = new_col("SHAFT")
    k = E.Kit(col, SH_O, 0.0)
    scroll = empty("SHAFT_SCROLL", SH_O, col, 0.5)
    car = empty("CAR_ROOT", SH_O, col, 0.5)
    conc = E.mat_plain("SH_CONCRETE", (0.50, 0.49, 0.47), rough=0.9, grain=0.12, bump=0.2)
    rail_m = principled("SH_RAIL", (0.50, 0.50, 0.52), rough=0.22, metal=1.0)
    bracket_m = E.mat_plain("SH_BRACKET", (0.15, 0.25, 0.42), rough=0.55, metal=0.3)
    lamp_m = emit_mat("SH_LAMP", (0.85, 0.92, 1.0), 14.0)
    paint = E.mat_plain("SH_CAR_PAINT", (0.55, 0.57, 0.60), rough=0.45, metal=0.0)
    yellow = E.mat_plain("SH_YELLOW", (0.85, 0.60, 0.05), rough=0.5)
    steel = principled("SH_STEEL", (0.45, 0.46, 0.48), rough=0.32, metal=1.0)
    rope_m = rope_material("SH_ROPE")
    machine_m = E.mat_plain("SH_MACHINE", (0.18, 0.32, 0.26), rough=0.45, metal=0.2)
    jaw_m = principled("SH_JAW", (0.40, 0.40, 0.42), rough=0.3, metal=1.0, emit=0.0, emit_color=(1.0, 0.35, 0.05))

    shaft = []
    zc, zh = -20.0, 92.0
    shaft.append(k.box("SH_BACK", (0.4, 1.3, zc), (4.4, 0.2, zh), conc, bevel=0))
    shaft.append(k.box("SH_LEFT", (-1.7, 0, zc), (0.2, 2.6, zh), conc, bevel=0))
    shaft.append(k.box("SH_RIGHT", (2.5, 0, zc), (0.2, 2.6, zh), conc, bevel=0))
    front_hidden = A.no_camera(k.box("SH_FRONT", (0.4, -1.3, zc), (4.4, 0.2, zh), conc, bevel=0))
    front_seen = k.box("SH_FRONT_IN", (0.4, -1.31, zc), (4.4, 0.18, zh), conc, bevel=0)
    shaft += [front_hidden, front_seen]
    shaft.append(k.box("SH_TOPSLAB", (0.4, 0, 26.0), (4.4, 2.8, 0.3), conc, bevel=0))
    shaft.append(k.box("SH_PIT", (0.4, 0, -66.0), (4.4, 2.8, 0.3), conc, bevel=0))
    for sx in (-1, 1):
        shaft.append(k.box(f"SH_RAILBLADE_{sx}", (sx * 1.28, 0, zc), (0.08, 0.016, zh), rail_m, bevel=0))
        shaft.append(k.box(f"SH_RAILFLANGE_{sx}", (sx * 1.33, 0, zc), (0.016, 0.13, zh), rail_m, bevel=0))
    for i in range(-33, 13):
        z = i * 2.0
        for sx in (-1, 1):
            shaft.append(k.box(f"SH_BRACKET_{i}_{sx}", (sx * 1.38, 0.62, z), (0.07, 1.25, 0.09), bracket_m, bevel=0))
        if i % 2 == 0:
            shaft.append(k.box(f"SH_LAMP_{i}", (-1.58, 0.55, z + 1.0), (0.04, 0.5, 0.05), lamp_m, bevel=0))
            shaft.append(k.box(f"SH_JOINT_{i}", (0.4, 1.19, z), (4.3, 0.01, 0.03),
                               E.mat_plain(f"SH_JOINT_M{i}", (0.3, 0.3, 0.29)), bevel=0))
    # counterweight + its rails on the right
    shaft.append(k.box("SH_CW", (2.0, 0.35, 12.0), (0.42, 0.9, 2.4), E.mat_plain("SH_CW_M", (0.12, 0.12, 0.12))))
    for y in (-0.2, 0.9):
        shaft.append(k.box(f"SH_CWRAIL_{y}", (2.0, y, zc), (0.05, 0.016, zh), rail_m, bevel=0))
    # machine at the top: drive sheave, deflector, motor on beams
    shaft.append(k.cyl("SH_SHEAVE", (0.6, 0, 24.6), 0.6, 0.36, steel, rot=(math.radians(90), 0, 0)))
    shaft.append(k.cyl("SH_SHEAVE_HUB", (0.6, 0, 24.6), 0.12, 0.5, machine_m, rot=(math.radians(90), 0, 0)))
    shaft.append(k.cyl("SH_DEFLECT", (1.6, 0, 24.1), 0.4, 0.3, steel, rot=(math.radians(90), 0, 0)))
    shaft.append(k.cyl("SH_MOTOR", (0.6, 0.62, 24.6), 0.38, 0.55, machine_m, rot=(math.radians(90), 0, 0)))
    for y in (-0.5, 0.5):
        shaft.append(k.box(f"SH_BEAM_{y}", (0.4, y, 23.85), (4.2, 0.16, 0.3), bracket_m))
    for i, y in enumerate((-0.125, -0.075, -0.025, 0.025, 0.075, 0.125)):
        shaft.append(k.cyl(f"SH_CWROPE_{i}", (2.0, y, 18.5), 0.0085, 10.6, rope_m))
    for ob in shaft:
        parent_keep(ob, scroll)

    # ---- the car (stays put in shots 5-9: the shaft scrolls past it instead)
    W, D, H = 2.1, 1.8, 2.6
    carp = [k.box("SH_CAR_BODY", (0, 0, H / 2), (W, D, H), paint),
            k.box("SH_CAR_STILE_L", (-1.15, 0, 1.35), (0.08, 0.16, 3.3), paint),
            k.box("SH_CAR_STILE_R", (1.15, 0, 1.35), (0.08, 0.16, 3.3), paint),
            k.box("SH_CAR_CROSSHEAD", (0, 0, 2.95), (2.38, 0.22, 0.22), paint),
            k.box("SH_CAR_PLANK", (0, 0, -0.22), (2.38, 0.22, 0.18), paint),
            k.box("SH_CAR_HITCH", (0, 0, 3.09), (0.42, 0.34, 0.05), steel)]
    for sx in (-1, 1):
        for z in (2.95, -0.22):
            carp.append(k.box(f"SH_CAR_SHOE_{sx}_{z}", (sx * 1.24, 0, z), (0.12, 0.07, 0.16), steel))
        # car-top safety railing
        carp.append(k.cyl(f"SH_CAR_TOPRAIL_{sx}", (sx * 0.95, 0.3, H + 0.55), 0.016, 1.0, yellow))
        carp.append(k.cyl(f"SH_CAR_TOPRAIL_H{sx}", (sx * 0.95, -0.1, H + 1.05), 0.016, 0.9, yellow,
                          rot=(math.radians(90), 0, 0)))
    carp.append(k.box("SH_CAR_TOPLAMP", (-0.6, -0.6, H + 0.07), (0.3, 0.1, 0.08), lamp_m))
    hitch_y = (-0.125, -0.075, -0.025, 0.025, 0.075, 0.125)
    for i, y in enumerate(hitch_y):
        carp.append(k.cyl(f"SH_CAR_ROD_{i}", (0, y, 3.25), 0.007, 0.3, steel))
        carp.append(k.cyl(f"SH_CAR_SPRING_{i}", (0, y, 3.2), 0.018, 0.12, yellow, segs=12))
    # safety gear at the bottom of each stile: two jaws either side of the rail blade
    jaws = []
    for sx in (-1, 1):
        carp.append(k.box(f"SH_GEAR_BLOCK_{sx}", (sx * 1.24, 0, -0.22), (0.16, 0.16, 0.1), yellow))
        for sy in (-1, 1):
            j = k.box(f"SH_JAW_{sx}_{sy}", (sx * 1.28, sy * 0.031, -0.36), (0.1, 0.03, 0.15), jaw_m, bevel=0.004)
            jaws.append((j, sy))
        carp.append(k.cyl(f"SH_GEAR_ROD_{sx}", (sx * 1.21, -0.09, 1.2), 0.008, 3.0, steel))
    for ob in carp + [j for j, _ in jaws]:
        parent_keep(ob, car)
    # governor rope (moves with the car) on the left
    grope = k.cyl("SH_GOV_ROPE", (-1.48, 0.25, 0.0), 0.005, 130.0, rope_m)
    parent_keep(grope, car)

    # ---- ropes: intact set (shots 5, 6) and the set that snaps (shot 2)
    intact = []
    for i, y in enumerate(hitch_y):
        r = k.cyl(f"SH_ROPE_{i}", (0, y, (3.4 + 24.0) / 2), 0.0085, 24.0 - 3.4, rope_m, segs=16)
        intact.append(r)
        parent_keep(r, car)
    snap_low, snap_up, whiskers = [], [], []
    wire_m = principled("SH_WIRE", (0.6, 0.6, 0.62), rough=0.3, metal=1.0)
    for i, y in enumerate(hitch_y):
        lo = k.cyl(f"SH_SNAP_LOW_{i}", (0, y, (3.4 + 4.4) / 2), 0.0085, 1.0, rope_m, segs=16)
        parent_keep(lo, car)
        snap_low.append(lo)
        up = k.cyl(f"SH_SNAP_UP_{i}", (0, y, (4.4 + 24.0) / 2), 0.0085, 24.0 - 4.4, rope_m, segs=16)
        snap_up.append(up)
        for w in range(5):
            a = RNG.uniform(0, math.tau)
            wk = k.cyl(f"SH_WHISKER_{i}_{w}", (math.cos(a) * 0.012, y + math.sin(a) * 0.012, 4.4 + RNG.uniform(-0.03, 0.03)),
                       0.0012, 0.035, wire_m, segs=6,
                       rot=(RNG.uniform(-1.2, 1.2), RNG.uniform(-1.2, 1.2), 0))
            whiskers.append(wk)
    lights = P.get_collection("SH_LIGHTS", P.get_collection("LIGHTS"))
    top = A.area("SH_CARTOP", lights, SH_O + Vector((-0.6, -0.55, 3.0)), SH_O + Vector((0.1, 0, 6.5)), 260,
                 (1.0, 0.92, 0.8), 0.6)
    parent_keep(top, car)
    front = A.area("SH_FRONTKEY", lights, SH_O + Vector((-1.0, -3.6, 2.6)), SH_O + Vector((0, 0, 1.8)), 420,
                   (1.0, 0.95, 0.88), 2.5)
    rim = A.area("SH_RIM", lights, SH_O + Vector((1.9, 0.8, 4.5)), SH_O + Vector((0, 0, 2.0)), 160,
                 (0.7, 0.85, 1.0), 1.0)
    gear = A.area("SH_GEARKEY", lights, SH_O + Vector((0.8, -0.5, -0.9)), SH_O + Vector((1.28, 0, -0.38)), 90,
                  (1.0, 0.95, 0.9), 0.35)
    for lo in (top, front, rim, gear):
        lo.visible_camera = False
    return {"col": col, "front_seen": front_seen, "scroll": scroll, "car": car, "intact": intact, "snap_low": snap_low, "snap_up": snap_up,
            "whiskers": whiskers, "jaws": jaws, "jaw_m": jaw_m, "lights": [top, front, rim, gear]}


# ------------------------------------------------------------------ set: machine room governor (shot 8)
def build_governor():
    col = new_col("GOVERNOR")
    k = E.Kit(col, GOV_O, 0.0)
    floor = E.mat_plain("GOV_FLOOR", (0.38, 0.40, 0.41), rough=0.6, grain=0.08)
    wall = E.mat_plain("GOV_WALL", (0.62, 0.62, 0.60), rough=0.85, grain=0.08, bump=0.1)
    stripe = E.mat_plain("GOV_STRIPE", (0.85, 0.62, 0.05), rough=0.5)
    frame_m = E.mat_plain("GOV_FRAME", (0.12, 0.28, 0.45), rough=0.45, metal=0.3)
    steel = principled("GOV_STEEL", (0.55, 0.56, 0.58), rough=0.25, metal=1.0)
    red = E.mat_plain("GOV_RED", (0.70, 0.06, 0.04), rough=0.4, metal=0.2)
    rope_m = rope_material("GOV_ROPE")
    machine = E.mat_plain("GOV_MACHINE", (0.18, 0.32, 0.26), rough=0.45, metal=0.2)
    win = emit_mat("GOV_WINDOW", (0.75, 0.85, 1.0), 4.0)
    objs = [k.box("GOV_FLOORBOX", (0, 0.5, -0.05), (5, 5, 0.1), floor, bevel=0),
            k.box("GOV_BACKWALL", (0, 2.0, 1.6), (5, 0.15, 3.3), wall, bevel=0),
            k.box("GOV_LWALL", (-2.0, 0.5, 1.6), (0.15, 5, 3.3), wall, bevel=0),
            k.box("GOV_RWALL", (2.0, 0.5, 1.6), (0.15, 5, 3.3), wall, bevel=0),
            A.no_camera(k.box("GOV_FWALL", (0, -2.0, 1.6), (5, 0.15, 3.3), wall, bevel=0)),
            k.box("GOV_CEIL", (0, 0.5, 3.2), (5, 5, 0.1), wall, bevel=0),
            k.plane("GOV_WIN", (0.9, 1.92, 2.3), (1.0, 0.6), win, rot=(math.radians(90), 0, 0)),
            k.box("GOV_STRIPE1", (0, -0.42, 0.003), (0.9, 0.06, 0.006), stripe, bevel=0),
            k.box("GOV_STRIPE2", (0, 0.42, 0.003), (0.9, 0.06, 0.006), stripe, bevel=0),
            k.box("GOV_PLINTH", (0, 0.12, 0.25), (0.5, 0.3, 0.5), frame_m),
            k.box("GOV_BACKPLATE", (0, 0.08, 0.85), (0.52, 0.03, 0.62), frame_m),
            k.cyl("GOV_AXLE", (0, 0.03, 0.95), 0.022, 0.12, steel, rot=(math.radians(90), 0, 0)),
            k.cyl("BIG_MOTOR", (-1.1, 1.2, 0.65), 0.55, 0.9, machine, rot=(0, math.radians(90), 0)),
            k.box("BIG_MOTOR_BASE", (-1.1, 1.2, 0.08), (1.3, 0.9, 0.16), frame_m),
            k.box("CABINET", (1.3, 1.6, 0.95), (0.7, 0.4, 1.9), E.mat_plain("CABINET_M", (0.75, 0.75, 0.72)))]
    led_m = emit_mat("GOV_LED", (0.2, 1.0, 0.3), 5.0)
    for i in range(4):
        objs.append(k.sphere(f"CAB_LED_{i}", (1.12 + i * 0.07, 1.39, 1.6), 0.008, led_m, subdiv=1))
    sheave = empty("GOV_SHEAVE", GOV_O + Vector((0, 0, 0.95)), col, 0.1)
    parts = [k.cyl("GOV_WHEEL", (0, 0, 0.95), 0.2, 0.05, steel, segs=48, rot=(math.radians(90), 0, 0)),
             k.cyl("GOV_GROOVE", (0, 0, 0.95), 0.185, 0.054, E.mat_plain("GOV_DARK", (0.05, 0.05, 0.05)), segs=48,
                   rot=(math.radians(90), 0, 0)),
             k.cyl("GOV_HUB", (0, -0.02, 0.95), 0.045, 0.06, frame_m, rot=(math.radians(90), 0, 0))]
    for i in range(4):
        a = i * math.pi / 2
        parts.append(k.box(f"GOV_SPOKE_{i}", (math.cos(a) * 0.1, -0.03, 0.95 + math.sin(a) * 0.1), (0.13, 0.012, 0.02),
                           steel, rot=(0, -a, 0)))
    hinges = []
    for sx in (-1, 1):
        h = empty(f"GOV_HINGE_{sx}", GOV_O + Vector((sx * 0.055, -0.045, 0.95 + sx * 0.02)), col, 0.02)
        w1 = k.box(f"GOV_FLY_{sx}", (sx * 0.055 + sx * 0.06, -0.045, 0.95 + sx * 0.02), (0.13, 0.018, 0.03), red)
        w2 = k.cyl(f"GOV_FLYW_{sx}", (sx * 0.055 + sx * 0.12, -0.045, 0.95 + sx * 0.02), 0.024, 0.03, red,
                   rot=(math.radians(90), 0, 0))
        for w in (w1, w2):
            parent_keep(w, h)
        hinges.append((h, sx))
        parts.append(h)
    parts.append(k.cyl("GOV_SPRING", (0, -0.045, 0.95), 0.006, 0.16, steel, rot=(0, math.radians(90), math.radians(15))))
    for ob in parts:
        parent_keep(ob, sheave)
    # rope over the groove, down through the floor
    torus = bpy.data.meshes.new("GOV_ROPE_RING")
    bm = bmesh.new()
    segs, rs = 64, 8
    ring = []
    for i in range(segs):
        a = i / segs * math.tau
        rr = []
        for j in range(rs):
            b = j / rs * math.tau
            r = 0.19 + 0.007 * math.cos(b)
            rr.append(bm.verts.new((math.cos(a) * r, 0.007 * math.sin(b), math.sin(a) * r)))
        ring.append(rr)
    for i in range(segs):
        for j in range(rs):
            bm.faces.new((ring[i][j], ring[(i + 1) % segs][j], ring[(i + 1) % segs][(j + 1) % rs], ring[i][(j + 1) % rs]))
    bm.to_mesh(torus)
    bm.free()
    torus.materials.append(rope_m)
    tor = link(bpy.data.objects.new("GOV_ROPE_RING", torus), col)
    tor.location = GOV_O + Vector((0, 0, 0.95))
    objs.append(tor)
    for sx in (-1, 1):
        objs.append(k.cyl(f"GOV_ROPE_DOWN_{sx}", (sx * 0.19, 0, 0.0), 0.007, 1.9, rope_m))
    # trip lever and catch
    pivot = empty("GOV_TRIP_PIVOT", GOV_O + Vector((0.2, -0.07, 1.25)), col, 0.02)
    lever = k.box("GOV_TRIP_LEVER", (0.12, -0.07, 1.25), (0.17, 0.02, 0.025), stripe)
    pin = k.cyl("GOV_TRIP_PIN", (0.2, -0.07, 1.25), 0.015, 0.04, steel, rot=(math.radians(90), 0, 0))
    parent_keep(lever, pivot)
    objs += [pivot, pin, k.box("GOV_TRIP_BRACKET", (0.22, 0.0, 1.17), (0.05, 0.14, 0.18), frame_m)]
    lights = P.get_collection("GOV_LIGHTS", P.get_collection("LIGHTS"))
    key = A.area("GOV_KEY", lights, GOV_O + Vector((-0.9, -1.1, 1.8)), GOV_O + Vector((0, 0, 0.95)), 60,
                 (1.0, 0.88, 0.72), 0.9)
    rim = A.area("GOV_RIM", lights, GOV_O + Vector((0.8, 1.2, 1.9)), GOV_O + Vector((0, 0, 0.95)), 40,
                 (0.7, 0.85, 1.0), 0.8)
    bulb = A.point("GOV_BULB", lights, GOV_O + Vector((-0.5, 0.6, 2.9)), 60, (1.0, 0.8, 0.55), 0.1)
    flash = A.point("GOV_FLASH", lights, GOV_O + Vector((0.12, -0.12, 1.16)), 0.0, (1.0, 0.7, 0.3), 0.02)
    for lo in (key, rim):
        lo.visible_camera = False
    return {"col": col, "sheave": sheave, "hinges": hinges, "pivot": pivot, "flash": flash,
            "lights": [key, rim, bulb, flash]}


# ------------------------------------------------------------------ set: 1945 skyscraper at dusk (shot 12)
def build_tower():
    col = new_col("TOWER45")
    k = E.Kit(col, T_O, 0.0)
    sky = E.mat_sky("TW_SKY", horizon=(1.0, 0.52, 0.28), zenith=(0.08, 0.13, 0.32), strength=1.0)
    dome = k.sphere("TW_DOME", (0, 0, 0), 1500.0, sky, subdiv=4)
    ground = k.plane("TW_GROUND", (0, 0, 0), (3000, 3000), E.mat_plain("TW_ASPHALT", (0.08, 0.08, 0.085), rough=0.9))
    facade = uv_mapped_brick("TW_FACADE", 1.7, 3.6, 0.38, (0.025, 0.03, 0.04), (1.0, 0.62, 0.28),
                             (0.66, 0.60, 0.50), bias=-0.55, rough=0.85, emit_from_color=1.6, bump=0.0)
    facade2 = uv_mapped_brick("TW_FACADE2", 1.5, 3.3, 0.45, (0.02, 0.022, 0.03), (1.0, 0.7, 0.35),
                              (0.42, 0.30, 0.24), bias=-0.7, rough=0.9, emit_from_color=1.3, bump=0.0)
    stone = E.mat_plain("TW_STONE", (0.70, 0.64, 0.54), rough=0.8)
    objs = [dome, ground]
    tiers = [(34, 0, 26), (28, 26, 76), (23, 76, 150), (17, 150, 210), (11, 210, 238)]
    for i, (w, z0, z1) in enumerate(tiers):
        objs.append(k.box(f"TW_TIER_{i}", (0, 0, (z0 + z1) / 2), (w, w, z1 - z0), facade, bevel=0))
        objs.append(k.box(f"TW_CORNICE_{i}", (0, 0, z1 + 0.4), (w + 1.0, w + 1.0, 0.8), stone, bevel=0))
        # vertical piers on the corners (Art Deco setbacks)
        for sx in (-1, 1):
            for sy in (-1, 1):
                objs.append(k.box(f"TW_PIER_{i}_{sx}{sy}", (sx * (w / 2 + 0.2), sy * (w / 2 + 0.2), (z0 + z1) / 2 + 1),
                                  (1.2, 1.2, z1 - z0 + 2), stone, bevel=0))
    objs.append(k.cyl("TW_MAST", (0, 0, 255), 4.0, 34, stone, radius2=2.6))
    objs.append(k.cyl("TW_SPIRE", (0, 0, 285), 1.4, 26, E.mat_plain("TW_SPIRE_M", (0.5, 0.5, 0.52), metal=0.8,
                                                                     rough=0.3), radius2=0.15))
    beacon = emit_mat("TW_BEACON", (1.0, 0.15, 0.1), 30.0)
    objs.append(k.sphere("TW_BEACON", (0, 0, 298.5), 0.6, beacon))
    # neighbours (kept off the camera's line)
    for i in range(40):
        ang = RNG.uniform(0, math.tau)
        dist = RNG.uniform(55, 520)
        x, y = math.cos(ang) * dist, math.sin(ang) * dist
        if y < -40 and abs(x) < 120:      # in front of the tower towards the camera: keep low
            h = RNG.uniform(10, 35)
        else:
            h = RNG.uniform(25, 120)
        w = RNG.uniform(18, 40)
        objs.append(k.box(f"TW_NB_{i}", (x, y, h / 2), (w, RNG.uniform(18, 40), h),
                          facade2 if i % 3 else facade, bevel=0))
    fog, _ = volume_box("TW_FOG", col, T_O + Vector((0, 0, 120)), (2600, 2600, 260), 0.0012, (1.0, 0.85, 0.7))
    objs.append(fog)
    lights = P.get_collection("TW_LIGHTS", P.get_collection("LIGHTS"))
    sd = bpy.data.lights.new("TW_SUN", "SUN")
    sd.energy, sd.color, sd.angle = 2.6, (1.0, 0.58, 0.32), math.radians(3)
    sun = link(bpy.data.objects.new("TW_SUN", sd), lights)
    sun.rotation_euler = Vector((0.85, 0.5, -0.12)).to_track_quat("-Z", "Y").to_euler()
    return {"col": col, "lights": [sun]}


# ------------------------------------------------------------------ set: 1945 brick shaft, falling car, wreck
def build_shaft45():
    col = new_col("SHAFT45")
    k = E.Kit(col, S45_O, 0.0)
    brick = uv_mapped_brick("S45_BRICK", 0.23, 0.075, 0.012, (0.42, 0.16, 0.09), (0.30, 0.11, 0.07),
                            (0.45, 0.42, 0.38), rough=0.9, bump=0.35)
    conc = E.mat_plain("S45_PIT", (0.28, 0.26, 0.23), rough=0.95, grain=0.2, bump=0.3)
    rail = principled("S45_RAIL", (0.12, 0.10, 0.09), rough=0.6, metal=0.7)
    sky = emit_mat("S45_SKYLIGHT", (1.0, 0.95, 0.85), 6.0)
    rope_m = rope_material("S45_CABLE", (0.30, 0.28, 0.26))
    dust_m = emit_mat("S45_DUST", (1.0, 0.92, 0.8), 1.5)
    shaft = [k.box("S45_BACK", (0, 1.1, 42), (2.4, 0.25, 86), brick, bevel=0),
             k.box("S45_LEFT", (-1.1, 0, 42), (0.25, 2.4, 86), brick, bevel=0),
             k.box("S45_RIGHT", (1.1, 0, 42), (0.25, 2.4, 86), brick, bevel=0),
             k.box("S45_FRONT", (0, -1.1, 42), (2.4, 0.25, 86), brick, bevel=0),
             k.box("S45_FLOOR", (0, 0, -0.1), (2.4, 2.4, 0.2), conc, bevel=0),
             k.plane("S45_SKY", (0, 0, 84.5), (1.9, 1.9), sky, rot=(math.radians(180), 0, 0))]
    for sx in (-1, 1):
        shaft.append(k.box(f"S45_RAIL_{sx}", (sx * 0.93, 0, 42), (0.05, 0.03, 86), rail, bevel=0))
    for i in range(14):   # floor beams / landing sills every few metres
        shaft.append(k.box(f"S45_SILL_{i}", (0, -0.95, 3.6 + i * 5.8), (1.9, 0.12, 0.18), rail, bevel=0))
    for i in range(160):
        shaft.append(k.sphere(f"S45_DUSTSPECK_{i}", (RNG.uniform(-0.85, 0.85), RNG.uniform(-0.8, 0.8), RNG.uniform(1.0, 70)),
                              RNG.uniform(0.003, 0.008), dust_m, subdiv=1))
    # coiled cable heaped in the pit (it cushioned the real car)
    pts = []
    for i in range(260):
        a = i * 0.42
        r = 0.55 + 0.18 * math.sin(i * 0.13) + RNG.uniform(-0.04, 0.04)
        pts.append(S45_O + Vector((math.cos(a) * r - 0.05, math.sin(a) * r * 0.8 + 0.05, 0.03 + i * 0.0011 + RNG.uniform(0, 0.03))))
    coil = K.tube("S45_COIL", col, pts, 0.014, rope_m, res=3)
    shaft.append(coil)

    # ---- the falling car (shot 13): seen from below
    car = empty("CAR45_ROOT", S45_O, col, 0.3)
    wood_dark = E.mat_wood("S45_WOOD_DARK", (0.22, 0.13, 0.07), plank=True)
    iron = E.mat_plain("S45_IRON", (0.10, 0.10, 0.10), rough=0.55, metal=0.6)
    cparts = [k.box("CAR45_FLOOR", (0, 0, 0.05), (1.7, 1.55, 0.1), wood_dark),
              k.box("CAR45_PLANK", (0, 0, -0.08), (1.85, 0.2, 0.16), iron),
              k.box("CAR45_SILLBEAM_A", (0, -0.6, -0.05), (1.7, 0.1, 0.1), iron),
              k.box("CAR45_SILLBEAM_B", (0, 0.6, -0.05), (1.7, 0.1, 0.1), iron),
              k.box("CAR45_WALLS", (0, 0, 1.2), (1.72, 1.57, 2.3), wood_dark)]
    for i in range(3):
        cparts.append(K.smooth_tube(f"CAR45_CABLE_{i}", col,
                                    [S45_O + Vector((0.1 * i - 0.1, 0, 2.4)), S45_O + Vector((0.3 * i - 0.3, 0.2, 5.0)),
                                     S45_O + Vector((0.5 * i - 0.6, -0.1, 9.0))], 0.02, rope_m))
    for ob in cparts:
        parent_keep(ob, car)
    under = A.point("S45_UNDERLIGHT", P.get_collection("S45_LIGHTS", P.get_collection("LIGHTS")),
                    S45_O + Vector((0.2, -0.3, 3.0)), 260, (1.0, 0.82, 0.6), 0.3)

    # ---- the wreck at the bottom (shot 14): inside the old car
    wcol = new_col("WRECK45")
    w = E.Kit(wcol, S45_O, 0.0)
    wood = E.mat_wood("S45_WOOD", (0.36, 0.20, 0.10), plank=False)
    floorw = E.mat_wood("S45_FLOORW", (0.30, 0.18, 0.09), plank=True)
    brass = principled("S45_BRASS", (0.80, 0.56, 0.24), rough=0.32, metal=1.0)
    FZ = 0.36                                   # wreck floor top (sits on the cable heap)
    wreck = [w.box("WR_FLOOR", (0, 0, FZ - 0.05), (1.7, 1.55, 0.1), floorw, rot=(math.radians(2.0), math.radians(-1.5), 0)),
             w.box("WR_BASE", (0, 0, FZ - 0.25), (1.75, 1.6, 0.3), iron),
             w.box("WR_BACK", (0, 0.76, FZ + 1.1), (1.7, 0.05, 2.2), wood),
             w.box("WR_LEFT", (-0.84, 0, FZ + 1.1), (0.05, 1.55, 2.2), wood),
             w.box("WR_RIGHT", (0.86, 0.05, FZ + 1.05), (0.05, 1.55, 2.2), wood, rot=(0, math.radians(-6), math.radians(3))),
             w.box("WR_CEIL_A", (-0.45, 0, FZ + 2.22), (0.8, 1.55, 0.05), wood),
             w.box("WR_CEIL_B", (0.78, 0.45, FZ + 1.5), (0.5, 0.6, 0.04), wood, rot=(math.radians(8), math.radians(62), 0)),
             w.box("WR_RAIL_BACK", (0, 0.7, FZ + 0.95), (1.5, 0.04, 0.04), brass),
             w.box("WR_PANEL_BENT", (-0.83, 0.2, FZ + 0.6), (0.04, 0.7, 0.9), wood,
                   rot=(math.radians(12), math.radians(-10), 0))]
    # wainscot moulding lines on the back wall
    for zz in (0.85, 1.75):
        wreck.append(w.box(f"WR_MOULD_{zz}", (0, 0.735, FZ + zz), (1.68, 0.02, 0.03), brass))
    # bent brass scissor gate at the front
    for i in range(12):
        x = -0.8 + i * 0.145
        bend = 0.05 * math.sin(i * 0.9)
        wreck.append(w.box(f"WR_GATE_A_{i}", (x, -0.78 + bend, FZ + 1.0), (0.02, 0.015, 2.0), brass,
                           rot=(0, math.radians(14), math.radians(3 * math.sin(i)))))
        wreck.append(w.box(f"WR_GATE_B_{i}", (x + 0.07, -0.78 + bend, FZ + 1.0), (0.02, 0.015, 2.0), brass,
                           rot=(0, math.radians(-14), 0)))
    for i in range(22):   # splinters and plaster bits on the floor
        wreck.append(w.box(f"WR_DEBRIS_{i}", (RNG.uniform(-0.75, 0.75), RNG.uniform(-0.65, 0.2), FZ + 0.015),
                           (RNG.uniform(0.03, 0.25), RNG.uniform(0.01, 0.04), RNG.uniform(0.01, 0.03)),
                           wood if i % 3 else E.mat_plain(f"WR_PLASTER_{i}", (0.7, 0.68, 0.62)),
                           rot=(0, 0, RNG.uniform(0, math.pi))))
    bulb_m = principled("WR_BULB", (0.9, 0.9, 0.85), rough=0.1, transmission=0.8)
    wreck.append(w.sphere("WR_BULB", (0.25, 0.0, FZ + 1.55), 0.04, bulb_m))
    wreck.append(K.tube("WR_BULB_WIRE", wcol, [S45_O + Vector((0.3, 0.0, FZ + 2.2)), S45_O + Vector((0.25, 0.0, FZ + 1.6))],
                        0.003, iron))
    dust, dust_den = volume_box("WR_DUST", wcol, S45_O + Vector((0, -0.1, FZ + 1.1)), (1.9, 2.0, 2.3), 0.35,
                                (1.0, 0.95, 0.88), aniso=0.6)
    motes = []
    for i in range(90):
        m = w.sphere(f"WR_MOTE_{i}", (RNG.uniform(-0.6, 0.7), RNG.uniform(-0.6, 0.6), FZ + RNG.uniform(0.2, 2.0)),
                     RNG.uniform(0.002, 0.005), dust_m, subdiv=1)
        motes.append(m)
    lights = P.get_collection("S45_LIGHTS", P.get_collection("LIGHTS"))
    beam = A.spot("WR_BEAM", lights, S45_O + Vector((0.55, 0.25, FZ + 4.2)), S45_O + Vector((-0.1, 0.4, FZ + 0.4)),
                  700, (1.0, 0.88, 0.70), angle=26, blend=0.5, size=0.15)
    wfill = A.area("WR_FILL", lights, S45_O + Vector((0.5, -0.5, FZ + 1.6)), S45_O + Vector((0, 0.4, FZ + 0.8)), 22,
                   (0.75, 0.85, 1.0), 1.0)
    wfill.visible_camera = False
    return {"col": col, "car": car, "under": under, "wreck_col": wcol, "dust_den": dust_den, "motes": motes,
            "beam": beam, "wfill": wfill, "FZ": FZ, "shaft": shaft}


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
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.6, 0.58, 0.55, 1)
    bg.inputs["Strength"].default_value = 0.05
    ordered = sorted(DATA["shots"], key=lambda s: s["start"])
    for s, m in zip(ordered, P.resolve_cameras(ordered)):
        MOVES[s["id"]] = m
    rigc = P.get_collection("RIG")
    props = P.get_collection("PROPS")

    cab = build_cab()
    bld = build_building()
    sh = build_shaft()
    gov = build_governor()
    tw = build_tower()
    s45 = build_shaft45()

    # ------------------------------------------------ set visibility per shot
    key_vis(objs_in(cab["col"]), ranges(1, 3, 4, 10, 11), frame_end)
    key_vis(cab["outside"], ranges(4), frame_end)
    key_vis([cab["top"], cab["redl"], cab["fill"]], ranges(1, 3, 4, 10, 11), frame_end)
    key_vis(objs_in(bld["col"]) + bld["lights"], ranges(4), frame_end)
    key_vis(objs_in(sh["col"]), ranges(2, 5, 6, 7, 9), frame_end)
    key_vis(sh["intact"], ranges(5, 6), frame_end)
    key_vis([sh["front_seen"]], ranges(2, 5, 7, 9), frame_end)
    key_vis(sh["snap_low"] + sh["snap_up"] + sh["whiskers"], ranges(2), frame_end)
    key_vis(sh["lights"], ranges(2, 5, 6, 7, 9), frame_end)
    key_vis(objs_in(gov["col"]) + gov["lights"], ranges(8), frame_end)
    key_vis(objs_in(tw["col"]) + tw["lights"], ranges(12), frame_end)
    key_vis(s45["shaft"], ranges(13, 14), frame_end)
    key_vis([o for o in objs_in(s45["col"]) if o.name.startswith("CAR45")] + [s45["under"]], ranges(13), frame_end)
    key_vis(objs_in(s45["wreck_col"]) + [s45["beam"], s45["wfill"]], ranges(14), frame_end)

    # ------------------------------------------------ cab lighting moods
    led, red, top, redl = cab["led"], cab["red"], cab["top"], cab["redl"]

    def cab_light(sec, normal, emerg):
        f = F(sec)
        key_emit(led, f, 2.2 * normal)
        A.key_energy(top, f, 140 * normal)
        key_emit(red, f, 6.0 * emerg)
        A.key_energy(redl, f, 25 * emerg)

    cab_light(0.0, 1.0, 0.0)
    for sec, n in ((1.25, 1.0), (1.3, 0.15), (1.36, 0.9), (1.42, 0.1), (1.5, 0.7), (1.6, 0.2)):
        cab_light(sec, n, 0.0)
    flick = [(2.96, 0.35, 1.0), (3.4, 0.1, 0.6), (3.5, 0.4, 1.0), (4.6, 0.25, 0.8), (4.7, 0.45, 1.0),
             (6.0, 0.15, 0.7), (6.1, 0.4, 1.0), (6.89, 0.45, 1.0), (10.55, 0.45, 1.0),
             (22.97, 0.3, 1.0), (23.4, 0.05, 0.5), (23.5, 0.35, 1.0), (24.0, 0.1, 0.7), (24.1, 0.3, 1.0),
             (24.2, 0.45, 1.0), (26.12, 0.45, 1.0), (26.16, 0.0, 0.3), (26.4, 0.3, 0.8), (27.41, 0.45, 0.8)]
    for sec, n, e in flick:
        cab_light(sec, n, e)
    for idb in (led.node_tree, red.node_tree, top.data, redl.data):
        A.set_interp(idb, "LINEAR")

    # ------------------------------------------------ Malik
    chars = P.get_collection("CHARACTERS")
    mcol = C.append_character("malik", chars)
    mobjs = C.objects_of(mcol)
    C.tune_character(mobjs, "malik")
    marm = mobjs["malik"]
    R = A.Rig(marm)
    print("[elevator] malik signs", R.measure_all())
    mroot = empty("MALIK_ROOT", CAB_O, rigc, 0.2)
    parent_keep(marm, mroot)
    key_vis([o for o in mobjs.values() if o.type == "MESH"], ranges(1, 3, 4, 10, 11), frame_end)

    stand_a = CAB_O + Vector((0.15, 0.25, 0.0))
    stand_b = CAB_O + Vector((0.1, 0.35, 0.0))
    wall = CAB_O + Vector((0.0, 0.52, 0.0))
    lie = CAB_O + Vector((-0.86, 0.02, 0.105))
    for sid, loc, rot in ((1, stand_a, (0, 0, 0)), (3, stand_b, (0, 0, 0)), (10, wall, (0, 0, 0)),
                          (11, lie, (math.radians(-90), 0, math.radians(-90)))):
        key_loc(mroot, SR(sid)[0], loc)
        key_rot(mroot, SR(sid)[0], rot)
    A.set_interp(mroot, "CONSTANT")

    # phone in his right hand (shot 1)
    tgt = empty("IK_PHONE", stand_a + Vector((-0.06, -0.27, 1.33)), rigc, 0.03)
    pole = empty("POLE_PHONE", stand_a + Vector((-0.5, 0.3, 0.9)), rigc, 0.03)
    ik = A.add_ik(marm, "lowerarm02.R", tgt, pole)
    A.curl_fingers(marm, "R", 28)
    A.key_influence(ik, 1, 1.0)
    A.key_influence(ik, SR(1)[1], 1.0)
    A.key_influence(ik, SR(1)[1] + 1, 0.0)
    ph_case = E.mat_plain("PHONE_CASE", (0.05, 0.05, 0.06), rough=0.4)
    ph_screen = emit_mat("PHONE_SCREEN", (0.6, 0.78, 1.0), 2.5)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector((0.072, 0.009, 0.15)), verts=bm.verts)
    phone = A.mesh_obj("PHONE", props, bm, ph_case)
    scr = E.Kit(props, Vector((0, 0, 0)), 0.0).plane("PHONE_SCREEN", (0, 0, 0), (0.064, 0.14), ph_screen,
                                                      rot=(math.radians(90), 0, 0))
    phone.location = tgt.location + Vector((0.0, -0.035, 0.02))
    phone.rotation_euler = (math.radians(-55), 0, math.radians(8))
    scr.location = phone.location
    scr.rotation_euler = phone.rotation_euler
    bpy.context.view_layer.update()
    scr.location = phone.matrix_world @ Vector((0, -0.0047, 0))
    parent_keep(scr, phone)
    parent_keep(phone, tgt)
    key_vis([phone, scr], ranges(1), frame_end)

    # rest foot height (standing), used to keep feet on the floor while crouching
    scene.frame_set(1)
    A.pose_keys(R, 1, arm_down=52, head_down=22, eyes_down=8)
    scene.frame_set(1)
    foot0 = A.foot_drop(R, 1)

    def crouch_key(frame, **kw):
        A.pose_keys(R, frame, **kw)
        scene.frame_set(frame)
        marm.location = (0, 0, 0)
        d = A.foot_drop(R, frame) - foot0
        return -d

    def key_root_z(frame, z):
        marm.location = (0, 0, z)
        marm.keyframe_insert("location", frame=frame)

    # shot 1: phone, ding, flicker, looks up
    s1 = SR(1)
    A.pose_keys(R, F(0.9), arm_down=52, head_down=24, eyes_down=8)
    A.pose_keys(R, F(1.35), arm_down=52, head_down=18, eyes_down=2)
    A.pose_keys(R, F(1.58), arm_down=50, head_down=-8, eyes_down=-6, head_right=6)
    A.pose_keys(R, s1[1], arm_down=50, head_down=-10, eyes_down=-6, head_right=8)
    blink(marm, F(0.55), close_frames=3, hold=1)
    key_root_z(1, 0.0)
    key_root_z(s1[1], 0.0)

    def jump(t_crouch, t_off, t_peak, t_land, t_rec, end):
        """Crouch, spring up (root lifts), land, recover. Times in seconds."""
        A.pose_keys(R, F(t_crouch - 0.35), arm_down=38, head_down=4, eyes_down=4)
        key_root_z(F(t_crouch - 0.35), 0.0)
        z = crouch_key(F(t_crouch), spine=24, thigh=48, knee=92, arm_down=62, head_down=12, eyes_down=6)
        key_root_z(F(t_crouch), z)
        A.pose_keys(R, F(t_off), spine=-4, thigh=2, knee=4, arm_down=10, head_down=-12, eyes_down=-4)
        key_root_z(F(t_off), 0.18)
        A.pose_keys(R, F(t_peak), spine=0, thigh=14, knee=24, arm_down=14, head_down=-8)
        key_root_z(F(t_peak), 0.36)
        z = crouch_key(F(t_land), spine=16, thigh=30, knee=56, arm_down=40, head_down=6)
        key_root_z(F(t_land), z)
        z = crouch_key(F(t_rec), spine=4, thigh=6, knee=10, arm_down=42, head_down=-6)
        key_root_z(F(t_rec), z)
        A.pose_keys(R, end, spine=2, thigh=0, knee=0, arm_down=42, head_down=-8)
        key_root_z(end, 0.0)

    # shot 3: falling, looks around, then the "jump at the last second"
    s3 = SR(3)
    A.pose_keys(R, s3[0], arm_down=40, head_down=-18, eyes_down=-8, head_right=-6)
    key_root_z(s3[0], 0.0)
    A.pose_keys(R, F(3.7), arm_down=38, head_down=-12, eyes_down=-6, head_right=18)
    A.pose_keys(R, F(4.3), arm_down=38, head_down=8, eyes_down=8, head_right=0)
    jump(5.05, 5.32, 5.55, 5.85, 6.25, s3[1])
    blink(marm, F(3.2), close_frames=2, hold=1)
    # shot 4: same jump seen from the cut-away
    s4 = SR(4)
    A.pose_keys(R, s4[0], arm_down=40, head_down=-10, eyes_down=-4)
    key_root_z(s4[0], 0.0)
    jump(9.55, 9.78, 10.0, 10.3, 10.5, s4[1])
    # shot 10: backed against the wall, arms out bracing, looking up
    s10 = SR(10)
    A.pose_keys(R, s10[0], spine=-6, arm_down=12, head_down=-22, eyes_down=-10)
    key_root_z(s10[0], 0.0)
    for i, sec in enumerate((23.3, 23.6, 23.9)):
        A.pose_keys(R, F(sec), spine=-6, arm_down=10 + 3 * (i % 2), head_down=-20 + 4 * (i % 2), eyes_down=-10,
                    head_right=(-5, 6, -3)[i])
    A.pose_keys(R, s10[1], spine=-5, arm_down=12, head_down=-18, eyes_down=-8)
    key_root_z(s10[1], 0.0)
    # shot 11: lying flat, limbs a little apart, eyes up; blink at the impact
    s11 = SR(11)
    for f in (s11[0], s11[1]):
        A.pose_keys(R, f, arm_down=-8, head_down=0, eyes_down=-12, thigh_spread=7)
        key_root_z(f, 0.0)
    A.pose_keys(R, F(26.12), arm_down=-8, head_down=-6, eyes_down=-12, thigh_spread=7)
    A.pose_keys(R, F(26.4), arm_down=-8, head_down=2, eyes_down=-12, thigh_spread=7)
    blink(marm, F(26.1), close_frames=2, hold=8)
    blink(marm, F(24.9), close_frames=2, hold=1)
    for fc in P.iter_fcurves(marm.animation_data.action):
        if fc.data_path == "location":
            for kp in fc.keyframe_points:
                kp.interpolation = "BEZIER"

    # pressure glow under him + impact ring (shot 11)
    fx = P.get_collection("FX")
    pg = radial_glow("PRESSURE", (1.0, 0.55, 0.12), (1.0, 0.15, 0.05), 0.0)
    plane = E.Kit(fx, CAB_O, 0.0).plane("PRESSURE_SPREAD", (0.03, 0.02, 0.006), (2.0, 2.0), pg)
    plane.scale = (0.98, 0.42, 1.0)
    for sec, s in ((24.2, 0.0), (25.75, 0.0), (26.12, 1.8), (26.6, 1.1), (27.41, 0.6)):
        K.key_glow(pg, F(sec), s)
    ring_m = radial_glow("IMPACT_RING", (1.0, 0.85, 0.5), (1.0, 0.4, 0.1), 0.0)
    ring = E.Kit(fx, CAB_O, 0.0).plane("IMPACT_RING", (0.0, 0.0, 0.008), (2.0, 2.0), ring_m)
    for sec, s, g in ((26.08, 0.2, 0.0), (26.12, 0.3, 4.0), (26.6, 1.15, 0.0)):
        A.key_scale(ring, F(sec), (s, s * 0.8, 1))
        K.key_glow(ring_m, F(sec), g)
    key_vis([plane, ring], ranges(11), frame_end)

    # ------------------------------------------------ building scroll + arrows (shot 4)
    s4a, s4b = SR(4)
    key_loc(bld["root"], s4a, CAB_O)
    key_loc(bld["root"], s4b, CAB_O + Vector((0, 0, 12.0 * (s4b - s4a) / FPS)))
    A.set_interp(bld["root"], "LINEAR")
    for sec, s in ((7.85, 0.001), (8.25, 1.08), (8.4, 1.0)):
        A.key_scale(bld["a_red"], F(sec), (1, 1, s))
    for sec, s in ((9.95, 0.001), (10.2, 1.12), (10.32, 1.0)):
        A.key_scale(bld["a_green"], F(sec), (1, 1, s))

    # ------------------------------------------------ shaft: snap (2), hold (5, 6), drop (7), brakes (9)
    car = sh["car"]
    key_loc(car, 1, SH_O)
    t_snap = 2.20
    for f in range(F(t_snap), SR(2)[1] + 1):
        t = (f - F(t_snap)) / FPS
        key_loc(car, f, SH_O + Vector((0, 0, -5.5 * t * t)))
    key_loc(car, SR(5)[0], SH_O)
    for fc in P.iter_fcurves(car.animation_data.action):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.keyframe_points[-1].interpolation = "CONSTANT"
        fc.keyframe_points[-2].interpolation = "CONSTANT"
    # fray whiskers grow, then the upper ropes recoil
    for wk in sh["whiskers"]:
        A.key_scale(wk, F(1.7), 0.05)
        A.key_scale(wk, F(2.15), 1.0)
        A.key_scale(wk, F(2.2), 0.0)
    for i, up in enumerate(sh["snap_up"]):
        p0 = up.location.copy()
        key_loc(up, F(t_snap), p0)
        key_loc(up, F(t_snap + 0.25), p0 + Vector((RNG.uniform(-0.15, 0.15), RNG.uniform(-0.1, 0.1), 1.6)))
        key_loc(up, F(t_snap + 0.76), p0 + Vector((RNG.uniform(-0.3, 0.3), RNG.uniform(-0.2, 0.2), 2.3)))
        key_rot(up, F(t_snap), (0, 0, 0))
        key_rot(up, F(t_snap + 0.5), (RNG.uniform(-0.04, 0.04), RNG.uniform(-0.04, 0.04), 0))
    spark_m = emit_mat("SPARK", (1.0, 0.55, 0.15), 25.0)
    sparks = A.burst("SNAP_SPARK", fx, spark_m, SH_O + Vector((0, 0, 4.4)), 40, 3.2, F(t_snap), FPS, life=0.5,
                     gravity=-8.0, size=0.007)
    key_vis(sparks, ranges(2), frame_end)
    # shot 6: five ropes vanish one by one, the last one glints
    for i, (r, t) in enumerate(zip(sh["intact"][:5], (14.43, 14.67, 14.99, 15.31, 15.55))):
        A.key_scale(r, F(t - 0.02), 1.0)
        A.key_scale(r, F(t + 0.12), (0.0, 0.0, 1.0))
    last = sh["intact"][5]
    lm = rope_material("SH_ROPE_LAST")
    last.data.materials.clear()
    last.data.materials.append(lm)
    lb = lm.node_tree.nodes["Principled BSDF"]
    P.set_input(lb, ["Emission Color"], (0.4, 0.8, 1.0, 1))
    for sec, s in ((15.6, 0.0), (15.9, 2.5), (16.5, 0.6), (16.94, 0.4)):
        A.key_socket(lb.inputs["Emission Strength"], F(sec), s)
    for sec, dz in ((15.9, 0.0), (16.0, -0.035), (16.18, 0.012), (16.35, 0.0)):
        key_loc(car, F(sec), SH_O + Vector((0, 0, dz)))
    for fc in P.iter_fcurves(car.animation_data.action):
        for kp in fc.keyframe_points:
            if kp.co.x >= F(15.9):
                kp.interpolation = "BEZIER"
    # shaft scroll: accelerating drop, then the safety gear stops it
    t0, t_grip, t_stop = 16.94, 21.53, 22.15
    vmax, acc = 14.0, 6.0
    z = 0.0
    v = 3.0
    scroll = sh["scroll"]
    key_loc(scroll, F(t0) - 1, SH_O)
    for f in range(F(t0), F(t_stop) + 1):
        t = (f - F(t0)) / FPS + t0
        if t < t_grip:
            v = min(vmax, v + acc / FPS)
        else:
            v = max(0.0, v - vmax / ((t_stop - t_grip) * FPS))
        z += v / FPS
        key_loc(scroll, f, SH_O + Vector((0, 0, z)))
    A.set_interp(scroll, "LINEAR")
    # the jaws ride up and bite at the grip, glowing hot
    for j, sy in sh["jaws"]:
        p0 = j.location.copy()
        key_loc(j, F(21.38), p0)
        key_loc(j, F(21.53), p0 + Vector((0, -sy * 0.0065, 0.03)))
    jm = sh["jaw_m"].node_tree.nodes["Principled BSDF"]
    for sec, s in ((21.5, 0.0), (21.7, 3.0), (22.2, 4.5), (22.97, 2.0)):
        A.key_socket(jm.inputs["Emission Strength"], F(sec), s)
    gear_sparks = []
    for i, (sec, n) in enumerate(((21.53, 40), (21.66, 32), (21.8, 26), (21.93, 18), (22.05, 10))):
        for sx in (1,):
            gear_sparks += A.burst(f"GEAR_SPARK_{i}", fx, spark_m, SH_O + Vector((sx * 1.27, -0.03, -0.42)), n, 2.6,
                                   F(sec), FPS, life=0.45, gravity=-5.0, size=0.0045, seed=10 + i,
                                   spread=Vector((1, 1, 0.6)), bias=Vector((0, -0.4, 0.6)))
    key_vis(gear_sparks, ranges(9), frame_end)

    # ------------------------------------------------ governor (shot 8)
    g0, g_trip, g_end = 18.95, 20.39, 20.55
    ang = 0.0
    sheave = gov["sheave"]
    for f in range(SR(8)[0], SR(8)[1] + 1):
        t = (f - 1) / FPS
        if t <= g_trip:
            w = 2.0 + 16.0 * ((t - g0) / (g_trip - g0)) ** 2
        else:
            w = max(0.0, 18.0 * (1 - (t - g_trip) / (g_end - g_trip)))
        ang += w / FPS
        key_rot(sheave, f, (0, -ang, 0))
        fling = min(1.0, max(0.0, (w - 6.0) / 12.0)) if t <= g_trip else 1.0
        for h, sx in gov["hinges"]:
            key_rot(h, f, (0, math.radians(32) * fling * sx, 0))
    A.set_interp(sheave, "LINEAR")
    key_rot(gov["pivot"], F(g_trip) - 1, (0, 0, 0))
    key_rot(gov["pivot"], F(g_trip) + 1, (0, math.radians(-24), 0))
    for f, e in ((F(g_trip) - 1, 0.0), (F(g_trip), 80.0), (F(g_trip) + 4, 0.0)):
        A.key_energy(gov["flash"], f, e)
    gsp = A.burst("GOV_SPARK", fx, spark_m, GOV_O + Vector((0.12, -0.08, 1.16)), 22, 1.4, F(g_trip), FPS, life=0.35,
                  gravity=-6.0, size=0.003)
    key_vis(gsp, ranges(8), frame_end)

    # ------------------------------------------------ 1945: the car plunges (13), the wreck (14)
    car45 = s45["car"]
    for f in range(SR(13)[0], SR(13)[1] + 1):
        t = (f - SR(13)[0]) / FPS
        z = 40.0 - 0.5 * 10.4 * t * t
        key_loc(car45, f, S45_O + Vector((0.02 * math.sin(t * 7), 0.015 * math.sin(t * 5), max(0.6, z))))
        key_rot(car45, f, (0.02 * math.sin(t * 4), 0.025 * math.sin(t * 3), 0))
    dd = s45["dust_den"]
    for sec, d in ((31.95, 0.5), (32.4, 0.22), (33.4, 0.1), (34.77, 0.07)):
        A.key_socket(dd, F(sec), d)
    for sec, e in ((31.95, 500), (32.6, 1500), (33.6, 2400), (34.77, 2600)):
        A.key_energy(s45["beam"], F(sec), e)
    for m in s45["motes"]:
        p = m.location.copy()
        key_loc(m, SR(14)[0], p)
        key_loc(m, SR(14)[1], p + Vector((RNG.uniform(-0.05, 0.05), RNG.uniform(-0.05, 0.05), -RNG.uniform(0.05, 0.2))))

    # Lou, sitting in the wreck against the back wall, slowly lifts her head
    lcol = C.append_character("lou", chars)
    lobjs = C.objects_of(lcol)
    C.tune_character(lobjs, "lou")
    larm = lobjs["lou"]
    RL = A.Rig(larm)
    print("[elevator] lou signs", RL.measure_all())
    FZ = s45["FZ"]
    larm.location = S45_O + Vector((-0.05, 0.40, FZ))
    larm.rotation_euler = (0, 0, math.radians(8))
    s14 = SR(14)
    sit = dict(thigh=84, knee=22, spine=-10, arm_down=68, thigh_spread=10)
    A.pose_keys(RL, 1, head_down=38, eyes_down=10, **sit)
    scene.frame_set(1)
    bpy.context.view_layer.update()
    hip = (RL.world("upperleg01.L", tail=False).z + RL.world("upperleg01.R", tail=False).z) / 2
    larm.location.z += (FZ + 0.13) - hip
    for sec, hd, ed, hr in ((31.95, 40, 12, -6), (32.7, 38, 10, -6), (33.5, 22, 4, -2), (34.2, 8, -2, 3),
                            (34.77, 5, -3, 4)):
        A.pose_keys(RL, F(sec), head_down=hd, eyes_down=ed, head_right=hr, **sit)
    blink(larm, F(33.1), close_frames=3, hold=2)
    blink(larm, F(34.35), close_frames=2, hold=1)
    key_vis([o for o in lobjs.values() if o.type == "MESH"], ranges(14), frame_end)

    # ------------------------------------------------ cameras
    cam(1, CAB_O + Vector((0.13, 0.25, 1.40)), 24, 1.0, 20, 2, fstop=2.8)
    cam_at(2, SH_O + Vector((-0.95, -1.05, 3.55)), SH_O + Vector((0.0, 0.0, 4.25)), 24)
    cam(3, CAB_O + Vector((0.1, 0.35, 1.15)), 24, 1.55, 22, 6, fstop=0)
    cam(4, CAB_O + Vector((0.0, 0.0, 1.45)), 35, 6.0, 0, 3)
    cam_at(5, SH_O + Vector((-0.75, -0.95, 3.45)), SH_O + Vector((0.1, 0.0, 9.0)), 20)
    cam_at(6, SH_O + Vector((0.6, -5.2, 2.3)), SH_O + Vector((0.0, 0.0, 3.0)), 35)
    cam_at(7, SH_O + Vector((-1.15, -1.0, 4.4)), SH_O + Vector((0.35, 0.1, -1.2)), 20)
    cam_at(8, GOV_O + Vector((-0.55, -0.78, 1.22)), GOV_O + Vector((0.02, 0.0, 0.98)), 35, fstop=4.0)
    cam_at(9, SH_O + Vector((0.98, -0.42, -0.78)), SH_O + Vector((1.28, 0.0, -0.38)), 30, fstop=5.6)
    cam(10, CAB_O + Vector((0.0, 0.55, 1.35)), 24, 1.25, -22, 8, fstop=2.8)
    cam(11, CAB_O + Vector((0.0, 0.0, 0.2)), 24, 1.3, -90, 88)
    cam(12, T_O + Vector((0, 0, 118)), 30, 165, 12, -6)
    cam_at(13, S45_O + Vector((0.25, -0.55, 0.95)), S45_O + Vector((0.0, 0.05, 30.0)), 20)
    cam_at(14, S45_O + Vector((0.3, -0.62, FZ + 0.85)), S45_O + Vector((-0.08, 0.38, FZ + 0.62)), 24, fstop=2.8)

    for sid in SHOTS:
        bpy.data.objects[f"CAM_S{sid:02d}"].data.clip_end = 6000.0

    # shake: falling, impacts
    C_ = lambda sid: bpy.data.objects[f"CAM_S{sid:02d}"]  # noqa: E731
    A.add_shake(C_(2), F(2.2), SR(2)[1], 0.025, 11, decay=1.5, seed=2)
    A.add_shake(C_(3), SR(3)[0], SR(3)[1], 0.01, 9, seed=3)
    A.add_shake(C_(7), SR(7)[0], SR(7)[1], 0.012, 12, seed=7)
    A.add_shake(C_(9), F(21.5), SR(9)[1], 0.02, 14, decay=2.5, seed=9)
    A.add_shake(C_(10), SR(10)[0], SR(10)[1], 0.012, 10, seed=10)
    A.add_shake(C_(11), F(26.1), SR(11)[1], 0.05, 13, decay=4.0, seed=11)
    A.add_shake(C_(13), F(30.5), SR(13)[1], 0.01, 12, seed=13)
    A.add_shake(C_(14), SR(14)[0], F(33.0), 0.03, 12, decay=5.0, seed=14)

    scene.camera = bpy.data.objects["CAM_S01"]
    os.makedirs(P.SCENES_DIR, exist_ok=True)
    out = os.path.join(P.SCENES_DIR, f"{PROJECT}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"[elevator] saved {out} ({frame_end} frames)")


main()
