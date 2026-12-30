"""Readings the EnergyScope server computes.

Every tool here sends one request to one of the server's own actions (the computations the Excel add-in's
ES.Percentile, ES.Seasonal, ES.Stats, ES.Brief ... and the MCP server call) and turns the answer into a
Reading. Nothing is computed here: the server's numbers are copied in, renamed only where a name says what a
number is. So a question gets the same number from The Librarian, from Excel and from an MCP client.

The request is kept on the reading (`Reading.request`: the tool, the action and the body sent). Two things
use it: `rebuild` sends it again, which is how the independent check recomputes a server reading, and the
Excel sheet calls the add-in function that sends the same request.

What the check proves for these readings: the numbers shown are the server's answer to that request, copied
unchanged, and the server gives the same answer when asked again. It does not recompute the statistics a
second way; for percentile and the window statistics the Excel sheet does that, from the series' values.
"""

from __future__ import annotations

import datetime as dt
import math
import re

from . import clock, contradictions, prose, readings, releases, sources
from .models import Reading
from .periods import all_quarterly, as_quarters, period_label, quarter_label
from .sources import DataSource, ServerError, parse_period

# No cap on values: a cap cut in insertion order dropped 8 of a report's 20 rows, and the brief's own sentences
# about them were then refused (the adversary, 21 Nov 2026). Long lists are bounded where they are read (MAX_LINES).
MAX_CONTEXT = 2400       # characters of code-written text per reading
# The signals reading has more room: its text is the firing signals, the firing contradictions and, since 21 Dec
# 2026, what was not evaluated by name. On the frozen day (14 signals firing) the first two alone were 2,400.
# 3,200 until 22 Dec 2026; 250 more since the text points to the table under a firing contradiction, so that the
# line takes no signal's sentence (on the frozen day the text is 3,188 characters with it).
# 5,400 since 27 Dec 2026. On that day five contradictions fired, three of them with the long sentences of the
# server's newer rules, and 23 signals: at 3,450 the contradictions took all of it, two of them kept only their
# name, EVERY single signal was a name only and nine were not even named ("and 9 more"). The contradictions come
# first by design, so room for them is room taken from the signals. With 5,400, and the server's count sentence
# left out of each narrative (contradictions.without_record), that day has all five whole, and of the 23 signals
# seven whole (legs of what fires, which go first when not all fit: see _signals) and sixteen by name (5,373
# characters).
SIGNALS_MAX_CONTEXT = 5400
# A standing report's text: the positioning report names the eight rows whose change is measured against an earlier
# report, and since 25 Dec 2026 says what its table could test and how a ranked position is ranked. On that day it
# was 2,561 characters, and the cut at 2,400 took the closing line that says what the row values are. Since 29 Dec
# 2026 it also gives each row's own report when a section's rows differ (idea 506), about 250 characters more.
REPORT_MAX_CONTEXT = 3100
MAX_LINES = 12           # list items (breakpoints, outliers, events, signals) written into the context


def _iso(text: str) -> str:
    """Server periods arrive as 20261117; the answer writes dates as 2026-11-17 (the prose rules require it)."""
    return re.sub(r"\b(19|20)(\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\b", r"\1\2-\3-\4", str(text))


def _num(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v) if math.isfinite(v) else None


def flatten(doc: dict, skip: tuple[str, ...] = (), depth: int = 2, prefix: str = "") -> dict[str, float]:
    """Every finite number in the answer, nested names joined with '.', in the server's order."""
    out: dict[str, float] = {}
    for k, v in doc.items():
        if k in skip or k in ("rows", "server_version", "matrix"):
            continue
        name = f"{prefix}{k}"
        n = _num(v)
        if n is not None:
            out[name] = n
        elif isinstance(v, dict) and depth > 0:
            out.update(flatten(v, skip, depth - 1, name + "."))
    return out


def list_values(doc: dict, *names: str, most: int = MAX_LINES) -> dict[str, float]:
    """The numbers of list items (breaks, segments, outliers, episodes) as values named list.n.field, counted from
    1. In the context alone a number can be quoted only exactly as written; as a value it may be rounded."""
    out: dict[str, float] = {}
    for name in names:
        for i, item in enumerate((doc.get(name) or [])[:most], 1):
            if isinstance(item, dict):
                for k, v in item.items():
                    n = _num(v)
                    if n is not None and k != "index":
                        out[f"{name}.{i}.{k}"] = n
    return out


def _period(doc: dict, *fields: str) -> dt.date:
    for f in fields:
        v = doc.get(f)
        if v:
            try:
                return parse_period(str(v))
            except ValueError:
                continue
    return clock.today()


_DATEISH = re.compile(r"period|date|start|end|first|last|peak|trough", re.I)


def _item(x) -> str:
    """One list item as a line: its scalar fields; a field named as a date (period, start, trough ...) written
    YYYY-MM-DD. Only those: any eight-digit number with a valid month and day would otherwise become a date
    ("generation 20111225.0 MWh", the adversary, 21 Nov 2026)."""
    if isinstance(x, dict):
        parts = []
        for k, v in x.items():
            if isinstance(v, (dict, list)) or v is None or k in ("date_short", "index"):
                continue
            shown = _iso(v) if isinstance(v, str) and _DATEISH.search(k) else (round(v, 6) if isinstance(v, float) else v)
            parts.append(f"{k} {shown}")
        return ", ".join(parts)
    return str(x)


def _lines(label: str, items, most: int = MAX_LINES) -> str:
    if not items:
        return ""
    shown = [_item(x) for x in items[:most]]
    more = f" (and {len(items) - most} more)" if len(items) > most else ""
    return f"{label}: " + "; ".join(shown) + more + "."


def _clip(text: str, most: int = MAX_CONTEXT) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[:max(most, 0)].rsplit(" ", 1)[0] + " ..."


def _last_date(source: DataSource, ids: list[str]) -> dt.date:
    """The last date every one of these series has a value by (the earliest of their last dates). A request ends
    there, not today: ended today, it would take in values published later with dates before today (EIA spot is
    about a week behind), and the reading, its stored request and its Excel tab would move (the adversary)."""
    today, last = clock.today(), []
    for sid in ids:
        hist = source.history(sid, start=today - dt.timedelta(days=800))
        if hist:
            last.append(hist[-1][0])
    return min(last) if last and len(last) == len(ids) else today


# A nearby-month series is as old as its archive: NYMEX.WTI.M1.D begins on 2026-10-21. The same market's continuous
# front month holds the years. Asked for "the correlation of oil and equities" the live model took the benchmark
# list's front month, and the answer was "the rolling correlation could not be computed" (the adviser's answer
# review, question 050, 27 Dec 2026); a percentile "of three years" over nine weeks is the same fault, answered.
# A window tool refuses such a series and names the one with the history, when the lake holds it. The two are not
# the same price on every day (Yahoo's continuous contract rolls before expiry), so the reading that follows is of
# the series it names and not of the nearby month.
LONGER_HISTORY = {"NYMEX.WTI.M1.D": "NYMEX.WTI.FRONT.D"}
SHORT_BY_DAYS = 45   # a series that begins this far inside the window asked for has a shorter history


def _first_date(source: DataSource, series_id: str, start: dt.date) -> dt.date | None:
    hist = source.history(series_id, start=start)
    return hist[0][0] if hist else None


def _has_the_history(source: DataSource, ids: list[str], start: dt.date, years: int) -> None:
    """Refuse a window on a series whose history is shorter than the window when another series of the same
    market has it (LONGER_HISTORY) and the source holds that one."""
    for sid in ids:
        other = LONGER_HISTORY.get(sid)
        if not other or other in ids or source.meta(other) is None:
            continue
        first, theirs = _first_date(source, sid, start), _first_date(source, other, start)
        if first is None or theirs is None or first <= start + dt.timedelta(days=SHORT_BY_DAYS):
            continue
        if theirs > first - dt.timedelta(days=SHORT_BY_DAYS):
            continue    # the other series is no longer: nothing to send the model to
        raise ServerError(f"{sid} begins on {first}: a window of {years} years would hold only the "
                          f"{(clock.today() - first).days} days since then. {other} is the same market's continuous "
                          f"front-month price and has the whole window: ask again with {other}.")


def _ended(source: DataSource, ids: list[str], years: int, send_on: bool = True) -> tuple[str, str]:
    """A window of `years` ending on the series' last common date (see `_last_date`); the start counts back from
    today, as it always has, so the window holds at least `years` years of the series. A series that has too
    little history for the window, where another has it, is refused here (`_has_the_history`): every window tool
    comes through this function, and a stored request that is built again does not. Not (`send_on` False) for a
    spread of two series, which must be like for like: a continuous series is refused there beside a nearby month
    (readings.pairing_note), so the model would be sent from one refusal to the other."""
    start, _ = _window(years)
    if send_on:
        _has_the_history(source, ids, dt.date.fromisoformat(start), years)
    return start, _last_date(source, ids).isoformat()


def _shorter(source: DataSource, ids: list[str], body: dict, years: int) -> str:
    """The caveat a window reading owes when its data begin well inside the window asked for: "last 3 years" of
    a pair whose front months begin on 2 November is 15 observations (the adversary, 21 Nov 2026, finding 16). The
    percentile reading had it already; every window tool now does. Code writes it; it goes to the caveats."""
    try:
        start = dt.date.fromisoformat(body["start"])
    except (KeyError, ValueError):
        return ""
    firsts = []
    for sid in ids:
        hist = source.history(sid, start=start)
        if not hist:
            return ""
        firsts.append(hist[0][0])
    first = max(firsts)
    if first <= start + dt.timedelta(days=SHORT_BY_DAYS):
        return ""
    which = ids[firsts.index(first)]
    return readings.shorter_text(which, first, dt.date.fromisoformat(body.get("end", str(clock.today()))), years, "these figures")


def _window(years: int) -> tuple[str, str]:
    """A window of `years` ending today, both ends fixed in the request so it can be sent again (and so the
    Excel sheet fixes the same dates)."""
    today = clock.today()
    return (today - dt.timedelta(days=round(365.25 * years))).isoformat(), today.isoformat()


def _name(source: DataSource, sid: str) -> tuple[str, str]:
    hit = source.meta(sid)
    if hit is None:
        raise ServerError(f"Unknown series_id {sid!r}. Use search_series to find a valid ID.")
    return hit.name, hit.units


# Values with no unit: scores, tests, correlations, z-scores, factors. Matched on the last part of a value's name.
_UNITLESS = re.compile(r"(?:^|[._])(?:z|zscore|z_score|z_of_latest|level_z|move_z|move_zscore|trough_zscore|threshold_z|"
                       r"skewness|kurtosis|lambda|iterations|seasonal|resid|score|statistic|p_value|aic|acf|pacf|q_stat|"
                       r"gsadf|cv_\d+|bsadf|peak_bsadf|\w*correlation|rolling_vol|garch_vol|return|avg_daily_return|"
                       r"volatility|annualised_factor|confidence_band|range_position|significance|confidence|"
                       r"critical_values\.\S+)$")


def units_of(values: dict[str, float], unit: str | None, unitless_all: bool = False) -> dict[str, str]:
    """The unit of each value: '1' for a value that has none, the series' unit for the rest. Percents and counts
    are recognised by their names (prose._kind) and need no entry."""
    from .prose import _kind
    out = {}
    for k in values:
        if _kind(k) != "amount":
            continue
        if unitless_all or _UNITLESS.search(k):
            out[k] = "1"
        elif unit:
            out[k] = unit
    return out


def _reading(tool: str, action: str, body: dict, key: str, title: str, period: dt.date, units: str,
             series_ids: list[str], values: dict[str, float], context: str = "", note: str = "",
             counter: str = "", hypothetical: bool = False, value_units: dict[str, str] | None = None,
             most: int = MAX_CONTEXT) -> Reading:
    # A reading whose history is shorter than the window asked for says the span it has in its title too: "the
    # spread against its own history, last 3 years" stood over a rank taken on 388 days, and the answer wrote
    # "its three-year norm" (the adviser's question 043, 27 Dec 2026; readings.percentile's title said it already).
    # With a comma and "not": a sentence that repeats the title is then one sentence, and one that denies the years.
    short = prose.SHORTER.search(counter)
    if short:
        # and its text gives the window the figures are over, not the one asked for: "Window 2023-12-27 to 2026-12-24"
        # over a series that begins on 2025-12-01 let "its history since 2023-12-27" pass (the reviewer, 27 Dec 2026)
        if body.get("start") and context.startswith(f"Window {body['start']} to "):
            context = f"Window {short['first']} to " + context[len(f"Window {body['start']} to "):]
        title = title.replace(f"last {short['years']} years",
                              f"since {short['first']} ({short['days']} days, not the {short['years']} years asked for)")
    if all_quarterly(series_ids):
        # a-quarter-is-a-quarter-2026-12-21 (the tester's review of 75d0837): the period of a quarterly reading is
        # the quarter's first day, and written as a date it is a day on which nothing happened. Its text writes
        # quarters, and its note says which quarter the latest value is, so the answer can too.
        context, counter = as_quarters(context), as_quarters(counter)
        # "the latest period SHOWN": a forecast table runs further than is shown (OPEC's and the IEA's, to 2027Q4 on
        # 23 Dec 2026), and "the latest period is 2026Q4" was repeated by an answer as a fact about the table. How far
        # the table runs, and that a quarter still running is an estimate, is said by a caveat (readings.estimates).
        note = f"Quarterly series: the latest period shown is {quarter_label(period)}." + (" " + as_quarters(note) if note else "")
    return Reading(key=key, title=title, period=period, units=units, series_ids=series_ids, values=values,
                   context=_clip(context, most), note=note, counter=counter, hypothetical=hypothetical,
                   request={"tool": tool, "action": action, "body": body},
                   value_units=value_units if value_units is not None else {})


def _flatten_last_row(doc):
    rows = doc.get("rows") or []
    return {f"latest.{k}": float(v) for k, v in (rows[-1].items() if rows and isinstance(rows[-1], dict) else [])
            if _num(v) is not None}


# ---- one series, one window -------------------------------------------------------------------------------

