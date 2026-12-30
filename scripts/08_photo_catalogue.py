"""Catalogue Markdown des photos de rue, rue par rue, avec vignettes, auteur et licence.

Usage : python scripts/08_photo_catalogue.py --photos data/processed/photos.geojson \
          --out docs/catalogue_photos.md [--streets 40] [--per-street 6]
"""
import argparse
import html

import geopandas as gpd

ap = argparse.ArgumentParser()
ap.add_argument("--photos", default="data/processed/photos.geojson")
ap.add_argument("--out", default="docs/catalogue_photos.md")
ap.add_argument("--streets", type=int, default=40)
ap.add_argument("--per-street", type=int, default=6)
a = ap.parse_args()

p = gpd.read_file(a.photos)
p = p[p["thumb"].notna()]
lines = ["# Catalogue des photos de rue (zone pilote)", "",
         f"{len(p)} photos libres ({p['source'].value_counts().to_dict()}). "
         "Classées par rue, d'après le bâtiment le plus proche. Cliquer une vignette ouvre "
         "la page de la photo (auteur, licence complète). Généré par `scripts/08_photo_catalogue.py`.", "",
         "Licences : " + ", ".join(f"{k} ({v})" for k, v in p["license"].value_counts().items()), ""]
counts = p.dropna(subset=["street"]).groupby("street").size().sort_values(ascending=False)
for street, n in counts.head(a.streets).items():
    sub = p[p["street"] == street].head(a.per_street)
    types = p[p["street"] == street]["building_type"].value_counts().head(3).to_dict()
    lines += [f"## {street}", "", f"{n} photos ; bâtiments photographiés : {types}", ""]
    cells = []
    for _, r in sub.iterrows():
        cap = html.escape(f"{r['author'] or '?'}, {r['license'] or '?'}")[:80]
        cells.append(f'<a href="{r["page"]}"><img src="{r["thumb"]}" width="200" title="{cap}"></a>')
    lines += [" ".join(cells), ""]
nost = p["street"].isna().sum()
lines += ["## Sans rue rattachée", "", f"{nost} photos à plus de 40 m d'un bâtiment (vues larges, "
          "front de mer, port) : voir `data/processed/photos.geojson` dans QGIS.", ""]
open(a.out, "w", encoding="utf-8").write("\n".join(lines))
print(a.out, len(counts), "rues")
