"""Extraction des courses des lignes étudiées à partir du GTFS d'Île-de-France Mobilités.

Le fichier GTFS couvre toute la région (plus de 550 000 courses). Ce script n'en garde
que les courses des lignes retenues, pour chaque jour de la semaine type, avec pour
chacune : ses heures de départ et d'arrivée, ses terminus et sa longueur en kilomètres.

Sortie : data/processed/courses.csv (une ligne par course et par jour).

Utilisation :
    python -m src.donnees.extraire_gtfs
"""

import zipfile

import numpy as np
import pandas as pd

from src import config


def lire_table(archive, nom, **options):
    """Lit un fichier texte du GTFS directement dans l'archive zip."""
    with archive.open(nom) as fichier:
        return pd.read_csv(fichier, dtype=str, **options)


def lire_par_blocs(archive, nom, taille, **options):
    """Lit un gros fichier du GTFS bloc par bloc, sans le charger en entier en mémoire."""
    with archive.open(nom) as fichier:
        yield from pd.read_csv(fichier, dtype=str, chunksize=taille, **options)


def heure_en_minutes(heure):
    """Convertit « HH:MM:SS » en minutes depuis minuit du jour de service.

    En GTFS, une course qui part après minuit appartient encore au jour de service
    de la veille : son heure dépasse alors 24:00 (par exemple « 25:10:00 »).
    """
    h, m, s = heure.split(":")
    return int(h) * 60 + int(m) + int(s) / 60


def services_actifs(calendrier, exceptions, jour):
    """Renvoie les identifiants de service qui circulent un jour donné (AAAAMMJJ)."""
    nom_jour = pd.Timestamp(jour).day_name().lower()  # « monday », « tuesday »...
    actifs = set(calendrier.loc[(calendrier.start_date <= jour)
                                & (calendrier.end_date >= jour)
                                & (calendrier[nom_jour] == "1"), "service_id"])
    ajouts = exceptions[(exceptions.date == jour) & (exceptions.exception_type == "1")]
    retraits = exceptions[(exceptions.date == jour) & (exceptions.exception_type == "2")]
    return (actifs | set(ajouts.service_id)) - set(retraits.service_id)


