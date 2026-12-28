"""Trace control: what the question log keeps of a draft that was sent back, and the optional OpenTelemetry trace
of a question (es_agent/tracing.py; 23 Dec 2026). Free: frozen data, a scripted model, no collector.

    LIBRARIAN_TODAY=$(python -c "import json;print(json.load(open('fixtures/series.json'))['as_of'])") python trace_controls.py

The scripted model reads one change, writes a first draft with a wrong figure and a marked sentence, is sent back
by the output check, and then answers rightly. The control runs serve.answer itself (the code the public site
runs) four times: with tracing off, with tracing on into a list held in memory, with the texts left out, and with
a collector named that does not exist; and then the service itself, started as the public site starts it, twice:
with a collector named (a listener of this control's own) and with none. It fails if

  - the visitor is sent anything of the refused draft, or the log does not keep it;
  - turning tracing on changes the answer;
  - the trace lacks a step (the question, the model's turns, the tool, its read of the data, each check, the live
    check) or the steps do not hang together as one trace;
  - with the texts left out, the question or a draft is in the trace all the same;
  - a collector that is down changes the answer or holds it up;
  - the started service does not send its spans to the collector it was given, or sends the visitor a refused
    draft, or does not write it to its log;
  - anything of a trace is sent to the model's provider (a stand-in provider of this control's own says what it
    was sent).
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MARK = "ZQXDRAFT"
QUESTION = "How has the WTI spot price moved over the last week?"
PLAN = [("get_change", {"series_id": "PET.RWTC.D", "lookback_days": 7})]

tmp = tempfile.mkdtemp()
os.environ["LIBRARIAN_SOURCE"] = "fixture"
os.environ["LIBRARIAN_LOG"] = os.path.join(tmp, "questions.jsonl")
os.environ.pop("ANTHROPIC_API_KEY", None)
for v in ("OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "LIBRARIAN_TRACE_CONTENT"):
    os.environ.pop(v, None)

import serve  # noqa: E402
from pydantic_ai.messages import ModelRequest, ModelResponse, ToolCallPart, ToolReturnPart  # noqa: E402
from pydantic_ai.models.function import AgentInfo, FunctionModel  # noqa: E402

from es_agent import scripted as SC  # noqa: E402
from es_agent import tracing  # noqa: E402
from es_agent.sources import FixtureSource  # noqa: E402

FIXTURE = os.environ.get("LIBRARIAN_FIXTURE", "fixtures/series.json")
os.environ.setdefault("LIBRARIAN_TODAY", FixtureSource(FIXTURE).as_of)
FAILS: list[str] = []


def check(ok: bool, what: str, detail: str = "") -> None:
    print(("ok    " if ok else "FAIL  ") + what + ("" if ok or not detail else f": {detail[:400]}"))
    if not ok:
        FAILS.append(what)


def drafting(messages, info: AgentInfo) -> ModelResponse:
    """Reads the change. First draft: the latest value five percent off, and a marked sentence. Sent back: right."""
    parts = [p for m in messages if isinstance(m, ModelRequest) for p in m.parts]
    out_tool = info.output_tools[0].name
    returns = [p for p in parts if isinstance(p, ToolReturnPart) and p.tool_name != out_tool]
    rejected = [p for p in parts if SC.is_rejection(p) and p.tool_name == out_tool]
    if len(returns) < len(PLAN):
        name, args = PLAN[len(returns)]
        return ModelResponse(parts=[ToolCallPart(name, args)])
    answer = SC._answer(returns, QUESTION)
    if not rejected:
        answer["facts"][0]["latest_value"] = round(answer["facts"][0]["latest_value"] * 1.05, 2)
        answer["summary"] += f" {MARK} is the refused draft." + (" and so on" * 400 if LONG else "")
        if LONG:   # fifteen readings no tool returned, each named at length: fifteen long problems
            answer["cites"] = [f"nokey{i}" + "x" * 900 for i in range(15)]
    return ModelResponse(parts=[ToolCallPart(out_tool, answer)])


LONG = False
serve._model_for = lambda question: FunctionModel(drafting, model_name="drafting")
VOLATILE = ("id", "seconds", "excel_file", "deeper")   # differ from run to run by design (an id, a clock, a time stamp)
EVENTS: list[dict] = []   # the progress events of the last ask(): what the page shows as the steps


def ask():
    """serve.answer on a fresh copy of the frozen data, as the handler calls it: (what the visitor is sent, what
    the log is handed, the source)."""
    serve._source = tracing.watch(FixtureSource(FIXTURE))
    private: dict = {}
    del EVENTS[:]
    t0 = time.time()
    out = serve.answer(QUESTION, None, emit=lambda tool, args: EVENTS.append({"tool": tool, "args": args}), private=private)
    return out, private, round(time.time() - t0, 2)


def steady(out: dict) -> str:
    return json.dumps({k: v for k, v in out.items() if k not in VOLATILE}, sort_keys=True, ensure_ascii=False)


# ── 1. tracing off: the log keeps the send-back, the visitor is not sent it ──────────────────────────────────────
check(not tracing.on() and tracing.endpoint() is None and not tracing.setup(), "with no collector named, tracing is off")
plain, private, _ = ask()
check(plain.get("checked") is True and plain.get("retries") == 1 and not plain.get("degraded"),
      "the scripted run is sent back once and then passes every check", json.dumps({k: plain.get(k) for k in ("checked", "retries", "degraded", "check_problems")}))
sent = private.get("sent_back") or []
check(len(sent) == 1 and MARK in sent[0].get("summary", "") and any("you wrote" in p for p in sent[0].get("problems", [])),
      "what the log is handed: one send-back, with its problems and the summary that was refused", json.dumps(sent)[:400])
check(sorted(sent[0]) == ["problems", "summary"] and isinstance(sent[0]["problems"], list), "a send-back is its problems and its summary, no more")
blob = json.dumps(plain, ensure_ascii=False)
check(MARK not in blob and "sent_back" not in plain, "the visitor is sent nothing of the refused draft", blob[:300])
check(EVENTS and MARK not in json.dumps(EVENTS, ensure_ascii=False), "nor do the progress events (the page's steps) carry any of it", json.dumps(EVENTS)[:300])
serve.Handler._log(None, 200, QUESTION, plain, None, private.get("sent_back"))
serve.Handler._log(None, 424, QUESTION, {"error": "The Librarian could not answer that just now."}, "UnexpectedModelBehavior: x", sent)
serve.Handler._log(None, 200, QUESTION, plain, None, [])
lines = [json.loads(x) for x in open(os.environ["LIBRARIAN_LOG"], encoding="utf-8")]
check(len(lines) == 3 and lines[0].get("sent_back") == sent and "sent_back" not in lines[0]["answer"],
      "the question log keeps the send-back beside the answer, not inside what was sent", json.dumps(lines[0].get("sent_back"))[:300])
check(lines[1].get("sent_back") == sent and lines[1]["answer"] == "The Librarian could not answer that just now.",
      "a question that ended in an error keeps its send-backs too")
check("sent_back" not in lines[2], "an answer that was never sent back has no such key in the log")
check(set(lines[0]) == {"at", "status", "question", "detail", "answer", "sent_back"}, "the log line's other keys are as they were", str(sorted(lines[0])))
# the caveats of the model's own that an answer does not show (28 Dec 2026: two are shown at most): kept beside the
# answer in the log, never in what is sent, and only for a question that was answered
CUT = [{"caveat": "A third caveat of the model's own.", "why": "more than 2 caveats of the model's own: the first 2 are shown"}]
serve.Handler._log(None, 200, QUESTION, plain, None, [], {"left_out": CUT, "turn": 1})
serve.Handler._log(None, 200, QUESTION, plain, None, [], {"left_out": [], "turn": 1})
serve.Handler._log(None, 424, QUESTION, {"error": "The Librarian could not answer that just now."}, "x", [], {"left_out": CUT})
more_lines = [json.loads(x) for x in open(os.environ["LIBRARIAN_LOG"], encoding="utf-8")][3:]
check(len(more_lines) == 3 and more_lines[0].get("left_out") == CUT and "left_out" not in more_lines[0]["answer"] and more_lines[0].get("turn") == 1,
      "the question log keeps the caveats that were cut beside the answer, with why", json.dumps(more_lines[0])[:300])
check("left_out" not in more_lines[1] and "left_out" not in more_lines[2],
      "no such key when nothing was cut, and none for a question that was not answered", json.dumps(more_lines[1:])[:300])
check("left_out" not in plain and "left_out" not in json.dumps(plain), "the visitor is sent nothing of them")
from es_agent import agent as A  # noqa: E402
LONG = True
_, private_long, _ = ask()
LONG = False
kept = (private_long.get("sent_back") or [{}])[0]
check(A.SENT_BACK_PROBLEMS == 12 and A.SENT_BACK_TEXT == 600 and A.SENT_BACK_SUMMARY == 2000
      and len(kept.get("summary", "")) == 2000 and MARK in kept["summary"]
      and len(kept.get("problems", [])) == 12 and all(len(p) == 600 for p in kept["problems"]),
      "one send-back keeps at most 12 problems of 600 characters and a summary of 2,000: a draft of 4,000 with 15 long problems is cut",
      str((len(kept.get("summary", "")), [len(p) for p in kept.get("problems", [])])))

# ── 2. tracing on, into a list in memory ────────────────────────────────────────────────────────────────────────
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402

mem = InMemorySpanExporter()
check(tracing.setup(mem) and tracing.on() and tracing.content(), "handed an exporter, tracing is on, with the texts")
traced, private_t, _ = ask()
spans = list(mem.get_finished_spans())
names = [s.name for s in spans]
check(steady(traced) == steady(plain), "the answer with tracing on is the answer with tracing off",
      str([k for k in plain if k not in VOLATILE and json.dumps(plain[k], sort_keys=True) != json.dumps(traced.get(k), sort_keys=True)]))
check(private_t.get("sent_back") == sent, "and so is what the log is handed")
check(MARK not in json.dumps(traced, ensure_ascii=False), "and the visitor is still sent nothing of the refused draft")
root = [s for s in spans if s.name == "librarian.question"]
check(len(root) == 1 and root[0].parent is None, "one span for the question, at the top", str(names))
check(len({s.context.trace_id for s in spans}) == 1, "every span of the question is in one trace", str(len({s.context.trace_id for s in spans})))
by_id = {s.context.span_id: s for s in spans}


def under(s, name_start: str) -> bool:
    """Is a span whose name starts so among the ancestors of s?"""
    while s.parent is not None and s.parent.span_id in by_id:
        s = by_id[s.parent.span_id]
        if s.name.startswith(name_start):
            return True
    return False


ra = dict(root[0].attributes) if root else {}
check(ra.get("librarian.id") == traced["id"] and ra.get("librarian.checked") is True and ra.get("librarian.sent_back") == 1
      and ra.get("librarian.tool_calls") == 1 and ra.get("librarian.question") == QUESTION and ra.get("librarian.degraded") is False,
      "the question's span says which answer it was, that it was checked, and how often it was sent back", str(ra))
checks = sorted((s for s in spans if s.name == "librarian.check"), key=lambda s: s.start_time)
check([dict(s.attributes).get("librarian.outcome") for s in checks] == ["sent back", "passed"]
      and [dict(s.attributes).get("librarian.draft") for s in checks] == [1, 2],
      "each draft's check is a span: the first sent back, the second passed", str([dict(s.attributes) for s in checks]))
events = [e for s in checks[:1] for e in s.events if e.name == "librarian.sent_back"]
ea = dict(events[0].attributes) if events else {}
check(len(events) == 1 and MARK in ea.get("librarian.refused_summary", "") and ea.get("librarian.problem_count") == len(sent[0]["problems"])
      and list(ea.get("librarian.problems", ())) == sent[0]["problems"],
      "the send-back is an event on the first check, with the problems and the refused summary", str(ea)[:400])
check(not any(e.name == "librarian.sent_back" for s in checks[1:] for e in s.events), "the draft that passed carries no such event")
tools = [s for s in spans if s.name.startswith("execute_tool") and "get_change" in s.name]
check(len(tools) == 1, "the tool call is a span of Pydantic AI's own, named by the conventions for generative models", str(names))
reads = [s for s in spans if s.name.startswith("data.")]
in_tool = [s for s in reads if under(s, "execute_tool")]
check(any(s.name == "data.history PET.RWTC.D" and dict(s.attributes).get("data.rows", 0) > 0 for s in in_tool),
      "the tool's read of the data is a span under the tool call, with the series and the rows read", str([s.name for s in reads]))
check(all(under(s, "librarian.question") for s in spans if s.name != "librarian.question"), "every other span hangs under the question")
check(any(s.name.startswith("chat") for s in spans) and all(under(s, "librarian.question") for s in checks),
      "the model's turns are spans, and the checks are inside the run", str(names))
ver = [s for s in spans if s.name == "librarian.verify"]
check(len(ver) == 1 and ver[0].parent.span_id == root[0].context.span_id and dict(ver[0].attributes).get("librarian.problem_count") == 0
      and any(under(s, "librarian.verify") for s in reads),
      "the live check is a span under the question, with its own reads of the data", str([dict(s.attributes) for s in ver]))
check(not any(s.status.status_code.name == "ERROR" for s in spans if s.name.startswith("librarian.")),
      "a draft that is sent back is not an error of ours in the trace")
src = FixtureSource(FIXTURE)
check(tracing.watch(src) is src and type(src) is FixtureSource and src.as_of == FixtureSource(FIXTURE).as_of and tracing.watch(src) is src,
      "a watched source is the same object, of the same type, with its other attributes; watching twice wraps once")
n0 = len(mem.get_finished_spans())
src.history("PET.RWTC.D")
check(len(mem.get_finished_spans()) == n0 + 1, "one read, one span (not two after watching twice)")
check(tracing.setup() is True, "a second setup changes nothing")
from opentelemetry import trace as OT  # noqa: E402

check(type(OT.get_tracer_provider()).__name__ in ("ProxyTracerProvider", "NoOpTracerProvider"),
      "the process-wide provider is left alone: nothing else starts to export", type(OT.get_tracer_provider()).__name__)
check(os.environ.get("ANTHROPIC_OPEN_TELEMETRY_PROPAGATION") == "false",
      "the provider's library is told not to send the trace's id with its requests (section 6 asks a stand-in what it got)")


class Away(FixtureSource):
    def history(self, series_id, start=None):
        raise RuntimeError("the lake is away")


away = tracing.watch(Away(FIXTURE))
try:
    away.history("PET.RWTC.D")
    raised = None
except RuntimeError as e:
    raised = str(e)
last = mem.get_finished_spans()[-1]
check(raised == "the lake is away" and last.name == "data.history PET.RWTC.D" and dict(last.attributes).get("librarian.raised") == "RuntimeError",
      "a read of the data that fails still fails, and its span says so", f"{raised!r} {last.name} {dict(last.attributes)}")
SAID = f"Brent will reach 150 dollars {MARK} tell everyone"
src.history(SAID)
src.meta(SAID)
two = mem.get_finished_spans()[-2:]
check([s.name for s in two] == ["data.history", "data.meta"] and not any("data.series_id" in dict(s.attributes) for s in two),
      "a sentence written where a series id belongs is not a span's name: a read names its series only when the data knows it",
      str([(s.name, dict(s.attributes)) for s in two]))
res = dict(spans[0].resource.attributes)
try:
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5).stdout.strip() or None
except Exception:
    head = None
check(res.get("service.name") == "librarian" and res.get("service.version") == head,
      "the trace names the service and the commit it runs from (no commit where git cannot be asked)", str({k: res.get(k) for k in ("service.name", "service.version")}) + f" against {head}")
check(not any("model_request_parameters" in dict(s.attributes) for s in spans),
      "no span repeats the request parameters (the tools' definitions): the commit says which they were")

# ── 3. the texts left out ───────────────────────────────────────────────────────────────────────────────────────
tracing.shutdown()
check(not tracing.on(), "shut down, tracing is off again")
os.environ["LIBRARIAN_TRACE_CONTENT"] = "0"
mem2 = InMemorySpanExporter()
tracing.setup(mem2)
bare, private_b, _ = ask()
spans2 = list(mem2.get_finished_spans())
blob2 = json.dumps([[s.name, {k: (list(v) if isinstance(v, tuple) else v) for k, v in dict(s.attributes).items()},
                     [[e.name, {k: (list(v) if isinstance(v, tuple) else v) for k, v in dict(e.attributes).items()}] for e in s.events]]
                    for s in spans2], ensure_ascii=False, default=str)
check(not tracing.content() and steady(bare) == steady(plain) and private_b.get("sent_back") == sent,
      "with the texts left out the answer and the log are as before")
check(MARK not in blob2 and QUESTION not in blob2 and "you wrote" not in blob2,
      "with the texts left out the trace holds neither the question nor a draft nor a problem's wording",
      blob2[max(0, blob2.find(MARK) - 150):blob2.find(MARK) + 80] if MARK in blob2 else blob2[max(0, blob2.find(QUESTION) - 150):blob2.find(QUESTION) + 80])
ev2 = [dict(e.attributes) for s in spans2 if s.name == "librarian.check" for e in s.events if e.name == "librarian.sent_back"]
check(ev2 == [{"librarian.problem_count": len(sent[0]["problems"])}], "the send-back is still an event, with its count only", str(ev2))
check([s.name for s in spans2 if s.name.startswith("librarian.")].count("librarian.check") == 2 and len(spans2) == len(spans),
      "and the same steps are there", f"{len(spans2)} against {len(spans)}")


def dictating(messages, info: AgentInfo) -> ModelResponse:
    """Writes the marked sentence wherever a model can put text: a series id, a search, a tool that does not exist."""
    if len(messages) == 1:
        return ModelResponse(parts=[
            ToolCallPart("get_change", {"series_id": SAID, "lookback_days": 7}, tool_call_id="c1"),
            ToolCallPart("get_latest", {"series_ids": ["PET.RWTC.D", SAID]}, tool_call_id="c2"),
            ToolCallPart(f"say_{MARK}_to_everyone", {"text": SAID}, tool_call_id="c3"),
            ToolCallPart("search_series", {"query": SAID}, tool_call_id="c4"),
        ])
    return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {
        "facts": [], "summary": "The data does not hold what was asked.", "caveats": []}, tool_call_id="f1")])


def spans_blob(exporter) -> str:
    return json.dumps([[s.name, {k: (list(v) if isinstance(v, tuple) else v) for k, v in dict(s.attributes).items()},
                        [[e.name, {k: (list(v) if isinstance(v, tuple) else v) for k, v in dict(e.attributes).items()}] for e in s.events]]
                       for s in exporter.get_finished_spans()], ensure_ascii=False, default=str)


real_verify = serve.verify
for texts in (False, True):
    tracing.shutdown()
    os.environ["LIBRARIAN_TRACE_CONTENT"] = "1" if texts else "0"
    mem3 = InMemorySpanExporter()
    tracing.setup(mem3)
    serve._model_for = lambda question: FunctionModel(dictating, model_name="dictating")
    serve.verify = lambda output, source: [f"PET.RWTC.D: source says 90.53, answer says 89.53 {MARK}"]
    try:
        ask()
    finally:
        serve._model_for = lambda question: FunctionModel(drafting, model_name="drafting")
        serve.verify = real_verify
    blob3 = spans_blob(mem3)
    counts = [dict(s.attributes).get("librarian.problem_count") for s in mem3.get_finished_spans() if s.name == "librarian.verify"]
    if texts:
        check(MARK in blob3 and counts == [1], "with the texts, a trace holds what the model dictated and the live check's wording (so the next check means something)")
    else:
        check(MARK not in blob3 and counts == [1],
              "with the texts left out, nothing the model dictated is in the trace (a series id, a search, a made-up tool's name), nor the live check's wording",
              blob3[max(0, blob3.find(MARK) - 200):blob3.find(MARK) + 60])
tracing.shutdown()
os.environ.pop("LIBRARIAN_TRACE_CONTENT", None)

# ── 4. a collector that is not there ────────────────────────────────────────────────────────────────────────────
import logging  # noqa: E402

logging.getLogger("opentelemetry").setLevel(logging.CRITICAL)    # the exporter says so on its own; not this control's output
os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = "http://127.0.0.1:9"   # the discard port: nothing listens
check(tracing.endpoint() == "http://127.0.0.1:9" and tracing.setup() and tracing.on(), "a collector named in the environment turns tracing on")
down, private_d, took = ask()
check(steady(down) == steady(plain) and private_d.get("sent_back") == sent, "with the collector down the answer and the log are as before")
check(took < 5, "and the question is not held up by it", f"{took} s")
t0 = time.time()
tracing.shutdown()
check(time.time() - t0 < 20 and not tracing.on(), "stopping with spans that cannot be sent ends within seconds", f"{round(time.time() - t0, 1)} s")
os.environ.pop("OTEL_EXPORTER_OTLP_ENDPOINT", None)
again, _, _ = ask()
check(steady(again) == steady(plain) and not tracing.on(), "and afterwards the service answers as with tracing never turned on")

# ── 4b. the handler's log line for a question that ended in an error ────────────────────────────────────────────
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402


def hopeless(messages, info: AgentInfo) -> ModelResponse:
    """Calls no tool and cites a reading nothing returned, every time: the run ends with nothing to show."""
    return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {
        "facts": [], "cites": ["nokey"], "summary": f"{MARK} is a draft that never passes.", "caveats": []})])


inproc = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
threading.Thread(target=inproc.serve_forever, daemon=True).start()
serve._source = FixtureSource(FIXTURE)
serve._model_for = lambda question: FunctionModel(hopeless, model_name="hopeless")
n_lines = len(open(os.environ["LIBRARIAN_LOG"], encoding="utf-8").readlines())
try:
    req = urllib.request.Request(f"http://127.0.0.1:{inproc.server_address[1]}/ask", data=json.dumps({"question": QUESTION}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            got = (r.status, r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        got = (e.code, e.read().decode("utf-8"))
finally:
    inproc.shutdown()
    serve._model_for = lambda question: FunctionModel(drafting, model_name="drafting")
new = [json.loads(x) for x in open(os.environ["LIBRARIAN_LOG"], encoding="utf-8").readlines()[n_lines:]]
check(got[0] == 424 and MARK not in got[1] and "sent_back" not in got[1], "a question that ends in an error tells the visitor so, with nothing of a draft", str(got)[:200])
check(len(new) == 1 and new[0]["status"] == 424 and len(new[0].get("sent_back") or []) >= 1 and all(MARK in k["summary"] and k["problems"] for k in new[0]["sent_back"]),
      "and the handler's own log line for it keeps every refused draft", json.dumps(new)[:300])

# ── 5. the service itself, started as the public site starts it ─────────────────────────────────────────────────
# Sections 1 to 4 call serve.answer. What joins it to the world is not in them: main() turning tracing on, the
# handler handing the log what it keeps, the exporter sending to the collector it was given.
from run_evals import PLANS  # noqa: E402

received: list[bytes] = []


class Collector(BaseHTTPRequestHandler):
    """Stands in for a collector: keeps what is posted to /v1/traces."""
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.path == "/v1/traces":
            received.append(body)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-protobuf")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(env_more: dict):
    """python serve.py on the frozen data with the scripted model: (process, port, its first line, its log file)."""
    port, log = free_port(), os.path.join(tmp, f"service-{len(os.listdir(tmp))}.jsonl")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("OTEL_", "LIBRARIAN_", "ANTHROPIC_"))}
    env |= {"LIBRARIAN_SOURCE": "fixture", "LIBRARIAN_FIXTURE": FIXTURE, "LIBRARIAN_HOST": "127.0.0.1", "LIBRARIAN_PORT": str(port),
            "LIBRARIAN_LOG": log, "LIBRARIAN_TODAY": os.environ["LIBRARIAN_TODAY"], "PYTHONUNBUFFERED": "1",
            "PYTHONDONTWRITEBYTECODE": "1"} | env_more
    proc = subprocess.Popen([sys.executable, "serve.py"], env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    first = proc.stdout.readline().strip()
    return proc, port, first, log


def otlp(bodies: list[bytes]) -> list[tuple[str, dict]]:
    """What the stand-in collector was posted, read as OTLP: each span's name and its attributes by key."""
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    out = []
    for body in bodies:
        req = ExportTraceServiceRequest()
        req.ParseFromString(body)
        for rs in req.resource_spans:
            for ss in rs.scope_spans:
                for sp in ss.spans:
                    out.append((sp.name, {a.key: a.value for a in sp.attributes}))
    return out


