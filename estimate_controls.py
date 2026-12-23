"""Control for a publisher's forecast tables: a period still running is called an estimate, and a table that runs
further than is shown says so.

    python estimate_controls.py        # exit 1 if any expectation below is not met

OPEC's monthly report and the IEA's hold quarters and years that have not ended, and run a year ahead. Values
dated after today are never shown (sources._clean). Two things followed that were wrong (23 Dec 2026, the adviser's
questions and the tester): a reading said "the latest period is 2026Q4" of a table that runs to 2027Q4, and, since
a quarter and a year are dated by their first day, ON 1 JANUARY the whole of the new year becomes "the latest" with
no new report, with nothing to say that it is a forecast.

The frozen data holds nothing after its own day, so the tables here are made up and stand beside it. The day is
set with LIBRARIAN_TODAY, as everywhere. No model, no lake, no cost.
"""
import datetime as dt
import os
import sys
import tempfile

import polars as pl

from es_agent import engine, prose, readings, sources
from es_agent.agent import code_caveats, fact_from_data, read_fact, shown_series
from es_agent.models import DeskAnswer, Reading, SeriesHit, Spread
from es_agent.periods import is_annual, period_end, period_label
from es_agent.sources import FixtureSource, FlightSource, ParquetLakeSource

D = dt.date
CALL, DEMAND, WORLD = "OPEC.T.CALL.Q", "IEA.T.DEMAND.A", "OPEC.T.WORLD.A"       # forecast tables
SURVEY, OUTPUT, STOCKS = "DALLASFED.T.INDEX.Q", "OPEC.T.OUTPUT.M", "PET.T.STOCKS.W"   # not forecast tables
OLD = "IEA.T.OLD.A"                                                              # a table that stopped in 2024
MANY = [f"OPEC.T.N{i}.A" for i in range(1, 6)]                                   # five annual tables of one shape
ENDS_Q, ENDS_A = "OPEC.T.ENDS.Q", "OPEC.T.ENDS.A"                                # tables that end with 2026Q4 and 2026


