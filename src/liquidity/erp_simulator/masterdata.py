"""Customer and supplier master data with behavioural parameters.

Behavioural fields (``mean_delay_days``, ``default_prob``...) drive the simulation but
are not exported: a real ERP does not know how a customer will behave.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import numpy as np

# country -> (currency, VAT rate applied by a French seller, sampling weight)
# Intra-EU B2B sales are reverse-charged and exports are zero-rated: only FR pays 20%.
CUSTOMER_COUNTRIES: dict[str, tuple[str, Decimal, float]] = {
    "FR": ("EUR", Decimal("0.20"), 0.56),
    "DE": ("EUR", Decimal("0"), 0.10),
    "BE": ("EUR", Decimal("0"), 0.06),
    "IT": ("EUR", Decimal("0"), 0.06),
    "ES": ("EUR", Decimal("0"), 0.06),
    "GB": ("GBP", Decimal("0"), 0.06),
    "US": ("USD", Decimal("0"), 0.07),
    "CH": ("CHF", Decimal("0"), 0.03),
}

SUPPLIER_COUNTRIES: dict[str, tuple[str, Decimal, float]] = {
    "FR": ("EUR", Decimal("0.20"), 0.55),
    "DE": ("EUR", Decimal("0"), 0.15),
    "IT": ("EUR", Decimal("0"), 0.08),
    "US": ("USD", Decimal("0"), 0.07),
    "CN": ("USD", Decimal("0"), 0.12),
    "GB": ("GBP", Decimal("0"), 0.03),
}

# segment -> (share of customers, invoices per business day at scale 1,
#             mean invoice net EUR, mean payment delay days, default probability)
SEGMENTS: dict[str, tuple[float, float, float, float, float]] = {
    "strategic": (0.03, 6.0, 14000.0, 6.0, 0.001),
    "core": (0.33, 30.0, 5000.0, 11.0, 0.003),
    "long_tail": (0.64, 55.0, 1800.0, 17.0, 0.012),
}

# supplier category -> (share of suppliers, GL expense account)
SUPPLIER_CATEGORIES: dict[str, tuple[float, str]] = {
    "goods": (0.80, "607000"),
    "freight": (0.08, "624100"),
    "professional_services": (0.06, "622600"),
    "telecom": (0.03, "626000"),
    "utilities": (0.03, "606100"),
}

_ROOTS = (
    "Alder",
    "Brenn",
    "Calva",
    "Dorvel",
    "Estra",
    "Falco",
    "Garon",
    "Helix",
    "Isard",
    "Jorvik",
    "Kelsa",
    "Lunor",
    "Morva",
    "Nerac",
    "Orvis",
    "Pallas",
    "Quarn",
    "Rivol",
    "Sorel",
    "Tavor",
    "Ulmen",
    "Varen",
    "Weyla",
    "Xaro",
    "Yssel",
    "Zemra",
)
_SUFFIXES = (
    "Industries",
    "Mécanique",
    "Maintenance",
    "Équipements",
    "Logistique",
    "Technologies",
    "Process",
    "Automation",
    "Hydraulique",
    "Systems",
    "Fabrication",
    "Services",
)
_LEGAL = {
    "FR": "SAS",
    "DE": "GmbH",
    "BE": "SRL",
    "IT": "S.r.l.",
    "ES": "S.L.",
    "GB": "Ltd",
    "US": "Inc.",
    "CH": "AG",
    "CN": "Co., Ltd",
}


@dataclass(frozen=True)
class Customer:
    customer_id: str
    name: str
    country: str
    currency: str
    vat_rate: Decimal
    segment: str
    payment_terms_days: int
    credit_limit_eur: Decimal
    weight: float
    mean_delay_days: float
    default_prob: float
    partial_payment_prob: float


@dataclass(frozen=True)
class Supplier:
    supplier_id: str
    name: str
    country: str
    currency: str
    vat_rate: Decimal
    category: str
    expense_account: str
    payment_terms_days: int
    weight: float


def _name(rng: np.random.Generator, country: str, used: set[str]) -> str:
    while True:
        root = _ROOTS[int(rng.integers(len(_ROOTS)))]
        root2 = _ROOTS[int(rng.integers(len(_ROOTS)))].lower()
        suffix = _SUFFIXES[int(rng.integers(len(_SUFFIXES)))]
        name = f"{root}{root2[:3]} {suffix} {_LEGAL[country]}"
        if name not in used:
            used.add(name)
            return name


def _pick(rng: np.random.Generator, table: dict[str, tuple[str, Decimal, float]]) -> str:
    keys = list(table)
    p = np.array([table[k][2] for k in keys])
    return keys[int(rng.choice(len(keys), p=p / p.sum()))]


def make_customers(rng: np.random.Generator, n: int) -> list[Customer]:
    used: set[str] = set()
    out: list[Customer] = []
    seg_names = list(SEGMENTS)
    counts = [max(1, round(n * SEGMENTS[s][0])) for s in seg_names]
    counts[-1] = n - sum(counts[:-1])
    i = 0
    for seg, count in zip(seg_names, counts, strict=True):
        _, _, mean_invoice, mean_delay, default_p = SEGMENTS[seg]
        weights = rng.pareto(1.6, size=count) + 1.0
        for k in range(count):
            i += 1
            country = "FR" if seg == "strategic" and k == 0 else _pick(rng, CUSTOMER_COUNTRIES)
            currency, vat, _ = CUSTOMER_COUNTRIES[country]
            if seg == "strategic":
                terms = 60
            elif country == "FR":
                terms = int(rng.choice([30, 45, 45, 60]))
            else:
                terms = int(rng.choice([30, 60]))
            monthly_volume = mean_invoice * 22 * float(weights[k])
            out.append(
                Customer(
                    customer_id=f"C{i:05d}",
                    name=_name(rng, country, used),
                    country=country,
                    currency=currency,
                    vat_rate=vat,
                    segment=seg,
                    payment_terms_days=terms,
                    credit_limit_eur=Decimal(int(monthly_volume * 2.5 // 1000 * 1000 + 5000)),
                    # the first strategic account is the biggest one (key account)
                    weight=float(weights[k]) * (4.0 if seg == "strategic" and k == 0 else 1.0),
                    mean_delay_days=mean_delay * float(rng.lognormal(0.0, 0.5)),
                    default_prob=default_p,
                    partial_payment_prob=float(rng.uniform(0.02, 0.12)),
                )
            )
    return out


def make_suppliers(rng: np.random.Generator, n: int) -> list[Supplier]:
    used: set[str] = set()
    out: list[Supplier] = []
    cats = list(SUPPLIER_CATEGORIES)
    counts = [max(1, round(n * SUPPLIER_CATEGORIES[c][0])) for c in cats]
    counts[0] = n - sum(counts[1:])
    i = 0
    for cat, count in zip(cats, counts, strict=True):
        account = SUPPLIER_CATEGORIES[cat][1]
        for _ in range(count):
            i += 1
            country = _pick(rng, SUPPLIER_COUNTRIES) if cat == "goods" else "FR"
            currency, vat, _ = SUPPLIER_COUNTRIES[country]
            out.append(
                Supplier(
                    supplier_id=f"S{i:05d}",
                    name=_name(rng, country, used),
                    country=country,
                    currency=currency,
                    vat_rate=vat,
                    category=cat,
                    expense_account=account,
                    payment_terms_days=int(rng.choice([30, 45, 60])),
                    weight=float(rng.pareto(1.8) + 1.0),
                )
            )
    return out
