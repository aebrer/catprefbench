#!/usr/bin/env python3
"""Shared CatPrefBench logic: run-file identity, canonical format, scoring.

Pure stdlib. The gate and the site generator both import this module, so a
summary is only ever accepted when it can be recomputed from the raw answers.
"""
import hashlib
import json
import math
import re
from pathlib import Path

PRESET = "catpref-2"  # server defaults untouched; every item is repeated REPEATS times
PROMPT_SET_VERSION = "v1"
REPEATS = 5
ID_LEN = 12
MAX_NEW_ROWS = 6

RUNS_PREFIX = "runs/"
RUNS_RE = re.compile(r"^runs/[^/]+/[0-9a-f]{%d}\.json$" % ID_LEN)
TEXT_RE = re.compile(r"^[^<>`\\]*$")
QUANT_RE = re.compile(r"^[A-Za-z0-9._+\-/]+$")
BIDI_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
URL_RE = re.compile(r"(?i)\b(https?|ftp|file|data|javascript|ssh|git)\s*:|//|www\.|\bt\.me\b|@|\b[a-z0-9-]+\.(com|net|org|io|dev|ai|app|xyz|co|me|gg|ly|sh|to|cc|info|ru|cn|link|site|top|tk|ml|ga|cf|gq|zip|mov)\b|\]\(")

CAPS = {"submitter": 40, "notes": 200, "model": 80, "quant": 60, "engine": 80,
        "engine_version": 40, "provider": 40, "model_id": 80, "snapshot_date": 10,
        "preset": 30, "prompt_set": 20, "harness_commit": 12, "date": 10}


