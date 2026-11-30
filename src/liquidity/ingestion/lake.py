"""Data lake layout and writes (Azurite locally, ADLS Gen2 on Azure).

landing/<source>/<dataset or extract>/...          untouched source payloads (immutable)
bronze/<source>/<table>/<partition>/data.parquet   contract-valid, typed rows
quarantine/<source>/<table>/<partition>/rejected.parquet   rows + broken rules
"""

from __future__ import annotations

import io

import polars as pl
from azure.storage.blob import BlobServiceClient, ContentSettings

LANDING, BRONZE, QUARANTINE = "landing", "bronze", "quarantine"


class Lake:
    def __init__(self, client: BlobServiceClient) -> None:
        self.client = client

    def put_bytes(
        self, container: str, path: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        blob = self.client.get_blob_client(container, path)
        blob.upload_blob(
            data, overwrite=True, content_settings=ContentSettings(content_type=content_type)
        )
        return f"{container}/{path}"

    def put_parquet(self, container: str, path: str, df: pl.DataFrame) -> str:
        buffer = io.BytesIO()
        df.write_parquet(buffer, compression="zstd", statistics=True)
        return self.put_bytes(container, path, buffer.getvalue(), "application/vnd.apache.parquet")

    def read_parquet(self, container: str, path: str) -> pl.DataFrame:
        data = self.client.get_blob_client(container, path).download_blob().readall()
        return pl.read_parquet(io.BytesIO(data))

    def exists(self, container: str, path: str) -> bool:
        return bool(self.client.get_blob_client(container, path).exists())

    def delete(self, container: str, path: str) -> None:
        self.client.get_blob_client(container, path).delete_blob()

    def list(self, container: str, prefix: str) -> list[str]:
        return [b.name for b in self.client.get_container_client(container).list_blobs(prefix)]
