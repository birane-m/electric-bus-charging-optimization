"""Préparation des données d'entrée du modèle d'optimisation, au pas de 15 minutes.

Ce script assemble les journées de bus (étape 1) et les prix de l'électricité en
trois tables prêtes pour le modèle :

    pas_de_temps.csv   les 672 quarts d'heure de la semaine, avec leur prix réel et
                       leur prix prévu (semaine précédente)
    services_bus.csv   chaque service de la semaine, avec son bus, ses quarts d'heure
                       de sortie et de rentrée, et l'énergie qu'il consomme
    presence_depot.csv une ligne par bus et par quart d'heure : 1 si le bus est au
                       dépôt pendant tout le quart d'heure (il peut alors charger)
    liaison_semaines.csv pour chaque bus, le bus dont il prend la place la semaine
                       suivante (report du niveau de batterie, D20)

Il relie aussi les journées entre elles : chaque matin, le premier service est confié
au bus rentré le plus tôt la veille (règle « premier rentré, premier ressorti », D17),
en tenant compte du passage du dimanche au lundi puisque la semaine se répète (D20).

Utilisation (après extraire_gtfs puis habillage) :
    python -m src.donnees.preparer_entrees
"""

import math

import pandas as pd

from src import config

DEBUT = pd.Timestamp(config.DEBUT_HORIZON)
PAS = config.DUREE_PAS_MIN


def minutes_depuis_debut(jour, minutes):
    """Convertit (jour de service, minutes depuis minuit de ce jour) en minutes depuis le début de l'horizon."""
    return (pd.Timestamp(jour) - DEBUT) / pd.Timedelta(minutes=1) + minutes


def prix_alignes(fichier, debut_semaine, debuts):
    """Prix d'une semaine de référence, alignés sur des quarts d'heure donnés.

    Chaque quart d'heure reçoit le prix du même jour de la semaine et de la même heure
    dans la semaine de référence (le lundi 23 novembre pour un lundi, etc.).
    """
    prix = pd.read_csv(fichier)
    prix["horodatage"] = pd.to_datetime(prix.horodatage, utc=True).dt.tz_convert("Europe/Paris").dt.tz_localize(None)
    prix = prix.set_index("horodatage").prix_eur_mwh
    reference = pd.Timestamp(debut_semaine)
    correspondance = [reference + pd.Timedelta(days=d.day_of_week, hours=d.hour, minutes=d.minute) for d in debuts]
    valeurs = prix.reindex(correspondance).to_numpy()
    assert not pd.isna(valeurs).any(), f"prix manquant dans {fichier}"
    return correspondance, valeurs


def table_des_pas():
    """Les 672 quarts d'heure de la semaine, avec le prix réel (semaine des prix, D14) et
    le prix prévu (semaine précédente, utilisée comme prévision dans l'étape 4)."""
    debuts = pd.date_range(DEBUT, periods=config.NB_PAS, freq=f"{PAS}min")
    correspondance, prix = prix_alignes(config.FICHIER_PRIX, config.DEBUT_SEMAINE_PRIX, debuts)
    _, prevision = prix_alignes(config.FICHIER_PRIX_PREVISION, config.DEBUT_SEMAINE_PREVISION, debuts)
    return pd.DataFrame({"pas": range(config.NB_PAS), "debut": debuts, "debut_prix": correspondance,
                         "prix_eur_mwh": prix, "prix_prevision_eur_mwh": prevision})


