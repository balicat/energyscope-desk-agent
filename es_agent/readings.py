"""Computed readings: a curve, a crack spread, an arbitrage, surprises, a seasonal comparison,
a percentile, positioning, a what-if scenario, a weekly watch, the evidence for a thesis, the
Dallas Fed Energy Survey beside WTI futures.

Each function reads series through a DataSource and does the arithmetic in code. A reading has
a key ("curve:brent", "crack:3-2-1", ...) that is enough to recompute it, so the output
validator, the eval and the live check can all rebuild the same numbers with
`compute(source, key)`.

Readings that rank a level against its own history also say, in `context`, whether the level
is unusual and when it was last seen: the sentence is written here, from the data, never by
the model.
"""

from __future__ import annotations

import datetime as dt
import re

from . import clock, sources
from .models import Reading
from .periods import is_quarterly, period_end, period_label, quarter_end, quarter_label
from .sources import DataSource

History = list[tuple[dt.date, float]]

CURVES = {
    "brent": ("Brent futures curve (NYMEX BZ, settles on ICE Brent)", [f"ICE.BRENT.M{i}.D" for i in range(1, 13)]),
    "wti": ("WTI futures curve (NYMEX CL)", [f"NYMEX.WTI.M{i}.D" for i in range(1, 13)]),
    "oman": ("Oman crude futures curve (GME OQD)", [f"GME.OMAN.M{i}.D" for i in range(1, 13)]),
    "rbob": ("RBOB gasoline futures curve (NYMEX RB)", [f"NYMEX.RBOB.M{i}.D" for i in range(1, 13)]),
    "heating_oil": ("Heating oil (ULSD) futures curve (NYMEX HO)", [f"NYMEX.HO.M{i}.D" for i in range(1, 13)]),
}
CRUDE, GASOLINE, DISTILLATE = "PET.RWTC.D", "PET.EER_EPMRU_PF4_RGC_DPG.D", "PET.EER_EPD2F_PF4_Y35NY_DPG.D"
CRACKS = ("3-2-1", "gasoline", "distillate")
GALLONS_PER_BARREL = 42
POSITIONING = {
    "wti": ("WTI crude (NYMEX)", "CFTC.WTI"),
    "brent": ("ICE Brent crude", "ICE_COT.BRENT"),
    "gasoil": ("ICE Low Sulphur Gasoil", "ICE_COT.GASOIL"),
    "natural_gas": ("Natural gas (NYMEX)", "CFTC.NG"),
    "gasoline": ("RBOB gasoline (NYMEX)", "CFTC.RBOB"),
}
PERCENTILE_WEEKS = 156
# A positioning report "a week earlier" is the latest one at least this many days older. CFTC dated its weekly
# report by Tuesday's positions until December 2026 and has published two a week since (Monday's and Wednesday's
# positions; the lake holds 2026-12-08, 12-14 and 12-16). The latest row minus the row before was then a change
# over two days called "on the week" (+7,030 contracts for WTI on 16 Dec against +5,275 since 8 Dec), and the last
# 156 ROWS were no longer 156 weeks. Six, not seven: a report moved a day by a holiday is still the week before.
WEEK_AT_LEAST_DAYS = 6
# The rank is over ONE report a week (David, 21 Dec 2026). Ranked over every report of the window, the weeks with
# two reports weigh twice: an independent review measured the rank about 1 point off after four weeks, 3 after
# half a year, 4 after a year and 16.6 at worst, until the window holds only such weeks (about December 2029).
WEEK_DAYS = 7
HISTORY_YEARS = 3
BRENT_SPOT, FREIGHT = "PET.RBRTE.D", "SHIP.BWET.D"
GASOIL, NYH_DIESEL = "ICE.GASOIL.M1.D", "PET.EER_EPD2DXL0_PF4_Y35NY_DPG.D"
GALLONS_PER_TONNE_GASOIL = 312.9  # 7.45 barrels a tonne x 42
ROUTES = ("us_crude_to_europe", "distillate_us_to_europe")


def _since(days: int) -> dt.date:
    return clock.today() - dt.timedelta(days=days)


def _rank(sample: list[float], v: float) -> float:
    """Share of the sample at or below v, in percent."""
    return round(sum(x <= v for x in sample) / len(sample) * 100, 1)


# ---- which end of a curve moved (22 Dec 2026) ---------------------------------------------------------------
#
# The change of a CONTRACT over a stretch of days, never of a nearby-month series. ICE.BRENT.M1.D is the February
# contract in December and was the January contract in November: across the first of a month its "change" holds
# the step from one contract to the next, and in a steep backwardation that step is large and always down. Over
# the 30 days to 21 Dec 2026 the nearby months read M1 -1.96 and M12 -1.48, "both fell about alike", while the two
# contracts themselves had moved +0.66 and -0.80 (an independent review of the look that asked for the nearby
# months). And a figure for each end is not yet the answer: handed +0.66 and -0.80, the live model closed "so the
# curve steepened at the far end rather than the front" and, on the public site, "so the move was small at the far
# end" (the same reviewer, reading the release back). So this reading also gives the change of the GAP between
# the two ends and says in words, by code, how the two ends moved: the sentence a reader takes away is written
# here and not left to be drawn from the figures.
CURVE_MOVE = {"brent": ("ICE.BRENT", "Brent futures (NYMEX BZ, settles on ICE Brent)"),
              "wti": ("NYMEX.WTI", "WTI futures (NYMEX CL)")}
CURVE_MOVE_MONTHS = (1, 2, 12)                       # the nearby months whose contracts are followed
CURVE_MOVE_NAMES = ("first-month", "second-month", "twelfth-month")
CURVE_MOVE_DAYS = (7, 120)                           # the stretches that may be asked for


def curve_contracts(source: DataSource, prefix: str, months: tuple[int, ...] = CURVE_MOVE_MONTHS) -> tuple[dt.date, list[str]] | None:
    """(the day, the dated contracts that ARE these nearby months on it): the last day all of the nearby months
    have a price, and for each the series <prefix>.<YYYY-MM>.D that settled at the nearby month's own price that
    day, looked for from the nearby month's number to two delivery months further on. Read from the data, as
    front_contract reads the front month, so no roll calendar is repeated here. None when a nearby month has no
    price, a contract cannot be found, or two nearby months land on one contract."""
    nearby = [dict(source.history(f"{prefix}.M{n}.D", start=_since(14))) for n in months]
    days = sorted(set.intersection(*(set(h) for h in nearby))) if all(nearby) else []
    if not days:
        return None
    day, out = days[-1], []
    for n, prices in zip(months, nearby):
        hit = None
        for k in range(n, n + 3):
            sid = f"{prefix}.{_add_months(day.isoformat()[:7], k)}.D"
            px = dict(source.history(sid, start=day - dt.timedelta(days=5))).get(day)
            if px is not None and abs(px - prices[day]) < 1e-6:
                hit = sid
                break
        if hit is None or hit in out:
            return None
        out.append(hit)
    return day, out


def _moved(x: float) -> str:
    return "did not move" if round(x, 2) == 0 else f"{'rose' if x > 0 else 'fell'} {abs(x):.2f}"


def curve_move(source: DataSource, market: str, days: int = 30) -> Reading | None:
    """Which end of a curve moved over `days` days: the change of the three contracts that are the first, second
    and twelfth month today, each followed as one contract, the change of the gap between the first and the
    twelfth, and one sentence by code on how the two ends moved."""
    if market not in CURVE_MOVE or not CURVE_MOVE_DAYS[0] <= days <= CURVE_MOVE_DAYS[1]:
        return None
    prefix, label = CURVE_MOVE[market]
    found = curve_contracts(source, prefix)
    if found is None:
        return None
    day, ids = found
    hists = [dict(source.history(sid, start=day - dt.timedelta(days=days + 45))) for sid in ids]
    common = sorted(set(hists[0]).intersection(*hists[1:]))
    # the base is the latest day, at least `days` days before, on which all three contracts have a price: the
    # rule of the server's `changes` (the latest observation at least that many days older)
    earlier = [d for d in common if d <= day - dt.timedelta(days=days)]
    if day not in common or not earlier:
        return None
    base = earlier[-1]
    now, before = [h[day] for h in hists], [h[base] for h in hists]
    moves = [round(a - b, 6) for a, b in zip(now, before)]
    gap, gap_before = round(now[0] - now[-1], 6), round(before[0] - before[-1], 6)
    gap_change = round(gap - gap_before, 6)
    values: dict[str, float] = {}
    for name, a, b, m in zip(("first_month", "second_month", "twelfth_month"), now, before, moves):
        values.update({name: a, f"{name}_before": b, f"{name}_change": m})
    values.update({"gap": gap, "gap_before": gap_before, "gap_change": gap_change, "days_back": float((day - base).days)})
    ym = [sid.split(".")[-2] for sid in ids]
    # a contract that did not move: "did not move, at 76.31" ("did not move to 76.31" until the tester read it, 22 Dec 2026)
    each = [f"the {name} contract ({m}) " + (f"did not move, at {a:.2f}" if round(x, 2) == 0 else f"{_moved(x)} to {a:.2f}")
            for name, m, x, a in zip(CURVE_MOVE_NAMES, ym, moves, now)]
    front, far = round(moves[0], 2), round(moves[-1], 2)
    if round(gap_change, 2) == 0:
        gap_said = f"So the gap between the first-month and twelfth-month contracts (first minus twelfth) did not move, at {gap:.2f}."
    else:
        gap_said = (f"So the gap between the first-month and twelfth-month contracts (first minus twelfth) {_moved(gap_change)}, "
                    f"from {gap_before:.2f} to {gap:.2f}.")
    if front == 0 and far == 0:
        ends = "Neither end moved."
    elif front == 0 or far == 0:
        ends = f"Only the {'twelfth-month' if front == 0 else 'first-month'} contract moved."
    else:
        how = "The two ends moved in opposite directions" if front * far < 0 else "Both ends moved the same way"
        more = ("they moved by the same amount" if abs(front) == abs(far) else
                f"the {'first-month' if abs(front) > abs(far) else 'twelfth-month'} contract moved more")
        ends = f"{how}; {more}."
    context = (f"Each contract followed as itself over the {(day - base).days} days from {base} to {day}: {each[0]}, {each[1]} and "
               f"{each[2]}. {gap_said} {ends} These are changes of contracts, not of the nearby-month series M1 and M12, "
               "which step to the next contract at the start of a month. They show which end moved, not why.")
    note = f"first month {ym[0]}, second month {ym[1]}, twelfth month {ym[2]}, on {day}"
    return Reading(key=f"curve_move:{market}:{days}", title=f"{label}: which end of the curve moved over {days} days",
                   period=day, units=source.meta(ids[0]).units, series_ids=ids, values=values, note=note, context=context)


def aligned(source: DataSource, ids: list[str], days: int) -> list[tuple[dt.date, list[float]]]:
    """Rows for the dates every series has, oldest first."""
    hists = [dict(source.history(sid, start=_since(days))) for sid in ids]
    if not hists or not all(hists):
        return []
    common = sorted(set(hists[0]).intersection(*hists[1:]))
    return [(d, [h[d] for h in hists]) for d in common]


# What each crack is, for its note. Until 22 Dec 2026 every kind's note gave the 3-2-1 formula, and a live answer
# said of the gasoline crack that it is "the 3-2-1 formula, not a pure gasoline margin" (the tester's check of the
# adviser's questions: it is gasoline alone, 2.4825 x 42 - 82.02).
CRACK_IS = {
    "3-2-1": ("products minus crude", "3-2-1 = (2 x gasoline + 1 x distillate) / 3 - crude"),
    "gasoline": ("gasoline minus crude", "the gasoline crack is gasoline alone, in dollars a barrel, less crude: no distillate is in it"),
    "distillate": ("distillate minus crude", "the distillate crack is distillate alone, in dollars a barrel, less crude: no gasoline is in it"),
}


def crack_value(kind: str, crude: float, gas: float, dist: float) -> float:
    gas_bbl, dist_bbl = gas * GALLONS_PER_BARREL, dist * GALLONS_PER_BARREL
    return {"3-2-1": (2 * gas_bbl + dist_bbl) / 3, "gasoline": gas_bbl, "distillate": dist_bbl}[kind] - crude


def crack_history(source: DataSource, kind: str, days: int = 366 * HISTORY_YEARS) -> History:
    return [(d, round(crack_value(kind, *v), 6)) for d, v in aligned(source, [CRUDE, GASOLINE, DISTILLATE], days)]


def spread_history(source: DataSource, a: str, b: str, days: int = 366 * HISTORY_YEARS) -> History:
    return [(d, round(v[0] - v[1], 6)) for d, v in aligned(source, [a, b], days)]


# Series that settle on the average price of a month. Their history steps at every month end,
# so a spread against a single-delivery contract or a spot price has no meaningful history.
AVERAGE_PRICE = {"NYMEX.DUBAI.FRONT.D"}
_FUTURE = re.compile(r"\.(M\d+|FRONT|\d{4}-\d{2})\.D$")
_CONTINUOUS = re.compile(r"^(?P<family>.+)\.(?P<leg>M\d+|FRONT)\.D$")
_DATED = re.compile(r"^(?P<family>.+)\.(?P<ym>\d{4}-\d{2})\.D$")
# Which nearby-month series roll together. Brent and Oman fronts both deliver two months after the
# trade month; RBOB and heating oil expire on the same day. WTI and gasoil each have their own calendar.
_CALENDAR = {"ICE.BRENT": "two months ahead", "GME.OMAN": "two months ahead",
             "NYMEX.RBOB": "NYMEX products", "NYMEX.HO": "NYMEX products",
             "NYMEX.WTI": "NYMEX crude", "ICE.GASOIL": "ICE gasoil"}


def pairing_note(a: str, b: str) -> tuple[str, bool]:
    """(a note when the two series are not like for like, whether a spread between them means anything).
    get_spread refuses the pairing when the second is False: the rule lives in the tool, not the prompt."""
    avg = [s for s in (a, b) if s in AVERAGE_PRICE]
    if len(avg) == 1:
        other = b if avg[0] == a else a
        return (f"Not like for like: {avg[0]} is a contract on the average price of its month and {other} is not, so a "
                "spread between them mixes the difference between the two crudes with the shape of the curve. "
                "No spread is given.", False)
    ca, cb, da, db = _CONTINUOUS.match(a), _CONTINUOUS.match(b), _DATED.match(a), _DATED.match(b)
    if da and db:
        if da["ym"] != db["ym"]:
            return (f"Not like for like: {a} and {b} are contracts for different delivery months, so the gap includes "
                    "the shape of the curve. No spread is given. Use two contracts of one delivery month.", False)
        return "", True
    if ca and cb and ca["family"] != cb["family"]:
        front = "FRONT" in (ca["leg"], cb["leg"])
        same_calendar = _CALENDAR.get(ca["family"]) and _CALENDAR.get(ca["family"]) == _CALENDAR.get(cb["family"])
        if not same_calendar or ca["leg"] != cb["leg"] or (front and ca["leg"] != cb["leg"]):
            return (f"Not like for like: {a} and {b} are nearby-month series of two markets whose contracts expire on "
                    "different days, so on most dates they are different delivery months and the history steps at each "
                    "roll. No spread is given. For Brent against WTI use get_futures_spread; otherwise use two dated "
                    "contracts of one delivery month.", False)
        return "", True
    if ca and cb and (ca["leg"] == "FRONT") != (cb["leg"] == "FRONT"):
        return (f"Not like for like: one of {a} and {b} is a continuous series that rolls before expiry and the other "
                "is not. No spread is given.", False)
    if (ca and db) or (da and cb):
        return (f"Not like for like: one of {a} and {b} is a nearby-month series that rolls and the other a single dated "
                "contract, so the history steps at each roll. No spread is given. Use two dated contracts, or two "
                "nearby months of one curve.", False)
    if bool(_FUTURE.search(a)) != bool(_FUTURE.search(b)):
        return ("Not like for like: one series is a future and the other a spot price, so the gap includes the time "
                "structure of the market.", True)
    return "", True


def frequency_note(source: DataSource, a: str, b: str) -> str:
    """A refusal when the two series are published at different rhythms: a daily price minus a monthly
    average is not a spread, and the only dates they share are the firsts of months."""
    freq = [(hit.frequency if (hit := source.meta(s)) else "") or s.rsplit(".", 1)[-1] for s in (a, b)]
    if freq[0] == freq[1]:
        return ""
    return (f"Not like for like: {a} is published at frequency {freq[0]} and {b} at {freq[1]}, so one is a single "
            "observation and the other an average over a longer period. No spread is given.")


def spread_context(source: DataSource, a: str, b: str, period: dt.date) -> tuple[dict[str, float], str, str]:
    """(extras, context, note) for series a minus series b: its percentile and spell over three years
    when the pairing has a usable history, and a note when the two are not like for like."""
    note, usable = pairing_note(a, b)
    hist = spread_history(source, a, b) if usable else []
    if len(hist) < 60 or hist[-1][0] != period:
        return {}, "", note
    extras = {"percentile": _rank([v for _, v in hist], hist[-1][1]), "percentile_years": HISTORY_YEARS}
    more, context = spell(hist, "", "The spread")
    extras.update(more)
    return extras, context, note


SPELL_GAP = 5  # observations back inside the line that do not end a spell


def spell(hist: History, prefix: str = "", what: str = "It") -> tuple[dict[str, float], str]:
    """Is the latest value unusual for this window, how long has it been so, and when was it last so?

    "Unusual" is beyond the window's 10th or 90th percentile line. A spell is a run of observations
    beyond that line; a dip back inside it of up to SPELL_GAP observations does not end the spell.
    Returns the numbers and a sentence built from them.
    """
    ordered = sorted(v for _, v in hist)
    p10, p90 = ordered[int(0.10 * (len(ordered) - 1))], ordered[int(0.90 * (len(ordered) - 1))]
    d, v = hist[-1]
    values = {f"{prefix}p10": p10, f"{prefix}p90": p90}
    # Strictly beyond: the observation that IS the line is not a spell of its own.
    if v > p90:
        side, pct, line = "above", 90, p90
        out = [x > p90 for _, x in hist]
    elif v < p10:
        side, pct, line = "below", 10, p10
        out = [x < p10 for _, x in hist]
    else:
        return values, (f"{what} is inside its usual range, between the 10th and 90th percentile lines "
                        f"({p10:.2f} and {p90:.2f}) of the window.")
    spells, start, last = [], None, None  # (first index, last index) of each spell, oldest first
    for i, flag in enumerate(out):
        if not flag:
            continue
        if start is None:
            start = i
        elif i - last - 1 > SPELL_GAP:
            spells.append((start, last))
            start = i
        last = i
    spells.append((start, last))
    first = hist[spells[-1][0]][0]
    values[f"{prefix}spell_days"] = (d - first).days
    sentence = (f"{what} has been {side} the {pct}th percentile line ({line:.2f}) since {first}, "
                f"{(d - first).days} days, allowing for brief dips back.")
    if len(spells) == 1:
        return values, sentence + " There is no earlier spell beyond that line in the window."
    a, b = spells[-2]
    run = [x for _, x in hist[a:b + 1]]
    extreme = max(run) if side == "above" else min(run)
    values.update({
        f"{prefix}previous_spell_days": (hist[b][0] - hist[a][0]).days,
        f"{prefix}previous_spell_extreme": extreme,
        f"{prefix}days_since_previous_spell": (d - hist[b][0]).days,
    })
    when = (f"on {hist[a][0]} alone" if a == b else
            f"from {hist[a][0]} to {hist[b][0]} ({(hist[b][0] - hist[a][0]).days} days)")
    return values, sentence + f" The previous spell was {when}, reaching {extreme:.2f}."


