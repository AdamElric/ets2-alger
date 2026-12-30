"""Rendu d'aperçu (Blender en module Python, Cycles CPU) de dalles .glb + routes.

À lancer avec un Python qui a `bpy` (pip install bpy) :
    python scripts/render_preview.py --glb data/processed/facades/tile_-1_5.glb ... \
        --roads data/processed/roads_game.json --target -100 1400 --out docs/img/rendu.png \
        [--cam-dist 350] [--cam-height 180] [--cam-az 200] [--lens 35] [--samples 24]

Repère : le glTF (x, haut, sud) arrive dans Blender en (x, nord, haut).
--target x z : point visé en coordonnées jeu (x est, z sud).
"""
import argparse
import json
import math
import sys

import bpy
from mathutils import Vector

ROAD_W = {"motorway": 14, "trunk": 12, "primary": 10, "secondary": 8, "tertiary": 7}

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
ap = argparse.ArgumentParser()
ap.add_argument("--glb", nargs="+", required=True)
ap.add_argument("--roads", default=None)
ap.add_argument("--target", nargs=2, type=float, required=True)
ap.add_argument("--target-h", type=float, default=None, help="hauteur visée au-dessus du sol")
ap.add_argument("--out", required=True)
ap.add_argument("--cam-dist", type=float, default=350)
ap.add_argument("--cam-height", type=float, default=180)
ap.add_argument("--cam-az", type=float, default=200, help="direction caméra -> cible, degrés depuis le nord")
ap.add_argument("--lens", type=float, default=35)
ap.add_argument("--samples", type=int, default=24)
ap.add_argument("--size", nargs=2, type=int, default=[1600, 900])
ap.add_argument("--cam-xz", nargs=2, type=float, default=None, help="caméra à ce point (coord. jeu), à --cam-height au-dessus du sol local")
ap.add_argument("--target-y", type=float, default=None, help="altitude absolue visée (coord. jeu Y)")
ap.add_argument("--cam-y", type=float, default=None, help="altitude absolue de la caméra (coord. jeu Y)")
ap.add_argument("--no-ground", action="store_true", help="pas de sol plat (fournir un terrain .glb)")
ap.add_argument("--textures", default=None, help="dossier de scripts/11_textures.py (textures.json)")
a = ap.parse_args(argv)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
for p in a.glb:
    bpy.ops.import_scene.gltf(filepath=p)

if a.textures:
    import os
    idx = json.load(open(os.path.join(a.textures, "textures.json")))
    cache = {}
    for mat in bpy.data.materials:
        base = mat.name.split(".")[0]
        if base not in idx or not mat.use_nodes:
            continue
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        f = os.path.join(a.textures, idx[base]["file"])
        img = cache.get(f) or bpy.data.images.load(f)
        cache[f] = img
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if base == "fer_forge":
            nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        if base.startswith("vitre"):
            bsdf.inputs["Roughness"].default_value = 0.08
            bsdf.inputs["Metallic"].default_value = 0.3

tx, ty = a.target[0], -a.target[1]
# hauteur du sol au point visé : moyenne des sommets proches
zs = []
for o in bpy.data.objects:
    if o.type == "MESH":
        vs = o.data.vertices
        for i in range(0, len(vs), 25):
            v = vs[i]
            w = o.matrix_world @ v.co
            if abs(w.x - tx) < 500 and abs(w.y - ty) < 500:
                zs.append(w.z)
gz = min(zs) + 3.0 if zs else 0  # les murs descendent 3 m sous le sol
tz = gz + a.target_h if a.target_h is not None else gz
if a.target_y is not None: tz = a.target_y

# sol
if not a.no_ground:
  bpy.ops.mesh.primitive_plane_add(size=6000, location=(tx, ty, gz - 3.5))
  ground = bpy.context.object
  gm = bpy.data.materials.new("sol"); gm.use_nodes = True
  gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.20, 0.19, 0.17, 1)
  ground.data.materials.append(gm)

