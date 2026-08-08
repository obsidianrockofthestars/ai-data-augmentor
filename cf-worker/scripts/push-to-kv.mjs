// Converts data/augmented-companies.csv to JSON and pushes it into the
// COMPANY_DATA KV namespace under the key "data", via wrangler. Requires
// CLOUDFLARE_API_TOKEN (scoped to Workers Scripts:Edit + Workers KV
// Storage:Edit only, per .env.example — strictly this script uses just the
// KV half) and CLOUDFLARE_ACCOUNT_ID in the environment, and wrangler.toml's
// kv_namespaces id filled in (see `npm run kv:create` first).
//
// Usage: node scripts/push-to-kv.mjs
import { execSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const csvPath = path.join(__dirname, "..", "..", "data", "augmented-companies.csv");
const jsonPath = path.join(__dirname, "..", "..", "data", "augmented-companies.json");

// First version of this (split-on-"\n", then split each line on ",") had two real bugs,
// both caught by an independent review, one after it had already shipped live:
//   1. Splitting on "\n" alone left a trailing "\r" on every line's last field, since
//      Python's csv.writer emits RFC4180-correct CRLF ("last_enriched" -> "last_enriched\r"
//      in the live JSON's key). Fixed 2026-08-05, but only by normalizing CRLF first --
//      the underlying design (split into lines BEFORE parsing quotes) was still wrong.
//   2. RFC4180 allows a literal newline inside a quoted field. Splitting into lines
//      before any quote-awareness would corrupt that field into two broken rows. Never
//      triggered by this project's actual data (no field currently contains an embedded
//      newline), but flagged as a real design gap during review, not just the reported
//      symptom -- fixed properly here: single-pass, quote-aware, only treats \n/\r\n as
//      a record boundary when OUTSIDE quotes.
function parseCsv(text) {
  const records = [];
  let field = "";
  let row = [];
  let inQuotes = false;
  let i = 0;
  const pushField = () => { row.push(field); field = ""; };
  const pushRow = () => { pushField(); records.push(row); row = []; };

  while (i < text.length) {
    const c = text[i];
    if (inQuotes) {
      if (c === '"' && text[i + 1] === '"') { field += '"'; i += 2; continue; }
      if (c === '"') { inQuotes = false; i++; continue; }
      field += c; i++; continue;
    }
    if (c === '"') { inQuotes = true; i++; continue; }
    if (c === ",") { pushField(); i++; continue; }
    if (c === "\r" && text[i + 1] === "\n") { pushRow(); i += 2; continue; }
    if (c === "\n" || c === "\r") { pushRow(); i++; continue; }
    field += c; i++;
  }
  // Trailing record with no final newline (or a lone trailing blank record).
  if (field !== "" || row.length > 0) pushRow();
  const nonEmpty = records.filter((r) => !(r.length === 1 && r[0] === ""));

  const [headers, ...dataRows] = nonEmpty;
  return dataRows.map((values) =>
    Object.fromEntries(headers.map((h, idx) => [h, values[idx] ?? ""]))
  );
}

const rows = parseCsv(readFileSync(csvPath, "utf-8"));
writeFileSync(jsonPath, JSON.stringify(rows, null, 2));
console.log(`Converted ${rows.length} rows -> ${jsonPath}`);

execSync(
  `npx wrangler kv key put --binding=COMPANY_DATA "data" --path="${jsonPath}" --remote`,
  { stdio: "inherit", cwd: path.join(__dirname, "..") }
);
console.log("Pushed to Cloudflare KV.");
