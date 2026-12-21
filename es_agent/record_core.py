"""The record: what followed the earlier times a condition held.

A signal says a threshold was crossed. The second look is what happened after the earlier times it was crossed:
how often, what the price did over the next week, two weeks, month and three months, and what the price usually
does over the same stretch. This module turns that event study into a reading.

The arithmetic is `backtest.run`: es_agent/backtest.py is the file `backtest.py` of the EnergyScope MCP package
(energyscope-mcp 2.16.1), byte for byte, so an answer on the page and the same call made by a reader's own agent
through the MCP tool `signal_backtest` give the same figures. The rule is evaluated on each day with the values of
that day and earlier, firings close together count as one episode, an episode is scored over a stretch only when
the whole stretch after it exists, and the usual change over the same stretch is given beside every result.

Why 2.16.1. The first draft of this module (19 Dec 2026) copied 2.16.0, and an independent review of it found
two faults in the study itself: a weekly stock figure was dated by the Friday that ends its week, though EIA
publishes it the Wednesday after, so each stretch began three trading days before anyone had the number (moved
to when the figure was known, "WTI a month after low crude stocks" went from -2.26% to +0.11%); and the freight
record's usual change was taken over all of Brent's history instead of the freight series' own years. Both were
corrected in the MCP package the same day, and this module carries that file.

What is written here: the reading (its values, their names and units, the table the page shows, the sentence of
context), the condition in plain words, the gap in the table (the median shown minus the usual shown), and the
guards in `explain` (a history that begins too late for the rule, a price series that begins after the first
episode, a stretch that starts on a price of zero or less).

Seven conditions have a record. The MCP tool has an eighth, `cushing_tight`; its own note says the replay does not
yet test the rule the server fires ("treat these results as non-evidence"), so it is not offered here.

The prose check and this reading. A plain number in a reading's context may be written by the model as any kind
of figure, so the context holds no digits but the reading's own values and its dates: the stretches and the
episode gap are written in words there and carried as values named with their noun (`after_1m.trading_days`,
`episode_gap_days`), which may be written only with that noun.

One date. A record is taken as of one date (`cut`): every series it reads is cut there. Until 21 Dec 2026 each
series ran to its own last date, so the record of one morning could not be asked for again in the afternoon.

This file has no import of the agent's own but backtest.py, which sits beside it. The EnergyScope Flight server
carries both byte for byte (`flight/record_core.py`, `flight/backtest.py`, its action `record`), which the Excel
add-in's ES.Record asks: the page, the server and a workbook give one record. `record_controls.py` pins the hashes.
"""

from __future__ import annotations

import datetime as dt
import statistics

try:
    from . import backtest
except ImportError:   # the server carries this file beside backtest.py, outside a package
    import backtest

# The condition of each record in plain words, as backtest.run evaluates it. No digits: see the module's last note.
_BELOW_RANGE = "{what} below every level of the same week in the previous five years"
_Z_HIGH = "{what} more than three standard deviations above its own average of all earlier days"
RULES: dict[str, str] = {
    "distillate_undersupplied": _BELOW_RANGE.format(what="US distillate stocks"),
    "gasoline_undersupplied": _BELOW_RANGE.format(what="US gasoline stocks"),
    "crude_undersupplied": _BELOW_RANGE.format(what="US commercial crude stocks"),
    "crack_extreme": _Z_HIGH.format(what="the 3-2-1 crack spread"),
    "gasoline_crack_extreme": _Z_HIGH.format(what="the gasoline crack spread"),
    "diesel_crack_extreme": _Z_HIGH.format(what="the distillate crack spread"),
    "freight_extreme": _Z_HIGH.format(what="the tanker freight proxy (the BWET fund)"),
}
SIGNALS = tuple(RULES)
TARGET_WORDS = {"PET.RWTC.D": "the WTI spot price", "PET.RBRTE.D": "the Brent spot price"}

# How the server's live signal of the same name differs (flight_server.py, read 19 Dec 2026): the stock signals
# fire under the 20th percentile of the same week, plus or minus two weeks, of five years; the crack z-scores use
# another window and, for the two cracks with a gasoline leg, New York Harbor gasoline where the record uses the
# Gulf Coast. Each rule held on days the other did not (the review replayed both over the frozen data).
_LIVE = {
    "seasonal_low": "The server's live signal of the same name is a different rule (the bottom fifth of the same weeks' "
                    "range): each can hold without the other.",
    "z": "The server's live signal of the same name is a different rule (its score is measured another way): each can "
         "hold without the other.",
    "z_gasoline": "The server's live signal of the same name is a different rule (its score is measured another way, and it "
                  "prices gasoline at New York Harbor where this record uses the Gulf Coast): each can hold without the other.",
}

