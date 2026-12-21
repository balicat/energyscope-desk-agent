"""Control for the positioning reading when a market is reported more than once a week.

    python positioning_controls.py     # exit 1 if any expectation fails

CFTC dated its weekly report by Tuesday's positions until December 2026 and has published two a week since
(Monday's and Wednesday's positions). Until 21 Dec 2026 the reading took the latest row minus the row before and
called it the change on the week, and ranked the latest against the last 156 ROWS. On 16 Dec that gave +7,030
contracts "on the week" for WTI (two days; +5,275 since the report of 8 Dec), and with two reports a week 156 rows
are a year and a half, not three years.

No model, no server, no lake: the four WTI series are replaced by stand-ins with known dates, so each expectation
below can be worked by hand. The rules under test (readings.positioning_window, readings.weekly): the change is
measured against the latest report at least WEEK_AT_LEAST_DAYS older; the rank is over ONE report a week, the
position as last reported on the latest report's date and on every seventh day before it, for PERCENTILE_WEEKS
weeks; the sheet rebuilds both.
"""
import datetime as dt
import os
import sys

from es_agent import excel, readings
from es_agent.models import DeskAnswer
from es_agent.sources import FixtureSource
from es_agent.verify import verify

IDS = ["CFTC.WTI.MM_Net", "CFTC.WTI.MM_Long", "CFTC.WTI.MM_Short", "CFTC.WTI.OI"]
checks = []


