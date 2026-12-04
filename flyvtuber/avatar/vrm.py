"""Leitura de VRM (0.x e 1.0) sem dependências: expressões, ossos humanoides, metadados.

Usado para inspecionar um personagem antes de trocá-lo no Warudo e no teste de personagens.
"""
from __future__ import annotations

import json
import struct
from pathlib import Path

BONES = ["head", "neck", "chest", "leftUpperArm", "rightUpperArm"]


def gltf_json(path: Path) -> dict:
    """Lê o chunk JSON de um .glb/.vrm (glTF binário)."""
    with open(path, "rb") as f:
        head = f.read(12)
        if len(head) < 12:
            raise ValueError(f"{Path(path).name} não é glTF binário (.glb/.vrm)")
        magic, _version, _length = struct.unpack("<4sII", head)
        if magic != b"glTF":
            raise ValueError(f"{Path(path).name} não é glTF binário (.glb/.vrm)")
        size, kind = struct.unpack("<I4s", f.read(8))
        if kind != b"JSON":
            raise ValueError("glTF sem chunk JSON")
        return json.loads(f.read(size).decode("utf-8"))


def morph_names(doc: dict) -> list[str]:
    names: list[str] = []
    for mesh in doc.get("meshes", []):
        tn = (mesh.get("extras") or {}).get("targetNames")
        if not tn:
            prims = mesh.get("primitives") or [{}]
            tn = (prims[0].get("extras") or {}).get("targetNames") or []
        for n in tn:
            if n not in names:
                names.append(n)
    return names


def _mesh_targets(doc: dict, mi: int) -> list[str]:
    mesh = doc.get("meshes", [])[mi]
    tn = (mesh.get("extras") or {}).get("targetNames")
    if not tn:
        tn = ((mesh.get("primitives") or [{}])[0].get("extras") or {}).get("targetNames") or []
    return tn


def vrm_expressions(doc: dict) -> dict[str, list[list]]:
    """Expressões VRM (0.x blendShapeGroups / 1.0 VRMC_vrm.expressions) →
    {nome: [[morph, peso 0..1], ...]}. Cada expressão VRM = combinação de morphs."""
    out: dict[str, list[list]] = {}
    ext = doc.get("extensions") or {}

    nodes_of: dict[int, list[str]] = {}
    for nd in doc.get("nodes", []):
        if nd.get("mesh") is not None:
            nodes_of.setdefault(nd["mesh"], []).append(nd.get("name") or "")

    def bind(mi, idx, w):
        # [nome do morph, peso, índice, nós da malha] — o Godot pode importar como "morph_N"
        if mi is None or idx is None or mi >= len(doc.get("meshes", [])):
            return None
        tn = _mesh_targets(doc, mi)
        name = tn[idx] if idx < len(tn) else f"morph_{idx}"
        return [name, round(float(w), 3), int(idx), nodes_of.get(mi, [])]

    v0 = (ext.get("VRM") or {}).get("blendShapeMaster", {}).get("blendShapeGroups") or []
    for g in v0:
        name = g.get("name") or g.get("presetName")
        preset = (g.get("presetName") or "").lower()
        if preset and preset != "unknown":
            name = preset.capitalize() if preset not in ("a", "i", "u", "e", "o") else preset.upper()
        bs = [b for b in (bind(x.get("mesh"), x.get("index"), x.get("weight", 100) / 100.0)
                          for x in g.get("binds") or []) if b]
        if name and bs:
            out[name] = bs
    v1 = (ext.get("VRMC_vrm") or {}).get("expressions") or {}
    nodes = doc.get("nodes", [])
    for kind in ("preset", "custom"):
        for name, e in (v1.get(kind) or {}).items():
            bs = []
            for x in e.get("morphTargetBinds") or []:
                n = x.get("node")
                mi = nodes[n].get("mesh") if n is not None and n < len(nodes) else None
                b = bind(mi, x.get("index"), x.get("weight", 1.0))
                if b:
                    bs.append(b)
            if bs:
                out[name[:1].upper() + name[1:]] = bs
    return out


def inspect(path: Path) -> dict:
    """Resumo do VRM: versão, expressões, ossos humanoides e o perfil emoção→expressão."""
    from .profile import CharacterProfile
    doc = gltf_json(Path(path))
    ext = doc.get("extensions") or {}
    exprs = vrm_expressions(doc)
    if "VRMC_vrm" in ext:
        ver = "1.0"
        bones = set((ext["VRMC_vrm"].get("humanoid") or {}).get("humanBones") or {})
        title = (ext["VRMC_vrm"].get("meta") or {}).get("name")
    else:
        ver = "0.x" if "VRM" in ext else None
        hb = (ext.get("VRM") or {}).get("humanoid", {}).get("humanBones") or []
        bones = {b.get("bone") for b in hb}
        title = (ext.get("VRM") or {}).get("meta", {}).get("title")
    prof = CharacterProfile.build(Path(path).stem, list(exprs) or morph_names(doc))
    return {"file": str(path), "vrm": ver, "title": title, "expressions": list(exprs),
            "morphs": len(morph_names(doc)), "bones_ok": all(b in bones for b in BONES),
            "missing_bones": [b for b in BONES if b not in bones], "coverage": prof.coverage()}
