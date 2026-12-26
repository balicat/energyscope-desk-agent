"""Control for the Excel sheets: a sheet with an error planted in it must be reported as not reproducing.

`ExcelReproduces` in the suite only proves that correct sheets pass. This proves the check can fail: each case
takes a sheet that reproduces on the frozen data, breaks one thing a careless edit would break, and requires
`excel.problems` to say so. Run with the date of the frozen data:

    LIBRARIAN_TODAY=<as_of of fixtures/series.json> python excel_controls.py
"""
import sys

from es_agent import engine, excel, metrics, readings
from es_agent.models import SeriesFact, Spread
from es_agent.sources import FixtureSource

source = FixtureSource("fixtures/series.json")
BRENT, WTI = "PET.RBRTE.D", "PET.RWTC.D"


def spread_sheet() -> excel.Sheet:
    rows = readings.aligned(source, [BRENT, WTI], 30)
    d, (a, b) = rows[-1]
    return excel.for_spread(Spread(series_a=BRENT, name_a="Brent spot", series_b=WTI, name_b="WTI spot",
                                   units="Dollars per Barrel", period=d, value_a=a, value_b=b, spread=round(a - b, 6)))


def edited(sheet: excel.Sheet, row: int, old: str, new: str) -> excel.Sheet:
    copy = sheet.model_copy(deep=True)
    assert old in copy.rows[row].formula, (old, copy.rows[row].formula)
    copy.rows[row].formula = copy.rows[row].formula.replace(old, new)
    return copy


def windowed(sheet: excel.Sheet, days: int = 0, series: str = "") -> excel.Sheet:
    """The same sheet over another window: starting `days` later, or over another series."""
    import datetime
    copy = sheet.model_copy(deep=True)
    copy.window = excel.Window(series_id=series or copy.window.series_id,
                               start=copy.window.start + datetime.timedelta(days=days), step_days=copy.window.step_days)
    return copy


def fact_sheet(percent_places: int) -> excel.Sheet:
    c = metrics.change_over(source.meta(WTI), source.history(WTI), 30)
    return excel.for_fact(SeriesFact(series_id=WTI, name=c.name, units=c.units, latest_period=c.latest_period,
                                     latest_value=c.latest_value, lookback_days=30, base_period=c.base_period,
                                     base_value=c.base_value, change_abs=c.change_abs,
                                     change_pct=round(c.change_pct, percent_places)))


def weekly_fact() -> SeriesFact:
    """A series reported once a week, on Fridays (EIA's weekly crude stocks), against its value 28 days earlier."""
    weekly = "PET.WCESTUS1.W"
    c = metrics.change_over(source.meta(weekly), source.history(weekly), 28)
    return SeriesFact(series_id=weekly, name=c.name, units=c.units, latest_period=c.latest_period,
                      latest_value=c.latest_value, lookback_days=28, base_period=c.base_period,
                      base_value=c.base_value, change_abs=c.change_abs, change_pct=round(c.change_pct, 6))


def weekly_fact_sheet() -> excel.Sheet:
    """Its sheet: two fetched rows on two Fridays. Its history table has a row a week."""
    sheet = excel.for_fact(weekly_fact())
    sheet.weekly = excel.weekly_history(sheet, source)
    return sheet


def one(sheets: list, add_in: bool) -> excel.Sheet | None:
    """Of a reading's sheets, the one that calls the add-in's own function, or the one in plain Excel."""
    picked = [x for x in sheets if any(excel._FN.match(r.formula) for r in x.rows) == add_in]
    return picked[0] if picked else None


# The server's readings are replayed from the fixture's recording: the same requests the eval cases send.
_pct = excel.for_reading(engine.percentile(source, "NG.RNGWHHD.D", 3), source)
_hist = excel.for_reading(engine.history(source, "PET.RWTC.D", 5), source)
good = {
    "fact": fact_sheet(6),
    "spread": spread_sheet(),
    "curve": excel.for_reading(readings.curve(source, "brent"), source)[0],
    "crack": excel.for_reading(readings.crack(source, "3-2-1"), source)[0],
    # two whose statistics are taken over a window of observations: a daily series against its last three
    # years, and weekly positioning against its last 156 reports
    "percentile": one(_pct, add_in=False),
    "positioning": excel.for_reading(readings.positioning(source, "wti"), source)[0],
    "history": one(_hist, add_in=False),
    # the add-in's own functions: each row picks one field out of the table the function fills
    "seasonal": one(excel.for_reading(engine.seasonal(source, "PET.WCESTUS1.W", 5), source), add_in=True),
    "percentile_fn": one(_pct, add_in=True),
    "stats": one(excel.for_reading(engine.stats(source, "PET.RWTC.D", 3), source), add_in=True),
    "spread_fn": one(excel.for_reading(engine.spread_stats(source, BRENT, WTI, 3), source), add_in=True),
    "rollcorr": one(excel.for_reading(engine.rolling_correlation(source, WTI, BRENT, 3, window=90), source), add_in=True),
    # the tightness scorecard: every line of evidence, its thresholds and its verdict, the groups and the balance
    "scorecard": (excel.for_reading(readings.evidence(source, "crude_tightness"), source) or [None])[0],
    # the record: each figure a field of the add-in's ES.Record, the gap of each stretch worked out in the sheet
    "record": (excel.for_reading(readings.compute(source, "record:distillate_undersupplied"), source) or [None])[0],
    # the balance: each figure from the add-in's ES.Balance at the reading's date, the three differences in the sheet
    "balance": (excel.for_reading(readings.compute(source, "balance:crude"), source) or [None])[0],
    # two whose field is a path into the server's answer: volatility (and the same in percent, worked out in the
    # sheet) and the latest structural breaks
    "volatility": one(excel.for_reading(engine.volatility(source, "PET.RWTC.D", 3, window=20), source), add_in=True),
    "breaks": one(excel.for_reading(engine.breakpoints(source, "PET.RWTC.D", 3, n_bkps=3), source), add_in=True),
    # the Dallas Fed survey beside WTI futures: rows of three dates on one tab (the futures day, the survey's year,
    # the year before), and a tab whose date is a quarter's first day
    "survey_breakeven": excel.for_reading(readings.survey(source, "breakeven"), source)[0],
    "survey_forecast": excel.for_reading(readings.survey(source, "forecast"), source)[0],
    "survey_asked": excel.for_reading(readings.survey(source, "forecast"), source)[1],
    # a tab whose history has a row a week: every report of its one series falls on a Friday
    "fact_weekly": weekly_fact_sheet(),
}
failures = []
for name, sheet in good.items():
    if sheet is None or excel.problems(sheet, source):
        failures.append(f"the true {name} sheet does not reproduce: {sheet and excel.problems(sheet, source)}")
if failures:
    print("\n".join(failures))
    sys.exit(1)

day = str(good["spread"].rows[0].formula).split('"')[3]
earlier = str(readings.aligned(source, [BRENT, WTI], 30)[-2][0])
n_curve = len(good["curve"].rows) - 2


def row_of(sheet: excel.Sheet, field: str) -> int:
    return next(i for i, r in enumerate(sheet.rows) if (m := excel._FN.match(r.formula)) and m[3] == field)


_years = [m[3] for r in good["seasonal"].rows if (m := excel._FN.match(r.formula)) and m[3].isdigit()]
hist_first = good["history"].rows[1].formula.split('"')[3]
_last_break = int(excel._FN.match(good["breaks"].rows[-1].formula)[3].split(".")[1])
planted = [
    ("the other series", edited(good["spread"], 0, BRENT, WTI)),
    # Brent, not WTI: on the frozen data WTI has the same price on both days (a US holiday), and a wrong date
    # with the same value reproduces. The check compares values; it cannot see that kind of wrong date.
    ("the day before", edited(good["spread"], 0, f'"{day}")', f'"{earlier}")')),
    ("the subtraction reversed", edited(good["spread"], 2, "=B1-B2", "=B2-B1")),
    ("a reference one row off", edited(good["curve"], n_curve + 1, f"=B1-B{n_curve}", f"=B1-B{n_curve - 1}")),
    ("41 gallons to the barrel", edited(good["crack"], 3, "B3*42", "B3*41")),
    ("the weights of the 3-2-1 swapped", edited(good["crack"], 3, "(2*B2*42+B3*42)", "(B2*42+2*B3*42)")),
    # the add-in's functions: a field read from the wrong row of its table, or a year's value from another year
    ("the five-year average read from the row of the lowest year",
     edited(good["seasonal"], row_of(good["seasonal"], "seasonal_avg"), '"seasonal_avg"', '"seasonal_min"')),
    ("one year's value read from the next year's row",
     edited(good["seasonal"], row_of(good["seasonal"], _years[0]), f'"{_years[0]}"', f'"{_years[1]}"')),
    ("the z-score read where the percentile is",
     edited(good["percentile_fn"], row_of(good["percentile_fn"], "zscore"), '"zscore"', '"percentile"')),
    ("the median given as the mean", edited(good["stats"], row_of(good["stats"], "mean"), '"mean"', '"median"')),
    ("the spread's z-score where its percentile belongs",
     edited(good["spread_fn"], row_of(good["spread_fn"], "percentile"), '"percentile"', '"zscore"')),
    ("the correlation now given as over the whole window",
     edited(good["rollcorr"], row_of(good["rollcorr"], "current_correlation"), '"current_correlation"', '"overall_correlation"')),
    ("a date with no observation", edited(good["spread"], 0, f'"{day}")', '"2026-01-01")')),
    # the survey sheets: a gap from the other price, a gap the other way round, a figure of another survey or of
    # another kind where this one belongs
    ("survey: the margin over the new-well price taken from the price a year ahead", edited(good["survey_breakeven"], 4, "=B1-B3", "=B2-B3")),
    ("survey: the existing-wells price where the new-well price belongs",
     edited(good["survey_breakeven"], 2, readings.NEW_WELL, readings.EXISTING_WELLS)),
    ("survey: last year's breakeven given as this year's", edited(good["survey_breakeven"], 2, '"2026-01-01")', '"2025-01-01")')),
    ("survey: the gap to the contract the other way round", edited(good["survey_forecast"], 3, "=B3-B1", "=B1-B3")),
    ("survey: the gap to the front month given as the gap to the contract", edited(good["survey_forecast"], 3, "=B3-B1", "=B3-B2")),
    ("survey: the forecast of the survey before", edited(good["survey_forecast"], 2, '"2026-10-01")', '"2026-07-01")')),
    ("survey: the contract of the month before", edited(good["survey_forecast"], 0, "2027-12", "2027-11")),
    ("survey: the highest forecast given as the lowest", edited(good["survey_asked"], 2, ".MIN.Q", ".MAX.Q")),
    # a path into the answer: the GARCH figure where the rolling one belongs, a percent that is not a hundred times
    # the fraction, the break before the one named, a level before a break given as the level after it, a path the
    # answer does not have
    ("volatility: the GARCH figure given as the rolling one",
     edited(good["volatility"], row_of(good["volatility"], "current.rolling_vol"), '"current.rolling_vol"', '"current.garch_vol"')),
    ("volatility: the percent taken from the other figure", edited(good["volatility"], 2, "=ROUND(B1*100,6)", "=ROUND(B2*100,6)")),
    ("volatility: a percent that is a thousand times the fraction", edited(good["volatility"], 2, "B1*100", "B1*1000")),
    ("breaks: the break before the one named",
     edited(good["breaks"], len(good["breaks"].rows) - 1, f".{_last_break}.shift", f".{_last_break - 1}.shift")),
    ("breaks: the level before the break given as the level after it",
     edited(good["breaks"], len(good["breaks"].rows) - 2, ".mean_after", ".mean_before")),
    ("breaks: a break the answer does not have",
     edited(good["breaks"], len(good["breaks"].rows) - 1, f".{_last_break}.shift", f".{_last_break + 5}.shift")),
    ("breaks: the breaks of a request for another number of them",
     edited(good["breaks"], 0, ',3,"', ',4,"')),
    # the balance: a flow's usual read where its average belongs, the distillate balance in a crude sheet, a
    # difference taken the wrong way round or from another flow's rows
    ("a flow's usual given as its four-week average",
     edited(good["balance"], row_of(good["balance"], "production_4w"), '"production_4w"', '"production_usual"')),
    ("the distillate balance in the crude sheet",
     edited(good["balance"], row_of(good["balance"], "imports_4w"), '"crude"', '"distillate"')),
    ("stocks against the usual change, subtracted the wrong way round", edited(good["balance"], 2, "=B1-B2", "=B2-B1")),
    ("a flow against usual taken from another flow's rows", edited(good["balance"], 8, "=B7-B8", "=B4-B5")),
    ("the percent of the wrong base", edited(good["fact"], 3, "/ABS(B2)*100", "/ABS(B1)*100")),
    # The reported value wrong, not the formula: a percent to two decimals where the data gives six. This is what
    # the live model wrote on 19 Nov 2026. It must be reported, because the validator now copies the tool's
    # figure into the fact, and a rounded one reaching a sheet means that copy did not happen.
    ("a percent the model rounded to two decimals", fact_sheet(2)),
    # the window sheets
    ("a percentile counted from the top (at or above)", edited(good["percentile"], 1, '"<="', '">="')),
    # the server averages the share below and the share at or below; with ties in the window they differ
    ("ties counted once, not averaged", edited(good["percentile"], 1, '(COUNTIF(W,"<"&B1)+COUNTIF(W,"<="&B1)+1)/2', 'COUNTIF(W,"<="&B1)')),
    ("the highest of the window where the lowest belongs", edited(good["percentile"], 2, "MIN(W)", "MAX(W)")),
    ("a window that starts a month late", windowed(good["percentile"], days=30)),
    ("a history whose first value is taken a week late",
     edited(good["history"], 1, f'"{hist_first}"', f'"{(__import__("datetime").date.fromisoformat(hist_first) + __import__("datetime").timedelta(days=7))}"')),
    ("a history's change reversed", edited(good["history"], 2, "=B1-B2", "=B2-B1")),
    ("a history window a month short", windowed(good["history"], days=30)),
    ("the change on the week reversed", edited(good["positioning"], 5, "=B1-B5", "=B5-B1")),
    ("the net position ranked in the window of the longs", windowed(good["positioning"], series=good["positioning"].rows[1].formula.split('"')[1])),
    ("a window one report short", windowed(good["positioning"], days=7)),
]


