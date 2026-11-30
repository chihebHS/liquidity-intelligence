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
    p.set_defaults(func=_simulate)

    sub.add_parser("bootstrap", help="create lake containers, database, schemas").set_defaults(
        func=_bootstrap
    )
    sub.add_parser("doctor", help="check connectivity to every service").set_defaults(func=_doctor)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    func: Callable[[argparse.Namespace], int] = args.func
    return func(args)


if __name__ == "__main__":
    sys.exit(main())
