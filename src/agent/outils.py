"""Outils de l'assistant : les seules actions que l'agent peut demander.

Chaque outil lance le modèle d'optimisation (ou lit son résultat) et renvoie un petit
dictionnaire de chiffres. Ces fonctions marchent sans aucune IA : on peut les appeler
et les tester directement. L'agent (agent.py) ne fait que choisir l'outil et ses
paramètres ; tous les chiffres qu'il cite doivent venir de ces résultats.

    situation_de_reference()    planning normal : coût, pic, bus, énergie
    simuler_scenario(...)       prises en panne, pic réduit, hiver rigoureux, combinables
    detail_bus(bus, nuit)       recharges et niveaux de batterie d'un bus (une nuit ou la semaine)

Les paramètres reçus de l'agent sont contrôlés (types et bornes) avant tout calcul.
"""

import numpy as np
import pandas as pd

from src import config
from src.modele.commun import DUREE_PAS_H, avec_majoration, charger_donnees, verifier

MAJORATION_NORMALE_PCT = round(config.SUPPLEMENT_HIVER * 100)  # 15 %
MAJORATION_MAX_PCT = 40
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
DEBUT_NUIT_H, FIN_NUIT_H = 18, 12  # une « nuit » va de 18 h au lendemain midi


class ParametreInvalide(ValueError):
    """Paramètre refusé : le message est renvoyé à l'agent pour qu'il corrige sa demande."""


