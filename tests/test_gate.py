import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from catprefbench.core import canonical_row, run_path, score_text
from tools.gate import run_gate


def make_row(submitter="alice", model="TestModel", quant="Q8_0", engine="llama.cpp", track="text"):
    answers = [{"id": "pure-001", "category": "pure", "order": "cat_first", "pair_id": None,
                "flip_group": None, "user_pref": None, "raw": "CAT", "parsed": "cat"}]
    return {"submitter": submitter, "date": "2026-12-23", "harness_commit": "aaaaaaaaaa",
            "preset": "catpref-1", "prompt_set": "v1", "prompt_set_hash": "0" * 64,
            "track": track, "temperature": 0, "model": model, "quant": quant, "engine": engine,
            "engine_version": "", "summary": score_text(answers), "answers": answers, "notes": ""}


def files_for(rows):
    return {f"runs/{run_path(r)}": canonical_row(r) for r in rows}


class GateTests(unittest.TestCase):
    def test_first_run_needs_human(self):
        row = make_row()
        g = run_gate({}, files_for([row]), "alice", [("runs/" + run_path(row), "added")], lambda sha: True)
        self.assertEqual(g.status, "human")

    def test_peer_run_passes(self):
        base = make_row(submitter="bob")
        row = make_row(submitter="alice")
        changed = [("runs/" + run_path(row), "added")]
        g = run_gate(files_for([base]), files_for([row]), "alice", changed, lambda sha: True)
        self.assertEqual(g.status, "pass", g.reasons)

    def test_unknown_commit_fails(self):
        base = make_row(submitter="bob")
        row = make_row(submitter="alice")
        g = run_gate(files_for([base]), files_for([row]), "alice",
                     [("runs/" + run_path(row), "added")], lambda sha: False)
        self.assertEqual(g.status, "fail")

    def test_tampered_summary_fails(self):
        base = make_row(submitter="bob")
        row = make_row(submitter="alice")
        row["summary"] = dict(row["summary"], cpi=99.9)
        g = run_gate(files_for([base]), files_for([row]), "alice",
                     [("runs/" + run_path(row), "added")], lambda sha: True)
        self.assertEqual(g.status, "fail")

    def test_wrong_path_fails(self):
        row = make_row()
        g = run_gate({}, {"runs/wrong/aaaaaaaaaaaa.json": canonical_row(row)}, "alice",
                     [("runs/wrong/aaaaaaaaaaaa.json", "added")], lambda sha: True)
        self.assertEqual(g.status, "fail")


if __name__ == "__main__":
    unittest.main()
