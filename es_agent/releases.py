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

Both are mended on the server by its calendar of the publishers' own dates (Flight `publishers-calendar`, 24 Dec
2026). From then each event says where its day comes from: `basis` is "publisher" (the day and the hour are the
publisher's schedule, a release moved for a holiday is listed on its new day and says so in `note`) or "usual
day" (the API, which publishes no schedule, and any day after the server's tables end). This module reads both
servers. An event with no `basis` is the calendar as it was and is treated as before. An event whose basis is
"publisher" gets no holiday warning: the publisher has already moved it, and a warning would send the reader to
look for another day that does not exist.

A report that is out and not in the figures yet (23 Dec 2026, the tester): the EIA's weekly petroleum report comes
out on Wednesday afternoon and the lake has the week some hours later, on a bad day the next morning. In between
the calendar's next release is already next week's, an answer calls the week before "the latest", and the report
that came out that day was named nowhere. The calendar lists only what is still to come, but for the two EIA
weekly reports that is enough: each carries the week that ends on the Friday before its release, so when the next
release on the calendar will carry the week to Friday F, the report for the week to F minus 7 days is out. If the
series the answer used end before that week, the line says so, with both weeks. It does not say it of a series
that ended long ago (more than BEHIND_AT_MOST days behind: "Not current as of" is the caveat for that), nor of the
positioning report (two a week, another dating) or a monthly one.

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
NOTE_PUBLISHERS = "Dates from the publishers' own schedules."
NOTE_MIXED = ("Dates only, from the publishers' own schedules as the server's calendar holds them; a day said to be "
              "the usual day is not from a schedule, and the calendar does not move it for a public holiday.")

# A publisher's event carries a note of its own. In the release line only a note about the DAY is repeated ("moved
# from Wednesday for Labor Day", "the Friday report, delayed to Monday by a federal holiday"), not one about the
# hour: the line gives no hour.
_ABOUT_THE_DAY = re.compile(r"^moved from |\bdelayed to ", re.I)


def from_publisher(event) -> bool:
    """Is this event's day the publisher's own schedule? The server says so in `basis`; an event without one is
    from the calendar of usual weekdays."""
    return isinstance(event, dict) and str(event.get("basis", "")).strip().lower() == "publisher"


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


# ---- the calendar reading itself (get_events), 23 Dec 2026 --------------------------------------------------------
# A visitor who asks "what is on the calendar this week?" is shown the calendar's own list, with no "Next scheduled
# release" line beside it, and the calendar's two faults reached them with no word (the tester, 23 Dec 2026, against
# the publishers' own pages: gas storage listed for 24 Dec came out on the 23rd; a CFTC report was listed for
# Christmas Day and another for New Year's Day; payrolls for New Year's Day, where the BLS has 8 January). So the
# reading says what the calendar is, and names each US release it lists on a US federal holiday, the day before one,
# or later in one's week. As above, it does not guess the moved day, and some releases that do not move are named.
# It cannot say what the calendar leaves out: that is the server's to mend (the publishers' own dates).

# The calendar's own categories whose releases a US federal holiday can move. OPEC's and the IEA's reports are
# published in Vienna and Paris and are left alone.
US_CATEGORIES = frozenset({"EIA", "CFTC", "API", "FED", "MACRO"})

CALENDAR_NOTE = ("From the server's calendar of usual weekdays and fixed UTC hours: it does not move a release for a "
                 "public holiday, and the hour of a US release is wrong by one hour for part of each year.")


def holiday_caution(event) -> tuple[str, str]:
    """For a US release the calendar lists on a US federal holiday, the day before one, or later in one's week:
    (the words for its own line in the list, the words for the reading's note). ("", "") for any other event."""
    day = _day(event) if isinstance(event, dict) else None
    if day is None or from_publisher(event) or str(event.get("category", "")).strip().upper() not in US_CATEGORIES:
        return "", ""
    hit = holiday_in_the_way(day)
    if hit is None:
        return "", ""
    if hit[0] == day:
        return f"listed for {hit[1]}, a US public holiday: expect another day", f"{hit[1]} itself"
    if hit[0] > day:
        return (f"listed for the day before {hit[1]} ({hit[0]}), a US public holiday: the day may move",
                f"the day before {hit[1]}")
    return f"listed in the week of {hit[1]} ({hit[0]}), a US public holiday: the day may move", f"the week of {hit[1]}"


def calendar_note(events, doc=None, most: int = 8) -> str:
    """The note of the calendar reading: what the calendar is, and which US releases among `events` it lists on or
    beside a US public holiday, each with the day it is listed for. `doc` is the server's whole answer: when it
    (or any event) says where the days come from, the note says that instead."""
    events = [e for e in events if isinstance(e, dict)]
    told = isinstance(doc, dict) and isinstance(doc.get("calendar"), dict)
    if told or any("basis" in e for e in events):
        return _publishers_note(events, doc if isinstance(doc, dict) else {}, most)
    beside = [(str(e.get("label", "")).strip() or "a release", _day(e), how) for e in events
              if (how := holiday_caution(e)[1])]
    if not beside:
        return CALENDAR_NOTE
    named = "; ".join(f"{label} ({day}, {how})" for label, day, how in beside[:most])
    more = f"; and {len(beside) - most} more" if len(beside) > most else ""
    return (f"{CALENDAR_NOTE} Listed on or beside a US public holiday, so the publisher's own schedule has the day: "
            f"{named}{more}.")


def _publishers_note(events: list, doc: dict, most: int) -> str:
    """The note for the server's calendar of the publishers' own dates: when it was read, which of the releases
    shown are NOT from a schedule, which of those stand on or beside a US public holiday, and the server's own
    word when the days asked for run past its tables."""
    calendar = doc.get("calendar") if isinstance(doc.get("calendar"), dict) else {}
    read = str(calendar.get("read", "")).strip()
    parts = ["Days and hours are the publishers' own schedules as the server's calendar holds them"
             + (f" (read on {read})" if read else "") + "."]
    caveat = " ".join(str(calendar.get("caveat", "")).split())   # the server's own: a publisher can change a day
    if caveat:
        parts.append(caveat if caveat.endswith(".") else caveat + ".")
    lead = "Not from a schedule, each on its usual day"
    if events and not any(from_publisher(e) for e in events):
        # no day shown is a publisher's (the days asked for lie past the server's tables): do not open as if they were
        covered = str(calendar.get("covered_to", "")).strip()
        parts = ["None of these days is from a publisher's schedule"
                 + (f": the server's calendar holds the schedules to {covered}" if covered else "") + "."]
        lead = "Each stands on its usual day"
    usual: dict[str, list[str]] = {}
    for e in events:
        if not from_publisher(e):
            usual.setdefault(str(e.get("label", "")).strip() or "a release", []).append(str(_day(e)))
    if usual:
        named = "; ".join(f"{label} ({_some(days)})" for label, days in list(usual.items())[:most])
        more = f"; and {len(usual) - most} more" if len(usual) > most else ""
        parts.append(f"{lead}: {named}{more}.")
        beside = [(str(e.get("label", "")).strip() or "a release", _day(e), how) for e in events
                  if (how := holiday_caution(e)[1])]
        if beside:
            named = "; ".join(f"{label} ({day}, {how})" for label, day, how in beside[:most])
            more = f"; and {len(beside) - most} more" if len(beside) > most else ""
            parts.append(f"Of those, on or beside a US public holiday, so the day may move: {named}{more}.")
    said = " ".join(str(doc.get("note", "")).split())
    if said:
        parts.append(said if said.endswith(".") else said + ".")
    return " ".join(parts)


def _some(days: list[str], most: int = 4) -> str:
    """The first days of one report, and how many more there are."""
    return ", ".join(days[:most]) + (f" and {len(days) - most} more" if len(days) > most else "")


def _day(event: dict) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(event.get("date", ""))[:10])
    except ValueError:
        return None


