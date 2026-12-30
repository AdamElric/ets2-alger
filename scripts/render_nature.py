"""Rendu d'aperçu de la nature (Blender en module Python, Cycles CPU) : relief coloré par
classe de sol, mer, routes, volumes des bâtiments et arbres (modèles LOD1) autour d'un point.

    python scripts/render_nature.py --target 1300 4000 --radius 900 --out docs/img/rendu_nature_hamma.jpg \
        [--cam-az 200] [--cam-dist 900] [--cam-height 420]

--target x z : point visé en coordonnées jeu (x est, z sud).
Repère Blender : (x, -z, y) du jeu, Z vers le haut.
"""
import argparse
import gzip
import json
import math
import pathlib
import sys

import bpy
import numpy as np
import rasterio
from mathutils import Vector
from rasterio.warp import Resampling, reproject
from scipy.ndimage import gaussian_filter, map_coordinates

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
ap = argparse.ArgumentParser()
ap.add_argument("--target", nargs=2, type=float, required=True)
ap.add_argument("--radius", type=float, default=900)
ap.add_argument("--out", required=True)
ap.add_argument("--cam-az", type=float, default=200, help="direction caméra -> cible, degrés depuis le nord")
ap.add_argument("--cam-dist", type=float, default=900)
ap.add_argument("--cam-height", type=float, default=420)
ap.add_argument("--lens", type=float, default=32)
ap.add_argument("--samples", type=int, default=32)
ap.add_argument("--size", nargs=2, type=int, default=[1800, 1000])
ap.add_argument("--max-trees", type=int, default=60000)
ap.add_argument("--distance-max", default=None,
                help="comme AlgerNatureGen (défaut : generateur.distance_max_m de la config ; 'tout' = tous)")
a = ap.parse_args(argv)

ROOT = pathlib.Path(".")
cfg = json.load(open(ROOT / "config/nature.json", encoding="utf-8"))
nat = ROOT / "data/processed/nature"
roads = json.load(open(ROOT / "data/processed/roads_game.json", encoding="utf-8"))
meta = roads["meta"]
ox, oy = meta["origin_utm"]
oalt = meta["origin_altitude_m"]
tx, tz = a.target
R = a.radius

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene


def new_mat(name, rgb, rough=0.9):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    return m


def mesh_obj(name, verts, faces, mat=None, uv=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    if uv is not None:
        lay = me.uv_layers.new(name="UVMap")
        for loop in me.loops:
            lay.data[loop.index].uv = uv[loop.vertex_index]
    me.update()
    ob = bpy.data.objects.new(name, me)
    sc.collection.objects.link(ob)
    if mat:
        me.materials.append(mat)
    return ob


# --- relief (MNS lissé comme les routes) coloré par classe de sol
grid = json.load(open(nat / "sol_classes.json", encoding="utf-8"))
res = grid["resolution_m"]
x0, z0 = grid["coin_nord_ouest_jeu_xz"]
with rasterio.open(nat / "sol_classes.tif") as f:
    cls = f.read(1)
    tr, crs = f.transform, f.crs
dem = np.zeros(cls.shape, dtype="float32")
with rasterio.open(ROOT / "data/raw/dem/alger_dem_glo30.tif") as src:
    reproject(rasterio.band(src, 1), dem, dst_transform=tr, dst_crs=crs, resampling=Resampling.bilinear)
dem = gaussian_filter(dem, cfg["dem_smoothing_m"] / res)
c0, c1 = int((tx - R - x0) / res), int((tx + R - x0) / res)
r0, r1 = int((tz - R - z0) / res), int((tz + R - z0) / res)
sub = dem[r0:r1, c0:c1]
cs = cls[r0:r1, c0:c1]
h, w = sub.shape
xs = x0 + (np.arange(c0, c1) + 0.5) * res
zs = z0 + (np.arange(r0, r1) + 0.5) * res
XX, ZZ = np.meshgrid(xs, zs)
sea_y = cfg["sea_level_m"] - oalt
YY = np.where(cs == 0, sea_y - 3.0, sub - oalt)   # fond sous la mer
verts = np.c_[XX.ravel(), -ZZ.ravel(), YY.ravel()]
faces = []
for i in range(h - 1):
    for j in range(w - 1):
        k = i * w + j
        faces.append((k, k + w, k + w + 1, k + 1))
uv = np.c_[(np.arange(w)[None, :].repeat(h, 0).ravel() + 0.5) / w, 1 - (np.arange(h)[:, None].repeat(w, 1).ravel() + 0.5) / h]
img = bpy.data.images.new("classes", w, h)
cols = {v["code"]: v["couleur"] for v in cfg["classes"].values()}
rgba = np.zeros((h, w, 4), dtype="float32")
for code, hexc in cols.items():
    c = [int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x ** 2.2 for x in c]
    rgba[cs == code] = [*c, 1]
img.pixels = rgba[::-1].ravel()
tm = bpy.data.materials.new("sol")
tm.use_nodes = True
nt = tm.node_tree
texn = nt.nodes.new("ShaderNodeTexImage")
texn.image = img
texn.interpolation = "Closest"
nt.links.new(texn.outputs[0], nt.nodes["Principled BSDF"].inputs["Base Color"])
nt.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1.0
mesh_obj("relief", verts, faces, tm, uv)

# --- mer
cote = json.load(open(nat / "cote.json", encoding="utf-8"))
mm = new_mat("mer", (0.03, 0.12, 0.2), rough=0.08)
for d in cote["dalles_mer"]:
    cx, cy, cz = d["centre"]
    if abs(cx - tx) > R + 600 or abs(cz - tz) > R + 600:
        continue
    import trimesh
    from shapely.geometry import Polygon
    for p in d["polygones"]:
        poly = Polygon(p["ext"], p["trous"]).buffer(0)
        for g in getattr(poly, "geoms", [poly]):
            if g.is_empty:
                continue
            v2, f = trimesh.creation.triangulate_polygon(g, engine="earcut")
            vv = np.c_[v2[:, 0] + cx, -(v2[:, 1] + cz), np.full(len(v2), cy)]
            mesh_obj("mer", vv, f, mm)

# --- routes (bandes grises)
W = {"motorway": 14, "trunk": 12, "primary": 10, "secondary": 8, "tertiary": 7}
rm = new_mat("route", (0.08, 0.08, 0.085))
rv, rf = [], []
for r in roads["roads"]:
    p = np.array(r["points"], float)
    if np.all(np.hypot(p[:, 0] - tx, p[:, 2] - tz) > R + 200):
        continue
    hw = W.get(r["class"], 7) / 2
    for i in range(len(p) - 1):
        d = p[i + 1] - p[i]
        n = np.array([-d[2], 0, d[0]])
        n /= np.linalg.norm(n) + 1e-9
        base = len(rv)
        for q in (p[i] + n * hw, p[i] - n * hw, p[i + 1] - n * hw, p[i + 1] + n * hw):
            rv.append((q[0], -q[2], q[1] + 0.4))
        rf.append((base, base + 1, base + 2, base + 3))
mesh_obj("routes", rv, rf, rm)

# --- volumes des bâtiments
bm = new_mat("bati", (0.78, 0.74, 0.66))
bv, bf = [], []
for b in json.load(gzip.open(ROOT / "data/processed/buildings_game.json.gz"))["buildings"]:
    fp = np.array(b["footprint_xz"])
    if len(fp) < 3 or np.hypot(fp[:, 0].mean() - tx, fp[:, 1].mean() - tz) > R:
        continue
    y0, y1 = b["ground_y"] - 2, b["ground_y"] + b["height_m"]
    n = len(fp)
    base = len(bv)
    for x, z in fp:
        bv.append((x, -z, y0))
    for x, z in fp:
        bv.append((x, -z, y1))
    for i in range(n):
        j = (i + 1) % n
        bf.append((base + i, base + j, base + n + j, base + n + i))
    bf.append(tuple(base + n + i for i in range(n)))
mesh_obj("batiments", bv, bf, bm)

# --- arbres : modèles LOD1 instanciés
lib = {}
idx = json.load(open(nat / "arbres/modeles.json"))
for name, info in idx.items():
    if info["lod"] != 1:
        continue
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(nat / "arbres" / f"{name}.glb"))
    new = [o for o in bpy.data.objects if o not in before]
    coll = bpy.data.collections.new(info["jeton"])
    for o in new:
        for c in o.users_collection:
            c.objects.unlink(o)
        coll.objects.link(o)
    lib[info["jeton"]] = (coll, info["hauteur_nominale_m"])