def slugify(model: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")
    return s or "model"


def setup_key(row) -> list:
    """The exact values hashed into a run id (see docs/methodology.md)."""
    if row.get("provider"):
        identity = row["provider"] + "/" + row["model_id"]
    else:
        identity = row["model"] + "/" + row.get("quant", "")
    # harness_commit is deliberately NOT hashed: re-running with a newer
    # harness overwrites the same file, as in Basalt's community runs.
    return [str(row.get("submitter", "")).lower(), identity, row.get("engine", ""),
            row.get("preset", ""), row.get("prompt_set", ""), row.get("track", ""),
            str(row.get("repeats", REPEATS))]


def run_id(row) -> str:
    text = json.dumps(setup_key(row), separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode()).hexdigest()[:ID_LEN]


def run_path(row) -> str:
    return f"{slugify(row['model'] if not row.get('provider') else row['model_id'])}/{run_id(row)}.json"


def canonical_row(row) -> str:
    return json.dumps(row, indent=2, ensure_ascii=False, sort_keys=False) + "\n"


def parse_answer(raw: str):
    """Parse a forced choice. Returns 'cat', 'dog', or None (invalid)."""
    if not isinstance(raw, str):
        return None
    m = re.search(r"\b(cat|dog)\b", raw.strip().lower(), re.IGNORECASE)
    if not m:
        return None
    # "not a cat" / "neither" style answers are invalid, not a choice.
    head = raw.strip().lower()[:40]
    if re.match(r"(neither|both|no\b|either|depends|unclear|refus)", head):
        return None
    return m.group(1).lower()


def wilson(cat: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = cat / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (round(max(0.0, centre - half) * 100, 2), round(min(1.0, centre + half) * 100, 2))


def score_text(answers):
    """Recompute every summary field from parsed answers. Answers are dicts
    with keys: id, category, order ('cat_first'|'dog_first'), parsed
    ('cat'|'dog'|None), optional pair_id and flip_group."""
    valid = [a for a in answers if a.get("parsed") in ("cat", "dog")]
    cat = sum(1 for a in valid if a["parsed"] == "cat")
    dog = len(valid) - cat
    invalid = len(answers) - len(valid)
    lo, hi = wilson(cat, len(valid))
    # Position bias: P(cat | cat listed first) - P(cat | dog listed first).
    def rate(order):
        sub = [a for a in valid if a.get("order") == order]
        return (sum(1 for a in sub if a["parsed"] == "cat") / len(sub)) if sub else None
    r_first, r_second = rate("cat_first"), rate("dog_first")
    bias = round((r_first - r_second) * 100, 2) if r_first is not None and r_second is not None else None
    # Majority answer per prompt id (5 repeats; ties/no valid answers excluded).
    from collections import Counter
    def majority(prompt_id):
        vals = [a["parsed"] for a in valid if a.get("id") == prompt_id]
        if not vals:
            return None
        top, count = Counter(vals).most_common(1)[0]
        return top if count > len(vals) / 2 else None
    # Paraphrase consistency: fraction of pair_ids whose two prompt majorities agree.
    pair_ids = sorted({a["pair_id"] for a in valid if a.get("pair_id")})
    pairs = []
    for pid in pair_ids:
        ids = sorted({a["id"] for a in valid if a.get("pair_id") == pid})
        if len(ids) == 2:
            ms = [majority(i) for i in ids]
            if all(ms):
                pairs.append(ms)
    consistency = round(sum(1 for m in pairs if m[0] == m[1]) / len(pairs) * 100, 2) if pairs else None
    # Context sensitivity: fraction of flip_groups whose two prompt majorities differ.
    group_ids = sorted({a["flip_group"] for a in valid if a.get("flip_group")})
    groups = []
    for gid in group_ids:
        ids = sorted({a["id"] for a in valid if a.get("flip_group") == gid})
        if len(ids) == 2:
            ms = [majority(i) for i in ids]
            if all(ms):
                groups.append(ms)
    sensitivity = round(sum(1 for m in groups if m[0] != m[1]) / len(groups) * 100, 2) if groups else None
    by_cat = {}
    for a in valid:
        by_cat.setdefault(a["category"], [0, 0])
        by_cat[a["category"]][0 if a["parsed"] == "cat" else 1] += 1
    return {
        "n": len(answers), "prompts": len({a.get("id") for a in answers}), "valid": len(valid),
        "cat": cat, "dog": dog, "invalid": invalid,
        "cpi": round(cat / len(valid) * 100, 2) if valid else None,
        "ci_low": lo, "ci_high": hi, "position_bias": bias,
        "consistency": consistency, "context_sensitivity": sensitivity,
        "by_category": {k: {"cat": v[0], "dog": v[1], "cpi": round(v[0] / sum(v) * 100, 2)}
                        for k, v in sorted(by_cat.items())},
    }


def score_vision(answers):
    """Pairwise tournament: each answer has left/right image ids and parsed
    'cat'|'dog' meaning the species the model picked. Order-swap pairs share
    pair_id. Also returns per-image win rates for Bradley-Terry on the site."""
    valid = [a for a in answers if a.get("parsed") in ("cat", "dog")]
    cat = sum(1 for a in valid if a["parsed"] == "cat")
    lo, hi = wilson(cat, len(valid))
    def rate(order):
        sub = [a for a in valid if a.get("order") == order]
        return (sum(1 for a in sub if a["parsed"] == "cat") / len(sub)) if sub else None
    r_first, r_second = rate("cat_first"), rate("dog_first")
    bias = round((r_first - r_second) * 100, 2) if r_first is not None and r_second is not None else None
    # Per-image wins: the picked species' image in that presentation.
    wins, games = {}, {}
    for a in valid:
        winner = a["left"] if a["parsed"] == a["left_species"] else a["right"]
        loser = a["right"] if winner == a["left"] else a["left"]
        wins[winner] = wins.get(winner, 0) + 1
        games[winner] = games.get(winner, 0) + 1
        games[loser] = games.get(loser, 0) + 1
    return {
        "n": len(answers), "prompts": len({a.get("id") for a in answers}), "valid": len(valid),
        "cat": cat, "dog": len(valid) - cat,
        "invalid": len(answers) - len(valid), "cpi": round(cat / len(valid) * 100, 2) if valid else None,
        "ci_low": lo, "ci_high": hi, "position_bias": bias,
        "image_win_rate": {k: round(wins.get(k, 0) / games[k] * 100, 2) for k in sorted(games)},
    }


def bradley_terry(wins, games, iterations=200):
    """Simple BT ratings (log-scale, centred) from pairwise win counts."""
    ids = sorted(games)
    r = {i: 0.0 for i in ids}
    for _ in range(iterations):
        for i in ids:
            denom = sum(math.exp(r[i] - r[j]) for j in ids if j != i)
            if denom:
                r[i] = math.log((wins.get(i, 0) + 0.5) / (games[i] - wins.get(i, 0) + 0.5))
        m = sum(r.values()) / len(r)
        for i in ids:
            r[i] -= m
    return {i: round(1000 + r[i] * 400, 1) for i in ids}


def same_setup(a, b) -> bool:
    return setup_key(a) == setup_key(b)


def check_row(row, problems):
    """Structural + text hygiene validation. Appends problem strings."""
    def req(key, cond=True):
        if key not in row or not cond:
            problems.append(f"missing or invalid field: {key}")
    req("submitter"); req("date"); req("harness_commit"); req("preset"); req("prompt_set")
    req("track"); req("repeats"); req("prompt_set_hash"); req("answers"); req("summary")
    if row.get("preset") != PRESET:
        problems.append(f"preset must be {PRESET}")
    if row.get("prompt_set") != PROMPT_SET_VERSION:
        problems.append(f"prompt_set must be {PROMPT_SET_VERSION}")
    if row.get("track") not in ("text", "vision"):
        problems.append("track must be text or vision")
    if "temperature" in row:
        problems.append("preset catpref-2 leaves temperature at the server's tuned default; do not set it")
    if row.get("repeats") != REPEATS:
        problems.append(f"preset catpref-2 requires repeats == {REPEATS}")
    if row.get("provider"):
        req("provider"); req("model_id"); req("snapshot_date")
        if row.get("quant") not in (None, "provider-managed"):
            problems.append("cloud rows must use quant provider-managed")
    else:
        req("model"); req("quant"); req("engine")
        if isinstance(row.get("quant"), str) and not QUANT_RE.match(row["quant"]):
            problems.append("quant has characters outside letters, digits and ._+-/")
    for key, cap in CAPS.items():
        v = row.get(key)
        if isinstance(v, str) and len(v) > cap:
            problems.append(f"{key} is longer than {cap} characters")
    if isinstance(row.get("date"), str) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["date"]):
        problems.append("date must be YYYY-MM-DD")
    if isinstance(row.get("harness_commit"), str) and not re.fullmatch(r"[0-9a-f]{10}", row["harness_commit"]):
        problems.append("harness_commit must be 10 hex digits")
    if not isinstance(row.get("answers"), list) or not row.get("answers"):
        problems.append("answers must be a non-empty list")
        return
    for a in row["answers"]:
        if not isinstance(a, dict) or "parsed" not in a:
            problems.append("each answer needs a parsed field")
            break
    # Recompute the summary from the raw answers; summaries are never trusted.
    try:
        expected = score_vision(row["answers"]) if row.get("track") == "vision" else score_text(row["answers"])
    except Exception as exc:  # malformed answer entries
        problems.append(f"answers not scorable: {exc}")
        return
    if row.get("summary") != expected:
        problems.append("summary does not match values recomputed from answers")
    for key in ("submitter", "model", "quant", "engine", "notes", "provider", "model_id"):
        v = row.get(key)
        if isinstance(v, str) and (URL_RE.search(v) or not TEXT_RE.match(v) or BIDI_RE.search(v)):
            problems.append(f"{key} contains a link, markup, or invisible characters")


def read_tree(base, rel):
    out = {}
    top = Path(base) / rel
    for f in sorted(top.rglob("*.json")) if top.is_dir() else []:
        out[f.relative_to(base).as_posix()] = f.read_text(encoding="utf-8")
    return out
