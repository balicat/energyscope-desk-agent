"""signal_backtest — event studies on the engine's own signals.

COPIED from the EnergyScope MCP package (energyscope-mcp 2.16.0, src/energyscope_mcp/backtest.py,
sha256 2fc962dd0a2361fa...), so that The Librarian's record and the MCP tool `signal_backtest` run the
same code. ONE change, marked "the Librarian" below: run() also returns the dates the episodes began, the
first and last dates of the signal series, the first date a z rule could be tested and whether the rule holds
on the last date. Nothing that the MCP tool prints is computed differently. es_agent/record.py turns the
result into a reading, and says where the inputs it passes differ from the MCP tool's default call.

The original description follows.


Implements the spec in EnergyScope/signal_backtest.md (2026-07-24):
point-in-time (expanding-window) predicate evaluation, episode de-clustering,
base rates beside conditionals, edge = conditional - base, n always surfaced,
n < 10 flagged low-confidence. Incomplete forward windows are excluded: a
horizon is scored only when the full window exists in the target data
(_fwd_pairs), so an ongoing episode never scores its own unfinished future.

The module is transport-agnostic: callers inject `fetch(series_ids, start)`
returning {series_id: [(yyyymmdd_str, float), ...]} sorted by date. The MCP
tool wrapper in server.py supplies a do_get-backed fetch; tests can supply
sparrow-backed or fixture fetchers.

v1 signal coverage (client-computable predicates):
  z-type    : crack_extreme, gasoline_crack_extreme, diesel_crack_extreme,
              freight_extreme, cushing_tight
  seasonal  : gasoline_undersupplied, crude_undersupplied, distillate_undersupplied
Curve-based signals (steep_backwardation, punishing_carry) are excluded in v1:
constant-maturity history starts 2024 — too short for honest episode counts.
"""

import math
import statistics
from datetime import datetime

MIN_OBS = 250          # expanding-window warmup for daily z signals
MIN_OBS_WEEKLY = 104   # two years for weekly z signals
LOW_CONF_N = 10

_CRACK_LEGS = {
    # name: (crude, gasoline, distillate, formula)
    "321": ("PET.RWTC.D", "PET.EER_EPMRU_PF4_RGC_DPG.D",
            "PET.EER_EPD2F_PF4_Y35NY_DPG.D",
            lambda w, g, h: (2 * g * 42 + h * 42 - 3 * w) / 3),
    "gasoline": ("PET.RWTC.D", "PET.EER_EPMRU_PF4_RGC_DPG.D", None,
                 lambda w, g, h: g * 42 - w),
    "diesel": ("PET.RWTC.D", None, "PET.EER_EPD2F_PF4_Y35NY_DPG.D",
               lambda w, g, h: h * 42 - w),
}

SIGNALS = {
    "crack_extreme": dict(
        kind="z", crack="321", threshold=3.0, direction="above",
        start="2020-01-01", target="self", unit="usd_bbl",
        thesis="down", claim="extreme cracks mean-revert"),
    "gasoline_crack_extreme": dict(
        kind="z", crack="gasoline", threshold=3.0, direction="above",
        start="2020-01-01", target="self", unit="usd_bbl",
        thesis="down", claim="extreme gasoline cracks mean-revert"),
    "diesel_crack_extreme": dict(
        kind="z", crack="diesel", threshold=3.0, direction="above",
        start="2020-01-01", target="self", unit="usd_bbl",
        thesis="down", claim="extreme diesel cracks mean-revert"),
    "freight_extreme": dict(
        kind="z", series="SHIP.BWET.D", threshold=3.0, direction="above",
        start=None, target="PET.RBRTE.D", unit="pct",
        thesis="down", claim="freight extremes precede crude weakness"),
    "cushing_tight": dict(
        kind="z", series="PET.W_EPC0_SAX_YCUOK_MBBL.W", threshold=-2.0,
        direction="below", weekly=True, start="2004-01-01",
        target="PET.RWTC.D", unit="pct",
        thesis="up", claim="Cushing scarcity is bullish prompt crude",
        definition_note=(
            "DEFINITION MISMATCH UNDER INVESTIGATION: the live engine's z "
            "(full-sample, computed through t) and this expanding-window "
            "point-in-time z are different statistics — the engine fires "
            "today while this replay finds n=0, so the backtest is not yet "
            "testing the signal the engine fires. Canonical is the engine's "
            "firing rule replayed point-in-time; until the definitions are "
            "reconciled (server-side port can reuse the engine's own "
            "predicate), treat these results as non-evidence.")),
    "gasoline_undersupplied": dict(
        kind="seasonal_low", series="PET.WGTSTUS1.W", start="1990-01-01",
        target="PET.RWTC.D", unit="pct",
        thesis="up", claim="record-low gasoline stocks are bullish crude"),
    "crude_undersupplied": dict(
        kind="seasonal_low", series="PET.WCESTUS1.W", start="1990-01-01",
        target="PET.RWTC.D", unit="pct",
        thesis="up", claim="record-low crude stocks are bullish crude"),
    "distillate_undersupplied": dict(
        kind="seasonal_low", series="PET.WDISTUS1.W", start="1990-01-01",
        target="PET.RWTC.D", unit="pct",
        thesis="up", claim="record-low distillate stocks are bullish crude"),
}


