# Nature : sol, végétation, arbres, côte et mer

La zone pilote (centre d'Alger, 111 km² dont 28 km² de mer) reçoit sa nature à partir de
données libres, à l'échelle 1:1, dans le même repère que les routes (origine place des
Martyrs, X est, Y altitude relative, Z sud).

![Vue sur le Jardin d'Essai du Hamma et la baie](img/rendu_nature_hamma.jpg)

*Rendu Blender des données (pas une capture du jeu) : relief coloré par classe de sol, mer,
routes, volumes des bâtiments et 240 000 arbres placés par espèce. Au centre, le Jardin d'Essai.*

## Chaîne

```
ESA WorldCover 10 m ─┐
Sentinel-2 (2025) ───┼─► 16_nature_sources.py ─► data/raw/nature/*.tif
                     │
OSM (Overture) : terres émergées, arbres, falaises, plages, bois, parcs, eau
Relief Copernicus 30 m ─┐                       │
Routes, bâtiments (lus) ┴──────► 17_nature.py ◄─┘
                                     │
             data/processed/nature/ : classes, arbres, carreaux de terrain, côte et mer
                                     │
      18_tree_models.py (arbres 3D)  │  19_sea_models.py (dalles de mer)
                    └──────► tools/scs_export/export_nature_pix.py ─► PIX + def/world/model.alger_nature.sii
                                     │
            tools/AlgerNatureGen (C#) : ajoute tout à la carte d'AlgerMapGen
```

```bash
python scripts/01_extract_overture.py --only land landuse landcover water
python scripts/02_dem_copernicus.py
python scripts/16_nature_sources.py        # ~1 min : WorldCover + 12 scènes Sentinel-2
python scripts/17_nature.py --preview docs/img
python scripts/18_tree_models.py
python scripts/19_sea_models.py
python tools/scs_export/export_nature_pix.py --addon BlenderTools/addon --project <espace>/alger_nature
dotnet run --project tools/AlgerMapGen -- data/processed/network_game.json <dossier map> alger [--game <dossier du jeu>]
dotnet run --project tools/AlgerNatureGen -- <dossier map>/alger.mbd data/processed/nature config/nature.json
```

Tous les réglages sont dans [`config/nature.json`](../config/nature.json).

## Données satellite (`scripts/16_nature_sources.py`)

| Source | Usage | Accès |
|---|---|---|
| ESA WorldCover 2021 v200, 10 m | classes de départ : arbres, arbustes, herbe, cultures, bâti, sol nu, eau | S3 public `esa-worldcover` |
| Sentinel-2 L2A, 10 m | NDVI médian d'été (juillet-août 2025) et de printemps (avril-mai 2025), sans nuages (masque SCL) | S3 public `sentinel-cogs`, 3 scènes claires par dalle MGRS (31SDA, 31SEA) |

Le NDVI d'été est la clé à Alger : en août, l'herbe est jaune et seuls les arbres et les
jardins arrosés restent verts. Il sert à distinguer gazon et herbe sèche, à repérer les arbres
d'alignement des rues et à régler la densité des arbres.

## Classes de sol (`sol_classes.tif`)

![Classes de sol](img/nature_classes.png)

| Classe | km² | Construite à partir de |
|---|---|---|
| mer | 27,8 | hors des terres émergées OSM (trait de côte) |
| urbain | 37,2 | WorldCover « bâti », sans verdure en été |
| jardin | 17,5 | parcs, jardins, cimetières, gazons OSM verts en été, ou bâti avec NDVI d'été > 0,45 |
| forêt | 21,0 | WorldCover « arbres », bois et forêts OSM (Baïnem, Ben Aknoun, Bois des Arcades...) |
| herbe sèche | 4,1 | WorldCover « herbe » ou prairies OSM jaunes en été |
| sol nu | 1,9 | WorldCover « sol nu », chantiers et friches OSM |
| maquis | 0,4 | WorldCover « arbustes », broussailles et landes OSM |
| cultures | 0,5 | champs, vergers, vignes OSM |
| roche | 0,15 | roche nue et falaises OSM (8 m de part et d'autre), pentes > 38° hors forêt |
| sable | 0,07 | plages et sable OSM |
| eau douce | 0,17 | oueds, bassins, retenues |

## Arbres (`arbres.json.gz`)

![Arbres placés](img/nature_arbres.png)

239 906 arbres, chacun avec sa position, son espèce, sa hauteur, sa rotation et sa source :

| Source | Arbres | Règle |
|---|---|---|
| arbres OSM | 3 553 | position exacte cartographiée |
| rangées d'arbres OSM | 989 | un arbre tous les 8 m |
| alignements de rue | 21 546 | tous les 9 m de chaque côté des routes, là où le NDVI d'été dépasse 0,40, hors bâtiments |
| bois et parcs | 213 818 | grille aléatoire (7 m en forêt, 11 m ailleurs) sur les pixels d'arbres, gardée selon le NDVI ; partout dans les parcs publics, ailleurs à moins de 120 m d'une route |

Aucun arbre dans un bâtiment ni sur une chaussée (grille de contrôle à 2 m), et 4 m au moins
entre deux arbres. Tirage reproductible (graine fixe).

Espèce selon le lieu (proportions dans `config/nature.json`, `melanges`) :

| Contexte | Mélange |
|---|---|
| forêt de colline | pin d'Alep 85 %, eucalyptus 15 % |
| forêt de plaine ou près d'un oued | eucalyptus 70 %, pin d'Alep 30 % |
| Jardin d'Essai du Hamma | ficus, Washingtonia, Phoenix, eucalyptus, pins |
| parcs | pins, ficus, palmiers, eucalyptus |
| rues du front de mer (< 350 m de la mer) | Washingtonia 60 %, Phoenix 25 %, ficus 15 % |
| rues du centre (< 2,5 km de la place des Martyrs) | ficus 80 %, palmiers 20 % |
| autres rues | ficus, pins, palmiers, eucalyptus |
| autoroutes et voies rapides | eucalyptus 60 %, pin d'Alep 30 %, Phoenix 10 % |

OSM ne donne presque jamais l'espèce à Alger : ces mélanges sont une hypothèse réaliste, à
affiner à la main (par exemple les ficus taillés de la rue Didouche Mourad, les palmiers du
boulevard Che Guevara) en vérifiant sur des photos de rue.

## Modèles d'arbres (`scripts/18_tree_models.py`)

![Les 13 modèles d'arbres](img/nature_arbres_modeles.jpg)

Faits par code, sans image ni modèle tiers : pin d'Alep (tronc penché, houppier en parasol),
eucalyptus (tronc clair qui fourche, houppier haut), Washingtonia (stipe fin, jupe de palmes
sèches), Phoenix (stipe épais à losanges, grosse couronne), ficus (houppier dense et rond).
13 variantes, chacune en LOD0 (336 à 964 triangles) et LOD1 (156 à 316). Feuillage en plans
croisés à transparence binaire. Jetons ETS2 de 12 caractères au plus : `alg_pin0..2`,
`alg_euc0..2`, `alg_was0..1`, `alg_phx0..1`, `alg_fic0..2`.

## Côte et mer (`cote.json`, `scripts/19_sea_models.py`)

- Trait de côte : contour des terres émergées OSM, 41,9 km dans la zone, quais du port compris.
- Falaises : 30 tronçons (falaises OSM et côte raide hors bâti).
- Plages : 15 contours OSM.
- Mer : 68 dalles de 1 km découpées au trait de côte, plates au niveau de la mer
  (y = -44,49 dans le repère du jeu, car l'origine est à 44,49 m dans le relief lissé).
  Aucune route n'est sous ce niveau (la plus basse est 1,5 m au-dessus).
- Shader d'eau du jeu (`eut2.water`, vagues `/material/terrain/water/waves_lake`) : rien à fournir.

![Les hauteurs à l'ouest du centre, vue vers le sud-ouest](img/rendu_nature_ouest.jpg)

*Rendu Blender des données, à l'ouest du centre (vue vers le sud-ouest, la mer en haut à gauche).*

## Dans ETS2 (`tools/AlgerNatureGen`)

Le générateur ouvre la carte écrite par AlgerMapGen et y ajoute, sans recréer les routes :

| Objet ETS2 | Nombre | Contenu |
|---|---|---|
| model `alg_*` | 239 906 | un arbre, à sa hauteur (échelle) et tourné au hasard |
| model `algmer_*` | 68 | dalles de mer |
| BezierPatch 50 m | 15 320 | terrain hors des rues et des bâtiments, relief 4 x 4 points, classe de sol |
| terrain des routes | 11 060 côtés (sur 12 171 tronçons) | 12 à 25 m de terrain selon la classe à 15 m du bord (les côtés déjà réglés sont gardés) |
| MapArea | 247 | mer, parcs et forêts sur la carte du jeu |

Testé hors du jeu le 30/12/2026 : la carte pilote d'AlgerMapGen (réseau avec carrefours, 12 171 tronçons) passe à 267 712 objets (59 Mo), se relit
avec TruckLib, et la mer est bien à y = -44,49.

`--sans arbres mer dalles bords carte` retire une partie, `--max-arbres N` limite le nombre
d'arbres (utile pour un premier test dans l'éditeur).

Export SCS (`tools/scs_export/export_nature_pix.py`) : testé, 81 modèles PIX (13 arbres +
68 dalles de mer), écorces en `eut2.dif`, feuillages en `eut2.dif.a`, mer en `eut2.water`,
et `def/world/model.alger_nature.sii`.

## À vérifier dans l'éditeur (Windows)

Ce qui ne peut pas se vérifier sans le jeu :

1. **Matériaux et végétation du terrain** : `ets2_material` et `ets2_vegetation` valent `null`
   dans `config/nature.json`, faute de liste des noms du jeu ici. Choisir dans l'éditeur un
   matériau et une végétation par classe (le champ `a_choisir` dit quoi chercher : herbe sèche
   méditerranéenne, sable, roche calcaire...), les reporter, relancer AlgerNatureGen.
2. **Définitions de modèles** : la syntaxe de `def/world/model.alger_nature.sii`
   (`model_desc`) est à confirmer sur un fichier du jeu.
3. **LOD des arbres** : seul le LOD0 est exporté par défaut (`--lod 1` pour l'autre) ; la façon
   de les relier en jeu reste à voir.
4. **Charge** : 240 000 arbres, c'est beaucoup. Commencer avec `--max-arbres 20000` ou
   réduire `distance_visible_m`, et regarder les images par seconde.
5. **Couleurs de la carte UI** : l'indice `carte_ui` vaut 0 partout, à régler.
6. **Hauteurs** : le relief est un modèle de surface (Copernicus), lissé à 40 m comme les
   routes ; sous les forêts il est un peu haut (les arbres comptent). Les carreaux de terrain
   suivent les routes, pas le sol exact.

## Limites connues

- Espèces : hypothèse par contexte, pas d'inventaire réel.
- Pas de carreaux de terrain dans les îlots bâtis : le sol urbain reste celui des routes et
  des bâtiments.
- Les falaises sont repérées mais pas encore modélisées (rochers, enrochements du port).
- Les fonds marins ne sont pas modélisés : la mer est une surface.
