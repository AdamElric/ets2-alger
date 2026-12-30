"""Prépare les bâtiments de la zone pilote pour la reconstruction à l'échelle 1:1.

Les emprises OSM ne donnent que la POSITION et la FORME au sol : l'aspect (façades, étages,
toits) sera reconstruit d'après des photos de rue (voir scripts/06_street_photos.py).

Pour chaque bâtiment :
  - emprise en coordonnées jeu (même repère que roads_game.json) ;
  - hauteur : num_floors x 3,2 m si connu, sinon estimation par type ;
  - type (archétype) : casbah, centre_colonial, immeuble, grand_ensemble, villa, maison, industriel,
    equipement, petit_bati ;
  - rue la plus proche (nom), azimut de la façade sur rue : pour relier aux photos.

Usage :
    python scripts/05_build_buildings.py --buildings data/raw/overture_buildings.gpkg \
        --roads data/raw/overture_roads.gpkg --landuse data/raw/overture_landuse.gpkg \
        --dem data/raw/dem/alger_dem_glo30.tif --config config/road_network.json \
        --out data/processed
"""
import argparse
import json
import math

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject
from scipy.ndimage import gaussian_filter, map_coordinates
from shapely.geometry import Point, Polygon, box

UTM = "EPSG:32631"
FLOOR_H = 3.2

# Quartiers à caractère fort (polygones approximatifs en lon/lat, à affiner).
QUARTERS = {
    "casbah": Polygon([(3.0563, 36.7855), (3.0612, 36.7867), (3.0622, 36.7846),
                       (3.0606, 36.7808), (3.0563, 36.7800), (3.0540, 36.7826)]),
    # Alger-Centre et Sidi M'Hamed : immeubles de rapport XIXe-XXe (rue Didouche Mourad,
    # rue Larbi Ben M'hidi, boulevard Zighoud Youcef...)
    "centre_colonial": Polygon([(3.0590, 36.7805), (3.0640, 36.7840), (3.0640, 36.7790),
                                (3.0590, 36.7680), (3.0480, 36.7600), (3.0400, 36.7640),
                                (3.0440, 36.7720), (3.0520, 36.7780)]),
}
# Hauteur par défaut (étages) quand OSM ne dit rien.
DEFAULT_FLOORS = {"casbah": 3, "centre_colonial": 6, "immeuble": 5, "grand_ensemble": 10,
                  "villa": 2, "maison": 2, "industriel": 2, "equipement": 3, "petit_bati": 1}
INDUSTRIAL_CLASSES = {"industrial", "warehouse", "factory", "hangar", "storage_tank"}
EQUIPMENT_CLASSES = {"school", "hospital", "university", "mosque", "church", "public",
                     "government", "commercial", "retail", "office", "civic", "stadium"}


