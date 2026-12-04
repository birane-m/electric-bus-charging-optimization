"""Boucle de l'assistant : le modèle de langage choisit les outils, le code les exécute.

Déroulement d'une question :
    1. on envoie au modèle de langage la question, les consignes et la liste des outils ;
    2. s'il demande un outil, le code l'exécute (outils.py) et lui renvoie le résultat ;
    3. on recommence jusqu'à ce qu'il rédige sa réponse (au plus MAX_ETAPES fois) ;
    4. garde-fous : on vérifie que chaque nombre de la réponse vient bien d'un résultat
       d'outil (ou de la question). Sinon, on lui redemande une fois de corriger ; si les
       nombres restent invérifiables, la réponse est affichée avec un avertissement ;
       et si aucun outil n'a été appelé, la réponse inventée est remplacée par un refus.

Le modèle de langage ne calcule rien : il sert d'interface et d'orchestrateur.
"""

import json
import re
import time
from dataclasses import dataclass, field

from src import config
from src.agent.outils import Outils, ParametreInvalide

MAX_ETAPES = 6
REFUS_SANS_OUTIL = ("Je n'ai pas pu obtenir ces chiffres du modèle d'optimisation, je préfère ne pas "
                    "répondre au hasard. Reformulez la question, par exemple : « Simule un hiver "
                    "rigoureux » ou « Et si 3 prises tombent en panne ? ».")
ECHANGES_MEMORISES = 3  # questions et réponses précédentes renvoyées au modèle (sans les outils)

CONSIGNES = f"""Tu es l'assistant du responsable du dépôt de bus électriques des Mortemets, à Versailles.
Le dépôt recharge chaque nuit {45} bus des lignes 6201 et 6202. Il dispose de {config.NB_POINTS_CHARGE} prises
de {config.PUISSANCE_POINT_KW} kW et d'un raccordement de {config.PUISSANCE_RACCORDEMENT_KW} kW. Un modèle
d'optimisation calcule le planning de recharge le moins cher pour la semaine du 7 au 13 décembre 2026.

Règles :
- Tu ne calcules jamais rien toi-même. Pour tout chiffre (coût, pic, niveau de batterie, horaire),
  appelle d'abord un outil, puis reprends exactement les chiffres qu'il renvoie.
- N'invente aucun chiffre et ne fais pas d'opérations sur les résultats : si un écart est utile,
  il est déjà fourni par l'outil (champs ecart_...).
- Réponds en français simple, en quelques phrases, pour quelqu'un qui n'est pas spécialiste.
- Si un scénario est impossible, dis-le clairement et reprends l'explication de l'outil.
- Si solution_optimale vaut false, précise que la solution n'est pas prouvée optimale.
- « Très froid », « grand froid » ou « hiver rigoureux » : appelle simuler_scenario avec
  majoration_consommation_pct=30.
- Pour les horaires d'un bus pendant une nuit, appelle detail_bus avec le paramètre nuit.
- Distingue le pic autorisé (pic_autorise_kw, une limite) du pic atteint (pic_atteint_kw).
- Si un outil renvoie une erreur, corrige tes paramètres ou demande une précision.
- Si la question ne concerne pas la recharge du dépôt, dis que tu ne peux pas y répondre."""