def curve(source: DataSource, market: str) -> Reading | None:
    if market not in CURVES:
        return None
    title, ids = CURVES[market]
    rows = aligned(source, ids, 60)
    if not rows:
        return None
    d, vals = rows[-1]
    n = len(vals)
    values = {f"M{i + 1}": v for i, v in enumerate(vals)}
    values["M1_minus_M2"] = round(vals[0] - vals[1], 6)
    values[f"M1_minus_M{n}"] = round(vals[0] - vals[-1], 6)
    pct_text = ""
    if vals[0] > 0:
        # The same two spreads in percent of the front month: "how steep is the backwardation in percent?" had no
        # answer (the adviser's public questions, 22 Dec 2026). A percent has a base, and the name says which: a
        # value x_minus_y_pct is (x - y) / y, so M12_minus_M1_pct reads "M12 is that many percent below the front
        # month" (negative in backwardation, the sign of the server's roll_yield_pct). The first version was
        # M1_minus_M12_pct = (M1 - M12) / M1, and "the front month is 16.41 percent above M12" passed the check when
        # the front month was 19.63 percent above M12 (the tester, 22 Dec 2026). The reading says the sentence
        # itself, and prose.py refuses the percent pointed at the other side.
        second, back = round((vals[1] - vals[0]) / vals[0] * 100, 4), round((vals[-1] - vals[0]) / vals[0] * 100, 4)
        values["M2_minus_M1_pct"] = second
        values[f"M{n}_minus_M1_pct"] = back

        def beside(label: str, pct: float) -> str:
            return f"{label} is {abs(pct):.2f} percent {'below' if pct < 0 else 'above'} it" if pct else f"{label} is level with it"

        months = beside("M2", second) + (f" and {beside(f'M{n}', back)}" if n > 2 else "")
        pct_text = (f"In percent of the front month's price (M1), {months}. The percent is of the front month: it is "
                    f"not the percent by which the front month is above or below them.")
    slope, front = vals[0] - vals[-1], vals[0] - vals[1]

    def shape(x: float) -> str:
        return "backwardation" if x > 0 else "contango" if x < 0 else "flat"

    # Three shapes, not two: the front spread and the whole curve can point opposite ways.
    if slope * front < 0:
        note = (f"mixed: {shape(front)} at the front (M1 {'above' if front > 0 else 'below'} M2) and {shape(slope)} "
                f"across the curve (M1 {'above' if slope > 0 else 'below'} M{n})")
    else:
        note = "backwardation (front above back)" if slope > 0 else "contango (front below back)" if slope < 0 else "flat"
    earlier = [(dd, v) for dd, v in rows if dd <= d - dt.timedelta(days=7)]
    context = ""
    if earlier:
        was = round(earlier[-1][1][0] - earlier[-1][1][-1], 6)
        values[f"M1_minus_M{n}_a_week_earlier"] = was
        if was * slope < 0:
            move = f"changed shape, from {shape(was)} to {shape(slope)},"
        else:
            move = "has steepened" if abs(slope) > abs(was) else "has flattened" if abs(slope) < abs(was) else "has not moved"
        context = f"M1 minus M{n} was {was:.2f} on {earlier[-1][0]} and is {slope:.2f} now: the curve {move} over the week."
    context = (context + " " + pct_text).strip()
    newer = [(dd, v) for dd, v in source.history(ids[0], start=d) if dd > d]
    if newer:  # the front month has a later date than the row with every month
        values["M1_latest"] = newer[-1][1]
        context = (context + f" The latest date with all {n} months is {d}; M1 alone has {newer[-1][0]} at "
                             f"{newer[-1][1]:.2f}.").strip()
    counter = oman_against_brent(source, rows) if market == "oman" else ""
    return Reading(key=f"curve:{market}", title=title, period=d, units=source.meta(ids[0]).units,
                   series_ids=ids, values=values, note=note, context=context, counter=counter)


OMAN_FOLLOWS = "ICE.BRENT"
SAME_DIFFERENCE = 0.011   # dollars: the differences of two months to Brent count as one within a cent
FOLLOW_DAYS, FOLLOW_AT_LEAST = 5, 4


def oman_against_brent(source: DataSource, rows: list[tuple[dt.date, list[float]]]) -> str:
    """A caveat for the Oman curve when it is the Brent curve less one difference, or "".

    What was seen, not how the exchange sets its prices (its bulletin does not say): from 1 Oct to 18 Dec 2026
    every month from the second on had ONE difference to the Brent future of the same month on 52 of the 56 days
    (not on 5, 23, 26 and 27 October), and on 29 of them the front month had it too; both curves count their front
    month two months ahead. Found by the adviser's public questions; the OpenBB session read the same figures in
    the exchange's own bulletin, so it is the settlement and not our cook. On such days "is the Oman curve in
    backwardation?" is answered by Brent's shape, and the answer must say so: David, 22 Dec 2026, "keep with a
    note". The caveat says what the data showed and claims no reason for it.

    Read from the data each time, over the last FOLLOW_DAYS days on which BOTH curves have every month, and said
    only when it held on FOLLOW_AT_LEAST of them. Not on the curve's own latest day alone: that day's Brent prices
    are often not final yet or not all there (on 21 Dec 2026 five months were missing and the rest were a few cents
    apart). No figure is given: the difference is of an earlier day than the curve, and changes daily."""
    n = len(rows[-1][1]) if rows else 0
    if n < 3:
        return ""
    brent = dict(aligned(source, [f"{OMAN_FOLLOWS}.M{i}.D" for i in range(1, n + 1)], 60))
    both = [(d, [round(b - o, 6) for b, o in zip(brent[d], vals)]) for d, vals in rows if d in brent][-FOLLOW_DAYS:]
    held = [(d, diffs) for d, diffs in both if max(diffs[1:]) - min(diffs[1:]) <= SAME_DIFFERENCE]
    if len(both) < FOLLOW_DAYS or len(held) < FOLLOW_AT_LEAST:
        return ""
    front_too = all(abs(diffs[0] - diffs[-1]) <= SAME_DIFFERENCE for _, diffs in held)
    months = "each month of this curve" if front_too else f"each month of this curve from M2 to M{n}"
    return (f"Follows Brent: on {len(held)} of the last {len(both)} days on which both curves have every month (the latest "
            f"{held[-1][0]}), {months} settled at one and the same difference to the Brent future of that month. On "
            "those days the shape and the slope of this curve were the Brent curve's: it showed nothing of its own "
            "about Oman crude beyond that difference."
            + ("" if front_too else " Only the front month differed by another amount."))


def crack(source: DataSource, kind: str) -> Reading | None:
    if kind not in CRACKS:
        return None
    rows = aligned(source, [CRUDE, GASOLINE, DISTILLATE], 366 * HISTORY_YEARS)
    if len(rows) < 60 or rows[-1][0] < _since(60):
        return None
    d, (crude, gas, dist) = rows[-1]
    hist = [(dd, round(crack_value(kind, *v), 6)) for dd, v in rows]
    values = {
        "crack": hist[-1][1],
        "crude": crude,
        "gasoline_per_gallon": gas,
        "distillate_per_gallon": dist,
        "gasoline_per_barrel": round(gas * GALLONS_PER_BARREL, 6),
        "distillate_per_barrel": round(dist * GALLONS_PER_BARREL, 6),
        "gallons_per_barrel": GALLONS_PER_BARREL,
        "crack_percentile": _rank([v for _, v in hist], hist[-1][1]),
        "percentile_years": HISTORY_YEARS,
    }
    extra, context = spell(hist, "crack_", "The crack")
    values.update(extra)
    return Reading(key=f"crack:{kind}", title=f"{kind} crack spread: WTI, Gulf Coast gasoline, New York Harbor heating oil",
                   period=d, units="Dollars per Barrel", series_ids=[CRUDE, GASOLINE, DISTILLATE], values=values,
                   note=f"{CRACK_IS[kind][0]}, spot prices; {CRACK_IS[kind][1]}", context=context)


