# Données préparées

Ces fichiers sont produits par les scripts du projet à partir des données brutes
(non versionnées). Ils sont fournis pour que le modèle, les expériences, les tests et
l'assistant puissent être relancés sans retélécharger les sources : le fichier d'horaires
utilisé (version du 3 décembre 2026) ne reste en ligne qu'une trentaine de jours.

| Fichier | Contenu | Produit par |
|---|---|---|
| `courses.csv` | courses des lignes 6201 et 6202 du 7 au 13 décembre 2026 (horaires, terminus, distance) | `src/donnees/extraire_gtfs.py` |
| `affectation_courses.csv` | chaque course avec son service et son bus | `src/habillage/habillage.py` |
| `services.csv` | services : sortie et rentrée au dépôt, kilomètres commerciaux et à vide | `src/habillage/habillage.py` |
| `journees_bus.csv` | journée de chaque bus, par ligne et par jour | `src/habillage/habillage.py` |
| `services_bus.csv` | services affectés aux bus physiques de la semaine, avec leur énergie (kWh) | `src/donnees/preparer_entrees.py` |
| `presence_depot.csv` | présence de chaque bus au dépôt, par quart d'heure (1 = au dépôt) | `src/donnees/preparer_entrees.py` |
| `liaison_semaines.csv` | bus dont chaque bus prend la place la semaine suivante | `src/donnees/preparer_entrees.py` |
| `pas_de_temps.csv` | les 672 quarts d'heure de la semaine, prix réel et prix prévu (€/MWh) | `src/donnees/preparer_entrees.py` |

## Sources et licences

- **Horaires** : données dérivées du jeu *Horaires prévus sur les lignes de transport en
  commun d'Île-de-France (GTFS)* d'Île-de-France Mobilités, version du 3 décembre 2026.
  Ces données dérivées sont diffusées sous la même licence que la source :
  [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/).
- **Prix de l'électricité** (colonnes `prix_eur_mwh` et `prix_prevision_eur_mwh` de
  `pas_de_temps.csv`) : prix day-ahead France obtenus par l'API
  [Energy-Charts](https://api.energy-charts.info) (Fraunhofer ISE), licence
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), données
  Bundesnetzagentur | SMARD.de. Le samedi 21 novembre 2026, absent d'Energy-Charts, est
  complété par les prix horaires publiés par Selectra (source EPEX SPOT).