def percentile(source: DataSource, series_id: str, years: int = 3) -> Reading:
    """ES.Percentile: where the latest value ranks in its own window."""
    if not 1 <= years <= 10:
        raise ServerError("years must be 1 to 10")
    _name(source, series_id)
    start, end = _ended(source, [series_id], years)
    body = {"series": series_id, "start": start, "end": end}
    return _percentile(source, body, years)


def _percentile(source, body, years):
    name, units = _name(source, body["series"])
    doc = source.action("percentile", body)
    values = flatten(doc, skip=("series_id",))
    values["years"] = float(years)
    first = _iso(doc.get("first_period", ""))
    ctx = (f"Ranked against {int(values.get('observations', 0))} values from {first} to {_iso(doc.get('last_period', ''))}. "
           "percentile 0 = lowest of the window, 100 = highest; zscore = standard deviations from the window's mean.")
    # How long the level has been unusual and when it was last so: not a statistic the server has. Written here
    # over the same window, as the Librarian's own percentile wrote it before 21 Nov 2026 ("is tanker freight
    # unusually high, and when was it last this high?" lost its second half when the server's reading replaced it).
    end = min(dt.date.fromisoformat(body["end"]), _period(doc, "target_period", "last_period"))
    hist = [(d, v) for d, v in source.history(body["series"], start=dt.date.fromisoformat(body["start"])) if d <= end]
    if len(hist) >= 20:
        extra, sentence = readings.spell(hist)
        values.update(extra)
        ctx += " " + sentence
    short = ""
    try:
        if parse_period(first) > dt.date.fromisoformat(body["start"]) + dt.timedelta(days=SHORT_BY_DAYS):
            short = readings.shorter_text(body["series"], parse_period(first), end, years, "its percentile and statistics")
    except ValueError:
        pass
    return _reading("percentile", "percentile", body, f"percentile:{body['series']}:{years}",
                    f"{name}: latest against its last {years} years", _period(doc, "target_period", "last_period"),
                    units, [body["series"]], values, ctx, "percentile 0 = lowest of the window, 100 = highest", short,
                    value_units=units_of(values, units))


def seasonal(source: DataSource, series_id: str, years: int = 5) -> Reading:
    """ES.Seasonal: the latest value against the same week (weekly) or month (monthly) of earlier years."""
    if not 2 <= years <= 10:
        raise ServerError("years must be 2 to 10")
    # `end` pins the comparison to a day, so it can be asked again (the server reads `end`; it ignores `as_of`).
    # ES.Seasonal has no end argument: its Excel tab follows the latest value (the tab says so).
    _name(source, series_id)
    return _seasonal(source, {"series": series_id, "lookback_years": years,
                              "end": _last_date(source, [series_id]).isoformat()})


def _seasonal(source, body):
    name, units = _name(source, body["series"])
    doc = source.action("seasonal", body)
    values = flatten(doc, skip=("series_id", "history_by_year"))
    hist = doc.get("history_by_year") or {}
    for year, v in hist.items():
        if _num(v) is not None:
            values[f"value_in_{year}"] = float(v)
    cur, lo, hi = values.get("current_value"), values.get("seasonal_min"), values.get("seasonal_max")
    note = ("above the range" if cur is not None and hi is not None and cur > hi else
            "below the range" if cur is not None and lo is not None and cur < lo else "inside the range")
    # How far the latest value is from the lowest and the highest of those years, by code: "inside the range" said
    # nothing of a storage level 1.08 points above the lowest of five years (the adviser's read of question 076,
    # 30 Dec 2026). Positive: above the lowest, below the highest.
    if cur is not None and lo is not None and hi is not None:
        values["above_seasonal_min"], values["below_seasonal_max"] = round(cur - lo, 6), round(hi - cur, 6)
    ctx = (f"Same {doc.get('seasonal_key', '').split('=')[0] or 'time of year'} ({doc.get('seasonal_key', '')}) in each of "
           f"{int(values.get('years_of_history', 0))} earlier years: "
           + ", ".join(f"{y} {v:,.6g}" for y, v in hist.items() if _num(v) is not None)
           + f". The latest value is {note} of those years"
           + (f": {values['above_seasonal_min']:,.6g} above their lowest ({lo:,.6g}) and {values['below_seasonal_max']:,.6g} below their "
              f"highest ({hi:,.6g}) (above_seasonal_min, below_seasonal_max; a negative figure is the other side of that end)"
              if "above_seasonal_min" in values else "")
           + f". The {int(values.get('years_of_history', 0))} years are the comparison asked for, not the length of the data. "
           "delta_vs_avg = latest minus the average; pct_vs_avg = that difference in percent of the average.")
    years = int(body["lookback_years"])
    return _reading("seasonal", "seasonal", body, f"seasonal:{body['series']}:{years}",
                    f"{name}: latest against the same time of year, previous {years} years",
                    _period(doc, "current_period"), units, [body["series"]], values, ctx, note,
                    value_units=units_of(values, units))


def _series_window(tool: str, action: str, title: str, extra: dict | None = None, skip=("series_id",), units=None,
                   context=None, period=("last_date", "last_period", "current_period"), last_row: bool = False,
                   lists: tuple[str, ...] = (), percent_of: tuple[str, ...] = (), unitless: bool = False, more=None):
    """A builder for an action that takes one series and a window: stats, volatility, returns, ...
    `more(source, body, doc, values)` returns values worked out here from the server's answer and a note that says
    what the reading's figures are."""

    def build(source: DataSource, series_id: str, years: int = 3, **params) -> Reading:
        if not 1 <= years <= 20:
            raise ServerError("years must be 1 to 20")
        _name(source, series_id)
        start, end = _ended(source, [series_id], years)
        body = {"series": series_id, "start": start, "end": end, **(extra or {}), **params}
        return build.rebuild(source, body, years)

    def rebuild_series(source: DataSource, body: dict, years: int) -> Reading:
        name, u = _name(source, body["series"])
        doc = source.action(action, body)
        values = flatten(doc, skip=skip)
        if last_row:   # the numbers of these actions are in the last row of a table
            values.update(_flatten_last_row(doc))
        values.update(list_values(doc, *lists))
        for k in [k for k in values if k.endswith(percent_of)] if percent_of else []:
            values[k + "_pct"] = round(values[k] * 100, 6)   # the model may not convert: code gives the percent
        values["years"] = float(years)
        note = ""
        if more:
            worked, note = more(source, body, doc, values)
            values.update(worked)
        ctx = context(doc) if context else ""
        ctx = (f"Window {body['start']} to {body['end']}. " + ctx).strip()
        params = ":".join(str(body[k]) for k in sorted(body) if k not in ("series", "start", "end"))
        key = f"{tool}:{body['series']}:{years}" + (f":{params}" if params else "")
        p = _period(doc, *period) if any(doc.get(f) for f in period) else _last_row_period(doc, body)
        return _reading(tool, action, body, key, f"{name}: {title}, last {years} years", p,
                        units(u) if callable(units) else (units or u), [body["series"]], values, ctx, note=note,
                        counter=_shorter(source, [body["series"]], body, years),
                        value_units=units_of(values, u, unitless_all=unitless))

    build.rebuild = rebuild_series
    return build


def _last_row_period(doc: dict, body: dict) -> dt.date:
    """The date of the last row the server used, or the window's end when the answer has no rows."""
    rows = doc.get("rows") or []
    if rows and isinstance(rows[-1], dict) and rows[-1].get("period"):
        try:
            return parse_period(str(rows[-1]["period"]))
        except ValueError:
            pass
    return min(clock.today(), dt.date.fromisoformat(body["end"]))


def _ctx_returns(doc):
    s = doc.get("summary") or {}
    return (f"Largest fall from a peak: from {_iso(s.get('max_drawdown_peak', ''))} to {_iso(s.get('max_drawdown_trough', ''))}. "
            "total_return_pct is the change over the window in percent; volatility is of the period-to-period returns.")


def _ctx_breakpoints(doc):
    return (_lines("Breaks at", doc.get("breakpoints") or []) + " "
            + _lines("Segments", doc.get("segments") or []))


# The server's mean_before and mean_after of a break are the averages of this many observations on each side of it
# (Flight analytics.py: vals[b - 10:b] and vals[b:b + 10]). Nothing in its answer says so.
BREAK_NEIGHBOURS = 10


def _plain(x: float) -> str:
    """A value in a note: every digit that matters, thousands apart, never an exponent (":g" wrote 1.61234e+06 for
    a stock level: the tester, 22 Dec 2026)."""
    # two decimals lose a small value altogether: 0.0041 (a price in EUR per kWh) came out as "0" (the tester)
    text = f"{x:,.2f}" if abs(x) >= 1000 else f"{x:.4f}" if abs(x) >= 1 else f"{x:.6f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _more_breakpoints(source: DataSource, body: dict, doc: dict, values: dict) -> tuple[dict[str, float], str]:
    """What the breaks reading did not say, and a live answer got wrong for it (the adviser's 52 public questions
    and the tester's check of them, 22 Dec 2026). "The latest 2026-12-15 value is 88.80 dollars per barrel" was the
    MEAN of the last stretch between breaks; WTI was 77.73 that day, and nothing in the reading held the latest price
    or said what a segment's mean is. And the "levels" before and after a break were the averages of ten
    observations on each side: 72.05 to 68.73 for a break between stretches that averaged 76.24 and 63.78.

    So the reading now carries the latest value, and for each break how far the level moved between the stretch
    before it and the stretch after it, and its note says what each figure is."""
    out: dict[str, float] = {}
    k = 1
    while f"breakpoints.{k}.shift" in values or f"breakpoints.{k}.mean_before" in values:
        before, after = values.get(f"segments.{k}.mean"), values.get(f"segments.{k + 1}.mean")
        if before is not None and after is not None:
            out[f"breakpoints.{k}.level_change"] = round(after - before, 6)
        k += 1
    end = dt.date.fromisoformat(body["end"])
    last = [(d, v) for d, v in source.history(body["series"], start=end - dt.timedelta(days=30)) if d <= end][-1:]
    if last:
        out["latest"] = last[0][1]
    note = ("How to read it. A segment is the stretch between two breaks, and segments.N.mean is the average over that "
            "whole stretch: it is not the value on any day, and the last segment's mean is not the latest value."
            + (f" The latest value is {_plain(last[0][1])}, on {last[0][0]} (latest)." if last else "")
            + f" For each break, mean_before and mean_after are the averages of the {BREAK_NEIGHBOURS} observations just "
            f"before it and the {BREAK_NEIGHBOURS} from it on, so shift is the jump at the break itself. level_change is "
            "the average of the stretch after the break minus the average of the stretch before it: how far the level "
            "moved from one stretch to the next.")
    return out, note


def _ctx_outliers(doc):
    return _lines("Outliers", doc.get("outliers") or [])


def _ctx_unit_root(doc):
    return f"Consensus of the tests: {doc.get('consensus', '')}. Each test's p_value is under its name."


def _ctx_acf(doc):
    rows = doc.get("rows") or []
    return _lines("Autocorrelation by lag", rows, 11) + f" Values outside plus or minus {doc.get('confidence_band', '')} are significant."


def _ctx_bubble(doc):
    return (f"Explosive episode found: {'yes' if doc.get('bubble_detected') else 'no'} (gsadf against cv_95). "
            + _lines("Episodes", doc.get("episodes") or []))


def _ctx_latest_row(doc):
    rows = doc.get("rows") or []
    return ("Latest row: " + _item(rows[-1]) + ".") if rows else ""


def _more_volatility(source: DataSource, body: dict, doc: dict, values: dict) -> tuple[dict[str, float], str]:
    """Where the latest rolling volatility stands among the rolling volatilities of its own window, by code from
    the rows the server sends. A volatility reading had the latest level and nothing beside it: "38.93% annualised"
    with a caveat that its own history "was not run", in two of the adviser's reviewed answers (054 and 051, 28 Dec
    2026). The rank counts the window's other values that are lower: 0 for the lowest of the window, 100 for the
    highest."""
    rolled = [float(r["rolling_vol"]) for r in (doc.get("rows") or [])
              if isinstance(r, dict) and isinstance(r.get("rolling_vol"), (int, float))]
    if len(rolled) < VOLATILITY_HISTORY_MIN:
        return {}, ""
    latest, rest = rolled[-1], sorted(rolled)
    rank = round(sum(v < latest for v in rolled) / (len(rolled) - 1) * 100, 6)
    mid = len(rest) // 2
    median = rest[mid] if len(rest) % 2 else (rest[mid - 1] + rest[mid]) / 2
    out = {"history.percentile": rank, "history.low_pct": round(rest[0] * 100, 6), "history.median_pct": round(median * 100, 6),
           "history.high_pct": round(rest[-1] * 100, 6), "history.observations": float(len(rolled))}
    note = (f"Against its own window: the latest rolling volatility is higher than {rank:.1f}% of the other rolling "
            f"values of the window (history.percentile; 0 = the lowest, 100 = the highest; {len(rolled):,} observations with "
            f"it: history.observations), which run from {out['history.low_pct']:.2f}% to {out['history.high_pct']:.2f}% with a median of "
            f"{out['history.median_pct']:.2f}% (history.low_pct, history.high_pct, history.median_pct).")
    return out, note


VOLATILITY_HISTORY_MIN = 60   # rolling values a window must hold before the latest is ranked among them

stats = _series_window("stats", "stats", "descriptive statistics", period=("last_date",))
volatility = _series_window("volatility", "volatility", "volatility (annualised, rolling and GARCH(1,1))",
                            units=lambda u: "annualised, as a fraction (the _pct values: the same in percent)",
                            context=_ctx_latest_row, last_row=True, percent_of=("rolling_vol", "garch_vol"), unitless=True,
                            more=_more_volatility)


def volatility_for_model(reading: Reading) -> Reading:
    """The volatility reading as the model is handed it: without the last day's return. The server gives that return
    as a fraction (-0.018609) and the live model wrote it as a percent ("-1.86%") on three volatility answers of
    three (19 Dec 2026), which is refused as a conversion; sent back, it wrote the volatility itself as a fraction
    for the reader. Giving the percent as a value was tried the same day and taken out on review: it is a log
    return, not the day's price change (-1.84% that day), and a new move among the values lets a wrong direction
    word through on any other change of its size. The question is about volatility: the day's return stays in the
    reader's reading and is not shown to the model."""
    values = {k: v for k, v in reading.values.items() if k != "latest.return"}
    units = {k: u for k, u in reading.value_units.items() if k != "latest.return"}
    return reading.model_copy(update={"values": values, "value_units": units,
                                      "context": re.sub(r"(?<=[:,] )return [^,]+, ", "", reading.context)})
