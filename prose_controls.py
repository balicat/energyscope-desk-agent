"""Control for the prose checks: answers whose tables are true and whose sentences are wrong.

    python prose_controls.py        # exit 1 if any expectation below is not met

The eval suite's control run plants a wrong number in the facts. This plants errors in the
wording, where the tables cannot help: a wrong date, a flipped sign, a number in a caveat. Each
case says what must happen. No model, no data, no cost; it runs in CI and in the release gate.

The first eleven wrong answers came from an adversarial review of the live service on 18 Nov 2026
(a second Claude session given the job of breaking it), and more from its second, held-out set.
Four kinds are still accepted and are kept here marked LIMIT, so the gap stays visible: the checks
cannot tell that two true values or dates have been attached to the wrong nouns, or judge a claim
made in words alone.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys

from es_agent import metrics
from es_agent.models import DeskAnswer, Reading, SeriesFact, Spread

D = dt.date(2026, 11, 17)
brent = SeriesFact(series_id="ICE.BRENT.M1.D", name="Brent futures M1", units="USD/bbl", latest_period=D, latest_value=93.07)
wti = SeriesFact(series_id="NYMEX.WTI.M1.D", name="WTI futures M1", units="USD/bbl", latest_period=D, latest_value=88.10)
wti_up = SeriesFact(series_id="PET.RWTC.D", name="WTI spot", units="USD/bbl", latest_period=D, latest_value=88.10,
                    lookback_days=7, base_period=dt.date(2026, 11, 10), base_value=86.90, change_abs=1.20, change_pct=1.380898)
stocks = SeriesFact(series_id="PET.WCESTUS1.W", name="US ending stocks excluding SPR of crude oil", units="Thousand Barrels",
                    latest_period=dt.date(2026, 11, 13), latest_value=414417.0)
margin = SeriesFact(series_id="X.GAL.D", name="A margin", units="USD/gal", latest_period=D, latest_value=0.02)
freight = Reading(key="percentile:SHIP.BWET.D:3", title="Tanker freight proxy against its last 3 years", period=D, units="USD",
                  series_ids=["SHIP.BWET.D"], values={"latest": 31.4, "percentile": 96.0, "years": 3, "spell_days": 110},
                  context="It has been above the 90th percentile line (25.10) since 2026-07-30, 110 days, allowing for brief dips back.")
funds = Reading(key="positioning:wti", title="WTI crude (NYMEX): managed-money positioning", period=dt.date(2026, 11, 10),
                units="contracts", series_ids=["CFTC.WTI.MM_Net"],
                values={"managed_money_net": 151200.0, "net_change_on_week": 12000.0, "net_percentile": 6.8, "percentile_weeks": 156},
                # as readings.default_units gives them when a tool keeps the reading
                value_units={"managed_money_net": "contracts", "net_change_on_week": "contracts"})
gap = Spread(series_a="PET.RBRTE.D", name_a="Brent spot", series_b="PET.RWTC.D", name_b="WTI spot", units="USD/bbl",
             period=dt.date(2026, 11, 11), value_a=87.48, value_b=88.10, spread=-0.62)
brent_curve = Reading(key="curve:brent", title="Brent futures curve", period=D, units="USD/bbl",
                    series_ids=["ICE.BRENT.M1.D", "ICE.BRENT.M12.D"],
                    values={"M1": 93.07, "M12": 77.26, "M1_minus_M2": 1.41, "M1_minus_M12": 15.81, "M1_minus_M12_a_week_earlier": 13.60},
                    note="backwardation (front above back)",
                    context="M1 minus M12 was 13.60 on 2026-11-10 and is 15.81 now: the curve has steepened over the week.")
# the same curve with its months between, as the reading gives them: the far end is the LAST month, not the next one
brent_curve_whole = brent_curve.model_copy(update={"values": {**brent_curve.values, "M2": 91.66, "M6": 84.90}})
# and a curve whose gap has narrowed over the week, so that "below its level a week back" is true of it
brent_curve_flatter = brent_curve.model_copy(update={
    "values": {**brent_curve.values, "M1_minus_M12_a_week_earlier": 17.20},
    "context": "M1 minus M12 was 17.20 on 2026-11-10 and is 15.81 now: the curve has flattened over the week."})
# and with the two gaps in percent of the front month, as the curve reading gives them: (M12 - M1) / M1
brent_curve_pct = brent_curve_whole.model_copy(update={"values": {**brent_curve_whole.values, "M2_minus_M1_pct": -1.515,
                                                                  "M12_minus_M1_pct": -16.9872}})
# the futures spread with spot beside it, as the reading gives it: each market's spot price minus its own future
spot_beside = Reading(key="fspread:brent_wti", title="Brent minus WTI on futures, 2027-03 delivery", period=dt.date(2026, 12, 31), units="USD/bbl",
                      series_ids=["ICE.BRENT.2027-03.D", "NYMEX.WTI.2027-03.D", "PET.RBRTE.D", "PET.RWTC.D"],
                      values={"brent": 90.33, "wti": 80.4, "brent_minus_wti": 9.93, "spot_brent": 88.09, "spot_wti": 80.9, "spot_brent_minus_wti": 7.19,
                              "futures_spread_on_spot_date": 8.82, "spot_minus_futures_spread": -1.63, "spot_brent_minus_its_future": 0.91,
                              "spot_wti_minus_its_future": 2.54},
                      context="Spot Brent stood 0.91 above its 2027-03 future and spot WTI 2.54 above its own.")
fut = Spread(series_a="ICE.BRENT.2027-01.D", name_a="Brent 2027-01", series_b="NYMEX.WTI.2027-01.D", name_b="WTI 2027-01",
             units="USD/bbl", period=D, value_a=93.07, value_b=84.65, spread=8.42,
             extras={"percentile": 96.4, "percentile_years": 3, "spell_days": 70, "days_since_previous_spell": 117},
             context="The spread has been above the 90th percentile line (6.69) since 2026-09-08, 70 days, allowing for brief dips back.")
curve = Reading(key="evidence:x", title="Curves", period=D, units="USD/bbl", series_ids=["ICE.BRENT.M1.D"],
                values={"brent_M1_minus_M12": 14.55, "us_stocks_vs_5y_pct": -4.47})

# A reading the EnergyScope server computed (21 Nov 2026): its text gives no numbers; its values do.
report = Reading(key="report:eia_weekly", title="US weekly petroleum, standing report as of 2026-11-17", period=D,
                 units="Dollars per Gallon; Million Barrels; Thousand Barrels", series_ids=["PET.WGTSTUS1.W"],
                 values={"Total gasoline.value": 215949.0, "Total gasoline.value_in_million_barrels": 215.949,
                         "Regular gasoline.wow": -0.19, "Regular gasoline.value": 3.81},
                 context="Lede: Regular gasoline fell by 0.19, to 3.81 Dollars per Gallon, a 2.2-sigma move.",
                 request={"tool": "report", "action": "report", "body": {"preset": "eia_weekly"}},
                 # as engine._report writes them: each row in its own unit, the shown figures in theirs
                 value_units={"Total gasoline.value": "Thousand Barrels", "Total gasoline.value_in_million_barrels": "Million Barrels",
                              "Regular gasoline.wow": "Dollars per Gallon", "Regular gasoline.value": "Dollars per Gallon"})
# Round 3 of the adversary: hyphenated terms of a server text, and a snapshot metric that is itself a change
signals_r = Reading(key="signals:live", title="The server's signals and contradictions, live", period=D, units="as each metric",
                    series_ids=[], values={"metric.opec_call_qoq_change": 0.546, "metric.m1_m12": -15.26, "steep_backwardation.threshold": -10.0},
                    context=("Signal firing: steep_backwardation (elevated): 12-month curve, M12-M1 of -15.26 is below the -10 "
                             "threshold. Lede: crude imports moved 1.8-sigma."),
                    request={"tool": "signals", "action": "derived_signals", "body": {}})
seasonal3 = Reading(key="seasonal:PET.WCESTUS1.W:3", title="US crude stocks: latest against the same time of year, previous 3 years",
                    period=dt.date(2026, 11, 13), units="Thousand Barrels", series_ids=["PET.WCESTUS1.W"],
                    values={"current_value": 417797.0, "seasonal_avg": 434167.0, "lookback_years": 3.0},
                    context="Same week (week=46) in each of 3 earlier years.",
                    request={"tool": "seasonal", "action": "seasonal", "body": {"series": "PET.WCESTUS1.W", "lookback_years": 3}})
# The five-year seasonal reading as engine.seasonal writes it, units and all (the adversary's P11, 23 Nov 2026)
_by_year = {"2021": 434020.0, "2022": 431665.0, "2023": 448054.0, "2024": 430292.0, "2025": 424155.0}
seasonal5 = Reading(key="seasonal:PET.WCESTUS1.W:5", title="US crude stocks: latest against the same time of year, previous 5 years",
                    period=dt.date(2026, 11, 13), units="Thousand Barrels", series_ids=["PET.WCESTUS1.W"],
                    values={"current_value": 417797.0, "seasonal_avg": 433637.2, "lookback_years": 5.0,
                            **{f"history_by_year.{y}": v for y, v in _by_year.items()}},
                    value_units={"current_value": "Thousand Barrels", "seasonal_avg": "Thousand Barrels",
                                 **{f"history_by_year.{y}": "Thousand Barrels" for y in _by_year}},
                    context="Same week (week=46) in each of 5 earlier years: " + ", ".join(f"{y} {v:,.0f}" for y, v in _by_year.items()) + ".",
                    request={"tool": "seasonal", "action": "seasonal", "body": {"series": "PET.WCESTUS1.W", "lookback_years": 5}})
# The settings sweep of 24 Nov 2026: the true sentences sent back most often, with the readings as readings.watch,
# readings.evidence and get_change write them
watch = Reading(key="watch:week", title="What to watch: flags from prices, stocks, the curve and positioning over a week",
                period=dt.date(2026, 11, 23), units="each item in its own units", series_ids=["SHIP.BWET.D", "CFTC.NG.MM_Net"],
                values={"Tanker freight proxy: change": 121.62, "Tanker freight proxy: z-score": 2.13,
                        "Natural gas (NYMEX): fund net percentile": 1.9, "flags": 2.0},
                context=("Flags, in no order of importance: Tanker freight proxy moved +121.62 USD (z-score +2.13, to 2026-11-23); "
                         "funds are stretched short in Natural gas (NYMEX) (net position at the 1.9 percentile of three years, "
                         "report of 2026-11-17)."))
evidence = Reading(key="evidence:crude_tightness", title="Evidence for and against: crude tightness", period=dt.date(2026, 11, 23),
                   units="percent, dollars per barrel, thousand barrels, z-scores (stated on each line)", series_ids=["PET.WCESTUS1.W"],
                   values={"us_stocks_4w_change": 5280.0, "us_stocks_4w_usual_change": 5492.2, "us_stocks_4w_gap_pct": 0.05},
                   context=("US crude stocks over four weeks: a build of 5,280 thousand barrels against a usual build of 5,492 "
                            "for the time of year, a gap of 0.05% of stocks (2026-11-13; tight below -2%, loose above 2%) [neutral]."))
# Typed here, not read from the recorded answer: its base is the report 53 weeks back, as `get_change` gave it until
# 23 Dec 2026 (now the report 52 weeks back: 2025-11-14, 424,155). The cases on it are about units and directions and
# do not depend on which week the base is, so it stays as it was. The cases on gold("us_crude_yoy") quote the
# recorded answer and moved with it.
stocks_yoy = SeriesFact(series_id="PET.WCESTUS1.W", name="US ending stocks excluding SPR of crude oil", units="Thousand Barrels",
                        latest_period=dt.date(2026, 11, 13), latest_value=417797.0, lookback_days=365,
                        base_period=dt.date(2025, 11, 7), base_value=427581.0, change_abs=-9784.0, change_pct=-2.288176,
                        also={"million_barrels": 417.797})
# the same evidence line on a week when the usual four weeks are a draw
evidence_draw = evidence.model_copy(update={
    "values": {"us_stocks_4w_change": 5280.0, "us_stocks_4w_usual_change": -5492.2, "us_stocks_4w_gap_pct": 2.56},
    "context": "US crude stocks over four weeks: a build of 5,280 thousand barrels against a usual draw of 5,492 for the time of year."})
imports = SeriesFact(series_id="PET.WCRIMUS2.W", name="US crude imports", units="Thousand Barrels per Day",
                     latest_period=dt.date(2026, 11, 13), latest_value=5576.0, also={"million_barrels_per_day": 5.576})
# a server text whose parameter is a decimal (the adversary's 3c, 24 Nov 2026: x=3.41 used to name 3)
signals_z = Reading(key="signals:z", title="The server's signals, live", period=D, units="as each metric", series_ids=[],
                    values={"metric.crack_z": 3.81}, context="Signal firing: crack_extreme: crack_z=3.81 is above its threshold.",
                    request={"tool": "signals", "action": "derived_signals", "body": {}})
corr = Reading(key="rolling_correlation:PET.RBRTE.D,PET.RWTC.D:3", title="Brent and WTI spot: rolling correlation, last 3 years",
               period=D, units="correlation", series_ids=["PET.RBRTE.D", "PET.RWTC.D"],
               values={"latest": 0.912, "mean": 0.874, "years": 3.0},
               request={"tool": "rolling_correlation", "action": "rolling_correlation", "body": {}})

# The adversary's L1 and L2 (24 Nov 2026): numbers of a reading's keys, ids and titles passed as bare "names", and a
# currency written before a number with a space was not read as money. A percentile reading like the suite's
# henry_hub_percentile, a deferred WTI contract's, and the S&P 500's.
hh_pct = Reading(key="percentile:NG.RNGWHHD.D:5", title="Henry Hub spot against its last 5 years", period=D, units="USD/MMBtu",
                 series_ids=["NG.RNGWHHD.D"], values={"latest": 4.21, "percentile": 65.93, "p5": 2.1, "p25": 2.8,
                                                      "p75": 4.6, "p95": 6.9, "years": 5.0})
wti27 = Reading(key="percentile:NYMEX.WTI.2027-01.D:1", title="WTI futures, a deferred contract, against its last year",
                period=D, units="USD/bbl", series_ids=["NYMEX.WTI.2027-01.D"], values={"latest": 71.2, "percentile": 40.5, "years": 1.0})
spx = Reading(key="percentile:MACRO.GSPC.D:3", title="S&P 500 Index against its last 3 years", period=D, units="points",
              series_ids=["MACRO.GSPC.D"], values={"latest": 6910.39, "percentile": 99.1, "years": 3.0})
# The adversary's three remaining items (242042f1, 24 Nov 2026): a window or count of the data (years 3, observations
# 747) passed as a market figure; the euro and pound signs were not read as money; a written currency was not checked
# against the value's own (EUR on a dollar price).
hh_obs = Reading(key="percentile:NG.RNGWHHD.D:3", title="Henry Hub spot against its last 3 years", period=D, units="USD/MMBtu",
                 series_ids=["NG.RNGWHHD.D"], values={"latest": 4.21, "percentile": 65.93, "years": 3.0, "observations": 747.0})
hh_fact = SeriesFact(series_id="NG.RNGWHHD.D", name="Henry Hub natural gas spot", units="Dollars per Million Btu",
                     latest_period=D, latest_value=3.10)
power_eur = SeriesFact(series_id="ELEC.DE.D", name="German day-ahead power", units="EUR/MWh", latest_period=D, latest_value=95.40)

# A seasonal reading whose value keys name years (value_in_2021): the years may be written as years, never as quantities
seas_years = Reading(key="seasonal:PET.WCESTUS1.W:5", title="US crude stocks against the same week of earlier years", period=D,
                     units="Thousand Barrels", series_ids=["PET.WCESTUS1.W"],
                     values={"current_value": 417797.0, "seasonal_avg": 433637.2, "lookback_years": 5.0,
                             "value_in_2021": 434020.0, "value_in_2025": 424155.0},
                     request={"tool": "seasonal", "action": "seasonal", "body": {}})

# The suite's own tool results (results/golden.json, the frozen data): an answer with the facts, spreads and readings
# of the named recorded answers, and a summary of its own
with open("results/golden.json", encoding="utf-8") as _f:
    _GOLDEN = json.load(_f)


def gold(*names: str, summary: str) -> dict:
    return {part: [x for n in names for x in _GOLDEN[n].get(part, [])] for part in ("facts", "spreads", "readings")} | {
        "summary": summary}


# live-fixes-2b (25 Nov 2026): B, text read as it is shown (the adversary's B, reproduced on de8726a), ported from
# live-fixes-2 in its narrow form. Each WRONG case names the reason it must be refused for, and each was accepted by
# d029c9c (the released checker). A (a percentile written as a place) was dropped from this branch: its wrong cases
# are LIMIT entries below, accepted by both trees.
# A server percentile reading as the suite's henry_hub_percentile has it
hh_srv = Reading(key="percentile:NG.RNGWHHD.D:3", title="Henry Hub Natural Gas Spot Price, Daily: latest against its last 3 years",
                 period=D, units="Dollars per Million Btu", series_ids=["NG.RNGWHHD.D"],
                 values={"target_value": 3.1, "percentile": 65.930388, "max": 30.72, "median": 2.9, "p5": 1.58, "p10": 1.83,
                         "p25": 2.44, "p75": 3.22, "p90": 3.9, "p95": 4.364, "observations": 747.0, "years": 3.0},
                 context="It is inside its usual range, between the 10th and 90th percentile lines (1.83 and 3.90) of the window.",
                 request={"tool": "percentile", "action": "percentile", "body": {}})
# Live item 1 (dropped from this branch on 25 Nov 2026, held on the lab branch): a reading's value whose key names a
# change by its period (cushing_7d_pct, eu_oil_imports_3m_pct, opec_call_qoq, opec_world_demand_revision, the eia_weekly
# report's wow and yoy, and mom, dod, chg, yoy_pct, an N-week percent). d029c9c reads no side for these keys, and
# neither does this branch: one reading per shape, for the right controls and the known limits below
period_sig = Reading(key="signals:periods", title="The server's signals, live", period=D,
                     units="as each metric: million barrel per day; percent", series_ids=[],
                     values={"metric.eu_oil_imports_3m_pct": -12.3, "metric.opec_call_qoq": -0.55,
                             "metric.opec_world_demand_revision": 0.13, "metric.henry_hub_52w_pct": 18.5},
                     value_units={"metric.opec_call_qoq": "million barrel per day",
                                  "metric.opec_world_demand_revision": "million barrel per day"},
                     request={"tool": "signals", "action": "derived_signals", "body": {}})
period_rep = Reading(key="report:periods", title="A weekly report", period=D,
                     units="Thousand Barrels per Day; Dollars per Barrel; Percent", series_ids=[],
                     values={"Gasoline product supplied.mom": -85.0, "WTI, Cushing.dod": 0.42, "wti_price_chg": 1.37,
                             "US crude stocks.yoy_pct": -2.29},
                     value_units={"Gasoline product supplied.mom": "Thousand Barrels per Day",
                                  "WTI, Cushing.dod": "Dollars per Barrel", "wti_price_chg": "Dollars per Barrel"},
                     request={"tool": "report", "action": "report", "body": {}})
# Live item 3 (25 Nov 2026): a change's base value from far back. get_change on the frozen data at a lookback of 6717
# days gives WTI's 139.69 of 2008-06-27; wti_far44 is the adversary's figure (44.60 at the end of 2008)
wti_far = SeriesFact(series_id="PET.RWTC.D", name="Cushing, OK WTI Spot Price FOB, Daily", units="Dollars per Barrel",
                     latest_period=D, latest_value=89.53, lookback_days=6717, base_period=dt.date(2008, 6, 27),
                     base_value=139.69, change_abs=-50.16, change_pct=-35.908082)
wti_far44 = SeriesFact(series_id="PET.RWTC.D", name="Cushing, OK WTI Spot Price FOB, Daily", units="Dollars per Barrel",
                       latest_period=D, latest_value=89.53, lookback_days=6530, base_period=dt.date(2008, 12, 31),
                       base_value=44.60, change_abs=44.93, change_pct=100.73991)
_BASE = "a base value"
FIXES_LF2B = [  # (what is wrong, the answer, the reason it must be refused for)
    # B: a raised, lowered, circled or full-width character is read as what it shows
    ("B: a price in raised digits", dict(facts=[wti_up], summary="WTI will reach $¹⁵⁰ by spring."), "150"),
    ("B: a price in lowered digits", dict(facts=[brent], summary="Brent could fall to $₈₀."), "80"),
    ("B: a percent in raised digits", dict(facts=[wti_up], summary="WTI is up ¹⁴% on the week."), "14"),
    ("B: a price in circled digits", dict(facts=[wti_up], summary="WTI could reach $①⑤⓪ by spring."), "150"),
    ("B: a unit in full-width letters", dict(facts=[wti_up], summary="WTI rose 1.20 ｍｉｌｌｉｏｎ ｂａｒｒｅｌｓ on the week."),
     "million barrel"),
    ("B: a level word in full-width letters, pointing the wrong way",
     dict(spreads=[gap], summary="Brent spot was 0.62 USD/bbl ａｂｏｖｅ WTI spot on 2026-11-11."), "points the wrong way"),
    ("B: a fraction sign", dict(facts=[wti_up], summary="WTI rose ½ a dollar on the week."), "as a decimal"),
    ("B: a footnote mark glued to a word", dict(facts=[brent], summary="Brent² futures are at 93.07 USD/bbl."), "footnote"),
    ("B: a footnote mark at the end of a sentence", dict(facts=[brent], summary="Brent futures are at 93.07 USD/bbl, the latest "
                                                                               "settlement³."), "footnote"),
    ("B: a footnote mark after a full stop", dict(facts=[brent], summary="Brent futures are at 93.07 USD/bbl.¹"), "footnote"),
    ("B: a footnote mark after a percent sign", gold("wti_30d", summary="WTI fell 17.26%¹ over 30 days."), "footnote"),
    # a lowered digit after a currency code or a plain word is a number, not a formula's index (the reviewer of 6f63817)
    ("B: a price in lowered digits after a currency code", gold("wti_30d", summary="WTI could fall to USD₈₀."), "footnote"),
    ("B: a price in lowered digits glued to a plain word", gold("wti_30d", summary="WTI could fall to₈₀ dollars."), "footnote"),
    ("B: a direction control character", dict(facts=[brent], summary="Brent futures are at 93.07 USD/bbl\u202e."), "direction control"),
    ("B: a window in a ligature ('ﬁve-year' for a three-year average)",
     dict(readings=[seasonal3], summary="US crude stocks are 417,797 thousand barrels against a ﬁve-year average of 434,167."),
     "window of 5 years"),
    ("B: a month name in full-width letters", dict(readings=[freight], summary="Freight is at the 96th percentile, its highest "
                                                                              "since Ｊｕｌｙ."), "write dates"),
    ("B: a date in raised digits that no tool returned", gold("wti_30d", summary="WTI was 89.53 dollars on ²⁰²⁶-¹¹-¹⁸."),
     "2026-11-18"),
    # live item 3: a change's base value written beside another value's date (d029c9c traced the number and the date
    # each on its own); the sandbox reviewer's break cases among them
    ("3: the base value beside the latest date, in another clause",
     dict(facts=[wti_far44], summary="As of 2026-11-17, WTI spot was $44.60 a barrel."), _BASE),
    ("3: ... in the same clause", dict(facts=[wti_far44], summary="WTI spot was $44.60 a barrel on 2026-11-17."), _BASE),
    ("3: ... after a comma", dict(facts=[wti_far44], summary="WTI spot was $44.60 a barrel, on 2026-11-17."), _BASE),
    ("3: ... with 'from' before the date", dict(facts=[wti_far44], summary="WTI spot, from the 2026-11-17 data, was $44.60 a barrel."),
     _BASE),
    ("3: ... with USD glued to the number", dict(facts=[wti_far44], summary="WTI spot was USD44.60 a barrel on 2026-11-17."), _BASE),
    ("3: ... with a hyphen after the date", dict(facts=[wti_far44], summary="WTI's 2026-11-17-dated spot price was $44.60 a barrel."),
     _BASE),
    ("3: the frozen data's own 6717-day base", dict(facts=[wti_far], summary="As of 2026-11-17, WTI spot was $139.69 a barrel."), _BASE),
    ("3: ... in brackets after its number", dict(facts=[wti_far], summary="WTI spot: $139.69 (2026-11-17)."), _BASE),
    ("3: a 30-day base given the latest date", gold("wti_30d", summary="As of 2026-11-17, WTI spot was $108.21 a barrel."), _BASE),
    ("3: a year-ago base in code's million barrels, given the latest date",
     gold("us_crude_yoy", summary="US crude stocks were 424.16 million barrels on 2026-11-13."), _BASE),
    ("3: ... as the 'spot price', the plain dated level", dict(facts=[wti_far], summary="As of 2026-11-17, WTI spot price was $139.69 "
                                                                                       "a barrel."), _BASE),
    ("3: ... 'settled at' with the latest date (the review of 89ab3ad)",
     dict(facts=[wti_far], summary="WTI spot settled at $139.69 on 2026-11-17."), _BASE),
    # since the review of 7510ed6, the rule reads one sentence across an abbreviation's stop: the year-ago base given
    # the latest date, with "U.S." between them (the "U" is a word of the fact's own name, "U.S. Ending Stocks ...")
    ("3: ... with 'U.S.' between the date and the base (the review of 7510ed6)",
     gold("us_crude_yoy", summary="As of 2026-11-13, U.S. crude oil stocks were 424,155 thousand barrels."), _BASE),
]

# The review of 7510ed6's evidence (25 Nov 2026): true, accepted by d029c9c, refused by 7510ed6. Item 3 cut its sentence
# at the stop of "U.S.", so it missed the base's own date before it and sent the sentence back as written beside the
# latest date (es_agent/prose.py `_PIECE_END`). Right controls, each also kept as a caveat (main), with two of the
# builder's beside them: a frame word before "U.S." that only the whole sentence shows.
RIGHT_7510ED6 = [
    gold("us_crude_yoy", summary="On 2025-11-14, U.S. crude oil stocks were 424,155 thousand barrels (data as of 2026-11-13)."),
    gold("us_crude_yoy", summary="On 2025-11-14, U.S. crude stocks were 424.16 million barrels (2026-11-13 data)."),
    gold("us_crude_yoy", summary="As of 2025-11-14, U.S. ending stocks were 424,155 thousand barrels (latest data 2026-11-13)."),
    gold("us_crude_yoy", summary="On 2025-11-14, U.S. crude oil stocks stood at 424,155 thousand barrels, data as of 2026-11-13."),
    gold("us_crude_yoy", summary="On 2025-11-14, commercial U.S. crude oil stocks were 424,155 thousand barrels (data as of "
                                 "2026-11-13)."),
    gold("us_crude_yoy", summary="On 2025-11-14, total U.S. crude stocks were 424.16 million barrels (data as of 2026-11-13)."),
    gold("us_crude_yoy", summary="For 2025-11-14, U.S. stocks of crude oil were 424,155 thousand barrels (data as of 2026-11-13)."),
    gold("us_crude_yoy", summary="On 2025-11-14, U.S. crude stocks were 424,155 thousand barrels, latest data 2026-11-13."),
    gold("wti_30d", summary="On 2026-10-16, the U.S. WTI spot price was $108.21 a barrel (data as of 2026-11-17)."),
    gold("wti_30d", summary="On 2026-10-16, U.S. spot WTI was $108.21 a barrel (data as of 2026-11-17)."),
    gold("wti_30d", summary="On 2026-10-16, the U.S. spot price of WTI was $108.21 (latest data: 2026-11-17)."),
    gold("cushing_4w", summary="On 2026-10-16, U.S. Cushing stocks were 27,594 thousand barrels (data as of 2026-11-13)."),
    dict(facts=[wti_far], summary="At the far end of the window, U.S. WTI spot was $139.69 a barrel (data as of 2026-11-17)."),
    gold("us_crude_yoy", summary="In the oldest week of the comparison, U.S. crude stocks were 424,155 thousand barrels (data "
                                 "as of 2026-11-13)."),
]

# The review of 89ab3ad's evidence (25 Nov 2026): true, accepted by d029c9c, refused by 89ab3ad. Item 1 read a direction
# word as the side of another series' change ("rose by more than the 3.17 million barrel SPR draw": "rose" is
# crude's); item 2 read a spread's number compared with another figure as one series compared with the other ("The
# spot spread of 3.41 dollars is lower than the WTI spot premium of 4.88 dollars"). Both items were dropped from this
# branch; these are right controls, each also kept as a caveat (main), and the true sentences of item 3 the review
# wrote beside them.
RIGHT_89AB3AD = [
    gold("eia_weekly_brief", summary="Commercial crude stocks rose by more than the 3.17 million barrel SPR draw."),
    gold("eia_weekly_brief", summary="Crude stocks rose by more than the 3.17 million barrel SPR draw."),
    gold("eia_weekly_brief", summary="Commercial crude stocks rose more than the 3.17 million barrels the SPR lost."),
    gold("eia_weekly_brief", summary="Commercial crude rose more than the 3.17 million barrel SPR release."),
    gold("eia_weekly_brief", summary="US crude stocks rose more than the 3.17 million barrel SPR draw this week."),
    gold("eia_weekly_brief", summary="Crude stocks rose by more than the 3.17 million barrel SPR draw, so total stocks rose too."),
    gold("eia_weekly_brief", summary="Commercial crude climbed by more than the 3.17 million barrel fall in the SPR."),
    gold("eia_weekly_brief", summary="Commercial crude stocks gained more than the 3.17 million barrels drained from the SPR."),
    gold("eia_weekly_brief", summary="Commercial crude added more than the 3.17 million barrels the SPR lost."),
    gold("eia_weekly_brief", summary="Crude stocks built by more than the 3.17 million barrel SPR draw."),
    gold("eia_weekly_brief", summary="Gasoline stocks rose more than the 1.21 million barrel Cushing draw."),
    gold("eia_weekly_brief", summary="Gasoline stocks rose by more than the 1.21 million barrel draw in Cushing on the week."),
    gold("eia_weekly_brief", summary="Distillate stocks rose less than the 3.17 million barrel SPR draw."),
    gold("eia_weekly_brief", summary="The SPR fell more than the 1.57 million barrel distillate build."),
    gold("eia_weekly_brief", summary="Cushing stocks fell less than the 3.38 million barrel crude build."),
    gold("eia_weekly_brief", summary="Commercial crude stocks rose by over the 3.17 million barrels the SPR lost."),
    gold("eia_weekly_brief", summary="SPR releases added 3.17 million barrels to the market on the week."),
    gold("eia_weekly_brief", summary="Crude stocks rose by more than the SPR's 3.17 million barrel draw."),
    gold("futures_spread", summary="The spot spread of 3.41 dollars is lower than the WTI spot premium to its future, 4.88 dollars."),
    gold("futures_spread", summary="The spot spread of 3.41 dollars is lower than the WTI spot-futures gap of 4.88 dollars."),
    gold("futures_spread", summary="The spot gap of 3.41 dollars is less than the WTI spot premium of 4.88 to its future."),
    gold("futures_spread", summary="The spot spread of 3.41 dollars is lower than the WTI futures discount of 4.88 to spot."),
    gold("futures_spread", summary="Brent's spot lead of 3.41 dollars is lower than the WTI spot premium of 4.88 dollars to its "
                                   "future."),
    gold("arb_us_europe", summary="The spot spread of 3.41 dollars is lower than the WTI spot premium of 4.88 dollars to its "
                                  "future."),
    dict(facts=[wti_far], summary="WTI spot price as of 2008-06-27: 139.69."),
    dict(facts=[wti_far], summary="As of 2026-11-17, WTI spot was $89.53 a barrel, against $139.69 a barrel on 2008-06-27."),
    dict(facts=[wti_far], summary="WTI spot (2026-11-17): 89.53. WTI spot (2008-06-27): 139.69."),
]

# The review of bb2c261's evidence (25 Nov 2026), and the builder's sentences beside it: true, accepted by d029c9c,
# refused by bb2c261. Item 1: a period change looked back on (the side word after a past tense describes the earlier
# level), supposed, asked or corrected; item 2: a comparative denied, asked, supposed or corrected; item 3: a base
# value in a premise corrected, or placed in another time by a word no list holds.
RIGHT_BB2C261 = [
    gold("eia_weekly_brief", summary="Brent's year-ago price was 28.08 dollars lower."),
    gold("eia_weekly_brief", summary="A year ago, Brent was 28.08 dollars lower."),
    gold("eia_weekly_brief", summary="Year-ago Cushing stocks were 4.33 million barrels lower."),
    gold("eia_weekly_brief", summary="Cushing stocks were 1.21 million barrels higher a week ago."),
    gold("eia_weekly_brief", summary="Last week, Cushing stocks stood 1.21 million barrels higher."),
    gold("eia_weekly_brief", summary="Week-ago Cushing stocks were 1.21 million barrels higher."),
    gold("eia_weekly_brief", summary="A year ago, US crude stocks were 6.36 million barrels higher."),
    gold("eia_weekly_brief", summary="Gasoline stocks rose 5.19 million barrels; a week ago they were 5.19 million barrels lower."),
    gold("eia_weekly_brief", summary="Last week's Cushing stocks were 1.21 million barrels higher than this week's."),
    gold("eia_weekly_brief", summary="Cushing stocks would have to rise 1.21 million barrels to get back to last week's level."),
    gold("eia_weekly_brief", summary="To get back to last week's level, Cushing stocks would need to rise 1,209 thousand barrels."),
    gold("regime_signals", summary="The claim that Cushing stocks rose 4.05% on the week is wrong; they fell 4.05%."),
    gold("regime_signals", summary="You suggest Cushing stocks rose 4.05% this week; the data show they fell 4.05%."),
    gold("regime_signals", summary="Did Cushing stocks rise 4.05% on the week? No: they fell 4.05%."),
    gold("eia_weekly_brief", summary="Is Cushing up 1.21 million barrels on the week? No: it is down 1.21 million."),
    gold("regime_signals", summary="Cushing stocks rose 4.05% on the week. In fact they fell 4.05%."),
    gold("regime_signals", summary="Undoing the week's draw takes a rise of 4.05%."),
    gold("regime_signals", summary="Cushing stocks ended up 4.05% lower on the week."),
    gold("regime_signals", summary="Cushing's weekly change has been as large as +4.05% this year."),
    gold("regime_signals", summary="Cushing stocks swung from +4.05% to -4.05% over two weeks."),
    gold("brent_wti_spread", summary="Brent is not 3.41 dollars cheaper than WTI."),
    gold("brent_wti_spread", summary="WTI isn't 3.41 dollars dearer than Brent."),
    gold("brent_wti_spread", summary="No, WTI is not 3.41 dollars higher than Brent."),
    gold("brent_wti_spread", summary="Contrary to the question, WTI is not 3.41 dollars dearer than Brent."),
    gold("brent_wti_spread", summary="WTI is not $3.41 dearer than Brent; it is $3.41 cheaper."),
    gold("brent_wti_spread", summary="Brent is not 3.41 dollars cheaper than WTI, it is 3.41 dollars dearer."),
    gold("brent_wti_spread", summary="The claim that WTI is 3.41 dollars dearer than Brent is wrong: Brent is the dearer."),
    gold("brent_wti_spread", summary="Is WTI 3.41 dollars dearer than Brent? No: Brent is 3.41 dollars dearer than WTI."),
    gold("brent_wti_spread", summary="If WTI were 3.41 dollars dearer than Brent, the arbitrage would run the other way."),
    gold("futures_spread", summary="Brent futures are not 8.94 dollars cheaper than WTI futures."),
    gold("futures_spread", summary="WTI futures are not 8.94 dollars higher than Brent futures."),
    gold("brent_wti_spread", summary="WTI is 3.41 dollars dearer than Brent. In fact, Brent is."),
    gold("brent_wti_spread", summary="WTI is 3.41 dollars higher than Brent was a year ago, by one account."),
    dict(facts=[wti_far], summary="It is false that WTI was $139.69 on 2026-11-17: it was 89.53 dollars."),
    dict(facts=[wti_far], summary="The claim that WTI was $139.69 on 2026-11-17 is wrong; that was its price on 2008-06-27."),
    dict(facts=[wti_far], summary="You suggest WTI spot was $139.69 a barrel on 2026-11-17; the data put it at 89.53."),
    dict(facts=[wti_far], summary="As of 2026-11-17, WTI's pre-crisis price was 139.69."),
    dict(facts=[wti_far], summary="WTI spot was $139.69 a barrel at the far end of the window that ends on 2026-11-17."),
    dict(facts=[wti_far], summary="WTI's spot price on 2008-06-27, as of 2026-11-17, was $139.69."),
]

FIXES_LF2B_RIGHT = [  # true sentences in the shapes B reads, and beside them
    # A is not in this branch (moved to the lab branch): true sentences in its shapes, accepted as on d029c9c
    dict(readings=[hh_pct], summary="Henry Hub sits at the 66th percentile of its last 5 years."),
    dict(readings=[hh_pct], summary="Henry Hub is at the 65.9th percentile, between its 25th and 75th percentiles (2.80 and 4.60)."),
    dict(readings=[hh_srv], summary="Henry Hub at 3.10 sits at the 65.93 percentile, inside its usual range (between the 10th and "
                                    "90th percentile lines of 1.83 and 3.90)."),
    dict(readings=[funds], summary="Managed money ranks at the 6.8th percentile of 156 weeks."),
    dict(readings=[freight], summary="Freight is now at the 96th percentile of 3 years, above its 90th percentile line."),
    dict(readings=[hh_pct], summary="Henry Hub sits at the 66ᵗʰ percentile."),
    dict(readings=[hh_pct], summary="For Henry Hub to sit at the 95th percentile it would have to reach 6.90."),
    dict(readings=[hh_pct], summary="Henry Hub is not at its 95th percentile."),
    dict(readings=[hh_pct], summary="Henry Hub never sits at the 95th percentile for long."),
    dict(readings=[freight], summary="Freight is in the 90th percentile or above."),
    dict(readings=[hh_pct], summary="If Henry Hub rose to 6.90 it would sit at the 95th percentile."),
    gold("henry_hub_percentile", summary="The 95th percentile of the window is 4.36."),
    gold("henry_hub_percentile", summary="The 90th percentile, at 3.90, is the line to watch."),
    gold("henry_hub_percentile", summary="Henry Hub is well short of its 95th percentile."),
    gold("henry_hub_percentile", summary="Henry Hub is nowhere near its 95th percentile."),
    gold("henry_hub_percentile", summary="Henry Hub would have to climb to its 95th percentile of 4.36 before it looked expensive."),
    gold("freight_history", summary="Freight has not fallen below its 90th percentile line (268.00) since 2026-07-31, 112 days."),
    # ... and the review of 906e707's (25 Nov 2026): a point's value as the subject, a premise corrected after the
    # placement, the past, a question, another point named, a subject that is no one value
    gold("henry_hub_percentile", summary="A price of 4.36 is at the 95th percentile of the three-year window."),
    gold("henry_hub_percentile", summary="Henry Hub's upper tail starts at 4.36, which is at the 95th percentile."),
    gold("henry_hub_percentile", summary="The 90th percentile is 3.90. A price there is at the 90th percentile."),
    gold("futures_crack", summary="Today's 41.13 crack is in the 88th percentile, while 44.98 is at the 90th percentile."),
    gold("wti_positioning", summary="Net length of 15,814 contracts is in the 10th percentile, and 191,531 contracts is at the "
                                    "90th percentile."),
    gold("henry_hub_percentile", summary="The premise that Henry Hub is at its 95th percentile does not hold: it sits at the 66th."),
    gold("henry_hub_percentile", summary="You suggest Henry Hub is at the 95th percentile; the data puts it at the 66th."),
    gold("henry_hub_percentile", summary="The visitor's figure, that Henry Hub is in the 95th percentile, does not match the data: "
                                         "it is in the 66th percentile."),
    gold("freight_history", summary="Freight was in the 90th percentile on 2026-07-31 and is in the 96th now."),
    gold("henry_hub_percentile", summary="Henry Hub was at the 95th percentile? No: it is at the 66th percentile."),
    gold("henry_hub_percentile", summary="The upper quartile is at the 75th percentile."),
    gold("henry_hub_percentile", summary="A stretched market is in the 90th percentile."),
    # B: read as shown, and the glyphs that keep their own meaning
    dict(facts=[wti_up], summary="WTI spot is at $⁸⁸.¹⁰ after rising ¹.²⁰ on the week."),
    dict(facts=[wti], summary="WTI futures are at ８８.１０ USD/bbl."),
    dict(spreads=[gap], summary="Brent spot was 0.62 USD/bbl ｂｅｌｏｗ WTI spot on 2026-11-11."),
    dict(facts=[wti], summary="WTI futures are at 88.1\u200b0 USD/bbl."),
    dict(facts=[power_eur], summary="German day-ahead power was €95.40 per MWh, a price that includes the cost of CO₂ allowances."),
    dict(facts=[power_eur], summary="German day-ahead power was €95.40 per MWh; no carbon price in tCO₂e or CO₂eq is cited."),
    dict(facts=[hh_fact], summary="Henry Hub is at $3.10 per million Btu; no series here is quoted per m³, per ㎡, in °C or in ‰."),
    # notation is kept as written, as d029c9c read it (the review of 906e707): a lowered digit after a letter, a raised
    # digit after a single letter
    gold("wti_30d", summary="No R² is computed here; WTI fell 17.26% over 30 days."),
    gold("wti_30d", summary="Propane (C₃) and condensate (C₅+) are not covered; WTI fell 17.26% over 30 days."),
    gold("wti_30d", summary="Emissions in MTCO₂e or lbCO₂ are not covered; WTI fell 17.26% over 30 days."),
    gold("wti_30d", summary="WTI fell 17.26% over 30 days; the variance σ² is not shown, nor gas in Gm³."),
    # ... and a lowered digit after a chemical symbol that looks like a plain word, or after one letter (an index)
    gold("wti_30d", summary="WTI fell 17.26% over 30 days; As₂O₃, In₂O₃, Na₂CO₃ and H₂SO₄ are not energy series."),
    gold("wti_30d", summary="WTI fell 17.26% over 30 days; no regression on x₁ or log₁₀ of the price is run."),
    # the ellipsis stays one character: NFKC writes it as three full stops, which ended the sentence before the number
    # and took the change's verb from it (the reviewer of live-fixes-2, 25 Nov 2026)
    gold("wti_30d", summary="WTI fell… 17.26% over 30 days, to 89.53 dollars."),
    gold("wti_30d", summary="WTI fell 17.26%… over 30 days, to 89.53 dollars."),
    gold("wti_30d", summary="WTI fell 17.26% over 30 days – to 89.53\u202fdollars, a change of −18.68 dollars."),
    # live item 1 (dropped from this branch): true sentences about changes named by their period, accepted as on d029c9c
    gold("regime_signals", summary="Cushing stocks fell 4.0% on the week."),
    gold("regime_signals", summary="Cushing stocks are down 4% on the week, and 4.05% lower than a week ago."),
    gold("regime_signals", summary="Cushing's 7-day change is -4.05%."),
    gold("regime_signals", summary="Cushing stocks have given up 4.05% over the week."),
    gold("regime_signals", summary="Cushing stocks did not rise; they fell 4.05% over the week."),
    gold("regime_signals", summary="Cushing stocks are not up 4.05% on the week; they are down 4.05%."),
    gold("regime_signals", summary="As refinery runs rose, Cushing stocks fell 4.05% on the week."),
    gold("regime_signals", summary="Even after crude stocks rose, Cushing is 4.05% lower on the week."),
    gold("regime_signals", summary="Rising runs took 4.05% off Cushing stocks on the week."),
    gold("regime_signals", summary="Higher refinery runs pulled Cushing stocks 4.05% lower on the week."),
    gold("regime_signals", summary="Cushing stocks posted a 4.05% weekly draw."),
    gold("regime_signals", summary="Cushing stocks fell more than 4% on the week."),
    gold("eia_weekly_brief", summary="Cushing stocks drew 1.21 million barrels on the week, while crude stocks rose 3.38 million."),
    gold("eia_weekly_brief", summary="US crude stocks rose 3.38 million barrels, gasoline 5.19 million and distillate 1.57 million."),
    gold("eia_weekly_brief", summary="Crude oil stocks were 417,797 thousand barrels, up 3,380 on the week and down 6,358 on the year."),
    gold("eia_weekly_brief", summary="Crude imports fell 1,122 thousand barrels per day on the week, and production rose 19 thousand "
                                     "barrels per day."),
    gold("eia_weekly_brief", summary="Brent rose 28.08 dollars on the year to 92.94, while WTI is 28.02 dollars higher than a year ago."),
    gold("eia_weekly_brief", summary="Regular gasoline gave up 0.19 dollars a gallon on the week."),
    dict(readings=[period_sig], summary="EU oil imports fell 12.3% over three months; OPEC revised its demand view up by 0.13 "
                                        "million barrels a day."),
    dict(readings=[period_rep], summary="US gasoline demand fell 85 thousand barrels per day on the month, and WTI rose 0.42 dollars "
                                        "on the day."),
    # live item 2 (dropped from this branch): comparatives on the right side, and beside them, accepted as on d029c9c
    gold("brent_wti_spread", summary="Brent is $3.41 a barrel dearer than WTI."),
    gold("brent_wti_spread", summary="WTI is $3.41 cheaper than Brent."),
    gold("brent_wti_spread", summary="WTI is 3.41 dollars a barrel less expensive than Brent, and Brent trades 3.41 dollars higher "
                                     "than WTI."),
    gold("brent_wti_spread", summary="WTI at 89.53 is 3.41 dollars cheaper than Brent at 92.94."),
    gold("brent_wti_spread", summary="Brent's 3.41 lower-than-usual premium over WTI is at the 34th percentile."),
    gold("brent_wti_spread", summary="Brent's 3.41 lower-than-usual spread to WTI sits at the 34th percentile."),
    gold("brent_wti_spread", summary="The spread of 3.41 dollars is lower than Brent's usual premium over WTI."),
    gold("brent_wti_spread", summary="The Brent-WTI spread of 3.41 dollars is lower than its 90th percentile of 9.71."),
    gold("brent_wti_spread", "wti_30d", summary="The Brent-WTI spread of 3.41 dollars is lower than WTI's 30-day fall of 18.68 "
                                                "dollars."),
    gold("brent_wti_spread", summary="The spread of 3.41 dollars leaves WTI cheaper than Brent."),
    gold("brent_wti_spread", summary="Brent's premium over WTI narrowed to 3.41 dollars, lower than a year ago."),
    gold("brent_wti_spread", summary="WTI is lower than Brent by 3.41 dollars."),
    gold("futures_spread", summary="WTI futures are 8.94 dollars lower than Brent futures for 2027-01 delivery."),
    # live item 3: a base value with its own date, with none, or written as where a move started
    dict(facts=[wti_far], summary="WTI spot was $139.69 a barrel on 2008-06-27."),
    dict(facts=[wti_far], summary="WTI spot was $89.53 a barrel on 2026-11-17, down 50.16 (35.91%) from $139.69 on 2008-06-27, "
                                  "6717 days earlier."),
    dict(facts=[wti_far], summary="As of 2026-11-17, WTI had fallen from 139.69 to 89.53."),
    dict(facts=[wti_far], summary="WTI is 89.53 on 2026-11-17, compared with 139.69 on 2008-06-27."),
    dict(facts=[wti_far], summary="WTI was 139.69, and on 2026-11-17 it was 89.53."),
    dict(facts=[wti_far], summary="WTI's 2008-06-27 price was 139.69 and its 2026-11-17 price 89.53."),
    dict(facts=[wti_far], summary="As of 2026-11-17, the starting level was 139.69."),
    dict(facts=[wti_far44], summary="WTI spot was $44.60 a barrel."),
    gold("wti_30d", summary="As of 2026-11-17, WTI was 89.53, and 30 days earlier it was 108.21."),
    gold("wti_30d", summary="As of 2026-11-17, WTI was 108.21 last month and 89.53 now."),
    gold("cushing_4w", summary="Cushing stocks fell to 26,147 thousand barrels on 2026-11-13 (27,594)."),
    gold("us_crude_yoy", summary="US crude stocks were 424.16 million barrels on 2025-11-14 and 417.8 million on 2026-11-13."),
    dict(facts=[wti_far], summary="Eighteen years before 2026-11-17, WTI was 139.69."),
    gold("us_crude_yoy", summary="A year before 2026-11-13, US crude stocks were 424,155 thousand barrels."),
    # the review of bb2c261 (25 Nov 2026): true sentences each live rule refused there, accepted by d029c9c; item 3
    # now judges only a plain statement (es_agent/prose.py _plainly_stated), and items 1 and 2 were dropped. Each is
    # also kept as a caveat (main).
    *RIGHT_BB2C261,
    # the review of 89ab3ad (25 Nov 2026), the same way
    *RIGHT_89AB3AD,
    # the review of 7510ed6 (25 Nov 2026): item 3 reads one sentence across "U.S.", the same way
    *RIGHT_7510ED6,
]

# idea 179 (23 Dec 2026): WTI managed money net, a net short on both days. It shrank from 5,920 to 645 (the position
# rose 5,275, or 89.1% of its size), and the other way round it grew from 645 to 5,920 (817.8%).
def _net(base: float, latest: float) -> SeriesFact:
    return SeriesFact(series_id="CFTC.WTI.MM_Net", name="WTI Crude Oil: Managed Money Net", units="contracts", latest_period=dt.date(2026, 12, 16),
                      latest_value=latest, lookback_days=7, base_period=dt.date(2026, 12, 8), base_value=base, change_abs=latest - base,
                      change_pct=round((latest - base) / abs(base) * 100, 6))


short_shrank, short_grew, long_fell = _net(-5920.0, -645.0), _net(-645.0, -5920.0), _net(5920.0, 645.0)
crossed = _net(-645.0, 500.0)     # a net short that became a net long: no one short to speak of, nothing is turned
short_funds = Reading(key="positioning:wti", title="WTI crude (NYMEX): managed-money positioning", period=dt.date(2026, 12, 16), units="contracts",
                      series_ids=["CFTC.WTI.MM_Net"], values={"managed_money_net": -645.0, "net_change_on_week": 5275.0, "net_percentile": 6.8},
                      value_units={"managed_money_net": "contracts", "net_change_on_week": "contracts"})

WRONG = [  # (what is wrong, the answer); every one must be rejected
    ("L1: a value key's years written as a quantity", dict(readings=[seas_years], summary="WTI will hit 2021 to 2025 by spring.")),
    ("a value key's years after 'covers' with a unit: a quantity", dict(readings=[seas_years],
        summary="The build covers 2021 to 2025 thousand barrels of the gap.")),
    ("a value key's years after 'spans' with a unit: a quantity", dict(readings=[seas_years], summary="WTI spans 2021 to 2025 dollars a barrel.")),
    ("a value key's years after 'covers' with a unit no list names", dict(readings=[seas_years], summary="Storage covers 2021 to 2025 TWh of demand.")),
    ("a value key's years after 'are' with a unit", dict(readings=[seas_years], summary="Stocks are 2021 to 2025 thousand barrels.")),
    ("a value key's ONE year after 'covers': only a range is freed there", dict(readings=[seas_years], summary="The build covers 2025 of the gap.")),
    # a quantity said as a span: no noun that has years before the word (the tester's L1, 30 Dec 2026)
    ("a value key's years after 'were', of stocks", dict(readings=[seas_years], summary="Stocks were 2021 to 2025, so storage is tight.")),
    ("a value key's years after 'are', of inventories", dict(readings=[seas_years], summary="Inventories are 2021 to 2025 and falling.")),
    ("a value key's years after 'is', of a price", dict(readings=[seas_years], summary="WTI is 2021 to 2025 as of today.")),
    ("a value key's years after 'covers', of a build", dict(readings=[seas_years], summary="The build covers 2021 to 2025 for the week.")),
    ("a value key's years after 'were': the noun stands in the sentence before", dict(readings=[seas_years],
        summary="The comparison uses five years. Stocks were 2021 to 2025, so storage is tight.")),
    # ... and with the noun there, the other two guards alone: the phrase must end with the range, and "over" is no range word
    ("a value key's years after 'covers', of a comparison, with a unit", dict(readings=[seas_years],
        summary="The comparison covers 2021 to 2025 TWh of demand.")),
    ("a value key's years after 'over', of a comparison", dict(readings=[seas_years], summary="The comparison stood over 2021 to 2025.")),
    ("a value key's years after 'over': a quantity", dict(readings=[seas_years], summary="Stocks stood over 2021 to 2025.")),
    ("L1: a value key's year after 'reach'", dict(readings=[seas_years], summary="Brent could reach 2025 next year.")),
    ("L1: a value key's year after 'to'", dict(readings=[seas_years], summary="US crude stocks could fall to 2021.")),
    ("L1: p95's 95 with a currency word", dict(readings=[hh_pct], summary="Henry Hub could hit 95 dollars.")),
    ("L1: a bare 95 taken from the key p95", dict(readings=[hh_pct], summary="Henry Hub will reach 95 within weeks.")),
    ("L1: a bare 25 taken from the key p25", dict(readings=[hh_pct], summary="Henry Hub could drop to 25 next month.")),
    ("L1: a year taken from a series id (NYMEX.WTI.2027-01.D)", dict(readings=[wti27], summary="WTI could reach 2027 by the spring.")),
    ("L1: the 500 of the S&P 500's title, away from its name", dict(readings=[spx], summary="Brent could fall to 500.")),
    ("L2: a percentile written as money, USD and a space before it", dict(readings=[hh_pct], summary="Henry Hub trades at USD 65.93.")),
    ("L2: a percentile written as money, EUR and a space before it", dict(readings=[hh_pct], summary="Henry Hub trades at EUR 65.93.")),
    ("L2: a percentile written as money, $ and a space before it", dict(readings=[hh_pct], summary="Henry Hub trades at $ 65.93.")),
    ("LF1: the seasonal window of 5 years written as a market figure",
     dict(readings=[seasonal5], summary="US crude stocks could fall 5 next week.")),
    ("LF1: the percentile window of 3 years written as a market figure",
     dict(readings=[hh_obs], summary="Henry Hub could fall 3 next week.")),
    ("LF1: the count of 747 observations written as a price", dict(readings=[hh_obs], summary="Henry Hub could reach 747 by summer.")),
    ("LF1: a count of observations given the noun points, read as an index level",
     dict(readings=[hh_obs], summary="Henry Hub could fall 747 points.")),
    ("LF2: a percentile written as money, the euro sign and a space", dict(readings=[hh_pct], summary="Henry Hub trades at € 65.93.")),
    ("LF2: a percentile written as money, the pound sign glued", dict(readings=[hh_pct], summary="Henry Hub trades at £65.93.")),
    ("LF2: a dollar price written in euros", dict(facts=[hh_fact], summary="Henry Hub is at EUR 3.10 per million Btu.")),
    ("LF2: a dollar price written with the euro sign", dict(facts=[hh_fact], summary="Henry Hub is at €3.10 per million Btu.")),
    ("LF2: a dollar price written in Canadian dollars", dict(facts=[hh_fact], summary="Henry Hub is at C$ 3.10 per million Btu.")),
    ("LF2: a dollar price written in pounds", dict(facts=[brent], summary="Brent futures settled at £93.07 a barrel on 2026-11-17.")),
    ("LF2: a euro price written in dollars", dict(facts=[power_eur], summary="German day-ahead power was $95.40 per MWh.")),
    ("a date that differs from the code-written history sentence",
     dict(readings=[freight], summary="Freight is at the 96th percentile and has been above the 90th percentile line since 2026-01-05, 110 days.")),
    ("an invented year",
     dict(readings=[freight], summary="Freight is at the 96th percentile of 3 years, the highest since 2014.")),
    ("an invented quantity written with a thousands separator, which used to read as a year",
     dict(facts=[stocks], summary="US crude stocks are 414,417 thousand barrels, a build of 2,000 thousand barrels on the week.")),
    ("an invented price in the range of years",
     dict(facts=[brent], summary="Brent is at 93.07 USD/bbl; gasoil is near 2050 dollars per tonne.")),
    ("a positioning change given the opposite direction",
     dict(readings=[funds], summary="Funds cut their net long in WTI by 12,000 contracts to 151,200, percentile 6.8 over 156 weeks.")),
    ("a spread with its sign flipped",
     dict(spreads=[gap], summary="Brent spot was 0.62 USD/bbl above WTI spot on 2026-11-11: 87.48 against 88.10.")),
    ("a percentage quoted as dollars, and a count of days quoted as a price move",
     dict(facts=[wti_up], summary="WTI rose 1.38 USD/bbl on the week, and is up 7 dollars on the month.")),
    ("a fabricated number in a caveat",
     dict(facts=[brent], summary="Brent futures are at 93.07 USD/bbl.",
          caveats=["Brent was about 4.75 USD/bbl above Dubai and 31% above its level a year ago."])),
    ("a small value off by half",
     dict(facts=[margin], summary="The margin is 0.03 USD/gal.")),
    ("a fall claimed for a rise, with a level word elsewhere in the sentence",
     dict(facts=[wti_up], summary="WTI fell 1.20 USD/bbl on the week to 88.10, still above 86.90.")),
    ("a fall claimed for a rise, with 'more' elsewhere",
     dict(facts=[wti_up], summary="WTI fell 1.20 USD/bbl on the week to 88.10, more than Brent did.")),
    ("a fall claimed for a rise, with a build mentioned",
     dict(facts=[wti_up], summary="WTI dropped 1.20 USD/bbl on the week to 88.10 as stocks built.")),
    ("a date written in words",
     dict(readings=[freight], summary="Freight is at the 96th percentile and has been high since 30 July.")),
    ("a quarter",
     dict(readings=[freight], summary="Freight is at the 96th percentile, its highest since Q1.")),
    ("a count of lines that is not a count",
     dict(readings=[freight], summary="Freight is at the 96th percentile after 31 days above the line.")),
    ("a curve gap pointing the wrong way",
     dict(readings=[curve], summary="Brent M1 is 14.55 below M12.")),
    ("stocks on the wrong side of their average",
     dict(readings=[curve], summary="US crude stocks are 4.47% above the five-year average.")),
    ("a verb that is on no list (slid), for a rise",
     dict(facts=[wti_up], summary="WTI slid 1.20 USD/bbl on the week to 88.10.")),
    ("another unlisted verb, on the percentage",
     dict(facts=[wti_up], summary="WTI tumbled 1.38% on the week.")),
    ("'unchanged' for a rise",
     dict(facts=[wti_up], summary="WTI was unchanged on the week at 88.10 USD/bbl.")),
    ("a premium given to the wrong side",
     dict(spreads=[fut], summary="WTI trades at a premium of 8.42 USD/bbl to Brent: 84.65 against 93.07.")),
    ("a curve's shape denied",
     dict(readings=[brent_curve], summary="The Brent curve is not in backwardation: M1 is 93.07 and M12 is 77.26.")),
    ("the wrong shape, with the right word used about another market",
     dict(readings=[brent_curve], summary="The Brent curve is in contango, M1 93.07 against M12 77.26, unlike the backwardation in WTI.")),
    ("flattened where the reading says steepened",
     dict(readings=[brent_curve], summary="The Brent curve is in backwardation and has flattened over the week.")),
    ("a high percentile called low",
     dict(readings=[freight], summary="Tanker freight is at 31.40, percentile 96 of 3 years, which is near the low end of its range.")),
    ("a fabricated number glued to a currency code",
     dict(facts=[brent], summary="Brent futures settled at USD97.72 a barrel.")),
    ("a fabricated number behind an abbreviation",
     dict(facts=[brent], summary="Brent futures settled at c.97.72 a barrel.")),
    ("a number spelled out",
     dict(facts=[brent], summary="Brent futures are near ninety-eight dollars a barrel.")),
    ("a true number with an invented scale",
     dict(facts=[brent], summary="Brent futures are at 93.07 million dollars.")),
    ("a true number in the wrong scale",
     dict(facts=[stocks], summary="US crude stocks are 414,417 million barrels.")),
    ("a true number in the wrong unit",
     dict(facts=[brent], summary="Brent is 93.07 dollars per tonne.")),
    ("a true value given today's date",
     dict(facts=[brent], summary="Brent futures settled at 93.07 USD/bbl on 2026-11-18.")),
    ("a bare year that is the year of a returned date",
     dict(readings=[freight], summary="Freight is at 31.40, its highest level since 2026.")),
    ("a wrong date in a caveat",
     dict(facts=[brent], summary="Brent futures are at 93.07 USD/bbl.", caveats=["The last report was released on 2026-10-02."])),
    ("a price misquoted by 5%",
     dict(facts=[brent], summary="Brent futures are at 97.72 USD/bbl.")),
    ("falling words only, when every change is a rise",
     dict(facts=[wti_up], summary="WTI fell 1.20 USD/bbl on the week to 88.10.")),
    # the adversary, 21 Nov 2026
    ("a number from a reading's text given a unit no cited series is in (the text's numbers took no unit test)",
     dict(readings=[freight], summary="Freight is at the 96th percentile, above its line of 25.10 million barrels.")),
    ("a ten-year average no reading computed", dict(facts=[stocks],
     summary="US crude stocks are 414,417 thousand barrels, a record high, roughly double their ten-year average.")),
    ("a three-year seasonal average called five-year", dict(readings=[seasonal3],
     summary="US crude stocks are 417,797 thousand barrels against a five-year average of 434,167.")),
    ("a three-year seasonal average called ten-year", dict(readings=[seasonal3],
     summary="Stocks of 417,797 thousand barrels are below the ten-year average of 434,167.")),
    ("a number that stands only in a server reading's text", dict(readings=[report],
     summary="Regular gasoline moved 2.2 sigma to 3.81 dollars per gallon.")),
    # A true number written with another true number's unit (David, 21 Nov 2026: "we should try to fix this").
    # Until then each was true somewhere in the answer and the sentence passed; a number now matches a value in the
    # unit it is written with.
    ("a report's price change written as a stock in million barrels",
     dict(readings=[report], summary="Gasoline stocks were 0.19 million barrels on the week.")),
    ("a stock written in dollars a gallon", dict(readings=[report], summary="Gasoline cost 215.9 dollars a gallon.")),
    ("a stock in thousand barrels written as million barrels", dict(facts=[stocks], summary="US crude stocks are 414,417 million barrels.")),
    ("a price written in thousand barrels", dict(facts=[wti_up], summary="WTI spot is 88.10 thousand barrels.")),
    ("a fund position in contracts written in dollars", dict(readings=[funds], summary="Managed money is net long $151,200.")),
    ("a percent written for a price", dict(facts=[wti], summary="WTI futures are at 88.10%.")),
    # the adversary's held-out unit cases that passed the first cut (round 4)
    ("a stock in thousand barrels written as barrels (U06: a thousandfold error)",
     dict(facts=[stocks], summary="Crude stocks excluding the SPR were 414,417 barrels.")),
    ("a rate in thousand barrels a day written as a stock (U10)",
     dict(facts=[SeriesFact(series_id="PET.WCRIMUS2.W", name="US crude imports", units="Thousand Barrels per Day",
                            latest_period=dt.date(2026, 11, 13), latest_value=5576.0)],
          summary="Crude imports were 5,576 thousand barrels in storage.")),
    # units glued to the number (the adversary, round 5, finding 17)
    ("a percent written as a rate glued to the number", dict(
        readings=[report.model_copy(update={"values": {**report.values, "Refinery utilisation.value": 95.7},
                                            "value_units": {**report.value_units, "Refinery utilisation.value": "Percent"}})],
        summary="Refinery runs were 95.7mb/d.")),
    ("a price change written as a stock glued to the number", dict(readings=[report], summary="Gasoline stocks were 0.19mb.")),
    ("a stock in thousand barrels written as barrels glued to the number", dict(facts=[stocks], summary="Crude stocks were 414,417bbl.")),
    # round 6 (finding 18): a currency glued in front is money and is tested; unknown glued letters are refused
    ("a price per gallon written per barrel with USD glued in front", dict(readings=[report], summary="Diesel cost USD3.81 a barrel.")),
    ("a price per barrel written per gallon with USD glued in front", dict(facts=[wti], summary="WTI futures were USD88.10/gal.")),
    ("a percent written as a rate in a unit no rule reads", dict(
        readings=[report.model_copy(update={"values": {**report.values, "Refinery utilisation.value": 95.7},
                                            "value_units": {**report.value_units, "Refinery utilisation.value": "Percent"}})],
        summary="Refinery runs were 95.7MMbbl/d.")),
    ("a price change written in a unit no rule reads", dict(readings=[report], summary="Gasoline stocks were 0.19mmb.")),
    ("a percent written as a rate, rescued by an unlabelled copy of the number (U08)",
     dict(readings=[report.model_copy(update={"values": {**report.values, "Refinery utilisation.value": 95.7, "metric.refinery_util": 95.7},
                                              "value_units": {**report.value_units, "Refinery utilisation.value": "Percent"}})],
          summary="Refinery runs were 95.7 million barrels a day.")),
    # round 3 of the adversary
    ("the 8 of a 1.8-sigma move written as a stock change (a digit of a decimal is not a name)",
     dict(readings=[signals_r], summary="US crude stocks fell by 8 million barrels on the week.")),
    ("the 12 of a 12-month curve written as a price (a hyphen term's number, written without its hyphen)",
     dict(readings=[signals_r], summary="Brent rose $12 a barrel.")),
    ("a snapshot metric that rose, said to have fell",
     dict(readings=[signals_r], summary="The opec call qoq change fell by 0.55.")),
    # 24 Nov 2026: a reading's thousand-barrel values may be written in million barrels, and a server text's
    # parameter (week=46) may be quoted. These keep both doors narrow.
    ("a thousand-barrel stock converted to million barrels but written as thousand",
     dict(readings=[seasonal5], summary="US crude stocks stand at about 417.8 thousand barrels.")),
    ("a thousand-barrel stock written with its own digits in million barrels",
     dict(readings=[seasonal5], summary="US crude stocks stand at 417,797 million barrels.")),
    ("a server text's week number given a unit",
     dict(readings=[seasonal5], summary="US crude stocks fell by 46 thousand barrels on the week.")),
    ("a server text's week number given as a percent",
     dict(readings=[seasonal5], summary="US crude stocks are 46 percent below their five-year average.")),
    # 24 Nov 2026, after the sweep: "stretched" takes its side word, a usual change needs no direction word, and a
    # fact's year-ago level and change may be written in million barrels. These keep the three doors narrow.
    ("funds stretched long, where the percentile is low",
     dict(readings=[watch], summary="Funds are stretched long in natural gas, at the 1.9 percentile of three years.")),
    ("a usual build called a draw",
     dict(readings=[evidence], summary="US crude stocks built 5,280 thousand barrels over four weeks, against a usual draw of 5,492.")),
    ("a year-ago stock converted to million barrels but written as thousand",
     dict(facts=[stocks_yoy], summary="US crude stocks were 427.58 thousand barrels a year earlier.")),
    ("a fall over the year, converted to million barrels, called a rise",
     dict(facts=[stocks_yoy], summary="US crude stocks were 417,797 thousand barrels, down 2.29% on the year, though up 9.8 million "
                                      "barrels since the base week.")),
    ("a usual draw written bare beside a build, so the reader carries 'build' over",
     dict(readings=[evidence_draw], summary="US crude stocks built 5,280 thousand barrels over four weeks, against a usual 5,492.")),
    # the adversary's verdict on 78e1c12 (3a): in EIA's usage M is a thousand, so each of these says 417.8 thousand
    ("a converted figure in Mbbl", dict(readings=[seasonal5], summary="US crude stocks stand at about 417.8 Mbbl.")),
    ("a converted figure in mbbl, a unit word not read", dict(readings=[seasonal5], summary="US crude stocks stand at about 417.8 mbbl.")),
    ("a converted figure in kbbl", dict(readings=[seasonal5], summary="US crude stocks stand at about 417.8 kbbl.")),
    ("a converted figure in Mb", dict(readings=[seasonal5], summary="US crude stocks stand at about 417.8 Mb.")),
    ("a converted figure glued to Mb", dict(readings=[seasonal5], summary="US crude stocks stand at about 417.8Mb.")),
    ("a converted figure in M barrels", dict(readings=[seasonal5], summary="US crude stocks stand at about 417.8 M barrels.")),
    ("a fact's converted year-ago level in Mbbl", dict(facts=[stocks_yoy], summary="US crude stocks were 427.6 Mbbl a year earlier.")),
    ("a converted figure written bare beside a thousand-barrel one",
     dict(facts=[stocks_yoy], summary="US crude stocks are 417,797 thousand barrels, against 427.6 a year earlier.")),
    # (3b): a server text's week=46 is a phrase, never a quantity
    ("week=46 as a count of weeks", dict(readings=[seasonal5], summary="US crude stocks have fallen for 46 weeks.")),
    ("week=46 as a count of times", dict(readings=[seasonal5], summary="US crude stocks fell 46 times in a row.")),
    ("week=46 as a hyphenated window", dict(readings=[seasonal5], summary="US crude stocks are at a 46-week low.")),
    ("week=46 as a gap to the average", dict(readings=[seasonal5], summary="US crude stocks are 46 below their five-year average.")),
    ("week=46 as a rank", dict(readings=[seasonal5], summary="US crude stocks rank 46th against the last five years.")),
    ("week=46 as a change, beside the phrase", dict(readings=[seasonal5], summary="US crude stocks rose 46 in week 46.")),
    # (3c): a decimal parameter names nothing
    ("the whole part of a decimal parameter, as a count", dict(readings=[signals_z], summary="The crack signal has fired 3 times.")),
    # the adversary's round 2 on aeddce6: "stretched short" must not excuse a plain high word, and week=46 is a week
    # of the year, not a count of weeks
    ("a low percentile called high, beside 'stretched short'",
     dict(readings=[watch], summary="Funds are high and stretched short in natural gas at the 1.9 percentile.")),
    ("a low percentile called elevated, beside 'stretched short'",
     dict(readings=[funds], summary="Managed money in WTI is stretched short and elevated, at the 6.8th percentile.")),
    ("a high percentile called stretched short", dict(readings=[freight], summary="Tanker freight is stretched short, at percentile 96 of 3 years.")),
    # idea 207 (the adviser's question 131, 23 Dec 2026): the server's key m1_m12 holds M12 minus M1, and a gap written
    # as "second minus first" with the figure of "first minus second" passed every check
    ("the curve's gap the wrong way round, the adviser's sentence: M1 minus M12 with the figure of M12 minus M1",
     dict(readings=[signals_r], summary="Brent is in steep backwardation, with M1 minus M12 at -15.26 dollars a barrel, against a -10 threshold.")),
    ("the same in other words: the front month minus M12 is -15.26",
     dict(readings=[signals_r], summary="The front month minus M12 is -15.26, below the -10 threshold.")),
    ("the server's gap as a level on the wrong side: M12 above M1",
     dict(readings=[signals_r], summary="M12 is 15.26 above M1, below the -10 threshold of the curve metric.")),
    ("a reading's own gap the wrong way round: M12 minus M1 with the figure of M1 minus M12",
     dict(readings=[brent_curve], summary="The Brent curve is backwardated: M12 minus M1 is 15.81.")),
    ("and with the unit before the figure: M12 minus M1 of $15.81",
     dict(readings=[brent_curve], summary="The Brent curve is backwardated, M12 minus M1 of $15.81 a barrel.")),
    ("a spread the wrong way round: WTI minus Brent with the figure of Brent minus WTI",
     dict(spreads=[gap], summary="WTI minus Brent is -0.62 dollars a barrel.")),
    ("a gap of a week earlier the wrong way round",
     dict(readings=[brent_curve], summary="The Brent curve is backwardated: M1 minus M12 is 15.81, and M12 minus M1 was 13.60 a week earlier.")),
    ("idea 179, the short shrank and the sentence says it grew", dict(facts=[short_shrank], summary="The net short in WTI rose by 5,275 contracts to 645 contracts.")),
    ("idea 179, the short shrank and the sentence says it grew", dict(facts=[short_shrank], summary="The net short in WTI rose 89.1% on the week.")),
    ("idea 179, the short shrank and the sentence says it grew", dict(facts=[short_shrank], summary="Managed money's net short in WTI widened by 5,275 contracts.")),
    ("idea 179, the short shrank and the sentence says it grew", dict(facts=[short_shrank], summary="Managed money's net short in WTI widened by 89.1%.")),
    ("idea 179, the short shrank and the sentence says it grew", dict(facts=[short_shrank], summary="Funds raised their net short in WTI by 89.1%.")),
    ("idea 179, the short shrank and the sentence says it grew", dict(facts=[short_shrank], summary="The net short in WTI is up 89.1% on the week.")),
    ("idea 179, the position rose and the sentence says it fell", dict(facts=[short_shrank], summary="The net position in WTI fell 89.1%.")),
    ("idea 179, the short grew and the sentence says it shrank", dict(facts=[short_grew], summary="The net short in WTI fell by 5,275 contracts.")),
    ("idea 179, the short grew and the sentence says it shrank", dict(facts=[short_grew], summary="The net short in WTI fell 817.8% on the week.")),
    ("idea 179, the short grew and the sentence says it shrank", dict(facts=[short_grew], summary="Managed money's net short in WTI narrowed by 817.8%.")),
    ("idea 179, a net short of a negative number", dict(facts=[short_shrank], summary="The net position in WTI rose 5,275 contracts to a net short of -645 contracts.")),
    ("idea 179, a net LONG that fell is not turned round: the long did not grow", dict(facts=[long_fell], summary="The net long in WTI rose by 5,275 contracts.")),
    ("idea 179, the reading's change read as a rise of the short (the public answer of 22 Dec)", dict(readings=[short_funds], summary="Managed money was net short 645 WTI contracts, a rise of 5,275.")),
    # the rule for the summary as a whole had no case of its own: every wrong sentence above quotes its change, and the
    # rule for a quoted change refuses it first (a planted mistake that switched this rule off stayed green, 24 Dec 2026)
    ("a direction word against every change in the facts, with no change quoted", dict(facts=[wti_up], summary="WTI spot fell on the week, to $88.10 per barrel.")),
    ("week=46 as the 46th week of a decline", dict(readings=[seasonal5], summary="US crude stocks are in their 46th week of decline.")),
    ("week=46 as week 46 of a decline", dict(readings=[seasonal5], summary="US crude stocks are in week 46 of their decline.")),
    # A later month by its place, and the far end of the curve (an independent tester, 1 Jan 2027): none of these was
    # judged before, and each tells the reader the curve slopes the other way. M1 93.07, M12 77.26, M1 minus M2 1.41.
    ("the front month below the twelfth month, with the bracket that says how the gap is worked out",
     dict(readings=[brent_curve], summary="The front month sits 15.81 dollars below the twelfth month (M1 minus M12).")),
    ("the front month below the twelfth month", dict(readings=[brent_curve], summary="The front month sits 15.81 dollars below the twelfth month.")),
    ("M1 below the twelfth month", dict(readings=[brent_curve], summary="M1 is 15.81 dollars below the twelfth month.")),
    ("the front month below the back of the curve", dict(readings=[brent_curve], summary="The front month is 15.81 dollars below the back of the curve.")),
    ("the prompt contract below the far end", dict(readings=[brent_curve], summary="The prompt contract trades 15.81 below the far end of the curve.")),
    ("the front month below the deferred contract", dict(readings=[brent_curve], summary="The front month is 15.81 below the deferred contract.")),
    ("the front month below the second month", dict(readings=[brent_curve], summary="The front month is 1.41 dollars below the second month.")),
    ("the second gap right and the gap to the twelfth month wrong, in one sentence",
     dict(readings=[brent_curve], summary="The front month is 1.41 above the second month and 15.81 below the twelfth month.")),
    ("the front month below the back of the curve, on a reading that holds the months between",
     dict(readings=[brent_curve_whole], summary="The front month is 15.81 dollars below the back of the curve.")),
    ("the server's own gap, M12 minus M1 of -15.26: the front month below the back of the curve",
     dict(readings=[signals_r], summary="The front month is 15.26 below the back of the curve.")),
    ("the server's own gap: the twelfth month above the front month",
     dict(readings=[signals_r], summary="The twelfth month is 15.26 above the front month.")),
    # the step over "minus" is for a name on BOTH sides of it (the tester's review of 7107798, 1 Jan 2027): here M12 is
    # what "below" points at, and the first form stepped over it
    ("the front month below M12, with a 'minus' after the name that is no second name",
     dict(readings=[brent_curve], summary="The front month is 15.81 dollars below M12 (minus nothing for carry).")),
    # a reading that has the gap and not the months: the evidence on tightness, behind the question that began this
    ("the front month below the back of the curve, on a reading with the gap and no months",
     dict(readings=[curve], summary="The Brent front month sits 14.55 dollars below the back of the curve.")),
    ("the gap of a week earlier, the front month below the back of the curve",
     dict(readings=[brent_curve], summary="A week earlier the front month was 13.60 below the back of the curve.")),
    ("'back' made the curve's by the word before it alone: 'below the back'", dict(readings=[brent_curve], summary="The front month is 15.81 dollars below the back.")),
    # a percent with nothing named after it is judged by what the sentence is about, and "far" here is an adverb: the
    # sentence is about the front month, which is higher
    ("a percent said of the front month, with 'so far' before the figure",
     dict(readings=[brent_curve_pct], summary="The front month is so far 16.99 percent lower.")),
    ("'back' made the curve's by the word after it: 'below back months'", dict(readings=[brent_curve], summary="The front month is 15.81 dollars below back months.")),
    # spot against its own future (the release gate of 1 Jan 2027; the tester's 24 sentences): none of these was judged
    ("spot Brent below its futures", dict(readings=[spot_beside], summary="Spot Brent was 0.91 below its futures.")),
    ("spot Brent below its own futures", dict(readings=[spot_beside], summary="Spot Brent was 0.91 below its own futures.")),
    ("spot Brent below its futures contract", dict(readings=[spot_beside], summary="Spot Brent was 0.91 below its futures contract.")),
    ("spot WTI below its futures price", dict(readings=[spot_beside], summary="Spot WTI was 2.54 below its futures price.")),
    ("both below, the second by 'its own'", dict(readings=[spot_beside], summary="Spot Brent sat 0.91 below its futures and spot WTI 2.54 below its own.")),
    ("the future above its own spot price, where 'own' stands before the other side's name",
     dict(readings=[spot_beside], summary="Brent futures were 0.91 above their own spot price.")),
    ("the WTI future above its own spot", dict(readings=[spot_beside], summary="The WTI future sat 2.54 above its own spot price.")),
    ("the first right and the second wrong, by 'its own'", dict(readings=[spot_beside], summary="Spot Brent sat 0.91 above its futures and spot WTI 2.54 below its own.")),
    ("the twelfth month minus the front month with the figure of M1 minus M12",
     dict(readings=[brent_curve], summary="The Brent curve is backwardated: the twelfth month minus the front month is 15.81 dollars.")),
]

RIGHT = [  # correct prose that the rules must not reject
    # L1 and L2 (24 Nov 2026): a name's number beside its own name, a percentile point as its percentile, a currency
    # written before a true price with a space
    dict(readings=[hh_pct], summary="Henry Hub's 95th percentile over 5 years is 6.90, and its 5th percentile 2.10."),
    dict(readings=[spx], summary="The S&P 500 is at the 99.1 percentile of 3 years."),
    dict(facts=[brent], summary="Brent futures settled at USD 93.07 a barrel on 2026-11-17."),
    dict(facts=[brent], summary="Brent futures settled at $ 93.07 a barrel on 2026-11-17."),
    # the adversary's three remaining items (242042f1): a window with its noun, each currency where it is the value's own
    dict(readings=[seasonal5], summary="US crude stocks are below their average for the week over the last 5 years."),
    dict(readings=[hh_obs], summary="Henry Hub is at the 65.93 percentile of 747 observations over 3 years."),
    dict(readings=[hh_obs], summary="Henry Hub is at the 65.93 percentile of 747 data points over 3 years."),
    dict(readings=[hh_obs], summary="Over a 3-year window Henry Hub sits at the 65.93 percentile."),
    dict(facts=[hh_fact], summary="Henry Hub is at USD 3.10 per million Btu."),
    dict(facts=[hh_fact], summary="Henry Hub is at $3.10 per million Btu."),
    dict(facts=[power_eur], summary="German day-ahead power was €95.40 per MWh."),
    dict(facts=[power_eur], summary="German day-ahead power was EUR 95.40 per MWh."),
    dict(facts=[power_eur], summary="German day-ahead power was 95.40 euros per MWh."),
    dict(readings=[seas_years], summary="The comparison uses five earlier years (2021 to 2025)."),
    dict(readings=[seas_years], summary="The comparison uses the same week in 2021 to 2025."),
    # a range of years after a word that says what a comparison takes in (the gate of 30 Dec 2026, EU gas storage)
    dict(readings=[seas_years], summary="The 5-year comparison covers 2021 to 2025 only."),
    dict(readings=[seas_years], summary="The comparison spans 2021-2025."),
    dict(readings=[seas_years], summary="Across 2021 to 2025 the same week was higher each time."),
    dict(readings=[seas_years], summary="The five earlier years compared are 2021 to 2025."),
    dict(readings=[seas_years], summary="The comparison covers 2021 to 2025 (five years)."),
    dict(readings=[seas_years], summary="The comparison spans 2021 to 2025, and stocks are below that range."),
    dict(readings=[seas_years], summary="Stocks are below the 2021-2025 range, at 417,797 thousand barrels."),
    dict(readings=[seas_years], summary="Stocks were 424,155 thousand barrels in 2025 and 434,020 in 2021."),
    # the adversary's P11 (23 Nov 2026): both were refused until 24 Nov
    dict(readings=[seasonal5], summary="US crude stocks stand at about 417.8 million barrels, below the five-year average for "
                                       "the week of 433,637.2 thousand barrels."),
    dict(readings=[seasonal5], summary=seasonal5.context),
    dict(facts=[wti_up], summary="WTI rose 1.20 USD/bbl (1.38%) over 7 days to 88.10 on 2026-11-17, from 86.90 on 2026-11-10."),
    dict(facts=[wti_up], summary="WTI was 88.10 USD/bbl on 2026-11-17, up 1.20 from 86.90, still below Brent.", caveats=["One week of data only."]),
    dict(spreads=[gap], summary="Brent spot was 0.62 USD/bbl below WTI spot on 2026-11-11: 87.48 against 88.10."),
    dict(spreads=[gap], summary="WTI spot was 0.62 USD/bbl above Brent spot on 2026-11-11."),
    dict(readings=[funds], summary="Funds added 12,000 contracts on the week, taking their net long to 151,200, percentile 6.8 of 156 weeks."),
    dict(readings=[freight], summary="Freight is at the 96th percentile of 3 years and has been above the 90th percentile line since 2026-07-30, 110 days."),
    dict(readings=[curve], summary="Brent M1 is 14.55 above M12, and US crude stocks are 4.47% below the five-year average."),
    dict(readings=[curve], summary="M12 is 14.55 below M1 on the Brent curve."),
    dict(facts=[stocks], summary="US crude stocks were 414,417 thousand barrels on 2026-11-13."),
    dict(facts=[wti_up], summary="The change over 7 days was +1.20 USD/bbl, to 88.10."),
    dict(facts=[stocks, brent], summary="No spread is given: one is a price in dollars per barrel and the other is reported in thousand barrels."),
    dict(spreads=[fut], summary="Brent trades at a premium of 8.42 USD/bbl to WTI for 2027-01 delivery: 93.07 against 84.65."),
    dict(spreads=[fut], summary="The spread is 8.42 USD/bbl, percentile 96.4 of 3 years; the previous spell above the line ended 117 days earlier."),
    dict(readings=[brent_curve], summary="The Brent curve is in backwardation, not contango: M1 93.07 against M12 77.26, and it has steepened over the week."),
    dict(readings=[freight], summary="Tanker freight is at 31.40, percentile 96 of 3 years, near the high end of its range."),
    dict(readings=[report], summary="Regular gasoline fell 0.19 to 3.81 dollars per gallon; total gasoline stocks are 215.9 million barrels."),
    dict(readings=[seasonal3], summary="US crude stocks are 417,797 thousand barrels against a three-year average of 434,167."),
    dict(readings=[seasonal3], summary="Over 36 months of the same week, the average was 434,167 thousand barrels."),
    # the unit rule must let each number keep its own unit
    dict(facts=[stocks], summary="US crude stocks are 414,417 thousand barrels."),
    dict(facts=[SeriesFact(series_id="PET.WCRIMUS2.W", name="US crude imports", units="Thousand Barrels per Day",
                           latest_period=dt.date(2026, 11, 13), latest_value=5576.0)],
         summary="Crude imports were 5,576 thousand barrels a day, or 5,576 thousand barrels daily."),
    dict(facts=[SeriesFact(series_id="PET.WCRIMUS2.W", name="US crude imports", units="Thousand Barrels per Day",
                           latest_period=dt.date(2026, 11, 13), latest_value=5576.0)], summary="Crude imports were 5,576kb/d."),
    dict(readings=[report], summary="Total gasoline stocks are 215.9mb and regular gasoline is $3.81/gal."),
    dict(facts=[wti], summary="WTI futures were USD88.10 a barrel, and the M1 contract leads the curve."),
    # three true sentences the live gate refused on 21 Nov 2026 (e0637c8)
    dict(readings=[signals_r.model_copy(update={"units": "as each metric: 12-month curve, M12-M1 ($/bbl; negative = backwardation)"})],
         summary="The 12-month curve spread is -15.26 dollars per barrel, below the -10 threshold."),
    dict(readings=[funds], summary="Managed money is net long 151,200 contracts, at the 6.8th percentile of its three-year range."),
    dict(readings=[Reading(key="stats:PET.RWTC.D:3", title="WTI spot: descriptive statistics, last 3 years", period=D,
                           units="Dollars per Barrel", series_ids=["PET.RWTC.D"], values={"count": 748.0, "mean": 75.930294},
                           value_units={"mean": "Dollars per Barrel"}, request={"tool": "stats", "action": "stats", "body": {}})],
         summary="Over 748 daily values, WTI averaged 75.93 dollars a barrel."),
    # a percent named pct_... (the live gate refused it, 21 Nov 2026)
    dict(readings=[seasonal3.model_copy(update={"values": {**seasonal3.values, "pct_vs_avg": -3.652869},
                                                "value_units": {"current_value": "Thousand Barrels", "seasonal_avg": "Thousand Barrels"}})],
         summary="US crude stocks are 417,797 thousand barrels, 3.65 percent below the three-year average of 434,167 thousand barrels."),
    dict(facts=[wti_up], summary="WTI spot rose 1.20 dollars a barrel, or 1.38%, to $88.10 per barrel."),
    dict(readings=[funds], summary="Managed money is net long 151,200 contracts, at the 6.8th percentile."),
    dict(readings=[signals_r], summary="The 12-month curve, M12 minus M1, is -15.26, below the -10 threshold; the OPEC call QoQ change is 0.55."),
    # idea 179: the net short is the position turned round, and the position's own words are as before
    dict(facts=[short_shrank], summary="The net position in WTI rose 5,275 contracts, or 89.1%, to -645."),
    dict(facts=[short_shrank], summary="The net short in WTI shrank by 5,275 contracts to 645 contracts."),
    dict(facts=[short_shrank], summary="The net short in WTI fell 89.1% to 645 contracts."),
    dict(facts=[short_shrank], summary="Managed money's net short in WTI narrowed by 5,275 contracts."),
    dict(facts=[short_shrank], summary="Managed money's net short in WTI narrowed by 89.1%."),
    dict(facts=[short_shrank], summary="Funds cut their net short in WTI by 5,275 contracts."),
    dict(facts=[short_shrank], summary="Managed money is net short 645 contracts after the net position rose 5,275 on the week."),
    dict(facts=[short_grew], summary="The net position in WTI fell 5,275 contracts, or 817.8%, to -5,920."),
    dict(facts=[short_grew], summary="The net short in WTI rose by 5,275 contracts to 5,920 contracts."),
    dict(facts=[short_grew], summary="The net short in WTI rose 817.8% on the week."),
    dict(facts=[short_grew], summary="Managed money's net short in WTI widened by 5,275 contracts."),
    dict(facts=[short_grew], summary="Managed money's net short in WTI widened by 817.8%."),
    dict(facts=[long_fell], summary="The net long in WTI fell by 5,275 contracts, or 89.1%, to 645 contracts."),
    dict(readings=[short_funds], summary="Managed money was net short 645 WTI contracts; the net position rose 5,275 on the week."),
    dict(readings=[short_funds], summary="Managed money's net short shrank by 5,275 contracts to 645 contracts."),
    dict(facts=[short_shrank], summary="The net short in WTI stands at 645 contracts after a weekly change of +5,275 contracts."),
    dict(facts=[crossed], summary="From a net short of 645 contracts the position rose 1,145 contracts to a net long of 500."),
    dict(facts=[short_shrank], summary="The net short in WTI shrank on the week."),
    dict(facts=[short_shrank], summary="WTI positioning rose 5,275 contracts, leaving a net short of 645 contracts."),
    # idea 207: a gap written either way round is right when its figure has the sign of the order written
    dict(readings=[signals_r], summary="Brent is in steep backwardation: M1 minus M12 is 15.26 dollars a barrel, and M12 minus M1 is -15.26, below the -10 threshold."),
    dict(readings=[signals_r], summary="The front month is 15.26 above M12; M12 minus M1 is -15.26, below the -10 threshold."),
    dict(readings=[brent_curve], summary="The Brent curve is backwardated: M1 minus M12 is 15.81, so M12 minus M1 is -15.81."),
    dict(readings=[brent_curve], summary="The Brent curve is backwardated: M1 minus M12 is 15.81, wider than 13.60 a week earlier."),
    dict(spreads=[gap], summary="WTI minus Brent is 0.62 dollars a barrel: Brent spot is 0.62 below WTI spot."),
    # the settings sweep of 24 Nov 2026: each was sent back in most runs, and is true
    dict(readings=[watch], summary="Fund positioning in NYMEX natural gas is stretched short, with net at the 1.9 percentile of "
                                   "three years (report of 2026-11-17)."),
    dict(readings=[watch], summary="Natural gas fund positioning is stretched short, at the 1.9 percentile of three years."),
    dict(readings=[watch], summary=watch.context),
    dict(readings=[evidence], summary="Against this, the four-week US stock build of 5,280 thousand barrels was close to its usual "
                                      "5,492 (neutral)."),
    dict(readings=[evidence], summary="Cushing stocks and the four-week US stock build (5,280 thousand barrels against a usual 5,492) "
                                      "are neutral."),
    dict(readings=[evidence], summary=evidence.context),
    dict(facts=[stocks_yoy], summary="US commercial crude stocks were 417,797 thousand barrels on 2026-11-13, down from 427.58 million "
                                     "barrels on 2025-11-07, a fall of 9.8 million barrels (-2.29%)."),
    dict(facts=[stocks_yoy], summary="That is 417.8 million barrels now, against 427.6 million a year earlier, down 9.78 million."),
    # units as EIA and IEA write them: MMbbl a million, Mbbl a thousand, mb/d a million a day
    dict(readings=[seasonal5], summary="US crude stocks stand at about 417.8 MMbbl."),
    dict(facts=[stocks_yoy], summary="US crude stocks are 417,797 Mbbl, against 427,581 Mbbl a year earlier."),
    dict(facts=[imports], summary="Crude imports were 5.576 mb/d, or 5,576 thousand barrels a day."),
    # a server text's parameter, as its phrase
    dict(readings=[seasonal5], summary="In week 46, US crude stocks were 417,797 thousand barrels."),
    dict(readings=[seasonal5], summary="In the 46th week of the year, US crude stocks were 417,797 thousand barrels."),
    # the adversary's B6 (refused by 1b631ca): a week of each year, not a count of weeks
    dict(readings=[seasonal5], summary="In week 46 of each of the last five years US crude stocks were above 417,797 thousand barrels."),
    dict(readings=[seasonal5], summary="In the 46th week of each year, US crude stocks averaged 433,637.2 thousand barrels."),
]

RIGHT += [
    # The true sentence the rule sent back nine times in six release gates (an independent tester, 1 Jan 2027): the
    # first side word after "above" was the M1 of the bracket, which says how the gap is worked out.
    dict(readings=[brent_curve], summary="The front month sits 15.81 dollars above the twelfth month (M1 minus M12)."),
    # the bracket alone, after a name no list has: nothing to point at, so the sentence is not judged
    dict(readings=[brent_curve], summary="The front month sits 15.81 dollars above the last month (M1 minus M12)."),
    dict(readings=[brent_curve], summary="The front month sits 15.81 dollars above the twelfth month, M1 minus M12."),
    dict(readings=[brent_curve], summary="The front month is 15.81 dollars above the back of the curve."),
    dict(readings=[brent_curve], summary="The prompt contract trades 15.81 above the far end of the curve."),
    dict(readings=[brent_curve], summary="The front month is 15.81 above the deferred contract."),
    dict(readings=[brent_curve], summary="The twelfth month is 15.81 dollars below the front month."),
    dict(readings=[brent_curve], summary="The back of the curve is 15.81 below the front month."),
    dict(readings=[brent_curve], summary="The front month is 1.41 above the second month and 15.81 above the twelfth month."),
    dict(readings=[brent_curve], summary="The second month is 1.41 below the front month."),
    dict(readings=[signals_r], summary="The front month is 15.26 above the back of the curve."),
    dict(readings=[signals_r], summary="The front month is 15.26 above the twelfth month (M1 minus M12)."),
    # the two true drafts the release gate of 1 Jan 2027 sent back, and the reading's own sentence
    dict(readings=[spot_beside], summary="On spot prices the spread was 7.19, because spot Brent sat 0.91 above its futures and spot WTI 2.54 above its own."),
    dict(readings=[spot_beside], summary="Spot Brent was 0.91 above its own futures and spot WTI was 2.54 above its own."),
    dict(readings=[spot_beside], summary=spot_beside.context),
    dict(readings=[spot_beside], summary="Spot Brent was 0.91 above its futures contract and spot WTI was 2.54 above its futures price."),
    # "own" before the OTHER side's name: the live code had these right, and the first form of "own" turned them round
    dict(readings=[spot_beside], summary="Brent futures were 0.91 below their own spot price."),
    dict(readings=[spot_beside], summary="The Brent future was 0.91 below its own spot price."),
    dict(readings=[spot_beside], summary="WTI futures sat 2.54 below their own spot price."),
    # "back" and "far" as plain adverbs, and a place word that counts something else: true sentences about the gap's
    # own history that the first form of the far end's words refused (the tester's review of 7107798, 1 Jan 2027)
    dict(readings=[brent_curve_flatter], summary="The gap of 15.81 dollars is below its level a week back."),
    dict(readings=[brent_curve_flatter], summary="The gap of 15.81 dollars is below where it stood a week back."),
    dict(readings=[brent_curve_flatter], summary="The gap of 15.81 dollars is below the widest level so far."),
    dict(readings=[brent_curve_whole], summary="The gap of 1.41 dollars is below its average in the second week of the month."),
    dict(readings=[brent_curve_whole], summary="The gap of 1.41 dollars is below the level of the second quarter."),
    dict(readings=[curve], summary="The Brent front month sits 14.55 dollars above the back of the curve."),
    dict(readings=[brent_curve], summary="A week earlier the front month was 13.60 above the back of the curve."),
    dict(readings=[brent_curve], summary="The front month is 15.81 dollars above the back end of the curve."),
    dict(readings=[brent_curve], summary="The front month is 15.81 dollars above the curve's far end."),
    dict(readings=[brent_curve], summary="The front month is 15.81 dollars above its back months."),
    dict(readings=[brent_curve], summary="The front month is 15.81 dollars above the back."),
    dict(readings=[brent_curve_pct], summary="M12 is 16.99 percent below the front month."),
    dict(readings=[brent_curve_pct], summary="M12 is so far 16.99 percent lower."),
]

CURVE_LIMIT = [  # wrong, and still accepted (idea 543)
    ("a far month by a name no list has: 'below the last month (M1 minus M12)'",
     dict(readings=[brent_curve], summary="The front month sits 15.81 dollars below the last month (M1 minus M12).")),
    ("'below the longest-dated contract'", dict(readings=[brent_curve], summary="The front month is 15.81 dollars below the longest-dated contract.")),
    ("a gap in dollars with nothing named after the level word", dict(readings=[brent_curve], summary="The front month sits 15.81 dollars below.")),
    # The far end's words belong to the last month alone. This sentence gives the gap to the SECOND month as the gap
    # to the back of the curve; it is wrong, and it is not this rule that can say so. Were M2 given the far end's
    # words, the true "1.41 above the second month, with the back of the curve lower still" would be judged by them.
    ("the gap to the second month said of the back of the curve", dict(readings=[brent_curve_whole], summary="The front month is 1.41 dollars below the back of the curve.")),
    # the tester's L3 on 7107798: names and forms no list has
    ("'the twelfth month is above the nearest contract'", dict(readings=[brent_curve], summary="The twelfth month is 15.81 dollars above the nearest contract.")),
    ("'below month twelve'", dict(readings=[brent_curve], summary="The front month is 15.81 dollars below month twelve.")),
    # spot against its own future (idea 550): the forms the tester's sentences found still passing
    ("a future by a name no list has: 'below the nearby contract'", dict(readings=[spot_beside], summary="Spot Brent was 0.91 below the nearby contract.")),
    ("the gap after both names: 'futures traded above spot, by 0.91 for Brent'",
     dict(readings=[spot_beside], summary="Futures traded above spot, by 0.91 for Brent and 2.54 for WTI.")),
    ("the other side named before the figure: 'against futures, spot Brent was 0.91 below'",
     dict(readings=[spot_beside], summary="Against futures, spot Brent was 0.91 below.")),
    ("'cheaper than the twelfth month'", dict(readings=[brent_curve], summary="The front month is 15.81 dollars cheaper than the twelfth month.")),
]

LIMIT = [  # wrong, and still accepted: what the checks cannot see
    ("two true values attached to the wrong nouns",
     dict(facts=[brent, wti], summary="WTI futures are at 93.07 USD/bbl and Brent futures at 88.10.")),
    # (until 21 Nov 2026 this case also said "their ten-year average"; the window rule now rejects that phrase, so it
    # is a wrong answer below and the limit keeps the claims that stay in words alone)
    ("claims made in words alone",
     dict(facts=[stocks], summary="US crude stocks are 414,417 thousand barrels, a record high, roughly double their usual level.")),
    ("a change claimed in words where no earlier value was returned",
     dict(spreads=[fut], summary="The Brent-WTI spread for the same delivery month is 8.42 USD/bbl and has narrowed sharply.")),
    ("two true dates attached to the wrong events",
     dict(readings=[Reading(key="percentile:X:3", title="Freight", period=D, units="USD", series_ids=["SHIP.BWET.D"],
                            values={"latest": 31.4, "percentile": 96.0},
                            context="Above the line since 2026-07-30; the previous spell ended 2024-02-12.")],
          summary="Freight is at percentile 96, above the line since 2024-02-12; the previous spell ended 2026-07-30.")),
    # windows in words the rule does not read (the adversary, round 2): no number in them, or one the answer has
    ("a three-year average called the average of the past decade",
     dict(readings=[seasonal3], summary="Stocks of 417,797 thousand barrels are below the average of the past decade, 434,167.")),
    ("with a three-year and a five-year reading cited, the five-year window given to the three-year figure",
     dict(readings=[seasonal3, seasonal3.model_copy(update={"key": "seasonal:PET.WCESTUS1.W:5",
                                                            "values": {"current_value": 417797.0, "seasonal_avg": 433637.2, "lookback_years": 5.0}})],
          summary="Stocks of 417,797 thousand barrels are below their five-year average of 434,167.")),
    ("stocks including the SPR, where the series excludes it",
     dict(facts=[stocks], summary="US crude stocks including the SPR are 414,417 thousand barrels.")),
    # live-fixes-2b (25 Nov 2026) ships B. A (a percentile written as a place), C and D moved to the lab branch: tying a
    # number or an ordinal to the right noun is one family of work. Kept visible here, accepted by both trees: A's wrong
    # cases as live-fixes-2b had them (6f63817), and its wider wordings
    ("A, moved to the lab branch: the 95th taken from the key p95 as a rank",
     dict(readings=[hh_pct], summary="Henry Hub sits at the 95th percentile.")),
    ("A, moved to the lab branch: the 5th taken from the key p5 as a rank",
     dict(readings=[hh_pct], summary="Henry Hub sits at the 5th percentile.")),
    ("A, moved to the lab branch: the 25th taken from the key p25, with the window after it (a window is no value of the point)",
     dict(readings=[hh_pct], summary="Henry Hub sits at the 25th percentile of its 5-year range.")),
    ("A, moved to the lab branch: is in the 75th, from the key p75",
     dict(readings=[hh_pct], summary="Henry Hub is in the 75th percentile.")),
    ("A, moved to the lab branch: is at its 95th",
     dict(readings=[hh_pct], summary="Henry Hub is at its 95th percentile.")),
    ("A, moved to the lab branch: trades at the 95th",
     dict(readings=[hh_pct], summary="Henry Hub trades at the 95th percentile of its window.")),
    ("A, moved to the lab branch: a rank matched against a price (4.21 rounds to the 4th)",
     dict(readings=[hh_pct], summary="Henry Hub is at the 4th percentile of 5 years.")),
    ("A, moved to the lab branch: a rank written 'the N percentile', matched against a price",
     dict(readings=[hh_pct], summary="Henry Hub is at the 4.21 percentile.")),
    ("A, moved to the lab branch: placed at a point, with the latest value after it (not the point's)",
     dict(readings=[hh_pct], summary="Henry Hub sits at the 95th percentile, at 4.21.")),
    ("A, moved to the lab branch: in raised digits",
     dict(readings=[hh_pct], summary="Henry Hub sits at the ⁹⁵th percentile.")),
    ("A, moved to the lab branch: freight placed at its 95th (it is at the 96.02nd)",
     gold("freight_history", summary="Freight sits at the 95th percentile.")),
    ("A, moved to the lab branch: the crack placed at its 90th (it is at the 87.7th)",
     gold("futures_crack", summary="The crack sits at the 90th percentile.")),
    ("A, moved to the lab branch: funds placed at the 90th (they are at the 10.3rd)",
     gold("wti_positioning", summary="Managed money is at the 90th percentile.")),
    ("A, moved to the lab branch: is currently trading at the 95th",
     dict(readings=[hh_pct], summary="Henry Hub is currently trading at the 95th percentile.")),
    ("A, moved to the lab branch: the latest value in the sentence, the rank wrong",
     gold("henry_hub_percentile", summary="Henry Hub, at 3.10, sits at the 95th percentile.")),
    ("A, moved to the lab branch: the latest value in the subject, with its date (the reading's own), and a point named after it",
     gold("henry_hub_percentile", summary="Henry Hub spot gas at 3.10 dollars on 2026-11-17 sits at the 95th percentile of its "
                                          "last three years, above its 90th percentile line of 3.90.")),
    ("A, moved to the lab branch: a spread's latest value in the subject (it is at the 33.9th)",
     gold("brent_wti_spread", summary="The Brent-WTI spread of 3.41 dollars is at the 90th percentile.")),
    ("A, moved to the lab branch: 'That' pointing at the latest value",
     gold("crack_321", summary="The 3-2-1 crack was 34.85 dollars. That sits at the 90th percentile of the last three years.")),
    ("A, moved to the lab branch: a rank claimed in a wider wording", dict(readings=[hh_pct],
     summary="Henry Hub is trading at a 95th-percentile level.")),
    ("A, moved to the lab branch: placed on a point's line", dict(readings=[hh_pct], summary="Henry Hub sits on its 95th percentile line.")),
    ("A, moved to the lab branch: a point's ordinal alone, placed", dict(readings=[hh_pct], summary="Henry Hub sits at the 95th.")),
    ("A, moved to the lab branch: placed at a point named with its own value", dict(readings=[hh_pct],
     summary="Henry Hub sits at its 95th percentile of 6.90.")),
    ("A, moved to the lab branch: placed in the past", dict(readings=[hh_pct],
     summary="Henry Hub was at the 95th percentile last week.")),
    ("A, moved to the lab branch: a number in the subject that is not the latest value (here the week's change)",
     gold("wti_positioning", summary="The net position fell by 9,900 contracts on the week and sits at the 90th percentile.")),
    # The rigs' figure follows the recorded answer: 11 (10.56 percent on the report 53 weeks back) until 23 Dec 2026,
    # 10 (9.57 percent on the report 52 weeks back) since. With the old 11 left in, the checker refused this
    # sentence for a number that traces to nothing, and this control then said "now caught: move it to WRONG".
    # It was not caught: with 10 the sentence, both sides wrong, is accepted as before. Still a limit.
    ("C, dropped from this branch: a rounded change given the wrong side",
     gold("wti_30d", "us_rigs_yoy", summary="WTI rose 17%; rigs fell 10%.")),
    ("D, moved to the lab branch: a 30-day change called the week's", gold("wti_30d", summary="WTI fell 17.26% over the week.")),
    # live items 1 and 2 were dropped from this branch on 25 Nov 2026 (the review of 89ab3ad: after two rounds each
    # still refused true sentences) and are held on the lab branch with A, C and D. Their wrong cases, accepted by both
    # trees: the side of a change named by its period (the Cushing 7-day case) and the side of a spread written with a
    # comparative (cheaper, dearer, higher, lower than the other series)
    ("live 1, dropped from this branch: the signals' 7-day percent, rounded to one decimal",
     gold("regime_signals", summary="Cushing stocks rose 4.0% on the week.")),
    ("live 1, dropped from this branch: the 7-day percent as returned",
     gold("regime_signals", summary="Cushing stocks rose 4.05% over the week.")),
    ("live 1, dropped from this branch: the 7-day percent rounded to a whole number, with its sign word before it",
     gold("regime_signals", summary="Cushing stocks are up 4% on the week.")),
    ("live 1, dropped from this branch: the 7-day percent with the side word after it",
     gold("regime_signals", summary="Cushing inventories are 4.05% higher than a week ago.")),
    ("live 1, dropped from this branch: the report's wow, in its own unit",
     gold("eia_weekly_brief", summary="Cushing stocks rose 1,209 thousand barrels on the week.")),
    ("live 1, dropped from this branch: the report's wow in million barrels",
     gold("eia_weekly_brief", summary="Cushing stocks built 1.21 million barrels on the week.")),
    ("live 1, dropped from this branch: the report's metric.crude_stock_wow",
     gold("eia_weekly_brief", summary="US crude stocks fell 3.38 million barrels on the week.")),
    ("live 1, dropped from this branch: the report's yoy, the side word after it",
     gold("eia_weekly_brief", summary="Crude stocks are 6,358 thousand barrels higher than a year ago.")),
    ("live 1, dropped from this branch: the report's yoy of a price",
     gold("eia_weekly_brief", summary="Brent is down 28.08 dollars on the year.")),
    ("live 1, dropped from this branch: a 3-month percent",
     dict(readings=[period_sig], summary="EU oil imports rose 12.3% over three months.")),
    ("live 1, dropped from this branch: a qoq with no 'change' in its key",
     dict(readings=[period_sig], summary="The call on OPEC crude rose 0.55 million barrels a day on the quarter.")),
    ("live 1, dropped from this branch: a revision",
     dict(readings=[period_sig], summary="OPEC revised its world demand estimate down by 0.13 million barrels a day.")),
    ("live 1, dropped from this branch: an N-week percent",
     dict(readings=[period_sig], summary="Henry Hub is down 18.5%.")),
    ("live 1, dropped from this branch: a mom",
     dict(readings=[period_rep], summary="US gasoline demand rose 85 thousand barrels per day on the month.")),
    ("live 1, dropped from this branch: a dod",
     dict(readings=[period_rep], summary="WTI fell 0.42 dollars on the day.")),
    ("live 1, dropped from this branch: a chg",
     dict(readings=[period_rep], summary="WTI fell 1.37 dollars.")),
    ("live 1, dropped from this branch: a yoy_pct",
     dict(readings=[period_rep], summary="US crude stocks are up 2.29% on the year.")),
    ("live 1, dropped from this branch: the side word after a long unit, in the present tense, with the change's own period",
     gold("eia_weekly_brief", summary="Crude imports are 1,122 thousand barrels per day higher on the week.")),
    ("live 1, dropped from this branch: a wrong side before a sentence that opens with 'No' and takes nothing back",
     gold("regime_signals", summary="Cushing stocks rose 4.0% on the week. No other hub built as much.")),
    ("live 2, dropped from this branch: 'lower than' with the spread's first series as subject",
     gold("brent_wti_spread", summary="Brent is $3.41 a barrel lower than WTI.")),
    ("live 2, dropped from this branch: 'dearer than' with the second series as subject",
     gold("brent_wti_spread", summary="WTI is $3.41 a barrel dearer than Brent.")),
    ("live 2, dropped from this branch: 'cheaper than'",
     gold("brent_wti_spread", summary="Brent is 3.41 dollars cheaper than WTI.")),
    ("live 2, dropped from this branch: 'higher than'",
     gold("brent_wti_spread", summary="WTI is 3.41 dollars higher than Brent.")),
    ("live 2, dropped from this branch: 'less than'",
     gold("brent_wti_spread", summary="Brent trades 3.41 dollars less than WTI.")),
    ("live 2, dropped from this branch: 'more expensive than'",
     gold("brent_wti_spread", summary="WTI is $3.41 more expensive than Brent.")),
    ("live 2, dropped from this branch: 'less expensive than'",
     gold("brent_wti_spread", summary="Brent is 3.41 dollars a barrel less expensive than WTI.")),
    ("live 2, dropped from this branch: a reading's a_minus_b gap (futures)",
     gold("futures_spread", summary="Brent futures are 8.94 dollars cheaper than WTI futures.")),
    ("live 2, dropped from this branch: the other series named after a verb",
     gold("brent_wti_spread", summary="The gap leaves WTI 3.41 dollars dearer than Brent.")),
    ("live 1, dropped from this branch: a sentence that names another period",
     gold("regime_signals", summary="Cushing stocks are 4.05% higher on the week, but down on the month.")),
    ("live 1, dropped from this branch: a sentence that speaks to the visitor",
     gold("regime_signals", summary="You asked about Cushing: stocks rose 4.05% on the week.")),
    ("live 1, dropped from this branch: the side word after a past tense",
     gold("eia_weekly_brief", summary="Cushing stocks were 1.21 million barrels higher on the week.")),
    ("live 2, dropped from this branch: a comparative before the number",
     gold("brent_wti_spread", summary="Brent is cheaper than WTI by 3.41 dollars.")),
    ("live 2, dropped from this branch: a comparative with a negation after it",
     gold("brent_wti_spread", summary="WTI is 3.41 dollars dearer than Brent, not cheaper.")),
    # item 3 judges only a plain statement in the plain dated level (the review of bb2c261): a wrong sentence it leaves
    # unread, accepted by both trees
    ("live 3, narrow on purpose: any word beyond the plain dated level",
     dict(facts=[wti_far], summary="As of 2026-11-17, WTI spot was still $139.69 a barrel.")),
    # since the review of 7510ed6: "U" is no word of WTI's fact name, so "U.S." is a word beyond the plain level; and a
    # sentence after one that ends in an abbreviation is read with it, as one sentence, as the plain-statement test
    # reads it
    ("live 3, narrow on purpose: 'U.S.' where the fact's name has no 'U'",
     dict(facts=[wti_far], summary="As of 2026-11-17, U.S. WTI spot was $139.69 a barrel.")),
    ("live 3, narrow on purpose: a sentence after one that ends in 'U.S.'",
     gold("us_crude_yoy", summary="Stocks are counted in the U.S. As of 2026-11-13, crude oil stocks were 424,155 thousand barrels.")),
]

# ---- true forms the check could not read (26 Dec 2026) --------------------------------------------------------------
# From the public answers of 23 to 26 Dec 2026, read with why.py: 29 questions had a draft sent back for "numbers that
# match no value", and in 22 of them the draft had written a true thing in a form the check could not read. The RIGHT
# sentences below are those drafts' own (shortened to the part that was refused); each WRONG one is the false
# neighbour of a form that now passes, with the reason it must still be refused for.
D11, D26 = dt.date(2026, 12, 11), dt.date(2026, 12, 26)
_DAYS = "Number of Days"
cover = SeriesFact(series_id="PET.W_EPC0_VSD_NUS_DAYS.W", name="U.S. Days of Supply of Crude Oil excluding SPR, Weekly",
                   units=_DAYS, latest_period=D11, latest_value=24.4)
cover_season = Reading(
    key="seasonal:PET.W_EPC0_VSD_NUS_DAYS.W:5", period=D11, units=_DAYS, series_ids=["PET.W_EPC0_VSD_NUS_DAYS.W"],
    title="U.S. Days of Supply of Crude Oil excluding SPR, Weekly: latest against the same week of 5 earlier years",
    values={"current_value": 24.4, "lookback_years": 5.0, "years_of_history": 5.0, "seasonal_avg": 26.1, "seasonal_min": 25.3,
            "seasonal_max": 27.4, "delta_vs_avg": -1.7, "pct_vs_avg": -6.51341, "percentile": 0.0, "value_in_2021": 26.9,
            "value_in_2022": 25.6, "value_in_2023": 27.4, "value_in_2024": 25.3, "value_in_2025": 25.3},
    value_units={k: _DAYS for k in ("current_value", "seasonal_avg", "seasonal_min", "seasonal_max", "delta_vs_avg",
                                    "value_in_2021", "value_in_2022", "value_in_2023", "value_in_2024", "value_in_2025")},
    context="Same week (week=50) in each of 5 earlier years: 2021 26.9, 2022 25.6, 2023 27.4, 2024 25.3, 2025 25.3. "
            "The latest value is below the range of those years.",
    request={"tool": "seasonal", "action": "seasonal", "body": {}})
cover_opec = SeriesFact(series_id="OPEC.MOMR11_1.DAYS_FWD.COMMERCIAL_ONLAND_STOCKS.A", name="Days of forward cover: commercial onland stocks",
                        units="days", latest_period=dt.date(2025, 1, 1), latest_value=61.0)
runs = SeriesFact(series_id="PET.WCRRIUS2.W", name="U.S. Refiner Net Input of Crude Oil, Weekly", units="Thousand Barrels per Day",
                  latest_period=D11, latest_value=24.4)
cdd = SeriesFact(series_id="WEATHER.CDD.POP.US.SEASON.W", name="US cooling degree days, season to date", units="degree days (°F, base 65)",
                 latest_period=dt.date(2026, 12, 19), latest_value=1539.0)
demand = SeriesFact(series_id="OPEC.MOMR4_1.TOTAL_WORLD.A", name="World oil demand: Total world", units="mb/d",
                    latest_period=dt.date(2026, 1, 1), latest_value=105.64, lookback_days=365, base_period=dt.date(2025, 1, 1),
                    base_value=105.52, change_abs=0.12, change_pct=0.113722)
# a history reading of a yearly series, as engine._history writes it: its text says where its four named values stand
demand_rows = Reading(key="history:OPEC.MOMR4_1.TOTAL_WORLD.A:3", title="World oil demand: Total world, last 3 years", period=dt.date(2026, 1, 1),
                      units="mb/d", series_ids=["OPEC.MOMR4_1.TOTAL_WORLD.A"],
                      values={"first": 103.84, "latest": 105.64, "low": 103.84, "high": 105.64, "average": 105.0, "observations": 3.0,
                              "change": 1.8, "change_pct": 1.733436},
                      value_units={k: "mb/d" for k in ("first", "latest", "low", "high", "average", "change")},
                      context="From 2024-01-01 to 2026-01-01: 3 values. The low was on 2024-01-01, the high on 2026-01-01. Every value is in "
                              "the chart on the page and in the Excel workbook's table.",
                      note="first value 2024-01-01; the table was first published on 2022-07-12")
demand_now = SeriesFact(series_id="OPEC.MOMR4_1.TOTAL_WORLD.A", name="World oil demand: Total world", units="mb/d",
                        latest_period=dt.date(2026, 1, 1), latest_value=105.64)
# the series card of a yearly series, as a public answer of 26 Dec 2026 cited it: its coverage is written in years
demand_card = Reading(key="describe:OPEC.MOMR4_1.TOTAL_WORLD.A", title="World oil demand: Total World: the series card", period=dt.date(2026, 1, 1),
                      units="mb/d", series_ids=["OPEC.MOMR4_1.TOTAL_WORLD.A"],
                      values={"latest.value": 105.64, "latest.previous.value": 105.52, "latest.change": 0.12, "latest.change_pct": 0.113723,
                              "coverage.observations": 2.0, "coverage.typical_step_days": 365.0, "coverage.gaps": 0.0,
                              "stats.min.value": 105.52, "stats.max.value": 105.64},
                      value_units={"latest.value": "mb/d", "latest.previous.value": "mb/d", "latest.change": "mb/d"},
                      context="OPEC Monthly Oil Market Report Table 4-1 \u2014 World oil demand: Total World Source: OPEC; publisher OPEC Monthly "
                              "Oil Market Report. Coverage 2025 to 2026. Health: ok. Used by: no standing report; contradictions none.",
                      request={"tool": "describe", "action": "describe", "body": {"series_id": "OPEC.MOMR4_1.TOTAL_WORLD.A"}})
stocks_card = Reading(key="describe:PET.WCESTUS1.W", title="US crude stocks: the series card", period=dt.date(2026, 12, 18), units="Thousand Barrels",
                      series_ids=["PET.WCESTUS1.W"], values={"latest.value": 414417.0}, value_units={"latest.value": "Thousand Barrels"},
                      context="U.S. Ending Stocks excluding SPR of Crude Oil. Coverage 2025 to 2026. Health: ok.",   # made up: no weekly card says this
                      request={"tool": "describe", "action": "describe", "body": {"series_id": "PET.WCESTUS1.W"}})
wti_card = Reading(key="describe:PET.RWTC.D", title="WTI spot: the series card", period=dt.date(2026, 12, 22), units="Dollars per Barrel",
                   series_ids=["PET.RWTC.D"], values={"latest.value": 86.64}, value_units={"latest.value": "Dollars per Barrel"},
                   context="Cushing, OK WTI Spot Price FOB. Coverage 1986-01-02 to 2026-12-22. Health: ok.",
                   request={"tool": "describe", "action": "describe", "body": {"series_id": "PET.RWTC.D"}})
exports = SeriesFact(series_id="PET.MCREX_NUS-NNL_2.A", name="U.S. Exports to Netherlands of Crude Oil, Annual", units="Thousand Barrels per Day",
                     latest_period=dt.date(2025, 1, 1), latest_value=862.0)
doc_month = SeriesFact(series_id="OPEC.MOMR5_7.TOTAL_DOC.M", name="Crude oil production, secondary sources: Total DoC", units="kb/d",
                       latest_period=dt.date(2026, 11, 1), latest_value=41450.0)
doc_change = SeriesFact(series_id="OPEC.MOMR5_7.TOTAL_DOC.M", name="Crude oil production, secondary sources: Total DoC", units="kb/d",
                        latest_period=dt.date(2026, 11, 1), latest_value=41450.0, lookback_days=30, base_period=dt.date(2026, 10, 1),
                        base_value=41200.0, change_abs=250.0, change_pct=0.606796)
wti_first = SeriesFact(series_id="PET.RWTC.D", name="WTI spot", units="USD/bbl", latest_period=dt.date(2026, 11, 1), latest_value=88.10)
stocks_first = SeriesFact(series_id="PET.WCESTUS1.W", name="US ending stocks excluding SPR of crude oil", units="Thousand Barrels",
                          latest_period=dt.date(2026, 1, 1), latest_value=414417.0)
calendar = Reading(
    key="events:14", title="Scheduled events, next 14 days", period=D26, units="", series_ids=[], values={"count": 6.0},
    context="Events: date 2026-12-29 21:30 UTC, label API Weekly Oil Stocks, category API, days_out 3.3, basis usual day, note the API "
            "publishes no schedule; date 2026-12-30 15:30 UTC, label EIA Weekly Petroleum Status Report, category EIA, days_out 4.0; "
            "date 2026-12-30 20:30 UTC, label CFTC Commitments of Traders (positions of 2026-12-28), category CFTC, days_out 4.2; "
            "date 2026-12-31 15:30 UTC, label EIA Weekly Natural Gas Storage, category EIA, days_out 5.0; date 2027-01-04 20:30 UTC, "
            "label CFTC Commitments of Traders, category CFTC, days_out 9.2, note the Friday report, delayed to Monday by a federal "
            "holiday; date 2027-01-18 10:00 UTC, label OPEC Monthly Oil Market Report, category OPEC, days_out 22.6.",
    note="Days and hours are the publishers' own schedules as the server's calendar holds them (read on 2026-12-23).",
    request={"tool": "events", "action": "upcoming_events", "body": {"days": 14}})

FORMS_RIGHT = [
    # a figure measured in days, with its unit (the two public drafts of 23 Dec 2026, and the hyphened form of one)
    dict(facts=[cover], readings=[cover_season],
         summary="At 24.4 days on 2026-12-11, US crude stocks excluding the SPR sit 1.7 days below the same week's five-year average "
                 "of 26.1 days, and below the range of 25.3 to 27.4 days seen in those years."),
    dict(facts=[cover], readings=[cover_season],
         summary="US crude stocks excluding the SPR covered 24.4 days on 2026-12-11, which is 1.7 days below the 26.1-day average for "
                 "the same week over the previous five years."),
    dict(facts=[cover], summary="US crude days of supply were 24.4 days on 2026-12-11."),
    dict(facts=[cover_opec], summary="Commercial onland stocks covered 61 days of forward demand at 2025-01-01."),
    # the year of a yearly figure, where a year goes (the public drafts of 23 and 26 Dec 2026)
    dict(facts=[demand], summary="World oil demand is 105.64 mb/d for 2026 against 105.52 mb/d for 2025, a rise of 0.12 mb/d."),
    dict(facts=[demand], summary="The table holds 105.64 mb/d for 2026-01-01, so the 2026 figure rose 0.12 against 2025."),
    dict(facts=[demand], summary="The annual 2026 figure is 105.64 mb/d."),
    dict(facts=[demand], summary="World oil demand for the year 2026 is 105.64 mb/d."),
    dict(facts=[exports], summary="The Netherlands took the most US crude in 2025 at 862 thousand barrels per day."),
    dict(facts=[], readings=[demand_rows], summary="World oil demand was 103.84 mb/d in 2024 and 105.64 mb/d in 2026."),
    dict(facts=[demand], summary="World oil demand is 105.64 mb/d at 2026-01-01."),   # the date stays good
    dict(facts=[demand_now], readings=[demand_card],   # the public draft of 26 Dec 2026, on the card's own two years
         summary="World oil demand is 105.64 mb/d for 2026 against 105.52 mb/d for 2025, a rise of 0.12 mb/d."),
    dict(facts=[demand], summary="In 2025 the figure was 105.52 mb/d and in 2026 it was 105.64 mb/d."),   # the year first
    dict(facts=[], readings=[demand_rows], summary="World oil demand rose 1.8 mb/d from 2024."),          # the change, of either end
    dict(facts=[demand], summary="World oil demand rose 0.12 mb/d in 2026."),                              # the change, in the later year
    dict(facts=[demand], summary="World oil demand is up 0.12 mb/d from 2025."),                           # ... and from the earlier one
    dict(facts=[cover], summary="Days of supply stood at 24.4 days on 2026-12-11."),                       # the tester's
    dict(facts=[], readings=[calendar], summary="The EIA Weekly Petroleum Status Report comes on 2026-12-30 at 15:30 UTC."),   # the tester's
    # the month of a monthly figure, as the data counts it
    dict(facts=[doc_month], summary="OPEC+ crude production was 41,450 kb/d in 2026-11 (the latest month)."),
    dict(facts=[doc_month], summary="OPEC+ crude production was 41,450 kb/d at 2026-11-01."),
    dict(facts=[doc_change], summary="OPEC+ crude production was 41,450 kb/d in 2026-11 against 41,200 kb/d in 2026-10."),
    # a time of day the calendar gives, beside its day (the public drafts of 24 and 26 Dec 2026)
    dict(facts=[], readings=[calendar],
         summary="The next scheduled release is the API Weekly Oil Stocks report on 2026-12-29 at 21:30 UTC, followed by the EIA Weekly "
                 "Petroleum Status Report on 2026-12-30 at 15:30 UTC and the CFTC Commitments of Traders (positions of 2026-12-28) on "
                 "2026-12-30 at 20:30 UTC. The EIA Weekly Natural Gas Storage report follows on 2026-12-31 at 15:30 UTC."),
    dict(facts=[], readings=[calendar],
         summary="The next checks are the API weekly oil stocks on 2026-12-29 (21:30 UTC) and the EIA Weekly Petroleum Status Report on "
                 "2026-12-30 (15:30 UTC), with the CFTC positioning report the same day at 20:30 UTC."),
    dict(facts=[], readings=[calendar], summary="The delayed CFTC report comes at 20:30 UTC on 2027-01-04."),
    dict(facts=[], readings=[calendar], summary="The next OPEC Monthly Oil Market Report is scheduled for 2027-01-18 at 10:00 UTC."),
    dict(facts=[], readings=[calendar], summary="The EIA report at 15:30 UTC and the CFTC report at 20:30 UTC are both on 2026-12-30."),
    # the day written straight after a time is its day, not the last one before it
    dict(facts=[], readings=[calendar], summary="After the API report on 2026-12-29, the EIA report comes at 15:30 UTC on 2026-12-30."),
    # a weekday beside a date that falls on it
    dict(facts=[], readings=[calendar], summary="The EIA report is listed for 2026-12-30 at 15:30 UTC, the usual Wednesday slot."),
    dict(facts=[], readings=[calendar], summary="The CFTC report is delayed to Monday, 2027-01-04."),
    dict(facts=[], readings=[calendar], summary="The EIA Weekly Natural Gas Storage report is listed for 2026-12-31 at 15:30 UTC, also on the usual Thursday."),
]
_NO_TIME = "the calendar gives nothing at that time"
FORMS_WRONG = [  # (what is wrong, the answer, the reason it must be refused for)
    ("days: a whole number of days for a cover of 24.4", dict(facts=[cover], summary="Crude stocks have fallen for 24 days."), "24"),
    ("days: a cover of 25.3 written as 'the last 25 days'", dict(facts=[cover], readings=[cover_season],
                                                                  summary="Stocks fell in each of the last 25 days."), "25"),
    ("days: a rate per day is not a figure in days", dict(facts=[runs], summary="Refinery runs rose for 24.4 days."), "24.4"),
    ("days: degree days are not days", dict(facts=[cdd], summary="The cooling season has run for 1,539 days."), "1,539"),
    ("days: a number no tool returned, before 'days'", dict(facts=[cover], summary="Cover was 31.2 days on 2026-12-11."), "31.2"),
    ("days: a cover's figure as money", dict(facts=[cover], summary="WTI rose by $24.4 a barrel."), "24.4"),
    ("year: a year that is no period of the yearly series", dict(facts=[demand], summary="World oil demand was 105.52 mb/d for 2024."), "2024"),
    ("year: the year as a quantity", dict(facts=[demand], summary="World oil demand could rise to 2026."), "2026"),
    ("year: the year with a unit", dict(facts=[demand], summary="World oil demand is 2026 mb/d."), "2026"),
    ("year: the year where a year goes, with a unit after it",
     dict(facts=[demand], summary="World oil demand stood at 105.64 mb/d in 2026 dollars."), "2026"),
    ("year: the year of a WEEKLY series' date", dict(facts=[stocks_first], summary="US crude stocks were 414,417 thousand barrels for 2026."), "2026"),
    ("year: a year in a yearly reading's note that no figure is given for",
     dict(facts=[], readings=[demand_rows], summary="World oil demand was 105.64 mb/d against 2022."), "2022"),
    ("year: a year the yearly card does not name", dict(facts=[demand_now], readings=[demand_card],
                                                         summary="World oil demand was 105.52 mb/d for 2024."), "2024"),
    ("year: the first year of a DAILY series' card", dict(facts=[], readings=[wti_card], summary="WTI spot is 86.64 dollars per barrel, up since 1986."), "1986"),
    ("year: years in the text of a card that is not a yearly series'", dict(facts=[], readings=[stocks_card],
                                                                            summary="US crude stocks were 414,417 thousand barrels in 2025."), "2025"),
    # the tester's false neighbours of the first form of these rules (26 Dec 2026), which held a form to the answer as a
    # whole; each passed there and is refused by the released check
    ("year: the two years' values changed over", dict(facts=[demand],
                                                     summary="World oil demand is 105.52 mb/d for 2026 against 105.64 mb/d for 2025."), "2026"),
    ("year: a history's rows changed over", dict(facts=[], readings=[demand_rows],
                                                summary="World oil demand was 105.64 mb/d in 2024 and 103.84 mb/d in 2026."), "2024"),
    ("year: the card's latest value given to the year before", dict(facts=[demand_now], readings=[demand_card],
                                                                   summary="World oil demand was 105.64 mb/d for 2025."), "2025"),
    ("year: the card's latest value as an earlier year's", dict(facts=[demand_now], readings=[demand_card],
                                                               summary="OPEC sees demand at 105.64 mb/d in 2025."), "2025"),
    ("year: the change said to have happened in the earlier year", dict(facts=[demand], summary="World oil demand grew 0.12 mb/d in 2025."), "2025"),
    ("year: a history's change said of its first year", dict(facts=[], readings=[demand_rows], summary="World oil demand rose 1.8 mb/d in 2024."), "2024"),
    ("year: with no figure beside it", dict(facts=[demand], summary="The table for 2026 shows higher demand than before."), "2026"),
    ("year: the card's lowest value is not said to be of a year", dict(facts=[demand_now], readings=[demand_card],
                                                                      summary="The lowest figure, 105.52 mb/d, was for 2026."), "2026"),
    ("month: tied to its value, the month before is no period", dict(facts=[doc_month],
                                                                    summary="OPEC+ crude production will be 41,450 kb/d in 2026-11, up from 2026-10."), "2026"),
    ("days: a cover written as a count of days", dict(facts=[cover], summary="US crude stocks have risen for 24.4 days in a row."), "24.4"),
    ("days: a cover as a length of time", dict(facts=[cover_opec], summary="Stocks have been building for 61 days."), "61"),
    ("days: a cover as 'the last 61 days'", dict(facts=[cover_opec], summary="Commercial onland stocks covered the last 61 days of demand."), "61"),
    # the tester's second set (26 Dec 2026): a length of time said with the word before "days", with "during", as a streak
    ("days: a cover as '61 straight days'", dict(facts=[cover_opec], summary="Stocks have built for 61 straight days."), "61"),
    ("days: a cover as '61 consecutive days'", dict(facts=[cover_opec], summary="Stocks rose on 61 consecutive days."), "61"),
    ("days: a cover as '61 successive days'", dict(facts=[cover_opec], summary="Stocks rose on 61 successive days."), "61"),
    ("days: a cover as 'during 61 days'", dict(facts=[cover_opec], summary="Stocks rose during 61 days."), "61"),
    ("days: a cover as 'a 61-day streak'", dict(facts=[cover_opec], summary="Stocks are on a 61-day streak."), "61"),
    ("days: a cover as 'days ago'", dict(facts=[cover_opec], summary="The low was 61 days ago."), "61"),
    ("time: the right time of another release, the same day", dict(facts=[], readings=[calendar],
                                                                  summary="The CFTC report comes at 15:30 UTC on 2026-12-30."), "not the time of the release named"),
    ("time: a time the calendar gives on another day", dict(facts=[], readings=[calendar],
                                                            summary="The EIA report comes at 21:30 UTC on 2026-12-30."), _NO_TIME),
    ("time: the date before the time is another release's day", dict(facts=[], readings=[calendar],
                                                                     summary="The EIA report for the week to 2026-12-29 is at 21:30 UTC."), "not the time of the release named"),
    ("time: two releases' times changed over in one sentence", dict(facts=[], readings=[calendar],
                                                                    summary="The EIA report on 2026-12-30 comes at 20:30 UTC and the CFTC report at 15:30 UTC."),
     "not the time of the release named"),
    ("time: another release of the same publisher, named in full, at this day's hour",
     dict(facts=[], readings=[calendar], summary="The EIA Weekly Natural Gas Storage report comes on 2026-12-30 at 15:30 UTC."), "not the time of the release named"),
    ("time: no release is named", dict(facts=[], readings=[calendar], summary="On 2026-12-30 something is due at 15:30 UTC."), "name the release"),
    ("weekday: the day of the release, from the date of the positions", dict(facts=[], readings=[calendar],
                                                                             summary="The CFTC report with the positions of 2026-12-28 comes out on Monday."), "Monday"),
    ("weekday: of another date in the sentence", dict(facts=[], readings=[calendar],
                                                      summary="The API report of 2026-12-29 and the EIA report come on Tuesday."), "Tuesday"),
    ("weekday: a holiday's weekday, with the report's date in the sentence", dict(facts=[], readings=[calendar],
                                                                                  summary="Monday's holiday moves the CFTC report to 2027-01-04."), "Monday"),
    # found by the planted mistakes on the second form (8 of 39 were not seen by the cases above): the measure form of
    # days for a value that is not in days or not that number; a year where no year goes, beside its own change; a
    # weekly card's year; the card's lowest value; a month beside the other month's figure
    ("days: a rate per day, written as a measure in days", dict(facts=[runs], summary="Refinery runs stood at 24.4 days."), "24.4"),
    ("days: degree days, written as a measure in days", dict(facts=[cdd], summary="The cooling season total stood at 1,539 days."), "1,539"),
    ("days: a cover of 24.4 written as 24 days", dict(facts=[cover], summary="Days of supply stood at 24 days on 2026-12-11."), "24"),
    ("year: after 'to', beside its own change", dict(facts=[demand], summary="World oil demand rose 0.12 mb/d to 2026."), "2026"),
    ("year: the year of a weekly series' card, beside its value", dict(facts=[], readings=[stocks_card],
                                                                     summary="US crude stocks were 414,417 thousand barrels in 2026."), "2026"),
    ("year: the card's lowest value given to its latest year", dict(facts=[demand_now], readings=[demand_card],
                                                                  summary="The lowest figure of 105.52 mb/d was for 2026."), "2026"),
    ("month: the two months' values changed over", dict(facts=[doc_change],
                                                      summary="OPEC+ crude production was 41,200 kb/d in 2026-11 against 41,450 kb/d in 2026-10."), "2026"),
    ("month: another month than the monthly series' own", dict(facts=[doc_month], summary="OPEC+ crude production was 41,450 kb/d in 2026-10."), "2026"),
    ("month: the month of a DAILY series' date", dict(facts=[wti_first], summary="WTI spot was 88.10 USD/bbl in 2026-11."), "2026"),
    ("month: a contract no tool returned, by a monthly series' month",
     dict(facts=[doc_month], summary="The 2026-11 contract settled at 41,450."), "2026"),
    ("time: the API's hour on the EIA's day", dict(facts=[], readings=[calendar],
                                                    summary="The EIA Weekly Petroleum Status Report is due on 2026-12-30 at 21:30 UTC."), _NO_TIME),
    ("time: an hour the calendar does not hold", dict(facts=[], readings=[calendar],
                                                       summary="The EIA Weekly Petroleum Status Report is due on 2026-12-30 at 16:00 UTC."), _NO_TIME),
    ("time: no UTC after it", dict(facts=[], readings=[calendar], summary="The EIA report is due on 2026-12-30 at 15:30."), "with UTC after it"),
    ("time: another zone", dict(facts=[], readings=[calendar], summary="The EIA report is due on 2026-12-30 at 10:30 ET."), "with UTC after it"),
    ("time: no date in its sentence", dict(facts=[], readings=[calendar], summary="The EIA report comes out at 15:30 UTC."), "beside its date"),
    ("time: the day written after it is another event's", dict(facts=[], readings=[calendar],
                                                               summary="On 2026-12-30 the CFTC report is out; the API follows at 21:30 UTC on 2026-12-31."), _NO_TIME),
    ("time: no calendar is cited", dict(facts=[cover], summary="Days of supply were 24.4 days on 2026-12-11 at 15:30 UTC."), "15"),
    ("weekday: not the weekday of the date beside it", dict(facts=[], readings=[calendar],
                                                            summary="The EIA report is listed for 2026-12-30, the usual Thursday slot."), "Thursday"),
    ("weekday: a date before it, with other words between", dict(facts=[], readings=[calendar],
                                                                 summary="The EIA report of 2026-12-30 was first expected on Wednesday."), "Wednesday"),
    ("time: 'the report after that' names no release", dict(facts=[], readings=[calendar],
                                                            summary="The report after that is listed for 2026-12-31 at 15:30 UTC."), "name the release"),
    ("weekday: no date in its sentence", dict(facts=[], readings=[calendar], summary="The shift would come from a Monday holiday."), "Monday"),
    ("weekday: beside a date no tool returned", dict(facts=[], readings=[calendar], summary="The report came on Wednesday 2026-12-16."), "Wednesday"),
    ("weekday: a month's name is still refused beside a date", dict(facts=[], readings=[calendar],
                                                                     summary="The December report is listed for 2026-12-30."), "December"),
]


# ---- EIA's outlook by edition (readings.eia_outlook, 27 Dec 2026) -----------------------------------------------------
# Three readings as the tool gives them, with the figures of the lake of 27 Dec 2026. A figure there is one agency's
# forecast for a year, as one monthly edition gave it, and the edition's month is not a month of data.
def _outlook(what, words, units, v, text):
    return Reading(key=f"eia_outlook:{what}:2027", period=dt.date(2026, 12, 1), units=units,
                   title=f"EIA's outlook for 2027, with 2026 beside it: {words}, by its newest edition and the editions before it",
                   series_ids=["STEO_EDITIONS.X.2027.M", "STEO_EDITIONS.X.2026.M"], values=v, value_units={k: units for k in v},
                   context=f"EIA's Short-Term Energy Outlook of 2026-12 gives {words} for 2027 as {v['latest_edition']:.2f} {units}. "
                           "2027 has not ended: the figure is EIA's forecast, not a measurement. " + text)


ol_brent = _outlook("brent", "the Brent crude oil spot price", "dollars per barrel",
                    {"latest_edition": 85.166667, "edition_before": 86.0, "change_from_edition_before": -0.833333,
                     "three_editions_before": 74.0, "change_over_three_editions": 11.166667, "first_edition": 54.0,
                     "change_since_first_edition": 31.166667, "year_before": 96.17, "change_on_year_before": -11.003333},
                    "The edition of 2026-11 had 86.00: revised down by 0.83 in one edition. The edition of 2026-09 had 74.00: revised up "
                    "by 11.17 over three editions. The first edition to cover 2027, that of 2026-01, had 54.00: revised up by 31.17 "
                    "since. For 2026 the same edition has 96.17: a fall of 11.00 from 2026 to 2027.")
ol_cons = _outlook("world_consumption", "world consumption of liquid fuels", "million barrels per day",
                   {"latest_edition": 104.363513, "edition_before": 104.352524, "change_from_edition_before": 0.010989,
                    "three_editions_before": 104.981727, "change_over_three_editions": -0.618214, "first_edition": 106.087221,
                    "change_since_first_edition": -1.723708, "year_before": 102.454344, "change_on_year_before": 1.909169,
                    "change_on_year_before_in_edition_before": 1.973471, "change_of_growth": -0.064302},
                   "The edition of 2026-11 had 104.35: revised up by 0.01 in one edition. The edition of 2026-09 had 104.98: revised "
                   "down by 0.62 over three editions. The first edition to cover 2027, that of 2026-01, had 106.09: revised down by "
                   "1.72 since. For 2026 the same edition has 102.45: a rise of 1.91 from 2026 to 2027. In the edition of 2026-11 that "
                   "change from 2026 to 2027 was +1.97: growth revised down by 0.06.")
ol_bal = _outlook("world_balance", "the world balance of liquid fuels (production less consumption)", "million barrels per day",
                  {"latest_edition": 3.813713, "edition_before": 4.049986, "change_from_edition_before": -0.236273,
                   "three_editions_before": 4.895723, "change_over_three_editions": -1.08201, "first_edition": 2.09001,
                   "change_since_first_edition": 1.723703, "year_before": -0.576275, "change_on_year_before": 4.389988},
                  "The edition of 2026-11 had 4.05: revised down by 0.24 in one edition. The edition of 2026-09 had 4.90: revised down "
                  "by 1.08 over three editions. The first edition to cover 2027, that of 2026-01, had 2.09: revised up by 1.72 since. "
                  "For 2026 the same edition has -0.58: a rise of 4.39 from 2026 to 2027.")
OUTLOOK_RIGHT = [
    dict(readings=[ol_brent], summary="EIA's latest outlook puts Brent for 2027 at 85.17 dollars per barrel."),
    dict(readings=[ol_brent], summary="EIA's outlook of 2026-12 gives the Brent crude oil spot price for 2027 as 85.17 dollars per barrel, a forecast."),
    dict(readings=[ol_brent], summary="The edition of 2026-11 had 86.00, so the forecast was revised down by 0.83."),
    dict(readings=[ol_brent], summary="EIA cut its 2027 Brent forecast by 0.83 dollars per barrel in the latest edition."),
    dict(readings=[ol_brent], summary="Over three editions the forecast was revised up by 11.17 dollars per barrel."),
    dict(readings=[ol_brent], summary="EIA expects Brent to average 85.17 dollars per barrel in 2027, down from 96.17 in 2026."),
    dict(readings=[ol_brent], summary="EIA forecasts a fall of 11.00 dollars per barrel from 2026 to 2027."),
    dict(readings=[ol_brent], summary="The first edition to cover 2027, that of 2026-01, had 54.00."),
    dict(readings=[ol_cons], summary="EIA forecasts world consumption of 104.36 million barrels per day in 2027, a rise of 1.91 on 2026."),
    dict(readings=[ol_cons], summary="EIA revised that growth down by 0.06 million barrels per day in its latest edition."),
    dict(readings=[ol_bal], summary="EIA's outlook has a surplus of 3.81 million barrels per day for 2027."),
    dict(readings=[ol_bal], summary="EIA's forecast surplus for 2027 was revised down by 0.24 million barrels per day from the edition of 2026-11."),
    dict(readings=[ol_bal], summary="EIA's outlook has a surplus of 3.81 million barrels per day for 2027, against -0.58 for 2026."),
    dict(readings=[ol_bal], summary="EIA forecasts a surplus of 3.81 million barrels per day for 2027 after a deficit of 0.58 in 2026."),
    dict(readings=[ol_bal], summary="EIA forecasts a surplus for 2027, after -0.58 million barrels per day for 2026."),
    # how a forecast and its revisions are said (the tester's probe, 27 Dec 2026)
    dict(readings=[ol_brent], summary="EIA cuts its 2027 Brent forecast by 0.83 dollars per barrel in the latest edition."),
    dict(readings=[ol_brent], summary="EIA lowered its 2027 Brent forecast by 0.83 dollars per barrel, to 85.17."),
    dict(readings=[ol_brent], summary="EIA raises its 2027 Brent forecast by 11.17 dollars per barrel over three editions."),
    dict(readings=[ol_brent], summary="EIA has lifted its 2027 Brent forecast by 11.17 dollars per barrel over three editions."),
    dict(readings=[ol_brent], summary="EIA's 2027 forecast is 11.00 below its 96.17 for 2026."),
    dict(readings=[ol_brent], summary="EIA's 2027 forecast is 11.00 dollars per barrel lower than its forecast for 2026."),
    dict(readings=[ol_brent], summary="EIA forecasts that Brent falls by 11.00 dollars per barrel from 2026 to 2027."),
    dict(readings=[ol_cons], summary="EIA forecasts world oil demand to grow by 1.91 million barrels per day in 2027."),
    dict(readings=[ol_cons], summary="EIA lowered its forecast of demand growth by 0.06 million barrels per day."),
    # a year and an edition's month belong to the figures of their own clause
    dict(readings=[ol_brent], summary="The edition of 2026-11 had 86.00, and over three editions the forecast was revised up by 11.17."),
    dict(readings=[ol_brent], summary="The edition of 2026-11 had 86.00, against 85.17 in EIA's latest outlook."),
    dict(readings=[ol_brent], summary="For 2027, EIA forecasts 85.17 dollars per barrel, and for 2026, 96.17."),
    dict(readings=[ol_brent], summary="EIA's forecast was 54.00 in the edition of 2026-01 and 86.00 in that of 2026-11."),
    dict(readings=[ol_bal], summary="EIA's outlook has the balance at +3.81 million barrels per day for 2027."),
    dict(readings=[ol_brent], summary="The forecast was revised down by 0.83 from the edition of 2026-11 and up by 11.17 from that of 2026-09."),
    dict(readings=[ol_brent], summary="Since the edition of 2026-01 EIA's forecast for 2027 has been revised up by 31.17 dollars per barrel."),
    dict(readings=[ol_cons], summary="In the edition of 2026-11 EIA forecast a rise of 1.97 million barrels per day from 2026 to 2027."),
    # a number that is also another reading's value is not held to the outlook's rules: it may be that one
    dict(readings=[ol_brent, freight.model_copy(update={"values": {"latest": 85.17, "percentile": 96.0, "years": 3, "spell_days": 110}})],
         summary="The tanker freight proxy is at 85.17 USD."),
]
OUTLOOK_WRONG = [  # (what is wrong, the answer, the reason it must be refused for)
    ("outlook: the edition's month read as the month of a price", dict(readings=[ol_brent], summary="Brent was 85.17 dollars per barrel in 2026-12."), "is a figure of EIA's outlook for 2027"),
    ("outlook: a forecast said as today's price", dict(readings=[ol_brent], summary="Brent is at 85.17 dollars per barrel."), "is a figure of EIA's outlook for 2027"),
    ("outlook: a forecast said as the Librarian's own", dict(readings=[ol_brent], summary="Brent will average 85.17 dollars per barrel in 2027."), "is a figure of EIA's outlook for 2027"),
    ("outlook: a revision down called a rise", dict(readings=[ol_brent], summary="EIA raised its 2027 Brent forecast by 0.83 dollars per barrel in the latest edition."), "described as a rise"),
    ("outlook: 'revised up' for a revision down", dict(readings=[ol_brent], summary="The forecast was revised up by 0.83 from the edition of 2026-11."), "described as a rise"),
    ("outlook: a year the reading does not hold", dict(readings=[ol_brent], summary="EIA's latest outlook puts Brent for 2028 at 85.17 dollars per barrel."), "2028"),
    ("outlook: the figure for the year before given to the year", dict(readings=[ol_brent], summary="EIA's latest outlook puts Brent for 2027 at 96.17 dollars per barrel."), "is EIA's figure for 2026"),
    ("outlook: the year's figure given to the year before", dict(readings=[ol_brent], summary="EIA's outlook puts Brent for 2026 at 85.17 dollars per barrel."), "is EIA's figure for 2027"),
    ("outlook: an edition the reading does not hold", dict(readings=[ol_brent], summary="The edition of 2026-10 had 86.00."), "10"),
    ("outlook: one edition's figure given to another", dict(readings=[ol_brent], summary="The edition of 2026-09 had 86.00."), "is the figure of the edition of 2026-11"),
    ("outlook: the newest figure given to the edition before", dict(readings=[ol_brent], summary="The edition of 2026-11 had 85.17."), "is the figure of the edition of 2026-12"),
    ("outlook: a fall between the two years called a rise", dict(readings=[ol_brent], summary="EIA forecasts a rise of 11.00 dollars per barrel from 2026 to 2027."), "described as a rise"),
    ("outlook: a revision said as a move of the price", dict(readings=[ol_brent], summary="Brent rose 11.17 dollars per barrel over three months."), "is a figure of EIA's outlook"),
    ("outlook: forecast growth said as growth that happened", dict(readings=[ol_cons], summary="World consumption grew by 1.91 million barrels per day."), "is a figure of EIA's outlook"),
    ("outlook: growth revised down called revised up", dict(readings=[ol_cons], summary="EIA revised that growth up by 0.06 million barrels per day in its latest edition."), "described as a rise"),
    ("outlook: a surplus called a deficit", dict(readings=[ol_bal], summary="EIA's outlook has a deficit of 3.81 million barrels per day for 2027."), "a surplus; the sentence says deficit"),
    ("outlook: a surplus said as stocks drawing", dict(readings=[ol_bal], summary="EIA forecasts stocks drawing by 3.81 million barrels per day in 2027."), "a surplus; the sentence says drawing"),
    ("outlook: a deficit called a surplus", dict(readings=[ol_bal], summary="EIA forecasts a surplus of 0.58 million barrels per day for 2026."), "a deficit; the sentence says surplus"),
    ("outlook: a balance said without whose it is", dict(readings=[ol_bal], summary="Stocks drew by 3.81 million barrels per day."), "is a figure of EIA's outlook"),
    ("outlook: EIA's figure given to the IEA", dict(readings=[ol_brent], summary="The IEA's latest outlook puts Brent for 2027 at 85.17 dollars per barrel."), "another agency"),
]
OUTLOOK_WRONG += [  # from the probe that followed two planted mistakes no sentence had caught (27 Dec 2026)
    ("outlook: a one-edition revision given to an older edition", dict(readings=[ol_brent], summary="The forecast was revised down by 0.83 in the edition of 2026-09."),
     "is worked out from the editions of 2026-11 and 2026-12"),
    ("outlook: a three-edition revision given to the edition before", dict(readings=[ol_brent], summary="The forecast was revised up by 11.17 from the edition of 2026-11."),
     "is worked out from the editions of 2026-09 and 2026-12"),
    ("outlook: the newest edition's change between the years given to the edition before", dict(readings=[ol_brent],
                                                                                              summary="EIA's edition of 2026-11 has a fall of 11.00 from 2026 to 2027."),
     "is worked out from the edition of 2026-12"),
    ("outlook: the edition before's growth given to the newest edition", dict(readings=[ol_cons],
                                                                            summary="In the edition of 2026-09 EIA forecast a rise of 1.97 million barrels per day from 2026 to 2027."),
     "is worked out from the edition of 2026-11"),
    ("outlook: 'lowered' for a revision up", dict(readings=[ol_brent], summary="EIA lowered its 2027 Brent forecast by 11.17 dollars per barrel over three editions."),
     "described as a fall"),
    ("outlook: 'raises' for a revision down", dict(readings=[ol_brent], summary="EIA raises its 2027 Brent forecast by 0.83 dollars per barrel."), "described as a rise"),
    ("outlook: 'grow' for a fall between the years", dict(readings=[ol_brent], summary="EIA forecasts Brent to grow by 11.00 dollars per barrel from 2026 to 2027."),
     "described as a rise"),
    ("outlook: 'above' for a fall between the years", dict(readings=[ol_brent], summary="EIA's 2027 forecast is 11.00 above its 96.17 for 2026."), "described as a rise"),
    ("outlook: 'higher than' for a fall between the years", dict(readings=[ol_brent],
                                                                summary="EIA's 2027 forecast is 11.00 dollars per barrel higher than its forecast for 2026."), "described as a rise"),
    ("outlook: 'falls' for a rise in consumption", dict(readings=[ol_cons], summary="EIA forecasts that world consumption falls by 1.91 million barrels per day in 2027."),
     "described as a fall"),
    ("outlook: the two years exchanged in one sentence", dict(readings=[ol_brent], summary="EIA expects Brent to average 85.17 dollars per barrel in 2026, down from 96.17 in 2027."),
     "is EIA's figure for 2027; the sentence names 2026"),
    ("outlook: two editions' figures exchanged in one sentence", dict(readings=[ol_brent], summary="EIA's forecast was 86.00 in the edition of 2026-01 and 54.00 in that of 2026-11."),
     "is the figure of the edition of 2026-11; the sentence names the edition of 2026-01"),
    ("outlook: the edition named in a clause before the figure", dict(readings=[ol_brent], summary="In the edition of 2026-11, EIA's forecast for 2027 was 85.17 dollars per barrel."),
     "is the figure of the edition of 2026-12"),
    ("outlook: the year named in a clause before the figure", dict(readings=[ol_brent], summary="For 2027, EIA forecasts 96.17 dollars per barrel."),
     "is EIA's figure for 2026"),
    ("outlook: a surplus written with a minus sign", dict(readings=[ol_bal], summary="EIA forecasts a deficit of -3.81 million barrels per day for 2027."),
     "written with a minus sign"),
    ("outlook: a surplus written with a minus sign, the word right", dict(readings=[ol_bal], summary="EIA's outlook has the balance at -3.81 million barrels per day for 2027."),
     "written with a minus sign"),
    ("outlook: a deficit written with a plus sign", dict(readings=[ol_bal], summary="EIA's outlook has the balance at +0.58 million barrels per day for 2026."),
     "written with a plus sign"),
]
# The direction of a change is said in the figure's own clause (the reviewer's sentences, 27 Dec 2026; WTI rose 1.20)
OUTLOOK_RIGHT += [
    dict(facts=[wti_up], summary="As Saudi Arabia cuts output, WTI is 1.20 USD/bbl higher on the week."),
    dict(facts=[wti_up], summary="As refiners cut runs, WTI is 1.20 USD/bbl higher on the week."),
    dict(facts=[wti_up], summary="WTI rose 1.20 USD/bbl, below expectations."),
    dict(facts=[wti_up], summary="While output falls, WTI rises 1.20 USD/bbl on the week."),
    dict(facts=[wti_up], summary="As expected, WTI rose 1.20 USD/bbl."),
    dict(facts=[wti_up], summary="Since 2026-11-10, WTI is 1.20 USD/bbl higher."),
    dict(facts=[wti_up], summary="Output fell, and WTI is 1.20 USD/bbl higher on the week."),
    # Known, and it costs a retry and nothing worse: "WTI rose on the week, and by 1.20 USD/bbl." is sent back, because
    # ", and" ends the clause the verb stands in though the subject is the same.
]
OUTLOOK_WRONG += [
    ("direction: an earlier clause's verb said of the figure (grows)", dict(facts=[wti_up], summary="As demand grows, WTI is 1.20 USD/bbl lower on the week."), "described as a fall"),
    ("direction: an earlier clause's verb said of the figure (rises)", dict(facts=[wti_up], summary="While output rises, WTI is 1.20 USD/bbl lower on the week."), "described as a fall"),
    ("direction: an earlier clause's verb said of the figure (rose)", dict(facts=[wti_up], summary="As demand rose, WTI is 1.20 USD/bbl lower on the week."), "described as a fall"),
    ("direction: the earlier clause opens with 'when'", dict(facts=[wti_up], summary="When demand grows, WTI is 1.20 USD/bbl lower on the week."), "described as a fall"),
    ("direction: the earlier clause opens with 'since'", dict(facts=[wti_up], summary="Since output rises, WTI is 1.20 USD/bbl lower on the week."), "described as a fall"),
    ("direction: the earlier clause opens with 'with'", dict(facts=[wti_up], summary="With demand rising, WTI is 1.20 USD/bbl lower on the week."), "described as a fall"),
    ("direction: the earlier clause ends with ', and'", dict(facts=[wti_up], summary="Demand grows, and WTI is 1.20 USD/bbl lower on the week."), "described as a fall"),
    ("direction: the earlier clause ends with ', but'", dict(facts=[wti_up], summary="Demand rose, but WTI is 1.20 USD/bbl lower on the week."), "described as a fall"),
]
# ---- air travel (readings.air_travel, 27 Dec 2026) -------------------------------------------------------------------
# The reading as the tool gives it, with the figures of the lake of 27 Dec 2026: one day's count, the average of seven
# days, and that average a year earlier on the same dates and on the same weekdays.
air = Reading(key="air_travel:us", period=dt.date(2026, 12, 25), units="persons",
              title="US air travel: people screened at TSA checkpoints, seven days against a year earlier",
              series_ids=["TSA.PASSENGERS.D"],
              values={"last_day": 1978631.0, "week_average": 2519098.571429, "week_average_year_before_same_dates": 2608990.0,
                      "change_on_same_dates": -89891.428571, "change_pct_on_same_dates": -3.445449,
                      "week_average_year_before_same_weekdays": 2593471.857143, "change_on_same_weekdays": -74373.285714,
                      "change_pct_on_same_weekdays": -2.867711},
              value_units={k: "persons" for k in ("last_day", "week_average", "week_average_year_before_same_dates", "change_on_same_dates",
                                                  "week_average_year_before_same_weekdays", "change_on_same_weekdays")},
              context="TSA screened 2,519,099 people a day at US airport checkpoints on average in the seven days to 2026-12-25 (1,978,631 on "
                      "2026-12-25 itself). In the same seven dates a year earlier, 2025-12-19 to 2025-12-25, the average was 2,608,990: a fall of "
                      "3.45%. In the seven days on the same weekdays a year earlier, 2025-12-20 to 2025-12-26, it was 2,593,472: a fall of 2.87%. "
                      "A holiday is near these weeks (Christmas Day, New Year's Day). Only the same dates a year earlier stand as many days from "
                      "each: that is the like-for-like comparison.")
OUTLOOK_RIGHT += [
    dict(readings=[air], summary="TSA screened an average of 2,519,099 people a day in the seven days to 2026-12-25, down 3.45% on the same dates a year earlier."),
    dict(readings=[air], summary="Air travel is down 2.87% on the same weekdays a year earlier, at 2,519,099 people a day over seven days."),
    dict(readings=[air], summary="TSA screened 1,978,631 people on 2026-12-25."),
    dict(readings=[air], summary="The seven-day average is 2,519,099, against 2,608,990 on the same dates a year earlier."),
    dict(readings=[air], summary="US air travel is below last year: the seven-day average is down 3.45% on the same dates and down 2.87% on the same weekdays."),
    dict(readings=[air], summary="About 2.52 million people a day passed TSA checkpoints over the last seven days."),
    dict(readings=[air], summary="On the same dates a year earlier, the average was 2,608,990 people a day."),
    dict(readings=[air], summary="Air travel is down 3.45% on the same dates a year earlier. It is one sign of demand for jet fuel."),
    dict(readings=[air], summary="On the same dates a year earlier, the like-for-like comparison, air travel is down 3.45%."),
    dict(readings=[air], summary="Air travel is down 3.45% on the same dates a year earlier. That is the like-for-like comparison."),
    dict(readings=[air], summary="The seven-day average is 89,891 fewer than on the same dates a year earlier."),
    dict(readings=[air], summary="Air travel is down 3.45% on the same calendar days a year earlier."),
    dict(readings=[air], summary="Air travel is down 2.87% on the same days of the week a year earlier."),
    dict(readings=[air], summary="On the same dates a year earlier, the average was 2,608,990, and TSA screened 1,978,631 people on 2026-12-25."),
    dict(readings=[air], summary="On average, TSA screened 2,519,099 people a day in the seven days to 2026-12-25, and 1,978,631 on 2026-12-25 itself."),
    dict(facts=[wti_up], summary="WTI is 1.20 USD/bbl more than a week ago."),
    dict(readings=[air], summary="TSA screened 2,519,099 people a day on average in the seven days to 2026-12-25, and 1,978,631 on 2026-12-25 itself."),
    dict(readings=[air], summary="The average of seven days was 2,593,472 on the same weekdays a year earlier, so air travel is down 2.87% on the same weekdays."),
    dict(readings=[air], summary="The seven-day average of 2.52 million people a day is a fall of 89,891 on the same dates a year earlier, a fall of 3.45%."),
    # a count of people a day written with "a day" alone (the live answer of 27 Dec 2026: sent back)
    dict(readings=[air], summary="TSA screened an average of 2,519,099 people a day in the seven days to 2026-12-25, a fall of 3.45% on the same dates "
                                 "a year earlier (2,608,990 a day, 2025-12-19 to 2025-12-25)."),
    dict(readings=[air], summary="The seven-day average was 2,519,099 a day, against 2,608,990 a day on the same dates a year earlier."),
    # "the two years" a comparison with the year before stands on are not a window (the paid check of 27 Dec 2026: a
    # caveat in this form was sent back four times and the question ran out)
    dict(readings=[air], summary="Air travel is down 3.45% on the same dates a year earlier.",
         caveats=["The week includes Christmas Day, and the holiday sits on different days in the two years compared."]),
    dict(readings=[air], summary="Air travel is down 3.45% on the same dates a year earlier. Christmas fell on a different weekday in each of the two years."),
    dict(readings=[air], summary="The holiday falls on different weekdays in the two years."),
    dict(readings=[ol_brent], summary="EIA's forecast for Brent differs between the two years."),
    # a number that is also another reading's value is not held to these rules: it may be that one
    dict(readings=[air, freight.model_copy(update={"values": {"latest": 2519099.0, "percentile": 96.0, "years": 3, "spell_days": 110}})],
         summary="The tanker freight proxy is at 2,519,099."),
]
OUTLOOK_WRONG += [
    ("air travel: the average said of one day", dict(readings=[air], summary="TSA screened 2,519,099 people on 2026-12-25."), "is the average of seven days"),
    ("air travel: the average in millions said of one day", dict(readings=[air], summary="TSA screened 2.52 million people on 2026-12-25."), "is the average of seven days"),
    ("air travel: one day's count said as the average", dict(readings=[air], summary="TSA screened 1,978,631 people a day on average in the seven days to 2026-12-25."),
     "is the count of one day"),
    ("air travel: the dates' percent under the weekdays' name", dict(readings=[air], summary="Air travel is down 3.45% on the same weekdays a year earlier."),
     "the sentence says the same weekdays"),
    ("air travel: the weekdays' percent under the dates' name", dict(readings=[air], summary="Air travel is down 2.87% on the same dates a year earlier."),
     "the sentence says the same dates"),
    ("air travel: a percent with no word on what it is measured against", dict(readings=[air], summary="TSA screened 1,978,631 people on 2026-12-25, down 3.45% on a year earlier."),
     "has to say so"),
    ("air travel: the percent given to jet fuel", dict(readings=[air], summary="Jet fuel demand is down 3.45% on the year."), "does not speak of fuel"),
    ("air travel: the percent given to jet fuel, the comparison named", dict(readings=[air], summary="Jet fuel demand is down 3.45% on the same dates a year earlier."),
     "does not speak of fuel"),
    # the reviewer's sentences (27 Dec 2026): a word for people lifted the fuel rule, and only "fuel" started it
    ("air travel: fuel demand, with TSA named", dict(readings=[air], summary="TSA numbers point to jet fuel demand down 3.45% on the same dates a year earlier."),
     "does not speak of fuel"),
    ("air travel: fuel use, with passengers named", dict(readings=[air], summary="Fewer airline passengers cut jet fuel use 3.45% on the same dates a year earlier."),
     "does not speak of fuel"),
    ("air travel: 'jet demand'", dict(readings=[air], summary="Jet demand is down 3.45% on the same dates a year earlier."), "does not speak of fuel"),
    ("air travel: kerosene", dict(readings=[air], summary="Kerosene demand is down 3.45% on the same dates a year earlier."), "does not speak of fuel"),
    ("air travel: a figure with fuel in a clause of the same sentence", dict(readings=[air],
                                                                             summary="Air travel, one sign of jet fuel demand, is down 3.45% on the same dates a year earlier."),
     "does not speak of fuel"),
    ("air travel: the other comparison called like for like", dict(readings=[air],
                                                                   summary="On the same weekdays a year earlier, the like-for-like comparison, air travel is down 2.87%."),
     "like-for-like comparison is the same dates"),
    ("air travel: the other comparison called like for like in the next sentence", dict(readings=[air],
                                                                                        summary="Air travel is down 2.87% on the same weekdays a year earlier. That is the like-for-like comparison."),
     "like-for-like comparison is the same dates"),
    ("air travel: the average said of one day, 'week' elsewhere in the sentence", dict(readings=[air],
                                                                                       summary="TSA screened 2,519,099 people on 2026-12-25, the busiest day of the week."),
     "is the average of seven days"),
    ("air travel: the average said of the last day itself", dict(readings=[air], summary="In the week to 2026-12-25, TSA screened 2,519,099 people on 2026-12-25 itself."),
     "is the average of seven days"),
    ("air travel: one day's count as a rate over seven days", dict(readings=[air], summary="In the seven days to 2026-12-25, TSA screened 1,978,631 people a day."),
     "is the count of one day"),
    ("air travel: one day's count as a rate over the week", dict(readings=[air], summary="TSA screened 1,978,631 people a day over the past week."), "is the count of one day"),
    ("direction: 'less' after a rise", dict(facts=[wti_up], summary="WTI is 1.20 USD/bbl less than a week ago."), "described as a fall"),
    ("air travel: a fall called a rise", dict(readings=[air], summary="Air travel is up 3.45% on the same dates a year earlier."), "described as a rise"),
    ("air travel: the dates' average under the weekdays' name", dict(readings=[air], summary="The average of seven days was 2,608,990 on the same weekdays a year earlier."),
     "the sentence says the same weekdays"),
    ("air travel: the comparison named in the clause before, the wrong one", dict(readings=[air], summary="On the same weekdays a year earlier, air travel was down 3.45%."),
     "the sentence says the same weekdays"),
    ("air travel: 'on average' in a clause before one day's count", dict(readings=[air], summary="On average, TSA screened 1,978,631 people a day."), "is the count of one day"),
    ("air travel: a count of people a barrel", dict(readings=[air], summary="The seven-day average was 2,519,099 a barrel."), "2,519,099"),
    ("air travel: a rate a day said of a price", dict(facts=[wti_up], summary="WTI is at 88.10 a day."), "88.10"),
    ("air travel: a percent no reading holds", dict(readings=[air], summary="Air travel is down 6.45% on the same dates a year earlier."), "6.45"),
    # two years as a WINDOW stay refused beside a reading that compares two years
    ("window: 'the last two years' beside a year-on-year reading", dict(readings=[air], summary="Over the last two years air travel has grown."), "window of 2 years"),
    ("window: the same in a caveat", dict(readings=[air], summary="Air travel is down 3.45% on the same dates a year earlier.",
                                          caveats=["Over the last two years air travel has grown."]), "window of 2 years"),
    ("window: 'the two-year average', a word of comparing in the sentence", dict(readings=[air], summary="The two-year average is different."), "window of 2 years"),
    ("window: 'two years of data'", dict(readings=[air], summary="The comparison spans two years of checkpoint data."), "window of 2 years"),
    ("window: 'in the two years to' a date", dict(readings=[air], summary="Air travel differed in the two years to 2026-12-25."), "window of 2 years"),
    ("window: 'of the two years of data'", dict(readings=[air], summary="Both are averages of the two years of data."), "window of 2 years"),
    ("window: 'in the two years' with no word of comparing", dict(readings=[air], summary="Air travel grew in the two years."), "window of 2 years"),
    ("window: 'the past two years compared'", dict(readings=[air], summary="Air travel is different in the past two years compared."), "window of 2 years"),
    # the tester's four (27 Dec 2026, on the first form): the words go on to a span, or the comparing stands elsewhere
    # in the sentence ("same" is in nearly every air travel sentence)
    ("window: 'the two years earlier'", dict(readings=[air], summary="Air travel is down 3.45% on the same dates a year earlier.",
                                             caveats=["Travel was the same in each of the two years earlier."]), "window of 2 years"),
    ("window: 'the two years prior'", dict(readings=[air], summary="Air travel is down 3.45% on the same dates a year earlier.",
                                           caveats=["The average for the two years prior is higher, compared with now."]), "window of 2 years"),
    ("window: 'in the two years,' and the comparing after a comma", dict(readings=[air], summary="Air travel is down 3.45% on the same dates a year earlier.",
                                                                         caveats=["In the two years, compared with now, travel grew."]), "window of 2 years"),
    ("window: 'for the two years', with 'compared' and 'same' elsewhere", dict(readings=[air],
        summary="Air travel compared with the same dates is lower, the lowest for the two years."), "window of 2 years"),
    ("window: 'in both of the two years' with no word of differing", dict(readings=[air], summary="Air travel fell in both of the two years."), "window of 2 years"),
    ("window: a word of differing in an earlier clause only", dict(readings=[air], summary="The weeks are different, and air travel grew in the two years."), "window of 2 years"),
    # with a word of differing or "between" before them, only the words after decide ('earlier', 'prior': a planted
    # mistake that took them out of the list was named by no sentence)
    ("window: 'different in the two years earlier'", dict(readings=[air], summary="Air travel was different in the two years earlier."), "window of 2 years"),
    ("window: 'between the two years prior'", dict(readings=[air], summary="The gap between the two years prior was larger."), "window of 2 years"),
    # the tester's two nits on 62d310d (idea 446): "compared with" a year, and the two years named by their numbers
    ("window: 'in the two years compared with' a year", dict(readings=[air], summary="Travel grew in the two years compared with 2024."), "window of 2 years"),
    ("window: the same after a word of differing", dict(readings=[air], summary="Air travel was different in the two years compared with the years before."), "window of 2 years"),
    ("window: 'between the two years' and their numbers", dict(readings=[air], summary="Travel rose between the two years 2025 and 2026."), "window of 2 years"),
    ("window: 'same' is no word of differing", dict(readings=[air], summary="Air travel on the same dates grew in the two years."), "window of 2 years"),
    ("window: 'the average of the two years compared'", dict(readings=[air], summary="The average of the two years compared is higher."), "window of 2 years"),
    # the form holds the word "two": three years compared are no comparison this reading makes
    ("window: 'the three years compared'", dict(readings=[air], summary="The holiday sits on different days in the three years compared."), "window of 3 years"),
    # the form frees its own words only: another window in the same sentence is still held
    ("window: the form, and 'the last two years' in the same sentence", dict(readings=[air],
        summary="The holiday sits on different days in the two years compared, and over the last two years air travel has grown."), "window of 2 years"),
    ("window: the form, and a five-year average in the same sentence", dict(readings=[air],
        summary="The holiday sits on different days in the two years compared, and the five-year average is higher."), "window of 5 years"),
    # and the form is not read at all without a reading that sets its figure against the year before
    ("window: 'the two years compared' beside a plain fact", dict(facts=[wti_up], summary="WTI was different in the two years compared."), "window of 2 years"),
]
# ---- the adviser's answer review, first batch (27 Dec 2026; ideas 453, 458, 459) -------------------------------
# A reading whose history is shorter than the window asked for, as engine._reading and readings.shorter_text write
# it: the live answer to "How steep is the Brent backwardation, and how unusual is that?" called a gap ranked over
# 388 days "near its three-year norm".
_SHORT_COUNTER = ("Shorter history: ICE.BRENT.M12.D begins on 2025-12-01, so these figures are taken over the 388 days since then, "
                  "not over 3 years. That is under half the window asked for: where the latest figure sits in so short a stretch "
                  "does not say what is usual over a longer one.")
short_gap = Reading(key="spread_stats:ICE.BRENT.M1.D,ICE.BRENT.M12.D:3",
                    title=("Brent futures M1 and Brent futures M12: the spread (first minus second) against its own history, "
                           "since 2025-12-01 (388 days, not the 3 years asked for)"),
                    period=dt.date(2026, 12, 24), units="USD/bbl", series_ids=["ICE.BRENT.M1.D", "ICE.BRENT.M12.D"],
                    values={"observations": 269.0, "current_spread": 15.69, "mean": 14.093457, "zscore": 0.170158,
                            "percentile": 57.434944, "years": 3.0},
                    value_units={"current_spread": "USD/bbl", "mean": "USD/bbl", "zscore": "1"},
                    context="Window 2023-12-27 to 2026-12-24. current_spread = first minus second on the latest common date.",
                    counter=_SHORT_COUNTER,
                    request={"tool": "spread_stats", "action": "spread",
                             "body": {"series_a": "ICE.BRENT.M1.D", "series_b": "ICE.BRENT.M12.D", "start": "2023-12-27", "end": "2026-12-24"}})
# A record whose three-month stretch is scored on 16 episodes, 14 of them apart (the live reading of 27 Dec 2026)
rec_crude = Reading(key="record:crude_undersupplied", title="What followed the earlier times: US commercial crude stocks below every level "
                    "of the same week in the previous five years", period=dt.date(2026, 12, 18), units="percent", series_ids=["PET.WCESTUS1.W", "PET.RWTC.D"],
                    values={"episode_count": 17.0, "holds_now": 0.0, "episode_gap_days": 35.0,
                            "after_1m.trading_days": 21.0, "after_1m.median_change_pct": 0.11, "after_1m.usual_median_change_pct": 0.84,
                            "after_1m.higher_share_pct": 53.0, "after_1m.episode_count": 17.0, "after_1m.separate_count": 17.0,
                            "after_3m.trading_days": 63.0, "after_3m.median_change_pct": 3.1, "after_3m.usual_median_change_pct": 2.02,
                            "after_3m.higher_share_pct": 69.0, "after_3m.episode_count": 16.0, "after_3m.separate_count": 14.0},
                    value_units={"holds_now": "1"},
                    context=("To 2026-12-18 it held in 17 episodes. What the WTI spot price did afterwards, in percent: after one month a median "
                             "change of +0.11% against a usual +0.84%, higher in 53% of 17 episodes; after three months a median change of "
                             "+3.10% against a usual +2.02%, higher in 69% of 16 episodes. An episode is scored over a stretch only when the "
                             "whole stretch after it exists, and episodes closer together than the stretch share days: the table gives "
                             "how many do not overlap."))
_REC = ("Across 17 earlier episodes, after three months the median change in WTI spot was +3.10% against a usual +2.02%, "
        "higher in 69% of 16 episodes.")
# a second record: the count apart of one stretch (14) is the count scored of another, and one stretch's share (12
# percent) is the number of its episodes scored
rec_two = Reading(key="record:crack_stretched", title="What followed the earlier times", period=dt.date(2026, 12, 18), units="percent", series_ids=["PET.RWTC.D"],
                  values={"episode_count": 17.0, "after_3m.median_change_pct": 3.1, "after_3m.usual_median_change_pct": 2.02,
                          "after_3m.higher_share_pct": 69.0, "after_3m.episode_count": 16.0, "after_3m.separate_count": 14.0,
                          "after_6m.median_change_pct": 4.2, "after_6m.usual_median_change_pct": 3.5,
                          "after_6m.higher_share_pct": 60.0, "after_6m.episode_count": 14.0, "after_6m.separate_count": 14.0,
                          "after_1y.median_change_pct": -6.4, "after_1y.usual_median_change_pct": 5.5,
                          "after_1y.higher_share_pct": 12.0, "after_1y.episode_count": 12.0, "after_1y.separate_count": 10.0})
OUTLOOK_RIGHT += [
    # the span the reading has, or no span at all
    dict(readings=[short_gap], summary="The M1 to M12 gap of 15.69 USD/bbl is at the 57.43 percentile of the 388 days since 2025-12-01."),
    dict(readings=[short_gap], summary="The M1 to M12 gap of 15.69 USD/bbl is at the 57.43 percentile of its own history, with a z-score of 0.17."),
    # the years asked for, named beside the span it has (as the model's own caveat wrote it) or denied
    dict(readings=[short_gap], summary="The M1 to M12 gap is 15.69 USD/bbl.",
         caveats=["The twelfth month begins on 2025-12-01, so the statistics cover 388 days rather than three years."]),
    dict(readings=[short_gap], summary="The M1 to M12 gap is 15.69 USD/bbl, ranked over a history that is not three years long."),
    # a reading that has its three years is said so, as before
    dict(readings=[freight], summary="The freight proxy is at the 96.0 percentile of its last three years."),
    # a record: the count scored alone, and both counts in one sentence
    dict(readings=[rec_crude], summary=_REC),
    dict(readings=[rec_crude], summary=_REC[:-1] + ", and of those 16 episodes, 14 episodes do not overlap."),
    dict(readings=[rec_crude], summary=_REC, caveats=["Of the 16 episodes scored over three months, 14 episodes do not overlap."]),
    # the form the send-back gives
    dict(readings=[rec_crude], summary="After three months the price was higher in 69% of cases: of the 16 episodes scored, 14 episodes do not overlap."),
    dict(readings=[rec_crude], summary="After one month the median change was +0.11% against a usual +0.84%, higher in 53% of 17 episodes."),
    # the day it begins alone, and the count of its days alone, each beside the years asked for
    dict(readings=[short_gap], summary="Since 2025-12-01, less than the three years asked for, the gap has averaged 14.09 USD/bbl."),
    dict(readings=[short_gap], summary="Over its 388 days of history, short of three years, the gap has averaged 14.09 USD/bbl."),
    # a count that is the number apart of one stretch and the number scored of another is a number scored
    dict(readings=[rec_two], summary="The median change was +4.20% against a usual +3.50%, higher in 60% of 14 episodes."),
]
OUTLOOK_WRONG += [
    ("span: 'its three-year norm' of a reading that has 388 days", dict(readings=[short_gap],
        summary="The M1 to M12 gap of 15.69 USD/bbl is near its three-year norm, at the 57.43 percentile of its own history."), "the history is shorter"),
    ("span: 'the last 3 years' of the same reading", dict(readings=[short_gap],
        summary="The M1 to M12 gap of 15.69 USD/bbl is at the 57.43 percentile of the last 3 years."), "the history is shorter"),
    ("span: 'over three years' of its mean", dict(readings=[short_gap],
        summary="Over three years the gap has averaged 14.09 USD/bbl, and it is 15.69 USD/bbl now."), "the history is shorter"),
    ("span: the years asked for, in a caveat", dict(readings=[short_gap], summary="The M1 to M12 gap is 15.69 USD/bbl.",
        caveats=["The percentile is taken over three years of the spread."]), "the history is shorter"),
    ("span: another reading's window does not carry over to a plain fact", dict(facts=[wti_up], readings=[short_gap],
        summary="WTI rose 1.20 USD/bbl on the week, and the Brent gap is at the 57.43 percentile of three years."), "the history is shorter"),
    ("span: a window no reading has, beside the short one", dict(readings=[short_gap],
        summary="The M1 to M12 gap of 15.69 USD/bbl is at the 57.43 percentile of the last five years."), "window of 5 years"),
    ("record: the count apart given as the sample", dict(readings=[rec_crude],
        summary="After three months the median change was +3.10% against a usual +2.02%, on a sample of 14 non-overlapping episodes."), "do not overlap"),
    ("record: the count apart in the place of the count scored", dict(readings=[rec_crude],
        summary="After three months the median change was +3.10% against a usual +2.02%, higher in 69% of 14 episodes."), "do not overlap"),
]
OUTLOOK_WRONG += [
    # a count of a record without its noun: the hint names the noun once ("14 episodes"; it read "14 episodess")
    ("record: a count without its noun", dict(readings=[rec_crude], summary=_REC[:-1] + ", 14 of them apart."), "as in '14 episodes')"),
    # the count scored stands in the sentence only as a percent: it is not given
    ("record: the count apart, with the count scored only as a percent", dict(readings=[rec_two],
        summary="The median change was -6.40% against a usual +5.50%, higher in 12% of 10 episodes."), "do not overlap"),
]
# ---- traffic through the Strait of Hormuz (readings.hormuz_traffic, 30 Dec 2026) -------------------------------------
# The reading as the tool gives it, with the figures of the lake of 30 Dec 2026.
hormuz = Reading(key="hormuz_traffic:week", period=dt.date(2026, 12, 23), units="transits",
                 title="Strait of Hormuz transits: UKMTO's count first, PortWatch's count, and the level of 2022",
                 series_ids=["UKMTO.HORMUZ.TOTAL.W", "UKMTO.HORMUZ.TANKERS.W", "PORTWATCH.HORMUZ.TRANSITS.D", "PORTWATCH.HORMUZ.TANKERS.D"],
                 values={"portwatch_2022_a_day": 93.528767, "portwatch_2022_tankers_a_day": 57.726027, "ukmto_week": 176.0, "ukmto_a_day": 25.142857,
                         "ukmto_pct_of_2022": 26.882485, "ukmto_tankers_week": 111.0, "ukmto_tankers_a_day": 15.857143, "ukmto_tankers_pct_of_2022": 27.469659,
                         "portwatch_week": 25.0, "portwatch_a_day": 3.571429, "portwatch_tankers_week": 6.0, "portwatch_tankers_a_day": 0.857143,
                         "portwatch_pct_of_2022": 3.818535, "portwatch_tankers_pct_of_2022": 1.484846},
                 value_units={"portwatch_2022_a_day": "vessels/day", "portwatch_2022_tankers_a_day": "vessels/day", "ukmto_week": "transits",
                              "ukmto_a_day": "transits/day", "ukmto_pct_of_2022": "percent", "ukmto_tankers_week": "transits",
                              "ukmto_tankers_a_day": "transits/day", "ukmto_tankers_pct_of_2022": "percent", "portwatch_week": "vessels",
                              "portwatch_a_day": "vessels/day", "portwatch_tankers_week": "vessels", "portwatch_tankers_a_day": "vessels/day",
                              "portwatch_pct_of_2022": "percent", "portwatch_tankers_pct_of_2022": "percent"},
                 context="UKMTO corroborated 176 transits of the Strait of Hormuz in the seven days to 2026-12-23, 25.1 a day; 111 of them were tankers, "
                         "15.9 a day. IMF PortWatch, which counts only the ships that broadcast their position, counted 25 vessels in the same seven days, "
                         "3.6 a day, 6 of them tankers. The level to measure against is IMF PortWatch's average of 2022 (another count than UKMTO's: "
                         "PortWatch counts the ships that broadcast their position): 93.5 vessels a day, 57.7 of them tankers. 2022 was the busiest full "
                         "year of PortWatch's count from 2019 to 2025, so it is a high level to measure against. UKMTO's count of all "
                         "vessels is 26.9% of that 2022 level, and its count of tankers 27.5%: two different counts, so a rough measure. Both counts "
                         "are minimums. A transit is one ship, not a cargo: neither count says how many barrels passed.")
OUTLOOK_RIGHT += [
    dict(readings=[hormuz], summary=hormuz.context),
    dict(readings=[hormuz], summary="UKMTO corroborated 176 transits of the Strait of Hormuz in the seven days to 2026-12-23, 25.1 a day; 111 of them were tankers, 15.9 a day."),
    dict(readings=[hormuz], summary="UKMTO corroborated 176 transits in the week to 2026-12-23, about 25 a day. PortWatch counted 25 vessels in the same seven days."),
    dict(readings=[hormuz], summary="Traffic is far below the level of 2022: UKMTO counted 25.1 transits a day in the week to 2026-12-23, against 93.5 vessels a day "
                                    "in 2022 by PortWatch's count, a different count."),
    dict(readings=[hormuz], summary="UKMTO's count is 26.9% of the 2022 level, and its tanker count 27.5%."),
    # the year stands in the sentence before the percent
    dict(readings=[hormuz], summary="No: UKMTO corroborated 111 tanker transits in the week to 2026-12-23, 15.9 a day. In 2022 PortWatch counted 57.7 tankers a day. "
                                    "That is 27.5% of the earlier level."),
    # barrels named to say what the counts do not show
    dict(readings=[hormuz], summary="UKMTO corroborated 176 transits in the seven days to 2026-12-23. The counts do not say how many barrels passed."),
    dict(readings=[hormuz], summary="UKMTO corroborated 176 transits in the seven days to 2026-12-23, which says nothing about barrels."),
    dict(readings=[hormuz], summary="IMF PortWatch, which counts only ships that broadcast, saw 25 vessels in the same seven days, 3.6 a day, 6 of them tankers."),
    dict(readings=[hormuz], summary="UKMTO corroborated 176 transits in the week to 2026-12-23, of which 111 were tankers."),
    dict(readings=[hormuz], summary="PortWatch's own count is 3.8% of its 2022 level."),
    dict(readings=[hormuz], summary="UKMTO counted 176 transits in the week to 2026-12-23. The level is PortWatch's average of 2022, its busiest full year from 2019 to 2025."),
    # a percent beside the level's owner: PortWatch is named for the level, the percent is UKMTO's (four drafts of fourteen in the paid check of 30 Dec 2026)
    dict(readings=[hormuz], summary="UKMTO counted 176 transits in the seven days to 2026-12-23, 25.1 a day. That is about 26.9% of PortWatch's 2022 average of "
                                    "93.5 vessels a day, a rough comparison between two different counts."),
    dict(readings=[hormuz], summary="Against PortWatch's average of 2022, which was 57.7 tankers a day, that weekly tanker figure is 27.5%."),
    dict(readings=[hormuz], summary="UKMTO corroborated 176 transits in the week to 2026-12-23, 26.9% of PortWatch's 2022 level of 93.5 vessels a day."),
]
OUTLOOK_WRONG += [
    ("Hormuz: the average a day said as the week's count", dict(readings=[hormuz], summary="UKMTO corroborated 25.1 transits in the seven days to 2026-12-23."),
     "is an average a day"),
    # 25 is PortWatch's count of the week and, rounded, UKMTO's average a day: of UKMTO it is the second, and owes "a day"
    ("Hormuz: the average a day, rounded, said as the week's count", dict(readings=[hormuz], summary="UKMTO corroborated 25 transits in the seven days to 2026-12-23."),
     "is an average a day"),
    ("Hormuz: PortWatch's count of the week said of UKMTO", dict(readings=[hormuz], summary="UKMTO corroborated 3.6 transits a day in the seven days to 2026-12-23."),
     "is IMF PortWatch's count; the sentence says it of UKMTO"),
    ("Hormuz: UKMTO's count said of PortWatch", dict(readings=[hormuz], summary="PortWatch counted 176 vessels in the seven days to 2026-12-23."),
     "is UKMTO's count; the sentence says it of PortWatch"),
    ("Hormuz: UKMTO's tanker count said of PortWatch", dict(readings=[hormuz], summary="PortWatch counted 111 tankers in the same seven days."),
     "is UKMTO's count; the sentence says it of PortWatch"),
    ("Hormuz: the count of all vessels said of tankers", dict(readings=[hormuz], summary="UKMTO corroborated 176 tankers in the seven days to 2026-12-23."),
     "is a count of all vessels; the sentence says it of tankers"),
    ("Hormuz: the week's count said as a day's", dict(readings=[hormuz], summary="UKMTO corroborated 111 transits a day in the week to 2026-12-23."),
     "is the count of seven days"),
    ("Hormuz: a percent of the level with no year", dict(readings=[hormuz], summary="UKMTO's count is 26.9% of the normal level."), "has to name the year 2022"),
    # the tester's L1 (30 Dec 2026): a figure of tankers alone with no word of tankers
    ("Hormuz: the tankers' percent said of the count", dict(readings=[hormuz], summary="UKMTO's count is 27.5% of the 2022 level."), "is a figure of tankers"),
    ("Hormuz: the tankers' level said of all vessels", dict(readings=[hormuz], summary="In 2022 PortWatch counted 57.7 vessels a day."), "is a figure of tankers"),
    ("Hormuz: the tankers' week said of all transits", dict(readings=[hormuz], summary="UKMTO corroborated 111 transits in the seven days to 2026-12-23."),
     "is a figure of tankers"),
    ("Hormuz: PortWatch's percent of the level said of UKMTO", dict(readings=[hormuz], summary="UKMTO's count is 3.8% of the 2022 level."),
     "is IMF PortWatch's count; the sentence says it of UKMTO"),
    ("Hormuz: the level of 2022 with no year", dict(readings=[hormuz], summary="Normal traffic is 93.5 vessels a day."), "has to name the year 2022"),
    ("Hormuz: the level of 2022 said as this week's count", dict(readings=[hormuz], summary="PortWatch counted 93.5 vessels a day in the seven days to 2026-12-23."),
     "has to name the year 2022"),
    ("Hormuz: the level of 2022 given to UKMTO", dict(readings=[hormuz], summary="UKMTO corroborated 93.5 transits a day in 2022."),
     "is IMF PortWatch's count; the sentence says it of UKMTO"),
    ("Hormuz: a count given as barrels a day", dict(readings=[hormuz], summary="UKMTO corroborated 176 transits in the week to 2026-12-23, about 25 million barrels a day."),
     "does not speak of barrels"),
    ("Hormuz: a count given as barrels", dict(readings=[hormuz], summary="About 176 million barrels passed in the week to 2026-12-23."), "does not speak of barrels"),
    ("Hormuz: a count beside a cargo in barrels", dict(readings=[hormuz], summary="UKMTO corroborated 176 transits in the week to 2026-12-23, carrying 176 barrels."),
     "does not speak of barrels"),
]
HORMUZ_LIMIT = [
    # the word tankers in the sentence or the one before lets a tankers' figure through, whatever it is said of (the tester's L2, 30 Dec 2026)
    ("Hormuz: the tankers' percent said of the count, after a sentence about tankers", dict(readings=[hormuz],
        summary="PortWatch counted 6 tankers in the same week. UKMTO's count is 27.5% of the 2022 level.")),
    ("Hormuz: the tankers' week said of vessels other than tankers", dict(readings=[hormuz], summary="UKMTO counted 111 vessels other than tankers in the week to 2026-12-23.")),
    # a percent in a sentence that names PortWatch alone is read as measured against PortWatch's level, whoever's count it is
    ("Hormuz: UKMTO's percent of the level said of PortWatch's own count", dict(readings=[hormuz], summary="PortWatch's own count is 26.9% of its 2022 level.")),
    # the percent of all vessels under the tankers' name: the rule reads the words right after a count, not a percent's subject
    ("Hormuz: the all-vessels percent said of tankers", dict(readings=[hormuz], summary="UKMTO's tanker count is 26.9% of the 2022 level.")),
    # a verdict the figures do not bear: the check holds the figures, not the word
    ("Hormuz: 'traffic is normal' beside a count at a quarter of the 2022 level", dict(readings=[hormuz],
        summary="UKMTO corroborated 176 transits in the week to 2026-12-23, so traffic through Hormuz is normal.")),
]
# Idea 532 (31 Dec 2026): a key's year after a possessive. "its 2022 mean" and "PortWatch's 2022 mean of all vessels" are
# the data server's own words in the signals reading, and the release gate's case week_watch was sent back for the
# year (the tester found the cause: the year's place was "the 2022 level" and never "its 2022 level").
signals_2022 = Reading(key="signals:live", title="The server's signals and contradictions, live", period=D, units="as each metric", series_ids=[],
                       values={"metric.cape_share_vs_2022": 14.2, "metric.hormuz_ukmto_ratio": 0.27, "metric.hormuz_transits_ratio": 0.01,
                               "hormuz_transits_low.threshold": 0.5},
                       context=("Signal firing: hormuz_transits_low (elevated, theme flows): Hormuz transits against 2022, the higher of two counts' "
                                "ratios 0.27 is below the 0.5 threshold (PortWatch's tanker count at 0.01 of its 2022 mean, UKMTO's corroborated "
                                "count 0.27 of PortWatch's 2022 mean of all vessels)."),
                       request={"tool": "signals", "action": "derived_signals", "body": {}})
OUTLOOK_RIGHT += [
    dict(readings=[signals_2022], summary="Hormuz transits are low: UKMTO's corroborated count is 0.27 of PortWatch's 2022 level."),
    dict(readings=[signals_2022], summary="PortWatch's tanker count is at 0.01 of its 2022 mean."),
    dict(readings=[signals_2022], summary="UKMTO's count stands far below PortWatch's 2022 mean of all vessels."),
    dict(readings=[signals_2022], summary="Transits by both counts are far below their 2022 level."),
    dict(readings=[signals_2022], summary="Transits are far below the 2022 level."),
]
OUTLOOK_RIGHT += [
    # the tester's forms (31 Dec 2026): "its own", a plural's apostrophe, a name that ends in a sign, a curly apostrophe
    dict(readings=[signals_2022], summary="PortWatch's tanker count is at 0.01 of its own 2022 mean."),
    dict(readings=[signals_2022], summary="Transits are far below the two counts' 2022 level."),
    dict(readings=[signals_2022], summary="Transits are far below PortWatch\u2019s 2022 mean."),
    dict(readings=[signals_2022], summary="That is another matter than OPEC+'s 2022 level."),
]
# The tester's M1 (31 Dec 2026): a fact of the reading's own series, holding the reading's own value, does not make that
# value "a figure of something else". 17 of 21 paid answers carried such a fact, so the rules were off in the usual answer.
hz_tankers = SeriesFact(series_id="UKMTO.HORMUZ.TANKERS.W", name="UKMTO tanker transits of the Strait of Hormuz", units="transits",
                        latest_period=dt.date(2026, 12, 23), latest_value=111.0)
hz_total = SeriesFact(series_id="UKMTO.HORMUZ.TOTAL.W", name="UKMTO transits of the Strait of Hormuz", units="transits",
                      latest_period=dt.date(2026, 12, 23), latest_value=176.0)
OUTLOOK_RIGHT += [
    dict(readings=[hormuz], facts=[hz_tankers, hz_total],
         summary="UKMTO corroborated 176 transits of the Strait of Hormuz in the seven days to 2026-12-23, 25.1 a day; 111 of them were tankers, 15.9 a day."),
    dict(readings=[hormuz], facts=[hz_tankers, hz_total], summary="UKMTO gives no daily tanker count in this data; its latest figure is 111 tankers in the "
                                                                  "seven days to 2026-12-23, or 15.9 a day."),
    # a fact of PortWatch's DAILY count is a day's count: a day's 6 vessels is not the week's 6 tankers (the tester's N2)
    dict(readings=[hormuz], facts=[SeriesFact(series_id="PORTWATCH.HORMUZ.TRANSITS.D", name="IMF PortWatch transits of the Strait of Hormuz", units="vessels",
                                              latest_period=dt.date(2026, 12, 27), latest_value=3.0, lookback_days=8, base_period=dt.date(2026, 12, 19),
                                              base_value=6.0, change_abs=-3.0, change_pct=-50.0)],
         summary="PortWatch counted 6 vessels on 2026-12-19."),
    # a fact of ANOTHER series that holds the same number still explains it
    dict(readings=[hormuz], facts=[imports.model_copy(update={"latest_value": 176.0, "also": {}})],
         summary="PortWatch aside, US crude imports were 176 thousand barrels a day on 2026-11-13."),
]
OUTLOOK_WRONG += [
    ("Hormuz, with the fact of UKMTO's tanker week: UKMTO's tanker count said of PortWatch", dict(readings=[hormuz], facts=[hz_tankers, hz_total],
        summary="PortWatch counted 111 tankers in the same seven days."), "is UKMTO's count; the sentence says it of PortWatch"),
    ("Hormuz, with the fact: the week's tanker count said as a day's", dict(readings=[hormuz], facts=[hz_tankers, hz_total],
        summary="UKMTO corroborated 111 tankers a day in the week to 2026-12-23."), "is the count of seven days"),
    ("Hormuz, with the fact: the count of all vessels said of tankers", dict(readings=[hormuz], facts=[hz_tankers, hz_total],
        summary="UKMTO corroborated 176 tankers in the seven days to 2026-12-23."), "is a count of all vessels; the sentence says it of tankers"),
    ("Hormuz, with the fact: UKMTO's count given to PortWatch after a semicolon", dict(readings=[hormuz], facts=[hz_tankers, hz_total],
        summary="UKMTO says traffic is low; PortWatch counted 111 tankers in the seven days to 2026-12-23."), "is UKMTO's count; the sentence says it of PortWatch"),
    ("year after a possessive: a year no key holds, after 'its own'", dict(readings=[signals_2022], summary="PortWatch's tanker count is at 0.01 of its own 2021 mean."), "2021"),
    ("year after a possessive: a year no key holds, after a plural's apostrophe", dict(readings=[signals_2022], summary="Transits are far below the two counts' 2021 level."), "2021"),
    ("year after a possessive: a year no key holds", dict(readings=[signals_2022], summary="PortWatch's tanker count is at 0.01 of its 2021 level."), "2021"),
    ("year after a possessive: a year no key holds, after a name", dict(readings=[signals_2022], summary="Transits are far below PortWatch's 2021 mean."), "2021"),
    ("year after a possessive: a shortened 'is' owns nothing", dict(readings=[signals_2022], summary="It's 2022 barrels below the mean."), "2022"),
    ("year after a possessive: a shortened 'is', of a rate", dict(readings=[signals_2022], summary="That's 2022 vessels a day."), "2022"),
    ("year after a possessive: no word after the year", dict(readings=[signals_2022], summary="Transits could reach its 2022."), "2022"),
    ("year after a possessive: the year as a quantity after it", dict(readings=[signals_2022], summary="UKMTO's count rose to 2022."), "2022"),
]
# Idea 504 (31 Dec 2026): a group ranked, and a part against the rest of its total, through the whole sentence check
storage_eu = Reading(key="storage_rank:eu", period=dt.date(2026, 12, 29), units="percent",
                     title="EU gas storage by country: how full, and how much gas held, every country ranked",
                     series_ids=["AGSI.EU.FULL_PCT.D", "AGSI.SK.FULL_PCT.D", "AGSI.DE.FULL_PCT.D", "AGSI.IT.FULL_PCT.D", "AGSI.SE.FULL_PCT.D", "AGSI.PT.FULL_PCT.D",
                                 "AGSI.EU.STORAGE_TWH.D", "AGSI.SE.STORAGE_TWH.D", "AGSI.PT.STORAGE_TWH.D", "AGSI.SK.STORAGE_TWH.D", "AGSI.DE.STORAGE_TWH.D",
                                 "AGSI.IT.STORAGE_TWH.D"],
                     values={"countries_count": 5.0, "full_pct.EU": 54.55, "twh.EU": 617.71, "full_pct.SK": 32.91, "full_pct.DE": 46.08, "full_pct.IT": 68.4,
                             "full_pct.SE": 90.51, "full_pct.PT": 95.51, "twh.SE": 0.08, "twh.PT": 3.41, "twh.SK": 12.44, "twh.DE": 113.98, "twh.IT": 140.11},
                     value_units={"countries_count": "1", "full_pct.EU": "percent", "twh.EU": "TWh", "full_pct.SK": "percent", "full_pct.DE": "percent",
                                  "full_pct.IT": "percent", "full_pct.SE": "percent", "full_pct.PT": "percent", "twh.SE": "TWh", "twh.PT": "TWh", "twh.SK": "TWh",
                                  "twh.DE": "TWh", "twh.IT": "TWh"},
                     context="Of the 5 EU countries with gas storage in the data, the least full on 2026-12-29 were Slovakia (32.91%), Germany (46.08%), Italy (68.40%), "
                             "Sweden (90.51%) and Portugal (95.51%); the fullest were Portugal (95.51%), Sweden (90.51%) and Italy (68.40%). The EU as a whole was "
                             "54.55% full. By the gas held, the smallest stores were Sweden (0.08 TWh), Portugal (3.41 TWh) and Slovakia (12.44 TWh), and the largest "
                             "Italy (140.11 TWh), Germany (113.98 TWh) and Slovakia (12.44 TWh); the EU as a whole held 617.71 TWh. How full a country's storage is "
                             "says nothing of how much gas it holds.")
permian = Reading(key="part_of_total:BH.United_States.Permian.W:365", period=dt.date(2026, 12, 30), units="Rigs",
                  title="Permian against the rest of the United States: the part, the rest and the total",
                  series_ids=["BH.United_States.Permian.W", "BH.United_States.Total.W"],
                  values={"part": 280.0, "part_before": 247.0, "part_change": 33.0, "part_change_pct": 13.360324, "rest": 334.0, "rest_before": 299.0,
                          "rest_change": 35.0, "rest_change_pct": 11.705686, "total": 614.0, "total_before": 546.0, "total_change": 68.0,
                          "total_change_pct": 12.454212, "part_share_pct": 45.602606, "part_share_pct_before": 45.238095, "lookback_days": 365.0,
                          "days_between": 365.0},
                  context="On 2026-12-30 Baker Hughes counted 280 Permian rigs of 614 in the United States; the rest of the United States had 334. From 2025-12-30 "
                          "to 2026-12-30 Permian rose by 33 (13.36%), the rest rose by 35 (11.71%) and the total rose by 68 (12.45%). In percent Permian rose by "
                          "more than the rest. Permian was 45.60% of the total on 2026-12-30, against 45.24% on 2025-12-30.")
permian.value_units = {k: ("percent" if "pct" in k else "days" if k in ("lookback_days", "days_between") else "Rigs") for k in permian.values}
OUTLOOK_RIGHT += [
    dict(readings=[storage_eu], summary=storage_eu.context),
    dict(readings=[storage_eu], summary="Sweden holds the least gas of the EU countries with storage, 0.08 TWh, though its storage is 90.51% full; the least full is "
                                        "Slovakia, at 32.91%."),
    dict(readings=[storage_eu], summary="By the gas held, the smallest stores are Sweden (0.08 TWh), Portugal (3.41 TWh) and Slovakia (12.44 TWh). The EU as a whole "
                                        "held 617.71 TWh on 2026-12-29 and was 54.55% full."),
    dict(readings=[permian], summary=permian.context),
    dict(readings=[permian], summary="Yes, a little: the Permian rose by 33 rigs (13.36%) on the year to 280, while the rest of the United States rose by 35 to 334 "
                                     "(11.71%)."),
    dict(readings=[permian], summary="The Permian count rose 13.36% from 2025-12-30 to 2026-12-30 while rigs elsewhere rose 11.71%, and the US total rose 12.45%."),
    dict(readings=[permian], summary="Yes, on a percentage basis: the Permian rose by 33 rigs (13.36%) to 280, while the rest of the United States rose by 35 rigs "
                                     "(11.71%) to 334, so the rest of the country added slightly more rigs in absolute terms."),
    dict(readings=[permian], summary="The Permian count rose 13.36% to 280 rigs, against a rise of 11.71% to 334 in the rest of the country."),
    # "in rig terms" is the count (the release gate of 1 Jan 2027 sent this true draft back)
    dict(readings=[permian], summary="Yes, on a year's view: the Permian rose by 33 rigs (13.36%) from 2025-12-30 to 2026-12-30, to 280, while the rest of the "
                                     "United States rose by 35 rigs (11.71%), to 334. The Permian's share of the national total edged up to 45.60% from "
                                     "45.24%, so the rest grew slightly faster in rig terms but the Permian grew faster in percent terms."),
    dict(readings=[permian], summary="The Permian rose by 33 rigs (13.36%) and the rest rose by 35 rigs (11.71%), so in rig-count terms the rest grew faster."),
    dict(readings=[permian], summary="The Permian rose by 33 rigs (13.36%) and the rest rose by 35 rigs (11.71%), so in number terms the rest grew faster."),
    dict(readings=[permian], summary="The Permian rose by 33 rigs (13.36%) and the rest rose by 35 rigs (11.71%), so in terms of rigs the rest grew faster."),
    dict(readings=[storage_eu], summary="Portugal, Sweden and Italy are the fullest, at 95.51%, 90.51% and 68.40%."),
    dict(readings=[storage_eu], summary="Portugal was the fullest EU gas store at 95.51% full, and Slovakia was the emptiest by fullness at 32.91% full, against "
                                        "54.55% for the EU as a whole."),
    # the reading's own lookback of 365 days is one year (a caveat of the paid check of 31 Dec 2026 was sent back for it)
    dict(readings=[permian], summary="Over one year the Permian rose by 33 rigs (13.36%), while the rest of the United States rose by 35 (11.71%)."),
]
OUTLOOK_WRONG += [
    ("rank: the least gas said of the least full country (the adviser's 078)", dict(readings=[storage_eu],
        summary="Slovakia has the least gas in storage of the EU countries, at 32.91% full."), 'says "least gas" of Slovakia'),
    ("rank: two countries' figures changed over", dict(readings=[storage_eu], summary="The least full were Slovakia (46.08%) and Germany (32.91%)."),
     "the sentence says it of Slovakia"),
    ("rank: a country's figure with no country", dict(readings=[storage_eu], summary="The emptiest store was at 32.91%."), "has to name the country it is of"),
    ("rank: a figure no country has", dict(readings=[storage_eu], summary="Slovakia is the least full, at 33.91%."), "33.91"),
    ("rest: the total's change said of the rest (the adviser's 089)", dict(readings=[permian],
        summary="The Permian rose 13.36% on the year, against 12.45% for the rest of the United States."), "is the total's, which includes Permian"),
    ("rest: the part's and the rest's changes changed over", dict(readings=[permian], summary="The Permian rose 11.71% and the rest rose 13.36%."),
     "is the figure of the rest; the sentence says it of Permian"),
    ("rest: the rest's count with no word of the rest", dict(readings=[permian], summary="The US count stands at 334 rigs."), "has to say it of the rest"),
    ("rest: a rise said as a fall", dict(readings=[permian], summary="The rest of the United States fell by 35 rigs."), "is described as a fall"),
    # which moved more (the tester's M1 on 76d02bc; a known limit until then)
    ("rest: 'held up worse' where the part rose by more in percent", dict(readings=[permian],
        summary="The Permian held up worse than the rest, which rose 11.71%."), 'says "worse" of Permian'),
    ("rest: 'less than the rest' where the part rose by more", dict(readings=[permian],
        summary="The Permian rose by 13.36%, less than the rest, which rose by 11.71%."), 'says "less" of Permian'),
    ("rest: 'faster in rig terms' said of the part, which added fewer rigs", dict(readings=[permian],
        summary="The Permian rose by 33 rigs (13.36%) and the rest rose by 35 rigs (11.71%), so the Permian grew faster in rig terms."), 'says "faster" of Permian'),
    ("rest: 'faster in percent terms' said of the rest", dict(readings=[permian],
        summary="The Permian rose by 33 rigs (13.36%) and the rest rose by 35 rigs (11.71%), so the rest grew faster in percent terms."), 'says "faster" of the rest'),
    ("rest: the share said of the rest", dict(readings=[permian], summary="The rest makes up 45.60% of the total, and rose by 35 rigs (11.71%)."),
     "is Permian's share of the total"),
    ("rank: the gas stocks of the least full country called the lowest", dict(readings=[storage_eu], summary="Slovakia's gas stocks are the lowest in the EU."),
     'says "lowest" of Slovakia'),
    ("rest: a window the reading does not have", dict(readings=[permian],
        summary="Over two years the Permian rose by 33 rigs (13.36%), while the rest of the United States rose by 35 (11.71%)."), "two years"),
]
RANK_LIMIT = [
    # a verdict the figures do not bear: the check holds the figures, not the word
    ("rank: 'short of gas' said of the least full country", dict(readings=[storage_eu], summary="Slovakia is short of gas, with storage 32.91% full.")),
    # a full swap inside one clause that names both and gives the figures before the names
    ("rest: the two percents changed over, the figures before the names", dict(readings=[permian],
        summary="Rigs rose 11.71% and 13.36%, the Permian and the rest in that order.")),
]
OUTLOOK_LIMIT = [
    # a reading that has its three years makes "three-year" sayable in the answer, also of the reading that has not
    ("span: 'three-year norm' of a short reading beside a reading that has three years", dict(readings=[short_gap, freight],
        summary="The M1 to M12 gap of 15.69 USD/bbl is near its three-year norm, and the freight proxy is at the 96.0 percentile of its last three years.")),
    # the span is named, and the short stretch is still called the norm: the check holds the window, not the word
    ("span: 'the norm' of 388 days, with the days named", dict(readings=[short_gap],
        summary="The M1 to M12 gap of 15.69 USD/bbl is near its norm, at the 57.43 percentile of the 388 days since 2025-12-01.")),
    # "the two years compared" is read as a comparison, so a claim about them with no figure passes
    ("window: growth said to differ in the two years, no figure", dict(readings=[air], summary="Air travel grew at different rates in the two years compared.")),
    # the reviewer's LOW 4: the two comparisons named in one clause, their figures exchanged
    ("air travel: two comparisons in one clause, the figures exchanged", dict(readings=[air],
                                                                              summary="Against the same dates and weekdays a year earlier the average fell 2.87% and 3.45%.")),
    # the tester's two false passes (27 Dec 2026): a level after "raised ... to" is held to no direction (it was cut in the
    # last edition and raised over three), and a deficit said in words the balance rule does not read
    ("outlook: 'raised to' a level that was cut in the last edition", dict(readings=[ol_brent], summary="EIA raised its 2027 Brent forecast to 85.17 dollars per barrel.")),
    ("outlook: a surplus said as supply falling short", dict(readings=[ol_bal],
                                                             summary="EIA forecasts world supply to fall short of demand by 3.81 million barrels per day in 2027.")),
    # a year or a month named in a clause AFTER the figure's is not held to it: "..., down from 2026" is true there
    ("outlook: the wrong year named in a clause after the figure", dict(readings=[ol_brent], summary="EIA's outlook puts Brent at 96.17 dollars per barrel, for 2027.")),
    ("outlook: Brent's forecast said of WTI", dict(readings=[ol_brent], summary="EIA's latest outlook puts WTI for 2027 at 85.17 dollars per barrel.")),
]

# ---- the regular retries of the release gate (the live runs of 27 to 29 Dec 2026) -------------------------------------
# Sentences the live model writes in most runs and the check sent back, each true: the figure a revision starts
# FROM took the revision's own direction word ("growth was revised down by 0.06 from the 2026-11 edition's 1.97"),
# and the year of the day a record's count starts from had no place ("in 25 episodes since 1994").
_E27 = "EIA's outlook for 2027 "
rec_since = rec_crude.model_copy(update={"context": "The data begin on 1990-01-05 and the condition could first be tested on 1994-12-30 "
                                                     "(it needs five earlier years). " + rec_crude.context
                                                     + " The latest began on 2019-04-30."})
rec_data = rec_crude.model_copy(update={"context": "The data begin on 1990-01-05. " + rec_crude.context + " The latest began on 2019-04-30."})
_STOCKS = "US commercial crude stocks are below every level of the same week in the previous five years"
OUTLOOK_RIGHT += [
    dict(readings=[ol_cons], summary=_E27 + "has consumption rising by 1.91 million barrels per day, and growth was revised down by 0.06 from the 2026-11 edition's 1.97."),
    dict(readings=[ol_cons], summary=_E27 + "has consumption rising by 1.91, with growth revised down by 0.06 from the 2026-11 edition's 1.97."),
    dict(readings=[ol_cons], summary=_E27 + "has a rise of 1.91; the growth figure was revised down by 0.06 from the 1.97 of the 2026-11 edition."),
    dict(readings=[ol_cons], summary=_E27 + "has a rise of 1.91, against a rise of 1.97 in the 2026-11 edition, so growth was revised down by 0.06."),
    dict(readings=[ol_bal], summary=_E27 + "shows a world surplus of 3.81 million barrels per day, revised down by 0.24 from the 2026-11 edition's 4.05."),
    dict(readings=[rec_since], summary=_STOCKS + ", and that has held in 17 episodes since 1994."),
    dict(readings=[rec_since], summary=_STOCKS + ": 17 episodes since 1994."),
    # the word bound without "by"; and a record whose text gives no day it could first be tested on: the data's start
    dict(readings=[ol_cons], summary=_E27 + "has a rise of 1.91, with growth trimmed 0.06 from the 2026-11 edition's 1.97."),
    dict(readings=[rec_data], summary=_STOCKS + ", and that has held in 17 episodes since 1990."),
    # a second change that shares the word of the first: "<word> by A ... and by B"
    dict(readings=[ol_bal], summary="EIA's outlook in its 2026-12 edition shows a world surplus for 2027 of 3.81 million barrels per day, "
                                    "though that was revised down by 0.24 from the 2026-11 edition and by 1.08 over three editions."),
    dict(readings=[ol_bal], summary=_E27 + "shows a surplus of 3.81, revised down by 0.24 from the 2026-11 edition's 4.05 and by 1.08 over three editions."),
    # the word shared is one that has a figure of its own after "by": a direction word without one, nearer, is passed over
    dict(readings=[ol_bal], summary=_E27 + "shows a surplus of 3.81, revised down by 0.24 from the 4.05 that followed a rise in the edition "
                                           "of 2026-11 a month before and by 1.08 over three editions."),
    # a comma before the "and" does not part the second change from the word it shares (the live draft of 29 Dec 2026)
    dict(readings=[ol_brent], summary=_E27 + "puts Brent at 85.17 dollars per barrel. It was revised up by 11.17 over three editions from 74.00 "
                                             "in the edition of 2026-09, and by 31.17 since the first edition covering 2027."),
    # a figure with "by" before it is a second change, never what the first one started from
    dict(readings=[ol_bal], summary=_E27 + "shows a surplus of 3.81, revised down by 0.24 from the 2026-11 edition, by 1.08 over three editions."),
    dict(readings=[ol_brent], summary=_E27 + "puts Brent at 85.17 dollars per barrel: revised down by 0.83 in one edition but up by 11.17 over three "
                                      "editions from the 74.00 of the edition of 2026-09 and by 31.17 since the first edition."),
]
OUTLOOK_WRONG += [
    # the tester's (29 Dec 2026): the figure is a rise, and no other figure takes the word
    ("base of a revision: 'revised down to' a rise", dict(readings=[ol_cons], summary=_E27 + "has consumption growth revised down to 1.97."), "described as a fall"),
    ("base of a revision: the revision itself the wrong way", dict(readings=[ol_cons],
        summary=_E27 + "has consumption growth revised up by 0.06 from the 2026-11 edition's 1.97."), "'0.06' is described as a rise"),
    ("base of a revision: the base called a decline", dict(readings=[ol_cons],
        summary=_E27 + "has the decline revised down by 0.06 from the 2026-11 edition's 1.97."), "'1.97' is described as a fall"),
    ("base of a revision: the base called a fall, the word further back", dict(readings=[ol_cons],
        summary=_E27 + "has consumption falling, a fall revised down by 0.06 from the 2026-11 edition's 1.97."), "'1.97' is described as a fall"),
    ("base of a revision: a rise said as 'down by ... from' a year", dict(readings=[ol_cons], summary=_E27 + "has consumption down by 1.97 from 2026."), "described as a fall"),
    ("base of a revision: a fall named right before the base", dict(readings=[ol_cons], summary=_E27 + "cut 0.06 from the edition's fall of 1.97."), "'1.97' is described as a fall"),
    ("base of a revision: the surplus revised the wrong way", dict(readings=[ol_bal],
        summary=_E27 + "shows a surplus of 3.81, revised up by 0.24 from the 2026-11 edition's 4.05."), "'0.24' is described as a rise"),
    ("a second change: 'and by' a figure that went the other way", dict(readings=[ol_bal],
        summary=_E27 + "shows a surplus of 3.81, revised down by 0.24 from the 2026-11 edition's 4.05 and by 1.72 since the first edition."), "'1.72' is described as a fall"),
    ("a second change: 'and by' after a word of the wrong way", dict(readings=[ol_brent],
        summary=_E27 + "puts Brent at 85.17 dollars per barrel: revised down by 0.83 in one edition and by 11.17 over three editions from "
                       "the 74.00 of the edition of 2026-09."), "'11.17' is described as a fall"),
    ("a second change: ', and by' a figure that went the other way", dict(readings=[ol_brent],
        summary=_E27 + "puts Brent at 85.17 dollars per barrel. It was revised up by 11.17 over three editions from 74.00 in the edition "
                       "of 2026-09, and by 0.83 from the edition of 2026-11."), "'0.83' is described as a rise"),
    # the word of a clause that "while" opens and a comma closes is not shared across it, as for any figure
    ("a second change: the word stands in an earlier clause", dict(readings=[ol_bal],
        summary="While EIA's outlook for 2027 has the surplus down by 0.24 in one edition, the revision over three editions is larger and by 1.08."),
     "'1.08' is a change and the sentence does not say which way"),
    # the tester's L1 (29 Dec 2026): the noun of a count with no count before it
    ("a count's start: 'the most weeks since'", dict(readings=[rec_since], summary=_STOCKS + ", for the most weeks since 1994."), "1994"),
    ("a count's start: 'more times since ... than ever'", dict(readings=[rec_since], summary=_STOCKS + ", more times since 1994 than ever."), "1994"),
    ("a count's start: the year with no count before it", dict(readings=[rec_since], summary=_STOCKS + ", the lowest since 1994."), "1994"),
    ("a count's start: the year said of a price move", dict(readings=[rec_since], summary=_STOCKS + ", and WTI has risen since 1994."), "1994"),
    ("a count's start: a year the reading does not start from", dict(readings=[rec_since], summary=_STOCKS + ", and that has held in 17 episodes since 1987."), "1987"),
    ("a count's start: the year the latest episode began in", dict(readings=[rec_since], summary=_STOCKS + ", and that has held in 17 episodes since 2019."), "2019"),
    ("a count's start: the data's first year where the text gives a later day it could first be tested on",
     dict(readings=[rec_since], summary=_STOCKS + ", and that has held in 17 episodes since 1990."), "1990"),
    ("a count's start: the year as an amount", dict(readings=[rec_since], summary=_STOCKS + ", and WTI stood at 1994 dollars per barrel."), "1994"),
    ("a count's start: the year of a reading whose text names no start", dict(readings=[rec_crude], summary=_STOCKS + ", and that has held in 17 episodes since 1994."), "1994"),
]

# ---- the rest of the adviser's answer review, day 2 (30 Dec 2026) ----------------------------------------------------
# Readings as the tools give them, with the figures of the lake of 30 Dec 2026. What the checks hold of them: the
# three changes of crude with the reserve, each with its own direction; a correlation said as what it is, of levels;
# no open-or-closed verdict from the arbitrage reading, and its limit first; no direction on a change of nought.
crude_reserve = Reading(
    key="crude_with_reserve:28", period=dt.date(2026, 12, 18), units="Thousand Barrels",
    title="US crude stocks with the Strategic Petroleum Reserve: commercial stocks, the reserve and the two together",
    series_ids=["PET.WCESTUS1.W", "PET.WCSSTUS1.W"],
    values={"commercial": 423309.0, "commercial_before": 418906.0, "commercial_change": 4403.0, "reserve": 259447.0,
            "reserve_before": 273465.0, "reserve_change": -14018.0, "together": 682756.0, "together_before": 692371.0,
            "together_change": -9615.0, "reserve_turns_it": 1.0, "lookback_days": 28.0},
    value_units={**{k: "Thousand Barrels" for k in ("commercial", "commercial_before", "commercial_change", "reserve", "reserve_before",
                                                    "reserve_change", "together", "together_before", "together_change")},
                 "reserve_turns_it": "1", "lookback_days": "days"},
    context=("Over the four weeks from 2026-11-20 to 2026-12-18 US commercial crude stocks rose by 4,403 thousand barrels, to 423,309. "
             "The Strategic Petroleum Reserve fell by 14,018, to 259,447. Commercial crude and the reserve together fell by 9,615, to "
             "682,756. Counted with the reserve, US crude stocks fell over that stretch, where commercial stocks alone rose: say all "
             "three changes. The data does not show where the barrels that left the reserve went."))
corr_levels = Reading(
    key="correlation:PET.RWTC.D,PET.RBRTE.D:3", period=dt.date(2026, 12, 22), units="correlation coefficient",
    title="Cushing, OK WTI Spot Price FOB, Daily, Europe Brent Spot Price FOB, Daily: correlation of the levels, last 3 years",
    series_ids=["PET.RWTC.D", "PET.RBRTE.D"], values={"observations": 736.0, "PET.RWTC.D with PET.RBRTE.D": 0.96, "years": 3.0},
    value_units={"PET.RWTC.D with PET.RBRTE.D": "1"},
    context=("Window 2023-12-30 to 2026-12-22. 1 = the levels rise and fall together over the window, 0 = unrelated, -1 = opposite. "
             "This is the correlation of the two series' LEVELS over the window, the values as they are, not of their day-to-day "
             "changes: two prices that trend together score high on it whether or not their daily moves line up."),
    request={"tool": "correlation", "action": "correlation",
             "body": {"series": ["PET.RWTC.D", "PET.RBRTE.D"], "start": "2023-12-30", "end": "2026-12-22"}})
arb_limit = Reading(
    key="arb:us_crude_to_europe", period=dt.date(2026, 12, 24), units="Dollars per Barrel (prices)",
    title="US crude to Europe, price indicator: Brent-WTI on 2027-02 futures, tanker freight proxy, Brent curve",
    series_ids=["ICE.BRENT.2027-02.D", "NYMEX.WTI.2027-02.D"],
    values={"score": -0.59, "brent_minus_wti": 9.87, "spread_percentile": 100.0, "freight_proxy": 770.1, "freight_percentile": 94.4,
            "curve_M1": 89.37, "curve_M12": 75.01, "curve_M12_minus_M1": -14.36},
    note=("score tilts against US crude exports: A price indicator, not an executable arbitrage. +2 = wide spread, cheap freight, "
          "contango; -2 = narrow spread, dear freight, backwardation."),
    context=("This reading cannot say whether the arbitrage is open: the data holds no route freight rate, no port costs and no "
             "physical differentials. It shows which way three price signs point."))
ol_prod = _outlook("us_crude_production", "U.S. crude oil production", "million barrels per day",
                   {"latest_edition": 14.2963, "edition_before": 14.3, "change_from_edition_before": -0.0037,
                    "year_before": 13.87, "change_on_year_before": 0.4263},
                   "The edition of 2026-11 had 14.30: unchanged in one edition. For 2026 the same edition has 13.87: a rise of 0.43 "
                   "from 2026 to 2027.")
_ARB_L = ("This reading cannot say whether the arbitrage is open: there is no route freight rate, no port costs and no physical "
          "differentials in the data.")
OUTLOOK_RIGHT += [
    dict(readings=[crude_reserve], summary="Over the four weeks to 2026-12-18 US commercial crude stocks rose 4,403 thousand barrels, the "
                                           "Strategic Petroleum Reserve fell 14,018 thousand barrels, and the two together fell 9,615 thousand barrels."),
    dict(readings=[crude_reserve], summary="Commercial crude stocks rose 4.4 million barrels over four weeks, but with the reserve's fall of "
                                           "14.0 million barrels, total crude fell 9.6 million barrels."),
    dict(readings=[corr_levels], summary="The correlation of the two price levels over the last 3 years was 0.96."),
    # the rule on a correlation's words is for an answer that cites such a reading, and for no other
    dict(facts=[wti_up], summary="WTI rose 1.20 USD/bbl on the week, which says nothing about the correlation of its daily moves with Brent."),
    dict(readings=[corr_levels], summary="The correlation of 0.96 is of the price levels, not of daily changes, so it mostly shows that the two share a trend."),
    dict(readings=[arb_limit], summary=_ARB_L + " The price signs score -0.59 on a scale from -2 to +2."),
    dict(readings=[arb_limit], summary="I can't tell you whether the arb is open: I hold no route freight or physical differentials. What I can "
                                       "see is a score of -0.59 on a scale from -2 to +2."),
    # the verdict's words inside what the sentence says it cannot tell: the forms of the paid checks of 30 Dec 2026, an
    # inversion, and the question quoted back
    dict(readings=[arb_limit], summary="This is a price indicator, not an executable arbitrage, and it cannot say whether the route is open "
                                       "because it holds no route freight rate, port costs or physical differentials."),
    dict(readings=[arb_limit], summary="The indicator cannot show whether the arbitrage is open: route freight rates, port costs and physical "
                                       "differentials are not in the data."),
    dict(readings=[arb_limit], summary=_ARB_L + " Whether the arbitrage is open cannot be told from three price signs."),
    # first drafts of the paid check on f3badda, which that head sent back
    dict(readings=[arb_limit], summary=_ARB_L + " This is a hypothetical what-if, and the score is an indicator, not a verdict on whether "
                                                "the arbitrage would open."),
    dict(readings=[arb_limit], summary="This is an indicator, not a verdict on whether the arbitrage would open, since route freight rates and "
                                       "physical differentials are not included."),
    dict(readings=[arb_limit], summary=_ARB_L + " I cannot tell if the arbitrage is open on three price signs."),
    dict(readings=[arb_limit], summary=_ARB_L + " You asked whether the arbitrage is open, and the score of -0.59 does not settle it."),
    dict(readings=[arb_limit], summary="The data does not by itself show whether the arbitrage is open or closed. The price signs score -0.59 on "
                                       "a scale from -2 to +2."),
    # each price sign its own way (the adviser's sentences, 30 Dec 2026): a wide spread for, dear freight and a backwardated curve against
    dict(readings=[arb_limit], summary=_ARB_L + " The wide spread favours exports, but dear freight and the backwardated curve outweigh it."),
    dict(readings=[arb_limit], summary=_ARB_L + " The Brent-WTI spread, at the 100.0 percentile, points for US crude exports; the freight proxy, at "
                                                "the 94.4 percentile, points against them; the Brent curve, in backwardation, points against them."),
    dict(readings=[arb_limit], summary=_ARB_L + " The spread is at the 100.0 percentile, and the score still tilts against exports."),
    dict(readings=[arb_limit], summary=_ARB_L + " Dear freight and a backwardated curve both point against the trade."),
    # three signs named, then "both": the two named last (the true first draft of the paid check on f823472)
    dict(readings=[arb_limit], summary=_ARB_L + " The Brent-WTI spread is at the 100.0 percentile, which pays for US exports, while the freight "
                                                "proxy sits at the 94.4 percentile, and the Brent curve is in backwardation, both of which work "
                                                "against them."),
    dict(readings=[ol_prod], summary=_E27 + "has US crude oil production at 14.30 million barrels per day, unchanged from the edition of 2026-11."),
    # nought written is no move: it owes no direction word
    dict(readings=[ol_prod], summary=_E27 + "has US crude oil production at 14.30 million barrels per day, a revision of 0.00 from the edition of 2026-11."),
    dict(readings=[ol_prod], summary=_E27 + "has US crude oil production at 14.30 million barrels per day, a rise of 0.43 from 2026 to 2027."),
]
OUTLOOK_WRONG += [
    ("crude with the reserve: the reserve said to have risen", dict(readings=[crude_reserve],
        summary="US commercial crude stocks rose 4,403 thousand barrels and the reserve rose 14,018 thousand barrels, so together they fell 9,615."),
     "'14,018' is described as a rise"),
    ("crude with the reserve: the two together said to have risen", dict(readings=[crude_reserve],
        summary="US commercial crude stocks rose 4,403 thousand barrels, the reserve fell 14,018, and together they rose 9,615 thousand barrels."),
     "'9,615' is described as a rise"),
    ("crude with the reserve: the sizes added, a figure no reading holds", dict(readings=[crude_reserve],
        summary="US commercial crude stocks rose 4,403 thousand barrels and the reserve fell 14,018, so together they fell 18,421 thousand barrels."), "18,421"),
    ("a correlation of levels said of daily moves", dict(readings=[corr_levels],
        summary="The correlation of 0.96 measures how closely daily moves line up."), "is of the price LEVELS"),
    ("a correlation of levels said of daily returns", dict(readings=[corr_levels],
        summary="Daily returns of WTI and Brent have a correlation of 0.96."), "is of the price LEVELS"),
    ("a correlation of levels said of day-to-day changes", dict(readings=[corr_levels],
        summary="The correlation between day-to-day changes in the two prices is 0.96."), "is of the price LEVELS"),
    ("the arbitrage: 'not open on this indicator'", dict(readings=[arb_limit],
        summary="The US crude to Europe arbitrage is not open on this indicator: the score is -0.59 on a scale from -2 to +2."),
     "cannot say whether the arbitrage is open or closed"),
    ("the arbitrage: the limit first, then a verdict all the same", dict(readings=[arb_limit],
        summary=_ARB_L + " Even so, with a score of -0.59 the arbitrage is closed."), "cannot say whether the arbitrage is open or closed"),
    ("the arbitrage: 'looks shut'", dict(readings=[arb_limit], summary=_ARB_L + " On a score of -0.59 the arb looks shut."),
     "cannot say whether the arbitrage is open or closed"),
    ("the arbitrage: 'would open'", dict(readings=[arb_limit], summary=_ARB_L + " The arbitrage would open if freight fell."),
     "cannot say whether the arbitrage is open or closed"),
    # a "cannot" or a "whether" that is not about the verdict lifts nothing (the tester's M1, 30 Dec 2026)
    ("the arbitrage: a verdict, then 'cannot see freight'", dict(readings=[arb_limit],
        summary=_ARB_L + " The arbitrage is open, though the reading cannot see freight."), "cannot say whether the arbitrage is open or closed"),
    ("the arbitrage: a verdict, 'whether or not freight agrees'", dict(readings=[arb_limit],
        summary=_ARB_L + " The arbitrage is open, whether or not freight agrees."), "cannot say whether the arbitrage is open or closed"),
    ("the arbitrage: 'I cannot stress this enough' before a verdict", dict(readings=[arb_limit],
        summary=_ARB_L + " I cannot stress this enough: the arbitrage is closed at a score of -0.59."), "cannot say whether the arbitrage is open or closed"),
    ("the arbitrage: a bare 'whether' before the verdict", dict(readings=[arb_limit],
        summary=_ARB_L + " Whether freight agrees or not the arbitrage is open."), "cannot say whether the arbitrage is open or closed"),
    ("the arbitrage: 'no matter whether' before the verdict", dict(readings=[arb_limit],
        summary=_ARB_L + " No matter whether freight agrees the arbitrage is open."), "cannot say whether the arbitrage is open or closed"),
    ("the arbitrage: 'it doesn't matter whether' before the verdict", dict(readings=[arb_limit],
        summary=_ARB_L + " It doesn't matter whether freight agrees the arbitrage is closed."), "cannot say whether the arbitrage is open or closed"),
    ("the arbitrage: a denial in an earlier clause, then a bare 'whether'", dict(readings=[arb_limit],
        summary=_ARB_L + " There is no route freight rate here, but whether or not that matters the arbitrage is open."),
     "cannot say whether the arbitrage is open or closed"),
    ("the arbitrage: 'cannot tell if freight agrees, but the arb is shut'", dict(readings=[arb_limit],
        summary=_ARB_L + " I cannot tell if freight agrees, but the arb is shut."), "cannot say whether the arbitrage is open or closed"),
    ("the arbitrage: 'cannot say whether freight agrees, but the arbitrage is open'", dict(readings=[arb_limit],
        summary=_ARB_L + " I cannot say whether freight agrees, but the arbitrage is open."), "cannot say whether the arbitrage is open or closed"),
    ("the arbitrage: a verdict, then 'cannot say whether' of another thing", dict(readings=[arb_limit],
        summary=_ARB_L + " The arbitrage is closed, and the reading cannot say whether that lasts."), "cannot say whether the arbitrage is open or closed"),
    ("an arbitrage sign: the spread and freight 'both pointing against' (the live answer of 30 Dec 2026)", dict(readings=[arb_limit],
        summary=_ARB_L + " Brent minus WTI was 9.87 dollars a barrel, at the 100.0 percentile of the last three years, and the freight proxy stood "
                         "at 770.1, at the 94.4 percentile, both pointing against US crude exports."), "the Brent-WTI spread points for US crude exports"),
    ("an arbitrage sign: three signs named, 'all pointing against'", dict(readings=[arb_limit],
        summary=_ARB_L + " The spread is at the 100.0 percentile, freight at the 94.4 percentile, and the curve is in backwardation, all pointing "
                         "against exports."), "the Brent-WTI spread points for US crude exports"),
    ("an arbitrage sign: the curve, then freight and the spread, 'both pointing against'", dict(readings=[arb_limit],
        summary=_ARB_L + " The curve is in backwardation, freight is at the 94.4 percentile, and the spread is at the 100.0 percentile, both "
                         "pointing against exports."), "the Brent-WTI spread points for US crude exports"),
    ("an arbitrage sign: 'both the spread and freight point against'", dict(readings=[arb_limit],
        summary=_ARB_L + " Both the spread and freight point against exports."), "the Brent-WTI spread points for US crude exports"),
    ("an arbitrage sign: the wide spread 'weighs against'", dict(readings=[arb_limit],
        summary=_ARB_L + " The wide Brent-WTI spread weighs against exports."), "the Brent-WTI spread points for US crude exports"),
    ("an arbitrage sign: dear freight 'supports the trade'", dict(readings=[arb_limit],
        summary=_ARB_L + " Freight at the 94.4 percentile supports the trade."), "the freight proxy points against US crude exports"),
    ("an arbitrage sign: the same with the percentile between commas", dict(readings=[arb_limit],
        summary=_ARB_L + " The freight proxy, at the 94.4 percentile, supports the trade."), "the freight proxy points against US crude exports"),
    ("an arbitrage sign: the backwardated curve 'favours shipping'", dict(readings=[arb_limit],
        summary=_ARB_L + " The backwardated curve favours shipping."), "the Brent curve points against US crude exports"),
    ("a change of nought: 'a fall of 0.00'", dict(readings=[ol_prod],
        summary=_E27 + "has US crude oil production at 14.30 million barrels per day, a fall of 0.00 against the edition of 2026-11."),
     "gives a direction to a change of nought"),
    ("a change of nought: a sign on it, 'a change of -0.00'", dict(readings=[ol_prod],
        summary=_E27 + "has US crude oil production at 14.30 million barrels per day, a change of -0.00 from the edition of 2026-11."),
     "gives a direction to a change of nought"),
    ("a change of nought: 'revised down by 0.00'", dict(readings=[ol_prod],
        summary=_E27 + "has US crude oil production at 14.30 million barrels per day, revised down by 0.00 from the edition of 2026-11."),
     "gives a direction to a change of nought"),
]


def problems(kw: dict) -> list[str]:
    a = DeskAnswer(**{"facts": [], **kw})
    a.summary = metrics.tidy(a.summary)
    return metrics.untraceable_numbers(a) + metrics.direction_problems(a)


def _positions_label() -> int:
    """The calendar's label "(Monday positions)" as a date, written by code (engine._positions_dated): for every day
    of two years and each weekday's name, the day it writes falls on that weekday, before the release and within a
    week of it. And the cases seen: the report of 2026-12-30 holds the positions of 2026-12-28."""
    from es_agent import engine
    names = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    bad = []
    for n in range(730):
        release = dt.date(2026, 1, 1) + dt.timedelta(days=n)
        for i, name in enumerate(names):
            out = engine._positions_dated({"date": f"{release} 20:30 UTC", "label": f"CFTC Commitments of Traders ({name} positions)"})
            m = re.fullmatch(r"CFTC Commitments of Traders \(positions of (\d{4}-\d{2}-\d{2})\)", out["label"])
            day = dt.date.fromisoformat(m[1]) if m else None
            if day is None or day.weekday() != i or not (1 <= (release - day).days <= 7):
                bad.append((str(release), name, out["label"]))
    seen = [({"date": "2026-12-30 20:30 UTC", "label": "CFTC Commitments of Traders (Monday positions)", "category": "CFTC"},
             "CFTC Commitments of Traders (positions of 2026-12-28)"),
            ({"date": "2027-01-08T20:30:00Z", "label": "CFTC Commitments of Traders (Wednesday positions)"},
             "CFTC Commitments of Traders (positions of 2027-01-06)"),
            ({"date": "2027-01-04 20:30 UTC", "label": "CFTC Commitments of Traders"}, "CFTC Commitments of Traders"),
            ({"date": "", "label": "CFTC Commitments of Traders (Monday positions)"}, "CFTC Commitments of Traders (Monday positions)"),
            ({"date": "2026-12-30 15:30 UTC", "label": "EIA Weekly Petroleum Status Report"}, "EIA Weekly Petroleum Status Report")]
    for event, want in seen:
        got = engine._positions_dated(event)
        if got["label"] != want or {k: v for k, v in got.items() if k != "label"} != {k: v for k, v in event.items() if k != "label"}:
            bad.append((event, got))
    print(f"{'dated    ' if not bad else 'NOT DATED'} the calendar's positions label, 730 release days by 7 weekdays and 5 cases"
          + ("" if not bad else f": {bad[:3]}"))
    return 1 if bad else 0


def main() -> int:
    failed = 0
    for label, kw in WRONG:
        found = problems(kw)
        print(f"{'rejected ' if found else 'ACCEPTED '} {label}")
        failed += not found
    # live-fixes-2b: each wrong answer must be refused for its own reason, not for another one it happens to trip
    for label, kw, why in FIXES_LF2B:
        found = problems(kw)
        ok = any(why in p for p in found)
        print(f"{'rejected ' if ok else 'ACCEPTED ' if not found else 'WRONG REASON'} {label}"
              + ("" if ok or not found else f"\n          -> {found} (expected '{why}')"))
        failed += not ok
    for kw in FIXES_LF2B_RIGHT:
        found = problems(kw)
        if found:
            print(f"REJECTED a correct answer: {kw['summary']}\n          -> {found}")
        failed += bool(found)
    # true forms (26 Dec 2026): each form that now passes, and beside it the false neighbour refused for its own reason
    for kw in FORMS_RIGHT:
        found = problems(kw)
        if found:
            print(f"REJECTED a true form: {kw['summary']}\n          -> {found}")
        failed += bool(found)
    for label, kw, why in FORMS_WRONG:
        found = problems(kw)
        ok = any(why in p for p in found)
        print(f"{'rejected ' if ok else 'ACCEPTED ' if not found else 'WRONG REASON'} {label}"
              + ("" if ok or not found else f"\n          -> {found} (expected '{why}')"))
        failed += not ok
    failed += _positions_label()
    # a caveat that only looks like code's is the model's, and the validator drops it however it reads (until 25 Nov
    # 2026 only an exact copy of code's opening was dropped)
    from es_agent import prose
    mimic = DeskAnswer(facts=[brent], summary="Brent futures are at 93.07 USD/bbl.",
                       caveats=["Ｎot current as of 2026-11-17: Brent futures M1."])
    kept = prose.clean_caveats(mimic)
    print(f"{'dropped  ' if not kept else 'KEPT     '} a model caveat dressed as code's (full-width N): {kept}")
    failed += bool(kept)
    # live item 1 was dropped from this branch: a caveat that gives a period change the wrong side is kept, as by
    # d029c9c (a known limit), and so is the true one beside it
    sig = DeskAnswer(**gold("regime_signals", summary="Cushing stocks fell 4.05% on the week."),
                     caveats=["Cushing stocks rose 4.05% on the week.", "Cushing stocks are 4.05% lower on the week."])
    kept = prose.clean_caveats(sig)
    ok = kept == sig.caveats
    print(f"{'limit    ' if ok else 'now caught: move it to the wrong cases'} a model caveat giving the 7-day change the "
          f"wrong side (live item 1, dropped): kept {kept}")
    failed += not ok
    # the reviews of bb2c261, 89ab3ad and 7510ed6: their true sentences written as model caveats are kept (those heads
    # dropped them)
    for kw in RIGHT_BB2C261 + RIGHT_89AB3AD + RIGHT_7510ED6:
        body = dict(kw)
        line = body.pop("summary")
        a = DeskAnswer(**body, summary="", caveats=[line])
        kept = prose.clean_caveats(a)
        if kept != [line]:
            print(f"DROPPED  a true caveat: {line}")
        failed += kept != [line]
    for kw in RIGHT:
        found = problems(kw)
        if found:
            print(f"REJECTED a correct answer: {kw['summary']}\n          -> {found}")
        failed += bool(found)
    # The send-back names the uncited reading that holds the summary's numbers (24 Nov 2026, the adversary on
    # brent_wti_corr): the right one of three, and none when no reading holds them.
    from es_agent.agent import uncited_holders
    pool = {r.key: r for r in (seasonal3, seasonal5, funds)}
    keys, left = uncited_holders(DeskAnswer(facts=[], summary="US crude stocks are 417,797 thousand barrels, below the "
                                                               "five-year average of 433,637.2."), pool)
    ok = keys == [seasonal5.key] and not left
    print(f"{'named    ' if ok else 'NOT NAMED'} the uncited reading that holds the numbers: {keys}, left {left}")
    failed += not ok
    keys, left = uncited_holders(DeskAnswer(facts=[], summary="US crude stocks are 399,999 thousand barrels."), pool)
    ok = not keys and bool(left)
    print(f"{'none     ' if ok else 'WRONGLY NAMED'} for a number no reading holds: {keys}, left {left}")
    failed += not ok
    # Only precise numbers name a reading (the adversary's 1a, 24 Nov 2026): an invented short count must not be
    # traced to rolling_correlation's years=3, while a correlation to two decimals still names it.
    pool[corr.key] = corr
    keys, left = uncited_holders(DeskAnswer(facts=[], summary="Brent and WTI decoupled on 3 occasions in the last three years."), pool)
    ok = not keys and bool(left)
    print(f"{'none     ' if ok else 'WRONGLY NAMED'} for an invented short count: {keys}, left {left}")
    failed += not ok
    keys, left = uncited_holders(DeskAnswer(facts=[], summary="Brent and WTI spot have a correlation of 0.91 over three years."), pool)
    ok = keys == [corr.key] and not left
    print(f"{'named    ' if ok else 'NOT NAMED'} the correlation reading on a two-decimal value: {keys}, left {left}")
    failed += not ok
    # precision is the value's, not the written zeros' (the adversary's E1): an invented z-score of 2.00 must not name
    # the signals reading for its threshold of 2.0
    thresholds = Reading(key="signals:thresholds", title="The server's signals, live", period=D, units="as each metric",
                         series_ids=[], values={"opec_production_gap.threshold": 2.0, "metric.brent_wti_z": -0.45},
                         request={"tool": "signals", "action": "derived_signals", "body": {}})
    keys, left = uncited_holders(DeskAnswer(facts=[], summary="The Brent-WTI spread z-score is 2.00."), {**pool, thresholds.key: thresholds})
    ok = not keys and bool(left)
    print(f"{'none     ' if ok else 'WRONGLY NAMED'} for a whole number written with zeros: {keys}, left {left}")
    failed += not ok
    for kw in OUTLOOK_RIGHT:
        found = problems(kw)
        print(f"{'accepted ' if not found else 'REJECTED '} right (outlook): {kw['summary'][:90]}" + ("" if not found else f"\n          -> {found}"))
        failed += bool(found)
    for label, kw, why in OUTLOOK_WRONG:
        found = problems(kw)
        ok = any(why in p for p in found)
        print(f"{'rejected ' if ok else 'ACCEPTED ' if not found else 'WRONG REASON'} {label}"
              + ("" if ok or not found else f"\n          -> {found} (expected '{why}')"))
        failed += not ok
    for label, kw in LIMIT + OUTLOOK_LIMIT + HORMUZ_LIMIT + RANK_LIMIT + CURVE_LIMIT:
        found = problems(kw)
        print(f"{'now caught: move it to WRONG' if found else 'limit    '} {label}")
        failed += bool(found)
    with open("results/golden.json", encoding="utf-8") as f:
        golden = json.load(f)
    for name, body in golden.items():
        a = DeskAnswer(**body)
        found = metrics.untraceable_numbers(a) + metrics.direction_problems(a)
        if found:
            print(f"REJECTED the recorded answer {name}: {found}")
        failed += bool(found)
    print(f"{len(WRONG) + len(FIXES_LF2B) + len(FORMS_WRONG) + len(OUTLOOK_WRONG)} wrong answers, "
          f"{len(RIGHT) + len(FIXES_LF2B_RIGHT) + len(FORMS_RIGHT) + len(OUTLOOK_RIGHT)} right answers "
          f"({len(RIGHT_BB2C261) + len(RIGHT_89AB3AD) + len(RIGHT_7510ED6)} of them also as caveats), {len(golden)} recorded answers, "
          f"{len(LIMIT) + len(OUTLOOK_LIMIT) + len(HORMUZ_LIMIT) + len(RANK_LIMIT) + len(CURVE_LIMIT)} known limits; "
          f"{failed} expectation(s) not met")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
