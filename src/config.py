"""Paramètres communs du projet.

Toutes les valeurs qui relèvent d'un choix (et pas d'une donnée) sont réunies ici,
pour pouvoir les modifier sans toucher au reste du code. Leur justification est
donnée dans le rapport technique (docs/rapport_technique.pdf).
"""

from pathlib import Path

# --- Chemins -----------------------------------------------------------------

RACINE = Path(__file__).resolve().parents[1]
DOSSIER_BRUT = RACINE / "data" / "raw"          # fichiers téléchargés (non versionnés)
DOSSIER_PREPARE = RACINE / "data" / "processed"  # données préparées (non versionnées)
FICHIER_GTFS = DOSSIER_BRUT / "IDFM-gtfs.zip"    # version du 3 décembre 2026

# --- Périmètre -----------------------------------------------------

# Lignes du cas de base. La ligne 6203 est réservée au scénario d'extension.
LIGNES = ["6201", "6202"]
LIGNES_EXTENSION = ["6203"]

# Semaine type : du lundi 7 au dimanche 13 décembre 2026.
JOURS = ["20261207", "20261208", "20261209", "20261210",
         "20261211", "20261212", "20261213"]

# --- Dépôt -------------------------------------------------------------------

# Position approchée du dépôt des Mortemets : arrêt « Les Matelots », situé à
# proximité de l'allée des Matelots où se trouve l'exploitant. Approximation à
# quelques centaines de mètres près.
DEPOT_LAT = 48.8033
DEPOT_LON = 2.1056

# --- Hypothèses de la reconstitution des journées -----------------------------

# Temps d'attente minimal au terminus entre deux courses, en minutes.
ATTENTE_MIN_TERMINUS = 5

# Au-delà de ce temps d'attente, on considère que le bus ne patiente pas au
# terminus : il rentre au dépôt (s'il en a le temps) ou finit son service.
ATTENTE_MAX_TERMINUS = 60

# Trajets à vide entre le dépôt et les terminus : distance à vol d'oiseau
# multipliée par un facteur de détour, parcourue à une vitesse moyenne fixe.
FACTEUR_DETOUR = 1.3
VITESSE_HAUT_LE_PIED_KMH = 25

# Temps minimal passé au dépôt entre deux services d'un même bus, en minutes.
TEMPS_MIN_DEPOT = 10

# Autonomie : un service doit rester faisable avec une batterie pleine pendant un hiver
# rigoureux (consommation majorée de 30 %). Un service plus long est coupé en deux
# à un terminus : le bus rentre au dépôt et un autre bus prend le relais.
MAJORATION_PRUDENTE = 0.30

# --- Prix de l'électricité -----------------------------------------

# Prix day-ahead France de la semaine du lundi 23 au dimanche 29 novembre 2026,
# alignés jour par jour sur la semaine des horaires (lundi avec lundi, etc.).
DEBUT_SEMAINE_PRIX = "2026-11-23"
FICHIER_PRIX = DOSSIER_BRUT / "prix_day_ahead_FR_20261123_20261129.csv"

# Prévision des prix (horizon glissant) : la semaine précédente, du 16 au 22 novembre 2026.
# Le samedi 21 manquait sur Energy-Charts : il est complété par les prix horaires
# publiés par Selectra (source EPEX SPOT), répétés sur les quatre quarts d'heure.
DEBUT_SEMAINE_PREVISION = "2026-11-16"
FICHIER_PRIX_PREVISION = DOSSIER_BRUT / "prix_day_ahead_FR_20261116_20261122.csv"

# --- Paramètres techniques (hypothèses) --------------------------------------

# Consommation : 1,0 kWh/km à température normale, majorée de 15 % en hiver.
CONSO_BASE_KWH_KM = 1.0
SUPPLEMENT_HIVER = 0.15
CONSO_KWH_KM = CONSO_BASE_KWH_KM * (1 + SUPPLEMENT_HIVER)

# Batterie : 460 kWh, utilisée entre 20 % et 95 % de sa capacité.
CAPACITE_BATTERIE_KWH = 460
NIVEAU_MIN = 0.20
NIVEAU_MAX = 0.95

# Bornes : 42 points de charge (20 bornes doubles et 2 simples), 50 kW chacun.
NB_POINTS_CHARGE = 42
PUISSANCE_POINT_KW = 50

# Raccordement : 2,1 MW dans le cas de base, 1,5 MW en scénario.
PUISSANCE_RACCORDEMENT_KW = 2100
PUISSANCE_RACCORDEMENT_SCENARIO_KW = 1500

# --- Découpage du temps -------------------------------------------------

# La semaine du modèle commence le lundi 7 décembre à 3h, quand tous les bus sont
# au dépôt (aucun service entre environ 2h20 et 5h), et dure 7 x 96 quarts d'heure.
DUREE_PAS_MIN = 15
DEBUT_HORIZON = "2026-12-07 03:00"
NB_PAS = 7 * 24 * 60 // DUREE_PAS_MIN  # 672

# --- Solveur -----------------------------------------------------------

# Nom de la classe de solveur de PuLP : "HiGHS" (par défaut, paquet highspy) ou
# "CPLEX_CMD" (si CPLEX est installé). L'écart accepté avec l'optimum est celui de
# HiGHS par défaut, 0,01 %.
SOLVEUR = "HiGHS"
LIMITE_TEMPS_S = 300      # temps maximal par résolution, en secondes
LIMITE_TEMPS_AGENT_S = 60 # temps maximal quand l'assistant lance un calcul

# --- Expériences ---------------------------------------------------------------

# Pic autorisé utilisé pour illustrer une solution « pic limité » dans les graphiques.
PIC_ILLUSTRATION_KW = 1000

# Horizon glissant : chaque jour, les prix du lendemain sont publiés vers 13 h.
HEURE_PUBLICATION_PRIX = 13