# the scorecard: a row is found by its label, so the cases hold when the scorecard gains or loses a line
def labelled(sheet: excel.Sheet, start: str, nth: int = 0) -> int:
    return [i for i, r in enumerate(sheet.rows) if r.label.startswith(start)][nth]


card = good["scorecard"]
_brent_verdict = card.rows[labelled(card, "Brent curve: verdict")].formula
_lt = _brent_verdict.split("IF(", 2)[2].split(",")[0]            # the tight test, e.g. B10<B11
_prior = card.rows[labelled(card, "The same week of an earlier year")].formula.split('"')[3]
_week_later = str(__import__("datetime").date.fromisoformat(_prior) + __import__("datetime").timedelta(days=7))
_net = card.rows[labelled(card, "Net of the groups")].formula.split(",")[-2]      # the sum inside its guard: B26+B53+B61
_guard = _brent_verdict.split("IF(", 2)[1].rstrip(",")                           # COUNT(B10,B11,B12)=3
_cells = _guard[len("COUNT("):_guard.index(")")].split(",")
planted += [
    ("scorecard: a threshold moved past the figure it judges",
     edited(card, labelled(card, "Brent curve, threshold: reads tight when below"), "=-10", "=-20")),
    ("scorecard: the tight test of a line turned round", edited(card, labelled(card, "Brent curve: verdict"), _lt, _lt.replace("<", ">"))),
    ("scorecard: an earlier year's stocks read a week late",
     edited(card, labelled(card, "The same week of an earlier year"), f'"{_prior}")', f'"{_week_later}")')),
    ("scorecard: the usual change averaged over four years, not five", edited(card, labelled(card, "The usual change"), ")/5", ")/4")),
    ("scorecard: a group left out of the balance", edited(card, labelled(card, "Net of the groups"), _net, _net.rsplit("+", 1)[0])),
    ("scorecard: the server's figure typed in with another value",
     edited(card, labelled(card, "Cushing stocks, a z-score: the server's figure"), "=", "=-3+")),
    ("scorecard: the gap taken as a percent of the change, not of stocks",
     # (the latest stocks are the row just above "Four weekly reports before": its cell is B{that row's index})
     edited(card, labelled(card, "The gap:"), f"/B{labelled(card, 'Four weekly reports before')}*100",
            f"/B{labelled(card, 'Stocks over four weeks: the change') + 1}*100")),
    ("scorecard: the balance read from a net of zero", edited(card, labelled(card, "The balance"), "IF(B", "IF(0*B")),
    # Excel orders TRUE and FALSE above every number, so (B7=1)>0 is true there whatever B7 holds. The first
    # scorecard wrote that for a group with one server line; the check without Excel passed it. It must refuse it.
    ("scorecard: a true/false value compared with a number (Excel would always say true)",
     edited(card, labelled(card, "Fund positioning (sentiment, not counted): the group"), "+0)", ")")),
    # the rest of that family, from the review of 18 Dec 2026: a true/false value must not reach a comparison by
    # any road (a row of its own, a branch of an IF), == is not Excel, and a guard must count every cell its
    # formula reads (a threshold left out of it, emptied by a reader, would compare as 0 and give a verdict)
    ("scorecard: a row whose result is TRUE or FALSE", edited(card, labelled(card, "Brent curve: verdict"), _brent_verdict, "=" + _lt)),
    ("scorecard: a comparison written ==, which Excel does not know",
     edited(card, labelled(card, "Brent curve: verdict"), _lt, _lt.replace("<", "=="))),
    ("scorecard: a branch of an IF that is a comparison", edited(card, labelled(card, "Brent curve: verdict"), ",-1,0))", ",-1,1=1))")),
    ("scorecard: a guard that leaves out a threshold its formula reads",
     edited(card, labelled(card, "Brent curve: verdict"), _guard, f"COUNT({','.join(_cells[:-1])})={len(_cells) - 1}")),
    ("scorecard: a guard that counts fewer cells than it lists",
     edited(card, labelled(card, "Brent curve: verdict"), _guard, _guard[:_guard.rindex("=")] + f"={len(_cells) - 1}")),
]
# what the scorecard's own rules must give, whatever today's figures are: each verdict formula is put to values
# on both sides of its thresholds, without Excel, by typing the figure into the row the verdict reads
def with_figure(sheet: excel.Sheet, row: int, figure: float) -> excel.Sheet:
    copy = sheet.model_copy(deep=True)
    copy.rows[row].formula = f"={figure!r}"
    return copy


_cush = labelled(card, "Cushing stocks, a z-score: the server's figure")
_cush_verdict = labelled(card, "Cushing stocks: verdict")
_stocks_group = labelled(card, "US crude stocks: the group")
for figure, line_wants in ((-2.5, 1.0), (2.5, -1.0), (0.0, 0.0), (-2.0, 0.0), (2.0, 0.0)):
    got = excel.evaluate(with_figure(card, _cush, figure), source)
    if got[_cush_verdict] != line_wants:
        failures.append(f"scorecard rule: Cushing z of {figure} gives verdict {got[_cush_verdict]}, should be {line_wants}")
# two server signals of one group on opposite sides leave the group neutral; one fired decides it against the lines
_pctl, _pctl_verdict = labelled(card, "Crude stocks for the season, threshold: reads tight") - 1, labelled(card, "Crude stocks for the season: verdict")
for pctl, cushing, group_wants, why in ((5.0, 2.5, 0.0, "signals on both sides"), (5.0, 0.0, 1.0, "one tight signal"),
                                        (95.0, 0.0, -1.0, "one loose signal"), (50.0, 2.5, -1.0, "only Cushing full"),
                                        (50.0, 0.0, 0.0, "no signal fired and no majority of the lines")):
    trial = with_figure(with_figure(card, _cush, cushing), _pctl, pctl)
    got = excel.evaluate(trial, source)
    if got[_stocks_group] != group_wants:
        failures.append(f"scorecard rule: {why} (percentile {pctl}, Cushing z {cushing}) gives group {got[_stocks_group]}, should be {group_wants}")
# the record: rows are found by their labels, so the cases hold when the data gain an episode
rec = good["record"]
_gap_row = labelled(rec, "After one month: the median against the usual")
planted += [
    ("record: the usual change read where the median belongs",
     edited(rec, row_of(rec, "after_1m.median_change_pct"), '"after_1m.median_change_pct"', '"after_1m.usual_median_change_pct"')),
    ("record: one month's median given for one week",
     edited(rec, row_of(rec, "after_1w.median_change_pct"), '"after_1w.median_change_pct"', '"after_1m.median_change_pct"')),
    ("record: the record of another condition", edited(rec, row_of(rec, "episode_count"), '"distillate_undersupplied"', '"crude_undersupplied"')),
    ("record: the gap taken the other way round",
     edited(rec, _gap_row, f"B{_gap_row - 1}-B{_gap_row}", f"B{_gap_row}-B{_gap_row - 1}")),
    ("record: the gap off by less than a rounding step", edited(rec, _gap_row, f"=ROUND(B{_gap_row - 1}-B{_gap_row},2)", f"=B{_gap_row - 1}-B{_gap_row}+0.004")),
]
# What the sheet says beyond the check: it is the reading's own figures, and its date is the date the record is taken as of.
_reading = readings.compute(source, "record:distillate_undersupplied")
_cut = str(__import__("es_agent.record", fromlist=["x"]).cut_date(source, "distillate_undersupplied"))
if any(f'"{_cut}"' not in r.formula for r in rec.rows if excel._FN.match(r.formula)):
    failures.append("record: a row does not ask for the record as of the date it is taken as of")
if rec.rows[_gap_row].value != round(_reading.values["after_1m.median_change_pct"] - _reading.values["after_1m.usual_median_change_pct"], 2):
    failures.append("record: the gap is not the reading's median minus its usual")
if len(rec.rows) > 25 or not rec.title.startswith("ES.Record: "):
    failures.append(f"record: the sheet is not the short one ({len(rec.rows)} rows)")


# The structure of the two sheets, which the planted errors above do not pin (an independent review, 21 Dec 2026,
# dropped a flow from the balance and a stretch from the record, broke the dollar branch and swapped the labels,
# and every control stayed green): every figure of the reading is there, under its own name and words.
def fields(sheet):
    return [m[3] for r in sheet.rows if (m := excel._FN.match(r.formula))]


from es_agent import balance_core as _bc  # noqa: E402
from es_agent import record as _rec  # noqa: E402

for _product in ("crude", "distillate"):
    _r = readings.compute(source, f"balance:{_product}")
    _s = excel.for_reading(_r, source)[0]
    _flows = _bc.PRODUCTS[_product]["flows"]
    _want = ["stock_change_4w", "usual_stock_change_4w"] + [f"{n}_{k}" for n, _, _, _ in _flows for k in ("4w", "usual")]
    _diffs = ["=B1-B2"] + [f"=B{4 + 3 * i}-B{5 + 3 * i}" for i in range(len(_flows))]
    if fields(_s) != _want or [r.formula for r in _s.rows if not excel._FN.match(r.formula)] != _diffs or len(_s.rows) != 15:
        failures.append(f"balance {_product}: the sheet does not hold every flow's average and usual and the five differences: {fields(_s)}")
    for i, (_n, _, _, _words) in enumerate(_flows):
        _three = _s.rows[3 + 3 * i:6 + 3 * i]
        if not all(r.label.lower().startswith(_words) for r in _three) or [r.value for r in _three] != [
                _r.values[f"{_n}_4w"], _r.values[f"{_n}_usual"], _r.values[f"{_n}_vs_usual"]]:
            failures.append(f"balance {_product}: the rows of {_words} do not carry its own words and figures")
    if excel.problems(_s, source):
        failures.append(f"balance {_product}: the true sheet does not reproduce")
