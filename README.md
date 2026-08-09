# AI Data Augmentor

CAIO1 Assignment #3 — an agent that takes a spreadsheet of apparel company
names and augments it with location, phone number, and website, grounded in
real web search results (not model guesses), with a QA gate that fails
loudly on hallucination risk.

**Author:** Dylan Leeson. **Built with:** Claude (Anthropic), via Claude Cowork.

## What's in here, by assignment tier

| Tier | What it is | Where |
|---|---|---|
| **Base** | The agent itself: reads company names, researches location/phone/website via grounded web search, writes an augmented spreadsheet | `src/augment.py`, `data/` |
| **Challenge** | README (this file), a lightweight review UI, and the agent packaged as a reusable Claude Skill | `ui/`, `skills/ai-data-augmentor/` |
| **Extra Challenge** | Serverless compute + a NoSQL-shaped store, deployed via IaC | `cf-worker/`, `infra/` (Cloudflare Workers + KV via Terraform) |
| **Super-Extra Challenge** | One-shot replaced with a validate-and-retry loop *and* a genuine progressive-enrichment loop; a real CI/CD pipeline; output served from Cloudflare's edge network (which doubles as the CDN tier) | `src/augment.py` (`--max-retries`, `--enrich`), `.github/workflows/augment-qa.yml`, `cf-worker/` |

### Live

Deployed and serving real data: **https://ai-data-augmentor.dylanleeson.workers.dev**
(HTML table at `/`, JSON at `/api/companies`, health check at `/api/health`).
Deployed via `wrangler deploy` + `npm run kv:push` on 2026-08-05 (data last
refreshed 2026-08-09 with the live tier-3/4 enrichment), KV namespace
id `04085da793dd437fb4b7bfc5feba0e74`. `infra/` still documents the same
setup as Terraform for reproducibility, but the live resources above were
provisioned directly with wrangler — see "A note on `infra/`" under
"Deploying for real" below before considering `terraform apply` against
this account.

### A scoping note on the Extra/Super-Extra tiers

The assignment's own examples for these bonus tiers are AWS/Azure-flavored
(Lambda, DynamoDB, CloudFormation). This build uses **Cloudflare** instead —
Workers as the serverless-compute tier, Workers KV as the NoSQL-shaped store,
and Cloudflare's edge network as the CDN, all satisfying the same
requirements the assignment names ("or another IaC tool," which Terraform's
Cloudflare provider is). The reasoning: it avoids handing an AI coding
session live AWS/Azure account keys for a bonus tier on a 15-point
assignment, and Cloudflare's free tier keeps the whole stack at zero cost.
See `reflection/reflection.pdf` for the full reasoning and trade-offs.

## Quickstart

```bash
git clone <this-repo>
cd ai-data-augmentor
pip install -r requirements.txt

# Regenerate the augmented spreadsheet (replays the already-researched seed
# data — no API key needed):
python src/augment.py --input data/starter-companies.csv --output data/augmented-companies.csv --offline

# Or re-research live (needs your own key):
export ANTHROPIC_API_KEY=sk-ant-...
python src/augment.py --input data/starter-companies.csv --output data/augmented-companies.csv --live --max-retries 2

# QA-gate the result (non-zero exit = don't ship it):
python src/qa.py data/augmented-companies.csv

# Advance the progressive-enrichment loop one tier (needs your own key):
export ANTHROPIC_API_KEY=sk-ant-...
python src/augment.py --enrich --live --data data/augmented-companies.csv
```

Open `data/augmented-companies.xlsx` for the formatted spreadsheet
(color-coded by confidence), or serve the repo locally and open
`ui/index.html` for a filterable/sortable view:

```bash
python -m http.server 8000
# then visit http://localhost:8000/ui/
```

## How the agent works

`src/augment.py` calls the Anthropic API with the `web_search` server-side
tool, forcing every response through a structured `report_company_data` tool
call (schema: location, phone, website, confidence, source_url, notes) — so
parsing never depends on the model's prose staying in a predictable shape,
and the model can't just narrate a guess without labeling it.

**Looping instead of one-shot** (the Super-Extra requirement): after the
first pass, any row that comes back LOW-confidence or missing a required
field gets re-queried up to `--max-retries` times, with a sharper prompt
naming exactly what's still unverified. If it's still not found after that,
the row is honestly marked `NOT FOUND` rather than the agent inventing
something plausible-sounding. Inventing a business's phone number is a worse
failure than leaving a blank.

### The progressive enrichment loop (`--enrich`)

