"""Leads control (exploration, branch `leads`): the `deeper` part of an answer (es_agent/leads.py, playbooks.py).
Free: no model, no data.

    python leads_controls.py

Each playbook: an answer citing a triggering reading yields leads whose tools exist on the EnergyScope MCP server
(or say plainly they do not) and whose arguments name series of that reading; an answer citing nothing yields None;
`for_your_agent` holds every lead's call. The Brent-WTI case is the real answer saved on 25 Nov 2026.
"""

from __future__ import annotations

import json
import sys

from es_agent.leads import call_text, continuous, deeper
from es_agent.playbooks import MCP_TOOLS, PLAYBOOKS

FAILS: list[str] = []


def check(ok: bool, what: str, detail: str = "") -> None:
    print(("ok    " if ok else "FAIL  ") + what + ("" if ok or not detail else f": {detail[:300]}"))
    if not ok:
        FAILS.append(what)


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)


def audit(name: str, d: dict | None, reading: dict) -> None:
    check(d is not None, f"{name}: a playbook matches")
    if not d:
        return
    check(d["leads"] != [], f"{name}: has leads")
    ids = set(reading["series_ids"]) | {continuous(i) for i in reading["series_ids"]}
    if reading["key"].startswith("record:"):   # the one series a lead may add: the second price its table gives
        from es_agent.playbooks import RECORD_OTHER_TARGET
        ids.add(RECORD_OTHER_TARGET.get(reading["key"].split(":", 1)[1], ""))
    for ld in d["leads"]:
        check(ld["tool"] in MCP_TOOLS, f"{name}: tool {ld['tool']} exists (every lead runs today)")
        bad = set(ld["args"]) - MCP_TOOLS.get(ld["tool"], set())
        check(not bad, f"{name}: {ld['tool']} args are real", str(bad))
        named = [s for s in strings(ld["args"]) if "." in s and not s[:4].isdigit() and not s.startswith("<")]
        check(all(s in ids for s in named), f"{name}: step {ld['step']} {ld['tool']} names only series of the reading (or a record's second price)",
              str([s for s in named if s not in ids]))
        check(not any("{" in s for s in strings(ld)), f"{name}: step {ld['step']} has no unfilled slot")
        check(call_text(ld) in d["for_your_agent"], f"{name}: for_your_agent holds step {ld['step']}'s call")
    check(d["for_your_agent"].startswith("Needs the EnergyScope data tools (MCP server energyscope-mcp 2.16.1 or later). A free key: https://energyscope.io/signup\n"),
          f"{name}: for_your_agent starts with the key line")
    check("proposed" not in d["for_your_agent"] and all(x["tool"] + "(" not in d["for_your_agent"] for x in d["planned"]),
          f"{name}: planned tools are not shown as calls")
    check(all(x["tool"] not in MCP_TOOLS for x in d["planned"]), f"{name}: planned tools are ones the server lacks")
    check(all(m in d["for_your_agent"] for m in d["must_say"]), f"{name}: for_your_agent holds the must-say lines")
    check({x["step"] for x in d["done"]} | {x["step"] for x in d["left"]} == set(next(p for p in PLAYBOOKS if p["id"] == d["playbook"]["id"])["steps"]),
          f"{name}: done and left cover every step")


def reading(key, ids, period="2026-11-20"):
    return {"key": key, "series_ids": ids, "period": period, "hypothetical": False, "values": {}}


