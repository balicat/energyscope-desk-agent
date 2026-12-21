"""The balance as a reading. The computation is `balance_core.py`, which the EnergyScope server carries too."""
from __future__ import annotations

import datetime as dt

from . import clock
from .balance_core import (DAYS, KB, KBD, PRODUCTS, RESERVE_ROW, WEEKS, YEARS, _IN_WORDS, _last_year, _n,  # noqa: F401
                           _reserve, _side, _signed, _week, _whole, compute)
from .models import Reading
from .sources import DataSource


def for_model(reading: Reading) -> Reading:
    """The balance as the model is handed it: the table's flow rows and the columns that are values (average, usual,
    against usual). The reader's reading keeps the whole table. With the effects, the column against last year and
    the reserve's row in front of it, the live model quoted them in every first answer of 19 Dec 2026 ("added
    35,672 thousand barrels", "473 against a usual 97") and was sent back each time: they are not values, so
    nothing holds a sentence about them to its side or its unit. What it cannot quote it is not shown; the text
    says the same in words."""
    rows = [row[:4] for row in reading.table if len(row) > 3 and row[1] != "" and not row[0].startswith(RESERVE_ROW)]
    return reading.model_copy(update={"table": rows})


def balance(source: DataSource, product: str) -> Reading | None:
    return explain(source, product)[0]


def explain(source: DataSource, product: str, as_of: dt.date | None = None) -> tuple[Reading | None, str]:
    """The balance of `product`, or None with the reason. `as_of`: the balance that stood on that date."""
    got, why = compute(lambda sid, since: source.history(sid, start=since), product, clock.today(), as_of)
    return (Reading(**got) if got else None), why
