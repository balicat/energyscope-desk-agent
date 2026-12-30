"""Control for the second look (es_agent/second_look.py) and the balance (es_agent/balance.py).

    python second_look_controls.py        # exit 1 if any expectation below is not met

No lake, no cost.

1. The balance on stand-in data with hand-worked answers, crude and distillate: each flow's four-week average, its
   usual for the same weeks of five earlier years (which differ from year to year and from week to week, so a usual
   taken from the wrong weeks or years shows), its difference from last year, what the difference from usual did to
   stocks, what the flows leave unexplained; the values, the table and the text, word for word. A reserve that is
   filling; a year-end date in week 53; and the cases where no balance is given.
2. The sentence check and a balance: false sentences an independent review got through the first draft are
   refused, true ones pass.
3. Which readings call for a second look, which looks, in what order and how many: the whole table, pinned.
4. What an answer owes (the plain function the validator uses).
5. The validator itself, where pydantic_ai is installed (CI and ms02): a model that answers without looking is sent
   back, takes the looks, and its answer cites them.

The first version of this control stayed green under 26 deliberate breakages (an independent review, 19 Dec 2026):
its earlier years were flat, distillate never ran, and nothing called the validator.
"""
from __future__ import annotations

import datetime as dt
import re
import sys

from es_agent import balance, clock, metrics, second_look
from es_agent.models import DeskAnswer, SeriesHit

FAILS: list[str] = []


