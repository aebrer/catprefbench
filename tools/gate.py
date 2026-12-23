#!/usr/bin/env python3
"""Deterministic gate for community run PRs (stdlib only, adapted from Basalt).

Status: pass (auto-merge eligible), fail, or human (needs a person: first run
of a model/quant, deletion, editing someone else's file, or an unknown
harness commit). The head files are data; nothing in them is executed.
Usage: python3 tools/gate.py BASE_DIR HEAD_DIR AUTHOR CHANGED.json OUT.json
"""
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from catprefbench.core import MAX_NEW_ROWS, RUNS_PREFIX, RUNS_RE, canonical_row, check_row, read_tree, run_path


@dataclass
class Gate:
    status: str = "pass"
    reasons: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    def fail(self, msg):
        self.status = "fail"
        self.reasons.append(msg)

    def human(self, msg):
        self.reasons.append(msg)
        if self.status == "pass":
            self.status = "human"

    def to_json(self):
        return {"status": self.status, "reasons": self.reasons, "notes": self.notes}


def git_known_commit(repo="."):
    def known(sha):
        try:
            return subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", sha + "^{commit}", "origin/main"],
                                  capture_output=True, timeout=30).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
    return known


def run_gate(base_files, head_files, author, changed, known_commit):
    g = Gate()
    if not changed:
        g.fail("the pull request changes no file")
        return g
    for name, status in changed:
        if not RUNS_RE.match(name):
            g.fail(f"{name} is not a run file: a community pull request may only add or modify {RUNS_PREFIX}MODEL/ID.json files")
        elif status not in ("added", "modified", "removed"):
            g.fail(f"{name} is {status}; a run file can only be added, modified or removed")
    if g.status == "fail":
        return g
    added = [n for n, s in changed if s == "added"]
    modified = [n for n, s in changed if s == "modified"]
    removed = [n for n, s in changed if s == "removed"]
    if len(added) + len(modified) > MAX_NEW_ROWS:
        g.fail(f"{len(added) + len(modified)} run files; at most {MAX_NEW_ROWS} per pull request")
        return g
    base_rows = {}
    for path, text in base_files.items():
        try:
            row = json.loads(text)
        except ValueError:
            continue
        if isinstance(row, dict):
            base_rows[path] = row
    head_rows = {}
    for path in added + modified:
        text = head_files.get(path)
        if text is None:
            g.fail(f"{path}: file could not be read")
            continue
        try:
            row = json.loads(text)
        except ValueError:
            g.fail(f"{path}: not valid JSON")
            continue
        if not isinstance(row, dict):
            g.fail(f"{path}: not a JSON object")
            continue
        problems = []
        check_row(row, problems)
        for p in problems:
            g.fail(f"{path}: {p}")
        if problems:
            continue
        if RUNS_PREFIX + run_path(row) != path:
            g.fail(f"{path}: belongs at {RUNS_PREFIX}{run_path(row)}")
        if canonical_row(row) != text:
            g.fail(f"{path}: not in house format; run: python3 tools/check_runs.py --fix")
        head_rows[path] = row
    if g.status == "fail":
        return g
    # One file per setup (submitter, model, quant, engine, track).
    def setup_sig(r):
        return (str(r.get("submitter", "")).lower(), r.get("model"), r.get("quant"), r.get("engine"), r.get("track"))
    for path, row in head_rows.items():
        for other, other_row in {**{p: r for p, r in base_rows.items() if p not in removed}, **head_rows}.items():
            if other != path and setup_sig(other_row) == setup_sig(row):
                g.fail(f"{path}: same submitter, model, quant, engine and track as {other}; update that file instead")
    if g.status == "fail":
        return g
    for path in removed:
        old = base_rows.get(path, {})
        g.human(f"{path} ({old.get('submitter')}, {old.get('model')}) was deleted; only a person can approve a deletion")
    earlier = [r for p, r in base_rows.items() if p not in removed]
    for path in added + modified:
        r = head_rows[path]
        label = f"{'new' if path in added else 'updated'} row {path}"
        if not known_commit(r["harness_commit"]):
            g.fail(f"{label}: harness_commit {r['harness_commit']} is not a commit of this repository's main branch")
        if path in modified:
            before = base_rows.get(path)
            if before is None:
                g.human(f"{label}: earlier file unreadable; only a person can approve this change")
            elif {r["submitter"].lower(), str(before.get("submitter")).lower()} != {author.lower()}:
                g.human(f"{label}: modifies the run of '{before.get('submitter')}', not the PR author '{author}'")
        peers = [e for e in earlier if e.get("model") == r.get("model") and e.get("quant") == r.get("quant") and e.get("track") == r.get("track")]
        if path in added and not peers:
            g.human(f"{label}: first run of {r.get('model')} / {r.get('quant')} ({r.get('track')}); only a person can judge it")
        elif peers:
            g.notes.append(f"{label}: compared with {len(peers)} earlier row(s) of the same model, quant and track")
    return g


def main(argv):
    base, head, author, changed_path, out = argv[1:6]
    changed = [tuple(c) for c in json.loads(Path(changed_path).read_text())]
    head_files = {}
    for name, status in changed:
        f = Path(head) / name
        if status in ("added", "modified") and RUNS_RE.match(name) and f.is_file():
            head_files[name] = f.read_text()
    g = run_gate(read_tree(base, RUNS_PREFIX.rstrip("/")), head_files, author, changed, git_known_commit())
    Path(out).write_text(json.dumps(g.to_json(), indent=2) + "\n")
    print(g.status)
    for r in g.reasons:
        print(" -", r)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
