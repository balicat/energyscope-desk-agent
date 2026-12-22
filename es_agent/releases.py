"""The next scheduled release for the series an answer used.

An answer is as of the latest report. This says when the next one is due: for each series in the answer that a
scheduled report updates, the date of that report's next release, from the server's events calendar
(`upcoming_events`, the calendar behind get_events and the add-in's ES.Events). Code writes it after the model
has answered and adds it to the caveats, so it is there whatever the model wrote, and the model never sees it.
It is the first slice of "what might change at the next release": dates only. How far each figure is from a
rule's threshold is not in it.

Two faults of that calendar are known (22 Dec 2026):
  - its times of day are fixed in UTC and are right in summer only. The line gives the date and no time. One
    consequence stays: in winter the calendar drops a release an hour before it is out (the petroleum report at
    14:30 UTC, out at 15:30), so for that hour the line already names next week's. The mend is the server's;
  - it puts every release on its usual weekday and does not move one for a public holiday (it lists a CFTC report
    on 25 December and on 1 January). The line says so, and it names a US federal holiday that falls on the
    release's day, earlier in its week, or on the day after: a release is moved LATER for a holiday before it and
    EARLIER for one right after it (the gas storage report of Thursday 24 Dec 2026 came out on the 23rd; the first
    form of this rule looked only back, and missed it: the tester ran it against the 12 changes the EIA lists
    from November 2026 to December 2027). It does not guess the new day: the publisher's own schedule has it.
    The price is that some releases that do not move are also told "the day may move".

Which report updates which series is a short table here (RULES), by the series' ID and the calendar's label. A
series no rule names gets no line: daily prices, and every report the calendar does not list. A calendar that
cannot be read gives no line and never stops an answer.
"""

from __future__ import annotations

import datetime as dt
import re

from . import clock
from .sources import DataSource, ServerError

HORIZON_DAYS = 45   # a monthly report's next release is always inside it

# (the series a report updates, the calendar label of that report). The first rule that names a series is its rule.
RULES: list[tuple[re.Pattern, re.Pattern]] = [
    # the EIA's weekly petroleum tables: stocks, production, refinery inputs and utilisation, imports, exports,
    # product supplied (weekly, and the four-week averages). Weekly retail and spot prices are other reports, and
    # so are the weekly heating oil and propane prices, whose IDs also begin PET.W and end _DPG (dollars per
    # gallon): they come from another report, in the heating season only.
    (re.compile(r"^PET\.W(?![A-Z0-9_]*_DPG\.)[A-Z0-9_]*\.(?:W|4)$"), re.compile(r"Weekly Petroleum Status", re.I)),
    (re.compile(r"^NG\.NW2_[A-Z0-9_]*\.W$"), re.compile(r"Weekly Natural Gas Storage", re.I)),
    (re.compile(r"^CFTC\."), re.compile(r"^CFTC Commitments of Traders", re.I)),
    (re.compile(r"^OPEC\."), re.compile(r"\bOPEC\b.*(?:Monthly Oil Market Report|MOMR)", re.I)),
    (re.compile(r"^IEA\."), re.compile(r"\bIEA\b.*(?:Oil Market Report|OMR)", re.I)),
    (re.compile(r"^STEO\."), re.compile(r"Short-Term Energy Outlook|\bSTEO\b", re.I)),
]

NOTE = ("Dates only, from the server's calendar of usual weekdays: it does not move a release for a public holiday, "
        "so in a holiday week the publisher's own schedule has the day.")


def _nth(year: int, month: int, weekday: int, n: int) -> dt.date:
    """The n-th `weekday` (Monday 0) of a month; n = -1 is the last."""
    if n > 0:
        first = dt.date(year, month, 1)
        return first + dt.timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = (dt.date(year + (month == 12), month % 12 + 1, 1)) - dt.timedelta(days=1)
    return last - dt.timedelta(days=(last.weekday() - weekday) % 7)


