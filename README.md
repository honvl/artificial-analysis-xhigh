# artificial-analysis-xhigh

What the top models on the [Artificial Analysis](https://artificialanalysis.ai/models) Intelligence
Index cost on a subscription, each at the effort its API uses by default, plus a link that opens the
Artificial Analysis chart at those efforts. Updated every 3 hours.

(The name is from when this compared effort levels. It stays so that links keep working.)

## Links

| Page | Link |
| --- | --- |
| Subscription costs | https://honvl.github.io/artificial-analysis-xhigh/summary.html |
| The Artificial Analysis chart at API default effort | https://honvl.github.io/artificial-analysis-xhigh/ |

The chart link redirects. Add `#info` to it to see which models were swapped instead. The old `/high/`
and `/medium/` links now lead to it too. See [Add it to your bookmarks](#add-it-to-your-bookmarks)
for the easy way to save them.

## Subscription costs

![Top models at API default effort](docs/charts/default.svg)

The columns are the twelve highest-scoring models, in the color Artificial Analysis gives each lab.
The thin bar and the figure under each column are what one full run of the index costs on a
subscription: Artificial Analysis's cost for the run at API prices, divided by how much more usage the
plan gives than its fee buys at those prices. The
[summary page](https://honvl.github.io/artificial-analysis-xhigh/summary.html) has the plan, its fee,
the multiplier and the API cost for each model.

A dashed bar rests on an estimate or an early figure, and the table says why. A model with no plan
figure has no bar. All figures assume the plan's whole allowance is used.

### API default effort

Artificial Analysis records which effort a lab's API uses when you don't choose one, for example
medium for Claude Opus 5.6 and high for Gemini 4 Neon. It is what the "API Default" switch on its home
page shows. Both the chart and the link read it from Artificial Analysis, so nothing here lists
defaults by hand.

### Where the plan figures come from

[Adam Holter's Priors](https://mypriors.com/subsidies)
([code](https://github.com/adamholter/priors), MIT) gets them like this:

1. [SemiAnalysis](https://newsletter.semianalysis.com/p/anthropic-subscriptions-offer-5x) publishes how
   much API usage each plan allows. Those are posts, not data, so Priors types them in, and they win.
2. [Real API Pricing](https://realapipricing.com) publishes a dataset of measured allowances, which
   Priors scrapes for everything else.
3. A few gaps are filled with labelled estimates, and running promotions are counted until they end.

Priors publishes the result as one file, rebuilt about every 15 minutes, and `aa_priors.py` reads it on
each run. It follows Priors' own calculation, so a figure here is the one behind Priors' subscription
cost view: the same default plan per model, the same estimates, and the same treatment of Fable, which
may use only half of Claude's weekly limit and is charged for what it takes from that limit. The one
difference is a model with a free tier, which Priors prices at $0 and this prices on its paid plan.

## Coding Agent Index

The summary page also has a
[table](https://honvl.github.io/artificial-analysis-xhigh/summary.html#coding-agents) of Artificial
Analysis's [Coding Agent Index v2.0](https://artificialanalysis.ai/agents/coding-agents), a composite of
FrontierCode v1.1, Terminal-Bench 4.0 and SWE-Atlas-QnA-AA. It shows the highlighted defaults plus the
Muse Spark variants, with cost and time per task. Its costs are API costs. A failure to read it warns
but never holds back the rest.

## How it works

`aa_default.py` runs everything. All of it reads data the pages embed.

- **The link.** `/models` picks its default models server-side and accepts an override as
  `/models?models=slug1,slug2,...`, where each effort level has its own slug. Each default model is
  swapped for its variant at the release's `defaultEffort`. A model without one, or without a variant
  at it, stays as it is.
- **The variants.** `aa_variants.py` reads a model's variants and default effort from its own page
  (`/models/<release>`) and caches them for a day in `docs/variants.json`.
- **The chart.** `aa_charts.py` takes scores, labs and colors from `/leaderboards/models`, keeps each
  model's variant at its default effort, and draws the top twelve.
- **The API cost of a run** is on each model's page. `aa_costs.py` caches it for a week in
  `docs/costs.json`.
- **The plan figures.** `aa_priors.py` matches models by Artificial Analysis's variant ids, which Priors
  keeps, and caches what it used in `docs/plans.json`.

The scheduled workflow commits `docs/` only when something changes. It also runs when the code changes
on `main`.

## Setup

Needs a public repo (Pages on private repos needs a paid plan).

```bash
gh repo create artificial-analysis-xhigh --public --source=. --push
gh api -X POST repos/{owner}/artificial-analysis-xhigh/pages -f 'source[branch]=main' -f 'source[path]=/docs'
gh workflow run update-link
```

Or in the web UI: Settings, Pages, deploy from branch `main`, folder `/docs`.

The site then lives at `https://<your-username>.github.io/artificial-analysis-xhigh/`. `link.txt` has the raw
link and `latest.json` the details.

## Add it to your bookmarks

The chart link redirects, so pressing your browser's "bookmark this page" shortcut on it saves the
long URL it lands on, which goes stale when the default models change. Instead:

- **Drag (easiest):** open the [bookmark page](https://honvl.github.io/artificial-analysis-xhigh/bookmark.html)
  and drag the links onto your bookmarks bar.
- **Paste the URL:** copy a link from the table above, then in Chrome press Cmd/Ctrl+Shift+O, use
  the menu at the top right, choose Add new bookmark and paste. In Firefox, Cmd/Ctrl+Shift+O,
  Organize, New Bookmark. Safari has no add-by-URL, so use the drag links.

## Use it locally

No dependencies. Developed on Python 3.12.

```bash
python3 aa_default.py                # print the link
python3 aa_default.py --explain      # also show what was swapped
python3 aa_default.py --open         # open it in your browser
python3 aa_default.py --write docs   # regenerate the whole Pages site: link and costs
```

## Tests

```bash
python3 -m unittest discover -s tests -v
AA_LIVE=1 python3 -m unittest discover -s tests -k Live -v   # also hit the real site
```

## When it breaks

The scripts read data embedded in the site's pages, which is not a public API. If a page changes
shape the script exits with an error (and every slug it emits comes from the site's own data)
rather than publishing something wrong. The link and the costs come from different
pages, so one failing does not hold back the other. If Priors is down, the last plan figures in
`docs/plans.json` are used. The workflow run turns red, GitHub emails
you, and `docs/` keeps the last good output.

GitHub disables scheduled workflows after 60 days without repo activity, so the workflow adds an
empty keepalive commit when the last commit is older than 50 days.