def _add_months(ym: str, k: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + k
    return f"{y + m // 12}-{m % 12 + 1:02d}"


def front_contract(source: DataSource, prefix: str) -> tuple[dt.date, str] | None:
    """(latest date, delivery month) of the contract that is M1 today: the dated contract whose
    settlement equals the M1 series on M1's latest date. Read from the data, so the exchange's
    expiry calendar is not repeated here."""
    m1 = source.history(f"{prefix}.M1.D", start=_since(30))
    if not m1:
        return None
    d, v = m1[-1]
    for k in range(0, 5):
        ym = _add_months(d.isoformat()[:7], k)
        px = dict(source.history(f"{prefix}.{ym}.D", start=d - dt.timedelta(days=5))).get(d)
        if px is not None and abs(px - v) < 1e-6:
            return d, ym
    return None


def futures_spread_parts(source: DataSource) -> tuple[str, History] | None:
    """Brent minus WTI on futures of the same delivery month: (delivery month, history of the spread)."""
    b, w = front_contract(source, "ICE.BRENT"), front_contract(source, "NYMEX.WTI")
    if not b or not w:
        return None
    ym = max(b[1], w[1])  # the nearest month both still trade (Brent's front is the later one)
    rows = aligned(source, [f"ICE.BRENT.{ym}.D", f"NYMEX.WTI.{ym}.D"], 366 * HISTORY_YEARS)
    return (ym, [(d, round(v[0] - v[1], 6)) for d, v in rows]) if len(rows) >= 20 else None


def spot_vs_futures(source: DataSource, ym: str) -> tuple[dict[str, float], str, list[str]]:
    """The spot Brent-WTI spread beside the futures spread of one delivery month, on the latest date
    that has all four prices, and where the difference comes from.

    Spot spread minus futures spread equals (spot Brent minus its future) minus (spot WTI minus its
    future): an identity, so the sentence states arithmetic and no cause. Returns values, a sentence
    and the spot series, or empty ones when spot prices are more than 30 days old.
    """
    rows = aligned(source, [BRENT_SPOT, CRUDE, f"ICE.BRENT.{ym}.D", f"NYMEX.WTI.{ym}.D"], 366 * HISTORY_YEARS)
    if len(rows) < 20 or rows[-1][0] < _since(30):
        return {}, "", []
    d, (bs, ws, bf, wf) = rows[-1]
    spot, fut = round(bs - ws, 6), round(bf - wf, 6)
    b_gap, w_gap = round(bs - bf, 6), round(ws - wf, 6)
    spot_pct = _rank([v for dd, v in spread_history(source, BRENT_SPOT, CRUDE) if dd <= d], spot)
    values = {
        "spot_brent": bs, "spot_wti": ws, "spot_brent_minus_wti": spot, "spot_spread_percentile": spot_pct,
        "futures_spread_on_spot_date": fut, "spot_minus_futures_spread": round(spot - fut, 6),
        "spot_brent_minus_its_future": b_gap, "spot_wti_minus_its_future": w_gap,
    }

    def side(x: float) -> str:
        return f"{abs(x):.2f} {'above' if x >= 0 else 'below'}"

    sentence = (f"Spot prices are published days later than futures. On {d}, the latest date with "
                f"both, spot Brent minus spot WTI was {spot:.2f} (percentile {spot_pct:.1f} of its last three years) "
                f"while the {ym} futures spread was {fut:.2f}. The {abs(spot - fut):.2f} difference is the gap between "
                f"spot and futures in each market: spot Brent stood {side(b_gap)} its {ym} future and spot WTI "
                f"{side(w_gap)} its own.")
    return values, sentence, [BRENT_SPOT, CRUDE]


def futures_spread(source: DataSource) -> Reading | None:
    parts = futures_spread_parts(source)
    if parts is None or parts[1][-1][0] < _since(10):
        return None
    ym, hist = parts
    d, spread = hist[-1]
    ids = [f"ICE.BRENT.{ym}.D", f"NYMEX.WTI.{ym}.D"]
    brent, wti = (dict(source.history(i, start=d - dt.timedelta(days=5)))[d] for i in ids)
    values = {"brent": brent, "wti": wti, "brent_minus_wti": spread,
              "spread_percentile": _rank([v for _, v in hist], spread), "observations": len(hist)}
    extra, context = spell(hist, "spread_", "The futures spread")
    values.update(extra)
    spot_values, spot_sentence, spot_ids = spot_vs_futures(source, ym)
    values.update(spot_values)
    context = (context + " " + spot_sentence).strip()
    return Reading(key="fspread:brent_wti", title=f"Brent minus WTI on futures, {ym} delivery", period=d,
                   units="USD/bbl", series_ids=ids + spot_ids, values=values, context=context,
                   note=(f"Both legs are the {ym} delivery contract, the nearest month both still trade, so the spread "
                         "compares like with like. The percentile ranks today against this contract pair's own "
                         "history (up to three years). Brent is NYMEX BZ, which settles against ICE Brent."))


def futures_crack_parts(source: DataSource, kind: str) -> tuple[str, list] | None:
    """A crack spread on futures of one delivery month: (delivery month, aligned rows of crude, gasoline, distillate)."""
    fronts = [front_contract(source, p) for p in ("NYMEX.WTI", "NYMEX.RBOB", "NYMEX.HO")]
    if kind not in CRACKS or not all(fronts):
        return None
    ym = max(f[1] for f in fronts)
    rows = aligned(source, [f"NYMEX.WTI.{ym}.D", f"NYMEX.RBOB.{ym}.D", f"NYMEX.HO.{ym}.D"], 366 * HISTORY_YEARS)
    return (ym, rows) if len(rows) >= 20 else None


def futures_crack(source: DataSource, kind: str) -> Reading | None:
    parts = futures_crack_parts(source, kind)
    if parts is None or parts[1][-1][0] < _since(10):
        return None
    ym, rows = parts
    d, (crude, gas, dist) = rows[-1]
    hist = [(dd, round(crack_value(kind, *v), 6)) for dd, v in rows]
    values = {
        "crack": hist[-1][1], "crude": crude, "gasoline_per_gallon": gas, "distillate_per_gallon": dist,
        "gallons_per_barrel": GALLONS_PER_BARREL,
        "crack_percentile": _rank([v for _, v in hist], hist[-1][1]), "observations": len(hist),
    }
    extra, context = spell(hist, "crack_", "The futures crack")
    values.update(extra)
    return Reading(key=f"fcrack:{kind}", title=f"{kind} crack spread on futures, {ym} delivery: WTI, RBOB, heating oil",
                   period=d, units="Dollars per Barrel",
                   series_ids=[f"NYMEX.WTI.{ym}.D", f"NYMEX.RBOB.{ym}.D", f"NYMEX.HO.{ym}.D"], values=values,
                   note=(f"All three legs are the {ym} delivery contract. {CRACK_IS[kind][0].capitalize()}; "
                         f"{CRACK_IS[kind][1]}. The percentile ranks today against "
                         "this contract set's own history (up to three years)."), context=context)


def _same_date(d: dt.date, years_back: int) -> dt.date:
    try:
        return d.replace(year=d.year - years_back)
    except ValueError:  # 29 February
        return d.replace(year=d.year - years_back, day=28)


def seasonal_points(source: DataSource, series_id: str, years: int = 5):
    """The latest date and value, and the (date, value) taken for each of the previous `years` years.

    None when the series is unknown or a year has no observation near enough. The Excel sheet for a seasonal
    reading names these same dates, so this is the one place the choice is made.
    """
    hit = source.meta(series_id)
    if hit is None or not 2 <= years <= 10:
        return None
    hist = source.history(series_id, start=_since(366 * (years + 1) + 30))
    if not hist:
        return None
    d1, v1 = hist[-1]
    window = 16 if hit.frequency == "M" else 5
    # A weekly series is matched on the report week (ISO week number), as EIA and ES.Seasonal do, so the
    # five-year average here is the same number they publish. Other series take the nearest date.
    by_week = {(d.isocalendar()[0], d.isocalendar()[1]): (d, v) for d, v in hist} if hit.frequency == "W" else {}
    year, week = d1.isocalendar()[0], d1.isocalendar()[1]
    prior = []
    for k in range(1, years + 1):
        if (year - k, week) in by_week:
            prior.append(by_week[(year - k, week)])
            continue
        target = _same_date(d1, k)
        near = min(hist, key=lambda o: abs((o[0] - target).days))
        if abs((near[0] - target).days) <= window:
            prior.append(near)
    if len(prior) < years:
        return None
    return d1, v1, prior


def seasonal(source: DataSource, series_id: str, years: int = 5) -> Reading | None:
    """Latest value against the same time of year in each of the previous `years` years."""
    points = seasonal_points(source, series_id, years)
    if points is None:
        return None
    hit = source.meta(series_id)
    d1, v1, dated = points
    prior = [v for _, v in dated]
    avg = sum(prior) / len(prior)
    values = {
        "latest": v1,
        "prior_average": round(avg, 6),
        "difference": round(v1 - avg, 6),
        "difference_pct": round((v1 - avg) / avg * 100, 6) if avg else 0.0,
        "prior_low": min(prior),
        "prior_high": max(prior),
        "years": years,
    }
    return Reading(key=f"seasonal:{series_id}:{years}", title=f"{hit.name}: latest against the same time of year, previous {years} years",
                   period=d1, units=hit.units, series_ids=[series_id], values=values,
                   note="above the range" if v1 > max(prior) else "below the range" if v1 < min(prior) else "inside the range")


def weekly(hist: History, start: dt.date, end: dt.date, step: int = WEEK_DAYS) -> History:
    """One observation a week: for `end` and every `step`-th day before it, back to `start`, the last observation
    on or before that day (and not before `start`), oldest first, each with its own date. A week without a new
    observation repeats the one before, as "the position as last reported" does. This is what a column of Excel
    cells gives when each day shows the last value reported (ES.Table with fill "ffill") and every `step`-th row
    counted back from the end is taken, which is how the sheet rebuilds the rank."""
    rows = [(x, v) for x, v in hist if start <= x <= end]
    out, day, i = [], end, len(rows) - 1
    while day >= start:
        while i >= 0 and rows[i][0] > day:
            i -= 1
        if i < 0:
            break
        out.append(rows[i])
        day -= dt.timedelta(days=step)
    return out[::-1]


def positioning_window(source: DataSource, net_id: str):
    """What a positioning reading ranks and what its weekly change is measured against:
    (one report a week over the PERCENTILE_WEEKS weeks to the latest, oldest first, by `weekly`; the date the
    window starts on; the latest report at least WEEK_AT_LEAST_DAYS older than the latest, as (date, value)).
    None when there are too few weeks. The window starts on the first report within a week of its far edge, so it
    holds PERCENTILE_WEEKS weeks at most and its first day has a value. The reading and its Excel sheet both take
    all three from here."""
    # read far enough back that a latest report some months old still has its whole window (the tester, 21 Dec
    # 2026: read from today, a report 30 days old had a window three weeks short and was labelled 156 weeks)
    recent = source.history(net_id, start=_since(WEEK_DAYS * PERCENTILE_WEEKS + 120))
    if len(recent) < 20:
        return None
    d = recent[-1][0]
    edge = d - dt.timedelta(days=WEEK_DAYS * (PERCENTILE_WEEKS - 1))        # the oldest day a week is counted for
    start = next(x for x, _ in recent if x > edge - dt.timedelta(days=WEEK_DAYS))
    sample = weekly(recent, start, d)
    earlier = [(x, v) for x, v in recent if x <= d - dt.timedelta(days=WEEK_AT_LEAST_DAYS)]
    if len(sample) < 20 or not earlier:    # (20 dated reports cannot lie within five days: the second cannot happen)
        return None
    return sample, start, earlier[-1]


def positioning(source: DataSource, market: str) -> Reading | None:
    """Managed-money futures positioning from the commitments of traders reports."""
    if market not in POSITIONING:
        return None
    label, base = POSITIONING[market]
    ids = [f"{base}.MM_Net", f"{base}.MM_Long", f"{base}.MM_Short", f"{base}.OI"]
    window = positioning_window(source, ids[0])
    if window is None:
        return None
    net, _, (before, before_value) = window
    d, latest = net[-1]
    others = [dict(source.history(sid, start=d - dt.timedelta(days=7))).get(d) for sid in ids[1:]]
    if any(o is None for o in others):
        return None
    sample = [v for _, v in net]
    days = (d - before).days
    values = {
        "managed_money_net": latest,
        "managed_money_long": others[0],
        "managed_money_short": others[1],
        "open_interest": others[2],
        "net_change_on_week": round(latest - before_value, 6),
        "days_to_compared_report": float(days),
        "net_percentile": _rank(sample, latest),
        "percentile_weeks": float(len(sample)),
    }
    extra, context = spell(net, "net_", "The net position")
    values.update(extra)
    # what the change is measured against, with its date, and any report passed over because it is closer than a
    # week: without this a reader of a twice-weekly market takes the change for the move since the report before
    compared = f"The change in the net position is measured against the report of {before}, {days} days before the latest ({d})."
    between = [x for x, _ in source.history(ids[0], start=before) if before < x < d]
    if between:
        compared += (f" {_listed(between)} {'is' if len(between) == 1 else 'are'} closer than a week to the latest and "
                     f"{'is' if len(between) == 1 else 'are'} not what the change is measured against: this market has had "
                     "more than one report in a week.")
    return Reading(key=f"positioning:{market}", title=f"{label}: managed-money positioning", period=d, units="contracts",
                   series_ids=ids, values=values,
                   note=("net_percentile ranks the latest net position among one report a week: the position as last "
                         "reported on the latest report's date and on every seventh day before it, percentile_weeks weeks "
                         "in all; net_change_on_week is the latest minus the latest report at least "
                         f"{WEEK_AT_LEAST_DAYS} days older, days_to_compared_report days before it"),
                   context=f"{compared} {context}")


def _listed(days: list[dt.date]) -> str:
    """'The report of A', 'The reports of A and B', 'The reports of A, B and C'."""
    names = [str(x) for x in days]
    if len(names) == 1:
        return f"The report of {names[0]}"
    return f"The reports of {', '.join(names[:-1])} and {names[-1]}"


# The caveat on a shorter history, in one form: prose.window_problems reads the day it begins, the days it holds and
# the years asked for out of it (prose.SHORTER), and engine._reading writes a title from it.
def shorter_text(which: str, first: dt.date, end: dt.date, years: int, what: str) -> str:
    """ "Shorter history: X begins on D, so <what> are taken over the N days since then, not over Y years." When the
    days are under half the window asked for, one sentence more: where a figure sits in so short a stretch is not
    what is usual. On 27 Dec 2026 a live answer called a Brent backwardation of 17 percent "near its three-year
    norm, at the 57.43 percentile" of 388 days, all of them inside the disruption (the adviser's question 043)."""
    days = (end - first).days
    text = f"Shorter history: {which} begins on {first}, so {what} are taken over the {days} days since then, not over {years} years."
    if days < 366 * years / 2:
        text += (" That is under half the window asked for: where the latest figure sits in so short a stretch does "
                 "not say what is usual over a longer one.")
    return text


def percentile(source: DataSource, series_id: str, years: int = 3) -> Reading | None:
    """Where the latest value sits in its own last `years` years, and when it was last this unusual."""
    hit = source.meta(series_id)
    if hit is None or not 1 <= years <= 10:
        return None
    hist = source.history(series_id, start=_since(366 * years))
    if len(hist) < 20:
        return None
    d, v = hist[-1]
    sample = [x for _, x in hist]
    mean = sum(sample) / len(sample)
    sd = (sum((x - mean) ** 2 for x in sample) / len(sample)) ** 0.5
    values = {
        "latest": v,
        "percentile": _rank(sample, v),
        "low": min(sample),
        "high": max(sample),
        "average": round(mean, 6),
        "z_score": round((v - mean) / sd, 2) if sd else 0.0,
        "observations": len(sample),
        "years": years,
    }
    extra, context = spell(hist)
    values.update(extra)
    # The window is the one the data has. A series that begins inside the window asked for is ranked against its
    # own shorter history, and the answer must not say "of its last ten years": code says so in a caveat.
    short = hist[0][0] > _since(366 * years) + dt.timedelta(days=45)
    # The title says the window the data has: "against its last 3 years" over 18 days of history contradicted the
    # reading's own counter line (found by the second reader, 23 Nov 2026).
    title = (f"{hit.name}: latest against its history since {hist[0][0]} ({(d - hist[0][0]).days} days, not the {years} years asked for)"
             if short else f"{hit.name}: latest against its last {years} years")
    return Reading(key=f"percentile:{series_id}:{years}", title=title,
                   period=d, units=hit.units, series_ids=[series_id], values=values,
                   note="percentile 0 = lowest of the window, 100 = highest", context=context,
                   counter=shorter_text(series_id, hist[0][0], d, years, "its percentile, low, high and average") if short else "")


def _arb_score(brent: float, wti: float, freight: float, m1: float, m12: float,
               spreads: list[float], freights: list[float]) -> tuple[float, float, float, str]:
    """(spread percentile, freight percentile, score from -2 to +2, verdict)."""
    spread_pct, freight_pct = _rank(spreads, round(brent - wti, 6)), _rank(freights, freight)
    parts = [(spread_pct - 50) / 50, (50 - freight_pct) / 50, max(-1.0, min(1.0, (m12 - m1) / m1 / 0.1))]
    score = round(sum(parts) / len(parts) * 2, 2)
    verdict = ("strongly favours" if score >= 1 else "tilts towards" if score >= 0.3 else
               "strongly against" if score <= -1 else "tilts against" if score <= -0.3 else "neutral for")
    return spread_pct, freight_pct, score, verdict


def _crude_arb_inputs(source: DataSource):
    """Latest date with every input, the delivery month, the inputs on that date, and the histories behind
    the percentiles. Brent and WTI are futures of one delivery month (the nearest both still trade), so the
    spread compares like with like and is as recent as the futures."""
    parts = futures_spread_parts(source)
    if parts is None:
        return None
    ym = parts[0]
    legs = aligned(source, [f"ICE.BRENT.{ym}.D", f"NYMEX.WTI.{ym}.D"], 366 * HISTORY_YEARS)
    freight = source.history(FREIGHT, start=_since(366 * HISTORY_YEARS))
    m1 = dict(source.history("ICE.BRENT.M1.D", start=_since(60)))
    m12 = dict(source.history("ICE.BRENT.M12.D", start=_since(60)))
    dates = {d for d, _ in legs} & {d for d, _ in freight} & set(m1) & set(m12)
    if not dates or len(freight) < 60 or max(dates) < _since(10):
        return None
    d = max(dates)
    spread_hist = [(dd, round(v[0] - v[1], 6)) for dd, v in legs if dd <= d]
    freight_hist = [(dd, v) for dd, v in freight if dd <= d]
    brent, wti = dict(legs)[d]
    return d, ym, brent, wti, dict(freight)[d], m1[d], m12[d], spread_hist, freight_hist


# What the arbitrage reading cannot say, by code, as the first sentence of its text. The live answer opened "The US
# crude to Europe arbitrage is not open on this indicator" and gave the limits after (the adviser's review, question
# 064; an outside reader, 27 Dec 2026: a verdict it cannot support). The model is told to open with this and to give
# no verdict, and the answer check holds both (prose._arbitrage_problems).
ARB_LIMIT = ("This reading cannot say whether the arbitrage is open: the data holds no route freight rate, no port costs and "
             "no physical differentials. It shows which way three price signs point.")
def arb_signs(spread_percentile: float, freight_percentile: float, curve_m12_minus_m1: float) -> dict[str, int]:
    """Which way each of the three price signs points for US crude exports: +1 for, -1 against, 0 neither. The
    score's own parts (`_arb_score`): a WIDE spread is for, DEAR freight against, a backwardated curve against."""
    way = lambda x: (x > 0) - (x < 0)   # noqa: E731
    return {"spread": way(spread_percentile - 50), "freight": way(50 - freight_percentile), "curve": way(curve_m12_minus_m1)}


def _arb_signs_sentence(spread_percentile: float, freight_percentile: float, curve_m12_minus_m1: float) -> str:
    """The three signs one by one, by code. A live answer put the spread at its 100.0 percentile and freight at its
    94.4 and called them "both pointing against US crude exports" (the adviser's read of a paid check, 30 Dec 2026):
    the wide spread points for them, and nothing in the reading said which way each sign points."""
    signs = arb_signs(spread_percentile, freight_percentile, curve_m12_minus_m1)
    first = {1: "points for US crude exports", -1: "points against US crude exports", 0: "points neither way"}
    then = {1: "points for them", -1: "points against them", 0: "points neither way"}
    curve = "in backwardation" if curve_m12_minus_m1 < 0 else "in contango" if curve_m12_minus_m1 > 0 else "flat"
    return (f"Each sign by itself: the Brent-WTI spread, at the {spread_percentile:.1f} percentile of its window, {first[signs['spread']]} "
            f"(a wide spread pays to ship); the freight proxy, at the {freight_percentile:.1f} percentile, {then[signs['freight']]} "
            f"(dear freight costs the trade); the Brent curve, {curve}, {then[signs['curve']]}.")


ARB_NOTE = ("A price indicator, not an executable arbitrage. +2 = wide spread, cheap freight, contango; -2 = narrow "
            "spread, dear freight, backwardation. The spread is Brent minus WTI on futures of one delivery month, ranked "
            "against that contract pair's own history (up to three years). Freight is the Breakwave tanker ETF, a proxy, "
            "not a route rate; no physical differentials or port costs are included.")


def arbitrage(source: DataSource, route: str) -> Reading | None:
    """Whether the prices favour moving a barrel from the US to Europe. No route freight rates or physical
    differentials are in the data, so this is a price indicator, not the full economics. The crude route
    uses futures of one delivery month and sets the spot spread beside it."""
    if route == "us_crude_to_europe":
        got = _crude_arb_inputs(source)
        if got is None:
            return None
        d, ym, brent, wti, fr, m1, m12, spread_hist, freight_hist = got
        spread_pct, freight_pct, score, verdict = _arb_score(
            brent, wti, fr, m1, m12, [v for _, v in spread_hist], [v for _, v in freight_hist])
        values = {
            "brent": brent, "wti": wti, "brent_minus_wti": round(brent - wti, 6), "spread_percentile": spread_pct,
            "spread_observations": len(spread_hist),
            "freight_proxy": fr, "freight_percentile": freight_pct,
            "curve_M1": m1, "curve_M12": m12, "curve_M12_minus_M1": round(m12 - m1, 6),
            "score": score, "percentile_years": HISTORY_YEARS,
        }
        s_extra, s_context = spell(spread_hist, "spread_", "The futures spread")
        f_extra, f_context = spell(freight_hist, "freight_", "The freight proxy")
        values.update(s_extra)
        values.update(f_extra)
        spot_values, spot_sentence, spot_ids = spot_vs_futures(source, ym)
        values.update(spot_values)
        return Reading(
            key=f"arb:{route}",
            title=f"US crude to Europe, price indicator: Brent-WTI on {ym} futures, tanker freight proxy, Brent curve",
            period=d, units="Dollars per Barrel (prices); USD, the ETF's closing price (freight proxy); percent (percentiles)",
            series_ids=[f"ICE.BRENT.{ym}.D", f"NYMEX.WTI.{ym}.D", FREIGHT, "ICE.BRENT.M1.D", "ICE.BRENT.M12.D"] + spot_ids,
            values=values, note=f"score {verdict} US crude exports: " + ARB_NOTE,
            context=" ".join(x for x in (ARB_LIMIT, _arb_signs_sentence(spread_pct, freight_pct, m12 - m1), s_context, f_context,
                                         spot_sentence) if x))
    if route == "distillate_us_to_europe":
        rows = aligned(source, [GASOIL, NYH_DIESEL], 366 * HISTORY_YEARS)
        if len(rows) < 60 or rows[-1][0] < _since(60):
            return None
        d, (gasoil_t, nyh) = rows[-1]
        hist = [(dd, round(v[0] / GALLONS_PER_TONNE_GASOIL - v[1], 6)) for dd, v in rows]
        gasoil_gal = gasoil_t / GALLONS_PER_TONNE_GASOIL
        values = {
            "ice_gasoil_per_tonne": gasoil_t, "ice_gasoil_per_gallon": round(gasoil_gal, 6),
            "new_york_diesel_per_gallon": nyh, "europe_minus_us_per_gallon": hist[-1][1],
            "difference_percentile": _rank([v for _, v in hist], hist[-1][1]),
            "gallons_per_tonne": GALLONS_PER_TONNE_GASOIL, "percentile_years": HISTORY_YEARS,
        }
        extra, context = spell(hist, "difference_", "The Europe-minus-US gap")
        values.update(extra)
        return Reading(
            key=f"arb:{route}", title="Distillate, US to Europe: ICE gasoil against New York Harbor diesel",
            period=d, units="Dollars per Gallon (difference); Dollars per Tonne (gasoil)",
            series_ids=[GASOIL, NYH_DIESEL], values=values,
            note=("europe_minus_us is the price gap a cargo would earn before freight; a high percentile means Europe is "
                  "paying up relative to the last three years. ICE gasoil is a futures price, New York diesel a spot "
                  "price; no freight is included."), context=context)
    return None


def _num(x: float) -> str:
    return f"{x:+g}"


def arbitrage_scenario(source: DataSource, route: str, brent_change: float, wti_change: float,
                       freight_change_pct: float) -> Reading | None:
    """What the US-crude-to-Europe score would be if prices moved: a what-if, not an observation."""
    if route != "us_crude_to_europe" or not (abs(brent_change) <= 50 and abs(wti_change) <= 50 and abs(freight_change_pct) <= 90):
        return None
    got = _crude_arb_inputs(source)
    if got is None:
        return None
    d, ym, brent, wti, fr, m1, m12, spread_hist, freight_hist = got
    spreads, freights = [v for _, v in spread_hist], [v for _, v in freight_hist]
    o_spread_pct, o_freight_pct, o_score, _ = _arb_score(brent, wti, fr, m1, m12, spreads, freights)
    brent2, wti2, fr2 = brent + brent_change, wti + wti_change, fr * (1 + freight_change_pct / 100)
    s_spread_pct, s_freight_pct, s_score, verdict = _arb_score(brent2, wti2, fr2, m1, m12, spreads, freights)
    values = {
        "brent_change": brent_change, "wti_change": wti_change, "freight_change_pct": freight_change_pct,
        "observed_brent_minus_wti": round(brent - wti, 6), "observed_spread_percentile": o_spread_pct,
        "observed_freight_proxy": fr, "observed_freight_percentile": o_freight_pct, "observed_score": o_score,
        "scenario_brent": round(brent2, 6), "scenario_wti": round(wti2, 6),
        "scenario_brent_minus_wti": round(brent2 - wti2, 6), "scenario_spread_percentile": s_spread_pct,
        "scenario_freight_proxy": round(fr2, 6), "scenario_freight_percentile": s_freight_pct,
        "scenario_score": s_score, "score_change": round(s_score - o_score, 2),
    }
    return Reading(
        key=f"scenario:arb:{route}:{_num(brent_change)}:{_num(wti_change)}:{_num(freight_change_pct)}",
        title="What if: US crude to Europe with changed prices",
        period=d, units="Dollars per Barrel (prices); USD, the ETF's closing price (freight proxy); percent (percentiles)",
        series_ids=[f"ICE.BRENT.{ym}.D", f"NYMEX.WTI.{ym}.D", FREIGHT, "ICE.BRENT.M1.D", "ICE.BRENT.M12.D"],
        values=values, hypothetical=True,
        note=(f"Hypothetical. The stated changes are applied to the {ym} futures prices of {d} and the score is "
              f"recomputed against the same history; the curve is left as it is. In the scenario the score {verdict} US crude "
              "exports. " + ARB_NOTE),
        context="Numbers labelled scenario are not market observations; numbers labelled observed are.")


def crack_scenario(source: DataSource, kind: str, crude_change: float, gasoline_change_pct: float,
                   distillate_change_pct: float) -> Reading | None:
    """What a crack spread would be if crude or products moved: a what-if, not an observation."""
    if kind not in CRACKS or not (abs(crude_change) <= 50 and abs(gasoline_change_pct) <= 90 and abs(distillate_change_pct) <= 90):
        return None
    rows = aligned(source, [CRUDE, GASOLINE, DISTILLATE], 366 * HISTORY_YEARS)
    if len(rows) < 60 or rows[-1][0] < _since(60):
        return None
    d, (crude, gas, dist) = rows[-1]
    sample = [crack_value(kind, *v) for _, v in rows]
    observed = round(crack_value(kind, crude, gas, dist), 6)
    crude2, gas2, dist2 = crude + crude_change, gas * (1 + gasoline_change_pct / 100), dist * (1 + distillate_change_pct / 100)
    scenario = round(crack_value(kind, crude2, gas2, dist2), 6)
    values = {
        "crude_change": crude_change, "gasoline_change_pct": gasoline_change_pct, "distillate_change_pct": distillate_change_pct,
        "observed_crack": observed, "observed_crack_percentile": _rank(sample, observed),
        "scenario_crude": round(crude2, 6), "scenario_gasoline_per_gallon": round(gas2, 6),
        "scenario_distillate_per_gallon": round(dist2, 6),
        "scenario_crack": scenario, "scenario_crack_percentile": _rank(sample, scenario),
        "crack_change": round(scenario - observed, 6),
    }
    return Reading(
        key=f"scenario:crack:{kind}:{_num(crude_change)}:{_num(gasoline_change_pct)}:{_num(distillate_change_pct)}",
        title=f"What if: {kind} crack spread with changed prices", period=d, units="Dollars per Barrel",
        series_ids=[CRUDE, GASOLINE, DISTILLATE], values=values, hypothetical=True,
        note=(f"Hypothetical. The stated changes are applied to the spot prices of {d}; percentiles rank against the "
              "last three years of the observed crack."),
        context="Numbers labelled scenario are not market observations; numbers labelled observed are.")


# The desk's watchlist: what "what moved?" looks across. Labels carry no digits, so they never
# collide with the number-tracing rule.
WATCHLIST = [
    ("WTI spot", "PET.RWTC.D"),
    ("Brent spot", "PET.RBRTE.D"),
    ("Brent front-month future", "ICE.BRENT.M1.D"),
    ("Henry Hub gas", "NG.RNGWHHD.D"),
    ("Gulf Coast gasoline", "PET.EER_EPMRU_PF4_RGC_DPG.D"),
    ("New York heating oil", "PET.EER_EPD2F_PF4_Y35NY_DPG.D"),
    ("ICE gasoil", "ICE.GASOIL.M1.D"),
    ("Tanker freight proxy", "SHIP.BWET.D"),
    ("US commercial crude stocks", "PET.WCESTUS1.W"),
    ("Cushing crude stocks", "PET.W_EPC0_SAX_YCUOK_MBBL.W"),
    ("US gasoline stocks", "PET.WGTSTUS1.W"),
    ("US distillate stocks", "PET.WDISTUS1.W"),
    ("US refinery utilisation", "PET.WPULEUS3.W"),
    ("US crude production", "PET.WCRFPUS2.W"),
    ("EU gas storage fullness", "AGSI.EU.FULL_PCT.D"),
    ("US rig count", "BH.United_States.Total.W"),
    ("WTI fund net position", "CFTC.WTI.MM_Net"),
    ("Brent fund net position", "ICE_COT.BRENT.MM_Net"),
]
SURPRISE_WINDOWS = {"week": 7, "month": 30}
SURPRISE_YEARS, SURPRISE_TOP, STALE_DAYS = 2, 5, 21


def _window_changes(hist: History, days: int) -> list[float]:
    """Each observation minus the last one at least `days` earlier."""
    out, i = [], 0
    for j, (d, v) in enumerate(hist):
        while i + 1 < j and hist[i + 1][0] <= d - dt.timedelta(days=days):
            i += 1
        if j and hist[i][0] <= d - dt.timedelta(days=days):
            out.append(v - hist[i][1])
    return out


def _unusual_moves(source: DataSource, days: int) -> list[tuple]:
    """(abs z, label, series id, units, latest (date, value), change, z) for every fresh watchlist series."""
    found = []
    for label, sid in WATCHLIST:
        hit = source.meta(sid)
        hist = source.history(sid, start=_since(366 * SURPRISE_YEARS + days)) if hit else []
        changes = _window_changes(hist, days)
        if len(changes) < 30 or hist[-1][0] < _since(STALE_DAYS):
            continue
        mean = sum(changes) / len(changes)
        sd = (sum((c - mean) ** 2 for c in changes) / len(changes)) ** 0.5
        if sd:
            z = (changes[-1] - mean) / sd
            found.append((abs(z), label, sid, hit.units, hist[-1], changes[-1], z))
    return sorted(found, reverse=True)


def surprises(source: DataSource, window: str) -> Reading | None:
    """The watchlist moves that are most unusual against their own history. There are no consensus forecasts in
    the data, so a surprise here is a move that is large for that series, not a miss against expectations."""
    if window not in SURPRISE_WINDOWS:
        return None
    days = SURPRISE_WINDOWS[window]
    top = _unusual_moves(source, days)[:SURPRISE_TOP]
    if not top:
        return None
    values, parts = {}, []
    for _, label, sid, units, (d, v), change, z in top:
        values[f"{label}: latest"] = v
        values[f"{label}: change"] = round(change, 6)
        values[f"{label}: z-score"] = round(z, 2)
        parts.append(f"{label} ({units}, {d.isoformat()})")
    return Reading(
        key=f"surprises:{window}", title=f"Most unusual moves over a {window}, from a watchlist of {len(WATCHLIST)} series",
        period=max(t[4][0] for t in top), units="each series in its own units", series_ids=[t[2] for t in top], values=values,
        note=(f"Change over {days} days, ranked by z-score against two years of {days}-day changes in the same series; "
              "beyond plus or minus two is unusual. Not a miss against forecasts: the data holds no consensus. "
              "Units and dates: " + "; ".join(parts) + "."))


WATCH_STOCKS = [("US commercial crude stocks", "PET.WCESTUS1.W"), ("US gasoline stocks", "PET.WGTSTUS1.W"),
                ("US distillate stocks", "PET.WDISTUS1.W")]
WATCH_PAIRS = [("Brent spot", BRENT_SPOT, "WTI spot", CRUDE), ("Gulf Coast gasoline", GASOLINE, "WTI spot", CRUDE)]


def _pct_change(hist: History, days: int) -> float | None:
    if not hist:
        return None
    d, v = hist[-1]
    base = [x for dd, x in hist if dd <= d - dt.timedelta(days=days)]
    return round((v - base[-1]) / base[-1] * 100, 2) if base and base[-1] else None


WATCH_DUE_DAYS, WATCH_DUE_MOST = 7, 6


def _due_this_week(source: DataSource) -> str:
    """The releases on the server's calendar in the next seven days, each with its day, or "" when none or the calendar
    cannot be read. Dates only: the label and the day as the server gives them."""
    from .engine import _positions_dated
    from .releases import from_publisher, holiday_in_the_way
    from .sources import ServerError
    try:
        doc = source.action("upcoming_events", {"days": WATCH_DUE_DAYS})
    except ServerError:
        return ""
    events = [e for e in ((doc or {}).get("events") or []) if isinstance(e, dict)] if isinstance(doc, dict) else []
    said: list[str] = []
    for e in events:
        e = _positions_dated(e)   # "(Monday positions)" -> "(positions of 2026-12-28)", as the calendar reading writes it
        label, day = str(e.get("label") or "").strip(), str(e.get("date") or e.get("day") or "")[:10]
        if not (label and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)):
            continue
        item = f"{label} on {day}"
        hit = None if from_publisher(e) else holiday_in_the_way(dt.date.fromisoformat(day))
        if hit:     # a usual weekday, not the publisher's own date, beside a US public holiday: the day may move
            item += f" (listed by its usual day, beside {hit[1]}, a US public holiday: the day may move)"
        if item not in said:
            said.append(item)
    more = f"; and {len(said) - WATCH_DUE_MOST} more" if len(said) > WATCH_DUE_MOST else ""
    return "; ".join(said[:WATCH_DUE_MOST]) + more


