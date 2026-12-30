# Bâtiments : de l'emprise OSM au modèle en jeu

Choix d'Adam (30/12/2026) : **échelle 1:1**. Les emprises OSM servent seulement à placer les
bâtiments (position, forme au sol). Leur aspect est reconstruit d'après des **photos de rue**
sous licence libre.

## Chaîne de travail

```
emprises OSM ──► 05_build_buildings.py ──► buildings_game.json / .gpkg
                    (type, étages, rue, façade)        │
photos libres ──► 06_street_photos.py ──► photos.geojson, photos_par_rue.csv
                    (Commons, Panoramax)               │
                                                       ▼
                       07_massing_models.py ──► maquette blanche .glb par dalle de 250 m
                                                       │
                Blender : façades d'après photos, toits, détails ──► SCS Blender Tools
                                                       │
                                     modèles .pmd + .pmg ──► placés dans l'éditeur ETS2
```

## 1. Données par bâtiment (`scripts/05_build_buildings.py`)

Zone pilote : **90 568 bâtiments**.

| Type | Nombre | Règle | Étages par défaut |
|---|---|---|---|
| maison | 46 446 | emprise < 180 m², hors quartier typé | 2 |
| immeuble | 20 683 | emprise ≥ 180 m² | 5 |
| petit_bati | 15 485 | emprise < 30 m² (annexes, kiosques) | 1 |
| centre_colonial | 2 857 | dans Alger-Centre / Sidi M'Hamed | 6 |
| industriel | 1 471 | classe OSM ou zone industrielle | 2 |
| grand_ensemble | 1 371 | barre ou tour (> 600 m² allongé, ou > 1 500 m²) | 10 |
| casbah | 1 237 | dans le périmètre de la Casbah | 3 |
| equipement | 572 | école, hôpital, mosquée, administration… | 3 |
| villa | 446 | maison individuelle déclarée dans OSM | 2 |

- Étages réels dans OSM pour 4 754 bâtiments ; les autres sont **estimés** (`floors_source`).
  Hauteur = étages x 3,2 m. Les photos serviront aussi à corriger ces estimations.
- 56 972 bâtiments ont une rue nommée à moins de 60 m, avec l'azimut de leur façade sur rue.
- Les périmètres Casbah et centre colonial sont approximatifs, à affiner dans QGIS.

### Hauteurs réelles (`scripts/14_open_buildings_heights.py`)

Les hauteurs viennent de **Google Open Buildings 2.5D Temporal** (2023), le jeu de données
d'Earth Engine, téléchargé directement depuis sa copie publique (4 tuiles, 42 Mo, aucun compte
Google Cloud nécessaire). Pour chaque emprise OSM, on prend la médiane des pixels vus comme bâtis.

Ordre de priorité : hauteur ou étages renseignés dans OSM (4 754 bâtiments), puis Open Buildings
(**36 266**), puis l'estimation par type (49 548, surtout des petits bâtiments : sous 100 m²,
la résolution de ~4 m mélange leur hauteur avec celle des voisins).

Contrôle sur les 3 891 bâtiments de plus de 100 m² dont OSM connaît la hauteur : écart médian
**3,8 m** (environ un étage), bon accord de 10 à 35 m ; les tours de plus de 35 m sont un peu
sous-estimées (39 m contre 48 m) et les bâtiments bas un peu surestimés (10 m contre 6,4 m).

![Avant / après](img/rendu_hauteurs_avant_apres.jpg)

## 2. Photos de rue (`scripts/06_street_photos.py`)

| Source | Contenu | Licence | Usage |
|---|---|---|---|
| Wikimedia Commons | photos géolocalisées (monuments, rues du centre, archives Panoramio) | CC BY / CC BY-SA / domaine public, par photo | référence et textures avec crédit |
| Panoramax | photos de rue en séquences, avec cap | CC BY-SA 4.0 | référence de façade rue par rue |
| Mapillary | grosse couverture de rue | CC BY-SA 4.0 | à ajouter, demande une clé d'API gratuite |

Résultat du pilote (30/12/2026) : **2 133 photos libres** (2 130 Commons, dont des imports
Mapillary et Panoramio ; Panoramax n'a que 3 photos à Alger), 1 948 rattachées à un bâtiment,
244 rues documentées. Licences : CC BY-SA 4.0 (1 693), CC BY 3.0 (127), CC BY-SA 3.0 (101),
CC BY 2.0 (71), CC BY 4.0 (65), domaine public (50), autres. Voir le
[catalogue par rue](catalogue_photos.md). Deux dalles du centre ont atteint le plafond de 500
réponses de Commons : relancer avec des dalles plus petites en récupérera davantage. Commons
limite fortement le débit depuis un serveur partagé ; depuis un PC, le script va plus vite
et reprend là où il s'est arrêté (cache dans `data/raw/photo_cache`).

Chaque photo est rattachée au bâtiment le plus proche (< 40 m) et à sa rue. Le fichier
`photos_par_rue.csv` dit quelles rues sont bien documentées, donc par où commencer.

Règle : on peut **s'inspirer** de n'importe quelle photo pour modéliser ; une photo ne peut
**servir de texture** que si sa licence le permet (CC BY, CC BY-SA, domaine public), avec son
auteur dans `credits.txt`.

## 3. Maquette blanche (`scripts/07_massing_models.py`)

Extrude chaque emprise à sa hauteur, posée sur le relief, en dalles de 250 m au format glTF
(.glb), dans le repère du jeu. 1 393 dalles, 69 Mo pour la zone pilote (non versionnées : se
régénèrent). Couleur par type pour s'y retrouver dans Blender.

![Volumes du centre](img/apercu_volumes_centre.png)

## 4. Modélisation (Blender, à faire)

Par ordre de priorité :

1. **Bâtiments repères**, modélisés un par un d'après photos : Grande Poste, Maqam Echahid,
   Notre-Dame d'Afrique, Jamaa el Djazaïr, mosquée Ketchaoua, front de mer (boulevard Che Guevara).
2. **Kits de façades par type** : immeuble haussmannien algérois (arcades, balcons en fer
   forgé, volets bleus), maison de la Casbah (murs blancs, peu d'ouvertures), barre de cité,
   villa. Un kit = quelques modules d'étage réutilisés sur toutes les emprises du même type.
3. **Bâtiments ordinaires** : volume de la maquette + kit du type + couleur d'après la photo
   la plus proche.

Export vers ETS2 : [SCS Blender Tools](https://modding.scssoft.com/wiki/Documentation/Tools/SCS_Blender_Tools),
puis placement en objets « model » dans l'éditeur (ou par TruckLib, `Model.Add`).
