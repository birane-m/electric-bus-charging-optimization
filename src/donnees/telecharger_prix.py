"""Téléchargement des prix day-ahead français au quart d'heure (API Energy-Charts).

Source : Energy-Charts (Fraunhofer ISE), https://api.energy-charts.info
Licence des prix pour la France : CC BY 4.0, données Bundesnetzagentur | SMARD.de.

Deux semaines sont téléchargées : la semaine des prix réels (D14) et la semaine
précédente, utilisée comme prévision dans l'étape 4. Les fichiers restent dans data/raw/
et ne sont pas versionnés (D13) : ce script permet à chacun de les retrouver à l'identique.

Le samedi 21 novembre 2026 est absent d'Energy-Charts (« no content available ») : il est
complété par les prix horaires publiés par Selectra (source EPEX SPOT), répétés sur les
quatre quarts d'heure de chaque heure.

Utilisation :
    python -m src.donnees.telecharger_prix
"""

import json
import urllib.request

import pandas as pd

from src import config

URL = "https://api.energy-charts.info/v2/price?bzn=FR&start={debut}&end={fin}"

# Jours absents d'Energy-Charts, complétés à la main (prix horaires en €/MWh, de 0 h à 23 h).
# Source : https://selectra.info/energie/actualites/prix-electricite/2026-11-21
COMPLEMENTS = {
    "2026-11-21": [187, 180, 176, 173, 171, 174, 183, 196, 208, 198, 176, 162,
                   153, 152, 175, 197, 214, 228, 235, 229, 211, 195, 199, 192],
}


def telecharger(debut, fin):
    """Renvoie la table (horodatage, prix_eur_mwh) entre deux jours inclus (AAAA-MM-JJ)."""
    with urllib.request.urlopen(URL.format(debut=debut, fin=fin), timeout=60) as reponse:
        contenu = json.load(reponse)
    assert contenu["interval_minutes"] == 15, "les prix ne sont pas au quart d'heure"
    print("Licence :", contenu.get("license"))
    lignes = [{"horodatage": point["timestamp"],
               "prix_eur_mwh": point["values"]["day_ahead_price"],
               "source": "Energy-Charts"}
              for point in contenu["data"]]
    prix = pd.DataFrame(lignes)

    # Complément des jours manquants.
    jour = prix.horodatage.str[:10]
    for date, horaires in COMPLEMENTS.items():
        manquants = (jour == date) & prix.prix_eur_mwh.isna()
        if manquants.any():
            heures = prix.loc[manquants, "horodatage"].str[11:13].astype(int)
            prix.loc[manquants, "prix_eur_mwh"] = [horaires[h] for h in heures]
            prix.loc[manquants, "source"] = "Selectra (horaire, EPEX SPOT)"
    return prix


if __name__ == "__main__":
    config.DOSSIER_BRUT.mkdir(parents=True, exist_ok=True)
    for debut, fichier in ((config.DEBUT_SEMAINE_PRIX, config.FICHIER_PRIX),
                           (config.DEBUT_SEMAINE_PREVISION, config.FICHIER_PRIX_PREVISION)):
        debut = pd.Timestamp(debut)
        fin = debut + pd.Timedelta(days=6)
        prix = telecharger(debut.strftime("%Y-%m-%d"), fin.strftime("%Y-%m-%d"))
        assert len(prix) == 7 * 96 and prix.prix_eur_mwh.notna().all(), f"prix incomplets pour {fichier.name}"
        prix.to_csv(fichier, index=False)
        print(f"{len(prix)} prix écrits dans {fichier}")
