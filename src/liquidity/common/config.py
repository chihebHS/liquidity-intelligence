"""Single source of configuration.

``LIQ_ENV=local|azure`` switches every component between the free local stack
(Azurite, SQL Server container) and Azure (ADLS Gen2, Azure SQL serverless). Application
code never branches on the environment: it asks these settings for endpoints and
credentials. See docs/adr/0001-local-first-config-switch.md.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Public, documented Azurite development key (not a secret).
# https://learn.microsoft.com/azure/storage/common/storage-use-azurite#connection-strings
AZURITE_CONNECTION_STRING = (
    "DefaultEndpointsProtocol=http;"
    "AccountName=devstoreaccount1;"
    "AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;"
    "BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;"
    "QueueEndpoint=http://127.0.0.1:10001/devstoreaccount1;"
    "TableEndpoint=http://127.0.0.1:10002/devstoreaccount1;"
)
# Throwaway password of the local SQL Server container (docker/compose.yaml).
LOCAL_SQL_PASSWORD = "Liquidity!Local1"

Environment = Literal["local", "azure"]


class StorageSettings(BaseModel):
    """Data lake (Azurite locally, ADLS Gen2 on Azure)."""

    connection_string: SecretStr = SecretStr(AZURITE_CONNECTION_STRING)
    account_name: str | None = None
    containers: list[str] = Field(
        default_factory=lambda: ["erp-drop", "landing", "bronze", "quarantine"]
    )

    @property
    def account_url(self) -> str:
        if not self.account_name:
            raise ValueError("storage.account_name is required on Azure")
        return f"https://{self.account_name}.blob.core.windows.net"


class SqlSettings(BaseModel):
    """Warehouse (SQL Server 2022 container locally, Azure SQL Database serverless on Azure).
    On Azure the connection uses Entra ID (managed identity): no password."""

    server: str = "localhost"
    port: int = 14330
    database: str = "liquidity"
    user: str = "sa"
    password: SecretStr | None = SecretStr(LOCAL_SQL_PASSWORD)
    # Empty: pick the newest "ODBC Driver NN for SQL Server" installed.
    driver: str = ""
    # Read-only login used by the analyst agent (created by ``liquidity bootstrap``).
    agent_user: str = "liq_agent_ro"
    agent_password: SecretStr = SecretStr("Agent!ReadOnly1")
    # Azure: client ids of the user-assigned managed identities (platform, read-only agent).
    managed_identity_client_id: str | None = None
    agent_managed_identity_client_id: str | None = None


class LlmSettings(BaseModel):
    """LLM provider. Any OpenAI-compatible endpoint works; the default is Groq's free tier.
    Without an API key, agent features are disabled and tests use recorded responses."""

    base_url: str = "https://api.groq.com/openai/v1"
    api_key: SecretStr | None = None
    model: str = "openai/gpt-oss-120b"
    fast_model: str = "openai/gpt-oss-20b"
    # A judge from another model family limits self-preference bias in evaluations.
    judge_model: str = "qwen/qwen3.8-27b"
    # Small classifier screening user questions for prompt injection.
    guard_model: str = "meta-llama/llama-prompt-guard-2-86m"
    temperature: float = 0.0
    # Groq free tier: 8 000 tokens per minute and 1 000 requests per day, per model.
    tokens_per_minute: int = 8000
    # live: call the API; record: call and store responses; replay: stored responses only.
    mode: Literal["live", "record", "replay"] = "live"

    @property
    def enabled(self) -> bool:
        return self.api_key is not None


class MarketDataSettings(BaseModel):
    """External market and macro sources (all free)."""

    alpha_vantage_api_key: SecretStr | None = None
    fred_api_key: SecretStr | None = None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LIQ_",
        env_nested_delimiter="__",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Environment = "local"
    data_dir: str = "data"
    storage: StorageSettings = Field(default_factory=StorageSettings)
    sql: SqlSettings = Field(default_factory=SqlSettings)
    llm: LlmSettings = Field(default_factory=LlmSettings)
    market: MarketDataSettings = Field(default_factory=MarketDataSettings)

    @property
    def is_local(self) -> bool:
        return self.env == "local"

    @model_validator(mode="after")
    def _check_azure_requirements(self) -> Settings:
        if self.env == "azure":
            missing = [
                name
                for name, value in {
                    "LIQ_STORAGE__ACCOUNT_NAME": self.storage.account_name,
                    "LIQ_SQL__SERVER": self.sql.server != "localhost" or None,
                }.items()
                if not value
            ]
            if missing:
                raise ValueError(f"env=azure requires: {', '.join(missing)}")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
