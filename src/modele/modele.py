"""Modèle de planification de la recharge (PLNE), écrit avec PuLP.

Décisions, pour chaque bus b et chaque quart d'heure t où le bus est au dépôt :
    x[b, t] = 1 si le bus est branché, 0 sinon            (binaire)
    p[b, t] = puissance de charge, en kW                   (entre 0 et 50 kW)
Variable d'état :
    s[b, t] = énergie dans la batterie au début du quart d'heure t, en kWh

Objectif : minimiser le coût de l'énergie achetée, somme de prix x énergie.

Contraintes :
    (1) p[b, t] <= 50 x[b, t]                     on ne charge que si l'on est branché
    (2) 20 % x 460 <= s[b, t] <= 95 % x 460       limites de la batterie
    (3) s[b, t+1] = s[b, t] + 0,25 p[b, t] - e[b, t]
                                                  bilan d'énergie (0,25 h par quart d'heure ;
                                                  e = énergie d'un service, retirée au départ)
    (4) somme des x[b, t] sur b <= 42             nombre de points de charge
    (5) somme des p[b, t] sur b <= P_max          pic autorisé (au plus 2,1 MW)
    (6) s[suivant(b), 0] <= s[b, 672]             la semaine se répète (D20) : chaque bus
                                                  finit au moins aussi chargé que le bus
                                                  dont il prend la place la semaine suivante

Le pic est traité par la méthode epsilon-contrainte (D19) : on résout pour plusieurs
valeurs de P_max et on obtient la courbe « coût minimal en fonction du pic autorisé ».
"""

import numpy as np
import pandas as pd
import pulp

from src import config
from src.modele.commun import DUREE_PAS_H, S_MAX, S_MIN, Donnees, Solution, charger_donnees, verifier

# --- Compatibilité entre versions de PuLP -------------------------------------
# PuLP 4 (2026) a changé la façon de créer les variables et ce que renvoie solve().
# Ces deux petites fonctions permettent au code de marcher avec PuLP 4 comme avec 2 et 3.

def nouvelle_variable(modele, nom, bas=None, haut=None, binaire=False):
    """Crée une variable du modèle (prob.add_variable en PuLP 4, LpVariable avant)."""
    categorie = "Binary" if binaire else "Continuous"
    if hasattr(modele, "add_variable"):
        return modele.add_variable(nom, lowBound=bas, upBound=haut, cat=categorie)
    return pulp.LpVariable(nom, lowBound=bas, upBound=haut, cat=categorie)


def lancer_resolution(modele, solveur_choisi):
    """Résout le modèle ; renvoie (statut, temps en secondes).

    Le statut vaut « Optimal » si l'optimum est prouvé, « Faisable » si le temps limite
    est atteint avec une solution (sans preuve d'optimalité), sinon le statut du solveur.
    """
    resultat = modele.solve(solveur_choisi)
    if hasattr(resultat, "status_str"):          # PuLP 4 : objet de statistiques
        statut = resultat.status_str
        if statut != "Optimal" and getattr(resultat, "has_solution", False):
            statut = "Faisable"
        return statut, resultat.time
    return pulp.LpStatus[resultat], modele.solutionTime  # PuLP 2 et 3 : entier


