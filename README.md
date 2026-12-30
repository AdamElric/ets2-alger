# ets2-alger

Mod **Euro Truck Simulator 2** : une carte réaliste d'**Alger** à l'**échelle 1:1**, construite à partir de données
géographiques libres (OpenStreetMap via Overture Maps, relief Copernicus 30 m), puis finalisée
dans l'éditeur de cartes officiel du jeu.

![La Casbah générée](docs/img/rendu_casbah.jpg)

![Réseau routier de la wilaya](docs/img/apercu_wilaya.png)

## Où en est le projet

| Étape | État |
|---|---|
| Extraction des données d'Alger (routes, bâtiments, lieux, sol, eau, relief) | fait, script `01` et `02` |
| Réseau routier de toute la wilaya d'Alger (771 km², 2 323 km de routes, autoroute à tertiaire, 3 560 carrefours) | fait, scripts `03` et `15` |
| Bâtiments de la wilaya : 480 052 emprises typées, hauteurs Open Buildings pour 202 917 | fait, scripts `05` et `14` |
| Génération automatique d'une carte `.mbd` avec TruckLib : routes, carrefours et prefabs | fait, prefabs à valider avec le jeu ([carrefours](docs/carrefours.md)) |
| Bâtiments : 90 568 emprises typées, hauteurs estimées, maquette 3D par dalles | fait, scripts `05` et `07`, voir [docs/batiments.md](docs/batiments.md) |
| Photos de rue libres rattachées aux bâtiments : 2 133 photos, 244 rues | fait, scripts `06` et `08`, [catalogue](docs/catalogue_photos.md) |
| Façades procédurales de tous les bâtiments + 5 bâtiments repères | fait, scripts `09` et `10`, voir [docs/facades.md](docs/facades.md) |
| Textures procédurales, LOD1/LOD2, script d'export SCS | fait, scripts `11` et `13`, `tools/scs_export`, voir [docs/export-ets2.md](docs/export-ets2.md) |
| Nature de toute la wilaya : classes de sol, 900 000 arbres par espèce (385 000 gardés par défaut), 13 modèles d'arbres, côte et mer, générateur ETS2 | fait, scripts `16` à `19`, `tools/AlgerNatureGen`, voir [docs/nature.md](docs/nature.md) |
| Ouverture dans l'éditeur ETS2, carrefours (prefabs), décor, villes, dépôts | à faire, sous Windows |

Détails : [docs/feuille-de-route.md](docs/feuille-de-route.md).

## Démarrage rapide

Prérequis : Python 3.11+, et .NET 10 SDK pour le générateur.

```bash
pip install -r requirements.txt
python scripts/01_extract_overture.py          # ~1 min, ~250 Mo dans data/raw/
python scripts/02_dem_copernicus.py            # relief 30 m dans data/raw/dem/
python scripts/03_build_road_network.py        # réseau jeu dans data/processed/
python scripts/04_preview.py --dem data/raw/dem/alger_dem_glo30.tif \
       --roads data/processed/roads_game.gpkg --out docs/img/apercu_reseau.png

# Génère la carte (routes + prefabs de carrefour lus dans le jeu) dans user_map (Windows) :
dotnet run --project tools/AlgerMapGen -- data/processed/network_game.json \
       "%USERPROFILE%\Documents\Euro Truck Simulator 2\mod\user_map\map" alger \
       --game "C:\Program Files (x86)\Steam\steamapps\common\Euro Truck Simulator 2"
```

Puis lancer l'éditeur (`eurotrucks2.exe -force_mods -64bit` puis `edit alger` dans la console),
et faire **Map > Recompute map**.

Bâtiments :

```bash
python scripts/05_build_buildings.py    # emprises typées -> data/processed/buildings_game.*
python scripts/14_open_buildings_heights.py  # hauteurs réelles Google Open Buildings 2.5D (avant 09)
python scripts/06_street_photos.py      # photos libres -> data/processed/photos.geojson
python scripts/07_massing_models.py     # maquette 3D .glb -> data/processed/massing/
python scripts/08_photo_catalogue.py    # catalogue -> docs/catalogue_photos.md
python scripts/09_facades.py            # façades -> data/processed/facades/ (1,9 Go)
python scripts/10_landmarks.py          # repères -> data/processed/landmarks/
python scripts/15_junctions.py          # carrefours + tronçons -> data/processed/network_game.json (voir docs/carrefours.md)
python scripts/21_ouvrages.py           # ponts, trémies, limitations de vitesse sur network_game.json (après 15)
python scripts/23_sites.py              # villes du jeu, dépôts, stations-service (après 21)
python scripts/25_panneaux.py           # panneaux bilingues arabe / français (après 23)
python scripts/20_quartiers.py           # commune et profil de quartier de chaque bâtiment (config/quartiers.json), avant 09_facades.py
```

Nature (sol, arbres, côte, mer), voir [docs/nature.md](docs/nature.md) :

```bash
python scripts/01_extract_overture.py --bbox 2.78 36.56 3.40 36.84 --only land landuse landcover water
python scripts/16_nature_sources.py     # WorldCover 10 m + Sentinel-2 2025 -> data/raw/nature/
python scripts/17_nature.py --preview docs/img   # classes, arbres, terrain, côte -> data/processed/nature/
python scripts/18_tree_models.py        # 13 modèles d'arbres .glb
python scripts/19_sea_models.py         # dalles de mer .glb
dotnet run --project tools/AlgerNatureGen -- <dossier map>/alger.mbd data/processed/nature config/nature.json
```

Sur le PC Windows, tout le reste (catalogue du jeu, habillage, définitions, carte, conversion,
paquet `alger.scs`) : `tools\construire_mod.ps1`, voir [docs/mod-jouable.md](docs/mod-jouable.md).
Voir aussi [docs/pipeline.md](docs/pipeline.md).

## Organisation du dépôt

```
config/            paramètres (zone, échelle, classes de routes, looks)
scripts/           pipeline Python (extraction, relief, réseau, aperçu)
tools/AlgerMapGen/ générateur C# de carte .mbd (bibliothèque TruckLib)
data/processed/    réseau prêt pour le jeu (versionné, léger)
data/raw/          données brutes (non versionnées : se régénèrent avec les scripts)
docs/              sources et licences, pipeline, feuille de route, images
```

## Licences et crédits

- Données routières, bâtiments : © les contributeurs d'OpenStreetMap, licence
  [ODbL](https://opendatacommons.org/licenses/odbl/), via [Overture Maps](https://overturemaps.org).
  Les fichiers de `data/processed/` sont des bases dérivées : elles restent sous ODbL.
- Occupation du sol : © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data
  (2021) processed by ESA WorldCover consortium, licence CC BY 4.0.
- Végétation : contient des données Copernicus Sentinel-2 modifiées (2025).
- Relief : Copernicus DEM GLO-30, © DLR e.V. 2010-2014 et © Airbus Defence and Space GmbH
  2014-2018, fourni dans le cadre de COPERNICUS par l'Union européenne et l'ESA.
- [TruckLib](https://github.com/sk-zk/TruckLib) (GPL v2) pour l'écriture du format de carte.

Google Earth, Google Maps et Street View ne sont **pas** des sources de données du projet
(leurs conditions interdisent l'extraction) : uniquement une référence visuelle. Voir
[docs/sources-et-licences.md](docs/sources-et-licences.md).
