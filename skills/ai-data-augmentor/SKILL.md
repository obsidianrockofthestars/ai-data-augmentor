---
name: ai-data-augmentor
description: Enrich a spreadsheet of company/organization names with location, phone, and website, using grounded web search (never guessed data), a confidence rating and cited source per row, and a QA gate that fails loudly on hallucination risk. Use this whenever you have a list of names and need it augmented with contact/location details for outreach, CRM cleanup, vendor lists, or event/partner rosters.
---

# AI Data Augmentor

Built for CAIO1 Assignment #3, generalized for reuse. Turns a bare list of
company names into a spreadsheet with location, phone, website, a confidence
rating (HIGH/MEDIUM/LOW), the source URL relied on, and disambiguation notes
— never a guessed value where a real one wasn't found.

## When to use this

Any time Dylan (or anyone) hands you a CSV/XLSX of just names — companies,
vendors, event partners, sponsor lists, Downtown Vibes business roster
gaps — and wants it filled in with real contact details fast, without
risking a hallucinated phone number silently making it into a business
document.

## How to run it

1. Put the input file's names into a CSV with one column, `company_name`.
2. From the repo root:
   ```
   pip install -r requirements.txt
   export ANTHROPIC_API_KEY=sk-ant-...      # only needed for --live
   python src/augment.py --input path/to/names.csv --output data/augmented-companies.csv --live --max-retries 2
   ```
   Or, to replay/demo without spending API credits: `--offline` instead of `--live`.
3. QA-gate the result before trusting it:
   ```
   python src/qa.py data/augmented-companies.csv
   ```
   Non-zero exit = don't ship it yet. Read the printed issues — usually a
   formatting problem or too many LOW-confidence rows.
4. Open `data/augmented-companies.xlsx` for the human-readable version
   (color-coded by confidence), or `ui/index.html` for a filterable,
   sortable local view.

## Design principles worth carrying into any future variant

- **Grounded, not guessed.** Every field comes from an actual web search
  result, forced through a structured tool call — never free-text prose
  that might be the model's best guess dressed up as fact.
- **Honest blanks beat confident lies.** "NOT FOUND" is a correct answer.
  An invented phone number in a business document is a worse failure mode
  than a blank cell.
- **Loop on weak answers, don't ship them.** Low-confidence or missing
  required fields get up to 2 targeted retries (`--max-retries 2`, the
  default) naming exactly what's still missing, before falling through to
  an honest NOT FOUND.
- **QA is a gate, not a report.** `src/qa.py` returns a real exit code so
  it can block a CI pipeline, not just print a summary nobody reads.
- **Cite everything.** Every row carries the URL the answer came from, so a
  human can spot-check without re-researching from scratch.
- **A repeat run should add ground, not just re-walk it.** If a task is
  going to run on a schedule, design what it re-checks vs. what it should
  push further each time (`--enrich`'s tiers: contact info → trading info →
  a rolling news/momentum log) — otherwise most scheduled runs are no-ops.
  Never let that "push further" step slide into generating a recommendation
  (e.g. trading calls) the agent shouldn't be making.

## Related pages / prior art

- `pmp-qa-loop` in the Clone Dylan vault — the same "zero-dollar GitHub
  Actions QA gate" pattern, first proven on Postmaster Pete.
- `open-source-first` gate — before extending this to a new data source
  (e.g. scraping instead of API search), check for an existing library
  first per that gate.
