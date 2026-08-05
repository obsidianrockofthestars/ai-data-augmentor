variable "cloudflare_api_token" {
  description = "Cloudflare API token, scoped to Workers Scripts:Edit + Workers KV Storage:Edit only. Never a Global API Key. Set via TF_VAR_cloudflare_api_token or CLOUDFLARE_API_TOKEN."
  type        = string
  sensitive   = true
}

variable "cloudflare_account_id" {
  description = "Cloudflare account ID that owns the Worker + KV namespace."
  type        = string
}

variable "worker_name" {
  description = "Name of the deployed Worker."
  type        = string
  default     = "ai-data-augmentor"
}

variable "kv_namespace_title" {
  description = "Title of the KV namespace used as the augmented-data store (the 'NoSQL' tier of this assignment)."
  type        = string
  default     = "ai-data-augmentor-companies"
}
