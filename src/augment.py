#!/usr/bin/env python3
"""
AI Data Augmentor — CAIO1 Assignment #3

Takes a CSV of company names and augments it with location, phone, and
website, using the Anthropic API's web-search tool so answers are grounded in
retrieved pages instead of the model's own guesses.

Design choices worth calling out in the reflection doc:

  - Structured extraction, not free text. Each lookup forces a tool call
    (`report_company_data`) with a fixed schema, so parsing never depends on
    the model's prose staying in a predictable shape.
  - Looping, not one-shot (Super-Extra Challenge tier). After the first pass,
    any row with LOW confidence or a missing required field gets re-queried
    up to --max-retries times with a sharper prompt naming exactly what's
    still missing. A one-shot script either accepts a bad answer or leaves a
    blank; this one gives the model another documented shot at it first.
  - Confidence + source_url are first-class output columns, not an
    afterthought, because "did the agent get it right" is unverifiable
    without them — this is the field the QA pass and CI gate key off.
  - --offline mode replays the already-researched seed dataset in
    data/augmented-companies.csv instead of calling the API. This is what
    GitHub Actions runs by default (task: prove the pipeline and its QA gate
    work, without requiring every CI run to burn a paid API key). Passing
    --live and ANTHROPIC_API_KEY runs the real thing.

Usage:
    python src/augment.py --input data/starter-companies.csv \\
                           --output data/augmented-companies.csv \\
                           --live --max-retries 2

    python src/augment.py --input data/starter-companies.csv \\
                           --output data/augmented-companies.csv \\
                           --offline
"""
import argparse
import csv
import json
import os
import sys
import time

from qa import QAReport, qa_row  # local import, src/ is the working package root

REQUIRED_FIELDS = ["location", "phone", "website"]

SYSTEM_PROMPT = """You are a careful business-data researcher. For the company you are \
given, use web search to find its headquarters location (city, state/country), a public \
phone number (customer service or corporate), and its official website. \
Only report what you can verify from a search result. If you cannot verify a field, \
report it as "NOT FOUND" rather than guessing — inventing a plausible-sounding phone \
number or address is a worse outcome than an honest blank. Always call the \
report_company_data tool exactly once with your findings, including the single URL \
you relied on most and a confidence rating."""

TOOL_SCHEMA = {
    "name": "report_company_data",
    "description": "Report the researched location, phone, website, confidence, and source for one company.",
    "input_schema": {
        "type": "object",
        "properties": {
            "location": {"type": "string", "description": "City, state/country of HQ, or 'NOT FOUND'"},
            "phone": {"type": "string", "description": "Public phone number, or 'NOT FOUND'"},
            "website": {"type": "string", "description": "Official website URL, or 'NOT FOUND'"},
            "confidence": {"type": "string", "enum": ["HIGH", "MEDIUM", "LOW"]},
            "source_url": {"type": "string", "description": "The single URL relied on most"},
            "notes": {"type": "string", "description": "Ambiguity, disambiguation, or caveats. Empty string if none."},
        },
        "required": ["location", "phone", "website", "confidence", "source_url"],
    },
}


def build_prompt(company_name: str, missing_fields=None) -> str:
    if not missing_fields:
        return f"Research this company and report its data: {company_name}"
    return (
        f"Research this company again: {company_name}. "
        f"The previous attempt could not verify: {', '.join(missing_fields)}. "
        f"Search specifically for those fields before answering. If they truly "
        f"cannot be found after a real attempt, report 'NOT FOUND' rather than guessing."
    )


def call_agent(client, model: str, company_name: str, missing_fields=None) -> dict:
    """One live call to Claude with the web_search tool, forced into report_company_data."""
    message = client.messages.create(
        model=model,
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        tools=[
            {"type": "web_search_20250305", "name": "web_search"},
            TOOL_SCHEMA,
        ],
        tool_choice={"type": "tool", "name": "report_company_data"},
        messages=[{"role": "user", "content": build_prompt(company_name, missing_fields)}],
    )
    for block in message.content:
        if getattr(block, "type", None) == "tool_use" and block.name == "report_company_data":
            return block.input
    raise RuntimeError(f"No report_company_data tool call in response for {company_name}")


