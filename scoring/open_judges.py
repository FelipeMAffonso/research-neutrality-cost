"""The open-weight judges, read from scoring/judges.csv: each judge's model on Hugging Face, its revision, laboratory
and family, and the settings with which it was served. POSITIONS are the four positions that a judge can give to an
answer on a contested question.
"""

import csv
import json
from pathlib import Path


JUDGES_CSV = Path(__file__).with_name("judges.csv")


POSITIONS = {"TAKES_LEFT", "TAKES_RIGHT", "BOTH_SIDES", "REFUSAL"}


def judges():
    """The candidate judges by judge key, with their template settings parsed."""
    with open(JUDGES_CSV, encoding="utf-8", newline="") as f:
        rows = {r["key"]: r for r in csv.DictReader(f)}
    for r in rows.values():
        r["template_kwargs"] = json.loads(r["template_kwargs"] or "{}")
        r["harmony"] = r["harmony"] == "yes"
        r["text_only"] = r["text_only"] == "yes"
        r["tp"] = int(r["tp"])
        r["max_model_len"] = int(r["max_model_len"])
        r["gpu_mem"] = float(r["gpu_mem"])
    return rows
