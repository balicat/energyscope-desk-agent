"""The second look.

A signal or a contradiction is an indication to look, not a conclusion: stocks below their range, a crack at an
extreme, a contradiction firing say that something is unusual, and the next question is what is really happening.
The agent takes that second look itself before it answers. Which look a firing signal calls for is a table here,
not the model's choice: the record (how often it has happened, and what followed) and, for a stock signal, the
balance (which flows put the barrels there).

`looks(reading)` reads what fired from the reading's own values and returns the calls to make. The agent's tools
attach them to the reading they return (`Reading.look_further`), the instructions tell the model to make them
before answering, and the output validator sends back an answer that cites such a reading without having looked
(agent.grounded). At most `MOST` looks for one reading, in the order of the table; a look that the data refuses
counts as made.

What fires:
  - a seasonal reading of US crude, distillate or gasoline stocks that is below (or above) the range of the same
    week in the previous five years: the same rule the record's stock conditions use;
  - the server's signals over its live snapshot, and the tightness scorecard: the signals each says fired
    (leads.firing reads them from the reading's values);
  - a contradiction in the server's signals reading (two or more signals firing together). It says that the
    readings hold at once, not why: its look is the one call that fetches what separates its explanations
    (contradictions.LOOKS), and it comes before the looks of the single signals, one contradiction at most.
A record and a balance call for no further look.
"""

from __future__ import annotations

import re

from . import contradictions
from .leads import firing
from .record import RULES

MOST = 2

_RECORD_WHY = {
    "crude_undersupplied": "US crude stocks are low for the season",
    "distillate_undersupplied": "US distillate stocks are low for the season",
    "gasoline_undersupplied": "US gasoline stocks are low for the season",
    "crack_extreme": "the 3-2-1 crack is at an extreme",
    "gasoline_crack_extreme": "the gasoline crack is at an extreme",
    "diesel_crack_extreme": "the distillate crack is at an extreme",
    "freight_extreme": "tanker freight is at an extreme",
}


def _record(signal: str) -> dict:
    # The record is of its own condition, which is not the server signal's rule: the reason names it, and the
    # record says whether it holds now.
    return {"tool": "get_record", "args": {"signal": signal}, "key": f"record:{signal}",
            "why": (f"{_RECORD_WHY[signal]}: the record of a stricter condition ({RULES[signal]}), whether it holds now, how "
                    "often it has held before, and what the price did afterwards")}


def _balance(product: str, what: str) -> dict:
    return {"tool": "get_balance", "args": {"product": product}, "key": f"balance:{product}",
            "why": f"{what}: which flows (production, imports, runs or demand, exports) put the barrels there"}


# A firing signal and the looks it calls for, in order. The order of this table is the order of preference when
# several signals fire: stocks first (they have both looks), then margins, then freight.
SIGNAL_LOOKS: dict[str, list[dict]] = {
    "crude_undersupplied": [_record("crude_undersupplied"), _balance("crude", "US crude stocks are low for the season")],
    "distillate_undersupplied": [_record("distillate_undersupplied"),
                                 _balance("distillate", "US distillate stocks are low for the season")],
    "gasoline_undersupplied": [_record("gasoline_undersupplied")],
    "crude_oversupplied": [_balance("crude", "US crude stocks are high for the season")],
    "distillate_oversupplied": [_balance("distillate", "US distillate stocks are high for the season")],
    "crack_extreme": [_record("crack_extreme")],
    "gasoline_crack_extreme": [_record("gasoline_crack_extreme")],
    "diesel_crack_extreme": [_record("diesel_crack_extreme")],
    "freight_extreme": [_record("freight_extreme")],
}

# A stock series' seasonal reading: the signal that stands for "below the range" and for "above the range".
STOCK_SERIES: dict[str, tuple[str, str | None]] = {
    "PET.WCESTUS1.W": ("crude_undersupplied", "crude_oversupplied"),
    "PET.WDISTUS1.W": ("distillate_undersupplied", "distillate_oversupplied"),
    "PET.WGTSTUS1.W": ("gasoline_undersupplied", None),
}


