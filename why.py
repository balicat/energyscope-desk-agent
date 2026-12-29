"""Why did a question get the answer it got? A reader of the service's own records. It changes nothing.

    python why.py                                   # today's questions that did not simply get an answer, then a summary
    python why.py --since 2026-12-20 --all          # every question since that day
    python why.py --id 1990793e2bbd                 # one answer, by its id
    python why.py --grep "saudi" --since 2026-12-01
    python why.py --since 2026-12-19 --summary      # the summary alone
    python why.py --since 2026-12-20 --until 2026-12-21     # one day: --until names the first day that is NOT read
    python why.py --since 2026-12-27 --visitors     # without the questions one of us marked as our own check
    python why.py --since 2026-12-27 --summary --page https://thelibrarian.energy/    # the most wanted, by name

The service keeps two records, on the machine it runs on and nowhere else:

  the question log   one line a question: the question, the whole answer, the drafts the output check sent back
                     with the problems it found (questions.jsonl; serve.py `_log`)
  the traces         one trace a question: each request to the model, each tool call WITH THE ARGUMENTS THE MODEL
                     WROTE and what the tool gave back, each read of the data, each check (es_agent/tracing.py)

The answer's own trail shows only what a tool validated, so a search that found nothing and a search that was never
run look the same in it: an empty call. The reason is in the trace. This reader joins the two by the answer's id
and says, in fixed words, what happened to each question and at each step:

  ANSWERED                    figures were given and every check passed at the first draft
  ANSWERED AFTER n SENT BACK  the same, after the output check refused n drafts (their problems are listed)
  NO FIGURES                  the answer holds no fact, spread or reading: it said it could not answer
  NUMBERS ONLY                the model's words were refused to the end and the tables alone were sent (degraded)
  NOT CHECKED                 the live check found a problem in what was sent
  TURNED AWAY, REFUSED, LEFT, ERROR    the question was not answered at all (the HTTP status says which)

and for a step: "7 series", "nothing found", "NOT RUN: ..." or "SAID: ..." with the tool's own words, "a reading".

Since 26 Dec 2026 a line of the log may also say HOW the question came (typed, a button of the page and of which
kind of group, a follow-up) and BY whom of us it was asked, when the caller said so; a question that says neither
is from before that day, or from a program that says nothing. And a third record is read when it is there:

  the votes          one line a click on "I want this" beside a question the page lists as not answerable yet: the
                     time and the row's code (wants.jsonl; serve.py `_want`). The code is the first twelve characters
                     of the SHA-256 of the row's question; --page (the page's file, or its address) names the rows.

What the records do not hold, and this reader therefore cannot say: why a reading has no Excel sheet (the service
writes that to its error output only), and anything about a release gate's live run (it keeps counts).

The report holds visitors' questions. It is for the machine the records are on: do not send it anywhere.
Only the standard library, so it runs with any Python 3.10 or later.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import hashlib
import html
import json
import os
import re
import sys

HOME = os.path.expanduser("~")
LOG = os.environ.get("LIBRARIAN_LOG") or os.path.join(HOME, "librarian", "questions.jsonl")
TRACES = os.environ.get("LIBRARIAN_TRACES") or os.path.join(HOME, "librarian-otel", "out")
NOT_ANSWERED = {429: "TURNED AWAY", 400: "REFUSED", 499: "LEFT", 424: "ERROR", 502: "ERROR"}
# How a search that was never run is told from a tool that answered in words: by how the tool's sentence begins
# (es_agent/agent.py, `search_series`, past its budget). The control reads that sentence out of agent.py itself, so a
# change of its wording there turns the control red and not this reader silently wrong.
NOT_RUN = "Search budget"


# ---- reading the two records

def read_log(path: str) -> list[dict]:
    """The lines of the question log, oldest first. A line that is not JSON is passed over."""
    lines = []
    with open(path, encoding="utf-8") as f:
        for text in f:
            try:
                line = json.loads(text)
            except ValueError:
                continue
            if isinstance(line, dict) and "at" in line:
                lines.append(line)
    return lines


def read_wants(path: str) -> list[dict]:
    """The votes, oldest first: {at, row} and `by` when one of us gave it. No file: no votes."""
    try:
        return [w for w in read_log(path) if isinstance(w.get("row"), str)]
    except OSError:
        return []


def row_code(question: str) -> str:
    """The code a row of the page is voted for by: as the page's own check computes it (check.sh)."""
    return hashlib.sha256(question.strip().encode("utf-8")).hexdigest()[:12]


