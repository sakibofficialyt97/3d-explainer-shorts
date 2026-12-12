"""
Recurring characters, built with MPFB2 (MakeHuman for Blender, GPL; system assets CC0).

One fixed spec per character below, so the same person looks identical in every shot and every
video. Change a character here, never per shot.

    blender --background --python blender/characters.py -- maya          # build -> blender/assets/characters/maya.blend
    blender --background --python blender/characters.py -- maya --still  # + a test portrait in output/_characters/
    blender --background --python blender/characters.py -- all --still   # whole roster + portraits

Roster so far: maya, kwame, aiko, arjun, grace, lucas, nadia, tom, zara. These are examples, not a fixed cast:
each story gets the people it needs (write a new spec: age, gender, ethnicity, job, clothes), never the
previous video's lead (see USED) and call tune_character(objs, name) after append_character.

Project scripts load a character with   C.append_character("maya", collection)
which appends the saved .blend (fast, identical every time); it is built on first use.

Needs: the MPFB extension (Blender 5.3 user_default repo) and the MakeHuman system assets pack
installed in MPFB's user data folder.
"""

import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHAR_DIR = os.path.join(ROOT, "blender", "assets", "characters")

# --------------------------------------------------------------------------- characters
# phenotype: MakeHuman macro sliders 0..1.  targets: extra MakeHuman targets (name, weight).
CHARACTERS = {
    # Young woman, early 20s, European.
    "maya": {
        "phenotype": {
            "gender": 0.0, "age": 0.42, "muscle": 0.45, "weight": 0.42, "proportions": 0.75,
            "height": 0.5, "cupsize": 0.45, "firmness": 0.55,
            "race": {"asian": 0.15, "caucasian": 0.7, "african": 0.15},
        },
        "skin": "young_caucasian_female/young_caucasian_female.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.20, 0.09, 0.03, 1.0], "IrisMajorColor": [0.42, 0.22, 0.08, 1.0]},
        "eyebrows": "eyebrow001/eyebrow001.mhclo",
        "eyelashes": "eyelashes01/eyelashes01.mhclo",
        "hair": "ponytail01/ponytail01.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["female_casualsuit01/female_casualsuit01.mhclo"],
        "rig": "default",
        "look": {"tint": (0.86, 0.50, 0.40), "tint_strength": 0.12,
                 "recolor": {"female_casualsuit01": (0.30, 0.32, 0.35)}},
    },
    # Young man, mid 20s, West African, dark skin, short hair.
    "kwame": {
        "phenotype": {"gender": 1.0, "age": 0.5, "muscle": 0.62, "weight": 0.5, "proportions": 0.7, "height": 0.62,
                      "race": {"african": 0.92, "caucasian": 0.05, "asian": 0.03}},
        "skin": "young_african_male/young_african_male.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.06, 0.03, 0.015, 1.0], "IrisMajorColor": [0.16, 0.08, 0.03, 1.0]},
        "eyebrows": "eyebrow007/eyebrow007.mhclo",
        "eyelashes": "eyelashes02/eyelashes02.mhclo",
        "hair": "short02/short02.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["male_casualsuit01/male_casualsuit01.mhclo", "shoes02/shoes02.mhclo"],
        "rig": "default",
        "look": {"tint": (0.40, 0.22, 0.14), "tint_strength": 0.06, "hair_hsv": (0.5, 0.2, 0.12)},
    },
    # Young woman, early 20s, East Asian, bob haircut.
    "aiko": {
        "phenotype": {"gender": 0.0, "age": 0.47, "muscle": 0.4, "weight": 0.38, "proportions": 0.75, "height": 0.42,
                      "cupsize": 0.4, "firmness": 0.55, "race": {"asian": 0.92, "caucasian": 0.06, "african": 0.02}},
        "skin": "young_asian_female/young_asian_female.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.07, 0.035, 0.015, 1.0], "IrisMajorColor": [0.17, 0.09, 0.04, 1.0]},
        "eyebrows": "eyebrow003/eyebrow003.mhclo",
        "eyelashes": "eyelashes03/eyelashes03.mhclo",
        "hair": "ponytail01/ponytail01.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["female_casualsuit01/female_casualsuit01.mhclo", "shoes03/shoes03.mhclo"],
        "rig": "default",
        "look": {"tint": (0.85, 0.58, 0.44), "tint_strength": 0.08, "hair_hsv": (0.5, 0.4, 0.3), "hair_color": (0.03, 0.025, 0.02),
                 "recolor": {"female_casualsuit01": (0.30, 0.34, 0.42)}},
    },
    # Man in his 30s, South Asian, medium-brown skin.
    "arjun": {
        "phenotype": {"gender": 1.0, "age": 0.62, "muscle": 0.5, "weight": 0.55, "proportions": 0.65, "height": 0.52,
                      "race": {"asian": 0.45, "caucasian": 0.35, "african": 0.2}},
        "skin": "young_asian_male/young_asian_male.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.05, 0.025, 0.01, 1.0], "IrisMajorColor": [0.14, 0.07, 0.03, 1.0]},
        "eyebrows": "eyebrow005/eyebrow005.mhclo",
        "eyelashes": "eyelashes02/eyelashes02.mhclo",
        "hair": "short04/short04.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["male_casualsuit03/male_casualsuit03.mhclo", "shoes01/shoes01.mhclo"],
        "rig": "default",
        "look": {"tint": (0.55, 0.33, 0.22), "tint_strength": 0.08, "skin_blend": ("skins/young_african_male/young_darkskinned_male_diffuse.png", 0.55),
                 "hair_hsv": (0.5, 0.3, 0.3)},
    },
    # Woman around 70, African, grey bob.
    "grace": {
        "phenotype": {"gender": 0.0, "age": 0.88, "muscle": 0.4, "weight": 0.6, "proportions": 0.6, "height": 0.45,
                      "cupsize": 0.55, "firmness": 0.35, "race": {"african": 0.9, "caucasian": 0.07, "asian": 0.03}},
        "skin": "old_african_female/old_african_female.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.06, 0.03, 0.015, 1.0], "IrisMajorColor": [0.15, 0.08, 0.035, 1.0]},
        "eyebrows": "eyebrow008/eyebrow008.mhclo",
        "eyelashes": "eyelashes01/eyelashes01.mhclo",
        "hair": "ponytail01/ponytail01.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["female_elegantsuit01/female_elegantsuit01.mhclo", "shoes04/shoes04.mhclo"],
        "rig": "default",
        "look": {"tint": (0.38, 0.22, 0.15), "tint_strength": 0.05, "hair_hsv": (0.5, 0.0, 1.7),
                 "recolor": {"female_elegantsuit01": (0.15, 0.38, 0.35)}},
    },
    # Young man, mid 20s, Latino, warm olive skin.
    "lucas": {
        "phenotype": {"gender": 1.0, "age": 0.52, "muscle": 0.55, "weight": 0.48, "proportions": 0.7, "height": 0.55,
                      "race": {"caucasian": 0.6, "african": 0.15, "asian": 0.25}},
        "skin": "young_caucasian_male2/young_caucasian_male2.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.10, 0.05, 0.02, 1.0], "IrisMajorColor": [0.26, 0.14, 0.05, 1.0]},
        "eyebrows": "eyebrow006/eyebrow006.mhclo",
        "eyelashes": "eyelashes02/eyelashes02.mhclo",
        "hair": "short01/short01.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["male_casualsuit02/male_casualsuit02.mhclo", "shoes05/shoes05.mhclo"],
        "rig": "default",
        "look": {"tint": (0.70, 0.43, 0.28), "tint_strength": 0.08, "skin_blend": ("skins/young_african_male/young_darkskinned_male_diffuse.png", 0.42),
                 "hair_hsv": (0.5, 0.8, 0.45), "recolor": {"male_casualsuit02": (0.30, 0.34, 0.18)}},
    },
    # Woman around 40, Middle Eastern, long dark hair, hazel eyes.
    "nadia": {
        "phenotype": {"gender": 0.0, "age": 0.66, "muscle": 0.45, "weight": 0.5, "proportions": 0.7, "height": 0.5,
                      "cupsize": 0.5, "firmness": 0.5, "race": {"caucasian": 0.75, "asian": 0.15, "african": 0.1}},
        "skin": "middleage_caucasian_female/middleage_caucasian_female.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.16, 0.14, 0.05, 1.0], "IrisMajorColor": [0.33, 0.28, 0.10, 1.0]},
        "eyebrows": "eyebrow004/eyebrow004.mhclo",
        "eyelashes": "eyelashes04/eyelashes04.mhclo",
        "hair": "long01/long01.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["female_casualsuit02/female_casualsuit02.mhclo", "shoes06/shoes06.mhclo"],
        "rig": "default",
        "look": {"tint": (0.74, 0.47, 0.32), "tint_strength": 0.08,
                 "skin_blend": ("skins/middleage_african_female/middleage_darkskinned_female_diffuse.png", 0.3),
                 "hair_hsv": (0.5, 0.9, 0.5), "recolor": {"female_casualsuit02": (0.42, 0.09, 0.13)}},
    },
    # Man around 75, European, blue eyes, work clothes.
    "tom": {
        "phenotype": {"gender": 1.0, "age": 0.92, "muscle": 0.4, "weight": 0.58, "proportions": 0.6, "height": 0.5,
                      "race": {"caucasian": 0.95, "asian": 0.03, "african": 0.02}},
        "skin": "old_caucasian_male/old_caucasian_male.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.10, 0.22, 0.40, 1.0], "IrisMajorColor": [0.22, 0.38, 0.60, 1.0]},
        "eyebrows": "eyebrow009/eyebrow009.mhclo",
        "eyelashes": "eyelashes01/eyelashes01.mhclo",
        "hair": "short04/short04.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["male_casualsuit03/male_casualsuit03.mhclo", "shoes01/shoes01.mhclo"],
        "rig": "default",
        "look": {"tint": (0.86, 0.55, 0.45), "tint_strength": 0.10, "hair_hsv": (0.5, 0.0, 4.0), "hair_color": (0.75, 0.74, 0.72)},
    },
    # Young woman, early 20s, mixed African/European, afro hair.
    "zara": {
        "phenotype": {"gender": 0.0, "age": 0.45, "muscle": 0.5, "weight": 0.45, "proportions": 0.75, "height": 0.55,
                      "cupsize": 0.45, "firmness": 0.6, "race": {"african": 0.55, "caucasian": 0.45, "asian": 0.0}},
        "skin": "young_african_female/young_african_female.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.12, 0.06, 0.02, 1.0], "IrisMajorColor": [0.30, 0.16, 0.06, 1.0]},
        "eyebrows": "eyebrow002/eyebrow002.mhclo",
        "eyelashes": "eyelashes03/eyelashes03.mhclo",
        "hair": "braid01/braid01.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["female_casualsuit02/female_casualsuit02.mhclo", "shoes02/shoes02.mhclo"],
        "rig": "default",
        "look": {"tint": (0.62, 0.38, 0.25), "tint_strength": 0.06,
                 "skin_blend": ("skins/young_caucasian_female/young_lightskinned_female_diffuse.png", 0.35),
                 "hair_hsv": (0.5, 0.8, 0.35), "recolor": {"female_casualsuit02": (0.70, 0.50, 0.12)}},
    },
    # kidney-stones: office worker, around 45, Middle Eastern, olive skin, greying short hair.
    "omar": {
        "phenotype": {"gender": 1.0, "age": 0.7, "muscle": 0.48, "weight": 0.62, "proportions": 0.62, "height": 0.55,
                      "race": {"caucasian": 0.72, "asian": 0.18, "african": 0.10}},
        "skin": "middleage_caucasian_male/middleage_caucasian_male.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.07, 0.035, 0.015, 1.0], "IrisMajorColor": [0.18, 0.10, 0.04, 1.0]},
        "eyebrows": "eyebrow010/eyebrow010.mhclo",
        "eyelashes": "eyelashes02/eyelashes02.mhclo",
        "hair": "short02/short02.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["male_casualsuit05/male_casualsuit05.mhclo", "shoes03/shoes03.mhclo"],
        "rig": "default",
        "look": {"tint": (0.62, 0.40, 0.26), "tint_strength": 0.12,
                 "skin_blend": ("skins/middleage_african_male/middleage_darkskinned_male_diffuse.png", 0.7),
                 "hair_hsv": (0.5, 0.15, 0.38)},
    },
    # kidney-stones: doctor, mid 30s, South Asian, braid, teal scrubs.
    "priya": {
        "phenotype": {"gender": 0.0, "age": 0.6, "muscle": 0.42, "weight": 0.45, "proportions": 0.72, "height": 0.45,
                      "cupsize": 0.45, "firmness": 0.55, "race": {"asian": 0.5, "caucasian": 0.32, "african": 0.18}},
        "skin": "young_asian_female/young_asian_female.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.05, 0.025, 0.01, 1.0], "IrisMajorColor": [0.13, 0.07, 0.03, 1.0]},
        "eyebrows": "eyebrow011/eyebrow011.mhclo",
        "eyelashes": "eyelashes04/eyelashes04.mhclo",
        "hair": "braid01/braid01.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["female_casualsuit01/female_casualsuit01.mhclo", "shoes01/shoes01.mhclo"],
        "rig": "default",
        "look": {"tint": (0.55, 0.34, 0.22), "tint_strength": 0.14,
                 "skin_blend": ("skins/young_african_female/young_darkskinned_female_diffuse.png", 0.8),
                 "hair_hsv": (0.5, 0.6, 0.3), "recolor": {"female_casualsuit01": (0.06, 0.30, 0.32)}},
    },
    # falling-elevator: office worker riding the lift, mid 20s, Black (Nigerian-American), short hair.
    "malik": {
        "phenotype": {"gender": 1.0, "age": 0.48, "muscle": 0.58, "weight": 0.48, "proportions": 0.72, "height": 0.6,
                      "race": {"african": 0.88, "caucasian": 0.08, "asian": 0.04}},
        "skin": "young_african_male/young_african_male.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.05, 0.025, 0.01, 1.0], "IrisMajorColor": [0.14, 0.07, 0.03, 1.0]},
        "eyebrows": "eyebrow009/eyebrow009.mhclo",
        "eyelashes": "eyelashes03/eyelashes03.mhclo",
        "hair": "afro01/afro01.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["male_elegantsuit01/male_elegantsuit01.mhclo", "shoes04/shoes04.mhclo"],
        "rig": "default",
        "look": {"tint": (0.36, 0.20, 0.12), "tint_strength": 0.08, "hair_hsv": (0.5, 0.2, 0.1), "hair_color": (0.03, 0.022, 0.018)},
    },
    # falling-elevator: 1945 elevator operator, about 20, American, bob, navy uniform.
    "lou": {
        "phenotype": {"gender": 0.0, "age": 0.4, "muscle": 0.42, "weight": 0.44, "proportions": 0.75, "height": 0.48,
                      "cupsize": 0.45, "firmness": 0.6, "race": {"caucasian": 0.9, "asian": 0.05, "african": 0.05}},
        "skin": "young_caucasian_female2/young_caucasian_female2.mhmat",
        "eyes": "high-poly/high-poly.mhclo",
        "eye_settings": {"IrisMinorColor": [0.05, 0.09, 0.12, 1.0], "IrisMajorColor": [0.12, 0.22, 0.30, 1.0]},
        "eyebrows": "eyebrow003/eyebrow003.mhclo",
        "eyelashes": "eyelashes01/eyelashes01.mhclo",
        "hair": "ponytail01/ponytail01.mhclo",
        "teeth": "teeth_base/teeth_base.mhclo",
        "tongue": "tongue01/tongue01.mhclo",
        "clothes": ["female_elegantsuit01/female_elegantsuit01.mhclo", "shoes06/shoes06.mhclo"],
        "rig": "default",
        "look": {"tint": (0.85, 0.55, 0.45), "tint_strength": 0.08, "hair_hsv": (0.5, 0.0, 1.0),
                 "hair_color": (0.20, 0.09, 0.035), "recolor": {"female_elegantsuit01": (0.025, 0.035, 0.09)}},
    },
}

