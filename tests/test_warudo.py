# Pipeline do Warudo: funções puras de cena/personagem (sem Warudo real).
import json
import pytest

from flyvtuber.avatar import warudo as ws

CHAR_ID = "29399e49-1c26-41bb-b40f-294dc0590f68"


def _scene(with_node=False):
    char = {"typeId": "726ab674-a550-474e-8b92-66526a5ad55e", "name": "Character 1", "active": True,
            "id": CHAR_ID, "version": 0, "triggers": {},
            "dataInputs": {"Source": {"value": json.dumps("character://data/Characters/Shipilka.warudo")},
                           "Expressions": {"value": "[]"}}}
    cam = {"typeId": "x", "name": "Camera 1", "active": True, "id": "c1", "dataInputs": {}}
    nodes = {}
    if with_node:
        n = ws._node(char)
        nodes[n["id"]] = n
    graph = {"id": "g1", "enabled": True, "name": "New Blueprint", "order": 0, "group": None,
             "nodes": nodes, "dataConnections": [], "flowConnections": [],
             "properties": {"header": None, "id": "p1", "dataInputs": {}, "triggers": {}}}
    return {"name": "DefaultScene", "assets": [cam, char], "graphs": [graph],
            "graphHierarchy": {"collapsed": False, "key": "", "children": []}}


def test_cria_blueprint_quando_falta():
    s = _scene()
    ch = ws.ensure_bridge(s)
    assert ch and len(ws.bridge_nodes(s)) == 1
    g, n = ws.bridge_nodes(s)[0]
    assert json.loads(n["dataInputs"]["Character"]["value"])["id"] == CHAR_ID
    assert g["properties"]["id"] != "p1"                       # ids novos
    assert any(c["key"] == g["id"] for c in s["graphHierarchy"]["children"])
    assert ws.ensure_bridge(s) == []                          # idempotente


def test_religa_node_com_personagem_errado():
    s = _scene(with_node=True)
    _, n = ws.bridge_nodes(s)[0]
    n["dataInputs"]["Character"]["value"] = json.dumps({"id": "sumiu", "name": "x"})
    assert ws.ensure_bridge(s) == ["node Brain Link religado ao personagem"]


def test_cena_sem_personagem_falha():
    s = _scene()
    s["assets"] = s["assets"][:1]
    with pytest.raises(ValueError):
        ws.ensure_bridge(s)


def test_troca_personagem_e_instala(tmp_path):
    warudo = tmp_path / "Warudo"
    (warudo / "Warudo_Data" / "StreamingAssets" / "Characters").mkdir(parents=True)
    vrm = tmp_path / "Maya.vrm"
    vrm.write_bytes(b"glTF-fake")
    src = ws.install_character(warudo, vrm)
    assert src == "character://data/Characters/Maya.vrm"
    assert (warudo / "Warudo_Data" / "StreamingAssets" / "Characters" / "Maya.vrm").exists()
    s = _scene()
    ws.set_character_source(ws.characters_in(s)[0], src)
    assert ws.character_source(ws.characters_in(s)[0]) == src
    with pytest.raises(ValueError):
        ws.install_character(warudo, tmp_path / "x.png")


def test_install_playground_idempotente(tmp_path):
    warudo = tmp_path / "W"
    (warudo / "Warudo_Data" / "StreamingAssets").mkdir(parents=True)
    assert ws.install_playground(warudo) is True
    assert ws.install_playground(warudo) is False


def test_write_scene_faz_backup(tmp_path):
    p = tmp_path / "S.json"
    p.write_text("{}", encoding="utf-8")
    bak = ws.write_scene(p, {"a": 1})
    assert bak.exists() and json.loads(p.read_text()) == {"a": 1}


def test_judge():
    ok, probs = ws.judge({"connected": True, "selftest": {
        "happy": {"expected": "Joy", "applied": "Joy"}, "sad": {"expected": "Sorrow", "applied": "Sorrow"},
        "neutral": {"expected": None, "applied": None, "active": []}}})
    assert ok and not probs
    ok, probs = ws.judge({"connected": True, "selftest": {
        "happy": {"expected": "Joy", "applied": "Joy", "active": ["Joy", "Nagomi"]},
        "sad": {"expected": "Sorrow", "applied": "Sorrow"}}})
    assert not ok and "empilhadas" in probs[0]
    ok, probs = ws.judge({"connected": True, "selftest": {"happy": {"expected": "Joy", "applied": None}}})
    assert not ok


def test_troca_personagem_guarda_e_restaura_expressoes(tmp_path, monkeypatch):
    monkeypatch.setattr(ws, "EXPR_SNAP", tmp_path)
    char = _scene()["assets"][1]
    char["dataInputs"]["Expressions"]["value"] = json.dumps([{"name": "Joy"}])
    ws.set_character_source(char, "character://data/Characters/Seed-san.vrm")
    assert char["dataInputs"]["Expressions"]["value"] == "[]"          # VRM novo: importa do VRM
    ws.set_character_source(char, "character://data/Characters/Shipilka.warudo")
    assert json.loads(char["dataInputs"]["Expressions"]["value"]) == [{"name": "Joy"}]   # volta igual


def test_plan_nao_grava_nada(tmp_path, monkeypatch):
    warudo = tmp_path / "Warudo"
    (warudo / "Warudo_Data" / "StreamingAssets" / "Scenes").mkdir(parents=True)
    scene = warudo / "Warudo_Data" / "StreamingAssets" / "Scenes" / "S.json"
    scene.write_text(json.dumps(_scene()), encoding="utf-8")
    monkeypatch.setenv("WARUDO_DIR", str(warudo))
    w, changes = ws.plan()
    assert w == warudo and any("Brain Link" in c for c in changes)
    assert json.loads(scene.read_text())["graphs"][0]["nodes"] == {}      # intacta
    s2 = json.loads(scene.read_text())
    ws.ensure_bridge(s2)
    ws.write_scene(scene, s2)
    assert ws.plan()[1] == []
