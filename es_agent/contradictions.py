"""What code adds under a contradiction that fires.

A contradiction says that two or more readings hold at once. It does not say why. For each contradiction in the
server's catalogue this module holds, and code puts under the signals reading when it fires:

  - the explanations that would each produce the same readings (`explanations`), the observation that would tell
    them apart (`separates`) and what would end the reading (`ends_when`): NOTES;
  - how often it has fired, as one sentence written by code from counted figures, or that its history is too
    short to say: RECORD and `record()`;
  - one further look, the call that fetches what separates the explanations where a tool can: LOOKS and `look()`.
    The second look (second_look.py) puts it before the looks of the single signals.

The text of NOTES is the adviser's draft of 22 Dec 2026 for the build list's step 9 (the EnergyScope notes hold
it as `competing-explanations-draft.md`), with five changes listed where it was taken in. It is A DRAFT, NOT
REVIEWED BY AN ANALYST, and the table says so in its last row. It claims transparency only: in experiments,
listing competing explanations did not make analysts more accurate (Mandel, Karvetski and Dhami 2018).

The table is for the reader. The model is handed the reading without it (`for_model`), as with the balance: a
sentence or a figure in a table is not a value, so nothing would hold what the model wrote about it to its number
or its side. The reading's text says the table is there.

When the server's catalogue gains a contradiction this module has no entry for, the table says so in that row
and nothing else changes: engine_controls.py checks that every contradiction of the recorded catalogue has one.
"""

from __future__ import annotations

import datetime as dt

from . import clock
from .models import Reading

STATUS = ("A draft, not reviewed by an analyst. It is here so the reading can be questioned: listing the "
          "explanations of a reading has not been shown to make anyone more accurate about it.")

