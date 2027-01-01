"""Chart data for an answer: the history behind the numbers, drawn by the page.

Built by code from the data source after the answer is written. The model never sees or
supplies a chart: it cannot plot a number it could not quote.
"""

from __future__ import annotations

import datetime as dt

from . import clock, readings
from .sources import parse_period
from .models import DeskAnswer
from .sources import DataSource

MAX_CHARTS = 3
MAX_POINTS = 180


def _thin(hist: list[tuple[dt.date, float]]) -> list[list]:
    """At most MAX_POINTS points, always keeping the latest."""
    step = max(1, -(-len(hist) // MAX_POINTS))
    kept = hist[::-1][::step][::-1]
    return [[d.isoformat(), round(v, 4)] for d, v in kept]


def _line(title: str, units: str, hist, lines: dict[str, float] | None = None) -> dict | None:
    if len(hist) < 5:
        return None
    return {"kind": "line", "title": title, "units": units, "points": _thin(hist),
            "lines": [{"label": k, "value": round(v, 4)} for k, v in (lines or {}).items()]}


def _bands(values: dict[str, float], prefix: str = "") -> dict[str, float]:
    return {"90th percentile": values[f"{prefix}p90"], "10th percentile": values[f"{prefix}p10"]}


# server readings drawn from the table the server sent with them: (column, what the line is)
_SERVER_ROWS = {"volatility": ("rolling_vol", "rolling volatility"), "rolling_correlation": ("correlation", "rolling correlation"),
                "hp_filter": ("trend", "trend")}
# server readings drawn as the series itself over the reading's window
_SERIES_CHART = {"history", "stats", "returns", "breakpoints", "outliers", "bubble_test", "seasonality", "unit_root", "acf",
                 "describe"}


def _start(r) -> dt.date:
    """The first day of a reading's window: its request's start, or a year before its date."""
    try:
        return dt.date.fromisoformat((r.request or {}).get("body", {}).get("start", ""))
    except ValueError:
        return r.period - dt.timedelta(days=366)


def _two_counts(r, source: DataSource) -> dict | None:
    """The Strait of Hormuz by both counts on the same days: UKMTO's corroborated transits a day as the line, IMF
    PortWatch's count from broadcast positions as a second line (`more`), and PortWatch's average of the base year
    as the level. The answer gives the two as figures; a reader sees how far apart they are, and how far both are
    below that level, only with both drawn together (the owner's question of 1 Jan 2027: "we have PortWatch and
    UKMTO, can we not show in a chart together?").

    From the first day UKMTO's daily count has, to the reading's day. A day PortWatch has not published, or lacks, is
    None there: left empty, never drawn as nought. A page that does not know `more` draws UKMTO's line and the level.
    None without a UKMTO week in the reading or without five days of UKMTO's daily count."""
    if "ukmto_week" not in r.values or source.meta(readings.UKMTO_ALL) is None:
        return None
    days = [(d, v) for d, v in source.history(readings.UKMTO_ALL, start=r.period - dt.timedelta(days=366)) if d <= r.period]
    chart = _line("Strait of Hormuz: all vessels a day, by the two counts", "transits a day", days,
                  {f"PortWatch {readings.HORMUZ_BASE_YEAR}": r.values["portwatch_2022_a_day"]})   # short: it is written beside the line
    if chart is None:
        return None
    # What the note may say of the two counts: UKMTO counts what it can CORROBORATE, so a ship that broadcasts nothing
    # and is confirmed by no report is in neither count (its own report of 2027-01-01: of 262 US-facilitated transits
    # about 80% could be corroborated). A first form said such a ship "is in UKMTO's count and not in PortWatch's";
    # code prints this under every such answer and no check reads it (the tester's review of bda8cff, 1 Jan 2027).
    busy = f"{readings.HORMUZ_BASE_YEAR} was the busiest full year" in (r.context or "")
    chart["note"] = (f"The dashed line is IMF PortWatch's average of {readings.HORMUZ_BASE_YEAR} for all vessels"
                     + (", the busiest full year of its count" if busy else "") + ". PortWatch sees only ships that broadcast "
                     "their position; UKMTO also counts ships it can confirm from other reports. Both counts are minimums.")
    seen = dict(source.history(readings.HORMUZ_PORTWATCH_ALL, start=days[0][0]))
    chart["label"] = "UKMTO, transits it corroborated"
    chart["more"] = [{"label": "IMF PortWatch, ships that broadcast their position",
                      "points": [[day, round(seen[dt.date.fromisoformat(day)], 4) if dt.date.fromisoformat(day) in seen else None]
                                 for day, _ in chart["points"]]}]
    return chart


def charts_for(answer: DeskAnswer, source: DataSource) -> list[dict]:
    out: list[dict | None] = []
    days = 366 * readings.HISTORY_YEARS
    for r in answer.readings:
        kind, _, rest = r.key.partition(":")
        if kind == "hormuz_traffic":
            out.append(_two_counts(r, source))
        elif kind == "curve":
            months = [k for k in r.values if k[1:].isdigit()]
            out.append({"kind": "curve", "title": f"{r.title}, {r.period}", "units": r.units,
                        "points": [[m, r.values[m]] for m in months], "lines": []})
        elif kind == "arb" and rest == "us_crude_to_europe":
            d = r.period
            parts = readings.futures_spread_parts(source)
            spread = [(dd, v) for dd, v in parts[1] if dd <= d] if parts else []
            freight = [(dd, v) for dd, v in source.history(readings.FREIGHT, start=clock.today() - dt.timedelta(days=days)) if dd <= d]
            out.append(_line(f"Brent minus WTI on futures, {parts[0]} delivery" if parts else "", "Dollars per Barrel",
                             spread, _bands(r.values, "spread_")))
            out.append(_line("Tanker freight proxy (Breakwave tanker ETF)", "USD, closing price", freight, _bands(r.values, "freight_")))
        elif kind == "arb":
            hist = [(dd, round(v[0] / readings.GALLONS_PER_TONNE_GASOIL - v[1], 6))
                    for dd, v in readings.aligned(source, [readings.GASOIL, readings.NYH_DIESEL], days)]
            out.append(_line("ICE gasoil minus New York Harbor diesel", "Dollars per Gallon", hist, _bands(r.values, "difference_")))
        elif kind == "fspread":
            parts = readings.futures_spread_parts(source)
            if parts:
                out.append(_line(r.title, r.units, parts[1], _bands(r.values, "spread_")))
        elif kind == "fcrack":
            parts = readings.futures_crack_parts(source, rest)
            if parts:
                hist = [(dd, round(readings.crack_value(rest, *v), 6)) for dd, v in parts[1]]
                out.append(_line(r.title, r.units, hist, _bands(r.values, "crack_")))
        elif kind == "crack":
            out.append(_line(f"{rest} crack spread", "Dollars per Barrel", readings.crack_history(source, rest), _bands(r.values, "crack_")))
        elif kind == "percentile":
            sid = r.series_ids[0]
            hist = [(d, v) for d, v in source.history(sid, start=_start(r)) if d <= r.period]
            out.append(_line(r.title, r.units, hist, {"95th percentile": r.values["p95"], "5th percentile": r.values["p5"]}
                             if "p95" in r.values and "p5" in r.values else None))
        elif kind == "positioning":
            hist = source.history(r.series_ids[0], start=clock.today() - dt.timedelta(days=7 * readings.PERCENTILE_WEEKS + 30))
            out.append(_line(f"{r.title}: net position", "contracts", hist[-readings.PERCENTILE_WEEKS:], _bands(r.values, "net_")))
        elif kind == "seasonal":
            sid = r.series_ids[0]
            hist = source.history(sid, start=clock.today() - dt.timedelta(days=366 * 2))
            out.append(_line(f"{source.meta(sid).name}, last two years", r.units, hist,
                             {"average, same time of year": r.values["seasonal_avg"]} if "seasonal_avg" in r.values else None))
        elif r.request and kind in _SERVER_ROWS:
            # the server's own table behind the reading: a rolling volatility, a rolling correlation, a trend
            column, label = _SERVER_ROWS[kind]
            try:
                rows = source.action(r.request["action"], r.request["body"]).get("rows") or []
            except Exception:
                rows = []
            pts = []
            for row in rows:
                try:
                    pts.append((parse_period(str(row["period"])), float(row[column])))
                except (KeyError, TypeError, ValueError):
                    continue
            out.append(_line(f"{r.title}: {label}", r.units, pts))
        elif kind == "spread_stats":
            a, b = r.series_ids
            out.append(_line(r.title, r.units, readings.spread_history(source, a, b, (r.period - _start(r)).days + 1),
                             {"mean": r.values["mean"]} if "mean" in r.values else None))
        elif r.request and r.series_ids and kind in _SERIES_CHART:
            sid = r.series_ids[0]
            hist = [(d, v) for d, v in source.history(sid, start=_start(r)) if d <= r.period]
            out.append(_line(f"{source.meta(sid).name}, {_start(r)} to {r.period}", source.meta(sid).units, hist))
    for s in answer.spreads:
        if not readings.pairing_note(s.series_a, s.series_b)[1]:
            continue  # a monthly-average contract against a dated one: the line would step at every roll
        out.append(_line(f"{s.name_a} minus {s.name_b}", s.units, readings.spread_history(source, s.series_a, s.series_b, 366),
                         _bands(s.extras) if "p10" in s.extras else None))
    for f in answer.facts:
        out.append(_line(f.name, f.units, source.history(f.series_id, start=clock.today() - dt.timedelta(days=366))))
    return [c for c in out if c][:MAX_CHARTS]