def distance_km(lat1, lon1, lat2, lon2):
    """Distance à vol d'oiseau entre deux points (formule de haversine), en km."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 6371 * 2 * np.arcsin(np.sqrt(a))


def longueur_des_traces(archive, traces_utiles):
    """Longueur en km de chaque tracé (shape), en suivant sa ligne brisée point par point."""
    morceaux = []
    for bloc in lire_par_blocs(archive, "shapes.txt", 1_000_000):
        morceaux.append(bloc[bloc.shape_id.isin(traces_utiles)])
    points = pd.concat(morceaux)
    points["shape_pt_sequence"] = points.shape_pt_sequence.astype(int)
    points[["lat", "lon"]] = points[["shape_pt_lat", "shape_pt_lon"]].astype(float)
    points = points.sort_values(["shape_id", "shape_pt_sequence"])

    longueurs = {}
    for trace, p in points.groupby("shape_id"):
        lat, lon = p.lat.to_numpy(), p.lon.to_numpy()
        longueurs[trace] = distance_km(lat[:-1], lon[:-1], lat[1:], lon[1:]).sum()
    return pd.Series(longueurs, name="km")


def extraire_courses(lignes, jours, chemin_gtfs=config.FICHIER_GTFS):
    """Construit la table des courses des lignes demandées, pour chaque jour demandé."""
    with zipfile.ZipFile(chemin_gtfs) as archive:
        lignes_gtfs = lire_table(archive, "routes.txt")
        courses_gtfs = lire_table(archive, "trips.txt")
        calendrier = lire_table(archive, "calendar.txt")
        exceptions = lire_table(archive, "calendar_dates.txt")
        arrets = lire_table(archive, "stops.txt")

        # 1. Lignes de bus retenues (route_type 3 = bus).
        retenues = lignes_gtfs[(lignes_gtfs.route_type == "3")
                               & lignes_gtfs.route_short_name.isin(lignes)]
        nom_ligne = retenues.set_index("route_id").route_short_name
        courses_gtfs = courses_gtfs[courses_gtfs.route_id.isin(retenues.route_id)]

        # 2. Horaires de passage de ces courses. Le fichier fait 1 Go : on le lit
        #    par blocs et on ne garde que les courses utiles.
        utiles = set(courses_gtfs.trip_id)
        morceaux = []
        colonnes = ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"]
        for bloc in lire_par_blocs(archive, "stop_times.txt", 2_000_000, usecols=colonnes):
            morceaux.append(bloc[bloc.trip_id.isin(utiles)])
        passages = pd.concat(morceaux)

        # 3. Longueur de chaque tracé.
        longueurs = longueur_des_traces(archive, set(courses_gtfs.shape_id))

    # Premier et dernier arrêt de chaque course.
    passages["stop_sequence"] = passages.stop_sequence.astype(int)
    passages = passages.sort_values(["trip_id", "stop_sequence"])
    extremites = passages.groupby("trip_id").agg(
        heure_depart=("departure_time", "first"),
        heure_arrivee=("arrival_time", "last"),
        arret_depart=("stop_id", "first"),
        arret_arrivee=("stop_id", "last"),
        nb_arrets=("stop_id", "size"),
    )
    extremites["depart_min"] = extremites.heure_depart.map(heure_en_minutes)
    extremites["arrivee_min"] = extremites.heure_arrivee.map(heure_en_minutes)

    # Un terminus peut avoir des quais différents à l'arrivée et au départ : on
    # compare donc les zones d'arrêt (parent_station), pas les quais eux-mêmes.
    arrets = arrets.set_index("stop_id")
    zone = arrets.parent_station.fillna(pd.Series(arrets.index, index=arrets.index))
    for cote in ("depart", "arrivee"):
        quai = extremites[f"arret_{cote}"]
        extremites[f"terminus_{cote}"] = quai.map(zone)
        extremites[f"nom_{cote}"] = quai.map(arrets.stop_name)
        extremites[f"lat_{cote}"] = quai.map(arrets.stop_lat).astype(float)
        extremites[f"lon_{cote}"] = quai.map(arrets.stop_lon).astype(float)

    # 4. Une ligne par course et par jour où elle circule.
    tables = []
    for jour in jours:
        actifs = services_actifs(calendrier, exceptions, jour)
        du_jour = courses_gtfs[courses_gtfs.service_id.isin(actifs)]
        table = du_jour[["trip_id", "route_id", "direction_id", "shape_id"]].copy()
        table.insert(0, "jour", jour)
        tables.append(table)
    courses = pd.concat(tables).join(extremites, on="trip_id")
    courses["ligne"] = courses.route_id.map(nom_ligne)
    courses["km"] = courses.shape_id.map(longueurs).round(3)

    colonnes_sortie = ["jour", "ligne", "trip_id", "direction_id",
                       "depart_min", "arrivee_min", "heure_depart", "heure_arrivee",
                       "terminus_depart", "nom_depart", "lat_depart", "lon_depart",
                       "terminus_arrivee", "nom_arrivee", "lat_arrivee", "lon_arrivee",
                       "km", "nb_arrets"]
    return courses[colonnes_sortie].sort_values(["jour", "ligne", "depart_min"]).reset_index(drop=True)


def controler(courses):
    """Contrôles simples : aucune valeur manquante, durées et longueurs plausibles."""
    assert not courses.isna().any().any(), "valeurs manquantes dans la table des courses"
    duree = courses.arrivee_min - courses.depart_min
    assert (duree > 0).all(), "course de durée nulle ou négative"
    vitesse = courses.km / (duree / 60)
    assert vitesse.between(5, 60).all(), "vitesse commerciale hors de 5-60 km/h"


if __name__ == "__main__":
    config.DOSSIER_PREPARE.mkdir(parents=True, exist_ok=True)
    courses = extraire_courses(config.LIGNES + config.LIGNES_EXTENSION, config.JOURS)
    controler(courses)
    sortie = config.DOSSIER_PREPARE / "courses.csv"
    courses.to_csv(sortie, index=False)
    print(f"{len(courses)} courses écrites dans {sortie}")
    print(courses.groupby(["ligne", "jour"]).size().unstack())