def _get(reading, name, default=None):
    return reading.get(name, default) if isinstance(reading, dict) else getattr(reading, name, default)


def fired(reading) -> list[str]:
    """The signals this reading says fired, among those with a second look."""
    key = _get(reading, "key", "") or ""
    kind = key.split(":", 1)[0]
    if kind == "seasonal":
        series = key.split(":")[1] if key.count(":") >= 2 else ""
        low, high = STOCK_SERIES.get(series, (None, None))
        note = (_get(reading, "note", "") or "").lower()
        hit = low if note.startswith("below the range") else high if note.startswith("above the range") else None
        return [hit] if hit else []
    if kind in ("signals", "evidence"):
        now = set(firing(reading))
        return [s for s in SIGNAL_LOOKS if s in now]
    return []


# The server's signals reading lists every signal that fires in the whole market. A question that read it for one
# thing was sent to look at another: "Is it a mild winter for gas demand?" read the signals for the weather ones,
# was told to fetch the distillate record and the distillate balance because distillate stocks were low, and ran out
# of model requests (the adviser's public questions, 21 Dec 2026). So a look that comes from the SIGNALS reading is
# owed only when the question is about that signal's subject, or about the signals themselves. A reading asked for
# on purpose (a seasonal comparison of a stock, the tightness scorecard) keeps its looks whatever the question says.
#
# The tester's review of the first form (22 Dec 2026) is in the lists below. "heating" was a distillate word, so
# "How many heating degree days did the US have this week?" still owed both distillate looks: only "heating oil" is.
# "fire" was a word about the signals, so "Did the refinery fire matter for gas?" owed them. And a question about
# stocks that names no product ("Which US inventories are tight?", "Are US fuel stocks low?") owed nothing while
# distillate stocks were the lowest of five years: the words for stocks and for oil products count for every stock
# signal.
# signal. But only when the question names no market of its own (the tester's second note): "Are US gas stocks
# high?", "Are energy stocks cheap against oil?" and "How do US commercial crude stocks compare ...?" each say
# which market they mean, and it is not distillate.
_ABOUT_SIGNALS = {"signal", "signals", "contradiction", "contradictions", "firing", "regime", "flags"}
_STOCKS = {"stocks", "inventories", "inventory", "fuel", "fuels", "products", "petroleum"}
# Two subjects are named in two words, and their second word is crude's: "heating oil" is distillate, and "oil
# products" are distillate and gasoline (the tester's last note: "Are oil products tight?" pointed at crude). The
# question is read with each joined into one word, so its "oil" is not counted for crude.
_JOINED = {" heating oil ": " heatingoil ", " oil products ": " oilproducts ", " oil product ": " oilproducts ",
           # the US strategic reserve, named in two or three words (the longer first). Its own words alone are not a
           # subject: "reserves" is also proved reserves and spare capacity, "strategic" an outlook (the tester, 27
           # Dec 2026: "What are Saudi Arabia's proved oil reserves?" owed the look at the US reserve).
           " strategic petroleum reserves ": " strategicreserve ", " strategic petroleum reserve ": " strategicreserve ",
           " strategic reserves ": " strategicreserve ", " strategic reserve ": " strategicreserve "}
_CRUDE = {"crude", "oil", "wti", "brent", "cushing"}
_DISTILLATE = {"distillate", "distillates", "diesel", "gasoil", "ulsd", "heatingoil", "oilproducts"}
_GASOLINE = {"gasoline", "petrol", "rbob", "oilproducts"}
_OTHER_MARKETS = {"gas", "lng", "coal", "power", "electricity", "shares", "share", "equities", "equity"}
_MARGIN = {"crack", "cracks", "margin", "margins", "refining", "refiner", "refiners", "refinery", "refineries"}
_FREIGHT = {"freight", "tanker", "tankers", "shipping"}
SIGNAL_SUBJECT: dict[str, set[str]] = {
    "crude_undersupplied": _CRUDE, "crude_oversupplied": _CRUDE,
    "distillate_undersupplied": _DISTILLATE, "distillate_oversupplied": _DISTILLATE,
    "gasoline_undersupplied": _GASOLINE,
    "crack_extreme": _MARGIN, "gasoline_crack_extreme": _MARGIN | _GASOLINE, "diesel_crack_extreme": _MARGIN | _DISTILLATE,
    "freight_extreme": _FREIGHT,
}
# The signals about a stock level: the general words for stocks count for these, and for no other signal.
STOCK_SIGNALS = {"crude_undersupplied", "crude_oversupplied", "distillate_undersupplied", "distillate_oversupplied",
                 "gasoline_undersupplied"}


