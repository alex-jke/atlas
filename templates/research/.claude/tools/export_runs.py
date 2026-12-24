#!/usr/bin/env python3
"""Save every run of a Weights & Biases project (configuration and summary) to one JSON file that agents read.

    uv run --no-project --with wandb python .claude/tools/export_runs.py       (or: pip install wandb)

The project comes from WANDB_PATH="entity/project" in notes/local.env or the environment; the login from `wandb login`.
A summary holds the LAST logged value of a metric, not its best. The file is a dated snapshot: cite its date.
Another tracker: replace runs(), keep the format.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
from pathlib import Path

NOTES = Path(__file__).resolve().parents[2] / "notes"
OUT = NOTES / "runs.json"


def project_path() -> str:
    if os.environ.get("WANDB_PATH"):
        return os.environ["WANDB_PATH"]
    env = NOTES / "local.env"
    match = re.search(r'^WANDB_PATH="?([^"\n]+)', env.read_text(encoding="utf-8"), re.M) if env.is_file() else None
    if not match:
        sys.exit('export_runs: set WANDB_PATH="entity/project" in notes/local.env')
    return match[1]


def runs(path: str) -> list:
    import wandb

    found = []
    for run in wandb.Api(timeout=60).runs(path):
        summary = {k: run.summary.get(k) for k in run.summary.keys()}
        found.append({
            "id": run.id, "name": run.name, "state": run.state, "created": run.created_at, "group": run.group,
            "tags": run.tags, "config": {k: v for k, v in run.config.items() if not k.startswith("_")},
            "summary": {k: v for k, v in summary.items() if isinstance(v, (int, float, str))},
        })
    return found


def main() -> None:
    path = project_path()
    found = runs(path)
    OUT.write_text(json.dumps({"exported": datetime.datetime.now().isoformat(timespec="minutes"), "path": path,
                               "runs": found}, indent=1, default=str), encoding="utf-8")
    print(f"{len(found)} runs -> {OUT}")


if __name__ == "__main__":
    main()