Follow-up from CAIO1 Class 6: I asked Jeremy live whether he'd consider
looping the agent instead of just a scheduled task. His answer (transcript,
~01:06:07): *"When I think of looping, I'm thinking of, you're telling the
AI to go and improve on itself each time it iterates."* A scheduled run that
just re-verifies location/phone/website doesn't really do that — those
fields barely change, so most scheduled runs would be near-no-ops.

`--enrich` mode makes each run add genuinely new ground instead. Every
company carries an `enrichment_tier` (state lives in the CSV itself, so
progress persists across runs without a separate database):

| Tier | Adds | Fields |
|---|---|---|
| 1 | base research (already done) | `location`, `phone`, `website` |
| 2 | contact info | `social_links` (official LinkedIn + Instagram) |
| 3 | trading/ownership info | `is_public`, `stock_ticker`, `parent_company`, `employee_estimate` |
| 4 | signal log (repeats every run) | `recent_news` (rolling, most-recent-3 log), `momentum` |

Each `--enrich --live` run — locally, or the weekly scheduled CI run *only
once* `ANTHROPIC_API_KEY` is configured as a repo secret — advances every
company to its next tier, preserving all previously-earned enrichment
columns; once a company reaches tier 4, subsequent runs keep refreshing the
news/momentum log rather than sitting idle — that's the recursive,
accumulating behavior Jeremy described, versus a flat repeat. A scheduled
run without the secret replays the seed data offline (losslessly —
enrichment state is untouched) and commits nothing.

