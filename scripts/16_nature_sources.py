"""Télécharge les données satellite libres pour la nature de la zone pilote :

- ESA WorldCover 2021 v200 (10 m, 11 classes : arbres, arbustes, herbe, cultures, bâti,
  sol nu, eau, zones humides...) ; licence CC BY 4.0, S3 public `esa-worldcover`.
- Sentinel-2 niveau 2A (Copernicus, 10 m) : deux composites médians sans nuages,
  printemps (avril) et été (juillet), bandes B02 B03 B04 B08 B11 ; S3 public `sentinel-cogs`
  (copie AWS Open Data des COG Element 84), sans compte. Le NDVI d'été sépare la végétation
  toujours verte (pins, eucalyptus, ficus, jardins arrosés) de l'herbe sèche ; celui de
  printemps montre les prairies et friches qui jaunissent l'été.

Tout est rééchantillonné sur une même grille UTM 31N à 10 m couvrant la zone pilote
(config/road_network.json, zone_bbox) plus une marge.

Usage :
    python scripts/16_nature_sources.py [--year 2025] [--margin-m 1500] [--out data/raw/nature]
Sorties : <out>/worldcover.tif, <out>/s2_printemps.tif, <out>/s2_ete.tif, <out>/grid.json
"""
import argparse
import json
import os
import pathlib

import boto3
import botocore
import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.warp import Resampling, reproject

UTM = "EPSG:32631"
RES = 10.0
WC_URL = ("/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
          "ESA_WorldCover_10m_2021_v200_{tile}_Map.tif")
S2_BUCKET = "sentinel-cogs"
S2_TILES = ["31/S/DA", "31/S/EA"]          # Alger chevauche les deux dalles MGRS
BANDS = ["B02", "B03", "B04", "B08", "B11"]
SEASONS = {"printemps": [4, 5], "ete": [7, 8]}
# Classes SCL rejetées : ombres de nuages, nuages moyens/hauts, cirrus, neige, pas de données
SCL_BAD = {0, 1, 3, 8, 9, 10, 11}

os.environ.setdefault("AWS_NO_SIGN_REQUEST", "YES")
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif")


def make_grid(bbox, margin):
    tr = Transformer.from_crs("EPSG:4326", UTM, always_xy=True)
    xs, ys = tr.transform([bbox[0], bbox[2], bbox[0], bbox[2]], [bbox[1], bbox[1], bbox[3], bbox[3]])
    xmin = np.floor((min(xs) - margin) / RES) * RES
    ymin = np.floor((min(ys) - margin) / RES) * RES
    xmax = np.ceil((max(xs) + margin) / RES) * RES
    ymax = np.ceil((max(ys) + margin) / RES) * RES
    w, h = int((xmax - xmin) / RES), int((ymax - ymin) / RES)
    return {"crs": UTM, "res": RES, "bounds": [xmin, ymin, xmax, ymax], "width": w, "height": h,
            "transform": list(rasterio.transform.from_origin(xmin, ymax, RES, RES))[:6]}


def warp(src_path, grid, resampling, band=1, dtype="float32", nodata=0):
    dst = np.zeros((grid["height"], grid["width"]), dtype=dtype)
    with rasterio.open(src_path) as src:
        reproject(rasterio.band(src, band), dst, dst_transform=rasterio.Affine(*grid["transform"]),
                  dst_crs=grid["crs"], resampling=resampling, src_nodata=src.nodata or nodata,
                  dst_nodata=nodata)
    return dst


def write(path, arrays, grid, dtype, names, nodata=None):
    meta = dict(driver="GTiff", width=grid["width"], height=grid["height"], count=len(arrays),
                dtype=dtype, crs=grid["crs"], transform=rasterio.Affine(*grid["transform"]),
                compress="deflate", predictor=2 if dtype != "uint8" else 1, nodata=nodata)
    with rasterio.open(path, "w", **meta) as f:
        for i, (a, n) in enumerate(zip(arrays, names), 1):
            f.write(a.astype(dtype), i)
            f.set_band_description(i, n)


