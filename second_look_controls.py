"""Control for the second look (es_agent/second_look.py) and the balance (es_agent/balance.py).

    python second_look_controls.py        # exit 1 if any expectation below is not met

No model, no lake, no cost.

1. The balance on stand-in data with a hand-worked answer: each flow's four-week average, its usual for the same
   weeks of five earlier years, what the difference did to stocks, what the flows leave unexplained; the table and
   the text. Then the same data with one flow changed, and the cases where no balance is given.
2. The prose check holds a balance's flows to their side of usual: "imports ran 10 below usual" is refused when
   they ran above.
3. Which readings call for a second look, which looks, in what order and how many; and that a record or a balance
   calls for none.
4. What an answer owes: a look not made, a look made and left out of the answer, and nothing once it is told.
"""
from __future__ import annotations

import datetime as dt
import re
import sys

from es_agent import balance, clock, metrics, second_look
from es_agent.models import DeskAnswer, Reading, SeriesHit

FAILS: list[str] = []


def check(ok: bool, what: str, detail: str = "") -> None:
    print(("ok    " if ok else "FAIL  ") + what + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILS.append(what)


# ---- 1. the balance ------------------------------------------------------------------------------------------------
END = dt.date(2026, 11, 13)   # a Friday
WEEKS_BACK = 53 * 6
FRIDAYS = [END - dt.timedelta(days=7 * i) for i in range(WEEKS_BACK, -1, -1)]


class Stub:
    def __init__(self, data):
        self._data = data

    def meta(self, sid):
        return SeriesHit(series_id=sid, name=sid, units="u", frequency="W") if sid in self._data else None

    def history(self, sid, start=None):
        return [(d, v) for d, v in self._data.get(sid, []) if start is None or d >= start]


def crude(imports_now=60.0, runs_now=125.0, extra=20.0, reserve_out=0.0):
    """Flows that never move (production 100, imports 50, runs 120, exports 20 thousand barrels a day), stocks that
    rise 10 a week, a reserve that never moves; except the last four weeks: imports and runs as given, the reserve
    drawn by `reserve_out` a day, and stocks rising by what those flows put in, plus `extra` the flows do not show."""
    last4 = FRIDAYS[-4:]
    flow = lambda usual, now: [(d, now if d in last4 else usual) for d in FRIDAYS]   # noqa: E731
    put_in = ((imports_now - 50.0) - (runs_now - 120.0) + reserve_out) * 28 + extra
    stocks, level = [], 400000.0
    for d in FRIDAYS:
        level += 10.0 + (put_in / 4 if d in last4 else 0.0)
        stocks.append((d, level))
    spr, held = [], 300000.0
    for d in FRIDAYS:
        held -= reserve_out * 7 if d in last4 else 0.0
        spr.append((d, held))
    return {"PET.WCESTUS1.W": stocks, "PET.WCSSTUS1.W": spr, "PET.WCRFPUS2.W": flow(100.0, 100.0),
            "PET.WCEIMUS2.W": flow(50.0, imports_now), "PET.WCRRIUS2.W": flow(120.0, runs_now), "PET.WCREXUS2.W": flow(20.0, 20.0)}


clock_was = clock.today
clock.today = lambda: END + dt.timedelta(days=8)
try:
    r, why = balance.explain(Stub(crude()), "crude")
    check(r is not None and why == "", "the stand-in data gives a balance", why)
    if r is not None:
        v = r.values
        # imports 10 a day above usual for 28 days: 280 more; runs 5 above: 140 fewer; 20 unexplained; usual rise 40
        check(v["stock_change_4w"] == 200 and v["usual_stock_change_4w"] == 40 and v["swing_vs_usual"] == 160,
              "stocks rose 200 against a usual 40: 160 above the usual change", str([v[k] for k in ("stock_change_4w", "usual_stock_change_4w", "swing_vs_usual")]))
        check((v["imports_4w"], v["imports_usual"], v["imports_vs_usual"], v["imports_effect"]) == (60, 50, 10, 280),
              "imports: 60 against a usual 50, 10 above, 280 more in stocks")
        check((v["refinery_runs_4w"], v["refinery_runs_usual"], v["refinery_runs_vs_usual"], v["refinery_runs_effect"]) == (125, 120, 5, -140),
              "refinery runs: 125 against 120, 5 above, 140 fewer in stocks (runs take barrels out)")
        check(v["production_vs_usual"] == 0 and v["exports_effect"] == 0 and v["reserve_release_effect"] == 0, "the flows that did not move: no effect")
        check(v["unexplained_effect"] == 20, "20 the flows do not account for", str(v["unexplained_effect"]))
        check(v["window_weeks"] == 4 and v["usual_years"] == 5, "four weeks, five years, as values with their noun")
        check(r.table == [
            ["Flow", "Average, four weeks", "Usual for those weeks", "Against usual", "Effect on stocks over the four weeks"],
            ["Imports", "60", "50", "+10", "+280"],
            ["Refinery runs", "125", "120", "+5", "-140"],
            ["Field production", "100", "100", "0", "0"],
            ["Exports", "20", "20", "0", "0"],
            ["Releases from the strategic reserve", "0", "0", "0", "0"],
            ["Not accounted for by these flows", "", "", "", "+20"],
            ["Stocks against the usual change", "", "", "", "+160"]], "the table, cell for cell, largest effect first", str(r.table))
        check(r.context == (
            "Over the four weeks to 2026-11-13, US commercial crude oil stocks rose 200 thousand barrels; in the same four "
            "weeks of the previous five years they rose 40 on average. That leaves stocks 160 thousand barrels above where "
            "the usual change would have put them. Against the usual for those weeks, largest effect first: imports ran 10 "
            "thousand barrels a day above usual (60 against 50), which left 280 thousand barrels more in stocks; refinery "
            "runs ran 5 thousand barrels a day above usual (125 against 120), which left 140 thousand barrels fewer in "
            "stocks. The flows listed do not account for 20 thousand barrels more in stocks (EIA's adjustment: crude it "
            "cannot account for). This says which flows ran above or below usual and what that did to stocks. It does not "
            "say why a flow moved."), "the context, word for word", r.context)
        plain = re.sub(r"\d{4}-\d{2}-\d{2}", "", r.context)
        allowed = {f"{abs(x):,.0f}" for x in v.values()}
        stray = [n for n in re.findall(r"\d[\d,]*(?:\.\d+)?", plain) if n.rstrip(",") not in allowed]
        check(stray == [], "every number in the context is one of the reading's values", str(stray))
        check(not re.search(r"\d", r.title + r.note), "no number in the title or the note")
        check(r.key == "balance:crude" and r.period == END and r.value_units["imports_4w"] == "Thousand Barrels per Day"
              and r.value_units["imports_effect"] == "Thousand Barrels" and r.look_further == [], "its key, date and units; it asks for no further look")
        again = balance.balance(Stub(crude()), "crude")
        check(again is not None and again.model_dump() == r.model_dump(), "built again from the same data it is the same reading")

        # ---- 2. the prose check and a balance ------------------------------------------------------------------
        def problems(summary: str) -> list[str]:
            a = DeskAnswer(facts=[], cites=[r.key], readings=[r], summary=summary, caveats=[])
            return metrics.untraceable_numbers(a) + metrics.direction_problems(a)

        true = ("Stocks rose 200 thousand barrels against a usual rise of 40. Imports ran 10 thousand barrels a day above usual, "
                "which left 280 thousand barrels more in stocks.")
        check(problems(true) == [], "a true sentence about the balance passes", str(problems(true)))
        check(problems("Imports ran 10 thousand barrels a day below usual.") != [], "imports 'below usual' when they ran above: refused")
        check(problems("Stocks fell 200 thousand barrels.") != [], "stocks 'fell' when they rose: refused")
        check(problems("Imports ran 15 thousand barrels a day above usual.") != [], "a figure the balance does not hold: refused")

    drawn = balance.balance(Stub(crude(imports_now=50.0, runs_now=120.0, extra=0.0, reserve_out=30.0)), "crude")
    check(drawn is not None and drawn.values["reserve_release_4w"] == 30 and drawn.values["reserve_release_effect"] == 840
          and drawn.values["unexplained_effect"] == 0 and drawn.table[1][0] == "Releases from the strategic reserve",
          "a reserve drawn by 30 a day: 840 more in commercial supply, and nothing left unexplained")
    less = balance.balance(Stub(crude(imports_now=40.0, runs_now=120.0, extra=0.0)), "crude")
    check(less is not None and less.values["imports_vs_usual"] == -10 and less.values["imports_effect"] == -280
          and "imports ran 10 thousand barrels a day below usual (40 against 50), which left 280 thousand barrels fewer in stocks" in less.context
          and "stocks fell 240 thousand barrels" in less.context and "280 thousand barrels below where" in less.context,
          "imports 10 below usual: 280 fewer, stocks fell 240 against a usual rise of 40, and the words follow the signs",
          less.context if less else "None")

    for what, src, product, said in (
            ("an unknown product", Stub(crude()), "gasoline", "There is no balance for gasoline"),
            ("a series missing", Stub({k: x for k, x in crude().items() if k != "PET.WCREXUS2.W"}), "crude", "Too little data for PET.WCREXUS2.W"),
            ("one series a week behind", Stub({k: (x[:-1] if k == "PET.WCEIMUS2.W" else x) for k, x in crude().items()}), "crude",
             "do not share their latest date"),
            ("too few earlier years", Stub({k: x[-150:] for k, x in crude().items()}), "crude", "no usual to compare with")):
        got, reason = balance.explain(src, product)
        check(got is None and said in reason, f"{what}: no balance, and the reason says so", reason)
finally:
    clock.today = clock_was


# ---- 3. which readings call for a second look -------------------------------------------------------------------
def reading(key: str, note: str = "", values: dict | None = None) -> dict:
    return {"key": key, "note": note, "values": values or {}, "look_further": []}


def keys(r) -> list[str]:
    return [look["key"] for look in second_look.looks(r)]


check(keys(reading("seasonal:PET.WDISTUS1.W:5", "below the range")) == ["record:distillate_undersupplied", "balance:distillate"],
      "distillate stocks below their range: the record, then the balance")
check(keys(reading("seasonal:PET.WCESTUS1.W:5", "above the range")) == ["balance:crude"], "crude stocks above their range: the balance (no record of that)")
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
check(keys(reading("signals:live", values={"refinery_strong.threshold": 92.0})) == [], "signals with no second look: none")
ev = reading("evidence:crude_tightness", values={"us_stocks_verdict": 1.0, "crude_undersupplied.threshold": 20.0, "crude_oversupplied.threshold": 80.0,
                                                 "crack_verdict": 0.0, "crack_extreme.threshold": 3.0})
check(keys(ev) == ["record:crude_undersupplied", "balance:crude"], "the scorecard with low crude stocks: read from the line's verdict, not the thresholds")
check(keys(reading("evidence:crude_tightness", values={"us_stocks_verdict": -1.0})) == ["balance:crude"], "the scorecard with high crude stocks: the balance")
check(keys(reading("evidence:crude_tightness", values={"us_stocks_verdict": 0.0, "crude_undersupplied.threshold": 20.0})) == [], "a neutral line: no look")
check(all(keys(reading(k)) == [] for k in ("record:distillate_undersupplied", "balance:crude", "curve:brent", "crack:3-2-1")),
      "a record, a balance and readings with no signal ask for nothing: the second look does not chain")
check(all(look["tool"] in ("get_record", "get_balance") and look["key"] == f"{look['tool'][4:]}:{next(iter(look['args'].values()))}"
          and look["why"] and not re.search(r"\d", look["why"].replace("3-2-1", "")) for looks in second_look.SIGNAL_LOOKS.values() for look in looks),
      "every look is a record or a balance, its key is the key that call returns, and it says why in words")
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
plain = reading("curve:brent")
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
check(second_look.owed([plain], set(), {}, ["curve:brent"]) == ([], []), "a reading with no signal owes nothing")
check(second_look.owed([asked, asked], set(), {}, [])[0].__len__() == 2, "the same look asked twice is owed once")

print(f"\n{len(FAILS)} failures" if FAILS else "\nsecond look control: all ok")
sys.exit(1 if FAILS else 0)
