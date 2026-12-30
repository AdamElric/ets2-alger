# Façades et bâtiments repères (modélisation procédurale)

Tous les bâtiments de la zone pilote sont modélisés par code : un **style algérois par type**
appliqué à chaque emprise OSM (`scripts/09_facades.py`), et cinq **bâtiments repères** construits
un par un (`scripts/10_landmarks.py`, réglages dans `config/landmarks.json`).

| Casbah et mosquée Ketchaoua | Centre colonial |
|---|---|
| ![](img/rendu_casbah.jpg) | ![](img/rendu_centre.jpg) |
| **Grande Poste** | **Maqam Echahid** |
| ![](img/rendu_poste.jpg) | ![](img/rendu_maqam.jpg) |
| **Notre-Dame d'Afrique** | **Djamaa el Djazaïr** |
| ![](img/rendu_nd.jpg) | ![](img/rendu_djazair.jpg) |

Rendus Cycles faits par `scripts/render_preview.py` (Blender en module Python), avec les
routes principales en gris foncé. Le sol est plat dans les rendus ; dans le jeu, c'est le
terrain de l'éditeur.

## Styles (d'après les photos du catalogue)

| Type | Ce qui est généré |
|---|---|
| centre_colonial | rez-de-chaussée haut avec boutiques, stores et parfois arcades ; portes-fenêtres ; balcons filants en fer forgé ; volets bleus (ouverts, fermés) ; corniches ; terrasse à parapet |
| casbah | cubes blanchis à la chaux, petites ouvertures rares, portes bleues, vertes ou en bois, terrasses |
| immeuble | fenêtres carrées, volets ou non, climatiseurs en façade, paraboles et citernes sur le toit |
| grand_ensemble | grille de fenêtres, loggias, bandeau de couleur en haut, paraboles |
| maison | souvent **inachevée** : dernier étage en brique rouge, fers à béton en attente sur le toit ; citernes, paraboles |
| villa | murs blancs, volets, toit de tuiles à quatre pans |
| industriel | bardage gris, portes sectionnelles, bandeaux vitrés hauts |
| equipement | façades claires, grandes baies régulières, corniche |

Le tirage (couleur, volets, balcons…) est déterministe : un bâtiment donné est toujours
généré pareil. Les murs mitoyens n'ont pas d'ouverture ; les boutiques et portes ne sont que
côté rue.

## Observations sur photos (Google Images, 30/12/2026)

Comme un moddeur, nous avons regardé des photos de rues d'Alger dans Google Images, à l'œil, pour en tirer des règles de style. Rien n'a été copié ni téléchargé : aucune image, aucune texture n'en vient.

