# Brain Link (Warudo): comando → "apply" resolvido para o personagem; status cria o perfil; calibração.
import json
import time

import numpy as np

from flyvtuber.avatar import capture
from flyvtuber.avatar import profile as cp
from flyvtuber.avatar.brainlink import BrainLink, build_apply

CMD = {"emotion": "happy", "gesture": "wave", "steer_direction": 4, "wing_beat_intensity": 0.3, "energy": 0.8}


def test_build_apply_resolve_para_o_personagem():
    prof = cp.CharacterProfile.build("Maya", ["Joy", "Sorrow", "Wink", "NoCoat"])
    m = build_apply(CMD, prof, 7)
    assert m["type"] == "apply" and m["id"] == 7 and m["candidates"][0] == "Joy"
    assert m["gesture_expr"] == ["Wink"] and m["steer"] == 1.0 and m["wing"] == 0.3
    assert build_apply({"emotion": "neutral"}, prof)["candidates"] == []      # rosto padrão


def test_status_cria_perfil_e_applied(tmp_path):
    link = BrainLink(characters_dir=tmp_path)
    link.handle_message(json.dumps({"type": "status", "character": "Shipilka",
                                    "expressions": ["Joy", "Sorrow", "Nagomi", "NoHat"]}))
    assert link.profile.name == "Shipilka" and (tmp_path / "Shipilka.json").exists()
    link.handle_message(json.dumps({"type": "applied", "expression": "Joy"}))
    link.handle_message("lixo")
    info = link.info()
    assert info["last_applied"]["expression"] == "Joy" and info["emotions"]["neutral"] == []


def test_fila_de_um_e_calibracao(tmp_path):
    link = BrainLink(characters_dir=tmp_path)
    link.send({"emotion": "sad"})
    link.send(CMD)                                       # só o mais recente sai
    assert link._out.qsize() == 1 and link._out.get_nowait()["emotion"] == "happy"
    link.preview("Joy", 2)
    assert link._extra.get_nowait() == {"type": "set_expression", "name": "Joy"}
    m = link.message_for(CMD)
    assert m["keep_expression"] and m["candidates"] == []          # calibrando: segura a expressão
    link._preview_until = time.monotonic() - 1
    assert "keep_expression" not in link.message_for(CMD)
    link.preview("", 1)
    assert link._extra.get_nowait() == {"type": "exit_all"}
    link.set_mapping("confused", ["Musu", ""])
    assert cp.load_active(tmp_path).emotions["confused"] == ["Musu"] and not link.profile.auto


def test_png_e_mosaico(tmp_path):
    import struct
    img = np.zeros((20, 30, 3), np.uint8)
    img[:, :, 0] = 255
    p = capture.write_png(tmp_path / "a.png", capture.mosaic([img, img, img], cols=2, cell=(10, 8)))
    b = p.read_bytes()
    w, h = struct.unpack(">II", b[16:24])
    assert b[:8] == b"\x89PNG\r\n\x1a\n" and (w, h) == (20, 16)
    assert capture.capture("Janela que não existe") is None
