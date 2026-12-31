"""Exporte les arbres et les dalles de mer (.glb des scripts 18 et 19) au format d'échange SCS
(PIX) avec SCS Blender Tools, sans interface, et écrit les définitions de modèles du mod.

Shaders :
  - écorces et stipes : eut2.dif ;
  - feuillage et palmes : eut2.dif.a (transparence binaire, « alpha test ») ;
  - mer : eut2.water, avec les textures de vagues et de reflet du jeu de base
    (/material/terrain/water/waves_lake, /material/environment/generic_reflection).

Prérequis : comme tools/scs_export/export_pix.py (bpy 5.1.2, SCS Blender Tools 2.4.1 de
Michaleczeq/BlenderTools).

Usage :
  python tools/scs_export/export_nature_pix.py --addon <BlenderTools>/addon \
      --project build/scs_nature [--trees data/processed/nature/arbres] [--sea data/processed/nature/mer]
Résultat :
  <projet>/model/alger/nature/<jeton>/<jeton>.pim/.pit/.pis/.pix (+ tex/*.tga, *.tobj)
  <projet>/def/world/model.alger_nature.sii   définitions model.<jeton>
"""
import argparse
import json
import os
import pathlib
import shutil
import sys

import bpy
import addon_utils  # disponible une fois bpy importé

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
ap = argparse.ArgumentParser()
ap.add_argument("--addon", required=True, help="dossier contenant io_scs_tools")
ap.add_argument("--project", required=True, help="dossier racine du projet SCS (base du mod)")
ap.add_argument("--trees", default="data/processed/nature/arbres")
ap.add_argument("--sea", default="data/processed/nature/mer")
ap.add_argument("--textures", default="data/processed/nature/textures")
ap.add_argument("--lod", type=int, default=0, help="niveau de détail des arbres à exporter")
ap.add_argument("--only", nargs="*", default=None, help="jetons à exporter (défaut : tous)")
ap.add_argument("--base-stubs", action="store_true",
                help="sans jeu de base extrait : crée dans ../base des .tobj vides pour les textures "
                     "d'eau du jeu (seul leur chemin compte, ils ne vont pas dans le mod)")
a = ap.parse_args(argv)

project = os.path.abspath(a.project)
if a.base_stubs:
    # L'exporteur cherche les textures du jeu dans les « bases alternatives » : dossier frère
    # base/ (disposition habituelle : jeu de base extrait à côté du dossier du mod).
    base = os.path.join(os.path.dirname(project), "base")
    for rel, kind in (("material/terrain/water/waves_lake", "2d"),
                      ("material/environment/generic_reflection", "cube")):
        tobj = os.path.join(base, rel + ".tobj")
        if not os.path.exists(tobj):
            os.makedirs(os.path.dirname(tobj), exist_ok=True)
            name = os.path.basename(rel)
            maps = " ".join([f"{name}.tga"] * (6 if kind == "cube" else 1))
            with open(tobj, "w") as f:
                f.write(f"map\t{kind}\t{maps}\n")
addons_dir = bpy.utils.user_resource("SCRIPTS", path="addons", create=True)
dst = os.path.join(addons_dir, "io_scs_tools")
if not os.path.exists(dst):
    shutil.copytree(os.path.join(a.addon, "io_scs_tools"), dst)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("io_scs_tools", default_set=True, persistent=True)
    from io_scs_tools.utils import printout as _printout
    _printout.immediate_messenger.report_message_and_redraw = lambda *x, **k: None
    from io_scs_tools.internals.containers import config as _config
    _config.update_shader_presets_path(os.path.join(dst, "shader_presets.txt"))
    from io_scs_tools.utils import get_scs_globals
    get_scs_globals().scs_project_path = project
    return get_scs_globals()