def construire(d: Donnees, p_max_kw=config.PUISSANCE_RACCORDEMENT_KW, minimiser_pic=False,
               prix=None, debut=0, niveaux_debut=None, niveaux_reference=None,
               nb_points=config.NB_POINTS_CHARGE):
    """Construit le PLNE.

    p_max_kw : pic autorisé (contrainte 5).
    minimiser_pic : si vrai, on cherche le plus petit pic possible au lieu du coût minimal
                    (sert à trouver le point de départ de la courbe coût / pic).

    Paramètres pour replanifier en cours de semaine (horizon glissant) :
    prix : prix utilisés pour planifier (€/kWh, un par quart d'heure) ; par défaut les
           vrais prix. Sert à planifier avec une prévision.
    debut : premier quart d'heure à planifier ; avant, les décisions sont déjà prises.
    niveaux_debut : niveau de chaque bus au quart d'heure debut (obligatoire si debut > 0).
    niveaux_reference : niveau de chaque bus en début de semaine, déjà fixé ; la
                        contrainte (6) s'applique alors à ces valeurs.
    nb_points : nombre de points de charge en service (contrainte 4), par exemple moins
                de 42 si des bornes sont en panne.
    """
    T = d.nb_pas
    prix = d.prix if prix is None else prix
    # On ne crée x et p que pour les quarts d'heure où le bus est au dépôt (contrainte de présence).
    cles = [(b, t) for i, b in enumerate(d.bus) for t in range(debut, T) if d.presence[i, t] == 1]

    modele = pulp.LpProblem("recharge_bus", pulp.LpMinimize)
    # Les variables sont nommées par leur numéro (x_0, x_1...) pour éviter les caractères
    # spéciaux des identifiants de bus dans les noms.
    x = {k: nouvelle_variable(modele, f"x_{i}", binaire=True) for i, k in enumerate(cles)}
    p = {k: nouvelle_variable(modele, f"p_{i}", 0, config.PUISSANCE_POINT_KW) for i, k in enumerate(cles)}
    etats = [(b, t) for b in d.bus for t in range(debut, T + 1)]
    s = {k: nouvelle_variable(modele, f"s_{i}", S_MIN, S_MAX) for i, k in enumerate(etats)}  # contrainte (2)

    if minimiser_pic:
        pic = nouvelle_variable(modele, "pic", 0)
        modele += pic
    else:
        modele += pulp.lpSum(prix[t] * DUREE_PAS_H * p[b, t] for (b, t) in cles)

    # Niveaux déjà connus si l'on replanifie en cours de semaine.
    if debut > 0:
        for b in d.bus:
            modele += s[b, debut] == niveaux_debut[b]

    # (1) on ne charge que si l'on est branché
    for (b, t) in cles:
        modele += p[b, t] <= config.PUISSANCE_POINT_KW * x[b, t]

    # (3) bilan d'énergie
    cles_set = set(cles)
    for i, b in enumerate(d.bus):
        for t in range(debut, T):
            recharge = DUREE_PAS_H * p[b, t] if (b, t) in cles_set else 0
            modele += s[b, t + 1] == s[b, t] + recharge - d.energie[i, t]

    # (4) et (5) : limites du dépôt à chaque quart d'heure
    par_pas = {}
    for (b, t) in cles:
        par_pas.setdefault(t, []).append(b)
    for t, presents in par_pas.items():
        modele += pulp.lpSum(x[b, t] for b in presents) <= nb_points
        modele += pulp.lpSum(p[b, t] for b in presents) <= p_max_kw
        if minimiser_pic:
            modele += pulp.lpSum(p[b, t] for b in presents) <= pic

    # (6) la semaine se répète
    for b, b_suivant in d.suivant.items():
        depart_suivant = s[b_suivant, 0] if niveaux_reference is None else niveaux_reference[b_suivant]
        modele += depart_suivant <= s[b, T]

    return modele, x, p, s, cles


def solveur(limite_temps_s=config.LIMITE_TEMPS_S):
    """Solveur choisi dans config.py : HiGHS par défaut, CPLEX_CMD possible.

    L'écart relatif accepté avec l'optimum est celui de HiGHS par défaut (0,01 %).
    """
    return getattr(pulp, config.SOLVEUR)(msg=False, timeLimit=limite_temps_s)


def resoudre(d: Donnees, p_max_kw=config.PUISSANCE_RACCORDEMENT_KW, minimiser_pic=False,
             prix=None, debut=0, niveaux_debut=None, niveaux_reference=None,
             nb_points=config.NB_POINTS_CHARGE, limite_temps_s=config.LIMITE_TEMPS_S):
    """Construit et résout le modèle ; renvoie une Solution (vide si pas de solution).

    Les paramètres sont ceux de construire(). Si debut > 0, la puissance avant debut vaut
    0 et le niveau avant debut est inconnu (NaN) : ce sont des décisions déjà prises.
    Le coût renvoyé est toujours calculé avec les vrais prix. Le statut « Faisable »
    signale une solution trouvée dans le temps limite, sans preuve d'optimalité.
    """
    modele, x, p, s, cles = construire(d, p_max_kw, minimiser_pic, prix, debut,
                                       niveaux_debut, niveaux_reference, nb_points)
    statut, temps = lancer_resolution(modele, solveur(limite_temps_s))
    if statut not in ("Optimal", "Faisable"):
        return Solution(statut, float("nan"), None, None, temps)

    T = d.nb_pas
    rang = {b: i for i, b in enumerate(d.bus)}
    valeurs = np.zeros((len(d.bus), T))
    for (b, t) in cles:
        valeurs[rang[b], t] = pulp.value(p[b, t]) or 0.0
    puissance = pd.DataFrame(valeurs, index=d.bus, columns=range(T))
    niveau = pd.DataFrame([[pulp.value(s[b, t]) if t >= debut else np.nan for t in range(T + 1)]
                           for b in d.bus], index=d.bus, columns=range(T + 1))
    cout = float((puissance.to_numpy() * DUREE_PAS_H * d.prix).sum())
    return Solution(statut, cout, puissance, niveau, temps)


if __name__ == "__main__":
    d = charger_donnees()
    sol = resoudre(d)
    print(f"Statut : {sol.statut}, temps : {sol.temps_s:.1f} s")
    if sol.statut == "Optimal":
        print(f"Coût de l'énergie sur la semaine : {sol.cout:,.0f} €")
        print(f"Pic de puissance : {sol.puissance_depot.max():,.0f} kW")
        erreurs = verifier(d, sol, config.PUISSANCE_RACCORDEMENT_KW)
        print("Vérification :", "aucune erreur" if not erreurs else erreurs)