NOTES: dict[str, dict] = {
    "crude_build_products_at_lows": {
        "reads": ("Crude built by much more than is usual for the week while gasoline and "
                  "distillate stocks are both low for the season. (Its crude leg since 22 Dec "
                  "2026: a build more than 1.5 standard deviations above the usual change.)"),
        "explanations": [
            "Refiners ran less, so crude backed up and products were not made.",
            "Refiners ran normally and product demand or exports took the barrels.",
            "Imports arrived in a lump, or exports slipped a week: timing, not a trend.",
        ],
        "separates": ("The crude balance for the last four weeks: refinery inputs against usual "
                      "tells (a) from (b); imports and exports against usual tell (c). For (b), "
                      "product supplied and distillate exports against usual."),
        "ends_when": ("Crude stops building against the usual change, or either product returns "
                      "inside its five-year range."),
    },
    "diesel_clean_long": {
        "reads": "The diesel crack is extreme while distillate stocks are not high.",
        "explanations": [
            "Distillate is short: stocks are low and demand or exports are pulling.",
            ("Crude is cheap relative to products, so every crack is wide, not diesel in "
             "particular."),
            ("A refinery or regional problem: the national figures look normal and one region does "
             "not."),
        ],
        "separates": ("The gasoline crack beside the diesel crack tells (a) from (b): if both are "
                      "extreme it is crude. East Coast distillate stocks against national tell "
                      "(c)."),
        "ends_when": ("The diesel crack falls back inside three standard deviations, or distillate "
                      "stocks rise above their seasonal range."),
    },
    "forced_storage_build": {
        "reads": "Cushing stocks are building fast while the curve pays not to store.",
        "explanations": [
            "Barrels are stuck inland: pipelines out of Cushing are full or down.",
            "A delivery squeeze is unwinding and barrels are being returned to the hub.",
            ("The backwardation is at the far end of the curve and the prompt spread is flat, so "
             "storing for a month costs little."),
        ],
        "separates": ("Gulf Coast crude stocks and the Brent-WTI spread tell (a): stuck barrels "
                      "show as Gulf Coast draws and a wider spread. The WTI first-to-second-month "
                      "spread tells (c). Nothing held tells (b) directly."),
        "ends_when": ("The weekly Cushing build falls below 5%, or the twelve-month spread narrows "
                      "to less than 15% of the front price."),
    },
    "freight_locked_arb": {
        "reads": "The Brent-WTI spread is wide while tanker freight is extreme.",
        "explanations": [
            ("Freight is the reason the spread is wide: it costs too much to move US crude, so the "
             "spread has to pay for it."),
            ("The two have separate causes: the spread is wide because of Cushing or US supply, "
             "and freight is high because of longer voyages or fewer ships."),
            "The freight measure is misleading: it is a fund price, not a rate on the route.",
        ],
        "separates": ("Cannot be separated with the data held. There is no freight rate by route "
                      "and no cargo count. US crude exports against usual is the nearest thing: if "
                      "exports hold up, the arbitrage is working and (a) is doubtful."),
        "ends_when": "The spread's z-score falls below 2, or the freight measure falls below 3.",
    },
    "fundamental_rally": {
        "reads": ("The Brent-WTI spread is wide while WTI fund positioning is in the middle of its "
                  "range."),
        "explanations": [
            "A physical cause on the WTI side: Cushing, pipelines or US supply.",
            "A physical cause on the Brent side: the North Sea, or demand east of Suez.",
            "Funds are positioned in Brent, not WTI, so the WTI figure misses the crowding.",
        ],
        "separates": ("Cushing stocks and the WTI prompt spread tell (a). Brent fund positioning "
                      "from the ICE report tells (c). For (b) the data holds little: the Brent "
                      "curve's own steepness is the only reading."),
        "ends_when": ("The spread's z-score falls below 2, or WTI positioning leaves the 30th to "
                      "70th percentile band."),
    },
    "gasoline_overhang": {
        "reads": ("The gasoline crack is extreme while gasoline stocks are above their seasonal "
                  "range."),
        "explanations": [
            ("The stock figure lags: the crack is pricing a shortage the weekly report has not "
             "shown yet."),
            ("The stocks are in the wrong place or the wrong grade: plenty nationally, short in "
             "the pricing hub."),
            "Crude is cheap, so the crack is wide for that reason.",
        ],
        "separates": ("East Coast gasoline stocks tell (b). The diesel crack beside the gasoline "
                      "crack tells (c). Next week's report tells (a)."),
        "ends_when": ("The crack falls back inside three standard deviations, or gasoline stocks "
                      "return inside their range."),
    },
    "refiner_margin_trap": {
        "reads": ("The 3-2-1 crack is extreme while gasoline stocks are above their seasonal "
                  "range."),
        "explanations": [
            "The margin is carried by diesel, not gasoline.",
            "Refiners are about to raise runs and add to a gasoline surplus.",
            ("The stocks are in the wrong place or the wrong grade: plenty nationally, short in "
             "the pricing hub."),
        ],
        "separates": ("The gasoline crack and the diesel crack separately tell (a). Refinery "
                      "utilisation, and whether it is rising, tells (b)."),
        "ends_when": ("The crack falls back inside three standard deviations, or gasoline stocks "
                      "return inside their range."),
    },
    "regime_curve_destruction": {
        "reads": ("The curve is in steep backwardation by two measures. It is one condition, not "
                  "two."),
        "explanations": [
            "Prompt barrels are short now and expected to be less short later.",
            ("The far end has fallen: the market expects lower prices a year out, whatever the "
             "prompt."),
            "A squeeze in the front contract alone.",
        ],
        "separates": ("Which end moved over the last month: the front month or the twelfth. The "
                      "first-to-second-month spread tells (c): a squeeze shows there and not "
                      "further out. Stocks against the seasonal range tell (a)."),
        "ends_when": ("The twelve-month spread narrows to less than $10, or to less than 15% of "
                      "the front price."),
    },
    "supply_shock_signature": {
        "reads": ("Oil and equity volatility have been rising together while tanker freight is "
                  "extreme. (Its first leg since 22 Dec 2026: the 60-day correlation of daily "
                  "changes, counted while WTI is rising.)"),
        "explanations": [
            "A supply disruption: oil up, risk up, ships rerouted.",
            ("A demand or risk-off move that happens to coincide with a freight spike that has its "
             "own cause."),
            ("A freight extreme that has already lasted for months, so that the pattern rests on "
             "the first leg alone."),
        ],
        "separates": ("Tanker transits through Hormuz, Bab el-Mandeb and Suez tell (a) from (b): a "
                      "disruption shows as lost transits. Oil and equities moving in opposite "
                      "directions points to scarcity; together, to demand."),
        "ends_when": ("The correlation of daily changes falls to 0.2 or below, or WTI is no longer "
                      "above its level of 20 trading days before, or the freight z-score falls to "
                      "3 or below."),
    },
    "opec_revision_vs_price": {
        "reads": "OPEC cut its demand forecast while the WTI price is high against its history.",
        "explanations": [
            "High prices are cutting demand, and OPEC is recording it.",
            "The revision is noise: a tenth of a million barrels a day, one month.",
            "The price is high for supply reasons and the demand view is a separate matter.",
        ],
        "separates": ("Whether the revisions have run in one direction for three months tells (a) "
                      "from (b). Product supplied against usual is the only demand reading held, "
                      "and it is US only."),
        "ends_when": ("The next monthly report revises by less than 0.1, or the price falls below "
                      "its 95th percentile."),
    },
    "high_runs_low_gasoline": {
        "reads": ("Refinery utilisation is above 92% while gasoline stocks are below their "
                  "seasonal range."),
        "explanations": [
            "Demand or exports are taking gasoline as fast as it is made.",
            "Refiners are making diesel, not gasoline: high runs, low gasoline yield.",
            "Stocks are low after an outage and runs have only just recovered.",
        ],
        "separates": ("Gasoline product supplied and exports against usual tell (a). Distillate "
                      "stocks and the two cracks tell (b). The run of utilisation over the last "
                      "eight weeks tells (c)."),
        "ends_when": "Utilisation falls below 92%, or gasoline stocks return inside their range.",
    },
    "cold_snap_low_distillate": {
        "reads": ("It is colder than normal where homes heat with oil while distillate stocks are "
                  "low for the season."),
        "explanations": [
            "The cold is drawing stocks that were already low.",
            ("Stocks are low for another reason (exports, low runs) and the cold is a coincidence "
             "of one week."),
            "National stocks are low but the East Coast, where the heating is, is supplied.",
        ],
        "separates": ("East Coast distillate stocks tell (c). The distillate balance tells (a) "
                      "from (b): product supplied against usual, and exports. Whether the cold has "
                      "lasted more than a week tells how much weight to put on it."),
        "ends_when": ("The degree-day reading returns inside two standard deviations, or "
                      "distillate stocks return inside their range."),
    },
    "arb_shut_but_eu_drawing": {
        "reads": "Spread wide, freight extreme, European oil stocks low.",
        "explanations": [
            "Europe is short because US barrels cannot get there economically.",
            "Europe is short for its own reasons: refinery runs, sanctions, a cold spell.",
            "The stock figure is annual and says nothing about now.",
        ],
        "separates": ("Cannot be separated with the data held: no route freight, no monthly "
                      "European stocks. US crude exports against usual is the nearest reading."),
        "ends_when": "Any one of the three legs stops.",
    },
    "rotterdam_squeeze": {
        "reads": "Dutch stocks low, spread wide, freight extreme.",
        "explanations": [
            "Europe is short because US barrels cannot get there economically.",
            "Europe is short for its own reasons: refinery runs, sanctions, a cold spell.",
            "The stock figure is annual and says nothing about now.",
            "A local matter at the hub: a refinery or terminal.",
        ],
        "separates": "Cannot be separated with the data held. There is no series for the hub.",
        "ends_when": "Any one of the three legs stops.",
    },
    "us_comfortable_eu_tight": {
        "reads": "Stocks high on one side of the Atlantic and low on the other.",
        "explanations": [
            "The arbitrage is not moving barrels: freight, or the spread does not pay.",
            "Timing: cargoes are on the water.",
            ("The two figures are not comparable: weekly US crude against European total oil at "
             "another frequency."),
        ],
        "separates": ("The Brent-WTI spread and the freight measure tell (a) in part. US crude "
                      "exports against usual tell (b) in part. (c) is true until the European "
                      "series is monthly."),
        "ends_when": "Either side returns inside its range.",
    },
    "eu_comfortable_us_tight": {
        "reads": "Stocks high on one side of the Atlantic and low on the other.",
        "explanations": [
            "The arbitrage is not moving barrels: freight, or the spread does not pay.",
            "Timing: cargoes are on the water.",
            ("The two figures are not comparable: weekly US crude against European total oil at "
             "another frequency."),
        ],
        "separates": ("The Brent-WTI spread and the freight measure tell (a) in part. US crude "
                      "exports against usual tell (b) in part. (c) is true until the European "
                      "series is monthly."),
        "ends_when": "Either side returns inside its range.",
    },
    "global_stocks_tight": {
        "reads": "Stocks low on both sides of the Atlantic.",
        "explanations": [
            "A world shortage.",
            "An Atlantic matter only: Asia is supplied.",
            "Stocks are low by choice: backwardation makes holding them costly.",
        ],
        "separates": ("The curve tells (c): steep backwardation and low stocks go together by "
                      "design. Nothing held observes Asia, so (a) and (b) cannot be separated."),
        "ends_when": "Either side returns inside its range.",
    },
    "flow_freight_divergence": {
        "reads": "European oil imports falling while freight has not collapsed.",
        "explanations": [
            "Demand is falling and ships are scarce for other reasons.",
            "Imports are falling because supply is cut off, which also lengthens voyages.",
            "The import figure is annual and three months of change cannot be read from it.",
        ],
        "separates": ("Chokepoint transits tell (b). Otherwise cannot be separated with the data "
                      "held."),
        "ends_when": ("Imports stop falling by more than 10% over three months, or freight "
                      "collapses."),
    },
}