# The words that make a contradiction's look owed, beside the words about the signals themselves: the words for
# what the contradiction itself is about (the curve, a build, a margin), and NOT the general words for crude or a
# product. "Is crude short?" keeps the record and the balance of crude stocks, as before: it does not give one of
# them up for the curve because a curve contradiction fires. And no weather word: "Is it a mild winter for gas
# demand?" must not owe the distillate balance because cold_snap_low_distillate fires (that question ran out of
# model requests on 21 Dec 2026).
_CURVE = {"curve", "backwardation", "backwardated", "contango", "carry", "structure", "prompt", "timespread", "timespreads"}
CONTRADICTION_SUBJECT: dict[str, set[str]] = {
    "regime_curve_destruction": _CURVE,
    "forced_storage_build": _CURVE | {"storage", "cushing"},
    "crude_build_products_at_lows": {"build", "builds", "built", "building"},
    "freight_locked_arb": _FREIGHT | {"arbitrage", "arb"},
    "cold_snap_low_distillate": _DISTILLATE,
    "diesel_clean_long": _MARGIN,
    "gasoline_overhang": _MARGIN,
    "refiner_margin_trap": _MARGIN,
    "fundamental_rally": {"spread", "positioning", "positioned"},
    "high_runs_low_gasoline": {"runs", "utilisation", "utilization", "refinery", "refineries", "refiners"},
    "reserve_masks_crude_draw": {"spr", "strategicreserve"},
}
# These words are shared with markets that are not oil: a yield curve, the gas forward curve, EU gas storage, an
# LNG build-out, the spread between two gas hubs. A question that names such a market owes no look for an oil
# contradiction on the strength of a shared word (the tester's review, 22 Dec 2026: with the signals in hand, "Is
# the yield curve inverted?" owed the Brent curve). A word about the signals themselves still owes it.
_NOT_OIL = _OTHER_MARKETS | {"yield", "yields", "bond", "bonds", "treasury", "treasuries", "rates", "ttf", "henry", "nbp", "jkm"}


def _words(question: str) -> set[str]:
    """The question's whole words, lower case, with a subject named in two words joined into one (_JOINED)."""
    text = " " + " ".join(w.lower() for w in re.findall(r"[A-Za-z]+", question)) + " "
    for two, one in _JOINED.items():
        text = text.replace(two, one)
    return set(text.split())


def asked_about_contradiction(name: str, question: str) -> bool:
    """Is the question about this contradiction's subject, or about the signals themselves? By whole words: a word
    about the signals; or one of the contradiction's own words in a question that names no market other than oil."""
    words = _words(question)
    return bool(words & _ABOUT_SIGNALS or (words & CONTRADICTION_SUBJECT.get(name, set()) and not words & _NOT_OIL))


def asked_about(signal: str, question: str) -> bool:
    """Is the question about this signal's subject, or about the signals themselves? By whole words.

    Its own subject's words or phrase; or a word about the signals; or, for a stock signal, a general word for
    stocks or oil products in a question that names no market of its own (no product, no gas, coal, power or
    shares)."""
    words = _words(question)
    if words & _ABOUT_SIGNALS or words & SIGNAL_SUBJECT.get(signal, set()):
        return True
    names_a_market = bool(words & (_CRUDE | _DISTILLATE | _GASOLINE | _OTHER_MARKETS))
    return signal in STOCK_SIGNALS and bool(words & _STOCKS) and not names_a_market


