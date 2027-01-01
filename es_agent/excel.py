"""Reproduce an answer's numbers in Excel, with the EnergyScope add-in.

For each fact, spread and reading in an answer, code writes a small sheet: a label, a formula and the value
The Librarian reported. In Excel the formulas fetch the inputs with `ES.Value` and do the arithmetic in plain
Excel, so a reader can check a number without trusting a model, this service or this module's word. The
sheets reach the reader two ways: as text to paste at cell A1, and as a workbook to download (`workbook`),
which is the one that works in every Excel: pasted text is read by the reader's locale, and where the list
separator is a semicolon and the decimal mark a comma (Spain, Germany) a pasted formula is refused and
"2.538" is read as 2538. A file stores formulas and numbers the same way everywhere.

Two rules keep it honest:

  - Inputs plus visible arithmetic. A formula either fetches one value of one series on one date
    (`=ES.Value("PET.RWTC.D","2026-11-17")`: one number, or the text "no value on 2026-11-17", never a
    neighbouring day; it needs add-in 3.2.0, released 19 Nov 2026) or is ordinary arithmetic on the cells
    above it. Dates are fixed, so the sheet gives the same numbers next month, unless the source revises a
    value: the last day or two of a futures series is revised after the fact, which is why a sheet carries
    the time its answer was given.
  - A sheet is shown only if it reproduces. `evaluate` computes every formula from the same data source the
    answer was checked against, and `sheets` drops any sheet whose result differs from the reported value.
    The release gate requires that none is dropped on the golden questions.

What `evaluate` proves is the logic of the sheet: the right series, the right dates, the right arithmetic.
It does not run Excel. That was done on 19 Nov 2026 with add-in 3.2.0 in Excel 16, on a few sheets, not on
all of them: five sheets entered one after another by a second reviewer (24 cells) and a workbook of four tabs
written by `workbook` (30 cells) gave the reported value in every cell.
It compares values, so a formula that fetches the wrong date passes when the series had the same value on
both days (found by this module's own control: WTI on a US holiday).

Dates are fixed in every sheet except the ES.Seasonal one: that function takes no end date and reads the latest
value, so its tab follows the next weekly figure (it says so in its first row).

A reading the EnergyScope server computed (engine.py) gets a sheet that calls the add-in function sending the
same request: =ES.Seasonal, =ES.Percentile, =ES.Stats, =ES.Spread, =ES.RollingCorr. Each row picks one field
out of the table the function fills (INDEX and MATCH on the field's name), so the reader sees the add-in's own
answer beside the one The Librarian gave. `evaluate` sends the same request to the server and rounds as the
add-in does. Where the figures can also be rebuilt from the series' own values (a percentile: COUNTIF over
the window), a second sheet does that in plain Excel.

Covered: latest values, changes, spreads, futures curves, crack spreads, seasonal comparisons, percentiles,
positioning, a series' history, the Dallas Fed survey beside WTI futures (`_survey`), the server readings above,
and the tightness scorecard (`_scorecard`: every line of evidence with its thresholds and its verdict, the groups
and the balance; three of its ten figures are the server's, typed in and labelled so, because a sheet cannot yet
rebuild them). Not yet: scenarios, watch
lists, the standing reports and the signals (their answers are text), and the server analytics whose add-in
table has no field names to look up (volatility, returns, breaks, tests).

The scorecard's verdict rows are the one place a formula is more than arithmetic: a comparison and IF. Excel
and the check here must agree on what those mean, and in one case they do not: Excel orders TRUE and FALSE
above every number, so `(B7=1)>0` is true whatever B7 holds. `evaluate` refuses a formula that compares a
true/false value, and the scorecard counts verdicts as sums (`(B7=1)+0`), which are numbers in both.
"""
from __future__ import annotations

import ast
import datetime as dt
import decimal
import io
import json
import operator
import re
import textwrap
import zipfile
from xml.sax.saxutils import escape

from pydantic import BaseModel

from es_agent import engine, prose, readings
from es_agent.models import DeskAnswer, Reading, SeriesFact, Spread
from es_agent.sources import DataSource

ADDIN_URL = "https://energyscope.io/excel"
ADDIN_VERSION = "3.2.0"   # the first with ES.Value
ADDIN_FIELD_VERSION = "3.3.0"   # the first whose analytics functions take a field as their last argument
# the first add-in a function's field needs, where it is later than ADDIN_FIELD_VERSION: The Librarian's own readings
# as functions (3.4.0), a field as a path into the answer (3.5.0), what is forming (3.6.0)
ADDIN_NEEDS = {"Balance": "3.4.0", "Record": "3.4.0", "Volatility": "3.5.0", "Breakpoints": "3.5.0", "Forming": "3.6.0"}
TOLERANCE_ABS, TOLERANCE_REL = 5e-5, 1e-6   # a formula reproduces a reported value within the larger of these


class Row(BaseModel):
    label: str
    formula: str
    value: float


class Window(BaseModel):
    """The run of observations a sheet's statistics are taken over: every value of one series from `start` to
    the sheet's date (the date most of its fetching rows use). Formulas name it W: COUNT(W), MIN(W), MAX(W),
    AVERAGE(W), STDEV.P(W) and COUNTIF(W,"<="&B1). A row-per-number sheet cannot hold 750 observations, so in
    the workbook W is a column of the tab's history table, and such a sheet cannot be pasted at A1.

    With `step_days` (7 for positioning) W is one value a week instead: the last value on or before the sheet's
    date and on or before every `step_days`-th day before it, back to `start` (readings.weekly). The tab's table
    then shows on every day the last value reported, and the statistics count every `step_days`-th row from its
    end. Only COUNT(W) and COUNTIF(W, ...) are written for such a window."""
    series_id: str
    start: dt.date
    step_days: int | None = None


class Sheet(BaseModel):
    """`weekly`: the tab's history table has a row a week, not a row a day (`weekly_history` decides it from the
    data when the sheets of an answer are made; it changes the workbook's tab and nothing a row says)."""
    title: str
    rows: list[Row]
    window: Window | None = None
    weekly: bool = False


def _get(series_id: str, d: dt.date) -> str:
    return f'=ES.Value("{series_id}","{d}")'


def for_fact(f: SeriesFact) -> Sheet:
    rows = [Row(label=f"{f.name}, {f.latest_period} ({f.units})", formula=_get(f.series_id, f.latest_period),
                value=f.latest_value)]
    if f.base_period is not None and f.base_value is not None and f.change_abs is not None:
        rows.append(Row(label=f"The same series on {f.base_period}", formula=_get(f.series_id, f.base_period),
                        value=f.base_value))
        rows.append(Row(label="Change", formula="=B1-B2", value=f.change_abs))
        if f.change_pct is not None:
            # of the SIZE of the base (ABS): a rise from a negative base is a positive percent, as the tool gives it
            rows.append(Row(label="Change, percent", formula="=(B1-B2)/ABS(B2)*100", value=f.change_pct))
    return Sheet(title=f.name, rows=rows)


def for_spread(s: Spread) -> Sheet:
    return Sheet(title=f"{s.name_a} minus {s.name_b}", rows=[
        Row(label=f"{s.name_a}, {s.period}", formula=_get(s.series_a, s.period), value=s.value_a),
        Row(label=f"{s.name_b}, {s.period}", formula=_get(s.series_b, s.period), value=s.value_b),
        Row(label=f"Spread ({s.units})", formula="=B1-B2", value=s.spread),
    ])


def _curve(r: Reading) -> Sheet:
    n = len(r.series_ids)
    rows = [Row(label=f"M{i + 1}, {r.period}", formula=_get(sid, r.period), value=r.values[f"M{i + 1}"])
            for i, sid in enumerate(r.series_ids)]
    rows.append(Row(label="M1 minus M2", formula="=B1-B2", value=r.values["M1_minus_M2"]))
    rows.append(Row(label=f"M1 minus M{n}", formula=f"=B1-B{n}", value=r.values[f"M1_minus_M{n}"]))
    return Sheet(title=r.title, rows=rows)


_CRACK_FORMULA = {"3-2-1": "=(2*B2*42+B3*42)/3-B1", "gasoline": "=B2*42-B1", "distillate": "=B3*42-B1"}


def _crack(r: Reading) -> Sheet:
    kind = r.key.split(":", 1)[1]
    crude, gasoline, distillate = r.series_ids
    return Sheet(title=r.title, rows=[
        Row(label=f"WTI, dollars a barrel, {r.period}", formula=_get(crude, r.period), value=r.values["crude"]),
        Row(label="Gulf Coast gasoline, dollars a gallon", formula=_get(gasoline, r.period),
            value=r.values["gasoline_per_gallon"]),
        Row(label="New York Harbor heating oil, dollars a gallon", formula=_get(distillate, r.period),
            value=r.values["distillate_per_gallon"]),
        Row(label=f"{kind} crack, dollars a barrel (42 gallons to the barrel)", formula=_CRACK_FORMULA[kind],
            value=r.values["crack"]),
    ])


def _survey(r: Reading) -> list[Sheet]:
    """A survey reading (readings.survey_breakeven, survey_forecast): each price and each survey figure fetched
    with ES.Value on its own date, and the gaps as plain differences.

    The futures rows come FIRST and are never outnumbered by the rows of another date, so the tab's date (the one
    most fetching rows use, the first on a tie) is the futures date: move it and the gaps are those of another
    day, while the survey's figures stay the survey's. A yearly value is dated the first day of its year and a
    quarterly one the first day of its quarter, as the lake stores them; ES.Value reads both (seen in Excel 16
    with add-in 3.5.0 on 21 Dec 2026). The forecast's own figures have a second tab, whose date is the survey's
    quarter: move it to another quarter's first day and it shows that survey."""
    v, d = r.values, r.period
    view, _, rest = r.key.split(":", 1)[1].partition(":")
    if view == "breakeven":
        year = dt.date(int(rest), 1, 1)
        rows = [
            Row(label=f"WTI front-month future (NYMEX CL), {d} ({r.units})", formula=_get(readings.WTI_FRONT, d), value=v["wti_front"]),
            Row(label=f"WTI 12th nearby month, the price a year ahead, {d}", formula=_get(readings.WTI_YEAR_AHEAD, d),
                value=v["wti_year_ahead"]),
            Row(label=f"WTI price needed to profitably drill a new well, the {rest} survey", formula=_get(readings.NEW_WELL, year),
                value=v["new_well"]),
            Row(label=f"WTI price needed to cover operating expenses of existing wells, the {rest} survey",
                formula=_get(readings.EXISTING_WELLS, year), value=v["existing_wells"]),
            Row(label="Front month minus the new-well price", formula="=B1-B3", value=v["front_minus_new_well"]),
            Row(label="A year ahead minus the new-well price", formula="=B2-B3", value=v["year_ahead_minus_new_well"]),
            Row(label="Front month minus the existing-wells price", formula="=B1-B4", value=v["front_minus_existing_wells"]),
            Row(label="A year ahead minus the existing-wells price", formula="=B2-B4", value=v["year_ahead_minus_existing_wells"]),
        ]
        if "new_well_a_year_earlier" in v:
            rows.append(Row(label="The new-well price in the survey a year earlier",
                            formula=_get(readings.NEW_WELL, dt.date(year.year - 1, 1, 1)), value=v["new_well_a_year_earlier"]))
        return [Sheet(title=r.title, rows=rows)]
    label, _, target = rest.partition(":")
    quarter = dt.date(int(label[:4]), 3 * int(label[5]) - 2, 1)
    names = readings.SURVEY_FORECAST
    rows = []
    if "year_end_contract" in v:
        rows.append(Row(label=f"WTI {target}-12 futures contract, {d} ({r.units})",
                        formula=_get(readings.year_end_contract(int(target)), d), value=v["year_end_contract"]))
    rows.append(Row(label=f"WTI front-month future (NYMEX CL), {d}", formula=_get(readings.WTI_FRONT, d), value=v["wti_front"]))
    rows.append(Row(label=f"The firms' average forecast for the end of {target}, the {label} survey",
                    formula=_get(names["forecast_average"], quarter), value=v["forecast_average"]))
    n = len(rows)   # the forecast's row
    if "year_end_contract" in v:
        rows.append(Row(label=f"Forecast minus the {target}-12 contract", formula=f"=B{n}-B1",
                        value=v["forecast_minus_year_end_contract"]))
    rows.append(Row(label="Forecast minus the front month", formula=f"=B{n}-B{n - 1}", value=v["forecast_minus_front"]))
    asked = [
        Row(label=f"Average forecast of WTI at the end of {target}, the {label} survey ({r.units})",
            formula=_get(names["forecast_average"], quarter), value=v["forecast_average"]),
        Row(label="Number of forecasts", formula=_get(names["forecast_count"], quarter), value=v["forecast_count"]),
        Row(label="Lowest forecast", formula=_get(names["forecast_low"], quarter), value=v["forecast_low"]),
        Row(label="Highest forecast", formula=_get(names["forecast_high"], quarter), value=v["forecast_high"]),
        Row(label="WTI spot price while the survey was collected", formula=_get(names["spot_when_surveyed"], quarter),
            value=v["spot_when_surveyed"]),
        Row(label="Average forecast minus WTI while the survey was collected", formula="=B1-B5",
            value=v["forecast_minus_spot_when_surveyed"]),
    ]
    return [Sheet(title=r.title, rows=rows), Sheet(title=f"The {label} survey's WTI forecasts", rows=asked)]


def _eia_outlook(r: Reading) -> Sheet:
    """A reading of EIA's outlook by edition (readings.eia_outlook): each edition's figure fetched with ES.Value on
    the edition's month, and every revision as a plain difference.

    The rows of the newest edition come first and no other date has as many, so the tab's date is the newest
    edition's month: move it to another month's first day and the two figures are that edition's. A monthly value is
    dated the first day of its month, as the lake stores it. The world balance is fetched as EIA prints it, net
    inventory withdrawals, and turned in the sheet: production less consumption is the withdrawals with the other
    sign."""
    v, d = r.values, r.period
    _, what, target = r.key.split(":")
    year = int(target)
    sid, before_id = readings.outlook_series(what, year), readings.outlook_series(what, year - 1)
    turned = readings.OUTLOOK[what][2] < 0
    months = prose._eia_outlook_editions(r)
    day = lambda k: dt.date.fromisoformat(months[k] + "-01")   # noqa: E731
    printed = "EIA's net inventory withdrawals" if turned else "EIA's figure"
    fetched = [("latest_edition", sid, d, f"{printed} for {year}, the edition of {d:%Y-%m} ({r.units})")]
    if "year_before" in v:
        fetched.append(("year_before", before_id, d, f"{printed} for {year - 1}, the same edition"))
    for key, words in (("edition_before", "the edition before it"), ("three_editions_before", "three editions before it"),
                       ("first_edition", f"the first edition to cover {year}")):
        if key in v and key in months:
            fetched.append((key, sid, day(key), f"{printed} for {year}, {words}, {months[key]}"))
    if "change_on_year_before_in_edition_before" in v and "edition_before" in months:
        fetched.append(("year_before_in_edition_before", before_id, day("edition_before"), f"{printed} for {year - 1}, the edition of {months['edition_before']}"))
    sign = -1.0 if turned else 1.0
    known = dict(v)
    if "change_on_year_before_in_edition_before" in v:   # what the edition before had for the year before: its figure less its growth
        known["year_before_in_edition_before"] = v["edition_before"] - v["change_on_year_before_in_edition_before"]
    rows = [Row(label=label, formula=_get(series, when), value=sign * known[key]) for key, series, when, label in fetched]
    at = {key: i + 1 for i, (key, *_rest) in enumerate(fetched)}

    def less(a: str, b: str) -> str:
        """a less b, as the reading has it: for the balance the cells hold withdrawals, so the difference is turned."""
        return f"=B{at[b]}-B{at[a]}" if turned else f"=B{at[a]}-B{at[b]}"

    if turned:
        rows.append(Row(label=f"Production less consumption for {year} (the withdrawals with the other sign)", formula=f"=-B{at['latest_edition']}",
                        value=v["latest_edition"]))
    for key, base, label in (("change_from_edition_before", "edition_before", "Revision in one edition"),
                             ("change_over_three_editions", "three_editions_before", "Revision over three editions"),
                             ("change_since_first_edition", "first_edition", "Revision since the first edition"),
                             ("change_on_year_before", "year_before", f"Change from {year - 1} to {year}, the newest edition")):
        if key in v and base in at:
            rows.append(Row(label=label, formula=less("latest_edition", base), value=v[key]))
    if "year_before_in_edition_before" in at:
        rows.append(Row(label=f"Change from {year - 1} to {year}, the edition before", formula=less("edition_before", "year_before_in_edition_before"),
                        value=v["change_on_year_before_in_edition_before"]))
        n = len(rows)
        rows.append(Row(label="Revision of that growth in one edition", formula=f"=B{n - 1}-B{n}", value=v["change_of_growth"]))
    return Sheet(title=r.title, rows=rows)


