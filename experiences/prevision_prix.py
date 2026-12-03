"""Étape 4, analyse A : que vaut une bonne prévision des prix ? (horizon glissant)

Le responsable du dépôt ne connaît pas les prix de toute la semaine à l'avance. Chaque
jour vers 13 h, les prix du lendemain sont publiés (marché day-ahead). On simule donc
une replanification quotidienne :

    - au début de la semaine (lundi 3 h), puis chaque jour à 13 h, on résout le modèle
      sur le reste de la semaine, avec les vrais prix jusqu'au lendemain soir et une
      prévision au-delà ;
    - on applique les décisions jusqu'à la replanification suivante ;
    - à la fin, on paie les vrais prix.

Trois façons de planifier sont comparées, toutes avec les mêmes règles (bornes, pic de
2,1 MW, batteries) :

    information parfaite   tous les prix de la semaine connus d'avance (borne idéale)
    prévision              au-delà des prix publiés : prix de la semaine précédente
    sans prévision         au-delà des prix publiés : un prix constant (moyenne de la
                           semaine précédente), c'est-à-dire aucune idée de la forme

La différence entre « sans prévision » et « prévision » mesure ce que rapporte la
prévision ; celle entre « prévision » et « information parfaite », ce que coûte de ne
pas connaître l'avenir.

Résultats : experiences/resultats/prevision_prix.csv

Utilisation, depuis la racine du projet :
    python -m experiences.prevision_prix
"""

from pathlib import Path

import numpy as np
import pandas as pd

from src import config
from src.modele.commun import DUREE_PAS_H, S_MAX, S_MIN, Solution, charger_donnees, verifier

DOSSIER_RESULTATS = Path(__file__).resolve().parent / "resultats"
PAS_PAR_JOUR = 24 * 60 // config.DUREE_PAS_MIN  # 96


def instants_de_decision():
    """Quarts d'heure où l'on replanifie : lundi 3 h (début), puis chaque jour à 13 h.

    Renvoie une liste de couples (instant de décision, premier quart d'heure dont le prix
    n'est pas encore connu).
    """
    debut = pd.Timestamp(config.DEBUT_HORIZON)
    pas_de = lambda instant: int((instant - debut) / pd.Timedelta(minutes=config.DUREE_PAS_MIN))
    minuit = debut.normalize()
    instants = [(0, pas_de(minuit + pd.Timedelta(days=1)))]  # lundi 3 h : prix du lundi connus
    for jour in range(7):
        publication = minuit + pd.Timedelta(days=jour, hours=config.HEURE_PUBLICATION_PRIX)
        connu_jusqu_a = minuit + pd.Timedelta(days=jour + 2)  # fin du lendemain
        instants.append((pas_de(publication), min(pas_de(connu_jusqu_a), config.NB_PAS)))
    return instants


