"""Blob storage client: Azurite with a connection string locally, ADLS Gen2 with
``DefaultAzureCredential`` (managed identity) on Azure."""

from __future__ import annotations

from azure.core.exceptions import ResourceExistsError
from azure.storage.blob import BlobServiceClient

from liquidity.common.config import Settings


def blob_service(settings: Settings) -> BlobServiceClient:
    if settings.is_local:
        return BlobServiceClient.from_connection_string(
            settings.storage.connection_string.get_secret_value()
        )
    from azure.identity import DefaultAzureCredential

    return BlobServiceClient(settings.storage.account_url, credential=DefaultAzureCredential())


def ensure_containers(client: BlobServiceClient, names: list[str]) -> list[str]:
    created = []
    for name in names:
        try:
            client.create_container(name)
            created.append(name)
        except ResourceExistsError:
            pass
    return created
