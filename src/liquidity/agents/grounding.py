"""Checks that every figure an agent writes comes from the data it was given.

LLMs are fluent with numbers they never saw. Each number in an answer is parsed with its
unit (k, M, %, EUR...) and must match a value of the evidence within the rounding the
answer itself shows ("12.9 M" may stand for 12 873 412.55). Numbers that do not match are
reported as ungrounded; the agents reject or revise such answers, and the evaluation
suite measures their rate.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

_NUMBER = re.compile(
    r"(?<![\w.,])(?P<sign>[-\u2212+])?"
    r"(?P<int>\d{1,3}(?:[ \u00a0\u202f,]\d{3})+(?!\d)|\d+)"
    r"(?:[.,](?P<frac>\d+))?"
    r"\s?(?P<unit>%|pp|bps|k€|M€|Md€|Mds|bn|millions|million|milliards|M|k|K)?"
    r"(?![A-Za-zÀ-ÿ])",  # "3,3 mois" is 3.3 months, not 3.3 million
    re.IGNORECASE,
)
SCALE = {
    "k": 1e3,
    "k€": 1e3,
    "m": 1e6,
    "m€": 1e6,
    "million": 1e6,
    "millions": 1e6,
    "md€": 1e9,
    "mds": 1e9,
    "bn": 1e9,
    "milliards": 1e9,
}


@dataclass(frozen=True)
class Figure:
    text: str
    values: tuple[float, ...]  # several readings when the separator is ambiguous
    tolerance: float
    percent: bool

    @property
    def value(self) -> float:
        return self.values[0]


def extract_figures(text: str) -> list[Figure]:
    figures = []
    for m in _NUMBER.finditer(text):
        unit = (m["unit"] or "").lower()
        scale = SCALE.get(unit, 1.0)
        sign = -1 if m["sign"] in ("-", "\u2212") else 1
        raw_int, frac = m["int"], m["frac"] or ""
        readings = [(re.sub(r"[ \u00a0\u202f,]", "", raw_int), frac)]
        # "70,368" may be French for 70.368 or English for 70368: keep both readings
        if not frac and raw_int.count(",") == 1 and not re.search(r"[ \u00a0\u202f]", raw_int):
            head, tail = raw_int.split(",")
            readings.append((head, tail))
        values = tuple(sign * float(f"{i}.{f}" if f else i) * scale for i, f in readings)
        decimals = len(readings[-1][1])
        # Abbreviated amounts (k, M) are often truncated: allow one unit of the last digit
        # (514.5 k -> "514 k"). Plain numbers must be correctly rounded: half a unit, so
        # "18 customers" does not pass for 19.
        tolerance = 10 ** (-decimals) * scale * (1.0 if scale > 1 else 0.5)
        figures.append(Figure(m.group(0).strip(), values, tolerance, unit in ("%", "pp")))
    return figures


def _numbers(values: Iterable[object]) -> list[float]:
    out: list[float] = []
    for v in values:
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, int | float | Decimal):
            f = float(v)
            if math.isfinite(f):
                out.append(f)
        elif isinstance(v, date | datetime):
            out += [float(v.year), float(v.month), float(v.day)]
        elif isinstance(v, str):
            out += [f.value for f in extract_figures(v)]
    return out


def _trivial(fig: Figure, question: str) -> bool:
    v = abs(fig.value)
    if fig.text in question:
        return True  # restating the question ("13 weeks", "top 5")
    # day/month/week numbers, counts up to 31, years
    return not fig.percent and v == int(v) and (v <= 31 or 1990 <= v <= 2100)


def ungrounded_figures(answer: str, evidence: Iterable[object], question: str = "") -> list[str]:
    """Figures of ``answer`` that match no evidence value (as is, as a percentage of a
    fraction, or in absolute value), within the answer's own rounding."""
    # figures restated from the question ("below 12 M€") are grounded by the question
    values = _numbers(evidence) + [v for f in extract_figures(question) for v in f.values]
    candidates = set()
    for v in values:
        candidates.update({v, abs(v), v * 100, abs(v) * 100})
    missing = []
    for fig in extract_figures(answer):
        if _trivial(fig, question):
            continue
        if not any(
            abs(abs(c) - abs(v)) <= fig.tolerance + 1e-9 for v in fig.values for c in candidates
        ):
            missing.append(fig.text)
    return missing