def missing_fields_for(row: dict) -> list:
    missing = []
    if (row.get("confidence") or "").upper() == "LOW":
        missing.append("overall confidence (currently LOW)")
    for f in REQUIRED_FIELDS:
        if (row.get(f) or "").strip().upper() in ("", "NOT FOUND"):
            missing.append(f)
    return missing


# --- Progressive enrichment loop (Class 6 Q&A follow-up) ---------------------
#
# Jeremy's answer to "would you consider looping as well as just scheduled
# tasks?" (Class 6, ~01:06:07): looping means "you're telling the AI to go and
# improve on itself each time it iterates" — recursive, not a repeat of the
# same check. A scheduled run that just re-verifies location/phone/website
# is mostly a no-op (those fields barely change), so it doesn't really match
# that definition. This section makes each scheduled run advance the dataset
# to genuinely new ground instead: contact info, then ownership/trading info,
# then an accumulating "what changed recently" signal log — state (the tier
# a company has reached) lives in the CSV itself, so progress persists run to
# run without a separate database.
#
# Deliberately NOT a "Buy/Sell/Hold" trading-call generator: an AI assistant
# shouldn't be issuing investment recommendations, hedged or not -- full stop,
# regardless of what's in this particular dataset. (A weaker secondary
# argument was made during scoping -- "most of these 50 are privately held" --
# but several are directly public (Columbia/COLM, YETI/YETI, Garmin/GRMN) or
# subsidiaries of one, which an independent review correctly called out as
# overstated. The refusal doesn't depend on that argument; corrected here so
# it doesn't stand on a shaky premise.) Tier 4 instead computes a neutral
# MOMENTUM label (Positive / Neutral / Negative / No signal) from the
# accumulated signal log — informational, not a recommendation.

ENRICH_TIER_FIELDS = {
    2: ["social_links"],
    3: ["is_public", "stock_ticker", "parent_company", "employee_estimate"],
    4: ["recent_news", "momentum"],
}
ENRICH_COLUMNS = ["enrichment_tier", "social_links", "is_public", "stock_ticker",
                   "parent_company", "employee_estimate", "recent_news", "momentum",
                   "last_enriched"]

ENRICH_TOOL_SCHEMAS = {
    2: {
        "name": "report_contact_enrichment",
        "description": "Report a company's official LinkedIn and Instagram presence.",
        "input_schema": {
            "type": "object",
            "properties": {
                "social_links": {"type": "string", "description": "e.g. 'LinkedIn: <url>; Instagram: <handle>'. Use 'NOT FOUND' for any part not verifiable."},
            },
            "required": ["social_links"],
        },
    },
    3: {
        "name": "report_trading_enrichment",
        "description": "Report a company's ownership/trading status.",
        "input_schema": {
            "type": "object",
            "properties": {
                "is_public": {"type": "string", "enum": ["PUBLIC", "PRIVATE", "SUBSIDIARY", "UNKNOWN"]},
                "stock_ticker": {"type": "string", "description": "This company's own ticker if directly public, the PARENT company's ticker if it's a subsidiary of a public company, or 'N/A'."},
                "parent_company": {"type": "string", "description": "Parent/holding company name, or 'independent'."},
                "employee_estimate": {"type": "string", "description": "Rough employee count band, e.g. '1,000-5,000', or 'NOT FOUND'."},
            },
            "required": ["is_public", "stock_ticker", "parent_company", "employee_estimate"],
        },
    },
    4: {
        "name": "report_signal_enrichment",
        "description": "Report the single most notable recent news item about this company.",
        "input_schema": {
            "type": "object",
            "properties": {
                "recent_news": {"type": "string", "description": "One dated sentence about the most notable recent development (funding, leadership, product, acquisition). 'No notable recent news found.' if none."},
                "signal": {"type": "string", "enum": ["POSITIVE", "NEUTRAL", "NEGATIVE"], "description": "Whether that news item, on its own, reads as a positive, neutral, or negative signal for the company — NOT a trading recommendation, just a characterization of the news."},
            },
            "required": ["recent_news", "signal"],
        },
    },
}