def quarters(first_year, last_year, base):
    return [(D(y, m, 1), base + (y - first_year) * 4 + (m - 1) // 3) for y in range(first_year, last_year + 1) for m in (1, 4, 7, 10)]


TABLES = {
    CALL: quarters(2025, 2027, 40.0),                                   # 2025Q1 = 40 ... 2026Q4 = 47, 2027Q1 = 48 ... 2027Q4 = 51
    DEMAND: [(D(y, 1, 1), 100.0 + (y - 2020)) for y in range(2020, 2028)],     # 2026 = 106, 2027 = 107
    WORLD: [(D(y, 1, 1), 200.0 + (y - 2020)) for y in range(2020, 2028)],
    SURVEY: quarters(2024, 2026, 10.0),                                 # a survey: its 2026Q4 is collected in December
    OUTPUT: [(D(2026, m, 1), 30.0 + m) for m in range(1, 12)],           # monthly, to November 2026
    STOCKS: [(D(2026, 12, 11) - dt.timedelta(weeks=k), 400.0 + k) for k in range(120, -1, -1)],
    OLD: [(D(y, 1, 1), 50.0 + y - 2015) for y in range(2015, 2025)],
    ENDS_Q: quarters(2025, 2026, 20.0),
    ENDS_A: [(D(y, 1, 1), 300.0 + (y - 2020)) for y in range(2020, 2027)],
}
TABLES.update({sid: [(D(y, 1, 1), 10.0 * i + (y - 2020)) for y in range(2020, 2028)] for i, sid in enumerate(MANY, 1)})

# The server's card for a series (the action "describe"), as it comes for a forecast table and for a plain series:
# the server does not stop at today, so the first one's "latest" is the forecast for 2027Q4.
CARDS = {
    CALL: {"identity": {"description": "The call.", "source": "OPEC"}, "provenance": {"publisher": "OPEC"}, "health": {"verdict": "ok"},
           "latest": {"period": "2027Q4", "value": 51.0, "previous": {"period": "2027Q3", "value": 50.0}, "change": 1.0, "change_pct": 2.0},
           "coverage": {"first": "2025Q1", "last": "2027Q4", "observations": 12, "gaps": 0},
           "stats": {"observations": 12, "max": {"value": 51.0}, "mean": 45.5, "percentile_of_latest": 95.8},
           "freshness": {"days_since_period_end": -373, "threshold_days": 270}, "usage": {}},
    STOCKS: {"identity": {"description": "Stocks.", "source": "EIA"}, "provenance": {"publisher": "EIA"}, "health": {"verdict": "ok"},
             "latest": {"period": "20261211", "value": 400.0, "previous": {"period": "20261204", "value": 401.0}, "change": -1.0, "change_pct": -0.249},
             "coverage": {"first": "20240823", "last": "20261211", "observations": 121, "gaps": 0},
             "stats": {"observations": 121, "max": {"value": 520.0}, "mean": 460.0, "percentile_of_latest": 0.8},
             "freshness": {"days_since_period_end": 12, "threshold_days": 14}, "usage": {}},
}


class WithTables:
    """The frozen data and the made-up tables above. `history` and `ahead` cut at today as every source does."""

    def __init__(self, inner):
        self.inner = inner

    def meta(self, sid):
        if sid not in TABLES:
            return self.inner.meta(sid)
        return SeriesHit(series_id=sid, name=f"A made-up series {sid}", units="mb/d", frequency=sid.rsplit(".", 1)[-1])

    def history(self, sid, start=None):
        return sources._clean(TABLES[sid], start) if sid in TABLES else self.inner.history(sid, start)

    def ahead(self, sid):
        return sources._later(TABLES[sid]) if sid in TABLES else self.inner.ahead(sid)

    def action(self, name, request):
        if name == "describe" and request.get("series_id") in CARDS:
            return CARDS[request["series_id"]]
        return self.inner.action(name, request)

    def __getattr__(self, name):
        return getattr(self.inner, name)


class NoAhead:
    """A stand-in source of the older kind, with no `ahead` at all."""

    def __init__(self, inner):
        self._inner = inner
        self.meta, self.history = inner.meta, inner.history


frozen = FixtureSource("fixtures/series.json")
src = WithTables(frozen)
pinned = os.environ.get("LIBRARIAN_TODAY")
extra = []


def on(day):
    os.environ["LIBRARIAN_TODAY"] = str(day)


def answer(*series, readings_=()):
    facts = [fact_from_data(read_fact(src, s, None)) for s in series]
    return DeskAnswer(facts=facts, spreads=[], cites=[r.key for r in readings_], readings=list(readings_), summary="", caveats=[])


def estimate_line(a):
    lines = [c for c in code_caveats(src, a) if c.startswith(readings.ESTIMATE)]
    assert len(lines) <= 1, lines
    return lines[0] if lines else ""


try:
    # ---- 23 December 2026: the quarter and the year are still running, and the tables run a year further ----------
    on(D(2026, 12, 23))
    extra.append(("values after today are still never shown: the call series ends with 2026Q4 = 47, four later quarters are read apart",
                  src.history(CALL)[-1] == (D(2026, 10, 1), 47.0) and [d for d, _ in src.ahead(CALL)] == [D(2027, 1, 1), D(2027, 4, 1), D(2027, 7, 1), D(2027, 10, 1)]
                  and read_fact(src, CALL, None).value == 47.0))
    extra.append(("a quarter still running, in a table that runs further: the caveat says both, in these words",
                  readings.estimates(src, [CALL]) == (
                      "Estimate, not a measurement: OPEC.T.CALL.Q: the latest period shown is 2026Q4, which has not ended, so its figure is the "
                      "publisher's estimate for the whole period, and a change to it is not growth that has happened; the table runs to 2027Q4, "
                      "and the later periods are forecasts that are not shown.")))
    extra.append(("a year still running: 2026, and the table runs to 2027; two tables of one shape share a sentence",
                  readings.estimates(src, [DEMAND, WORLD]) == (
                      "Estimate, not a measurement: IEA.T.DEMAND.A, OPEC.T.WORLD.A: the latest period shown is 2026, which has not ended, so its "
                      "figure is the publisher's estimate for the whole period, and a change to it is not growth that has happened; the table "
                      "runs to 2027, and the later periods are forecasts that are not shown.")))
    extra.append(("a survey's quarter, a monthly OPEC series, a weekly series and a table that stopped in 2024 get no such caveat",
                  readings.estimates(src, [SURVEY, OUTPUT, STOCKS, OLD]) == "" and not readings.is_forecast_table(SURVEY)
                  and not readings.is_forecast_table(OUTPUT) and readings.is_forecast_table(OLD)))
    extra.append(("an answer with a fact on the call series carries the caveat once, before what is not current and the next release",
                  estimate_line(answer(CALL)).startswith("Estimate, not a measurement: OPEC.T.CALL.Q: the latest period shown is 2026Q4")
                  and [c[:12] for c in code_caveats(src, answer(CALL, OLD))][:2] == ["Estimate, no", "Not current "]))
    typed = answer(CALL)
    typed.caveats = ["Estimate, not a measurement: the call is 999 and will rise.", "The table is OPEC's own."]
    extra.append(("the caveat's opening is one of code's: a line the model wrote with that opening is taken out, another line is kept",
                  readings.ESTIMATE in prose.CODE_CAVEATS and prose.clean_caveats(typed) == ["The table is OPEC's own."]))
    about = Reading(key="history:" + CALL + ":1", title="the call", period=D(2026, 10, 1), units="mb/d", series_ids=[CALL], values={"latest": 47.0})
    rules = Reading(key="signals", title="signals", period=D(2026, 12, 11), units="", series_ids=[STOCKS, CALL, DEMAND], values={"firing": 1.0})
    extra.append(("a reading about the table alone carries it; a reading that lists the table among the inputs of many rules does not",
                  shown_series(answer(readings_=[about])) == [CALL] and estimate_line(answer(readings_=[about])) != ""
                  and shown_series(answer(readings_=[rules])) == [] and estimate_line(answer(readings_=[rules])) == ""))
    spread = Spread(series_a=CALL, name_a="a", series_b=OUTPUT, name_b="b", units="mb/d", period=D(2026, 10, 1), value_a=47.0, value_b=41.0, spread=6.0)
    extra.append(("both sides of a spread are looked at", shown_series(DeskAnswer(facts=[], spreads=[spread], cites=[], readings=[], summary="", caveats=[])) == [CALL, OUTPUT]))
    extra.append(("a source that cannot say what lies ahead still gets the half it can know: the period has not ended",
                  sources.ahead(NoAhead(src), CALL) == [] and readings.estimates(NoAhead(src), [CALL]) == (
                      "Estimate, not a measurement: OPEC.T.CALL.Q: the latest period shown is 2026Q4, which has not ended, so its figure is the "
                      "publisher's estimate for the whole period, and a change to it is not growth that has happened.")))
    note = engine._reading("history", "", {}, "history:" + CALL + ":1", "the call", D(2026, 10, 1), "mb/d", [CALL], {"latest": 47.0}).note
    extra.append(("a quarterly reading's note says 'the latest period shown', never that it is the table's latest",
                  note == "Quarterly series: the latest period shown is 2026Q4."))
    extra.append(("the period a value is for: a quarter ends on its last day, a year on 31 December, and each is written as the data writes it",
                  period_end(CALL, D(2026, 10, 1)) == D(2026, 12, 31) and period_end(DEMAND, D(2027, 1, 1)) == D(2027, 12, 31)
                  and period_end(STOCKS, D(2026, 12, 11)) is None and period_label(CALL, D(2027, 1, 1)) == "2027Q1"
                  and period_label(DEMAND, D(2027, 1, 1)) == "2027" and is_annual(DEMAND) and not is_annual(CALL)))

    # ---- more series than a line names ---------------------------------------------------------------------------
    extra.append(("five tables of one shape: four are named and the fifth is counted, not dropped",
                  readings.estimates(src, MANY).startswith(
                      "Estimate, not a measurement: OPEC.T.N1.A, OPEC.T.N2.A, OPEC.T.N3.A, OPEC.T.N4.A and 1 more: the latest period shown is 2026, ")))
    four = readings.estimates(src, [CALL, DEMAND, ENDS_Q, ENDS_A, WORLD])
    extra.append(("four shapes: three sentences, and the series of the fourth are counted in a last one",
                  four.count("the latest period shown is") == 3 and four.endswith(". 1 more series of such tables not listed.")
                  and "OPEC.T.ENDS.Q: the latest period shown is 2026Q4, which has not ended" in four and "OPEC.T.ENDS.Q: the latest period shown is 2026Q4, which has not ended, so its figure is the publisher's estimate for the whole period, and a change to it is not growth that has happened." in four))

    # ---- the series card: the server's does not stop at today ------------------------------------------------------
    card = engine.describe(src, CALL)
    extra.append(("the card of a forecast table: the server's latest (2027Q4 = 51), its change, statistics and freshness are left out, the coverage stays",
                  sorted(card.values) == ["coverage.gaps", "coverage.observations"] and 51.0 not in card.values.values()))
    extra.append(("its period is the latest up to today, 2026Q4, and its note and its first sentence say what was left out and why",
                  card.period == D(2026, 10, 1) and card.note == "Quarterly series: the latest period shown is 2026Q4."
                  and card.context.startswith("The server's card runs to 2027Q4, a period after today: its latest value, its change, its statistics and "
                                              "its freshness take in the publisher's forecasts and are left out of this card.")))
    extra.append(("the caveat beside that card agrees with it: 2026Q4 is the latest shown, the table runs to 2027Q4",
                  "the latest period shown is 2026Q4" in estimate_line(answer(readings_=[card])) and "runs to 2027Q4" in estimate_line(answer(readings_=[card]))))
    plain = engine.describe(src, STOCKS)
    extra.append(("the card of a series that ends before today is as the server sent it",
                  plain.period == D(2026, 12, 11) and plain.values["latest.value"] == 400.0 and plain.values["stats.mean"] == 460.0
                  and plain.values["freshness.days_since_period_end"] == 12.0 and not plain.context.startswith("The server's card runs")))

    # ---- the history reading's note, which the model reads before it writes ---------------------------------------
    hist = engine.history(src, CALL, 1)
    extra.append(("a history of a forecast table says in its note that the table runs further; a survey's and a weekly series' do not",
                  hist.note == ("Quarterly series: the latest period shown is 2026Q4. first value 2026Q1. The table runs to 2027Q4: its periods "
                                "after today are the publisher's forecasts and are not in this reading")
                  and hist.values["latest"] == 47.0 and "runs to" not in engine.history(src, SURVEY, 1).note and "runs to" not in engine.history(src, STOCKS, 1).note))

    # ---- the sources that read real files and the real server -----------------------------------------------------
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(f"{root}/OPEC")
        pl.DataFrame({"series_id": [CALL, WORLD], "name": ["The call", "World demand"], "units": ["mb/d", "mb/d"], "f": ["Q", "A"]}).write_parquet(f"{root}/OPEC/series_meta.parquet")
        for year in (2025, 2026, 2027):
            rows = [(sid, f"{d.year}Q{(d.month - 1) // 3 + 1}" if sid == CALL else str(d.year), v)
                    for sid in (CALL, WORLD) for d, v in TABLES[sid] if d.year == year]
            os.makedirs(f"{root}/OPEC/year={year}")
            pl.DataFrame({"series_id": [r[0] for r in rows], "period": [r[1] for r in rows], "value": [r[2] for r in rows]}).write_parquet(f"{root}/OPEC/year={year}/data.parquet")
        lake = ParquetLakeSource(root=root, datasets=("OPEC",))
        on(D(2026, 12, 23))
        extra.append(("the lake source, on files: the call ends with 2026Q4 and four quarters lie ahead; the year 2027 lies ahead of the annual table",
                      lake.history(CALL)[-1] == (D(2026, 10, 1), 47.0) and [d for d, _ in lake.ahead(CALL)] == [D(2027, 1, 1), D(2027, 4, 1), D(2027, 7, 1), D(2027, 10, 1)]
                      and lake.ahead(WORLD) == [(D(2027, 1, 1), 207.0)] and lake.ahead("OPEC.T.NOT.THERE.Q") == []))
        extra.append(("and the caveat from the files is the one from the made-up source, word for word",
                      readings.estimates(lake, [CALL, WORLD]) == readings.estimates(src, [CALL, WORLD]) and "runs to 2027Q4" in readings.estimates(lake, [CALL])))
        on(D(2027, 1, 1))
        extra.append(("on 1 January, on files: 2027Q1 is shown, three quarters still lie ahead (this year's own file is read), the table still runs to 2027Q4",
                      lake.history(CALL)[-1] == (D(2027, 1, 1), 48.0) and [d for d, _ in lake.ahead(CALL)] == [D(2027, 4, 1), D(2027, 7, 1), D(2027, 10, 1)]
                      and "the latest period shown is 2027Q1, which has not ended" in readings.estimates(lake, [CALL]) and "runs to 2027Q4" in readings.estimates(lake, [CALL])
                      and lake.ahead(WORLD) == []))
    on(D(2026, 12, 23))

    class Client:                         # the EnergyScope client, as far as FlightSource.ahead uses it
        asked = []

        def get(self, series_id, start=None):
            Client.asked.append((series_id, start))
            rows = [(d, v) for d, v in TABLES[series_id] if start is None or d.isoformat() >= start]
            return pl.DataFrame({"series_id": [series_id] * len(rows), "period": [f"{d.year}Q{(d.month - 1) // 3 + 1}" for d, _ in rows], "value": [v for _, v in rows]})

    flight = object.__new__(FlightSource)
    flight._c = Client()
    extra.append(("the server source asks from tomorrow on and gives the four quarters ahead",
                  [d for d, _ in flight.ahead(CALL)] == [D(2027, 1, 1), D(2027, 4, 1), D(2027, 7, 1), D(2027, 10, 1)] and Client.asked == [(CALL, "2026-12-24")]))

    # ---- the last day of the year, and the first of the next ------------------------------------------------------
    on(D(2026, 12, 31))
    extra.append(("on 31 December the quarter and the year have still not ended", "2026Q4, which has not ended" in readings.estimates(src, [CALL])
                  and "2026, which has not ended" in readings.estimates(src, [DEMAND])))
    on(D(2027, 1, 1))
    demand, call = read_fact(src, DEMAND, None), read_fact(src, CALL, None)
    extra.append(("ON 1 JANUARY the new year and the new quarter become the latest shown, with no new report (107 and 48: forecasts)",
                  (demand.period, demand.value) == (D(2027, 1, 1), 107.0) and (call.period, call.value) == (D(2027, 1, 1), 48.0)))
    extra.append(("and the answer says so: 2027 has not ended, its figure is an estimate, a change to it is not growth that has happened",
                  estimate_line(answer(DEMAND)) == (
                      "Estimate, not a measurement: IEA.T.DEMAND.A: the latest period shown is 2027, which has not ended, so its figure is the "
                      "publisher's estimate for the whole period, and a change to it is not growth that has happened.")
                  and "the latest period shown is 2027Q1, which has not ended" in estimate_line(answer(CALL))
                  and "the table runs to 2027Q4" in estimate_line(answer(CALL))))
    year = read_fact(src, DEMAND, 365)
    extra.append(("a year's change on 1 January is 2027 against 2026, a forecast against an estimate, and it carries the caveat too",
                  (year.latest_period, year.base_period, year.change_abs) == (D(2027, 1, 1), D(2026, 1, 1), 1.0)
                  and estimate_line(DeskAnswer(facts=[fact_from_data(year)], spreads=[], cites=[], readings=[], summary="", caveats=[])) != ""))

    # ---- stated as an outcome: no day on which a running period of a forecast table is shown without the caveat -----
    silent, days, labels = [], 0, set()
    day = D(2026, 12, 20)
    while day <= D(2028, 1, 5):
        on(day)
        for sid in (CALL, DEMAND, WORLD):
            hist = src.history(sid)
            shown = hist[-1][0]
            line = readings.estimates(src, [sid])
            label = period_label(sid, shown)
            if period_end(sid, shown) >= day:
                labels.add(label)
                if f"the latest period shown is {label}, which has not ended" not in line:
                    silent.append((day, sid))
            elif "has not ended" in line:
                silent.append((day, sid, "said of a period that has ended"))
        days += 1
        day += dt.timedelta(days=1)
    extra.append((f"on each of {days} days from 20 Dec 2026 to 5 Jan 2028, a running quarter or year of a forecast table is named as not ended, and an ended one is not",
                  not silent and {"2026Q4", "2027Q1", "2027Q4", "2026", "2027"} <= labels))
    on(D(2028, 1, 5))
    extra.append(("when the table has run out (2028, nothing after 2027): the year 2027 has ended, nothing lies ahead, no caveat",
                  readings.estimates(src, [DEMAND]) == "" and read_fact(src, DEMAND, None).period == D(2027, 1, 1)))
    # A LIMIT, written down so that it is known (the tester, 23 Dec 2026): a table that ENDS with the year loses the
    # line on 1 January with no new report. Its 2026 figure is still the estimate of the December report.
    on(D(2026, 12, 31))
    before = readings.estimates(src, [ENDS_A, ENDS_Q])
    on(D(2027, 1, 1))
    extra.append(("LIMIT: a table that ends with 2026 is called an estimate on 31 December and carries no line on 1 January, with the same figure",
                  "2026, which has not ended" in before and "2026Q4, which has not ended" in before and readings.estimates(src, [ENDS_A, ENDS_Q]) == ""
                  and read_fact(src, ENDS_A, None).value == 306.0))
finally:
    if pinned is None:
        os.environ.pop("LIBRARIAN_TODAY", None)
    else:
        os.environ["LIBRARIAN_TODAY"] = pinned

bad = 0
for what, ok in extra:
    print("ok   " if ok else "WRONG", what)
    bad += not ok
print(f"{len(extra) - bad} of {len(extra)} as expected")
sys.exit(1 if bad else 0)