def watch(source: DataSource, window: str) -> Reading | None:
    """What a desk should look at: unusual moves, stretched positioning, curve change, stocks outside their
    seasonal range, and markets that usually move together going separate ways. A list of flags, each a
    fact from the data; it ranks nothing by importance and predicts nothing."""
    if window not in SURPRISE_WINDOWS:
        return None
    days = SURPRISE_WINDOWS[window]
    values: dict[str, float] = {}
    flags: list[str] = []
    ids: list[str] = []
    latest = None

    for _, label, sid, units, (d, v), change, z in _unusual_moves(source, days)[:3]:
        if abs(z) >= 1.5:
            values[f"{label}: change"] = round(change, 6)
            values[f"{label}: z-score"] = round(z, 2)
            flags.append(f"{label} moved {change:+.2f} {units} (z-score {z:+.2f}, to {d})")
            ids.append(sid)
            latest = max(latest or d, d)

    for market, (label, base) in POSITIONING.items():
        r = positioning(source, market)
        if r and (r.values["net_percentile"] >= 90 or r.values["net_percentile"] <= 10):
            values[f"{label}: fund net percentile"] = r.values["net_percentile"]
            side = "long" if r.values["net_percentile"] >= 90 else "short"
            flags.append(f"funds are stretched {side} in {label} (net position at the {r.values['net_percentile']:.1f} "
                         f"percentile of three years, report of {r.period})")
            ids.append(f"{base}.MM_Net")
            latest = max(latest or r.period, r.period)

    c = curve(source, "brent")
    if c:
        n = len(CURVES["brent"][1])
        now, was = c.values[f"M1_minus_M{n}"], c.values.get(f"M1_minus_M{n}_a_week_earlier")
        values["Brent curve: front minus back"] = now
        if was is not None:
            values["Brent curve: front minus back a week earlier"] = was
            if abs(now - was) >= 1:
                flags.append(f"the Brent curve front-minus-back spread went from {was:.2f} to {now:.2f} in a week ({c.note})")
        ids.append("ICE.BRENT.M1.D")
        latest = max(latest or c.period, c.period)

    for label, sid in WATCH_STOCKS:
        s = seasonal(source, sid, 5)
        if s and s.note != "inside the range":
            values[f"{label}: against five-year average, pct"] = round(s.values["difference_pct"], 2)
            flags.append(f"{label} are {s.note.replace('the range', 'their five-year range')} for the time of year "
                         f"({s.values['difference_pct']:+.2f}% against the average, week of {s.period})")
            ids.append(sid)
            latest = max(latest or s.period, s.period)

    for la, a, lb, b in WATCH_PAIRS:
        pa = _pct_change(source.history(a, start=_since(days + 40)), days)
        pb = _pct_change(source.history(b, start=_since(days + 40)), days)
        if pa is not None and pb is not None and (pa * pb < 0 or abs(pa - pb) >= 3):
            values[f"{la}: change pct"] = pa
            values[f"{lb}: change pct against {la}"] = pb
            flags.append(f"{la} and {lb} parted ways over the {window}: {pa:+.2f}% against {pb:+.2f}%")
            ids += [a, b]

    if latest is None:
        return None
    values["flags"] = len(flags)
    context = ("Flags, in no order of importance: " + "; ".join(flags) + "." if flags
               else f"Nothing on the watchlist is outside its usual range over the {window}.")
    # What is due: a watch list is also the week's calendar. A live answer gave the flags and the patterns and no word
    # of the EIA and CFTC reports due two days later (the adviser's answer review, question 093, 28 Dec 2026; idea 507).
    due = _due_this_week(source)
    if due:
        context += " Scheduled in the next seven days: " + due + "."
    return Reading(
        key=f"watch:{window}", title=f"What to watch: flags from prices, stocks, the curve and positioning over a {window}",
        period=latest, units="each item in its own units", series_ids=list(dict.fromkeys(ids)), values=values,
        note=("A flag is a fact from the data that is outside its usual range: an unusual move, a stretched position, "
              "a curve that changed shape, stocks outside their five-year range, or two related prices diverging. "
              "No forecasts, no news, no ranking by importance."),
        context=context)


# Days a series may trail today before an answer must say so, by how often it is published.
# Daily allows a weekend and a holiday; weekly allows a holiday-delayed release; monthly data
# is published two to three months in arrears.
STALE_AFTER_DAYS = {"D": 4, "W": 14, "M": 100, "Q": 200, "A": 800}


def stale_inputs(source: DataSource, series_ids: list[str]) -> str:
    """A sentence naming every series whose latest value is older than its publishing rhythm allows,
    or "" when all are current. Written by code and added to the answer's caveats by the validator,
    so a week-old spot price cannot pass as today's."""
    today = clock.today()
    behind: dict[dt.date, list[str]] = {}
    for sid in dict.fromkeys(series_ids):
        hit = source.meta(sid)
        freq = (hit.frequency if hit else "") or sid.rsplit(".", 1)[-1]
        limit = STALE_AFTER_DAYS.get(freq)
        # The last value of the WHOLE series, as agent.read_fact reads it. Until 22 Dec 2026 only the last 900 days
        # were read and a series with no row there was passed over, so a series that ended years ago got no caveat
        # at all: PET.RCLC1.D, last value 86.91 on 2024-04-05, was "checked" with no word that it is old (the tester;
        # 167,907 of the 352,720 series the Librarian reads ended more than 900 days ago). The older a series, the
        # more it needs the sentence. The recent rows are read first because they are the cheap read and nearly
        # always enough: when there are any, their last one is the last of the series.
        hist = (source.history(sid, start=today - dt.timedelta(days=900)) or source.history(sid)) if limit else []
        if not hist:
            continue
        # A quarter's value is dated by the quarter's first day, and it is not out before the quarter has ended:
        # its age counts from the quarter's END (the tester, 21 Dec 2026: a 2026Q2 value read "ends on 2026-04-01
        # (264 days ago)" in December, a normal publishing lag flagged, and a date on which nothing ended).
        last = quarter_end(hist[-1][0]) if is_quarterly(sid) else hist[-1][0]
        if (today - last).days > limit:
            behind.setdefault(last, []).append(sid)
    if not behind:
        return ""
    # Said by what the series are, not by their IDs (28 Dec 2026): "PORTWATCH.BABELMANDEB.TANKERS.D,
    # PORTWATCH.GOODHOPE.TANKER_DWT.D, ... and 1 more end on 2026-12-20" stood under 19 of 30 answers of a paid check;
    # the IDs are in the tables under the answer, each with its own date.
    from .sources import in_words
    parts = []
    for d in sorted(behind)[:3]:
        ids = behind[d]
        names = in_words(ids)
        verb = "ends" if len(ids) == 1 else "end"
        quarters = [s for s in ids if is_quarterly(s)]
        if quarters and len(quarters) == len(ids):
            parts.append(f"{names} {verb} with {quarter_label(d)} (that quarter ended {(today - d).days} days ago)")
        else:
            parts.append(f"{names} {verb} on {d} ({(today - d).days} days ago)")
    more = f"; {len(behind) - 3} more dates not listed" if len(behind) > 3 else ""
    return f"Not current as of {today}: " + "; ".join(parts) + more + "."


# Datasets whose quarterly and annual tables are the publisher's own estimates and forecasts: OPEC's monthly report
# and the IEA's. A quarter or a year in them is filled in before it has ended, and the tables run a year ahead.
FORECAST_TABLES = ("OPEC", "IEA")


def is_forecast_table(series_id: str) -> bool:
    """A quarterly or annual series of one of those tables."""
    sid = str(series_id)
    return sid.split(".", 1)[0] in FORECAST_TABLES and period_end(sid, dt.date(2000, 1, 1)) is not None


def estimates(source: DataSource, series_ids) -> str:
    """The caveat for a figure of a publisher's forecast table: that its latest period shown has not ended, so it
    is an estimate and not a measurement, and that the table runs further than is shown. "" when neither is so.

    Values dated after today are never shown (sources._clean), which is right. Two things followed that were not
    (the adviser's questions and the tester, 23 Dec 2026). A reading said "the latest period is 2026Q4" of a table
    that runs to 2027Q4, and an answer repeated it as a fact about the table. And a quarter or a year is dated by
    its first day, so ON 1 JANUARY the whole of the new year becomes "the latest" with no new report: OPEC's world
    demand goes from 105.64 to 108.20 mb/d, a forecast for all of 2027, and a year's change to it would read as
    growth that has happened. Code says both; the model cannot leave it out."""
    today = clock.today()
    groups: dict[tuple[str, bool, str], list[str]] = {}
    for sid in dict.fromkeys(series_ids):
        if not is_forecast_table(sid):
            continue
        hist = source.history(sid, start=today - dt.timedelta(days=800))
        if not hist:
            continue
        shown = hist[-1][0]
        running = period_end(sid, shown) >= today
        later = sources.ahead(source, sid)
        runs_to = period_label(sid, later[-1][0]) if later else ""
        if running or runs_to:
            groups.setdefault((period_label(sid, shown), running, runs_to), []).append(sid)
    if not groups:
        return ""
    parts = []
    for (label, running, runs_to), ids in list(groups.items())[:3]:
        names = ", ".join(ids[:4]) + (f" and {len(ids) - 4} more" if len(ids) > 4 else "")
        text = f"{names}: the latest period shown is {label}"
        if running:
            text += (", which has not ended, so its figure is the publisher's estimate for the whole period, "
                     "and a change to it is not growth that has happened")
        if runs_to:
            text += f"; the table runs to {runs_to}, and the later periods are forecasts that are not shown"
        parts.append(text)
    left = sum(len(ids) for ids in list(groups.values())[3:])
    more = f". {left} more series of such tables not listed" if left else ""
    return ESTIMATE + ". ".join(parts) + more + "."


ESTIMATE = "Estimate, not a measurement: "

# ---- a count from broadcast positions ------------------------------------------------------------------------
#
# IMF PortWatch counts ships by the positions they broadcast (AIS). A ship that goes dark, sailing with its
# transponder off or with a falsified position, is not in the count (the owner, 27 Dec 2026: "the fact that
# portwatch misses where tankers stop using AIS to go dark"). On 27 Dec 2026 the owner asked the public page "Is tanker traffic
# through Hormuz normal?" and was told "No, it is not normal: Hormuz tanker transits were 0.0 vessels/day on
# 2026-12-20", from that count alone: on that day UKMTO, which counts from ship reports too, corroborated 33
# transits where PortWatch saw 3 vessels and no tanker. The answer said nothing of what the count cannot see.
# Code says it now, under every answer that shows such a figure.
POSITION_COUNT = "Counted from broadcast positions: "
POSITION_DATASET = "PORTWATCH."
HORMUZ = "PORTWATCH.HORMUZ."
UKMTO_ALL = "UKMTO.HORMUZ.TOTAL.D"
UKMTO_TANKERS = "UKMTO.HORMUZ.TANKERS.W"


def position_counts(series_ids) -> str:
    """The caveat for figures of IMF PortWatch: what a count from broadcast positions cannot see, and, where one of
    them is of the Strait of Hormuz, the count that holds more. "" when no such series is among them. No figure and
    no date: it is true whatever the day's numbers are."""
    ids = [s for s in dict.fromkeys(str(x) for x in series_ids) if s.startswith(POSITION_DATASET)]
    if not ids:
        return ""
    # 28 Dec 2026: without the series IDs and in fewer words (68 words under each such answer of a paid check). What
    # it says is the same: the count is of broadcast positions, a dark ship is not in it, and UKMTO sees more at Hormuz.
    text = (f"{POSITION_COUNT}IMF PortWatch counts ships by the positions they broadcast (AIS). A ship that goes dark, with "
            "its transponder off or its position falsified, is not counted, so the figure is a minimum.")
    if any(s.startswith(HORMUZ) for s in ids):
        text += " At Hormuz, UKMTO's corroborated transits, also a minimum, hold transits this count cannot see."
    return text

US_STOCKS = "PET.WCESTUS1.W"
THESES = ("crude_tightness",)
BASE_RATE_YEARS = 8
GROUPS = {"structure": "Time structure", "stocks": "US crude stocks", "refining": "Refining demand",
          "sentiment": "Sentiment (shown, not counted)"}


def _week_index(hist: History) -> dict[tuple[int, int], int]:
    return {(d.isocalendar()[0], d.isocalendar()[1]): i for i, (d, _) in enumerate(hist)}


def _gap_4w(hist: History, idx: dict, i: int, years: int = 5) -> tuple[float, float, float] | None:
    """The change over four reports to observation i, the average change over the same four weeks in
    the previous years, and the gap between them as a percentage of the level."""
    d, v = hist[i]
    y, w = d.isocalendar()[0], d.isocalendar()[1]
    prior = [idx.get((y - k, w)) for k in range(1, years + 1)]
    if i < 4 or any(q is None or q < 4 for q in prior):
        return None
    chg = v - hist[i - 4][1]
    usual = sum(hist[q][1] - hist[q - 4][1] for q in prior) / years
    return chg, usual, (chg - usual) / v * 100


def _verdict(x: float, lo: float, hi: float, tight_when: str) -> int:
    tight = x > hi if tight_when == "high" else x < lo
    loose = x < lo if tight_when == "high" else x > hi
    return 1 if tight else -1 if loose else 0


def _base_rate(hist: History, metric, lo: float, hi: float, tight_when: str, step: int = 1) -> tuple[dict[str, float], str]:
    """How often this line has read tight and loose over the last eight years, by the same rule and
    with only the data available on each date. A line that reads tight most of the time is weak
    evidence when it reads tight today; printing its record lets the reader discount it."""
    start = _since(366 * BASE_RATE_YEARS)
    seen = [_verdict(x, lo, hi, tight_when) for i in range(0, len(hist), step)
            if hist[i][0] >= start and (x := metric(i)) is not None]
    if len(seen) < 52:
        return {}, ""
    tight, loose = round(seen.count(1) / len(seen) * 100, 1), round(seen.count(-1) / len(seen) * 100, 1)
    first = next(d for d, _ in hist if d >= start)
    return ({"tight_share_pct": tight, "loose_share_pct": loose},
            f"; since {first} this line has read tight {tight:.0f}% of the time and loose {loose:.0f}%")


def _scored(name: str, group: str, text: str, x: float, lo: float, hi: float, tight_when: str, date: dt.date,
            ids: list[str], values: dict[str, float], base: tuple[dict[str, float], str] = ({}, ""), short: str = "") -> dict:
    """One line of evidence. Outside the band lo..hi it reads tight or loose; `beyond` is how far
    outside, in widths of the band, so lines can be ordered by strength. `short`: its figure in a few words, for
    the line under the answer that names the lines against the balance (`against_the_balance`)."""
    beyond = ((x - hi) if x > hi else (lo - x) if x < lo else 0.0) / (hi - lo)
    values = dict(values, **{f"{name}_{k}": v for k, v in base[0].items()})
    return {"name": name, "group": group, "text": text + base[1] + ")", "verdict": _verdict(x, lo, hi, tight_when),
            "beyond": beyond, "date": date, "ids": ids, "values": values, "short": short}


