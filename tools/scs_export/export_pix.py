"""Exporte un .glb du générateur vers le format d'échange SCS (PIX : .pim/.pit/.pis/.pix...)
avec SCS Blender Tools, sans interface (Blender en module Python).

Les fichiers PIX sont ensuite convertis en modèle de jeu (.pmd/.pmg) par les « SCS Conversion
Tools » (Windows), voir docs/export-ets2.md.

Prérequis :
  pip install bpy==5.1.2       (Blender 5.1.2 ; les SCS Blender Tools ne marchent pas en 5.2+)
  git clone https://github.com/Michaleczeq/BlenderTools   (SCS Blender Tools 2.4.1, Blender 5.x)

Usage :
  python tools/scs_export/export_pix.py --addon <BlenderTools>/addon --glb ilot.glb \
      --project <dossier projet SCS> --model-dir model/alger/ilot_test --name ilot_test \
      --textures data/processed/textures [--lod-glb ilot_lod1.glb]
Résultat : <projet>/<model-dir>/<name>.pim/.pit/... + textures .tga et .tobj à côté.
"""
import argparse
import json
import os
import shutil
import sys

import bpy
import addon_utils  # disponible une fois bpy importé

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
ap = argparse.ArgumentParser()
ap.add_argument("--addon", required=True, help="dossier contenant io_scs_tools")
ap.add_argument("--glb", required=True)
ap.add_argument("--project", required=True, help="dossier racine du projet SCS (base du mod)")
ap.add_argument("--model-dir", default="model/alger/ilot_test")
ap.add_argument("--name", default="ilot_test")
ap.add_argument("--textures", required=True)
ap.add_argument("--recenter", action="store_true", default=True,
                help="ramène le modèle autour de l'origine (le placement se fait dans l'éditeur)")
a = ap.parse_args(argv)

# --- installation et activation du module complémentaire
addons_dir = bpy.utils.user_resource("SCRIPTS", path="addons", create=True)
dst = os.path.join(addons_dir, "io_scs_tools")
if not os.path.exists(dst):
    shutil.copytree(os.path.join(a.addon, "io_scs_tools"), dst)
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("io_scs_tools", default_set=True, persistent=True)
from io_scs_tools.utils import get_scs_globals  # noqa: E402
from io_scs_tools.utils import printout as _printout  # noqa: E402

# Sans interface : les rafraîchissements d'écran de l'add-on n'ont pas de fenêtre où se faire.
_printout.immediate_messenger.report_message_and_redraw = lambda *a, **k: None

# préréglages de shaders (chargés d'habitude par l'interface)
from io_scs_tools.internals.containers import config as _config  # noqa: E402
_config.update_shader_presets_path(os.path.join(dst, "shader_presets.txt"))

project = os.path.abspath(a.project)
out_dir = os.path.join(project, a.model_dir)
os.makedirs(out_dir, exist_ok=True)
get_scs_globals().scs_project_path = project

# --- import
bpy.ops.import_scene.gltf(filepath=a.glb)
meshes = [o for o in bpy.data.objects if o.type == "MESH"]

# recentrage : ETS2 place le modèle par son origine ; on garde le décalage pour l'éditeur
import mathutils  # noqa: E402
mn = mathutils.Vector((1e9, 1e9, 1e9))
for o in meshes:
    for v in o.data.vertices:
        w = o.matrix_world @ v.co
        mn = mathutils.Vector((min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)))
center = mathutils.Vector((0, 0, 0))
cnt = 0
for o in meshes:
    for v in o.data.vertices:
        center += o.matrix_world @ v.co
        cnt += 1
center /= max(cnt, 1)
offset = mathutils.Vector((center.x, center.y, mn.z + 3.0))  # sol ~ 3 m au-dessus du bas des murs
for o in meshes:
    o.location -= offset
bpy.context.view_layer.update()
for o in meshes:
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

