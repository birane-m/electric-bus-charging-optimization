"""Éléments communs au modèle et aux expériences, indépendants du solveur.

    Donnees          données d'entrée du modèle (lues dans data/processed/)
    Solution         résultat d'une résolution
    verifier         contrôle indépendant d'une solution (recalcule chaque contrainte)
"""

import dataclasses
from dataclasses import dataclass

import numpy as np
import pandas as pd

from src import config

DUREE_PAS_H = config.DUREE_PAS_MIN / 60  # 0,25 h
S_MIN = config.CAPACITE_BATTERIE_KWH * config.NIVEAU_MIN
S_MAX = config.CAPACITE_BATTERIE_KWH * config.NIVEAU_MAX


@dataclass
class Donnees:
    """Données d'entrée du modèle, lues dans data/processed/."""
    bus: list               # identifiants des bus
    prix: np.ndarray        # prix de chaque quart d'heure, en €/kWh (taille T)
    presence: np.ndarray    # 1 si le bus est au dépôt (taille nb_bus x T)
    energie: np.ndarray     # énergie retirée au départ de chaque service (nb_bus x T)
    suivant: dict           # bus -> bus dont il prend la place la semaine suivante
    prix_prevision: np.ndarray = None  # prix prévus (semaine précédente), en €/kWh

    @property
    def nb_pas(self):
        return len(self.prix)


def charger_donnees(dossier=config.DOSSIER_PREPARE):
    """Lit les tables produites par src/donnees/preparer_entrees.py."""
    pas = pd.read_csv(dossier / "pas_de_temps.csv")
    services = pd.read_csv(dossier / "services_bus.csv")
    presence = pd.read_csv(dossier / "presence_depot.csv", index_col="bus_physique")
    liaison = pd.read_csv(dossier / "liaison_semaines.csv")

    bus = list(presence.index)
    rang = {b: i for i, b in enumerate(bus)}
    energie = np.zeros(presence.shape)
    for s in services.itertuples():
        energie[rang[s.bus_physique], s.pas_sortie] += s.energie_kwh

    return Donnees(bus=bus,
                   prix=pas.prix_eur_mwh.to_numpy() / 1000,  # €/MWh -> €/kWh
                   presence=presence.to_numpy(),
                   energie=energie,
                   suivant=dict(zip(liaison.bus_physique, liaison.bus_semaine_suivante)),
                   prix_prevision=(pas.prix_prevision_eur_mwh.to_numpy() / 1000
                                   if "prix_prevision_eur_mwh" in pas else None))


@dataclass
class Solution:
    statut: str
    cout: float               # coût de l'énergie sur la semaine, en €
    puissance: pd.DataFrame   # puissance de charge (kW), une ligne par bus, une colonne par pas
    niveau: pd.DataFrame      # énergie dans la batterie (kWh), colonnes 0 à T
    temps_s: float            # temps de résolution, en secondes

    @property
    def puissance_depot(self):
        """Puissance totale appelée par le dépôt à chaque quart d'heure (kW)."""
        return self.puissance.sum(axis=0)


def avec_majoration(d: Donnees, majoration):
    """Copie des données où la consommation est majorée de `majoration` (0,30 pour +30 %)
    au lieu de la majoration d'hiver du cas de base (15 %)."""
    facteur = (1 + majoration) / (1 + config.SUPPLEMENT_HIVER)
    return dataclasses.replace(d, energie=d.energie * facteur)


def verifier(d: Donnees, sol: Solution, p_max_kw, tolerance=1e-4, nb_points=config.NB_POINTS_CHARGE):
    """Contrôle indépendant d'une solution : recalcule chaque contrainte à partir des puissances.

    Ne fait pas confiance aux niveaux de batterie renvoyés par le solveur : il les
    recalcule lui-même en partant du niveau initial, puis vérifie toutes les règles.
    Renvoie la liste des contraintes violées (vide si la solution est correcte).
    """
    erreurs = []
    P = sol.puissance.to_numpy()
    if (P[d.presence == 0] > tolerance).any():
        erreurs.append("charge pendant qu'un bus n'est pas au dépôt")
    if (P > config.PUISSANCE_POINT_KW + tolerance).any():
        erreurs.append("puissance d'un point de charge dépassée")
    if ((P > tolerance).sum(axis=0) > nb_points).any():
        erreurs.append("plus de bus en charge que de points de charge")
    if (P.sum(axis=0) > p_max_kw + tolerance).any():
        erreurs.append("pic autorisé dépassé")

    niveau = np.zeros((len(d.bus), d.nb_pas + 1))
    niveau[:, 0] = sol.niveau[0].to_numpy()
    for t in range(d.nb_pas):
        niveau[:, t + 1] = niveau[:, t] + DUREE_PAS_H * P[:, t] - d.energie[:, t]
    if (niveau < S_MIN - tolerance).any() or (niveau > S_MAX + tolerance).any():
        erreurs.append("niveau de batterie hors des limites")
    rang = {b: i for i, b in enumerate(d.bus)}
    for b, b_suivant in d.suivant.items():
        if niveau[rang[b_suivant], 0] > niveau[rang[b], -1] + tolerance:
            erreurs.append(f"fin de semaine : {b} moins chargé que le niveau de départ de {b_suivant}")
            break
    return erreurs
