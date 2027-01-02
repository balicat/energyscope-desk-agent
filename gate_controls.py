"""Controls for the release gate's own tools: the pipeline check (ops/pipeline_quiet.py) and the report's drafts.

    python gate_controls.py

No model, no network: Dagster's answers are made up here, and the report is written by the suite on the frozen data.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "ops"))
import pipeline_quiet as pq  # noqa: E402

checks: list[tuple[str, bool, str]] = []
NOW = 1_800_000_000.0


def sched(name: str, minutes: float | None, status: str = "RUNNING") -> dict:
    return {"name": name, "scheduleState": {"status": status},
            "futureTicks": {"results": [] if minutes is None else [{"timestamp": NOW + minutes * 60}]}}


def doc(runs: list[str], schedules: list[dict]) -> dict:
    return {"data": {"runsOrError": {"results": [{"jobName": j, "status": "STARTED"} for j in runs]},
                     "repositoriesOrError": {"nodes": [{"schedules": schedules}]}}}


def judge(runs, schedules, need=12, ignore=("eia_api_again_schedule",)):
    return pq.verdict(*pq.state(doc(runs, schedules)), NOW, need, frozenset(ignore))


# 1. the verdict
quiet, why, pause = judge([], [sched("ice_pipeline_schedule", 43), sched("nymex_pipeline_schedule", 53)])
checks.append(("nothing running and the next run 43 minutes off: quiet, and the sentence names that run",
               quiet and pause == 0 and "43 min" in why and "ice_pipeline_schedule" in why, why))
quiet, why, pause = judge(["ice_pipeline"], [sched("nymex_pipeline_schedule", 53)])
checks.append(("a run in progress: not quiet, named, asked again soon", not quiet and "ice_pipeline" in why and 0 < pause <= 60, why))
quiet, why, pause = judge([], [sched("ice_pipeline_schedule", 1), sched("nymex_pipeline_schedule", 11)])
checks.append(("a run due in one minute: not quiet, and the wait ends after its minute, not before",
               not quiet and "ice_pipeline_schedule" in why and pause == 60 + pq.AFTER_A_TICK, f"{why} | {pause}"))
quiet, why, pause = judge([], [sched("nymex_pipeline_schedule", 11.9)])
checks.append(("a run due inside the minutes needed: not quiet; due just outside them: quiet",
               not quiet and judge([], [sched("nymex_pipeline_schedule", 12.1)])[0], why))
checks.append(("fewer minutes needed, and the same run is no longer in the way", judge([], [sched("nymex_pipeline_schedule", 11)], need=10)[0], ""))
quiet, why, _ = judge([], [sched("eia_api_again_schedule", 2), sched("oecd_cli_pipeline_schedule", 180)])
checks.append(("a schedule on the ignore list is not counted, and the sentence names the next one that is",
               quiet and "oecd_cli_pipeline_schedule" in why and "eia_api_again" not in why, why))
checks.append(("the same schedule is counted when the list does not hold it",
               not judge([], [sched("eia_api_again_schedule", 2)], ignore=())[0], ""))
checks.append(("a run the ignored schedule did launch is a run in progress",
               not judge(["eia_api_pipeline"], [sched("eia_api_again_schedule", 28)])[0], ""))
checks.append(("a stopped schedule and one with no tick to come are not counted",
               judge([], [sched("old_schedule", 1, status="STOPPED"), sched("typed_once", None)])[0], ""))
checks.append(("no schedule at all and nothing running: quiet", judge([], [])[0], ""))

# 2. an answer it cannot read is said to be one, never taken for quiet
for what, bad in (("an error answer", {"errors": [{"message": "boom"}]}),
                  ("runs under another name", {"data": {"runs": [], "repositoriesOrError": {"nodes": []}}}),
                  ("a schedule without its state", {"data": {"runsOrError": {"results": []},
                                                             "repositoriesOrError": {"nodes": [{"schedules": [{"name": "x"}]}]}}})):
    try:
        pq.state(bad)
        got = "read as an answer"
    except ValueError as e:
        got = str(e)
    checks.append((f"{what} is refused as an answer of another form", "another form" in got, got))


def run_main(answer, need="12", wait="0.02", *more) -> tuple[int, str]:
    """main() with Dagster's answer made up: (exit code, what it printed)."""
    import contextlib
    import io
    saved, argv = pq.ask, sys.argv

    def fake(*_a, **_k):
        if isinstance(answer, Exception):
            raise answer
        return answer
    pq.ask, sys.argv = fake, ["pipeline_quiet.py", "--need", need, "--wait", wait, *more]
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = pq.main()
    finally:
        pq.ask, sys.argv = saved, argv
    return code, out.getvalue()