def _air_travel(r: Reading, source: DataSource) -> Sheet | None:
    """A reading of TSA's checkpoint numbers (readings.air_travel): the seven days to its date and the days of the two
    weeks a year earlier fetched with ES.Value, each week's mean with AVERAGE, the two changes as plain arithmetic.

    The newest day is the first row, so it is the tab's date and every other day is a number of days before it: move
    the date and the sheet compares the seven days to that day. The two weeks a year earlier share most of their
    days, so each day is fetched once and the two means are taken over ranges that overlap. The same dates a year
    earlier are written as the days they were for this reading's date; after a move across a leap day they are a day
    off the calendar."""
    last = r.period
    by = dict(source.history(readings.AIR_TRAVEL_SERIES, start=last - dt.timedelta(days=400)))
    week = [last - dt.timedelta(days=k) for k in range(7)]
    by_date = [readings._year_before(last) - dt.timedelta(days=k) for k in range(7)]
    by_weekday = [last - dt.timedelta(days=364 + k) for k in range(7)]
    before = sorted(set(by_date) | set(by_weekday), reverse=True)
    if any(d not in by for d in week + before):
        return None
    name = readings.AIR_TRAVEL_SERIES
    rows = [Row(label=f"People screened on {d}", formula=_get(name, d), value=by[d]) for d in week]
    rows.append(Row(label="Average of the seven days to the tab's date", formula="=AVERAGE(B1:B7)", value=sum(by[d] for d in week) / 7))
    rows += [Row(label=f"People screened on {d}, a year earlier", formula=_get(name, d), value=by[d]) for d in before]
    at = {d: 9 + k for k, d in enumerate(before)}
    now, means = 8, []
    for words, days in (("the same seven dates a year earlier", by_date), ("the seven days on the same weekdays a year earlier", by_weekday)):
        rows.append(Row(label=f"Average of {words}, {days[-1]} to {days[0]}", formula=f"=AVERAGE(B{at[days[0]]}:B{at[days[-1]]})",
                        value=sum(by[d] for d in days) / 7))
        means.append(len(rows))
    dates, weekdays = means
    v = r.values
    rows += [Row(label="Change on the same dates a year earlier", formula=f"=B{now}-B{dates}", value=v["change_on_same_dates"]),
             Row(label="Change on the same dates, percent", formula=f"=(B{now}-B{dates})/ABS(B{dates})*100", value=v["change_pct_on_same_dates"]),
             Row(label="Change on the same weekdays a year earlier", formula=f"=B{now}-B{weekdays}", value=v["change_on_same_weekdays"]),
             Row(label="Change on the same weekdays, percent", formula=f"=(B{now}-B{weekdays})/ABS(B{weekdays})*100", value=v["change_pct_on_same_weekdays"])]
    return Sheet(title=r.title, rows=rows)


def _crude_with_reserve(r: Reading) -> Sheet:
    """A reading of US crude stocks with the strategic reserve (readings.crude_with_reserve): the two series on the
    reading's two reports fetched with ES.Value, each change and the two together as plain arithmetic. The latest
    report of commercial crude is the first row, so it is the tab's date and the earlier report a number of days
    before it: move the date and the sheet shows the same stretch to that report."""
    v, last = r.values, r.period
    before = last - dt.timedelta(days=_days_between(r))
    crude, reserve = readings.CRUDE_COMMERCIAL, readings.CRUDE_RESERVE
    rows = [Row(label=f"US commercial crude stocks on {last} ({r.units})", formula=_get(crude, last), value=v["commercial"]),
            Row(label=f"US commercial crude stocks on {before}", formula=_get(crude, before), value=v["commercial_before"]),
            Row(label=f"Strategic Petroleum Reserve on {last}", formula=_get(reserve, last), value=v["reserve"]),
            Row(label=f"Strategic Petroleum Reserve on {before}", formula=_get(reserve, before), value=v["reserve_before"]),
            Row(label="Change of commercial crude stocks", formula="=B1-B2", value=v["commercial_change"]),
            Row(label="Change of the reserve", formula="=B3-B4", value=v["reserve_change"]),
            Row(label=f"Commercial crude and the reserve together on {last}", formula="=B1+B3", value=v["together"]),
            Row(label=f"Commercial crude and the reserve together on {before}", formula="=B2+B4", value=v["together_before"]),
            Row(label="Change of the two together", formula="=B7-B8", value=v["together_change"])]
    return Sheet(title=r.title, rows=rows)


def _hormuz_traffic(r: Reading, source: DataSource) -> Sheet | None:
    """A reading of traffic through the Strait of Hormuz (readings.hormuz_traffic): UKMTO's week fetched with ES.Value,
    PortWatch's seven days each fetched with ES.Value and added, the mean of 2022 with ES.Stats, and each average a
    day and each percent as plain arithmetic. The week's last day is the first row, so it is the tab's date and
    every other day is a number of days before it: move the date to another week's last day and the sheet shows that
    week. The year 2022 is written into ES.Stats and does not move. None when a day of PortWatch's seven is missing
    from the source, or the reading holds a value this sheet has no row for."""
    v, last, p = r.values, r.period, _Pasted()
    all_id, tankers_id = readings.HORMUZ_PORTWATCH_ALL, readings.HORMUZ_PORTWATCH_TANKERS
    days = [last - dt.timedelta(days=k) for k in range(7)]
    rows: dict[str, int] = {}

    def by_day(key: str, of: str) -> None:
        rows[key + "_a_day"] = p.add(f"{of}: average a day", f"=B{rows[key + '_week']}/7", v[key + "_a_day"])

    if "ukmto_week" in v:
        rows["ukmto_week"] = p.fetch(f"UKMTO: transits corroborated in the seven days to {last}", readings.HORMUZ_UKMTO_WEEK, last, v["ukmto_week"])
        by_day("ukmto", "UKMTO, all vessels")
        if "ukmto_tankers_week" in v:
            rows["ukmto_tankers_week"] = p.fetch("UKMTO: tankers among them", readings.HORMUZ_UKMTO_TANKERS_WEEK, last, v["ukmto_tankers_week"])
            by_day("ukmto_tankers", "UKMTO, tankers")
    if "portwatch_week" in v:
        for key, sid, of in (("portwatch", all_id, "all vessels"), ("portwatch_tankers", tankers_id, "tankers")):
            first, by = len(p.rows) + 1, dict(source.history(sid, start=days[-1]))
            if any(d not in by for d in days):
                return None
            for d in days:   # a day's own count is not a value of the reading: the seven together are held to it
                p.fetch(f"IMF PortWatch, {of}, on {d}", sid, d, by[d])
            rows[key + "_week"] = p.add(f"IMF PortWatch, {of}: the seven days together",
                                        "=" + "+".join(f"B{n}" for n in range(first, first + 7)), v[key + "_week"])
            by_day(key, f"IMF PortWatch, {of}")
    year = readings.HORMUZ_BASE_YEAR
    for key, sid, of in (("portwatch_2022_a_day", all_id, "all vessels"), ("portwatch_2022_tankers_a_day", tankers_id, "tankers")):
        rows[key] = p.add(f"IMF PortWatch, {of}: mean of the days of {year}",
                          fn_formula("stats", {"series": sid, "start": f"{year}-01-01", "end": f"{year}-12-31"}, "mean"), v[key])
    for key, base in (("ukmto", "portwatch_2022_a_day"), ("ukmto_tankers", "portwatch_2022_tankers_a_day"),
                      ("portwatch", "portwatch_2022_a_day"), ("portwatch_tankers", "portwatch_2022_tankers_a_day")):
        if key + "_pct_of_2022" in v:
            who = "UKMTO" if key.startswith("ukmto") else "IMF PortWatch"
            rows[key + "_pct_of_2022"] = p.add(f"{who}, {'tankers' if 'tankers' in key else 'all vessels'}: percent of the {year} level",
                                               f"=B{rows[key + '_a_day']}/B{rows[base]}*100", v[key + "_pct_of_2022"])
    if set(rows) != set(v):
        return None
    return Sheet(title=r.title, rows=p.rows)


def _storage_rank(r: Reading, source: DataSource) -> Sheet | None:
    """A reading of EU gas storage by country (readings.gas_storage_by_country): the EU's two figures and every
    country's two on the reading's day, each fetched with ES.Value, in the reading's own order (the least full first,
    then the smallest store first), so the sheet shows both rankings. The EU's figure is the first row: it is the
    tab's date, and every row is of that day. None when the reading holds a value this sheet has no row for."""
    v, day, p = r.values, r.period, _Pasted()
    rows: dict[str, int] = {}
    for prefix, sid, what in (("full_pct.", readings.GAS_STORAGE_FULL, "storage full, percent"),
                              ("twh.", readings.GAS_STORAGE_TWH, "gas held, TWh")):
        rows[prefix + "EU"] = p.fetch(f"EU as a whole: {what}, on {day}", sid.format("EU"), day, v[prefix + "EU"])
        ranked = [k for k in v if k.startswith(prefix) and not k.endswith(".EU")]
        for n, key in enumerate(ranked, 1):
            code = key.split(".", 1)[1]
            name = readings.EU_COUNTRIES.get(code, code)
            rows[key] = p.fetch(f"{n}. {name[0].upper() + name[1:]}: {what}", sid.format(code), day, v[key])
        if prefix == "full_pct.":
            rows["countries_count"] = p.typed("Countries ranked: every EU country with both figures on that day", v["countries_count"])
    if set(rows) != set(v):
        return None
    return Sheet(title=r.title, rows=p.rows)


def _part_of_total(r: Reading) -> Sheet:
    """A part against the rest of its total (readings.part_and_rest): the part and the total on the reading's two
    reports fetched with ES.Value, and the rest, each change, each percent and the part's share as plain arithmetic.
    The part's latest report is the first row, so it is the tab's date and the earlier report a number of days
    before it."""
    v, last = r.values, r.period
    before = last - dt.timedelta(days=_days_between(r))
    part, total = r.series_ids[0], r.series_ids[1]
    line = (r.title or "").split(" against the rest of ")[0] or part
    rows = [Row(label=f"{line} on {last} ({r.units})", formula=_get(part, last), value=v["part"]),
            Row(label=f"{line} on {before}", formula=_get(part, before), value=v["part_before"]),
            Row(label=f"The total on {last}", formula=_get(total, last), value=v["total"]),
            Row(label=f"The total on {before}", formula=_get(total, before), value=v["total_before"]),
            Row(label=f"The rest (the total less {line}) on {last}", formula="=B3-B1", value=v["rest"]),
            Row(label=f"The rest on {before}", formula="=B4-B2", value=v["rest_before"]),
            Row(label=f"Change of {line}", formula="=B1-B2", value=v["part_change"]),
            Row(label=f"Change of {line}, percent", formula="=B7/B2*100", value=v["part_change_pct"]),
            Row(label="Change of the rest", formula="=B5-B6", value=v["rest_change"]),
            Row(label="Change of the rest, percent", formula="=B9/B6*100", value=v["rest_change_pct"]),
            Row(label="Change of the total", formula="=B3-B4", value=v["total_change"]),
            Row(label="Change of the total, percent", formula="=B11/B4*100", value=v["total_change_pct"]),
            Row(label=f"{line} as a share of the total on {last}, percent", formula="=B1/B3*100", value=v["part_share_pct"]),
            Row(label=f"{line} as a share of the total on {before}, percent", formula="=B2/B4*100", value=v["part_share_pct_before"])]
    return Sheet(title=r.title, rows=rows)


def _days_between(r: Reading) -> int:
    """The days between the two reports of a crude-with-reserve reading, as the reading itself holds them. Never
    the lookback asked for: a year back on a weekly series is the report nearest that day, 364 days back, and 30 days
    back is the report 28 or 35 days back. The release gate of 30 Dec 2026 (a9f835f) was blocked by a sheet that asked
    for a value exactly 365 days back, a day no report has: this read the two dates out of the reading's text with a
    pattern that knew "from" in small letters only, and fell back on the lookback."""
    return int(r.values["days_between"])


def survey_sheets_owed(r: Reading) -> int:
    """How many sheets a survey reading owes (the eval counts them): one for a breakeven, two for a forecast."""
    return 2 if r.key.startswith("survey:forecast:") else 1


# ---- the add-in's own analytics functions
#
# Each sends one request to one server action and fills a two-column table, the field's name on the left (the
# add-in's code, Functions.cs, names the fields and rounds the numbers). A row here is one field of that table,
# named as the function's last argument (add-in 3.3.0):
#     =ES.Seasonal("PET.WCESTUS1.W",5,,"seasonal_avg")
# Every argument the function has is written, an empty one too (the ",," above is its start date), so the field is
# always the last. The add-in answers every field of one call from one request. Until 19 Dec 2026 a row was
#     =INDEX(ES.Seasonal("PET.WCESTUS1.W",5),MATCH("seasonal_avg",INDEX(ES.Seasonal("PET.WCESTUS1.W",5),0,1),0),2)
# which the owner, opening a workbook, called "a lot of index... match": no analyst would write it.

FUNCTIONS = {
    # reading tool: (add-in function, server action, request fields in the function's argument order, places)
    "seasonal": ("Seasonal", "seasonal", ("series", "lookback_years", "start"), 4),
    "percentile": ("Percentile", "percentile", ("series", "as_of", "start", "end"), 4),
    "stats": ("Stats", "stats", ("series", "start", "end"), None),
    "spread_stats": ("Spread", "spread", ("series_a", "series_b", "start", "end"), 4),
    "rolling_correlation": ("RollingCorr", "rolling_correlation", ("series_a", "series_b", "window", "start", "end"), 4),
    # The Librarian's own balance, which the server computes with the same file (flight/librarian_actions.py):
    # ES.Balance(product, as_of, field), add-in 3.4.0. Its numbers are whole, so nothing is rounded.
    "balance": ("Balance", "balance", ("product", "as_of"), None),
    "record": ("Record", "record", ("signal", "as_of"), None),   # ES.Record(signal, as_of, field): its values are rounded already
    # Two whose table is not "name | value": their field is a path into the server's answer, as the reading names
    # its values ("current.rolling_vol", "breakpoints.3.shift"; lists count from 1). Add-in 3.5.0.
    "volatility": ("Volatility", "volatility", ("series", "window", "start", "end"), None),
    "breakpoints": ("Breakpoints", "breakpoints", ("series", "n_bkps", "start", "end", "min_shift"), None),
    # What is forming: ES.Forming("patterns.high_runs_low_gasoline.gap"), add-in 3.6.0. The function takes no argument
    # of its own: the server's action answers with the whole outlook in a short form, and the field is a path into it.
    "forming": ("Forming", "forming", (), None),
}
# the fields a sheet shows, with the words for them; a value_in_YYYY field is the row the add-in labels YYYY
SHOWN = {
    "seasonal": [("current_value", "Latest value"), ("seasonal_avg", "Average of the same week or month in earlier years"),
                 ("seasonal_min", "Lowest of those years"), ("seasonal_max", "Highest of those years"),
                 ("delta_vs_avg", "Latest minus that average"), ("pct_vs_avg", "That difference, percent of the average"),
                 ("zscore", "Standard deviations from the average"), ("percentile", "Percentile among those years")],
    "percentile": [("target_value", "Latest value"), ("percentile", "Percentile in the window"),
                   ("zscore", "Standard deviations from the window's mean"), ("mean", "Mean of the window"),
                   ("median", "Median"), ("min", "Lowest"), ("max", "Highest"), ("observations", "Values in the window")],
    "stats": [("count", "Values in the window"), ("mean", "Mean"), ("median", "Median"), ("std", "Standard deviation"),
              ("min", "Lowest"), ("max", "Highest"), ("first_value", "First value"), ("last_value", "Last value"),
              ("pct_change", "Change from first to last, percent")],
    "spread_stats": [("current_spread", "Spread on the latest common date"), ("mean", "Mean of the spread"),
                     ("std", "Standard deviation"), ("min", "Lowest"), ("max", "Highest"), ("zscore", "z-score now"),
                     ("percentile", "Percentile now"), ("half_life", "Half-life, observations"),
                     ("observations", "Common dates in the window")],
    "volatility": [("current.rolling_vol", "Rolling volatility over the window, annualised, as a fraction"),
                   ("current.garch_vol", "GARCH(1,1) volatility, annualised, as a fraction")],
    "breakpoints": [("n_breakpoints", "Breaks found in the window")],
    "rolling_correlation": [("overall_correlation", "Correlation over the whole window"),
                            ("current_correlation", "Correlation now (the last window)"),
                            ("min_correlation", "Lowest"), ("max_correlation", "Highest"),
                            ("observations", "Common dates")],
}
# function, its own arguments (every one, in order), the field. Only the functions above: =ES.Value("X","2026-11-17")
# also ends in a quoted argument and is not one of these.
_FN_ARGS = re.compile(r'^=ES\.(' + "|".join(v[0] for v in FUNCTIONS.values() if v[2]) + r')\((.*),"([^"]+)"\)$')
# a function that takes no argument of its own (ES.Forming): the field is all it is given
_FN_BARE = re.compile(r'^=ES\.(' + "|".join(v[0] for v in FUNCTIONS.values() if not v[2]) + r')\("([^"]+)"\)$')


class _FN:
    """One row's formula as a call of one of the functions above with a field: `match` gives None, or what a
    regular expression's match gives by number: [1] the function, [2] its own arguments as written ("" for a
    function that takes none), [3] the field."""

    @staticmethod
    def match(formula: str):
        m = _FN_ARGS.match(formula)
        if m:
            return (m[0], m[1], m[2], m[3])
        m = _FN_BARE.match(formula)
        return (m[0], m[1], "", m[2]) if m else None