# The line under a scorecard answer that names the lines pointing against its balance (David, 29 Dec 2026: "what can
# we do about making the answer more concise and readable?"). It gave each such line's whole text, thresholds and
# record included: 95 of the 249 words of the live answer to "Is the crude market tight?" that day, the stock
# figures of the summary said again. Now each line by its name, its verdict and its figure in a few words; the
# thresholds and the record stay in the reading's context and the workbook's scorecard tab. A line with no short
# form keeps its whole text.
LINE_NAMES = {
    "wti_curve": "the WTI futures curve", "wti_spot_premium": "WTI spot against its future",
    "brent_spot_premium": "Brent spot against its future", "us_stocks_4w": "US crude stocks over four weeks",
    "brent_curve": "the Brent 12-month curve", "us_stocks": "US commercial crude stocks for the time of year",
    "cushing_stocks": "Cushing crude stocks", "refinery_utilisation": "US refinery utilisation",
    "crack": "the 3-2-1 crack spread", "fund_positioning": "fund positioning in WTI (sentiment, not counted)",
}
# a server line's figure in a few words, by the measure its rule reads
MEASURE_SHORT = {
    "m1_m12": "M12 minus M1 of {x} dollars a barrel", "crude_seasonal_pctl": "seasonal percentile {x}",
    "cushing_z": "z-score {x}", "refinery_util": "{x}% of capacity",
    "refinery_util_pctl": "percentile {x} of the same week in the ten prior years", "crack_321_z": "z-score {x}",
    "wti_mm_pctl": "percentile {x}",
}


def against_the_balance(lines: list[dict], word: dict[int, str]) -> str:
    """'Against the balance of the evidence: ...' for the lines that point the other way, or '' for none."""
    if not lines:
        return ""
    parts = [f"{LINE_NAMES[ln['name']]} reads {word[ln['verdict']]} ({ln['short']})" if ln.get("short") and ln["name"] in LINE_NAMES
             else ln["text"] for ln in lines]
    return "Against the balance of the evidence: " + "; ".join(parts) + "."


def _side(x: float, up: str = "above", down: str = "below") -> str:
    return up if x >= 0 else down


# Lines the server's signal catalogue already scores (David, 21 Nov 2026: "one definition, the server's"). The
# metric is the server's, from its live snapshot, and the verdict is the server's own evaluation of the named
# signals, so the scorecard and get_signals cannot disagree. Before, these lines had definitions of their own: a
# public answer said "US crude stocks neutral" (3.4% below the five-year average, inside a 5% band) beside the
# server's "crude stocks at a seasonal percentile of 0" (the lowest of the same five weeks: crude_undersupplied).
SERVER_LINES = (
    # name, group, server metric, signal that reads tight, signal that reads loose (None: no such signal), what it is
    ("brent_curve", "structure", "m1_m12", "steep_backwardation", "steep_contango",
     "Brent 12-month curve, M12 minus M1 in dollars per barrel (negative is backwardation)"),
    ("us_stocks", "stocks", "crude_seasonal_pctl", "crude_undersupplied", "crude_oversupplied",
     "US commercial crude stocks, seasonal percentile (the level against the same week of the last five years)"),
    ("cushing_stocks", "stocks", "cushing_z", "cushing_tight", "cushing_full",
     "Cushing crude stocks, z-score against about five years of weekly values"),
    ("refinery_utilisation", "refining", "refinery_util", "refinery_strong", "refinery_weak",
     "US refinery utilisation, percent of capacity"),
    ("crack", "refining", "crack_321_z", "crack_extreme", None,
     "3-2-1 crack spread, z-score against about five years of trading days"),
    ("fund_positioning", "sentiment", "wti_mm_pctl", "wti_specs_extended", "wti_specs_short",
     "Fund positioning in WTI, a measure of sentiment and not of barrels: managed-money net, percentile of about "
     "five years of weekly values"),
)
_OP_WORD = {">": "above", "<": "below", ">=": "at or above", "<=": "at or below"}
# A line whose server rule reads ANOTHER measure than the one listed above. The first case, 28 Dec 2026: the server's
# refinery_strong and refinery_weak were "utilisation above 92%" and "below 85%", lines that follow the season (true
# in half of the weeks of a third quarter, in 8% of those of a first), and are to read utilisation against the same
# week of the ten prior years. The line's figure and its thresholds must be of ONE measure: this scorecard printed
# the level beside the rule's thresholds, and would have said "96.9 ... tight when above 90" on the day the server
# changed. So the line reads the measure the server's rule names. Listed here: what to call it, and what kind of
# figure it is (for a typed row of the workbook). A measure with no words here leaves the line out.
OTHER_MEASURES: dict[tuple[str, str], tuple[str, str]] = {
    ("refinery_utilisation", "refinery_util_pctl"):
        ("US refinery utilisation, percentile against the same week of the ten prior years", "a percentile of the season"),
}


def line_measure(schema: dict, name: str, key: str, tight: str, loose: str | None, what: str) -> tuple[str, str] | None:
    """(metric key, what it is) of the measure the server's signals for this line read: the listed one while the
    rules name it (or name none: an older catalogue), another one this module has words for, else None."""
    keys = {(schema.get(sig) or {}).get("key") for sig in (tight, loose) if sig} - {None}
    if not keys or keys == {key}:
        return key, what
    if len(keys) == 1:
        other = OTHER_MEASURES.get((name, next(iter(keys))))
        if other:
            return next(iter(keys)), other[0]
    return None
# The four lines with no server signal: the band (low, high) outside which a line reads tight or loose, and which
# side is tight. Stated once: evidence() scores with them and the scorecard tab of the workbook (excel.py) writes
# the same numbers into its threshold rows.
OWN_BANDS: dict[str, tuple[float, float, str]] = {
    "wti_curve": (-2, 2, "high"),            # M1 minus M12, percent of M1
    "wti_spot_premium": (-1, 1, "high"),     # spot minus its own future, dollars a barrel
    "brent_spot_premium": (-1, 1, "high"),
    "us_stocks_4w": (-2, 2, "low"),          # the four-week change minus its usual, percent of stocks
}


def _server_lines(source: DataSource) -> list[dict]:
    """The scorecard lines the server scores, or [] when its snapshot or catalogue cannot be read: no fallback to a
    definition of our own."""
    from .engine import _last_date, _num, _schema, _thresholds, live_evaluation
    from .sources import ServerError
    try:
        body, doc, _ = live_evaluation(source)
    except ServerError:
        return []
    schema, metrics_ = _schema(source), body["metrics"]
    active, allsig = set(doc.get("active") or []), doc.get("signals") or {}
    out = []
    for name, group, listed, tight, loose, listed_what in SERVER_LINES:
        measure = line_measure(schema, name, listed, tight, loose, listed_what)
        if measure is None:
            continue
        key, what = measure
        x = _num(metrics_.get(key))
        specs = [(sig, schema.get(sig)) for sig in (tight, loose) if sig]
        if x is None or not all(spec and _num(spec.get("threshold")) is not None for _, spec in specs):
            continue
        ids = sorted({sid for _, spec in specs for sid in ((spec.get("source_hint") or {}).get("series_ids") or [])})
        try:
            date = _last_date(source, ids) if ids else clock.today()
        except Exception:  # noqa: BLE001 - a metric whose series cannot be read is still the server's value
            date = clock.today()
        rules = "; ".join(f"{word} when {_OP_WORD.get(spec.get('op'), spec.get('op'))} {float(spec['threshold']):g} ({sig})"
                          for (sig, spec), word in zip(specs, ("tight", "loose")))
        if not loose:
            rules += "; the server has no signal for the other side, so this line reads tight or neutral"
        verdict = 1 if tight in active else -1 if loose and loose in active else 0
        fired = tight if verdict == 1 else loose if verdict == -1 else None
        beyond = (_num((allsig.get(fired) or {}).get("score")) or 0.0) if fired else 0.0
        values = {f"metric.{key}": x, **_thresholds(schema, [s for s, _ in specs])}
        # the rule reads another measure than the listed one: the listed figure (the level) is said beside it when
        # the snapshot has it, as a figure of its own and never beside the thresholds
        level = _num(metrics_.get(listed)) if key != listed else None
        beside = ""
        if level is not None:
            values[f"metric.{listed}"] = level
            beside = f"; {listed_what}: {round(level, 2):g}"
        out.append({"name": name, "group": group, "verdict": verdict, "beyond": beyond, "date": date, "ids": ids,
                    "values": values, "signal": fired, "key": key,
                    "short": MEASURE_SHORT[key].format(x=f"{round(x, 2):g}") if key in MEASURE_SHORT else "",
                    "text": f"{what}: {round(x, 2):g} ({date}{beside}; scored by the server's signals: {rules})"})
    return out


def evidence(source: DataSource, thesis: str) -> Reading | None:
    """Evidence for and against a thesis, in groups.

    crude_tightness: ten lines in four groups. Time structure (the Brent and WTI curves, spot against
    futures for WTI and Brent), US crude stocks (the seasonal percentile of the level, Cushing's
    z-score, the four-week change against its usual), refining demand (refinery utilisation, the 3-2-1
    crack's z-score), and fund positioning, which is sentiment and is shown but not counted. The lines
    inside a group measure nearly the same thing, so the balance counts groups. A server signal that fires
    inside a group decides it, two that disagree leave it neutral, and with none firing a group reads tight
    or loose only when more than half of its lines do (`judge` below).

    Six lines are the server's (SERVER_LINES, 21 Nov 2026): the metric comes from its live snapshot and
    the verdict from its own evaluation of the named signals, so the scorecard reads exactly what
    get_signals reads; they mark extremes and have no record of their own here. A line reads the measure
    the server's rule names (`line_measure`), so its figure and its thresholds are of one measure. The other four have no
    server signal; their thresholds are fixed here, set from eight years of weekly data so that a line
    is neutral in roughly half of all weeks, and each with a history prints how often it has read tight
    and loose. The model writes the conclusion; it cannot choose the lines or leave out the ones that
    disagree: `counter` goes into the caveats.
    """
    if thesis != "crude_tightness":
        return None
    lines = []
    # The curve series start in 2026, so they have no record of their own. EIA's WTI contracts 1 and 4 give a rough
    # one: how often the front has stood above the fourth month. It is a proxy (three months apart, not eleven, and it
    # ends in 2024), and is labelled as one.
    proxy = aligned(source, ["PET.RCLC1.D", "PET.RCLC4.D"], 366 * BASE_RATE_YEARS)
    if len(proxy) >= 250:
        share = round(sum(a > b for _, (a, b) in proxy) / len(proxy) * 100, 1)
        record = (f"no record of its own, the history starts in 2026; as a rough proxy, EIA's WTI contract 1 stood above "
                  f"contract 4 on {share:.0f}% of days from {proxy[0][0]} to {proxy[-1][0]}")
        record_values = {"wti_front_above_fourth_month_share_pct": share}
    else:
        record, record_values = "no record, the history starts in 2026", {}
    for market, label in (("wti", "WTI"),):  # Brent's curve is a server line (m1_m12): SERVER_LINES
        c = curve(source, market)
        if c:
            n = max(int(k[1:]) for k in c.values if k[1:].isdigit())
            slope = c.values[f"M1_minus_M{n}"]
            pct = round(slope / c.values["M1"] * 100, 2)
            lines.append(_scored(
                f"{market}_curve", "structure",
                f"{label} futures curve: M1 is {abs(slope):.2f} {_side(slope)} M{n}, {abs(pct):.2f}% of M1 "
                f"({c.period}; tight when M1 is more than 2% above, loose when more than 2% below; {record}",
                pct, *OWN_BANDS[f"{market}_curve"], c.period, c.series_ids,
                {f"{market}_M1_minus_M{n}": slope, f"{market}_slope_pct": pct, **record_values},
                short=f"M1 {abs(slope):.2f} {_side(slope)} M{n}, {abs(pct):.2f}% of M1"))
    parts = futures_spread_parts(source)
    rows = aligned(source, [BRENT_SPOT, CRUDE, f"ICE.BRENT.{parts[0]}.D", f"NYMEX.WTI.{parts[0]}.D"], 60) if parts else []
    if rows and rows[-1][0] >= _since(30):
        d, (bs, ws, bf, wf) = rows[-1]
        for name, label, sid, fid, x in (("wti_spot", "WTI spot", CRUDE, f"NYMEX.WTI.{parts[0]}.D", round(ws - wf, 6)),
                                         ("brent_spot", "Brent spot", BRENT_SPOT, f"ICE.BRENT.{parts[0]}.D", round(bs - bf, 6))):
            lines.append(_scored(
                f"{name}_premium", "structure",
                f"{label}: {abs(x):.2f} dollars {_side(x)} its {parts[0]} future "
                f"({d}; tight when more than 1 dollar above, loose when more than 1 dollar below; no record, the history starts in 2026",
                x, *OWN_BANDS[f"{name}_premium"], d, [sid, fid], {f"{name}_minus_its_future": x},
                short=f"{abs(x):.2f} dollars {_side(x)} its {parts[0]} future"))

    long_ago = _since(366 * (BASE_RATE_YEARS + 7))
    stocks = source.history(US_STOCKS, start=long_ago)
    if len(stocks) > 60 and stocks[-1][0] >= _since(30):
        idx, last = _week_index(stocks), len(stocks) - 1  # the level is a server line (crude_seasonal_pctl)
        gap = _gap_4w(stocks, idx, last)
        if gap:
            chg, usual, g = round(gap[0], 3), round(gap[1], 3), round(gap[2], 2)
            lines.append(_scored(
                "us_stocks_4w", "stocks",
                f"US crude stocks over four weeks: a {_side(chg, 'build', 'draw')} of {abs(chg):,.0f} thousand barrels "
                f"against a usual {_side(usual, 'build', 'draw')} of {abs(usual):,.0f} for the time of year, a gap of {abs(g):.2f}% of stocks "
                f"({stocks[-1][0]}; tight below -2%, loose above 2%",
                g, *OWN_BANDS["us_stocks_4w"], stocks[-1][0], [US_STOCKS],
                {"us_stocks_4w_change": chg, "us_stocks_4w_usual_change": usual, "us_stocks_4w_gap_pct": g},
                _base_rate(stocks, lambda i: (q := _gap_4w(stocks, idx, i)) and q[2], *OWN_BANDS["us_stocks_4w"]),
                short=f"a {_side(chg, 'build', 'draw')} of {abs(chg):,.0f} thousand barrels against a usual "
                      f"{_side(usual, 'build', 'draw')} of {abs(usual):,.0f}"))
    # Cushing, refinery runs, the crack and fund positioning are server lines: the server's metric and its signals'
    # verdict (SERVER_LINES), so this scorecard reads what get_signals reads.
    lines += _server_lines(source)
    if len(lines) < 5:
        return None

    word = {1: "tight", -1: "loose", 0: "neutral"}

    def judge(mine: list[dict]) -> tuple[int, str]:
        """A group's verdict and why, decided here, never by the model (David, 21 Nov 2026: "the model shouldn't
        decide how to resolve disagreements between indicators and server rules"). A server signal that fires
        inside the group decides it; two that disagree leave it neutral; with none firing, more than half of its
        lines decide, as before."""
        fired = [ln for ln in mine if ln.get("signal")]
        if fired:
            sides = {ln["verdict"] for ln in fired}
            names = ", ".join(ln["signal"] for ln in fired)
            if len(sides) == 1:
                return sides.pop(), (f"the server's signal {names} fired" if len(fired) == 1
                                     else f"the server's signals {names} fired")
            return 0, "the server's signals disagree: " + ", ".join(f"{ln['signal']} ({word[ln['verdict']]})" for ln in fired)
        votes = [ln["verdict"] for ln in mine]
        v = 1 if votes.count(1) * 2 > len(votes) else -1 if votes.count(-1) * 2 > len(votes) else 0
        return v, (f"no server signal fired; its lines: {votes.count(1)} tight, {votes.count(-1)} loose, "
                   f"{votes.count(0)} neutral")

    def weigh(some: list[dict]) -> tuple[dict[str, int], list[int], int, int, str, dict[str, str]]:
        by_group: dict[str, int] = {}
        why: dict[str, str] = {}
        for g in GROUPS:
            mine = [ln for ln in some if ln["group"] == g]
            if mine:
                by_group[g], why[g] = judge(mine)
        physical = [v for g, v in by_group.items() if g != "sentiment"]
        total, threshold = sum(physical), (2 if len(physical) >= 3 else len(physical))
        verdict = "points to a tight market" if total >= threshold else "points to a loose market" if total <= -threshold else "is mixed"
        return by_group, physical, total, threshold, verdict, why

    groups, counted, diff, need, balance, why = weigh(lines)
    # One judgement is the analyst's, not a threshold: is a high crack spread evidence of CRUDE tightness, or of
    # plentiful crude against dear products? The note says whether today's verdict depends on the answer.
    without = weigh([ln for ln in lines if ln["name"] != "crack"])
    if any(ln["name"] == "crack" for ln in lines):
        depends = (f" Whether a high crack spread is evidence of crude tightness is a judgement, not a threshold. Without that "
                   f"line, refining demand reads {word[without[0].get('refining', 0)]} and the evidence {without[4]}"
                   + (", so today's verdict depends on it." if without[4] != balance else ", so today's verdict does not depend on it."))
    else:
        depends = ""
    values: dict[str, float] = {"groups_counted": len(counted), "groups_tight": counted.count(1), "groups_loose": counted.count(-1),
                                "groups_neutral": counted.count(0), "groups_needed_for_a_balance": need, "lines": len(lines)}
    for g, v in groups.items():
        values[f"{g}_group_verdict"] = v
    for ln in lines:
        values.update(ln["values"])
        values[f"{ln['name']}_verdict"] = ln["verdict"]

    def listing(group: list[dict]) -> str:
        return "; ".join(f"{ln['text']} [{word[ln['verdict']]}]" for ln in sorted(group, key=lambda ln: -ln["beyond"]))

    context = " ".join(
        f"{GROUPS[g]}, {word[v]} ({why[g]}): {listing([ln for ln in lines if ln['group'] == g])}."
        for g, v in groups.items())
    in_words = {1: "one", 2: "two", 3: "three", 4: "four"}
    if counted and len(set(counted)) == 1:
        overall = f"all {in_words.get(len(counted), len(counted))} groups of physical evidence read {word[counted[0]]}"
    else:
        overall = (f"of {len(counted)} groups of physical evidence, {counted.count(1)} read tight, {counted.count(-1)} loose "
                   f"and {counted.count(0)} neutral; a balance takes a net of {need} groups on one side")
    label = {"structure": "Time structure", "stocks": "US crude stocks", "refining": "Refining demand",
             "sentiment": "Fund positioning (sentiment, not counted)"}
    table = [["Group", "Verdict", "Why"]]
    table += [[label[g], word[v], why[g]] for g, v in groups.items()]
    table.append(["Overall balance", {"points to a tight market": "points to a tight market",
                                      "points to a loose market": "points to a loose market",
                                      "is mixed": "mixed"}[balance], overall])
    side = 1 if diff >= need else -1 if diff <= -need else 0
    minority = [ln for ln in lines if side and ln["verdict"] == -side]
    return Reading(
        key=f"evidence:{thesis}", title="Is the crude market tight? Evidence for and against, in groups",
        period=max(ln["date"] for ln in lines), units="percent, dollars per barrel, thousand barrels, z-scores (stated on each line)",
        series_ids=list(dict.fromkeys(i for ln in lines for i in ln["ids"])), values=values, table=table,
        note=(f"The evidence {balance}: {overall}. Each group's verdict is decided by code, and the table gives the reason: a "
              "server signal that fires inside a group decides it, two that disagree leave it neutral, and with none firing "
              "the group reads tight or loose only when more than half of its lines do (the lines inside a group measure "
              "nearly the same thing, so groups are counted, not lines). Fund positioning "
              f"is sentiment: it reads {word[groups.get('sentiment', 0)]} and is shown but not counted. Each line states its "
              "threshold. The lines scored by the server's signals use the server's metric and its signals' verdict, the "
              "same as the server's signal reading, and mark extremes; the others have no server signal and, where eight "
              "years of history exist, say how often they have read tight and loose, so a line that usually fires can be "
              "discounted. It covers the futures curves and US data, not the world balance, and it is not a forecast."
              + depends),
        context=context,
        counter=against_the_balance(minority, word))


