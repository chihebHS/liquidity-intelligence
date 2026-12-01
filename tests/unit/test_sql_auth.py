"""On Azure, SQL connections carry an Entra ID token fetched with azure-identity (the ODBC
driver's own managed identity mode does not work on Container Apps)."""

from __future__ import annotations

import struct
import sys
import types
from typing import Any, ClassVar

import pytest

from liquidity.common import sql
from liquidity.common.config import Settings


class FakeCredential:
    calls: ClassVar[list[str | None]] = []

    def __init__(self, client_id: str | None = None) -> None:
        FakeCredential.calls.append(client_id)

    def get_token(self, scope: str) -> Any:
        assert scope == sql.SQL_SCOPE
        return types.SimpleNamespace(token="tok")


@pytest.fixture
def fake_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    module = types.ModuleType("azure.identity")
    module.ManagedIdentityCredential = FakeCredential  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "azure.identity", module)
    FakeCredential.calls = []


def test_token_is_packed_for_the_odbc_driver(fake_identity: None) -> None:
    attrs = sql.access_token_attrs("client-1")
    raw = "tok".encode("utf-16-le")
    assert attrs == {sql.SQL_COPT_SS_ACCESS_TOKEN: struct.pack(f"<I{len(raw)}s", len(raw), raw)}
    assert FakeCredential.calls == ["client-1"]


def test_azure_connection_string_has_no_driver_side_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LIQ_ENV", "azure")
    monkeypatch.setenv("LIQ_SQL__SERVER", "sql-x.database.windows.net")
    monkeypatch.setenv("LIQ_SQL__DRIVER", "ODBC Driver 18 for SQL Server")
    monkeypatch.setenv("LIQ_STORAGE__ACCOUNT_NAME", "stliqlake")
    text = sql.connection_string(Settings())
    assert "Encrypt=yes" in text
    assert "ActiveDirectoryMsi" not in text and "PWD=" not in text