def worldcover(grid, out):
    tiles = ["N36E000", "N36E003"]
    acc = np.zeros((grid["height"], grid["width"]), dtype="uint8")
    for t in tiles:
        a = warp(WC_URL.format(tile=t), grid, Resampling.nearest, dtype="uint8")
        acc = np.where(acc == 0, a, acc)
    write(out / "worldcover.tif", [acc], grid, "uint8", ["classe_worldcover"], nodata=0)
    vals, counts = np.unique(acc, return_counts=True)
    print("WorldCover :", dict(zip(vals.tolist(), counts.tolist())))


def list_scenes(s3, tile, year, months):
    scenes = []
    for m in months:
        r = s3.list_objects_v2(Bucket=S2_BUCKET, Prefix=f"sentinel-s2-l2a-cogs/{tile}/{year}/{m}/",
                               Delimiter="/")
        for p in r.get("CommonPrefixes", []):
            sid = p["Prefix"].rstrip("/").split("/")[-1]
            item = json.loads(s3.get_object(Bucket=S2_BUCKET, Key=p["Prefix"] + sid + ".json")["Body"].read())
            cc = item["properties"].get("eo:cloud_cover", 100)
            scenes.append((cc, p["Prefix"], sid, item["properties"]["datetime"][:10]))
    return sorted(scenes)


def sentinel2(grid, out, year, n_per_tile):
    s3 = boto3.client("s3", region_name="us-west-2",
                      config=botocore.config.Config(signature_version=botocore.UNSIGNED))
    used = {}
    for season, months in SEASONS.items():
        stacks = {b: [] for b in BANDS}
        used[season] = []
        for tile in S2_TILES:
            n_ok = 0
            for cc, prefix, sid, date in list_scenes(s3, tile, year, months):
                if n_ok >= n_per_tile or cc > 20:
                    break
                base = f"/vsis3/{S2_BUCKET}/{prefix}"
                scl = warp(base + "SCL.tif", grid, Resampling.nearest, dtype="uint8")
                ok = (scl > 0) & ~np.isin(scl, list(SCL_BAD))
                if ok.mean() < 0.05:    # orbite qui ne passe pas sur Alger
                    continue
                n_ok += 1
                for b in BANDS:
                    a = warp(base + f"{b}.tif", grid, Resampling.bilinear)
                    # L2A depuis la baseline 04.00 : réflectance = (DN - 1000) / 10000
                    a = (a - 1000.0) / 10000.0
                    a[~ok | (a <= -0.099)] = np.nan
                    stacks[b].append(a)
                used[season].append({"scene": sid, "date": date, "nuages_%": round(cc, 1),
                                     "pixels_utiles_%": round(100 * float(ok.mean()), 1)})
                print(f"  {season} {sid} nuages {cc:.1f} %, utile {100 * ok.mean():.0f} %", flush=True)
        comp = {b: np.nanmedian(np.stack(v), axis=0) for b, v in stacks.items()}
        ndvi = (comp["B08"] - comp["B04"]) / (comp["B08"] + comp["B04"] + 1e-6)
        arrays = [np.nan_to_num(comp[b], nan=0) for b in BANDS] + [np.nan_to_num(ndvi, nan=0)]
        write(out / f"s2_{season}.tif", arrays, grid, "float32", BANDS + ["NDVI"])
        print(f"Sentinel-2 {season} : NDVI médian {np.nanmedian(ndvi):.2f}")
    return used


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/road_network.json")
    ap.add_argument("--year", type=int, default=2025)
    ap.add_argument("--margin-m", type=float, default=1500)
    ap.add_argument("--scenes-per-tile", type=int, default=3)
    ap.add_argument("--out", default="data/raw/nature")
    args = ap.parse_args()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    bbox = json.load(open(args.config))["zone_bbox"]
    grid = make_grid(bbox, args.margin_m)
    print(f"Grille {grid['width']}x{grid['height']} px à {RES:.0f} m")
    worldcover(grid, out)
    grid["sentinel2"] = sentinel2(grid, out, args.year, args.scenes_per_tile)
    json.dump(grid, open(out / "grid.json", "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