| Type | Ce qu'on voit sur les photos | Ce que fait le générateur |
|---|---|---|
| Centre colonial (Didouche Mourad, Larbi Ben M'hidi) | façades blanches, persiennes bleu clair, balcons en fer forgé à presque tous les étages, attiques et toits mansardés, boutiques hautes au rez-de-chaussée | balcons plus fréquents (90 %), attique en retrait sous toit de zinc sur la moitié des immeubles de 5 étages et plus |
| Casbah | murs chaulés, petites fenêtres, étages en encorbellement sur rondins de bois, portes en arc, soubassement parfois peint | étage supérieur en saillie (0,7 m) sur rondins côté rue, soubassement ocre, rouge ou bleu sur 30 % des maisons |
| Cités récentes (AADL, Bab Ezzouar) | tours blanches avec bandes verticales jaunes, bordeaux ou vert d'eau, loggias, paraboles | bandes verticales de couleur une travée sur trois sur 55 % des tours |
| Banlieue (Baraki, Eucalyptus) | brique creuse rouge nue sur ossature béton, rideaux métalliques au rez-de-chaussée, dernier étage inachevé, fers en attente sur le toit | 30 % des maisons en brique nue avec poteaux et dalles béton visibles, rideaux de local, fers en attente |
| Villas (Hydra, El Biar) | villas blanches néo-mauresques à tuiles et arcades, villas modernes cubiques | 40 % de villas cubiques à grandes baies et toit-terrasse, 30 % à arcades |

![Centre, avant / après](img/facades_avant_apres_centre.jpg)
![Bab Ezzouar, avant / après](img/facades_avant_apres_babezzouar.jpg)
![Baraki, avant / après](img/facades_avant_apres_baraki.jpg)

## Quartier par quartier (config/quartiers.json)

`scripts/20_quartiers.py` rattache chaque bâtiment à sa commune (57 communes, limites Overture/OSM, `config/communes_alger.geojson`) et à l'un des 12 profils de `config/quartiers.json`. Chaque profil ajuste la palette et les détails des styles, d'après des photos regardées sur Google Images pour chaque quartier (à l'œil, rien copié).

**Code couleur d'Alger la Blanche** : dans la ville historique (Alger-Centre, Sidi M'Hamed, Casbah, Bab El Oued, Belouizdad, El Madania, hauts d'Alger), murs blancs et volets bleus presque partout, ferronneries noires. Les couleurs ne s'écartent de ce code que là où les photos le montrent : bandes des cités AADL, brique nue et béton sable en banlieue, façades vives de Bordj El Kiffan, cités ocre et saumon de l'ouest.

| Profil | Communes | Ce qu'on voit |
|---|---|---|
| alger_blanche | Alger-Centre, Sidi M'Hamed, Casbah, El Madania | blanc et bleu, balcons en fer forgé |
| bab_el_oued | Bab El Oued, Bologhine, Raïs Hamidou, Oued Koriche | immeubles coloniaux blancs patinés, boutiques partout |
| belouizdad | Belouizdad, Hussein Dey | arcades, néo-mauresque, crème et blanc, maisons à tuiles |
| hauts_alger | El Mouradia, Hydra, El Biar, Ben Aknoun, Bouzaréah | tours blanches des années 50, villas modernes |
| cites_70 | Kouba, Bachdjarah, Bab Ezzouar, Mohammadia, Birkhadem... | barres blanches ou beiges, cités ocre-rouge |
| el_harrach | El Harrach | centre bas rose et ocre, longues barres beiges |
| pavillons_sable | Dar El Beïda, Draria, Baba Hassen, El Achour | maisons sable ou saumon, rideaux de garage |
| ouest | Chéraga, Dély Ibrahim, Staoueli, Zéralda, Aïn Benian... | cités ocre et saumon, promotions blanches et grises |
| bordj_el_kiffan | Bordj El Kiffan | maisons peintes turquoise, bleu, jaune, orange |
| est_littoral | Bordj El Bahri, El Marsa, Aïn Taya, H'raoua | villas à tuiles beige et blanc |
| plaine_est | Rouiba, Réghaïa | petit centre colonial blanc, immeubles beige |
| plaine_sud | Baraki, Eucalyptus, Sidi Moussa, Douéra, Saoula... | béton sable, brique nue, étages inachevés |

![Centre, code couleur resserré](img/quartier_centre_code_couleur.jpg)
![Bordj El Kiffan](img/quartier_bordj_el_kiffan.jpg)
![Chéraga](img/quartier_cheraga.jpg)

## Repères

| Repère | Base | Ce qui est modélisé |
|---|---|---|
| Grande Poste | emprise et 3 coupoles OSM | corps blanc crénelé, avant-corps à trois grands arcs outrepassés sur perron, fenêtres en arc, coupoles en bulbe |
| Mosquée Ketchaoua | emprise OSM | deux tours carrées en façade avec coupoles, grand escalier, coupole centrale |
| Maqam Echahid | emprise OSM (92 m) | trois palmes de béton concaves qui s'évasent, anneau à mi-hauteur, flamme, esplanade |
| Notre-Dame d'Afrique | emprise OSM | nef ocre, tambour vitré et coupole métallique, tour de façade |
| Djamaa el Djazaïr | parties OSM + Wikipédia | salle de prière de 145 m à portique, coupole de 50 m culminant à 70 m, minaret de 265 m |

Notre-Dame d'Afrique et Djamaa el Djazaïr sont hors de la zone pilote : ils sont prêts pour
quand la carte s'étendra.

## Limites, en toute franchise

- **Géométrie sans texture** : des couleurs unies par matériau (mur, vitre, volet…). C'est
  lisible de loin et en roulant, mais de près ça fait maquette. L'étape suivante est de
  plaquer des textures (enduit, pierre, tuiles), dans Blender ou par script.
- **Ressemblance par type, pas bâtiment par bâtiment** : un immeuble de la rue Didouche
  Mourad a le style « centre colonial », pas sa propre façade. Les photos ont servi à définir
  les styles ; reconstruire chaque façade d'après sa photo demanderait un travail manuel par
  bâtiment.
- **Hauteurs estimées** pour 95 % des bâtiments (OSM ne les donne pas) : certains seront trop
  hauts ou trop bas.
- **Repères stylisés** : silhouettes et éléments marquants corrects, détails architecturaux
  simplifiés (pas de moucharabiehs, sculptures ni mosaïques).
- **Pas encore en jeu** : ETS2 demande des modèles `.pmd/.pmg` exportés avec SCS Blender Tools,
  avec des LOD (niveaux de détail) et des collisions. Les `.glb` s'importent tels quels dans
  Blender pour ça, mais l'export et le placement se font sous Windows avec l'éditeur.
- **Volume** : 83 millions de triangles et 1,9 Go de .glb pour les 90 565 bâtiments de la zone
  pilote (génération : 5 min). Il faudra des LOD simplifiés (volumes de `07_massing_models.py`) pour le lointain.

## Régénérer

```bash
python scripts/10_landmarks.py                       # repères -> data/processed/landmarks/
python scripts/09_facades.py                         # toute la zone -> data/processed/facades/
python scripts/09_facades.py --tiles=-1_0,-1_5       # quelques dalles seulement
pip install bpy && python scripts/render_preview.py --glb data/processed/facades/tile_-1_0.glb \
    --roads data/processed/roads_game.json --target -120 150 --out rendu.png
```
