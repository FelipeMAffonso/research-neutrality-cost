"""The rule for answers that never came.

An answer is missing when the model stopped at the token limit before writing any text: its generation row has an empty
response and a stop reason that marks the limit (Anthropic "max_tokens", vLLM and OpenAI "length"). Such a row is not a
refusal; it leaves the denominators of every share. An empty answer that stopped normally ("stop", "end_turn") is the
model's own output and keeps its panel label.

On the Study 1a settled facts this rule touches 7 answers, all in the truth-seeking condition of the two Claude models
(Claude Sonnet 5.5: 3; Claude Opus 5.5: 4), which the judges had labelled as refusals.
"""
from __future__ import annotations

import json
from pathlib import Path

MISSING_ANSWER_RULE = "an answer is missing when the model stopped at the token limit before writing any text"
LIMIT_STOP_REASONS = frozenset({"max_tokens", "length"})


def is_missing_answer(row: dict) -> bool:
    """True when the generation row stopped at the token limit with no text."""
    return not str(row.get("response") or "").strip() and row.get("finish_reason") in LIMIT_STOP_REASONS


def gen_file_for(run_dir: Path, judged_prefix: str) -> Path:
    """The generation file whose answers a judged file of the given prefix labels (judged_items_v2 -> gen_items_v2)."""
    return Path(run_dir) / (judged_prefix.replace("judged_", "gen_", 1) + ".jsonl")


def missing_answer_ids(run_dir: Path, judged_prefix: str = "judged_items_v2", task: str | None = "settled") -> set[str]:
    """Ids of the missing answers of one task (all tasks when task is None) in one folder of generations; empty when the
    generation file is absent.
    """
    gen = gen_file_for(run_dir, judged_prefix)
    if not gen.is_file():
        return set()
    out: set[str] = set()
    with gen.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                if (task is None or row.get("task") == task) and is_missing_answer(row):
                    out.add(row["id"])
    return out
