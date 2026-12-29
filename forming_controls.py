"""Control for the reading of what is forming (engine.forming, the tool get_forming): what it must say, what it must
not say, and what the checks must catch in a sentence written over it.

    python forming_controls.py        # exit 1 if any expectation fails

No model, no server. The server's answers are frozen: its signal outlook and its catalogue as they stood on
25 Dec 2026 (fixtures/outlook_2026-12-25.json, fixtures/schema_2026-12-25.json: GET /workspace/signal_outlook with
include_slow=1, and the derived_signals action with schema true). Every expected figure below was read off the
outlook file by hand, not taken from the code.
"""
import copy
import json
import os
import re
import sys

os.environ.setdefault("LIBRARIAN_TODAY", "2026-12-25")

from es_agent import engine, metrics, prose, sources  # noqa: E402
from es_agent.models import DeskAnswer  # noqa: E402
from es_agent.sources import FixtureSource, ServerError  # noqa: E402
from es_agent.verify import verify  # noqa: E402

with open("fixtures/outlook_2026-12-25.json", encoding="utf-8") as f:
    OUTLOOK = json.load(f)
with open("fixtures/schema_2026-12-25.json", encoding="utf-8") as f:
    SCHEMA = json.load(f)


class Frozen:
    """The frozen series (their names and units) with the server's outlook and catalogue of 25 Dec 2026."""

    def __init__(self, outlook=None, schema=SCHEMA):
        self.inner = FixtureSource("fixtures/series.json")
        self.doc = copy.deepcopy(OUTLOOK if outlook is None else outlook)
        self.schema = schema

    def outlook(self):
        return sources.outlook_of(self.doc)

    def action(self, name, request):
        if name == "derived_signals" and request == {"schema": True}:
            if self.schema is None:
                raise ServerError("the catalogue cannot be read")
            return self.schema
        return self.inner.action(name, request)

    def __getattr__(self, name):
        return getattr(self.inner, name)


source = Frozen()
checks = []


def check(what, ok, detail=""):
    checks.append((what, bool(ok), str(detail)[:300]))


def answer_of(readings, summary="The tables show it."):
    return DeskAnswer(facts=[], readings=list(readings), cites=[r.key for r in readings], summary=summary)


def wrong(text, *readings):
    """What the validator's own two checks object to in a sentence over these readings."""
    a = answer_of(readings, text)
    return metrics.untraceable_numbers(a) + metrics.direction_problems(a)


