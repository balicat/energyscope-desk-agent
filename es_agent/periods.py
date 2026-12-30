"""How a quarter of the data is written.

A day and a week are dates, and a month is dated by its first day. A quarter is not a date: a value for 2026Q4 is a
survey or a balance of the whole quarter, published when its source says, and "2026-10-01" beside it reads as a day
on which something happened (the Dallas Fed's fourth-quarter survey is collected and published in December). So a
quarter is written as the data writes it, "2026Q4", in a reading's text and in the answer; code still keeps the
quarter's first day as the period's date, for sorting and for Excel, which dates a quarter the same way.

No imports from the package: `prose` and `metrics` read this too.
"""
from __future__ import annotations

import datetime as dt
import re


def is_quarterly(series_id: str) -> bool:
    """A quarterly series: its id ends in .Q. True of all 3,268 series with f = Q in the listed datasets (OPEC, IEA,
    INTL, DALLASFED) and of none with another frequency: checked on the lake, 21 Dec 2026."""
    return str(series_id).endswith(".Q")


def all_quarterly(series_ids) -> bool:
    ids = list(series_ids or [])
    return bool(ids) and all(is_quarterly(s) for s in ids)


def quarter_label(d: dt.date) -> str:
    """The quarter a date falls in, as the data writes it: 2026-10-01 is "2026Q4"."""
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"


def quarter_end(d: dt.date) -> dt.date:
    """The last day of the quarter a date falls in."""
    month = (d.month - 1) // 3 * 3 + 3                      # the quarter's last month: 3, 6, 9 or 12
    first_of_next = dt.date(d.year + (month == 12), month % 12 + 1, 1)
    return first_of_next - dt.timedelta(days=1)


def is_annual(series_id: str) -> bool:
    """An annual series: its id ends in .A. True of every series with f = A among those that hold values after
    today (OPEC's and the IEA's tables, 151 series): checked on the lake, 23 Dec 2026. And of all 233,867 series
    with f = A in the 29 listed datasets, and of none with another frequency: checked on the lake, 26 Dec 2026."""
    return str(series_id).endswith(".A")


def all_annual(series_ids) -> bool:
    ids = list(series_ids or [])
    return bool(ids) and all(is_annual(s) for s in ids)


# Datasets in which every series is monthly and no ID says so: JODI's crude file (3,335 series) and its oil products
# (8,746), each with f = M alone (read from the lake, 30 Dec 2026). Their month was written as its first day, and
# "408.05 KBD in 2026-10" was sent back for its 2026 and its 10 in 4 first drafts of 6 (the paid check of that day).
MONTHLY_DATASETS = ("JODI", "JODI_PRODUCTS")


def is_monthly(series_id: str) -> bool:
    """A monthly series: its id ends in .M. True of 115,987 of the 119,328 series with f = M in the 29 listed
    datasets and of none with another frequency: checked on the lake, 26 Dec 2026. (The 3,341 monthly series whose
    id ends otherwise are simply not read as monthly: their month is written as its first day, as before.)"""
    return str(series_id).endswith(".M") or str(series_id).split(".", 1)[0] in MONTHLY_DATASETS


def all_monthly(series_ids) -> bool:
    ids = list(series_ids or [])
    return bool(ids) and all(is_monthly(s) for s in ids)


def period_end(series_id: str, d: dt.date) -> dt.date | None:
    """The last day of the quarter or the year that a value of this series is for. None for any other series: a
    day, a week and a month are not read this way."""
    if is_quarterly(series_id):
        return quarter_end(d)
    if is_annual(series_id):
        return dt.date(d.year, 12, 31)
    return None


def period_label(series_id: str, d: dt.date) -> str:
    """The period as the data writes it: "2026Q4" for a quarter, "2026" for a year, the date for anything else."""
    if is_quarterly(series_id):
        return quarter_label(d)
    return str(d.year) if is_annual(series_id) else str(d)


_QUARTER_START = re.compile(r"\b(\d{4})-(01|04|07|10)-01\b")


def as_quarters(text: str) -> str:
    """Every first day of a quarter in a text, written as that quarter: for the text of a quarterly reading. A
    thing happens ON a day and IN a quarter: "the low was on 2025-04-01" becomes "the low was in 2025Q2"."""
    text = re.sub(r"\bon (?=\d{4}-(?:01|04|07|10)-01\b)", "in ", text or "")
    return _QUARTER_START.sub(lambda m: f"{m[1]}Q{(int(m[2]) + 2) // 3}", text)
