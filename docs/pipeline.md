# Pipeline : des données libres à la carte ETS2

```
Overture Maps (OSM) ──► 01_extract_overture.py ──► data/raw/overture_*.gpkg
Copernicus DEM      ──► 02_dem_copernicus.py   ──► data/raw/dem/alger_dem_glo30.tif
                                   │
                                   ▼
               03_build_road_network.py (config/road_network.json)
                                   │
            data/processed/roads_game.json (+ .gpkg, junctions.gpkg)
                                   │
                                   ▼
              tools/AlgerMapGen (C#, TruckLib) ──► user_map/map/alger.mbd + secteurs
                                   │
                                   ▼
        Éditeur ETS2 : Recompute, carrefours, décor, villes, dépôts ──► mod .scs
```

## 1. Extraction (`scripts/01_extract_overture.py`)

Lit les GeoParquet d'Overture sur S3 en anonyme (pyarrow), filtre la bbox de la wilaya,
écrit un GeoPackage par thème, ouvrable dans QGIS. `--only roads rail` pour un sous-ensemble,
`--release` pour une autre version d'Overture.

## 2. Relief (`scripts/02_dem_copernicus.py`)

Télécharge les dalles Copernicus N36E002 et N36E003, les assemble et découpe. C'est un modèle
de surface : en centre-ville il voit une partie des immeubles, d'où le lissage de l'étape 3.

## 3. Réseau routier (`scripts/03_build_road_network.py`)

- garde les classes listées dans `config/road_network.json` (par défaut autoroute à tertiaire)
  dans `zone_bbox` (pilote : Bab El Oued, centre, port, El Biar, Hydra, Kouba, Hussein Dey,
  jusqu'à la rocade sud) ;
- fusionne les tronçons de même classe et même nom en chaînes ;
- projette en UTM 31N, simplifie (1,5 m), redécoupe en tronçons de 5 m minimum et 40 à 80 m
  maximum selon la classe (l'éditeur rend mal les tronçons de moins de 5 m) ;
- donne une altitude à chaque point depuis le relief lissé (gaussien 40 m, puis moyenne glissante
  le long de la route) ;
- convertit en repère jeu : X = est, Y = altitude relative, Z = sud, origine place des Martyrs.

Résultat du pilote : 1 431 routes, 473 km réels, 15 272 tronçons ETS2.

**Depuis le 30/12/2026, la zone est toute la wilaya d'Alger** : polygone officiel
`config/wilaya_alger.geojson` (Overture divisions, région DZ-16, 771 km², de Zéralda et
Sidi Abdellah à l'ouest jusqu'à Réghaïa à l'est, au sud jusqu'à Douéra, Birtouta et
Sidi Moussa), utilisé par les scripts 03, 05 et 15 via `zone_polygon`. Résultat : 5 170 routes,
2 403 km, 68 335 tronçons ETS2 (script 03) ; 6 941 tronçons entre carrefours, 3 560 carrefours
(script 15) ; 480 052 bâtiments (script 05), dont 202 917 avec hauteur Open Buildings et
15 344 avec étages OSM (script 14). L'ancienne zone pilote reste dans `zone_pilote_bbox`.
Façades (script 09) sur toute la wilaya : 480 047 bâtiments, 345 millions de triangles, 10 771
dalles de 250 m, 24 Go (non versionnés) ; LOD1 11,7 millions et LOD2 5,8 millions de triangles
(script 13). Calcul : environ 35 min sur 4 cœurs.

### Échelle

ETS2 d'origine est à 1:19 hors des villes et 1:3 dans les villes (valeurs `NormalScale` et
`CityScale` du format de carte). Choix d'Adam (30/12/2026) : **1:1** (`"scale": 1.0`), chaque rue à sa vraie place. Passer à une échelle réduite revient à changer `scale`
(ex. `0.333` pour 1:3) ; le générateur règle alors l'écoulement du temps en conséquence.

## 4. Génération de la carte (`tools/AlgerMapGen`)

```bash
dotnet run --project tools/AlgerMapGen -- data/processed/roads_game.json <dossier map> alger
```

Crée un objet route ETS2 par tronçon, chaînés entre eux. Testé : 15 272 tronçons écrits,
11 Mo de secteurs. Limites connues de TruckLib 0.5.4 :

- format de carte 907 (jeu 1.59 à 1.62) : vérifier la version du jeu installée ;
- pas de boîtes englobantes : faire **Map > Recompute map** à l'ouverture ;
- `road_look` vaut `ger1` (route de l'exemple TruckLib) partout : à remplacer par les looks
  voulus par classe dans la config, une fois choisis dans l'éditeur ;
- les carrefours ne sont pas créés : les routes s'arrêtent ou se croisent sans prefab.
  `junctions.gpkg` liste les extrémités pour les placer.

## 4 bis. Nature (`scripts/16` à `19`, `tools/AlgerNatureGen`)

Classes de sol, arbres par espèce, carreaux de terrain, côte et mer, puis ajout à la carte
écrite par AlgerMapGen (sans toucher aux routes, sauf leur terrain latéral resté à 0) :

```bash
dotnet run --project tools/AlgerNatureGen -- <dossier map>/alger.mbd data/processed/nature config/nature.json
```

À lancer **après** AlgerMapGen, à chaque régénération des routes. Détails : [nature.md](nature.md).

## 5. Éditeur ETS2 (Windows)

1. Lancer `eurotrucks2.exe -force_mods -64bit`, console (`~`), `edit alger`.
2. Map > Recompute map.
3. Remplacer les croisements par des prefabs (carrefours, ronds-points, échangeurs autoroutiers).
4. Terrain, végétation, bâtiments (modèles du jeu, puis modèles propres pour les monuments).
5. Ville, dépôts (port d'Alger, zone industrielle de Oued Smar / Rouïba), stations, péages.
6. Export en `.scs` dans `Documents/Euro Truck Simulator 2/mod/`.

Guides : [SCS Modding Wiki](https://modding.scssoft.com/wiki/Tutorials),
[The ETS2/ATS Mapping Guide](https://scsmoddingguide.github.io/mappingguide).
