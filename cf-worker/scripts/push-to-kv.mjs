// Converts data/augmented-companies.csv to JSON and pushes it into the
// COMPANY_DATA KV namespace under the key "data", via wrangler. Requires
// CLOUDFLARE_API_TOKEN (Workers KV: Edit) and CLOUDFLARE_ACCOUNT_ID in the
// environment, and wrangler.toml's kv_namespaces id filled in (see
// `npm run kv:create` first).
//
// Usage: node scripts/push-to-kv.mjs
import { execSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const csvPath = path.join(__dirname, "..", "..", "data", "augmented-companies.csv");
const jsonPath = path.join(__dirname, "..", "..", "data", "augmented-companies.json");

function parseCsv(text) {
  // Python's csv.writer defaults to CRLF line endings (RFC4180-correct), but a plain
  // split("\n") leaves a trailing "\r" stuck on every line's last field -- caught this
  // once it was already live (corrupted the last column's key: "last_enriched\r").
  // Normalize both conventions before splitting.
  const [headerLine, ...lines] = text.replace(/\r\n/g, "\n").trim().split("\n");
  const headers = splitCsvLine(headerLine);
  return lines.filter(Boolean).map((line) => {
    const values = splitCsvLine(line);
    return Object.fromEntries(headers.map((h, i) => [h, values[i] ?? ""]));
  });
}

// Minimal RFC4180-ish CSV splitter (handles quoted fields with commas).
function splitCsvLine(line) {
  const out = [];
  let cur = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (inQuotes) {
      if (c === '"' && line[i + 1] === '"') { cur += '"'; i++; }
      else if (c === '"') { inQuotes = false; }
      else { cur += c; }
    } else {
      if (c === '"') inQuotes = true;
      else if (c === ",") { out.push(cur); cur = ""; }
      else cur += c;
    }
  }
  out.push(cur);
  return out;
}

const rows = parseCsv(readFileSync(csvPath, "utf-8"));
writeFileSync(jsonPath, JSON.stringify(rows, null, 2));
console.log(`Converted ${rows.length} rows -> ${jsonPath}`);

execSync(
  `npx wrangler kv key put --binding=COMPANY_DATA "data" --path="${jsonPath}" --remote`,
  { stdio: "inherit", cwd: path.join(__dirname, "..") }
);
console.log("Pushed to Cloudflare KV.");