def why_no_evidence(source: DataSource, thesis: str) -> str:
    """The refusal when evidence() returns None, saying which part is missing (the adversary, 21 Nov 2026: with the
    server's snapshot unreadable the whole scorecard is withheld, and "not enough recent data" would be untrue)."""
    if thesis == "crude_tightness" and not _server_lines(source):
        return ("The EnergyScope server's signals could not be read, so the six scorecard lines they score are missing; "
                "the scorecard is not given without them.")
    return f"Not enough recent data for {thesis}."


# ---- the Dallas Fed Energy Survey beside WTI futures (shale-survey-2026-12-21)
#
# Two questions no other tool answers with a computed number. "Is WTI above what producers need to drill a new
# well?": a daily price against a yearly survey value, which get_spread refuses, so an answer said "above" with no
# gap. "What do oil executives expect for WTI, and does the market agree?": the survey's forecast is for the END OF
# A YEAR, the survey's own year in the first three surveys of a year and the next year in the fourth, and no answer
# could say which. A live answer of 21 Dec 2026 called the 2026Q4 forecast (78.83, for the end of 2027) "close" to
# spot while the futures contract for that December stood about 8 below it (the tester's R2).
#
# The KEY carries what the prose must be able to write and no value can: the survey year ("survey:breakeven:2026")
# or the survey quarter and the year the forecast is for ("survey:forecast:2026Q4:2027"). A year of a key may be
# written where a year goes ("the end of 2027": prose._year_position) and nowhere else. The CONTEXT writes no bare
# year and no contract month: every number of a local reading's context is quotable as a quantity ("WTI could
# reach 2027" would pass on it). The title and the note write them; a number there is part of a name.
SURVEY_VIEWS = ("breakeven", "forecast")
SURVEY_UNITS = "USD per barrel"
WTI_FRONT, WTI_YEAR_AHEAD = "NYMEX.WTI.M1.D", "NYMEX.WTI.M12.D"
NEW_WELL, EXISTING_WELLS = "DALLASFED.BREAKEVEN.NEW.ALL.A", "DALLASFED.BREAKEVEN.EXISTING.ALL.A"
SURVEY_FORECAST = {"forecast_average": "DALLASFED.DES.FCST.WTI.AVG.Q", "forecast_count": "DALLASFED.DES.FCST.WTI.N.Q",
                   "forecast_low": "DALLASFED.DES.FCST.WTI.MIN.Q", "forecast_high": "DALLASFED.DES.FCST.WTI.MAX.Q",
                   "spot_when_surveyed": "DALLASFED.DES.FCST.WTI.REF.Q"}
FUTURES_FRESH_DAYS = 10   # as futures_spread: a settlement older than this is not the price now
# The futures prices of the newest day are not settlements. The evening run reads them before the exchange has
# settled, and the next weekday's run corrects them: WTI's front month changed afterwards on 17 of 21 evenings from
# 22 Nov to 21 Dec 2026, by 0.21 at the median and 0.54 at most (found by the OpenBB session from the nightly
# copies; confirmed by the tester, who also saw that this reading's first text said "settled at": on 21 Dec it gave
# 82.02 where WTI settled at 81.94). The text says "was at", and the note says what the price is.
# When they are corrected is the pipeline's matter and is changing (a morning run was being added on 22 Dec 2026), so
# the sentence names no hour: the price is preliminary until the data is read again.
NOT_FINAL = ("The futures prices of the reading's day may have been read before the exchange's final settlement: "
             "until the data is read again they can differ from it, usually by a few tenths of a dollar.")
RANK_AT_LEAST_YEARS = 3   # "the highest of the survey's readings" needs a few of them


def survey_target_year(quarter: dt.date) -> int:
    """The year whose END a survey's price forecast is for: the survey's own year in the first three surveys of a
    year, the next year in the fourth. The Dallas Fed's own question; the rule was checked against its survey pages
    for all 40 quarters from 2017Q1 to 2026Q4 (EnergyScope data-catalog/dallasfed.md)."""
    return quarter.year + (1 if quarter.month == 10 else 0)


def year_end_contract(target_year: int) -> str:
    """The WTI futures contract taken as the market's price for the end of a year: the one delivered in its last
    month. It stops trading about a month before the year ends."""
    return f"NYMEX.WTI.{target_year}-12.D"


def _one_day(source: DataSource, ids: list[str]) -> tuple[dt.date, list[float]] | None:
    """The settlements of these futures on the latest date all of them have one, or None when that date is more
    than FUTURES_FRESH_DAYS old (a contract that has stopped trading, a feed that has stopped)."""
    rows = aligned(source, ids, 30)
    return rows[-1] if rows and rows[-1][0] >= _since(FUTURES_FRESH_DAYS) else None


def _gap(x: float) -> str:
    """A difference as words: "8.03 above", "2.77 below", "level with"."""
    return "level with" if round(x, 2) == 0 else f"{abs(x):.2f} {'above' if x > 0 else 'below'}"


def _nearby_month(source: DataSource, d: dt.date, price: float, first: int, last: int) -> str | None:
    """The delivery month of the WTI contract that settled at `price` on `d`, looked for `first` to `last` months
    after the trade month. Read from the data, as front_contract does, so no expiry calendar is repeated here."""
    for k in range(first, last + 1):
        ym = _add_months(d.isoformat()[:7], k)
        px = dict(source.history(f"NYMEX.WTI.{ym}.D", start=d - dt.timedelta(days=5))).get(d)
        if px is not None and abs(px - price) < 1e-6:
            return ym
    return None


def survey_breakeven(source: DataSource) -> Reading | None:
    """WTI futures (the front month and the month a year ahead) against the survey's breakeven prices: what firms
    say they need to profitably drill a new well, and to cover the operating expenses of existing wells."""
    new = source.history(NEW_WELL)
    legs = _one_day(source, [WTI_FRONT, WTI_YEAR_AHEAD])
    if not new or legs is None:
        return None
    year, new_well = new[-1]
    existing = dict(source.history(EXISTING_WELLS)).get(year)
    if existing is None:
        return None
    d, (front, ahead) = legs
    values = {
        "wti_front": front, "wti_year_ahead": ahead, "new_well": new_well, "existing_wells": existing,
        "front_minus_new_well": round(front - new_well, 6), "year_ahead_minus_new_well": round(ahead - new_well, 6),
        "front_minus_existing_wells": round(front - existing, 6),
        "year_ahead_minus_existing_wells": round(ahead - existing, 6),
    }
    context = (f"On {d} front-month WTI was at {front:.2f} dollars a barrel, {_gap(front - new_well)} the "
               f"{new_well:.2f} that firms said they need to profitably drill a new well, and the contract a year ahead "
               f"at {ahead:.2f}, {_gap(ahead - new_well)} that price. Existing wells need {existing:.2f} to cover their "
               f"operating expenses: the front month is {_gap(front - existing)} that.")
    earlier = [v for _, v in new[:-1]]
    before = dict(new).get(dt.date(year.year - 1, 1, 1))
    if len(new) >= RANK_AT_LEAST_YEARS:
        higher, lower = sum(v > new_well for v in earlier), sum(v < new_well for v in earlier)
        values.update({"survey_years": len(new), "earlier_years_higher": higher})
        if higher == 0 and lower == len(earlier):
            rank = f"The new-well price is the highest of the survey's {len(new)} yearly readings"
        elif lower == 0 and higher == len(earlier):
            rank = f"The new-well price is the lowest of the survey's {len(new)} yearly readings"
        elif higher == 0:
            rank = f"No earlier one of the survey's {len(new)} yearly readings of the new-well price was higher"
        else:
            rank = f"The new-well price was higher in {higher} of the survey's {len(new)} yearly readings"
        context += f" {rank}."
    if before is not None:
        values["new_well_a_year_earlier"] = before
        context += f" A year earlier the new-well price was {before:.2f}."
    ahead_month = _nearby_month(source, d, ahead, 11, 14)
    which = f" ({ahead_month} delivery)" if ahead_month else ""
    return Reading(
        key=f"survey:breakeven:{year.year}", period=d, units=SURVEY_UNITS,
        title=f"WTI futures against shale breakeven prices (Dallas Fed Energy Survey, the {year.year} survey)",
        series_ids=[WTI_FRONT, WTI_YEAR_AHEAD, NEW_WELL, EXISTING_WELLS], values=values, context=context,
        note=("The Dallas Fed asks oil and gas firms for their breakeven prices once a year, in the first survey of "
              f"the year: these are the averages of the {year.year} survey, and they stay as surveyed until the next "
              "year's. A breakeven differs by basin and by the size of the firm; the survey gives those too. WTI here "
              f"is the NYMEX futures price: the front month, and the 12th nearby month{which} as the price a year ahead. "
              + NOT_FINAL))


def survey_forecast(source: DataSource) -> Reading | None:
    """The survey's forecast of the WTI price at a year's end, with the year it is for, against WTI futures: the
    contract delivered in that year's last month and the front month."""
    hists = {k: source.history(sid, start=_since(400)) for k, sid in SURVEY_FORECAST.items()}
    if not hists["forecast_average"]:
        return None
    quarter = hists["forecast_average"][-1][0]
    survey = {k: dict(h).get(quarter) for k, h in hists.items()}
    if any(v is None for v in survey.values()):
        return None   # the latest survey is not whole: no forecast is given from part of one
    label, target = quarter_label(quarter), survey_target_year(quarter)
    if dt.date(target, 12, 31) < clock.today():
        return None   # a forecast for a year-end that has passed says nothing about the price now (a survey gone missing)
    contract_id = year_end_contract(target)
    legs = _one_day(source, [WTI_FRONT, contract_id])
    front_only = None if legs else _one_day(source, [WTI_FRONT])
    if legs is None and front_only is None:
        return None
    average, low, high, ref = (survey[k] for k in ("forecast_average", "forecast_low", "forecast_high", "spot_when_surveyed"))
    values = dict(survey)
    values["forecast_minus_spot_when_surveyed"] = round(average - ref, 6)
    asked = "the next year" if target != quarter.year else "the same year"
    context = (f"The {label} survey asked firms what they expect the WTI price to be at the end of {asked}. The "
               f"{survey['forecast_count']:.0f} forecasts average {average:.2f} dollars a barrel and run from {low:.2f} to "
               f"{high:.2f}. WTI was at {ref:.2f} while the survey was collected: the firms' average was "
               f"{_gap(average - ref)} the price they saw.")
    if legs:
        d, (front, contract) = legs
        values.update({"year_end_contract": contract, "forecast_minus_year_end_contract": round(average - contract, 6)})
        context += (f" On {d} the futures contract for that year-end was at {contract:.2f}: the firms' average is "
                    f"{_gap(average - contract)} it.")
        against, ids = f"the {target}-12 futures contract", [contract_id, WTI_FRONT]
        market = (f"The market's price for that time is taken as the {target}-12 NYMEX contract, the one delivered in "
                  f"the last month of {target}; it stops trading about a month before the year ends.")
    else:
        d, (front,) = front_only
        last = source.history(contract_id, start=_since(400))
        context += " The futures contract for that year-end is not trading, so no gap to it is given."
        against, ids = "WTI futures", [WTI_FRONT]
        market = (f"The {target}-12 NYMEX contract, the one delivered in the last month of {target}, "
                  + (f"last settled on {last[-1][0]} and no longer trades" if last else "is not in the data")
                  + ": the front month is the nearest price to the year's end.")
    values.update({"wti_front": front, "forecast_minus_front": round(average - front, 6)})
    context += f" The front-month contract was at {front:.2f} on {d}: the firms' average is {_gap(average - front)} it."
    return Reading(
        key=f"survey:forecast:{label}:{target}", period=d, units=SURVEY_UNITS,
        title=f"WTI at the end of {target}: the Dallas Fed Energy Survey's forecast ({label} survey) against {against}",
        series_ids=ids + list(SURVEY_FORECAST.values()), values=values, context=context,
        note=("The Dallas Fed Energy Survey asks oil and gas firms each quarter for the WTI price they expect at the "
              "end of a year: the survey's own year in the first three surveys of a year, the next year in the fourth. "
              f"This is the {label} survey, so its forecast is for the end of {target} (year-end {target}). {market} "
              "A forecast and a futures price are different things: the firms said what they expect, and a futures "
              "price is where buyers and sellers trade now. The forecasts were collected earlier than the futures date; "
              "the survey's own reference price shows where WTI stood then. " + NOT_FINAL))


def survey(source: DataSource, view: str) -> Reading | None:
    return survey_breakeven(source) if view == "breakeven" else survey_forecast(source) if view == "forecast" else None


# ---- EIA's outlook, edition by edition -----------------------------------------------------------------------------
#
# STEO_EDITIONS.{CODE}.{YEAR}.M holds what each monthly edition of EIA's Short-Term Energy Outlook gave for a year.
# A value's PERIOD is the month of the EDITION, and the year the figure is for stands only in the series' ID: read as
# any other monthly series it would say "Brent was 85.17 in 2026-12" of EIA's forecast for 2027. So it is read here
# and nowhere else (sources.READ_BY_ID_ONLY keeps it out of the search; the tools that take a series ID refuse one
# of its IDs and point here), and every difference between editions is worked out in code.
OUTLOOK_DATASET = "STEO_EDITIONS"
OUTLOOK_MAX_AGE_DAYS = 92      # no reading from an edition more than about two months old (the server's own rule)
OUTLOOK = {   # what: (EIA's code, the words, the sign it is shown with, the kind)
    "brent": ("BREPUUS", "the Brent crude oil spot price", 1, "price"),
    "wti": ("WTIPUUS", "the West Texas Intermediate crude oil price", 1, "price"),
    "henry_hub": ("NGHHUUS", "the Henry Hub natural gas spot price", 1, "price"),
    "world_production": ("PAPR_WORLD", "world production of petroleum and other liquids", 1, "flow"),
    "world_consumption": ("PATC_WORLD", "world consumption of liquid fuels", 1, "flow"),
    # EIA's line is net inventory WITHDRAWALS: positive is a draw. It is turned, so that a surplus (production above
    # consumption, stocks building) is positive, as the server's own measure of it is.
    "world_balance": ("T3_STCHANGE_WORLD", "the world balance of liquid fuels (production less consumption)", -1, "balance"),
    "non_opec_supply": ("PAPR_NONOPEC", "production of petroleum and other liquids outside OPEC", 1, "flow"),
    "us_crude_production": ("COPRPUS", "U.S. crude oil production", 1, "flow"),
    "opec_crude": ("COPR_OPEC", "OPEC crude oil production", 1, "flow"),
    "opec_plus_crude": ("COPR_OPECPLUS", "OPEC+ crude oil production", 1, "flow"),
    "china_consumption": ("PATC_CH", "China's consumption of liquid fuels", 1, "flow"),
    "oecd_stocks": ("PASC_OECD_T3", "OECD commercial inventories of crude oil and other liquids at the end of the year", 1, "stock"),
    # Not here: the two retail prices (MGRARUS, DSRTUUS). The dataset's series for them end with the edition of 2024-07.
}


def outlook_year(edition: dt.date) -> int:
    """The year an edition is read for when none is asked: its own year in its first six months, the next year
    after (the rule of the server's measure of EIA's world balance)."""
    return edition.year if edition.month <= 6 else edition.year + 1


def outlook_series(what: str, year: int) -> str:
    return f"{OUTLOOK_DATASET}.{OUTLOOK[what][0]}.{year}.M"


def _revised(x: float, decimals: int = 2) -> str:
    """A revision as words: "revised up by 0.83", "revised down by 1.20", "unchanged"."""
    return "unchanged" if round(x, decimals) == 0 else f"revised {'up' if x > 0 else 'down'} by {abs(x):.{decimals}f}"


def eia_outlook(source: DataSource, what: str, year: int | None = None) -> Reading | None:
    """What the newest edition of EIA's Short-Term Energy Outlook gives for a year, and how the editions before it
    saw the same year. None when the newest edition is old, or has no figure for the year asked."""
    if what not in OUTLOOK:
        return None
    code, words, sign, kind = OUTLOOK[what]
    today = clock.today()

    def editions(y: int) -> list[tuple[dt.date, float]]:
        return [(d, sign * v) for d, v in source.history(outlook_series(what, y)) if d <= today]

    newest = max((h[-1][0] for h in (editions(today.year + 1), editions(today.year)) if h), default=None)
    if newest is None or (today - newest).days > OUTLOOK_MAX_AGE_DAYS:
        return None
    target = year if year is not None else outlook_year(newest)
    hist = editions(target)
    if not hist or hist[-1][0] != newest:
        return None   # the newest edition gives no figure for that year
    sid, by = outlook_series(what, target), dict(hist)
    hit = source.meta(sid)
    units = (hit.units if hit else "") or ""
    label = lambda d: f"{d:%Y-%m}"   # noqa: E731 - an edition is named by its month

    def back(k: int) -> dt.date:
        return dt.date.fromisoformat(_add_months(label(newest), -k) + "-01")

    v = hist[-1][1]
    # Every difference is named a change, so the answer check holds its direction (prose._signed).
    values: dict[str, float] = {"latest_edition": round(v, 6)}
    ended = dt.date(target, 12, 31) < today
    text = (f"EIA's Short-Term Energy Outlook of {label(newest)} gives {words} for {target} as {v:.2f} {units}. "
            + (f"{target} has ended, so most of that figure is measured." if ended else
               f"{target} has not ended: the figure is EIA's forecast, not a measurement."))
    one, three = by.get(back(1)), by.get(back(3))
    if one is not None:
        values.update({"edition_before": round(one, 6), "change_from_edition_before": round(v - one, 6)})
        text += f" The edition of {label(back(1))} had {one:.2f}: {_revised(v - one)} in one edition."
    if three is not None:
        values.update({"three_editions_before": round(three, 6), "change_over_three_editions": round(v - three, 6)})
        text += f" The edition of {label(back(3))} had {three:.2f}: {_revised(v - three)} over three editions."
    first_day, first = hist[0]
    if first_day < back(3):
        values.update({"first_edition": round(first, 6), "change_since_first_edition": round(v - first, 6)})
        text += (f" The first edition to cover {target}, that of {label(first_day)}, had {first:.2f}: "
                 f"{_revised(v - first)} since.")
    ids = [sid]
    before = dict(editions(target - 1))
    prev = before.get(newest)
    if prev is not None:
        ids.append(outlook_series(what, target - 1))
        values.update({"year_before": round(prev, 6), "change_on_year_before": round(v - prev, 6)})
        text += (f" For {target - 1} the same edition has {prev:.2f}: "
                 + ("no change" if round(v - prev, 2) == 0 else f"a {'rise' if v > prev else 'fall'} of {abs(v - prev):.2f}")
                 + f" from {target - 1} to {target}.")
        prev_one = before.get(back(1))
        if kind == "flow" and one is not None and prev_one is not None:
            growth, growth_before = v - prev, one - prev_one
            values.update({"change_on_year_before_in_edition_before": round(growth_before, 6),
                           "change_of_growth": round(growth - growth_before, 6)})
            text += (f" In the edition of {label(back(1))} that change from {target - 1} to {target} was {growth_before:+.2f}: "
                     f"growth {_revised(growth - growth_before)}.")
    return Reading(
        key=f"eia_outlook:{what}:{target}", period=newest, units=units,
        # The title names both years and no edition's month: a sentence that carries the reading's values under it
        # (the suite's stand-in writes one) names the year of each, and is held to no one edition (prose._eia_outlook_problems).
        title=f"EIA's outlook for {target}, with {target - 1} beside it: {words}, by its newest edition and the editions before it",
        series_ids=ids, values=values, context=text,
        note=("EIA publishes its Short-Term Energy Outlook once a month. Each figure here is what one edition gave for the "
              f"whole of {target}: a date beside a figure is the month of an edition, never a month of data. A revision is "
              "the difference between two editions' figures for the same year. It is EIA's outlook, one agency's: it is "
              "not the IEA's or OPEC's, and it is not a price in a market."
              + (" The balance is shown as production less consumption: above zero is a surplus, with stocks building; "
                 "EIA prints the same line as net inventory withdrawals, with the opposite sign." if kind == "balance" else "")
              + (" The yearly price is the mean of the edition's twelve monthly prices, which can differ from EIA's own "
                 "yearly figure by a few tenths of a percent." if kind == "price" else "")))


