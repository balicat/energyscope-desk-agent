"""Control for the facts a cited reading already carries.

    python fact_controls.py        # exit 1 if any expectation below is not met

After a curve, a crack or a positioning reading the live model tends to list the reading's series again as
facts, typed from the reading. No fact tool returned them, so the validator sent the answer back: the most
common retry of every live run up to 20 Nov 2026. `repeats_of_readings` now names those facts and the validator
reads each one from the data itself, with the function the fact tools use, so the reader keeps the row and its
Excel sheet (dropping them was tried first and cost a reader five fact sheets on two questions). This control
says which facts may be treated so and, more to the point, which may not, and that a fact read from the data
carries nothing the model typed. No model, no lake, no cost.
"""
import datetime as dt
import sys

from es_agent import clock
from es_agent.agent import copy_observation, fact_from_data, newer_than_its_reading, read_fact, repeats_of_readings
from es_agent.models import Change, Observation, Reading, SeriesFact, SeriesHit

D = clock.today()   # the stand-in data moves with the clock, so the change's window always holds it


def fact(sid: str, lookback: int | None = None, value: float = 1.0) -> SeriesFact:
    return SeriesFact(series_id=sid, name=sid, units="u", latest_period=D, latest_value=value, lookback_days=lookback)


CURVE = Reading(key="curve:brent", title="Brent curve", period=D, units="u",
                series_ids=["ICE.BRENT.M1.D", "ICE.BRENT.M2.D", "ICE.BRENT.M12.D"], values={"M1": 90.0, "M2": 89.0, "M12": 80.0})
CRACK = Reading(key="crack:3-2-1", title="crack", period=D, units="u", series_ids=["PET.RWTC.D", "GAS.D", "HO.D"], values={"crack": 30.0})
WTI = Observation(series_id="PET.RWTC.D", name="WTI", units="u", period=D, value=89.5)

CASES = [
    # (what it shows, facts, cited readings, ledger, the series that must be named as repeats)
    ("a curve's months repeated as facts are named",
     [fact("ICE.BRENT.M1.D"), fact("ICE.BRENT.M12.D")], [CURVE], {}, ["ICE.BRENT.M1.D", "ICE.BRENT.M12.D"]),
    ("a fact with a lookback, repeated from a reading, is named too",
     [fact("ICE.BRENT.M1.D", 7)], [CURVE], {}, ["ICE.BRENT.M1.D"]),
    ("a fact a tool DID return is kept, even when a reading carries the series",
     [fact("PET.RWTC.D")], [CRACK], {("PET.RWTC.D", None): WTI}, []),
    ("the same series under a lookback no tool returned is named; the returned one stays",
     [fact("PET.RWTC.D"), fact("PET.RWTC.D", 30)], [CRACK], {("PET.RWTC.D", None): WTI}, ["PET.RWTC.D"]),
    ("a fact no tool returned and no cited reading carries is NOT named (the validator must still send it back)",
     [fact("PET.RBRTE.D")], [CURVE], {}, []),
    ("with no reading cited nothing is named, whatever the model typed",
     [fact("ICE.BRENT.M1.D")], [], {}, []),
    ("a reading the tools returned but the answer did not cite does not excuse a fact",
     [fact("GAS.D")], [CURVE], {}, []),
    ("an ID that differs only in case is another series: not named",
     [fact("ice.brent.m1.d")], [CURVE], {}, []),
]


class Days:
    """Three days of one series, in place of the lake."""
    def meta(self, series_id):
        return SeriesHit(series_id="X.D", name="Series X", units="dollars", frequency="D") if series_id == "X.D" else None

    def history(self, series_id, start=None):
        rows = [(D - dt.timedelta(days=2), 10.0), (D - dt.timedelta(days=1), 11.0), (D, 12.0)]
        return [r for r in rows if start is None or r[0] >= start] if series_id == "X.D" else []


