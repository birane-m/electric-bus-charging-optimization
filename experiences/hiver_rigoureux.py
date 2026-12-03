"""Étape 4, analyse B : que se passe-t-il pendant un hiver rigoureux ?

Le modèle est calculé avec une consommation de 1,0 kWh/km majorée de 15 % (D15). Un
hiver plus froid augmente le chauffage : on étudie une majoration de 30 % (D22).

Trois questions :

1. Robustesse du planning normal : on applique le planning optimal calculé avec +15 %,
   mais les bus consomment +30 %. Combien de bus passent sous la réserve de 20 %, ou
   tombent en panne (batterie vide) ? On compare avec la recharge naïve, qui recharge
   chaque bus au maximum dès son retour et s'adapte donc d'elle-même.
2. Limite du dépôt : en replanifiant avec la bonne consommation, jusqu'à quelle
   majoration le modèle trouve-t-il encore une solution ? Au-delà, au moins un service
   demande plus d'énergie qu'une batterie ne peut en fournir, ou les nuits sont trop
   courtes pour recharger.
3. Planning prudent (D25) : on planifie en supposant +30 % par précaution. Aucun bus ne
   tombe en panne même si l'hiver est rigoureux ; on mesure ce que coûte cette sécurité
   par rapport au planning normal.

Résultats (experiences/resultats/) :
    hiver_robustesse.csv     niveau minimal de chaque bus avec le planning normal à +30 %
    hiver_majorations.csv    pour chaque majoration testée : solution trouvée ou non, coût
    hiver_prudence.csv       planning normal et planning prudent, coût et robustesse

Utilisation, depuis la racine du projet :
    python -m experiences.hiver_rigoureux
"""

import dataclasses
from pathlib import Path

import numpy as np
import pandas as pd

from src import config
from src.modele.commun import DUREE_PAS_H, S_MAX, S_MIN, charger_donnees

DOSSIER_RESULTATS = Path(__file__).resolve().parent / "resultats"
MAJORATION_HIVER_RIGOUREUX = 0.30
MAJORATIONS_TESTEES = [0.15, 0.20, 0.25, 0.30, 0.35, 0.40]


def avec_majoration(d, majoration):
    """Copie des données où la consommation est majorée de `majoration` (au lieu de 15 %)."""
    facteur = (1 + majoration) / (1 + config.SUPPLEMENT_HIVER)
    return dataclasses.replace(d, energie=d.energie * facteur)


def simuler_niveaux(d, puissance, niveaux_depart):
    """Niveau de chaque bus au fil de la semaine, sans limite basse (pour voir les pannes)."""
    niveaux = np.zeros((len(d.bus), d.nb_pas + 1))
    niveaux[:, 0] = niveaux_depart
    for t in range(d.nb_pas):
        # Une batterie ne peut pas dépasser son maximum : l'énergie en trop n'est pas stockée.
        niveaux[:, t + 1] = np.minimum(niveaux[:, t] + DUREE_PAS_H * puissance[:, t], S_MAX) - d.energie[:, t]
    return niveaux


def robustesse(d, resoudre):
    """Question 1 : le planning normal appliqué pendant un hiver rigoureux."""
    from src.modele import recharge_naive

    sol = resoudre(d, config.PUISSANCE_RACCORDEMENT_KW)
    assert sol.statut == "Optimal"
    froid = avec_majoration(d, MAJORATION_HIVER_RIGOUREUX)
    niveaux_modele = simuler_niveaux(froid, sol.puissance.to_numpy(), sol.niveau[0].to_numpy())
    _, _, _, niveaux_naifs = recharge_naive.simuler(froid)  # la recharge naïve s'adapte

    minimum = pd.DataFrame({"bus_physique": d.bus,
                            "modele_niveau_min_pct": (niveaux_modele.min(axis=1) / config.CAPACITE_BATTERIE_KWH * 100).round(1),
                            "naive_niveau_min_pct": (niveaux_naifs.min(axis=1).to_numpy() / config.CAPACITE_BATTERIE_KWH * 100).round(1)})
    reserve_pct = config.NIVEAU_MIN * 100
    print(f"Hiver rigoureux (+{MAJORATION_HIVER_RIGOUREUX:.0%}) avec les plannings prévus pour +{config.SUPPLEMENT_HIVER:.0%} :")
    for nom, colonne in (("planning du modèle", "modele_niveau_min_pct"), ("recharge naïve", "naive_niveau_min_pct")):
        sous_reserve = int((minimum[colonne] < reserve_pct - 1e-6).sum())
        en_panne = int((minimum[colonne] < 0).sum())
        print(f"  {nom:18s} : {sous_reserve:2d} bus sous la réserve de 20 %, {en_panne:2d} en panne,"
              f" niveau le plus bas {minimum[colonne].min():.0f} %")
    return minimum


def services_trop_longs(d, majoration):
    """Services qui, à cette majoration, demandent plus que la partie utilisable de la batterie."""
    utilisable = S_MAX - S_MIN
    energie = avec_majoration(d, majoration).energie
    return int((energie > utilisable + 1e-6).sum())


