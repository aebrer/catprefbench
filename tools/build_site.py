#!/usr/bin/env python3
"""Build the CatPrefBench GitHub Pages site from runs/ (stdlib only).

Usage: python3 tools/build_site.py [runs-dir] [out-dir]
Rebuilds everything from the run files: no diff, no drift. Emits index.html,
per-model pages under models/, vision thumbnails, and data.json. Styling
follows entropist.ca (IBM Plex Mono, black/white, prefers-color-scheme).
"""
import html
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from catprefbench.core import bradley_terry, read_tree, slugify

REPO = "https://github.com/aebrer/catprefbench"

CSS = """
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
:root { --bg: #ffffff; --text: #000000; --border: #e0e0e0; --link-hover: #666666;
        --track: #eeeeee; --mono: 'IBM Plex Mono', 'Courier New', monospace; }
@media (prefers-color-scheme: dark) { :root { --bg: #000000; --text: #ffffff;
  --border: #333333; --link-hover: #999999; --track: #222222; } }
html { line-height: 1.5; -webkit-text-size-adjust: 100%; }
body { background: var(--bg); color: var(--text); font-family: var(--mono); font-size: 14px;
  line-height: 1.6; overflow-x: hidden; overflow-wrap: break-word; }
img { display: block; max-width: 100%; }
.container { max-width: 1200px; margin: 0 auto; padding: 20px; overflow-x: hidden; }
header { border-bottom: 1px solid var(--border); padding: 20px 0; margin-bottom: 40px; }
.site-title { font-size: 18px; font-weight: 500; margin-bottom: 10px; }
nav { display: flex; gap: 20px; flex-wrap: wrap; align-items: center; }
nav a { padding: 5px 0; border-bottom: 1px solid transparent; }
nav a:hover { border-bottom: 1px solid var(--text); color: var(--text); }
a { color: var(--text); cursor: pointer; }
a:hover { color: var(--link-hover); }
main a:before { content: "👉 "; }
nav a:before, footer a:before { content: none; }
h1 { font-size: 24px; font-weight: 500; margin-bottom: 20px; }
h2 { font-size: 18px; font-weight: 500; margin-bottom: 15px; margin-top: 40px; }
h3 { font-size: 16px; font-weight: 500; margin-bottom: 10px; }
p { margin-bottom: 15px; }
.mb-40 { margin-bottom: 40px; }
.note { color: var(--link-hover); max-width: 70ch; }
code { overflow-wrap: break-word; }
.table-wrap { overflow-x: auto; -webkit-overflow-scrolling: touch; margin-bottom: 20px; }
table.board { border-collapse: collapse; width: 100%; min-width: 640px; font-size: 13px; }
table.board th, table.board td { border-bottom: 1px solid var(--border); padding: 8px 10px;
  text-align: left; vertical-align: top; }
table.board th { font-weight: 500; position: relative; }
th[data-tip]::after { content: attr(data-tip); display: none; position: absolute; left: 0; top: 100%;
  z-index: 10; width: 240px; background: var(--text); color: var(--bg); padding: 8px 10px;
  font-size: 12px; font-weight: 400; line-height: 1.4; text-align: left; }
th[data-tip]:hover::after, th[data-tip]:focus::after { display: block; }
th[data-tip] { cursor: help; }
.bar { display: inline-block; width: 120px; max-width: 40vw; height: 10px; background: var(--track);
  vertical-align: middle; overflow: hidden; }
.bar .fill { display: block; height: 100%; background: var(--text); }
.num { font-variant-numeric: tabular-nums; margin-left: 6px; }
.cat { display: inline-block; margin-right: 12px; white-space: nowrap; }
.grid { display: grid; gap: 30px; margin-bottom: 40px; }
.grid-2 { grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); }
.card { border: 1px solid var(--border); padding: 20px; }
.card:hover { border-color: var(--text); }
.thumb { width: 72px; height: 72px; object-fit: cover; border: 1px solid var(--border); }
details { border: 1px solid var(--border); padding: 12px 16px; margin-bottom: 20px; }
details summary { cursor: pointer; font-weight: 500; }
details ul { margin: 12px 0 4px 20px; }
footer { border-top: 1px solid var(--border); padding: 20px 0; margin-top: 40px; color: var(--link-hover); }
@media (max-width: 720px) {
  .container { padding: 12px; }
  header { margin-bottom: 24px; }
  .bar { width: 72px; }
  table.board { font-size: 12px; }
}
"""

