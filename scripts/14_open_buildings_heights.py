"""Hauteurs réelles des bâtiments depuis Google Open Buildings 2.5D Temporal (2023).

Source : jeu de données Earth Engine GOOGLE/Research/open-buildings-temporal/v1, aussi publié
en libre accès sur Google Cloud Storage (gs://open-buildings-temporal-data), licence CC-BY 4.0
ou ODbL au choix. Citation : Sirko et al., 2023, arXiv:2310.11622.
Rasters 0,5 m (résolution effective ~4 m), UTM 31N comme le reste du projet, bandes
building_height (m), building_presence (0-1), building_fractional_count.

Pour chaque emprise OSM : hauteur = médiane des pixels « bâti » (présence > 0,5) de
l'emprise rétrécie de 1 m (pour éviter les bords flous). Gardée si au moins 25 % de l'emprise
est vue comme bâtie, la hauteur >= 2,5 m et l'emprise >= 100 m² (hors petit bâti :
à 4 m de résolution effective les petites emprises prennent la hauteur des voisins). Les hauteurs ou étages renseignés dans OSM restent
prioritaires. Le nombre d'étages est recalculé (3,2 m par étage, rez-de-chaussée compris).

Usage : python scripts/14_open_buildings_heights.py --buildings data/processed \
            --cache build/open_buildings --year 2023
Écrit buildings_game.json(.gz) et .gpkg à jour, et open_buildings_stats.csv.
"""
import argparse
import gzip
import json
import os
import urllib.request

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from rasterio.windows import from_bounds

BUCKET = "https://storage.googleapis.com/open-buildings-temporal-data"
LIST = "https://storage.googleapis.com/storage/v1/b/open-buildings-temporal-data/o?maxResults=1000&prefix="
S2_CELLS = ["128fc", "128f4", "128e4"]  # cellules S2 de niveau 7 qui couvrent la wilaya d'Alger
FLOOR_H = 3.2
CHUNK = 4000
MIN_AREA = 100  # m² : en dessous, la résolution effective (~4 m) mélange avec les voisins  # pixels (2 km)


def tiles_for(bounds, year):
    items = []
    for cell in S2_CELLS:
        d = json.load(urllib.request.urlopen(f"{LIST}v1/geotiffs/{cell}_{year}_06_30/"))
        items += d.get("items", [])
    out = []
    for it in items:
        if not it["name"].endswith(".tif"):
            continue
        with rasterio.open(f"/vsicurl/{BUCKET}/{it['name']}") as s:
            b = s.bounds
            if s.crs.to_epsg() == 32631 and b.left < bounds[2] and b.right > bounds[0] \
                    and b.bottom < bounds[3] and b.top > bounds[1]:
                out.append(it["name"])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--buildings", default="data/processed")
    ap.add_argument("--cache", default="build/open_buildings")
    ap.add_argument("--year", default="2023")
    a = ap.parse_args()
    os.makedirs(a.cache, exist_ok=True)

    b = gpd.read_file(f"{a.buildings}/buildings_game.gpkg")
    b["idx"] = np.arange(1, len(b) + 1, dtype="int32")
    inner = b.geometry.buffer(-1.0)
    inner = inner.where(~inner.is_empty & (inner.area > 4), b.geometry)
    bounds = b.total_bounds

    stats = []
    tot = np.zeros(len(b) + 1, dtype="int64")  # pixels de chaque emprise (mémoire : on ne garde que les pixels bâtis)
    for name in tiles_for(bounds, a.year):
        local = os.path.join(a.cache, os.path.basename(name))
        if not os.path.exists(local):
            urllib.request.urlretrieve(f"{BUCKET}/{name}", local + ".part")
            os.replace(local + ".part", local)
        with rasterio.open(local) as src:
            tb = src.bounds
            x0, y0 = max(bounds[0], tb.left), max(bounds[1], tb.bottom)
            x1, y1 = min(bounds[2], tb.right), min(bounds[3], tb.top)
            if x0 >= x1 or y0 >= y1:
                continue
            step = CHUNK * src.res[0]
            for cx in np.arange(x0, x1, step):
                for cy in np.arange(y0, y1, step):
                    win = from_bounds(cx, cy, min(cx + step, x1), min(cy + step, y1), src.transform)
                    win = win.round_offsets().round_lengths()
                    if win.width < 1 or win.height < 1:
                        continue
                    tr = src.window_transform(win)
                    wb = rasterio.windows.bounds(win, src.transform)
                    sel = b.cx[wb[0]:wb[2], wb[1]:wb[3]]
                    if sel.empty:
                        continue
                    ids = rasterize(zip(inner.loc[sel.index], sel["idx"]), out_shape=(win.height, win.width),
                                    transform=tr, fill=0, dtype="int32")
                    m = ids > 0
                    if not m.any():
                        continue
                    h = src.read(2, window=win)[m]
                    p = src.read(3, window=win)[m]
                    ii = ids[m]
                    tot += np.bincount(ii, minlength=len(tot))
                    k = p > 0.5
                    stats.append(pd.DataFrame({"idx": ii[k], "h": h[k]}))
        print("tuile traitée :", os.path.basename(name))

    built = pd.concat(stats, ignore_index=True)
    del stats
    agg = built.groupby("idx").h.agg(ob_h="median", n_bati="size")
    totS = pd.Series(tot, name="n_px")
    agg = agg.join(totS[totS > 0], how="right").fillna({"n_bati": 0})
    agg["cover"] = agg.n_bati / agg.n_px
    b = b.merge(agg, left_on="idx", right_index=True, how="left")

    ok = (b.cover >= 0.25) & (b.ob_h >= 2.5) & (b.floors_source != "osm") & (b.area >= MIN_AREA) \
        & (b.type != "petit_bati")
    b.loc[ok, "height_m"] = b.loc[ok, "ob_h"].round(1)
    b.loc[ok, "floors"] = np.clip(np.round(b.loc[ok, "ob_h"] / FLOOR_H), 1, 40).astype(int)
    b.loc[ok, "floors_source"] = "open_buildings"
    print(b.floors_source.value_counts().to_string())
    print(b.groupby("type").agg(etages=("floors", "median"), h=("height_m", "median")).to_string())
    b[["id", "type", "floors_source", "ob_h", "cover", "height_m", "floors"]].to_csv(
        f"{a.buildings}/open_buildings_stats.csv", index=False, float_format="%.2f")

    keep = ["id", "type", "floors", "floors_source", "height_m", "street", "street_dist",
            "facade_azimuth", "quarter", "area", "geometry"]
    b[keep].to_file(f"{a.buildings}/buildings_game.gpkg", driver="GPKG")

    jpath = f"{a.buildings}/buildings_game.json"
    opener = (lambda m: open(jpath, m, encoding="utf-8")) if os.path.exists(jpath) else \
        (lambda m: gzip.open(jpath + ".gz", m + "t", encoding="utf-8"))
    with opener("r") as f:
        data = json.load(f)
    upd = b.set_index("id")[["floors", "floors_source", "height_m"]].to_dict("index")
    for r in data["buildings"]:
        u = upd.get(r["id"])
        if u:
            r.update(floors=int(u["floors"]), floors_source=u["floors_source"], height_m=float(u["height_m"]))
    data["meta"]["source_hauteurs"] = ("Google Open Buildings 2.5D Temporal V1, " + a.year +
                                       " (CC-BY 4.0), Sirko et al. 2023 ; sinon OSM ou estimation")
    with opener("w") as f:
        json.dump(data, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
