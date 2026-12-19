"""The balance: where the barrels went.

A stock level outside its usual range is a reason to look again. This is one second look: over the last four
weekly reports, what flowed in and out (production, imports, refinery runs or demand, exports), how each compares
with the same four weeks of the previous five years, and how many barrels each difference put into stocks or
took out. Arithmetic on EIA's weekly series, all of it here, so the validator, the eval and the page's re-check
rebuild the same numbers with `readings.compute(source, "balance:<product>")`.

What it can and cannot say. It says which flows ran above or below their usual and what that did to stocks. It
does not say why a flow moved. For crude, the flows do not add up to the stock change: the rest is what EIA calls
the adjustment (unaccounted crude), and it is shown as its own line. For a product, EIA's "product supplied"
(the demand line) is itself worked out by EIA from the other flows and the stock change, so a product's balance
closes almost by construction: its demand line is "what the other lines leave", not an independent measure.
Gasoline is not offered: its weekly stocks take in blending components that its weekly flows do not.

The prose check and this reading: the context holds no digits but the reading's values and dates (the window and
the years of the usual are in words, and are values named with their noun).
"""

from __future__ import annotations

import datetime as dt

from . import clock
from .models import Reading
from .sources import DataSource

WEEKS = 4
YEARS = 5
DAYS = 7 * WEEKS
KBD, KB = "Thousand Barrels per Day", "Thousand Barrels"

# name of the values, series, +1 adds to stocks / -1 takes from them, the words
PRODUCTS: dict[str, dict] = {
    "crude": {
        "title": "US commercial crude oil", "stocks": "PET.WCESTUS1.W", "reserve": "PET.WCSSTUS1.W",
        "flows": [("production", "PET.WCRFPUS2.W", 1, "field production"),
                  ("imports", "PET.WCEIMUS2.W", 1, "imports"),
                  ("refinery_runs", "PET.WCRRIUS2.W", -1, "refinery runs"),
                  ("exports", "PET.WCREXUS2.W", -1, "exports")],
    },
    "distillate": {
        "title": "US distillate fuel oil", "stocks": "PET.WDISTUS1.W", "reserve": None,
        "flows": [("production", "PET.WDIRPUS2.W", 1, "refinery output"),
                  ("imports", "PET.WDIIMUS2.W", 1, "imports"),
                  ("demand", "PET.WDIUPUS2.W", -1, "demand (product supplied)"),
                  ("exports", "PET.WDIEXUS2.W", -1, "exports")],
    },
}
_IN_WORDS = {4: "four", 5: "five"}


def _week(d: dt.date) -> tuple[int, int]:
    iso = d.isocalendar()
    return iso[0], iso[1]


def _n(x: float) -> str:
    return f"{abs(x):,.0f}"


def _signed(x: float) -> str:
    """A whole number with its sign; nothing that rounds to zero carries one."""
    return "0" if round(x) == 0 else f"{x:+,.0f}"


def balance(source: DataSource, product: str) -> Reading | None:
    return explain(source, product)[0]


