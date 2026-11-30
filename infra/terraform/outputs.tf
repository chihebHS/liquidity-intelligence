output "resource_group" {
  value = azurerm_resource_group.main.name
}

output "ui_url" {
  description = "Public URL of the interface (scales to zero: the first visit wakes it up)."
  value       = "https://${azurerm_container_app.ui.ingress[0].fqdn}"
}

output "sql_server" {
  value = azurerm_mssql_server.main.fully_qualified_domain_name
}

output "storage_account" {
  value = azurerm_storage_account.lake.name
}

output "platform_identity" {
  description = "Name of the platform identity, for the SQL grants script."
  value       = azurerm_user_assigned_identity.platform.name
}

output "agent_identity" {
  description = "Name of the read-only agent identity, for the SQL grants script."
  value       = azurerm_user_assigned_identity.agent.name
}

output "erp_ingest_job" {
  value = azurerm_container_app_job.erp_ingest.name
}
