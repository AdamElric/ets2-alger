"""Recense les photos de rue d'Alger sous licence libre et les rattache aux rues et bâtiments.

Sources :
  - Wikimedia Commons (API geosearch + imageinfo) : CC BY, CC BY-SA, domaine public...
  - Panoramax (API STAC /api/search) : photos de rue géolocalisées, CC BY-SA 4.0 en général.

Les photos servent de RÉFÉRENCE pour reconstruire les façades et les volumes à la main ou
semi-automatiquement ; chaque photo garde son auteur, sa licence et son lien pour les crédits.

Usage :
    python scripts/06_street_photos.py --config config/road_network.json \
        --buildings data/processed/buildings_game.gpkg --out data/processed
Sorties :
    <out>/photos.geojson        une entrée par photo (source, licence, auteur, liens, cap)
    <out>/photos_par_rue.csv    nombre de photos et bâtiments par rue
"""
import argparse
import json
import math
import time
import pathlib
import re
import urllib.error
import urllib.parse
import urllib.request

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

UA = "MapResearchBot/0.1 (https://www.mediawiki.org/wiki/API:Etiquette; open-data research)"
COMMONS = "https://commons.wikimedia.org/w/api.php"
PANORAMAX = "https://api.panoramax.xyz/api/search"
UTM = "EPSG:32631"


CACHE = None  # dossier de cache des réponses (reprise après coupure)


def get_json(url, params=None, pause=2.0):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    key = None
    if CACHE:
        import hashlib
        key = CACHE / (hashlib.sha1(url.encode()).hexdigest() + ".json")
        if key.exists():
            return json.loads(key.read_text(encoding="utf-8"))
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            time.sleep(pause)
            if "error" in data:  # maxlag ou autre refus : on attend et on réessaie
                print(f"  erreur API {data['error'].get('code')}, nouvel essai dans 30 s")
                time.sleep(30)
                continue
            if key:
                key.write_text(json.dumps(data), encoding="utf-8")
            return data
        except urllib.error.HTTPError as e:
            wait = int(e.headers.get("Retry-After") or 0) or 20 * (attempt + 1)
            print(f"  HTTP {e.code}, nouvel essai dans {wait} s")
            time.sleep(wait)
        except Exception as e:  # coupure réseau
            print(f"  nouvel essai dans 10 s ({e})")
            time.sleep(10)
    print(f"  abandon (relancer le script plus tard reprend ici) : {url[:120]}")
    return None


def commons_photos(bbox, tile=0.02):
    """Fichiers géolocalisés par dalles (gsbbox), puis métadonnées par lots de 50."""
    xmin, ymin, xmax, ymax = bbox
    titles = {}
    for x in np.arange(xmin, xmax - 1e-6, tile):
        for y in np.arange(ymin, ymax - 1e-6, tile):
            d = get_json(COMMONS, {"action": "query", "list": "geosearch",
                                   "gsbbox": f"{min(y + tile, ymax):.4f}|{x:.4f}|{y:.4f}|{min(x + tile, xmax):.4f}",
                                   "gsnamespace": 6, "gslimit": 500, "format": "json",
                                   "maxlag": 5})
            if d is None:
                continue
            hits = d.get("query", {}).get("geosearch", [])
            if len(hits) == 500:
                print(f"  dalle {x:.2f},{y:.2f} pleine (500) : réduire --tile pour tout avoir")
            for g in hits:
                titles[g["title"]] = (g["lat"], g["lon"])
    print(f"Commons : {len(titles)} fichiers géolocalisés")
    out = []
    tl = list(titles)
    for i in range(0, len(tl), 50):
        d = get_json(COMMONS, {"action": "query", "titles": "|".join(tl[i:i + 50]),
                               "prop": "imageinfo", "iiprop": "url|extmetadata|mime",
                               "iiextmetadatafilter": "LicenseShortName|Artist|DateTimeOriginal",
                               "iiurlwidth": 640,
                               "format": "json", "maxlag": 5})
        if d is None:
            continue
        for p in d.get("query", {}).get("pages", {}).values():
            ii = (p.get("imageinfo") or [{}])[0]
            if not ii.get("mime", "").startswith("image/"):
                continue
            em = ii.get("extmetadata", {})
            val = lambda k: (em.get(k) or {}).get("value")
            lat, lon = titles[p["title"]]
            heading = None  # Commons ne fournit pas le cap de façon fiable
            out.append({"source": "wikimedia_commons", "title": p["title"],
                        "page": ii.get("descriptionurl"), "image": ii.get("url"),
                        "thumb": ii.get("thumburl"), "license": val("LicenseShortName"),
                        "author": strip_html(val("Artist")), "date": val("DateTimeOriginal"),
                        "heading": heading, "geometry": Point(lon, lat)})
    return out