# Videos already made, with their cast. Pick someone different (gender / skin / ethnicity / age) next time.
USED = {"contact-lens": ["maya"], "bruise-color": ["maya"], "kidney-stones": ["omar", "priya"],
        "falling-elevator": ["malik", "lou"], "airplane-windows": ["nadia", "tom"], "goosebumps": ["aiko"],
        "woodpecker-headaches": ["lucas"], "diver-bends": ["zara"],
        "giraffe-blood": ["kwame"], "chameleon-color": []}


def _mpfb():
    import importlib
    for name in ("bl_ext.user_default.mpfb",):
        try:
            return importlib.import_module(name)
        except ImportError:
            continue
    sys.exit("MPFB extension is not installed/enabled")


def build_character(name):
    """Create the character in the current scene. Returns the basemesh object."""
    spec = CHARACTERS[name]
    m = _mpfb()
    HumanService = m.services.humanservice.HumanService
    info = HumanService._create_default_human_info_dict()
    info["name"] = name
    info["phenotype"] = spec["phenotype"]
    for part in ("eyes", "eyebrows", "eyelashes", "hair", "teeth", "tongue"):
        info[part] = spec.get(part, "")
    info["clothes"] = spec.get("clothes", [])
    info["targets"] = [{"target": t, "value": v} for t, v in spec.get("targets", [])]
    info["skin_mhmat"] = spec["skin"]
    info["skin_material_type"] = "ENHANCED_SSS"
    info["eyes_material_type"] = "PROCEDURAL_EYES"
    info["eyes_material_settings"] = spec.get("eye_settings", {})
    info["rig"] = spec.get("rig", "")
    settings = HumanService.get_default_deserialization_settings()
    settings["subdiv_levels"] = 1
    settings["material_instances"] = "NEVER"
    basemesh = HumanService.deserialize_from_dict(info, settings)
    return basemesh