import time  # noqa: E402

live = time.time()
code, said = run_main({"data": {"runsOrError": {"results": []}, "repositoriesOrError": {"nodes": [{"schedules": [
    {"name": "far_schedule", "scheduleState": {"status": "RUNNING"}, "futureTicks": {"results": [{"timestamp": live + 3600}]}}]}]}}})
checks.append(("main: quiet ends 0 and says so", code == 0 and said.startswith("pipeline quiet:"), said))
code, said = run_main(OSError("connection refused"))
checks.append(("main: a pipeline that cannot be asked ends 0 and SAYS the check was not made",
               code == 0 and "pipeline not asked" in said and "going on without the check" in said, said))
code, said = run_main({"errors": [{"message": "boom"}]})
checks.append(("main: an answer of another form ends 0 and says the check was not made", code == 0 and "pipeline not asked" in said, said))
code, said = run_main({"data": {"runsOrError": {"results": [{"jobName": "ice_pipeline", "status": "STARTED"}]},
                                "repositoriesOrError": {"nodes": []}}})
checks.append(("main: a run that does not end within the wait ends 1 and names it", code == 1 and "ice_pipeline" in said and "not quiet" in said, said))

code, said = run_main(OSError("connection refused"), "12", "0.02", "--strict")
checks.append(("main --strict: a pipeline that cannot be asked ends 2, for a check of this check", code == 2 and "pipeline not asked" in said, said))
code, said = run_main({"data": {"runsOrError": {"results": []}, "repositoriesOrError": {"nodes": []}}}, "12", "0.02", "--strict")
checks.append(("main --strict: a pipeline that answers is judged as without it", code == 0 and said.startswith("pipeline quiet:"), said))
# the words of the question itself: only the real Dagster can answer them, so a status left out would go unseen
checks.append(("the question asks for runs started, starting and queued, and for each schedule's state and next tick",
               all(w in pq.QUERY for w in ("statuses: [STARTED, STARTING, QUEUED]", "jobName", "scheduleState { status }", "futureTicks(limit: 1)", "timestamp")),
               pq.QUERY))
checks.append(("the one schedule left out by default is the retry of a failed EIA pull", pq.IGNORE.split() == ["eia_api_again_schedule"]
               or "GATE_IGNORE_SCHEDULES" in os.environ, pq.IGNORE))