returns = _series_window("returns", "returns", "returns and drawdown", units=lambda u: "percent", context=_ctx_returns,
                         unitless=True)
breakpoints = _series_window("breakpoints", "breakpoints", "structural breaks", context=_ctx_breakpoints,
                             lists=("breakpoints", "segments"), more=_more_breakpoints)
outliers = _series_window("outliers", "outliers", "outliers", context=_ctx_outliers, lists=("outliers",))
unit_root = _series_window("unit_root", "unit_root", "unit-root tests", extra={"test": "all"},
                           units=lambda u: "test statistics", context=_ctx_unit_root, unitless=True)
acf = _series_window("acf", "acf", "autocorrelation", units=lambda u: "correlation coefficient", context=_ctx_acf,
                     unitless=True)
bubble_test = _series_window("bubble_test", "bubble_test", "test for explosive (bubble) behaviour",
                             units=lambda u: "test statistics", context=_ctx_bubble, lists=("episodes",), unitless=True)
seasonality = _series_window("seasonality", "seasonality", "seasonal decomposition (trend, seasonal, residual)",
                             context=_ctx_latest_row, last_row=True)
hp_filter = _series_window("hp_filter", "hp_filter", "trend and cycle (Hodrick-Prescott filter)", context=_ctx_latest_row,
                           last_row=True)


# ---- two or more series -----------------------------------------------------------------------------------

def _like_for_like(source: DataSource, a: str, b: str) -> str:
    """get_spread's rule, for any tool that subtracts one series from another: refuse unlike units, unlike kinds
    (readings.pairing_note) and unlike rhythms (readings.frequency_note); otherwise the note to carry, if any.
    Until 21 Nov 2026 get_spread_stats asked none of it and gave WTI M1 minus RBOB M1 as "81.59 USD/bbl" (dollars
    a barrel minus dollars a gallon) with a percentile (the adversary)."""
    from .prose import unit_key
    ua, ub = source.meta(a), source.meta(b)
    if ua is None or ub is None:
        raise ServerError(f"Unknown series_id {a if ua is None else b!r}. Use search_series to find a valid ID.")
    if unit_key(ua.units) != unit_key(ub.units):
        raise ServerError(f"Units differ ({ua.units!r} vs {ub.units!r}): no spread. Report the two series separately.")
    why, usable = readings.pairing_note(a, b)
    if not usable:
        raise ServerError(why)
    freq = readings.frequency_note(source, a, b)
    if freq:
        raise ServerError(freq)
    return why


def _pair(tool: str, action: str, title: str, units: str | None = None, context=None, like_for_like: bool = False):
    def build(source: DataSource, series_a: str, series_b: str, years: int = 3, **params) -> Reading:
        if not 1 <= years <= 20:
            raise ServerError("years must be 1 to 20")
        _name(source, series_a), _name(source, series_b)
        start, end = _ended(source, [series_a, series_b], years, send_on=not like_for_like)
        return rebuild_pair(source, {"series_a": series_a, "series_b": series_b, "start": start, "end": end, **params}, years)

    def rebuild_pair(source, body, years):
        (na, ua), (nb, _) = _name(source, body["series_a"]), _name(source, body["series_b"])
        note = _like_for_like(source, body["series_a"], body["series_b"]) if like_for_like else ""
        doc = source.action(action, body)
        values = flatten(doc, skip=("series_a", "series_b"))
        values["years"] = float(years)
        params = ":".join(str(body[k]) for k in sorted(body) if k not in ("series_a", "series_b", "start", "end"))
        key = f"{tool}:{body['series_a']},{body['series_b']}:{years}" + (f":{params}" if params else "")
        ctx = f"Window {body['start']} to {body['end']}. " + (context(doc) if context else "")
        return _reading(tool, action, body, key, f"{na} and {nb}: {title}, last {years} years",
                        _last_row_period(doc, body), units or ua,
                        [body["series_a"], body["series_b"]], values, ctx,
                        counter=" ".join(x for x in (note, _shorter(source, [body["series_a"], body["series_b"]], body, years)) if x),
                        value_units=units_of(values, ua, unitless_all=units is not None))

    build.rebuild = rebuild_pair
    return build


spread_stats = _pair("spread_stats", "spread", "the spread (first minus second) against its own history", like_for_like=True,
                     context=lambda d: "current_spread = first minus second on the latest common date; half_life is in "
                                       "observations: how fast the spread has returned toward its mean.")
# What the server's two correlation actions measure, in the reading's own text: the LEVELS of the series as they are
# (Flight analytics: no transform before the correlation). "Correlation measures how closely daily moves line up",
# the live model wrote under a WTI and Brent answer (the adviser's review, question 055, 28 Dec 2026): two prices
# that share a trend score high on levels whether or not their daily changes line up.
CORRELATION_OF_LEVELS = ("This is the correlation of the two series' LEVELS over the window, the values as they are, not of "
                         "their day-to-day changes: two prices that trend together score high on it whether or not their "
                         "daily moves line up.")
rolling_correlation = _pair("rolling_correlation", "rolling_correlation", "rolling correlation of the levels",
                            units="correlation coefficient", context=lambda d: (_ctx_latest_row(d) + " " + CORRELATION_OF_LEVELS).strip())


def _many(tool: str, action: str, title: str, units: str, flatten_doc=None, context=None, extra: dict | None = None):
    def build(source: DataSource, series_ids: list[str], years: int = 3, **params) -> Reading:
        if not 2 <= len(series_ids) <= 8:
            raise ServerError("give 2 to 8 series")
        if not 1 <= years <= 20:
            raise ServerError("years must be 1 to 20")
        for s in series_ids:
            _name(source, s)
        start, end = _ended(source, list(series_ids), years)
        return rebuild_many(source, {"series": list(series_ids), "start": start, "end": end, **(extra or {}), **params}, years)

    def rebuild_many(source, body, years):
        names = [_name(source, s)[0] for s in body["series"]]
        doc = source.action(action, body)
        values = flatten_doc(doc) if flatten_doc else flatten(doc, skip=("labels",))
        values["years"] = float(years)
        params = ":".join(str(body[k]) for k in sorted(body) if k not in ("series", "start", "end"))
        key = f"{tool}:{','.join(body['series'])}:{years}" + (f":{params}" if params else "")
        ctx = f"Window {body['start']} to {body['end']}. " + (context(doc) if context else "")
        return _reading(tool, action, body, key, f"{', '.join(names)}: {title}, last {years} years",
                        min(clock.today(), dt.date.fromisoformat(body["end"])), units, list(body["series"]), values, ctx,
                        counter=_shorter(source, list(body["series"]), body, years),
                        value_units=units_of(values, None, unitless_all=True))

    build.rebuild = rebuild_many
    return build


def _corr_values(doc):
    labels, matrix = doc.get("labels") or [], doc.get("matrix") or []
    out = {"observations": float(doc.get("observations", 0))}
    for i, a in enumerate(labels):
        for j, b in enumerate(labels):
            if j > i and i < len(matrix) and j < len(matrix[i]) and _num(matrix[i][j]) is not None:
                out[f"{a} with {b}"] = float(matrix[i][j])
    return out


correlation = _many("correlation", "correlation", "correlation of the levels", "correlation coefficient",
                    flatten_doc=_corr_values,
                    context=lambda d: ("1 = the levels rise and fall together over the window, 0 = unrelated, -1 = opposite. "
                                       + CORRELATION_OF_LEVELS))
cointegration = _many("cointegration", "cointegration", "cointegration test", "test statistics",
                      extra={"method": "engle-granger"},
                      context=lambda d: f"Cointegrated at 5 percent: {'yes' if d.get('cointegrated') else 'no'}.")


def _granger(doc):
    out = flatten(doc, skip=("labels", "irf"))
    return out


var = _many("var", "var", "vector autoregression and Granger causality", "test statistics", flatten_doc=_granger,
            context=lambda d: "A p_value under 0.05 for 'A -> B' means past values of A help predict B (Granger causality).")


def changes(source: DataSource, series_ids: list[str], lookback_days: int = 7) -> Reading:
    """Which of several series moved most, ranked by how unusual the move is for each."""
    if not 2 <= len(series_ids) <= 20:
        raise ServerError("give 2 to 20 series of one frequency")
    return _changes(source, {"series": list(series_ids), "lookback_days": int(lookback_days)})


# a changes reading's value names, and the server's field for each (days_back: how many days before its latest
# value a series' base is, since the server's lookback-is-what-it-says of 21 Dec 2026; absent before it)
CHANGE_FIELDS = {"latest": "current_value", "previous": "prev_value", "change": "abs_change",
                 "pct_change": "pct_change", "move_zscore": "move_zscore", "days_back": "days_back"}


_CUT = re.compile(r"Computed through (\d{4}-\d{2}-\d{2})")
_CUT_SERIES = re.compile(r"(\S+) dropped \d+ trailing rows? \(was through (\d{4}-\d{2}-\d{2})\)")


def alignment_caveat(note: str | None) -> str:
    """The server's alignment note in a reader's words, with dates only. Asked for series that do not end on the
    same day, the changes action cuts them all to their common end and says so in `alignment_note`: funds'
    positions beside weekly stocks were compared to 11 Dec while a report of 16 Dec existed, and the reading gave
    the older change as the latest (the tester, 21 Dec 2026). A note in another form is passed on as it is."""
    if not note:
        return ""
    cut, late = _CUT.search(note), _CUT_SERIES.findall(note)
    if not (cut and late):
        return f"The server's note on this comparison: {note}"
    # 28 Dec 2026, shorter: the later values by their day, the series by what they are when there are more than two
    # (56 words and a row of IDs before). It no longer tells the reader how to ask again: that was a word to the model.
    from .sources import in_words
    by_end: dict[str, list[str]] = {}
    for sid, end in late:
        by_end.setdefault(end, []).append(sid)
    held = "; ".join(f"{' and '.join(ids) if len(ids) <= 2 else in_words(ids)} {'has' if len(ids) == 1 else 'have'} later values, to {end}"
                     for end, ids in sorted(by_end.items()))
    return (f"These series do not end on the same day, so they are compared only up to {cut[1]}: {held}, not in this comparison.")


def _changes(source, body):
    for s in body["series"]:
        _name(source, s)
    doc = source.action("changes", body)
    rows = doc.get("changes") or doc.get("rows") or []
    # A move with too few earlier moves of its own span to be judged by comes back with move_zscore 0, not empty
    # (the server wants 20 of them: flight analytics.MOVE_HISTORY_MIN). A move that is not zero cannot be zero
    # times its own spread, so such a 0 means "not computed": it is left out of the values and of the text, and
    # the text says for which series. Seen 22 Dec 2026 on the second month of the Brent curve, whose history
    # begins on 1 October: "move_zscore 0" read as the most ordinary move there could be.
    unscored = [str(r.get("series_id", "")) for r in rows if isinstance(r, dict) and _num(r.get("move_zscore")) == 0
                and _num(r.get("pct_change")) not in (None, 0.0)]
    rows = [{k: v for k, v in r.items() if not (k == "move_zscore" and r.get("series_id") in unscored)}
            if isinstance(r, dict) else r for r in rows]
    values = {}
    for r in rows[:20]:
        sid = r.get("series_id", "")
        # The server's row names its fields current_value, prev_value and abs_change. Until 21 Dec 2026 this read
        # "latest", "previous" and "change", which the server never sent: a changes reading had the percent change
        # and the z-score as values and no level and no change in the series' own unit (the tester's review).
        for name, field in CHANGE_FIELDS.items():
            got = r.get(field) if r.get(field) is not None else r.get(name)
            if _num(got) is not None:
                values[f"{sid}.{name}"] = float(got)
    vu = {}
    for k in values:
        sid, _, field = k.rpartition(".")
        hit = source.meta(sid)
        if field in ("latest", "previous", "change") and hit:
            vu[k] = hit.units
        elif field == "move_zscore":
            vu[k] = "1"
        elif field == "days_back":
            vu[k] = "days"
    # the units its levels and changes are in, so that a number can be written with its own unit ("fell by 257
    # thousand barrels"): the reading said "as each series" and every unit word was refused
    in_units = sorted({u for k, u in vu.items() if k.rpartition(".")[2] in ("latest", "previous", "change") and u})
    cut = alignment_caveat(doc.get("alignment_note"))
    return _reading("changes", "changes", body, f"changes:{','.join(body['series'])}:{body['lookback_days']}",
                    f"The largest moves over {body['lookback_days']} days, ranked by how unusual each is",
                    clock.today(), "; ".join(in_units) or "as each series", list(body["series"]), values,
                    (cut + " " if cut else "") + _lines("Ranked", rows, 20)
                    + " move_zscore = the size of the move against that series' own earlier moves over the same "
                      "number of days."
                    + (f" No move_zscore for {', '.join(unscored)}: too few earlier moves over that many days to "
                       "judge this one by." if unscored else ""), counter=cut, value_units=vu)


# ---- the server's narrative layer --------------------------------------------------------------------------

PRESETS = {
    "eia_weekly": "US weekly petroleum: stocks, supply, retail and spot prices (the table that went with This Week in Petroleum)",
    "gas_weekly": "US natural gas weekly: storage, prices, rigs (the Natural Gas Weekly Update)",
    "cot_weekly": "Commitments of traders: fund positioning and open interest, CFTC and ICE",
    "rig_count": "Baker Hughes rig counts: US, basins, Canada",
}


def report(source: DataSource, preset: str, as_of: str | None = None) -> Reading:
    """ES.Brief / ES.Report: a standing weekly report, its written brief and the signals it fires."""
    if preset not in PRESETS:
        raise ServerError(f"Unknown report {preset!r}. Choose from: {', '.join(PRESETS)}.")
    body = {"preset": preset}
    if as_of:
        body["as_of"] = as_of
    return _report(source, body)