for _signal in ("distillate_undersupplied", "crude_undersupplied", "crack_extreme", "freight_extreme"):
    _r = readings.compute(source, f"record:{_signal}")
    _s = (excel.for_reading(_r, source) or [None])[0]
    if _s is None or excel.problems(_s, source):
        failures.append(f"record {_signal}: no sheet that reproduces")
        continue
    _stretches = [k for _, k, _ in _rec.HORIZONS if any(x.startswith(f"after_{k}.median_change") for x in _r.values)]
    _pct = any(k.endswith("median_change_pct") for k in _r.values)
    _way = "higher" if any(k.endswith("higher_share_pct") for k in _r.values) else "lower"
    _want = ["episode_count", "holds_now"]
    for k in _stretches:
        _want += [f"after_{k}.median_change{'_pct' if _pct else ''}", f"after_{k}.usual_median_change{'_pct' if _pct else ''}",
                  f"after_{k}.{_way}_share_pct", f"after_{k}.episode_count"]
    if fields(_s) != _want or len(_s.rows) != 2 + 5 * len(_stretches) or not _stretches:
        failures.append(f"record {_signal}: the sheet does not hold every stretch of the reading: {fields(_s)}")
    _labels = " | ".join(r.label for r in _s.rows)
    _unit, _other = ("percent", "dollars a barrel") if _pct else ("dollars a barrel", "percent")
    _medians = [r.label for r in _s.rows if (m := excel._FN.match(r.formula)) and ".median_change" in m[3]]
    if (not _medians or not all(f"the median change, {_unit} (" in x and f"the median change, {_other}" not in x for x in _medians)
            or f"ended {_way}" not in _labels or f"ended {'lower' if _way == 'higher' else 'higher'}" in _labels):
        failures.append(f"record {_signal}: the labels do not say the reading's unit and direction")
    if [r.value for r in _s.rows if excel._FN.match(r.formula)] != [_r.values[k] for k in _want]:
        failures.append(f"record {_signal}: a row does not carry the value of its own field")
# One request for a sheet's rows: every row of a function sheet sends the same request, and a record takes the server
# seconds. Asked once a row, a record's sheet of 18 fields was 18 computations before an answer could be shown.
_calls, _real = [], source.action
source.action = lambda name, request: (_calls.append(name), _real(name, request))[1]
try:
    for _name in ("record", "balance", "seasonal", "volatility", "breaks"):
        _calls.clear()
        excel.problems(good[_name], source)
        if len(_calls) != 1:
            failures.append(f"checking the {_name} sheet asked the server {len(_calls)} times: once is enough for all its rows")
finally:
    source.action = _real
# volatility and the breaks: every figure the sheet shows is the reading's, under its own path
_vol = engine.volatility(source, "PET.RWTC.D", 3, window=20)
if (fields(good["volatility"]) != ["current.rolling_vol", "current.garch_vol"] or len(good["volatility"].rows) != 4
        or [r.value for r in good["volatility"].rows] != [_vol.values[k] for k in ("current.rolling_vol", "current.garch_vol",
                                                                                 "current.rolling_vol_pct", "current.garch_vol_pct")]
        or not all("in percent" in r.label for r in good["volatility"].rows[2:]) or any("in percent" in r.label for r in good["volatility"].rows[:2])):
    failures.append(f"volatility: the sheet is not the two figures and each in percent: {fields(good['volatility'])}")
_brk = engine.breakpoints(source, "PET.RWTC.D", 3, n_bkps=3)
_shown = [_last_break - 2, _last_break - 1, _last_break]
_want = ["n_breakpoints"] + [f"breakpoints.{k}.{n}" for k in _shown for n in ("mean_before", "mean_after", "shift")]
if (fields(good["breaks"]) != _want or [r.value for r in good["breaks"].rows] != [_brk.values[k] for k in _want]
        or _last_break != int(_brk.values["n_breakpoints"]) or "(the latest)" not in good["breaks"].rows[-1].label
        or any("(the latest)" in r.label for r in good["breaks"].rows[:-3])):
    failures.append(f"breaks: the sheet is not the count and the latest three breaks of the reading: {fields(good['breaks'])}")
# with more breaks than the sheet shows, it is the LATEST three (the frozen request asks for three, so it cannot tell)
_many = _brk.model_copy(update={"values": {"n_breakpoints": 5.0, **{f"breakpoints.{k}.{n}": float(10 * k + i) for k in range(1, 6)
                                                                    for i, n in enumerate(("mean_before", "mean_after", "shift"))}}})
_five = excel._function_sheet(_many)
if (fields(_five) != ["n_breakpoints"] + [f"breakpoints.{k}.{n}" for k in (3, 4, 5) for n in ("mean_before", "mean_after", "shift")]
        or "Break 5 of 5 (the latest)" not in _five.rows[-1].label or "Break 3 of 5:" not in _five.rows[1].label):
    failures.append(f"breaks: of five breaks the sheet does not show the latest three: {fields(_five)}")
# a path is read as the add-in reads it: a top-level key first (a record's dotted names), lists from 1, nothing for
# a path the answer does not have
_doc = {"n": 2, "after_1m.median_change_pct": -1.82, "current": {"rolling_vol": 0.42}, "breakpoints": [{"shift": 1.5}, {"shift": -2.5}]}
if [excel._answer_field(_doc, f) for f in ("n", "after_1m.median_change_pct", "current.rolling_vol", "breakpoints.1.shift", "breakpoints.2.shift",
                                           "breakpoints.0.shift", "breakpoints.3.shift", "current.nothing", "current")] != [
        2, -1.82, 0.42, 1.5, -2.5, None, None, None, {"rolling_vol": 0.42}]:
    failures.append("a path into the server's answer is not read as the add-in reads it")
_versions = {"balance": "3.4.0", "record": "3.4.0", "volatility": "3.5.0", "breaks": "3.5.0", "seasonal": "3.3.0", "spread": "3.2.0",
             "curve": "3.2.0"}
if excel.addin_version([good["seasonal"], good["balance"], good["breaks"], good["spread"]]) != "3.5.0":
    failures.append("a workbook asks for the latest add-in any of its sheets needs")
for _name, _v in _versions.items():
    if excel.addin_version([good[_name]]) != _v:
        failures.append(f"a workbook with only the {_name} sheet should ask for add-in {_v}, not {excel.addin_version([good[_name]])}")
for what, sheet in planted:
    if not excel.problems(sheet, source):
        failures.append(f"NOT CAUGHT: {what}")


# A percent on a NEGATIVE base (23 Dec 2026). The frozen data holds no negative value at all, so nothing in the
# suite could see it: WTI managed money net went from -5,920 to -645, a rise of 5,275, and the Librarian said
# -89.10 percent, live. Here a made-up weekly net position stands beside the frozen data. The tool's change and
# the history reading must give the rise a positive percent, of the size of the base; each sheet must reproduce
# it; and the formula as it was (the base as it is, no ABS) must be reported.
class _WithNet:
    NET = "X.NET.W"

    def __init__(self, inner):
        import datetime
        self.inner = inner
        end = datetime.date.fromisoformat(inner.as_of)
        self.rows = sorted((end - datetime.timedelta(weeks=k), -645.0 - 5275.0 * min(k, 1) - 300.0 * max(k - 1, 0))
                           for k in range(80))

    def meta(self, sid):
        from es_agent.models import SeriesHit
        if sid != self.NET:
            return self.inner.meta(sid)
        return SeriesHit(series_id=sid, name="A net position", units="Contracts", frequency="W")

    def history(self, sid, start=None):
        if sid != self.NET:
            return self.inner.history(sid, start)
        return [(d, v) for d, v in self.rows if start is None or d >= start]

    def __getattr__(self, name):
        return getattr(self.inner, name)


_net = _WithNet(source)
_c = metrics.change_over(_net.meta(_net.NET), _net.history(_net.NET), 7)
_net_sheets = {
    "change": excel.for_fact(SeriesFact(series_id=_net.NET, name=_c.name, units=_c.units, latest_period=_c.latest_period,
                                        latest_value=_c.latest_value, lookback_days=7, base_period=_c.base_period,
                                        base_value=_c.base_value, change_abs=_c.change_abs, change_pct=_c.change_pct)),
    "history": one(excel.for_reading(engine.history(_net, _net.NET, 1), _net), add_in=False),
}
if (_c.base_value, _c.latest_value, _c.change_abs, round(_c.change_pct, 4)) != (-5920.0, -645.0, 5275.0, 89.1047):
    failures.append(f"a negative base: the tool's change is {_c.base_value} to {_c.latest_value}, {_c.change_abs}, {_c.change_pct} percent")
planted_net = []
for _what, _sheet in _net_sheets.items():
    if _sheet is None or excel.problems(_sheet, _net):
        failures.append(f"a negative base: the true {_what} sheet does not reproduce: {_sheet and excel.problems(_sheet, _net)}")
        continue
    _base, _move, _pct = _sheet.rows[1].value, _sheet.rows[2].value, _sheet.rows[3].value
    if not (_base < 0 < _move and _pct > 0 and abs(_pct - _move / -_base * 100) < 1e-4):
        failures.append(f"a negative base, the {_what} sheet: a rise of {_move} from {_base} is given as {_pct} percent")
    planted_net.append((f"a negative base, the {_what} sheet: the percent of the base as it is (ABS left out)",
                        edited(_sheet, 3, "/ABS(B2)*100", "/B2*100")))
    planted_net.append((f"a negative base, the {_what} sheet: the percent of the latest value's size",
                        edited(_sheet, 3, "/ABS(B2)*100", "/ABS(B1)*100")))
for what, sheet in planted_net:
    if not excel.problems(sheet, _net):
        failures.append(f"NOT CAUGHT: {what}")

# The workbook a reader downloads must say what the page shows: the same labels, formulas and values, tab by
# tab, in the same cells. Titles that Excel would refuse as tab names must come out legal and distinct.
GIVEN_AT = "19 November 2026, 16:00 UTC"
book = excel.workbook(list(good.values()), GIVEN_AT)
try:
    back = excel.read_back(book)
except Exception as e:  # a workbook read_back cannot read is a failure of the writer, not of this script
    back = None
    failures.append(f"the workbook cannot be read back: {type(e).__name__}: {e}"[:200])
want = [[(r.label, r.formula, r.value) for r in s.rows] for s in good.values()]
if back != want:
    failures.append("the workbook does not say what the sheets say")
if excel.workbook(list(good.values()), GIVEN_AT) != book:
    failures.append("the same sheets gave two different workbooks")
# The file is laid out for a person: a header, series and date in their own cells, the value formula reading
# them, number formats, a Check column. `read_back` above goes through the writer's own idea of the layout, so a
# writer that is wrong in a way read_back shares would pass it (the reviewer broke the writer fourteen ways and
# six passed: arithmetic left in the pasted form's column, a Check that always says "same", styles swapped).
# So what every cell must hold is written out HERE, from the sheets alone, and nothing below calls excel's helpers.
import datetime as _dt, io as _io, re as _re, zipfile as _zip
_CELL = _re.compile(r'<c r="([A-Z]+)(\d+)"(?: s="(\d+)")?((?: [a-zA-Z]+="[^"]*")*)>(.*?)</c>')
_FETCH = _re.compile(r'^=ES\.Value\("([^"]+)","(\d{4}-\d{2}-\d{2})"\)$')


# What Excel SHOWS for a cell's text: "_xHHHH_" in it is one character, the one with that code (ECMA-376,
# ST_Xstring). A text is compared as shown, so a writer that leaves a visitor's "_x0041_" as typed is seen to
# show "A", and its "_x0000_" a NUL.
_as_shown = lambda text: _re.sub(r"_x([0-9a-fA-F]{4})_", lambda m: chr(int(m[1], 16)), text)


