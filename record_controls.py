"""Control for the record (es_agent/record.py): what followed the earlier times a condition held.

    python record_controls.py        # exit 1 if any expectation below is not met

No model, no lake, no cost. It says four things.

1. es_agent/backtest.py is the EnergyScope MCP package's file (2.16.1), byte for byte.
2. A stock record on stand-in data with a hand-worked answer: which dips are episodes (not one with too few earlier
   years; two dips close together are one; one too recent is an episode but is not scored), that every stretch
   starts on the day the figure was known and not on the week it describes (a price move placed between the two
   must not be counted), the median change, a usual change that is not zero, the share higher, the table and the
   whole text of the context.
3. A crack record (its own spread as the price, in dollars, the claim a fall) and a freight record (a price with
   more history than the signal), each with a hand-worked answer.
4. Changed data give the changed answer, and a record that cannot be given says why.

A first version of this control ran one record on a price whose usual change was always zero; an independent
review (19 Dec 2026) changed twenty things in record.py and backtest.py without turning it red. Each of those is
now covered by a figure or a sentence below.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import sys

from es_agent import backtest, record
from es_agent.models import SeriesHit

FAILS: list[str] = []


def check(ok: bool, what: str, detail: str = "") -> None:
    print(("ok    " if ok else "FAIL  ") + what + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILS.append(what)


# ---- 1. the copy -----------------------------------------------------------------------------------------------
MCP_VERSION, MCP_SHA256 = "2.16.1", "6e55bbfc2c479bf622a5c478d0751bfb9d7357ce800d72b670bc7c85b2339de6"   # LF line ends
with open(backtest.__file__, "rb") as f:
    copied = f.read().replace(b"\r\n", b"\n")
check(hashlib.sha256(copied).hexdigest() == MCP_SHA256,
      f"es_agent/backtest.py is the file of energyscope-mcp {MCP_VERSION}, byte for byte: nothing added, nothing changed")
# The EnergyScope server carries es_agent/record_core.py and backtest.py byte for byte (flight/, action `record`, the
# add-in's ES.Record) and pins the same hashes in its own test. Change both or neither.
RECORD_CORE_SHA256 = "9cfa055a3e4fb740fe0b142383122b8d859ddc405e8af3deecf93123fbd20079"   # LF line ends
with open("es_agent/record_core.py", "rb") as f:
    core = hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()
check(core == RECORD_CORE_SHA256, "record_core.py is the file the server carries (its hash is pinned there too)", core)
check(backtest.EIA_WEEKLY_KNOWN_AFTER_DAYS == 6 and all(backtest.SIGNALS[s].get("known_after_days") == 6 for s in (
    "crude_undersupplied", "gasoline_undersupplied", "distillate_undersupplied")),
    "that file dates a weekly stock figure six days after its week: the Thursday, by when it has been published")

# ---- stand-in data ---------------------------------------------------------------------------------------------
D = dt.date
END = D(2026, 11, 20)   # a Friday


def fridays(first: dt.date, last: dt.date = END) -> list[dt.date]:
    return [first + dt.timedelta(days=7 * i) for i in range((last - first).days // 7 + 1)]


def weekdays(first: dt.date, last: dt.date = END) -> list[dt.date]:
    return [d for d in (first + dt.timedelta(days=i) for i in range((last - first).days + 1)) if d.weekday() < 5]


class Stub:
    def __init__(self, data: dict[str, list[tuple[dt.date, float]]]):
        self._data = data

    def meta(self, sid):
        return SeriesHit(series_id=sid, name=sid, units="u", frequency=sid[-1]) if sid in self._data else None

    def history(self, sid, start=None):
        return [(d, v) for d, v in self._data.get(sid, []) if start is None or d >= start]


DRIFT = 0.0002   # the price's rise each trading day, so its usual change over a stretch is not zero


def stock_data(dips, jumps, early=(), first_price=D(1990, 1, 1), stocks="PET.WCESTUS1.W", price="PET.RWTC.D"):
    """Weekly stocks of 100 with dips to 90 on the given Fridays. A daily price that rises DRIFT a day and jumps 5%
    three trading days after each date in `jumps`, and 50% on each date in `early` (exactly)."""
    days = weekdays(first_price)
    at = [days.index(next(x for x in days if x >= s)) + 3 for s in jumps]
    big = [days.index(e) for e in early]
    level, rows = 100.0, []
    for i, d in enumerate(days):
        level *= (1 + DRIFT) * (1.05 ** at.count(i)) * (1.5 ** big.count(i))
        rows.append((d, level))
    return {stocks: [(d, 90.0 if d in dips else 100.0) for d in fridays(D(1990, 1, 5))], price: rows}


def pct(x: float) -> float:
    return round(round(x, 4) * 100, 2)   # the study keeps four places of the fraction; the reading two of the percent


TOO_EARLY = D(1992, 3, 6)                            # two earlier years only: not below "the previous five years"
FIRST, FIRST_AGAIN = D(2000, 3, 3), D(2000, 3, 17)   # 14 days apart: one episode
SECOND = D(2000, 5, 5)                               # 49 days after the last dip of the first: a new episode
THIRD = D(2010, 9, 3)
NOW = END                                            # known six days later, after the price's last day: not scored
KNOWN = {d: d + dt.timedelta(days=backtest.EIA_WEEKLY_KNOWN_AFTER_DAYS) for d in (FIRST, SECOND, THIRD, NOW)}   # the Thursday after
dips = [TOO_EARLY, FIRST, FIRST_AGAIN, SECOND, THIRD, NOW]
jumps = [KNOWN[FIRST], KNOWN[SECOND], KNOWN[THIRD]]

# ---- 2. a stock record ---------------------------------------------------------------------------------------------
# Between the Friday of each week and the Thursday its figure was known, the price jumps 50%. A study that started
# the stretch on the Friday (as energyscope-mcp 2.16.0 did) would count it; this one must not.
BEFORE_KNOWN = [FIRST + dt.timedelta(days=4), SECOND + dt.timedelta(days=4), THIRD + dt.timedelta(days=4)]
source = Stub(stock_data(dips, jumps, early=BEFORE_KNOWN))
r, why = record.explain(source, "crude_undersupplied")
check(r is not None and why == "", "the stand-in data gives a stock record", why)
if r is not None:
    v = r.values
    one = {h: pct(1.05 * (1 + DRIFT) ** h - 1) for h in (5, 10, 21, 63)}       # a stretch holding one 5% jump
    usual = {h: pct((1 + DRIFT) ** h - 1) for h in (5, 10, 21, 63)}            # a stretch holding none
    check(one[5] == 5.11 and usual[5] == 0.1 and one[63] == 6.33 and usual[63] == 1.27, "the hand-worked figures", str((one, usual)))
    check(v["episode_count"] == 4 and v["holds_now"] == 1 and v["episode_gap_days"] == 35,
          "four episodes (the early dip is none, two dips 14 days apart are one, 49 days later is another, the one "
          "just published counts), the condition holds now, the episode gap is 35 days", str(v))
    for h, name in ((5, "1w"), (10, "2w"), (21, "1m"), (63, "3m")):
        pre = f"after_{name}."
        check(v[pre + "trading_days"] == h and v[pre + "episode_count"] == 3,
              f"{name}: {h} trading days, three episodes scored; the one just published has no stretch after it")
        check(v[pre + "median_change_pct"] == one[h], f"{name}: a median change of {one[h]:+.2f}%: one 5% jump and the drift; "
              "the 50% jump before the figure was known is not in it", str(v[pre + "median_change_pct"]))
        check(v[pre + "usual_median_change_pct"] == usual[h], f"{name}: a usual change of {usual[h]:+.2f}%, the drift alone",
              str(v[pre + "usual_median_change_pct"]))
        check(v[pre + "higher_share_pct"] == 100, f"{name}: higher after every scored episode")
    check(v["after_1w.separate_count"] == 3 and v["after_3m.separate_count"] == 2,
          "not overlapping, among the three scored: three at a week; at three months the second starts inside the first's stretch")
    check(set(v) == {"episode_count", "holds_now", "episode_gap_days"} | {f"after_{n}.{k}" for n in ("1w", "2w", "1m", "3m") for k in (
        "trading_days", "median_change_pct", "usual_median_change_pct", "higher_share_pct", "episode_count", "separate_count")},
        "its values are these and no others: no gap, no quarter marks, no year as a value", str(sorted(v)))
    check(r.table == [
        ["After", "Median change", "Usual change", "Gap", "Higher in", "Episodes scored (not overlapping)"],
        ["1 week (5 trading days)", "+5.11%", "+0.10%", "+5.01%", "100% of episodes", "3 (3)"],
        ["2 weeks (10 trading days)", "+5.21%", "+0.20%", "+5.01%", "100% of episodes", "3 (3)"],
        ["1 month (21 trading days)", "+5.44%", "+0.42%", "+5.02%", "100% of episodes", "3 (3)"],
        ["3 months (63 trading days)", "+6.33%", "+1.27%", "+5.06%", "100% of episodes", "3 (2)"]],
        "the table, cell for cell: each gap is the median shown minus the usual shown", str(r.table))
    check(r.context == (
        "The condition: US commercial crude stocks below every level of the same week in the previous five years. The data "
        "begin on 1990-01-05 and the condition could first be tested on 1994-12-30 (it needs five earlier years). To "
        "2026-11-20 it held in 4 episodes (firings thirty-five days apart or less count as one episode); the latest began "
        "on 2026-11-26. On the latest figure, 2026-11-20, the condition holds. Each episode is dated from the day its "
        "first figure was known, six days after the week it describes (the figure is published on the Wednesday after "
        "that week, a day later in a holiday week). The server's live signal of the same name is a different rule (the "
        "bottom fifth of the same weeks' range): each can hold without the other. What the WTI spot price did afterwards, "
        "in percent, beside its usual change over the same number of trading days (the median of every such stretch "
        "since 1990-01-01): after one week a median change of +5.11% against a usual +0.10%, higher in 100% of 3 "
        "episodes; after two weeks a median change of +5.21% against a usual +0.20%, higher in 100% of 3 episodes; after "
        "one month a median change of +5.44% against a usual +0.42%, higher in 100% of 3 episodes; after three months a "
        "median change of +6.33% against a usual +1.27%, higher in 100% of 3 episodes. Each stretch starts when the "
        "condition first held, and the condition may go on holding during it. An episode is scored over a stretch only "
        "when the whole stretch after it exists, and episodes closer together than the stretch share days: the table "
        "gives how many do not overlap. The last episodes began on: 2000-03-09, 2000-05-11, 2010-09-09, 2026-11-26. "
        "This is a record of the past and not a forecast."), "the context, word for word", r.context)
    plain = re.sub(r"\d{4}-\d{2}-\d{2}", "", r.context)
    allowed = {f"{x:.2f}" for x in v.values()} | {f"{x:.0f}" for x in v.values()}
    stray = [n for n in re.findall(r"\d+(?:\.\d+)?", plain) if n not in allowed]
    check(stray == [], "every number in the context is one of the reading's values (a plain number there may be quoted "
          "as any kind of figure)", str(stray))
    check(not re.search(r"\d", re.sub(r"3-2-1", "", r.title + r.note)), "no number in the title or the note")
    check(r.counter == "Thin record: only 3 episodes are scored, too few to lean on.", "a thin record says so, by the "
          "episodes scored", r.counter)
    check(r.key == "record:crude_undersupplied" and r.series_ids == ["PET.WCESTUS1.W", "PET.RWTC.D"] and r.period == END
          and r.units == "percent" and r.value_units == {"holds_now": "1"}, "its key, series, date and units")
    # The sentence check and a record. The text of a record is not quotable: in the first draft each of these passed
    # on a number of the text read as any kind of figure (two independent reviews, 19 Dec 2026).
    from es_agent import metrics
    from es_agent.models import DeskAnswer

    def said(summary: str) -> list[str]:
        a = DeskAnswer(facts=[], cites=[r.key], readings=[r], summary=summary, caveats=[])
        return metrics.untraceable_numbers(a) + metrics.direction_problems(a)

    true = "After one month WTI rose a median 5.44% against a usual rise of 0.42%, and ended higher in 100% of 3 episodes scored over 21 trading days."
    check(said(true) == [], "a true sentence about the record passes", str(said(true)))
    for false, why_not in (("One month later WTI had risen 5.44 dollars a barrel.", "a percent written as dollars"),
                           ("One month later WTI was at 100 dollars a barrel.", "the share of episodes written as a price"),
                           ("WTI rose 21% over the month after.", "the stretch's trading days written as a percent"),
                           ("WTI then fell 35 dollars a barrel.", "the episode gap written as a price move"),
                           ("WTI fell 10 after the last episode.", "a stretch of trading days written as a market figure"),
                           ("The condition has held for 3 weeks.", "the episodes scored written as weeks")):
        check(said(false) != [], f"false, refused ({why_not}): {false}")
    again = record.record(source, "crude_undersupplied")
    check(again is not None and again.model_dump() == r.model_dump(), "built again from the same data it is the same reading")

# ---- 3a. a crack record: its own spread as the price, in dollars, the claim a fall -------------------------------
days = weekdays(D(2020, 1, 1), D(2022, 6, 30))
S1, S2, S3 = 300, 400, 500   # a one-day spike of 20 at each; from the third on the spread stays 30 higher


def spread_at(i: int) -> float:
    return 10 + 0.01 * i + (20 if i in (S1, S2, S3) else 0) + (30 if i > S3 else 0)


crack = Stub({"PET.RWTC.D": [(d, 50.0) for d in days],
              "PET.EER_EPD2F_PF4_Y35NY_DPG.D": [(d, (spread_at(i) + 50.0) / 42) for i, d in enumerate(days)]})
c, why = record.explain(crack, "diesel_crack_extreme")
check(c is not None, "the stand-in data gives a crack record", why)
if c is not None:
    v = c.values
    check(v["episode_count"] == 3 and v["episode_gap_days"] == 5, "three episodes: two spikes and a shift that keeps firing", str(v))
    check(c.units == "Dollars per Barrel" and c.value_units.get("after_1w.median_change") == "Dollars per Barrel"
          and c.value_units.get("after_1w.usual_median_change") == "Dollars per Barrel" and "after_1w.median_change_pct" not in v,
          "in dollars per barrel, and no value is called a percent change")
    for h, name in ((5, "1w"), (10, "2w"), (21, "1m"), (63, "3m")):
        pre = f"after_{name}."
        # after a spike the spread is back on its line: the line's rise over the stretch, less the spike of 20
        check(v[pre + "median_change"] == round(0.01 * h - 20, 2) and v[pre + "usual_median_change"] == round(0.01 * h, 2),
              f"{name}: a median change of {0.01 * h - 20:+.2f} against a usual {0.01 * h:+.2f}",
              str((v[pre + "median_change"], v[pre + "usual_median_change"])))
        check(v[pre + "lower_share_pct"] == 67 and pre + "higher_share_pct" not in v,
              f"{name}: lower after two of three (67%): after the third the spread stayed higher")
    check(c.table[0][4] == "Lower in" and c.table[1] == ["1 week (5 trading days)", "-19.95", "+0.05", "-20.00", "67% of episodes", "3 (3)"],
          "the table's first row, in dollars", str(c.table[1]))
    check(c.counter == "Thin record: only 3 episodes are scored, too few to lean on; 3 of the 3 episodes began in 2021, "
          "close to a single period of history; the record's condition does not hold on the latest figure (2022-06-30): it "
          "counts the earlier times it did." and v.get("episode_count_begun_in_2021") == 3 and v["holds_now"] == 0,
          "few, bunched in one year and not holding now: code says all three, and the year is in a value's name, not a value", c.counter)
    first_test = days[backtest.MIN_OBS]
    check(f"The data begin on {days[0]} and the condition could first be tested on {first_test} (it needs two hundred and "
          "fifty earlier days)" in c.context and "What the spread itself did afterwards, in dollars per barrel" in c.context
          and "three standard deviations" in c.context and "Each episode is dated by the day whose closing prices" in c.context
          and f"The last episodes began on: {days[S1]}, {days[S2]}, {days[S3]}." in c.context,
          "its context: when the data begin, when the rule could first be tested, what was measured, the three days", c.context)
    check("its score is measured another way): each can hold without the other" in c.context and "New York Harbor" not in c.context,
          "the distillate crack has no gasoline leg, and its context does not speak of one")
g = record.record(Stub({"PET.RWTC.D": [(d, 50.0) for d in days],
                        "PET.EER_EPMRU_PF4_RGC_DPG.D": [(d, (spread_at(i) + 50.0) / 42) for i, d in enumerate(days)]}), "gasoline_crack_extreme")
check(g is not None and "prices gasoline at New York Harbor where this record uses the Gulf Coast" in g.context,
      "a crack with a gasoline leg says the live signal prices another gasoline")

# ---- 3b. a freight record: the usual change comes from the signal's years, not from all of the price's ------------
fdays = weekdays(D(2023, 5, 3), D(2025, 6, 30))
old = weekdays(D(2015, 1, 1), D(2023, 5, 2))
brent = [(d, 10 * 1.01 ** (i - len(old))) for i, d in enumerate(old)]             # before the fund: 1% a day
brent += [(d, 10 * (1 + DRIFT) ** i) for i, d in enumerate(fdays)]                 # since: the small drift
freight = Stub({"SHIP.BWET.D": [(d, 10 + 0.01 * i + (20 if i == 300 else 0)) for i, d in enumerate(fdays)], "PET.RBRTE.D": brent})
f, why = record.explain(freight, "freight_extreme")
check(f is not None, "the stand-in data gives a freight record", why)
if f is not None:
    v = f.values
    drift = {h: pct((1 + DRIFT) ** h - 1) for h in (5, 21)}
    check(v["episode_count"] == 1 and v["after_1w.usual_median_change_pct"] == drift[5] and v["after_1m.usual_median_change_pct"] == drift[21],
          "the usual change is the drift since the fund began (+0.10% a week); the years before it, at 1% a day, are not in it",
          str((v["after_1w.usual_median_change_pct"], v["after_1m.usual_median_change_pct"])))
    check(v["after_1w.median_change_pct"] == drift[5] and v["after_1w.lower_share_pct"] == 0 and f.table[1][3] == "+0.00%",
          "after the one episode the price did what it usually does: a gap of +0.00%, lower in none")
    check(f"(the median of every such stretch since {fdays[0]})" in f.context and f"The data begin on {fdays[0]}" in f.context
          and "What the Brent spot price did afterwards, in percent" in f.context, "its context says since when, and which price")

# ---- 4. changed data, changed answer; and a record that cannot be given says why ----------------------------------
old_way = record.record(Stub(stock_data(dips, [FIRST, SECOND, THIRD])), "crude_undersupplied")   # jumps 3 days after the FRIDAY
check(old_way is not None and old_way.values["after_1w.median_change_pct"] == pct((1 + DRIFT) ** 5 - 1),
      "a jump three trading days after the week's own Friday falls before the figure was known: not in the record")
apart = record.record(Stub(stock_data([TOO_EARLY, FIRST, D(2000, 4, 14), THIRD, NOW], jumps)), "crude_undersupplied")
check(apart is not None and apart.values["episode_count"] == 4 and "2000-04-20" in apart.context,
      "the second dip moved to 42 days after the first: an episode of its own")
over = record.record(Stub(stock_data(dips[:-1], jumps)), "crude_undersupplied")
check(over is not None and over.values["episode_count"] == 3 and over.values["holds_now"] == 0 and "the condition does not hold" in over.context,
      "without the dip just published: three episodes, and the condition does not hold now")
wide = record.record(Stub(stock_data([FIRST, D(2000, 6, 16), THIRD], [])), "crude_undersupplied")   # 105 days after the first
check(wide is not None and wide.values["after_3m.episode_count"] == 3 and wide.values["after_3m.separate_count"] == 3,
      "an episode 105 days after another does not overlap it at three months (63 trading days are 88 calendar days)",
      str(wide.values["after_3m.separate_count"]) if wide else "None")
ten = [d - dt.timedelta(days=(d.weekday() - 4) % 7) for d in (D(1996 + 2 * i, 1 + i, 20) for i in range(10))]   # ten Fridays,
# two years apart and each in another month, so no dip is in the "same week" of a later one's five earlier years
many = record.record(Stub(stock_data(ten, [])), "crude_undersupplied")
check(many is not None and many.values["episode_count"] == 10 and many.counter == "Not holding now: the record's condition does not hold "
      "on the latest figure (2026-11-20): it counts the earlier times it did.",
      "ten scored episodes in ten years: not a thin record; and as its condition does not hold now, code says that",
      str((many.values["episode_count"], many.counter)) if many else "None")
for what, src, sig, said in (
        ("an unknown condition", source, "no_such", "There is no record for no_such."),
        ("the Cushing record the MCP tool marks as non-evidence", source, "cushing_tight", "There is no record for cushing_tight."),
        ("no data for the stock series", Stub({"PET.RWTC.D": stock_data(dips, jumps)["PET.RWTC.D"]}), "crude_undersupplied", "No data for PET.WCESTUS1.W"),
        ("no data for the price", Stub({"PET.WCESTUS1.W": stock_data(dips, jumps)["PET.WCESTUS1.W"]}), "crude_undersupplied", "No data for PET.RWTC.D"),
        ("no earlier episode", Stub(stock_data([TOO_EARLY], [])), "crude_undersupplied", "there is no earlier episode"),
        ("a stock history that begins too late",
         Stub({k: [x for x in rows if x[0] >= D(2015, 1, 1)] for k, rows in stock_data(dips, jumps).items()}), "crude_undersupplied",
         "begins on 2015-01-02, too late for this record"),
        ("a price that begins after the first episode", Stub(stock_data(dips, [], first_price=D(2005, 1, 3))), "crude_undersupplied",
         "begins on 2005-01-03, after the first episode (2000-03-09)"),
        ("only an episode too recent to score", Stub(stock_data([NOW], [])), "crude_undersupplied", "there is nothing to score yet")):
    got, reason = record.explain(src, sig)
    check(got is None and said in reason, f"{what}: no record, and the reason says so", reason)
neg = stock_data(dips, jumps)
neg["PET.RWTC.D"] = [(d, -5.0 if d == KNOWN[SECOND] else p) for d, p in neg["PET.RWTC.D"]]
got, reason = record.explain(Stub(neg), "crude_undersupplied")
check(got is None and "starts on a price of zero or less" in reason, "a stretch that starts on a negative price: no record", reason)
end = stock_data(dips, jumps)
last = weekdays(KNOWN[THIRD])[5]
end["PET.RWTC.D"] = [(d, -5.0 if d == last else p) for d, p in end["PET.RWTC.D"]]
got, reason = record.explain(Stub(end), "crude_undersupplied")
check(got is not None and f"A stretch ends on a price below zero ({last}): it is counted as a fall." in got.context
      and got.values["after_1w.higher_share_pct"] == 67, "a stretch that ends on a negative price is kept, counted as a fall, and named",
      reason or (got.context if got else ""))

# ---- the one date (record_core.cut): every series is cut at the earliest of their last dates ---------------------
_data = stock_data(dips, jumps, early=BEFORE_KNOWN)
whole = record.record(Stub(_data), "crude_undersupplied")
check(record.cut_date(Stub(_data), "crude_undersupplied") == END and whole.period == END,
      "stocks and price both run to the last Friday: the record is taken as of that day")
_late = {k: list(v) for k, v in _data.items()}
_late["PET.RWTC.D"] = [r for r in _late["PET.RWTC.D"] if r[0] <= END - dt.timedelta(days=10)]     # the price stops ten days early
aged, _ = record.explain(Stub(_late), "crude_undersupplied")
_cut = record.cut_date(Stub(_late), "crude_undersupplied")
check(_cut == _late["PET.RWTC.D"][-1][0] and aged is not None and aged.period <= _cut and aged.period < END,
      "a price that stops ten days early: the record is taken as of the price's last day, and the stock figures after it are not read",
      f"cut {_cut}, period {aged and aged.period}")
check(aged is not None and f"The record is taken as of {_cut}" in aged.context and f"runs to {END}" in aged.context
      and "is taken as of" not in whole.context,
      "and its text says so, naming the day the condition's own series runs to; a record with no slower series says nothing")
far, _ = record.explain(Stub(_data), "crude_undersupplied", as_of=END + dt.timedelta(days=30))
check(far is not None and far.model_dump() == whole.model_dump(),
      "a date asked for that is later than the data is brought back to the cut: the same record, not each series to its own end")
far_aged, _ = record.explain(Stub(_late), "crude_undersupplied", as_of=END)
check(far_aged is not None and far_aged.values == aged.values and far_aged.period == aged.period,
      "the same when one series is slower: asking for the latest stock date still gives the record of the price's last day")
back, _ = record.explain(Stub(_data), "crude_undersupplied", as_of=D(2015, 6, 30))
check(back is not None and back.period <= D(2015, 6, 30) and back.values["episode_count"] < whole.values["episode_count"]
      and "is taken as of" not in back.context,
      "an earlier date gives the record as it stood then: fewer episodes, nothing read after that day",
      f"{back and back.period}, {back and back.values['episode_count']} of {whole.values['episode_count']}")
again, _ = record.explain(Stub(_late), "crude_undersupplied", as_of=_cut)
check(again is not None and again.values == aged.values and again.table == aged.table,
      "asked again with the date it was taken as of, the record is the same: what a workbook does")

print(f"\n{len(FAILS)} failures" if FAILS else "\nrecord control: all ok")
sys.exit(1 if FAILS else 0)