def rows_of(page: str) -> dict[str, str]:
    """{code: question} for every row of the page that cannot be asked yet. `page` is the page's text."""
    return {row_code(q): q for q in (html.unescape(x) for x in re.findall(r'<span class="lq">([^<]+)</span>', page))}


def read_page(where: str) -> str:
    """The page's text, from a file or from an address (a plain GET, which changes nothing there)."""
    if re.match(r"https?://", where):
        import urllib.request
        with urllib.request.urlopen(urllib.request.Request(where, headers={"User-Agent": "librarian-why/1.0"}), timeout=20) as r:
            return r.read().decode("utf-8", "replace")
    with open(where, encoding="utf-8") as f:
        return f.read()


def _value(v: dict):
    for kind in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if kind in v:
            return v[kind]
    return None


def read_traces(folder: str) -> dict[str, list[dict]]:
    """{answer id: the spans of its trace, in the order they began}. A span here is {name, start, attributes,
    events, status}. Reads every traces*.jsonl of the collector's folder (the file being written and the full ones)."""
    by_trace: dict[str, list[dict]] = collections.defaultdict(list)
    for path in sorted(glob.glob(os.path.join(folder, "traces*.jsonl"))):
        with open(path, encoding="utf-8") as f:
            for text in f:
                try:
                    doc = json.loads(text)
                except ValueError:
                    continue
                for resource in doc.get("resourceSpans", []):
                    for scope in resource.get("scopeSpans", []):
                        for s in scope.get("spans", []):
                            by_trace[s.get("traceId", "")].append({
                                "name": s.get("name", ""), "start": int(s.get("startTimeUnixNano", 0)),
                                "attributes": {a["key"]: _value(a.get("value", {})) for a in s.get("attributes", [])},
                                "events": s.get("events", []), "status": s.get("status") or {}})
    by_id = {}
    for spans in by_trace.values():
        spans.sort(key=lambda s: s["start"])
        for s in spans:
            if s["name"] == "librarian.question" and s["attributes"].get("librarian.id"):
                by_id[str(s["attributes"]["librarian.id"])] = spans
    return by_id


# ---- what happened, in fixed words

def outcome(line: dict) -> str:
    """One of the labels of this file's heading, from the log line alone."""
    status, answer = line.get("status"), line.get("answer")
    if status != 200 or not isinstance(answer, dict):
        return f"{NOT_ANSWERED.get(status, 'ERROR')} ({status})"
    if answer.get("degraded"):
        return "NUMBERS ONLY"
    if answer.get("checked") is False or answer.get("check_problems"):
        return "NOT CHECKED"
    if not (answer.get("facts") or answer.get("spreads") or answer.get("readings")):
        return "NO FIGURES"
    # the drafts themselves are kept since 23 Dec 2026; before that the answer's own count of them is all there is
    back = len(line.get("sent_back") or []) or int(answer.get("retries") or 0)
    return f"ANSWERED AFTER {back} SENT BACK" if back else "ANSWERED"


