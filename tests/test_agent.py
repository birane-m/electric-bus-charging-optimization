"""Tests de la boucle de l'assistant, sans modèle de langage ni solveur.

Un faux modèle de langage rejoue des réponses écrites à l'avance, et de faux outils
renvoient des chiffres fixes : on teste uniquement la boucle et les garde-fous.

Utilisation, depuis la racine du projet :
    python -m pytest tests -v
"""

from src.agent.agent import REFUS_SANS_OUTIL, Assistant, nombres_dans, nombres_non_verifies
from src.agent.llm import AppelOutil, Reponse
from src.agent.outils import ParametreInvalide


class FauxClient:
    """Rejoue une liste de réponses ; garde les messages reçus pour les vérifier."""

    def __init__(self, reponses):
        self.reponses = list(reponses)
        self.messages_recus = []

    def discuter(self, messages, outils):
        self.messages_recus.append(list(messages))
        return self.reponses.pop(0)


class FauxOutils:
    def situation_de_reference(self):
        return {"cout_energie_eur": 8139, "pic_kw": 2100}

    def simuler_scenario(self, prises_hors_service=0, **_):
        if prises_hors_service > 41:
            raise ParametreInvalide("prises_hors_service doit être entre 0 et 41")
        return {"faisable": True, "cout_energie_eur": 8146, "ecart_cout_vs_reference_eur": 7}

    def detail_bus(self, bus, nuit=None):
        return {"bus": bus, "recharges": [{"debut": "mardi 8 à 2h15", "fin": "mardi 8 à 3h00"}]}


def appel(nom, **arguments):
    return Reponse("", [AppelOutil("id1", nom, arguments)])


def test_lecture_des_nombres_a_la_francaise():
    assert nombres_dans("8 139 € et 14,4 % à 2h15") == {8139.0, 14.4, 2.0, 15.0}


def test_reponse_appuyee_sur_un_outil():
    client = FauxClient([appel("simuler_scenario", prises_hors_service=3),
                         Reponse("Avec 3 prises en panne, la semaine coûte 8 146 €, soit 7 € de plus.")])
    echange = Assistant(client, FauxOutils()).demander("Et si 3 prises tombent en panne ?")
    assert [a[0] for a in echange.appels] == ["simuler_scenario"]
    assert "8 146" in echange.reponse and not echange.avertissement


def test_chiffre_invente_detecte_puis_corrige():
    client = FauxClient([appel("situation_de_reference"),
                         Reponse("La semaine coûte 9 500 €."),          # chiffre inventé
                         Reponse("La semaine coûte 8 139 €.")])          # après la relance
    echange = Assistant(client, FauxOutils()).demander("Combien coûte la semaine ?")
    assert echange.reponse == "La semaine coûte 8 139 €." and not echange.avertissement
    relance = client.messages_recus[-1][-1]["content"]
    assert "9500" in relance  # le modèle a été prévenu du nombre douteux


def test_chiffre_invente_sans_correction_signale():
    client = FauxClient([appel("situation_de_reference"),
                         Reponse("Environ 12 000 € par semaine."), Reponse("Environ 12 000 € par semaine.")])
    echange = Assistant(client, FauxOutils()).demander("Combien coûte la semaine ?")
    assert "12000" in echange.avertissement  # outil appelé, mais chiffre toujours introuvable


def test_aucun_outil_et_chiffre_invente_donne_un_refus():
    client = FauxClient([Reponse("S'il fait très froid, la semaine coûte 9 240 €."),
                         Reponse("S'il fait très froid, la semaine coûte 9 240 €.")])
    echange = Assistant(client, FauxOutils()).demander("Que se passe-t-il s'il fait très froid ?")
    assert echange.reponse == REFUS_SANS_OUTIL  # le chiffre inventé n'est pas montré
    relance = client.messages_recus[-1][-1]["content"]
    assert "aucun outil" in relance


