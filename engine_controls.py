"""Control for the server-backed readings (engine.py): what they must refuse, and what their check must catch.

    LIBRARIAN_TODAY=<as_of of fixtures/series.json> python engine_controls.py     # exit 1 if any expectation fails

From the adversary's review of 21 Nov 2026. No model, no server: the fixture replays the server's answers.
"""
import re
import sys

from es_agent import engine
from es_agent.sources import FixtureSource, ServerError

source = FixtureSource("fixtures/series.json")
checks = []


def refused(what, fn):
    try:
        fn()
    except ServerError as e:
        checks.append((what, True, str(e)[:90]))
        return
    checks.append((what, False, "not refused"))


# 1. a spread's statistics obey the rule get_spread obeys: like units, like kinds, like rhythms
for a, b, why in (("NYMEX.WTI.M1.D", "NYMEX.RBOB.M1.D", "dollars a barrel minus dollars a gallon"),
                  ("ICE.BRENT.M1.D", "NYMEX.DUBAI.FRONT.D", "an average-price contract"),
                  ("ICE.BRENT.M1.D", "NYMEX.WTI.M1.D", "nearby months of two expiry calendars")):
    refused(f"get_spread_stats refuses {a} minus {b} ({why})", lambda a=a, b=b: engine._like_for_like(source, a, b))
try:
    note = engine._like_for_like(source, "PET.RBRTE.D", "PET.RWTC.D")
    checks.append(("two spot crudes of one unit and rhythm are allowed, with no note", note == "", note))
except ServerError as e:
    checks.append(("two spot crudes of one unit and rhythm are allowed", False, str(e)[:90]))

# 3. a signals reading is checked against the snapshot read again: a planted metric must not rebuild
live = engine.signals(source)
planted = live.model_copy(deep=True)
key = next(k for k in planted.values if k.startswith("metric."))
planted.values[key] += 0.5
planted.request["body"]["metrics"][key.removeprefix("metric.")] += 0.5
again = engine.rebuild(source, planted)
checks.append((f"a signals reading with {key} planted 0.5 off rebuilds with the snapshot's figure",
               again is not None and abs(again.values[key] - live.values[key]) < 1e-9 and again.values[key] != planted.values[key], key))
checks.append(("the true signals reading rebuilds unchanged", engine.rebuild(source, live).values == live.values, ""))

# 3b. what the server could not evaluate is named, and the answer carries it whatever the model writes (21 Dec
#     2026). The reading used to say "Not evaluated: 7 contradictions lack an input metric" and name none: the
#     European oil stock metrics have never had a value, so no European headline never meant Europe was quiet.
schema = engine._schema(source)
doc = source.action("derived_signals", live.request["body"])
missing = sorted(sid for sid in schema if sid not in (doc.get("signals") or {}))
skipped = [c["name"] for c in doc.get("contradictions_skipped") or []]
checks.append(("the frozen signals have signals and contradictions that were not evaluated (or this control tests nothing)",
               len(missing) > 0 and len(skipped) > 0, (len(missing), len(skipped))))
checks.append(("the signals reading's counter names every signal that was not evaluated",
               all(sid in live.counter for sid in missing) and live.counter.startswith("Not evaluated: "), live.counter[:120]))
checks.append(("the signals reading's text names every contradiction that was not evaluated and says it is not an all-clear",
               all(name in live.context for name in skipped) and "is not an all-clear" in live.context, live.context[-500:-300]))
checks.append(("the counts of what was not evaluated are values of the reading",
               live.values.get("signals_not_evaluated") == len(missing) and live.values.get("signals_in_catalogue") == len(schema)
               and live.values.get("contradictions_not_evaluated") == len(skipped), ""))
from es_agent import agent as _agent  # noqa: E402
from es_agent.models import DeskAnswer  # noqa: E402
caveats = _agent.code_caveats(source, DeskAnswer(summary="x", facts=[], readings=[live]))
checks.append(("an answer that cites the signals reading gets the not-evaluated caveat from code",
               any("eu_oil_stocks_tight" in c and "is not an all-clear" in c for c in caveats), caveats[:1]))
checks.append(("when everything was evaluated there is no such text and no caveat", engine._not_evaluated([], {}, 55, [], 16) == ("", ""), ""))
checks.append(("the frozen snapshot gives no reasons, so every signal without a value is called no all-clear",
               "The server gives its reason" not in live.counter and "For the rest the server gives" not in live.counter, live.counter[-160:]))


class _Reasons:
    """The frozen source with the server's reasons as the live snapshot gave them on 21 Dec 2026: a code for the
    data it does not read, a sentence where it looked and found nothing current."""

    def __init__(self, inner, reasons):
        self.inner, self.reasons = inner, reasons

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def snapshot(self):
        return {**self.inner.snapshot(), "reasons": self.reasons}


keys = {sid: schema[sid].get("key") for sid in missing}
why = {keys[sid]: "skipped_slow_dataset" for sid in missing if sid.startswith(("eu_", "nl_"))}
if "bubble_detected" in keys:
    why[keys["bubble_detected"]] = "no explosive episode in this window"
if "maintenance_detected" in keys:
    why[keys["maintenance_detected"]] = "last trough 20261002, 10 weeks before the latest observation 20261211, so this is not a statement about now"
told = engine.signals(_Reasons(source, why))
compute, _, rest = told.counter.partition("the server looked and found nothing current:")
checks.append(("the frozen catalogue has the bubble and maintenance signals without a value (or the next ones test nothing)",
               "bubble_detected" in keys and "maintenance_detected" in keys, sorted(keys)))
checks.append(("a signal the server looked at and found nothing current for is listed as that, in a sentence of our own",
               "bubble_detected (the bubble test found no explosive episode in its window)" in rest
               and "maintenance_detected (the last trough in refinery runs is not recent)" in rest, rest[:200]))
checks.append(("... and is not in the list called no all-clear", "bubble_detected" not in compute and "maintenance_detected" not in compute, compute[-200:]))
checks.append(("... and none of the server's own numbers or dates is in the caveat", not any(x in told.counter for x in ("20261002", "2026-10-02", "10 weeks", "20261211")),
               told.counter[-200:]))
checks.append(("a signal whose data the snapshot does not read (a bare code as its reason) is in the list called no all-clear",
               "eu_oil_stocks_tight" in compute and "is not an all-clear" in compute and "skipped_slow_dataset" not in told.counter, compute[:200]))
checks.append(("a signal with no reason at all is in that list too",
               all(sid in compute for sid in missing if keys[sid] not in why), [sid for sid in missing if keys[sid] not in why]))
checks.append(("every signal without a value is named once, in one list or the other",
               all((sid in compute) != (sid in rest) for sid in missing), told.counter[:160]))
# a failure worded as a sentence is not "looked and found nothing": every reason the server can give but the four
for failure in ("unknown series: PET.RWTC.D", "missing gsadf fields", "Need at least 10 data points, got 3",
                "computed transform not implemented for bubble_test", "exception: ValueError: could not convert string to float",
                "no data in window", "last observation is stale", "status=virtual", "skipped_slow_dataset", ""):
    failed = engine.signals(_Reasons(source, {**why, keys["bubble_detected"]: failure}))
    head, _, tail = failed.counter.partition("the server looked and found nothing current:")
    checks.append((f"a metric that failed with '{failure}' is not computed: no all-clear, and the failure's text is not printed",
                   "bubble_detected" in head and "bubble_detected" not in tail and (not failure or failure not in failed.counter), failed.counter[:200]))
checks.append(("a trough whose date the server could not read ('last trough ?, ? weeks') is not called quiet",
               engine.quiet_reason("last trough ?, ? weeks before the latest observation 20261211") == ""
               and engine.quiet_reason("a failure that says last trough 20261002, 10 weeks before the latest observation") == ""
               and engine.quiet_reason("last trough 20261002, 10 weeks before the latest observation 20261211") != "", ""))
for reason, sentence in (("last explosive episode ended 20261101, 45 days before the latest observation", "the last explosive episode the bubble test found has ended"),
                         ("episode 20261001..20261020 is a DOWNWARD move (95.10 -> 71.30) and so on", "the explosive episode the bubble test found is a fall, not a rise")):
    quiet = engine.signals(_Reasons(source, {**why, keys["bubble_detected"]: reason}))
    checks.append((f"the reason '{reason[:38]}...' means looked and found nothing", f"bubble_detected ({sentence})" in quiet.counter
                   and "20261" not in quiet.counter and "95.10" not in quiet.counter, quiet.counter[-200:]))

# the parse of the snapshot itself, on a document of the live shape (the tester's second look: nothing pinned it)
from es_agent.sources import snapshot_of  # noqa: E402
canned = {"metrics": {"refinery_util": 96.9, "bwet_z": 2.486885},
          "_meta": {"fetched_at": "2026-12-21T14:23:22Z", "tool_results": {
              "refinery_util": {"ok": True, "value": 96.9, "error": None},
              "bwet_z": {"ok": False, "value": 2.486885, "error": "a stale note beside a metric that has a value"},
              "eu_oil_seasonal_pctl": {"ok": False, "value": None, "error": "skipped_slow_dataset"},
              "bubble_gsadf_excess": {"ok": False, "value": None, "error": "no explosive episode in this window"},
              "opec_iea_demand_spread_2026": {"ok": False, "value": None, "error": None},
              "odd": "not a dict"}}}
parsed = snapshot_of(canned)
checks.append(("the snapshot's reasons are those of the metrics without a value, by the metric's own key, and no others",
               parsed["reasons"] == {"eu_oil_seasonal_pctl": "skipped_slow_dataset", "bubble_gsadf_excess": "no explosive episode in this window"}
               and parsed["metrics"] == canned["metrics"] and parsed["fetched_at"] == "2026-12-21T14:23:22Z", parsed["reasons"]))
checks.append(("a snapshot with no _meta has no reasons", snapshot_of({"metrics": {"a": 1.0}})["reasons"] == {}, ""))


class _Busy:
    """The frozen source on a day when `more` further signals fire and `combos` further contradictions."""

    def __init__(self, inner, more, combos=0, long=False):
        self.inner, self.more, self.combos, self.long = inner, more, combos, long

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def action(self, name, request):
        out = self.inner.action(name, request)
        if name == "derived_signals" and not request.get("schema"):
            out = {**out, "active": list(out.get("active") or []), "signals": dict(out.get("signals") or {}),
                   "contradictions": list(out.get("contradictions") or [])}
            for i in range(self.more):
                sid = f"standin_signal_{i:02d}"
                out["active"].append(sid)
                out["signals"][sid] = {"severity": "mild", "theme": "standin",
                                       "explanation": {"trigger": "a stand-in metric of 1 exceeds the 0 threshold, " + "and so on " * 6}}
            for i in range(self.combos):
                out["contradictions"].append({"id": f"standin_contradiction_{i:02d}" + ("_" + "x" * 150 if self.long else ""),
                                              "active": True, "severity": "mild",
                                              "explanation": {"narrative": "A stand-in story, " + "told at length " * 12,
                                                              "trigger": "it fires because one stand-in + another"}})
        return out


fired = [c.get("id") for c in doc.get("contradictions") or [] if c.get("active")]
CLOSING = "They describe the data and are not forecasts."
for label, more, combos in (("forty more signals fire", 40, 0), ("forty more signals and nine more contradictions fire", 40, 9),
                            ("nine more contradictions fire", 0, 9), ("twenty more contradictions fire", 0, 20),
                            ("forty more signals and thirty more contradictions fire", 40, 30),
                            ("nine more contradictions with very long names fire", 0, 9), ("sixty such fire", 0, 60)):
    busy = engine.signals(_Busy(source, more, combos, long="long names" in label or "such" in label))
    checks.append((f"{label}: the text is within its limit", len(busy.context) <= engine.SIGNALS_MAX_CONTEXT, len(busy.context)))
    checks.append((f"{label}: what was not evaluated and the closing line are whole, and the text ends with the closing line",
                   "is not an all-clear for what those cover." in busy.context and all(name in busy.context for name in skipped)
                   and busy.context.endswith(CLOSING), busy.context[-120:]))
    checks.append((f"{label}: no sentence is cut", " ..." not in busy.context, busy.context[:0]))
    # everything that fires has its sentence, or its name, or is in a count: nothing drops out unsaid
    front = busy.context.split(" Not evaluated: ")[0]
    singles = list(doc.get("active") or []) + [f"standin_signal_{i:02d}" for i in range(more)]
    said_or_named = sum(f"Signal firing: {x} " in front or f" {x}," in front or f" {x}." in front or f" {x} and " in front for x in singles)
    counted = re.search(r"Also firing: (?:[^.]*? and )?(\d+)(?: more)?\.", front)
    checks.append((f"{label}: every one of the {len(singles)} firing signals has its sentence or its name, or is counted",
                   said_or_named + (int(counted[1]) if counted else 0) == len(singles), (said_or_named, counted and counted[0])))
    if combos <= 9:
        checks.append((f"{label}: every contradiction that fires is still there, the real ones with their sentence",
                       all(f"Contradiction firing: {c}" in busy.context for c in fired)
                       and all(f"standin_contradiction_{i:02d}" in busy.context for i in range(combos)), fired))
# the tester's third look: the one path where a signal is neither told nor named is the count alone, and nothing
# reached it. On _whole itself, with room worked by hand:
pair = [("a", "A sentence."), ("b", "B sentence.")]
checks.append(("_whole: room for both sentences gives both", engine._whole(pair, 23) == "A sentence. B sentence.", engine._whole(pair, 23)))
longer = [("a", "A sentence."), ("b", "B sentence that is long.")]      # 11 and 24 characters: 36 together
checks.append(("_whole: one character short of both sentences, the second keeps its name; short of that, both are named",
               engine._whole(longer, 36) == "A sentence. B sentence that is long." and engine._whole(longer, 35) == "A sentence. Also firing: b."
               and engine._whole(longer, 26) == "Also firing: a, b.", (engine._whole(longer, 35), engine._whole(longer, 26))))
checks.append(("_whole: room for the names alone gives the names, in order", engine._whole(pair, 18) == "Also firing: a, b.", engine._whole(pair, 18)))
checks.append(("_whole: room for less than the names gives the count, never nothing", engine._whole(pair, 17) == "Also firing: 2."
               and engine._whole(pair, 0) == "Also firing: 2." and engine._whole([], 0) == "", (engine._whole(pair, 17), engine._whole(pair, 0))))
busy = engine.signals(_Busy(source, 40))
# (no "Also firing" at all is a wrong text, said by the check below, and not a reason to stop this file)
named = (busy.context.split("Also firing: ", 1) + [""])[1].split(".", 1)[0].split(", ")
order = [x for x in doc.get("active") or []] + [f"standin_signal_{i:02d}" for i in range(40)]
checks.append(("the signals without room keep their names, in the server's order",
               "Also firing:" in busy.context and named == order[-len(named):] and named[-1] == "standin_signal_39", named[:3]))
both = engine.signals(_Busy(source, 0, 9))
checks.append(("between a contradiction's trigger and the next sentence there is a full stop",
               "one stand-in + another. " in both.context and "another Dominant" not in both.context and "another Not evaluated" not in both.context,
               both.context[both.context.find("another"):][:60]))
checks.append(("on the frozen day itself nothing is shortened", "Also firing:" not in live.context and "also firing:" not in live.context
               and " ..." not in live.context, ""))

# 4. the seasonal reading is pinned to its day
s = engine.seasonal(source, "PET.WCESTUS1.W", 5)
checks.append(("the seasonal reading's request names its end date", "end" in s.request["body"], str(s.request["body"])))

# 16. a window reading whose data begin well inside the window says so (front months begin 2 Nov 2026)
try:
    short = engine.spread_stats(source, "NYMEX.HO.M1.D", "NYMEX.RBOB.M1.D", 3)
    checks.append(("a spread's statistics over 3 years of front months that began in November say 'Shorter history'",
                   short.counter.startswith("Shorter history:") or "Shorter history:" in short.counter, short.counter[:90]))
except Exception as e:
    checks.append(("a spread's statistics over a short history", False, f"{type(e).__name__}: {e}"[:120]))
full = engine.stats(source, "PET.RWTC.D", 3)
checks.append(("WTI spot over 3 years carries no 'Shorter history'", "Shorter history" not in full.counter, full.counter[:90]))

# Fair units (the adversary's p8, 21 Nov 2026): every value of the server readings that has a unit, quoted with
# that unit, must pass the prose rules. It is the offline control that would have caught the two true sentences
# the live gate refused ("3.65 percent", "14.27 percent").
from es_agent import metrics as _m, prose as _p
from es_agent.models import DeskAnswer as _A

fair_from = [("eia_weekly report", engine.report(source, "eia_weekly")), ("seasonal", s),
             ("percentile", engine.percentile(source, "NG.RNGWHHD.D", 3)), ("stats", full),
             ("spread", engine.spread_stats(source, "PET.RBRTE.D", "PET.RWTC.D", 3)),
             ("volatility", engine.volatility(source, "PET.RWTC.D", 3, window=20)),
             ("history", engine.history(source, "PET.RWTC.D", 5)),
             ("rolling correlation", engine.rolling_correlation(source, "PET.RWTC.D", "PET.RBRTE.D", 3, window=90)),
             ("signals", live)]
quoted, unfair = 0, []
for name, reading in fair_from:
    for key, value in reading.values.items():
        kind = _p._kind(key)
        unit = "percent" if kind == "percent" else reading.value_units.get(key)
        if unit is None or kind == "count":
            continue
        phrase = f"{abs(value):,.2f}" + ("" if unit == "1" else "%" if unit == "percent" else f" {unit}")
        a = _A(facts=[], readings=[reading], cites=[reading.key], summary=f"The figure for {key} is {phrase}.")
        quoted += 1
        found = _m.untraceable_numbers(a)
        if found:
            unfair.append(f"{name} {key} '{phrase}': {found[:1]}")
checks.append((f"every server value quoted with its own unit passes: {quoted - len(unfair)} of {quoted}", not unfair,
               "; ".join(unfair[:4])))
# a signal metric whose catalogue label names a unit takes no other (the adversary, round 8)
m1m12 = live.values.get("metric.m1_m12")
if m1m12 is not None:
    wrong_units = [f"{abs(m1m12):.2f} million barrels", f"{abs(m1m12):.2f} percent", f"{abs(m1m12):.2f} dollars a gallon"]
    passed = [w for w in wrong_units if not _m.untraceable_numbers(_A(facts=[], readings=[live], cites=[live.key],
                                                                         summary=f"The curve metric is {w}."))]
    checks.append(("the curve metric (labelled $/bbl) written in another unit is refused", not passed and
                   live.value_units.get("metric.m1_m12") is not None, f"passed: {passed}; unit {live.value_units.get('metric.m1_m12')}"))

# 9. fair quotes: the server's own sentences, quoted back word for word with their reading cited, must pass the
# prose rules (the instructions tell the model to quote them "with its numbers and dates unchanged")
import re as _re
from es_agent import metrics
from es_agent.models import DeskAnswer

for name, reading in (("eia_weekly report", engine.report(source, "eia_weekly")),
                      ("signals", live)):
    sentences = [x.strip() for x in _re.split(r"(?<=[.])\s+(?=[A-Z])", reading.context) if _re.search(r"\d", x)]
    refused = []
    for x in sentences:
        a = DeskAnswer(facts=[], readings=[reading], cites=[reading.key], summary=x)
        a.summary = metrics.tidy(a.summary)
        found = metrics.untraceable_numbers(a) + metrics.direction_problems(a)
        if found:
            refused.append(f"{x[:70]} -> {found[:2]}")
    checks.append((f"the {name}'s own sentences quoted back: {len(sentences) - len(refused)} of {len(sentences)} pass",
                   not refused, "; ".join(refused)[:600]))

# 10. a server restart forgets its bearer tokens: the next action logs in again instead of failing for the life
# of the service (21 Nov 2026: get_signals said "authentication error" after the Flight restart)
import json as _json
from types import SimpleNamespace as _NS

from pyarrow import flight as _flight
from es_agent.sources import Server as _Server


class _RestartedServer:
    """Accepts only the token of its latest handshake, as the real server does after a restart."""

    def __init__(self):
        self.token, self.handshakes, self.closed = "old-process-token", 0, 0

    def close(self):
        self.closed += 1

    def authenticate_basic_token(self, key, _password, options=None):
        self.login_timeout = getattr(options, "timeout", None)
        self.handshakes += 1
        self.token = f"token-{self.handshakes}"
        return (b"authorization", f"Bearer {self.token}".encode())

    def do_action(self, action, options):
        if options.headers and dict(options.headers).get(b"authorization") == f"Bearer {self.token}".encode():
            return [_NS(body=_NS(to_pybytes=lambda: _json.dumps({"ok": True}).encode()))]
        raise _flight.FlightUnauthenticatedError("Invalid bearer token")


fake = _RestartedServer()
srv = _Server(address="grpc://unused", key="demo")
srv._client, srv._headers = fake, [(b"authorization", b"Bearer stale-token")]  # a token from before the restart
_orig_connect = _flight.connect
_flight.connect = lambda address: fake
try:
    got = srv.action("healthcheck", {})
    checks.append(("after a server restart the next action logs in again and answers",
                   got == {"ok": True} and fake.handshakes == 1, f"{got}, handshakes {fake.handshakes}"))
    checks.append(("the refused client's channel is closed", fake.closed == 1, f"closed {fake.closed}"))
    # two questions at once: a thread whose token was refused must not drop the client another thread has
    # just logged in with (the adversary's note on 0ac9f63)
    fresh = object()
    srv._client, srv._headers = fresh, [(b"authorization", b"Bearer fresh")]
    srv._drop(fake)
    checks.append(("a thread drops only the client it used, not one another thread just logged in with",
                   srv._client is fresh, f"client now {srv._client!r}"))
    srv._client, srv._headers = fake, [(b"authorization", f"Bearer {fake.token}".encode())]
    fake.token = "another-restart"
    got = srv.action("healthcheck", {})
    checks.append(("and again after a second restart", got == {"ok": True} and fake.handshakes == 2,
                   f"{got}, handshakes {fake.handshakes}"))
    checks.append(("the login has a timeout", fake.login_timeout is not None,
                   f"timeout {fake.login_timeout}"))
    # a call in flight on a channel another thread drops comes back cancelled: one more try on the current channel
    class _Cancelled:
        def do_action(self, action, options):
            srv._client = fake  # meanwhile another thread logged in again on a new channel
            raise _flight.FlightCancelledError("Cancelled")

        def close(self):
            pass

    gone = _Cancelled()
    srv._client, srv._headers = gone, [(b"authorization", f"Bearer {fake.token}".encode())]
    got = srv.action("healthcheck", {})
    checks.append(("a call cancelled because its channel was replaced is tried once more on the new one", got == {"ok": True}, str(got)))

    class _Broken:
        def do_action(self, action, options):
            raise _flight.FlightInternalError("server fault")

        def close(self):
            pass

    srv._client, srv._headers = _Broken(), [(b"authorization", b"Bearer x")]
    try:
        srv.action("healthcheck", {})
        checks.append(("a server fault on the current channel is not retried", False, "answered"))
    except ServerError as e:
        checks.append(("a server fault on the current channel is not retried", "server fault" in str(e), str(e)[:90]))
    srv._client, srv._headers = fake, [(b"authorization", f"Bearer {fake.token}".encode())]
    fake.authenticate_basic_token = lambda k, p, o=None: (_ for _ in ()).throw(_flight.FlightUnauthenticatedError("Invalid API key"))
    fake.token = "third"
    try:
        srv.action("healthcheck", {})
        checks.append(("a refused key is a ServerError, not a loop", False, "answered"))
    except ServerError as e:
        checks.append(("a refused key is a ServerError, not a loop", srv._client is None, str(e)[:90]))
finally:
    _flight.connect = _orig_connect

# 11. the evidence scorecard and get_signals read one evaluation (David, 21 Nov 2026: "one definition, the server's").
# A public answer had said "US crude stocks neutral" beside the server's "crude stocks at a seasonal percentile of 0".
from es_agent import readings as _readings

ev = _readings.evidence(source, "crude_tightness")
sig = engine.signals(source)
_, doc, _ = engine.live_evaluation(source)
active = set(doc.get("active") or [])
mismatch = []
for name, _g, key, tight, loose, _w in _readings.SERVER_LINES:
    if f"{name}_verdict" not in ev.values:
        mismatch.append(f"{name} missing")
        continue
    want = 1 if tight in active else -1 if loose and loose in active else 0
    if ev.values[f"{name}_verdict"] != want or ev.values.get(f"metric.{key}") != sig.values.get(f"metric.{key}"):
        mismatch.append(f"{name}: verdict {ev.values[f'{name}_verdict']} against the server's {want}, "
                        f"metric {ev.values.get(f'metric.{key}')} against {sig.values.get(f'metric.{key}')}")
checks.append((f"every server-scored evidence line ({len(_readings.SERVER_LINES)}) has get_signals' metric and verdict",
               not mismatch, "; ".join(mismatch)))


class _Planted:
    """The fixture, with the server's evaluation saying crude stocks are oversupplied (the metric at 95)."""

    def __init__(self, inner):
        self.inner = inner

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def snapshot(self):
        s = self.inner.snapshot()
        return dict(s, metrics=dict(s["metrics"], crude_seasonal_pctl=95.0))

    def action(self, name, request):
        if name == "derived_signals" and not request.get("schema"):
            body = dict(request, metrics=dict(request["metrics"], crude_seasonal_pctl=self.inner.snapshot()["metrics"]["crude_seasonal_pctl"]))
            d = dict(self.inner.action(name, body))
            d["active"] = [a for a in d.get("active") or [] if a != "crude_undersupplied"] + ["crude_oversupplied"]
            return d
        return self.inner.action(name, request)


planted = _readings.evidence(_Planted(source), "crude_tightness")
checks.append(("an evidence line follows the server's evaluation: crude stocks oversupplied there reads loose here",
               planted.values.get("us_stocks_verdict") == -1 and planted.values.get("metric.crude_seasonal_pctl") == 95.0,
               f"verdict {planted.values.get('us_stocks_verdict')}, metric {planted.values.get('metric.crude_seasonal_pctl')}"))
checks.append(("the evidence reading rebuilds unchanged from the same source",
               _readings.compute(source, ev.key).values == ev.values and _readings.compute(source, ev.key).table == ev.table, ""))

# 12. the group rule David chose (21 Nov 2026): a server signal firing inside a group decides it, two that disagree
# leave it neutral, none firing leaves it to its lines; the table carries each group's reason, written by code.
rows = {r[0]: r for r in ev.table[1:]}
n_groups = len([k for k in ev.values if k.endswith("_group_verdict")])
checks.append(("the scorecard's table: a header, a row for each group and the overall balance",
               ev.table[:1] == [["Group", "Verdict", "Why"]] and "Overall balance" in rows and len(ev.table) == n_groups + 2,
               str(ev.table)[:300]))
want = "tight" if "crude_undersupplied" in active else "loose" if "crude_oversupplied" in active else None
srow = rows.get("US crude stocks", [])
checks.append(("a group in which a server signal fired takes its verdict, and the reason names the signal",
               want is not None and srow[1:2] == [want] and "crude_" in srow[2], f"{want}: {srow}"))
trow = rows.get("Time structure", [])
checks.append(("a group's reason says whether a server signal decided it or its lines did",
               bool(trow) and ("fired" in trow[2] or "its lines" in trow[2]), str(trow)))


class _Disagree(_Planted):
    """crude_undersupplied and cushing_full both firing: two server signals in one group pointing apart."""

    def snapshot(self):
        return self.inner.snapshot()

    def action(self, name, request):
        if name == "derived_signals" and not request.get("schema"):
            d = dict(self.inner.action(name, request))
            d["active"] = ([a for a in d.get("active") or [] if a not in ("crude_oversupplied", "cushing_tight")]
                           + ["crude_undersupplied", "cushing_full"])
            return d
        return self.inner.action(name, request)


drow = {r[0]: r for r in _readings.evidence(_Disagree(source), "crude_tightness").table[1:]}.get("US crude stocks", [])
checks.append(("two server signals that disagree inside a group leave it neutral, and the reason names both",
               drow[1:2] == ["neutral"] and "crude_undersupplied" in drow[2] and "cushing_full" in drow[2], str(drow)))


class _NoSnapshot(_Planted):
    def snapshot(self):
        raise ServerError("the live metric snapshot could not be read: test")


checks.append(("with the server's signals unreadable the refusal says so, not 'not enough recent data'",
               _readings.evidence(_NoSnapshot(source), "crude_tightness") is None
               and "signals could not be read" in _readings.why_no_evidence(_NoSnapshot(source), "crude_tightness"), ""))

# 13. a hanging login does not queue the threads: four questions on one Server give up within one timeout
import threading as _threading
import time as _time

from es_agent import sources as _sources


class _Hang:
    def authenticate_basic_token(self, key, _password, options=None):
        _time.sleep(getattr(options, "timeout", None) or 0.3)
        raise _flight.FlightTimedOutError("Deadline Exceeded")

    def close(self):
        pass


_saved = _sources.LOGIN_TIMEOUT_S
_sources.LOGIN_TIMEOUT_S = 0.3
_flight.connect = lambda address: _Hang()
try:
    hung = _Server(address="grpc://unused", key="demo")
    errs = []

    def _ask():
        try:
            hung.action("healthcheck", {})
        except ServerError as e:
            errs.append(str(e))

    t0 = _time.time()
    ts = [_threading.Thread(target=_ask) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    took = _time.time() - t0
    checks.append(("four questions behind a hanging login give up together (one timeout), not one after another",
                   len(errs) == 4 and took < 2 * 0.3 + 0.5, f"{len(errs)} errors in {took:.2f} s"))
finally:
    _sources.LOGIN_TIMEOUT_S = _saved
    _flight.connect = _orig_connect

# 17. a report whose labels repeat keeps both rows (the tester, 21 Dec 2026). cot_weekly lists every market under
# "Managed money net" and under "Open interest"; named by label alone, the open-interest rows replaced the funds'
# rows and "WTI crude.wow" was the change in open interest. A stand-in report in the server's shape, with the
# server's figures of 16 Dec 2026; WTI has two reports a week and names the report its change is measured from.
def _row(section, label, sid, period, value, wow, yoy, move_z, level_z, pctl, before=None, days=None):
    r = {"section": section, "label": label, "series_id": sid, "period": period, "value": value, "wow": wow,
         "yoy": yoy, "units": "contracts", "display_value": value, "display_wow": wow, "display_yoy": yoy,
         "display_units": "contracts", "move_z": move_z, "level_z": level_z, "seasonal_pctl": pctl,
         "seasonal_years": 5, "freq": "W", "delta_label": "w/w"}
    if before:
        r.update({"delta_from": before, "delta_days": days})
    return r


_COT = {"preset": "cot_weekly", "as_of": "latest", "latest_period": "2026-12-16", "rows": [
    _row("Managed money net", "WTI crude", "CFTC.WTI.MM_Net", "2026-12-16", -645.0, 5275.0, -150112.0, 0.34, -1.79, 5.3, "2026-12-08", 8),
    _row("Managed money net", "Brent crude (ICE)", "ICE_COT.BRENT.MM_Net", "2026-12-15", 89317.0, -39076.0, -96012.0, -0.95, -1.21, 21.1),
    _row("Open interest", "WTI crude", "CFTC.WTI.OI", "2026-12-16", 1832155.0, -27664.0, -84283.0, -0.56, 0.14, 63.2, "2026-12-08", 8),
    _row("Open interest", "Brent crude (ICE)", "ICE_COT.BRENT.OI", "2026-12-15", 2421473.0, 81516.0, -726286.0, 1.0, 0.03, 78.9)],
    "narrative": {"headline": "2 signals firing: wti_specs_short, brent_specs_short (no contradiction evaluated — 16 of the catalog's conjunctions need legs this panel does not measure)",
                  "quiet_week": False,
                  "lede": "Brent crude (ICE) (open interest) rose by 81,516, to 2,421,473 contracts, leaving it at the 79th percentile of the same-week window across 5 prior years.",
                  "supporting": ["Brent crude (ICE) (managed money net) fell by 39,076, to 89,317 contracts, leaving it at the 21st percentile of the same-week window across 5 prior years.",
                                 "WTI crude (open interest) fell by 27,664 since the report of 2026-12-08, to 1,832,155 contracts, leaving it at the 63rd percentile of the same-week window across 5 prior years.",
                                 "WTI crude (managed money net) rose by 5,275 since the report of 2026-12-08, to -645.0 contracts, leaving it at the 5th percentile of the same-week window across 5 prior years."],
                  "extremes": [], "signals": {"metrics": {"wti_mm_pctl": 3.5, "brent_mm_pctl": 7.3}, "contradictions": [], "contradictions_skipped": 16, "active": [
                      {"id": "wti_specs_short", "severity": "elevated", "trigger": "WTI managed money net positioning percentile of 3.5 is below the 10 threshold"},
                      {"id": "brent_specs_short", "severity": "mild", "trigger": "Brent managed money net positioning percentile of 7.3 is below the 10 threshold"}]}}}


class _Reports:
    """A source that answers the report action with the stand-in above; its catalogue has the two signals' thresholds."""

    def action(self, name, body):
        return _COT if name == "report" else {"schema": {"wti_specs_short": {"threshold": 10}, "brent_specs_short": {"threshold": 10}}}


cot = engine.report(_Reports(), "cot_weekly")
funds, oi = "WTI crude (managed money net)", "WTI crude (open interest)"
checks.append(("a report with a label in two sections keeps both rows, each named with its section",
               cot.values.get(f"{funds}.wow") == 5275.0 and cot.values.get(f"{oi}.wow") == -27664.0
               and cot.values.get(f"{funds}.value") == -645.0 and cot.values.get(f"{oi}.value") == 1832155.0
               and cot.values.get("Brent crude (ICE) (managed money net).wow") == -39076.0
               and not [k for k in cot.values if k.startswith("WTI crude.") or k.startswith("Brent crude (ICE).")],
               str(sorted(k for k in cot.values if "wow" in k))))
checks.append(("its 4 rows give 24 row values and the days to the compared report of the two WTI rows",
               sum(1 for k in cot.values if k.rsplit(".", 1)[-1] in ("value", "wow", "yoy", "move_z", "seasonal_percentile", "level_z")) == 24
               and cot.values.get(f"{funds}.days_to_compared_report") == 8.0 and cot.values.get(f"{oi}.days_to_compared_report") == 8.0
               and not [k for k in cot.values if k.startswith("Brent") and "days_to" in k],
               str(sorted(k for k in cot.values if "days_to" in k))))
said = ("Change on the week measured against the report of 2026-12-08, 8 days before the row's latest (more than one "
        f"report a week), for: {funds}, {oi}.")
checks.append(("the report's text names the report a change is measured from, before the lede",
               said in cot.context and cot.context.index(said) < cot.context.index("Lede:"), cot.context[:260]))
weekly_report = engine.report(source, "eia_weekly")
checks.append(("a report whose labels are all different keeps its names and has no compared report",
               "Crude oil (excl. SPR).wow" in weekly_report.values and not [k for k in weekly_report.values if "days_to" in k]
               and "measured against" not in weekly_report.context, str([k for k in weekly_report.values if "Crude oil" in k][:4])))
# the server's sentences of that report, quoted back, pass; and a sentence of ours with the date the change is from
checks.append(("the headline's counts are values: 2 signals firing, 16 contradictions not evaluated",
               cot.values.get("signals_firing_count") == 2.0 and cot.values.get("contradictions_not_evaluated_count") == 16.0,
               str({k: v for k, v in cot.values.items() if k.endswith("_count")})))
_own = [x.strip() for x in _re.split(r"(?<=[.])\s+(?=[A-Z])", cot.context) if _re.search(r"\d", x) and not x.startswith("Rows:")]
_refused = []
for x in _own + [f"WTI managed money net rose by 5,275 contracts from the report of 2026-12-08, 8 days earlier, to a net short of 645 contracts."]:
    a = DeskAnswer(facts=[], readings=[cot], cites=[cot.key], summary=metrics.tidy(x))
    found = metrics.untraceable_numbers(a) + metrics.direction_problems(a)
    if found:
        _refused.append(f"{x[:70]} -> {found[:2]}")
checks.append((f"the positioning report's text quoted back (headline, lede, funds, open interest, signals): {len(_own) + 1 - len(_refused)} of {len(_own) + 1} pass",
               # 8 since 29 Dec 2026: the sentence that dates each row by its own report (idea 506)
               len(_own) == 8 and not _refused, "; ".join(_refused)[:600]))
# the new values are a count of days and two plain counts: none of them is an amount of the report (the tester's
# review, 21 Dec 2026: with no unit, 8 days passed as "8 contracts" and a count of signals as million barrels)
_as_amounts = ["Funds' net position in WTI crude rose by 8 contracts.",
               "Open interest in Brent crude rose by 16 contracts on the week.",
               "Funds' net position in Brent crude fell by 2 contracts on the week."]
_let = [x for x in _as_amounts if not metrics.untraceable_numbers(DeskAnswer(facts=[], readings=[cot], cites=[cot.key], summary=x))]
checks.append(("the days to the compared report and the two counts are refused as contracts: 3 of 3",
               not _let and cot.value_units.get(f"{funds}.days_to_compared_report") == "days"
               and cot.value_units.get("signals_firing_count") == "1"
               and cot.value_units.get("contradictions_not_evaluated_count") == "1", f"passed: {_let}"))
a = DeskAnswer(facts=[], readings=[cot], cites=[cot.key], summary="2 signals are firing and 16 contradictions could not be evaluated.")
checks.append(("the two counts written as counts pass", not metrics.untraceable_numbers(a), str(metrics.untraceable_numbers(a))[:120]))
# a figure of neither row is still refused
a = DeskAnswer(facts=[], readings=[cot], cites=[cot.key], summary="WTI managed money net rose by 7,030 contracts on the week.")
checks.append(("the two-day change (7,030) is not a value of the report and is refused",
               bool(metrics.untraceable_numbers(a)), str(metrics.untraceable_numbers(a))[:120]))

# 18. the changes reading reads the server's own field names (the tester, 21 Dec 2026). The server's row says
# current_value, prev_value and abs_change; the reading asked for "latest", "previous" and "change" and so had the
# percent change and the z-score as values and no level. A stand-in answer in the server's shape, with the Cushing
# and crude figures of 11 Dec 2026 (Cushing 24,491 to 24,234 thousand barrels on the week).
_CUSH, _CRUDE = "PET.W_EPC0_SAX_YCUOK_MBBL.W", "PET.WCESTUS1.W"
_CHANGES = {"lookback_days": 7, "series_count": 2, "changes": [
    {"series_id": _CUSH, "current_period": "20261211", "current_value": 24234.0, "prev_period": "20261204",
     "prev_value": 24491.0, "abs_change": -257.0, "pct_change": -1.049365, "move_zscore": 0.41, "significance": 1.48,
     "frequency": "W", "periods_back": 1, "days_back": 7},
    {"series_id": _CRUDE, "current_period": "20261211", "current_value": 421840.0, "prev_period": "20261204",
     "prev_value": 423914.0, "abs_change": -2074.0, "pct_change": -0.489250, "move_zscore": 0.33, "significance": 0.65,
     "frequency": "W", "periods_back": 1, "days_back": 7}]}


class _Changes:
    """The frozen data's names and units, and the stand-in above for the changes action."""

    def meta(self, sid):
        return source.meta(sid)

    def action(self, name, body):
        return _CHANGES if name == "changes" else source.action(name, body)


ch = engine.changes(_Changes(), [_CUSH, _CRUDE], 7)
checks.append(("a changes reading has the level, the level before, the change and the days back of each series",
               ch.values.get(f"{_CUSH}.latest") == 24234.0 and ch.values.get(f"{_CUSH}.previous") == 24491.0
               and ch.values.get(f"{_CUSH}.change") == -257.0 and ch.values.get(f"{_CUSH}.days_back") == 7.0
               and ch.values.get(f"{_CRUDE}.change") == -2074.0 and round(ch.values.get(f"{_CUSH}.pct_change"), 4) == -1.0494,
               str({k: v for k, v in ch.values.items() if k.startswith(_CUSH)})))
checks.append(("its levels and changes are in the series' unit, the days in days, the z-score a plain number",
               ch.value_units.get(f"{_CUSH}.change") == "Thousand Barrels" and ch.value_units.get(f"{_CUSH}.latest") == "Thousand Barrels"
               and ch.value_units.get(f"{_CUSH}.days_back") == "days" and ch.value_units.get(f"{_CUSH}.move_zscore") == "1",
               str({k: v for k, v in ch.value_units.items() if k.startswith(_CUSH)})))
_right = "Cushing stocks fell by 257 thousand barrels, 1.05%, to 24,234 thousand barrels from 24,491 on 2026-12-04, 7 days before."
_wrong = {"the change with the wrong direction": "Cushing stocks rose by 257 thousand barrels on the week.",
          "the days as barrels": "Cushing stocks fell by 7 thousand barrels on the week.",
          "the level in another unit": "Cushing stocks stand at 24,234 million barrels."}
a = DeskAnswer(facts=[], readings=[ch], cites=[ch.key], summary=_right)
_found = metrics.untraceable_numbers(a) + metrics.direction_problems(a)
checks.append(("a sentence with the change, its base and its date passes", not _found, str(_found)[:300]))
_let = [k for k, x in _wrong.items()
        if not (metrics.untraceable_numbers(DeskAnswer(facts=[], readings=[ch], cites=[ch.key], summary=x))
                + metrics.direction_problems(DeskAnswer(facts=[], readings=[ch], cites=[ch.key], summary=x)))]
checks.append((f"the change the wrong way, the days as barrels and the level in another unit are refused: {3 - len(_let)} of 3",
               not _let, f"passed: {_let}"))

# 18b. series that do not end on the same day: the server cuts them to their common end and says so; the reading
# must say so too, in a caveat that code adds (the tester, 21 Dec 2026: funds' positions beside weekly stocks were
# compared to 11 Dec while a report of 16 Dec existed, and the older change read as the latest)
_NOTE = "Computed through 2026-12-11 to align series \u2014 CFTC.WTI.MM_Net dropped 2 trailing rows (was through 2026-12-16)."
# 28 Dec 2026: in fewer words, and without the word to the model on how to ask again
_want = ("These series do not end on the same day, so they are compared only up to 2026-12-11: CFTC.WTI.MM_Net "
         "has later values, to 2026-12-16, not in this comparison.")
checks.append(("the server's alignment note becomes a sentence with its two dates", engine.alignment_caveat(_NOTE) == _want
               and engine.alignment_caveat(None) == "" and engine.alignment_caveat("") == ""
               and engine.alignment_caveat("some other wording") == "The server's note on this comparison: some other wording",
               engine.alignment_caveat(_NOTE)))


class _Cut(_Changes):
    def action(self, name, body):
        return dict(_CHANGES, alignment_note=_NOTE) if name == "changes" else source.action(name, body)


cutr = engine.changes(_Cut(), [_CUSH, _CRUDE], 7)
checks.append(("a changes reading cut to a common end says so first in its text and in the caveat code adds",
               cutr.counter == _want and cutr.context.startswith(_want) and ch.counter == "" and "do not end on the same day" not in ch.context,
               f"counter {cutr.counter[:80]!r}; context {cutr.context[:80]!r}"))
a = DeskAnswer(facts=[], readings=[cutr], cites=[cutr.key], summary="The comparison runs to 2026-12-11; funds' positions have a later report, of 2026-12-16, that is not in it.")
checks.append(("its two dates can be written", not metrics.untraceable_numbers(a), str(metrics.untraceable_numbers(a))[:200]))

# 19. the counts and the thresholds of the signals reading carry a unit (the tester, 21 Dec 2026): with none, a value
# is matched on its number alone, and the 13 of "13 signals not evaluated" or the 10 of a percentile rule passed
# as million barrels.
_counts = {k: live.value_units.get(k) for k in engine.SIGNAL_COUNTS if k in live.values}
_thr = {k: live.value_units.get(k) for k in live.values if k.endswith((".threshold", ".low", ".high"))}
checks.append(("every count of the signals reading is a plain number, and every threshold has its metric's unit or none is left without",
               _counts and set(_counts.values()) == {"1"} and _thr and sum(1 for v in _thr.values() if v) >= len(_thr) - 2,
               f"counts {_counts}; thresholds without a unit: {[k for k, v in _thr.items() if not v]}"))
_n = int(live.values["signals_not_evaluated"])
_as_amount = [f"Crude stocks rose by {_n} million barrels on the week.", f"Gasoline stocks are {int(live.values['signals_in_catalogue'])} million barrels above last year."]
_let = [x for x in _as_amount if not metrics.untraceable_numbers(DeskAnswer(facts=[], readings=[live], cites=[live.key], summary=x))]
checks.append(("the signals reading's counts written as million barrels are refused: 2 of 2", not _let, f"passed: {_let}"))
_pct = next((k for k, v in _thr.items() if v == "percent" and live.values[k] >= 5), None)
if _pct:
    x = f"Distillate stocks fell by {live.values[_pct]:g} million barrels."
    found = metrics.untraceable_numbers(DeskAnswer(facts=[], readings=[live], cites=[live.key], summary=x))
    checks.append((f"a percentile rule's threshold ({_pct} = {live.values[_pct]:g}) written as million barrels is refused", bool(found), x))
# a threshold has the unit its metric's catalogue label names, and none where the label names none (on the frozen
# day crude_building's metric had no label at all: the server's own gap, closed there on 21 Dec 2026)
_cat = engine._schema(source)
_rthr = {k: (weekly_report.value_units.get(k), engine.metric_unit((_cat.get(k.rsplit(".", 1)[0]) or {}).get("label") or ""))
         for k in weekly_report.values if k.endswith((".threshold", ".low", ".high"))}
checks.append(("a report's thresholds have their metric's unit too: 4 of its 5 on the frozen day",
               len(_rthr) == 5 and all(got == want for got, want in _rthr.values()) and sum(1 for got, _ in _rthr.values() if got) == 4,
               str(_rthr)))
a = DeskAnswer(facts=[], readings=[live], cites=[live.key],
               summary=f"{int(live.values['signals_evaluated'])} signals were evaluated and {_n} of the catalogue's {int(live.values['signals_in_catalogue'])} were not.")
checks.append(("the counts written as counts pass", not metrics.untraceable_numbers(a), str(metrics.untraceable_numbers(a))[:200]))

# 20. the new datasets of 21 Dec 2026 and a quarter as a date. The Librarian has its own list of datasets (the model
# is given one line about each, and a series outside it is "Unknown series_id"): nuclear outages, the Monthly Energy
# Review and the Dallas Fed Energy Survey were served by Flight and invisible here. And a quarterly period
# ("2026Q4") was not read at all, so the history of a quarterly series came back empty.
import datetime as _dt
from es_agent import sources as _src
_new = ("NUC_STATUS", "TOTAL", "DALLASFED")
checks.append(("the three new datasets are on the list, each with a line for the model",
               all(len(_src.DATASETS.get(k, "")) > 40 for k in _new) and all(f"- {k}: " in _agent.INSTRUCTIONS for k in _new),
               str({k: _src.DATASETS.get(k) for k in _new})))
checks.append(("the list lost nothing: the 24 datasets of before are still there",
               len(_src.DATASETS) >= 27 and all(k in _src.DATASETS for k in ("PET", "NG", "CFTC", "ICE_COT", "AGSI", "INTL", "IEA", "OPEC", "PET_IMPORTS")),
               str(list(_src.DATASETS))))


def _read(x):
    """The date a period is read as, or the refusal."""
    try:
        return _src.parse_period(x)
    except ValueError as e:
        return f"refused: {e}"


def _refused(x):
    return isinstance(_read(x), str)


_q = {"2026Q4": _dt.date(2026, 10, 1), "2026Q1": _dt.date(2026, 1, 1), "2016Q2": _dt.date(2016, 4, 1), "1999Q3": _dt.date(1999, 7, 1)}
checks.append(("a quarter is dated by its first day", {k: _read(k) for k in _q} == _q, str({k: _read(k) for k in _q})))
_old = {"2026-12-16": _dt.date(2026, 12, 16), "20261216": _dt.date(2026, 12, 16), "202610": _dt.date(2026, 10, 1),
        "2026-10": _dt.date(2026, 10, 1), "2026": _dt.date(2026, 1, 1)}
checks.append(("the other forms of a period read as before", {k: _read(k) for k in _old} == _old, str({k: _read(k) for k in _old})))

_not = ("2026Q5", "2026Q0", "2026 Q4", "Q4 2026", "2026Q", "2026Q44", "2026-Q4", "2026q4", "20261", "")
checks.append(("what is not a period is still refused: 10 of 10", all(_refused(x) for x in _not), str([x for x in _not if not _refused(x)])))
_rows = [("2026Q4", 20.1), ("2026Q3", 38.8), ("2031Q1", 5.0), ("2026Q2", None), ("bad", 1.0)]
checks.append(("a quarterly series keeps its values, in order, without a quarter that has not begun",
               _src._clean(_rows, None) == [(_dt.date(2026, 7, 1), 38.8), (_dt.date(2026, 10, 1), 20.1)], str(_src._clean(_rows, None))))
checks.append(("and a start date cuts it like any other series",
               _src._clean(_rows, _dt.date(2026, 8, 1)) == [(_dt.date(2026, 10, 1), 20.1)], str(_src._clean(_rows, _dt.date(2026, 8, 1)))))

# 21. a quarter is written as a quarter (the tester's review of 75d0837, 21 Dec 2026). Once a quarterly value could
# be read, the number check passed only its first day ("20.1 on 2026-10-01" for a survey collected and published in
# December) and refused every way of writing the quarter. A quarterly reading now writes quarters in its own text,
# the check takes the quarter a tool returned ("2026Q4") and refuses its first day with the quarter to write.
from es_agent import clock, periods as _per, readings as _rd
from es_agent.models import Reading as _Reading, SeriesFact as _Fact, SeriesHit as _Hit
checks.append(("a date's quarter, its last day, and a quarterly id",
               [_per.quarter_label(_dt.date(2026, m, 15)) for m in (1, 3, 4, 9, 10, 12)] == ["2026Q1", "2026Q1", "2026Q2", "2026Q3", "2026Q4", "2026Q4"]
               and [_per.quarter_end(_dt.date(2026, m, 1)) for m in (1, 4, 8, 10, 12)] == [_dt.date(2026, 3, 31), _dt.date(2026, 6, 30), _dt.date(2026, 9, 30), _dt.date(2026, 12, 31), _dt.date(2026, 12, 31)]
               and _per.is_quarterly("DALLASFED.DES.ALL.BAC.Q") and not _per.is_quarterly("DALLASFED.BREAKEVEN.NEW.ALL.A")
               and not _per.is_quarterly("PET.RWTC.D") and not _per.all_quarterly([]) and not _per.all_quarterly(["A.Q", "B.M"]), ""))
checks.append(("only the first day of a quarter turns into a quarter in a text",
               _per.as_quarters("From 2021-10-01 to 2026-10-01; low on 2024-07-01; asked 2021-12-21; a month 2026-11-01; mid 2026-04-15; 2026-01-01.")
               == "From 2021Q4 to 2026Q4; low in 2024Q3; asked 2021-12-21; a month 2026-11-01; mid 2026-04-15; 2026Q1.",
               _per.as_quarters("From 2021-10-01 to 2026-10-01; low on 2024-07-01; asked 2021-12-21; a month 2026-11-01; mid 2026-04-15; 2026-01-01.")))
_qr = engine._reading("get_history", "history", {"series_id": "DALLASFED.DES.ALL.BAC.Q"}, "history:DALLASFED.DES.ALL.BAC.Q:5",
                      "Dallas Fed Energy Survey, all firms: Level of business activity: the last 5 years", _dt.date(2026, 10, 1), "index",
                      ["DALLASFED.DES.ALL.BAC.Q"], {"first": 56.0, "latest": 20.1, "low": -8.1, "high": 57.7, "observations": 20.0},
                      "From 2021-10-01 to 2026-10-01. The low was on 2024-07-01.", "first value 2021-10-01", value_units={"first": "index", "latest": "index", "low": "index", "high": "index"})
checks.append(("a quarterly reading writes quarters in its text and says which quarter is the latest",
               _qr.context == "From 2021Q4 to 2026Q4. The low was in 2024Q3." and _qr.note == "Quarterly series: the latest period shown is 2026Q4. first value 2021Q4"
               and _qr.period == _dt.date(2026, 10, 1), f"{_qr.context!r} | {_qr.note!r}"))
_mr = engine._reading("get_history", "history", {"series_id": "TOTAL.PATCPUS.M"}, "history:TOTAL.PATCPUS.M:5", "Products supplied: the last 5 years",
                      _dt.date(2026, 10, 1), "Thousand Barrels per Day", ["TOTAL.PATCPUS.M"], {"latest": 21072.5},
                      "From 2021-10-01 to 2026-10-01.", "first value 2021-10-01")
checks.append(("a monthly reading is left as it was, dates and all", _mr.context == "From 2021-10-01 to 2026-10-01." and _mr.note == "first value 2021-10-01", f"{_mr.context!r} | {_mr.note!r}"))


def _said(x, readings=(), facts=()):
    return metrics.untraceable_numbers(DeskAnswer(facts=list(facts), readings=list(readings), cites=[r.key for r in readings], summary=x))


_ok_q = ["The activity index was 20.1 in 2026Q4.", "It fell from 56.0 in 2021Q4 to 20.1 in 2026Q4.", "The low of the window, -8.1, was in 2024Q3."]
_let = [x for x in _ok_q if _said(x, [_qr])]
checks.append(("a quarter the reading returned may be written: 3 of 3", not _let, str([(x, _said(x, [_qr])) for x in _let])))
_bad_q = ["The activity index was 20.1 on 2026-10-01.", "The activity index was 20.1 in Q4 2026.", "The activity index was 20.1 in the fourth quarter of 2026.",
          "The activity index was 20.1 in December 2026.", "The activity index was 20.1 in 2026Q3.", "The activity index was 20.1 in 2025Q4.",
          "The activity index was 20.1 in 2026q4.", "The low was on 2024-07-01."]
_passed = [x for x in _bad_q if not _said(x, [_qr])]
checks.append(("its first day, a quarter in words and a quarter it did not return are refused: 8 of 8", not _passed, str(_passed)))
_hint = _said("The activity index was 20.1 on 2026-10-01.", [_qr])
checks.append(("the refusal of the first day names the quarter to write", any("2026-10-01" in h and "2026Q4" in h for h in _hint), str(_hint)))
checks.append(("the refusal of Q4 says how a quarter is written",
               any(h.startswith("Q4 ") and "quarter" in h for h in _said("The index was 20.1 in Q4 2026.", [_qr])), str(_said("The index was 20.1 in Q4 2026.", [_qr]))))
checks.append(("a quarter no tool returned is refused as that, once, and a returned one in lower case with the way to write it",
               _said("The index was 20.1 in 2026Q3.", [_qr]) == ["2026Q3 (no tool returned this quarter)"]
               and _said("The index was 20.1 in 2026q4.", [_qr]) == ["2026q4 (write the quarter as the tool returned it: 2026Q4)"],
               str(_said("The index was 20.1 in 2026Q3.", [_qr]) + _said("The index was 20.1 in 2026q4.", [_qr]))))
checks.append(("a contract month and another name with letters keep their own rules",
               bool(_said("The index was 20.1 for M13.", [_qr])) and "quarter" not in str(_said("The index was 20.1 at 95.7MMbbl.", [_qr])),
               str(_said("The index was 20.1 for M13.", [_qr]) + _said("The index was 20.1 at 95.7MMbbl.", [_qr]))))
_qf = _Fact(series_id="DALLASFED.DES.FCST.WTI.AVG.Q", name="Dallas Fed Energy Survey: Survey average year-end WTI oil price", units="USD per barrel",
            latest_period=_dt.date(2026, 10, 1), latest_value=78.83, lookback_days=92, base_period=_dt.date(2026, 7, 1), base_value=88.38,
            change_abs=-9.55, change_pct=-10.805612)
_mf = _Fact(series_id="TOTAL.PATCPUS.M", name="Petroleum products supplied", units="Thousand Barrels per Day", latest_period=_dt.date(2026, 10, 1), latest_value=21072.542)
checks.append(("a quarterly fact: its quarters pass and its first days do not",
               not _said("The firms' average forecast was 78.83 dollars a barrel in 2026Q4, down 9.55 from 88.38 in 2026Q3.", facts=[_qf])
               and bool(_said("The firms' average forecast was 78.83 dollars a barrel on 2026-10-01.", facts=[_qf]))
               and bool(_said("It was 88.38 dollars a barrel on 2026-07-01.", facts=[_qf])), str(_said("The firms' average forecast was 78.83 dollars a barrel in 2026Q4, down 9.55 from 88.38 in 2026Q3.", facts=[_qf]))))
checks.append(("a monthly fact keeps its date, also beside a quarterly fact of the same first day",
               not _said("Products supplied were 21,072.542 thousand barrels per day on 2026-10-01.", facts=[_mf])
               and not _said("Products supplied were 21,072.542 thousand barrels per day on 2026-10-01; the forecast was 78.83 dollars a barrel in 2026Q4.", facts=[_mf, _qf])
               and bool(_said("Products supplied were 21,072.542 thousand barrels per day in 2026Q4.", facts=[_mf])),
               str(_said("Products supplied were 21,072.542 thousand barrels per day on 2026-10-01; the forecast was 78.83 dollars a barrel in 2026Q4.", facts=[_mf, _qf]))))
_qhit = _Hit(series_id="DALLASFED.DES.ALL.BAC.Q", name="Level of business activity", units="index", frequency="Q")
_obs = metrics.latest_obs(_qhit, [(_dt.date(2026, 7, 1), 38.8), (_dt.date(2026, 10, 1), 20.1)])
_chg = metrics.change_over(_qhit, [(_dt.date(2026, 7, 1), 38.8), (_dt.date(2026, 10, 1), 20.1)], 92)
_mobs = metrics.latest_obs(_Hit(series_id="TOTAL.PATCPUS.M", name="x", units="u", frequency="M"), [(_dt.date(2026, 10, 1), 1.0)])
checks.append(("get_latest and get_change give the model the quarter of a quarterly series, and nothing for another",
               _obs.period_label == "2026Q4" and (_chg.latest_label, _chg.base_label) == ("2026Q4", "2026Q3") and _mobs.period_label == "", f"{_obs} | {_chg}"))


class _Lake:
    """Three series for the stale caveat: a quarterly one two quarters back, one three back, and a monthly one."""
    rows = {"X.CUR.Q": ("Q", [(_dt.date(2026, 4, 1), 1.0)]), "X.OLD.Q": ("Q", [(_dt.date(2025, 10, 1), 1.0)]),
            "X.MON.M": ("M", [(_dt.date(2026, 5, 1), 1.0)]),
            # a daily series that ended 899 days before 21 Dec 2026, one that ended 901 days before, one that ended
            # in 2019 after a long life, an annual one of 2015, and a daily one that is current
            "X.D899.D": ("D", [(_dt.date(2024, 7, 5), 1.0)]), "X.D901.D": ("D", [(_dt.date(2024, 7, 3), 1.0)]),
            "X.LONG.D": ("D", [(_dt.date(2010, 1, 4), 1.0), (_dt.date(2019, 6, 28), 2.0)]),
            "X.Y2015.A": ("A", [(_dt.date(2015, 1, 1), 1.0)]), "X.NOW.D": ("D", [(_dt.date(2026, 12, 18), 1.0)])}

    def meta(self, sid):
        return _Hit(series_id=sid, name=sid, units="u", frequency=self.rows[sid][0]) if sid in self.rows else None

    def history(self, sid, start=None):
        return [(d, v) for d, v in self.rows[sid][1] if start is None or d >= start]


_was = clock.today
clock.today = lambda: _dt.date(2026, 12, 21)
try:
    _s_cur, _s_old, _s_mon = (_rd.stale_inputs(_Lake(), [s]) for s in ("X.CUR.Q", "X.OLD.Q", "X.MON.M"))
    _s_ended = {s: _rd.stale_inputs(_Lake(), [s]) for s in ("X.D899.D", "X.D901.D", "X.LONG.D", "X.Y2015.A", "X.NOW.D")}
    _s_all = _rd.stale_inputs(_Lake(), ["X.NOW.D", "X.D901.D", "X.LONG.D"])
finally:
    clock.today = _was
# A series that ended long ago gets the sentence however long ago: until 22 Dec 2026 only the last 900 days were read
# and a series with no row there was passed over, so the older number went out with no caveat at all (the tester:
# PET.RCLC1.D, last value 2024-04-05, with verify reading a latest value over the whole series).
checks.append(("a series that ended 899 days ago and one that ended 901 days ago both get the caveat, with their own date",
               _s_ended["X.D899.D"] == "Not current as of 2026-12-21: the X daily series ends on 2024-07-05 (899 days ago)."
               and _s_ended["X.D901.D"] == "Not current as of 2026-12-21: the X daily series ends on 2024-07-03 (901 days ago).",
               str((_s_ended["X.D899.D"], _s_ended["X.D901.D"]))))
checks.append(("so do a daily series that ended in 2019 and an annual one of 2015; a current series gets none, alone or beside them",
               _s_ended["X.LONG.D"] == "Not current as of 2026-12-21: the X daily series ends on 2019-06-28 (2733 days ago)."
               and _s_ended["X.Y2015.A"] == "Not current as of 2026-12-21: the X yearly series ends on 2015-01-01 (4372 days ago)."
               and _s_ended["X.NOW.D"] == ""
               and _s_all == "Not current as of 2026-12-21: the X daily series ends on 2019-06-28 (2733 days ago); the X daily series ends on 2024-07-03 (901 days ago).",
               str((_s_ended["X.LONG.D"], _s_ended["X.Y2015.A"], _s_ended["X.NOW.D"], _s_all))))
checks.append(("a quarter's age counts from its last day: 2026Q2 read on 21 Dec is not flagged (174 days; from its first day, 264)", _s_cur == "", _s_cur))
checks.append(("an older quarter is flagged by its name and the days since it ended",
               _s_old == "Not current as of 2026-12-21: the X quarterly series ends with 2025Q4 (that quarter ended 355 days ago).", _s_old))
checks.append(("a monthly series is flagged as before, by its date",
               _s_mon == "Not current as of 2026-12-21: the X monthly series ends on 2026-05-01 (234 days ago).", _s_mon))

# 22. three questions on the new data went on the page (21 Dec 2026), each with a case in the suite.
# (a) A quarter in words stays refused even when a returned NAME holds it. The Dallas Fed's forecast series is named
# "(survey year's year-end in Q1-Q3 surveys, next year's in Q4 surveys)". Letting the name's word pass was tried
# and taken back the same day (the tester): with that name in the answer, "78.83 in Q1" passed for a 2026Q4 value.
# The stand-in model leaves such a remark out of the name it writes.
from es_agent import scripted as _scr
_name = _qf.name + " (survey year's year-end in Q1-Q3 surveys, next year's in Q4 surveys)"
_nf = _qf.model_copy(update={"name": _name})
_wrong_q = ["The average year-end forecast peaked at 88.38 dollars a barrel in Q4.", "The forecast was 78.83 dollars a barrel in Q1.",
            "In Q3 the forecast was 88.38 dollars a barrel.", "The forecast was 78.83 dollars a barrel in the Q3 survey.",
            "It was 88.38 dollars a barrel in Q4 surveys.", _name + " was 78.83 USD per barrel in 2026Q4."]
_let = [x for x in _wrong_q if not _said(x, facts=[_nf])]
checks.append(("a quarter word of a returned name dates nothing, and the name's own remark cannot be quoted: 6 of 6 refused", not _let, str(_let)))
checks.append(("the quarter as the tool gave it still passes beside that name", not _said("The average was 78.83 USD per barrel in 2026Q4, down 9.55 from 88.38 in 2026Q3.", facts=[_nf]),
               str(_said("The average was 78.83 USD per barrel in 2026Q4, down 9.55 from 88.38 in 2026Q3.", facts=[_nf]))))
checks.append(("the stand-in writes such a name without its remark, and any other name whole",
               _scr._said(_name) == _qf.name and _scr._said(_name + ", last 3 years") == _qf.name + ", last 3 years"
               and _scr._said("WTI crude oil futures M1 (1st nearby, NYMEX CL)") == "WTI crude oil futures M1 (1st nearby, NYMEX CL)"
               and _scr._said("U.S. Ending Stocks of Crude Oil (Q4 revision) and more (kept)") == "U.S. Ending Stocks of Crude Oil and more (kept)",
               _scr._said(_name)))
# (b) The cases were recorded a month after the recording's day, so what they read was ADDED to it
# (RecordingSource.merge_into). Nothing that was there may change, and "the latest" must be the recording's day.
import json as _json2, os as _os2, tempfile as _tmp
from es_agent.sources import RecordingSource as _Rec, request_key as _rk
_dir = _tmp.mkdtemp()
_path = _os2.path.join(_dir, "series.json")
_json2.dump({"as_of": "2026-11-21", "meta": [{"series_id": "OLD.A.D", "name": "old", "units": "u", "frequency": "D"}],
             "data": {"OLD.A.D": [["2026-11-16", 1.0], ["2026-11-17", 2.0]]},
             "actions": {_rk("seasonal", {"series": "OLD.A.D"}): {"current_value": 2.0}}, "snapshot": {"kept": True}}, open(_path, "w"))
_rec = _Rec(None)
_rec._meta = {"OLD.A.D": _Hit(series_id="OLD.A.D", name="CHANGED", units="u", frequency="D"), "NEW.B.D": _Hit(series_id="NEW.B.D", name="new", units="u", frequency="D")}
_rec._data = {"OLD.A.D": {_dt.date(2026, 11, 17): 9.0, _dt.date(2026, 11, 20): 3.0}, "NEW.B.D": {_dt.date(2026, 11, 21): 10.89, _dt.date(2026, 11, 20): 10.5}}
_rec._actions = {_rk("seasonal", {"series": "OLD.A.D"}): {"current_value": 99.0},
                 _rk("seasonal", {"series": "NEW.B.D", "end": "2026-11-21"}): {"current_value": 10.89},
                 _rk("seasonal", {"series": "NEW.B.D"}): {"current_value": 4.23},
                 _rk("percentile", {"series": "NEW.B.D"}): {"percentile": 50.0}}
_was = clock.today
clock.today = lambda: _dt.date(2026, 11, 21)
try:
    _added = _rec.merge_into(_path)
    clock.today = lambda: _dt.date(2026, 12, 21)
    try:
        _rec.merge_into(_path)
        _late = "no refusal"
    except ValueError as e:
        _late = str(e)
finally:
    clock.today = _was
_doc = _json2.load(open(_path))
checks.append(("adding to a recording leaves what was there: the old series' rows, its name, its request's answer, the day, the snapshot",
               _doc["data"]["OLD.A.D"] == [["2026-11-16", 1.0], ["2026-11-17", 2.0]] and _doc["meta"][1]["name"] == "old"
               and _doc["actions"][_rk("seasonal", {"series": "OLD.A.D"})] == {"current_value": 2.0}
               and _doc["as_of"] == "2026-11-21" and _doc["snapshot"] == {"kept": True}, str(_doc)[:300]))
checks.append(("a new series and its requests are added, in order",
               _doc["data"]["NEW.B.D"] == [["2026-11-20", 10.5], ["2026-11-21", 10.89]] and [m["series_id"] for m in _doc["meta"]] == ["NEW.B.D", "OLD.A.D"]
               and _doc["actions"][_rk("percentile", {"series": "NEW.B.D"})] == {"percentile": 50.0}
               and (_added["series"], _added["rows"], _added["meta"], _added["actions"], _added["series_left_as_recorded"]) == (1, 2, 1, 3, 1), str(_added)))
checks.append(("a request for 'the latest' gets the answer of the recording's day, not of the day it was added",
               _doc["actions"][_rk("seasonal", {"series": "NEW.B.D"})] == {"current_value": 10.89} and _added["dated_for_undated"] == 1,
               str(_doc["actions"][_rk("seasonal", {"series": "NEW.B.D"})])))
checks.append(("on another day than the recording's, nothing is added", "set LIBRARIAN_TODAY" in _late, _late))

# 23. the Dallas Fed survey beside WTI futures (get_shale_survey, 21 Dec 2026). Two views, each a reading computed
# here from the series: what firms need to drill a new well against the price now and a year ahead, and what they
# forecast for WTI at a year's end against the futures contract for that year-end. Checked: the arithmetic, worked
# out again below from the series alone; the year a forecast is for; that a reading rebuilds only under its own key;
# what the answer may and may not write about it; the cases with no contract to compare with; the sheets.
from es_agent import excel as _xl
from es_agent.verify import verify as _verify


class _Changed:
    """The frozen data with some series hidden, cut off after a day, or replaced."""

    def __init__(self, inner, hide=(), cut=None, put=None):
        self.inner, self.hide, self.cut, self.put = inner, set(hide), cut or {}, put or {}

    def meta(self, sid):
        return None if sid in self.hide else self.inner.meta(sid)

    def history(self, sid, start=None):
        if sid in self.hide:
            return []
        rows = self.put[sid] if sid in self.put else self.inner.history(sid)
        # as every real source: nothing dated after today
        return [(d, v) for d, v in rows if (start is None or d >= start) and d <= clock.today() and (sid not in self.cut or d <= self.cut[sid])]

    def search(self, *a, **k):
        return self.inner.search(*a, **k)

    def action(self, *a, **k):
        return self.inner.action(*a, **k)

    def snapshot(self):
        return self.inner.snapshot()


def _near(got: dict, want: dict) -> bool:
    return set(got) == set(want) and all(abs(got[k] - want[k]) < 1e-6 for k in want)


_M1, _M12 = dict(source.history("NYMEX.WTI.M1.D")), dict(source.history("NYMEX.WTI.M12.D"))
_new, _run = source.history("DALLASFED.BREAKEVEN.NEW.ALL.A"), dict(source.history("DALLASFED.BREAKEVEN.EXISTING.ALL.A"))
_day = max(set(_M1) & set(_M12))
_yr, _nw = _new[-1]
_sb = _rd.survey(source, "breakeven")
_want_b = {"wti_front": _M1[_day], "wti_year_ahead": _M12[_day], "new_well": _nw, "existing_wells": _run[_yr],
           "front_minus_new_well": _M1[_day] - _nw, "year_ahead_minus_new_well": _M12[_day] - _nw,
           "front_minus_existing_wells": _M1[_day] - _run[_yr], "year_ahead_minus_existing_wells": _M12[_day] - _run[_yr],
           "survey_years": len(_new), "earlier_years_higher": sum(v > _nw for _, v in _new[:-1]), "new_well_a_year_earlier": _new[-2][1]}
checks.append(("the breakeven view is the arithmetic of its series: two futures on one day, two survey prices, four gaps",
               _sb is not None and _sb.period == _day and _sb.key == f"survey:breakeven:{_yr.year}" and _near(_sb.values, _want_b)
               and _sb.series_ids == ["NYMEX.WTI.M1.D", "NYMEX.WTI.M12.D", "DALLASFED.BREAKEVEN.NEW.ALL.A", "DALLASFED.BREAKEVEN.EXISTING.ALL.A"],
               str(_sb and (_sb.key, _sb.period, _sb.values))))
_F = "DALLASFED.DES.FCST.WTI"
_avg = source.history(f"{_F}.AVG.Q")
_qd, _fa = _avg[-1]
_part = {k: dict(source.history(f"{_F}.{c}.Q"))[_qd] for k, c in (("forecast_count", "N"), ("forecast_low", "MIN"), ("forecast_high", "MAX"), ("spot_when_surveyed", "REF"))}
_ct = dict(source.history("NYMEX.WTI.2027-12.D"))
_fday = max(set(_M1) & set(_ct))
_sf = _rd.survey(source, "forecast")
_want_f = dict(_part, forecast_average=_fa, forecast_minus_spot_when_surveyed=_fa - _part["spot_when_surveyed"], year_end_contract=_ct[_fday],
               forecast_minus_year_end_contract=_fa - _ct[_fday], wti_front=_M1[_fday], forecast_minus_front=_fa - _M1[_fday])
checks.append(("the forecast view is the arithmetic of its series: the survey's five figures of one quarter, the contract and the front month on one day, three gaps",
               _sf is not None and _qd == _dt.date(2026, 10, 1) and _sf.period == _fday and _sf.key == "survey:forecast:2026Q4:2027" and _near(_sf.values, _want_f)
               and _sf.series_ids[:2] == ["NYMEX.WTI.2027-12.D", "NYMEX.WTI.M1.D"] and set(_sf.series_ids[2:]) == set(_rd.SURVEY_FORECAST.values()),
               str(_sf and (_sf.key, _sf.period, _sf.values))))
checks.append(("a forecast is for the end of the survey's own year in its first three surveys, of the next year in the fourth; the contract is that year's last month",
               [_rd.survey_target_year(_dt.date(2026, m, 1)) for m in (1, 4, 7, 10)] == [2026, 2026, 2026, 2027]
               and [_rd.survey_target_year(_dt.date(y, 10, 1)) for y in (2017, 2025)] == [2018, 2026] and _rd.year_end_contract(2027) == "NYMEX.WTI.2027-12.D",
               str([_rd.survey_target_year(_dt.date(2026, m, 1)) for m in (1, 4, 7, 10)])))
checks.append(("the title says which year-end and which contract; the text writes no bare year and no contract month (a number in it would be quotable)",
               "the end of 2027" in _sf.title and "2026Q4 survey" in _sf.title and "the 2027-12 futures contract" in _sf.title
               and "the end of 2027" in _sf.note and "the end of the next year" in _sf.context
               and not _re.search(r"(?<![\d-])20\d\d(?![\d-]|Q)", _sf.context) and "the 2026 survey" in _sb.title
               and not _re.search(r"(?<![\d-])20\d\d(?![\d-])", _sb.context), f"{_sf.title!r} | {_sf.context!r} | {_sb.context!r}"))
checks.append(("the text does not call the newest day's futures prices settlements, and the note says they are not final",
               "settled" not in _sb.context and "settled" not in _sf.context and "front-month WTI was at" in _sb.context
               and "the futures contract for that year-end was at" in _sf.context and "The front-month contract was at" in _sf.context
               and _sb.note.endswith(_rd.NOT_FINAL) and _sf.note.endswith(_rd.NOT_FINAL) and "before the exchange's final settlement" in _rd.NOT_FINAL,
               f"{_sb.context!r} | {_sf.note[-200:]!r}"))
_again = [_rd.compute(source, r.key) for r in (_sb, _sf)]
checks.append(("each view rebuilds from its key: the same values, text and day",
               all(a is not None and a.values == r.values and a.context == r.context and a.period == r.period and a.note == r.note
                   for a, r in zip(_again, (_sb, _sf))), ""))
_other = ("survey:breakeven:2025", "survey:breakeven:2027", "survey:breakeven", "survey:forecast:2026Q3:2026", "survey:forecast:2026Q4:2026",
          "survey:forecast:2026Q4:2028", "survey:forecast:2025Q4:2027", "survey:forecast", "survey:rigs:2026", "survey:")
_built = [k for k in _other if _rd.compute(source, k) is not None]
checks.append(("a key of another survey year, quarter or year-end rebuilds nothing: 10 of 10", not _built, str(_built)))
_units = [_rd.default_units(r) for r in (_sb, _sf)]
checks.append(("every price and gap is in dollars a barrel; the counts carry no unit",
               all(u == {k: "USD per barrel" for k in r.values if k not in ("survey_years", "earlier_years_higher", "forecast_count")}
                   for u, r in zip(_units, (_sb, _sf))), str(_units)))
for _r, _u in zip((_sb, _sf), _units):
    _r.value_units = _u


def _answer_of(readings, summary="The tables show it."):
    return DeskAnswer(facts=[], readings=list(readings), cites=[r.key for r in readings], summary=summary)


checks.append(("the independent check passes both readings as they are", _verify(_answer_of([_sb, _sf]), source) == [],
               str(_verify(_answer_of([_sb, _sf]), source))))
_p1 = _sf.model_copy(update={"values": dict(_sf.values, forecast_average=_sf.values["forecast_average"] + 1)})
_p2 = _sf.model_copy(update={"context": _sf.context.replace("above", "below", 1)})
_p3 = _sf.model_copy(update={"key": "survey:forecast:2026Q4:2028"})
_p4 = _sb.model_copy(update={"values": dict(_sb.values, front_minus_new_well=_sb.values["front_minus_new_well"] + 0.5)})
_p5 = _sb.model_copy(update={"key": "survey:breakeven:2025"})
_p6 = _sf.model_copy(update={"period": _sf.period - _dt.timedelta(days=1)})
_missed = [n for n, r in (("a forecast one dollar higher", _p1), ("a text that says below for above", _p2), ("a key for another year-end", _p3),
                           ("a margin half a dollar wider", _p4), ("a key of another survey year", _p5), ("the day before", _p6))
           if not any("differs from source" in x for x in _verify(_answer_of([r]), source))]
checks.append(("a planted value, text, key or day is found by the independent check: 6 of 6", not _missed, str(_missed)))


def _wrong(text, *readings):
    a = _answer_of(readings, text)
    return metrics.untraceable_numbers(a) + metrics.direction_problems(a)


_fv, _bv = _sf.values, _sb.values
_gap_c, _gap_f, _gap_s = _fv["forecast_minus_year_end_contract"], abs(_fv["forecast_minus_front"]), abs(_fv["forecast_minus_spot_when_surveyed"])
_may = [
    (_sf, f"Oil executives expect WTI at {_fv['forecast_average']:.2f} dollars a barrel at the end of 2027: the average of {_fv['forecast_count']:.0f} forecasts "
          f"in the 2026Q4 survey, which ran from {_fv['forecast_low']:.2f} to {_fv['forecast_high']:.2f}. The market does not agree: the 2027-12 futures contract "
          f"settled at {_fv['year_end_contract']:.2f} on {_sf.period}, {_gap_c:.2f} below the firms' average."),
    (_sf, f"For year-end 2027 the firms' average forecast is {_fv['forecast_average']:.2f} USD per barrel, {_gap_f:.2f} below the front-month future at {_fv['wti_front']:.2f}."),
    (_sf, f"WTI was at {_fv['spot_when_surveyed']:.2f} while the survey was collected, so the firms' average was {_gap_s:.2f} below the price they saw."),
    (_sf, f"The firms' forecast of {_fv['forecast_average']:.2f} is {_gap_c:.2f} above the 2027-12 contract."),
    (_sf, f"The {_fv['forecast_count']:.0f} firms forecast ${_fv['forecast_average']:.2f} a barrel for the end of 2027."),
    (_sb, f"Yes. Front-month WTI settled at {_bv['wti_front']:.2f} dollars a barrel on {_sb.period}, {_bv['front_minus_new_well']:.2f} above the {_bv['new_well']:.2f} "
          f"that firms in the 2026 survey said they need to drill a new well. The contract a year ahead, at {_bv['wti_year_ahead']:.2f}, is {_bv['year_ahead_minus_new_well']:.2f} above it."),
    (_sb, f"The new-well price of {_bv['new_well']:.2f} is the highest of the survey's {_bv['survey_years']:.0f} yearly readings, up from {_bv['new_well_a_year_earlier']:.2f} a year "
          f"earlier; existing wells need {_bv['existing_wells']:.2f}, and the front month is {_bv['front_minus_existing_wells']:.2f} above that."),
]
# every gap the right way round, in the reading's own words and in a reader's (the tester's S1: the check must know
# the words a sentence uses for each side, or it judges none of them)
_may += [
    (_sf, f"The 2027-12 contract is {_gap_c:.2f} below the firms' average."),
    (_sf, f"The 2027-12 contract, at {_fv['year_end_contract']:.2f}, is {_gap_c:.2f} below what the firms expect."),
    (_sf, f"The contract is {_gap_c:.2f} below the year-end forecast of the firms."),
    (_sf, f"The executives' average forecast of {_fv['forecast_average']:.2f} is {_gap_c:.2f} above the futures market's price for that year-end."),
    (_sf, f"Front-month WTI is {_gap_f:.2f} above the firms' average."),
    (_sf, f"The firms' average was {_gap_s:.2f} below the price they saw."),
    (_sf, f"The firms' average of {_fv['forecast_average']:.2f} was {_gap_s:.2f} below WTI while the survey was collected."),
    (_sf, f"WTI while the survey was collected was {_gap_s:.2f} above the firms' average."),
    (_sf, f"The firms' average was {_gap_s:.2f} below where WTI stood when the firms answered."),
    # the people of the survey are on both sides of this one: before "saw" they are its subject, and "saw" decides
    # (the tester's review of 3240c12); everywhere else they are words of their own side (its review of e4e3062)
    (_sf, f"The firms' average was {_gap_s:.2f} below the price the firms saw."),
    (_sf, f"The firms' average was {_gap_s:.2f} below what the firms saw while answering."),
    (_sf, f"The market prices the end of 2027 {_gap_c:.2f} below the firms."),
    # ... and the forecast's own words come before a word of the other side later in the sentence
    (_sf, f"WTI was {_gap_s:.2f} above what the firms expected when surveyed."),
    (_sf, f"The 2027-12 contract is {_gap_c:.2f} below what producers expect."),
    (_sf, f"The front month is {_gap_f:.2f} above the executives' call for the end of 2027."),
    (_sf, f"WTI stood {_gap_s:.2f} above the producers' average when they answered."),
    (_sf, f"The firms' average is {_gap_c:.2f} above what the futures market pays for the end of 2027."),
    (_sb, f"Front-month WTI is {_bv['front_minus_new_well']:.2f} above what producers need to drill."),
    # the forecast's own words, with no person in the phrase and a word of the other side after them
    (_sf, f"WTI was {_gap_s:.2f} above the survey's average when it was collected."),
    (_sf, f"The 2027-12 contract is {_gap_c:.2f} below what they expect of the market."),
    (_sb, f"The price a year ahead is {_bv['year_ahead_minus_new_well']:.2f} above what firms need."),
    (_sb, f"The new-well price is {_bv['front_minus_new_well']:.2f} below the front month."),
    (_sb, f"The price a year ahead is {_bv['year_ahead_minus_existing_wells']:.2f} above what existing wells need for their operating expenses."),
]
_stopped = [(t, _wrong(t, r)) for r, t in _may if _wrong(t, r)]
checks.append(("what an answer may write of a survey reading: the year-end, the quarter, the contract month, the gaps with their side: 30 of 30",
               not _stopped, str(_stopped)[:400]))
_may_not = [
    (_sf, f"Firms expect {_fv['forecast_average']:.2f} dollars a barrel at the end of 2026."),          # the wrong year-end
    (_sf, f"Firms expect {_fv['forecast_average']:.2f} dollars a barrel at the end of 2028."),          # a year no tool returned
    (_sf, f"In the Q4 2026 survey firms expect {_fv['forecast_average']:.2f} dollars a barrel."),      # a quarter in words
    (_sf, f"The December 2027 contract settled at {_fv['year_end_contract']:.2f}."),                    # a month name
    (_sf, f"The 2025Q4 survey put WTI at {_fv['forecast_average']:.2f} dollars."),                      # a quarter no tool returned
    (_sf, "WTI could reach 2027 dollars a barrel."),                                                     # the key's year as a price
    (_sf, "WTI could reach 2027."),
    (_sf, f"The 2027-12 contract is {_gap_c:.2f} above the firms' forecast."),                           # the gap the wrong way round
    (_sf, f"The firms' forecast is {_gap_c:.2f} below the 2027-12 contract."),
    (_sf, "The firms' average is 9.99 above the contract."),                                             # a gap no tool returned
    (_sf, f"Firms expect {_fv['forecast_average']:.2f} percent."),                                       # a price as a percent
    (_sf, f"WTI could rise by {_fv['forecast_count']:.0f} dollars."),                                    # the count of forecasts as a price
    (_sf, f"The 2027-11 contract settled at {_fv['year_end_contract']:.2f}."),                           # a contract month no tool returned
    (_sf, "WTI could reach 12 dollars."),                                                                # the 12 of 2027-12 as a price
    (_sf, "Funds hold 12 contracts."),                                                                   # ... and as a position
    (_sf, "WTI is at 2027-12 dollars."),                                                                 # the month with a currency
    (_sf, "WTI is at $2027-12 contract."),
    (_sf, "Funds hold 2027-12 million contracts."),                                                      # ... with a scale
    (_sf, "Funds trade 2027-12 contracts per day."),                                                     # ... as a rate
    # each gap the wrong way round, in the words the reading's own text uses for its sides (the tester's S1)
    (_sf, f"The 2027-12 contract is {_gap_c:.2f} above the firms' average."),
    (_sf, f"The 2027-12 contract, at {_fv['year_end_contract']:.2f}, is {_gap_c:.2f} above what the firms expect."),
    (_sf, f"The futures contract for that year-end is {_gap_c:.2f} above the executives' average forecast of {_fv['forecast_average']:.2f}."),
    (_sf, f"The firms' average is {_gap_c:.2f} below the futures market."),
    (_sf, f"Front-month WTI is {_gap_f:.2f} below the firms' average."),
    (_sf, f"The firms' average is {_gap_f:.2f} above the front-month contract."),
    (_sf, f"The firms' average was {_gap_s:.2f} above the price they saw."),
    (_sf, f"The firms' average of {_fv['forecast_average']:.2f} was {_gap_s:.2f} above WTI while the survey was collected."),
    (_sf, f"WTI while the survey was collected was {_gap_s:.2f} below the firms' average."),
    (_sf, f"The firms' average was {_gap_s:.2f} above where WTI stood when the firms answered."),
    (_sf, f"The firms' average was {_gap_s:.2f} above the price the firms saw."),
    (_sf, f"The market prices the end of 2027 {_gap_c:.2f} above the firms."),                           # no side word but the people
    # a survey person and then a word of the OTHER side: the person decides (the tester's review of e4e3062)
    (_sf, f"The 2027-12 contract trades {_gap_c:.2f} above the executives' view of the market."),
    (_sf, f"The 2027-12 contract is {_gap_c:.2f} above what producers see in the futures market."),
    (_sf, f"The front month is {_gap_f:.2f} below the firms' view of the futures price."),
    (_sf, f"WTI was {_gap_s:.2f} below the executives' call when they answered."),
    (_sf, f"The 2027-12 contract is {_gap_c:.2f} above what the firms saw."),                           # "saw" is no side of this gap
    (_sb, f"Front-month WTI is {_bv['front_minus_new_well']:.2f} below what producers need."),
    (_sb, f"The front month is {_bv['front_minus_new_well']:.2f} below what producers say they need for a new well."),
    (_sf, f"The front month is {_gap_f:.2f} below the executives."),
    (_sf, f"WTI stood {_gap_s:.2f} below the firms' average while they answered."),
    (_sb, f"The price a year ahead is {_bv['year_ahead_minus_new_well']:.2f} below what firms need."),
    (_sb, f"The new-well price is {_bv['front_minus_new_well']:.2f} above the front month."),
    (_sb, f"The price a year ahead is {_bv['year_ahead_minus_new_well']:.2f} below what a new well needs."),
    (_sb, f"The front month is {_bv['front_minus_existing_wells']:.2f} below what existing wells need."),
    (_sb, f"WTI is {_bv['front_minus_new_well']:.2f} below the new-well breakeven."),                    # the margin the wrong way
    (_sb, f"Firms in the 2025 survey need {_bv['new_well']:.2f} dollars."),                              # the wrong survey year
    (_sb, "WTI could fall to 2026 dollars."),                                                            # the survey year as a price
    (_sb, f"WTI could fall by {_bv['survey_years']:.0f} dollars a barrel."),                             # the count of years as a price
    (_sb, "The new-well price is 70.00 dollars a barrel."),                                              # a number no tool returned
]
_let_by = [t for r, t in _may_not if not _wrong(t, r)]
checks.append(("and what it may not: another year-end, a quarter in words, a month name, a count or a year as a price, a gap the wrong way round: 49 of 49",
               not _let_by, str(_let_by)))
# "the 2027-12 contract" names a contract: until this change the word contract read as the unit of a position and the
# phrase was refused for every futures reading, the Brent-WTI spread on futures among them
_fs = _rd.futures_spread(source)
_ym = _fs.series_ids[0].split(".")[-2]
_fs.value_units = _rd.default_units(_fs)
checks.append(("a contract month a tool returned may be written with the word contract, for any futures reading; a month it did not return may not",
               not _wrong(f"Both legs are the {_ym} contract, and Brent is {_fs.values['brent_minus_wti']:.2f} above WTI.", _fs)
               and not _wrong(f"The {_ym} contracts of Brent and WTI are {_fs.values['brent_minus_wti']:.2f} apart.", _fs)
               and bool(_wrong(f"Both legs are the {_rd._add_months(_ym, 1)} contract.", _fs)) and bool(_wrong("Funds hold 12 contracts.", _fs)),
               str(_wrong(f"Both legs are the {_ym} contract, and Brent is {_fs.values['brent_minus_wti']:.2f} above WTI.", _fs))))
# ... and a delivery month in a reading's own text is a name there too: its year is no quantity
_arb = _rd.arbitrage(source, "us_crude_to_europe")
_arb.value_units = _rd.default_units(_arb)
_yr_of = _ym.split("-")[0]
checks.append(("the year of a delivery month written in a reading's text cannot be quoted as a price, and the month still names its contract",
               _ym in _fs.context and _ym in _arb.context
               and all(bool(_wrong(t, r)) for r in (_fs, _arb) for t in (f"WTI could reach {_yr_of} dollars a barrel.", f"WTI could reach {_yr_of}."))
               and not _wrong(f"The {_ym} futures spread was {_fs.values['brent_minus_wti']:.2f}.", _fs),
               str([(t, _wrong(t, r)) for r in (_fs, _arb) for t in (f"WTI could reach {_yr_of} dollars a barrel.", f"The {_ym} futures spread was {_fs.values['brent_minus_wti']:.2f}.")])))
# the note names the delivery month of the 12th nearby contract only when the data shows which it is
_labelled = _rd.survey(_Changed(source, put={"NYMEX.WTI.2027-11.D": [(_day, _M12[_day])]}), "breakeven")
checks.append(("the month of the contract a year ahead is named when a dated contract settled at its price that day, and not otherwise",
               "the 12th nearby month (2027-11 delivery) as the price a year ahead" in _labelled.note
               and "the 12th nearby month as the price a year ahead" in _rd.survey(_Changed(source, hide=["NYMEX.WTI.2027-11.D"]), "breakeven").note,
               _labelled.note[-120:]))
# no contract to compare with: the year-end contract has stopped trading, or is not in the data
_gone = _Changed(source, cut={"NYMEX.WTI.2027-12.D": _fday - _dt.timedelta(days=20)})
_absent = _Changed(source, hide=["NYMEX.WTI.2027-12.D"])
_ng, _na = _rd.survey(_gone, "forecast"), _rd.survey(_absent, "forecast")
checks.append(("with no year-end contract trading the forecast is given without that gap, and the reading says why",
               all(r is not None and "year_end_contract" not in r.values and "forecast_minus_year_end_contract" not in r.values
                   and "NYMEX.WTI.2027-12.D" not in r.series_ids and abs(r.values["forecast_minus_front"] - (_fa - _M1[_fday])) < 1e-6
                   and "is not trading, so no gap to it is given" in r.context and r.title.endswith("against WTI futures") for r in (_ng, _na))
               and f"last settled on {max(d for d in _ct if d <= _fday - _dt.timedelta(days=20))} and no longer trades" in _ng.note
               and "is not in the data" in _na.note, str(_ng and (_ng.values, _ng.note[-200:]))))
_q3 = _Changed(source, cut={sid: _dt.date(2026, 7, 1) for sid in _rd.SURVEY_FORECAST.values()})
_s3 = _rd.survey(_q3, "forecast")
_c26 = dict(source.history("NYMEX.WTI.2026-12.D"))
checks.append(("a third-quarter survey is for the end of its own year, against that year's last contract",
               _s3 is not None and _s3.key == "survey:forecast:2026Q3:2026" and "the end of 2026" in _s3.title and "the end of the same year" in _s3.context
               and _s3.series_ids[0] == "NYMEX.WTI.2026-12.D" and abs(_s3.values["year_end_contract"] - _c26[_s3.period]) < 1e-6
               and abs(_s3.values["forecast_average"] - dict(_avg)[_dt.date(2026, 7, 1)]) < 1e-6, str(_s3 and (_s3.key, _s3.title, _s3.values))))
_none = {
    "a survey figure missing for the latest quarter": _rd.survey(_Changed(source, cut={f"{_F}.MIN.Q": _dt.date(2026, 7, 1)}), "forecast"),
    "no survey at all": _rd.survey(_Changed(source, hide=[f"{_F}.AVG.Q"]), "forecast"),
    "futures more than ten days old (forecast)": _rd.survey(_Changed(source, cut={"NYMEX.WTI.M1.D": _fday - _dt.timedelta(days=20)}), "forecast"),
    "futures more than ten days old (breakeven)": _rd.survey(_Changed(source, cut={"NYMEX.WTI.M12.D": _day - _dt.timedelta(days=20)}), "breakeven"),
    "no existing-wells price for the survey year": _rd.survey(_Changed(source, cut={"DALLASFED.BREAKEVEN.EXISTING.ALL.A": _dt.date(2025, 1, 1)}), "breakeven"),
    "no breakeven at all": _rd.survey(_Changed(source, hide=["DALLASFED.BREAKEVEN.NEW.ALL.A"]), "breakeven"),
    "a view it does not have": _rd.survey(source, "rigs"),
}
checks.append(("nothing is given from part of a survey or from old futures: 7 of 7", all(v is None for v in _none.values()),
               str([k for k, v in _none.items() if v is not None])))


# a survey that stopped arriving: its forecast is for a year-end already past, and today's price is no test of it
_later = _Changed(source, cut={sid: _dt.date(2026, 7, 1) for sid in _rd.SURVEY_FORECAST.values()},
                  put={"NYMEX.WTI.M1.D": sorted(_M1.items()) + [(_dt.date(2026, 12, 29), 80.0), (_dt.date(2027, 1, 8), 81.0)]})
_was23 = clock.today
try:
    clock.today = lambda: _dt.date(2026, 12, 30)
    _in_time = _rd.survey(_later, "forecast")
    clock.today = lambda: _dt.date(2027, 1, 10)
    _too_late = _rd.survey(_later, "forecast")
finally:
    clock.today = _was23
checks.append(("a forecast for a year-end that has passed is not set beside today's price; two days before the year ends it still is",
               _too_late is None and _in_time is not None and _in_time.key == "survey:forecast:2026Q3:2026"
               and _in_time.values["wti_front"] == 80.0 and "year_end_contract" not in _in_time.values, str((_too_late, _in_time and _in_time.values))))


def _loose(r):
    """The numbers of a reading's text that are not one of its values (dates and quarters apart): there must be
    none, because the check reads a survey text as giving no number of its own."""
    text = _re.sub(r"\d{4}-\d{2}-\d{2}|\d{4}Q[1-4]", " ", r.context)
    return [n for n in _re.findall(r"\d[\d,]*(?:\.\d+)?", text)
            if not any(abs(abs(v) - float(n.replace(",", ""))) < 0.005 for v in r.values.values())]


def _ranked(rows):
    r = _rd.survey(_Changed(source, put={"DALLASFED.BREAKEVEN.NEW.ALL.A": [(_dt.date(y, 1, 1), v) for y, v in rows]}), "breakeven")
    return r.context, r.values.get("survey_years"), r.values.get("earlier_years_higher"), r.values.get("new_well_a_year_earlier")


_rk1, _rk2, _rk3, _rk4, _rk5 = (_ranked(x) for x in ([(2024, 70.0), (2025, 60.0), (2026, 66.0)], [(2024, 70.0), (2025, 68.0), (2026, 66.0)],
                                                     [(2024, 66.0), (2025, 60.0), (2026, 66.0)], [(2025, 60.0), (2026, 66.0)],
                                                     [(2022, 50.0), (2023, 55.0), (2024, 60.0), (2026, 66.0)]))
checks.append(("where the new-well price ranks among the survey's years is counted, and said only as far as it is true",
               "was higher in 1 of the survey's 3 yearly readings" in _rk1[0] and _rk1[1:] == (3, 1, 60.0)
               and "is the lowest of the survey's 3 yearly readings" in _rk2[0] and _rk2[1:] == (3, 2, 68.0)
               and "No earlier one of the survey's 3 yearly readings of the new-well price was higher" in _rk3[0] and _rk3[1:] == (3, 0, 60.0)
               and "yearly readings" not in _rk4[0] and _rk4[1:] == (None, None, 60.0)
               and "is the highest of the survey's 4 yearly readings" in _rk5[0] and "A year earlier" not in _rk5[0] and _rk5[1:] == (4, 0, None),
               str((_rk1, _rk2, _rk3, _rk4, _rk5))[:500]))
_texts = [_sb, _sf, _ng, _na, _s3, _in_time] + [_rd.survey(_Changed(source, put={"DALLASFED.BREAKEVEN.NEW.ALL.A": [(_dt.date(y, 1, 1), v) for y, v in x]}), "breakeven")
                                                 for x in ([(2024, 70.0), (2025, 60.0), (2026, 66.0)], [(2024, 66.0), (2025, 60.0), (2026, 66.0)], [(2025, 60.0), (2026, 66.0)])]
checks.append(("every number in a survey reading's text is one of its values, in all nine forms of the text",
               not any(_loose(r) for r in _texts), str([(r.key, _loose(r)) for r in _texts if _loose(r)])))
# the sheets: the futures day is the tab's date of each comparison, the survey's quarter of its own figures
_bs, _fs2 = _xl.for_reading(_sb, source), _xl.for_reading(_sf, source)
checks.append(("a breakeven has one sheet and a forecast two, each reproducing every figure; the eval is owed as many",
               len(_bs) == 1 and len(_fs2) == 2 and not any(_xl.problems(s, source) for s in _bs + _fs2)
               and (_xl.survey_sheets_owed(_sb), _xl.survey_sheets_owed(_sf)) == (1, 2)
               and {r.value for s in _bs for r in s.rows} == {v for k, v in _sb.values.items() if k not in ("survey_years", "earlier_years_higher")}
               and {r.value for s in _fs2 for r in s.rows} == set(_sf.values.values()),
               str([_xl.problems(s, source) for s in _bs + _fs2])))
checks.append(("the date at the top of a comparison is the futures day, so moving it moves the prices and leaves the survey; of the survey's own figures, its quarter",
               (_xl.tab_date(_bs[0]), _xl.tab_date(_fs2[0]), _xl.tab_date(_fs2[1])) == (str(_day), str(_fday), "2026-10-01"),
               str((_xl.tab_date(_bs[0]), _xl.tab_date(_fs2[0]), _xl.tab_date(_fs2[1])))))
_ns = _xl.for_reading(_ng, _gone)
checks.append(("with no contract the comparison sheet has no contract row, reproduces, and still takes the futures day as its date",
               len(_ns) == 2 and not any(_xl.problems(s, _gone) for s in _ns) and not any("2027-12" in r.formula for r in _ns[0].rows)
               and [r.formula for r in _ns[0].rows][-1] == "=B2-B1" and _xl.tab_date(_ns[0]) == str(_fday), str([(r.label, r.formula) for r in _ns[0].rows])))
checks.append(("neither reading is called out of date on the frozen day", not any("Not current" in c for c in _agent.code_caveats(source, _answer_of([_sb, _sf]))),
               str(_agent.code_caveats(source, _answer_of([_sb, _sf])))))

# 24. five findings of the adviser's 52 public questions (21 Dec 2026), checked by the tester and chosen by David on
# 22 Dec: the breaks reading says what its figures are (68), the Oman curve says when its shape is Brent's (69), an
# answer with no summary gives the true reason (70), and a unit's own number may be written with the unit (found
# with 72, the degree-day series). The second look that follows the question (71) is in second_look_controls.py.
_bk = engine.breakpoints(source, "PET.RWTC.D", 3, n_bkps=3)
_wti = source.history("PET.RWTC.D")
_segs = [_bk.values[f"segments.{k}.mean"] for k in (1, 2, 3, 4)]
checks.append(("the breaks reading carries the latest value of the series and, for each break, how far the level moved between the stretch before and the stretch after",
               _bk.values["latest"] == dict(_wti)[_bk.period] == _wti[-1][1] and _bk.values["latest"] != _bk.values["segments.4.mean"]
               and all(abs(_bk.values[f"breakpoints.{k}.level_change"] - (_segs[k] - _segs[k - 1])) < 1e-6 for k in (1, 2, 3))
               and "breakpoints.4.level_change" not in _bk.values,
               str({k: v for k, v in _bk.values.items() if "level_change" in k or k == "latest"})))
checks.append(("its note says what a segment's mean is, that it is not the latest value, and that the means around a break are of ten observations",
               "segments.N.mean is the average over that whole stretch" in _bk.note and "the last segment's mean is not the latest value" in _bk.note
               and f"The latest value is {_bk.values['latest']:g}, on {_bk.period}" in _bk.note and "the averages of the 10 observations just before it and the 10 from it on" in _bk.note
               and engine.BREAK_NEIGHBOURS == 10, _bk.note))
_bk2 = engine.rebuild(source, _bk)
checks.append(("the reading rebuilds from its request with the same values and note, and the independent check passes it",
               _bk2 is not None and _bk2.values == _bk.values and _bk2.note == _bk.note and _verify(_answer_of([_bk]), source) == []
               and any("differs from source" in x for x in _verify(_answer_of([_bk.model_copy(update={"values": dict(_bk.values, latest=_bk.values["segments.4.mean"])})]), source)),
               str(_verify(_answer_of([_bk]), source))))
_bk_ok = [f"The latest value is {_bk.values['latest']:.2f} dollars a barrel on {_bk.period}, against an average of {_bk.values['segments.4.mean']:.2f} for the last stretch.",
          f"At the last break the level rose {_bk.values['breakpoints.3.level_change']:.2f}, from an average of {_segs[2]:.2f} to {_segs[3]:.2f}.",
          f"Around that break the 10 observations before it averaged {_bk.values['breakpoints.3.mean_before']:.2f}."]
_bk_no = [f"At the last break the level fell {_bk.values['breakpoints.3.level_change']:.2f}.", f"The level moved {_bk.values['breakpoints.3.level_change']:.2f} at the last break.",
          "WTI could fall 10 dollars a barrel."]
checks.append(("an answer may give the latest value, the stretches' averages and the change with its direction; not the change the wrong way, without one, or the 10 as a price",
               not any(_wrong(t, _bk) for t in _bk_ok) and all(_wrong(t, _bk) for t in _bk_no),
               str([(t, _wrong(t, _bk)) for t in _bk_ok if _wrong(t, _bk)] + [t for t in _bk_no if not _wrong(t, _bk)])))
_bsheet = [s for s in _xl.for_reading(_bk, source) if any("breakpoints." in r.formula for r in s.rows)][0]
checks.append(("the workbook says what the two means of a break are, and still reproduces",
               any("the average of the 10 observations before it" in r.label for r in _bsheet.rows) and any("the average of the 10 observations from it on" in r.label for r in _bsheet.rows)
               and not any("average level" in r.label for r in _bsheet.rows) and not _xl.problems(_bsheet, source), str([r.label for r in _bsheet.rows])))
# the Oman curve: Brent's less one difference on the last days both curves are whole
_oc = _rd.curve(source, "oman")
_orows = _rd.aligned(source, [f"GME.OMAN.M{i}.D" for i in range(1, 13)], 60)
_brows = dict(_rd.aligned(source, [f"ICE.BRENT.M{i}.D" for i in range(1, 13)], 60))
_common = [(d, [b - o for b, o in zip(_brows[d], v)]) for d, v in _orows if d in _brows][-5:]
checks.append(("on the frozen data the Oman curve followed Brent from M2 on in each of the last five days both curves are whole, and its caveat says so, with the days and without a figure",
               len(_common) == 5 and all(max(x[1:]) - min(x[1:]) < 0.011 for _, x in _common) and any(abs(x[0] - x[-1]) > 0.011 for _, x in _common)
               and _oc.counter.startswith(f"Follows Brent: on 5 of the last 5 days on which both curves have every month (the latest {_common[-1][0]}), each month of this curve from M2 to M12 settled")
               and _oc.counter.endswith("Only the front month differed by another amount.") and not _re.search(r"\d\.\d", _oc.counter)
               and "exchange" not in _oc.counter and "On those days the shape and the slope of this curve were the Brent curve's" in _oc.counter
               and _oc.counter in _agent.code_caveats(source, _answer_of([_oc])) and "brent_minus_oman" not in _oc.values, _oc.counter))
checks.append(("no other curve has that caveat, and the Oman reading still rebuilds and passes the independent check",
               all(_rd.curve(source, m).counter == "" for m in ("brent", "wti")) and _verify(_answer_of([_oc]), source) == []
               and any("differs from source" in x for x in _verify(_answer_of([_oc.model_copy(update={"counter": ""})]), source)), ""))


def _oman_with(change):
    """The Oman curve's caveat on frozen data whose Oman months are Brent's less 5.00, changed day by day by `change(i, month)`
    (i counts the common days back from the latest, 0 = latest)."""
    days = [d for d, _ in _orows if d in _brows]
    put = {f"GME.OMAN.M{m}.D": [(d, _brows[d][m - 1] - 5.0 + change(len(days) - 1 - i, m)) for i, d in enumerate(days)] for m in range(1, 13)}
    return _rd.curve(_Changed(source, put=put), "oman").counter


_all = _oman_with(lambda i, m: 0.0)
checks.append(("when every month has the one difference the caveat says each month, with no word about the front month",
               "each month of this curve settled at one and the same difference" in _all and "from M2" not in _all and "front month" not in _all, _all))
checks.append(("it is said when four of the last five days held and not when three did; a cent is one difference, two cents are not",
               "on 4 of the last 5 days" in _oman_with(lambda i, m: 0.5 * (m == 7) if i == 0 else 0.0)
               and _oman_with(lambda i, m: 0.5 * (m == 7) if i in (0, 3) else 0.0) == ""
               and "on 5 of the last 5 days" in _oman_with(lambda i, m: 0.01 * (m == 4)) and _oman_with(lambda i, m: 0.02 * (m == 4)) == ""
               and "from M2 to M12" in _oman_with(lambda i, m: 1.0 * (m == 1) if i == 2 else 0.0), _oman_with(lambda i, m: 0.5 * (m == 7) if i == 0 else 0.0)))
_few = _Changed(source, cut={f"ICE.BRENT.M{m}.D": _dt.date(2000, 1, 1) for m in (5,)})
# ... and four days on which every month has the one difference are not five: one Brent month has only its last four days
_days24 = [d for d, _ in _orows if d in _brows]
_four = {f"GME.OMAN.M{m}.D": [(d, _brows[d][m - 1] - 5.0) for d in _days24] for m in range(1, 13)}
_four["ICE.BRENT.M3.D"] = [(d, _brows[d][2]) for d in _days24[-4:]]
_five = dict(_four, **{"ICE.BRENT.M3.D": [(d, _brows[d][2]) for d in _days24[-5:]]})
checks.append(("with Brent's curve whole on fewer than five days nothing is said, however well those days agree; with five it is",
               _rd.curve(_few, "oman").counter == "" and _rd.curve(_Changed(source, put=_four), "oman").counter == ""
               and "on 5 of the last 5 days" in _rd.curve(_Changed(source, put=_five), "oman").counter, _rd.curve(_Changed(source, put=_four), "oman").counter))
# an answer with no summary: which of the two endings it was
from types import SimpleNamespace as _NS24
import serve as _serve
_d24 = _agent.Deps(source=source)
_agent.get_latest(_NS24(deps=_d24, tool_call_id="t", prompt=None), ["PET.RWTC.D"])
_t1, _t2 = _agent.tables_only(_d24).summary, _agent.tables_only(_d24, out_of_steps=True).summary
checks.append(("an answer shown as tables says why there is no summary: none passed the checks, or the question ran out of steps",
               _t1 == "The numbers the tools returned are below. No summary is shown, because none that was written passed every check."
               and _t2 == "The numbers the tools returned are below. No summary is shown, because the question needed more steps than one answer is allowed."
               and not metrics.untraceable_numbers(_agent.tables_only(_d24, out_of_steps=True)), f"{_t1!r} | {_t2!r}"))
checks.append(("the public phrase follows the ending, and is one of two fixed phrases whatever the detail says",
               _serve.public_reason("UsageLimitExceeded: The next request would exceed the request_limit of 8") == "The question needed more steps than one answer is allowed."
               and _serve.public_reason("UnexpectedModelBehavior: Exceeded maximum output retries (3)") == "No summary passed every check."
               and _serve.public_reason(None) == _serve.public_reason("anything <b>else</b>") == "No summary passed every check.", ""))
# ... and the service's own answer path gives each ending its reason (serve.answer with a stand-in model, as trail_controls runs it)
from pydantic_ai.messages import ModelResponse as _MR24, ToolCallPart as _TC24
from pydantic_ai.models.function import FunctionModel as _FM24


def _called(messages, tool):
    return any(getattr(p, "tool_name", "") == tool and getattr(p, "part_kind", "") == "tool-return" for m in messages for p in m.parts)


def _never_done(messages, info):      # reads the futures spread, then the WTI price again and again: the run ends on its limit of model requests
    if not _called(messages, "get_futures_spread"):
        return _MR24(parts=[_TC24("get_futures_spread", {})])
    return _MR24(parts=[_TC24("get_latest", {"series_ids": ["PET.RWTC.D"]})])


def _never_right(messages, info):     # reads the spread and the price, then answers with a number no tool returned, every time
    if not _called(messages, "get_futures_spread"):
        return _MR24(parts=[_TC24("get_futures_spread", {})])
    if not _called(messages, "get_latest"):
        return _MR24(parts=[_TC24("get_latest", {"series_ids": ["PET.RWTC.D"]})])
    return _MR24(parts=[_TC24(info.output_tools[0].name, {"facts": [], "summary": "WTI is at 999.99 dollars a barrel.", "caveats": []})])


_serve._source = source
_ends = {}
for _name24, _fn24 in (("steps", _never_done), ("checks", _never_right)):
    _serve._model_for = lambda question, fn=_fn24: _FM24(fn)
    _ends[_name24] = _serve.answer("What is the WTI spot price?", None)
checks.append(("a run that uses up its model requests and a run whose every summary is refused both end as tables, each with its own reason",
               _ends["steps"]["degraded"] and _ends["checks"]["degraded"]
               and _ends["steps"]["summary"].endswith("because the question needed more steps than one answer is allowed.")
               and _ends["checks"]["summary"].endswith("because none that was written passed every check.")
               and _serve.public_reason(_ends["steps"]["degraded_reason"]) == "The question needed more steps than one answer is allowed."
               and _serve.public_reason(_ends["checks"]["degraded_reason"]) == "No summary passed every check."
               and bool(_ends["steps"]["facts"]) and bool(_ends["checks"]["facts"]),
               str({k: (v["summary"], v["degraded_reason"]) for k, v in _ends.items()})))
checks.append(("the text a visitor copies for their own agent gives the fixed reason, never the raw error",
               "NOT fully checked: The question needed more steps than one answer is allowed." in str(_ends["steps"].get("deeper"))
               and "NOT fully checked: No summary passed every check." in str(_ends["checks"].get("deeper"))
               and not any(x in str(v.get("deeper")) for v in _ends.values() for x in ("UsageLimitExceeded", "request_limit", "UnexpectedModelBehavior")),
               str(_ends["steps"].get("deeper"))[:400]))
checks.append(("a value in a note is written in full, with thousands apart and no exponent",
               [engine._plain(x) for x in (1612340.0, 77.73, 0.5, 100.0, 1234.5, 414417.0, 0.0041, 0.0512, 3.3686, 0.0, -12.5)]
               == ["1,612,340", "77.73", "0.5", "100", "1,234.5", "414,417", "0.0041", "0.0512", "3.3686", "0", "-12.5"],
               str([engine._plain(x) for x in (1612340.0, 77.73, 0.5, 100.0, 1234.5, 414417.0, 0.0041, 0.0512, 3.3686, 0.0, -12.5)])))
# the second look reads the question of THIS turn, not the turns before it
from es_agent.memory import Turn as _Turn, new_question as _newq, with_context as _withc
_gasq = "Is it a mild winter for gas demand?"
_after = _withc(_gasq, [_Turn("Is crude short?", "US crude stocks are low for the season.")])


def _looks_for(prompt):
    r = _agent.get_signals(_NS24(deps=_agent.Deps(source=source), tool_call_id="t", prompt=prompt))
    return [x["key"] for x in r.look_further]


checks.append(("the question is read without the earlier turns: a gas question after a crude one owes no look; the crude question, asked now, owes crude's",
               _newq(_after) == _gasq and _newq(_gasq) == _gasq and "Is crude short?" in _after
               and _looks_for(_after) == [] and _looks_for(_gasq) == [] and _looks_for("Is crude short?") == ["record:crude_undersupplied", "balance:crude"]
               and _looks_for(_withc("Is crude short?", [_Turn(_gasq, "It was mild.")])) == ["record:crude_undersupplied", "balance:crude"]
               and _looks_for(None) == ["curve_move:brent:30", "record:crude_undersupplied"],
               str((_looks_for(_after), _looks_for("Is crude short?"), _looks_for(None)))))
# a unit's own number is part of the unit
_hdd = _Fact(series_id="WEATHER.HDD.GAS.US.TOTAL.W", name="United States heating degree days, gas-heating-customer-weighted, week total",
             units="degree days (°F, base 65)", latest_period=_dt.date(2026, 11, 14), latest_value=137.0)
checks.append(("a number in a unit may be written with the unit, and nowhere else",
               not _said("Heating degree days were 137 degree days (°F, base 65) in the week to 2026-11-14.", facts=[_hdd])
               and bool(_said("Heating degree days were 65 in the week to 2026-11-14.", facts=[_hdd]))
               and bool(_said("WTI is at 65 dollars a barrel.", facts=[_hdd])) and bool(_said("Degree days rose 65 percent.", facts=[_hdd])),
               str(_said("Heating degree days were 137 degree days (°F, base 65) in the week to 2026-11-14.", facts=[_hdd]))))
_sp = _agent.get_spread(_NS24(deps=_agent.Deps(source=source), tool_call_id="t", prompt=None), "WEATHER.HDD.GAS.US.TOTAL.W", "WEATHER.HDD.GAS.US.NORMAL.W")
checks.append(("a week's degree days against their normal is one subtraction of two series of one unit, as the benchmark list tells the model",
               _sp.series_a.endswith("TOTAL.W") and abs(_sp.spread - (_sp.value_a - _sp.value_b)) < 1e-9 and _sp.units == "degree days (°F, base 65)" and _sp.note == ""
               and all(x in _agent.INSTRUCTIONS for x in ("WEATHER.HDD.POP.US.TOTAL.W", "WEATHER.HDD.GAS.US.NORMAL.W", "WEATHER.CDD.POP.US.TOTAL.W", "WEATHER.CDD.POP.US.SEASON.W")),
               str((_sp.spread, _sp.units, _sp.note))))

# 25. three more of the adviser's findings (its second run, 22 Dec 2026; David: "go 77 to 81").
# 77: a latest value of a yearly series older than 400 days is given by the tool and must pass the independent check
_old_year = _Changed(source, cut={"DALLASFED.BREAKEVEN.NEW.ALL.A": _dt.date(2025, 6, 30)})
_yf = _agent.read_fact(_old_year, "DALLASFED.BREAKEVEN.NEW.ALL.A", None)
_yfact = _Fact(series_id=_yf.series_id, name=_yf.name, units=_yf.units, latest_period=_yf.period, latest_value=_yf.value)
_ya = DeskAnswer(facts=[_yfact], summary="The tables show it.")
checks.append(("a yearly figure more than 400 days old that the tool gave passes the independent check; a wrong value or a wrong year for it does not",
               _yf.period == _dt.date(2025, 1, 1) and (clock.today() - _yf.period).days > 400 and _verify(_ya, _old_year) == []
               and any("source says" in x for x in _verify(DeskAnswer(facts=[_yfact.model_copy(update={"latest_value": _yf.value + 1})], summary="x"), _old_year))
               and any("source says" in x for x in _verify(DeskAnswer(facts=[_yfact.model_copy(update={"latest_period": _dt.date(2024, 1, 1)})], summary="x"), _old_year)),
               str(_verify(_ya, _old_year))))
_ch = _agent.read_fact(source, "PET.RWTC.D", 30)
checks.append(("a change is still read over its lookback and checked as before",
               _verify(DeskAnswer(facts=[_Fact(**_ch.model_dump(exclude={"latest_label", "base_label"}))], summary="The tables show it."), source) == [], ""))
# 79: a curve's two spreads in percent of the front month
_bc, _wc = _rd.curve(source, "brent"), _rd.curve(source, "wti")
for _r24 in (_bc, _wc):
    _r24.value_units = _rd.default_units(_r24)
# Named by their base: x_minus_y_pct is (x - y) / y. The first version was M1_minus_M12_pct = (M1 - M12) / M1, and
# this control asked that "the front month is 16.41 percent above M12" PASS, when the front month was 19.63 percent
# above M12 (the tester's NO GO on 7b390d3, 22 Dec 2026).
checks.append(("a curve gives its front spread and its whole slope in percent of the front month, named by that base: negative in backwardation",
               all(abs(r.values["M2_minus_M1_pct"] - (r.values["M2"] - r.values["M1"]) / r.values["M1"] * 100) < 1e-3
                   and abs(r.values["M12_minus_M1_pct"] - (r.values["M12"] - r.values["M1"]) / r.values["M1"] * 100) < 1e-3
                   and (r.values["M12_minus_M1_pct"] < 0) == (r.values["M1_minus_M12"] > 0)
                   and not [k for k in r.values if k.startswith("M1_minus_") and k.endswith("_pct")] for r in (_bc, _wc))
               and "M12_minus_M1_pct" not in _rd.default_units(_bc) and _verify(_answer_of([_bc]), source) == [],
               str({k: v for k, v in _bc.values.items() if "pct" in k})))
_steep = _bc.values["M12_minus_M1_pct"]
_p, _p1 = f"{abs(_steep):.2f}", f"{abs(_steep):.1f}"
_side, _off = ("below", "above") if _steep < 0 else ("above", "below")
_cut, _add = ("discount", "premium") if _steep < 0 else ("premium", "discount")
_less, _more = ("lower", "higher") if _steep < 0 else ("higher", "lower")
_true_pct = [f"M12 is {_p} percent {_side} the front month.", f"M12 is {_p} percent {_side} M1.",
             f"M12 trades at a {_p} percent {_cut} to the front month.", f"M12 is {_p1}% {_less} than the front month.",
             f"The curve is in {'backwardation' if _steep < 0 else 'contango'}: {_p} percent from the front month to M12."]
_false_pct = [f"The front month is {_p} percent {_off} M12.", f"The front month is {_p} percent {_side} M12.",
              f"M1 is {_p1}% {_more} than M12.", f"M1 trades at a {_p1}% {_add} to M12.",
              f"The front month's {_add} over M12 is {_p} percent.", f"M12 is {_p} percent {_off} the front month.",
              f"M12 is {_p} percent {_off} M1.", f"M12 trades at a {_p} percent {_add} to the front month.",
              f"The front month is {_p} dollars {_off} M12."]
# the other side named in words no list has, or not named: read by what the sentence is about
_m2 = abs(_bc.values["M2_minus_M1_pct"])
_true_pct += [f"In percent of the front month's price, M2 is {_m2:.2f} percent {_side} it and M12 is {_p} percent {_side} it.",
              f"Relative to the front month, M12 is {_p} percent {_less}.", f"The {_cut} of M12 is {_p} percent.",
              f"The {_cut} to M1 is {_p} percent.", f"The front month is at {_bc.values['M1']:.2f}, and M12 is {_p} percent {_side} it.",
              f"Relative to the front month, the twelfth month is {_p} percent {_less}."]
_false_pct += [f"The front month is {_p} percent {_off} the twelfth month.", f"M1 sits {_p} percent {_off} the back of the curve.",
               f"The front month's {_add} is {_p} percent.", f"The {_add} over M12 is {_p} percent.", f"M12 is {_p} percent {_off} it.",
               f"The front month is {_p} percent {_more}."]
_got_pct = {x: _wrong(x, _bc) for x in _true_pct + _false_pct}
checks.append(("the steepness in percent passes as M12 against the front month, with its side",
               all(not _got_pct[x] for x in _true_pct), str({x: _got_pct[x] for x in _true_pct if _got_pct[x]})))
checks.append(("and is refused pointed at M12 (a percent of M12 is another number), on the wrong side, or as dollars; the message gives the true sentence",
               all(_got_pct[x] for x in _false_pct)
               and any(f'Write "M12 is {_p} percent {_side} M1"' in m for m in _got_pct[_false_pct[0]]),
               str({x: _got_pct[x] for x in _false_pct if not _got_pct[x]} or _got_pct[_false_pct[0]])))
checks.append(("the reading's own text says the sentence, and that the percent is of the front month",
               f"M12 is {_p} percent {_side} it" in _bc.context and "In percent of the front month's price (M1), M2 is " in _bc.context
               and "it is not the percent by which the front month is above or below them" in _bc.context, _bc.context))
# A known limit, kept here so that it is seen: a TRUE sentence that names the front month first and the other month in
# words no list has, with no comma between, is refused. The message gives the sentence to write. Until 1 Jan 2027
# "the twelfth month" was such a name; a later month is read by its place since (prose._MONTH_PLACE), so that
# sentence passes and the limit stands for the names that are left.
_was_limit = _wrong(f"Compared with the front month the twelfth month is {_p} percent {_less}.", _bc)
checks.append(("'compared with the front month the twelfth month is ... lower' is true and passes (a known limit until 1 Jan 2027)",
               not _was_limit, str(_was_limit)))
_limit = _wrong(f"Compared with the front month the longest-dated contract is {_p} percent {_less}.", _bc)
checks.append(("known limit: 'compared with the front month the longest-dated contract is ... lower' is refused, and the message gives the true sentence",
               any(f'Write "M12 is {_p} percent {_side} M1"' in m for m in _limit), str(_limit)))
# the other sign: Oman's second month is ABOVE its front month in the frozen data, and its twelfth below
_oc = _rd.curve(source, "oman")
_oc.value_units = _rd.default_units(_oc)
_o2, _o12 = _oc.values["M2_minus_M1_pct"], _oc.values["M12_minus_M1_pct"]
checks.append(("a month above the front month is held to its side too: Oman's M2 is above, its M12 below",
               _o2 > 0 > _o12 and "M2 is 0.68 percent above it and M12 is 13.79 percent below it" in _oc.context
               and not _wrong(f"M2 is {_o2:.2f} percent above the front month, and M12 is {abs(_o12):.2f} percent below it.", _oc)
               and bool(_wrong(f"M2 is {_o2:.2f} percent below the front month.", _oc))
               and any(f'Write "M2 is {_o2:.2f} percent above M1"' in m for m in _wrong(f"The front month is {_o2:.2f} percent below M2.", _oc))
               and bool(_wrong(f"The front month is {_o2:.2f} percent above M2.", _oc)),
               str((_o2, _o12, _oc.context, _wrong(f"The front month is {_o2:.2f} percent below M2.", _oc)))))
# the same gap in dollars: held to its side when the front month is the thing pointed at too (the tester's older LOW)
_d12 = _bc.values["M1_minus_M12"]
_dp, _ds, _do = f"{abs(_d12):.2f}", *(("below", "above") if _d12 > 0 else ("above", "below"))
checks.append(("in dollars, M12 against the front month is held to its side as the front month against M12 is",
               not _wrong(f"M12 is {_dp} dollars {_ds} the front month.", _bc) and bool(_wrong(f"M12 is {_dp} dollars {_do} the front month.", _bc))
               and not _wrong(f"The front month is {_dp} dollars {_do} M12.", _bc) and bool(_wrong(f"The front month is {_dp} dollars {_ds} M12.", _bc)),
               str((_d12, _wrong(f"M12 is {_dp} dollars {_do} the front month.", _bc)))))
# the note of a crack says what THAT crack is (the tester, 22 Dec: every kind's note gave the 3-2-1 formula)
_notes = {(fn.__name__, k): fn(source, k).note for fn in (_rd.crack, _rd.futures_crack) for k in _rd.CRACKS}
checks.append(("a gasoline or distillate crack's note says it is that product alone less crude, and only the 3-2-1 gives the 3-2-1 formula",
               all(("2 x gasoline" in n) == (k == "3-2-1") for (_, k), n in _notes.items())
               and all("gasoline alone" in _notes[(f, "gasoline")] and "no distillate is in it" in _notes[(f, "gasoline")]
                       and "distillate alone" in _notes[(f, "distillate")] and "no gasoline is in it" in _notes[(f, "distillate")] for f in ("crack", "futures_crack"))
               and _notes[("crack", "3-2-1")] == "products minus crude, spot prices; 3-2-1 = (2 x gasoline + 1 x distillate) / 3 - crude"
               and "Products minus crude; 3-2-1 = (2 x gasoline + 1 x distillate) / 3 - crude. The percentile" in _notes[("futures_crack", "3-2-1")]
               and all(abs(_rd.crack(source, "gasoline").values["crack"] - (_rd.crack(source, "gasoline").values["gasoline_per_gallon"] * 42 - _rd.crack(source, "gasoline").values["crude"])) < 1e-6 for _ in (0,)),
               str(_notes)[:500]))
# 81: the instructions do not call a gap from the usual a surprise
checks.append(("the balance's instruction speaks of the flow's trend and not of a surprise; the word stays only with the tool that ranks unusual moves",
               "not a surprise" not in _agent.INSTRUCTIONS and "the flow's trend over the years and not something of this year" in _agent.INSTRUCTIONS
               and _agent.INSTRUCTIONS.count("surprise") == 1 and "get_surprises" in _agent.INSTRUCTIONS, str(_agent.INSTRUCTIONS.count("surprise"))))

# ---- part B of the build list of 22 Dec 2026 -----------------------------------------------------------------
# Under a contradiction that fires: what could explain it, what separates the explanations, how often it has fired
# (contradictions.py), and the one look that fetches what separates them. The next scheduled release of the reports
# behind an answer (releases.py). The maintenance reading's true baseline. A move score that was not computed.
import inspect as _inspect  # noqa: E402
from pydantic_ai import ModelRetry as _Retry  # noqa: E402
from es_agent import contradictions as _con, prose as _prose_b, releases as _rel, second_look as _sl  # noqa: E402


class _Over:
    """The frozen source with some actions answered by hand: {action: the answer, a function of the request, or
    an error to raise}. It notes what it was asked."""

    def __init__(self, answers, metas=None):
        self.answers, self.metas, self.asked = answers, metas or {}, []

    def __getattr__(self, name):
        return getattr(source, name)

    def meta(self, sid):
        return self.metas.get(sid) or source.meta(sid)

    def action(self, name, request):
        if name not in self.answers:
            return source.action(name, request)
        self.asked.append((name, request))
        a = self.answers[name]
        if isinstance(a, Exception):
            raise a
        return a(request) if callable(a) else a


_cat = [c["name"] for c in source.action("derived_signals", {"schema": True}).get("contradictions") or []]
checks.append(("every contradiction of the recorded catalogue has its explanations, what separates them, what would end it and a record sentence",
               len(_cat) == 16 and all(n in _con.NOTES and len(_con.NOTES[n]["explanations"]) >= 2 and _con.NOTES[n]["separates"]
                                       and _con.NOTES[n]["ends_when"] and _con.NOTES[n]["reads"] and _con.record(n) for n in _cat),
               str([n for n in _cat if n not in _con.NOTES])))
checks.append(("the notes are for the 23 contradictions of the live catalogue of 27 Dec 2026; the record names the same 23, and every look has its question words",
               len(_con.NOTES) == 23 and set(_con.RECORD) == set(_con.NOTES) and set(_con.LOOKS) <= set(_con.NOTES)
               and set(_sl.CONTRADICTION_SUBJECT) == set(_con.LOOKS), str(sorted(set(_con.RECORD) ^ set(_con.NOTES)))))
_rec = {"gasoline_overhang": "It has not fired once in 1,793 weeks of data from 1992-01-24 to 2026-12-11.",
        "fundamental_rally": "In 966 weeks of data from 2008-06-06 to 2026-12-11 it was true in 15 of them, in 7 separate episodes (an episode is a "
                             "firing after four weeks without one); the last began in the week of 2026-09-11.",
        "cold_snap_low_distillate": "In 1,435 weeks of data from 1999-06-18 to 2026-12-11 it was true in 13 of them, in 7 separate episodes (an "
                                    "episode is a firing after four weeks without one); the last began in October 2022.",
        "high_runs_low_gasoline": "In 1,824 weeks of data from 1992-01-03 to 2026-12-11 it was true in 183 of them, in 23 separate episodes (an "
                                  "episode is a firing after four weeks without one); the last began in the week of 2026-05-22.",
        "opec_revision_vs_price": "History too short to say how often it fires: its OPEC leg reads a series of five yearly values, the first for 2023.",
        "supply_shock_signature": "Its freight leg has data from 2023-05-03 only, too short a history to say how often it fires. Counted daily from "
                                  "July 2023 to 2026-12-15 with the rule as it is since 2026-12-22, it was true on 105 days, in three spells; the "
                                  "longest, 58 days, lay between 2026-07-16 and 2026-10-30.",
        "crude_build_products_at_lows": "In 1,824 weeks of data from 1992-01-03 to 2026-12-11 it was true in 12 of them, in 10 separate episodes (an "
                                        "episode is a firing after four weeks without one); the last began in the week of 2026-08-07. Counted with "
                                        "the rule as it is since 2026-12-22: the crude leg is a build larger than usual for the week.",
        "regime_curve_destruction": "History too short to say how often it fires: both its legs need the Brent twelve-month price, which the data "
                                    "holds from 2025-12-01.",
        "nothing_of_this_name": ""}
checks.append(("the record sentence is written from the counted figures: never fired, counted in weeks, with its rule, too short, counted in days; nothing for an unknown name",
               all(_con.record(n) == s for n, s in _rec.items()), str({n: _con.record(n) for n in _rec if _con.record(n) != _rec[n]})))
_tab = live.table
checks.append(("the frozen signals reading has a table under its firing contradiction: what it reads, three explanations, what separates them, what would end it, how often it has fired, and that the text is a draft",
               _con.firing(live) == ["regime_curve_destruction"] and _tab[0] == _con.HEADER
               and [r[0] for r in _tab[1:]] == ["regime_curve_destruction", "Explanation (a)", "Explanation (b)", "Explanation (c)", "What separates them",
                                                 "It would end when", "How often it has fired", "Status of this table"]
               and _tab[-2][1] == _con.record("regime_curve_destruction") and "not reviewed by an analyst" in _tab[-1][1]
               and all(len(r) == 2 and r[0] and r[1] for r in _tab) and _con.POINTER in live.context, str([r[0] for r in _tab])))
checks.append(("the table is rebuilt with the reading, so the check after the answer compares it", engine.rebuild(source, live).table == _tab, ""))
_sd = _agent.Deps(source=source)
_handed = _agent.get_signals(_NS24(deps=_sd, tool_call_id="t", prompt="Which signals are firing?"))
checks.append(("the model is handed the signals reading without the table and with a note at the end of its text that says so; the reading kept for the reader has the table and no note; nothing else differs",
               _handed.table == [] and _sd.readings["signals:live"].table == _tab
               and _handed.model_dump(exclude={"table", "context"}) == _sd.readings["signals:live"].model_dump(exclude={"table", "context"})
               and _handed.context == _sd.readings["signals:live"].context + " " + _con.FOR_MODEL and "To the model" not in _sd.readings["signals:live"].context
               and len(_handed.look_further) == 2, str(len(_handed.table))))
_evald = source.action("derived_signals", live.request["body"])


def _with_contradictions(change):
    doc = _json.loads(_json.dumps(_evald))
    doc["contradictions"] = [change(c) for c in doc.get("contradictions") or []]
    return _Over({"derived_signals": lambda req: source.action("derived_signals", req) if req.get("schema") else doc})


_quiet = engine.signals(_with_contradictions(lambda c: {**c, "active": False}))
_unknown = engine.signals(_with_contradictions(lambda c: {**c, "id": "one_written_tomorrow"} if c.get("active") else c))
checks.append(("with no contradiction firing there is no table, and the text does not point to one",
               _quiet.table == [] and _con.POINTER not in _quiet.context and _con.firing(_quiet) == [] and _con.for_model(_quiet) is _quiet, str(_quiet.table)))
checks.append(("a firing contradiction with no note gets a row that says so, and no look of its own",
               [r[0] for r in _unknown.table] == ["Contradiction firing", "one_written_tomorrow", "Status of this table"]
               and "No explanations have been written" in _unknown.table[1][1] and _con.firing(_unknown) == ["one_written_tomorrow"]
               and [x["key"] for x in _sl.looks(_unknown)] == ["record:crude_undersupplied", "balance:crude"], str(_unknown.table[:2])))
# The curve's look, third form (22 Dec 2026). First it asked the server for the change of the nearby months M1, M2
# and M12, which step to the next contract on the first of a month: "both fell" when the front contract had risen.
# Then for the change of the three contracts: the figures were right and the live model drew its own conclusion from
# them, wrongly, in both answers seen ("steepened at the far end rather than the front"; "the move was small at the
# far end", with +0.66 at the front and -0.80 at the far end). Now it is a reading of the Librarian's own,
# readings.curve_move: the three contracts, the change of the gap between the two ends, and a sentence by code on
# how the ends moved.
_ck = "curve_move:brent:30"
_ids = ["ICE.BRENT.2027-01.D", "ICE.BRENT.2027-02.D", "ICE.BRENT.2027-12.D"]   # first, second, twelfth month on the recording's last day
_cl = _con.LOOKS["regime_curve_destruction"]
checks.append(("the curve contradiction's look is the reading of which end moved, over 30 days, and tells the model to say what its text says and draw no conclusion of its own",
               _cl["tool"] == "get_curve_move" and _cl["args"] == {"market": "brent"} and _cl["key"] == _ck
               and "draw no conclusion of your own" in _cl["why"] and all(not callable(v) for v in _con.LOOKS.values()), str(_cl)))
checks.append(("the contracts that are the first, second and twelfth month on the recording's last day are found by their price, and none is a nearby-month series",
               _rd.curve_contracts(source, "ICE.BRENT") == (_dt.date(2026, 11, 20), _ids), str(_rd.curve_contracts(source, "ICE.BRENT"))))
_cm = _rd.curve_move(source, "brent", 30)
_cm_values = {"first_month": 92.56, "first_month_before": 105.07, "first_month_change": -12.51,
              "second_month": 89.87, "second_month_before": 101.7, "second_month_change": -11.83,
              "twelfth_month": 77.3, "twelfth_month_before": 86.77, "twelfth_month_change": -9.47,
              "gap": 15.26, "gap_before": 18.3, "gap_change": -3.04, "days_back": 30.0}
_cm_text = ("Each contract followed as itself over the 30 days from 2026-10-21 to 2026-11-20: the first-month contract (2027-01) fell 12.51 to 92.56, "
            "the second-month contract (2027-02) fell 11.83 to 89.87 and the twelfth-month contract (2027-12) fell 9.47 to 77.30. So the gap between "
            "the first-month and twelfth-month contracts (first minus twelfth) fell 3.04, from 18.30 to 15.26. Both ends moved the same way; the "
            "first-month contract moved more. These are changes of contracts, not of the nearby-month series M1 and M12, which step to the next "
            "contract at the start of a month. They show which end moved, not why.")
checks.append(("on the recording the reading gives each contract's change, the gap's change (first minus twelfth: 18.30 to 15.26, the 15.26 of the signals' own m1_m12), and says by code how the ends moved",
               _cm is not None and _cm.key == _ck and _cm.period == _dt.date(2026, 11, 20) and _cm.series_ids == _ids and _cm.values == _cm_values
               and _cm.context == _cm_text and _cm.note == "first month 2027-01, second month 2027-02, twelfth month 2027-12, on 2026-11-20"
               and abs(live.values["metric.m1_m12"] + _cm.values["gap"]) < 1e-9, str(_cm and (_cm.values, _cm.context))))
_cmu = _rd.default_units(_cm)
checks.append(("its prices, changes and gap are in the contract's unit and its days are a count; it rebuilds from its key, and a key it cannot read gives nothing",
               all(_cmu.get(k) == "USD/bbl" for k in _cm_values if k != "days_back") and "days_back" not in _cmu
               and _rd.compute(source, _ck) == _cm and _rd.compute(source, "curve_move:brent:x") is None
               and _rd.compute(source, "curve_move:gasoil:30") is None, str(_cmu)))


class _Curve:
    """A source with nearby months and dated contracts written by hand: {series: [(day, price), ...]}."""

    def __init__(self, rows):
        self.rows = rows

    def history(self, sid, start=None):
        return [(d, v) for d, v in self.rows.get(sid, []) if start is None or d >= start]

    def meta(self, sid):
        return _Hit(series_id=sid, name=sid, units="USD/bbl", frequency="D")


_d20, _d18, _d21, _d22 = _dt.date(2026, 11, 20), _dt.date(2026, 12, 18), _dt.date(2026, 12, 21), _dt.date(2026, 12, 22)
_dec = {"ICE.BRENT.M1.D": [(_d18, 89.6), (_d21, 90.61), (_d22, 91.0)], "ICE.BRENT.M2.D": [(_d21, 88.59), (_d22, 89.0)],
        "ICE.BRENT.M12.D": [(_d21, 75.87)],
        "ICE.BRENT.2027-01.D": [(_d20, 92.57), (_dt.date(2026, 12, 1), 95.62)],
        "ICE.BRENT.2027-02.D": [(_d20, 89.95), (_d21, 90.61), (_d22, 91.0)],
        "ICE.BRENT.2027-03.D": [(_d20, 87.73), (_d21, 88.59)], "ICE.BRENT.2027-04.D": [(_d20, 86.0), (_d21, 87.0)],
        "ICE.BRENT.2028-01.D": [(_d20, 76.67), (_d21, 75.87)], "ICE.BRENT.2028-02.D": [(_d20, 76.0), (_d21, 75.2)]}


def _but(rows, **change):
    out = dict(rows)
    for k, v in change.items():
        k = "ICE.BRENT." + k.replace("_", "-") + ".D"
        out.pop(k) if v is None else out.__setitem__(k, v)
    return out


_dm = _rd.curve_move(_Curve(_dec), "brent", 30)
checks.append(("the day the reviewer found the fault: in December the contracts are February, March and January of the year after; the front rose 0.66, the far end fell 0.80, and the gap rose 1.46, from 13.28 to 14.74",
               _rd.curve_contracts(_Curve(_dec), "ICE.BRENT") == (_d21, ["ICE.BRENT.2027-02.D", "ICE.BRENT.2027-03.D", "ICE.BRENT.2028-01.D"])
               and _dm.values["first_month_change"] == 0.66 and _dm.values["second_month_change"] == 0.86 and _dm.values["twelfth_month_change"] == -0.8
               and (_dm.values["gap_before"], _dm.values["gap"], _dm.values["gap_change"], _dm.values["days_back"]) == (13.28, 14.74, 1.46, 31.0)
               and "over the 31 days from 2026-11-20 to 2026-12-21: the first-month contract (2027-02) rose 0.66 to 90.61, the second-month contract "
                   "(2027-03) rose 0.86 to 88.59 and the twelfth-month contract (2028-01) fell 0.80 to 75.87. So the gap between the first-month and "
                   "twelfth-month contracts (first minus twelfth) rose 1.46, from 13.28 to 14.74. The two ends moved in opposite directions; the "
                   "twelfth-month contract moved more." in _dm.context, str(_dm and (_dm.values, _dm.context))))


def _ends(front_before, far_before):
    """The sentence on the two ends, with other prices 30 days before for the first-month and twelfth-month contracts."""
    r = _rd.curve_move(_Curve(_but(_dec, **{"2027_02": [(_d20, front_before), (_d21, 90.61)], "2028_01": [(_d20, far_before), (_d21, 75.87)]})), "brent", 30)
    return r.context.split(" These are changes")[0].split("So the gap ")[1]


checks.append(("the sentence on the two ends, in each case: opposite ways and the same amount, the same way, one end only, neither",
               _ends(90.11, 76.37).endswith("rose 1.00, from 13.74 to 14.74. The two ends moved in opposite directions; they moved by the same amount.")
               and _ends(88.61, 74.87).endswith("rose 1.00, from 13.74 to 14.74. Both ends moved the same way; the first-month contract moved more.")
               and _ends(91.61, 77.87).endswith("rose 1.00, from 13.74 to 14.74. Both ends moved the same way; the twelfth-month contract moved more.")
               and _ends(91.61, 75.87).endswith("fell 1.00, from 15.74 to 14.74. Only the first-month contract moved.")
               and _ends(90.61, 76.87).endswith("rose 1.00, from 13.74 to 14.74. Only the twelfth-month contract moved.")
               and _ends(90.61, 75.87).endswith("did not move, at 14.74. Neither end moved.")
               and _ends(91.11, 76.37).endswith("did not move, at 14.74. Both ends moved the same way; they moved by the same amount."),
               str([_ends(90.11, 76.37), _ends(91.61, 75.87), _ends(90.61, 75.87), _ends(91.11, 76.37)])))
checks.append(("no reading when a contract cannot be followed: none at the nearby month's price, the far contract not in the data, two nearby months on one contract, a nearby month without a price, no day 30 days back; nor for a stretch or a market it does not take",
               _rd.curve_move(_Curve(_but(_dec, M2=[(_d21, 88.6)])), "brent", 30) is None
               and _rd.curve_move(_Curve(_but(_dec, **{"2028_01": None})), "brent", 30) is None
               and _rd.curve_move(_Curve(_but(_dec, M2=[(_d21, 90.61)])), "brent", 30) is None
               and _rd.curve_move(_Curve(_but(_dec, M12=None)), "brent", 30) is None
               and _rd.curve_move(_Curve(_but(_dec, **{"2027_03": [(_d21, 88.59)]})), "brent", 30) is None
               and _rd.curve_move(_Curve({}), "brent", 30) is None
               and _rd.curve_move(source, "brent", 6) is None and _rd.curve_move(source, "brent", 121) is None and _rd.curve_move(source, "oman", 30) is None
               and _rd.curve_move(source, "brent", 7) is not None, ""))
_cm_ok = ["Over the 30 days to 2026-11-20 the first-month contract fell 12.51 and the twelfth-month contract fell 9.47, so the gap between them fell 3.04, from 18.30 to 15.26.",
          "The gap between the first-month and twelfth-month contracts fell 3.04 to 15.26: both ends moved the same way, and the first-month contract moved more.",
          "The 2027-01 contract fell 12.51 to 92.56 and the 2027-12 contract fell 9.47 to 77.30."]
_cm_bad = ["The gap between the first-month and twelfth-month contracts rose 3.04, from 18.30 to 15.26.",
           "The first-month contract rose 12.51 to 92.56 while the twelfth-month contract fell 9.47.",
           "The gap between the two contracts fell 3.40 to 15.26."]


def _judged(s, r):
    a = DeskAnswer(facts=[], readings=[r], cites=[r.key], summary=s)
    return metrics.untraceable_numbers(a) + metrics.direction_problems(a)


checks.append(("the sentences a model would write from it pass: the gap's change with its direction, each end's, the contracts by their month; a wrong direction or a wrong figure does not",
               not any(_judged(s, _cm) for s in _cm_ok) and all(_judged(s, _cm) for s in _cm_bad),
               str([(s, _judged(s, _cm)) for s in _cm_ok if _judged(s, _cm)] + [s for s in _cm_bad if not _judged(s, _cm)])))
# The tester's findings on 1c20055 (22 Dec 2026). (1) A clause with no number that says the opposite of the reading
# passed: "the curve flattened", "the backwardation eased", "both ends moved the same way", "the first-month contract
# moved more", "only the front of the curve moved" over a reading whose gap rose with the ends moving apart.
# prose._curve_move_problems holds them to the reading. The December reading: front +0.66, far end -0.80, gap 13.28 to 14.74.


def _cmp(s, *rs):
    return _prose_b._curve_move_problems(DeskAnswer(facts=[], readings=list(rs), cites=[r.key for r in rs], summary=s), s)


def _all_ok(sentences, *rs):
    return [(s, p) for s in sentences if (p := _cmp(s, *rs) + (_judged(s, rs[0]) if len(rs) == 1 else []))]


def _all_bad(sentences, *rs):
    """The sentences NOT refused: by the rule itself, or (one reading) by the check an answer goes through."""
    return [s for s in sentences if not _cmp(s, *rs) or (len(rs) == 1 and not _judged(s, rs[0]))]


_dm_bad = ["The curve flattened over the 31 days.", "The gap rose 1.46 to 14.74, so the curve flattened.", "The backwardation eased over the 31 days.",
           "The gap between the first-month and twelfth-month contracts narrowed over the 31 days.", "The spread between the first-month and twelfth-month contracts narrowed.",
           "A narrower gap between the two ends followed.", "Both ends of the curve moved the same way.", "Both ends rose.", "Both ends of the curve fell.",
           "The first-month contract moved more.", "The front moved more than the back of the curve.", "The back of the curve moved less than the front.",
           "M12 was unchanged while M1 rose.", "The twelfth-month contract moved less than the first-month contract.",
           "The larger move was in the first-month contract.", "The gap rose 1.46, so the curve steepened at the far end rather than the front.",
           "The gap rose 1.46, mostly because the first-month contract rose.", "Only the front of the curve moved.", "Only the twelfth-month contract moved.",
           "The twelfth-month contract did not move.", "The first-month contract was unchanged.", "The gap rose 1.46 from 14.74 to 13.28.",
           "The first-month contract rose 0.66, from 90.61 to 89.95.",
           "The steepening came from the back end falling, not the front rising.", "The move came from the far end, not from the front.",
           "The curve steepened because the far end fell, not because the front rose.", "The curve steepened at the far end, not at the front.",
           "It was the far end that moved, not the front.", "The move came from the far end alone.", "The move came entirely from the far end.",
           "The whole move was at the far end.", "Neither end moved.", "The move was driven by the front.",
           "The smaller move was at the far end.", "The front did most of the work.", "Both contracts rose.", "The curve is flatter than a month ago.",
           "The curve did not steepen.", "The gap has not widened.", "The curve shifted up in parallel.",
           "The first-month contract rose faster than the twelfth-month contract.", "The twelfth-month contract fell more than the first-month contract.",
           "The far end did not move as much as the front.", "The gap widened because the first-month contract fell and the twelfth-month contract rose.",
           "The twelfth-month contract rose.", "The front fell while the far end fell.", "The gap narrowed and is no wider than before.",
           "The steepening came from the far end.", "The move came mostly from the back of the curve.", "Most of the move was at the far end.",
           "The change was driven by the far end.", "The gap narrowed by 1.46 to 14.74.",
           "The curve steepened, mostly because the twelfth-month contract fell.", "The far end did most of the work.",
           "The gap fell over the 31 days.", "The gap between the first-month and twelfth-month contracts fell.", "The backwardation fell.",
           "The backwardation decreased over the 31 days.", "The gap, which was 13.28, has fallen.", "The gap between the front and the far end fell.",
           "The gap, first minus twelfth, fell.", "The backwardation declined over the month."]
_dm_ok = ["The curve steepened over the 31 days.", "The backwardation deepened over the 31 days.", "The gap widened, from 13.28 to 14.74.",
          "The two ends moved in opposite directions; the twelfth-month contract moved more.",
          "The front rose 0.66 and the far end fell 0.80, so the gap between them rose 1.46 to 14.74.", "The first-month contract (2027-02) rose 0.66 to 90.61.",
          "The gap rose 1.46; the curve did not flatten, and the backwardation has not eased.", "The contradiction would end if the backwardation narrowed.",
          "The gasoline crack narrowed while the Brent curve stayed in backwardation.", "The first-month and second-month contracts moved the same way.",
          "Both ends moved: the front rose 0.66 and the far end fell 0.80.", "The second-month contract moved more than the first-month contract.",
          "The twelfth-month contract moved more than the first-month contract.", "The first-month contract moved less than the twelfth-month contract.",
          "The two ends did not move the same way.", "The twelfth-month contract, not the first-month contract, moved more.",
          "These are changes of contracts, not of the M1 and M12 series.", "Not only the front moved: the far end fell 0.80.",
          "This does not mean the front is tight.", "The far end moved more, not the front.", "The larger move was at the far end, not the front.",
          "The twelfth-month contract fell, not rose.", "The front rose, though not as much as the far end fell.",
          "The gap between the first-month and twelfth-month contracts widened by 1.46, from 13.28 to 14.74.", "The gap is 1.46 wider than 31 days before.",
          "The gap widened 1.46 to 14.74; the twelfth-month contract moved more.", "The gap rose over the 31 days.", "The gap rose as the far end fell.",
          "The backwardation increased.", "The gap grew.", "The gap has not fallen.", "Neither end stayed put.",
          "The curve is in backwardation and the far end fell.", "The gap between the far end, which fell 0.80, and the front rose 1.46.",
          "The gap between the two ends moved as the far end fell.",
          "With the curve in backwardation, refinery runs dropped and imports fell.", "The backwardation is steep and distillate stocks declined over the week.",
          "The curve is in backwardation, crude stocks fell and demand was weak.", "Steep backwardation is the signal that fires, and OPEC output fell.",
          "The gap between crude stocks and their norm fell.", "The gap between OPEC output and quota fell last month.",
          "The contradiction is a steep backwardation with refinery margins that dropped.", "The backwardation is steep even though stocks at Cushing declined.",
          "The gap rose although the far end fell.", "The gap reflects a far end that fell.",
          "The gap rose because of the front rising and the far end falling.", "The move was not entirely at the far end.",
          "The gap between Brent and WTI narrowed.", "The front-month Brent contract was unchanged on the day.",
          "The curve is in backwardation and the crack spread narrowed.", "The smaller move was in the first-month contract.",
          "The front did not move as much as the far end.", "The curve is steeper than a month ago.", "The curve did not flatten.",
          "The curve is steeper at the front than further out.", "The curve is flatter at the back than at the front.", "The far end fell more than the front rose.",
          "The gap widened because the first-month contract rose and the twelfth-month contract fell.",
          "The gap between the front and the far end rose.", "The premium of the front over the far end rose.",
          "The nearby-month series M1 fell over the same days, because it stepped to the next contract.", "The gap rose 1.46, from 13.28 to 14.74.", "The first-month contract rose 0.66, from 89.95 to 90.61.",
          _dm.context]
checks.append(("a clause with no number that says the opposite of the reading is refused: the gap's direction (flattened, eased, narrowed), the ends together (same way, both rose), which moved more, which alone, which not at all, and 'from A to B' the wrong way round; the true ones and the reading's own text pass",
               not _all_bad(_dm_bad, _dm) and not _all_ok(_dm_ok, _dm), str((_all_bad(_dm_bad, _dm), _all_ok(_dm_ok, _dm)))))
# the recording's reading says the other of each: the gap fell from 18.30 to 15.26, both ends fell, the first-month contract moved more
_cm_bad2 = ["The curve steepened.", "The backwardation deepened over the 30 days.", "The gap widened.", "The two ends moved in opposite directions.", "Both ends rose.",
            "The twelfth-month contract moved more.", "Only the first-month contract moved.", "The change came mainly from the far end of the curve.",
            "The front did not move as much as the far end.", "The curve did not flatten.", "The curve is steeper than it was 30 days before.",
            "The twelfth-month contract fell more than the first-month contract.", "The first-month contract rose.", "The move was driven by the front.",
            "The gap widened by 3.04, from 18.30 to 15.26.", "The gap rose.", "The backwardation increased over the 30 days."]
_cm_ok2 = ["The curve flattened.", "The backwardation eased over the 30 days.", "The gap narrowed, from 18.30 to 15.26.", "Both ends fell.",
           "Both ends moved the same way; the first-month contract moved more.", "The first-month contract moved more than the twelfth-month contract.",
           "WTI and Brent front-month futures moved in opposite directions over the week.", "The gap narrowed by 3.04, from 18.30 to 15.26.",
           "The first-month contract fell more than the twelfth-month contract.", "The twelfth-month contract fell less than the first-month contract.",
           "The curve did not steepen.", "The curve is steeper at the front than further out.", "The gap fell as both ends fell.",
           "The backwardation decreased.", "The curve is still in backwardation and refinery runs increased.",
           "The backwardation is steep and US crude production climbed to a seasonal high.", "The gap between crude stocks and their norm grew.", _cm.context]
checks.append(("held the other way on the recording's reading, whose gap fell with both ends falling and the first-month contract moving more",
               not _all_bad(_cm_bad2, _cm) and not _all_ok(_cm_ok2, _cm), str((_all_bad(_cm_bad2, _cm), _all_ok(_cm_ok2, _cm)))))
# one known limit, kept in sight: a clause of another kind still passes
checks.append(("a known limit: 'the move was small at the far end' still passes, though the far end moved more",
               not _cmp("The gap rose 1.46, from 13.28 to 14.74, and the move was small at the far end.", _dm), ""))
# a contango that grows is a wider gap; a curve that changed sides is not held; nor are two readings, nor a gap against a curve reading's own word
_cont = _rd.curve_move(_Curve(_but(_dec, M12=[(_d21, 93.61)], **{"2028_01": [(_d20, 92.61), (_d21, 93.61)]})), "brent", 30)
_flip = _rd.curve_move(_Curve(_but(_dec, M12=[(_d21, 91.61)], **{"2028_01": [(_d20, 89.61), (_d21, 91.61)]})), "brent", 30)
_week = _cm.model_copy(update={"key": "curve:brent", "context": "Brent is in backwardation. The curve has flattened over the week."})
checks.append(("the gap is held as a width: a contango that grew has widened; nothing is held when the curve changed sides, with two such readings, or against a curve reading that says the other word",
               (_cont.values["gap_before"], _cont.values["gap"]) == (-2.66, -3.0) and "fell 0.34, from -2.66 to -3.00" in _cont.context
               and _cmp("The contango narrowed.", _cont) and _cmp("The curve flattened.", _cont) and not _cmp("The contango widened.", _cont) and not _cmp("The contango deepened.", _cont)
               and (_flip.values["gap_before"], _flip.values["gap"]) == (0.34, -1.0) and not _cmp("The curve flattened.", _flip) and not _cmp("The curve steepened.", _flip)
               and _cmp("Both ends rose.", _flip) == [] and _cmp("Only the front of the curve moved.", _flip)
               and not _cmp("The curve flattened.", _dm, _cm) and not _cmp("Both ends rose.", _dm, _cm)
               and not _cmp("The curve flattened.", _dm, _week) and _cmp("Both ends rose.", _dm, _week), str((_cont and _cont.context, _flip and _flip.values))))
# (2) a contract that moved by the number of its own month: "(2027-02) rose 2.00" was refused, the 02 read as a change
_two = _rd.curve_move(_Curve(_but(_dec, **{"2027_02": [(_d20, 88.61), (_d21, 90.61)]})), "brent", 30)
_two_s = "The first-month contract (2027-02) rose 2.00 to 90.61."
checks.append(("a contract that moved by the number of its month: the reading's own sentence and its whole text pass (the 02 of 2027-02 is a name, not a change of 2.00), and a wrong direction beside it is still refused",
               _two.values["first_month_change"] == 2.0 and "the first-month contract (2027-02) rose 2.00 to 90.61" in _two.context
               and not _judged(_two_s, _two) and not _judged(_two.context, _two) and _judged("The first-month contract (2027-02) fell 2.00 to 90.61.", _two),
               str((_judged(_two_s, _two), _judged(_two.context, _two)))))
# (3) a contract that did not move
_still = _rd.curve_move(_Curve(_but(_dec, **{"2027_02": [(_d20, 90.61), (_d21, 90.61)]})), "brent", 30)
checks.append(("a contract that did not move reads 'did not move, at' its price, never 'did not move to', and the text passes the check",
               "the first-month contract (2027-02) did not move, at 90.61, the second-month contract (2027-03) rose 0.86 to 88.59" in _still.context
               and "did not move to" not in _still.context and "Only the twelfth-month contract moved." in _still.context and not _judged(_still.context, _still)
               and not _cmp("The first-month contract did not move.", _still) and _cmp("The twelfth-month contract did not move.", _still), str(_still.context)))
checks.append(("'not the front' and 'the far end alone' are refused of a curve whose other end moved, and pass when it did not; 'neither end moved' passes when neither did",
               _cmp("The gap fell because the far end rose, not the front.", _cont) and not _cmp("The gap rose because the far end fell, not the front.", _still)
               and not _cmp("The move came from the far end alone.", _still) and not _cmp("The whole move was at the far end.", _still)
               and _cmp("The whole move was at the front.", _still) and not _cmp("Neither end moved.", _rd.curve_move(_Curve(_but(_dec, **{"2027_02": [(_d20, 90.61), (_d21, 90.61)], "2028_01": [(_d20, 75.87), (_d21, 75.87)]})), "brent", 30)), ""))
# The adviser's public answers of 22 Dec 2026 (questions 129 to 131) said the table under the firing contradiction "was
# not in this result", "was not returned", "is empty", with the table printed under them: the model is handed the
# reading without the table. Its copy now ends with a note that says so, and a sentence that calls the table missing
# is refused in the summary and dropped as a caveat.
_lm = _con.for_model(live)
_denied = ["The contradiction firing is regime_curve_destruction; the server's table for it was not in this result.",
           "The server's draft table of explanations for this contradiction was not returned, so I cannot name the competing explanations.",
           "The server's explanations for this contradiction are not in the reading I received (its explanation table is empty).",
           "The table of explanations is missing.", "The explanation table is empty."]
_pointed = ["The table under the answer lists what could explain it, what would end it and how often it has fired.",
            "The data shows which end of the curve moved, not which explanation is right.",
            "The contradiction is marked as a draft not reviewed by an analyst."]


def _tp(s, r):
    return metrics.direction_problems(DeskAnswer(facts=[], readings=[r], cites=[r.key], summary=s))


_bare = live.model_copy(update={"table": []})
_cav = DeskAnswer(facts=[], readings=[live], cites=[live.key], summary="The contradiction regime_curve_destruction fires.", caveats=[_denied[1], _pointed[0]])
checks.append(("the model's copy of the signals reading has no table and ends with a note that it is not handed it and must not call it missing; the reader's reading keeps the table and has no such note; the instructions say the same",
               live.table and _lm.table == [] and _lm.context == f"{live.context} {_con.FOR_MODEL}" and "To the model" not in live.context
               and "Never say that it is missing, empty or not returned" in _con.FOR_MODEL and _lm.values == live.values
               and "never say that\n  table is missing, empty or not returned" in _agent.INSTRUCTIONS, str(_lm.context[-300:])))
checks.append(("a sentence that says the table of explanations is missing, empty or not returned is refused in the summary and dropped as a caveat; one that points to the table passes; with no table under the reading nothing is held",
               all(_tp(s, live) for s in _denied) and not any(_tp(s, live) for s in _pointed) and not any(_tp(s, _bare) for s in _denied)
               and _prose_b.clean_caveats(_cav) == [_pointed[0]],
               str(([s for s in _denied if not _tp(s, live)], [(s, _tp(s, live)) for s in _pointed if _tp(s, live)], _prose_b.clean_caveats(_cav)))))
# (5) the other market and a longer stretch: WTI's own contracts under WTI's name, 90 days back to a day 100 days before
_s12, _a03 = _dt.date(2026, 9, 12), _dt.date(2026, 8, 3)
_wti_rows = {"NYMEX.WTI.M1.D": [(_d21, 80.0)], "NYMEX.WTI.M2.D": [(_d21, 79.5)], "NYMEX.WTI.M12.D": [(_d21, 72.0)],
             "NYMEX.WTI.2027-02.D": [(_a03, 70.0), (_s12, 78.0), (_d20, 79.0), (_d21, 80.0)],
             "NYMEX.WTI.2027-03.D": [(_a03, 70.0), (_s12, 78.5), (_d20, 78.75), (_d21, 79.5)],
             "NYMEX.WTI.2028-01.D": [(_a03, 70.0), (_s12, 73.5), (_d20, 72.5), (_d21, 72.0)]}
_both = _Curve({**_dec, **_wti_rows})
_w90, _w30 = _rd.curve_move(_both, "wti", 90), _rd.curve_move(_both, "wti", 30)
_wd = _agent.Deps(source=_both)
_handed_w = _agent.get_curve_move(_NS24(deps=_wd, tool_call_id="t", prompt=None), "wti", 90)
checks.append(("WTI is read from WTI's own contracts under WTI's name, and Brent beside it from Brent's; 90 days reaches back to the latest day at least 90 days before (here 100) and no further than 45 days beyond the stretch, 30 days to another day; the tool hands out the market and the stretch it was asked for",
               _w90.key == "curve_move:wti:90" and _w90.title == "WTI futures (NYMEX CL): which end of the curve moved over 90 days"
               and _w90.series_ids == ["NYMEX.WTI.2027-02.D", "NYMEX.WTI.2027-03.D", "NYMEX.WTI.2028-01.D"]
               and (_w90.values["days_back"], _w90.values["first_month_change"], _w90.values["twelfth_month_change"], _w90.values["gap_before"], _w90.values["gap"]) == (100.0, 2.0, -1.5, 4.5, 8.0)
               and (_w30.key, _w30.values["days_back"], _w30.values["first_month_change"]) == ("curve_move:wti:30", 31.0, 1.0)
               and _rd.curve_move(_both, "brent", 30).values == _dm.values and _dm.title == "Brent futures (NYMEX BZ, settles on ICE Brent): which end of the curve moved over 30 days"
               and _rd.curve_move(_Curve(_dec), "wti", 30) is None and _rd.curve_move(_Curve(_wti_rows), "brent", 30) is None
               and _rd.curve_move(_both, "wti", 120).values["days_back"] == 140.0 and _rd.curve_move(_both, "wti", 97).values["days_back"] == 100.0
               and _rd.curve_move(_Curve({**_wti_rows, **{k: [r for r in v if r[0] != _s12] for k, v in _wti_rows.items() if "20" in k}}), "wti", 90) is None
               and _rd.curve_move(_Curve({**_wti_rows, **{k: v[2:] for k, v in _wti_rows.items() if "20" in k}}), "wti", 90) is None
               and _handed_w.key == "curve_move:wti:90" and _handed_w.values == _w90.values and _wd.looked == {"curve_move:wti:90"}
               and _rd.compute(_both, "curve_move:wti:90") == _w90, str(_w90 and (_w90.key, _w90.title, _w90.values))))
# "mostly" needs the end to have moved at least twice as far as the other; a contango's gap widens as it falls
checks.append(("the move is 'mostly' one end's, 'driven by' it or 'most of' it only when that end moved at least twice as far as the other (2.00 against 0.80; not 0.80 against 0.66); the gap's change may be said with widened or narrowed, by the gap's side",
               not _cmp("The move came mostly from the front.", _two) and not _cmp("The move was driven by the front.", _two) and not _cmp("The front did most of the work.", _two)
               and _cmp("The move came mostly from the far end.", _two) and _cmp("The move came mostly from the back of the curve.", _dm)
               and _cmp("The move came from the front alone.", _two) and _cmp("The move came entirely from the front.", _two)
               and not _judged("The gap widened by 0.34, from -2.66 to -3.00.", _cont) and _judged("The gap narrowed by 0.34, from -2.66 to -3.00.", _cont)
               and not _judged("The gap fell 0.34, from -2.66 to -3.00.", _cont) and _judged("The gap widened by 0.66 to 90.61.", _dm)
               and _prose_b._gap_words(DeskAnswer(facts=[], readings=[_flip], cites=[_flip.key], summary="")) is None
               and _judged("The gap widened by 1.34.", _flip), str((_judged("The gap widened by 0.34, from -2.66 to -3.00.", _cont), _cmp("The move came mostly from the front.", _two)))))
# equal moves, one end still, a parallel shift, and the rule on a caveat's own text (the tester's planted mistakes that stayed green on a7c8b7d)
_eq = _rd.curve_move(_Curve(_but(_dec, **{"2027_02": [(_d20, 90.11), (_d21, 90.61)], "2028_01": [(_d20, 76.37), (_d21, 75.87)]})), "brent", 30)
_par = _rd.curve_move(_Curve(_but(_dec, **{"2027_02": [(_d20, 88.61), (_d21, 90.61)], "2028_01": [(_d20, 73.87), (_d21, 75.87)]})), "brent", 30)
_cav_wrong = DeskAnswer(facts=[], readings=[_dm], cites=[_dm.key], summary="The gap rose 1.46, from 13.28 to 14.74.",
                        caveats=["The curve flattened over the 31 days.", "The two ends moved in opposite directions."])
_cav_right = DeskAnswer(facts=[], readings=[_dm], cites=[_dm.key], summary="The curve flattened over the 31 days.", caveats=["The two ends moved in opposite directions."])
checks.append(("with equal moves neither end moved more; of an end that did not move 'rather than', 'from 90.61 to 90.61' and 'moved less' pass and 'both ends moved' does not; a sentence with a figure that is not the reading's is not held for an end's direction; a parallel shift may be called one; in a caveat the caveat's own text is read, not the summary",
               _cmp("The first-month contract moved more.", _eq) and _cmp("The twelfth-month contract moved more.", _eq) and not _cmp("The two ends moved by the same amount.", _eq)
               and not _cmp("The gap rose at the far end rather than the front.", _still) and not _cmp("The first-month contract stayed, from 90.61 to 90.61.", _still)
               and not _cmp("The first-month contract moved less than the twelfth-month contract.", _still) and _cmp("Both ends moved.", _still)
               and _cmp("The front moved while the far end fell.", _still) and _cmp("The first-month contract rose.", _still)
               and not _cmp("M1 fell 1.96 over the same days.", _dm) and _cmp("M1 fell over the same days.", _dm)
               and not _cmp("The curve shifted up in parallel.", _par) and _cmp("The curve shifted down in parallel.", _par) == [] and _cmp("Both ends fell.", _par)
               and _prose_b.clean_caveats(_cav_wrong) == ["The two ends moved in opposite directions."]
               and _prose_b.clean_caveats(_cav_right) == ["The two ends moved in opposite directions."] and metrics.direction_problems(_cav_right),
               str((_prose_b.clean_caveats(_cav_wrong), _prose_b.clean_caveats(_cav_right), _eq and _eq.context[-200:]))))
# the tester's findings on 935cead: the gap's own verb; "not because the front fell" when it rose; only "neither end moved"; the table rule on the
# table itself; "in parallel" within a tenth, not a half; the gap's words with two readings
_near = _rd.curve_move(_Curve(_but(_dec, **{"2027_02": [(_d20, 88.61), (_d21, 90.61)], "2028_01": [(_d20, 74.37), (_d21, 75.87)]})), "brent", 30)
_two_r = DeskAnswer(facts=[], readings=[_dm, _cm], cites=[_dm.key, _cm.key], summary="The gap widened by 1.46, from 13.28 to 14.74.")
checks.append(("the gap's own verb goes by its change and a contango's 'increased' by its width; 'not because the front fell' passes when the front rose; 'neither end fell' and 'neither end stayed put' are not 'neither end moved'; a parallel shift is within a tenth; with two readings the gap's words are no direction",
               _cmp("The gap fell 0.80, from 13.94 to 14.74.", _still) and not _cmp("The gap rose 0.80, from 13.94 to 14.74.", _still) and _cmp("Neither end moved.", _still)
               and not _cmp("The gap fell 0.34.", _cont) and not _cmp("The contango increased.", _cont) and _cmp("The contango fell.", _cont) and _cmp("The gap rose.", _cont)
               and not _cmp("The gap fell because the far end rose, not because the front fell.", _cont) and _cmp("The gap fell because the far end rose, not because the front rose.", _cont)
               and not _cmp("Neither end fell.", _par) and _cmp("The curve shifted up in parallel.", _near) and (_near.values["first_month_change"], _near.values["twelfth_month_change"]) == (2.0, 1.5)
               and not _cmp("The gap fell.", _flip) and _cmp("The gap rose.", _flip) and metrics.direction_problems(_two_r)
               and not _judged("The gap widened by 1.46, from 13.28 to 14.74.", _dm), str((_cmp("The gap fell 0.34.", _cont), _cmp("Neither end fell.", _par), _flip.values["gap_change"]))))
_explained = ["The data does not say which explanation is right, because port figures are not available.", "One explanation is that tanks at Cushing are nearly empty.",
              "The explanations are in the table under this answer."]
_denied2 = ["The reading does not list the explanations.", "The table is blank.", "I do not have the explanations.", "The explanations were not returned."]
checks.append(("the table rule holds a sentence that says the table or its explanations are not there, and leaves one that only has the words in it",
               all(_tp(s, live) for s in _denied2) and not any(_tp(s, live) for s in _explained), str(([s for s in _denied2 if not _tp(s, live)], [s for s in _explained if _tp(s, live)]))))
checks.append(("a sentence that names another market than the reading's is left alone: a WTI reading holds 'the WTI curve flattened' and not 'the Brent curve flattened', a Brent reading the reverse",
               _cmp("The WTI curve flattened.", _w90) and not _cmp("The Brent curve flattened.", _w90) and not _cmp("The WTI curve flattened.", _dm)
               and _cmp("The Brent curve flattened.", _dm), ""))
# (4) a reading that cannot be built: the refusal tells the model not to try other stretches
try:
    _agent.get_curve_move(_NS24(deps=_agent.Deps(source=_Curve(_wti_rows)), tool_call_id="t", prompt=None), "brent")
    _no_curve = ""
except _Retry as e:
    _no_curve = str(e)
checks.append(("when the contracts cannot be followed the refusal says so and tells the model not to ask again with other days",
               "could not be followed over 30 days" in _no_curve and "Do not ask again with other days: go on without this reading." in _no_curve, _no_curve))
_td = _agent.Deps(source=source)
_handed_cm = _agent.get_curve_move(_NS24(deps=_td, tool_call_id="t", prompt=None), "brent")
try:
    _agent.get_curve_move(_NS24(deps=_agent.Deps(source=source), tool_call_id="t", prompt=None), "brent", 3)
    _days_refused = False
except _Retry as e:
    _days_refused = "days must be 7 to 120" in str(e)
checks.append(("the tool hands the reading out with its units, keeps it for the answer and notes the look as taken; a stretch outside 7 to 120 days is refused with the range",
               _handed_cm.key == _ck and _handed_cm.values == _cm_values and _handed_cm.value_units.get("gap_change") == "USD/bbl"
               and _td.readings[_ck] is _handed_cm and _td.looked == {_ck} and _handed_cm.look_further == [] and _days_refused, str(_td.looked)))
# two contradictions firing: the second is crude_build_products_at_lows, whose look is the crude balance
_two_doc = _json.loads(_json.dumps(_evald))
_two_doc["contradictions"] = _two_doc["contradictions"] + [
    {"id": "crude_build_products_at_lows", "active": True, "severity": "mild", "score": 0.2,
     "basis": {"requires": [{"id": "crude_build_above_usual", "score": 0.2}, {"id": "gasoline_undersupplied", "score": 0.2},
                            {"id": "distillate_undersupplied", "score": 0.2}]},
     "explanation": {"narrative": "Crude built while both products are low.", "trigger": "three signals fire"}}]
_two = engine.signals(_Over({"derived_signals": lambda req: source.action("derived_signals", req) if req.get("schema") else _two_doc}))
checks.append(("with two contradictions firing the table has both, and only the first one's look is taken: the rest of the room is the single signals'",
               _con.firing(_two) == ["regime_curve_destruction", "crude_build_products_at_lows"]
               and [r[0] for r in _two.table].count("How often it has fired") == 2 and [r[0] for r in _two.table][-1] == "Status of this table"
               and [x["key"] for x in _sl.looks(_two)] == [_ck, "record:crude_undersupplied"], str([x["key"] for x in _sl.looks(_two)])))
_fixed_first = engine.signals(_with_contradictions(lambda c: {**c, "id": "crude_build_products_at_lows"} if c.get("active") else c))
_mine = _sl.looks(_fixed_first)
_mine[0]["args"]["product"] = "distillate"
checks.append(("another contradiction's look comes first in its turn, and the looks handed out are copies: changing one changes neither the table of looks nor the next reading's",
               [x["key"] for x in _mine] == ["balance:crude", "record:crude_undersupplied"]
               and _con.LOOKS["crude_build_products_at_lows"]["args"] == {"product": "crude"}
               and _sl.looks(_fixed_first)[0]["args"] == {"product": "crude"} and _sl.looks(live)[0] is not _con.LOOKS["regime_curve_destruction"],
               str(_con.LOOKS["crude_build_products_at_lows"]["args"])))
checks.append(("a firing contradiction's look comes first, once, and the single signals keep the rest; a question about crude stocks keeps crude's two looks; a gas question owes none",
               _looks_for("Which signals are firing?") == [_ck, "record:crude_undersupplied"] and _looks_for("How steep is the curve?") == [_ck]
               and _looks_for("Are the timespreads tight?") == [_ck]
               and _looks_for("Is crude short?") == ["record:crude_undersupplied", "balance:crude"] and _looks_for(_gasq) == []
               and _looks_for(None) == [_ck, "record:crude_undersupplied"] and [x["key"] for x in _sl.looks(live)] == [_ck, "record:crude_undersupplied"],
               str((_looks_for("Which signals are firing?"), _looks_for("How steep is the curve?"), _looks_for("Is crude short?")))))
checks.append(("a word shared with another market owes no look for an oil contradiction (a yield curve, a gas curve, gas storage, an LNG build-out, a gas spread); a word about the signals still does",
               all(_looks_for(q) == [] for q in ("Is the yield curve inverted?", "Is the gas forward curve in contango?", "How steep is the TTF curve?"))
               and not _sl.asked_about_contradiction("forced_storage_build", "How full is EU gas storage?")
               and not _sl.asked_about_contradiction("crude_build_products_at_lows", "Is the LNG build-out slowing?")
               and not _sl.asked_about_contradiction("fundamental_rally", "What is the spread between TTF and Henry Hub?")
               and _sl.asked_about_contradiction("fundamental_rally", "How are funds positioned?")
               and _sl.asked_about_contradiction("forced_storage_build", "Is Cushing storage filling?")
               and _sl.asked_about_contradiction("regime_curve_destruction", "Which signals fire for gas?")
               and _looks_for("Which signals fire for gas?")[:1] == [_ck],
               str([(q, _looks_for(q)) for q in ("Is the yield curve inverted?", "Is the gas forward curve in contango?", "Which signals fire for gas?")])))
_prefix = {"get_curve_move": "curve_move:", "get_balance": "balance:", "get_crack_spread": "crack:", "get_curve": "curve:",
           "get_positioning": "positioning:", "get_maintenance": "maintenance:", "get_changes": "changes:",
           "get_crude_with_reserve": "crude_with_reserve:"}
checks.append(("each look's call is a tool of the agent with those arguments, and its key is the key that tool's reading has, as key_of computes it from the call",
               all(callable(getattr(_agent, lk["tool"], None)) and set(lk["args"]) <= set(_inspect.signature(getattr(_agent, lk["tool"])).parameters)
                   and lk["key"].startswith(_prefix[lk["tool"]]) and len(lk["why"]) > 80 and _sl.key_of(lk["tool"], lk["args"]) == lk["key"]
                   for lk in _con.LOOKS.values())
               and all(_sl.key_of(lk["tool"], lk["args"]) == lk["key"] for lks in _sl.SIGNAL_LOOKS.values() for lk in lks)
               and _cm.key == _cl["key"] and _con.LOOKS["crude_build_products_at_lows"]["key"] == "balance:crude"
               and _con.LOOKS["forced_storage_build"]["key"] == _rd.curve(source, "wti").key, _cm.key))
checks.append(("a call's key comes from its tool and its arguments: the look with or without its 30 days, another stretch is another reading; a tool no look calls has none",
               _sl.key_of("get_curve_move", {"market": "brent"}) == _ck and _sl.key_of("get_curve_move", {"market": "brent", "days": 30}) == _ck
               and _sl.key_of("get_curve_move", {"market": "brent", "days": 7}) == "curve_move:brent:7"
               and _sl.key_of("get_curve_move", {"market": "wti"}) == "curve_move:wti:30"
               and _sl.key_of("get_record", {"signal": "crack_extreme"}) == "record:crack_extreme"
               and _sl.key_of("get_balance", {"product": "crude"}) == "balance:crude" and _sl.key_of("get_latest", {"series_ids": ["PET.RWTC.D"]}) is None
               and _sl.key_of("get_curve_move", {}) is None, ""))


class _NoCurve:
    """The frozen source without the nearby months of the Brent curve: the look's reading cannot be built."""

    def __getattr__(self, name):
        return getattr(source, name)

    def history(self, sid, start=None):
        return [] if sid.startswith("ICE.BRENT.M") else source.history(sid, start)


_busy = _agent.Deps(source=_NoCurve())
try:
    _agent.get_curve_move(_NS24(deps=_busy, tool_call_id="t", prompt=None), "brent")
    _was_refused = False
except _Retry:
    _was_refused = True
_asked = live.model_copy(update={"look_further": _sl.looks(live)})
checks.append(("a look the data refuses is a look taken: the answer does not owe it again, and still owes the other; over another stretch of days it is another reading and the look is still owed",
               _was_refused and _busy.looked == {_ck} and [x["key"] for x in _sl.owed([_asked], _busy.looked, {}, [])[0]] == ["record:crude_undersupplied"]
               and [x["key"] for x in _sl.owed([_asked], set(), {}, [])[0]] == [_ck, "record:crude_undersupplied"]
               and [x["key"] for x in _sl.owed([_asked], {"curve_move:brent:7"}, {}, [])[0]] == [_ck, "record:crude_undersupplied"]
               and _sl.owed([_asked], {_ck, "record:crude_undersupplied"}, {_ck: _cm}, ["signals:live"])[1] == [_ck], str(_busy.looked)))
_short_rows = [{"series_id": "ICE.BRENT.M1.D", "current_period": "20261120", "current_value": 92.56, "prev_period": "20261021", "prev_value": 108.82,
                "abs_change": -16.26, "pct_change": -14.942106, "move_zscore": 0.860591, "days_back": 30},
               {"series_id": "ICE.BRENT.M2.D", "current_period": "20261120", "current_value": 89.87, "prev_period": "20261021", "prev_value": 105.07,
                "abs_change": -15.2, "pct_change": -14.466546, "move_zscore": 0, "days_back": 30}]
_short = engine.changes(_Over({"changes": {"lookback_days": 30, "changes": _short_rows}}), ["ICE.BRENT.M1.D", "ICE.BRENT.M2.D"], 30)
checks.append(("a move score the server could not compute (0 beside a move that is not 0) is left out, and the text says for which series",
               "ICE.BRENT.M2.D.move_zscore" not in _short.values and _short.values.get("ICE.BRENT.M1.D.move_zscore") == 0.860591
               and "ICE.BRENT.M2.D.pct_change" in _short.values and "No move_zscore for ICE.BRENT.M2.D: too few earlier moves" in _short.context
               and "move_zscore 0," not in _short.context and "move_zscore 0;" not in _short.context, _short.context[-420:]))
_flat_rows = [{"series_id": "ICE.BRENT.M1.D", "current_period": "20261120", "current_value": 92.56, "prev_period": "20261021", "prev_value": 92.56,
               "abs_change": 0.0, "pct_change": 0.0, "move_zscore": 0, "days_back": 30},
              {"series_id": "ICE.BRENT.M12.D", "current_period": "20261120", "current_value": 77.3, "prev_period": "20261021", "prev_value": 87.73,
               "abs_change": -10.43, "pct_change": -11.88875, "move_zscore": 1.633148, "days_back": 30}]
_flat = engine.changes(_Over({"changes": {"lookback_days": 30, "changes": _flat_rows}}), ["ICE.BRENT.M1.D", "ICE.BRENT.M12.D"], 30)
checks.append(("a score of 0 beside a move of 0 is the server's figure and stays",
               _flat.values.get("ICE.BRENT.M1.D.move_zscore") == 0.0 and "No move_zscore" not in _flat.context, _flat.context[-200:]))
checks.append(("the instructions say to report what a contradiction's look showed and not to choose between its explanations",
               "Do not say which explanation of the contradiction is the right one" in _agent.INSTRUCTIONS
               and "a signal or a contradiction fired in it" in _agent.INSTRUCTIONS
               and "Add no conclusion of your own to it" in _agent.INSTRUCTIONS and "get_curve_move (which end" in _agent.INSTRUCTIONS
               and "say what the reading's own text says" in _agent.INSTRUCTIONS, ""))

# the maintenance reading: what each week is compared with, and the gap under its true name only
_util = _Hit(series_id="PET.WPULEUS3.W", name="U.S. Percent Utilization of Refinery Operable Capacity", units="Percent", frequency="W")
_mdoc = {"series_id": "PET.WPULEUS3.W", "mode": "trend", "frequency": "W", "baseline": "the mean of the 12 observations before each one",
         "scan_weeks": 52, "threshold_z": -1.5, "lookback_years": 5, "trend_window": 12, "flagged_count": 1, "event_count": 1,
         "events": [{"start": "20260918", "end": "20261002", "weeks": 3, "trough_zscore": -3.999154, "trough_period": "20260918",
                     "avg_delta_vs_baseline": -3.513889, "avg_delta_vs_seasonal": -3.513889}],
         "flagged_weeks": [{"period": "20260918", "value": 94.0, "trend_mean": 96.816667, "trend_std": 0.704316, "delta": -2.816667,
                            "zscore": -3.999154, "flagged": True}]}
_mold_doc = {**{k: v for k, v in _mdoc.items() if k != "baseline"},
             "events": [{k: v for k, v in _mdoc["events"][0].items() if k != "avg_delta_vs_baseline"}]}
_mnew = engine.maintenance(_Over({"maintenance_signal": _mdoc}, {"PET.WPULEUS3.W": _util}))
_mold = engine.maintenance(_Over({"maintenance_signal": _mold_doc}, {"PET.WPULEUS3.W": _util}))
checks.append(("the maintenance reading says what each week is compared with and gives the gap under its true name only; an answer of the old form is passed on as it came",
               _mnew.values.get("events.1.avg_delta_vs_baseline") == -3.513889 and not any("seasonal" in k for k in _mnew.values)
               and "seasonal" not in _mnew.context
               and _mnew.context.startswith("Each week's value is compared with the mean of the 12 observations before each one. Maintenance events: start 2026-09-18")
               and _mnew.value_units.get("trend_window") == "1" and _mnew.value_units.get("events.1.avg_delta_vs_baseline") == "Percent"
               and _mnew.values.get("baseline_observations") == 12.0 and "baseline_observations" not in _mold.values
               and _mold.values.get("events.1.avg_delta_vs_seasonal") == -3.513889 and _mold.context.startswith("Maintenance events: start 2026-09-18"),
               _mnew.context[:200] + " | " + str(sorted(_mnew.values))))
_base_said = ["Each week is compared with the mean of the 12 weeks before it.",
              "In the event from 2026-09-18 to 2026-10-02 utilisation averaged 3.51 percent below that mean.",
              "Utilisation was 94.0 percent in the week of 2026-09-18, against a mean of 96.82 percent over the weeks before."]
checks.append(("a flagged week's own level and the mean it is compared with are values of the maintenance reading, with the series' unit",
               _mnew.values.get("flagged.1.value") == 94.0 and _mnew.values.get("flagged.1.trend_mean") == 96.816667
               and _mnew.value_units.get("flagged.1.value") == "Percent" and _mnew.value_units.get("flagged.1.zscore") == "1"
               and "flagged.1.flagged" not in _mnew.values and not any(k.startswith("flagged_weeks.") for k in _mnew.values)
               and bool(_said("Utilisation was 91.0 percent in the week of 2026-09-18.", [_mnew])),
               str({k: v for k, v in _mnew.values.items() if k.startswith("flagged")})))
checks.append(("a sentence that states the baseline, and one that states the gap, pass over it",
               not any(_said(s, [_mnew]) for s in _base_said), str([(s, _said(s, [_mnew])) for s in _base_said if _said(s, [_mnew])])))

# the next scheduled release
_D = _dt.date
_h26, _h21 = _rel.us_federal_holidays(2026), _rel.us_federal_holidays(2021)
checks.append(("US federal holidays: the fixed days, the Monday and Thursday ones, and a weekend day observed on the working day beside it",
               _h26.get(_D(2026, 12, 25)) == "Christmas Day" and _h26.get(_D(2026, 11, 26)) == "Thanksgiving Day" and _h26.get(_D(2026, 5, 25)) == "Memorial Day"
               and _h26.get(_D(2026, 7, 3)) == "Independence Day" and _D(2026, 7, 4) not in _h26 and _h26.get(_D(2026, 1, 19)) == "Martin Luther King Jr. Day"
               and _h26.get(_D(2026, 9, 7)) == "Labor Day" and _h26.get(_D(2026, 10, 12)) == "Columbus Day" and _h26.get(_D(2026, 2, 16)) == "Washington's Birthday"
               and _h21.get(_D(2021, 12, 31)) == "New Year's Day" and _h21.get(_D(2021, 12, 24)) == "Christmas Day" and _h21.get(_D(2021, 7, 5)) == "Independence Day"
               and len(_h26) == 11 and all(d.weekday() < 5 for d in list(_h26) + list(_h21)), str(sorted(_h26.items()))))
# The day after counts too (the tester's review, 22 Dec 2026): the gas storage report listed for Thursday 24 Dec 2026
# came out on the 23rd, "Christmas Eve and Christmas Day". A holiday two days on does not count.
checks.append(("a holiday is in a release's way when it falls on its day, on the day after, or earlier in its week; not when it comes two days later",
               _rel.holiday_in_the_way(_D(2026, 12, 23)) is None and _rel.holiday_in_the_way(_D(2026, 12, 25)) == (_D(2026, 12, 25), "Christmas Day")
               and _rel.holiday_in_the_way(_D(2026, 12, 24)) == (_D(2026, 12, 25), "Christmas Day")
               and _rel.holiday_in_the_way(_D(2026, 12, 31)) == (_D(2027, 1, 1), "New Year's Day") and _rel.holiday_in_the_way(_D(2026, 12, 30)) is None
               and _rel.holiday_in_the_way(_D(2027, 1, 20)) == (_D(2027, 1, 18), "Martin Luther King Jr. Day")
               and _rel.holiday_in_the_way(_D(2026, 11, 25)) == (_D(2026, 11, 26), "Thanksgiving Day")
               and _rel.holiday_in_the_way(_D(2026, 11, 24)) is None and _rel.holiday_in_the_way(_D(2026, 11, 27)) == (_D(2026, 11, 26), "Thanksgiving Day")
               and _rel.holiday_in_the_way(_D(2027, 1, 1)) == (_D(2027, 1, 1), "New Year's Day")
               and _rel.holiday_in_the_way(_D(2026, 12, 2)) is None, ""))
_cal = [{"date": "2026-11-24 20:30 UTC", "date_short": "Tue Nov 24", "label": "API Weekly Oil Stocks", "category": "API", "days_out": 3.4},
        {"date": "2026-11-25 14:30 UTC", "date_short": "Wed Nov 25", "label": "EIA Weekly Petroleum Status Report", "category": "EIA", "days_out": 4.0},
        {"date": "2026-11-25 19:30 UTC", "date_short": "Wed Nov 25", "label": "CFTC Commitments of Traders (Monday positions)", "category": "CFTC", "days_out": 4.2},
        {"date": "2026-11-27 19:30 UTC", "date_short": "Fri Nov 27", "label": "CFTC Commitments of Traders", "category": "CFTC", "days_out": 6.2},
        {"date": "2026-12-02 14:30 UTC", "date_short": "Wed Dec 02", "label": "EIA Weekly Petroleum Status Report", "category": "EIA", "days_out": 11.0},
        {"date": "2026-12-10 12:00 UTC", "date_short": "Thu Dec 10", "label": "OPEC Monthly Oil Market Report", "category": "OPEC", "days_out": 19.0}]
_nx = _rel.next_for(["PET.WCESTUS1.W", "PET.RWTC.D", "CFTC.WTI.MM_Net", "PET.WDISTUS1.W", "ICE.BRENT.M1.D", "PET.WCESTUS1.W", "OPEC.X.A"], _cal, _D(2026, 11, 21))
checks.append(("the next release of each report, earliest first, with the series it updates, each once; a daily price and a futures month have none",
               _nx == [("CFTC Commitments of Traders (Monday positions)", _D(2026, 11, 25), ["CFTC.WTI.MM_Net"]),
                       ("EIA Weekly Petroleum Status Report", _D(2026, 11, 25), ["PET.WCESTUS1.W", "PET.WDISTUS1.W"]),
                       ("OPEC Monthly Oil Market Report", _D(2026, 12, 10), ["OPEC.X.A"])], str(_nx)))
checks.append(("asked on the day of a release it is still the next one; the day after, the one that follows is; with none left on the calendar, none",
               _rel.next_for(["CFTC.WTI.MM_Net"], _cal, _D(2026, 11, 25))[0][:2] == ("CFTC Commitments of Traders (Monday positions)", _D(2026, 11, 25))
               and _rel.next_for(["CFTC.WTI.MM_Net"], _cal, _D(2026, 11, 26))[0][:2] == ("CFTC Commitments of Traders", _D(2026, 11, 27))
               and _rel.next_for(["PET.WCESTUS1.W"], _cal, _D(2026, 12, 3)) == [], ""))
_ruled = {s: any(ids.match(s) for ids, _ in _rel.RULES) for s in (
    "PET.WCESTUS1.W", "PET.WPULEUS3.W", "PET.W_EPC0_SAX_YCUOK_MBBL.W", "PET.WGFUPUS2.4", "NG.NW2_EPG0_SWO_R48_BCF.W", "CFTC.WTI.MM_Net",
    "PET.RWTC.W", "PET.EMM_EPM0_PTE_NUS_DPG.W", "PET.RWTC.D", "ICE_COT.BRENT.MM_Net", "ICE.BRENT.M1.D", "PET.WCESTUS1.M",
    "PET.W_EPD2F_PRS_NUS_DPG.W", "PET.W_EPLLPA_PRS_NUS_DPG.W")}
checks.append(("the weekly petroleum tables, gas storage and the positioning report have a rule; weekly and daily prices (the heating oil and propane ones too), ICE's own report and a monthly series have none",
               [s for s, hit in _ruled.items() if hit] == ["PET.WCESTUS1.W", "PET.WPULEUS3.W", "PET.W_EPC0_SAX_YCUOK_MBBL.W", "PET.WGFUPUS2.4",
                                                           "NG.NW2_EPG0_SWO_R48_BCF.W", "CFTC.WTI.MM_Net"], str(_ruled)))
_cs = _Over({"upcoming_events": {"count": len(_cal), "days": 45, "events": _cal}})
_ln = _rel.line(_cs, ["PET.WCESTUS1.W", "CFTC.WTI.MM_Net"])
checks.append(("the line names each report and the date of its next release (not the series it updates: 28 Dec 2026), asks for 45 days, gives no time of day, and says the calendar does not move for holidays",
               _ln == ("Next scheduled release: CFTC Commitments of Traders (Monday positions), listed for 2026-11-25, the day before Thanksgiving Day "
                       "(2026-11-26), a US public holiday: the day may move; EIA Weekly Petroleum Status Report, listed for "
                       "2026-11-25, the day before Thanksgiving Day (2026-11-26), a US public holiday: the day may move. " + _rel.NOTE)
               and "(updates" not in _ln and "PET." not in _ln and "CFTC.WTI" not in _ln
               and _cs.asked == [("upcoming_events", {"days": 45})] and "UTC" not in _ln and "does not move a release for a public holiday" in _ln
               and _rel.line(_Over({"upcoming_events": {"events": [e for e in _cal if e["date"] >= "2026-12"]}}), ["PET.WCESTUS1.W"])
               == "Next scheduled release: EIA Weekly Petroleum Status Report, on 2026-12-02. " + _rel.NOTE
               + " By this calendar already released and not in these figures yet: EIA Weekly Petroleum Status Report for the week to 2026-11-20"
                 " (the figures here end with the week to 2026-11-13).", _ln))
_late = _Over({"upcoming_events": {"events": [e for e in _cal if "Monday positions" not in e["label"]]
                                   + [{"date": "2026-12-25 19:30 UTC", "label": "EIA Weekly Natural Gas Storage", "category": "EIA"}]}})
_lh = _rel.line(_late, ["CFTC.WTI.MM_Net", "NG.NW2_EPG0_SWO_R48_BCF.W"])
_eve = _rel.line(_Over({"upcoming_events": {"events": [{"date": "2026-12-24 14:30 UTC", "label": "EIA Weekly Natural Gas Storage", "category": "EIA"}]}}),
                 ["NG.NW2_EPG0_SWO_R48_BCF.W"])
checks.append(("a release listed for the day before a holiday says so: the gas storage report of Christmas week 2026, which came out a day early",
               "EIA Weekly Natural Gas Storage, listed for 2026-12-24, the day before Christmas Day (2026-12-25), a US public holiday: the day may move. " in _eve
               and "(updates" not in _eve, _eve))
checks.append(("a release listed in a holiday's week, or on the holiday, says so and does not guess the day",
               "CFTC Commitments of Traders, listed for 2026-11-27, in the week of Thanksgiving Day (2026-11-26), a US public holiday: the day may move; " in _lh
               and "EIA Weekly Natural Gas Storage, listed for 2026-12-25, which is Christmas Day, a US public holiday: expect another day. " in _lh, _lh))
_unasked = _Over({"upcoming_events": {"events": _cal}})
checks.append(("an answer whose series no report on the calendar updates gets no line, and the calendar is not asked",
               _rel.line(_unasked, ["PET.RWTC.D", "ICE.BRENT.M1.D"]) == "" and _unasked.asked == [], str(_unasked.asked)))
checks.append(("a calendar that cannot be read gives no line: the server's refusal, an answer with no events, and the recording, which holds none",
               _rel.line(_Over({"upcoming_events": ServerError("busy")}), ["PET.WCESTUS1.W"]) == "" and _rel.line(_Over({"upcoming_events": {}}), ["PET.WCESTUS1.W"]) == ""
               and _rel.line(source, ["PET.WCESTUS1.W"]) == "", ""))
_cc = _agent.code_caveats(_cs, DeskAnswer(facts=[], readings=[live], cites=[live.key], summary="The tables show it."))
checks.append(("code adds the line to an answer's caveats, once and last",
               len(_cc) >= 2 and _cc[-1].startswith("Next scheduled release: ") and _cc[-1].endswith(_rel.NOTE)
               and sum(c.startswith("Next scheduled release") for c in _cc) == 1 and "EIA Weekly Petroleum Status Report" in _cc[-1], str(_cc[-1:])))
_dated = DeskAnswer(facts=[], readings=[live], cites=[live.key], summary="The tables show it.", caveats=[_ln])
_faked = DeskAnswer(facts=[], readings=[live], cites=[live.key], summary="The tables show it.",
                    caveats=["Next scheduled release: the EIA report, on 2026-11-30."])
checks.append(("the line is code's: its dates are not traced as the model's, and a caveat the model writes with the same opening is removed",
               metrics.untraceable_numbers(_dated) == [] and _prose_b.clean_caveats(_faked) == []
               and bool(metrics.untraceable_numbers(DeskAnswer(facts=[], readings=[live], cites=[live.key], summary="The next report is on 2026-11-30."))),
               str(metrics.untraceable_numbers(_dated))))
checks.append(("on the recording, which holds no calendar, an answer's caveats are what they were",
               not any(c.startswith("Next scheduled release") for c in _agent.code_caveats(source, DeskAnswer(facts=[], readings=[live], cites=[live.key], summary="The tables show it."))), ""))

# ---- the calendar reading itself says what the calendar is (23 Dec 2026) ----------------------------------------------
# The server's calendar as it stood on 23 Dec 2026, 19:30 UTC, for 14 days (days_out made up). Against the
# publishers' own pages four of its days were wrong (the tester): gas storage of 24 Dec came out on the 23rd, the
# CFTC published nothing on 25 Dec and on 1 Jan, and payrolls are on 8 Jan. Asked for directly it said none of that.
_xm = [{"date": "2026-12-23 19:30 UTC", "date_short": "Wed Dec 23", "label": "CFTC Commitments of Traders (Monday positions)", "category": "CFTC", "days_out": 0.0},
       {"date": "2026-12-24 14:30 UTC", "date_short": "Thu Dec 24", "label": "EIA Weekly Natural Gas Storage", "category": "EIA", "days_out": 0.8},
       {"date": "2026-12-25 19:30 UTC", "date_short": "Fri Dec 25", "label": "CFTC Commitments of Traders", "category": "CFTC", "days_out": 2.0},
       {"date": "2026-12-29 20:30 UTC", "date_short": "Tue Dec 29", "label": "API Weekly Oil Stocks", "category": "API", "days_out": 6.0},
       {"date": "2026-12-30 14:30 UTC", "date_short": "Wed Dec 30", "label": "EIA Weekly Petroleum Status Report", "category": "EIA", "days_out": 6.8},
       {"date": "2026-12-30 19:30 UTC", "date_short": "Wed Dec 30", "label": "CFTC Commitments of Traders (Monday positions)", "category": "CFTC", "days_out": 7.0},
       {"date": "2026-12-31 14:30 UTC", "date_short": "Thu Dec 31", "label": "EIA Weekly Natural Gas Storage", "category": "EIA", "days_out": 7.8},
       {"date": "2027-01-01 13:30 UTC", "date_short": "Fri Jan 01", "label": "US Non-Farm Payrolls", "category": "MACRO", "days_out": 8.8},
       {"date": "2027-01-01 19:30 UTC", "date_short": "Fri Jan 01", "label": "CFTC Commitments of Traders", "category": "CFTC", "days_out": 9.0},
       {"date": "2027-01-05 20:30 UTC", "date_short": "Tue Jan 05", "label": "API Weekly Oil Stocks", "category": "API", "days_out": 13.0},
       {"date": "2027-01-06 14:30 UTC", "date_short": "Wed Jan 06", "label": "EIA Weekly Petroleum Status Report", "category": "EIA", "days_out": 13.8}]
_xs = _Over({"upcoming_events": {"count": len(_xm), "days": 14, "events": _xm}})
_er = engine.events(_xs, 14)
checks.append(("the calendar reading's note says what the calendar is and names each US release listed on a holiday or the day before one, with its listed day",
               _er.note == (_rel.CALENDAR_NOTE + " Listed on or beside a US public holiday, so the publisher's own schedule has the day: "
                            "EIA Weekly Natural Gas Storage (2026-12-24, the day before Christmas Day); CFTC Commitments of Traders (2026-12-25, "
                            "Christmas Day itself); EIA Weekly Natural Gas Storage (2026-12-31, the day before New Year's Day); US Non-Farm "
                            "Payrolls (2027-01-01, New Year's Day itself); CFTC Commitments of Traders (2027-01-01, New Year's Day itself).")
               and _rel.CALENDAR_NOTE == ("From the server's calendar of usual weekdays and fixed UTC hours: it does not move a release for a "
                                          "public holiday, and the hour of a US release is wrong by one hour for part of each year."), _er.note))
_xl = [ln for ln in _er.context.split("; ")]
checks.append(("each of those releases says so in its own line of the list, and no other line does: the four days the publishers moved are among them",
               len(_xl) == 11 and [i for i, ln in enumerate(_xl) if "caution" in ln] == [1, 2, 6, 7, 8]
               and _xl[1].endswith("days_out 0.8, caution listed for the day before Christmas Day (2026-12-25), a US public holiday: the day may move")
               and _xl[2].endswith("label CFTC Commitments of Traders, category CFTC, days_out 2.0, caution listed for Christmas Day, a US public holiday: expect another day")
               and _xl[7].endswith("label US Non-Farm Payrolls, category MACRO, days_out 8.8, caution listed for New Year's Day, a US public holiday: expect another day")
               and _xl[8].endswith("category CFTC, days_out 9.0, caution listed for New Year's Day, a US public holiday: expect another day") and _xl[10].endswith("days_out 13.8.")
               and _xl[0] == "Events: date 2026-12-23 19:30 UTC, label CFTC Commitments of Traders (positions of 2026-12-21), category CFTC, days_out 0.0", _er.context))
checks.append(("the reading is otherwise what it was: its key, its count, its request, one question to the server, and the same reading when it is made again",
               _er.key == "events:14" and _er.values == {"count": 11.0} and _er.request == {"tool": "events", "action": "upcoming_events", "body": {"days": 14}}
               and _xs.asked == [("upcoming_events", {"days": 14})] and engine.events(_Over({"upcoming_events": {"count": len(_xm), "events": _xm}}), 14) == _er
               and all("caution" not in e for e in _xm), str(_er.values) + str(_er.request)))
_plain = engine.events(_Over({"upcoming_events": {"events": [e for e in _cal if e["date"] >= "2026-12"]}}), 30)
checks.append(("a calendar with no holiday near says what it is and names no release; an empty calendar the same, with a count of 0",
               _plain.note == _rel.CALENDAR_NOTE and "caution" not in _plain.context and _plain.values == {"count": 2.0}
               and engine.events(_Over({"upcoming_events": {"count": 0, "events": []}}), 7).note == _rel.CALENDAR_NOTE
               and engine.events(_Over({"upcoming_events": {}}), 7).values == {"count": 0.0}, _plain.note + " | " + _plain.context))
_mlk = [{"date": "2027-01-18 12:00 UTC", "label": "OPEC Monthly Oil Market Report", "category": "OPEC"},
        {"date": "2027-01-18 16:00 UTC", "label": "EIA Short-Term Energy Outlook (STEO)", "category": "EIA"},
        {"date": "2027-01-19 09:00 UTC", "label": "IEA Oil Market Report", "category": "IEA"},
        {"date": "2027-01-20 14:30 UTC", "label": "EIA Weekly Petroleum Status Report", "category": "EIA"},
        {"date": "2027-01-22 19:30 UTC", "label": "CFTC Commitments of Traders", "category": " cftc "},
        {"date": "2027-01-27 14:30 UTC", "label": "EIA Weekly Petroleum Status Report", "category": "EIA"},
        {"date": "soon", "label": "EIA something", "category": "EIA"}, {"label": "no date", "category": "EIA"}, "a line that is not an event"]
_mr = engine.events(_Over({"upcoming_events": {"events": _mlk}}), 40)
checks.append(("a release later in a holiday's week is named (the oil report listed for Wed 20 Jan 2027 is out on the 21st); OPEC's and the IEA's reports are "
               "left alone on a US holiday; an event with no date, or one that is not an event, is passed on as it came",
               _mr.note == (_rel.CALENDAR_NOTE + " Listed on or beside a US public holiday, so the publisher's own schedule has the day: "
                            "EIA Short-Term Energy Outlook (STEO) (2027-01-18, Martin Luther King Jr. Day itself); EIA Weekly Petroleum Status Report "
                            "(2027-01-20, the week of Martin Luther King Jr. Day); CFTC Commitments of Traders (2027-01-22, the week of Martin Luther King Jr. Day).")
               and _mr.context.count("caution") == 3 and "category OPEC; " in _mr.context and "category IEA; " in _mr.context
               and "caution listed in the week of Martin Luther King Jr. Day (2027-01-18), a US public holiday: the day may move" in _mr.context
               and "date soon, label EIA something, category EIA; label no date, category EIA; a line that is not an event." in _mr.context, _mr.note + " | " + _mr.context))
_many = [{"date": f"{d} 14:30 UTC", "label": f"EIA report {i}", "category": "EIA"} for i, d in enumerate(
    ["2026-11-25", "2026-11-26", "2026-11-27", "2026-12-24", "2026-12-25", "2026-12-31", "2027-01-01", "2027-01-18", "2027-01-19", "2027-01-20", "2027-01-26"])]
_mn = _rel.calendar_note(_many)
checks.append(("more releases beside a holiday than a note names: eight are named and the rest are counted; every one is beside a holiday by the same rule as the release line's",
               _mn.count("EIA report") == 8 and _mn.endswith("EIA report 7 (2027-01-18, Martin Luther King Jr. Day itself); and 2 more.")
               and "EIA report 10" not in _mn
               and all(bool(_rel.holiday_caution(e)[0]) == bool(_rel.holiday_caution(e)[1]) == (_rel.holiday_in_the_way(_D(*map(int, e["date"][:10].split("-")))) is not None)
                       for e in _many + _xm), _mn))
_said = DeskAnswer(facts=[], readings=[_er], cites=[_er.key],
                   summary="The CFTC report is listed for 2026-12-25, which is Christmas Day, so expect another day; payrolls are listed for 2027-01-01, New Year's Day.")
checks.append(("an answer may repeat the note's days: they are the reading's own, and a day the reading does not hold is still refused",
               metrics.untraceable_numbers(_said) == []
               and bool(metrics.untraceable_numbers(DeskAnswer(facts=[], readings=[_er], cites=[_er.key], summary="Payrolls come out on 2027-01-08."))),
               str(metrics.untraceable_numbers(_said))))
try:
    engine.events(source, 14)
    _held = "the recording answered"
except ServerError:
    _held = ""
checks.append(("on the recording, which holds no calendar, the calendar reading is refused as it was", _held == "", _held))
# Held against the publishers' own dates (an independent tester's file, read from the EIA's, the CFTC's and the BLS's
# schedule pages on 23 Dec 2026). The calendar's usual weekdays (the oil report on Wednesday, gas storage on Thursday,
# the CFTC on Wednesday and Friday, payrolls on the first Friday of a month) give these 17 days from 24 Dec 2026 to
# the end of 2027 that the publisher does not have. The note names 16. The seventeenth is not moved for a holiday.
_moved = [("2026-12-24", "EIA Weekly Natural Gas Storage", "EIA"), ("2026-12-25", "CFTC Commitments of Traders", "CFTC"),
          ("2027-01-01", "CFTC Commitments of Traders", "CFTC"), ("2027-01-01", "US Non-Farm Payrolls", "MACRO"),
          ("2027-01-20", "EIA Weekly Petroleum Status Report", "EIA"), ("2027-02-17", "EIA Weekly Petroleum Status Report", "EIA"),
          ("2027-06-02", "EIA Weekly Petroleum Status Report", "EIA"), ("2027-06-18", "CFTC Commitments of Traders", "CFTC"),
          ("2027-07-07", "EIA Weekly Petroleum Status Report", "EIA"), ("2027-09-08", "EIA Weekly Petroleum Status Report", "EIA"),
          ("2027-10-13", "EIA Weekly Petroleum Status Report", "EIA"), ("2027-11-11", "EIA Weekly Natural Gas Storage", "EIA"),
          ("2027-11-12", "CFTC Commitments of Traders", "CFTC"), ("2027-11-25", "EIA Weekly Natural Gas Storage", "EIA"),
          ("2027-11-26", "CFTC Commitments of Traders", "CFTC"), ("2027-12-24", "CFTC Commitments of Traders", "CFTC")]
_unnamed = [m for m in _moved if not _rel.holiday_caution({"date": m[0] + " 12:00 UTC", "label": m[1], "category": m[2]})[0]]
checks.append(("every day to the end of 2027 that the calendar's usual weekday gets wrong for a holiday is named: 16 days of the oil report, gas storage, the CFTC and payrolls",
               len(_moved) == 16 and _unnamed == [], str(_unnamed)))
checks.append(("a known LIMIT: a release its publisher moves for no holiday is not named (payrolls listed for the first Friday, 1 Oct 2027; the BLS has the 8th)",
               _rel.holiday_caution({"date": "2027-10-01 13:30 UTC", "label": "US Non-Farm Payrolls", "category": "MACRO"}) == ("", ""), ""))
checks.append(("a known LIMIT: some releases that keep their day are named too (gas storage of Thu 31 Dec 2026, the day before New Year's Day, is out that day)",
               _rel.holiday_caution({"date": "2026-12-31 14:30 UTC", "label": "EIA Weekly Natural Gas Storage", "category": "EIA"})[1] == "the day before New Year's Day", ""))

# ── the server's calendar of the publishers' own dates (24 Dec 2026) ─────────────────────────────────────────────
# Each event says where its day comes from (`basis`). The calendar as it was has no such word and is read as
# before: every control above this line is that calendar.
_pc = {"source": "the publishers' own schedules", "read": "2026-12-23", "covered_from": "2026-12-23", "covered_to": "2027-12-31",
       "caveat": "A publisher can change a day after it was read; the CFTC and the BLS call their schedules tentative."}
_pe = [{"date": "2026-12-29 21:30 UTC", "date_short": "Tue Dec 29", "label": "API Weekly Oil Stocks", "category": "API", "days_out": 5.5,
        "basis": "usual day", "note": "the API publishes no schedule"},
       {"date": "2026-12-30 15:30 UTC", "date_short": "Wed Dec 30", "label": "EIA Weekly Petroleum Status Report", "category": "EIA", "days_out": 6.2, "basis": "publisher"},
       {"date": "2026-12-30 20:30 UTC", "date_short": "Wed Dec 30", "label": "CFTC Commitments of Traders (Monday positions)", "category": "CFTC", "days_out": 6.5,
        "basis": "publisher"},
       {"date": "2026-12-31 15:30 UTC", "date_short": "Thu Dec 31", "label": "EIA Weekly Natural Gas Storage", "category": "EIA", "days_out": 7.2, "basis": "publisher"},
       {"date": "2027-01-04 20:30 UTC", "date_short": "Mon Jan 04", "label": "CFTC Commitments of Traders", "category": "CFTC", "days_out": 11.5,
        "basis": "publisher", "note": "the Friday report, delayed to Monday by a federal holiday"},
       {"date": "2027-01-18 10:00 UTC", "date_short": "Mon Jan 18", "label": "OPEC Monthly Oil Market Report", "category": "OPEC", "days_out": 25.0,
        "basis": "publisher", "note": "OPEC names the day and no hour: 10:00 UTC stands for it"}]
_pd = {"count": len(_pe), "days": 30, "calendar": _pc, "events": _pe}
_gas = _pe[3]
checks.append(("a day the publisher gave gets no holiday warning; the same day without the server's word, or called the usual day, keeps it",
               all(_rel.holiday_caution(e) == ("", "") for e in _pe)
               and _rel.holiday_caution({k: v for k, v in _gas.items() if k != "basis"})[1] == "the day before New Year's Day"
               and _rel.holiday_caution({**_gas, "basis": "usual day"})[1] == "the day before New Year's Day"
               and _rel.holiday_caution({**_gas, "basis": " Publisher "}) == ("", "")
               and _rel.from_publisher(_gas) and not _rel.from_publisher({"basis": "usual day"}) and not _rel.from_publisher({})
               and not _rel.from_publisher("publisher") and not _rel.from_publisher({"basis": None}), str([_rel.holiday_caution(e) for e in _pe])))
_ps = _Over({"upcoming_events": _pd})
_pr = engine.events(_ps, 30)
_pl = _pr.context.split("; ")
_head = "Days and hours are the publishers' own schedules as the server's calendar holds them (read on 2026-12-23). "
checks.append(("the calendar reading of the publishers' dates: no line has a caution, only a day that is not from a schedule says so, a moved release says why",
               "caution" not in _pr.context and _pr.values == {"count": 6.0} and "basis publisher" not in _pr.context and _pr.context.count("basis usual day") == 1
               and _pl[0] == "Events: date 2026-12-29 21:30 UTC, label API Weekly Oil Stocks, category API, days_out 5.5, basis usual day, note the API publishes no schedule"
               and _pl[1].endswith("label EIA Weekly Petroleum Status Report, category EIA, days_out 6.2")
               and _pl[3].endswith("label EIA Weekly Natural Gas Storage, category EIA, days_out 7.2")
               and _pl[4].endswith("category CFTC, days_out 11.5, note the Friday report, delayed to Monday by a federal holiday")
               and all("basis" in e for e in _pe), _pr.context))
checks.append(("its note says whose days they are, passes on the server's caveat, names the release that is not from a schedule, and no longer says the calendar does not move",
               _pr.note == (_head + "A publisher can change a day after it was read; the CFTC and the BLS call their schedules tentative. "
                            "Not from a schedule, each on its usual day: API Weekly Oil Stocks (2026-12-29).")
               and "does not move" not in _pr.note and "wrong by one hour" not in _pr.note and "usual weekdays" not in _pr.note, _pr.note))
_mlk = [{"date": "2027-01-20 21:30 UTC", "label": "API Weekly Oil Stocks", "category": "API", "days_out": 1.0, "basis": "usual day",
         "note": "the API publishes no schedule, and is taken to move a day with the EIA's report in a holiday week"},
        {"date": "2027-01-21 17:00 UTC", "label": "EIA Weekly Petroleum Status Report", "category": "EIA", "days_out": 1.8, "basis": "publisher",
         "note": "moved from Wednesday for Martin Luther King Jr. Day"},
        {"date": "2027-01-26 21:30 UTC", "label": "API Weekly Oil Stocks", "category": "API", "days_out": 7.0, "basis": "usual day", "note": "the API publishes no schedule"}]
_mr = engine.events(_Over({"upcoming_events": {"events": _mlk, "note": "Outside those days a weekly report stands on its usual day"}}), 14)
_ml = _mr.context.split("; ")
checks.append(("a usual-day release beside a holiday keeps its caution and is named in the note; the publisher's moved day has none; the server's word on days past its tables is passed on",
               len(_ml) == 3 and _ml[0].endswith("in a holiday week, caution listed in the week of Martin Luther King Jr. Day (2027-01-18), a US public holiday: the day may move")
               and _ml[1].endswith("days_out 1.8, note moved from Wednesday for Martin Luther King Jr. Day") and "caution" not in _ml[1] + _ml[2]
               and _mr.note == ("Days and hours are the publishers' own schedules as the server's calendar holds them. "
                                "Not from a schedule, each on its usual day: API Weekly Oil Stocks (2027-01-20, 2027-01-26). "
                                "Of those, on or beside a US public holiday, so the day may move: API Weekly Oil Stocks (2027-01-20, the week of Martin Luther King Jr. Day). "
                                "Outside those days a weekly report stands on its usual day."), _mr.note + " | " + _mr.context))
checks.append(("an empty calendar from the new server says whose days it holds; from the old one, what it was; and many usual days are cut at eight labels",
               _rel.calendar_note([], {"calendar": _pc}) == _head + "A publisher can change a day after it was read; the CFTC and the BLS call their schedules tentative."
               and _rel.calendar_note([], {}) == _rel.CALENDAR_NOTE and _rel.calendar_note([], None) == _rel.CALENDAR_NOTE and _rel.calendar_note([]) == _rel.CALENDAR_NOTE
               and _rel.calendar_note([{"date": f"2028-02-{i + 1:02d} 10:00 UTC", "label": f"Report {i}", "category": "OPEC", "basis": "usual day"} for i in range(10)], {})
               .endswith("Report 7 (2028-02-08); and 2 more.")
               and _rel.calendar_note([{"date": f"2027-03-{2 + 7 * i:02d} 21:30 UTC", "label": "API Weekly Oil Stocks", "category": "API", "basis": "usual day"}
                                       for i in range(4)], {}).endswith("usual day: API Weekly Oil Stocks (2027-03-02, 2027-03-09, 2027-03-16, 2027-03-23).")
               and _rel.calendar_note([{"date": f"2027-03-{2 + 7 * i:02d} 21:30 UTC", "label": "API Weekly Oil Stocks", "category": "API", "basis": "usual day"}
                                       for i in range(5)], {}).endswith("usual day: API Weekly Oil Stocks (2027-03-02, 2027-03-09, 2027-03-16, 2027-03-23 and 1 more)."),
               _rel.calendar_note([], {"calendar": _pc})))
_pline = _rel.line(_ps, ["PET.WCESTUS1.W", "CFTC.WTI.MM_Net", "NG.NW2_EPG0_SWO_R48_BCF.W", "OPEC.X.A"])
checks.append(("the release line with the publishers' dates: each day given plainly, no holiday warning, no hour's note, and the closing words say whose days they are",
               _pline == ("Next scheduled release: CFTC Commitments of Traders (Monday positions), on 2026-12-30; "
                          "EIA Weekly Petroleum Status Report, on 2026-12-30; EIA Weekly Natural Gas Storage, on 2026-12-31; "
                          "OPEC Monthly Oil Market Report, on 2027-01-18. Dates from the publishers' own schedules.")
               and "holiday" not in _pline and "listed for" not in _pline and "UTC" not in _pline and _ps.asked[-1] == ("upcoming_events", {"days": 45}), _pline))
_moved = _rel.line(_Over({"upcoming_events": {**_pd, "events": _pe[4:] + [_mlk[1]]}}), ["CFTC.WTI.MM_Net", "PET.WCESTUS1.W"])
checks.append(("a release the publisher moved says why in the line: the delayed Monday report and the oil report's Thursday",
               _moved == ("Next scheduled release: CFTC Commitments of Traders, on 2027-01-04 (the Friday report, delayed to Monday by a federal holiday); "
                          "EIA Weekly Petroleum Status Report, on 2027-01-21 (moved from Wednesday for Martin Luther King Jr. Day). "
                          + _rel.NOTE_PUBLISHERS), _moved))
_past = [{"date": "2027-12-29 20:30 UTC", "label": "CFTC Commitments of Traders (Monday positions)", "category": "CFTC", "basis": "publisher"},
         {"date": "2028-01-05 15:30 UTC", "label": "EIA Weekly Petroleum Status Report", "category": "EIA", "basis": "usual day",
          "note": "the publisher's schedule is not in the calendar for this day"}]
_mixed = _rel.line(_Over({"upcoming_events": {"events": _past}}), ["CFTC.WTI.MM_Net", "PET.WCESTUS1.W"])
_usual = _rel.line(_Over({"upcoming_events": {"events": [{**_past[1], "date": "2028-01-19 15:30 UTC"}]}}), ["PET.WCESTUS1.W"])
checks.append(("past the server's tables a day says it is the usual day and keeps its holiday warning; the closing words say which days are whose",
               _mixed == ("Next scheduled release: CFTC Commitments of Traders (Monday positions), on 2027-12-29; "
                          "EIA Weekly Petroleum Status Report, on 2028-01-05, its usual day. " + _rel.NOTE_MIXED)
               and _usual == ("Next scheduled release: EIA Weekly Petroleum Status Report, listed for 2028-01-19, its usual day, in the week of "
                              "Martin Luther King Jr. Day (2028-01-17), a US public holiday: the day may move. " + _rel.NOTE)
               and _rel.NOTE_MIXED.endswith("a day said to be the usual day is not from a schedule, and the calendar does not move it for a public holiday."),
               _mixed + " | " + _usual))
checks.append(("the calendar as it was is read as before: the same line, the same note, and next_for still gives three parts",
               _rel.line(_cs, ["PET.WCESTUS1.W", "CFTC.WTI.MM_Net"]) == _ln and _ln.endswith(_rel.NOTE)
               and _rel.calendar_note(_cal) == _rel.calendar_note(_cal, {"count": len(_cal), "days": 45, "events": _cal})
               and _rel.calendar_note(_cal).startswith(_rel.CALENDAR_NOTE)
               and all(len(x) == 3 for x in _rel.next_for(["PET.WCESTUS1.W", "CFTC.WTI.MM_Net"], _pe, _D(2026, 12, 24)))
               and _rel.next_for(["CFTC.WTI.MM_Net"], _pe, _D(2026, 12, 31)) == [("CFTC Commitments of Traders", _D(2027, 1, 4), ["CFTC.WTI.MM_Net"])], ""))
# The tester's review of 2330fc2 (24 Dec 2026): a month of the calendar is longer than one reading's room.
_wk = [("API Weekly Oil Stocks", "API", 1, "21:30", "usual day", "the API publishes no schedule"), ("EIA Weekly Petroleum Status Report", "EIA", 2, "15:30", "publisher", ""),
       ("CFTC Commitments of Traders (Monday positions)", "CFTC", 2, "20:30", "publisher", ""), ("EIA Weekly Natural Gas Storage", "EIA", 3, "15:30", "publisher", ""),
       ("CFTC Commitments of Traders", "CFTC", 4, "20:30", "publisher", "")]
_mo = [("2027-03-05 13:30", "US Non-Farm Payrolls", "MACRO", ""), ("2027-03-09 16:00", "EIA Short-Term Energy Outlook (STEO)", "EIA", ""),
       ("2027-03-10 12:30", "US CPI Release", "MACRO", ""), ("2027-03-15 10:00", "OPEC Monthly Oil Market Report", "OPEC", "OPEC names the day and no hour: 10:00 UTC stands for it"),
       ("2027-03-16 09:00", "IEA Oil Market Report", "IEA", ""), ("2027-03-17 18:00", "FOMC Decision", "FED", "the Fed's schedule prints no hour: 14:00 New York is its usual one")]
_long = [{"date": f"{_D(2027, 3, 1) + _dt.timedelta(days=7 * w + d)} {hm} UTC", "label": lb, "category": cat, "days_out": round(7 * w + d + 0.4, 1), "basis": bs, **({"note": nt} if nt else {})}
         for w in range(5) for lb, cat, d, hm, bs, nt in _wk]
_long = sorted(_long + [{"date": f"{d} UTC", "label": lb, "category": cat, "days_out": 9.9, "basis": "publisher", **({"note": nt} if nt else {})} for d, lb, cat, nt in _mo],
               key=lambda e: e["date"])
_lr = engine.events(_Over({"upcoming_events": {"count": len(_long), "days": 40, "calendar": _pc, "events": _long}}), 40)
def _dated(e):
    """Worked apart from the code: the label "(Monday positions)" with the day it names, found by stepping back from
    the day of the release one day at a time (since 26 Dec 2026 the reading writes that day, not the weekday)."""
    for i, name in enumerate(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")):
        if f"({name} positions)" in e.get("label", ""):
            day = _dt.date.fromisoformat(e["date"][:10]) - _dt.timedelta(days=1)
            while day.weekday() != i:
                day -= _dt.timedelta(days=1)
            return {**e, "label": e["label"].replace(f"({name} positions)", f"(positions of {day})")}
    return e


_li = [engine._item(_dated({k: v for k, v in e.items() if not (k == "basis" and v == "publisher")})) for e in _long]
def _fit(items, last):
    """Worked apart from the code: the most whole events, 20 at most, whose list with its closing words fits 2,400."""
    return next(n for n in range(min(20, len(items)), 0, -1)
                if len("Events: " + "; ".join(items[:n]) + (f" (and {len(items) - n} more, to {last})" if n < len(items) else "") + ".") <= 2400)


_ln_ = _fit(_li, "2027-04-02")
checks.append(("a month of the new calendar (31 events) is cut at whole events: 20 of them, the count of the rest and the day they run to; a publisher's day does not repeat its basis",
               len(_long) == 31 and _lr.values == {"count": 31.0} and len(_lr.context) <= 2400 and _ln_ == 20
               and _lr.context == "Events: " + "; ".join(_li[:20]) + " (and 11 more, to 2027-04-02)."
               and "basis publisher" not in _lr.context and _lr.context.count("basis usual day") == sum(1 for e in _long[:20] if e["basis"] == "usual day") == 3
               and "label FOMC Decision, category FED" in _lr.context, f"{_ln_} | {len(_lr.context)} | {_lr.context[-200:]}"))
_late31 = [{**e, "basis": "usual day", "note": "the publisher's schedule is not in the calendar for this day"} for e in _long]
_tr = engine.events(_Over({"upcoming_events": {"count": 31, "calendar": _pc, "events": _late31}}), 40)
_ti = [engine._item(_dated(e)) for e in _late31]
_tn = _fit(_ti, "2027-04-02")
checks.append(("when the lines are longer the room cuts before the twentieth event, still at a whole event and with the count: one event more would not fit",
               10 <= _tn < 20 and len(_tr.context) <= 2400 and _tr.context == "Events: " + "; ".join(_ti[:_tn]) + f" (and {31 - _tn} more, to 2027-04-02)."
               and len("Events: " + "; ".join(_ti[:_tn + 1]) + f" (and {30 - _tn} more, to 2027-04-02).") > 2400
               and _tr.context.endswith(f"note the publisher's schedule is not in the calendar for this day (and {31 - _tn} more, to 2027-04-02).")
               and _tr.note.endswith(f" The list shows the first {_tn} of 31 releases, to {_late31[_tn - 1]['date'][:10]}; the other {31 - _tn} run to 2027-04-02."),
               f"{_tn} | {len(_tr.context)} | {_tr.context[-160:]} | {_tr.note[-140:]}"))
checks.append(("and the note says the same: how many of the releases the list shows, to what day, and to what day the others run",
               _lr.note.endswith(f" The list shows the first {_ln_} of 31 releases, to {_long[_ln_ - 1]['date'][:10]}; the other {31 - _ln_} run to 2027-04-02.")
               and _lr.note.startswith(_head) and "The list shows" not in _pr.note and "more, to" not in _pr.context, _lr.note[-200:]))
_old31 = [{k: v for k, v in e.items() if k not in ("basis", "note")} for e in _long]
_or = engine.events(_Over({"upcoming_events": {"count": 31, "events": _old31}}), 40)
checks.append(("the calendar as it was gets the same care: 20 whole events at most, the count of the rest and the day they run to, in the text and in the note",
               _or.context.endswith(" (and 11 more, to 2027-04-02).") and _or.context.count("; date ") == 19 and len(_or.context) <= 2400
               and _or.note.startswith(_rel.CALENDAR_NOTE) and _or.note.endswith(f" The list shows the first 20 of 31 releases, to {_old31[19]['date'][:10]}; the other 11 run to 2027-04-02."),
               _or.context[-120:] + " | " + _or.note[-160:]))
_none = [{"date": "2028-01-04 21:30 UTC", "label": "API Weekly Oil Stocks", "category": "API", "basis": "usual day", "note": "the API publishes no schedule"},
         {"date": "2028-01-05 15:30 UTC", "label": "EIA Weekly Petroleum Status Report", "category": "EIA", "basis": "usual day"}]
checks.append(("when no day shown is a publisher's the note does not open as if they were: it says none is, to what day the server holds the schedules, and names them",
               _rel.calendar_note(_none, {"calendar": _pc}) == ("None of these days is from a publisher's schedule: the server's calendar holds the schedules to 2027-12-31. "
                                                               "Each stands on its usual day: API Weekly Oil Stocks (2028-01-04); EIA Weekly Petroleum Status Report (2028-01-05).")
               and _rel.calendar_note(_none, {}).startswith("None of these days is from a publisher's schedule. Each stands on its usual day: ")
               and "publishers' own schedules" not in _rel.calendar_note(_none, {"calendar": _pc}), _rel.calendar_note(_none, {"calendar": _pc})))
# 26. the list of datasets on 24 Dec 2026 (David: "1-5 go"; items 2 and 3). Flight serves three datasets the
# Librarian could not see: JODI's oil products and the German day-ahead power price (both first loaded that day) and
# the OECD's leading indicators (since 21 Dec). Two of them come onto the list. JODI's oil products do NOT yet: the
# tester showed that their 8,746 short names win the search's order over the EIA's long ones ("gasoline stocks"
# returned eight countries and no US weekly series); that set waits for a mended search. And two lines told the model an untrue thing (the tester, ideas 223
# and 224): GAS was "TTF and other gas futures front months, LNG shipping equities" where the set holds ONE future
# and eight shares, three of them gas producers; MACRO was "S&P 500, VIX, dollar index, US 10-year yield" where the
# set also holds the front-month futures of Henry Hub gas, WTI, gasoline, heating oil, gold, silver and copper, and
# four yields. What each line says was read from the lake that day (builder\datasets-2026-12-24\what_they_hold.py).
_new24 = ("SMARD", "OECD_CLI")
checks.append(("the two datasets of 24 Dec are on the list, each with a line for the model",
               all(len(_src.DATASETS.get(k, "")) > 60 for k in _new24) and all(f"- {k}: " in _agent.INSTRUCTIONS for k in _new24),
               str({k: _src.DATASETS.get(k) for k in _new24})))
checks.append(("JODI's oil products are on the list since the search was mended (idea 259, 30 Dec 2026): searched last, and the model is told "
               "to name the dataset for a country's products",
               "JODI_PRODUCTS" in _src.SEARCHED_LAST and "dataset='JODI_PRODUCTS'" in _src.DATASETS.get("JODI_PRODUCTS", "")
               and "- JODI_PRODUCTS: " in _agent.INSTRUCTIONS, str(_src.DATASETS.get("JODI_PRODUCTS"))))
checks.append(("the list lost nothing and gained only these and, on 27 Dec, UKMTO, WPSR and ALSI, and on 30 Dec JODI_PRODUCTS, at its end: 33 datasets, the 27 of before in their order",
               len(_src.DATASETS) == 33 and list(_src.DATASETS)[27:] == list(_new24) + ["UKMTO", "WPSR", "ALSI", "JODI_PRODUCTS"] and list(_src.DATASETS)[24:27] == ["NUC_STATUS", "TOTAL", "DALLASFED"]
               and list(_src.DATASETS)[:3] == ["PET", "NG", "ICE"],
               str(list(_src.DATASETS))))
_gas, _mac = _src.DATASETS["GAS"], _src.DATASETS["MACRO"]
checks.append(("the model is no longer told of gas futures that are not there: one future, named as the only one, and the producers",
               "other gas futures" not in _gas and "TTF front-month future" in _gas and "the only future" in _gas
               and all(w in _gas for w in ("gas producers", "EQT", "Antero", "LNG exporters", "Cheniere", "LNG shipping")), _gas))
checks.append(("the model is told where a Henry Hub future is, and of four yields, not one",
               all(w in _mac for w in ("Henry Hub", "WTI", "RBOB", "heating oil", "gold", "silver", "copper", "front-month futures", "13-week", "5-, 10- and 30-year",
                                       "S&P 500", "VIX", "dollar index")), _mac))
_sm, _oe = (_src.DATASETS[k] for k in _new24)
checks.append(("each new line says what the set holds, in its units, and from when",
               all(w in _sm for w in ("day-ahead", "EUR/MWh", "base price", "peak price", "hours below zero", "Germany-Luxembourg", "October 2018", "ended"))
               and all(w in _oe for w in ("leading indicator", "CLI", "business confidence", "consumer confidence", "long-term average 100", "monthly")),
               " | ".join((_sm, _oe))))
checks.append(("no line of the list is so long that the list crowds the model's instructions: 400 characters at most each",
               max(len(v) for v in _src.DATASETS.values()) <= 400, str({k: len(v) for k, v in _src.DATASETS.items() if len(v) > 300})))
from es_agent import excel as _excel26  # noqa: E402
class _Hours(_Over):
    """_Over, with one made-up series of hours whose window begins at zero, or at 2."""

    def __init__(self, first):
        super().__init__({})
        self.rows = [(_D(2026, 1, 5), first), (_D(2026, 6, 1), 5.0), (_D(2026, 11, 20), 3.0)]

    def meta(self, sid):
        return _src.SeriesHit(series_id=sid, name="Hours below zero", units="hours", frequency="D") if sid == "X.HOURS.D" else source.meta(sid)

    def history(self, sid, start=None):
        return [r for r in self.rows if start is None or r[0] >= start] if sid == "X.HOURS.D" else source.history(sid, start)


_h0, _h2 = engine.history(_Hours(0.0), "X.HOURS.D", 1), engine.history(_Hours(2.0), "X.HOURS.D", 1)
checks.append(("a history that begins at zero holds the change and NO percent (it held 0.0, which said \"no change\" of a rise to 3); one that begins at 2 holds 50 percent",
               "change_pct" not in _h0.values and _h0.values["change"] == 3.0 and _h0.values["first"] == 0.0
               and _h2.values["change_pct"] == 50.0 and _h2.values["change"] == 1.0, str(_h0.values) + " | " + str(_h2.values)))
_s0 = [s for s in _excel26.for_reading(_h0, _Hours(0.0)) if s.title.startswith("History")]
_s2 = [s for s in _excel26.for_reading(_h2, _Hours(2.0)) if s.title.startswith("History")]
checks.append(("its sheet has no percent row (the formula would divide by zero) and every other row; the other history's sheet keeps the row",
               len(_s0) == 1 and len(_s2) == 1 and [r.label for r in _s2[0].rows if r.label.startswith("Change")] == ["Change over the window", "Change, percent"]
               and [r.label for r in _s0[0].rows if r.label.startswith("Change")] == ["Change over the window"] and len(_s0[0].rows) == len(_s2[0].rows) - 1,
               str([[r.label for r in s.rows] for s in _s0 + _s2])))
_unk = _agent.search_series(_NS24(deps=_agent.Deps(source=source), tool_call_id="t", prompt=None), "power price", dataset="ENTSOE")
checks.append(("a dataset that is not on the list is still refused by name, and the refusal now offers the new ones",
               _unk.startswith("Unknown dataset 'ENTSOE'") and all(k in _unk for k in _new24), _unk[:300]))
from es_agent import prose as _prose28  # noqa: E402

# 27. a report that is out and not in the figures yet (idea 186; the tester, 23 Dec 2026). The EIA's weekly petroleum
# report came out on Wednesday 23 December at 15:30 UTC; the lake had the week some hours later. In between the
# calendar's next release was already the one of 30 December, an answer called the week to 11 December "the latest"
# and the report of that day was named nowhere. The line now says it, from two things it can know: the next release
# on the calendar carries the week to the Friday before it, so the report for the week before that one is out; and
# the series the answer used end before that week.
class _Ends(_Over):
    """_Over, with the weeks some series end with given by hand: {series id: [days], an error to raise}."""

    def __init__(self, events, ends):
        super().__init__({"upcoming_events": {"events": events}})
        self.ends, self.read = ends, []

    def history(self, sid, start=None):
        if sid not in self.ends:
            return source.history(sid, start)        # any other series: the frozen data, as _Over gives it
        self.read.append((sid, start))
        got = self.ends[sid]
        if isinstance(got, Exception):
            raise got
        return [(d, 1.0) for d in got if start is None or d >= start]


def _wp(day, **more):
    return {"date": f"{day} 15:30 UTC", "label": "EIA Weekly Petroleum Status Report", "category": "EIA", "basis": "publisher", **more}


def _gs(day, **more):
    return {"date": f"{day} 15:30 UTC", "label": "EIA Weekly Natural Gas Storage", "category": "EIA", "basis": "publisher", **more}


_P27, _G27, _C27, _D27 = "PET.WCESTUS1.W", "NG.NW2_EPG0_SWO_R48_BCF.W", "CFTC.WTI.MM_Net", "PET.WDISTUS1.W"
_to11 = [_D(2026, 11, 27), _D(2026, 12, 4), _D(2026, 12, 11)]
_to18 = _to11 + [_D(2026, 12, 18)]
_SAID = " By this calendar already released and not in these figures yet: "
_wed = _Ends([_wp("2026-12-30")], {_P27: _to11})
_lw = _rel.line(_wed, [_P27])
checks.append(("Wednesday after the release, the lake a week behind: the line names the report that is out, its week, and the week the figures end with",
               _lw == "Next scheduled release: EIA Weekly Petroleum Status Report, on 2026-12-30. " + _rel.NOTE_PUBLISHERS
               + _SAID + "EIA Weekly Petroleum Status Report for the week to 2026-12-18 (the figures here end with the week to 2026-12-11).", _lw))
checks.append(("it looks 28 days back from that week and no further, once for each series",
               _wed.read == [(_P27, _D(2026, 11, 20))] and _rel.BEHIND_AT_MOST == 28, str(_wed.read)))
checks.append(("that Wednesday before the release (the calendar still lists it), and on Thursday when the lake has the week: no such sentence",
               _SAID not in _rel.line(_Ends([_wp("2026-12-23"), _wp("2026-12-30")], {_P27: _to11}), [_P27])
               and _SAID not in _rel.line(_Ends([_wp("2026-12-30")], {_P27: _to18}), [_P27])
               and _rel.line(_Ends([_wp("2026-12-30")], {_P27: _to18}), [_P27]).endswith(_rel.NOTE_PUBLISHERS), ""))
_lg = _rel.line(_Ends([_gs("2026-12-31")], {_G27: _to11}), [_G27])
checks.append(("the gas storage report the same, whatever weekday it comes out on (it came a day early on 23 Dec 2026)",
               _lg.endswith(_SAID + "EIA Weekly Natural Gas Storage for the week to 2026-12-18 (the figures here end with the week to 2026-12-11).")
               and _SAID not in _rel.line(_Ends([_gs("2026-12-23"), _gs("2026-12-31")], {_G27: _to11}), [_G27])
               and _SAID not in _rel.line(_Ends([_gs("2026-12-31")], {_G27: _to18}), [_G27]), _lg))
_fr = {(str(d), str(_rel._friday_before(d))) for d in (_D(2026, 12, 28), _D(2026, 12, 29), _D(2026, 12, 30), _D(2026, 12, 31), _D(2027, 1, 1), _D(2027, 1, 2), _D(2027, 1, 3))}
checks.append(("the week a release carries is the one to the last Friday before it, and for a release ON a Friday the Friday a week earlier",
               _fr == {("2026-12-28", "2026-12-25"), ("2026-12-29", "2026-12-25"), ("2026-12-30", "2026-12-25"), ("2026-12-31", "2026-12-25"),
                       ("2027-01-01", "2026-12-25"), ("2027-01-02", "2027-01-01"), ("2027-01-03", "2027-01-01")}, str(sorted(_fr))))
_fri = _rel.line(_Ends([_gs("2026-11-27")], {_G27: [_D(2026, 11, 6)]}), [_G27])
checks.append(("a report moved to a Friday by a holiday (27 Nov 2026) carries the week to the 20th: figures to the 13th are current, figures to the 6th are behind",
               _SAID not in _rel.line(_Ends([_gs("2026-11-27")], {_G27: [_D(2026, 11, 6), _D(2026, 11, 13)]}), [_G27])
               and _fri.endswith(_SAID + "EIA Weekly Natural Gas Storage for the week to 2026-11-13 (the figures here end with the week to 2026-11-06)."), _fri))
checks.append(("the newest of the answer's series decides: one that has the week shows the lake has the report",
               _SAID not in _rel.line(_Ends([_wp("2026-12-30")], {_P27: _to11, _D27: _to18}), [_P27, _D27])
               and _SAID in _rel.line(_Ends([_wp("2026-12-30")], {_P27: _to11, _D27: _to11}), [_P27, _D27]), ""))
_two = _rel.line(_Ends([_wp("2026-12-30")], {_P27: _to11[:2]}), [_P27])
checks.append(("two reports behind (a run that failed): it names the newest report that is out and the week the figures end with",
               _two.endswith(_SAID + "EIA Weekly Petroleum Status Report for the week to 2026-12-18 (the figures here end with the week to 2026-12-04)."), _two))
_gone = _Ends([_wp("2026-12-30")], {_P27: [_D(2026, 6, 5), _D(2026, 11, 13)]})
checks.append(("a series that ended more than 28 days before that week says nothing here (another caveat is for that), and one that cannot be read does not stop the line",
               _SAID not in _rel.line(_gone, [_P27]) and _rel.line(_gone, [_P27]).startswith("Next scheduled release: ")
               and _SAID not in _rel.line(_Ends([_wp("2026-12-30")], {_P27: ServerError("busy")}), [_P27])
               and _rel.line(_Ends([_wp("2026-12-30")], {_P27: ServerError("busy")}), [_P27]).endswith(_rel.NOTE_PUBLISHERS)
               and _SAID in _rel.line(_Ends([_wp("2026-12-30")], {_P27: ServerError("busy"), _D27: _to11}), [_P27, _D27]), _rel.line(_gone, [_P27])))
_mix = _Ends([_wp("2026-12-30")], {_P27: _to11, "PET.RWTC.D": [_D(2026, 12, 22), _D(2026, 12, 23)]})
_lm = _rel.line(_mix, [_P27, "PET.RWTC.D"])
checks.append(("a daily price in the same answer, current to the day, does not hide that the weekly report is missing: only the report's own series are read for it",
               _lm.endswith(_SAID + "EIA Weekly Petroleum Status Report for the week to 2026-12-18 (the figures here end with the week to 2026-12-11).")
               and [s for s, _ in _mix.read] == [_P27], _lm[-200:] + " | " + str(_mix.read)))
_cf = _Ends([{"date": "2026-12-30 20:30 UTC", "label": "CFTC Commitments of Traders (Monday positions)", "category": "CFTC", "basis": "publisher"},
             {"date": "2027-01-18 12:00 UTC", "label": "OPEC Monthly Oil Market Report", "category": "OPEC", "basis": "publisher"}],
            {_C27: [_D(2026, 10, 6)], "OPEC.X.A": [_D(2025, 1, 1)]})
checks.append(("the positioning report (two a week) and a monthly report never get the sentence, and their series are not even read for it",
               _SAID not in _rel.line(_cf, [_C27, "OPEC.X.A"]) and _rel.line(_cf, [_C27, "OPEC.X.A"]).count("on 20") == 2 and _cf.read == [], str(_cf.read)))
_both = _rel.line(_Ends([_wp("2026-12-30"), _gs("2026-12-31")], {_P27: _to11, _G27: _to11}), [_P27, _G27])
checks.append(("both weekly reports behind: both are named, each once, after the closing words",
               _both.endswith(_rel.NOTE_PUBLISHERS + _SAID + "EIA Weekly Petroleum Status Report for the week to 2026-12-18 (the figures here end with the week to "
                              "2026-12-11); EIA Weekly Natural Gas Storage for the week to 2026-12-18 (the figures here end with the week to 2026-12-11).")
               and _both.count(_SAID) == 1 and _both.startswith("Next scheduled release: "), _both))
_plain = _rel.line(_Ends([{k: v for k, v in _wp("2026-12-30").items() if k != "basis"}], {_P27: _to11}), [_P27])
checks.append(("on the calendar as it was (no word on where a day comes from) the sentence follows the old closing words",
               _plain.endswith(_rel.NOTE + _SAID + "EIA Weekly Petroleum Status Report for the week to 2026-12-18 (the figures here end with the week to 2026-12-11)."), _plain))
_cc27 = _agent.code_caveats(_Ends([_wp("2026-12-30")], {"PET.WCESTUS1.W": _to11, "PET.WGTSTUS1.W": _to11, "PET.WDISTUS1.W": _to11}),
                            DeskAnswer(facts=[], readings=[live], cites=[live.key], summary="The tables show it."))
checks.append(("an answer's caveats carry it: in the one release line, which stays the last caveat",
               sum(c.startswith("Next scheduled release") for c in _cc27) == 1 and _cc27[-1].startswith("Next scheduled release: ")
               and _cc27[-1].endswith("for the week to 2026-12-18 (the figures here end with the week to 2026-12-11).") and _cc27[-1].count(_SAID) == 1,
               str(_cc27[-1:])))
# 28. the server's key m1_m12 holds M12 minus M1 (idea 207; the adviser's question 131, 23 Dec 2026): the signals
# reading's note, which the model reads before it writes, says which way the key runs. The sentences that are held
# to it are in prose_controls.py.
checks.append(("the signals reading tells the model that m1_m12 is M12 minus M1, after the day of its snapshot",
               live.values.get("metric.m1_m12") is not None and live.note.startswith("metric snapshot of ")
               and live.note.endswith("metric.m1_m12 is the twelfth month minus the first (M12 minus M1), whatever its name suggests: it is "
                                      "negative when the first month is the dearer (backwardation)")
               and _prose28.SERVER_GAPS == {"metric.m1_m12": ("M12", "M1")}, live.note))
# 29. the standing report's new brief (flight site-list-2026-12-25; the tester's finding of 25 Dec 2026). The server
# no longer counts in its headline what a table could not test: it says so in a sentence of its own
# (signals.contradictions_note) and names every rule not tested (signals.not_tested). Read from the headline alone,
# the reading stopped saying that anything went untested. And a position the catalogue ranks is written with its own
# percentile and the weeks that rank is over ("percentile 4.6 of the last 260 weeks"), both in the row. The two
# answers below are the server's new code over the lake of 25 Dec 2026 (fixtures/report_*_2026-12-25.json).
import json as _json29


class _NewReport:
    """A source that answers the report action with a recorded answer of the new server; its catalogue has the
    thresholds the answer's own trigger sentences state."""

    def __init__(self, preset):
        with open(f"fixtures/report_{preset}_2026-12-25.json", encoding="utf-8") as f:
            self.doc = _json29.load(f)

    def action(self, name, body):
        if name == "report":
            return self.doc
        return {"schema": {"wti_specs_short": {"threshold": 10}, "brent_specs_short": {"threshold": 10},
                           "production_at_seasonal_high": {"threshold": 99}, "refinery_strong": {"threshold": 92},
                           "distillate_undersupplied": {"threshold": 20}, "cushing_building_fast": {"threshold": 5}}}


def _not_passed(reading, sentences):
    out = []
    for x in sentences:
        a = DeskAnswer(facts=[], readings=[reading], cites=[reading.key], summary=metrics.tidy(x))
        found = metrics.untraceable_numbers(a) + metrics.direction_problems(a)
        if found:
            out.append(f"{x[:80]} -> {found[:2]}")
    return out


def _passed(reading, sentences):
    return [x for x in sentences if not metrics.untraceable_numbers(DeskAnswer(facts=[], readings=[reading], cites=[reading.key], summary=x))]


cot29, eia29 = engine.report(_NewReport("cot_weekly"), "cot_weekly"), engine.report(_NewReport("eia_weekly"), "eia_weekly")
_counts29 = lambda r: {k: r.values[k] for k in sorted(r.values) if k.endswith("_count")}
checks.append(("the positioning report counts what its table could test: 0 of 18 contradictions, 6 of 67 rules",
               _counts29(cot29) == {"contradictions_not_evaluated_count": 18.0, "contradictions_tested_count": 0.0,
                                    "contradictions_total_count": 18.0, "rules_in_catalogue_count": 67.0,
                                    "rules_not_tested_count": 61.0, "rules_tested_count": 6.0, "signals_firing_count": 2.0}
               and all(cot29.value_units.get(k) == "1" for k in _counts29(cot29)), str(_counts29(cot29))))
checks.append(("the petroleum report: 5 of 18 contradictions, 21 of 67 rules, 4 signals firing",
               _counts29(eia29) == {"contradictions_not_evaluated_count": 13.0, "contradictions_tested_count": 5.0,
                                    "contradictions_total_count": 18.0, "rules_in_catalogue_count": 67.0,
                                    "rules_not_tested_count": 46.0, "rules_tested_count": 21.0, "signals_firing_count": 4.0},
               str(_counts29(eia29))))
_note29 = "Contradictions: 0 of 18 contradictions tested: all 18 need figures this table does not hold."
_rules29 = "Rules: 6 of the catalogue's 67 were tested on this table, 61 were not. Not tested is not quiet."
checks.append(("the reading's text says both, before the lede, so that the cut cannot take them",
               _note29 in cot29.context and _rules29 in cot29.context
               and cot29.context.index(_note29) < cot29.context.index(_rules29) < cot29.context.index("Lede:")
               and "Contradictions: 5 of 18 contradictions tested, none firing; 13 need figures this table does not hold." in eia29.context
               and eia29.context.index("Rules: 21 of the catalogue's 67 were tested on this table, 46 were not.") < eia29.context.index("Lede:"),
               cot29.context[:520]))
_wti29, _brent29 = "WTI crude (managed money net)", "Brent crude (ICE) (managed money net)"
checks.append(("a ranked position has its own percentile and the weeks it is over; no other row has them",
               (cot29.values.get(f"{_wti29}.rank_percentile"), cot29.values.get(f"{_wti29}.window_weeks")) == (4.6, 260.0)
               and (cot29.values.get(f"{_brent29}.rank_percentile"), cot29.values.get(f"{_brent29}.window_weeks")) == (7.3, 260.0)
               and cot29.value_units.get(f"{_wti29}.window_weeks") == "weeks"
               and sorted(k for k in cot29.values if k.endswith((".rank_percentile", ".window_weeks"))) == sorted(
                   f"{row}.{k}" for row in (_wti29, _brent29) for k in ("rank_percentile", "window_weeks"))
               and not [k for k in eia29.values if k.endswith((".rank_percentile", ".window_weeks"))],
               str(sorted(k for k in cot29.values if "rank" in k or "window" in k))))
checks.append(("the text says what the two new row values are, where a row has them",
               cot29.context.rstrip().endswith("rank_percentile is a position's rank among its own last window_weeks weekly reports, "
                                               "the percentile its rule reads.")
               and "rank_percentile" not in eia29.context, cot29.context[-260:]))
# every sentence of the two readings that holds a number, quoted back, passes; and sentences of ours with the same figures
for _name, _r, _ours in (
        ("positioning", cot29, ["WTI managed money net sits at percentile 4.6 of the last 260 weeks, at 9,680 contracts.",
                                "Brent funds' net length is at percentile 7.3 of the last 260 weeks.",
                                "None of the 18 contradictions could be tested on this table.",
                                "6 of the catalogue's 67 rules were tested and 2 fire; the other 61 were not tested, which is not the same as quiet."]),
        ("petroleum", eia29, ["5 of 18 contradictions were tested and none fired; 13 could not be tested on this table.",
                              "21 of the catalogue's 67 rules were tested on this table; 46 were not.",
                              "Cushing stocks rose 5.03 percent on the week, above the 5 threshold of its rule."])):
    _own29 = [x.strip() for x in _re.split(r"(?<=[.])\s+(?=[A-Z])", _r.context) if _re.search(r"\d", x) and not x.startswith("Rows:")]
    _bad29 = _not_passed(_r, _own29 + _ours)
    checks.append((f"the new {_name} report's text quoted back, and sentences of ours: {len(_own29) + len(_ours) - len(_bad29)} of {len(_own29) + len(_ours)} pass",
                   len(_own29) >= 9 and not _bad29, "; ".join(_bad29)[:700]))
# the new values are counts and a window: none of them is a figure of the market
_as_figures29 = ["Funds' net position in WTI crude rose by 260 contracts.",
                 "Open interest in Brent crude rose by 260 contracts on the week.",
                 "Funds' net position in Brent crude fell by 18 contracts on the week.",
                 "Open interest in natural gas rose by 61 contracts.",
                 "Funds' net position in RBOB gasoline rose by 67 contracts.",
                 "WTI funds have been net long for 260 days."]
_let29 = _passed(cot29, _as_figures29)
checks.append((f"the window and the counts are refused as contracts or days: {len(_as_figures29) - len(_let29)} of {len(_as_figures29)}",
               not _let29, f"passed: {_let29}"))
_as_barrels29 = ["Crude stocks rose by 46 million barrels on the week.", "Distillate stocks fell by 13 million barrels.",
                 "Crude imports rose by 21 thousand barrels per day.", "Gasoline stocks rose by 18 million barrels."]
_let29 = _passed(eia29, _as_barrels29)
checks.append((f"the petroleum report's counts are refused as barrels: {len(_as_barrels29) - len(_let29)} of {len(_as_barrels29)}",
               not _let29, f"passed: {_let29}"))
checks.append(("the Cushing change is the server's own figure, unrounded, as the live snapshot has it",
               eia29.values.get("metric.cushing_7d_pct") == 5.025997, str(eia29.values.get("metric.cushing_7d_pct"))))
# an answer of the server as it was (the stand-in of section 17: a headline with the bracket, none of the new fields)
# reads as before
checks.append(("a report of the server as it was has none of the new values and none of the new sentences",
               not [k for k in cot.values if k.startswith(("contradictions_tested", "contradictions_total", "rules_")) or k.endswith((".rank_percentile", ".window_weeks"))]
               and "Contradictions:" not in cot.context and "Rules:" not in cot.context and "rank_percentile" not in cot.context,
               str(sorted(k for k in cot.values if k.endswith("_count")))))
checks.append(("both new readings keep their closing line on the rows inside the room a reading's text has",
               "Rows: value is the latest" in cot29.context and "Rows: value is the latest" in eia29.context
               # the petroleum report's text fitted a plain reading's room until its rows' dates were written after the
               # headline (27 Dec 2026); it is held to a report's own room now, like the positioning report's
               and engine.MAX_CONTEXT < len(cot29.context) <= engine.REPORT_MAX_CONTEXT - 200
               and len(eia29.context) <= engine.REPORT_MAX_CONTEXT - 200,
               f"{len(cot29.context)} and {len(eia29.context)} characters"))
_long29 = _NewReport("cot_weekly")
_long29.doc = dict(_long29.doc, narrative=dict(_long29.doc["narrative"], supporting=["A sentence that runs on. " * 400]))
_cut29 = engine.report(_long29, "cot_weekly")
checks.append(("a report's text is cut at its own bound, which lies between a reading's and the signals reading's",
               # 3,200 since 29 Dec 2026 (was 3,000): the sentence that dates each row by its own report (idea 506)
               engine.MAX_CONTEXT < engine.REPORT_MAX_CONTEXT <= 3200 < engine.SIGNALS_MAX_CONTEXT
               and engine.MAX_CONTEXT < len(_cut29.context) <= engine.REPORT_MAX_CONTEXT + 4 and _note29 in _cut29.context and _rules29 in _cut29.context,
               f"{len(_cut29.context)} characters, bound {engine.REPORT_MAX_CONTEXT}"))
# ---- part B of the build list of 26 Dec 2026: the five contradictions read from commentary -------------------
# Their notes, records and one look; the server's count sentence left out of the signals reading's text; a metric
# whose label says "a day"; and room for a day on which five contradictions fire.
_c27 = _json.load(open("fixtures/catalogue_2026-12-27.json", encoding="utf-8"))
_n27 = {c["name"]: c["narrative"] for c in _c27["contradictions"]}
_five = ["high_runs_weak_gasoline_supplied", "crack_falling_distillate_low", "reserve_masks_crude_draw",
         "gas_price_falling_storage_tight", "forecast_surplus_stocks_drawing"]
checks.append(("every contradiction of the live catalogue of 27 Dec 2026 has its notes and a record sentence, and the notes are for no other name",
               len(_n27) == 23 and set(_n27) == set(_con.NOTES) == set(_con.RECORD) and all(_con.record(n) for n in _n27)
               and all(len(_con.NOTES[n]["explanations"]) >= 2 and _con.NOTES[n]["reads"] and _con.NOTES[n]["separates"]
                       and _con.NOTES[n]["ends_when"] for n in _five), str(sorted(set(_n27) ^ set(_con.NOTES)))))
_ep = "(an episode is a firing after four weeks without one)"
_rec27 = {
    "forecast_surplus_stocks_drawing": f"In 702 weeks of data from 2013-07-12 to 2026-12-18 it was true in 30 of them, in 5 separate episodes {_ep}; the last began in the week of 2026-10-16.",
    "crack_falling_distillate_low": f"In 2,054 weeks of data from 1987-06-26 to 2026-12-18 it was true in 57 of them, in 21 separate episodes {_ep}; the last began in the week of 2026-11-06.",
    "gas_price_falling_storage_tight": f"In 423 weeks of data from 2018-11-16 to 2026-12-18 it was true in 4 of them, in 2 separate episodes {_ep}; the last began in the week of 2022-01-07.",
    "high_runs_weak_gasoline_supplied": f"In 1,342 weeks of data from 2001-03-09 to 2026-12-18 it was true in 9 of them, in 4 separate episodes {_ep}; the last began in the week of 2022-09-16.",
    "reserve_masks_crude_draw": f"In 2,304 weeks of data from 1982-10-08 to 2026-12-18 it was true in 75 of them, in 26 separate episodes {_ep}; the last began in the week of 2026-11-13. "
                                "The catalogue adds that these were mostly the years of large reserve sales.",
}
checks.append(("the record sentences of the five are written from the counted weeks", all(_con.record(n) == s for n, s in _rec27.items()),
               str({n: _con.record(n) for n in _rec27 if _con.record(n) != _rec27[n]})))
# the counts are the adviser's, and the server's own sentence comes from the same count: the episodes are the same
# number, and where it speaks of the same years the percent is the count's
_said27 = {n: re.search(r"True in about (\d+)% of weeks since (\d{4})[^(]*\((\d+) episodes", _n27[n]) for n in _five}
_r27 = {n: _con.RECORD.get(n) or {"episodes": None, "first": "", "true_weeks": 0, "weeks": 1} for n in _five}   # a name without a record: wrong, not a crash
checks.append(("the record's episodes are the server's own, and its weeks give the server's percent where both count from the same year",
               all(_said27[n] and int(_said27[n][3]) == _r27[n]["episodes"] for n in _five)
               and [n for n in _five if _said27[n][2] == _r27[n]["first"][:4]] == [n for n in _five if n != "high_runs_weak_gasoline_supplied"]
               and all(round(100.0 * _r27[n]["true_weeks"] / _r27[n]["weeks"]) == int(_said27[n][1])
                       for n in _five if _said27[n][2] == _r27[n]["first"][:4]),
               str({n: (_said27[n] and _said27[n].groups(), _r27[n]["true_weeks"], _r27[n]["weeks"]) for n in _five})))
# the count sentence leaves the reading's text, alone
_wr = _con.without_record
_cut27 = [("A story. True in about 3% of weeks since 1987 (21 episodes). In the record, nothing differed.", "A story. In the record, nothing differed."),
          ("A story. True in about 0.7% of weeks since 2001 (1.0% since 2010), in 4 episodes.", "A story."),
          ("A story. Not tested here: prices.", "A story. Not tested here: prices."),
          ("It is true in about half of all weeks. Nothing else.", "It is true in about half of all weeks. Nothing else."),
          ("True in about 1% of weeks since 2018 (2 episodes, the last began in the week of 2022-01-07). Too few episodes to say what followed.",
           "Too few episodes to say what followed."),
          ("", "")]
checks.append(("the server's count sentence is taken out whole and nothing else: with a decimal, at the end, at the start; a sentence that only holds the words is kept",
               all(_wr(a) == b for a, b in _cut27), str([(a, _wr(a)) for a, b in _cut27 if _wr(a) != b])))


def _by_hand27(n):   # the same cut said another way: the narrative's sentences without the one that starts with the count
    return " ".join(s for s in re.split(r"(?<=\.)\s+(?=[A-Z])", n.strip()) if not s.startswith("True in about"))


checks.append(("over the 23 live narratives the cut takes exactly the count sentence: seven have one, none keeps a percent of weeks, the other sixteen are untouched",
               all(_wr(n) == _by_hand27(n) for n in _n27.values()) and sum(_wr(n) != n.strip() for n in _n27.values()) == 7
               and not [k for k, n in _n27.items() if "% of weeks" in _wr(n) or "True in about" in _wr(n)]
               and all("what followed" in _wr(_n27[k]) for k in _five),
               str([k for k, n in _n27.items() if _wr(n) != _by_hand27(n)])))
_counted27 = engine.signals(_with_contradictions(lambda c: {**c, "explanation": {**(c.get("explanation") or {}), "narrative":
    (c.get("explanation") or {}).get("narrative", "") + " True in about 3% of weeks since 1987 (21 episodes). In the record, what followed did not differ."}}))
checks.append(("the signals reading leaves the server's count sentence out of its text and keeps what the server says followed; the table under it has the record",
               "True in about" not in _counted27.context and "21 episodes" not in _counted27.context
               and "In the record, what followed did not differ." in _counted27.context
               and [r[0] for r in _counted27.table][-2] == "How often it has fired", _counted27.context[:300]))
# the reserve: its table, its look, and the question words that owe it
_res27 = engine.signals(_with_contradictions(lambda c: {**c, "id": "reserve_masks_crude_draw", "basis": {"requires": [
    {"id": "reserve_fell_more_than_crude_rose", "score": 0.481}]}} if c.get("active") else c))
_look27 = _sl.looks(_res27)
checks.append(("a contradiction of ONE signal fires in the reading, and its table has two explanations, what separates them, what would end it and the record",
               _con.firing(_res27) == ["reserve_masks_crude_draw"]
               and [r[0] for r in _res27.table[1:]] == ["reserve_masks_crude_draw", "Explanation (a)", "Explanation (b)", "What separates them", "It would end when",
                                                        "How often it has fired", "Status of this table"]
               and _res27.table[-2][1] == _rec27["reserve_masks_crude_draw"], str([r[0] for r in _res27.table])))
_rk27 = "crude_with_reserve:28"


def _refused27(ids):
    try:
        engine.changes(source, ids, 28)
    except Exception as e:      # the frozen data cannot answer a call it did not record: only the tool's own refusal is read
        return "give 2 to 20 series" in str(e)
    return False


# Since 30 Dec 2026 the look is the reading of commercial crude, the reserve and the two together (section 40): the
# changes tool gave the two changes and no sum. What stays held: a look that does call the changes tool gives it two
# series or more of one frequency (the first form of this look asked for the reserve alone, which the tool refuses).
checks.append(("its look is the reading of commercial crude, the reserve and the two together over four weeks, under the key that call gives; a look that calls the changes tool gives it two series or more, of one frequency",
               _look27[0]["tool"] == "get_crude_with_reserve" and _look27[0]["args"] == {"lookback_days": 28}
               and _look27[0]["key"] == _rk27 == _sl.key_of("get_crude_with_reserve", _look27[0]["args"])
               and {"lookback_days"} <= set(_inspect.signature(_agent.get_crude_with_reserve).parameters)
               and _refused27(["PET.WCSSTUS1.W"]) and not _refused27(["PET.WCESTUS1.W", "PET.WCSSTUS1.W"])
               and all(2 <= len(lk["args"]["series_ids"]) <= 20 and len({s.rsplit(".", 1)[-1] for s in lk["args"]["series_ids"]}) == 1
                       for lk in _con.LOOKS.values() if lk["tool"] == "get_changes")
               and _look27[0]["args"] is not _con.LOOKS["reserve_masks_crude_draw"]["args"], str(_look27[:1])))
checks.append(("the reserve's look is owed for a question about the reserve or about the signals, not for one about crude or about another market's reserves",
               [x["key"] for x in _sl.looks(_res27, "Is the strategic reserve hiding a crude draw?")][:1] == [_rk27]
               and [x["key"] for x in _sl.looks(_res27, "Which contradictions are firing?")][:1] == [_rk27]
               and _rk27 not in [x["key"] for x in _sl.looks(_res27, "Is crude short?")]
               and _rk27 not in [x["key"] for x in _sl.looks(_res27, "How large are EU gas reserves?")],
               str([x["key"] for x in _sl.looks(_res27, "Is crude short?")])))
# the tester's LOW 1 (27 Dec 2026): "reserves" and "strategic" alone are other subjects too
_about27 = lambda q: _sl.asked_about_contradiction("reserve_masks_crude_draw", q)   # noqa: E731
_yes27 = ["Is the strategic reserve hiding a crude draw?", "How large is the Strategic Petroleum Reserve?", "Did the SPR fall this month?",
          "Are the strategic reserves being sold?", "Which signals are firing?",
          # the tester's nit: the three-word phrase in the plural was held by no question
          "How full are the U.S. Strategic Petroleum Reserves?"]
_no27 = ["What are Saudi Arabia's proved oil reserves?", "How big are OPEC's spare capacity and reserves?", "What is the strategic outlook for oil?",
         "How much gas is in Europe's reserves?", "Are crude stocks low?", "Is the reserve currency weaker?"]
checks.append(("the reserve's question words are the reserve named as such (SPR, strategic reserve, strategic petroleum reserve), not 'reserves' or 'strategic' alone",
               all(_about27(q) for q in _yes27) and not [q for q in _no27 if _about27(q)]
               and _sl.CONTRADICTION_SUBJECT["reserve_masks_crude_draw"] == {"spr", "strategicreserve"},
               str(([q for q in _yes27 if not _about27(q)], [q for q in _no27 if _about27(q)]))))
checks.append(("a question that names the strategic petroleum reserve is about that reserve: it does not owe the looks of commercial crude stocks for the word petroleum",
               not _sl.asked_about("crude_undersupplied", "How big is the strategic petroleum reserve?")
               and _sl.asked_about("crude_undersupplied", "Are petroleum stocks low?") and _sl.asked_about("distillate_undersupplied", "Is heating oil short?"),
               str(sorted(_sl._words("How big is the strategic petroleum reserve?")))))


# the tester's suggestion: when the sentences do not all fit, the legs of what fires keep theirs first
class _LateLeg:
    """A busy day on which one more contradiction fires whose only leg is the LAST signal of the server's order."""

    def __init__(self, inner, leg, active=True):
        self.inner, self.leg, self.active = inner, leg, active

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def action(self, name, request):
        out = self.inner.action(name, request)
        if name == "derived_signals" and not request.get("schema"):
            out = {**out, "contradictions": list(out.get("contradictions") or []) + [
                {"id": "standin_pair", "active": self.active, "severity": "mild", "basis": {"requires": [{"id": self.leg, "score": 0.5}]},
                 "explanation": {"narrative": "A stand-in pair.", "trigger": f"it fires because {self.leg}"}}]}
        return out


_plain27 = engine.signals(_Busy(source, 40))
_late27 = engine.signals(_LateLeg(_Busy(source, 40), "standin_signal_39"))
_front27 = _late27.context.split(" Not evaluated: ")[0]
_names27 = (_front27.split("Also firing: ", 1) + [""])[1].split(".", 1)[0].split(", ")
_all27 = list(doc.get("active") or []) + [f"standin_signal_{i:02d}" for i in range(40)]
checks.append(("when the sentences do not all fit, a leg of a contradiction that fires keeps its sentence though it is last in the server's order; without that contradiction it is a name",
               "Signal firing: standin_signal_39 " in _late27.context and "standin_signal_39" not in _names27
               and "Signal firing: standin_signal_39 " not in _plain27.context
               and _names27 == [x for x in _all27 if x in _names27] and len(_late27.context) <= engine.SIGNALS_MAX_CONTEXT
               and all(f"Signal firing: {x} " in _front27 or x in _names27 for x in _all27),
               str((_names27[-3:], "Signal firing: standin_signal_39 " in _late27.context))))
_idle27 = engine.signals(_LateLeg(_Busy(source, 40), "standin_signal_39", active=False))
checks.append(("the leg of a contradiction that does NOT fire is put before nothing", "Signal firing: standin_signal_39 " not in _idle27.context
               and _idle27.context.split(" Not evaluated: ")[0] == _plain27.context.split(" Not evaluated: ")[0], _idle27.context[:120]))
_at27 = [live.context.find(f"Signal firing: {x} ") for x in doc.get("active") or []]
checks.append(("on a day when every sentence fits, the signals stand in the server's order, legs or not",
               all(a >= 0 for a in _at27) and _at27 == sorted(_at27) and "Also firing" not in live.context, str(_at27[:6])))
# a label that says "a day"
_lab27 = _c27["metric_labels"]
_mbd27 = engine.metric_unit(_lab27["eia_world_balance_forecast_mbd"])
_u27 = live.model_copy(update={"values": {**live.values, "metric.eia_world_balance_forecast_mbd": 3.813713},
                               "value_units": {**live.value_units, "metric.eia_world_balance_forecast_mbd": _mbd27}})
checks.append(("a metric labelled in million barrels a day is in million barrel per day, so the server's own figure can be said with its unit and not with another",
               _mbd27 == "million barrel per day" and not [k for k, v in _lab27.items() if " a " in f" {engine.metric_unit(v) or ''} "]
               and not _wrong("EIA's latest outlook has a surplus of 3.81 million barrels a day.", _u27)
               and bool(_wrong("EIA's latest outlook has a surplus of 3.81 dollars a barrel.", _u27))
               and engine.metric_unit("12-month curve, M12-M1 ($/bbl; negative = backwardation)") == "dollars per barrel",
               str((_mbd27, _wrong("EIA's latest outlook has a surplus of 3.81 million barrels a day.", _u27)))))
# room on a day like 27 Dec 2026: five contradictions and 23 signals
_day27 = engine.signals(_Busy(source, 23 - len(doc.get("active") or []), 4))
checks.append(("with five contradictions and 23 signals firing every contradiction keeps its sentence, eight signals or more keep theirs, and the rest are named",
               _day27.context.count("Contradiction firing: ") == 5 and "Contradictions also firing" not in _day27.context
               and _day27.context.count("Signal firing: ") >= 8 and " more." not in _day27.context.split(" Not evaluated: ")[0]
               and len(_day27.context) <= engine.SIGNALS_MAX_CONTEXT,
               (_day27.context.count("Contradiction firing: "), _day27.context.count("Signal firing: "), len(_day27.context))))

# ---- a count from broadcast positions (27 Dec 2026) ----------------------------------------------------------
# The owner asked the public page whether tanker traffic through Hormuz was normal and was told "0.0 vessels/day,
# not normal" from PortWatch's count alone, on a day when UKMTO corroborated 33 transits. Code says what such a
# count cannot see; UKMTO is on the list; a reading of the Hormuz count alone owes the two counts side by side.
_rdp = _rd.position_counts
_hz, _bm = "PORTWATCH.HORMUZ.TANKERS.D", "PORTWATCH.BABELMANDEB.TANKERS.D"
_hz_line = ("Counted from broadcast positions: IMF PortWatch counts ships by the positions they broadcast (AIS). A ship that goes dark, "
            "with its transponder off or its position falsified, is not counted, so the figure is a minimum. At Hormuz, UKMTO's "
            "corroborated transits, also a minimum, hold transits this count cannot see.")
checks.append(("the caveat for a PortWatch figure says what a count from broadcast positions cannot see; for Hormuz it names UKMTO's count; for another strait it does not; no series ID in it",
               _rdp([_hz]) == _hz_line and _rdp([_hz, _hz]) == _hz_line and "UKMTO" not in _rdp([_bm])
               and _rdp([_bm]).startswith("Counted from broadcast positions: IMF PortWatch counts ships")
               and _rdp([_bm]).endswith("is not counted, so the figure is a minimum.") and len(_hz_line.split()) == 50     # 68 and a row of IDs until 28 Dec 2026
               and _rdp([_bm, "PET.RWTC.D", _hz]) == _hz_line and "PORTWATCH." not in _hz_line and "UKMTO." not in _hz_line
               and "is not counted" in _hz_line and "minimum" in _hz_line and _rdp(["PET.RWTC.D"]) == "",
               _rdp([_hz])))
checks.append(("no such line for series that are not PortWatch's, UKMTO's own among them; and the line holds no figure and no date outside a series id",
               _rdp([]) == "" and _rdp(["PET.RWTC.D", "UKMTO.HORMUZ.TOTAL.D", "SHIP.BWET.D", "XPORTWATCH.A.D", "PORTWATCHX.A.D"]) == ""
               and not re.search(r"\d", re.sub(r"\b[A-Z_]+(?:\.[A-Z_0-9]+)+\b", "", _rdp([_hz, _bm]))),
               re.sub(r"\b[A-Z_]+(?:\.[A-Z_0-9]+)+\b", "", _rdp([_hz, _bm]))))
_pc = live.model_copy(update={"key": f"percentile:{_hz}:3", "series_ids": [_hz], "values": {"latest": 0.0, "percentile": 4.45}, "table": [],
                              "context": "", "counter": "", "look_further": []})
_cmp = live.model_copy(update={"key": "changes:PORTWATCH.HORMUZ.TRANSITS.D,UKMTO.HORMUZ.TOTAL.D:7", "table": [], "context": "", "counter": "",
                               "series_ids": ["PORTWATCH.HORMUZ.TRANSITS.D", "UKMTO.HORMUZ.TOTAL.D"], "values": {"a": 3.0, "b": 33.0}, "look_further": []})
# the signals reading as it is since 22 Dec 2026, with PortWatch's series among its many inputs (the frozen day has none)
_many27 = live.model_copy(update={"series_ids": list(live.series_ids) + [_hz, _bm]})
_cav = lambda *rs: [c for c in _agent.code_caveats(source, DeskAnswer(summary="x", facts=[], readings=list(rs))) if c.startswith(_rd.POSITION_COUNT)]   # noqa: E731
checks.append(("code puts the line under an answer that shows a PortWatch reading, alone or beside UKMTO's count, once; not under the signals reading, which lists such series among many inputs",
               _cav(_pc) == [_hz_line] and len(_cav(_pc, _cmp)) == 1 and _cav(_cmp) == [_hz_line]
               and _cav(live) == [] and _cav(_many27) == [],
               str((_cav(_cmp), _cav(live), _cav(_many27)))))
_typed = DeskAnswer(summary="x", facts=[], readings=[_pc])
_typed.caveats = ["Counted from broadcast positions: every ship is in it, 42 a day.", "PortWatch is the IMF's."]
checks.append(("a line the model types with that opening is taken out, as the other lines of code are",
               _rd.POSITION_COUNT in _prose_b.CODE_CAVEATS and _prose_b.clean_caveats(_typed) == ["PortWatch is the IMF's."], str(_prose_b.clean_caveats(_typed))))
_hl = _sl.looks(_pc)
# since 30 Dec 2026 the look is the reading of the two counts with the level of 2022 (section 42); it was get_changes of the two daily series
checks.append(("a reading of PortWatch's Hormuz count alone owes the reading of the two counts with the level of 2022, under the key that call gives",
               len(_hl) == 1 and _hl[0]["tool"] == "get_hormuz_traffic" and _hl[0]["args"] == {}
               and _hl[0]["key"] == "hormuz_traffic:week" == _sl.key_of("get_hormuz_traffic", _hl[0]["args"])
               and _hl[0]["args"] is not _sl.HORMUZ_LOOK["args"] and len(_hl[0]["why"]) > 80 and "Lead with UKMTO's count" in _hl[0]["why"]
               and _sl.looks(_pc, "Is tanker traffic through Hormuz normal?") == _hl, str(_hl)))
checks.append(("that look is owed by no other reading: not the comparison itself, not another strait's count, not a reading of Hormuz beside other series, not the signals",
               _sl.looks(_cmp) == [] and _sl.looks(_pc.model_copy(update={"series_ids": [_bm]})) == []
               and _sl.looks(_pc.model_copy(update={"key": "hormuz_traffic:week"})) == []      # the look's own reading, in its form without UKMTO
               and _sl.looks(_pc.model_copy(update={"series_ids": [_hz, "PET.RWTC.D"]})) == [] and _sl.looks(_pc.model_copy(update={"series_ids": []})) == []
               and all(x["key"] != _sl.HORMUZ_LOOK["key"] for x in _sl.looks(live)), str(_sl.looks(_cmp))))
_ow = _sl.owed([_pc.model_copy(update={"look_further": _hl})], set(), {}, [_pc.key])
checks.append(("an answer that cites the Hormuz count without having looked still owes the look; once looked and cited it owes nothing",
               [x["key"] for x in _ow[0]] == [_sl.HORMUZ_LOOK["key"]]
               and _sl.owed([_pc.model_copy(update={"look_further": _hl})], {_sl.HORMUZ_LOOK["key"]}, {_sl.HORMUZ_LOOK["key"]: _cmp}, [_pc.key, _sl.HORMUZ_LOOK["key"]]) == ([], [])
               and _sl.owed([_pc.model_copy(update={"look_further": _hl})], {_sl.HORMUZ_LOOK["key"]}, {_sl.HORMUZ_LOOK["key"]: _cmp}, [_pc.key]) == ([], [_sl.HORMUZ_LOOK["key"]]),
               str(_ow)))
checks.append(("UKMTO is on the list with what it counts, PortWatch's line says what it is counted from, and the model is told to read both for Hormuz and never to call the PortWatch count the number of ships",
               "corroborated transits of the Strait of Hormuz" in _src.DATASETS.get("UKMTO", "") and "goes dark (AIS off)" in _src.DATASETS["PORTWATCH"]
               and "goes dark" in _agent.INSTRUCTIONS.split("- Strait of Hormuz:")[1][:900] and "goes dark" in _sl.HORMUZ_LOOK["why"] and "goes dark" in _rdp([_bm])
               and "- UKMTO: " in _agent.INSTRUCTIONS and all(s in _agent.INSTRUCTIONS for s in ("PORTWATCH.HORMUZ.TANKERS.D", "PORTWATCH.HORMUZ.TRANSITS.D",
                                                                                              "UKMTO.HORMUZ.TOTAL.D", "UKMTO.HORMUZ.TANKERS.W"))
               and "Never call that count the number of ships that passed" in _agent.INSTRUCTIONS and "Say which count each figure is" in _agent.INSTRUCTIONS
               # since 30 Dec 2026 "normal" is the level of 2022 in the reading of section 42, not a rank over a window of years
               and "Do not rank a count" in _agent.INSTRUCTIONS and "rank it over three years or more" not in _agent.INSTRUCTIONS,
               _src.DATASETS.get("UKMTO")))

# ---- two more datasets, and the order of a search among names of one length (27 Dec 2026) ---------------------------
# The weekly balance sheet (WPSR) and the LNG terminals (ALSI) are on the list. The editions of EIA's outlook are not:
# a value's date there is the edition's month and its figure is for a year only the ID names. Trying the three on
# today's lake showed that the search's order among names of ONE length ("..., Weekly" and "..., Annual") was
# whatever the sort left: it changed for searches that had nothing to do with a new dataset. Now the series reported
# most often comes first among them, and the catalogue's own order decides what is left.
checks.append(("WPSR and ALSI are on the list with what they hold and GIE named; the outlook's editions are not, and the model is not told of them",
               "unaccounted-for crude oil" in _src.DATASETS.get("WPSR", "") and "four-week averages" in _src.DATASETS.get("WPSR", "")
               and "source: GIE ALSI" in _src.DATASETS.get("ALSI", "") and "send-out" in _src.DATASETS.get("ALSI", "")
               and "- WPSR: " in _agent.INSTRUCTIONS and "- ALSI: " in _agent.INSTRUCTIONS
               and "STEO_EDITIONS" not in _src.DATASETS and "STEO_EDITIONS" not in _agent.INSTRUCTIONS,
               str({k: _src.DATASETS.get(k) for k in ("WPSR", "ALSI", "STEO_EDITIONS")})))
import polars as _pl27  # noqa: E402
_z27 = ["ONE.Z%02d.A" % ((_k * 37) % 60) for _k in range(60)]
with _tmp.TemporaryDirectory() as _root27:
    def _lake27(name, rows):
        _os2.makedirs(_os2.path.join(_root27, name))
        _pl27.DataFrame({"series_id": [r[0] for r in rows], "name": [r[1] for r in rows], "units": ["kb"] * len(rows),
                         "f": [r[2] for r in rows]}).write_parquet(_os2.path.join(_root27, name, "series_meta.parquet"))
    # names of one length in each group; the catalogue's order puts the yearly one first, as EIA's files do
    _lake27("ONE", [("ONE.MSTK.A", "Stocks of Crude Oil, Annual", "A"), ("ONE.WSTK.W", "Stocks of Crude Oil, Weekly", "W"),
                    ("ONE.QSTK.Q", "Stocks of Crude Oil, Quartr", "Q"), ("ONE.DSTK.D", "Stocks of Crude Oil, Daily.", "D"),
                    ("ONE.4STK.4", "Stocks of Crude Oil, 4 week", "4"), ("ONE.XSTK.X", "Stocks of Crude Oil, Other.", "X"),
                    ("ONE.SHORT.A", "Stocks of Crude Oil", "A")]
            # sixty series of one name and one frequency, their IDs in no order, each followed in the catalogue by a
            # weekly series of that length and by a longer name: a sort that does not keep the order of equal rows
            # moves them (tried on this arrangement, 27 Dec 2026; sixty equal rows side by side it leaves alone)
            + [_r for _z in _z27 for _r in ((_z, "Exports of Crude, Annual", "A"), (_z.replace("Z", "Y")[:-1] + "W", "Exports of Crude, Weekly", "W"),
                                            (_z.replace("Z", "X"), "Exports of Crude Oil, Annual", "A"))])
    _lake27("TWO", [("TWO.LATE.W", "Stocks of Crude Oil, Weekly", "W"), ("TWO.OTHER.M", "Something else entirely here", "M")])
    _s1 = _src.ParquetLakeSource(root=_root27, datasets=("ONE",))
    _s2 = _src.ParquetLakeSource(root=_root27, datasets=("ONE", "TWO"))
    _ids = lambda s, q: [h.series_id for h in s.search(q, limit=200)]  # noqa: E731
    _one, _two = _ids(_s1, "stocks crude oil"), _ids(_s2, "stocks crude oil")
    _exp1, _exp2 = _ids(_s1, "exports crude"), _ids(_s2, "exports crude")
    # a dataset that is searched last (idea 259): short names of a country and a product, made up
    _last27 = _src.SEARCHED_LAST[0]
    _lake27(_last27, [(f"{_last27}.RU.GAS.STK", "Russia, gasoline: stocks", "M"), (f"{_last27}.AT.GAS.STK", "Austria, gasoline: stocks", "M"),
                      (f"{_last27}.US.GAS.STK", "United States (US), gasoline: stocks", "M"), (f"{_last27}.DE.GAS.STK", "Germany, gasoline: stocks", "M"),
                      (f"{_last27}.DE.CRU.STK", "Germany: stocks of crude oil", "M")]
            + [(f"{_last27}.{c}.DSL.DEM", f"{n}, diesel: demand", "M") for c, n in (("RU", "Russia"), ("AT", "Austria"), ("US", "United States (US)"), ("DE", "Germany"))])
    _lake27("LONG", [("LONG.USGAS.W", "U.S. Ending Stocks of Total Gasoline, Weekly", "W"), ("LONG.USGAS.M", "U.S. Ending Stocks of Total Gasoline, Monthly", "M")])
    _s3 = _src.ParquetLakeSource(root=_root27, datasets=("ONE", "LONG", _last27))
    _s3b = _src.ParquetLakeSource(root=_root27, datasets=("ONE", "LONG"))
    _g3, _g3b = _ids(_s3, "gasoline stocks"), _ids(_s3b, "gasoline stocks")
    _us3, _in3 = _ids(_s3, "US gasoline stocks"), [h.series_id for h in _s3.search("US gasoline stocks", limit=200, dataset=_last27)]
    _de3, _cr3 = _ids(_s3, "Germany gasoline stocks"), _ids(_s3, "stocks crude oil")
    # every word in a name of the late set, most of the words in the names of the others: the others still come first
    _near3, _near3b = _ids(_s3, "United States gasoline stocks"), _ids(_s3b, "United States gasoline stocks")
    # words that name no country match the same series of every country (four here): left out unless the set is
    # named, so a search only the set could answer comes back empty, as it did before the set was on the list
    _dem3, _dem3n = _ids(_s3, "diesel demand"), [h.series_id for h in _s3.search("diesel demand", limit=200, dataset=_last27)]
    _dem3de, _g3n = _ids(_s3, "Germany diesel demand"), [h.series_id for h in _s3.search("gasoline stocks", limit=200, dataset=_last27)]
checks.append(("a dataset that is searched last: its series come after every other hit, and only when the words name three countries at most "
               "(the same series of every country is left out), so the hits that were there keep their places; "
               "a search that names it gets its series alone; inside it a word of two letters is a whole word (US is not Russia or Austria); "
               "what only it holds is found, after the nearest names of the others",
               _g3 == _g3b == ["LONG.USGAS.W", "LONG.USGAS.M"] and set(_g3n) == {f"{_last27}.{c}.GAS.STK" for c in ("RU", "AT", "US", "DE")}
               and _dem3 == [] and set(_dem3n) == {f"{_last27}.{c}.DSL.DEM" for c in ("RU", "AT", "US", "DE")} and _dem3de == [f"{_last27}.DE.DSL.DEM"]
               and _src.SEARCHED_LAST_AREAS == 3
               and _us3 == ["LONG.USGAS.W", "LONG.USGAS.M", f"{_last27}.US.GAS.STK"] and _in3 == [f"{_last27}.US.GAS.STK"]
               and _de3 == ["LONG.USGAS.W", "LONG.USGAS.M", f"{_last27}.DE.GAS.STK"] and _cr3[:len(_one)] == _one and _cr3[len(_one):] == [f"{_last27}.DE.CRU.STK"]
               and _near3b == ["LONG.USGAS.W", "LONG.USGAS.M"] and _near3 == _near3b + [f"{_last27}.US.GAS.STK"],
               str((_g3, _g3n, _dem3, _dem3n, _dem3de, _us3, _in3, _de3, _cr3[-2:], _near3, _near3b))))
checks.append(("a search puts the shortest name first, and among names of one length the series reported most often: daily, weekly, four-week, monthly, quarterly, yearly, then any other",
               _one == ["ONE.SHORT.A", "ONE.DSTK.D", "ONE.WSTK.W", "ONE.4STK.4", "ONE.QSTK.Q", "ONE.MSTK.A", "ONE.XSTK.X"], str(_one)))
checks.append(("what is left equal keeps the catalogue's own order, and a dataset added to the list changes nothing among the hits that were there",
               _exp1 == [z.replace("Z", "Y")[:-1] + "W" for z in _z27] + _z27 + [z.replace("Z", "X") for z in _z27]
               and _z27 != sorted(_z27) and len(set(_z27)) == 60 and _exp2 == _exp1 and [i for i in _two if i.startswith("ONE.")] == _one
               and _two.index("TWO.LATE.W") == _two.index("ONE.WSTK.W") + 1, f"{_exp1[58:66]} {_exp2[58:66]} {_two}"))
# Whether a sort that does not keep the order of equal rows moves the rows above depends on the polars version (it
# does in 2.1.0, it does not in 2.2.0: the reviewer, 27 Dec 2026), so the check above cannot be the only guard.
# The search's own sort is read: it must ask for that order by name.
import inspect as _inspect27  # noqa: E402
_sorts27 = _re.findall(r"\.sort\((.*?)\)\s*\n", _inspect27.getsource(_src.ParquetLakeSource._ranked), flags=_re.S)
checks.append(("the search sorts in one place, by score, the shortest name and how often, and asks the sort to keep the order of equal rows",
               len(_sorts27) == 1 and '["_score", "_len", "_often"]' in _sorts27[0] and "descending=[True, False, False]" in _sorts27[0]
               and ".sort(" not in _inspect27.getsource(_src.ParquetLakeSource.search)
               and "maintain_order=True" in _sorts27[0], str(_sorts27)))
_fx27 = FixtureSource.__new__(FixtureSource)
_fx27._meta = {i: _Hit(series_id=i, name=n, units="kb", frequency=f) for i, n, f in
               [("F.A", "Stocks of Crude Oil, Annual", "A"), ("F.W", "Stocks of Crude Oil, Weekly", "W"), ("F.S", "Stocks of Crude Oil", "M"),
                ("F.B", "Stocks of Crude Oil, Weekly", "W")]}
checks.append(("the frozen source's search has the same order: the shortest name, then the series reported most often, then the ID",
               [h.series_id for h in _fx27.search("stocks crude oil")] == ["F.S", "F.B", "F.W", "F.A"], str([h.series_id for h in _fx27.search("stocks crude oil")])))

# ---- EIA's outlook by edition (27 Dec 2026) -------------------------------------------------------------------------
# STEO_EDITIONS.{CODE}.{YEAR}.M: a value's date is the month of an EDITION of EIA's outlook, and its figure is for a
# year that only the ID names. One reading reads it (readings.eia_outlook), here from editions written by hand; no
# other tool takes one of its IDs; no search finds one.
class _Editions:
    """Editions written by hand: {series: [(the first day of the edition's month, the figure as EIA prints it), ...]}."""

    def __init__(self, rows, units="dollars per barrel"):
        self.rows, self.units = rows, units

    def history(self, sid, start=None):
        return [(d, v) for d, v in self.rows.get(sid, []) if start is None or d >= start]

    def meta(self, sid):
        return _Hit(series_id=sid, name=sid, units=self.units, frequency="M") if sid in self.rows else None


_raised27 = []


def _made27(fn):
    """What fn gives; None when it raises, with the error kept for the section's last check: an expectation on what
    it gives then reads WRONG and the control goes on to the end."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        _raised27.append(f"{type(e).__name__}: {e}")
        return None


_ed = lambda month, year=2026: _dt.date(year, month, 1)  # noqa: E731
_eo = lambda code, year: f"STEO_EDITIONS.{code}.{year}.M"  # noqa: E731
_b27, _b26, _b25 = _eo("BREPUUS", 2027), _eo("BREPUUS", 2026), _eo("BREPUUS", 2025)
_brent_rows = {_b27: [(_ed(1), 54.0), (_ed(8), 60.0), (_ed(10), 61.5), (_ed(11), 62.25), (_ed(12), 99.0)],   # the last is after the frozen day
               _b26: [(_ed(1, 2025), 80.0), (_ed(10), 70.0), (_ed(11), 71.25)],
               _b25: [(_ed(12, 2025), 68.0), (_ed(1), 68.4)],                                                # ends before the newest edition
               _eo("WTIPUUS", 2026): [(_ed(11), 66.0)], _eo("WTIPUUS", 2025): [(_ed(10), 65.0), (_ed(11), 65.0)]}
_eds = _Editions(_brent_rows)
_ob = _rd.eia_outlook(_eds, "brent")
checks.append(("EIA's outlook, from editions written by hand: the newest edition's figure for the year it looks to, the editions one and three months before, the first, and the year before, each difference worked out",
               _ob is not None and _ob.key == "eia_outlook:brent:2027" and _ob.period == _ed(11) and _ob.units == "dollars per barrel" and _ob.series_ids == [_b27, _b26]
               and _ob.values == {"latest_edition": 62.25, "edition_before": 61.5, "change_from_edition_before": 0.75, "three_editions_before": 60.0,
                                  "change_over_three_editions": 2.25, "first_edition": 54.0, "change_since_first_edition": 8.25, "year_before": 71.25,
                                  "change_on_year_before": -9.0},
               str(_ob and (_ob.key, _ob.period, _ob.series_ids, _ob.values))))
checks.append(("its text is written by code: the edition by its month, the year, that the figure is a forecast, each revision with its direction, and the fall from one year to the next",
               _ob is not None and _ob.context ==
               "EIA's Short-Term Energy Outlook of 2026-11 gives the Brent crude oil spot price for 2027 as 62.25 dollars per barrel. "
               "2027 has not ended: the figure is EIA's forecast, not a measurement. The edition of 2026-10 had 61.50: revised up by 0.75 in one edition. "
               "The edition of 2026-08 had 60.00: revised up by 2.25 over three editions. The first edition to cover 2027, that of 2026-01, had 54.00: "
               "revised up by 8.25 since. For 2026 the same edition has 71.25: a fall of 9.00 from 2026 to 2027."
               and _ob.title == "EIA's outlook for 2027, with 2026 beside it: the Brent crude oil spot price, by its newest edition and the editions before it"
               and "the month of an edition, never a month of data" in _ob.note and "not the IEA's or OPEC's" in _ob.note and "mean of the edition's twelve monthly prices" in _ob.note,
               str(_ob and _ob.context)))
_ob26, _ow25 = _rd.eia_outlook(_eds, "brent", 2026), _rd.eia_outlook(_eds, "wti", 2025)
# an edition is missing (2026-10), and the year before has a figure from another edition only: neither is filled in
_ogap = _made27(lambda: _rd.eia_outlook(_Editions({_b27: [(_ed(8), 60.0), (_ed(11), 62.0)], _b26: [(_ed(10), 70.0)]}), "brent"))
checks.append(("a year asked for is read as asked: what an edition is missing is left out and not filled from a neighbour, and a year that has ended says so",
               _ob26 is not None and _ob26.key == "eia_outlook:brent:2026" and _ob26.series_ids == [_b26]
               and _ob26.values == {"latest_edition": 71.25, "edition_before": 70.0, "change_from_edition_before": 1.25, "first_edition": 80.0, "change_since_first_edition": -8.75}
               and "2026 has not ended" in _ob26.context and "revised down by 8.75 since" in _ob26.context and "three editions" not in _ob26.context
               and _ow25 is not None and _ow25.values == {"latest_edition": 65.0, "edition_before": 65.0, "change_from_edition_before": 0.0}
               and "2025 has ended, so most of that figure is measured." in _ow25.context and "had 65.00: unchanged in one edition." in _ow25.context
               and "forecast, not a measurement" not in _ow25.context
               and _ogap is not None and _ogap.values == {"latest_edition": 62.0, "three_editions_before": 60.0, "change_over_three_editions": 2.0}
               and _ogap.series_ids == [_b27] and "in one edition" not in _ogap.context and "For 2026" not in _ogap.context,
               str((_ob26 and _ob26.values, _ow25 and _ow25.context, _ogap and _ogap.values))))
_old = lambda month: _rd.eia_outlook(_Editions({_b27: [(_ed(month), 60.0)]}), "brent")  # noqa: E731
checks.append(("no reading from a subject it does not have, from a year the newest edition gives no figure for, or when the newest edition is more than about two months old",
               _rd.eia_outlook(_eds, "retail_gasoline") is None and _rd.eia_outlook(_eds, "brent", 2025) is None and _rd.eia_outlook(_eds, "brent", 2031) is None
               and _rd.eia_outlook(_eds, "henry_hub") is None and _old(8) is None and _old(9) is not None and _old(9).values == {"latest_edition": 60.0}
               and _rd.OUTLOOK_MAX_AGE_DAYS == 92, str((_old(8), _old(9) and _old(9).values))))
checks.append(("with no year asked, an edition is read for its own year in the first six months of a year and for the next year after",
               [_rd.outlook_year(_ed(m, y)) for m, y in ((1, 2026), (6, 2026), (7, 2026), (12, 2026), (1, 2027))] == [2026, 2026, 2027, 2027, 2027], ""))
_t27, _t26 = _eo("T3_STCHANGE_WORLD", 2027), _eo("T3_STCHANGE_WORLD", 2026)
_edb = _Editions({_t27: [(_ed(10), -1.5), (_ed(11), -2.0)], _t26: [(_ed(11), 0.4)]}, units="million barrels per day")
_obal = _rd.eia_outlook(_edb, "world_balance")
checks.append(("the world balance is turned: EIA prints net inventory withdrawals, the reading shows production less consumption, so a build is above zero, and its note says so",
               _obal is not None and _obal.values == {"latest_edition": 2.0, "edition_before": 1.5, "change_from_edition_before": 0.5, "year_before": -0.4, "change_on_year_before": 2.4}
               and "for 2027 as 2.00 million barrels per day" in _obal.context and "had 1.50: revised up by 0.50 in one edition" in _obal.context
               and "For 2026 the same edition has -0.40: a rise of 2.40 from 2026 to 2027." in _obal.context
               and "above zero is a surplus, with stocks building" in _obal.note and "net inventory withdrawals, with the opposite sign" in _obal.note
               and "withdrawals" not in _ob.note, str(_obal and (_obal.values, _obal.context))))
_c27, _c26, _p27, _p26 = _eo("PATC_WORLD", 2027), _eo("PATC_WORLD", 2026), _eo("PASC_OECD_T3", 2027), _eo("PASC_OECD_T3", 2026)
_edc = _Editions({_c27: [(_ed(10), 104.0), (_ed(11), 104.3)], _c26: [(_ed(10), 103.0), (_ed(11), 103.1)],
                  _p27: [(_ed(10), 2800.0), (_ed(11), 2810.0)], _p26: [(_ed(10), 2790.0), (_ed(11), 2795.0)]}, units="million barrels per day")
_ocon, _ostk = _rd.eia_outlook(_edc, "world_consumption"), _rd.eia_outlook(_edc, "oecd_stocks")
checks.append(("for production and consumption the growth from one year to the next is compared between two editions; a price, a balance and a stock level have no such figure",
               _ocon is not None and _ocon.values == {"latest_edition": 104.3, "edition_before": 104.0, "change_from_edition_before": 0.3, "year_before": 103.1,
                                                      "change_on_year_before": 1.2, "change_on_year_before_in_edition_before": 1.0, "change_of_growth": 0.2}
               and _ocon.context.endswith("In the edition of 2026-10 that change from 2026 to 2027 was +1.00: growth revised up by 0.20.")
               and _ostk is not None and "change_of_growth" not in _ostk.values and _ostk.values["change_on_year_before"] == 15.0
               and all("change_of_growth" not in r.values for r in (_ob, _obal)), str(_ocon and (_ocon.values, _ocon.context[-120:]))))
checks.append(("every difference of the reading has 'change' in its name, so the answer check holds its direction, and every value has the reading's unit",
               all(("change" in k) == (k not in ("latest_edition", "edition_before", "three_editions_before", "first_edition", "year_before"))
                   for r in (_ob, _ocon, _obal) for k in r.values)
               and all(_rd.default_units(r) == {k: r.units for k in r.values} for r in (_ob, _ocon, _obal)), str(_rd.default_units(_ocon))))
checks.append(("the reading rebuilds from its key to the same reading, and from no other key",
               _rd.compute(_eds, _ob.key) == _ob and _rd.compute(_edc, _ocon.key) == _ocon and _rd.compute(_eds, "eia_outlook:brent:2026") == _ob26
               and _rd.compute(_eds, "eia_outlook:brent:next") is None and _rd.compute(_eds, "eia_outlook:retail_gasoline:2027") is None
               and _rd.compute(_eds, "eia_outlook:brent") is None and _rd.compute(_eds, "eia_outlook:brent:2031") is None, ""))
# the tool, and every other tool
_tools27 = _agent.agent._function_toolset.tools
_schema27 = lambda t: (t.function_schema.json_schema if getattr(t, "function_schema", None) is not None else t.tool_def.parameters_json_schema)["properties"]  # noqa: E731
_ctx27 = lambda src: _NS24(deps=_agent.Deps(source=src), tool_call_id="t", prompt=None)  # noqa: E731
_whats27 = next(a for a in _schema27(_tools27["get_eia_outlook"])["what"].get("anyOf", [_schema27(_tools27["get_eia_outlook"])["what"]]) if "enum" in a)["enum"]
try:
    _agent.get_eia_outlook(_ctx27(_eds), "brent", 2031)
    _none27 = "answered"
except _Retry as _e27:
    _none27 = str(_e27)
_tool27, _tool26 = (_made27(lambda y=y: _agent.get_eia_outlook(_ctx27(_eds), "brent", y)) for y in (None, 2026))
checks.append(("the tool gives that reading, offers exactly the subjects the reading has, and says in plain words when there is no figure",
               _tool27 == _ob.model_copy(update={"value_units": _rd.default_units(_ob)}) and _tool26 is not None and _tool26.values == _ob26.values
               and sorted(_whats27) == sorted(_rd.OUTLOOK) and len(_rd.OUTLOOK) == 12
               and all(_rd.outlook_series(w, 2027) == f"STEO_EDITIONS.{_rd.OUTLOOK[w][0]}.2027.M" for w in _rd.OUTLOOK)
               and _none27 == "EIA's newest outlook has no figure for brent in 2031, or its newest edition is more than two months old.", _none27))


def _taken27(name, sid, tool="get_eia_outlook"):
    """What a tool does with an ID of the outlook's editions in each argument that names a series: 'sent on' when the
    call is refused with the way to the outlook's own tool, else what happened."""
    kw, named = {}, []
    for p, s in _schema27(_tools27[name]).items():
        s0 = next((a for a in s.get("anyOf", [s]) if a.get("type") != "null"), s)
        if p.startswith("series"):
            kw[p] = ["PET.RWTC.D", sid] if s0.get("type") == "array" else sid
            named.append(p)
        elif "enum" in s0:
            kw[p] = s0["enum"][0]
        elif "default" not in s:
            kw[p] = {"integer": 30, "number": 1.0, "boolean": False, "string": "x", "array": []}.get(s0.get("type"))
    if not named:
        return None
    try:
        _tools27[name].function(_ctx27(source), **kw)
    except _Retry as e:
        return "sent on" if f"Call {tool} for it." in str(e) and sid in str(e) else f"another refusal: {e}"
    return "ran"


_took27 = {n: _taken27(n, "STEO_EDITIONS.BREPUUS.2027.M") for n in _tools27}
_took27 = {n: v for n, v in _took27.items() if v is not None}
checks.append(("every tool that takes a series refuses an ID of the outlook's editions and points to the outlook's own tool, in small letters too; a series of another dataset is read as before",
               len(_took27) == 24 and set(_took27.values()) == {"sent on"} and {"get_latest", "get_change", "get_history", "get_changes", "describe_series"} <= set(_took27)
               and _taken27("get_latest", "steo_editions.brepuus.2027.m") == "sent on" and _taken27("get_latest", "PET.RBRTE.D") == "ran"
               and _taken27("get_latest", "STEO.BREPUUS.M") != "sent on" and len(_tools27) == 50,
               str((len(_tools27), {n: v for n, v in _took27.items() if v != "sent on"}))))
# no search finds one: the frozen source (which holds six of these series) and a small lake
_fx_ids27 = [i for i in source._meta if i.startswith("STEO_EDITIONS.")]
_fx_found27 = [h.series_id for i in _fx_ids27 for q in (source.meta(i).name, "Brent", "world", "STEO") for h in source.search(q, limit=200)
               if h.series_id.startswith("STEO_EDITIONS.")]
with _tmp.TemporaryDirectory() as _root28:
    for _name, _rows in (("ONE", [("ONE.BRENT.M", "Brent crude oil spot price", "M")]),
                         ("STEO_EDITIONS", [("STEO_EDITIONS.BREPUUS.2027.M", "Brent crude oil spot price", "M"), ("STEO_EDITIONS.BREPUUS.2026.M", "Brent crude oil spot price 2026", "M")])):
        _os2.makedirs(_os2.path.join(_root28, _name))
        _pl27.DataFrame({"series_id": [r[0] for r in _rows], "name": [r[1] for r in _rows], "units": ["usd"] * len(_rows),
                         "f": [r[2] for r in _rows]}).write_parquet(_os2.path.join(_root28, _name, "series_meta.parquet"))
    _lk28 = _src.ParquetLakeSource(root=_root28, datasets=("ONE", "STEO_EDITIONS"))
    _lk_found28 = [[h.series_id for h in _lk28.search(q, limit=50, dataset=d)] for q, d in (("brent spot price", None), ("brent", "STEO_EDITIONS"), ("2026", None))]
    _lk_meta28 = _lk28.meta("STEO_EDITIONS.BREPUUS.2027.M")
checks.append(("the lake holds the editions and reads one by its ID, and no search finds one: not by its own name, not with its dataset named; the frozen source the same",
               len(_fx_ids27) == 6 and _fx_found27 == [] and all(source.meta(i) is not None and source.history(i) for i in _fx_ids27)
               and _lk_found28 == [["ONE.BRENT.M"], [], []] and _lk_meta28 is not None and _lk_meta28.name == "Brent crude oil spot price"
               and "STEO_EDITIONS" in _src.READ_BY_ID_ONLY and not set(_src.READ_BY_ID_ONLY) & set(_src.DATASETS)
               and _inspect27.signature(_src.ParquetLakeSource.__init__).parameters["datasets"].default == tuple(_src.DATASETS) + tuple(_src.READ_BY_ID_ONLY),
               str((_fx_ids27, _fx_found27, _lk_found28))))
# the sheet: each edition's figure fetched on the edition's month, every revision a difference of two cells
_sh_b, _sh_bal, _sh_c = (_made27(lambda r=r, s=s: _excel26.for_reading(r, s)) or [] for r, s in ((_ob, _eds), (_obal, _edb), (_ocon, _edc)))
_same27 = lambda sheet, src: bool(_made27(lambda: all(abs(a - b.value) < 1e-9 for a, b in zip(_excel26.evaluate(sheet, src), sheet.rows, strict=True))))  # noqa: E731
_moved27 = _Editions(dict(_brent_rows, **{_b27: [(_ed(1), 54.0), (_ed(8), 60.0), (_ed(10), 61.0), (_ed(11), 62.25)]}))
checks.append(("its sheet fetches each edition's figure with ES.Value on the first day of the edition's month and takes every revision as a difference of two cells; the cells give the reading's values from the data, and no longer when an edition's figure is changed",
               len(_sh_b) == len(_sh_bal) == len(_sh_c) == 1
               and [r.formula for r in _sh_b[0].rows] == [f'=ES.Value("{_b27}","2026-11-01")', f'=ES.Value("{_b26}","2026-11-01")', f'=ES.Value("{_b27}","2026-10-01")',
                                                          f'=ES.Value("{_b27}","2026-08-01")', f'=ES.Value("{_b27}","2026-01-01")', "=B1-B3", "=B1-B4", "=B1-B5", "=B1-B2"]
               and [r.value for r in _sh_b[0].rows] == [62.25, 71.25, 61.5, 60.0, 54.0, 0.75, 2.25, 8.25, -9.0]
               and _same27(_sh_b[0], _eds) and _same27(_sh_c[0], _edc) and not _same27(_sh_b[0], _moved27)
               and [r.formula for r in _sh_c[0].rows][-2:] == ["=B3-B4", "=B6-B7"] and _sh_c[0].rows[-1].value == 0.2, str([(r.formula, r.value) for s in _sh_b for r in s.rows])))
checks.append(("the balance's sheet fetches EIA's own line, net inventory withdrawals, and turns it in the sheet: the figures of the reading come out with the reading's sign",
               len(_sh_bal) == 1 and len(_sh_b) == 1
               and [r.formula for r in _sh_bal[0].rows] == [f'=ES.Value("{_t27}","2026-11-01")', f'=ES.Value("{_t26}","2026-11-01")', f'=ES.Value("{_t27}","2026-10-01")',
                                                        "=-B1", "=B3-B1", "=B2-B1"]
               and [r.value for r in _sh_bal[0].rows] == [-2.0, 0.4, -1.5, 2.0, 0.5, 2.4] and _same27(_sh_bal[0], _edb)
               and "withdrawals" in _sh_bal[0].rows[0].label and "withdrawals" not in _sh_b[0].rows[0].label,
               str([(r.label, r.formula, r.value) for s in _sh_bal for r in s.rows])))
checks.append(("nothing in this section raised an error where a reading, a tool's answer or a sheet was expected", _raised27 == [], str(_raised27)))

# ---- air travel: TSA's checkpoint numbers (27 Dec 2026) --------------------------------------------------------------
# One day against another misleads (the weekday, a holiday), so the series is read by one reading, as the mean of
# seven days against the seven days a year earlier taken two ways. Here from days written by a rule a hand can follow:
# 2,000,000 in 2026 and 1,900,000 in 2025, plus 10,000 for each day of the week after Monday, and 70,000 more on
# 2025-11-22. So any seven days in a row average their year's figure plus 30,000.
_tsa = _rd.AIR_TRAVEL_SERIES


def _tsa_days(first=_dt.date(2025, 10, 1), last=_dt.date(2026, 11, 21), without=(), more=None):
    rows = [(first + _dt.timedelta(days=k)) for k in range((last - first).days + 1)]
    put = {_dt.date(2025, 11, 22): 70_000.0, **(more or {})}
    return _Editions({_tsa: [(d, (2_000_000.0 if d.year == 2026 else 1_900_000.0) + 10_000.0 * d.weekday() + put.get(d, 0.0))
                             for d in rows if d not in without]}, units="persons")


_air = _made27(lambda: _rd.air_travel(_tsa_days()))
checks.append(("air travel, from days written by rule: the last day's count, the mean of the seven days to it, the mean of the same seven dates and of the seven days on the same weekdays a year earlier, and each change",
               _air is not None and _air.key == "air_travel:us" and _air.period == _dt.date(2026, 11, 21) and _air.units == "persons" and _air.series_ids == [_tsa]
               and _air.values == {"last_day": 2_050_000.0, "week_average": 2_030_000.0, "week_average_year_before_same_dates": 1_930_000.0,
                                   "change_on_same_dates": 100_000.0, "change_pct_on_same_dates": 5.181347,
                                   "week_average_year_before_same_weekdays": 1_940_000.0, "change_on_same_weekdays": 90_000.0,
                                   "change_pct_on_same_weekdays": 4.639175}, str(_air and (_air.key, _air.period, _air.values))))
checks.append(("its text is written by code: the average and the day, the two weeks a year earlier with their days, each change, and which of the two stands as far from the holiday that is near",
               _air is not None and _air.context ==
               "TSA screened 2,030,000 people a day at US airport checkpoints on average in the seven days to 2026-11-21 (2,050,000 on 2026-11-21 itself). "
               "In the same seven dates a year earlier, 2025-11-15 to 2025-11-21, the average was 1,930,000: a rise of 5.18%. In the seven days on the same "
               "weekdays a year earlier, 2025-11-16 to 2025-11-22, it was 1,940,000: a rise of 4.64%. A holiday is near these weeks (Thanksgiving Day). "
               "Only the same weekdays a year earlier stand as many days from each: that is the like-for-like comparison."
               and "average" not in _air.title and "a day" not in _air.title and "one day is never set against another" in _air.note and "not flights and not jet fuel burned" in _air.note,
               str(_air and _air.context)))
_air_on = lambda day, **k: _made27(lambda: _rd.air_travel(_tsa_days(last=day, **k)))  # noqa: E731


def _air_at(day):
    """The reading as it would be made on `day`, from days written to that day: the clock is set there and put back."""
    was = _os2.environ.get("LIBRARIAN_TODAY")
    _os2.environ["LIBRARIAN_TODAY"] = str(day)
    try:
        return _made27(lambda: _rd.air_travel(_tsa_days(first=day - _dt.timedelta(days=420), last=day)))
    finally:
        if was is None:
            del _os2.environ["LIBRARIAN_TODAY"]
        else:
            _os2.environ["LIBRARIAN_TODAY"] = was


_air_oct, _air_jul, _air_sep = (_air_at(_dt.date(2026, m, d)) for m, d in ((10, 15), (7, 6), (9, 9)))
# ten days before Thanksgiving a holiday is near and eleven days before it is not; a week late in a year looks into the
# next year for New Year's Day, and one early in a year back to Christmas; a week that holds a 29 February
_air_10, _air_11, _air_dec, _air_jan, _air_leap = (_air_at(d) for d in (_dt.date(2026, 11, 16), _dt.date(2026, 11, 15), _dt.date(2026, 12, 27),
                                                                        _dt.date(2026, 1, 4), _dt.date(2028, 3, 2)))
_sh_leap = _made27(lambda: _excel26.for_reading(_air_leap, _tsa_days(first=_dt.date(2027, 1, 1), last=_dt.date(2028, 3, 2)))) or []
_xmas = _made27(lambda: _rd.air_travel(_Changed(_tsa_days(first=_dt.date(2024, 10, 1), last=_dt.date(2025, 12, 31)), cut={_tsa: _dt.date(2025, 12, 25)})))
checks.append(("no reading when the count is more than two weeks old, or a day of one of the three weeks is missing; a day after today is not read",
               _air_on(_dt.date(2026, 11, 6)) is None and _air_on(_dt.date(2026, 11, 7)) is not None and _rd.AIR_TRAVEL_MAX_AGE_DAYS == 14
               and _air_on(_dt.date(2026, 11, 7)).period == _dt.date(2026, 11, 7) and "in the seven days to 2026-11-07" in _air_on(_dt.date(2026, 11, 7)).context
               and all(_made27(lambda d=d: _rd.air_travel(_tsa_days(without=(d,)))) is None
                       for d in (_dt.date(2026, 11, 17), _dt.date(2025, 11, 15), _dt.date(2025, 11, 22), _dt.date(2026, 11, 15)))
               and _made27(lambda: _rd.air_travel(_tsa_days(without=(_dt.date(2026, 11, 14), _dt.date(2025, 11, 14), _dt.date(2025, 11, 23))))) == _air
               and _made27(lambda: _rd.air_travel(_tsa_days(last=_dt.date(2026, 11, 30)))) == _air and _rd.air_travel(_Editions({})) is None, ""))
checks.append(("the holidays travel gathers around stand on their own days, the same date a year before a 29 February is the 28th, and the sentence on the holiday follows how far each week ends from it",
               _rd.travel_holidays(2026) == {_dt.date(2026, 1, 1): "New Year's Day", _dt.date(2026, 5, 25): "Memorial Day", _dt.date(2026, 7, 4): "Independence Day",
                                             _dt.date(2026, 9, 7): "Labor Day", _dt.date(2026, 11, 26): "Thanksgiving Day", _dt.date(2026, 12, 25): "Christmas Day"}
               and _rd._year_before(_dt.date(2028, 2, 29)) == _dt.date(2027, 2, 28) and _rd._year_before(_dt.date(2026, 11, 21)) == _dt.date(2025, 11, 21)
               and None not in (_air_oct, _air_jul, _air_sep) and "holiday" not in _air_oct.context and _air_oct.period == _dt.date(2026, 10, 15)
               and _air_jul.context.endswith("A holiday is near these weeks (Independence Day). Only the same dates a year earlier stand as many "
                                             "days from each: that is the like-for-like comparison.")
               and _air_sep.context.endswith("(Labor Day). Neither week a year earlier stands as many days from each: both comparisons are distorted.")
               and _rd.AIR_TRAVEL_HOLIDAY_DAYS == 10 and clock.today() == _dt.date(2026, 11, 21)
               and None not in (_air_10, _air_11, _air_dec, _air_jan, _air_leap) and "(Thanksgiving Day)" in _air_10.context and "holiday" not in _air_11.context
               and "(Christmas Day, New Year's Day). Only the same dates" in _air_dec.context and "(Christmas Day, New Year's Day). Only the same dates" in _air_jan.context
               and _air_leap.period == _dt.date(2028, 3, 2) and len(_sh_leap) == 1 and len(_sh_leap[0].rows) == 23
               and [r.formula for r in _sh_leap[0].rows][8:17] == [f'=ES.Value("{_tsa}","{_dt.date(2027, 3, 4) - _dt.timedelta(days=k)}")' for k in range(9)]
               and [r.formula for r in _sh_leap[0].rows][17:19] == ["=AVERAGE(B11:B17)", "=AVERAGE(B9:B15)"],
               str((_air_sep and _air_sep.context[-160:], _air_dec and _air_dec.context[-150:], [r.formula for s in _sh_leap for r in s.rows][8:19]))))
checks.append(("every change of the reading has 'change' in its name, its counts carry the reading's unit and its percents none, and it rebuilds from its key and from no other",
               _air is not None and all(("change" in k) == (k not in ("last_day", "week_average", "week_average_year_before_same_dates", "week_average_year_before_same_weekdays"))
                                        for k in _air.values)
               and _rd.default_units(_air) == {k: "persons" for k in _air.values if "pct" not in k}
               and _rd.compute(_tsa_days(), "air_travel:us") == _air and _rd.compute(_tsa_days(), "air_travel:eu") is None and _rd.compute(_tsa_days(), "air_travel") is None,
               str(_air and _rd.default_units(_air))))
_tool_air = _made27(lambda: _agent.get_air_travel(_ctx27(_tsa_days())))
try:
    _agent.get_air_travel(_ctx27(_Editions({})))
    _none_air = "answered"
except _Retry as _e28:
    _none_air = str(_e28)


def _sent_to(name, sid, tool):
    """Whether a tool refuses `sid` in each argument that names a series and points to `tool`."""
    return _made27(lambda: _taken27(name, sid, tool)) == "sent on"


checks.append(("the tool gives that reading and says in plain words when there is none; every other tool that takes a series refuses TSA's and points to it, as it does for the outlook's editions",
               _tool_air is not None and _air is not None and _tool_air == _air.model_copy(update={"value_units": _rd.default_units(_air)})
               and _none_air == "TSA's checkpoint numbers are more than two weeks old, or a day of the three weeks compared is missing."
               and all(_sent_to(n, "TSA.PASSENGERS.D", "get_air_travel") and _sent_to(n, "tsa.passengers.d", "get_air_travel")
                       and _sent_to(n, "STEO_EDITIONS.BREPUUS.2027.M", "get_eia_outlook") and not _sent_to(n, "PET.RWTC.D", "get_air_travel") for n in _took27)
               and list(_src.READ_BY_ID_ONLY) == ["STEO_EDITIONS", "TSA"] and [v[0] for v in _src.READ_BY_ID_ONLY.values()] == ["get_eia_outlook", "get_air_travel"]
               and all(v[0] in _tools27 for v in _src.READ_BY_ID_ONLY.values()) and "TSA" not in _src.DATASETS and len(_tools27) == 50,
               str((_none_air, len(_tools27), [n for n in _took27 if not _sent_to(n, "TSA.PASSENGERS.D", "get_air_travel")]))))
# A problem that stands in a CAVEAT: the send-back says so, and the kept draft holds its caveats (the paid check of
# 27 Dec 2026: "the two years compared" in a caveat, the model rewrote its summary four times, the question ran out,
# and no kept text held the cause).
def _draft28(summary, caveats=()):
    """(what the output check answered, the last kept draft) for a draft on the air travel reading."""
    ctx = _ctx27(_tsa_days())
    _agent.get_air_travel(ctx)
    try:
        _agent.grounded(ctx, DeskAnswer(facts=[], cites=[_air.key], summary=summary, caveats=list(caveats)))
        return "", (ctx.deps.sent_back or [None])[-1]
    except _Retry as e:
        return str(e), (ctx.deps.sent_back or [None])[-1]


_true28 = (f"TSA screened an average of {_air.values['week_average']:,.0f} people a day in the seven days to {_air.period}, "
           f"a rise of {_air.values['change_pct_on_same_weekdays']:.2f}% on the same weekdays a year earlier.") if _air else ""
_two28 = "The holiday sits on different days in the two years compared."
_win28 = "Over the last two years air travel has grown."
_ok28, _cav28, _sum28 = (_made27(lambda s=s, c=c: _draft28(s, c)) or ("raised", None)
                         for s, c in ((_true28, [_two28]), (_true28, [_two28, _win28]), (_true28 + " " + _win28, [_two28])))
checks.append(("a caveat on the two years compared passes; a window in a caveat is sent back as standing in a caveat, and the kept draft holds its caveats; "
               "one in the summary is not said of a caveat",
               _ok28 == ("", None)
               and "window of 2 years" in _cav28[0] and "are in your caveats, not in the summary" in _cav28[0]
               and (_cav28[1] or {}).get("caveats") == [_two28, _win28] and (_cav28[1] or {}).get("summary") == _true28
               and "window of 2 years" in _sum28[0] and "in your caveats" not in _sum28[0] and (_sum28[1] or {}).get("caveats") == [_two28]
               and _agent.SENT_BACK_CAVEATS == 6 and _agent.SENT_BACK_CAVEAT == 400,
               str((_ok28, _cav28, _sum28))[:900]))
# A fact typed for a series that is read by its own tool alone is left out, not read from the data (the live answers
# of 27 Dec 2026: TSA's one day against a week before, and a 2027 forecast as a fact dated 2026-12-01).
def _typed29(src, call, sid, lookback, summary, cite):
    """(the facts the output check keeps, its record of repeats, what it answered) for a draft with a typed fact."""
    ctx = _ctx27(src)
    call(ctx)
    typed = _Fact(series_id=sid, name="typed", units="typed", latest_period=_dt.date(2026, 11, 21), latest_value=1.0, lookback_days=lookback)
    try:
        out = _agent.grounded(ctx, DeskAnswer(facts=[typed], cites=[cite], summary=summary))
        return [f.series_id for f in out.facts], list(ctx.deps.repeats), ""
    except _Retry as e:
        return None, list(ctx.deps.repeats), str(e)


_tf_air = _made27(lambda: _typed29(_tsa_days(), _agent.get_air_travel, "TSA.PASSENGERS.D", 7, _true28, _air.key)) or (None, [], "raised")
_tf_low = _made27(lambda: _typed29(_tsa_days(), _agent.get_air_travel, "tsa.passengers.d", None, _true28, _air.key)) or (None, [], "raised")
_tf_ed = _made27(lambda: _typed29(_eds, lambda c: _agent.get_eia_outlook(c, "brent", None), "STEO_EDITIONS.BREPUUS.2027.M", None,
                                  "EIA's outlook has a forecast for Brent.", _tool27.key)) or (None, [], "raised")
checks.append(("a fact typed for a series that is read by its own tool alone is left out with a line in the record, in any case of letters, "
               "for TSA and for the outlook's editions; the answer passes without it",
               _tf_air[0] == [] and _tf_air[2] == "" and _tf_air[1] == ["TSA.PASSENGERS.D (lookback 7): dropped, the series is read by get_air_travel alone"]
               and _tf_low[0] == [] and _tf_low[2] == "" and "read by get_air_travel alone" in "".join(_tf_low[1])
               and _tf_ed[0] == [] and _tf_ed[2] == "" and _tf_ed[1] == ["STEO_EDITIONS.BREPUUS.2027.M (lookback None): dropped, the series is read by get_eia_outlook alone"],
               str((_tf_air, _tf_low, _tf_ed))[:700]))
checks.append(("the frozen source holds TSA's series and reads it by its ID, and no search finds it",
               source.meta(_tsa) is not None and len(source.history(_tsa)) > 800
               and [h.series_id for q in ("TSA", "checkpoint travel numbers", source.meta(_tsa).name, "people screened") for h in source.search(q, limit=50)
                    if h.series_id.startswith("TSA.")] == [] and _made27(lambda: _rd.air_travel(source)) is not None, str(source.meta(_tsa))))
_sh_air = _made27(lambda: _excel26.for_reading(_air, _tsa_days())) or []
_f_air = [r.formula for s in _sh_air for r in s.rows]
_moved_air = _tsa_days(more={_dt.date(2026, 11, 18): 7_000.0})
_close27 = lambda sheet, src: bool(_made27(lambda: all(abs(a - b.value) < 1e-5 for a, b in zip(_excel26.evaluate(sheet, src), sheet.rows, strict=True))))  # noqa: E731
_get_air = lambda day: f'=ES.Value("{_tsa}","{day}")'  # noqa: E731
checks.append(("its sheet fetches the seven days to the reading's date, the newest first so that it is the tab's date, and each day of the two weeks a year earlier once; each mean is an AVERAGE and each change comes from two cells; the cells give the reading's values from the data, and no longer when a day's count is changed",
               len(_sh_air) == 1 and len(_f_air) == 22
               and _f_air[:8] == [_get_air(_dt.date(2026, 11, 21) - _dt.timedelta(days=k)) for k in range(7)] + ["=AVERAGE(B1:B7)"]
               and _f_air[8:16] == [_get_air(_dt.date(2025, 11, 22) - _dt.timedelta(days=k)) for k in range(8)]
               and _f_air[16:] == ["=AVERAGE(B10:B16)", "=AVERAGE(B9:B15)", "=B8-B17", "=(B8-B17)/ABS(B17)*100", "=B8-B18", "=(B8-B18)/ABS(B18)*100"]
               and [round(r.value, 6) for r in _sh_air[0].rows[16:]] == [1_930_000.0, 1_940_000.0, 100_000.0, 5.181347, 90_000.0, 4.639175]
               and len(set(_f_air)) == 22 and _excel26.tab_date(_sh_air[0]) == "2026-11-21"
               and _close27(_sh_air[0], _tsa_days()) and not _close27(_sh_air[0], _moved_air)
               and _made27(lambda: _excel26.for_reading(_air, _tsa_days(without=(_dt.date(2025, 11, 18),)))) == [], str(_f_air[8:])))
checks.append(("nothing in the air travel section raised an error where a reading, a tool's answer or a sheet was expected", _raised27 == [], str(_raised27)))

# 31. the first batch from the adviser's answer review of the live site (27 Dec 2026; ideas 453, 454, 457, 459).
# (a) A window on a nearby month that is weeks old is refused when the same market's continuous front month is in
# the lake, and the refusal names it (question 050: "the rolling correlation could not be computed"). The frozen
# data has no continuous WTI series, so here the frozen data is given one.
from es_agent import prose as _prose31  # noqa: E402


class _WithFront(_Changed):
    def meta(self, sid):
        return (_Hit(series_id=sid, name="WTI crude oil futures, continuous front", units="USD/bbl", frequency="D")
                if sid in self.put else super().meta(sid))


_m1, _front = "NYMEX.WTI.M1.D", "NYMEX.WTI.FRONT.D"
_long = [(_dt.date(2019, 1, 1) + _dt.timedelta(days=k), 60.0 + k % 9) for k in range((clock.today() - _dt.date(2019, 1, 1)).days + 1)]
_wf = _WithFront(source, put={_front: _long})
_first_m1 = source.history(_m1)[0][0]


def _why31(fn):
    try:
        fn()
    except ServerError as e:
        return str(e)
    return ""


_refusals31 = [_why31(lambda: engine.percentile(_wf, _m1, 3)), _why31(lambda: engine.history(_wf, _m1, 5)),
               _why31(lambda: engine.stats(_wf, _m1, 1)), _why31(lambda: engine.rolling_correlation(_wf, _m1, "PET.RBRTE.D", 3)),
               _why31(lambda: engine.correlation(_wf, [_m1, "PET.RBRTE.D"], 3))]
checks.append(("a window on the first WTI month is refused where the lake has the continuous front month, and the refusal names it: 5 tools",
               all(f"{_m1} begins on {_first_m1}" in w and f"ask again with {_front}" in w for w in _refusals31), str(_refusals31)[:400]))
checks.append(("the continuous front month itself answers, with no caveat on a shorter history",
               (_made27(lambda: engine.history(_wf, _front, 5)) or _NS(counter="x", title="")).counter == ""
               and "last 5 years" in (_made27(lambda: engine.history(_wf, _front, 5)) or _NS(title="")).title, ""))
_no_front = _made27(lambda: engine.history(source, _m1, 5))
checks.append(("without that series in the lake the first month answers as before, with the caveat on its shorter history",
               _no_front is not None and _no_front.counter.startswith(f"Shorter history: {_m1} begins on {_first_m1}"), str(_no_front)[:200]))
_as_short = _WithFront(source, put={_front: [(d, v) for d, v in _long if d >= _first_m1 - _dt.timedelta(days=10)]})
checks.append(("a continuous series that is no longer than the first month is not what the model is sent to",
               _why31(lambda: engine.history(_as_short, _m1, 5)) == "", _why31(lambda: engine.history(_as_short, _m1, 5))))
checks.append(("a spread of two months of one curve is not sent to the continuous series (a spread there is not like for like)",
               _front not in _why31(lambda: engine.spread_stats(_wf, _m1, "NYMEX.WTI.M12.D", 3))
               and _front not in _why31(lambda: engine.spread_stats(_wf, "NYMEX.HO.M1.D", "NYMEX.RBOB.M1.D", 3)), ""))
checks.append(("a request that is built again is not refused: an answer given before the rule still checks",
               _front not in _why31(lambda: engine.REBUILD["history"](_wf, {"series": _m1, "start": str(clock.today() - _dt.timedelta(days=5 * 366)), "end": str(clock.today())})), ""))
# (b) a reading whose history is shorter than the window asked for says the span it has in its title, and its caveat
# is in the form the answer check reads (question 043: "near its three-year norm" of 388 days)
_ho = _made27(lambda: engine.spread_stats(source, "NYMEX.HO.M1.D", "NYMEX.RBOB.M1.D", 3))
_cut31 = _prose31.SHORTER.search(_ho.counter) if _ho else None
checks.append(("a spread over 18 days of history: the title says the days it has and the years asked for, the caveat is read by the check, and it says that so short a stretch is not what is usual",
               _ho is not None and _cut31 is not None and (_cut31["first"], _cut31["days"], _cut31["years"]) == ("2026-11-02", "18", "3")
               and _ho.title.endswith("since 2026-11-02 (18 days, not the 3 years asked for)") and "last 3 years" not in _ho.title
               # its text gives the window the figures are over, and the day the window asked for began is not in it
               and _ho.context.startswith("Window 2026-11-02 to 2026-11-20. ") and _ho.request["body"]["start"] not in _ho.context
               and "under half the window asked for" in _ho.counter, f"{_ho.title if _ho else None} | {_ho.counter if _ho else None}"))
_full31 = _made27(lambda: engine.spread_stats(source, "PET.RBRTE.D", "PET.RWTC.D", 3))
checks.append(("a reading that has its whole window keeps its title and has no such caveat",
               _full31 is not None and _full31.title.endswith("against its own history, last 3 years") and "Shorter history" not in _full31.counter,
               str(_full31)[:200]))
checks.append(("a history a little shorter than asked gets the caveat without the sentence on what is usual, and one under half gets it",
               "under half" not in _rd.shorter_text("X.D", _dt.date(2019, 1, 1), _dt.date(2026, 12, 20), 10, "these figures")
               and "under half" in _rd.shorter_text("X.D", _dt.date(2025, 12, 1), _dt.date(2026, 12, 24), 3, "these figures")
               and (_m31 := _prose31.SHORTER.search(_rd.shorter_text("X.D", _dt.date(2019, 1, 1), _dt.date(2026, 12, 20), 10, "its percentile, low, high and average"))) is not None
               and (_m31["first"], _m31["days"], _m31["years"]) == ("2019-01-01", "2910", "10"),
               _rd.shorter_text("X.D", _dt.date(2019, 1, 1), _dt.date(2026, 12, 20), 10, "its percentile, low, high and average")))
_own31 = _made27(lambda: _rd.percentile(source, "ICE.BRENT.M12.D", 3))
_own_cut31 = _prose31.SHORTER.search(_own31.counter) if _own31 else None
checks.append(("the Librarian's own percentile writes the same caveat, read by the same pattern",
               _own_cut31 is not None and (_own_cut31["first"], _own_cut31["years"]) == ("2025-12-01", "3")
               and f"({_own_cut31['days']} days, not the 3 years asked for)" in _own31.title and "under half the window asked for" in _own31.counter,
               str(_own31.counter if _own31 else None)))
# (c) a standing report is dated by its rows (questions 022 and 039: the week's stocks "as of 2026-12-22")
_wk31 = _made27(lambda: engine.report(source, "eia_weekly"))
_dates31 = "Dates: Stocks and Supply dated 2026-11-13; Retail prices dated 2026-11-16; Spot prices dated 2026-11-17. Give a figure the date of its own section."
checks.append(("the petroleum report's title gives each section's date, and its text says them before the lede",
               _wk31 is not None and _wk31.title == ("US weekly petroleum, standing report: Stocks and Supply dated 2026-11-13; Retail prices "
                                                     "dated 2026-11-16; Spot prices dated 2026-11-17")
               and _dates31 in _wk31.context and _wk31.context.index(_dates31) < _wk31.context.index("Lede:")
               and str(_wk31.period) == "2026-11-17", f"{_wk31.title if _wk31 else None} | {_wk31.context[:300] if _wk31 else None}"))
checks.append(("a report whose sections share their dates keeps the one date in its title and has no such sentence",
               cot.title == "Commitments of traders, standing report as of 2026-12-16" and "Dates:" not in cot.context, cot.title))
checks.append(("the rows' dates by section: one pair a date, a section with several dates gives the first and last, a row without a date is passed over",
               engine._report_dates([{"section": "A", "period": "2026-12-18"}, {"section": "B", "period": "2026-12-18"}, {"section": "C", "period": "20261222"},
                                     {"section": "D", "period": "2026-12-18"}, {"section": "D", "period": "2026-12-23"}, {"section": "E", "period": ""}])
               == [("A and B", "2026-12-18"), ("C", "2026-12-22"), ("D", "2026-12-18 to 2026-12-23")], ""))
_crude31 = _wk31.values.get("Crude oil (excl. SPR).value") if _wk31 else None
_a31 = DeskAnswer(facts=[], readings=[_wk31], cites=[_wk31.key], summary=f"US commercial crude stocks were {_crude31:,.0f} thousand barrels in the week ending 2026-11-13.")
checks.append(("a sentence that dates the week's stocks by their own section passes the answer check",
               not (metrics.untraceable_numbers(_a31) + metrics.direction_problems(_a31)), str(metrics.untraceable_numbers(_a31) + metrics.direction_problems(_a31))))
# (d) a caveat of the model's that a caveat written by code already says is left out (questions 001, 002, 018, 043)
_code31 = ["Counted from broadcast positions: PORTWATCH.HORMUZ.TANKERS.D counts ships by the positions they broadcast over AIS (IMF PortWatch).",
           "Shorter history: ICE.BRENT.M12.D begins on 2025-12-01, so these figures are taken over the 388 days since then, not over 3 years.",
           "Next scheduled release: EIA Weekly Petroleum Status Report, on 2026-12-30 (updates PET.WGTSTUS1.W)."]
_out31 = ["The PortWatch count comes from positions ships broadcast over AIS; tankers that switch AIS off are not in it.",
          "Vessels that go dark are not counted.",
          "The M12 contract begins on 2025-12-01, so the three-year statistics cover the 388 days since then rather than the full three years.",
          "The stock figure is the latest weekly value, dated 2026-12-18; a later EIA report may have been published since.",
          "Newer data may be available from the publisher."]
_stay31 = ["The weekly UKMTO tanker figure covers a different period from the daily PortWatch figures.",
           "The twelfth month's history starts on 2025-12-01.",
           "The spread statistics describe the window's history, not a forecast of where the gap will go.",
           "Refiners may have been running hard, which the data does not show.",
           "The figures may be revised in later reports.",
           "The weekly data may have been revised since it was first published.",
           # the reviewer's six, each dropped by the first form of the rule (27 Dec 2026): each adds something
           "All 388 days since 2025-12-01 fall inside the disruption, so even that span is not a normal market.",
           "The spread over the 388 days since 2025-12-01 ranged from -0.37 to 42.29.",
           "A report on Chinese crude stocks may be available elsewhere, but the lake does not hold one.",
           "Weekly figures are revised later, and revised data may be released in EIA's monthly supply report.",
           "These figures may be out of date for the holiday week, when refiners run differently.",
           "Ships that broadcast a false position near Iran are counted where they say they are, so the Hormuz count may be high.",
           # and near misses of each shape: a number of its own, a second date, no word that the ship is not counted
           "UKMTO corroborated 33 vessels where the AIS count was 3, so ships with AIS off are not counted.",
           "The M12 contract begins on 2025-12-01, 388 days before 2026-12-24, so the rank is not over three years.",
           "Ships with AIS switched off are a known feature of this strait.",
           "The M12 contract begins on 2025-12-01, so the 3-year rank covers 388 days and the gap of 15.69 is ranked over those.",
           "The newer figures may be out of line with the weekly ones.",
           "The rank covers 388 days to 2026-12-24, not three years.",
           "The seasonal comparison uses only the five prior years for the same week, so it is a short baseline."]
checks.append(("five caveats that code's own caveats already say are left out, each for its reason",
               all(_prose31.said_by_code(c, _code31) for c in _out31), str([c for c in _out31 if not _prose31.said_by_code(c, _code31)])))
checks.append(("nineteen caveats that add something stay, the reviewer's six among them", not any(_prose31.said_by_code(c, _code31) for c in _stay31),
               str([(c, _prose31.said_by_code(c, _code31)) for c in _stay31 if _prose31.said_by_code(c, _code31)])))
checks.append(("without code's caveat on the same point each of the five stays: nothing is dropped on its words alone",
               not any(_prose31.said_by_code(c, ["Not like for like: one series is a future and the other a spot price."]) for c in _out31), ""))
# (e) the signals reading's list of what was not evaluated, whole where the reading leads the answer and short beside
# another (question 011: a diesel answer told that ten European signals were not computed)
_sig31 = _Reading(key="signals:live", title="The server's signals and contradictions, live", period=clock.today(), units="as each metric", series_ids=[],
                  values={}, counter=("Not evaluated: 12 of the server's 72 signals had no value for their metric in its snapshot. The snapshot did "
                                      "not compute the metric of eu_oil_stocks_tight, nl_stocks_tight: for these, absence from what fires is not an "
                                      "all-clear. 7 of its 23 contradictions need one of these signals and were not tested."))
_other31 = _Reading(key="seasonal:PET.WDISTUS1.W:5", title="t", period=clock.today(), units="u", series_ids=[], values={}, counter="A caveat of its own.")
_beside31 = _agent.short_of_side_signals(_sig31, "Is diesel tight in the US right now?")
checks.append(("under a question that is not about the signals their caveat keeps its count and its warning and names no signal; under one about "
               "what fires, the regime or the patterns, or with no question given, it is whole; another reading's caveat is untouched",
               _beside31 == "Not evaluated: 12 of the server's 72 signals had no value for their metric in its snapshot: for those, absence from what fires is not an all-clear."
               and "eu_oil_stocks_tight" not in _beside31 and "absence from what fires is not an all-clear" in _beside31
               and _agent.short_of_side_signals(_sig31, "Has TTF followed storage down?") == _beside31
               and all(_agent.short_of_side_signals(_sig31, q) == _sig31.counter for q in (
                   "Which signals and contradictions are firing?", "What regime is the oil market in?", "Is any pattern close to firing?",
                   "What was not evaluated?", None))
               and _agent.short_of_side_signals(_other31, "Is diesel tight?") == _other31.counter
               # another reading's caveat that happens to open with the same two words is another reading's, and whole
               and _agent.short_of_side_signals(_Reading(key="report:eia_weekly", title="t", period=clock.today(), units="u", series_ids=[], values={},
                                                         counter="Not evaluated: two rows. They are named here."), "Is diesel tight?") == "Not evaluated: two rows. They are named here.",
               _beside31))
# (f) a record's count of the episodes that do not overlap, given as the sample in a caveat, is not kept (question 038:
# "69% of 16 episodes" in the summary and "the three-month sample is 14 non-overlapping episodes" in a caveat)
_rec31 = _Reading(key="record:crude_undersupplied", title="What followed the earlier times", period=clock.today(), units="percent", series_ids=[],
                  values={"episode_count": 17.0, "after_3m.median_change_pct": 3.1, "after_3m.usual_median_change_pct": 2.02,
                          "after_3m.higher_share_pct": 69.0, "after_3m.episode_count": 16.0, "after_3m.separate_count": 14.0})
_ans31 = DeskAnswer(facts=[], readings=[_rec31], cites=[_rec31.key],
                    summary="After three months the median change was +3.10% against a usual +2.02%, higher in 69% of 16 episodes.",
                    caveats=["The three-month sample is 14 non-overlapping episodes, so the results rest on small numbers.",
                             "Of the 16 episodes scored over three months, 14 episodes do not overlap.",
                             "The record measures the WTI spot price, not Brent."])
checks.append(("of three caveats on a record the one that gives the count apart as the sample is left out, and the one that gives both counts stays",
               _prose31.clean_caveats(_ans31) == _ans31.caveats[1:], str(_prose31.clean_caveats(_ans31))))
# (g) the same through the output check itself: the draft's caveat that repeats code's is not in the answer, the
# other is, and code's own stands; and the answer's caveats carry the signals' short form beside another reading
def _through31():
    ctx = _ctx27(source)
    r = _agent.get_spread_stats(ctx, "NYMEX.HO.M1.D", "NYMEX.RBOB.M1.D", 3)
    out = _agent.grounded(ctx, DeskAnswer(facts=[], cites=[r.key], summary="The heating oil minus RBOB spread is at the 6.67 percentile of the 18 days since 2026-11-02.",
                                          caveats=["The first heating oil month begins on 2026-11-02, so the statistics cover 18 days rather than three years.",
                                                   "The statistics describe the window's history, not where the spread will go."]))
    return out.caveats


_caveats31 = _made27(_through31) or []
checks.append(("through the output check: the caveat that repeats code's caveat on the shorter history is gone, the other stays, code's own stands once",
               "The statistics describe the window's history, not where the spread will go." in _caveats31
               and not [c for c in _caveats31 if c.startswith("The first heating oil month")]
               and len([c for c in _caveats31 if c.startswith("Shorter history: NYMEX.HO.M1.D begins on 2026-11-02")]) == 1, str(_caveats31)[:500]))
_cc_beside31 = _made27(lambda: _agent.code_caveats(source, DeskAnswer(facts=[], readings=[_sig31, _other31], cites=[], summary="x"), "Is diesel tight?")) or []
_cc_leads31 = _made27(lambda: _agent.code_caveats(source, DeskAnswer(facts=[], readings=[_other31, _sig31], cites=[], summary="x"), "Which signals fire?")) or []
checks.append(("the caveats code writes for an answer hold the signals' short form under a question on another subject, wherever the reading stands, "
               "and the whole list under a question on the signals",
               _beside31 in _cc_beside31 and _sig31.counter not in _cc_beside31 and "A caveat of its own." in _cc_beside31
               and _sig31.counter in _cc_leads31 and _beside31 not in _cc_leads31, str(_cc_beside31)[:300]))
def _signals_under31(question):
    ctx = _NS24(deps=_agent.Deps(source=source), tool_call_id="t", prompt=question)
    r = _agent.get_signals(ctx)
    out = _agent.grounded(ctx, DeskAnswer(facts=[], cites=[r.key], summary="The signals were read."))
    return [c for c in out.caveats if c.startswith("Not evaluated: ")]


# (under a question on what fires the output check first asks for the second look, so that half is held on the
# caveats themselves, above)
_ne_side31 = _made27(lambda: _signals_under31("Is this a mild winter for heating demand?")) or []
checks.append(("through the output check, by the question asked: the signals' list of what was not evaluated is short under a question on the winter",
               len(_ne_side31) == 1 and _ne_side31[0].endswith("in its snapshot: for those, absence from what fires is not an all-clear.") and "The snapshot did not compute" not in _ne_side31[0],
               str(_ne_side31)))
# (i) the forming reading's patterns view takes a subject (the paid check of 27 Dec 2026: asked about "gas", the pattern
# on the gas price and storage was one of two the text had no room for, and the answer could not say whether it fires)
_fp31 = {a: _made27(lambda a=a: engine.forming(source, "patterns", a)) for a in ("cushing", "gasoline", "gas", "zebra")}
_fp_plain31 = _made27(lambda: engine.forming(source))
checks.append(("the patterns about a subject are named with their state after the counts, by whole words: cushing one that fires, gasoline four, gas none",
               all(_fp31.values()) and "About 'cushing': forced_storage_build (firing)." in _fp31["cushing"].context
               and "About 'gasoline': refiner_margin_trap (off); gasoline_overhang (off); crude_build_products_at_lows (off); high_runs_low_gasoline (one condition short)." in _fp31["gasoline"].context
               and "No pattern of the catalogue is about 'gas'." in _fp31["gas"].context and "No pattern of the catalogue is about 'zebra'." in _fp31["zebra"].context
               and _fp31["cushing"].context.index("About 'cushing'") < _fp31["cushing"].context.index("Firing:"),
               str({a: (r.context[:260] if r else None) for a, r in _fp31.items()})))
_fr31 = _made27(lambda: engine.forming(source, "patterns", "freight"))
_at31 = lambda r, n: r.context.index(f"One condition short: {n}") if r is not None and f"One condition short: {n}" in r.context else -1  # noqa: E731
checks.append(("the subject's pattern is written out before the others: asked about freight, the pattern with the freight condition comes first, where without a subject it is the third",
               0 <= _at31(_fr31, "supply_shock_signature") < _at31(_fr31, "high_runs_low_gasoline") < _at31(_fr31, "cold_snap_low_distillate")
               and 0 <= _at31(_fp_plain31, "high_runs_low_gasoline") < _at31(_fp_plain31, "cold_snap_low_distillate") < _at31(_fp_plain31, "supply_shock_signature"),
               str([(n, _at31(_fr31, n), _at31(_fp_plain31, n)) for n in ("supply_shock_signature", "high_runs_low_gasoline", "cold_snap_low_distillate")])))
checks.append(("its key and title carry the subject, its request builds the same reading again, and without a subject the reading is as it was",
               all(_fp31.values()) and _fp31["cushing"].key == "forming:patterns:cushing" and _fp31["cushing"].title.endswith("; those about cushing first")
               and _fp31["cushing"].request["body"] == {"view": "patterns", "about": "cushing"}
               and _made27(lambda: engine.REBUILD["forming"](source, _fp31["cushing"].request["body"]).context) == _fp31["cushing"].context
               and _fp_plain31 is not None and _fp_plain31.key == "forming:patterns" and "About '" not in _fp_plain31.context
               and _fp_plain31.request["body"] == {"view": "patterns"}, str(_fp31["cushing"].request if _fp31["cushing"] else None)))
checks.append(("a subject's reading is checked for age and told its next release on the series of that subject's patterns alone; a word that names no pattern leaves them all",
               all(_fp31.values()) and _fp31["cushing"].series_ids == ["ICE.BRENT.M1.D", "ICE.BRENT.M12.D", "PET.W_EPC0_SAX_YCUOK_MBBL.W"]
               and _fp_plain31 is not None and _fp31["zebra"].series_ids == _fp_plain31.series_ids and len(_fp_plain31.series_ids) > 20,
               str(_fp31["cushing"].series_ids if _fp31["cushing"] else None)))
# (h) what the model is told (the sixth finding: the server's own reading for the question went unused in five of the
# fifty answers; and one line for each of the rules above, so that a first draft meets them)
checks.append(("the instructions send three kinds of question to the signals and the forming reading first, name the continuous front month, "
               "and say the span, the report's dates, the record's two counts and the caveats code writes",
               all(x in _agent.INSTRUCTIONS for x in (
                   "For them read get_signals (what\n  fires now) and get_forming (what is one condition short, and how far off) first",
                   "what kind of move this is", "what to watch or what matters now: call get_watch and get_forming together",
                   "one thing set against another", "call get_forming with `about` set to the subject",
                   "use the continuous front month\n  NYMEX.WTI.FRONT.D", "never the years asked for",
                   "carry the date of their own section", "give the number that do not overlap only beside it",
                   "do not guess that a later report \"may have been published\"")), ""))
checks.append(("nothing in the answer review's section raised an error where a reading was expected", _raised27 == [], str(_raised27)))

# 32. a scorecard line reads the measure the server's rule names (28 Dec 2026). The server's refinery_strong and
# refinery_weak were "utilisation above 92%" and "below 85%", lines that follow the season, and are to read utilisation
# against the same week of the ten prior years (refinery_util_pctl; at or above all ten, below all ten). The scorecard
# printed the level, refinery_util, beside the rule's thresholds: on the day the server changed it would have said
# "96.9 ... tight when above 90". The frozen catalogue has the old rule, so the new one is put over it here.
_SEASONAL32 = {"refinery_strong": {"key": "refinery_util_pctl", "op": ">", "threshold": 90, "norm": 110},
               "refinery_weak": {"key": "refinery_util_pctl", "op": "<", "threshold": 10, "norm": -10}}
_HINT32 = {"handler": "seasonal", "series_ids": ["PET.WPULEUS3.W"], "transform": "seasonal_percentile", "window_days": None,
           "extras": {"lookback_years": 10, "min_years": 10}, "status": "ready"}


class _OtherMeasure:
    """The frozen source with the server's two refinery rules on another measure, and that measure in its snapshot."""

    def __init__(self, inner, key="refinery_util_pctl", value=100.0, level=True):
        self.inner, self.key, self.value, self.level = inner, key, value, level

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def snapshot(self):
        snap = self.inner.snapshot()
        metrics = {**snap["metrics"], self.key: self.value}
        if not self.level:
            metrics.pop("refinery_util", None)
        return {**snap, "metrics": metrics}

    def action(self, name, body=None):
        if name == "derived_signals" and "metrics" in (body or {}):
            # the frozen source answers the evaluation of ITS snapshot's metrics: asked with those, so the verdicts are
            # the recorded ones (refinery_strong fires in the recording, as it does on the percentile of 100 here)
            body = {**body, "metrics": {k: v for k, v in self.inner.snapshot()["metrics"].items() if engine._num(v) is not None}}
        doc = self.inner.action(name, body)
        if name == "derived_signals" and (body or {}).get("schema"):
            label = "US refinery utilization, percentile against the same week of the ten prior years"
            return {**doc, "schema": {**doc["schema"], **{sig: {**doc["schema"][sig], **spec, "key": self.key, "label": label, "source_hint": _HINT32}
                                                          for sig, spec in _SEASONAL32.items()}}}
        return doc


_raised32 = []


def _made32(fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 - a control must name the line, not stop the file
        _raised32.append(f"{type(e).__name__}: {e}")
        return None


_ev_old32 = _made32(lambda: _readings.evidence(source, "crude_tightness"))
_ev32 = _made32(lambda: _readings.evidence(_OtherMeasure(source), "crude_tightness"))
_level32 = source.snapshot()["metrics"].get("refinery_util")
_ctx32, _ctx_old32 = (_ev32.context if _ev32 else ""), (_ev_old32.context if _ev_old32 else "")
checks.append(("on the frozen catalogue (the rule on the level) the refinery line is as it was: the level beside its own thresholds",
               _ev_old32 is not None and f"US refinery utilisation, percent of capacity: {round(_level32, 2):g} (" in _ctx_old32
               and "tight when above 92 (refinery_strong); loose when below 85 (refinery_weak)" in _ctx_old32
               and "metric.refinery_util_pctl" not in _ev_old32.values and "percentile against the same week" not in _ctx_old32,
               _ctx_old32[:400]))
checks.append(("when the server's rule reads the percentile, the line's figure is the percentile, beside the percentile's thresholds",
               _ev32 is not None and "US refinery utilisation, percentile against the same week of the ten prior years: 100 (" in _ctx32
               and "tight when above 90 (refinery_strong); loose when below 10 (refinery_weak)" in _ctx32
               and _ev32.values.get("metric.refinery_util_pctl") == 100.0 and _ev32.values.get("refinery_strong.threshold") == 90.0
               and _ev32.values.get("refinery_weak.threshold") == 10.0, _ctx32[:600]))
checks.append(("the level is said beside it as a figure of its own, and nowhere beside a threshold: no \"92\", no \"85\", and never the level before \"tight when above 90\"",
               _ev32 is not None and f"; US refinery utilisation, percent of capacity: {round(_level32, 2):g}; scored by the server's signals" in _ctx32
               and _ev32.values.get("metric.refinery_util") == _level32
               and "above 92" not in _ctx32 and "below 85" not in _ctx32
               and f"percent of capacity: {round(_level32, 2):g} (" not in _ctx32, _ctx32[:600]))
_ev_bare32 = _made32(lambda: _readings.evidence(_OtherMeasure(source, level=False), "crude_tightness"))
checks.append(("without the level in the snapshot the line stands on the percentile alone",
               _ev_bare32 is not None and "percentile against the same week of the ten prior years: 100 (" in _ev_bare32.context
               and "percent of capacity" not in _ev_bare32.context and "metric.refinery_util" not in _ev_bare32.values, (_ev_bare32.context if _ev_bare32 else "")[:400]))
_ev_unknown32 = _made32(lambda: _readings.evidence(_OtherMeasure(source, key="refinery_runs_vs_plan", value=3.0), "crude_tightness"))
checks.append(("a rule on a measure this module has no words for leaves the line out, and the scorecard says nothing of refinery utilisation",
               _ev_unknown32 is not None and "refinery utilisation" not in _ev_unknown32.context.lower()
               and "refinery_utilisation_verdict" not in _ev_unknown32.values and "refinery_strong.threshold" not in _ev_unknown32.values,
               (_ev_unknown32.context if _ev_unknown32 else "")[:400]))
checks.append(("the verdict is the server's own evaluation on either measure, and the other five server lines are word for word the same",
               _ev32 is not None and _ev_old32 is not None
               and _ev32.values.get("refinery_utilisation_verdict") == _ev_old32.values.get("refinery_utilisation_verdict")
               and all(_ev32.values.get(f"{n}_verdict") == _ev_old32.values.get(f"{n}_verdict") and _ev32.values.get(f"metric.{k}") == _ev_old32.values.get(f"metric.{k}")
                       for n, _g, k, _t, _l, _w in _readings.SERVER_LINES if n != "refinery_utilisation"), ""))
checks.append(("line_measure: the listed measure while the rules name it or name none, a known other one, None for an unknown one or for two rules on two measures",
               _readings.line_measure({}, "refinery_utilisation", "refinery_util", "refinery_strong", "refinery_weak", "w") == ("refinery_util", "w")
               and _readings.line_measure({"refinery_strong": {"key": "refinery_util"}, "refinery_weak": {"key": "refinery_util"}}, "refinery_utilisation", "refinery_util", "refinery_strong", "refinery_weak", "w") == ("refinery_util", "w")
               and _readings.line_measure(_SEASONAL32, "refinery_utilisation", "refinery_util", "refinery_strong", "refinery_weak", "w")
               == ("refinery_util_pctl", "US refinery utilisation, percentile against the same week of the ten prior years")
               and _readings.line_measure({"refinery_strong": {"key": "x"}, "refinery_weak": {"key": "x"}}, "refinery_utilisation", "refinery_util", "refinery_strong", "refinery_weak", "w") is None
               and _readings.line_measure({"refinery_strong": {"key": "refinery_util_pctl"}, "refinery_weak": {"key": "refinery_util"}}, "refinery_utilisation", "refinery_util", "refinery_strong", "refinery_weak", "w") is None
               and _readings.line_measure(_SEASONAL32, "crack", "crack_321_z", "crack_extreme", None, "w") == ("crack_321_z", "w"), ""))
# the table under a contradiction that fires: its "reads", "ends when" and count are those of the rule the server has
from es_agent import contradictions as _c32  # noqa: E402

_pair32 = ["high_runs_low_gasoline", "high_runs_weak_gasoline_supplied"]
_t_old32 = dict(map(tuple, [r for r in _c32.table(_pair32) if r[0] in _pair32]))
_all_old32 = " ".join(c for r in _c32.table(_pair32) for c in r)
_all_new32 = " ".join(c for r in _c32.table(_pair32, measures={"refinery_util_pctl", "gasoline_seasonal_pctl"}) for c in r)
checks.append(("on the rule that reads the level the table says \"above 92%\" and gives the counts taken on that rule, as before",
               "Refinery utilisation is above 92% while gasoline stocks" in _all_old32 and "Utilisation falls below 92%" in _all_old32
               and "it was true in 183 of them, in 23 separate episodes" in _all_old32 and "it was true in 9 of them, in 4 separate episodes" in _all_old32
               and _c32.table(_pair32, measures={"refinery_util", "gasoline_seasonal_pctl"}) == _c32.table(_pair32), _all_old32[:300]))
checks.append(("on the rule that reads the percentile the table names that rule and its own counts, and says \"92%\" only of the earlier line",
               "Refinery utilisation is at or above the same week of each of the ten prior years while gasoline stocks are below their seasonal range." in _all_new32
               and "Utilisation falls below the highest of the ten prior years for the week" in _all_new32
               and "In 1,364 weeks of data from 2000-11-03 to 2026-12-18 it was true in 20 of them, in 2 separate episodes" in _all_new32
               and "the last began in the week of 2026-06-12." in _all_new32 and "The first episode began in the week of 2022-09-30." in _all_new32
               # the second one leaves the server's catalogue with the new rule (never true on it): no words for it on
               # this measure, so if it were ever shown there its notes would be the old ones, said to be of the old line
               and "high_runs_weak_gasoline_supplied" not in _c32.ON_MEASURE["refinery_util_pctl"]
               and "183" not in _all_new32 and "with the earlier fixed line of 92%" in _all_new32
               and "92%" not in " ".join(c for r in _c32.table(_pair32[:1], measures={"refinery_util_pctl"}) for c in r).replace("with the earlier fixed line of 92%", ""),
               _all_new32[:900]))
checks.append(("the explanations and what separates them are the same on either rule, and a contradiction without words for a measure keeps its own",
               [r for r in _c32.table(_pair32) if r[0].startswith(("Explanation", "What separates"))]
               == [r for r in _c32.table(_pair32, measures={"refinery_util_pctl"}) if r[0].startswith(("Explanation", "What separates"))]
               and _c32.table(["cold_snap_low_distillate"], measures={"refinery_util_pctl"}) == _c32.table(["cold_snap_low_distillate"])
               and _c32.record("high_runs_low_gasoline") != _c32.record("high_runs_low_gasoline", {"refinery_util_pctl"})
               and _c32.record("crack_falling_distillate_low", {"refinery_util_pctl"}) == _c32.record("crack_falling_distillate_low"), ""))
_sig_new32 = _made32(lambda: engine.signals(_OtherMeasure(source)))
_sig_old32 = _made32(lambda: engine.signals(source))
checks.append(("the signals reading hands the table the measures of the server's rules: the same table as before on the frozen catalogue",
               _sig_old32 is not None and _sig_new32 is not None
               and _sig_old32.table == _c32.table(_c32.firing(_sig_old32))
               and _sig_new32.table == _c32.table(_c32.firing(_sig_new32), measures={"refinery_util_pctl"}), ""))
checks.append(("nothing in the section on another measure raised an error where a reading was expected", _raised32 == [], str(_raised32)))

# 33. shorter answers (David, 28 Dec 2026: "can we make them more concise?"). Of 157 live answers the caveats were
# longer than the summary: 98 carried three or more of the model's own. (a) an answer shows two of the model's caveats
# at most, the first two, and code's own all; what is cut is kept for the log with why. (b) a repeat of code's line on
# the shorter history that also counts the observations of the same stretch is a repeat. (c) the model is told both.
_own33 = ["The first heating oil month is the contract that trades today, not the one of a year ago.",
          "The statistics describe the window's history, not where the spread will go.",
          "Refiners' own margins are not in this comparison.",
          "A calendar spread between two products says nothing of crude."]
_summary33 = "The heating oil minus RBOB spread is at the 6.67 percentile of the 18 days since 2026-11-02."


def _capped33(caveats):
    ctx = _ctx27(source)
    r = _agent.get_spread_stats(ctx, "NYMEX.HO.M1.D", "NYMEX.RBOB.M1.D", 3)
    out = _agent.grounded(ctx, DeskAnswer(facts=[], cites=[r.key], summary=_summary33, caveats=list(caveats)))
    return out.caveats, list(ctx.deps.left_out), ctx


_four33 = _made27(lambda: _capped33(_own33)) or ([], [], None)
_code33 = [c for c in _four33[0] if c.startswith(_prose31.CODE_CAVEATS)]
checks.append(("of four caveats of the model's own the answer shows the first two, in their order, and every caveat code writes",
               _agent.MAX_OWN_CAVEATS == 2 and [c for c in _four33[0] if c not in _code33] == _own33[:2]
               and any(c.startswith("Shorter history: ") for c in _code33) and _four33[0][:2] == _own33[:2], str(_four33[0])))
checks.append(("the two that are cut are kept for the log, each with why, and are nowhere in the answer",
               [x["caveat"] for x in _four33[1]] == _own33[2:] and all("more than 2 caveats of the model's own" in x["why"] for x in _four33[1])
               and not any(c in _four33[0] for c in _own33[2:]), str(_four33[1])))
_two33 = _made27(lambda: _capped33(_own33[:2])) or ([], [], None)
_none33 = _made27(lambda: _capped33([])) or ([], [], None)
checks.append(("two caveats or none are all shown and nothing is recorded as cut; code's caveats are the same in each case",
               [c for c in _two33[0] if not c.startswith(_prose31.CODE_CAVEATS)] == _own33[:2] and _two33[1] == []
               and [c for c in _none33[0] if not c.startswith(_prose31.CODE_CAVEATS)] == [] and _none33[1] == []
               and [c for c in _two33[0] if c.startswith(_prose31.CODE_CAVEATS)] == _code33 == [c for c in _none33[0] if c.startswith(_prose31.CODE_CAVEATS)],
               f"{_two33[0]} | {_none33[0]}"))
_mixed33 = _made27(lambda: _capped33(["The first heating oil month begins on 2026-11-02, so the statistics cover 18 days rather than three years.",
                                      *_own33[:3]])) or ([], [], None)
checks.append(("a caveat that repeats code's does not take one of the two places: it is cut as a repeat, the next two are shown, the fourth is cut for the count",
               [c for c in _mixed33[0] if not c.startswith(_prose31.CODE_CAVEATS)] == _own33[:2]
               and [(x["caveat"][:24], x["why"][:38]) for x in _mixed33[1]]
               == [("The first heating oil mo", "code's caveat on the shorter history s"), ("Refiners' own margins ar", "more than 2 caveats of the model's own")],
               str(_mixed33[1])))


def _twice33():
    """Two drafts of one run: what the log keeps is of the draft that passed, not of the one before it."""
    ctx = _ctx27(source)
    r = _agent.get_spread_stats(ctx, "NYMEX.HO.M1.D", "NYMEX.RBOB.M1.D", 3)
    _agent.grounded(ctx, DeskAnswer(facts=[], cites=[r.key], summary=_summary33, caveats=list(_own33)))
    first = list(ctx.deps.left_out)
    _agent.grounded(ctx, DeskAnswer(facts=[], cites=[r.key], summary=_summary33, caveats=list(_own33[:1])))
    return first, list(ctx.deps.left_out)


_drafts33 = _made27(_twice33) or ([], None)
checks.append(("what is kept for the log is of the last draft checked: a second draft with one caveat leaves the record empty",
               len(_drafts33[0]) == 2 and _drafts33[1] == [], str(_drafts33)))
# (b) the repeat with a count of observations (the live Brent answer of 28 Dec 2026, id cead194179e9)
_live33 = "The percentile and z-score cover 388 days since 2025-12-01 (269 observations), not the three years asked, so they say little about how unusual the slope is over a longer period."
_stay33 = ["The 388 days since 2025-12-01, not three years, hold 40 days of the outage.",                       # a figure of its own
           "The percentile covers 388 days since 2025-12-01 (269 observations), not three years, and the gap of 15.69 is ranked over those.",
           "Of the 269 observations since 2025-12-01, most fall inside the disruption.",                          # no days, no years asked for
           "The M1 to M12 history is short; no longer-run record of this slope was available.",                 # no date, no figure: stays (idea 480)
           "The rank covers 388 days and 269 observations to 2026-12-24, not three years."]                     # another date than the day it begins
checks.append(("a repeat of code's line on the shorter history that also counts the observations of that stretch is left out",
               bool(_prose31.said_by_code(_live33, _code31))
               and bool(_prose31.said_by_code("The statistics are over the 388 days since 2025-12-01, 269 trading values, rather than three years.", _code31)),
               _prose31.said_by_code(_live33, _code31)))
checks.append(("five near misses stay: a figure of its own beside the count, no days or years, no date, another date",
               not any(_prose31.said_by_code(c, _code31) for c in _stay33), str([c for c in _stay33 if _prose31.said_by_code(c, _code31)])))
checks.append(("the lists of 27 Dec are judged as before: the five go, the nineteen stay",
               all(_prose31.said_by_code(c, _code31) for c in _out31) and not any(_prose31.said_by_code(c, _code31) for c in _stay31), ""))
# (c) what the model is told
checks.append(("the instructions give the length of a summary, say that the tables hold the other figures, and that only the first two caveats are shown",
               all(x in _agent.INSTRUCTIONS for x in ("Two to four plain sentences, about eighty words at most (more only where a rule above asks for it", "two or three numbers\n  that carry it",
                                                      "need not be said again in the summary", "Write two at most, the one that matters most first: only your first two are shown.")), ""))

# 34. what code writes under an answer, in fewer words and without series IDs (David, 28 Dec 2026: "yes" to shortening
# the lines code writes). In the paid check of thirty answers code's caveats were the longest part: the next-release
# line 39 words under twelve answers, "Not current as of" a row of IDs under nineteen.
from es_agent import sources as _src34  # noqa: E402

_named34 = set(_src34.DATASETS) | set(_src34.READ_BY_ID_ONLY)
checks.append(("every dataset the Librarian reads has a short name for a reader, and none is an ID or longer than four words",
               _named34 <= set(_src34.SHORT_NAMES) and all(0 < len(v.split()) <= 4 and "." not in v for v in _src34.SHORT_NAMES.values()),
               str(sorted(_named34 - set(_src34.SHORT_NAMES)))))
checks.append(("series are said by how many, of what and how often; one series as \"the ...\"; kinds joined; an unknown dataset by its own name",
               _src34.in_words(["PORTWATCH.HORMUZ.TANKERS.D", "PORTWATCH.HORMUZ.TRANSITS.D", "PORTWATCH.GOODHOPE.TANKER_DWT.D"]) == "3 IMF PortWatch daily series"
               and _src34.in_words(["PET.RWTC.D"]) == "the EIA petroleum daily series"
               and _src34.in_words(["PET.RWTC.D", "PET.RBRTE.D", "PET.WCESTUS1.W"]) == "2 EIA petroleum daily series and the EIA petroleum weekly series"
               and _src34.in_words(["CFTC.WTI.MM_Net"]) == "the CFTC positions series"
               and _src34.in_words(["PET.RWTC.D", "UKMTO.HORMUZ.TOTAL.D", "MACRO.VIX.D"]) == "the EIA petroleum daily series, the UKMTO daily series and the financial market daily series"
               and _src34.in_words(["ZZZ.A.Q"]) == "the ZZZ quarterly series", _src34.in_words(["PET.RWTC.D", "PET.RBRTE.D", "PET.WCESTUS1.W"])))
_stale34 = _made27(lambda: _readings.stale_inputs(source, ["PET.RWTC.D", "PET.RBRTE.D"])) or ""
checks.append(("the line on what is not current says the series by what they are and holds no series ID; each date keeps its days",
               (_stale34 == "" or (_stale34.startswith("Not current as of ") and "PET." not in _stale34 and "EIA petroleum daily series" in _stale34
                                   and " days ago)" in _stale34)), _stale34))
_late34 = engine.alignment_caveat("Computed through 2026-12-22. ICE.BRENT.M1.D dropped 2 trailing rows (was through 2026-12-24); NYMEX.WTI.M1.D dropped 2 trailing rows "
                                  "(was through 2026-12-24); SHIP.BWET.D dropped 2 trailing rows (was through 2026-12-24); UKMTO.HORMUZ.TOTAL.D dropped 1 trailing row (was through 2026-12-23)")
checks.append(("series that end on different days: one series by its ID, three and more of one day by what they are, each day once, in the order of the days",
               _late34 == ("These series do not end on the same day, so they are compared only up to 2026-12-22: UKMTO.HORMUZ.TOTAL.D has later "
                           "values, to 2026-12-23; the Brent futures daily series, the NYMEX futures daily series and the freight proxy daily series "
                           "have later values, to 2026-12-24, not in this comparison."), _late34))

# 35. a rule on a percentile of the season, beside the level it ranks (the tester's review of 28 Dec 2026, M1, L1, L2).
# With the server's refinery rules on refinery_util_pctl a reading holds the level (95.7 on the frozen data) and the
# rules' lines (90 and 10, percentiles) side by side, and the number check passed sentences that put them on one scale.
from es_agent import excel as _excel35, metrics as _metrics35  # noqa: E402


def _says35(summary, ev):
    a = DeskAnswer(summary=summary, facts=[], readings=[ev])
    return _metrics35.untraceable_numbers(a) + _metrics35.direction_problems(a)


_lv35 = f"{_level32:g}" if _level32 is not None else "?"
_false35 = [f"Refinery utilisation is {_lv35}%, above the server's line of 90.",
            f"Refinery utilisation of {_lv35}% is above the 90% threshold, so refining demand reads tight.",
            f"Refinery utilisation is at the {_lv35} percentile of its season.",
            f"Refinery utilisation of {_lv35}% is well above the 10% weak line.",
            f"Refinery utilisation is {_lv35}%, above 90.",
            # the tester's L1 of 29 Dec 2026: "for the week" and "season" alone, a word for the plants, a word between
            f"Refinery utilisation for the week was {_lv35}%, above the server's line of 90.",
            f"Refinery utilisation of {_lv35}% is above the server's line of 90 in this season.",
            f"Plants ran at {_lv35}% of capacity, above the server's line of 90.",
            f"Refinery utilisation sits at a {_lv35} seasonal percentile."]
_true35 = [f"Refinery utilisation is {_lv35}% of capacity, at the 100th percentile of the same week in the ten prior years, above the server's line of 90.",
           f"Refinery utilisation is {_lv35}% of capacity, the highest for the week in ten years.",
           "Refining demand reads tight: utilisation is at the 100th percentile of the same week in the ten prior years.",
           "The server's refinery rule fires above the 90th percentile of the season.",
           f"Refinery utilisation stands at {_lv35}% of capacity."]
_said35 = {s: _made32(lambda s=s: _says35(s, _ev32)) for s in _false35 + _true35} if _ev32 is not None else {}
checks.append(("on the percentile rule the check refuses the level and a line on one scale: a line as a percent, a line beside the level with no word of the season, the level called a percentile",
               bool(_said35) and all(_said35.get(s) for s in _false35)
               and any("not a percent" in p for p in _said35.get(_false35[1]) or [])
               and any("without saying so" in p for p in _said35.get(_false35[0]) or [])
               and any("not a percentile" in p for p in _said35.get(_false35[2]) or []),
               str({s[:40]: _said35.get(s) for s in _false35 if not _said35.get(s)})))
checks.append(("... and passes the true forms: the line said as a percentile, the level said as a percent of capacity",
               bool(_said35) and all(_said35.get(s) == [] for s in _true35), str({s[:50]: _said35.get(s) for s in _true35 if _said35.get(s)})))
checks.append(("on a rule that reads the level (the frozen catalogue) the new rule says nothing: no answer of today changes",
               _ev_old32 is not None and not any("season" in p or "not a percent" in p for s in _false35 for p in _says35(s, _ev_old32)), ""))
# the tester's L2 of 29 Dec 2026: the two guards had no control. H1: a number that is both a line and the level is
# left alone (a level of exactly 90). H2: the level given as a fact on PET.WPULEUS3.W, with no level in the reading.
from es_agent import prose as _prose35  # noqa: E402
from es_agent.models import SeriesFact as _Fact35  # noqa: E402

if _ev32 is not None:
    _at90 = _ev32.model_copy(update={"values": {**_ev32.values, "metric.refinery_util": 90.0}})
    _nolevel = _ev32.model_copy(update={"values": {k: v for k, v in _ev32.values.items() if k != "metric.refinery_util"}})
    _fact35 = _Fact35(series_id="PET.WPULEUS3.W", name="U.S. Percent Utilization of Refinery Operable Capacity", units="Percent",
                      latest_period=_dt.date(2026, 11, 13), latest_value=_level32)
    _h1 = _prose35._season_line_problems(DeskAnswer(summary="x", facts=[], readings=[_at90]), "Refinery utilisation is 90% of capacity.")
    _h2 = _prose35._season_line_problems(DeskAnswer(summary="x", facts=[_fact35], readings=[_nolevel]), f"Refinery utilisation is {_lv35}%, above the server's line of 90.")
    _h2_none = _prose35._season_line_problems(DeskAnswer(summary="x", facts=[], readings=[_nolevel]), f"Refinery utilisation is {_lv35}%, above the server's line of 90.")
else:
    _h1 = _h2 = _h2_none = None
checks.append(("a level that is also a line's number is left alone (90% of capacity with the line at 90)", _h1 == [], str(_h1)))
checks.append(("the level given as a fact on the utilisation series counts as the level: the line beside it must be said as a percentile",
               bool(_h2) and _h2_none == [], f"{_h2} / without the fact: {_h2_none}"))
# On the first lake after the server's change (29 Dec 2026) the released rule refused the scripted model's dumps of
# values by key ("lines 10.00"), and would refuse a true sentence that sets fund positioning's line (also 90 and 10)
# beside refinery utilisation. A line's number now counts only when it stands by the refinery's words or level with
# nothing of another measure between, and not right after a value's key.
if _ev32 is not None:
    _fund35 = _ev32.values.get("metric.wti_mm_pctl")
    # no word of the season in it: the guard alone must let it pass (a form with "percentile" passed on that word)
    _mixed35 = f"Refinery utilisation is {_lv35}% of capacity, and funds are net short, under the server's line of 10."
    _dump35 = f"Evidence on 2026-11-17: lines 10.00, metric.refinery_util {_level32:.2f}, refinery_strong.threshold 90.00, wti_specs_short.threshold 10.00."
    _said_mixed = _prose35._season_line_problems(DeskAnswer(summary="x", facts=[], readings=[_ev32]), _mixed35) if _mixed35 else None
    _said_dump = _prose35._season_line_problems(DeskAnswer(summary="x", facts=[], readings=[_ev32]), _dump35)
else:
    _said_mixed = _said_dump = None
checks.append(("a line of fund positioning (10) in a sentence that also gives refinery utilisation is not taken for the refinery rule's",
               _said_mixed == [], str(_said_mixed)))
checks.append(("values written by their keys (the scripted model's dumps: lines 10.00, ...threshold 90.00) are not taken for a line",
               _said_dump == [], str(_said_dump)))
# the tester's L1 and L2 of 29 Dec 2026, 12:00: a decimal between the level and the line is not a key; the measure's own
# signal names are its words; a key between the level and the line (not right before it) keeps the line apart
if _ev32 is not None:
    _ans36 = DeskAnswer(summary="x", facts=[], readings=[_ev32])
    _dec36 = _prose35._season_line_problems(_ans36, f"Refinery utilisation, at {_lv35}% after a 1.20-point rise, is above the server's line of 90.")
    _own36 = _prose35._season_line_problems(_ans36, f"Refinery utilisation of {_lv35}% is above refinery_strong's line of 90.")
    _key36 = _prose35._season_line_problems(_ans36, f"Refinery utilisation is {_lv35}%, groups_tight 2, above the line of 90.")
else:
    _dec36 = _own36 = _key36 = None
checks.append(("a decimal between the level and the line is no key: the line is still held (\"after a 1.20-point rise\")", bool(_dec36), str(_dec36)))
checks.append(("the rule's own signal name is the measure's word: \"above refinery_strong's line of 90\" beside the level is refused", bool(_own36), str(_own36)))
checks.append(("a value's key between the level and the line keeps the line apart from the level", _key36 == [], str(_key36)))
# L1: the workbook's scorecard tab under the same stand-in: the row its refinery verdict compares is the percentile,
# beside the thresholds 90 and 10, and is said to be a percentile (the level beside 90 was the fault itself)
_card35 = _made32(lambda: _excel35._scorecard(_ev32, _OtherMeasure(source))) if _ev32 is not None else None
_rows35 = list(enumerate(_card35.rows, 1)) if _card35 is not None else []
_verdict35 = next((row for _i, row in _rows35 if "efinery" in row.label and "verdict" in row.label), None)
_cmp35 = re.findall(r"B(\d+)", _verdict35.formula) if _verdict35 is not None else []
_by35 = {i: row for i, row in _rows35}
checks.append(("the workbook's refinery verdict compares the percentile (100, said to be a percentile) with the thresholds 90 and 10, never the level",
               sorted(_by35[int(c)].value for c in set(_cmp35) if int(c) in _by35) == [10.0, 90.0, 100.0]
               and all("percentile" in _by35[int(c)].label.lower() for c in set(_cmp35) if int(c) in _by35 and _by35[int(c)].value == 100.0)
               and not any(row.value == _level32 for _i, row in _rows35 if "efinery" in row.label),
               str([(i, row.label[:70], row.value) for i, row in _rows35 if "efinery" in row.label]) + " " + (_verdict35.formula if _verdict35 else "")))
# L2: the signals reading hands the contradictions' table the measures of the server's rules (on the frozen snapshot no
# high-runs contradiction fires, so the tables compared in section 32 are equal either way: the call itself is read)
_seen35 = []
_table35 = _c32.table


def _spy35(names, measures=()):
    _seen35.append(set(measures))
    return _table35(names, measures)


_c32.table = _spy35
try:
    _made32(lambda: engine.signals(_OtherMeasure(source)))
    _made32(lambda: engine.signals(source))
finally:
    _c32.table = _table35
checks.append(("the signals reading hands the table the measure its server rules read: refinery_util_pctl on the percentile rule, not on the frozen one",
               len(_seen35) == 2 and "refinery_util_pctl" in _seen35[0] and "refinery_util_pctl" not in _seen35[1], str(_seen35)))

# 36. the line against the balance of the evidence, in fewer words (David, 29 Dec 2026: "what can we do about making the
# answer more concise and readable?"). Each line that points the other way by its name, its verdict and its figure in a
# few words; the thresholds and the record stay in the reading's context and the workbook.
_ev36 = _made32(lambda: _readings.evidence(source, "crude_tightness"))
_c36 = _ev36.counter if _ev36 is not None else ""
checks.append(("on the frozen data the line names fund positioning, its verdict and its percentile, and no threshold, signal name or record",
               _c36 == "Against the balance of the evidence: fund positioning in WTI (sentiment, not counted) reads loose (percentile 6.78).", _c36))
_names36 = {n for n, *_ in _readings.SERVER_LINES} | {"wti_curve", "wti_spot_premium", "brent_spot_premium", "us_stocks_4w"}
checks.append(("every line of the scorecard has a name for that line, and every measure a server line can read has its few words",
               _names36 <= set(_readings.LINE_NAMES) and {k for _n, _g, k, *_ in _readings.SERVER_LINES} | {k for _n, k in _readings.OTHER_MEASURES} <= set(_readings.MEASURE_SHORT),
               str(sorted(_names36 - set(_readings.LINE_NAMES)))))
_w36 = {1: "tight", -1: "loose", 0: "neutral"}
_two36 = _readings.against_the_balance(
    [{"name": "us_stocks_4w", "verdict": -1, "short": "a build of 4,403 thousand barrels against a usual draw of 8,024", "text": "x"},
     {"name": "somebody_new", "verdict": -1, "short": "z 3", "text": "A line with no name here: 3 (2026-12-28; its thresholds)"}], _w36)
checks.append(("two lines are joined; a line with no name here keeps its whole text; no line, no sentence",
               _two36 == ("Against the balance of the evidence: US crude stocks over four weeks reads loose (a build of 4,403 thousand barrels "
                          "against a usual draw of 8,024); A line with no name here: 3 (2026-12-28; its thresholds).")
               and _readings.against_the_balance([], _w36) == "", _two36))
_wti36 = _made32(lambda: _readings.evidence(_OtherMeasure(source), "crude_tightness"))
checks.append(("the line keeps the prefix code's caveats are known by, so a model's caveat that repeats it is still left out",
               _c36.startswith(_prose31.CODE_CAVEATS) and (_wti36 is None or not _wti36.counter or _wti36.counter.startswith("Against the balance of the evidence: ")), _c36))

# 37. a comparison between two quoted figures, and "the data has no X" (ideas 500 and 501; the adviser's answer review
# of 28 Dec 2026, questions 071, 094, 084, 062; David's "Go", relayed, 29 Dec 2026)
_long37 = _Fact35(series_id="CFTC.WTI.MM_Long", name="WTI Crude Oil (NYMEX) - Managed Money Long", units="Contracts",
                  latest_period=_dt.date(2026, 12, 21), latest_value=150200.0, lookback_days=7, base_period=_dt.date(2026, 12, 14),
                  base_value=140312.0, change_abs=9888.0, change_pct=7.047152)
_short37 = _Fact35(series_id="CFTC.WTI.MM_Short", name="WTI Crude Oil (NYMEX) - Managed Money Short", units="Contracts",
                   latest_period=_dt.date(2026, 12, 21), latest_value=140520.0, lookback_days=7, base_period=_dt.date(2026, 12, 14),
                   base_value=147987.0, change_abs=-7467.0, change_pct=-5.045713)


def _cmp37(summary, facts=(), readings=()):
    return _prose35._comparison_problems(DeskAnswer(summary=summary, facts=list(facts), readings=list(readings)), summary)


_wrong37 = ["Shorts were cut by 7,467 contracts and longs were added by 9,888 contracts, so the short cover did more of the work.",
            "Most of the rise came from shorts, cut by 7,467, while longs were added by 9,888.",
            "The bulk of the change was short covering (7,467 contracts) rather than new longs (9,888)."]
_right37 = ["Longs were added by 9,888 contracts and shorts cut by 7,467, so new longs did more of the work.",
            "Both sides moved: longs up 9,888 and shorts down 7,467; longs moved more.",
            "Longs rose 9,888 and shorts fell 7,467, more than the week before.",
            "Longs were added by 9,888 contracts, the larger move, and shorts were cut by 7,467."]
checks.append(("a word that says one quoted change is the larger is held to their sizes: three false forms refused",
               all(_cmp37(s, [_long37, _short37]) for s in _wrong37), str([s[:40] for s in _wrong37 if not _cmp37(s, [_long37, _short37])])))
checks.append(("... and four true forms pass (the larger named, both named, a comparison with something else)",
               all(_cmp37(s, [_long37, _short37]) == [] for s in _right37), str({s[:40]: _cmp37(s, [_long37, _short37]) for s in _right37 if _cmp37(s, [_long37, _short37])})))
# wired into the answer check (the same false form through metrics.direction_problems), and a clause that names both
# sides is not judged (the facts listed smaller first, so that a rule that took the first named would refuse it)
_wired37 = _metrics35.direction_problems(DeskAnswer(summary=_wrong37[0], facts=[_long37, _short37], readings=[]))
checks.append(("the comparison rule is part of the answer check: the false form is refused through it",
               any("moved more" in p for p in _wired37), str(_wired37)))
_both37 = _cmp37("The long-short split was most even this week: longs 9,888 against shorts 7,467.", [_short37, _long37])
checks.append(("a clause that names both sides is not judged", _both37 == [], str(_both37)))
# the release gate of 29 Dec 2026 (2772830, blocked): two true sentences of the live model were sent back by this rule
_wti37 = _Fact35(series_id="PET.RWTC.D", name="Cushing, OK WTI Spot Price FOB", units="Dollars per Barrel", latest_period=_dt.date(2026, 12, 22),
                 latest_value=86.64, lookback_days=7, base_period=_dt.date(2026, 12, 15), base_value=77.73, change_abs=8.91, change_pct=11.46)
_brent37 = _Fact35(series_id="PET.RBRTE.D", name="Europe Brent Spot Price FOB", units="Dollars per Barrel", latest_period=_dt.date(2026, 12, 22),
                   latest_value=93.05, lookback_days=7, base_period=_dt.date(2026, 12, 15), base_value=83.33, change_abs=9.72, change_pct=11.66)
_icemm37 = _Fact35(series_id="ICE_COT.BRENT.MM_Net", name="Brent crude (ICE) managed money net long minus short", units="Contracts",
                   latest_period=_dt.date(2026, 12, 22), latest_value=89317.0, lookback_days=7, base_period=_dt.date(2026, 12, 15),
                   base_value=31829.0, change_abs=57488.0, change_pct=180.6)
_gate37 = [("The most unusual moves over the week were a rise in WTI spot to 86.64 dollars per barrel, up 8.91, and in Brent, up 9.72.", [_wti37, _brent37]),
           ("The largest weekly moves against each series' own two-year history were Brent spot up 9.72 to 93.05 dollars per barrel "
            "and Brent funds' net position up 57,488 contracts.", [_brent37, _icemm37]),
           # a claim of size between dollars and contracts: not judged (the unit guard alone lets it pass)
           ("The larger move was in Brent spot, up 9.72 dollars, beside Brent funds' net position up 57,488 contracts.", [_brent37, _icemm37])]
checks.append(("the gate's two true sentences pass: 'most unusual' is no claim of size, and changes in other units are not compared",
               all(_cmp37(s, fs) == [] for s, fs in _gate37), str([_cmp37(s, fs) for s, fs in _gate37])))
checks.append(("a missing series with a few words before 'series' is a claim (the tester, 15:16: 'no Japanese LNG price series')",
               bool(_prose35.missing_data_claims("The lake has no Japanese LNG price series.")), ""))
checks.append(("a reading's own 'not in the data' or 'holds no news' is not taken for a missing series",
               not any(_prose35.missing_data_claims(s) for s in ("European stocks are not in the data, so three patterns could not be checked.",
                                                                  "The data holds no news on why the price moved.")), ""))
_big37 = _Reading(key="signals:x", title="t", period=_dt.date(2026, 12, 28), units="u", series_ids=[], values={"metric.us_total_stocks_change_larger_mb": -25.23})
checks.append(("the larger of two changes said of two spans joined by 'and' is refused; said as the larger, or of one span or the other, it passes",
               bool(_cmp37("Stocks are 25.23 million barrels lower than 13 weeks and 52 weeks ago.", readings=[_big37]))
               and _cmp37("Stocks are 25.23 million barrels lower than 13 weeks or 52 weeks ago, whichever change is larger.", readings=[_big37]) == []
               and _cmp37("The larger of its changes over 13 weeks and over 52 weeks is a fall of 25.23 million barrels.", readings=[_big37]) == []
               and _cmp37("Stocks are down 25.23 million barrels.", readings=[_big37]) == [], ""))


def _sent_back37(summary, searches=0, facts=None):
    """The send-back for `summary` in an answer that shows a fact (not a refusal), or with `facts=[]` one that shows none."""
    ctx = _ctx27(source)
    ctx.deps.searches = searches
    try:
        _agent.grounded(ctx, DeskAnswer(facts=[_long37] if facts is None else facts, summary=summary, caveats=["A caveat."]))
        return ""
    except _Retry as e:
        return str(e)


_none37 = _made27(lambda: _sent_back37("The data has no series weighted to oil-heated homes.")) or ""
_after37 = _made27(lambda: _sent_back37("The data has no series weighted to oil-heated homes.", searches=1)) or ""
_pull37 = _made27(lambda: _sent_back37("I did not pull the forward curve, so the reason is not established.", searches=2)) or ""
checks.append(("'the data has no X' with no search in the run is sent back to search first; after a search it is not",
               "no search was made in this run" in _none37 and "no search was made in this run" not in _after37, _none37[:200]))
checks.append(("an answer that tells the reader what it did not fetch is sent back, searches or not",
               "what it did not fetch" in _pull37, _pull37[:200]))
_off37 = _made27(lambda: _sent_back37("The data has no football results: this desk covers energy markets.", facts=[])) or ""
checks.append(("a refusal of a question outside the desk (no facts, no readings) is not sent back to search",
               "no search was made in this run" not in _off37, _off37[:200]))
checks.append(("what is not published yet is not taken for a claim about the lake",
               not any(_prose35.missing_data_claims(s) for s in ("There is no data for 2027 yet: the latest week is 2026-12-18.",
                                                                  "No data for the week of 2026-12-25 has been published."))
               and _prose35.missing_data_claims("The data has no series weighted to oil-heated homes."), ""))
checks.append(("the words of everyday answers are not taken for such claims",
               not any(_prose35.missing_data_claims(s) or _prose35.did_not_fetch_claims(s) for s in (
                   "No series fired this week.", "The 2027 figure is not available yet.", "No signal fires on refinery runs.",
                   "I checked the curve: backwardation is steep.")), ""))

# 38. three findings of the adviser's answer review of 28 Dec 2026 (ideas 506, 507, 502; David's "go", 29 Dec 2026)
# 506: a report whose rows in one section carry different dates says each row's own report and base
checks.append(("506: a report section whose rows carry two dates names each row's own report (the stand-in: WTI 2026-12-16, Brent 2026-12-15)",
               "Dates by row: WTI crude: the report of 2026-12-16; Brent crude (ICE): the report of 2026-12-15." in cot.context, cot.context[:500]))
_rows38 = [{"section": "Managed money net", "label": "WTI crude", "period": "2026-12-21", "change_from": "2026-12-14"},
           {"section": "Managed money net", "label": "Brent crude (ICE)", "period": "2026-12-22", "change_from": "2026-12-15"},
           {"section": "Managed money net", "label": "Gasoil (ICE)", "period": "2026-12-22", "change_from": "2026-12-15"},
           {"section": "Open interest", "label": "WTI crude", "period": "2026-12-21", "change_from": "2026-12-14"}]
checks.append(("506: rows grouped by their report and the report their change is from; one date per section gives nothing",
               engine._row_dates(_rows38) == [("WTI crude", "2026-12-21", "2026-12-14"), ("Brent crude (ICE) and Gasoil (ICE)", "2026-12-22", "2026-12-15")]
               and engine._row_dates([r for r in _rows38 if r["label"] == "WTI crude"]) == [], str(engine._row_dates(_rows38))))


class _Due38:
    """The frozen source with a calendar of the next seven days."""

    def __init__(self, inner, events):
        self.inner, self.events = inner, events

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def action(self, name, body=None):
        if name == "upcoming_events":
            return {"events": self.events}
        return self.inner.action(name, body)


# the EIA report with the publisher's own date; the CFTC's by its usual weekday, the day before Thanksgiving
_ev38 = [{"label": "EIA Weekly Petroleum Status Report", "date": "2026-11-25T15:30:00Z", "basis": "publisher"},
         {"label": "CFTC Commitments of Traders (Monday positions)", "date": "2026-11-25"}]
_w38 = _made32(lambda: _readings.watch(_Due38(source, _ev38), "week"))
_w38none = _made32(lambda: _readings.watch(_Due38(source, []), "week"))
checks.append(("507: the watch reading names the releases due in the next seven days, each with its day; none due, nothing said",
               _w38 is not None and "Scheduled in the next seven days: EIA Weekly Petroleum Status Report on 2026-11-25; " in _w38.context
               # the CFTC's label by its positions' day (as the calendar reading writes it), and the holiday said for a usual
               # weekday, never for a publisher's own date (the tester's review of 29 Dec 2026, 15:06)
               and "CFTC Commitments of Traders (positions of 2026-11-23) on 2026-11-25 (listed by its usual day, beside" in _w38.context
               and "Monday positions" not in _w38.context and _w38.context.count("the day may move") == 1
               and _w38none is not None and "Scheduled in the next seven days" not in _w38none.context, (_w38.context if _w38 else "")[-300:]))


def _kind38(question, readings=(), called=()):
    ctx = _ctx27(source)
    ctx.prompt = question
    for r in readings:
        ctx.deps.readings[r.key] = r
    for i, tool in enumerate(called):
        ctx.deps.calls[f"c{i}"] = {"tool": tool, "args": {}}
    try:
        _agent.grounded(ctx, DeskAnswer(facts=[_long37], summary="Oil rose.", caveats=["A caveat."]))
        return ""
    except _Retry as e:
        return str(e)


_k1 = _made27(lambda: _kind38("Is oil rising with volatility?")) or ""
_k2 = _made27(lambda: _kind38("Is oil rising with volatility?", [_sig31])) or ""
_k3 = _made27(lambda: _kind38("How volatile has WTI been lately?")) or ""
# get_signals called and refused by the server: no reading, and the send-back must not repeat until the run runs out
_k4 = _made27(lambda: _kind38("Is oil rising with volatility?", called=["get_signals"])) or ""
checks.append(("502: a question of what kind of move this is is sent back to read the signals first; once read, it is not; "
               "a question about one series' volatility is not",
               "what kind of move this is" in _k1 and "what kind of move this is" not in _k2 and "what kind of move this is" not in _k3
               and "what kind of move this is" not in _k4, _k1[:200]))
checks.append(("502: the page's four questions of that group are read as such, its single-series ones are not",
               all(_prose35.kind_of_move(q) for q in ("Is this week's oil price move about supply or about demand?",
                                                      "Are oil and equities moving together or apart this week?",
                                                      "Is oil rising with volatility?", "Is the oil price moving with stocks drawing or building?"))
               and not any(_prose35.kind_of_move(q) for q in ("When did the WTI price level shift in the last three years?",
                                                              "How volatile has WTI been lately?",
                                                              "How closely have WTI and Brent moved together, and has that changed?")), ""))

# 39. the regular retries of the release gate (the live runs of 27 to 29 Dec 2026)
# a refusal that says it fetched nothing is true and has nothing to fetch; an answer that shows a fact is still held
_off39 = _made27(lambda: _sent_back37("This is outside the energy markets this desk covers, and I have not fetched any data for it.", facts=[])) or ""
_has39 = _made27(lambda: _sent_back37("WTI rose on the week, and I did not check the forward curve.")) or ""
checks.append(("a refusal (no facts, no readings) that says it fetched nothing is not sent back for it; an answer with a fact still is",
               "what it did not fetch" not in _off39 and "what it did not fetch" in _has39, (_off39 + " | " + _has39)[:300]))
# the suite's follow-up carries an earlier turn written from the data the run reads: that data's own WTI day and value
import run_evals as _re39  # noqa: E402
from es_agent.agent import read_fact as _read39  # noqa: E402


class _Later39:
    """The frozen data with one more WTI day."""
    def __init__(self, inner):
        self.inner = inner

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def history(self, series_id, start=None):
        rows = list(self.inner.history(series_id, start=start))
        return rows + [(rows[-1][0] + _dt.timedelta(days=41), 86.64)] if series_id == _re39.WTI and rows else rows


_turn39 = _re39.follow_up_on(_Later39(source))
_wti39 = _read39(source, _re39.WTI, None)
_frozen39 = _re39.follow_up_on(source)
checks.append(("the suite's follow-up: on the frozen data its earlier turn carries the frozen data's own WTI day and value",
               f"A: WTI spot was {_wti39.value:.2f} {_wti39.units} on {_wti39.period}." in _frozen39
               and _frozen39.endswith("New question: And Brent?") and _frozen39.split("A: ")[0] == _re39.FOLLOW_UP.split("A: ")[0], _frozen39[-160:]))
checks.append(("the suite's follow-up: on later data the earlier turn carries that data's own WTI day and value, and the question is unchanged",
               _turn39 != _re39.FOLLOW_UP and f"WTI spot was 86.64 {_wti39.units} on {_wti39.period + _dt.timedelta(days=41)}." in _turn39
               and _turn39.endswith("New question: And Brent?"), _turn39[-160:]))

# the run itself puts that turn into the suite and into the scripted model's plans, and main() does so on its source
# (the tester's L3, 29 Dec 2026: without these two the gate could go back to the stale turn with every control green)
import inspect as _inspect39  # noqa: E402
_suite39, _plans39 = list(_re39.SUITE), dict(_re39.PLANS)
try:
    _re39.on_this_data(_Later39(source))
    _q39 = {n: q for n, q, *_ in _re39.SUITE}["follow_up"]
    checks.append(("the suite's follow-up: a run on later data asks it with that data's turn, the scripted model has a plan for those words "
                   "and none for the canned ones, and every other question is as it was",
                   _q39 == _turn39 and _turn39 in _re39.PLANS and _re39.FOLLOW_UP not in _re39.PLANS
                   and _re39.PLANS[_turn39] == _plans39[_re39.FOLLOW_UP] and len(_re39.SUITE) == len(_suite39)
                   and all(a == b for a, b in zip(_re39.SUITE, _suite39) if a[0] != "follow_up"), _q39[-140:]))
finally:
    _re39.SUITE[:] = _suite39
    _re39.PLANS.clear()
    _re39.PLANS.update(_plans39)
checks.append(("the suite's follow-up: main() puts the turn on the data it has opened, before it builds its cases",
               0 < _inspect39.getsource(_re39.main).find("on_this_data(SOURCE)") < _inspect39.getsource(_re39.main).find("build_dataset("), ""))
# the words over the earlier turns tell the model to repeat none of their figures: the instruction that brought the
# follow-up's send-backs from 8 of 8 to 1 of 8 in a paid probe; no free check can count that, this one holds the words
from es_agent import memory as _mem39  # noqa: E402
_head39 = _mem39.with_context("And Brent?", [_mem39.Turn("Where is WTI spot now?", "WTI spot was 86.64 Dollars per Barrel on 2026-12-22.")]).splitlines()[0]
checks.append(("the words over a conversation's earlier turns say that none of their figures or dates is to be repeated",
               "repeat none of them" in _head39 and "fetch both again" in _head39, _head39))

_raised_before40 = len(_raised27)
# 40. the rest of the adviser's answer review, day 2 (David's "Yes" to the adviser, relayed 30 Dec 2026)
# (a) US crude stocks with the strategic reserve; (b) a storage level owes its season, a volatility its own window;
# (c) what a correlation measures and what the arbitrage reading cannot say, in the readings' own text
from es_agent import contradictions as _con40, excel as _xl40, second_look as _sl40  # noqa: E402
from es_agent.models import Change as _Change40  # noqa: E402

_COM40, _RES40 = _rd.CRUDE_COMMERCIAL, _rd.CRUDE_RESERVE


class _Two40:
    """Commercial crude and the reserve written by hand, weekly, the last two reports four weeks apart."""
    def __init__(self, crude, reserve, last=_dt.date(2026, 11, 13)):
        days = [last - _dt.timedelta(days=28), last]
        self.rows = {_COM40: list(zip(days, crude)), _RES40: list(zip(days, reserve))} if reserve is not None else {_COM40: list(zip(days, crude))}

    def history(self, sid, start=None):
        return [(d, v) for d, v in self.rows.get(sid, []) if start is None or d >= start]

    def meta(self, sid):
        return _Hit(series_id=sid, name=sid, units="Thousand Barrels", frequency="W") if sid in self.rows else None


def _three40(crude, reserve):
    r = _rd.crude_with_reserve(_Two40(crude, reserve), 28)
    return None if r is None else (r.values["commercial_change"], r.values["reserve_change"], r.values["together_change"],
                                   r.values["reserve_turns_it"], r.context)


_cases40 = {"up, reserve down by more": _three40((400.0, 410.0), (300.0, 270.0)), "down, reserve up by more": _three40((400.0, 390.0), (300.0, 330.0)),
            "up, reserve down by less": _three40((400.0, 410.0), (300.0, 295.0)), "both up": _three40((400.0, 410.0), (300.0, 305.0)),
            "both down": _three40((400.0, 390.0), (300.0, 295.0)), "flat, reserve down": _three40((400.0, 400.0), (300.0, 295.0)),
            "up, reserve down by as much": _three40((400.0, 410.0), (300.0, 290.0)), "reserve flat": _three40((400.0, 410.0), (300.0, 300.0))}
checks.append(("crude with the reserve: the three changes add up in every case, and the reserve turns the change round exactly when the two "
               "together moved and moved the other way from commercial crude alone (or commercial crude did not move)",
               all(c is not None and c[2] == c[0] + c[1] for c in _cases40.values())
               and [n for n, c in _cases40.items() if c[3]] == ["up, reserve down by more", "down, reserve up by more", "flat, reserve down"]
               and all(_rd.reserve_turns(_Two40(*args), 28) == bool(_three40(*args)[3])
                       for args in (((400.0, 410.0), (300.0, 270.0)), ((400.0, 390.0), (300.0, 330.0)), ((400.0, 410.0), (300.0, 295.0)),
                                    ((400.0, 410.0), (300.0, 305.0)), ((400.0, 400.0), (300.0, 295.0)), ((400.0, 410.0), (300.0, 290.0)))),
               str({n: (c[:4] if c else None) for n, c in _cases40.items()})))
checks.append(("its text says each of the three with its direction, says so when the reserve turns the change round, and says what the data "
               "does not show about the reserve's barrels: where they went for a fall, where they came from for a rise, nothing for no change",
               "rose by 10 thousand barrels, to 410" in _cases40["up, reserve down by more"][4] and "Reserve fell by 30, to 270" in _cases40["up, reserve down by more"][4]
               and "together fell by 20, to 680" in _cases40["up, reserve down by more"][4]
               and "Counted with the reserve, US crude stocks fell over that stretch, where commercial stocks alone rose: say all three changes." in _cases40["up, reserve down by more"][4]
               and "US crude stocks rose over that stretch, where commercial stocks alone fell" in _cases40["down, reserve up by more"][4]
               and "where commercial stocks alone did not change" in _cases40["flat, reserve down"][4]
               and "by less than commercial stocks: counting it does not change the direction" in _cases40["up, reserve down by less"][4]
               and "the same way as commercial stocks" in _cases40["both up"][4] and "say all three" not in _cases40["both up"][4]
               and _cases40["up, reserve down by more"][4].endswith(_rd.RESERVE_CAUSE[True]) and _cases40["down, reserve up by more"][4].endswith(_rd.RESERVE_CAUSE[False])
               and "The reserve did not change, so counting it changes nothing." in _cases40["reserve flat"][4] and "does not show" not in _cases40["reserve flat"][4],
               str({n: c[4][-170:] for n, c in _cases40.items() if c})[:900]))
checks.append(("no reading when the reserve lacks one of the two reports or is not in the data",
               _rd.crude_with_reserve(_Two40((400.0, 410.0), None), 28) is None and not _rd.reserve_turns(_Two40((400.0, 410.0), None), 28)
               and _rd.crude_with_reserve(_Two40((400.0, 410.0), (300.0, 270.0), last=_dt.date(2026, 11, 13)), 7) is not None, ""))

# on the frozen data: the reading, its sheet, and who owes it
_cr40 = _made27(lambda: _rd.crude_with_reserve(source, 28))
_c40 = _made27(lambda: _read39(source, _COM40, 28))
checks.append(("on the frozen data the reading's commercial change is the change a fact of commercial crude over four weeks shows, the reserve is "
               "taken on the same two reports, and its key and series are its own",
               _cr40 is not None and _c40 is not None and _cr40.values["commercial_change"] == _c40.change_abs and _cr40.period == _c40.latest_period
               and f"from {_c40.base_period} to {_c40.latest_period}" in _cr40.context and _cr40.key == "crude_with_reserve:28"
               and _cr40.series_ids == [_COM40, _RES40] and _cr40.values["together"] == _cr40.values["commercial"] + _cr40.values["reserve"],
               str(_cr40.values if _cr40 else None)))
_sheet40 = _made27(lambda: _xl40.for_reading(_cr40, source)) or []
checks.append(("its sheet fetches the four values with ES.Value and reproduces the three changes by plain arithmetic",
               len(_sheet40) == 1 and len(_sheet40[0].rows) == 9 and _xl40.problems(_sheet40[0], source) == []
               and [r.formula for r in _sheet40[0].rows[4:]] == ["=B1-B2", "=B3-B4", "=B1+B3", "=B2+B4", "=B7-B8"],
               str(_made27(lambda: _xl40.problems(_sheet40[0], source)) if _sheet40 else "no sheet")))
# the gate of 30 Dec 2026 (a9f835f): asked over a year, the sheet looked for a value 365 days back, a day no report has.
# At every lookback the sheet's earlier report is the reading's own, and the sheet reproduces (the tester: 30 and 365
# failed on the frozen data, 7, 28 and 91 passed, the last by luck)
_span40 = {}
for _d40 in (7, 28, 30, 91, 365):
    _r40 = _made27(lambda: _rd.crude_with_reserve(source, _d40))
    _f40 = _made27(lambda: _read39(source, _COM40, _d40))
    _s40 = (_made27(lambda: _xl40.for_reading(_r40, source)) or []) if _r40 is not None else []
    _span40[_d40] = (_r40 is not None and _f40 is not None and len(_s40) == 1
                     and _r40.values["days_between"] == (_f40.latest_period - _f40.base_period).days
                     and f"on {_f40.base_period}" in _s40[0].rows[1].label and f"on {_f40.base_period}" in _s40[0].rows[3].label
                     and str(_f40.base_period) in _r40.context and _made27(lambda: _xl40.problems(_s40[0], source)) == [],
                     None if _r40 is None else (_r40.values["days_between"], _s40[0].rows[1].label if _s40 else None,
                                                _made27(lambda: _xl40.problems(_s40[0], source)) if _s40 else None))
checks.append(("at lookbacks of 7, 28, 30, 91 and 365 days the reading holds the days between its own two reports, its sheet asks for the "
               "earlier of them (not the day the lookback counts back to) and reproduces; over a year that is 364 days",
               all(ok for ok, _ in _span40.values()) and _span40[365][1][0] == 364.0 and _span40[30][1][0] in (28.0, 35.0),
               str({d: v for d, v in _span40.items()})[:600]))
_turns40 = bool(_cr40 and _cr40.values["reserve_turns_it"])
_ctx40 = _ctx27(source)
_ch40 = _made27(lambda: _agent.get_change(_ctx40, _COM40, 28))
_wti40 = _made27(lambda: _agent.get_change(_ctx27(source), "PET.RWTC.D", 28))
_flat40 = _made27(lambda: _agent.get_change(_ctx27(_Two40((400.0, 410.0), (300.0, 300.0))), _COM40, 28))
_look40 = _sl40.reserve_look(28)
checks.append(("on the frozen data the reserve turns commercial crude's four-week change round, so a change of commercial crude over those weeks "
               "names the look; a change of another series does not, and neither does commercial crude while the reserve stands still",
               _turns40 and isinstance(_ch40, _Change40) and _ch40.look_further == [_look40] and _wti40 is not None and _wti40.look_further == []
               and _flat40 is not None and _flat40.look_further == [], str((_turns40, getattr(_ch40, "look_further", None)))))
_bal40 = _made27(lambda: _agent.get_balance(_ctx27(source), "crude"))
_ev40 = _made27(lambda: _agent.get_evidence(_ctx27(source), "crude_tightness"))
_sea40 = _made27(lambda: _agent.get_seasonal(_ctx27(source), _COM40, 5))
checks.append(("the crude balance and the tightness scorecard, which say commercial crude's four-week change, name the look; a seasonal "
               "comparison of its level does not",
               all(r is not None and _look40["key"] in [lk["key"] for lk in r.look_further] for r in (_bal40, _ev40))
               and _sea40 is not None and _look40["key"] not in [lk["key"] for lk in _sea40.look_further]
               and _sl40.crude_change_days({"key": f"changes:{_COM40},PET.RWTC.D:91"}) == 91
               and _sl40.crude_change_days({"key": "changes:PET.RWTC.D,PET.RBRTE.D:28"}) is None
               and _sl40.crude_change_days({"key": f"seasonal:{_COM40}:5"}) is None, ""))
checks.append(("the reserve contradiction's look is the reading of the three, and a call to it is noted under its key, four weeks when none is given",
               _con40.LOOKS["reserve_masks_crude_draw"]["tool"] == "get_crude_with_reserve" and _con40.LOOKS["reserve_masks_crude_draw"]["key"] == "crude_with_reserve:28"
               and _sl40.key_of("get_crude_with_reserve", {}) == "crude_with_reserve:28" and _sl40.key_of("get_crude_with_reserve", {"lookback_days": 91}) == "crude_with_reserve:91", ""))


def _answer40(summary, look=True, cite=True):
    """What the output check says to an answer that shows commercial crude's four-week change as a fact."""
    ctx = _ctx27(source)
    ch = _agent.get_change(ctx, _COM40, 28)
    if look:
        _agent.get_crude_with_reserve(ctx, 28)
    fact = _Fact(series_id=_COM40, name=ch.name, units=ch.units, latest_period=ch.latest_period, latest_value=ch.latest_value, lookback_days=28,
                 base_period=ch.base_period, base_value=ch.base_value, change_abs=ch.change_abs, change_pct=ch.change_pct)
    try:
        out = _agent.grounded(ctx, DeskAnswer(facts=[fact], cites=["crude_with_reserve:28"] if look and cite else [], summary=summary,
                                              caveats=["A caveat of the model's."]))
        return "", out
    except _Retry as e:
        return str(e), None


_v40 = _cr40.values if _cr40 else {}
_way40 = lambda x: "rose" if x > 0 else "fell"  # noqa: E731
_alone40 = (f"US commercial crude stocks {_way40(_v40.get('commercial_change', 1))} {abs(_v40.get('commercial_change', 0)):,.0f} thousand barrels "
            f"over the four weeks to {_cr40.period if _cr40 else ''}.")
_all40 = (_alone40[:-1] + f", the Strategic Petroleum Reserve {_way40(_v40.get('reserve_change', 1))} {abs(_v40.get('reserve_change', 0)):,.0f} thousand barrels "
          f"and the two together {_way40(_v40.get('together_change', 1))} {abs(_v40.get('together_change', 0)):,.0f} thousand barrels.")
_no40, _ = _made27(lambda: _answer40(_alone40, look=False)) or ("raised", None)
_uncited40, _ = _made27(lambda: _answer40(_alone40, cite=False)) or ("raised", None)
_unsaid40, _ = _made27(lambda: _answer40(_alone40)) or ("raised", None)
_part40, _ = _made27(lambda: _answer40(_alone40[:-1] + ", while the Strategic Petroleum Reserve was drawn down.")) or ("raised", None)
_ok40, _out40 = _made27(lambda: _answer40(_all40)) or ("raised", None)
checks.append(("an answer that gives commercial crude's change as a fact is sent back to make the look; with the look made and not cited, to "
               "cite it; cited and the reserve unsaid, or named without the change of the two together, to say the three",
               "get_crude_with_reserve(lookback_days=28)" in _no40 and "left it out" in _uncited40 and "crude_with_reserve:28" in _uncited40
               and "says the reserve turns the change round" in _unsaid40 and "says the reserve turns the change round" in _part40,
               " | ".join(x[:160] for x in (_no40, _uncited40, _unsaid40, _part40))))
checks.append(("with the three changes said it passes, and code adds what the data does not show about the reserve's barrels",
               _ok40 == "" and _out40 is not None and any(c in (_rd.RESERVE_CAUSE[True], _rd.RESERVE_CAUSE[False]) for c in _out40.caveats),
               _ok40[:300] or str(getattr(_out40, "caveats", None))[:300]))
_code40 = [_rd.RESERVE_CAUSE[True]]
_said40 = {c: _prose35.said_by_code(c, _code40) for c in (
    "Commercial and reserve barrels are reported separately; the data does not show where the reserve barrels went.",
    "The reserve's fall does not establish where its barrels went.",
    "These series do not show whether the barrels released from the reserve reached commercial tanks, refiners or exporters.",
    "The reserve's barrels reached refiners, exporters or commercial tanks, but the series do not show which.",
    "The reserve's fall is larger than the commercial build, but that alone does not establish that releases caused the build.",
    "The data does not show where 14,018 thousand barrels of the reserve went.",
    "The data does not show where the gasoline went.")}
checks.append(("a model's caveat that only says the data does not show where the reserve's barrels went (or whether they reached one place or "
               "another, or which) is left out when code says it; one with a figure, one that says another thing of the reserve, one about "
               "another product, and any of them without code's line, stay",
               [bool(v) for v in _said40.values()] == [True, True, True, True, False, False, False]
               and not any(_prose35.said_by_code(c, []) for c in _said40), str(_said40)))
checks.append(("a value is found in a text as it is and, given in thousands, in millions too; a name of the reserve is 'reserve' or 'SPR' as a word",
               _prose35.quotes_value("together they fell 9,615 thousand barrels", -9615.0) and _prose35.quotes_value("total crude fell 9.6 million barrels", -9615.0)
               and _prose35.quotes_value("fell 9.62 million", -9615.0) and not _prose35.quotes_value("fell 9.5 million barrels", -9615.0)
               and not _prose35.quotes_value("rose 4,403 thousand barrels", -9615.0) and not _prose35.quotes_value("on 2026-12-18", -18.0)
               and bool(_prose35.RESERVE_NAMED.search("the SPR fell")) and bool(_prose35.RESERVE_NAMED.search("the Strategic Petroleum Reserve"))
               and not _prose35.RESERVE_NAMED.search("proved reserves") and not _prose35.RESERVE_NAMED.search("reserved"), ""))

# (b) a storage level and its season; a volatility and its own window
_gas40 = "AGSI.EU.FULL_PCT.D"
_ctxg40 = _ctx27(source)
_obs40 = _made27(lambda: _agent.get_latest(_ctxg40, [_gas40, "PET.RWTC.D"])) or []
checks.append(("the latest value of how full EU gas storage is names its seasonal comparison; a price does not, nor does another gas storage series",
               len(_obs40) == 2 and [lk["key"] for lk in _obs40[0].look_further] == [f"seasonal:{_gas40}:5"] and _obs40[1].look_further == []
               and _sl40.season_look("AGSI.DE.FULL_PCT.D") is not None and _sl40.season_look("AGSI.EU.STORAGE_TWH.D") is None
               and _sl40.season_look(_COM40) is None and _sl40.key_of("get_seasonal", {"series_id": _gas40}) == f"seasonal:{_gas40}:5", str(_obs40)[:300]))


def _gas_answer40(look):
    ctx = _ctx27(source)
    o = _agent.get_latest(ctx, [_gas40])[0]
    season = _agent.get_seasonal(ctx, _gas40, 5) if look else None
    fact = _Fact(series_id=_gas40, name=o.name, units=o.units, latest_period=o.period, latest_value=o.value)
    said = f"EU gas storage was {o.value:.2f}% full on {o.period}." + (f" That is {season.note} of the same week in the last five years." if season else "")
    try:
        _agent.grounded(ctx, DeskAnswer(facts=[fact], cites=[season.key] if season else [], summary=said, caveats=["A caveat."]))
        return ""
    except _Retry as e:
        return str(e)


_gas_no40, _gas_yes40 = _made27(lambda: _gas_answer40(False)), _made27(lambda: _gas_answer40(True))
checks.append(("an answer that gives the storage level alone is sent back to compare it with the season; with the comparison made and cited it passes",
               _gas_no40 is not None and f"get_seasonal(series_id='{_gas40}', years=5)" in _gas_no40 and _gas_yes40 == "", str((_gas_no40, _gas_yes40))[:400]))

_vol40 = _made27(lambda: engine.volatility(source, "PET.RWTC.D", 3, window=20))
_vdoc40 = _made27(lambda: source.action("volatility", _vol40.request["body"])) or {}
_rolled40 = [r["rolling_vol"] for r in _vdoc40.get("rows", []) if r.get("rolling_vol") is not None]
_below40 = len([x for x in _rolled40[:-1] if x < _rolled40[-1]]) + 0 if _rolled40 else 0
checks.append(("the volatility reading ranks its latest rolling value among the rolling values of its own window: the share of the others that "
               "are lower, with the window's lowest, median and highest in percent and how many values there are",
               _vol40 is not None and len(_rolled40) >= 60 and _vol40.values["history.observations"] == len(_rolled40)
               and abs(_vol40.values["history.percentile"] - _below40 / (len(_rolled40) - 1) * 100) < 1e-4
               and _vol40.values["history.low_pct"] == round(min(_rolled40) * 100, 6) and _vol40.values["history.high_pct"] == round(max(_rolled40) * 100, 6)
               and _vol40.values["history.low_pct"] <= _vol40.values["history.median_pct"] <= _vol40.values["history.high_pct"]
               and "history.percentile" in _vol40.note and f"{_vol40.values['history.percentile']:.1f}%" in _vol40.note,
               str({k: v for k, v in (_vol40.values if _vol40 else {}).items() if k.startswith("history.")})))
_rows40 = lambda vals: {"rows": [{"period": "20260101", "rolling_vol": v} for v in vals]}  # noqa: E731
checks.append(("the lowest of a window ranks 0 and the highest 100; rows with no rolling value are not counted; a window with fewer than sixty "
               "rolling values is not ranked",
               engine._more_volatility(None, {}, _rows40([0.5] + [0.2 + i / 1000 for i in range(70)] + [0.1]), {})[0]["history.percentile"] == 0.0
               and engine._more_volatility(None, {}, _rows40([0.2 + i / 1000 for i in range(70)] + [0.9]), {})[0]["history.percentile"] == 100.0
               and engine._more_volatility(None, {}, _rows40([None] * 19 + [0.2 + i / 1000 for i in range(70)]), {})[0]["history.observations"] == 70.0
               and engine._more_volatility(None, {}, _rows40([0.2 + i / 1000 for i in range(59)]), {}) == ({}, ""), ""))
checks.append(("the model is handed the rank with the reading (the day's return alone is kept from it)",
               _vol40 is not None and "history.percentile" in engine.volatility_for_model(_vol40).values
               and "latest.return" not in engine.volatility_for_model(_vol40).values, ""))

# (c) what the two correlation readings measure, and what the arbitrage reading cannot say, in their own text
class _Corr40:
    """The frozen data, with a correlation answer written by hand: it holds the rolling one only."""
    def __getattr__(self, name):
        return getattr(source, name)

    def action(self, name, body):
        if name == "correlation":
            return {"labels": list(body["series"]), "matrix": [[1.0, 0.96], [0.96, 1.0]], "observations": 736}
        return source.action(name, body)


_corr40 = _made27(lambda: engine.correlation(_Corr40(), ["PET.RWTC.D", "PET.RBRTE.D"], 3))
_roll40 = _made27(lambda: engine.rolling_correlation(source, "PET.RWTC.D", "PET.RBRTE.D", 3, window=90))
checks.append(("the correlation and the rolling correlation say in their title and their text that they are of the levels, not of day-to-day changes",
               all(r is not None and "of the levels" in r.title and engine.CORRELATION_OF_LEVELS in r.context and "daily values" not in r.title
                   for r in (_corr40, _roll40)) and "move together" not in _corr40.context, str([(r.title[-60:], r.context[-80:]) for r in (_corr40, _roll40) if r])))
_arb40 = _made27(lambda: _rd.arbitrage(source, "us_crude_to_europe"))
checks.append(("the arbitrage reading opens with what it cannot say, and its title gives no verdict",
               _arb40 is not None and _arb40.context.startswith(_rd.ARB_LIMIT) and "cannot say whether the arbitrage is open" in _rd.ARB_LIMIT
               and not _re.search(r"\b(?:open|closed|shut)\b", _arb40.title), (_arb40.context[:120] if _arb40 else "none")))
_signs40 = _rd.arb_signs(_arb40.values["spread_percentile"], _arb40.values["freight_percentile"], _arb40.values["curve_M12_minus_M1"]) if _arb40 else {}
_way40b = {1: "for", -1: "against", 0: "neither way"}
checks.append(("each price sign points its own way: a spread above the middle of its window for US crude exports and below it against, freight "
               "the other way round, a backwardated curve against and a curve in contango for; the middle and a flat curve neither way",
               _rd.arb_signs(100.0, 94.4, -14.36) == {"spread": 1, "freight": -1, "curve": -1}
               and _rd.arb_signs(12.0, 8.0, 2.5) == {"spread": -1, "freight": 1, "curve": 1}
               and _rd.arb_signs(50.0, 50.0, 0.0) == {"spread": 0, "freight": 0, "curve": 0}, ""))
checks.append(("its text says each of the three signs with the way it points, as the score's own parts have them",
               _arb40 is not None and "Each sign by itself: the Brent-WTI spread" in _arb40.context
               and f"the Brent-WTI spread, at the {_arb40.values['spread_percentile']:.1f} percentile of its window, points "
                   + ("neither way" if not _signs40["spread"] else f"{_way40b[_signs40['spread']]} US crude exports") in _arb40.context
               and f"the freight proxy, at the {_arb40.values['freight_percentile']:.1f} percentile, points "
                   + ("neither way" if not _signs40["freight"] else f"{_way40b[_signs40['freight']]} them") in _arb40.context
               and ("in backwardation" if _arb40.values["curve_M12_minus_M1"] < 0 else "in contango") in _arb40.context,
               (_arb40.context[150:520] if _arb40 else "none")))
_ssn40 = _made27(lambda: engine.seasonal(source, _gas40, 5))
checks.append(("a seasonal comparison says how far the latest value is from the lowest and the highest of those years, positive above the "
               "lowest and below the highest, and that the years are the comparison asked for",
               _ssn40 is not None and abs(_ssn40.values["above_seasonal_min"] - (_ssn40.values["current_value"] - _ssn40.values["seasonal_min"])) < 1e-6
               and abs(_ssn40.values["below_seasonal_max"] - (_ssn40.values["seasonal_max"] - _ssn40.values["current_value"])) < 1e-6
               and (_ssn40.values["above_seasonal_min"] < 0) == (_ssn40.note == "below the range")
               and "above their lowest" in _ssn40.context and "below their highest" in _ssn40.context
               and "are the comparison asked for, not the length of the data" in _ssn40.context
               and _ssn40.value_units.get("above_seasonal_min") == _ssn40.value_units.get("current_value"),
               str({k: v for k, v in (_ssn40.values if _ssn40 else {}).items() if "seasonal_m" in k or k == "current_value"}) + " | " + (_ssn40.context[-260:] if _ssn40 else "")))
# a caveat of the model's that says the correlation is of daily moves is not shown (a caveat with a problem is left
# out, not sent back); one that says what it is stays
_cav40 = _made27(lambda: _prose35.clean_caveats(DeskAnswer(facts=[], readings=[_corr40], summary="The correlation of the two price levels was 0.96.",
                                                           caveats=["Correlation measures how closely daily moves line up, not the size of the price gap.",
                                                                    "The correlation is of price levels over three years, so a shared trend lifts it."]))) or []
checks.append(("a model's caveat that calls a correlation of levels one of daily moves is left out, and one that says levels stays",
               len(_cav40) == 1 and "price levels" in _cav40[0], str(_cav40)))


def _arb_answer40(summary):
    ctx = _ctx27(source)
    r = _agent.get_arbitrage(ctx, "us_crude_to_europe")
    try:
        _agent.grounded(ctx, DeskAnswer(facts=[], cites=[r.key], summary=summary, caveats=["A caveat."]))
        return ""
    except _Retry as e:
        return str(e)


_sc40 = _arb40.values["score"] if _arb40 else 0.0
_arb_first40 = _made27(lambda: _arb_answer40("This reading cannot say whether the arbitrage is open: there is no route freight rate in the data. "
                                              f"The price signs score {_sc40:.2f} on a scale from -2 to +2."))
_arb_second40 = _made27(lambda: _arb_answer40(f"The price signs score {_sc40:.2f} on a scale from -2 to +2. This reading cannot say whether "
                                               "the arbitrage is open."))
_arb_verdict40 = _made27(lambda: _arb_answer40(f"The US crude to Europe arbitrage is not open on this indicator: the score is {_sc40:.2f} on a "
                                                "scale from -2 to +2."))
checks.append(("an answer from the arbitrage reading alone passes when it opens with what the reading cannot say; with the limit second it is "
               "sent back to open with it, and with a verdict it is sent back for the verdict and for the opening",
               _arb_first40 == "" and "Open the summary with what this reading cannot say" in (_arb_second40 or "")
               and "cannot say whether the arbitrage is open or closed" not in (_arb_second40 or "")
               and "cannot say whether the arbitrage is open or closed" in (_arb_verdict40 or "") and "Open the summary" in (_arb_verdict40 or ""),
               " | ".join(str(x)[:200] for x in (_arb_first40, _arb_second40, _arb_verdict40))))
# the outlook reading as the model is handed it: a change that rounds to nought at two decimals is nought
_tiny40 = _Reading(key="eia_outlook:us_crude_production:2027", title="t", period=_dt.date(2026, 12, 1), units="million barrels per day", series_ids=["X"],
                   values={"latest_edition": 14.2963, "edition_before": 14.3, "change_from_edition_before": -0.0037, "change_on_year_before": 0.4263,
                           "change_over_three_editions": 0.0049, "change_since_first_edition": -0.0051})
_seen40 = _rd.outlook_for_model(_tiny40).values
checks.append(("the model is handed a change of the outlook that rounds to nought at two decimals as nought, every other value as it is, and the "
               "reading itself keeps the exact figure",
               _seen40["change_from_edition_before"] == 0.0 and _seen40["change_over_three_editions"] == 0.0 and _seen40["change_since_first_edition"] == -0.0051
               and _seen40["change_on_year_before"] == 0.4263 and _seen40["latest_edition"] == 14.2963 and _seen40["edition_before"] == 14.3
               and _tiny40.values["change_from_edition_before"] == -0.0037, str(_seen40)))
_octx40 = _ctx27(_Editions({_b27: [(_ed(1), 54.0), (_ed(10), 62.25), (_ed(11), 62.253)], _b26: [(_ed(10), 70.0), (_ed(11), 70.0)]}))
_ohand40 = _made27(lambda: _agent.get_eia_outlook(_octx40, "brent", None))
_okept40 = _octx40.deps.readings.get(_ohand40.key) if _ohand40 is not None else None
checks.append(("the outlook tool hands the model that view (a revision of 0.003 as nought) and keeps the exact reading for the page",
               _ohand40 is not None and _okept40 is not None and _ohand40.values["change_from_edition_before"] == 0.0
               and abs(_okept40.values["change_from_edition_before"] - 0.003) < 1e-9 and "unchanged in one edition" in _okept40.context
               and _ohand40.values["change_since_first_edition"] == _okept40.values["change_since_first_edition"] != 0.0,
               str((getattr(_ohand40, "values", None), getattr(_okept40, "values", None)))[:400]))
# the tester's review of 267ee29 (30 Dec 2026). M1: a "cannot" or a "whether" that is not about the verdict lifts nothing,
# in a sentence and in the opening
_arb_stress40 = _made27(lambda: _arb_answer40(f"I cannot stress this enough: the arbitrage is closed at a score of {_sc40:.2f}."))
_arb_though40 = _made27(lambda: _arb_answer40("This reading cannot say whether the arbitrage is open: there is no route freight rate in the data. "
                                               "The arbitrage is open, though the reading cannot see freight."))
_arb_real40 = _made27(lambda: _arb_answer40("This is a price indicator, not an executable arbitrage, and it cannot say whether the route is open "
                                             f"because it holds no route freight rate. The price signs score {_sc40:.2f} on a scale from -2 to +2."))
_arb_noverdict40 = _made27(lambda: _arb_answer40("This is an indicator, not a verdict on whether the arbitrage is open, since route freight "
                                                  f"rates are not in the data. The price signs score {_sc40:.2f} on a scale from -2 to +2."))
_arb_gives40 = _made27(lambda: _arb_answer40("This indicator gives no verdict on the route: it holds no route freight rate. "
                                              f"The price signs score {_sc40:.2f} on a scale from -2 to +2."))
_arb_matter40 = _made27(lambda: _arb_answer40(f"No matter whether freight agrees, the price signs score {_sc40:.2f} on a scale from -2 to +2."))
checks.append(("'I cannot stress this enough: the arbitrage is closed' is sent back for the verdict AND for the opening; a verdict followed by "
               "'though the reading cannot see freight' for the verdict; 'no matter whether' is no opening; the paid checks' own openings "
               "('cannot say whether the route is open', 'not a verdict on whether the arbitrage is open', 'gives no verdict') pass",
               "cannot say whether the arbitrage is open or closed" in (_arb_stress40 or "") and "Open the summary" in (_arb_stress40 or "")
               and "cannot say whether the arbitrage is open or closed" in (_arb_though40 or "") and _arb_real40 == "" and _arb_noverdict40 == "" and _arb_gives40 == ""
               and "Open the summary" in (_arb_matter40 or ""),
               " | ".join(str(x)[:200] for x in (_arb_stress40, _arb_though40, _arb_real40, _arb_noverdict40, _arb_gives40, _arb_matter40))))
# L3: the reserve's barrels with "doesn't"
checks.append(("a model's caveat 'The data doesn't show where the SPR barrels went.' is left out when code says it, and stays without code's line",
               bool(_prose35.said_by_code("The data doesn't show where the SPR barrels went.", _code40))
               and not _prose35.said_by_code("The data doesn't show where the SPR barrels went.", []), ""))
# 267ee29 gave the arbitrage rule a second module-level _CLAUSE_EDGE, which replaced the comparison rule's own (a
# function reads a module's name when it runs): "and", "so", "than" and brackets stopped parting its clauses, and no
# control saw it. Held twice: by a false sentence only the "and" parts, and by the names themselves
_and40 = "Longs rose and shorts did more of the work: 9,888 contracts against 7,467."     # no comma before the "and": a figure's own comma parts a clause too
checks.append(("the comparison rule parts its clauses at 'and': a false 'shorts did more of the work' after it is refused",
               bool(_cmp37(_and40, [_long37, _short37])), str(_cmp37(_and40, [_long37, _short37]))))
import ast as _ast40
import collections as _coll40
import pathlib as _path40
_twice40 = {}
for _f40 in sorted((_path40.Path(__file__).resolve().parent / "es_agent").glob("*.py")):
    _n40 = _coll40.Counter()
    for _node40 in _ast40.parse(_f40.read_text(encoding="utf-8")).body:
        if isinstance(_node40, _ast40.Assign):
            _n40.update(t.id for t in _node40.targets if isinstance(t, _ast40.Name))
        elif isinstance(_node40, _ast40.AnnAssign) and isinstance(_node40.target, _ast40.Name):
            _n40[_node40.target.id] += 1
        elif isinstance(_node40, (_ast40.FunctionDef, _ast40.AsyncFunctionDef, _ast40.ClassDef)):
            _n40[_node40.name] += 1
    _twice40.update({f"{_f40.name}:{k}": v for k, v in _n40.items() if v > 1})
checks.append(("no file of es_agent binds a module-level name twice (the later one would replace the earlier for every function that reads it)",
               not _twice40, str(_twice40)))
# the lines against the balance said again by the model (idea 509; the live answers of 29 and 30 Dec 2026)
_against41 = ("Against the balance of the evidence: US crude stocks over four weeks reads loose (a build of 4,403 thousand barrels against a "
              "usual draw of 8,024); fund positioning in WTI (sentiment, not counted) reads loose (percentile 4.6).")
_bal41 = {c: bool(_prose35.said_by_code(c, [_against41])) for c in (
    "Fund positioning in WTI reads loose, but it is sentiment and is not counted in the balance.",
    "Fund positioning reads loose (WTI managed-money net at the 4.6 percentile), but it is sentiment and is not counted.",
    "US crude stocks over four weeks read loose: a build of 4,403 thousand barrels against a usual draw of 8,024.",
    "Fund positioning reads loose, which often comes before a short-covering rally.",
    "Fund positioning in WTI reads loose at the 12.0 percentile.",
    "Cushing stocks read tight, against the balance.",
    "Fund positioning in WTI is sentiment and is not counted in the balance.",
    "Commercial crude stocks sit inside their five-year seasonal range, so the stock data alone does not show a squeeze.")}
checks.append(("a model's caveat that only says one of code's lines against the balance again is left out (two live forms, and the stocks "
               "line); one that adds a claim, a figure of its own, another line, or no verdict stays, and so does any of them without code's line",
               list(_bal41.values()) == [True, True, True, False, False, False, False, False]
               and not any(_prose35.said_by_code(c, []) for c in _bal41)
               and not any(_prose35.said_by_code(c, ["Not current as of 2026-12-30: 4 EIA petroleum daily series end on 2026-12-22."]) for c in _bal41),
               str(_bal41)))
# JODI's series (idea 259): monthly with no .M in the ID, and in KBD and KBBL
from es_agent import periods as _per41  # noqa: E402
checks.append(("a JODI series is read as monthly though its ID does not end in .M, and KBD and KBBL are thousand barrels per day and thousand barrels",
               _per41.is_monthly("JODI_PRODUCTS.DE.GASOLINE.TOTDEMO") and _per41.is_monthly("JODI.SA.CRUDEOIL.INDPROD")
               and _per41.is_monthly("PET.MCRFPUS2.M") and not _per41.is_monthly("PET.WCESTUS1.W") and not _per41.is_monthly("JODIX.A.B")
               and _per41.all_monthly(["JODI_PRODUCTS.DE.GASOLINE.TOTDEMO"]) and not _per41.is_annual("JODI.SA.CRUDEOIL.INDPROD")
               and _prose35.unit_key("KBD") == _prose35.unit_key("Thousand Barrels per Day") == "thousand barrel per day"
               and _prose35.unit_key("KBBL") == _prose35.unit_key("Thousand Barrels") == "thousand barrel", ""))
# 41. a line for THIS question, by code (idea 517, 30 Dec 2026): a question of what kind of move this is gets the line
# that sends it to get_signals first, in the instructions the model is handed; no other question does, and an earlier
# turn of a conversation does not make the new question one
from pydantic_ai.models.function import FunctionModel as _FM41  # noqa: E402
from es_agent import memory as _mem41  # noqa: E402


class _Seen41(Exception):
    pass


def _handed41(prompt):
    """The instructions the model is handed for a prompt (the run is stopped at its first request)."""
    def model(messages, info):
        raise _Seen41(info.instructions or "")
    try:
        _agent.agent.run_sync(prompt, model=_FM41(model), deps=_agent.Deps(source=source))
    except _Seen41 as e:
        return str(e)
    except Exception as e:      # the library may wrap what a model raises
        seen = e.__cause__ or e.__context__
        return str(seen) if isinstance(seen, _Seen41) else f"RAISED {type(e).__name__}: {e}"
    return "NOT STOPPED"


_kind41 = ["Is the oil price moving with stocks drawing or building?", "Is oil rising with volatility?",
           "Is this move in crude about supply or about demand?", "Is this a squeeze or a glut?"]
_plain41 = ["What is the Brent-WTI spread right now?", "How full is EU gas storage right now?", "How volatile has WTI been lately?"]
_after41 = _mem41.with_context(_plain41[0], [_mem41.Turn(question=_kind41[1], answer="Oil rose while volatility fell.")])
checks.append(("a question of what kind of move this is gets the line that sends it to get_signals first, and no other question does; "
               "after such a question, a new question of another kind does not",
               all(_agent.first_call_line(q) == _agent.FIRST_CALL_SIGNALS for q in _kind41)
               and not any(_agent.first_call_line(q) for q in _plain41) and _agent.first_call_line(_after41) == ""
               and _agent.first_call_line(None) == "" and "get_signals your FIRST tool call" in _agent.FIRST_CALL_SIGNALS,
               str([(q, _agent.first_call_line(q)[:30]) for q in _kind41 + _plain41 + [_after41]])))
_h41 = {q: _handed41(q) for q in (_kind41[1], _plain41[1], _after41)}
checks.append(("the model is handed that line with the standing instructions for such a question, and the standing instructions alone "
               "for another one and for a new question after one",
               _agent.FIRST_CALL_SIGNALS in _h41[_kind41[1]] and _agent.INSTRUCTIONS.strip()[:200] in _h41[_kind41[1]]
               and _agent.FIRST_CALL_SIGNALS not in _h41[_plain41[1]] and _agent.INSTRUCTIONS.strip()[:200] in _h41[_plain41[1]]
               and _agent.FIRST_CALL_SIGNALS not in _h41[_after41],
               str({q[:40]: (len(v), v[-160:]) for q, v in _h41.items()})))
checks.append(("nothing in the section raised an error where a reading was expected", not _raised27[_raised_before40:], str(_raised27[_raised_before40:])[:400]))

# ---- 42. traffic through the Strait of Hormuz: the fuller count first, and a level to measure against (30 Dec 2026) --
# The outside review's item 4 and idea 416. Counts written by a rule a hand can follow: IMF PortWatch saw 100 vessels,
# 60 of them tankers, on every day of 2022, and 3 vessels, 1 of them a tanker, on every day since 2026-10-01; UKMTO
# corroborated 175 transits, 105 of them tankers, in each week. So a week is 25 a day by UKMTO, 25% of the level of
# 2022, and 21 vessels, 3 a day, 3% of it, by PortWatch; tankers 15 a day, 25%, and 7, 1 a day, 1.666667%.
_raised_before42 = len(_raised27)
_U42, _UT42, _A42, _T42 = _rd.HORMUZ_UKMTO_WEEK, _rd.HORMUZ_UKMTO_TANKERS_WEEK, _rd.HORMUZ_PORTWATCH_ALL, _rd.HORMUZ_PORTWATCH_TANKERS
_day42 = lambda a, b: [a + _dt.timedelta(days=k) for k in range((b - a).days + 1)]  # noqa: E731


class _Hz42:
    """The two counts written by hand. `weeks`: the last days of UKMTO's weeks; `to`: PortWatch's last day."""
    def __init__(self, weeks=(_dt.date(2026, 11, 11), _dt.date(2026, 11, 18)), to=_dt.date(2026, 11, 20), without=(), base=365, tankers=True,
                 ukmto_tankers=True, years=None):
        old = _day42(_dt.date(2022, 1, 1), _dt.date(2022, 12, 31))[:base]
        new = [d for d in _day42(_dt.date(2026, 10, 1), to) if d not in without]
        # `years`: other whole years of the all-vessels count, each at one figure a day
        more = sorted((d, v) for y, v in (years or {}).items() for d in _day42(_dt.date(y, 1, 1), _dt.date(y, 12, 31)))
        self.rows = {_A42: [x for x in more if x[0].year < 2022] + [(d, 100.0) for d in old] + [x for x in more if x[0].year > 2022] + [(d, 3.0) for d in new]}
        if tankers:
            self.rows[_T42] = [(d, 60.0) for d in old] + [(d, 1.0) for d in new]
        if weeks:
            self.rows[_U42] = [(d, 175.0) for d in weeks]
            if ukmto_tankers:
                self.rows[_UT42] = [(d, 105.0) for d in weeks]

    def history(self, sid, start=None):
        return [(d, v) for d, v in self.rows.get(sid, []) if start is None or d >= start]

    def meta(self, sid):
        return _Hit(series_id=sid, name=sid, units="transits" if sid.startswith("UKMTO.") else "vessels/day", frequency=sid[-1]) if sid in self.rows else None

    def action(self, name, body):   # the server's stats of a year, as the sheet's ES.Stats rows ask for it; no calendar
        if name != "stats":
            return {}
        year = [v for d, v in self.rows[body["series"]] if body["start"] <= str(d) <= body["end"]]
        return {"mean": round(sum(year) / len(year), 6), "count": len(year)}


_hz42 = _made27(lambda: _rd.hormuz_traffic(_Hz42()))
_v42 = _hz42.values if _hz42 else {}
_near42 = lambda got, want: set(got) == set(want) and all(abs(got[k] - want[k]) < 1e-5 for k in want)  # noqa: E731
checks.append(("Hormuz traffic: UKMTO's week, PortWatch's count of the same seven days, the level of 2022 and each count in percent of it, "
               "each figure with the unit a sentence may say it in",
               _hz42 is not None and _hz42.key == "hormuz_traffic:week" and _hz42.period == _dt.date(2026, 11, 18) and _hz42.series_ids == [_U42, _UT42, _A42, _T42]
               and _near42(_v42, {"ukmto_week": 175.0, "ukmto_a_day": 25.0, "ukmto_pct_of_2022": 25.0, "ukmto_tankers_week": 105.0, "ukmto_tankers_a_day": 15.0,
                                  "ukmto_tankers_pct_of_2022": 25.0, "portwatch_week": 21.0, "portwatch_a_day": 3.0, "portwatch_pct_of_2022": 3.0,
                                  "portwatch_tankers_week": 7.0, "portwatch_tankers_a_day": 1.0, "portwatch_tankers_pct_of_2022": 1.666667,
                                  "portwatch_2022_a_day": 100.0, "portwatch_2022_tankers_a_day": 60.0})
               and {k: u for k, u in _hz42.value_units.items()} == {k: ("percent" if k.endswith("_pct_of_2022") else ("transits" if k.startswith("ukmto") else "vessels")
                                                                        + ("/day" if k.endswith("_a_day") else "")) for k in _v42},
               str((_hz42 and _hz42.series_ids, _v42, _hz42 and _hz42.value_units))))
_t42 = _hz42.context if _hz42 else ""
checks.append(("its text opens with UKMTO's count and the week's last day, gives PortWatch's count after it, then the level of 2022 named as PortWatch's "
               "and as another count, the percent as a rough measure, that both are minimums, and that a ship is not a cargo",
               _t42.startswith("UKMTO corroborated 175 transits of the Strait of Hormuz in the seven days to 2026-11-18, 25.0 a day; 105 of them were tankers, 15.0 a day.")
               and 0 < _t42.find("IMF PortWatch, which counts only the ships that broadcast their position, counted 21 vessels in the same seven days, 3.0 a day, 7 of them tankers.")
               < _t42.find("IMF PortWatch's average of 2022 (another count than UKMTO's") < _t42.find("100.0 vessels a day, 60.0 of them tankers.")
               < _t42.find("UKMTO's count of all vessels is 25.0% of that 2022 level, and its count of tankers 25.0%: two different counts, so a rough measure.")
               < _t42.find("Both counts are minimums.") < _t42.find("A transit is one ship, not a cargo: neither count says how many barrels passed.")
               and not re.search(r"disrupt|normal", _t42 + _hz42.note + _hz42.title), _t42))
_busy42 = "2022 was the busiest full year of PortWatch's count from 2019 to 2025, so it is a high level to measure against."
_yr42 = {k: _made27(lambda y=y: _rd.hormuz_traffic(_Hz42(years=y))) for k, y in
         {"the busiest": {2019: 70.0, 2021: 80.0, 2023: 99.0, 2025: 85.0}, "another year busier": {2019: 70.0, 2023: 101.0, 2025: 85.0},
          "two years only": {2023: 90.0}}.items()}
_yr_alone42 = _made27(lambda: _rd.hormuz_traffic(_Hz42(weeks=(), years={2019: 70.0, 2021: 80.0, 2023: 99.0, 2025: 85.0})))
checks.append(("the text says that 2022 was the busiest full year of the count, right after the level, when the data has it so over three full years or more, "
               "in both forms; not when another year was busier, not from two years; the figures are the same either way",
               all(r is not None for r in _yr42.values()) and _yr_alone42 is not None
               and "60.0 of them tankers. " + _busy42 + " UKMTO's count of all vessels is 25.0%" in _yr42["the busiest"].context
               and "60.0 of them tankers. " + _busy42 + " The seven days are" in _yr_alone42.context
               and "busiest" not in _yr42["another year busier"].context and "busiest" not in _yr42["two years only"].context and "busiest" not in _t42
               and all(r.values == _v42 for r in _yr42.values()), str({k: r and r.context[300:520] for k, r in _yr42.items()})))
def _hz_at42(day, **k):
    """The reading as it would be made on `day`: the clock is set there and put back."""
    was = _os2.environ.get("LIBRARIAN_TODAY")
    _os2.environ["LIBRARIAN_TODAY"] = str(day)
    try:
        return _made27(lambda: _rd.hormuz_traffic(_Hz42(**k)))
    finally:
        _os2.environ["LIBRARIAN_TODAY"] = was


# late in a year that has 350 days already and is the busiest so far: it is not a full year, and is not counted
_dec42 = _hz_at42(_dt.date(2026, 12, 28), weeks=(_dt.date(2026, 12, 23),), to=_dt.date(2026, 12, 27), years={2019: 70.0, 2021: 80.0, 2026: 200.0})
checks.append(("the year still running is not a full year, however many of its days the count holds",
               _dec42 is not None and "2022 was the busiest full year of PortWatch's count from 2019 to 2022" in _dec42.context, str(_dec42 and _dec42.context[300:560])))
_no42 = {"no week by UKMTO": _Hz42(weeks=()), "a week 17 days old": _Hz42(weeks=(_dt.date(2026, 11, 4),), to=_dt.date(2026, 11, 21))}
_alone42 = {k: _made27(lambda s=s: _rd.hormuz_traffic(s)) for k, s in _no42.items()}
checks.append(("with no week by UKMTO of the last sixteen days it is PortWatch's last seven days alone, and its text says so first; a week sixteen days old is still read",
               all(r is not None and r.key == "hormuz_traffic:week" and r.series_ids == [_A42, _T42] and not any(k.startswith("ukmto") for k in r.values)
                   and r.context.startswith("No recent count by UKMTO is in the data, so this is IMF PortWatch's count alone")
                   and "21 vessels passed the Strait of Hormuz in the seven days to" in r.context and "3.0% of that level for all vessels and 1.7% for tankers" in r.context
                   and r.context.endswith("A transit is one ship, not a cargo: neither count says how many barrels passed.") for r in _alone42.values())
               and _alone42["no week by UKMTO"].period == _dt.date(2026, 11, 20) and _alone42["a week 17 days old"].period == _dt.date(2026, 11, 21)
               and "ukmto_week" in (_made27(lambda: _rd.hormuz_traffic(_Hz42(weeks=(_dt.date(2026, 11, 5),)))) or _hz42).values,
               str({k: r and (r.period, r.series_ids, r.context[:120]) for k, r in _alone42.items()})))
_late42 = _made27(lambda: _rd.hormuz_traffic(_Hz42(to=_dt.date(2026, 11, 16))))
_fewer42 = _made27(lambda: _rd.hormuz_traffic(_Hz42(ukmto_tankers=False)))
checks.append(("where PortWatch does not reach UKMTO's week yet the text says so and gives no PortWatch count of it; without UKMTO's tanker count the tanker figures are left out",
               _late42 is not None and not any(k.startswith("portwatch_") and "2022" not in k for k in _late42.values)
               and "does not reach those seven days yet (its last day is 2026-11-16)" in _late42.context and _late42.values["ukmto_pct_of_2022"] == 25.0
               and _fewer42 is not None and not any("ukmto_tankers" in k for k in _fewer42.values) and "its count of tankers" not in _fewer42.context
               and _fewer42.series_ids == [_U42, _A42, _T42] and _fewer42.values["portwatch_tankers_week"] == 7.0,
               str((_late42 and _late42.context, _fewer42 and _fewer42.series_ids))))
checks.append(("no reading: without one of PortWatch's two series, with fewer than 350 days of 2022, and, without UKMTO, with PortWatch older than sixteen days or a day of its seven missing",
               _rd.hormuz_traffic(_Hz42(tankers=False)) is None and _rd.hormuz_traffic(_Hz42(base=349)) is None and _rd.hormuz_traffic(_Hz42(base=350)) is not None
               and _rd.hormuz_traffic(_Hz42(weeks=(), to=_dt.date(2026, 11, 4))) is None and _rd.hormuz_traffic(_Hz42(weeks=(), to=_dt.date(2026, 11, 5))) is not None
               and _rd.hormuz_traffic(_Hz42(weeks=(), without=(_dt.date(2026, 11, 17),))) is None and _rd.hormuz_traffic(_Editions({})) is None, ""))
_ahead42 = _made27(lambda: _rd.hormuz_traffic(_Hz42(weeks=(_dt.date(2026, 11, 18), _dt.date(2026, 11, 25)), to=_dt.date(2026, 11, 28))))
_ahead_alone42 = _made27(lambda: _rd.hormuz_traffic(_Hz42(weeks=(), to=_dt.date(2026, 11, 28))))
checks.append(("a week or a day dated after today is not read: the reading is of the newest week that has ended, and of PortWatch's days to today",
               _ahead42 is not None and _ahead42.period == _dt.date(2026, 11, 18) and _ahead42 == _hz42.model_copy(update={}) and _ahead42.values == _v42
               and _ahead_alone42 is not None and _ahead_alone42.period == _dt.date(2026, 11, 21), str((_ahead42 and _ahead42.period, _ahead_alone42 and _ahead_alone42.period))))
checks.append(("it rebuilds from its key and from no other; the tool gives it with its units and owes itself no look; with no reading the tool says why",
               _rd.compute(_Hz42(), "hormuz_traffic:week") == _hz42 and _rd.compute(_Hz42(), "hormuz_traffic:day") is None
               and _sl.key_of("get_hormuz_traffic", {}) == "hormuz_traffic:week" == _sl.HORMUZ_LOOK["key"], ""))
_tool42 = _made27(lambda: _agent.get_hormuz_traffic(_ctx27(_Hz42())))
_tool_alone42 = _made27(lambda: _agent.get_hormuz_traffic(_ctx27(_Hz42(weeks=()))))
try:
    _agent.get_hormuz_traffic(_ctx27(_Hz42(tankers=False)))
    _none42 = "answered"
except _Retry as e:
    _none42 = str(e)
checks.append(("the tool: the reading as it is, no look owed by either form, and a refusal that names what is missing",
               _tool42 == _hz42 and _tool42.look_further == [] and _tool42.value_units == _hz42.value_units
               and _tool_alone42 is not None and _tool_alone42.look_further == [] and "lack the year 2022" in _none42, str((_none42, _tool42 and _tool42.look_further))))
_cav42 = lambda *rs: _agent.code_caveats(_Hz42(), DeskAnswer(summary="x", facts=[], readings=list(rs)))  # noqa: E731
checks.append(("code adds, once, that a count of ships is not barrels, and the line on counts from broadcast positions, under an answer that cites the reading; "
               "the first under no other answer",
               _hz42 is not None and _cav42(_hz42).count(_rd.HORMUZ_NOT_BARRELS) == 1 and _cav42(_hz42, _hz42).count(_rd.HORMUZ_NOT_BARRELS) == 1
               and any(c.startswith(_rd.POSITION_COUNT) and "UKMTO's corroborated transits" in c for c in _cav42(_hz42))
               and _rd.HORMUZ_NOT_BARRELS not in _cav42(_pc) and _rd.HORMUZ_NOT_BARRELS not in _cav42(live)
               and _rd.HORMUZ_NOT_BARRELS.startswith("Ships, not barrels: ") and not re.search(r"\d", _rd.HORMUZ_NOT_BARRELS), str(_cav42(_hz42))))
# the sheet: every row's formula gives the reading's value, for both forms; a changed value is seen
_sheets42 = {k: _made27(lambda r=r, s=s: (_xl40.for_reading(r, s), s)) for k, (r, s) in
             {"with UKMTO": (_hz42, _Hz42()), "PortWatch alone": (_alone42["no week by UKMTO"], _no42["no week by UKMTO"]), "no tanker week": (_fewer42, _Hz42(ukmto_tankers=False)),
              "PortWatch behind": (_late42, _Hz42(to=_dt.date(2026, 11, 16)))}.items()}
_rows42 = {k: len(v[0][0].rows) if v and v[0] else 0 for k, v in _sheets42.items()}
checks.append(("the sheet: one for each form of the reading, every formula gives the value beside it (UKMTO's week by ES.Value, PortWatch's seven days each "
               "by ES.Value and added, the mean of 2022 by ES.Stats, the rest worked out), and the first row is the week's last day",
               all(v is not None and len(v[0]) == 1 and _xl40.problems(v[0][0], v[1]) == [] for v in _sheets42.values())
               and _rows42 == {"with UKMTO": 28, "PortWatch alone": 22, "no tanker week": 25, "PortWatch behind": 8}
               and _sheets42["with UKMTO"][0][0].rows[0].formula == '=ES.Value("UKMTO.HORMUZ.TOTAL.W","2026-11-18")'
               and '=ES.Stats("PORTWATCH.HORMUZ.TRANSITS.D","2022-01-01","2022-12-31","mean")' in [r.formula for r in _sheets42["with UKMTO"][0][0].rows]
               and {r.value for r in _sheets42["with UKMTO"][0][0].rows} >= set(_v42.values()), str(_rows42)))
_bent42 = _hz42.model_copy(update={"values": dict(_v42, ukmto_pct_of_2022=26.0)}) if _hz42 else None
checks.append(("a reading whose percent is not its count over the level of 2022 is seen by its sheet; a day missing from the source gives no sheet",
               _bent42 is not None and any("percent of the 2022 level" in p for p in _xl40.problems(_xl40.for_reading(_bent42, _Hz42())[0], _Hz42()))
               and _xl40.for_reading(_hz42, _Hz42(without=(_dt.date(2026, 11, 14),))) == [], ""))


def _opening42(summary, reading=None, more=()):
    return _prose_b.hormuz_opening(DeskAnswer(summary=summary, facts=[], readings=[reading or _hz42, *more]))


_lvl42 = " The level to measure against is PortWatch's average of 2022, 100.0 vessels a day."
_first42 = "UKMTO corroborated 175 transits of the Strait of Hormuz in the seven days to 2026-11-18, 25.0 a day."
checks.append(("the opening: UKMTO's count before PortWatch's; an answer about Hormuz alone also gives UKMTO's count in a sentence that names UKMTO and the level of 2022 with its year",
               _opening42(_first42 + _lvl42) == "" and _opening42(_first42 + " That is 25.0% of the 2022 level by PortWatch's count.") == ""
               and "Open with UKMTO's count" in _opening42("PortWatch counted 21 vessels in the seven days to 2026-11-18. " + _first42 + _lvl42)
               and "Open with UKMTO's count" in _opening42("By AIS, 3.0 vessels a day passed. " + _first42 + _lvl42)
               and "the level to measure it against" in _opening42(_first42) and "UKMTO's count of the week" not in _opening42(_first42)
               and "UKMTO's count of the week" in _opening42("Traffic is at 25.0% of the 2022 level.") and "the level to measure" not in _opening42("Traffic is at 25.0% of the 2022 level.")
               and "UKMTO's count of the week" in _opening42("UKMTO says traffic is low. PortWatch counted 21 vessels in the week, against 100.0 a day in 2022.")
               and "UKMTO's count of the week" in _opening42("Traffic through Hormuz is far below normal.") and "with the year" in _opening42("Traffic through Hormuz is far below normal.")
               # the level's figure without its year is no labelled level; UKMTO's count in a sentence that does not name UKMTO is not UKMTO's count said
               and "with the year" in _opening42(_first42 + " The usual level is 100.0 vessels a day.")
               and "UKMTO's count of the week" in _opening42("UKMTO says traffic is low. There were 175 transits in the week, 25.0% of the 2022 level."),
               _opening42(_first42)))
checks.append(("beside a reading of another subject the summary still names UKMTO before PortWatch and owes no figure; the form without UKMTO owes nothing; "
               "an answer without the reading owes nothing",
               _opening42("WTI rose.", more=[live]) == "" and "Open with UKMTO's count" in _opening42("PortWatch saw 21 vessels; UKMTO corroborated 175.", more=[live])
               and _opening42("PortWatch counted 21 vessels.", reading=_alone42["no week by UKMTO"]) == ""
               and _prose_b.hormuz_opening(DeskAnswer(summary="PortWatch counted 21 vessels.", facts=[], readings=[_pc])) == "", ""))


def _answer42(summary):
    """What the output check says to an answer from the Hormuz reading with this summary."""
    ctx = _ctx27(_Hz42())
    r = _agent.get_hormuz_traffic(ctx)
    try:
        return "", _agent.grounded(ctx, DeskAnswer(facts=[], cites=[r.key], summary=summary, caveats=["A caveat of the model's."]))
    except _Retry as e:
        return str(e), None


def _asked42(question, summary):
    """The output check's word on this summary under this question."""
    ctx = _NS24(deps=_agent.Deps(source=_Hz42()), tool_call_id="t", prompt=question)
    r = _agent.get_hormuz_traffic(ctx)
    try:
        _agent.grounded(ctx, DeskAnswer(facts=[], cites=[r.key], summary=summary, caveats=[]))
        return ""
    except _Retry as e:
        return str(e)


_q42 = {q: _made27(lambda q=q: _asked42(q, _first42)) for q in ("How many tankers went through the Strait of Hormuz on the latest day of data?",
                                                              "Is tanker traffic through Hormuz normal?")}
checks.append(("the output check reads the question: UKMTO's count alone passes under a question about the latest day and is sent back for the level under a question about normal",
               list(_q42.values())[0] == "" and "PortWatch's average of 2022" in (list(_q42.values())[1] or ""), str(_q42)[:300]))
_ok42, _out42 = _made27(lambda: _answer42(_t42)) or ("raised", None)
_lead42, _ = _made27(lambda: _answer42("PortWatch counted 21 vessels in the seven days to 2026-11-18. " + _first42 + _lvl42)) or ("raised", None)
_bare42, _ = _made27(lambda: _answer42(_first42)) or ("raised", None)
checks.append(("the output check: the reading's own text passes as a summary, with code's two lines under it; a summary that opens with PortWatch's count, "
               "or gives no level of 2022, is sent back with what to say",
               _ok42 == "" and _out42 is not None and _rd.HORMUZ_NOT_BARRELS in _out42.caveats and any(c.startswith(_rd.POSITION_COUNT) for c in _out42.caveats)
               and "Open with UKMTO's count" in _lead42 and "PortWatch's average of 2022, 100.0 vessels a day" in _bare42,
               " | ".join(x[:200] for x in (_ok42, _lead42, _bare42))))
# what the first paid check showed (30 Dec 2026): a percent beside PortWatch's level, a question about one day, the model's repeat of code's line
_day42q = "How many tankers went through the Strait of Hormuz on the latest day of data?"
_op42 = lambda s, q: _prose_b.hormuz_opening(DeskAnswer(summary=s, facts=[], readings=[_hz42]), q)  # noqa: E731
checks.append(("under a question about one day's count the level of 2022 is not owed, UKMTO's count still is and so is the order; under any other question, or none, the level is owed",
               _op42(_first42, _day42q) == "" and _op42(_first42, "How many ships passed on 2026-11-18?") == "" and _op42(_first42, "How many vessels crossed Hormuz yesterday?") == ""
               and _op42(_first42, "What was the tanker count through Hormuz on 2026-11-18?") == ""
               and "UKMTO's count of the week" in _op42("Few ships passed.", _day42q) and "the level to measure" not in _op42("Few ships passed.", _day42q)
               and "Open with UKMTO's count" in _op42("PortWatch saw 3 vessels. " + _first42, _day42q)
               and "the level to measure" in _op42(_first42, "Is tanker traffic through Hormuz normal?") and "the level to measure" in _op42(_first42, None)
               and "the level to measure" in _op42(_first42, "How many ships pass in a day these days?")
               # a question about normal that names a day is still a question about normal (the tester's M1)
               and all("the level to measure" in _op42(_first42, q) for q in (
                   "Is tanker traffic through Hormuz normal today?", "Is Hormuz traffic back to normal yet, as of the latest day?",
                   "How does Hormuz traffic on the latest day compare with normal?", "Is the latest day's count typical?", "Has traffic recovered on the latest day?",
                   # the tester's M1b: a one-day question is let off only when it asks for a count and has no word of a level
                   "Is traffic through Hormuz still disrupted today?", "Is Hormuz traffic still down today?", "Is traffic through Hormuz low today?",
                   "Is the latest day's Hormuz traffic below pre-war levels?", "How does today's Hormuz count stand against 2022?",
                   "Is Hormuz traffic higher or lower than before the war, on the latest day?", "Is traffic through Hormuz still below baseline today?",
                   "Has Hormuz traffic picked up today?", "What passed yesterday?", "How many ships passed today, and is that low?")),
               _op42(_first42, _day42q)))
# idea 532 (31 Dec 2026): what the release gate of 590352c and the tester's confirm of it found
_semi42 = "UKMTO gives no count for a single day in this data; its latest figure is 175 transits in the seven days to 2026-11-18, or 25.0 a day."
_given42 = _made27(lambda: _asked42(_day42q, "UKMTO says traffic is low; PortWatch counted 175 vessels in the seven days to 2026-11-18.")) or ""
checks.append(("UKMTO's count after a semicolon, in the sentence that names UKMTO, is UKMTO's count said (a true summary was sent back by the release gate); "
               "after a full stop it is not, and UKMTO's count given to PortWatch after a semicolon is still refused by the sentence's own rule",
               _op42(_semi42, _day42q) == "" and "the level to measure" in _op42(_semi42, None) and "UKMTO's count of the week" not in _op42(_semi42, None)
               and _op42(_semi42 + _lvl42, None) == ""
               and "UKMTO's count of the week" in _op42("UKMTO says traffic is low. There were 175 transits in the seven days to 2026-11-18.", _day42q)
               and "UKMTO's count of the week" in _op42("Few ships passed; UKMTO says so.", _day42q)
               and "is UKMTO's count; the sentence says it of PortWatch" in _given42, _given42[:200] + " | " + _op42(_semi42, _day42q)[:200]))
# the paid check of 31 Dec 2026: asked for one day's count the model gave UKMTO's own count of that day, and was sent back for the week's
_dayf42 = [_Fact(series_id="UKMTO.HORMUZ.TOTAL.D", name="UKMTO transits of the Strait of Hormuz", units="transits", latest_period=_dt.date(2026, 11, 18),
                      latest_value=9.0, lookback_days=3, base_period=_dt.date(2026, 11, 15), base_value=33.0, change_abs=-24.0, change_pct=-72.73)]
_pwf42 = [_dayf42[0].model_copy(update={"series_id": "PORTWATCH.HORMUZ.TRANSITS.D"})]
_opf42 = lambda s, q, facts=_dayf42: _prose_b.hormuz_opening(DeskAnswer(summary=s, facts=facts, readings=[_hz42]), q)  # noqa: E731
_d42 = "UKMTO corroborated 33 transits of the Strait of Hormuz on 2026-11-15. Its count for 2026-11-18 was 9 transits."
checks.append(("under a question about one day's count, UKMTO's count of a day from a fact of UKMTO's own series is UKMTO's count said; not under another question, "
               "not a fact of PortWatch's series, not in a sentence that does not name UKMTO, and not a number no fact holds",
               _opf42(_d42, "How many ships passed Hormuz on 15 November 2026?") == "" and _opf42(_d42, "How many ships passed Hormuz on 2026-11-15?") == ""
               and _opf42("UKMTO's count for the latest day, 2026-11-18, was 9 transits.", _day42q) == ""
               and "UKMTO's count of the week" in _opf42(_d42, "Is tanker traffic through Hormuz normal?") and "UKMTO's count of the week" in _opf42(_d42, None)
               and "UKMTO's count of the week" in _opf42(_d42, "How many ships passed Hormuz on 15 November 2026, and is that a lot?")
               and "UKMTO's count of the week" in _opf42(_d42, "How many ships passed Hormuz on 15 November 2026?", _pwf42)
               and "UKMTO's count of the week" in _opf42(_d42, "How many ships passed Hormuz on 15 November 2026?", [])
               and "UKMTO's count of the week" in _opf42("UKMTO reports each day. There were 33 transits on 2026-11-15.", "How many ships passed Hormuz on 15 November 2026?")
               and "UKMTO's count of the week" in _opf42("UKMTO corroborated 34 transits on 2026-11-15.", "How many ships passed Hormuz on 15 November 2026?")
               and "Open with UKMTO's count" in _opf42("PortWatch saw 3 vessels. " + _d42, "How many ships passed Hormuz on 15 November 2026?"),
               _opf42(_d42, "How many ships passed Hormuz on 15 November 2026?")))
# the tester's review of 944fa84 (31 Dec 2026): L1 the series, L2 whose figure, the sentence ends, L4 two days
_q15 = "How many ships passed Hormuz on 15 November 2026?"
_other42 = [_dayf42[0].model_copy(update={"series_id": s}) for s in ("UKMTO.HORMUZ.TOTAL.W", "UKMTO.HORMUZ.INBOUND.W", "UKMTO.HORMUZ.US_CORROBORATED_PCT.W",
                                                                     "UKMTO.HORMUZ.TANKERS.W", "UKMTO.HORMUZ.TOTAL.DX")]
checks.append(("UKMTO's count of a day is a value of UKMTO's daily count of all vessels and of no other UKMTO series; the figure is said of UKMTO, not only "
               "beside its name; a sentence ends at ? and ! too",
               all("UKMTO's count of the week" in _opf42(_d42, _q15, [f]) for f in _other42)
               and "UKMTO's count of the week" in _opf42("UKMTO gives no count for that day, but PortWatch counted 33 vessels on 2026-11-15.", _q15)
               and "UKMTO's count of the week" in _opf42("UKMTO gives no count for that day; PortWatch counted 33 vessels on 2026-11-15.", _q15)
               and _opf42("PortWatch has no figure for that day, but UKMTO corroborated 33 transits on 2026-11-15.", _q15) != ""    # the order is still owed
               and "Open with" in _opf42("PortWatch has no figure for that day, but UKMTO corroborated 33 transits on 2026-11-15.", _q15)
               and _opf42("There were 33 transits on 2026-11-15, by UKMTO's corroborated count.", _q15) == ""
               # PortWatch named in passing takes no figure, and AIS or "broadcast" never does (the tester's N1); where it is said to count, it does
               and all(_op42(s + _lvl42, None) == "" for s in (
                   "UKMTO, unlike PortWatch, corroborated 175 transits in the seven days to 2026-11-18, 25.0 a day.",
                   "UKMTO, which counts ships AIS cannot see, corroborated 175 transits in the seven days to 2026-11-18.",
                   "UKMTO, from ship reports as well as broadcast positions, corroborated 175 transits in the seven days to 2026-11-18.",
                   "No: UKMTO's count, a different one from PortWatch's, is 175 transits in the seven days to 2026-11-18."))
               and _op42("UKMTO's count is 25.0% of PortWatch's 2022 level of 100.0 vessels a day: 175 transits in the seven days to 2026-11-18.", None) == ""
               and _op42("UKMTO's count is far below PortWatch's count of 2022, 100.0 vessels a day: 175 transits in the seven days to 2026-11-18.", None) == ""
               and all("UKMTO's count of the week" in _op42(s + _lvl42, None) for s in (
                   "UKMTO has a count, but PortWatch counted 175 vessels in the seven days to 2026-11-18.",
                   "UKMTO has a count; PortWatch's count was 175 in the seven days to 2026-11-18.",
                   "UKMTO has a count, and by PortWatch 175 vessels passed in the seven days to 2026-11-18.",
                   "UKMTO has a count, and PortWatch shows 175 vessels in the seven days to 2026-11-18."))
               # with no name before the figure, the first after it decides
               and "UKMTO's count of the week" in _opf42("UKMTO publishes a count. There were 33 transits on 2026-11-15 by PortWatch's count, not UKMTO's.", _q15)
               and "UKMTO's count of the week" in _op42("UKMTO says traffic is low; PortWatch counted 175 vessels in the seven days to 2026-11-18.", _day42q)
               and _op42("By UKMTO's count, which is not PortWatch's, 175 transits passed in the seven days to 2026-11-18.", _day42q) == ""
               and all("UKMTO's count of the week" in _op42(f"UKMTO says traffic is low{e} There were 175 transits in the seven days to 2026-11-18.", _day42q)
                       for e in ".!?"),
               str([f.series_id for f in _other42 if "UKMTO's count of the week" not in _opf42(_d42, _q15, [f])])))
checks.append(("two dated days are one day set against another, and small, large, many and ago are words of a level: the level is owed; a day written short, "
               "or with its weekday, is a day",
               all("the level to measure" in _op42(_first42, q) for q in (
                   "How many ships passed on 18 November 2026 and on 18 November 2025?", "How many ships passed on 2026-11-18 and on 2026-11-11?",
                   "How many ships passed yesterday, and is that a small number?", "How many ships passed yesterday, and how many a year ago?",
                   "How many ships passed yesterday, and is it many?", "How many ships passed yesterday, and is that a large count?"))
               and all(_op42(_first42, q) == "" for q in (
                   "How many ships passed Hormuz on Nov 18?", "How many ships passed Hormuz on 18 Nov 2026?", "How many ships passed Hormuz on Nov. 18, 2026?",
                   "How many ships passed Hormuz on Wednesday 18 November 2026?", "How many ships passed Hormuz on Wed, Nov 18?",
                   "How many ships passed on the latest day, 2026-11-18?")),
               str([q for q in ("How many ships passed Hormuz on Nov 18?", "How many ships passed Hormuz on 18 Nov 2026?",
                                "How many ships passed Hormuz on Wednesday 18 November 2026?") if _op42(_first42, q)])))
checks.append(("a one-day question that asks for a count and for a level in other words still owes the level (the tester's L3: a lot, relative, pre-crisis, vs, "
               "the norm; the year and pre-war); a day written in words is a day, and its own year is no level",
               all("the level to measure" in _op42(_first42, q) for q in (
                   "How many ships passed Hormuz today, and is that a lot?", "How many tankers passed on the latest day relative to pre-crisis?",
                   "How many ships passed yesterday vs. the norm?", "How many ships passed today versus a usual day?",
                   "How many ships passed Hormuz today vs 2022?", "How many ships passed on the latest day, against pre-war?",
                   "How many ships passed on 18 November 2026 vs 2022?", "How many ships passed on 18 November 2026, and how does that sit beside November 2022?",
                   "How many ships passed in November 2026?", "Was traffic on 18 November 2026 normal?",
                   # each word by itself, with no other word of a level beside it
                   "How many ships passed Hormuz today vs Suez?", "How many ships passed today versus last month?",
                   "How many ships passed yesterday relative to Suez?", "How many ships passed yesterday, and how many pre-war?",
                   "How many ships passed today, and how many pre-crisis?", "How many ships passed today, and what is the norm?",
                   "How many ships passed yesterday, and how many in 2022?"))
               and all(_op42(_first42, q) == "" for q in (
                   "How many ships passed Hormuz on 18 November 2026?", "How many tankers crossed on November 18?",
                   "How many tankers crossed on the 18th of November, 2026?", "What was the count of vessels through Hormuz on November 18th, 2026?")),
               str([q for q in ("How many ships passed Hormuz on 18 November 2026?", "How many tankers crossed on November 18?") if _op42(_first42, q)])))
_code42 = [_rd.HORMUZ_NOT_BARRELS, _rd.position_counts([_T42])]
_out42c = ["Neither count says how many barrels passed; both are minimums and transits are ships, not cargoes.",
           "Both counts are minimums. A transit is one ship, not a cargo, and neither count shows how much oil passed.",
           "A transit is one ship, not a cargo; neither count shows how many barrels passed through the strait.",
           "The counts show how many ships transited, not how many barrels; neither count says how much oil passed through the strait.",
           "Both counts are minimums: PortWatch counts only ships that broadcast their position, so tankers that switch AIS off are missed, and neither count says how many barrels passed."]
_stay42c = ["Neither count says how many barrels passed: at 2 million barrels a tanker that would be a guess.",           # a figure of its own
            "The counts do not say how much oil passed, and in a conflict many tankers sail dark.",                       # a point of its own
            "UKMTO's record starts in 2026-11, so the 2022 level is PortWatch's count, not UKMTO's.",
            "Neither count says how many barrels passed, and Iran's own exports are not shown separately.",
            "The UKMTO figure is a weekly total divided by seven for the daily average, not a count for one day alone."]
checks.append(("a caveat of the model's that only says again that ships are not barrels is left out under code's line, five as the live model wrote them; "
               "one with a figure or a point of its own stays, and without code's line every one stays",
               all(_prose_b.said_by_code(c, _code42) == "code's caveat that ships are not barrels says it" for c in _out42c)
               and not any(_prose_b.said_by_code(c, _code42) for c in _stay42c)
               and not any(_prose_b.said_by_code(c, _code42[1:]) == "code's caveat that ships are not barrels says it" for c in _out42c)
               # a caveat made of the point's own words alone: left out under code's line, kept under an answer that has no such line
               and _prose_b.said_by_code("These cannot show the cargo.", _code42) and _prose_b.said_by_code("These cannot show the cargo.", []) == "",
               str([c for c in _out42c if not _prose_b.said_by_code(c, _code42)] + [c for c in _stay42c if _prose_b.said_by_code(c, _code42)])))
_inst42 = _agent.INSTRUCTIONS.split("- Strait of Hormuz:")[1].split("\n- ")[0]
checks.append(("the model is told to call the reading first for a question about traffic through Hormuz, to open with UKMTO's count, to name the level of 2022 as "
               "PortWatch's, not to speak of barrels, and not to rank a count over a window; the tool is in the list of tools",
               all(s in " ".join(_inst42.split()) for s in ("make get_hormuz_traffic your FIRST call", "Open the summary with UKMTO's count", "PortWatch's count of 2022",
                                                            "does not speak of barrels", "Do not rank a count with get_percentile"))
               and "get_percentile with years 3 or more" not in _agent.INSTRUCTIONS and "get_hormuz_traffic (transits of the Strait of Hormuz" in _agent.INSTRUCTIONS
               and "never open with PortWatch's count" in (_agent.get_hormuz_traffic.__doc__ or ""), _inst42[-500:]))
_fx42 = _made27(lambda: _rd.hormuz_traffic(source))
checks.append(("on the frozen data, which ends before UKMTO's record starts, it is the form without UKMTO, and its sheet's formulas give its values",
               _fx42 is not None and _fx42.series_ids == [_A42, _T42] and _fx42.context.startswith("No recent count by UKMTO")
               and abs(_fx42.values["portwatch_2022_a_day"] - 93.528767) < 1e-6 and abs(_fx42.values["portwatch_2022_tankers_a_day"] - 57.726027) < 1e-6
               and [_xl40.problems(s, source) for s in _xl40.for_reading(_fx42, source)] == [[]], str(_fx42 and _fx42.context[:200])))
checks.append(("nothing in section 42 raised an error where a reading, a tool's answer or a sheet was expected", not _raised27[_raised_before42:], str(_raised27[_raised_before42:])[:400]))

# ---- 43. A group ranked, and a part against the rest of its total (idea 504, 31 Dec 2026) ---------------------------
# The adviser's answer review, questions 078 and 089: "Slovakia has the least gas in storage of the EU countries
# checked" (five of eighteen, and by how full where the question was how much), and the Permian set against a US
# total that includes it. Two readings made by code: every EU country on one day, ranked both ways; a part, its
# total and the rest.
_raised_before43 = len(_raised27)
import re as _re43  # noqa: E402
_D43 = _dt.date(2026, 11, 19)
_TABLE43 = {"DE": (50.0, 100.0), "FR": (70.0, 80.0), "IT": (80.0, 150.0), "SE": (90.0, 0.5), "SK": (30.0, 12.0), "PT": (95.0, 3.0)}


class _Gs43:
    """Gas storage written by hand: country code -> (percent full, TWh held) on one day. `absent`: countries that have
    the two series and no figure on that day."""
    def __init__(self, table=None, day=_D43, absent=(), eu=(60.0, 500.0)):
        self.rows = {}
        for code, (full, held) in {**(_TABLE43 if table is None else table), "EU": eu}.items():
            self.rows[f"AGSI.{code}.FULL_PCT.D"] = [(day - _dt.timedelta(days=1), full + 1.0), (day, full)]
            self.rows[f"AGSI.{code}.STORAGE_TWH.D"] = [(day - _dt.timedelta(days=1), held + 1.0), (day, held)]
        for code in absent:
            self.rows[f"AGSI.{code}.FULL_PCT.D"] = [(day - _dt.timedelta(days=1), 40.0)]
            self.rows[f"AGSI.{code}.STORAGE_TWH.D"] = [(day - _dt.timedelta(days=1), 9.0)]

    def history(self, sid, start=None):
        return [(d, v) for d, v in self.rows.get(sid, []) if start is None or d >= start]

    def meta(self, sid):
        return _Hit(series_id=sid, name=sid, units="percent" if "FULL_PCT" in sid else "TWh", frequency="D") if sid in self.rows else None

    def action(self, name, body):
        return {}


_gs43 = _made27(lambda: _rd.gas_storage_by_country(_Gs43()))
_gv43 = _gs43.values if _gs43 else {}
_gt43 = _gs43.context if _gs43 else ""
checks.append(("EU gas storage by country: every country on the EU's latest day, ranked by how full and by the gas held, the EU beside them, each figure with its unit",
               _gs43 is not None and _gs43.key == "storage_rank:eu" and _gs43.period == _D43 and _gv43.get("countries_count") == 6.0
               and [k for k in _gv43 if k.startswith("full_pct.")] == ["full_pct.EU"] + [f"full_pct.{c}" for c in ("SK", "DE", "FR", "IT", "SE", "PT")]
               and [k for k in _gv43 if k.startswith("twh.")] == ["twh.EU"] + [f"twh.{c}" for c in ("SE", "PT", "SK", "FR", "DE", "IT")]
               and all(_gv43[f"full_pct.{c}"] == f and _gv43[f"twh.{c}"] == h for c, (f, h) in {**_TABLE43, "EU": (60.0, 500.0)}.items())
               and _gs43.value_units == {k: ("1" if k == "countries_count" else "percent" if k.startswith("full_pct.") else "TWh") for k in _gv43}
               and _gs43.series_ids[0] == "AGSI.EU.FULL_PCT.D" and len(_gs43.series_ids) == 14 and ";" not in _gs43.title,
               str(_gv43)[:300]))
checks.append(("its text names the five least full and the three fullest, the three smallest and the three largest stores, the EU as a whole, and says that how full "
               "is not how much",
               all(s in _gt43 for s in (
                   "Of the 6 EU countries with gas storage in the data, the least full on 2026-11-19 were Slovakia (30.00%), Germany (50.00%), France (70.00%), "
                   "Italy (80.00%) and Sweden (90.00%)", "the fullest were Portugal (95.00%), Sweden (90.00%) and Italy (80.00%)", "The EU as a whole was 60.00% full.",
                   "the smallest stores were Sweden (0.50 TWh), Portugal (3.00 TWh) and Slovakia (12.00 TWh)",
                   "the largest Italy (150.00 TWh), Germany (100.00 TWh) and France (80.00 TWh)", "the EU as a whole held 500.00 TWh",
                   "How full a country's storage is says nothing of how much gas it holds.")) and "No figure for that day" not in _gt43, _gt43[:400]))
_old43 = _rd.gas_storage_by_country(_Gs43(day=_dt.date(2026, 11, 9)))
_abs43 = _made27(lambda: _rd.gas_storage_by_country(_Gs43(absent=("ES", "NL"))))
_noeu43, _noday43, _ie43 = _Gs43(), _Gs43(), _Gs43()
_ie43.rows["AGSI.IE.FULL_PCT.D"], _ie43.rows["AGSI.IE.STORAGE_TWH.D"] = [(_dt.date(2016, 1, 1), 40.0)], [(_dt.date(2016, 1, 1), 9.0)]
del _noeu43.rows["AGSI.EU.STORAGE_TWH.D"]
_noday43.rows["AGSI.EU.STORAGE_TWH.D"] = _noday43.rows["AGSI.EU.STORAGE_TWH.D"][:1]     # the series is there, the day is not
checks.append(("no ranking of fewer than five countries, none on an EU figure more than ten days old, none without the EU's gas held; a country with the series and no "
               "figure that day is named and not ranked; the key rebuilds the reading and no other key does",
               _rd.gas_storage_by_country(_Gs43(table={c: _TABLE43[c] for c in ("DE", "FR", "IT", "SE")})) is None and _old43 is None
               and _rd.gas_storage_by_country(_noeu43) is None and _rd.gas_storage_by_country(_noday43) is None
               and _abs43 is not None and _abs43.values["countries_count"] == 6.0 and _abs43.context.endswith(" No figure for that day: Spain, the Netherlands.")
               and not any(k.endswith((".ES", ".NL")) for k in _abs43.values)
               # a series whose last figure is years old is not a missing day (Ireland's is of 2016)
               and "No figure for that day" not in (_rd.gas_storage_by_country(_ie43) or _gs43).context
               and _rd.compute(_Gs43(), "storage_rank:eu") == _gs43 and _rd.compute(_Gs43(), "storage_rank:world") is None, str(_abs43 and _abs43.context[-80:])))
_gsheet43 = _made27(lambda: _xl40.for_reading(_gs43, _Gs43())) or []
_gbent43 = _gs43.model_copy(update={"values": dict(_gv43, **{"full_pct.SK": 31.0})}) if _gs43 else None
checks.append(("its sheet: the EU's two figures and every country's two by ES.Value on the reading's day, in the reading's order, and the count; a bent value is seen",
               len(_gsheet43) == 1 and _xl40.problems(_gsheet43[0], _Gs43()) == [] and len(_gsheet43[0].rows) == 15
               and _gsheet43[0].rows[0].formula == '=ES.Value("AGSI.EU.FULL_PCT.D","2026-11-19")'
               and _gsheet43[0].rows[1].formula == '=ES.Value("AGSI.SK.FULL_PCT.D","2026-11-19")' and _gsheet43[0].rows[1].label.startswith("1. Slovakia")
               and _gsheet43[0].rows[9].formula == '=ES.Value("AGSI.SE.STORAGE_TWH.D","2026-11-19")'
               and sorted(r.value for r in _gsheet43[0].rows) == sorted(_gv43.values())
               and _gbent43 is not None and any(_xl40.problems(s, _Gs43()) for s in _xl40.for_reading(_gbent43, _Gs43())),
               str([(r.label, r.formula) for r in (_gsheet43[0].rows[:3] if _gsheet43 else [])])))
_sr43 = lambda s: _prose_b._storage_rank_problems(DeskAnswer(summary=s, facts=[], readings=[_gs43]), s)  # noqa: E731
_srt43 = [_gt43,
          "Slovakia is the least full, at 30.00%, and Sweden holds the least gas, 0.50 TWh.",
          "The least full were Slovakia (30.00%), Germany (50.00%) and France (70.00%).",
          "The fullest was Portugal at 95.00%, then Sweden at 90.00%; the EU as a whole was 60.00% full.",
          "By the gas held, the smallest stores were Sweden (0.50 TWh) and Portugal (3.00 TWh), and the largest was Italy (150.00 TWh).",
          "Sweden holds the least gas, 0.50 TWh, far less than Italy (150.00 TWh).",
          "At 30.00%, Slovakia has the least full storage in the EU.",
          "Storage was 30.00% full in Slovakia and 50.00% in Germany.",
          "France is among the least full, at 70.00%.",
          "The EU held 500.00 TWh on 2026-11-19, 60.00% of capacity.",
          "Slovakia's storage is 30.00% full, but it holds 12.00 TWh, more than Sweden (0.50 TWh).",
          "The least full were Slovakia and Germany and the fullest Portugal.",
          "Slovakia's storage is the least full in the EU, while Portugal is the fullest.",
          "Italy has the largest store (150.00 TWh) and Sweden the smallest (0.50 TWh).",
          "German storage is 50.00% full and Swedish storage 90.00%.",
          "Of the 6 EU countries ranked, Germany is second from the bottom.",
          # as the live model wrote them (the paid check of 31 Dec 2026): a place in the ranking, the short form, the EU as where the others are
          "On 2026-11-19 France's gas storage was 70.00% full, the third least full of the 6 EU countries with storage in the data.",
          "Germany's 50.00% full is second-lowest by fullness, while Italy holds the most gas at 150.00 TWh.",
          "Ranked by the gas held, Germany was the second largest store at 100.00 TWh, behind Italy at 150.00 TWh.",
          "By gas held, Sweden holds the least at 0.50 TWh, and Italy the most at 150.00 TWh.",
          "Portugal's storage was the fullest in the EU at 95.00% full, while Slovakia's was the least full at 30.00%.",
          "Storage in the EU was 60.00% full on 2026-11-19.",
          "By the gas held it ranks second, with 100.00 TWh, behind Italy's 150.00 TWh.",
          # the tester's early word on 76d02bc, and the third paid check: names first and figures after, a place of its own, the EU as an adjective,
          # and a ranking in other words
          "Portugal, Sweden and Italy are the fullest, at 95.00%, 90.00% and 80.00%.",
          "Germany, at 50.00%, is the second least full, and France, at 70.00%, the third.",
          "Portugal was the fullest EU gas store at 95.00% full, and Slovakia was the emptiest by fullness at 30.00% full, against 60.00% for the EU as a whole.",
          "EU gas storage was 60.00% full on 2026-11-19.",
          "Across the EU, storage stood at 60.00%.",
          "Germany was 50.00% full, below the EU's 60.00%, and it holds a fifth of the EU's 500.00 TWh.",
          # the fifth paid check: the ranking's own measure, and a country it is denied of
          "By gas held, Sweden has the smallest store at 0.50 TWh, so the emptiest by volume is Sweden, not Slovakia.",
          # the fourth paid check: the country the ranked one comes after, and the EU's figure named after a list of countries
          "By gas held it stores 100.00 TWh, the second largest after Italy (150.00 TWh), so its low fullness reflects a large store.",
          "The smallest stores were Sweden (0.50 TWh), Portugal (3.00 TWh) and Slovakia (12.00 TWh), of 500.00 TWh held across the EU.",
          "Germany's 100.00 TWh was the second largest after Italy's 150.00 TWh, out of 500.00 TWh held across the EU.",
          "Slovakia is the least full at 30.00% and EU gas storage is at 60.00%.",
          "Among EU countries the lowest figure, 30.00%, is Slovakia's.",
          "Sweden's gas stocks are the lowest in the EU.",
          "Sweden has less gas in storage than any other EU country.",
          "It holds 100.00 TWh, against 150.00 TWh in Italy.",
          "On the most recent day Slovakia was 30.00% full.",
          # "the EU countries" are the group that is ranked, not the EU as a whole
          "In Slovakia, the least full of the EU countries, storage is at 30.00%.",
          "Slovakia is, among EU countries, at 30.00%."]
_srf43 = [("Slovakia has the least gas in storage of the EU countries, at 30.00% full.", 'says "least gas" of Slovakia'),     # the adviser's 078
          ("The least full were Slovakia (50.00%) and Germany (30.00%).", "is the figure of Germany; the sentence says it of Slovakia"),
          ("Germany is the least full, at 50.00%.", 'says "least full" of Germany'),
          ("The least full store was at 30.00%.", "has to name the country it is of"),
          ("Sweden is the fullest, at 90.00%.", 'says "fullest" of Sweden'),
          ("Germany holds the most gas, 100.00 TWh.", 'says "holds the most" of Germany'),
          ("The EU as a whole was 30.00% full.", "the sentence says it of the EU as a whole"),
          ("Sweden holds 3.00 TWh.", "is the figure of Portugal; the sentence says it of Sweden"),
          ("The smallest stores were Slovakia and Germany.", 'says "smallest stores"'),
          ("Slovakia holds the least gas, 12.00 TWh.", 'says "holds the least" of Slovakia'),
          ("The least full were Slovakia and Portugal and the fullest Germany.", "two rankings"),
          ("Germany is the least full and Portugal holds the least gas.", "two rankings"),
          ("Germany's storage is 30.00% full.", "is the figure of Slovakia; the sentence says it of Germany"),
          ("France is the second least full, at 70.00%.", 'says "least full" of France'),                       # it is the third
          ("Slovakia is the second least full, at 30.00%.", 'says "least full" of Slovakia'),                  # it is the first
          ("Germany was the third largest store at 100.00 TWh.", 'says "largest store" of Germany'),           # it is the second
          ("By gas held, Sweden holds the least at 0.50 TWh, and Germany the most at 100.00 TWh.", 'says "the most" of Germany'),
          ("Storage in the EU was 30.00% full.", "the sentence says it of the EU as a whole"),
          ("At 50.00%, Slovakia is the least full.", "is the figure of Germany; the sentence says it of Slovakia"),
          ("Slovakia's gas stocks are the lowest in the EU.", 'says "lowest" of Slovakia'),                     # the adviser's 078 in other words
          ("Slovakia has less gas in storage than any other EU country.", "By the gas held, the lowest is Sweden"),
          ("Portugal, Sweden and Italy are the fullest, at 95.00%, 80.00% and 90.00%.", "Give each figure with its own country's name"),
          ("Germany, at 50.00%, is the second least full, and France, at 70.00%, the fourth.", 'says "least full" of France'),
          ("Portugal was the fullest EU gas store at 90.00% full.", "is the figure of Sweden; the sentence says it of Portugal"),
          ("EU gas storage was 30.00% full.", "the sentence says it of the EU as a whole"),
          ("Across the EU, storage stood at 30.00%.", "the sentence says it of the EU as a whole"),
          ("Germany was 50.00% full, below the EU's 70.00%.", "the sentence says it of the EU as a whole"),
          ("The emptiest by volume is Slovakia, not Sweden.", 'says "emptiest" of Slovakia'),
          ("The emptiest by fullness is Sweden, not Slovakia.", 'says "emptiest" of Sweden'),
          ("The smallest stores were Sweden (0.50 TWh) and Portugal (3.00 TWh), of 150.00 TWh held across the EU.", "the sentence says it of the EU as a whole"),
          ("It holds 100.00 TWh, against 100.00 TWh in Italy.", "is the figure of Germany; the sentence says it of Italy")]
checks.append(("a country's figure stands with that country's name, and a ranking names the countries at that end by the measure its words say: forty-one true sentences "
               "pass, thirty-one false ones are refused for their reason (the first is the adviser's 078)",
               all(_sr43(s) == [] for s in _srt43) and all(any(why in p for p in _sr43(s)) for s, why in _srf43)
               and _prose_b._storage_rank_problems(DeskAnswer(summary="Germany is the least full.", facts=[], readings=[live]), "Germany is the least full.") == [],
               str([s for s in _srt43 if _sr43(s)] + [(s, _sr43(s)) for s, why in _srf43 if not any(why in p for p in _sr43(s))])[:500]))
checks.append(("the names a sentence may write a country with cover every EU country the reading knows, each under its own name",
               set(_prose_b._COUNTRY_FORMS) == set(_rd.EU_COUNTRIES) and all(_prose_b.COUNTRY_WORDS[c].search(n) for c, n in _rd.EU_COUNTRIES.items())
               and all(sum(bool(w.search(n)) for w in _prose_b.COUNTRY_WORDS.values()) == 1 for n in _rd.EU_COUNTRIES.values()), ""))


class _Pr43:
    """A part and its total written by hand, weekly: (part, total) up to the earlier report, then (part, total)."""
    def __init__(self, before=(100.0, 300.0), now=(120.0, 340.0), part="BH.United_States.Permian.W"):
        d0, weeks = _dt.date(2025, 11, 14), [_dt.date(2025, 10, 3) + _dt.timedelta(days=7 * k) for k in range(59)]
        self.rows = {part: [(d, before[0] if d <= d0 else now[0]) for d in weeks],
                     _rd.total_of(part) or "BH.United_States.Total.W": [(d, before[1] if d <= d0 else now[1]) for d in weeks]}

    def history(self, sid, start=None):
        return [(d, v) for d, v in self.rows.get(sid, []) if start is None or d >= start]

    def meta(self, sid):
        return _Hit(series_id=sid, name=sid, units="Rigs", frequency="W") if sid in self.rows else None

    def action(self, name, body):
        return {}


_P43 = "BH.United_States.Permian.W"
_pr43 = _made27(lambda: _rd.part_and_rest(_Pr43(), _P43, 365))
_pv43 = _pr43.values if _pr43 else {}
_pt43 = _pr43.context if _pr43 else ""
checks.append(("a part against the rest: the part, its total and the rest (the total less the part) on the same two reports, each change, each percent and the part's share",
               _pr43 is not None and _pr43.key == f"part_of_total:{_P43}:365" and _pr43.period == _dt.date(2026, 11, 13) and _pr43.series_ids == [_P43, "BH.United_States.Total.W"]
               and _near42(_pv43, {"part": 120.0, "part_before": 100.0, "part_change": 20.0, "part_change_pct": 20.0, "rest": 220.0, "rest_before": 200.0,
                                   "rest_change": 20.0, "rest_change_pct": 10.0, "total": 340.0, "total_before": 300.0, "total_change": 40.0,
                                   "total_change_pct": 13.333333, "part_share_pct": 35.294118, "part_share_pct_before": 33.333333, "lookback_days": 365.0,
                                   "days_between": 364.0})
               and _pr43.title == "Permian against the rest of the United States: the part, the rest and the total" and ";" not in _pr43.title
               and _pt43.startswith("On 2026-11-13 Baker Hughes counted 120 Permian rigs of 340 in the United States; the rest of the United States had 220. "
                                    "From 2025-11-14 to 2026-11-13 Permian rose by 20 (20.00%), the rest rose by 20 (10.00%) and the total rose by 40 (13.33%). "
                                    "In percent Permian rose by more than the rest. Permian was 35.29% of the total on 2026-11-13, against 33.33% on 2025-11-14."),
               str(_pr43 and (_pr43.period, _pt43, _pv43))[:700]))
_verdict43 = {k: (_made27(lambda b=b, n=n: _rd.part_and_rest(_Pr43(before=b, now=n), _P43, 365)) or _pr43).context for k, (b, n) in {
    "less": ((100.0, 300.0), (105.0, 345.0)), "apart": ((100.0, 300.0), (90.0, 330.0)), "fell less": ((100.0, 300.0), (95.0, 255.0)),
    "fell more": ((100.0, 300.0), (60.0, 250.0)), "alike": ((100.0, 300.0), (110.0, 330.0)), "flat": ((100.0, 300.0), (100.0, 330.0))}.items()}
checks.append(("which moved more is said by code, in percent: rose by less, fell by less, fell by more, alike, one up and one down, one unchanged (the frozen data "
               "holds no fall: these are written by hand)",
               "In percent Permian rose by less than the rest." in _verdict43["less"] and "Permian fell while the rest rose." in _verdict43["apart"]
               and "In percent Permian fell by less than the rest." in _verdict43["fell less"] and "In percent Permian fell by more than the rest." in _verdict43["fell more"]
               and "In percent Permian and the rest moved alike." in _verdict43["alike"] and "Permian did not change while the rest rose." in _verdict43["flat"]
               and "Permian fell by 10 (10.00%), the rest rose by 40 (20.00%)" in _verdict43["apart"] and "Permian did not change, the rest rose by 30" in _verdict43["flat"],
               str(_verdict43)[:500]))
checks.append(("a part is a line of a Baker Hughes area and its total is that area's; the total itself, another dataset's series, a part larger than its total, and a "
               "lookback under a week give no reading; the key rebuilds the reading",
               _rd.total_of(_P43) == "BH.United_States.Total.W" and _rd.total_of("BH.Canada.Oil.W") == "BH.Canada.Total.W"
               and _rd.total_of("BH.United_States.Total.W") is None and _rd.total_of("PET.WCESTUS1.W") is None and _rd.total_of("BH.Texas.Permian.W") is None
               and _rd.part_and_rest(_Pr43(), "BH.United_States.Total.W", 365) is None and _rd.part_and_rest(_Pr43(now=(350.0, 340.0)), _P43, 365) is None
               and _rd.part_and_rest(_Pr43(), _P43, 6) is None and _rd.part_and_rest(_Pr43(), "BH.United_States.Oil.W", 365) is None
               and _pr43 is not None and _rd.compute(_Pr43(), _pr43.key) == _pr43, ""))
def _refused_at43(src):
    try:
        _agent.get_part_and_rest(_ctx27(src), _P43, 365)
    except _Retry as e:
        return str(e)
    return ""


_stale43, _gap43 = _Pr43(), _Pr43()
_stale43.rows[_P43] = _stale43.rows[_P43][:-3]                                                   # the part's last row is three weeks behind the total's
for _s43 in list(_gap43.rows):                                                                  # no report within six weeks of a year back
    _gap43.rows[_s43] = [(d, x) for d, x in _gap43.rows[_s43] if not _dt.date(2025, 10, 20) <= d <= _dt.date(2025, 12, 31)]
checks.append(("no reading where there is no rest (the part is the whole total), where the part's last report is older than the total's, where the earlier report "
               "is more than two weeks off the lookback, or where code's own sentences would be sent back by the answer check (a change equal to a level)",
               _rd.part_and_rest(_Pr43(now=(340.0, 340.0)), _P43, 365) is None and _rd.part_and_rest(_stale43, _P43, 365) is None
               and _rd.part_and_rest(_gap43, _P43, 365) is None and _rd.part_and_rest(_gap43, _P43, 28) is not None
               and _rd.part_and_rest(_Pr43(before=(10.0, 300.0), now=(20.0, 320.0)), _P43, 365) is None
               and "the part is the whole total so there is no rest" in (_made27(lambda: _refused_at43(_Pr43(now=(340.0, 340.0)))) or ""), ""))
_psheet43 = _made27(lambda: _xl40.for_reading(_pr43, _Pr43())) or []
_pbent43 = _pr43.model_copy(update={"values": dict(_pv43, rest=221.0)}) if _pr43 else None
checks.append(("its sheet: the part and the total on the two reports by ES.Value, the rest and every change, percent and share worked out; a bent rest is seen",
               len(_psheet43) == 1 and _xl40.problems(_psheet43[0], _Pr43()) == [] and len(_psheet43[0].rows) == 14
               and [r.formula for r in _psheet43[0].rows[:6]] == [f'=ES.Value("{_P43}","2026-11-13")', f'=ES.Value("{_P43}","2025-11-14")',
                                                                  '=ES.Value("BH.United_States.Total.W","2026-11-13")',
                                                                  '=ES.Value("BH.United_States.Total.W","2025-11-14")', "=B3-B1", "=B4-B2"]
               and {round(r.value, 6) for r in _psheet43[0].rows} >= {round(x, 6) for k, x in _pv43.items() if k not in ("lookback_days", "days_between")}
               and _pbent43 is not None and any(_xl40.problems(s, _Pr43()) for s in _xl40.for_reading(_pbent43, _Pr43())),
               str([(r.label, r.formula) for r in (_psheet43[0].rows[4:8] if _psheet43 else [])])))
_pp43 = lambda s, facts=(): _prose_b._part_rest_problems(DeskAnswer(summary=s, facts=list(facts), readings=[_pr43]), s)  # noqa: E731
_ppt43 = [_pt43,
          "The Permian rose 20.00% on the year, against 10.00% for the rest of the United States.",
          "Permian rigs rose by 20 to 120; the rest of the US rose by 20 to 220.",
          "The Permian count rose 20.00% while rigs elsewhere rose 10.00%, and the US total rose 13.33%.",
          "The Permian is 35.29% of the US total of 340 rigs.",
          "Outside the Permian the count is 220, up 10.00%.",
          "The US total rose by 40 (13.33%).",
          "Excluding the Permian, the US count rose by 20 to 220; the Permian rose by 20 to 120.",
          "Non-Permian rigs rose 10.00%, the Permian 20.00%.",
          "Excluding the Permian, the US count rose 10.00%, against the Permian's 20.00%.",
          # as the live model wrote it: the part's figures with "they" for its name, before the rest is named
          "Over the year they rose, from 100 to 120 rigs (up 20.00%), while the rest of the United States rose by 20 rigs (10.00%) to 220.",
          # the tester's early word: a figure handed on by "against", the share, and which moved more
          "The Permian count rose 20.00% to 120 rigs, against a rise of 10.00% to 220 in the rest of the country.",
          "Baker Hughes counted 120 Permian rigs against 100 a year earlier, a rise of 20.00%, while the rest of the United States rose by 10.00% (from 200 to 220 rigs).",
          "The Permian's share of the total rose to 35.29% from 33.33%.",
          "The Permian is 35.29% of the total, up from 33.33%.",
          "The Permian is holding up better than the rest: it rose 20.00% and the rest rose 10.00%.",
          "In percent the Permian rose faster than the rest.", "The rest lags the Permian.",
          "The Permian is not falling faster than the rest.", "Is the Permian doing worse than the rest?",
          "The rest of the United States, the total less Permian, went from 200 to 220 rigs.",
          "The rest rose by more than 5 rigs."]
_ppf43 = [("The Permian rose 20.00% on the year, against 13.33% for the rest of the United States.", "is the total's, which includes Permian"),   # the adviser's 089
          ("The rest of the country rose by 40 rigs.", "is the total's, which includes Permian"),
          ("The rest of the US has 340 rigs.", "is the total's, which includes Permian"),
          ("The rest of the US has 120 rigs.", "is Permian's; the sentence says it of the rest"),
          ("The Permian rose 10.00% and the rest rose 20.00%.", "is the figure of the rest; the sentence says it of Permian"),
          ("The US count stands at 220 rigs.", "has to say it of the rest"),
          ("The Permian rose 20.00% against 10.00%.", "has to say it of the rest"),
          ("Excluding the Permian, the US count is 340.", "is the total's, which includes Permian"),
          ("Non-Permian rigs number 120.", "is Permian's; the sentence says it of the rest"),
          ("Outside the Permian, the US count rose 13.33%.", "is the total's, which includes Permian"),
          ("The Permian count rose 20.00%, against a rise of 13.33% over the year in the rest of the country.", "is the total's, which includes Permian"),
          ("The Permian rose by 20.00%, less than the rest, which rose by 10.00%.", 'says "less" of Permian'),            # the tester's M1
          ("The rest rose by 10.00%, faster than the Permian.", 'says "faster" of the rest'),
          ("The Permian lags the rest: the rest rose by 10.00%.", 'says "lags" of Permian'),
          ("The Permian is holding up worse.", 'says "worse" of Permian'),
          ("The rest makes up 35.29% of the total.", "is Permian's share of the total; the sentence says it of the rest"),
          ("The Permian has 35.29% of the rest.", "is Permian's share of the total; the sentence says it of the rest"),
          ("The Permian's share of the total fell to 35.29%.", "the sentence says it fell")]
_other43 = [_Fact(series_id="PET.WCRIMUS2.W", name="US crude imports", units="Thousand Barrels per Day", latest_period=_dt.date(2026, 11, 13), latest_value=220.0)]
checks.append(("the rest's figure is said of the rest, and the total's or the part's is not: twenty-two true sentences pass, eighteen false ones are refused for their reason "
               "(the first is the adviser's 089); a figure of another series in a sentence about something else is left alone",
               all(_pp43(s) == [] for s in _ppt43) and all(any(why in p for p in _pp43(s)) for s, why in _ppf43)
               and _pp43("Crude imports were 220 thousand barrels a day.", _other43) == [] and _pp43("Crude imports were 220 thousand barrels a day.") != []
               # ... and in a sentence about the rest it is still held: another series' 340 does not make the total's 340 the rest's
               and _pp43("The rest of the US has 340 rigs.", [_other43[0].model_copy(update={"latest_value": 340.0})]) != [],
               str([s for s in _ppt43 if _pp43(s)] + [(s, _pp43(s)) for s, why in _ppf43 if not any(why in p for p in _pp43(s))])[:500]))
# where the count and the percent say different things, the sentence's own measure is read
_cnt43 = _made27(lambda: _rd.part_and_rest(_Pr43(before=(100.0, 300.0), now=(130.0, 370.0)), _P43, 365))       # +30 (30%) against +40 (20%)
_less43 = _made27(lambda: _rd.part_and_rest(_Pr43(before=(100.0, 300.0), now=(105.0, 345.0)), _P43, 365))
_tl43 = "The rest of the United States, the total less Permian, went from 200 to 240 rigs."
_cp43 = lambda s: _prose_b._part_rest_problems(DeskAnswer(summary=s, facts=[], readings=[_cnt43]), s)  # noqa: E731
checks.append(("which moved more is read in percent, or in the count where the sentence says so: the rest added more rigs and the part rose by more in percent, "
               "and each the other way round is refused; where one rose and one fell a word of size is not read",
               _cnt43 is not None and _cp43("The rest added more rigs than the Permian.") == [] and _cp43("In absolute terms the rest rose by more.") == []
               and _cp43("The Permian rose by more than the rest in percent.") == [] and _cp43("The Permian outpaced the rest.") == []
               # as the live model wrote it (the fifth paid check, where one answer ran out of drafts): two measures in one sentence, each in its clause
               and all(_cp43(s) == [] for s in (
                   "The Permian's share of the US total edged up, so it is growing slightly faster in percentage terms but the rest still added more rigs in absolute terms.",
                   "It depends on the measure. In percent, the Permian rose more: it rose 30.00% to 130 rigs, against 20.00% for the rest of the United States.",
                   "In the count, the rest rose more, by 40 rigs against the Permian's 30, so the Permian's share of the US total edged up to 35.14% from 33.33%.",
                   "In the count, the rest's rise is the larger: a rise of 40 rigs against the Permian's +30.",
                   "In percent, the Permian's rise is the larger."))
               and any('says "more" of Permian' in p for p in _cp43("In the count, the Permian rose more."))
               # the tester's review of 16577c3. M1: a "not" is read where it stands, and "No," at the start denies nothing
               and all(any(why in p for p in _cp43(s)) for s, why in (
                   ("The Permian is not doing better than the rest in percent.", 'says "not better" of Permian'),
                   ("No, the Permian is holding up worse than the rest.", 'says "worse" of Permian'),
                   ("No, the Permian has lagged the rest of the US over the year.", 'says "lagged" of Permian'),
                   ("The Permian is not holding up better than the rest in percentage terms: it rose 30.00%.", 'says "not better" of Permian'),
                   ("The rest is not doing worse than the Permian.", 'says "not worse" of the rest'),
                   ("The Permian was weaker than the rest.", 'says "weaker" of Permian'), ("The Permian trailed the rest.", 'says "trailed" of Permian'),
                   ("The Permian was outpaced by the rest.", 'says "outpaced" of Permian'),
                   ("The Permian rose 30.00%, compared with a rise of 20.00% in the rest, so it is holding up worse.", 'says "worse" of Permian'),
                   # the tester's early word on bbb70c2. N1: "the Permian rig count" is the thing's name, not the measure
                   ("The Permian rig count is not holding up better than the rest.", 'says "not better" of Permian'),
                   ("The Permian rig count is holding up worse than the rest.", "In percent Permian rose by 30.00%"),
                   ("No, the Permian rig count is lagging the rest.", 'says "lagging" of Permian'),
                   # N3: six words after "not", the plain forms of the verbs, "no better"
                   ("The Permian does not appear to be holding up better than the rest in percent.", 'says "not better" of Permian'),
                   ("The Permian did not outperform the rest.", 'says "not outperform" of Permian'), ("The Permian did not outpace the rest.", 'says "not outpace"'),
                   ("The rest outpaces the Permian.", 'says "outpaces" of the rest'), ("The Permian is no better than the rest.", 'says "not better" of Permian'),
                   # O3: "behind", and "any" does not soften
                   ("The Permian is behind the rest in percent.", 'says "behind" of Permian'), ("The Permian trails the rest.", 'says "trails" of Permian'),
                   ("The Permian does not seem to have been holding up any better than the rest.", 'says "not better" of Permian')))
               and all(_cp43(s) == [] for s in (
                   "The Permian is not doing worse than the rest.", "The rest is not holding up better than the Permian.",
                   # the tester's O2 and its two plants: "not" stops at "and" and "but"; a denied word of size is left alone
                   "The Permian is not falling and is holding up better than the rest.", "The Permian is not shrinking but holding up better than the rest.",
                   "The rest is not rising faster than the Permian.",
                   "The Permian rig count is holding up better than the rest.", "Yes, the Permian rig count has risen faster than the rest.",
                   "Permian's rig count did slightly better than the rest.", "The Permian is no worse than the rest.", "The Permian outpaces the rest.",
                   "It is only a little ahead of the rest in percentage terms and the rest still added more rigs in absolute number.",
                   "The Permian is not outperforming in a meaningful sense.", "The rest's rise was larger by number of rigs.",
                   "The Permian is not much better than the rest.", "The Permian is not falling faster than the rest.",
                   "The rest was weaker than the Permian.", "The rest trails the Permian.", "The rest was outpaced by the Permian.",
                   # E1 to E6: a count named in another word's clause, the count in other words, "it" and no name, and words that are not of the two moves
                   "The Permian grew faster, though the rest added more rigs.", "The rest's rise was larger in rig numbers.",
                   "The rest rose faster in rig count terms.", "The Permian rose 30.00%, compared with a rise of 20.00% in the rest, so it is holding up better.",
                   "The Permian rose 30.00%, a stronger showing.", "The rest rose more slowly.", "The rest had a more modest rise.",
                   "The rest rose from a larger base.", "The rest is larger, at 240 rigs.", "The Permian has more rigs than a year ago, and so does the rest."))
               # two changes that are alike to two decimals are not "faster"
               and "says \"faster\"" in _prose_b._which_moved_more("The Permian rose faster.", {"part": list(_re43.finditer("Permian", "The Permian rose faster.")), "rest": []},
                                                                 {"part_change": 10.0, "rest_change": 10.0, "part_change_pct": 10.004, "rest_change_pct": 10.001}, "Permian")
               # each clause by its own measure: both halves of this are false, and reading either measure for the whole sentence would pass it
               and any('says "faster" of Permian' in p for p in _cp43("The Permian grew faster in absolute terms, but the rest added more in percent."))
               and any('says "larger" of the rest' in p for p in _cp43("In percent, the rest's rise is the larger."))
               and any('says "faster" of the rest' in p for p in _cp43("The Permian's share edged up to 35.14%, though the rest grew faster in percent."))
               # "the total less Permian" is the rest's own name, not a word of size: here the rest rose by more (20% against 5%)
               and _less43 is not None and _prose_b._part_rest_problems(DeskAnswer(summary=_tl43, facts=[], readings=[_less43]), _tl43) == []
               and any('says "more" of Permian' in p and "In the count itself Permian rose by 30 and the rest rose by 40" in p for p in _cp43("The Permian added more rigs than the rest."))
               and any('says "more" of the rest' in p and "In percent Permian rose by 30.00% and the rest rose by 20.00%" in p for p in _cp43("The rest rose by more than the Permian."))
               and any('says "outpaced" of the rest' in p for p in _cp43("The rest outpaced the Permian."))
               and _prose_b._which_moved_more("The Permian fell faster than the rest.", {"part": list(_re43.finditer("Permian", "The Permian fell faster than the rest.")), "rest": []},
                                              {"part_change": -10.0, "rest_change": 40.0, "part_change_pct": -10.0, "rest_change_pct": 20.0}, "Permian") == ""
               and "says \"worse\"" in _prose_b._which_moved_more("The Permian did worse than the rest.", {"part": list(_re43.finditer("Permian", "The Permian did worse than the rest.")), "rest": []},
                                                                {"part_change": 10.0, "rest_change": -40.0, "part_change_pct": 10.0, "rest_change_pct": -20.0}, "Permian"),
               str(_cp43("The Permian added more rigs than the rest."))[:300]))
# the tester's O1 (31 Dec 2026): the opening word is a verdict too. Four of thirty-four paid answers to this question opened "Not ..." or "No" and
# then said the Permian rose faster. Here the Permian rose by 30 (30.00%) and the rest by 40 (20.00%).
_Q43 = "Is the Permian rig count holding up better than the rest?"
_po43 = lambda s, q=_Q43, r=None: _prose_b.part_rest_opening(DeskAnswer(summary=s, facts=[], readings=[r or _cnt43]), q)  # noqa: E731


def _asked43(question, summary):
    """The output check's word on this summary under this question, the Permian at +30 (30.00%) and the rest at +40 (20.00%)."""
    ctx = _NS24(deps=_agent.Deps(source=_Pr43(before=(100.0, 300.0), now=(130.0, 370.0))), tool_call_id="t", prompt=question)
    r = _agent.get_part_and_rest(ctx, _P43, 365)
    try:
        _agent.grounded(ctx, DeskAnswer(facts=[], cites=[r.key], summary=summary, caveats=[]))
        return ""
    except _Retry as e:
        return str(e)


_tail43 = " The Permian rose by 30 (30.00%) and the rest rose by 40 (20.00%)."
_open43 = {s: _made27(lambda s=s: _asked43(_Q43, s + _tail43)) for s in ("Not by the year's measure.", "Yes, in percent.")}
checks.append(("where the question asks which of the two stands better, the opening Yes, No or Not is the verdict the two changes bear: the four openings the live "
               "model wrote are sent back; the count named in the opening, a softened opening, and an opening that is neither pass; under another question nothing is owed",
               all('opens with "' in _po43(s) and "In percent Permian rose by 30.00% and the rest rose by 20.00%" in _po43(s) for s in (
                   "Not by the year's measure: over the year the Permian rose 30.00% and the rest 20.00%.",
                   "Not holding up better in the sense of outpacing: it rose slightly faster in percent than the rest.",
                   "No, not in the last year: the Permian rose faster than the rest in percent terms.",
                   "Not better, in the sense of a stronger rise: the Permian rose faster in percent.", "No. The Permian rose 30.00% and the rest 20.00%."))
               and all(_po43(s) == "" for s in (
                   "Yes, on a percentage basis: the Permian rose 30.00% and the rest 20.00%.", "Yes: it rose by more in percent.",
                   "Not by the rig count: the rest added 40 rigs against 30.", "No, not in the count: the rest added more rigs.",
                   "Not by much: 30.00% against 20.00%.", "Yes, narrowly.", "Partly. In percent yes, in the count no.", "The Permian rose 30.00%."))
               and 'opens with "Yes"' in _po43("Yes, by the rig count: the Permian added 30 rigs.") and 'opens with "Yes"' in _po43("Yes.", "Is the Permian doing worse than the rest?")
               and _po43("No, the Permian rose by more.", "Is the Permian doing worse than the rest?") == ""
               and _po43("No. The Permian has 130 rigs.", "How many rigs does the Permian have?") == ""
               and _po43("No. The Permian has 130 rigs.", None) == "" and _po43("Yes, the Permian has 130 rigs.", "Does the Permian have more than 100 rigs?") == ""
               # the tester's early word on e10c632: two parts or two lookbacks in one answer, a question asked of the rest, a "No" that is no verdict
               and _prose_b.part_rest_opening(DeskAnswer(summary="No.", facts=[], readings=[_cnt43, _less43.model_copy(update={"key": _less43.key[:-3] + "730"})]), _Q43) == ""
               and _po43("No.", "Has the rest of the US held up better than the Permian?") == "" and _po43("Yes.", "Is the rest of the country lagging the Permian on rigs?") == ""
               and _po43("No clear winner: in percent the Permian, in the count the rest.") == "" and _po43("No single measure settles it.") == ""
               and all('opens with "No"' in _po43(s) for s in ("No, the Permian rose 30.00%.", "No: it rose 30.00%.", "No", "No it did not.", "No, not over the year."))
               # where the rest did better (5% against 20%), "No" is right and "Yes" is not
               and _po43("No, the rest rose by more.", _Q43, _less43) == "" and 'opens with "Yes"' in _po43("Yes, the Permian rose 5.00%.", _Q43, _less43)
               and _prose_b.part_rest_opening(DeskAnswer(summary="No. WTI fell.", facts=[], readings=[live]), _Q43) == ""
               and 'opens with "Not"' in (_open43["Not by the year's measure."] or "") and _open43["Yes, in percent."] == "",
               str({k: (v or "")[:160] for k, v in _open43.items()}) + " | " + _po43("Not by the rig count: the rest added 40 rigs against 30.")[:200]))
_ro43 = lambda s, r=None: _prose_b.rest_owed(DeskAnswer(summary=s, facts=[], readings=[r or _pr43]))  # noqa: E731
_flat43 = _made27(lambda: _rd.part_and_rest(_Pr43(before=(100.0, 300.0), now=(110.0, 310.0)), _P43, 365))
checks.append(("an answer that cites the reading says in its summary how the rest moved, one of the rest's figures in a sentence that calls it the rest; where the rest "
               "did not change, saying so is enough; an answer without the reading owes nothing",
               _ro43(_pt43) == "" and _ro43("The Permian rose 20.00% on the year, against 10.00% for the rest of the United States.") == ""
               and _ro43("Rigs outside the Permian number 220.") == ""
               and all("Say in the summary how the rest moved: the total less Permian was 220 and rose by 20 (10.00%)" in _ro43(s) for s in (
                   "The Permian rose 20.00% on the year, against 13.33% for the US total.", "The Permian rose by 20 rigs to 120.",
                   "The Permian rose 20.00%. The rest was not computed.", "The Permian rose 20.00%; the figure 10.00% is another matter."))
               and _flat43 is not None and _flat43.values["rest_change"] == 0 and _ro43("The Permian rose 10.00% while the rest was unchanged.", _flat43) == ""
               and "did not change" in _ro43("The Permian rose 10.00%.", _flat43) and _ro43("The Permian rose 10.00% while the US was unchanged.", _flat43) != ""
               and _prose_b.rest_owed(DeskAnswer(summary="WTI rose.", facts=[], readings=[live])) == "",
               _ro43("The Permian rose by 20 rigs to 120.")[:200]))


def _answer43(src, call, summary):
    """What the output check says to an answer from one of the two readings with this summary."""
    ctx = _ctx27(src)
    r = call(ctx)
    try:
        return "", _agent.grounded(ctx, DeskAnswer(facts=[], cites=[r.key], summary=summary, caveats=["A caveat of the model's."]))
    except _Retry as e:
        return str(e), None


_pcall43 = lambda ctx: _agent.get_part_and_rest(ctx, _P43, 365)  # noqa: E731
_pok43, _ = _made27(lambda: _answer43(_Pr43(), _pcall43, _pt43)) or ("raised", None)
_pno43, _ = _made27(lambda: _answer43(_Pr43(), _pcall43, "The Permian rose 20.00% on the year, against 13.33% for the US total.")) or ("raised", None)
_pfalse43, _ = _made27(lambda: _answer43(_Pr43(), _pcall43, "The Permian rose 20.00% on the year, against 13.33% for the rest of the United States.")) or ("raised", None)
_gok43, _ = _made27(lambda: _answer43(_Gs43(), _agent.get_gas_storage_by_country, _gt43)) or ("raised", None)
_gno43, _ = _made27(lambda: _answer43(_Gs43(), _agent.get_gas_storage_by_country, "Slovakia has the least gas in storage of the EU countries, at 30.00% full.")) or ("raised", None)


def _refused43(sid):
    try:
        _agent.get_part_and_rest(_ctx27(_Pr43()), sid, 365)
    except _Retry as e:
        return str(e)
    return ""


checks.append(("the output check: each reading's own text passes as a summary; the part against the total is sent back for the rest, the total's figure said of the rest "
               "is refused, and the least gas said of the least full country is refused; the tool refuses a series that is no part of a total, in plain words",
               _pok43 == "" and _gok43 == "" and "Say in the summary how the rest moved" in _pno43 and "is the total's, which includes Permian" in _pfalse43
               and 'says "least gas" of Slovakia' in _gno43
               and "is not a part of a total that code knows" in _refused43("BH.United_States.Total.W") and "is not a part of a total" in _refused43("PET.WCESTUS1.W")
               and "get_eia_outlook" in _refused43("STEO_EDITIONS.BREPUUS.2027.M"),
               " | ".join(x[:160] for x in (_pok43, _gok43, _pno43, _pfalse43, _gno43))))
_ins43 = " ".join(_agent.INSTRUCTIONS.split())
checks.append(("the model is told to call the two tools first, never to rank countries it picked itself, to say which ranking it gives, and never to set a part "
               "against its total; both tools are in the list of tools",
               all(s in _ins43 for s in ("get_gas_storage_by_country (every EU country's gas storage on one day", "never rank a few countries you picked yourself",
                                         '"the least gas" is the gas held, "the least full" is the percent', "get_part_and_rest (a part, the total it belongs to and the rest",
                                         "never set it against the total, which includes it", "Give the rest's change in the summary and call it the rest"))
               and {"get_gas_storage_by_country", "get_part_and_rest"} <= set(_tools27)
               and 'never say "of the countries checked"' in " ".join((_agent.get_gas_storage_by_country.__doc__ or "").split())
               and "Never compare a part with its total" in (_agent.get_part_and_rest.__doc__ or ""), ""))
_fxg43, _fxp43 = _made27(lambda: _rd.gas_storage_by_country(source)), _made27(lambda: _rd.part_and_rest(source, _P43, 365))
checks.append(("on the frozen data: eighteen EU countries ranked on 2026-11-19 and the Permian against the rest of the US on 2026-11-20, and each sheet's formulas "
               "give its values",
               _fxg43 is not None and _fxg43.period == _dt.date(2026, 11, 19) and _fxg43.values["countries_count"] == 18.0
               and [k for k in _fxg43.values if k.startswith("full_pct.")][1] == "full_pct.SK" and [k for k in _fxg43.values if k.startswith("twh.")][1] == "twh.SE"
               and _fxp43 is not None and _fxp43.period == _dt.date(2026, 11, 20)
               and (_fxp43.values["part"], _fxp43.values["rest"], _fxp43.values["total"]) == (277.0, 330.0, 607.0)
               and "In percent Permian rose by less than the rest." in _fxp43.context
               and [_xl40.problems(s, source) for s in _xl40.for_reading(_fxg43, source)] == [[]]
               and [_xl40.problems(s, source) for s in _xl40.for_reading(_fxp43, source)] == [[]],
               str((_fxg43 and _fxg43.context[:120], _fxp43 and _fxp43.context[:200]))))
checks.append(("nothing in section 43 raised an error where a reading, a tool's answer or a sheet was expected", not _raised27[_raised_before43:], str(_raised27[_raised_before43:])[:400]))

# ---- 44. the Strait of Hormuz by both counts in ONE chart (the owner's question of 1 Jan 2027) -------------------------
# Section 42's counts by hand, and UKMTO's daily count beside them: 25 transits on each of the fourteen days of its
# two weeks, 2026-11-05 to 2026-11-18. PortWatch saw 3 vessels on every day it has; here it ends two days before
# UKMTO's week does, and lacks one day in the middle.
from es_agent import charts as _ch44  # noqa: E402

_raised_before44 = len(_raised27)
_D44 = _rd.UKMTO_ALL
_days44 = _day42(_dt.date(2026, 11, 5), _dt.date(2026, 11, 18))


class _Hz44(_Hz42):
    def __init__(self, daily=None, **k):
        super().__init__(**k)
        daily = _days44 if daily is None else daily
        if daily:
            self.rows[_D44] = [(d, 25.0) for d in daily]


def _chart44(src):
    """(the chart of the two counts or None, every chart) for an answer that cites the Hormuz reading on `src`."""
    r = _rd.hormuz_traffic(src)
    if r is None:
        return None, None
    drawn = _ch44.charts_for(DeskAnswer(facts=[], readings=[r], cites=[r.key], summary="x"), src)
    return next((c for c in drawn if c.get("more")), None), drawn


_src44 = _Hz44(to=_dt.date(2026, 11, 16), without=(_dt.date(2026, 11, 10),))
_c44, _all44 = _made27(lambda: _chart44(_src44)) or (None, None)
_iso44 = [str(d) for d in _days44]
checks.append(("the Hormuz reading draws ONE chart of both counts, first: UKMTO's daily count as the line, with what the line is and the unit",
               _c44 is not None and _all44[0] is _c44 and _c44["kind"] == "line" and _c44["units"] == "transits a day"
               and _c44.get("label", "").startswith("UKMTO") and "PortWatch" not in _c44.get("label", "") and "all vessels" in _c44["title"]
               and _c44["points"] == [[d, 25.0] for d in _iso44], str(_c44)[:300]))
checks.append(("PortWatch's count is the second line, on the same days in the same order",
               _c44 is not None and len(_c44["more"]) == 1 and "PortWatch" in _c44["more"][0]["label"]
               and [p[0] for p in _c44["more"][0]["points"]] == _iso44, str(_c44 and _c44["more"])[:300]))
checks.append(("a day PortWatch lacks, and the days it has not published yet, are empty and not nought",
               _c44 is not None and [p[1] for p in _c44["more"][0]["points"]]
               == [None if d in ("2026-11-10", "2026-11-17", "2026-11-18") else 3.0 for d in _iso44], str(_c44 and _c44["more"])[:300]))
checks.append(("the level is PortWatch's average of 2022, the reading's own value, as the chart's one reference line, and a note says what it is",
               _c44 is not None and _c44["lines"] == [{"label": "PortWatch 2022", "value": 100.0}]
               and "IMF PortWatch's average of 2022 for all vessels" in _c44.get("note", "")
               and "PortWatch sees only ships that broadcast their position" in _c44.get("note", "")
               and "Both counts are minimums" in _c44.get("note", "") and "in UKMTO's count" not in _c44.get("note", ""),
               str(_c44 and (_c44["lines"], _c44.get("note")))))
# the note calls 2022 the busiest full year only where the reading found it so (section 42's other years)
_busy44 = {k: (_made27(lambda y=y: _chart44(_Hz44(years=y))) or (None, None))[0] for k, y in
           {"busiest": {2019: 70.0, 2021: 80.0, 2023: 99.0}, "not": {2021: 80.0, 2023: 120.0}}.items()}
checks.append(("the note says 2022 was the busiest full year of the count where the reading says so, and not where another year was busier",
               all(c is not None for c in _busy44.values()) and "the busiest full year of its count" in _busy44["busiest"].get("note", "")
               and "busiest" not in _busy44["not"].get("note", "x busiest") and "busiest" not in (_c44 or {}).get("note", "x busiest"),
               str({k: c and c.get("note") for k, c in _busy44.items()})))
_late44, _ = _made27(lambda: _chart44(_Hz44(daily=_day42(_dt.date(2026, 11, 5), _dt.date(2026, 11, 20))))) or (None, None)
checks.append(("a day of UKMTO's after the reading's own day is not drawn",
               _late44 is not None and _late44["points"][-1][0] == "2026-11-18" and len(_late44["points"]) == 14, str(_late44)[:200]))
_none44 = {k: (_made27(lambda s=s: _chart44(s)) or (None, None))[0] for k, s in {
    "no daily series": _Hz44(daily=()), "four days of it": _Hz44(daily=_days44[-4:]), "no UKMTO week in the reading": _Hz44(weeks=())}.items()}
checks.append(("no such chart without UKMTO's daily count, with fewer than five days of it, or under a reading that has no UKMTO week",
               all(c is None for c in _none44.values()), str({k: c is not None for k, c in _none44.items()})))
_long44 = _day42(_dt.date(2026, 3, 1), _dt.date(2026, 11, 18))


class _Long44(_Hz44):
    def __init__(self):
        super().__init__(daily=_long44)
        self.rows[_A42] = [(d, v) for d, v in self.rows[_A42] if d.year == 2022] + [(d, 3.0) for d in _long44[:-2]]


_thin44, _ = _made27(lambda: _chart44(_Long44())) or (None, None)
checks.append(("a long history is thinned for both lines alike: the same days, no more than the page draws, the newest day kept",
               _thin44 is not None and len(_thin44["points"]) <= _ch44.MAX_POINTS < len(_long44)
               and [p[0] for p in _thin44["points"]] == [p[0] for p in _thin44["more"][0]["points"]]
               and _thin44["points"][-1][0] == "2026-11-18" and _thin44["more"][0]["points"][-1][1] is None
               and _thin44["more"][0]["points"][0][1] == 3.0, str(_thin44 and (len(_thin44["points"]), _thin44["points"][-1]))))
checks.append(("every other chart is as it was: no chart but this one has a second line", _all44 is not None and all("more" not in c for c in _all44[1:]), ""))
checks.append(("nothing in section 44 raised an error where a chart was expected", not _raised27[_raised_before44:], str(_raised27[_raised_before44:])))

# ---- 45. a yes-or-no question about normal traffic through Hormuz gets its answer in the first word (1 Jan 2027) -------
# The owner: "answer can start, with a one line answer. No, ...". Section 42's counts: UKMTO's week is 175 transits, 25
# a day, 25% of PortWatch's 2022 level of 100 a day; tankers 105, 15 a day, 25% of 60. Other weeks are made here.
_raised_before45 = len(_raised27)


class _Hz45(_Hz42):
    """Section 42's counts with UKMTO's week at `total` transits and `tankers` of them tankers."""
    def __init__(self, total, tankers):
        super().__init__()
        self.rows[_U42] = [(d, float(total)) for d, _ in self.rows[_U42]]
        self.rows[_UT42] = [(d, float(tankers)) for d, _ in self.rows[_UT42]]


_at45 = {k: _made27(lambda a=a: _rd.hormuz_traffic(_Hz45(*a))) for k, a in
         {"normal": (700, 420), "between": (560, 336), "above": (840, 504), "edge low": (525, 315), "edge normal": (630, 378),
          "all normal, tankers not": (700, 105)}.items()}
_word45 = lambda r, q: (_prose_b.hormuz_verdict_word(r.values, q) or (None, ""))[0] if r is not None else "no reading"  # noqa: E731
_QN45, _QU45 = "Is tanker traffic through Hormuz normal?", "Is traffic through the Strait of Hormuz unusual?"
checks.append(("at a quarter of the 2022 level: asked whether it is normal the word is No, asked whether it is unusual, disrupted or not normal it is Yes, "
               "and the figure that bears it is the tankers' percent under a question about tankers",
               [_word45(_hz42, q) for q in (_QN45, "Are transits through Hormuz back to normal?", "Is Hormuz traffic back to normal yet?", _QU45,
                                           "Is Hormuz traffic still disrupted?", "Is tanker traffic through Hormuz not normal?",
                                           "Is Hormuz traffic below normal?", "Is traffic through Hormuz lower than usual?")]
               == ["No", "No", "No", "Yes", "Yes", "Yes", "Yes", "Yes"]
               and _prose_b.hormuz_verdict_word(_hz42.values, _QN45)[1] == "UKMTO's count of tankers is 25.0% of PortWatch's 2022 level"
               and _prose_b.hormuz_verdict_word(_hz42.values, _QU45)[1] == "UKMTO's count of all vessels is 25.0% of PortWatch's 2022 level",
               str([_prose_b.hormuz_verdict_word(_hz42.values, q) for q in (_QN45, _QU45)])))
checks.append(("at the 2022 level the words are the other way round",
               [_word45(_at45["normal"], q) for q in (_QN45, _QU45)] == ["Yes", "No"], str([_word45(_at45["normal"], q) for q in (_QN45, _QU45)])))
checks.append(("no word where the count lies between three quarters and nine tenths of the level, or more than a tenth above it; the two edges themselves: "
               "75% is not under three quarters, 90% is normal",
               [_word45(_at45[k], _QN45) for k in ("between", "above", "edge low", "edge normal")] == [None, None, None, "Yes"],
               str({k: r and r.values.get("ukmto_tankers_pct_of_2022") for k, r in _at45.items()})))
checks.append(("a question about tankers is judged by the tankers, one about traffic by all vessels",
               [_word45(_at45["all normal, tankers not"], q) for q in (_QN45, "Is traffic through Hormuz normal?")] == ["No", "Yes"], ""))
_other45 = ("How many ships pass Hormuz?", "What is normal traffic through Hormuz?", "How normal is tanker traffic through Hormuz?",
            "Is Hormuz open?", "Is Hormuz closed?", "Has traffic through Hormuz recovered?", "Is traffic through Hormuz recovering to normal?",
            "Is traffic through Hormuz normal and is Brent up?", "Is traffic normal or disrupted?", "Is traffic through Hormuz above normal?",
            "Is traffic nearly normal?", "Is traffic closer to normal than last week?", "Show me normal traffic through Hormuz.",
            "Tanker traffic through Hormuz, normal week by week", "Is it back to normal yet?", "Was Hormuz traffic normal?",
            # the level is one year's average: a question about the season gets no word from it
            "Is Hormuz traffic normal for the time of year?", "Is Hormuz traffic normal compared with last week?", "", None)
checks.append(("no word for a question that is not yes-or-no, does not ask about normal, has two parts, asks how far or which way, asks of another time or "
               "of the season, or names no traffic through Hormuz",
               [_word45(_hz42, q) for q in _other45] == [None] * len(_other45), str([(q, _word45(_hz42, q)) for q in _other45 if _word45(_hz42, q)])))
# The tester's 59 questions (its review of 1 Jan 2027, H1), each with the words that would be right at a quarter or a
# third of the level; None is "no word". The first rule, a list of words that make the question another one, gave 47 of
# them a wrong word: the question turned round, another time, another thing, a size or a way.
_Y45, _N45, _O45 = "Yes", "No", None
_tq45 = [
    ("Is tanker traffic through Hormuz normal?", {_N45}), ("Is traffic through the Strait of Hormuz back to normal?", {_N45}), ("Is Hormuz traffic unusual?", {_Y45}),
    ("Is Hormuz still disrupted?", {_Y45}), ("Is Hormuz traffic below normal?", {_Y45}), ("Has traffic through Hormuz returned to normal?", {_N45}),
    ("Is there less traffic than usual through Hormuz?", {_Y45, _O45}), ("Are fewer tankers than usual passing Hormuz?", {_Y45, _O45}),
    ("Are fewer ships than normal going through Hormuz?", {_Y45, _O45}), ("Is Hormuz traffic lighter than usual?", {_Y45, _O45}),
    ("Is Hormuz traffic lower than its normal level?", {_Y45, _O45}), ("Is traffic through Hormuz below its usual level?", {_Y45, _O45}),
    ("Is Hormuz traffic far from normal?", {_Y45, _O45}), ("Is Hormuz traffic down from normal?", {_Y45, _O45}), ("Is traffic through Hormuz no longer normal?", {_Y45, _O45}),
    ("Is Hormuz traffic still not back to normal?", {_Y45, _O45}), ("Is Hormuz traffic yet to return to normal?", {_Y45, _O45}),
    ("Is Hormuz traffic well short of normal?", {_Y45, _O45}), ("Is Hormuz traffic weaker than normal?", {_Y45, _O45}), ("Is Hormuz traffic a fraction of normal?", {_Y45, _O45}),
    ("Is Hormuz quieter than normal?", {_Y45, _O45}), ("Is Hormuz traffic only a third of normal?", {_Y45, _O45}),
    ("Is Hormuz traffic reduced from its usual level?", {_Y45, _O45}), ("Is Hormuz traffic different from normal?", {_Y45, _O45}),
    ("Is Hormuz traffic greater than normal?", {_N45, _O45}), ("Is Hormuz busier than usual?", {_N45, _O45}),
    ("Was Hormuz traffic normal in 2023?", {_O45}), ("Was traffic through Hormuz normal in January 2026?", {_O45}), ("Was Hormuz traffic normal last month?", {_O45}),
    ("Was Hormuz traffic normal before the war?", {_O45}), ("Did Hormuz traffic return to normal in November?", {_O45}), ("Was Hormuz traffic disrupted in 2019?", {_O45}),
    ("Was Hormuz traffic normal a year ago?", {_O45}),
    ("Is it normal for tankers to switch off AIS in Hormuz?", {_O45}), ("Is it usual for UKMTO to report only corroborated transits at Hormuz?", {_O45}),
    ("Do tankers normally wait outside Hormuz?", {_O45}), ("Does UKMTO normally publish its Hormuz count daily?", {_O45}), ("Are oil exports through Hormuz normal?", {_O45}),
    ("Is the oil flow through Hormuz normal?", {_O45}), ("Are LNG shipments through Hormuz normal?", {_O45}), ("Is the Brent price unusual given Hormuz?", {_O45}),
    ("Are freight rates unusually high with Hormuz disrupted?", {_O45}), ("Is Suez traffic normal now that Hormuz is closed?", {_O45}),
    ("Is the gap between UKMTO's count of Hormuz transits unusual?", {_O45}), ("Is it unusual that PortWatch sees only three ships a day at Hormuz?", {_O45}),
    ("Are crude tankers through Hormuz back to normal?", {_O45}), ("Is inbound traffic through Hormuz normal?", {_O45}),
    ("Is a week of 217 transits of Hormuz unusual compared with the last month?", {_O45}), ("Was Hormuz disrupted by the storm?", {_O45}),
    ("Has Brent been disrupted by Hormuz?", {_O45}), ("Is traffic at Bab el-Mandeb normal compared with Hormuz?", {_O45}),
    ("Is Hormuz traffic halfway back to normal?", {_O45}), ("Is Hormuz traffic getting back to normal?", {_O45}), ("Is Hormuz traffic returning to normal?", {_O45}),
    ("Is Hormuz traffic starting to look normal?", {_O45, _N45}), ("Is Hormuz traffic on its way back to normal?", {_O45}),
    ("Is Hormuz traffic more disrupted than last week?", {_O45}), ("Is Hormuz traffic less disrupted than last week?", {_O45}), ("Is Hormuz completely disrupted?", {_O45})]
checks.append(("the tester's 59 questions: none gets a wrong word; a word is written only where the whole question fits the plain form (nine of them)",
               len(_tq45) == 59 and all(_word45(_hz42, q) in ok for q, ok in _tq45) and sum(_word45(_hz42, q) is not None for q, _ in _tq45) == 9,
               str([(q, _word45(_hz42, q)) for q, ok in _tq45 if _word45(_hz42, q) not in ok])))
_plain45 = ("Is tanker traffic through the Strait of Hormuz normal right now?", "Is traffic through Hormuz back to normal yet?", "Is shipping through Hormuz still disrupted?",
            "Is Hormuz traffic normal?", "Has tanker traffic through Hormuz returned to normal?", "Is the Strait of Hormuz back to normal?",
            "Is traffic through Hormuz below normal?", "Is oil tanker traffic in the Strait of Hormuz normal?", "Is Hormuz back to normal", "so is hormuz traffic normal now?")
checks.append(("the plain questions in their common forms get their word, with or without a question mark, in any case",
               [_word45(_hz42, q) for q in _plain45] == ["No", "No", "Yes", "No", "No", "No", "Yes", "No", "No", "No"], str([(q, _word45(_hz42, q)) for q in _plain45])))
_vd45 = lambda s, q=_QN45, r=None: _prose_b.hormuz_verdict(DeskAnswer(summary=s, facts=[], readings=[r or _hz42]), q)  # noqa: E731
_op45 = lambda s, q=_QN45, r=None: _prose_b.hormuz_verdict_opened(DeskAnswer(summary=s, facts=[], readings=[r or _hz42]), q)  # noqa: E731
_ctx45 = "UKMTO corroborated 175 transits of the Strait of Hormuz in the seven days to 2026-11-18, 25.0 a day."
_no45, _yes45 = _prose_b.hormuz_verdict_lead("No"), _prose_b.hormuz_verdict_lead("Yes")
_QT45 = "How many tankers are getting through Hormuz, and how does that compare with 2022?"
# Code writes the word (the paid check of 1 Jan 2027: asked of the model, "Is traffic ... unusual?" got "No, ..." eight
# times of eight, and a question that asks how many got it twice of twice)
checks.append(("an answer that opens with the count owes nothing, and code writes the word in front of it: No under 'normal' at a quarter of the level, "
               "Yes under 'unusual', and the other way round at the level; the words are 'No, measured against the level of 2022'",
               _no45 == "No, measured against the level of 2022" and _vd45(_ctx45) == "" and _vd45(_ctx45, q=_QU45) == ""
               and _op45(_ctx45) == _no45 + ": " + _ctx45 and _op45(_ctx45, q=_QU45) == _yes45 + ": " + _ctx45
               and _op45(_ctx45, r=_at45["normal"]) == _yes45 + ": " + _ctx45 and _op45(_ctx45, q=_QU45, r=_at45["normal"]) == _no45 + ": " + _ctx45,
               str((_vd45(_ctx45), _op45(_ctx45), _op45(_ctx45, q=_QU45)))))
checks.append(("code writes nothing where no word is made (between the thresholds, a question about the count, a reading without UKMTO's count, an "
               "empty summary), and nothing over a Yes or No that is already there: written twice it is written once",
               _op45(_ctx45, r=_at45["between"]) == _ctx45 and _op45(_ctx45, q="How many ships pass Hormuz?") == _ctx45 and _op45(_ctx45, q=_QT45) == _ctx45
               and _op45("PortWatch counted 21 vessels.", r=_made27(lambda: _rd.hormuz_traffic(_Hz42(weeks=())))) == "PortWatch counted 21 vessels."
               and _op45("") == "" and _op45(_op45(_ctx45)) == _op45(_ctx45) and _op45("No, not by the level of 2022: " + _ctx45) == "No, not by the level of 2022: " + _ctx45
               and _op45("Not by the 2022 level: " + _ctx45) == "Not by the 2022 level: " + _ctx45, str((_op45(_ctx45, r=_at45["between"]), _op45(_op45(_ctx45))))))
# A Yes or No of the model's own without its measure: the second paid check sent four such drafts of fourteen answers
# back for the year ("No, traffic is not at normal levels: UKMTO ...", "Not back to normal on the counts available:
# ...", "Yes: ..."). Code's words take the place of the bare word and of a clause that holds no figure and no name.
_barew45 = {"No: " + _ctx45: _no45 + ": " + _ctx45, "No. " + _ctx45: _no45 + ": " + _ctx45,
           "No, traffic is not at normal levels: " + _ctx45: _no45 + ": " + _ctx45,
           "Not back to normal on the counts available: " + _ctx45: _no45 + ": " + _ctx45,
           "No, traffic is well below normal. " + _ctx45: _no45 + ": " + _ctx45,
           "No, UKMTO corroborated only 175 transits in the seven days to 2026-11-18, 25.0 a day. Both counts are minimums.":
               _no45 + ": UKMTO corroborated only 175 transits in the seven days to 2026-11-18, 25.0 a day. Both counts are minimums.",
           "No, UKMTO corroborated 175 transits in the seven days to 2026-11-18: 25.0 a day.":
               _no45 + ": UKMTO corroborated 175 transits in the seven days to 2026-11-18: 25.0 a day.",
           "No, the strait is far from normal: the Strait of Hormuz saw 175 transits corroborated by UKMTO, 25.0 a day.":
               _no45 + ": the Strait of Hormuz saw 175 transits corroborated by UKMTO, 25.0 a day.",
           # a clause that names a count is kept, figure or none: it may be the only place that says whose count this is
           "No, by UKMTO's count traffic is far below the level: the week saw 175 transits, 25.0 a day.":
               _no45 + ": by UKMTO's count traffic is far below the level: the week saw 175 transits, 25.0 a day."}
checks.append(("a bare Yes or No of the model's own gets its measure from code: the word alone, or a clause without a figure or a count's name, gives way "
               "to 'No, measured against the level of 2022: '; a clause that holds a figure or UKMTO's name is kept, and only the word gives way",
               [_op45(s) for s in _barew45] == list(_barew45.values()) and all(_vd45(s) == "" for s in _barew45)
               and _op45("Yes: " + _ctx45, q=_QU45) == _yes45 + ": " + _ctx45,
               str([(s[:60], _op45(s)[:110]) for s, want in _barew45.items() if _op45(s) != want or _vd45(s)])))
checks.append(("... and not where the model's sentence names the year, is softened, or is all there is",
               _op45("No, against the 2022 level traffic is not normal: " + _ctx45) == "No, against the 2022 level traffic is not normal: " + _ctx45
               and _op45("Not quite normal: " + _ctx45, r=_at45["normal"]) == "Not quite normal: " + _ctx45
               and _op45("No.") == "No." and _op45("No, traffic is not normal.") == _no45 + ": traffic is not normal.", str(_op45("Not quite normal: " + _ctx45, r=_at45["normal"]))))
checks.append(("the words in front read as one line: a common first word is lowered, a name is not, and a summary that starts with the measure itself "
               "does not get it twice",
               _op45("The Strait of Hormuz saw 175 transits corroborated by UKMTO in the seven days to 2026-11-18.") == _no45 + ": the Strait of Hormuz saw 175 transits corroborated by UKMTO in the seven days to 2026-11-18."
               and _op45("Hormuz traffic: UKMTO corroborated 175 transits.") == _no45 + ": Hormuz traffic: UKMTO corroborated 175 transits."
               and _op45("Measured against the level of 2022, UKMTO corroborated 175 transits.") == "No, measured against the level of 2022, UKMTO corroborated 175 transits.",
               str((_op45("The Strait of Hormuz saw 175 transits."), _op45("Measured against the level of 2022, UKMTO corroborated 175 transits.")))))
_fine45 = (_no45 + ": " + _ctx45, "No, not by the level of 2022: " + _ctx45, "No, tanker traffic is far from the normal of 2022. " + _ctx45,
           "Not by the 2022 level: " + _ctx45, "no, against the level of 2022 it is not normal: " + _ctx45)
checks.append(("a Yes or No of the model's own with its measure, in the forms a writer uses, owes nothing",
               [_vd45(s) for s in _fine45] == [""] * len(_fine45), str([(s[:50], _vd45(s)) for s in _fine45 if _vd45(s)])))
_bad45 = _vd45("Yes, by the level of 2022 traffic is normal. " + _ctx45)
_badu45 = _vd45(_no45 + ": " + _ctx45, q=_QU45)
checks.append(("the wrong word is refused, and the message says what the question asks and what the answer as asked is: Yes at a quarter of the level, "
               "No at the level, and the No that the paid check got under 'unusual'",
               'The question asks whether traffic is normal, and' in _bad45 and 'the answer to the question as asked is "No"' in _bad45
               and 'The summary opens with "Yes"' in _bad45 and 'code then writes "No, measured against the level of 2022: " in front of it' in _bad45
               and 'as asked is "Yes"' in _vd45("No, not by the level of 2022. " + _ctx45, r=_at45["normal"])
               and 'unusual, that is NOT normal' in _badu45 and 'as asked is "Yes"' in _badu45 and 'The summary opens with "No"' in _badu45
               and 'as asked is "No"' in _vd45("Yes, it is unusual by the level of 2022. " + _ctx45, q=_QU45, r=_at45["normal"]), str((_bad45, _badu45))))
_notun45 = _vd45("Not unusual against the 2022 level, but well below it: " + _ctx45, q=_QU45)
checks.append(("a 'Not ...' of the model's own says what its clause denies: 'Not unusual ..., but well below it' at a quarter of the level is sent back under "
               "'unusual' (the third paid check had it as a final answer), 'Not normal ...' passes there, and 'Not unusual' passes at the level, where "
               "code writes its No over it; 'No, traffic is not unusual' at the level is no contradiction",
               'as asked is "Yes"' in _notun45 and 'The summary opens with "Not unusual against the 2022 level"' in _notun45
               and _vd45("Not normal by the level of 2022: " + _ctx45, q=_QU45) == ""
               and _vd45("Not unusual: " + _ctx45, q=_QU45, r=_at45["normal"]) == "" and _op45("Not unusual: " + _ctx45, q=_QU45, r=_at45["normal"]) == _no45 + ": " + _ctx45
               and 'as asked is "Yes"' in _vd45("Not normal against the 2022 level: " + _ctx45, r=_at45["normal"])
               and _vd45("No, traffic is not unusual by the level of 2022: " + _ctx45, q=_QU45, r=_at45["normal"]) == "", _notun45))
_tk45 = _made27(lambda: _rd.hormuz_traffic(_Hz45(175, 140)))
_all45 = "UKMTO corroborated 175 transits of the Strait of Hormuz in the seven days to 2026-11-18, 25.0 a day. That is 25.0% of PortWatch's 2022 average of 100.0 a day."
_owes45 = _vd45(_all45, r=_tk45)
checks.append(("under a question about tankers the answer rests on the tankers, and the summary gives their percent: the all-vessel percent alone is sent back "
               "with the percent and its level; not under a question about all traffic, nor where the tankers' percent is there",
               'The question is about tankers, and the "No" rests on UKMTO\'s count of tankers: 33.3% of PortWatch\'s 2022 tanker average of 60.0 a day' in _owes45
               and _vd45(_all45, q="Is traffic through Hormuz normal?", r=_tk45) == ""
               and _vd45(_all45 + " Its tankers are 33.3% of PortWatch's 2022 tanker average of 60.0 a day.", r=_tk45) == "", _owes45))
_self45 = _vd45("No, by the level of 2022 traffic is normal: " + _ctx45)
_code45 = _vd45("Traffic through Hormuz is normal by the level of 2022. " + _ctx45)
checks.append(("a line that says the opposite of its own first word is sent back, and so is a first sentence that says the opposite of the word code will "
               "write",
               "then says" in _self45 and "Say one thing" in _self45
               and "then says" in _vd45("Yes, by the level of 2022 traffic is far from normal: " + _ctx45, r=_at45["normal"])
               and _vd45("Yes, by the level of 2022 it is unusual: " + _ctx45, q=_QU45) == ""
               and 'Code opens this answer with "No, measured against the level of 2022"' in _code45 and "'is normal'" in _code45,
               str((_self45, _code45))))
checks.append(("a first sentence that says traffic has recovered, or that the strait is open and busy, is against a No (the tester's L1)",
               "Code opens this answer with" in _vd45("Tanker traffic has recovered. " + _ctx45)
               and "then says" in _vd45(_no45 + ": the strait is open and busy. " + _ctx45), _vd45("Tanker traffic has recovered. " + _ctx45)))
_open45 = _vd45(_no45 + ": " + _ctx45, q=_QT45)
checks.append(("a Yes or No under a question that asks how many is sent back (the paid check got 'No, measured against the level of 2022: ...' under "
               "'How many tankers ..., and how does that compare with 2022?'); not where a clause of the question may ask yes or no, nor a 'Not ...'",
               'The question does not ask yes or no, and the summary opens with "No"' in _open45
               and 'opens with "Yes"' in _vd45("Yes, 175 transits: " + _ctx45, q="How many ships pass Hormuz?")
               and _vd45(_no45 + ": " + _ctx45, q="How many ships pass Hormuz, and is that normal?") == ""
               and _vd45(_no45 + ": " + _ctx45, q="What does UKMTO show, and can we tell whether traffic has recovered?") == ""
               and _vd45("No, Hormuz is not closed: " + _ctx45, q="Is Hormuz closed?") == ""
               and _vd45("Not many: " + _ctx45, q="How many ships pass Hormuz?") == "", _open45))
checks.append(("nothing is judged where no word is forced, under a softened opening that is wrong, or under a reading without UKMTO's count",
               _vd45(_ctx45, r=_at45["between"]) == "" and _vd45("Yes. " + _ctx45, r=_at45["between"]) == ""
               and _vd45("Not quite normal by the level of 2022. " + _ctx45, r=_at45["normal"]) == ""
               and _vd45("No. PortWatch counted 21 vessels.", q="How many ships pass Hormuz?", r=_made27(lambda: _rd.hormuz_traffic(_Hz42(weeks=())))) == "",
               str((_vd45(_ctx45, r=_at45["between"]), _vd45("Not quite normal. " + _ctx45, r=_at45["normal"])))))


def _ground45(summary, question, source=None, out=False):
    """What the output check says of an answer from the Hormuz reading on section 42's counts: "" when it passes, or,
    with `out`, the summary it returns."""
    ctx = _NS(deps=_agent.Deps(source=source or _Hz42()), tool_call_id="t", prompt=question)
    r = _agent.get_hormuz_traffic(ctx)
    try:
        got = _agent.grounded(ctx, DeskAnswer(facts=[], cites=[r.key], summary=summary, caveats=[]))
        return got.summary if out else ""
    except _Retry as e:
        return "SENT BACK: " + str(e)


_own42 = _hz42.context if _hz42 is not None else ""
_g45 = {k: _made27(lambda s=s, q=q: _ground45(s, q, out=True)) for k, (s, q) in {
    "count first": (_own42, _QN45), "word first": (_no45 + ": " + _own42, _QN45), "unusual": (_own42, _QU45),
    "count question": (_own42, "How many ships pass Hormuz?"), "word under a count question": (_no45 + ": " + _own42, _QT45),
    "wrong word": (_no45 + ": " + _own42, _QU45)}.items()}
checks.append(("the output check passes the reading's own text under the yes-or-no question and returns it with the word in front, No under 'normal' and "
               "Yes under 'unusual'; a right word of the model's own is left as it is; under a question about the count nothing is put in front",
               (_g45["count first"] or "").startswith("No, measured against the level of 2022: UKMTO corroborated 175 transits")
               and (_g45["unusual"] or "").startswith("Yes, measured against the level of 2022: UKMTO corroborated 175 transits")
               and (_g45["word first"] or "").startswith("No, measured against the level of 2022: UKMTO corroborated 175 transits")
               and (_g45["word first"] or "").count("measured against the level of 2022") == 1
               and (_g45["count question"] or "").startswith("UKMTO corroborated 175 transits"), str({k: (v or "")[:120] for k, v in _g45.items()})))
checks.append(("the output check sends back a No under a question that asks how many, and the wrong word under 'unusual'",
               (_g45["word under a count question"] or "").startswith("SENT BACK") and "does not ask yes or no" in _g45["word under a count question"]
               and (_g45["wrong word"] or "").startswith("SENT BACK") and 'as asked is "Yes"' in _g45["wrong word"],
               str({k: (v or "")[:200] for k, v in _g45.items() if k in ("word under a count question", "wrong word")})))
_st45 = _made27(lambda: _scr._answer([_NS(tool_name="get_hormuz_traffic", content=_hz42, tool_call_id="t", part_kind="tool-return")], _QN45))
checks.append(("the scripted stand-in writes the reading's own text and no yes or no, as a model is told to: code opens it",
               _st45 is not None and str(_st45.get("summary", "")).startswith("UKMTO corroborated 175 transits"), str(_st45)[:200]))
_doc45, _ins45 = " ".join((_agent.get_hormuz_traffic.__doc__ or "").split()), " ".join(_agent.INSTRUCTIONS.split())
checks.append(("the model is told never to open with Yes or No, that code writes the word, and never to name PortWatch before UKMTO's count; neither text "
               "holds the line itself as an example to copy",
               "never with Yes or No: asked yes or no whether traffic is normal, code writes that word in front of your first sentence" in _doc45
               and "Never open a summary about Hormuz with Yes or No" in _ins45 and "code writes that word in front of your first sentence" in _ins45
               and "Never name PortWatch, its 2022 average included, before UKMTO's count" in _doc45
               and "No, measured" not in _doc45 and "No, measured" not in _ins45 and "Yes, measured" not in _doc45 + _ins45
               # nor the words "one year", which the model copied and the check of windows then read as a window of one year
               # (four drafts of fourteen answers sent back in the second paid check)
               and "one year" not in _doc45.split("Use for 'is tanker traffic")[-1], ""))
# A count of UKMTO's measured against PortWatch's level is not "said of PortWatch" (the paid check of 1 Jan 2027: two
# true sentences sent back of ten answers; on the lake the live rule refused five true forms of five). Made-up counts
# whose figures differ: 175 transits, 25.0 a day; 140 tankers, 20.0 a day; PortWatch's 2022 level 100.0 and 60.0.
_lead45 = "UKMTO corroborated 175 transits of the Strait of Hormuz in the seven days to 2026-11-18. "
_hp45 = lambda s, lead=_lead45: _prose_b._hormuz_problems(DeskAnswer(summary=lead + s, facts=[], readings=[_tk45]), lead + s)  # noqa: E731
_true45 = ("That is 25.0% of PortWatch's count of 2022 of 100.0 vessels a day (a rough comparison between two counts), and the 140 tanker transits, "
           "20.0 a day, are 33.3% of PortWatch's 2022 tanker level of 60.0 a day.",
           "Its tanker count of 20.0 a day is a rough 33.3% of PortWatch's 2022 tanker level of 60.0 a day.",
           "The 175 transits of the week are 25.0% of PortWatch's 2022 average of 100.0 a day.",
           "Tankers ran at 20.0 a day, against PortWatch's 2022 tanker average of 60.0 a day.",
           "At 25.0 a day, traffic is 25.0% of the level of 2022, compared with PortWatch's 2022 average of 100.0 a day.",
           "The week's 175 transits are a quarter of the level, relative to PortWatch's average of 2022 of 100.0 a day.",
           # the tester's five true forms, in these counts
           "Against PortWatch's 2022 average of 100.0 vessels a day, the week's 25.0 a day is 25.0%.",
           "The week's 175 transits run at 25.0 a day, against PortWatch's 2022 level of 100.0.",
           "Tankers ran at 20.0 a day, compared with PortWatch's 2022 average of 60.0.",
           "At 25.0 a day, traffic is a quarter of PortWatch's count of 2022, 100.0 a day.")
checks.append(("a count of UKMTO's set against PortWatch's level of 2022 passes, where PortWatch is named only as the owner of that level and the sentence "
               "before left UKMTO as the count spoken of",
               _tk45 is not None and [_hp45(s) for s in _true45] == [[]] * len(_true45), str([(s[:60], _hp45(s)) for s in _true45 if _hp45(s)])))
_refused45 = lambda got: any("is UKMTO's count; the sentence says it of PortWatch" in x or "is a count of all vessels; the sentence says it of tankers" in x  # noqa: E731
                             or "the sentence says it as a day's" in x or "is a figure of tankers; the sentence has to say so" in x for x in got)
checks.append(("... and not standing alone, nor after a sentence that left PortWatch as the count spoken of",
               all(_refused45(_hp45(s, "")) for s in _true45) and _refused45(_hp45(_true45[2], "UKMTO corroborated 175 transits, and PortWatch counted 21. ")),
               str([s[:50] for s in _true45 if not _refused45(_hp45(s, ""))])))
_false45 = ("PortWatch's 2022 level was 175 vessels.", "PortWatch counted 175 vessels in the week, 25.0% of PortWatch's 2022 level.",
            "175 vessels was PortWatch's 2022 level.", "That is 25.0% of PortWatch's 2022 level of 175 vessels a week.",
            "By PortWatch, 140 tankers passed, 33.3% of PortWatch's 2022 tanker level.",
            "Ships that broadcast their position numbered 175, 25.0% of PortWatch's 2022 level.",
            "Against PortWatch's 2022 average of 100.0 a day, PortWatch's week was 175.",
            "PortWatch's tally for the week is 140 tankers, against PortWatch's 2022 tanker average of 60.0 a day.",
            "The week's 175 is PortWatch's figure, 25.0% of PortWatch's 2022 level.",
            "The week's 175 transits agree with PortWatch's count.", "There were 175 transits in the week, according to PortWatch's count of 2022.",
            # PortWatch named after "of" without its level of 2022 is a count, not the level's owner
            "The week's 175 transits are well short of PortWatch's count.",
            # the tester's twenty false sentences (its M1: eleven passed the first form), in these counts
            "Of PortWatch's 2022 level of 100.0 vessels a day, its count of this week is 25.0.",
            "Against PortWatch's 2022 average of 100.0 vessels a day, its newest count is 175 for the week.",
            "The newest broadcast-free count is 175, against PortWatch's 2022 level of 100.0 a day, from the same source.",
            "The same source now shows 25.0 a day, against PortWatch's 2022 level of 100.0.",
            "The IMF's own count is now 25.0 a day, against PortWatch's 2022 level of 100.0.",
            "The IMF counted 175 transits in the week, 25.0% of PortWatch's 2022 level.",
            "The satellite count is 25.0 a day, a quarter of PortWatch's 2022 level of 100.0.",
            "Ship-tracking data show 175 transits, 25.0% of PortWatch's 2022 level.",
            "Traffic was 175 transits a day, against PortWatch's 2022 level of 100.0.",
            "The 175 tanker transits are 33.3% of PortWatch's 2022 tanker level of 60.0 a day.",
            "The 140 transits of all vessels are 25.0% of PortWatch's 2022 level.",
            "Tankers ran at 25.0 a day, against PortWatch's 2022 tanker average of 60.0.",
            "The week's 25.0 a day is above PortWatch's 2022 level of 100.0.",
            "In 2022 traffic was 175 a week, more than PortWatch's count of 2022 shows.",
            "In December 2022 there were 175 transits, against PortWatch's 2022 average of 100.0 a day.",
            "PortWatch counted 175 transits in the week.", "PortWatch's 2022 level was 175.",
            "The week's 175 transits agree with PortWatch's count for 2022.",
            "The 175 transits are the same as PortWatch's count of 2022.")
checks.append(("UKMTO's count is still refused where PortWatch is said to count it, is the subject, or takes the figure as its level; where the count goes by "
               "another name (the IMF, a satellite or ship-tracking count, the same source, broadcast positions); where 2022 is a time; where 'its' "
               "follows the owner; after 'agree with' or 'according to'; and a count of all vessels led up to by 'Tankers'",
               all(_refused45(_hp45(s)) for s in _false45), str([s for s in _false45 if not _refused45(_hp45(s))])))
# A percent needs its own base beside it (a cold reader's finding, 1 Jan 2027). Made-up counts where the two percents
# differ: UKMTO's week 175 (25 a day, 25% of 100) with 140 tankers (20 a day, 33.333333% of 60).
_tb45 = lambda s, r=None: _prose_b.hormuz_tanker_base(DeskAnswer(summary=s, facts=[], readings=[r or _tk45]))  # noqa: E731
_bare45 = _tb45("Against PortWatch's 2022 average of 100.0 vessels a day, that is 25.0% for all vessels and 33.3% for tankers.")
checks.append(("a summary that gives the tankers' percent beside the all-vessel level alone owes the tankers' own level, and the message names both levels",
               "33.3% of the 2022 level and not the level it is a percent of" in _bare45 and "average of TANKERS, 60.0 a day, not the 100.0 of all vessels" in _bare45,
               _bare45))
checks.append(("with the tankers' level in the summary, or without the tankers' percent, nothing is owed; nor where the two percents round alike, "
               "nor under a reading without UKMTO's tankers",
               _tb45("UKMTO's tankers are 33.3% of PortWatch's 2022 tanker average of 60.0 a day, and all vessels 25.0% of its 100.0 a day.") == ""
               and _tb45("UKMTO's count of all vessels is 25.0% of PortWatch's 2022 average of 100.0 a day.") == ""
               and _tb45("That is 25.0% for all vessels and 25.0% for tankers.", r=_hz42) == ""
               and _tb45("PortWatch counted 21 vessels.", r=_made27(lambda: _rd.hormuz_traffic(_Hz42(weeks=())))) == "", ""))
_own45 = _tk45.context if _tk45 is not None else ""
_gb45 = {k: _made27(lambda s=s: _ground45(s, "How many ships pass Hormuz?", _Hz45(175, 140))) for k, s in {
    "own text": _own45, "bare percent": _own45.replace(", 60.0 of them tankers", "")}.items()}
checks.append(("the output check passes the reading's own text, which gives the tankers' level, and sends the same text back without that level: "
               "the tankers' percent then stands beside the all-vessel level alone",
               ", 60.0 of them tankers" in _own45 and _gb45["own text"] == ""
               and "average of TANKERS, 60.0 a day, not the 100.0 of all vessels" in (_gb45["bare percent"] or ""),
               str({k: (v or "")[:300] for k, v in _gb45.items()})))
checks.append(("nothing in section 45 raised an error where a reading or an answer was expected", not _raised27[_raised_before45:], str(_raised27[_raised_before45:])))

# ---- 46. True sentences three released rules sent back (ideas 525 (f), 566 and 568; 2 Jan 2027) ---------------------
# (a) "from a first value of 75.99 to a latest of 80.9, a change of 4.91 (6.46%)": both ends of a change, each as what
#     it is, say which way it went. 15 drafts of wti_five_years and wti_stats in the gates of 30 Dec to 1 Jan.
# (b) "..., with the EU at 54.35% full": the EU's own figure was given to the country named before it.
# (c) "below their levels of 13 and 52 weeks ago": two spans of a text that share their noun; the 13 was "a number no
#     tool returned" in 7 drafts of those gates.
# Made-up readings: a rise (40.0 to 55.5), a fall (90.0 to 72.0), a series below nought that falls further (-2.0 to
# -5.5: the frozen data holds no negative value), a what-if score, one line of a changes reading, and a fact.
_raised_before46 = len(_raised27)
_D46 = _dt.date(2026, 11, 20)
_rd46 = lambda key, values: _Reading(key=key, title="t", period=_D46, units="Dollars per Barrel", series_ids=["X.D"], values=values)  # noqa: E731
_up46 = _rd46("history:X.D:5", {"first": 40.0, "latest": 55.5, "low": 30.25, "high": 70.75, "average": 50.12, "observations": 1250.0,
                                "change": 15.5, "change_pct": 38.75})
_dn46 = _rd46("history:Y.D:5", {"first": 90.0, "latest": 72.0, "low": 61.25, "high": 99.75, "average": 80.12, "observations": 1250.0,
                                "change": -18.0, "change_pct": -20.0})
_ng46 = _rd46("history:Z.D:5", {"first": -2.0, "latest": -5.5, "low": -7.25, "high": 1.75, "average": -3.12, "observations": 1250.0,
                                "change": -3.5, "change_pct": -175.0})
_st46 = _rd46("stats:X.D:3", {"count": 750.0, "mean": 50.12, "median": 49.5, "min": 30.25, "max": 70.75, "first_value": 40.0,
                              "last_value": 55.5, "pct_change": 38.75})
_sc46 = _rd46("scenario:arb:us_crude_to_europe:+5:+0:-20", {"observed_score": -0.8, "scenario_score": -0.3, "score_change": 0.5})
_ch46 = _rd46("changes:7", {"A.D.latest": 55.5, "A.D.previous": 50.0, "A.D.change": 5.5, "A.D.pct_change": 11.0})
_fl46 = _rd46("history:F.D:5", {"first": 55.49, "latest": 55.51, "low": 50.25, "high": 60.75, "average": 55.12, "observations": 1250.0,
                                "change": 0.02, "change_pct": 0.036043})
_c246 = _rd46("changes:7", {"A.D.latest": 55.5, "A.D.previous": 50.0, "A.D.change": 5.5, "A.D.pct_change": 11.0,
                            "B.D.latest": 20.0, "B.D.previous": 26.0, "B.D.change": -6.0, "B.D.pct_change": -23.076923})
_ft46 = _Fact(series_id="PET.RWTC.D", name="WTI spot", units="Dollars per Barrel", latest_period=_D46, latest_value=80.9, lookback_days=30,
              base_period=_D46 - _dt.timedelta(days=30), base_value=83.4, change_abs=-2.5, change_pct=-2.997602)
_way46 = lambda s, r=None, facts=(): [p for p in _prose_b.direction_problems(  # noqa: E731
    DeskAnswer(summary=s, facts=list(facts), readings=[] if facts else [r or _up46])) if "does not say which way" in p or "is described as" in p
    or "every change in the facts" in p]
_said46 = {
    "from and to": ("X ran from 40.0 to 55.5 dollars per barrel, a change of 15.5 dollars (38.75 percent).", None),
    "first and latest": ("X ran from a first value of 40.0 to a latest of 55.5, a change of 15.5 (38.75%).", None),
    "was and is": ("The first value was 40.0 and the latest is 55.5, a change of 15.5 over the window.", None),
    "started and ended": ("X started at 40.0 and ended at 55.5, a change of 15.5 or 38.75%.", None),
    "end first": ("X finished at 55.5 dollars against 40.0 at the start, a change of 38.75 percent.", None),
    "at the start": ("It moved from 40.0 at the start to 55.50 at the end, a change of 38.75%.", None),
    "in brackets": ("X (40.0 at the start, 55.5 at the end) shows a change of 15.5.", None),
    "now and ago, after the values": ("X is 55.5 now, from 40.0 five years ago, a change of 15.5.", None),
    "earlier and today, after the values": ("X was 40.0 five years earlier and is 55.5 today, a change of 15.5.", None),
    "a year ago, after the start": ("X was 40.0 a year ago and is 55.5 today, a change of 15.5.", None),
    "last year, before the start": ("X ended last year at 40.0 and is now at 55.5, a change of 15.5.", None),
    "last year, with a comma before 'is now'": ("X, which ended last year at 40.0, is now at 55.5 dollars, a change of 15.5 dollars.", None),
    "last month, after the start": ("X was 40.0 last month and is 55.5 now, a change of 15.5.", None),
    "the change first": ("A change of 15.5, from 40.0 to 55.5, over five years.", None),
    "a fall": ("Y ran from 90.0 to 72.0, a change of 18.0 (20.0%).", _dn46),
    "below nought": ("Z went from -2.0 at the start to -5.5 at the end, a change of 3.5.", _ng46),
    "statistics": ("The price moved from 40.0 to 55.5 over the window, a change of 38.75%.", _st46),
    "a what-if": ("The score would move from an observed -0.8 to a scenario -0.3, a shift of 0.5.", _sc46),
    "a ranked change": ("A went from a previous 50.0 to a latest 55.5, a change of 5.5 (11.0%).", _ch46),
    "'to' after 'from', past a word for a start": ("X went from 40.0 in its first week to 55.5 in the last one, a change of 15.5.", None),
    "a word of the same way, far back": ("Over the window the price rose from 40.0 to 55.5 dollars per barrel, a change of 38.75 percent.", None),
    "'starting from'": ("Starting from 40.0 dollars per barrel, X now stands at 55.5, a change of 38.75%.", None),
    "'traded from'": ("X traded from 40.0 to 55.5 dollars, a change of 15.5.", None),
    "a name before 'from'": ("Over five years WTI spot from 40.0 to 55.5, a change of 15.5.", None),
    "a word of the right way before 'from', far from the figure": ("X climbed from 40.0 to 55.5 dollars per barrel over the long window, a change of 38.75 percent.", None),
    "'first' and 'now'": ("With a first value of 40.0, X is now at 55.5, a change of 15.5.", None),
    "said after the value": ("40.0 was the first value and 55.5 is the latest, a change of 15.5.", None),
    "an earlier value": ("X is now at 55.5 against an earlier 40.0, a change of 15.5.", None),
    "a first value that is now the latest": ("The first 40.0 is now 55.5, a change of 15.5.", None),
    "another verb of the right way before 'from'": ("X rallied from 40.0 to 55.5 dollars per barrel over the long window, a change of 38.75 percent.", None),
    "'newest' said after": ("55.5 is the newest figure, from 40.0, a change of 15.5.", None),
}
checks.append(("a change with no word for its way passes where the sentence gives both of its ends, the start said as a start and the end as an end: "
               "after 'from' and 'to', as the first and the latest, with 'at the start' and 'at the end', 'now' and 'five years ago' after them; a "
               "rise, a fall, a series below nought, the statistics' change, a what-if's, one line of a ranking",
               all(_made27(lambda s=s, r=r: _way46(s, r)) == [] for s, r in _said46.values()),
               str({k: _made27(lambda s=s, r=r: _way46(s, r)) for k, (s, r) in _said46.items() if _made27(lambda s=s, r=r: _way46(s, r)) != []})))
checks.append(("... and of a fact: its base and its latest value",
               _made27(lambda: _way46("WTI went from 83.4 to 80.9 over the month, a change of 2.5 dollars (3.00%).", facts=[_ft46])) == []
               and _made27(lambda: _way46("WTI is at 80.9 now, from 83.4 a month earlier, a change of 2.5.", facts=[_ft46])) == []
               and bool(_made27(lambda: _way46("WTI is at 80.9, and 83.4 is on the page too, a change of 2.5.", facts=[_ft46])))
               and bool(_made27(lambda: _way46("WTI went from 80.9 to 83.4 over the month, a change of 2.5 dollars.", facts=[_ft46])))
               and bool(_made27(lambda: _way46("WTI changed by 2.5 over the month.", facts=[_ft46]))), ""))
_unsaid46 = {
    "no end": ("X changed by 15.5 over the window.", None),
    "turned round, from and to": ("X ran from 55.5 to 40.0, a change of 15.5.", None),
    "turned round, started and ended": ("X started at 55.5 and ended at 40.0, a change of 15.5.", None),
    "turned round, first and latest": ("The first value was 55.5 and the latest is 40.0, a change of 15.5.", None),
    "turned round, end first": ("X finished at 40.0 against 55.5 at the start, a change of 38.75 percent.", None),
    "turned round, to before from": ("X went to 40.0 from 55.5, a change of 15.5.", None),
    "turned round, back to": ("From 55.5 back to 40.0, a change of 15.5.", None),
    "turned round, now and from": ("It is now at 40.0, from 55.5, a change of 15.5.", None),
    "other values": ("The high was 70.75 and the low 30.25, a change of 15.5.", None),
    "other values as the ends": ("The low was 30.25 at the start and the high 70.75 at the end, a change of 15.5.", None),
    "one end only": ("The latest is 55.5 and the average 50.12, a change of 15.5.", None),
    "ends with no word for which is which": ("Between 40.0 and 55.5 there is a change of 15.5.", None),
    "'to' without 'from'": ("Compared to 40.0, the figure 55.5 is the first, a change of 15.5.", None),
    "'to' without 'from', before the end": ("Compared to 55.5, the figure 40.0 came out of it, a change of 15.5.", None),
    "one end said, beside a 'to' that is no end": ("Next to 55.5 the first value was 40.0, a change of 15.5.", None),
    "one value said two ways": ("X went from 40.0 to a first 55.5 at the end, a change of 15.5.", None),
    "one end said, the other not: the start": ("With a first value of 40.0, X is at 55.5, a change of 15.5.", None),
    "one end said, the other not: the end": ("The latest value is 55.5, and it was 40.0 five years back, a change of 15.5.", None),
    "one end said, the other not: 'now'": ("X is now 55.5, and it was 40.0 in the chart, a change of 15.5.", None),
    "the tester's: earlier and today, turned round": ("X was 55.5 dollars five years earlier and is 40.0 today, a change of 15.5.", None),
    "the tester's: 'ended last year' at the end value": ("X, which ended last year at 55.5, is at 40.0 dollars, a change of 15.5 dollars.", None),
    "the tester's: 'finished last month' at the end value": ("Y finished last month at 72.0 and trades at 90.0, a change of 18.0.", _dn46),
    "the tester's: first month and last, turned round": ("X averaged 55.5 in the first month and 40.0 in the last, a change of 15.5.", None),
    "a verb of the other way that no direction list holds": ("X weakened from 40.0 to 55.5 dollars, a change of 15.5.", None),
    "the same for a fall": ("Y rallied from 90.0 to 72.0, a change of 18.0.", _dn46),
    "last month after the end value": ("X was 55.5 last month and is 40.0 now, a change of 15.5.", None),
    "the words after a value, past a comma": ("Y is at 90.0, last month it ended at 72.0, a change of 18.0.", _dn46),
    "the same, past a unit and a comma": ("Y is at 90.0 dollars, a month earlier it ended at 72.0, a change of 18.0.", _dn46),
    "a verb of the other way, not before 'from'": ("X weakened over the window, with a first value of 40.0 and a latest of 55.5, a change of 15.5.", None),
    "the same, past 'and'": ("X is at 40.0 and five years ago it ended at 55.5, a change of 15.5.", None),
    "a time that is not right after the value": ("Y is at 90.0 against a month ago when it ended at 72.0, a change of 18.0.", _dn46),
    "the same, with a comma after the time": ("X is at 40.0 against five years ago, when it ended at 55.5, a change of 15.5.", None),
    "a time with a word that is no count": ("Y is at 90.0 some months ago it ended at 72.0, a change of 18.0.", _dn46),
    "the words after a value, past a dash": ("Y is at 90.0 - last month it ended at 72.0 - a change of 18.0.", _dn46),
    "the same, past a long dash": ("Y is at 90.0 \u2014 last month it ended at 72.0 \u2014 a change of 18.0.", _dn46),
    "an end word after 'from'": ("X went from a latest 55.5 to a first 40.0, a change of 15.5.", None),
    "a verb no list holds before 'from'": ("X crumbled from 40.0 to 55.5 dollars, a change of 15.5.", None),
    "two words no list holds before 'from'": ("X backed off from 40.0 to 55.5 dollars, a change of 15.5.", None),
    "the same for a fall": ("Y pushed on from 90.0 to 72.0, a change of 18.0.", _dn46),
    "'below' in the sentence": ("X is below where it began, from 40.0 to 55.5, a change of 15.5.", None),
    "'not' in the sentence": ("X did not hold, from 40.0 to 55.5, a change of 15.5.", None),
    "a noun of the other way": ("X suffered a loss, from 40.0 to 55.5, a change of 15.5.", None),
    "said after the value, turned round": ("40.0 is the latest figure and 55.5 was the first, a change of 15.5.", None),
    "said after the value, against 'from' before it": ("From the report, 40.0 is the newest figure and 55.5 the older one, a change of 15.5.", None),
    "a word said of the value before": ("40.0 is the newest figure and 55.5 follows, a change of 15.5.", None),
    "both called the first": ("The first value was 40.0 and the first close 55.5, a change of 15.5.", None),
    "both called the end": ("One window ended at 40.0 and the other ended at 55.5, a change of 15.5.", None),
    "two ends that are written alike": ("X ran from 55.5 to 55.5, a change of 0.02.", _fl46),
    "the ends in another sentence": ("X started at 40.0 and ended at 55.5. The change was 15.5.", None),
    "a word of the other way, far back": ("It dropped over the five years to 55.5 dollars per barrel from 40.0 dollars per barrel, a change of 15.5.", None),
    "the other way, a fall": ("Y ran from 72.0 to 90.0, a change of 18.0.", _dn46),
    "the other way, below nought": ("Z went from -5.5 at the start to -2.0 at the end, a change of 3.5.", _ng46),
    "the other way, a what-if": ("The score would move from -0.3 to -0.8, a shift of 0.5.", _sc46),
    "the other way, a ranked change": ("A went from 55.5 to 50.0, a change of 5.5.", _ch46),
    "the ends of another line's change": ("A went from a previous 50.0 to a latest 55.5, and B saw a change of 6.0.", _c246),
}
checks.append(("... and is still sent back with no end, with one end said and the other not, with other values in their place, with the ends turned "
               "round in each of those forms (the tester's four among them), with the ends in another sentence, or with a word of the other way "
               "anywhere in the sentence, a market verb no direction list holds too",
               all(_made27(lambda s=s, r=r: _way46(s, r)) for s, r in _unsaid46.values()),
               str([k for k, (s, r) in _unsaid46.items() if not _made27(lambda s=s, r=r: _way46(s, r))])))
checks.append(("the word before a 'from' that says the start: a verb that says nothing of the way, a name, a word of the right way, a number, or nothing",
               _made27(lambda: _prose_b._from_is_plain([("word", "x"), ("word", "went"), ("word", "from")], 2, set(), set())) is True
               and _made27(lambda: _prose_b._from_is_plain([("word", "x"), ("word", "crumbled"), ("word", "from")], 2, set(), set())) is False
               and _made27(lambda: _prose_b._from_is_plain([("word", "x"), ("word", "crumbled"), ("word", "from")], 2, {2}, set())) is True
               and _made27(lambda: _prose_b._from_is_plain([("word", "x"), ("word", "rose"), ("word", "from")], 2, set(), {"rose"})) is True
               and _made27(lambda: _prose_b._from_is_plain([("word", "x"), ("word", "rose"), ("word", "from")], 2, set(), {"fell"})) is False
               and _made27(lambda: _prose_b._from_is_plain([("num", "15.5"), ("word", "from")], 1, set(), set())) is True
               and _made27(lambda: _prose_b._from_is_plain([("word", "from")], 0, set(), set())) is True
               and _made27(lambda: _prose_b._from_is_plain([("word", "x")], None, set(), set())) is True, ""))
checks.append(("a wrong word beside the two ends is still the wrong word: 'fell from 40.0 to 55.5, a change of 15.5'",
               any("described as a fall" in p for p in _made27(lambda: _way46("X fell from 40.0 to 55.5, a change of 15.5.")) or []), ""))
_role46 = lambda s, n: _prose_b._end_role(   # noqa: E731
    [("num", m.group().rstrip(",")) if m.lastgroup == "num" else ("word", m.group().lower()) for m in _prose_b._TOKEN.finditer(s)], n, False)[0]
checks.append(("a value takes what is said right after it ('40.0 was the first value'), the next value does not take those words, and a value said "
               "two ways is neither",
               _made27(lambda: _role46("40.0 was the first value and 55.5 came after", 0)) == "start"
               and _made27(lambda: _role46("40.0 was the first value and 55.5 came after", 6)) is None
               and _made27(lambda: _role46("From the report, 40.0 is the newest figure", 3)) == "both"
               and _made27(lambda: _role46("X 40.0 dollars per barrel is the latest", 1)) == "end", ""))
checks.append(("'at the start' right after a number is that number's and not the next one's; before its own number it is that number's",
               _made27(lambda: _role46("X 40.0 at the start, 55.5 afterwards", 5)) is None
               and _made27(lambda: _role46("X 40.0 at the start, 55.5 at the end", 5)) == "end"
               and _made27(lambda: _role46("At the start it was 40.0", 5)) == "start"
               and _made27(lambda: _role46("X 40.0 dollars per barrel at the end", 1)) == "end", ""))
# (b) the EU beside the countries, on the made-up table of section 43 (the EU 60.00% full)
_eu46 = {"with the EU at": "The least full were Slovakia (30.00%), Germany (50.00%) and France (70.00%), with the EU at 60.00% full.",
         "comma, the EU at": "Slovakia was at 30.00%, the EU at 60.00%.",
         "and the EU at": "Slovakia was at 30.00% and the EU at 60.00%.",
         "while the EU at": "Slovakia was at 30.00%, while the EU at 60.00% was twice as full.",
         "whereas the EU at": "Slovakia was at 30.00% whereas the EU at 60.00% was twice as full.",
         "but the EU at": "Slovakia was at 30.00% but the EU at 60.00% was twice as full.",
         "in brackets": "Slovakia was the least full at 30.00% (the EU at 60.00%).",
         "against the EU at": "Slovakia's storage is 30.00% full, against the EU at 60.00%.",
         "the EU as the place": "Portugal was the fullest in the EU at 95.00%."}
checks.append(("'..., with the EU at 60.00% full' after a list of countries is the EU's figure, not the last country's; 'the fullest in the EU at 95.00%' "
               "is still the country's",
               all(_made27(lambda s=s: _sr43(s)) == [] for s in _eu46.values()), str({k: _made27(lambda s=s: _sr43(s)) for k, s in _eu46.items()})))
_eux46 = {"a country at the EU's figure": "The least full were Slovakia and Germany, with France at 60.00% full.",
          "the EU at a country's figure": "The least full were Slovakia (30.00%) and Germany (50.00%), with the EU at 30.00% full.",
          "the EU as the place, the EU's figure": "Portugal was the fullest in the EU at 60.00%.",
          "both turned round": "The least full was Slovakia at 60.00%, with the EU at 30.00%."}
checks.append(("... and a country's figure said of the EU that way, or the EU's of a country, is still refused",
               all(_made27(lambda s=s: _sr43(s)) for s in _eux46.values()), str([k for k, s in _eux46.items() if not _made27(lambda s=s: _sr43(s))])))
# (c) two spans that share their noun
_pl46 = _prose_b.Pool()
_pl46.text("US commercial stocks of crude and products, the larger of the changes on 13 weeks and on 52 weeks in million barrels")
_nm46 = lambda s: _prose_b.text_problems(s, _pl46)  # noqa: E731
_sp46 = ("Stocks are below their levels of 13 and 52 weeks ago.", "Stocks are lower than 13 or 52 weeks ago.",
         "Stocks are lower than 13 and 52 weeks ago (the larger of the two changes is a draw).",
         "Stocks are lower, against 13 and 52 weeks ago.", "Stocks are below where they stood 13 and 52 weeks ago.",
         "Stocks have drawn for 13 and 52 weeks.", "Stocks are down versus 13 and 52 weeks ago.",
         "Stocks are below the levels seen 13 and 52 weeks earlier.", "Stocks are down over both the 13 and 52 weeks.",
         "Stocks are lower than both 13 and 52 weeks ago.", "Stocks are lower than 13 and 52 weeks ago, and crude rose.",
         "Stocks are lower than 13 weeks ago and 52 weeks ago.")
checks.append(("'13 and 52 weeks ago' passes where a cited text holds '13 weeks' and '52 weeks': two spans that share their noun, after a word a span follows",
               all(_made27(lambda s=s: _nm46(s)) == [] for s in _sp46), str({s: _made27(lambda s=s: _nm46(s)) for s in _sp46})))
_spx46 = ("Stocks are below their levels of 13 and 52.", "Stocks fell 13 and 52 million barrels.", "Stocks are below their levels of 13 and 500 weeks ago.",
          "Stocks are below their levels of 14 and 52 weeks ago.", "Brent could fall to 13 and 52 weeks later recover.",
          "Brent reached 13 and 52 weeks later fell.", "Stocks are 13 and 52 weeks of supply.", "Stocks are below their levels of 13, and 52 weeks ago.",
          "Stocks of 13 and 52.5 weeks ago.", "Stocks of 13 and 52,000 weeks ago.",
          "Exports fell to a low of 13 and 52 weeks later recovered.", "Demand came to a total of 13 and 52 weeks of demand.",
          "Stocks are higher than 13 and 52 weeks back they were lower.", "Crude is above a price of 13 and 52 weeks ago was lower.",
          "A price of 13 and 52 weeks was seen.", "Brent could fall to 13 and 52 weeks ago.", "Stocks are lower than 13 and 52 points.")
checks.append(("... and not without the noun, with another unit, beside a number no text holds, or where the first number does not follow such a word",
               all(("14" if " 14 " in s else "13") in (_made27(lambda s=s: _nm46(s)) or []) for s in _spx46),
               str([s for s in _spx46 if ("14" if " 14 " in s else "13") not in (_made27(lambda s=s: _nm46(s)) or [])])))
checks.append(("nothing in section 46 raised an error where a reading or an answer was expected", not _raised27[_raised_before46:], str(_raised27[_raised_before46:])))

# ---- 47. Three more true sentences the checks sent back (ideas 570, 571 and 572; 2 Jan 2027) ------------------------
# (a) "Funds are stretched short in WTI and stretched long in RBOB gasoline (91st percentile)" was "percentile 91 is
#     called low": any "stretched short" in a sentence called every rank in it low.
# (b) "The strategic reserve draw is masking a 6.08 million barrel four-week rise in commercial crude" was "described
#     as a fall": the look back took the reserve's "draw".
# (c) "on 4 of the last 5 days", the Oman curve reading's own words, was refused for its 4.
# Made-up readings: three ranks (5.5, 2.5 and 93.5), and commercial crude up 6,000 with the reserve down 15,000.
_raised_before47 = len(_raised27)
_wt47 = _Reading(key="watch:week", title="t", period=_D46, units="as each line", series_ids=["X.W"],
                 values={"Alpha: fund net percentile": 5.5, "Gamma: fund net percentile": 2.5, "Beta: fund net percentile": 93.5})
_rk47 = lambda s: [p for p in _prose_b.direction_problems(DeskAnswer(summary=s, facts=[], readings=[_wt47])) if "percentile" in p.lower()]  # noqa: E731
_side47 = {
    "short, then long with its rank": "Funds are stretched short in Alpha and stretched long in Beta (93.5 percentile).",
    "a whole rank": "Funds are stretched short in Alpha and stretched long in Beta (94th percentile of three years).",
    "the side after 'and'": "Funds are stretched short Alpha (5.5 percentile) and long Beta (93.5 percentile).",
    "long with its rank, then short": "Funds are stretched long in Beta (93.5 percentile) and stretched short in Alpha.",
    "one side, high": "Funds are stretched long in Beta, at the 93.5 percentile.",
    "one side, low": "Funds are stretched short in Alpha, at the 5.5 percentile.",
    "three markets": "Stretched short in Gamma (2.5 percentile) and Alpha, funds are stretched long in Beta (93.5 percentile).",
    "both ranks, each after its side": "Funds are stretched long in Beta (93.5 percentile) and stretched short in Alpha (5.5 percentile).",
    "a plain word that is the other rank's": "Funds are stretched short Alpha (5.5 percentile), a low, and long Beta (93.5 percentile).",
    "'long' that is no side": "Funds are stretched short in Alpha for a long time, at the 5.5 percentile.",
    "two ranks and no side: not judged, as before": "Alpha is at the 5.5 percentile, which is low, and Beta at the 93.5 percentile.",
    "the tester's: each rank before its side": "Alpha (5.5 percentile) is stretched short and Beta (93.5 percentile) is stretched long.",
    "the tester's: a rank of a thing with no side": "Funds are stretched short in Alpha (5.5 percentile), while stocks stand at the 93.5 percentile.",
    "the tester's: the other rank after 'and'": "Funds are stretched long in Beta (93.5 percentile), and Alpha sits at the 5.5 percentile.",
    "a rank before a side that a comma parts from it": "Beta is at the 93.5 percentile, stretched short Alpha aside, and funds are stretched long there.",
    "another rank between the side and the rank": "Funds are stretched short in Alpha (5.5 percentile), Beta at the 93.5 percentile.",
    "a joining word between the rank and a side after it": "Beta is at the 93.5 percentile while funds are stretched short in Alpha and stretched long elsewhere.",
    "the tester's: a side before, across a comma, is not the nearer rank's": "The 5.5 percentile in Alpha is stretched short, the 93.5 percentile in Beta is stretched long.",
    "the tester's: 'why' between the rank and a side after it": "Stocks at the 93.5 percentile explain why funds are stretched short in Alpha (5.5 percentile).",
    "the tester's: a number between the rank and a side after it": "Beta (93.5 percentile) tops Alpha's 5.5 percentile stretched short position.",
    "the tester's: 'with' between a side and two ranks": "Funds are stretched long in Beta with Alpha at the 5.5 percentile and Gamma at the 2.5 percentile.",
    "'and short' that is no side": "Supply fell and short covering lifted Beta to the 93.5 percentile.",
}
checks.append(("a rank is held to the side of 'stretched' named last before it where that side is surely its own: 'stretched short in Alpha and "
               "stretched long in Beta (93.5 percentile)' passes, in either order, with the side after 'and', with three markets and with both "
               "ranks; a rank that stands before its side, or is of a thing with no side, is judged as before (the tester's three)",
               all(_made27(lambda s=s: _rk47(s)) == [] for s in _side47.values()), str({k: _made27(lambda s=s: _rk47(s)) for k, s in _side47.items() if _made27(lambda s=s: _rk47(s)) != []})))
_sidex47 = {
    "the sides turned round": "Funds are stretched long in Alpha and stretched short in Beta (93.5 percentile).",
    "one side, wrong, high rank": "Funds are stretched short in Beta, at the 93.5 percentile.",
    "one side, wrong, low rank": "Funds are stretched long in Alpha, at the 5.5 percentile.",
    "each rank before the wrong side": "Alpha (5.5 percentile) is stretched long and Beta (93.5 percentile) is stretched short.",
    "the rank before its wrong side": "The 93.5 percentile shows funds stretched short in Beta, unlike the stretched long Alpha.",
    "the second rank at the wrong side, after 'and'": "Funds are stretched short Alpha (5.5 percentile) and short Beta (93.5 percentile).",
    "one side in the sentence, not surely the rank's, and wrong (as before)": "Beta is at the 93.5 percentile, and there funds are stretched short.",
    "the same for a low rank": "Alpha is at the 5.5 percentile, and there funds are stretched long.",
    "the rank after the other side": "Funds are stretched long in Beta and stretched short in Alpha (93.5 percentile).",
    "the low rank after the other side": "Funds are stretched short in Alpha and stretched long in Beta (5.5 percentile).",
    "a plain high beside stretched short": "Positioning in Alpha is high and stretched short, at the 5.5 percentile.",
    "a plain low beside stretched long": "Positioning in Beta is low and stretched long, at the 93.5 percentile.",
    "two ranks, each at the wrong side": "Funds are stretched long Alpha (5.5 percentile) and short Beta (93.5 percentile).",
}
checks.append(("... and a rank after the wrong side is refused: the sides turned round, the rank moved behind the other side, a plain word against the "
               "side, and two ranks each at the wrong side (which passed before: two ranks in one sentence were not judged)",
               all(_made27(lambda s=s: _rk47(s)) for s in _sidex47.values()), str([k for k, s in _sidex47.items() if not _made27(lambda s=s: _rk47(s))])))
# (b) the figure's own noun
_cr47 = _Reading(key="crude_with_reserve:28", title="t", period=_D46, units="Thousand Barrels", series_ids=["X.W", "Y.W"],
                 values={"commercial": 426000.0, "commercial_before": 420000.0, "commercial_change": 6000.0, "reserve": 255000.0,
                         "reserve_before": 270000.0, "reserve_change": -15000.0, "together": 681000.0, "together_before": 690000.0,
                         "together_change": -9000.0})
_cr47.value_units = {k: "Thousand Barrels" for k in _cr47.values}   # so that the changes are read in million barrels too
_ow47 = lambda s: [p for p in _prose_b.direction_problems(DeskAnswer(summary=s, facts=[], readings=[_cr47])) if "described as" in p or "which way" in p]  # noqa: E731
_own47 = {
    "a span between": "The reserve draw is masking a 6.00 million barrel four-week rise in commercial crude.",
    "no span, thousand barrels": "The reserve's draw hides a 6,000 thousand barrel build in commercial crude.",
    "a fall's noun after a rise's verb": "Commercial crude rose while the reserve saw a 15.00 million barrel draw.",
    "a span in digits": "Commercial crude's build hides a 15.00 million barrel 4-week decline in the reserve.",
    "a word for the span": "Behind the draw stands a 6.00 million barrel net increase in commercial crude.",
    "the thing between the unit and the noun": "The reserve draw masks a 6.00 million barrel crude build.",
    "the reserve by its short name": "Commercial crude rose while the government took a 15.00 million barrel SPR draw.",
    "two words for the thing": "Commercial crude rose while the government took a 15.00 million barrel strategic reserve draw.",
    "the verb before, a comma after": "Commercial crude rose 6.00 million barrels, draw or no draw in the reserve.",
    "verb and noun agree": "Commercial crude rose by 6.00 million barrels and the reserve fell by 15.00 million barrels.",
}
checks.append(("the noun right after a figure, its unit and a span is the figure's own word: 'the reserve draw is masking a 6.00 million barrel four-week "
               "rise in commercial crude' passes; not past a comma",
               all(_made27(lambda s=s: _ow47(s)) == [] for s in _own47.values()), str({k: _made27(lambda s=s: _ow47(s)) for k, s in _own47.items() if _made27(lambda s=s: _ow47(s)) != []})))
_ownx47 = {
    "the wrong noun after a word that fits (passed before)": "The reserve build is masking a 6.00 million barrel four-week fall in commercial crude.",
    "the wrong noun, no span (passed before)": "The reserve rose while commercial crude shows a 6.00 million barrel draw.",
    "the wrong noun for the fall": "Commercial crude rose while the reserve saw a 15.00 million barrel rise.",
    "the right verb before and the wrong noun after": "Commercial crude rose by a 6.00 million barrel drop.",
    "the wrong noun after the thing (passed before)": "The reserve build masks a 6.00 million barrel crude draw.",
    "no noun of its own: the word before is still read": "The draw in the reserve stands beside 6.00 million barrels in commercial crude.",
}
checks.append(("... and a wrong noun there is the wrong word, whatever stands before the figure (two of these passed before); without a noun of its own "
               "the words before are read as before",
               all(_made27(lambda s=s: _ow47(s)) for s in _ownx47.values()), str([k for k, s in _ownx47.items() if not _made27(lambda s=s: _ow47(s))])))
_tk47 = lambda s: [("num", m.group().rstrip(",")) if m.lastgroup == "num" else ("word", m.group().lower()) for m in _prose_b._TOKEN.finditer(s)]  # noqa: E731
checks.append(("the own noun: found after the unit and a span, a rise or a fall; none where other words stand there or a comma stands between",
               _made27(lambda: _prose_b._own_noun(_tk47("a 6.00 million barrel four-week rise in crude"), 1)) is True
               and _made27(lambda: _prose_b._own_noun(_tk47("a 15.00 million barrel 4-week decline"), 1)) is False
               and _made27(lambda: _prose_b._own_noun(_tk47("a 6.00 million barrels in commercial crude rise"), 1)) is None
               and _made27(lambda: _prose_b._own_noun(_tk47("rose 6.00 million barrels, draw or no draw"), 1, {4})) is None
               and _made27(lambda: _prose_b._own_noun(_tk47("rose 6.00"), 1)) is None, ""))
# (c) "N of the last M"
_pl47 = _prose_b.Pool()
_pl47.text("Follows Brent: on 4 of the last 5 days on which both curves have every month (the latest 2026-11-20), each month of this curve "
           "settled at one and the same difference to the Brent future of that month.")
_nm47 = lambda s: _prose_b.text_problems(s, _pl47)  # noqa: E731
_of47 = ("The curve has mostly moved with Brent, on 4 of the last 5 days where both curves had every month.",
         "Follows Brent: on 4 of the last 5 days on which both curves have every month.", "It tracked Brent on 4 of the past 5 days.")
checks.append(("'on 4 of the last 5 days' passes where a returned text writes those two numbers so: the reading's own sentence",
               all(_made27(lambda s=s: _nm47(s)) == [] for s in _of47), str({s: _made27(lambda s=s: _nm47(s)) for s in _of47})))
_ofx47 = ("It tracked Brent on 3 of the last 5 days.", "It tracked Brent on 4 of the last 6 days.", "It tracked Brent on 4 of the last 50 days.",
          "The curve fell 4 of the last 5 dollars.", "The front month is 4 above the second month.", "It tracked Brent on 5 of the last 4 days.",
          "It tracked Brent on 4 of the last 5.5 days.", "It moved 4 dollars on each of the last 5 days.", "It tracked Brent on 4 of the last 5 weeks.",
          "M1 fell on 4 of the last 5 days.", "Brent rose. M1 fell on 4 of the last 5 days.")
_pn47 = _prose_b.Pool()
_pn47.text("The condition held on 4 of the last 5 days.")
checks.append(("a pair whose own sentence names nothing is held to no name",
               _made27(lambda: _prose_b.text_problems("It held on 4 of the last 5 days.", _pn47)) == []
               and bool(_made27(lambda: _prose_b.text_problems("It held on 3 of the last 5 days.", _pn47))), ""))
checks.append(("... and not with another number in either place, another noun after the second, the two the other way round, the first number alone, "
               "or in a sentence without the name the text's own sentence holds (the count is of days it followed Brent)",
               all(_made27(lambda s=s: _nm47(s)) for s in _ofx47), str([s for s in _ofx47 if not _made27(lambda s=s: _nm47(s))])))
checks.append(("nothing in section 47 raised an error where a reading or an answer was expected", not _raised27[_raised_before47:], str(_raised27[_raised_before47:])))

# ---- 48. A span of years that is no line, and small things from the tester's review (ideas 576 and 575; 2 Jan 2027) --
# (a) "US refinery utilisation at 97.3 percent, the top of its 10-year range" was sent back in a release gate: the 10
#     was taken for the refinery rule's line of 10.
# (b) A bracket between a side of "stretched" and the rank after it parted the two; the watch's own names have one
#     ("RBOB gasoline (NYMEX)"), so the rank took the side after it.
# (c) "fell by a 6.00 million barrel build" passed.  (d) "4 out of the last 5 days"; "13- and 52-week changes".
_raised_before48 = len(_raised27)
_rf48 = _Reading(key="evidence:crude_tightness", title="t", period=_D46, units="as each line", series_ids=["PET.WPULEUS3.W"],
                 values={"metric.refinery_util_pctl": 100.0, "refinery_strong.threshold": 90.0, "refinery_weak.threshold": 10.0,
                         "metric.refinery_util": 97.3})
_ln48 = lambda s: _prose_b._season_line_problems(DeskAnswer(summary=s, facts=[], readings=[_rf48]), s)  # noqa: E731
_span48 = ("Refining demand is tight, with US refinery utilisation at 97.3 percent, the top of its 10-year range.",
           "US refinery utilisation is 97.3 percent, the highest for the week in 10 years.",
           "US refinery utilisation at 97.3 percent is the highest of the 10 prior years for this week.",
           "US refinery utilisation at 97.3 percent is the highest of the 10 previous years.",
           # (the tester's two: the short form of the year, and a week)
           "US refinery utilisation at 97.3 percent is above the 10-yr average.", "US refinery utilisation at 97.3 percent is a 10-week high.",
           "Refinery utilisation is 97.3 percent, above the server's line of 90, a percentile of the same week in the ten prior years.")
checks.append(("a number with a length of time after it is not the refinery rule's line: 'the top of its 10-year range', 'in 10 years', 'the 10 prior years'",
               all(_made27(lambda s=s: _ln48(s)) == [] for s in _span48), str({s: _made27(lambda s=s: _ln48(s)) for s in _span48 if _made27(lambda s=s: _ln48(s)) != []})))
_line48 = ("Refinery utilisation is 97.3 percent, above the line of 90.", "Refinery utilisation is 97.3 percent, well above 90 percent.",
           # the tester's: a line, then a time of the sentence's own
           "US refinery utilisation at 97.3 percent was far above the line of 10 last week.",
           "US refinery utilisation at 97.3 percent stood above the line of 90 last month.",
           "Refinery utilisation at 97.3 percent is above 90 last year.",
           "Refinery utilisation at 97.3 percent stayed above the line of 90 days after the storm.",
           "Refinery utilisation of 97.3 percent is above the 10 line.", "Refinery utilisation is 97.3 percent against a threshold of 10 percent.")
checks.append(("... and a line beside the level with no word for what it is a line of is still sent back, also with a time of the sentence's own "
               "after it ('the line of 10 last week') and right after 'line of' ('the line of 90 days after the storm')",
               all(_made27(lambda s=s: _ln48(s)) for s in _line48), str([s for s in _line48 if not _made27(lambda s=s: _ln48(s))])))
_br48 = {
    "each rank in brackets after a name in brackets": "Next to stretched long Beta (X) (93.5 percentile) stands a stretched short Alpha (X) (5.5 percentile).",
    "the tester's: a rank in brackets, then the other side": "Next to stretched long Beta (93.5 percentile) stands a stretched short Alpha (5.5 percentile).",
    "a name in brackets between the side and the rank": "Funds stretched long in Beta (X) at the 93.5 percentile dwarf the stretched short Alpha (X) position.",
    "the tester's: a bracket still open at the rank": "Funds are stretched short in Alpha (Beta at the 93.5 percentile is stretched long).",
    "the side before the rank, across a comma, with the other side after it": "Funds are stretched long in Beta, at the 93.5 percentile, and stretched short in Alpha.",
    "the tester's: the side before the rank comes first": "Funds stretched long in Beta at the 93.5 percentile dwarf the stretched short Alpha position.",
}
checks.append(("a bracket does not part a side of 'stretched' from the rank after it, and the side before a rank is tried before the side after it",
               all(_made27(lambda s=s: _rk47(s)) == [] for s in _br48.values()), str({k: _made27(lambda s=s: _rk47(s)) for k, s in _br48.items() if _made27(lambda s=s: _rk47(s)) != []})))
_brx48 = {
    "each rank in brackets, the sides turned round": "Next to stretched short Beta (X) (93.5 percentile) stands a stretched long Alpha (X) (5.5 percentile).",
    "a name in brackets, the sides turned round": "Funds stretched short in Beta (X) at the 93.5 percentile dwarf the stretched long Alpha (X) position.",
    "a bracket still open at the rank, the side in it wrong": "Funds are stretched long in Gamma (Beta at the 93.5 percentile is stretched short).",
    "the side before the rank, across a comma, and wrong": "Funds are stretched short in Beta, at the 93.5 percentile, and stretched long in Alpha.",
    "no brackets, the sides turned round": "Funds stretched short in Beta at the 93.5 percentile dwarf the stretched long Alpha position.",
}
checks.append(("... and the same sentences with the sides turned round are refused (the second passed on the code before)",
               all(_made27(lambda s=s: _rk47(s)) for s in _brx48.values()), str([k for k, s in _brx48.items() if not _made27(lambda s=s: _rk47(s))])))
checks.append(("the verb that governs a figure with 'by' against the figure's own noun is refused: 'fell by a 6.00 million barrel build'; where the two "
               "agree the sentence passes",
               all(_made27(lambda s=s: _ow47(s)) for s in ("Commercial crude fell by a 6.00 million barrel build.", "The reserve rose by a 15.00 million barrel draw.",
                                                           "Commercial crude fell by about a 6.00 million barrel build."))
               and all(_made27(lambda s=s: _ow47(s)) == [] for s in ("Commercial crude rose by a 6.00 million barrel build.",
                                                                     "The reserve fell by a 15.00 million barrel draw.",
                                                                     # (the tester's: a verb another thing does to it)
                                                                     "The total's decline was reduced by a 6.00 million barrel crude build.",
                                                                     # (another thing's word right before the figure, with no "by")
                                                                     "Against the reserve's draw a 6.00 million barrel build in commercial crude stands out.",
                                                                     "With the reserve lower a 6.00 million barrel build in commercial crude stands out.")), ""))
checks.append(("the verb before a figure: found across 'by' and a small word, not without 'by'",
               _made27(lambda: _prose_b._own_verb(_tk47("crude fell by a 6.00 million"), 4, {"fell", "rose"})) == "fell"
               and _made27(lambda: _prose_b._own_verb(_tk47("crude rose by 6.00 million"), 3, {"fell", "rose"})) == "rose"
               and _made27(lambda: _prose_b._own_verb(_tk47("the draw masks a 6.00 million"), 4, {"draw"})) is None
               and _made27(lambda: _prose_b._own_verb(_tk47("6.00 million"), 0, {"fell"})) is None, ""))
checks.append(("'4 out of the last 5 days' is the pair too, held to the same things",
               _made27(lambda: _nm47("It tracked Brent on 4 out of the last 5 days.")) == []
               and bool(_made27(lambda: _nm47("It tracked Brent on 5 out of the last 4 days.")))
               and bool(_made27(lambda: _nm47("M1 fell on 4 out of the last 5 days."))), ""))
_hy48 = ("On 13- and 52-week changes stocks are down.", "Stocks are lower on 13- and 52-week comparisons.", "Stocks are down on a 13- or 52-week view.")
_hyx48 = ("A price of 13- and 52 dollars was seen.", "Brent could fall to 13- and 52-week lows later.", "Stocks fell 13- and 52-fold.",
          "Stocks are lower than 13- and 52-fold.", "Brent was 13 and 52-week lows followed.", "Stocks lost more than 13 and 52-week cover shrank.",
          "Stocks made a 13 and 52 weeks.")
checks.append(("'13- and 52-week changes': two spans joined to their noun by a hyphen; not with another noun, and not after a word no span follows",
               all(_made27(lambda s=s: _nm46(s)) == [] for s in _hy48) and all("13" in (_made27(lambda s=s: _nm46(s)) or []) for s in _hyx48),
               str({s: _made27(lambda s=s: _nm46(s)) for s in _hy48 + _hyx48})))
checks.append(("nothing in section 48 raised an error where a reading or an answer was expected", not _raised27[_raised_before48:], str(_raised27[_raised_before48:])))

wrong = 0
for what, ok, detail in checks:
    wrong += not ok
    print(("ok    " if ok else "WRONG ") + what + ("" if ok else f": {detail}"))
print(f"{len(checks) - wrong} of {len(checks)} as expected")
sys.exit(1 if wrong else 0)
