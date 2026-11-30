from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from liquidity.ingestion.contracts import Contract, ContractViolation, Table, load_contract
from liquidity.ingestion.validate import validate

AS_OF = date(2026, 10, 31)

TABLE = Table.model_validate(
    {
        "name": "invoices",
        "primary_key": ["invoice_id"],
        "row_checks": ["gross_is_net_plus_vat", "not_after_as_of:issue_date"],
        "columns": [
            {"name": "invoice_id", "type": "string", "required": True, "pattern": r"^I\d{3}$"},
            {
                "name": "customer_id",
                "type": "string",
                "required": True,
                "references": "customers.customer_id",
            },
            {"name": "issue_date", "type": "date", "required": True},
            {"name": "currency", "type": "string", "required": True, "enum": ["EUR", "USD"]},
            {
                "name": "net_amount",
                "type": "decimal",
                "precision": 18,
                "scale": 2,
                "required": True,
                "min": 0,
            },
            {
                "name": "vat_amount",
                "type": "decimal",
                "precision": 18,
                "scale": 2,
                "required": True,
                "min": 0,
            },
            {
                "name": "gross_amount",
                "type": "decimal",
                "precision": 18,
                "scale": 2,
                "required": True,
                "min": 0,
            },
            {"name": "lines", "type": "int", "required": False, "max": 100},
        ],
    }
)
REFS = {"customers.customer_id": pl.Series(["C1", "C2"])}
GOOD = {
    "invoice_id": "I001",
    "customer_id": "C1",
    "issue_date": "2026-01-15",
    "currency": "EUR",
    "net_amount": "100.00",
    "vat_amount": "20.00",
    "gross_amount": "120.00",
    "lines": "3",
}


def run(*rows: dict[str, str | None]) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, int]]:
    df = pl.DataFrame(list(rows), schema={k: pl.String for k in GOOD})
    res = validate(df, TABLE, as_of=AS_OF, refs=REFS)
    return res.valid, res.quarantine, res.rule_counts


def broken(**changes: str | None) -> str:
    _, quarantine, _ = run({**GOOD, **changes})
    assert quarantine.height == 1, "the row should be quarantined"
    return str(quarantine["_errors"][0])


def test_good_row_is_typed() -> None:
    valid, quarantine, counts = run(GOOD)
    assert quarantine.height == 0 and counts == {}
    assert valid.schema["issue_date"] == pl.Date
    assert valid.schema["net_amount"] == pl.Decimal(18, 2)
    assert valid.schema["lines"] == pl.Int64


@pytest.mark.parametrize(
    ("changes", "rule"),
    [
        ({"customer_id": None}, "customer_id:required"),
        ({"customer_id": "  "}, "customer_id:required"),
        ({"invoice_id": "X001"}, "invoice_id:pattern"),
        ({"currency": "EURO"}, "currency:enum"),
        ({"issue_date": "15/01/2026"}, "issue_date:type"),
        ({"issue_date": "2026-02-30"}, "issue_date:type"),
        ({"net_amount": "100,00"}, "net_amount:type"),
        ({"net_amount": "100.001"}, "net_amount:type"),  # would be silently truncated
        ({"net_amount": "-1.00", "gross_amount": "19.00"}, "net_amount:min"),
        ({"lines": "101"}, "lines:max"),
        ({"customer_id": "C9"}, "customer_id:reference"),
        ({"gross_amount": "121.00"}, "gross_is_net_plus_vat"),
        ({"issue_date": "2026-11-01"}, "not_after_as_of:issue_date"),
    ],
)
def test_each_rule_quarantines(changes: dict[str, str | None], rule: str) -> None:
    assert rule in broken(**changes).split(";")


def test_optional_column_may_be_empty() -> None:
    valid, quarantine, _ = run({**GOOD, "lines": None})
    assert valid.height == 1 and quarantine.height == 0


def test_exact_duplicates_are_collapsed_conflicts_quarantined() -> None:
    valid, quarantine, counts = run(
        GOOD,
        GOOD,
        {**GOOD, "invoice_id": "I002"},
        {**GOOD, "invoice_id": "I002", "net_amount": "50.00", "gross_amount": "70.00"},
    )
    assert counts["duplicate_row"] == 1
    assert valid["invoice_id"].to_list() == ["I001"]
    assert quarantine.height == 2
    assert all("primary_key:conflict" in e for e in quarantine["_errors"])


def test_missing_column_rejects_table_extra_column_is_dropped() -> None:
    with pytest.raises(ContractViolation):
        validate(pl.DataFrame({"invoice_id": ["I001"]}), TABLE, as_of=AS_OF, refs=REFS)
    df = pl.DataFrame([{**GOOD, "unexpected": "x"}])
    res = validate(df, TABLE, as_of=AS_OF, refs=REFS)
    assert res.dropped_columns == ["unexpected"] and res.rows_valid == 1


def test_repository_contracts_are_consistent() -> None:
    for name in ("erp", "market"):
        contract = load_contract(name)
        order = contract.load_order()
        assert sorted(order) == sorted(contract.tables)
        for table in contract.tables.values():
            for col in table.columns:
                if col.reference:
                    assert order.index(col.reference[0]) <= order.index(table.name)


def test_contract_rejects_unknown_reference() -> None:
    with pytest.raises(ValueError, match="unknown table"):
        Contract.model_validate(
            {
                "contract": "x",
                "version": "1",
                "owner": "o",
                "schema_version": "1",
                "tables": {
                    "a": {
                        "primary_key": ["id"],
                        "columns": [{"name": "id", "type": "string", "references": "missing.id"}],
                    }
                },
            }
        )