# Trading days of the price, the name of the values, the words (no digits: they go into the context).
HORIZONS = ((5, "1w", "one week"), (10, "2w", "two weeks"), (21, "1m", "one month"), (63, "3m", "three months"))
TABLE_WORDS = {"1w": "1 week", "2w": "2 weeks", "1m": "1 month", "3m": "3 months"}
LOW_CONFIDENCE = backtest.LOW_CONF_N
LATE_START_DAYS = 400         # a history that begins this long after the record's own start is not the record's
_WORDS = {5: "five", 6: "six", 35: "thirty-five", 104: "one hundred and four", 250: "two hundred and fifty"}


def _iso(p: str) -> str:
    return f"{p[:4]}-{p[4:6]}-{p[6:8]}"


def _day(p: str) -> dt.date:
    return dt.date(int(p[:4]), int(p[4:6]), int(p[6:8]))


def _legs(signal: str) -> list[str]:
    spec = backtest.SIGNALS[signal]
    if "crack" in spec:
        return [s for s in backtest._CRACK_LEGS[spec["crack"]][:3] if s]
    return [spec["series"]]


class _Feed:
    """The study's `fetch`: series from `history`, cut at `as_of`. Each series is read once and kept, so the guards
    read the very rows the study read."""

    def __init__(self, history, as_of: dt.date | None = None):
        self.history, self.as_of, self.full, self.seen = history, as_of, {}, {}

    def rows(self, sid: str) -> list:
        if sid not in self.full:
            self.full[sid] = list(self.history(sid, None))
        return [r for r in self.full[sid] if self.as_of is None or r[0] <= self.as_of]

    def __call__(self, series_ids, start):
        since = dt.date.fromisoformat(start) if start else None
        out = {}
        for sid in series_ids:
            out[sid] = [(d.strftime("%Y%m%d"), v) for d, v in self.rows(sid) if since is None or d >= since]
            self.seen[sid] = out[sid]
        return out


def cut(history, signal: str) -> dt.date | None:
    """The date a record is taken as of when none is given: the earliest of the last dates of the series it reads
    (the condition's own series and the price it is measured on). Every series is cut there. A record is then one
    computation for one date, which the server and a workbook can repeat exactly: a single date cannot say which
    figures had been published by then, and series cut at their own last dates would differ from one day to the
    next as the slower series caught up. For a record of weekly stocks it is the date of the latest stock figure."""
    if signal not in RULES:
        return None
    spec = backtest.SIGNALS[signal]
    ids = _legs(signal) + ([] if spec["target"] == "self" else [spec["target"]])
    lasts = [rows[-1][0] for rows in (list(history(sid, None)) for sid in ids) if rows]
    return min(lasts) if lasts else None


def _signed(x: float, pct: bool) -> str:
    return f"{x:+.2f}%" if pct else f"{x:+.2f}"


def _in_words(n: int) -> str:
    return _WORDS.get(n, str(n))


