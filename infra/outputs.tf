output "worker_name" {
  value = cloudflare_workers_script.augmentor.name
}

output "kv_namespace_id" {
  value = cloudflare_workers_kv_namespace.company_data.id
}

output "worker_url_hint" {
  value       = "https://${cloudflare_workers_script.augmentor.name}.<your-subdomain>.workers.dev"
  description = "Exact URL depends on your account's workers.dev subdomain, shown after `wrangler deploy` or `terraform apply`."
}