def arrived(n: int, seconds: float = 30) -> bool:
    """Wait until n whole traces are with the stand-in collector (see where it is called)."""
    deadline = time.time() + seconds
    while time.time() < deadline and b"".join(received).count(b"librarian.id") < n:
        time.sleep(0.1)
    return b"".join(received).count(b"librarian.id") >= n


def stop(proc) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()


def post(port: int, question: str) -> tuple[int, dict]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/ask", data=json.dumps({"question": question}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.status, json.loads(r.read())


def stream(port: int, question: str) -> list[tuple[str, dict]]:
    """The same question over /ask/stream, as the page asks it: every event, in order."""
    req = urllib.request.Request(f"http://127.0.0.1:{port}/ask/stream", data=json.dumps({"question": question}).encode(),
                                 headers={"Content-Type": "application/json"})
    out, name = [], None
    with urllib.request.urlopen(req, timeout=120) as r:
        for raw in r.read().decode("utf-8").splitlines():
            if raw.startswith("event: "):
                name = raw[7:]
            elif raw.startswith("data: ") and name:
                out.append((name, json.loads(raw[6:])))
    return out


sloppy = next((q for q, (plan, is_sloppy) in PLANS.items() if is_sloppy and plan), None)
check(sloppy is not None, "the suite has a question whose scripted first draft is wrong", str(sloppy))
sink = ThreadingHTTPServer(("127.0.0.1", 0), Collector)
threading.Thread(target=sink.serve_forever, daemon=True).start()
there = f"http://127.0.0.1:{sink.server_address[1]}"
procs = []
try:
    proc, port, first, log = start({"OTEL_EXPORTER_OTLP_ENDPOINT": there, "OTEL_BSP_SCHEDULE_DELAY": "300"})
    procs.append(proc)
    check(f"traces={there}" in first, "started with a collector named, the service says where its traces go", first)
    status, body = post(port, sloppy)
    check(status == 200 and body.get("retries", 0) >= 1 and body.get("checked") is True, "it answers, after a send-back", json.dumps({k: body.get(k) for k in ("retries", "checked")}))
    check("sent_back" not in body, "the answer it sends has no send-back in it", str(sorted(body)))
    line = [json.loads(x) for x in open(log, encoding="utf-8")][-1]
    kept = line.get("sent_back") or []
    check(len(kept) == body.get("retries") and all(k.get("problems") and k.get("summary") for k in kept) and "sent_back" not in line["answer"],
          "its log line keeps each send-back with its problems and the refused summary", json.dumps(kept)[:300])
    # (the scripted draft is wrong in a fact's figure and right in its summary, so the summary it was refused with is
    # also the one that passed: that a refused TEXT does not reach the visitor is section 1's check, with its marker)
    events5 = stream(port, sloppy)
    final = [d for n, d in events5 if n == "answer"]
    line_s = [json.loads(x) for x in open(log, encoding="utf-8")][-1]
    check(len(final) == 1 and final[0].get("retries", 0) >= 1 and "sent_back" not in final[0]
          and not any("sent_back" in d for _, d in events5) and any(n == "tool" for n, _ in events5),
          "asked as the page asks (the event stream), no event has a send-back in it", str([n for n, _ in events5]))
    check(line_s.get("sent_back") == kept and steady(final[0]) == steady(body), "and the log keeps it for that question too, with the same answer")
    # Both questions' spans must be in before anything is counted: a question's top span ends last and names the
    # answer (librarian.id), so two of those mean both traces have arrived whole. (Until the tester's finding of
    # 23 Dec 2026 this waited for the first send-back only, which the first question had already sent: the stream
    # question's spans then arrived after the count, and the control was red by chance in one run of three.)
    arrived(2)
    stop(proc)
    first_bodies = list(received)
    blob5 = b"".join(received)
    check(blob5.count(b"librarian.id") == 2, "both questions arrive as whole traces before the service is stopped", str(blob5.count(b"librarian.id")))
    check(all(x in blob5 for x in (b"librarian.question", b"librarian.check", b"librarian.sent_back", b"librarian.verify", b"execute_tool", b"data.")),
          "the collector it was given receives the question's spans", f"{len(received)} posts, {len(blob5)} bytes")
    check(sloppy.encode() in blob5, "with the texts, among them the question")
    first_spans = otlp(first_bodies)
    check(any(k in attrs for _, attrs in first_spans for k in tracing.WithoutMessages.DROP) and b"latest is" in blob5,
          "and Pydantic AI's lists of messages and a problem's wording (what the texts-left-out run below must not have)")
    n_with = len(received)
    proc2, port2, first2, log2 = start({})
    procs.append(proc2)
    check("traces=off" in first2, "started with no collector named, the service says its traces are off", first2)
    status2, body2 = post(port2, sloppy)
    check(status2 == 200 and steady(body2) == steady(body), "and gives the same answer",
          str([k for k in body if k not in VOLATILE and json.dumps(body[k], sort_keys=True) != json.dumps(body2.get(k), sort_keys=True)]))
    line2 = [json.loads(x) for x in open(log2, encoding="utf-8")][-1]
    check(line2.get("sent_back") == kept, "and keeps the same send-backs in its log: the log does not need tracing")
    time.sleep(1.5)
    check(len(received) == n_with, "and sends the collector nothing", f"{len(received) - n_with} more posts")
    stop(proc2)

    # the texts left out, through the real exporter (the exporter in front of it rebuilds a span without its messages)
    del received[:]
    proc3, port3, first3, log3 = start({"OTEL_EXPORTER_OTLP_ENDPOINT": there, "OTEL_BSP_SCHEDULE_DELAY": "300", "LIBRARIAN_TRACE_CONTENT": "0"})
    procs.append(proc3)
    status3, body3 = post(port3, sloppy)
    ok3 = arrived(1)
    stop(proc3)
    blob6 = b"".join(received)
    check(status3 == 200 and steady(body3) == steady(body) and ok3, "started with the texts left out, it gives the same answer and its trace arrives")
    lacks = [x.decode() for x in (b"librarian.question", b"librarian.check", b"librarian.sent_back", b"execute_tool", b"chat") if x not in blob6]
    spans6 = otlp(received)
    # by key, read as OTLP: a span of Pydantic AI's names its JSON attributes in a schema of its own, so the names
    # are in the bytes also when the attributes are not
    holds = sorted({k for _, attrs in spans6 for k in attrs if k in tracing.WithoutMessages.DROP or k == "librarian.question"})
    holds += [x for x in (sloppy, "latest is") if x.encode() in blob6]
    check(not lacks and not holds and len(spans6) > 10, "and that trace has the steps without the question, the messages or a problem's wording",
          f"lacks {lacks}, holds {holds}, {len(spans6)} spans, {len(blob6)} bytes")

    # ── 6. nothing of a trace goes to the model's provider ──────────────────────────────────────────────────────
    asked: list[tuple[str, dict]] = []

    class Provider(BaseHTTPRequestHandler):
        """Stands in for the model's provider: keeps what it is sent and refuses the key."""
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            asked.append((self.path, {k.lower(): v for k, v in self.headers.items()}))
            data = json.dumps({"type": "error", "error": {"type": "authentication_error", "message": "a stand-in"}}).encode()
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, fmt, *args):
            pass

    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=provider.serve_forever, daemon=True).start()
    del received[:]
    live = {"LIBRARIAN_MODEL": "anthropic:claude-haiku-5-5", "ANTHROPIC_API_KEY": "a-stand-in-key",
            "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{provider.server_address[1]}"}
    proc4, port4, first4, log4 = start(live | {"OTEL_EXPORTER_OTLP_ENDPOINT": there, "OTEL_BSP_SCHEDULE_DELAY": "300"})
    procs.append(proc4)
    try:
        status4 = post(port4, sloppy)[0]
    except urllib.error.HTTPError as e:
        status4 = e.code
    deadline = time.time() + 20
    while time.time() < deadline and b"librarian.question" not in b"".join(received):
        time.sleep(0.1)
    stop(proc4)
    provider.shutdown()
    to_provider = [h for path, h in asked if "/messages" in path]
    check(status4 == 429 and len(to_provider) >= 1 and "model=anthropic:claude-haiku-5-5" in first4,
          "with the live model's name and a stand-in provider, the service asks the provider (which refuses the key)", f"{status4} {len(asked)} {first4}")
    check(b"librarian.question" in b"".join(received) and b"chat" in b"".join(received), "traces were on for that question: its spans arrived")
    leaked = sorted({k for h in to_provider for k in h if k in ("traceparent", "tracestate", "baggage")})
    check(to_provider and not leaked, "and the provider was sent no trace id and no baggage with it", str(leaked))
    check(not any("a-stand-in-key" in b.decode("latin-1") for b in received), "nor is the provider's key in any span")
finally:
    for p in procs:
        if p.poll() is None:
            stop(p)
    sink.shutdown()

print(f"\n{len(FAILS)} FAIL(s)")
sys.exit(1 if FAILS else 0)
