-- Run once after `terraform apply`, connected to the `liquidity` database as the Entra ID
-- SQL administrator (Azure Data Studio, sqlcmd -G, or the portal query editor).
-- Replace the identity names with the `platform_identity` and `agent_identity` outputs.

CREATE USER [id-liq-xxxxx-platform] FROM EXTERNAL PROVIDER;
ALTER ROLE db_owner ADD MEMBER [id-liq-xxxxx-platform];   -- ingestion, dbt, forecast

CREATE USER [id-liq-xxxxx-agent] FROM EXTERNAL PROVIDER;  -- the analyst agent: read-only
IF SCHEMA_ID('marts') IS NULL EXEC('CREATE SCHEMA marts');
IF SCHEMA_ID('forecast') IS NULL EXEC('CREATE SCHEMA forecast');
GRANT SELECT ON SCHEMA::marts TO [id-liq-xxxxx-agent];
GRANT SELECT ON SCHEMA::forecast TO [id-liq-xxxxx-agent];
DENY INSERT, UPDATE, DELETE, ALTER, EXECUTE ON SCHEMA::marts TO [id-liq-xxxxx-agent];
DENY INSERT, UPDATE, DELETE, ALTER, EXECUTE ON SCHEMA::forecast TO [id-liq-xxxxx-agent];