def _schema(source: DataSource) -> dict:
    """The server's signal catalogue (each signal's metric, operator and thresholds); {} when it cannot be read."""
    try:
        return source.action("derived_signals", {"schema": True}).get("schema") or {}
    except ServerError:
        return {}


def _thresholds(schema: dict, ids) -> dict[str, float]:
    """The numbers a firing signal is compared with (`threshold`, or `low` and `high` for a band), as values named
    <signal>.threshold, so the server's trigger sentence ("... of 0 is below the 20 threshold") can be quoted back."""
    out = {}
    for sid in ids:
        spec = schema.get(sid) or {}
        for k in ("threshold", "low", "high"):
            if _num(spec.get(k)) is not None:
                out[f"{sid}.{k}"] = float(spec[k])
    return out


def _threshold_units(schema: dict, ids) -> dict[str, str]:
    """The unit of each of those numbers: its signal's metric's, as the catalogue label names it (a percentile, a
    z-score, dollars a barrel). A threshold with no unit was matched on its number alone: the 10 of a percentile
    rule passed as "10 million barrels" (the tester's review of 21 Dec 2026)."""
    out = {}
    for sid in ids:
        spec = schema.get(sid) or {}
        unit = metric_unit(spec.get("label") or "")
        if unit:
            out.update({f"{sid}.{k}": unit for k in ("threshold", "low", "high") if _num(spec.get(k)) is not None})
    return out


# plain counts of a signals reading: how many signals, how many contradictions
SIGNAL_COUNTS = ("signals_evaluated", "active_count", "contradiction_count", "contradiction_total",
                 "contradictions_not_evaluated", "signals_in_catalogue", "signals_not_evaluated")


def _report_dates(rows: list[dict]) -> list[tuple[str, str]]:
    """(the sections that share it, in the table's order; the date their rows carry), one pair per date. A standing
    report is a table of rows with dates of their own: on 27 Dec 2026 the petroleum report held stocks and supply
    for the week ending 2026-12-18, retail prices of 2026-12-21 and spot prices of 2026-12-22, its title said
    "as of 2026-12-22", and two live answers dated the week's stocks "as of 2026-12-22" (the adviser's answer
    review, questions 022 and 039). A section whose rows carry several dates gives its first and last."""
    spans: dict[str, list[dt.date]] = {}
    for r in rows:
        try:
            day = parse_period(str(r.get("period") or ""))
        except ValueError:
            continue
        spans.setdefault(str(r.get("section") or "The rows"), []).append(day)
    by_date: dict[str, list[str]] = {}
    for section, days in spans.items():
        when = str(min(days)) if min(days) == max(days) else f"{min(days)} to {max(days)}"
        by_date.setdefault(when, []).append(section)
    return [(_and(sections), when) for when, sections in by_date.items()]   # a section's name as the table writes it


def _row_dates(rows: list[dict]) -> list[tuple[str, str, str]]:
    """(the rows that share them, their report's date, the report their change is measured from), when the rows of one
    section carry different dates; [] otherwise. The positioning report holds the CFTC's markets (report of 2026-12-21,
    change from 2026-12-14) beside ICE's (2026-12-22, from 2026-12-15) in one section, so the section's dates gave
    "2026-12-21 to 2026-12-22" and said nothing, and a live answer put Brent's change on the CFTC's dates (the adviser's
    answer review, question 073, 28 Dec 2026; idea 506)."""
    by_section: dict[str, set[tuple[str, str]]] = {}
    for r in rows:
        by_section.setdefault(str(r.get("section") or ""), set()).add((str(r.get("period") or ""), str(r.get("change_from") or "")))
    if not any(len(d) > 1 for d in by_section.values()):
        return []
    groups: dict[tuple[str, str], list[str]] = {}
    for r in rows:
        key = (str(r.get("period") or ""), str(r.get("change_from") or ""))
        label = str(r.get("label") or "")
        if label and label not in groups.setdefault(key, []):
            groups[key].append(label)
    return [(_and(labels), period, base) for (period, base), labels in groups.items()]


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _report(source, body):
    doc = source.action("report", body)
    rows = doc.get("rows") or []
    values, vu = {}, {}
    # A label is unique only inside its section: cot_weekly lists every market twice, under "Managed money net" and
    # under "Open interest". Named by label alone, the open-interest rows replaced the funds' rows (21 Dec 2026, the
    # tester: "WTI crude.wow" was the change in open interest and the funds' change was no value at all). A repeated
    # label takes its section, as the server's own sentences write it: "WTI crude (managed money net)".
    labels = [r.get("label") or r.get("series_id", "") for r in rows]

    def row_name(r):
        label = r.get("label") or r.get("series_id", "")
        return f"{label} ({str(r['section']).lower()})" if labels.count(label) > 1 and r.get("section") else label

    measured = {}   # (the report a change is measured from, days before the row's own date) -> row names
    ranked = False  # does a row carry the server's rank over a window of its own
    for r in rows:
        label = row_name(r)
        # a series with two reports a week (the CFTC since 16 Dec 2026): the server measures its change against
        # the latest report at least six days older and names it (flight, two-reports-a-week-2026-12-21)
        if r.get("delta_from") and _num(r.get("delta_days")) is not None:
            values[f"{label}.days_to_compared_report"] = float(r["delta_days"])
            vu[f"{label}.days_to_compared_report"] = "days"   # with no unit, "rose by 8 contracts" passed on it
            measured.setdefault((_iso(str(r["delta_from"])), int(r["delta_days"])), []).append(label)
        for k in ("value", "wow", "yoy", "move_z", "seasonal_pctl", "level_z"):
            if _num(r.get(k)) is not None:
                values[f"{label}.{'seasonal_percentile' if k == 'seasonal_pctl' else k}"] = float(r[k])
                if k in ("value", "wow", "yoy") and r.get("units"):
                    vu[f"{label}.{k}"] = r["units"]
                elif k in ("move_z", "level_z"):
                    vu[f"{label}.{k}"] = "1"
        # A position the catalogue ranks (WTI and ICE Brent managed money net) is written by the server with the
        # percentile its rule reads and the weeks that rank is over: "percentile 4.6 of the last 260 weeks" (flight,
        # site-list-2026-12-25). Both are in the row: the percentile is a rank, and the weeks are a window, written
        # with their noun only (window_weeks is one of prose._META_KEYS, so "260 contracts" is refused).
        if _num(r.get("rank_pctl")) is not None and _num(r.get("rank_weeks")) is not None:
            values[f"{label}.rank_percentile"] = float(r["rank_pctl"])
            values[f"{label}.window_weeks"], vu[f"{label}.window_weeks"] = float(r["rank_weeks"]), "weeks"
            ranked = True
        # the brief writes stocks in the unit it shows them in (215.9 Million Barrels): those figures are values
        # too, so its sentences can be quoted and traced with their unit
        if r.get("display_units") and r.get("display_units") != r.get("units"):
            for k in ("display_value", "display_wow", "display_yoy"):
                if _num(r.get(k)) is not None:
                    name = f"{label}.{k.replace('display_', '')}_in_{r['display_units'].lower().replace(' ', '_')}"
                    values[name], vu[name] = float(r[k]), r["display_units"]
    n = doc.get("narrative") or {}
    sig = n.get("signals") or {}
    for k, v in (sig.get("metrics") or {}).items():
        if _num(v) is not None:
            values[f"metric.{k}"] = float(v)
    # The headline counts what fires and what the panel could not evaluate ("2 signals firing: ... (no
    # contradiction evaluated — 16 of the catalog's conjunctions need legs this panel does not measure)"). Both
    # counts are values, so the headline can be quoted: on the lake of 21 Dec 2026 the 16 and, in the petroleum
    # report, the 12 were refused (the frozen report's 5 and 12 passed only because other values happened to match).
    # They are plain counts (unit "1"): a value with no unit is matched on its number alone, and with 7 signals
    # firing "crude stocks rose by 7 million barrels" passed (the tester's review of this change, 21 Dec 2026).
    if sig:
        values["signals_firing_count"], vu["signals_firing_count"] = float(len(sig.get("active") or [])), "1"
        if _num(sig.get("contradictions_skipped")) is not None:
            values["contradictions_not_evaluated_count"] = float(sig["contradictions_skipped"])
            vu["contradictions_not_evaluated_count"] = "1"
        # Since flight site-list-2026-12-25 the headline no longer counts what was not tested: the server says it in
        # a sentence of its own (contradictions_note: "5 of 18 contradictions tested, none firing; 13 need figures
        # this table does not hold.") and names every rule the table could not test (not_tested). Read from the
        # headline alone, the reading stopped saying that anything went untested (the tester, 25 Dec 2026). The
        # counts of that sentence and of the rules are values, plain counts like the two above.
        for theirs, ours in (("contradictions_tested", "contradictions_tested_count"),
                             ("contradictions_total", "contradictions_total_count")):
            if _num(sig.get(theirs)) is not None:
                values[ours], vu[ours] = float(sig[theirs]), "1"
        if isinstance(sig.get("not_tested"), list) and _num(sig.get("evaluated")) is not None:
            tested, untested = int(sig["evaluated"]), len(sig["not_tested"])
            for ours, count in (("rules_tested_count", tested), ("rules_not_tested_count", untested),
                            ("rules_in_catalogue_count", tested + untested)):
                values[ours], vu[ours] = float(count), "1"
    _catalogue, _firing = _schema(source), [a.get("id") for a in (sig.get("active") or [])]
    values.update(_thresholds(_catalogue, _firing))
    vu.update(_threshold_units(_catalogue, _firing))
    units = sorted({u for r in rows for u in (r.get("units"), r.get("display_units")) if u})
    parts = [f"Headline: {n.get('headline', '')}"]
    # The rows' own dates, first after the headline: a figure is dated by its row, never by the table's last date.
    dated = _report_dates(rows)
    by_row = _row_dates(rows)
    if by_row:
        parts.append("Dates by row: " + "; ".join(f"{labels}: the report of {period}" + (f", its change against the report of {base}" if base else "")
                                                   for labels, period, base in by_row)
                     + ". Give a figure and its change the dates of its own row, never another row's.")
    elif len(dated) > 1:
        parts.append("Dates: " + "; ".join(f"{sections} dated {when}" for sections, when in dated)
                     + ". Give a figure the date of its own section.")
    # before the long lists, so that the cut at REPORT_MAX_CONTEXT cannot take it
    parts += [f"Change on the week measured against the report of {before}, {days} days before the row's latest "
              f"(more than one report a week), for: {', '.join(names)}."
              for (before, days), names in measured.items()]
    if sig.get("contradictions_note"):
        parts.append(f"Contradictions: {sig['contradictions_note']}")
    if "rules_not_tested_count" in values:
        parts.append(f"Rules: {int(values['rules_tested_count'])} of the catalogue's {int(values['rules_in_catalogue_count'])} "
                     f"were tested on this table, {int(values['rules_not_tested_count'])} were not. Not tested is not quiet.")
    parts += [f"Lede: {n.get('lede', '')}"]
    parts += [f"Also: {s}" for s in (n.get("supporting") or [])]
    parts += [f"Extreme: {s}" for s in (n.get("extremes") or [])]
    parts += [f"Signal firing: {a.get('id')} ({a.get('severity')}): {a.get('trigger')}." for a in (sig.get("active") or [])]
    parts += [f"Contradiction: {c.get('id')}: {(c.get('explanation') or {}).get('narrative', '')}" for c in (sig.get("contradictions") or [])]
    if n.get("quiet_week"):
        parts.append(f"Quiet week: {n.get('quiet_note', '')}")
    parts.append("Rows: value is the latest; wow and yoy are the change on the week and on the year in the row's unit; "
                 "move_z is how unusual this week's move is; seasonal_percentile ranks the level against the same week of earlier years."
                 + (" days_to_compared_report is how many days before a row's latest report the report its wow is measured from was."
                    if measured else "")
                 + (" rank_percentile is a position's rank among its own last window_weeks weekly reports, the percentile "
                    "its rule reads." if ranked else ""))
    period = _period(doc, "latest_period")
    # the title dates the table by its rows when they do not share one date ("... standing report: Stocks and Supply
    # dated 2026-12-18; Retail prices dated 2026-12-21; Spot prices dated 2026-12-22"), and as before when they do
    when = ("standing report: " + "; ".join(f"{sections} dated {day}" for sections, day in dated)
            if len(dated) > 1 else f"standing report as of {period}")
    return _reading("report", "report", body, f"report:{body['preset']}" + (f":{body['as_of']}" if body.get("as_of") else ""),
                    f"{PRESETS[body['preset']].split(':')[0]}, {when}", period,
                    "; ".join(units) or "as each row", sorted({r.get('series_id') for r in rows if r.get('series_id')}),
                    values, " ".join(parts), "written by the server's rules, the same text on every run", value_units=vu,
                    most=REPORT_MAX_CONTEXT)


def live_evaluation(source: DataSource) -> tuple[dict, dict, str]:
    """The live snapshot's metrics, the server's evaluation of its whole catalogue over them, and when the snapshot
    was taken: one request, the same body get_signals sends, so the evidence scorecard reads the very evaluation
    get_signals shows (21 Nov 2026: the scorecard's own seasonal said "neutral" beside the server's "percentile 0")."""
    snap = source.snapshot()
    body = {"metrics": {k: v for k, v in snap["metrics"].items() if _num(v) is not None}}
    return body, source.action("derived_signals", body), snap.get("fetched_at", "")


def signals(source: DataSource) -> Reading:
    """The server's whole signal catalogue over its live metric snapshot: what fires and which contradictions."""
    snap = source.snapshot()
    return _signals(source, {"metrics": {k: v for k, v in snap["metrics"].items() if _num(v) is not None}},
                    snap.get("fetched_at", ""), snap.get("reasons") or {})