trees = json.load(gzip.open(nat / "arbres.json.gz"))["arbres"]
dmax = a.distance_max if a.distance_max is not None else cfg.get("generateur", {}).get("distance_max_m")
dmax = None if dmax in (None, "tout") else float(dmax)
n = 0
for t in trees:
    if dmax is not None and t["s"] == "satellite" and t["c"] not in ("parc", "jardin_essai") and t["d"] > dmax:
        continue
    x, y, z = t["p"]
    if math.hypot(x - tx, z - tz) > R:
        continue
    tok = cfg["especes"][t["e"]]["modele"] + str(t["v"])
    coll, hn = lib[tok]
    inst = bpy.data.objects.new("a", None)
    inst.instance_type = "COLLECTION"
    inst.instance_collection = coll
    inst.location = (x, -z, y)
    s = t["h"] / hn
    inst.scale = (s, s, s)
    inst.rotation_euler = (0, 0, math.radians(t["r"]))
    sc.collection.objects.link(inst)
    n += 1
    if n >= a.max_trees:
        break
print(f"{n} arbres dans la vue")

# --- lumière, caméra
world = bpy.data.worlds.new("w")
sc.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
sky = world.node_tree.nodes.new("ShaderNodeTexSky")
world.node_tree.links.new(sky.outputs[0], bg.inputs[0])
bg.inputs[1].default_value = 0.25
sun = bpy.data.lights.new("sun", "SUN")
sun.energy = 3.2
so = bpy.data.objects.new("sun", sun)
sc.collection.objects.link(so)
so.rotation_euler = (math.radians(48), 0, math.radians(-30))
gy = float(map_coordinates(dem, [[(tz - z0) / res], [(tx - x0) / res]], order=1)[0]) - oalt
az = math.radians(a.cam_az)
cam_pos = Vector((tx - a.cam_dist * math.sin(az), -(tz) - a.cam_dist * math.cos(az), gy + a.cam_height))
cam = bpy.data.cameras.new("cam")
cam.lens = a.lens
cam.clip_end = 20000
co = bpy.data.objects.new("cam", cam)
sc.collection.objects.link(co)
co.location = cam_pos
co.rotation_euler = (Vector((tx, -tz, gy)) - cam_pos).to_track_quat("-Z", "Y").to_euler()
sc.camera = co
sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = a.samples
sc.render.resolution_x, sc.render.resolution_y = a.size
sc.render.image_settings.file_format = "JPEG"
sc.render.image_settings.quality = 88
sc.view_settings.view_transform = "AgX"
sc.view_settings.exposure = -0.4
sc.render.filepath = str(pathlib.Path(a.out).resolve())
bpy.ops.render.render(write_still=True)
print("rendu :", a.out)
