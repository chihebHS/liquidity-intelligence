"""External data sources and their incremental ingestion.

| Source | Data | Key | Free quota |
|---|---|---|---|
| ECB Data Portal | EUR reference FX rates | none | generous |
| FRED (St. Louis Fed) | rates, inflation, credit spreads, oil, VIX | free key | ~120/min |
| Alpha Vantage | copper and aluminium prices | free key | 25 calls/day |
| ECB, Federal Reserve | press releases and speeches (RSS) | none | generous |

Each source fetches from its watermark (last date in the warehouse) minus a look-back
window, so late revisions are picked up, and upserts on the contract's primary key:
running it twice changes nothing.
"""

from __future__ import annotations

import csv
import hashlib
import io
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, ClassVar

import polars as pl
from defusedxml import ElementTree

from liquidity.common.config import Settings
from liquidity.common.observability import traced
from liquidity.common.sql import connect
from liquidity.common.storage import blob_service
from liquidity.ingestion import audit
from liquidity.ingestion.contracts import load_contract
from liquidity.ingestion.http import HttpClient, RateLimitedError
from liquidity.ingestion.lake import BRONZE, LANDING, QUARANTINE, Lake
from liquidity.ingestion.validate import validate
from liquidity.ingestion.warehouse import qualified, upsert

PIPELINE = "market"
RAW_SCHEMA = "raw"
HISTORY_START = date(2023, 1, 1)

FRED_SERIES = (
    "ECBDFR",  # ECB deposit facility rate
    "IR3TIB01EZM156N",  # euro area 3-month interbank rate (RCF cost proxy)
    "IRLTLT01FRM156N",  # France 10-year government bond yield
    "CP0000EZ19M086NEST",  # euro area HICP
    "BAMLHE00EHYIEY",  # ICE BofA euro high yield effective yield (credit conditions)
    "DGS10",  # US 10-year Treasury yield
    "DCOILBRENTEU",  # Brent crude oil
    "VIXCLS",  # CBOE volatility index
)
ECB_CURRENCIES = ("USD", "GBP", "CHF")
# The free tier allows 25 calls a day; each run makes 2. Keep a margin for manual use.
ALPHA_VANTAGE_DAILY_BUDGET = 8


@dataclass
class Payload:
    dataset: str
    extension: str
    body: bytes


@dataclass
class FetchResult:
    payloads: list[Payload] = field(default_factory=list)
    frames: dict[str, pl.DataFrame] = field(default_factory=dict)
    skipped: dict[str, int] = field(default_factory=dict)


class Source(ABC):
    name: str
    tables: tuple[str, ...]
    watermark_table: str
    watermark_column: str
    lookback_days: int = 30

    @abstractmethod
    def fetch(self, http: HttpClient, since: date, today: date) -> FetchResult: ...

    def enabled(self, settings: Settings) -> bool:
        return True


def _strings(rows: list[dict[str, Any]], columns: list[str]) -> pl.DataFrame:
    return pl.DataFrame(
        {c: [None if r.get(c) is None else str(r[c]) for r in rows] for c in columns},
        schema={c: pl.String for c in columns},
    )


class EcbFx(Source):
    name = "ecb"
    tables = ("ecb_fx_rates",)
    watermark_table = "market_ecb_fx_rates"
    watermark_column = "rate_date"
    URL = "https://data-api.ecb.europa.eu/service/data/EXR/D.{ccy}.EUR.SP00.A"

    def fetch(self, http: HttpClient, since: date, today: date) -> FetchResult:
        url = self.URL.format(ccy="+".join(ECB_CURRENCIES))
        resp = http.get(url, {"startPeriod": since.isoformat(), "format": "csvdata"})
        rows = [
            {
                "rate_date": r["TIME_PERIOD"],
                "currency": r["CURRENCY"],
                "rate_per_eur": r["OBS_VALUE"],
            }
            for r in csv.DictReader(io.StringIO(resp.text))
        ]
        return FetchResult(
            payloads=[Payload("exr_daily", "csv", resp.content)],
            frames={"ecb_fx_rates": _strings(rows, ["rate_date", "currency", "rate_per_eur"])},
        )


