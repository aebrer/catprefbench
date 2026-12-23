#!/usr/bin/env python3
"""Validate every run file under runs/ (stdlib only). CI runs this on PRs and main.

Usage: python3 tools/check_runs.py [runs-dir] [--fix]
--fix rewrites files in canonical house format, then validates.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from catprefbench.core import RUNS_RE, canonical_row, check_row, read_tree, run_path


def main(argv):
    fix = "--fix" in argv
    base = Path(argv[1]) if len(argv) > 1 and not argv[1].startswith("--") else Path("runs")
    files = read_tree(base, ".")
    problems = []
    seen = {}
    for path in sorted(files):
        text = files[path]
        try:
            row = json.loads(text)
        except ValueError:
            problems.append(f"{path}: not valid JSON")
            continue
        if not isinstance(row, dict):
            problems.append(f"{path}: not a JSON object")
            continue
        local = []
        check_row(row, local)
        for p in local:
            problems.append(f"{path}: {p}")
        if local:
            continue
        if run_path(row) != path:
            problems.append(f"{path}: belongs at runs/{run_path(row)} (model folder and setup id)")
        if canonical_row(row) != text:
            if fix:
                (base / path).write_text(canonical_row(row))
            else:
                problems.append(f"{path}: not in house format; run: python3 tools/check_runs.py --fix")
        key = json.dumps([row.get("submitter", "").lower(), row.get("model"), row.get("quant"),
                          row.get("engine"), row.get("track")])
        if key in seen:
            problems.append(f"{path}: duplicate setup of {seen[key]}; update that file instead")
        seen[key] = path
    for p in problems:
        print(" -", p)
    print(f"{'FAIL' if problems else 'OK'}: {len(files)} run files")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
