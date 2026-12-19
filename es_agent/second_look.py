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
    (leads.firing reads them from the reading's values).
A record and a balance call for no further look.
"""

from __future__ import annotations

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


def looks(reading) -> list[dict]:
    """The calls to make before answering from this reading: at most MOST, none twice."""
    out: list[dict] = []
    for signal in fired(reading):
        for look in SIGNAL_LOOKS[signal]:
            if len(out) < MOST and all(look["key"] != seen["key"] for seen in out):
                out.append(dict(look, args=dict(look["args"])))
    return out


def owed(readings, looked: set[str], returned, cites) -> tuple[list[dict], list[str]]:
    """What an answer citing `readings` still owes: the looks not made (their keys are not in `looked`, the calls
    asked for in this run whether answered or refused), and the keys of looks that were made and returned a reading
    (`returned`) which the answer does not cite. The validator sends the answer back for either."""
    asked = [look for r in readings for look in (_get(r, "look_further", []) or [])]
    not_made = list({look["key"]: look for look in asked if look["key"] not in looked}.values())
    not_told = sorted({look["key"] for look in asked if look["key"] in returned and look["key"] not in cites})
    return not_made, not_told
