"""The record as a reading. The computation is `record_core.py`, which the EnergyScope server carries too."""
from __future__ import annotations

import datetime as dt

from . import backtest  # noqa: F401
from .models import Reading
from .record_core import (HORIZONS, LATE_START_DAYS, LOW_CONFIDENCE, RULES, SIGNALS, TABLE_WORDS, TARGET_WORDS, _Feed,  # noqa: F401
                          _day, _in_words, _iso, _legs, _signed, compute, cut)
from .sources import DataSource


def _history(source: DataSource):
    return lambda sid, since: source.history(sid, start=since)


def _name(source: DataSource):
    return lambda sid: (hit.name if (hit := source.meta(sid)) else None)


def record(source: DataSource, signal: str) -> Reading | None:
    """What followed the earlier times the condition of `signal` held; None when there is no record to give."""
    return explain(source, signal)[0]


def explain(source: DataSource, signal: str, as_of: dt.date | None = None) -> tuple[Reading | None, str]:
    """The record, or None with the reason (the reason is what the model is told). `as_of`: the record as it stood
    on that date; without it, as of `cut_date`."""
    got, why = compute(_history(source), _name(source), signal, as_of)
    return (Reading(**{k: v for k, v in got.items() if k != "as_of"}) if got else None), why


def cut_date(source: DataSource, signal: str) -> dt.date | None:
    """The date the record of `signal` is taken as of now (record_core.cut)."""
    return cut(_history(source), signal)
