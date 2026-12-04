# Planification de la recharge d'une flotte de bus électriques

Ce projet construit un outil qui planifie la recharge des bus électriques d'un dépôt réel
d'Île-de-France : quel bus charge, à quel moment et à quelle puissance, pour que chaque bus
parte avec assez d'énergie, sans dépasser les capacités du dépôt et au coût le plus faible
possible. Le cœur du problème est le compromis entre le coût de l'énergie et le pic de
puissance appelé par le dépôt.

**État : en cours.** Le modèle d'optimisation (PLNE) est validé, l'incertitude étudiée et
l'assistant en français fonctionne ; il reste à rédiger le rapport final.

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
| Recharge naïve | 10 197 € | 1 787 kW |
| Modèle, pic libre (2,1 MW) | 8 139 € (−20 %) | 2 100 kW |
| Modèle, pic limité à 945 kW | 8 358 € (−18 %) | 945 kW (−47 %) |
| Modèle, pic minimal | 9 558 € (−6 %) | 368 kW (−79 %) |

La recharge naïve branche les bus dès leur retour, entre 20 h et 1 h, quand
l'électricité est encore chère ; le modèle reporte la recharge au cœur de la nuit et
profite des jours les moins chers de la semaine. Les montants dépendent du niveau des
prix (très élevés en novembre 2026) ; les écarts en pourcentage sont plus parlants.

![Coût en fonction du pic autorisé](experiences/resultats/figures/01_courbe_cout_pic.png)

![Puissance du dépôt pendant une nuit](experiences/resultats/figures/03_puissance_une_nuit.png)

Autres graphiques : [puissance sur la semaine](experiences/resultats/figures/02_puissance_semaine.png),
[batterie d'un bus](experiences/resultats/figures/04_batterie_un_bus.png).

### Incertitude

**Prix inconnus à l'avance.** En replanifiant chaque jour à 13 h, quand les prix du
lendemain sont publiés, on obtient 8 441 € sans aucune prévision au-delà : 85 % du gain
maximal par rapport à la recharge naïve. Connaître parfaitement les prix de la semaine ne
rapporterait qu'environ 300 € de plus. Prendre les prix de la semaine précédente comme
prévision fait même un peu moins bien (8 503 €) : cette semaine-là était très différente,
et une mauvaise prévision égare le modèle.

**Hiver rigoureux (+30 % de consommation).** Le planning optimal laisse les batteries
descendre jusqu'à la réserve de 20 % : appliqué tel quel pendant un hiver rigoureux, il
viderait la batterie de 42 bus sur 45, alors que la recharge naïve, qui remplit les
batteries à chaque retour, resterait sûre. Un planning prudent, calculé en supposant
+30 %, ne provoque aucune panne ; il achète 13 % d'énergie en plus (9 307 € contre
8 139 €), mais cette énergie reste dans les batteries lors d'une semaine normale : le vrai
prix de la sécurité est le léger surcoût par kWh, d'environ 1 %.

## Assistant en français

Un responsable de dépôt peut interroger le modèle en langage courant : « Et si 3 prises
tombent en panne ? », « Que se passe-t-il s'il fait très froid ? », « À quelle heure le
bus 6201-P05 recharge-t-il la nuit de lundi à mardi ? ».

![Démonstration de l'assistant](docs/demo.gif)

*Démonstration réelle, avec les attentes du modèle de langage accélérées (signalées par
le bandeau orange) : sur un ordinateur portable sans carte graphique, une réponse prend
30 à 60 secondes.*

**Le modèle de langage ne calcule rien.** Il choisit l'un des trois outils, le programme
lance le vrai solveur, puis le modèle de langage rédige la réponse à partir des chiffres
renvoyés :

| Outil | Rôle |
|---|---|
| `situation_de_reference` | planning normal : coût, pic atteint, niveaux de batterie |
| `simuler_scenario` | prises en panne, pic réduit, grand froid (combinables), comparés au planning normal |
| `detail_bus` | recharges et niveaux de batterie d'un bus, pour une nuit ou toute la semaine |

**Garde-fous.** Chaque nombre de la réponse est comparé aux résultats des outils. Si un
chiffre n'en vient pas, le modèle est relancé une fois ; s'il recommence, la réponse est
affichée avec un avertissement, ou remplacée par un refus si aucun outil n'a été appelé.
Les paramètres demandés par le modèle sont contrôlés avant tout calcul, et les questions
hors sujet sont refusées.

**Modèle de langage local.** Par défaut, l'assistant utilise Qwen3 4B Instruct avec
[Ollama](https://ollama.com), gratuit et sans clé. Le code accepte aussi l'API Mistral par
un simple réglage du fichier `.env`. Parmi les modèles essayés, la variante de Qwen3 qui
« réfléchit » avant de répondre mettait près de trois minutes par question, et Qwen3 1,7B,
plus rapide, inventait des chiffres.

## Étapes

| Étape | Contenu | État |
|---|---|---|
| 1. Horaires | Extraction des courses et reconstitution des journées des bus | Réalisée |
| 2. Données d'entrée | Prix de l'électricité et besoins en énergie au quart d'heure | Réalisée |
| 3. Modèle déterministe | Formulation PLNE, résolution, compromis coût et pic | Réalisée |
| 4. Incertitude | Prix inconnus à l'avance (horizon glissant), hiver rigoureux | Réalisée |
| 5. Comparaison | Comparaison avec une recharge naïve | Réalisée |
| 6. Assistant | Agent LLM qui interroge le modèle en français (terminal et page web) | Réalisée |
| 7. Rapport | Rapport final en LaTeX | À faire |

## Structure du dépôt

```
recharge-bus-electriques/
|-- data/                  (non versionné : fichiers téléchargés et préparés)
|-- docs/
|   |-- cahier_des_charges.pdf
|   |-- cahier_des_charges/   sources LaTeX
|   `-- demo.gif           démonstration de l'assistant
|-- experiences/           courbe coût / pic et comparaisons
|-- src/
|   |-- config.py          paramètres et hypothèses du projet
|   |-- donnees/           téléchargement et préparation des données
|   |-- habillage/         reconstitution des journées des bus
|   |-- modele/            modèle PLNE (PuLP + HiGHS), vérification, recharge naïve
|   `-- agent/             assistant : outils, boucle et garde-fous, terminal, page web
|-- tests/                 tests des outils et de l'assistant (pytest)
|-- .env.example           réglages du modèle de langage (à copier en .env)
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
# 5. Incertitude : prix inconnus à l'avance, puis hiver rigoureux
python -m experiences.prevision_prix
python -m experiences.hiver_rigoureux
# 6. Tests
python -m pytest tests -q
```

Pour l'assistant, installer [Ollama](https://ollama.com), puis :

```bash
ollama pull qwen3:4b-instruct
cp .env.example .env
python -m src.agent.chat                 # dans le terminal
streamlit run src/agent/page_web.py      # ou dans une page web (http://localhost:8501)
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
- **Modèle de langage** : Qwen3 4B Instruct (Alibaba, licence Apache 2.0), exécuté
  localement avec Ollama.

## Auteur

Papa Birane Mbengue, élève ingénieur en informatique à Sup Galilée.
