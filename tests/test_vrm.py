# Leitura de VRM (0.x e 1.0): expressões = combinações de morphs, ossos humanoides.
import json
import struct

from flyvtuber.avatar import vrm as sc

V0 = {"meshes": [{"name": "Face.baked", "primitives": [{"extras": {"targetNames": ["Fcl_ALL_Joy", "Fcl_ALL_Sorrow"]}}]}],
      "nodes": [{"name": "Face", "mesh": 0}, {"name": "J_Bip_C_Head"}, {"name": "J_Bip_L_UpperArm"}],
      "extensions": {"VRM": {"blendShapeMaster": {"blendShapeGroups": [
          {"name": "Joy", "presetName": "joy", "binds": [{"mesh": 0, "index": 0, "weight": 100}]},
          {"name": "Sorrow", "presetName": "sorrow", "binds": [{"mesh": 0, "index": 1, "weight": 50}]},
          {"name": "A", "presetName": "a", "binds": []}]},
          "humanoid": {"humanBones": [{"bone": "head", "node": 1}, {"bone": "leftUpperArm", "node": 2}]}}}}
V1 = {"meshes": [{"name": "head", "extras": {"targetNames": ["face_happy", "face_sad"]}, "primitives": [{}]}],
      "nodes": [{"name": "head_mesh", "mesh": 0}, {"name": "Head"}],
      "extensions": {"VRMC_vrm": {"expressions": {"preset": {
          "happy": {"morphTargetBinds": [{"node": 0, "index": 0, "weight": 1.0}]},
          "sad": {"morphTargetBinds": [{"node": 0, "index": 1, "weight": 1.0}]}}},
          "humanoid": {"humanBones": {"head": {"node": 1}}}}}}


def test_vrm0_expressoes_e_ossos():
    e = sc.vrm_expressions(V0)
    assert e["Joy"] == [["Fcl_ALL_Joy", 1.0, 0, ["Face"]]]
    assert e["Sorrow"][0][1] == 0.5 and "A" not in e        # sem binds → fora


def test_vrm1_expressoes_e_ossos():
    e = sc.vrm_expressions(V1)
    assert e["Happy"][0][0] == "face_happy" and e["Sad"][0][0] == "face_sad"


def _glb(doc: dict) -> bytes:
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    return struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(js)) + struct.pack("<I4s", len(js), b"JSON") + js


def test_inspect_le_vrm_do_disco(tmp_path):
    f = tmp_path / "Teste.vrm"
    f.write_bytes(_glb(V0))
    r = sc.inspect(f)
    assert r["vrm"] == "0.x" and r["expressions"] == ["Joy", "Sorrow"]
    assert r["coverage"]["happy"] == "Joy" and r["coverage"]["neutral"] is None
    assert r["bones_ok"] is False and "chest" in r["missing_bones"]


def test_glb_invalido(tmp_path):
    import pytest
    f = tmp_path / "x.vrm"
    f.write_bytes(b"nada")
    with pytest.raises(ValueError):
        sc.gltf_json(f)
