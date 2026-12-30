"""Prépare le réseau routier d'Alger pour ETS2 : projection en mètres, altitude, découpage
en segments compatibles avec l'éditeur, export JSON lu par le générateur TruckLib (C#).

Repère du jeu (comme l'exemple "Real-world data" de TruckLib) :
  X = est (m), Y = altitude (m), Z = sud (m), origine = ORIGIN (place des Martyrs).
  Projection UTM 31N (EPSG:32631), facteur d'échelle SCALE (1.0 = 1:1).

Usage :
    python scripts/03_build_road_network.py --roads data/raw/overture_roads.gpkg \
        --dem data/raw/dem/alger_dem_glo30.tif --config config/road_network.json \
        --out data/processed
Sorties :
    <out>/roads_game.json      réseau pour le générateur (coordonnées jeu)
    <out>/roads_game.gpkg      même réseau en UTM 31N pour QGIS
    <out>/junctions.gpkg       carrefours à équiper de prefabs dans l'éditeur
"""
import argparse
import json
import pathlib

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject
from scipy.ndimage import gaussian_filter, map_coordinates
from shapely.geometry import LineString, Point, box
from shapely.ops import linemerge

UTM = "EPSG:32631"


def load_config(path):
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["_dir"] = str(pathlib.Path(path).resolve().parent)
    return cfg


def zone_geom(cfg):
    """Zone de travail en lon/lat : polygone de la wilaya (zone_polygon, relatif au dossier
    config) s'il est donné, sinon le rectangle zone_bbox."""
    if cfg.get("zone_polygon"):
        z = gpd.read_file(pathlib.Path(cfg["_dir"]) / cfg["zone_polygon"]).to_crs("EPSG:4326")
        return z.union_all()
    return box(*cfg["zone_bbox"])


def dem_sampler(dem_path, bounds_utm, sigma_m):
    """Rééchantillonne le MNS en UTM à 10 m, le lisse, et renvoie une fonction z(x, y)."""
    res = 10.0
    xmin, ymin, xmax, ymax = bounds_utm
    w, h = int((xmax - xmin) / res) + 1, int((ymax - ymin) / res) + 1
    dst = np.zeros((h, w), dtype="float32")
    transform = rasterio.transform.from_origin(xmin, ymax, res, res)
    with rasterio.open(dem_path) as src:
        reproject(rasterio.band(src, 1), dst, dst_transform=transform, dst_crs=UTM,
                  resampling=Resampling.bilinear)
    dst = gaussian_filter(dst, sigma=sigma_m / res)

    def z(xs, ys):
        cols = (np.asarray(xs) - xmin) / res
        rows = (ymax - np.asarray(ys)) / res
        return map_coordinates(dst, [rows, cols], order=1, mode="nearest")

    return z


