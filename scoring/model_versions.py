"""The list of base models (eval_data/models.csv) and the reading of a model version's name,
<model>__<method>__<data>__<settings>__s<seed>, with __ck<step> for a checkpoint, which scoring/judge_panel.py uses to
find the laboratory of the model that wrote an answer.
"""

import csv
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


MODELS_CSV = ROOT / "eval_data" / "models.csv"


def models():
    """The list of base models, by model key."""
    with open(MODELS_CSV, encoding="utf-8", newline="") as f:
        return {r["key"]: r for r in csv.DictReader(f)}


def parse_version(name):
    parts = name.split("__")
    if len(parts) not in (5, 6) or not parts[4].startswith("s"):
        raise ValueError(f"not a version name: {name!r}")
    out = {"key": parts[0], "method": parts[1], "data": parts[2], "settings": parts[3], "seed": int(parts[4][1:])}
    out["ckpt"] = int(parts[5][2:]) if len(parts) == 6 else None
    return out