# ---- how often each has fired -------------------------------------------------------------------------------
#
# Counted once, not live: the figures below are static and each carries the day its data ended. Counted ONE way
# for all (the tester, 22 Dec 2026): weeks in which every required signal held, and episodes, where an episode
# is a firing after four weeks without one. Where they come from:
#   - fundamental_rally, refiner_margin_trap, gasoline_overhang: the adviser's study of 21 Dec 2026
#     (research/partial-contradictions/results-2026-12-21.json, `firing_episodes`), its runs merged by the
#     four-week rule (8 runs of fundamental_rally are 7 episodes; the same merge gives the 13 the tester counted
#     for the old form of crude_build_products_at_lows from that file's 32 runs).
#   - crude_build_products_at_lows: the tester's count of 22 Dec 2026 with the rule as it is since that day (the
#     crude leg is a build larger than usual for the week): 12 of 1,824 weeks, 10 episodes, the last in the week
#     of 2026-08-07. With the leg it had before (any build over a million barrels) it was 49 weeks and 13 episodes.
#   - high_runs_low_gasoline, cold_snap_low_distillate: the tester's count of 22 Dec 2026 with its own code over
#     the live rules (183 of 1,824 weeks, 13 of 1,435). The study's file of that day has the same episodes over a
#     window a few weeks shorter (10.1 percent of 1,818; 1.0 percent of 1,431).
#   - supply_shock_signature: the tester's count of 22 Dec 2026 with the leg it has since that day; its WTI spot
#     data ended on 2026-12-15.
#   - "short": the legs' own data begin too late for a count to mean anything; the date is the first value of the
#     series in the lake on 22 Dec 2026.
RECORD: dict[str, dict] = {
    "crude_build_products_at_lows": {
        "kind": "weekly", "first": "1992-01-03", "last": "2026-12-11", "weeks": 1824, "true_weeks": 12,
        "episodes": 10, "last_began": "in the week of 2026-08-07",
        "rule": "Counted with the rule as it is since 2026-12-22: the crude leg is a build larger than usual for the week."},
    "fundamental_rally": {
        "kind": "weekly", "first": "2008-06-06", "last": "2026-12-11", "weeks": 966, "true_weeks": 15,
        "episodes": 7, "last_began": "in the week of 2026-09-11"},
    "refiner_margin_trap": {
        "kind": "weekly", "first": "1992-01-24", "last": "2026-12-11", "weeks": 1793, "true_weeks": 2,
        "episodes": 2, "last_began": "in the week of 2011-02-11"},
    "gasoline_overhang": {
        "kind": "weekly", "first": "1992-01-24", "last": "2026-12-11", "weeks": 1793, "true_weeks": 0, "episodes": 0},
    "high_runs_low_gasoline": {
        "kind": "weekly", "first": "1992-01-03", "last": "2026-12-11", "weeks": 1824, "true_weeks": 183,
        "episodes": 23, "last_began": "in the week of 2026-05-22"},
    "cold_snap_low_distillate": {
        "kind": "weekly", "first": "1999-06-18", "last": "2026-12-11", "weeks": 1435, "true_weeks": 13,
        "episodes": 7, "last_began": "in October 2022"},
    "supply_shock_signature": {
        "kind": "text",
        "text": ("Its freight leg has data from 2023-05-03 only, too short a history to say how often it fires. "
                 "Counted daily from July 2023 to 2026-12-15 with the rule as it is since 2026-12-22, it was true on "
                 "105 days, in three spells; the longest, 58 days, lay between 2026-07-16 and 2026-10-30.")},
    "regime_curve_destruction": {
        "kind": "short", "why": "both its legs need the Brent twelve-month price, which the data holds from 2025-12-01"},
    "forced_storage_build": {
        "kind": "short", "why": "one of its legs needs the Brent twelve-month price, which the data holds from 2025-12-01"},
    "freight_locked_arb": {
        "kind": "short", "why": "its freight leg has data from 2023-05-03"},
    "opec_revision_vs_price": {
        "kind": "short", "why": "its OPEC leg reads a series of five yearly values, the first for 2023"},
    "diesel_clean_long": {"kind": "text", "text": "Its firing history has not been counted."},
}
_NO_EUROPE = ("It cannot fire today: one of its legs reads European data that the live snapshot does not "
              "evaluate. There is no firing history to count.")
