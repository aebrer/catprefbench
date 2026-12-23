#!/usr/bin/env python3
"""Recompute every summary in runs/ from raw answers and rewrite canonically.

Use after a scoring fix. Run ids do not change (harness_commit is not hashed).
Usage: python3 tools/rescore_runs.py [runs-dir]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from catprefbench.core import canonical_row, read_tree, score_text, score_vision


def main(argv):
    base = Path(argv[1]) if len(argv) > 1 else Path("runs")
    for path, text in sorted(read_tree(base, ".").items()):
        row = json.loads(text)
        row["summary"] = score_vision(row["answers"]) if row.get("track") == "vision" else score_text(row["answers"])
        (base / path).write_text(canonical_row(row))
        print(f"rescored {path}: cpi={row['summary']['cpi']} consistency={row['summary'].get('consistency')}")


if __name__ == "__main__":
    main(sys.argv)