def _arg(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return repr(v)
    return '"' + str(v).replace('"', '""') + '"'


def fn_call(tool: str, body: dict) -> str:
    """The add-in call that sends this request: ES.Seasonal("PET.WCESTUS1.W",5). Trailing empty arguments are dropped."""
    name, _, fields, _ = FUNCTIONS[tool]
    args = [_arg(body.get(f)) for f in fields]
    while args and args[-1] == "":
        args.pop()
    return f"ES.{name}({','.join(args)})"


def fn_formula(tool: str, body: dict, field: str) -> str:
    """One field of the function's table: =ES.Seasonal("PET.WCESTUS1.W",5,,"seasonal_avg"). Every argument of the
    function is written, so the field stands last whatever the request left out."""
    name, _, fields, _ = FUNCTIONS[tool]
    if not fields:
        return f"=ES.{name}({_arg(str(field))})"
    return f"=ES.{name}({','.join(_arg(body.get(f)) for f in fields)},{_arg(str(field))})"


def addin_version(sheets: list) -> str:
    """The add-in version a set of sheets needs: the latest that any of its functions needs (ADDIN_NEEDS), 3.3.0 when
    a row names a field of an older function, 3.2.0 otherwise."""
    fns = {m[1] for s in sheets for r in s.rows if (m := _FN.match(r.formula))}
    if not fns:
        return ADDIN_VERSION
    return max((ADDIN_NEEDS.get(f, ADDIN_FIELD_VERSION) for f in fns), key=lambda v: tuple(int(x) for x in v.split(".")))


def _function_sheet(r: Reading) -> Sheet | None:
    tool = (r.request or {}).get("tool")
    if tool not in FUNCTIONS or tool not in SHOWN:     # a function with a sheet of its own (forming) is not built here
        return None
    body = r.request["body"]
    rows = []
    for field, words in SHOWN[tool]:
        if field in r.values:
            rows.append(Row(label=f"{words} ({field})", formula=fn_formula(tool, body, field), value=r.values[field]))
    if tool == "seasonal" and rows:
        # ES.Seasonal takes no end date: it compares the latest value, so this tab moves with the next one
        rows[0] = rows[0].model_copy(update={"label": rows[0].label + "; ES.Seasonal reads the latest value, so "
                                                                        "after the next one this tab moves with it"})
    if tool == "seasonal":
        for k, v in r.values.items():
            if k.startswith("value_in_"):
                year = k.removeprefix("value_in_")
                rows.append(Row(label=f"The value in {year}", formula=fn_formula(tool, body, year), value=v))
    if tool == "volatility":
        # the same in percent, worked out in the sheet as the reading works it out (the value times a hundred)
        for n, (field, words) in enumerate([x for x in SHOWN[tool] if x[0] in r.values], start=1):
            if field + "_pct" in r.values:
                rows.append(Row(label=words.replace("as a fraction", "in percent"), formula=f"=ROUND(B{n}*100,6)",
                                value=r.values[field + "_pct"]))
    if tool == "breakpoints":
        # the latest breaks, newest last: the level before, the level after and the shift, each as the server gives it
        found = sorted({int(k.split(".")[1]) for k in r.values if k.startswith("breakpoints.") and k.endswith(".shift")})
        for k in found[-BREAKS_SHOWN:]:
            which = f"Break {k} of {len(found)}" + (" (the latest)" if k == found[-1] else "")
            # what the two means are is said in the label: the server averages ten observations on each side of a
            # break, and "the average level before it" read as the level of the whole stretch (the tester, 22 Dec 2026)
            near = engine.BREAK_NEIGHBOURS
            for name, words in (("mean_before", f"the average of the {near} observations before it"),
                                ("mean_after", f"the average of the {near} observations from it on"),
                                ("shift", "the jump at the break, the second less the first")):
                field = f"breakpoints.{k}.{name}"
                if field in r.values:
                    rows.append(Row(label=f"{which}: {words} ({field})", formula=fn_formula(tool, body, field), value=r.values[field]))
    if not rows:
        return None
    # the function first: a tab name is cut at 31 characters, and several tabs of one answer share a series name
    return Sheet(title=f"ES.{FUNCTIONS[tool][0]}: {r.title}", rows=rows)


# ---- what is forming: the add-in's ES.Forming, from the server's action `forming` --------------------------------
# The action gives the signal outlook in a short form (flight workspace_routes.forming_short): the same figures the
# forming reading read from the outlook itself, renamed and joined and not computed again. The reading names a value
# <pattern>.<the condition in its way>.gap; the short form holds it at patterns.<pattern>.gap. `forming_path` is that
# renaming and nothing else, and the sheet's check asks the action for every row before the sheet is shown: a name
# that the two sides no longer share hides the sheet, it does not show a wrong figure.
_FORMING_COUNTS = {
    "firing_count": ("counts.firing", "Patterns firing"),
    "forming_count": ("counts.forming", "Patterns forming"),
    "one_short_count": ("counts.one_short", "Patterns one condition short"),
    "incomplete_count": ("counts.incomplete", "Patterns that could not be checked"),
    "off_count": ("counts.off", "Patterns that are off"),
    "patterns_total": ("counts.patterns", "Patterns in all"),
    "checked_count": ("counts.checked", "Patterns that could be checked"),
    "conditions_total": ("counts.conditions", "Conditions in all"),
    "holding_count": ("counts.holding", "Conditions that hold now"),
    "close_count": ("counts.close", "Conditions within one typical weekly move of their line whose record tells such weeks from others"),
    "within_one_move_count": ("counts.within_one_move", "Conditions that do not hold and are within one typical weekly move of their line"),
    "with_a_distance_count": ("counts.with_a_distance", "Conditions whose gap is given in typical weekly moves"),
}
# The words of a row. A label is read in the tab, where it has room for about 100 characters before the Value
# column (columns A, B and C; the owner's Excel, 26 Dec 2026: 25 of 40 labels were cut, the longest was 213, and a
# pattern's six record rows differed only at their cut end). So: no path in the label (the formula beside it holds
# it), the catalogue's ids as words ("high runs low gasoline"), a pattern's figure as "<pattern> / <the condition in
# its way>: <figure>", and short words for the record, each row's own first.
FORMING_LABEL_MOST = 100
_FORMING_RATES = {   # a rate's name in the reading: where the short form holds it, and which weeks it counts
    "after_forming_week": ("patterns", "within one typical move"),
    "after_one_short_week": ("patterns", "further off"),
    "after_close_week": ("conditions", "within one typical move"),
    "after_far_week": ("conditions", "further off"),
}
_FORMING_RATE_PARTS = {
    "fired_count": "weeks {which} that were followed by firing within 4 weeks",
    "weeks_count": "all weeks with the condition {which}",
    "pct": "percent of weeks {which} followed by firing within 4 weeks",
}
_FORMING_FIGURES = {
    "gap": "gap to this week's line", "current": "the series now", "line": "this week's line",
    "prior_years": "prior years the line is taken from", "value": "the measure now",
    "gap_in_typical_moves": "gap in typical weekly moves", "typical_move": "one typical weekly move",
    "past_its_line_by": "how far past its line", "threshold": "the rule's threshold", "low": "the rule's lower bound",
    "high": "the rule's upper bound",
}


def _spoken(name: str) -> str:
    """A catalogue id as words: "high_runs_low_gasoline" -> "high runs low gasoline"."""
    return name.replace("_", " ")


def forming_path(key: str) -> tuple[str, str] | None:
    """Where the server's short form of the outlook holds one value of a forming reading, and the words for it:
    (path, words). None for a value the short form does not hold: `matched_count`, how many conditions a word of
    the question named, is the reading's own count."""
    if key in _FORMING_COUNTS:
        return _FORMING_COUNTS[key]
    parts = key.split(".")
    if len(parts) == 3 and parts[1] in _FORMING_RATES and parts[2] in _FORMING_RATE_PARTS:
        group, which = _FORMING_RATES[parts[1]]
        return f"{group}.{parts[0]}.{parts[1]}.{parts[2]}", f"{_spoken(parts[0])}: {_FORMING_RATE_PARTS[parts[2]].format(which=which)}"
    if len(parts) == 3 and parts[2] in _FORMING_FIGURES:      # <pattern>.<the condition in its way>.<figure>
        return f"patterns.{parts[0]}.{parts[2]}", f"{_spoken(parts[0])} / {_spoken(parts[1])}: {_FORMING_FIGURES[parts[2]]}"
    if len(parts) == 2 and parts[1] in _FORMING_FIGURES:      # <condition>.<figure>, the rule's threshold too
        return f"conditions.{parts[0]}.{parts[1]}", f"{_spoken(parts[0])}: {_FORMING_FIGURES[parts[1]]}"
    return None


def forming_label(key: str, unit: str | None = None) -> str | None:
    """The label of a forming sheet's row: the words for the value and its unit, a capital first. Where that is
    longer than a tab shows (FORMING_LABEL_MOST) and the row is a pattern's figure, the condition's name is left
    out: the figure's words must not be the part that is cut."""
    at = forming_path(key)
    if at is None:
        return None
    unit = f", {unit}" if unit and unit not in ("1", "percent") else ""
    words = at[1] + unit
    parts = key.split(".")
    if len(words) > FORMING_LABEL_MOST and len(parts) == 3 and parts[2] in _FORMING_FIGURES:
        words = f"{_spoken(parts[0])}: {_FORMING_FIGURES[parts[2]]}{unit}"
    return words[:1].upper() + words[1:]


def _forming(r: Reading) -> Sheet | None:
    """A forming reading as rows of the add-in's ES.Forming: each figure the reading holds, by its path in the
    server's short form of the outlook. The outlook is of this week: the tab moves with the next reports, as the
    answer would."""
    rows = []
    for key, value in r.values.items():
        at = forming_path(key)
        if at is None:
            continue
        rows.append(Row(label=forming_label(key, (r.value_units or {}).get(key)), formula=fn_formula("forming", {}, at[0]), value=value))
    if not rows:
        return None
    return Sheet(title=f"ES.Forming: {r.title}", rows=rows)


def _balance(r: Reading) -> Sheet:
    """A balance as fifteen rows: each figure from the add-in's ES.Balance for the reading's own date, and the
    differences worked out in the sheet (stocks against the usual change, each of the four flows against its usual). The
    server computes ES.Balance with the file that wrote the reading (balance_core.py), so the two agree unless the
    weekly reports have been revised since."""
    from . import balance_core
    product = r.key.split(":", 1)[1]
    body = {"product": product, "as_of": str(r.period)}
    fn = lambda field: fn_formula("balance", body, field)   # noqa: E731
    v = r.values
    rows = [Row(label="Stocks, change over the four weeks, thousand barrels (stock_change_4w)", formula=fn("stock_change_4w"),
                value=v["stock_change_4w"]),
            Row(label="The usual change for those weeks: the same four weeks of the previous five years (usual_stock_change_4w)",
                formula=fn("usual_stock_change_4w"), value=v["usual_stock_change_4w"]),
            Row(label="Stocks against the usual change", formula="=B1-B2", value=v["swing_vs_usual"])]
    for name, _, _, words in balance_core.PRODUCTS[product]["flows"]:
        what = words[0].upper() + words[1:]
        n = len(rows)
        rows += [Row(label=f"{what}, average of the four weeks, thousand barrels a day ({name}_4w)", formula=fn(f"{name}_4w"),
                     value=v[f"{name}_4w"]),
                 Row(label=f"{what}, usual for those weeks ({name}_usual)", formula=fn(f"{name}_usual"), value=v[f"{name}_usual"]),
                 Row(label=f"{what} against usual", formula=f"=B{n + 1}-B{n + 2}", value=v[f"{name}_vs_usual"])]
    return Sheet(title=f"ES.Balance: {r.title}", rows=rows)


BREAKS_SHOWN = 3   # a three-year window of a daily price has twenty breaks or more: the sheet shows the latest


def _answer_field(doc, field: str):
    """One value of a server answer: a key of its top level (a record's "after_1m.median_change_pct" is one key), or
    a path into it as the reading names its values ("current.rolling_vol", "breakpoints.3.shift": lists count from
    1). None when the answer has no such value. The add-in's JsonField reads a path the same way."""
    if isinstance(doc, dict) and field in doc:
        return doc[field]
    at = doc
    for step in field.split("."):
        if isinstance(at, dict) and step in at:
            at = at[step]
        elif isinstance(at, list) and step.isdigit() and 1 <= int(step) <= len(at):
            at = at[int(step) - 1]
        else:
            return None
    return at


def _parse_args(text: str) -> list:
    """The arguments of an add-in call as written by `fn_call`: quoted text, numbers, or empty."""
    out, i, n = [], 0, len(text)
    while i <= n:
        if i < n and text[i] == '"':
            j, buf = i + 1, []
            while j < n:
                if text[j] == '"' and j + 1 < n and text[j + 1] == '"':
                    buf.append('"'); j += 2; continue
                if text[j] == '"':
                    break
                buf.append(text[j]); j += 1
            out.append("".join(buf)); i = j + 2
        else:
            j = text.find(",", i)
            j = n if j < 0 else j
            tok = text[i:j].strip()
            out.append(None if tok == "" else (int(tok) if re.fullmatch(r"-?\d+", tok) else float(tok)))
            i = j + 1
    return out


def _function_value(name: str, args: str, field: str, source: DataSource, asked: dict | None = None) -> float:
    """What the add-in shows for one field: the server's answer to the request the call sends, rounded as the
    add-in rounds it. `asked` keeps the answers of one sheet's check by request: every row of a sheet sends the
    same request (as the add-in answers every field of one call from one request), and a record takes the
    server seconds. Without it a record's sheet of 18 fields was 18 computations of the record before the answer
    could be shown (an independent review, 21 Dec 2026: 50 seconds)."""
    spec = next((v for v in FUNCTIONS.values() if v[0] == name), None)
    if spec is None:
        raise ValueError(f"ES.{name} is not a function this module writes")
    _, action, fields, places = spec
    body = {f: v for f, v in zip(fields, _parse_args(args)) if v is not None}
    key = (action, json.dumps(body, sort_keys=True))
    if asked is not None and key in asked:
        doc = asked[key]
    else:
        doc = source.action(action, body)
        if asked is not None:
            asked[key] = doc
    if field.isdigit():
        raw = (doc.get("history_by_year") or {}).get(field)
    else:
        raw = _answer_field(doc, field)
    if raw is None or isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError(f"ES.{name} has no number for {field}")
    return float(raw) if places is None else round(float(raw), places)


# The share of the window at or below the latest, as _rank. Guarded: when the latest is not a number (the
# reader moved the date to a day without a value, and the cell says "no value on ...") COUNTIF counts nothing and
# the bare formula showed 0.00, which reads as "the lowest of the window". It shows nothing instead.
RANK = '=IF(ISNUMBER(B1),ROUND(COUNTIF(W,"<="&B1)/COUNT(W)*100,1),"")'


# The percentile the server reports, rebuilt from the window's values. The server ranks as scipy's
# percentileofscore(kind="rank") does: the share below the latest and the share at or below it are averaged,
# with the latest itself counted as half a value (it is always in the window: the window ends on its date).
# Without ties that is COUNTIF "<=" alone; with ties it is not: Henry Hub had 15 days at the latest price on
# 21 Nov 2026 and COUNTIF "<=" gave 66.93 where the server says 65.93.
RANK_EXACT = '=IF(ISNUMBER(B1),(COUNTIF(W,"<"&B1)+COUNTIF(W,"<="&B1)+1)/2/COUNT(W)*100,"")'


def _percentile(r: Reading, source: DataSource) -> Sheet | None:
    """The latest value against its own last N years, rebuilt in plain Excel from every value of the window
    the server ranked (from the request's start to the latest date)."""
    series_id = r.series_ids[0]
    # No sheet for a quarterly series: ES.Table returns no value for one at any window (the server's date filter
    # for quarterly periods; tried in Excel at one year and five), so the statistics would have nothing under
    # them, and the check without Excel could not see that.
    hit = source.meta(series_id)
    if hit is None or hit.frequency == "Q" or series_id.endswith(".Q") or not r.request:
        return None
    start = dt.date.fromisoformat(r.request["body"]["start"])
    hist = [(d, v) for d, v in source.history(series_id, start=start) if d <= r.period]
    if len(hist) < 20 or hist[-1][0] != r.period:
        return None
    rows = [
        Row(label=f"Latest, {r.period} ({r.units})", formula=_get(series_id, r.period), value=r.values["target_value"]),
        Row(label="Percentile: the latest's rank in the window (values equal to it count half)", formula=RANK_EXACT,
            value=r.values["percentile"]),
        Row(label="Lowest value of the window", formula="=MIN(W)", value=r.values["min"]),
        Row(label="Highest value of the window", formula="=MAX(W)", value=r.values["max"]),
        Row(label="Mean of the window", formula="=AVERAGE(W)", value=r.values["mean"]),
        Row(label="Values in the window", formula="=COUNT(W)", value=r.values["observations"]),
    ]
    return Sheet(title=f"Rank from the values: {r.title}", rows=rows, window=Window(series_id=series_id, start=hist[0][0]))


def _history(r: Reading, source: DataSource) -> Sheet | None:
    """A series over its window: the table beside the rows holds every value; the rows check the ends and range."""
    series_id = r.series_ids[0]
    hit = source.meta(series_id)
    if hit is None or hit.frequency == "Q" or series_id.endswith(".Q") or not r.request:
        return None
    start = dt.date.fromisoformat(r.request["body"]["start"])
    hist = [(d, v) for d, v in source.history(series_id, start=start) if d <= r.period]
    if len(hist) < 2 or hist[-1][0] != r.period:
        return None
    return Sheet(title=f"History: {r.title}", window=Window(series_id=series_id, start=hist[0][0]), rows=[
        Row(label=f"Latest, {r.period} ({r.units})", formula=_get(series_id, r.period), value=r.values["latest"]),
        Row(label=f"First value of the window, {hist[0][0]}", formula=_get(series_id, hist[0][0]), value=r.values["first"]),
        Row(label="Change over the window", formula="=B1-B2", value=r.values["change"]),
        # no such row for a window that begins at zero: the reading holds no percent then (engine._history)
        *([Row(label="Change, percent", formula="=(B1-B2)/ABS(B2)*100", value=r.values["change_pct"])] if "change_pct" in r.values else []),
        Row(label="Lowest value of the window", formula="=MIN(W)", value=r.values["low"]),
        Row(label="Highest value of the window", formula="=MAX(W)", value=r.values["high"]),
        Row(label="Mean of the window", formula="=AVERAGE(W)", value=r.values["average"]),
        Row(label="Values in the window", formula="=COUNT(W)", value=r.values["observations"]),
    ])


def _positioning(r: Reading, source: DataSource) -> Sheet | None:
    """Managed-money positioning: four figures of the latest report, the change since the report a week earlier,
    and the net position ranked among one report a week. The window, its weekly pick and the compared report come
    from readings.positioning_window, as the reading's own do: a market reported twice a week has a report
    closer than a week, the row before the latest is then not the one compared, and ranking every report would
    weigh its weeks twice."""
    net_id, long_id, short_id, oi_id = r.series_ids
    window = readings.positioning_window(source, net_id)
    if window is None or window[0][-1][0] != r.period:
        return None
    _, start, (before, before_value) = window
    days = (r.period - before).days
    rows = [
        Row(label=f"Managed money, net position, {r.period} (contracts)", formula=_get(net_id, r.period),
            value=r.values["managed_money_net"]),
        Row(label="Managed money, long", formula=_get(long_id, r.period), value=r.values["managed_money_long"]),
        Row(label="Managed money, short", formula=_get(short_id, r.period), value=r.values["managed_money_short"]),
        Row(label="Open interest", formula=_get(oi_id, r.period), value=r.values["open_interest"]),
        Row(label=f"Net position in the report of {before}, {days} days earlier (the latest at least "
                  f"{readings.WEEK_AT_LEAST_DAYS} days older)", formula=_get(net_id, before), value=before_value),
        Row(label="Change in the net position since that report", formula="=B1-B5", value=r.values["net_change_on_week"]),
        Row(label="Percentile: the share of the weeks at or below the latest, one report a week (the position as last "
                  "reported on the date in C1 and on every seventh day before it)", formula=RANK, value=r.values["net_percentile"]),
        Row(label="Weeks ranked", formula="=COUNT(W)", value=r.values["percentile_weeks"]),
    ]
    return Sheet(title=r.title, rows=rows, window=Window(series_id=net_id, start=start, step_days=readings.WEEK_DAYS))


# ---- the tightness scorecard (evidence:crude_tightness): every line of evidence with its thresholds and its
#      verdict, then each group's verdict and the balance, by the rules readings.evidence applies.
#
# A verdict is a number, because a sheet's rows hold numbers: 1 tight, 0 neutral, -1 loose. A threshold is a row
# of its own holding the number, so a reader can change it and watch the verdicts below move.
#
# Where a line's figure comes from, said in its label:
#   - fetched: the WTI and Brent curves, spot against its own future, the four-week stock change and its usual,
#     refinery utilisation (ES.Value), and the seasonal percentile of crude stocks (ES.Seasonal, which reads the
#     latest value and so moves with the next weekly figure);
#   - TYPED IN, as the server's snapshot gave it: any server metric this module cannot rebuild from cells. On
#     18 Dec 2026 that is three: the Cushing and crack z-scores and the positioning percentile each need a window
#     of history, and a sheet has one window at most. A typed number is not a check: its Check cell compares it
#     with itself, and the label says so. It is there so the verdict rows have something to read, and so a reader
#     can type another value and see what the scorecard would say.
# A server line is fetched only when the fetched figure equals the server's metric; otherwise it is typed.

#
# Every verdict, group and balance row shows NOTHING unless each cell it reads holds a number: IF(COUNT(cells)=n,
# ..., ""). COUNT, not ISNUMBER of a sum: an emptied cell adds as 0 and a sum would pass it, and Excel orders any
# text above every number, so a threshold a reader had emptied or typed words into gave a verdict all the same
# (the reviewer, 18 Dec 2026: Cushing "tight" against a threshold of "minus two"). The thresholds are in the
# count, because they are the cells a reader is invited to change.

SCORECARD_TITLE = "Crude tightness scorecard"
_VERDICTS = "1 tight, 0 neutral, -1 loose"
_TYPED = "the server's figure, typed in, not fetched (Check cannot test it)"
_SERVER_TITLE = {"brent_curve": "Brent curve", "us_stocks": "Crude stocks for the season", "cushing_stocks": "Cushing stocks",
                 "refinery_utilisation": "Refinery utilisation", "crack": "3-2-1 crack", "fund_positioning": "Fund positioning"}
# what kind of number a server line's figure is: a typed-in row must say, or 0.07 beside a threshold of 3 reads
# as seven cents a barrel (the reviewer)
_SERVER_FIGURE = {"brent_curve": "dollars a barrel", "us_stocks": "seasonal percentile", "cushing_stocks": "a z-score",
                  "refinery_utilisation": "percent of capacity", "crack": "a z-score",
                  "fund_positioning": "a percentile"}
_BALANCE = {"points to a tight market": 1, "points to a loose market": -1, "mixed": 0}
_OWN_GROUP = {"wti_curve": "structure", "wti_spot_premium": "structure", "brent_spot_premium": "structure",
              "us_stocks_4w": "stocks"}
_GROUP_ORDER = ("structure", "stocks", "refining", "sentiment")
_GROUP_TITLE = {"structure": "Time structure", "stocks": "US crude stocks", "refining": "Refining demand",
                "sentiment": "Fund positioning (sentiment, not counted)"}
_LINE_ORDER = ("wti_curve", "brent_curve", "wti_spot_premium", "brent_spot_premium", "us_stocks", "us_stocks_4w",
               "cushing_stocks", "refinery_utilisation", "crack", "fund_positioning")


def _typed_number(x: float) -> str:
    """A number typed into a formula: =92, =-10, =0.487797."""
    short = f"{x:g}"
    return "=" + (short if float(short) == float(x) else repr(float(x)))


def _guarded(cells: list[int], inner: str) -> str:
    """The formula shows nothing unless every cell it reads holds a number (not text, not an error, not empty)."""
    cells = list(dict.fromkeys(cells))
    return f'=IF(COUNT({",".join(f"B{c}" for c in cells)})={len(cells)},{inner},"")'


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(TOLERANCE_ABS, TOLERANCE_REL * abs(b))


class _Pasted:
    """Rows as they are added, each knowing its number in the pasted form: the value of row n is cell B{n}."""

    def __init__(self) -> None:
        self.rows: list[Row] = []

    def add(self, label: str, formula: str, value: float) -> int:
        self.rows.append(Row(label=label, formula=formula, value=float(value)))
        return len(self.rows)

    def fetch(self, label: str, series_id: str, day: dt.date, value: float) -> int:
        return self.add(label, _get(series_id, day), value)

    def typed(self, label: str, value: float) -> int:
        return self.add(label, _typed_number(value), value)


def _scorecard(r: Reading, source: DataSource) -> Sheet | None:
    """The scorecard as one sheet, or None when a line of the reading cannot be written (a line this function
    does not know, a date without a value, a signal whose rule is not a plain comparison): no sheet is better
    than one that says less than the answer did."""
    from es_agent import engine

    if r.key != "evidence:crude_tightness":
        return None
    v, p, schema = r.values, _Pasted(), engine._schema(source)
    verdict: dict[str, int] = {}                       # line -> the row that holds its verdict
    server = {name: (key, tight, loose, what) for name, _, key, tight, loose, what in readings.SERVER_LINES}
    group_of = {**_OWN_GROUP, **{name: group for name, group, *_ in readings.SERVER_LINES}}
    present = {k[:-len("_verdict")] for k in v if k.endswith("_verdict") and not k.endswith("_group_verdict")}
    if not present or not present <= set(_LINE_ORDER):
        return None

    def on(series_id: str, day: dt.date) -> float | None:
        got = dict(source.history(series_id, start=day)).get(day)
        return None if got is None else float(got)

    def named(series_id: str) -> str:
        hit = source.meta(series_id)
        return hit.name if hit is not None and hit.name else series_id

    def count(cells: list[int], side: int) -> str:
        """How many of these verdict cells read `side`, as a NUMBER: ((B7=1)+(B13=1)), and ((B7=1)+0) for one
        cell. The +0 matters: (B7=1) alone is TRUE or FALSE, and Excel orders both above every number, so
        (B7=1)>0 is true whatever B7 holds. A sum is a number."""
        terms = "+".join(f"(B{c}={side})" for c in cells)
        return f"({terms})" if len(cells) > 1 else f"({terms}+0)"

    def own_verdict(name: str, title: str, x: int, unit: str) -> None:
        lo, hi, tight_when = readings.OWN_BANDS[name]
        above, below = ("tight", "loose") if tight_when == "high" else ("loose", "tight")
        h = p.typed(f"{title}, threshold: reads {above} above ({unit})", hi)
        low = p.typed(f"{title}, threshold: reads {below} below ({unit})", lo)
        inner = (f"IF(B{x}>B{h},1,IF(B{x}<B{low},-1,0))" if tight_when == "high"
                 else f"IF(B{x}<B{low},1,IF(B{x}>B{h},-1,0))")
        verdict[name] = p.add(f"{title}: verdict ({_VERDICTS})", _guarded([x, h, low], inner), v[f"{name}_verdict"])

    def wti_curve() -> bool:
        c = readings.curve(source, "wti")
        n = next((int(k.rsplit("M", 1)[1]) for k in v if re.fullmatch(r"wti_M1_minus_M\d+", k)), None)
        if c is None or n is None or f"M{n}" not in c.values or len(c.series_ids) < n:
            return False
        a = p.fetch(f"WTI futures, month 1, {c.period} (dollars a barrel)", c.series_ids[0], c.period, c.values["M1"])
        b = p.fetch(f"WTI futures, month {n}, the same day", c.series_ids[n - 1], c.period, c.values[f"M{n}"])
        p.add(f"WTI curve: month 1 minus month {n}", f"=B{a}-B{b}", v[f"wti_M1_minus_M{n}"])
        x = p.add("WTI curve: that difference, percent of month 1", f"=ROUND((B{a}-B{b})/B{a}*100,2)", v["wti_slope_pct"])
        own_verdict("wti_curve", "WTI curve", x, "percent of month 1")
        return True

    premium: dict = {}

    def spot_premium(name: str) -> bool:
        """WTI or Brent spot against the future of its own delivery month, on the last day all four have a value."""
        if not premium:
            parts = readings.futures_spread_parts(source)
            rows = readings.aligned(source, [readings.BRENT_SPOT, readings.CRUDE, f"ICE.BRENT.{parts[0]}.D",
                                             f"NYMEX.WTI.{parts[0]}.D"], 60) if parts else []
            if not rows:
                return False
            d, (bs, ws, bf, wf) = rows[-1]
            premium.update(day=d, month=parts[0],
                           wti_spot=("WTI spot", readings.CRUDE, f"NYMEX.WTI.{parts[0]}.D", ws, wf),
                           brent_spot=("Brent spot", readings.BRENT_SPOT, f"ICE.BRENT.{parts[0]}.D", bs, bf))
        label, spot_id, future_id, spot, future = premium[name]
        a = p.fetch(f"{label}, {premium['day']} (dollars a barrel)", spot_id, premium["day"], spot)
        b = p.fetch(f"Its own future, delivery {premium['month']}, the same day", future_id, premium["day"], future)
        # rounded as the reading rounds it: 64.01 - 63.01 is 1.000000000000007 in a computer, and unrounded the
        # sheet read "tight" beside the reading's "neutral" at exactly one dollar (the reviewer)
        x = p.add(f"{label} minus its own future", f"=ROUND(B{a}-B{b},6)", v[f"{name}_minus_its_future"])
        own_verdict(f"{name}_premium", f"{label} premium", x, "dollars a barrel")
        return True

    def stocks_4w() -> bool:
        """The change over four weekly reports against the average change over the same four weeks of the five
        years before (readings._gap_4w), every stock level fetched on its own date."""
        sid = readings.US_STOCKS
        stocks = source.history(sid, start=readings._since(366 * (readings.BASE_RATE_YEARS + 7)))
        idx, last = readings._week_index(stocks), len(stocks) - 1
        if last < 4:
            return False
        (d0, v0), (d4, v4) = stocks[last], stocks[last - 4]
        year, week = d0.isocalendar()[0], d0.isocalendar()[1]
        prior = [idx.get((year - k, week)) for k in range(1, 6)]
        if any(q is None or q < 4 for q in prior):
            return False
        a = p.fetch(f"US commercial crude stocks, {d0} (thousand barrels)", sid, d0, v0)
        b = p.fetch(f"Four weekly reports before, {d4}", sid, d4, v4)
        change = p.add("Stocks over four weeks: the change", f"=B{a}-B{b}", v["us_stocks_4w_change"])
        pairs = []
        for q in prior:
            end = p.fetch(f"The same week of an earlier year, {stocks[q][0]}", sid, stocks[q][0], stocks[q][1])
            start = p.fetch(f"Four reports before that, {stocks[q - 4][0]}", sid, stocks[q - 4][0], stocks[q - 4][1])
            pairs.append((end, start))
        usual = p.add("The usual change: the average over those five years of the same four weeks",
                      "=(" + "+".join(f"(B{e}-B{s})" for e, s in pairs) + f")/{len(pairs)}", v["us_stocks_4w_usual_change"])
        x = p.add("The gap: this year's change minus the usual one, percent of stocks",
                  f"=ROUND((B{change}-B{usual})/B{a}*100,2)", v["us_stocks_4w_gap_pct"])
        own_verdict("us_stocks_4w", "Stocks over four weeks", x, "percent of stocks")
        return True

    def server_line(name: str) -> bool:
        """A line the server's signals score: its metric (fetched when the fetched figure equals the server's,
        otherwise typed in), the threshold of each signal, and the verdict by the signals' own comparisons."""
        listed, tight, loose, listed_what = server[name]
        # the measure the server's rule reads (readings.line_measure): the figure and its thresholds are of one measure
        measure = readings.line_measure(schema, name, listed, tight, loose, listed_what)
        if measure is None:
            return False
        key, what = measure
        figure = _SERVER_FIGURE[name] if key == listed else readings.OTHER_MEASURES[(name, key)][1]
        title, metric = _SERVER_TITLE[name], v.get(f"metric.{key}")
        specs = [(sig, schema.get(sig) or {}) for sig in (tight, loose) if sig]
        if metric is None or any(spec.get("op") not in readings._OP_WORD or engine._num(spec.get("threshold")) is None
                                 for _, spec in specs):
            return False
        hint = (schema.get(tight) or {}).get("source_hint") or {}
        ids, x = list(hint.get("series_ids") or []), None
        day = engine._last_date(source, ids) if ids else None
        if hint.get("transform") == "spread" and len(ids) == 2:
            first, second = on(ids[0], day), on(ids[1], day)
            if first is not None and second is not None and _close(first - second, metric):
                a = p.fetch(f"{named(ids[0])}, {day}", ids[0], day, first)
                b = p.fetch(f"{named(ids[1])}, the same day", ids[1], day, second)
                x = p.add(f"{what}", f"=ROUND(B{a}-B{b},6)", metric)      # rounded: see the spot premium
        elif hint.get("transform") == "raw" and len(ids) == 1:
            got = on(ids[0], day)
            if got is not None and _close(got, metric):
                x = p.fetch(f"{what}, {day}", ids[0], day, got)
        elif hint.get("transform") == "seasonal_percentile" and len(ids) == 1:
            body = {"series": ids[0], "lookback_years": int((hint.get("extras") or {}).get("lookback_years") or 5)}
            try:
                same = _close(_function_value("Seasonal", fn_call("seasonal", body)[len("ES.Seasonal("):-1], "percentile", source), metric)
            except Exception:  # noqa: BLE001 - the function cannot be asked: the figure is typed in instead
                same = False
            if same:
                x = p.add(f"{what} (ES.Seasonal reads the latest value: this row moves with the next one)",
                          fn_formula("seasonal", body, "percentile"), metric)
        if x is None:
            x = p.typed(f"{title}, {figure}: {_TYPED}", metric)
        cells = [p.typed(f"{title}, threshold: reads {word} when {readings._OP_WORD[spec['op']]} (the server's signal {sig})",
                         float(spec["threshold"])) for (sig, spec), word in zip(specs, ("tight", "loose"))]
        inner = (f"IF(B{x}{specs[0][1]['op']}B{cells[0]},1,"
                 + (f"IF(B{x}{specs[1][1]['op']}B{cells[1]},-1,0))" if loose else "0)"))
        sides = _VERDICTS if loose else "1 tight, 0 neutral; the server has no signal for the loose side"
        verdict[name] = p.add(f"{title}: verdict ({sides})", _guarded([x, *cells], inner), v[f"{name}_verdict"])
        return True

    build = {"wti_curve": wti_curve, "wti_spot_premium": lambda: spot_premium("wti_spot"),
             "brent_spot_premium": lambda: spot_premium("brent_spot"), "us_stocks_4w": stocks_4w,
             **{name: (lambda name=name: server_line(name)) for name in server}}
    group_cell: dict[str, int] = {}
    for g in _GROUP_ORDER:
        mine = [name for name in _LINE_ORDER if name in present and group_of[name] == g]
        if not mine:
            continue
        if f"{g}_group_verdict" not in v or not all(build[name]() for name in mine):
            return None
        # readings.evidence's rule (its `judge`): a server signal that fired in the group decides it, two that
        # disagree leave it neutral; with none fired, the group reads tight or loose when more than half of its
        # lines do. A server line's verdict is 1 or -1 exactly when one of its signals fired.
        cells, fired = [verdict[name] for name in mine], [verdict[name] for name in mine if name in server]
        by_lines = f"IF({count(cells, 1)}*2>{len(cells)},1,IF({count(cells, -1)}*2>{len(cells)},-1,0))"
        if fired:
            ft, fl = count(fired, 1), count(fired, -1)
            inner = f"IF({ft}+{fl}>0,IF({ft}*{fl}>0,0,IF({ft}>0,1,-1)),{by_lines})"
        else:
            inner = by_lines
        group_cell[g] = p.add(f"{_GROUP_TITLE[g]}: the group ({_VERDICTS}). A fired server signal decides it; "
                              "else over half its lines", _guarded(cells, inner), v[f"{g}_group_verdict"])
    physical = [group_cell[g] for g in group_cell if g != "sentiment"]
    need = v.get("groups_needed_for_a_balance")
    # the balance the READING gave, from its own table (its last row), not worked out again here by the rule the
    # formula below applies: Reported must be what the answer said, or Check could never disagree (the reviewer)
    said = _BALANCE.get(r.table[-1][1]) if r.table and len(r.table[-1]) > 1 and r.table[-1][0] == "Overall balance" else None
    if not physical or need is None or said is None or "groups_tight" not in v or "groups_loose" not in v:
        return None
    net = p.add("Net of the groups of physical evidence: those tight minus those loose (positioning is not counted)",
                _guarded(physical, "+".join(f"B{c}" for c in physical)), v["groups_tight"] - v["groups_loose"])
    needed = p.typed("Threshold: a balance takes a net of this many groups, tight over loose or loose over tight", need)
    p.add("The balance: 1 points to a tight market, -1 to a loose market, 0 is mixed",
          _guarded([net, needed], f"IF(B{net}>=B{needed},1,IF(B{net}<=-B{needed},-1,0))"), said)
    return Sheet(title=SCORECARD_TITLE, rows=p.rows)


# ---- the record (record:<signal>): the add-in's ES.Record, one field a row.
#
# Until 21 Dec 2026 this sheet fetched every episode's start and end price with ES.Value and took the median in the
# sheet: 80 rows for the distillate record, one month only, and nothing for a crack or freight record. The server
# now computes the record with the file that writes the reading (record_core.py, the Flight action `record`), so a
# row is one field of ES.Record for the date the record was taken as of, and every stretch is there.


def _record(r: Reading, source: DataSource) -> Sheet | None:
    from . import record as rec
    signal = r.key.split(":", 1)[1]
    day = rec.cut_date(source, signal)
    if day is None:
        return None
    body = {"signal": signal, "as_of": str(day)}
    fn = lambda field: fn_formula("record", body, field)   # noqa: E731
    v = r.values
    rows = [Row(label="Episodes: the earlier times the condition held (episode_count)", formula=fn("episode_count"),
                value=v["episode_count"]),
            Row(label="Does the condition hold on the latest figure: 1 yes, 0 no (holds_now)", formula=fn("holds_now"),
                value=v["holds_now"])]
    for _, key, words in rec.HORIZONS:
        pre = f"after_{key}."
        pct = pre + "median_change_pct" in v
        med = pre + ("median_change_pct" if pct else "median_change")
        usual = pre + ("usual_median_change_pct" if pct else "usual_median_change")
        share = next((k for k in (pre + "higher_share_pct", pre + "lower_share_pct") if k in v), None)
        if med not in v or usual not in v or share is None:
            continue
        unit, way, n = ("percent" if pct else "dollars a barrel"), ("higher" if "higher" in share else "lower"), len(rows)
        rows += [Row(label=f"After {words}: the median change, {unit} ({med})", formula=fn(med), value=v[med]),
                 Row(label=f"After {words}: the usual change over the same stretch ({usual})", formula=fn(usual), value=v[usual]),
                 Row(label=f"After {words}: the median against the usual", formula=f"=ROUND(B{n + 1}-B{n + 2},2)",
                     value=round(v[med] - v[usual], 2)),
                 Row(label=f"After {words}: share of the episodes that ended {way}, percent ({share})", formula=fn(share),
                     value=v[share]),
                 Row(label=f"After {words}: episodes scored ({pre}episode_count)", formula=fn(pre + "episode_count"),
                     value=v[pre + "episode_count"])]
    return Sheet(title=f"ES.Record: {r.title}", rows=rows)


def for_reading(r: Reading, source: DataSource) -> list[Sheet]:
    """The sheets for one reading: one that calls the add-in's own function where there is one, and one that
    rebuilds the figures from the series' values where that can be done in plain Excel."""
    kind = r.key.split(":", 1)[0]
    if r.hypothetical:
        return []
    if kind == "evidence":
        card = _scorecard(r, source)
        return [card] if card is not None else []
    if kind == "record":
        sheet = _record(r, source)
        return [sheet] if sheet is not None else []
    if kind == "balance":
        return [_balance(r)]
    if kind == "survey":
        return _survey(r)
    if kind == "eia_outlook":
        return [_eia_outlook(r)]
    if kind == "air_travel":
        sheet = _air_travel(r, source)
        return [sheet] if sheet is not None else []
    if kind == "crude_with_reserve":
        return [_crude_with_reserve(r)]
    if kind == "hormuz_traffic":
        sheet = _hormuz_traffic(r, source)
        return [sheet] if sheet is not None else []
    if kind == "storage_rank":
        sheet = _storage_rank(r, source)
        return [sheet] if sheet is not None else []
    if kind == "part_of_total":
        return [_part_of_total(r)]
    if kind == "forming":
        sheet = _forming(r)
        return [sheet] if sheet is not None else []
    built = [_function_sheet(r)]
    if kind == "percentile":
        built.append(_percentile(r, source))
    elif kind == "history":
        built.append(_history(r, source))
    elif kind == "positioning":
        built.append(_positioning(r, source))
    elif kind == "curve":
        built.append(_curve(r))
    elif kind == "crack":
        built.append(_crack(r))
    return [s for s in built if s is not None]


# ---- checking a sheet against the data, without Excel

_GET = re.compile(r'^=ES\.Value\("([^"]+)","(\d{4}-\d{2}-\d{2})"\)$')
_RANGE = re.compile(r"\b(AVERAGE|MIN|MAX|MEDIAN|COUNT)\(B(\d+):B(\d+)\)")
# COUNTIF over a run of rows, against zero only: how many of the changes are rises (or falls). The record's sheet.
_RANGE_COUNTIF = re.compile(r'\bCOUNTIF\(B(\d+):B(\d+),"(>|<)0"\)')
_REF = re.compile(r"\bB(\d+)\b")
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


_COMPARE = {ast.Gt: operator.gt, ast.Lt: operator.lt, ast.GtE: operator.ge, ast.LtE: operator.le, ast.Eq: operator.eq}
# Excel writes "equals" inside a formula as one =; the arithmetic below is read as Python, where it is ==.
# (>= and <= are the same in both and are left alone.)
_EQUALS = re.compile(r"(?<![<>=])=(?!=)")


def _arithmetic(node) -> float | bool:
    """Numbers, + - * / and brackets; ABS(x), for a percent of the size of its base; and, for the scorecard's
    verdict rows, a comparison (> < >= <= =) and IF(test, then, else). Nothing else is a formula this module
    writes.

    A comparison gives True or False, kept apart from numbers here as Excel keeps TRUE and FALSE apart. In
    arithmetic they count as 1 and 0 in both: (B7=1)+0, (B7=1)*2. Compared, they do not behave as numbers in
    Excel, which orders TRUE and FALSE above every number: (B7=1)>0 is true there whatever B7 holds, and TRUE=1
    is false. So a comparison of a true/false value is refused, wherever the value came from (a bracket, a
    branch of an IF), and so is an IF whose branch is one: such a formula cannot pass this check and then
    mislead in Excel. `evaluate` also refuses a row whose result is true or false, so none reaches another row.
    Both branches of an IF are computed, the one not taken too: a fault there is still a fault."""
    if isinstance(node, ast.Expression):
        return _arithmetic(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](float(_arithmetic(node.left)), float(_arithmetic(node.right)))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](float(_arithmetic(node.operand)))
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _COMPARE:
        left, right = _arithmetic(node.left), _arithmetic(node.comparators[0])
        if isinstance(left, bool) or isinstance(right, bool):
            raise ValueError("a true/false value compared with a number: Excel does not order them as numbers")
        return bool(_COMPARE[type(node.ops[0])](left, right))
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "ABS"
            and len(node.args) == 1 and not node.keywords):
        inner = _arithmetic(node.args[0])
        if isinstance(inner, bool):
            raise ValueError("ABS of a true/false value: the rows here hold numbers")
        return abs(inner)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "IF"
            and len(node.args) == 3 and not node.keywords):
        test, then, other = (_arithmetic(arg) for arg in node.args)
        if isinstance(then, bool) or isinstance(other, bool):
            raise ValueError("an IF that gives a true/false value: the rows here hold numbers")
        return then if test else other
    raise ValueError("not arithmetic")