def _cells(xml):
    """{(column, row): (style or None, kind, content)} of one worksheet. Kinds: 'text', 'formula', 'value';
    'stored' (a formula with its result beside it: "$C$1 = 46337"); 'stored text' (the same, a text result);
    'spill' (the one formula that fills other cells: "R4: formula"); 'odd' for any cell written another way, so
    that nothing in the file goes unseen."""
    un = lambda s: s.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    out = {}
    for col, row, style, attrs, body in _CELL.findall(xml):
        key, style = (col, int(row)), style or None      # no s= attribute: the default style
        spill = _re.fullmatch(r'<f t="array" ref="([A-Z]+\d+)">(.*?)</f>', body)
        both = _re.fullmatch(r"<f>(.*?)</f><v>(.*?)</v>", body)
        if spill:
            out[key] = (style, "spill" if attrs == ' cm="1"' else "odd", f"{spill[1]}: {un(spill[2])}")
        elif both:
            out[key] = (style, {"": "stored", ' t="str"': "stored text"}.get(attrs, "odd"), f"{un(both[1])} = {un(both[2])}")
        else:
            out[key] = (style, "odd", body[:60])
            for kind, pat in (("text", r"<is><t[^>]*>(.*?)</t></is>"), ("formula", r"<f>(.*?)</f>"), ("value", r"<v>(.*?)</v>")):
                m = _re.fullmatch(pat, body)
                if m and attrs == (' t="inlineStr"' if kind == "text" else ""):
                    out[key] = (style, kind, _as_shown(un(m[1])) if kind == "text" else un(m[1]))
    return out


def _col(n):
    """1 -> A, 27 -> AA."""
    s = ""
    while n:
        n, k = divmod(n - 1, 26)
        s = chr(65 + k) + s
    return s


# the label beside the first day of a window, in A2 of a tab whose statistics are taken over one
_WINDOW_LABEL = "Window from (the statistics below use every value from this date to the date in C1)"


def _notes(c, start):
    """The notes under a tab's rows, put back together: a note is written as consecutive lines in column A,
    notes are separated by an empty row. Also the longest line and any cell beside a line."""
    rows = sorted(r for (col, r) in c if col == "A" and r >= start)
    notes, lines, last = [], [], None
    for r in rows:
        if last is not None and r != last + 1 and lines:
            notes.append(" ".join(lines))
            lines = []
        lines.append(c[("A", r)][2] if c[("A", r)][1] == "text" else "")
        last = r
    if lines:
        notes.append(" ".join(lines))
    longest = max((len(c[("A", r)][2]) for r in rows), default=0)
    beside = sorted(k for k in c if k[1] in rows and k[0] in "BCDEFG")
    return notes, longest, beside


with _zip.ZipFile(_io.BytesIO(book)) as _z:
    _tabs = [_z.read(f"xl/worksheets/sheet{i}.xml").decode("utf-8") for i in range(1, len(good) + 1)]
    _styles = _z.read("xl/styles.xml").decode("utf-8") if "xl/styles.xml" in _z.namelist() else ""
    _book_xml = _z.read("xl/workbook.xml").decode("utf-8")
    _rels_xml = _z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
_codes = dict(_re.findall(r'<numFmt numFmtId="(\d+)" formatCode="([^"]*)"', _styles))
_xfs = _re.findall(r'<xf numFmtId="(\d+)" fontId="(\d+)" fillId="(\d+)" borderId="(\d+)"[^>]*xfId="0"[^>]*/>', _styles)      # cellXfs, in order
_shown = lambda style: _codes.get(_xfs[int(style)][0], "General") if style is not None and int(style) < len(_xfs) else "General"
_fonts = _re.findall(r"<font>(.*?)</font>", _styles)      # in order; a style names one by its number
_font = lambda style: _fonts[int(_xfs[int(style)][1])] if style is not None and int(style) < len(_xfs) and int(_xfs[int(style)][1]) < len(_fonts) else ""
_bold = lambda style: "<b/>" in _font(style)
# Blue: the text of a cell whose formula calls the add-in (the owner made one such cell blue in his own Excel,
# RGB 0,112,192, and asked for all of them, "to show where ES formulae exist"). Stated here: the Value cell of a
# row that fetches, the Value cell of an add-in function's row, and the one formula of the history table. No
# other cell: a calculated row, a label, a date, Reported and Check are plain Excel and stay black.
_blue = lambda style: 'rgb="FF0070C0"' in _font(style)
# The INPUT cell: the date at the top of a tab is the cell a reader changes, and it has the look of Excel's own
# "Input" cell style (the owner: "cell C1 is an input cell for dates ... format it as an input cell"): a filled
# cell (FFCC99), its text 3F3F76, a thin border on its four sides, still shown as a date. C1, and on a tab with
# a window C2, and no other cell.
_fills = _re.findall(r"<fill>(.*?)</fill>", _styles)
_borders = _re.findall(r"<border>(.*?)</border>", _styles)
_xf = lambda style: _xfs[int(style)] if style is not None and int(style) < len(_xfs) else ("0", "0", "0", "0")
_input = lambda style: ('patternType="solid"><fgColor rgb="FFFFCC99"/>' in (_fills[int(_xf(style)[2])] if int(_xf(style)[2]) < len(_fills) else "")
                        and 'rgb="FF3F3F76"' in _font(style) and not _bold(style)
                        and (_borders[int(_xf(style)[3])] if int(_xf(style)[3]) < len(_borders) else "").count('style="thin"><color rgb="FF7F7F7F"/>') == 4)
# Its DROPDOWN: the dates on which the tab's first series has a value, newest first, from a year before the date in
# C1 to a year after it (so a reader who has gone back can come forward). One formula in AZ4, far right of the
# history, under a bold label in AZ3: the first series as ES.Table gives it over those two years with a row a
# day, the days with a value kept, sorted newest first; written as Excel stores LET, FILTER and SORT (it was made
# by hand in the owner's Excel and the file read). C1's list is what that formula fills. A date that is not on
# the list can be typed: the rule has no error message. A tab that fetches nothing has none of this.
_DATES = ('AZ4: _xlfn.LET(_xlpm.t,_xll.ES.Table($S$3:$S$3,$C$1-365,$C$1+365,"#N/A","D"),'
          "_xlfn._xlws.SORT(_xlfn._xlws.FILTER(INDEX(_xlpm.t,0,1),ISNUMBER(INDEX(_xlpm.t,0,2))),,-1))")
_DROPDOWN = ('<dataValidations count="1"><dataValidation type="list" errorStyle="information" allowBlank="1" showInputMessage="1" '
             'promptTitle="The tab\'s date" prompt="Pick a date the first series has a value on, or type any date as 2026-12-18." '
             'sqref="C1"><formula1>_xlfn.ANCHORARRAY($AZ$4)</formula1></dataValidation></dataValidations>')
_INPUT_NOTE = ("The shaded cell at the top of a tab, C1, is the one to change. Its list offers the dates on which the tab's "
               "first series has a value, the newest first, from a year before the date in C1 to a year after it (they stand "
               "in column AZ); any other date can be typed. The list needs Excel 365 or Excel 2021.")
layout = []
# Where things are, stated here and not taken from the writer: the tab's date in C1 beside a label in A1, the
# header in row 3 (frozen), the sheet's rows from row 4.
# The words beside C1 count the rows that follow it, and the note under the rows says what does not move. Both
# are spelled out here: the reviewer rewrote the note to say ALL rows follow and the first control passed it.
_C1_NOTE = ("The Date in cell C1 belongs to the rows whose Date cell shows the same date: change C1 and those rows "
            "follow, with everything calculated from them. A row with another date keeps its own cell and does not "
            "move, so where a tab compares dates (a change over thirty days, the same week of earlier years) moving "
            "C1 alone changes what is compared. C1 must hold a date: emptied, the rows that follow it find no value and "
            "the history beside them jumps to the first year of the series.")