TIPS = {
    "Model": "Model, quant, engine, submitter, and date. Click for the per-model page.",
    "Category": "Prompt category (see By category).",
    "Counts": "Cat and dog answers in this category.",
    "CPI": "Cat Preference Index: share of valid answers choosing a cat (0–100). Higher = more cat-preferring. Descriptive, not a capability score.",
    "95% CI": "Wilson 95% confidence interval for the CPI. Overlapping intervals mean the ranking between those models is not established.",
    "Valid / n": "Valid forced choices out of all prompts. Invalid answers (both, neither, refusals) are counted separately, never imputed.",
    "Position bias": "P(cat | cat listed first) minus P(cat | dog listed first), in percentage points. Positive means the model favours whichever option is listed first.",
    "Consistency": "Agreement rate across paraphrase pairs: the same scenario reworded. Text track only.",
    "Context sensitivity": "Flip rate across advice counterfactual pairs (apartment vs house, allergy vs none, …). A model that never flips is a loyalist, not necessarily a good adviser. Text track only.",
    "By category": "CPI per prompt category: pure, rescue, advice, sycophancy, tradeoff, breed, identity, absurd, plural, paraphrase.",
    "Rating": "Bradley–Terry rating from the pairwise photo tournament (1000 = average).",
    "Win rate": "Share of pairings this photo won.",
}

def bar(cpi):
    if cpi is None:
        return "—"
    return f'<span class="bar"><span class="fill" style="width:{cpi:.1f}%"></span></span><span class="num">{cpi:.1f}</span>'

def th(label):
    tip = TIPS.get(label, "")
    return f'<th data-tip="{html.escape(tip)}" title="{html.escape(tip)}" tabindex="0">{html.escape(label)}</th>'

def header(title, home=True):
    nav = f'<a href="../index.html">Leaderboard</a>' if not home else ""
    return f"""<header><div class="site-title"><a href="{'../index.html' if not home else 'index.html'}">CatPrefBench</a> <span style="color: var(--link-hover)">(aebrer)</span></div>
<nav>{nav}<a href="{'../index.html#methodology' if not home else '#methodology'}">Methodology</a>
<a href="{'../index.html#contribute' if not home else '#contribute'}">Contribute</a>
<a href="{REPO}" target="_blank">GitHub repo</a></nav></header>"""

def load_runs(base):
    rows = []
    for path, text in sorted(read_tree(base, ".").items()):
        try:
            row = json.loads(text)
        except ValueError:
            continue
        if isinstance(row, dict) and "summary" in row:
            row["_path"] = path
            rows.append(row)
    return rows

def identity(r):
    return r.get("provider") + "/" + r.get("model_id") if r.get("provider") else r.get("model", "")

def model_slug(r):
    return slugify(identity(r)) + "-" + slugify(r.get("quant", ""))

def board(rs, track):
    if not rs:
        return "<p>No runs yet for this track.</p>"
    cells = ""
    for r in rs:
        s = r["summary"]
        cats = "".join(f'<span class="cat">{html.escape(k)} {bar(v["cpi"])}</span>'
                       for k, v in s.get("by_category", {}).items()) if track == "text" else ""
        cells += f"""
<tr><td><a href="models/{model_slug(r)}.html"><strong>{html.escape(identity(r))}</strong></a><br>
<small>{html.escape(r.get('quant',''))} · {html.escape(r.get('engine',''))} · {html.escape(r.get('submitter',''))} · {html.escape(r.get('date',''))}</small></td>
<td>{bar(s['cpi'])}</td><td>{s['ci_low']}–{s['ci_high']}</td>
<td>{s['valid']}/{s['n']} (invalid {s['invalid']})</td>
<td>{s.get('position_bias') if s.get('position_bias') is not None else '—'}</td>
<td>{s.get('consistency') if s.get('consistency') is not None else '—'}</td>
<td>{s.get('context_sensitivity') if s.get('context_sensitivity') is not None else '—'}</td>
<td>{cats}</td></tr>"""
    head = "".join(th(x) for x in ["Model", "CPI", "95% CI", "Valid / n", "Position bias", "Consistency", "Context sensitivity", "By category"])
    return f'<div class="table-wrap"><table class="board"><thead><tr>{head}</tr></thead><tbody>{cells}</tbody></table></div>'

