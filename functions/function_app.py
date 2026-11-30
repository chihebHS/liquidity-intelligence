"""Azure Functions entry points (Python v2 programming model).

The functions are thin triggers around the same pipeline code the CLI runs locally:

- ``market_daily``: weekdays at 06:30 UTC, incremental ingestion of every market source.
- ``erp_extract_arrived``: fires when an ERP export drops its ``manifest.json`` (written
  last, after the CSV files) into the ``erp-drop`` container; the extract is copied to a
  temporary folder and ingested.

Deployed only by the manual Azure workflow; locally, run them with Azure Functions Core
Tools (``func start``) against Azurite, or simply use the ``liquidity ingest`` commands.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

import azure.functions as func

from liquidity.common.config import get_settings
from liquidity.common.storage import blob_service
from liquidity.ingestion.erp import ingest_extract
from liquidity.ingestion.market import ingest_source, sources

app = func.FunctionApp()
log = logging.getLogger("liquidity.functions")

ERP_DROP_CONTAINER = "erp-drop"


@app.timer_trigger(schedule="0 30 6 * * 1-5", arg_name="timer", run_on_startup=False)
def market_daily(timer: func.TimerRequest) -> None:
    settings = get_settings()
    failures = []
    for source in sources(settings):
        try:
            run = ingest_source(settings, source)
            log.info("market %s: %s %s", source.name, run.status, run.message)
        except Exception as exc:  # one failing provider must not block the others
            failures.append(source.name)
            log.exception("market %s failed: %s", source.name, exc)
    if failures:
        raise RuntimeError(f"market ingestion failed for: {failures}")  # marks the run failed


@app.blob_trigger(
    arg_name="manifest",
    path=ERP_DROP_CONTAINER + "/{extract}/manifest.json",
    connection="AzureWebJobsStorage",
)
def erp_extract_arrived(manifest: func.InputStream) -> None:
    settings = get_settings()
    prefix = (manifest.name or "").split("/", 1)[1].rsplit("/", 1)[0]  # "<extract>"
    container = blob_service(settings).get_container_client(ERP_DROP_CONTAINER)
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp)
        for blob in container.list_blobs(name_starts_with=f"{prefix}/"):
            name = Path(blob.name).name
            (target / name).write_bytes(container.download_blob(blob.name).readall())
        run = ingest_extract(settings, target)
    log.info(
        "erp %s: %s, %s rows valid, %s quarantined",
        prefix,
        run.status,
        run.rows_valid,
        run.rows_quarantined,
    )
