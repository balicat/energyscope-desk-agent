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
    draft, or does not write it to its log.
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


def ask():
    """serve.answer on a fresh copy of the frozen data, as the handler calls it: (what the visitor is sent, what
    the log is handed, the source)."""
    serve._source = tracing.watch(FixtureSource(FIXTURE))
    private: dict = {}
    t0 = time.time()
    out = serve.answer(QUESTION, None, private=private)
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

# ── 5. the service itself, started as the public site starts it ─────────────────────────────────────────────────
# Sections 1 to 4 call serve.answer. What joins it to the world is not in them: main() turning tracing on, the
# handler handing the log what it keeps, the exporter sending to the collector it was given.
import urllib.request  # noqa: E402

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
    env = {k: v for k, v in os.environ.items() if not k.startswith(("OTEL_", "LIBRARIAN_")) and k != "ANTHROPIC_API_KEY"}
    env |= {"LIBRARIAN_SOURCE": "fixture", "LIBRARIAN_FIXTURE": FIXTURE, "LIBRARIAN_HOST": "127.0.0.1", "LIBRARIAN_PORT": str(port),
            "LIBRARIAN_LOG": log, "LIBRARIAN_TODAY": os.environ["LIBRARIAN_TODAY"], "PYTHONUNBUFFERED": "1",
            "PYTHONDONTWRITEBYTECODE": "1"} | env_more
    proc = subprocess.Popen([sys.executable, "serve.py"], env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    first = proc.stdout.readline().strip()
    return proc, port, first, log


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
    deadline = time.time() + 15
    while time.time() < deadline and not any(b"librarian.sent_back" in b for b in received):
        time.sleep(0.2)
    blob5 = b"".join(received)
    check(all(x in blob5 for x in (b"librarian.question", b"librarian.check", b"librarian.sent_back", b"librarian.verify", b"execute_tool", b"data.")),
          "the collector it was given receives the question's spans", f"{len(received)} posts, {len(blob5)} bytes")
    check(sloppy.encode() in blob5, "with the texts, among them the question")
    n_with = len(received)
    proc2, port2, first2, log2 = start({})
    procs.append(proc2)
    check("traces=off" in first2, "started with no collector named, the service says its traces are off", first2)
    status2, body2 = post(port2, sloppy)
    check(status2 == 200 and steady(body2) == steady(body), "and gives the same answer",
          str([k for k in body if k not in VOLATILE and json.dumps(body[k], sort_keys=True) != json.dumps(body2.get(k), sort_keys=True)]))
    line2 = [json.loads(x) for x in open(log2, encoding="utf-8")][-1]
    check(line2.get("sent_back") == kept, "and keeps the same send-backs in its log: the log does not need tracing")
    time.sleep(1.0)
    check(len(received) == n_with, "and sends the collector nothing", f"{len(received) - n_with} more posts")
finally:
    for p in procs:
        p.terminate()
    for p in procs:
        try:
            p.wait(timeout=20)
        except subprocess.TimeoutExpired:
            p.kill()
    sink.shutdown()

print(f"\n{len(FAILS)} FAIL(s)")
sys.exit(1 if FAILS else 0)
