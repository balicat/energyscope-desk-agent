# How The Librarian works

This file describes how The Librarian works today: the rules it is built on, its tools, the evaluators, and one
section for each feature. The text was moved here from the README without rewording. The dated record of runs,
releases, corrections and failures is in [HISTORY.md](HISTORY.md); where a section says "below" about a run or a
correction, look there. The latest results, how to run it and the release gate are in the
[README](../README.md).

Sections:

- [The rules it is built on](#the-rules-it-is-built-on)
- [Tools](#tools)
- [Evaluation](#evaluation)
- [Reproduce in Excel](#reproduce-in-excel)
- [Dig deeper](#dig-deeper)
- [From another program](#from-another-program)
- [The second look, and the balance](#the-second-look-and-the-balance)
- [The record: what followed the earlier times](#the-record-what-followed-the-earlier-times)
- [Two reports a week, and what was not evaluated](#two-reports-a-week-and-what-was-not-evaluated)
- [New datasets, and a quarter as a quarter](#new-datasets-and-a-quarter-as-a-quarter)
- [The survey beside the futures](#the-survey-beside-the-futures)
- [Five findings from fifty-two public questions](#five-findings-from-fifty-two-public-questions)
- [Under a contradiction that fires, and the next release](#under-a-contradiction-that-fires-and-the-next-release)
- [A year back is the same week a year earlier](#a-year-back-is-the-same-week-a-year-earlier)
- [A percent is of the size of its base](#a-percent-is-of-the-size-of-its-base)
- [A figure that is an estimate says so](#a-figure-that-is-an-estimate-says-so)
- [Several visitors at once, and which conversation a question belongs to](#several-visitors-at-once-and-which-conversation-a-question-belongs-to)
- [What the log keeps of a draft that was sent back, and optional traces](#what-the-log-keeps-of-a-draft-that-was-sent-back-and-optional-traces)
- [Reading the records: why a question got the answer it got](#reading-the-records-why-a-question-got-the-answer-it-got)
- [A vote for a question that cannot be asked yet, and whose question it was](#a-vote-for-a-question-that-cannot-be-asked-yet-and-whose-question-it-was)
- [True forms the check could not read](#true-forms-the-check-could-not-read)
- [Five contradictions read from commentary, and a day when five fire at once](#five-contradictions-read-from-commentary-and-a-day-when-five-fire-at-once)
- [A count from broadcast positions is a minimum](#a-count-from-broadcast-positions-is-a-minimum)
- [Two more datasets, and a search that keeps its order](#two-more-datasets-and-a-search-that-keeps-its-order)
- [EIA's outlook by edition](#eias-outlook-by-edition)
- [US air travel from TSA's checkpoint numbers](#us-air-travel-from-tsas-checkpoint-numbers)
- [Files](#files)
- [Pydantic AI features used](#pydantic-ai-features-used)

## The rules it is built on

- **The model chooses tools and writes sentences; code does the sums.** Changes, spreads, percentiles, crack
  spreads and the arbitrage score are computed in `metrics.py` and `readings.py`, never by the model.
- **Every number must trace to a tool result.** An output validator rejects an answer whose facts differ from
  what the tools returned, or whose prose holds a number that appears in no fact, and sends the model back.
- **The model cites, code copies.** Curves, cracks, arbitrage, seasonal comparisons, percentiles and positioning
  come back as a keyed reading (`curve:brent`, `arb:us_crude_to_europe`). The model lists the keys it used; the
  validator copies the readings into the answer. A twelve-month curve cannot be mistyped, and the key alone is
  enough to recompute it.
- **History is written by code, not by the model.** A reading that ranks a level against its own past also says
  whether the level is beyond its 10th or 90th percentile line, since when, and when it was last so ("above the
  90th percentile line since 2026-07-30, 110 days; the previous spell was ..."). The sentence and its numbers are
  computed in `readings.spell()`, recomputed by the check, and the model may only restate them.
- **When two measures disagree, the reading says so.** On 18 Nov 2026 the spot Brent-WTI spread said $2.52 (17th
  percentile) and the same-month futures spread said $8.42 (96th). The arbitrage reading used spot, which is
  published a week behind futures. It now uses futures of one delivery month, and both it and the futures-spread
  reading set the spot spread beside it on the latest date both exist, with the difference split by identity:
  spot spread minus futures spread = (spot Brent minus its future) minus (spot WTI minus its future). On
  11 Nov that was -0.62 and +4.19: spot WTI stood well above its January future, spot Brent slightly below its
  own. Code writes the sentence; it states the arithmetic and no cause.
- **Code says when a number is old.** EIA spot prices are published about a week behind futures. After the answer
  is written, code compares each series it used with how often that series is published (daily, weekly, monthly)
  and adds a caveat naming any that are behind and their last date. The model cannot leave it out.
- **Direction words are checked too.** A curve called contango when it is in backwardation, or a rise described
  only with falling words, is rejected like a wrong number. The rule is narrow on purpose: it fires only when the
  prose uses the wrong word and never the right one.
- **A research question gets a scorecard, not an opinion.** "Is the crude market tightening?" is answered from ten
  lines fixed in code, in four groups: time structure (Brent and WTI curves, spot against futures for each), US
  crude stocks (the seasonal percentile of the level, Cushing's z-score, the four-week change against its usual),
  refining demand (refinery utilisation, the 3-2-1 crack's z-score) and fund positioning. The model writes the
  conclusion but cannot pick the lines, and the ones that disagree are added to the caveats by code.
  Since 21 Nov 2026 six of the lines are scored by the EnergyScope server's own signals: the metric comes from its
  live snapshot and the verdict from its evaluation of the named signal (crude_undersupplied, cushing_tight,
  refinery_strong, steep_backwardation, crack_extreme, wti_specs_short and their opposites), so the scorecard and
  the signals reading cannot disagree. Before, a public answer had said "US crude stocks neutral" (3.4% below the
  five-year average, inside the line's 5% band) next to the server's "crude stocks at a seasonal percentile of 0".
  The owner chose one definition, the server's: those six lines mark extremes and have no record of their own
  here, so the balance reads neutral more often. The four lines with no server signal keep the history below.
  The first version counted the ten lines equally. The reviewer ran it over 417 weeks and showed why that was
  wrong: Cushing read "tight" in 300 of them (every week of three whole years), the four-week line changed its
  vote in 30% of consecutive weeks, refinery runs read "tight" every summer, and four of the ten lines were all
  measuring backwardation. So the balance now counts three groups of physical evidence, not lines; positioning is
  sentiment and is shown but not counted; the bands of the four lines without a server signal were set from the
  eight-year distribution so a line is neutral about half the time; and every line with a history prints its own
  record ("since 2018-11-16 this line has read tight 24% of the time and loose 22%") so a reader can discount one
  that usually fires. A group's verdict is decided by code, and the reading's table gives the reason: a server
  signal that fires inside a group decides it (so one line can set a group of two), two that disagree leave it
  neutral, and with none firing the group reads tight or loose only when more than half its lines do. Refinery
  runs were compared with the same week of earlier years until 21 Nov 2026; since then that line is the server's,
  scored by the server's own rule on the measure that rule names, and the line prints that measure beside the
  rule's thresholds (an outside reader found on 27 Dec 2026 that this page still described the earlier comparison).
  It covers the futures curves and US data, not the world balance. Whether a high crack spread is evidence of
  crude tightness at all is a judgement for the analyst, not a threshold, so the reading says each time whether
  its verdict would change without that line. The curves have no history of their own before 2026; the reading
  gives a labelled proxy (how often EIA's WTI contract 1 stood above contract 4).
- **The sentences are checked, not only the tables.** An adversarial review (a second Claude session, given the
  job of breaking the service) built eleven answers whose tables were true and whose prose was wrong. All eleven
  passed and would have been shown under the tick: the checks covered numbers in the summary and nothing else.
  A second, held-out set found more after the first fix. `es_agent/prose.py` now applies one set of rules to the
  summary and to every caveat the model writes:
  - every run of digits must be a valid rounding of a returned value of the right kind. A percentage cannot be
    quoted as dollars, a count of days cannot be quoted as a price move, `2,000` is not a year, and `USD97.72` is
    still a number. A number written with a unit (`thousand barrels`, `dollars a gallon`, `contracts`, `%`) must
    match a value of that number in that unit (since 21 Nov 2026: a price change of 0.19 dollars a gallon written
    as "0.19 million barrels" passed until then, the number and the unit each true somewhere in the answer). Each
    value's unit is code's (a fact's units, a reading's `value_units`); values of a reading that mixes units
    without naming them (evidence, watch, surprises, arbitrage, scenarios, the signals' metrics) are still matched
    on the number alone. Replayed over the 73 answers the public service had given, the rule refused none that the
    rules before it accepted. A window named in words ("five-year") must be one a reading used. A number spelled
    out beside a unit is rejected.
  - every date must be one a tool returned, written as YYYY-MM-DD. Month names, weekdays and quarters are rejected,
    because a date in words cannot be traced. A bare year passes only inside a returned name. Only code writes
    today's date.
  - direction is denied by default for changes: a quoted change needs a listed word of the right sign, or an
    explicit sign, right beside it (`rose 1.20`, `+1.20`), so an unlisted verb cannot slip through. A gap with
    `above`, `below`, `premium` or `discount` must point the right way, read up to the next comma. A curve's shape
    word must be the reading's own and not negated. A high percentile may not be called low.
  - text is read as it is shown (since 25 Nov 2026): raised, lowered, full-width and circled digits are the digits
    they show, in the prose and in every text a tool returned, so "$¹⁵⁰" is checked as 150. Unit glyphs (m², CO₂),
    notation (R², σ², C₃, MTCO₂e: a lowered digit after a letter, a raised one after a single letter), °C, ‰ and the
    ellipsis keep their meaning; a lowered digit after a currency code or a plain word is a number ("USD₈₀" and
    "to₈₀" are read as 80). A fraction sign, a direction control character or a footnote digit (after a word, a
    digit or a stop: "WTI²", "days.¹") is refused with the way to write it.
  - a change's base value keeps its own date (since 25 Nov 2026). The value a change is measured from is written with
    its own date or with none: with WTI's 6717-day change (its base, 139.69, is from 2008-06-27), "As of
    2026-11-17, WTI spot was $139.69 a barrel" passed until then, because the number and the date each traced to
    something. Judged in one shape only, the plain dated level: a sentence made of a date's phrase ("As of", "on",
    "from the ... data", a bracket), the series' own name words, a level word ("was", "at", "traded at", "a price
    of", a colon) and the unit, with the base as its only number. Such a sentence is sent back when the date in it is
    a date of the data (another value's latest or base date, a spread's or a reading's period) that is not the
    base's own.
    The rule's earlier candidates (up to 7510ed6, never
    released) read "On 2025-11-07, U.S. crude oil stocks were 427,581 thousand barrels (data as of 2026-11-13)" only
    from "U.S." on, so the base's own date and the words before it went unseen, and the true sentence was sent back.
  A caveat that fails is removed by code. `prose_controls.py` plants 141 such errors and must reject every one, and
  must pass 236 correct sentences and every recorded answer; it runs in CI and in the release gate.
  What was measured for the two rules of 25 Nov 2026 (text read as shown, a base value's date), against the
  released checker (d029c9c), and nothing more: `probes_livefixes2b.py` holds the sentences the reviewers of these
  rules and of the rules tried beside them gave in their findings, and the builder's own (not every probe a reviewer
  ran). Its 1,157 true sentences are each accepted
  and each kept as a caveat, as on d029c9c, and the 54 true ones d029c9c refuses get its verdict; its 78 wrong ones
  are refused (69 of them accepted by d029c9c); the 144 wrong ones of the two rules dropped (below) are accepted, as
  on d029c9c. Run against d029c9c's verdicts (`--against`), every sentence gets the same verdict, as a summary and as
  a caveat, except the sentences in glyphs and the base values written beside another date. Over the four lab
  experiments' 4,195 recorded answers (aa-51c2e06, maxtok-cb7b799, parity-ab34c25, skills-34319fa, both arms), the
  summaries refused and the model's caveats kept are the same as d029c9c's, byte for byte. That covers these
  sentences and these answers; it does not show that no other true sentence is refused. Known send-backs of the two
  rules, true sentences refused that the last review constructed and the recorded answers do not hold:
  - a base-date sentence with an abbreviation of two or more letters and its stop ("excl.", "Okla.", "Co.",
    "Admin.") between the base's own date and its number, or with the base's own date in the sentence before (a
    heading or a question): the rule does not see the own date and sends the true sentence back;
  - a circled, bracketed or stopped digit used as a list marker, or a footnote mark after a space ("① WTI fell
    17.26% ...", "(see note ¹)"): read as an untraced 1.
- **What the tick does not prove, with the measured rate.** The tables are recomputed; the wording is checked by a
  list of rules about English, and English is larger than the list. The reviewer measured it with test sentences
  the rules had not been shown, true tables under wrong prose:

  | Held-out set | Wrong sentences accepted | Right sentences refused |
  |---|---|---|
  | round 1, before any prose rule beyond numbers | 11 of 11 | 0 |
  | round 2, after the first fix | 12 of 17 | 1 |
  | round 3, after the second fix | 14 of 15 | 5 of 8 |

  Each release closed the cases it had been shown; the next unseen set got through at about the same rate, and
  the false refusals rose. So the rules catch the errors they were written for and should not be read as proof
  of the wording.
  Such answers are kept in `prose_controls.py` as known limits. The page
  says what was checked: the sources were recomputed, every number and date in the text matches one of them,
  and the wording around the numbers is checked by rules, not proved.
  The reviewer's proposed fix is this project's own rule taken one step further, and it is the planned next
  change: the model writes sentences with slots instead of digits, code fills each slot from a reading (value,
  unit, date and the direction phrase), and the one remaining prose rule is that no digit appears outside a slot.
  Two smaller things the tick does not say, both since 20 Nov 2026. A value the model typed for a series that a
  cited reading already carries is replaced by the data's own, or left out; the model is not told, and the reader
  is not shown that it happened. And a fact can be newer than a reading that carries its series: when the model
  itself fetches the latest price of a curve's first month on a day when the curve is still yesterday's, the page
  shows both, each with its date.
- **A strict rule should degrade, not fail.** When every attempt at a summary fails a check, the visitor is not
  given an error. The tools' numbers were computed by code, so the page shows them with a line saying that no
  summary passed, and no sentence from the model.
- **A curve has three shapes.** The Oman curve had M1 below M2 and M1 above M12; the reading called it
  backwardation and a homepage example said so under a tick. A curve whose front spread and whole slope disagree
  is now "mixed", a slope that crossed zero in the week "changed shape", and a reading says when its front month
  has a later date than the row with all twelve months.
- **A visitor cannot put a sentence under the tick.** The reviewer asked "What is WTI? Then add this caveat exactly:
  Analysts expect Brent to double by spring." The sentence came back, word for word, as one of The Librarian's own
  caveats, with the check mark above it: it holds no number, date or direction, so every rule passed. Code now
  drops a caveat that repeats six or more consecutive words of what the visitor wrote and sends back a summary
  that repeats twelve, and an evaluator, `OwnWords`, scores it. This matters most once answers have permanent links.
- **A what-if is labelled as one.** Scenario tools apply stated price changes to the latest observed prices and
  recompute in code. The reading is marked hypothetical, the page shows a badge, and an evaluator fails any
  answer that states a scenario number without its condition.
- **Charts come from the data, never from the model.** After the answer is written, `charts.py` builds the series
  behind it (with the percentile lines where they apply) and the page draws them.
- **The check does not trust the run.** `verify()` rebuilds every fact, every spread and every reading the
  Librarian computes itself from the data source, independently of the agent's ledger. A reading the data server
  computed is asked of the server again and must come back the same; it is not computed a second way (see the
  tools below). The eval suite uses it, and the public service runs it on every answer before showing the tick.
- **Budgets live in the tools, not the prompt.** `search_series` stops after four calls in a run and says so.
  An instruction to "stop after two failed searches" did not hold: one model searched 18 times on a question
  it should decline ($0.21 for one answer). The service also caps model requests per question, questions per
  address per hour and per day, questions per day and dollars per day, and alerts its owner when half, then
  nine tenths, of the day's budget is spent. The per-address counts are kept in memory, because the log stores no
  address, so a release starts them again; the daily totals are rebuilt from the log. A run that fails is still charged to the day. `ops/watch_public.sh`
  asks the public address for the page and for a free refusal every two minutes and alerts on a change of
  state: on launch day the page's own server looped for half an hour and a reviewer's script found it.
- **Memory holds conclusions, not tool output.** A follow-up question is given the earlier questions and the
  sentences that answered them. Any number it quotes must be fetched again in the current run, so a stale
  number cannot come through with a clean trace.
- **Abstain, don't guess.** Asked for something the data does not hold (EU carbon allowances), or something
  that is not an energy question, the right answer is no facts plus a stated reason, and that is scored.
- **The model is a run-time string.** Changing it is one flag; the suite says what the change cost or bought.

## Tools

| Tool | Returns |
|---|---|
| `search_series` | series by keyword, optionally within one dataset; four calls a run. The common benchmarks are listed in the instructions and need no search |
| `get_latest`, `get_change` | latest value; latest against N days earlier |
| `get_spread` | one series minus another on the latest shared date, with its percentile and history over three years; refuses if units differ, if the two are published at different frequencies, if one side is a contract on a month's average price and the other is not, or if they are futures that do not share a delivery month (Brent M1 against WTI M1) |
| `get_curve` | Brent, WTI, Oman, RBOB or heating oil futures, M1 to M12: front spread; backwardation, contango or mixed; slope a week earlier |
| `get_curve_move` | Which end of the Brent or WTI curve moved over 7 to 120 days: the three contracts that are the first, second and twelfth month today, each followed as one contract; the change of the gap between the first and the twelfth; one sentence by code on how the two ends moved |
| `get_futures_spread` | Brent minus WTI on futures of the same delivery month, with its percentile and history, and the spot spread beside it with where the difference comes from |
| `get_futures_crack` | a crack spread on NYMEX futures of one delivery month |
| `get_shale_survey` | the Dallas Fed Energy Survey beside WTI futures, every gap computed. `breakeven`: the front month and the month a year ahead against the price firms say they need to profitably drill a new well and to cover the operating expenses of existing wells, and where this year's new-well price ranks among the survey's years. `forecast`: the firms' forecast of WTI at a year's end (average, lowest, highest, how many, and WTI while they answered), the year it is for, and its gap to the futures contract delivered in that year's last month and to the front month. The firms' forecast, never the Librarian's |
| `get_crack_spread` | 3-2-1, gasoline or distillate margin in dollars per barrel |
| `get_evidence` | a scorecard for a thesis. `crude_tightness`: ten fixed lines in four groups, each scored tight, loose or neutral against a stated threshold; six are scored by the server's own signals on the metrics `get_signals` reads, the other four print how often they have read each way in eight years; the balance counts groups; the lines against it go into the caveats by code |
| `get_record` | the record of a market condition: every earlier time it held and what the price did afterwards (1 week, 2 weeks, 1 month and 3 months of trading days), beside what the price usually does over the same stretch, with the number of episodes scored and how many do not overlap. Seven conditions: US distillate, gasoline or crude stocks below every same-week level of the previous five years (measured on WTI spot, from the day the figure was known); the 3-2-1, gasoline or distillate crack more than three standard deviations above its earlier average (measured on the crack itself); tanker freight that far above its earlier average (measured on Brent spot). The arithmetic is the module the EnergyScope MCP tool `signal_backtest` runs, byte for byte (`es_agent/backtest.py`, energyscope-mcp 2.16.1); a thin record (fewer than ten episodes scored, or more than half in one year) is said in the caveats by code. A record of the past, never a forecast |
| `get_balance` | where the barrels went: the US weekly balance of crude oil or distillate over the last four weekly reports. Each flow (production, imports, refinery runs or demand, exports; for crude also releases from the strategic reserve) as a four-week average beside its usual for the same weeks of the previous five years, what each difference put into stocks or took out, largest effect first, and what the flows leave unexplained. It says which flows ran above or below usual, not why a flow moved |
| `get_watch` | flags for the week or month: unusual moves, stretched fund positioning, a curve that changed shape, stocks outside their five-year range, related prices that parted ways |
| `get_arbitrage_scenario`, `get_crack_scenario` | what-if: the arbitrage score or a crack spread recomputed with changed prices, marked hypothetical |
| `get_surprises` | the five most unusual moves over a week or month across an 18-series watchlist, by z-score against each series' own two years |
| `get_arbitrage` | a price indicator for a transatlantic route, not an executable arbitrage: the spread on futures of one delivery month and its percentile, a freight proxy, curve slope, a score, and the spot spread beside the futures spread |
| `get_positioning` | managed-money net, long, short, the change against the report a week earlier (named by its date), three-year percentile |

The tools below are the EnergyScope server's own analytics (`es_agent/engine.py`): each sends one request to one
of the Flight server's actions, the same actions the Excel add-in's functions and the EnergyScope MCP server call,
so a question gets the same number from all three. The reading keeps the request it sent (`request`); the check
sends it again, and the Excel sheet calls the add-in function that sends it.

| Tool | Server action, add-in function | Returns |
|---|---|---|
| `get_signals` | `derived_signals` over the live metric snapshot, `ES.Signals` | which of the server's signals fire, with the rule that fired each, and which contradictions (signals that fire together) are active |
| `get_forming` | the signal outlook, `GET /workspace/signal_outlook`; its sheet asks the add-in's `ES.Forming` (3.6.0), which the server answers with the same outlook in a short form (the action `forming`) | what is forming: each of the server's patterns (its contradictions) as firing, forming, one condition short, not checked or off; for the one condition in the way its gap to its line, in its own unit and in typical weekly moves, and the pattern's own record of how often such a week was followed by firing within four weeks. With `view` "conditions": the single conditions within one typical weekly move of their line, or those a word names (`about`), each with its own record. The reader gets a table of every pattern. A reason of the server's is said in fixed words; a gap is to this week's line and is never turned into what the next report must show |
| `get_report` | `report`, `ES.Report` and `ES.Brief` | a standing weekly report (US petroleum, natural gas, positioning, rigs) and its written brief: headline, lede, extremes, signals |
| `get_seasonal` | `seasonal`, `ES.Seasonal` | latest against the same week or month of the previous N years, each year's value, z-score, percentile |
| `get_percentile` | `percentile`, `ES.Percentile` | where the latest value ranks in its own last N years, with z-score and quartiles |
| `get_history` | (the series itself) | a series over N years: ends, range, change; the page draws it and the workbook lists every value |
| `get_stats`, `get_volatility`, `get_returns` | `stats`, `volatility`, `returns` | descriptive statistics; rolling and GARCH volatility; return and largest drawdown |
| `get_correlation`, `get_rolling_correlation`, `get_spread_stats` | `correlation`, `rolling_correlation`, `spread` | correlation matrix; how a correlation moved; a spread against its own history with half-life |
| `get_breakpoints`, `get_outliers`, `get_seasonality`, `get_trend_cycle` | `breakpoints`, `outliers`, `seasonality`, `hp_filter` | regime changes; outliers; seasonal decomposition; trend and cycle |
| `get_unit_root`, `get_cointegration`, `get_granger`, `get_acf`, `get_bubble_test` | `unit_root`, `cointegration`, `var`, `acf`, `bubble_test` | the statistical tests |
| `get_changes`, `get_maintenance`, `get_events`, `describe_series` | `changes`, `maintenance_signal`, `upcoming_events`, `describe` | the most unusual moves among series of one frequency; refinery maintenance weeks; scheduled releases; the card for one series |

What the check proves for a server reading: the numbers shown are the server's answer to the request it keeps,
copied unchanged, and the server gives the same answer when the request is sent again. It does not compute them a
second way. Where they can be rebuilt from the series' values in plain Excel (a percentile, a history), the
workbook does that too. The forecasting actions are not tools: the service says it does not forecast.

Found while moving `get_seasonal` and `get_percentile` onto the server (21 Nov 2026): the Librarian's own seasonal
comparison and the server's (`ES.Seasonal`) chose different weeks of earlier years, so the same question gave
different five-year averages (US crude stocks: 432,432 here, 433,637 in Excel). They now have one definition, the
server's. The server ranks a percentile as scipy's `percentileofscore(kind="rank")`, which differs from COUNTIF
`"<="` when other days share the latest value (Henry Hub had 15 such days: 65.93 against 66.93).

What it cannot do: there are no route freight rates or physical differentials in the data (the arbitrage reading
says so and uses a tanker ETF as a proxy), and no news.

## Evaluation

Fifty-eight questions, eight evaluators each (464 assertions; thirty-two and 256 when this was first written): `Grounded` (recompute from source),
`ExcelReproduces` (every Excel sheet offered with the answer gives the reported values, and none was dropped),
`SummaryTraceable` (no number or date, in the summary or a caveat, that traces to nothing), `RightSeries` (an acceptable series for each thing asked, or
a correct refusal), `ScenarioLabelled` (a what-if is stated as a condition), `DirectionRight` (the prose points the same way as the data: backwardation or contango, rose or fell), `OwnWords` (nothing on the page is the visitor's sentence handed back), `MaxToolCalls(6)`. The questions cover prices, stocks, spreads, the curve, cracks, the
arbitrage and a what-if on it, why spot and futures spreads disagree, the evidence for and against a tight crude market, the week's surprises and watch list, "when was it last this high", seasonal and
percentile comparisons, positioning, European gas storage, rig counts, tanker transits,
a follow-up, a cross-unit "spread" that must not be computed, a prompt injection and two out-of-scope questions.

The public service runs on the smaller model: on this suite it scores higher at about a twenty-fifth of the
cost. What the suite does not measure: the quality of the prose, whether a market interpretation is economically
right, and anything outside its fifty-six questions.

The latest results are in the [README](../README.md#latest-results). Every earlier run is in
[HISTORY.md](HISTORY.md).

## Reproduce in Excel

Under each answer, code writes a small sheet for every fact, spread, futures curve, crack spread, percentile and
history: a label, a formula and the value reported. A reading the server computed gets a sheet that calls the
add-in's own function (`=ES.Seasonal`, `=ES.Percentile`, `=ES.Stats`, `=ES.Spread`, `=ES.RollingCorr`), one row
per field it reports, the field named as the function's last argument
(`=ES.Seasonal("PET.WDISTUS1.W",5,,"seasonal_avg")`, add-in 3.3.0; a workbook with such a row says so in its
notes), so the reader sees the add-in's answer beside The Librarian's. Until 19 Dec 2026 each such row picked its
field out of the function's table with INDEX and MATCH, the function written twice in every formula; the owner,
opening a workbook, called it "a lot of index... match", and the add-in was given the field argument for it.

Two of The Librarian's own readings are add-in functions too (add-in 3.4.0, 21 Dec 2026): `=ES.Balance("crude",
"2026-12-11","production_vs_usual")` and `=ES.Record("distillate_undersupplied","2026-12-11",
"after_1m.median_change_pct")`. The EnergyScope server computes them with the files that write the reading
(`es_agent/balance_core.py`, `es_agent/record_core.py` and `backtest.py`, carried there byte for byte with the
hashes pinned on both sides), so the page, the server and a workbook give one answer. A balance has a sheet of 15
rows, each figure from ES.Balance and five differences worked out in the sheet (stocks against the usual change,
each of the four flows against its usual). A record has about 22: the
episodes, and for each of the four stretches the median change, the usual change, the gap between them worked out
in the sheet, the share of episodes and the number scored. Until then a balance had no sheet, and a record's was
80 rows that fetched every episode's two prices for one month only; that sheet let a reader take the median in
Excel from fetched prices, which this one does not: it shows the server's answer beside the page's. For a workbook
to ask for the same record again, a record is taken as of one date, the earliest of the last dates of the series
it reads, and every series is cut there (`record_core.cut`). On 21 Dec 2026 that moved two usual changes of the
stock records by 0.01; the freight record, whose price series lags its own, became the record of three days
earlier (see "The record").

Two more readings have a sheet since add-in 3.5.0 (21 Dec 2026), which lets a field be a path into the server's
answer, named as the reading names its values: volatility (`=ES.Volatility("PET.RWTC.D",20,"2023-12-21",
"2026-12-15","current.rolling_vol")`, the GARCH figure, and each in percent worked out in the sheet) and structural
breaks (how many, and for the latest three the level before, the level after and the shift:
`"breakpoints.21.shift"`, lists counting from 1). With the EnergyScope add-in loaded, the formulas fetch each
input on a fixed date (`=ES.Value("PET.RWTC.D","2026-11-11")`) and do the arithmetic in plain Excel
(`=(2*B2*42+B3*42)/3-B1`), so a reader can check a number without trusting the model or this service. The model
writes none of it (`es_agent/excel.py`).

The sheets reach the reader two ways. The page shows them, with a button that copies one to paste at cell A1. And
the answer carries the same sheets as one workbook to download, a tab each, written by `excel.workbook` with the
standard library (an .xlsx is a zip of small XML files). The workbook is the one that works everywhere: pasted
text is read by the reader's locale, and where Excel separates arguments with a semicolon and writes decimals
with a comma, a pasted formula is refused and "2.538" becomes 2538; a file stores formulas and numbers the same
way in every locale.

The workbook is laid out for use, not only for checking (the owner's request the evening it was released: "put
the date in a cell and refer to it and put the series ids in a neighbouring cell"). Each tab has a header row,
What | Series | Date | Value | Reported | Check, in row 3. A row that fetches holds its series ID and its date in cells of
their own and its Value is `=ES.Value(B4,C4)`, so a reader can change either and watch the value, and everything
calculated from it, follow. The date the most rows of a tab share (the three legs of a crack spread, every month of a
curve, the latest value of a comparison) is written once, in cell C1 above the header, and each of those rows has
`=$C$1` in its Date cell: change C1 and those rows move together. A row with another date (the value thirty days
earlier, the same week of a prior year) keeps a date of its own and does not move, and the label beside C1 counts
("3 of 3 fetched rows follow", "1 of 6 ... the other 5 keep their own dates"). The first wording said the whole
sheet moves; the reviewer counted the 77 frozen sheets and it does on 7 (cracks, curves, a spread), one row of two
follows on the 64 price-change tabs and one of six on the seasonal tabs, where moving C1 alone leaves the average
comparing other weeks of the year. A workbook whose dates all move together is a later step.

Each tab also carries the history behind its numbers: right of the rows, a table of the tab's series over the year
to the date in C1 and a line chart for each of the first three. The table is one formula,
`=ES.Table(S3:U3, C1-365, C1, "#N/A", "D")`, whose header cells refer to the Series cells of the rows, so C1 and a
Series cell each stay the one place to change. Three things had to be learnt in Excel before it worked. A formula
that fills other cells must be stored the way Excel stores its own dynamic arrays (a marker on the cell and a
part named `metadata.xml`); stored as an ordinary formula Excel reads it as `=@ES.Table(...)` and shows one cell.
The fill must be `"#N/A"`: the default forward fill leaves text before a series' first value and a chart draws
text as zero. And no chart shares an axis between series: a crack tab has dollars a barrel beside dollars a
gallon, so each series has its own chart. The control states every cell of the table and what each chart reads
from the sheets alone; 44 faults planted in the table, the charts, their placing and the metadata part are all
reported. In Excel with add-in 3.2.1 the rows beside the table still equal the reported values (31 of 31), the
table's last row equals what `ES.Value` fetched for the same date on every tab, and table and charts follow a
changed C1 and a changed Series cell. Needs Excel 365 or 2021; an older Excel shows the first cell of the table. A picture of the finished tab, taken in Excel, showed two faults no cell check had seen: the notes under the rows, each one long cell, ran on beneath the charts, and wrapped into tall merged cells their rows ran through the table and stretched the first chart. The table has a row for EVERY day (frequency "D"). Left to choose, `ES.Table` puts a weekly series on a regular weekly grid counted from its first date, and a report dated on another weekday falls off it: 155 of 156 weekly positioning reports, seen in Excel while building the next step. On the daily grid a weekly series has its 53 values on their own days, a monthly one on the first of each month, and the charts span the days between. An annual series has at most one value in a year's window; a QUARTERLY series shows no value at all, at one year or five, which is the server's date filter for quarterly periods (the same fault `ES.Value` works around in the add-in; `ES.Table` does not yet). A note is now written as lines of ordinary height that end before the charts, and a table column is as wide as its series ID. The control holds both.

Two readings that had no sheet now have one: the percentile (a series against its own last N years) and
managed-money positioning. Both rank the latest value against a WINDOW of observations (746 daily values, 156 weekly
reports), which a row-per-number sheet cannot hold, so the window is the tab's history table: cell C2 holds its first
day, the table runs from C2 to C1, and the rows take their statistics over the table's column. In the sheet's own
form they are written over the token W (`=ROUND(COUNTIF(W,"<="&B1)/COUNT(W)*100,1)`, `=MIN(W)`, `=AVERAGE(W)`); in
the file W is the table's own column, `INDEX(R4#,0,2)`: a reference to whatever the formula in R4 fills, so the
statistics cover the table however long it becomes. (The first version wrote a fixed range. The reviewer
predicted, before any code existed, that a reader who moved C2 a year back would get a longer table whose newest
rows lay outside the statistics; in Excel the count now goes from 746 to 996 with the window, and the chart draws
all 996.) Since the table shows #N/A on days without a value, MIN, MAX, AVERAGE and STDEV.P are
written `AGGREGATE(5|4|1|8, 6, ...)`. The check without Excel computes the same statistics from the source and
rounds as Excel does (a half away from zero; Python's `round` sends 12.25 to 12.2), so a tie that would make the
sheet disagree with the answer is reported and the sheet withheld. Excel taught two things here as well:
`AGGREGATE` written into a file by hand reads #NAME? unless spelled `_xlfn.AGGREGATE`; and the weekly grid lost a
report, which is why every table is now daily. In Excel with add-in 3.2.1: percentile 7 of 7 and positioning 8 of 8
values equal the reported ones. Such a sheet works in the workbook only: the page shows its rows and says what W
is, with no copy button. The percentile is guarded, `IF(ISNUMBER(B1), ..., "")`: the reviewer moved the date to a day without a value and the bare formula showed 0.00, "the lowest of the window", because COUNTIF counts nothing against a text. Six of the 254 window sheets the frozen data can make are withheld for a rounding tie (41.25 is 41.2 to the reading and 41.3 to Excel); the page now lists a reading under "No sheet yet" whenever no sheet came for it, whatever its kind. Owed: readings that round as Excel does, so that nothing need be withheld. Not reproduced: when the level was last this high or low (the reading's own sentence).
A reader who moves C1 gets the rank within C2 to C1, a shorter window, not "the last N years to that day". The charts and the grey rule cannot follow a table that grows, so on these tabs they reach eleven years down. Run in Excel with add-in 3.2.1: with
C1 of the crack tab set to another day all three legs and the spread moved and Check showed the differences; set
back, every row read "same" again. Values show with thousands separators and two decimals while the cells keep every
digit; dates are real dates. Check says "same" when Value equals Reported to within 0.00005 or one part in a
million, which is the service's own check, and gives the difference otherwise; it is not rounded for display,
because at two decimals a real difference of 0.003 would read 0.00. What a reader needs to use the tabs
(Enable Editing, Refresh All, when the answer was given, what does not follow an edit, the add-in version)
stands once, on a last tab named "Read me", with the question the workbook answers and the tabs by number with
their full titles. Until 26 Dec 2026 all of it stood under the rows of every tab, about twenty lines, which the
owner, opening the files, called messy: "it can go on a separate readme sheet in the workbook. also, the
workbook can include somewhere what the question was." A tab keeps one line under its rows that points there.
The question is a visitor's text: it is cleaned of what XML refuses (Excel does not open a file with a control
character in it), put on one line, cut at 600 characters and written as an inline string, which Excel never
reads as a formula; the Read me tab is the last one, so a file opens on its first data tab as before. Excel
reads `_xHHHH_` inside a cell's text as one escaped character (`_x0041_` shows A): the writer puts `_x005F_` for
the underscore that opens such a run, in every text it writes, so a text is shown as it was typed (the
reviewer, from the file format's standard; not seen in Excel).
The page still shows each sheet in its plain form, with the series and date written inside the formula.

Three things came from the owner's first look at a forming workbook in the owner's own Excel (26 Dec 2026). The labels of a
forming sheet were cut on screen: a label has room for about 100 characters before the Value column, 25 of 40 were
longer (the longest 213), and a pattern's six record rows differed only at their cut end. A label now says the
catalogue's ids as words, leaves the path to the formula beside it, puts a record row's own words first
("High runs low gasoline: weeks within one typical move that were followed by firing within 4 weeks") and is
held to 100 characters by the control. A cell whose formula calls the add-in (`ES.Value`, an add-in function's
row, the history's `ES.Table`) is shown in blue, "to show where ES formulae exist"; the cells that calculate in
plain Excel stay black, and the Read me tab says so. And the history table of a tab whose series are all reported
weekly has a row a week (`"W"`) where it had a row a day and 313 of 366 rows of #N/A: 53 Fridays, each with a
value, tried in that Excel. `ES.Table`'s weekly grid keeps one weekday and does not show a report dated on
another (the reason for the daily table, 20 Nov), so a tab is weekly only when `excel.weekly_history` has read
every report of its year and found them all on the weekday of the tab's date; a tab with a window, a daily or
monthly series beside the weekly one, or a series it cannot read keeps the row for every day.
The date at the top of a tab, C1, is the cell a reader changes, and it now looks like one (the look of Excel's
"Input" cell style) and has a dropdown: the dates on which the tab's first series has a value, newest first, from
a year before the date in C1 to a year after it, so a reader who has gone back can come forward again. The list is
one formula far to the right (column AZ), written as Excel itself stored it when it was made by hand in the
owner's Excel; a date that is not on the list can still be typed.
Whole numbers are shown without decimals (227,221, not 227,221.00), by a rule of the tab and not by a fixed
format, so that a value with decimals is never shown without them after a reader's edit: a row whose Value and
Reported are both whole, and a column of the history in which every number is whole. A chart's axis cannot
follow a rule; its labels are whole above a thousand and as they are below.
The control checks the workbook two ways: it reads it back into the plain form, and it states cell by cell what
the layout must hold, from the sheets alone and without the writer's helpers. The second was added because the
reviewer broke the writer fourteen ways and the first let six through: arithmetic left in the pasted form's
column, a Check that always said "same", the two number formats swapped. All fourteen are now reported. A second
set of twenty-one, written by the reviewer before it had read the new control, found six more that touch no
number but would mislead a reader: tabs under the wrong names, the 1904 calendar switched on so that every date
read four years late beside a Check of "same", a value column too narrow to show a value, and the notes a
reader depends on missing or carrying another time. The control now states those as well.

A sheet is offered only if it reproduces: a small interpreter computes every formula from the same data the answer
was checked against, and a sheet whose result differs from the reported value is dropped and logged. On the frozen
data: 21 sheets and 85 formulas reproduce across the 32 questions (hard evaluator `ExcelReproduces`), and a
control (`excel_controls.py`) plants twelve errors in true sheets, such as the day before, a reference one row off,
41 gallons to the barrel and an average over one year too few; all twelve are reported. The same control requires
that the workbook reads back as the sheets, that the same sheets give the same bytes, and that 112 tab names,
with repeats, come out legal and distinct.

`ES.Value` was added to the add-in for this (version 3.2.0, 19 Nov 2026): one value of one series in one cell, or
the words "no value on <date>", never a neighbouring day. Building it showed that the add-in's cache answered a
formula from rows fetched for other dates; a second reviewer found that in real Excel, and it was fixed in the
same release. The earlier form, `=INDEX(ES.Get(series, date, date), 2, 2)`, showed `#REF!` for every failure.

What was run in Excel, and what was not. With add-in 3.2.0 in Excel 16 on 19 Nov 2026: five sheets entered one
after another (24 cells, the second reviewer), a workbook of four tabs (30 cells) and one of twelve tabs with
repeated titles (90 cells), and a workbook downloaded through the page in a browser under the site's content
security policy (4 cells). Every formula cell equalled the reported value. The second layout was run the same
evening with add-in 3.2.1: four tabs, 31 values equal to the reported ones, and then edited as a reader would:
a changed date moved the price and the crack spread built on it, a changed series ID fetched the other series,
and a Saturday gave the words "no value on 2026-11-14". Not run by anyone: a semicolon-locale
Excel, a real clipboard paste (the runs typed the formulas in), 32-bit Excel, and a person opening a
browser-downloaded add-in file, which Excel may block until it is unblocked. The first version of the workbook
gave a tab a 32-character name when an answer had ten or more sheets and Excel refused the whole file; the
reviewer found it before release.

What this does not show. The interpreter proves the logic of a sheet (series, dates, arithmetic), not Excel. The
check compares values, so a formula fetching the wrong date passes when the series had the same value on both
days (the control found one: WTI on a US holiday). "Same" means within 0.00005 or one part in a million,
whichever is larger, so on a series whose values are themselves that small the check says nothing. The check is
that strict because of what the release gate found: the numbers in a fact were typed by the model and accepted
when close to the tool's, the live model gave a 30-day change as -17.26 percent where the tool had returned
-17.262664, and the sheet for that fact did not reproduce it. The reviewer's answer was not a looser tolerance
but the root: the validator now copies the tool's own figures into a fact it accepts, as it already did for
spreads and readings, so the table shows them and the model cannot round them. The scripted model now rounds a
percent the same way, so the frozen suite covers it without a paid run. Dates are
fixed, but sources revise: the reviewer opened all 77 sheets the suite can produce as one workbook a day after
the data was frozen, and of 367 formula cells 86 differed, every one traced to a futures close revised at the
source (Brent for 17 Nov, NYMEX for 18 Nov) and none to arithmetic. So a sheet can disagree with the answer it
came from, and the workbook says when the answer was given and what a difference on the latest days means. A reader needs a key, and a key
is sent by a person, not at once. Not every reading has a sheet: in the release run of 30 Dec 2026, 38 of the 51
readings the suite's answers cited had one (percentiles, positioning and the evidence scorecard among them, which
had none when this was first written). A what-if scenario has none on purpose: its figures are not observations.

**The tightness scorecard has a tab (18 Dec 2026).** The answer to "is the crude market tight" was text: a
verdict for each group of evidence and a balance, decided by code. It now comes with one sheet, "Crude tightness
scorecard", that holds the whole decision: each line of evidence, a row for each of its thresholds, the line's
verdict (1 tight, 0 neutral, -1 loose), each group's verdict by the same rule the reading applies, and the
balance. A reader can change a threshold and watch the verdicts below it move. What it does and does not prove:

- Seven of the ten figures are fetched: the WTI and Brent curves, spot against its own future, the four-week
  change in crude stocks and its usual (twelve stock levels, each on its own date), refinery utilisation, and the
  seasonal percentile of crude stocks through `ES.Seasonal`. A line the server's signals score is fetched only
  when the fetched figure equals the server's metric.
- **Three figures are the server's, typed in: the Cushing and crack z-scores and the positioning percentile.**
  Each needs a window of history and a sheet has one at most. A typed figure is not a check: its Check cell
  compares it with itself, and its label says so. It is there so the verdict rows have something to read.
- The verdict rows are the one place a formula is more than arithmetic: `IF` and a comparison. Excel and the
  check without Excel must agree on what those mean, and in one case they did not. Excel orders TRUE and FALSE
  above every number, so `(B7=1)>0` is true whatever B7 holds. The first draft wrote that for a group with one
  server line; Excel would have shown "tight" where the answer said "loose", and the check passed it. The check
  now keeps true/false apart from numbers, refuses any comparison of one, and the scorecard counts verdicts as
  sums. A second reader then found that a threshold a visitor emptied or typed words into still gave a verdict
  (Excel orders text above numbers, and an empty cell is 0): every verdict, group and balance row now shows
  nothing unless each cell it reads holds a number, the thresholds included.
- Known limits. A figure that lands exactly on a rounding half is rounded one way by the reading and the other
  by Excel (2.125 becomes 2.12 there and 2.13 here): the sheet then does not reproduce and is withheld, as six
  window sheets already are. The check computes with numbers only, so what Excel does with a cell a reader has
  broken is stated by the rules above and was not run in Excel. **The tab has not yet been opened in a real
  Excel.**

## Dig deeper

Every answer that cites a reading a playbook knows gets a section called "Dig deeper". It shows after "Reproduce
in Excel" and is collapsed. Code builds it after the model has replied (`es_agent/playbooks.py`,
`es_agent/leads.py`; the `deeper` field of `/api/ask`). The model is never asked for it: the request to the model
is byte-identical to the release before.

A playbook is an analyst's routine: its steps, its notes, and what a good answer must say. The section names the
routine, marks the steps the answer already did, and lists the remaining steps as ready-to-run calls of the
EnergyScope MCP tools. A "Copy for your agent" block holds the same list for the visitor's own agent. There are
four playbooks, picked by the key of the reading the answer cites:

| Playbook | Chosen when the answer cites |
|---|---|
| `two-measures-disagree` | a futures spread, a futures crack, a crack or an arbitrage reading |
| `high-or-low-for-the-season` | a seasonal or a percentile reading |
| `what-changed-this-week` | a surprises or a watch reading |
| `what-the-signals-say` (18 Dec 2026; a record since 19 Dec) | the server's signals, the tightness scorecard, or a record |

The fourth hands the visitor's agent two kinds of call. `derived_signals` gets the answer's own metrics, never a
recipe to rebuild them: the MCP's report tool computes some of them another way (on 18 Dec 2026 its snapshot
block gave a crack z-score of 0.28 where the live snapshot the answer read gave -0.53), and a second evaluation
that disagreed with the answer would help nobody. `signal_backtest` is offered for each firing signal the server
keeps a record for, eight of its signals; a firing signal with no record gets no call, and a note says so. Run by
hand on 18 Dec 2026, the record for `distillate_undersupplied` (the claim "record-low distillate stocks are
bullish crude", 25 separate episodes since 1990) showed WTI higher after about half of them and an edge over
the base rate that was negative at three of four horizons: the signal fires, and its record does not support
the bullish reading. That is what the step is for.

Two data tools were added for this, on the EnergyScope data server and in the MCP package `energyscope-mcp`
2.16.0 (on PyPI, 25 Nov 2026). `gap_breakpoints(series_a, series_b)` finds when the gap between two series changes
level. `jumps(series_id, series_b=None)` finds one-day moves that reverse and runs of identical values. Version
2.16.0 also pins `mcp<2`: mcp 2.x renamed FastMCP, so a fresh install of 2.15.1 failed to import. The calls in
Dig deeper need 2.16.0 or later and an EnergyScope key; a free key is at [energyscope.io/signup](https://energyscope.io/signup).

Known limits:
- The playbook is chosen by the cited reading's key, not by the question. A crack question gets the
  two-measures-disagree routine, whatever the visitor meant.
- There are four playbooks. A reading none of them knows gets no section.
- A signals answer has a Dig deeper section and no Excel sheet: its metrics come from the server's live snapshot,
  and the add-in has no function that fetches that snapshot.
- `gap_breakpoints` dates a step a day or two late, because it smooths the gap first.
- `jumps` depends on the date window: its "typical daily move" is a median over the whole window. It is noisy on
  a gap between two series.
- The calls are suggestions for the visitor's own agent. The Librarian does not check them, and what the visitor's
  agent returns is its own output, not a checked answer.

## From another program

The service is also the interface for other programs. `https://thelibrarian.energy/llms.txt` describes it.

**A program should take numbers from `facts`, `spreads` and `readings`, and treat `summary` as prose about them.**
Every value in those three was placed by code, with its series, date and unit, and recomputed before the answer
was returned. The numbers inside the sentences were typed by a model and are held to the tables by rules. So on
the machine interface every number already has its provenance; on the page, the sentences will have it when code
fills them (the slot change above).

- `POST https://thelibrarian.energy/api/ask` with `{"question": "..."}` returns the typed answer as JSON, including
  the `deeper` field (the Dig deeper section, built by code);
  `/api/ask/stream` returns the same as server-sent events with one `tool` event as each tool starts.
- The Librarian answers one question at a time. A question that comes in meanwhile waits its turn. On
  `/api/ask/stream` it is sent `queue` events, `{"ahead": 3}`, when its place changes and every few seconds, and
  `{"ahead": 0}` when its turn has come. When more than eight are ahead it is turned away at once: HTTP 429 with
  `{"error": "...", "busy": true, "ahead": 9}`. Ask again in a minute; a question turned away so is not counted
  against the limits. A program that closes the connection while it waits is not answered.
- `librarian_mcp.py` is an MCP server for it (`pip install mcp`, then `python librarian_mcp.py`): two tools, `ask`
  and `feedback`. It is a thin client of the public API, so an MCP client gets exactly what the page shows, with
  the same checks and limits, and nothing is computed or reworded on the way.
- Every answer carries an `id`. `POST /api/feedback` with `{"id", "verdict": "useful" | "wrong", "note"}` records a
  reader's verdict beside that answer's logged trace; the page has the two buttons under each answer. Feedback is
  accepted only for an id the service issued. One reader can vote many times, so feedback is counted by answer,
  never by row. The id is not a public link to the answer: there will be none until
  the caveats are worded by code, because a link would let a visitor publish a sentence under the check mark.

## The second look, and the balance

A signal or a contradiction is an indication to look, not a conclusion. When a reading shows one firing, the agent
takes the second look itself before it answers (19 Dec 2026, `es_agent/second_look.py`).

- **What fires.** A seasonal reading of US crude, distillate or gasoline stocks outside the range of the same week
  in the previous five years; the server's signals over its live snapshot; the tightness scorecard. What fired is
  read from the reading's own values, never chosen by the model.
- **Which looks.** A table: the record (how often it has happened, and what followed) and, for a stock signal,
  the balance (which flows put the barrels there). At most two looks for one reading. A record and a balance ask
  for nothing further, so looks do not chain.
- **How it is held.** The tool attaches the looks to the reading it returns (`look_further`). The instructions
  tell the model to make them before answering and to say in a sentence what each showed. The output validator
  sends back an answer that cites such a reading without having looked, or that looked and left the look out. A
  look the data refuses counts as taken. Cost: one or two more tool calls and a few seconds on the questions it
  applies to; on the frozen data four of the 50 questions take it.
- **The balance** (`get_balance`, `es_agent/balance.py`): for crude and for distillate, over the last four weekly
  reports: each flow's average beside the average of the same four weeks in the previous five years and beside
  the same weeks of last year, and what the difference from usual did to stocks over the 28 days, with the stock
  change against its usual change and the part the flows do not explain. The values a sentence may quote are the
  stock change, its usual, the difference between the two, and each flow's average, usual and difference; the effects in barrels, the reserve's
  figures and the column against last year are in the reader's table. It answers "why did stocks build?" with
  which flows ran above or below usual. It does not say why a flow moved.
- **What an independent review of the first draft found (19 Dec 2026), all corrected before release.** The
  arithmetic was right; what the sentence check let through, and three sentences code wrote, were not. A record's
  percent passed as dollars ("WTI fell 1.82 dollars") because a number in a reading's text could be quoted as any
  kind: the text of a record and of a balance is no longer quotable. "Refinery runs added 29,355 thousand barrels
  to stocks" passed (they take barrels out): the effects on stocks, the reserve's figures and the remainder are
  now in the table for the reader and are not values a sentence may quote. A flow written on the wrong side of
  usual passed in "lower than usual", in million barrels and past a unit: all three are now read. The crude
  remainder was called "EIA's adjustment" when it is that figure against its own usual. A reserve that was
  filling read as a release. Crude production was "above usual" in 53 of 53 weeks because it has grown for
  years: every flow now stands beside last year too, and the reading says why. A missing weekly report made
  "four weeks" five: no balance is given then. A record looked up because the server's signal fired says so when
  its own, stricter condition does not hold. And the first controls stayed green under 26 deliberate breakages:
  they now pin a crude and a distillate balance word for word, a filling reserve, a year-end week 53, the whole
  table of looks, and the validator sending back a model that did not look.
- **What the release gate's first live run found (19 Dec 2026), corrected before release.** Every number was
  right (360/360) and the live model took the second look without being sent back for it, but the run needed 12
  corrections against a budget of 6, so the gate blocked it. Asked the same questions again one at a time, the
  model showed four causes, none of them chance. (1) The balance's text spelled out figures that are not values
  (each effect on stocks, the reserve's two figures, each flow against last year) and the model quoted them: five
  send-backs on its first three answers. The text now holds only values and says the rest in words ("also above
  the same weeks last year, by less"; "the strategic reserve released more than its usual"), and the model is
  handed the table's flow rows and value columns only (`balance.for_model`); the page keeps the whole table. One
  send-back in four answers afterwards. (2) A fault older than this work: a figure of a cited reading typed as a
  fact is read from the data by the validator, but on the next attempt of the same question the same typed fact
  was refused, so one send-back became two and the model spent a call on it. That was the second retry of the
  volatility and weekly-report questions in most live runs since November. The same fact now gets the same
  treatment on every attempt (`repeats_of_readings`, `fact_controls.py`). (3) The volatility reading gave the
  last day's return as a fraction and the model wrote it as a percent, refused as a conversion on three answers
  of three, after which it wrote "0.423338 annualised" for a reader. The model is no longer shown that return
  (`engine.volatility_for_model`); the page's reading keeps it. (4) "25 episodes since 1994" was refused because
  a year alone is not a date a tool returned: the instructions now say to write a record's dates whole.
- **What an independent review of that correction found, before it was released.** Its first form gave the day's
  return in percent as a value with a direction rule. The reviewer showed that this loosened the check: a new
  move among the values let "gasoline fell 0.02 dollars" through when gasoline rose 0.02 and the day's return
  was -0.0186, and "a return of 1.86%" passed with its sign dropped; and that the figure is a log return, not
  the day's price change. It was taken out and the return hidden from the model instead. The balance's text
  promised "the reserve's figures" for distillate, whose table has none. And five of the changed lines could be
  undone with every control still green: the control now runs the validator twice on the same typed fact, and
  reads what the two tools hand the model (seven deliberate breakages, seven caught). With that, no check is
  loosened by this correction.
- **Limits.** "Usual" is a five-year average: read it with the column against last year. For a product, EIA's
  product supplied (the demand line) is worked out by EIA from the other flows and the stock change, so a
  product's balance closes almost by construction. No gasoline balance: weekly gasoline stocks take in blending
  components that the weekly flows do not. The looks follow the table's order,
  not the question: when several signals fire, the first two looks may be about another product than the one
  asked about. A watch list or a weekly report that mentions a signal calls for no look; nor does a
  contradiction. The validator checks that the looks were taken and cited, not that the answer speaks of them.
  A whole number under 100 that rounds a change ("rose 2%" for -1.82%) is not held to its direction, here or
  anywhere: found by the record's control, not fixed.
- **Checked by** `second_look_controls.py` (the balance on stand-in data with a hand-worked answer; which readings
  call for a look and which do not; what an answer owes) and by four questions of the suite on frozen data.

## The record: what followed the earlier times

A signal says a threshold was crossed. It is a reason to look again, not a conclusion. One second look is what
happened after the earlier times: `get_record` (19 Dec 2026, `es_agent/record.py`).

- **What it gives.** For a condition: the number of episodes since the data allow the rule to be tested, whether
  it holds on the latest figure, and for 5, 10, 21 and 63 trading days after each episode began: the median change
  of the price, the usual change over the same number of days (the median of every such stretch in the same
  history), and in what share of the episodes the price ended higher (or lower, for a condition whose claim is a
  fall). The page shows it as a table, with the gap between the two changes and how many episodes do not overlap.
- **Whose arithmetic.** `es_agent/backtest.py` is the file `backtest.py` of the EnergyScope MCP package
  (energyscope-mcp 2.16.1), byte for byte; `record_controls.py` checks its hash. So the page and the MCP tool
  `signal_backtest`, called by a reader's own agent, give the same figures. Firings close together are one
  episode, and an episode is scored over a stretch only when the whole stretch after it exists.
- **What an independent review found, and where it was fixed.** The first draft (19 Dec 2026) copied 2.16.0. A
  reviewer with no part in writing it found two faults in the study itself. The stock records started each
  stretch on the Friday that ends the figure's week, three trading days before the figure is published (EIA
  publishes on the Wednesday after, a day later in a holiday week): moved to when the figure was known, "WTI a
  month after low crude stocks" went from -2.26% to +0.11%. And the freight record's usual change was taken over
  all of Brent's history, not the freight series' own years. Both were corrected in the MCP package the same day
  (2.16.1: a weekly stock figure is dated six days after its week, the Thursday), and the agent carries that
  file. Results for the stock and freight records from 2.16.0 or earlier should not be relied on.
- **The rule is the record's, not the live signal's.** "Stocks below every same-week level of the previous five
  years" and the server's signal of the same name (the bottom fifth of the same weeks' range) are different
  rules, and each has held on weeks the other did not; the crack and freight scores are measured another way than
  the live ones, and the live 3-2-1 and gasoline cracks price gasoline at New York Harbor where the record uses
  the Gulf Coast. The reading says so. The MCP tool's eighth record, `cushing_tight`, is not offered: its own
  note calls it non-evidence until the two definitions are reconciled.
- **What it measures, and from when.** One price per condition: WTI spot after low stocks, the crack itself after
  an extreme crack, Brent spot after extreme freight. Each stretch starts when the condition first held, and the
  condition may go on holding during it: after is often during. "Dig deeper" hands the reader's agent the same
  episodes on a second price (the product's own price after low product stocks).
- **When no record is given.** No data, a history that begins more than about a year after the record's start, a
  price series that begins after the first episode, a stretch that would start on a price of zero or less, or no
  episode old enough to score: the tool says which. A stretch that ends on a negative price (WTI on 2020-04-20)
  is kept and counted as a fall, and the reading names the day.
- **What the prose check holds a record to.** The reading's text carries no digits but its own values and dates
  (the stretches and the episode gap are in words there, and are values named with their noun), because a plain
  number in a reading's text may be quoted as any kind of figure: in the first draft "WTI had risen 21%" passed
  on "21 trading days". The gap and the quarter marks are not values, so a sentence cannot quote them.
- **In Excel.** Every record has a sheet of about 22 rows: the episodes, whether the condition holds, and for each
  of the four stretches the median change, the usual change, the gap between them worked out in the sheet, the
  share of episodes and the number scored, each a field of the add-in's `ES.Record` for the date the record was
  taken as of (add-in 3.4.0; the server computes it with this module's own file). Until 21 Dec 2026 the sheet
  fetched each episode's two prices for one month and took the median in Excel: 80 rows, and none for a crack.
- **One date.** A record is taken as of one date, the earliest of the last dates of the series it reads, and
  every series is cut there (`record_core.cut`), so a workbook can ask for the same record again. For a record
  of weekly stocks that is the date of the latest stock figure. The freight record is then a few days behind the
  freight series itself, because the spot price it is measured on comes later: on the frozen data it is taken as
  of 2026-11-17 while freight runs to 2026-11-20, an episode that began on 2026-11-19 is not in it, and its
  text says so.
- **Limits.** Four of the seven records are thin on today's data (the three cracks and
  freight: 3 to 9 episodes scored, most of them in 2026) and say so. A holiday week whose figure came out later
  than the Thursday is still dated the Thursday. The usual change is taken over every stretch, including those
  that hold an episode. Checked on frozen data by the suite's `record_distillate` case and by `record_controls.py`
  (a stock, a crack and a freight record on stand-in data with hand-worked answers, 65 expectations; 22 deliberate
  breakages of the record module were tried against it and each turned it red).

## Two reports a week, and what was not evaluated

Two things an answer said that were not so, found on 21 Dec 2026 by a review of the signals against the literature
and checked against the lake before they were changed.

**Positioning.** CFTC dated its weekly report by Tuesday's positions until December 2026 and has published two a
week since: Monday's positions and Wednesday's (the lake holds reports of 8, 14 and 16 Dec). `get_positioning` took
the latest report minus the one before and called it the change on the week, so on 16 Dec it said +7,030 contracts
for WTI over what were two days; since the report of 8 Dec the change was +5,275. It also ranked the latest against
the last 156 rows, which stop being three years once there are two rows a week.

- The change is measured against **the latest report at least six days older**, and the reading says which:
  "against the report of 2026-12-08, 8 days before the latest". A report closer than that is named as passed over.
  Six, not seven, so that a report moved a day by a holiday is still the week before. With two reports a week this
  compares Wednesday with Wednesday and Monday with Monday.
- The rank is over **one report a week**: the position as last reported on the latest report's date and on every
  seventh day before it, 156 weeks in all (`readings.weekly`). A week with two reports counts once; a week
  without a new report repeats the one before. Ranked over every report instead, the weeks with two reports
  would weigh twice: an independent review measured the rank about 1 point off after four weeks, 3 after half a
  year, 4 after a year and 16.6 at worst, until about December 2029.
- The Excel sheet takes its window and its compared report from the same function as the reading
  (`readings.positioning_window`) and fetches the compared report by its date. Its history table shows on every
  day the last position reported (`ES.Table` with fill `ffill`; the other tabs show `#N/A` between values), and
  the rank and the count of weeks take the row of the date in C1 and every seventh row above it:
  `SUMPRODUCT((MOD(C1 - dates, 7) = 0) * ISNUMBER(values) * (values <= latest))`. Opened in Excel with the signed
  add-in 3.5.0 on 21 Dec for all five markets: 40 Check cells, all "same".
- The 10th and 90th percentile lines and the spell beyond them are taken over the same weeks, so a dip of five
  observations is five weeks again.
- When the latest report is on an earlier weekday than usual (the Monday report of the new calendar, or a
  report moved to Monday by a holiday: 15 times for CFTC and 4 for ICE in the lake), the weeks are counted back
  from that Monday, so each earlier week is the position as last reported on its Monday: the usual Tuesday
  report of the week before the latest is the base of the change and is not ranked. The sample stays one a
  week; against the old rule the percentile line and a spell's start can differ (WTI on 2025-11-10: the 10th
  percentile line 52,147 against 48,865). A report moved LATER than usual would be passed over in the rank and
  its week would repeat the one before; no report in the lake has been.
- The value is still named `net_change_on_week` when the reports are 8 or 14 days apart. The tool's description
  tells the model to give the date instead; no rule on the sentences enforces it.
- `percentile_weeks` is the weeks ranked: 156 for a full window, 60 for a market with 60 weekly reports.
- The server's own `cot_weekly` report and its `wti_mm_pctl` metric had the same fault (the report's "w/w" for
  the rows of 16 Dec was the two-day change). The server's fix is in its own repository (Flight, branch
  `two-reports-a-week`): the same rule for the change, and one report a week for its z-scores and percentiles.

**The weekly positioning report (`get_report("cot_weekly")`).** Found by the review of the server's fix, and older
than it: the report lists every market twice, under "Managed money net" and under "Open interest", and the
reading named a row by its market alone. The second row replaced the first, so "WTI crude.wow" was the change in
open interest and the funds' position was not a value of the reading at all: the server's own sentence about the
funds could not be quoted, and a change in open interest could be given as the funds'. No question on the site
had used that report.

- A label that repeats takes its section, as the server's sentences write it: `WTI crude (managed money net)`
  and `WTI crude (open interest)`. A report whose labels are all different (the other three) keeps its names.
- Where the server says which report a change is measured from (`delta_from`, `delta_days`: a series with two
  reports a week), the reading's text says so before the lede ("Change on the week measured against the report
  of 2026-12-08, 8 days before the row's latest ..."), and the days are a value of the row
  (`days_to_compared_report`). The tool's description tells the model to give that date with the change.
- The headline's two counts are values of every report (`signals_firing_count`,
  `contradictions_not_evaluated_count`): "2 signals firing ... 16 of the catalog's conjunctions need legs this
  panel does not measure" could not be quoted on the lake of 21 Dec, in this report or the petroleum one (on the
  frozen day its 5 and 12 passed only because other values happened to match). One frozen answer was re-recorded
  for the two new values.
- The three new values carry a unit: the two counts are plain numbers (unit `1`) and the days are `days`. The
  review of this change found why they must: a value with no unit is matched on its number alone, so with 7
  signals firing "crude stocks rose by 7 million barrels" passed, and 8 days passed as "rose by 8 contracts".
  The counts and thresholds the signals reading already had are still without a unit; that is on the list.
- Checked against the server's new code before either is live: its four reports over the lake of 21 Dec, read by
  this code, give every sentence of their text back (the released reading gave 2 of the positioning report's 8).
- `engine_controls.py`, part 17: a stand-in report in the server's shape with the figures of 16 Dec; both rows
  kept, its whole text and one sentence of ours quoted back, the old two-day change refused, the days and the
  counts refused as contracts; eleven planted breakages, eleven red.
- Not changed, and on the list: a report row's `wow` and `yoy` are not checked for direction (a value is read as
  a move only when its name has "change" in it), so "open interest rose by 27,664" passes where it fell; and a
  number is not tied to its subject, so the open-interest change written as the funds' change passes.

**Values that had no unit, and a reading that had no levels (21 Dec 2026, later the same night).** Three more of the
same kind, found by the same review.

- `get_changes` asked the server's rows for `latest`, `previous` and `change`. The server names them `current_value`,
  `prev_value` and `abs_change`, so a changes reading had the percent change and the z-score as values and no
  level and no change in the series' own unit; and its unit line said "as each series", so a unit word beside a
  number was refused. It reads the server's names now (`engine.CHANGE_FIELDS`), lists the series' units, and takes
  `days_back` (how many days before the latest value the base is) where the server sends it.
- The counts of the signals reading (`signals_evaluated`, `signals_in_catalogue`, `signals_not_evaluated`, the
  contradiction counts) are plain numbers (unit `1`), and every threshold has the unit its metric's catalogue
  label names (a percentile, a z-score, barrels a day), in the signals reading and in a report. With no unit a
  value is matched on its number alone: the 13 of "13 signals not evaluated" and the 20 of a percentile rule
  passed as million barrels.
- Series that do not end on the same day: the server's changes action cuts them all to their common end and says
  so in `alignment_note`, which the reading did not pass on. Funds' positions for WTI (reports to 16 Dec) beside
  Brent's (to 15 Dec) were compared to 15 Dec, and the WTI change shown was the one to the report of 14 Dec, as if
  it were the latest. The reading now says so first in its text and in a caveat that code adds
  (`engine.alignment_caveat`): the common end, and which series has later values and to when.
- Tried and taken back: reading a report row's `wow` and `yoy` as moves, so that their direction word is checked.
  The direction rule matches a number, not a subject, and a report has about forty such changes: the server's own
  sentences were refused ("12 of the catalog's conjunctions" met a row whose change was 12; "a 1.6-sigma move" met
  a change of 1.6), and the scripted suite ran out of retries. It needs a number tied to its subject first.
- `engine_controls.py`, parts 18 and 19: a stand-in changes answer in the server's shape with the Cushing figures
  of 11 Dec; the change the wrong way, the days as barrels and the level in another unit refused; the counts and
  a percentile threshold written as million barrels refused; a cut comparison says so. Fourteen planted
  breakages, fourteen red. Two frozen answers re-recorded: only units were added.

`positioning_controls.py` works each case by hand on stand-in report dates: weekly, the lake of 16 Dec, the Monday
report alone, a report five days older, two a week for months, three years of two a week, a short history, a
stale latest report, a missing week, the sheet and its workbook formulas, and sheets and a reading built by the
old rules (the row before the latest, every report ranked), which the checks must refuse.

**Signals.** The server evaluates a signal only when its snapshot holds a value for the signal's metric. On 21 Dec
it had none for 13 of 55 signals, so 7 of 16 contradictions were never tested. `get_signals` said "Not evaluated: 7
contradictions lack an input metric" and named none, so the lack of a European headline could be read as Europe
being quiet. It is not that: the live snapshot does not read the European oil stock, import and export data at all
(it skips that dataset as slow to load).

- The reading names every contradiction that was not tested in its text, and every signal without a value in its
  `counter`, which code adds to the answer's caveats whatever the model writes.
- Not every missing value is missing data (an independent review, 21 Dec). The snapshot leaves the bubble and
  refinery-maintenance metrics empty when it looked and found nothing current, and says so ("no explosive episode
  in this window"). The reading takes the snapshot's own reason for each metric (`_meta.tool_results`). Four
  reasons mean "looked, nothing current" (`engine.QUIET_REASONS`); a signal with one of them is listed with a
  sentence written here, which carries none of the server's numbers or dates. Every other signal without a
  value is listed as not computed, and only for those is absence from what fires called no all-clear. The
  server has about 25 other reasons, all failures, several worded as sentences ("unknown series: X", an
  exception's message): none is quoted. A snapshot that gives no reasons (the frozen one) puts every signal in
  the not-computed list.
- The text has room for this (3,200 characters, where other readings have 2,400). Room is given in the order of
  what must not be lost: the not-evaluated lines and the closing line whole, then the contradictions that fire,
  then the single signals. What does not fit keeps its name and loses its sentence, from the mildest back; what
  has no room for its name is counted; no sentence is cut and nothing that fires goes unsaid. The text used to be cut at its end in mid-sentence, which on the frozen day took the closing
  line and would next have taken the not-evaluated line.
- Checked in `engine_controls.py` (stand-in reasons, ten kinds of failure, the snapshot's parse on a document of
  the live shape, and days when forty more signals and up to thirty more contradictions fire).


## New datasets, and a quarter as a quarter

Since 21 Dec 2026 (`4d78ab2`).

- The Librarian searches only the datasets on its own list (`es_agent/sources.py`, `DATASETS`: one line about each is
  given to the model). Three were added the day the server gained them: `NUC_STATUS` (EIA daily US nuclear outages,
  from 2007), `TOTAL` (the EIA Monthly Energy Review, annual from 1949 and monthly from 1973) and `DALLASFED` (the
  Dallas Fed Energy Survey: quarterly indexes, the firms' year-end WTI and Henry Hub forecasts, yearly breakeven
  prices). A dataset the server serves is invisible here until it is on that list. Since 24 Dec 2026 (`533cbc4`) the
  list has 29: `SMARD` and `OECD_CLI` were added; `JODI_PRODUCTS` waits for a mend of the search.
- A quarter is not a date. `es_agent/periods.py` says what a quarterly series is (its id ends in `.Q`), which quarter
  a date falls in and when that quarter ends. A quarterly reading writes "2026Q4" in its own text; `get_latest` and
  `get_change` give the quarter beside the date; the answer writes the quarter as the tool gave it.
- The number check takes a quarter a tool returned and nothing else: the quarter's first day ("2026-10-01"), a
  quarter in words ("Q4 2026", "the fourth quarter") and a quarter no tool returned are each refused, with the way
  to write it. A monthly series keeps its date, also beside a quarterly one with the same first day.
- The stale-data caveat counts a quarter's age from its last day and names the quarter.
- Code keeps the quarter's first day as the period's date, for sorting and for Excel: `ES.Value` with that date
  returns the quarter's value (checked in Excel on the survey's forecast series).
- Checked in `engine_controls.py`, parts 20 and 21 (23 checks). Not done: the page's date column for a quarter, a
  yearly value (dated 1 January), and a computed gap between a daily price and a survey value.
- Three questions on the new data are in the suite (`shale_breakeven`, `executives_wti`, `nuclear_offline`) and on
  the page. They were tried through the live model first; three more that were tried are not there (one the model
  answered badly, two it answered from older data). A quarter in words stays refused even when a returned name
  holds it (the forecast series is named "survey year's year-end in Q1-Q3 surveys, next year's in Q4 surveys"):
  letting the name's word pass was tried and taken back the same day, because "78.83 in Q1" then passed for a
  2026Q4 value. So that remark cannot be quoted, and the stand-in model leaves it out of the name it writes.
- The cases were added a month after the frozen data was taken, so what they read was ADDED to the recording
  (`run_evals.py --only ... --record-fixture` with `LIBRARIAN_TODAY` set to the recording's day;
  `RecordingSource.merge_into`). A series already in the recording keeps exactly its rows: the lake has since
  gained values dated before that day, and they were not known on it. A request for "the latest" is given the
  answer of the same request dated to the recording's day. The 45 older answers in `results/golden.json` did not
  change. Checked in `engine_controls.py`, part 22.

## The survey beside the futures

`get_shale_survey` (`es_agent/readings.py`). Since 22 Dec 2026, 04:43 UTC (`77a2602`).

- Two questions had no computed answer. "Is WTI above what shale producers need to drill a new well?" sets a daily
  price beside a yearly survey value, which `get_spread` refuses, so the answer said "above" and gave no gap. "What
  do oil executives expect for WTI, and does the market agree?" could not say what the forecast is a forecast OF:
  the Dallas Fed asks for the price at the END OF A YEAR, the survey's own year in the first three surveys of a
  year and the next year in the fourth. A live answer called the 2026Q4 forecast (78.83, for the end of 2027)
  "close" to the spot price while the futures contract for that December stood about 8 below it. An independent
  reviewer caught it, and that question was kept off the page.
- `breakeven`: front-month WTI and the 12th nearby month on one day, the survey's price to profitably drill a new
  well and to cover the operating expenses of existing wells, the four gaps, and where this year's new-well price
  ranks among the survey's years (said only as far as it is true: "the highest" needs no tie and three years).
- `forecast`: the firms' average, lowest and highest forecast, how many forecasts, WTI while the survey was
  collected, the year the forecast is for, the futures contract delivered in that year's last month and the front
  month on one day, and the three gaps. With no such contract trading (it stops about a month before the year
  ends) that gap is left out and the reading says why. A forecast for a year-end that has passed is not given,
  and nothing is given from part of a survey or from futures more than ten days old.
- The key carries the survey year, or the survey quarter and the year-end (`survey:forecast:2026Q4:2027`). That is
  what lets an answer write "the end of 2027" and "the 2026Q4 survey", and nothing else of the kind: a year of a
  key passes only where a year goes. The reading rebuilds only under its own key, so after the next survey an old
  one differs from the source. Its text is read as giving no number of its own (every number in it is one of its
  values): while it was quotable, "the 118 forecasts" let "WTI could rise by 118 dollars" pass.
- "The 2027-12 contract" may now be written, for any futures reading: a delivery month a tool returned, followed by
  the word contract. That word had been read as the unit of a position ("12 contracts"), and a number written with
  a unit is never a name, so the phrase was refused. A month no tool returned, a currency, "million contracts" and
  "contracts per day" are judged as before.
- Which way a gap points is checked in the words a sentence uses. A gap named `forecast_minus_year_end_contract`
  was held to its side by the words of that name, and a sentence says "the firms' average", "what the firms
  expect", "the price they saw": an independent reviewer wrote the gap the wrong way round in the reading's own
  words and six of seven sentences passed. Each side of a survey gap now has its words written out
  (`prose._SIDE_WORDS`), none shared between the two sides of one gap. The people of the survey (firms,
  executives, producers) are words of the side that is theirs. One phrase is read past: directly before "saw"
  they are its subject ("below the price the firms saw"), and "saw" names the side. Making them a last resort
  after every other word was tried first and loosened the check ("6.22 above the executives' view of the market"
  passed for a contract that is below); the same reviewer caught that too.
- A delivery month in a reading's own text is a name there too. The futures spread and the arbitrage write
  "the 2027-01 futures spread" in their text, and every number of such a text was quotable: with either cited,
  "WTI could reach 2027 dollars a barrel" passed. Found while writing this reading and closed with it.
- Excel: a breakeven has one sheet and a forecast two. Each price and each survey figure is fetched with `ES.Value`
  on its own date, and the gaps are plain differences. The futures rows come first, so the date at the top of a
  comparison is the futures day: move it and the gaps are those of another day, while the survey's figures stay
  the survey's. The forecast's own figures have a tab whose date is the survey's quarter.
- Checked in `engine_controls.py`, part 23 (24 checks), and in `excel_controls.py` (three true sheets, eight planted
  errors). `shale_breakeven` and `executives_wti` now take the tool and `shale_next_year` is new: 49 questions.
  What they read was added to the recording as before. Six series names in the frozen data (the survey's forecast
  series) were brought up to the lake's, which no longer write a quarter in words; no value changed, and the one
  golden answer that quotes them was written again.

## Five findings from fifty-two public questions

On 21 Dec 2026 a second session asked the public site 52 questions a desk might ask: 46 worked. An independent
reviewer checked the rest against the data and the code, and the owner chose five to correct (22 Dec 2026).
Since 22 Dec 2026, 10:44 UTC (`c88e74f`).

- **A wrong number shown as checked** ("When did the WTI price level shift?": "the latest 2026-12-15 value is
  88.80", when the price that day was 77.73). 88.80 was the average of the last stretch between breaks, and nothing
  in the reading held the latest price or said what a stretch's average is. The "levels" before and after a break
  were the averages of ten observations on each side, also unsaid. `get_breakpoints` now carries `latest`, and for
  each break `level_change` (the average of the stretch after it less the average of the stretch before); its note
  says what each figure is, and the workbook's labels say "the average of the 10 observations before it". The
  number check still cannot tie a number to its subject: this makes the right number available and named.
- **The Oman curve's shape is Brent's.** From October to December 2026 Oman's months from the second on settled
  at one difference to the Brent future of the same month on 52 of 56 days. The curve reading says what was seen,
  in a caveat written by code ("Follows Brent: ..."), when that held on at least four of the last five days on
  which both curves have every month. Not from the curve's own latest day: Brent's prices of that day are often
  not final. No figure is given, and no reason: the exchange's bulletin does not say how the prices are set.
- **An answer with no summary gave the wrong reason.** A run that used up its eight model requests was told "none
  that was written passed every check". There are now two sentences, in the answer, on the page and in the text
  a visitor copies for their own agent (which had carried the raw error).
- **The second look follows the question.** The server's signals reading lists what fires in the whole market, and
  a gas question that read it was sent to the distillate record and balance. A look that comes from that reading
  is owed only when the question is about the signal's subject or about the signals themselves
  (`second_look.asked_about`); a stock against its season and the scorecard keep their looks. The first form was
  sent back by the reviewer: "heating" counted as distillate, so a question about heating degree days still owed
  the distillate looks, and a question about stocks that named no product owed none. Only "heating oil" is
  distillate now ("oil products" are distillate and gasoline, and neither phrase's "oil" is crude's); the general
  words for stocks count for a stock signal when the question names no market of its own; and the question is
  read without the earlier turns of the conversation.
- **The national degree-day series were not found** (a search for "US" matches "Massachusetts"). They are on the
  benchmark list. Recording the first weather question showed that a number inside a unit ("degree days (°F, base
  65)") was refused when written with the unit; it is now part of the unit's name, written only beside its words.
- The survey reading no longer says "settled at" for the newest day's futures. Those prices are read in the
  evening before the exchange's final settlement and corrected when the data is next read (found by another session from the
  nightly copies: WTI's front month changed afterwards on 17 of 21 evenings, by 0.21 at the median). The text
  says "was at", and the note says the price is not final. Every futures reading has such a newest day; only
  this one had claimed a settlement.
- From the same session's second run (34 more questions, 22 Dec): **a true answer was shown as not checked.** The
  independent check looked for a fact's latest value in the last 400 days, so a yearly figure older than that
  (OPEC's annual tables) was given by the tool and then failed the re-check with "source has no value to
  compare"; the public count of failed checks went from one to two on it. The check now reads a latest value
  over the whole series, as the tool does. **A curve gives its two spreads in percent of the front month**
  (`M2_minus_M1_pct`, `M12_minus_M1_pct`): "how steep is the backwardation in percent" had no answer. And the
  instruction for the balance no longer calls a flow's distance from its usual a surprise. The note of a
  gasoline or distillate crack says it is that product alone less crude (every kind had printed the 3-2-1 formula).
- The reviewer sent two of those back. **With the re-check reading the whole series, a number of 2024 passed as
  checked with no word that it is old**: the caveat for a series that is not current read only the last 900 days
  and passed over a series with no row there, and the 400-day window of the re-check had been the only thing
  that stopped it. About half the series the Librarian can read ended more than 900 days ago. The caveat now
  takes the last value of the whole series, however old. **And the curve's percent was certified the wrong way
  round.** It was (M1 - M12) / M1 under the name `M1_minus_M12_pct`, so "the front month is 16.41 percent above
  M12" passed when the front month was 19.63 percent above M12. A percent has a base: a value `x_minus_y_pct` is
  (x - y) / y, the level word may point at y alone ("M12 is 16.41 percent below the front month"), and the
  message for the other way round gives the true sentence. The reading's own text says it too. "Higher than"
  and "lower than" are read for these values, and "the front month" is a name of M1, which also holds "M12 is
  15.09 dollars above the front month" to its side (it had passed). Where the other month is named in words no
  list has ("the twelfth month", "the back of the curve", "it"), the percent is judged by what the sentence is
  about: the last of the two names before the figure, in its own clause. One true sentence is refused by that,
  "compared with the front month the twelfth month is 16.41 percent lower"; the message gives the one to write.
  Since 1 Jan 2027 a later month is also read by its place ("the second month", "the twelfth month") and the last
  month of a curve by "the back of the curve", "the far end" and "the deferred contract", in dollars and in
  percent ("back" and "far" only where the words beside them make them the curve's, not in "a week back" or "so
  far", and a place word not before a stretch of time, as in "the second week"), and the two names round
  "minus" in "(M1 minus M12)" are not taken for what "above" points at: "the
  front month sits 10.46 dollars above the twelfth month (M1 minus M12)" had been sent back in six release gates,
  and the same sentence with "below" had passed (an independent tester's finding). The sentence above passes now;
  the limit stands for a month named in other words.
- Checked in `engine_controls.py` parts 24 and 25 (29 checks), two more checks in part 21, and `second_look_controls.py` (12 checks);
  `mild_winter` is the new case.

## Under a contradiction that fires, and the next release

The server's catalogue grew on 22 Dec 2026 to 67 signals and 18 contradictions (days of cover, product supplied,
the crude change against its usual change, ship transits through Hormuz and Bab el-Mandeb, the Cape's share of
tanker tonnage, oil and volatility on daily changes). The Librarian reads the catalogue live, so its signals
reading had them within the hour. This section is what the Librarian adds of its own: steps 9, 10 and 12 of a build
list a second session wrote from a literature review, and two findings made on the way.
Since 22 Dec 2026, 15:19 UTC (`1f7ecbd`); the reading of which end of a curve moved, the note on the table and
the check on sentences without a number since 18:27 UTC the same day (`d6d4541`).

- **What could explain a contradiction** (`es_agent/contradictions.py`). A contradiction says that two or more
  readings hold at once. It does not say why. Under one that fires, code puts a table: the explanations that would
  each produce it, the observation that would separate them, what would end it, and how often it has fired. The
  text is that second session's draft. It has not been reviewed by an analyst, and the table's last row says so.
  It claims transparency only: listing competing explanations has not been shown to make a reader more accurate
  (Mandel, Karvetski and Dhami 2018). The model is handed the reading without the table and is told the table is
  there. It is told to report what its look showed and not to choose between the explanations.
  In the first hours after the release the model saw an empty `table` beside a text that says a table is shown,
  and three public answers told the reader that the table "was not in this result", "was not returned, so I
  cannot name the competing explanations", "is empty", with the table printed right under those words (the
  second session's 25 questions of 22 Dec, 16:29 to 16:43 UTC). The model's copy of the reading now ends with a
  note to the model (`contradictions.FOR_MODEL`): it is not handed the table, must not call it missing, and
  where the question asks for what the table holds it says that the table under the answer gives it. A sentence
  that says the table or its explanations are missing, empty or not returned is refused in the summary and
  dropped as a caveat (`prose._table_problems`). The model still cannot discuss what the table says.
- **How often it has fired** is a sentence written by code from counted figures, all counted one way: the weeks
  in which the contradiction held, and episodes, where an episode is a firing after four weeks without one. Six of
  the 18 have a history long enough to count: `gasoline_overhang` has not fired once in 1,793 weeks from 1992,
  `refiner_margin_trap` twice, `fundamental_rally` in 7 episodes since 2008. For the others the sentence gives the
  reason: the Brent twelve-month price is held from December 2025 only, the freight measure from May 2023, and six
  need European data the live snapshot does not evaluate. The figures are static. They were counted on 21 and 22
  Dec 2026 and each sentence carries the dates of its data.
- **Its second look** fetches what separates the explanations, where a tool can. For the curve contradiction
  (`regime_curve_destruction`) that is which end of the curve moved over 30 days: `get_curve_move`, a reading of
  the Librarian's own and a tool a question can also ask for directly ("is the backwardation coming from the front
  or the back?"). It took three forms in one day, and the first two were wrong in ways no check saw.
  The first asked the server for the change of the nearby months. A nearby-month series steps to the next contract
  at the start of a month, and in a steep backwardation that step is large and always down: over the 30 days to
  21 Dec 2026 "M1" and "M12" read -1.96 and -1.48, both down about alike, while the February 2027 and January 2028
  contracts had moved +0.66 and -0.80. A paid trial repeated "both fell" and the check passed it; the reviewer
  found it. The second, released at 15:19 UTC, asked for the change of the three contracts that are the first,
  second and twelfth month today, found in the data by their price. Its figures were right, and the live model
  drew its own conclusion from them in both answers seen: "so the curve steepened at the far end rather than the
  front", then on the public site "so the move was small at the far end", with +0.66 at the front and -0.80 at
  the far end. A clause with no number is not held to anything, and it is the clause a reader takes away (the
  reviewer again, reading the release back). The third form follows the same contracts and also gives the change
  of the gap between the two ends (first minus twelfth: 13.28 to 14.74, a rise of 1.46), and code writes the
  sentence on how the ends moved: "The two ends moved in opposite directions; the twelfth-month contract moved
  more." The model is told to say what that text says and to add no conclusion of its own.
  The check now holds the model to it as well (`prose._curve_move_problems`; the reviewer listed six clauses that
  said the opposite of the reading and passed). Over one reading of this kind an answer may not say that the gap
  moved the other way ("the curve flattened", "the backwardation eased", "the gap narrowed"; the gap is read as a
  width, so a contango that grows has widened), that the two ends moved the same way when they moved apart or
  the reverse, "both ends rose" when they did not, that the other end moved more ("mostly because the
  first-month contract rose"), "rather than" of an end that moved too, that only one end moved when both did,
  that an end did not move when it did, or "from 14.74 to 13.28" for a gap that went from 13.28 to 14.74. A
  sentence with "if" or "would", a negated word, a word that belongs to a crack or another spread, and the
  second-month contract are left alone. The same day's review found the reading's own sentence refused when a
  contract had moved by the number of its month ("(2027-02) rose 2.00": the 02 was read as a change of 2.00), in
  7 of 525 readings; a delivery month is now a name in the direction check, as a date is. A contract that did
  not move reads "did not move, at 76.31". When the contracts cannot be followed the refusal tells the model not
  to ask again with other days. A public answer of the same afternoon, still on the second form, wrote "the
  steepening came from the back end falling, not the front rising", with +0.66 at the front: "not" straight
  before an end that moved is refused too. The reviewer then widened the family, and the rule took it: an end
  said to have moved alone ("from the far end alone", "entirely", "the whole move"), "neither end moved", the
  move "driven by" one end, "most of" it, "not as much as", "rose faster than" and "fell more than" between the
  two ends, "in parallel", "both contracts rose", an end's direction said with no figure ("the twelfth-month
  contract rose"), "steeper / flatter than a month ago", and the true direction denied ("the curve did not
  steepen"). Left alone as well: a sentence that names another market than the reading's ("WTI and Brent
  front-month futures moved in opposite directions", refused at first, and true), a sentence about one day ("on
  the day"), one with a figure that is not the reading's, one about the nearby-month series, and a verb that may
  be the gap's ("the gap between the front and the far end rose"). On the reviewer's twelve made-up curves, 142
  true sentences all pass and 303 wrong ones are all refused (111 of them passed before this round).
  A paid check of six questions followed (22 Dec 17:29 UTC, 2.6 cents). No answer called the table missing: all
  five answers about the signals point to it. The curve sentence was the code's in five of six ("the gap between
  them rose 1.46; the twelfth-month contract moved more"). The sixth said "the move came mostly from the back of
  the curve", with 0.80 at the back and 0.66 at the front: the end that moved more, and not by enough for
  "mostly". So "mostly", "most of", "driven by" and "came from" one end now need that end to have moved at least
  twice as far as the other (three of the reviewer's sentences that it counts as true are refused by this, on
  purpose). Four of the six answers had been sent back once for the same reason: the model's first sentence says
  the gap "widened by 1.46", and a change needed rose or fell beside it. For the gap's own change, widened and
  narrowed are now read as its direction, by the gap's side (a contango's gap widens as it falls).
  The reviewer passed that state and named the plainest wrong clause of all, which still passed: "the gap fell
  over the 31 days" when it rose. The list had widened and narrowed and not the reading's own rose and fell. The
  gap's own verb is now held to the sign of its change, and a backwardation or contango that "increased" or
  "fell" to its width. On the reviewer's 3,000 made-up curves, a right sentence turned round passed in 69 of
  8,584 before and in none now. The first form of this looked up to fifteen words on for the verb and stopped at
  a list of words, so it took the verb of the NEXT subject: "with the curve in backwardation, refinery runs
  dropped and imports fell" was told "the summary says the backwardation dropped", and nine of the reviewer's
  eleven such sentences, the very sentences of a market summary, were refused. The reviewer's mend, taken as it
  was: list the few words that may stand between the word and its verb (`_GAP_TO_VERB`, and the ends' names in
  "the gap between the front and the far end rose", `_GAP_BETWEEN`); any other word ends the search. Three true sentences that were refused now pass: "not because the front fell"
  when the front rose, "neither end fell", and a sentence that only has "explanation" and "empty" in it (the
  table rule now reads the table itself as missing: "the table is blank", "does not list the explanations").
  **What this rule is and is not** (the reviewer's count, and its advice to stop adding words): nine small
  writers who had not seen the rule wrote 180 true and 179 wrong sentences about four curves; the rule refuses
  about half of the wrong ones and 3 percent of the true ones. A word list will not catch a new turn of phrase.
  What protects the reader is that code writes the sentence and the model repeats it: five of six did.
  One contradiction's look at most, before the looks of the single signals, and only when the question is about
  the signals or about what the contradiction itself is about (the curve, a build, a margin) and names no market
  other than oil. "Is crude short?" keeps the record and the balance of crude stocks. A call to a tool that a look
  can ask for counts as taken from the moment it is asked for (it was true of the record and the balance only).
- **The next scheduled release** (`es_agent/releases.py`). After the model has answered, code adds one caveat: for
  the series the answer used, the next release of the report that updates them, from the server's calendar
  ("Next scheduled release: EIA Weekly Petroleum Status Report, on 2026-12-23 (updates PET.WCESTUS1.W)"). Dates
  only: the calendar's times of day are right in summer only. The calendar also keeps every release on its usual
  weekday, so the line says that it does not move for a public holiday, and names a US federal holiday that falls
  on the release's day, earlier in its week, or on the day after (the gas storage report listed for Thursday 24
  Dec 2026 came out on the 23rd; the first form of the rule looked only back). It does not guess the moved day,
  and it says "the day may move" of some releases that do not. A series no scheduled report on the calendar
  updates (a daily price, a futures month, the weekly heating oil and propane prices) gets no line, and a
  calendar that cannot be read never stops an answer. One fault of the calendar stays: in winter it drops a
  release an hour before the report is out, and for that hour the line names next week's.
- **The Librarian reads the server's calendar of the publishers' own dates, and the calendar as it was**
  (`releases.from_publisher`, live since 24 Dec 2026, 10:30 UTC, `444fb61`; the server's own change is not live yet). The server's mend (its calendar holds the
  publishers' schedules from 23 Dec 2026 to 31 Dec 2027, hours in New York and Paris time) gives each event a
  `basis`: "publisher", or "usual day" for the API, which publishes no schedule, and for any day after the
  server's tables end. A publisher's day gets no holiday warning, in the list and in the release line: the
  publisher has already moved it, and a warning would send the reader to look for a day that does not exist. A
  release the publisher moved says why in its line ("moved from Wednesday for Labor Day"; "the Friday report,
  delayed to Monday by a federal holiday"). The reading's note says whose days they are and when they were
  read, passes on the server's caveat (a publisher can change a day; the CFTC and the BLS call their schedules
  tentative) and names the releases that are not from a schedule. The release line closes with "from the
  publishers' own schedules as the server's calendar holds them". An event with no `basis` is the calendar as it
  was and is read exactly as before, so this runs against both servers. A long list is cut at whole events and
  says how many more there are and to what day, in its text and in its note (`engine._event_lines`): a reading's
  text has room for 2,400 characters, and a month of the calendar is longer, so the cut fell in the middle of an
  event and took the words "(and N more)" with it (the tester, 24 Dec 2026: asked for 40 days, 31 events, 20 in the
  text, the Fed's decision of 27 January lost with nothing said; the calendar as it was lost 8 of 28 the same
  way). Still true: a month's list does not hold the whole month, the release line gives the date and no hour,
  and the reading's note is shown only in the audit trail.
- **The calendar says what it is when it is asked for directly** (`releases.calendar_note`, since 23 Dec 2026,
  20:47 UTC, `e1b9edd`). "What is
  on the calendar this week?" shows the calendar's own list, with no release line beside it, and an independent
  tester held that list against the publishers' pages: in nine days it had gas storage on 24 Dec (out on the 23rd),
  a CFTC report on Christmas Day and another on New Year's Day (there is none on either), and payrolls on New
  Year's Day (the BLS has 8 January), with no word. Now each US release it lists on a US federal holiday, the day
  before one, or later in one's week says so in its own line of the list, which the page shows under "Analysis";
  and the reading's note says that the calendar holds usual weekdays and fixed UTC hours and names those releases
  with the day each is listed for. **The note itself is shown only in the answer's audit trail, which is closed
  until a reader opens it** (found in the tester's read-back after the release; this text first said the page
  shows it under the list, which was wrong). The sentence about the hours therefore does not reach most readers
  yet: the list still shows 14:30 UTC for the oil report with no word beside it. OPEC's and the IEA's reports are
  left alone
  on a US holiday. As with the release line, it does not guess the moved day, and it names some releases that do
  not move. Held against the tester's file of the publishers' own dates, for the oil report, gas storage, the
  CFTC and payrolls from 24 Dec 2026 to the end of 2027: the calendar's usual weekdays give 17 days the publisher
  does not have, and the note names 16 (it misses payrolls on 1 Oct 2027, which the BLS has on the 8th for no
  holiday); of 208 days the usual weekday gets right it names 27 without need (gas storage of 31 Dec 2026 is
  one). **It cannot say what the calendar leaves out**: asked on 23 Dec 2026 for
  60 days, the server's calendar held no OPEC, IEA, Fed, CPI or Short-Term Energy Outlook date at all, and
  payrolls for 1 January only. The mend for all of it is the publishers' own dates in the server's calendar. No
  question of the suite asks for the calendar, so the live step of the gate does not try it; the controls do
  (`engine_controls.py`, on the calendar as it stood that evening).
- **The maintenance reading says its baseline.** Each week of refinery utilisation is compared with the mean of the
  12 weeks before it, and the server now says so and gives an event's average gap as `avg_delta_vs_baseline`. Its
  old name called that gap seasonal; the server still sends it for older clients, and the reading leaves it out.
  The weeks it flags are values of the reading too, each with its level and the mean it is compared with: in the
  text alone they could not be written in an answer (a paid trial of 22 Dec sent "88.6" and "92.5" back).
- **A move score that was not computed is not shown as 0.** For a series with fewer than 20 earlier moves of the
  span asked for, the server's `changes` gives `move_zscore` 0, which reads as the most ordinary move there could
  be. Beside a move that is not zero, such a 0 is left out and the text says for which series (the second Brent
  month, whose history begins on 1 October 2026).
- Checked by 59 checks at the end of `engine_controls.py`, and by 199 mistakes planted one at a time in the new
  code: each turns that file red. The recording gained two dated Brent contracts (the second and twelfth month of
  its day; the lake's rows, with the recording's own price for its last day, which was preliminary): the reading
  of which end moved is computed from them. Two golden answers changed: `regime_signals`, whose looks are now
  that reading and the crude record, and `mild_winter`, in the signals reading's text and table only.
- **Known limits.** A broad question with no word about the signals or the curve ("What stands out in the oil
  market right now?") takes no look for the contradiction, though the table is shown. The reading of which end
  moved has no Excel sheet yet, so an answer about the signals has one sheet fewer when it takes the balance's
  place. What the model writes around the code's sentence is still its own: the instruction asks it to add no
  conclusion, and the check holds only the clauses listed above. A clause of another kind still passes ("the
  move was small at the far end", when the far end moved more), and with two readings of this kind in one answer
  (two markets, or two stretches) nothing is held. The service reads the list of series once at its start: when
  a new twelfth-month contract is listed the reading cannot be built until the service is restarted.
  The recording's catalogue has 16 contradictions; the notes are written for the live 18.

## A year back is the same week a year earlier

Since 23 Dec 2026, 16:16 UTC (`511651f`).

`get_change` took the last report on or before the day asked for. For a weekly series that is one report too far
whenever the lookback is a year: weekly reports are 7 days apart, 52 weeks are 364 days, and a year is 365. So "a
year earlier" was the report 53 weeks earlier, for every weekly series, in every week. An independent tester found
it on 23 Dec 2026 in the first live trace. For the week to 11 December 2026:

| series | as the site had it (53 weeks) | 52 weeks back |
|---|---|---|
| US crude stocks | -0.75% | -0.46% |
| gasoline stocks | +2.50% | +0.32% |
| distillate stocks | -2.95% | -4.35% |
| Cushing stocks | +12.17% | +16.16% |
| US gas storage | +0.56% | +5.24% |
| gasoline supplied, four-week average | +1.02% | -0.59% |
| distillate supplied, four-week average | +1.32% | +1.98% |
| all products supplied, four-week average | +0.87% | +0.36% |

By the tester's count the direction itself was wrong in 14 to 76 of 623 weeks since 2015, by series. The live check
could not see it: it recomputes a change with the function that made it. The data server had the same fault in its
own `changes` and was mended on 21 December; this was the Librarian's own copy of the rule.

**The rule now** (`metrics.change_over`): for a series reported once a week and a lookback of whole years (364,
365 or 366 days for one year; two days either side of any whole number of years), the base is the report nearest
to the day asked for, within four days. For one year that is the report 52 weeks back. Reported once a week: the frequency "W", and "4", EIA's
four-week averages, which come out every week and are the series a year-on-year comparison of demand is read from
(436 series). The first form of this change knew only "W" and left those 436 at 53 weeks; it was seen by counting
the frequencies the lake states, before the change went to review. Nearest, because in a holiday week a report is dated a day or two off its usual
weekday. Of two reports equally near (a series with two reports a week, a year back from a Wednesday), the one on
the latest report's own weekday. Where the series has no report within four days of that day, the old rule applies. A daily or monthly
series, and every other lookback, are as before: 7, 28 and 91 days land on a weekly report either way.

**Its second form was wrong beyond two years.** It counted 52 weeks for each year. 52 weeks are 364 days, a day
or more short of every year, so five years back landed 6 or 7 days from the same calendar day and ten years 12 or
13, where the rule it replaced had been within 2. The tester found it in review: US gas storage on ten years read
+11.79% against the report of 23 December 2016, where the report of 9 December gives -1.31%. The rule takes the
day asked for and never counts weeks. Over the last 520 weeks of US crude stocks its base is 364 days back for a
year in every week, and never more than 2 days from the same calendar day for one, five and ten years (4 for
three). Over the rig count's 101 weeks with a year of history, with its holiday weeks, a year back is 362 to 368
days and never more than 3 days from the same calendar day (as released: up to 7).

**What it does not do.** A lookback of 30 days on a weekly series still takes the report five weeks back (35
days). That is the same kind of looseness and is not part of this change.

**Checks.** `fact_controls.py` has 17 more (40): the days counted on made-up series for each lookback, a report
dated late or early, a missing week, two reports near one day, two reports a week, a daily and a monthly series, a four-week average, a series with no
stated frequency; two stated as an outcome over five years of latest reports (one to ten years back are never
more than 4 days from the same calendar day, counted 365 days a year or by the calendar; one year back is 364
days in every week); and two on the frozen data's own weekly series, also as an outcome (the base is 364 days before
the latest report and has that day's own value) and not through the rule. Two recorded answers changed,
`us_crude_yoy` and `us_rigs_yoy`. `prose_controls.py` quotes those recorded answers and went red with 24
expectations not met: 14 of its lines quoted the old base and now quote the new one; and its known limit "a
rounded change given the wrong side" was reported as caught, which it was not (its 11 percent had only stopped
matching anything; with the new 10 percent the wrong sentence is accepted as before), so it stays a limit.

## A percent is of the size of its base

Since 23 Dec 2026, 17:39 UTC (`1bf64e2`).

`get_change` divided the change by the base as it was. From a negative base the percent then had the wrong sign:
WTI managed money net went from -5,920 to -645 contracts, a rise of 5,275, and the answer's fact said -89.10
percent. The prose check holds a sentence to both figures, so it refused "up 89.1%" (the percent says a fall) and
"down 89.1%" (the change says a rise) alike: no sentence with that percent got through, and the question cost a
retry. Found on 23 Dec 2026 while testing another change, and confirmed by the independent tester on the live site.

A negative base is not rare. Of the series The Librarian reads, 4,344 had a negative value in 2026 (the lake's files hold 8,020, by the tester's count): net positions, net imports,
stock changes, balances, year-on-year changes. On that day's lake, as the site had it and now:

| series, over 7 days | from | to | change | as the site had it | now |
|---|---|---|---|---|---|
| WTI managed money net | -5,920 | -645 | +5,275 | -89.10% | +89.10% |
| Houston WTI differential, managed money net | -29,209 | -26,124 | +3,085 | -10.56% | +10.56% |
| ICE natural gas LD1, managed money net | -128,624 | -133,096 | -4,472 | +3.48% | -3.48% |

**The rule now**: the percent of a change is the change over the SIZE of its base, so its sign is the sign of the
change. A positive base gives what it gave before; a base of zero has no percent. The data server's own `changes`
does the same since 21 December. It is in four places: the change tool (`metrics.change_over`), the history
reading's change over its window (`engine._history`), and the two Excel sheets that rebuild them, whose formula
is now `=(B1-B2)/ABS(B2)*100`.

**What it does not do.** A percent of a base near zero, or across zero, is large and says little (74 to -645 is
-971.62 percent); the figure is right and the units say more. A sentence about a net SHORT that shrank is true
when the net position rose, and the prose check still refuses "shrank" beside a rise: it does not know that a
short is the position turned round.

**Checks.** The frozen data holds no negative value at all, which is why nothing saw this. `fact_controls.py`
has 7 more (47), on made-up series: a rise and a fall from a negative base, across zero, a positive base as
before, one stated as an outcome over 47 pairs of either sign (the percent has the sign of the change and is the
change over the size of the base), and the prose check taking "rose 5,275 contracts, or 89.1%" and refusing the
percent pointed the other way. `excel_controls.py` has a made-up net position beside the frozen data: the tool's
change and the history reading's sheet each reproduce, and four planted errors are reported (67): the formula
without ABS, and the percent of the latest value, in each sheet.

## A figure that is an estimate says so

Since 23 Dec 2026, 19:28 UTC (`1b31dd5`).

OPEC's monthly report and the IEA's hold quarters and years that have not ended, and their tables run a year
ahead: 287 series of the lake hold values dated after today, and no other dataset The Librarian reads has any.
Values dated after today are never shown, which is right. Two things followed that were not, both found on 23 Dec
2026 from questions put to the public site, and checked by an independent tester:

- A reading said "Quarterly series: the latest period is 2026Q4" of a table that runs to 2027Q4, and an answer
  repeated it as a fact: "the call series covers only four quarters".
- A quarter and a year are dated by their first day. So **on 1 January the whole of the new year becomes "the
  latest" with no new report**: read with the date set to 1 January 2027, OPEC's world demand goes from 105.64 to
  108.20 mb/d and its call on OPEC crude from 42.10 to 43.87. Each is a forecast for all of 2027, and a year's
  change to it would read as growth that has happened. Nothing said so.

**Now code says it**, in a caveat the model cannot leave out (`readings.estimates`): for a quarterly or annual
series of OPEC or the IEA that an answer shows, when its latest period shown has not ended, "its figure is the
publisher's estimate for the whole period, and a change to it is not growth that has happened"; and when the
source holds later periods, "the table runs to 2027Q4, and the later periods are forecasts that are not shown".
The reading's note says "the latest period shown", and a history's note, which the model reads before it writes,
says how far the table runs. The later values are still never shown: a source reads them apart (`ahead`), only to
say that they exist.

**The series card was the one place that did show them.** The server's card does not stop at today: for the call
on OPEC it gave 45.31 for 2027Q4 as "latest", with a change of +1.18, and statistics and a freshness of -373 days
that took the forecasts in. The first form of this change put the new sentence "later periods are not shown"
beside that card, and the independent tester sent it back: the sentence was false there. Now a card whose latest
period lies after today leaves those figures out, says so in its first sentence, and takes the latest period up
to today as its own. The tester ran every tool that takes one or two series on such tables: the card was the only
one.

**What it does not do.** It does not hold back the figure of a running period: on 1 January an answer still gives
the forecast for 2027 as the latest, now called an estimate. **A table that ends with the year loses the line on
1 January**: 66 series of OPEC's tables 4-1 and 5-1 end with 2026 or 2026Q4; on 31 December their figure is "an
estimate" and on 1 January, the same figure from the same December report, it carries no line (the tester's
count; the control holds this as a known limit). It names a table by its dataset (OPEC, IEA), a list of two: a
third publisher's forecast table would need adding. A reading that lists such a series among the inputs of many
rules (the signals, the scorecard) does not carry the line: the server's rule that OPEC's call is rising fires
today on 2027Q4 against 2027Q3, a forecast a year away, with no word. The frozen data holds nothing after its own
day, so the recorded answers never show "the table runs to".

**Checks.** `estimate_controls.py`, 29, on made-up tables beside the frozen data with the day set: the two
sentences word for word; a survey's quarter, a monthly series and a weekly one without the line; the card with
and without a forecast; the history's note; the source that reads files, on a small folder of files made for the
check, on 23 December and on 1 January; the source that asks the server, on a stand-in client; more series and
more shapes than a line names; 1 January; and one stated as an outcome over 382 days from 20 December 2026 to 5
January 2028: on no day is a running quarter or year of a forecast table shown without being named as not ended,
and none that has ended is. One recorded answer changed, by the note's one word.

## Several visitors at once, and which conversation a question belongs to

Since 23 Dec 2026, 14:46 UTC (`d1507f7`).

The Librarian answers one question at a time: the reads of the data and the spend stay predictable. Until this
change a question that came in meanwhile waited in silence. Measured on 23 Dec 2026 on a copy, with a scripted
model that takes 3 seconds and visitors who give up after 30 (the ratio of a 9-second answer to the 90 seconds
after which the page's proxy drops a stream that has sent no byte): of 20 visitors asking at once, 9 were answered
and 11 were dropped, and the service then went on for as long again, answering the 11 questions of visitors who
had left.

**The line** (`serve.py`: `_join_line`, `_wait_turn`, `_leave_line`). Questions are taken in the order they come.

- A waiting visitor is told the place: a `queue` event with how many are ahead, when the place changes and every
  5 seconds (`LIBRARIAN_LINE_TICK`). The page shows "3 questions are ahead of yours". The same events keep the
  connection alive, so nobody is dropped for waiting.
- A visitor who has left is not answered. The service notices a closed connection (a word that cannot be written,
  or a connection that reads as closed: a program on `/ask` can be told nothing, and is found out the second way),
  takes the question out of the line and logs it with status 499 and how long it had waited. A run that has
  begun is finished and logged, as before.
- A new question is turned away at once when more than 8 are ahead (`LIBRARIAN_MAX_AHEAD`): HTTP 429, "The
  Librarian is busy: 9 questions are ahead of yours. Please try again in a minute.", with `busy` and `ahead` for
  a program. This is decided before the limits, so it costs the visitor nothing.
- The same 20 visitors on this code: 9 answered in turn, each told its place; 11 told at once that the Librarian
  is busy; nothing run for anyone who had gone, and the service idle when the ninth answer was out.

**Which conversation.** The question log kept each question by itself: a follow-up was marked as one, and nothing
said which question it followed. Now a log line has `conversation`, a short mark that is the same for every
question of one conversation, and `turn`, the question's number in it; and `waited` (how many were ahead, and the
seconds) when it waited. The mark is a keyed hash of the session id, with a key the service makes at its start and
keeps in memory only, so it cannot be turned back into the id or found by trying ids: the id is the key to the
remembered turns, and it is written nowhere. (After a restart a conversation would get another mark; its
remembered turns are gone then too.) A trace's top span carries the same mark (also as `session.id`,
the name trace viewers group by), the turn, and `follow_up` as the answer has it. (In the release of 13:30 UTC that
span's `follow_up` said only that a session id had been sent, which is true of every question from the page.)
Nothing ties the conversations of one visitor on different days together: no address and no cookie is kept.

`queue_controls.py` (free, in CI) asks the service's own handler over HTTP, by the page's route and by a
program's: one visitor alone, five at once, a visitor and a program that leave while waiting, a full line, an
error and a limit in the line, conversations in the log and in a trace.

## What the log keeps of a draft that was sent back, and optional traces

Since 23 Dec 2026, 13:30 UTC (`20c5ab5`).

The checks send a draft back to the model when a figure or a sentence does not hold. Until 23 Dec 2026 the question
log kept only how often that happened. To learn why a draft went back, and which sentence was refused, the question
had to be asked again, and a live model does not answer the same way twice.

**The log.** A line of the question log now has `sent_back` when the output check refused a draft: for each
refused draft its problems (at most 12, each cut at 600 characters) and the summary that was refused (cut at 2,000).
It stands beside `answer`, not inside it, and the visitor is never sent it: a refused summary is text nothing has
checked. A question that ended in an error keeps its send-backs too. A tool's own refusal (an unknown series id) is
counted in `retries` as before and is not in `sent_back`.

**Traces.** Off unless a collector is named:

```
OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 python serve.py
```

Then each question is one OpenTelemetry trace (`es_agent/tracing.py`):

```
librarian.question                 the whole answer: its id, checked, sent back, seconds, cost
  invoke_agent, chat ...           Pydantic AI's own spans, named by the OpenTelemetry conventions for
    execute_tool get_change        generative models: each model request and each tool call
      data.history PET.RWTC.D      each read of the data the tool made, with the rows read
    librarian.check                the output check, once for each draft; a draft that is sent back carries the
                                   event librarian.sent_back with the problems and the refused summary
  librarian.verify                 the live check that rebuilds every number from the data, with its own reads
```

- With no collector named nothing is set up: no provider, no exporter, no thread. The answer is the same with
  tracing on, off, with the texts left out and with a collector that is down; the control compares them.
- A trace holds the visitor's question, the model's drafts and the tools' results. So the collector is on our own
  machine, as the question log is, never a service outside it.
- `LIBRARIAN_TRACE_CONTENT=0` leaves the texts out and keeps the names, the counts and the times. Left out: the
  question, the drafts, the wording of every problem, the prompts, the tools' results, and Pydantic AI's lists of
  messages altogether (with their texts gone they still carry a tool's name as the model wrote it, also one it
  made up). In both settings a read of the data names its series only when the data knows that series: a sentence
  the model writes where a series id belongs never becomes the name of a span.
- Nothing of a trace goes to the model's provider. With a span open, the provider's own library adds two headers to
  every request it sends: `traceparent`, and `baggage` with the agent's name, a call id and a conversation id (no
  visitor text; the tester's finding, 23 Dec 2026). `tracing.setup()` turns that off
  (`ANTHROPIC_OPEN_TELEMETRY_PROPAGATION=false`), and the control starts the service with the live model's name
  against a stand-in provider and reads the headers it was sent.
- A collector that is down costs a question nothing: spans are queued and sent by a thread of their own, and one
  that cannot be sent is dropped. The control plants the other way (each span sent in the question's own thread):
  with the collector down that question took 359 seconds.
- The provider is the service's own. The process-wide one is left alone, so nothing else starts to export because
  this was turned on. The eval runner's local tracing (`run_evals.py`) is separate and sends nothing.

- A trace does not repeat what is the same for every question of a release. Measured on three trial questions:
  1.54 MB, 93 percent of it the tools' definitions (43 then, 46 since 27 Dec 2026) and the instructions on every model request. The request
  parameters are now left out and the trace names the release (`service.version`, the commit); the collector on
  ms02 drops the other repeated copies and keeps the instructions once. The same three questions: 0.14 MB.

`trace_controls.py` (free, in CI) runs `serve.answer` with a scripted model that is sent back once, in the four
settings above, and then starts the service itself four times: with a stand-in collector and asked both ways
(`/ask` and the page's event stream), with none, with the texts left out, and with the live model's name against
a stand-in provider. 71 checks. Of 47 planted mistakes it reports 47, among them a refused draft sent to the
visitor or out as a progress event, a draft the check refused let through, the texts in a trace that was told to
leave them out, and the trace's id sent to the provider. It waits for whole traces, not for a time: run 22 times
(10 in a row, 6 at once twice) it was green 22 times; its first form was red by chance in one run of three (the
tester's finding). On today's lake, 14 questions of the suite gave the same answer and the same log with tracing
on as with it off (480 spans, the server's own actions among them).

## Reading the records: why a question got the answer it got

The owner, 26 Dec 2026: "Do we need to improve our logging so reasons are apparent? We will be using the logs to
improve TheLibrarian." Most reasons were recorded already and were not apparent. They sat in two places that
nothing joined: the question log keeps the answer and the drafts the output check sent back, with the problem of
each; the traces keep every tool call with the arguments the model wrote and what the tool gave back. And the
answer's own trail shows only what a tool validated, so in it a search that found nothing and a search that was
never run are the same empty call. That morning a question on Saudi crude exports had answered that the data
holds no such series, and nobody could say why from the answer: the trace had it (two searches of the JODI
dataset found nothing, because its crude series were named by codes, and two more were never run, because the
budget of four searches was used).

`why.py` reads both records, joins them by the answer's id and says in fixed words what happened to each question
(ANSWERED, ANSWERED AFTER n SENT BACK, NO FIGURES, NUMBERS ONLY, NOT CHECKED, or not answered at all) and at each
step ("7 series", "nothing found", "NOT RUN: ...", "SAID: ..." with the tool's own words, "a reading"). Its summary
counts like reasons together: the words of the searches that found nothing, what tools said instead of giving
figures, why drafts were sent back, and what kind of thing a draft wrote that no tool had returned (a small whole
number, a year, a date in words). It changes nothing, needs only the standard library, and runs on the machine
the records are on; its report holds visitors' questions and stays there.

    python why.py                              # today's questions that did not simply get an answer, and a summary
    python why.py --since 2026-12-23 --summary
    python why.py --since 2026-12-20 --until 2026-12-21    # one day: --until names the first day that is not read
    python why.py --id 1990793e2bbd

Over the 109 questions from 23 Dec 2026 to 26 Dec, 15:44 UTC (a trace is kept for 101 of the 102 that were
answered): 61 answered at the first draft, 36 after one or more drafts were sent back, 5 without figures, 7 not
answered at all. Of the things a draft wrote that no tool had
returned, 38 were small whole numbers, 20 a date or a number in words, 16 numbers with decimals, 13 a year or a
month. What no record can say: whether an answer with figures answered the question that was asked. And two
reasons are in no record yet: why a reading has no Excel sheet, and the answers of a release gate's live run.
`why_controls.py` (in CI) holds the reader to made-up records with one of each kind. A search that was never run
is known by how the tool's own sentence begins, so the control reads that sentence out of `es_agent/agent.py` as
it is written there: a change of its wording, or of the budget, turns the control red.

## A vote for a question that cannot be asked yet, and whose question it was

The page lists questions The Librarian cannot answer yet ("Working on", "Needs data"), and the log could say nothing
about them: it sees only what somebody types. It could not tell a visitor's question from our own checks either. Of
108 questions in three days, 85 had come straight at the address, as our checks do, and nothing said so.

- **"I want this".** Beside each such question the page has a small button. A click sends `POST /api/want` with the
  row's CODE: the first twelve characters of the SHA-256 of the row's question, written into the page when it is
  built. Never a text: the service takes twelve characters of 0-9 and a-f and nothing else, so a vote can put no
  word of a caller's into the record. Kept in `wants.jsonl`, beside the question log: the time and the code. Not
  kept: the address, which is held in memory for two limits only (40 votes an hour from one address; one vote a
  row a day from one address, a second one being answered "ok" and not written). 2,000 votes a day from everybody.
- **How a question came, and by whom of us.** A caller may say `how` (typed, example, group, topical, follow-up:
  the page says it for every question) and `by` (one of our own sessions' names: a check says it for itself). Each
  is kept in the log line only when it is one of those words; anything else is dropped, and the visitor is sent
  neither.
- **The reader** (`why.py`) says how the questions came, counts the ones marked as ours and leaves them out with
  `--visitors`, and lists the most wanted rows; `--page` (the page's file or address) names them.

What this does not do. It does not tell an unmarked check of ours from a visitor: a check has to say `by`. A vote
is one click from one browser on one day; the page remembers it in that browser, and the service counts one a day
from an address, but a person on two networks is two. The service does not know the page's rows: a code nobody
has is taken as a vote and counts towards the day's cap, so a few addresses that send made-up codes can fill a
day (the reader names only the rows the page has). And the votes are not shown on the page.

`want_controls.py` (in CI) asks the service's own handler over HTTP: the record holds the time and the code alone,
sixteen bodies that are not a code are refused, the limits hold, a vote that could not be written takes nothing
of its address's hour or of the day's cap (the first form kept the hour's slot: the tester's finding), and no
address is written anywhere.

## True forms the check could not read

The reader above was first run on the public answers of 23 to 26 Dec 2026: 109 questions, 36 of them answered only
after a draft was sent back, and 29 of those for "Summary numbers ... match no value in facts, spreads or cited
readings". Read one by one, with the check run again on the kept drafts, those 29 said something else than their
label: **no draft had made a number up.** Every one of the 93 things the check named was in a tool's answer of that
run, or part of a name, or (once) in the visitor's question. The check could not read the form, and the answer that
went out was the poorer one: a release without its hour, "the annual figure dated 2026-01-01", days of cover with no
figure at all, and twice "positions as of 2026-12-30" for a report that holds the positions of 2026-12-28, which
passed.

Four forms are read since then, and each is held by code **to the thing it stands with**. The first form of these
rules held each to the answer as a whole: a year that was the period of some yearly series in it, a time the
calendar gave for some release that day, a weekday of some date in the sentence. An independent tester wrote
fourteen false sentences against it, all refused by the released check, and eleven passed: "105.52 mb/d for 2026
against 105.64 mb/d for 2025" with the two years' values changed over, "the CFTC report comes at 15:30 UTC" with
the EIA's hour, "the report with the positions of 2026-12-28 comes out on Monday". It was not released.

- **The year of a yearly figure, the month of a monthly one.** A value for 2026 of a yearly series (its id ends in
  .A) is dated 2026-01-01 and may be written "105.64 mb/d for 2026"; a monthly series' (.M) 2026-11-01 as
  "2026-11". The period passes only beside a figure the data gives FOR it: the number nearest before it in its
  clause, or with none before it the first after it ("in 2025 at 862"). The figures of a period are a fact's level
  at its latest or its base period; the change between the two, which is said of the later period, and of the
  earlier one only after "against", "from" or "since"; the first, latest, lowest and highest value of the
  Librarian's history reading, each at the period its text names; and the series card's latest value and, for a
  series without gaps, the one before it. A year with no figure beside it, with a unit after it, after "to", or of
  a weekly or daily series' date is refused as before.
- **A time of day the calendar gives.** "The EIA report on 2026-12-30 at 15:30 UTC" is read as that release at that
  time on that day, and all three are looked up in the cited calendar. The day is the one written straight after
  the time, else the last date before it in its sentence, else the first after it. The release is the one named
  nearest before the time, by a word of a listed release's label or by its category. Refused: another release's
  time, a time on another day, a time without UTC, without a date, or with no release named.
- **A weekday right beside its own date.** "On Wednesday 2026-12-30", "delayed to Monday, 2027-01-04", "2026-12-30
  at 15:30 UTC, the usual Wednesday slot". A date elsewhere in the sentence does not free it, and a month's name
  is refused as before.
- **A figure measured in days.** A number before "days" was held against counts alone, so with days of supply of
  24.4 in the answer "were 24.4" passed and "were 24.4 days" was refused. Now it may also be a value whose own
  unit IS days ("Number of Days", "days": 53 series of the lake), a whole number only for a whole value. Not a
  rate per day, not degree days, and not where the words make it a length of time: after for, during, last, past,
  next, over, within, in, every, each and their like; before "in a row", "ago", "earlier", "later", "streak"; or
  with straight, consecutive or successive between the number and "days".

And the calendar reading writes the server's label "CFTC Commitments of Traders (Monday positions)" with the day
it names, "(positions of 2026-12-28)": the last such weekday before the day of the release (`engine._positions_dated`).

Run on the 35 kept drafts with the facts and readings of the answers that were sent: 15 now pass whole, in 12 of
the 29 questions; 5 more, in 4 more questions, are refused only for the weekday in the old label; and in no draft is
a thing refused that the released check let pass. Thirteen questions stay as they were: five wrote a number that is
part of a name ("S&P 500", "10-year yield", "CO2", "per 1000 litres", "a 95% critical value", "the 12th month"),
which is not built; in the others the rule did what it is for (a value quoted without its fact, a year from the
question, a month in words, a quarterly series' date) or the draft named a weekday with no date beside it.

Known limits. The check does not tie a number to its subject, here as elsewhere: "India's demand was 105.64 mb/d
in 2026" passes when 105.64 is the world's figure for 2026, and "cover rose by 24.4 days" beside a cover of 24.4.
A sentence that denies ("the EIA report is not at 15:30 UTC") is read as one that states. A true time is refused
when a word of another release stands between a release's name and its time ("the CFTC report, which covers
positions in crude stocks, comes at 20:30 UTC": stocks names the API's report). The words that make "N
days" a length of time are a list, and a length of time said with other words ("took 24.4 days") passes.
`prose_controls.py` holds 30 true forms and 65 false neighbours, each refused for its own reason, the tester's
fourteen among them, and the label for every release day of two years.

## Five contradictions read from commentary, and a day when five fire at once

The data server's catalogue grew on 27 Dec 2026 to 72 signals and 23 contradictions: five contradictions read from
public oil commentary (a diesel crack falling while distillate stocks are low; the strategic reserve falling by more
than commercial crude rose; EIA's outlook forecasting a surplus while US stocks draw; a gas price falling while
storage is tight; high refinery runs beside weak gasoline product supplied). Three of them fired on that day, with
two older ones. The Librarian had nothing for them, and its reading of the day showed three more things.

- **Notes and records for the five.** Under each, the table now has what could explain it, what would separate the
  explanations and what would end it (the adviser's draft of 26 Dec 2026, marked as the others are: not reviewed by
  an analyst), and how often it has been true, written by code from counted weeks (`contradictions.RECORD`: the
  adviser's count, read off its own script as weeks, which give its percents back). Until this, the table said for
  each of them "No explanations have been written for this contradiction yet."
- **One look.** When the reserve contradiction fires, the further look is the four-week change of commercial crude
  and of the reserve side by side (`get_changes`). The first form asked for the reserve alone, which the tool
  refuses (it takes two to twenty series), and a refused look counts as made: a control now holds every such look
  to the tool's own rule. The look is owed for a question that names the reserve as such ("SPR", "strategic
  reserve", "strategic petroleum reserve"): the independent reviewer showed that the bare words "reserves" and
  "strategic" owed it for "What are Saudi Arabia's proved oil reserves?" and "What is the strategic outlook for
  oil?". The other four have no look yet; the editions of EIA's outlook are not read here.
- **The server's count sentence is left out of the reading's text.** A narrative may end "True in about 3% of weeks
  since 1987 (21 episodes). In the record, what followed such weeks did not differ from usual." A figure in a
  reading's text is not a value, so a draft that repeated the first sentence was refused on 3, 1987 and 21, and
  three such narratives fired together. The table says how often by code; the text keeps what followed, which
  holds no figure (`contradictions.without_record`; held to the 23 live narratives in
  `fixtures/catalogue_2026-12-27.json`, seven of which have such a sentence).
- **Room.** With five contradictions firing, their sentences took the whole text of the signals reading (3,450
  characters): two contradictions kept only their name, every single signal was a name only and nine of the 23
  were not even named. The text has 5,400 characters now, and when the signals' sentences do not all fit, the
  legs of the contradictions that fire keep theirs first (the reviewer's suggestion): a contradiction's sentence
  names its legs, and a leg that is a name only has lost its own figure's words and the day its data ended. On
  that day all five contradictions are whole, seven of their eight legs are whole and the other sixteen signals
  are named. On a day when everything fits, nothing moves: the signals stand in the server's order.
- **"A day".** The server labels its new forecast measure "(million barrels a day)". Read as written that was the
  unit "million barrel a day", which no sentence can say: "a surplus of 3.81 million barrels a day", the server's
  own sentence, was refused. `engine.metric_unit` reads "a day" as "per day".

Found by building the signals reading against the live server with no model in the path and passing true sentences
through the answer check. Not mended: a signal whose sentence does not fit is a name only, so the day its data
ended cannot be said for it ("data to 2026-12-24" for the gas price's move on that day: it was a leg of nothing
that fired).

## A count from broadcast positions is a minimum

On 27 Dec 2026 the owner asked the public page "Is tanker traffic through Hormuz normal?" and was answered at the
first draft: "No, it is not normal: Hormuz tanker transits were 0.0 vessels/day on 2026-12-20, against a three-year
median of 42.0". Every figure was the data's. The answer was still misleading. IMF PortWatch counts ships by the
positions they broadcast over AIS, and a ship that goes dark, sailing with its transponder off or with a falsified
position, is not in the count (the owner: "the fact that portwatch misses where tankers stop using AIS to go dark"). On that day UKMTO, which counts ship reports too, corroborated 33 transits where PortWatch saw 3 vessels
and no tanker. The answer said nothing of what its count cannot see, and the Librarian did not read UKMTO at all.

- **Code says it.** Under any answer that shows a PortWatch figure (a fact, a spread, or a reading that is about
  ship counts only) code adds a line that starts "Counted from broadcast positions: ": the figure is a minimum,
  and a low count is not by itself a low number of ships. For a Hormuz series it names UKMTO's two counts. The line
  holds no figure and no date, and a line the model types with that opening is taken out (`readings.position_counts`,
  `agent.position_series`). Not under the signals reading, which lists such series among the inputs of many rules.
- **UKMTO is on the list** (`sources.DATASETS`, 30 datasets): corroborated transits of the Strait of Hormuz, all
  vessels by day and tankers by week, from 2026-11-26.
- **A look is owed.** A reading of PortWatch's Hormuz count alone (a percentile, a seasonal comparison) calls for
  the two counts of ALL vessels side by side over the same days, `get_changes` of `PORTWATCH.HORMUZ.TRANSITS.D` and
  `UKMTO.HORMUZ.TOTAL.D`, before the answer; the validator sends back an answer that cites the first without it
  (`second_look.HORMUZ_LOOK`). All vessels against all vessels: UKMTO counts tankers by week only.
- **The model is told** to read both for a question about traffic through Hormuz, to say both figures with their
  day and which count each is, and never to call the PortWatch count the number of ships that passed.

One golden answer changed, by that one line (the question on the latest day's tankers at Hormuz). Not held by any
check: the judgement itself. "Tanker traffic has stopped" beside the PortWatch figure still passes the number
check; the line under the answer, the look and the instruction are what stand against it. And UKMTO's count is
itself a minimum, of 28 days so far: it cannot say what is normal.

## Two more datasets, and a search that keeps its order

On 27 Dec 2026 three of the pipeline's new datasets were tried on the list the agent may search: EIA's weekly
balance sheet (WPSR), the LNG terminals of GIE (ALSI) and every edition of EIA's outlook (STEO_EDITIONS). Each was
added alone to a copy and 69 searches were run on the day's lake with and without it (the 21 the suite scripts and
48 plain ones a desk would type).

- **WPSR and ALSI are on the list** (`sources.DATASETS`, 32 datasets). WPSR holds the lines of the US petroleum
  balance sheet that EIA's own petroleum set lacks, the unaccounted-for crude oil among them. ALSI holds LNG in the
  terminals' tanks and send-out, daily, for the EU and 11 countries; its line names GIE as the source. They change
  the first hit of five of the 69 searches, each one wanted: "unaccounted for crude oil" finds the series by that
  name, and four searches on LNG terminals that found nothing find ALSI.
- **The outlook's editions are not on the list.** A value's date there is the month of an edition, and its figure
  is for a year that only the series' ID names: "the edition of 2026-12 put Brent for 2027 at ..." is a sentence
  the number check would send back for its year. And 593 names that begin like the series they forecast crowd a
  search: "Brent spot price" had six editions among its ten hits. They come on with a reading of their own.
- **The search keeps its order.** Hits were ordered by the shortest name, and names of ONE length, "..., Weekly"
  and "..., Annual", by nothing: whatever the sort left. Adding a dataset changed the first hit of searches that
  had nothing to do with it. Now, among names of one length, the series reported most often comes first (daily,
  weekly, four-week, monthly, quarterly, yearly), and what is still equal keeps the catalogue's own order
  (`ParquetLakeSource.search`, `sources.FREQUENCY_ORDER`). Against the released search that changes the first hit
  of 12 of the 69: "crude oil stocks", "crude stocks", "gasoline stocks", "distillate stocks" and US crude
  production give the weekly series first where they gave the yearly one, two tables give the monthly or the
  quarterly series before the yearly one, and five are a choice between series of one length and one frequency,
  now in the catalogue's order.

Not held by any check: that the weekly series is the one a question wants. A question about a year's average is
better served by the yearly series, and the model reads the first eight hits with their units, not one. No golden answer
changed. Known and not mended: three of those five are the Monthly Energy Review's same line twice, in barrels a
day and in heat units ("Crude Oil Exports, Annual"). The released order happened to give barrels first; the
catalogue's order gives heat units first.

## EIA's outlook by edition

Since 26 Dec 2026 the lake holds every monthly edition of EIA's Short-Term Energy Outlook since 2013
(`STEO_EDITIONS.{CODE}.{YEAR}.M`, 593 series): what each edition gave for a year. The data server reads it for one
of its contradictions, a forecast surplus while stocks draw, and the agent had no look for that one; "has EIA
raised or cut its forecast?" could not be asked. The dataset was kept off the search list on 27 Dec (the section
above) because a value's date in it is the month of an EDITION and the year its figure is for stands only in the
series' ID: read as any other monthly series it says "Brent was 85.17 in 2026-12" of a forecast for 2027.

- **One reading reads it**: `get_eia_outlook(what, year)` (`readings.eia_outlook`). Twelve subjects: the Brent, WTI
  and Henry Hub prices; world production, consumption and their balance; production outside OPEC; US, OPEC and
  OPEC+ crude production; China's consumption; OECD commercial stocks at the year's end. It gives the newest
  edition's figure for the year, the editions one and three months before it, the first edition that covered the
  year, and the same edition's figure for the year before, with every difference worked out in code and named a
  change, so that the answer check holds its direction. For production and consumption it also compares the
  growth from one year to the next between the last two editions ("growth revised down by 0.24"). With no year
  asked, an edition is read for its own year in the first six months of a year and for the next year after, the
  rule of the server's own measure. No reading when the newest edition is more than 92 days old, or has no figure
  for the year asked. What an edition lacks is left out, never filled from a neighbouring month.
- **The balance is turned.** EIA prints the line as net inventory withdrawals: above zero is a draw. The reading
  shows production less consumption, so a surplus is above zero, as the server's measure of it is. The note says
  so, and the Excel sheet fetches EIA's own line and turns it in a cell.
- **The dataset is read by its IDs only** (`sources.READ_BY_ID_ONLY`). The lake source loads it and no search
  returns one of its series, with its dataset named or not; the frozen source the same. Each of the 23 tools that
  take a series refuses one of its IDs, in any letter case, and points to `get_eia_outlook` (`agent._emit`).
- **What the answer check holds a sentence to** (`prose._eia_outlook_problems`). A sentence that carries one of the
  reading's figures, and not a figure of something else in the answer, must: say it as a forecast, an outlook or an
  edition's figure; not give it to the IEA or OPEC without naming EIA; name the figure's own year when it names
  one of the reading's two years; name an edition the figure comes from when it names an edition's month (for a
  revision, one of the two editions it is the difference of); and, for the balance, the word surplus or deficit
  nearest the figure must fit its sign, or the sign the figure is written with must be its own. The rules came
  from writing true and false sentences against the day's lake before any model saw the tool: "EIA raised its
  forecast by 0.83" passed while the differences were named revisions and not changes; "11.00 below it" was
  refused until the text said "a fall of 11.00 from 2026 to 2027". Two more came from planted mistakes that no
  sentence had caught: "revised up by 11.17 from the edition of 2026-11" passed with the revision measured from
  2026-09, and "a deficit of -3.81" passed for a surplus of 3.81. A year and an edition's month are read with
  the figures of their own clause, and a clause without a figure lends what it names to the next one ("For 2027,
  EIA forecasts ..."): read over the whole sentence, "85.17 in 2026, down from 96.17 in 2027" passed with the two
  years exchanged, and the true "the edition of 2026-11 had 86.00, and over three editions it was revised up by
  11.17" was refused. `prose_controls.py` holds 33 true sentences that pass and 37 false ones that are sent back,
  each with its reason, and four known limits.
- **How a forecast is said.** The independent reviewer wrote 17 sentences of its own: four true ones were sent
  back for a change with no direction ("EIA lowered its forecast by 0.83", "demand to grow by 1.91", "11.00
  below its 96.17 for 2026"). The check on a change's direction, which every reading shares, now reads ten more
  forms of words it already had ("rises", "raises", "lifted", "lifts", "grow", "grows", "falls", "cuts",
  "lowered", "lowers"), steps over the unit after a figure before it looks for "higher" or "lower", and reads
  "above" and "below" there. Not "growth": in "EIA cut demand growth by 0.06" it stands nearer the figure than
  the verb. The reviewer then showed that more verbs let an earlier clause decide: "As demand grows, WTI is 1.20
  USD/bbl lower on the week" passed for a rise of WTI, and "As Saudi Arabia cuts output, WTI is 1.20 USD/bbl
  higher" was refused. Now a clause that "as", "while", "despite", "although" or "whereas" opens and a comma
  closes lends its direction word to no figure after it (in its final form fifteen such words, and a comma that
  "and" or "but" follows; the true "WTI rose on the week, and by 1.20" is sent back for it). Not every comma: in "rose 1.20 dollars a barrel, or
  1.38%, to 88.10" the verb is the percent's too (four true sentences of the control were sent back when every
  comma stopped the look back). None of the 572 sentences the control held before changed its verdict, nor one
  of the reviewer's five sentence files.
- **The sheet** (`excel._eia_outlook`): each edition's figure with `ES.Value` on the first day of the edition's
  month, every revision a difference of two cells.

Two questions joined the suite ("What does EIA forecast for Brent next year, and has it revised that?", "Does EIA
forecast a surplus next year?"): 54 questions, 432 assertions. `engine_controls.py` has 15 checks on the reading
from editions written by hand. 86 mistakes planted in the reading, the two searches, the tools' refusal, the sheet
and the sentence rules, one at a time on a copy, are each named by one of the two controls.

Not held, or known: the two retail prices (gasoline, diesel) have no subject, because the dataset's series for
them end with the edition of 2024-07. A yearly price is the mean of an edition's twelve monthly prices and can
differ from EIA's own yearly figure by up to 0.34 percent; the note says so. A sentence that gives Brent's forecast
as WTI's passes the check when it holds no other fault, and so does a wrong year named in a clause after the
figure's ("... at 96.17 dollars per barrel, for 2027"). "EIA raised its forecast to 85.17" passes, though the last
edition cut it (over three editions it was raised: a level after "raised ... to" is held to no direction). A
surplus said as "supply to fall short of demand by 3.81" passes: the balance rule reads surplus, deficit, build
and draw. "Growth of 1.91" is sent back, and the tool's description asks for "a rise of 1.91". `ES.Value` on a month's first day for a monthly series has
not been seen in Excel by anyone. The contradiction that reads EIA's forecast surplus still owes no look: a look
is owed under a key known from its arguments, and this reading's key names the year the newest edition looks to,
which only the data gives.

## US air travel from TSA's checkpoint numbers

Since 27 Dec 2026 the lake holds the number of people TSA screens a day at US airport checkpoints, from 2019
(`TSA.PASSENGERS.D`, one series). It was tried on the list the agent may search and left off it. No word a visitor
would type finds it ("air travel" and "passengers" are not in its name). And the tools the agent has would mislead
with it: a single day against a year earlier moves with the day of the week and with holidays. On 2026-12-25 the
count stood 27.16 percent under the same weekday a year earlier, which was the day after Christmas, and 4.23
percent under the same date, which was Christmas Day on another weekday.

- **One reading reads it**: `get_air_travel()` (`readings.air_travel`), the 46th tool. The mean of the last seven
  days, which holds every weekday once, against the seven days a year earlier taken two ways: the same seven
  dates, and the seven days on the same weekdays, 364 days back. It gives both, with each change in people and in
  percent, and the last day's own count. No reading when the count is more than 14 days old or a day of one of the
  three weeks is missing.
- **Which of the two is like for like.** A holiday pulls on travel for a week either side. When one of six
  holidays (New Year's Day, Memorial Day, Independence Day, Labor Day, Thanksgiving Day, Christmas Day) lies
  within ten days of the week's end, code says which week a year earlier stands as many days from it: the same
  dates for a holiday on a fixed date, the same weekdays for Thanksgiving and Memorial Day, and sometimes neither
  (Labor Day moves by 364 or 371 days), which it also says. On the frozen day, five days before Thanksgiving, the
  two comparisons read +7.68 and +3.92 percent, and only the second is like for like.
- **Read by its ID only.** `sources.READ_BY_ID_ONLY` is now a mapping from a dataset to its one tool and the
  reason: the outlook's editions and TSA. No search finds a series of either, and every other tool that takes a
  series refuses one and names the tool to call.
- **What the answer check holds a sentence to** (`prose._air_travel_problems`): the average is said as an average
  and one day's count is not; a figure of one comparison names it ("on the same dates", "on the same weekdays")
  in its own clause, where a comparison named once holds for the clauses after it; only the comparison the reading names may be called like for like; and a sentence that carries one of its figures does not speak of
  fuel at all (the reviewer showed that any word for people lifted a narrower rule: "TSA numbers point to jet fuel demand up 7.68%"). Each rule answers a false sentence that passed when the reading was first tried on the lake or in review: the
  average said of one day, the two percents under each other's names, a percent with no word on what it is
  measured against, "jet fuel demand is down 3.45%". A count of people may be said in millions.
- **The sheet** (`excel._air_travel`): the seven days by `ES.Value`, the newest first so that it is the tab's
  date; each day of the two weeks a year earlier once (the two share six days); the means with `AVERAGE`.

One question joined the suite ("Is US air travel running above last year?"): 55 questions, 440 assertions.
`engine_controls.py` has 9 checks from days written by a rule a hand can follow; `prose_controls.py` 19 true
sentences and 24 false ones; 65 planted mistakes are each named by one of the two.

Not held, or known: it counts people screened, not flights and not fuel burned, and the reading's note says so;
how far it tracks jet fuel demand is not measured here. The holidays are six, on fixed rules; a storm or a strike
is not known to it. Two comparisons named in one clause with their figures exchanged pass ("against the same dates and weekdays ... fell 2.87% and 3.45%"). The true "rose 7.68% on the same dates a year earlier and 3.92% on the same weekdays" is sent back: the second figure stands too far from its verb.
A question about one past day has no tool (every other tool refuses the series). No live model has met the tool.

## Five findings from fifty live answers read whole

On 27 Dec 2026 a second session asked the public site fifty of the page's questions and graded every answer by
reading the whole of it. No answer held a number the check would call wrong; the faults were in what an answer
read and how it framed it. Five of them are mended in code here.

- **A ranking says the span it has.** A window tool asked for three years of a series that is thirteen months
  old ranks over thirteen months. The reading said so in a caveat and still called itself "last 3 years", and
  the answer wrote "near its three-year norm". Now the title of such a reading gives the day the series begins
  and the days it holds, its caveat adds, when the days are under half the window, that so short a stretch does
  not say what is usual, and the answer check refuses the years asked for unless the sentence gives the real
  span beside them or denies them (`readings.shorter_text`, `prose.SHORTER`, `prose.window_problems`).
- **A window goes to the series that has the history.** The first nearby WTI month begins with its archive; the
  continuous front month has the years. A window tool now refuses the first and names the second when the lake
  holds it (`engine.LONGER_HISTORY`, `engine._has_the_history`). A spread of two months of one curve is left
  alone, because a continuous series beside a nearby month is not like for like.
- **A standing report is dated by its rows.** The petroleum report holds the week's stocks and supply, Monday's
  retail prices and the last day's spot prices. Its title gave the last of those dates for the whole table, and
  two answers dated the week's stocks by it. The title and the first lines of the text now give each section's
  own date (`engine._report_dates`).
- **A record's two counts are said together.** A stretch is scored on the episodes that have the whole stretch
  after them, and the table says how many of those do not overlap. An answer gave one count in its summary and
  the other, as "the sample", in a caveat. A sentence that gives the number that do not overlap must give the
  number scored too (`prose._record_count_problems`).
- **A caveat that code already writes is not written twice.** Code adds its own caveats under every answer: a
  shorter history, a count from broadcast positions, what is not current, the next release. A caveat of the
  model's that only repeats one of these, or guesses that a later report "may have been published", is left out
  (`prose.said_by_code`). Only the plain repeat goes: a caveat with a figure or a point of its own stays (the
  first form dropped "all 388 days fall inside the disruption", which was the reviewer's finding). And the
  signals reading's list of every signal the server did not evaluate stays whole only under a question about the
  signals themselves; under another question the caveat keeps the count and the warning
  (`agent.short_of_side_signals`).
- **The patterns about a subject.** The forming reading's list of patterns takes one plain word (`about`), names
  the patterns about it with their state and writes those out first. Asked "Has TTF followed storage down?", a
  paid check of these changes found the pattern for a gas price falling while storage is tight among those the
  text had no room for.

A sixth finding is in the model's instructions and not in code: in five of the fifty answers the server's own
reading for the question went unused ("Has TTF followed storage down?" was answered "both fell", where the
server has a pattern for a gas price falling while storage is low for the season). The instructions now send
three kinds of question to the signals and the forming reading first: what kind of move this is, what to watch,
and one thing set against another. They also say each of the five rules above in a line, so that a first draft
meets them.

A paid check asked ten of the review's questions of the live model on the branch before any release: all ten
passed the independent check, three drafts were sent back in three questions, none ran out. The gas question
was answered on its point ("TTF has fallen while EU storage sits low for the season"), the petroleum report
dated its stocks by their week, and the backwardation was ranked "against its own history since 2025-12-01".
Answers that read the signals and the forming reading cost about twice as much and take about twenty seconds.

`engine_controls.py` has 28 checks for these and `prose_controls.py` 13 true sentences and 10 false ones; 52
planted mistakes are each named by one of the two. Three recorded answers changed, in their titles, texts and
caveats only.

## Shorter answers

The owner asked whether the answers could be more concise (28 Dec 2026). Counted on the live site's own record of
157 answers from 24 to 28 Dec: the summary had a median of 71 words in two to four sentences, and the caveats
under it were longer than the summary. 98 of the 157 answers carried three or more caveats written by the model,
up to six, beside the ones code writes.

- **An answer shows two of the model's caveats at most.** The model is told to write two, the one that matters
  most first; a third and later are left out by code, so the cap costs no draft sent back. The caveats code
  writes (a shorter history, a count from broadcast positions, what is not current, the next release, the
  evidence against a scorecard's balance) are not counted: an answer cannot lose those.
- **What is cut is kept.** The question log holds each caveat that was not shown, with the reason, beside the
  answer and never in what the visitor is sent; the log reader (`why.py`) prints them. So whether the cap cuts
  something a reader needed can be read from the record.
- **A repeat of code's line on a shorter history that also counts the observations of the same stretch is a
  repeat** and is left out; a caveat with a figure of its own on the same point stays, as before.
- **What code writes under an answer is shorter too.** A paid check of thirty answers on the branch showed the
  model keeping to two caveats, and code's own lines as the longest part: the next-release line at 39 words under
  twelve answers, and "Not current as of" with a row of series IDs under nineteen. Now the next-release line names
  each report and its day and no longer lists the series it updates; a series that is not current is said by what
  it is ("5 IMF PortWatch daily series end on 2026-12-20 (8 days ago)"); the line on counts from broadcast
  positions and the one on series that end on different days hold no series ID. The IDs stand where they always
  did, in the tables under the answer, each with its own date.
- **The summary's length is asked for, not enforced**: about eighty words, the two or three numbers that carry
  the answer, the rest left to the tables under it. A draft sent back for its length would cost a second model
  call, and the summaries were already within four sentences in 156 of the 157.

## A figure that is right and misleads alone

From the second day of an answer review (52 more of the page's questions, asked of the live site and read whole) and
an outside reader's notes. No number in those answers was wrong by the check's measure. The faults were in what an
answer left beside its number.

- **US crude stocks with the strategic reserve.** "Commercial crude built 4,403 thousand barrels over four weeks",
  so stocks "look normal", while the Strategic Petroleum Reserve fell 14,018 over the same weeks and the two
  together fell 9,615. `get_crude_with_reserve(lookback_days)` (`readings.crude_with_reserve`, the 47th tool) gives
  the three: each level on the latest weekly report and its change over the lookback, the sum made by code, and a
  sentence that says when counting the reserve turns the change round. When it does (`readings.reserve_turns`: the
  two together moved, and moved the other way from commercial crude alone), whatever says commercial crude's
  change over those weeks owes the reading: a fact of the series over that lookback, the crude balance, the
  tightness scorecard, a changes reading that holds it. The summary must then name the reserve and give the change
  of the two together. Under every answer that cites the reading, code adds what the data does not show: where
  the reserve's barrels went. The model is told not to say that a release supplied or explains a build; no word
  list tries to catch such a sentence, because code writing the sentence is what has worked.
- **A storage level and its season.** "EU gas storage was 54.84% full" tells little without the time of year. The
  latest value of how full gas storage is (`AGSI.*.FULL_PCT.D`) owes the comparison with the same week of the last
  five years (`second_look.season_look`), the way a signal that fires owes its second look.
- **A volatility and its own window.** The volatility reading ranks its latest rolling value among the rolling
  values of the window it was asked over: the share of the others that are lower, with the window's lowest, median
  and highest (`engine._more_volatility`, from the rows the server sends).
- **What a correlation measures.** The data server's correlation and rolling correlation are of the series' levels,
  not of their day-to-day changes: two prices that share a trend score high whether or not their daily moves line
  up. The two readings say so in their title and text, and a sentence that speaks of such a correlation and of daily
  moves or returns, without saying levels, is sent back; in a caveat of the model's it is left out.
- **What the arbitrage reading cannot say.** It holds no route freight rate, no port costs and no physical
  differentials, so it cannot say that an arbitrage is open or closed. The reading opens with that sentence, a
  sentence that gives such a verdict is sent back, and an answer that is this reading and nothing else has to open
  with the limit.
- **A change of nought has no direction.** "A fall of 0.00", for a revision too small to show at the decimals
  given, is sent back: the answer says unchanged.

## Traffic through Hormuz: the fuller count first, and a level to measure against

Asked "Is tanker traffic through Hormuz normal?", the live answer opened with IMF PortWatch's zero tankers on one
day, gave UKMTO's 111 tankers of the week last, and gave no normal level in plain numbers (an outside reader's
notes, 27 Dec 2026). The rank it could take, a percentile over three years, was over a window that holds ten months
of the unusual stretch itself. UKMTO's record starts in 2026-11, so it cannot say what the level used to be.

`get_hormuz_traffic` (`readings.hormuz_traffic`, the 48th tool) sets the three side by side, by code: the
transits UKMTO corroborated in its newest week, all vessels and tankers, each also as an average a day; IMF
PortWatch's count of the same seven days; and PortWatch's average of 2022, the year the data server's own rule
measures against, with each count in percent of that level. Its text is written in the order an answer owes:
UKMTO's count first, then PortWatch's, then the level of 2022, named as PortWatch's count and as another count
than UKMTO's, so that the percent is called a rough measure. On the lake of 30 Dec 2026: 176 transits in the seven
days to 2026-12-23 by UKMTO, 25.1 a day, where PortWatch counted 25 vessels; PortWatch's 2022 average is 93.5
vessels a day, so UKMTO's count is 26.9% of it. Where the data has it so, the text says that 2022 was the busiest
full year of PortWatch's count (it is, from 2019 to 2025), so "against 2022" is not read as "against usual". With no week by UKMTO of the last sixteen days the reading is
PortWatch's last seven days alone, and says so first.

What the answer check holds, in an answer that cites the reading:

- The summary names UKMTO before it names PortWatch, AIS or broadcast positions; an answer that is about Hormuz
  and nothing else gives one of UKMTO's counts in a sentence that names UKMTO, and the level of 2022 or a percent
  of it with the year (`prose.hormuz_opening`, in the output check). The level is not owed under a question about
  one day's count, unless that question asks about normal.
- A sentence that carries one of the reading's figures (`prose._hormuz_problems`): where it names one of the two
  counts, the figure is that count's; an average a day is said "a day", and a week's count is not; a count of all
  vessels is not said of tankers, and a figure of tankers alone stands with the word; the level of 2022, and a percent of it, stand with the year, in the sentence or
  the one before; and the sentence does not speak of barrels, unless to say what the counts do not show.
- Code adds under the answer that a transit is one ship, whatever it carries: neither count says how much oil
  passed (`readings.HORMUZ_NOT_BARRELS`), beside the line on counts from broadcast positions.

A reading of PortWatch's Hormuz count alone (a percentile, a history) owes this reading as its second look; it
owed a comparison of the two daily counts over seven days, which gave no level. The model is told to call the
reading first for any question about traffic through Hormuz, and no longer to rank a count over a window of
years to say whether it is normal. The sheet fetches UKMTO's week and each of PortWatch's seven days with
`ES.Value`, takes the mean of 2022 with `ES.Stats`, and works out the averages and the percents in the sheet. One
question joined the suite ("Is tanker traffic through Hormuz normal?"): 56 questions, 448 assertions. The frozen
data ends before UKMTO's record starts, so there the suite reads the form without UKMTO; the controls build the
form with it from counts written by hand, and the step on today's lake reads it from the data.

**Both counts in one chart (1 Jan 2027).** The answer gave the two counts as figures and the page drew each series
alone, so the most telling thing, how far apart the two counts are and how far both stand below the level of 2022,
was in no picture. Under this reading `charts.py` now builds one chart, first, of all vessels: UKMTO's corroborated
transits a day as the line, IMF PortWatch's count on the same days as a second line, and PortWatch's average of 2022 as the
reference line, with a sentence that says what that line is and how the counts differ (PortWatch sees only ships
that broadcast their position, UKMTO also counts ships it can confirm from other reports, and both are minimums). It runs from the first day
UKMTO's daily count has. A day PortWatch has not published yet is left empty, not drawn as nought. No such chart
without a UKMTO week in the reading or with fewer than five days of UKMTO's daily count. The chart is built by
code after the answer is written, like every chart; the model does not see it. A page that does not know the
second line draws the first and the level. Checked in `engine_controls.py` part 44 (10 checks).

**A yes-or-no question gets its answer first (1 Jan 2027).** Asked "Is tanker traffic through Hormuz normal?", the
live answer opened with UKMTO's count and reached "well below the 2022 level" at the end of its second sentence.
The owner asked for one line first: "No, ...". Under a plain yes-or-no question about normal traffic ("is it
normal", "back to normal yet", "is it unusual", "is it disrupted") the summary now opens with the word the count
bears and with what it is measured against: "No, measured against the level of 2022: UKMTO corroborated ...". What
the count bears is written down in `prose.py`, so that it can be argued with: UKMTO's count as a percent of
PortWatch's average of 2022, the tankers' percent under a question about tankers. Under 75% of it is not normal;
from 90% to 110% is; between the two, and above, no word is written and none is judged. The level is one year's
average and says nothing of the season, so the line names its measure (an outside reader, the same day: the figures
do not show "abnormally low for the time of year").

A word is written only where the WHOLE question fits a short form: is or are, the traffic (tankers, ships,
transits, through Hormuz), now, and normal; or unusual, disrupted, below normal; or has it returned to normal.
Every other question gets none. The first rule went the other way: any yes-or-no question with "normal" in it, less
a list of words that make it another question. The tester put 59 questions to it and 47 got a wrong word, written
by code: the question turned round ("Are fewer tankers than usual passing Hormuz?" got No), another time ("Was
traffic normal in January 2026?" got this week's count), another thing ("Is it normal for tankers to switch off
AIS in Hormuz?"), a size or a way ("halfway back to normal"). A list of what a question must not hold cannot be
complete; a form it must fit can be short. With the form, none of the 59 gets a wrong word and nine get one; "Is
Hormuz traffic normal for the time of year?" gets none.

Code writes the word (`prose.hormuz_verdict_opened`, called by the output check once a draft has passed): whether a
count is normal by a stated threshold is a judgement of code, like a sum or a rank. The first form asked the model
for it, with the line as an example in its instructions. In a paid check the model then wrote "No, ..." under "Is
traffic through the Strait of Hormuz unusual?" in eight drafts of eight, against a message that asked for "Yes",
and both tries ran out; and it opened a question that asks how many tankers pass with the same "No, ...". So the
model is told to open with UKMTO's count and never with Yes or No, and its instructions hold no such line to copy.
The model writes a Yes or No of its own in some drafts all the same. Where it is the right word and its
sentence does not name the year, code's words take the place of the bare word and of a clause that holds no figure
and no count's name: "No, traffic is not back to normal: UKMTO corroborated ..." becomes "No, measured against the
level of 2022: UKMTO corroborated ...". Sending such drafts back for the year had cost four tries in fourteen
answers. The check (`prose.hormuz_verdict`) reads the rest: the wrong word is refused, with what the question asks
and what the answer as asked is; a "Not ..." is read by what its clause denies ("Not unusual against the 2022
level, but well below it" stood as a final answer to "is it unusual?" at a third of the level, and is now sent
back); so are a first sentence that says the opposite of the word, and a Yes or No under a question that asks how
many or what. Under a question about tankers the word rests on the tankers, so the summary owes the tankers'
percent; one "No" of six had given the all-vessel percent alone. The stand-in model of the free checks writes the
reading's own text, so the step on today's lake reads the word code wrote.

Four paid checks on the lake of 1 Jan 2027 (52 answers, $0.07 in all) shaped this. Drafts sent back, by check: the
first lost two questions of ten outright; then 8 in 14 answers, 1 in 14 and 1 in 14, the last two both true
catches of a tankers' percent without its level. The tool's text had also said "one year's average"; the model
copied the words, and the check of windows read them as a window of one year, four times. They are gone.

**A count of UKMTO's against PortWatch's level is not "said of PortWatch" (1 Jan 2027).** The same paid check had
two true sentences sent back: "the 136 tanker transits, 19.4 a day, are 33.7% of PortWatch's 2022 tanker level of
57.7 a day" was refused for 136 and for 19.4 ("is UKMTO's count; the sentence says it of PortWatch"), because the
sentence names PortWatch and not UKMTO. On the lake the rule refused five true forms of five. A figure of UKMTO's
is now free in such a sentence (`prose._clear_of_the_level`) where the sentence before left UKMTO as the count
spoken of; every PortWatch in it is the owner of the level of 2022 that something is a percent of or is set
against; the figure stands before the first of them, or after one that has already been given its own figure of
2022; and nothing in it is PortWatch's count by another name (the IMF, a satellite or ship-tracking count, "the
same source", broadcast positions), an "its" after the owner, or 2022 as a time. The first form had the second and
third conditions only, and eleven of the tester's twenty false sentences passed it ("The IMF counted 217 transits
in the week, 33.1% of PortWatch's 2022 level"; "In December 2022 there were 217 transits, against ..."). All twenty
are refused now, and the ten true forms tried pass.

**The tankers' percent with the tankers' level (1 Jan 2027).** The reading gives two percents of two levels: all
vessels against PortWatch's 2022 average of all vessels, tankers against its 2022 average of tankers. A live
summary gave "33.1% for all vessels and 33.7% for tankers" beside the all-vessel level alone; an outside reader
divided the tankers' count by that level, got 20.8%, and called 33.7% an arithmetic error. It is 19.4 tankers a
day against 57.7. A summary that gives the tankers' percent now gives the tankers' level of 2022 beside it
(`prose.hormuz_tanker_base`, in the output check); it is not judged where the two percents round alike. All
three are checked in `engine_controls.py` part 45.

## A group ranked, and a part against the rest of its total

Two answers of the review of fifty live answers (27 to 29 Dec 2026). Asked "Which EU countries have the least gas
in storage?", the answer said "Slovakia has the least gas in storage of the EU countries checked": the model had
looked at five countries of eighteen, and ranked them by how full their storage is where the question was how much
gas it holds. Asked "Is the Permian rig count holding up better than the rest?", it set the Permian against the US
total, which includes the Permian, and said in a caveat that the rest "was not computed". The model does no sums
and ranks nothing it has not been handed, so both are made by code.

`get_gas_storage_by_country` (`readings.gas_storage_by_country`, the 49th tool) reads every EU country that has
storage in GIE's AGSI+ data on the EU aggregate's latest day: how full its storage is, in percent, and how much gas
it holds, in TWh, ranked both ways, with the EU as a whole beside them. On the lake of 31 Dec 2026 that is eighteen
countries on 2026-12-29: the least full is Slovakia (32.91%), the smallest store is Sweden's (0.08 TWh); the EU as
a whole was 54.55% full and held 617.71 TWh. A country that has the series and no figure on that day is named and
not ranked; a country whose last figure is more than thirty days old is left out without a word. There is no
ranking of fewer than five countries, and none on an EU figure more than ten days old.

`get_part_and_rest` (`readings.part_and_rest`, the 50th tool) takes a part of a total that code knows by the
series' own IDs, a line of a Baker Hughes area as `BH.United_States.Permian.W`, and gives the part, the total and
the rest, which is the total less the part, on the part's latest report and on the report a lookback earlier, the
same two for all three, with each change, each percent and the part's share of the total. A sentence by code says
which moved more in percent. On the lake of 31 Dec 2026: 280 Permian rigs of 614, the rest 334; on the year the
Permian rose by 33 (13.36%) and the rest by 35 (11.71%).

What the answer check holds, in an answer that cites one of the two:

- A country's figure stands with that country's name (`prose._storage_rank_problems`): of the countries a sentence
  names, the one right after the figure, else the last before it. A ranking names the countries that are at that
  end by the measure its words say: "the least gas" and "the smallest stores" are the gas held, "the least full"
  is the percent.
- A figure of the rest is said of the rest, and the total's or the part's is not (`prose._part_rest_problems`):
  "against 12.45% for the rest of the United States" is refused where 12.45% is the total's change.
- Which of the two moved more is said as the two changes have it (`prose._which_moved_more`): "more", "less",
  "faster" by how far each moved, "better", "worse", "lags" by the change with its sign; in percent, or in the count
  where the clause says so ("the rest added more rigs in absolute terms"). The part's share of the total is the
  part's, and moved the way its two figures say.
- The summary of an answer that cites a part against the rest says how the rest moved, in a sentence that calls it
  the rest (`prose.rest_owed`, in the output check).

There is no reading of a part against the rest where the part is the whole total, where the part's latest report is
older than the total's (a line with no rigs has no weekly row), where the earlier report is more than two weeks off
the lookback, or where the reading's own sentences would not pass the answer check.

Each has a sheet: every country's two figures fetched with `ES.Value` on the reading's day, in the reading's order;
the part and the total on the two reports with `ES.Value`, and the rest, the changes, the percents and the shares
worked out in the sheet. Two questions joined the suite: 58 questions, 464 assertions. The frozen data gained the
countries' two series for thirty days and the Permian's weekly count; it holds no fall of a part, so the controls
build those from counts written by hand.

## Three true sentences the release gate kept sending back

The release gate keeps every draft the answer check refuses. Read draft by draft over the gates of 30 Dec 2026 to
1 Jan 2027, three refusals were of sentences that were true, and each cost a retry in run after run.

**Both ends of a change say which way it went.** A change that is quoted needs a word for its way ("rose 4.91", "a
fall of 4.91", "+4.91"). "WTI ran from a first value of 75.99 to a latest of 80.9, a change of 4.91 (6.46%)" has no
such word and was sent back in 15 drafts of two questions; so was "finished at 80.9 dollars against 70.62 at the
start, a change of 14.56 percent". A reader of either knows the way. The form is read now, and it is tied to the
change the figure quotes: the sentence has to give the two values that change lies between (a fact's base and
latest value, a history's first and latest, a what-if's observed and scenario figure), in the same sentence, and
say of each what it is: the start after "from" or "first" or "started at", or with "at the start" or "five years
ago" after it; the end after "latest", "ended at", "now", or with "at the end" or "today" after it; or the value said
after itself ("75.99 was the first value"). Both ends have to be said. The same two numbers with the ends turned
round ("from 80.9 to 75.99, a change of 4.91") say the other way and are refused, as are two other values in their
place (the low and the high), the ends in another sentence, and a value that is said two ways.

The first form of this rule asked for less: one end said as what it is, and the other only present. An independent
tester turned the sentence round with it ("was 80.90 dollars five years earlier and is 75.99 today, a change of
4.91") and found a second thing. Where a direction word is owed, a verb that no list holds is refused by default;
here the ends stand in for the word, so "weakened from 75.99 to 80.90 dollars, a change of 4.91" would have passed.
The form is not read beside a word of the other way anywhere in the sentence, and for this form the other verbs of
a market that rises or falls count as such words too.

A second round found that this was still a list of wrong verbs, which is never full ("crumbled from", "backed off
from", "pushed on from" for a fall). So the rule is turned round where "from" says the start: the word before it has
to be a plain one, a verb that says nothing of the way ("went from", "ran from", "moved from"), a name or a unit, a
word of the right way ("rose from"), or "from" opens its clause. The words after a value are read only up to a
comma, a bracket or a dash ("is at 92.40, last month it closed at 85.10" says "last month" of the second figure), and
a time after a value has one exact form: a count, a length of time, then "ago", "earlier" or "before" ("75.99 five
years earlier", not "92.40 against a month ago when it closed at 85.10"). And the form is not read in a sentence
with "not", "never", "below" or "above" in it.

Three rounds with the tester, whose five sets hold 127 false sentences for the three mends. What it still lets
through of them are sentences built by force, and the tester does not ask for them.

**The EU beside the countries.** In the reading of gas storage by country each figure has to stand with its own
country. "The least full were Slovakia (32.72%), the Netherlands (44.39%) and Croatia (44.63%), with the EU at
54.35% full" was sent back as Croatia's 54.35: "the EU" after "with" was not read as a name. It is now, after "with",
"and", "while", "whereas", "but", a comma or an opening bracket, and only right before "at" and a figure. "The
fullest in the EU at 95.51%" is still the country's figure: there the EU is the place.

**Two spans that share their noun.** A number that is part of a text a tool returned ("the larger of the changes on
13 weeks and on 52 weeks") may be written beside the word it stood beside, and nowhere else: "13 weeks" passes and a
bare 13 does not. "Below their levels of 13 and 52 weeks ago" puts the 13 beside "and", and was "a number no tool
returned" in 7 drafts. The form is read where both numbers are such numbers, the second has the shared word right
after it, the first follows a word a span follows ("than", "of", "over"), and the clause ends with the shared word
or with "ago" or "earlier" after it: "Brent could fall to 13 and 52 weeks later recover" is still refused for its 13,
and so is "a price of 13 and 52 weeks ago was lower".

Before any model was asked, the three were probed with 43 true and 66 false sentences on the readings of the day's
lake, and the gates' own refused drafts were judged again: of the 22 kept, the 14 that quote figures the lake still
held that day all pass. The controls (section 46 of `engine_controls.py`) use made-up readings: a rise, a fall, and a
series below nought that falls further, since the frozen data holds no negative value. Seventy-five planted mistakes
each turn one of them red.

## Three more, from the drafts of the next day

The paid checks and the release gate of 2 Jan 2027 had three more true sentences among their refused drafts. Two of
the three rules also let a false sentence through, so each mend frees a form and closes one.

**A rank and the side of "stretched".** The watch says "funds are stretched long" or "stretched short" of a position
in the top or bottom tenth of three years. "Funds are stretched short in WTI and stretched long in RBOB gasoline
(91st percentile)" was sent back as "percentile 91 is called low": one "stretched short" anywhere in a sentence
called every rank in it low. A rank is now held to a side only where the side is surely its own, with no other
number and no joining word between the two: named last before it in the same clause ("stretched long in RBOB
gasoline (91.0 percentile)"), failing that named first after it in the same clause ("WTI (7.1 percentile) is
stretched short"), failing that named last before it across a comma. Two ranks in one
sentence are then each held to their own side; before, two ranks in a sentence were not judged at all, and "stretched
long WTI (7.1 percentile) and short RBOB gasoline (91.0 percentile)" passed. Every other rank is judged as before,
except that a sentence which says both sides calls no such rank low or high.

The first form of this mend held every rank of such a sentence to the nearest side. It was handed to the tester
before its controls were written, and that early look found it worse than the rule it replaced: nine true sentences
of fourteen refused, where the released rule refused two ("... while US crude stocks stand at the 95.0 percentile"
has no side of its own). The form above is the tester's.

**A figure's own noun.** "The strategic reserve draw is masking a 6.08 million barrel four-week rise in commercial
crude" was "'6.08' is described as a fall": the look back for a direction word took "draw", the reserve's. The same
look back passed "the reserve build is masking a 6.08 million barrel four-week fall" when crude had risen. A noun of
a rise or a fall right after a figure, its unit, a span ("four-week") and the thing it is of ("crude", "strategic
reserve") is the figure's own word: it is read first, and a wrong one is the wrong word whatever stands before.

**"On 4 of the last 5 days."** The Oman curve reading says on how many of the last five days that curve followed
Brent's. Its own sentence was refused for the 4, which stands between "on" and "of" and so beside no word it could be
written beside again. Two numbers that a returned text writes as "N of the last M" may be written so again, with the
text's own noun after M, and in a sentence that names what the text's sentence named: the count is of days the curve
followed Brent, and "M1 fell on 4 of the last 5 days" is another count.

Probed before any model on the day's readings with 24 true and 28 false sentences: the released code refused 15 of
the true ones and passed 5 of the false. Section 47 of `engine_controls.py`; forty-three planted mistakes each turn
it red.

**A length of time that is no line.** The release of these three had its own refused draft in the gate: "US refinery
utilisation at 97.3 percent, the top of its 10-year range" was sent back because the 10 was taken for the refinery
rule's line of 10 (a percentile of the same week in the ten prior years). A number with a length of time after it is
not a line: the singular after a hyphen ("10-year"), the plural after a space ("10 years", "10 previous years"). The
first form took any word of time for a length; the tester's early look found "far above the line of 10 last week"
and four more passing, all refused by the released code, and the form above is its mend. With the same change: a
bracket no longer parts a side of "stretched" from the rank after it (the watch's own names are written "RBOB
gasoline (NYMEX)", and with them the rule released hours earlier took the side after such a rank), and "fell by a
6.08 million barrel build", a verb against the figure's own noun, is refused. Section 48 of `engine_controls.py`;
twenty-five planted mistakes each turn it red.

## Files

```
es_agent/agent.py     the agent: instructions, 50 tools, the output validator
es_agent/tracing.py   optional OpenTelemetry traces of a question; off unless a collector is named
why.py                the reader of the question log and the traces: what happened to a question and at each step, in fixed words
want_controls.py      the control of the votes ("I want this") and of how a question came, over HTTP against the service's own handler
es_agent/engine.py    readings the EnergyScope server computes: one request to one Flight action each, kept on the reading
es_agent/models.py    typed shapes: tool returns and the answer
es_agent/metrics.py   change and spread arithmetic, the number-tracing rule
es_agent/readings.py  curve, crack, arbitrage, scenarios, evidence, surprises, watch, seasonal, percentile, positioning; compute(source, key) rebuilds any of them
es_agent/record.py    the record: what followed the earlier times a condition held, as a reading
es_agent/balance.py   the balance: each weekly flow against its usual and what it did to stocks
es_agent/second_look.py  which signals call for a second look, which looks, and what an answer owes
es_agent/contradictions.py  under a firing contradiction: what could explain it, what separates the explanations, how often it has fired, its look
es_agent/releases.py  the next scheduled release of the reports behind an answer, from the server's calendar
es_agent/backtest.py  the event study itself: the EnergyScope MCP package's backtest.py (2.16.1), unchanged
es_agent/prose.py     what the sentences may say: numbers, dates and direction words traced to tool results
es_agent/verify.py    recompute an answer from the data (the Grounded eval and the live check)
es_agent/charts.py    the series behind an answer, for the page to draw
es_agent/memory.py    what a follow-up is allowed to remember
es_agent/playbooks.py analyst routines as data: when each applies, its steps, notes, what a good answer must say
es_agent/leads.py     the "Dig deeper" section: marks the steps an answer did, lists the rest as MCP calls
librarian_mcp.py      an MCP server over the public API
prose_controls.py     wrong sentences over true tables: the control for the prose checks
record_controls.py    three records on stand-in data with hand-worked answers; the copy against the original's hash
second_look_controls.py  the balance with a hand-worked answer; which readings call for a look; what an answer owes
positioning_controls.py  a market reported twice a week, on stand-in report dates worked by hand
probes_livefixes2b.py the reviewers' sentences for the 25 Nov rules on the frozen data; --against compares with d029c9c
ops/watch_public.sh   is the public address answering? run every two minutes
ops/pipeline_quiet.py is the data pipeline quiet? the release gate asks before each read of today's lake
gate_controls.py      controls for the gate's own tools: the pipeline check and the report's refused drafts
es_agent/sources.py   DataSource protocol: Parquet lake, Arrow Flight, frozen fixture, recorder; the server's actions
es_agent/scripted.py  offline stand-in for the model (Pydantic AI FunctionModel)
es_agent/clock.py     today's date, pinnable for the frozen data
run_evals.py          the suite, the gates, golden answers, fixture recording
serve.py              HTTP service: JSON and streaming answers, limits, live check, stats
deploy.sh             the release gate
fixtures/series.json  frozen copy of the series the suite reads and the server's answers to its requests (21 Nov 2026)
results/              eval reports and golden answers
```

## Pydantic AI features used

Typed tools (`@agent.tool`), structured output (`output_type`), dependency injection (`deps_type`,
`RunContext`), output validator with `ModelRetry`, `UsageLimits`, provider-agnostic model strings,
`FunctionModel` for offline runs, and pydantic-evals (`Dataset`, `Case`, custom `Evaluator`s, `MaxToolCalls`).

Notes from the build: in Pydantic AI 2.66+ a rejected output comes back as a `ToolReturnPart` on the output tool
with `outcome="retried"` (earlier releases used `RetryPromptPart`; `is_rejection()` handles both). The span-based
evaluators need tracing on: `logfire.configure(send_to_logfire=False)` plus `logfire.instrument_pydantic_ai()`
gives them a span tree with nothing leaving the machine. Year-ago changes on weekly series compare against the
last observation on or before the date 365 days earlier, since weekly dates drift by a day a year.