for _name in ("arb_shut_but_eu_drawing", "rotterdam_squeeze", "us_comfortable_eu_tight", "eu_comfortable_us_tight",
              "global_stocks_tight", "flow_freight_divergence"):
    RECORD[_name] = {"kind": "text", "text": _NO_EUROPE}


def record(name: str) -> str:
    """How often this contradiction has fired, as one or two sentences written from RECORD; "" for a name it does
    not hold."""
    r = RECORD.get(name)
    if not r:
        return ""
    if r["kind"] == "text":
        return r["text"]
    if r["kind"] == "short":
        return f"History too short to say how often it fires: {r['why']}."
    span = f"{r['weeks']:,} weeks of data from {r['first']} to {r['last']}"
    if not r["episodes"]:
        return f"It has not fired once in {span}."
    one = r["episodes"] == 1
    said = (f"In {span} it was true in {r['true_weeks']} of them, in {r['episodes']} separate episode{'' if one else 's'} "
            f"(an episode is a firing after four weeks without one); the last began {r['last_began']}.")
    return said + (" " + r["rule"] if r.get("rule") else "")


# ---- the look that fetches what separates the explanations ------------------------------------------------
#
# One call each, where a tool of the Librarian's fetches the first separating observation the note names. None
# where the note says the data held cannot separate them, or where the observation is already in the signals
# reading (supply_shock_signature: the ship transits are metrics of that reading since 22 Dec 2026).
def _look(tool: str, args: dict, key: str, why: str) -> dict:
    return {"tool": tool, "args": args, "key": key, "why": why}