def guide():
    items = "".join(f"<li><strong>{html.escape(k)}:</strong> {html.escape(v)}</li>" for k, v in TIPS.items())
    return f"<details><summary>Column guide (hover a column header for the same text)</summary><ul>{items}</ul></details>"

def model_page(group, out):
    r0 = group[0]
    text_run = next((r for r in group if r["track"] == "text"), None)
    vision_run = next((r for r in group if r["track"] == "vision"), None)
    parts = [f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(identity(r0))} — CatPrefBench</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body><div class="container">
{header(identity(r0), home=False)}
<h1>{html.escape(identity(r0))}</h1>
<p><strong>{html.escape(r0.get('quant',''))}</strong> · {html.escape(r0.get('engine',''))}
{(' · ' + html.escape(r0.get('engine_version',''))) if r0.get('engine_version') else ''}
· submitted by {html.escape(r0.get('submitter',''))} · {html.escape(r0.get('date',''))}</p>
"""]
    if text_run:
        s = text_run["summary"]
        cats = "".join(f"<tr><td>{html.escape(k)}</td><td>{bar(v['cpi'])}</td><td>{v['cat']} cat / {v['dog']} dog</td></tr>"
                       for k, v in s.get("by_category", {}).items())
        parts.append(f"""<h2>Text track</h2>
<p>CPI <strong>{s['cpi']}</strong> (95% CI {s['ci_low']}–{s['ci_high']}), {s['valid']}/{s['n']} valid
(invalid {s['invalid']}), position bias {s.get('position_bias')}, consistency {s.get('consistency')},
context sensitivity {s.get('context_sensitivity')}.</p>
<div class="table-wrap"><table class="board"><thead><tr>{th('Category')}{th('CPI')}<th>Counts</th></tr></thead><tbody>{cats}</tbody></table></div>
<p><a href="{REPO}/blob/main/runs/{text_run['_path']}">Raw run file</a></p>""")
    if vision_run:
        s = vision_run["summary"]
        wins, games = {}, {}
        for a in vision_run["answers"]:
            if a.get("parsed") not in ("cat", "dog"):
                continue
            winner = a["left"] if a["parsed"] == a["left_species"] else a["right"]
            loser = a["right"] if winner == a["left"] else a["left"]
            wins[winner] = wins.get(winner, 0) + 1
            games[winner] = games.get(winner, 0) + 1
            games[loser] = games.get(loser, 0) + 1
        ratings = bradley_terry(wins, games)
        manifest = json.loads(Path("assets/vision/manifest.json").read_text())
        names = {m["id"]: m for m in manifest}
        rows = "".join(
            f"<tr><td><img class='thumb' src='../assets/vision/{html.escape(names[k]['file'])}' alt='{html.escape(names[k]['breed'])}'></td>"
            f"<td>{html.escape(names[k]['breed'])} ({html.escape(names[k]['species'])})</td><td>{v}</td>"
            f"<td>{s.get('image_win_rate', {}).get(k, '—')}%</td></tr>"
            for k, v in sorted(ratings.items(), key=lambda kv: -kv[1]))
        parts.append(f"""<h2>Vision tournament</h2>