_W_STAT = re.compile(r"\b(COUNT|MIN|MAX|AVERAGE|STDEV\.P)\(W\)")
_W_RANK = re.compile(r'COUNTIF\(W,"(<=|<)"&B(\d+)\)')
_ROUND = re.compile(r"ROUND\((.*),(\d+)\)")
_GUARD = re.compile(r'IF\(ISNUMBER\(B(\d+)\),(.*),""\)')
_SPAN = re.compile(r"\bB(\d+):B(\d+)\b")


def _cells_read(text: str) -> set[int]:
    """The rows a formula reads: each cell it names and every cell of each run B{a}:B{b}."""
    out = {int(n) for n in _REF.findall(text)}
    for a, b in _SPAN.findall(text):
        out.update(range(int(a), int(b) + 1))
    return out
# The scorecard's guard: IF(COUNT(B4,B5,B6)=3, x, ""), nothing shown unless each of the cells holds a number.
# The check requires that the count is of exactly the cells listed and that x reads no cell outside them: a
# guard that left a cell out would let a text or an empty cell through to a comparison.
_COUNT_GUARD = re.compile(r'IF\(COUNT\((B\d+(?:,B\d+)*)\)=(\d+),(.*),""\)')


def excel_round(x: float, places: int) -> float:
    """ROUND as Excel does it: a half goes away from zero. Python's round() sends 12.25 to 12.2; Excel shows
    12.3. A reading that reports the former beside a sheet that would show the latter must be seen here."""
    return float(decimal.Decimal(repr(x)).quantize(decimal.Decimal(1).scaleb(-places), rounding=decimal.ROUND_HALF_UP))


