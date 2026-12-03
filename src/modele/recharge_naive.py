"""Recharge « naïve », référence de comparaison.

Chaque bus est branché à pleine puissance dès qu'il est au dépôt, jusqu'à ce que sa
batterie soit à 95 %. Aucune limite de bornes ni de pic n'est imposée : on mesure le
pic que cette pratique provoque. On simule trois semaines de suite pour que le niveau
des batteries en début de semaine soit stabilisé, et l'on garde la dernière.
"""

import numpy as np
import pandas as pd

from src import config
from src.modele.commun import DUREE_PAS_H, S_MAX, Donnees


def simuler(d: Donnees, nb_semaines=3):
    """Renvoie (coût en €, puissance du dépôt par quart d'heure en kW, puissance par bus,
    niveau de batterie par bus au début de chaque quart d'heure)."""
    rang = {b: i for i, b in enumerate(d.bus)}
    niveau = np.full(len(d.bus), S_MAX)
    for _ in range(nb_semaines):
        puissance = np.zeros((len(d.bus), d.nb_pas))
        niveaux = np.zeros((len(d.bus), d.nb_pas + 1))
        fin = np.zeros(len(d.bus))
        for i in range(len(d.bus)):
            n = niveau[i]
            for t in range(d.nb_pas):
                niveaux[i, t] = n
                if d.presence[i, t] == 1 and n < S_MAX:
                    kwh = min(config.PUISSANCE_POINT_KW * DUREE_PAS_H, S_MAX - n)
                    puissance[i, t] = kwh / DUREE_PAS_H
                    n += kwh
                n -= d.energie[i, t]
            niveaux[i, d.nb_pas] = n
            fin[i] = n
        # Report d'une semaine à l'autre, comme dans le modèle (D20).
        niveau = np.zeros(len(d.bus))
        for b, b_suivant in d.suivant.items():
            niveau[rang[b_suivant]] = fin[rang[b]]

    cout = float((puissance * DUREE_PAS_H * d.prix).sum())
    return (cout, puissance.sum(axis=0), pd.DataFrame(puissance, index=d.bus),
            pd.DataFrame(niveaux, index=d.bus))