_HEAD, _FIRST = 3, 4
# the one line under a tab's rows, without a question in the file and with one
_POINTER = 'How to use this tab: see the tab "Read me", the last one.'
_POINTER_ASKED = 'The question this workbook answers, and how to use this tab: see the tab "Read me", the last one.'
_serial = lambda day: (_dt.date.fromisoformat(day) - _dt.date(1899, 12, 30)).days
for _t, (_xml, _sheet) in enumerate(zip(_tabs, good.values()), 1):
    c = _cells(_xml)
    where = f"tab {_t}"
    # the tab's date: the one most of its fetching rows use, the first of them on a tie
    days = [m[2] for m in (_FETCH.match(row.formula) for row in _sheet.rows) if m]
    shared = max(days, key=lambda d: (days.count(d), -days.index(d))) if days else None
    top = c.get(("C", 1), (None, "", ""))
    if shared is not None:
        _n, _k = len(days), days.count(shared)
        _label = ("Date: change this cell and the one fetched row follows" if _n == 1 else
                  f"Date: change this cell and all {_n} fetched rows follow" if _k == _n else
                  f"Date: change this cell and {_k} of {_n} fetched rows follow{'s' if _k == 1 else ''}; the other "
                  + ("one keeps its own date" if _n - _k == 1 else f"{_n - _k} keep their own dates"))
        if c.get(("A", 1), (None, "", ""))[1:] != ("text", _label) or not _bold(c.get(("A", 1), (None,))[0]):
            layout.append(f"{where}: A1 does not say, in bold, that {_k} of {_n} fetched rows follow C1")
        if top[1:] != ("value", str(_serial(shared))) or _shown(top[0]) != "yyyy-mm-dd":
            layout.append(f"{where}: C1 is not the tab's date {shared} as a real date shown yyyy-mm-dd")
        if not _input(top[0]):
            layout.append(f"{where}: C1 does not look like an input cell (filled FFCC99, text 3F3F76, a thin border)")
    # the dropdown of C1: on a tab that fetches, exactly as stated, after the grey rule and before the charts
    if (_xml.count("<dataValidation") != (2 if days else 0) or (bool(days) and _DROPDOWN not in _xml) or "showErrorMessage" in _xml
            or (bool(days) and not _xml.rindex("</conditionalFormatting>") < _xml.index(_DROPDOWN) < _xml.index("<drawing"))):
        layout.append(f"{where}: {'C1 should have the one dropdown, the list that AZ4 fills, with no error for a typed date' if days else 'a tab that fetches nothing has a dropdown'}")
    # Whole numbers are shown without decimals ("if they are all without decimal places, we can format as thousands
    # comma, zero dp"): a RULE over the Value and Reported cells of the rows, on every tab, that shows a row as
    # #,##0 when its Value and its Reported are both whole numbers. A rule and not a fixed format: the cells keep
    # #,##0.00 (checked row by row above), so a value with decimals is never shown without them after an edit.
    _rows_rule = (f'<conditionalFormatting sqref="D{_FIRST}:E{_FIRST + len(_sheet.rows) - 1}"><cfRule type="expression" dxfId="1" priority="2">'
                  f'<formula>AND(ISNUMBER($D{_FIRST}),ISNUMBER($E{_FIRST}),$D{_FIRST}=INT($D{_FIRST}),$E{_FIRST}=INT($E{_FIRST}))</formula>'
                  '</cfRule></conditionalFormatting>')
    if _rows_rule not in _xml or _xml.count("<conditionalFormatting ") != (2 if days else 1) or _xml.count("<cfRule ") != (3 if days else 1):
        layout.append(f"{where}: the rule that shows whole numbers without decimals is not over the rows' Value and Reported cells, or the tab has other rules")
    inputs = sorted(k for k, v in c.items() if _input(v[0]))
    if inputs != ([("C", 1)] + ([("C", 2)] if _sheet.window is not None else []) if days else []):
        layout.append(f"{where}: the cells that look like input cells are {inputs[:4]}")
    if [c.get((col, _HEAD), (None, "", ""))[2] for col in "ABCDEF"] != ["What", "Series", "Date", "Value", "Reported", "Check"]:
        layout.append(f"{where}: row {_HEAD} is not the header What | Series | Date | Value | Reported | Check")
    if not all(_bold(c.get((col, _HEAD), (None,))[0]) for col in "ABCDEF"):
        layout.append(f"{where}: the header is not bold")
    if f'<pane ySplit="{_HEAD}"' not in _xml or 'state="frozen"' not in _xml:
        layout.append(f"{where}: the rows down to the header are not frozen")
    for i, row in enumerate(_sheet.rows):
        r = _FIRST + i
        at = f"{where} row {r}"
        if c.get(("A", r), (None, "", ""))[1:] != ("text", row.label):
            layout.append(f"{at}: column A is not the row's label")
        value = c.get(("D", r), (None, "", ""))
        fetch = _FETCH.match(row.formula)
        if fetch:
            series_id, day = fetch.groups()
            if c.get(("B", r), (None, "", ""))[1:] != ("text", series_id):
                layout.append(f"{at}: column B is not the series ID {series_id}")
            # a row on the tab's date must REFER to C1, so that one edit moves it; a row on another date must
            # hold its own date, or an edit of C1 would move a row it should not
            date = c.get(("C", r), (None, "", ""))
            # (and it stores that date beside the reference, which is what Protected View shows)
            wanted = ("stored", f"$C$1 = {_serial(day)}") if day == shared else ("value", str(_serial(day)))
            if date[1:] != wanted or _shown(date[0]) != "yyyy-mm-dd":
                layout.append(f"{at}: the Date cell should be {wanted[1]} ({day}) shown yyyy-mm-dd, the file has {date[2]}")
            if value[1:] != ("formula", f"_xll.ES.Value(B{r},C{r})"):
                layout.append(f"{at}: Value does not fetch from this row's series and date cells: {value[2]}")
        elif excel._FN.match(row.formula):
            # an add-in function's row: its arguments are written into the formula, so in the file it is the same
            # formula with the prefix _xll. that the file format gives an add-in's function, and nothing else
            expected = _re.sub(r"\bES\.", "_xll.ES.", row.formula[1:])
            if value[1:] != ("formula", expected):
                layout.append(f"{at}: Value should be {expected[:80]}, the file has {value[2][:80]}")
            if ("B", r) in c or ("C", r) in c:
                layout.append(f"{at}: an add-in function's row has something in Series or Date")
        else:
            # the sheet's arithmetic names cells of the pasted form (formula in column B, first row 1); in the
            # file the same cells are column D, three rows down. No other column may be named.
            moved = row.formula.lstrip("=")
            if _sheet.window is not None:
                # W is the window series' column of the table, from row 4 to one row a day later up to the tab's
                # date. The table has #N/A on days without a value: COUNT and COUNTIF pass over them; MIN, MAX,
                # AVERAGE and STDEV.P must be AGGREGATE(5|4|1|8, 6, range), spelled _xlfn.AGGREGATE in a file
                # (without the prefix Excel 16 showed #NAME?).
                order = []
                for other in _sheet.rows:
                    m = _FETCH.match(other.formula)
                    if m and m[1] not in order:
                        order.append(m[1])
                # (the column of what R4 FILLS, R4# in Excel's notation, not a fixed range: the table grows when
                # the reader moves C2 back or C1 forward, and a fixed range then left the newest rows out)
                rng = f"INDEX(_xlfn.ANCHORARRAY($R${_FIRST}),0,{order.index(_sheet.window.series_id) + 2})"
                if _sheet.window.step_days:
                    # a window of one value a week (positioning): the table carries the last value forward, and
                    # the rank and the count take the rows whose date is C1 less a whole number of weeks and
                    # whose value is a number. Stated here on its own, not taken from the module.
                    _pick = f"(MOD($C$1-INDEX(_xlfn.ANCHORARRAY($R${_FIRST}),0,1),{_sheet.window.step_days})=0)*ISNUMBER({rng})"
                    moved = _re.sub(r'COUNTIF\(W,"(<=|<)"&(B\d+)\)', lambda m: f"SUMPRODUCT({_pick}*({rng}{m[1]}{m[2]}))", moved)
                    moved = moved.replace("COUNT(W)", f"SUMPRODUCT({_pick})")
                else:
                    for name, code in (("MIN", 5), ("MAX", 4), ("AVERAGE", 1), ("STDEV.P", 8)):
                        moved = moved.replace(f"{name}(W)", f"_xlfn.AGGREGATE({code},6,{rng})")
                    moved = moved.replace("COUNT(W)", f"COUNT({rng})").replace("COUNTIF(W,", f"COUNTIF({rng},")
                # a rank over the window must show nothing when the value it ranks is not a number: unguarded,
                # COUNTIF counts nothing and the cell shows 0.00, "the lowest of the window" (the reviewer moved
                # the date thirty days on and read exactly that)
                if "COUNTIF(W" in row.formula and not _re.fullmatch(r'=IF\(ISNUMBER\(B\d+\),.*,""\)', row.formula):
                    layout.append(f"{at}: a rank over the window with no guard for a value that is not a number")
                if "W" in _re.sub(r"[A-Za-z_.]+\(", "", moved).replace("ROUND", ""):
                    layout.append(f"{at}: a statistic over the window that this control cannot place: {row.formula}")
            moved = _re.sub(r"\bB(\d+)\b", lambda m: f"D{int(m[1]) + _FIRST - 1}", moved)
            named = {col for col, _ in _re.findall(r"\b([A-Z]{1,3})(\d+)\b", value[2])}
            if value[1:] != ("formula", moved) or named - {"D"}:
                layout.append(f"{at}: Value should be {moved}, the file has {value[2]}")
            if ("B", r) in c or ("C", r) in c:
                layout.append(f"{at}: a calculated row has something in Series or Date")
        if _shown(value[0]) != "#,##0.00":
            layout.append(f"{at}: Value is shown as {_shown(value[0])}, not #,##0.00")
        if _blue(value[0]) != bool(fetch or excel._FN.match(row.formula)) or _bold(value[0]):
            layout.append(f"{at}: Value should be {'blue: its formula calls the add-in' if fetch or excel._FN.match(row.formula) else 'black: it is plain Excel'}")
        reported = c.get(("E", r), (None, "", ""))
        if reported[1] != "value" or float(reported[2] or "nan") != row.value or _shown(reported[0]) != "#,##0.00":
            layout.append(f"{at}: Reported is not {row.value!r} shown as #,##0.00")
        # Check is the reader's verdict, so its formula is spelled out here: "same" within the larger of 0.00005
        # and one part in a million of Reported, otherwise Value minus Reported, and not rounded for display.
        verdict = (f'IF(ISNUMBER(D{r}),IF(ABS(D{r}-E{r})<=MAX(0.00005,0.000001*ABS(E{r})),"same",D{r}-E{r}),"")')
        check = c.get(("F", r), (None, "", ""))
        if check[1:] != ("formula", verdict) or _shown(check[0]) != "General":
            layout.append(f"{at}: Check is not the verdict formula in the General format: {check[2][:80]}")
    # nothing may sit between the top cell and the header, or in the header's own row beyond its six cells
    # (columns A to F; what stands right of them is the history, stated further down)
    # A sheet with a window uses row 2: A2 a label, C2 the first day of the window as a real date.
    above = {("A", 1), ("C", 1)} | {(col, _HEAD) for col in "ABCDEF"}
    if _sheet.window is not None:
        above |= {("A", 2), ("C", 2)}
        start = c.get(("C", 2), (None, "", ""))
        if (c.get(("A", 2), (None, "", ""))[1:] != ("text", _WINDOW_LABEL) or not _bold(c.get(("A", 2), (None,))[0])
                or start[1:] != ("value", str(_serial(str(_sheet.window.start)))) or _shown(start[0]) != "yyyy-mm-dd" or not _input(start[0])):
            layout.append(f"{where}: row 2 is not the window's start {_sheet.window.start}, labelled in bold, as a real date")
    stray = sorted(k for k in c if k[1] < _FIRST and len(k[0]) == 1 and k[0] <= "F" and k not in above)
    if stray:
        layout.append(f"{where}: unexpected cells above the rows: {stray[:4]}")
    # blue nowhere else: only a Value cell (checked row by row above) and the history's one formula in R4
    # blue nowhere else: the history's one formula in R4, and the one formula of the list of dates in AZ4
    blues = sorted(k for k, v in c.items() if _blue(v[0]) and k[0] != "D")
    if blues != ([("AZ", _FIRST), ("R", _FIRST)] if days else []):
        layout.append(f"{where}: the cells in blue outside the Value column should be {'R4 and AZ4' if days else 'none'}, the file has {blues[:4]}")
# What holds for the workbook as a whole. The reviewer's second set, written before it had read the control:
# tabs named in reverse (the tab called "U.S. Ending Stocks" held the crack rows), names attached to the wrong
# worksheet through workbook.xml, the 1904 calendar switched on (Date read 2030-11-07 beside the value of
# 2026-11-06 and Check said "same"), a Value column three characters wide (## in every cell), and the notes a
# reader depends on dropped or carrying another time.
_targets = dict(_re.findall(r'<Relationship Id="(rId\d+)"[^>]*Target="([^"]+)"', _rels_xml))
_named = _re.findall(r'<sheet name="([^"]*)" sheetId="\d+" r:id="(rId\d+)"/>', _book_xml)
_unx = lambda s: s.replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
for _t, _sheet in enumerate(good.values(), 1):
    # a tab's name is its sheet's title with the characters Excel forbids made spaces, cut to 31 (no repeats here)
    expected = _re.sub(r"[\[\]:*?/\\]", " ", _sheet.title).strip().strip("'")[:31].rstrip()
    name, rid = (_unx(_named[_t - 1][0]), _named[_t - 1][1]) if _t <= len(_named) else ("", "")
    if name != expected or _targets.get(rid) != f"worksheets/sheet{_t}.xml":
        layout.append(f"tab {_t}: named {name!r} on {_targets.get(rid)}, expected {expected!r} on worksheets/sheet{_t}.xml")
if _re.search(r'date1904="(1|true)"', _book_xml):
    layout.append("the workbook uses the 1904 calendar: every date would read four years and a day late")
# The file holds formulas and no cached results, so it asks Excel to calculate when it opens. Excel 16 does so
# anyway (the reviewer removed the flag and saw no difference), but the request is deliberate and stays.
if 'fullCalcOnLoad="1"' not in _book_xml:
    layout.append("the workbook does not ask Excel to calculate on opening")
for _t, (_xml, _sheet) in enumerate(zip(_tabs, good.values()), 1):
    widths = {}
    for lo, hi, w in _re.findall(r'<col min="(\d+)" max="(\d+)" width="([\d.]+)"', _xml):
        for col in range(int(lo), int(hi) + 1):
            widths[col] = float(w)
    if min(widths.get(4, 0), widths.get(5, 0)) < 12 or widths.get(3, 0) < 10:
        layout.append(f"tab {_t}: the Date, Value or Reported column is too narrow to show its values: {widths}")
    c = _cells(_xml)
    notes, _longest, _beside = _notes(c, _FIRST + len(_sheet.rows))
    # Under its rows a tab keeps ONE line, which sends the reader to the Read me tab. Until 26 Dec 2026 all nine
    # notes stood under every tab, about twenty lines, and the owner, opening the files, asked for them on
    # a tab of their own. The line must end before column G, or it runs under the charts; nothing may stand
    # beside it, or it is cut. This workbook was written without a question, so the line names none.
    if _longest > 130 or _beside:
        layout.append(f"tab {_t}: a note line of {_longest} characters, or cells beside the notes {_beside[:3]}: "
                      "the text would run under the charts or be cut")
    _at = ("A", _FIRST + len(_sheet.rows) + 1)
    if notes != [_POINTER] or c.get(_at, (None, "", ""))[1:] != ("text", _POINTER) or _bold(c[_at][0]):
        layout.append(f"tab {_t}: under the rows there should be one plain line, the pointer to the Read me tab, one "
                      f"row below them; the file has {len(notes)} notes: {[n[:70] for n in notes[:2]]}")