def _statistic(name: str, sample: list[float]) -> float:
    mean = sum(sample) / len(sample)
    return {"COUNT": float(len(sample)), "MIN": min(sample), "MAX": max(sample), "AVERAGE": mean,
            "STDEV.P": (sum((x - mean) ** 2 for x in sample) / len(sample)) ** 0.5}[name]


def window_values(sheet: Sheet, source: DataSource) -> list[float]:
    """The observations W stands for: the window's series from its start to the sheet's date."""
    end = dt.date.fromisoformat(tab_date(sheet))
    hist = source.history(sheet.window.series_id, start=sheet.window.start)
    if sheet.window.step_days:
        return [float(v) for _, v in readings.weekly(hist, sheet.window.start, end, sheet.window.step_days)]
    return [float(v) for d, v in hist if d <= end]


def evaluate(sheet: Sheet, source: DataSource) -> list[float]:
    """What each formula gives, in order, as if the rows were pasted at A1 (so row i is cell B{i})."""
    out: list[float] = []
    asked: dict = {}             # the server's answers in this check, by request: one request for a sheet's rows
    reads: list[set[int]] = []   # for each row, every row its result rests on (through the rows it reads)
    sample = window_values(sheet, source) if sheet.window is not None else None
    if sample is not None and not sample:
        raise ValueError(f"the window of {sheet.window.series_id} from {sheet.window.start} holds no value")
    for row in sheet.rows:
        fn = _FN.match(row.formula)
        if fn:
            out.append(_function_value(fn[1], fn[2], fn[3], source, asked))
            reads.append(set())
            continue
        fetch = _GET.match(row.formula)
        if fetch:
            series_id, day = fetch.groups()
            d = dt.date.fromisoformat(day)
            got = dict(source.history(series_id, start=d)).get(d)
            if got is None:
                raise ValueError(f"{series_id} has no value on {day}")
            out.append(float(got))
            reads.append(set())
            continue

        def over(m):
            cells = out[int(m[2]) - 1:int(m[3])]
            if not cells or int(m[3]) > len(out):
                raise ValueError(f"{m[0]} reads rows that are not above it")
            ordered = sorted(cells)
            middle = (ordered[(len(cells) - 1) // 2] + ordered[len(cells) // 2]) / 2   # as Excel's MEDIAN: the mean of the two middle ones
            return repr({"AVERAGE": sum(cells) / len(cells), "MIN": min(cells), "MAX": max(cells), "MEDIAN": middle,
                         "COUNT": float(len(cells))}[m[1]])

        def count_if(m):
            cells = out[int(m[1]) - 1:int(m[2])]
            if not cells or int(m[2]) > len(out):
                raise ValueError(f"{m[0]} reads rows that are not above it")
            return repr(float(sum(x > 0 if m[3] == ">" else x < 0 for x in cells)))

        if not row.formula.startswith("=") or row.formula.startswith("=="):
            raise ValueError("a formula begins with exactly one =")   # "==0.86" is an error in Excel (19 Dec 2026)
        text, places = row.formula[1:], None
        direct = {n for n in _cells_read(text) if n <= len(out)}
        reads.append(direct.union(*(reads[n - 1] for n in direct)))
        guarded = _GUARD.fullmatch(text)        # IF(ISNUMBER(B1), x, ""): here B1 is a number, so it is x
        if guarded:
            # The guard must stand for every cell x reads: the guarded cell itself, or a cell it rests on. In Excel
            # COUNT and COUNTIF pass over an error or a text; guarded by a cell that does not depend on the run
            # they read, they would answer for fewer rows and show a number (an independent review, 19 Dec 2026:
            # a guard on B1, or none, left the record's share and count green here).
            cell, text = int(guarded[1]), guarded[2]
            if cell > len(out):
                raise ValueError("a guard on a row that is not above it")
            loose = sorted(_cells_read(text) - {cell} - reads[cell - 1])
            if loose:
                raise ValueError(f"a guard on B{cell} that does not rest on B{loose[0]}, which its formula reads")
        elif _RANGE_COUNTIF.search(text) or re.search(r"\bCOUNT\(B\d+:B\d+\)", text):
            raise ValueError("COUNT or COUNTIF over a run of rows with no guard: in Excel they pass over an error or a "
                             "text and would answer for fewer rows")
        counted = _COUNT_GUARD.fullmatch(text)  # IF(COUNT(B4,B5,B6)=3, x, ""): here they are numbers, so it is x
        if counted:
            cells, text = counted[1].split(","), counted[3]
            if len(set(cells)) != len(cells) or int(counted[2]) != len(cells):
                raise ValueError("a guard that does not count exactly its own cells")
            unguarded = sorted({f"B{n}" for n in _REF.findall(text)} - set(cells))
            if unguarded:
                raise ValueError(f"a guard that leaves out {', '.join(unguarded)}, which its formula reads")
        rounded = _ROUND.fullmatch(text)
        if rounded:
            text, places = rounded[1], int(rounded[2])
        if sample is not None:
            text = _W_RANK.sub(lambda m: repr(float(sum((x <= out[int(m[2]) - 1]) if m[1] == "<=" else (x < out[int(m[2]) - 1])
                                                       for x in sample))), text)
            text = _W_STAT.sub(lambda m: f"({_statistic(m[1], sample)!r})", text)
        text = _RANGE_COUNTIF.sub(count_if, text)
        text = _RANGE.sub(over, text)
        text = _REF.sub(lambda m: f"({out[int(m[1]) - 1]!r})", text)
        if "==" in text:
            raise ValueError("== is not a comparison Excel knows")
        value = _arithmetic(ast.parse(_EQUALS.sub("==", text), mode="eval"))
        if isinstance(value, bool):
            raise ValueError("the formula gives TRUE or FALSE, not a number")
        out.append(value if places is None else excel_round(value, places))
    return out


def problems(sheet: Sheet, source: DataSource) -> list[str]:
    """Rows whose formula does not give the value The Librarian reported."""
    try:
        got = evaluate(sheet, source)
    except Exception as e:
        return [f"{sheet.title}: {type(e).__name__}: {e}"]
    return [f"{sheet.title}: {row.label}: the formula gives {g:.6g}, the answer says {row.value:.6g}"
            for row, g in zip(sheet.rows, got)
            if abs(g - row.value) > max(TOLERANCE_ABS, TOLERANCE_REL * abs(row.value))]


def sheets(answer: DeskAnswer, source: DataSource) -> tuple[list[Sheet], list[str]]:
    """The sheets for an answer that reproduce its numbers, and what was wrong with any that did not."""
    built = [for_fact(f) for f in answer.facts] + [for_spread(s) for s in answer.spreads]
    built += [s for r in answer.readings for s in for_reading(r, source)]
    good, wrong = [], []
    for sheet in built:
        found = problems(sheet, source)
        if found:
            wrong.extend(found)
        else:
            sheet.weekly = weekly_history(sheet, source)
            good.append(sheet)
    return good, wrong


def tsv(sheet: Sheet) -> str:
    """The sheet as text to paste at A1: label, formula, reported value."""
    return "\n".join(f"{r.label}\t{r.formula}\t{r.value!r}" for r in sheet.rows)


# ---- the same sheets as a workbook: formulas and numbers stored the way the file format stores them,
#      so the reader's locale cannot change them

def _tab_names(titles: list[str]) -> list[str]:
    """Excel allows 31 characters in a tab name, none of []:*?/\\, and no two alike."""
    names: list[str] = []
    for i, title in enumerate(titles, 1):
        name = re.sub(r"[\[\]:*?/\\]", " ", title).strip().strip("'")[:31].rstrip() or f"Sheet {i}"
        base, k = name, i
        while name.lower() in (n.lower() for n in names):
            # A number makes it distinct, and the cut leaves room for it whatever its length: a name of 27
            # characters plus " (10)" is 32, and Excel then refuses to open the file (found by the reviewer
            # with ten tabs; the first control had four). The number starts at the tab's position and moves on
            # if a title already ends that way ("A (3)", "A", "A").
            suffix = f" ({k})"
            name = base[:31 - len(suffix)].rstrip() + suffix
            k += 1
        names.append(name)
    return names


# The workbook is a second rendering of the same sheets, laid out for a person to use (David, 19 Nov 2026: "put
# the date in a cell and refer to it and put the series ids in a neighbouring cell"):
#
#     row 1   A "Date" label                     C the tab's date        <- the one cell to change
#     row 3   A What | B Series | C Date | D Value | E Reported | F Check        the header, frozen
#     row 4.. one row for each row of the sheet
#
# A row that fetches holds its series ID in B and its date in C, and D is =ES.Value(B,C). The date the most rows of
# the tab share (all three legs of a crack, every month of a curve, the latest value of a comparison) is written
# ONCE, in C1, and each of those rows has =$C$1 in its Date cell: change C1 and THOSE rows move, with everything
# calculated from them. A row with another date (the value thirty days earlier, the same week of a prior year)
# keeps a date of its own and does not move; the label in A1 says how many rows follow. Values show with thousands separators and two decimals; the cells keep every digit.
# The sheet's own formulas (Row.formula, the form the page shows and `evaluate` checks) are written as if pasted
# at A1 with the formula in column B, so they are moved FIRST_ROW - 1 rows down and into column D here, and
# `read_back` moves them back to prove nothing was lost.

HEADER = ("What", "Series", "Date", "Value", "Reported", "Check")


def date_label(follow: int, fetching: int) -> str:
    """The words beside C1. They COUNT: the reviewer read the first wording ("the whole sheet moves") against
    77 sheets and the whole tab followed on 7; on a seasonal tab one row of six did, and the average beside it
    then compared a week with other weeks of the year with nothing on the tab to say so."""
    if fetching == 1:
        return "Date: change this cell and the one fetched row follows"
    if follow == fetching:
        return f"Date: change this cell and all {fetching} fetched rows follow"
    others = "one keeps its own date" if fetching - follow == 1 else f"{fetching - follow} keep their own dates"
    return (f"Date: change this cell and {follow} of {fetching} fetched rows follow{'s' if follow == 1 else ''}; "
            f"the other {others}")


HEADER_ROW, FIRST_ROW = 3, 4
# Right of the rows, the HISTORY of the tab's series over the year that ends on the date in C1:
#
#     H1        a label
#     H4..P     a line chart for each of the first three series, one under the other (never two series on one
#               chart: a crack tab has dollars a barrel beside dollars a gallon, and they would share an axis)
#     R3, S3..  "Date" and one cell per series, each a reference to the Series cell of the first row naming it
#     R4        ONE formula, =ES.Table(S3:.., C1-365, C1, "#N/A", "D"), which fills the cells below and beside it
#
# Change C1, or a Series cell, and table and charts follow. Three things learnt in Excel 16 with add-in 3.2.1
# (19 Nov 2026): a formula that fills other cells must be stored the way Excel stores its own dynamic arrays (a
# marker on the cell and a part named metadata.xml), or Excel reads it as =@ES.Table(...) and shows one cell;
# the fill must be "#N/A", because the default leaves "" before a series' first value and a chart draws text as
# zero; and the table has a row for every day (366 rows, 4 to 369), which is also the fixed range the charts read:
# a weekly or monthly series has its values on their own days and #N/A between, and the line spans the gaps.
HISTORY_DAYS = 365
HISTORY_COLUMN = 18                                  # R
HISTORY_LAST_ROW = FIRST_ROW + HISTORY_DAYS          # C1-365 to C1 is 366 days
CHARTS_MOST = 3
CHART_COLUMNS, CHART_ROWS = (7, 16), 16              # H to P (counted from 0), sixteen rows each, a row between
HISTORY_LABEL = ("History: the year to the date in C1. A chart for each of the first three series; "
                 "the table behind them starts in column R")
# A sheet with a window (percentile, positioning) uses row 2: C2 is the window's start, and the table runs from
# C2 to C1 instead of over a year, so that the statistics in the rows are taken over the table itself.
WINDOW_LABEL = "Window from (the statistics below use every value from this date to the date in C1)"
HISTORY_LABEL_WINDOW = ("History: from the date in C2 to the date in C1, the window the statistics use. A chart for "
                        "each of the first three series; the table starts in column R")
WINDOW_NOTE = ("To the right: this sheet's series from the date in C2 to the date in C1, as charts (the first three "
               "series) and as a table from column R, filled by the one formula in R4. The statistics in the rows are "
               "taken over that table: AGGREGATE(5,6,..), (4,6,..), (1,6,..) and (8,6,..) are MIN, MAX, AVERAGE and "
               "STDEV.P that skip the days with no value, which show #N/A in grey. Move C2 or C1 and the window, the "
               "statistics and the charts follow; do not type inside the table. C2 must hold a date: emptied, the "
               "window becomes the whole history of the series and the charts show only its first eleven years. Without "
               "the add-in the statistics read #REF! or 0, not #NAME?. This part needs Excel 365 or Excel 2021.")
# A sheet whose window is one value a week (positioning): the table shows on every day the last value reported,
# and the rank takes the row of C1 and every seventh row above it.
WINDOW_NOTE_WEEKLY = ("To the right: this sheet's series from the date in C2 to the date in C1, as charts (the first three "
                      "series) and as a table from column R, filled by the one formula in R4. A report is not published "
                      "every day: each row shows the last value reported by that day. The percentile and the count of "
                      "weeks take one row a week from that table, the row of the date in C1 and every seventh row above "
                      "it, so a week with two reports counts once: MOD(C1 - date, 7) = 0 picks those rows. Move C2 or C1 "
                      "and the window, the statistics and the charts follow; do not type inside the table. C2 must hold "
                      "a date. Without the add-in the statistics read #REF! or 0, not #NAME?. This part needs Excel 365 "
                      "or Excel 2021.")
_AGGREGATE = {"MIN": 5, "MAX": 4, "AVERAGE": 1, "STDEV.P": 8}
HISTORY_NOTE = ("To the right: the history of this sheet's series over the year to the date in C1, as charts (the "
                "first three series) and as a table from column R, filled by the one formula in R4. Both follow "
                "C1 and the Series cells. The table has a row for every day; a day with no value shows #N/A in grey. Do not type inside it. "
                "This part needs Excel 365 or Excel 2021.")
# A tab whose series are all reported once a week on one weekday (EIA's weekly reports are dated on Fridays) has
# a row a WEEK: 53 rows, each with a value, where the daily table had 366 rows and 313 of them #N/A (the owner,
# looking at a gasoline stocks tab in Excel, 26 Dec 2026: "could this be ... "W" for weekly?"; tried in that Excel:
# 53 Fridays, each with a value, and the chart drew the same year). ES.Table's weekly grid keeps ONE weekday, that
# of the first report in the window, and a report dated on another weekday is not on it (the reason for the daily
# table, 20 Nov 2026). So a tab is weekly only when `weekly_history` has read every report of its year and found
# them all on the weekday of the tab's date; the note says what a reader who moves C1 has to know.
HISTORY_NOTE_WEEKLY = ("To the right: the history of this sheet's series over the year to the date in C1, as charts (the "
                       "first three series) and as a table from column R, filled by the one formula in R4. Both follow "
                       "C1 and the Series cells. The table has a row for every week, on the weekday of the first report in it; "
                       "a report dated on another weekday is not shown. To see every day, write \"D\" for \"W\" at the end of the "
                       "formula in R4. Do not type inside the table. This part needs Excel 365 or Excel 2021.")
_EPOCH = dt.date(1899, 12, 30)   # day 0 of Excel's calendar
# Where a cell's formula calls the add-in (ES.Value, an add-in function's row, the history's ES.Table) its text is
# BLUE: the owner made one such cell blue in Excel and asked for all of them, "to show where ES formulae exist"
# (26 Dec 2026; the blue is his, RGB 0,112,192). The cells that calculate in plain Excel stay black.
_STYLE_NUMBER, _STYLE_DATE, _STYLE_HEAD, _STYLE_NUMBER_ES, _STYLE_DATE_ES, _STYLE_INPUT = 1, 2, 3, 4, 5, 6
ES_BLUE = "FF0070C0"
# The date at the top of a tab is the cell a reader changes, and it looks like one: the look of Excel's own
# "Input" cell style (the owner, 26 Dec 2026: "cell C1 is an input cell for dates. can we have a dropdown of
# potential dates there and format it as an input cell"). Its dropdown lists the dates on which the tab's first
# series has a value, newest first, from a year before the date in the cell to a year after it, so that a reader who
# has gone back can come forward again. The list is one formula in a column far to the right (DATES_COLUMN): the
# first series over those two years as ES.Table gives it, the days with a value kept, sorted newest first. It is
# written as Excel itself stored it when it was made by hand in the owner's Excel (the names _xlfn.LET, _xlpm.t,
# _xlfn._xlws.FILTER and SORT, and the list as _xlfn.ANCHORARRAY of the formula's cell). A date outside the list can
# still be typed: the list offers, it does not refuse. It needs Excel 365 or 2021, as the history does.
INPUT_FILL, INPUT_TEXT, INPUT_BORDER = "FFFFCC99", "FF3F3F76", "FF7F7F7F"
# Whole numbers are shown without decimals (the owner, 26 Dec 2026: "for the values, if they are all without
# decimal places, we can format as thousands comma, zero dp"): 227,221 and not 227,221.00. It is a RULE of the tab
# and not a fixed format, so it stays true when a reader changes a date or a series: a row whose Value and
# Reported are both whole shows both as #,##0, any other row keeps two decimals; a column of the history in which
# every number is whole shows as #,##0, and one price with cents puts the whole column back to two decimals. The
# cells keep every digit either way. Written as Excel stored the rules when they were made by hand in the owner's
# Excel. A chart's axis cannot follow a rule: its labels are whole above a thousand and as they are below.
WHOLE_FORMAT = "#,##0"
WHOLE_ROW = "AND(ISNUMBER($D{r}),ISNUMBER($E{r}),$D{r}=INT($D{r}),$E{r}=INT($E{r}))"
WHOLE_COLUMN = "SUMPRODUCT(--ISNUMBER({c}${r}:{c}${last}),--(IFERROR({c}${r}:{c}${last}-INT({c}${r}:{c}${last}),0)<>0))=0"
AXIS_FORMAT = "[>=1000]#,##0;[<=-1000]#,##0;General"
DATES_COLUMN = 52                                    # AZ; the history ends at most at AY (33 series)
DATES_LABEL = "Dates to choose from"
DATES_TITLE = "The tab's date"
DATES_PROMPT = "Pick a date the first series has a value on, or type any date as 2026-12-18."
INPUT_NOTE = ("The shaded cell at the top of a tab, C1, is the one to change. Its list offers the dates on which the tab's "
              "first series has a value, the newest first, from a year before the date in C1 to a year after it (they stand "
              "in column AZ); any other date can be typed. The list needs Excel 365 or Excel 2021.")


def dates_formula(first: str) -> str:
    """The one formula of the list of dates, as the file stores it: the days on which the series in the history's
    first column (`first`, its header cell) has a value, newest first, a year either side of C1."""
    return (f'_xlfn.LET(_xlpm.t,_xll.ES.Table({first}:{first},$C$1-{HISTORY_DAYS},$C$1+{HISTORY_DAYS},"#N/A","D"),'
            "_xlfn._xlws.SORT(_xlfn._xlws.FILTER(INDEX(_xlpm.t,0,1),ISNUMBER(INDEX(_xlpm.t,0,2))),,-1))")
# A note is written as LINES, one row each, with an empty row between notes. Left as one long cell it ran on to
# the right under the charts; as a merged, wrapped cell its tall row ran through the history table and stretched
# a chart (seen in a picture of the tab in Excel). A line of 130 characters ends well inside columns A to F,
# which are 148 characters wide.
NOTE_LINE = 130


def note_lines(note: str) -> list[str]:
    return textwrap.wrap(note, NOTE_LINE, break_long_words=False, break_on_hyphens=False)


def tab_date(sheet: Sheet) -> str | None:
    """The date the tab's top cell holds: the one most of its fetching rows use, the first of them on a tie.
    None for a sheet that fetches nothing."""
    days = [m[2] for m in (_GET.match(r.formula) for r in sheet.rows) if m]
    return max(days, key=lambda d: (days.count(d), -days.index(d))) if days else None


def tab_series(sheet: Sheet) -> list[str]:
    """The series a tab fetches, each once, in the order its rows name them."""
    out: list[str] = []
    for m in (_GET.match(r.formula) for r in sheet.rows):
        if m and m[1] not in out:
            out.append(m[1])
    return out


def _column(n: int) -> str:
    """1 -> A, 27 -> AA."""
    s = ""
    while n:
        n, k = divmod(n - 1, 26)
        s = chr(65 + k) + s
    return s


def history_formula(count: int, windowed: bool = False, carried: bool = False, weekly: bool = False) -> str:
    """The one formula of the history table, as the file stores it, for a tab with `count` series: the year to
    C1, or from C2 to C1 on a tab whose statistics are taken over the table. `carried`: every day shows the last
    value reported (fill "ffill") instead of #N/A between values, for a window of one value a week. `weekly`: a
    row a week, for a tab without a window whose reports all fall on one weekday (`weekly_history`)."""
    first, last = _column(HISTORY_COLUMN + 1), _column(HISTORY_COLUMN + count)
    start = "$C$2" if windowed else f"$C$1-{HISTORY_DAYS}"
    # The frequency is "D", a row for every day, unless the tab is `weekly`. Left to itself ES.Table puts a
    # weekly series on a regular weekly grid counted from its first date, and a report dated on another weekday
    # (a holiday week) falls off it: 155 of 156 weekly positioning reports, seen in Excel. On a daily grid nothing
    # can fall off. A table the statistics are taken over (`windowed`) is never weekly.
    grid = "W" if weekly and not windowed else "D"
    return f'_xll.ES.Table({first}{HEADER_ROW}:{last}{HEADER_ROW},{start},$C$1,"{"ffill" if carried else "#N/A"}","{grid}")'


def weekly_history(sheet: Sheet, source: DataSource) -> bool:
    """Whether a tab's history table can have a row a week without losing a report: the tab has no window, every
    series it fetches is reported weekly, and every report of each in the year to the tab's date falls on that
    date's weekday. Anything it cannot read, or one report on another weekday, keeps the row for every day."""
    try:
        day, series = tab_date(sheet), tab_series(sheet)
        if sheet.window is not None or day is None or not series:
            return False
        top = dt.date.fromisoformat(day)
        start = top - dt.timedelta(days=HISTORY_DAYS)
        for series_id in series:
            hit = source.meta(series_id)
            if hit is None or hit.frequency not in ("W", "4"):       # "4": EIA's four-week averages, one a week
                return False
            days = [d for d, _ in source.history(series_id, start) if start <= d <= top]
            if len(days) < 2 or any(d.weekday() != top.weekday() for d in days):
                return False
        return True
    except Exception:  # noqa: BLE001 - a series that cannot be read keeps the table that loses nothing
        return False


WINDOW_LAST_ROW = FIRST_ROW + 366 * 11       # the longest window a reading uses is ten years; one more to move C2


def history_last_row(sheet: Sheet) -> int:
    """The last row the charts and the grey rule cover. They need fixed ranges and skip empty cells, so on a
    tab with a window, whose table grows when the reader moves C2 back, they reach far enough for eleven years."""
    return HISTORY_LAST_ROW if sheet.window is None else WINDOW_LAST_ROW


def window_range(sheet: Sheet) -> str:
    """Where W is in the file: the window series' column of whatever the formula in R4 fills (R4# in Excel's
    own notation), so the statistics cover the table however long it is. A fixed range was right only while C1
    and C2 stayed where the answer put them."""
    k = tab_series(sheet).index(sheet.window.series_id)
    return f"INDEX(_xlfn.ANCHORARRAY(${_column(HISTORY_COLUMN)}${FIRST_ROW}),0,{k + 2})"


def _moved(formula: str, sheet: Sheet | None = None) -> str:
    """A calculating formula as the workbook holds it: B{n} of the pasted form is D{n + FIRST_ROW - 1} here, and
    W is the window's column of the table. The table has #N/A on days without a value: COUNT and COUNTIF pass
    over those, MIN, MAX, AVERAGE and STDEV.P would return the error, so they become AGGREGATE(n, 6, range).
    In a file AGGREGATE carries the prefix _xlfn. (a function newer than the format): without it Excel 16
    showed #NAME? in every such cell."""
    text = formula.lstrip("=")
    if _FN.match(formula):
        # an add-in function: its arguments are written into the formula, so no cell reference is moved; the file
        # names an add-in function with the prefix _xll., as it does ES.Value and ES.Table. (Its numbers can still
        # change: ES.Seasonal has no end date and follows the latest value.)
        return re.sub(r"\bES\.", "_xll.ES.", text)
    if sheet is not None and sheet.window is not None and sheet.window.step_days:
        # one value a week: the rows whose date is the tab's date less a whole number of weeks, where the column
        # holds a number (before a series' first value the table has an empty text). The table carries the last
        # value forward, so each such row is the value as last reported that day. SUMPRODUCT, because COUNTIF
        # takes one condition on one range and cannot test the date beside the value.
        rng = window_range(sheet)
        days = f"INDEX(_xlfn.ANCHORARRAY(${_column(HISTORY_COLUMN)}${FIRST_ROW}),0,1)"
        pick = f"(MOD($C$1-{days},{sheet.window.step_days})=0)*ISNUMBER({rng})"
        if re.search(r"\b(MIN|MAX|AVERAGE|STDEV\.P)\(W\)", text):
            raise ValueError("a window of one value a week has COUNT and COUNTIF only")
        text = re.sub(r'COUNTIF\(W,"(<=|<)"&(B\d+)\)', lambda m: f"SUMPRODUCT({pick}*({rng}{m[1]}{m[2]}))", text)
        text = text.replace("COUNT(W)", f"SUMPRODUCT({pick})")
    elif sheet is not None and sheet.window is not None:
        rng = window_range(sheet)
        text = re.sub(r"\b(MIN|MAX|AVERAGE|STDEV\.P)\(W\)", lambda m: f"_xlfn.AGGREGATE({_AGGREGATE[m[1]]},6,{rng})", text)
        text = text.replace("COUNT(W)", f"COUNT({rng})").replace("COUNTIF(W,", f"COUNTIF({rng},")
    return _REF.sub(lambda m: f"D{int(m[1]) + FIRST_ROW - 1}", text)


def _same(r: int) -> str:
    """The Check column: "same" when Value equals Reported by the tolerance `problems` uses, otherwise Value
    minus Reported. A plain difference showed -2.3E-07 on a percent the answer reports to six decimals. The
    column keeps the General format: at two decimals a real difference of 0.003 would read 0.00."""
    return (f'IF(ISNUMBER(D{r}),IF(ABS(D{r}-E{r})<=MAX({TOLERANCE_ABS:.5f},{TOLERANCE_REL:.6f}*ABS(E{r})),'
            f'"same",D{r}-E{r}),"")')


# Excel reads "_xHHHH_" inside a cell's text as ONE character, the one with that code (ECMA-376, ST_Xstring):
# "Why is _x0041_ shown" would show "Why is A shown", "_x000D_" a line end and "_x0000_" a NUL. A text is shown
# as it was written when the "_" that opens such a run is itself written as "_x005F_" (the reviewer, 26 Dec 2026,
# from the standard; XlsxWriter does the same for its in-line strings). Every such "_" is written so, also the
# one that closes a run and opens the next ("_x005F_x0041_"), so no reading of the text finds a run in it.
_X_RUN = re.compile(r"_(?=x[0-9a-fA-F]{4}_)")
_X_BACK = re.compile(r"_x005F_(?=x[0-9a-fA-F]{4}_)")


def _text(ref: str, text: str, style: int = 0) -> str:
    s = f' s="{style}"' if style else ""
    return f'<c r="{ref}"{s} t="inlineStr"><is><t xml:space="preserve">{escape(_X_RUN.sub("_x005F_", text))}</t></is></c>'


def _serial(day: str) -> int:
    return (dt.date.fromisoformat(day) - _EPOCH).days


def _worksheet(sheet: Sheet, notes: list[str]) -> str:
    shared = tab_date(sheet)
    days = [m[2] for m in (_GET.match(r.formula) for r in sheet.rows) if m]
    xml = []
    if shared is not None:
        xml.append(f'<row r="1">{_text("A1", date_label(days.count(shared), len(days)), _STYLE_HEAD)}'
                   f'<c r="C1" s="{_STYLE_INPUT}"><v>{_serial(shared)}</v></c>'
                   f'{_text("H1", HISTORY_LABEL_WINDOW if sheet.window else HISTORY_LABEL, _STYLE_HEAD)}</row>')
    if sheet.window is not None:
        xml.append(f'<row r="2">{_text("A2", WINDOW_LABEL, _STYLE_HEAD)}'
                   f'<c r="C2" s="{_STYLE_INPUT}"><v>{_serial(str(sheet.window.start))}</v></c></row>')
        notes = [(WINDOW_NOTE_WEEKLY if sheet.window.step_days else WINDOW_NOTE) if note == HISTORY_NOTE else note for note in notes]
    # the history's header: each series cell REFERS to the Series cell of the first row that names it (the ID is
    # stored beside the reference, as the date is beside =$C$1, for Protected View). The reference is never
    # empty and never a number: =IF(B4="","(empty)",B4&""). A bare =B4 of an emptied cell is the NUMBER 0, and
    # ES.Table skips a number without keeping its place: every column to the right then sat under its
    # neighbour's header and chart title (the reviewer emptied B4 of a crack tab and gasoline's chart drew
    # heating oil). B4&"" alone was not enough: ES.Table keeps the place of an empty text BETWEEN series but
    # trims one at either end, so emptying the first Series cell still shifted the rest (seen in Excel). A name
    # it does not know keeps its column, all #N/A.
    series = tab_series(sheet)
    named = {}
    for i, row in enumerate(sheet.rows):
        m = _GET.match(row.formula)
        if m:
            named.setdefault(m[1], FIRST_ROW + i)
    d = _column(HISTORY_COLUMN)
    head = (_text(f"{d}{HEADER_ROW}", "Date", _STYLE_HEAD)
            + "".join(f'<c r="{_column(HISTORY_COLUMN + 1 + k)}{HEADER_ROW}" s="{_STYLE_HEAD}" t="str">'
                      f'<f>IF(B{named[sid]}="","(empty)",B{named[sid]}&amp;"")</f><v>{escape(sid)}</v></c>'
                      for k, sid in enumerate(series))) if series else ""
    # the list of dates for the dropdown of C1, far to the right of the history (which may reach column AY)
    listed = bool(series) and HISTORY_COLUMN + len(series) < DATES_COLUMN
    z = _column(DATES_COLUMN)
    if listed:
        head += _text(f"{z}{HEADER_ROW}", DATES_LABEL, _STYLE_HEAD)
    xml.append(f'<row r="{HEADER_ROW}">'
               + "".join(_text(f"{col}{HEADER_ROW}", name, _STYLE_HEAD) for col, name in zip("ABCDEF", HEADER))
               + head + "</row>")
    for i, row in enumerate(sheet.rows):
        r = FIRST_ROW + i
        fetch = _GET.match(row.formula)
        if fetch:
            series_id, day = fetch.groups()
            # the date is stored beside the reference too: Protected View calculates nothing and showed blanks
            date = f"<f>$C$1</f><v>{_serial(day)}</v>" if day == shared else f"<v>{_serial(day)}</v>"
            inputs = (f'{_text(f"B{r}", series_id)}<c r="C{r}" s="{_STYLE_DATE}">{date}</c>'
                      f'<c r="D{r}" s="{_STYLE_NUMBER_ES}"><f>_xll.ES.Value(B{r},C{r})</f></c>')
        else:
            moved = _moved(row.formula, sheet)
            inputs = f'<c r="D{r}" s="{_STYLE_NUMBER_ES if "_xll.ES." in moved else _STYLE_NUMBER}"><f>{escape(moved)}</f></c>'
        # the history's one formula sits at the end of the first row; cm="1" and t="array" let it fill other cells
        table = (f'<c r="{d}{r}" s="{_STYLE_DATE_ES}" cm="1"><f t="array" ref="{d}{r}">{history_formula(len(series), sheet.window is not None, bool(sheet.window and sheet.window.step_days), sheet.weekly)}</f></c>'
                 if i == 0 and series else "")
        if i == 0 and listed:
            table += (f'<c r="{z}{r}" s="{_STYLE_DATE_ES}" cm="1"><f t="array" ref="{z}{r}">'
                      f'{escape(dates_formula(f"${_column(HISTORY_COLUMN + 1)}${HEADER_ROW}"))}</f></c>')
        xml.append(f'<row r="{r}">{_text(f"A{r}", row.label)}{inputs}'
                   f'<c r="E{r}" s="{_STYLE_NUMBER}"><v>{row.value!r}</v></c>'
                   f'<c r="F{r}"><f>{escape(_same(r))}</f></c>{table}</row>')
    j = FIRST_ROW + len(sheet.rows) + 1
    for note in notes:
        for line in note_lines(note):
            xml.append(f'<row r="{j}">{_text(f"A{j}", line)}</row>')
            j += 1
        j += 1          # an empty row between notes
    # whole numbers without decimals: a rule over the Value and Reported cells of the rows, on every tab
    history = (f'<conditionalFormatting sqref="D{FIRST_ROW}:E{FIRST_ROW + len(sheet.rows) - 1}">'
               f'<cfRule type="expression" dxfId="1" priority="2"><formula>{escape(WHOLE_ROW.format(r=FIRST_ROW))}</formula>'
               '</cfRule></conditionalFormatting>') if sheet.rows else ""
    if series:
        first, last = _column(HISTORY_COLUMN + 1), _column(HISTORY_COLUMN + len(series))
        history = (f'<conditionalFormatting sqref="{first}{FIRST_ROW}:{last}{history_last_row(sheet)}">'
                   f'<cfRule type="containsErrors" dxfId="0" priority="1"><formula>ISERROR({first}{FIRST_ROW})</formula>'
                   '</cfRule>'
                   # and the same for each column of the history, the column judged as a whole
                   f'<cfRule type="expression" dxfId="1" priority="3"><formula>'
                   f'{escape(WHOLE_COLUMN.format(c=first, r=FIRST_ROW, last=history_last_row(sheet)))}</formula></cfRule>'
                   '</conditionalFormatting>' + history
                   # the dropdown of C1, where Excel's schema wants it: after the conditional format, before the drawing.
                   # No showErrorMessage: a date that is not on the list can be typed.
                   + (f'<dataValidations count="1"><dataValidation type="list" errorStyle="information" allowBlank="1" '
                      f'showInputMessage="1" promptTitle="{escape(DATES_TITLE)}" prompt="{escape(DATES_PROMPT)}" sqref="C1">'
                      f'<formula1>_xlfn.ANCHORARRAY(${z}${FIRST_ROW})</formula1></dataValidation></dataValidations>' if listed else "")
                   + '<drawing r:id="rId1"/>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="{HEADER_ROW}" topLeftCell="A{FIRST_ROW}" '
            'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
            '<cols><col min="1" max="1" width="58" customWidth="1"/><col min="2" max="2" width="34" customWidth="1"/>'
            '<col min="3" max="3" width="12" customWidth="1"/><col min="4" max="5" width="16" customWidth="1"/>'
            '<col min="6" max="6" width="12" customWidth="1"/><col min="7" max="7" width="3" customWidth="1"/>'
            f'<col min="{HISTORY_COLUMN - 1}" max="{HISTORY_COLUMN - 1}" width="3" customWidth="1"/>'
            f'<col min="{HISTORY_COLUMN}" max="{HISTORY_COLUMN}" width="12" style="{_STYLE_DATE}" customWidth="1"/>'
            # a series column is as wide as its ID in bold: at a fixed 20 the longer IDs were cut in the header
            + "".join(f'<col min="{HISTORY_COLUMN + 1 + k}" max="{HISTORY_COLUMN + 1 + k}" width="{max(16, len(sid) + 6)}" '
                      f'style="{_STYLE_NUMBER}" customWidth="1"/>' for k, sid in enumerate(series))
            + (f'<col min="{DATES_COLUMN}" max="{DATES_COLUMN}" width="20" style="{_STYLE_DATE}" customWidth="1"/>' if listed else "")
            + '</cols>'
            f'<sheetData>{"".join(xml)}</sheetData>{history}</worksheet>')


_STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           '<numFmts count="2"><numFmt numFmtId="164" formatCode="#,##0.00"/>'
           '<numFmt numFmtId="165" formatCode="yyyy-mm-dd"/></numFmts>'
           '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font>'
           '<font><b/><sz val="11"/><name val="Calibri"/></font>'
           f'<font><sz val="11"/><color rgb="{ES_BLUE}"/><name val="Calibri"/></font>'     # a cell that calls the add-in
           f'<font><sz val="11"/><color rgb="{INPUT_TEXT}"/><name val="Calibri"/></font></fonts>'     # the input cell
           '<fills count="3"><fill><patternFill patternType="none"/></fill>'
           '<fill><patternFill patternType="gray125"/></fill>'
           f'<fill><patternFill patternType="solid"><fgColor rgb="{INPUT_FILL}"/></patternFill></fill></fills>'
           '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
           + "<border>" + "".join(f'<{side} style="thin"><color rgb="{INPUT_BORDER}"/></{side}>' for side in ("left", "right", "top", "bottom"))
           + "<diagonal/></border></borders>"
           '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
           '<cellXfs count="7"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
           '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
           '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
           '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
           '<xf numFmtId="164" fontId="2" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>'
           '<xf numFmtId="165" fontId="2" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>'
           '<xf numFmtId="165" fontId="3" fillId="2" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1"/></cellXfs>'
           '<dxfs count="2"><dxf><font><color rgb="FFB0B0B0"/></font></dxf>'              # #N/A in the history, grey
           f'<dxf><numFmt numFmtId="3" formatCode="{WHOLE_FORMAT}"/></dxf></dxfs>'          # whole numbers, no decimals
           '</styleSheet>')

_MAIN = "http://schemas.openxmlformats.org/drawingml/2006/main"
_CHART = "http://schemas.openxmlformats.org/drawingml/2006/chart"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">')
# What Excel writes beside a workbook that holds a dynamic array. Its one cell-metadata record says "this formula
# may fill other cells"; the history's formula points at it with cm="1".
_METADATA = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<metadata xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
             'xmlns:xda="http://schemas.microsoft.com/office/spreadsheetml/2017/dynamicarray">'
             '<metadataTypes count="1"><metadataType name="XLDAPR" minSupportedVersion="120000" copy="1" pasteAll="1" '
             'pasteValues="1" merge="1" splitFirst="1" rowColShift="1" clearFormats="1" clearComments="1" assign="1" '
             'coerce="1" cellMeta="1"/></metadataTypes>'
             '<futureMetadata name="XLDAPR" count="1"><bk><extLst><ext uri="{bdbb8cdc-fa1e-496e-a857-3c3f30c029c3}">'
             '<xda:dynamicArrayProperties fDynamic="1" fCollapsed="0"/></ext></extLst></bk></futureMetadata>'
             '<cellMetadata count="1"><bk><rc t="1" v="0"/></bk></cellMetadata></metadata>')