# ---- air travel: TSA's checkpoint numbers ---------------------------------------------------------------------------
#
# TSA.PASSENGERS.D is the number of people screened at US airport checkpoints each day. One day against another
# misleads twice: the count moves with the day of the week, and a holiday moves it by a quarter. On 2026-12-25 it
# stood 27.16% under the same weekday a year earlier (the day after Christmas 2025) and 4.23% under the same date
# (Christmas Day 2025, another weekday). So the series is read here and by no other tool (sources.READ_BY_ID_ONLY),
# as the mean of seven days, which holds every weekday once, against the seven days a year earlier taken two ways:
# the same dates, which line up a holiday on a fixed date, and the same weekdays (364 days back), which line up a
# holiday on a fixed weekday.
AIR_TRAVEL_SERIES = "TSA.PASSENGERS.D"
AIR_TRAVEL_MAX_AGE_DAYS = 14
AIR_TRAVEL_HOLIDAY_DAYS = 10   # how near a holiday counts as near


def travel_holidays(year: int) -> dict[dt.date, str]:
    """The US holidays air travel gathers around, each on its own day (not the day it is observed)."""
    from .releases import _nth
    return {dt.date(year, 1, 1): "New Year's Day", _nth(year, 5, 0, -1): "Memorial Day", dt.date(year, 7, 4): "Independence Day",
            _nth(year, 9, 0, 1): "Labor Day", _nth(year, 11, 3, 4): "Thanksgiving Day", dt.date(year, 12, 25): "Christmas Day"}


def _year_before(day: dt.date) -> dt.date:
    """The same date a year earlier; 28 February for 29 February."""
    try:
        return day.replace(year=day.year - 1)
    except ValueError:
        return day.replace(year=day.year - 1, day=28)


def air_travel(source: DataSource) -> Reading | None:
    """People screened a day at US airport checkpoints, the mean of the last seven days, against the seven days a
    year earlier by date and by weekday. None when the count is old, or a day of any of the three weeks is missing."""
    today = clock.today()
    hist = [(d, v) for d, v in source.history(AIR_TRAVEL_SERIES, start=today - dt.timedelta(days=400)) if d <= today]
    if not hist or (today - hist[-1][0]).days > AIR_TRAVEL_MAX_AGE_DAYS:
        return None
    by, last = dict(hist), hist[-1][0]
    week = [last - dt.timedelta(days=k) for k in range(7)]          # the newest day first
    # seven days in a row, ending on the same date a year earlier (date by date, a 29 February would fold two days into one)
    by_date = [_year_before(last) - dt.timedelta(days=k) for k in range(7)]
    by_weekday = [d - dt.timedelta(days=364) for d in week]
    if any(d not in by for d in week + by_date + by_weekday):
        return None
    mean = lambda days: sum(by[d] for d in days) / 7   # noqa: E731
    now, dates, weekdays = mean(week), mean(by_date), mean(by_weekday)
    hit = source.meta(AIR_TRAVEL_SERIES)
    units = (hit.units if hit else "") or "persons"
    values = {"last_day": by[last], "week_average": round(now, 6),
              "week_average_year_before_same_dates": round(dates, 6), "change_on_same_dates": round(now - dates, 6),
              "change_pct_on_same_dates": round((now - dates) / abs(dates) * 100, 6),
              "week_average_year_before_same_weekdays": round(weekdays, 6), "change_on_same_weekdays": round(now - weekdays, 6),
              "change_pct_on_same_weekdays": round((now - weekdays) / abs(weekdays) * 100, 6)}

    def moved(base: float) -> str:
        return "no change" if round(now - base) == 0 else f"a {'rise' if now > base else 'fall'} of {abs(now - base) / abs(base) * 100:.2f}%"

    def near(day: dt.date) -> dict[str, int]:
        """The holidays within ten days of a week's last day, each with the days from that day to it: a holiday pulls
        on travel for a week either side, so a week is like another when it stands as far from the same holiday."""
        days = {h: name for y in (day.year - 1, day.year, day.year + 1) for h, name in travel_holidays(y).items()}
        return {name: (h - day).days for h, name in days.items() if abs((h - day).days) <= AIR_TRAVEL_HOLIDAY_DAYS}

    text = (f"TSA screened {now:,.0f} people a day at US airport checkpoints on average in the seven days to {last} "
            f"({by[last]:,.0f} on {last} itself). In the same seven dates a year earlier, {by_date[-1]} to {by_date[0]}, the average "
            f"was {dates:,.0f}: {moved(dates)}. In the seven days on the same weekdays a year earlier, {by_weekday[-1]} to "
            f"{by_weekday[0]}, it was {weekdays:,.0f}: {moved(weekdays)}.")
    here, there_dates, there_weekdays = near(last), near(by_date[0]), near(by_weekday[0])
    if here or there_dates or there_weekdays:
        named = ", ".join(dict.fromkeys(list(here) + list(there_dates) + list(there_weekdays)))
        fits = [w for w, there in (("the same dates", there_dates), ("the same weekdays", there_weekdays)) if there == here]
        text += (f" A holiday is near these weeks ({named}). "
                 + (f"Only {fits[0]} a year earlier stand as many days from each: that is the like-for-like comparison."
                    if len(fits) == 1 else
                    "Both weeks a year earlier stand as many days from each." if fits else
                    "Neither week a year earlier stands as many days from each: both comparisons are distorted."))
    return Reading(
        key="air_travel:us", period=last, units=units,
        # no "average" and no "a day" in the title: a sentence that carries the reading's values under it (the suite's
        # stand-in writes one) would say the one day's count as an average (prose._air_travel_problems)
        title="US air travel: people screened at TSA checkpoints, seven days against a year earlier",
        series_ids=[AIR_TRAVEL_SERIES], values=values, context=text,
        note=("TSA counts the people screened at airport checkpoints in the United States each day. The count moves with the "
              "day of the week and with holidays, so one day is never set against another here: the figure is the average of "
              "seven days, which holds every weekday once. A year earlier is taken two ways, the same seven dates and the seven "
              "days on the same weekdays, 364 days back; they differ when a holiday sits on other days of the two weeks. It "
              "counts people screened, not flights and not jet fuel burned."))


# ---- US crude stocks with the strategic reserve ----------------------------------------------------------------
# Two answers of the adviser's review (005 on 27 Dec 2026, 052 on 28 Dec) and an outside reader's first finding:
# "commercial crude built 4,403 thousand barrels over four weeks", so stocks "look normal" and price and stocks moved
# "in the same direction", while the Strategic Petroleum Reserve fell 14,018 over the same weeks and the two together
# fell 9,615. Every figure was right and the answer left out the one that turns it round. Asked for the total, the
# Librarian said no combined figure was available: the model does no sums, so the sum is made here.
CRUDE_COMMERCIAL, CRUDE_RESERVE = "PET.WCESTUS1.W", "PET.WCSSTUS1.W"
RESERVE_DEFAULT_DAYS = 28


def _crude_and_reserve(source: DataSource, lookback_days: int):
    """(commercial crude's change over the lookback, the reserve's on the same two reports), or None when either
    series lacks one of the two dates. The base is commercial crude's own (metrics.change_over), so the figures are
    those a fact of commercial crude over the same lookback shows."""
    from . import metrics   # here, not at the top: metrics reads prose, and prose reads this module
    hit, other = source.meta(CRUDE_COMMERCIAL), source.meta(CRUDE_RESERVE)
    if hit is None or other is None or lookback_days < 7:
        return None
    start = clock.today() - dt.timedelta(days=lookback_days + 400)
    crude = metrics.change_over(hit, [(d, v) for d, v in source.history(CRUDE_COMMERCIAL, start=start) if d <= clock.today()], lookback_days)
    if crude is None:
        return None
    reserve = dict(source.history(CRUDE_RESERVE, start=start))
    if crude.latest_period not in reserve or crude.base_period not in reserve:
        return None
    return crude, reserve[crude.latest_period], reserve[crude.base_period]


def reserve_turns(source: DataSource, lookback_days: int = RESERVE_DEFAULT_DAYS) -> bool:
    """Did commercial crude and the reserve together move the OTHER way from commercial crude alone over the
    lookback (or move where commercial crude did not)? Then a change of commercial crude said alone misleads."""
    got = _crude_and_reserve(source, lookback_days)
    if got is None:
        return False
    crude, now, before = got
    alone, together = round(crude.change_abs, 6), round(crude.change_abs + (now - before), 6)
    return together != 0 and alone * together <= 0


def crude_with_reserve(source: DataSource, lookback_days: int = RESERVE_DEFAULT_DAYS) -> Reading | None:
    """US commercial crude stocks, the Strategic Petroleum Reserve and the two together: each level on the latest
    report and its change over the lookback, with a sentence by code on whether the reserve turns the change round
    and one on what the data does not show. None when a series lacks one of the two reports."""
    got = _crude_and_reserve(source, lookback_days)
    if got is None:
        return None
    crude, r1, r0 = got
    c1, c0 = crude.latest_value, crude.base_value
    c, r = round(c1 - c0, 6), round(r1 - r0, 6)
    t1, t0, t = round(c1 + r1, 6), round(c0 + r0, 6), round(c + r, 6)

    def moved(change: float) -> str:
        return "did not change" if change == 0 else f"{'rose' if change > 0 else 'fell'} by {abs(change):,.0f}"

    # no count of days or weeks but the usual four: the base is commercial crude's own report, 364 days back for a year
    span = "Over the four weeks from" if (crude.latest_period - crude.base_period).days == 28 else "From"
    text = (f"{span} {crude.base_period} to {crude.latest_period} US commercial crude stocks {moved(c)} thousand "
            f"barrels, to {c1:,.0f}. The Strategic Petroleum Reserve {moved(r)}, to {r1:,.0f}. Commercial crude and the reserve "
            f"together {moved(t)}, to {t1:,.0f}.")
    turns = t != 0 and c * t <= 0
    if turns:
        text += (f" Counted with the reserve, US crude stocks {'fell' if t < 0 else 'rose'} over that stretch, where commercial "
                 f"stocks alone {'rose' if c > 0 else 'fell' if c < 0 else 'did not change'}: say all three changes.")
    elif r == 0:
        text += " The reserve did not change, so counting it changes nothing."
    else:
        text += (f" The reserve moved {'the same way as' if c * r > 0 else 'by less than'} commercial stocks: counting it does "
                 "not change the direction.")
    if r:
        text += (" " + RESERVE_CAUSE[r < 0])
    values = {"commercial": c1, "commercial_before": c0, "commercial_change": c, "reserve": r1, "reserve_before": r0,
              "reserve_change": r, "together": t1, "together_before": t0, "together_change": t, "reserve_turns_it": float(turns),
              "lookback_days": float(lookback_days), "days_between": float((crude.latest_period - crude.base_period).days)}
    units = crude.units or "Thousand Barrels"
    return Reading(
        key=f"crude_with_reserve:{int(lookback_days)}", period=crude.latest_period, units=units,
        title="US crude stocks with the Strategic Petroleum Reserve: commercial stocks, the reserve and the two together",
        series_ids=[CRUDE_COMMERCIAL, CRUDE_RESERVE], values=values,
        value_units={k: ("1" if k == "reserve_turns_it" else "days" if k in ("lookback_days", "days_between") else units) for k in values},
        context=text,
        note=("Commercial crude stocks are EIA's ending stocks excluding the Strategic Petroleum Reserve; the reserve is the "
              "government's own stock. The third line is the sum of the two, worked out here. A release from the reserve "
              "reaches refiners, exporters or commercial tanks, and nothing in these two series says which."))


# What the data does not show about the reserve's barrels, by code (True: the reserve fell). An answer that cites the
# reading carries this sentence as a caveat whatever the model writes (agent.code_caveats): asked how much of a
# commercial build "came from" a release, the live model said the release "supplied the whole of" it, where the
# balance of the same weeks left 8,759 thousand barrels unexplained (the outside review of 27 Dec 2026). A word list
# for sentences on cause was tried for other readings and did not generalise; code writing the sentence did.
RESERVE_CAUSE = {True: "The data does not show where the barrels that left the reserve went.",
                 False: "The data does not show where the barrels the reserve took in came from."}


# ---- traffic through the Strait of Hormuz: the fuller count first, and what normal was ----------------------------
# The outside review of 27 Dec 2026 (its item 4) and idea 416: asked "Is tanker traffic through Hormuz normal?" the
# live answer opened with IMF PortWatch's zero tankers on one day, gave UKMTO's 111 tankers of the week last, and gave
# no normal level in plain numbers; the rank it could take ("the 4.4th percentile of three years") was over a window
# that holds ten months of the disruption itself. UKMTO's record starts on 2026-11-26, so it cannot say what normal
# was. This reading sets, by code: UKMTO's corroborated transits of its newest week, first; PortWatch's count of the
# same seven days; and PortWatch's average of 2022, the year the server's own rule measures against
# (hormuz_two_counts_ratio), as the level before the disruption, named as another count. With no UKMTO week of the
# last sixteen days it is PortWatch's last seven days alone, and says so.
HORMUZ_UKMTO_WEEK, HORMUZ_UKMTO_TANKERS_WEEK = "UKMTO.HORMUZ.TOTAL.W", "UKMTO.HORMUZ.TANKERS.W"
HORMUZ_PORTWATCH_ALL, HORMUZ_PORTWATCH_TANKERS = "PORTWATCH.HORMUZ.TRANSITS.D", "PORTWATCH.HORMUZ.TANKERS.D"
HORMUZ_BASE_YEAR = 2022
HORMUZ_FIRST_YEAR = 2019        # PortWatch's count starts here
HORMUZ_MAX_AGE_DAYS = 16        # a week's count comes two days after its last day and stands until the next
HORMUZ_BASE_DAYS_NEEDED = 350   # days of the base year a mean of it needs
# what neither count says, by code under every answer that cites the reading (agent.code_caveats)
HORMUZ_NOT_BARRELS = ("Ships, not barrels: a transit is one ship, whatever it carries and whether it is laden. Neither count "
                      "says how much oil passed.")


def hormuz_traffic(source: DataSource) -> Reading | None:
    """Transits of the Strait of Hormuz: UKMTO's corroborated count of its newest week (all vessels, and tankers),
    IMF PortWatch's count from broadcast positions over the same seven days, and PortWatch's average of 2022 as the
    level before the disruption, with each count in percent of that level. Without a UKMTO week of the last sixteen
    days: PortWatch's last seven days against its own 2022 average. None when PortWatch lacks either series, the
    year 2022, or (with no UKMTO week) a count of the last sixteen days."""
    today = clock.today()
    base_start, base_end = dt.date(HORMUZ_BASE_YEAR, 1, 1), dt.date(HORMUZ_BASE_YEAR, 12, 31)
    counts = {}
    for name, sid in (("all", HORMUZ_PORTWATCH_ALL), ("tankers", HORMUZ_PORTWATCH_TANKERS)):
        if source.meta(sid) is None:
            return None
        counts[name] = {d: v for d, v in source.history(sid, start=base_start) if d <= today}
    base = {}
    for name, by in counts.items():
        year = [v for d, v in by.items() if base_start <= d <= base_end]
        if len(year) < HORMUZ_BASE_DAYS_NEEDED:
            return None
        base[name] = sum(year) / len(year)
        if base[name] <= 0:
            return None
    # Is the base year the busiest full year the count holds? Then the level is a high one, and the text says so
    # (2022 is the highest of 2019 to 2025 on the lake of 30 Dec 2026: the tester and the adviser, the same day).
    years: dict[int, list[float]] = {}
    for d, v in source.history(HORMUZ_PORTWATCH_ALL, start=dt.date(HORMUZ_FIRST_YEAR, 1, 1)):
        if d.year < today.year:
            years.setdefault(d.year, []).append(v)
    means = {y: sum(vs) / len(vs) for y, vs in years.items() if len(vs) >= HORMUZ_BASE_DAYS_NEEDED}
    busiest = (f" {HORMUZ_BASE_YEAR} was the busiest full year of PortWatch's count from {min(means)} to {max(means)}, so it is a "
               "high level to measure against.") if len(means) >= 3 and max(means, key=means.get) == HORMUZ_BASE_YEAR else ""

    def newest(sid: str):
        if source.meta(sid) is None:
            return None
        hist = [(d, v) for d, v in source.history(sid, start=today - dt.timedelta(days=60)) if d <= today]
        return hist[-1] if hist and (today - hist[-1][0]).days <= HORMUZ_MAX_AGE_DAYS else None

    week = newest(HORMUZ_UKMTO_WEEK)
    values: dict[str, float] = {}
    units: dict[str, str] = {}

    def put(key: str, value: float, unit: str) -> None:
        values[key], units[key] = round(float(value), 6), unit

    def seven(by: dict, end: dt.date):
        days = [end - dt.timedelta(days=k) for k in range(7)]
        return None if any(d not in by for d in days) else sum(by[d] for d in days)

    def n(x: float) -> str:
        return f"{x:,.0f}"

    put("portwatch_2022_a_day", base["all"], "vessels/day")
    put("portwatch_2022_tankers_a_day", base["tankers"], "vessels/day")
    before = (f"The level to measure against is IMF PortWatch's average of {HORMUZ_BASE_YEAR} (another count than UKMTO's: "
              f"PortWatch counts the ships that broadcast their position): {base['all']:.1f} vessels a day, {base['tankers']:.1f} "
              "of them tankers." + busiest)
    ids = [HORMUZ_PORTWATCH_ALL, HORMUZ_PORTWATCH_TANKERS]
    if week is not None:
        end, total = week
        tankers = dict(source.history(HORMUZ_UKMTO_TANKERS_WEEK, start=end - dt.timedelta(days=7))).get(end) \
            if source.meta(HORMUZ_UKMTO_TANKERS_WEEK) is not None else None
        put("ukmto_week", total, "transits")
        put("ukmto_a_day", total / 7, "transits/day")
        put("ukmto_pct_of_2022", total / 7 / base["all"] * 100, "percent")
        text = (f"UKMTO corroborated {n(total)} transits of the Strait of Hormuz in the seven days to {end}, "
                f"{total / 7:.1f} a day")
        ids = [HORMUZ_UKMTO_WEEK] + ids
        if tankers is not None:
            put("ukmto_tankers_week", tankers, "transits")
            put("ukmto_tankers_a_day", tankers / 7, "transits/day")
            put("ukmto_tankers_pct_of_2022", tankers / 7 / base["tankers"] * 100, "percent")
            text += f"; {n(tankers)} of them were tankers, {tankers / 7:.1f} a day"
            ids.insert(1, HORMUZ_UKMTO_TANKERS_WEEK)
        text += "."
        seen, seen_tankers = seven(counts["all"], end), seven(counts["tankers"], end)
        if seen is not None and seen_tankers is not None:
            put("portwatch_week", seen, "vessels")
            put("portwatch_a_day", seen / 7, "vessels/day")
            put("portwatch_tankers_week", seen_tankers, "vessels")
            put("portwatch_tankers_a_day", seen_tankers / 7, "vessels/day")
            put("portwatch_pct_of_2022", seen / 7 / base["all"] * 100, "percent")
            put("portwatch_tankers_pct_of_2022", seen_tankers / 7 / base["tankers"] * 100, "percent")
            text += (f" IMF PortWatch, which counts only the ships that broadcast their position, counted {n(seen)} vessels "
                     f"in the same seven days, {seen / 7:.1f} a day, {n(seen_tankers)} of them tankers.")
        else:
            text += (f" IMF PortWatch's count from broadcast positions does not reach those seven days yet (its last day is "
                     f"{max(counts['all'])}).")
        text += (f" {before} UKMTO's count of all vessels is {values['ukmto_pct_of_2022']:.1f}% of that {HORMUZ_BASE_YEAR} level"
                 + (f", and its count of tankers {values['ukmto_tankers_pct_of_2022']:.1f}%" if tankers is not None else "")
                 + ": two different counts, so a rough measure. Both counts are minimums.")
        period, title = end, "Strait of Hormuz transits: UKMTO's count first, PortWatch's count, and the level of 2022"
    else:
        last = max(counts["all"])
        seen, seen_tankers = seven(counts["all"], last), seven(counts["tankers"], last)
        if (today - last).days > HORMUZ_MAX_AGE_DAYS or seen is None or seen_tankers is None:
            return None
        put("portwatch_week", seen, "vessels")
        put("portwatch_a_day", seen / 7, "vessels/day")
        put("portwatch_tankers_week", seen_tankers, "vessels")
        put("portwatch_tankers_a_day", seen_tankers / 7, "vessels/day")
        put("portwatch_pct_of_2022", seen / 7 / base["all"] * 100, "percent")
        put("portwatch_tankers_pct_of_2022", seen_tankers / 7 / base["tankers"] * 100, "percent")
        text = (f"No recent count by UKMTO is in the data, so this is IMF PortWatch's count alone, taken from the positions "
                f"ships broadcast: {n(seen)} vessels passed the Strait of Hormuz in the seven days to {last}, {seen / 7:.1f} a day, "
                f"{n(seen_tankers)} of them tankers, {seen_tankers / 7:.1f} a day. The level to measure against is the same count's "
                f"average of {HORMUZ_BASE_YEAR}: {base['all']:.1f} vessels a day, {base['tankers']:.1f} of them "
                f"tankers.{busiest} The seven days are {values['portwatch_pct_of_2022']:.1f}% of that level for all vessels and "
                f"{values['portwatch_tankers_pct_of_2022']:.1f}% for tankers. A ship that does not broadcast is not counted, so "
                "the count is a minimum.")
        period, title = last, "Strait of Hormuz transits: PortWatch's count of seven days, and the level of 2022"
    text += " A transit is one ship, not a cargo: neither count says how many barrels passed."
    return Reading(
        key="hormuz_traffic:week", period=period, units="transits", title=title, series_ids=ids, values=values,
        value_units=units, context=text,
        note=("UKMTO (UK Maritime Trade Operations) corroborates transits from ship reports as well as broadcast positions; "
              "IMF PortWatch counts only ships whose broadcast position (AIS) crosses the strait, so a ship that goes dark is "
              f"not in it. UKMTO's record starts in 2026-11, so the level to measure against is PortWatch's average of "
              f"{HORMUZ_BASE_YEAR}, the year the data server's own rule measures against. The percent sets one count against "
              "another count's old level: it is a rough measure, not a like-for-like one. A daily figure here is a week's "
              "count divided by seven."))


