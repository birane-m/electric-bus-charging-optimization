"""Téléchargement des prix day-ahead français au quart d'heure (API Energy-Charts).

Source : Energy-Charts (Fraunhofer ISE), https://api.energy-charts.info
Licence des prix pour la France : CC BY 4.0, données Bundesnetzagentur | SMARD.de.

Le fichier téléchargé reste dans data/raw/ et n'est pas versionné (D13) : ce script
permet à chacun de le retrouver à l'identique.

Utilisation :
    python -m src.donnees.telecharger_prix
"""

import json
import urllib.request

import pandas as pd

from src import config

URL = "https://api.energy-charts.info/v2/price?bzn=FR&start={debut}&end={fin}"


def telecharger(debut, fin):
    """Renvoie la table (horodatage, prix_eur_mwh) entre deux jours inclus (AAAA-MM-JJ)."""
    with urllib.request.urlopen(URL.format(debut=debut, fin=fin), timeout=60) as reponse:
        contenu = json.load(reponse)
    assert contenu["interval_minutes"] == 15, "les prix ne sont pas au quart d'heure"
    print("Licence :", contenu.get("license"))
    lignes = [{"horodatage": point["timestamp"],
               "prix_eur_mwh": point["values"]["day_ahead_price"]}
              for point in contenu["data"]]
    return pd.DataFrame(lignes)


if __name__ == "__main__":
    debut = pd.Timestamp(config.DEBUT_SEMAINE_PRIX)
    fin = debut + pd.Timedelta(days=6)
    prix = telecharger(debut.strftime("%Y-%m-%d"), fin.strftime("%Y-%m-%d"))
    assert len(prix) == 7 * 96 and prix.prix_eur_mwh.notna().all(), "prix incomplets"
    config.DOSSIER_BRUT.mkdir(parents=True, exist_ok=True)
    prix.to_csv(config.FICHIER_PRIX, index=False)
    print(f"{len(prix)} prix écrits dans {config.FICHIER_PRIX}")