def next_for(series_ids, events: list, today: dt.date) -> list[tuple[str, dt.date, list[str]]]:
    """(the report's label, the day of its next release, the series it updates), earliest first. A release of
    today counts: at the time of asking it may not be out."""
    return [(label, day, ids) for label, day, ids, _ in _next(series_ids, events, today)]


def _next(series_ids, events: list, today: dt.date) -> list[tuple[str, dt.date, list[str], dict]]:
    """next_for, with the calendar's own event as a fourth part: it says where the day comes from."""
    found: dict[str, tuple[dt.date, list[str], dict]] = {}
    for sid in dict.fromkeys(series_ids):
        rule = next((label for ids, label in RULES if ids.match(sid)), None)
        if rule is None:
            continue
        coming = sorted((d, str(e.get("label")), i) for i, e in enumerate(events) if isinstance(e, dict)
                        and rule.search(str(e.get("label", ""))) and (d := _day(e)) is not None and d >= today)
        if coming:
            day, label, i = coming[0]
            found.setdefault(label, (day, [], events[i]))[1].append(sid)
    return sorted(((label, day, ids, event) for label, (day, ids, event) in found.items()), key=lambda x: (x[1], x[0]))


# The reports whose figures are dated by the week ending on the Friday before the release, by the calendar's label.
_WEEK_TO_FRIDAY = (re.compile(r"Weekly Petroleum Status", re.I), re.compile(r"Weekly Natural Gas Storage", re.I))
BEHIND_AT_MOST = 28   # days; a series further behind than this has ended or is broken, and another caveat says that