def affecter_bus_physiques(services, nb_passes_max=20):
    """Relie les journées : attribue chaque journée de bus à un bus physique de la flotte.

    Pour chaque ligne, on parcourt les journées dans l'ordre de leur première sortie et on
    confie chacune au bus présent au dépôt depuis le plus longtemps (rentré le plus tôt).
    Un bus physique supplémentaire n'est créé que si aucun bus n'est disponible.

    La semaine modélisée se répète (décision D20) : le lundi matin doit tenir compte des
    bus rentrés tard le dimanche soir. On recommence donc l'affectation en partant des
    heures de rentrée de la fin de semaine précédente, jusqu'à ce que les heures de
    disponibilité en début et en fin de semaine soient les mêmes.

    Un bus peut alors finir la semaine dans la situation d'un autre bus au début de la
    semaine (les rotations durent parfois plus d'une semaine). On renvoie donc aussi,
    pour chaque bus, le bus dont il prend la place la semaine suivante : c'est entre ces
    deux bus que le modèle reporte le niveau de batterie d'une semaine à l'autre.
    """
    services = services.copy()
    services["bus_physique"] = ""
    duree_semaine = config.NB_PAS * PAS
    suivant = {}
    for ligne, du_ligne in services.groupby("ligne"):
        journees = (du_ligne.groupby("bus")
                    .agg(sortie=("sortie_abs", "min"), rentree=("rentree_abs", "max"))
                    .sort_values("sortie"))
        depart = {}  # bus physique -> heure de dernière rentrée, la semaine précédente
        for _ in range(nb_passes_max):
            disponibles = dict(depart)
            affectation = {}
            for journee, j in journees.iterrows():
                candidats = [b for b, t in disponibles.items() if t + config.TEMPS_MIN_DEPOT <= j.sortie]
                if candidats:
                    choisi = min(candidats, key=lambda b: disponibles[b])
                else:
                    choisi = f"{ligne}-P{len(disponibles) + 1:02d}"
                disponibles[choisi] = j.rentree
                affectation[journee] = choisi
            fin = {b: t - duree_semaine for b, t in disponibles.items()}
            if sorted(fin.values()) == sorted(depart.values()):
                break
            depart = fin
        else:
            raise RuntimeError(f"affectation cyclique non stabilisée pour la ligne {ligne}")

        # Liaison d'une semaine à l'autre : le bus qui finit avec une disponibilité donnée
        # prend la place du bus qui commençait avec cette même disponibilité.
        debut_tries = sorted(depart, key=lambda b: (depart[b], b))
        fin_tries = sorted(fin, key=lambda b: (fin[b], b))
        suivant.update(dict(zip(fin_tries, debut_tries)))

        for journee, choisi in affectation.items():
            services.loc[services.bus == journee, "bus_physique"] = choisi
    return services, suivant