def main() -> int:
    wrong = 0
    for what, facts, cited, ledger, expected in CASES:
        got = [f.series_id for f in repeats_of_readings(facts, cited, ledger)]
        ok = got == expected
        wrong += not ok
        print(("ok    " if ok else "WRONG ") + what + ("" if ok else f": named {got}, expected {expected}"))
    extra = []
    # a fact the VALIDATOR read from the data on an earlier attempt (19 Dec 2026): the same typed fact is still a repeat
    # on the next attempt, as long as a cited reading carries it; a fact a tool returned is still held to the tool
    key = ("PET.RWTC.D", None)
    extra.append(("a fact the validator itself read on an earlier attempt is named again on the next",
                  [f.series_id for f in repeats_of_readings([fact("PET.RWTC.D")], [CRACK], {key: WTI}, {key})] == ["PET.RWTC.D"]))
    extra.append(("... but not when the reading that carried it is no longer cited",
                  repeats_of_readings([fact("PET.RWTC.D")], [CURVE], {key: WTI}, {key}) == []))
    extra.append(("... and not another lookback of the series, which the validator did not read",
                  [f.lookback_days for f in repeats_of_readings([fact("PET.RWTC.D"), fact("PET.RWTC.D", 30)], [CRACK],
                                                                 {key: WTI, ("PET.RWTC.D", 30): WTI}, {key})] == [None]))
    # the lookback case above must name the fact with lookback 30, not the one the tool returned
    named = repeats_of_readings([fact("PET.RWTC.D"), fact("PET.RWTC.D", 30)], [CRACK], {("PET.RWTC.D", None): WTI})
    extra.append(("the named fact is the one with lookback 30", [f.lookback_days for f in named] == [30]))
    # reading a fact from the data: the tool's figures, name and units, whatever the model typed
    src = Days()
    obs = read_fact(src, "X.D", None)
    extra.append(("a latest value is read from the data", isinstance(obs, Observation) and (obs.period, obs.value) == (D, 12.0)))
    typed = fact("X.D", None, value=999.0)
    shown = fact_from_data(obs)
    extra.append(("the fact shown carries the data's value, name and units, not the typed ones",
                  (shown.latest_value, shown.name, shown.units) == (12.0, "Series X", "dollars") and typed.latest_value == 999.0))
    ch = read_fact(src, "X.D", 2)
    extra.append(("a change is read from the data with its base", isinstance(ch, Change)
                  and (ch.base_period, ch.base_value, ch.change_abs) == (D - dt.timedelta(days=2), 10.0, 2.0)))
    extra.append(("a series the data does not have gives nothing to show", read_fact(src, "NOPE.D", None) is None))
    extra.append(("a change with too little history gives nothing to show", read_fact(src, "X.D", 4000) is None))
    # a reading dated before the series' latest: the fact would show a newer price beside the reading's
    def reading(day):
        return Reading(key="curve:x", title="x", period=day, units="u", series_ids=["X.D"], values={"M1": 11.0})
    yesterday = D - dt.timedelta(days=1)
    extra.append(("a series with a value newer than its reading's date is not added as a fact",
                  newer_than_its_reading(obs, "X.D", [reading(yesterday)]) == yesterday))
    extra.append(("a series whose latest is the reading's date is added", newer_than_its_reading(obs, "X.D", [reading(D)]) is None))
    extra.append(("a series older than the reading's date is added (the reading used that value)",
                  newer_than_its_reading(obs, "X.D", [reading(D + dt.timedelta(days=2))]) is None))
    extra.append(("with two readings carrying the series, the earlier date decides",
                  newer_than_its_reading(obs, "X.D", [reading(D), reading(yesterday)]) == yesterday))
    extra.append(("a change is judged by its latest date", newer_than_its_reading(ch, "X.D", [reading(yesterday)]) == yesterday))
    # a change typed onto a latest-value fact (21 Nov 2026, live): the observation keeps nothing the model added
    typed = SeriesFact(series_id="X.D", name="typed", units="typed", latest_period=D, latest_value=12.0,
                       base_period=D - dt.timedelta(days=2), base_value=10.0, change_abs=2.0, change_pct=20.0)
    shown = copy_observation(typed, obs)
    extra.append(("a change typed onto a latest value is removed; the value, name and units are the data's",
                  (shown.base_period, shown.base_value, shown.change_abs, shown.change_pct) == (None, None, None, None)
                  and (shown.latest_value, shown.name, shown.units) == (12.0, "Series X", "dollars")))
    # "A year earlier" for a weekly series (23 Dec 2026; the tester's finding): the same week a year earlier (52
    # weeks back), not the week before it (53). For more years: the report nearest to the day asked for.
    from es_agent import metrics
    weeks = lambda n: dt.timedelta(weeks=n)   # noqa: E731
    friday = dt.date(2026, 12, 11)
    hit = lambda freq: SeriesHit(series_id="X", name="X", units="u", frequency=freq)   # noqa: E731
    weekly = [(friday - weeks(k), 1000.0 + k) for k in range(300, -1, -1)]    # the value says how many weeks back
    back = lambda hist, freq, lb: (lambda c: None if c is None else (c.latest_period - c.base_period).days)(metrics.change_over(hit(freq), hist, lb))   # noqa: E731
    extra.append(("a weekly series: a year back is 52 weeks (it was 53), two years 104, and for three and five years the report nearest to the day asked for",
                  [back(weekly, "W", lb) for lb in (365, 366, 364, 730, 731, 1095, 1096, 1825)] == [364, 364, 364, 728, 728, 1092, 1099, 1827]))
    # Stated as an outcome (the tester, 23 Dec 2026): the second form of the rule counted 52 weeks for each year,
    # which is 364 days, so five years back landed up to 7 days off the calendar and ten years up to 13. Whatever the
    # rule, the base of "k years back" on a weekly series must lie within 4 days of the same calendar day k years
    # earlier, and one year back must be the report 364 days earlier. Five years of latest reports, so that the leap
    # days fall in every place; and the days counted both ways, 365 for each year and by the calendar.
    def years_before(d, k):
        try:
            return d.replace(year=d.year - k)
        except ValueError:                      # 29 February
            return d.replace(year=d.year - k, day=28)
    long = [(friday - weeks(k), float(k)) for k in range(820, -1, -1)]
    worst, one_year = 0, set()
    for end in range(260):
        hist = long[:len(long) - end]
        last = hist[-1][0]
        for k in range(1, 11):
            same_day = years_before(last, k)
            for lb in (365 * k, (last - same_day).days):
                c = metrics.change_over(hit("W"), hist, lb)
                worst = max(worst, 99 if c is None else abs((c.base_period - same_day).days))
                if k == 1:
                    one_year.add(None if c is None else (c.latest_period - c.base_period).days)
    extra.append(("one to ten years back on a weekly series are never more than 4 days from the same calendar day, counted 365 days a year or by the calendar, over five years of latest reports",
                  worst <= 4))
    extra.append(("and one year back is the report 364 days earlier in every one of those weeks", one_year == {364}))
    ch = metrics.change_over(hit("W"), weekly, 365)
    extra.append(("and the change is taken on that report's value", (ch.base_period, ch.base_value, ch.lookback_days) == (friday - weeks(52), 1052.0, 365)
                  and ch.change_abs == round(1000.0 - 1052.0, 6)))
    extra.append(("a week, four weeks and thirteen weeks are as before, and so is any lookback that is no whole number of years",
                  [back(weekly, "W", lb) for lb in (7, 28, 91, 30, 180, 360, 371, 400)] == [7, 28, 91, 35, 182, 364, 371, 406]))
    extra.append(("which lookbacks are whole years", [metrics.whole_years(lb) for lb in (364, 365, 366, 730, 731, 1095, 1096, 1825, 1826)] == [1, 1, 1, 2, 2, 3, 3, 5, 5]
                  and [metrics.whole_years(lb) for lb in (0, 1, 7, 28, 30, 91, 180, 360, 362, 368, 371, 400, 700, 760)] == [0] * 14))
    monday = dt.date(2026, 12, 14)                                             # 365 days before it is a Sunday
    daily = [(monday - dt.timedelta(days=k), float(k)) for k in range(800, -1, -1) if (monday - dt.timedelta(days=k)).weekday() < 5]
    extra.append(("a daily series is as before: the last value on or before the day (a Friday for a Sunday), never the Monday after",
                  back(daily, "D", 365) == 367 and back(daily, "D", 7) == 7))
    monthly = [(dt.date(2020 + m // 12, m % 12 + 1, 1), float(m)) for m in range(84)]
    extra.append(("a monthly series is as before: the same month a year earlier", back(monthly, "M", 365) == 365 and back(monthly, "M", 730) == 730))
    late = [(d + dt.timedelta(days=1) if d == friday - weeks(52) else d, v) for d, v in weekly]       # that week's report dated a day late
    early = [(d - dt.timedelta(days=2) if d == friday - weeks(52) else d, v) for d, v in weekly]     # or two days early
    extra.append(("a report dated a day late or two days early in a holiday week is still the report of that week",
                  back(late, "W", 365) == 363 and back(early, "W", 365) == 366 and metrics.change_over(hit("W"), late, 365).base_value == 1052.0))
    gap = [(d, v) for d, v in weekly if d != friday - weeks(52)]                 # no report that week at all
    extra.append(("where the series has no report within four days of that week, the last one before a year back is taken, as before",
                  back(gap, "W", 365) == 371 and metrics.NEAR_DAYS == 4))
    two = sorted([(d, v) for d, v in weekly if d != friday - weeks(52)]
                 + [(friday - weeks(52) - dt.timedelta(days=4), 7.0), (friday - weeks(52) + dt.timedelta(days=1), 8.0)])
    extra.append(("of two reports near the day asked for, the nearer one is taken (368 and 363 days back for 365)",
                  metrics.change_over(hit("W"), two, 365).base_value == 8.0))
    # Two reports a week, Monday and Wednesday (the CFTC since 16 Dec 2026): a year back from a Wednesday is a
    # Tuesday, a day from each. The Wednesday report is the like one.
    wednesday = dt.date(2026, 12, 9)
    twice = sorted([(wednesday - weeks(k), 100.0 + k) for k in range(120)] + [(wednesday - weeks(k) - dt.timedelta(days=2), 200.0 + k) for k in range(120)])
    extra.append(("of two reports equally near (two reports a week), the one on the latest report's own weekday is taken: Wednesday against Wednesday, Monday against Monday",
                  metrics.change_over(hit("W"), twice, 365).base_value == 152.0 and back(twice, "W", 365) == 364
                  and metrics.change_over(hit("W"), twice[:-1], 365).base_value == 252.0 and back(twice[:-1], "W", 365) == 364))
    extra.append(("a four-week average (frequency 4) is reported each week: a year back is 52 weeks for it too",
                  back(weekly, "4", 365) == 364 and back(weekly, "4", 730) == 728 and back(weekly, "4", 28) == 28
                  and metrics.WEEKLY_FREQUENCIES == ("W", "4") and back(weekly, "A", 365) == 371 and back(weekly, "Q", 365) == 371))
    extra.append(("a series without a stated frequency is weekly when its reports are a week apart, and not when they are a day apart",
                  back(weekly, "", 365) == 364 and back(daily, "", 365) == 367 and back(weekly, "M", 365) == 371))
    extra.append(("too little history for a year gives no change, never the latest report against itself",
                  metrics.change_over(hit("W"), weekly[-30:], 365) is None and metrics.change_over(hit("W"), weekly[-1:], 365) is None))
    # The percent of a change is of the SIZE of its base (23 Dec 2026). Divided by the base as it is, a rise from a
    # negative base came out negative: WTI managed money net from -5,920 to -645, a rise of 5,275, read -89.10
    # percent on the live site, and the prose check then refused every sentence with that percent, "up" and "down"
    # alike. The frozen data holds no negative value, so these are made-up series.
    import math
    from es_agent.models import DeskAnswer
    two = lambda b, v: metrics.change_over(hit("W"), [(friday - weeks(1), b), (friday, v)], 7)   # noqa: E731
    up = two(-5920.0, -645.0)
    extra.append(("a rise from a negative base is a positive percent of the base's size: -5,920 to -645 is +5,275 and +89.10 percent (it read -89.10)",
                  (up.base_value, up.latest_value, up.change_abs, round(up.change_pct, 4)) == (-5920.0, -645.0, 5275.0, 89.1047)))
    extra.append(("a fall from a negative base is a negative percent: -645 to -5,920 is -5,275 and -817.83 percent",
                  (two(-645.0, -5920.0).change_abs, round(two(-645.0, -5920.0).change_pct, 2)) == (-5275.0, -817.83)))
    extra.append(("across zero the percent has the sign of the change too: -645 to 74 is +111.47 percent, 74 to -645 is -971.62",
                  round(two(-645.0, 74.0).change_pct, 2) == 111.47 and round(two(74.0, -645.0).change_pct, 2) == -971.62))
    extra.append(("a positive base is as before, and a base of zero has no percent",
                  round(two(400.0, 500.0).change_pct, 6) == 25.0 and round(two(500.0, 400.0).change_pct, 6) == -20.0
                  and math.isnan(two(0.0, 5.0).change_pct) and two(0.0, 5.0).change_abs == 5.0))
    pairs = [(b, v) for b in (-11962.0, -5920.0, -645.0, -0.5, 0.5, 74.0, 11962.0) for v in (-9000.0, -645.0, -1.0, 0.0, 1.0, 74.0, 20000.0) if b != v]
    extra.append((f"stated as an outcome, for {len(pairs)} pairs of a base and a latest value of either sign: the percent has the sign of the change and is the change over the size of the base",
                  all((two(b, v).change_pct > 0) == (v > b) and math.isclose(abs(two(b, v).change_pct), abs(v - b) / abs(b) * 100, rel_tol=1e-9, abs_tol=1e-6)
                      for b, v in pairs)))

    def said(change, sentence):       # what the prose check says of a sentence beside this change as its only fact
        a = DeskAnswer(facts=[fact_from_data(change)], spreads=[], cites=[], readings=[], summary=sentence, caveats=[])
        a.summary = metrics.tidy(a.summary)
        return metrics.untraceable_numbers(a) + metrics.direction_problems(a)
    # in contracts, as the sentences say it (a figure "in contracts" beside a fact in another unit is refused for that)
    net = metrics.change_over(SeriesHit(series_id="X.NET.W", name="A net position", units="Contracts", frequency="W"),
                              [(friday - weeks(1), -5920.0), (friday, -645.0)], 7)
    extra.append(("the prose check takes the true sentences on that rise: 'rose 5,275 contracts, or 89.1%' and 'up 89.1%'",
                  said(net, "The net position rose 5,275 contracts, or 89.1%, to -645.") == []
                  and said(net, "The net position is up 89.1% on the week, a rise of 5,275 contracts.") == []))
    extra.append(("and refuses the percent pointed the other way, for its direction: 'down 89.1%', 'fell 89.1%', '-89.1%'",
                  all(any("described as a fall" in str(p) for p in said(net, s)) for s in (
                      "The net position is down 89.1% on the week.", "The net position fell 89.1% to -645.",
                      "The net position changed by -89.1% over the week."))))
    # A change from a base of ZERO has no percent (24 Dec 2026, the tester, when the German power price's "hours
    # below zero" came onto the list: zero on 277 of the last 365 days). The tool gives the change and not-a-number
    # for the percent, the model is handed null, and until this day nothing agreed with not-a-number: the validator
    # sent every such fact back, and the independent check failed a true answer whatever was typed.
    import math
    from types import SimpleNamespace

    from pydantic_ai import ModelRetry

    from es_agent import excel, metrics, verify
    from es_agent.agent import Deps, get_change, grounded
    from es_agent.models import DeskAnswer

    class Zeros:
        """Three daily series a week apart: zero to zero, zero to 3, and 2 to 3."""
        rows = {"Z.D": [(D - dt.timedelta(days=7), 0.0), (D, 0.0)], "R.D": [(D - dt.timedelta(days=7), 0.0), (D, 3.0)],
                "N.D": [(D - dt.timedelta(days=7), 2.0), (D, 3.0)]}

        def meta(self, sid):
            return SeriesHit(series_id=sid, name=f"Hours of {sid}", units="hours", frequency="D") if sid in self.rows else None

        def history(self, sid, start=None):
            return [r for r in self.rows.get(sid, []) if start is None or r[0] >= start]

    zeros = Zeros()
    got = {sid: metrics.change_over(zeros.meta(sid), zeros.history(sid), 7) for sid in zeros.rows}
    extra.append(("from a base of zero the tool gives the change and no percent; from any other base the percent as before",
                  got["Z.D"].change_abs == 0.0 and math.isnan(got["Z.D"].change_pct) and got["R.D"].change_abs == 3.0
                  and math.isnan(got["R.D"].change_pct) and got["N.D"].change_pct == 50.0))
    nan = math.nan
    extra.append(("\"no value\" on both sides agrees, whichever way it is written; a number never agrees with \"no value\"; numbers as before",
                  all(metrics.close(a, b) for a, b in ((None, None), (None, nan), (nan, None), (nan, nan), (1.0, 1.0005), (0.0, 0.004)))
                  and not any(metrics.close(a, b) for a, b in ((0.0, nan), (nan, 0.0), (None, 0.0), (0.0, None), (100.0, nan), (1.0, 1.1)))))

    def zfact(sid, pct, change=None):
        c = got[sid]
        return SeriesFact(series_id=sid, name="typed", units="typed", latest_period=c.latest_period, latest_value=c.latest_value,
                          lookback_days=7, base_period=c.base_period, base_value=c.base_value,
                          change_abs=c.change_abs if change is None else change, change_pct=pct)

    def checked(sid, pct, summary, change=None):
        """(what the validator says, "" when it passes; the fact as it stands afterwards)"""
        ctx = SimpleNamespace(deps=Deps(source=zeros), tool_call_id=None, prompt="How many hours were below zero?")
        get_change(ctx, sid, 7)
        a = DeskAnswer(facts=[zfact(sid, pct, change)], summary=summary)
        try:
            return "", grounded(ctx, a).facts[0]
        except ModelRetry as e:
            return str(e), a.facts[0]

    flat = "The count of such hours is the same as a week earlier."
    said, f = checked("Z.D", None, flat)
    extra.append(("zero a week ago and zero today, the percent left empty: the validator passes it, and the fact carries no percent (None, never not-a-number)",
                  said == "" and f.change_pct is None and f.change_abs == 0.0 and f.name == "Hours of Z.D"))
    said3, f3 = checked("R.D", None, "The count rose from a week earlier.")
    extra.append(("zero a week ago and 3 today, the percent left empty: passes too, with the change of 3 and no percent",
                  said3 == "" and f3.change_pct is None and f3.change_abs == 3.0))
    typed = {p: checked("Z.D", p, flat)[0] for p in (0.0, 100.0)}
    extra.append(("a percent typed for a base of zero is sent back, with words that say there is none and to leave it empty",
                  all("the base value is 0, so the change has no percent" in t and "Leave change_pct empty" in t for t in typed.values())
                  and "is nan" not in "".join(typed.values())))
    said5, f5 = checked("N.D", 50.0, "The count rose from a week earlier.")
    extra.append(("a base that is not zero keeps its percent, and a wrong one is still refused as before",
                  said5 == "" and f5.change_pct == 50.0 and "change_pct is 50.0, you wrote 40.0" in checked("N.D", 40.0, "The count rose from a week earlier.")[0]))
    ans = lambda sid, pct: DeskAnswer(facts=[zfact(sid, pct)], summary="x")   # noqa: E731
    extra.append(("the independent check agrees with a zero-base fact that carries no percent, written as None or as not-a-number, and still refuses a typed one",
                  verify.verify(ans("Z.D", None), zeros) == [] and verify.verify(ans("Z.D", nan), zeros) == [] and verify.verify(ans("R.D", None), zeros) == []
                  and verify.verify(ans("Z.D", 0.0), zeros) == ["Z.D: change differs from source"]
                  and verify.verify(ans("N.D", 50.0), zeros) == [] and verify.verify(ans("N.D", None), zeros) == ["N.D: change differs from source"]))
    rows = lambda sid, pct: [r.label for r in excel.for_fact(checked(sid, pct, flat)[1]).rows]   # noqa: E731
    extra.append(("the sheet of a zero-base fact has the two values and the change and no percent row (its formula would divide by zero); another fact keeps the row",
                  [x for x in rows("Z.D", None) if x.startswith("Change")] == ["Change"] and len(rows("Z.D", None)) == 3
                  and [x for x in rows("N.D", 50.0) if x.startswith("Change")] == ["Change", "Change, percent"]))
    # The same on the frozen data's own weekly series, stated as an outcome and not through the rule: the base of a
    # year's change is the report 364 days before the latest one, and its value is the series' own value that day.
    # (The live check, verify.py, recomputes a change with the very function that made it, so it cannot see a base
    # taken from the wrong week; until this check nothing did.)
    import os
    from es_agent.sources import FixtureSource
    frozen = FixtureSource("fixtures/series.json")
    pinned = os.environ.get("LIBRARIAN_TODAY")
    os.environ["LIBRARIAN_TODAY"] = frozen.as_of      # the frozen data is read as of its own day, as CI reads it
    try:
        for sid in ("PET.WCESTUS1.W", "BH.United_States.Total.W"):
            got = read_fact(frozen, sid, 365)
            own = dict(frozen.history(sid))
            ok = (got is not None and (got.latest_period - got.base_period).days == 364
                  and own.get(got.base_period) == got.base_value and got.latest_period == max(own))
            extra.append((f"on the frozen data, a year back for {sid} is the report 364 days before the latest, with that day's own value", ok))
    finally:
        if pinned is None:
            os.environ.pop("LIBRARIAN_TODAY", None)
        else:
            os.environ["LIBRARIAN_TODAY"] = pinned
    for what, ok in extra:
        wrong += not ok
        print(("ok    " if ok else "WRONG ") + what)
    total = len(CASES) + len(extra)
    print(f"{total - wrong} of {total} as expected")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