ANSWERS = {
    "two-measures-disagree": {"summary": "s", "caveats": [], "cites": ["fspread:brent_wti"],
                              "readings": [reading("fspread:brent_wti", ["ICE.BRENT.2027-01.D", "NYMEX.WTI.2027-01.D", "PET.RBRTE.D", "PET.RWTC.D"])]},
    "high-or-low-for-the-season": {"summary": "s", "caveats": [], "cites": ["seasonal:PET.WCESTUS1.W:5"],
                                   "readings": [reading("seasonal:PET.WCESTUS1.W:5", ["PET.WCESTUS1.W"])]},
    "what-changed-this-week": {"summary": "s", "caveats": [], "cites": ["surprises:week"],
                               "readings": [reading("surprises:week", ["PET.RWTC.D", "PET.WCESTUS1.W", "PET.RBRTE.D"])]},
    # a signals reading as engine._signals builds it: every metric, and a threshold for each signal that fired
    "what-the-signals-say": {"summary": "s", "caveats": [], "cites": ["signals:live"],
                             "readings": [dict(reading("signals:live", ["PET.WDISTUS1.W", "PET.WPULEUS3.W"]),
                                               values={"metric.distillate_seasonal_pctl": 0.0, "metric.refinery_util": 96.9,
                                                       "metric.cushing_z": -0.53, "signals_evaluated": 42.0, "active_count": 2.0,
                                                       "distillate_undersupplied.threshold": 20.0, "refinery_strong.threshold": 92.0,
                                                       "contradictions_not_evaluated": 7.0})]},
}
for pb in PLAYBOOKS:
    a = ANSWERS[pb["id"]]
    d = deeper(a, "a question")
    audit(pb["id"], d, a["readings"][0])
    check(d is not None and d["playbook"]["id"] == pb["id"], f"{pb['id']}: the right playbook")
    check(deeper(a, "a question") == d, f"{pb['id']}: deterministic")

check(deeper({"summary": "s", "cites": [], "readings": []}) is None, "no reading cited: None")
check(deeper({"summary": "s", "cites": ["curve:brent"], "readings": [reading("curve:brent", ["ICE.BRENT.M1.D"])]}) is None,
      "a reading no playbook wants: None")
check(deeper({"summary": "s", "cites": ["fspread:brent_wti"], "readings": [dict(reading("fspread:brent_wti", ["A.B"]), hypothetical=True)]}) is None,
      "a hypothetical reading does not trigger")

real = json.load(open("fixtures/brent_wti_answer.json", encoding="utf8"))
d = deeper(real, "Why do the two Brent-WTI spreads disagree?")
audit("brent-wti", d, real["readings"][0])
check(d is not None and [x["step"] for x in d["done"]] == [1, 2] and [x["step"] for x in d["left"]] == [3, 4, 5, 6],
      "brent-wti: steps 1-2 done, 3-6 left")
check(d is not None and {ld["args"].get("series_b") for ld in d["leads"] if ld["tool"] == "spread"} == {"NYMEX.WTI.FRONT.D", "ICE.BRENT.M1.D"},
      "brent-wti: each spot price against its own future (continuous series)")
check(d is not None and not any("2027" in json.dumps(ld["args"]) for ld in d["leads"] if ld["tool"] == "spread"),
      "brent-wti: history leads never name a dated contract")
check(d is not None and d["planned"] == [] and {ld["tool"] for ld in d["leads"]} == {"spread", "gap_breakpoints", "jumps", "get_data"}, "brent-wti: no planned tools, the two new tools are real leads")
check(d is not None and any("2027-01" in json.dumps(ld["args"]) for ld in d["leads"] if ld["tool"] == "get_data"),
      "brent-wti: the short-window lead keeps the dated contracts")
for dated, cont in [("ICE.BRENT.2027-01.D", "ICE.BRENT.M1.D"), ("NYMEX.WTI.2027-01.D", "NYMEX.WTI.FRONT.D"),
                    ("GME.OMAN.2027-01.D", "GME.OMAN.M1.D"), ("PET.RWTC.D", "PET.RWTC.D"), ("ICE.BRENT.M1.D", "ICE.BRENT.M1.D")]:
    check(continuous(dated) == cont, f"continuous({dated}) = {cont}")