# ---- a group ranked, and a part against the rest of its total (idea 504) -------------------------------------------
# Two answers of the adviser's review (27 to 29 Dec 2026). 078, "Which EU countries have the least gas in storage?":
# "Slovakia has the least gas in storage of the EU countries checked", from five countries of eighteen the model had
# chosen to look at, and by how full a store is where the question was how much gas it holds. 089, "Is the Permian
# rig count holding up better than the rest?": the Permian against the US total, which includes the Permian, with
# a caveat that the rest "was not computed". The model does no sums and ranks nothing it has not been handed, so
# both are made here: every member of the group on one day, ranked both ways; and a part, its total and the rest.
EU_COUNTRIES = {"AT": "Austria", "BE": "Belgium", "BG": "Bulgaria", "CY": "Cyprus", "CZ": "Czechia", "DE": "Germany", "DK": "Denmark",
                "EE": "Estonia", "ES": "Spain", "FI": "Finland", "FR": "France", "GR": "Greece", "HR": "Croatia", "HU": "Hungary",
                "IE": "Ireland", "IT": "Italy", "LT": "Lithuania", "LU": "Luxembourg", "LV": "Latvia", "MT": "Malta",
                "NL": "the Netherlands", "PL": "Poland", "PT": "Portugal", "RO": "Romania", "SE": "Sweden", "SI": "Slovenia", "SK": "Slovakia"}
GAS_STORAGE_FULL, GAS_STORAGE_TWH = "AGSI.{}.FULL_PCT.D", "AGSI.{}.STORAGE_TWH.D"
GAS_STORAGE_MAX_AGE_DAYS = 10
GAS_STORAGE_ABSENT_WITHIN_DAYS = 30
GAS_STORAGE_FEWEST = 5       # with fewer countries on the day there is no ranking worth the name
GAS_STORAGE_NAMED = (5, 3)   # how many the text names at the low end and at the high end


def gas_storage_by_country(source: DataSource) -> Reading | None:
    """Every EU country with gas storage in the data on the EU aggregate's latest day: how full its storage is and
    how much gas it holds, ranked both ways by code, with the EU as a whole beside them. None when the EU figure is
    more than ten days old or fewer than five countries have both figures on that day."""
    today = clock.today()
    eu_full, eu_twh = GAS_STORAGE_FULL.format("EU"), GAS_STORAGE_TWH.format("EU")
    if source.meta(eu_full) is None or source.meta(eu_twh) is None:
        return None
    start = today - dt.timedelta(days=GAS_STORAGE_MAX_AGE_DAYS)
    eu = [(d, v) for d, v in source.history(eu_full, start=start) if d <= today]
    if not eu:
        return None
    day, eu_value = eu[-1]
    eu_held = dict(source.history(eu_twh, start=day)).get(day)
    if eu_held is None:
        return None
    rows, absent = [], []
    for code, name in EU_COUNTRIES.items():
        a, b = GAS_STORAGE_FULL.format(code), GAS_STORAGE_TWH.format(code)
        if source.meta(a) is None or source.meta(b) is None:
            continue
        full, held = dict(source.history(a, start=day)).get(day), dict(source.history(b, start=day)).get(day)
        if full is None or held is None:
            # named as absent only where the series is alive: Ireland's last figure is of 2016, and an old series is
            # not a missing day (the tester's note)
            if source.history(a, start=day - dt.timedelta(days=GAS_STORAGE_ABSENT_WITHIN_DAYS)):
                absent.append(name)
            continue
        rows.append((code, name, float(full), float(held)))
    if len(rows) < GAS_STORAGE_FEWEST:
        return None
    by_full, by_held = sorted(rows, key=lambda r: (r[2], r[1])), sorted(rows, key=lambda r: (r[3], r[1]))
    values = {"countries_count": float(len(rows)), "full_pct.EU": float(eu_value), "twh.EU": float(eu_held)}
    units = {"countries_count": "1", "full_pct.EU": "percent", "twh.EU": "TWh"}
    for code, _, full, held in by_full:
        values[f"full_pct.{code}"], units[f"full_pct.{code}"] = full, "percent"
    for code, _, full, held in by_held:
        values[f"twh.{code}"], units[f"twh.{code}"] = held, "TWh"
    low, high = GAS_STORAGE_NAMED

    def named(seq, i, fmt) -> str:
        said = [f"{(n[0].upper() + n[1:]) if k == 0 and fmt == 'lead' else n} ({r[i]:.2f}{'%' if i == 2 else ' TWh'})"
                for k, (c, n, *_) in enumerate(seq) for r in [next(x for x in rows if x[0] == c)]]
        return said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1]

    text = (f"Of the {len(rows)} EU countries with gas storage in the data, the least full on {day} were "
            f"{named(by_full[:low], 2, '')}; the fullest were {named(by_full[::-1][:high], 2, '')}. The EU as a whole was "
            f"{eu_value:.2f}% full. By the gas held, the smallest stores were {named(by_held[:high], 3, '')}, and the largest "
            f"{named(by_held[::-1][:high], 3, '')}; the EU as a whole held {eu_held:.2f} TWh. How full a country's storage is says "
            "nothing of how much gas it holds.")
    if absent:
        text += f" No figure for that day: {', '.join(absent)}."
    return Reading(
        key="storage_rank:eu", period=day, units="percent",
        title="EU gas storage by country: how full, and how much gas held, every country ranked",
        series_ids=[eu_full] + [GAS_STORAGE_FULL.format(c) for c, *_ in by_full] + [eu_twh] + [GAS_STORAGE_TWH.format(c) for c, *_ in by_held],
        values=values, value_units=units, context=text,
        note=("GIE's AGSI+ figures by country, each on the same day. Fullness is gas in storage as a share of the country's "
              "working gas volume; the gas held is in TWh. The ranking is of every EU country that has storage in the data on "
              "that day, made by code. A country with little storage can be nearly full and hold little gas, and a country "
              "without storage is not in the list."))


# A part and the total it belongs to, by the series' own IDs: every line of a Baker Hughes area (a basin, oil, gas,
# land, offshore, a drilling direction) is a count of some of that area's rigs.
PART_OF_TOTAL = [(re.compile(r"^BH\.(United_States|Canada|North_America)\.(?!Total\.)[A-Za-z_-]+\.W$"), "BH.{}.Total.W")]
PART_DEFAULT_DAYS = 365
PART_DAYS_OFF_MOST = 14


def total_of(series_id: str) -> str | None:
    """The series of the total this series is a part of, or None when code does not know it as a part of one."""
    for pattern, total in PART_OF_TOTAL:
        m = pattern.match(series_id or "")
        if m:
            return total.format(m.group(1))
    return None


def part_and_rest(source: DataSource, series_id: str, lookback_days: int = PART_DEFAULT_DAYS) -> Reading | None:
    """A part, the total it belongs to and the rest (the total less the part): each on the part's latest report and
    its change over the lookback, on the same two reports, with a sentence by code on which moved more in percent.
    None for a series that is not a known part of a total, or when a series lacks one of the two reports."""
    from . import metrics   # here, not at the top: metrics reads prose, and prose reads this module
    total_id = total_of(series_id)
    hit, whole = source.meta(series_id), source.meta(total_id) if total_id else None
    if hit is None or whole is None or lookback_days < 7:
        return None
    today = clock.today()
    start = today - dt.timedelta(days=lookback_days + 400)
    change = metrics.change_over(hit, [(d, v) for d, v in source.history(series_id, start=start) if d <= today], lookback_days)
    if change is None:
        return None
    totals = dict(source.history(total_id, start=start))
    d1, d0 = change.latest_period, change.base_period
    if d1 not in totals or d0 not in totals:
        return None
    # The part is of the total's own latest report, and the earlier report is the lookback away: a line with no rigs
    # has no weekly row, so its last row can be months old (Arkoma Woodford, 1 rig on 2026-10-09), and a gap in the
    # rows moved a year's base to 427 days (the tester's notes, 31 Dec 2026).
    if d1 != max(d for d in totals if d <= today) or abs((d1 - d0).days - lookback_days) > PART_DAYS_OFF_MOST:
        return None
    p1, p0, t1, t0 = change.latest_value, change.base_value, totals[d1], totals[d0]
    r1, r0 = round(t1 - p1, 6), round(t0 - p0, 6)
    if min(p0, t0, r0) <= 0 or p1 < 0 or r1 <= 0:
        return None      # a part larger than its total, nothing to take a percent of, or a part that is the whole total: no rest
    pct = lambda a, b: round((a - b) / abs(b) * 100, 6)   # noqa: E731
    values = {"part": p1, "part_before": p0, "part_change": round(p1 - p0, 6), "part_change_pct": pct(p1, p0),
              "rest": r1, "rest_before": r0, "rest_change": round(r1 - r0, 6), "rest_change_pct": pct(r1, r0),
              "total": t1, "total_before": t0, "total_change": round(t1 - t0, 6), "total_change_pct": pct(t1, t0),
              "part_share_pct": round(p1 / t1 * 100, 6), "part_share_pct_before": round(p0 / t0 * 100, 6),
              "lookback_days": float(lookback_days), "days_between": float((d1 - d0).days)}
    line = hit.name.split(", ", 1)[-1].split(" (")[0] if ", " in hit.name else series_id.split(".")[2].replace("_", " ")
    area = series_id.split(".")[1].replace("_", " ")
    area = "the United States" if area == "United States" else area
    unit = (hit.units or "rigs").lower()

    def moved(now: float, before: float) -> str:
        if now == before:
            return "did not change"
        return f"{'rose' if now > before else 'fell'} by {abs(now - before):,.0f} ({abs(pct(now, before)):.2f}%)"

    a, b = values["part_change_pct"], values["rest_change_pct"]
    if round(a, 2) == round(b, 2):
        verdict = f"In percent {line} and the rest moved alike."
    elif a > 0 > b or a < 0 < b or 0 in (round(a, 2), round(b, 2)):
        verdict = (f"{line} {'rose' if a > 0 else 'fell' if a < 0 else 'did not change'} while the rest "
                   f"{'rose' if b > 0 else 'fell' if b < 0 else 'did not change'}.")
    elif a > 0:
        verdict = f"In percent {line} rose by {'more' if a > b else 'less'} than the rest."
    else:
        verdict = f"In percent {line} fell by {'less' if a > b else 'more'} than the rest."
    text = (f"On {d1} Baker Hughes counted {p1:,.0f} {line} {unit} of {t1:,.0f} in {area}; the rest of {area} had {r1:,.0f}. "
            f"From {d0} to {d1} {line} {moved(p1, p0)}, the rest {moved(r1, r0)} and the total {moved(t1, t0)}. {verdict} "
            f"{line} was {values['part_share_pct']:.2f}% of the total on {d1}, against {values['part_share_pct_before']:.2f}% on {d0}.")
    reading = Reading(
        key=f"part_of_total:{series_id}:{int(lookback_days)}", period=d1, units=hit.units or "Rigs",
        title=f"{line} against the rest of {area}: the part, the rest and the total",
        series_ids=[series_id, total_id], values=values,
        value_units={k: ("percent" if "pct" in k else "days" if k in ("lookback_days", "days_between") else hit.units or "Rigs") for k in values},
        context=text,
        note=(f"The rest is {whole.name} less {hit.name}, worked out here on the same two reports. A part set against a total "
              "that includes it understates the difference between the part and everything else."))
    # No reading whose own sentences the answer check would send back: where a change equals a level ("1 rig of
    # 614 ... rose by 1") the check cannot tell them apart, and neither the stand-in nor a model could then say it
    # (31 of 436 parts and lookbacks in the tester's sweep).
    from .models import DeskAnswer
    said = DeskAnswer(facts=[], summary=text, readings=[reading], cites=[reading.key])
    return None if metrics.untraceable_numbers(said) + metrics.direction_problems(said) else reading


def outlook_for_model(reading: Reading) -> Reading:
    """The outlook reading as the model is handed it: a change that rounds to nought at the two decimals its text
    uses is given as 0, as the text says "unchanged". Handed the exact figure (a revision of -0.0037), the live model
    wrote "revised down by 0.00" in four answers of five to the same question (question 081 of the adviser's review
    and two paid checks of 30 Dec 2026). The reading the page shows, the sheet and the check keep the exact figure."""
    values = {k: (0.0 if k.startswith("change_") and round(v, 2) == 0 else v) for k, v in reading.values.items()}
    return reading.model_copy(update={"values": values})


def default_units(r: Reading) -> dict[str, str]:
    """The unit of each value of the readings whose values are of one unit (or of two, named): a curve, a crack, a
    futures spread or crack, a positioning. The rest (evidence, watch, surprises, arbitrage, scenarios) mix units
    without naming them, and their values stay of unknown unit: matched on the number alone."""
    from .engine import units_of
    kind = r.key.split(":", 1)[0]
    if kind in ("curve", "curve_move", "fspread", "positioning", "survey", "eia_outlook", "air_travel"):
        return units_of(r.values, r.units)   # a survey reading: prices and their differences; its counts need none
    if kind in ("crack", "fcrack"):
        out = units_of(r.values, "Dollars per Barrel")
        for k in r.values:
            if k.endswith("_per_gallon"):
                out[k] = "Dollars per Gallon"
            elif k == "gallons_per_barrel":
                out[k] = "gallons per barrel"
        return out
    return {}


def compute(source: DataSource, key: str) -> Reading | None:
    """Rebuild a reading from its key."""
    kind, _, rest = key.partition(":")
    try:
        if kind == "curve":
            return curve(source, rest)
        if kind == "air_travel":
            return air_travel(source) if rest == "us" else None
        if kind == "crude_with_reserve":
            return crude_with_reserve(source, int(rest))
        if kind == "hormuz_traffic":
            return hormuz_traffic(source) if rest == "week" else None
        if kind == "storage_rank":
            return gas_storage_by_country(source) if rest == "eu" else None
        if kind == "part_of_total":
            series_id, _, days = rest.rpartition(":")
            return part_and_rest(source, series_id, int(days))
        if kind == "eia_outlook":
            what, _, year = rest.partition(":")
            return eia_outlook(source, what, int(year))
        if kind == "curve_move":
            market, _, days = rest.partition(":")
            return curve_move(source, market, int(days))
        if kind == "crack":
            return crack(source, rest)
        if kind == "fcrack":
            return futures_crack(source, rest)
        if kind == "fspread":
            return futures_spread(source) if rest == "brent_wti" else None
        if kind == "positioning":
            return positioning(source, rest)
        if kind == "arb":
            return arbitrage(source, rest)
        if kind == "surprises":
            return surprises(source, rest)
        if kind == "watch":
            return watch(source, rest)
        if kind == "evidence":
            return evidence(source, rest)
        if kind == "record":
            from .record import record   # imported here: record.py stands apart from this module
            return record(source, rest)
        if kind == "balance":
            from .balance import balance
            return balance(source, rest)
        if kind == "survey":
            # The key also holds the survey year, or the survey quarter and the year its forecast is for: a reading
            # that no longer rebuilds to the SAME key (a new survey is out) differs from the source.
            r = survey(source, rest.split(":", 1)[0])
            return r if r is not None and r.key == key else None
        if kind in ("percentile", "seasonal"):
            series_id, _, years = rest.rpartition(":")
            if not years.isdigit():
                return None
            return (percentile if kind == "percentile" else seasonal)(source, series_id, int(years))
        if kind == "scenario":
            what, target, a, b, c = rest.split(":")
            fn = arbitrage_scenario if what == "arb" else crack_scenario if what == "crack" else None
            return fn(source, target, float(a), float(b), float(c)) if fn else None
    except (ValueError, KeyError):
        return None
    return None
