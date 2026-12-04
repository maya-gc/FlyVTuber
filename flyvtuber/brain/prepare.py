"""flyvtuber/brain/prepare.py — garante os dados FlyWire 783, o cache do conectoma, os grupos e o atlas.

Baixa só o que faltar (~58 MB, dados públicos FlyWire/Codex, CC BY 4.0) para data/flywire/raw.
"""
from __future__ import annotations

import time
import urllib.request
from pathlib import Path

from . import connectome as C
from . import neurons as N

BASE_URL = "https://storage.googleapis.com/flywire-data/codex/data/fafb/783/"
TABLES = ["classification", "connections", "consolidated_cell_types"]
OPTIONAL = ["coordinates"]   # posições do mapa 3D; sem ela o atlas usa o centro do neurópilo


def _download(name: str, raw: Path, say) -> None:
    dst = raw / f"{name}.csv.gz"
    tmp = dst.with_suffix(".part")
    say(f"baixando {name}.csv.gz ...")
    urllib.request.urlretrieve(BASE_URL + f"{name}.csv.gz", tmp)
    tmp.replace(dst)


def ensure_data(say=print) -> Path:
    raw = C.data_dir() / "raw"
    for t in TABLES + OPTIONAL:
        try:
            C.find_table(t)
            continue
        except FileNotFoundError:
            pass
        raw.mkdir(parents=True, exist_ok=True)
        try:
            _download(t, raw, say)
        except Exception as exc:
            if t in OPTIONAL:
                say(f"{t} indisponível ({exc}); o mapa 3D usa posições aproximadas")
            else:
                raise RuntimeError(f"não consegui baixar {t}.csv.gz: {exc}") from exc
    return C.data_dir()


def prepare(say=print):
    """Dados → conectoma → grupos → atlas. Devolve (conn, groups, atlas_data)."""
    from . import atlas as A
    t0 = time.time()
    d = ensure_data(say)
    conn = C.load()
    say(f"conectoma: {conn.n} neurônios, {conn.W.nnz} conexões ({d})")
    groups = N.load_groups(conn)
    empty = [k for k, v in groups.items() if "root_ids" in v and not v["root_ids"]]
    if empty:
        raise RuntimeError(f"grupos vazios: {empty}")
    atlas = A.load(conn)
    say(f"atlas: {len(atlas['region'])} neurônios em {len(A.REGIONS)} regiões ({time.time() - t0:.0f} s)")
    return conn, groups, atlas