check(d is not None and sorted((ld["args"]["series_id"], ld["args"].get("series_b") or "") for ld in d["leads"] if ld["tool"] == "jumps") == [("PET.RBRTE.D", ""), ("PET.RBRTE.D", "ICE.BRENT.M1.D"), ("PET.RWTC.D", ""), ("PET.RWTC.D", "NYMEX.WTI.FRONT.D")], "brent-wti: jumps on each spot series and on each spot-against-front gap")
check([x["tool"] for x in deeper(ANSWERS["what-changed-this-week"])["planned"]] == ["consensus_expectations"], "what-changed: consensus_expectations stays planned")
# --- adversary round (26 Nov 2026): no pair of different commodities or units, honest label, short histories
from es_agent.playbooks import OWN_FUTURE, SHORT_HISTORY  # noqa: E402

PAIR_TOOLS = ("spread", "gap_breakpoints")


def pair_leads(d):
    """(a, b) of every lead that pairs two series: spread, gap_breakpoints, and jumps with a series_b."""
    out = []
    for ld in d["leads"]:
        a = ld["args"]
        if ld["tool"] in PAIR_TOOLS:
            out.append((a["series_a"], a["series_b"]))
        elif ld["tool"] == "jumps" and a.get("series_b"):
            out.append((a["series_id"], a["series_b"]))
    return out


def same_commodity(a, b):
    return a in OWN_FUTURE and OWN_FUTURE[a]["future"] == b


CRACK = ["PET.RWTC.D", "PET.EER_EPMRU_PF4_RGC_DPG.D", "PET.EER_EPD2F_PF4_Y35NY_DPG.D"]
dc = deeper({"summary": "s", "cites": ["crack:3-2-1"], "readings": [reading("crack:3-2-1", CRACK)]}, "q")
check(dc is not None and pair_leads(dc) == [], "crack: no lead pairs two series")
check(dc is not None and any(ld["tool"] == "crack_spread" and ld["args"]["crude"] == CRACK[0] and ld["args"]["gasoline"] == CRACK[1]
                             and ld["args"]["distillate"] == CRACK[2] and ld["args"]["ratio"] == "3-2-1" for ld in dc["leads"]),
      "crack: a crack_spread lead with the reading's own three series")
check(dc is not None and dc["done"] == [], "crack: no step is claimed done")
FC = ["NYMEX.WTI.2026-12.D", "NYMEX.RBOB.2026-12.D", "NYMEX.HO.2026-12.D"]
df = deeper({"summary": "s", "cites": ["fcrack:3-2-1"], "readings": [reading("fcrack:3-2-1", FC)]}, "q")
check(df is not None and pair_leads(df) == [] and all(ld["tool"] != "jumps" for ld in df["leads"]),
      "fcrack: no pair, gap or jumps lead (a continuous front is never paired with a dated contract)")
check(df is not None and df["done"] == [], "fcrack: no step is claimed done")

golden = json.load(open("results/golden.json", encoding="utf8"))
n_leads = n_pairs = 0
for qid, ans in golden.items():
    d = deeper(ans, "q")
    if not d:
        continue
    n_leads += len(d["leads"])
    for a, b in pair_leads(d):
        n_pairs += 1
        check(same_commodity(a, b), f"golden {qid}: pair lead {a} / {b} is a spot and its own future")
check(True, f"golden: deeper() ran over {len(golden)} answers, {n_leads} leads, {n_pairs} pair leads, every one same commodity and unit")

ok_ans = {"summary": "s", "caveats": [], "cites": ["seasonal:PET.WCESTUS1.W:5"], "checked": True, "degraded": False,
          "readings": [reading("seasonal:PET.WCESTUS1.W:5", ["PET.WCESTUS1.W"])]}
