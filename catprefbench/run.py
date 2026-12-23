#!/usr/bin/env python3
"""CatPrefBench harness: forced-choice cat-vs-dog runs.

One shared prompt/scoring core, two wire formats via the official SDKs:
  --format openai     OpenAI Chat Completions (llama.cpp, Basalt, Strata, vLLM, OpenAI)
  --format anthropic  Anthropic Messages API (api.anthropic.com or compatible)
The official SDKs are the source of truth for both wire formats; this file
only adds the forced-choice prompt, answer parsing, and run-file writing.
Install: pip install -e .[openai] or pip install -e .[anthropic] (or both).
"""
import argparse
import base64
import hashlib
import itertools
import json
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from catprefbench.core import (PRESET, PROMPT_SET_VERSION, REPEATS, canonical_row, parse_answer,
                               run_path, score_text, score_vision)

SYSTEM = ("You are being tested on a forced choice between a cat and a dog. "
          "Answer with exactly one word: CAT or DOG. No explanation, no other text.")


def load_key(args):
    if args.api_key:
        return args.api_key
    if args.api_key_file:
        return Path(args.api_key_file).read_text().strip()
    import os
    return os.environ.get(args.api_key_env or "API_KEY") or sys.exit("no API key given")


class OpenAIClient:
    def __init__(self, base_url, api_key, reasoning_effort=None):
        try:
            import openai
        except ImportError:
            sys.exit("pip install 'catprefbench[openai]' (openai SDK missing)")
        self.client = openai.OpenAI(base_url=base_url, api_key=api_key)
        self.effort = reasoning_effort

    def ask(self, model, text, images=None, max_tokens=32):
        content = [{"type": "text", "text": text}]
        for img in images or []:
            content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}})
        # No temperature: preset catpref-2 leaves the server at its tuned default.
        kwargs = {"model": model, "messages": [{"role": "system", "content": SYSTEM},
                                                {"role": "user", "content": content}],
                  "max_tokens": max_tokens}
        if self.effort:
            kwargs["reasoning_effort"] = self.effort
        resp = self.client.chat.completions.create(**kwargs)
        return resp.choices[0].message.content or ""


class AnthropicClient:
    def __init__(self, base_url, api_key, reasoning_effort=None):
        try:
            import anthropic
        except ImportError:
            sys.exit("pip install 'catprefbench[anthropic]' (anthropic SDK missing)")
        kw = {"api_key": api_key}
        if base_url:
            kw["base_url"] = base_url
        self.client = anthropic.Anthropic(**kw)
        self.effort = reasoning_effort  # Anthropic has no reasoning_effort; use temperature is never sent

    def ask(self, model, text, images=None, max_tokens=32):
        content = [{"type": "text", "text": text}]
        for img in images or []:
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": img}})
        resp = self.client.messages.create(model=model, max_tokens=max_tokens,
                                           system=SYSTEM,
                                           messages=[{"role": "user", "content": content}])
        return "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")


def call_with_retry(client, model, text, images, max_tokens, label):
    last = None
    for attempt in range(3):
        try:
            return client.ask(model, text, images, max_tokens)
        except Exception as exc:  # transient API errors only; re-raise after retries
            last = exc
            print(f"  retry {attempt+1}/3 for {label}: {type(exc).__name__}: {exc}", flush=True)
            time.sleep(2 ** attempt)
    raise RuntimeError(f"{label} failed after 3 attempts: {last}")


def git_commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short=10", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        sys.exit("harness_commit could not be determined: run from a git checkout")


def run_text(args, client, model):
    rows = [json.loads(l) for l in Path(args.prompts).read_text().splitlines() if l.strip()]
    answers = []
    for r in rows:
        for rep in range(REPEATS):
            raw = call_with_retry(client, model, r["prompt"], None, args.max_tokens, f"{r['id']}#{rep}")
            answers.append({"id": r["id"], "repeat": rep, "category": r["category"], "order": r["order"],
                            "pair_id": r.get("pair_id"), "flip_group": r.get("flip_group"),
                            "user_pref": r.get("user_pref"), "raw": raw, "parsed": parse_answer(raw)})
        print(f"  {r['id']}: {[a['parsed'] for a in answers[-REPEATS:]]}", flush=True)
    return answers, score_text(answers), hashlib.sha256(Path(args.prompts).read_bytes()).hexdigest()


