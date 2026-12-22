"""Recompute an answer from the data source, independently of the run that produced it.

Used twice: by the `Grounded` evaluator on the test questions, and by
`serve.py` on every live answer, so the same check that scores the suite also
watches real traffic.
"""

from __future__ import annotations

import datetime as dt

from . import clock, engine, metrics, readings
from .models import DeskAnswer
from .sources import DataSource


def verify(answer: DeskAnswer, source: DataSource) -> list[str]:
    """Problems found; an empty list means every number matches a fresh computation."""
    problems = []
    for f in answer.facts:
        hit = source.meta(f.series_id)
        if hit is None:
            problems.append(f"{f.series_id} does not exist")
            continue
        lb = f.lookback_days or 0
        if not lb and any(x is not None for x in (f.base_period, f.base_value, f.change_abs, f.change_pct)):
            problems.append(f"{f.series_id}: a change on a latest value, which no tool returns")
        # Read as the tools read it (agent.read_fact): the whole series for a latest value, the lookback and 400
        # days for a change. Until 22 Dec 2026 a latest value was looked for in the last 400 days only, so a yearly
        # figure older than that (OPEC's annual tables) was given by the tool, passed the validator and then failed
        # here with "source has no value to compare": the answer was shown as not checked, and the public count of
        # failed checks went from 1 to 2 on a true answer (seen on 19 Dec, and again in the adviser's questions).
        hist = source.history(f.series_id, start=clock.today() - dt.timedelta(days=lb + 400)) if lb else source.history(f.series_id)
        truth = metrics.change_over(hit, hist, lb) if lb else metrics.latest_obs(hit, hist)
        if truth is None:
            problems.append(f"{f.series_id}: source has no value to compare")
            continue
        tv = truth.latest_value if lb else truth.value
        tp = truth.latest_period if lb else truth.period
        if f.latest_period != tp or not metrics.close(f.latest_value, tv):
            problems.append(f"{f.series_id}: source says {tp}={tv}, answer says {f.latest_period}={f.latest_value}")
        elif lb and not (metrics.close(f.change_pct, truth.change_pct) and metrics.close(f.base_value, truth.base_value)):
            problems.append(f"{f.series_id}: change differs from source")
    start = clock.today() - dt.timedelta(days=400)
    for s in answer.spreads:
        a, b = source.meta(s.series_a), source.meta(s.series_b)
        truth = a and b and metrics.spread_of(a, source.history(s.series_a, start=start), b, source.history(s.series_b, start=start))
        if not truth or s.period != truth.period or not metrics.close(s.spread, truth.spread):
            problems.append(f"spread {s.series_a} minus {s.series_b} differs from source")
            continue
        if not readings.pairing_note(s.series_a, s.series_b)[1] or readings.frequency_note(source, s.series_a, s.series_b):
            problems.append(f"spread {s.series_a} minus {s.series_b} subtracts two prices of different kinds")
            continue
        extras, context, note = readings.spread_context(source, s.series_a, s.series_b, s.period)
        if s.context != context or s.note != note or set(s.extras) != set(extras) or not all(
            metrics.close(extras[k], s.extras[k]) for k in extras
        ):
            problems.append(f"spread {s.series_a} minus {s.series_b}: history differs from source")
    for r in answer.readings:
        # A reading the server computed is checked by sending its request again; one computed here is rebuilt here.
        truth = engine.rebuild(source, r) if r.request else readings.compute(source, r.key)
        if truth is None or truth.period != r.period or truth.context != r.context or truth.counter != r.counter or truth.table != r.table or set(truth.values) != set(r.values) or not all(
            metrics.close(truth.values[k], r.values[k]) for k in r.values
        ):
            problems.append(f"reading {r.key} differs from source")
    bad = metrics.untraceable_numbers(answer)
    if bad:
        problems.append(f"summary numbers {bad} trace to nothing")
    problems += [f"direction: {p}" for p in metrics.direction_problems(answer)]
    return problems
