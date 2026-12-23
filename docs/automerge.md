# Auto-merge setup

The `community-review` workflow gates every run PR deterministically. A gate
`pass` is merged automatically **only** when all of these hold:

1. `COMMUNITY_AUTOMERGE` repository variable = `live`
2. A GitHub App is installed on the repo, with `contents: write` and
   `pull-requests: write`, and is a bypass actor on the `main` branch ruleset
3. Repo variables `CAT_PREF_REVIEW_APP_CLIENT_ID` and secret
   `CAT_PREF_REVIEW_APP_PRIVATE_KEY` are set

Without the App, eligible PRs are labelled `community-auto-merge-eligible` and
commented; a maintainer merges. First-of-model runs always need a human.
This mirrors Basalt's `community-review` design, minus the model-review step:
for preference data the recompute-from-raw-answers check is the review.
