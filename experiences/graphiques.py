"""Graphiques des résultats, à partir des fichiers écrits par courbe_cout_pic.py.

    01_courbe_cout_pic.png      coût minimal en fonction du pic autorisé, et recharge naïve
    02_puissance_semaine.png    prix et puissance du dépôt sur la semaine, pour les trois cas
    03_puissance_une_nuit.png   même chose, zoom sur la nuit du mardi au mercredi
    04_batterie_un_bus.png      niveau de batterie d'un bus sur la semaine

Ce script ne résout aucun modèle : il lit seulement experiences/resultats/.

Utilisation, depuis la racine du projet (après courbe_cout_pic) :
    python -m experiences.graphiques
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # écriture de fichiers PNG, sans fenêtre
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

from src import config

RESULTATS = Path(__file__).resolve().parent / "resultats"
FIGURES = RESULTATS / "figures"

# Couleurs : une par stratégie, toujours la même d'un graphique à l'autre.
COULEUR = {"naive": "#f47230",                  # orange
           "optimise": "#257de0",               # bleu
           "optimise_pic_limite": "#00b894"}    # vert d'eau
NOM = {"naive": "Recharge naïve",
       "optimise": "Modèle, pic libre (2,1 MW)",
       "optimise_pic_limite": f"Modèle, pic limité à {config.PIC_ILLUSTRATION_KW / 1000:g} MW".replace(".", ",")}
GRIS_PRIX = "#666666"
TEXTE = "#191919"
TEXTE_SECONDAIRE = "#666666"
GRILLE = "#e6e6e6"

BUS_EXEMPLE = "6201-P05"


def style():
    """Réglages communs : texte sobre, grille fine et discrète, pas de cadre inutile."""
    plt.rcParams.update({
        "figure.dpi": 150, "savefig.dpi": 150, "savefig.bbox": "tight",
        "font.size": 9, "axes.titlesize": 11, "axes.titleweight": "bold",
        "axes.titlelocation": "left", "axes.labelcolor": TEXTE_SECONDAIRE,
        "axes.edgecolor": GRILLE, "axes.grid": True, "grid.color": GRILLE,
        "grid.linewidth": 0.6, "grid.linestyle": "-",
        "axes.spines.top": False, "axes.spines.right": False,
        "xtick.color": TEXTE_SECONDAIRE, "ytick.color": TEXTE_SECONDAIRE,
        "text.color": TEXTE, "legend.frameon": False, "lines.solid_capstyle": "round",
    })


def euros(x):
    """Format français : 10 180 €."""
    return f"{x:,.0f} €".replace(",", " ")


def kw(x):
    return f"{x:,.0f} kW".replace(",", " ")


def axe_jours(ax):
    """Graduations : un repère par jour, libellé « lun. 7 »."""
    jours = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]
    ax.xaxis.set_major_locator(mdates.DayLocator())
    ax.xaxis.set_major_formatter(plt.FuncFormatter(
        lambda v, _: f"{jours[mdates.num2date(v).weekday()]} {mdates.num2date(v).day}"))


def courbe_cout_pic(courbe):
    points = courbe[courbe.verification == "ok"].sort_values("pic_obtenu_kw")
    naif = courbe[courbe.verification == "recharge naïve"].iloc[0]

    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.plot(points.pic_obtenu_kw, points.cout_eur, color=COULEUR["optimise"], lw=2,
            marker="o", ms=6, mec="white", mew=1.5, label="Modèle (coût minimal pour chaque pic autorisé)")
    ax.plot(naif.pic_obtenu_kw, naif.cout_eur, "o", ms=9, color=COULEUR["naive"],
            mec="white", mew=1.5, label=NOM["naive"])

    # Étiquettes sur quelques points seulement : la recharge naïve et les deux extrémités.
    ax.annotate(f"{euros(naif.cout_eur)}\npic {kw(naif.pic_obtenu_kw)}", (naif.pic_obtenu_kw, naif.cout_eur),
                xytext=(10, -4), textcoords="offset points", va="top", color=TEXTE)
    for _, pt in points.iloc[[0, -1]].iterrows():
        ax.annotate(f"{euros(pt.cout_eur)}\npic {kw(pt.pic_obtenu_kw)}", (pt.pic_obtenu_kw, pt.cout_eur),
                    xytext=(0, 10), textcoords="offset points", ha="center", va="bottom", color=TEXTE)

    ax.set_title("Coût de l'énergie sur la semaine selon le pic de puissance autorisé")
    ax.set_xlabel("Pic de puissance du dépôt (kW)")
    ax.set_ylabel("Coût de l'énergie sur la semaine (€)")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: euros(v)))
    ax.set_ylim(7500, 10800)
    ax.set_xlim(0, 2300)
    ax.legend(loc="upper right")
    fig.savefig(FIGURES / "01_courbe_cout_pic.png")
    plt.close(fig)


def puissance(profils, debut=None, fin=None, nom_fichier="", titre="", empile=True):
    """Prix en haut, puissance du dépôt en dessous (un panneau par stratégie si empile)."""
    p = profils.copy()
    p["debut"] = pd.to_datetime(p.debut)
    if debut is not None:
        p = p[(p.debut >= debut) & (p.debut < fin)]
    cas = ["naive", "optimise", "optimise_pic_limite"]

    nb = 1 + (len(cas) if empile else 1)
    hauteurs = [1] + [1.1] * (nb - 1)
    fig, axes = plt.subplots(nb, 1, figsize=(10, 1.6 + 1.5 * (nb - 1)), sharex=True,
                             gridspec_kw={"height_ratios": hauteurs, "hspace": 0.35})
    axes[0].plot(p.debut, p.prix_eur_mwh, color=GRIS_PRIX, lw=1.5, drawstyle="steps-post")
    axes[0].set_title("Prix de l'électricité (€/MWh)", fontsize=9, fontweight="normal", color=TEXTE_SECONDAIRE)

    pic_max = max(p[f"{c}_kw"].max() for c in cas)
    if empile:
        for ax, c in zip(axes[1:], cas):
            ax.plot(p.debut, p[f"{c}_kw"], color=COULEUR[c], lw=1.5, drawstyle="steps-post")
            ax.fill_between(p.debut, p[f"{c}_kw"], step="post", color=COULEUR[c], alpha=0.12, lw=0)
            ax.set_title(f"{NOM[c]} : pic de {kw(p[f'{c}_kw'].max())}", fontsize=9,
                         fontweight="normal", color=TEXTE_SECONDAIRE)
            ax.set_ylim(0, pic_max * 1.1)
            ax.set_ylabel("kW")
    else:
        ax = axes[1]
        for c in cas:
            ax.plot(p.debut, p[f"{c}_kw"], color=COULEUR[c], lw=2, drawstyle="steps-post", label=NOM[c])
        ax.set_ylim(0, pic_max * 1.1)
        ax.set_ylabel("Puissance du dépôt (kW)")
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=3)

    if debut is None:
        axe_jours(axes[-1])
    else:
        axes[-1].xaxis.set_major_locator(mdates.HourLocator(interval=2))
        axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%Hh"))
    fig.suptitle(titre, x=0.125, ha="left", fontsize=11, fontweight="bold", y=0.99 if empile else 1.04)
    fig.savefig(FIGURES / nom_fichier)
    plt.close(fig)


def batterie_un_bus(profils, niveaux, bus=BUS_EXEMPLE):
    debuts = pd.to_datetime(profils.debut)
    temps = list(debuts) + [debuts.iloc[-1] + pd.Timedelta(minutes=config.DUREE_PAS_MIN)]
    s_min = config.CAPACITE_BATTERIE_KWH * config.NIVEAU_MIN
    s_max = config.CAPACITE_BATTERIE_KWH * config.NIVEAU_MAX

    fig, ax = plt.subplots(figsize=(10, 3.8))
    for c in ["naive", "optimise"]:
        ax.plot(temps, niveaux[c].loc[bus].to_numpy(), color=COULEUR[c], lw=2, label=NOM[c])
    for niveau, texte in ((s_min, "minimum 20 %"), (s_max, "maximum 95 %")):
        ax.axhline(niveau, color=TEXTE_SECONDAIRE, lw=0.8)
        ax.annotate(texte, (temps[-1], niveau), xytext=(4, 0), textcoords="offset points",
                    va="center", color=TEXTE_SECONDAIRE)
    ax.set_title(f"Énergie dans la batterie du bus {bus} au cours de la semaine")
    ax.set_ylabel("kWh")
    ax.set_ylim(0, config.CAPACITE_BATTERIE_KWH)
    axe_jours(ax)
    ax.legend(loc="lower left", ncol=2)
    fig.savefig(FIGURES / "04_batterie_un_bus.png")
    plt.close(fig)


def main():
    style()
    FIGURES.mkdir(parents=True, exist_ok=True)
    courbe = pd.read_csv(RESULTATS / "courbe_cout_pic.csv")
    profils = pd.read_csv(RESULTATS / "profils_puissance.csv")
    niveaux = {c: pd.read_csv(RESULTATS / f"niveaux_{c}.csv", index_col="bus_physique")
               for c in ["naive", "optimise"]}

    courbe_cout_pic(courbe)
    puissance(profils, nom_fichier="02_puissance_semaine.png",
              titre="Puissance appelée par le dépôt sur la semaine")
    puissance(profils, debut=pd.Timestamp("2026-12-08 16:00"), fin=pd.Timestamp("2026-12-09 09:00"),
              nom_fichier="03_puissance_une_nuit.png", empile=False,
              titre="Nuit du mardi 8 au mercredi 9 décembre : quand les bus chargent-ils ?")
    batterie_un_bus(profils, niveaux)
    print("Graphiques écrits dans", FIGURES)


if __name__ == "__main__":
    main()
