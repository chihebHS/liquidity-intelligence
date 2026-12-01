data "azurerm_client_config" "current" {}

resource "random_string" "suffix" {
  length  = 5
  upper   = false
  special = false
}

locals {
  name            = "${var.prefix}-${random_string.suffix.result}"
  compact         = "${var.prefix}${random_string.suffix.result}" # for names without dashes
  sql_admin_id    = var.sql_admin_object_id != "" ? var.sql_admin_object_id : data.azurerm_client_config.current.object_id
  lake_containers = ["erp-drop", "landing", "bronze", "quarantine"]
}

resource "azurerm_resource_group" "main" {
  name     = "rg-${local.name}"
  location = var.location
  tags     = var.tags
}

# ------------------------------------------------------------------ identities
# Two identities, as locally: the platform writes, the agent reads curated data only.
resource "azurerm_user_assigned_identity" "platform" {
  name                = "id-${local.name}-platform"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = var.tags
}

resource "azurerm_user_assigned_identity" "agent" {
  name                = "id-${local.name}-agent"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = var.tags
}

# ----------------------------------------------------------------- monitoring
resource "azurerm_log_analytics_workspace" "main" {
  name                = "log-${local.name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = 0.5 # hard cap on ingestion cost
  tags                = var.tags
}

resource "azurerm_application_insights" "main" {
  name                = "appi-${local.name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  workspace_id        = azurerm_log_analytics_workspace.main.id
  application_type    = "other"
  sampling_percentage = 100
  tags                = var.tags
}

# -------------------------------------------------------------------- network
# The Container Apps environment runs in this subnet. Service endpoints (free, unlike
# private endpoints) let it reach the lake, Key Vault and SQL while those services deny
# every other network by default.
resource "azurerm_virtual_network" "main" {
  name                = "vnet-${local.name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  address_space       = ["10.40.0.0/16"]
  tags                = var.tags
}