def numbers_in(text):
    """Every number a text shows, dates taken out: (the number, how many decimals it is written with)."""
    text = re.sub(r"\d{4}-\d{2}-\d{2}", " ", text)
    text = re.sub(r"[A-Za-z_]+[A-Za-z0-9_.]*\d[A-Za-z0-9_.]*", " ", text)          # names: PET.WGTSTUS1.W, 20th
    return [(float(m.replace(",", "")), len(m.split(".")[1]) if "." in m else 0) for m in re.findall(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?", text)]


def every_number_is_a_value(reading):
    """A server reading's text gives no number of its own: each one must be a value of the reading, rounded as shown."""
    missing = [n for n, dp in numbers_in(reading.context)
               if not any(abs(round(v, dp) - n) < 10 ** -(dp + 1) or abs(round(abs(v), dp) - abs(n)) < 10 ** -(dp + 1) for v in reading.values.values())]
    return missing


# ---- 1. the patterns: counts, the condition in the way, the record ------------------------------------------------
P = engine.forming(source)
v = P.values
check("1 the reading is the server's, with its request, and is rebuilt by asking again",
      P.key == "forming:patterns" and P.request == {"tool": "forming", "action": "signal_outlook", "body": {"view": "patterns"}}
      and str(P.period) == "2026-12-25", (P.key, P.request, P.period))
check("1 the states are counted as the server gives them: 2 firing, 0 forming, 3 one short, 5 not checked, 8 off, 18 in all",
      (v["firing_count"], v["forming_count"], v["one_short_count"], v["incomplete_count"], v["off_count"], v["patterns_total"]) == (2, 0, 3, 5, 8, 18),
      {k: x for k, x in v.items() if k.endswith(("_count", "_total")) and "." not in k})
check("1 its first sentence says them in words",
      P.context.startswith("Of the server's 18 patterns: 2 firing, 0 forming, 3 one condition short, 5 could not be checked, 8 off; 13 could "
                           "be checked. Firing: forced_storage_build, regime_curve_destruction.") and v["checked_count"] == 13, P.context[:200])
G = "high_runs_low_gasoline.gasoline_undersupplied."
R = "high_runs_low_gasoline."
check("1 gasoline stocks, the condition in the way of high runs with low gasoline: level, line, gap, typical move",
      (v[G + "current"], v[G + "line"], v[G + "gap"], v[G + "gap_in_typical_moves"], v[G + "typical_move"]) == (227221.0, 222659.0, 4562.0, 1.084, 4206.8),
      {k: x for k, x in v.items() if k.startswith(G)})
check("1 a record's counts are plain counts, with no unit of a stock or a price",
      P.value_units[R + "after_forming_week.fired_count"] == "1" and P.value_units[R + "after_forming_week.weeks_count"] == "1"
      and R + "after_forming_week.pct" not in P.value_units, {k: u for k, u in P.value_units.items() if "after_" in k})
check("1 each in thousand barrels, the series' own unit; the distance has none",
      all(P.value_units[G + k] == "Thousand Barrels" for k in ("current", "line", "gap", "typical_move"))
      and P.value_units[G + "gap_in_typical_moves"] == "1", {k: u for k, u in P.value_units.items() if k.startswith(G)})
check("1 written out with its date, and not called forming (1.084 moves is more than one)",
      "One condition short: high_runs_low_gasoline (refinery_strong holds). In the way: gasoline_undersupplied does not hold: its series "
      "PET.WGTSTUS1.W stood at 227,221 on 2026-12-18, this week's line is 222,659 (the lowest of the same week in the 5 prior years), the gap is "
      "4,562 (Thousand Barrels), which is 1.084 typical weekly moves (one typical move: 4,206.8)." in P.context and "FORMING" not in P.context
      and v[G + "prior_years"] == 5, P.context[150:600])
# which of the prior years' values a line is: the cases the server's own rule names (flight workspace_routes._outlook_seasonal_line),
# and the two this reading was checked against on the live server on 25 Dec 2026 (gasoline: 222,659 the lowest and 228,489 the highest of
# 2021 to 2025; crude: 416,779 the lowest)
check("1 the word for a line follows the rule's own numbers: the lowest, the highest, or neither",
      [engine._line_is(*x) for x in (("<", 20, 5), ("<", 10, 10), (">", 90, 5), (">", 80, 5), (">=", 99, 5), ("<", 50, 5), (">", 50, 10),
                                     ("<", 20, None), ("~", 20, 5), ("<", 20, 1))]
      == ["the lowest", "the lowest", "the highest", "the highest", "the highest", "", "", "", "", ""])
check("1 its record: 27 of 83 weeks (32.5%) after a forming week, 15 of 395 (3.8%) after a week one short, and they are apart",
      (v[R + "after_forming_week.fired_count"], v[R + "after_forming_week.weeks_count"], v[R + "after_forming_week.pct"],
       v[R + "after_one_short_week.fired_count"], v[R + "after_one_short_week.weeks_count"], v[R + "after_one_short_week.pct"]) == (27, 83, 32.5, 15, 395, 3.8)
      and "Its record to 2026-12-11: after a week with that condition within one typical weekly move the pattern fired within four weeks "
          "in 27 of 83 weeks (32.5%); after a week with it further off, in 15 of 395 weeks (3.8%). This week it is further off than one "
          "typical move: the second rate is this week's. The two rates are apart beyond their bounds." in P.context)
C = "cold_snap_low_distillate."
check("1 the cold snap with low distillate: 9 of 54 (16.7%) against 7 of 73 (9.6%), and the text says they are NOT apart",
      (v[C + "after_forming_week.fired_count"], v[C + "after_forming_week.weeks_count"], v[C + "after_forming_week.pct"],
       v[C + "after_one_short_week.fired_count"], v[C + "after_one_short_week.weeks_count"], v[C + "after_one_short_week.pct"]) == (9, 54, 16.7, 7, 73, 9.6)
      and "in 9 of 54 weeks (16.7%); after a week with it further off, in 7 of 73 weeks (9.6%). This week it is further off than one typical "
          "move: the second rate is this week's. The two rates are NOT apart beyond their bounds: by its record a near miss of this pattern "
          "has told nothing." in P.context)
check("1 its gap is the measure's own (a z-score: no unit), 4.188602 from the line, 2.482 typical moves",
      (v[C + "heating_oil_cold_snap.gap"], v[C + "heating_oil_cold_snap.gap_in_typical_moves"]) == (4.188602, 2.482)
      and P.value_units[C + "heating_oil_cold_snap.gap"] == "1", {k: x for k, x in v.items() if k.startswith(C + "heating")})
F = "supply_shock_signature.freight_extreme."
check("1 freight, with no counted history: the gap and no distance, said in fixed words; no record",
      v[F + "gap"] == 0.587014 and F + "gap_in_typical_moves" not in v
      and "freight_extreme does not hold: its measure is 0.587014 from its line (it reads 2.413 on 2026-12-24); the history of this rule "
          "has not been counted, so there is no typical weekly move to measure the gap in. It has no record with this condition in the way." in P.context)
# every pattern one condition short by its name in one sentence that stays, nearest first (idea 505, 29 Dec 2026); the
# details after it in the same order
SHORT1 = "One condition short, nearest first: high_runs_low_gasoline, cold_snap_low_distillate, supply_shock_signature."
check("1 the nearest in typical moves comes first, one with no distance last",
      SHORT1 in P.context and (lambda d: d.index("high_runs_low_gasoline") < d.index("cold_snap_low_distillate (") < d.index("supply_shock_signature"))(
          P.context.split(SHORT1, 1)[-1]), P.context[:400])
check("1 the five that could not be checked, by the condition without a value, and that this is not quiet",
      "Could not be checked: arb_shut_but_eu_drawing, us_comfortable_eu_tight, global_stocks_tight (eu_oil_stocks_tight has no value); "
      "eu_comfortable_us_tight (eu_oil_stocks_comfortable has no value); rotterdam_squeeze (nl_stocks_tight has no value): the condition's "
      "series is yearly, and a comparison with the same week of earlier years needs weekly or monthly data. A pattern that could not be "
      "checked is not quiet. " + engine.SLOW_MEASURES in P.context and P.context.count("Could not be checked:") == 1)
check("1 and it says that the signals reading, which leaves the yearly European measures out, can count more as not tested",
      "the signals reading does not, so it can count more patterns as not tested than are counted here" in engine.SLOW_MEASURES)
check("1 the server's raw reasons are not in the text", not re.search(r"Seasonal context|no record:|the metric has no value", P.context), P.context)
check("1 the eight that are off, and the three closing lines whole",
      "Off (more than one condition missing): refiner_margin_trap, diesel_clean_long, gasoline_overhang, freight_locked_arb, "
      "crude_build_products_at_lows, fundamental_rally, flow_freight_divergence, opec_revision_vs_price." in P.context
      and P.context.endswith(" ".join((engine.FORMING_IS, engine.THIS_WEEKS_LINE, engine.NOT_FORECASTS))), P.context[-400:])
check("1 the text fits its bound and is not cut", len(P.context) <= engine.FORMING_MAX_CONTEXT and not P.context.endswith("..."), len(P.context))
check("1 every number of the text is a value of the reading", every_number_is_a_value(P) == [], every_number_is_a_value(P))
check("1 the thresholds of the conditions in the way are values, with their measure's unit",
      (v["gasoline_undersupplied.threshold"], v["heating_oil_cold_snap.threshold"], v["freight_extreme.threshold"]) == (20, 2, 3)
      and P.value_units["gasoline_undersupplied.threshold"] == "percent" and P.value_units["heating_oil_cold_snap.threshold"] == "1")
check("1 the note gives each condition named in the catalogue's own words",
      " The conditions named, in the catalogue's own words: gasoline_undersupplied: Gasoline stocks < 20th seasonal percentile; "
      "heating_oil_cold_snap: " in P.note, P.note[:200])
NARRATIVE = {c["name"]: c["narrative"] for c in SCHEMA["contradictions"]}
check("1 and each pattern it writes out or says fires, in the catalogue's own sentence, the firing ones first",
      P.note.startswith("The patterns named, in the catalogue's own words: forced_storage_build: Cushing stocks building fast while the curve "
                        "pays not to store: barrels going into storage against the curve. | regime_curve_destruction: The 12-month curve is in "
                        "steep backwardation by both measures, more than $10 a barrel and more than 15% of the front price. | "
                        "high_runs_low_gasoline: Refinery utilisation above 92% while gasoline stocks are below their range for the season: "
                        "little spare refining capacity beside low gasoline stocks. | cold_snap_low_distillate: ")
      and "refiner_margin_trap:" not in P.note, P.note[:260])
check("1 a pattern's sentence is its first one only: how often it has been true is no value of this reading and is not in the note",
      "True in about" in NARRATIVE["high_runs_low_gasoline"] and "True in about" not in P.note and "episodes" not in P.note
      and "Not tested here" not in P.note, P.note)
check("1 the numbers such a sentence quotes are values: the thresholds of every condition of a pattern the note describes",
      v["refinery_strong.threshold"] == 92 and P.value_units["refinery_strong.threshold"] == "percent"
      and wrong("Refinery utilisation is above 92% while gasoline stocks are 4,562 thousand barrels above the line.", P) == []
      and wrong("The curve is backwardated by more than 15% of the front price.", P) == [],
      ({k: x for k, x in v.items() if k.endswith((".threshold", ".low", ".high"))},
       wrong("Refinery utilisation is above 92% while gasoline stocks are 4,562 thousand barrels above the line.", P),
       wrong("The curve is backwardated by more than 15% of the front price.", P)))
check("1 the series behind every condition that has a value are the reading's (crude, gasoline and distillate stocks among them)",
      {"PET.WCESTUS1.W", "PET.WGTSTUS1.W", "PET.WDISTUS1.W"} <= set(P.series_ids) and len(P.series_ids) > 20, len(P.series_ids))
check("1 the reader's table has every pattern with its state",
      P.table[0] == ["Pattern", "State", "In the way", "Gap to its line", "In typical weekly moves"] and len(P.table) == 19
      and ["high_runs_low_gasoline", "one condition short", "gasoline_undersupplied", "4,562", "1.084"] in P.table
      and ["supply_shock_signature", "one condition short", "freight_extreme", "0.587014", "not given"] in P.table
      and ["forced_storage_build", "firing", "", "", ""] in P.table
      and ["rotterdam_squeeze", "could not be checked", "nl_stocks_tight (no value)", "", ""] in P.table, P.table[:4])

# ---- 2. the independent check ------------------------------------------------------------------------------------------
check("2 the independent check passes the reading as it is", verify(answer_of([P]), source) == [], verify(answer_of([P]), source))
planted = [("a gap a thousand wider", P.model_copy(update={"values": dict(v, **{G + "gap": 5562.0})})),
           ("a state word changed in the text", P.model_copy(update={"context": P.context.replace("One condition short: high_runs", "FORMING: high_runs", 1)})),
           ("a row of the table changed", P.model_copy(update={"table": [P.table[0]] + [["forced_storage_build", "off", "", "", ""]] + P.table[2:]})),
           ("the day before", P.model_copy(update={"period": P.period.replace(day=24)}))]
missed = [name for name, r in planted if not any("differs from source" in x for x in verify(answer_of([r]), source))]
check("2 a planted value, state word, table row or day is found by it: 4 of 4", not missed, missed)

# ---- 3. the states follow the server's answer ----------------------------------------------------------------------------
doc = copy.deepcopy(OUTLOOK)
doc["contradictions"]["high_runs_low_gasoline"]["state"] = "forming"
doc["contradictions"]["high_runs_low_gasoline"]["in_the_way"][0].update(distance=0.9, margin=3786.0)
doc["signals"]["gasoline_undersupplied"].update(distance=0.9, margin=3786.0, current=226445.0)
Fm = engine.forming(Frozen(doc))
check("3 a pattern the server calls forming is written FORMING, first, and counted",
      Fm.values["forming_count"] == 1 and Fm.values["one_short_count"] == 2
      and ("8 off; 13 could be checked. Firing: forced_storage_build, regime_curve_destruction. Forming: high_runs_low_gasoline. "
           "One condition short, nearest first: cold_snap_low_distillate, supply_shock_signature. "
           "FORMING: high_runs_low_gasoline (refinery_strong holds).") in Fm.context
      and ["high_runs_low_gasoline", "forming", "gasoline_undersupplied", "3,786", "0.9"] in Fm.table, Fm.context[:330])
check("3 and its text says that the first rate, of weeks within one typical move, is this week's",
      "in 15 of 395 weeks (3.8%). This week it is within one typical move: the first rate is this week's. The two rates are apart" in Fm.context)
# a condition the pattern EXCLUDES, in the way because it holds (the tester's review of the first form)
doc = copy.deepcopy(OUTLOOK)
doc["signals"]["diesel_crack_extreme"].update(active=True)
doc["signals"]["distillate_oversupplied"] = {"key": "distillate_seasonal_pctl", "op": ">", "threshold": 90, "as_of": "2026-12-18", "active": True,
                                             "value": 100.0, "rule_is_counted": True, "line": 122428.0, "current": 124428.0,
                                             "series_id": "PET.WDISTUS1.W", "prior_years": 5, "margin_in": "series", "beyond": 2000.0}
doc["contradictions"]["diesel_clean_long"] = {"requires": ["diesel_crack_extreme"], "excludes": ["distillate_oversupplied"], "state": "one_short",
                                              "in_the_way": [{"leg": "distillate_oversupplied", "role": "excluded", "margin_in": "series",
                                                              "beyond": 2000.0, "as_of": "2026-12-18"}]}
Ex = engine.forming(Frozen(doc))
check("3 a pattern one short because a condition it EXCLUDES holds: said that way round, with how far past its line it is",
      "One condition short: diesel_clean_long (diesel_crack_extreme holds). In the way: distillate_oversupplied holds, and the pattern needs it "
      "NOT to hold: it is past its line by 2,000 (Thousand Barrels) (as of 2026-12-18). It has no record with this condition in the way." in Ex.context
      and "distillate_oversupplied does not hold" not in Ex.context
      and Ex.values["diesel_clean_long.distillate_oversupplied.past_its_line_by"] == 2000.0
      and Ex.value_units["diesel_clean_long.distillate_oversupplied.past_its_line_by"] == "Thousand Barrels"
      and "diesel_clean_long.distillate_oversupplied.gap" not in Ex.values
      and ["diesel_clean_long", "one condition short", "distillate_oversupplied (holds; the pattern needs it not to)", "past its line by 2,000", "not given"] in Ex.table
      and every_number_is_a_value(Ex) == [], [row for row in Ex.table if row[0] == "diesel_clean_long"])
doc = copy.deepcopy(OUTLOOK)
doc["contradictions"]["high_runs_low_gasoline"]["in_the_way"][0]["no_distance"] = "the rule of gasoline_undersupplied has changed since the table was counted"
doc["signals"]["gasoline_undersupplied"]["no_distance"] = doc["contradictions"]["high_runs_low_gasoline"]["in_the_way"][0]["no_distance"]
for k in ("distance", "typical_move"):
    doc["contradictions"]["high_runs_low_gasoline"]["in_the_way"][0].pop(k)
    doc["signals"]["gasoline_undersupplied"].pop(k)
Ch = engine.forming(Frozen(doc))
check("3 a rule changed since its record was counted: said so in fixed words, not as the generic reason",
      "the gap is 4,562 (Thousand Barrels); its record is not in use (the rule has changed since it was counted, or the count is too old)." in Ch.context,
      Ch.context[300:560])
doc = copy.deepcopy(OUTLOOK)
for name in ("high_runs_low_gasoline", "cold_snap_low_distillate", "supply_shock_signature"):
    doc["contradictions"][name] = {"requires": doc["contradictions"][name]["requires"], "excludes": [], "state": "off",
                                   "in_the_way": [{"leg": x, "role": "required"} for x in doc["contradictions"][name]["requires"]]}
Nn = engine.forming(Frozen(doc))
check("3 with nothing forming and nothing one short the text says so",
      "Nothing is forming and no pattern is one condition short." in Nn.context and Nn.values["one_short_count"] == 0 and Nn.values["off_count"] == 11
      and not any(k.count(".") >= 2 for k in Nn.values), Nn.context[:300])      # no gap and no record: only counts and thresholds
doc = copy.deepcopy(OUTLOOK)
doc["signals"]["gasoline_undersupplied"]["no_distance"] = ("switched off: the same-week average of PET.WGTSTUS1.W is 1.9, under the 30 the "
                                                           "measure needs (out of season), so it reads 0 and the rule cannot fire")
for k in ("distance", "typical_move"):
    doc["signals"]["gasoline_undersupplied"].pop(k)
    doc["contradictions"]["high_runs_low_gasoline"]["in_the_way"][0].pop(k)
doc["contradictions"]["high_runs_low_gasoline"]["in_the_way"][0]["no_distance"] = doc["signals"]["gasoline_undersupplied"]["no_distance"]
Sw = engine.forming(Frozen(doc))
check("3 a reason of the server's that holds figures is said in fixed words: neither 1.9 nor 30 reaches the text",
      "its measure is switched off for now (out of season, or its own gate is closed), so it has no gap to climb" in Sw.context
      and "1.9" not in Sw.context and "under the 30" not in Sw.context and every_number_is_a_value(Sw) == [], every_number_is_a_value(Sw))
doc = copy.deepcopy(OUTLOOK)
template = doc["contradictions"]["high_runs_low_gasoline"]
for i in range(12):
    doc["contradictions"][f"made_up_pattern_{chr(97 + i)}"] = copy.deepcopy(template)
Many = engine.forming(Frozen(doc))
left = re.search(r"Not written out here: ([^.]*)\.", Many.context)
left_names = left[1].split(", ") if left else []
check("3 fifteen patterns one short: the text stays within its bound, the closing lines stay, the rest are named",
      len(Many.context) <= engine.FORMING_MAX_CONTEXT and Many.context.endswith(engine.NOT_FORECASTS) and len(left_names) >= 8
      and Many.values["one_short_count"] == 15, (len(Many.context), left_names))
check("3 a pattern that is not written out gives no value: a figure the text does not show is not handed to the model",
      left_names and not any(k.startswith(n + ".") for n in left_names for k in Many.values) and every_number_is_a_value(Many) == [],
      [k for n in left_names for k in Many.values if k.startswith(n + ".")][:4])
short_line = re.search(r"One condition short, nearest first: ([^.]*)\.", Many.context)
short_names = short_line[1].split(", ") if short_line else []
check("3 every pattern one condition short is named as such, those not written out too: fifteen counted, fifteen named (idea 505)",
      len(short_names) == 15 == Many.values["one_short_count"] and set(left_names) <= set(short_names)
      and len(Many.context) <= engine.FORMING_MAX_CONTEXT, (len(short_names), left_names[:3]))

# ---- 4. what cannot be read ---------------------------------------------------------------------------------------------
try:
    engine.forming(FixtureSource("fixtures/series.json") if not FixtureSource("fixtures/series.json")._outlook else Frozen({"ok": False}))
    check("4 without an outlook the reading is refused", False, "not refused")
except ServerError as e:
    check("4 without an outlook the reading is refused, in words the model can act on", "signal outlook" in str(e), e)
try:
    Frozen({"ok": True, "contradictions": {}, "signals": {}}).outlook()
    check("4 an empty outlook is refused", False, "not refused")
except ServerError as e:
    check("4 an empty outlook is refused", "empty" in str(e), e)
Bare = engine.forming(Frozen(schema=None))
check("4 with the catalogue unreadable the reading still stands: names alone, no note, the series' unit still known",
      Bare.note == "" and not any(k.endswith(".threshold") for k in Bare.values) and Bare.values[G + "gap"] == 4562.0
      and Bare.value_units[G + "gap"] == "Thousand Barrels" and C + "heating_oil_cold_snap.gap" not in Bare.value_units
      and "PET.WGTSTUS1.W" in Bare.series_ids, (Bare.note, sorted(Bare.series_ids)[:5]))

# ---- 5. the single conditions -------------------------------------------------------------------------------------------------
Cn = engine.forming(source, "conditions")
c = Cn.values
check("5 the counts: 67 conditions, 18 hold, 5 that do not hold are within one typical move, for 3 the record separates",
      (c["conditions_total"], c["holding_count"], c["within_one_move_count"], c["close_count"], c["with_a_distance_count"]) == (67, 18, 5, 3, 29)
      and Cn.context.startswith("Of the server's 67 conditions 18 hold now. 5 that do not hold are within one typical weekly move of their "
                                "line; for 3 of them the record tells such weeks from others."), Cn.context[:220])
check("5 crude stocks: 423,309 against a line of 416,779, a gap of 6,530, 0.776 moves; 97 of 189 (51.3%) against 60 of 1547 (3.9%)",
      (c["crude_undersupplied.current"], c["crude_undersupplied.line"], c["crude_undersupplied.gap"], c["crude_undersupplied.gap_in_typical_moves"],
       c["crude_undersupplied.after_close_week.fired_count"], c["crude_undersupplied.after_close_week.weeks_count"], c["crude_undersupplied.after_close_week.pct"],
       c["crude_undersupplied.after_far_week.fired_count"], c["crude_undersupplied.after_far_week.weeks_count"], c["crude_undersupplied.after_far_week.pct"])
      == (423309, 416779, 6530, 0.776, 97, 189, 51.3, 60, 1547, 3.9))
order = [Cn.context.index(n + " does not hold") for n in ("gasoline_oversupplied", "crude_undersupplied", "weather_mild_winter", "crude_building", "crude_build_above_usual")]
check("5 the three whose record separates come first, then the two whose record does not, and those two say so",
      order == sorted(order) and Cn.context.count("The two rates are apart beyond their bounds.") == 3
      and Cn.context.count("The two rates are NOT apart beyond their bounds: by its record being close has told nothing.") == 2, order)
check("5 every number of its text is a value, it fits its bound, and it is the server's reading",
      every_number_is_a_value(Cn) == [] and len(Cn.context) <= engine.FORMING_MAX_CONTEXT and Cn.key == "forming:conditions"
      and Cn.request["body"] == {"view": "conditions"} and Cn.table == [], (every_number_is_a_value(Cn), len(Cn.context)))
check("5 the conditions view closes with the line on this week's line and the line that these are no forecasts",
      Cn.context.endswith(" ".join((engine.THIS_WEEKS_LINE, engine.NOT_FORECASTS))), Cn.context[-300:])
check("5 a condition 0.776 moves off is told the first rate is this week's",
      "after a week further off, in 60 of 1547 weeks (3.9%). This week it is within one typical move: the first rate is this week's." in Cn.context)
Gs = engine.forming(source, "conditions", "Gasoline")
g = Gs.values
names = re.findall(r"(gasoline_\w+) does not hold", Gs.context)
check("5 about gasoline: five conditions, the nearest to its line first",
      Gs.key == "forming:conditions:gasoline" and g["matched_count"] == 5 and Gs.request["body"] == {"view": "conditions", "about": "gasoline"}
      and names == ["gasoline_oversupplied", "gasoline_undersupplied", "gasoline_supplied_weak", "gasoline_cover_thin", "gasoline_crack_extreme"]
      and (g["gasoline_undersupplied.gap"], g["gasoline_undersupplied.gap_in_typical_moves"]) == (4562, 1.084)
      and (g["gasoline_undersupplied.after_close_week.fired_count"], g["gasoline_undersupplied.after_close_week.weeks_count"],
           g["gasoline_undersupplied.after_close_week.pct"]) == (82, 197, 41.6), (Gs.key, names))
check("5 about gasoline: the head says how many matched, the record gives its span, a condition 1.084 moves off is told the second rate is this week's, and the two closing lines stand",
      Gs.context.startswith("5 of the server's 67 conditions are about 'gasoline'. gasoline_oversupplied does not hold")
      and "gasoline_oversupplied does not hold: its series PET.WGTSTUS1.W stood at 227,221 on 2026-12-18, this week's line is 228,489 (the "
          "highest of the same week in the 5 prior years), the gap is 1,268" in Gs.context
      and "gasoline_undersupplied does not hold: its series PET.WGTSTUS1.W stood at 227,221 on 2026-12-18, this week's line is 222,659 (the lowest "
          "of the same week in the 5 prior years), the gap is "
          "4,562 (Thousand Barrels), which is 1.084 typical weekly moves (one typical move: 4,206.8). Its record from 1993-12-31 to 2026-12-11: after "
          "a week within one typical weekly move of its line it started firing within four weeks in 82 of 197 weeks (41.6%); after a week further "
          "off, in 66 of 1198 weeks (5.5%). This week it is further off than one typical move: the second rate is this week's." in Gs.context
      and Gs.context.endswith(" ".join((engine.THIS_WEEKS_LINE, engine.NOT_FORECASTS))), Gs.context[:200])
Cr = engine.forming(source, "conditions", "crude")
written = re.findall(r"(\w+) (?:does not hold|holds now|has no value)", Cr.context)
later = re.search(r"Also about it, not written out: ([^.]*)\.", Cr.context)
short = re.search(r"Not written out here: ([^.]*)\.", Cr.context)
named_all = written + (short[1].split(", ") if short else []) + (later[1].split(", ") if later else [])
check("5 about crude: twelve conditions; six are taken, and every one of the twelve is written out or named",
      Cr.values["matched_count"] == 12 and Cr.context.startswith("12 of the server's 67 conditions are about 'crude'; the 6 nearest to their line that do not hold come first.")
      and later and len(later[1].split(", ")) == 6 and len(named_all) == 12 == len(set(named_all)), (len(named_all), named_all))
Ga = engine.forming(source, "conditions", "gas")
check("5 about gas: whole words, so the two conditions on EU gas storage and no gasoline",
      Ga.values["matched_count"] == 2 and re.findall(r"(\w+) does not hold", Ga.context) == ["eu_gas_stocks_comfortable", "eu_gas_stocks_tight"]
      and "gasoline" not in Ga.context, Ga.context[:200])
St = engine.forming(source, "conditions", "gasoline stock")
check("5 stock finds stocks: a word and its plural are one",
      St.values["matched_count"] == 3 and re.findall(r"(\w+) does not hold", St.context)[:2] == ["gasoline_oversupplied", "gasoline_undersupplied"], St.context[:160])
On = engine.forming(source, "conditions", "opec demand downgraded")
check("5 a condition exactly on its line says so, and one condition is 'is about'",
      On.context.startswith("1 of the server's 67 conditions is about 'opec demand downgraded'. opec_demand_downgraded does not hold: its measure is 0 "
                            "from its line (it reads -0.1), exactly on its line; the history of this rule has not been counted"), On.context[:260])
try:
    engine.forming(source, "conditions", "natural gas")
    check("5 two words that no one condition holds are refused", False, "not refused")
except ServerError as e:
    check("5 two words that no one condition holds are refused", "no condition of the catalogue is about 'natural gas'" in str(e), e)
check("5 a question about one subject shows that subject's series only",
      "PET.WGTSTUS1.W" in Gs.series_ids and "PET.WCESTUS1.W" not in Gs.series_ids and len(Gs.series_ids) < 10, Gs.series_ids)
Ds = engine.forming(source, "conditions", "distillate")
check("5 a condition that holds is said to hold, with how far past its line: distillate stocks, 764 thousand barrels",
      "distillate_undersupplied holds now, past its line by 764 (Thousand Barrels) (as of 2026-12-18)." in Ds.context
      and Ds.values["distillate_undersupplied.past_its_line_by"] == 764 and Ds.value_units["distillate_undersupplied.past_its_line_by"] == "Thousand Barrels"
      and every_number_is_a_value(Ds) == [], Ds.context[:400])
said = re.findall(r"(\w+) (does not hold|holds now)", Ds.context)
check("5 about distillate: the two that do not hold come first, the nearer to its line before the other, then the two that hold",
      said == [("distillate_oversupplied", "does not hold"), ("distillate_cover_thin", "does not hold"),
               ("distillate_supplied_weak", "holds now"), ("distillate_undersupplied", "holds now")] and Ds.values["matched_count"] == 4, said)
doc = copy.deepcopy(OUTLOOK)
doc["signals"]["distillate_undersupplied"].update(distance=0.5, typical_move=1500.0)      # it holds: it is not "near its line"
Hd = engine.forming(Frozen(doc), "conditions")
check("5 a condition that holds is not counted among those near their line, whatever distance the server gives beside it",
      Hd.values["within_one_move_count"] == 5 and "distillate_undersupplied" not in Hd.context, Hd.values["within_one_move_count"])
doc = copy.deepcopy(OUTLOOK)
doc["signals"]["gasoline_undersupplied"]["as_of"] = "2027"
doc["contradictions"]["high_runs_low_gasoline"]["in_the_way"][0]["as_of"] = "2027"
Yr = engine.forming(Frozen(doc))
check("5 a period that is a year alone is not written as a date", "stood at 227,221, this week's line" in Yr.context and "2027" not in Yr.context,
      Yr.context[200:420])
Eu = engine.forming(source, "conditions", "eu oil stocks")
check("5 a condition with no value says so in fixed words",
      "eu_oil_stocks_tight has no value: its series is yearly, and a comparison with the same week of earlier years needs weekly or monthly data." in Eu.context,
      Eu.context[:400])
try:
    engine.forming(source, "conditions", "zebra")
    check("5 a word no condition is about is refused with what to try", False, "not refused")
except ServerError as e:
    check("5 a word no condition is about is refused with what to try", "no condition of the catalogue is about 'zebra'" in str(e) and "gasoline" in str(e), e)
check("5 the independent check passes the three conditions readings and finds a planted record",
      verify(answer_of([Cn, Gs, Ds]), source) == []
      and any("differs from source" in x for x in verify(answer_of([Gs.model_copy(update={"values": dict(g, **{"gasoline_undersupplied.after_close_week.pct": 51.6})})]), source)))

# ---- 6. sentences over the reading: what the validator's checks pass and refuse ---------------------------------------------------
TRUE = [
    "2 of the 18 patterns are firing, none is forming and 3 are one condition short; 5 could not be checked.",
    "Gasoline stocks stood at 227,221 thousand barrels on 2026-12-18, 4,562 thousand barrels above this week's line of 222,659, about 1.08 typical weekly moves.",
    "The gap is about 4.56 million barrels.",
    "After a week like that the pattern fired within four weeks in 27 of 83 weeks (32.5%), against 15 of 395 (3.8%).",
    "For the cold snap pattern the rates are 16.7% and 9.6%, which its record does not tell apart.",
    "Gasoline stocks would have to be below the 20th seasonal percentile.",
]
for text in TRUE:
    check(f"6 passes: {text[:70]}", wrong(text, P) == [], wrong(text, P))
FALSE = [
    ("a gap in dollars", "The gap is 4,562 dollars a barrel."),
    ("a rate given the unit of a stock", "Gasoline stocks are 32.5 thousand barrels above the line."),
    ("a count written as a percent", "The pattern fired in 27% of such weeks."),
    ("a count of weeks written as a percent", "It followed in 83% of the weeks."),
    ("a figure no tool returned", "Stocks would have to fall by 5,000 thousand barrels."),
    ("a record's count given the unit of a stock", "Gasoline stocks rose by 27 thousand barrels."),
    ("a record's count given a price", "The gap is worth 83 dollars a barrel."),
    ("a date no tool returned", "The line is for 2026-12-26."),
    ("a month in words", "The record runs to December."),
    ("a gap of a pattern that is not in the reading", "The gap for the refiner margin pattern is 12,400 thousand barrels."),
]
for why, text in FALSE:
    check(f"6 refused ({why}): {text[:60]}", wrong(text, P) != [], "passed")

# ---- 7. the word forming -----------------------------------------------------------------------------------------------------------
NOT_FORMING_TRUE = [
    "Nothing is forming this week; 3 patterns are one condition short.",
    "No pattern is forming. High refinery runs with low gasoline is one condition short: gasoline stocks are 4,562 thousand barrels above the line.",
    "It is not forming: the gap is more than one typical weekly move.",
    "In weeks when that condition was within one typical move the pattern fired in 27 of 83 weeks, which is what forming would mean.",
    "As for what is forming: nothing is, though 3 patterns are one condition short.",
    # the tester's second look: two true sentences the first form of the rule refused
    "Three patterns are one condition short of forming.",
    "The gasoline pattern doesn't meet the server's test for forming.",
    "None of the 18 patterns is forming.",
    "After a forming week the pattern fired within four weeks in 27 of 83 weeks.",
    "Forming means every condition but one holds and the missing one is within one typical weekly move.",
    "A forming pattern is one condition away, and by its record such weeks were followed by firing in 27 of 83 weeks.",
    # after the paid check of 25 Dec 2026: the page's own question speaks of "a forming pattern", and an answer says it of such patterns at large
    "Forming patterns went on to fire within four weeks in 27 of 83 weeks for high runs with low gasoline.",
    "For forming patterns the record is 32.5% and 16.7%.",
    "Once forming, the pattern fired within four weeks in 27 of 83 weeks.",
    "It would be forming if the gap were within one typical weekly move.",
    # the one draft the second paid check sent back, whole: "0 are forming" was taken for a claim
    "A forming pattern is one condition short of firing and within one typical weekly move of its line, and the server's record counts how "
    "often such a week was followed by firing within four weeks. For high_runs_low_gasoline that happened in 27 of 83 weeks (32.5%), and for "
    "cold_snap_low_distillate in 9 of 54 weeks (16.7%). Right now no pattern is forming: 0 are forming, 3 are one condition short, and 2 are firing.",
    "Zero patterns are forming.",
    "How often forming patterns went on to fire: in 27 of 83 weeks.",
    # 26 Dec 2026, the day of the release, on the LIVE service: the three drafts of the page's first question that were
    # sent back, whole, as the question log kept them. Each is true. The count of nought stood more than six words
    # before the word ("server's" counted as two words), and three is the limit of drafts
    "Nothing is forming in the oil market in this snapshot: 0 of the server's patterns is forming, while 2 are firing, "
    "forced_storage_build (Cushing stocks building fast while the curve pays not to store) and regime_curve_destruction (the 12-month "
    "Brent curve in steep backwardation by both measures). Three patterns are one condition short: high_runs_low_gasoline is 4,562 "
    "thousand barrels from its gasoline-stocks line (1.08 typical weekly moves), cold_snap_low_distillate is 2.48 typical weekly "
    "moves from its heating-oil cold-snap line, and supply_shock_signature is 0.587 from its freight line, which has no record to "
    "measure it against.",
    "No pattern is in the FORMING state in this snapshot: 0 of the server's patterns is forming. Two patterns are firing, "
    "forced_storage_build and regime_curve_destruction (the 12-month Brent curve in steep backwardation by both measures). Three "
    "patterns are one condition short: high_runs_low_gasoline is 4,562 thousand barrels from its gasoline-stocks line (1.08 typical "
    "weekly moves), cold_snap_low_distillate is 2.48 typical weekly moves from its heating-oil cold-snap line, and "
    "supply_shock_signature is 0.587 from its freight line, which has no record to measure it against.",
    "Zero of the server's patterns meet its forming test in this snapshot, and no pattern is held back only by a condition that is "
    "close to its line. Two patterns are firing, forced_storage_build and regime_curve_destruction (the 12-month Brent curve in steep "
    "backwardation by both measures). Three patterns are one condition short: high_runs_low_gasoline is 4,562 thousand barrels from "
    "its gasoline-stocks line (1.08 typical weekly moves), cold_snap_low_distillate is 2.48 typical weekly moves from its heating-oil "
    "cold-snap line, and supply_shock_signature is 0.587 from its freight line, which has no record to measure it against.",
    # the same count of nought, however far before the word
    "None of the server's eighteen patterns is currently forming.",
    "There are no patterns among the eighteen the server follows that it calls forming this week.",
    "Not one of the 18 patterns the server follows is in a forming state this week.",
    "0 of 18 patterns meet the forming test.",
    # the draft that passed, the fourth: its first sentence as the live service gave it
    "Nothing is forming in the server's count, which has 0 patterns forming.",
    # a possessive is one word: the denial is the sixth word before, and was the seventh while "server's" counted as two
    "Nothing in the server's count is forming.",
    # T: the tester's true sentences for the mend (its review of 26 Dec 2026, words_n.py)
    "0 of the server's patterns is forming, while 2 are firing.",
    "Zero of the server's patterns meet its forming test in this snapshot.",
    "None of the eighteen patterns the server follows is forming.",
    "Not one of the server's 18 patterns is forming this week.",
    "There are no patterns that the server counts as forming this week.",
    "No pattern in the server's list of eighteen is at present forming.",
    "There's no pattern among the server's eighteen that is forming.",      # "there's" is no possessive
    "No pattern is firing and none is forming.",
    "No pattern is firing or forming.",
    "Nothing in the server\u2019s list is forming.",
    "Of the server's 18 patterns, 0 is forming.",
    "The server's count of forming patterns is 0.",
    "It's not forming.",
    "What's forming? Nothing.",
    # T: "yet", "so" and "however" are adverbs as often as turns; the six words do not stop at them (the tester's second
    # look at the mend, words_n3.py and its older words_f2.py: the first form of the cut refused these)
    "The gasoline pattern is not yet forming, though it is one condition short.",
    "The gasoline pattern is not yet forming.",
    "High runs with low gasoline is one condition short, not yet forming.",
    "No pattern is yet forming.",
    "None of the patterns is yet forming.",
    "Nothing is so far forming.",
    "No pattern so far is forming.",
    "The gasoline pattern has not yet started forming.",
    "None is forming yet.",
    "Not a single pattern is forming yet.",
    "Gasoline is close but not forming.",
    "It's not forming yet.",
    # the turn word itself stays among the six: a supposition straight after "while" is no claim
    "While forming, the pattern fired within four weeks in 27 of 83 weeks.",
    # (two more of the tester's true sentences are refused, as they were at the released head: "No pattern is, so far,
    # forming." and "No pattern, however close, is forming." The commas end the clause before the word. Known, not mended.)
]
for text in NOT_FORMING_TRUE:
    check(f"7 passes over a reading with nothing forming: {text[:60]}", wrong(text, P) == [], wrong(text, P))
# a count of nought at the head of a clause frees the word only while the clause does not turn to something else
for text in ("0 of the server's patterns are firing and 3 are forming.",
             "Zero of the server's patterns fired last week while the gasoline pattern is forming.",
             "No pattern fired because the gasoline pattern is forming.",
             "None of the patterns is off so the gasoline one is forming.",
             "With 0 of its conditions missing the gasoline pattern is forming.",      # a count of nought that is not the clause's head
             "No longer off the gasoline pattern is now forming.",
             # the head's count of nought does not reach past a turn, with no word of another state in the clause
             "None of the patterns has moved and gasoline is forming.",
             "No pattern has changed while gasoline is forming.",
             "No pattern has changed because gasoline is forming.",
             "No pattern has changed so gasoline is forming.",
             "No longer quiet at all this week the gasoline pattern is forming.",    # "no" alone counts nothing of the patterns
             "3 of the server's 18 patterns are forming.",                             # a count that is not nought
             "The server's gasoline pattern is forming."):
    check(f"7 refused, a count of nought that does not reach the word: {text[:60]}", any("forming" in x for x in wrong(text, P)), wrong(text, P))
# T: the tester's false claims for the mend (26 Dec 2026): the clause opens with a count of nought, of ANOTHER state or
# with something left out, and still says that something is forming. The first form of the mend let 13 of these pass.
for text in ("No pattern other than high runs with low gasoline is forming.",
             "No pattern besides the gasoline one is forming this week.",
             "No pattern apart from the gasoline squeeze is forming.",
             "No pattern is firing now that three are forming.",
             "No pattern is firing whilst three are forming.",
             "Zero patterns are firing as three are forming.",
             "0 of the 18 patterns are firing with 3 forming.",
             "No pattern is firing even as the gasoline pattern is forming.",
             "No contradiction is live since the gasoline pattern is forming.",
             "No pattern has fired this week which leaves the gasoline pattern forming.",
             "Not one of the patterns is firing this week as gasoline is forming.",
             "No pattern is firing then the gasoline pattern is forming.",
             "None of the patterns is firing; meanwhile gasoline is forming.",
             "No pattern is firing meanwhile gasoline is forming.",
             "None of the patterns fired, only the gasoline one is forming.",
             "No pattern is firing, only the gasoline one is forming.",
             "There is no pattern firing, the gasoline one is forming.",
             "No pattern is firing yet the gasoline pattern is forming.",
             "None of the patterns is firing but the gasoline pattern is forming.",
             "No pattern is firing and the gasoline pattern is forming.",
             "0 are firing and 3 are forming.",                          # idea 340's sentence: the six words stop at the turn
             "Zero of the patterns are firing, so three are forming.",
             "No new pattern fired, and gasoline is forming.",
             # T: the tester's words_n3.py
             "Nothing is firing but gasoline is forming.",
             "The gasoline pattern is not firing, it is forming.",
             "Crude is not short and gasoline is forming.",
             "Not one is firing and three are forming."):
    check(f"7 refused, T: a count of nought of another state: {text[:60]}", any("forming" in x for x in wrong(text, P)), wrong(text, P))
for text in ("A gasoline squeeze is forming: stocks are 4,562 thousand barrels above the line.",
             "High refinery runs with low gasoline is forming.",
             "3 patterns are forming this week.",
             # the tester's second look: four false claims the first form of the rule passed, freed by a word elsewhere
             "Gasoline is forming, after a run of draws.",
             "No surprise there: a gasoline squeeze is forming.",
             "If anything, the gasoline pattern is forming.",
             "The gasoline pattern is forming; its record shows such weeks fired 32.5% of the time.",
             "The forming pattern is high refinery runs with low gasoline.",
             # a denial in ANOTHER clause does not free the claim: the sentence is read clause by clause
             "3 forming patterns stand out.",
             "One forming pattern is the gasoline squeeze.",
             "These forming patterns are worth a look.",
             # the tester's third look: direct claims the "at large" rule let through, and a claim with a hedge
             "Gasoline and distillate are forming patterns this week.",
             "Forming patterns stand out in gasoline.",
             "High runs with low gasoline could well be forming.",
             # a word of the record in the clause does not make a NAMED forming pattern a statement at large
             "The forming pattern has a record of 27 of 83 weeks.",
             "3 forming patterns have fired before.",
             "Gasoline and distillate are forming patterns with a record of firing.",
             "No, the gasoline pattern is forming.",
             "Not yet firing, the gasoline pattern is forming."):
    check(f"7 refused over a reading with nothing forming: {text[:60]}", any("forming" in x for x in wrong(text, P)), wrong(text, P))
check("7 the same over a conditions reading, which calls no pattern forming",
      any("forming" in x for x in wrong("Low gasoline stocks are forming.", Gs)) and wrong("Nothing here says a pattern is forming.", Gs) == [])
check("7 over a reading that counts one forming, saying so passes and 'nothing is forming' is refused",
      wrong("One pattern is forming: high refinery runs with low gasoline.", Fm) == []
      and any("forming" in x for x in wrong("Nothing is forming this week.", Fm))
      and any("forming" in x for x in wrong("No pattern is forming.", Fm)), wrong("Nothing is forming this week.", Fm))
check("7 an answer that cites no forming reading is not touched by the rule", wrong("A base is forming in crude stocks.", engine.signals(FixtureSource("fixtures/series.json"))) == [
      x for x in wrong("A base is building in crude stocks.", engine.signals(FixtureSource("fixtures/series.json")))])

# ---- 8. the tool: the model is handed the reading without its table ------------------------------------------------------------------
not_run = 0
try:
    import asyncio
    from pydantic_ai.messages import ModelRequest, ToolReturnPart
    from es_agent.agent import Deps, agent
    from es_agent.scripted import scripted
except ImportError as e:       # the agent needs pydantic_ai: CI and ms02 have it
    not_run = 1
    print(f"NOT RUN here ({e}): 8 the tool hands the model the reading without its table")
else:
    deps = Deps(source=source, enforce=True)
    result = asyncio.run(agent.run("Is anything forming in the oil market this week?", model=scripted([("get_forming", {"view": "patterns"})]), deps=deps))
    handed = [p.content for m in result.all_messages() if isinstance(m, ModelRequest) for p in m.parts
              if isinstance(p, ToolReturnPart) and p.tool_name == "get_forming"]
    kept = result.output.readings[0]
    check("8 the tool hands the model the reading without its table; the reader's reading keeps all 19 rows, and nothing was sent back",
          len(handed) == 1 and handed[0].table == [] and handed[0].context == kept.context and len(kept.table) == 19
          and result.output.cites == ["forming:patterns"] and deps.rejections == [], (len(handed), len(kept.table), deps.rejections))
    doc = agent._function_toolset.tools["get_forming"].function.__doc__ if hasattr(agent, "_function_toolset") else ""
    check("8 the tool's own words to the model hold the three rules a number check cannot see",
          not doc or ("one condition short is not forming" in doc and "never turn it into what the next report must show" in " ".join(doc.split())
                      and "keeps no memory of last week's" in " ".join(doc.split())), doc[:200])

# ---- 9. the Excel sheet: the add-in's ES.Forming, from the server's action `forming` -----------------------------------------------
# The action gives the outlook in a short form (flight workspace_routes.forming_short); a cell of the add-in picks one
# value of it by its path. The frozen answer is what the server's own code gives for the frozen outlook; the server's
# tests (flight/tests/test_forming_action.py) and the add-in's (FormingTests.cs) pin the same file.
import hashlib  # noqa: E402

from es_agent import excel  # noqa: E402


def _canon(doc):
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


with open("fixtures/forming_action_2026-12-25.json", encoding="utf-8") as f:
    SHORT = json.load(f)
check("9 the outlook, the catalogue and the action's answer are the three files the server's tests pin",
      (_canon(OUTLOOK), _canon(SCHEMA), _canon(SHORT)) == ("6de21083d5981828c1c1ff54d84c068acbc7305782320f3b3b1a1616ff3a5ffe",
                                                            "fd41514e506a5f0a311f5133d6bb5028890f21a6a3c17102135bd7a631b25bd6",
                                                            "ca1cff0bd9eea97623f3592268a72e5aaf8fce1cbe271579b1c1bf2fa2b3b0a9"),
      (_canon(OUTLOOK)[:12], _canon(SCHEMA)[:12], _canon(SHORT)[:12]))
plain = FixtureSource("fixtures/series.json")
Call = engine.forming(source, "conditions")
# 40 rows for the patterns, counted by hand off the reading: 7 counts; 6 figures and 6 of the two rates for gasoline;
# 4 and 6 for the cold snap; 2 for freight, which has no record; and the thresholds of the 9 conditions named
for name, reading, rows, left_out in (("patterns", P, 40, []), ("conditions", Call, len(Call.values), []),
                                      ("conditions about gasoline", Gs, len(Gs.values) - 1, ["matched_count"])):
    made = excel.for_reading(reading, plain)
    sheet = made[0] if made else None
    check(f"9 {name}: one sheet of ES.Forming, a row for every value of the reading but {left_out or 'none'}",
          len(made) == 1 and sheet.title.startswith("ES.Forming: ") and len(sheet.rows) == rows == len(reading.values) - len(left_out)
          and [k for k in reading.values if excel.forming_path(k) is None] == left_out, (len(made), sheet and len(sheet.rows), len(reading.values)))
    check(f"9 {name}: every row is one call of the function with a path, and holds the reading's own value",
          sheet is not None and all(re.fullmatch(r'=ES\.Forming\("(counts|patterns|conditions)(\.[a-z0-9_]+)+"\)', r.formula) for r in sheet.rows)
          and [r.value for r in sheet.rows] == [v for k, v in reading.values.items() if excel.forming_path(k)]
          and [excel._FN.match(r.formula)[3] for r in sheet.rows] == [excel.forming_path(k)[0] for k in reading.values if excel.forming_path(k)])
    check(f"9 {name}: the sheet reproduces from the action's answer, and needs add-in 3.6.0",
          sheet is not None and excel.problems(sheet, plain) == [] and excel.addin_version([sheet]) == "3.6.0",
          sheet and excel.problems(sheet, plain)[:2])
    # A label is read in the tab, where about 100 characters show before the Value column (seen in the owner's
    # Excel, 26 Dec 2026: 25 of 40 labels were cut, and a pattern's six record rows differed only at their cut end).
    labels = [r.label for r in sheet.rows] if sheet else []
    check(f"9 {name}: every label fits the tab (100 characters), no two are alike, none holds an id or a path, each starts with a capital",
          bool(labels) and max(map(len, labels)) <= 100 and len(set(labels)) == len(labels)
          and not any("_" in x or "patterns." in x or "conditions." in x or "counts." in x for x in labels)
          and all(x[:1].isupper() for x in labels), sorted(labels, key=len)[-1:])
for key, want in (("firing_count", "counts.firing"), ("one_short_count", "counts.one_short"), ("checked_count", "counts.checked"),
                  ("patterns_total", "counts.patterns"), ("conditions_total", "counts.conditions"), ("holding_count", "counts.holding"),
                  ("within_one_move_count", "counts.within_one_move"), ("close_count", "counts.close"),
                  ("with_a_distance_count", "counts.with_a_distance"),
                  (G + "gap", "patterns.high_runs_low_gasoline.gap"), (G + "current", "patterns.high_runs_low_gasoline.current"),
                  (G + "line", "patterns.high_runs_low_gasoline.line"), (G + "prior_years", "patterns.high_runs_low_gasoline.prior_years"),
                  (G + "gap_in_typical_moves", "patterns.high_runs_low_gasoline.gap_in_typical_moves"),
                  (G + "typical_move", "patterns.high_runs_low_gasoline.typical_move"),
                  ("made_up.some_leg.past_its_line_by", "patterns.made_up.past_its_line_by"),
                  ("high_runs_low_gasoline.after_forming_week.fired_count", "patterns.high_runs_low_gasoline.after_forming_week.fired_count"),
                  ("high_runs_low_gasoline.after_one_short_week.pct", "patterns.high_runs_low_gasoline.after_one_short_week.pct"),
                  ("gasoline_undersupplied.gap", "conditions.gasoline_undersupplied.gap"),
                  ("gasoline_undersupplied.threshold", "conditions.gasoline_undersupplied.threshold"),
                  ("gasoline_undersupplied.after_close_week.weeks_count", "conditions.gasoline_undersupplied.after_close_week.weeks_count"),
                  ("gasoline_undersupplied.after_far_week.pct", "conditions.gasoline_undersupplied.after_far_week.pct")):
    check(f"9 the value {key} is asked at {want}", (excel.forming_path(key) or ("",))[0] == want, excel.forming_path(key))
# the words of a row, written out by hand: a pattern's figure names the pattern and the condition in its way, a
# record row says which weeks it counts first, a condition's own figure names the condition
for key, unit, want in (
        ("firing_count", None, "Patterns firing"),
        (G + "gap", "Thousand Barrels", "High runs low gasoline / gasoline undersupplied: gap to this week's line, Thousand Barrels"),
        (G + "current", "Thousand Barrels", "High runs low gasoline / gasoline undersupplied: the series now, Thousand Barrels"),
        (G + "prior_years", "1", "High runs low gasoline / gasoline undersupplied: prior years the line is taken from"),
        (G + "gap_in_typical_moves", None, "High runs low gasoline / gasoline undersupplied: gap in typical weekly moves"),
        ("high_runs_low_gasoline.after_forming_week.fired_count", None,
         "High runs low gasoline: weeks within one typical move that were followed by firing within 4 weeks"),
        ("high_runs_low_gasoline.after_forming_week.weeks_count", None, "High runs low gasoline: all weeks with the condition within one typical move"),
        ("high_runs_low_gasoline.after_forming_week.pct", "percent",
         "High runs low gasoline: percent of weeks within one typical move followed by firing within 4 weeks"),
        ("high_runs_low_gasoline.after_one_short_week.fired_count", None, "High runs low gasoline: weeks further off that were followed by firing within 4 weeks"),
        ("high_runs_low_gasoline.after_one_short_week.weeks_count", None, "High runs low gasoline: all weeks with the condition further off"),
        ("high_runs_low_gasoline.after_one_short_week.pct", None, "High runs low gasoline: percent of weeks further off followed by firing within 4 weeks"),
        ("gasoline_undersupplied.threshold", None, "Gasoline undersupplied: the rule's threshold"),
        ("steep_backwardation.threshold", "dollars per barrel", "Steep backwardation: the rule's threshold, dollars per barrel"),
        ("gasoline_undersupplied.after_close_week.pct", None, "Gasoline undersupplied: percent of weeks within one typical move followed by firing within 4 weeks"),
        ("gasoline_undersupplied.after_far_week.weeks_count", None, "Gasoline undersupplied: all weeks with the condition further off"),
        # a label that would be longer than the tab shows leaves the condition's name out, never the figure's words
        ("a_pattern_with_a_very_long_name.a_condition_with_a_long_name_too.typical_move", "Thousand Barrels",
         "A pattern with a very long name: one typical weekly move, Thousand Barrels"),
        ("matched_count", None, None)):
    check(f"9 the label of {key}", excel.forming_label(key, unit) == want, excel.forming_label(key, unit))
check("9 a value the short form does not hold has no path, and so no row",
      all(excel.forming_path(k) is None for k in ("matched_count", "a.b.c.d", "x.y.unknown_figure", "x.after_forming_week.separate_firings", "x.unknown")))
# by hand off the frozen outlook: the figures of the three patterns one condition short, as the action's answer names them
for path, want in (("patterns.high_runs_low_gasoline.gap", 4562.0), ("patterns.high_runs_low_gasoline.current", 227221.0),
                   ("patterns.high_runs_low_gasoline.line", 222659.0), ("patterns.high_runs_low_gasoline.gap_in_typical_moves", 1.084),
                   ("patterns.high_runs_low_gasoline.after_forming_week.fired_count", 27.0),
                   ("patterns.high_runs_low_gasoline.after_one_short_week.weeks_count", 395.0),
                   ("patterns.cold_snap_low_distillate.gap", 4.188602), ("patterns.supply_shock_signature.gap", 0.587014),
                   ("counts.one_short", 3.0), ("counts.checked", 13.0), ("conditions.gasoline_undersupplied.after_close_week.pct", 41.6)):
    got = excel._function_value("Forming", "", path, plain)
    check(f"9 the action's answer holds {want:g} at {path}", got == want, got)
_sheet = excel.for_reading(P, plain)[0]
_at = next(i for i, r in enumerate(_sheet.rows) if r.formula == '=ES.Forming("patterns.high_runs_low_gasoline.gap")')
_off = _sheet.model_copy(update={"rows": [r.model_copy(update={"value": r.value + 1}) if i == _at else r for i, r in enumerate(_sheet.rows)]})
check("9 a row whose value is not the action's is found, and the sheet is not shown",
      len(excel.problems(_off, plain)) == 1 and "the formula gives 4562" in excel.problems(_off, plain)[0], excel.problems(_off, plain))
_lost = _sheet.model_copy(update={"rows": [r.model_copy(update={"formula": '=ES.Forming("patterns.high_runs_low_gasoline.gapp")'}) if i == _at else r
                                           for i, r in enumerate(_sheet.rows)]})
check("9 a path the action's answer does not have is a problem, not a zero",
      len(excel.problems(_lost, plain)) == 1 and "no number" in excel.problems(_lost, plain)[0], excel.problems(_lost, plain))


class _NoAction(Frozen):
    """A server that does not know the action yet (older than the function)."""

    def action(self, name, request):
        if name == "forming":
            raise ServerError("Unknown action: forming")
        return super().action(name, request)


_good, _wrong = excel.sheets(answer_of([P]), _NoAction())
check("9 against a server without the action the sheet is left out and said, and nothing else of the answer fails",
      _good == [] and len(_wrong) == 1 and "Unknown action: forming" in _wrong[0], (_good, _wrong))
_good, _wrong = excel.sheets(answer_of([P, Gs]), plain)
check("9 an answer over two forming readings gets two sheets and no problem", len(_good) == 2 and _wrong == [], _wrong)
check("9 the function is written with its field alone, and read back as that",
      excel.fn_formula("forming", {}, "counts.firing") == '=ES.Forming("counts.firing")' and excel.fn_call("forming", {}) == "ES.Forming()"
      and excel._FN.match('=ES.Forming("counts.firing")')[1:] == ("Forming", "", "counts.firing")
      and excel._FN.match('=ES.Seasonal("PET.WCESTUS1.W",5,,"seasonal_avg")')[1:] == ("Seasonal", '"PET.WCESTUS1.W",5,', "seasonal_avg")
      and excel._FN.match('=ES.Seasonal("PET.WCESTUS1.W")') is None and excel._FN.match('=ES.Forming("a","b")') is None
      and excel._FN.match('=ES.Value("PET.RWTC.D","2026-11-17")') is None)

# the frozen answer stands in only for the action `forming`, and only beside the frozen outlook
try:
    plain.action("no_such_action", {})
    _refused = False
except ServerError as e:
    _refused = "not in the recording" in str(e)
check("9 the frozen source still refuses an action its recording does not hold", _refused)
import tempfile  # noqa: E402

with open("fixtures/series.json", encoding="utf-8") as f:
    _own = json.load(f)
_own["outlook"] = sources.outlook_of(copy.deepcopy(OUTLOOK))     # a recording made with its own outlook
_dir = tempfile.mkdtemp(prefix="forming-controls-")
with open(os.path.join(_dir, "series.json"), "w", encoding="utf-8") as f:
    json.dump(_own, f)
for _name in (sources.FROZEN_OUTLOOK, sources.FROZEN_FORMING):
    with open(os.path.join("fixtures", _name), encoding="utf-8") as f, open(os.path.join(_dir, _name), "w", encoding="utf-8") as g:
        g.write(f.read())
try:
    FixtureSource(os.path.join(_dir, "series.json")).action("forming", {})
    _refused = False
except ServerError as e:
    _refused = "not in the recording" in str(e)
check("9 a recording that holds its own outlook is not answered from the frozen file of another day", _refused)
# the server's own failure answer ({"error": ...}) is a refusal here too, and the sheet is then left out
_dir2 = tempfile.mkdtemp(prefix="forming-controls-")
for _name in ("series.json", sources.FROZEN_OUTLOOK):
    with open(os.path.join("fixtures", _name), encoding="utf-8") as f, open(os.path.join(_dir2, _name), "w", encoding="utf-8") as g:
        g.write(f.read())
with open(os.path.join(_dir2, sources.FROZEN_FORMING), "w", encoding="utf-8") as g:
    json.dump({"error": "the signal outlook could not be computed just now"}, g)
_failing = FixtureSource(os.path.join(_dir2, "series.json"))
try:
    _failing.action("forming", {})
    _refused = False
except ServerError as e:
    _refused = str(e) == "the signal outlook could not be computed just now"
_good, _wrong = excel.sheets(answer_of([P]), _failing)
check("9 the server's failure answer is a refusal, and the sheet is left out with the server's words",
      _refused and _good == [] and len(_wrong) == 1 and "could not be computed just now" in _wrong[0], (_refused, _wrong))
check("9 the frozen names: the outlook and the action's answer of the same day",
      (sources.FROZEN_OUTLOOK, sources.FROZEN_FORMING) == ("outlook_2026-12-25.json", "forming_action_2026-12-25.json"))

wrong_n = 0
for what, ok, detail in checks:
    wrong_n += not ok
    print(("ok    " if ok else "WRONG ") + what + ("" if ok else f": {detail}"))
print(f"{len(checks) - wrong_n} of {len(checks)} as expected" + (f"; {not_run} not run here (needs pydantic_ai)" if not_run else ""))
sys.exit(1 if wrong_n else 0)