# routes en rubans
if a.roads:
    rm = bpy.data.materials.new("asphalte"); rm.use_nodes = True
    rm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.08, 0.08, 0.085, 1)
    data = json.load(open(a.roads, encoding="utf-8"))
    verts, faces = [], []
    for r in data["roads"]:
        pts = [(p[0], -p[2], p[1]) for p in r["points"]]
        if min(math.dist(p[:2], (tx, ty)) for p in pts) > 900:
            continue
        w = ROAD_W.get(r["class"], 7) / 2
        for p0, p1 in zip(pts[:-1], pts[1:]):
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            L = math.hypot(dx, dy) or 1
            nx, ny = -dy / L * w, dx / L * w
            i = len(verts)
            verts += [(p0[0] + nx, p0[1] + ny, p0[2] + 0.25), (p0[0] - nx, p0[1] - ny, p0[2] + 0.25),
                      (p1[0] - nx, p1[1] - ny, p1[2] + 0.25), (p1[0] + nx, p1[1] + ny, p1[2] + 0.25)]
            faces.append((i, i + 1, i + 2, i + 3))
    me = bpy.data.meshes.new("routes"); me.from_pydata(verts, [], faces)
    ob = bpy.data.objects.new("routes", me); sc.collection.objects.link(ob); me.materials.append(rm)
    # marquage au sol : axe en tirets (3 m / 7 m) et lignes de rive continues
    mm = bpy.data.materials.new("marquage"); mm.use_nodes = True
    mm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.85, 0.85, 0.82, 1)
    mv, mf = [], []
    def bande(p0, p1, off, larg):
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        L = math.hypot(dx, dy) or 1
        ux, uy = dx / L, dy / L; nx, ny = -uy, ux
        i = len(mv)
        for (p, o) in ((p0, off - larg / 2), (p0, off + larg / 2), (p1, off + larg / 2), (p1, off - larg / 2)):
            mv.append((p[0] + nx * o, p[1] + ny * o, p[2] + 0.28))
        mf.append((i, i + 1, i + 2, i + 3))
    for r in data["roads"]:
        if r["class"] in ("track", "path", "footway", "service", "pedestrian", "steps", "cycleway"):
            continue
        pts = [(p[0], -p[2], p[1]) for p in r["points"]]
        if min(math.dist(p[:2], (tx, ty)) for p in pts) > 600:
            continue
        w = ROAD_W.get(r["class"], 7) / 2
        s0 = 0.0
        for p0, p1 in zip(pts[:-1], pts[1:]):
            L = math.dist(p0, p1)
            if L < 0.01: continue
            for off in (w - 0.35, -(w - 0.35)):
                bande(p0, p1, off, 0.15)
            t = (-s0) % 10.0
            while t < L:
                t1 = min(t + 3.0, L)
                q0 = tuple(p0[k] + (p1[k] - p0[k]) * t / L for k in range(3))
                q1 = tuple(p0[k] + (p1[k] - p0[k]) * t1 / L for k in range(3))
                bande(q0, q1, 0.0, 0.15)
                t += 10.0
            s0 += L
    me2 = bpy.data.meshes.new("marquage"); me2.from_pydata(mv, [], mf)
    ob2 = bpy.data.objects.new("marquage", me2); sc.collection.objects.link(ob2); me2.materials.append(mm)

# lumière et ciel
bpy.ops.object.light_add(type="SUN", rotation=(math.radians(50), 0, math.radians(135)))
bpy.context.object.data.energy = 3.2
bpy.context.object.data.angle = math.radians(2)
world = bpy.data.worlds.new("ciel"); sc.world = world; world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.55, 0.72, 0.95, 1); bg.inputs["Strength"].default_value = 0.9

# caméra
az = math.radians(a.cam_az)
cam_pos = Vector((tx - math.sin(az) * a.cam_dist, ty - math.cos(az) * a.cam_dist, tz + a.cam_height))
if a.cam_xz:
    cx_, cy_ = a.cam_xz[0], -a.cam_xz[1]
    hit = sc.ray_cast(bpy.context.evaluated_depsgraph_get(), Vector((cx_, cy_, 2000)), Vector((0, 0, -1)))
    cam_pos = Vector((cx_, cy_, (hit[1].z if hit[0] else gz) + a.cam_height))
    if a.cam_y is not None: cam_pos.z = a.cam_y
bpy.ops.object.camera_add(location=cam_pos)
cam = bpy.context.object
cam.data.lens = a.lens
cam.data.clip_end = 10000
d = Vector((tx, ty, tz)) - cam_pos
cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
sc.camera = cam

sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = a.samples
sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y = a.size
sc.render.filepath = a.out
sc.view_settings.view_transform = "AgX"
bpy.ops.render.render(write_still=True)
print("rendu :", a.out)