def strip_html(s):
    if not s:
        return s
    import re
    return re.sub(r"<[^>]+>", "", s).strip()


def panoramax_photos(bbox, tile=0.02):
    xmin, ymin, xmax, ymax = bbox
    out, seen = [], set()
    for x in np.arange(xmin, xmax - 1e-6, tile):
        for y in np.arange(ymin, ymax - 1e-6, tile):
            url = PANORAMAX + "?" + urllib.parse.urlencode(
                {"bbox": f"{x:.4f},{y:.4f},{min(x + tile, xmax):.4f},{min(y + tile, ymax):.4f}",
                 "limit": 1000})
            while url:
                d = get_json(url, pause=0.5)
                if d is None:
                    break
                for f in d.get("features", []):
                    if f["id"] in seen:
                        continue
                    seen.add(f["id"])
                    props = f.get("properties", {})
                    lic = next((l.get("title") for l in f.get("links", []) if l.get("rel") == "license"), None)
                    m = re.search(r"\(([^)]+)\)", lic or "")
                    lic = m.group(1).replace("-", " ").replace("CC BY SA", "CC BY-SA") if m else lic
                    assets = f.get("assets", {})
                    lon, lat = f["geometry"]["coordinates"][:2]
                    out.append({"source": "panoramax", "title": f["id"],
                                "page": f"https://api.panoramax.xyz/#focus=pic&pic={f['id']}",
                                "image": (assets.get("hd") or {}).get("href"),
                                "thumb": (assets.get("sd") or assets.get("thumb") or {}).get("href"),
                                "license": lic, "author": (props.get("geovisio:producer")
                                                           or (f.get("providers") or [{}])[0].get("name")),
                                "date": props.get("datetime"),
                                "heading": props.get("view:azimuth"),
                                "geometry": Point(lon, lat)})
                url = next((l["href"] for l in d.get("links", []) if l.get("rel") == "next"), None)
    print(f"Panoramax : {len(out)} photos")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/road_network.json")
    ap.add_argument("--buildings", default="data/processed/buildings_game.gpkg")
    ap.add_argument("--out", default="data/processed")
    ap.add_argument("--cache", default="data/raw/photo_cache")
    args = ap.parse_args()
    global CACHE
    CACHE = pathlib.Path(args.cache)
    CACHE.mkdir(parents=True, exist_ok=True)
    cfg = json.load(open(args.config, encoding="utf-8"))
    bbox = cfg["zone_bbox"]

    photos = panoramax_photos(bbox) + commons_photos(bbox)
    gdf = gpd.GeoDataFrame(photos, crs="EPSG:4326").to_crs(UTM)

    b = gpd.read_file(args.buildings)[["id", "type", "street", "geometry"]]
    # bâtiment le plus proche de chaque photo (< 40 m) et sa rue
    near = gpd.sjoin_nearest(gdf, b, how="left", max_distance=40, distance_col="building_dist")
    near = near[~near.index.duplicated()]
    gdf["building_id"] = near["id"]
    gdf["building_type"] = near["type"]
    gdf["street"] = near["street"]
    gdf["building_dist"] = near["building_dist"].round(1)
    gdf.to_crs("EPSG:4326").to_file(f"{args.out}/photos.geojson", driver="GeoJSON")

    per_street = (gdf.dropna(subset=["street"]).groupby("street").size().rename("photos")
                  .to_frame().join(b.groupby("street").size().rename("batiments"), how="outer")
                  .fillna(0).astype(int).sort_values("photos", ascending=False))
    per_street.to_csv(f"{args.out}/photos_par_rue.csv", encoding="utf-8")
    print(gdf["source"].value_counts().to_string())
    print("licences :", gdf["license"].value_counts().head(8).to_dict())
    print(f"photos rattachées à un bâtiment : {gdf['building_id'].notna().sum()}")
    print(per_street.head(15).to_string())


if __name__ == "__main__":
    main()
