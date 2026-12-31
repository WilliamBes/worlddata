# WorldData

Carte du monde interactive : cliquer sur un pays pour voir ses données, leur année, leur source et son rang mondial.

## Mise à jour

Chaque lundi, `.github/workflows/site.yml` lance `update.py`, sans IA :

- population, PIB, PIB par habitant, inflation, espérance de vie, armée : Banque mondiale ;
- électricité et CO₂ : Our World in Data ;
- dirigeants : Wikidata. Un nouveau nom n'est affiché que s'il est encore là au passage suivant, et si sa prise de poste n'est pas plus ancienne que celle affichée.

Si un chiffre manque ou paraît aberrant, l'ancien est gardé et une alerte est ouverte dans l'onglet Issues.
Les métaux, les réserves, le raffinage, la dette et les textes ne sont pas mis à jour par ce script. Ils sont à reprendre une fois par an.

Pour lancer une mise à jour à la main : onglet Actions, « Mise à jour et mise en ligne », « Run workflow ».

## Fichiers

- `docs/` : le site (`index.html`, `data.json`, `flags.png`)
- `leaders.json` : derniers dirigeants vus sur Wikidata
- `countries.json` : titre de la page Wikipédia de chaque pays, pour le retrouver sur Wikidata
- `tests/` : contrôles du script

Les sources sont indiquées dans le site, avec un lien pour chaque donnée.