def character_path(name):
    return os.path.join(CHAR_DIR, f"{name}.blend")


def save_character(name):
    """Build into an empty file and save it as blender/assets/characters/<name>.blend."""
    bpy.ops.wm.read_homefile(use_empty=True)
    base = build_character(name)
    col = bpy.data.collections.new(f"CHAR_{name}")
    bpy.context.scene.collection.children.link(col)
    for ob in list(bpy.context.scene.collection.objects):
        bpy.context.scene.collection.objects.unlink(ob)
        col.objects.link(ob)
    os.makedirs(CHAR_DIR, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=character_path(name))
    print(f"[characters] saved {character_path(name)}")
    return base


def tune_character(objs, name):
    """Apply the character's fixed look (skin tint, SSS, clothing recolours). Call once after append."""
    import scene_kit as K
    look = CHARACTERS[name].get("look", {})
    body = objs[f"{name}.body"]
    for n in body.data.materials[0].node_tree.nodes:
        if n.type == "GROUP":
            vals = {"colorMixIn": (*look.get("tint", (0.86, 0.5, 0.4)), 1.0),
                    "colorMixInStrength": look.get("tint_strength", 0.1),
                    "SSS strength": 0.35, "Roughness": 0.42, "Pore strength": 0.25}
            for k, v in vals.items():
                if k in n.inputs:
                    n.inputs[k].default_value = v
    if "skin_blend" in look:
        rel, amount = look["skin_blend"]
        gt = next(n for n in body.data.materials[0].node_tree.nodes if n.type == "GROUP").node_tree
        tex = gt.nodes["DiffuseTexture"]
        data_dir = os.path.dirname(os.path.dirname(os.path.dirname(bpy.path.abspath(tex.image.filepath))))
        other = gt.nodes.new("ShaderNodeTexImage")
        other.image = bpy.data.images.load(os.path.join(data_dir, rel), check_existing=True)
        nt_link = gt.links.new
        nt_link(gt.nodes["Texture Coordinate"].outputs["UV"], other.inputs["Vector"])
        blend = gt.nodes.new("ShaderNodeMix")
        blend.data_type = "RGBA"
        blend.inputs[0].default_value = amount
        a = next(i for i in blend.inputs if i.name == "A" and i.type == "RGBA")
        b = next(i for i in blend.inputs if i.name == "B" and i.type == "RGBA")
        res = next(o for o in blend.outputs if o.name == "Result" and o.type == "RGBA")
        target = next(l.to_socket for l in gt.links if l.from_node == tex and l.from_socket.name == "Color")
        nt_link(tex.outputs["Color"], a)
        nt_link(other.outputs["Color"], b)
        nt_link(res, target)
    if "hair_hsv" in look:
        for nm, ob in objs.items():
            if ob.type == "MESH" and nm.split(".")[-1] in {CHARACTERS[name].get("hair", "").split("/")[0]}:
                for m in ob.data.materials:
                    nt = m.node_tree
                    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
                    link = bsdf.inputs["Base Color"].links[0]
                    hsv = nt.nodes.new("ShaderNodeHueSaturation")
                    h, sat, val = look["hair_hsv"]
                    hsv.inputs["Hue"].default_value, hsv.inputs["Saturation"].default_value = h, sat
                    hsv.inputs["Value"].default_value = val
                    nt.links.new(link.from_socket, hsv.inputs["Color"])
                    out = hsv.outputs["Color"]
                    if "hair_color" in look:   # greyish strand textures: multiply in a real colour
                        mul = nt.nodes.new("ShaderNodeMix")
                        mul.data_type, mul.blend_type = "RGBA", "MULTIPLY"
                        mul.inputs["Factor"].default_value = 1.0
                        nt.links.new(out, mul.inputs[6])
                        mul.inputs[7].default_value = (*look["hair_color"], 1.0)
                        out = mul.outputs[2]
                    nt.links.new(out, bsdf.inputs["Base Color"])
    for part, color in look.get("recolor", {}).items():
        ob = objs.get(f"{name}.{part}")
        if ob:
            ob.data.materials.clear()
            ob.data.materials.append(K.principled(f"{name}_{part}", color, rough=0.85))
    for nm, ob in objs.items():
        if ob.type == "MESH" and any(h in nm for h in ("hair", "ponytail", "bob", "afro", "short", "long", "braid")):
            ob.visible_shadow = True
    for part in ("teeth_base", "tongue01"):
        if f"{name}.{part}" in objs:
            objs[f"{name}.{part}"].hide_render = True