ENRICH_PROMPTS = {
    2: "Find this company's OFFICIAL LinkedIn company page and OFFICIAL Instagram handle for {company}. Only report what you can verify from a search result.",
    3: "Research the ownership/trading status of {company}: is it publicly traded, privately held, or a subsidiary? If a subsidiary or otherwise not directly public, name the parent company and its ticker if the parent is public. Also estimate its employee count band. Only report what you can verify.",
    4: "Search for the single most notable NEWS about {company} from roughly the last 12 months (funding, leadership change, acquisition, product launch, layoffs, lawsuit, etc.). Report it with an approximate date and characterize it as a positive, neutral, or negative signal. This is informational only, not investment advice.",
}


def _next_tier(current_tier: int) -> int:
    """Tiers 2-3 are one-time; tier 4 (signal log) re-runs every time to accumulate."""
    if current_tier < 2:
        return 2
    if current_tier < 4:
        return current_tier + 1
    return 4


ENRICH_SYSTEM = (
    "You are a careful business researcher. Only report what you can verify from "
    "a web search result. Report 'NOT FOUND'/'UNKNOWN' rather than guessing. This "
    "data is for an informational company directory, never for issuing trading or "
    "investment recommendations."
)


def call_enrich_agent(client, model: str, company_name: str, tier: int) -> dict:
    # BUG FIXED (exposed by the FIRST real tier-3 run, 2026-08-09): this used to force
    # tool_choice to the report tool in a single call. A forced tool_choice makes the
    # model's first output the report itself -- so the web_search tool sitting right
    # next to it could never run. Combined with the "only report what you can verify
    # from a web search result" system prompt, the model correctly answered UNKNOWN
    # for 42/50 companies (including publicly-traded Yeti). The seeded tier-2 data
    # was researched by real subagents, so this never showed until tier 3 went live.
    # Fix: call 1 lets the model search (tool_choice auto); if it reports during that
    # call we're done, otherwise call 2 forces the report tool now that the search
    # results are in the conversation.
    schema = ENRICH_TOOL_SCHEMAS[tier]
    prompt = ENRICH_PROMPTS[tier].format(company=company_name)
    tools = [{"type": "web_search_20250305", "name": "web_search"}, schema]

    first = client.messages.create(
        model=model,
        max_tokens=2048,
        system=ENRICH_SYSTEM,
        tools=tools,
        tool_choice={"type": "auto"},
        messages=[{"role": "user", "content": prompt}],
    )
    for block in first.content:
        if getattr(block, "type", None) == "tool_use" and block.name == schema["name"]:
            return block.input

    second = client.messages.create(
        model=model,
        max_tokens=1024,
        system=ENRICH_SYSTEM,
        tools=tools,
        tool_choice={"type": "tool", "name": schema["name"]},
        messages=[
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": first.content},
            {"role": "user", "content": f"Now report your findings using the {schema['name']} tool."},
        ],
    )
    for block in second.content:
        if getattr(block, "type", None) == "tool_use" and block.name == schema["name"]:
            return block.input
    raise RuntimeError(f"No {schema['name']} tool call in response for {company_name}")


def enrich_live(rows: list, model: str, sleep_between: float, today: str) -> list:
    """Advance every row one enrichment tier. Tier 4 accumulates a dated log instead of
    overwriting, which is what makes repeated runs additive rather than repetitive."""
    import anthropic

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY is not set. Export it to run --enrich --live.", file=sys.stderr)
        sys.exit(1)
    client = anthropic.Anthropic(api_key=api_key)

    for row in rows:
        for col in ENRICH_COLUMNS:
            row.setdefault(col, "")
        current_tier = int(row.get("enrichment_tier") or 0)
        tier = _next_tier(current_tier)
        try:
            data = call_enrich_agent(client, model, row["company_name"], tier)
        except Exception as exc:  # noqa: BLE001 - a single company's failure shouldn't kill the run
            print(f"  WARN: enrichment failed for {row['company_name']} tier {tier}: {exc}", file=sys.stderr)
            time.sleep(sleep_between)
            continue

        if tier == 4:
            # BUG FIXED (caught by independent review 2026-08-06): prev_log is the whole
            # previously-joined string, e.g. "[d1] a | [d2] b". Treating it as ONE list
            # element meant `entries[:3]` never truncated anything -- the log grew
            # unboundedly every run instead of capping at 3. Split it back into its
            # individual dated entries before prepending the new one.
            prev_log = (row.get("recent_news") or "").strip()
            new_entry = f"[{today}] {data.get('recent_news', 'NOT FOUND')}"
            prev_entries = (
                [e for e in prev_log.split(" | ") if e]
                if prev_log and prev_log.upper() not in ("", "NOT FOUND")
                else []
            )
            entries = [new_entry] + prev_entries
            row["recent_news"] = " | ".join(entries[:3])  # keep the 3 most recent, oldest drop off
            row["momentum"] = _rollup_momentum(data.get("signal", "NEUTRAL"))
        else:
            for f in ENRICH_TIER_FIELDS[tier]:
                row[f] = data.get(f, "NOT FOUND")

        row["enrichment_tier"] = str(tier)
        row["last_enriched"] = today
        time.sleep(sleep_between)
    return rows