# Which end of the Brent curve moved is asked of CONTRACTS, never of the nearby-month series. ICE.BRENT.M1.D is
# the February contract in December and was the January contract in November: across the first of a month its
# "change" holds the step from one contract to the next, and in a steep backwardation that step is large and
# always down. On 22 Dec 2026 the nearby months over 30 days read M1 -1.96 and M12 -1.48, "both fell about
# alike", while the two contracts themselves had moved +0.66 and -0.80: the front rose and the far end fell
# (the tester's review of the first form of this look, which asked for the nearby months). So the look names the
# three contracts that ARE the first, second and twelfth month on the curve's latest day, found in the data by
# their settlement that day, as readings._nearby_month finds one: no roll calendar is repeated here.
CURVE_MARKET = "ICE.BRENT"
CURVE_MONTHS = (1, 2, 12)
CURVE_DAYS = 30


def _add_months(ym: str, k: int) -> str:
    total = int(ym[:4]) * 12 + int(ym[5:7]) - 1 + k
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def curve_contracts(source, market: str = CURVE_MARKET, months: tuple[int, ...] = CURVE_MONTHS) -> list[str] | None:
    """The dated contracts that are these nearby months on the last day all of them have a price: for each, the
    series <market>.<YYYY-MM>.D that settled at the nearby month's own price that day, looked for from the
    nearby month's number to two delivery months further on. None when any of them cannot be found."""
    start = clock.today() - dt.timedelta(days=14)
    nearby = [dict(source.history(f"{market}.M{n}.D", start=start)) for n in months]
    days = sorted(set.intersection(*(set(h) for h in nearby))) if all(nearby) else []
    if not days:
        return None
    day, out = days[-1], []
    for n, prices in zip(months, nearby):
        hit = None
        for k in range(n, n + 3):
            sid = f"{market}.{_add_months(day.isoformat()[:7], k)}.D"
            px = dict(source.history(sid, start=day - dt.timedelta(days=5))).get(day)
            if px is not None and abs(px - prices[day]) < 1e-6:
                hit = sid
                break
        if hit is None or hit in out:
            return None
        out.append(hit)
    return out