def metric_unit(label: str) -> str | None:
    """The unit a signal metric's catalogue label names: "($/bbl; ...)" -> Dollars per Barrel, a z-score -> "1", a
    percentile -> percent; None when the label names none."""
    low = label.lower()
    if "z-score" in low or "zscore" in low or re.search(r"\bz\b", low) or "correlation" in low:
        return "1"
    if "percentile" in low or "pctl" in low:
        return "percent"
    inside = re.search(r"\(([^;)]*)", label)
    if inside:
        from .prose import _unit_words
        # "(million barrels a day)" is per day: read as written it was the unit "million barrel a day", which no
        # sentence can say, so "3.81 million barrels a day" was refused on the server's own figure (27 Dec 2026)
        words = _unit_words(re.sub(r"\b(?:a|each)\s+(?=day\b|barrel\b|gallon\b|tonne\b)", "per ", inside[1].lower()).replace("$", " usd "))
        if "%" in words or "percent" in words:
            return "percent"
        if set(words) & {"dollars", "barrel", "gallon", "tonne", "btu", "day", "million", "thousand"}:
            return " ".join(words)
    return None


# The server's reasons that mean it LOOKED and found nothing current, each with the sentence written for it. All
# else is a metric that was not computed: about 25 other reasons are failures worded as sentences ("unknown
# series: X", "Need at least 10 data points, got N", "exception: <Type>: <message>"), and quoting those as "the
# server's reason" would drop the no-all-clear line for them and print a raw error on a public page (the tester's
# second look, 21 Dec 2026, from every reason flight's workspace_routes._compute_hint can return). The sentences
# carry no number and no date of the server's: a caveat the model may repeat must not hold figures no value backs.
QUIET_REASONS = (
    ("no explosive episode in this window", "the bubble test found no explosive episode in its window"),
    ("last explosive episode ended ", "the last explosive episode the bubble test found has ended"),
    (re.compile(r"episode \S+ is a DOWNWARD move"), "the explosive episode the bubble test found is a fall, not a rise"),
    # with its date and its age read: the server writes "last trough ?, ? weeks" when it could not read them
    (re.compile(r"last trough \d{8}, \d+ weeks before "), "the last trough in refinery runs is not recent"),
)


def quiet_reason(reason) -> str:
    """The sentence for a reason that means the server looked and found nothing current; "" for any other."""
    text = str(reason or "")
    for start, sentence in QUIET_REASONS:
        if (start.match(text) if isinstance(start, re.Pattern) else text.startswith(start)):
            return sentence
    return ""


def _not_evaluated(unevaluated: list[tuple[str, str]], reasons: dict, catalogue: int, skipped: list,
                   contradictions) -> tuple[str, str]:
    """What the server did not evaluate, by name: (for the reading's text, for its `counter`, which code adds to
    the answer's caveats whatever the model writes). `unevaluated` is (signal, its metric's key).

    Until 21 Dec 2026 the reading said "Not evaluated: 7 contradictions lack an input metric" and named none, so
    the lack of a European headline could be read as Europe being quiet: the live snapshot does not read the
    European oil data at all (it skips that dataset as slow to load).

    Not every missing metric is missing data (the tester's review, 21 Dec 2026). The snapshot leaves the bubble and
    maintenance metrics empty when it looked and found nothing current, and says so. A signal whose metric has one
    of those reasons (QUIET_REASONS) is listed with it. Every other signal without a value, whatever the snapshot
    says or does not say about it, is listed as not computed, and only for those is absence from what fires called
    no all-clear."""
    if not unevaluated and not skipped:
        return "", ""
    said = [(sid, quiet_reason(reasons.get(key))) for sid, key in unevaluated if quiet_reason(reasons.get(key))]
    told = {sid for sid, _ in said}
    bare = [sid for sid, _ in unevaluated if sid not in told]
    total = f" of the {int(contradictions)}" if _num(contradictions) is not None else ""
    text, short = [], []
    if unevaluated:
        text.append(f"{len(unevaluated)} of the {catalogue} signals had no value for their metric in the snapshot (this "
                    "reading's counter names them, and says which the server looked at and found nothing current for)")
        short.append(f"{len(unevaluated)} of the server's {catalogue} signals had no value for their metric in its snapshot.")
        if bare:
            short.append(f"The snapshot did not compute the metric of {', '.join(bare)}: for these, absence from what "
                         "fires is not an all-clear.")
        if said:
            short.append(("For the rest the server looked and found nothing current: " if bare else
                          "The server looked and found nothing current: ")
                         + "; ".join(f"{sid} ({why})" for sid, why in said) + ".")
    if skipped:
        text.append(f"{len(skipped)}{total} contradictions were not tested, each for want of one of those signals "
                    f"({', '.join(str(c.get('name')) for c in skipped)})")
        short.append(f"{len(skipped)}{total.replace(' of the', ' of its')} contradictions need one of these signals and "
                     "were not tested.")
    quiet = ("For the signals the counter lists as not computed, not evaluated is not quiet: absence from what fires is "
             "not an all-clear for what those cover.")
    return f"Not evaluated: {'; and '.join(text)}. {quiet}", "Not evaluated: " + " ".join(short)


def _counted(items: list, also: str) -> str:
    """The shortest thing that can stand for `items`: how many there are."""
    return f"{also}: {len(items)}." if items else ""


def _whole(items: list[tuple[str, str]], room: int, also: str = "Also firing") -> str:
    """The sentences of `items` (name, sentence), as many whole ones as fit in `room` characters in their order,
    then the rest by name in the same order; when even the names do not fit, as many names as do and a count of
    the others; when not even one name fits, the count alone (_counted, for which the caller keeps room). So
    nothing that fires goes unnamed and uncounted, and no sentence is cut."""
    kept, rest = list(items), []

    def text(names: int) -> str:
        shown = [sid for sid, _ in rest][:names]
        more = f" and {len(rest) - len(shown)} more" if len(shown) < len(rest) else ""
        tail = f"{also}: {', '.join(shown)}{more}." if shown else _counted(rest, also)
        return " ".join(x for x in (*(t for _, t in kept), tail) if x)

    while kept and len(text(len(rest))) > room:
        rest.insert(0, kept.pop())
    names = len(rest)
    while names and len(text(names)) > room:
        names -= 1
    return text(names)


def _signals(source, body, fetched_at="", reasons=None):
    doc = source.action("derived_signals", body)
    # the series behind each metric, from the server's own catalogue (its source hints), so the answer names the
    # data the signals were computed from and the staleness check can look at it
    schema = _schema(source)
    behind = sorted({sid for spec in schema.values() if spec.get("key") in body["metrics"]
                     for sid in ((spec.get("source_hint") or {}).get("series_ids") or [])})
    values = {f"metric.{k}": float(v) for k, v in body["metrics"].items()}
    for k in ("signals_evaluated", "active_count", "contradiction_count", "contradiction_total"):
        if _num(doc.get(k)) is not None:
            values[k] = float(doc[k])
    values.update(_thresholds(schema, doc.get("active") or []))
    for c in doc.get("contradictions") or []:   # the scores its trigger sentence quotes
        if c.get("active"):
            for leg in ((c.get("basis") or {}).get("requires") or []):
                if _num(leg.get("score")) is not None:
                    values[f"{c.get('id')}.{leg.get('id')}.score"] = float(leg["score"])
    values["contradictions_not_evaluated"] = float(len(doc.get("contradictions_skipped") or []))
    allsig = doc.get("signals") or {}
    # The catalogue's signals the server did not evaluate: its snapshot held no value for their metric. Counted
    # only when both the catalogue and the evaluated signals could be read.
    unevaluated = sorted((sid, str(spec.get("key") or "")) for sid, spec in schema.items() if sid not in allsig) if schema and allsig else []
    if schema and allsig:
        values["signals_in_catalogue"] = float(len(schema))
        values["signals_not_evaluated"] = float(len(unevaluated))
    firing, combos = [], []
    for sid in doc.get("active") or []:
        s = allsig.get(sid) or {}
        firing.append((sid, f"Signal firing: {sid} ({s.get('severity', '')}, theme {s.get('theme', '')}): "
                            f"{(s.get('explanation') or {}).get('trigger', '')}."))
    for c in doc.get("contradictions") or []:
        if c.get("active"):
            # without the server's sentence that counts how often it was true: the table under this reading says
            # that from the Librarian's own record, and a count in a text is not a value the model may quote
            said = (f"Contradiction firing: {c.get('id')} ({c.get('severity')}): "
                    f"{contradictions.without_record((c.get('explanation') or {}).get('narrative', ''))} "
                    f"{(c.get('explanation') or {}).get('trigger', '')}").rstrip()
            combos.append((str(c.get("id")), said if said.endswith(".") else said + "."))
    dom = (doc.get("meta_signals") or {}).get("dominant_lens") or {}
    dominant = f"Dominant contradiction: {dom.get('value')}." if dom.get("value") else ""
    untested, counter = _not_evaluated(unevaluated, reasons or {}, len(schema), doc.get("contradictions_skipped") or [],
                                       doc.get("contradiction_total"))
    closing = ("A signal is a fixed rule over one metric (a z-score, a seasonal percentile, a spread); a contradiction "
               "is two or more signals firing together. They describe the data and are not forecasts.")
    # Under a contradiction that fires, code puts what could explain it, what separates the explanations and how
    # often it has fired (contradictions.py): a table for the reader, and one line here to say that it is there.
    pointer = contradictions.POINTER if combos else ""
    # Room is given in the order of what must not be lost: what was not evaluated and the closing line are kept
    # whole; then the contradictions that fire; then the single signals. Whatever does not fit keeps its name and
    # loses its sentence, from the end of the server's order (the mildest) back. The text used to be cut at its
    # end, in mid-sentence, which took the not-evaluated line first and then the contradictions.
    fixed = " ".join(x for x in (dominant, untested, pointer, closing) if x)
    least = len(_counted(firing, "Also firing")) + 1    # kept back, so the single signals are at least counted
    together = _whole(combos, SIGNALS_MAX_CONTEXT - len(fixed) - least - 1, "Contradictions also firing")
    room = SIGNALS_MAX_CONTEXT - len(fixed) - len(together) - 2
    single = _whole(firing, room)
    # When the single signals' sentences do not all fit, the legs of the contradictions that fire keep theirs
    # first: a contradiction's sentence names its legs, and a leg that is a name only has lost its figure's own
    # words and the day its data ended (27 Dec 2026: the diesel crack's move, a leg of a contradiction that fired,
    # was a name among fifteen, and "data to 2026-12-22" could not be said; the tester's suggestion). The legs in
    # the server's order, then the others in the server's order. On a day when everything fits nothing moves.
    if single != " ".join(t for _, t in firing):
        legs = {str(leg.get("id")) for c in doc.get("contradictions") or [] if c.get("active")
                for leg in ((c.get("basis") or {}).get("requires") or [])}
        single = _whole([x for x in firing if x[0] in legs] + [x for x in firing if x[0] not in legs], room)
    context = " ".join(x for x in (single, together, fixed) if x)
    # The units the metrics are in, as the server's catalogue labels them ("12-month curve, M12-M1 ($/bbl; ...)"),
    # so "15.26 dollars per barrel" for m1_m12 is not refused for want of a unit word (the live gate, 21 Nov 2026).
    # Each metric whose label names a unit carries it (value_units), so "15.26 million barrels" for it is refused
    # (the adversary); a metric whose label names none stays of unknown unit, matched on its number alone.
    labels = sorted({spec.get("label", "") for spec in schema.values() if spec.get("key") in body["metrics"] and spec.get("label")})
    vu = {}
    for spec in schema.values():
        key = spec.get("key")
        if key in body["metrics"] and spec.get("label") and f"metric.{key}" not in vu:
            unit = metric_unit(spec["label"])
            if unit:
                vu[f"metric.{key}"] = unit
    vu.update(_threshold_units(schema, doc.get("active") or []))
    vu.update({k: "1" for k in SIGNAL_COUNTS if k in values})
    # What the model reads of this reading before it writes. The server's key for the Brent curve's slope reads the
    # other way round from what it holds (prose.SERVER_GAPS), so the note says which way it runs.
    said = [f"metric snapshot of {_iso(fetched_at)[:10]}"] if fetched_at else []
    if values.get("metric.m1_m12") is not None:
        said.append("metric.m1_m12 is the twelfth month minus the first (M12 minus M1), whatever its name suggests: it is "
                    "negative when the first month is the dearer (backwardation)")
    reading = _reading("signals", "derived_signals", body, "signals:live", "The server's signals and contradictions, live",
                       clock.today(), "as each metric: " + "; ".join(labels), behind, values, context,
                       ". ".join(said), counter=counter, value_units=vu,
                       most=SIGNALS_MAX_CONTEXT)
    # the notes and counts under a contradiction are those of its legs' rules as the server has them now
    reading.table = contradictions.table([name for name, _ in combos],
                                         measures={spec.get("key") for spec in schema.values() if isinstance(spec, dict)} - {None})
    return reading


def describe(source: DataSource, series_id: str) -> Reading:
    """ES.Describe: one card per series: what it is, coverage, latest, statistics, freshness, pipeline, usage."""
    return _describe(source, {"series_id": series_id})


def _describe(source, body):
    name, units = _name(source, body["series_id"])
    doc = source.action("describe", body)
    values = {}
    for part in ("latest", "coverage", "stats", "freshness"):
        values.update(flatten(doc.get(part) or {}, prefix=f"{part}.", depth=1))
    period, ahead = _period(doc.get("latest") or {}, "period"), ""
    if period > clock.today():
        # The server's card does not stop at today. For a forecast table its "latest" is the forecast a year
        # ahead: the call on OPEC read 45.31 for 2027Q4 with a change of +1.18, as the latest and as the maximum,
        # and the card's statistics and freshness (-373 days) took the forecasts in (the tester, 23 Dec 2026). No
        # other tool shows a value after today, and code now says beside the card that later periods "are not
        # shown" (readings.estimates). So those figures are left out, the card says why, and its period is the
        # latest one up to today, as every other reading's is. The coverage stays: it is true of the table.
        values = {k: v for k, v in values.items() if not k.startswith(("latest.", "stats.", "freshness."))}
        ahead = (f"The server's card runs to {period_label(body['series_id'], period)}, a period after today: its latest value, its "
                 "change, its statistics and its freshness take in the publisher's forecasts and are left out of this card. "
                 "get_latest and get_history give the periods up to today. ")
        hist = source.history(body["series_id"])
        period = hist[-1][0] if hist else clock.today()
    ident = doc.get("identity") or {}
    cov = doc.get("coverage") or {}
    health = doc.get("health") or {}
    prov = doc.get("provenance") or {}
    usage = doc.get("usage") or {}
    ctx = (f"{ahead}{ident.get('description', '')} Source: {ident.get('source', '')}; publisher {prov.get('publisher', '')}. "
           f"Coverage {_iso(cov.get('first', ''))} to {_iso(cov.get('last', ''))}. "
           f"Health: {health.get('verdict', '')}{': ' + '; '.join(health.get('issues') or []) if health.get('issues') else ''}. "
           f"Used by: {', '.join(r.get('preset', '') for r in usage.get('reports') or []) or 'no standing report'}; "
           f"contradictions {', '.join(usage.get('contradictions') or []) or 'none'}.")
    return _reading("describe", "describe", body, f"describe:{body['series_id']}", f"{name}: the series card",
                    period, units, [body["series_id"]], values, ctx, value_units=units_of(values, units))


