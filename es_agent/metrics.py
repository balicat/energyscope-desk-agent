"""Deterministic calculations and the grounding check.

The model chooses series and writes the sentences; code does the sums.
`ungrounded()` is shared by the agent's output validator (forces a retry)
and by the eval (measures the final answer), so both apply one rule.
"""

from __future__ import annotations

import datetime as dt
import math
import re

from . import prose
from .models import Change, DeskAnswer, Observation, SeriesHit, Spread
from .periods import is_quarterly, quarter_label


also_in = prose.also_in  # one conversion table, shared with the prose checks


def latest_obs(hit: SeriesHit, history: list[tuple[dt.date, float]]) -> Observation | None:
    if not history:
        return None
    d, v = history[-1]
    return Observation(series_id=hit.series_id, name=hit.name, units=hit.units, period=d, value=v, also=also_in(hit.units, v),
                       period_label=quarter_label(d) if is_quarterly(hit.series_id) else "")


NEAR_DAYS = 4   # a weekly report this many days from the day asked for, at most, is "the report of that week"


def whole_years(lookback_days: int) -> int:
    """How many years a lookback is, when it is a whole number of them give or take two days (364, 365, 366, 730,
    1095, 1825); 0 for any other lookback."""
    years = round(lookback_days / 365.25)
    return years if years >= 1 and abs(lookback_days - years * 365.25) <= 2 else 0


WEEKLY_FREQUENCIES = ("W", "4")   # "4": EIA's four-week averages, a new one every week (436 series of PET)


