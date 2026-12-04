# Grupos por tipo celular (precisa dos dados).
import pytest

from conftest import needs_data

pytestmark = [needs_data, pytest.mark.data]

OBRIGATORIOS = ["sugar", "bitter", "looming_l", "looming_r", "antenna_touch", "upn",
                "escape", "turn_l", "turn_r", "feed", "walk", "groom", "fly", "orient",
                "KC", "MBON", "MBON_approach", "MBON_avoid", "DAN_reward", "DAN_punish"]


@pytest.mark.parametrize("nome", OBRIGATORIOS)
def test_grupo_nao_vazio(groups, nome):
    assert len(groups[nome]["root_ids"]) > 0, groups[nome]["rule"]
    assert groups[nome]["rule"]


def test_ids_shiu(groups):
    assert len(groups["sugar"]["root_ids"]) == 20       # 21 do Shiu, 20 existem no 783
    assert 720575940660219265 in groups["feed"]["root_ids"]   # MN9


def test_glomerulos_pn(groups):
    assert len(groups["pn_glomeruli"]["glomeruli"]) >= 40
