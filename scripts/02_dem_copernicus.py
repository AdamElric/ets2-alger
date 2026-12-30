"""Télécharge le modèle numérique de surface Copernicus GLO-30 (30 m) pour Alger,
assemble les dalles et découpe la zone du projet.

Licence : Copernicus DEM GLO-30, libre et gratuite (mention obligatoire
"© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under
COPERNICUS by the European Union and ESA; all rights reserved").

Attention : c'est un modèle de SURFACE (DSM) : en ville il inclut une partie des bâtiments
et des arbres. Il sert au relief général (collines d'El Biar, Bouzaréah, Hydra), pas au
profil fin des routes, qui sera lissé dans le pipeline.

Usage :
    python scripts/02_dem_copernicus.py [--bbox xmin ymin xmax ymax] [--out data/raw/dem]
Sortie : <out>/alger_dem_glo30.tif (EPSG:4326, mètres)
"""
import argparse
import math
import pathlib
import urllib.request

import rasterio
from rasterio.merge import merge

DEFAULT_BBOX = (2.80, 36.60, 3.35, 36.82)
BASE = "https://copernicus-dem-30m.s3.amazonaws.com"


def tile_name(lat, lon):
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"Copernicus_DSM_COG_10_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", nargs=4, type=float, default=DEFAULT_BBOX)
    ap.add_argument("--out", default="data/raw/dem")
    args = ap.parse_args()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    xmin, ymin, xmax, ymax = args.bbox

    paths = []
    for lat in range(math.floor(ymin), math.floor(ymax) + 1):
        for lon in range(math.floor(xmin), math.floor(xmax) + 1):
            n = tile_name(lat, lon)
            p = out / f"{n}.tif"
            if not p.exists():
                print("téléchargement", n)
                urllib.request.urlretrieve(f"{BASE}/{n}/{n}.tif", p)
            paths.append(p)

    srcs = [rasterio.open(p) for p in paths]
    mosaic, transform = merge(srcs, bounds=(xmin, ymin, xmax, ymax))
    meta = srcs[0].meta.copy()
    meta.update(height=mosaic.shape[1], width=mosaic.shape[2], transform=transform,
                driver="GTiff", compress="deflate")
    dst = out / "alger_dem_glo30.tif"
    with rasterio.open(dst, "w", **meta) as f:
        f.write(mosaic)
    band = mosaic[0]
    print(f"{dst} : {band.shape[1]}x{band.shape[0]} px, altitude {band.min():.0f} à {band.max():.0f} m")


if __name__ == "__main__":
    main()
