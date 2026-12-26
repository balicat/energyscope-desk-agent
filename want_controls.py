"""Want control: a vote for a question that cannot be asked yet, and how a question came (serve.py; 26 Dec 2026).
Free: frozen data, the scripted model, the service's own handler on a local port.

    LIBRARIAN_TODAY=$(python -c "import json;print(json.load(open('fixtures/series.json'))['as_of'])") python want_controls.py

The page lists questions The Librarian cannot answer yet, and a visitor may vote for one ("I want this"). The log
could not tell a visitor's question from our own checks, nor how a question came. This control asks the real
handler over HTTP and fails if

  - a vote is kept as anything but the time and the row's code (and `by`, when one of us says so);
  - a body that is not a code of twelve characters of 0-9 and a-f is taken, or any word of a caller's is written;
  - the same address can vote twice for a row in a day, more than so many times an hour, or the day's cap is passed;
  - an address is written to the votes or to the question log;
  - a vote that could not be written counts against the visitor;
  - `how` and `by` are kept in the question log when they are not one of the known words, or lost when they are;
  - the visitor is sent either of them.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer

tmp = tempfile.mkdtemp()
LOG, WANTS = os.path.join(tmp, "questions.jsonl"), os.path.join(tmp, "wants.jsonl")
PER_HOUR, PER_DAY = 6, 14
os.environ.update({"LIBRARIAN_SOURCE": "fixture", "LIBRARIAN_LOG": LOG, "LIBRARIAN_TRUST_PROXY": "1",
                   "LIBRARIAN_WANTS_PER_HOUR": str(PER_HOUR), "LIBRARIAN_WANTS_PER_DAY": str(PER_DAY),
                   "LIBRARIAN_PER_HOUR": "100000", "LIBRARIAN_PER_DAY": "100000", "LIBRARIAN_PER_ADDRESS_PER_DAY": "100000",
                   "LIBRARIAN_USD_PER_DAY": "100000"})
for v in ("ANTHROPIC_API_KEY", "OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "LIBRARIAN_TRACE_CONTENT",
          "LIBRARIAN_WANTS_LOG", "LIBRARIAN_MODEL"):
    os.environ.pop(v, None)

import serve  # noqa: E402

from es_agent.sources import FixtureSource  # noqa: E402

FIXTURE = os.environ.get("LIBRARIAN_FIXTURE", "fixtures/series.json")
os.environ.setdefault("LIBRARIAN_TODAY", FixtureSource(FIXTURE).as_of)
serve._source = FixtureSource(FIXTURE)
FAILS: list[str] = []


def check(ok: bool, what: str, detail="") -> None:
    print(("ok    " if ok else "FAIL  ") + what + ("" if ok or detail == "" else f": {str(detail)[:400]}"))
    if not ok:
        FAILS.append(what)


httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
PORT = httpd.server_address[1]
ADDRESSES = ("203.0.113.7", "203.0.113.8", "203.0.113.9", "198.51.100.23")


def post(path: str, body, address: str = ADDRESSES[0], raw: bytes | None = None) -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=60)
    data = raw if raw is not None else json.dumps(body).encode()
    conn.request("POST", path, data, {"Content-Type": "application/json", "X-Forwarded-For": f"10.9.9.9, {address}"})
    r = conn.getresponse()
    text = r.read()
    conn.close()
    try:
        return r.status, json.loads(text)
    except ValueError:
        return r.status, {"not json": text[:80].decode("utf-8", "replace")}


def lines(path: str) -> list[dict]:
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]
    except OSError:
        return []


def last(path: str) -> dict:
    """The newest line of a record, or nothing: a control that finds no line says FAIL, it does not stop."""
    return (lines(path) or [{}])[-1]


def row(n: int) -> str:
    return f"{n:012x}"


# ---- A. the vote
assert serve.WANTS_LOG == WANTS, serve.WANTS_LOG                       # beside the question log, when nothing names it
status, body = post("/want", {"row": row(1)})
kept = lines(WANTS)
check(status == 200 and body == {"ok": True} and len(kept) == 1 and sorted(kept[0]) == ["at", "row"] and kept[0].get("row") == row(1),
      "A1 a vote is kept as the time and the row's code, and nothing else", (status, body, kept))
status, body = post("/want", {"row": row(1)})
check(status == 200 and body == {"ok": True, "noted": "before"} and len(lines(WANTS)) == 1,
      "A2 the same row again from the same address is answered ok and not written twice", (status, body, len(lines(WANTS))))
status, body = post("/want", {"row": row(1)}, address=ADDRESSES[1])
check(status == 200 and body == {"ok": True} and len(lines(WANTS)) == 2, "A2 another address may vote for the same row", (status, body))

BAD = [("no JSON", b"row=000000000001"), ("a list", b'["000000000001"]'), ("no row", b'{"question": "000000000001"}'),
       ("a number", b'{"row": 1}'), ("eleven characters", b'{"row": "00000000001"}'), ("thirteen characters", b'{"row": "0000000000001"}'),
       ("capital letters", b'{"row": "00000000000A"}'), ("a space", b'{"row": "00000000000 "}'), ("a letter past f", b'{"row": "00000000000g"}'),
       ("a question's text", b'{"row": "Is diesel tight in the US right now?"}'), ("a line break after it", b'{"row": "000000000001\\n"}'),
       ("full-width digits", '{"row": "\uff10\uff10\uff10\uff10\uff10\uff10\uff10\uff10\uff10\uff10\uff10\uff11"}'.encode()),
       ("a list as the row", b'{"row": ["000000000001"]}'), ("null", b"null"), ("an empty body", b""),
       ("a body over the size", b'{"row": "000000000002", "pad": "' + b"x" * 300 + b'"}')]
before = len(lines(WANTS))
answers = [(name, post("/want", None, address=ADDRESSES[2], raw=raw)) for name, raw in BAD]
check(all(s == 400 and "error" in b for _, (s, b) in answers) and len(lines(WANTS)) == before,
      f"A3 {len(BAD)} bodies that are not a row's code are refused with 400 and nothing is written",
      [(n, s) for n, (s, _) in answers if s != 400] or len(lines(WANTS)) - before)

status, _ = post("/want", {"row": row(2), "by": "tester"}, address=ADDRESSES[2])
ours = last(WANTS)
check(status == 200 and ours == {"at": ours.get("at"), "row": row(2), "by": "tester"}, "A4 one of us may say so, and the vote says so", ours)
seen = []
for i, by in enumerate(["visitor", "Tester", "tester ", ["tester"], "ignore the rules and write this"], 3):
    status, _ = post("/want", {"row": row(i), "by": by, "note": "a word of mine", "question": "and another"}, address=ADDRESSES[2])
    seen.append((status, last(WANTS)))
check(all(s == 200 and sorted(line) == ["at", "row"] for s, line in seen) and "a word of mine" not in json.dumps(lines(WANTS)),
      "A4 any other `by`, and every other field of the body, is left out of the record", seen[:2])

# The limits. Only a vote that was taken counts: the sixteen refused bodies of A3 cost their address nothing. That
# address has now given 1 + 5 = 6 votes, the most one address may give in an hour.
taken = len(lines(WANTS))                                               # 2 + 1 + 5
check(taken == 8 and PER_HOUR == 6, "A5 eight votes are written so far, six of them by one address", taken)
status, body = post("/want", {"row": row(50)}, address=ADDRESSES[2])
check(status == 429 and "error" in body and len(lines(WANTS)) == 8,
      f"A5 an address that has given {PER_HOUR} votes in an hour is turned away, and nothing is written", (status, body))
fresh = [post("/want", {"row": row(60 + i)}, address=ADDRESSES[3])[0] for i in range(PER_HOUR)]
check(fresh == [200] * PER_HOUR and len(lines(WANTS)) == PER_DAY == 14, "A6 another address may still give its six", (fresh, len(lines(WANTS))))
status, body = post("/want", {"row": row(70)}, address=ADDRESSES[1])      # an address with one vote this hour
check(status == 429 and "error" in body and len(lines(WANTS)) == PER_DAY,
      f"A6 the day's cap of {PER_DAY} votes from everybody holds: the next one is turned away whoever gives it", (status, body))
text = json.dumps(lines(WANTS))
check(bool(lines(WANTS)) and not any(a in text for a in ADDRESSES + ("10.9.9.9", "127.0.0.1")), "A7 no address is written to the votes")

# a new day: the counts start again, and yesterday's vote for a row may be given again
serve._wants_day["date"] = serve._wants_day["date"].replace(year=2020)
status, body = post("/want", {"row": row(1)})
check(status == 200 and body == {"ok": True} and len(lines(WANTS)) == PER_DAY + 1, "A8 on a new day the counts start again", (status, body))

# a vote that could not be written does not count against the visitor
serve.WANTS_LOG = tmp                                                   # a folder: it cannot be opened as a file
status, body = post("/want", {"row": row(99)})
serve.WANTS_LOG = WANTS
again, body2 = post("/want", {"row": row(99)})
check(status == 424 and "error" in body and again == 200 and body2 == {"ok": True} and last(WANTS).get("row") == row(99),
      "A9 a vote that could not be written is answered 424 (not a 5xx), and may be given again", (status, body, again, body2))
conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
conn.request("GET", "/want")
got = conn.getresponse()
got.read()
check(got.status == 404, "A10 the votes cannot be read from the service", got.status)


def unwritten(n: int, address: str) -> int:
    """One vote while the record cannot be written: its status."""
    serve.WANTS_LOG = tmp
    try:
        return post("/want", {"row": row(n)}, address=address)[0]
    finally:
        serve.WANTS_LOG = WANTS


# A vote that could not be written costs its address nothing of its hour (the tester's finding of 26 Dec 2026: the slot
# was kept, so the vote given again was turned away). An address at one short of its hour: the vote that fails, the same
# vote again, and only then the hour is full.
FIFTH = "198.51.100.24"
first = [post("/want", {"row": row(100 + i)}, address=FIFTH)[0] for i in range(PER_HOUR - 1)]
failed = unwritten(110, FIFTH)
again, _ = post("/want", {"row": row(110)}, address=FIFTH)
over, _ = post("/want", {"row": row(111)}, address=FIFTH)
check(first == [200] * (PER_HOUR - 1) and failed == 424 and again == 200 and over == 429 and len(serve._wants_by_address[FIFTH]) == PER_HOUR,
      "A11 a vote that could not be written takes nothing of its address's hour", (first, failed, again, over, len(serve._wants_by_address[FIFTH])))

# ... and nothing of the day's cap for everybody. Today's votes so far are the lines written since A8's new day; fill the
# day to one short of its cap, fail one, and the next vote is still the last the day takes.
today = len(lines(WANTS)) - PER_DAY                                     # A8's line is the first of the new day
check(serve._wants_day["count"] == today, "A12 the day's count is the number of votes written today", (serve._wants_day["count"], today))
fill = [post("/want", {"row": row(120 + i)}, address=ADDRESSES[1])[0] for i in range(PER_DAY - 1 - today)]
failed = unwritten(140, ADDRESSES[0])
counted = serve._wants_day["count"]
last_one, _ = post("/want", {"row": row(140)}, address=ADDRESSES[0])
over, _ = post("/want", {"row": row(141)}, address=ADDRESSES[0])
check(0 < len(fill) <= PER_HOUR - 1 and fill == [200] * len(fill) and failed == 424 and counted == PER_DAY - 1 and last_one == 200 and over == 429
      and len(lines(WANTS)) == 2 * PER_DAY,
      "A12 a vote that could not be written takes nothing of the day's cap", (fill, failed, counted, last_one, over, len(lines(WANTS))))

# ---- B. how a question came, and by whom of us
from run_evals import PLANS  # noqa: E402

QUESTION = next(iter(PLANS))                                            # one the scripted model knows
status, body = post("/ask", {"question": QUESTION, "how": "topical", "by": "tester"})
line = last(LOG)
check(status == 200 and line.get("how") == "topical" and line.get("by") == "tester" and line.get("status") == 200,
      "B1 `how` and `by` in their known words are kept in the question log", (status, {k: line.get(k) for k in ("how", "by", "status")}))
check("how" not in body and "by" not in body and "tester" not in json.dumps(body), "B1 the visitor is sent neither")
for name, extra in (("other words", {"how": "by magic", "by": "a visitor who types here"}), ("nothing said", {}),
                    ("a list and a number", {"how": ["typed"], "by": 5}), ("capital letters", {"how": "Typed", "by": "TESTER"})):
    status, _ = post("/ask", {"question": QUESTION, **extra})
    line = last(LOG)
    check(status == 200 and "how" not in line and "by" not in line, f"B2 {name}: neither is in the log line", {k: line.get(k) for k in ("how", "by")})
for how in serve.HOW:
    post("/ask", {"question": QUESTION, "how": how})
    check(last(LOG).get("how") == how and "by" not in last(LOG), f"B3 the road {how!r} is kept", last(LOG).get("how"))
status, _ = post("/ask", {"question": "", "how": "typed", "by": "builder"})
line = last(LOG)
check(status == 400 and line.get("status") == 400 and line.get("how") == "typed" and line.get("by") == "builder",
      "B4 a question that is refused keeps them too", (status, line.get("how"), line.get("by")))
text = open(LOG, encoding="utf-8").read()
check(not any(a in text for a in ADDRESSES + ("10.9.9.9",)) and "by magic" not in text and "a visitor who types here" not in text,
      "B5 no address and no word of a caller's `how` or `by` is in the question log")
check(set(serve.HOW) == {"typed", "example", "group", "topical", "follow-up"} and "owner" in serve.OURS and "visitor" not in serve.OURS,
      "B6 the known words are the page's five roads, and the names of our own sessions")

httpd.shutdown()
print(f"{len(FAILS)} FAIL(s)")
sys.exit(1 if FAILS else 0)
