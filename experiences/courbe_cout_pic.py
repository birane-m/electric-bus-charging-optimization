"""Courbe « coût minimal en fonction du pic autorisé » (méthode epsilon-contrainte, D19).

1. On cherche le plus petit pic possible (modèle qui minimise le pic).
2. On résout le modèle de coût pour plusieurs pics autorisés, de ce minimum à 2,1 MW.
3. On compare avec la recharge naïve.
4. On enregistre, pour les graphiques, la puissance du dépôt et le niveau des batteries
   de trois cas : recharge naïve, modèle sans limite de pic (2,1 MW), modèle avec un pic
   limité à config.PIC_ILLUSTRATION_KW.

Chaque solution est vérifiée par un contrôle indépendant des contraintes.
Résultats (experiences/resultats/) :
    courbe_cout_pic.csv      un point de la courbe par ligne, plus la recharge naïve
    profils_puissance.csv    puissance du dépôt par quart d'heure, pour les trois cas
    niveaux_<cas>.csv        niveau de batterie de chaque bus, pour les trois cas

Utilisation, depuis la racine du projet :
    python -m experiences.courbe_cout_pic
"""

import math
from pathlib import Path

import numpy as np
import pandas as pd

from src import config
from src.modele import modele, recharge_naive

DOSSIER_RESULTATS = Path(__file__).resolve().parent / "resultats"
NB_POINTS = 10


def main():
    d = modele.charger_donnees()

    # 1. Pic minimal.
    sol_pic = modele.resoudre(d, minimiser_pic=True)
    assert sol_pic.statut == "Optimal", f"pic minimal introuvable ({sol_pic.statut})"
    pic_min = sol_pic.puissance_depot.max()
    print(f"Pic minimal possible : {pic_min:,.0f} kW ({sol_pic.temps_s:.1f} s)")

    # 2. Pics autorisés : du minimum (arrondi au kW supérieur) jusqu'au raccordement.
    pics = np.linspace(math.ceil(pic_min), config.PUISSANCE_RACCORDEMENT_KW, NB_POINTS)
    lignes = []
    for p_max in pics:
        sol = modele.resoudre(d, p_max_kw=p_max)
        erreurs = modele.verifier(d, sol, p_max) if sol.statut == "Optimal" else ["pas de solution"]
        lignes.append({"pic_autorise_kw": round(p_max),
                       "pic_obtenu_kw": round(sol.puissance_depot.max()) if sol.statut == "Optimal" else None,
                       "cout_eur": round(sol.cout, 2),
                       "temps_s": round(sol.temps_s, 1),
                       "verification": "ok" if not erreurs else "; ".join(erreurs)})
        print(f"Pic autorisé {p_max:7,.0f} kW : coût {sol.cout:9,.0f} €  ({sol.temps_s:.1f} s, {lignes[-1]['verification']})")

    # 3. Recharge naïve.
    cout_naif, puissance_naive, _, niveaux_naifs = recharge_naive.simuler(d)
    print(f"Recharge naïve : coût {cout_naif:,.0f} €, pic {puissance_naive.max():,.0f} kW")
    lignes.append({"pic_autorise_kw": None, "pic_obtenu_kw": round(puissance_naive.max()),
                   "cout_eur": round(cout_naif, 2), "temps_s": None, "verification": "recharge naïve"})

    DOSSIER_RESULTATS.mkdir(exist_ok=True)
    pd.DataFrame(lignes).to_csv(DOSSIER_RESULTATS / "courbe_cout_pic.csv", index=False)

    # 4. Profils pour les graphiques.
    sol_libre = modele.resoudre(d, p_max_kw=config.PUISSANCE_RACCORDEMENT_KW)
    sol_limite = modele.resoudre(d, p_max_kw=config.PIC_ILLUSTRATION_KW)
    for sol, p_max in ((sol_libre, config.PUISSANCE_RACCORDEMENT_KW), (sol_limite, config.PIC_ILLUSTRATION_KW)):
        assert sol.statut == "Optimal" and not modele.verifier(d, sol, p_max)
    pas = pd.read_csv(config.DOSSIER_PREPARE / "pas_de_temps.csv")
    profils = pd.DataFrame({"pas": pas.pas, "debut": pas.debut, "prix_eur_mwh": pas.prix_eur_mwh,
                            "naive_kw": puissance_naive.round(2),
                            "optimise_kw": sol_libre.puissance_depot.to_numpy().round(2),
                            "optimise_pic_limite_kw": sol_limite.puissance_depot.to_numpy().round(2)})
    profils.to_csv(DOSSIER_RESULTATS / "profils_puissance.csv", index=False)
    niveaux_naifs.round(2).to_csv(DOSSIER_RESULTATS / "niveaux_naive.csv", index_label="bus_physique")
    sol_libre.niveau.round(2).to_csv(DOSSIER_RESULTATS / "niveaux_optimise.csv", index_label="bus_physique")
    sol_limite.niveau.round(2).to_csv(DOSSIER_RESULTATS / "niveaux_optimise_pic_limite.csv", index_label="bus_physique")
    print("Résultats écrits dans", DOSSIER_RESULTATS)


if __name__ == "__main__":
    main()
