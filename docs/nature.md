# Nature : sol, végétation, arbres, côte et mer

Toute la wilaya d'Alger (771 km² de terres dans la limite officielle, plus 367 km² de mer
autour) reçoit sa nature à partir de données libres, à l'échelle 1:1, dans le même repère que
les routes (origine place des Martyrs, X est, Y altitude relative, Z sud). Arbres et terrain
s'arrêtent à la limite de la wilaya (`config/wilaya_alger.geojson`).

![Vue sur le Jardin d'Essai du Hamma et la baie](img/rendu_nature_hamma.jpg)

*Rendu Blender des données (pas une capture du jeu) : relief coloré par classe de sol, mer,
routes, volumes des bâtiments et arbres placés par espèce. Au centre, le Jardin d'Essai.*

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
python scripts/01_extract_overture.py --bbox 2.78 36.56 3.40 36.84 --only land landuse landcover water
python scripts/02_dem_copernicus.py --bbox 2.78 36.56 3.40 36.84
python scripts/16_nature_sources.py        # ~5 min : WorldCover + 12 scènes Sentinel-2
python scripts/17_nature.py --preview docs/img     # ~5 min, 3 Go de mémoire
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

Surfaces dans la wilaya (mer : dans la grille autour) :

| Classe | km² | Construite à partir de |
|---|---|---|
| mer | 366,7 | hors des terres émergées OSM (trait de côte) |
| urbain | 216,9 | WorldCover « bâti », sans verdure en été |
| cultures | 215,4 | WorldCover « cultures » (Mitidja, Sahel), champs, vergers, vignes OSM |
| forêt | 138,9 | WorldCover « arbres », bois et forêts OSM (Baïnem, Ben Aknoun, Bois des Arcades...) |
| jardin | 101,3 | parcs, jardins, cimetières, gazons OSM verts en été, ou bâti avec NDVI d'été > 0,45 |
| herbe sèche | 62,8 | WorldCover « herbe » ou prairies OSM jaunes en été |
| sol nu | 23,4 | WorldCover « sol nu », chantiers et friches OSM |
| eau douce | 5,9 | oueds, lac de Réghaïa, barrage de Douéra, bassins |
| maquis | 4,8 | WorldCover « arbustes », broussailles et landes OSM |
| sable | 1,2 | plages et sable OSM |
| roche | 0,4 | roche nue et falaises OSM (8 m de part et d'autre), pentes > 38° hors forêt |

## Arbres (`arbres.json.gz`)

![Arbres placés](img/nature_arbres.png)

901 688 arbres, chacun avec sa position, son espèce, sa hauteur, sa rotation, sa source et
sa distance à la route la plus proche :

| Source | Arbres | Règle |
|---|---|---|
| arbres OSM | 7 836 | position exacte cartographiée |
| rangées d'arbres OSM | 14 942 | un arbre tous les 8 m |
| alignements de rue | 117 047 | tous les 9 m de chaque côté des routes, là où le NDVI d'été dépasse 0,40, hors bâtiments |
| bois, parcs et jardins | 761 863 | grille aléatoire (7 m en forêt, 11 m ailleurs) sur les pixels d'arbres, gardée selon le NDVI ; partout dans les parcs publics, ailleurs à moins de 120 m d'une route |

**Combien en mettre dans le jeu.** 900 000 objets, c'est sans doute trop. Par défaut,
AlgerNatureGen garde les arbres des rues, des parcs publics et d'OSM, et ceux des bois et
jardins privés jusqu'à **40 m d'une route** (`generateur.distance_max_m`), soit **384 929
arbres** : ce que l'on voit en roulant. Au-delà, les forêts sont rendues par la végétation des
carreaux de terrain du jeu (à choisir dans l'éditeur, voir plus bas). Bois et jardins privés
selon la distance : 84 506 à 20 m, 219 456 à 40 m, 359 936 à 60 m, 685 130 à 120 m.

![Forêt de Baïnem, arbres à moins de 40 m des routes](img/rendu_nature_bainem.jpg)

*Forêt de Baïnem et Beni Messous, réglage par défaut : les arbres bordent les routes, l'intérieur
des bois attend la végétation du jeu.*

![Même vue avec tous les arbres](img/rendu_nature_bainem_tous.jpg)

*Même vue avec les 900 000 arbres (`--distance-max tout`).*

Aucun arbre dans un bâtiment ni sur une chaussée (grille de contrôle à 2 m), et 4 m au moins
entre deux arbres. Tirage reproductible (graine fixe).

Espèce selon le lieu (proportions dans `config/nature.json`, `melanges`) :

| Contexte | Mélange |
|---|---|
| forêt de colline | pin d'Alep 85 %, eucalyptus 15 % |
| forêt de plaine ou près d'un oued | eucalyptus 70 %, pin d'Alep 30 % |
| Jardin d'Essai du Hamma | ficus, Washingtonia, Phoenix, eucalyptus, pins |
| parcs publics | pins, ficus, palmiers, eucalyptus |
| jardins privés (villas) | ficus, pins, eucalyptus, palmiers |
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

- Trait de côte : contour des terres émergées OSM, 139,7 km jusqu'à 1 km autour de la wilaya
  (de Staoueli à Aïn Taya, quais du port compris).
- Falaises : 35 tronçons (falaises OSM et côte raide hors bâti).
- Plages : 81 contours OSM.
- Mer : 432 dalles de 1 km découpées au trait de côte, plates au niveau de la mer
  (y = -44,54 dans le repère du jeu, car l'origine est à 44,54 m dans le relief lissé).
- Shader d'eau du jeu (`eut2.water`, vagues `/material/terrain/water/waves_lake`) : rien à fournir.


## Dans ETS2 (`tools/AlgerNatureGen`)

Le générateur ouvre la carte écrite par AlgerMapGen et y ajoute, sans recréer les routes :

| Objet ETS2 | Nombre | Contenu |
|---|---|---|
| model `alg_*` | 384 929 (par défaut) | un arbre, à sa hauteur (échelle) et tourné au hasard |
| model `algmer_*` | 432 | dalles de mer |
| BezierPatch 50 m | 115 889 | terrain hors des rues et des bâtiments, relief 4 x 4 points, classe de sol |
| terrain des routes | 59 572 côtés | 12 à 25 m de terrain selon la classe à 15 m du bord (les côtés déjà réglés sont gardés) |
| MapArea | 721 | mer, parcs et forêts sur la carte du jeu |

Testé hors du jeu le 30/12/2026 sur la carte de la wilaya d'AlgerMapGen (55 321 tronçons) :
557 000 objets au total, 172 Mo, la carte se relit avec TruckLib et la mer est à y = -44,54.

Options : `--sans arbres mer dalles bords carte` retire une partie, `--distance-max N|tout`
change la distance des arbres de bois, `--max-arbres N` coupe après N arbres (premier test).

Export SCS (`tools/scs_export/export_nature_pix.py`) : testé, 445 modèles PIX (13 arbres +
432 dalles de mer), écorces en `eut2.dif`, feuillages en `eut2.dif.a`, mer en `eut2.water`,
et `def/world/model.alger_nature.sii`. Sans jeu de base extrait à côté du projet, l'option
`--base-stubs` crée des fichiers vides pour que l'exporteur garde les chemins des textures
d'eau du jeu (messages d'erreur sur ces fichiers vides, sans effet sur l'export).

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
4. **Charge** : commencer avec `--max-arbres 20000`, puis le réglage par défaut (385 000
   arbres) et regarder les images par seconde ; ajuster `--distance-max`.
5. **Couleurs de la carte UI** : l'indice `carte_ui` vaut 0 partout, à régler.
6. **Hauteurs** : le relief est un modèle de surface (Copernicus), lissé à 40 m comme les
   routes ; sous les forêts il est un peu haut (les arbres comptent). Les carreaux de terrain
   suivent les routes, pas le sol exact.

## Limites connues

- Espèces : hypothèse par contexte, pas d'inventaire réel.
- Les vergers de la Mitidja (agrumes, oliviers) sont du terrain « cultures », sans arbres.
- Pas de carreaux de terrain dans les îlots bâtis : le sol urbain reste celui des routes et
  des bâtiments.
- Les falaises sont repérées mais pas encore modélisées (rochers, enrochements du port).
- Les fonds marins ne sont pas modélisés : la mer est une surface.