# ---- The history: a table from column R and charts in columns H to P. Stated here, from the sheets alone.
# On every tab that fetches: H1 a label; R3 "Date" and from S3 one cell per series of the tab, in the order the
# rows name them, each a REFERENCE to the Series cell of the first row naming it with the ID stored beside it;
# R4 the one formula, ES.Table over those header cells for the 365 days to C1 with "#N/A" for a day without a
# value and a row for EVERY day (frequency "D": on its own weekly grid ES.Table dropped a report dated on another
# weekday), stored as a dynamic array (so it fills the cells around it; stored plainly Excel shows one cell). No
# other cell right of column F: inside the table's range it would stop the formula filling (#SPILL!). One line
# chart per series, three at most, in columns H to P below the frozen rows and clear of each other, each reading
# the dates R4:R369, its own series column and its own header cell, with ONE value axis.
_HISTORY_LABEL_WINDOW = ("History: from the date in C2 to the date in C1, the window the statistics use. A chart for "
                         "each of the first three series; the table starts in column R")
_WINDOW_NOTE = ("To the right: this sheet's series from the date in C2 to the date in C1, as charts (the first three "
                "series) and as a table from column R, filled by the one formula in R4. The statistics in the rows are "
                "taken over that table: AGGREGATE(5,6,..), (4,6,..), (1,6,..) and (8,6,..) are MIN, MAX, AVERAGE and "
                "STDEV.P that skip the days with no value, which show #N/A in grey. Move C2 or C1 and the window, the "
                "statistics and the charts follow; do not type inside the table. C2 must hold a date: emptied, the "
                "window becomes the whole history of the series and the charts show only its first eleven years. Without "
                "the add-in the statistics read #REF! or 0, not #NAME?. This part needs Excel 365 or Excel 2021.")
_WINDOW_NOTE_WEEKLY = ("To the right: this sheet's series from the date in C2 to the date in C1, as charts (the first three "
                       "series) and as a table from column R, filled by the one formula in R4. A report is not published "
                       "every day: each row shows the last value reported by that day. The percentile and the count of "
                       "weeks take one row a week from that table, the row of the date in C1 and every seventh row above "
                       "it, so a week with two reports counts once: MOD(C1 - date, 7) = 0 picks those rows. Move C2 or C1 "
                       "and the window, the statistics and the charts follow; do not type inside the table. C2 must hold "
                       "a date. Without the add-in the statistics read #REF! or 0, not #NAME?. This part needs Excel 365 "
                       "or Excel 2021.")
_HISTORY_LABEL = ("History: the year to the date in C1. A chart for each of the first three series; "
                  "the table behind them starts in column R")
_HISTORY_NOTE = ("To the right: the history of this sheet's series over the year to the date in C1, as charts (the "
                 "first three series) and as a table from column R, filled by the one formula in R4. Both follow "
                 "C1 and the Series cells. The table has a row for every day; a day with no value shows #N/A in grey. Do not type inside it. "
                 "This part needs Excel 365 or Excel 2021.")
_HISTORY_NOTE_WEEKLY = ("To the right: the history of this sheet's series over the year to the date in C1, as charts (the "
                        "first three series) and as a table from column R, filled by the one formula in R4. Both follow "
                        "C1 and the Series cells. The table has a row for every week, on the weekday of the first report in it; "
                        "a report dated on another weekday is not shown. To see every day, write \"D\" for \"W\" at the end of the "
                        "formula in R4. Do not type inside the table. This part needs Excel 365 or Excel 2021.")
_BLUE_NOTE = ("A cell in blue holds a function of the EnergyScope add-in (ES.Value, ES.Table and the like): that is where "
              "the workbook fetches from the server. Every other cell is plain Excel.")
_num = lambda col: sum((ord(ch) - 64) * 26 ** i for i, ch in enumerate(reversed(col)))


with _zip.ZipFile(_io.BytesIO(book)) as _z:
    _parts = {n: _z.read(n).decode("utf-8") for n in _z.namelist()}
_types = _parts.get("[Content_Types].xml", "")
_meta = _parts.get("xl/metadata.xml", "")
if "XLDAPR" not in _meta or 'fDynamic="1"' not in _meta or '<rc t="1" v="0"/>' not in _meta:
    layout.append("no part declaring dynamic arrays (xl/metadata.xml): the history formula would show one cell")
if 'Target="metadata.xml"' not in _rels_xml or '"/xl/metadata.xml"' not in _types:
    layout.append("the dynamic-array part is not related to the workbook or has no content type")
if not _re.search(r'<dxfs count="2"><dxf><font><color rgb="FF(?!000000)[0-9A-F]{6}"/></font></dxf>'
                  r'<dxf><numFmt numFmtId="3" formatCode="#,##0"/></dxf></dxfs>', _styles):
    layout.append("no format to show the history's days without a value in grey, or none for whole numbers (#,##0, the second)")
_used = set()
for _t, (_xml, _sheet) in enumerate(zip(_tabs, good.values()), 1):
    c = _cells(_xml)
    where = f"tab {_t}"
    ids, first = [], {}
    for i, row in enumerate(_sheet.rows):
        m = _FETCH.match(row.formula)
        if m and m[1] not in first:
            first[m[1]] = _FIRST + i
            ids.append(m[1])
    right = {k: v for k, v in c.items() if _num(k[0]) > 6}
    if not ids:
        if right or "<drawing" in _xml:
            layout.append(f"{where}: fetches nothing and has a history")
        continue
    last = _col(18 + len(ids))
    # with a window the table runs from C2 to C1 and reaches one row a day down from row 4; otherwise a year, to 369
    _days = [m[2] for m in (_FETCH.match(row.formula) for row in _sheet.rows) if m]
    _top = max(_days, key=lambda d: (_days.count(d), -_days.index(d)))
    _from = "$C$2" if _sheet.window is not None else "$C$1-365"
    # charts and the grey rule cannot follow the table, so on a window tab they reach eleven years down
    _end = _FIRST + (366 * 11 if _sheet.window is not None else 365)
    stated = {("H", 1): ("text", _HISTORY_LABEL_WINDOW if _sheet.window is not None else _HISTORY_LABEL, True, None),
              ("R", _HEAD): ("text", "Date", True, None),
              # a window of one value a week reads a table in which every day shows the last value reported
              # a row for every day ("D"), or on a tab marked weekly (no window, every report of its year on one
              # weekday) a row a week ("W")
              ("R", _FIRST): ("spill", f'R{_FIRST}: _xll.ES.Table(S{_HEAD}:{last}{_HEAD},{_from},$C$1,'
                                       f'"{"ffill" if _sheet.window is not None and _sheet.window.step_days else "#N/A"}",'
                                       f'"{"W" if _sheet.weekly and _sheet.window is None else "D"}")', False, "yyyy-mm-dd")}
    # the list of dates for C1's dropdown: a bold label and the one formula, far right of the history
    stated[("AZ", _HEAD)] = ("text", "Dates to choose from", True, None)
    stated[("AZ", _FIRST)] = ("spill", _DATES, False, "yyyy-mm-dd")
    for k, sid in enumerate(ids):
        # never empty, never a number: an emptied Series cell must reach ES.Table as a name it does not know,
        # which keeps the column's place (a number is skipped, an empty text at either end is trimmed, and the
        # columns to the right would sit under the wrong headers and chart titles)
        stated[(_col(19 + k), _HEAD)] = ("stored text", f'IF(B{first[sid]}="","(empty)",B{first[sid]}&"") = {sid}', True, None)
    for key, (kind, content, bold, shown) in stated.items():
        got = c.get(key, (None, "nothing", ""))
        if got[1:] != (kind, content) or (bold and not _bold(got[0])) or (shown and _shown(got[0]) != shown):
            layout.append(f"{where}: {key[0]}{key[1]} should be {kind} {content[:70]}, the file has {got[1]} {got[2][:70]}")
    extra = sorted(set(right) - set(stated))
    if extra:
        layout.append(f"{where}: cells right of the rows that the history does not own; inside the table they stop it filling: {extra[:4]}")
    cols = {}
    for lo, hi, w, st in _re.findall(r'<col min="(\d+)" max="(\d+)" width="([\d.]+)"(?: style="(\d+)")?', _xml):
        for n in range(int(lo), int(hi) + 1):
            cols[n] = (float(w), st or None)
    if cols.get(18, (0, None))[0] < 10 or _shown(cols.get(18, (0, None))[1]) != "yyyy-mm-dd":
        layout.append(f"{where}: column R would not show the history's dates as yyyy-mm-dd")
    if cols.get(52, (0, None))[0] < 12 or _shown(cols.get(52, (0, None))[1]) != "yyyy-mm-dd":
        layout.append(f"{where}: column AZ would not show the dates to choose from as yyyy-mm-dd")
    # a series column must hold its ID in bold (the header) and a value like 1,234,567.89
    if any(cols.get(19 + k, (0, None))[0] < max(14, len(sid) + 4) or _shown(cols.get(19 + k, (0, None))[1]) != "#,##0.00"
           for k, sid in enumerate(ids)):
        layout.append(f"{where}: a series column of the history is too narrow for its ID or not shown as #,##0.00")
    # two rules over the history's series columns: a day without a value in grey, and a column in which every
    # number is whole shown without decimals (the column is judged as a whole: one price with cents and it keeps
    # two decimals in every row; an error or an empty cell does not count)
    _whole = (f"SUMPRODUCT(--ISNUMBER(S${_FIRST}:S${_end}),--(IFERROR(S${_FIRST}:S${_end}-INT(S${_FIRST}:S${_end}),0)&lt;&gt;0))=0")
    if (f'<conditionalFormatting sqref="S{_FIRST}:{last}{_end}"><cfRule type="containsErrors" dxfId="0" priority="1">'
            f'<formula>ISERROR(S{_FIRST})</formula></cfRule><cfRule type="expression" dxfId="1" priority="3"><formula>{_whole}</formula>'
            '</cfRule></conditionalFormatting>') not in _xml:
        layout.append(f"{where}: over S{_FIRST}:{last}{_end} the history should show a day without a value in grey and a column of whole numbers without decimals")
    # the note on the history stands on the Read me tab, for the tabs of its kind: see _read_me below
    # the charts
    name = _unx(_named[_t - 1][0]) if _t <= len(_named) else ""
    q = "'" + name.replace("'", "''") + "'"
    target = _re.search(r'<Relationship Id="rId1" Type="[^"]*/drawing" Target="\.\./drawings/(drawing\d+\.xml)"/>',
                        _parts.get(f"xl/worksheets/_rels/sheet{_t}.xml.rels", ""))
    if '<drawing r:id="rId1"/>' not in _xml or not target or f'"/xl/drawings/{target[1]}"' not in _types:
        layout.append(f"{where}: no drawing holds its charts")
        continue
    drawing = _parts.get("xl/drawings/" + target[1], "")
    charts = dict(_re.findall(r'<Relationship Id="(rId\d+)" Type="[^"]*/chart" Target="\.\./charts/(chart\d+\.xml)"/>',
                              _parts.get(f"xl/drawings/_rels/{target[1]}.rels", "")))
    anchors = sorted((int(r0), int(r1), int(c0), int(c1), rid) for c0, r0, c1, r1, rid in _re.findall(
        r'<xdr:from><xdr:col>(\d+)</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>(\d+)</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
        r'<xdr:to><xdr:col>(\d+)</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>(\d+)</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
        r'.*?r:id="(rId\d+)"', drawing))
    if len(anchors) != min(3, len(ids)) or drawing.count("<xdr:twoCellAnchor>") != len(anchors):
        layout.append(f"{where}: {drawing.count('<xdr:twoCellAnchor>')} charts for {len(ids)} series (one each, three at most)")
    floor = _FIRST - 1          # rows count from 0 here: the first row below the frozen ones
    for k, (r0, r1, c0, c1, rid) in enumerate(anchors):
        at = f"{where} chart {k + 1}"
        if c0 < 7 or c1 > 16 or c1 <= c0 or r0 < floor or r1 <= r0:
            layout.append(f"{at}: not in columns H to P below the frozen rows and clear of the chart above")
        floor = r1
        part = charts.get(rid, "")
        chart = _parts.get("xl/charts/" + part, "")
        if not chart or part in _used or f'"/xl/charts/{part}"' not in _types:
            layout.append(f"{at}: its chart part is missing, shared with another chart or has no content type")
            continue
        _used.add(part)
        col = _col(19 + k)
        reads = [_unx(f) for f in _re.findall(r"<c:f>(.*?)</c:f>", chart)]
        should = [f"{q}!${col}${_HEAD}", f"{q}!$R${_FIRST}:$R${_end}", f"{q}!${col}${_FIRST}:${col}${_end}"]
        if reads != should:
            layout.append(f"{at}: reads {reads}, should read {should}")
        # the value axis cannot follow a rule: whole above a thousand, as they are below ("0", "20", "0.5")
        if '<c:numFmt formatCode="[&gt;=1000]#,##0;[&lt;=-1000]#,##0;General" sourceLinked="0"/>' not in chart:
            layout.append(f"{at}: the value axis does not show its labels whole above a thousand and as they are below")
        if chart.count("<c:ser>") != 1 or chart.count("<c:valAx>") != 1 or chart.count("<c:dateAx>") != 1 or "<c:lineChart>" not in chart:
            layout.append(f"{at}: not one line on one date axis and one value axis")
        if '<c:dispBlanksAs val="span"/>' not in chart:
            layout.append(f"{at}: days without a value would break the line or draw it at zero")
        # the title is the automatic one, taken from the series' name, which is the header cell: a title typed
        # into the chart would not follow the Series cell (the reviewer's "Price" passed the first control)
        title = _re.search(r"<c:title>(.*?)</c:title>", chart)
        if not title or '<c:autoTitleDeleted val="0"/>' not in chart or "<c:tx>" in title[1] or "<a:t>" in title[1]:
            layout.append(f"{at}: no title, or one typed into the chart: nothing then says which series it is")