def is_weekly(hit: SeriesHit, history: list[tuple[dt.date, float]]) -> bool:
    """A series reported once a week: by its frequency, or, when that is not given, by the spacing of its last
    reports. The frequency "4" is weekly too: a four-week average is reported each week, and it is the series a
    year-on-year comparison of demand is read from. (The first form of this rule knew only "W": for those 436
    series a year back was still 53 weeks, seen on 23 Dec 2026 by counting the lake's frequencies before review.)"""
    if (hit.frequency or "").strip().upper()[:1] in WEEKLY_FREQUENCIES:
        return True
    if (hit.frequency or "").strip():
        return False
    gaps = sorted((b[0] - a[0]).days for a, b in zip(history[-9:], history[-8:]))
    return bool(gaps) and 6 <= gaps[len(gaps) // 2] <= 8


def change_over(hit: SeriesHit, history: list[tuple[dt.date, float]], lookback_days: int) -> Change | None:
    """Latest value vs the last observation on or before (latest date - lookback).

    One exception, for a WEEKLY series and a lookback of whole years: the report NEAREST to the day asked for,
    which is the report of the same week that many years earlier. Weekly reports are 7 days apart and a year is
    365, so "on or before" always stepped one report too far: "a year earlier" was 53 weeks earlier, for every
    weekly series, in every week (the tester, 23 Dec 2026: US gas storage read +0.56 percent on the year where
    the same week a year earlier gives +5.24, and the direction itself was wrong in 14 to 76 of 623 weeks, by
    series). Nearest to the DAY ASKED FOR, never a count of weeks: the second form of this rule took 52 weeks
    for each year, which is a day or more short of every year, so five years back landed up to 7 days off the
    calendar and ten years up to 13, where the old rule had been right (the tester, the same day: US gas
    storage on ten years read +11.79 percent against the report of 23 December 2016 where 9 December gives
    -1.31). Nearest also takes a holiday week's report, dated a day or two off its usual weekday. Of two
    reports equally near (a series with two reports a week, a year back from a Wednesday) the one on the latest
    report's own weekday, then the earlier. When no report lies within NEAR_DAYS of the day (a gap in the
    series) the rule above applies. Lookbacks of 7, 28 and 91 days land on a report either way and are not
    touched."""
    if not history:
        return None
    d1, v1 = history[-1]
    cutoff = d1 - dt.timedelta(days=lookback_days)
    base = [(d, v) for d, v in history if d <= cutoff]
    if whole_years(lookback_days) and is_weekly(hit, history):
        near = min(((abs((d - cutoff).days), d.weekday() != d1.weekday(), d, v) for d, v in history
                    if abs((d - cutoff).days) <= NEAR_DAYS), default=None)
        if near is not None:
            base = [(near[2], near[3])]
    if not base:
        return None
    d0, v0 = base[-1]
    # The percent is of the SIZE of the base, so its sign is the sign of the change. Divided by the base as it
    # is, a rise from a negative base came out negative: WTI managed money net from -5,920 to -645 is a rise of
    # 5,275 and read -89.10 percent (23 Dec 2026, live; the check then refused "up 89.1%" and "down 89.1%"
    # alike, so no sentence with the percent got through). The data server's `changes` divides by the size of
    # the base since 21 Dec 2026; this was the Librarian's own copy. The sheet's formula says the same:
    # =(B1-B2)/ABS(B2)*100 (excel.for_fact).
    return Change(
        series_id=hit.series_id, name=hit.name, units=hit.units, lookback_days=lookback_days,
        latest_period=d1, latest_value=v1, base_period=d0, base_value=v0,
        change_abs=round(v1 - v0, 6), change_pct=round((v1 - v0) / abs(v0) * 100, 6) if v0 else math.nan,
        also=also_in(hit.units, v1),
        latest_label=quarter_label(d1) if is_quarterly(hit.series_id) else "",
        base_label=quarter_label(d0) if is_quarterly(hit.series_id) else "",
    )


def spread_of(a: SeriesHit, hist_a: list[tuple[dt.date, float]], b: SeriesHit, hist_b: list[tuple[dt.date, float]]) -> Spread | None:
    """a minus b on the latest date present in both histories."""
    vb = dict(hist_b)
    for d, va in reversed(hist_a):
        if d in vb:
            return Spread(series_a=a.series_id, name_a=a.name, series_b=b.series_id, name_b=b.name, units=a.units,
                          period=d, value_a=va, value_b=vb[d], spread=round(va - vb[d], 6))
    return None


unit_key = prose.unit_key  # one normaliser for units, shared with the prose checks


def no_value(x) -> bool:
    """None, or the not-a-number a tool gives where a figure does not exist (the percent of a base of zero)."""
    return x is None or (isinstance(x, float) and math.isnan(x))


def close(a: float | None, b: float | None) -> bool:
    """Two figures agree. "No value" on both sides is agreement too, and None and not-a-number are both "no value".

    A change from a base of zero has no percent: change_over gives not-a-number for it and the model is handed
    null. Until 24 Dec 2026 not-a-number was close to nothing, not to null and not to itself, so such a fact was
    sent back by the validator every time and, typed any way at all, failed the independent check: "change
    differs from source" on a true answer (the tester, when the German power price's hours below zero came onto
    the list: zero on 277 of the last 365 days)."""
    if no_value(a) or no_value(b):
        return no_value(a) and no_value(b)
    return math.isclose(a, b, rel_tol=1e-3, abs_tol=0.01)


_LONG = re.compile(r"(?<![\w.,])(\d[\d,]*\.\d{3,})(?!\d)")


def tidy(text: str) -> str:
    """Round numbers written with three or more decimals to two, as the page's tables do.
    Numbers below 1 are left alone (a small rate would round to nothing)."""
    def fix(m: re.Match) -> str:
        raw = m.group(1)
        n = float(raw.replace(",", ""))
        return raw if n < 1 else f"{n:,.2f}" if "," in raw else f"{n:.2f}"

    return _LONG.sub(fix, text)


def direction_problems(answer: DeskAnswer) -> list[str]:
    """Direction words in the summary that contradict the data. See `prose.direction_problems`."""
    return prose.direction_problems(answer)


def untraceable_numbers(answer: DeskAnswer) -> list[str]:
    """Numbers and dates, in the summary and in the model's own caveats, that trace to nothing a
    tool returned. See `prose.untraceable`."""
    return prose.untraceable(answer)
