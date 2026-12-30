"""Extrait routes, voies ferrées, bâtiments, lieux, occupation du sol et eau d'Alger
depuis Overture Maps (GeoParquet public sur S3, sans compte ni clé).

Overture republie les routes et bâtiments d'OpenStreetMap (licence ODbL) en y ajoutant
d'autres sources ouvertes ; chaque objet garde la trace de sa source dans `sources`.

Usage :
    python scripts/01_extract_overture.py [--release 2026-12-16.0]
           [--bbox xmin ymin xmax ymax] [--only roads rail ...] [--out data/raw]

Sorties : <out>/overture_<theme>.gpkg (EPSG:4326)
"""
import argparse
import pathlib
import time

import geopandas as gpd
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as pafs
import shapely

# Wilaya d'Alger (approx.) : de Zéralda à l'ouest jusqu'à Aïn Taya / Rouïba à l'est.
DEFAULT_BBOX = (2.80, 36.60, 3.35, 36.82)

THEMES = {
    # nom : (chemin Overture, colonnes, filtre (subtype) ou None)
    "roads": ("theme=transportation/type=segment",
              ["id", "names", "subtype", "class", "subclass", "speed_limits", "road_surface",
               "road_flags", "access_restrictions", "width_rules", "level_rules",
               "connectors", "geometry"], "road"),
    "rail": ("theme=transportation/type=segment",
             ["id", "names", "subtype", "class", "rail_flags", "geometry"], "rail"),
    "connectors": ("theme=transportation/type=connector", ["id", "geometry"], None),
    "buildings": ("theme=buildings/type=building",
                  ["id", "names", "subtype", "class", "height", "num_floors", "roof_shape",
                   "facade_material", "roof_material", "geometry"], None),
    "places": ("theme=places/type=place",
               ["id", "names", "basic_category", "confidence", "geometry"], None),
    "landuse": ("theme=base/type=land_use", ["id", "names", "subtype", "class", "geometry"], None),
    "landcover": ("theme=base/type=land_cover", ["id", "subtype", "geometry"], None),
    # Terres émergées (trait de côte OSM), arbres isolés, falaises, plages, bois...
    "land": ("theme=base/type=land", ["id", "names", "subtype", "class", "geometry"], None),
    "water": ("theme=base/type=water", ["id", "names", "subtype", "class", "geometry"], None),
    "divisions": ("theme=divisions/type=division_area",
                  ["id", "names", "subtype", "class", "country", "region", "geometry"], None),
    "infrastructure": ("theme=base/type=infrastructure",
                       ["id", "names", "subtype", "class", "geometry"], None),
}


def flatten(df):
    """Rend les colonnes imbriquées lisibles dans un SIG (QGIS)."""
    if "names" in df:
        df["name"] = df["names"].map(lambda n: n.get("primary") if isinstance(n, dict) else None)
        df["name_common"] = df["names"].map(
            lambda n: dict(n["common"]) if isinstance(n, dict) and n.get("common") else None)
        df = df.drop(columns=["names"])
    if "categories" in df:
        df["category"] = df["categories"].map(lambda c: c.get("primary") if isinstance(c, dict) else None)
        df = df.drop(columns=["categories"])
    for col in df.columns:
        if col != "geometry" and df[col].map(lambda v: isinstance(v, (list, dict))).any():
            df[col] = df[col].map(lambda v: None if v is None else str(v))
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--release", default="2026-12-16.0")
    ap.add_argument("--bbox", nargs=4, type=float, default=DEFAULT_BBOX)
    ap.add_argument("--only", nargs="*", default=list(THEMES))
    ap.add_argument("--out", default="data/raw")
    args = ap.parse_args()

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    xmin, ymin, xmax, ymax = args.bbox
    s3 = pafs.S3FileSystem(anonymous=True, region="us-west-2")

    for name in args.only:
        path, cols, subtype = THEMES[name]
        t0 = time.time()
        dataset = ds.dataset(f"overturemaps-us-west-2/release/{args.release}/{path}/",
                             filesystem=s3, format="parquet")
        flt = ((pc.field("bbox", "xmin") <= xmax) & (pc.field("bbox", "xmax") >= xmin)
               & (pc.field("bbox", "ymin") <= ymax) & (pc.field("bbox", "ymax") >= ymin))
        if subtype:
            flt = flt & (pc.field("subtype") == subtype)
        table = dataset.to_table(columns=cols, filter=flt)
        df = table.to_pandas()
        df["geometry"] = shapely.from_wkb(df["geometry"])
        gdf = gpd.GeoDataFrame(flatten(df), geometry="geometry", crs="EPSG:4326")
        dst = out / f"overture_{name}.gpkg"
        gdf.to_file(dst, driver="GPKG")
        print(f"[{name}] {len(gdf)} objets -> {dst} ({time.time() - t0:.0f} s)", flush=True)


if __name__ == "__main__":
    main()
