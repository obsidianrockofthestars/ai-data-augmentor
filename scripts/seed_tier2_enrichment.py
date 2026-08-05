#!/usr/bin/env python3
"""
One-time seed for the tier-2 enrichment pass (contact info: LinkedIn + Instagram).

Mirrors build_augmented_from_research.py's pattern: the *research* for this tier was
done by real, source-checking subagents (parallel batches of 10 companies, grounded
web search, "NOT FOUND" rather than guesses, ambiguity noted) run through Claude
Cowork, not by the augment.py CLI directly — this sandbox doesn't hold a standing
ANTHROPIC_API_KEY for augment.py's --live mode to call. The findings are captured
verbatim in data/research/tier2-social-links.json for provenance and replayed here.

Going forward, `python src/augment.py --enrich --live --data data/augmented-companies.csv`
(with the user's own ANTHROPIC_API_KEY) is what actually advances tiers 3 and 4 -- this
script only exists to seed tier 2 so the loop has a real starting point instead of an
empty one.
"""
import csv
import json
import os
import time

HERE = os.path.dirname(__file__)
DATA_CSV = os.path.join(HERE, "..", "data", "augmented-companies.csv")
TIER2_JSON = os.path.join(HERE, "..", "data", "research", "tier2-social-links.json")

ENRICH_COLUMNS = ["enrichment_tier", "social_links", "is_public", "stock_ticker",
                   "parent_company", "employee_estimate", "recent_news", "momentum",
                   "last_enriched"]


def main():
    with open(TIER2_JSON, encoding="utf-8") as f:
        tier2 = {d["company_name"]: d for d in json.load(f)}

    with open(DATA_CSV, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        base_fieldnames = reader.fieldnames
        rows = list(reader)

    today = time.strftime("%Y-%m-%d")
    missing = []
    for row in rows:
        for col in ENRICH_COLUMNS:
            row.setdefault(col, "")
        d = tier2.get(row["company_name"])
        if not d:
            missing.append(row["company_name"])
            continue
        linkedin = d.get("linkedin", "NOT FOUND")
        instagram = d.get("instagram", "NOT FOUND")
        social = f"LinkedIn: {linkedin}; Instagram: {instagram}"
        row["social_links"] = social
        if d.get("notes"):
            existing_notes = (row.get("notes") or "").strip()
            row["notes"] = (existing_notes + (" | " if existing_notes else "") +
                             f"[tier2] {d['notes']}")
        row["enrichment_tier"] = "2"
        row["last_enriched"] = today

    if missing:
        raise SystemExit(f"No tier-2 research found for: {missing}")

    fieldnames = list(base_fieldnames)
    for col in ENRICH_COLUMNS:
        if col not in fieldnames:
            fieldnames.append(col)

    with open(DATA_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})

    print(f"Seeded tier-2 (contact info) for {len(rows)} companies -> {DATA_CSV}")


if __name__ == "__main__":
    main()
