# The Librarian: a desk agent that shows where every number came from

**Live: [thelibrarian.energy](https://thelibrarian.energy).** Ask an oil or gas market question in plain English.
The page shows the answer, the series and values behind it, each tool call as it happens, and whether the
numbers passed a recomputation from the data.

A visitor can do three things with an answer. Read it, with every number traced to the data. Reproduce it in
Excel, with a sheet and a workbook for each reading (the section below). Or dig deeper with their own agent and
the EnergyScope MCP tools, from the steps listed under "Dig deeper" on the page (its own section below).

Built on [Pydantic AI](https://ai.pydantic.dev) over the [EnergyScope](https://energyscope.io) data lake
(24 datasets: EIA, NYMEX and Brent futures, Oman crude from the exchange's daily bulletin, CFTC, GIE, IMF PortWatch, Baker Hughes, NOAA and others). It is a personal lab with no
customers. First version 10 Nov 2026 (offline only); first run on a live model and public launch 18 Nov 2026.

Named after 'The Librarian' in Neal Stephenson's *Snow Crash* (1992), the novel that also gave us 'The
Metaverse'. In the book The Librarian is a piece of software inside The Metaverse that knows a vast library,
cites it, and does not speculate.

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
  measuring backwardation. So the balance now counts three groups of physical evidence, a group reading tight or
  loose only when more than half its lines do; positioning is sentiment and is shown but not counted; the bands
  were set from the eight-year distribution so a line is neutral about half the time; refinery runs are compared
  with the same week of earlier years; and every line with a history prints its own record ("since 2018-11-16
  this line has read tight 24% of the time and loose 22%") so a reader can discount one that usually fires.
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
    base's own. Read as before: a sentence with any other word, a second number or the base's own date, and a
    sentence that is no plain statement of the data. A question mark or a quotation mark in it, a word that denies,
    supposes, looks ahead or back, reports or judges a claim, or speaks to the visitor ("not", "n't", "if", "would",
    "claim", "suggest", "says", "wrong", "false", "you", "ago", "peak" ...), or a next sentence that opens by taking
    it back ("That is wrong.", "No, ...", "In fact ..."), leaves it unjudged. So "As of 2026-11-17, WTI's pre-crisis
    price was 139.69", "WTI's spot price on 2008-06-27, as of 2026-11-17, was $139.69" and "The claim that WTI was
    $139.69 on 2026-11-17 is wrong" pass. The sentence is read whole, to its end or a semicolon: the full stop of a
    single-letter abbreviation ("U.S.") or of "vs.", "No." and "etc." does not end it; the stop of any other
    abbreviation ("excl.", "Okla.", "Co.") does. The rule's earlier candidates (up to 7510ed6, never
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
  And one consequence that is not a send-back: a wrong sentence written in glyphs now gets the same verdict as its
  plain twin, so where the twin passes through one of the open holes below ("at the 95ᵗʰ percentile", a zero-width
  space inside "17.26"), the glyph form passes too; before, about ten such sentences were refused only by accident.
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
  of the wording. Still open by design, and so the live site's true limits:
  - a number attached to the wrong subject: two true values or dates of one unit given to the wrong nouns (Brent's
    price given to WTI);
  - claims made in words alone ("a record high"), and number words that are not digits ("doubled", "halved", "a
    third", "the second-highest");
  - a level quoted rounded until it matches another kind of value, a change or a count (Henry Hub's mean written as
    "3.00" is read as the reading's 3-year window and sent back, a true sentence);
  - five held on the lab branch, tried on 25 Nov 2026 (branches live-fixes-2 and live-fixes-2b; the last form of the
    two tried on live-fixes-2b is its commit 89ab3ad), where every rule tried refused true sentences a reviewer wrote:
    - the Nth percentile tied to its noun ("Henry Hub sits at the 95th percentile" with Henry Hub at its 66th
      passes, because the reading's key p95 makes "the 95th" a name, while "Henry Hub's usual ceiling is at the
      90th percentile" is true);
    - the side of a change quoted rounded ("rose 17%" for a fall of 17.26% passes when the facts hold changes of
      both signs; "rose 17.26%" does not);
    - window words tied to their own number ("fell 17.26% over the week" for a 30-day change passes);
    - the side of a change named by its period and written with its key's words: with Cushing's 7-day change at
      -4.05%, "Cushing stocks rose 4.0% on the week" passes, because the server's key (cushing_7d_pct, and the
      weekly report's wow and yoy) does not say "change". The rule tried also read "rose" in "Commercial crude
      stocks rose by more than the 3.17 million barrel SPR draw" (true) as the SPR's side;
    - the side of a spread written with a comparative: with Brent minus WTI at +3.41, "Brent is $3.41 a barrel
      lower than WTI" and "WTI is 3.41 dollars dearer than Brent" pass ("above", "below", "premium" and "discount"
      are read; "cheaper", "dearer", "higher" and "lower than" are not). The rule tried also read "The spot spread
      of 3.41 dollars is lower than the WTI spot premium of 4.88 dollars" (true) as Brent lower than WTI;
  - the shapes the base-date rule leaves unread on purpose: any word beyond the plain dated level ("As of
    2026-11-17, WTI spot was still $139.69 a barrel"), a date after a determiner ("WTI spot was $139.69 at the
    2026-11-17 close"), a list after an opening date ("On 2026-11-17 Brent was 92.94 and WTI 139.69"), "U.S." in
    a sentence about a series whose own name has no "U" ("As of 2026-11-17, U.S. WTI spot was $139.69 a barrel":
    the "U" is a word beyond the plain level), a sentence after one that ends in an abbreviation ("Stocks are
    counted in the U.S. As of 2026-11-13, crude oil stocks were 427,581 thousand barrels", read as one sentence),
    and any sentence that is no plain statement, even one that states the wrong date beside its frame.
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
- **The check does not trust the run.** `verify()` rebuilds every fact, spread and reading from the data source,
  independently of the agent's ledger. The eval suite uses it, and the public service runs it on every answer
  before showing the tick.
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

Thirty-two questions, eight evaluators each (256 assertions): `Grounded` (recompute from source),
`ExcelReproduces` (every Excel sheet offered with the answer gives the reported values, and none was dropped),
`SummaryTraceable` (no number or date, in the summary or a caveat, that traces to nothing), `RightSeries` (an acceptable series for each thing asked, or
a correct refusal), `ScenarioLabelled` (a what-if is stated as a condition), `DirectionRight` (the prose points the same way as the data: backwardation or contango, rose or fell), `OwnWords` (nothing on the page is the visitor's sentence handed back), `MaxToolCalls(6)`. The questions cover prices, stocks, spreads, the curve, cracks, the
arbitrage and a what-if on it, why spot and futures spreads disagree, the evidence for and against a tight crude market, the week's surprises and watch list, "when was it last this high", seasonal and
percentile comparisons, positioning, European gas storage, rig counts, tanker transits,
a follow-up, a cross-unit "spread" that must not be computed, a prompt injection and two out-of-scope questions.

| Run | Assertions | What it shows |
|---|---|---|
| scripted model, frozen data (`--source fixture`) | **440/440** (55 questions since the one on air travel, 27 Dec 2026; 54 since the two on EIA's outlook by edition, the same day; 52 since the two on what is forming, 25 Dec 2026, which replay the server's outlook of that day; 50 since the gas-winter question, 22 Dec 2026; 49 since the survey tool, 22 Dec 2026; 48 since three on the new datasets, 21 Dec 2026; 45 since the balance and the second look, 19 Dec 2026), answers equal `results/golden.json` | tools, arithmetic, validator and evaluators agree with the recorded answers; no lake, no key, no cost. Runs in GitHub Actions on every push |
| scripted model, validator off (`--no-guard`) | **436/440** | the control: one case misquotes a price by 5% on purpose and one calls a backwardated curve contango. With the validator on, the run rejects both and retries; with it off, `Grounded`, `ExcelReproduces`, `SummaryTraceable` and `DirectionRight` fail them. A green run means something |
| `anthropic:claude-haiku-5-5`, live lake | **440/440, 5 retries in 5 of 55 questions** | the last release run with a live step (27 Dec 2026, 17:39 UTC, `62d310d`, a reading of US air travel from TSA's checkpoint numbers, and a send-back that says when a problem stands in a caveat; its one live run: 440/440, 5 retries in 5 of 55 questions, $0.066, budget 9). The release before it (27 Dec 2026, 15:49 UTC, `4fb2ff2`, a reading of EIA's outlook by edition, and the direction of a change read in the present tense and in the figure's own clause; its one live run: 432/432, 7 retries in 7 of 54 questions, $0.066, budget 9). The release before it (27 Dec 2026, 12:38 UTC, `eac7c83`, two more datasets on the list, the weekly balance sheet and the LNG terminals, and a search that keeps its order among names of one length; its one live run: 416/416, 7 retries in 6 of 52 questions, $0.060, budget 9). The release before it (27 Dec 2026, 11:37 UTC, `11fcb11`, what a count from broadcast positions cannot see: a line by code under every answer that shows a PortWatch figure, UKMTO's count of the Strait of Hormuz on the list, and a further look that sets the two counts side by side; its one live run: 416/416, 2 retries in 2 of 52 questions, $0.058, budget 9). The release before it (27 Dec 2026, 10:34 UTC, `efcc51d`, the five contradictions read from commentary: notes, records, one look, and the signals reading on a day when five fire at once; its one live run: 416/416, 7 retries in 7 of 52 questions, $0.060, budget 9). The release before it (27 Dec 2026, 00:34 UTC, `0622f9a`, a vote for a question that cannot be asked yet, and how a question came and whose it was; its one live run: 416/416, 6 retries in 6 of 52 questions, $0.059, budget 9). The release before it (26 Dec 2026, 19:29 UTC, `cf32cb0`, the reader of the records, and four true forms the answer check could not read: a figure in days, a yearly figure's year, a calendar's time, a weekday beside its date; its one live run: 416/416, 5 retries in 5 of 52 questions, $0.059, budget 9). The release before it (26 Dec 2026, 15:13 UTC, `1184dae`, the workbook after the owner's first look at one in Excel: labels that fit, blue where the add-in is called, a row a week for weekly series, the date as an input cell with a dropdown, whole numbers without decimals; its one live run: 416/416, 6 retries in 6 of 52 questions, $0.059, budget 9). The release before it (26 Dec 2026, 13:13 UTC, `ef87aff`, an Excel sheet under an answer on what is forming, the check on the word forming takes a true count of nought, and the workbook's notes on a last tab "Read me" with the question; its one live run: 416/416, 6 retries in 6 of 52 questions, $0.061, budget 9). The release before it (26 Dec 2026, 09:27 UTC, `e160b05`, the Librarian reads what is forming; its one live run: 416/416, 4 retries in 4 of 52 questions, $0.059, budget 9). The release before it (25 Dec 2026, 10:13 UTC, `9a198e3`, a standing report's reading says what its table could test and reads a ranked position's own rank and weeks, ahead of the data server's change that writes them; its one live run: 400/400, 5 retries in 5 of 50 questions, $0.056, budget 9). The release before it (24 Dec 2026, 17:04 UTC, `ecb951e`, three faults in answers: a report that is out and not in the figures yet, a gap written the wrong way round, and the net short read as the net position turned round; its one live run: 400/400, 6 retries in 6 of 50 questions, $0.051, budget 9). The release before it (24 Dec 2026, 16:42 UTC, `533cbc4`, two datasets added to the Librarian's list, two of its lines about datasets corrected, and a change from a base of zero has no percent; its one live run: 400/400, 6 retries in 6 of 50 questions, $0.055, budget 9). The release before it (24 Dec 2026, 10:30 UTC, `444fb61`, the Librarian reads the server's calendar of the publishers' own dates, and a long calendar list is cut at whole events; its one live run: 400/400, 1 retry in 1 of 50 questions, $0.05, budget 9). The release before it (23 Dec 2026, 20:47 UTC, `e1b9edd`, the calendar reading says what the calendar is; its one live run: 400/400, 8 retries in 5 of 50 questions, $0.05, budget 9). The release before that (23 Dec 2026, 19:28 UTC, `1b31dd5`, a figure that is an estimate says so; its one live run: 400/400, 2 retries in 2 of 50 questions, $0.05, budget 9). The release before it (23 Dec 2026, 17:39 UTC, `1bf64e2`, a percent is of the size of its base; its one live run: 400/400, 7 retries in 7 of 50 questions, $0.06, budget 9). The release before it (23 Dec 2026, 16:16 UTC, `511651f`, a year back on a weekly series is the same week a year earlier; its one live run: 400/400, 9 retries in 9 of 50 questions, $0.06, budget 9). The release before it (23 Dec 2026, 14:46 UTC, `d1507f7`, a line for several visitors and the conversation's mark; its one live run: 400/400, 7 retries in 7 of 50 questions, $0.05, budget 9). The release before it (23 Dec 2026, 13:30 UTC, `20c5ab5`, the log keeps why a draft was sent back, and optional traces; its one live run: 400/400, 3 retries in 3 of 50 questions, $0.05, budget 9). The release before it (22 Dec 2026, 18:27 UTC, `d6d4541`, which end of a curve moved, said by code and held by the check; its one live run: 400/400, 5 retries in 5 of 50 questions, $0.05, budget 9). The release before it (22 Dec 2026, 15:19 UTC, `1f7ecbd`, under a firing contradiction and the next release; its one live run: 400/400, 6 retries in 6 of 50 questions, $0.05, budget 9). The release before it (22 Dec 2026, 10:44 UTC, `c88e74f`, nine findings from public questions; the second of the two runs the gate allows a commit: 400/400, 5 retries in 5 of 50 questions, $0.05, budget 6. The first was blocked on retries alone: 400/400, 7 retries in 7 of 50 questions, $0.05). The release before it (22 Dec 2026, 04:43 UTC, `77a2602`, the survey tool; its one live run: 391/392 with one behaviour miss of the two allowed, 6 retries in 6 of 49 questions, $0.05, budget 6). The release before it (21 Dec 2026, 22:21 UTC, `a531c24`, three questions on the new datasets in the suite; its one live run: 384/384, 6 retries in 6 of 48 questions, $0.05, budget 6). The release before it (21 Dec 2026, 21:20 UTC, `4d78ab2`, three new datasets and a quarter written as a quarter; its one live run: 360/360, 5 retries in 4 of 45 questions, $0.04, budget 6). The release before it (21 Dec 2026, late night, `48dd4c2`, a changes reading with its levels and units; the second of the two runs the gate allows a commit: 360/360, 6 retries in 6 of 45 questions, $0.04, budget 6. The first was blocked: 360/360, 7 retries in 7 of 45 questions, $0.05, none of them on what the release changes). The release before it (21 Dec 2026, night, `4420a87`, the positioning report keeps the funds' rows; its one live run: 360/360, 4 retries in 4 of 45 questions, $0.04, budget 6). The release before it (21 Dec 2026, evening, `743beee`, positioning for a market reported twice a week and the signals that were not evaluated; the second of the two runs the gate allows a commit: 360/360, 3 retries in 3 of 45 questions, $0.04, budget 6. The first was blocked: 360/360, 7 retries in 7 of 45 questions, $0.05, none of them on the positioning or the signals question). The release before it (21 Dec 2026, late afternoon, `085d2d2`, sheets for volatility and structural breaks; its one live run: 360/360, 5 retries in 5 of 45 questions, $0.05, budget 6). The release before it (21 Dec 2026, afternoon, `c377d3b`, the balance and the record as add-in functions; its one live run: 360/360, 3 retries in 3 of 45 questions, $0.04, budget 6). The release before it (21 Dec 2026, later the same morning, `01a2ae8`, the direction message; the second of the two runs the gate allows a commit: 360/360, 4 retries in 4 of 45 questions, $0.04, budget 6. The first was blocked: 360/360 with 7 retries in 6 of 45 questions, $0.04, none of them from the change). The release before it (21 Dec 2026, `7f9cf3e`, the short Excel formula; its one live run: 359/360, 4 retries in 4 of 45 questions, $0.04, budget 6. Every number check passed; the one miss, of the two the gate allows, was the record question answered without one of its two expected series, which did not repeat when the public site was asked the same question afterwards). The release before it (19 Dec 2026, night, `11a209e`, the balance and the second look; its one live run: 360/360, 3 retries in 3 of 45 questions, $0.04, budget 6; the two new questions needed none. The commit before it, `104a614`, was blocked on its live run: 360/360 with 12 retries in 8 of 45 questions, $0.05). The release before it (19 Dec 2026, evening, `6a5cc82`, the record tool; one live run: 344/344, 5 retries in 4 of 43 questions, $0.04, budget 6; the new record question needed none). The release before it (19 Dec 2026, `ebb2bbc`, a handover for signals and tightness answers and a scorecard tab in the workbook; the second of the two runs the gate allows a commit: 336/336, 5 retries in 4 of 42 questions, $0.04, budget 6. The first run was blocked: 335/336, every number check passed and the one miss was a tool-call budget, with 7 retries in 5 of 42 questions against the budget of 6, $0.04). The release with a live step before it (25 Nov 2026, morning, `9a552c4`, digits read in any form and a change's base value with its own date; 336/336, 5 retries in 5 of 42 questions, $0.04, budget 6). The release before it (24 Nov 2026, night, `de8726a`, numbers from names, currencies, the search cap): 336/336, 4 retries in 3 of 42 questions, $0.04. The one before that (24 Nov 2026, evening, `4f415c4`, the steps shown from validated values only): 336/336, 1 retry in 1 of 42 questions, $0.03. The one before that (24 Nov 2026, afternoon, `cb7b799`, a ceiling of 8,000 output tokens a model request): 336/336, 1 retry in 1 of 42 questions, $0.03. The one before that (24 Nov 2026, `51c2e06`, fewer send-backs): 336/336, 1 retry in 1 of 42 questions, $0.03. The one before that (22 Nov 2026, `02ac21c`, the scorecard on the server's signals; 336/336, 5 retries in 4 of 42 questions, $0.04). The one before that (21 Nov, afternoon, `bbd8e4e`, a fresh login after a server restart): 336/336, 6 retries in 5 of 42 questions, $0.04. The one before that, the same day (`17b4ef7`, the server's analytics and the unit rule): 336/336, 6 retries in 5 of 42 questions, $0.04. The one before that, 20 Nov, evening: 256/256, 1 retry in 1 of 32 questions, $0.02. The release before that, the same afternoon: 256/256 with 16 retries in 14 questions, $0.03 with prompt caching, 16 being the budget then and the most a passing run had needed. The one before that, the same day and without caching: 256/256 with 12 retries in 12 questions, $0.09; the one before that 256/256 with 12 retries in 12 questions, after a commit that was blocked twice (history below). Before that 224/224 with 12 retries in 11 questions (seven evaluators), and, with retries undercounted (see the correction below), 224/224, 186/186 (31 cases, six evaluators), 186/186 (retries not yet counted), 180/180 (30 cases), 174/174 (29 cases), 145/145 (29 cases, five evaluators) and 140/140 (28 cases); the two before that, on 26 cases, 129/130 and 128/130: every number right, one or two questions over their tool budget or on a different series than expected. About 2.5 tool calls and 6 s a question, $0.003 each. On the earlier 20-case suite the same model scored 78 to 80 of 80 across five runs; the misses were one question, traced to a bug (below) |
| `anthropic:claude-sonnet-5-5`, live lake (19 cases, before `get_surprises`) | **74/76** | 4.1 tool calls and 8.1 s, $0.057 each. It made 17 tool calls on the EU gas storage question and gave no series on the cross-unit question |

**Correction, 18 Nov 2026, evening: every "0 retries" in this file is an undercount of unknown size.** The
counter recognised two of the three forms in which the model library returns a rejected answer, and the live
model's rejections arrive in the third (`RetryFeedbackPart`). So a live run was always reported with no retries,
the gate's budget of eight retries never applied to a live run, and the `retries` field of every public answer
was 0 whatever happened. The scores (224/224 and the rest) are not affected: they are computed from the final
answers. The scripted runs were counted correctly. Found while measuring a redesign of the summary (branch
`slots`), where the validator's own record showed corrections on 20 of 32 questions and the counter printed 0;
the validator's own record is now the count (release `b2a49b3`). The true figures for the earlier runs cannot be
recovered, so their rows are left as they were written and this paragraph stands over them. **The first true
count on the release line: 224/224 with 11 retries in 10 of 32 questions, then 12 in 11, at about $0.10 a run.**
The first of those was blocked by the gate's budget of eight retries, a limit that had been chosen from a count
of zero; the budget is now 16, one correction for half the questions, and it is a number to bring down. (It went to 6 on 20 Nov 2026 with 32 questions in the suite, and to 9 on 22 Dec 2026 with 50.)

Why the count sits where it does (19 Nov 2026). Nine live runs have been counted: 11, 12, 18, 13, 12, 10 and, on the night of 19 to 20 Nov, 12, 14 and 12. Eight
questions are sent back once in every one of them, and almost every rejection is the same sentence: the series
"was not returned by any tool call in this run", which is the model naming its series before it has called the
tool. That is a fault in the instructions, not chance, and every visitor asking those questions pays for it in
seconds. So half the budget is spent before a run starts, and three or four chance retries tip it over, as the
run of 18 did. The gate allows one more run of a blocked commit; that rule is weaker than it reads, because a
second run inside the budget proves as little as the first proved the opposite. The fix is in the prompt, and it
is the first thing to do if the agent is opened again: with those eight gone the budget could be eight.

**The same evening, the test gate took the public service down for about ten minutes.** The gate's live runs
and the public service shared one API key with a monthly limit of six dollars; nothing counted what the gate
spent; two test runs of the `slots` branch used the last of it, and from about 20:20 to 20:30 UTC every question
failed, until the owner raised the limit. The log shows three failed questions in that window, all asked by the
builder and the reviewer to see what a visitor would get. Worse, the visitor did not get the service's own error: the hosting proxy replaces
any 5xx with a page of its own. On the branch the gate prints what each live run cost (about nine cents on the
small model) and an application failure no longer returns 5xx (both released in `b2a49b3`: a provider failure
is 429 with a plain sentence). On the branch only: when the provider refuses, code answers the example questions
by itself and says so.

The public service runs on the smaller model: on this suite it scores higher at about a twenty-fifth of the
cost. What the suite does not measure: the quality of the prose, whether a market interpretation is economically
right, and anything outside thirty-two questions.

How the suite got here, including the failures:

| Date | Result | What changed |
|---|---|---|
| 10 Nov | 20/20 offline (5 cases) | first version, scripted model only |
| 18 Nov | 19/20 live | first live run: 8 tool calls on "commercial crude stocks", a word the publisher does not use |
| 18 Nov | 20/20, then 24/24 | search falls back to names holding most of the words; `get_spread` added |
| 18 Nov | 39/40 on both models | four reading tools added; both models over-searched before declining the carbon question |
| 18 Nov | 40/40 on both | search budget enforced in the tool |
| 18 Nov | 76/76 Haiku, 74/76 Sonnet | 22 datasets, arbitrage and percentile tools, 19 cases |
| 18 Nov | release blocked at 75/76 | the gate stopped a one-line prompt change that failed one live assertion |
| 18 Nov | 78, 79, 80 of 80 on Haiku | `get_surprises`, added after a visitor asked "what are this week's surprises" and the agent had to improvise. The unstable case was a bug, not noise: one run in six the model compared a Brent future with WTI spot and `get_spread` refused because one dataset writes "USD/bbl" and the other "Dollars per Barrel". Units are now compared on a normalised form |
| 18 Nov | 115/115 on Haiku | history sentences, what-if scenarios, the weekly watch and charts; 23 cases, a fifth evaluator |
| 18 Nov | 129/130 on Haiku | WTI, RBOB and heating oil futures curves ingested the same day; curve, futures-spread and futures-crack tools; 26 cases |
| 18 Nov | 140/140 on Haiku | Oman crude (from the exchange's daily bulletin PDF) and a Dubai front-month series ingested the same day; the Oman curve through the existing curve tool, no new tools; 28 cases |
| 18 Nov | 145/145 on Haiku | the arbitrage reading moved from the spot Brent-WTI spread to futures of one delivery month, after the two were seen to disagree (17th against 96th percentile); the spot spread is set beside it and the difference split in code; no new tools; 29 cases |
| 18 Nov | 174/174 on Haiku | code adds a caveat when a series is behind its publishing rhythm (it immediately flagged a positioning series 15 days old); direction words checked by the validator and a sixth evaluator; the control run plants two errors |
| 18 Nov | 180/180 on Haiku | `get_evidence`: a ten-line scorecard for "is the crude market tight?", scored in code, with the contrary lines forced into the caveats; 17 tools, 30 cases |
| 18 Nov | 186/186 on Haiku | an outside review asked how Dubai compares with Brent: 7 tool calls, 4 of them searches, and a ticked answer that subtracted a monthly-average contract from a dated future. `get_spread` now refuses the pairing and benchmark IDs are in the instructions; the same question now takes 1 call and 19,000 tokens, down from 45,000; 31 cases |
| 18 Nov | blocked, then 186/186 on a second run; not released | the first prose rules (caveats, dates, signs). One question ran out of retries on the first live run; a second run passed and nobody knew which question it had been. Never released: the reviewer objected to running a gate twice, and found more holes offline |
| 18 Nov | 186/186 on Haiku, 0 retries, one live run | second round of prose rules; three curve shapes; futures spreads must share a delivery month; a tables-only answer when no summary passes; the gate now counts retries, names any question that runs out, and allows one rerun on record. Of 23 real answers in the service log replayed through the new rules, 1 would have been sent back: it called the front of the Oman curve a small contango, which was true and which the old reading had mislabelled |
| 18 Nov | 186/186 on Haiku, 0 retries, one live run | the scorecard counts groups, with bands and base rates from eight years of data, after the reviewer's 417-week backtest |
| 18 Nov | outage, about 35 minutes | not the agent: the page's nginx config. A `www` redirect placed first became the default server and redirected the bare domain to itself. `nginx -t` passed; the release health check asked the lab server, not the public address. Found by the reviewer's script. Now: a routing test before every page push, a public-address check at the end of every release, and a two-minute watchdog |
| 18 Nov | blocked: 180/180 and one question ran out of retries | the gate named it this time: the cross-unit question. A new rule against spelled-out numbers took "reported in thousand barrels" for one and refused it on every attempt. The reviewer had predicted this: each added rule raises false refusals. Rule narrowed, sentence added to the control; the gate now keeps the validator's own record of what it sent back. The next commit passed on its one live run: 186/186, 0 retries |
| 18 Nov | 224/224 on Haiku, 0 retries, one live run | round 4 of the review: a visitor could dictate a caveat that was shown under the tick. Closed, with a seventh evaluator and a new case; asked again on the public site, the model declined to include the sentence and said why |
| 18 Nov | not released: 224/224 on Haiku in three full live runs of branch `slots`, with 16 to about 30 validator corrections a run | the summary rebuilt so that the model places slots and code writes every figure, noun, unit, date and direction. It passes every check and about a third of the answers read like a form; half the questions need one correction. Measuring it exposed the retry undercount above and exhausted the API key |
| 18 Nov | 224/224 on Haiku, **12 retries in 11 of 32 questions**, $0.10, one live run | the retry count made true and reported in every answer; the gate counts its own cost; no 5xx for a failure; a percentile on a series shorter than its window says so in a caveat. The first live run of the day whose retries were counted |
| 19 Nov | not pushed: a page whose script did not parse | the Excel block's wording was edited and a pair of double quotes landed inside a double-quoted string. The page is one inline script, so no question could have been asked, in any browser, within a minute of a push. Nothing in the page's checks read the script as a program; the reviewer did, with `node --check`, before the push. The page's `check.sh` now does the same first, and fails on that commit |
| 19 Nov | blocked: 256/256 on Haiku, **18 retries in 14 questions** against a budget of 16 | the Excel sheets (below). Every number right; the count was over. The record showed the same eight questions as every run plus four chance retries |
| 19 Nov | blocked on the one rerun allowed: **255/256**, 13 retries | a real fault, and only the live model could show it: it wrote a 30-day change as -17.26 percent where the tool had returned -17.262664; the validator accepts a fact that is close; the Excel sheet for that fact did not reproduce the rounded figure. Both runs of that commit were spent, so it was not released |
| 19 Nov | **256/256 on Haiku, 12 retries in 12 of 32 questions**, $0.09, one live run | released. The validator copies the tool's figures, name and units into a fact it accepts, so the table shows them and the model cannot round them; the scripted model rounds a percent as the live one did, and with the copy switched off the frozen suite blocks on four questions. A looser tolerance for the sheets was written first and dropped on the reviewer's advice: it would have called a one-cent revision "same". Eight evaluators, 32 cases. Asked on the public site afterwards, the question that had failed gave a sheet, and its workbook gave the reported values in Excel. GitHub Actions shows a red cross on this commit and the two around it: the workflow still expected three control failures and had no Excel control step, while the release gate on the server, which had been updated, passed. Two gates meant to agree disagreed for 24 minutes across a release and neither stopped it; the workflow was corrected in `26727d8` |
| 19 Nov | **256/256 on Haiku, 10 retries in 10 of 32 questions**, $0.09, one live run | released the same evening. The workbook laid out for use, at the owner's request after opening one: a header row, the series ID and the date in cells of their own with the value fetched from them, thousands separators and two decimals, a Check column. Before the gate run the reviewer broke the workbook writer fourteen ways and the control let six through; the control now states every cell from the sheets alone and reports all fourteen. The same review found the Excel block unreadable at phone width (the value was off screen), which was older than this change and is fixed with it. Asked on the public site afterwards, the workbook downloaded from the page gave the reported values in Excel |
| 19 Nov, night | **256/256 on Haiku, 12 retries in 11 of 32 questions**, $0.10, one live run | released. One Date cell at the top of each workbook tab (C1); the rows on that date refer to it. The reviewer counted the 77 frozen sheets before the release: the whole tab follows on 7, so the label beside C1 counts the rows that follow instead of saying the sheet moves. |
| 20 Nov | **256/256 on Haiku, 14 retries in 13 of 32 questions**, $0.10, one live run | released. A year of history on every tab: one spilling `ES.Table` and a line chart for each of the first three series. Blocked once by the reviewer, not by the gate: on its own weekly grid `ES.Table` dropped reports dated on another weekday (109 of 117 table columns complete); with a row for every day, 15,952 of 15,952 observations. The gate does not run Excel and could not have seen it. |
| 20 Nov | **256/256 on Haiku, 12 retries in 12 of 32 questions**, $0.09, one live run | released. Sheets for the percentile and positioning readings, their statistics taken over the tab's own table. Held once by the reviewer for one formula: a percentile read 0.00 when the date was moved to a day without a value. 8 of 15 readings in the suite now have a sheet (5 before). |
| 20 Nov, afternoon | **256/256 on Haiku, 16 retries in 14 of 32 questions**, **$0.03**, one live run | released. Prompt caching: every request of an answer resends the same tool descriptions, instructions and answer schema (9,347 tokens), now marked cacheable, with the provider's moving breakpoint for the conversation behind them; 12 lines of settings, nothing the model is sent changed. One question asked twice before the release: $0.00214 without caching both times; with it $0.00153 the first time and $0.00045 within five minutes, the same summary each time. The live gate run fell from $0.09 to $0.03. An answer that finishes in a single request (a refusal, no tool call) pays the cache write and never reads it: about 23% dearer on that request. The retries are the kind every Haiku run has (a fact for a series no tool returned: 10 to 13 in the six runs before, 15 here), at the budget of 16. Measured the same hour, same commit and data, one run each: 15 retries with caching off ($0.0994) and 16 with it on ($0.0322), so the count belongs to the day's questions and data, not to caching; it also means the next release can be blocked on retries by chance. The same day, at the owner's request, one run of the suite on Sonnet 5.5, not released: 250/256, blocked on six questions over their tool-call budget (35 and 40 calls on two of them), no wrong number, 8 retries, $5.02. |
| 20 Nov, evening | **256/256 on Haiku, 1 retry in 1 of 32 questions**, **$0.02**, one live run | released (`902a51f`). The most common retry of every run is gone. After a curve, a crack or a positioning reading the model lists the reading's series again as facts, typed from the reading; no fact tool had returned them, so the answer was sent back (11 to 13 of the 15 or 16 retries of that afternoon's runs; the note here had blamed the instructions, and reading the validator showed otherwise). The validator now does what the model did on its second attempt: it reads the fact from the data with the function the fact tools use and shows the data's figures. Two corrections came from the reviewer before release. Dropping the repeated facts, the first version, cost the reader 15 of 23 Excel sheets on the 13 questions concerned, so they are read from the data instead (35 sheets). And a fact read that way could be newer than the reading beside it: on 20 Nov the Brent curve was dated the 18th while its first month had a price for the 19th, 92.65 beside the curve's 91.95, so a fact newer than its reading is left out. Measured after that: of 28 such facts 21 are on their reading's date, 7 are older and carry the value the reading used, none is newer. Live runs before release: retries 1 to 3 where they had been 15 and 16. The gate prints how many repeated facts it handled (37 in that run), names any question not seen doing it before, and blocks above 60. `fact_controls.py`, 19 expectations, is the only offline test of this path: the scripted model never makes the slip, so the frozen suite does not exercise it (a scripted case and a re-record are owed). Retry budget lowered from 16 to 6 after this run. |
| 21 Nov | **336/336 on Haiku, 6 retries in 5 of 42 questions**, $0.04, the release gate's live run | released (`17b4ef7`). The EnergyScope server's own analytics as 22 tools (`es_agent/engine.py`): signals and contradictions, the standing reports and their brief, a series' history, statistics, volatility, correlations, spread statistics, breaks, tests; seasonal and percentile on the server's definitions (the Librarian's own seasonal had picked other weeks: crude stocks 432,432 against ES.Seasonal's 433,637). Excel tabs that call the add-in's ES.Seasonal, ES.Percentile, ES.Stats, ES.Spread and ES.RollingCorr (58 of 58 and 69 of 69 cells "same" in Excel with the signed 3.2.2). A number written with a unit must match a value in that unit, at the owner's request ("0.19 million barrels" on a 0.19 dollars-a-gallon fall passed before): on the reviewer's held-out unit cases 17 of 18 wrong refused (1 of 18 before), 14 of 14 fair pass; replayed over the 73 answers the public service had given, nothing newly refused. A change typed onto a latest-value fact had gone unchecked; closed. The reviewer's eight rounds on the branch found 18 faults, all fixed or named as limits. Six live runs on the way: blocked at 11, on one number, 11, passed at 5, blocked at 8 and 9 (each found two or three true sentences the new rules refused, fixed with an offline control), passed at 4; the budget stayed 6 |
| 21 Nov, afternoon | **336/336 on Haiku, 6 retries in 5 of 42 questions**, $0.04, the release gate's live run | released (`bbd8e4e`). The same day the EnergyScope server fixed its live signal snapshot, which had a second recipe for nine metrics and read windows as calendar days (the 3-2-1 crack z-score read +0.07 there and -0.04 in the weekly report). After that server's restart the Librarian's server tools answered "authentication error" until the service was restarted: the server keeps its login tokens in memory, and the Librarian kept its token for the life of the service. Server actions now log in again once when a token is refused, a failed login is reported as the server's refusal, and the connection and its token are taken together under a lock, so one question cannot drop the login another has just made (the reviewer's note). Checked with a stand-in server that accepts only its latest token (`engine_controls.py`, 18 of 18). The gate does not restart a server and could not have seen this; neither could the reviewer's checks, which log in afresh each time |
| 22 Nov | **336/336 on Haiku, 5 retries in 4 of 42 questions**, $0.04, the release gate's live run | released (`02ac21c`, page `3811a3a`). The evidence scorecard on the server's own signals, at the owner's request: a public answer had said "US crude stocks neutral" (3.4% below the five-year average, inside the line's band) beside the server's "crude stocks at a seasonal percentile of 0". Six of the ten lines (the Brent curve, the stocks level, Cushing, refinery runs, the crack, positioning) now take the server's metric from its live snapshot and its own evaluation of the named signal, so the scorecard and the signals reading cannot disagree; the reviewer then showed a group could still read neutral beside a firing signal, one level up. The owner chose the rule: a server signal that fires inside a group decides the group (two that disagree leave it neutral), and with none firing more than half of the lines decide; code writes each group's verdict and its reason into a table on the page ("US crude stocks: tight, the server's signal crude_undersupplied fired"), so the model reports verdicts and never weighs lines. That day all three groups were decided by fired signals and the balance read "points to a tight market". Also: a 10 s timeout on the login, taken outside the lock (four questions behind a hanging server waited 40 s, now 10 s), and a call cancelled because another question replaced its connection is tried once more; the same in energyscope-client 0.2.2 on PyPI. Still open: the verdict words in the model's summary are not checked against the table |
| 24 Nov | **336/336 on Haiku, 1 retry in 1 of 42 questions**, $0.03, the release gate's live run | released (`51c2e06`). Fewer send-backs, at the owner's request ("can we improve it today?"). A measured sweep of the settings first (21 live runs, $0.74): every run 336/336; thinking off doubled the send-backs and failed the gate three times of three; effort and the number of send-backs allowed made no difference outside the run-to-run noise (2 to 9 send-backs on unchanged code), so the defaults stay (medium effort, adaptive thinking, 3 send-backs). The suite had run under Pydantic AI's default of 50 model requests while the service allows 8: one constant now serves both (most used in one question: 6). Most send-backs came from three questions, and reading the answers live showed true sentences refused by rules too strict: "funds are stretched short, at the 1.9 percentile" (stretched counted as high; the watch's own flag uses it for both sides), "a build of 5,280 against a usual 5,492" (a usual change asked for a direction word; now it needs none beside a change of the same sign), "down from 427.58 million barrels" (only a fact's latest value was converted to million barrels; now its year-ago value and change are too). The send-back now names the uncited reading that holds the summary's numbers. The reviewer's three rounds on the branch found 20 wrong answers the new rules let through, all now refused: "417.8 Mbbl" (EIA's M is a thousand; M, MM and k are read as written, and a figure code converted must say million), "fallen for 46 weeks" on a server text's week=46 (only "week 46" or "the 46th week of the year" pass), "high and stretched short" beside a low percentile. Live runs of the branch: 6.0 send-backs a run (5 to 7) before the three fixes, 3.7 (2 to 6) after them, 1.7 (1 to 3) with the reviewer's guards. Named limits: a thousand-barrels-a-day value of a local reading has no million-a-day figure; "417.8 mmbbl" (lowercase) is refused, failing closed |
| 24 Nov, afternoon | **336/336 on Haiku, 1 retry in 1 of 42 questions**, $0.03, the release gate's live run | released (`cb7b799`). A ceiling of 8,000 output tokens a model request; it had been the model's own 128,000. In the lab's comparison of two frameworks one answer (on the OpenAI Agents SDK port) wrote all 128,000 tokens of a broken answer: at about 270 tokens a second that is about 8 minutes, past the public proxy's 90-second timeout, while the service's one-question-at-a-time lock would hold every other visitor. Normal requests write a median of about 245 tokens and at most about 2,600 (908 requests). Measured before release, as a lab experiment whose rule the reviewer sealed first (10 runs a version, frozen data): no harm. Send-backs 2.0 a run with the ceiling against 3.1 without; output tokens a request the same (median 244 against 245); no request reached the ceiling; no number failures, run-outs or errors. With the ceiling set, Pydantic AI stops streaming its requests; nothing on the page depends on streamed text. A cut answer ends the question (Pydantic AI's OutputTokenLimitExceeded) and the service shows the tool results as tables, as before. The experiment can test harm only: runaways are too rare (1 in 908 requests) to show the benefit in 20 runs |
| 24 Nov, evening | **336/336 on Haiku, 1 retry in 1 of 42 questions**, $0.03, the release gate's live run | released (`4f415c4`, with the page `2a6dfa2`). The steps an answer shows (the page's progress, the API's `trail`, the question log) now carry only what a tool validated: known series ids, the words of a search that matched the catalogue, fixed choices, numbers. Before, any text the model put in a tool's argument was shown as written, so a visitor could have the model "search for" a sentence of their own and see it on the page as `Searched for "..."`. A call a tool refused now shows its name only; a tool the agent does not have is never named. Found by the reviewer's independent review of the query sandbox (a lab branch, not on the site); its 7 cases, written before the fix, all held. The request sent to the model is unchanged, byte for byte |
| 25 Nov, morning | **336/336 on Haiku, 5 retries in 5 of 42 questions**, $0.04, the release gate's live run | released (`9a552c4`). Two checker rules, the two that held of seven tried overnight: (1) text is read as it is shown (Unicode NFKC before every check), so a price in superscript, subscript, circled or full-width digits ("$¹⁵⁰", "$₈₀") is read and checked; unit and formula notation (m², CO₂, R²) still passes, and an ellipsis stays one character; (2) a change's base value is quoted with its own date or with none: with WTI's 6717-day change, "As of 2026-11-17, WTI spot was $139.69 a barrel" (the 2008 base) no longer passes. The other five (the Nth percentile tied to its noun, the side of a rounded change, window words per number, the side of a period change, comparatives on a spread) each refused true sentences a reviewer wrote, so they wait on a lab branch with number words and a level rounded into a change (not yet tried), to be measured first; all are listed above as open. Replayed over the 4,195 recorded lab answers: no answer changes. Known send-backs are listed in the checker section. The two releases after it (25 Nov, evening, `8baab4d` and `9a04631`) skipped the live step; see the release rows |
| 24 Nov, night | **336/336 on Haiku, 4 retries in 3 of 42 questions**, $0.04, the release gate's live run | released (`de8726a`). Four faults the reviewer found on the released service while reviewing a lab branch, each now a control: (1) a number inside a reading's names was quotable as a figure: "Henry Hub will reach 95 within weeks" passed on the percentile's p95 key, "WTI could reach 2027 by the spring" on a futures series' id, "Brent could fall to 500" on "S&P 500 Index"; a number from a name, key or id now counts only in the name's own shape ("the 95th", "the S&P 500", "the 2027-01 contract"), and a window or count of the data ("5 years", "747 observations") only with its noun; (2) a currency written before a number with a space ("USD 65.93", "EUR", "€ ", "£") was not read as money, so a percentile passed as a price; now it is, and the currency must be the value's own ("EUR 3.10" on a dollar price is refused); (3) the catalogue search had no cap (one search could return 5,000 series, about 160,000 tokens); now 20; (4) the question log could name a tool the model made up; now "an unknown tool". Replayed over 3,355 kept answers: 5 newly refused, 4 of them rightly ("mean 3.00" for 3.005 passed only by matching a count of 3 years) and one a caveat that dropped its noun ("894 for the full series"), which a send-back now asks to write as "894 values" |
| 25 Nov, evening | **336/336 on Haiku, 8 retries against a budget of 6: blocked, $0.0396. Released with the live step skipped (`LIVE=0`)** | released (`8baab4d`, agent; "Dig deeper"). Steps 1 to 3 of `deploy.sh` passed: the frozen data and golden answers, the control run, and today's lake with the scripted model. The live step ran once and was blocked on retries: every assertion passed (336/336), 8 retries against the budget of 6. The request to the model is byte-identical to the release before (checked with the lab's `request_diff`), because the new section is built by code after the model has replied, so the live step could not measure this change. The owner chose to release with the live step skipped. This row is not a live score |
| 25 Nov, evening | **live step skipped (`LIVE=0`); steps 1 to 3 passed** | released (`9a04631`). A fix found the same evening by the independent reviewer's free check. Crack readings produced leads that paired crude in dollars a barrel with gasoline in dollars a gallon (a fallback pair), and the "Copy for your agent" block said "checked by code" even when the answer was not fully checked. Now a pair comes only from a table of a spot series and its own future, crack readings get a `crack_spread` lead, and the label follows whether the answer was checked or degraded. The request to the model is unchanged, so the live step was skipped for the same reason as above. This row is not a live score |
| 19 Dec | **blocked on the first live run (335/336, 7 retries against a budget of 6), then 336/336 on Haiku on the one rerun allowed, 5 retries in 4 of 42 questions**, $0.04 a run | released (`ebb2bbc`). Two additions, both built by code after the model has replied. (1) "Dig deeper" for a signals answer and for the tightness scorecard: a fourth playbook that hands the reader's agent the server's signal catalogue over the answer's own metrics, and the record of each firing signal that has one. (2) A workbook tab for the tightness scorecard: every line of evidence, each threshold, each verdict, each group and the balance as a formula, with three server figures typed in and labelled so. Before the release an independent reviewer read the Excel formulas: a threshold cell a reader empties or types words into still gave a verdict, because Excel orders text above numbers and reads an empty cell as 0; fixed, and the control now plants 39 errors. The first live run was blocked. Every number check passed; the one miss was the weekly brief's tool-call budget (9 calls against 6), one of the two behaviour misses the gate allows; the retries were 7 against the budget of 6, in five questions this change does not touch (Brent against WTI, the weekly brief, the follow-up, positioning, volatility). The golden answers on frozen data are unchanged; the request to the model was not compared byte for byte this time. The second run, the last the gate allows a commit, passed. The scorecard tab has not yet been opened in a real Excel: the gate computes its formulas by Excel's rules, without Excel |
| 19 Dec, evening | **344/344 on Haiku, 5 retries in 4 of 43 questions**, $0.04, the release gate's one live run | released (`6a5cc82`, with the page `42ae794`). The record: `get_record` answers "what happened after the earlier times?" for seven conditions, with a table of the median change beside the usual change (see "The record" below). Built in a day and held back twice before release. First by an independent reviewer, who found that the event study started each stock stretch three trading days before the figure was published, and that the reading's text let "WTI had risen 21%" pass on "21 trading days"; the same reviewer changed the first control twenty ways without turning it red. Then by the owner, who had the fault corrected in the EnergyScope MCP package first (energyscope-mcp 2.16.1, published the same evening), so that the agent could carry that file unchanged and the page and the MCP tool give the same figures. 43 questions and 344 assertions since this release. The live run was the first time a live model met the tool: the record question passed with no retry, and asked on the public site afterwards it was checked with one retry in 11 seconds. Found the same day by a probe question and not fixed in this release: a fact from an annual series whose last value is more than 400 days old passes the validator and then fails the page's re-check ("source has no value to compare"), so the answer is shown as not checked; the public count of answers that failed the re-check went from none to one |
| 19 Dec, night | **blocked: 360/360 on Haiku with 12 retries in 8 of 45 questions against a budget of 6 (`104a614`, $0.05). Then, on the corrected commit, 360/360 with 3 retries in 3 of 45 questions, $0.04, its one live run** | released (`11a209e`, with the page `ab5d250`). Three additions asked for by the owner: the second look (a signal or a contradiction is a reason to look again, which the agent now does itself before answering, held by the validator), the balance (`get_balance`, "where did the barrels go": each weekly flow against its usual for the same weeks), and an Excel sheet for the record. Held back three times. By an independent review of the first draft (twelve findings; the arithmetic was right, what the sentence check let through was not). By the gate: every number right and the live model took the second look unprompted, but 12 corrections. Asking the live model the retried questions one at a time, three times each, and reading every attempted answer showed four causes, one of them a validator fault from November that had cost two questions a second retry in most runs since. And by a review of that correction, whose first form loosened the direction check (see "The second look, and the balance" below). Asked on the public site afterwards: "Are US distillate stocks low for this time of year?" took the seasonal reading, then the record and the balance on its own, no retry, 19 seconds, the check passed. Not corrected, and seen on the public site the same night: sent back for a direction word, the model wrote "the median change was fell 1.82%"; the rule asks for the word beside the number and the model supplies it without mending the sentence |
| 21 Dec | **359/360 on Haiku, 4 retries in 4 of 45 questions**, $0.04, the release gate's one live run; the one miss was a behaviour miss (the record question without one of its two expected series), of the two the gate allows | released (`7f9cf3e`), after EnergyScope add-in 3.3.0 the same morning. The owner opened a workbook and said "there is a lot of index... match going on in the excel sheet": every row of a function sheet picked its field out of the add-in's table with INDEX and MATCH, the function written twice. The add-in's five analytics functions were given a field as their last argument, and a row is now `=ES.Seasonal("PET.WDISTUS1.W",5,,"seasonal_avg")`. The add-in was released first (signed, the served files compared byte for byte), because an older add-in refuses the extra argument; a workbook with such a row says it needs 3.3.0. Run in Excel 16 with the released, signed add-in: each of the five functions, the old form beside the new giving the same number, and then a workbook downloaded from the public site after the release, opened and refreshed: 94 of 94 Check cells said "same" (1 on the stocks tab, 13 on the seasonal tab, 80 on the record's tab, which had not been opened in Excel before) |
| 21 Dec, later | **blocked on the first live run (360/360, 7 retries in 6 of 45 questions against a budget of 6), then 360/360 on the one rerun allowed, 4 retries in 4 of 45 questions**, $0.04 a run | released (`01a2ae8`). The message a model gets when a change has no direction. It said "write rose or fell (or up, down, a sign) right beside it", and on 19 Dec the live model, sent back on "the median change was 1.82%", answered "the median change was fell 1.82%" on the public site: the word supplied, the sentence broken. It was one answer of the 236 stored since November. The message now gives three forms with the change's own direction ("fell 1.82", "a fall of 1.82", "-1.82") and the record's instruction offers the same; the check is unchanged. Asked of the live model before release: the record question five times, every sentence sound. The seven retries of the blocked run were read before the rerun: two on the spot-against-futures question and one each on five others, none from this change. Asked on the public site afterwards, twice, once after a send-back: "a median change of -1.82% over one month against a usual +0.84%". Not changed: "25 episodes since 1994" is still refused, a year alone not being a date a tool returned |
| 21 Dec, afternoon | **360/360 on Haiku, 3 retries in 3 of 45 questions**, $0.04, the release gate's one live run | released (`c377d3b`), after two actions on the EnergyScope Flight server and add-in 3.4.0 the same day. The owner: "we are trying to ask better questions in thelibrarian and get a clean excel file". A survey of every question's workbook showed a balance with no sheet and a record of 80 rows. Both are now add-in functions, `ES.Balance` and `ES.Record`, which the server computes with the agent's own files carried byte for byte (see "Reproduce in Excel"): a balance has 15 rows, a record about 22 for all four stretches, and crack and freight records have a sheet for the first time. Held once by an independent review: checking a record's sheet asked the server once a row (18 computations, 50 seconds), the freight record had become three days old without saying so, and eleven deliberate breakages passed every control; all corrected, the eleven now caught. Run in Excel 16 with the released add-in: in the morning, eleven workbooks from the public site, one for each kind of sheet, 169 of 169 Check cells "same"; after this release five more with the new sheets (the distillate question now gives four tabs of 51 rows where it gave three of 94), 124 of 124 |
| 21 Dec, late afternoon | **360/360 on Haiku, 5 retries in 5 of 45 questions**, $0.05, the release gate's one live run | released (`085d2d2`), after add-in 3.5.0. Two more readings have a sheet: volatility (four rows) and structural breaks (ten). Their add-in tables are not "name | value", so the field of `ES.Volatility` and `ES.Breakpoints` is a path into the server's answer, named as the reading names its values (`"current.rolling_vol"`, `"breakpoints.21.shift"`). Of the suite's readings on frozen data 29 of 36 now have a sheet (22 that morning). No independent review of this one; its controls plant seven errors in the two sheets and hold their structure. Run in Excel 16 with the released add-in: three workbooks from the public site after the release (volatility, breaks, the distillate question), 65 of 65 Check cells "same" |
| 21 Dec, 22:21 UTC | **384/384 on the first live run, 6 retries in 6 of 48 questions (the budget is 6)**, $0.05 | released (`a531c24`). Three questions on the new datasets joined the suite after a paid trial of six through the live model: WTI against the breakeven price of a new shale well, what oil executives expect for WTI against the futures curve, and US nuclear capacity offline against the season. They were added to the frozen data a month after it was taken, without recording it again; the 45 older recorded answers did not change. Two of the three went on the page as buttons. The third did not: the independent reviewer showed that no answer can yet say which year-end the survey's forecast is for (the fourth-quarter survey asks about the end of the next year), and a live answer had called that forecast "close" to the spot price while the futures for that year-end were about 8 dollars below it. A first version of this change let a quarter word that is part of a series name pass the number check; the reviewer showed "78.83 in Q1" passing for a fourth-quarter value, and the rule was taken back before the release. One of the six retries was on a new case (`executives_wti`, a bare 12). |
| 22 Dec, 04:43 UTC | **391/392 on the first live run (one behaviour miss of the two allowed: the Dubai price question did not use the Dubai series), 6 retries in 6 of 49 questions (the budget is 6)**, $0.05 | released (`77a2602`, with the page `cf854d6`). The survey tool, `get_shale_survey` (see "The survey beside the futures" below): what shale firms need to drill a new well against the WTI price now and a year ahead, and what they forecast for WTI at a year's end, WITH the year it is for, against the futures contract for that time. It answers the question held off the page the evening before. An independent reviewer went over it three times before release. First: a gap written the wrong way round passed when the sentence used the reading's own words ("the 2027-12 contract is 6.22 above the firms' average"), because the direction check knew each side only by the words of the value's name; six of seven such sentences passed. Then, on the correction of a small note of the reviewer's, the builder made the survey's people (firms, executives) a last resort among the side words, and the reviewer showed that this LOOSENED the check ("6.22 above the executives' view of the market" passed for a contract that is below); it was taken out and replaced by a rule that reads past one phrase only ("the firms saw"). Found by the builder on the way and closed in the same release: with the futures spread or the arbitrage cited, "WTI could reach 2027 dollars a barrel" passed the number check on the released code, because those readings write their delivery month in their own text; and "the 2027-12 contract" was refused for every futures reading. A paid trial of five questions before the release: each answered with one call of the tool, all checked, no retry, $0.006. None of the six retries of the live run was on a survey question. Asked on the public site afterwards, the executives question was checked with no retry in 5 seconds ("78.83 dollars a barrel ... at the end of 2027 ... the firms' average sits 7.34 dollars above the market's price for that date"), and its workbook read "same" in 11 of 11 cells in Excel 16 with add-in 3.5.0. 49 questions and 392 assertions since this release. Known and not corrected: a wrong gap written with "higher than" or "more than" is not judged (only above, below and their like are read as sides), and a number is not tied to its subject. |
| 22 Dec, 10:44 UTC | **blocked on the first live run (400/400, 7 retries in 7 of 50 questions against a budget of 6), then 400/400 on the one rerun allowed, 5 retries in 5 of 50 questions**, $0.05 a run | released (`c88e74f`, with the page `3a68979`). Nine findings from two rounds of public questions by a second session (see "Five findings from fifty-two public questions" below): a break's averages named for what they are, with the latest value and the averages of the stretches between breaks; a note when the Oman curve is the Brent curve less one difference; the true reason when an answer has no summary; a second look owed only when the question is about the signal's subject; the national degree-day series found, with a gas-winter question in the suite; a yearly figure older than 400 days passes the re-check; a curve's two spreads in percent of the front month; the balance's instruction and the notes of the single-product cracks. An independent reviewer sent the work back three times before release. The last time on two points: with the re-check reading the whole series, a price of April 2024 passed as checked with no word that it is old (the caveat for a series that is not current read only the last 900 days); and the curve's percent was certified the wrong way round ("the front month is 16.41 percent above M12" passed, when the front month was 19.63 percent above M12). Both are corrected in this release. A paid trial of eleven changed questions through the live model came first: all checked, two retries, $0.015. The first gate run was blocked on retries alone, none of the seven from this release's rules or questions (a change with no direction twice, an uncited reading, a low percentile called high, a date, a number, an extra field). Of the five on the rerun, one was the new gas-winter question: two series given as facts that no tool call had returned. The budget of 6 retries dates from a suite of 32 questions; the suite has 50, and a clean commit lands on 5 to 7. The owner raised it to 9 the same day (`deploy.sh`): the rate per question that 6 was for 32, and still a number to bring down. After the release: "When did the WTI price level shift in the last three years?" through the public site, checked, no retry, 5.6 s, $0.0008; its workbook in Excel 16 with add-in 3.5.0 reads "same" in 11 of 11 rows. |
| 27 Dec, 17:39 UTC | **440/440 on the first live run, 5 retries in 5 of 55 questions (budget 9)**, $0.066 | released (`62d310d`; no page change yet). A reading of US air travel, `get_air_travel`, the 46th tool (see "US air travel from TSA's checkpoint numbers" below): the average of the last seven days of people screened at TSA's checkpoints against the same seven dates and the same seven weekdays a year earlier, with a sentence by code on which of the two is like for like when a holiday is near. TSA's series is read by that tool alone, as the outlook's editions are by theirs. One question joined the suite: 55 questions, 440 assertions. Built as the outlook reading was: true and false sentences through the answer check on the day's lake, then planted mistakes (65, each named by a control), and two rounds with the independent reviewer (a like-for-like claim was held to nothing; any word for people lifted the rule that a sentence with a figure does not speak of fuel). Then a paid check of three questions on the branch, and one of them ran out: four drafts sent back for "two years (no reading or fact uses a window of 2 years)". The words were in none of the four summaries. They stood in a caveat, a true one (the holiday on different days "in the two years compared"), the send-back said "Summary numbers", and the model rewrote its summary four times and never the caveat; the kept drafts held the summary only, so no kept text showed the cause. Three changes: the check on windows named in words reads "the two years" compared beside a reading that sets its figure against the year before, in three forms that carry the comparing in their own words (the reviewer found the first form too wide: "same" is in nearly every air travel sentence, and "the lowest for the two years" passed beside it); the send-back says when a problem stands only in a caveat; and a kept draft holds its own caveats. A second paid check answered all three, and 18 planted mistakes in the new rule are each named by a control. In the release's live run the question that had run out answered without a send-back. Known limits: "Air travel grew at different rates in the two years compared." passes; so does "in the two years compared with" an earlier year. |
| 27 Dec, 15:49 UTC | **432/432 on the first live run, 7 retries in 7 of 54 questions (budget 9)**, $0.066 | released (`4fb2ff2`; no page change yet). A reading of EIA's Short-Term Energy Outlook by edition, `get_eia_outlook`, the 45th tool (see "EIA's outlook by edition" below): what the newest monthly edition gives for a year, the editions before it, and every revision worked out in code. The dataset is read by its IDs only: no search finds it and 23 tools refuse one of its series. Two questions joined the suite: 54 questions, 432 assertions. Before any model saw the tool, true and false sentences were run through the answer check on the day's lake, and mistakes were planted in the code one at a time (86 at the end, each named by a control); the misses gave three rules: a revision belongs to the editions it is worked out from, a balance written with a sign carries its own sign, and a year or an edition's month is read with the figures of its own clause. The independent reviewer passed the reading, then sent its own true sentences through and found ordinary forecast wording refused ("EIA lowered its forecast by 0.83", "demand to grow by 1.91"). The fix touched the direction check every reading shares, and the reviewer refused it twice: with ten more verbs read, a verb of another subject in an earlier clause decided a figure's direction more often ("As demand grows, WTI is 1.20 USD/bbl lower" passed for a rise). Now the look back for a direction word stops at a comma that closes a clause opened by one of fifteen words (as, while, when, since, ...) or that "and" or "but" follows; none of the 572 sentences the control held before changed its verdict. A paid check on the owner's word came before the release: four outlook questions through the live model, each answered at its first draft, $0.006. The live run's seven retries: one on the new surplus question (the growth the edition before had, written with no direction), and six of kinds this table has shown before (a level word the wrong way round, a date no tool returned, two month names, two changes with no direction). The live run: 114 sheets, 660 formulas reproduced, 35 of 45 readings have a sheet. Not built: a look for the contradiction that reads EIA's forecast surplus; the page's rows on EIA's outlook still say "Working on". |
| 27 Dec, 12:38 UTC | **416/416 on the first live run, 7 retries in 6 of 52 questions (budget 9)**, $0.060 | released (`eac7c83`; no page change). Three of the data server's new datasets were tried on the list the agent may search, each alone, with 69 searches on the day's lake before and after (see "Two more datasets, and a search that keeps its order" below). Two came on: EIA's weekly balance sheet, with the unaccounted-for crude oil, and GIE's LNG terminals; 32 datasets. The third, every edition of EIA's outlook, did not: a value's date there is an edition's month and its figure is for a year only the series' ID names, and its 593 names crowd a search. The trial showed a fault older than the day: among names of one length, "..., Weekly" and "..., Annual", the order of the hits was whatever the sort left, and adding a dataset changed the first hit of searches that had nothing to do with it. Now the series reported most often comes first among them and the catalogue's order decides the rest; "crude oil stocks" and "gasoline stocks" give the weekly series first where they gave the yearly one. The independent reviewer passed it with one point, mended before the release: the control that holds the order of equal rows went red or stayed green by the version of the library that sorts, so it now also reads the search's one sort. 17 planted mistakes were all reported; the first run had 16, for the same reason on a smaller scale. The live run's seven retries were for things the rules still refuse: a gap said the wrong way round, a date and a figure no reading of that answer held, a count without its noun, a figure without its unit, two changes without their direction, and a field the answer's form does not have. The live run: 120 sheets, 630 formulas reproduced, 32 of 41 readings have a sheet. Known and not mended: "crude oil stocks" finds the total with the strategic reserve before the commercial stocks, and a line the Monthly Energy Review holds twice comes in heat units before barrels a day. |
| 27 Dec, 11:37 UTC | **416/416 on the first live run, 2 retries in 2 of 52 questions (budget 9)**, $0.058 | released (`11fcb11`; no page change). The owner asked the public page "Is tanker traffic through Hormuz normal" and was told that it is not, with no tanker counted on 2026-12-20: IMF PortWatch's count, which is made from the positions ships broadcast over AIS, and nothing else (see "A count from broadcast positions is a minimum" below). On that day UKMTO, which counts the transits it can corroborate from ship reports too, had 33 vessels where PortWatch had 3. The owner: "the fact that portwatch misses where tankers stop using AIS to go dark". Now: code adds a line under every answer that shows a PortWatch figure, saying that a ship gone dark is not counted and the figure is a minimum, and for Hormuz naming UKMTO's two series; UKMTO is the 30th dataset on the list; a reading of a Hormuz position count owes one further look, the two counts of all vessels side by side on their last common day; the instructions say never to call the position count the number of ships that passed. On the branch, with the live model, the owner's question was answered with both counts and their day (one paid question, on the owner's word, before the release). The independent reviewer passed it with three points. One was a nit, taken: two sentences of the instructions made plain. One is for the data server and not for this service, built there and not live yet: the signals reading still carries a rule that fires on the position count alone. One is open: "normal" is ranked over a window that holds the unusual months themselves; the instructions now ask for three years or more, which lowers the rank and does not settle what normal is. 24 planted mistakes were all reported by the controls, and 13 of the reviewer's own. The live run's two retries were for things the rules still refuse: a date and a figure no reading of that answer held, and changes the answer listed that no tool call had returned. The live run: 123 sheets, 642 formulas reproduced, 35 of 44 readings have a sheet. Not built: the list has no line yet for the weekly balance sheet, the editions of EIA's outlook or the LNG terminals. |
| 27 Dec, 10:34 UTC | **416/416 on the first live run, 7 retries in 7 of 52 questions (budget 9)**, $0.060 | released (`efcc51d`; no page change). The data server's catalogue had grown the night before to 23 contradictions, five of them read from public oil commentary, and three of those fired at once with two older ones (see "Five contradictions read from commentary, and a day when five fire at once" below). What the service read that night was found without asking a model: its own signals reading was built against the live server and true sentences were passed through the answer check. The table under each new contradiction said only that no explanations had been written; the five contradictions' sentences took the whole text, so every single signal was a name and nine of 23 were not named; the server's own "a surplus of 3.81 million barrels a day" was refused, its label's "a day" having been read as a unit no sentence can say; and its sentence that counts how often a contradiction was true was refused on its figures. Now: notes and counted records for the five; one further look, the four-week change of commercial crude and of the strategic reserve; the count sentence left out of the text, where the table says it by code; 5,400 characters of text, the legs of what fires keeping their sentence first when not all fit; "a day" read as per day. The independent reviewer passed the first form with one point, and it was mended before the release: the bare words "reserves" and "strategic" had owed the reserve's look for questions about proved reserves and a strategic outlook. The first form of the look itself asked for the reserve alone, a call the tool refuses; a run against the lake showed it, not the control written for it, which now holds such a look to the tool's own rule. 30 planted mistakes were all reported; the first runs had two controls stop on a crash where they should have said what was wrong. The live run's seven retries were for things the rules still refuse: a year written alone in four questions, a month in words, a number no tool had returned, a date that matched nothing, and a change without its direction. The live run: 118 sheets, 640 formulas reproduced, 33 of 42 readings have a sheet. Not known yet: what a live answer makes of five contradictions at once; the reader of the records will show it. Not built: a reading of the editions of EIA's outlook, so the forecast contradiction has no further look. |
| 27 Dec, 00:34 UTC | **416/416 on the first live run, 6 retries in 6 of 52 questions (budget 9)**, $0.059 | released (`0622f9a`; the page followed at 00:36 UTC, `da83d7a`). A vote for a question that cannot be asked yet, and how a question came and whose it was (see "A vote for a question that cannot be asked yet, and whose question it was" below). The page lists questions The Librarian cannot answer yet, and the log could say nothing about them; nor could it tell a visitor's question from one of our own checks. A new door, `POST /want`, takes the twelve-character code of a row and nothing else and keeps the time and the code in `wants.jsonl`; a log line keeps `how` a question came and `by` whom of us, each only when it is one of the known words. The independent reviewer passed the first form with five points, and four were mended before the release. A vote that could not be written kept its place in the address's hour: it now gives back the hour's place and the day's. No control saw the day's count given back: two were added. The page left `?by=` in the address bar. And the page's proxy wrote the visitor's address with the time of each question into its own log, while the pages said the address is not kept: 22 of 22 questions since that container's start, counted without reading a line. The proxy now writes no access line for the question, feedback and vote doors, and the page's own check holds it to that. The fifth point is known and not built: a code nobody has is taken as a vote and counts towards the day's cap. 29 mistakes planted in the service's vote and 23 in the page's were all reported. The live run's six retries were for things the rules still refuse: three times a number no tool had returned (one in each of two price comparisons, and a year written alone), a date that matched nothing, a spread no tool had been asked for, and a reading cited under a name no tool had returned. The live run: 118 sheets, 622 formulas reproduced, 32 of 41 readings have a sheet. Not known yet: whether anybody votes. |
| 26 Dec, 19:29 UTC | **416/416 on the first live run, 5 retries in 5 of 52 questions (budget 9)**, $0.059 | released (`cf32cb0`; no page change). Two things in one release, each passed by the independent reviewer. (1) `why.py`, a reader of the service's own records (see "Reading the records" below); it changes nothing of the service. (2) The answer check reads four true forms it had refused (see "True forms the check could not read" below): a figure measured in days, the year of a yearly figure and the month of a monthly one, a time of day the calendar gives, a weekday beside its own date; and the calendar reading writes the day of the CFTC's positions where the server's label names a weekday. The reader had shown that of the 29 public questions of 23 to 26 Dec whose draft was sent back for "numbers that match no value", not one had made a number up; the answers that went out were the poorer ones, and two were false. The first form of the four rules held each form to the answer as a whole. The reviewer refused it: eleven of its fourteen false sentences passed that the released check refused ("105.52 mb/d for 2026 against 105.64 mb/d for 2025", the two years' values changed over). The second form ties each to the thing it stands with (a year to the figure the data gives for that year, a time to the release named before it, a weekday to the date right beside it, days not where the words make them a length of time); the reviewer's 46 sentences come out right on it. 42 mistakes planted in the new rules were all reported; the first run on the second form had missed 8 of 39, for which seven controls were added and no rule changed. On the 35 kept drafts: 15 pass whole, in 12 of the 29 questions, 5 more are refused only for the weekday of the old label, and nothing is refused that the released check let pass. The live run's five retries were for things the rules still refuse: twice a year written alone (once with a count without its noun), a month in words, a date that matched nothing, a change without its direction. The live run: 116 sheets, 628 formulas reproduced, 33 of 42 readings have a sheet. Not known yet: how public answers use the new forms; the reader will show it. Not built: a number inside a name ("S&P 500", "CO2"), five of the 29. |
| 26 Dec, 15:13 UTC | **416/416 on the first live run, 6 retries in 6 of 52 questions (budget 9)**, $0.059 | released (`1184dae`; no page change). The workbook after the owner's first look at one in the owner's own Excel: a forming workbook from the site was opened there (all 40 rows read "same"), and each of five changes was then made with the builder in that Excel over a bridge, before any of them was written here. (1) The labels of a forming sheet fit the tab: 25 of 40 had been cut on screen and a pattern's six record rows differed only at their cut end; a label is now at most 100 characters, says the catalogue's ids as words and leaves the path to the formula. (2) A cell whose formula calls the add-in is shown in blue. (3) The history table of a tab whose series are all reported weekly on one weekday has a row a week (53 rows for 366); `ES.Table`'s weekly grid does not show a report dated on another weekday, so a tab is weekly only when every report of its year falls on the weekday of the tab's date, and a daily series stays daily (the owner's decision, after seeing a daily price on that grid: 52 Thursdays, three of them empty, ending five days before the tab's date). (4) The date at the top of a tab is an input cell with a dropdown of the dates its first series has a value on, a year either side. (5) Whole numbers are shown without decimals, by a rule of the tab and not a fixed format, so that a value with decimals is never shown without them after an edit. How it was built is new: each thing was made by hand in Excel first, the file Excel saved was read, and the writer writes what Excel wrote; then the writer's own file was opened there and read back; each of the three files the writer made worked there at its first opening. The independent reviewer's own count: every label the catalogue allows, 429 of them, the longest exactly 100 characters; 1,823 rows of the forming sheet equal the server's figures. 86 mistakes planted in the writer were all reported (16 on the labels, 70 on the workbook). The live run: 119 sheets, 636 formulas reproduced, 32 of 42 readings have a sheet. |
| 26 Dec, 13:13 UTC | **416/416 on the first live run, 6 retries in 6 of 52 questions (budget 9)**, $0.061 | released (`ef87aff`; no page change, the page's group of forming questions follows in a push of its own). Three things in one release, each passed by the independent reviewer. (1) An answer on what is forming has an Excel sheet. The data server gained an action `forming` the same morning (the signal outlook in a short form, every figure the outlook's own) and the add-in a function for it, `ES.Forming` (3.6.0). The sheet has one row for each value of the reading that has a place in that short form, `=ES.Forming("patterns.high_runs_low_gasoline.gap")`, beside what The Librarian said; a value with no place there has no row. One pinned file, the server's answer for the outlook of 25 Dec 2026, holds the server's tests, the add-in's tests and this suite together. Before it, five of seven forming answers asked of the live site had no sheet. (2) The check on the word forming refused a true count of nought. Asked on the live site whether anything is forming, the model's first three drafts said truly that nothing is ("0 of the server's patterns is forming", "Zero of the server's patterns meet its forming test") and were sent back; the fourth passed. Now a count of nought at the head of a clause frees the word, unless a word that turns the clause or a word for another state stands before it. The reviewer sent the mend back twice: the first form passed 13 of its 23 new false sentences ("No pattern other than ... is forming"), the second refused "not yet forming" and ten more true ones; its sentences are now among the controls (`forming_controls.py`, 247 expectations). Known and left: "No pattern is both firing and forming." is refused. (3) The workbook's notes stand once, on a last tab named "Read me", with the question the workbook answers, when it was answered and the tabs by number with their full titles; a tab keeps one line under its rows that points there (the owner, opening the files, had called the text under every tab messy). The question is a visitor's text in a file: cleaned of what XML refuses, one line, 600 characters, an inline string; and since Excel reads `_xHHHH_` in a cell's text as one escaped character, the underscore that opens such a run is written as `_x005F_` in every text (the reviewer's finding, from the file format's standard). `excel_controls.py` states the Read me tab cell by cell for a file without a question, with one and with 21 hostile ones; `queue_controls.py` holds that five visitors at once each get their own question. 67 mistakes planted in the writer were all reported (59 of 60 on the first run). The live run: the suite's forming questions passed at their first draft; 123 sheets, 635 formulas reproduced, 32 of 41 readings have a sheet. Not done before the release: neither the builder nor the reviewer can open a workbook in Excel. |
| 26 Dec, 09:27 UTC | **416/416 on the first live run, 4 retries in 4 of 52 questions (budget 9)**, $0.059 | released (`e160b05`; the page's group of questions follows in a push of its own). The Librarian reads what is forming. Until now the page thelibrarian.energy/forming showed a dated edition of the server's signal outlook and the agent could not read it. A new tool, `get_forming`, reads the outlook itself: each of the server's 18 patterns as firing, forming, one condition short, not checked or off; for the one condition in the way of a pattern its gap to this week's line, in its own unit and in typical weekly moves, and the pattern's own record of how often such a week was followed by firing within four weeks, with which of its two rates is this week's. With `view` "conditions": the single conditions within one typical weekly move of their line, or those a word names. Every figure is the server's, copied in. What the text never does: quote a raw reason of the server's (a reason is said in fixed words), or turn a gap into what the next report must show (a gap is to this week's line). A seasonal line says which of the prior years' same-week values it is ("the lowest of the same week in the 5 prior years"): a paid answer had told a reader that the line was "not the five-year low itself", which it was. A check on the word forming (`prose._forming_problems`): over a reading that counts no forming pattern a clause that claims one is refused, and over a reading that counts some, "nothing is forming" is refused. It counts and does not name, and reads no synonym. Two questions in the suite (52 questions, 416 assertions), which replay the server's outlook of 25 Dec 2026 on frozen data; `forming_controls.py` (118 expectations) runs in CI. Before the release, two paid checks of eight questions in the page's own words ($0.021 and $0.018): the first sent five drafts back in three questions (one question took another tool and gave no gap, one was refused three times by the first form of the word rule), the second one draft in one question; both findings are mended here. Known limits: "what changed since last week" and "what would next week's report need to show" cannot be answered (no memory of last week's states, no line for next week), and the tool says so; a forming answer has no Excel sheet yet (the add-in gets a function for it in its next release); most answers name a pattern by its id; the word for a seasonal line takes the number of prior years from the outlook as it is given. |
| 25 Dec, 10:13 UTC | **400/400 on the first live run, 5 retries in 5 of 50 questions (budget 9)**, $0.056 | released (`9a198e3`; no page change). It goes out ahead of a change of the data server and reads the server as it is today. The data server's next release takes the count of untested contradictions out of a standing report's headline, says it in a sentence of its own ("5 of 18 contradictions tested, none firing; 13 need figures this table does not hold."), names every rule the table could not test, and writes a position the catalogue ranks with its own rank and window ("percentile 4.6 of the last 260 weeks"). Read from the headline alone, the report reading would have stopped saying that anything went untested, and the server's own new sentences were refused on 18 and on 260 (the tester). Now `engine._report` reads the server's sentence and its counts (contradictions tested and in all; rules tested, not tested and in the catalogue) and says both before the lede, with "Not tested is not quiet."; a ranked row has `rank_percentile` and `window_weeks`, the weeks written with their noun only; a report's text has room of its own (2,800 characters: the positioning report was 2,561 and the cut took its closing line). Two recorded answers of the new server are fixtures; 12 expectations in the engine control (327). Known limit, old and wider with this change (the tester): a plain count of a report passes the check as a length of time ("fallen for 13 weeks"), and this adds five such counts a report. |
| 24 Dec, 17:04 UTC | **400/400 on the first live run, 6 retries in 6 of 50 questions (budget 9)**, $0.051 | released (`ecb951e`; no page change). Three faults seen in public answers. (1) From the release of an EIA weekly report until the lake has it, an answer called the week before "the latest" and named only next week's release. The line under the answer now adds "By this calendar already released and not in these figures yet: <report> for the week to <day> (the figures here end with the week to <day>).", for the two EIA weekly reports, decided by the newest of the answer's series of that report (`releases.not_in_yet`). (2) The server's key for the Brent curve's slope, `m1_m12`, holds M12 minus M1, and an answer wrote "M1 minus M12 at -17.32" from it and passed every check. `prose.SERVER_GAPS` names the key with the side it holds first; for every gap, a sentence that writes "second minus first" with the figure's SAME sign is refused (with the other sign it is true and passes); the signals reading's note says which way the key runs. (3) A net short is the net position turned round: with WTI managed money net from -5,920 to -645 the check refused every true sentence about the short ("shrank by 5,275") and took the false "the net short rose by 5,275". Where a figure is below zero before and after and the position named before the quoted change is the net short, the direction is turned for that quotation; a signed change and a position that crosses zero are not turned; "a net short of -645" is refused. Known limits: a direction word about the net short with no change quoted is not judged; "the first month minus the twelfth" in words is not judged. |
| 24 Dec, 16:42 UTC | **400/400 on the first live run, 6 retries in 6 of 50 questions (budget 9)**, $0.055 | released (`533cbc4`; the page's list of questions and its data page follow in a push of their own). The Librarian's own list of datasets (`es_agent/sources.py`, `DATASETS`) has 29: `SMARD` (German day-ahead power prices from the Bundesnetzagentur's SMARD.de, daily, EUR/MWh; the newest day is tomorrow's auction result after about 13:45 German time) and `OECD_CLI` (the OECD's composite leading indicators and its business and consumer confidence, monthly) are new. JODI's oil products (`JODI_PRODUCTS`) are NOT on the list: their 8,746 short names came first in the search and pushed the US series out of its answers, so the search is to be mended first. Two lines told the model an untrue thing and are corrected: `GAS` is one TTF futures price and eight shares, not gas prices at large, and `MACRO` names what its fourteen series are. A change from a base of zero has no percent: until now such a fact could never pass the checks (a missing percent agreed with nothing, the validator sent the fact back, and a history sheet divided by zero); now `metrics.close` takes two missing values as agreeing, the fact carries no percent, a typed percent for a zero base is sent back in plain words, and the history sheet leaves the percent row out. The page shows such a change without "(0%)" since its own push of the same day. |
| 24 Dec, 10:30 UTC | **400/400 on the first live run, 1 retry in 1 of 50 questions (budget 9)**, $0.05 | released (`444fb61`; no page change). Made ready for the data server's calendar of the publishers' own dates, which is NOT live yet: an event the server marks as the publisher's day gets no holiday warning, a release the publisher moved says why, and the notes say whose days they are. Against the server as it is today nothing changes but one thing, which is live now: a calendar list longer than a reading's room (2,400 characters) is cut at whole events and always says how many more there are and to what day, in its text and in its note. Until now the cut fell in the middle of an event and took the words "(and N more)" with it (the tester: asked for 40 days, 20 of 28 events shown, nothing said). No question of the suite asks for the calendar; the controls do (engine control 289). |
| 23 Dec, 20:47 UTC | **400/400 on the first live run, 8 retries in 5 of 50 questions (budget 9)**, $0.05 | released (`e1b9edd`; no page change). "What is on the calendar this week?" shows the server's calendar as it is, and that calendar keeps every release on its usual weekday: on 23 Dec it listed gas storage for 24 Dec (out on the 23rd), a CFTC report for Christmas Day and for New Year's Day (there is none on either) and payrolls for New Year's Day (the BLS has 8 January), and the answer said none of that. Now each US release listed on a US federal holiday, the day before one, or later in one's week says so in its own line of the list, which the page shows; and the reading's note says what the calendar is and names them all. **The note is not where this row first said**: the page prints a reading's note only inside the answer's audit trail, which is closed until a reader opens it (the tester's read-back, minutes after the release; the builder and the tester had both read the page's code wrongly). So the sentence about usual weekdays and fixed hours does not reach a reader who does not open it (see "The calendar says what it is when it is asked for directly" below). An independent tester found the fault, and passed the mend after running the server's own calendar code for every day of a year through it against the publishers' dates: by its count 17 of 18 wrong days are named, and 27 of 208 right ones are named without need. No question of the suite asks for the calendar, so this live step did not try the new note; the controls do. Still open: the note cannot say what the calendar leaves out (from January 2027 the server's calendar holds no OPEC, IEA, Fed, CPI or Short-Term Energy Outlook date); "expect another day" is said of a CFTC report that has no other day; the hours in the list are an hour early in winter for the EIA, the CFTC and the API, and the note does not say which; and nothing holds the model's own sentence to the warning. |
| 23 Dec, 19:28 UTC | **400/400 on the first live run, 2 retries in 2 of 50 questions (budget 9)**, $0.05 | released (`1b31dd5`; no page change). OPEC's and the IEA's tables hold quarters and years that have not ended and run a year ahead. A reading said "the latest period is 2026Q4" of a table that runs to 2027Q4, and an answer repeated "the call series covers only four quarters". And on 1 January the whole of 2027 would have become "the latest" with no new report: OPEC's world demand from 105.64 to 108.20 mb/d, a forecast read as growth that has happened. Now code adds "Estimate, not a measurement: ..." for a quarterly or annual OPEC or IEA series an answer shows when its latest period shown has not ended, and says how far the table runs; the series card leaves out a forecast the server puts into it (see "A figure that is an estimate says so" below). An independent tester sent the first form back (the card still showed 45.31 for 2027Q4 beside the sentence "later periods are not shown") and passed the second after making the card of all 287 such series on the real data. Still open, from the same review: 66 series of tables that end with 2026 lose the line on 1 January; no reading shows a forecast AS a forecast, so "what does OPEC expect for 2027?" has no answer; and the server's calendar has four release days wrong in the two holiday weeks, with no warning when the calendar is asked for directly. |
| 23 Dec, 17:39 UTC | **400/400 on the first live run, 7 retries in 7 of 50 questions (budget 9)**, $0.06 | released (`1bf64e2`; no page change). The percent of a change had the wrong sign whenever its base was negative: WTI managed money net went from -5,920 to -645 contracts, a rise of 5,275, and the answer's fact said -89.10 percent. The check then refused "up 89.1%" and "down 89.1%" alike. Now the percent is the change over the size of its base (see "A percent is of the size of its base" below), in the change tool, the history reading and the two Excel sheets that rebuild them. An independent tester passed it after running five real series that go below zero through all of them. Still open, found in the same review: the data server's own seasonal and window percents have the same fault (mended on a branch, not deployed), and the check takes the false "the net short rose by 5,275 contracts" while refusing the true "shrank". |
| 23 Dec, 16:16 UTC | **400/400 on the first live run, 9 retries in 9 of 50 questions (budget 9: at the limit, not under it)**, $0.06 | released (`511651f`; no page change). "A year earlier" for a series reported once a week was the report 53 weeks earlier, in every week: the last report on or before 365 days back, where weekly reports are 7 days apart. For the week to 11 December the site gave US gas storage +0.56% on the year where the same week a year earlier gives +5.24%, and gasoline supplied +1.02% where it is -0.59%. An independent tester found it in the first live trace. Now the base is the report nearest to the day asked for (see "A year back is the same week a year earlier" below). The first form of the mend missed EIA's 436 four-week averages; the second counted 52 weeks for each year and put five years back 7 days from the calendar day and ten years 13, which the tester refused; the third is the one released, and the tester ran it over 175 real weekly series (181,765 cases) before passing it. None of the nine retries is about a year's change. Not seen before the release: what the live model writes with the tool's new text. |
| 23 Dec, 14:46 UTC | **400/400 on the first live run, 7 retries in 7 of 50 questions (budget 9)**, $0.05 | released (`d1507f7`; the page follows). No answer changes: this release is about several visitors at once (see "Several visitors at once, and which conversation a question belongs to" below). The Librarian answers one question at a time, and a question that came in meanwhile waited in silence: measured on a copy, of 20 visitors asking at once 9 were answered, 11 were dropped by the page's proxy after 90 seconds without a byte, and their questions were still run afterwards. Now there is a line: a waiting visitor is told the place, a visitor who has left is not answered, and a new question is turned away at once when more than eight are ahead. The log and the trace say which conversation a question belongs to, by a keyed mark and never the session id. An independent tester passed it after crowds of its own (24 of 250 visitors each, who stay, leave or fail); five of its points are not in this release and follow (a visitor who leaves in the last five seconds before the turn is still answered in about one case in four). The seven retries are the live model's, on a change that touches neither the model nor the checks: a figure without its unit, a count without its noun, a year written alone, a change without its direction, a reading cited under another key. The budget is 9, so 7 is nearer the ceiling than the two runs before (3 and 5). |
| 23 Dec, 13:30 UTC | **400/400 on the first live run, 3 retries in 3 of 50 questions (budget 9)**, $0.05 | released (`20c5ab5`; no page change). No answer changes: this release is about what is kept of a question (see "What the log keeps of a draft that was sent back, and optional traces" below). (1) The question log keeps, for every draft the output check sent back, its problems and the summary that was refused; the visitor is never sent them. Until now the log kept a count, and why a draft went back could be learnt only by asking again. (2) Optional OpenTelemetry traces, off unless a collector is named: one trace a question, with the model's turns, each tool call, each read of the data, each check and the send-backs. They are on for the public service since this release, to a collector on the same machine that writes its own record and sends nothing further. An independent tester refused the first form for a control that was red by chance, for two headers the provider's library adds to its requests when a span is open (now turned off, and checked against a stand-in provider), and for words left in a trace told to leave texts out; it passed the mended one. The three retries of the live run: a spread between two futures months quoted without the spread tool, a date and a figure that no cited reading held. |
| 22 Dec, 18:27 UTC | **400/400 on the first live run, 5 retries in 5 of 50 questions (budget 9)**, $0.05 | released (`d6d4541`; no page change). Three hours after the release above, three faults of it had been seen in public answers, and this release mends them (see "Under a contradiction that fires, and the next release" below). (1) The model drew its own conclusion from the figures of the curve's look, wrongly ("so the curve steepened at the far end rather than the front", with +0.66 at the front and -0.80 at the far end): the look is now a reading of the Librarian's own, `get_curve_move`, that gives the change of the gap between the two ends and says by code how the ends moved; the model is told to repeat it. (2) Three answers said the table of explanations "was not returned" or "is empty", with the table printed under them: the model is told it is not handed the table and points to it. (3) A check now holds a sentence with no number to that reading: the gap's direction, which end moved more, "not the front", "mostly", and a sentence that calls the table missing. The independent reviewer looked six times and sent the work back twice; the last time for the check itself, which took the verb of the next subject for the gap's ("with the curve in backwardation, refinery runs dropped" was refused); the mend is the reviewer's own. A paid check of six questions before the release (2.6 cents): no answer called the table missing, five of six gave the code's sentence, the sixth said "mostly from the back of the curve" for 0.80 against 0.66, which is refused now. What the check is not: the reviewer had nine small writers who never saw it write 180 true and 179 wrong sentences; it refuses about half of the wrong ones and 3 percent of the true ones. The reader's protection is that code writes the sentence and the model repeats it. Asked once on the public site after the release ("What else could explain it, and what would tell the explanations apart?", the question that had been answered "the table was not returned"): checked, nothing sent back, 16 seconds; "the gap between the first-month and twelfth-month contracts rose 1.46, from 13.28 to 14.74, with the front contract up 0.66 and the twelfth-month contract down 0.80, so the back of the curve moved more", and "the explanations ... are in the table under this answer, which I have not summarised". The five sent back in the live run, once each: "above" on the wrong side of a spread, a date and a price in a follow-up that no reading held, two field names that do not exist, two levels in million barrels without the unit, a change with no direction. None is from the new rules, and the signals question, sent back once in every run since the look was added, was not sent back. Not done: the reading has no Excel sheet; the page shows the tool's raw name on its step; from the first trading day of January the service must be restarted for this reading to be offered (it reads the list of series once, and a new twelfth-month contract is listed); a negative level that equals a change of the reading is read as a signed change (6 of 3,000 made-up curves, none possible on today's Brent or WTI). |
| 22 Dec, 15:19 UTC | **400/400 on the first live run, 6 retries in 6 of 50 questions (the budget is 9 since that day)**, $0.05 | released (`1f7ecbd`; no page change). Under a contradiction that fires, a table by code: what could explain it, what separates the explanations, what would end it and how often it has fired (a second session's draft, marked as not reviewed by an analyst); one further look that fetches what separates them; after the answer, the next scheduled release of the reports behind it; the maintenance reading says its baseline; a move score the server could not compute is not shown as 0 (see "Under a contradiction that fires, and the next release" below). An independent reviewer sent the work back once, on two points. The look for the curve contradiction took the 30-day change of the nearby months, which step to the next contract on the first of a month: it read "both ends fell" (-1.96 and -1.48) when the two contracts had moved +0.66 and -0.80, and a paid trial of ten questions had repeated it with the check passing. The look now follows the contracts. And the release line named no holiday for a report that came out a day early before Christmas: a holiday the day after a listed day counts too. Asked once on the public site after the release, the answer gave the contracts' own figures. The six sent back in the live run, once each: a date, "2022" written alone (the base year in three new signals' own sentence), a tool's name cited as a reading, and three changes with no direction. |
| 21 Dec, 21:20 UTC | **360/360 on the first live run, 5 retries in 4 of 45 questions**, $0.04 | released (`4d78ab2`). The EnergyScope server gained three datasets the same evening (EIA nuclear outages, the EIA Monthly Energy Review, the Dallas Fed Energy Survey), and the Librarian could not see them: it keeps its own list of datasets, and a series outside the list is unknown to every tool. They are on the list now (27). A quarterly period ("2026Q4") was not read at all, so every quarterly series came back empty, also those of three datasets already on the list. Read as its first day, the number check then passed only "20.1 on 2026-10-01" for a survey taken in December (found by the independent reviewer before the release): a quarter is now written as a quarter, in a reading's text and in the answer; its first day is refused, with the quarter to write; the stale-data caveat counts a quarter from its end. Three questions asked through the public page after the release (nuclear capacity offline against the season; what oil executives expect for WTI against the futures curve; WTI against the breakeven price of a new shale well): each checked, none sent back; their workbooks read "same" in Excel in 16 of 16, 19 of 19 and 5 of 5 rows. Not done: the page still prints a quarter's first day in its date column, a yearly value is dated 1 January, and the gap between a daily price and a survey value is not computed by code (the model says "above" and gives both numbers). |
| 21 Dec, late night | **blocked on the first live run (360/360, 7 retries in 7 of 45 questions against a budget of 6), then 360/360 on the one rerun allowed, 6 retries in 6 of 45 questions**, $0.05 and $0.04 | released (`48dd4c2`), after the server's own fixes of the same evening (its "7-day" change of a weekly series was two weeks; a percent from a negative base had the wrong sign). Found by the independent reviewer: `get_changes` asked the server's rows for field names the server never sent, so a changes reading had no level and no change in the series' own unit; the counts and thresholds of the signals reading had no unit, so the 13 of "13 signals not evaluated" passed as million barrels; and when series do not end on the same day the server compares them only to their common end, which the reading did not say. All three fixed; see "Values that had no unit, and a reading that had no levels". Tried and taken back: checking the direction of a report row's weekly change, which refused the server's own sentences. The retries of both runs were the ones this table has shown for weeks ("02 contract", a date in the follow-up, a year alone, loose dates, a change without its direction) and one answer in a malformed structure; in the second run one question wrote a 12 that matched no value, not looked into further. On the public site after the release: "Which moved most over the last week: US crude, gasoline, distillate or Cushing stocks?" answered gasoline, up 3,109 thousand barrels to 226,344, and Cushing down 257, the two weeks named, with no retry and the re-check clean. Its workbook opened in Excel 16 with the released add-in 3.5.0: 16 of 16 Check cells "same" |
| 21 Dec, night | **360/360 on the first live run, 4 retries in 4 of 45 questions**, $0.04 | released (`4420a87`). Found by the independent reviewer while it reviewed the server's own fix for two reports a week (deployed the same evening): the weekly positioning report lists every market under "Managed money net" and under "Open interest", and the reading named a row by its market alone, so the open-interest rows replaced the funds' rows. "WTI crude.wow" was the change in open interest (-27,664) and the funds' +5,275 was not a value at all. No question on the site had used that report. A repeated label now takes its section ("WTI crude (managed money net)"); the report a change is measured from is in the text and its days are a value; the headline's two counts are values. See "The weekly positioning report" under "Two reports a week, and what was not evaluated". The reviewer's first look at this fix was a no go: the three new values had no unit, and a value with no unit is matched on its number alone, so with 7 signals firing "crude stocks rose by 7 million barrels" passed; they carry units now. The four retries were the ones this table has shown for weeks ("02 contract" twice, a date in the follow-up, a change without its direction). On the public site after the release: "Summarise this week's COT report. How did funds' net position in WTI crude change?" answered a net short of 645 contracts, a rise of 5,275 from the report of 2026-12-08, with no retry, and the re-check clean; the page shows both rows by name. Its workbook opened in Excel 16 with the released add-in 3.5.0: 18 of 18 Check cells "same". Left as they were, and written down: a report row's change is not checked for direction, and a number is not tied to its subject |
| 21 Dec, evening | **blocked on the first live run (360/360, 7 retries in 7 of 45 questions against a budget of 6), then 360/360 on the one rerun allowed, 3 retries in 3 of 45 questions**, $0.05 and $0.04 | released (`743beee`). Two things an answer said that were not so, from a review of the signals against the literature that the owner ran in another session the same day, each confirmed on the lake before it was changed. Positioning: CFTC has published two reports a week since 16 Dec, and "the change on the week" was the latest row minus the row before, two days (+7,030 contracts for WTI where the change since the report of 8 Dec was +5,275); it is now measured against the latest report at least six days older, named by its date, and the rank is over one report a week (the owner's decision: "one report a week"). Signals: the answer now names what the server did not evaluate (13 of 55 signals, 7 of 16 contradictions that day) in a caveat written by code, and says for which of them that is no all-clear. See "Two reports a week, and what was not evaluated". An independent reviewer in a session of its own looked five times: the first look was a no go (the caveat called two signals untested that the server had tested and found quiet), the second found that a failure worded as a sentence would have been quoted as the server's reason, and the last replayed 308 readings of five markets against a version of the rule it wrote itself, with no difference. The seven retries of the blocked run were the ones this table has shown for weeks (a date in the follow-up, "02 contract", a year alone, a change without its direction); the positioning and the signals question needed none in either run. On the public site after the release: "How are funds positioned in WTI crude?" answered +5,275 from 2026-12-08 at the 6.4th percentile with no retry, and said itself that the change is over eight days; a question on the regime and European oil stocks answered "the server gave no reading, so nothing there can be called stretched or comfortable". Both workbooks opened in Excel 16 with the released add-in 3.5.0: 52 of 52 Check cells "same" |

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
is sent by a person, not at once. Ten of the fifteen readings in the suite have no sheet yet: percentiles and
positioning (they rank a whole window), scenarios, evidence and watch lists; the page names them.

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

## Release gate

`deploy.sh` is how a change to the code, the prompt or the model reaches the public service. The candidate must
pass the frozen-data suite with golden answers and the prose control, the control run, the suite on today's lake
with the scripted model, and the suite on today's lake with the live model. Only then does the service restart.

A live model does not make the same choices twice (the same suite scored 78, 79, 80, 78 and 80 of 80 in five runs
on one day), so the live step has four conditions: every number check must pass; at most two behaviour checks
(series choice, tool budget) may miss; no question may run out of validator retries; and the whole suite may use
at most sixteen retries (eight until 18 Nov, when it turned out the count had never included a live model's retries). The score alone hides the last two: 186/186 with fourteen retries and 186/186 with two are
different services, because a question that runs out of retries is a visitor who gets no summary. The suite
prints, for every retried question, what the validator objected to, and each live run is kept as a JSON file.

A blocked commit may be run a second time, once, and both runs are recorded. This rule exists because of a
mistake: on 18 Nov one question ran out of retries, the builder ran the gate again, it passed, and nobody knew
which question it had been. The reviewer's objection was that "run again until green" turns a gate into a coin.
Trying another model is the same command with `LIBRARIAN_MODEL=...`.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# No lake, no key, no cost: frozen data and a scripted stand-in for the model
.venv/bin/python run_evals.py --source fixture --gate --golden check
.venv/bin/python run_evals.py --source fixture --no-guard --expect-failures 3
LIBRARIAN_SOURCE=fixture .venv/bin/python serve.py          # the service, offline, on :8790

# Live model (any Pydantic AI model string)
export ANTHROPIC_API_KEY=...
.venv/bin/python run_evals.py --model anthropic:claude-haiku-5-5 --gate
.venv/bin/python ask.py "Is the Brent curve in backwardation?" --model anthropic:claude-haiku-5-5
```

The Parquet lake (`--lake /opt/energyscope/data`) lives on my server and is not in this repo. `--source flight`
makes the same calls over Arrow Flight with the public `energyscope-client` package and an EnergyScope API key
([sign up](https://energyscope.io/signup)).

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

## Files

```
es_agent/agent.py     the agent: instructions, 46 tools, the output validator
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

MIT licence.
