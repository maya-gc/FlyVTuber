# Perfil de personagem: emoção → expressões do avatar (qualquer personagem).
import json

from flyvtuber.avatar import profile as cp

SHIPILKA = ["Joy", "Angry", "Sorrow", "Fun", "Gao", "Wink", "Cry", "Doya", "Nagomi", ">_<",
            "Guruguru", "Awawa", "Musu", "Namaiki", "NoCoat", "NoHat", "NoWings", "NoShoes"]
VRM = ["Neutral", "A", "I", "U", "E", "O", "Blink", "Joy", "Angry", "Sorrow", "Fun", "Surprised"]
VROID = ["Fcl_ALL_Neutral", "Fcl_ALL_Angry", "Fcl_ALL_Fun", "Fcl_ALL_Joy", "Fcl_ALL_Sorrow",
         "Fcl_ALL_Surprised", "Fcl_EYE_Close"]


def test_mapeia_personagem_japones():
    p = cp.CharacterProfile.build("Shipilka", SHIPILKA)
    cov = p.coverage()
    assert cov["happy"] == "Joy" and cov["sad"] == "Sorrow" and cov["confused"] == "Musu"
    assert cov["neutral"] is None            # neutro = rosto padrão, nunca Nagomi
    todos = sum(p.emotions.values(), [])
    assert not {"Guruguru", "Awawa", ">_<", "Nagomi", "Gao"} & set(todos)   # extremas fora
    assert p.candidates("surprised") == []   # sem equivalente leve → rosto padrão
    todos = sum(p.emotions.values(), [])
    assert not any(x.startswith("No") for x in todos)   # roupa/acessório nunca vira emoção


def test_mapeia_vrm_e_vroid():
    assert cp.CharacterProfile.build("v", VRM).coverage()["surprised"] == "Surprised"
    c = cp.CharacterProfile.build("r", VROID).coverage()
    assert c["happy"] == "Fcl_ALL_Joy" and c["sad"] == "Fcl_ALL_Sorrow"


def test_neutro_sem_expressao():
    assert cp.CharacterProfile.build("v", VRM).candidates("neutral") == []


def test_candidatos_caem_em_sinonimos():
    p = cp.CharacterProfile.build("x", [])
    assert p.candidates("happy")[0] == "Joy"


def test_save_load_e_edicao_manual_preservada(tmp_path):
    p = cp.update_from_character("Maya Chan", VRM, tmp_path)
    assert cp.load_active(tmp_path).name == "Maya Chan"
    f = tmp_path / "Maya_Chan.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["auto"] = False
    d["emotions"]["happy"] = ["Fun"]
    f.write_text(json.dumps(d), encoding="utf-8")
    p2 = cp.update_from_character("Maya Chan", VRM + ["Extra"], tmp_path)
    assert p2.emotions["happy"] == ["Fun"] and "Extra" in p2.expressions
    assert p.name == "Maya Chan"


def test_load_active_ausente(tmp_path):
    assert cp.load_active(tmp_path) is None
