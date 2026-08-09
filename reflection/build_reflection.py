from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, ListFlowable, ListItem
from reportlab.lib import colors

doc = SimpleDocTemplate(
    "reflection.pdf",
    pagesize=letter,
    topMargin=0.38 * inch,
    bottomMargin=0.38 * inch,
    leftMargin=0.65 * inch,
    rightMargin=0.65 * inch,
)

styles = getSampleStyleSheet()
title_style = ParagraphStyle("TitleX", parent=styles["Title"], fontSize=13.5, spaceAfter=1)
sub_style = ParagraphStyle("Sub", parent=styles["Normal"], fontSize=8.5, textColor=colors.grey, spaceAfter=7)
h_style = ParagraphStyle("H", parent=styles["Heading2"], fontSize=10, spaceBefore=4, spaceAfter=1.5, textColor=colors.HexColor("#1f2937"))
body_style = ParagraphStyle("Body", parent=styles["Normal"], fontSize=8.3, leading=10.3, alignment=TA_LEFT)
bullet_style = ParagraphStyle("Bullet", parent=body_style, leftIndent=12, spaceAfter=1)

story = []
story.append(Paragraph("AI Data Augmentor — Assignment Reflection", title_style))
story.append(Paragraph(
    "Dylan Leeson · CAIO1 Assignment #3 · Claude (Anthropic), via Claude Cowork · "
    'Repo: <link href="https://github.com/obsidianrockofthestars/ai-data-augmentor" color="blue">'
    "github.com/obsidianrockofthestars/ai-data-augmentor</link> · "
    'Live: <link href="https://ai-data-augmentor.dylanleeson.workers.dev" color="blue">'
    "ai-data-augmentor.dylanleeson.workers.dev</link>", sub_style))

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
    "<b>Git/GitHub:</b> repo initialized and committed locally with git; pushed to "
    '<link href="https://github.com/obsidianrockofthestars/ai-data-augmentor" color="blue">'
    "github.com/obsidianrockofthestars/ai-data-augmentor</link> (the required submission link), "
    "with a GitHub Actions workflow running the pipeline on every push/PR. "
    "<b>Bonus-tier stack:</b> Cloudflare Workers (serverless compute) + Workers KV (NoSQL-shaped store) + Cloudflare's "
    "edge network (CDN). The live deployment was provisioned directly with wrangler (<code>wrangler deploy</code> + a KV "
    "push script); the Terraform in <code>infra/</code> documents the same stack as illustrative IaC — validated with "
    "<code>terraform validate</code>, never applied. Cloudflare was chosen over AWS/Azure to avoid handing an AI session "
    "live cloud account credentials for a bonus tier, while staying genuinely live and zero-cost on the free tier.",
    body_style))

story.append(Paragraph("Execution Strategy", h_style))
story.append(Paragraph(
    "The research pass that actually populated the spreadsheet ran as five parallel search agents (10 companies each), "
    "each instructed to cite the source URL relied on per row and answer \"NOT FOUND\" rather than invent a plausible-sounding "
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
        "<b>A real self-correction worth naming.</b> The first pass on \"Sonder\" found a real company (Sonder "
        "Holdings Inc.) but rejected it as an industry mismatch and left the row blank — not a hallucination, but "
        "the wrong call: it hid a real, easily-Googled company instead of surfacing it with a caveat. Caught in "
        "review and corrected: the row now reports Sonder Holdings' last-known contact info flagged as defunct "
        "(bankruptcy, Nov 2025), plus a pointer to the nearest real gear-brand match (Alpkit's \"Sonder\" line). "
        "Lesson: \"can't verify a fit\" should default to a caveated real answer, not a blank row.", bullet_style)),
    ListItem(Paragraph(
        "<b>The subtlest failure was structural, not textual.</b> The enrichment agent's API call forced the model "
        "to answer via the structured report tool on its first output — which meant the web-search tool it was also "
        "given could never actually run. Obeying its \"only report what search verifies\" instruction, the model "
        "answered UNKNOWN for 42/50 companies: a pipeline that <i>looked</i> grounded but structurally could not "
        "ground itself, with output indistinguishable from honest conservatism. It was caught only by executing the "
        "loop live and checking results against known facts (publicly-traded Yeti came back UNKNOWN). Fixed with a "
        "two-call protocol — search first, then force the report — and pinned with regression tests; the same "
        "before/after rows went from 42 UNKNOWN to correctly mapping 23 subsidiaries to their parents. The takeaway "
        "for managing AI error: hallucination control is architecture, not just prompts, and the only test that "
        "counts is running the real thing and reading its output.", bullet_style)),
    ListItem(Paragraph(
        "<b>Partial data (1 field across 2 companies).</b> NEMO Equipment's and Salewa's phone numbers could not "
        "be verified from an authoritative source. Left as NOT FOUND with LOW confidence rather than filled with "
        "a plausible number.", bullet_style)),
    ListItem(Paragraph(
        "<b>Result:</b> 50/50 rows processed, 0 formatting issues, 5 LOW-confidence/not-found flags across 4 of the "
        "50 rows (8% of rows; qa.py's printed summary reports 10% because its metric counts flags, not rows — one row "
        "carries two) — well under the 30% QA threshold, and every flagged field is visible in the notes column for a "
        "30-second human review rather than buried.", bullet_style)),
], bulletType="bullet", start="circle"))

story.append(Paragraph("Post-Submission: Acting on Class Feedback", h_style))
story.append(Paragraph(
    "Asked live in Class 6 whether the CI/CD loop should do more than a scheduled re-check. Jeremy's answer: "
    "looping means telling the AI to improve on its own output each iteration, not just repeat the same check — "
    "and a scheduled run that only re-verifies location/phone/website is close to a no-op, since those rarely "
    "change. Reworked <code>src/augment.py</code>'s loop into a tiered <code>--enrich</code> mode: state "
    "(<code>enrichment_tier</code>) lives in the spreadsheet itself, and each run advances every company one "
    "tier further — contact info, then ownership/trading info, then a rolling recent-news/momentum log that "
    "keeps refreshing rather than sitting idle once reached. Deliberately stopped short of a \"Buy/Sell/Hold\" "
    "board floated during scoping — an AI agent generating trading calls is a line worth not crossing. An "
    "independent adversarial review afterward caught two real issues worth naming rather than hiding: a bug "
    "where the tier-4 news log never actually capped at 3 entries (fixed, verified with a 5-round simulation), "
    "and an overstated supporting argument for the Buy/Sell/Hold refusal (\"most companies here are private\" — "
    "true in aggregate, but Columbia, YETI, and Garmin are directly public; corrected in the README/code, "
    "though the refusal itself didn't depend on that argument being airtight). The enrichment ladder has since "
    "run live end-to-end — 15 companies at tier 3, 35 at tier 4, served from the edge deployment and verified by "
    "reading the live API output (which caught, and fixed, a stale deploy the same day) — and the pipeline's "
    "QA thresholds, tier logic, and both bugs above are now pinned by a 51-test pytest suite gating every CI run.",
    body_style))

doc.build(story)
print("Built reflection.pdf")