def D(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


def tuesdays(first: str, last: str) -> list[dt.date]:
    out, d = [], D(first)
    while d <= D(last):
        out.append(d)
        d += dt.timedelta(days=7)
    return out


def net_of(d: dt.date) -> float:
    """A net position that depends on the date alone, never twice the same, so a wrong row is a wrong number."""
    n = d.toordinal()
    return float(100000 + (n * 7919) % 90001 - (n % 13) * 1000)


class StandIn(FixtureSource):
    """The frozen data with the four WTI positioning series replaced by reports on the given dates."""

    def __init__(self, dates: list[dt.date], net: dict[dt.date, float] | None = None):
        super().__init__("fixtures/series.json")
        net = net or {}
        self._data[IDS[0]] = [(d, net.get(d, net_of(d))) for d in dates]
        self._data[IDS[1]] = [(d, 200000.0 + i) for i, d in enumerate(dates)]
        self._data[IDS[2]] = [(d, 100000.0 + i) for i, d in enumerate(dates)]
        self._data[IDS[3]] = [(d, 1800000.0 + i) for i, d in enumerate(dates)]
        os.environ["LIBRARIAN_TODAY"] = str(dates[-1] + dt.timedelta(days=5))   # the report is read a few days on


def expect(what: str, ok: bool, detail="") -> None:
    checks.append((what, bool(ok), str(detail)[:160]))


OLD = tuesdays("2022-01-04", "2026-12-08")            # one report a week, Tuesdays, to 8 Dec 2026
TWICE = OLD + [D("2026-12-14"), D("2026-12-16")]      # then Monday's and Wednesday's positions, as the lake has them


def rank(sample: list[float], v: float) -> float:
    return round(sum(x <= v for x in sample) / len(sample) * 100, 1)


def picked(s) -> list[dt.date]:
    """The dates of the reports the reading ranks, oldest first."""
    return [x for x, _ in readings.positioning_window(s, IDS[0])[0]]


# 0. the weekly pick itself, on six observations worked by hand
h = [(D("2026-11-24"), 1.0), (D("2026-12-01"), 2.0), (D("2026-12-08"), 3.0), (D("2026-12-11"), 4.0), (D("2026-12-14"), 5.0), (D("2026-12-16"), 6.0)]
expect("weekly(): from Wed 16 Dec back, the last observation on or before 16, 9, 2 Dec and 25 Nov",
       readings.weekly(h, D("2026-11-24"), D("2026-12-16")) == [h[0], h[1], h[2], h[5]], readings.weekly(h, D("2026-11-24"), D("2026-12-16")))
expect("weekly(): a week with no new observation repeats the one before; nothing before the start is used",
       readings.weekly([h[0], h[5]], D("2026-11-24"), D("2026-12-16")) == [h[0], h[0], h[0], h[5]]
       and readings.weekly(h, D("2026-12-05"), D("2026-12-16")) == [h[2], h[5]], readings.weekly(h, D("2026-12-05"), D("2026-12-16")))

# 1. one report a week: nothing changes. The change is against the report seven days before; 156 weeks are ranked.
s = StandIn(OLD)
r = readings.positioning(s, "wti")
expect("weekly reports: the change is the latest minus the report 7 days before",
       r.values["net_change_on_week"] == net_of(D("2026-12-08")) - net_of(D("2026-12-01")) and r.values["days_to_compared_report"] == 7,
       (r.values["net_change_on_week"], r.values["days_to_compared_report"]))
expect("weekly reports: the 156 reports to the latest are ranked, each once", r.values["percentile_weeks"] == 156 and picked(s) == OLD[-156:],
       (r.values["percentile_weeks"], picked(s)[:2]))
expect("weekly reports: the percentile is the latest's rank among them", r.values["net_percentile"] == rank([net_of(x) for x in OLD[-156:]], net_of(OLD[-1])),
       r.values["net_percentile"])
expect("weekly reports: no report is named as passed over", "closer than a week" not in r.context, r.context[:160])
expect("weekly reports: the context names the report compared and the latest", "report of 2026-12-01, 7 days before the latest (2026-12-08)" in r.context,
       r.context[:160])

# 2. the lake on 16 Dec 2026: reports of 8, 14 and 16 Dec. The change is against 8 Dec; 14 Dec is not ranked.
s = StandIn(TWICE)
r = readings.positioning(s, "wti")
week, two_days = net_of(D("2026-12-16")) - net_of(D("2026-12-08")), net_of(D("2026-12-16")) - net_of(D("2026-12-14"))
expect("Monday and Wednesday reports: the Wednesday change is against the report of 8 Dec, 8 days before",
       r.values["net_change_on_week"] == week and r.values["days_to_compared_report"] == 8 and week != two_days,
       (r.values["net_change_on_week"], "against 8 Dec", week, "against 14 Dec", two_days))
expect("Monday and Wednesday reports: the report of 14 Dec is named as passed over",
       "The report of 2026-12-14 is closer than a week to the latest and is not what the change is measured against" in r.context, r.context[:260])
by_week = [D("2026-12-16")] + OLD[-155:][::-1]        # 16 Dec, then the Tuesday reports of 8 Dec, 1 Dec ... 155 of them
expect("Monday and Wednesday reports: one report a week is ranked, 16 Dec and the 155 Tuesdays before it, not 14 Dec",
       picked(s) == by_week[::-1] and D("2026-12-14") not in picked(s) and r.values["percentile_weeks"] == 156, (picked(s)[-3:], r.values["percentile_weeks"]))
expect("Monday and Wednesday reports: the percentile is the latest's rank among those 156",
       r.values["net_percentile"] == rank([net_of(x) for x in by_week], net_of(D("2026-12-16"))), r.values["net_percentile"])
# a 14 Dec position that would move the rank if it were counted: the lowest of all. It must not move it.
low = StandIn(TWICE, net={D("2026-12-14"): -999999.0})
high = StandIn(TWICE, net={D("2026-12-14"): 999999.0})
expect("Monday and Wednesday reports: whatever the passed-over report of 14 Dec held, the percentile is the same",
       readings.positioning(low, "wti").values["net_percentile"] == readings.positioning(high, "wti").values["net_percentile"] == r.values["net_percentile"],
       (readings.positioning(low, "wti").values["net_percentile"], readings.positioning(high, "wti").values["net_percentile"]))

# the percentile lines and the spell are taken over the same weeks (the tester, 21 Dec 2026: taken over every report
# they left this control green). A passed-over report at an extreme would move the 10th or the 90th percentile line.
a, b = readings.positioning(low, "wti"), readings.positioning(high, "wti")
expect("Monday and Wednesday reports: the passed-over report moves neither percentile line, nor the spell, nor any value",
       a.values == b.values == r.values and a.context == b.context == r.context, (a.values.get("net_p10"), b.values.get("net_p90")))
everything = sorted([-999999.0 if x == D("2026-12-14") else net_of(x) for x in TWICE if x > D("2026-12-16") - dt.timedelta(days=7 * 156)])
expect("... and over every report it would have moved the 10th percentile line (so the line above tests it)",
       everything[int(0.10 * (len(everything) - 1))] != r.values["net_p10"], (everything[int(0.10 * (len(everything) - 1))], r.values["net_p10"]))

# 3. the Monday report as the latest: the change is against the Tuesday report six days before; the rank takes
#    the position as last reported on each Monday before, so the Tuesday report of 8 Dec (inside the latest week)
#    is not ranked and the one of 1 Dec is.
s = StandIn(OLD + [D("2026-12-14")])
r = readings.positioning(s, "wti")
expect("the Monday report alone: the change is against the Tuesday report 6 days before, and nothing is passed over",
       r.values["net_change_on_week"] == net_of(D("2026-12-14")) - net_of(D("2026-12-08")) and r.values["days_to_compared_report"] == 6
       and "closer than a week" not in r.context, (r.values["net_change_on_week"], r.values["days_to_compared_report"]))
expect("the Monday report alone: one report a week, 14 Dec then 1 Dec, 24 Nov ...",
       picked(s)[-3:] == [D("2026-11-24"), D("2026-12-01"), D("2026-12-14")] and r.values["percentile_weeks"] == 156, picked(s)[-3:])

# 4. a report five days older is NOT the week before: the one before it is
s = StandIn(OLD + [D("2026-12-11"), D("2026-12-16")])
r = readings.positioning(s, "wti")
expect("a report 5 days older is passed over; the change is against the one before it",
       r.values["net_change_on_week"] == net_of(D("2026-12-16")) - net_of(D("2026-12-08")) and "The report of 2026-12-11 is closer" in r.context,
       (r.values["net_change_on_week"], r.values["days_to_compared_report"]))

# 5. two reports a week for good: Wednesday against Wednesday, Monday against Monday, each naming the one between,
#    and the rank over Wednesdays alone (or Mondays alone) back to the change of calendar
steady = list(TWICE)
d = D("2026-12-21")
while d <= D("2027-03-31"):
    steady += [d, d + dt.timedelta(days=2)]
    d += dt.timedelta(days=7)
s = StandIn(steady)
r = readings.positioning(s, "wti")
expect("two reports a week: Wednesday 31 Mar 2027 is compared with Wednesday 24 Mar, and Monday 29 Mar is named",
       r.period == D("2027-03-31") and r.values["net_change_on_week"] == net_of(D("2027-03-31")) - net_of(D("2027-03-24"))
       and r.values["days_to_compared_report"] == 7 and "The report of 2027-03-29 is closer" in r.context,
       (r.period, r.values["net_change_on_week"], r.context[:200]))
since = [x for x in picked(s) if x >= D("2026-12-14")]
expect("two reports a week: the weeks ranked since the change are the 16 Wednesdays, no Monday, and 156 weeks in all",
       len(since) == 16 and all(x.weekday() == 2 for x in since) and r.values["percentile_weeks"] == 156, since[:3])
s = StandIn(steady[:-1])
r = readings.positioning(s, "wti")
expect("two reports a week: Monday 29 Mar 2027 is compared with Monday 22 Mar, and Wednesday 24 Mar is named",
       r.period == D("2027-03-29") and r.values["net_change_on_week"] == net_of(D("2027-03-29")) - net_of(D("2027-03-22"))
       and "The report of 2027-03-24 is closer" in r.context, (r.period, r.values["net_change_on_week"], r.context[:200]))
since = [x for x in picked(s) if x >= D("2026-12-14")]
expect("two reports a week: from a Monday the weeks ranked since the change are the 16 Mondays",
       len(since) == 16 and all(x.weekday() == 0 for x in since), since[:3])

# 6. three years of two reports a week: 156 weeks, one report each (the last 156 rows would be 78 weeks of two)
long = []
d = D("2026-12-14")
while d <= D("2030-06-26"):
    long += [d, d + dt.timedelta(days=2)]
    d += dt.timedelta(days=7)
s = StandIn(long)
r = readings.positioning(s, "wti")
w = readings.positioning_window(s, IDS[0])[0]
wednesdays = [x for x in long if x.weekday() == 2][-156:]
expect("three years of two reports a week: the 156 Wednesdays to the latest are ranked", [x for x, _ in w] == wednesdays and r.values["percentile_weeks"] == 156,
       (len(w), w[0][0], w[-1][0]))
ordered = sorted(net_of(x) for x in wednesdays)
expect("three years of two reports a week: the 10th and 90th percentile lines are those of the same 156 weeks",
       r.values["net_p10"] == ordered[int(0.10 * 155)] and r.values["net_p90"] == ordered[int(0.90 * 155)]
       and sorted(net_of(x) for x in long[-156:])[int(0.10 * 155)] != ordered[int(0.10 * 155)], (r.values["net_p10"], ordered[int(0.10 * 155)]))

# 6b. the weeks ranked are the weeks there are
s = StandIn(OLD[-60:])
r = readings.positioning(s, "wti")
expect("a market with 60 weekly reports: 60 weeks are ranked, not 156", r.values["percentile_weeks"] == 60, r.values["percentile_weeks"])
sheet60 = excel.for_reading(r, s)[0]
expect("... and its sheet counts the 60 weeks", excel.evaluate(sheet60, s)[7] == 60 and excel.problems(sheet60, s) == [], excel.problems(sheet60, s))
# a report a day inside the far edge of the window (a holiday week, three years back): it does not add a week
edge = D("2026-12-08") - dt.timedelta(days=7 * 156 - 1)
s = StandIn(sorted(OLD + [edge]))
r = readings.positioning(s, "wti")
expect("a report just inside the far edge of the window: the window starts on it, and 156 weeks are ranked, not 157",
       r.values["percentile_weeks"] == 156 and readings.positioning_window(s, IDS[0])[1] == edge and edge not in picked(s),
       (r.values["percentile_weeks"], readings.positioning_window(s, IDS[0])[1]))
s = StandIn(OLD)
os.environ["LIBRARIAN_TODAY"] = "2027-02-15"      # the latest report is ten weeks old
r = readings.positioning(s, "wti")
expect("a latest report ten weeks old still has its whole window: 156 weeks", r.values["percentile_weeks"] == 156, r.values["percentile_weeks"])

# 7. a missing week: the change says how many days it spans, and the rank repeats the report before for that week
s = StandIn([x for x in OLD if x != D("2026-12-01")])
r = readings.positioning(s, "wti")
expect("a missing report: the change is against the report 14 days before and says so",
       r.values["days_to_compared_report"] == 14 and "report of 2026-11-24, 14 days before the latest" in r.context, r.context[:160])
expect("a missing report: 156 weeks are still ranked, the week without a report with the one before it",
       r.values["percentile_weeks"] == 156 and picked(s).count(D("2026-11-24")) == 2 and len(set(picked(s))) == 155, picked(s)[-4:])

# 8. the sheet rebuilds the reading, fetches the compared report by its date, and ranks one row a week
s = StandIn(TWICE)
r = readings.positioning(s, "wti")
sheet = excel.for_reading(r, s)[0]
got = excel.evaluate(sheet, s)
expect("the sheet of 16 Dec reproduces every figure of the reading", excel.problems(sheet, s) == [], excel.problems(sheet, s))
expect("the sheet fetches the report of 8 Dec for the change, not the row before the latest",
       sheet.rows[4].formula == f'=ES.Value("{IDS[0]}","2026-12-08")' and got[5] == week, (sheet.rows[4].formula, got[5]))
expect("the sheet's label names that report and the 8 days",
       "report of 2026-12-08, 8 days earlier" in sheet.rows[4].label, sheet.rows[4].label)
w_start = readings.positioning_window(s, IDS[0])[1]
expect("the sheet ranks 156 weeks, one row in seven, from the first day of the window",
       got[7] == 156 and sheet.window.start == w_start and sheet.window.step_days == 7, (got[7], sheet.window.start, w_start, sheet.window.step_days))
expect("in the workbook the rank and the count take the row of C1 and every seventh row above it, over a table that carries values forward",
       'SUMPRODUCT((MOD($C$1-INDEX(_xlfn.ANCHORARRAY($R$4),0,1),7)=0)*ISNUMBER(INDEX(_xlfn.ANCHORARRAY($R$4),0,2))*(INDEX(_xlfn.ANCHORARRAY($R$4),0,2)<=D4))'
       in excel._moved(sheet.rows[6].formula, sheet)
       and excel._moved(sheet.rows[7].formula, sheet) == 'SUMPRODUCT((MOD($C$1-INDEX(_xlfn.ANCHORARRAY($R$4),0,1),7)=0)*ISNUMBER(INDEX(_xlfn.ANCHORARRAY($R$4),0,2)))'
       and '"ffill","D")' in excel.history_formula(4, True, True) and '"#N/A","D")' in excel.history_formula(4, True),
       excel._moved(sheet.rows[6].formula, sheet))

# 9. what the checks must catch: sheets and a reading built by the old rules
old_rule = sheet.model_copy(deep=True)
old_rule.rows[4] = old_rule.rows[4].model_copy(update={"formula": f'=ES.Value("{IDS[0]}","2026-12-14")', "value": net_of(D("2026-12-14"))})
expect("a sheet whose change row reads the row before the latest (the old rule) is reported", excel.problems(old_rule, s) != [], excel.problems(old_rule, s))
fewer = sheet.model_copy(deep=True)
fewer.window = fewer.window.model_copy(update={"start": D("2025-06-17")})     # about the last 78 weeks: what 156 rows become
expect("a sheet whose window is the last year and a half is reported", excel.problems(fewer, s) != [], excel.problems(fewer, s))
every = sheet.model_copy(deep=True)
every.window = every.window.model_copy(update={"step_days": None})            # every report ranked: 157, two of them in one week
expect("a sheet that ranks every report, not one a week, is reported", excel.problems(every, s) != [], excel.problems(every, s))
planted = r.model_copy(deep=True)
planted.values["net_change_on_week"] = two_days
found = verify(DeskAnswer(summary="x", facts=[], readings=[planted]), s)
expect("a reading carrying the two-day change as the change on the week fails the re-check", any("positioning:wti" in p for p in found), found)
expect("the true reading passes the re-check", not any("positioning:wti" in p for p in verify(DeskAnswer(summary="x", facts=[], readings=[r]), s)), "")

# 10. the rules themselves are what the expectations rest on: put the old ones back and the figures are the old ones
saved = readings.WEEK_AT_LEAST_DAYS
readings.WEEK_AT_LEAST_DAYS = 1
broken = readings.positioning(s, "wti")
readings.WEEK_AT_LEAST_DAYS = saved
expect("with the week shortened to one day the change is the two-day one (so expectation 2 tests the rule)",
       broken.values["net_change_on_week"] == two_days and broken.values["days_to_compared_report"] == 2, broken.values["net_change_on_week"])
# ranked over every report, the two stand-ins of expectation 2 would have given two different percentiles
window = [x for x in TWICE if x > D("2026-12-16") - dt.timedelta(days=7 * 156)]
every_low = rank([-999999.0 if x == D("2026-12-14") else net_of(x) for x in window], net_of(D("2026-12-16")))
every_high = rank([999999.0 if x == D("2026-12-14") else net_of(x) for x in window], net_of(D("2026-12-16")))
expect("ranked over every report the passed-over report would move the percentile (so expectation 2 tests the weekly rule)",
       every_low != every_high and len(window) == 157, (every_low, every_high, len(window)))

wrong = 0
for what, ok, detail in checks:
    wrong += not ok
    print(("ok    " if ok else "WRONG ") + what + ("" if ok else f": {detail}"))
print(f"{len(checks) - wrong} of {len(checks)} as expected")
sys.exit(1 if wrong else 0)