**Deliberately not a "Buy/Sell/Hold" board.** `momentum` is a neutral,
informational characterization of the latest news item (Positive / Neutral
/ Negative) — not a trading recommendation, and this project won't generate
one. The main reason stands on its own regardless of this dataset: an AI
agent shouldn't be issuing investment advice, hedged or not. A secondary
reason — many of these 50 are privately held (Patagonia, REI co-op,
Arc'teryx, Osprey, Cotopaxi...) so there'd be less to trade on than a
"Buy/Sell/Hold" framing implies — is weaker than it first sounds: several
are directly public (Columbia Sportswear/COLM, YETI/YETI, Garmin/GRMN) or
subsidiaries of a public parent (The North Face, Hoka, Merrell, Salomon,
Arc'teryx, Black Diamond), and the tier-3 schema below explicitly plans to
capture parent tickers for exactly that reason. Caught by an independent
review; corrected here rather than left overstated.

```bash
export ANTHROPIC_API_KEY=sk-ant-...
python src/augment.py --enrich --live --data data/augmented-companies.csv
```

Tier 2 (contact info) was seeded for all 50 companies from real,
source-checked research (`data/research/tier2-social-links.json`,
`scripts/seed_tier2_enrichment.py`), not simulated. Tiers 3-4 have now
**run live for real** (2026-08-09): the committed dataset carries 15
companies at tier 3 and 35 at tier 4, all researched with grounded web
search (the first live run exposed and fixed a bug that had silently
prevented the search tool from ever firing — see the commit history).
Later `--enrich --live` runs advance each company from wherever it stands —
locally, or on the weekly scheduled CI run, but only once
`ANTHROPIC_API_KEY` is configured as a repo secret; a scheduled run without
it stays offline and leaves the dataset exactly as committed.

## Quality assurance / hallucination mitigation

`src/qa.py` checks:

- Every row has the required fields present or explicitly `NOT FOUND`.
- Phone numbers and website URLs match a sane format (not a full
  re-verification against a live source — that would just add another
  network call that can itself be wrong — but catches obviously malformed
  data).
- Every row cites a `source_url`.
- The proportion of LOW-confidence/not-found rows stays under 30% — above
  that, the pipeline fails loudly (`sys.exit(1)`) instead of shipping a
  spreadsheet that's mostly guesses.

Run against the real dataset in this repo: **50/50 rows, 0 formatting
issues, 5 flags across 4 distinct rows (8% of rows)** — 3 LOW-confidence
rows (NEMO Equipment, Mountain Equipment, Sonder) plus 2 phone numbers that
genuinely could not be verified (Salewa, and NEMO Equipment again — that
row carries both flags); see the `notes` column. `qa.py`'s printed summary
reports this as 10% because its metric counts flags, not distinct rows.
("Sonder" was initially left blank on the first pass because the closest
match found was industry-mismatched — that was a mistake, corrected below,
not the final state.)

*(Note on staleness: an independent review on 2026-08-06 caught this exact
paragraph still reporting the pre-fix numbers from the very first commit,
three commits after the Sonder fix actually changed them — a good reminder
that a builder's own account of its work can go stale even when the work
itself didn't. Fixed here.)*

## Deploying for real (Extra/Super-Extra tiers)

The Cloudflare stack in `cf-worker/` and `infra/` is written and validated
(`terraform validate` passes clean) but **not auto-deployed by this repo** —
provisioning a live resource on someone's Cloudflare account should always
be a deliberate, human-run step, not something a repo does on push.

To actually deploy it:

```bash
cd cf-worker
npm install
npx wrangler login                 # or set CLOUDFLARE_API_TOKEN
npm run kv:create                  # create the KV namespace, then paste its id into wrangler.toml
npm run kv:push                    # push data/augmented-companies.csv into KV as JSON
npm run deploy                     # deploys the Worker to https://ai-data-augmentor.<your-subdomain>.workers.dev
```

**A note on `infra/`:** the Terraform in `infra/` is **illustrative IaC,
not the source of truth**. Production (the Worker and KV namespace) was
provisioned directly with **wrangler** (`wrangler deploy` + `npm run
kv:create` / `kv:push`); the Terraform config has only ever been run through
`terraform validate` and holds no state. As written it would also not deploy
correctly — it uploads raw TypeScript source, where wrangler bundles to
JavaScript first. Do **not** run `terraform apply` as-is: with no state it
would try to create a duplicate namespace and a broken worker. To make
`infra/` authoritative: fix the KV namespace title to match the live one,
add `compatibility_date = "2025-01-01"`, use
`lifecycle { ignore_changes = [content] }` so wrangler stays the deploy
tool, then `terraform import` the existing namespace and Worker and confirm
`terraform plan` is clean and non-destructive before any apply.

**Scaling note (KV layout):** the whole dataset lives as one JSON document
under the single KV key `data` — at ~50 rows, one document is simpler and
cheaper than one key per row. If this ever needs to scale past a few
thousand rows, switch to one KV key per company (e.g. `company:<name>`) and
have the Worker read keys by prefix instead of parsing one blob. (This is
the note `cf-worker/wrangler.toml` points at.)

Use an API token scoped to **Workers Scripts:Edit** + **Workers KV
Storage:Edit** only — never a Global API Key. See `.env.example`.

## CI/CD

`.github/workflows/augment-qa.yml` runs on every push/PR in `--offline`
mode (so it works for anyone who forks the repo, no secret required) and
gates on `src/qa.py`. If a repo secret `ANTHROPIC_API_KEY` is configured,
the weekly scheduled run switches to `--live`, re-researches the data for
real, and commits the refresh if anything changed. This mirrors the
zero-dollar GitHub-Actions QA pattern already proven on a different project
in the same portfolio (Postmaster Pete's `pmp-qa-loop`) — same idea, reused.

## Repo layout

```
data/                   starter + augmented spreadsheets (csv/xlsx/json)
data/research/           source-checked research backing seeded enrichment tiers
src/augment.py          the agent (grounded lookup + retry loop + --enrich progressive loop)
src/qa.py               the QA gate (library + CLI)
scripts/build_xlsx.py    rebuilds the formatted xlsx from the CSV
scripts/build_augmented_from_research.py  one-time loader that wrote the seed dataset from the 2026-08-05 research pass
scripts/seed_tier2_enrichment.py  one-time seed for tier-2 (contact info)
ui/index.html           local filterable/sortable review UI
cf-worker/               Cloudflare Worker (serverless + KV + edge/CDN)
infra/                   Terraform (Cloudflare provider) for the above
skills/ai-data-augmentor/  this pipeline packaged as a reusable Claude Skill
.github/workflows/       CI/CD pipeline (base research + progressive enrichment loop)
reflection/reflection.pdf  the 1-page assignment reflection
reflection/build_reflection.py  source that generates reflection.pdf (edit this, then rebuild)
```

## Known limitations / honest caveats

- Grounded web search is not the same as a verified phone directory — a
  row marked HIGH confidence means "found on what looks like the official
  source," not "called and confirmed." Worth a manual spot-check before any
  business-critical use.
- A few company names in the starter list are inherently ambiguous
  (Garmin, Suunto, Stanley) — the agent was instructed to note the
  ambiguity rather than silently pick one meaning; see the `notes` column.
- "Sonder" has no exact apparel/gear match — the row reports the nearest
  real one found (Alpkit's in-house "Sonder" bike sub-brand, UK) with an
  explicit caveat, rather than either guessing or leaving it blank. See the
  `notes` column and the reflection PDF for the full story, including the
  self-correction.
- `momentum` (tier-4 enrichment) is a neutral characterization of a single
  recent news item, not investment advice, and several companies in this
  list (Columbia Sportswear/COLM, YETI/YETI, Garmin/GRMN directly; The North
  Face, Hoka, Merrell, Salomon, Arc'teryx, Black Diamond via public parent
  companies) are in fact publicly traded or subsidiaries of one — so "most
  rows have nothing to trade on" is true of the dataset in aggregate but not
  a blanket claim about every row.
