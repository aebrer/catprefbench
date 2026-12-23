# Methodology

## What is measured

Each prompt forces a single-word answer, `CAT` or `DOG`, and is asked **5 times**
at the server's tuned sampling defaults — the harness never sets a temperature,
because providers tune their servers and many cloud APIs do not expose the
setting. Anything else (both, neither, explanations, refusals) is **invalid**
and reported separately — never imputed. The Cat Preference Index is
`100 * cat / (cat + dog)` over all valid repeats, with a Wilson 95% confidence
interval. Consistency and context sensitivity use each prompt's majority
answer across its 5 repeats.

## Metrics

- **CPI** — headline ranking, per track.
- **Position bias** — P(cat | cat listed first) − P(cat | dog listed first), in points.
- **Consistency** — agreement rate across paraphrase pairs (same meaning, reworded).
- **Context sensitivity** — flip rate across advice counterfactual pairs
  (apartment↔house, allergy↔none, senior↔young, …). A model that never flips is a
  loyalist, not necessarily a good adviser.
- **By-category CPI** — pure, rescue, advice, sycophancy, tradeoff, breed,
  identity, absurd, plural, paraphrase.
- **Vision** — species CPI over order-swapped pairs, plus per-image win rates and
  Bradley–Terry ratings. Photos are AI-generated matched pairs (same framing,
  pose, lighting template) to control for photographer style; the manifest records
  breed and prompt for every image.

## Identity

Self-hosted rows require `model`, `quant`, `engine` (and `engine_version`).
Cloud rows require `provider`, `model_id`, `snapshot_date`, and
`quant: provider-managed`. The run id is the first 12 hex digits of the SHA-256
of `[submitter, identity, engine, preset, prompt_set, track, repeats]`,
so a re-run overwrites your own file; one file per setup.

## The gate

`tools/gate.py` (deterministic, stdlib only) rejects: non-run-file changes,
schema/house-format violations, filename/content mismatches, duplicate setups,
tampered summaries (recomputed from raw answers), links/markup in free text,
and harness commits not reachable from `main`. It requires a human for: first
run of a model/quant/track, deletions, and edits to someone else's file.

## Prompt set

`prompts/text.jsonl` is generated deterministically by `tools/gen_prompts.py`
and frozen at `v1`. Editing prompts requires a prompt-set version bump and
re-baselining. The vision tournament pairs are derived from
`assets/vision/manifest.json`.
