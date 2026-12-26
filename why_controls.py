"""Control for why.py, the reader of the question log and the traces: made-up records with one of each kind of
question and of each kind of step, and what the reader must say of each, written out here by hand.

    python why_controls.py

The reader must also change nothing: the two records have the same bytes after it as before."""
import ast
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile

import why

FAILS: list[str] = []
HERE = os.path.dirname(os.path.abspath(__file__))


def check(ok: bool, what: str, detail: str = "") -> None:
    print(("ok    " if ok else "FAIL  ") + what + ("" if ok or not detail else f": {str(detail)[:300]}"))
    if not ok:
        FAILS.append(what)


def answer(ident, facts=1, **more):
    return {"id": ident, "facts": [{"series_id": "PET.RWTC.D"}] * facts, "spreads": [], "readings": [], "cites": [], "summary": f"the answer {ident}",
            "caveats": [], "trail": [{"tool": "search_series", "args": {}}], "checked": True, "retries": 0, "degraded": False,
            "check_problems": [], "excel": [], "seconds": 3.5, "usd": 0.002, **more}


NUMBERS = ("Summary numbers ['12', '1994', 'May 2', '2.49', '2026-11-11', '1,250', '2026-11'] match no value in facts, spreads or cited "
           "readings. Quote those values, no conversions, and cite every reading you quote.")
UNCITED = "Summary numbers ['86.64'] are in readings this run returned that the answer does not cite: add 'curve:brent' to cites."
LOG = [
    {"at": "2026-12-20T10:00:00+00:00", "status": 200, "question": "an old question, answered", "detail": None, "answer": answer("old1")},
    {"at": "2026-12-20T10:01:00+00:00", "status": 200, "question": "an old question, sent back twice", "detail": None, "answer": answer("old2", retries=2)},
    {"at": "2026-12-26T09:00:00+00:00", "status": 200, "question": "What is the WTI price?", "detail": None, "answer": answer("a1")},
    {"at": "2026-12-26T09:01:00+00:00", "status": 200, "question": "Did WTI rise?", "detail": None, "answer": answer("a2", retries=2),
     "sent_back": [{"problems": [NUMBERS, UNCITED], "summary": "draft one"}, {"problems": ["'14.24' is a change and the sentence does not say which way."], "summary": "draft two"}]},
    {"at": "2026-12-26T09:02:00+00:00", "status": 200, "question": "Are Saudi Arabia's crude exports rising?", "detail": None, "answer": answer("n1", facts=0)},
    {"at": "2026-12-26T09:03:00+00:00", "status": 200, "question": "numbers only", "detail": None,
     "answer": answer("d1", degraded=True, degraded_reason="The model's summary did not pass the checks.")},
    {"at": "2026-12-26T09:04:00+00:00", "status": 200, "question": "not checked", "detail": None,
     "answer": answer("c1", checked=False, check_problems=["PET.RWTC.D: the answer says 89.53, the data 86.64"])},
    {"at": "2026-12-26T09:05:00+00:00", "status": 429, "question": "too many", "detail": "busy", "answer": "The Librarian is busy."},
    {"at": "2026-12-26T09:06:00+00:00", "status": 400, "question": "", "detail": "empty question", "answer": "Ask a question."},
    {"at": "2026-12-26T09:07:00+00:00", "status": 499, "question": "left", "detail": "the visitor left", "answer": None},
    {"at": "2026-12-26T09:08:00+00:00", "status": 502, "question": "broke", "detail": "UnexpectedModelBehavior: x", "answer": "could not answer"},
    {"at": "2026-12-26T09:09:00+00:00", "status": 200, "question": "no figures and no trace", "detail": None, "answer": answer("n2", facts=0)},
    {"at": "2026-12-26T09:10:00+00:00", "status": 200, "question": "no tool at all", "detail": None, "answer": answer("n3", facts=0)},
]


def span(trace, name, start, **attributes):
    events = attributes.pop("events", [])
    return {"traceId": trace, "spanId": f"{start:016x}", "name": name, "startTimeUnixNano": str(start),
            "attributes": [{"key": k, "value": {"stringValue": v if isinstance(v, str) else json.dumps(v)}} for k, v in attributes.items()],
            "events": events}


def tool(trace, start, name, arguments, result=None, **more):
    extra = {"gen_ai.tool.call.result": result} if result is not None else {}
    return span(trace, f"execute_tool {name}", start, **{"gen_ai.tool.name": name, "gen_ai.tool.call.arguments": json.dumps(arguments)}, **extra, **more)


