"""Maillage de terrain (relief lissé, même calage que les bâtiments) pour les rendus d'aperçu.

Dans ETS2, le terrain est fait dans l'éditeur ; ce maillage sert seulement à poser les rendus
sur le vrai relief d'Alger.

Usage : python scripts/12_terrain_preview.py --dem data/raw/dem/alger_dem_glo30.tif \
          --roads data/processed/roads_game.json --center -100 1400 --half 900 --out terrain.glb
--center x z en coordonnées jeu.
"""
import argparse
import json

import numpy as np
import rasterio
import trimesh
from rasterio.warp import Resampling, reproject
from scipy.ndimage import gaussian_filter
from trimesh.visual.material import PBRMaterial

ap = argparse.ArgumentParser()
ap.add_argument("--dem", required=True)
ap.add_argument("--roads", required=True)
ap.add_argument("--center", nargs=2, type=float, required=True)
ap.add_argument("--half", type=float, default=900)
ap.add_argument("--res", type=float, default=10)
ap.add_argument("--sigma-m", type=float, default=40)
ap.add_argument("--out", required=True)
a = ap.parse_args()

meta = json.load(open(a.roads, encoding="utf-8"))["meta"]
ox, oy = meta["origin_utm"]
z0 = meta["origin_altitude_m"]
cx, cy = ox + a.center[0], oy - a.center[1]
pad = 400  # marge pour que le lissage soit identique à celui des scripts 03/05
n = int(2 * (a.half + pad) / a.res) + 1
xmin, ymax = cx - a.half - pad, cy + a.half + pad
dem = np.zeros((n, n), "float32")
with rasterio.open(a.dem) as src:
    reproject(rasterio.band(src, 1), dem, dst_transform=rasterio.transform.from_origin(xmin, ymax, a.res, a.res),
              dst_crs="EPSG:32631", resampling=Resampling.bilinear)
dem = gaussian_filter(dem, a.sigma_m / a.res)
k = int(pad / a.res)
dem = dem[k:n - k, k:n - k]
m = dem.shape[0]
xs = xmin + (k + np.arange(m)) * a.res
ys = ymax - (k + np.arange(m)) * a.res
X, Y = np.meshgrid(xs, ys)
V = np.stack([X - ox, dem - z0 - 0.05, -(Y - oy)], axis=-1).reshape(-1, 3)
F = []
for i in range(m - 1):
    for j in range(m - 1):
        p = i * m + j
        F += [[p, p + m, p + 1], [p + 1, p + m, p + m + 1]]
mesh = trimesh.Trimesh(V, np.array(F), process=False)
mesh.visual = trimesh.visual.TextureVisuals(material=PBRMaterial(name="sol", baseColorFactor=[120, 112, 98, 255],
                                                                  roughnessFactor=1.0, metallicFactor=0, doubleSided=True))
mesh.export(a.out)
print(a.out, m, "x", m)
