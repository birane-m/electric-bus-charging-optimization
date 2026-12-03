"""Chat en ligne de commande avec l'assistant du dépôt.

Utilisation, depuis la racine du projet (clé Mistral dans le fichier .env) :
    python -m src.agent.chat

Tape ta question, puis Entrée. « quitter » pour sortir.
"""

import time

from src.agent.agent import Assistant

EXEMPLES = [
    "Combien coûte l'électricité cette semaine avec le planning normal ?",
    "Et si 3 prises tombent en panne ?",
    "Combien ça coûte de baisser le pic de puissance de 20 % ?",
    "Que se passe-t-il s'il fait très froid ?",
    "À quelle heure le bus 6201-P05 recharge-t-il la nuit de lundi à mardi ?",
]


def message_erreur(erreur):
    """Traduit les erreurs courantes de l'API en conseil clair, au lieu d'une trace Python."""
    texte = str(erreur)
    if "402" in texte:
        return ("l'API refuse la requête (402) : ton compte Mistral n'a pas de budget API actif. "
                "Vérifie dans la console Mistral (Admin Panel > Subscription, puis API > Limits), "
                "ou utilise le modèle local (LLM_FOURNISSEUR=ollama dans le fichier .env).")
    if "401" in texte:
        return "clé refusée (401) : vérifie MISTRAL_API_KEY dans le fichier .env, ou crée une nouvelle clé."
    if "429" in texte:
        return "trop de requêtes (429) : la limite de l'offre gratuite est atteinte, réessaie dans une minute."
    if "timed out" in texte:
        return ("le modèle local a mis trop de temps à répondre. Réessaie : la première question "
                "est la plus lente, le temps de charger le modèle en mémoire.")
    if "Connection refused" in texte or "urlopen error" in texte:
        return "impossible de joindre Ollama : lance-le avec « ollama serve » (ou ouvre l'application)."
    return texte


def resume_arguments(arguments):
    return ", ".join(f"{k}={v}" for k, v in arguments.items()) or "aucun paramètre"


def main():
    print("Assistant du dépôt des Mortemets. Exemples de questions :")
    for exemple in EXEMPLES:
        print("  -", exemple)
    print("(« quitter » pour sortir)\n")
    assistant = Assistant()
    while True:
        try:
            question = input("Vous : ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question.lower() in {"quitter", "exit", "quit"}:
            break
        if not question:
            continue
        debut = time.time()
        try:
            echange = assistant.demander(question)
        except Exception as erreur:  # erreur réseau ou de l'API : on l'explique et on continue
            print(f"\n  Erreur : {message_erreur(erreur)}\n")
            continue
        for nom, arguments, resultat in echange.appels:
            etat = "erreur" if "erreur" in resultat else "ok"
            print(f"  [outil] {nom}({resume_arguments(arguments)}) : {etat}")
        print(f"\nAssistant : {echange.reponse}")
        if echange.avertissement:
            print(f"\n  {echange.avertissement}")
        print(f"  ({time.time() - debut:.0f} s, dont modèle de langage {echange.temps_llm_s:.0f} s"
              f" et solveur {echange.temps_outils_s:.0f} s)\n")


if __name__ == "__main__":
    main()