def _dt(p):
    return datetime.strptime(p, "%Y%m%d")


def _episodes(indices, dates, min_gap_days):
    """Rolling de-cluster per spec: a firing within min_gap_days of the
    PREVIOUS FIRING (not the episode start) extends the episode. A sustained
    firing run of any length is one episode."""
    eps, last = [], None
    for i in indices:
        if last is None or (_dt(dates[i]) - _dt(dates[last])).days > min_gap_days:
            eps.append(i)
        last = i
    return eps


def _expanding_z(vals):
    """Point-in-time z: z[i] uses strictly prior observations."""
    zs = [None] * len(vals)
    s = s2 = 0.0
    for i, v in enumerate(vals):
        if i >= 2:
            n = i
            mean = s / n
            var = (s2 - n * mean * mean) / (n - 1)
            sd = math.sqrt(var) if var > 0 else 0.0
            zs[i] = (v - mean) / sd if sd else 0.0
        s += v
        s2 += v * v
    return zs


def _fwd_pairs(target_series, fire_date, horizons):
    """Forward returns on the target from the first target obs >= fire_date."""
    dates = [d for d, _ in target_series]
    vmap = dict(target_series)
    fwd_dates = [d for d in dates if d >= fire_date]
    out = {}
    if not fwd_dates:
        return out
    base = vmap[fwd_dates[0]]
    for h in horizons:
        if len(fwd_dates) > h:
            out[h] = (base, vmap[fwd_dates[h]])
    return out


def _stats(deltas, base, thesis):
    n = len(deltas)
    if n == 0:
        return None
    q = sorted(deltas)
    med = statistics.median(deltas)
    hit = (sum(1 for d in deltas if (d < 0 if thesis == "down" else d > 0)) / n)
    return dict(
        n=n,
        median=round(med, 4),
        p25=round(q[max(0, int(0.25 * n))], 4),
        p75=round(q[min(n - 1, int(0.75 * n))], 4),
        hit_rate=round(hit, 2),
        base_rate_median=round(base, 4),
        edge=round(med - base, 4),
    )


