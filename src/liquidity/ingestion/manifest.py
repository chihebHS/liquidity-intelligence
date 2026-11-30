"""Extract-level checks, before any row is read: the manifest must match the files."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from liquidity.ingestion.contracts import Contract, ContractViolation


@dataclass(frozen=True)
class Manifest:
    path: Path
    extract_id: str
    as_of: date
    schema_version: str
    tables: dict[str, dict[str, Any]]
    raw: dict[str, Any]

    @property
    def directory(self) -> Path:
        return self.path.parent

    @property
    def fingerprint(self) -> str:
        """Identity of the content: same files -> same fingerprint, whatever the run."""
        digest = hashlib.sha256()
        for name in sorted(self.tables):
            digest.update(f"{name}:{self.tables[name]['sha256']}".encode())
        return digest.hexdigest()


def read_manifest(extract_dir: Path) -> Manifest:
    path = extract_dir / "manifest.json"
    if not path.exists():
        raise ContractViolation(f"no manifest.json in {extract_dir}")
    data = json.loads(path.read_text(encoding="utf-8"))
    try:
        return Manifest(
            path=path,
            extract_id=str(data["extract_id"]),
            as_of=date.fromisoformat(data["as_of"]),
            schema_version=str(data["schema_version"]),
            tables=dict(data["tables"]),
            raw=data,
        )
    except (KeyError, ValueError) as exc:
        raise ContractViolation(f"malformed manifest: {exc}") from exc


def verify_manifest(manifest: Manifest, contract: Contract) -> None:
    """Reject the whole extract on any transport or schema problem."""
    major = manifest.schema_version.split(".")[0]
    if major != contract.schema_version:
        raise ContractViolation(
            f"schema version {manifest.schema_version} incompatible with contract "
            f"{contract.contract} (expects {contract.schema_version}.x)"
        )
    missing = sorted(set(contract.tables) - set(manifest.tables))
    if missing:
        raise ContractViolation(f"tables missing from extract: {missing}")
    for name in contract.tables:
        meta = manifest.tables[name]
        file = manifest.directory / meta["file"]
        if not file.exists():
            raise ContractViolation(f"{name}: file {meta['file']} not found")
        actual = hashlib.sha256(file.read_bytes()).hexdigest()
        if actual != meta["sha256"]:
            raise ContractViolation(f"{name}: checksum mismatch (file altered or truncated)")
        with file.open("rb") as fh:
            rows = sum(1 for _ in fh) - 1
        if rows != meta["rows"]:
            raise ContractViolation(f"{name}: {rows} rows, manifest says {meta['rows']}")