def test_horaires_inventes_sans_outil_donnent_un_refus():
    # Cas réel : petits nombres (0, 3) et chiffres du dépôt (45, 20) inventés sans appeler d'outil.
    texte = "La recharge a lieu de 00h00 à 03h00, 45 kWh, et la batterie arrive à 20 %."
    client = FauxClient([Reponse(texte), Reponse(texte)])
    echange = Assistant(client, FauxOutils()).demander(
        "À quelle heure le bus 6201-P05 recharge-t-il la nuit de lundi à mardi ?")
    assert echange.reponse == REFUS_SANS_OUTIL


def test_parametre_refuse_renvoye_au_modele():
    client = FauxClient([appel("simuler_scenario", prises_hors_service=50),
                         Reponse("Le dépôt n'a que 42 prises : précisez le nombre de prises en panne.")])
    echange = Assistant(client, FauxOutils()).demander("Et si 50 prises tombent en panne ?")
    assert "erreur" in echange.appels[0][2]


def test_outil_inconnu():
    client = FauxClient([appel("supprimer_bus", bus="6201-P01"), Reponse("Je ne peux pas faire cela.")])
    echange = Assistant(client, FauxOutils()).demander("Supprime le bus 6201-P01")
    assert echange.appels[0][2] == {"erreur": "outil inconnu : supprimer_bus"}


def test_petits_entiers_et_tolerance_d_arrondi():
    assert nombres_non_verifies("3 prises, 8 140 €", {8139.0}) == []   # 3 ignoré, 8 140 arrondi
    assert nombres_non_verifies("8 500 €", {8139.0}) == [8500.0]


def test_seuls_les_derniers_echanges_sont_renvoyes():
    reponses = []
    for i in range(5):
        reponses += [appel("situation_de_reference"), Reponse(f"Réponse {i} : 8 139 €.")]
    client = FauxClient(reponses)
    assistant = Assistant(client, FauxOutils())
    for i in range(5):
        assistant.demander(f"Question {i}")
    derniers_messages = client.messages_recus[-1]
    textes = [m["content"] for m in derniers_messages if m["role"] == "user"]
    assert textes == ["Question 1", "Question 2", "Question 3", "Question 4"]  # 3 échanges + la question
    assert sum(m["role"] == "tool" for m in derniers_messages) == 1             # outils du tour en cours seulement


def test_format_ollama_des_appels_d_outils():
    from src.agent.llm import ClientOllama
    messages = [{"role": "assistant", "content": "", "tool_calls": [
                    {"id": "a", "type": "function", "function": {"name": "detail_bus", "arguments": '{"bus": "6201-P05"}'}}]},
                {"role": "tool", "name": "detail_bus", "tool_call_id": "a", "content": "{}"}]
    convertis = ClientOllama._au_format_ollama(messages)
    assert convertis[0]["tool_calls"][0]["function"]["arguments"] == {"bus": "6201-P05"}
    assert convertis[1] == {"role": "tool", "content": "{}", "tool_name": "detail_bus"}


def test_raisonnement_retire_meme_sans_balise_ouvrante():
    from src.agent.llm import retirer_raisonnement
    assert retirer_raisonnement("Okay, let's break this down... 39 prises.\n</think>\n\nRéponse : 8 151 €.") == "Réponse : 8 151 €."
    assert retirer_raisonnement("<think>calculs</think>Réponse.") == "Réponse."
    assert retirer_raisonnement("Réponse directe.") == "Réponse directe."


def test_commande_no_think_pour_qwen3():
    from src.agent.llm import ClientOllama
    client = ClientOllama("http://localhost:11434", "qwen3:4b")
    messages = client._sans_raisonnement([{"role": "system", "content": "Consignes"},
                                          {"role": "user", "content": "Question"}])
    assert messages[0]["content"].endswith("/no_think") and messages[1]["content"].endswith("/no_think")
    instruct = ClientOllama("http://localhost:11434", "qwen3:4b-instruct")
    assert instruct._sans_raisonnement([{"role": "user", "content": "Q"}])[0]["content"] == "Q"
    autre = ClientOllama("http://localhost:11434", "llama3.2:3b")
    assert autre._sans_raisonnement([{"role": "user", "content": "Q"}])[0]["content"] == "Q"