def run(signal, fetch, target=None, horizons=(5, 10, 21, 63),
        history_start=None, min_gap_days=5, overrides=None):
    """Execute the backtest. Returns a dict per the spec's output shape."""
    if signal not in SIGNALS:
        return {"error": f"unknown signal '{signal}'. Supported: {', '.join(sorted(SIGNALS))}"}
    spec = dict(SIGNALS[signal])
    if overrides:
        spec.update({k: v for k, v in overrides.items() if k in ("threshold",)})
    start = history_start or spec.get("start")

    # ----- build the signal series -----
    if spec["kind"] == "z" and "crack" in spec:
        crude, gas, dist, formula = _CRACK_LEGS[spec["crack"]]
        need = [s for s in (crude, gas, dist) if s]
        data = fetch(need, start)
        keys = [dict(data[s]) for s in need]
        days = sorted(set.intersection(*[set(k) for k in keys]))
        gmap = dict(data[gas]) if gas else {}
        hmap = dict(data[dist]) if dist else {}
        wmap = dict(data[crude])
        sig_series = [(d, formula(wmap[d], gmap.get(d, 0.0), hmap.get(d, 0.0)))
                      for d in days]
        weekly = False
    elif spec["kind"] == "z":
        data = fetch([spec["series"]], start)
        sig_series = data[spec["series"]]
        weekly = spec.get("weekly", False)
    else:  # seasonal_low
        data = fetch([spec["series"]], start)
        sig_series = data[spec["series"]]
        weekly = True

    tgt_id = target or (None if spec["target"] == "self" else spec["target"])
    if tgt_id:
        tgt_series = fetch([tgt_id], start)[tgt_id]
        unit = "pct"
    else:
        tgt_series = sig_series
        unit = spec["unit"]

    dates = [d for d, _ in sig_series]
    vals = [v for _, v in sig_series]
    min_obs = MIN_OBS_WEEKLY if weekly else MIN_OBS

    # ----- firings, point-in-time -----
    fire_idx = []
    if spec["kind"] == "z":
        zs = _expanding_z(vals)
        thr = spec["threshold"]
        for i in range(min_obs, len(vals)):
            z = zs[i]
            if z is None:
                continue
            if (spec["direction"] == "above" and z > thr) or \
               (spec["direction"] == "below" and z < thr):
                fire_idx.append(i)
    else:  # seasonal_low: value below ALL prior-5-year same-week values
        by_year = {}
        for d, v in sig_series:
            by_year.setdefault(int(d[:4]), []).append((d, v))
        for i, (d, v) in enumerate(sig_series):
            y = int(d[:4])
            doy = _dt(d).timetuple().tm_yday
            priors = []
            for py in range(y - 5, y):
                cands = [(abs(_dt(pd).timetuple().tm_yday - doy), pv)
                         for pd, pv in by_year.get(py, [])]
                if cands:
                    priors.append(min(cands)[1])
            if len(priors) == 5 and v < min(priors):
                fire_idx.append(i)

    gap = max(min_gap_days, 35) if weekly else min_gap_days
    eps = _episodes(fire_idx, dates, gap)

    # ----- forward stats per horizon + base rates -----
    horizons = list(horizons)
    out_h = {}
    tgt_dates = [d for d, _ in tgt_series]
    tgt_vals = [v for _, v in tgt_series]
    for h in horizons:
        # base rate: unconditional same-horizon move over all target days
        if unit == "pct":
            base_moves = [tgt_vals[i + h] / tgt_vals[i] - 1
                          for i in range(len(tgt_vals) - h) if tgt_vals[i]]
        else:
            base_moves = [tgt_vals[i + h] - tgt_vals[i]
                          for i in range(len(tgt_vals) - h)]
        base = statistics.median(base_moves) if base_moves else 0.0
        deltas = []
        for i in eps:
            fw = _fwd_pairs(tgt_series, dates[i], [h]).get(h)
            if not fw:
                continue
            v0, v1 = fw
            deltas.append((v1 / v0 - 1) if unit == "pct" else (v1 - v0))
        st = _stats(deltas, base, spec["thesis"])
        if st:
            # Overlap rule (spec amendment 2026-07-24): episodes closer than
            # the horizon share forward-window days and pseudo-replicate.
            # n_clusters = episodes separated by >= the horizon in calendar
            # days (trading -> calendar x7/5). Never report n without it.
            h_cal = int(h * 7 / 5)
            clusters = 0
            last_d = None
            for i in eps:
                if last_d is None or (_dt(dates[i]) - _dt(last_d)).days >= h_cal:
                    clusters += 1
                    last_d = dates[i]
            st["n_clusters"] = clusters
            out_h[str(h)] = st

    # ----- caveats (the honesty guards) -----
    caveats = []
    if spec.get("definition_note"):
        caveats.append(spec["definition_note"])
    n_eps = len(eps)
    evaluable = {h: st["n"] for h, st in out_h.items()}
    if evaluable and min(evaluable.values()) < n_eps:
        caveats.append(
            f"episodes evaluable per horizon: {evaluable} (recent firings lack "
            f"full forward windows)")
    if n_eps < LOW_CONF_N:
        caveats.append(f"n={n_eps} — LOW CONFIDENCE (below {LOW_CONF_N})")
    if eps:
        years = [dates[i][:4] for i in eps]
        top_year, top_n = max(((y, years.count(y)) for y in set(years)),
                              key=lambda t: t[1])
        if top_n / len(eps) > 0.5:
            caveats.append(
                f"{top_n}/{len(eps)} episodes cluster in {top_year} — "
                "effectively a single-regime sample")

    return {
        "signal": signal,
        "claim_tested": spec["claim"],
        "thesis_direction": spec["thesis"],
        "target": tgt_id or "the signal series itself",
        "unit": unit,
        "history_start": start or "full history",
        "point_in_time": True,
        "n_firings": n_eps,
        "min_gap_days": gap,
        "horizons_trading_days": out_h,
        "caveats": caveats or ["none flagged"],
        # the Librarian: five additions, read from what run() already computed
        "episode_dates": [dates[i] for i in eps],
        "latest_date": dates[-1] if dates else None,
        "holds_on_latest": bool(fire_idx) and fire_idx[-1] == len(vals) - 1,
        "first_date": dates[0] if dates else None,
        "first_testable_date": dates[min_obs] if spec["kind"] == "z" and len(dates) > min_obs else None,
    }
