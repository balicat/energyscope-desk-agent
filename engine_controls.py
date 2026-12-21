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
named = busy.context.split("Also firing: ", 1)[1].split(".", 1)[0].split(", ")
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
               len(_own) == 7 and not _refused, "; ".join(_refused)[:600]))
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
_want = ("These series do not end on the same day, so the server compared them only up to 2026-12-11: CFTC.WTI.MM_Net "
         "has later values, to 2026-12-16, which are not in this comparison. For the latest change of such a series ask "
         "for it with series of its own days.")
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
               len(_src.DATASETS) == 27 and all(k in _src.DATASETS for k in ("PET", "NG", "CFTC", "ICE_COT", "AGSI", "INTL", "IEA", "OPEC", "PET_IMPORTS")),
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
               _qr.context == "From 2021Q4 to 2026Q4. The low was in 2024Q3." and _qr.note == "Quarterly series: the latest period is 2026Q4. first value 2021Q4"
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
            "X.MON.M": ("M", [(_dt.date(2026, 5, 1), 1.0)])}

    def meta(self, sid):
        return _Hit(series_id=sid, name=sid, units="u", frequency=self.rows[sid][0]) if sid in self.rows else None

    def history(self, sid, start=None):
        return [(d, v) for d, v in self.rows[sid][1] if start is None or d >= start]


_was = clock.today
clock.today = lambda: _dt.date(2026, 12, 21)
try:
    _s_cur, _s_old, _s_mon = (_rd.stale_inputs(_Lake(), [s]) for s in ("X.CUR.Q", "X.OLD.Q", "X.MON.M"))
finally:
    clock.today = _was
checks.append(("a quarter's age counts from its last day: 2026Q2 read on 21 Dec is not flagged (174 days; from its first day, 264)", _s_cur == "", _s_cur))
checks.append(("an older quarter is flagged by its name and the days since it ended",
               _s_old == "Not current as of 2026-12-21: X.OLD.Q ends with 2025Q4 (that quarter ended 355 days ago).", _s_old))
checks.append(("a monthly series is flagged as before, by its date",
               _s_mon == "Not current as of 2026-12-21: X.MON.M ends on 2026-05-01 (234 days ago).", _s_mon))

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

wrong = 0
for what, ok, detail in checks:
    wrong += not ok
    print(("ok    " if ok else "WRONG ") + what + ("" if ok else f": {detail}"))
print(f"{len(checks) - wrong} of {len(checks)} as expected")
sys.exit(1 if wrong else 0)
