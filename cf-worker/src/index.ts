export interface Env {
  COMPANY_DATA: KVNamespace;
}

interface CompanyRow {
  company_name: string;
  location: string;
  phone: string;
  website: string;
  confidence: "HIGH" | "MEDIUM" | "LOW";
  source_url: string;
  notes: string;
  enrichment_tier?: string;
  social_links?: string;
  is_public?: string;
  stock_ticker?: string;
  parent_company?: string;
  employee_estimate?: string;
  recent_news?: string;
  momentum?: string;
  last_enriched?: string;
}

function renderHtml(rows: CompanyRow[]): string {
  const confBadge = (c: string) =>
    c === "HIGH" ? "background:#dcfce7;color:#166534"
    : c === "MEDIUM" ? "background:#fef3c7;color:#92400e"
    : "background:#fee2e2;color:#991b1b";

  const momentumBadge = (m?: string) => {
    if (m === "Positive") return "background:#dcfce7;color:#166534";
    if (m === "Negative") return "background:#fee2e2;color:#991b1b";
    if (m === "Neutral") return "background:#e2e8f0;color:#334155";
    return "background:#f1f5f9;color:#94a3b8";
  };

  const tableRows = rows
    .map(
      (r) => `
      <tr>
        <td>${escapeHtml(r.company_name)}</td>
        <td>${escapeHtml(r.location)}</td>
        <td>${escapeHtml(r.phone)}</td>
        <td><a href="${escapeHtml(r.website)}" target="_blank" rel="noopener">${escapeHtml(r.website)}</a></td>
        <td><span style="padding:2px 8px;border-radius:999px;font-size:12px;${confBadge(r.confidence)}">${r.confidence}</span></td>
        <td><a href="${escapeHtml(r.source_url)}" target="_blank" rel="noopener">source</a></td>
        <td style="max-width:220px;font-size:12px;color:#666;">${escapeHtml(r.notes || "")}</td>
        <td style="font-size:12px;">${escapeHtml(r.social_links || "")}</td>
        <td style="font-size:12px;">${escapeHtml(r.parent_company || "")}${r.stock_ticker && r.stock_ticker !== "N/A" ? ` (${escapeHtml(r.stock_ticker)})` : ""}</td>
        <td style="max-width:220px;font-size:12px;color:#666;">${escapeHtml(r.recent_news || "")}</td>
        <td><span style="padding:2px 8px;border-radius:999px;font-size:12px;${momentumBadge(r.momentum)}">${escapeHtml(r.momentum || "No signal")}</span></td>
      </tr>`
    )
    .join("");

  return `<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AI Data Augmentor — Live Output</title>
  <style>
    body { font-family: -apple-system, Segoe UI, sans-serif; margin: 0; padding: 24px; background: #f8fafc; color: #0f172a; }
    h1 { font-size: 20px; margin-bottom: 4px; }
    p.sub { color: #64748b; margin-top: 0; font-size: 14px; max-width: 760px; }
    table { width: 100%; border-collapse: collapse; background: white; border-radius: 8px; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
    th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid #eef2f7; font-size: 13px; vertical-align: top; }
    th { background: #1f2937; color: white; position: sticky; top: 0; }
    tr:hover { background: #f1f5f9; }
  </style>
</head>
<body>
  <h1>AI Data Augmentor — Live Output</h1>
  <p class="sub">Served from Cloudflare Workers + KV. Data: <a href="/api/companies">/api/companies</a> (JSON).
  Company Signal Tracker columns (social/trading info, momentum) advance one tier per scheduled loop run —
  informational only, not investment advice.</p>
  <table>
    <thead><tr><th>Company</th><th>Location</th><th>Phone</th><th>Website</th><th>Confidence</th><th>Source</th><th>Notes</th><th>Social</th><th>Parent / Ticker</th><th>Recent News</th><th>Momentum</th></tr></thead>
    <tbody>${tableRows}</tbody>
  </table>
</body>
</html>`;
}

function escapeHtml(s: string): string {
  return (s || "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] as string)
  );
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    const raw = await env.COMPANY_DATA.get("data");
    const rows: CompanyRow[] = raw ? JSON.parse(raw) : [];

    if (url.pathname === "/api/companies") {
      return Response.json(rows, {
        headers: { "cache-control": "public, max-age=300" },
      });
    }

    if (url.pathname === "/api/health") {
      return Response.json({ ok: true, rowCount: rows.length });
    }

    return new Response(renderHtml(rows), {
      headers: { "content-type": "text/html; charset=utf-8", "cache-control": "public, max-age=300" },
    });
  },
};
