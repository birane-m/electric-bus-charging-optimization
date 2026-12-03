"""Connexion au modèle de langage, indépendante du fournisseur.

Le reste du code ne voit qu'une seule méthode, discuter(messages, outils), qui renvoie
le texte de la réponse et la liste des outils demandés. Deux fournisseurs sont prévus :

    ollama    modèle local avec Ollama, gratuit, sans clé ni compte (par défaut, D26)
    mistral   API de Mistral ; l'offre gratuite ne donne plus accès à l'API (erreur 402),
              il faut une offre avec budget API

Le choix se fait dans le fichier .env, jamais commité :

    LLM_FOURNISSEUR=ollama            ou mistral
    LLM_MODELE=qwen3:4b-instruct      ou par exemple mistral-small-latest
    OLLAMA_URL=http://localhost:11434
    MISTRAL_API_KEY=...               clé de l'API Mistral, si LLM_FOURNISSEUR=mistral
"""

import json
import os
import re
import urllib.request
from dataclasses import dataclass, field

from src import config

FICHIER_ENV = config.RACINE / ".env"
MODELES_PAR_DEFAUT = {"mistral": "mistral-small-latest", "ollama": "qwen3:4b-instruct"}


def lire_env(chemin=FICHIER_ENV):
    """Lit le fichier .env (lignes NOM=valeur) sans dépendance supplémentaire."""
    valeurs = {}
    if chemin.exists():
        for ligne in chemin.read_text(encoding="utf-8").splitlines():
            ligne = ligne.strip()
            if ligne and not ligne.startswith("#") and "=" in ligne:
                nom, valeur = ligne.split("=", 1)
                valeurs[nom.strip()] = valeur.strip().strip('"').strip("'")
    return {**valeurs, **{k: v for k, v in os.environ.items() if k in valeurs or k.startswith(("LLM_", "MISTRAL_", "OLLAMA_"))}}


@dataclass
class AppelOutil:
    identifiant: str
    nom: str
    arguments: dict


@dataclass
class Reponse:
    texte: str
    appels: list = field(default_factory=list)  # liste d'AppelOutil


def _arguments(brut):
    """Les arguments arrivent en texte JSON ou déjà en dictionnaire selon le fournisseur."""
    if isinstance(brut, dict):
        return brut
    try:
        return json.loads(brut or "{}")
    except json.JSONDecodeError:
        return {"_texte_illisible": brut}


def retirer_raisonnement(texte):
    """Retire le raisonnement qu'un modèle écrit avant sa réponse (jusqu'à la balise </think>).

    La balise d'ouverture <think> manque parfois : on supprime alors tout ce qui précède
    </think>. On ne garde que la réponse, pour l'affichage comme pour le contrôle des chiffres.
    """
    if "</think>" in texte:
        texte = texte.rsplit("</think>", 1)[1]
    return re.sub(r"<think>.*", "", texte, flags=re.S).strip()


class ClientMistral:
    def __init__(self, cle, modele):
        try:
            from mistralai import Mistral
        except ImportError:  # selon la version du paquet
            from mistralai.client import Mistral
        self.client = Mistral(api_key=cle)
        self.modele = modele

    def discuter(self, messages, outils):
        reponse = self.client.chat.complete(model=self.modele, messages=messages, tools=outils,
                                            tool_choice="auto", temperature=0)
        message = reponse.choices[0].message
        appels = [AppelOutil(a.id, a.function.name, _arguments(a.function.arguments))
                  for a in (message.tool_calls or [])]
        return Reponse(message.content or "", appels)


class ClientOllama:
    """Modèle local avec Ollama, par son API native (/api/chat).

    Réglages pour un processeur sans carte graphique :
    - think=False désactive le « raisonnement » caché de modèles comme Qwen3 : il est
      très lent sur processeur, et inutile ici puisque le solveur fait les calculs ;
    - keep_alive garde le modèle en mémoire entre deux questions ;
    - num_ctx fixe la taille du contexte (consignes, outils et conversation récente).
    """

    def __init__(self, url, modele):
        self.url = url.rstrip("/") + "/api/chat"
        self.modele = modele

    @staticmethod
    def _au_format_ollama(messages):
        """Les arguments d'outils sont des dictionnaires (et non du texte JSON) chez Ollama."""
        convertis = []
        for m in messages:
            m = dict(m)
            if m.get("tool_calls"):
                m["tool_calls"] = [{"function": {"name": a["function"]["name"],
                                                 "arguments": _arguments(a["function"]["arguments"])}}
                                   for a in m["tool_calls"]]
            if m["role"] == "tool":
                m = {"role": "tool", "content": m["content"], "tool_name": m.get("name", "")}
            convertis.append(m)
        return convertis

    def _sans_raisonnement(self, messages):
        """Qwen3 : la commande « /no_think » dans les consignes et dans la dernière question
        désactive le raisonnement caché (complément du réglage think=False d'Ollama).
        Inutile pour les variantes « instruct », qui ne raisonnent jamais."""
        nom = self.modele.lower()
        if "qwen3" not in nom or "instruct" in nom:
            return messages
        messages = [dict(m) for m in messages]
        indices = [0] if messages and messages[0]["role"] == "system" else []
        indices += [i for i, m in enumerate(messages) if m["role"] == "user"][-1:]
        for i in indices:
            messages[i]["content"] = messages[i]["content"] + "\n/no_think"
        return messages

    def discuter(self, messages, outils):
        messages = self._sans_raisonnement(self._au_format_ollama(messages))
        corps = json.dumps({"model": self.modele, "messages": messages,
                            "tools": outils, "stream": False, "think": False, "keep_alive": "30m",
                            "options": {"temperature": 0, "num_ctx": 8192}}).encode("utf-8")
        requete = urllib.request.Request(self.url, data=corps, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(requete, timeout=600) as r:
            message = json.load(r)["message"]
        appels = [AppelOutil(f"appel_{i}", a["function"]["name"], _arguments(a["function"].get("arguments")))
                  for i, a in enumerate(message.get("tool_calls") or [])]
        return Reponse(retirer_raisonnement(message.get("content") or ""), appels)


def creer_client():
    """Crée le client choisi dans le fichier .env."""
    env = lire_env()
    fournisseur = env.get("LLM_FOURNISSEUR", "ollama").lower()
    modele = env.get("LLM_MODELE", MODELES_PAR_DEFAUT.get(fournisseur, ""))
    if fournisseur == "mistral":
        cle = env.get("MISTRAL_API_KEY")
        if not cle:
            raise RuntimeError("clé manquante : ajoute MISTRAL_API_KEY=... dans le fichier .env")
        return ClientMistral(cle, modele)
    if fournisseur == "ollama":
        return ClientOllama(env.get("OLLAMA_URL", "http://localhost:11434"), modele)
    raise RuntimeError(f"fournisseur inconnu : {fournisseur!r} (mistral ou ollama)")
