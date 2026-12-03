"""Reconstitution des journées des bus à partir des courses (habillage).

Le GTFS ne dit pas quel bus assure quelle course (colonne block_id vide, décision D8).
On reconstitue donc les journées en deux temps, pour chaque ligne et chaque jour :

1. Services : on enchaîne les courses. Un bus qui arrive à un terminus peut repartir
   sur une course qui part de ce même terminus, après une attente comprise entre
   ATTENTE_MIN_TERMINUS et ATTENTE_MAX_TERMINUS. Un service est une suite de courses
   faite d'une seule traite : le bus sort du dépôt, fait ses courses, puis rentre.
   Un service trop long pour une batterie pendant un hiver rigoureux est coupé en deux
   (décision D24) : le bus rentre au dépôt à un terminus et un autre bus prend le relais.

2. Bus : on enchaîne les services. Un bus rentré au dépôt peut ressortir pour un autre
   service s'il reste au moins TEMPS_MIN_DEPOT minutes au dépôt entre les deux.

Dans les deux cas, on cherche à utiliser le moins de bus possible. C'est un problème
d'affectation : chaque course (ou service) choisit au plus un successeur, et chaque
course est choisie au plus une fois comme successeur. Chaque course sans successeur
termine une chaîne ; minimiser le nombre de chaînes revient donc à minimiser le nombre
de bus. À nombre de bus égal, on préfère les attentes les plus courtes.

Sorties (dans data/processed/) :
    services.csv            un service par ligne (sortie et rentrée au dépôt, km)
    affectation_courses.csv chaque course avec son service et son bus
    journees_bus.csv        chaque bus avec la liste ordonnée de ses services

Utilisation :
    python -m src.habillage.habillage
"""

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

from src import config
from src.donnees.extraire_gtfs import distance_km

# Coûts de l'affectation : une liaison impossible est interdite par un coût énorme ;
# terminer une chaîne coûte beaucoup plus cher que n'importe quelle attente, ce qui
# fait passer le nombre de bus avant la durée des attentes.
INTERDIT = 1e9
COUT_FIN_DE_CHAINE = 1e6


def enchainer(debuts, fins, compatible):
    """Découpe des éléments (courses ou services) en chaînes, avec le moins de chaînes possible.

    debuts, fins : heures de début et de fin de chaque élément (en minutes).
    compatible(i, j) : vrai si l'élément j peut suivre l'élément i dans une même chaîne.

    Renvoie la liste des chaînes, chacune étant une liste d'indices dans l'ordre.
    """
    n = len(debuts)
    # Matrice n x 2n : colonne j < n = « j est le successeur de i »,
    # colonne n + i = « i termine sa chaîne » (une colonne de fin par élément).
    couts = np.full((n, 2 * n), INTERDIT)
    for i in range(n):
        for j in range(n):
            if i != j and compatible(i, j):
                couts[i, j] = debuts[j] - fins[i]  # attente entre les deux
        couts[i, n + i] = COUT_FIN_DE_CHAINE
    lignes, colonnes = linear_sum_assignment(couts)
    assert (couts[lignes, colonnes] < INTERDIT).all(), "affectation impossible"

    successeur = {i: j for i, j in zip(lignes, colonnes) if j < n}
    a_un_predecesseur = set(successeur.values())
    chaines = []
    for premier in sorted((i for i in range(n) if i not in a_un_predecesseur),
                          key=lambda i: debuts[i]):
        chaine = [premier]
        while chaine[-1] in successeur:
            chaine.append(successeur[chaine[-1]])
        chaines.append(chaine)
    return chaines


def trajet_a_vide(lat, lon):
    """Distance (km) et durée (min) d'un trajet à vide entre le dépôt et un terminus (P6)."""
    km = distance_km(config.DEPOT_LAT, config.DEPOT_LON, lat, lon) * config.FACTEUR_DETOUR
    return km, km / config.VITESSE_HAUT_LE_PIED_KMH * 60


def energie_prudente(km):
    """Énergie (kWh) consommée sur `km` kilomètres pendant un hiver rigoureux."""
    return km * config.CONSO_BASE_KWH_KM * (1 + config.MAJORATION_PRUDENTE)


