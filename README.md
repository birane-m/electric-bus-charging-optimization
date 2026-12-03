# Planification de la recharge d'une flotte de bus électriques

Ce projet construit un outil qui planifie la recharge des bus électriques d'un dépôt réel
d'Île-de-France : quel bus charge, à quel moment et à quelle puissance, pour que chaque bus
parte avec assez d'énergie, sans dépasser les capacités du dépôt et au coût le plus faible
possible. Le cœur du problème est le compromis entre le coût de l'énergie et le pic de
puissance appelé par le dépôt.

**État : en cours.** Le modèle d'optimisation (PLNE) est écrit et validé ; l'étude de
l'incertitude est en cours.

## Cas étudié

- **Dépôt** : dépôt de bus des Mortemets, à Versailles (42 points de charge).
- **Lignes** : 6201 et 6202 du réseau Grand Versailles (cas de base), 6203 en extension.
- **Période** : semaine du lundi 7 au dimanche 13 décembre 2026, au pas de 15 minutes.
- **Données** : horaires GTFS d'Île-de-France Mobilités et prix day-ahead français au
  quart d'heure.

Le cadrage complet, les hypothèses et le registre des décisions sont dans le
[cahier des charges](docs/cahier_des_charges.pdf).

## Premiers résultats

Sur la semaine étudiée (45 bus, 42 points de charge), le modèle fait mieux que la
recharge « naïve » (chaque bus branché à pleine puissance dès son arrivée) à la fois sur
le coût de l'énergie et sur le pic de puissance :

| Stratégie | Coût de l'énergie sur la semaine | Pic de puissance |
|---|---|---|
| Recharge naïve | 10 180 € | 1 787 kW |
| Modèle, pic libre (2,1 MW) | 8 145 € (−20 %) | 2 100 kW |
| Modèle, pic limité à 945 kW | 8 362 € (−18 %) | 945 kW (−47 %) |
| Modèle, pic minimal | 9 550 € (−6 %) | 367 kW (−79 %) |

La recharge naïve branche les bus dès leur retour, entre 20 h et 1 h, quand
l'électricité est encore chère ; le modèle reporte la recharge au cœur de la nuit et
profite des jours les moins chers de la semaine. Les montants dépendent du niveau des
prix (très élevés en novembre 2026) ; les écarts en pourcentage sont plus parlants.

![Coût en fonction du pic autorisé](experiences/resultats/figures/01_courbe_cout_pic.png)

![Puissance du dépôt pendant une nuit](experiences/resultats/figures/03_puissance_une_nuit.png)

Autres graphiques : [puissance sur la semaine](experiences/resultats/figures/02_puissance_semaine.png),
[batterie d'un bus](experiences/resultats/figures/04_batterie_un_bus.png).

## Étapes

| Étape | Contenu | État |
|---|---|---|
| 1. Horaires | Extraction des courses et reconstitution des journées des bus | Réalisée |
| 2. Données d'entrée | Prix de l'électricité et besoins en énergie au quart d'heure | Réalisée |
| 3. Modèle déterministe | Formulation PLNE, résolution, compromis coût et pic | Réalisée |
| 4. Incertitude | Prix inconnus à l'avance (horizon glissant), hiver rigoureux | En cours |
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
# 2. Télécharger les prix de l'électricité (semaine étudiée et semaine précédente)
python -m src.donnees.telecharger_prix
# 3. Extraire les courses, reconstituer les journées des bus, préparer les entrées
python -m src.donnees.extraire_gtfs
python -m src.habillage.habillage
python -m src.donnees.preparer_entrees
# 4. Résoudre le modèle, puis tracer la courbe coût / pic
python -m src.modele.modele
python -m experiences.courbe_cout_pic
python -m experiences.graphiques
# 5. Incertitude sur les prix (horizon glissant)
python -m experiences.prevision_prix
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