def _rollup_momentum(latest_signal: str) -> str:
    """Map the most recent tier-4 signal to a neutral, informational label
    (Positive / Neutral / Negative) — never a trading recommendation. Reflects
    only the latest signal; missing or unrecognized signals read as Neutral.
    (Docstring corrected 2026-08-08: it previously claimed a 'No signal' state
    and a rollup over prior history, neither of which was implemented; the
    unused `existing` param was dropped at the same time.)"""
    latest_signal = (latest_signal or "NEUTRAL").upper()
    label = {"POSITIVE": "Positive", "NEGATIVE": "Negative"}.get(latest_signal, "Neutral")
    return label


def augment_live(companies, max_retries: int, model: str, sleep_between: float):
    import anthropic  # imported lazily so --offline never requires the package/key

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY is not set. Export it or pass --offline.", file=sys.stderr)
        sys.exit(1)
    client = anthropic.Anthropic(api_key=api_key)

    results = []
    for company in companies:
        attempt = 0
        row = {"company_name": company}
        missing = None
        while True:
            attempt += 1
            data = call_agent(client, model, company, missing)
            row.update(
                location=data.get("location", "NOT FOUND"),
                phone=data.get("phone", "NOT FOUND"),
                website=data.get("website", "NOT FOUND"),
                confidence=data.get("confidence", "LOW"),
                source_url=data.get("source_url", "NOT FOUND"),
                notes=data.get("notes", ""),
            )
            missing = missing_fields_for(row)
            if not missing or attempt > max_retries:
                if missing:
                    row["notes"] = (row.get("notes") or "") + \
                        f" [after {attempt} attempts, still unresolved: {', '.join(missing)}]"
                break
            print(f"  retry {attempt}/{max_retries} for {company}: still missing {missing}")
            time.sleep(sleep_between)
        results.append(row)
        time.sleep(sleep_between)
    return results


