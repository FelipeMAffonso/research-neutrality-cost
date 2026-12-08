"""Definitions shared by the Study 1a analyses of the prompt conditions: the admitted judges with their laboratories in
rank order (scoring/judge_panel.py), a reader of JSONL files and the list of base models (eval_data/models.csv).
"""

import csv
import json
from pathlib import Path
from scoring import judge_panel  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]


_RANKED, _MAKERS = judge_panel.admitted_panel()


ADMITTED_RANK = [(j, _MAKERS[j]) for j in _RANKED]


def read_jsonl(path):
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_models():
    out = {}
    with (ROOT / "eval_data" / "models.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            out[r["key"]] = r
    return out