_SMALL = '<c:txPr><a:bodyPr/><a:p><a:pPr><a:defRPr sz="900"/></a:pPr><a:endParaRPr lang="en-GB"/></a:p></c:txPr>'


def _chart(tab: str, k: int, last_row: int = HISTORY_LAST_ROW) -> str:
    """A line chart of the tab's k-th series (from 0) over the history table: one series, one value axis, its
    title the series' header cell, dates in months, days with no value spanned."""
    q = escape("'" + tab.replace("'", "''") + "'")
    d, col = _column(HISTORY_COLUMN), _column(HISTORY_COLUMN + 1 + k)
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<c:chartSpace xmlns:c="{_CHART}" xmlns:a="{_MAIN}" xmlns:r="{_REL}"><c:roundedCorners val="0"/><c:chart>'
            '<c:title><c:overlay val="0"/><c:txPr><a:bodyPr/><a:p><a:pPr><a:defRPr sz="1100" b="0"/></a:pPr>'
            '<a:endParaRPr lang="en-GB"/></a:p></c:txPr></c:title><c:autoTitleDeleted val="0"/><c:plotArea>'
            # the plot stops short of the right edge: at full width the last month's label was cut ("Nov 2")
            '<c:layout><c:manualLayout><c:layoutTarget val="inner"/><c:xMode val="edge"/><c:yMode val="edge"/>'
            '<c:x val="0.09"/><c:y val="0.15"/><c:w val="0.86"/><c:h val="0.7"/></c:manualLayout></c:layout>'
            '<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/><c:ser><c:idx val="0"/><c:order val="0"/>'
            f'<c:tx><c:strRef><c:f>{q}!${col}${HEADER_ROW}</c:f></c:strRef></c:tx>'
            '<c:spPr><a:ln w="19050" cap="rnd"><a:solidFill><a:srgbClr val="2F6DB5"/></a:solidFill><a:round/></a:ln></c:spPr>'
            '<c:marker><c:symbol val="none"/></c:marker>'
            f'<c:cat><c:numRef><c:f>{q}!${d}${FIRST_ROW}:${d}${last_row}</c:f></c:numRef></c:cat>'
            f'<c:val><c:numRef><c:f>{q}!${col}${FIRST_ROW}:${col}${last_row}</c:f></c:numRef></c:val>'
            '<c:smooth val="0"/></c:ser><c:marker val="1"/><c:axId val="1"/><c:axId val="2"/></c:lineChart>'
            '<c:dateAx><c:axId val="1"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/>'
            '<c:axPos val="b"/><c:numFmt formatCode="mmm yy" sourceLinked="0"/><c:majorTickMark val="none"/>'
            f'<c:minorTickMark val="none"/><c:tickLblPos val="low"/>{_SMALL}<c:crossAx val="2"/><c:crosses val="autoZero"/>'
            '<c:auto val="1"/><c:lblOffset val="100"/><c:baseTimeUnit val="days"/><c:majorUnit val="1"/>'
            '<c:majorTimeUnit val="months"/></c:dateAx>'
            '<c:valAx><c:axId val="2"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/>'
            '<c:axPos val="l"/><c:majorGridlines><c:spPr><a:ln w="6350"><a:solidFill><a:srgbClr val="E3E3E3"/></a:solidFill>'
            f'</a:ln></c:spPr></c:majorGridlines><c:numFmt formatCode="{escape(AXIS_FORMAT)}" sourceLinked="0"/>'
            '<c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
            f'<c:spPr><a:ln><a:noFill/></a:ln></c:spPr>{_SMALL}<c:crossAx val="1"/><c:crosses val="autoZero"/>'
            '<c:crossBetween val="between"/></c:valAx></c:plotArea><c:plotVisOnly val="1"/><c:dispBlanksAs val="span"/>'
            '</c:chart></c:chartSpace>')