BUDGET = "Search budget of 4 used; this search was not run. Answer from what you have, or return no facts and say in caveats that the data does not hold it."


def said_past_the_budget() -> list[str]:
    """What `search_series` answers once its budget is used, read out of es_agent/agent.py as it is written there (the
    file is parsed, not imported: this control needs nothing but the standard library). One sentence is expected."""
    tree = ast.parse(open(os.path.join(HERE, "es_agent", "agent.py"), encoding="utf-8").read())
    budget = [n.value.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
              and any(isinstance(t, ast.Name) and t.id == "SEARCH_BUDGET" for t in n.targets)]
    said = []
    for n in ast.walk(tree):
        if not (isinstance(n, ast.If) and any(isinstance(x, ast.Name) and x.id == "SEARCH_BUDGET" for x in ast.walk(n.test))):
            continue
        for r in (x for part in n.body for x in ast.walk(part)):
            if isinstance(r, ast.Return) and isinstance(r.value, ast.JoinedStr):
                parts = []
                for v in r.value.values:
                    if isinstance(v, ast.Constant):
                        parts.append(str(v.value))
                    elif isinstance(v.value, ast.Name) and v.value.id == "SEARCH_BUDGET" and len(budget) == 1:
                        parts.append(str(budget[0]))
                    else:
                        parts.append("{?}")
                said.append("".join(parts))
            elif isinstance(r, ast.Return) and isinstance(r.value, ast.Constant):
                said.append(str(r.value.value))
    return said
SPANS = [
    # the question without figures: in the order they began, though written here out of order
    tool("t1", 30, "search_series", {"query": "Saudi crude oil exports", "dataset": "JODI", "limit": 10}, "[]"),
    span("t1", "librarian.question", 10, **{"librarian.id": "n1", "librarian.question": "Are Saudi Arabia's crude exports rising?"}),
    tool("t1", 20, "search_series", {"query": "Saudi Arabia crude exports", "limit": 10},
         json.dumps([{"series_id": "PET.MCREX_NUS-NSA_2.A", "name": "U.S. Exports to Saudi Arabia of Crude Oil, Annual"}, {"series_id": "X.Y", "name": "another"}])),
    tool("t1", 40, "search_series", {"query": "Saudi exports", "limit": 10}, BUDGET),
    tool("t1", 50, "get_latest", {"series_ids": ["NO.SUCH.D"]}, "Unknown series_id 'NO.SUCH.D'. Use search_series to find a valid ID.",
         **{"pydantic_ai.tool.retry.cause": "model_retry"}),
    tool("t1", 60, "get_seasonal", {"series_id": "PET.WCESTUS1.W", "years": 5}, json.dumps({"key": "seasonal:PET.WCESTUS1.W:5", "context": "x"})),
    tool("t1", 70, "get_latest", {"series_ids": ["PET.RWTC.D"]}, json.dumps([{"series_id": "PET.RWTC.D", "value": 86.64}])),
    tool("t1", 80, "get_change", {"series_id": "PET.RWTC.D", "lookback_days": 30}, json.dumps({"change_abs": -0.95, "base_period": "2026-11-20"})),
    tool("t1", 90, "get_curve", {"market": "brent"}, None,
         events=[{"name": "exception", "attributes": [{"key": "exception.message", "value": {"stringValue": "the server did not answer"}}]}]),
    span("t1", "data.search", 25, **{"data.rows": "10"}),
    # an answered question with a trace of one step
    span("t2", "librarian.question", 100, **{"librarian.id": "a1"}),
    tool("t2", 110, "get_latest", {"series_ids": ["PET.RWTC.D"]}, json.dumps([{"series_id": "PET.RWTC.D", "value": 86.64}])),
    # a question whose model called no tool
    span("t3", "librarian.question", 200, **{"librarian.id": "n3"}),
]