resource "azurerm_subnet" "apps" {
  name                 = "snet-apps"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.40.0.0/23"]
  service_endpoints    = ["Microsoft.Storage", "Microsoft.KeyVault", "Microsoft.Sql"]

  # Container Apps environments (workload profiles) require a subnet delegated to them.
  delegation {
    name = "container-apps"
    service_delegation {
      name    = "Microsoft.App/environments"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

# ----------------------------------------------------------------------- lake
resource "azurerm_storage_account" "lake" {
  name                            = "st${local.compact}lake"
  location                        = azurerm_resource_group.main.location
  resource_group_name             = azurerm_resource_group.main.name
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  account_kind                    = "StorageV2"
  is_hns_enabled                  = true # ADLS Gen2
  shared_access_key_enabled       = false
  allow_nested_items_to_be_public = false
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  tags                            = var.tags

  network_rules {
    default_action             = "Deny"
    bypass                     = ["AzureServices", "Logging", "Metrics"]
    virtual_network_subnet_ids = [azurerm_subnet.apps.id]
    ip_rules                   = var.deployer_ip_ranges # Terraform creates the containers
  }

  blob_properties {
    delete_retention_policy {
      days = 7
    }
    container_delete_retention_policy {
      days = 7
    }
  }
}

resource "azurerm_storage_container" "lake" {
  for_each              = toset(local.lake_containers)
  name                  = each.value
  storage_account_id    = azurerm_storage_account.lake.id
  container_access_type = "private"
  depends_on            = [azurerm_role_assignment.deployer_blob]
}

resource "azurerm_role_assignment" "deployer_blob" {
  scope                = azurerm_storage_account.lake.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "azurerm_role_assignment" "platform_blob" {
  scope                = azurerm_storage_account.lake.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.platform.principal_id
}

# ------------------------------------------------------------------ key vault
resource "azurerm_key_vault" "main" {
  name                       = "kv-${local.compact}"
  location                   = azurerm_resource_group.main.location
  resource_group_name        = azurerm_resource_group.main.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  purge_protection_enabled   = false # demo environment, destroyed after use
  soft_delete_retention_days = 7
  tags                       = var.tags

  network_acls {
    default_action             = "Deny"
    bypass                     = "AzureServices"
    virtual_network_subnet_ids = [azurerm_subnet.apps.id]
    ip_rules                   = var.deployer_ip_ranges # Terraform writes the secrets
  }
}

resource "azurerm_role_assignment" "deployer_secrets" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "azurerm_role_assignment" "platform_secrets" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.platform.principal_id
}

locals {
  secrets = {
    "groq-api-key"          = var.groq_api_key
    "fred-api-key"          = var.fred_api_key
    "alpha-vantage-api-key" = var.alpha_vantage_api_key
  }
}

resource "azurerm_key_vault_secret" "api" {
  # Iterate over the names of the keys that are set; only "is it set" is made non-sensitive.
  for_each     = toset([for k, v in local.secrets : k if nonsensitive(v != "")])
  name         = each.key
  value        = local.secrets[each.key]
  key_vault_id = azurerm_key_vault.main.id
  content_type = "api-key"
  depends_on   = [azurerm_role_assignment.deployer_secrets]
}

# ------------------------------------------------------------------ warehouse
resource "azurerm_mssql_server" "main" {
  name                          = "sql-${local.name}"
  location                      = azurerm_resource_group.main.location
  resource_group_name           = azurerm_resource_group.main.name
  version                       = "12.0"
  minimum_tls_version           = "1.2"
  public_network_access_enabled = true # reachable only from the apps subnet (rule below)
  tags                          = var.tags

  azuread_administrator {
    login_username              = var.sql_admin_login
    object_id                   = local.sql_admin_id
    azuread_authentication_only = true # no SQL passwords on Azure
  }
}

# Only the Container Apps subnet, not "all Azure services" (0.0.0.0), which would admit
# any tenant's resources.
resource "azurerm_mssql_virtual_network_rule" "apps" {
  name      = "allow-apps-subnet"
  server_id = azurerm_mssql_server.main.id
  subnet_id = azurerm_subnet.apps.id
}

resource "azurerm_mssql_database" "warehouse" {
  name                        = "liquidity"
  server_id                   = azurerm_mssql_server.main.id
  sku_name                    = "GP_S_Gen5_2" # serverless
  min_capacity                = 0.5
  auto_pause_delay_in_minutes = 60
  max_size_gb                 = 32
  storage_account_type        = "Local"
  zone_redundant              = false
  tags                        = var.tags
}

# ------------------------------------------------------------- compute: apps
resource "azurerm_container_app_environment" "main" {
  name                       = "cae-${local.name}"
  location                   = azurerm_resource_group.main.location
  resource_group_name        = azurerm_resource_group.main.name
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id
  infrastructure_subnet_id   = azurerm_subnet.apps.id
  tags                       = var.tags

  # Serverless consumption profile only: billed per use, scales to zero.
  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
}

locals {
  common_env = {
    LIQ_ENV                                   = "azure"
    LIQ_LOG_FORMAT                            = "json"
    LIQ_SQL__SERVER                           = azurerm_mssql_server.main.fully_qualified_domain_name
    LIQ_SQL__PORT                             = "1433"
    LIQ_SQL__DATABASE                         = azurerm_mssql_database.warehouse.name
    LIQ_SQL__MANAGED_IDENTITY_CLIENT_ID       = azurerm_user_assigned_identity.platform.client_id
    LIQ_SQL__AGENT_MANAGED_IDENTITY_CLIENT_ID = azurerm_user_assigned_identity.agent.client_id
    LIQ_STORAGE__ACCOUNT_NAME                 = azurerm_storage_account.lake.name
    AZURE_CLIENT_ID                           = azurerm_user_assigned_identity.platform.client_id
  }
  secret_env = {
    LIQ_LLM__API_KEY                  = "groq-api-key"
    LIQ_MARKET__FRED_API_KEY          = "fred-api-key"
    LIQ_MARKET__ALPHA_VANTAGE_API_KEY = "alpha-vantage-api-key"
  }
  available_secrets = { for env, name in local.secret_env : env => name if nonsensitive(lookup(local.secrets, name, "") != "") }
}

# The interface: the Next.js server (public ingress) and the Python API as a sidecar in the
# same replica, reachable only on localhost. Scales to zero when nobody uses it.
resource "azurerm_container_app" "ui" {
  name                         = "ca-${local.name}-ui"
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"
  tags                         = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.platform.id, azurerm_user_assigned_identity.agent.id]
  }

  dynamic "secret" {
    for_each = local.available_secrets
    content {
      name                = secret.value
      key_vault_secret_id = azurerm_key_vault_secret.api[secret.value].versionless_id
      identity            = azurerm_user_assigned_identity.platform.id
    }
  }

  secret {
    name  = "appinsights-connection"
    value = azurerm_application_insights.main.connection_string
  }

  ingress {
    external_enabled = true
    target_port      = 3000
    transport        = "auto"
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 0
    max_replicas = 1
    container {
      name   = "web"
      image  = var.web_image
      cpu    = 0.25
      memory = "0.5Gi"
      env {
        name  = "LIQUIDITY_API_URL"
        value = "http://localhost:8030"
      }
      liveness_probe {
        transport = "HTTP"
        port      = 3000
        path      = "/healthz"
      }
    }
    container {
      name    = "api"
      image   = var.image
      cpu     = 0.5
      memory  = "1Gi"
      command = ["liquidity", "api", "--host", "127.0.0.1", "--port", "8030"]
      dynamic "env" {
        for_each = local.common_env
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = local.available_secrets
        content {
          name        = env.key
          secret_name = env.value
        }
      }
      env {
        name        = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        secret_name = "appinsights-connection"
      }
    }
  }
  depends_on = [azurerm_role_assignment.platform_secrets]
}

# ------------------------------------------------------------- compute: jobs
locals {
  jobs = {
    # weekdays 06:30 UTC: ECB, FRED, Alpha Vantage, central bank news
    "market-daily" = {
      cron    = "30 6 * * 1-5"
      command = "liquidity bootstrap && liquidity ingest market"
    }
    # Mondays 05:00 UTC: models, forecast, backtest, treasury note, evaluation gate
    "weekly-pipeline" = {
      cron    = "0 5 * * 1"
      command = "liquidity bootstrap && liquidity transform build && liquidity forecast && liquidity backtest && liquidity brief"
    }
  }
}

resource "azurerm_container_app_job" "scheduled" {
  for_each                     = local.jobs
  name                         = "caj-${local.name}-${each.key}"
  location                     = azurerm_resource_group.main.location
  resource_group_name          = azurerm_resource_group.main.name
  container_app_environment_id = azurerm_container_app_environment.main.id
  replica_timeout_in_seconds   = 3600
  replica_retry_limit          = 1
  tags                         = var.tags

  schedule_trigger_config {
    cron_expression = each.value.cron
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.platform.id, azurerm_user_assigned_identity.agent.id]
  }

  dynamic "secret" {
    for_each = local.available_secrets
    content {
      name                = secret.value
      key_vault_secret_id = azurerm_key_vault_secret.api[secret.value].versionless_id
      identity            = azurerm_user_assigned_identity.platform.id
    }
  }

  secret {
    name  = "appinsights-connection"
    value = azurerm_application_insights.main.connection_string
  }

  template {
    container {
      name    = each.key
      image   = var.image
      cpu     = 1
      memory  = "2Gi"
      command = ["/bin/sh", "-c", each.value.command]
      dynamic "env" {
        for_each = local.common_env
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = local.available_secrets
        content {
          name        = env.key
          secret_name = env.value
        }
      }
      env {
        name        = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        secret_name = "appinsights-connection"
      }
    }
  }
  depends_on = [azurerm_role_assignment.platform_secrets]
}

