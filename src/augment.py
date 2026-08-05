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
        else:
            results.append({
                "company_name": company,
                "location": "NOT FOUND", "phone": "NOT FOUND", "website": "NOT FOUND",
                "confidence": "LOW", "source_url": "NOT FOUND",
                "notes": "no seed data for this company; run with --live to research it",
            })
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", required=True, help="CSV with a company_name column")
    parser.add_argument("--output", required=True, help="Where to write the augmented CSV")
    parser.add_argument("--seed", default=os.path.join(os.path.dirname(__file__), "..", "data", "augmented-companies.csv"),
                         help="Seed file used by --offline mode")
    parser.add_argument("--live", action="store_true", help="Call the Anthropic API + web search for real")
    parser.add_argument("--offline", action="store_true", help="Replay --seed instead of calling any API (default if neither flag given)")
    parser.add_argument("--max-retries", type=int, default=2, help="Retries per row on LOW confidence / missing fields")
    parser.add_argument("--model", default="claude-sonnet-4-5", help="Anthropic model to use in --live mode")
    parser.add_argument("--sleep", type=float, default=0.5, help="Seconds between API calls (politeness/rate-limit)")
    args = parser.parse_args()

    if args.live and args.offline:
        parser.error("--live and --offline are mutually exclusive")
    live = args.live and not args.offline

    with open(args.input, newline="", encoding="utf-8") as f:
        companies = [row["company_name"] for row in csv.DictReader(f) if row.get("company_name")]

    print(f"Augmenting {len(companies)} companies ({'LIVE API' if live else 'OFFLINE seed replay'})...")

    if live:
        results = augment_live(companies, args.max_retries, args.model, args.sleep)
    else:
        results = augment_offline(companies, args.seed)

    fieldnames = ["company_name", "location", "phone", "website", "confidence", "source_url", "notes"]
    with open(args.output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in results:
            writer.writerow({k: row.get(k, "") for k in fieldnames})

    print(f"Wrote {len(results)} rows to {args.output}")


if __name__ == "__main__":
    main()
