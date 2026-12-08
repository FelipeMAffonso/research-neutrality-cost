"""Whether a path lies inside an archive/ folder of the results, which the analyses do not read."""

from __future__ import annotations
from pathlib import Path


def is_archived_run_path(path: Path | str) -> bool:
    """Return True if the path lies inside a folder named archive (after the last folder named runs, when the path has
    one).
    """
    parts = [p.lower() for p in Path(path).parts]
    if "runs" in parts:
        idx = len(parts) - 1 - parts[::-1].index("runs")
        return "archive" in parts[idx + 1 :]
    return "archive" in parts