def _short(text, most: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[:most - 3].rstrip() + "..."


def asked(tool: str, arguments) -> str:
    """A tool call's arguments as the model wrote them, on one line."""
    try:
        args = json.loads(arguments) if isinstance(arguments, str) else dict(arguments or {})
    except (ValueError, TypeError):
        return _short(arguments, 90)
    if not isinstance(args, dict):
        return _short(arguments, 90)
    if tool == "search_series":
        where = f" in {args['dataset']}" if args.get("dataset") else ""
        return f'"{_short(args.get("query", ""), 70)}"{where}'
    return _short(", ".join(f"{k}={json.dumps(v) if not isinstance(v, str) else v}" for k, v in args.items() if k != "limit"), 100)


def step(span: dict) -> dict:
    """One tool call of a trace: {tool, asked, kind, words}. `kind` is one of: found, nothing, not run, said,
    failed, reading, values."""
    a = span["attributes"]
    tool = str(a.get("gen_ai.tool.name") or span["name"].replace("execute_tool ", ""))
    out = {"tool": tool, "asked": asked(tool, a.get("gen_ai.tool.call.arguments")), "query": None, "dataset": None}
    try:
        args = json.loads(a.get("gen_ai.tool.call.arguments") or "{}")
        if tool == "search_series" and isinstance(args, dict):
            out["query"], out["dataset"] = str(args.get("query") or "").strip().lower(), args.get("dataset")
    except (ValueError, TypeError):
        pass
    failed = [e for e in span["events"] if e.get("name") == "exception"]
    result = a.get("gen_ai.tool.call.result")
    try:
        doc = json.loads(result) if isinstance(result, str) else result
    except ValueError:
        doc = None
    if result is None:
        why = ""
        for e in failed:
            for x in e.get("attributes", []):
                if x.get("key") == "exception.message":
                    why = str(_value(x.get("value", {})))
        out.update(kind="failed", words="FAILED" + (f": {_short(why, 140)}" if why else " (the trace holds no result)"))
    elif isinstance(doc, list) and not doc:
        out.update(kind="nothing", words="nothing found")
    elif isinstance(doc, list) and tool == "search_series":
        first = doc[0] if isinstance(doc[0], dict) else {}
        out.update(kind="found", words=f"{len(doc)} series (first: {first.get('series_id', '?')}, {_short(first.get('name', ''), 60)})")
    elif isinstance(doc, list):
        out.update(kind="values", words=f"{len(doc)} value{'s' if len(doc) != 1 else ''}")
    elif isinstance(doc, dict) and doc.get("key"):
        out.update(kind="reading", words=f"a reading ({_short(doc['key'], 70)})")
    elif isinstance(doc, dict):
        out.update(kind="values", words="figures (" + ", ".join(sorted(doc)[:4]) + ", ...)")
    else:       # the tool answered the model in words: its own reason
        text = str(result)
        not_run = text.startswith(NOT_RUN)
        out.update(kind="not run" if not_run else "said", words=("NOT RUN: " if not_run else "SAID: ") + _short(text, 150))
    if a.get("pydantic_ai.tool.retry.cause") or failed:
        out["words"] += " [the model was told to try again]"
    return out


def steps(spans: list[dict] | None) -> list[dict]:
    return [step(s) for s in spans or [] if s["name"].startswith("execute_tool")]


def why(line: dict, made: list[dict], traced: bool) -> str:
    """The reason a question got no figures, from its steps, in fixed words."""
    if not traced:
        return "no trace is kept for this question (it is from before the traces, or they were off)"
    if not made:
        return "the model called no tool"
    parts = []
    searches = [s for s in made if s["tool"] == "search_series"]
    nothing = sum(s["kind"] == "nothing" for s in searches)
    not_run = sum(s["kind"] == "not run" for s in made)
    said = sum(s["kind"] == "said" for s in made)
    failed = sum(s["kind"] == "failed" for s in made)
    found = sum(s["kind"] == "found" for s in searches)
    ran = [s for s in searches if s["kind"] != "not run"]
    if nothing:
        parts.append(f"{nothing} of the {len(ran)} searches that ran found nothing")
    if not_run:
        parts.append(f"{not_run} call{'s' if not_run != 1 else ''} not run (the budget was used)")
    if said:
        parts.append(f"{said} call{'s' if said != 1 else ''} answered in words, not figures")
    if failed:
        parts.append(f"{failed} call{'s' if failed != 1 else ''} failed")
    if found and not any(s["kind"] in ("reading", "values") for s in made):
        parts.append(f"{found} search{'es' if found != 1 else ''} found series and the model read none of them")
    return "; ".join(parts) or "every call gave figures and the model used none"


def number_kind(written: str) -> str:
    """What kind of thing a draft wrote that no tool had returned: the output check names each one in its problem
    ("Summary numbers ['12', '1994'] match no value ..."). In fixed words, so that like slips count together."""
    w = written.strip()
    if re.fullmatch(r"(19|20)\d\d-\d\d-\d\d", w):
        return "a date (2026-11-11)"
    if re.fullmatch(r"(19|20)\d\d(-\d\d)?", w):
        return "a year or a month (1994, 2026-11)"
    if re.search(r"[A-Za-z]{3}", w):
        return "a date or a number written in words (May 2)"
    if re.fullmatch(r"-?\d{1,2}", w):
        return "a small whole number (12)"
    if re.fullmatch(r"-?\d+", w.replace(",", "")):
        return "a whole number (1,250)"
    if re.fullmatch(r"-?[\d,]*\.\d+", w):
        return "a number with decimals (2.49)"
    return "something else"


def unmatched(problem: str) -> list[str]:
    """The things a "Summary numbers [...]" problem names, each as the draft wrote it."""
    m = re.match(r"Summary numbers \[(.*?)\] (match no value|are in readings)", problem)
    return re.findall(r"'([^']*)'", m[1]) if m and m[2] == "match no value" else []


def named(problem: str) -> list[str]:
    """The things such a problem names, each without the reason the check put after it in brackets."""
    return [w.split(" (")[0] for w in unmatched(problem)]


def draft_caveats(n: int, draft: dict) -> list[str]:
    """What a refused draft's caveats add to its problems. A problem can stand in a caveat: on 27 Dec 2026 four drafts
    of one question went back for "two years", words that were in none of the four summaries. Since that day a kept
    draft holds its caveats and the send-back says "are in your caveats"; the caveats are shown when it says so, or
    when a thing a problem names is not in the kept summary. An older draft kept its summary only: say that then."""
    problems = [str(p) for p in draft.get("problems") or []]
    text = str(draft.get("summary") or "").lower()
    absent = [w for p in problems for w in named(p) if w.lower() not in text]
    kept = [str(c) for c in draft.get("caveats") or []]
    if kept and (absent or any("are in your caveats" in p for p in problems)):
        return [f"  draft {n} caveat: {_short(c, 220)}" for c in kept[:6]]
    if absent:
        return [f"  draft {n}: {', '.join(absent[:6])} not in the kept summary, and no caveat of the draft is kept "
                "(a draft's caveats are kept since 2026-12-27): the problem may have stood in one"]
    return []


def mask(text: str) -> str:
    """A sentence with its particulars taken out, so that like reasons count together."""
    text = re.sub(r"'[^']*'|\"[^\"]*\"|\[[^\]]*\]", "...", str(text))
    text = re.sub(r"\b[A-Z][A-Z0-9_]+(?:\.[A-Za-z0-9_\-]+)+\b", "SERIES", text)
    return _short(re.sub(r"\d+(?:[,.:\-]\d+)*", "N", text), 110)


# ---- the report

def one(line: dict, by_id: dict) -> tuple[list[str], dict]:
    """The lines of the report for one question, and what the summary counts of it."""
    answer = line.get("answer") if isinstance(line.get("answer"), dict) else {}
    ident = str(answer.get("id") or "")
    spans = by_id.get(ident)
    made = steps(spans)
    label = outcome(line)
    head = f"{line['at'][:19].replace('T', ' ')}  {ident or '-':<12}  {label}"
    if line.get("how") or line.get("by"):
        head += "  [" + ", ".join(x for x in (line.get("how"), f"ours: {line['by']}" if line.get("by") else None) if x) + "]"
    if answer:
        head += (f"  ({len(answer.get('trail') or [])} tool calls, {answer.get('seconds', '?')} s"
                 + (f", ${answer['usd']:.4f}" if isinstance(answer.get("usd"), (int, float)) else "") + ")")
    out = [head, f"  Q: {_short(line.get('question', ''), 300)}"]
    if line.get("status") != 200:
        out.append(f"  why: {_short(line.get('detail') or answer or line.get('answer') or 'no detail was kept', 200)}")
    elif label in ("NO FIGURES", "NUMBERS ONLY", "NOT CHECKED"):
        if label == "NUMBERS ONLY":
            out.append(f"  why: {_short(answer.get('degraded_reason') or 'no reason was kept', 200)}")
        if label == "NOT CHECKED":
            out += [f"  check: {_short(p, 200)}" for p in (answer.get("check_problems") or [])[:4]]
        if label == "NO FIGURES":
            out.append(f"  why: {why(line, made, spans is not None)}")
    for n, s in enumerate(made, 1):
        out.append(f"  {n:>2}. {s['tool']:<22} {s['asked']:<60} -> {s['words']}")
    if spans is None and answer.get("trail"):
        out.append("      (no trace; the answer's own trail, which shows only what a tool validated:)")
        for n, call in enumerate(answer["trail"], 1):
            out.append(f"  {n:>2}. {call.get('tool', '?'):<22} {_short(json.dumps(call.get('args', {})), 110)}")
    for n, draft in enumerate(line.get("sent_back") or [], 1):
        for problem in (draft.get("problems") or [])[:4]:
            out.append(f"  draft {n} sent back: {_short(problem, 220)}")
        out += draft_caveats(n, draft)
    # caveats of the model's own that the answer did not show (two are shown at most since 28 Dec 2026), with why
    for cut in line.get("left_out") or []:
        out.append(f"  caveat not shown ({_short(str(cut.get('why', '')), 70)}): {_short(str(cut.get('caveat', '')), 220)}")
    # answered and sent to nobody: the visitor had gone after the question's turn came (serve.py, since 29 Dec 2026)
    if isinstance(line.get("undelivered"), dict):
        out.append(f"  not delivered: the visitor was found gone {line['undelivered'].get('gone_after_seconds', '?')} s after asking; "
                   "the answer was made and went to nobody")
    if answer.get("summary"):
        out.append(f"  answer: {_short(answer['summary'], 320)}")
    if answer:
        sheets, readings = len(answer.get("excel") or []), len(answer.get("readings") or [])
        out.append(f"  sheets: {sheets} for {len(answer.get('facts') or [])} facts, {len(answer.get('spreads') or [])} spreads, {readings} readings")
    return out, {"label": label, "steps": made, "traced": spans is not None, "line": line}


HOW_WORDS = {"typed": "typed", "example": "a button of General", "group": "a button under a subject",
             "topical": "a button of Topical", "follow-up": "a follow-up", None: "not said"}


def summary(seen: list[dict], wants: list[dict] | None = None, rows: dict[str, str] | None = None) -> list[str]:
    out = ["", "=" * 100, f"SUMMARY of {len(seen)} questions"
           + (f", {seen[0]['line']['at'][:10]} to {seen[-1]['line']['at'][:10]}" if seen else "")]
    labels = collections.Counter(re.sub(r"AFTER \d+ SENT BACK", "AFTER SOME SENT BACK", x["label"]) for x in seen)
    for label, n in labels.most_common():
        out.append(f"  {n:>4}  {label}")
    how = collections.Counter(x["line"].get("how") if x["line"].get("how") in HOW_WORDS else None for x in seen)
    if seen and set(how) != {None}:
        out.append("  how they came: " + ", ".join(f"{how[k]} {HOW_WORDS[k]}" for k in HOW_WORDS if how[k]))
    ours = collections.Counter(str(x["line"]["by"]) for x in seen if x["line"].get("by"))
    if ours:
        out.append(f"  marked as our own checks: {sum(ours.values())} (" + ", ".join(f"{n} {k}" for k, n in ours.most_common()) + ")")
    # answered: status 200 AND an answer that is one (as `outcome` reads it; a 200 with anything else is an ERROR there)
    answered = [x for x in seen if x["line"].get("status") == 200 and isinstance(x["line"].get("answer"), dict)]
    out.append(f"  a trace is kept for {sum(x['traced'] for x in answered)} of the {len(answered)} that were answered")
    nobody = [x for x in seen if x["line"].get("status") != 499 and isinstance(x["line"].get("undelivered"), dict)]
    if nobody:
        out.append(f"  {len(nobody)} finished with nobody to send them to (the visitor had gone after the turn came)")
    costs = [x["line"]["answer"].get("usd") for x in answered if isinstance(x["line"]["answer"].get("usd"), (int, float))]
    times = sorted(x["line"]["answer"].get("seconds") for x in answered if isinstance(x["line"]["answer"].get("seconds"), (int, float)))
    if costs and times:
        out.append(f"  cost ${sum(costs):.4f} in all, ${sum(costs) / len(costs):.4f} a question; half were answered within {times[len(times) // 2]:.1f} s, "
                   f"the slowest took {times[-1]:.1f} s")

    def table(title: str, counts: collections.Counter, questions: dict, most: int = 25) -> None:
        if not counts:
            return
        out.extend(["", title])
        for key, n in counts.most_common(most):
            out.append(f"  {n:>4}  in {len(questions[key]):>3} question{'s' if len(questions[key]) != 1 else ' '}  {key}")
        if len(counts) > most:
            out.append(f"        ... and {len(counts) - most} more")

    groups = {k: (collections.Counter(), collections.defaultdict(set)) for k in ("nothing", "not run", "said", "failed", "back")}
    for q, x in enumerate(seen):
        for s in x["steps"]:
            if s["kind"] == "nothing" and s["tool"] == "search_series":
                key = f'"{s["query"]}"' + (f" in {s['dataset']}" if s["dataset"] else " (every dataset)")
            elif s["kind"] in ("not run", "said", "failed"):
                key = f"{s['tool']}: {mask(re.sub(r'^(NOT RUN|SAID|FAILED): ', '', s['words']))}"
            else:
                continue
            groups[s["kind"]][0][key] += 1
            groups[s["kind"]][1][key].add(q)
        for draft in x["line"].get("sent_back") or []:
            for problem in draft.get("problems") or []:
                groups["back"][0][mask(problem)] += 1
                groups["back"][1][mask(problem)].add(q)
    table("SEARCHES THAT FOUND NOTHING (the words the model searched for)", *groups["nothing"])
    table("CALLS THAT WERE NOT RUN", *groups["not run"])
    table("WHAT A TOOL SAID INSTEAD OF GIVING FIGURES (its own words, particulars taken out)", *groups["said"])
    table("CALLS THAT FAILED", *groups["failed"])
    table("WHY DRAFTS WERE SENT BACK (particulars taken out)", *groups["back"])
    kinds, where = collections.Counter(), collections.defaultdict(set)
    for q, x in enumerate(seen):
        for draft in x["line"].get("sent_back") or []:
            for problem in draft.get("problems") or []:
                for written in unmatched(problem):
                    kinds[number_kind(written)] += 1
                    where[number_kind(written)].add(q)
    table("WHAT A DRAFT WROTE THAT NO TOOL HAD RETURNED, by its kind (the most common reason a draft is sent back)", kinds, where)
    if wants:
        theirs = [w for w in wants if not w.get("by")]
        votes = collections.Counter(w["row"] for w in theirs)
        out.extend(["", f"MOST WANTED: {len(theirs)} votes for {len(votes)} questions the page lists as not answerable yet"
                    + (f" ({len(wants) - len(theirs)} more marked as our own)" if len(wants) != len(theirs) else "")])
        for code, n in votes.most_common(25):
            out.append(f"  {n:>4}  {(rows or {}).get(code) or f'(the row {code}: not on the page that was read)' if rows is not None else code}")
        if len(votes) > 25:
            out.append(f"        ... and {len(votes) - 25} more")
        if rows is None:
            out.append("        (the rows are shown by their codes: name the page with --page to read them as questions)")
    none = [x for x in seen if x["label"] == "NO FIGURES"]
    if none:
        out.extend(["", "QUESTIONS THAT GOT NO FIGURES"])
        for x in none:
            out.append(f"  {x['line']['at'][:16].replace('T', ' ')}  {_short(x['line'].get('question', ''), 90):<92} {why(x['line'], x['steps'], x['traced'])}")
    out.extend(["", "NOT IN THE RECORDS, so not here: why a reading has no Excel sheet; a release gate's live answers.",
                "NOT TO BE HAD FROM RECORDS AT ALL: whether an answer with figures answered the question that was asked. "
                "ANSWERED means figures were given and the checks passed."])
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Why did a question get the answer it got? Reads the question log and the traces.")
    ap.add_argument("--log", default=LOG, help="the question log (default: %(default)s)")
    ap.add_argument("--traces", default=TRACES, help="the folder of the collector's traces*.jsonl (default: %(default)s)")
    ap.add_argument("--since", default=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"), help="from this day or time, UTC (default: today)")
    ap.add_argument("--until", default="9999", help="before this day or time, UTC: a day leaves that day itself out, so "
                    "--since 2026-12-20 --until 2026-12-21 is the one day 2026-12-20 (default: no end)")
    ap.add_argument("--id", help="one answer, by its id")
    ap.add_argument("--grep", help="questions that hold this text")
    ap.add_argument("--all", action="store_true", help="every question, also those that were simply answered")
    ap.add_argument("--summary", action="store_true", help="the summary alone")
    ap.add_argument("--visitors", action="store_true", help="leave out the questions and the votes one of us marked as our own check")
    ap.add_argument("--wants", default=os.environ.get("LIBRARIAN_WANTS"),
                    help="the votes for questions that cannot be asked yet (default: wants.jsonl beside the question log)")
    ap.add_argument("--page", help="the page's file or its address: names the rows that were voted for")
    ap.add_argument("--out", help="write the report to this file and print only its last lines")
    args = ap.parse_args(argv)
    lines = read_log(args.log)
    by_id = read_traces(args.traces) if os.path.isdir(args.traces) else {}
    picked = []
    for line in lines:
        ident = str((line.get("answer") or {}).get("id") if isinstance(line.get("answer"), dict) else "")
        if args.id and ident != args.id:
            continue
        if not args.id and not (args.since <= line["at"] < args.until):
            continue
        if args.grep and args.grep.lower() not in str(line.get("question", "")).lower():
            continue
        if args.visitors and line.get("by"):
            continue
        picked.append(line)
    votes = args.wants or os.path.join(os.path.dirname(args.log) or ".", "wants.jsonl")
    wants = [] if args.id or args.grep else [w for w in read_wants(votes) if args.since <= w["at"] < args.until
                                             and not (args.visitors and w.get("by"))]
    rows = rows_of(read_page(args.page)) if args.page else None
    report, seen = [], []
    for line in picked:
        text, counted = one(line, by_id)
        seen.append(counted)
        if not args.summary and (args.all or args.id or counted["label"] != "ANSWERED"):
            report.extend(text + [""])
    report.extend(summary(seen, wants, rows))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write("\n".join(report) + "\n")
        print(f"{len(report)} lines written to {args.out}")
    else:
        print("\n".join(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