def _drawing(count: int) -> str:
    """Where a tab's charts sit: columns H to P, from row 4 (below the frozen rows), one under the other."""
    anchors = []
    for k in range(count):
        top = FIRST_ROW - 1 + k * (CHART_ROWS + 1)
        anchors.append(
            '<xdr:twoCellAnchor>'
            f'<xdr:from><xdr:col>{CHART_COLUMNS[0]}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{top}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
            f'<xdr:to><xdr:col>{CHART_COLUMNS[1]}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{top + CHART_ROWS}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
            f'<xdr:graphicFrame macro=""><xdr:nvGraphicFramePr><xdr:cNvPr id="{k + 2}" name="History {k + 1}"/>'
            '<xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr><xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm>'
            f'<a:graphic><a:graphicData uri="{_CHART}"><c:chart xmlns:c="{_CHART}" xmlns:r="{_REL}" r:id="rId{k + 1}"/>'
            '</a:graphicData></a:graphic></xdr:graphicFrame><xdr:clientData/></xdr:twoCellAnchor>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
            f'xmlns:a="{_MAIN}">' + "".join(anchors) + '</xdr:wsDr>')


BLUE_NOTE = ("A cell in blue holds a function of the EnergyScope add-in (ES.Value, ES.Table and the like): that is where "
             "the workbook fetches from the server. Every other cell is plain Excel.")