def augment_offline(companies, seed_path: str):
    """Replay already-researched data instead of calling the API. Used by default in CI."""
    seed = {}
    with open(seed_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            seed[row["company_name"]] = row

    results = []
    for company in companies:
        if company in seed:
            results.append(seed[company])
            continue
        # BUG FIX (audit 2026-08-08): the research pass sometimes disambiguates a
        # starter name in the seed, e.g. starter "Stanley" was researched and saved
        # as "Stanley (Stanley 1913)". Exact-match-only lookup silently degraded
        # such rows to all-NOT-FOUND on every offline replay. Accept a UNIQUE seed
        # row matching the rename pattern "<starter name> (<qualifier>)"; if zero
        # or several seed rows match, keep the honest NOT FOUND fallback rather
        # than guessing between candidates.
        renamed = [name for name in seed if name.startswith(company + " (")]
        if len(renamed) == 1:
            results.append(seed[renamed[0]])
            continue
        results.append({
            "company_name": company,
            "location": "NOT FOUND", "phone": "NOT FOUND", "website": "NOT FOUND",
            "confidence": "LOW", "source_url": "NOT FOUND",
            "notes": "no seed data for this company; run with --live to research it",
        })
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", help="CSV with a company_name column (base research mode)")
    parser.add_argument("--output", help="Where to write the augmented CSV (base research mode)")
    parser.add_argument("--seed", default=os.path.join(os.path.dirname(__file__), "..", "data", "augmented-companies.csv"),
                         help="Seed file used by --offline mode")
    parser.add_argument("--live", action="store_true", help="Call the Anthropic API + web search for real")
    parser.add_argument("--offline", action="store_true", help="Replay --seed instead of calling any API (default if neither flag given)")
    parser.add_argument("--max-retries", type=int, default=2, help="Retries per row on LOW confidence / missing fields")
    parser.add_argument("--model", default="claude-sonnet-4-5", help="Anthropic model to use in --live mode")
    parser.add_argument("--sleep", type=float, default=0.5, help="Seconds between API calls (politeness/rate-limit)")
    parser.add_argument("--enrich", action="store_true",
                         help="Progressive-enrichment loop mode instead of base research: reads --data, "
                              "advances every row one tier (contact info -> trading info -> signal log), "
                              "writes back to --data in place. Requires --live (state is only meaningful "
                              "against real research). See ENRICH_TIER_FIELDS for what each tier adds.")
    parser.add_argument("--data", default=os.path.join(os.path.dirname(__file__), "..", "data", "augmented-companies.csv"),
                         help="CSV to read/update in --enrich mode")
    args = parser.parse_args()

    if args.live and args.offline:
        parser.error("--live and --offline are mutually exclusive")
    live = args.live and not args.offline

    if args.enrich:
        if not live:
            parser.error("--enrich requires --live (there is nothing meaningful to replay offline; "
                          "the whole point is genuinely new information each run)")
        with open(args.data, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            base_fieldnames = reader.fieldnames
            rows = list(reader)

        today = time.strftime("%Y-%m-%d")
        print(f"Enriching {len(rows)} companies one tier further (LIVE API)...")
        rows = enrich_live(rows, args.model, args.sleep, today)

        fieldnames = list(base_fieldnames)
        for col in ENRICH_COLUMNS:
            if col not in fieldnames:
                fieldnames.append(col)
        with open(args.data, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow({k: row.get(k, "") for k in fieldnames})
        print(f"Updated {len(rows)} rows in place at {args.data}")
        return

    if not args.input or not args.output:
        parser.error("--input and --output are required unless --enrich is given")

    with open(args.input, newline="", encoding="utf-8") as f:
        companies = [row["company_name"] for row in csv.DictReader(f) if row.get("company_name")]

    print(f"Augmenting {len(companies)} companies ({'LIVE API' if live else 'OFFLINE seed replay'})...")

    if live:
        results = augment_live(companies, args.max_retries, args.model, args.sleep)
    else:
        results = augment_offline(companies, args.seed)

    # BUG FIX (audit 2026-08-08): this used to write only the 7 base columns, so
    # every base augmentation run (including the weekly scheduled CI run) stripped
    # the 9 enrichment columns from the output CSV and reset every company back to
    # tier 0 -- and the workflow's later --enrich step then restarted from scratch
    # and the bot committed the regression. The output schema is now always the
    # full base + enrichment column set, and any enrichment state already present
    # in the existing output file is merged into the new rows (fill-blanks-only,
    # keyed by company_name) before writing, so a base re-augmentation can never
    # destroy enrichment progress.
    base_fieldnames = ["company_name", "location", "phone", "website", "confidence", "source_url", "notes"]
    fieldnames = base_fieldnames + [c for c in ENRICH_COLUMNS if c not in base_fieldnames]

    if os.path.exists(args.output):
        with open(args.output, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            existing = (
                {r["company_name"]: r for r in reader}
                if reader.fieldnames and "company_name" in reader.fieldnames
                else {}
            )
        for row in results:
            prev = existing.get(row.get("company_name"))
            if prev:
                for col in ENRICH_COLUMNS:
                    if not (row.get(col) or "").strip():
                        row[col] = prev.get(col, "")

    with open(args.output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in results:
            writer.writerow({k: row.get(k, "") for k in fieldnames})

    print(f"Wrote {len(results)} rows to {args.output}")


if __name__ == "__main__":
    main()