def _curve_look(source) -> dict | None:
    ids = curve_contracts(source) if source is not None else None
    if not ids:
        return None
    return _look(
        "get_changes", {"series_ids": ids, "lookback_days": CURVE_DAYS}, f"changes:{','.join(ids)}:{CURVE_DAYS}",
        "the contradiction regime_curve_destruction fires (the Brent curve is steeply backwardated by two measures): "
        f"which end moved over the last {CURVE_DAYS} days is what separates its explanations. These are the contracts "
        f"that are the first, second and twelfth month of the curve today, in that order ({', '.join(ids)}), each "
        "followed as one contract over the whole stretch. Call them the first-month, second-month and twelfth-month "
        "contract. Do not use the nearby-month series (M1, M12) for this: they step to the next contract at the "
        "start of a month, and that step is not a move of the market")


# A look is a call, or a function of the data source that gives the call (or None when it cannot be built).
LOOKS: dict = {
    "regime_curve_destruction": _curve_look,
    "crude_build_products_at_lows": _look(
        "get_balance", {"product": "crude"}, "balance:crude",
        "the contradiction crude_build_products_at_lows fires (crude built while gasoline and distillate stocks are "
        "low): refinery inputs, imports and exports against usual are what separates its explanations"),
    "freight_locked_arb": _look(
        "get_balance", {"product": "crude"}, "balance:crude",
        "the contradiction freight_locked_arb fires (the Brent-WTI spread is wide while freight is extreme): US crude "
        "exports against usual is the nearest observation held to whether the arbitrage is moving barrels"),
    "cold_snap_low_distillate": _look(
        "get_balance", {"product": "distillate"}, "balance:distillate",
        "the contradiction cold_snap_low_distillate fires (colder than normal while distillate stocks are low): "
        "demand and exports against usual are what separates its explanations"),
    "diesel_clean_long": _look(
        "get_crack_spread", {"kind": "gasoline"}, "crack:gasoline",
        "the contradiction diesel_clean_long fires (the diesel crack is extreme while distillate stocks are not "
        "high): the gasoline crack beside it separates a shortage of distillate from cheap crude, which widens both"),
    "gasoline_overhang": _look(
        "get_crack_spread", {"kind": "distillate"}, "crack:distillate",
        "the contradiction gasoline_overhang fires (the gasoline crack is extreme while gasoline stocks are high): "
        "the distillate crack beside it separates a gasoline matter from cheap crude, which widens both"),
    "refiner_margin_trap": _look(
        "get_crack_spread", {"kind": "gasoline"}, "crack:gasoline",
        "the contradiction refiner_margin_trap fires (the 3-2-1 crack is extreme while gasoline stocks are high): "
        "the gasoline crack on its own separates a margin carried by diesel from one carried by gasoline"),
    "forced_storage_build": _look(
        "get_curve", {"market": "wti"}, "curve:wti",
        "the contradiction forced_storage_build fires (Cushing stocks are building fast while the curve pays not "
        "to store): the WTI first-to-second-month spread separates a backwardation at the far end only from one "
        "at the front"),
    "fundamental_rally": _look(
        "get_positioning", {"market": "brent"}, "positioning:brent",
        "the contradiction fundamental_rally fires (the Brent-WTI spread is wide while WTI fund positioning is in "
        "the middle of its range): Brent fund positioning separates funds crowded in Brent from a physical cause"),
    "high_runs_low_gasoline": _look(
        "get_maintenance", {}, "maintenance:PET.WPULEUS3.W",
        "the contradiction high_runs_low_gasoline fires (refinery runs are high while gasoline stocks are low): "
        "whether runs were unusually low in recent weeks separates stocks still low after an outage from "
        "demand taking the gasoline as fast as it is made"),
}

