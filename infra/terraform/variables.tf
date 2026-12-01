variable "location" {
  description = "Azure region (Azure for Students subscriptions only allow some regions)."
  type        = string
  default     = "francecentral"
}

variable "prefix" {
  description = "Short name used in resource names."
  type        = string
  default     = "liq"
  validation {
    condition     = can(regex("^[a-z][a-z0-9]{1,7}$", var.prefix))
    error_message = "prefix: 2-8 lowercase letters or digits, starting with a letter."
  }
}

variable "image" {
  description = "Python image for the API and the jobs (built by the image workflow)."
  type        = string
  default     = "ghcr.io/owner/liquidity-intelligence:latest"
}

variable "web_image" {
  description = "Next.js image for the web interface (built by the image workflow)."
  type        = string
  default     = "ghcr.io/owner/liquidity-intelligence-web:latest"
}

variable "groq_api_key" {
  description = "Groq API key (free tier). Stored in Key Vault, never in plain app settings."
  type        = string
  sensitive   = true
  default     = ""
}

variable "fred_api_key" {
  type      = string
  sensitive = true
  default   = ""
}

variable "alpha_vantage_api_key" {
  type      = string
  sensitive = true
  default   = ""
}

variable "deployer_ip_ranges" {
  description = <<-EOT
    Public IPs allowed through the lake and Key Vault firewalls so that Terraform can
    create containers and secrets (your workstation, or the CI runner: the deploy
    workflow passes its own IP). Everything else is denied.
  EOT
  type        = list(string)
  default     = []
}

variable "monthly_budget_eur" {
  description = "Budget alert threshold for the resource group (EUR per month)."
  type        = number
  default     = 10
}

variable "budget_start" {
  description = "First day of the current month, YYYY-MM-01 (Azure budgets start on a month)."
  type        = string
  validation {
    condition     = can(regex("^\\d{4}-\\d{2}-01$", var.budget_start))
    error_message = "budget_start must be the first day of a month, e.g. 2026-12-01."
  }
}

variable "alert_emails" {
  description = "Who receives budget alerts."
  type        = list(string)
  default     = []
}

variable "sql_admin_object_id" {
  description = "Entra ID object id of the SQL administrator (defaults to the deployer)."
  type        = string
  default     = ""
}

variable "sql_admin_login" {
  description = "Display name of the SQL administrator (user or group)."
  type        = string
  default     = "liquidity-sql-admins"
}

variable "tags" {
  type = map(string)
  default = {
    project     = "liquidity-intelligence"
    environment = "demo"
    cost_center = "portfolio"
  }
}
