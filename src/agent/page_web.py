"""Page web de l'assistant du dépôt (Streamlit).

Même assistant que le chat en ligne de commande (chat.py), dans une page web :
bulles de conversation, questions d'exemple cliquables, et sous chaque réponse
le détail des outils appelés, pour vérifier que les chiffres viennent du solveur.

Utilisation, depuis la racine du projet (Ollama lancé, modèle choisi dans .env) :
    streamlit run src/agent/page_web.py
La page s'ouvre dans le navigateur, à l'adresse http://localhost:8501.
"""

import re
import sys
import time
from pathlib import Path

# Streamlit lance ce fichier comme un script : on ajoute la racine du projet au
# chemin de Python pour que les imports « from src... » fonctionnent.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from src.agent.agent import Assistant  # noqa: E402
from src.agent.chat import EXEMPLES, message_erreur, resume_arguments  # noqa: E402
from src.agent.llm import lire_env, MODELES_PAR_DEFAUT  # noqa: E402
from src.agent.outils import Outils  # noqa: E402

st.set_page_config(page_title="Assistant du dépôt des Mortemets", page_icon="🔌")


# --- Ressources longues à créer : une seule fois, partagées entre les rechargements ---

@st.cache_resource(show_spinner="Chargement des données et calcul du planning normal...")
def charger_outils():
    """Données, solveur et planning de référence (environ 10 s au premier lancement)."""
    outils = Outils()
    outils.situation_de_reference()
    return outils


def nom_du_modele():
    """Fournisseur et modèle de langage lus dans .env, pour les afficher."""
    env = lire_env()
    fournisseur = env.get("LLM_FOURNISSEUR", "ollama")
    return fournisseur, env.get("LLM_MODELE", MODELES_PAR_DEFAUT.get(fournisseur, "?"))


def format_nombre(valeur, unite):
    """8139, "€" -> « 8 139 € » (espace fine insécable pour les milliers)."""
    return f"{valeur:,.0f} {unite}".replace(",", "\u202f")


# --- Affichage d'une réponse ------------------------------------------------------

def sans_coupure(texte):
    """Rend insécables les espaces des milliers (« 9 307 ») pour ne pas couper un nombre en fin de ligne."""
    return re.sub(r"(?<=\d) (?=\d{3}\b)", "\u00a0", texte)


def afficher_reponse(echange, duree_s):
    """Texte de la réponse, avertissement éventuel, outils appelés et temps de calcul."""
    st.markdown(sans_coupure(echange.reponse))
    if echange.avertissement:
        st.warning(echange.avertissement)
    if echange.appels:
        with st.expander(f"Outils appelés ({len(echange.appels)})"):
            for nom, arguments, resultat in echange.appels:
                etat = "erreur" if "erreur" in resultat else "ok"
                st.markdown(f"**{nom}**({resume_arguments(arguments)}) : {etat}")
                st.json(resultat, expanded=False)
    st.caption(f"{duree_s:.0f} s, dont modèle de langage {echange.temps_llm_s:.0f} s "
               f"et solveur {echange.temps_outils_s:.0f} s")


# --- Barre latérale ---------------------------------------------------------------

outils = charger_outils()
reference = outils.reference[1]
fournisseur, modele = nom_du_modele()

with st.sidebar:
    st.header("Planning normal")
    st.metric("Coût de l'électricité (semaine)", format_nombre(reference["cout_energie_eur"], "€"))
    st.metric("Pic de puissance atteint", format_nombre(reference["pic_atteint_kw"], "kW"))
    st.metric("Bus rechargés", reference["nb_bus"])
    st.caption("Semaine du 7 au 13 décembre 2026, lignes 6201 et 6202, "
               "42 prises de 50 kW, raccordement de 2 100 kW.")

    st.header("Questions d'exemple")
    question_cliquee = None
    for exemple in EXEMPLES:
        if st.button(exemple):
            question_cliquee = exemple

    st.divider()
    st.caption(f"Modèle de langage : {modele} ({fournisseur}). "
               "Il choisit les outils et rédige ; tous les chiffres viennent du solveur.")
    if st.button("Nouvelle conversation"):
        st.session_state.clear()
        st.rerun()


# --- Conversation -----------------------------------------------------------------

st.title("Assistant du dépôt des Mortemets")
st.write("Posez une question sur la recharge des bus : coût, pannes de prises, pic de "
         "puissance, grand froid, horaires d'un bus. Comptez 30 à 60 secondes par réponse "
         "avec le modèle local.")

# Chaque visiteur a son assistant (et donc sa propre conversation).
if "assistant" not in st.session_state:
    st.session_state.assistant = Assistant(outils=outils)
    st.session_state.historique = []  # (question, Echange ou message d'erreur, durée)

# Réaffiche les échanges précédents (Streamlit relance tout le script à chaque action).
for question, echange, duree in st.session_state.historique:
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        if isinstance(echange, str):
            st.error(echange)
        else:
            afficher_reponse(echange, duree)

question = st.chat_input("Votre question") or question_cliquee
if question:
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        debut = time.time()
        try:
            with st.spinner("Le modèle de langage choisit un outil, le solveur calcule..."):
                echange = st.session_state.assistant.demander(question)
            duree = time.time() - debut
            afficher_reponse(echange, duree)
        except Exception as erreur:  # erreur réseau ou de l'API : on l'explique
            echange, duree = f"Erreur : {message_erreur(erreur)}", 0
            st.error(echange)
    st.session_state.historique.append((question, echange, duree))