def set_material(mat, effect, meshes, tex_png=None, tex_dir=None):
    from io_scs_tools.utils import material as _mat_utils
    bpy.context.view_layer.objects.active = next(
        o for o in meshes if mat.name in [m.name for m in o.data.materials])
    preset_name, preset_section = _mat_utils.find_preset(effect, {})
    if preset_name is None:
        raise RuntimeError(f"préréglage introuvable : {effect}")
    mat.scs_props["active_shader_preset_name"] = preset_name
    try:
        _mat_utils.set_shader_data_to_material(mat, preset_section)
    except Exception as e:  # nœuds de prévisualisation : sans effet sur l'export
        print("  (prévisualisation ignorée :", type(e).__name__, ")")
    mat.scs_props["mat_effect_name"] = effect
    if effect.startswith("eut2.dif"):  # écorce et feuilles mates : sinon le soleil les blanchit
        mat.scs_props["shader_attribute_specular"] = (0.03, 0.03, 0.03)
    if tex_png:
        img = bpy.data.images.load(tex_png)
        img.file_format = "TARGA"
        tga = os.path.join(tex_dir, pathlib.Path(tex_png).stem + ".tga")
        # img.save(filepath=...) garde le format source (PNG) : on fixe le chemin brut puis save()
        img.filepath_raw = tga
        img.save()
        tex_path = "//" + os.path.relpath(tga, project).replace(os.sep, "/")
        try:
            mat.scs_props.shader_texture_base = tex_path
        except Exception:
            pass
        if mat.scs_props.shader_texture_base != tex_path:
            mat.scs_props["shader_texture_base"] = tex_path
        obj = bpy.context.view_layer.objects.active
        uv_name = obj.data.uv_layers[0].name if obj.data.uv_layers else "UVMap"
        if len(mat.scs_props.shader_texture_base_uv) == 0:
            it = mat.scs_props.shader_texture_base_uv.add()
            it["tex_coord"] = 0
        for it in mat.scs_props.shader_texture_base_uv:
            it["value"] = uv_name
        clamp = "clamp_to_edge" if effect.endswith(".a") else "repeat"
        with open(tga[:-4] + ".tobj", "w") as f:
            f.write(f"map\t2d\t{os.path.basename(tga)}\naddr\n\t\t{clamp}\n\t\trepeat\n")


def export(glb, token, kind):
    g = reset()
    bpy.ops.import_scene.gltf(filepath=str(glb))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    for o in meshes:
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for o in meshes:  # couleurs de sommet neutres attendues par les shaders SCS
        for nm in ("Col", "Col_alpha"):
            if nm not in o.data.color_attributes:
                ca = o.data.color_attributes.new(name=nm, type="FLOAT_COLOR", domain="CORNER")
                for d in ca.data:
                    d.color = (0.214, 0.214, 0.214, 1.0)
    model_dir = f"model/alger/nature/{token}"
    out_dir = os.path.join(project, model_dir)
    tex_dir = os.path.join(out_dir, "tex")
    os.makedirs(tex_dir, exist_ok=True)
    bpy.ops.object.scs_tools_create_scs_root(scs_root_object_string=token)
    root = bpy.context.active_object
    root.scs_props.scs_root_object_export_filepath = "//" + model_dir
    g.export_scope = "scenes"
    g.default_export_filepath = "//" + model_dir
    from io_scs_tools.internals import looks as _looks
    for mat in list(bpy.data.materials):
        base = mat.name.split(".")[0]
        if kind == "mer":
            set_material(mat, "eut2.water", meshes)
        else:
            alpha = base.startswith(("feuillage", "palme"))
            set_material(mat, "eut2.dif.a" if alpha else "eut2.dif", meshes,
                         os.path.join(a.textures, base + ".png"), tex_dir)
    for mat in bpy.data.materials:
        _looks.update_look_from_material(root, mat, True)
    res = bpy.ops.scs_tools.export_pim(filepath=os.path.join(out_dir, token + ".pim"))
    print(f"{token} : {res}", flush=True)
    return f"/{model_dir}/{token}.pmd"


jobs = []
idx = json.load(open(os.path.join(a.trees, "modeles.json")))
for name, info in idx.items():
    if info["lod"] == a.lod:
        jobs.append((pathlib.Path(a.trees) / f"{name}.glb", info["jeton"], "arbre"))
for glb in sorted(pathlib.Path(a.sea).glob("*.glb")):
    jobs.append((glb, glb.stem, "mer"))
if a.only:
    jobs = [j for j in jobs if j[1] in a.only]

defs = []
for glb, token, kind in jobs:
    assert len(token) <= 12, token
    pmd = export(glb, token, kind)
    defs.append((token, pmd, kind))

os.makedirs(os.path.join(project, "def/world"), exist_ok=True)
with open(os.path.join(project, "def/world/model.alger_nature.sii"), "w", encoding="utf-8") as f:
    f.write("SiiNunit\n{\n")
    for token, pmd, kind in defs:
        f.write(f"model_def : model.{token}\n{{\n\tmodel_desc: \"{pmd}\"\n}}\n\n")
    f.write("}\n")
print(f"{len(defs)} modèles exportés dans {project}")