# 3. the gate's report keeps every refused draft
here = os.path.dirname(os.path.abspath(__file__))
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "report.json")
    run = subprocess.run([sys.executable, "run_evals.py", "--source", "fixture", "--only", "wti_30d,brent_curve,brent_vs_wti", "--report", path],
                         cwd=here, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    try:
        cases = json.load(open(path, encoding="utf-8"))["cases"]
    except Exception as e:
        cases = {}
        checks.append(("the suite wrote a report", False, f"{type(e).__name__}: {e} | {run.stdout[-300:]} {run.stderr[-300:]}"))
    # a case that runs out of send-backs: the one whose drafts matter most (the tester's L1, 30 Dec 2026). With no
    # send-back allowed the scripted model's sloppy first answer is its last.
    out_path = os.path.join(tmp, "ran_out.json")
    subprocess.run([sys.executable, "run_evals.py", "--source", "fixture", "--only", "wti_30d", "--retries", "0", "--report", out_path],
                   cwd=here, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    try:
        ran_out = json.load(open(out_path, encoding="utf-8"))["cases"].get("wti_30d", {})
    except Exception as e:
        ran_out = {"error": f"{type(e).__name__}: {e}"}
checks.append(("a case that runs out of send-backs keeps its refused draft too, with the problems and the summary",
               bool(ran_out.get("ran_out")) and len(ran_out.get("drafts") or []) == 1
               and bool(ran_out["drafts"][0].get("problems")) and bool(ran_out["drafts"][0].get("summary")), str(ran_out)[:300]))
sent = {k: c for k, c in cases.items() if c.get("retries")}
checks.append(("the scripted model's two sloppy first answers are sent back, and the plain case is not",
               set(sent) == {"wti_30d", "brent_curve"} and cases.get("brent_vs_wti", {}).get("retries") == 0, str({k: c.get("retries") for k, c in cases.items()})))
checks.append(("each sent-back case has one draft per send-back, with the problems named and the summary that was refused",
               bool(sent) and all(len(c.get("drafts") or []) == c["retries"] and all(d.get("problems") and d.get("summary") for d in c["drafts"])
                                  for c in sent.values()), str({k: c.get("drafts") for k, c in sent.items()})[:300]))
checks.append(("a draft's problems are the validator's own message for that send-back",
               bool(sent) and all(d["problems"][0][:60] in c["validator"][i] for c in sent.values() for i, d in enumerate(c["drafts"])), ""))
checks.append(("a case that was never sent back has an empty list, not a missing one", cases.get("brent_vs_wti", {}).get("drafts") == [], str(cases.get("brent_vs_wti", {}).get("drafts"))))

# 4. the gate asks before each of its two reads of today's lake, with the running checkout's copy of the check
sh = open(os.path.join(here, "deploy.sh"), encoding="utf-8").read()
at = {k: sh.find(v) for k, v in {"here": "\nHERE=$PWD\n", "cand": "\ncd \"$CAND\"\n", "q12": "quiet 12; else quiet 3; fi",
                                 "step3": 'echo "3/4 today\'s lake', "q10": "\n  quiet 10\n", "key": "export ANTHROPIC_API_KEY=",
                                 "step4": 'echo "4/4 today\'s lake'}.items()}
checks.append(("deploy.sh: the pipeline is asked before the scripted read of the lake and again before the live one, before the key is read",
               0 < at["q12"] < at["step3"] < at["q10"] < at["key"] < at["step4"], str(at)))
checks.append(("deploy.sh: the check it runs is the running checkout's (its place is kept before the candidate is entered), and a checkout without it goes on",
               0 < at["here"] < at["cand"] and 'if [ -f "$HERE/ops/pipeline_quiet.py" ]; then $PY "$HERE/ops/pipeline_quiet.py" --need "$1"; fi' in sh, str(at)))

# 5. facts repeated from readings: each is counted once a question, and the gate's line is drawn on that count
import run_evals as ev  # noqa: E402

note = "{} (lookback {}): {}".format
drafts = [note("A.W", None, "read from the data"), note("B.W", 28, "dropped"),
          note("A.W", None, "read from the data"), note("B.W", 28, "read from the data")]
checks.append(("a fact noted in two drafts counts once, whatever was done with it the second time, and the first note is the one kept",
               ev.repeats_once(drafts) == drafts[:2], str(ev.repeats_once(drafts))))
checks.append(("the same series at another lookback is another fact, and so is another series at the same lookback",
               len(ev.repeats_once([note("A.W", None, "x"), note("A.W", 28, "x"), note("B.W", 28, "x")])) == 3, ""))
checks.append(("a question with no repeated fact has none", ev.repeats_once([]) == [], ""))


def case(n: int, times: int = 1, name: str = "S") -> dict:
    return {"repeats": [note(f"{name}{i}.W", None, "read from the data") for i in range(n)] * times}


most, room, seen = ev.REPEATS_MOST, ev.REPEATS_ROOM, ev.REPEATS_SEEN


def spread(total: int, skip: tuple = ()) -> dict:
    """A run of `total` repeated facts with every question inside its own line: the questions of the table get
    facts up to their row and the room, in the table's order, until the total is reached."""
    run, left = {}, total
    for n in seen:
        if n not in skip and left:
            run[n] = case(min(left, seen[n] + room), name=n)
            left -= len(run[n]["repeats"])
    assert not left, f"the table has no room for {total}"
    return run


run = {**spread(most - 3, skip=("week_surprises",)), "week_surprises": case(3, times=3, name="T"), "none": {"repeats": []}, "old_report": {}}
once, every, named = ev.repeats_counted(run)
checks.append(("a run's count is each fact once a question; the count with every draft is kept beside it; a case with none is not named",
               (once, every) == (most, most - 3 + 9) and "week_surprises" in named and not {"none", "old_report"} & set(named),
               str((once, every, sorted(named)))))
checks.append(("the same fact in two questions counts in each", ev.repeats_counted({"a": case(2), "b": case(2)})[0] == 4, ""))
checks.append(("a run at the total's limit passes, although its drafts' count is over it",
               every > most and not ev.repeats_over(run) and not ev.repeats_over_own(run), str((once, every, most, ev.repeats_over_own(run)))))
more = spread(most + 1)
checks.append(("one fact more in the total is blocked, with every question inside its own line",
               ev.repeats_counted(more)[0] == most + 1 and ev.repeats_over(more) and not ev.repeats_over_own(more),
               str((ev.repeats_counted(more)[0], ev.repeats_over_own(more)))))

# a question against its own line: named above its most seen, blocked above that and the room besides
q = "eia_weekly_brief"
row = seen[q]
checks.append(("a question with as many as its most seen is not named", ev.repeats_above_seen({q: case(row)}) == {}, str(ev.repeats_above_seen({q: case(row)}))))
for extra in range(1, room + 1):
    one = {q: case(row + extra), "none": {"repeats": []}}
    checks.append((f"a question {extra} above its most seen is named with both figures, and the run is not blocked",
                   ev.repeats_above_seen(one) == {q: (row + extra, row)} and ev.repeats_over_own(one) == {} and not ev.repeats_over(one),
                   str((ev.repeats_above_seen(one), ev.repeats_over_own(one)))))
one = {q: case(row + room + 1), "none": {"repeats": []}}
checks.append(("one more than the room blocks the run on that question alone, far under the total's limit, and says what was allowed",
               ev.repeats_over_own(one) == {q: (row + room + 1, row + room)} and ev.repeats_over(one) and ev.repeats_counted(one)[0] < most,
               str(ev.repeats_over_own(one))))
back = {q: case(row + room, times=3)}
checks.append(("a question sent back twice is judged by each fact once, not by its drafts' notes",
               ev.repeats_counted(back)[1] == 3 * (row + room) and not ev.repeats_over(back), str(ev.repeats_counted(back)[:2])))
checks.append(("a question without a row has none seen: it is named with its first repeated fact, may have as many as the room, and blocks with one more",
               "brand_new" not in seen and ev.repeats_above_seen({"brand_new": case(1)}) == {"brand_new": (1, 0)}
               and not ev.repeats_over({"brand_new": case(room)}) and ev.repeats_above_seen({"brand_new": case(room)}) == {"brand_new": (room, 0)}
               and ev.repeats_over_own({"brand_new": case(room + 1)}) == {"brand_new": (room + 1, room)},
               str(ev.repeats_over_own({"brand_new": case(room + 1)}))))
checks.append(("two questions over their lines are both named, in the order of their names",
               list(ev.repeats_over_own({"zz_new": case(room + 1), q: case(row + room + 2), "brand_new": case(room)})) == [q, "zz_new"],
               str(ev.repeats_over_own({"zz_new": case(room + 1), q: case(row + room + 2), "brand_new": case(room)}))))
both = {**spread(ev.REPEATS_MOST), q: case(row + room + 1)}
checks.append(("what the gate says: nothing for a run inside both lines; the total when the total is over, also with a question over its own; the questions when only they are",
               ev.repeats_why(run) == "" and ev.repeats_why(more) == f"{most + 1} facts repeated from readings, most allowed {most}"
               and ev.repeats_over_own(both) != {} and ev.repeats_why(both) == f"{most + 1} facts repeated from readings, most allowed {most}"
               and ev.repeats_why(one) == f"more facts repeated from readings than the case's own line allows: {q} {row + room + 1} (most allowed {row + room})",
               str((ev.repeats_why(run), ev.repeats_why(more), ev.repeats_why(both), ev.repeats_why(one)))))
suite = {n for n, *_ in ev.SUITE}
checks.append(("every row of the table names a question of the suite and holds a whole number of one or more",
               set(seen) <= suite and all(type(v) is int and v >= 1 for v in seen.values()), str(sorted(set(seen) - suite))))
checks.append(("the total's limit can be reached with every question inside its own line (or it would never be the line that blocks)",
               sum(v + room for v in seen.values()) > most, str((room, most, sum(seen.values())))))
# The three figures the owner chose on 2 Jan 2027, and the table they stand on. A row is raised on purpose, with the
# run that showed it: then this line is changed with it, so that a row cannot move by itself.
checks.append(("the lines as the owner set them: room of 2, 105 on the total, and a table of 40 rows that sum to 112 (week_watch 2, eia_weekly_brief and gas_storage_rank 9)",
               (room, most, len(seen), sum(seen.values())) == (2, 105, 40, 112)
               and (seen["week_watch"], seen["eia_weekly_brief"], seen["gas_storage_rank"]) == (2, 9, 9),
               str((room, most, len(seen), sum(seen.values())))))
src = open(os.path.join(here, "run_evals.py"), encoding="utf-8").read()
checks.append(("run_evals.py: the gate's line on repeats is `repeats_over`, the count it prints and reports is the once-a-question one, and the report carries the room and both lists",
               src.count("elif repeats_over(by_case):") == 1 and "repeated > REPEATS_MOST" not in src
               and src.count('print(f"gate: blocked ({repeats_why(by_case)})")') == 1
               and src.count("repeated, with_drafts, repeats = repeats_counted(by_case)") == 1
               and '"repeats": repeated, "repeats_with_every_draft": with_drafts' in src
               and '"repeats_room": REPEATS_ROOM, "repeats_above_seen": {n: list(v) for n, v in above.items()}' in src
               and '"repeats_over_own": {n: list(v) for n, v in over_own.items()}' in src, ""))


# 6. a blocked gate EXITS 1: deploy.sh goes by the exit status, not by the line "gate: blocked". No control held
# this before 1 Jan 2027: with "code = 1" turned to "code = 0" in a blocked branch the run printed "gate: blocked"
# and every control stayed green (an independent tester's planted mistake). One run of the frozen suite for each of
# the gate's blocked branches; the scripted model's two sloppy first answers give the run two retries. The frozen run
# repeats nothing, so the two lines on repeats are drawn under nought here: the total's at -1, and each question's
# own with a row of -3 (nought is then above its most seen, and above that and the room besides).
ROWS_UNDER = "run_evals.REPEATS_SEEN = dict.fromkeys([n for n, *_ in run_evals.SUITE], -3)\n"
OUT: dict = {}


def gate_run(*flags: str, most: int | None = None, patch: str = "") -> tuple[int, str]:
    code = ("import sys, run_evals\n" + (f"run_evals.REPEATS_MOST = {most}\n" if most is not None else "") + patch
            + "sys.argv = ['run_evals.py', '--source', 'fixture', '--gate', *sys.argv[1:]]\nsys.exit(run_evals.main())\n")
    r = subprocess.run([sys.executable, "-c", code, *flags], cwd=here, capture_output=True, text=True,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    OUT["last"] = r.stdout
    return r.returncode, next((line for line in r.stdout.splitlines() if line.startswith("gate:")), r.stderr[-300:])


for what, flags, most, said in [
        ("more repeated facts than allowed (the limit set under the run's count of nought)", (), -1, "facts repeated from readings"),
        ("more retries than the budget (the frozen run has two, the budget here is one)", ("--max-retries", "1"), None, "retries, budget 1"),
        ("number failures (the validator off, so the planted errors reach the evaluators)", ("--no-guard",), None, "number failures")]:
    rc, line = gate_run(*flags, most=most)
    checks.append((f"the gate exits 1 and says why: {what}", rc == 1 and line.startswith("gate: blocked") and said in line, f"exit {rc}: {line}"))
rc, line = gate_run("--max-retries", "2")
checks.append(("and the same run inside its budget exits 0 and says passed", rc == 0 and line.startswith("gate: passed"), f"exit {rc}: {line}"))
checks.append(("that run, which repeats nothing, prints no line of questions above their most seen or over their own line",
               "repeats: 0 fact(s)" in OUT["last"] and "repeats above" not in OUT["last"] and "repeats over" not in OUT["last"],
               [x for x in OUT["last"].splitlines() if x.startswith("repeats")][:3].__str__()))
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "own.json")
    rc, line = gate_run("--max-retries", "2", "--only", "wti_30d,brent_curve", "--report", path, patch=ROWS_UNDER)
    try:
        own = json.load(open(path, encoding="utf-8"))
    except Exception as e:
        own = {"error": f"{type(e).__name__}: {e}"}
checks.append(("the gate exits 1 on a question's own line alone, with the total far inside its limit, and names each question with its count and what was allowed",
               rc == 1 and line == "gate: blocked (more facts repeated from readings than the case's own line allows: "
               "brent_curve 0 (most allowed -1), wti_30d 0 (most allowed -1))", f"exit {rc}: {line}"))
lines = [x for x in OUT["last"].splitlines() if x.startswith("repeats a") or x.startswith("repeats o")]
checks.append(("and it prints both lines where deploy.sh reads them: the questions above their most seen, and those over their own line",
               lines == ["repeats above a case's most seen: brent_curve 0 (most seen -3), wti_30d 0 (most seen -3)",
                         "repeats over a case's own line: brent_curve 0 (most allowed -1), wti_30d 0 (most allowed -1)"]
               and "^repeats" in sh and "^gate" in sh, str(lines)))
checks.append(("and its report carries the room, the questions above their most seen and the questions over their line",
               own.get("repeats_room") == room and own.get("repeats_most") == ev.REPEATS_MOST
               and own.get("repeats_above_seen") == {"brent_curve": [0, -3], "wti_30d": [0, -3]}
               and own.get("repeats_over_own") == {"brent_curve": [0, -1], "wti_30d": [0, -1]},
               str({k: own.get(k) for k in ("repeats_room", "repeats_most", "repeats_above_seen", "repeats_over_own", "error")})))

wrong = 0
for what, ok, detail in checks:
    wrong += not ok
    print(("ok    " if ok else "WRONG ") + what + ("" if ok else f": {detail}"))
print(f"{len(checks) - wrong} of {len(checks)} as expected")
sys.exit(1 if wrong else 0)