# ---- a change of US commercial crude stocks, and the strategic reserve over the same weeks ---------------------
# Not a signal: a figure that is right and misleads alone. When commercial crude and the Strategic Petroleum Reserve
# together moved the other way from commercial crude alone (readings.reserve_turns), whatever says commercial
# crude's change over those weeks owes the reading of the three (readings.crude_with_reserve): a fact of the series
# over a lookback (agent.get_change), and the readings that say its four-week change.
def reserve_look(lookback_days: int) -> dict:
    days = int(lookback_days)
    return {"tool": "get_crude_with_reserve", "args": {"lookback_days": days}, "key": f"crude_with_reserve:{days}",
            "why": ("over these weeks commercial crude and the Strategic Petroleum Reserve together moved the other way from "
                    "commercial crude alone: give the change of commercial crude, of the reserve and of the two together, "
                    "never the first alone")}


def crude_change_days(reading) -> int | None:
    """The lookback over which this reading says a change of US commercial crude stocks: four weeks for the crude
    balance and for the tightness scorecard (whose stocks line is the four-week change), its own for a changes
    reading that holds the series; None for any other reading."""
    key = _get(reading, "key", "") or ""
    if key in ("balance:crude", "evidence:crude_tightness"):
        return 28
    parts = key.split(":")
    if parts[0] == "changes" and len(parts) == 3 and "PET.WCESTUS1.W" in parts[1].split(",") and parts[2].isdigit():
        return int(parts[2])
    return None


# ---- a storage level, and its season -------------------------------------------------------------------------
# "EU gas storage was 54.84% full on 2026-12-26", and nothing else, with a caveat that no seasonal comparison was
# computed (the adviser's review, question 076, 28 Dec 2026): the level was just above the lowest of that week in
# five years. How full gas storage is means little without the time of year, so the latest value of such a series
# owes the comparison with the same week of the last five years. A short list on purpose: the series whose level
# is asked for by itself and read against the season by everybody who quotes it.
_LEVEL_WITH_SEASON = re.compile(r"^AGSI\.[A-Z]{2,3}\.FULL_PCT\.D$")
SEASON_YEARS = 5


def season_look(series_id: str) -> dict | None:
    """The seasonal comparison a latest value of this series owes, or None for any other series."""
    if not _LEVEL_WITH_SEASON.match(series_id or ""):
        return None
    return {"tool": "get_seasonal", "args": {"series_id": series_id, "years": SEASON_YEARS}, "key": f"seasonal:{series_id}:{SEASON_YEARS}",
            "why": ("how full gas storage is tells little without the time of year: where the level stands against the same week "
                    "of the last five years, their low, high and average. Say how far it is above the lowest of those years "
                    "(above_seasonal_min); five years is the comparison asked for, not a short history")}


def _copy(look: dict) -> dict:
    return dict(look, args={k: list(v) if isinstance(v, list) else v for k, v in look["args"].items()})


# The key of the reading each tool a look can call returns, from the call's own arguments.
_KEY_OF = {
    "get_record": lambda a: f"record:{a['signal']}",
    "get_balance": lambda a: f"balance:{a['product']}",
    "get_changes": lambda a: f"changes:{','.join(a['series_ids'])}:{int(a['lookback_days'])}",
    "get_curve": lambda a: f"curve:{a['market']}",
    "get_curve_move": lambda a: f"curve_move:{a['market']}:{int(a.get('days', 30))}",
    "get_crack_spread": lambda a: f"crack:{a['kind']}",
    "get_positioning": lambda a: f"positioning:{a['market']}",
    "get_maintenance": lambda a: "maintenance:PET.WPULEUS3.W",
    "get_crude_with_reserve": lambda a: f"crude_with_reserve:{int(a.get('lookback_days', 28))}",
    "get_seasonal": lambda a: f"seasonal:{a['series_id']}:{int(a.get('years', 5))}",
    "get_hormuz_traffic": lambda a: "hormuz_traffic:week",
}