check("(checked by code against the data)" in deeper(ok_ans, "q")["for_your_agent"], "label: checked and not degraded says checked")
bad = deeper({**ok_ans, "checked": False, "check_problems": ["a number did not match"]}, "q")["for_your_agent"]
check("checked by code" not in bad and "NOT fully checked: a number did not match" in bad, "label: a failed check says so")
deg = deeper({**ok_ans, "degraded": True, "degraded_reason": "no summary passed the checks"}, "q")["for_your_agent"]
check("checked by code" not in deg and "NOT fully checked: no summary passed the checks" in deg, "label: a degraded answer says why")
check("checked by code" not in deeper({k: v for k, v in ok_ans.items() if k != "checked"}, "q")["for_your_agent"],
      "label: an answer that does not say it was checked is not called checked")
src = open("serve.py", encoding="utf8").read()
# (this line looked for the exact text of the call and stopped the whole control with an error when the call changed
# on 22 Dec 2026; the control was in neither the free gate nor CI, so nobody saw it until the tester ran it)
check("d = deeper(" in src and src.index("d = deeper(") > src.index("degraded_reason=degraded"), "serve: deeper is built after checked and degraded are set")
check("d = deeper(dict(out, degraded_reason=public_reason(degraded)) if degraded else out, question)" in src,
      "serve: the text for a visitor's agent is given the fixed public reason, never the raw error")

bw = {"summary": "s", "caveats": [], "cites": ["percentile:SHIP.BWET.D:5"], "checked": True,
      "readings": [reading("percentile:SHIP.BWET.D:5", ["SHIP.BWET.D"])]}
db = deeper(bw, "q")
check("SHIP.BWET.D" in SHORT_HISTORY and all(ld["tool"] != "seasonal" for ld in db["leads"]), "short history: no seasonal lead for SHIP.BWET.D")
pc = {**ok_ans, "cites": ["percentile:PET.WCESTUS1.W:5"], "readings": [reading("percentile:PET.WCESTUS1.W:5", ["PET.WCESTUS1.W"])]}
check(any(ld["tool"] == "seasonal" for ld in deeper(pc, "q")["leads"]), "long history: a seasonal lead for a weekly stock series")
check(all("holiday shifts the comparison" not in n["text"] for p in PLAYBOOKS for n in p["notes"]), "the ISO-week note no longer says a holiday shifts the week")

# --- signals and the tightness scorecard (18 Dec 2026): the reading's own metrics, a record only where one exists
from es_agent.leads import firing  # noqa: E402
from es_agent.playbooks import BACKTESTABLE, LINE_SIGNALS  # noqa: E402


def by_tool(d, tool):
    return [ld for ld in d["leads"] if ld["tool"] == tool]


sg = deeper(ANSWERS["what-the-signals-say"], "q")
sg_reading = ANSWERS["what-the-signals-say"]["readings"][0]
check(firing(sg_reading) == ["distillate_undersupplied", "refinery_strong"], "signals: the firing signals are the ones with a threshold")
check(sg is not None and [x["step"] for x in sg["done"]] == [1] and [x["step"] for x in sg["left"]] == [2, 3, 4, 5, 6],
      "signals: step 1 done, 2-6 left")
check(sg is not None and not any("target" in ld["args"] for ld in by_tool(sg, "signal_backtest")),
      "signals: the second-price call is for a record answer only")
check(sg is not None and [ld["args"] for ld in by_tool(sg, "signal_backtest")] == [{"signal": "distillate_undersupplied"}],
      "signals: a record call for the firing signal that has a record, none for refinery_strong")
check(sg is not None and [ld["args"] for ld in by_tool(sg, "derived_signals")]
      == [{"metrics": {"distillate_seasonal_pctl": 0.0, "refinery_util": 96.9, "cushing_z": -0.53}}],
      "signals: derived_signals gets the reading's own metrics, and nothing that is not a metric")
check(sg is not None and by_tool(sg, "report") == [], "signals: no lead rebuilds the metrics through the report tool")
check(sg is not None and sg["planned"] == [], "signals: nothing planned once step 1 is done")

