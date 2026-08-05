"""
Quality-assurance checks for the augmented company spreadsheet.

Used two ways:
  1. As a library, imported by augment.py to score each row right after lookup.
  2. As a CLI, run standalone (and by GitHub Actions) against a finished CSV to
     gate the pipeline: `python src/qa.py data/augmented-companies.csv`
     Exits non-zero if hallucination-risk thresholds are exceeded, so CI fails
     loudly instead of silently shipping bad data.

Design note: this does NOT try to re-verify every phone number against a live
source (that would just be another network call that can itself be wrong).
Instead it checks the *shape* of the data (formatting, required fields present,
confidence distribution) and flags anything a human should eyeball before the
spreadsheet is called "clean and usable," per the assignment's QA requirement.
"""
import csv
import re
import sys
from dataclasses import dataclass, field

REQUIRED_COLUMNS = ["company_name", "location", "phone", "website", "confidence", "source_url"]
VALID_CONFIDENCE = {"HIGH", "MEDIUM", "LOW"}

# Loose but useful: catches obviously malformed phone numbers without being so
# strict it flags every valid international format as broken.
PHONE_RE = re.compile(r"^[\d\s().+\-]{7,25}$")
URL_RE = re.compile(r"^https?://", re.IGNORECASE)


@dataclass
class RowIssue:
    row_number: int
    company: str
    field: str
    problem: str


@dataclass
class QAReport:
    total_rows: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0
    not_found_phone: int = 0
    not_found_location: int = 0
    not_found_website: int = 0
    issues: list = field(default_factory=list)
    tier_counts: dict = field(default_factory=dict)  # informational only, never gates CI

    @property
    def flagged_rows(self):
        return self.low + self.not_found_phone + self.not_found_website

    def to_text(self):
        lines = [
            f"QA SUMMARY: {self.total_rows} rows",
            f"  confidence: HIGH={self.high} MEDIUM={self.medium} LOW={self.low}",
            f"  NOT FOUND: phone={self.not_found_phone} location={self.not_found_location} website={self.not_found_website}",
            f"  format issues: {len(self.issues)}",
        ]
        if self.tier_counts:
            tiers = ", ".join(f"tier{t}={c}" for t, c in sorted(self.tier_counts.items()))
            lines.append(f"  enrichment tiers (informational, not gated): {tiers}")
        if self.issues:
            lines.append("  --- issues ---")
            for i in self.issues:
                lines.append(f"  row {i.row_number} [{i.company}] {i.field}: {i.problem}")
        return "\n".join(lines)


def qa_row(row: dict, row_number: int, report: QAReport):
    """Score a single already-populated row. Mutates report in place."""
    company = row.get("company_name", "UNKNOWN")

    conf = (row.get("confidence") or "").strip().upper()
    if conf not in VALID_CONFIDENCE:
        report.issues.append(RowIssue(row_number, company, "confidence", f"unrecognized value '{conf}'"))
    elif conf == "HIGH":
        report.high += 1
    elif conf == "MEDIUM":
        report.medium += 1
    else:
        report.low += 1

    phone = (row.get("phone") or "").strip()
    if phone.upper() == "NOT FOUND" or not phone:
        report.not_found_phone += 1
    elif not PHONE_RE.match(phone):
        report.issues.append(RowIssue(row_number, company, "phone", f"unexpected format: '{phone}'"))

    location = (row.get("location") or "").strip()
    if location.upper() == "NOT FOUND" or not location:
        report.not_found_location += 1

    website = (row.get("website") or "").strip()
    if website.upper() == "NOT FOUND" or not website:
        report.not_found_website += 1
    elif not URL_RE.match(website):
        report.issues.append(RowIssue(row_number, company, "website", f"missing http(s):// scheme: '{website}'"))

    if not (row.get("source_url") or "").strip():
        report.issues.append(RowIssue(row_number, company, "source_url", "no source cited for this row"))

    tier_raw = (row.get("enrichment_tier") or "").strip()
    if tier_raw:
        report.tier_counts[tier_raw] = report.tier_counts.get(tier_raw, 0) + 1


def run_qa(csv_path: str) -> QAReport:
    report = QAReport()
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing_cols = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
        if missing_cols:
            raise ValueError(f"{csv_path} is missing required columns: {missing_cols}")
        for i, row in enumerate(reader, start=2):  # row 1 is the header
            report.total_rows += 1
            qa_row(row, i, report)
    return report


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python src/qa.py <path-to-augmented-csv>")
        sys.exit(2)

    report = run_qa(sys.argv[1])
    print(report.to_text())

    # Gate: fail CI if format issues exist (real errors) or if more than 30%
    # of rows are LOW-confidence/not-found (data quality below "usable").
    flagged_ratio = report.flagged_rows / report.total_rows if report.total_rows else 1.0
    if report.issues:
        print(f"\nFAIL: {len(report.issues)} formatting/hallucination-risk issue(s) found.")
        sys.exit(1)
    if flagged_ratio > 0.30:
        print(f"\nFAIL: {flagged_ratio:.0%} of rows are LOW-confidence or missing data (threshold 30%).")
        sys.exit(1)

    print("\nPASS: data is clean and within quality thresholds.")
    sys.exit(0)
