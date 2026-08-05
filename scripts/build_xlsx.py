#!/usr/bin/env python3
"""Rebuild data/augmented-companies.xlsx from the CSV — color-coded by confidence,
frozen header row. Re-run this any time the CSV changes (base research or --enrich)."""
import csv
import os

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

HERE = os.path.dirname(__file__)
CSV_PATH = os.path.join(HERE, "..", "data", "augmented-companies.csv")
XLSX_PATH = os.path.join(HERE, "..", "data", "augmented-companies.xlsx")

LOW_FILL = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
MEDIUM_FILL = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
HEADER_FILL = PatternFill(start_color="1F2937", end_color="1F2937", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True)


def main():
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        rows = list(reader)

    wb = Workbook()
    ws = wb.active
    ws.title = "Companies"

    ws.append(fieldnames)
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
    ws.freeze_panes = "A2"

    for row in rows:
        ws.append([row.get(f, "") for f in fieldnames])
        conf = (row.get("confidence") or "").strip().upper()
        if conf == "LOW":
            fill = LOW_FILL
        elif conf == "MEDIUM":
            fill = MEDIUM_FILL
        else:
            fill = None
        if fill:
            for cell in ws[ws.max_row]:
                cell.fill = fill

    widths = {"company_name": 24, "location": 26, "phone": 16, "website": 30,
              "confidence": 11, "source_url": 34, "notes": 50, "enrichment_tier": 10,
              "social_links": 42, "is_public": 11, "stock_ticker": 12,
              "parent_company": 22, "employee_estimate": 16, "recent_news": 50,
              "momentum": 11, "last_enriched": 13}
    for i, f in enumerate(fieldnames, start=1):
        ws.column_dimensions[get_column_letter(i)].width = widths.get(f, 18)

    wb.save(XLSX_PATH)
    print(f"Wrote {len(rows)} rows to {XLSX_PATH}")


if __name__ == "__main__":
    main()
