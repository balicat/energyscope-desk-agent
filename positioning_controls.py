"""Control for the positioning reading when a market is reported more than once a week.

    python positioning_controls.py     # exit 1 if any expectation fails

CFTC dated its weekly report by Tuesday's positions until December 2026 and has published two a week since
(Monday's and Wednesday's positions). Until 21 Dec 2026 the reading took the latest row minus the row before and
called it the change on the week, and ranked the latest against the last 156 ROWS. On 16 Dec that gave +7,030
contracts "on the week" for WTI (two days; +5,275 since the report of 8 Dec), and with two reports a week 156 rows
are a year and a half, not three years.

No model, no server, no lake: the four WTI series are replaced by stand-ins with known dates, so each expectation
below can be worked by hand. The rules under test (readings.positioning_window): the change is measured against the
latest report at least WEEK_AT_LEAST_DAYS older; the rank is over every report of the PERCENTILE_WEEKS weeks to
the latest.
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

# 1. one report a week: nothing changes. The change is against the report seven days before; 156 reports are ranked.
s = StandIn(OLD)
r = readings.positioning(s, "wti")
expect("weekly reports: the change is the latest minus the report 7 days before",
       r.values["net_change_on_week"] == net_of(D("2026-12-08")) - net_of(D("2026-12-01")) and r.values["days_to_compared_report"] == 7,
       (r.values["net_change_on_week"], r.values["days_to_compared_report"]))
expect("weekly reports: 156 reports are ranked, the 156 weeks to the latest", r.values["report_count"] == 156 and r.values["percentile_weeks"] == 156,
       r.values["report_count"])
expect("weekly reports: no report is named as passed over", "closer than a week" not in r.context, r.context[:160])
expect("weekly reports: the context names the report compared and the latest", "report of 2026-12-01, 7 days before the latest (2026-12-08)" in r.context,
       r.context[:160])

# 2. the lake on 16 Dec 2026: reports of 8, 14 and 16 Dec. The change is against 8 Dec, not 14 Dec.
s = StandIn(TWICE)
r = readings.positioning(s, "wti")
week, two_days = net_of(D("2026-12-16")) - net_of(D("2026-12-08")), net_of(D("2026-12-16")) - net_of(D("2026-12-14"))
expect("Monday and Wednesday reports: the Wednesday change is against the report of 8 Dec, 8 days before",
       r.values["net_change_on_week"] == week and r.values["days_to_compared_report"] == 8 and week != two_days,
       (r.values["net_change_on_week"], "against 8 Dec", week, "against 14 Dec", two_days))
expect("Monday and Wednesday reports: the report of 14 Dec is named as passed over",
       "The report of 2026-12-14 is closer than a week to the latest and is not what the change is measured against" in r.context, r.context[:260])
expect("Monday and Wednesday reports: 157 reports are ranked (156 weeks, one of them with two reports)", r.values["report_count"] == 157,
       r.values["report_count"])
sample = [net_of(d) for d in TWICE if d > D("2026-12-16") - dt.timedelta(days=7 * 156)]
by_hand = round(sum(x <= net_of(D("2026-12-16")) for x in sample) / len(sample) * 100, 1)
expect("Monday and Wednesday reports: the percentile is the latest's rank among those 157", r.values["net_percentile"] == by_hand and len(sample) == 157,
       (r.values["net_percentile"], by_hand, len(sample)))

# 3. the Monday report as the latest: six days after the Tuesday report, which is the week before
s = StandIn(OLD + [D("2026-12-14")])
r = readings.positioning(s, "wti")
expect("the Monday report alone: the change is against the Tuesday report 6 days before, and nothing is passed over",
       r.values["net_change_on_week"] == net_of(D("2026-12-14")) - net_of(D("2026-12-08")) and r.values["days_to_compared_report"] == 6
       and "closer than a week" not in r.context, (r.values["net_change_on_week"], r.values["days_to_compared_report"]))

# 4. a report five days older is NOT the week before: the one before it is
s = StandIn(OLD + [D("2026-12-11"), D("2026-12-16")])
r = readings.positioning(s, "wti")
expect("a report 5 days older is passed over; the change is against the one before it",
       r.values["net_change_on_week"] == net_of(D("2026-12-16")) - net_of(D("2026-12-08")) and "The report of 2026-12-11 is closer" in r.context,
       (r.values["net_change_on_week"], r.values["days_to_compared_report"]))

# 5. two reports a week for good: Wednesday against Wednesday, Monday against Monday, each naming the one between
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
s = StandIn(steady[:-1])
r = readings.positioning(s, "wti")
expect("two reports a week: Monday 29 Mar 2027 is compared with Monday 22 Mar, and Wednesday 24 Mar is named",
       r.period == D("2027-03-29") and r.values["net_change_on_week"] == net_of(D("2027-03-29")) - net_of(D("2027-03-22"))
       and "The report of 2027-03-24 is closer" in r.context, (r.period, r.values["net_change_on_week"], r.context[:200]))

# 6. three years of two reports a week: the window is still 156 weeks (the last 156 rows would be 78 weeks)
long = []
d = D("2026-12-14")
while d <= D("2030-06-26"):
    long += [d, d + dt.timedelta(days=2)]
    d += dt.timedelta(days=7)
s = StandIn(long)
r = readings.positioning(s, "wti")
w = readings.positioning_window(s, IDS[0])[0]
expect("three years of two reports a week: 312 reports are ranked and the first is within 156 weeks of the latest",
       r.values["report_count"] == 312 and 7 * 155 <= (w[-1][0] - w[0][0]).days < 7 * 156, (r.values["report_count"], w[0][0], w[-1][0]))
ordered = sorted(v for _, v in w)
expect("three years of two reports a week: the 10th and 90th percentile lines are those of the same 312 reports (not of the last 156 rows)",
       r.values["net_p10"] == ordered[int(0.10 * 311)] and r.values["net_p90"] == ordered[int(0.90 * 311)]
       and sorted(v for _, v in w[-156:])[int(0.10 * 155)] != ordered[int(0.10 * 311)], (r.values["net_p10"], ordered[int(0.10 * 311)]))
expect("three years of two reports a week: the window is said to be 156 weeks", r.values["percentile_weeks"] == 156, r.values["percentile_weeks"])

# 6b. the weeks the window covers are the weeks it covers (the tester, 21 Dec 2026)
s = StandIn(OLD[-60:])
r = readings.positioning(s, "wti")
expect("a market with 60 weekly reports: 60 reports over 60 weeks, not 156", r.values["report_count"] == 60 and r.values["percentile_weeks"] == 60,
       (r.values["report_count"], r.values["percentile_weeks"]))
sheet60 = excel.for_reading(r, s)[0]
expect("... and its sheet says the 60 weeks", "the 60 weeks to the latest" in sheet60.rows[7].label and excel.problems(sheet60, s) == [], sheet60.rows[7].label)
# a report a day inside the far edge of the window (a holiday week, three years back): 157 reports, still 156 weeks
edge = D("2026-12-08") - dt.timedelta(days=7 * 156 - 1)
s = StandIn(sorted(OLD + [edge]))
r = readings.positioning(s, "wti")
expect("a report at the far edge of the window: it is ranked, and the window is still said to be 156 weeks, not 157",
       r.values["report_count"] == 157 and r.values["percentile_weeks"] == 156 and readings.positioning_window(s, IDS[0])[0][0][0] == edge,
       (r.values["report_count"], r.values["percentile_weeks"]))
s = StandIn(OLD)
os.environ["LIBRARIAN_TODAY"] = "2027-02-15"      # the latest report is ten weeks old
r = readings.positioning(s, "wti")
expect("a latest report ten weeks old still has its whole window: 156 reports over 156 weeks",
       r.values["report_count"] == 156 and r.values["percentile_weeks"] == 156, (r.values["report_count"], r.values["percentile_weeks"]))

# 7. a missing week: the change says how many days it spans
s = StandIn([x for x in OLD if x != D("2026-12-01")])
r = readings.positioning(s, "wti")
expect("a missing report: the change is against the report 14 days before and says so",
       r.values["days_to_compared_report"] == 14 and "report of 2026-11-24, 14 days before the latest" in r.context, r.context[:160])

# 8. the sheet rebuilds the reading, and fetches the compared report by its date
s = StandIn(TWICE)
r = readings.positioning(s, "wti")
sheet = excel.for_reading(r, s)[0]
got = excel.evaluate(sheet, s)
expect("the sheet of 16 Dec reproduces every figure of the reading", excel.problems(sheet, s) == [], excel.problems(sheet, s))
expect("the sheet fetches the report of 8 Dec for the change, not the row before the latest",
       sheet.rows[4].formula == f'=ES.Value("{IDS[0]}","2026-12-08")' and got[5] == week, (sheet.rows[4].formula, got[5]))
expect("the sheet's label names that report and the 8 days, and the weeks of the window",
       "report of 2026-12-08, 8 days earlier" in sheet.rows[4].label and "the 156 weeks to the latest" in sheet.rows[7].label,
       (sheet.rows[4].label, sheet.rows[7].label))
w_start = readings.positioning_window(s, IDS[0])[0][0][0]
expect("the sheet counts 157 reports from the first date of the window", got[7] == 157 and sheet.window.start == w_start,
       (got[7], sheet.window.start, w_start))

# 9. what the checks must catch: a sheet and a reading built by the old rule
old_rule = sheet.model_copy(deep=True)
old_rule.rows[4] = old_rule.rows[4].model_copy(update={"formula": f'=ES.Value("{IDS[0]}","2026-12-14")', "value": net_of(D("2026-12-14"))})
expect("a sheet whose change row reads the row before the latest (the old rule) is reported", excel.problems(old_rule, s) != [], excel.problems(old_rule, s))
fewer = sheet.model_copy(deep=True)
fewer.window = fewer.window.model_copy(update={"start": D("2025-06-17")})     # about the last 78 weeks: what 156 rows become
expect("a sheet whose window is the last year and a half is reported", excel.problems(fewer, s) != [], excel.problems(fewer, s))
planted = r.model_copy(deep=True)
planted.values["net_change_on_week"] = two_days
found = verify(DeskAnswer(summary="x", facts=[], readings=[planted]), s)
expect("a reading carrying the two-day change as the change on the week fails the re-check", any("positioning:wti" in p for p in found), found)
expect("the true reading passes the re-check", not any("positioning:wti" in p for p in verify(DeskAnswer(summary="x", facts=[], readings=[r]), s)), "")

# 10. the rule itself is what the expectations rest on: with the old rule put back, the first of them must fail
saved = readings.WEEK_AT_LEAST_DAYS
readings.WEEK_AT_LEAST_DAYS = 1
broken = readings.positioning(s, "wti")
readings.WEEK_AT_LEAST_DAYS = saved
expect("with the week shortened to one day the change is the two-day one (so expectation 2 tests the rule)",
       broken.values["net_change_on_week"] == two_days and broken.values["days_to_compared_report"] == 2, broken.values["net_change_on_week"])

wrong = 0
for what, ok, detail in checks:
    wrong += not ok
    print(("ok    " if ok else "WRONG ") + what + ("" if ok else f": {detail}"))
print(f"{len(checks) - wrong} of {len(checks)} as expected")
sys.exit(1 if wrong else 0)
