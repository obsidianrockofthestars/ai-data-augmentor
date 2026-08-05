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
}

function renderHtml(rows: CompanyRow[]): string {
  const confBadge = (c: string) =>
    c === "HIGH" ? "background:#dcfce7;color:#166534"
    : c === "MEDIUM" ? "background:#fef3c7;color:#92400e"
    : "background:#fee2e2;color:#991b1b";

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
        <td style="max-width:240px;font-size:12px;color:#666;">${escapeHtml(r.notes || "")}</td>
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
    p.sub { color: #64748b; margin-top: 0; font-size: 14px; }
    table { width: 100%; border-collapse: collapse; background: white; border-radius: 8px; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
    th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid #eef2f7; font-size: 13px; vertical-align: top; }
    th { background: #1f2937; color: white; position: sticky; top: 0; }
    tr:hover { background: #f1f5f9; }
  </style>
</head>
<body>
  <h1>AI Data Augmentor — Live Output</h1>
  <p class="sub">Served from Cloudflare Workers + KV. Data: <a href="/api/companies">/api/companies</a> (JSON).</p>
  <table>
    <thead><tr><th>Company</th><th>Location</th><th>Phone</th><th>Website</th><th>Confidence</th><th>Source</th><th>Notes</th></tr></thead>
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
