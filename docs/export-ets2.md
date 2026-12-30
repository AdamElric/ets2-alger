# Textures, LOD et export vers ETS2

## Textures (`scripts/11_textures.py`)

41 textures 512 px générées par code, sans image source (donc sans souci de droits) :
enduits de 8 couleurs, chaux, corniche, béton, brique creuse, tuiles, bardage, toit-terrasse,
marbre, vitres (croisillons et reflets), volets à lames bleus, verts, bruns, portes en bois,
rideau métallique, stores rayés, fer forgé (transparent), et une **texture de façade par
style** pour les LOD.

![Planche des textures](img/planche_textures.jpg)

Le générateur de façades (`09_facades.py`) écrit maintenant des coordonnées de texture :
enduits, briques et toits se répètent au mètre ; vitres, volets, portes et stores sont plaqués
une fois par élément. Les `.glb` portent le **nom** du matériau, la texture est associée par ce
nom (`data/processed/textures/textures.json`), dans Blender comme à l'export.

![Rendu texturé](img/rendu_textures.jpg)

## Versions simplifiées (`scripts/13_lod.py`)

| Niveau | Contenu | Triangles (15 dalles du centre, 1 875 bâtiments) |
|---|---|---|
| LOD0 | façades complètes (`09_facades.py`) | 1 101 484 |
| LOD1 | volume + texture de façade peinte (fenêtres, volets, balcons), répétée par travée et par étage | 49 852 (22 fois moins) |
| LOD2 | volume brut, emprise simplifiée à 2 m, une couleur | 21 951 (50 fois moins) |

![LOD1](img/rendu_lod1.jpg)

Usage prévu en jeu : LOD0 jusqu'à ~150 m, LOD1 jusqu'à ~600 m, LOD2 au-delà.

## Export vers le format SCS (`tools/scs_export/export_pix.py`)

Chaîne SCS : Blender + **SCS Blender Tools** → fichiers d'échange **PIX** (`.pim`, `.pit`,
`.pis`, `.pix`, `.tobj`) → **SCS Conversion Tools** (Windows) → modèle de jeu `.pmd/.pmg`
→ placé dans l'éditeur comme objet « model ».

Le script fait sans interface : import du `.glb`, recentrage (le décalage est affiché pour le
placement), conversion des textures en `.tga` dans le projet, matériaux SCS `eut2.dif`, objet
racine SCS, export PIX.

Prérequis :

- Blender **5.1.2** (les SCS Blender Tools 2.4.1 ne marchent pas avec Blender 5.2+, d'après le
  forum SCS) ou `pip install bpy==5.1.2` ;
- SCS Blender Tools 2.4.1, mise à jour communautaire pour Blender 5 :
  [Michaleczeq/BlenderTools](https://github.com/Michaleczeq/BlenderTools) ;
- SCS Conversion Tools (outil officiel, voir [la doc des outils SCS](https://modding.scssoft.com/wiki/Documentation/Tools))
  pour passer de PIX à `.pmd/.pmg`, sous Windows.

```bash
python scripts/09_facades.py --out build/ilot --around -120 1420 110   # 14 bâtiments du centre
python tools/scs_export/export_pix.py --addon BlenderTools/addon --glb build/ilot/tile_ilot.glb \
    --project build/scs_project --textures data/processed/textures
```

État au 30/12/2026 : **exécuté avec succès** sur l'îlot test (14 bâtiments du centre, autour de
la Grande Poste), sans aucun avertissement de l'exporteur :

- `model/alger/ilot_test/ilot_test.pim` : 117 774 sommets, 39 258 triangles, 17 matériaux ;
- `ilot_test.pit` : matériaux `eut2.dif`, une texture `.tga` + `.tobj` par matériau dans `tex/` ;
- décalage à reporter au placement dans l'éditeur : (-154,94 ; -1418,42 ; -24,33) m.

Points réglés dans le script : chargement des préréglages de shaders sans interface, chemins
de textures relatifs au projet (`//...`), couche UV liée à `_TEXCOORD0`, couches de couleur de
sommet `Col`/`Col_alpha` à 0,5 (neutre ; valeur linéaire 0,214, l'exporteur convertit en sRGB).

Reste à faire sous Windows : passer le dossier `model/` dans SCS Conversion Tools pour obtenir
`.pmd/.pmg`, puis placer le modèle dans l'éditeur et le tester en jeu.
