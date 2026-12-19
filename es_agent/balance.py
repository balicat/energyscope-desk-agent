"""The balance: where the barrels went.

A stock level outside its usual range is a reason to look again. This is one second look: over the last four
weekly reports, what flowed in and out (production, imports, refinery runs or demand, exports), how each compares
with the same four weeks of the previous five years and of last year, and how many barrels each difference from
usual put into stocks or took out. Arithmetic on EIA's weekly series, all of it here, so the validator, the eval
and the page's re-check rebuild the same numbers with `readings.compute(source, "balance:<product>")`.

What it can and cannot say. It says which flows ran above or below their usual and what that did to stocks. It
does not say why a flow moved. Three things a reader must not be misled about, each found by an independent review
of the first draft (19 Dec 2026):

  - "Usual" is a five-year average of the same weeks. A flow that has grown for years reads above it for that
    reason alone: US crude production was above its usual in 53 of 53 weeks, and was the largest "effect" in 44 of
    them. So every flow is also set beside the same weeks of LAST year, and the note says why.
  - The flows do not add up to the stock change. What is left is the change, against its own usual, in what the
    flows do not cover (for crude, what EIA calls the adjustment). It is not the adjustment itself, and the reading
    does not call it that.
  - The strategic reserve can be filling. Then its line says the reserve took barrels in; it is never written as a
    release of a negative number.

For a product, EIA's "product supplied" (the demand line) is itself worked out by EIA from the other flows and
the stock change, so a product's balance closes almost by construction. Gasoline is not offered: its weekly stocks
take in blending components that its weekly flows do not.

What a sentence may quote. The values are the stock change, its usual, the swing, and each flow's average, usual
and difference, in whole thousand barrels (a day). The effect of each flow on stocks, each flow against last
year, the reserve's line and the unexplained rest are in the reader's table and are NOT values: nothing checks the
direction of "added to stocks" or "took out", so a sentence may not carry those figures. The text says them in
words and holds no figure that is not a value, and the model is handed the table without them (`for_model`).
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
    """A whole number without its sign; what rounds to zero is 0."""
    return "0" if round(x) == 0 else f"{abs(x):,.0f}"


def _whole(x: float) -> str:
    return "0" if round(x) == 0 else f"{x:,.0f}"


def _signed(x: float) -> str:
    """A whole number with its sign; nothing that rounds to zero carries one."""
    return "0" if round(x) == 0 else f"{x:+,.0f}"


def _last_year(diff: float, vs_ly: float) -> str:
    """A flow against the same weeks last year, in words, beside its difference from usual: the figure is in the table."""
    if vs_ly == 0:
        return "the same as in those weeks last year"
    if (vs_ly > 0) != (diff > 0):
        return f"but {_side(vs_ly)} the same weeks last year"
    size = "by less" if abs(vs_ly) < abs(diff) else "by more" if abs(vs_ly) > abs(diff) else "by as much"
    return f"also {_side(vs_ly)} the same weeks last year, {size}"


def _reserve(now: float, usual: float) -> str:
    """What the strategic reserve did against its usual for those weeks, in words. Both are barrels released a day; a
    minus is barrels taken in. More released, or fewer taken in, leaves more in commercial stocks."""
    if now > 0 > usual:
        return "released barrels in weeks when it usually takes them in"
    if now < 0 < usual:
        return "took barrels in during weeks when it usually releases them"
    if now >= 0 and usual >= 0:
        return f"released {'more' if now > usual else 'less'} than its usual for those weeks"
    return f"took in {'less' if now > usual else 'more'} than its usual for those weeks"


RESERVE_ROW = "The strategic reserve"


def for_model(reading: Reading) -> Reading:
    """The balance as the model is handed it: the table's flow rows and the columns that are values (average, usual,
    against usual). The reader's reading keeps the whole table. With the effects, the column against last year and
    the reserve's row in front of it, the live model quoted them in every first answer of 19 Dec 2026 ("added
    35,672 thousand barrels", "473 against a usual 97") and was sent back each time: they are not values, so
    nothing holds a sentence about them to its side or its unit. What it cannot quote it is not shown; the text
    says the same in words."""
    rows = [row[:4] for row in reading.table if len(row) > 3 and row[1] != "" and not row[0].startswith(RESERVE_ROW)]
    return reading.model_copy(update={"table": rows})


def _side(x: float) -> str:
    return "above" if x > 0 else "below"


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
        """The row of that week, if it and the four weekly reports before it are all there, a week apart."""
        i = index[sid].get((y, w))
        if i is None and w == 53:   # a year without a week 53: its last week stands in
            i = index[sid].get((y, 52))
        if i is None or i < WEEKS:
            return None
        whole = all((hist[sid][j][0] - hist[sid][j - 1][0]).days == 7 for j in range(i - WEEKS + 1, i + 1))
        return i if whole else None   # a missing report would make "four weeks" five

    def change(sid: str, i: int) -> float:
        return hist[sid][i][1] - hist[sid][i - WEEKS][1]

    def average(sid: str, i: int) -> float:
        return sum(v for _, v in hist[sid][i - WEEKS + 1:i + 1]) / WEEKS

    if any(at(sid, year, week) != len(hist[sid]) - 1 for sid in ids):
        return None, (f"A weekly report is missing among the latest for {product}, so the {_IN_WORDS[WEEKS]} weeks cannot be "
                      "measured: no balance is given.")
    years = [k for k in range(1, YEARS + 1) if all(at(sid, year - k, week) is not None for sid in ids)]
    if len(years) < YEARS:
        return None, (f"The same weeks of the previous {_IN_WORDS[YEARS]} years are not all in the data for {product}: no "
                      "usual to compare with, so no balance is given.")

    def usual(fn, sid: str) -> float:
        return sum(fn(sid, at(sid, year - k, week)) for k in years) / len(years)

    def last_year(fn, sid: str) -> float:
        return fn(sid, at(sid, year - 1, week))

    now = len(stocks) - 1
    chg, usual_chg = round(change(spec["stocks"], now)), round(usual(change, spec["stocks"]))
    swing = chg - usual_chg
    values: dict[str, float] = {"stock_change_4w": float(chg), "usual_stock_change_4w": float(usual_chg),
                                "swing_vs_usual": float(swing), "window_weeks": float(WEEKS), "usual_years": float(YEARS)}
    vu = {"stock_change_4w": KB, "usual_stock_change_4w": KB, "swing_vs_usual": KB}
    # words, average, usual, difference from usual, difference from last year, effect on stocks against usual, the sentence
    lines: list[tuple] = []
    for name, sid, sign, words in spec["flows"]:
        a, u, ly = round(average(sid, len(hist[sid]) - 1)), round(usual(average, sid)), round(last_year(average, sid))
        diff, effect = a - u, sign * (a - u) * DAYS
        values.update({f"{name}_4w": float(a), f"{name}_usual": float(u), f"{name}_vs_usual": float(diff)})
        vu.update({f"{name}_4w": KBD, f"{name}_usual": KBD, f"{name}_vs_usual": KBD})
        # The text holds only figures that are values. Until 19 Dec 2026 it also spelled out each effect, the figure
        # against last year and the reserve's two figures, which are in the table and are not values: the live model
        # quoted them from the sentence ("released 473 against a usual 97", "549 above last year") and was sent back
        # five times on the first three questions. They are told in words here and stay as figures in the table.
        told = (f"{words} ran {_n(diff)} thousand barrels a day {_side(diff)} usual ({_n(a)} against {_n(u)}; "
                f"{_last_year(diff, a - ly)}), which left {'more' if effect > 0 else 'fewer'} barrels in stocks than usual")
        lines.append((words, _whole(a), _whole(u), _signed(diff), _signed(a - ly), effect, told if diff else ""))
    if spec["reserve"]:   # barrels leaving the strategic reserve arrive in commercial supply; a filling reserve takes them
        def release(sid: str, i: int) -> float:
            return -change(sid, i) / DAYS
        sid = spec["reserve"]
        a, u, ly = round(release(sid, len(hist[sid]) - 1)), round(usual(release, sid)), round(last_year(release, sid))
        effect = (a - u) * DAYS

        told = (f"the strategic reserve {_reserve(a, u)}, which left {'more' if effect > 0 else 'fewer'} barrels in "
                "commercial stocks than usual")
        lines.append((RESERVE_ROW[0].lower() + RESERVE_ROW[1:] + ", barrels released (a minus: taken in)", _whole(a), _whole(u), _signed(a - u),
                      _signed(a - ly), effect, told if a != u else ""))
    rest = swing - sum(ln[5] for ln in lines)

    ranked = sorted(lines, key=lambda ln: -abs(ln[5]))
    way = lambda x: "rose" if x > 0 else "fell"   # noqa: E731
    w, y = _IN_WORDS[WEEKS], _IN_WORDS[YEARS]
    context = (
        f"Over the {w} weeks to {latest}, {spec['title']} stocks {way(chg)} {_n(chg)} thousand barrels; in the same {w} "
        f"weeks of the previous {y} years they {way(usual_chg)} {_n(usual_chg)} on average. That leaves stocks {_n(swing)} "
        f"thousand barrels {_side(swing)} where the usual change would have put them. Against the usual for those weeks, "
        f"largest effect on stocks first: {'; '.join(ln[6] for ln in ranked if ln[6])}. Not explained by these flows: "
        + ("nothing" if round(rest) == 0 else f"a remainder that left {'more' if rest > 0 else 'fewer'} barrels in stocks than usual")
        + (" (the change, against its own usual, in the crude EIA cannot account for)." if product == "crude" else
           " (rounding: EIA works demand out from the other flows and the stock change, so a product's balance closes "
           "almost by construction).")
        + " The table gives each effect in barrels"
        + (", each flow against the same weeks last year, and the reserve's figures." if spec["reserve"] else
           " and each flow against the same weeks last year.")
        + " A flow that has grown or shrunk over the years stands above or below its usual for that reason "
          "alone: the comparison with last year shows how much of the difference is that. This says which flows ran "
          "above or below usual and what that did to stocks. It does not say why a flow moved.")
    head = ["Flow", f"Average, {w} weeks", "Usual for those weeks", "Against usual", "Against the same weeks last year",
            f"Effect on stocks over the {w} weeks, against usual"]
    table = [head] + [[words[0].upper() + words[1:], a, u, diff, vs_ly, _signed(effect)] for words, a, u, diff, vs_ly, effect, _ in ranked]
    table.append(["Not explained by these flows, against usual", "", "", "", "", _signed(rest)])
    table.append(["Stocks against the usual change", "", "", "", "", _signed(swing)])
    return Reading(
        key=f"balance:{product}", title=f"Where the barrels went: {spec['title']}, the last {w} weekly reports against the usual",
        period=latest, units="thousand barrels a day for flows, thousand barrels for stocks and effects",
        series_ids=ids, values=values, value_units=vu, table=table,
        note=(f"Flows are averages over {w} weekly reports; usual is the same {w} weeks of the previous {y} years. An "
              "effect is a flow's difference from usual, times the days of the window, signed as it acts on stocks. "
              "A flow that trends reads above or below usual for that reason alone: see the column against last year."),
        context=context), ""