# couleurs de sommet attendues par les shaders SCS : 0,5 = neutre (le jeu les double)
for o in meshes:
    for nm in ("Col", "Col_alpha"):
        if nm not in o.data.color_attributes:
            ca = o.data.color_attributes.new(name=nm, type="FLOAT_COLOR", domain="CORNER")
            for d in ca.data:
                d.color = (0.214, 0.214, 0.214, 1.0)  # linéaire ; = 0,5 en sRGB côté exporteur

# --- objet racine SCS
for o in meshes:
    o.select_set(True)
bpy.ops.object.scs_tools_create_scs_root(scs_root_object_string=a.name)
root = bpy.context.active_object
root.scs_props.scs_root_object_export_filepath = "//" + a.model_dir.replace(os.sep, "/")
get_scs_globals().export_scope = "scenes"
get_scs_globals().default_export_filepath = "//" + a.model_dir.replace(os.sep, "/")

# --- textures : PNG -> TGA dans le projet, matériaux SCS « dif »
idx = json.load(open(os.path.join(a.textures, "textures.json")))
tex_dir = os.path.join(out_dir, "tex")
os.makedirs(tex_dir, exist_ok=True)
for mat in list(bpy.data.materials):
    base = mat.name.split(".")[0]
    info = idx.get(base)
    preset = "dif"
    bpy.context.view_layer.objects.active = next(o for o in meshes if mat.name in [m.name for m in o.data.materials])
    from io_scs_tools.utils import material as _mat_utils
    from io_scs_tools.internals import looks as _looks
    preset_name, preset_section = _mat_utils.find_preset("eut2.dif", {})
    mat.scs_props["active_shader_preset_name"] = preset_name
    try:
        _mat_utils.set_shader_data_to_material(mat, preset_section)
    except Exception as e:  # nœuds de prévisualisation : sans effet sur l'export
        print("  (prévisualisation ignorée :", type(e).__name__, ")")
    mat.scs_props["mat_effect_name"] = "eut2.dif"
    if info:
        src = os.path.join(a.textures, info["file"])
        img = bpy.data.images.load(src)
        img.file_format = "TARGA"
        tga = os.path.join(tex_dir, base + ".tga")
        # img.save(filepath=...) garde le format source (PNG) : on fixe le chemin brut puis save()
        img.filepath_raw = tga
        img.save()
        tex_path = "//" + os.path.relpath(tga, project).replace(os.sep, "/")  # "//" : relatif au projet SCS
        try:
            mat.scs_props.shader_texture_base = tex_path
        except Exception:
            pass
        # sans interface, le rappel de mise à jour de l'add-on peut échouer (nœuds de vue 3D
        # absents) : on écrit alors la valeur directement, sans rappel
        if mat.scs_props.shader_texture_base != tex_path:
            mat.scs_props["shader_texture_base"] = tex_path
        # couche UV utilisée par la texture (celle importée du glTF)
        obj = next(o for o in meshes if mat.name in [m.name for m in o.data.materials])
        uv_name = obj.data.uv_layers[0].name if obj.data.uv_layers else "UVMap"
        if len(mat.scs_props.shader_texture_base_uv) == 0:
            it = mat.scs_props.shader_texture_base_uv.add()
            it["tex_coord"] = 0
        for it in mat.scs_props.shader_texture_base_uv:
            it["value"] = uv_name
        # .tobj texte (entrée des SCS Conversion Tools) : texture répétée
        with open(tga[:-4] + ".tobj", "w") as f:
            f.write(f"map\t2d\t{os.path.basename(tga)}\naddr\n\t\trepeat\n\t\trepeat\n")

for mat in bpy.data.materials:
    _looks.update_look_from_material(root, mat, True)

# --- export PIX
blend = os.path.join(project, a.name + ".blend")
bpy.ops.wm.save_as_mainfile(filepath=blend)
res = bpy.ops.scs_tools.export_pim(filepath=os.path.join(out_dir, a.name + ".pim"))
print("export :", res, "décalage à reporter dans l'éditeur :", tuple(round(c, 2) for c in offset))
print("fichiers :", sorted(os.listdir(out_dir)))
