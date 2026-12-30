"""Planche des arbres (Blender en module Python, Cycles CPU) : toutes les variantes LOD0
de data/processed/nature/arbres alignées sur un sol, avec un camion de 4 m pour l'échelle.

    python scripts/render_trees.py --dir data/processed/nature/arbres --out docs/img/nature_arbres_modeles.jpg
"""
import argparse
import json
import math
import pathlib
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
ap = argparse.ArgumentParser()
ap.add_argument("--dir", default="data/processed/nature/arbres")
ap.add_argument("--out", default="docs/img/nature_arbres_modeles.jpg")
ap.add_argument("--lod", type=int, default=0)
ap.add_argument("--samples", type=int, default=48)
ap.add_argument("--size", nargs=2, type=int, default=[2000, 600])
a = ap.parse_args(argv)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
idx = json.load(open(pathlib.Path(a.dir) / "modeles.json"))
names = [n for n, v in idx.items() if v["lod"] == a.lod]
x = 0.0
for n in names:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(pathlib.Path(a.dir) / f"{n}.glb"))
    new = [o for o in bpy.data.objects if o not in before]
    h = idx[n]["hauteur_nominale_m"]
    w = max(6.0, h * 0.55)
    x += w / 2
    for o in new:
        if o.parent is None:
            o.location.x += x
    x += w / 2 + 1.0
for m in bpy.data.materials:  # transparence binaire visible au rendu
    if m.node_tree:
        for nd in m.node_tree.nodes:
            if nd.type == "BSDF_PRINCIPLED":
                nd.inputs["Roughness"].default_value = 0.85

# sol
bpy.ops.mesh.primitive_plane_add(size=1, location=(x / 2, 0, 0))
g = bpy.context.active_object
g.scale = (x + 60, 80, 1)
mat = bpy.data.materials.new("sol")
mat.use_nodes = True
bsdf = mat.node_tree.nodes["Principled BSDF"]
bsdf.inputs["Base Color"].default_value = (0.16, 0.12, 0.08, 1)
bsdf.inputs["Roughness"].default_value = 1.0
bsdf.inputs["Specular IOR Level"].default_value = 0.0
g.data.materials.append(mat)
# camion stylisé (boîte 12 x 4 x 2,5 m) pour l'échelle
bpy.ops.mesh.primitive_cube_add(size=1, location=(-8, 0, 2.0))
t = bpy.context.active_object
t.scale = (12, 2.5, 4)
tm = bpy.data.materials.new("camion")
tm.use_nodes = True
tm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.7, 0.1, 0.08, 1)
t.data.materials.append(tm)

# ciel et soleil
world = bpy.data.worlds.new("w")
sc.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
sky = world.node_tree.nodes.new("ShaderNodeTexSky")
world.node_tree.links.new(sky.outputs[0], bg.inputs[0])
bg.inputs[1].default_value = 0.25
sun = bpy.data.lights.new("sun", "SUN")
sun.energy = 3.0
so = bpy.data.objects.new("sun", sun)
sc.collection.objects.link(so)
so.rotation_euler = (math.radians(50), math.radians(10), math.radians(-35))

cam = bpy.data.cameras.new("cam")
cam.type = "ORTHO"
co = bpy.data.objects.new("cam", cam)
sc.collection.objects.link(co)
cx = (x - 15) / 2
cam.ortho_scale = x + 18
vis_h = cam.ortho_scale * a.size[1] / a.size[0]
co.location = (cx, -150, vis_h / 2 - 3 + 150 * math.tan(math.radians(4)))
direction = Vector((cx, 0, vis_h / 2 - 3)) - co.location
co.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
sc.camera = co
sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = a.samples
sc.render.resolution_x, sc.render.resolution_y = a.size
sc.render.image_settings.file_format = "JPEG"
sc.render.image_settings.quality = 88
sc.view_settings.view_transform = "AgX"
sc.view_settings.exposure = -0.6
sc.render.filepath = str(pathlib.Path(a.out).resolve())
bpy.ops.render.render(write_still=True)
print("rendu :", a.out)