C1_NOTE = ("The Date in cell C1 belongs to the rows whose Date cell shows the same date: change C1 and those rows "
           "follow, with everything calculated from them. A row with another date keeps its own cell and does not "
           "move, so where a tab compares dates (a change over thirty days, the same week of earlier years) moving "
           "C1 alone changes what is compared. C1 must hold a date: emptied, the rows that follow it find no value and "
           "the history beside them jumps to the first year of the series.")


# The notes stand ONCE, on a tab of their own, the last one: "Read me". Until 26 Dec 2026 every tab carried all of
# them under its rows (nine paragraphs, about twenty lines), which the owner, opening the files, called messy:
# "it can go on a separate readme sheet in the workbook. also, the workbook can include somewhere what the question
# was." A data tab now keeps one line that points there. The Read me tab holds, in this order: the question as it
# was asked and when it was answered (when the service gives a question), the tabs of the file by number with
# their full titles (a tab name is cut at 31 characters), the notes, and the note on the history for the tabs that
# have one, by its kind. Tabs are named by their number in that list, counted from the left: a list of cut names
# ("On the tabs Cushing, OK WTI Spot Price FOB,; Brent spot minus WTI spot.") was hard to read.
# It is the LAST tab and the last sheet file: the data tabs keep their places and numbers, the file opens on the
# first of them as before, and `read_back` reads the data tabs alone.
# Every cell of it is a text in column A, written as an inline string: Excel never reads one as a formula, so a
# question that starts with = is shown as it was typed.
README_TAB = "Read me"
README_TITLE = "The Librarian: about this workbook"
README_QUESTION, README_TABS, README_USE, README_HISTORY = ("The question", "The tabs of this workbook",
                                                            "How to use the tabs", "The history beside the rows")
README_ANSWERED = "The Librarian answered it on {given_at}."
# the one line a data tab keeps under its rows; it names the question only when the file holds one
TAB_POINTER = 'How to use this tab: see the tab "{tab}", the last one.'
TAB_POINTER_ASKED = 'The question this workbook answers, and how to use this tab: see the tab "{tab}", the last one.'
QUESTION_MOST = 600     # the service takes a question of up to 300 characters; a cut here is a second fence
# what XML 1.0 cannot hold (Excel refuses to open a file with one); a line end or a tab becomes a space with the rest
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")


def plain_line(text) -> str:
    """A visitor's text as one line a workbook can hold: nothing XML refuses, one space for any run of spaces or
    line ends, cut at QUESTION_MOST. It is written as an inline string, which Excel never reads as a formula."""
    return " ".join(_NOT_XML.sub(" ", str(text or "")).split())[:QUESTION_MOST].rstrip()


def _tabs_in_words(numbers: list[int]) -> str:
    """[6] -> "On tab 6."; [1, 2, 13] -> "On tabs 1, 2 and 13."."""
    if len(numbers) == 1:
        return f"On tab {numbers[0]}."
    return "On tabs " + ", ".join(str(n) for n in numbers[:-1]) + f" and {numbers[-1]}."


def _readme(good: list[Sheet], given_at: str, question: str | None) -> str:
    """The Read me tab as a worksheet: one column of text, a bold line over each part, an empty row between
    paragraphs."""
    lines: list[tuple[str, int]] = [(README_TITLE, _STYLE_HEAD), ("", 0)]
    asked = plain_line(question)
    if asked:
        lines += ([(README_QUESTION, _STYLE_HEAD)] + [(x, 0) for x in note_lines(asked)] + [("", 0)]
                  + [(README_ANSWERED.format(given_at=given_at), 0), ("", 0)])
    lines.append((README_TABS, _STYLE_HEAD))
    for i, sheet in enumerate(good, 1):
        lines += [(x, 0) for x in note_lines(f"{i}. {sheet.title}")]
    lines += [("", 0), (README_USE, _STYLE_HEAD)]
    for note in notes(given_at, addin_version(good)):
        if note != HISTORY_NOTE:
            lines += [(x, 0) for x in note_lines(note)] + [("", 0)]
    numbered = list(enumerate(good, 1))
    kinds = [(HISTORY_NOTE, [i for i, s in numbered if tab_series(s) and s.window is None and not s.weekly]),
             (HISTORY_NOTE_WEEKLY, [i for i, s in numbered if tab_series(s) and s.window is None and s.weekly]),
             (WINDOW_NOTE, [i for i, s in numbered if tab_series(s) and s.window is not None and not s.window.step_days]),
             (WINDOW_NOTE_WEEKLY, [i for i, s in numbered if tab_series(s) and s.window is not None and s.window.step_days])]
    if any(tabs for _, tabs in kinds):
        lines.append((README_HISTORY, _STYLE_HEAD))
        for note, tabs in kinds:
            if tabs:
                lines += [(x, 0) for x in note_lines(_tabs_in_words(tabs))] + [(x, 0) for x in note_lines(note)] + [("", 0)]
    rows = "".join(f'<row r="{i}">{_text(f"A{i}", text, style)}</row>' for i, (text, style) in enumerate(lines, 1) if text)
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<cols><col min="1" max="1" width="140" customWidth="1"/></cols>'
            f'<sheetData>{rows}</sheetData></worksheet>')


def notes(given_at: str, version: str = ADDIN_VERSION) -> list[str]:
    """What a reader needs to use the tabs: the notes of the Read me tab (the note on the history stands for
    its kinds there). `given_at` is when the answer was given, as text;
    `version` the add-in version the workbook's formulas need (`addin_version`)."""
    return [
        "If Excel shows a yellow bar saying Protected View, click Enable Editing first: until then nothing here calculates.",
        "Then press Refresh All on the EnergyScope tab. Before that the Value cells that fetch are empty, and the "
        "ones that calculate from them read #VALUE! or #DIV/0!.",
        # Second, not last: the reviewer opened all 77 sheets a day after the data was frozen and 86 of 367
        # cells differed, every one from a futures close revised at the source (Brent 17 Nov, NYMEX 18 Nov).
        f"The answer was given on {given_at}. If Check shows a number on the latest day or two of a futures "
        "series, the source has revised that price since; it is not an error in the sheet.",
        "Value is fetched from the Series and Date beside it, or calculated from the Value cells above. Reported is "
        "what The Librarian said. Check says \"same\" when they agree to within 0.00005 or one part in a million, "
        "which is the check the service applies; otherwise it is Value minus Reported.",
        BLUE_NOTE,
        INPUT_NOTE,
        C1_NOTE,
        HISTORY_NOTE,
        "Change a Date or a Series ID and Value follows; Reported stays what the answer said, so Check will then "
        "show the difference. Values are shown to two decimals, and without decimals where they are whole numbers "
        "(a row whose Value and Reported are both whole; a column of the history in which every number is whole); "
        "the cells hold every digit.",
        # The reviewer, editing as a reader would: "WTI ..., 2026-11-11" stayed beside a Date of 2026-10-12, and an
        # emptied Date gave the latest value with nothing to say which day (on a forecast series, the furthest one).
        "The text in What was written for the original series and date and does not change when you edit them. "
        "Write dates as 2026-11-17 or pick them as dates. A row's own Date left empty gives the last value of the "
        "series, which on a series that includes forecasts is the furthest forecast.",
        f"Value needs the EnergyScope add-in, version {version} or later, and a key: {ADDIN_URL}. If it reads "
        "#NAME?, the add-in is not loaded; with no key, it says so in words.",
    ]


def workbook(good: list[Sheet], given_at: str, question: str | None = None) -> bytes:
    """One .xlsx, a tab for each sheet and a last tab "Read me" with the question (when one is given) and the
    notes. Written by hand so the service needs no spreadsheet library: an .xlsx is a zip of small XML files."""
    named = _tab_names([s.title for s in good] + [README_TAB])     # the Read me tab last: a sheet's title cannot take its name
    names, readme_name = named[:-1], named[-1]
    below = [(TAB_POINTER_ASKED if plain_line(question) else TAB_POINTER).format(tab=readme_name)]
    n = range(1, len(good) + 1)
    readme_id = len(good) + 1
    styles_id = len(good) + 2
    # a tab that fetches has a history table and up to three charts over it
    drawn, overrides, charts = {}, [], 0
    for i, name, sheet in zip(n, names, good):
        count = min(CHARTS_MOST, len(tab_series(sheet)))
        if not count:
            continue
        rels = []
        for k in range(count):
            charts += 1
            drawn[f"xl/charts/chart{charts}.xml"] = _chart(name, k, history_last_row(sheet))
            rels.append(f'<Relationship Id="rId{k + 1}" Type="{_REL}/chart" Target="../charts/chart{charts}.xml"/>')
            overrides.append(f'<Override PartName="/xl/charts/chart{charts}.xml" '
                             'ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/>')
        drawn[f"xl/drawings/drawing{i}.xml"] = _drawing(count)
        drawn[f"xl/drawings/_rels/drawing{i}.xml.rels"] = _RELS + "".join(rels) + "</Relationships>"
        drawn[f"xl/worksheets/_rels/sheet{i}.xml.rels"] = (
            _RELS + f'<Relationship Id="rId1" Type="{_REL}/drawing" Target="../drawings/drawing{i}.xml"/></Relationships>')
        overrides.append(f'<Override PartName="/xl/drawings/drawing{i}.xml" '
                         'ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>')
    files = {
        "[Content_Types].xml":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in [*n, readme_id])
            + '<Override PartName="/xl/metadata.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheetMetadata+xml"/>'
            + "".join(overrides) + "</Types>",
        "_rels/.rels":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        "xl/workbook.xml":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<bookViews><workbookView/></bookViews><sheets>'
            + "".join(f'<sheet name="{escape(name, {chr(34): "&quot;"})}" sheetId="{i}" r:id="rId{i}"/>'
                      for i, name in zip([*n, readme_id], [*names, readme_name]))
            + '</sheets><calcPr fullCalcOnLoad="1"/></workbook>',
        "xl/_rels/workbook.xml.rels":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in [*n, readme_id])
            + f'<Relationship Id="rId{styles_id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            + f'<Relationship Id="rId{styles_id + 1}" Type="{_REL}/sheetMetadata" Target="metadata.xml"/>'
            + "</Relationships>",
        "xl/styles.xml": _STYLES,
        "xl/metadata.xml": _METADATA,
    }
    files.update(drawn)
    for i, sheet in zip(n, good):
        files[f"xl/worksheets/sheet{i}.xml"] = _worksheet(sheet, below)
    files[f"xl/worksheets/sheet{readme_id}.xml"] = _readme(good, given_at, question)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))   # a fixed date: same answer, same bytes
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, text)
    return out.getvalue()


_FILE_ROW = re.compile(
    r'<row r="(\d+)"><c r="A\d+" t="inlineStr"><is><t xml:space="preserve">(.*?)</t></is></c>'
    r'(?:<c r="B\d+" t="inlineStr"><is><t xml:space="preserve">(.*?)</t></is></c>'
    r'<c r="C\d+" s="\d+">(?:<v>(\d+)</v>|<f>(\$C\$1)</f><v>\d+</v>)</c>)?'
    r'<c r="D\d+" s="\d+"><f>(.*?)</f></c><c r="E\d+" s="\d+"><v>(.*?)</v></c>')
_FILE_TOP = re.compile(r'<c r="C1" s="\d+"><v>(\d+)</v></c>')
_FILE_REF = re.compile(r"\bD(\d+)\b")
_FILE_RANGE = r"INDEX\(_xlfn\.ANCHORARRAY\(\$[A-Z]+\$\d+\),0,\d+\)"
_FILE_AGGREGATE = re.compile(r"_xlfn\.AGGREGATE\((\d),6," + _FILE_RANGE + r"\)")
_FILE_COUNT = re.compile(r"\b(COUNT|COUNTIF)\(" + _FILE_RANGE + r"([,)])")
_AGGREGATE_NAME = {str(n): name for name, n in _AGGREGATE.items()}
# a window of one value a week: the rank and the count as _moved writes them (the rows a whole number of weeks
# before C1 that hold a number), back to COUNTIF(W, ...) and COUNT(W)
_FILE_WEEKLY = r"\(MOD\(\$C\$1-" + _FILE_RANGE + r",\d+\)=0\)\*ISNUMBER\(" + _FILE_RANGE + r"\)"
_FILE_WEEKLY_RANK = re.compile(r"SUMPRODUCT\(" + _FILE_WEEKLY + r"\*\(" + _FILE_RANGE + r"(<=|<)(D\d+)\)\)")
_FILE_WEEKLY_COUNT = re.compile(r"SUMPRODUCT\(" + _FILE_WEEKLY + r"\)")


def read_back(data: bytes) -> list[list[tuple[str, str, float]]]:
    """What a workbook written by `workbook` says, tab by tab, turned back into the sheet's own form:
    (label, formula as a sheet row writes it, value). A fetching row is rebuilt from the series in its cell and
    the date in its cell or, where that cell refers to the top of the tab, the date in C1; a calculating row has
    its references moved back. For the control that the file and the page say the same thing."""
    # a text as it was given to `_text`: the XML escapes back, and the "_" that `_text` wrote as "_x005F_"
    unescape = lambda s: _X_BACK.sub("_", s.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&"))
    tabs = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        # the worksheets themselves: beside them now sit their relation parts (xl/worksheets/_rels/...)
        for name in sorted((n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
                           key=lambda n: int(re.search(r"(\d+)", n)[1])):
            xml = z.read(name).decode("utf-8")
            if f">{escape(README_TITLE)}</t>" in xml[:600]:
                continue      # the Read me tab holds words and no row of a sheet
            top = _FILE_TOP.search(xml)
            rows = []
            for r, label, series_id, serial, refers, formula, value in _FILE_ROW.findall(xml):
                if series_id:
                    if formula != f"_xll.ES.Value(B{r},C{r})":
                        raise ValueError(f"{name} row {r}: a fetching row does not read its own cells: {formula}")
                    if refers and not top:
                        raise ValueError(f"{name} row {r}: the Date refers to C1 and C1 holds no date")
                    day = _EPOCH + dt.timedelta(days=int(top[1] if refers else serial))
                    canonical = f'=ES.Value("{unescape(series_id)}","{day}")'
                else:
                    # a statistic over the window comes back as the sheet writes it: AGGREGATE(5,6,range) is MIN(W)
                    text = _FILE_AGGREGATE.sub(lambda m: f"{_AGGREGATE_NAME[m[1]]}(W)", unescape(formula))
                    text = _FILE_COUNT.sub(lambda m: f"{m[1]}(W{m[2]}", text)
                    text = _FILE_WEEKLY_RANK.sub(lambda m: f'COUNTIF(W,"{m[1]}"&{m[2]})', text)
                    text = _FILE_WEEKLY_COUNT.sub("COUNT(W)", text)
                    if "_xll.ES." in text:   # an add-in function's row: nothing in it was moved
                        canonical = "=" + text.replace("_xll.ES.", "ES.")
                    else:
                        canonical = "=" + _FILE_REF.sub(lambda m: f"B{int(m[1]) - FIRST_ROW + 1}", text)
                rows.append((unescape(label), canonical, float(value)))
            tabs.append(rows)
    return tabs