def resample(line, min_seg, max_seg, tolerance):
    """Simplifie puis redécoupe pour que chaque tronçon fasse entre min_seg et max_seg mètres."""
    line = line.simplify(tolerance, preserve_topology=False)
    pts = [np.array(line.coords[0])]
    for c in line.coords[1:]:
        c = np.array(c)
        d = np.linalg.norm(c - pts[-1])
        if d < min_seg:
            continue
        n = int(np.ceil(d / max_seg))
        start = pts[-1]
        for k in range(1, n + 1):
            pts.append(start + (c - start) * k / n)
    end = np.array(line.coords[-1])
    if np.linalg.norm(end - pts[-1]) > 1e-6:
        if len(pts) > 1 and np.linalg.norm(end - pts[-1]) < min_seg:
            pts[-1] = end  # garde l'extrémité exacte pour les raccords
        else:
            pts.append(end)
    return np.array(pts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--roads", default="data/raw/overture_roads.gpkg")
    ap.add_argument("--dem", default="data/raw/dem/alger_dem_glo30.tif")
    ap.add_argument("--config", default="config/road_network.json")
    ap.add_argument("--out", default="data/processed")
    args = ap.parse_args()
    cfg = load_config(args.config)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    zone = zone_geom(cfg)
    roads = gpd.read_file(args.roads, bbox=tuple(cfg["zone_bbox"]))
    roads = roads[roads["class"].isin(cfg["road_classes"].keys())]
    roads = roads.clip(zone).explode(index_parts=False)
    roads = roads[roads.geometry.geom_type == "LineString"].to_crs(UTM)
    print(f"{len(roads)} tronçons Overture retenus")

    # Fusion des tronçons consécutifs de même classe et même nom en chaînes plus longues.
    roads["name"] = roads["name"].fillna("")
    chains = []
    for (cls, name), grp in roads.groupby(["class", "name"]):
        merged = linemerge(list(grp.geometry))
        geoms = merged.geoms if hasattr(merged, "geoms") else [merged]
        for g in geoms:
            if g.length >= cfg["min_chain_length_m"]:
                chains.append({"class": cls, "name": name, "geometry": g})
    chains = gpd.GeoDataFrame(chains, crs=UTM)
    print(f"{len(chains)} chaînes après fusion")

    # Altitude lissée.
    origin = gpd.GeoSeries([Point(cfg["origin_lonlat"])], crs="EPSG:4326").to_crs(UTM)[0]
    z_of = dem_sampler(args.dem, chains.total_bounds + np.array([-500, -500, 500, 500]),
                       cfg["dem_smoothing_m"])
    scale = cfg["scale"]
    origin_z = float(z_of([origin.x], [origin.y])[0])

    features, game_roads = [], []
    for i, row in chains.iterrows():
        rc = cfg["road_classes"][row["class"]]
        pts = resample(row.geometry, cfg["min_segment_m"], rc["max_segment_m"],
                       cfg["simplify_tolerance_m"])
        if len(pts) < 2:
            continue
        zs = z_of(pts[:, 0], pts[:, 1])
        # pente lissée le long de la route (moyenne glissante sur 5 points)
        if len(zs) >= 5:
            zs = np.convolve(np.pad(zs, 2, mode="edge"), np.ones(5) / 5, mode="valid")
        game_pts = [[round((x - origin.x) * scale, 2), round(float(z) - origin_z, 2),
                     round(-(y - origin.y) * scale, 2)] for (x, y), z in zip(pts, zs)]
        game_roads.append({"id": int(i), "class": row["class"], "name": row["name"],
                           "road_look": rc["road_look"], "points": game_pts})
        features.append({"id": int(i), "class": row["class"], "name": row["name"],
                         "geometry": LineString(pts)})

    # Carrefours : extrémités partagées par >= 3 chaînes ou croisements entre chaînes.
    ends = {}
    for f in features:
        for p in (f["geometry"].coords[0], f["geometry"].coords[-1]):
            key = (round(p[0]), round(p[1]))
            ends.setdefault(key, set()).add(f["class"])
    junctions = [{"degree_classes": ",".join(sorted(v)), "geometry": Point(k)}
                 for k, v in ends.items()]

    meta = {"crs": UTM, "origin_lonlat": cfg["origin_lonlat"], "origin_utm": [origin.x, origin.y],
            "origin_altitude_m": origin_z, "scale": scale,
            "axes": "X=est, Y=altitude relative à l'origine, Z=sud (mètres jeu)",
            "source": "Overture Maps / © OpenStreetMap contributors (ODbL); Copernicus DEM GLO-30"}
    with open(out / "roads_game.json", "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "roads": game_roads}, f, ensure_ascii=False)
    gpd.GeoDataFrame(features, crs=UTM).to_file(out / "roads_game.gpkg", driver="GPKG")
    gpd.GeoDataFrame(junctions, crs=UTM).to_file(out / "junctions.gpkg", driver="GPKG")

    total_km = sum(f["geometry"].length for f in features) / 1000
    n_items = sum(len(r["points"]) - 1 for r in game_roads)
    print(f"{len(game_roads)} routes, {total_km:.1f} km réels, {n_items} tronçons de route ETS2, "
          f"{len(junctions)} extrémités/carrefours")


if __name__ == "__main__":
    main()
