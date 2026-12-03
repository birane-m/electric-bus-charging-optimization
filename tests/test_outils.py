"""Tests des outils de l'assistant (lancent le vrai modèle avec PuLP et HiGHS).

Utilisation, depuis la racine du projet :
    python -m pytest tests -v
"""

import pytest

from src.agent.outils import Outils, ParametreInvalide


@pytest.fixture(scope="module")
def outils():
    return Outils()


def test_reference(outils):
    ref = outils.situation_de_reference()
    assert ref["solution_optimale"]
    assert ref["nb_bus"] == 45
    assert ref["pic_atteint_kw"] <= 2100
    assert 7000 < ref["cout_energie_eur"] < 10000


def test_prises_en_panne_ne_baissent_pas_le_cout(outils):
    res = outils.simuler_scenario(prises_hors_service=2)
    assert res["faisable"]
    assert res["prises_utilisees_au_maximum"] <= 40
    # Moins de prises ne peut pas faire baisser le coût optimal (tolérance du solveur).
    assert res["cout_energie_eur"] >= res["cout_reference_eur"] * 0.999


def test_reduction_du_pic(outils):
    res = outils.simuler_scenario(reduction_pic_pct=10)
    assert res["scenario"]["pic_autorise_kw"] == 1890
    assert res["pic_atteint_kw"] <= 1890


def test_hiver_trop_rigoureux_impossible(outils):
    res = outils.simuler_scenario(majoration_consommation_pct=40)
    assert not res["faisable"]
    assert "service" in res["explication"]


def test_detail_bus(outils):
    outils.situation_de_reference()
    detail = outils.detail_bus("6201-P05")
    assert detail["recharges"] and detail["departs"]
    assert detail["niveau_min_pct"] >= 20


@pytest.mark.parametrize("parametres", [
    {"prises_hors_service": "deux"},
    {"prises_hors_service": 50},
    {"majoration_consommation_pct": -5},
    {"pic_max_kw": 1000, "reduction_pic_pct": 5},
])
def test_parametres_refuses(outils, parametres):
    with pytest.raises(ParametreInvalide):
        outils.simuler_scenario(**parametres)


def test_detail_bus_une_nuit(outils):
    outils.situation_de_reference()
    detail = outils.detail_bus("6201-P05", nuit="nuit de lundi à mardi")
    assert detail["periode"].startswith("nuit du lundi 7 au mardi 8")
    assert detail["recharges"]
    for r in detail["recharges"]:
        assert r["debut"].startswith(("lundi 7", "mardi 8"))


def test_nuit_inconnue(outils):
    with pytest.raises(ParametreInvalide):
        outils.detail_bus("6201-P05", nuit="demain")


def test_bus_inconnu(outils):
    with pytest.raises(ParametreInvalide):
        outils.detail_bus("bus 5")
