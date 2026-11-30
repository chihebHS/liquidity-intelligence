"""ERP extract ingestion: landing -> contract validation -> bronze / quarantine -> raw SQL.

Guarantees:
- **All or nothing at extract level**: a bad manifest, checksum or missing column rejects
  the extract; warehouse writes happen in one transaction.
- **Idempotent**: an extract whose content fingerprint was already loaded is skipped;
  ``force`` reloads it and replaces its partition instead of duplicating it.
- **Referential integrity**: tables are validated parents first, and a row referencing a
  quarantined parent is quarantined too, so the warehouse never holds orphans.
- **Circuit breaker**: if a table quarantines more than ``max_quarantine_rate`` of its rows,
  the run fails: that is a broken export, not a few bad rows.
- **Auditable**: every run, outcome and broken rule is recorded in the ``audit`` schema.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

from liquidity.common.config import Settings
from liquidity.common.observability import traced
from liquidity.common.sql import connect
from liquidity.common.storage import blob_service
from liquidity.ingestion import audit
from liquidity.ingestion.contracts import load_contract
from liquidity.ingestion.lake import BRONZE, LANDING, QUARANTINE, Lake
from liquidity.ingestion.manifest import read_manifest, verify_manifest
from liquidity.ingestion.validate import ValidationResult, validate
from liquidity.ingestion.warehouse import replace_partition

PIPELINE = "erp"
RAW_SCHEMA = "raw"


class QualityGateError(Exception):
    pass


def _land(lake: Lake, extract_dir: Path, extract_id: str, files: list[str]) -> None:
    for file in [*files, "manifest.json"]:
        content_type = "application/json" if file.endswith(".json") else "text/csv"
        lake.put_bytes(
            LANDING, f"erp/{extract_id}/{file}", (extract_dir / file).read_bytes(), content_type
        )


def validate_extract(extract_dir: Path) -> dict[str, ValidationResult]:
    """Validate every table of an extract against the ERP contract (no side effects)."""
    contract = load_contract(PIPELINE)
    manifest = read_manifest(extract_dir)
    verify_manifest(manifest, contract)
    refs: dict[str, pl.Series] = {}
    results: dict[str, ValidationResult] = {}
    for name in contract.load_order():
        table = contract.tables[name]
        raw = pl.read_csv(extract_dir / manifest.tables[name]["file"], infer_schema=False)
        result = validate(raw, table, as_of=manifest.as_of, refs=refs)
        for column in table.column_names:
            refs[f"{name}.{column}"] = result.valid[column]
        results[name] = result
    return results


def _run_attributes(run: audit.Run) -> dict[str, object]:
    return {
        "liquidity.run_id": run.run_id,
        "liquidity.status": run.status,
        "liquidity.rows_in": run.rows_in,
        "liquidity.rows_quarantined": run.rows_quarantined,
    }


@traced("ingest.erp", _run_attributes)
def ingest_extract(
    settings: Settings,
    extract_dir: Path,
    *,
    force: bool = False,
    max_quarantine_rate: float = 0.05,
) -> audit.Run:
    contract = load_contract(PIPELINE)
    manifest = read_manifest(extract_dir)
    run = audit.Run(PIPELINE, source=manifest.extract_id, fingerprint=manifest.fingerprint)

    with connect(settings) as conn:
        cur = conn.cursor()
        audit.ensure_audit_tables(cur)
        conn.commit()
        previous = audit.already_loaded(cur, PIPELINE, manifest.fingerprint)
        if previous and not force:
            run.status = "skipped"
            run.message = f"content already loaded by run {previous}"
            audit.start(cur, run)
            audit.finish(cur, run)
            conn.commit()
            return run
        audit.start(cur, run)
        conn.commit()

        try:
            lake = Lake(blob_service(settings))
            files = [m["file"] for m in manifest.tables.values()]
            _land(lake, extract_dir, manifest.extract_id, files)  # kept even if rejected
            results = validate_extract(extract_dir)

            for name, res in results.items():
                rate = res.rows_quarantined / res.rows_in if res.rows_in else 0.0
                if rate > max_quarantine_rate:
                    raise QualityGateError(
                        f"{name}: {rate:.1%} of rows quarantined (limit "
                        f"{max_quarantine_rate:.0%}), top rules: {res.rule_counts}"
                    )

            for name, res in results.items():
                part = f"erp/{name}/extract_id={manifest.extract_id}"
                lake.put_parquet(BRONZE, f"{part}/data.parquet", res.valid)
                rejected = f"{part}/rejected.parquet"
                if res.rows_quarantined:
                    lake.put_parquet(QUARANTINE, rejected, res.quarantine)
                elif lake.exists(QUARANTINE, rejected):
                    lake.delete(QUARANTINE, rejected)  # stale from an earlier forced run
                loaded = replace_partition(
                    conn,
                    RAW_SCHEMA,
                    f"erp_{name}",
                    contract.tables[name],
                    res.valid,
                    extract_id=manifest.extract_id,
                    run_id=run.run_id,
                )
                run.tables.append(
                    audit.TableStats(
                        dataset=f"erp.{name}",
                        rows_in=res.rows_in,
                        rows_valid=res.rows_valid,
                        rows_quarantined=res.rows_quarantined,
                        rows_loaded=loaded,
                        rule_counts=res.rule_counts,
                        dropped_columns=res.dropped_columns,
                    )
                )
            run.status = "succeeded"
            audit.finish(cur, run)
            conn.commit()
        except Exception as exc:
            conn.rollback()
            run.status = "failed"
            run.message = f"{type(exc).__name__}: {exc}"
            run.tables = []
            audit.finish(cur, run)
            conn.commit()
            raise
    return run


ERP_DROP_CONTAINER = "erp-drop"


def ingest_from_drop(
    settings: Settings, extract: str | None = None, *, force: bool = False
) -> audit.Run:
    """Ingest an extract that the ERP exported to the ``erp-drop`` container (cloud path).

    The export writes its CSV files first and ``manifest.json`` last; an extract folder is
    ready once its manifest exists. Without ``extract``, the most recent ready one is used.
    """
    import tempfile

    container = blob_service(settings).get_container_client(ERP_DROP_CONTAINER)
    ready = sorted(
        b.name.rsplit("/", 1)[0]
        for b in container.list_blobs()
        if b.name.endswith("/manifest.json")
    )
    if not ready:
        raise FileNotFoundError(f"no extract with a manifest in container {ERP_DROP_CONTAINER}")
    prefix = extract or ready[-1]
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp)
        for blob in container.list_blobs(name_starts_with=f"{prefix}/"):
            (target / Path(blob.name).name).write_bytes(
                container.download_blob(blob.name).readall()
            )
        return ingest_extract(settings, target, force=force)