def append_character(name, parent_collection):
    """Append CHAR_<name> from its .blend into parent_collection. Returns the collection."""
    path = character_path(name)
    if not os.path.exists(path):
        raise FileNotFoundError(f"{path} missing: run blender --background --python blender/characters.py -- {name}")
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.collections = [f"CHAR_{name}"]
    col = dst.collections[0]
    parent_collection.children.link(col)
    return col


def objects_of(col):
    return {o.name: o for o in col.all_objects}


C_objs = objects_of


def portrait_still(name):
    """Quick Cycles portrait to check the look."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 64
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_use_gpu = True       # denoise on the RTX, not the CPU
    scene.render.resolution_x, scene.render.resolution_y = 1080, 1920
    scene.render.resolution_percentage = 50
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Punchy"
    except TypeError:
        pass
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = (d.type == "OPTIX")   # GPU only, never the CPU
    scene.cycles.device = "GPU"
    world = bpy.data.worlds.new("W")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.08, 0.45, 0.45, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.6
    scene.world = world
    arm = next(o for o in scene.objects if o.type == "ARMATURE")
    hb = arm.data.bones["head"]
    head_c = arm.matrix_world @ ((hb.head_local + hb.tail_local) / 2)
    target = (0.0, 0.0, head_c.z - 0.05)
    cam_d = bpy.data.cameras.new("PCAM")
    cam_d.lens = 85
    cam = bpy.data.objects.new("PCAM", cam_d)
    scene.collection.objects.link(cam)
    cam.location = (0.35, -1.25, target[2] + 0.04)
    direction = (target[0] - cam.location[0], target[1] - cam.location[1], target[2] - cam.location[2])
    from mathutils import Vector
    cam.rotation_euler = Vector(direction).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    for nm, loc, power, col in (("KEY", (-1.2, -1.2, target[2] + 0.8), 120, (1, 0.92, 0.82)),
                                ("FILL", (1.4, -0.9, target[2]), 35, (0.8, 0.9, 1)),
                                ("RIM", (0.4, 1.3, target[2] + 0.6), 150, (1, 1, 1))):
        ld = bpy.data.lights.new(nm, "AREA")
        ld.energy, ld.size, ld.color = power, 1.0, col
        lo = bpy.data.objects.new(nm, ld)
        scene.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    out = os.path.join(ROOT, "output", "_characters", f"char_{name}.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    scene.render.filepath = out
    bpy.ops.render.render(write_still=True)
    print(f"[characters] still -> {out}")


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    names = list(CHARACTERS) if argv and argv[0] == "all" else argv[:1]
    if not names or any(n not in CHARACTERS for n in names):
        sys.exit(f"usage: ... -- <{'|'.join(CHARACTERS)}|all> [--still]")
    for nm in names:
        save_character(nm)
        if "--still" in argv:
            col = bpy.data.collections[f"CHAR_{nm}"]
            tune_character(C_objs(col), nm)
            portrait_still(nm)
