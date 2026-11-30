"""``liquidity`` command line: data generation, platform bootstrap and health checks."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path

from liquidity.common.config import get_settings


def _simulate(args: argparse.Namespace) -> int:
    from liquidity.erp_simulator import SimulationConfig, simulate, write_extract

    cfg = SimulationConfig(seed=args.seed, as_of=args.as_of, scale=args.scale)
    result = simulate(cfg)
    out = write_extract(result, Path(args.out))
    print(
        f"[simulate] {cfg.company_name} {cfg.start} -> {cfg.as_of}: "
        f"{len(result.ar_invoices)} sales invoices, {len(result.ap_invoices)} supplier "
        f"invoices, {len(result.ledger.lines)} GL lines -> {out}"
    )
    if args.anomaly_rate:
        from liquidity.erp_simulator.anomalies import inject_anomalies

        injected = inject_anomalies(out, rate=args.anomaly_rate, seed=args.seed)
        print(
            f"[simulate] injected {sum(injected.values())} data-quality defects: {dict(injected)}"
        )
    return 0


def _ingest_erp(args: argparse.Namespace) -> int:
    from liquidity.ingestion.erp import ingest_extract

    try:
        run = ingest_extract(get_settings(), Path(args.path), force=args.force)
    except Exception as exc:
        print(f"[ingest erp] FAILED: {type(exc).__name__}: {exc}")
        return 2
    print(f"[ingest erp] {run.status} run={run.run_id} {run.message}")
    for t in run.tables:
        flag = f"  quarantined={t.rows_quarantined} {t.rule_counts}" if t.rows_quarantined else ""
        print(f"  {t.dataset:<28} in={t.rows_in:>7} loaded={t.rows_loaded:>7}{flag}")
    return 0


def _ingest_erp_drop(args: argparse.Namespace) -> int:
    from liquidity.ingestion.erp import ingest_from_drop

    try:
        run = ingest_from_drop(get_settings(), args.extract, force=args.force)
    except Exception as exc:
        print(f"[ingest erp-drop] FAILED: {type(exc).__name__}: {exc}")
        return 2
    print(f"[ingest erp-drop] {run.status} run={run.run_id} source={run.source} {run.message}")
    return 0


def _ingest_market(args: argparse.Namespace) -> int:
    from liquidity.ingestion.market import ingest_source, sources

    settings = get_settings()
    failed = 0
    for source in sources(settings):
        if args.source not in ("all", source.name):
            continue
        try:
            run = ingest_source(settings, source)
        except Exception as exc:
            failed += 1
            print(f"[ingest market] {source.name}: FAILED {type(exc).__name__}: {exc}")
            continue
        loaded = ", ".join(f"{t.dataset}={t.rows_loaded}" for t in run.tables)
        print(f"[ingest market] {source.name}: {run.status} {run.message} {loaded}")
    return 1 if failed else 0


def _transform(args: argparse.Namespace) -> int:
    from liquidity.transform import run_dbt

    return 0 if run_dbt(get_settings(), [args.command_name, *args.dbt_args]) else 1


def _forecast(args: argparse.Namespace) -> int:
    from datetime import date as _date

    from liquidity.forecast.data import History
    from liquidity.forecast.engine import SCENARIOS, build_forecast
    from liquidity.forecast.store import save_forecasts

    settings = get_settings()
    history = History.load(settings)
    origin = _date.fromisoformat(args.origin) if args.origin else history.as_of
    snap = history.snapshot(origin)
    names = list(SCENARIOS) if args.scenario == "all" else [args.scenario]
    forecasts = [build_forecast(snap, SCENARIOS[n], args.model) for n in names]
    run_id = save_forecasts(settings, history.extract_id, forecasts, args.cash_buffer)
    print(f"[forecast] origin {origin}, cash {snap.cash_eur:,.0f} EUR, run {run_id}")
    for fc in forecasts:
        w = fc.weekly
        low = w.sort("closing_cash_eur").row(0, named=True)
        print(
            f"  {fc.scenario.name:<20} week 13 cash {w['closing_cash_eur'][-1]:>14,.0f}"
            f"   low {low['closing_cash_eur']:>14,.0f} (week {low['week']})"
        )
    return 0


def _backtest(args: argparse.Namespace) -> int:
    from liquidity.forecast.backtest import run_backtest
    from liquidity.forecast.data import History
    from liquidity.forecast.store import save_backtest

    settings = get_settings()
    history = History.load(settings)
    result = run_backtest(history, count=args.origins)
    run_id = save_backtest(settings, history.extract_id, result)
    print(f"[backtest] {result.metrics['origin'].n_unique()} origins, run {run_id}")
    for row in result.summary.iter_rows(named=True):
        print(
            f"  {row['model']:<9} receipts WAPE {row['receipts_wape']:.1%}  payments WAPE "
            f"{row['payments_wape']:.1%}  week-13 cash error {row['cash_ape_w13']:.1%} "
            f"(bias {row['cash_bias_w13_eur']:+,.0f} EUR)"
        )
    return 0


def _ask(args: argparse.Namespace) -> int:
    from liquidity.agents.audit import log_answer
    from liquidity.agents.catalog import load_catalog
    from liquidity.agents.llm import LlmClient
    from liquidity.agents.sql_agent import SqlAnalyst

    settings = get_settings()
    llm = LlmClient(settings.llm)
    answer = SqlAnalyst(settings, llm, load_catalog(settings)).ask(args.question)
    log_answer(settings, "sql_analyst", answer)
    print(answer.answer)
    if args.show_sql and answer.sql:
        print(f"\n-- SQL ({answer.attempts} attempt(s), tables {', '.join(answer.tables)})")
        print(answer.sql)
    flag = (
        ("grounded" if answer.grounded else f"UNGROUNDED {answer.ungrounded}")
        if answer.status == "answered"
        else "no figures"
    )
    tokens = answer.prompt_tokens + answer.completion_tokens
    print(f"\n[{answer.status}, {flag}, {tokens} tokens, {answer.latency_ms / 1000:.1f} s]")
    return 0 if answer.status in ("answered", "unanswerable", "refused") else 1


def _brief(args: argparse.Namespace) -> int:
    from liquidity.agents.audit import save_note
    from liquidity.agents.forecaster import Forecaster
    from liquidity.agents.llm import LlmClient

    settings = get_settings()
    note = Forecaster(settings, LlmClient(settings.llm)).write_note(args.language)
    save_note(settings, note)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"treasury_note_{note.origin or 'latest'}_{args.language}.md"
    path.write_text(note.markdown + "\n", encoding="utf-8")
    print(note.markdown)
    issues = note.ungrounded + [f"missing {s}" for s in note.missing_sections]
    verdict = "grounded" if note.grounded else f"ISSUES {issues}"
    tokens = note.prompt_tokens + note.completion_tokens
    print(
        f"\n[{note.status}, {verdict}, {tokens} tokens, {note.latency_ms / 1000:.1f} s] -> {path}"
    )
    return 0 if note.status == "drafted" else 1


def _eval(args: argparse.Namespace) -> int:
    from liquidity.evaluation.runner import run_evaluation, save_report

    settings = get_settings()
    report = run_evaluation(
        settings, args.mode, judge=not args.no_judge, note=not args.no_note, limit=args.limit
    )
    path = save_report(settings, report)
    m = report.metrics
    print(
        f"[eval] {m['passed']}/{m['items']} golden questions passed, execution accuracy "
        f"{m['execution_accuracy']}, grounded {m['grounded_rate']}, judge faithfulness "
        f"{m['judge_faithfulness_avg']} -> {path}"
    )
    for name, g in report.gate.items():
        if not g["passed"]:
            print(f"  FAILED {name}: {g['value']} (bar {g['bar']})")
    if args.gate and report.gate:
        print(f"[eval] gate {'PASSED' if report.passed else 'FAILED'}")
        return 0 if report.passed else 1
    return 0


def _ui(args: argparse.Namespace) -> int:
    import subprocess

    app = Path(__file__).parent / "ui" / "app.py"
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(app),
        "--server.port",
        str(args.port),
        "--server.headless",
        "true",
        "--browser.gatherUsageStats",
        "false",
    ]
    return subprocess.call(cmd)  # noqa: S603  (fixed argument list, no shell)


def _runs(args: argparse.Namespace) -> int:
    from liquidity.common.sql import connect

    with connect(get_settings()) as conn:
        rows = (
            conn.cursor()
            .execute(
                "SELECT TOP (?) started_at, pipeline, source, status, rows_in, rows_valid,"
                " rows_quarantined, message FROM audit.ingestion_runs ORDER BY started_at DESC",
                args.limit,
            )
            .fetchall()
        )
    for r in rows:
        print(
            f"{r[0]:%Y-%m-%d %H:%M} {r[1]:<7} {r[2]:<32} {r[3]:<10} in={r[4] or 0:>7}"
            f" valid={r[5] or 0:>7} quarantined={r[6] or 0:>5} {(r[7] or '')[:60]}"
        )
    return 0


def _bootstrap(_: argparse.Namespace) -> int:
    from liquidity.common.sql import ensure_database
    from liquidity.common.storage import blob_service, ensure_containers

    settings = get_settings()
    print(f"[liquidity] environment: {settings.env}")
    created = ensure_containers(blob_service(settings), settings.storage.containers)
    print(f"[storage] containers ready: {settings.storage.containers} (created: {created})")
    new_db = ensure_database(settings)
    print(f"[sql] database '{settings.sql.database}' ready (created: {new_db})")
    return 0


def _doctor(_: argparse.Namespace) -> int:
    from liquidity.common.sql import connect
    from liquidity.common.storage import blob_service

    settings = get_settings()
    ok = True
    try:
        names = [c.name for c in blob_service(settings).list_containers()]
        print(f"[ok] storage reachable, containers: {names}")
    except Exception as exc:
        ok = False
        print(f"[fail] storage: {exc}")
    try:
        with connect(settings, database="master") as conn:
            version = conn.cursor().execute("SELECT @@VERSION").fetchone()[0]
        print(f"[ok] sql reachable: {version.splitlines()[0]}")
    except Exception as exc:
        ok = False
        print(f"[fail] sql: {exc}")
    llm = settings.llm
    print(
        f"[{'ok' if llm.enabled else 'info'}] llm: {llm.base_url} model={llm.model}"
        f"{'' if llm.enabled else ' (no API key: agent features disabled)'}"
    )
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="liquidity")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("simulate", help="generate a synthetic ERP extract")
    p.add_argument("--out", default="data/erp")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 10, 31))
    p.add_argument("--scale", type=float, default=1.0)
    p.add_argument(
        "--anomaly-rate",
        type=float,
        default=0.0,
        help="inject data-quality defects in ~this share of rows (e.g. 0.001)",
    )
    p.set_defaults(func=_simulate)

    ingest = sub.add_parser("ingest", help="load a source into the lake and warehouse")
    ingest_sub = ingest.add_subparsers(dest="source_kind", required=True)
    p = ingest_sub.add_parser("erp", help="ingest an ERP extract directory")
    p.add_argument("path", nargs="?", default="data/erp/2026-10-31")
    p.add_argument("--force", action="store_true", help="reload even if already loaded")
    p.set_defaults(func=_ingest_erp)
    p = ingest_sub.add_parser(
        "erp-drop", help="ingest the latest extract in the erp-drop container"
    )
    p.add_argument("--extract", default=None, help="folder name (default: most recent)")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=_ingest_erp_drop)
    p = ingest_sub.add_parser("market", help="incremental market, macro and news ingestion")
    p.add_argument(
        "--source",
        default="all",
        choices=["all", "ecb", "fred", "alpha_vantage", "central_bank_news"],
    )
    p.set_defaults(func=_ingest_market)

    p = sub.add_parser("transform", help="run dbt (build, run, test, docs...) on the warehouse")
    p.add_argument("command_name", nargs="?", default="build", help="dbt command (default: build)")
    p.add_argument("dbt_args", nargs=argparse.REMAINDER, help="extra dbt arguments")
    p.set_defaults(func=_transform)

    p = sub.add_parser("forecast", help="13-week cash forecast with scenarios")
    p.add_argument("--scenario", default="all")
    p.add_argument("--model", default="seasonal", choices=["seasonal", "naive"])
    p.add_argument("--origin", default=None, help="forecast date (default: extract date)")
    p.add_argument(
        "--cash-buffer",
        type=float,
        default=5_000_000.0,
        help="minimum cash the treasurer wants to keep (EUR)",
    )
    p.set_defaults(func=_forecast)

    p = sub.add_parser("backtest", help="rolling-origin backtest of the cash forecast")
    p.add_argument("--origins", type=int, default=12)
    p.set_defaults(func=_backtest)

    p = sub.add_parser("ask", help="ask the finance analyst agent a question")
    p.add_argument("question")
    p.add_argument("--show-sql", action="store_true")
    p.set_defaults(func=_ask)

    p = sub.add_parser("brief", help="write the weekly treasury note (forecaster agent)")
    p.add_argument("--language", default="fr", choices=["fr", "en"])
    p.add_argument("--out", default="data/reports")
    p.set_defaults(func=_brief)

    p = sub.add_parser("eval", help="evaluate the agents and the forecast against the gate")
    p.add_argument(
        "--mode",
        default="replay",
        choices=["live", "record", "replay"],
        help="record: live Groq calls stored as cassettes; replay: offline",
    )
    p.add_argument("--limit", type=int, default=None, help="first N golden questions only")
    p.add_argument("--no-judge", action="store_true")
    p.add_argument("--no-note", action="store_true")
    p.add_argument("--gate", action="store_true", help="exit 1 if a threshold is missed")
    p.set_defaults(func=_eval)

    p = sub.add_parser("ui", help="start the web interface (Streamlit)")
    p.add_argument("--port", type=int, default=8501)
    p.set_defaults(func=_ui)

    p = sub.add_parser("runs", help="show the latest ingestion runs")
    p.add_argument("--limit", type=int, default=15)
    p.set_defaults(func=_runs)

    sub.add_parser("bootstrap", help="create lake containers, database, schemas").set_defaults(
        func=_bootstrap
    )
    sub.add_parser("doctor", help="check connectivity to every service").set_defaults(func=_doctor)
    return parser


def main(argv: list[str] | None = None) -> int:
    from liquidity.common.observability import setup, span

    args = build_parser().parse_args(argv)
    setup("cli")
    func: Callable[[argparse.Namespace], int] = args.func
    with span(f"cli.{args.command}") as current:
        code = func(args)
        current.set_attribute("liquidity.exit_code", code)
    return code


if __name__ == "__main__":
    sys.exit(main())