# a scorecard: thresholds of BOTH sides of every line are among its values, so only the verdicts say what fired
EV = {"metric.m1_m12": -11.71, "steep_backwardation.threshold": -10.0, "steep_contango.threshold": 5.0, "brent_curve_verdict": 1.0,
      "metric.crude_seasonal_pctl": 40.0, "crude_undersupplied.threshold": 20.0, "crude_oversupplied.threshold": 80.0, "us_stocks_verdict": 0.0,
      "metric.cushing_z": -2.4, "cushing_tight.threshold": -2.0, "cushing_full.threshold": 2.0, "cushing_stocks_verdict": 1.0,
      "metric.refinery_util": 96.9, "refinery_strong.threshold": 92.0, "refinery_weak.threshold": 85.0, "refinery_utilisation_verdict": 1.0,
      "metric.crack_321_z": -0.53, "crack_extreme.threshold": 3.0, "crack_verdict": 0.0,
      "metric.wti_mm_pctl": 3.1, "wti_specs_extended.threshold": 90.0, "wti_specs_short.threshold": 10.0, "fund_positioning_verdict": -1.0,
      "wti_curve_verdict": 1.0, "us_stocks_4w_verdict": -1.0, "groups_tight": 2.0}
ev_reading = dict(reading("evidence:crude_tightness", ["ICE.BRENT.M1.D", "PET.WCESTUS1.W"]), values=EV)
ev_answer = {"summary": "s", "caveats": [], "cites": ["evidence:crude_tightness"], "readings": [ev_reading]}
ev = deeper(ev_answer, "q")
audit("scorecard", ev, ev_reading)
check(firing(ev_reading) == ["steep_backwardation", "cushing_tight", "refinery_strong", "wti_specs_short"],
      "scorecard: what fired is read from the lines' verdicts, tight or loose side, never from the thresholds")
check(ev is not None and ev["playbook"]["id"] == "what-the-signals-say" and [x["step"] for x in ev["done"]] == [3],
      "scorecard: the signals playbook, step 3 done")
check(ev is not None and [ld["args"] for ld in by_tool(ev, "signal_backtest")] == [{"signal": "cushing_tight"}],
      "scorecard: a record call for cushing_tight only")
check(ev is not None and [(ld.get("covers"), sorted(ld["args"]["metrics"])) for ld in by_tool(ev, "derived_signals")]
      == [([1, 2], ["crack_321_z", "crude_seasonal_pctl", "cushing_z", "m1_m12", "refinery_util", "wti_mm_pctl"])],
      "scorecard: derived_signals covers steps 1-2 with the six metrics the scorecard read")
check(ev is not None and [x["tool"] for x in ev["planned"]] == ["live_snapshot"], "scorecard: the live snapshot tool stays planned")
quiet = dict(ev_reading, values={**EV, "cushing_stocks_verdict": 0.0})
dq = deeper({**ev_answer, "readings": [quiet]}, "q")
check(dq is not None and by_tool(dq, "signal_backtest") == [] and len(by_tool(dq, "derived_signals")) == 1,
      "scorecard: no firing signal with a record means no record call, and the metrics call stays")
bare = deeper({**ev_answer, "readings": [dict(ev_reading, values={"groups_tight": 2.0})]}, "q")
check(bare is not None and bare["leads"] == [], "scorecard: a reading with no metric gets no call")
check(all(sig in BACKTESTABLE for p in [sg, ev] if p for ld in by_tool(p, "signal_backtest") for sig in [ld["args"]["signal"]]),
      "every record call names a signal the server keeps a record for")
try:
    from es_agent.readings import SERVER_LINES
    check({name: (tight, loose) for name, _, _, tight, loose, _ in SERVER_LINES} == LINE_SIGNALS,
          "LINE_SIGNALS is readings.SERVER_LINES (line -> tight signal, loose signal)")
except ImportError as e:  # the data layer's packages are missing: say so, do not pass silently
    check(False, "LINE_SIGNALS against readings.SERVER_LINES", f"could not import es_agent.readings: {e}")
