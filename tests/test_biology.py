# Validação biológica do LIF (lenta, precisa dos dados) — replica Shiu et al. 2024.
import pytest

from conftest import needs_data

pytestmark = [needs_data, pytest.mark.data, pytest.mark.slow]


def rates(brain, items, ms=500):
    brain.sim.reset(0)
    return brain.group_rates(brain.run(ms, items))


def test_sem_estimulo_silencio(brain):
    r = rates(brain, [], ms=200)
    assert all(v == 0 for v in r.values())


def test_acucar_ativa_mn9(brain):
    assert rates(brain, ["sugar"])["feed"] > 20          # basal = 0 Hz


def test_amargo_suprime_mn9(brain):
    so = rates(brain, ["sugar"])["feed"]
    junto = rates(brain, ["sugar", "bitter"])["feed"]
    assert junto < 0.5 * so


def test_looming_dispara_giant_fiber_e_vira_contra(brain):
    esq = rates(brain, ["looming_l"])
    assert esq["escape"] > 10
    assert esq["turn_r"] > esq["turn_l"]                  # foge para o lado oposto
    dir_ = rates(brain, ["looming_r"])
    assert dir_["turn_l"] > dir_["turn_r"]


def test_toque_antena_grooming(brain):
    assert rates(brain, ["touch"])["groom"] > 10