def explain(source: DataSource, product: str) -> tuple[Reading | None, str]:
    """The balance of `product`, or None with the reason."""
    spec = PRODUCTS.get(product)
    if spec is None:
        return None, f"There is no balance for {product}. The balances: {', '.join(PRODUCTS)}."
    since = clock.today() - dt.timedelta(days=372 * (YEARS + 1))
    hist, index = {}, {}
    ids = [spec["stocks"]] + [sid for _, sid, _, _ in spec["flows"]] + ([spec["reserve"]] if spec["reserve"] else [])
    for sid in ids:
        rows = source.history(sid, start=since)
        if len(rows) < WEEKS + 1:
            return None, f"Too little data for {sid}, which the balance of {product} needs."
        hist[sid], index[sid] = rows, {_week(d): i for i, (d, _) in enumerate(rows)}
    stocks = hist[spec["stocks"]]
    latest, (year, week) = stocks[-1][0], _week(stocks[-1][0])
    for sid in ids:
        if hist[sid][-1][0] != latest:
            return None, (f"The weekly series do not share their latest date ({spec['stocks']} is at {latest}, {sid} at "
                          f"{hist[sid][-1][0]}), so no balance is given.")

    def at(sid: str, y: int, w: int) -> int | None:
        i = index[sid].get((y, w))
        if i is None and w == 53:   # a year without a week 53: its last week stands in
            i = index[sid].get((y, 52))
        return i if i is not None and i >= WEEKS else None

    def change(sid: str, i: int) -> float:
        return hist[sid][i][1] - hist[sid][i - WEEKS][1]

    def average(sid: str, i: int) -> float:
        return sum(v for _, v in hist[sid][i - WEEKS + 1:i + 1]) / WEEKS

    years = [k for k in range(1, YEARS + 1) if all(at(sid, year - k, week) is not None for sid in ids)]
    if len(years) < YEARS:
        return None, (f"The same weeks of the previous {_IN_WORDS[YEARS]} years are not all in the data for {product}: no "
                      "usual to compare with, so no balance is given.")

    def usual(fn, sid: str) -> float:
        return sum(fn(sid, at(sid, year - k, week)) for k in years) / len(years)

    now = len(stocks) - 1
    chg, usual_chg = change(spec["stocks"], now), usual(change, spec["stocks"])
    swing = chg - usual_chg
    values: dict[str, float] = {"stock_change_4w": round(chg, 2), "usual_stock_change_4w": round(usual_chg, 2),
                                "swing_vs_usual": round(swing, 2), "window_weeks": float(WEEKS), "usual_years": float(YEARS)}
    vu = {"stock_change_4w": KB, "usual_stock_change_4w": KB, "swing_vs_usual": KB}
    lines = []   # (name, words, average, usual, difference, effect on stocks over the window)
    for name, sid, sign, words in spec["flows"]:
        a, u = average(sid, len(hist[sid]) - 1), usual(average, sid)
        lines.append((name, words, a, u, a - u, sign * (a - u) * DAYS))
    if spec["reserve"]:   # barrels leaving the strategic reserve arrive in commercial supply
        def release(sid: str, i: int) -> float:
            return -change(sid, i) / DAYS
        a, u = release(spec["reserve"], len(hist[spec["reserve"]]) - 1), usual(release, spec["reserve"])
        lines.append(("reserve_release", "releases from the strategic reserve", a, u, a - u, (a - u) * DAYS))
    rest = swing - sum(e for *_, e in lines)
    for name, _, a, u, diff, effect in lines:
        values.update({f"{name}_4w": round(a, 2) + 0.0, f"{name}_usual": round(u, 2) + 0.0,
                       f"{name}_vs_usual": round(diff, 2) + 0.0, f"{name}_effect": round(effect, 2) + 0.0})
        vu.update({f"{name}_4w": KBD, f"{name}_usual": KBD, f"{name}_vs_usual": KBD, f"{name}_effect": KB})
    values["unexplained_effect"], vu["unexplained_effect"] = round(rest, 2) + 0.0, KB

    def more(x: float) -> str:
        return "more" if x > 0 else "fewer"

    ranked = sorted(lines, key=lambda ln: -abs(ln[5]))
    told = "; ".join(
        f"{words} ran {_n(diff)} thousand barrels a day {'above' if diff > 0 else 'below'} usual ({_n(a)} against {_n(u)}), "
        f"which left {_n(effect)} thousand barrels {more(effect)} in stocks"
        for _, words, a, u, diff, effect in ranked if round(diff, 2))
    way = lambda x: "rose" if x > 0 else "fell"   # noqa: E731
    w, y = _IN_WORDS[WEEKS], _IN_WORDS[YEARS]
    context = (
        f"Over the {w} weeks to {latest}, {spec['title']} stocks {way(chg)} {_n(chg)} thousand barrels; in the same {w} "
        f"weeks of the previous {y} years they {way(usual_chg)} {_n(usual_chg)} on average. That leaves stocks {_n(swing)} "
        f"thousand barrels {'above' if swing > 0 else 'below'} where the usual change would have put them. Against the "
        f"usual for those weeks, largest effect first: {told}. The flows listed do not account for {_n(rest)} thousand "
        f"barrels {more(rest)} in stocks"
        + (" (EIA's adjustment: crude it cannot account for)." if product == "crude" else
           " (rounding: EIA works demand out from the other flows and the stock change, so a product's balance closes "
           "almost by construction).")
        + " This says which flows ran above or below usual and what that did to stocks. It does not say why a flow moved.")
    head = ["Flow", f"Average, {w} weeks", "Usual for those weeks", "Against usual", f"Effect on stocks over the {w} weeks"]
    table = [head] + [[words[0].upper() + words[1:], f"{a + 0.0:,.0f}", f"{u + 0.0:,.0f}", _signed(diff), _signed(effect)]
                      for _, words, a, u, diff, effect in ranked]
    table.append(["Not accounted for by these flows", "", "", "", _signed(rest)])
    table.append(["Stocks against the usual change", "", "", "", _signed(swing)])
    return Reading(
        key=f"balance:{product}", title=f"Where the barrels went: {spec['title']}, the last {w} weekly reports against the usual",
        period=latest, units="thousand barrels a day for flows, thousand barrels for stocks and effects",
        series_ids=ids, values=values, value_units=vu, table=table,
        note=(f"Flows are averages over {w} weekly reports; usual is the same {w} weeks of the previous {y} years. An "
              "effect is a flow's difference from usual, times the days of the window, signed as it acts on stocks."),
        context=context), ""
