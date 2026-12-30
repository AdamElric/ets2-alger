# Sources de données et licences

Règle du projet : on n'intègre au mod que des données dont la licence l'autorise, et on crédite
chaque source dans le mod (fichier `credits.txt` du mod final) et ici.

## Utilisées

| Source | Ce qu'on en tire | Licence | Accès |
|---|---|---|---|
| **OpenStreetMap** (via Overture Maps) | routes avec classe, nom, vitesses, revêtement, ponts/tunnels ; voies ferrées ; bâtiments ; occupation du sol ; eau | ODbL 1.0 : attribution + partage à l'identique des bases dérivées | GeoParquet public sur S3 (`overturemaps-us-west-2`), release `2026-12-16.0`, script `01` |
| **Overture Maps** (places, base) | points d'intérêt (28 000 à Alger), couverture du sol | CDLA Permissive 2.0 / ODbL selon le thème | idem |
| **Google Open Buildings 2.5D Temporal V1** (jeu de données Earth Engine) | hauteur des bâtiments en 2023, raster 0,5 m (résolution effective ~4 m) | CC-BY 4.0 ou ODbL au choix ; citer Sirko et al. 2023 (arXiv:2310.11622) | copie publique sur Google Cloud Storage `open-buildings-temporal-data` (cellule S2 `128fc`), sans compte, script `14` |
| **ESA WorldCover 2021 v200** | occupation du sol à 10 m (arbres, arbustes, herbe, cultures, bâti, sol nu, eau) pour la nature | CC BY 4.0 : « © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium » | S3 public `esa-worldcover`, script `15` |
| **Sentinel-2 L2A** (Copernicus) | NDVI d'été et de printemps 2025 à 10 m : arbres d'alignement, gazon ou herbe sèche, densité de végétation | libre et gratuite, mention « contient des données Copernicus Sentinel modifiées (2025) » | S3 public `sentinel-cogs` (AWS Open Data), script `15` |
| **Copernicus DEM GLO-30** | relief à 30 m (-5 à 488 m sur la wilaya) | gratuite, mention obligatoire | S3 public `copernicus-dem-30m`, script `02` |

Volumes extraits sur la wilaya d'Alger (bbox 2.80,36.60 – 3.35,36.82) :

| Thème | Objets |
|---|---|
| routes | 104 042 |
| voies ferrées | 481 |
| bâtiments | 544 533 (hauteur connue : 553, nombre d'étages : 15 938) |
| lieux (points d'intérêt) | 28 117 |
| occupation du sol | 12 336 |
| couverture du sol | 7 814 |
| eau | 681 |
| infrastructures (ponts, ports, etc.) | 17 111 |

## À ajouter

| Source | Intérêt | Licence | Note |
|---|---|---|---|
| OSM brut (Overpass ou Geofabrik) | balises fines absentes d'Overture : `lanes`, `turn:lanes`, feux, ronds-points, panneaux | ODbL | hôtes bloqués dans l'environnement de Claude ; marche depuis un PC normal |
| Mapillary / Panoramax | photos de rue pour les façades, la signalisation, le mobilier urbain | CC BY-SA 4.0 / ouverte | référence visuelle et textures avec attribution |
| Wikimedia Commons | photos des monuments (Maqam Echahid, Grande Poste, Notre-Dame d'Afrique, Jamaa el Djazaïr) | CC BY / CC BY-SA selon l'image | pour modéliser les points de repère |
| Esri World Imagery, Bing | imagerie haute résolution | **pas de redistribution** | référence visuelle uniquement, à vérifier au cas par cas |

## Exclues comme données

**Google Earth 3D, Google Maps, Street View** : les conditions de Google Maps Platform
interdisent d'extraire, copier ou réutiliser le contenu (tuiles 3D, imagerie, géométries) hors
de leurs services. On peut s'en servir comme **référence visuelle** en modélisant à la main, sans
rien copier ni décalquer automatiquement.

## Mods existants à connaître

Le mod communautaire *Africa Map* (Maroc, Algérie, Tunisie) existe déjà pour ETS2. Notre carte
sera d'abord autonome ; une compatibilité ou une collaboration pourra être étudiée plus tard.