def compute(history, name_of, signal: str, as_of: dt.date | None = None) -> tuple[dict | None, str]:
    """The record as plain data (the fields of a reading, and `as_of`), or None with the reason: an unknown
    condition, no data, a history that begins too late, no earlier episode, a price series that cannot score the
    episodes. The reason is what the model is told.

    `history(series_id, since)` gives a series' rows from `since` on (None: all of it), oldest first, as (date,
    value). `name_of(series_id)` gives a series' name, or None. `as_of` cuts every series at that date; without
    it, or with a later one, the record is taken as of `cut(history, signal)`. The `as_of` returned is the date
    the record was taken as of."""
    if signal not in RULES:
        return None, f"There is no record for {signal}. The conditions with a record: {', '.join(SIGNALS)}."
    spec = backtest.SIGNALS[signal]
    legs = _legs(signal)
    weekly_stock = spec["kind"] == "seasonal_low"
    feed = _Feed(history, None)
    target = None if spec["target"] == "self" else spec["target"]
    # One date for every series (see `cut`): the earliest of their last dates. A later date that is asked for is
    # brought back to it, or each series would run to its own end again and the record could not be repeated.
    asked = as_of
    lasts = [feed.rows(sid)[-1][0] for sid in legs + ([target] if target else []) if feed.rows(sid)]
    natural = min(lasts) if lasts else None
    as_of = natural if as_of is None or (natural is not None and as_of > natural) else as_of
    feed.as_of = as_of
    # The condition's own series may run past that date (tanker freight is daily, the spot price it is measured on
    # comes days later). The record then says so: it is the record of an earlier day, not of the latest figure.
    ends = [own[-1] for own in ([d for d, _ in feed.full.get(sid, []) if asked is None or d <= asked] for sid in legs) if own]
    runs_to = max(ends) if ends else None
    aged = (f" The record is taken as of {as_of}, the last day every series it reads has a value; the condition's own "
            f"series runs to {runs_to}, and what it did after {as_of} is not in this record."
            if runs_to and as_of and runs_to > as_of else "")

    firsts = {}
    for sid in legs:
        since = dt.date.fromisoformat(spec["start"]) if spec.get("start") else None
        rows = [r for r in feed.rows(sid) if since is None or r[0] >= since]
        if not rows:
            return None, f"No data for {sid}, which the record of {signal} is computed from."
        firsts[sid] = rows[0][0]
    begins = max(firsts.values())
    if spec.get("start") and (begins - dt.date.fromisoformat(spec["start"])).days > LATE_START_DAYS:
        late = max(firsts, key=firsts.get)
        return None, (f"The history of {late} begins on {begins}, too late for this record, which is taken from "
                      f"{spec['start']}. No record is given on a shorter history.")

    try:   # the MCP tool's own call: its defaults, nothing passed but the stretches (which are its defaults too)
        res = backtest.run(signal, feed, horizons=tuple(h for h, _, _ in HORIZONS))
    except (KeyError, ValueError, IndexError, ZeroDivisionError, TypeError, statistics.StatisticsError) as e:
        return None, f"The record of {signal} could not be computed from the data ({type(e).__name__})."
    if "error" in res or not res.get("latest_date"):
        return None, f"The record of {signal} could not be computed from the data."
    episodes = [_iso(d) for d in res.get("episode_dates") or []]
    scored = res.get("horizons_trading_days") or {}
    if not episodes:
        return None, f"The condition of {signal} has not held before in the data: there is no earlier episode."
    pct = res["unit"] == "pct"
    lag = int(res.get("known_after_days") or 0)   # a weekly stock figure is dated when it was known: this many days on
    below_zero: list[str] = []
    if target:
        prices = feed.seen.get(target) or []
        if not prices:
            return None, f"No data for {target}, the price the record of {signal} measures."
        if _iso(prices[0][0]) > episodes[0]:
            return None, (f"{target} begins on {_iso(prices[0][0])}, after the first episode ({episodes[0]}): the record "
                          "cannot score the earlier episodes on it.")
        # Each stretch's first and last price, as the study takes them. A stretch that STARTS on a price of zero or
        # less would turn a rise into a fall (a percent of a negative base): no record then. One that ENDS on such a
        # price (WTI on 2020-04-20) is a fall of more than the whole price: the median and the share higher read
        # it rightly as a fall, and the context names the day.
        days_of, level = [d for d, _ in prices], [v for _, v in prices]
        for e in res["episode_dates"]:
            i = next((j for j, d in enumerate(days_of) if d >= e), None)
            if i is None:
                continue
            if any(i + h < len(level) for h, _, _ in HORIZONS) and level[i] <= 0:
                return None, (f"The stretch after the episode of {_iso(e)} starts on a price of zero or less, so a percent "
                              "change over it means nothing. No record is given.")
            below_zero += [_iso(days_of[i + h]) for h, _, _ in HORIZONS if i + h < len(level) and level[i + h] <= 0]
    if not scored:
        return None, (f"The condition of {signal} has held {len(episodes)} time(s), too recently for any stretch after it "
                      "to be complete: there is nothing to score yet.")

    rising = res["thesis_direction"] == "up"
    named = name_of(target) if target else None
    target_name = TARGET_WORDS.get(target) or (named or target) if target else "the spread itself"
    unit = "percent" if pct else "Dollars per Barrel"
    suffix = "_pct" if pct else ""
    way = "higher" if rising else "lower"
    figure = lambda p: _day(p) - dt.timedelta(days=lag)   # noqa: E731  the date of the figure itself

    values: dict[str, float] = {"episode_count": float(len(episodes)), "holds_now": 1.0 if res["holds_on_latest"] else 0.0,
                                "episode_gap_days": float(res["min_gap_days"])}
    vu: dict[str, str] = {"holds_now": "1"}
    table = [["After", "Median change", "Usual change", "Gap", f"{way.capitalize()} in", "Episodes scored (not overlapping)"]]
    told, counts = [], []
    for days, name, words in HORIZONS:
        st = scored.get(str(days))
        if not st:
            continue
        k = 100.0 if pct else 1.0
        median, usual = round(st["median"] * k, 2) + 0.0, round(st["base_rate_median"] * k, 2) + 0.0
        gap = round(median - usual, 2) + 0.0
        share = round(st["hit_rate"] * 100, 2)
        apart = st["n_clusters"]   # among the episodes scored: those that begin at least the stretch after the last counted
        pre = f"after_{name}."
        values.update({pre + "trading_days": float(days), pre + "median_change" + suffix: median,
                       pre + "usual_median_change" + suffix: usual, pre + f"{way}_share_pct": share,
                       pre + "episode_count": float(st["n"]), pre + "separate_count": float(apart)})
        if not pct:
            vu[pre + "median_change"] = vu[pre + "usual_median_change"] = unit
        counts.append(st["n"])
        table.append([f"{TABLE_WORDS[name]} ({days} trading days)", _signed(median, pct), _signed(usual, pct),
                      _signed(gap, pct), f"{share:.0f}% of episodes", f"{st['n']} ({apart})"])
        told.append(f"after {words} a median change of {_signed(median, pct)} against a usual {_signed(usual, pct)}, "
                    f"{way} in {share:.0f}% of {st['n']} episodes")

    first_figure = figure(res["first_date"])
    latest_figure = figure(res["latest_date"])
    if weekly_stock:   # the first week with five earlier years in the data
        known = [(_day(d) + dt.timedelta(days=lag)).strftime("%Y%m%d") for d, _ in feed.seen[legs[0]]]   # as the study dates them
        testable = next((figure(d) for d in known if int(d[:4]) >= int(res["first_date"][:4]) + 5), None)
        needs = "five earlier years"
        dated = (f"Each episode is dated from the day its first figure was known, {_in_words(lag)} days after the week it "
                 "describes (the figure is published on the Wednesday after that week, a day later in a holiday week).")
    else:
        testable = _day(res["first_testable_date"]) if res.get("first_testable_date") else None
        needs = f"{_in_words(backtest.MIN_OBS)} earlier days"
        dated = "Each episode is dated by the day whose closing prices first met the condition."
    live = _LIVE["seasonal_low"] if weekly_stock else _LIVE["z_gasoline" if spec.get("crack") in ("321", "gasoline") else "z"]
    usual_from = _iso(feed.seen[target][0][0]) if target else first_figure.isoformat()
    measured = f"What {target_name} did afterwards" if target else "What the spread itself did afterwards"
    context = (
        f"The condition: {RULES[signal]}. The data begin on {first_figure}"
        + (f" and the condition could first be tested on {testable} (it needs {needs})" if testable else "")
        + f". To {latest_figure} it held in {len(episodes)} episodes (firings {_in_words(res['min_gap_days'])} days apart or "
        f"less count as one episode); the latest began on {episodes[-1]}. On the latest figure, {latest_figure}, the "
        f"condition {'holds' if res['holds_on_latest'] else 'does not hold'}.{aged} {dated} {live} {measured}, "
        f"{'in percent' if pct else 'in dollars per barrel'}, beside its usual change over the same number of trading "
        f"days (the median of every such stretch since {usual_from}): " + "; ".join(told) + ". Each stretch starts when "
        "the condition first held, and the condition may go on holding during it. An episode is scored over a stretch "
        "only when the whole stretch after it exists, and episodes closer together than the stretch share days: the "
        "table gives how many do not overlap. "
        + (f"A stretch ends on a price below zero ({', '.join(sorted(set(below_zero)))}): it is counted as a fall. "
           if below_zero else "")
        + f"The last episodes began on: {', '.join(episodes[-12:])}. This is a record of the past and not a forecast.")

    # What makes a record thin, written by code so the model cannot leave it out (prose.CODE_CAVEATS: "Thin record: ").
    thin = []
    if max(counts) < LOW_CONFIDENCE:
        thin.append(f"only {max(counts)} episodes are scored, too few to lean on")
    years = [d[:4] for d in episodes]
    top = max(sorted(set(years)), key=years.count)
    if years.count(top) / len(years) > 0.5:   # more than half: one year, and no tie is possible
        values[f"episode_count_begun_in_{top}"] = float(years.count(top))
        thin.append(f"{years.count(top)} of the {len(years)} episodes began in {top}, close to a single period of history")

    # A record may be looked up because the server's signal of the same name fired, which is another rule: when the
    # record's own condition does not hold on the latest figure, code says so, so the episodes are not read as "times
    # like now" (an independent review, 19 Dec 2026: the two rules differed in 26 of 218 fired weeks for crude).
    if not res["holds_on_latest"]:
        thin.append(f"the record's condition does not hold on the latest figure ({latest_figure}): it counts the earlier "
                    "times it did")
    lead = "Thin record: " if max(counts) < LOW_CONFIDENCE or years.count(top) / len(years) > 0.5 else "Not holding now: "
    ids = list(dict.fromkeys(legs + ([target] if target else [])))
    return dict(
        as_of=as_of, key=f"record:{signal}", title=f"What followed the earlier times: {RULES[signal]}",
        period=latest_figure, units=unit, series_ids=ids, values=values, value_units=vu, table=table,
        note=("A record of the past, not a forecast. Compare each median change with the usual change beside it, not "
              "with zero, and say how many episodes it rests on."),
        context=context, counter=lead + "; ".join(thin) + "." if thin else ""), ""
