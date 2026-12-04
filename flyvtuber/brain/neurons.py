# flyvtuber/brain/neurons.py — grupos de neurônios por tipo celular (nunca fatia de índice).
#
# Resolve root_ids a partir de classification + consolidated_cell_types (FlyWire 783)
# e salva em groups.json (versionado). Cada grupo guarda a regra/fonte usada.
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .connectome import Connectome, read_table

GROUPS_PATH = Path(__file__).parent / "groups.json"

# Shiu et al. 2024 (example.ipynb): 21 GRNs de açúcar (20 existem no 783) e MN9.
SHIU_SUGAR = [
    720575940624963786, 720575940630233916, 720575940637568838, 720575940638202345,
    720575940617000768, 720575940630797113, 720575940632889389, 720575940621754367,
    720575940621502051, 720575940640649691, 720575940639332736, 720575940616885538,
    720575940639198653, 720575940620900446, 720575940617937543, 720575940632425919,
    720575940633143833, 720575940612670570, 720575940628853239, 720575940629176663,
    720575940611875570,
]
SHIU_MN9 = [720575940660219265]

# nome → (descrição da regra, função de seleção sobre o DataFrame mesclado)
def _rules():
    T = lambda df, pat: df.primary_type.fillna("").str.fullmatch(pat)
    return {
        # entradas
        "sugar":         ("Shiu2024 sugar GRN ids", lambda df: df.root_id.isin(SHIU_SUGAR)),
        "bitter":        ("sub_class=bitter", lambda df: df.sub_class == "bitter"),
        "looming":       ("primary_type LC4|LPLC2", lambda df: T(df, "LC4|LPLC2")),
        "looming_l":     ("LC4|LPLC2 side=left", lambda df: T(df, "LC4|LPLC2") & (df.side == "left")),
        "looming_r":     ("LC4|LPLC2 side=right", lambda df: T(df, "LC4|LPLC2") & (df.side == "right")),
        "antenna_touch": ("sub_class=grooming (JO-F*)", lambda df: df.sub_class == "grooming"),
        "orn":           ("class=olfactory & primary_type ORN_*", lambda df: (df["class"] == "olfactory") & df.primary_type.fillna("").str.startswith("ORN_")),
        "upn":           ("ALPN uniglomerular", lambda df: (df["class"] == "ALPN") & (df.sub_class == "uniglomerular")),
        # saídas
        "escape":        ("DNp01 Giant Fiber", lambda df: T(df, "DNp01")),
        "turn_l":        ("DNa01|DNa02 side=left", lambda df: T(df, "DNa01|DNa02") & (df.side == "left")),
        "turn_r":        ("DNa01|DNa02 side=right", lambda df: T(df, "DNa01|DNa02") & (df.side == "right")),
        "feed":          ("MN9 (Shiu2024 id) + tipo CB0701", lambda df: df.root_id.isin(SHIU_MN9) | T(df, "CB0701")),
        "walk":          ("DNp09 (P9, Bidaye2020) — confirmar", lambda df: T(df, "DNp09")),
        # DNg12 (aDN) não responde a JO no modelo; DNg84 responde a JO-F + cerdas (data-driven)
        "groom":         ("DNg84: responde a JO-F/cerdas no LIF (data-driven)", lambda df: T(df, "DNg84")),
        "orient":        ("DNb05: responde a odor (DM1) e vento no LIF — hipótese", lambda df: T(df, "DNb05")),
        "fly":           ("DNg02_* (potência asa, Namiki2022) — confirmar", lambda df: T(df, "DNg02_.*")),
        "backward":      ("MDN moonwalker", lambda df: T(df, "MDN")),
        # corpo cogumelo
        "KC":            ("primary_type KC*", lambda df: df.primary_type.fillna("").str.startswith("KC")),
        "MBON":          ("primary_type MBON*", lambda df: df.primary_type.fillna("").str.startswith("MBON")),
        "DAN_reward":    ("PAM* (dopamina recompensa)", lambda df: df.primary_type.fillna("").str.startswith("PAM")),
        "DAN_punish":    ("PPL1* (dopamina punição)", lambda df: df.primary_type.fillna("").str.startswith("PPL1")),
    }


def annotations(base=None) -> pd.DataFrame:
    cl = read_table("classification", base)
    ct = read_table("consolidated_cell_types", base)
    return cl.merge(ct, on="root_id", how="left")


def build_groups(conn: Connectome, base=None) -> dict:
    df = annotations(base)
    df = df[df.root_id.isin(conn.root_ids)]
    groups = {}
    for name, (rule, sel) in _rules().items():
        sub = df[sel(df)]
        groups[name] = {"rule": rule, "root_ids": sorted(int(x) for x in sub.root_id)}
    groups.update(_mbon_valence(conn, groups))
    # PN uniglomerular por glomérulo (entrada do código olfativo → KC)
    pn = df[df.root_id.isin(groups["upn"]["root_ids"])]
    glom = pn.primary_type.str.extract(r"^([A-Za-z0-9]+?)_")[0]
    groups["pn_glomeruli"] = {
        "rule": "uPN agrupado por glomérulo (prefixo de primary_type)",
        "glomeruli": {t: sorted(int(x) for x in g.root_id) for t, g in pn.groupby(glom)},
    }
    return groups


def _mbon_valence(conn: Connectome, groups: dict) -> dict:
    """MBON de aproximação = recebe mais sinapse de PPL1 (punição deprime aproximação);
    MBON de evitação = recebe mais de PAM (recompensa deprime evitação). Aso 2014."""
    mb = conn.index_of(groups["MBON"]["root_ids"])
    pam = conn.index_of(groups["DAN_reward"]["root_ids"])
    ppl = conn.index_of(groups["DAN_punish"]["root_ids"])
    W = conn.W.tocsr()
    sub = abs(W[mb])
    from_pam = np.asarray(sub[:, pam].sum(axis=1)).ravel()
    from_ppl = np.asarray(sub[:, ppl].sum(axis=1)).ravel()
    ids = conn.root_ids[mb]
    approach = ids[(from_ppl > from_pam) & (from_ppl > 0)]
    avoid = ids[(from_pam > from_ppl) & (from_pam > 0)]
    return {
        "MBON_approach": {"rule": "MBON c/ entrada PPL1 > PAM", "root_ids": sorted(int(x) for x in approach)},
        "MBON_avoid": {"rule": "MBON c/ entrada PAM > PPL1", "root_ids": sorted(int(x) for x in avoid)},
    }


def save_groups(groups: dict, path: Path = GROUPS_PATH) -> None:
    Path(path).write_text(json.dumps(groups, indent=1), encoding="utf-8")


def load_groups(conn: Connectome | None = None, path: Path = GROUPS_PATH) -> dict:
    """Lê groups.json; se não existir e houver conectoma, gera e salva."""
    path = Path(path)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if conn is None:
        raise FileNotFoundError(f"{path} ausente; passe o conectoma para gerar")
    g = build_groups(conn)
    save_groups(g, path)
    return g


def indices(conn: Connectome, groups: dict, name: str) -> np.ndarray:
    return conn.index_of(groups[name]["root_ids"])