def events(source: DataSource, days: int = 14) -> Reading:
    """Scheduled releases and expiries in the next `days` days (EIA weekly report, CFTC, OPEC, IEA, ...)."""
    return _events(source, {"days": max(1, min(int(days), 60))})


def _events(source, body):
    doc = source.action("upcoming_events", body)
    ev = doc.get("events") or []
    # The server's calendar as it was keeps every release on its usual weekday and at a fixed UTC hour
    # (releases.py). A US release it lists on or beside a US federal holiday says so in its own line, under
    # `caution`, and the note names them all with what the calendar is (the tester, 23 Dec 2026: "what is on the
    # calendar this week?" gave a CFTC report on Christmas Day and payrolls on New Year's Day with no word). The
    # page shows a reading's note only in the answer's closed audit trail; the line of the list is what is seen.
    # The server's calendar of the publishers' own dates (24 Dec 2026) says where each day comes from (`basis`):
    # a publisher's day gets no caution, and its own `note` ("moved from Wednesday for Labor Day") is in its line.
    # A publisher's day does not repeat "basis publisher" in its line (the note says it once for all of them): only
    # a day that is NOT from a schedule says so.
    shown = []
    for e in ev:
        row = {k: v for k, v in e.items() if k != "basis"} if releases.from_publisher(e) else e
        row = _positions_dated(row)
        shown.append({**row, "caution": c} if (c := releases.holiday_caution(e)[0]) else row)
    text, n = _event_lines(shown)
    note = releases.calendar_note(ev, doc)
    if n < len(shown):
        note += (f" The list shows the first {n} of {len(shown)} releases, to {_event_day(shown[n - 1])}; "
                 f"the other {len(shown) - n} run to {_event_day(shown[-1])}.")
    return _reading("events", "upcoming_events", body, f"events:{body['days']}", f"Scheduled events, next {body['days']} days",
                    clock.today(), "", [], {"count": float(doc.get("count", len(ev)))}, text, note=note)


_POSITIONS_OF = re.compile(r"\((Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) positions\)")
_WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _positions_dated(event):
    """The server labels the CFTC's two reports a week by the weekday of their positions, "CFTC Commitments of
    Traders (Monday positions)", and an answer may not write a weekday's name on its own (a date in words cannot be
    held to the data). Made to drop it, the model wrote "(positions as of 2026-12-30)" for the report OF 2026-12-30,
    which holds the positions of 2026-12-28, and that date passed the check: two public answers, 23 and 26 Dec 2026.
    Code writes the day instead, as the label names it: the last such weekday before the day of the release. A label
    of another shape, or an event without a day, is left as it is."""
    if not isinstance(event, dict):
        return event
    m = _POSITIONS_OF.search(str(event.get("label", "")))
    try:
        release = dt.date.fromisoformat(str(event.get("date", ""))[:10])
    except ValueError:
        return event
    if not m:
        return event
    back = (release.weekday() - _WEEKDAY_NAMES.index(m[1]) - 1) % 7 + 1      # 1 to 7 days: never the release's own day
    day = release - dt.timedelta(days=back)
    return {**event, "label": event["label"][:m.start()] + f"(positions of {day})" + event["label"][m.end():]}


def _event_day(event) -> str:
    return str(event.get("date", ""))[:10] if isinstance(event, dict) else ""


def _event_lines(shown: list, most: int = 20, room: int = MAX_CONTEXT) -> tuple[str, int]:
    """The calendar's list and how many events it holds: WHOLE events only, `most` at most and no more than fit
    in `room` characters, and what is left out is always counted, with the day the calendar runs to. A reading's
    text is cut at MAX_CONTEXT: a month of the calendar is longer, and the cut fell in the middle of an event and
    took the words "(and N more)" with it (the tester, 24 Dec 2026: 40 days, 31 events, 20 in the text, the Fed's
    decision of 27 January lost and nothing said; a reader could be told "no Fed decision in the next month")."""
    items = [_item(x) for x in shown]
    if not items:
        return "", 0

    def text(n: int) -> str:
        left = len(items) - n
        return "Events: " + "; ".join(items[:n]) + (f" (and {left} more, to {_event_day(shown[-1])})" if left else "") + "."

    n = min(len(items), most)
    while n > 1 and len(text(n)) > room:
        n -= 1
    return text(n), n


def maintenance(source: DataSource, series_id: str = "PET.WPULEUS3.W") -> Reading:
    """Refinery maintenance: weeks where utilisation ran unusually low against its trend."""
    return _maintenance(source, {"series": series_id})


def _maintenance(source, body):
    name, units = _name(source, body["series"])
    doc = source.action("maintenance_signal", body)
    # Since 22 Dec 2026 the server says what each week is compared with (`baseline`) and gives an event's average
    # gap under a true name, avg_delta_vs_baseline. It still sends the old name, avg_delta_vs_seasonal, with the
    # same number, for the clients that read it by name. In the default mode the comparison is with the weeks just
    # before, not with a season, so the old name is left out here and the baseline is said in the text (the
    # tester's finding on the server's analytics, 22 Dec 2026: an answer called the gap "seasonal"). An answer
    # from a server of before that day has the old name only and no sentence: it is passed on as it came.
    events = [e for e in (doc.get("events") or []) if isinstance(e, dict)]
    if any("avg_delta_vs_baseline" in e for e in events):
        events = [{k: v for k, v in e.items() if k != "avg_delta_vs_seasonal"} for e in events]
        doc = {**doc, "events": events}
    values = flatten(doc, skip=("series_id", "mode", "frequency"))
    # The flagged weeks are values too, as the events are: the text lists each week's utilisation and the mean it
    # is compared with, and a figure that is only in the text cannot be written in an answer ("88.6" and "92.5"
    # were sent back in the paid trial of 22 Dec 2026, and the answer then left the weeks' own levels out). They
    # are named flagged.n.field, not flagged_weeks.n.field: a name with "weeks" in it is read as a count of weeks,
    # and a level in percent written as a count is refused.
    values.update(list_values(doc, "events"))
    values.update(list_values({"flagged": doc.get("flagged_weeks") or []}, "flagged"))
    baseline = doc.get("baseline")
    said = f"Each week's value is compared with {baseline}. " if isinstance(baseline, str) and baseline.strip() else ""
    # How many earlier observations that comparison takes, under a name that says it is a count. As trend_window
    # alone the 12 is an amount with no unit a sentence can name, and "the mean of the 12 weeks before" was refused.
    if said and doc.get("mode") == "trend" and _num(doc.get("trend_window")) is not None:
        values["baseline_observations"] = float(doc["trend_window"])
    ctx = said + _lines("Maintenance events", events) + " " + _lines("Flagged weeks", doc.get("flagged_weeks") or [])
    vu = units_of(values, units)
    if "trend_window" in vu:
        vu["trend_window"] = "1"   # how many earlier observations the comparison takes: a count, not a percent
    return _reading("maintenance", "maintenance_signal", body, f"maintenance:{body['series']}",
                    f"{name}: weeks of unusually low runs (maintenance)", clock.today(), units, [body["series"]], values, ctx,
                    value_units=vu)


# ---- the series itself ---------------------------------------------------------------------------------------

def history(source: DataSource, series_id: str, years: int = 5) -> Reading:
    """The series over a window: its first and last values and the window's range. The page draws it and the
    Excel workbook fills the whole window with ES.Table, so every value can be read and downloaded."""
    if not 1 <= years <= 40:
        raise ServerError("years must be 1 to 40")
    _name(source, series_id)
    start, end = _ended(source, [series_id], years)
    return _history(source, {"series": series_id, "start": start, "end": end})


def _history(source, body):
    name, units = _name(source, body["series"])
    start, end = dt.date.fromisoformat(body["start"]), dt.date.fromisoformat(body["end"])
    hist = [(d, v) for d, v in source.history(body["series"], start=start) if d <= end]
    if len(hist) < 2:
        raise ServerError(f"{body['series']} has fewer than two values from {start} to {end}")
    vals = [v for _, v in hist]
    lo, hi = min(hist, key=lambda o: o[1]), max(hist, key=lambda o: o[1])
    values = {"first": hist[0][1], "latest": hist[-1][1], "low": lo[1], "high": hi[1],
              "average": round(sum(vals) / len(vals), 6), "observations": float(len(vals)),
              "change": round(hist[-1][1] - hist[0][1], 6)}
    if hist[0][1]:
        # in percent of the SIZE of the first value: the sign of the change, also from a negative first value (as
        # metrics.change_over, 23 Dec 2026). A window that begins at zero has no percent, and the reading holds
        # none: until 24 Dec 2026 it held 0.0, which said "no change" of a rise from 0 to 5, and its sheet's formula
        # divided by zero.
        values["change_pct"] = round((hist[-1][1] - hist[0][1]) / abs(hist[0][1]) * 100, 6)
    years = _years(body, 5)
    ctx = (f"From {hist[0][0]} to {hist[-1][0]}: {len(vals)} values. The low was on {lo[0]}, the high on {hi[0]}. "
           "Every value is in the chart on the page and in the Excel workbook's table.")
    # The note is what the model reads of this reading before it writes. For a forecast table it says that the
    # table runs further: the caveat code adds is written after the summary, and without this an answer said "the
    # call series covers only four quarters" of a table of eight (the adviser's questions 101 and 102, 23 Dec 2026).
    later = sources.ahead(source, body["series"]) if readings.is_forecast_table(body["series"]) else []
    runs_on = (f". The table runs to {period_label(body['series'], later[-1][0])}: its periods after today are the "
               "publisher's forecasts and are not in this reading" if later else "")
    return _reading("history", "", body, f"history:{body['series']}:{years}", f"{name}, last {years} years",
                    hist[-1][0], units, [body["series"]], values, ctx, note=f"first value {hist[0][0]}{runs_on}",
                    counter=_shorter(source, [body["series"]], body, years), value_units=units_of(values, units))


# ---- rebuilding from the request -------------------------------------------------------------------------

# ---- what is forming: the server's signal outlook (flight part C, GET /workspace/signal_outlook) -------------------
# For each of the server's patterns (its contradictions): firing, forming, one condition short, could not be checked
# or off; for the one condition in the way of a pattern its gap to its line and that gap in typical weekly moves; and
# the pattern's own record of how often such a week was followed by firing. For a single condition (a signal) the
# same gap and its record. Every figure is the server's, copied in; nothing is computed here. The page
# thelibrarian.energy/forming shows a dated edition of the same answer; until 25 Dec 2026 the agent could not read it
# and the ten questions of the page's group "What is forming" were marked "Working on".
#
# What the text never does:
# - give a raw reason of the server's ("Need at least 10 data points, got 4", "switched off: the same-week average
#   of ... is 1.9"): a reason is said in fixed words that hold no figure, as the signals reading's are (QUIET_REASONS);
# - call a gap what the next report must show. A gap is to THIS week's line; for a rule on the same week of earlier
#   years next week's line is another week of those years (TheLibrarian/ideas.md idea 184, the tester on the page).
# 3,400 at first; the text of 25 Dec 2026 (three patterns one short, five not checked) is 3,210 characters since each
# line says which of the prior years' values it is, and a fourth pattern one short has to fit
FORMING_MAX_CONTEXT = 3800
FORMING_CONDITIONS = 6     # single conditions written out for one question
_STATES = (("firing", "firing"), ("forming", "forming"), ("one_short", "one condition short"),
           ("incomplete", "could not be checked"), ("off", "off"))
FORMING_IS = ("Forming means: every condition of the pattern but one holds, the missing one is within one typical weekly "
              "move of its line, and the pattern's own record tells such weeks from other weeks. One condition short: "
              "every condition but one holds.")
THIS_WEEKS_LINE = ("A gap is to this week's line. For a rule on the same week of earlier years the line of the week "
                   "after is another one, so a gap is not what the report after this one has to show.")
# The outlook is read with the measures on yearly European series computed; the live snapshot behind get_signals is
# read without them. One answer that cited both said "6 of 18 contradictions were not tested" beside "5 could not be
# checked" (the tester, on the paid answers of 25 Dec 2026).
SLOW_MEASURES = ("(This reading computes the measures on yearly European series; the signals reading does not, so it "
                 "can count more patterns as not tested than are counted here.)")
NOT_FORECASTS = ("The states describe the data and how often a state was followed by firing within four weeks; they "
                 "are not forecasts.")


def _no_value_words(why) -> str:
    """Why a condition has no value, in fixed words with no figure of the server's in them."""
    low = str(why or "").lower()
    if "annual data" in low:
        return "its series is yearly, and a comparison with the same week of earlier years needs weekly or monthly data"
    return "its measure could not be computed"


def _no_distance_words(why) -> str:
    """Why a gap is not given in typical weekly moves, in fixed words with no figure of the server's in them."""
    low = str(why or "").lower()
    if "switched off" in low:
        return "its measure is switched off for now (out of season, or its own gate is closed), so it has no gap to climb"
    if "no record" in low:
        return "the history of this rule has not been counted, so there is no typical weekly move to measure the gap in"
    if "changed since" in low or "too old" in low:
        return "its record is not in use (the rule has changed since it was counted, or the count is too old)"
    if "gate" in low:
        return "the gate of its measure could not be read, so no distance is given"
    return "no distance in typical weekly moves is given"


def _iso_date(x) -> str:
    """`x` when it is a whole date (2026-12-18), else nothing: a year or a month alone is not written as a date."""
    return str(x) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(x or "")) else ""