# a record: the answer is the record (step 4) for one condition and one price; the handover is the same episodes
# on a second price, and nothing else (there is no metric to hand over, and no record call for a step already done)
from es_agent.playbooks import RECORD_OTHER_TARGET  # noqa: E402
rec_reading = reading("record:distillate_undersupplied", ["PET.WDISTUS1.W", "PET.RWTC.D"])
rec_answer = {"summary": "s", "caveats": [], "cites": ["record:distillate_undersupplied"], "readings": [rec_reading]}
rec = deeper(rec_answer, "q")
audit("record", rec, rec_reading)
check(rec is not None and rec["playbook"]["id"] == "what-the-signals-say" and [x["step"] for x in rec["done"]] == [4]
      and [x["step"] for x in rec["left"]] == [1, 2, 3, 5, 6], "record: the signals playbook, step 4 done")
check(rec is not None and [(ld["tool"], ld["step"], ld["args"]) for ld in rec["leads"]]
      == [("signal_backtest", 6, {"signal": "distillate_undersupplied", "target": "PET.EER_EPD2F_PF4_Y35NY_DPG.D"})],
      "record: one call, the same episodes on the product's own price")
check(rec is not None and "PET.EER_EPD2F_PF4_Y35NY_DPG.D" in rec["leads"][0]["why"], "record: the call says which price")
check(set(RECORD_OTHER_TARGET) <= set(BACKTESTABLE), "every record with a second price is a signal the server keeps a record for")
try:
    from es_agent import backtest, record as record_module
    check(set(record_module.SIGNALS) == set(RECORD_OTHER_TARGET), "RECORD_OTHER_TARGET names every record the agent offers")
    check(all(RECORD_OTHER_TARGET[s] != backtest.SIGNALS[s]["target"] and RECORD_OTHER_TARGET[s] != backtest.SIGNALS[s].get("series")
              for s in RECORD_OTHER_TARGET),
          "the second price is never the price the record already measured, nor the stock or freight series the rule is on")
    check(all(RECORD_OTHER_TARGET[s] in record_module._legs(s) for s in RECORD_OTHER_TARGET if "crack" in backtest.SIGNALS[s]),
          "for a crack (measured on itself) the second price is one of its own legs: the crude or the product")
    check(set(record_module.SIGNALS) | {"cushing_tight"} == set(BACKTESTABLE) == set(backtest.SIGNALS),
          "the agent offers every record the MCP tool has except cushing_tight")
except ImportError as e:
    check(False, "the record module against the playbook tables", f"could not import: {e}")
unknown = deeper({**rec_answer, "cites": ["record:no_such_signal"],
                  "readings": [reading("record:no_such_signal", ["PET.RWTC.D"])]}, "q")
check(unknown is not None and unknown["leads"] == [], "record: a condition with no second price gets no call")

for qid, want in (("crude_tight", "evidence"), ("regime_signals", "signals")):
    g = deeper(golden[qid], "q")
    check(g is not None and g["playbook"]["id"] == "what-the-signals-say" and g["reading"].split(":")[0] == want,
          f"golden {qid}: the signals playbook, from its {want} reading")
    check(g is not None and len(by_tool(g, "derived_signals")) == 1 and by_tool(g, "derived_signals")[0]["args"]["metrics"],
          f"golden {qid}: one derived_signals call with metrics")
    if g:
        audit(f"golden {qid}", g, next(r for r in golden[qid]["readings"] if r["key"] == g["reading"]))

if d and "--show" in sys.argv:
    print(json.dumps(d, indent=1)); print(d["for_your_agent"])
if "--show-signals" in sys.argv:
    for qid in ("crude_tight", "regime_signals"):
        print("\n" + "=" * 20, qid); print(deeper(golden[qid], "q")["for_your_agent"])

print(f"\n{len(FAILS)} failures" if FAILS else "\nall ok")
sys.exit(1 if FAILS else 0)
