"""Gera rsrc_windows_amd64.syso (ícone + manifesto) para o go build do FlyVTuber.exe.

COFF com uma seção .rsrc: diretório de recursos (RT_ICON, RT_GROUP_ICON, RT_MANIFEST) e
relocações ADDR32NB nos OffsetToData — o mesmo formato que as ferramentas rsrc/go-winres geram.
Uso: python mksyso.py flyvtuber.ico rsrc_windows_amd64.syso
"""
from __future__ import annotations

import struct
import sys

RT_ICON, RT_GROUP_ICON, RT_MANIFEST = 3, 14, 24
LANG = 0x0409

MANIFEST = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <assemblyIdentity type="win32" name="FlyVTuber" version="2.0.0.0"/>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <activeCodePage xmlns="http://schemas.microsoft.com/SMI/2019/WindowsSettings">UTF-8</activeCodePage>
      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true</dpiAware>
    </windowsSettings>
  </application>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1">
    <application><supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/></application>
  </compatibility>
</assembly>
"""


def read_ico(path: str) -> list[tuple[bytes, bytes]]:
    """→ [(entrada de 12 bytes sem offset, dados da imagem)]"""
    with open(path, "rb") as f:
        b = f.read()
    _, typ, n = struct.unpack_from("<HHH", b, 0)
    assert typ == 1, "não é .ico"
    out = []
    for i in range(n):
        w, h, cc, r, planes, bits, size, off = struct.unpack_from("<BBBBHHII", b, 6 + 16 * i)
        out.append((struct.pack("<BBBBHHI", w, h, cc, r, planes, bits, size), b[off:off + size]))
    return out


def build(ico: str) -> bytes:
    icons = read_ico(ico)
    # (tipo, id, dados)
    res = [(RT_ICON, i + 1, data) for i, (_, data) in enumerate(icons)]
    grp = struct.pack("<HHH", 0, 1, len(icons)) + b"".join(e + struct.pack("<H", i + 1) for i, (e, _) in enumerate(icons))
    res.append((RT_GROUP_ICON, 1, grp))
    res.append((RT_MANIFEST, 1, MANIFEST))
    types = sorted({t for t, _, _ in res})

    def dir_hdr(n_ids: int) -> bytes:
        return struct.pack("<IIHHHH", 0, 0, 0, 0, 0, n_ids)

    # tamanhos: raiz + por tipo (nível 2) + por recurso (nível 3: idioma) + entradas de dados
    root_sz = 16 + 8 * len(types)
    l2_sz = {t: 16 + 8 * sum(1 for x in res if x[0] == t) for t in types}
    off = root_sz
    l2_off = {}
    for t in types:
        l2_off[t] = off
        off += l2_sz[t]
    l3_off = {}
    for r in res:
        l3_off[(r[0], r[1])] = off
        off += 16 + 8
    de_off = {}
    for r in res:
        de_off[(r[0], r[1])] = off
        off += 16
    data_off = {}
    for r in res:
        off = (off + 7) & ~7
        data_off[(r[0], r[1])] = off
        off += len(r[2])
    total = (off + 7) & ~7

    sec = bytearray(total)
    relocs = []
    sec[0:16] = dir_hdr(len(types))
    for i, t in enumerate(types):
        struct.pack_into("<II", sec, 16 + 8 * i, t, 0x80000000 | l2_off[t])
    for t in types:
        items = sorted((r for r in res if r[0] == t), key=lambda r: r[1])
        o = l2_off[t]
        sec[o:o + 16] = dir_hdr(len(items))
        for j, r in enumerate(items):
            struct.pack_into("<II", sec, o + 16 + 8 * j, r[1], 0x80000000 | l3_off[(t, r[1])])
    for r in res:
        k = (r[0], r[1])
        o = l3_off[k]
        sec[o:o + 16] = dir_hdr(1)
        struct.pack_into("<II", sec, o + 16, LANG, de_off[k])
        struct.pack_into("<IIII", sec, de_off[k], data_off[k], len(r[2]), 0, 0)
        relocs.append(de_off[k])                       # OffsetToData vira RVA no link
        sec[data_off[k]:data_off[k] + len(r[2])] = r[2]

    n_rel = len(relocs)
    p_raw = 20 + 40
    p_rel = p_raw + total
    p_sym = p_rel + 10 * n_rel
    fh = struct.pack("<HHIIIHH", 0x8664, 1, 0, p_sym, 1, 0, 0)
    sh = struct.pack("<8sIIIIIIHHI", b".rsrc", 0, 0, total, p_raw, p_rel, 0, n_rel, 0, 0x40000040)
    rel = b"".join(struct.pack("<IIH", va, 0, 3) for va in relocs)       # IMAGE_REL_AMD64_ADDR32NB
    sym = struct.pack("<8sIhHBB", b".rsrc", 0, 1, 0, 3, 0)               # símbolo da seção (STATIC)
    strtab = struct.pack("<I", 4)
    return fh + sh + bytes(sec) + rel + sym + strtab


if __name__ == "__main__":
    with open(sys.argv[2], "wb") as f:
        f.write(build(sys.argv[1]))
    print("ok", sys.argv[2])