def us_federal_holidays(year: int) -> dict[dt.date, str]:
    """The US federal holidays observed in `year`, by the day they are observed: one that falls on a Saturday is
    observed on the Friday before, one on a Sunday on the Monday after (so New Year's Day of the next year can be
    observed on 31 December of this one)."""
    out: dict[dt.date, str] = {}
    fixed = [(dt.date(year, 1, 1), "New Year's Day"), (dt.date(year, 6, 19), "Juneteenth"),
             (dt.date(year, 7, 4), "Independence Day"), (dt.date(year, 11, 11), "Veterans Day"),
             (dt.date(year, 12, 25), "Christmas Day"), (dt.date(year + 1, 1, 1), "New Year's Day")]
    for day, name in fixed:
        seen = day - dt.timedelta(days=1) if day.weekday() == 5 else day + dt.timedelta(days=1) if day.weekday() == 6 else day
        if seen.year == year:
            out[seen] = name
    out[_nth(year, 1, 0, 3)] = "Martin Luther King Jr. Day"
    out[_nth(year, 2, 0, 3)] = "Washington's Birthday"
    out[_nth(year, 5, 0, -1)] = "Memorial Day"
    out[_nth(year, 9, 0, 1)] = "Labor Day"
    out[_nth(year, 10, 0, 2)] = "Columbus Day"
    out[_nth(year, 11, 3, 4)] = "Thanksgiving Day"
    return out


def holiday_in_the_way(day: dt.date) -> tuple[dt.date, str] | None:
    """The US federal holiday that can move a release listed for `day`: one on the day itself, else the day after,
    else the latest one earlier in its week (from Monday)."""
    monday, after = day - dt.timedelta(days=day.weekday()), day + dt.timedelta(days=1)
    days = {**us_federal_holidays(monday.year), **us_federal_holidays(after.year)}
    for d in (day, after):
        if d in days:
            return d, days[d]
    hits = sorted(d for d in days if monday <= d < day)
    return (hits[-1], days[hits[-1]]) if hits else None


def _day(event: dict) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(event.get("date", ""))[:10])
    except ValueError:
        return None


def next_for(series_ids, events: list, today: dt.date) -> list[tuple[str, dt.date, list[str]]]:
    """(the report's label, the day of its next release, the series it updates), earliest first. A release of
    today counts: at the time of asking it may not be out."""
    found: dict[str, tuple[dt.date, list[str]]] = {}
    for sid in dict.fromkeys(series_ids):
        rule = next((label for ids, label in RULES if ids.match(sid)), None)
        if rule is None:
            continue
        coming = sorted((d, str(e.get("label"))) for e in events if isinstance(e, dict)
                        and rule.search(str(e.get("label", ""))) and (d := _day(e)) is not None and d >= today)
        if coming:
            day, label = coming[0]
            found.setdefault(label, (day, []))[1].append(sid)
    return sorted(((label, day, ids) for label, (day, ids) in found.items()), key=lambda x: (x[1], x[0]))


def _listed(ids: list[str], most: int = 4) -> str:
    return ", ".join(ids[:most]) + (f" and {len(ids) - most} more" if len(ids) > most else "")


def line(source: DataSource, series_ids) -> str:
    """The caveat line for an answer that used `series_ids`; "" when no scheduled report on the calendar updates
    any of them, or the calendar cannot be read."""
    if not any(ids.match(sid) for sid in series_ids for ids, _ in RULES):
        return ""   # nothing to look up: no request is sent
    try:
        doc = source.action("upcoming_events", {"days": HORIZON_DAYS})
        events = doc.get("events") or [] if isinstance(doc, dict) else []
    except ServerError:
        return ""
    parts = []
    for label, day, ids in next_for(series_ids, events, clock.today()):
        hit = holiday_in_the_way(day)
        if hit is None:
            when = f"on {day}"
        elif hit[0] == day:
            when = f"listed for {day}, which is {hit[1]}, a US public holiday: expect another day"
        elif hit[0] > day:
            when = f"listed for {day}, the day before {hit[1]} ({hit[0]}), a US public holiday: the day may move"
        else:
            when = f"listed for {day}, in the week of {hit[1]} ({hit[0]}), a US public holiday: the day may move"
        parts.append(f"{label}, {when} (updates {_listed(ids)})")
    return f"Next scheduled release: {'; '.join(parts)}. {NOTE}" if parts else ""