def _friday_before(day: dt.date) -> dt.date:
    """The last Friday strictly before `day`: the week a report released on `day` carries."""
    return day - dt.timedelta(days=(day.weekday() - 4) % 7 or 7)


def not_in_yet(source: DataSource, label: str, day: dt.date, ids: list[str]) -> tuple[dt.date, dt.date] | None:
    """(the week the figures end with, the week of the newest report that is out by the calendar), when the first is
    older than the second; else None.

    `day` is the report's NEXT release on the calendar. That release will carry the week to the Friday before it,
    so the report for the week before that one has been released. The newest of the series decides: one series
    that has the week shows the lake has the report. A series that cannot be read, or holds nothing within
    BEHIND_AT_MOST days of that week, says nothing.
    """
    if not any(rule.search(label) for rule in _WEEK_TO_FRIDAY):
        return None
    out = _friday_before(day) - dt.timedelta(days=7)
    ends = []
    for sid in ids:
        try:
            rows = source.history(sid, out - dt.timedelta(days=BEHIND_AT_MOST))
        except ServerError:
            continue
        if rows:
            ends.append(rows[-1][0])
    if not ends or max(ends) >= out:
        return None
    return max(ends), out


def line(source: DataSource, series_ids) -> str:
    """The caveat line for an answer that used `series_ids`; "" when no scheduled report on the calendar updates
    any of them, or the calendar cannot be read. It names each report and its day. Until 28 Dec 2026 it also listed
    the series each report updates ("(updates PET.WCESTUS1.W, PET.WCRFPUS2.W, ... and 13 more)"): in a paid check of
    thirty answers the line stood under twelve at 39 words each, most of them series IDs the tables under the answer
    already show."""
    if not any(ids.match(sid) for sid in series_ids for ids, _ in RULES):
        return ""   # nothing to look up: no request is sent
    try:
        doc = source.action("upcoming_events", {"days": HORIZON_DAYS})
        events = doc.get("events") or [] if isinstance(doc, dict) else []
    except ServerError:
        return ""
    parts, own, late = [], 0, []
    for label, day, ids, event in _next(series_ids, events, clock.today()):
        behind = not_in_yet(source, label, day, ids)
        if behind is not None:
            late.append(f"{label} for the week to {behind[1]} (the figures here end with the week to {behind[0]})")
        if from_publisher(event):
            # the publisher's own day: a holiday has already moved it, so no warning; why it is that day, if said
            own += 1
            why = " ".join(str(event.get("note", "")).split())
            when = f"on {day}" + (f" ({why})" if _ABOUT_THE_DAY.search(why) else "")
            parts.append(f"{label}, {when}")
            continue
        usual = ", its usual day" if "basis" in event else ""   # the server itself says it is not from a schedule
        hit = holiday_in_the_way(day)
        if hit is None:
            when = f"on {day}{usual}"
        elif hit[0] == day:
            when = f"listed for {day}{usual}, which is {hit[1]}, a US public holiday: expect another day"
        elif hit[0] > day:
            when = f"listed for {day}{usual}, the day before {hit[1]} ({hit[0]}), a US public holiday: the day may move"
        else:
            when = f"listed for {day}{usual}, in the week of {hit[1]} ({hit[0]}), a US public holiday: the day may move"
        parts.append(f"{label}, {when}")
    if not parts:
        return ""
    closing = NOTE if not own else NOTE_PUBLISHERS if own == len(parts) else NOTE_MIXED
    said = f"Next scheduled release: {'; '.join(parts)}. {closing}"
    if late:
        said += " By this calendar already released and not in these figures yet: " + "; ".join(late) + "."
    return said
