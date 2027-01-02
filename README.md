# The Librarian: a desk agent that shows where every number came from

**Live: [thelibrarian.energy](https://thelibrarian.energy).** Ask an oil or gas market question in plain English.
The page shows the answer, the series and values behind it, each tool call as it happens, and whether the
numbers passed a recomputation from the data.

A visitor can do three things with an answer. Read it, with every number traced to the data. Reproduce it in
Excel, with a sheet and a workbook for each reading. Or dig deeper with their own agent and
the EnergyScope MCP tools, from the steps listed under "Dig deeper" on the page. Both are described in
[docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md).

Built on [Pydantic AI](https://ai.pydantic.dev) over the [EnergyScope](https://energyscope.io) data lake
(33 datasets: EIA, NYMEX and Brent futures, Oman crude from the exchange's daily bulletin, CFTC, GIE, IMF PortWatch, Baker Hughes, NOAA and others). The Librarian is a public demo of EnergyScope, built and run by David Linton. It uses public data
only. The same system can run on a company's own data. First version 10 Nov 2026 (offline only); first run on a live model and public launch 18 Nov 2026.

Named after 'The Librarian' in Neal Stephenson's *Snow Crash* (1992), the novel that also gave us 'The
Metaverse'. In the book The Librarian is a piece of software inside The Metaverse that knows a vast library,
cites it, and does not speculate.

## How its numbers are checked

- **The model chooses tools and writes sentences; code does the sums.** Changes, spreads, percentiles and
  crack spreads are computed in code, never by the model.
- **Every number must trace to a tool result.** An output validator compares the answer with what the tools
  returned. It rejects a fact that differs, and prose holding a number that appears in no fact, and sends the
  model back.
- **The model cites, code copies.** Curves, cracks, percentiles and positioning come back as keyed readings.
  The model lists the keys it used, and the validator copies the readings into the answer.
- **The sentences are checked, not only the tables.** One set of rules is applied to the summary and to every
  caveat the model writes. A number must be a valid rounding of a returned value of the right kind, a date must
  be one a tool returned, and a quoted change needs a direction word of the right sign.
- **Direction words are checked too.** A curve called contango when it is in backwardation, or a rise
  described only with falling words, is rejected like a wrong number.
- **Code says when a number is old.** After the answer is written, code compares each series it used with how
  often that series is published. It adds a caveat naming any that are behind. The model cannot leave it out.
- **The check does not trust the run.** `verify()` rebuilds every fact, every spread and every reading the
  Librarian computes itself from the data source, independently of the agent's ledger. A reading the data server
  computed is asked of the server again and must come back the same; it is not computed a second way. The
  public service runs the check on every answer before showing the tick.
- **A strict rule should degrade, not fail.** When no summary passes the checks, the page shows the tools'
  numbers with a line saying so, and no sentence from the model.
- **A what-if is labelled as one.** A scenario reading is marked hypothetical. An evaluator fails any answer
  that states a scenario number without its condition.
- **Abstain, don't guess.** Asked for something the data does not hold, the right answer is no facts plus a
  stated reason, and that is scored.

The rules in full, with the tools and each feature, are in [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md).

Known limits of the wording checks are tracked; the tick says that the numbers were recomputed and the wording passed the rules, not that the wording was proved.

## Latest results

The suite asks 58 questions and applies eight evaluators to each (464 assertions). The evaluators are described
in [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md#evaluation).

| Run | Assertions | What it shows |
|---|---|---|
| scripted model, frozen data (`--source fixture`) | **464/464** (58 questions), answers equal `results/golden.json` | tools, arithmetic, validator and evaluators agree with the recorded answers; no lake, no key, no cost. Runs in GitHub Actions on every push |
| scripted model, validator off (`--no-guard`) | **460/464** | the control: one case misquotes a price by 5% on purpose and one calls a backwardated curve contango. With the validator on, the run rejects both and retries; with it off, `Grounded`, `ExcelReproduces`, `SummaryTraceable` and `DirectionRight` fail them. A green run means something |
| `anthropic:claude-haiku-5-5`, live lake | **464/464, 5 retries in 5 of 58 questions** | the last release run with a live step (2 Jan 2027, 11:04 UTC, `fce26c4`, three more true sentences the checks sent back, read from the refused drafts of that morning's paid checks and release gate: a rank is held to "stretched long" or "stretched short" only where that side is surely its own ("Funds are stretched short in WTI and stretched long in RBOB gasoline (91st percentile)" was "percentile 91 is called low", because one "stretched short" called every rank in the sentence low), and two ranks in one sentence are each held to their own side, which were not judged before; the noun right after a figure, its unit and a span is the figure's own word and is read first ("the reserve draw is masking a 6.08 million barrel four-week rise in commercial crude" was "described as a fall", and the same sentence with a build and a fall the wrong way round passed); and two numbers a returned text writes as "4 of the last 5 days" may be written so again, in a sentence that names what the text's sentence named (the first form of the rule for ranks was handed to an independent tester before its controls were written, and that early look found it worse than the rule it replaced: nine true sentences of fourteen refused; the released form is the tester's); its one live run: 464/464, 5 retries in 5 of 58 questions, 78 facts read from the data by the validator (each counted once a question), $0.076, budget 9). |

Every earlier run, release, correction and failure is in [docs/HISTORY.md](docs/HISTORY.md).

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# No lake, no key, no cost: frozen data and a scripted stand-in for the model
.venv/bin/python run_evals.py --source fixture --gate --golden check
.venv/bin/python run_evals.py --source fixture --no-guard --expect-failures 4
LIBRARIAN_SOURCE=fixture .venv/bin/python serve.py          # the service, offline, on :8790

# Live model (any Pydantic AI model string)
export ANTHROPIC_API_KEY=...
.venv/bin/python run_evals.py --model anthropic:claude-haiku-5-5 --gate
.venv/bin/python ask.py "Is the Brent curve in backwardation?" --model anthropic:claude-haiku-5-5
```

The Parquet lake (`--lake /opt/energyscope/data`) lives on the owner's server and is not in this repo. `--source flight`
makes the same calls over Arrow Flight with the public `energyscope-client` package and an EnergyScope API key
([sign up](https://energyscope.io/signup)).

## Release gate

`deploy.sh` is how a change to the code, the prompt or the model reaches the public service. The candidate must
pass the frozen-data suite with golden answers and the prose control, the control run, the suite on today's lake
with the scripted model, and the suite on today's lake with the live model. Only then does the service restart.

A live model does not make the same choices twice (the same suite scored 78, 79, 80, 78 and 80 of 80 in five runs
on one day), so the live step has four conditions: every number check must pass; at most two behaviour checks
(series choice, tool budget) may miss; no question may run out of validator retries; and the whole suite may use
at most nine retries (the budget was eight, sixteen and six at earlier times; the history says why). The score alone hides the last two: 186/186 with fourteen retries and 186/186 with two are
different services, because a question that runs out of retries is a visitor who gets no summary. The suite
prints, for every retried question, what the validator objected to, and each live run is kept as a JSON file.

A blocked commit may be run a second time, once, and both runs are recorded. This rule exists because of a
mistake: on 18 Nov one question ran out of retries, the builder ran the gate again, it passed, and nobody knew
which question it had been. The reviewer's objection was that "run again until green" turns a gate into a coin.
Trying another model is the same command with `LIBRARIAN_MODEL=...`.

## More

- [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md): the rules in full, the tools, the evaluators, the Excel sheets
  under each answer, the "Dig deeper" section, the interface for other programs, and one section for each
  feature.
- [docs/HISTORY.md](docs/HISTORY.md): the dated record of runs, releases, corrections and failures.
- [LICENSE](LICENSE): the licence text.

The MIT licence covers the code. The data in `fixtures/` belongs to its publishers and keeps their terms; it is here
to test the code, not for reuse.
