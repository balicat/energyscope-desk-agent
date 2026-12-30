"""Is the data pipeline quiet enough to read today's lake for a while?

The release gate reads today's lake twice (the scripted model, then the live one, about ten minutes together) while the
data pipeline may reload a dataset under it. On 29 Dec 2026 a gate's lake step ran in the minute the 22:30 run reloaded
the Brent curve: two number checks read the lake across the reload and the gate was blocked before its paid step; the
same step alone passed two minutes later. A reload during the paid step would cost one of a commit's two live runs.

    python ops/pipeline_quiet.py --need 12          # quiet for the next 12 minutes? waits up to 45 for it

It asks Dagster (GraphQL, DAGSTER_GRAPHQL or http://localhost:3333/graphql) for the runs in progress and each running
schedule's next tick. Quiet: no run started, starting or queued, and no schedule due within --need minutes. Not quiet:
it waits and asks again, up to --wait minutes.

Exit 0: quiet. Also exit 0 when Dagster cannot be asked or answers in a form this does not know: the line says so and
the gate goes on as it did before this check existed (with the pipeline down nothing reloads either). A reload under
the gate makes false blocks and wasted runs, never a false pass, so this check saves runs and guards nothing that
goes live.
Exit 1: still not quiet after --wait minutes.
Exit 2: with --strict, when Dagster could not be asked. For a free check on the lab server: after an upgrade that
renames a field every gate would say "pipeline not asked" and go on, and nobody would see it (the tester, 30 Dec 2026).

Standard library only. It reads; it starts and stops nothing.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request

URL = os.environ.get("DAGSTER_GRAPHQL", "http://localhost:3333/graphql")
# A schedule that fires often and almost always skips: the retry of a failed EIA pull, at 5 and 35 past each hour,
# which launches nothing unless a failure note is there. Counting it would leave no twelve quiet minutes in an hour.
# A run it does launch is still seen as a run in progress.
IGNORE = os.environ.get("GATE_IGNORE_SCHEDULES", "eia_api_again_schedule")
QUERY = ("{ runsOrError(filter: {statuses: [STARTED, STARTING, QUEUED]}) { ... on Runs { results { jobName status } } } "
         "repositoriesOrError { ... on RepositoryConnection { nodes { schedules { name scheduleState { status } "
         "futureTicks(limit: 1) { results { timestamp } } } } } } }")
AFTER_A_TICK = 30   # seconds after a schedule's minute before asking again: its run has to exist to be seen


def ask(url: str = URL, timeout: float = 15) -> dict:
    req = urllib.request.Request(url, data=json.dumps({"query": QUERY}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def state(doc: dict) -> tuple[list[str], list[tuple[float, str]]]:
    """(the jobs with a run in progress, (next tick, name) of every running schedule). ValueError for an answer of
    another form: an error answer, or a Dagster that names these fields differently."""
    try:
        data = doc["data"]
        runs = [r["jobName"] for r in data["runsOrError"]["results"]]
        ticks = [(float(s["futureTicks"]["results"][0]["timestamp"]), s["name"])
                 for repo in data["repositoriesOrError"]["nodes"] for s in repo["schedules"]
                 if s["scheduleState"]["status"] == "RUNNING" and s["futureTicks"]["results"]]
    except (KeyError, TypeError, IndexError, ValueError) as e:
        raise ValueError(f"an answer of another form ({type(e).__name__}: {e})") from None
    return runs, ticks


def verdict(runs: list[str], ticks: list[tuple[float, str]], now: float, need_minutes: float,
            ignore: frozenset[str] = frozenset()) -> tuple[bool, str, float]:
    """(quiet?, one sentence, seconds to wait before asking again; 0 when quiet)."""
    if runs:
        return False, f"{len(runs)} pipeline run(s) in progress: {', '.join(sorted(runs))}", 20.0
    counted = sorted((t, n) for t, n in ticks if n not in ignore)
    due = [(t, n) for t, n in counted if t - now < need_minutes * 60]
    if due:
        t, n = due[0]
        return False, f"{n} is due in {max(0.0, (t - now) / 60):.0f} min, inside the {need_minutes:g} min needed", max(0.0, t - now) + AFTER_A_TICK
    if counted:
        t, n = counted[0]
        return True, f"no run in progress, the next scheduled run is in {(t - now) / 60:.0f} min ({n})", 0.0
    return True, "no run in progress and no schedule running", 0.0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--need", type=float, default=12, help="minutes of quiet needed from now (12)")
    ap.add_argument("--wait", type=float, default=45, help="minutes to wait for it at most (45)")
    ap.add_argument("--strict", action="store_true", help="exit 2 when the pipeline cannot be asked (a check of this check)")
    args = ap.parse_args()
    ignore = frozenset(n for n in IGNORE.replace(",", " ").split() if n)
    deadline = time.time() + args.wait * 60
    said = None
    while True:
        try:
            runs, ticks = state(ask())
        except Exception as e:   # the pipeline's own trouble is not a reason to hold a release: say it and go on
            print(f"pipeline not asked ({type(e).__name__}: {str(e)[:120]}): going on without the check")
            return 2 if args.strict else 0
        now = time.time()
        quiet, sentence, pause = verdict(runs, ticks, now, args.need, ignore)
        if quiet:
            print(f"pipeline quiet: {sentence}")
            return 0
        if now + pause > deadline:
            print(f"pipeline not quiet after {args.wait:g} min: {sentence}. Start the gate again later.", file=sys.stderr)
            return 1
        if sentence != said:
            print(f"waiting for the pipeline: {sentence}", flush=True)
            said = sentence
        time.sleep(pause)


if __name__ == "__main__":
    sys.exit(main())