def key_of(tool: str, args: dict) -> str | None:
    """The key of the reading this tool call asks for, for the tools a look can call; None for any other tool, or
    for arguments that give no key. The agent notes it when the call is asked for, so a look counts as taken
    whether the data then answers or refuses."""
    made = _KEY_OF.get(tool)
    try:
        return made(args) if made else None
    except (KeyError, TypeError, ValueError):
        return None


# A reading of PortWatch's count at the Strait of Hormuz alone (a percentile, a seasonal comparison, its history):
# before answering from it, the two counts of ALL vessels side by side over the same days, PortWatch's from broadcast
# positions and UKMTO's corroborated one. On 27 Dec 2026 a public answer called tanker traffic through Hormuz "not
# normal" at "0.0 vessels/day" from the first count alone, on a day when the second held 33 transits.
# Since 30 Dec 2026 the look is the reading of the two counts with the level of 2022 (readings.hormuz_traffic): it was
# get_changes of the two daily series over seven days, which set the counts side by side on one day and gave no level
# to measure them against (the outside review's item 4; idea 416).
HORMUZ_LOOK = {
    "tool": "get_hormuz_traffic", "args": {}, "key": "hormuz_traffic:week",
    "why": ("this reading is PortWatch's count at the Strait of Hormuz, taken from the positions ships broadcast over AIS: a "
            "ship that goes dark, its AIS off, is not in it. UKMTO's corroborated count of its newest week beside PortWatch's "
            "count of the same seven days shows how much of the traffic the broadcast count holds, and the level of 2022 "
            "gives both something to be measured against. Lead with UKMTO's count, say which count each figure is, and do "
            "not call the PortWatch figure the number of ships that passed"),
}


def about_hormuz_count(reading) -> bool:
    """Is this a reading of PortWatch's Hormuz series and of nothing else? Not the reading the look itself asks for
    (without a recent count by UKMTO it holds PortWatch's series alone)."""
    if (_get(reading, "key", "") or "").startswith("hormuz_traffic:"):
        return False
    ids = [str(i) for i in (_get(reading, "series_ids", []) or [])]
    return bool(ids) and all(i.startswith("PORTWATCH.HORMUZ.") for i in ids)


def looks(reading, question: str | None = None) -> list[dict]:
    """The calls to make before answering from this reading: at most MOST, none twice. With the run's question,
    a signals reading gives only the looks the question is about; with none (a control, a reading rebuilt for a
    check) every firing signal's looks, as before.

    A contradiction that fires goes first, with its one look, and only the first such contradiction in the
    reading's order: the rest of the room is the single signals', so an answer about what fires still says how
    often the strongest stock or margin signal has happened."""
    key = _get(reading, "key", "") or ""
    narrowed = question is not None and key.split(":", 1)[0] == "signals"
    out: list[dict] = [_copy(HORMUZ_LOOK)] if about_hormuz_count(reading) else []
    for name in contradictions.firing(reading):
        if narrowed and not asked_about_contradiction(name, question):
            continue
        look = contradictions.LOOKS.get(name)
        if look is not None:
            out.append(_copy(look))
            break
    for signal in fired(reading):
        if narrowed and not asked_about(signal, question):
            continue
        for look in SIGNAL_LOOKS[signal]:
            if len(out) < MOST and all(look["key"] != seen["key"] for seen in out):
                out.append(_copy(look))
    return out


def owed(readings, looked: set[str], returned, cites) -> tuple[list[dict], list[str]]:
    """What an answer citing `readings` still owes: the looks not made (their keys are not in `looked`, the calls
    asked for in this run whether answered or refused), and the keys of looks that were made and returned a reading
    (`returned`) which the answer does not cite. The validator sends the answer back for either."""
    asked = [look for r in readings for look in (_get(r, "look_further", []) or [])]
    not_made = list({look["key"]: look for look in asked if look["key"] not in looked}.values())
    not_told = sorted({look["key"] for look in asked if look["key"] in returned and look["key"] not in cites})
    return not_made, not_told