def _gap_unit(source: DataSource, sig: dict, spec: dict) -> str | None:
    """The unit a condition's gap is in: its series' own when the server measured the gap on the series (a stock
    level against the same week of earlier years), else its metric's, as the catalogue's label names it."""
    if sig.get("margin_in") == "series":
        hit = source.meta(str(sig.get("series_id") or ""))
        return hit.units if hit else None
    return metric_unit((spec or {}).get("label") or "")


def _line_is(op, threshold, years) -> str:
    """Which of the same week's values in the prior years a seasonal rule's line is: "the lowest" or "the highest" of
    them, or "" when it is another one or cannot be told.

    The server takes the line from the sorted prior-year values (flight workspace_routes._outlook_seasonal_line; its
    percentile is the count of prior values at or under the current one, over their number): for "<" the value at
    place ceil(t) - 1, for "<=" and ">" at floor(t), for ">=" at ceil(t) - 1, with t = threshold * years / 100. Below
    the 20th percentile on five years is place 0, the lowest; above the 90th on five years is place 4, the highest.
    The same arithmetic is done here ONLY to choose a word; the line itself is the server's figure. Without the
    word, a paid answer of 25 Dec 2026 told a reader who asked how close gasoline stocks were to their five-year low
    that the line "is not the five-year low itself", which it was (222,659, the year 2021's)."""
    import math
    from fractions import Fraction
    try:
        n = int(years)
        t = Fraction(str(threshold)) * n / 100
    except (TypeError, ValueError):
        return ""
    place = {"<": math.ceil(t) - 1, "<=": math.floor(t), ">": math.floor(t), ">=": math.ceil(t) - 1}.get(str(op))
    if place is None or n < 2:
        return ""
    return "the lowest" if place == 0 else "the highest" if place == n - 1 else ""


def _gap_of(source: DataSource, name: str, sig: dict, spec: dict, prefix: str) -> tuple[dict, dict, str]:
    """One condition that does not hold: its gap to its line, as values named <prefix>.gap ..., their units, and the
    sentence. `prefix` is the condition's name (a single condition) or <pattern>.<condition> (the one in the way)."""
    vals, vu = {}, {}
    unit = _gap_unit(source, sig, spec)

    def put(key: str, x, u: str | None) -> bool:
        if _num(x) is None:
            return False
        vals[f"{prefix}.{key}"] = float(x)
        if u:
            vu[f"{prefix}.{key}"] = u
        return True

    when = _iso_date(sig.get("as_of"))
    on = f" on {when}" if when else ""
    if sig.get("active") is None or _num(sig.get("margin")) is None:
        why = sig.get("no_distance") if sig.get("active") is not None else sig.get("no_distance") or "no value"
        words = _no_distance_words(why) if sig.get("active") is not None else _no_value_words(why)
        return vals, vu, (f"{name} has no value: {words}." if sig.get("active") is None else f"{name} does not hold; {words}.")
    put("gap", sig["margin"], unit)
    if sig.get("margin_in") == "series" and put("current", sig.get("current"), unit) and put("line", sig.get("line"), unit):
        # which of the prior years' same-week values the line is, where the rule's own numbers say it
        years, which = _num(sig.get("prior_years")), ""
        if years is not None and years == int(years) and put("prior_years", years, "1"):
            place = _line_is(sig.get("op") or (spec or {}).get("op"), sig.get("threshold", (spec or {}).get("threshold")), years)
            which = (f" ({place} of the same week in the {int(years)} prior years)" if place else
                     f" (one of the same week's values in the {int(years)} prior years)")
        said = (f"{name} does not hold: its series {sig.get('series_id')} stood at {_plain(sig['current'])}{on}, this week's "
                f"line is {_plain(sig['line'])}{which}, the gap is {_plain(sig['margin'])}" + (f" ({unit})" if unit else ""))
    else:
        put("value", sig.get("value"), metric_unit((spec or {}).get("label") or ""))
        reads = f" (it reads {_plain(sig['value'])}{on})" if _num(sig.get("value")) is not None else ""
        said = f"{name} does not hold: its measure is {_plain(sig['margin'])} from its line{reads}"
    if sig.get("on_its_line"):
        said += ", exactly on its line"
    if put("gap_in_typical_moves", sig.get("distance"), "1") and put("typical_move", sig.get("typical_move"), unit):
        said += f", which is {_plain(sig['distance'])} typical weekly moves (one typical move: {_plain(sig['typical_move'])})."
    else:
        said += f"; {_no_distance_words(sig.get('no_distance'))}."
    return vals, vu, said


def _rate(vals: dict, vu: dict, key: str, rate: dict) -> str:
    """One rate of a record, "k of n weeks (pct%)", with its three values named <key>.fired_count, .weeks_count, .pct."""
    k, n = _num((rate or {}).get("k")), _num((rate or {}).get("n"))
    if k is None or n is None:
        return ""
    vals[f"{key}.fired_count"], vals[f"{key}.weeks_count"] = k, n
    vu[f"{key}.fired_count"] = vu[f"{key}.weeks_count"] = "1"
    said = f"{int(k)} of {int(n)} weeks"
    if _num(rate.get("pct")) is not None:
        vals[f"{key}.pct"] = float(rate["pct"])
        said += f" ({_plain(rate['pct'])}%)"
    return said


def _this_weeks_rate(distance) -> str:
    """Which of a record's two rates is this week's: the first is of weeks within one typical weekly move, the second
    of weeks further off. Without it a reader takes the first rate given for the one that applies: gasoline stocks
    were 1.084 moves off on 25 Dec 2026, a further-off week (15 of 395), and the text gave 27 of 83 first (the
    tester's review of the first form)."""
    d = _num(distance)
    if d is None:
        return ""
    return (" This week it is within one typical move: the first rate is this week's." if d <= 1.0 else
            " This week it is further off than one typical move: the second rate is this week's.")


def _pair_record(pattern: str, record: dict, counted_to: str, distance=None) -> tuple[dict, dict, str]:
    """A pattern's own record with this condition in the way: after a forming week, and beside it after a week one
    condition short. Both rates are given either way; whether they are apart is said in words, and which of the two
    is this week's."""
    vals, vu = {}, {}
    if not record or not record.get("passes_gate"):
        if record and record.get("why_none"):
            return vals, vu, "It has no record with this condition in the way."
        return vals, vu, ("Its record is too thin to give rates (too few forming weeks, or too few separate firings)."
                          if record else "It has no record.")
    close = _rate(vals, vu, f"{pattern}.after_forming_week", record.get("after_a_forming_week"))
    far = _rate(vals, vu, f"{pattern}.after_one_short_week", record.get("after_a_one_short_week"))
    to = _iso_date(counted_to)
    said = (f"Its record{' to ' + to if to else ''}: after a week with that condition within one typical weekly move the "
            f"pattern fired within four weeks in {close}; after a week with it further off, in {far}.")
    said += _this_weeks_rate(distance)
    said += (" The two rates are apart beyond their bounds." if record.get("separates") else
             " The two rates are NOT apart beyond their bounds: by its record a near miss of this pattern has told nothing.")
    return vals, vu, said


def _own_record(name: str, record: dict, separates, distance=None) -> tuple[dict, dict, str]:
    """A single condition's record: after a week within one typical move of its line, and after a week further off;
    and which of the two rates is this week's."""
    vals, vu = {}, {}
    if not record:
        return vals, vu, ""
    close = _rate(vals, vu, f"{name}.after_close_week", record.get("after_a_close_week"))
    far = _rate(vals, vu, f"{name}.after_far_week", record.get("after_a_far_week"))
    if not close or not far:
        return vals, vu, ""
    span = (f" from {_iso_date(record.get('from'))} to {_iso_date(record.get('to'))}"
            if _iso_date(record.get("from")) and _iso_date(record.get("to")) else "")
    said = (f"Its record{span}: after a week within one typical weekly move of its line it started firing within four "
            f"weeks in {close}; after a week further off, in {far}.")
    said += _this_weeks_rate(distance)
    said += (" The two rates are apart beyond their bounds." if separates else
             " The two rates are NOT apart beyond their bounds: by its record being close has told nothing.")
    return vals, vu, said


def _fit(parts: list[tuple[str, str, dict, dict]], room: int) -> tuple[str, dict, dict, int]:
    """Write the entries out while they fit in `room` characters: (text, values, units, how many kept their name only).
    An entry is (name, sentence, values, units). One that does not fit keeps its name and gives no values: a figure
    the text does not show is not handed to the model either."""
    def left_out(names: list[str]) -> str:
        return f"Not written out here: {', '.join(names)}." if names else ""

    if sum(len(said) + 1 for _, said, _, _ in parts) > room:
        # not all fit: the line that names the rest needs its own room, and at most it names every entry
        room -= len(left_out([name for name, _, _, _ in parts])) + 1
    text, vals, vu, short = [], {}, {}, []
    used = 0
    for name, said, v, u in parts:
        if used + len(said) + 1 <= room:
            text.append(said)
            vals.update(v)
            vu.update(u)
            used += len(said) + 1
        else:
            short.append(name)
    if short:
        text.append(left_out(short))
    return " ".join(text), vals, vu, len(short)


def _catalogue(source: DataSource) -> tuple[dict, dict, dict]:
    """The catalogue's signals (name -> its entry), the series behind those that have a source, and each pattern's
    own sentence (name -> the catalogue's narrative): ({}, {}, {}) when it cannot be read. The reading then names
    conditions and patterns by their names alone and knows no unit of a measure."""
    try:
        doc = source.action("derived_signals", {"schema": True})
    except ServerError:
        return {}, {}, {}
    schema = doc.get("schema") or {}
    said = {str(c.get("name")): str(c.get("narrative")) for c in doc.get("contradictions") or [] if c.get("name") and c.get("narrative")}
    return schema, {name: list((spec.get("source_hint") or {}).get("series_ids") or []) for name, spec in schema.items()}, said


def forming(source: DataSource, view: str = "patterns", about: str | None = None) -> Reading:
    """What is forming: the server's patterns and the condition in the way of each (view "patterns"), or the single
    conditions close to their line, or those a word names (view "conditions")."""
    body = {"view": "conditions" if view == "conditions" else "patterns"}
    # a subject in either view. In the patterns view it was passed over until 27 Dec 2026: asked "Has TTF followed
    # storage down?" the live model called the patterns with about "gas", the pattern for a gas price falling while
    # storage is tight was one of two the text had no room to write out, and the answer said it could not tell
    # whether the pattern fires (the paid check of the answer review's batch).
    if about and about.strip():
        body["about"] = " ".join(about.lower().split())[:60]
    return _forming(source, body)