class Fred(Source):
    name = "fred"
    tables = ("macro_series", "macro_observations")
    watermark_table = "market_macro_observations"
    watermark_column = "observation_date"
    lookback_days = 120  # monthly series are revised for a few months
    BASE = "https://api.stlouisfed.org/fred"

    def __init__(self, api_key: str, series: tuple[str, ...] = FRED_SERIES) -> None:
        self._key = api_key
        self.series = series

    def fetch(self, http: HttpClient, since: date, today: date) -> FetchResult:
        result = FetchResult()
        meta_rows: list[dict[str, Any]] = []
        obs_rows: list[dict[str, Any]] = []
        missing = 0
        for sid in self.series:
            common = {"series_id": sid, "api_key": self._key, "file_type": "json"}
            meta = http.get(f"{self.BASE}/series", common)
            info = meta.json()["seriess"][0]
            meta_rows.append(
                {
                    "series_id": sid,
                    "title": info["title"],
                    "units": info["units"],
                    "frequency": info["frequency"],
                    "last_updated": _fred_timestamp(info.get("last_updated")),
                }
            )
            obs = http.get(
                f"{self.BASE}/series/observations",
                {**common, "observation_start": since.isoformat()},
            )
            result.payloads.append(Payload(f"observations/{sid}", "json", obs.content))
            for o in obs.json()["observations"]:
                if o["value"] == ".":  # FRED's marker for "no value on that date"
                    missing += 1
                    continue
                obs_rows.append(
                    {"series_id": sid, "observation_date": o["date"], "value": o["value"]}
                )
        result.frames = {
            "macro_series": _strings(
                meta_rows, ["series_id", "title", "units", "frequency", "last_updated"]
            ),
            "macro_observations": _strings(obs_rows, ["series_id", "observation_date", "value"]),
        }
        result.skipped = {"macro_observations:missing_value": missing}
        return result

    def enabled(self, settings: Settings) -> bool:
        return bool(self._key)


def _fred_timestamp(value: str | None) -> str | None:
    """'2026-11-25 08:01:02-06' -> UTC ISO timestamp without zone."""
    if not value:
        return None
    parsed = datetime.strptime(value + "00", "%Y-%m-%d %H:%M:%S%z")
    return parsed.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S")


class AlphaVantageCommodities(Source):
    """Monthly copper and aluminium prices: the main cost drivers of the goods Arvel buys.
    (Alpha Vantage moved news to its paid tier; commodities remain free.)"""

    name = "alpha_vantage"
    tables = ("commodity_prices",)
    watermark_table = "market_commodity_prices"
    watermark_column = "price_date"
    URL = "https://www.alphavantage.co/query"
    COMMODITIES = ("COPPER", "ALUMINUM")
    MIN_INTERVAL_S = 1.5

    def __init__(self, api_key: str) -> None:
        self._key = api_key

    def fetch(self, http: HttpClient, since: date, today: date) -> FetchResult:
        result = FetchResult()
        rows: list[dict[str, Any]] = []
        missing = 0
        for i, commodity in enumerate(self.COMMODITIES):
            if i:
                time.sleep(self.MIN_INTERVAL_S)  # free tier: at most one request per second
            resp = http.get(
                self.URL, {"function": commodity, "interval": "monthly", "apikey": self._key}
            )
            body = resp.json()
            if "data" not in body:
                # Alpha Vantage reports quota and key problems with HTTP 200 and a message.
                message = str(body.get("Information") or body.get("Note") or body)[:300]
                raise RateLimitedError(f"Alpha Vantage refused the call: {message}")
            result.payloads.append(Payload(commodity.lower(), "json", resp.content))
            for point in body["data"]:
                if date.fromisoformat(point["date"]) < since:
                    continue
                if point["value"] in (".", "", None):
                    missing += 1
                    continue
                rows.append(
                    {
                        "commodity": commodity,
                        "price_date": point["date"],
                        "value": point["value"],
                        "unit": body.get("unit", ""),
                    }
                )
        result.frames = {
            "commodity_prices": _strings(rows, ["commodity", "price_date", "value", "unit"])
        }
        result.skipped = {"commodity_prices:missing_value": missing}
        return result

    def enabled(self, settings: Settings) -> bool:
        return bool(self._key)


class CentralBankNews(Source):
    """ECB and Federal Reserve press releases and speeches. The feeds only carry the
    latest items, so daily runs accumulate the history."""

    name = "central_bank_news"
    tables = ("news_articles",)
    watermark_table = "market_news_articles"
    watermark_column = "published_at"
    FEEDS: ClassVar[dict[str, str]] = {
        "ecb_press": "https://www.ecb.europa.eu/rss/press.html",
        "fed_press": "https://www.federalreserve.gov/feeds/press_all.xml",
    }

    def fetch(self, http: HttpClient, since: date, today: date) -> FetchResult:
        result = FetchResult()
        rows: list[dict[str, Any]] = []
        for feed, url in self.FEEDS.items():
            resp = http.get(url)
            result.payloads.append(Payload(feed, "xml", resp.content))
            for item in ElementTree.fromstring(resp.content).iter("item"):
                link = (item.findtext("link") or "").strip().replace("europa.eu//", "europa.eu/")
                published = item.findtext("pubDate")
                rows.append(
                    {
                        "article_id": hashlib.sha256(link.encode()).hexdigest()[:32],
                        "feed": feed,
                        "published_at": _rfc822(published) if published else None,
                        "title": (item.findtext("title") or "").strip() or None,
                        "url": link or None,
                        "summary": (item.findtext("description") or "").strip() or None,
                    }
                )
        columns = ["article_id", "feed", "published_at", "title", "url", "summary"]
        result.frames = {"news_articles": _strings(rows, columns)}
        return result


def _rfc822(value: str) -> str | None:
    try:
        return parsedate_to_datetime(value).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S")
    except (TypeError, ValueError):
        return None  # quarantined by the contract (published_at:required)