def look(name: str, source=None) -> dict | None:
    """The look of this contradiction: its call as it stands, or built from the data when it depends on the day
    (the curve's contracts). None when it has none, or when it needs the data and no source is given."""
    made = LOOKS.get(name)
    return made(source) if callable(made) else made


def _get(reading, name, default=None):
    return reading.get(name, default) if isinstance(reading, dict) else getattr(reading, name, default)


def firing(reading) -> list[str]:
    """The contradictions a signals reading says fire, in the reading's own order, read from its values: it
    carries `<contradiction>.<signal>.score` for each required signal of a contradiction that fires, and for no
    other."""
    key = _get(reading, "key", "") or ""
    if key.split(":", 1)[0] != "signals":
        return []
    values = _get(reading, "values", {}) or {}
    return list(dict.fromkeys(k.split(".", 1)[0] for k in values if k.endswith(".score") and k.count(".") == 2))


HEADER = ["Contradiction firing", "What could explain it, what separates the explanations, and how often it has fired"]


def table(names: list[str]) -> list[list[str]]:
    """The table shown under a signals reading for the contradictions that fire: two columns, one block of rows for
    each, and the status of the text as its last row. [] when none fires."""
    if not names:
        return []
    rows = [list(HEADER)]
    for name in names:
        note = NOTES.get(name)
        if not note:
            rows.append([name, "No explanations have been written for this contradiction yet."])
            continue
        rows.append([name, note["reads"]])
        rows += [[f"Explanation ({chr(97 + i)})", text] for i, text in enumerate(note["explanations"])]
        rows.append(["What separates them", note["separates"]])
        rows.append(["It would end when", note["ends_when"]])
        rows.append(["How often it has fired", record(name) or "Not counted."])
    rows.append(["Status of this table", STATUS])
    return rows


# What the reading's text says about the table, so the model can point to it without having it.
POINTER = ("For each contradiction firing, the page shows a table with this reading: the explanations that would each "
           "produce it, what separates them, what would end it and how often it has fired. The table is a draft, not "
           "reviewed by an analyst.")


def for_model(reading: Reading) -> Reading:
    """The signals reading as the model is handed it: without the table. The reader's reading keeps it."""
    return reading.model_copy(update={"table": []}) if reading.table else reading
