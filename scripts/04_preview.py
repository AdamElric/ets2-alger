"""Image d'aperçu : relief ombré + réseau routier retenu pour le jeu, par classe.

Usage : python scripts/04_preview.py --dem data/raw/dem/alger_dem_glo30.tif \
          --roads data/processed/roads_game.gpkg --out docs/img/apercu_reseau.png
"""
import argparse

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from matplotlib.colors import LightSource
from rasterio.warp import Resampling, calculate_default_transform, reproject

COLORS = {"motorway": "#c0392b", "trunk": "#e67e22", "primary": "#f1c40f",
          "secondary": "#2e86c1", "tertiary": "#7f8c8d"}
WIDTHS = {"motorway": 2.2, "trunk": 1.8, "primary": 1.4, "secondary": 1.0, "tertiary": 0.6}

ap = argparse.ArgumentParser()
ap.add_argument("--dem", required=True)
ap.add_argument("--roads", required=True)
ap.add_argument("--out", required=True)
a = ap.parse_args()

roads = gpd.read_file(a.roads)
xmin, ymin, xmax, ymax = roads.total_bounds
with rasterio.open(a.dem) as src:
    tr, w, h = calculate_default_transform(src.crs, roads.crs, src.width, src.height, *src.bounds,
                                           resolution=15)
    dem = np.zeros((h, w), "float32")
    reproject(rasterio.band(src, 1), dem, dst_transform=tr, dst_crs=roads.crs,
              resampling=Resampling.bilinear)
ext = (tr.c, tr.c + tr.a * w, tr.f + tr.e * h, tr.f)
sea = dem <= 0.5
shade = LightSource(azdeg=315, altdeg=40).hillshade(dem, vert_exag=3, dx=15, dy=15)
rgb = np.dstack([0.55 + 0.4 * shade] * 3)
rgb[sea] = [0.73, 0.84, 0.93]

fig, ax = plt.subplots(figsize=(14, 8.5), dpi=150)
ax.imshow(rgb, extent=ext)
for cls in ["tertiary", "secondary", "primary", "trunk", "motorway"]:
    sub = roads[roads["class"] == cls]
    if len(sub):
        sub.plot(ax=ax, color=COLORS[cls], linewidth=WIDTHS[cls], label=f"{cls} ({len(sub)})")
pad = 400
ax.set_xlim(xmin - pad, xmax + pad); ax.set_ylim(ymin - pad, ymax + pad)
ax.set_xticks([]); ax.set_yticks([]); ax.set_xlabel(""); ax.set_ylabel("")
ax.legend(loc="lower right", fontsize=9, frameon=True, title="Classe (nb de routes)")
ax.set_title("Alger : réseau routier pilote pour ETS2 (UTM 31N)", fontsize=13)
ax.text(0.005, 0.005, "© OpenStreetMap contributors (ODbL) via Overture Maps ; relief Copernicus DEM GLO-30",
        transform=ax.transAxes, fontsize=7, color="#333")
fig.tight_layout()
fig.savefig(a.out)
print(a.out)
