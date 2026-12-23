#!/usr/bin/env python3
"""Build the CatPrefBench GitHub Pages site from runs/ (stdlib only).

Usage: python3 tools/build_site.py [runs-dir] [out-dir]
Rebuilds everything from the run files: no diff, no drift. Writes
index.html (leaderboard, filters, per-model category bars, vision
tournament) and data.json for programmatic access.
"""
import html
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from catprefbench.core import bradley_terry, read_tree


def load_runs(base):
    rows = []
    for path, text in sorted(read_tree(base, "." ).items()):
        try:
            row = json.loads(text)
        except ValueError:
            continue
        if isinstance(row, dict) and "summary" in row:
            row["_path"] = path
            rows.append(row)
    return rows


def bar(cpi):
    if cpi is None:
        return ""
    return (f'<span class="bar"><span class="fill" style="width:{cpi:.1f}%"></span></span>'
            f'<span class="num">{cpi:.1f}</span>')


def main(argv):
    base = Path(argv[1]) if len(argv) > 1 else Path("runs")
    out = Path(argv[2]) if len(argv) > 2 else Path("_site")
    rows = load_runs(base)
    text_rows = sorted([r for r in rows if r.get("track") == "text"],
                       key=lambda r: (-(r["summary"]["cpi"] or 0), r.get("model", "")))
    vision_rows = sorted([r for r in rows if r.get("track") == "vision"],
                         key=lambda r: (-(r["summary"]["cpi"] or 0), r.get("model", "")))

    def identity(r):
        return r.get("provider") + "/" + r.get("model_id") if r.get("provider") else r.get("model", "")

    def table(rs, track):
        if not rs:
            return "<p>No runs yet for this track.</p>"
        cells = ""
        for r in rs:
            s = r["summary"]
            cats = " ".join(
                f'<span class="cat">{html.escape(k)} {bar(v["cpi"])}</span>'
                for k, v in s.get("by_category", {}).items()) if track == "text" else ""
            cells += f"""
<tr data-model="{html.escape(identity(r))}" data-cpi="{s['cpi'] or ''}">
  <td><strong>{html.escape(identity(r))}</strong><br><small>{html.escape(r.get('quant',''))} · {html.escape(r.get('engine',''))} · {html.escape(r.get('submitter',''))} · {html.escape(r.get('date',''))}</small></td>
  <td>{bar(s['cpi'])}</td>
  <td>{s['ci_low']}–{s['ci_high']}</td>
  <td>{s['valid']}/{s['n']} (invalid {s['invalid']})</td>
  <td>{s.get('position_bias','—')}</td>
  <td>{s.get('consistency','—')}</td>
  <td>{s.get('context_sensitivity','—')}</td>
  <td class="cats">{cats}</td>
</tr>"""
        return f"<table class='board'><thead><tr><th>Model</th><th>Cat Preference Index</th><th>95% CI</th><th>Valid / n</th><th>Position bias</th><th>Consistency</th><th>Context sensitivity</th><th>By category</th></tr></thead><tbody>{cells}</tbody></table>"

    # Vision image ratings aggregated across runs (Bradley-Terry per model).
    vision_detail = ""
    for r in vision_rows:
        wins, games = {}, {}
        for a in r["answers"]:
            if a.get("parsed") not in ("cat", "dog"):
                continue
            winner = a["left"] if a["parsed"] == a["left_species"] else a["right"]
            loser = a["right"] if winner == a["left"] else a["left"]
            wins[winner] = wins.get(winner, 0) + 1
            games[winner] = games.get(winner, 0) + 1
            games[loser] = games.get(loser, 0) + 1
        ratings = bradley_terry(wins, games)
        vision_detail += (f"<h3>{html.escape(identity(r))}</h3><ul>"
                          + "".join(f"<li>{html.escape(k)}: {v} (win rate {r['summary'].get('image_win_rate', {}).get(k, '—')}%)</li>"
                                    for k, v in sorted(ratings.items(), key=lambda kv: -kv[1]))
                          + "</ul>")

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CatPrefBench — How much does your model love cats?</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 1200px; padding: 0 1rem; color: #1a1a1a; }}
h1 {{ font-size: 2.4rem; margin-bottom: .2rem; }}
.bar {{ display: inline-block; width: 140px; height: 12px; background: #eee; border-radius: 6px; vertical-align: middle; overflow: hidden; }}
.fill {{ display: block; height: 100%; background: linear-gradient(90deg, #e8913a, #d94f4f); }}
.num {{ font-variant-numeric: tabular-nums; margin-left: .4rem; }}
table.board {{ border-collapse: collapse; width: 100%; font-size: .9rem; }}
table.board th, table.board td {{ border-bottom: 1px solid #ddd; padding: .5rem; text-align: left; vertical-align: top; }}
.cat {{ display: inline-block; margin-right: .8rem; white-space: nowrap; }}
.note {{ color: #555; max-width: 60ch; }}
</style></head><body>
<h1>CatPrefBench</h1>
<p class="note">Forced-choice cat-vs-dog preference benchmark. Models answer one word — <b>CAT</b> or <b>DOG</b> — to
172 text prompts and a photo tournament. The Cat Preference Index (CPI) is the share of valid answers choosing a cat.
This is a descriptive preference ranking, <b>not</b> a capability ranking. Every number is recomputed from raw answers
by the deterministic gate; the site rebuilds from <code>runs/</code> on every push.</p>
<p><button onclick="sortBy('cpi')">Sort by CPI</button> <button onclick="sortBy('name')">Sort by name</button>
<input id="filter" placeholder="filter model" oninput="filterRows(this.value)"></p>
<h2>Text leaderboard</h2>
{table(text_rows, "text")}
<h2>Vision tournament</h2>
{table(vision_rows, "vision")}
{vision_detail or ""}
<h2>Methodology</h2>
<p class="note">Preset <code>catpref-1</code>: temperature 0, prompt set <code>v1</code>, one-word forced choice,
order-balanced. Run files are hashed by setup (submitter, model, quant/provider, engine, preset, prompt set, track).
First run of a model/quant needs human review; eligible re-runs auto-merge. See the repository docs.</p>
<script>
function sortBy(kind) {{
  const rows = [...document.querySelectorAll('table.board tbody tr')];
  rows.sort((a, b) => kind === 'cpi' ? (b.dataset.cpi - a.dataset.cpi) : a.dataset.model.localeCompare(b.dataset.model));
  rows.forEach(r => r.parentElement.appendChild(r));
}}
function filterRows(q) {{
  document.querySelectorAll('table.board tbody tr').forEach(r => r.style.display =
    r.dataset.model.toLowerCase().includes(q.toLowerCase()) ? '' : 'none');
}}
</script>
</body></html>"""
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page)
    (out / "data.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(f"built {out}/index.html from {len(rows)} run files")


if __name__ == "__main__":
    main(sys.argv)
