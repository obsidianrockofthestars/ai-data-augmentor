# Infrastructure-as-code for the "Extra Challenge" tier: serverless compute
# (Cloudflare Workers, the Lambda/Azure-Function-equivalent) + a NoSQL-shaped
# store (Workers KV) + CDN delivery (Cloudflare's edge network is the CDN —
# anything a Worker serves is already distributed globally, no separate CDN
# resource needed).
#
# This is written to `terraform validate` / `terraform plan` cleanly. It is
# intentionally NOT auto-applied by this repo (no `terraform apply` in CI) —
# applying costs nothing on Cloudflare's free tier, but a repo should never
# auto-provision cloud resources on someone else's account without an
# explicit, reviewed `terraform apply` run by a human holding the credentials.
# See README.md "Deploying for real" for the one-command apply.

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 4.0"
    }
  }
}

provider "cloudflare" {
  api_token = var.cloudflare_api_token
}

resource "cloudflare_workers_kv_namespace" "company_data" {
  account_id = var.cloudflare_account_id
  title      = var.kv_namespace_title
}

resource "cloudflare_workers_script" "augmentor" {
  account_id = var.cloudflare_account_id
  name       = var.worker_name
  content    = file("${path.module}/../cf-worker/src/index.ts")
  module     = true

  kv_namespace_binding {
    name         = "COMPANY_DATA"
    namespace_id = cloudflare_workers_kv_namespace.company_data.id
  }
}

# The free *.workers.dev subdomain is enabled per-account in the Cloudflare
# dashboard (Workers & Pages > your subdomain), not a Terraform resource —
# once enabled, every deployed Worker is reachable at
# https://<worker_name>.<your-subdomain>.workers.dev with no extra config.
#
# A custom domain is optional and commented out by default (count = 0) since
# it needs a zone you own on Cloudflare. Uncomment and fill in zone_id to use one.
resource "cloudflare_workers_domain" "augmentor" {
  count      = 0
  account_id = var.cloudflare_account_id
  hostname   = "augmentor.example.com"
  service    = cloudflare_workers_script.augmentor.name
  zone_id    = "REPLACE_WITH_ZONE_ID"
}