def classify(row, quarter):
    cls = (row.get("class") or row.get("subtype") or "") or ""
    a = row["area"]
    if cls in INDUSTRIAL_CLASSES or row.get("landuse") == "industrial":
        return "industriel"
    if cls in EQUIPMENT_CLASSES:
        return "equipement"
    if quarter:
        return quarter
    if a < 30:
        return "petit_bati"
    # barres et tours : grande emprise allongée
    mrr = row.geometry.minimum_rotated_rectangle
    xs, ys = mrr.exterior.coords.xy
    sides = sorted({round(math.dist((xs[i], ys[i]), (xs[i + 1], ys[i + 1])), 1) for i in range(4)})
    elong = sides[-1] / max(sides[0], 1)
    if a > 600 and (elong > 3 or a > 1500):
        return "grand_ensemble"
    if cls in {"house", "detached", "residential"} and a < 250:
        return "villa"
    return "maison" if a < 180 else "immeuble"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--buildings", default="data/raw/overture_buildings.gpkg")
    ap.add_argument("--roads", default="data/raw/overture_roads.gpkg")
    ap.add_argument("--landuse", default="data/raw/overture_landuse.gpkg")
    ap.add_argument("--dem", default="data/raw/dem/alger_dem_glo30.tif")
    ap.add_argument("--config", default="config/road_network.json")
    ap.add_argument("--out", default="data/processed")
    args = ap.parse_args()
    import importlib.util, pathlib
    _spec = importlib.util.spec_from_file_location("rn", pathlib.Path(__file__).parent / "03_build_road_network.py")
    rn = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(rn)
    cfg = rn.load_config(args.config)
    bb = tuple(cfg["zone_bbox"])
    zone = rn.zone_geom(cfg)

    b = gpd.read_file(args.buildings, bbox=bb)
    b = b[b.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
    b = b[b.representative_point().within(zone)]
    q = {k: gpd.GeoSeries([v], crs="EPSG:4326") for k, v in QUARTERS.items()}
    rp = b.representative_point()
    b["quarter"] = None
    for k, s in q.items():
        b.loc[rp.within(s[0]), "quarter"] = k

    lu = gpd.read_file(args.landuse, bbox=bb)[["class", "geometry"]].rename(columns={"class": "landuse"})
    b = b.to_crs(UTM)
    lu = lu.to_crs(UTM)
    b = gpd.sjoin(b, lu[lu.geometry.geom_type.isin(["Polygon", "MultiPolygon"])],
                  how="left", predicate="within").drop(columns="index_right")
    b = b[~b.index.duplicated()]
    b["area"] = b.area
    b = b[b["area"] >= 8]

    # rue la plus proche (rues carrossables nommées)
    roads = gpd.read_file(args.roads, bbox=bb)
    roads = roads[roads["class"].isin(["motorway", "trunk", "primary", "secondary", "tertiary",
                                       "residential", "unclassified", "living_street",
                                       "pedestrian"])].to_crs(UTM)
    named = roads[roads["name"].notna()][["name", "geometry"]].rename(columns={"name": "street"})
    cent = gpd.GeoDataFrame(geometry=b.representative_point(), crs=UTM, index=b.index)
    near = gpd.sjoin_nearest(cent, named, how="left", max_distance=60, distance_col="street_dist")
    near = near[~near.index.duplicated()]
    b["street"] = near["street"]
    b["street_dist"] = near["street_dist"].round(1)
    # azimut de la façade sur rue : direction centre -> point le plus proche de la rue
    seg = named.set_index(named.index)

    def facing(i):
        j = near.at[i, "index_right"] if "index_right" in near else None
        if j is None or (isinstance(j, float) and np.isnan(j)):
            return None
        c = cent.at[i, "geometry"]
        p = seg.at[j, "geometry"].interpolate(seg.at[j, "geometry"].project(c))
        return round((math.degrees(math.atan2(p.x - c.x, p.y - c.y)) + 360) % 360)

    b["facade_azimuth"] = [facing(i) for i in b.index]

    b["type"] = [classify(r, r["quarter"]) for _, r in b.iterrows()]
    floors = b["num_floors"].astype("float")
    est = b["type"].map(DEFAULT_FLOORS).astype(float)
    b["floors"] = floors.fillna(est).clip(1, 40).round().astype(int)
    b["floors_source"] = np.where(floors.notna(), "osm", "estimation")
    b["height_m"] = b["height"].astype(float).fillna(b["floors"] * FLOOR_H).round(1)

    # altitude au sol (relief lissé) et passage en coordonnées jeu
    origin = gpd.GeoSeries([Point(cfg["origin_lonlat"])], crs="EPSG:4326").to_crs(UTM)[0]
    res = 10.0
    xmin, ymin, xmax, ymax = b.total_bounds + np.array([-200, -200, 200, 200])
    w, h = int((xmax - xmin) / res) + 1, int((ymax - ymin) / res) + 1
    dem = np.zeros((h, w), "float32")
    with rasterio.open(args.dem) as src:
        reproject(rasterio.band(src, 1), dem, dst_transform=rasterio.transform.from_origin(xmin, ymax, res, res),
                  dst_crs=UTM, resampling=Resampling.bilinear)
    dem = gaussian_filter(dem, cfg["dem_smoothing_m"] / res)
    zf = lambda x, y: map_coordinates(dem, [(ymax - np.asarray(y)) / res, (np.asarray(x) - xmin) / res],
                                      order=1, mode="nearest")
    z0 = float(zf([origin.x], [origin.y])[0])
    s = cfg["scale"]

    out_b = []
    for i, r in b.iterrows():
        g = r.geometry if r.geometry.geom_type == "Polygon" else max(r.geometry.geoms, key=lambda p: p.area)
        g = g.simplify(0.3)
        c = g.representative_point()
        ring = [[round((x - origin.x) * s, 2), round(-(y - origin.y) * s, 2)] for x, y in g.exterior.coords[:-1]]
        out_b.append({"id": r["id"], "type": r["type"], "floors": int(r["floors"]),
                      "floors_source": r["floors_source"], "height_m": float(r["height_m"]),
                      "ground_y": round(float(zf([c.x], [c.y])[0]) - z0, 2),
                      "street": r["street"] if isinstance(r["street"], str) else None,
                      "facade_azimuth": r["facade_azimuth"], "footprint_xz": ring})
    meta = {"crs": UTM, "origin_lonlat": cfg["origin_lonlat"], "scale": s,
            "axes": "x=est, z=sud (mètres jeu) ; ground_y relatif à l'origine",
            "source": "emprises © OpenStreetMap contributors (ODbL) via Overture Maps"}
    with open(f"{args.out}/buildings_game.json", "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "buildings": out_b}, f, ensure_ascii=False)
    keep = ["id", "type", "floors", "floors_source", "height_m", "street", "street_dist",
            "facade_azimuth", "quarter", "area", "geometry"]
    b[keep].to_file(f"{args.out}/buildings_game.gpkg", driver="GPKG")

    print(f"{len(b)} bâtiments ; types :")
    print(b["type"].value_counts().to_string())
    print(f"étages connus OSM : {(b['floors_source'] == 'osm').sum()} ; "
          f"avec nom de rue : {b['street'].notna().sum()}")


if __name__ == "__main__":
    main()