def couper_si_trop_long(chaine, km, lat_dep, lon_dep, lat_arr, lon_arr):
    """Coupe une chaîne de courses tant qu'une partie dépasse l'autonomie d'une batterie.

    L'énergie d'une partie compte ses courses et ses deux trajets à vide (sortie du dépôt
    et retour). On coupe entre deux courses, à l'endroit qui équilibre le mieux l'énergie
    des deux parties. Renvoie la liste des parties (chacune est une liste d'indices).
    """
    autonomie = config.CAPACITE_BATTERIE_KWH * (config.NIVEAU_MAX - config.NIVEAU_MIN)

    def energie(partie):
        aller, _ = trajet_a_vide(lat_dep[partie[0]], lon_dep[partie[0]])
        retour, _ = trajet_a_vide(lat_arr[partie[-1]], lon_arr[partie[-1]])
        return energie_prudente(km[partie].sum() + aller + retour)

    if len(chaine) < 2 or energie(chaine) <= autonomie:
        return [chaine]
    coupure = min(range(1, len(chaine)),
                  key=lambda k: abs(energie(chaine[:k]) - energie(chaine[k:])))
    return (couper_si_trop_long(chaine[:coupure], km, lat_dep, lon_dep, lat_arr, lon_arr)
            + couper_si_trop_long(chaine[coupure:], km, lat_dep, lon_dep, lat_arr, lon_arr))


def habiller_ligne_jour(courses, attente_min=config.ATTENTE_MIN_TERMINUS,
                        attente_max=config.ATTENTE_MAX_TERMINUS):
    """Reconstitue les services et les bus d'une ligne pour un jour donné.

    courses : table des courses de cette ligne et de ce jour (voir extraire_gtfs.py).
    Renvoie (services, affectation) : la table des services et celle des courses.
    """
    courses = courses.sort_values("depart_min").reset_index(drop=True)
    dep = courses.depart_min.to_numpy()
    arr = courses.arrivee_min.to_numpy()
    term_dep = courses.terminus_depart.to_numpy()
    term_arr = courses.terminus_arrivee.to_numpy()

    # 1. Courses -> services.
    def courses_compatibles(i, j):
        attente = dep[j] - arr[i]
        return term_arr[i] == term_dep[j] and attente_min <= attente <= attente_max

    chaines = enchainer(dep, arr, courses_compatibles)
    km = courses.km.to_numpy()
    chaines = [partie for chaine in chaines
               for partie in couper_si_trop_long(chaine, km, courses.lat_depart.to_numpy(),
                                                 courses.lon_depart.to_numpy(),
                                                 courses.lat_arrivee.to_numpy(),
                                                 courses.lon_arrivee.to_numpy())]
    chaines.sort(key=lambda chaine: dep[chaine[0]])

    services = []
    courses["service"] = ""
    courses["ordre_dans_service"] = 0
    for numero, chaine in enumerate(chaines, start=1):
        premiere, derniere = courses.loc[chaine[0]], courses.loc[chaine[-1]]
        km_aller, min_aller = trajet_a_vide(premiere.lat_depart, premiere.lon_depart)
        km_retour, min_retour = trajet_a_vide(derniere.lat_arrivee, derniere.lon_arrivee)
        identifiant = f"{premiere.ligne}-{premiere.jour}-S{numero:02d}"
        courses.loc[chaine, "service"] = identifiant
        courses.loc[chaine, "ordre_dans_service"] = range(1, len(chaine) + 1)
        services.append({
            "jour": premiere.jour,
            "ligne": premiere.ligne,
            "service": identifiant,
            "sortie_depot_min": round(premiere.depart_min - min_aller, 1),
            "premier_depart_min": premiere.depart_min,
            "derniere_arrivee_min": derniere.arrivee_min,
            "rentree_depot_min": round(derniere.arrivee_min + min_retour, 1),
            "nb_courses": len(chaine),
            "km_commerciaux": round(courses.loc[chaine, "km"].sum(), 2),
            "km_a_vide": round(km_aller + km_retour, 2),
        })
    services = pd.DataFrame(services)

    # 2. Services -> bus.
    sortie = services.sortie_depot_min.to_numpy()
    rentree = services.rentree_depot_min.to_numpy()

    def services_compatibles(i, j):
        return sortie[j] - rentree[i] >= config.TEMPS_MIN_DEPOT

    services["bus"] = ""
    services["ordre_dans_bus"] = 0
    for numero, chaine in enumerate(enchainer(sortie, rentree, services_compatibles), start=1):
        identifiant = f"{services.loc[chaine[0], 'ligne']}-{services.loc[chaine[0], 'jour']}-B{numero:02d}"
        services.loc[chaine, "bus"] = identifiant
        services.loc[chaine, "ordre_dans_bus"] = range(1, len(chaine) + 1)

    courses = courses.merge(services[["service", "bus"]], on="service")
    return services, courses