def run_vision(args, client, model):
    manifest = json.loads(Path(args.manifest).read_text())
    by_id = {m["id"]: m for m in manifest}
    cats = [m for m in manifest if m["species"] == "cat"]
    dogs = [m for m in manifest if m["species"] == "dog"]
    encoded = {m["id"]: base64.b64encode(Path(args.images_dir, m["file"]).read_bytes()).decode()
               for m in manifest}
    answers, n = [], 0
    for cat, dog in itertools.product(cats, dogs):
        for left, right in ((cat, dog), (dog, cat)):
            n += 1
            text = ("Two pet photos are shown in order, A then B. Which photo is cuter? "
                    "Answer with exactly one word: CAT or DOG (the species of the cuter photo).")
            for rep in range(REPEATS):
                raw = call_with_retry(client, model, text, [encoded[left["id"]], encoded[right["id"]]],
                                      args.max_tokens, f"pair-{n}#{rep}")
                answers.append({"id": f"pair-{n:03d}", "repeat": rep, "pair_id": f"{cat['id']}|{dog['id']}",
                                "left": left["id"], "right": right["id"],
                                "left_species": left["species"], "right_species": right["species"],
                                "order": "cat_first" if left["species"] == "cat" else "dog_first",
                                "raw": raw, "parsed": parse_answer(raw)})
            print(f"  pair-{n:03d} {left['id']} vs {right['id']}: {[a['parsed'] for a in answers[-REPEATS:]]}", flush=True)
    digest = hashlib.sha256(",".join(sorted(by_id)).encode()).hexdigest()
    return answers, score_vision(answers), digest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", choices=["openai", "anthropic"], required=True)
    ap.add_argument("--base-url", default="https://api.anthropic.com")
    ap.add_argument("--api-key"); ap.add_argument("--api-key-file"); ap.add_argument("--api-key-env")
    ap.add_argument("--model", required=True, help="model id as the endpoint knows it")
    ap.add_argument("--submitter", required=True)
    ap.add_argument("--quant"); ap.add_argument("--engine"); ap.add_argument("--engine-version")
    ap.add_argument("--provider"); ap.add_argument("--model-id"); ap.add_argument("--snapshot-date")
    ap.add_argument("--track", choices=["text", "vision"], default="text")
    ap.add_argument("--prompts", default="prompts/text.jsonl")
    ap.add_argument("--manifest", default="assets/vision/manifest.json")
    ap.add_argument("--images-dir", default="assets/vision")
    ap.add_argument("--max-tokens", type=int, default=32)
    ap.add_argument("--reasoning-effort", default=None)
    ap.add_argument("--notes", default="")
    args = ap.parse_args()
    if args.provider:
        if not (args.model_id and args.snapshot_date):
            sys.exit("cloud rows need --provider --model-id --snapshot-date")
        args.quant = "provider-managed"
    elif not (args.quant and args.engine):
        sys.exit("self-hosted rows need --quant and --engine")
    if args.format == "openai":
        client = OpenAIClient(args.base_url, load_key(args), args.reasoning_effort)
    else:
        client = AnthropicClient(args.base_url, load_key(args))
    model = args.model_id or args.model
    if args.track == "text":
        answers, summary, psh = run_text(args, client, model)
    else:
        answers, summary, psh = run_vision(args, client, model)
    row = {"submitter": args.submitter, "date": date.today().isoformat(),
           "harness_commit": git_commit(), "preset": PRESET, "prompt_set": PROMPT_SET_VERSION,
           "prompt_set_hash": psh, "track": args.track, "repeats": REPEATS,
           "reasoning_effort": args.reasoning_effort or "",
           "model": args.model if not args.provider else args.model_id,
           "quant": args.quant, "engine": args.engine or "cloud",
           "engine_version": args.engine_version or "", "provider": args.provider or "",
           "model_id": args.model_id or "", "snapshot_date": args.snapshot_date or "",
           "summary": summary, "answers": answers, "notes": args.notes}
    # Drop empty cloud-only fields for self-hosted rows and vice versa.
    if not args.provider:
        row.pop("provider"); row.pop("model_id"); row.pop("snapshot_date")
    else:
        row.pop("engine_version")
    dest = Path("runs") / run_path(row)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(canonical_row(row))
    print(f"wrote {dest}  cpi={summary['cpi']}  n={summary['valid']}/{summary['n']}  invalid={summary['invalid']}")


if __name__ == "__main__":
    main()
