from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, ListFlowable, ListItem
from reportlab.lib import colors

doc = SimpleDocTemplate(
    "reflection.pdf",
    pagesize=letter,
    topMargin=0.6 * inch,
    bottomMargin=0.6 * inch,
    leftMargin=0.7 * inch,
    rightMargin=0.7 * inch,
)

styles = getSampleStyleSheet()
title_style = ParagraphStyle("TitleX", parent=styles["Title"], fontSize=16, spaceAfter=2)
sub_style = ParagraphStyle("Sub", parent=styles["Normal"], fontSize=9, textColor=colors.grey, spaceAfter=10)
h_style = ParagraphStyle("H", parent=styles["Heading2"], fontSize=11.5, spaceBefore=8, spaceAfter=3, textColor=colors.HexColor("#1f2937"))
body_style = ParagraphStyle("Body", parent=styles["Normal"], fontSize=9.6, leading=13, alignment=TA_LEFT)
bullet_style = ParagraphStyle("Bullet", parent=body_style, leftIndent=12, spaceAfter=2)

story = []
story.append(Paragraph("AI Data Augmentor — Assignment Reflection", title_style))
story.append(Paragraph("Dylan Leeson · CAIO1 Assignment #3 · Claude (Anthropic), via Claude Cowork", sub_style))

story.append(Paragraph("Objective", h_style))
story.append(Paragraph(
    "Build an agent that turns a bare list of 50 apparel/outdoor-gear company names into a spreadsheet "
    "augmented with headquarters location, phone number, and website, grounded in real search results "
    "rather than model guesses, and QA-gated against hallucination before it's called usable.",
    body_style))

story.append(Paragraph("Tool Stack", h_style))
story.append(Paragraph(
    "<b>Vibe coding account:</b> Claude, via Claude Cowork (Anthropic's agentic dev environment), as recommended. "
    "<b>Language/runtime:</b> Python 3.11 (agent + QA gate), TypeScript (Cloudflare Worker). "
    "<b>Git/GitHub:</b> repo initialized and committed locally with git; pushed to GitHub as the required submission link, "
    "with a GitHub Actions workflow running the pipeline on every push/PR. "
    "<b>Bonus-tier stack:</b> Cloudflare Workers (serverless compute) + Workers KV (NoSQL-shaped store) + Cloudflare's "
    "edge network (CDN), provisioned with Terraform, chosen over AWS/Azure to avoid handing an AI session live cloud "
    "account credentials for a bonus tier, while staying genuinely live and zero-cost on the free tier.",
    body_style))

story.append(Paragraph("Execution Strategy", h_style))
story.append(Paragraph(
    "The research pass that actually populated the spreadsheet ran as five parallel search agents (10 companies each), "
    "each instructed to cite a source URL per field and answer \"NOT FOUND\" rather than invent a plausible-sounding "
    "answer — this is the highest-volume, most parallelizable part of the job, so it ran as batched subagent work "
    "rather than one long sequential pass. That same behavior is codified into the reusable script, "
    "<code>src/augment.py</code>: it calls the Anthropic API with the web_search tool, forces every answer through a "
    "structured <code>report_company_data</code> tool call (fixed schema, not free text), and — per the Super-Extra "
    "\"replace one-shot with looping\" requirement — retries any row that comes back low-confidence or missing a "
    "required field, up to twice, with a sharper prompt naming exactly what's still unverified. "
    "<code>src/qa.py</code> then gates the output: required fields present, phone/URL formats sane, a source cited "
    "per row, and the proportion of low-confidence/not-found rows under 30%. That same gate runs in CI on every push.",
    body_style))

story.append(Paragraph("Challenges &amp; Quality Control", h_style))
story.append(ListFlowable([
    ListItem(Paragraph(
        "<b>Ambiguous names.</b> Garmin, Suunto, and Stanley all collide with other brands/products. "
        "Mitigation: the agent was explicitly instructed to note ambiguity rather than silently pick a meaning — "
        "each shows up in the notes column instead of a confident wrong answer.", bullet_style)),
    ListItem(Paragraph(
        "<b>No verifiable match at all.</b> \"Sonder\" does not resolve to a real, established apparel/gear company "
        "under a genuine search attempt. The safest answer was to leave it blank and say so, not to guess the "
        "closest-sounding company.", bullet_style)),
    ListItem(Paragraph(
        "<b>Partial data (5 fields across 4 companies).</b> A few phone numbers and one HQ location could not be "
        "verified from an authoritative source (e.g. NEMO Equipment's phone, Salewa's phone). Left as NOT FOUND "
        "with LOW/MEDIUM confidence rather than filled with a plausible number.", bullet_style)),
    ListItem(Paragraph(
        "<b>Result:</b> 50/50 rows processed, 0 formatting issues, 14% of rows flagged LOW-confidence/not-found "
        "(under the 30% QA threshold) — every flagged field is visible in the notes column for a 30-second human "
        "review rather than buried.", bullet_style)),
], bulletType="bullet", start="circle"))

doc.build(story)
print("Built reflection.pdf")