# ERP extracts are ingested on demand: `az containerapp job start -n <name> -g <rg>` once
# the export has landed in the erp-drop container.
resource "azurerm_container_app_job" "erp_ingest" {
  name                         = "caj-${local.name}-erp-ingest"
  location                     = azurerm_resource_group.main.location
  resource_group_name          = azurerm_resource_group.main.name
  container_app_environment_id = azurerm_container_app_environment.main.id
  replica_timeout_in_seconds   = 1800
  replica_retry_limit          = 0
  tags                         = var.tags

  manual_trigger_config {
    parallelism              = 1
    replica_completion_count = 1
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.platform.id]
  }

  template {
    container {
      name    = "erp-ingest"
      image   = var.image
      cpu     = 1
      memory  = "2Gi"
      command = ["/bin/sh", "-c", "liquidity bootstrap && liquidity ingest erp-drop"]
      dynamic "env" {
        for_each = local.common_env
        content {
          name  = env.key
          value = env.value
        }
      }
    }
  }
}

# --------------------------------------------------------------------- budget
resource "azurerm_consumption_budget_resource_group" "main" {
  name              = "budget-${local.name}"
  resource_group_id = azurerm_resource_group.main.id
  amount            = var.monthly_budget_eur
  time_grain        = "Monthly"

  time_period {
    start_date = "${var.budget_start}T00:00:00Z"
  }

  dynamic "notification" {
    for_each = length(var.alert_emails) > 0 ? [50, 90, 100] : []
    content {
      enabled        = true
      threshold      = notification.value
      operator       = "GreaterThanOrEqualTo"
      threshold_type = notification.value == 100 ? "Forecasted" : "Actual"
      contact_emails = var.alert_emails
    }
  }
}