def _stem(word: str) -> str:      # stocks and stock, cracks and crack: one word
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _words_of(*texts: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", " ".join(texts).lower().replace("_", " "))}


def _forming(source, body):
    doc = source.outlook()
    schema, behind_of, narratives = _catalogue(source)
    signals, patterns = doc.get("signals") or {}, doc.get("contradictions") or {}
    behind = sorted({sid for name, sig in signals.items() if sig.get("active") is not None
                     for sid in (behind_of.get(name) or ([sig["series_id"]] if sig.get("series_id") else []))})
    shown: list[str] = []        # the conditions the text names, for the note and the units
    subject: list[str] = []      # the conditions of the patterns a subject names (the patterns view)
    told: list[str] = []         # the patterns the text writes out or says fire, for the note
    if body.get("view") == "conditions":
        values, vu, context, title, key = _forming_conditions(source, doc, schema, behind_of, body.get("about"), shown)
        table = []
    else:
        values, vu, context, table = _forming_patterns(source, doc, schema, shown, told, body.get("about"), subject)
        title, key = "What is forming: the server's patterns, and the condition in the way of each", "forming:patterns"
        if body.get("about"):
            title, key = f"{title}; those about {body['about']} first", f"{key}:{body['about']}"
    # the thresholds of the conditions named, and of every condition of a pattern whose sentence the note gives: that
    # sentence quotes them ("refinery utilisation above 92%"), and a number of the note is no value by itself
    legs = [leg for name in told for leg in (patterns.get(name) or {}).get("requires", []) + (patterns.get(name) or {}).get("excludes", [])]
    lines = list(dict.fromkeys(shown + legs))
    values.update(_thresholds(schema, lines))
    vu.update(_threshold_units(schema, lines))
    words = [f"{name}: {schema[name]['desc']}" for name in shown if (schema.get(name) or {}).get("desc")]
    note = ("The conditions named, in the catalogue's own words: " + "; ".join(words) + ".") if words else ""
    # The patterns too: the paid check of 25 Dec 2026 wrote "high_runs_low_gasoline" in five of eight answers, because
    # the reading gave a pattern nothing but its name.
    # Its first sentence only: what the pattern is. The catalogue's later sentences say how often it has been true
    # ("in about 10% of weeks since 1992 ..."), figures that are no value of this reading and would be quoted.
    stories = [f"{name}: {re.split(r'(?<=[.])\s', narratives[name].strip(), maxsplit=1)[0]}" for name in told if narratives.get(name)]
    if stories:
        note = ("The patterns named, in the catalogue's own words: " + " | ".join(stories) + (" " + note if note else "")).strip()
    labels = sorted({(schema.get(name) or {}).get("label", "") for name in shown} - {""})
    units = sorted({u for u in vu.values() if u not in ("1", "percent")})
    if body.get("about") and (body.get("view") == "conditions" or subject):
        # a question about one subject is checked for age, and told its next release, on that subject's series alone
        behind = sorted({sid for name in (shown if body.get("view") == "conditions" else subject) for sid in (behind_of.get(name) or
                         ([signals[name]["series_id"]] if (signals.get(name) or {}).get("series_id") else []))}) or behind
    reading = _reading("forming", "signal_outlook", body, key, title, clock.today(),
                       "as each condition: " + "; ".join(labels + units), behind, values, context, note,
                       value_units=vu, most=FORMING_MAX_CONTEXT)
    reading.table = table
    return reading


def _forming_patterns(source, doc, schema, shown, told, about=None, subject=None):
    signals, patterns = doc["signals"], doc["contradictions"]
    by_state = {state: [n for n, c in patterns.items() if c.get("state") == state] for state, _ in _STATES}
    values = {f"{state}_count": float(len(by_state[state])) for state, _ in _STATES}
    values["patterns_total"] = float(len(patterns))
    # how many could be checked: the paid check of 25 Dec 2026 worked "13" out of 18 and 5 by itself and was sent back
    values["checked_count"] = float(len(patterns) - len(by_state["incomplete"]))
    vu = {k: "1" for k in values}
    counts = (f"Of the server's {len(patterns)} patterns: " + ", ".join(f"{len(by_state[s])} {w}" for s, w in _STATES)
              + f"; {int(values['checked_count'])} could be checked.")
    firing = f"Firing: {', '.join(by_state['firing'])}." if by_state["firing"] else ""
    off = f"Off (more than one condition missing): {', '.join(by_state['off'])}." if by_state["off"] else ""
    # could not be checked: grouped by the condition without a value, each with its reason in fixed words
    # one sentence for each reason, and in it the patterns by the condition without a value: the reason is said once
    # (said once for each condition, five patterns with one reason took the room of a pattern written out)
    groups: dict[str, dict[str, list[str]]] = {}
    for n in by_state["incomplete"]:
        for leg in patterns[n].get("no_value") or [{}]:
            groups.setdefault(_no_value_words(leg.get("why")), {}).setdefault(str(leg.get("leg") or "a condition"), []).append(n)
    unchecked = " ".join("Could not be checked: " + "; ".join(f"{', '.join(names)} ({leg} has no value)" for leg, names in legs.items())
                         + f": {why.replace('its ', 'the condition\'s ', 1) if why.startswith('its ') else why}." for why, legs in groups.items())
    if unchecked:
        unchecked += " A pattern that could not be checked is not quiet. " + SLOW_MEASURES
    closing = " ".join((FORMING_IS, THIS_WEEKS_LINE, NOT_FORECASTS))

    def entry(n: str):
        c = patterns[n]
        legs = c.get("in_the_way") or []
        leg = str((legs[0] if legs else {}).get("leg") or "")
        sig = dict(signals.get(leg) or {}, **{k: v for k, v in (legs[0] if legs else {}).items() if k not in ("leg", "role")})
        state = "FORMING" if c.get("state") == "forming" else "One condition short"
        if (legs[0] if legs else {}).get("role") == "excluded":
            # The pattern needs this condition NOT to hold, and it holds: the server gives how far it is past its line
            # (`beyond`, the move back it needs) and no record. Written as a condition that "does not hold", it read
            # the wrong way round (the tester's review of the first form; no pattern stood so on 25 Dec 2026).
            v, u, unit = {}, {}, _gap_unit(source, sig, schema.get(leg) or {})
            past = ""
            if _num(sig.get("beyond")) is not None:
                v[f"{n}.{leg}.past_its_line_by"] = float(sig["beyond"])
                if unit:
                    u[f"{n}.{leg}.past_its_line_by"] = unit
                past = f": it is past its line by {_plain(sig['beyond'])}" + (f" ({unit})" if unit else "")
            when = _iso_date(sig.get("as_of"))
            gap = (f"{leg} holds, and the pattern needs it NOT to hold{past}{' (as of ' + when + ')' if when else ''}.")
            rv, ru, record = {}, {}, "It has no record with this condition in the way."
        else:
            v, u, gap = _gap_of(source, leg, sig, schema.get(leg) or {}, f"{n}.{leg}")
            rv, ru, record = _pair_record(n, c.get("record") or {}, doc.get("counted_to") or "", sig.get("distance"))
        holds = [x for x in (c.get("requires") or []) if x != leg]
        held = f" ({', '.join(holds)} {'holds' if len(holds) == 1 else 'hold'})" if holds else ""
        return n, f"{state}: {n}{held}. In the way: {gap} {record}", dict(v, **rv), dict(u, **ru), leg

    def nearness(n: str) -> float:
        legs = patterns[n].get("in_the_way") or [{}]
        d = _num(legs[0].get("distance"))
        return d if d is not None else float("inf")

    order = by_state["forming"] + sorted(by_state["one_short"], key=nearness)
    # Every pattern that is forming or one condition short by its name, in a sentence that stays whatever the room:
    # those whose detail did not fit were named only as "Not written out here", which does not say their state, and
    # answers counted five patterns one condition short and named three (the adviser's answer review, questions 096,
    # 097 and 101, 28 Dec 2026; idea 505).
    states_named = " ".join(x for x in (
        f"Forming: {', '.join(by_state['forming'])}." if by_state["forming"] else "",
        f"One condition short, nearest first: {', '.join(sorted(by_state['one_short'], key=nearness))}." if by_state["one_short"] else "") if x)
    # A subject: the patterns whose own name, or one of whose conditions (by its name and the catalogue's words for
    # it), holds every word of it, as whole words. Each is named with its state, and those that are forming or one
    # condition short are written out before the others, so the room goes to what was asked about.
    named = ""
    if about:
        tokens = [_stem(w) for w in re.findall(r"[a-z0-9]+", about)]

        def hay(n: str) -> set[str]:
            legs = (patterns[n].get("requires") or []) + (patterns[n].get("excludes") or [])
            return _words_of(n, *(f"{leg} {(schema.get(leg) or {}).get('desc') or ''} {(schema.get(leg) or {}).get('label') or ''}" for leg in legs))

        matched = [n for n in patterns if tokens and all(t in hay(n) for t in tokens)]
        words = dict(_STATES)
        named = (f"About '{about}': " + "; ".join(f"{n} ({words.get(patterns[n].get('state'), 'off')})" for n in matched) + "."
                 if matched else f"No pattern of the catalogue is about '{about}'.")
        order = [n for n in order if n in matched] + [n for n in order if n not in matched]
        told.extend(n for n in matched if n not in by_state["firing"])
        if subject is not None:
            subject.extend(dict.fromkeys(leg for n in matched for leg in (patterns[n].get("requires") or []) + (patterns[n].get("excludes") or [])))
    entries = [entry(n) for n in order]
    fixed = " ".join(x for x in (counts, named, firing, states_named, unchecked, off, closing) if x)
    none = "" if order else "Nothing is forming and no pattern is one condition short."
    detail, v, u, _ = _fit([(n, said, vals, units) for n, said, vals, units, _ in entries],
                           FORMING_MAX_CONTEXT - len(fixed) - len(none) - 8)
    values.update(v)
    vu.update(u)
    shown.extend(leg for n, _, vals, _, leg in entries if leg and any(k.startswith(f"{n}.") for k in v))
    told.extend(n for n in by_state["firing"] + [n for n, _, _, _, _ in entries if any(k.startswith(f"{n}.") for k in v)] if n not in told)
    context = " ".join(x for x in (counts, named, firing, states_named, none, detail, unchecked, off, closing) if x)
    table = [["Pattern", "State", "In the way", "Gap to its line", "In typical weekly moves"]]
    for state, word in _STATES:
        for n in by_state[state]:
            c = patterns[n]
            legs = c.get("in_the_way") or []
            def named(x: dict) -> str:      # a condition the pattern excludes is in the way because it HOLDS
                return f"{x.get('leg')} (holds; the pattern needs it not to)" if x.get("role") == "excluded" else str(x.get("leg"))

            if state in ("forming", "one_short") and legs and legs[0].get("role") == "excluded":
                table.append([n, word, named(legs[0]),
                              f"past its line by {_plain(legs[0]['beyond'])}" if _num(legs[0].get("beyond")) is not None else "", "not given"])
            elif state in ("forming", "one_short") and legs:
                table.append([n, word, str(legs[0].get("leg")), _plain(legs[0]["margin"]) if _num(legs[0].get("margin")) is not None else "",
                              _plain(legs[0]["distance"]) if _num(legs[0].get("distance")) is not None else "not given"])
            elif state == "incomplete":
                table.append([n, word, ", ".join(f"{x.get('leg')} (no value)" for x in c.get("no_value") or []), "", ""])
            else:
                table.append([n, word, ", ".join(named(x) for x in legs), "", ""])
    return values, vu, context, table


def _forming_conditions(source, doc, schema, behind_of, about, shown):
    signals = doc["signals"]
    active = [n for n, s in signals.items() if s.get("active")]
    near = [n for n, s in signals.items() if not s.get("active") and _num(s.get("distance")) is not None and s["distance"] <= 1.0]
    close = [n for n in near if signals[n].get("close")]          # the server's word: within a move AND the record separates
    values = {"conditions_total": float(len(signals)), "holding_count": float(len(active)), "close_count": float(len(close)),
              "within_one_move_count": float(len(near)),
              "with_a_distance_count": float(sum(1 for s in signals.values() if _num(s.get("distance")) is not None))}
    vu = {k: "1" for k in values}

    def one(n: str):
        sig, spec = signals[n], schema.get(n) or {}
        if sig.get("active"):
            v, u = {}, {}
            unit = _gap_unit(source, sig, spec)
            past = ""
            if _num(sig.get("beyond")) is not None:
                v[f"{n}.past_its_line_by"] = float(sig["beyond"])
                if unit:
                    u[f"{n}.past_its_line_by"] = unit
                past = f", past its line by {_plain(sig['beyond'])}" + (f" ({unit})" if unit else "")
            when = _iso_date(sig.get("as_of"))
            return n, f"{n} holds now{past}{' (as of ' + when + ')' if when else ''}.", v, u
        v, u, gap = _gap_of(source, n, sig, spec, n)
        rv, ru, record = _own_record(n, sig.get("record") or {}, sig.get("separates"), sig.get("distance"))
        return n, " ".join(x for x in (gap, record) if x), dict(v, **rv), dict(u, **ru)

    if about:
        def stem(word: str) -> str:      # stocks and stock, cracks and crack: one word
            return word[:-1] if len(word) > 3 and word.endswith("s") else word

        tokens = [stem(w) for w in re.findall(r"[a-z0-9]+", about)]

        def hay(n: str) -> set[str]:
            # the WORDS of the condition's own name and of the catalogue's words for it: the same on every source (a
            # series' name is not in a recording for every series, so matching on it would differ between a frozen
            # run and a live one). Whole words: as a run of letters "gas" found the five gasoline conditions before
            # the two on EU gas storage (the tester's review of the first form).
            spec = schema.get(n) or {}
            text = " ".join((n, str(spec.get("desc") or ""), str(spec.get("label") or ""))).lower()
            return {stem(w) for w in re.findall(r"[a-z0-9]+", text.replace("_", " "))}

        matched = [n for n in signals if tokens and all(t in hay(n) for t in tokens)]
        if not matched:
            raise ServerError(f"no condition of the catalogue is about '{about}': try one plain word (gasoline, distillate, "
                              "crude, cushing, crack, brent, freight, gas, weather) or leave it out")

        def rank(n: str):
            s = signals[n]
            d = _num(s.get("distance"))
            return (1 if s.get("active") else 0 if d is not None else 2, d if d is not None else 0.0, n)

        chosen = sorted(matched, key=rank)
        head = (f"{len(matched)} of the server's {len(signals)} conditions {'is' if len(matched) == 1 else 'are'} about '{about}'"
                + (f"; the {FORMING_CONDITIONS} nearest to their line that do not hold come first" if len(matched) > FORMING_CONDITIONS else "") + ".")
        values["matched_count"] = float(len(matched))
        vu["matched_count"] = "1"
        title, key = f"Conditions about {about}: how far each is from its line", f"forming:conditions:{about}"
        parts = [one(n) for n in chosen[:FORMING_CONDITIONS]]
        rest = chosen[FORMING_CONDITIONS:]
    else:
        head = (f"Of the server's {len(signals)} conditions {len(active)} hold now. {len(near)} that do not hold are within "
                f"one typical weekly move of their line; for {len(close)} of them the record tells such weeks from others.")
        title, key = "Conditions within one typical weekly move of their line", "forming:conditions"
        parts = [one(n) for n in close + [n for n in near if n not in close]]
        rest = []
    closing = " ".join((THIS_WEEKS_LINE, NOT_FORECASTS))
    more = f"Also about it, not written out: {', '.join(rest)}." if rest else ""
    none = "" if parts else "No condition that does not hold is within one typical weekly move of its line."
    detail, v, u, _ = _fit(parts, FORMING_MAX_CONTEXT - len(head) - len(more) - len(closing) - len(none) - 8)
    values.update(v)
    vu.update(u)
    shown.extend(n for n, _, vals, _ in parts if not vals or any(k in v for k in vals))
    return values, vu, " ".join(x for x in (head, none, detail, more, closing) if x), title, key


def _years(body: dict, default: int = 3) -> int:
    try:
        return max(1, round((dt.date.fromisoformat(body["end"]) - dt.date.fromisoformat(body["start"])).days / 365.25))
    except (KeyError, ValueError):
        return default


REBUILD = {
    "percentile": lambda s, b: _percentile(s, b, _years(b)),
    # The snapshot is read AGAIN: re-sending the body would re-run the rules over the very metric values being
    # checked (a planted crack_321_z of 0.5697 rebuilt as 0.5697 and matched: the adversary, 21 Nov 2026).
    "signals": lambda s, b: signals(s),
    "seasonal": _seasonal,
    "report": _report,
    "describe": _describe,
    "events": _events,
    "maintenance": _maintenance,
    "changes": _changes,
    "history": _history,
    # the outlook is read AGAIN, as the snapshot is for the signals
    "forming": _forming,
}
for _tool, _fn in {"stats": stats, "volatility": volatility, "returns": returns, "breakpoints": breakpoints,
                   "outliers": outliers, "unit_root": unit_root, "acf": acf, "bubble_test": bubble_test,
                   "seasonality": seasonality, "hp_filter": hp_filter, "spread_stats": spread_stats,
                   "rolling_correlation": rolling_correlation, "correlation": correlation,
                   "cointegration": cointegration, "var": var}.items():
    REBUILD[_tool] = (lambda fn: lambda s, b: fn.rebuild(s, b, _years(b)))(_fn)


def rebuild(source: DataSource, reading: Reading) -> Reading | None:
    """The reading again, from the same request sent again. None when the server now refuses it."""
    req = reading.request or {}
    fn = REBUILD.get(req.get("tool"))
    if fn is None:
        return None
    try:
        return fn(source, req["body"])
    except ServerError:
        return None