def limite(d, resoudre):
    """Question 2 : solution trouvée ou non pour chaque majoration, puis recherche du seuil."""
    lignes = []

    def tester(majoration):
        sol = resoudre(avec_majoration(d, majoration), config.PUISSANCE_RACCORDEMENT_KW)
        ligne = {"majoration_pct": round(majoration * 100, 1),
                 "conso_kwh_km": round(config.CONSO_BASE_KWH_KM * (1 + majoration), 3),
                 "solution": sol.statut == "Optimal",
                 "cout_eur": round(sol.cout, 2) if sol.statut == "Optimal" else None,
                 "services_trop_longs": services_trop_longs(d, majoration),
                 "temps_s": round(sol.temps_s, 1)}
        lignes.append(ligne)
        etat = f"coût {ligne['cout_eur']:,.0f} €" if ligne["solution"] else "pas de solution"
        print(f"  majoration {majoration:5.1%} ({ligne['conso_kwh_km']} kWh/km) : {etat}"
              f" ; services trop longs pour une batterie : {ligne['services_trop_longs']}")
        return ligne["solution"]

    print("Limite du dépôt, en replanifiant avec la bonne consommation :")
    resultats = {m: tester(m) for m in MAJORATIONS_TESTEES}

    # Recherche par dichotomie du seuil, à 0,5 point près, entre la dernière majoration
    # avec solution et la première sans.
    possibles = [m for m, ok in resultats.items() if ok]
    impossibles = [m for m, ok in resultats.items() if not ok]
    if possibles and impossibles and max(possibles) < min(impossibles):
        bas, haut = max(possibles), min(impossibles)
        while haut - bas > 0.005:
            milieu = (bas + haut) / 2
            if tester(milieu):
                bas = milieu
            else:
                haut = milieu
        print(f"Seuil : le dépôt tient jusqu'à environ +{bas:.1%} de consommation "
              f"({config.CONSO_BASE_KWH_KM * (1 + bas):.2f} kWh/km).")
    return pd.DataFrame(lignes).sort_values("majoration_pct")


def prudence(d, resoudre):
    """Question 3 : planning calculé avec +30 %, comparé au planning normal.

    Chaque planning est ensuite soumis aux deux météos (consommation normale et hiver
    rigoureux). Le coût indiqué est celui de l'énergie achetée selon le planning.
    """
    froid = avec_majoration(d, MAJORATION_HIVER_RIGOUREUX)
    plannings = {"planning normal (+15 %)": resoudre(d, config.PUISSANCE_RACCORDEMENT_KW),
                 "planning prudent (+30 %)": resoudre(froid, config.PUISSANCE_RACCORDEMENT_KW)}
    lignes = []
    print("Planning prudent :")
    for nom, sol in plannings.items():
        if sol.statut != "Optimal":
            print(f"  {nom} : pas de solution ({sol.statut})")
            continue
        ligne = {"planning": nom, "cout_eur": round(sol.cout, 2),
                 "energie_achetee_kwh": round(sol.puissance.to_numpy().sum() * DUREE_PAS_H),
                 "pic_kw": round(sol.puissance_depot.max())}
        for meteo, donnees in (("normal", d), ("hiver_rigoureux", froid)):
            niveaux = simuler_niveaux(donnees, sol.puissance.to_numpy(), sol.niveau[0].to_numpy())
            ligne[f"bus_en_panne_{meteo}"] = int((niveaux.min(axis=1) < 0).sum())
            ligne[f"bus_sous_reserve_{meteo}"] = int((niveaux.min(axis=1) < S_MIN - 1e-6).sum())
        lignes.append(ligne)
        print(f"  {nom:26s} : {sol.cout:7,.0f} €, pannes si hiver normal {ligne['bus_en_panne_normal']},"
              f" si hiver rigoureux {ligne['bus_en_panne_hiver_rigoureux']}")
    if len(lignes) == 2:
        surcout = lignes[1]["cout_eur"] - lignes[0]["cout_eur"]
        print(f"  Prix de la sécurité : {surcout:,.0f} € par semaine ({surcout / lignes[0]['cout_eur']:.1%})")
    return pd.DataFrame(lignes)


def main():
    from src.modele import modele  # PuLP n'est nécessaire qu'ici

    d = charger_donnees()
    minimum = robustesse(d, modele.resoudre)
    majorations = limite(d, modele.resoudre)
    prudent = prudence(d, modele.resoudre)
    DOSSIER_RESULTATS.mkdir(exist_ok=True)
    prudent.to_csv(DOSSIER_RESULTATS / "hiver_prudence.csv", index=False)
    minimum.to_csv(DOSSIER_RESULTATS / "hiver_robustesse.csv", index=False)
    majorations.to_csv(DOSSIER_RESULTATS / "hiver_majorations.csv", index=False)
    print("Résultats écrits dans", DOSSIER_RESULTATS)


if __name__ == "__main__":
    main()