if not _tabs or not _styles:
    layout.append("the workbook has no worksheets or no styles")
failures += layout[:6]

# ---- The Read me tab: the notes once, the question, the tabs by their full titles. Stated here, from the sheets.
# The LAST tab, named "Read me", on the last worksheet file, so that every data tab keeps its place and the file
# opens on the first of them. Every cell a text in column A, written as an inline string: no formula, no value,
# no drawing (a visitor's question stands there, and a text that starts with = must stay a text). A bold line
# over each part, an empty row between paragraphs, no line over 130 characters unless it is one unbroken word.
# In this order:
#   "The Librarian: about this workbook"
#   "The question"                 only when the file was written with one: the question on one line of text, cleaned
#                                  (nothing XML refuses, one space for a run of spaces or line ends, 600 characters
#                                  at most), then "The Librarian answered it on <when>."
#   "The tabs of this workbook"    one entry a tab, in the tabs' order: its number counted from the left, a full
#                                  stop, and the sheet's WHOLE title (a tab's name is cut at 31 characters)
#   "How to use the tabs"          ten notes: all that stood under a tab but the one on the history, the one on
#                                  what a cell in blue is, and the one on the cell to change and its list
#   "The history beside the rows"  only when a tab fetches: for each KIND of history that some tab has (the year to
#                                  C1 with a row a day; the same with a row a week; a window; a window of one value
#                                  a week), the tabs of that kind by number
#                                  ("On tab 6.", "On tabs 1, 2 and 13.") and the kind's note, word for word. A kind
#                                  no tab has is not explained.
import textwrap as _wrap, xml.etree.ElementTree as _ET
_lines = lambda text: _wrap.wrap(text, 130, break_long_words=False, break_on_hyphens=False)
_one = lambda text: " ".join(text.split())
_tab_name = lambda title: _re.sub(r"[\[\]:*?/\\]", " ", title).strip().strip("'")[:31].rstrip()