def verifier(services, affectation, courses, attente_min=config.ATTENTE_MIN_TERMINUS):
    """Contrôle indépendant du résultat : toute erreur arrête le programme."""
    # Chaque course est affectée une et une seule fois.
    cle = ["jour", "trip_id"]
    assert len(affectation) == len(courses), "nombre de courses différent"
    assert not affectation.duplicated(cle).any(), "course affectée deux fois"
    assert set(map(tuple, affectation[cle].values)) == set(map(tuple, courses[cle].values))

    # Dans un service, deux courses successives s'enchaînent au même terminus.
    for _, s in affectation.sort_values("ordre_dans_service").groupby("service"):
        attente = s.depart_min.to_numpy()[1:] - s.arrivee_min.to_numpy()[:-1]
        assert (attente >= attente_min - 1e-9).all(), "attente trop courte au terminus"
        assert (s.terminus_depart.to_numpy()[1:] == s.terminus_arrivee.to_numpy()[:-1]).all()

    # Un bus ne fait jamais deux services en même temps.
    for _, b in services.sort_values("ordre_dans_bus").groupby("bus"):
        temps_au_depot = b.sortie_depot_min.to_numpy()[1:] - b.rentree_depot_min.to_numpy()[:-1]
        assert (temps_au_depot >= config.TEMPS_MIN_DEPOT - 1e-9).all(), "services superposés"


def bus_en_route_au_maximum(courses):
    """Borne inférieure de la flotte : nombre maximal de courses en cours au même instant."""
    evenements = sorted([(t, 1) for t in courses.depart_min] + [(t, -1) for t in courses.arrivee_min])
    en_cours = maximum = 0
    for _, variation in evenements:
        en_cours += variation
        maximum = max(maximum, en_cours)
    return maximum


def habiller(courses, **parametres):
    """Habillage de toutes les lignes et de tous les jours présents dans la table."""
    tous_services, toutes_affectations = [], []
    for _, groupe in courses.groupby(["jour", "ligne"]):
        services, affectation = habiller_ligne_jour(groupe, **parametres)
        tous_services.append(services)
        toutes_affectations.append(affectation)
    return pd.concat(tous_services, ignore_index=True), pd.concat(toutes_affectations, ignore_index=True)


def journees_des_bus(services):
    """Une ligne par bus : nombre de services, heures de première sortie et de dernière rentrée."""
    return (services.sort_values(["bus", "ordre_dans_bus"])
            .groupby(["jour", "ligne", "bus"])
            .agg(nb_services=("service", "size"),
                 services=("service", " ".join),
                 premiere_sortie_min=("sortie_depot_min", "min"),
                 derniere_rentree_min=("rentree_depot_min", "max"),
                 km_total=("km_commerciaux", "sum"),
                 km_a_vide=("km_a_vide", "sum"))
            .reset_index())


if __name__ == "__main__":
    courses = pd.read_csv(config.DOSSIER_PREPARE / "courses.csv", dtype={"jour": str, "ligne": str})
    courses = courses[courses.ligne.isin(config.LIGNES)]

    services, affectation = habiller(courses)
    verifier(services, affectation, courses)
    bus = journees_des_bus(services)
    bus["km_total"] = (bus.km_total + bus.km_a_vide).round(2)

    services.to_csv(config.DOSSIER_PREPARE / "services.csv", index=False)
    affectation.to_csv(config.DOSSIER_PREPARE / "affectation_courses.csv", index=False)
    bus.to_csv(config.DOSSIER_PREPARE / "journees_bus.csv", index=False)

    bilan = (bus.groupby(["jour", "ligne"]).size().unstack()
             .join(services.groupby(["jour", "ligne"]).size().unstack(), rsuffix=" services"))
    bornes = courses.groupby(["jour", "ligne"]).apply(bus_en_route_au_maximum).unstack()
    print("Bus utilisés (et nombre de services) par jour et par ligne :")
    print(bilan)
    print("\nBorne inférieure (courses simultanées au maximum) :")
    print(bornes)