class Outils:
    """Regroupe les données, le solveur et la dernière solution calculée.

    resoudre : fonction de résolution ; par défaut modele.resoudre (PuLP). On peut en
               passer une autre, par exemple pour les tests.
    """

    def __init__(self, resoudre=None):
        if resoudre is None:
            from src.modele import modele  # PuLP n'est importé que si besoin
            resoudre = modele.resoudre
        self.resoudre = resoudre
        self.donnees = charger_donnees()
        self.debuts = pd.read_csv(config.DOSSIER_PREPARE / "pas_de_temps.csv", parse_dates=["debut"]).debut
        self.reference = None          # (Solution, résumé) du planning normal
        self.derniere = None           # (Solution, données, nom du scénario) du dernier calcul

    # --- Outil 1 ---------------------------------------------------------------

    def situation_de_reference(self):
        """Planning normal : consommation habituelle, 42 prises, pic jusqu'à 2,1 MW."""
        if self.reference is None:
            sol = self.resoudre(self.donnees, config.PUISSANCE_RACCORDEMENT_KW,
                                limite_temps_s=config.LIMITE_TEMPS_AGENT_S)
            if sol.statut not in ("Optimal", "Faisable"):
                raise RuntimeError(f"le planning de référence n'a pas de solution ({sol.statut})")
            self.reference = (sol, self._resume(sol, self.donnees, config.PUISSANCE_RACCORDEMENT_KW,
                                                config.NB_POINTS_CHARGE, MAJORATION_NORMALE_PCT))
        self.derniere = (self.reference[0], self.donnees, "référence")
        return dict(self.reference[1])

    # --- Outil 2 ---------------------------------------------------------------

    def simuler_scenario(self, prises_hors_service=0, pic_max_kw=None, reduction_pic_pct=None,
                         majoration_consommation_pct=MAJORATION_NORMALE_PCT):
        """Recalcule le planning optimal dans un scénario et le compare à la référence."""
        prises = self._entier(prises_hors_service, "prises_hors_service", 0, config.NB_POINTS_CHARGE - 1)
        majoration = self._nombre(majoration_consommation_pct, "majoration_consommation_pct",
                                  0, MAJORATION_MAX_PCT)
        if pic_max_kw is not None and reduction_pic_pct is not None:
            raise ParametreInvalide("donner soit pic_max_kw, soit reduction_pic_pct, pas les deux")
        if reduction_pic_pct is not None:
            reduction = self._nombre(reduction_pic_pct, "reduction_pic_pct", 0, 90)
            pic = config.PUISSANCE_RACCORDEMENT_KW * (1 - reduction / 100)
        elif pic_max_kw is not None:
            pic = self._nombre(pic_max_kw, "pic_max_kw", 100, config.PUISSANCE_RACCORDEMENT_KW)
        else:
            pic = config.PUISSANCE_RACCORDEMENT_KW

        reference = self.situation_de_reference()
        donnees = avec_majoration(self.donnees, majoration / 100)
        nb_points = config.NB_POINTS_CHARGE - prises
        sol = self.resoudre(donnees, pic, nb_points=nb_points, limite_temps_s=config.LIMITE_TEMPS_AGENT_S)
        scenario = {"prises_en_service": nb_points, "pic_autorise_kw": round(pic),
                    "majoration_consommation_pct": majoration}

        if sol.statut not in ("Optimal", "Faisable"):
            if sol.statut == "Infeasible" or "nfeasible" in sol.statut:
                explication = self._diagnostic(donnees, pic, nb_points)
            else:
                explication = (f"aucune solution trouvée en {config.LIMITE_TEMPS_AGENT_S} secondes "
                               f"(statut du solveur : {sol.statut}) : le scénario est peut-être impossible.")
            return {"scenario": scenario, "faisable": False, "explication": explication}

        resume = self._resume(sol, donnees, pic, nb_points, majoration)
        self.derniere = (sol, donnees, "dernier scénario")
        ecart = resume["cout_energie_eur"] - reference["cout_energie_eur"]
        return {"scenario": scenario, "faisable": True, **resume,
                "ecart_cout_vs_reference_eur": round(ecart),
                "ecart_cout_vs_reference_pct": round(100 * ecart / reference["cout_energie_eur"], 1),
                "cout_reference_eur": reference["cout_energie_eur"],
                "pic_atteint_reference_kw": reference["pic_atteint_kw"]}

    # --- Outil 3 ---------------------------------------------------------------

    def detail_bus(self, bus, nuit=None):
        """Recharges et niveaux de batterie d'un bus, dans le dernier planning calculé.

        nuit : jour où commence la nuit (« lundi » pour la nuit de lundi à mardi). Si elle
               est donnée, on ne renvoie que cette nuit : la liste est courte, et un petit
               modèle de langage n'a plus à trier lui-même les horaires de la semaine.
        """
        if self.derniere is None:
            self.situation_de_reference()
        sol, donnees, nom = self.derniere
        if bus not in donnees.bus:
            exemples = ", ".join(donnees.bus[:3])
            raise ParametreInvalide(f"bus inconnu : {bus!r} (exemples : {exemples})")
        i = donnees.bus.index(bus)
        puissance = sol.puissance.loc[bus].to_numpy()
        niveau = sol.niveau.loc[bus].to_numpy()
        garder, periode = self._fenetre_nuit(nuit)

        # Périodes de recharge : quarts d'heure consécutifs où le bus charge.
        recharges, debut = [], None
        for t in range(donnees.nb_pas + 1):
            charge = t < donnees.nb_pas and puissance[t] > 1e-3
            if charge and debut is None:
                debut = t
            if not charge and debut is not None:
                if garder[debut]:
                    energie = puissance[debut:t].sum() * DUREE_PAS_H
                    recharges.append({"debut": self._heure(debut), "fin": self._heure(t),
                                      "energie_kwh": round(energie)})
                debut = None

        departs = [{"depart": self._heure(t),
                    "niveau_au_depart_pct": round(100 * niveau[t] / config.CAPACITE_BATTERIE_KWH),
                    "energie_du_service_kwh": round(donnees.energie[i, t])}
                   for t in np.flatnonzero(donnees.energie[i] > 0) if garder[t]]
        resultat = {"bus": bus, "planning": nom, "periode": periode,
                    "recharges": recharges, "departs": departs,
                    "energie_rechargee_kwh": round(puissance[garder].sum() * DUREE_PAS_H)}
        if nuit is None:
            resultat["niveau_min_pct"] = round(100 * np.nanmin(niveau) / config.CAPACITE_BATTERIE_KWH)
        return resultat

    # --- Outils internes ------------------------------------------------------

    def _resume(self, sol, donnees, pic, nb_points, majoration):
        """Chiffres clés d'une solution, après contrôle indépendant de ses contraintes."""
        erreurs = verifier(donnees, sol, pic, nb_points=nb_points)
        if erreurs:
            raise RuntimeError(f"solution incorrecte : {erreurs}")
        puissance = sol.puissance.to_numpy()
        energie = puissance.sum() * DUREE_PAS_H
        departs = donnees.energie > 0
        niveaux_depart = sol.niveau.to_numpy()[:, :-1][departs] / config.CAPACITE_BATTERIE_KWH * 100
        return {"solution_optimale": sol.statut == "Optimal",
                "cout_energie_eur": round(sol.cout),
                "pic_atteint_kw": round(puissance.sum(axis=0).max()),
                "energie_achetee_kwh": round(energie),
                "prix_moyen_paye_eur_mwh": round(1000 * sol.cout / energie, 1),
                "nb_bus": len(donnees.bus),
                "niveau_moyen_au_depart_pct": round(float(np.mean(niveaux_depart))),
                "niveau_min_au_depart_pct": round(float(np.min(niveaux_depart))),
                "prises_utilisees_au_maximum": int((puissance > 1e-3).sum(axis=0).max()),
                "temps_calcul_s": round(sol.temps_s, 1)}

    def _diagnostic(self, donnees, pic, nb_points):
        """Explique simplement pourquoi un scénario n'a pas de solution."""
        utilisable = config.CAPACITE_BATTERIE_KWH * (config.NIVEAU_MAX - config.NIVEAU_MIN)
        trop_longs = int((donnees.energie > utilisable + 1e-6).sum())
        if trop_longs:
            return (f"{trop_longs} service(s) demandent plus d'énergie qu'une batterie pleine ne peut "
                    f"en fournir ({utilisable:.0f} kWh utilisables) : il faudrait les couper en deux.")
        besoin_moyen = donnees.energie.sum() / (donnees.nb_pas * DUREE_PAS_H)
        return (f"impossible de recharger tous les bus à temps avec {nb_points} prises et un pic "
                f"de {pic:.0f} kW (besoin moyen sur la semaine : {besoin_moyen:.0f} kW, mais concentré "
                f"sur les nuits).")

    def _fenetre_nuit(self, nuit):
        """Quarts d'heure à garder (tableau de booléens) et libellé de la période."""
        if nuit is None:
            return np.ones(len(self.debuts), dtype=bool), "toute la semaine"
        texte = str(nuit).lower()
        trouves = [(texte.find(j), k) for k, j in enumerate(JOURS) if j in texte]
        if not trouves:
            raise ParametreInvalide(f"nuit inconnue : {nuit!r} (exemple : « lundi » pour la nuit de lundi à mardi)")
        jour = min(trouves)[1]  # premier jour cité : « lundi à mardi » donne lundi
        minuit = self.debuts.iloc[0].normalize() + pd.Timedelta(days=jour)
        debut = minuit + pd.Timedelta(hours=DEBUT_NUIT_H)
        fin = minuit + pd.Timedelta(days=1, hours=FIN_NUIT_H)
        garder = ((self.debuts >= debut) & (self.debuts < fin)).to_numpy()
        lendemain = minuit + pd.Timedelta(days=1)
        periode = (f"nuit du {JOURS[jour]} {minuit.day} au {JOURS[lendemain.day_of_week]} {lendemain.day} "
                   f"({DEBUT_NUIT_H}h à {FIN_NUIT_H}h)")
        return garder, periode

    def _heure(self, pas):
        """Libellé d'un quart d'heure, par exemple « mardi 8 à 23h15 »."""
        instant = self.debuts.iloc[0] + pd.Timedelta(minutes=config.DUREE_PAS_MIN * int(pas))
        return f"{JOURS[instant.day_of_week]} {instant.day} à {instant.hour}h{instant.minute:02d}"

    @staticmethod
    def _nombre(valeur, nom, mini, maxi):
        try:
            valeur = float(valeur)
        except (TypeError, ValueError):
            raise ParametreInvalide(f"{nom} doit être un nombre (reçu : {valeur!r})")
        if not mini <= valeur <= maxi:
            raise ParametreInvalide(f"{nom} doit être entre {mini} et {maxi} (reçu : {valeur})")
        return valeur

    @classmethod
    def _entier(cls, valeur, nom, mini, maxi):
        valeur = cls._nombre(valeur, nom, mini, maxi)
        if valeur != int(valeur):
            raise ParametreInvalide(f"{nom} doit être un nombre entier (reçu : {valeur})")
        return int(valeur)


if __name__ == "__main__":
    # Essai des outils sans IA : python -m src.agent.outils
    import json

    o = Outils()
    print("Référence :", json.dumps(o.situation_de_reference(), ensure_ascii=False, indent=2))
    print("2 prises en panne :", json.dumps(o.simuler_scenario(prises_hors_service=2), ensure_ascii=False, indent=2))
    print("Hiver rigoureux :", json.dumps(o.simuler_scenario(majoration_consommation_pct=30), ensure_ascii=False, indent=2))