OUTILS = [
    {"type": "function", "function": {
        "name": "situation_de_reference",
        "description": "Planning de recharge normal (42 prises, pic jusqu'à 2100 kW, consommation "
                       "habituelle) : coût de l'énergie sur la semaine, pic, niveaux de batterie.",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "simuler_scenario",
        "description": "Recalcule le planning optimal dans un scénario (prises en panne, pic réduit, "
                       "très froid) et le compare au planning normal. Les paramètres se combinent ; "
                       "ne donner que ceux dont parle la question.",
        "parameters": {"type": "object", "properties": {
            "prises_hors_service": {"type": "integer",
                                    "description": "Nombre de prises en panne (0 à 41). Normal : 0."},
            "pic_max_kw": {"type": "number",
                           "description": "Pic de puissance autorisé en kW (100 à 2100). Normal : 2100."},
            "reduction_pic_pct": {"type": "number",
                                  "description": "Baisse du pic autorisé en % par rapport à 2100 kW. "
                                                 "Ne pas donner en même temps que pic_max_kw."},
            "majoration_consommation_pct": {"type": "number",
                                            "description": "Hausse de consommation due au froid, en %. "
                                                           "Normal : 15. Très froid ou hiver rigoureux : 30. "
                                                           "Maximum : 40. Ne pas donner si la question "
                                                           "ne parle pas du froid."}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "detail_bus",
        "description": "Recharges (horaires, énergie) et niveau de batterie à chaque départ d'un bus, "
                       "dans le dernier planning calculé (référence ou dernier scénario).",
        "parameters": {"type": "object", "properties": {
            "bus": {"type": "string", "description": "Identifiant du bus, par exemple 6201-P05 ou 6202-P10."},
            "nuit": {"type": "string",
                     "description": "Jour où commence la nuit : « lundi » pour la nuit de lundi à mardi. "
                                    "Sans ce paramètre, toute la semaine."}},
            "required": ["bus"]}}},
]

# Nombres toujours acceptés dans une réponse : faits fixes donnés dans les consignes.
NOMBRES_DU_CONTEXTE = {45, 42, 50, 2100, 6201, 6202, 15, 30, 40, 7, 13, 2026, 20, 95, 460}

_MOTIF_NOMBRE = re.compile(r"\d+(?:[   ]\d{3})*(?:[.,]\d+)?")


def nombres_dans(texte):
    """Tous les nombres d'un texte, en tenant compte de l'écriture française (8 139,5)."""
    nombres = set()
    for brut in _MOTIF_NOMBRE.findall(texte):
        propre = re.sub(r"[   ]", "", brut).replace(",", ".")
        try:
            nombres.add(float(propre))
        except ValueError:
            pass
    return nombres


def nombres_dans_resultat(valeur):
    """Tous les nombres d'un résultat d'outil (y compris ceux écrits dans les textes)."""
    if isinstance(valeur, bool):
        return set()
    if isinstance(valeur, (int, float)):
        return {float(valeur)}
    if isinstance(valeur, str):
        return nombres_dans(valeur)
    if isinstance(valeur, dict):
        return set().union(*[nombres_dans_resultat(v) for v in valeur.values()]) if valeur else set()
    if isinstance(valeur, list):
        return set().union(*[nombres_dans_resultat(v) for v in valeur]) if valeur else set()
    return set()


def nombres_non_verifies(reponse, autorises, strict=False):
    """Nombres de la réponse absents des nombres autorisés (tolérance d'arrondi de 1 %).

    strict : contrôle aussi les petits entiers. Utilisé quand aucun outil n'a été appelé :
             une réponse comme « de 0h00 à 3h00 » est alors forcément inventée.
    """
    douteux = []
    for n in sorted(nombres_dans(reponse)):
        if n <= 10 and n == int(n) and not strict:
            continue  # petits entiers (« 2 prises », « 3 bus ») : trop courants pour être contrôlés
        if not any(abs(n - a) <= max(0.5, 0.01 * abs(a)) for a in autorises):
            douteux.append(n)
    return douteux


@dataclass
class Echange:
    question: str
    reponse: str
    appels: list = field(default_factory=list)       # (nom, arguments, résultat) dans l'ordre
    avertissement: str = ""
    temps_llm_s: float = 0.0                         # temps passé dans le modèle de langage
    temps_outils_s: float = 0.0                      # temps passé dans les outils (solveur)


class Assistant:
    def __init__(self, client=None, outils=None):
        if client is None:
            from src.agent.llm import creer_client
            client = creer_client()
        self.client = client
        self.outils = outils or Outils()
        self.conversation = []  # (question, réponse) des échanges précédents

    def executer(self, nom, arguments):
        """Exécute un outil demandé ; une erreur est renvoyée au modèle sous forme de texte."""
        fonctions = {"situation_de_reference": self.outils.situation_de_reference,
                     "simuler_scenario": self.outils.simuler_scenario,
                     "detail_bus": self.outils.detail_bus}
        if nom not in fonctions:
            return {"erreur": f"outil inconnu : {nom}"}
        try:
            return fonctions[nom](**arguments)
        except ParametreInvalide as e:
            return {"erreur": str(e)}
        except TypeError as e:  # paramètre inattendu
            return {"erreur": f"paramètres invalides : {e}"}

    def messages_a_envoyer(self, tour):
        """Consignes, derniers échanges (questions et réponses seulement), puis le tour en cours.

        On ne renvoie pas tous les résultats d'outils des questions précédentes : le texte
        à relire resterait court, et un petit modèle local répond beaucoup plus vite.
        """
        messages = [{"role": "system", "content": CONSIGNES}]
        for question, reponse in self.conversation[-ECHANGES_MEMORISES:]:
            messages += [{"role": "user", "content": question}, {"role": "assistant", "content": reponse}]
        return messages + tour

    def demander(self, question):
        """Pose une question à l'assistant ; renvoie un Echange (réponse et outils appelés)."""
        echange = Echange(question, "")
        tour = [{"role": "user", "content": question}]
        autorises = set(NOMBRES_DU_CONTEXTE) | nombres_dans(question)
        relance_faite = False

        for _ in range(MAX_ETAPES):
            debut = time.time()
            reponse = self.client.discuter(self.messages_a_envoyer(tour), OUTILS)
            echange.temps_llm_s += time.time() - debut
            if reponse.appels:
                tour.append({"role": "assistant", "content": reponse.texte or "",
                                        "tool_calls": [{"id": a.identifiant, "type": "function",
                                                        "function": {"name": a.nom,
                                                                     "arguments": json.dumps(a.arguments)}}
                                                       for a in reponse.appels]})
                for appel in reponse.appels:
                    debut = time.time()
                    resultat = self.executer(appel.nom, appel.arguments)
                    echange.temps_outils_s += time.time() - debut
                    echange.appels.append((appel.nom, appel.arguments, resultat))
                    autorises |= nombres_dans_resultat(resultat)
                    tour.append({"role": "tool", "name": appel.nom, "tool_call_id": appel.identifiant,
                                            "content": json.dumps(resultat, ensure_ascii=False, separators=(",", ":"))})
                continue

            # Réponse rédigée : garde-fou sur les nombres.
            douteux = nombres_non_verifies(reponse.texte, autorises, strict=not echange.appels)
            tour.append({"role": "assistant", "content": reponse.texte})
            if douteux and not relance_faite:
                relance_faite = True
                liste = ", ".join(f"{n:g}" for n in douteux)
                consigne = ("Tu n'as appelé aucun outil : appelle maintenant l'outil adapté."
                            if not echange.appels else "Appelle l'outil adapté si besoin.")
                tour.append({"role": "user", "content":
                    f"Vérification automatique : ces nombres ne viennent d'aucun résultat d'outil : {liste}. "
                    f"{consigne} Puis réécris ta réponse en n'utilisant que les chiffres renvoyés par les outils."})
                continue
            if douteux and not echange.appels:
                # Aucun outil appelé : les chiffres sont forcément inventés, on ne les montre pas.
                echange.reponse = REFUS_SANS_OUTIL
                return echange
            echange.reponse = reponse.texte
            self.conversation.append((question, reponse.texte))
            if douteux:
                echange.avertissement = ("Attention : ces nombres n'ont pas pu être vérifiés dans les résultats "
                                         "du modèle d'optimisation : " + ", ".join(f"{n:g}" for n in douteux))
            return echange

        echange.reponse = "Je n'ai pas réussi à répondre en un nombre raisonnable d'étapes. Reformulez la question."
        return echange