def check(ok: bool, what: str, detail: str = "") -> None:
    print(("ok    " if ok else "FAIL  ") + what + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILS.append(what)


# ---- stand-in data ---------------------------------------------------------------------------------------------
END = dt.date(2026, 11, 13)   # a Friday, in ISO week 46


class Stub:
    def __init__(self, data):
        self._data = data

    def meta(self, sid):
        return SeriesHit(series_id=sid, name=sid, units="u", frequency="W") if sid in self._data else None

    def history(self, sid, start=None):
        return [(d, v) for d, v in self._data.get(sid, []) if start is None or d >= start]


def fridays(end: dt.date) -> list[dt.date]:
    return [end - dt.timedelta(days=7 * i) for i in range(53 * 6, -1, -1)]


def year_of(d: dt.date) -> int:
    return d.isocalendar()[0]


def week_of(d: dt.date) -> int:
    return d.isocalendar()[1]


def crude(end=END, imports_bump=10.0, runs_bump=5.0, exports_bump=0.0, extra=20.0, reserve_out=0.0):
    """Production that grows 10 a year (100 in 2020), imports that follow the week of the year (50 plus twice the
    week), runs of 120 and exports of 20; stocks that rise 10 a week and a reserve that does not move. In the last
    four weeks: imports, runs and exports higher by the bumps, the reserve drawn by `reserve_out` a day (filled, if
    negative), and stocks higher by what those flows and the year's production put in against usual, plus `extra`
    that the flows do not show."""
    days = fridays(end)
    last4 = days[-4:]
    prod = [(d, 100.0 + 10 * (year_of(d) - 2020)) for d in days]
    imports = [(d, 50.0 + 2 * week_of(d) + (imports_bump if d in last4 else 0.0)) for d in days]
    runs = [(d, 120.0 + (runs_bump if d in last4 else 0.0)) for d in days]
    exports = [(d, 20.0 + (exports_bump if d in last4 else 0.0)) for d in days]
    production_gap = (100.0 + 10 * (year_of(end) - 2020)) - sum(100.0 + 10 * (year_of(end) - k - 2020) for k in range(1, 6)) / 5
    put_in = (production_gap + imports_bump - runs_bump - exports_bump + reserve_out) * 28 + extra
    stocks, level, spr, held = [], 400000.0, [], 300000.0
    for d in days:
        level += 10.0 + (put_in / 4 if d in last4 else 0.0)
        held -= reserve_out * 7 if d in last4 else 0.0
        stocks.append((d, level))
        spr.append((d, held))
    return {"PET.WCESTUS1.W": stocks, "PET.WCSSTUS1.W": spr, "PET.WCRFPUS2.W": prod, "PET.WCEIMUS2.W": imports,
            "PET.WCRRIUS2.W": runs, "PET.WCREXUS2.W": exports}


def distillate():
    """Output 60, imports 5, demand 40, exports 10; in the last four weeks demand 45 and exports 12; stocks rise 10
    a week, less what the two took out."""
    days = fridays(END)
    last4 = days[-4:]
    stocks, level = [], 100000.0
    for d in days:
        level += 10.0 - ((5 + 2) * 28 / 4 if d in last4 else 0.0)
        stocks.append((d, level))
    flat = lambda usual, now: [(d, now if d in last4 else usual) for d in days]   # noqa: E731
    return {"PET.WDISTUS1.W": stocks, "PET.WDIRPUS2.W": flat(60.0, 60.0), "PET.WDIIMUS2.W": flat(5.0, 5.0),
            "PET.WDIUPUS2.W": flat(40.0, 45.0), "PET.WDIEXUS2.W": flat(10.0, 12.0)}


BALANCE_CORE_SHA256 = "5673718653b14455c7257ae86da2823bb1d3401c50d62d3a0dfb06ff45947962"   # with LF line ends


def figures(text: str) -> set[float]:
    """Every figure written in a text, its dates aside, without its sign."""
    return {float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", re.sub(r"\d{4}-\d\d-\d\d", " ", text))}


def answer(reading, summary: str) -> list[str]:
    a = DeskAnswer(facts=[], cites=[reading.key], readings=[reading], summary=summary, caveats=[])
    return metrics.untraceable_numbers(a) + metrics.direction_problems(a)


KBD, KB = "Thousand Barrels per Day", "Thousand Barrels"
clock_was = clock.today
try:
    # ---- 1. the balance ----------------------------------------------------------------------------------------
    clock.today = lambda: END + dt.timedelta(days=8)
    r, why = balance.explain(Stub(crude()), "crude")
    check(r is not None and why == "", "the stand-in data gives a crude balance", why)
    wk = week_of(END)
    imports_usual = 50 + 2 * (wk - 1.5)   # the mean of the four weeks' own values, the same in every year
    if r is not None:
        v = r.values
        check(v == {"stock_change_4w": 1040, "usual_stock_change_4w": 40, "swing_vs_usual": 1000, "window_weeks": 4, "usual_years": 5,
                    "production_4w": 160, "production_usual": 130, "production_vs_usual": 30,
                    "imports_4w": imports_usual + 10, "imports_usual": imports_usual, "imports_vs_usual": 10,
                    "refinery_runs_4w": 125, "refinery_runs_usual": 120, "refinery_runs_vs_usual": 5,
                    "exports_4w": 20, "exports_usual": 20, "exports_vs_usual": 0},
              "its values, all of them: production 160 against a five-year usual of 130 (110 to 150), imports 10 above the "
              "usual for those four weeks of the year, runs 5 above; no effect, no reserve figure and no remainder among them", str(v))
        check(r.value_units == {"stock_change_4w": KB, "usual_stock_change_4w": KB, "swing_vs_usual": KB,
                                **{f"{n}_{k}": KBD for n in ("production", "imports", "refinery_runs", "exports") for k in ("4w", "usual", "vs_usual")}},
              "stock figures in thousand barrels, every flow figure in thousand barrels a day", str(r.value_units))
        i_now, i_usual = f"{imports_usual + 10:,.0f}", f"{imports_usual:,.0f}"
        check(r.table == [
            ["Flow", "Average, four weeks", "Usual for those weeks", "Against usual", "Against the same weeks last year",
             "Effect on stocks over the four weeks, against usual"],
            ["Field production", "160", "130", "+30", "+10", "+840"],
            ["Imports", i_now, i_usual, "+10", "+10", "+280"],
            ["Refinery runs", "125", "120", "+5", "+5", "-140"],
            ["Exports", "20", "20", "0", "0", "0"],
            ["The strategic reserve, barrels released (a minus: taken in)", "0", "0", "0", "0", "0"],
            ["Not explained by these flows, against usual", "", "", "", "", "+20"],
            ["Stocks against the usual change", "", "", "", "", "+1,000"]],
            "the table, cell for cell: production is 30 above its usual but only 10 above last year", str(r.table))
        check(r.context == (
            "Over the four weeks to 2026-11-13, US commercial crude oil stocks rose 1,040 thousand barrels; in the same four "
            "weeks of the previous five years they rose 40 on average. That leaves stocks 1,000 thousand barrels above where "
            "the usual change would have put them. Against the usual for those weeks, largest effect on stocks first: field "
            "production ran 30 thousand barrels a day above usual (160 against 130; also above the same weeks last year, by "
            "less), which left more barrels in stocks than usual; imports ran 10 thousand barrels a day above usual "
            f"({i_now} against {i_usual}; also above the same weeks last year, by as much), which left more barrels in stocks "
            "than usual; refinery runs ran 5 thousand barrels a day above usual (125 against 120; also above the same weeks "
            "last year, by as much), which left fewer barrels in stocks than usual. Not explained by these flows: a remainder "
            "that left more barrels in stocks than usual (the change, against its own usual, in the crude EIA cannot account "
            "for). The table gives each effect in barrels, each flow against the same weeks last year, and the reserve's "
            "figures. A flow that has grown or shrunk over the years stands above or below its usual for that reason alone: "
            "the comparison with last year shows how much of the difference is that. This says which flows ran above or below "
            "usual and what that did to stocks. It does not say why a flow moved."), "the context, word for word", r.context)
        check(figures(r.context) <= {abs(x) for x in r.values.values()},
              "every figure in the text is one of the values: the sentence holds nothing the model may not quote (19 Dec 2026: "
              "the live model quoted the reserve's and last year's figures from it and was sent back)", str(figures(r.context)))
        seen = balance.for_model(r)
        check(seen.table == [["Flow", "Average, four weeks", "Usual for those weeks", "Against usual"],
                             ["Field production", "160", "130", "+30"], ["Imports", i_now, i_usual, "+10"],
                             ["Refinery runs", "125", "120", "+5"], ["Exports", "20", "20", "0"]]
              and figures(str(seen.table[1:])) <= {abs(x) for x in r.values.values()} and len(r.table) == 8 and len(r.table[0]) == 6
              and seen.model_dump(exclude={"table"}) == r.model_dump(exclude={"table"}),
              "the model is handed the flow rows and the columns that are values: no effect, no last-year figure, no reserve "
              "row; the reader's reading keeps the whole table and nothing else differs", str(seen.table))
        check("adjustment" not in r.context + r.note + str(r.table), "the remainder is not called EIA's adjustment: it is that figure against its own usual")
        # The EnergyScope server carries es_agent/balance_core.py byte for byte (flight/balance_core.py, action
        # `balance`, the add-in's ES.Balance) and pins the same hash in its own test. Change both or neither.
        import hashlib
        core = hashlib.sha256(open("es_agent/balance_core.py", "rb").read().replace(b"\r\n", b"\n")).hexdigest()
        check(core == BALANCE_CORE_SHA256, "balance_core.py is the file the server carries (its hash is pinned there too)", core)
        check(not re.search(r"\d", r.title + r.note), "no number in the title or the note")
        check(r.key == "balance:crude" and r.period == END and r.look_further == [], "its key and date; it asks for no further look")
        again = balance.balance(Stub(crude()), "crude")
        check(again is not None and again.model_dump() == r.model_dump(), "built again from the same data it is the same reading")

        # ---- 2. the sentence check and a balance ----------------------------------------------------------------
        for true in ("Stocks rose 1,040 thousand barrels against a usual rise of 40. Field production ran 30 thousand barrels a day above usual.",
                     "Imports ran 10 thousand barrels a day above usual and refinery runs 5 thousand barrels a day above usual.",
                     "Stocks ended 1,000 thousand barrels above where the usual change would have put them, over four weeks."):
            check(answer(r, true) == [], f"true: {true[:70]}", str(answer(r, true)))
        for false, why_not in (
                ("Imports ran 10 thousand barrels a day below usual.", "the wrong side of usual"),
                ("Field production ran 30 thousand barrels a day lower than usual.", "the wrong side, said with 'lower than'"),
                ("Field production ran 0.03 million barrels a day below usual.", "the wrong side, in million barrels"),
                ("Stocks fell 1,040 thousand barrels.", "the wrong direction of the stock change"),
                ("Field production left 840 thousand barrels more in stocks.", "an effect on stocks: in the table, not a figure to quote"),
                ("The flows do not account for 20 thousand barrels.", "the remainder: not a figure to quote"),
                ("Imports ran 15 thousand barrels a day above usual.", "a figure the balance does not hold"),
                ("Stocks could fall 4 next week.", "the four weeks of the window, written as a market figure"),
                ("Crude imports fell 4 and exports rose 5.", "the four weeks and the five years, written as changes"),
                ("Refinery runs have run above usual for 125 days.", "a flow written as a count of days")):
            check(answer(r, false) != [], f"false, refused ({why_not}): {false}")

    d, why = balance.explain(Stub(distillate()), "distillate")
    check(d is not None, "the stand-in data gives a distillate balance", why)
    if d is not None:
        check(d.values == {"stock_change_4w": -156, "usual_stock_change_4w": 40, "swing_vs_usual": -196, "window_weeks": 4, "usual_years": 5,
                           "production_4w": 60, "production_usual": 60, "production_vs_usual": 0, "imports_4w": 5, "imports_usual": 5,
                           "imports_vs_usual": 0, "demand_4w": 45, "demand_usual": 40, "demand_vs_usual": 5,
                           "exports_4w": 12, "exports_usual": 10, "exports_vs_usual": 2},
              "distillate: demand 5 above usual and exports 2 above took 196 out; stocks fell 156 against a usual rise of 40", str(d.values))
        check(d.table[1:] == [
            ["Demand (product supplied)", "45", "40", "+5", "+5", "-140"],
            ["Exports", "12", "10", "+2", "+2", "-56"],
            ["Refinery output", "60", "60", "0", "0", "0"],
            ["Imports", "5", "5", "0", "0", "0"],
            ["Not explained by these flows, against usual", "", "", "", "", "0"],
            ["Stocks against the usual change", "", "", "", "", "-196"]], "distillate: the table (no reserve line; more demand takes barrels out)", str(d.table[1:]))
        check(d.context == (
            "Over the four weeks to 2026-11-13, US distillate fuel oil stocks fell 156 thousand barrels; in the same four weeks "
            "of the previous five years they rose 40 on average. That leaves stocks 196 thousand barrels below where the usual "
            "change would have put them. Against the usual for those weeks, largest effect on stocks first: demand (product "
            "supplied) ran 5 thousand barrels a day above usual (45 against 40; also above the same weeks last year, by as "
            "much), which left fewer barrels in stocks than usual; exports ran 2 thousand barrels a day above usual (12 against "
            "10; also above the same weeks last year, by as much), which left fewer barrels in stocks than usual. Not explained "
            "by these flows: nothing (rounding: EIA works demand out from the other flows and the stock change, so a "
            "product's balance closes almost by construction). The table gives each effect in barrels and each flow against "
            "the same weeks last year. A flow that has grown or shrunk over the years stands above or below its usual for "
            "that reason alone: the comparison with last year shows how much of the difference is that. This says which "
            "flows ran above or below usual and what that did to stocks. It does not say why a flow moved."),
            "distillate: the text, word for word: stocks 'fell' beside a usual 'rose', a remainder of nothing with the product's "
            "own reason, and no reserve's figures promised in a table that has no reserve", d.context)
        check("reserve" not in d.context + str(d.table) and "and the reserve's figures." in r.context,
              "the reserve is named in the crude balance only")
        check(answer(d, "Demand ran 5 thousand barrels a day above usual and exports 2 above usual.") == []
              and answer(d, "Demand ran 5 thousand barrels a day below usual.") != [], "distillate: a small whole figure is held to its side too")

    earlier, _ = balance.explain(Stub(crude()), "crude", as_of=END - dt.timedelta(days=7))
    between, _ = balance.explain(Stub(crude()), "crude", as_of=END - dt.timedelta(days=3))
    check(earlier is not None and earlier.period == END - dt.timedelta(days=7) and between is not None and between.period == END - dt.timedelta(days=7)
          and r is not None and earlier.values["stock_change_4w"] != r.values["stock_change_4w"],
          "as_of gives the balance that stood then: the four reports to the last one on or before that day", str(earlier and earlier.period))
    filling = balance.balance(Stub(crude(imports_bump=0.0, runs_bump=0.0, extra=0.0, reserve_out=-30.0)), "crude")
    check(filling is not None and filling.table[1] == ["Field production", "160", "130", "+30", "+10", "+840"]
          and filling.table[2] == ["The strategic reserve, barrels released (a minus: taken in)", "-30", "0", "-30", "-30", "-840"]
          and "the strategic reserve took in more than its usual for those weeks, which left fewer barrels in commercial "
              "stocks than usual" in filling.context and figures(filling.context) <= {abs(x) for x in filling.values.values()}
          and not any("reserve" in k for k in filling.values) and filling.values["swing_vs_usual"] == 0,
          "a reserve that is filling: 'took in more', its figures in the table only, and none of it a value",
          str(filling.table[2]) + filling.context if filling else "None")
    drawn = balance.balance(Stub(crude(imports_bump=0.0, runs_bump=0.0, extra=0.0, reserve_out=30.0)), "crude")
    check(drawn is not None and "the strategic reserve released more than its usual for those weeks, which left more barrels in "
          "commercial stocks than usual" in drawn.context
          and ["The strategic reserve, barrels released (a minus: taken in)", "30", "0", "+30", "+30", "+840"] in drawn.table,
          "a reserve drawn by 30 a day: 'released more' in words, 840 more in commercial stocks in the table")
    check([balance._reserve(*x) for x in ((473, 97), (50, 97), (-30, -10), (-5, -10), (20, -10), (-20, 10), (0, 10), (0, -10))] == [
        "released more than its usual for those weeks", "released less than its usual for those weeks",
        "took in more than its usual for those weeks", "took in less than its usual for those weeks",
        "released barrels in weeks when it usually takes them in", "took barrels in during weeks when it usually releases them",
        "released less than its usual for those weeks", "took in less than its usual for those weeks"],
        "the reserve in words, each of the eight cases: more released or fewer taken in is more for commercial stocks")
    check([balance._last_year(*x) for x in ((30, 10), (30, 45), (30, 30), (30, -5), (-30, -10), (-30, 5), (30, 0))] == [
        "also above the same weeks last year, by less", "also above the same weeks last year, by more",
        "also above the same weeks last year, by as much", "but below the same weeks last year",
        "also below the same weeks last year, by less", "but above the same weeks last year", "the same as in those weeks last year"],
        "a flow against last year in words: the same side by less, by more or by as much, or the other side")
    sent = balance.balance(Stub(crude(exports_bump=5.0)), "crude")
    check(sent is not None and ["Exports", "25", "20", "+5", "+5", "-140"] in sent.table
          and "exports ran 5 thousand barrels a day above usual (25 against 20; also above the same weeks last year, by as much), "
              "which left fewer barrels in stocks than usual" in sent.context, "crude exports above usual take barrels out")
    fell = balance.balance(Stub(crude(imports_bump=-60.0, runs_bump=0.0, extra=0.0)), "crude")
    check(fell is not None and fell.values["stock_change_4w"] == -800 and "stocks fell 800 thousand barrels; in the same four weeks of the "
          "previous five years they rose 40 on average. That leaves stocks 840 thousand barrels below" in fell.context
          and fell.values["imports_vs_usual"] == -60, "stocks that fell beside a usual rise: each verb is its own figure's")

    year_end = dt.date(2027, 1, 1)   # a Friday in week 53 of 2026; none of the five years before has a week 53
    clock.today = lambda: year_end + dt.timedelta(days=8)
    y = balance.balance(Stub(crude(end=year_end)), "crude")
    check(week_of(year_end) == 53 and y is not None and y.values["production_usual"] == 130 and y.values["imports_usual"] == 50 + 2 * 50.5,
          "week 53: the last week of each earlier year stands in (its four weeks are weeks 49 to 52 of that year)",
          str({k: x for k, x in y.values.items() if "usual" in k}) if y else "None")
    clock.today = lambda: END + dt.timedelta(days=8)

    def without(data, day):
        return {k: [x for x in rows if x[0] != day] for k, rows in data.items()}

    for what, src, product, said in (
            ("an unknown product", Stub(crude()), "gasoline", "There is no balance for gasoline"),
            ("a series missing", Stub({k: x for k, x in crude().items() if k != "PET.WCREXUS2.W"}), "crude", "Too little data for PET.WCREXUS2.W"),
            ("one series a week behind", Stub({k: (x[:-1] if k == "PET.WCEIMUS2.W" else x) for k, x in crude().items()}), "crude",
             "do not share their latest date"),
            ("a weekly report missing two weeks ago", Stub(without(crude(), END - dt.timedelta(days=14))), "crude", "A weekly report is missing among the latest"),
            ("a weekly report missing in last year's weeks", Stub(without(crude(), END - dt.timedelta(days=364 + 14))), "crude", "no usual to compare with"),
            ("four earlier years, not five", Stub({k: x[-(53 * 4 + 20):] for k, x in crude().items()}), "crude", "no usual to compare with")):
        got, reason = balance.explain(src, product)
        check(got is None and said in reason, f"{what}: no balance, and the reason says so", reason)
finally:
    clock.today = clock_was


# ---- 3. which readings call for a second look -------------------------------------------------------------------
def reading(key: str, note: str = "", values: dict | None = None) -> dict:
    return {"key": key, "note": note, "values": values or {}, "look_further": []}


def keys(r) -> list[str]:
    return [look["key"] for look in second_look.looks(r)]


check({s: [look["key"] for look in looks] for s, looks in second_look.SIGNAL_LOOKS.items()} == {
    "crude_undersupplied": ["record:crude_undersupplied", "balance:crude"],
    "distillate_undersupplied": ["record:distillate_undersupplied", "balance:distillate"],
    "gasoline_undersupplied": ["record:gasoline_undersupplied"],
    "crude_oversupplied": ["balance:crude"], "distillate_oversupplied": ["balance:distillate"],
    "crack_extreme": ["record:crack_extreme"], "gasoline_crack_extreme": ["record:gasoline_crack_extreme"],
    "diesel_crack_extreme": ["record:diesel_crack_extreme"], "freight_extreme": ["record:freight_extreme"]},
    "the whole table: each signal, its looks, in order")
for signal, looks in second_look.SIGNAL_LOOKS.items():
    for look in looks:
        arg = next(iter(look["args"].values()))
        what = signal.split("_")[0]
        named = {"diesel": "distillate"}.get(what, what)
        ok = (look["tool"] == {"record": "get_record", "balance": "get_balance"}[look["key"].split(":")[0]] and look["key"].endswith(":" + arg)
              and not re.search(r"\d", look["why"].replace("3-2-1", "")))
        if look["tool"] == "get_balance":
            ok = ok and named in look["why"] and ("low for the season" in look["why"]) == signal.endswith("undersupplied") \
                and ("high for the season" in look["why"]) == signal.endswith("oversupplied")
        else:
            ok = ok and arg == signal and "the record of a stricter condition" in look["why"] and "whether it holds now" in look["why"] \
                and (named in look["why"].lower() or what in ("crack", "freight"))
        check(ok, f"{signal} -> {look['key']}: the right tool and argument, and a reason in words that names the right thing", look["why"])
check(keys(reading("seasonal:PET.WDISTUS1.W:5", "below the range")) == ["record:distillate_undersupplied", "balance:distillate"],
      "distillate stocks below their range: the record, then the balance")
check(keys(reading("seasonal:PET.WCESTUS1.W:5", "above the range")) == ["balance:crude"], "crude stocks above their range: the balance")
check(keys(reading("seasonal:PET.WGTSTUS1.W:5", "below the range")) == ["record:gasoline_undersupplied"], "gasoline stocks below: the record (no gasoline balance)")
check(keys(reading("seasonal:PET.WGTSTUS1.W:5", "above the range")) == [], "gasoline stocks above: nothing to look at")
check(keys(reading("seasonal:PET.WCESTUS1.W:5", "inside the range")) == [], "stocks inside their range: no signal, no look")
check(keys(reading("seasonal:NG.RNGWHHD.D:5", "below the range")) == [], "a series that is not one of the three stocks: no look")
sig = reading("signals:live", values={"refinery_strong.threshold": 92.0, "distillate_undersupplied.threshold": 20.0,
                                      "crack_extreme.threshold": 3.0, "freight_extreme.threshold": 3.0, "metric.cushing_z": -0.5})
check(keys(sig) == ["record:distillate_undersupplied", "balance:distillate"],
      "the server's signals: stocks first, at most two looks, and none for a signal that has no look (refinery_strong)")
check(keys(reading("signals:live", values={"crack_extreme.threshold": 3.0, "freight_extreme.threshold": 3.0})) == ["record:crack_extreme", "record:freight_extreme"],
      "a crack and freight at extremes: their two records")
check(keys(reading("signals:live", values={"gasoline_crack_extreme.threshold": 3.0})) == ["record:gasoline_crack_extreme"]
      and keys(reading("signals:live", values={"diesel_crack_extreme.threshold": 3.0})) == ["record:diesel_crack_extreme"]
      and keys(reading("signals:live", values={"distillate_oversupplied.threshold": 90.0})) == ["balance:distillate"],
      "each crack its own record; high distillate stocks the distillate balance")
check(keys(reading("signals:live", values={"refinery_strong.threshold": 92.0})) == [], "signals with no second look: none")


# The signals reading lists what fires in the whole market: a look from it is owed only when the question is about
# that signal's subject, or about the signals themselves ("Is it a mild winter for gas demand?" was sent to the
# distillate record and balance on the public site, 21 Dec 2026, and ran out of model requests).
def asked(r, question) -> list[str]:
    return [look["key"] for look in second_look.looks(r, question=question)]


_both = reading("signals:live", values={"distillate_undersupplied.threshold": 20.0, "freight_extreme.threshold": 3.0,
                                        "crude_undersupplied.threshold": 20.0})
_dist = ["record:distillate_undersupplied", "balance:distillate"]
check(asked(_both, "Is it a mild winter for gas demand?") == [], "a gas question that read the signals is sent to no look",
      str(asked(_both, "Is it a mild winter for gas demand?")))
check(asked(_both, "Is diesel tight in the US right now?") == _dist and asked(_both, "Are distillates short?") == _dist
      and asked(_both, "Is tanker freight high?") == ["record:freight_extreme"]
      and asked(_both, "Is crude short?") == ["record:crude_undersupplied", "balance:crude"],
      "a question about a signal's own subject gets that signal's looks and no other's", str(asked(_both, "Is diesel tight in the US right now?")))
check(asked(_both, "Which of the market signals and contradictions are firing right now?") == keys(_both)
      and asked(_both, "What is the regime?") == keys(_both) and asked(_both, None) == keys(_both) and len(keys(_both)) == second_look.MOST,
      "a question about the signals themselves, or no question (a control, a check), gets every look as before")
check(asked(_both, "Is diesel tight, and is freight high?") == ["record:distillate_undersupplied", "balance:distillate"],
      "two subjects in one question: the table's order and its limit of two looks still hold", str(asked(_both, "Is diesel tight, and is freight high?")))
# The tester's sentences (its review of the first form, 22 Dec 2026), with only distillate stocks low, as on that day.
_d_only = reading("signals:live", values={"distillate_undersupplied.threshold": 20.0})
_wide = ["How many heating degree days did the US have this week?", "Is gas heating demand weak this winter?",
         "Is it colder than normal, and what does it do to heating demand?", "Did the refinery fire matter for gas?"]
check(all(asked(_d_only, q) == [] for q in _wide), "the weather's heating and a refinery fire are not distillate stocks and not the signals: no look, 4 of 4",
      str([q for q in _wide if asked(_d_only, q)]))
_narrow = ["Which US inventories are tight?", "Are US fuel stocks low?", "Are product stocks tight going into winter?", "Are US petroleum stocks low?",
           "Is heating oil short?", "Are heating oil stocks low?", "Are diesel inventories tight?", "Are oil products tight?", "Which oil products are short?",
           "Are refined product stocks low?"]
check(all(asked(_d_only, q) == _dist for q in _narrow), "a question about stocks or oil products that names no other market, and heating oil in two words, get the distillate looks: 10 of 10",
      str([q for q in _narrow if asked(_d_only, q) != _dist]))
# "heating oil" and "oil products" are not crude: with crude and distillate both low they get distillate's looks, not crude's
check(asked(_both, "Is heating oil short?") == _dist and asked(_both, "Are oil products tight?") == _dist
      and asked(_both, "Is oil short?") == ["record:crude_undersupplied", "balance:crude"],
      "the oil of heating oil and of oil products is not counted for crude", str((asked(_both, "Is heating oil short?"), asked(_both, "Are oil products tight?"))))
# with only gasoline low, a question that names no market gets gasoline's look (every stock signal takes the general words)
_g_only = reading("signals:live", values={"gasoline_undersupplied.threshold": 20.0})
check(asked(_g_only, "Which US inventories are tight?") == ["record:gasoline_undersupplied"] == asked(_g_only, "Are oil products tight?")
      and asked(_g_only, "Are diesel inventories tight?") == [] and set(second_look.STOCK_SIGNALS) == {s for s in second_look.SIGNAL_LOOKS if s.endswith("supplied")},
      "the general words for stocks count for each of the five stock signals, gasoline's too", str(asked(_g_only, "Which US inventories are tight?")))
# ... but a question that names a market of its own means that market (the tester's second note): no distillate look
_own = ["Are US gas stocks high going into winter?", "Are energy stocks cheap against oil?", "How do US commercial crude stocks compare with the five-year average?",
        "Are refining margins good, and are gasoline stocks low?", "Are oil stocks low?", "Are coal stocks low at the power plants?", "Are oil shares cheap?"]
check(all(asked(_d_only, q) == [] for q in _own), "a stock question that names its own market (gas, crude, gasoline, oil, coal, shares) owes no distillate look: 7 of 7",
      str([q for q in _own if asked(_d_only, q)]))
check(asked(_both, "How do US commercial crude stocks compare with the five-year average?") == ["record:crude_undersupplied", "balance:crude"]
      and asked(_both, "Which US inventories are tight?") == ["record:crude_undersupplied", "balance:crude"] == keys(_both)
      and asked(_both, "Are gasoline stocks low?") == [],
      "with crude and distillate both low: a crude question gets crude's looks, a question naming no market the first in the table, a gasoline question neither",
      str((asked(_both, "How do US commercial crude stocks compare with the five-year average?"), asked(_both, "Which US inventories are tight?"))))
check(not second_look.asked_about("diesel_crack_extreme", "Are US fuel stocks low?") and second_look.asked_about("diesel_crack_extreme", "Is the heating oil crack wide?")
      and not second_look.asked_about("freight_extreme", "Which US inventories are tight?"),
      "the words for stocks count for the stock signals only")
_seasonal = reading("seasonal:PET.WDISTUS1.W:5", note="below the range of the previous five years")
# the scorecard's stand-in must have a line that FIRED (a verdict), or it owes no look and the check compares nothing
# with nothing: it did until the tester narrowed the scorecard too and saw this stay green (22 Dec 2026)
_evidence = reading("evidence:crude_tightness", values={"us_stocks_verdict": 1.0})
check(asked(_seasonal, "Is it a mild winter for gas demand?") == keys(_seasonal) != []
      and asked(_evidence, "Is it a mild winter for gas demand?") == keys(_evidence) != [],
      "a reading asked for on purpose (a stock against its season, the scorecard) keeps its looks whatever the question says",
      str((asked(_seasonal, "x"), keys(_seasonal), asked(_evidence, "x"), keys(_evidence))))
check(not second_look.asked_about("distillate_undersupplied", "Is gasoline short?") and second_look.asked_about("gasoline_crack_extreme", "Is gasoline short?")
      and second_look.asked_about("diesel_crack_extreme", "Are refiners making money?") and not second_look.asked_about("freight_extreme", "Are refiners making money?")
      and not second_look.asked_about("crude_undersupplied", "A signalling question about gas") and set(second_look.SIGNAL_SUBJECT) == set(second_look.SIGNAL_LOOKS),
      "what each signal is about, by whole words; every signal with a look has a subject")
ev = reading("evidence:crude_tightness", values={"us_stocks_verdict": 1.0, "crude_undersupplied.threshold": 20.0, "crude_oversupplied.threshold": 80.0,
                                                 "crack_verdict": 0.0, "crack_extreme.threshold": 3.0})
check(keys(ev) == ["record:crude_undersupplied", "balance:crude"], "the scorecard with low crude stocks: read from the line's verdict, not the thresholds")
check(keys(reading("evidence:crude_tightness", values={"us_stocks_verdict": -1.0})) == ["balance:crude"], "the scorecard with high crude stocks: the balance")
check(keys(reading("evidence:crude_tightness", values={"us_stocks_verdict": 0.0, "crude_undersupplied.threshold": 20.0})) == [], "a neutral line: no look")
check(all(keys(reading(k)) == [] for k in ("record:distillate_undersupplied", "balance:crude", "curve:brent", "crack:3-2-1")),
      "a record, a balance and readings with no signal ask for nothing: the second look does not chain")
try:
    from es_agent import record as record_module
    check({look["args"]["signal"] for looks in second_look.SIGNAL_LOOKS.values() for look in looks if look["tool"] == "get_record"}
          == set(record_module.SIGNALS), "the records the looks ask for are exactly the records the agent offers")
    check({look["args"]["product"] for looks in second_look.SIGNAL_LOOKS.values() for look in looks if look["tool"] == "get_balance"}
          == set(balance.PRODUCTS), "the balances the looks ask for are exactly the balances the agent offers")
except ImportError as e:
    check(False, "the looks against the tools", str(e))

# ---- 4. what an answer owes ----------------------------------------------------------------------------------------
asked = dict(reading("seasonal:PET.WDISTUS1.W:5", "below the range"))
asked["look_further"] = second_look.looks(asked)
not_made, not_told = second_look.owed([asked], set(), {}, ["seasonal:PET.WDISTUS1.W:5"])
check([x["key"] for x in not_made] == ["record:distillate_undersupplied", "balance:distillate"] and not_told == [],
      "an answer from a reading that fired, with no look made: both looks are owed")
not_made, not_told = second_look.owed([asked], {"record:distillate_undersupplied"}, {"record:distillate_undersupplied": 1}, ["seasonal:PET.WDISTUS1.W:5"])
check([x["key"] for x in not_made] == ["balance:distillate"], "one look made: the other is still owed")
both = {"record:distillate_undersupplied", "balance:distillate"}
not_made, not_told = second_look.owed([asked], both, {k: 1 for k in both}, ["seasonal:PET.WDISTUS1.W:5"])
check(not_made == [] and not_told == sorted(both), "both made and neither told: the answer must cite what it looked at")
not_made, not_told = second_look.owed([asked], both, {"balance:distillate": 1}, ["seasonal:PET.WDISTUS1.W:5", "balance:distillate"])
check(not_made == [] and not_told == [], "a look the data refused counts as made, and there is nothing of it to tell")
check(second_look.owed([reading("curve:brent")], set(), {}, ["curve:brent"]) == ([], []), "a reading with no signal owes nothing")
check(len(second_look.owed([asked, asked], set(), {}, [])[0]) == 2, "the same look asked twice is owed once")

# ---- 5. the validator, where the agent can be imported ------------------------------------------------------------
try:
    from es_agent.agent import Deps, agent
    from es_agent.scripted import scripted
    from es_agent.sources import FixtureSource
except ImportError as e:
    print(f"note  the validator's own run is skipped here ({e}); it runs in CI and on ms02")
else:
    src = FixtureSource("fixtures/series.json")
    clock.today = lambda: dt.date.fromisoformat(src.as_of)
    try:
        question, plan = "Are US distillate stocks low for this time of year?", [("get_seasonal", {"series_id": "PET.WDISTUS1.W", "years": 5})]
        lazy = Deps(source=src)
        out = agent.run_sync(question, deps=lazy, model=scripted(plan, looks=False)).output
        check(len(lazy.rejections) == 1 and lazy.rejections[0].startswith("A signal or a contradiction fired in a reading you cite.")
              and "get_record(signal='distillate_undersupplied')" in lazy.rejections[0] and "get_balance(product='distillate')" in lazy.rejections[0],
              "a model that answers from low distillate stocks without looking is sent back once, with the two calls to make",
              str(lazy.rejections)[:300])
        # the seasonal call is noted too since 30 Dec 2026: a storage level can owe one (second_look.season_look), so
        # the seasonal tool is among the tools a look can call, and every call to such a tool is noted by its key
        check(lazy.looked == {"seasonal:PET.WDISTUS1.W:5", "record:distillate_undersupplied", "balance:distillate"}
              and out.cites == ["seasonal:PET.WDISTUS1.W:5", "record:distillate_undersupplied", "balance:distillate"],
              "it then takes both looks, and its answer cites them", str(out.cites))
        keen = Deps(source=src)
        agent.run_sync(question, deps=keen, model=scripted(plan))
        check(keen.rejections == [] and keen.looked == lazy.looked, "a model that looks first is not sent back")
        off = Deps(source=src, enforce=False)
        free = agent.run_sync(question, deps=off, model=scripted(plan, looks=False)).output
        check(off.rejections == [] and free.cites == ["seasonal:PET.WDISTUS1.W:5"], "with the validator off the unlooked answer goes through: the rule is the validator's")

        # ---- 6. what the tools hand the model, and a fact the validator read (19 Dec 2026, after the gate's live run) --
        from types import SimpleNamespace

        from pydantic_ai import ModelRetry

        from es_agent.agent import get_balance, get_latest, get_volatility, grounded
        from es_agent.models import SeriesFact
        deps = Deps(source=src)
        ctx = SimpleNamespace(deps=deps, tool_call_id=None, prompt="How volatile has WTI been lately?")
        seen, kept = get_balance(ctx, "crude"), deps.readings.get("balance:crude")
        reserve = lambda t: any(row[0].startswith(balance.RESERVE_ROW) for row in t)   # noqa: E731
        check(kept is not None and len(seen.table[0]) == 4 and len(kept.table[0]) == 6 and reserve(kept.table) and not reserve(seen.table)
              and figures(str(seen.table[1:])) <= {abs(x) for x in kept.values.values()},
              "get_balance hands the model the flow rows and value columns; the reading kept for the page has the whole table")
        vol = get_volatility(ctx, "PET.RWTC.D")
        whole = deps.readings.get(vol.key)
        check(whole is not None and "latest.return" in whole.values and "return" in whole.context
              and "latest.return" not in vol.values and "return" not in vol.context
              and vol.values == {k: v for k, v in whole.values.items() if k != "latest.return"},
              "get_volatility hands the model the reading without the last day's return; the page's reading keeps it", vol.context)

        def answered(summary: str):   # the live model's habit: the reading's figure typed as a fact of the price series
            return DeskAnswer(facts=[SeriesFact(series_id="PET.RWTC.D", name="typed", units="typed", latest_period=vol.period,
                                                latest_value=whole.values["latest.rolling_vol"])], cites=[vol.key], summary=summary)

        def sent_back(summary: str) -> str:
            try:
                grounded(ctx, answered(summary))
            except ModelRetry as e:
                return str(e)
            return ""
        true = f"WTI rolling volatility is {whole.values['latest.rolling_vol_pct']:.2f}% annualised."
        first = sent_back("WTI rolling volatility is 99.99% annualised.")
        check("99.99" in first and "you wrote" not in first and deps.filled == {("PET.RWTC.D", None)},
              "attempt 1, a wrong number in the summary: sent back for that number; the typed fact was read from the data", first[:300])
        again = sent_back(true)
        price = deps.ledger[("PET.RWTC.D", None)].value
        ok = grounded(ctx, answered(true)) if not again else None
        check(ok is not None and [f.latest_value for f in ok.facts] == [price] and ok.facts[0].name != "typed",
              "attempt 2, the same typed fact with a true summary: read from the data again, not refused (the old second retry)", again[:300])
        get_latest(ctx, ["PET.RWTC.D"])
        after = sent_back(true)
        check(deps.filled == set() and "you wrote" in after,
              "once a fact tool has returned the price, the same typed fact is held to it and refused", after[:300])
    finally:
        clock.today = clock_was

print(f"\n{len(FAILS)} failures" if FAILS else "\nsecond look control: all ok")
sys.exit(1 if FAILS else 0)