def horizon_glissant(d, prix_futurs, resoudre, p_max_kw=config.PUISSANCE_RACCORDEMENT_KW):
    """Simule la replanification quotidienne ; renvoie la Solution appliquée.

    prix_futurs : prix supposés pour les quarts d'heure dont le prix n'est pas encore
                  publié (€/kWh, un par quart d'heure).
    resoudre : fonction de résolution (modele.resoudre).
    """
    instants = instants_de_decision()
    puissance = np.zeros((len(d.bus), d.nb_pas))
    niveaux_reference = None
    temps_total = 0.0

    for k, (instant, inconnu_a_partir_de) in enumerate(instants):
        prix_plan = np.array(prix_futurs, dtype=float)
        prix_plan[:inconnu_a_partir_de] = d.prix[:inconnu_a_partir_de]  # prix déjà publiés

        if k == 0:
            sol = resoudre(d, p_max_kw, prix=prix_plan)
            niveaux_reference = sol.niveau[0].to_dict()
        else:
            # Niveau actuel de chaque bus, recalculé à partir des décisions déjà appliquées.
            niveau = np.array([niveaux_reference[b] for b in d.bus])
            for t in range(instant):
                niveau = niveau + DUREE_PAS_H * puissance[:, t] - d.energie[:, t]
            niveau = np.clip(niveau, S_MIN, S_MAX)  # écarts d'arrondi du solveur
            sol = resoudre(d, p_max_kw, prix=prix_plan, debut=instant,
                           niveaux_debut=dict(zip(d.bus, niveau)),
                           niveaux_reference=niveaux_reference)
        if sol.statut != "Optimal":
            raise RuntimeError(f"replanification impossible à l'instant {instant} ({sol.statut})")
        temps_total += sol.temps_s

        # On applique les décisions jusqu'à la replanification suivante.
        fin = instants[k + 1][0] if k + 1 < len(instants) else d.nb_pas
        puissance[:, instant:fin] = np.clip(sol.puissance.to_numpy()[:, instant:fin],
                                            0, config.PUISSANCE_POINT_KW)

    # Solution appliquée : niveaux recalculés depuis le niveau de début de semaine.
    niveaux = np.zeros((len(d.bus), d.nb_pas + 1))
    niveaux[:, 0] = [niveaux_reference[b] for b in d.bus]
    for t in range(d.nb_pas):
        niveaux[:, t + 1] = niveaux[:, t] + DUREE_PAS_H * puissance[:, t] - d.energie[:, t]
    cout = float((puissance * DUREE_PAS_H * d.prix).sum())
    return Solution("Optimal", cout, pd.DataFrame(puissance, index=d.bus),
                    pd.DataFrame(niveaux, index=d.bus), temps_total)


def comparer(d, resoudre):
    """Les trois façons de planifier ; renvoie la table des résultats."""
    p_max = config.PUISSANCE_RACCORDEMENT_KW
    cas = {
        "information parfaite": d.prix,
        "prévision (semaine précédente)": d.prix_prevision,
        "sans prévision (prix constant)": np.full(d.nb_pas, d.prix_prevision.mean()),
    }
    lignes = []
    for nom, prix_futurs in cas.items():
        if nom == "information parfaite":
            sol = resoudre(d, p_max)
        else:
            sol = horizon_glissant(d, prix_futurs, resoudre, p_max)
        erreurs = verifier(d, sol, p_max)
        lignes.append({"planification": nom, "cout_eur": round(sol.cout, 2),
                       "pic_kw": round(sol.puissance_depot.max()),
                       "prix_moyen_paye_eur_mwh": round(sol.cout / (sol.puissance.to_numpy().sum() * DUREE_PAS_H) * 1000, 1),
                       "temps_s": round(sol.temps_s, 1),
                       "verification": "ok" if not erreurs else "; ".join(erreurs)})
        print(f"{nom:32s} : {sol.cout:9,.0f} €  pic {sol.puissance_depot.max():6,.0f} kW  ({lignes[-1]['verification']})")
    return pd.DataFrame(lignes)


def main():
    from src.modele import modele, recharge_naive  # PuLP n'est nécessaire qu'ici

    d = charger_donnees()
    resultats = comparer(d, modele.resoudre)
    cout_naif, puissance_naive, _, _ = recharge_naive.simuler(d)
    print(f"{'recharge naïve':32s} : {cout_naif:9,.0f} €  pic {puissance_naive.max():6,.0f} kW")
    resultats.loc[len(resultats)] = {"planification": "recharge naïve", "cout_eur": round(cout_naif, 2),
                                     "pic_kw": round(puissance_naive.max()), "prix_moyen_paye_eur_mwh": None,
                                     "temps_s": None, "verification": "référence"}
    DOSSIER_RESULTATS.mkdir(exist_ok=True)
    resultats.to_csv(DOSSIER_RESULTATS / "prevision_prix.csv", index=False)
    print("Résultats écrits dans", DOSSIER_RESULTATS / "prevision_prix.csv")


if __name__ == "__main__":
    main()