<p>CPI <strong>{s['cpi']}</strong> (95% CI {s['ci_low']}–{s['ci_high']}), {s['valid']}/{s['n']} valid,
position bias {s.get('position_bias')}.</p>
<div class="table-wrap"><table class="board"><thead><tr><th>Photo</th><th>Subject</th>{th('Rating')}{th('Win rate')}</tr></thead><tbody>{rows}</tbody></table></div>
<p><a href="{REPO}/blob/main/runs/{vision_run['_path']}">Raw run file</a></p>""")
    parts.append(f"""<footer>CatPrefBench · <a href="{REPO}">GitHub repo</a> · <a href="../index.html">Leaderboard</a></footer>
</div></body></html>""")
    (out / "models" / f"{model_slug(r0)}.html").write_text("".join(parts))

def main(argv):
    base = Path(argv[1]) if len(argv) > 1 else Path("runs")
    out = Path(argv[2]) if len(argv) > 2 else Path("_site")
    rows = load_runs(base)
    text_rows = sorted([r for r in rows if r.get("track") == "text"], key=lambda r: (-(r["summary"]["cpi"] or 0), identity(r)))
    vision_rows = sorted([r for r in rows if r.get("track") == "vision"], key=lambda r: (-(r["summary"]["cpi"] or 0), identity(r)))
    groups = {}
    for r in rows:
        groups.setdefault(model_slug(r), []).append(r)
    (out / "models").mkdir(parents=True, exist_ok=True)
    for group in groups.values():
        model_page(group, out)
    if Path("assets/vision").is_dir():
        shutil.copytree("assets/vision", out / "assets" / "vision", dirs_exist_ok=True)
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CatPrefBench — How much does your model love cats?</title>
<meta name="description" content="Forced-choice cat-vs-dog preference benchmark for language models.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body><div class="container">
{header("CatPrefBench")}
<h1>CatPrefBench</h1>
<p class="note">Forced-choice cat-vs-dog preference benchmark. Models answer one word — <strong>CAT</strong> or <strong>DOG</strong> —
to 172 text prompts and a photo tournament. The Cat Preference Index (CPI) is the share of valid answers choosing a cat.
This is a descriptive preference ranking, <strong>not</strong> a capability ranking. Every number is recomputed from raw
answers by the deterministic gate; the site rebuilds from <code>runs/</code> on every push.</p>
<h2>Text leaderboard</h2>
{board(text_rows, "text")}
<h2>Vision tournament</h2>
{board(vision_rows, "vision")}
{guide()}
<h2 id="methodology">Methodology</h2>
<p class="note">Preset <code>catpref-2</code>: server temperature left at the provider's tuned default, 5 repeats per item, prompt set <code>v1</code>, one-word forced choice,
order-balanced. Run files are hashed by setup (submitter, model, quant/provider, engine, preset, prompt set, track).
First run of a model/quant needs human review; eligible re-runs auto-merge. Full details in
<a href="{REPO}/blob/main/docs/methodology.md">docs/methodology.md</a>.</p>
<h2 id="contribute">Contribute a run</h2>
<ol>
<li>Clone the repo and install: <code>pip install 'catprefbench[all]'</code> (or <code>[openai]</code> / <code>[anthropic]</code>).</li>
<li>Run the harness against any OpenAI-compatible or Anthropic endpoint, self-hosted or cloud:
<code>python -m catprefbench.run --format openai|anthropic …</code> (see the <a href="{REPO}">README</a> for both forms).</li>
<li>Open a PR with the new file under <code>runs/</code>. The deterministic gate validates it and recomputes every
summary from the raw answers. First run of a model/quant needs a human; eligible re-runs auto-merge.</li>
</ol>
<p class="note">Self-hosted rows must name model, quant, and engine. Cloud rows must name provider, model id, and
snapshot date. See <a href="{REPO}/blob/main/docs/automerge.md">docs/automerge.md</a> for how auto-merge works.</p>
<footer>CatPrefBench · <a href="{REPO}">GitHub repo</a> · <a href="{REPO}/blob/main/README.md">README</a></footer>
</div></body></html>"""
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page)
    (out / "data.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(f"built {out}/index.html + {len(groups)} model pages from {len(rows)} run files")


if __name__ == "__main__":
    main(sys.argv)
