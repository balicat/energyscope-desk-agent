"""HTTP front for the desk agent: one question in, one sourced answer out.

    python serve.py                         # offline: scripted model, knows only the eval questions
    LIBRARIAN_MODEL=anthropic:claude-haiku-5-5 python serve.py

POST /ask         {"question": "...", "session": "..."} -> the typed answer (summary, facts, spreads,
                  readings, caveats), the tool trail, and the result of the live check.
POST /ask/stream  the same, as server-sent events: one `tool` event as each tool starts, then `answer`.
GET  /stats       public counts: answers given, how many failed the live check, median seconds.
GET  /health      model, limits and today's count.

Standard library only for the server. Limits, because the page is public and each question costs
money: question length, questions per address per hour, questions per day, dollars per day, model
requests per question, one run at a time. The API key is read from a file, never from the request.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import select
import socket
import statistics
import sys
import threading
import time
import urllib.request
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pydantic_ai import capture_run_messages
from pydantic_ai.exceptions import ModelAPIError, UnexpectedModelBehavior, UsageLimitExceeded
from pydantic_ai.usage import UsageLimits

from es_agent.agent import MODEL_REQUESTS_PER_QUESTION, Deps, agent, tables_only
from es_agent.trail import build as build_trail
from es_agent.charts import charts_for
from es_agent.memory import Sessions, with_context
from es_agent.scripted import is_rejection, scripted
from es_agent.sources import FixtureSource, FlightSource, ParquetLakeSource
from es_agent.verify import verify
from es_agent import excel
from es_agent import tracing
from es_agent.leads import deeper

TOOL_NAMES = frozenset(agent._function_toolset.tools)   # the tools the agent has; any other name is the model's text


def public_reason(detail) -> str:
    """What a visitor is told when an answer has no summary: the run used up its model requests, or no summary
    passed the checks. A fixed phrase either way; the detail stays in the log."""
    return ("The question needed more steps than one answer is allowed." if str(detail or "").startswith("UsageLimitExceeded")
            else "No summary passed every check.")


def _safe_reason(e: BaseException, cap: int = 300) -> str:
    """An exception for the question log. A quoted name that is not one of the agent's tools is replaced: a tool the
    model made up ("Tool 'Brent_will_hit_200' exceeded max retries") would carry its words into a log a model reads
    (ops/review_log.py; the adversary's L4, 24 Nov 2026)."""
    text = re.sub(r"'([^']{1,300})'", lambda m: m[0] if m[1] in TOOL_NAMES else "'an unknown tool'", str(e))
    return f"{type(e).__name__}: {text}"[:cap]
MODEL = os.environ.get("LIBRARIAN_MODEL", "scripted")
KEY_FILE = os.environ.get("LIBRARIAN_KEY_FILE", "/opt/energyscope/.anthropic_api_key")
LAKE = os.environ.get("LIBRARIAN_LAKE", "/opt/energyscope/data")
SOURCE_KIND = os.environ.get("LIBRARIAN_SOURCE", "lake")
HOST = os.environ.get("LIBRARIAN_HOST", "127.0.0.1")
PORT = int(os.environ.get("LIBRARIAN_PORT", "8790"))
ORIGINS = set(os.environ.get("LIBRARIAN_ORIGINS", "https://thelibrarian.energy").split(","))
LOG = os.environ.get("LIBRARIAN_LOG", "questions.jsonl")
TRUST_PROXY = os.environ.get("LIBRARIAN_TRUST_PROXY", "0") == "1"  # read X-Forwarded-For only behind our own proxy

MAX_CHARS = 300
PER_ADDRESS_PER_HOUR = int(os.environ.get("LIBRARIAN_PER_HOUR", "6"))
PER_ADDRESS_PER_DAY = int(os.environ.get("LIBRARIAN_PER_ADDRESS_PER_DAY", "20"))  # one address cannot spend the day
PER_DAY = int(os.environ.get("LIBRARIAN_PER_DAY", "200"))
NTFY = os.environ.get("LIBRARIAN_NTFY", "")  # where to say that half, then nine tenths, of the day is spent
ALERT_AT = (50, 90)
USD_PER_DAY = float(os.environ.get("LIBRARIAN_USD_PER_DAY", "2"))

_run_lock = threading.Lock()  # one question at a time: the lake reads and the spend stay predictable

# The line (23 Dec 2026). Questions are answered one at a time; the others wait their turn here, in the order they
# came. Measured before this: 20 visitors asking at once, 9 answered, 11 dropped by the page's proxy after 90
# seconds without a byte, and their 11 questions still run afterwards, for nobody. Now a waiting visitor is told the
# place, by an event that also keeps the connection alive; a visitor who has left is taken out of the line and the
# question is not run; and a new question is turned away at once when the line is too long.
MAX_AHEAD = int(os.environ.get("LIBRARIAN_MAX_AHEAD", "8"))      # questions ahead of a new one, at most
LINE_TICK = float(os.environ.get("LIBRARIAN_LINE_TICK", "5"))    # seconds between two words to a waiting visitor
_line: deque = deque()               # one entry for each question taken, in order; the first is being answered
_line_moved = threading.Condition()
_state_lock = threading.Lock()
_by_address: dict[str, deque[float]] = defaultdict(deque)
FEEDBACK_LOG = os.environ.get("LIBRARIAN_FEEDBACK_LOG", os.path.join(os.path.dirname(LOG) or ".", "feedback.jsonl"))
FEEDBACK_PER_HOUR = 20
_issued: deque[str] = deque(maxlen=5000)  # ids of answers given; feedback is accepted only against one of these
_feedback_by_address: dict[str, deque[float]] = defaultdict(deque)

# How a question came, and who asked it when it was one of us (26 Dec 2026). The log could not tell a visitor's
# question from our own checks: of 108 questions in three days, 85 came straight at the address, as our checks do,
# and nothing said so. A caller may now say both, and each is kept only when it is one of these words: nothing a
# caller writes freely reaches the log by this road.
HOW = ("typed", "example", "group", "topical", "follow-up")     # as the page names a question's road (its `track`)
OURS = ("owner", "builder", "tester", "adviser", "openbb", "jobs", "videomaker", "odbc")   # the sessions that check it

# "I want this" (26 Dec 2026): a visitor's vote for a question the page lists and The Librarian cannot answer yet.
# The page sends the row's CODE, twelve characters of 0-9 and a-f (the start of the SHA-256 of the row's question,
# written into the page when it is built), never a text: a vote can put no word of a caller's into the record. Kept:
# the time, the code, and `by` when one of us says so. Not kept: the address, which is held in memory only, for the
# two limits (so many votes an hour from one address; one vote a row a day from one address, a second one being
# answered "ok" and not written).
WANTS_LOG = os.environ.get("LIBRARIAN_WANTS_LOG", os.path.join(os.path.dirname(LOG) or ".", "wants.jsonl"))
WANTS_PER_HOUR = int(os.environ.get("LIBRARIAN_WANTS_PER_HOUR", "40"))
WANTS_PER_DAY = int(os.environ.get("LIBRARIAN_WANTS_PER_DAY", "2000"))     # lines written in a day, from everybody
_ROW = re.compile(r"[0-9a-f]{12}")
_wants_by_address: dict[str, deque[float]] = defaultdict(deque)
_wanted: dict[str, set[str]] = defaultdict(set)          # address -> the rows it voted for today
_wants_day = {"date": dt.date.today(), "count": 0}


def one_of(value, allowed: tuple[str, ...]) -> str | None:
    """`value` when it is exactly one of the allowed words, else nothing."""
    return value if isinstance(value, str) and value in allowed else None
_day = {"date": dt.date.today(), "count": 0, "usd": 0.0}
_by_address_day: dict[str, int] = defaultdict(int)
_alerted: set[int] = set()
_checks = {"answers": 0, "failed": 0, "since": dt.date.today().isoformat()}
_seconds: deque[float] = deque(maxlen=200)
_sessions = Sessions()
_source = None


def _load_counts() -> None:
    """Carry the public counts across restarts: they are rebuilt from the question log."""
    try:
        with open(LOG, encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
    except (OSError, ValueError):
        return
    # The day's limits survive a restart too: a release must not hand out a fresh daily budget.
    today = [r for r in rows if str(r.get("at", ""))[:10] == dt.date.today().isoformat() and r.get("status") != 429]
    _day.update(date=dt.date.today(), count=len(today),
                usd=sum(float(r["answer"].get("usd") or 0) for r in today if isinstance(r.get("answer"), dict)))
    _alerted.update(m for m in ALERT_AT if _spent_pct() >= m)  # a restart does not repeat an alert already sent
    _issued.extend(r["answer"]["id"] for r in rows if isinstance(r.get("answer"), dict) and r["answer"].get("id"))
    answered = [r for r in rows if r.get("status") == 200 and isinstance(r.get("answer"), dict) and "checked" in r["answer"]]
    if answered:
        _checks.update(answers=len(answered), failed=sum(not r["answer"]["checked"] for r in answered), since=answered[0]["at"][:10])
        _seconds.extend(r["answer"].get("seconds", 0) for r in answered[-200:])


class Refused(Exception):
    def __init__(self, status: int, message: str):
        self.status, self.message = status, message


class Busy(Refused):
    """Turned away because the line is too long. Says how many were ahead."""
    def __init__(self, ahead: int):
        super().__init__(429, f"The Librarian is busy: {ahead} questions are ahead of yours. Please try again in a minute.")
        self.ahead = ahead


class Left(Exception):
    """The visitor closed the connection while the question waited its turn: it is not run."""


_MARK_KEY = secrets.token_bytes(16)   # made at the start, kept in memory only: see conversation_mark


def conversation_mark(session: str | None) -> str | None:
    """A short mark for a conversation, the same for every question in it: what the question log and a trace keep
    in place of the session id. The id is the key to the remembered turns (whoever sends it is handed them as
    context), so it is never written down. The mark is a keyed hash of it, and the key lives only in this
    process: nobody who reads the log can try ids until one gives the mark, however short an id a program chose.
    After a restart a conversation would get another mark; its remembered turns are gone then too."""
    return hashlib.blake2b(session.encode("utf-8"), key=_MARK_KEY, digest_size=6).hexdigest() if session else None


def _join_line() -> object:
    """A place at the end of the line, or Busy when more than MAX_AHEAD questions would be ahead."""
    with _line_moved:
        ahead = len(_line)
        if ahead > MAX_AHEAD:
            raise Busy(ahead)
        place = object()
        _line.append(place)
        return place


def _leave_line(place) -> None:
    with _line_moved:
        try:
            _line.remove(place)
        except ValueError:
            pass   # it had left already
        _line_moved.notify_all()


def _wait_turn(place, tell, gone) -> tuple[bool, int, float]:
    """Wait until `place` is first in the line: (did its turn come, how many were ahead when it came in, seconds
    waited).

    While it waits, `tell(ahead)` is called when its place changes and at least every LINE_TICK seconds; it returns
    False when the visitor can no longer be written to. `gone()` says whether the visitor has closed the
    connection. In either case the place is given up and False is returned: the question is not to be run.
    Neither is called with the line's lock held: a visitor on a slow connection must not hold up the others."""
    t0, first, told, last = time.time(), None, 0.0, None
    while True:
        with _line_moved:
            ahead = _line.index(place)
            if first is None:
                first = ahead
            if ahead and ahead == last and time.time() - told < LINE_TICK:
                _line_moved.wait(timeout=max(0.02, LINE_TICK - (time.time() - told)))
                ahead = _line.index(place)
        if ahead == 0:
            return True, first, time.time() - t0
        if ahead != last or time.time() - told >= LINE_TICK:
            last, told = ahead, time.time()
            if not tell(ahead) or gone():
                _leave_line(place)
                return False, first, time.time() - t0


def _spent_pct() -> float:
    return max(_day["count"] / PER_DAY, _day["usd"] / USD_PER_DAY) * 100


def _roll_day() -> None:
    if _day["date"] != dt.date.today():
        _day.update(date=dt.date.today(), count=0, usd=0.0)
        _by_address_day.clear()
        _alerted.clear()


def _alert_if_due() -> None:
    """Tell the owner when the day's budget is half gone and again at nine tenths, once each."""
    for mark in ALERT_AT:
        if _spent_pct() >= mark and mark not in _alerted:
            _alerted.add(mark)
            text = (f"The Librarian: {mark}% of today's budget used "
                    f"({_day['count']} of {PER_DAY} questions, ${_day['usd']:.2f} of ${USD_PER_DAY:.2f}).")
            if NTFY:
                def send(body: str = text) -> None:
                    try:
                        urllib.request.urlopen(urllib.request.Request(NTFY, data=body.encode(), headers={"Title": "The Librarian"}), timeout=10)
                    except OSError:
                        pass
                threading.Thread(target=send, daemon=True).start()


def _admit(address: str) -> None:
    """Count the question against the limits, or refuse it."""
    now = time.time()
    with _state_lock:
        _roll_day()
        if _day["count"] >= PER_DAY or _day["usd"] >= USD_PER_DAY:
            raise Refused(429, "The Librarian has answered its limit of questions for today. Come back tomorrow.")
        q = _by_address[address]
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= PER_ADDRESS_PER_HOUR:
            raise Refused(429, f"Limit of {PER_ADDRESS_PER_HOUR} questions an hour reached. Try again later.")
        if _by_address_day[address] >= PER_ADDRESS_PER_DAY:
            raise Refused(429, f"Limit of {PER_ADDRESS_PER_DAY} questions a day from one address reached. Come back tomorrow.")
        q.append(now)
        _by_address_day[address] += 1
        _day["count"] += 1
        _alert_if_due()


def _model_for(question: str):
    if MODEL != "scripted":
        return MODEL
    from run_evals import PLANS  # offline mode can only replay the eval questions

    if question not in PLANS:
        raise Refused(400, "Offline mode: only the evaluation questions can be answered.")
    return scripted(*PLANS[question])


def _cost(usage, messages) -> float:
    """Dollars spent on a run. A finished run carries its cost; a run that failed does not, and it is
    the dearest kind (every retry is a model request), so it is summed from the responses received."""
    if usage is not None and getattr(usage, "cost", None):
        return float(usage.cost)
    total = 0.0
    for m in messages:
        try:
            total += float(m.cost().total_price)
        except Exception:
            pass  # a request, or a response the price table does not know
    return total


def answer(question: str, session: str | None = None, emit=lambda tool, args: None, private: dict | None = None) -> dict:
    """One question, answered: what the visitor is sent.

    `private`, when a dict is given, receives what the question log keeps and the visitor is NOT sent: under
    `sent_back` every draft the output check refused in this run, each with its problems and the summary it
    refused (text nothing has checked). It is filled as the run goes, so it is there when the run ends in an error.
    Under `left_out` the caveats of the model's own that the answer does not show, each with why (a repeat of one
    code writes, or more than the two an answer shows): kept so that what the cap cuts can be read.

    With tracing on (es_agent/tracing.py) the whole of it is one span; with tracing off this is a plain call."""
    # The conversation's mark, also as `session.id`: the name by which trace viewers put the questions of one
    # conversation together. (Until 23 Dec 2026 this span said `librarian.follow_up` = "a session id was sent",
    # which is true of every question from the page; it now says what the answer says: earlier turns were used.)
    mark = conversation_mark(session)
    with tracing.span("librarian.question", **({"librarian.conversation": mark, "session.id": mark} if mark else {}),
                      **({"librarian.question": question[:MAX_CHARS]} if tracing.content() else {})) as s:
        waited = (private or {}).get("waited") or {}
        tracing.note(s, **{"librarian.ahead": waited.get("ahead"), "librarian.waited_seconds": waited.get("seconds")})
        out = _answer(question, session, emit, private)
        tracing.note(s, **{"librarian.follow_up": out.get("follow_up"), "librarian.turn": (private or {}).get("turn")})
        tracing.note(s, **{"librarian.id": out.get("id"), "librarian.checked": out.get("checked"),
                           "librarian.sent_back": out.get("retries"), "librarian.tool_calls": len(out.get("trail") or []),
                           "librarian.degraded": out.get("degraded"), "librarian.seconds": out.get("seconds"),
                           "librarian.usd": out.get("usd"), "librarian.tokens": out.get("tokens"),
                           "librarian.model": out.get("model")})
        return out


def _answer(question: str, session: str | None, emit, private: dict | None) -> dict:
    t0 = time.time()
    model = _model_for(question)
    with _state_lock:
        turns = _sessions.get(session)
        turn = _sessions.next_turn(session)   # counted when asked: a question that ends in an error has its number too
    deps = Deps(source=_source, emit=emit)
    if private is not None:
        private["sent_back"] = deps.sent_back   # the same list: filled as the run goes
        private["left_out"] = deps.left_out     # caveats of the model's the answer does not show, of the draft that passed
        private["conversation"], private["turn"] = conversation_mark(session), turn
    degraded = None
    with _run_lock, capture_run_messages() as messages:
        try:
            result = agent.run_sync(
                with_context(question, turns),
                model=model,
                deps=deps,
                usage_limits=UsageLimits(request_limit=MODEL_REQUESTS_PER_QUESTION),
            )
            output, usage = result.output, result.usage
            messages = result.all_messages()
        except (UnexpectedModelBehavior, UsageLimitExceeded) as e:
            # Every attempt at a summary failed a check, or the request budget ran out. The numbers the
            # tools returned were computed by code and can still be shown; the sentences cannot.
            if not (deps.ledger or deps.spreads or deps.readings):
                with _state_lock:  # nothing to show, but the requests were paid for: book them
                    _roll_day()
                    _day["usd"] += _cost(None, messages)
                    _alert_if_due()
                raise
            degraded = _safe_reason(e)
            output, usage = tables_only(deps, out_of_steps=isinstance(e, UsageLimitExceeded)), None
    parts = [p for m in messages for p in m.parts]
    # Each call with the arguments its tool validated (es_agent/trail.py), never as the model wrote them: a sentence
    # in a search, a series id or any free-text argument does not reach the API, the log or the page.
    trail = build_trail(parts, deps.calls, TOOL_NAMES)
    out = output.model_dump(mode="json")
    # Live check: rebuild every number from the data, independently of the run, and record the result.
    with tracing.span("librarian.verify") as vs:
        try:
            problems = verify(output, _source)
        except Exception as e:
            problems = [f"check failed to run: {type(e).__name__}: {e}"[:300]]
        # a problem's wording quotes the answer ("... answer says 89.53"): with the texts left out, the count only
        tracing.note(vs, **{"librarian.problem_count": len(problems)}, **({"librarian.problems": problems} if tracing.content() else {}))
    try:  # the history behind the numbers, for the page to draw; never from the model
        out["charts"] = charts_for(output, _source)
    except Exception:
        out["charts"] = []
    try:  # formulas that reproduce the numbers in Excel; written and checked by code, never by the model
        good, wrong = excel.sheets(output, _source)
        # a sheet with a window cannot be pasted at A1 (its statistics are taken over a table in the workbook):
        # the page shows its rows and points at the download
        out["excel"] = [{"title": s.title, "rows": [r.model_dump() for r in s.rows], "tsv": excel.tsv(s),
                         "window": s.window and {"series_id": s.window.series_id, "start": str(s.window.start)}}
                        for s in good]
        if good:  # the same sheets as one workbook, which every locale of Excel reads the same way
            try:
                given_at = time.strftime("%d %B %Y, %H:%M UTC", time.gmtime())
                out["excel_file"] = {"xlsx": base64.b64encode(excel.workbook(good, given_at, question)).decode("ascii"),
                                     "given_at": given_at, "addin": excel.addin_version(good)}
            except Exception as e:  # the file is an extra: without it the sheets above are still shown
                print(f"excel: workbook not written: {type(e).__name__}: {e}"[:300], file=sys.stderr, flush=True)
        if wrong:
            print("excel: sheets not shown:", "; ".join(wrong)[:600], file=sys.stderr, flush=True)
    except Exception as e:
        out["excel"] = []
        print(f"excel: {type(e).__name__}: {e}"[:300], file=sys.stderr, flush=True)
    seconds = round(time.time() - t0, 2)
    usd = _cost(usage, messages)
    with _state_lock:
        _roll_day()
        _day["usd"] += usd
        _alert_if_due()
        _checks["answers"] += 1
        _checks["failed"] += bool(problems)
        _seconds.append(seconds)
        if not degraded:  # a follow-up must not be handed a sentence that was never checked
            _sessions.add(session, question, output.summary)
    # An id for this answer: what a reader's "useful" or "wrong" is recorded against, and what ties it to the
    # logged trace. It is not a public link to the answer.
    out["id"] = secrets.token_hex(6)
    with _state_lock:
        _issued.append(out["id"])
    out.update(
        checked=not problems,
        check_problems=problems,
        trail=trail,
        retries=max(len(deps.rejections), sum(is_rejection(p) for p in parts)),  # the validator's own record
        follow_up=bool(turns),
        model=MODEL,
        seconds=seconds,
        tokens=(usage.total_tokens or 0) if usage else 0,
        degraded=bool(degraded),
        degraded_reason=degraded,
        usd=round(usd, 5),
    )
    try:  # built after checked/degraded are final (its text says how far the answer was checked); by code, never by the model
        # the text a visitor copies for their own agent says why an answer was not fully checked: the fixed public
        # phrase, never the raw error (it carried "UsageLimitExceeded: The next request would exceed the
        # request_limit of 8" until the tester read it, 22 Dec 2026)
        d = deeper(dict(out, degraded_reason=public_reason(degraded)) if degraded else out, question)
        if d:
            out["deeper"] = d
    except Exception as e:
        print(f"deeper: {type(e).__name__}: {e}"[:300], file=sys.stderr, flush=True)
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "librarian/0.2"

    def _address(self) -> str:
        if TRUST_PROXY:
            fwd = self.headers.get("X-Forwarded-For", "")
            if fwd:
                return fwd.split(",")[-1].strip()  # the hop our proxy added, not what the client claimed
        return self.client_address[0]

    def _cors(self) -> None:
        origin = self.headers.get("Origin", "")
        if origin in ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Vary", "Origin")

    def _gone(self) -> bool:
        """Has the visitor closed the connection? Its request has been read whole, so a connection that can be read
        and gives nothing is one that was closed (by the visitor, or by the page's proxy when the visitor left)."""
        try:
            readable, _, _ = select.select([self.connection], [], [], 0)
            return bool(readable) and self.connection.recv(1, socket.MSG_PEEK) == b""
        except (OSError, ValueError):
            return True

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self._cors()
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self._send(204, {})

    def do_GET(self):
        if self.path == "/health":
            with _state_lock:
                _roll_day()
                self._send(200, {"ok": True, "model": MODEL, "source": SOURCE_KIND, "today": _day["count"],
                                 "usd_today": round(_day["usd"], 4), "usd_per_day": USD_PER_DAY, "per_day": PER_DAY,
                                 "per_address_per_hour": PER_ADDRESS_PER_HOUR, "per_address_per_day": PER_ADDRESS_PER_DAY,
                                 "checked_since_start": dict(_checks)})
        elif self.path == "/stats":
            with _state_lock:
                self._send(200, {"answers": _checks["answers"], "failed_check": _checks["failed"], "since": _checks["since"],
                                 "median_seconds": round(statistics.median(_seconds), 1) if _seconds else None})
        else:
            self._send(404, {"error": "not found"})

    def _read_question(self, said: dict) -> tuple[str, str | None]:
        """The question and its session. `said` is given `how` the question came and `by` whom of us it was asked,
        each only when the body says so in one of the known words (HOW, OURS); they are for the log alone."""
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 4096:
            raise Refused(400, "Send a JSON body with a question.")
        try:
            doc = json.loads(self.rfile.read(length))
            question = str(doc.get("question", "")).strip()
            session = doc.get("session")
            said.update(how=one_of(doc.get("how"), HOW), by=one_of(doc.get("by"), OURS))
        except (ValueError, AttributeError):
            raise Refused(400, "Send a JSON body with a question.")
        if not question:
            raise Refused(400, "Ask a question.")
        if len(question) > MAX_CHARS:
            raise Refused(400, f"Keep the question under {MAX_CHARS} characters.")
        if not (isinstance(session, str) and 8 <= len(session) <= 64 and session.replace("-", "").isalnum()):
            session = None
        return question, session

    def _log(self, status: int, question: str, body: dict, detail: str | None, sent_back: list | None = None,
             more: dict | None = None) -> None:
        """One line of the question log. `sent_back`: the drafts the output check refused in this run, with their
        problems and the summaries it refused. The log keeps them whatever the status; the visitor is never sent
        them (they are not in `body`). `more`: what else the log keeps beside the answer, each only when it has a
        value: `conversation` (the conversation's mark, never the session id), `turn` (the question's number in
        it), `waited` (how many questions were ahead when it came in, and the seconds it waited its turn), `how`
        the question came (typed, a button of the page and of which kind of group, a follow-up) and `by` whom of
        us it was asked, when the caller said so (HOW, OURS); `undelivered`, when the visitor seemed gone after the
        question's turn had come (the seconds from its arrival): answered and paid for, and most likely read by
        nobody. "Seemed": a client that closes its sending side after the request reads as gone and may still read."""
        try:
            line = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                    "status": status, "question": question[:MAX_CHARS], "detail": detail,
                    "answer": {k: v for k, v in body.items() if k != "charts"} if status == 200 else body.get("error")}
            if sent_back:
                line["sent_back"] = list(sent_back)
            if status == 200 and (more or {}).get("left_out"):
                line["left_out"] = list(more["left_out"])
            line.update({k: v for k, v in (more or {}).items() if v is not None and k != "left_out"})
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(line) + "\n")
        except (OSError, TypeError, ValueError):
            pass

    def _feedback(self) -> None:
        """A reader's verdict on one answer, written beside the trace it refers to. Accepted only for an id this
        service issued; the note is plain text, capped, and never shown to anyone else."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2048:
                raise ValueError
            doc = json.loads(self.rfile.read(length))
            answer_id, verdict = str(doc.get("id", "")), str(doc.get("verdict", ""))
            note = "".join(ch for ch in str(doc.get("note") or "") if ch.isprintable())[:300]
        except (ValueError, AttributeError):
            return self._send(400, {"error": "Send a JSON body with id and verdict."})
        if verdict not in ("useful", "wrong"):
            return self._send(400, {"error": "verdict must be 'useful' or 'wrong'."})
        now, address = time.time(), self._address()
        with _state_lock:
            if answer_id not in _issued:
                return self._send(404, {"error": "No answer with that id."})
            q = _feedback_by_address[address]
            while q and now - q[0] > 3600:
                q.popleft()
            if len(q) >= FEEDBACK_PER_HOUR:
                return self._send(429, {"error": "Feedback limit reached. Try again later."})
            q.append(now)
        try:
            with open(FEEDBACK_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                                    "id": answer_id, "verdict": verdict, "note": note}) + "\n")
        except OSError:
            return self._send(500, {"error": "Could not record that."})
        self._send(200, {"ok": True})

    def _want(self) -> None:
        """A vote for a question that cannot be asked yet: the row's code and nothing else (see WANTS_LOG above)."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 256:
                raise ValueError
            doc = json.loads(self.rfile.read(length))
            row, by = doc.get("row"), one_of(doc.get("by"), OURS)
        except (ValueError, AttributeError):
            return self._send(400, {"error": "Send a JSON body with the row's code."})
        if not (isinstance(row, str) and _ROW.fullmatch(row)):
            return self._send(400, {"error": "row must be twelve characters of 0-9 and a-f."})
        now, address = time.time(), self._address()
        with _state_lock:
            if _wants_day["date"] != dt.date.today():
                _wants_day.update(date=dt.date.today(), count=0)
                _wanted.clear()
            if row in _wanted[address]:
                return self._send(200, {"ok": True, "noted": "before"})   # one vote a row a day: said, not written twice
            q = _wants_by_address[address]
            while q and now - q[0] > 3600:
                q.popleft()
            if len(q) >= WANTS_PER_HOUR or _wants_day["count"] >= WANTS_PER_DAY:
                return self._send(429, {"error": "That is many votes for now. Try again later."})
            q.append(now)
            _wanted[address].add(row)
            _wants_day["count"] += 1
        try:
            line = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "row": row}
            if by:
                line["by"] = by
            with open(WANTS_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(line) + "\n")
        except OSError:
            with _state_lock:     # not written: the vote does not count against the visitor, who may give it again
                _wanted[address].discard(row)
                _wants_day["count"] -= 1
                try:
                    _wants_by_address[address].remove(now)     # nor against the hour's votes of that address
                except ValueError:
                    pass
            return self._send(424, {"error": "Could not note that just now."})   # not a 5xx: the proxy replaces those
        self._send(200, {"ok": True})

    def do_POST(self):
        if self.path == "/feedback":
            return self._feedback()
        if self.path == "/want":
            return self._want()
        if self.path not in ("/ask", "/ask/stream"):
            return self._send(404, {"error": "not found"})
        stream = self.path == "/ask/stream"
        question, status, body, detail = "", 200, {}, None
        private: dict = {}   # what the log keeps and the visitor is not sent (answer's `private`)
        started = False
        place, session, waited = None, None, None
        said: dict = {}      # how the question came and by whom of us, when the caller says so
        write_lock = threading.Lock()
        began = time.time()
        # When the visitor was first found gone after its turn had come: the answer is still written, paid for and
        # logged, and nobody is there to read it (idea 493: counted before an answer is made to outlive its connection)
        lost: dict = {}

        def event(name: str, data: dict) -> bool:
            with write_lock:
                try:
                    self.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())
                    self.wfile.flush()
                    return True
                except OSError:
                    lost.setdefault("seconds", round(time.time() - began, 1))
                    return False  # the visitor left; a run that has begun finishes and is logged anyway

        try:
            question, session = self._read_question(said)
            place = _join_line()   # before the limits: a question turned away for a full line costs the visitor nothing
            _admit(self._address())
            if stream:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Accel-Buffering", "no")
                self._cors()
                self.end_headers()
                started = True
            # The wait for its turn. Over the event stream the visitor is told the place (and the proxy sees bytes);
            # a program that asked by /ask can be told nothing until the answer, but is still found out when it leaves.
            came, ahead, seconds = _wait_turn(place, (lambda n: event("queue", {"ahead": n})) if stream else (lambda n: True),
                                              self._gone)
            waited = {"ahead": ahead, "seconds": round(seconds, 2)} if ahead else None
            if not came:
                raise Left()
            private["waited"] = waited
            if stream:
                if ahead:
                    event("queue", {"ahead": 0})   # its turn has come: the page says "reading" again
                body = answer(question, session, emit=lambda tool, args: event("tool", {"tool": tool, "args": args}),
                              private=private)
            else:
                body = answer(question, session, private=private)
        except Left:
            # 499 is the proxy's own number for "the client closed the request"; nobody is there to be sent it
            status, body = 499, {"error": "The visitor left before the question's turn came."}
            detail = f"left the line after {round(seconds, 1)} s; {ahead} were ahead when it came in"
        except Busy as r:
            status, body = r.status, {"error": r.message, "busy": True, "ahead": r.ahead}
        except Refused as r:
            status, body = r.status, {"error": r.message}
        except ModelAPIError as e:  # the provider refused or could not be reached (a spent budget, an outage)
            status, body = 429, {"error": "The language model is not available just now. Please try again in a few minutes.",
                                 "model_available": False}
            detail = f"{type(e).__name__}: {e}"[:500]
        except Exception as e:  # the visitor gets a plain message; the detail goes to the log
            # Not a 5xx: the hosting proxy replaces every 5xx with a page of its own, so on 18 Nov 2026 the visitor
            # never saw this sentence and a program received HTML.
            status, body = 424, {"error": "The Librarian could not answer that just now."}
            detail = _safe_reason(e, 500)
        finally:
            if place is not None:
                _leave_line(place)   # whatever became of the question, the next one's turn comes
        # Whether the visitor seemed gone, from what is known before the last send: a write that failed during the
        # run, or the connection found closed now. The log line is written BEFORE the send, as it always was: a
        # restart rebuilds the day's spending and the issued ids from the log, and a reader of the log must find the
        # line once the answer has been sent (the tester's review of 29 Dec 2026; a form that logged after the send
        # let the queue control read the log before the line was there). A visitor who leaves during the last write
        # itself is not noted.
        if status != 499 and self._gone():
            lost.setdefault("seconds", round(time.time() - began, 1))
        self._log(status, question, body, detail, private.get("sent_back"),
                  {"conversation": private.get("conversation") or conversation_mark(session), "turn": private.get("turn"),
                   "waited": waited, "how": said.get("how"), "by": said.get("by"), "left_out": private.get("left_out"),
                   "undelivered": ({"gone_after_seconds": lost["seconds"]} if lost and status != 499 else None)})
        if status != 499:    # 499: nobody is there
            sent = dict(body)  # the log keeps the body as it was; the visitor's copy has the public phrases
            if status == 200:  # the log keeps the detail; the public gets a fixed phrase, never raw exception text
                if sent.get("degraded"):   # one of two fixed phrases, by the kind of ending (agent.tables_only)
                    sent["degraded_reason"] = public_reason(sent.get("degraded_reason"))
                sent["check_problems"] = ["The check could not be run." if str(p).startswith("check failed to run") else p
                                          for p in sent.get("check_problems", [])]
            if started:  # the event stream is open: errors travel as events too
                event("answer" if status == 200 else "error", sent)
            else:
                self._send(status, sent)

    def log_message(self, fmt, *args):  # the JSONL file is the log
        pass


def main() -> None:
    global _source
    if MODEL.startswith("anthropic:") and not os.environ.get("ANTHROPIC_API_KEY"):
        with open(KEY_FILE, encoding="utf-8") as f:
            os.environ["ANTHROPIC_API_KEY"] = f.read().strip()
    _source = {"lake": lambda: ParquetLakeSource(LAKE), "flight": FlightSource,
               "fixture": lambda: FixtureSource(os.environ.get("LIBRARIAN_FIXTURE", "fixtures/series.json"))}[SOURCE_KIND]()
    if SOURCE_KIND == "fixture":
        os.environ.setdefault("LIBRARIAN_TODAY", _source.as_of)
    _load_counts()
    if tracing.setup():           # only when a collector is named in the environment (es_agent/tracing.py)
        tracing.watch(_source)
    print(f"librarian on http://{HOST}:{PORT}  model={MODEL}  source={SOURCE_KIND}  traces={tracing.endpoint() or 'off'}",
          flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
