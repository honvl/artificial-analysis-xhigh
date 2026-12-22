# artificial-analysis-xhigh

Auto-updating links to the [Artificial Analysis](https://artificialanalysis.ai/models) Intelligence
Index chart at `xhigh`, `high` or `medium` effort instead of its default `max`, plus a summary of
the top models at each effort level.

## Links

Bookmark these. Each redirects to the latest chart.

| View | What changes from the default chart | Link |
| --- | --- | --- |
| xhigh | every `max` variant becomes `xhigh` | https://honvl.github.io/artificial-analysis-xhigh/ |
| high | every `max` and `xhigh` variant becomes `high` | https://honvl.github.io/artificial-analysis-xhigh/high/ |
| medium | every `max`, `xhigh` and `high` variant becomes `medium` | https://honvl.github.io/artificial-analysis-xhigh/medium/ |

A model with no variant at that level stays as it is, and models with no effort setting are
untouched. Add `#info` to a link to see which models were swapped instead of redirecting. See
[Add it to your bookmarks](#add-it-to-your-bookmarks) for the easy way to save them.

## Why I made this

Artificial Analysis charts Claude, GPT and other models at their `max` effort by default, and
xhigh is cheaper and faster. Artificial Analysis's own per-task measurements show it for every model
in the default chart that has both variants (snapshot from 2026-10-24, max → xhigh):

| Model | Cost per task (API, then on a subscription) | Time per task | Output tokens per task | Intelligence Index |
| --- | --- | --- | --- | --- |
| Claude Opus 5.5 | $5.98 → $3.46 (−42%)<br>on Max 20x: $0.132 → $0.076 | −38% | −45% | 57.6 → 56.0 |
| Claude Sonnet 5.5 | $5.46 → $2.01 (−63%)<br>on Max 20x: $0.121 → $0.044 | −55% | −62% | 56.0 → 51.9 |
| Claude Fable 5.1 | $7.63 → $5.98 (−22%)<br>on Max 20x: $0.168 → $0.132 | −18% | −22% | 53.4 → 53.2 |
| Claude Haiku 5.5 | $0.213 → $0.124 (−42%)<br>on Max 20x: $0.0047 → $0.0027 | −31% | −45% | 43.4 → 41.2 |
| GPT-6 Astra | $3.26 → $2.31 (−29%)<br>on ChatGPT: $0.318 → $0.225 | −35% | −38% | 52.7 → 52.4 |
| GPT-6.1 Sol | $0.724 → $0.393 (−46%)<br>on ChatGPT: $0.071 → $0.038 | −50% | −54% | 51.8 → 51.0 |
| GPT-6 Luna | $0.068 → $0.042 (−38%)<br>on ChatGPT: $0.0066 → $0.0041 | −38% | −45% | 38.1 → 34.6 |

The second line in each cost cell is the same cost paid from a subscription: Artificial Analysis's
cost divided by how much more usage the plan gives than API list prices. This table is a snapshot
from 2026-10-24 and uses the lab-wide multipliers measured by
[Paweł Huryn](https://x.com/PawelHuryn/status/2107780775558979757) by burning real plans: 45.3x
for Claude Max 20x ($200 a month), 10.25x for any ChatGPT plan and 80x for SuperGrok plus X
Premium+. SemiAnalysis [found](https://x.com/SemiAnalysis_/status/2107252022424531076) that what
the same $200 Claude plan buys depends on the model and workload, from about 12x for Fable 5.1 to
about 63x for Sonnet 5.5, so the Fable 5.1 line in particular is probably too low by a factor of
three or four.

The chart bars below therefore use a figure for the model itself where one is measured, from
[Adam Holter's Priors](https://mypriors.com/adamholter) (its [plan subsidies](https://mypriors.com/subsidies)
page). Priors divides a plan's monthly fee by the tokens it allows, mostly from
[SemiAnalysis's measurements](https://x.com/SemiAnalysis_/status/2128294233232585031) of 2026-12-03
and [Real API Pricing](https://github.com/Fei-Craft/real-api-pricing)'s, and the multiplier is the
model's list price over that. Each model uses the lab's own plan that gives it the most. As of
2026-12-19: Opus 5.5 gets 58.9x and Haiku 5.5 46.7x on Claude Pro, Sonnet 5.5 42.7x on Claude
Ultra, Fable 5.2 only 12.3x on Claude Max 5x, GPT-6.3 Astra 52.4x, GPT-6.2 Sol 22.4x and GPT-6.2
Astra 17.7x on ChatGPT Pro 20x, GPT-6 Luna 13.5x, Gemini 4 Neon, Hydrogen and Helium 52.2x and
Gemini 4 Carbon 17.4x on Google AI Ultra 20x, Grok 4.7 26.1x on X Premium, and Muse Wonder 10.1x
on Muse Code Power. Helium's figure is Priors' preliminary one: Hydrogen's, since Google counts
both against a plan at the same API price. Models Priors has no measured reading for on the lab's
own plan fall back to Huryn's lab figure. The table is `MODEL_PLANS` in `aa_costs.py`.

SemiAnalysis measured after OpenAI's 2026-11-26 billing fix, which
[made the same work reach ChatGPT plan limits 40% faster](https://x.com/thsottiaux/status/2125784147889393806)
on GPT-6.2 Astra and Sol, so its GPT-6.2 figures are used as they are. GPT-6.2 Sol still looks
cheap because its run is cheap at API prices to begin with ($698 at xhigh, against $4,766 for Opus
5.5).

Gemini 4 Argon has only an assumed figure in Priors, Gemini 4 Carbon's 17.4x. Its bars are dashed
outlines rather than solid, so they read as estimates. It is in `ASSUMED_PLANS`, used only when
nothing measured exists. GPT-6.1 Terra's ChatGPT figure is assumed too, so it keeps OpenAI's
measured lab figure.

xhigh uses 22% to 62% fewer output tokens, which is where the savings come from. The trade-off is a
slightly lower Intelligence Index score, 0.2 to 4.1 points lower in this snapshot. Anthropic's docs
describe `max` as ["absolute maximum capability with no constraints on token spending"](https://platform.claude.com/docs/en/build-with-claude/effort#effort-levels).

The site does show xhigh scores, but you have to pick every model by hand in its model selector.
This repo builds the link that does that for me and keeps it current as the site's default models
change. The high and medium links do the same for lower effort levels.

## Top models at each effort level

The ten highest-scoring models on the Intelligence Index at each effort level, regenerated every
3 hours. Each chart shows a model at the best setting it has at or below that level:

- A model with a variant at the level is shown at that variant.
- Otherwise it is shown at its highest setting below the level, with that setting in brackets. A
  model that only has High, like Gemini 4 Argon, is on the max, xhigh and high charts.
- A model with no labelled effort setting, like Kimi K3.1 Pro, could be anything up to max, so it
  appears only on the max chart, marked with a †.
- A model whose every setting is above the level is left off that chart.

Every column uses the color Artificial Analysis gives its lab (Anthropic's terracotta, Meta's blue
and so on), read from the same page as the scores. Because some lab colors are close, the lab is
also named in each column's tooltip and in the table views on the
[summary page](https://honvl.github.io/artificial-analysis-xhigh/summary.html).

The thin dark bar beside a column is what one full run of the index costs on a subscription,
using the multipliers described above, read off the dollar axis on the right. It is a
different measure from the score, so it has its own scale, and that scale is shared by all four
charts so you can see cost fall as effort drops. Anthropic's, OpenAI's and xAI's models get a bar
through their own or their lab's figure, Google's Gemini 4 models and Muse Wonder through their own,
and Gemini 4 Argon a dashed one from an assumed figure. The exact figures, and the plan each uses,
are in the table views on the summary page.

Muse Wonder Full is still waiting on a measurement. The lab-wide Meta multipliers were taken on
Muse Spark 1.3 before Muse Wonder launched, they range from about 11x to 51x for the $50 plan
depending on the source, and they do not carry over to Muse Wonder Full, which users report burns
a plan's quota far faster and which has no API price to divide.
Adding a model is one line in `MODEL_PLANS` in `aa_costs.py`, and a lab one line in `PLANS`.

### max (the Artificial Analysis default)

![Top models at max effort](docs/charts/max.svg)

### xhigh

![Top models at xhigh effort](docs/charts/xhigh.svg)

### high

![Top models at high effort](docs/charts/high.svg)

### medium

![Top models at medium effort](docs/charts/medium.svg)

### Best model one level down vs the next model

For each lab, its best model one effort level below its next model (Opus 5.5 at high against
Sonnet 5.5 at xhigh, and so on), to show whether the bigger model at a lower setting beats the
smaller one at a higher setting. The next model is drawn in a lighter shade of the lab's color. A
lab appears when it has two models with matching effort levels, which today means Anthropic,
OpenAI and Google. The next model is the lab's second-highest scorer, unless `NEXT_MODEL` in
`aa_charts.py` names it: Gemini 4 Neon's is Gemini Helium, the model one level down in Google's
lineup, though Gemini 4 Carbon scores slightly higher. Besides the subscription-cost bar, each column has a slate bar for staying in the flow:
Artificial Analysis's end-to-end response time (time to the first answer token, thinking included,
plus a 500-token answer at the model's speed), labelled in seconds. The table view on the summary
page gives the first-token time and output speed separately.

![Best model one level down vs the next model](docs/charts/step-down.svg)

### Coding Agent Index

A separate table on the [summary page](https://honvl.github.io/artificial-analysis-xhigh/summary.html#coding-agents) for real coding work, not just intelligence: Artificial Analysis's [Coding Agent Index v2.0](https://artificialanalysis.ai/agents/coding-agents), a composite of FrontierCode v1.1, Terminal-Bench 4.0 and SWE-Atlas-QnA-AA. It shows the highlighted defaults plus Muse Spark variants, so the cheap-vs-best read is possible even when Spark is not highlighted: Muse Spark 1.3 (max) is the cheap Meta API fallback ($3.91/task), Muse Wonder Full / Wonder are the best Meta scores. Regenerated with the same 3-hour run from a third page; a failure there warns but never holds back the Intelligence charts.

## How it works

The site picks its default models server-side and accepts an override as
`/models?models=slug1,slug2,...`. Each effort level is its own slug
(`claude-opus-5-5` is Max, `claude-opus-5-5-xhigh` is Xhigh).

`aa_xhigh.py` fetches the page and reads the data the site embeds in it:

1. The default selection (`chartDefaultSelected`), in the site's order, each with its release.
2. The variant list of every default model labelled above the lowest published level. The
   `/models` page stopped carrying the full variant list in November 2026, so `aa_variants.py`
   reads it from each model's own page (`/models/<release>`, e.g. `/models/claude-opus-5-5`),
   caches it in `docs/variants.json` and refreshes it once a day, or sooner when a variant it
   needs is missing. A failed refresh falls back to the cache; a model with nothing cached is
   an error, so a link is never published with a model silently left at Max.
3. For every default model labelled above the target level, it finds the sibling from the same
   release with the same qualifier (e.g. "Default Fallback") and the target label, and
   substitutes it. It never raises a model to a higher level.

A model above the target with no sibling at it (for example GLM-5.3, which only has Max and Low
at the time of writing) stays as it is. Use `--unmatched drop` to remove such models from the
chart instead.

The charts use a second page: the site's `/leaderboards/models`, which lists an Intelligence Index,
the lab, the lab's color and the release for each variant (by id; it no longer carries slugs).
`aa_charts.py` groups the variants of each model by release, applies the rules above to pick one
per model for each chart, reads the slugs of the models it shows from their own pages (the same
cache as above), and draws the SVGs.

The cost bars need the cost of a full index run for each model variant, which each model's own
page carries for all of its variants. `aa_costs.py` fetches the variants it needs (every column of
a lab with a plan multiplier), one page per model, caches them in `docs/costs.json` and refreshes
an entry once it is a week old, so most runs make no extra requests and a failed refresh keeps the
old value. (It used to read the comparison pages, two models per page, but most of those now 404.)

The coding table needs a third page: the site's `/agents/coding-agents`, which carries the Coding
Agent Index, mean API cost per task and mean wall time per task for each harness. `aa_coding.py`
reads the data the site embeds in it, `select_for_summary()` keeps the highlighted defaults plus
Muse Spark variants, and the summary page shows Index, cost/task and time/task with its own
`coding_changed_at` in `docs/charts.json`.

I looked at placing unlabelled models on the lower charts by speed and decided against it: time per
task does not line up with effort across labs. In the 2026-10-24 data, Claude Haiku 5.5 at max
takes 430 s per task while Qwen3.8 27B at xhigh takes 1,227 s, and Kimi K3.1 Pro's 618 s sits
inside the max, xhigh and high ranges at once.

The scheduled workflow re-runs everything every 3 hours and commits `docs/` only when something
changes.

## Setup

Needs a public repo (Pages on private repos needs a paid plan).

```bash
gh repo create artificial-analysis-xhigh --public --source=. --push
gh api -X POST repos/{owner}/artificial-analysis-xhigh/pages -f 'source[branch]=main' -f 'source[path]=/docs'
gh workflow run update-link
```

Or in the web UI: Settings, Pages, deploy from branch `main`, folder `/docs`.

The site then lives at `https://<your-username>.github.io/artificial-analysis-xhigh/`. Each link
folder also has `link.txt` (the raw link) and `latest.json` (details).

## Add it to your bookmarks

The links redirect, so pressing your browser's "bookmark this page" shortcut on one saves the long
chart URL it lands on, which goes stale when the default models change. Instead:

- **Drag (easiest):** open the [bookmark page](https://honvl.github.io/artificial-analysis-xhigh/bookmark.html)
  and drag the links onto your bookmarks bar.
- **Paste the URL:** copy a link from the table above, then in Chrome press Cmd/Ctrl+Shift+O, use
  the menu at the top right, choose Add new bookmark and paste. In Firefox, Cmd/Ctrl+Shift+O,
  Organize, New Bookmark. Safari has no add-by-URL, so use the drag links.

## Use it locally

No dependencies. Developed on Python 3.12.

```bash
python3 aa_xhigh.py                  # print the xhigh link
python3 aa_xhigh.py --level high     # print the high link (xhigh, high, medium, low or minimal)
python3 aa_xhigh.py --explain        # also show what was swapped
python3 aa_xhigh.py --open           # open it in your browser
python3 aa_xhigh.py --unmatched drop
python3 aa_xhigh.py --write docs     # regenerate the whole Pages site: links and charts
```

## Tests

```bash
python3 -m unittest discover -s tests -v
AA_LIVE=1 python3 -m unittest discover -s tests -k Live -v   # also hit the real site
```

## When it breaks

The scripts read data embedded in the site's pages, which is not a public API. If a page changes
shape the script exits with an error (and every slug it emits comes from the site's own data)
rather than publishing something wrong. The links and the charts come from different
pages, so one failing does not hold back the other. The workflow run turns red, GitHub emails
you, and `docs/` keeps the last good output.

GitHub disables scheduled workflows after 60 days without repo activity, so the workflow adds an
empty keepalive commit when the last commit is older than 50 days.
