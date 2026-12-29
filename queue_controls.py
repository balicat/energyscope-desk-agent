"""Queue control: several visitors at once, and which conversation a question belongs to (serve.py; 23 Dec 2026).
Free: frozen data, a scripted model that takes a set time, the service's own handler on a local port.

    LIBRARIAN_TODAY=$(python -c "import json;print(json.load(open('fixtures/series.json'))['as_of'])") python queue_controls.py

The Librarian answers one question at a time. Measured before this change: 20 visitors asking at once, 9 answered,
11 dropped by the page's proxy after 90 seconds without a byte, and their 11 questions still run afterwards. This
control asks the real handler over HTTP, as the page does (/ask/stream) and as a program does (/ask), and fails if

  - two questions are ever answered at the same time, or out of the order they came in;
  - a waiting visitor is not told the place in the line, or is left without a byte for long;
  - a question is run for a visitor who left while it waited, or the others are not moved up;
  - a full line does not turn a new question away at once, or the refusal costs the visitor a question;
  - anything leaves a place taken in the line (an error, a refusal, a visitor who left);
  - the log or a trace cannot tell which conversation a question belongs to, or holds the session id itself.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

SLOW = 0.5      # seconds the scripted model takes for one answer
TICK = 0.1      # seconds between two words to a waiting visitor

tmp = tempfile.mkdtemp()
os.environ.update({"LIBRARIAN_SOURCE": "fixture", "LIBRARIAN_LOG": os.path.join(tmp, "questions.jsonl"), "LIBRARIAN_LINE_TICK": str(TICK),
                   "LIBRARIAN_PER_HOUR": "100000", "LIBRARIAN_PER_DAY": "100000", "LIBRARIAN_PER_ADDRESS_PER_DAY": "100000",
                   "LIBRARIAN_USD_PER_DAY": "100000"})
for v in ("ANTHROPIC_API_KEY", "OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "LIBRARIAN_TRACE_CONTENT", "LIBRARIAN_MAX_AHEAD"):
    os.environ.pop(v, None)

import serve  # noqa: E402
from pydantic_ai.messages import ModelRequest, ModelResponse, ToolCallPart, ToolReturnPart  # noqa: E402
from pydantic_ai.models.function import AgentInfo, FunctionModel  # noqa: E402

from es_agent import scripted as SC  # noqa: E402
from es_agent import tracing  # noqa: E402
from es_agent.memory import Sessions  # noqa: E402
from es_agent.sources import FixtureSource  # noqa: E402

FIXTURE = os.environ.get("LIBRARIAN_FIXTURE", "fixtures/series.json")
os.environ.setdefault("LIBRARIAN_TODAY", FixtureSource(FIXTURE).as_of)
serve._source = FixtureSource(FIXTURE)
MOST_AHEAD = serve.MAX_AHEAD     # as the service has it when nothing sets it: read before this control changes it
FAILS: list[str] = []
STARTED: list[str] = []          # the questions the model was asked, in the order their runs began
RUNNING = {"now": 0, "most": 0}
count_lock = threading.Lock()
HOPELESS = "a question whose answer never passes"
UNSEEN = "leaves unseen during the answer"   # two tool calls: a write after the visitor has gone fails only at the second


def check(ok: bool, what: str, detail: str = "") -> None:
    print(("ok    " if ok else "FAIL  ") + what + ("" if ok or not detail else f": {detail[:400]}"))
    if not ok:
        FAILS.append(what)


def model_for(question: str):
    def fn(messages, info: AgentInfo) -> ModelResponse:
        parts = [p for m in messages if isinstance(m, ModelRequest) for p in m.parts]
        out_tool = info.output_tools[0].name
        returns = [p for p in parts if isinstance(p, ToolReturnPart) and p.tool_name != out_tool]
        if len(messages) == 1:
            with count_lock:
                STARTED.append(question)
                RUNNING["now"] += 1
                RUNNING["most"] = max(RUNNING["most"], RUNNING["now"])
            time.sleep(SLOW)                       # the model's own time, inside the run as a live model's is
            with count_lock:
                RUNNING["now"] -= 1
            if question == HOPELESS:
                return ModelResponse(parts=[ToolCallPart(out_tool, {"facts": [], "cites": ["nokey"], "summary": "Never.", "caveats": []})])
            return ModelResponse(parts=[ToolCallPart("get_change", {"series_id": "PET.RWTC.D", "lookback_days": 7})])
        if question == HOPELESS:
            return ModelResponse(parts=[ToolCallPart(out_tool, {"facts": [], "cites": ["nokey"], "summary": "Never.", "caveats": []})])
        if question == UNSEEN and len(returns) < 3:
            time.sleep(0.1)    # the visitor reads the first step and leaves; the next writes go to a closed connection
            return ModelResponse(parts=[ToolCallPart("get_change", {"series_id": "PET.RBRTE.D", "lookback_days": 7 + len(returns)})])
        return ModelResponse(parts=[ToolCallPart(out_tool, SC._answer(returns, question))])
    return FunctionModel(fn, model_name="slow")


serve._model_for = model_for
httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
PORT = httpd.server_address[1]


class Visitor(threading.Thread):
    """One visitor: asks, reads what comes, and may leave (close the connection) after `leave` seconds."""

    def __init__(self, question: str, session: str | None = None, stream: bool = True, leave: float | None = None):
        super().__init__(daemon=True)
        self.question, self.session, self.stream, self.leave = question, session, stream, leave
        self.events: list[tuple[str, dict, float]] = []
        self.status, self.body, self.done_at, self.left, self.began = None, None, None, False, time.time()
        self.start()

    def run(self):
        conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=60)
        doc = {"question": self.question} | ({"session": self.session} if self.session else {})
        began = time.time()

        def walk_away():
            """Close the connection as a browser tab that is closed does (http.client lets go of its socket once a
            response has begun, so the socket is kept here)."""
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()
            self.left = True

        try:
            conn.connect()
            sock = conn.sock
            conn.request("POST", "/ask/stream" if self.stream else "/ask", json.dumps(doc), {"Content-Type": "application/json"})
            if self.leave is not None and not self.stream:
                time.sleep(self.leave)
                return walk_away()
            resp = conn.getresponse()
            self.status = resp.status
            if not (resp.getheader("Content-Type") or "").startswith("text/event-stream"):
                self.body = json.loads(resp.read())
                self.done_at = time.time()
                return
            name = None
            while True:
                if self.leave is not None and time.time() - began >= self.leave:
                    return walk_away()
                line = resp.fp.readline()
                if not line:
                    break
                line = line.decode("utf-8").rstrip("\n")
                if line.startswith("event: "):
                    name = line[7:]
                elif line.startswith("data: ") and name:
                    self.events.append((name, json.loads(line[6:]), time.time()))
                    if name in ("answer", "error"):
                        self.body = self.events[-1][1]
                        self.done_at = time.time()
                        break
        except (OSError, ValueError, http.client.HTTPException):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def places(self) -> list[int]:
        return [d["ahead"] for n, d, _ in self.events if n == "queue"]

    def answered(self) -> bool:
        return self.status == 200 and isinstance(self.body, dict) and bool(self.body.get("id"))


def ask_all(specs: list[dict], gap: float = 0.06) -> list[Visitor]:
    """Visitors one shortly after another, so the order they came in is known; returns when all are through."""
    out = []
    for spec in specs:
        out.append(Visitor(**spec))
        time.sleep(gap)
    for v in out:
        v.join(timeout=60)
    return out


def settle() -> None:
    """Wait until the service is idle: nothing in the line, nothing running."""
    deadline = time.time() + 30
    while time.time() < deadline and (len(serve._line) or serve._run_lock.locked()):
        time.sleep(0.02)


def log_lines() -> list[dict]:
    return [json.loads(x) for x in open(os.environ["LIBRARIAN_LOG"], encoding="utf-8")]


def fresh() -> int:
    settle()
    del STARTED[:]
    RUNNING.update(now=0, most=0)
    return len(log_lines()) if os.path.exists(os.environ["LIBRARIAN_LOG"]) else 0


# ── 1. one visitor alone: as before ─────────────────────────────────────────────────────────────────────────────
n0 = fresh()
alone = ask_all([{"question": "visitor alone"}])[0]
direct = serve.answer("visitor alone", None)
VOLATILE = ("id", "seconds", "excel_file", "deeper")
steady = lambda out: json.dumps({k: v for k, v in out.items() if k not in VOLATILE}, sort_keys=True)  # noqa: E731
check(alone.answered() and alone.places() == [] and [n for n, _, _ in alone.events] == ["tool", "answer"],
      "one visitor alone is answered as before, with no word of a line", str([n for n, _, _ in alone.events]))
check(steady(alone.body) == steady(direct), "and the answer is the one serve.answer gives")
import base64  # noqa: E402
import io  # noqa: E402
import re  # noqa: E402
import zipfile  # noqa: E402


def asked_in(out) -> str | None:
    """The question on the Read me tab of the workbook an answer carries: the tab is the last worksheet, the
    question the text under its line "The question". None when there is no workbook or no such line."""
    try:
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(out["excel_file"]["xlsx"]))) as z:
            sheets = [n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
            texts = re.findall(r'<t xml:space="preserve">(.*?)</t>', z.read(max(sheets, key=lambda n: int(re.search(r"\d+", n)[0]))).decode("utf-8"))
        return texts[texts.index("The question") + 1]
    except (KeyError, TypeError, ValueError, IndexError):
        return None


check(asked_in(alone.body) == "visitor alone" and asked_in(direct) == "visitor alone",
      "the workbook a visitor is sent holds the question that was asked, on its Read me tab", f"{asked_in(alone.body)!r} {asked_in(direct)!r}")
line = log_lines()[n0]
check(set(line) == {"at", "status", "question", "detail", "answer"}, "its log line has no new key (no conversation was sent, nobody was ahead)", str(sorted(line)))

# ── 2. five at once over the page's route ───────────────────────────────────────────────────────────────────────
n0 = fresh()
five = ask_all([{"question": f"visitor {i}"} for i in range(5)])
check(all(v.answered() for v in five), "five visitors at once are all answered", str([v.status for v in five]))
check([asked_in(v.body) for v in five] == [f"visitor {i}" for i in range(5)], "and each one's workbook holds their own question, not a neighbour's",
      str([asked_in(v.body) for v in five]))
check(STARTED == [f"visitor {i}" for i in range(5)] and RUNNING["most"] == 1,
      "one at a time, in the order they came", f"{STARTED} most at once {RUNNING['most']}")
check([v.places()[:1] for v in five] == [[], [1], [2], [3], [4]], "each waiting visitor is told at once how many are ahead",
      str([v.places()[:1] for v in five]))
check(all(v.places() == sorted(v.places(), reverse=True) and v.places()[-1] == 0 for v in five[1:]),
      "the place only goes down, and ends at 0 when the turn has come", str([v.places() for v in five[1:]]))
last = five[4]
times = [t for n, _, t in last.events if n == "queue"]
gaps = [b - a for a, b in zip(times, times[1:])]
check(len(times) >= 8 and max(gaps) < 10 * TICK, "a waiting visitor hears from the service again and again (the connection is kept alive)",
      f"{len(times)} words, longest silence {max(gaps):.2f} s")
kinds = [n for n, _, _ in last.events]
check(kinds.index("tool") > max(i for i, n in enumerate(kinds) if n == "queue") and kinds[-1] == "answer",
      "the steps of an answer come after the wait, never during it", str(kinds))
lines = log_lines()[n0:]
check([ln.get("waited", {}).get("ahead") for ln in lines] == [None, 1, 2, 3, 4] and all(ln["waited"]["seconds"] > 0 for ln in lines[1:]),
      "the log says how many were ahead and how long each waited", str([ln.get("waited") for ln in lines]))
check(all(ln["status"] == 200 for ln in lines) and not serve._line, "and the line is empty afterwards", str(len(serve._line)))

# ── 3. a visitor who leaves while waiting (the page's route) ─────────────────────────────────────────────────────
n0 = fresh()
a, b, c = ask_all([{"question": "stays first"}, {"question": "leaves the page", "leave": 0.2, "session": "session-of-the-one-who-left"}, {"question": "stays last"}])
settle()
lines = log_lines()[n0:]
gone = [ln for ln in lines if ln["question"] == "leaves the page"]
check(a.answered() and c.answered() and b.left, "the two who stay are answered", str([a.status, c.status]))
check("leaves the page" not in STARTED and STARTED == ["stays first", "stays last"], "the question of the one who left is never run", str(STARTED))
check(len(gone) == 1 and gone[0]["status"] == 499 and "left the line" in (gone[0]["detail"] or "") and gone[0].get("waited", {}).get("ahead") == 1
      and gone[0].get("conversation") == serve.conversation_mark("session-of-the-one-who-left") and "turn" not in gone[0],
      "the log says that it left, how long it had waited, and which conversation it was", json.dumps(gone)[:300])
check(c.places()[0] == 2 and 1 in c.places(), "the one behind moves up", str(c.places()))

# ── 4. a program that leaves while waiting (/ask: it can be told nothing, and is still found out) ────────────────
n0 = fresh()
a, b, c = ask_all([{"question": "program stays first", "stream": False}, {"question": "program leaves", "stream": False, "leave": 0.2},
                   {"question": "program stays last", "stream": False}])
settle()
lines = log_lines()[n0:]
check(a.answered() and c.answered() and STARTED == ["program stays first", "program stays last"],
      "asked by /ask: the two who stay are answered in turn, the one who left is not run", str(STARTED))
check([ln["status"] for ln in lines if ln["question"] == "program leaves"] == [499], "and the log says that it left")

# ── 5. a full line turns a new question away at once ────────────────────────────────────────────────────────────
n0 = fresh()
serve.MAX_AHEAD = 2
asked_before = serve._day["count"]
by_address = sum(len(q) for q in serve._by_address.values())
six = ask_all([{"question": f"crowd {i}", "session": f"crowd-session-{i}"} for i in range(6)])
serve.MAX_AHEAD = MOST_AHEAD
settle()
taken, turned = six[:3], six[3:]
check(all(v.answered() for v in taken) and STARTED == ["crowd 0", "crowd 1", "crowd 2"], "with room for two ahead, the first three are answered", str(STARTED))
check(all(v.status == 429 and v.body.get("busy") is True and v.body.get("ahead") == 3 and "busy" in v.body.get("error", "")
          and "try again in a minute" in v.body.get("error", "") for v in turned),
      "the rest are told at once that the Librarian is busy, and how many are ahead", str([(v.status, v.body) for v in turned])[:300])
check(all(v.done_at is not None and v.done_at - v.began < SLOW for v in turned) and all(not v.events for v in turned),
      "at once (sooner than one answer takes), as a plain answer, before any stream is opened",
      str([round(v.done_at - v.began, 2) if v.done_at else None for v in turned]))
check(serve._day["count"] - asked_before == 3 and sum(len(q) for q in serve._by_address.values()) - by_address == 3,
      "a question turned away for a full line is not counted against the visitor or the day", f"{serve._day['count'] - asked_before}")
lines = log_lines()[n0:]
busy = [ln for ln in lines if ln["status"] == 429]
check(len(busy) == 3 and all(ln["detail"] is None and "busy" in ln["answer"] and ln.get("conversation") == serve.conversation_mark(f"crowd-session-{3 + i}")
                             for i, ln in enumerate(busy)),
      "the log has them as turned away (a limit, not an error), each with its conversation", json.dumps(busy)[:300])
check(MOST_AHEAD == 8 and serve.MAX_AHEAD == 8 and float(os.environ["LIBRARIAN_LINE_TICK"]) == TICK and serve.LINE_TICK == TICK,
      "eight ahead is the most by default; the tick is read from the environment", f"{MOST_AHEAD} {serve.LINE_TICK}")

# ── 6. nothing leaves a place taken ─────────────────────────────────────────────────────────────────────────────
n0 = fresh()
bad, good = ask_all([{"question": HOPELESS}, {"question": "after the error"}])
settle()
check(bad.status == 200 and bad.body.get("error") and good.answered() and not serve._line,
      "a question that ends in an error gives up its place: the next one is answered", f"{bad.body} {good.status}")
lines = log_lines()[n0:]
check([ln["status"] for ln in lines] == [424, 200], "and the log has the error and the answer", str([ln["status"] for ln in lines]))
serve.PER_ADDRESS_PER_HOUR, kept = 0, serve.PER_ADDRESS_PER_HOUR
limited = ask_all([{"question": "over the hourly limit"}])[0]
serve.PER_ADDRESS_PER_HOUR = kept
check(limited.status == 429 and "busy" not in limited.body and not serve._line, "a question over a limit gives up its place too", str(limited.body))

# ── 7. which conversation ───────────────────────────────────────────────────────────────────────────────────────
n0 = fresh()
S1, S2 = "aaaaaaaaaaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbbbbbbbbbb"
first = ask_all([{"question": "first of one conversation", "session": S1}])[0]
second = ask_all([{"question": "second of the same", "session": S1}])[0]
other = ask_all([{"question": "another conversation", "session": S2}])[0]
none = ask_all([{"question": "no conversation"}])[0]
lines = log_lines()[n0:]
marks = [ln.get("conversation") for ln in lines]
check(marks[0] == marks[1] and marks[0] and marks[2] and marks[2] != marks[0] and marks[3] is None and [ln.get("turn") for ln in lines] == [1, 2, 1, None],
      "the log puts the questions of one conversation together, in order, and tells conversations apart", str([(ln.get("conversation"), ln.get("turn")) for ln in lines]))
import hashlib  # noqa: E402

plain = {hashlib.sha256(x).hexdigest()[:12] for x in (S1.encode(), b"librarian conversation " + S1.encode())} | {hashlib.blake2b(S1.encode(), digest_size=6).hexdigest()}
key_before = serve._MARK_KEY
serve._MARK_KEY = b"another key, as after a restart"
other_key = serve.conversation_mark(S1)
serve._MARK_KEY = key_before
check(len(marks[0]) == 12 and all(ch in "0123456789abcdef" for ch in marks[0]) and marks[0] == serve.conversation_mark(S1)
      and marks[0] not in plain and other_key != marks[0] and len(key_before) == 16,
      "by a short mark made from the session id with a key of the service's own: a plain hash of the id does not give it")
import subprocess  # noqa: E402

keys = [subprocess.run([sys.executable, "-c", "import serve; print(serve._MARK_KEY.hex())"], capture_output=True, text=True,
                       env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1")).stdout.strip() for _ in range(2)]
check(all(len(k) == 32 for k in keys) and len({*keys, key_before.hex()}) == 3,
      "the key is made anew by each process: marks cannot be compared across a restart, or worked out from the code", str(keys)[:80])
logged = open(os.environ["LIBRARIAN_LOG"], encoding="utf-8").read()
check(S1 not in logged and S2 not in logged and "session-of-the-one-who-left" not in logged and "crowd-session-" not in logged,
      "the session id itself is nowhere in the log (it is the key to the remembered turns)")
check([first.body.get("follow_up"), second.body.get("follow_up"), other.body.get("follow_up")] == [False, True, False]
      and "conversation" not in first.body and "turn" not in first.body,
      "the answer sent to the visitor is as before: follow_up, and no mark")
s = Sessions()
check([s.next_turn("x"), s.next_turn("x"), s.next_turn("y"), s.next_turn(None), s.next_turn("x")] == [1, 2, 1, None, 3],
      "a question's number is counted when it is asked, for each conversation")
s._seen["x"] -= 3600
check(s.next_turn("x") == 1, "and forgotten with the conversation")

# ── 8. the trace ────────────────────────────────────────────────────────────────────────────────────────────────
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402

fresh()
mem = InMemorySpanExporter()
tracing.setup(mem)
serve._source = tracing.watch(FixtureSource(FIXTURE))
S3 = "cccccccccccccccccccccccc"
ask_all([{"question": "traced first", "session": S3}])
ask_all([{"question": "traced runs"}, {"question": "traced waits", "session": S3}])
settle()
tops = {dict(sp.attributes).get("librarian.question"): dict(sp.attributes) for sp in mem.get_finished_spans() if sp.name == "librarian.question"}
blob = json.dumps([[sp.name, {k: (list(v) if isinstance(v, tuple) else v) for k, v in dict(sp.attributes).items()}] for sp in mem.get_finished_spans()], default=str)
tracing.shutdown()
serve._source = FixtureSource(FIXTURE)
m3 = serve.conversation_mark(S3)
t1, t2, t3 = tops.get("traced first", {}), tops.get("traced waits", {}), tops.get("traced runs", {})
check(t1.get("librarian.conversation") == m3 and t1.get("session.id") == m3 and t2.get("librarian.conversation") == m3
      and "librarian.conversation" not in t3 and "session.id" not in t3,
      "a trace's top span carries the conversation's mark, also under the name trace viewers group by", str([t1.get("session.id"), t2.get("session.id"), t3.get("session.id")]))
check([t1.get("librarian.turn"), t2.get("librarian.turn"), t3.get("librarian.turn")] == [1, 2, None]
      and [t1.get("librarian.follow_up"), t2.get("librarian.follow_up"), t3.get("librarian.follow_up")] == [False, True, False],
      "with the question's number, and follow_up as the answer has it (false for the first question of a conversation)",
      str([(t.get("librarian.turn"), t.get("librarian.follow_up")) for t in (t1, t2, t3)]))
check(t2.get("librarian.ahead") == 1 and t2.get("librarian.waited_seconds", 0) > 0 and "librarian.ahead" not in t1,
      "and how many were ahead and how long it waited, when it waited", str({k: v for k, v in t2.items() if "ahead" in k or "waited" in k}))
check(S3 not in blob, "the session id itself is in no span")

# ── 9. a visitor who leaves while the answer is written (idea 493, 29 Dec 2026) ──────────────────────────────────
# Once its turn has come the answer is made, paid for and logged whether or not anybody is there. The log notes when
# nobody was, so the case can be counted before an answer is made to outlive its connection. What is sent is unchanged.
n0 = fresh()
w = ask_all([{"question": "leaves during the answer", "leave": SLOW / 2}])[0]
settle()
p = ask_all([{"question": "program leaves during the answer", "stream": False, "leave": SLOW / 2}])[0]
settle()
stay = ask_all([{"question": "stays to the end"}])[0]
settle()
lines = {ln["question"]: ln for ln in log_lines()[n0:]}
for who, v in (("leaves during the answer", w), ("program leaves during the answer", p)):
    ln = lines.get(who, {})
    gone_at = (ln.get("undelivered") or {}).get("gone_after_seconds")
    check(v.left and who in STARTED and ln.get("status") == 200 and isinstance(ln.get("answer"), dict) and ln["answer"].get("id")
          and isinstance(gone_at, (int, float)) and 0 < gone_at < 30 and set(ln["undelivered"]) == {"gone_after_seconds"},
          f"{'a visitor' if v.stream else 'a program'} that leaves while its answer is written: the answer is made and logged, "
          "and the log says it went to nobody, and when the visitor was found gone", json.dumps(ln)[:300])
# the failed write alone (the tester's (c), 29 Dec 2026): with the closed connection not seen by _gone, the write
# that fails is what notes it
n1 = fresh()
seen_gone = serve.Handler._gone
serve.Handler._gone = lambda self: False
try:
    blind = ask_all([{"question": UNSEEN, "leave": SLOW / 2}])[0]
    settle()
finally:
    serve.Handler._gone = seen_gone
blind_line = next((ln for ln in log_lines()[n1:] if ln["question"] == UNSEEN), {})
check(blind.left and blind_line.get("status") == 200 and isinstance(blind_line.get("undelivered"), dict),
      "with the closed connection not seen before the last send, the write that fails notes it", json.dumps(blind_line)[:300])
check(stay.answered() and "undelivered" not in lines.get("stays to the end", {"undelivered": 1}),
      "a visitor who stays to the end has no such note", json.dumps(lines.get("stays to the end"))[:200])
check(not any("undelivered" in ln for ln in log_lines() if ln["status"] in (499, 429) or ln["question"] in ("visitor alone",)),
      "nor a question that left the line before its turn (499) or was turned away")

httpd.shutdown()
print(f"\n{len(FAILS)} FAIL(s)")
sys.exit(1 if FAILS else 0)