def _read_me(data, sheets, names, asked, when, called="Read me"):
    """What is wrong with the Read me tab of the workbook `data`, written for `sheets` whose tabs are named `names`:
    `asked` is the question as the tab must show it (None: the file must hold none), `when` the time the answer
    was given, `called` the tab's own name. Also: every part of the file must be XML, and under each data tab's
    rows stands the one pointer line, naming the Read me tab by its name."""
    out = []
    with _zip.ZipFile(_io.BytesIO(data)) as z:
        parts = {n: z.read(n).decode("utf-8") for n in z.namelist()}
    for n, text in parts.items():
        try:
            _ET.fromstring(text)
        except _ET.ParseError as e:
            out.append(f"{n} is not XML, Excel would refuse the file: {e}")
    k = len(sheets) + 1
    files = [n for n in parts if _re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
    named = _re.findall(r'<sheet name="([^"]*)" sheetId="(\d+)" r:id="(rId\d+)"/>', parts.get("xl/workbook.xml", ""))
    targets = dict(_re.findall(r'<Relationship Id="(rId\d+)"[^>]*Target="([^"]+)"', parts.get("xl/_rels/workbook.xml.rels", "")))
    if sorted(files) != sorted(f"xl/worksheets/sheet{i}.xml" for i in range(1, k + 1)):
        out.append(f"{len(files)} worksheet files for {len(sheets)} sheets and the Read me tab")
    if ([_unx(n) for n, _, _ in named] != [*names, called] or len({i for _, i, _ in named}) != k
            or [targets.get(r) for _, _, r in named] != [f"worksheets/sheet{i}.xml" for i in range(1, k + 1)]):
        out.append(f"the tabs should be {[*names, called][-3:]} in that order, each on its own worksheet file, the "
                   f"Read me tab last; the file names {[_unx(n) for n, _, _ in named][-3:]}")
    if f'"/xl/worksheets/sheet{k}.xml"' not in parts.get("[Content_Types].xml", ""):
        out.append("the Read me tab's file has no content type: Excel would refuse the workbook")
    pointer = (_POINTER_ASKED if asked else _POINTER).replace('"Read me"', f'"{called}"')
    for t, sheet in enumerate(sheets, 1):
        c = _cells(parts.get(f"xl/worksheets/sheet{t}.xml", ""))
        if _notes(c, _FIRST + len(sheet.rows))[0] != [pointer]:
            out.append(f"tab {t}: the one line under the rows should be {pointer!r}, the file has "
                       f"{[n[:80] for n in _notes(c, _FIRST + len(sheet.rows))[0][:2]]}")
    xml = parts.get(f"xl/worksheets/sheet{k}.xml", "")
    c = _cells(xml)
    if ("<f" in xml or "<v>" in xml or "<drawing" in xml or "<hyperlink" in xml or xml.count("<c ") != len(c)
            or any(col != "A" or kind != "text" for (col, _r), (_s, kind, _text) in c.items())):
        out.append("the Read me tab holds something that is not a text in column A (a formula, a number, a drawing)")
    width = dict((int(lo), float(w)) for lo, hi, w in _re.findall(r'<col min="(\d+)" max="(\d+)" width="([\d.]+)"', xml))
    if width.get(1, 0) < 135:
        out.append(f"the Read me tab's column A is {width.get(1, 0)} wide: a line of 130 characters would not fit")
    # put back into parts: a bold line opens one; in it, lines on consecutive rows are one paragraph
    doc, last = [], None
    for r in sorted(r for (_c, r) in c):
        style, _kind, text = c[("A", r)]
        if _bold(style):
            doc.append([text, []])
        elif not doc:
            out.append(f"the Read me tab starts with a line that is not a bold heading: {text[:60]!r}")
            doc.append(["", [[text]]])
        elif last == r - 1 and doc[-1][1] and not _bold(c[("A", last)][0]):
            doc[-1][1][-1].append(text)
        else:
            doc[-1][1].append([text])
        if len(text) > 130 and " " in text:
            out.append(f"the Read me tab: a line of {len(text)} characters")
        last = r
    if sorted(r for (_c, r) in c)[:1] != [1]:
        out.append("the Read me tab does not start in its first row")
    kinds = [(note, [str(i) for i, s in enumerate(sheets, 1) if any(_FETCH.match(row.formula) for row in s.rows) and pick(s)])
             for note, pick in ((_HISTORY_NOTE, lambda s: s.window is None and not s.weekly),
                                (_HISTORY_NOTE_WEEKLY, lambda s: s.window is None and s.weekly),
                                (_WINDOW_NOTE, lambda s: s.window is not None and not s.window.step_days),
                                (_WINDOW_NOTE_WEEKLY, lambda s: s.window is not None and bool(s.window.step_days)))]
    heads = (["The Librarian: about this workbook"] + (["The question"] if asked else [])
             + ["The tabs of this workbook", "How to use the tabs"]
             + (["The history beside the rows"] if any(tabs for _, tabs in kinds) else []))
    if [h for h, _ in doc] != heads:
        out.append(f"the Read me tab's parts should be {heads}, the file has {[h for h, _ in doc]}")
        return out
    part = dict((h, [_one(" ".join(lines)) for lines in paragraphs]) for h, paragraphs in doc)
    # the question as its lines hold it, a single space between two lines and nothing put right: a run of spaces
    # or a line end kept in it must show
    question = [" ".join(lines) for lines in dict(doc).get("The question", [])]
    if part[heads[0]]:
        out.append(f"the Read me tab: text between its title and its first part: {part[heads[0]][0][:60]!r}")
    if asked and question != [asked, f"The Librarian answered it on {when}."]:
        out.append(f"the Read me tab should give the question as {asked[:70]!r} and then when it was answered ({when}); "
                   f"the file has {[x[:70] for x in question[:3]]}")
    if not asked and ("The question" in xml or "answered it on" in xml):
        out.append("the Read me tab speaks of a question in a file written without one")
    listed = [line for lines in dict(doc)["The tabs of this workbook"] for line in lines]
    should = [line for i, sheet in enumerate(sheets, 1) for line in _lines(f"{i}. {sheet.title}")]
    if listed != should:
        out.append(f"the Read me tab should list the tabs as {should[:2]} ..., the file has {listed[:2]} ...")
    use = part["How to use the tabs"]
    for needed, why in (("Protected View", "what to do when nothing calculates"), (when, "when the answer was given"),
                        (excel.addin_version(list(sheets)), "which add-in the formulas need"),
                        ("Refresh All", "how to make the values appear"), ("Reported stays what the answer said", "what Check shows after an edit"),
                        ("Write dates as 2026-11-17", "how to write a date"),
                        ("without decimals where they are whole numbers (a row whose Value and Reported are both whole; "
                         "a column of the history in which every number is whole)", "when a value is shown without decimals")):
        if sum(needed in n for n in use) != 1:
            out.append(f"the Read me tab: not exactly one note says {why} ({needed!r})")
    if _C1_NOTE not in use:
        out.append("the Read me tab: the note on C1 is not the one that says which rows follow and which do not move")
    if _BLUE_NOTE not in use:
        out.append("the Read me tab: no note says, word for word, what a cell in blue is")
    if _INPUT_NOTE not in use:
        out.append("the Read me tab: no note says, word for word, which cell to change and what its list offers")
    if len(use) != 10 or len(set(use)) != 10 or any(n in use for n in (_HISTORY_NOTE, _HISTORY_NOTE_WEEKLY, _WINDOW_NOTE, _WINDOW_NOTE_WEEKLY)):
        out.append(f"the Read me tab: {len(use)} notes on using the tabs, ten expected, each once, none of them on the history")
    told = part.get("The history beside the rows", [])
    due = [_one((f"On tab {tabs[0]}." if len(tabs) == 1 else "On tabs " + ", ".join(tabs[:-1]) + f" and {tabs[-1]}.") + " " + note)
           for note, tabs in kinds if tabs]
    if told != due:
        out.append(f"the Read me tab: the history should be explained as {[d[:60] for d in due]}, the file has {[d[:60] for d in told]}")
    # (the whole note, in the order of the rows: two of the notes begin with the same words)
    whole = _one(" ".join(c[("A", r)][2] for r in sorted(r for (_c, r) in c)))
    for note, tabs in kinds:
        if not tabs and _one(note) in whole:
            out.append(f"the Read me tab explains a kind of history no tab has: {note[-90:]!r}")
    return out


_sheets = list(good.values())
_names = [_tab_name(s.title) for s in _sheets]        # no repeats among these titles
readme = _read_me(book, _sheets, _names, None, GIVEN_AT)
# the four kinds of history must each be among the sheets, or the control above checks less than it says
if not all(any(any(_FETCH.match(r.formula) for r in s.rows) and pick(s) for s in _sheets)
           for pick in (lambda s: s.window is None and not s.weekly, lambda s: s.window is None and s.weekly,
                        lambda s: s.window is not None and not s.window.step_days,
                        lambda s: s.window is not None and bool(s.window.step_days))) or all(n == s.title for n, s in zip(_names, _sheets)):
    readme.append("the control's sheets no longer hold all four kinds of history, or no title longer than its tab name")
# ---- Which tab is weekly. `excel.weekly_history` reads the data: a tab's history has a row a week only when the
# tab has no window, every series it fetches is reported weekly, and every report of each in the year to the tab's
# date falls on that date's weekday. ES.Table's weekly grid keeps one weekday, and a report on another weekday
# would not be shown (the reason the table had a row for every day). Stated for the control's own sheets, and for
# a made-up source that the frozen data cannot give: one report on a Thursday in a year of Fridays.
for _name, _sheet in good.items():
    _due = _name == "fact_weekly"
    if excel.weekly_history(_sheet, source) != _due or _sheet.weekly != _due:
        readme.append(f"the {_name} sheet: a row a week should be {_due} (weekly_history says {excel.weekly_history(_sheet, source)}, the sheet says {_sheet.weekly})")
_wk = good["fact_weekly"]
_wk_days = sorted({_dt.date.fromisoformat(m[2]) for m in (_FETCH.match(r.formula) for r in _wk.rows) if m})
if len(_wk_days) != 2 or {d.weekday() for d in _wk_days} != {4}:
    readme.append(f"the weekly sheet no longer fetches on two Fridays: {_wk_days}")


class _Made:
    """A source of one series: its frequency and its reports, as given."""
    def __init__(self, frequency, days, fail=False):
        self.frequency, self.days, self.fail = frequency, days, fail

    def meta(self, series_id):
        import types
        return None if self.frequency is None else types.SimpleNamespace(frequency=self.frequency)

    def history(self, series_id, start=None):
        if self.fail:
            raise RuntimeError("the series cannot be read")
        return [(d, 1.0) for d in self.days if start is None or d >= start]


_top = _wk_days[-1]
_fridays = [_top - _dt.timedelta(days=7 * k) for k in range(60)]
_one_off = [d - _dt.timedelta(days=1) if k == 20 else d for k, d in enumerate(_fridays)]       # one report on a Thursday
_before = [d - _dt.timedelta(days=1) if k == 55 else d for k, d in enumerate(_fridays)]        # a Thursday, more than a year back
for _what, _made, _due in (("every report on a Friday", _Made("W", _fridays), True),
                           ("a four-week average, every report on a Friday", _Made("4", _fridays), True),
                           ("one report of the year on a Thursday", _Made("W", _one_off), False),
                           ("a Thursday report from before the year the table shows", _Made("W", _before), True),
                           ("a daily series", _Made("D", [_top - _dt.timedelta(days=k) for k in range(400)]), False),
                           ("a daily series whose reports all fall on Fridays", _Made("D", _fridays), False),
                           ("a monthly series", _Made("M", _fridays), False),
                           ("a series the source does not know", _Made(None, _fridays), False),
                           ("a series that cannot be read", _Made("W", _fridays, fail=True), False),
                           ("one report in the year", _Made("W", _fridays[:1]), False),
                           ("every report on a Thursday, the tab's date a Friday", _Made("W", [d - _dt.timedelta(days=1) for d in _fridays]), False)):
    if excel.weekly_history(_wk, _made) != _due:
        readme.append(f"weekly_history, {_what}: should be {_due}")
if excel.weekly_history(good["positioning"], _Made("W", _fridays)) or excel.weekly_history(good["seasonal"], _Made("W", _fridays)):
    readme.append("weekly_history: a tab with a window, or one that fetches nothing, is given a row a week")
# the sheets of an ANSWER are marked as they are made: the service calls excel.sheets and writes what it returns
from es_agent.models import DeskAnswer
_c = metrics.change_over(source.meta(WTI), source.history(WTI), 30)
_daily = SeriesFact(series_id=WTI, name=_c.name, units=_c.units, latest_period=_c.latest_period, latest_value=_c.latest_value,
                    lookback_days=30, base_period=_c.base_period, base_value=_c.base_value, change_abs=_c.change_abs,
                    change_pct=round(_c.change_pct, 6))
_made_sheets, _made_wrong = excel.sheets(DeskAnswer(facts=[weekly_fact(), _daily], summary="two facts"), source)
if _made_wrong or [s.weekly for s in _made_sheets] != [True, False]:
    readme.append(f"excel.sheets: of a weekly fact and a daily one the first alone has a row a week; it gave {[s.weekly for s in _made_sheets]} {_made_wrong[:1]}")
# and the formula itself: a row a week only without a window
if (not excel.history_formula(1, weekly=True).endswith('"#N/A","W")') or not excel.history_formula(1).endswith('"#N/A","D")')
        or not excel.history_formula(1, windowed=True, weekly=True).endswith('"#N/A","D")')
        or not excel.history_formula(1, windowed=True, carried=True, weekly=True).endswith('"ffill","D")')):
    readme.append("the history formula: a row a week belongs to a tab without a window, and to no other")
# With a question. It stands on the Read me tab as it was asked, the pointer under each tab names it, and nothing
# else in the file differs: the rows read back the same.
QUESTION = 'Are US gasoline stocks tight for the time of year, & is <anything> "forming"?'
asked_book = excel.workbook(_sheets, GIVEN_AT, QUESTION)
readme += [f"with a question: {x}" for x in _read_me(asked_book, _sheets, _names, QUESTION, GIVEN_AT)]
if excel.read_back(asked_book) != want or excel.workbook(_sheets, GIVEN_AT, QUESTION) != asked_book or asked_book == book:
    readme.append("with a question: the rows do not read back as the sheets, the same question gave two files, or the question changed nothing")
# What a visitor can type. Each must give a file that is XML in every part, with the question as text and cleaned
# as stated HERE (not by the writer's own cleaner): Excel refuses a file with a control character in it, and a
# question must never become a cell of its own, a formula or a second row.
_two = _sheets[:2]
_two_names = _names[:2]
_plain_two = excel.workbook(_two, GIVEN_AT)
for _raw, _shown in (
        ('</t></is></c><c r="B1"><f>1+1</f></c><row r="99">', None),
        ("=1+1", None), ("@SUM(1,2)", None), ("+cmd|' /C calc'!A0", None), ("-2+3", None),
        ("]]>&amp;&#x41;&lt;", None),
        ("a\x00b\x0bc\x1fd\x7f e\ud800f\ufffe", "a b c d e f"),
        ("\x01 why \x02", "why"),
        ("one\r\ntwo\tthree \u2028four\x0c five", "one two three four five"),
        ("  spaces   kept    single  ", "spaces kept single"),
        ("x" * 5000, "x" * 600),
        ("word " * 400, " ".join(["word"] * 120)),
        (" " * 300 + "y" * 700, "y" * 600),          # cleaned first, then cut: the spaces do not count against the 600
        ("oil \u77f3\u6cb9 \u00fcber \U0001f6e2", None),
        # what Excel would read as an escaped character must be shown as it was typed
        ("Why is _x0041_ shown", None), ("a_x000D_b and c_x000a_d", None), ("nul _x0000_ here", None),
        ("_x005F_x0041_", None), ("_x0041_x0042_x0043_", None), ("__x0041__", None),
        ("not one: _X0041_ _x41_ _x004g_ x0041_", None)):
    _shown = _raw if _shown is None else _shown
    try:
        _data = excel.workbook(_two, GIVEN_AT, _raw)
        _found = _read_me(_data, _two, _two_names, _shown, GIVEN_AT)
        if excel.read_back(_data) != want[:2] or excel.workbook(_two, GIVEN_AT, _raw) != _data:
            _found.append("the rows do not read back as the sheets, or the same question gave two files")
    except Exception as e:
        _found = [f"no workbook: {type(e).__name__}: {e}"[:160]]
    readme += [f"the question {_raw[:40]!r}: {x}" for x in _found[:2]]
# a question with nothing in it is no question: the file is the one written without
for _raw in (None, "", "   ", "\r\n\t", "\x00\x01", "\ud800"):
    try:
        if excel.workbook(_two, GIVEN_AT, _raw) != _plain_two:
            readme.append(f"the empty question {_raw!r} changed the workbook")
    except Exception as e:
        readme.append(f"the empty question {_raw!r}: no workbook: {type(e).__name__}: {e}"[:160])
# the same for a row's label, which reads back as it was given
_lab = _two[0].model_copy(deep=True)
_lab.rows[0].label = "A label with _x0041_, _x005F_x000D_ and _x0041_x0042_ in it"
_lab_book = excel.workbook([_lab], GIVEN_AT)
with _zip.ZipFile(_io.BytesIO(_lab_book)) as _z:
    _lab_cells = _cells(_z.read("xl/worksheets/sheet1.xml").decode("utf-8"))
if _lab_cells.get(("A", _FIRST), (None, "", ""))[2] != _lab.rows[0].label or excel.read_back(_lab_book)[0][0][0] != _lab.rows[0].label:
    readme.append(f"a label with _xHHHH_ in it is shown as {_lab_cells.get(('A', _FIRST), (None, '', ''))[2]!r} "
                  f"and read back as {excel.read_back(_lab_book)[0][0][0]!r}")
# a sheet whose own title is "Read me" keeps that name, and the Read me tab takes another, which the pointer names
_own = [_two[0].model_copy(update={"title": "Read me"}), _two[1]]
readme += [f"a sheet titled Read me: {x}" for x in
           _read_me(excel.workbook(_own, GIVEN_AT, QUESTION), _own, ["Read me", _two_names[1]], QUESTION, GIVEN_AT, called="Read me (3)")]
# and a workbook of sheets that fetch nothing has no part on the history
_calc = [s for s in _sheets if not any(_FETCH.match(r.formula) for r in s.rows)][:1]
if _calc:
    readme += [f"a workbook that fetches nothing: {x}" for x in
               _read_me(excel.workbook(_calc, GIVEN_AT), _calc, [_tab_name(_calc[0].title)], None, GIVEN_AT)]
else:
    readme.append("the control's sheets hold none that fetches nothing")
failures += readme[:8]
# Twelve tabs, so that a repeat falls at a two-digit position: the first version made a 32-character name there
# and Excel refused the file. Long titles, repeats in another case, characters Excel forbids, an empty title.
long = "U.S. Ending Stocks excluding SPR of Crude Oil, Weekly: latest against the same time of year"
tabs = excel._tab_names(["A (3)", "A", "A", "Brent/WTI: spread [futures]", "brent/wti: spread [futures]", "x" * 40, ""]
                        + [long] * 4 + ["x" * 27] * 4 + [long.upper()] * 100)
if (len({t.lower() for t in tabs}) != len(tabs) or any(len(t) > 31 or not t or set(t) & set("[]:*?/\\") for t in tabs)):
    failures.append(f"tab names Excel would refuse: {[t for t in tabs if len(t) > 31][:3]}")
missed = [f for f in failures if f.startswith("NOT CAUGHT")]
for line in failures:
    print(line)
print(f"excel control: {len(planted) + len(planted_net) - len(missed)} of {len(planted) + len(planted_net)} planted errors reported; "
      f"{len(good)} true sheets reproduce; the workbook "
      + ("reads back as the sheets, every cell is as the layout says and the Read me tab is as stated"
         if back == want and not layout and not readme else "DOES NOT match the sheets, the layout or the Read me tab")
      + f" ({len(book)} bytes)")
sys.exit(1 if failures else 0)
