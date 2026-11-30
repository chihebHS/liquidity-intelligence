"""Market sources against recorded API responses (no network): parsing, contract
compliance, provider error handling, retries and credential redaction."""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from liquidity.ingestion.contracts import load_contract
from liquidity.ingestion.http import ApiError, HttpClient, RateLimitedError
from liquidity.ingestion.market import (
    AlphaVantageCommodities,
    CentralBankNews,
    EcbFx,
    Fred,
    Source,
)
from liquidity.ingestion.validate import validate

TODAY = date(2026, 11, 30)
SINCE = date(2026, 1, 1)

ECB_CSV = (
    "KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE\n"
    "EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-11-27,1.0934\n"
    "EXR.D.GBP.EUR.SP00.A,D,GBP,EUR,SP00,A,2026-11-27,0.8601\n"
)
FRED_SERIES = {
    "seriess": [
        {
            "id": "ECBDFR",
            "title": "ECB Deposit Facility Rate",
            "units": "Percent",
            "frequency": "Daily",
            "last_updated": "2026-11-25 08:01:02-06",
        }
    ]
}
FRED_OBS = {
    "observations": [
        {"date": "2026-11-24", "value": "2.25"},
        {"date": "2026-11-25", "value": "."},
        {"date": "2026-11-26", "value": "2.34486363636364"},
    ]
}
AV_COPPER = {
    "name": "Global Price of Copper",
    "interval": "monthly",
    "unit": "dollar per metric ton",
    "data": [
        {"date": "2026-09-01", "value": "14473.05590909091"},
        {"date": "2026-08-01", "value": "."},
        {"date": "2025-06-01", "value": "9800.0"},
    ],
}
RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Monetary policy decisions</title>
<link>https://www.ecb.europa.eu//press/pr/date/2026/html/pr.en.html</link>
<description>The Governing Council decided...</description>
<pubDate>Thu, 29 Oct 2026 14:15:00 +0100</pubDate></item>
</channel></rss>"""


def client(handler: httpx.MockTransport) -> HttpClient:
    return HttpClient(transport=handler, attempts=3)


def route(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if "data-api.ecb.europa.eu" in url:
        return httpx.Response(200, text=ECB_CSV)
    if url.startswith("https://api.stlouisfed.org/fred/series/observations"):
        return httpx.Response(200, json=FRED_OBS)
    if url.startswith("https://api.stlouisfed.org/fred/series"):
        return httpx.Response(200, json=FRED_SERIES)
    if "alphavantage" in url:
        return httpx.Response(200, json=AV_COPPER)
    if url.endswith(".html"):
        return httpx.Response(200, content=RSS)
    if url.endswith(".xml"):
        return httpx.Response(
            200,
            content=RSS.replace(
                b"www.ecb.europa.eu//press/pr", b"www.federalreserve.gov/newsevents"
            ),
        )
    return httpx.Response(404)


def validate_all(source: Source, http: HttpClient) -> dict[str, int]:
    fetched = source.fetch(http, SINCE, TODAY)
    contract = load_contract("market")
    refs: dict = {}
    quarantined = {}
    for name in [t for t in contract.load_order() if t in source.tables]:
        res = validate(fetched.frames[name], contract.tables[name], as_of=TODAY, refs=refs)
        for col in contract.tables[name].column_names:
            refs[f"{name}.{col}"] = res.valid[col]
        quarantined[name] = res.rows_quarantined
        assert res.rows_valid > 0, name
    assert fetched.payloads, "raw payloads must be landed"
    return quarantined


@pytest.mark.parametrize(
    "source",
    [EcbFx(), Fred("k", series=("ECBDFR",)), AlphaVantageCommodities("k"), CentralBankNews()],
    ids=lambda s: s.name,
)
def test_sources_produce_contract_valid_rows(source: Source) -> None:
    with client(httpx.MockTransport(route)) as http:
        assert all(q == 0 for q in validate_all(source, http).values())


def test_fred_drops_missing_values_and_keeps_precision() -> None:
    with client(httpx.MockTransport(route)) as http:
        fetched = Fred("k", series=("ECBDFR",)).fetch(http, SINCE, TODAY)
    obs = fetched.frames["macro_observations"]
    assert obs["value"].to_list() == ["2.25", "2.34486363636364"]
    assert fetched.skipped == {"macro_observations:missing_value": 1}
    assert fetched.frames["macro_series"]["last_updated"][0] == "2026-11-25T14:01:02"


def test_commodities_filtered_from_since() -> None:
    with client(httpx.MockTransport(route)) as http:
        AlphaVantageCommodities.MIN_INTERVAL_S = 0
        fetched = AlphaVantageCommodities("k").fetch(http, SINCE, TODAY)
    assert set(fetched.frames["commodity_prices"]["price_date"].to_list()) == {"2026-09-01"}


def test_news_link_and_date_normalised() -> None:
    with client(httpx.MockTransport(route)) as http:
        frame = CentralBankNews().fetch(http, SINCE, TODAY).frames["news_articles"]
    assert frame["url"][0].startswith("https://www.ecb.europa.eu/press/")
    assert frame["published_at"][0] == "2026-10-29T13:15:00"


def test_alpha_vantage_soft_error_is_raised() -> None:
    premium = httpx.MockTransport(
        lambda r: httpx.Response(200, json={"Information": "This is a premium endpoint."})
    )
    with client(premium) as http, pytest.raises(RateLimitedError, match="premium"):
        AlphaVantageCommodities("k").fetch(http, SINCE, TODAY)


def test_retries_transient_errors_then_succeeds() -> None:
    calls = {"n": 0}

    def flaky(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503, headers={"Retry-After": "0"})
        return httpx.Response(200, text=ECB_CSV)

    with client(httpx.MockTransport(flaky)) as http:
        EcbFx().fetch(http, SINCE, TODAY)
    assert calls["n"] == 3


def test_errors_never_leak_api_keys() -> None:
    denied = httpx.MockTransport(lambda r: httpx.Response(400, text="bad"))
    with client(denied) as http, pytest.raises(ApiError) as excinfo:
        http.get("https://api.stlouisfed.org/fred/series", {"api_key": "SECRET-123"})
    assert "SECRET-123" not in str(excinfo.value)
    assert "api_key=***" in str(excinfo.value)


def test_payloads_are_valid_documents() -> None:
    with client(httpx.MockTransport(route)) as http:
        fetched = Fred("k", series=("ECBDFR",)).fetch(http, SINCE, TODAY)
    assert json.loads(fetched.payloads[0].body)["observations"]
