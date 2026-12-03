# Planification de la recharge d'une flotte de bus électriques

Ce projet construit un outil qui planifie la recharge des bus électriques d'un dépôt réel
d'Île-de-France : quel bus charge, à quel moment et à quelle puissance, pour que chaque bus
parte avec assez d'énergie, sans dépasser les capacités du dépôt et au coût le plus faible
possible. Le cœur du problème est le compromis entre le coût de l'énergie et le pic de
puissance appelé par le dépôt.

**État : en cours.** Les données sont préparées et le modèle d'optimisation (PLNE) est
écrit ; ses premiers résultats sont en cours de validation.

## Cas étudié

- **Dépôt** : dépôt de bus des Mortemets, à Versailles (42 points de charge).
- **Lignes** : 6201 et 6202 du réseau Grand Versailles (cas de base), 6203 en extension.
- **Période** : semaine du lundi 7 au dimanche 13 décembre 2026, au pas de 15 minutes.
- **Données** : horaires GTFS d'Île-de-France Mobilités et prix day-ahead français au
  quart d'heure.

Le cadrage complet, les hypothèses et le registre des décisions sont dans le
[cahier des charges](docs/cahier_des_charges.pdf).

## Étapes

| Étape | Contenu | État |
|---|---|---|
| 1. Horaires | Extraction des courses et reconstitution des journées des bus | Réalisée |
| 2. Données d'entrée | Prix de l'électricité et besoins en énergie au quart d'heure | Réalisée |
| 3. Modèle déterministe | Formulation PLNE, résolution, compromis coût et pic | En cours |
| 4. Incertitude | Version sous incertitude des prix ou de la consommation | À faire |
| 5. Comparaison | Comparaison avec une recharge naïve | À faire |
| 6. Assistant | Agent LLM qui interroge le modèle en français | À faire |

## Structure du dépôt

```
recharge-bus-electriques/
|-- data/                  (non versionné : fichiers téléchargés et préparés)
|-- docs/
|   |-- cahier_des_charges.pdf
|   `-- cahier_des_charges/   sources LaTeX
|-- experiences/           courbe coût / pic et comparaisons
|-- src/
|   |-- config.py          paramètres et hypothèses du projet
|   |-- donnees/           téléchargement et préparation des données
|   |-- habillage/         reconstitution des journées des bus
|   `-- modele/            modèle PLNE (PuLP + HiGHS), vérification, recharge naïve
`-- requirements.txt
```

## Reproduire les résultats

Les données ne sont pas versionnées : les scripts permettent de les retrouver.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Télécharger le GTFS dans data/raw/IDFM-gtfs.zip (voir Sources ci-dessous)
# 2. Télécharger les prix de l'électricité
python -m src.donnees.telecharger_prix
# 3. Extraire les courses, reconstituer les journées des bus, préparer les entrées
python -m src.donnees.extraire_gtfs
python -m src.habillage.habillage
python -m src.donnees.preparer_entrees
# 4. Résoudre le modèle, puis tracer la courbe coût / pic
python -m src.modele.modele
python -m experiences.courbe_cout_pic
```

Le fichier GTFS ne couvre que les 30 jours à venir : la version utilisée est celle du
3 décembre 2026.

## Sources et licences

- **Horaires** : Île-de-France Mobilités, *Horaires prévus sur les lignes de transport en
  commun d'Île-de-France (GTFS)*, licence ODbL.
  Fichier : <https://eu.ftp.opendatasoft.com/stif/GTFS/IDFM-gtfs.zip>
- **Prix de l'électricité** : prix day-ahead France via l'API
  [Energy-Charts](https://api.energy-charts.info) (Fraunhofer ISE), licence CC BY 4.0,
  données Bundesnetzagentur | SMARD.de.

## Auteur

Papa Birane Mbengue, élève ingénieur en informatique à Sup Galilée.
