# Habillage des routes

Le générateur ne connaît pas les fichiers du jeu : les jetons (type de route, look, variante de
marquage, bords, glissières, règles de vitesse) sont choisis **sur le PC du joueur**, dans les
définitions du jeu installé.

## Étapes

1. `python scripts/21_ouvrages.py` : marque les ponts et trémies (drapeaux OSM `bridge`/`tunnel`
   via Overture) sur les tronçons, met la chaussée à plat entre les culées (au lieu de suivre le
   fond de vallée du MNT) et note la limitation de vitesse connue. Wilaya : 235 ponts,
   80 trémies ou tunnels, vitesse connue sur 2 542 tronçons sur 6 941.
2. Sur le PC (Windows), catalogue des définitions du jeu :
   `dotnet run --project tools/AlgerMapGen -- data/processed/network_game.json <map> alger --game "<dossier ETS2>" --catalog game_catalog.json`
3. `python scripts/22_habillage.py --catalog game_catalog.json` : choisit les jetons d'après
   `config/habillage.json` et écrit `habillage_resolu.json`, avec les 5 meilleurs candidats de
   chaque choix (`_candidats`) pour corriger à la main.
4. `dotnet run --project tools/AlgerMapGen -- ... --game "<dossier ETS2>" --habillage habillage_resolu.json`

## Choix

- Style **français** (marquages blancs, bords à bandes, glissières) : le plus proche de l'Algérie
  parmi les styles du jeu. Autoroutes et voies express en 2×2 voies, avec glissières.
- Ponts : glissières de pont, pas de talus dessous. Trémies et tunnels : pas de talus, glissières
  « tunnel/mur » si le jeu en a.
- Pas de **péage** : le péage de l'autoroute Est-Ouest est gelé (annonce présidentielle, et
  « le péage n'est pas d'actualité », Algérie Eco, janvier 2026). On n'en pose donc pas.

Testé ici avec un faux catalogue : toute la wilaya passe (586 tronçons de pont, 162 de trémie).
Les vrais jetons ne seront connus qu'avec le jeu.