def preparer():
    services = pd.read_csv(config.DOSSIER_PREPARE / "services.csv", dtype={"jour": str, "ligne": str})
    services = services[services.ligne.isin(config.LIGNES)]

    # Heures absolues (minutes depuis le lundi 7 décembre à 3h) et quarts d'heure.
    services["sortie_abs"] = [minutes_depuis_debut(j, m) for j, m in zip(services.jour, services.sortie_depot_min)]
    services["rentree_abs"] = [minutes_depuis_debut(j, m) for j, m in zip(services.jour, services.rentree_depot_min)]
    assert services.sortie_abs.min() >= 0 and services.rentree_abs.max() <= config.NB_PAS * PAS, \
        "un service déborde de la semaine modélisée"

    # Le bus quitte le dépôt pendant le quart d'heure qui contient sa sortie, et n'y est
    # de nouveau disponible qu'au premier quart d'heure entier après sa rentrée.
    services["pas_sortie"] = (services.sortie_abs // PAS).astype(int)
    services["pas_rentree"] = services.rentree_abs.map(lambda t: math.ceil(t / PAS)).astype(int)

    services["km"] = services.km_commerciaux + services.km_a_vide
    services["energie_kwh"] = (services.km * config.CONSO_KWH_KM).round(2)

    services, suivant = affecter_bus_physiques(services)
    flotte = sorted(services.bus_physique.unique())
    liaison = pd.DataFrame({"bus_physique": flotte,
                            "bus_semaine_suivante": [suivant[b] for b in flotte]})

    # Présence au dépôt : 1 par défaut, 0 pendant chaque service.
    presence = pd.DataFrame(1, index=flotte, columns=range(config.NB_PAS))
    for s in services.itertuples():
        presence.loc[s.bus_physique, s.pas_sortie:s.pas_rentree - 1] = 0

    colonnes = ["bus_physique", "ligne", "jour", "service", "pas_sortie", "pas_rentree",
                "sortie_abs", "rentree_abs", "nb_courses", "km", "energie_kwh"]
    services_bus = services[colonnes].sort_values(["bus_physique", "pas_sortie"]).reset_index(drop=True)
    return table_des_pas(), services_bus, presence, liaison


def controler(pas, services_bus, presence, liaison):
    """Contrôles de cohérence, puis quelques indicateurs simples affichés à l'écran."""
    utilisable = config.CAPACITE_BATTERIE_KWH * (config.NIVEAU_MAX - config.NIVEAU_MIN)

    # Un bus ne fait jamais deux services qui se chevauchent.
    for _, s in services_bus.groupby("bus_physique"):
        assert (s.pas_sortie.to_numpy()[1:] >= s.pas_rentree.to_numpy()[:-1]).all(), "services superposés"

    # Chaque service tient dans la partie utilisable de la batterie.
    assert (services_bus.energie_kwh <= utilisable).all(), "un service dépasse la batterie utilisable"

    # Avant chaque service, le temps passé au dépôt suffit à recharger son énergie à
    # pleine puissance (condition nécessaire, pas suffisante : elle ignore les bornes partagées).
    # La fenêtre du premier service de la semaine commence à la dernière rentrée, la
    # semaine précédente, du bus dont celui-ci prend la place (voir affecter_bus_physiques).
    precedent = dict(zip(liaison.bus_semaine_suivante, liaison.bus_physique))
    derniere_rentree = services_bus.groupby("bus_physique").pas_rentree.max()
    serres = []
    for bus, s in services_bus.groupby("bus_physique"):
        rentrees = [derniere_rentree[precedent[bus]] - config.NB_PAS] + list(s.pas_rentree.to_numpy()[:-1])
        for debut_fenetre, service in zip(rentrees, s.itertuples()):
            heures = (service.pas_sortie - debut_fenetre) * PAS / 60
            if service.energie_kwh > heures * config.PUISSANCE_POINT_KW:
                serres.append(service.service)

    au_depot = presence.sum(axis=0)
    print(f"Flotte : {len(presence)} bus ({presence.index.str[:4].value_counts().to_dict()})")
    print(f"Énergie consommée sur la semaine : {services_bus.energie_kwh.sum():,.0f} kWh")
    print(f"Énergie maximale d'un service : {services_bus.energie_kwh.max():.0f} kWh (utilisable : {utilisable:.0f} kWh)")
    print(f"Bus au dépôt en même temps : jusqu'à {au_depot.max()} pour {config.NB_POINTS_CHARGE} points de charge")
    print(f"Services dont la fenêtre précédente est trop courte pour une recharge complète : {len(serres)} {serres}")
    print(f"Prix : de {pas.prix_eur_mwh.min():.0f} à {pas.prix_eur_mwh.max():.0f} €/MWh, moyenne {pas.prix_eur_mwh.mean():.0f} €/MWh")


if __name__ == "__main__":
    pas, services_bus, presence, liaison = preparer()
    controler(pas, services_bus, presence, liaison)
    liaison.to_csv(config.DOSSIER_PREPARE / "liaison_semaines.csv", index=False)
    pas.to_csv(config.DOSSIER_PREPARE / "pas_de_temps.csv", index=False)
    services_bus.to_csv(config.DOSSIER_PREPARE / "services_bus.csv", index=False)
    presence.to_csv(config.DOSSIER_PREPARE / "presence_depot.csv", index_label="bus_physique")
    print("Tables écrites dans", config.DOSSIER_PREPARE)