with tempfile.TemporaryDirectory() as folder:
    log = os.path.join(folder, "questions.jsonl")
    traces = os.path.join(folder, "out")
    os.mkdir(traces)
    with open(log, "w", encoding="utf-8") as f:
        f.write("\n".join(json.dumps(x) for x in LOG[:5]) + "\nthis line is not JSON\n" + "\n".join(json.dumps(x) for x in LOG[5:]) + "\n")
    # the spans in two files, as the collector rolls them, with a broken line between
    for name, part in (("traces-2026-12-26T09-00-00.000-size.jsonl", SPANS[:6]), ("traces.jsonl", SPANS[6:])):
        with open(os.path.join(traces, name), "w", encoding="utf-8") as f:
            f.write(json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": part}]}]}) + "\n{broken\n")
    with open(os.path.join(traces, "trial-1.jsonl"), "w", encoding="utf-8") as f:      # not a traces file: never read
        f.write(json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": [span("tx", "librarian.question", 1, **{"librarian.id": "a2"})]}]}]}) + "\n")
    before = {p: hashlib.sha256(open(p, "rb").read()).hexdigest() for p in [log] + [os.path.join(traces, n) for n in os.listdir(traces)]}

    lines = why.read_log(log)
    by_id = why.read_traces(traces)
    check(len(lines) == len(LOG), "the log is read line by line, a line that is not JSON passed over", len(lines))
    check(sorted(by_id) == ["a1", "n1", "n3"], "a trace is found by the answer's id, from every traces*.jsonl and no other file", sorted(by_id))

    # 1. what happened to each question, in fixed words
    want = ["ANSWERED", "ANSWERED AFTER 2 SENT BACK", "ANSWERED", "ANSWERED AFTER 2 SENT BACK", "NO FIGURES", "NUMBERS ONLY", "NOT CHECKED",
            "TURNED AWAY (429)", "REFUSED (400)", "LEFT (499)", "ERROR (502)", "NO FIGURES", "NO FIGURES"]
    got = [why.outcome(x) for x in lines]
    check(got == want, "1 each question's outcome", [(g, w) for g, w in zip(got, want) if g != w])

    # 2. each step of the traced question, in the order the calls began
    made = why.steps(by_id["n1"])
    kinds = [(s["tool"], s["kind"]) for s in made]
    check(kinds == [("search_series", "found"), ("search_series", "nothing"), ("search_series", "not run"), ("get_latest", "said"),
                    ("get_seasonal", "reading"), ("get_latest", "values"), ("get_change", "values"), ("get_curve", "failed")],
          "2 the steps in the order they began, each of its kind", kinds)
    words = [s["words"] for s in made]
    check(words[0] == "2 series (first: PET.MCREX_NUS-NSA_2.A, U.S. Exports to Saudi Arabia of Crude Oil, Annual)" and words[1] == "nothing found"
          and words[2] == "NOT RUN: " + BUDGET and len(BUDGET) <= 150 and words[3].startswith("SAID: Unknown series_id 'NO.SUCH.D'.")
          and words[3].endswith("[the model was told to try again]") and words[4] == "a reading (seasonal:PET.WCESTUS1.W:5)"
          and words[5] == "1 value" and words[6] == "figures (base_period, change_abs, ...)"
          and words[7] == "FAILED: the server did not answer [the model was told to try again]", "2 what each step says", words)
    check([s["asked"] for s in made][:3] == ['"Saudi Arabia crude exports"', '"Saudi crude oil exports" in JODI', '"Saudi exports"']
          and made[3]["asked"] == 'series_ids=["NO.SUCH.D"]' and made[4]["asked"] == "series_id=PET.WCESTUS1.W, years=5",
          "2 what the model asked, as it wrote it (the limit left out)", [s["asked"] for s in made])
    check(why.why(lines[4], made, True) == "1 of the 2 searches that ran found nothing; 1 call not run (the budget was used); "
          "1 call answered in words, not figures; 1 call failed", "2 the reason a question got no figures, counted from its steps", why.why(lines[4], made, True))
    check(why.why(lines[11], [], False).startswith("no trace is kept") and why.why(lines[12], why.steps(by_id["n3"]), True) == "the model called no tool",
          "2 a question without a trace, and one whose model called no tool, say so")
    only_found = why.steps([SPANS[2] | {"name": "execute_tool search_series", "start": 1, "attributes": {"gen_ai.tool.name": "search_series",
                            "gen_ai.tool.call.arguments": "{}", "gen_ai.tool.call.result": '[{"series_id": "A.B"}]'}, "events": [], "status": {}}])
    check(why.why(lines[4], only_found, True) == "1 search found series and the model read none of them", "2 series found and none read", why.why(lines[4], only_found, True))
    # "not run" is known by how the tool's own sentence begins: the sentence is taken from agent.py, not from this file
    theirs = said_past_the_budget()
    check(theirs == [BUDGET], "2 the sentence of a search past its budget is here as es_agent/agent.py writes it", theirs)
    as_traced = [why.step({"name": "execute_tool search_series", "start": 1, "events": [], "status": {}, "attributes": {
        "gen_ai.tool.name": "search_series", "gen_ai.tool.call.arguments": '{"query": "x"}', "gen_ai.tool.call.result": t}}) for t in theirs]
    check(bool(as_traced) and all(s["kind"] == "not run" and s["words"].startswith("NOT RUN: " + why.NOT_RUN) for s in as_traced),
          "2 agent.py's own sentence is read as a search that was not run", [(s["kind"], s["words"][:60]) for s in as_traced])
    check(why.step({"name": "execute_tool search_series", "start": 1, "events": [], "status": {}, "attributes": {
        "gen_ai.tool.name": "search_series", "gen_ai.tool.call.arguments": '{"query": "x", "dataset": "NOPE"}',
        "gen_ai.tool.call.result": "Unknown dataset 'NOPE'. Choose from: PET, NG."}})["kind"] == "said",
          "2 another sentence of the same tool is a tool that answered in words, not a search that was not run")

    # 3. the report: a question that was simply answered is left out unless asked for, and the summary counts
    def run(*argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            why.main(["--log", log, "--traces", traces, *argv])
        return out.getvalue()

    day = run("--since", "2026-12-26")
    check("What is the WTI price?" not in day and "Did WTI rise?" in day and "Are Saudi Arabia's crude exports rising?" in day,
          "3 the day's report leaves out what was simply answered")
    check("What is the WTI price?" in run("--since", "2026-12-26", "--all"), "3 --all shows every question")
    check("  draft 1 sent back: Summary numbers ['12', '1994'" in day and "  draft 2 sent back: '14.24' is a change" in day,
          "3 each draft that was sent back, with its problems")
    check('   2. search_series          "Saudi crude oil exports" in JODI' in day and "-> nothing found" in day, "3 a step's line")
    check("(no trace; the answer's own trail" in day, "3 without a trace the answer's own trail is shown, and said to be that")
    check("  why: The model's summary did not pass the checks." in day and "  check: PET.RWTC.D: the answer says 89.53" in day
          and "  why: busy" in day, "3 the reason kept for a degraded answer, a failed check and a question turned away")
    for line in ("SUMMARY of 11 questions, 2026-12-26 to 2026-12-26", "     3  NO FIGURES", "     1  ANSWERED AFTER SOME SENT BACK", "     1  TURNED AWAY (429)",
                 "  a trace is kept for 3 of the 7 that were answered",
                 '     1  in   1 question   "saudi crude oil exports" in JODI',
                 "     1  in   1 question   search_series: Search budget of N used; this search was not run.",
                 "     1  in   1 question   get_latest: Unknown series_id .... Use search_series to find a valid ID.",
                 "     1  in   1 question   get_curve: the server did not answer",
                 "     1  in   1 question   Summary numbers ... match no value in facts, spreads or cited readings.",
                 "     2  in   1 question   a year or a month (1994, 2026-11)", "     1  in   1 question   a small whole number (12)",
                 "     1  in   1 question   a date or a number written in words (May 2)", "     1  in   1 question   a number with decimals (2.49)",
                 "     1  in   1 question   a date (2026-11-11)", "     1  in   1 question   a whole number (1,250)"):
        check(line in day, f"3 the summary says: {line.strip()[:70]}", [x for x in day.splitlines() if line.split("  ")[-1][:20] in x][:2])
    check("86.64" not in "".join(x for x in day.splitlines() if "by its kind" in x or "a number with decimals" in x) and day.count("a number with decimals") == 1,
          "3 a number a draft quoted from a reading it did not cite is not counted as a number no tool returned")
    check(run("--id", "n1").count("  Q: ") == 1 and "SUMMARY of 1 questions" in run("--id", "n1"), "3 --id picks one answer")
    check("SUMMARY of 1 questions" in run("--since", "2026-12-01", "--grep", "SAUDI"), "3 --grep picks by the question's words, in any case")
    check("SUMMARY of 13 questions" in run("--since", "2026-12-01") and "SUMMARY of 2 questions" in run("--since", "2026-12-01", "--until", "2026-12-26"),
          "3 --since and --until pick by time")
    check("SUMMARY of 13 questions" in run("--since", "2026-12-01", "--until", "2026-12-27")
          and "SUMMARY of 2 questions" in run("--since", "2026-12-20", "--until", "2026-12-21")
          and "SUMMARY of 10 questions" in run("--since", "2026-12-26", "--until", "2026-12-26T09:10"),
          "3 --until names the first day or time that is NOT read: the day before it is whole, the minute itself left out")
    helped = io.StringIO()
    with contextlib.redirect_stdout(helped):
        try:
            why.main(["--help"])
        except SystemExit:
            pass
    check("before this day or time" in " ".join(helped.getvalue().split()), "3 the help says that --until is the first day not read")
    only = run("--since", "2026-12-26", "--summary")
    check("  Q: " not in only and only.strip().startswith("=" * 20), "3 --summary gives the summary alone")
    old = run("--since", "2026-12-20", "--until", "2026-12-21", "--all")
    check("ANSWERED AFTER 2 SENT BACK" in old and "(no trace; the answer's own trail" in old, "3 an old line: its own count of drafts sent back, and its trail")
    file = os.path.join(folder, "report.txt")
    said = run("--since", "2026-12-26", "--out", file)
    check(open(file, encoding="utf-8").read() == day and "lines written to" in said and "  Q: " not in said, "3 --out writes the report to a file and prints only where")
    os.remove(file)

    # 3b. a line with status 200 whose answer is no answer (a text, or nothing): never seen in the log, and the reader
    # must say ERROR of it and still give its summary, with the cost counted from the real answers alone
    odd = os.path.join(folder, "odd.jsonl")
    with open(odd, "w", encoding="utf-8") as f:
        f.write("\n".join(json.dumps(x) for x in (
            {"at": "2026-12-26T10:00:00+00:00", "status": 200, "question": "a text where the answer should be", "detail": None, "answer": "a text"},
            {"at": "2026-12-26T10:01:00+00:00", "status": 200, "question": "nothing where the answer should be", "detail": None, "answer": None},
            {"at": "2026-12-26T10:02:00+00:00", "status": 200, "question": "a real one", "detail": None, "answer": answer("r1")})) + "\n")
    out, crashed = io.StringIO(), ""
    with contextlib.redirect_stdout(out):
        try:
            why.main(["--log", odd, "--traces", traces, "--since", "2026-12-26"])
        except Exception as e:      # the fault this control is for was an AttributeError in the summary
            crashed = f"{type(e).__name__}: {e}"
    odd_said = out.getvalue()
    check(not crashed and "SUMMARY of 3 questions" in odd_said and "     2  ERROR (200)" in odd_said and "     1  ANSWERED" in odd_said
          and "  a trace is kept for 0 of the 1 that were answered" in odd_said and "  cost $0.0020 in all, $0.0020 a question" in odd_said,
          "3 a status 200 whose answer is no answer is an ERROR, and the summary is still given", crashed or odd_said[-600:])
    os.remove(odd)

    # 4. like reasons count together, particulars taken out
    check(why.mask("Not enough history in PET.RWTC.D for a 30-day change.") == why.mask("Not enough history in NG.RNGWHHD.D for a 7-day change.")
          and why.mask("Spread ICE.BRENT.2027-02.D minus NYMEX.WTI.2027-02.D was not returned") == "Spread SERIES minus SERIES was not returned"
          and why.mask("Not enough history in PET.RWTC.D for a 30-day change.") == "Not enough history in SERIES for a N-day change.",
          "4 a series id and a number do not keep like reasons apart",
          (why.mask("Not enough history in PET.RWTC.D for a 30-day change."), why.mask("Spread ICE.BRENT.2027-02.D minus NYMEX.WTI.2027-02.D was not returned")))
    check([why.number_kind(x) for x in ("12", "1994", "2026-11", "2026-11-11", "May 2 (write dates as YYYY-MM-DD)", "2.49", "1,250", "-0.5", "?")]
          == ["a small whole number (12)", "a year or a month (1994, 2026-11)", "a year or a month (1994, 2026-11)", "a date (2026-11-11)",
              "a date or a number written in words (May 2)", "a number with decimals (2.49)", "a whole number (1,250)", "a number with decimals (2.49)",
              "something else"], "4 the kind of each thing a draft wrote")
    check(why.unmatched(NUMBERS) == ["12", "1994", "May 2", "2.49", "2026-11-11", "1,250", "2026-11"] and why.unmatched(UNCITED) == []
          and why.unmatched("Percentile 12 is called low; it is high.") == [], "4 only a number that matched no value is taken from a problem")

    # 5. the reader changes nothing
    after = {p: hashlib.sha256(open(p, "rb").read()).hexdigest() for p in before}
    check(after == before and sorted(os.listdir(folder)) == ["out", "questions.jsonl"], "5 the two records are as they were, and nothing was written beside them")
    check(run("--since", "2026-12-26", "--traces", os.path.join(folder, "none")).count("(no trace; the answer's own trail") >= 3,
          "5 without the traces' folder the reader still reads the log")

print(f"{'all ok' if not FAILS else str(len(FAILS)) + ' FAIL(s)'}")
sys.exit(1 if FAILS else 0)
