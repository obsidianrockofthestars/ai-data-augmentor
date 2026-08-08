"""Tests for src/qa.py: row scoring (qa_row / run_qa) and the CLI QA gate.

The gate's pass/fail logic (exit codes, the 30% flagged-row threshold, the
zero-tolerance format-issue rule) lives in qa.py's __main__ block, so it is
exercised the way CI exercises it: by running `python src/qa.py <csv>` as a
subprocess and asserting on the real exit code. No network involved anywhere.
"""
import csv
import os
import subprocess
import sys

import pytest

from qa import QAReport, qa_row, run_qa

QA_SCRIPT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src", "qa.py"))

FIELDNAMES = ["company_name", "location", "phone", "website", "confidence", "source_url", "notes"]


def make_row(**overrides):
    """A fully clean row that produces zero issues and zero flags."""
    row = {
        "company_name": "Acme Outdoor Co",
        "location": "Denver, CO",
        "phone": "(800) 555-0100",
        "website": "https://acmeoutdoor.example.com",
        "confidence": "HIGH",
        "source_url": "https://acmeoutdoor.example.com/contact",
        "notes": "",
    }
    row.update(overrides)
    return row


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return str(path)


def run_gate(csv_path):
    """Run the QA gate exactly like the GitHub Actions step does."""
    return subprocess.run(
        [sys.executable, QA_SCRIPT, str(csv_path)],
        capture_output=True,
        text=True,
    )


# ---------------------------------------------------------------------------
# qa_row unit behavior
# ---------------------------------------------------------------------------

def test_clean_row_produces_no_issues_and_counts_high():
    report = QAReport()
    qa_row(make_row(), 2, report)
    assert report.issues == []
    assert (report.high, report.medium, report.low) == (1, 0, 0)
    assert report.flagged_rows == 0


def test_confidence_levels_are_tallied_separately():
    report = QAReport()
    qa_row(make_row(confidence="HIGH"), 2, report)
    qa_row(make_row(confidence="medium"), 3, report)  # case-insensitive
    qa_row(make_row(confidence="LOW"), 4, report)
    assert (report.high, report.medium, report.low) == (1, 1, 1)
    assert report.issues == []


def test_unrecognized_confidence_is_an_issue_not_a_tally():
    report = QAReport()
    qa_row(make_row(confidence="VERY SURE"), 2, report)
    assert (report.high, report.medium, report.low) == (0, 0, 0)
    assert len(report.issues) == 1
    assert report.issues[0].field == "confidence"


def test_not_found_and_empty_fields_increment_not_found_counters():
    report = QAReport()
    qa_row(make_row(phone="NOT FOUND", location="", website="not found"), 2, report)
    assert report.not_found_phone == 1
    assert report.not_found_location == 1
    assert report.not_found_website == 1
    # NOT FOUND is an honest blank, never a format issue
    assert report.issues == []


def test_malformed_phone_is_flagged_as_format_issue():
    report = QAReport()
    qa_row(make_row(phone="call the front desk"), 2, report)
    assert len(report.issues) == 1
    assert report.issues[0].field == "phone"
    assert report.not_found_phone == 0


def test_valid_international_phone_formats_pass():
    report = QAReport()
    for phone in ["+49 30 1234567", "(800) 555-0100", "555.0100", "+1-303-555-0100"]:
        qa_row(make_row(phone=phone), 2, report)
    assert report.issues == []


def test_website_without_scheme_is_flagged():
    report = QAReport()
    qa_row(make_row(website="www.acme.example.com"), 2, report)
    assert len(report.issues) == 1
    assert report.issues[0].field == "website"


def test_missing_source_url_is_flagged():
    report = QAReport()
    qa_row(make_row(source_url="   "), 2, report)
    assert len(report.issues) == 1
    assert report.issues[0].field == "source_url"


def test_flagged_rows_sums_low_and_missing_phone_and_website():
    report = QAReport()
    qa_row(make_row(confidence="LOW"), 2, report)
    qa_row(make_row(phone="NOT FOUND"), 3, report)
    qa_row(make_row(website="NOT FOUND"), 4, report)
    qa_row(make_row(location="NOT FOUND"), 5, report)  # location alone does NOT flag
    assert report.flagged_rows == 3


def test_enrichment_tier_counts_are_informational():
    report = QAReport()
    row = make_row()
    row["enrichment_tier"] = "4"
    qa_row(row, 2, report)
    qa_row(dict(row), 3, report)
    assert report.tier_counts == {"4": 2}
    assert report.issues == []


def test_run_qa_raises_on_missing_required_columns(tmp_path):
    path = tmp_path / "bad.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["company_name", "phone"])
        writer.writeheader()
        writer.writerow({"company_name": "Acme", "phone": "555-0100"})
    with pytest.raises(ValueError, match="missing required columns"):
        run_qa(str(path))


def test_run_qa_counts_all_rows(tmp_path):
    path = write_csv(tmp_path / "ok.csv", [make_row() for _ in range(5)])
    report = run_qa(path)
    assert report.total_rows == 5
    assert report.high == 5


# ---------------------------------------------------------------------------
# CLI gate: exit codes and thresholds, run exactly as CI runs it
# ---------------------------------------------------------------------------

def test_gate_passes_on_clean_data(tmp_path):
    path = write_csv(tmp_path / "clean.csv", [make_row() for _ in range(10)])
    result = run_gate(path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS" in result.stdout


def test_gate_fails_on_any_format_issue(tmp_path):
    rows = [make_row() for _ in range(9)]
    rows.append(make_row(phone="ask for Steve"))
    path = write_csv(tmp_path / "issue.csv", rows)
    result = run_gate(path)
    assert result.returncode == 1
    assert "FAIL" in result.stdout
    assert "issue(s) found" in result.stdout


def test_gate_passes_at_exactly_30_percent_flagged(tmp_path):
    # 3 of 10 rows LOW-confidence = 0.30 exactly; the gate is strictly >0.30.
    rows = [make_row() for _ in range(7)] + [make_row(confidence="LOW") for _ in range(3)]
    path = write_csv(tmp_path / "edge_pass.csv", rows)
    result = run_gate(path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS" in result.stdout


def test_gate_fails_just_over_30_percent_flagged(tmp_path):
    # 4 of 10 rows flagged = 0.40 > 0.30 -> fail with exit 1.
    rows = [make_row() for _ in range(6)] + [make_row(confidence="LOW") for _ in range(4)]
    path = write_csv(tmp_path / "edge_fail.csv", rows)
    result = run_gate(path)
    assert result.returncode == 1
    assert "FAIL" in result.stdout
    assert "threshold 30%" in result.stdout


def test_gate_counts_missing_phone_and_website_toward_threshold(tmp_path):
    # 2 missing phones + 2 missing websites on distinct rows = 4/10 flagged -> fail.
    rows = (
        [make_row() for _ in range(6)]
        + [make_row(phone="NOT FOUND") for _ in range(2)]
        + [make_row(website="NOT FOUND") for _ in range(2)]
    )
    path = write_csv(tmp_path / "mixed_fail.csv", rows)
    result = run_gate(path)
    assert result.returncode == 1


def test_gate_fails_on_empty_dataset(tmp_path):
    # Header-only CSV: zero rows means flagged_ratio defaults to 1.0 -> fail,
    # so an accidentally-truncated dataset can never slip through as "clean".
    path = write_csv(tmp_path / "empty.csv", [])
    result = run_gate(path)
    assert result.returncode == 1


def test_gate_exits_2_on_bad_usage():
    result = subprocess.run([sys.executable, QA_SCRIPT], capture_output=True, text=True)
    assert result.returncode == 2