def sources(settings: Settings) -> list[Source]:
    market = settings.market
    fred_key = market.fred_api_key.get_secret_value() if market.fred_api_key else ""
    av_key = market.alpha_vantage_api_key.get_secret_value() if market.alpha_vantage_api_key else ""
    return [EcbFx(), Fred(fred_key), AlphaVantageCommodities(av_key), CentralBankNews()]


def _watermark(cur: Any, source: Source) -> date | None:
    exists = cur.execute(
        "SELECT 1 FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?",
        RAW_SCHEMA,
        source.watermark_table,
    ).fetchone()
    if exists is None:
        return None
    target = qualified(RAW_SCHEMA, source.watermark_table)
    column = source.watermark_column
    if not column.isidentifier():
        raise ValueError(column)
    value = cur.execute(f"SELECT CAST(MAX([{column}]) AS DATE) FROM {target}").fetchone()[0]
    if value is None:
        return None
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def _calls_today(cur: Any, source: str) -> int:
    row = cur.execute(
        "SELECT COUNT(*) FROM audit.ingestion_runs WHERE pipeline = ? AND source = ?"
        " AND status IN ('succeeded', 'failed')"
        " AND CAST(started_at AS DATE) = CAST(SYSUTCDATETIME() AS DATE)",
        PIPELINE,
        source,
    ).fetchone()
    return int(row[0])


@traced(
    "ingest.market",
    lambda run: {
        "liquidity.source": run.source,
        "liquidity.status": run.status,
        "liquidity.rows_in": run.rows_in,
    },
)
def ingest_source(
    settings: Settings,
    source: Source,
    *,
    http: HttpClient | None = None,
    today: date | None = None,
    max_quarantine_rate: float = 0.05,
) -> audit.Run:
    today = today or datetime.now(UTC).date()
    contract = load_contract(PIPELINE)
    run = audit.Run(PIPELINE, source=source.name)
    own_http = http is None
    client = http or HttpClient()
    try:
        with connect(settings) as conn:
            cur = conn.cursor()
            audit.ensure_audit_tables(cur)
            conn.commit()
            if not source.enabled(settings):
                run.status, run.message = "skipped", "no API key configured"
            elif (
                isinstance(source, AlphaVantageCommodities)
                and _calls_today(cur, source.name) >= ALPHA_VANTAGE_DAILY_BUDGET
            ):
                run.status, run.message = "skipped", "daily Alpha Vantage budget reached"
            if run.status == "skipped":
                audit.start(cur, run)
                audit.finish(cur, run)
                conn.commit()
                return run

            audit.start(cur, run)
            conn.commit()
            try:
                watermark = _watermark(cur, source)
                since = (
                    max(HISTORY_START, watermark - timedelta(days=source.lookback_days))
                    if watermark
                    else HISTORY_START
                )
                fetched = source.fetch(client, since, today)
                lake = Lake(blob_service(settings))
                stamp = f"{today.isoformat()}/{run.run_id}"
                for p in fetched.payloads:
                    lake.put_bytes(
                        LANDING,
                        f"market/{source.name}/{p.dataset}/{stamp}.{p.extension}",
                        p.body,
                        "application/json" if p.extension == "json" else "text/csv",
                    )
                refs: dict[str, pl.Series] = {}
                for name in [t for t in contract.load_order() if t in source.tables]:
                    table = contract.tables[name]
                    res = validate(fetched.frames[name], table, as_of=today, refs=refs)
                    for column in table.column_names:
                        refs[f"{name}.{column}"] = res.valid[column]
                    rate = res.rows_quarantined / res.rows_in if res.rows_in else 0.0
                    if rate > max_quarantine_rate:
                        raise ValueError(f"{name}: {rate:.1%} rows quarantined: {res.rule_counts}")
                    part = f"market/{name}/ingest_date={today.isoformat()}/{run.run_id}"
                    lake.put_parquet(BRONZE, f"{part}.parquet", res.valid)
                    if res.rows_quarantined:
                        lake.put_parquet(QUARANTINE, f"{part}.parquet", res.quarantine)
                    loaded = upsert(
                        conn,
                        RAW_SCHEMA,
                        f"market_{name}",
                        table,
                        res.valid,
                        extract_id=f"{source.name}:{since.isoformat()}",
                        run_id=run.run_id,
                    )
                    counts = dict(res.rule_counts)
                    counts.update(
                        {
                            k.split(":", 1)[1]: v
                            for k, v in fetched.skipped.items()
                            if k.startswith(f"{name}:") and v
                        }
                    )
                    run.tables.append(
                        audit.TableStats(
                            dataset=f"market.{name}",
                            rows_in=res.rows_in,
                            rows_valid=res.rows_valid,
                            rows_quarantined=res.rows_quarantined,
                            rows_loaded=loaded,
                            rule_counts=counts,
                        )
                    )
                run.status = "succeeded"
                run.message = f"since {since.isoformat()}"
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
    finally:
        if own_http:
            client.close()
    return run
