"""What the prose may say: the checks on the sentences, as opposed to the tables.

The validator (before an answer is accepted), `verify()` (before the page shows its tick) and
the evaluators all call these, so one rule decides in all three places.

Checked, in the summary and in every caveat the model wrote:
- every run of digits is a valid rounding of a value a tool returned, of the right kind. A number
  followed by a money word must be an amount, not a percentage or a count; a number followed by
  "days" or "years" must be a count; a scale word or "per tonne" after a number must appear in the
  units of something the answer cites. A number glued to letters ("USD97.72") is still a number;
  only a whole token that a tool returned as a name ("M12") is excused;
- a number written WITH a unit (a scale word, a currency, barrels, gallons, tonnes, contracts, rigs, "per
  day", "%") must match a value of that number in that unit (21 Nov 2026): a price change of 0.19 dollars a
  gallon written as "0.19 million barrels" is rejected. Each value's unit is code's: a fact's units, a
  spread's, a reading's `value_units`. Values whose unit code does not know (the evidence, watch, surprises,
  arbitrage and scenario readings, the signals' metrics, numbers in a reading's own text) are matched on the
  number alone, as before;
- a window named in words ("five-year", "over ten years") must be one a reading or fact used, unless the
  sentence says it is missing ("could not pull the five-year history");
- a number spelled out beside a unit ("ninety-eight dollars") is rejected;
- a figure code converted to million barrels (from thousand) is written with "million" after it; M and MM are
  read as EIA writes them (Mbbl a thousand barrels, MMbbl a million), mb/d as IEA does (a million);
- a server text's parameter ("week=46") is written only as its phrase: "week 46", "the 46th week of the year";
- every date is one a tool returned, written as YYYY-MM-DD. Month names, weekday names and quarters in
  words ("Q4 2026", "the fourth quarter") are rejected, because a date written in words cannot be traced; a
  bare year passes only as part of a returned name; only code writes today's date;
- a period of a quarterly series is a quarter, written as the tool returned it ("2026Q4"). Its first day
  ("2026-10-01") is not a date of that series and is refused, with the quarter to write in its place;
- direction. A change that is quoted must have a word of the right sign beside it, or an explicit
  sign ("rose 1.20", "+1.20"): denied by default, so an unlisted verb cannot slip through. Or the two values it
  lies between, in the same sentence, the start said as a start and the end as an end ("from a first value of 75.99 to a latest of
  80.9, a change of 4.91"). A gap
  with "above", "below", "premium" or "discount" beside it must point the right way. A curve's shape
  word must be the reading's own and not negated; "steepened" or "flattened" must be the reading's
  own word; over one reading of which end of a curve moved, the gap's direction, the two ends together, which
  moved more and which did not move must be what that reading says; a high percentile may not be called low, nor a low one high ("stretched" takes its side word:
  "stretched short" is low). A usual change (the norm a change is compared with) needs no direction word when it
  has the same sign as that change, but a wrong one is still wrong;
- a change's base value is written with its own date or with none: in a plain dated level beside a date of the data
  that is not its own, it is sent back (`_base_problem`, 25 Nov 2026). It judges only a plain statement
  (`_plainly_stated`, since the review of bb2c261): a sentence that denies, asks, supposes, reports or judges a claim,
  or looks back, is read as before. Both read the same whole sentence: an abbreviation's stop ("U.S.") does not end
  it (`_PIECE_END`, since the review of 7510ed6).

Every text is read as it is shown (`normal`, 25 Nov 2026): raised, lowered, full-width and circled digits are digits,
on both sides (the prose and every text a tool returned); unit glyphs (m², CO₂), notation (R², C₃, MTCO₂e) and the
ellipsis stay as written; a fraction sign, a direction control or a footnote digit (after a word, a digit or a stop)
is refused with the way to write it.

Not checked, and stated as limits in the README: two true values or dates attached to the wrong
nouns when they share a unit (Brent's price given to WTI), and claims made in words alone ("a record high", "has narrowed" where no earlier value was
returned). A short number such as "2" matches any returned value between 1.5 and 2.5, so the chance
of an accidental match grows with the number of values cited.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass, field

from .models import DeskAnswer
from .periods import all_annual, all_monthly, all_quarterly, is_annual, is_monthly, is_quarterly, quarter_label

# Caveats written by code start with one of these. The validator removes any the model wrote with
# the same opening and appends its own, so the prefix marks text that needs no tracing.
CODE_CAVEATS = ("Not current as of ", "Against the balance of the evidence: ", "Not like for like: ",
                "Average-price contract: ", "Shorter history: ", "Thin record: ", "Not holding now: ", "Follows Brent: ",
                "Estimate, not a measurement: ", "Next scheduled release: ", "Counted from broadcast positions: ")


# ---- the text as a reader sees it -----------------------------------------------------------------------------------
# Every check reads text through `normal` (25 Nov 2026, the adversary's B): until then a raised or lowered digit was
# no digit to the checks, so "WTI will reach $¹⁵⁰" and "a fall to $₈₀" passed while "$150" was refused. NFKC makes
# raised, lowered, full-width, circled and mathematical digits plain digits (and full-width letters, %, $ plain), so
# they are read and checked as the numbers they show. Applied to both sides alike: the summary, the caveats, the
# visitor's question (the echo rule) and every text a tool returned (names, ids, units, notes, contexts, value keys).
# Kept as written, so they read as before (no number): the unit and formula glyphs below (m², m³, CO₂, CH₄ ...), the
# squared unit signs (㎡), and the ellipsis (NFKC writes "…" as three full stops, which would end the sentence there:
# "WTI fell… 17.26% over 30 days" would lose its verb; the reviewer, 25 Nov 2026); °C and ‰ have no digit. Refused
# with a plain message (`_glyph_problems`): a fraction sign (½, or the fraction slash NFKC writes for it: "1½" would
# read as 11⁄2), a direction control (it can reorder what is shown), and a raised digit that reads as a footnote mark:
# glued to a word of two or more letters ("WTI²", "settlement³"), to a digit ("1.20¹") or to closing punctuation
# ("days.¹"). Notation is kept as written, as d029c9c read it (no number; the reviewer of 906e707, 25 Nov 2026: "R²",
# "σ²", "C₃", "MTCO₂e" and "lbCO₂" were refused as footnotes): a lowered digit after a letter (a formula or an index:
# CO₂, C₅+, MTCO₂e) and a raised digit after a single letter (an exponent: R², σ², x²). Zero-width characters are
# dropped: "1\u200b50" shows as 150 and is read as 150. Ported from live-fixes-2 (2064ff0) with the ellipsis kept whole.
_SQUARES = "".join(chr(c) for c in range(0x3300, 0x3400) if unicodedata.decomposition(chr(c)).startswith("<square>"))
_PROTECTED = re.compile(
    r"(?<![A-Za-z])(?:Nm|Sm|km|cm|mm|dm|dam|hm|Mm|MMm|Gm|Tm|m|ft|in|yd|mi)[²³](?![A-Za-z0-9²³⁰¹⁴-⁹])"
    r"|(?<![A-Za-z0-9])(?:t|kt|Mt|Gt|kg|g)?(?:CO[₂²](?:eq|e)?|CH₄|N₂O|SO₂|NO₂|H₂S|H₂O|H₂|O₂|O₃|N₂|NH₃|C₂H₆|C₃H₈|C₄H₁₀|C₂H₄|"
    r"C₃H₆)(?![A-Za-z0-9₀-₉])"
    rf"|[\u2025\u2026\ufe19{_SQUARES}]+")
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad\u180e"))
_BIDI = re.compile("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")
_RAISED_LOWERED = re.compile("[⁰¹²³⁴-⁹₀-₉]")
_RAISED = re.compile("[⁰¹²³⁴-⁹]+")
_LOWERED = re.compile("[₀-₉]+")
_CLOSING = set(".,;:!?)]}%\"'\u2019\u201d\u00bb")
# A lowered digit after one of these is a number, not notation: a currency code or a plain lowercase word never takes a
# formula's index ("USD₈₀", "to₈₀": the reviewer of 6f63817, 25 Nov 2026). Matched as written, so a chemical symbol
# that looks like one ("As₂O₃", "In₂O₃") stays notation.
_NOT_NOTATION = {"USD", "EUR", "GBP", "usd", "eur", "gbp", "to", "of", "at", "in", "on", "by", "for", "and", "or", "from",
                 "with", "is", "was", "are", "be", "as", "up", "down", "over", "under", "than", "per", "its", "it", "the",
                 "an", "near", "about", "around", "above", "below"}


def _kept(text: str) -> list[tuple[int, int]]:
    """The spans `normal` keeps as written, in order: the unit and formula glyphs, the ellipsis, and notation (a lowered
    digit after a letter, not after a currency code or a plain word; a raised digit after a single letter; `str.isalpha`,
    so a digit is never the letter)."""
    spans = [m.span() for m in _PROTECTED.finditer(text)]
    for m in _LOWERED.finditer(text):
        if m.start() and text[m.start() - 1].isalpha():
            if re.search(r"[^\W\d_]+$", text[:m.start()])[0] not in _NOT_NOTATION:
                spans.append(m.span())
    for m in _RAISED.finditer(text):
        i = m.start()
        if i and text[i - 1].isalpha() and (i == 1 or not (text[i - 2].isalpha() or text[i - 2] in "'\u2019-")):
            spans.append(m.span())
    out: list[tuple[int, int]] = []
    for a, b in sorted(spans):
        if out and a < out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def normal(text: str) -> str:
    """`text` as the checks read it: NFKC, zero-width characters dropped, the unit glyphs, notation and the ellipsis
    kept (see above). An all-ASCII text comes back unchanged."""
    if text.isascii():
        return text
    text = text.translate(_INVISIBLE)
    out, at = [], 0
    for a, b in _kept(text):
        out += [unicodedata.normalize("NFKC", text[at:a]), text[a:b]]
        at = b
    return "".join(out) + unicodedata.normalize("NFKC", text[at:])


def _glyph_problems(text: str) -> list[str]:
    """What `normal` cannot read safely, each with the way to write it."""
    if text.isascii():
        return []
    text = text.translate(_INVISIBLE)
    bad = [f"U+{ord(m.group()):04X} (a direction control character, which can reorder what is shown: write plain text)"
           for m in _BIDI.finditer(text)]
    bad += [f"{ch} (write the number in digits, as a decimal)" for ch in dict.fromkeys(text)
            if "⁄" in unicodedata.normalize("NFKC", ch)]
    kept = _kept(text)
    for m in _RAISED_LOWERED.finditer(text):
        i = m.start()
        if any(a <= i < b for a, b in kept) or i == 0 or _RAISED_LOWERED.match(text[i - 1]):
            continue
        before = unicodedata.normalize("NFKC", text[i - 1])
        decimal = before in ".," and i > 1 and normal(text[i - 2]).isdigit()
        stop = before in _CLOSING and _RAISED.match(text, i) and not decimal
        if before.isalnum() or stop:   # "1.20¹", "WTI²", "days.¹"; not the decimal point of "⁸⁸.¹⁰" or "88.¹⁰"
            word = re.search(r"\S*$", text[:i + 1])[0][-12:]   # the word it is glued to, as written
            bad.append(f"{word} (a raised or lowered digit after a word, a digit or a stop reads as a footnote mark or "
                       "part of the number: write numbers in plain digits, apart from words)")
    return list(dict.fromkeys(bad))


def _fold(x):
    if isinstance(x, str):
        return normal(x)
    if isinstance(x, list):
        return [_fold(v) for v in x]
    if isinstance(x, dict):
        return {(normal(k) if isinstance(k, str) else k): _fold(v) for k, v in x.items()}
    return x


def _normal_answer(answer: DeskAnswer) -> DeskAnswer:
    """The answer with every text in it read through `normal`: its own sentences and everything the tools returned
    (fact names, ids and units; spread names, notes and contexts; reading keys, titles, notes, contexts, counters,
    units and value keys). The same object when nothing changes, which is every all-ASCII answer."""
    data = answer.model_dump()
    folded = _fold(data)
    return answer if folded == data else DeskAnswer.model_validate(folded)

_ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")
_TOKEN = re.compile(r"(?P<num>\d[\d,]*(?:\.\d+)?)|(?P<word>[A-Za-z][A-Za-z0-9]*)")
_LOOSE_DATE = re.compile(
    r"\b(?:january|february|march|april|june|july|august|september|october|november|december|"
    r"jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|q[1-4])\b|\bmay \d|\d(?:st|nd|rd|th)? may\b", re.I)
_MONEY = re.compile(r"\s*(?:usd|us\$|\$|dollars?|cents?|eur|euros?|€|£|gbp)", re.I)
_PCT = re.compile(r"\s*(?:%|percent|per cent)", re.I)
# "61 straight days", "61 consecutive weeks": the word between does not make the number anything but a count (the
# tester, 26 Dec 2026: beside a cover of 61 days "stocks built for 61 straight days" passed as a bare number)
_COUNT = re.compile(r"[\s-]*(?:(?:straight|consecutive|successive)[\s-]+)?(?:days?|weeks?|years?|months?|lines?|observations?|reports?)\b", re.I)
# The nouns a window or count of the data is written with: "5 years", "747 observations", "a 90-day window". Not a
# bare "points": "Henry Hub could fall 747 points" reads as an index level (the adversary, 24 Nov 2026); "data points" stays
_META_NOUNS = (r"(?:trading[\s-]+days?|data[\s-]+points?|days?|weeks?|years?|months?|observations?|obs|values?|"
               r"readings?|periods?|sessions?|reports?|lines?|window|sample|episodes?)")
# after the number, with up to two describing words between: "5 years", "746 daily observations", "a 90-day window"
_META_NOUN = re.compile(r"[\s-]*(?:(?:daily|weekly|monthly|annual|yearly|trading|rolling|consecutive|business|calendar|"
                        r"data|price|sample|historical|earlier|previous|past|full|prior|separate|distinct)[\s-]+){0,2}"
                        + _META_NOUNS + r"\b", re.I)
# the describing words allowed between a count and its noun ("746 daily observations"), as in _META_NOUN
_META_WORDS_BEFORE = (r"[\s-]*(?:(?:daily|weekly|monthly|annual|yearly|trading|rolling|consecutive|business|calendar|data|price|"
                      r"sample|historical|earlier|previous|past|full|prior|separate|distinct|scored)[\s-]+){0,2}")
# a record's and a balance's counts, each with the one noun it may be written with
_META_OWN_NOUN = {"episode_count": "episodes?", "separate_count": "episodes?", "trading_days": "days?",
                  "episode_gap_days": "days?", "window_weeks": "weeks?", "usual_years": "years?"}
# Keys whose value is a window or a count of the data, not a market figure: quotable only with their noun
_META_KEYS = {"years", "lookback_years", "years_of_history", "history_years", "observations", "obs", "n_obs", "window",
              "window_days", "n", "count", "periods", "lookback_days",
              # a record's stretches, episode gap and episode counts; a balance's window and years (19 Dec 2026: "WTI
              # fell 5 after the last episode" passed on a stretch of 5 trading days, "stocks could fall 5" on 5 years)
              "trading_days", "episode_gap_days", "episode_count", "separate_count", "window_weeks", "usual_years"}
_SCALE = re.compile(r"\s*(thousand|million|billion|trillion|hundred)\b", re.I)
_PER = re.compile(r"[^.;,]{0,24}?\bper\s+(?:metric\s+)?(barrel|bbl|tonne|ton|mt|gallon|gal|day|mmbtu|btu|mwh|therm)\b", re.I)
_ORDINAL = {"st", "nd", "rd", "th"}
# A spelled-out number starts with a counting word. A scale word alone ("reported in thousand barrels")
# is a unit, not a number: this rule once refused that sentence four times running and blocked a release.
_COUNTING = (r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
             r"seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)")
_NUMWORD = rf"(?:{_COUNTING}|hundred|thousand|million|billion)"
_SPELLED = re.compile(rf"\b{_COUNTING}(?:[\s-]+(?:and\s+)?{_NUMWORD})*\s+(?:us\s+)?"
                      r"(?:usd|dollars?|cents?|percent|per\s+cent|barrels?|bbl|contracts?|tonnes?|gallons?)\b", re.I)

_UNIT_WORDS = {"usd": "dollars", "$": "dollars", "us$": "dollars", "/": " per ", "bbl": "barrel", "barrels": "barrel",
               "gal": "gallon", "gallons": "gallon", "mt": "tonne", "tonnes": "tonne", "ton": "tonne", "mmbtu": "million btu",
               # for the unit rule (21 Nov 2026): OPEC's mb/d, plurals of the nouns a value's unit names
               "mb": "million barrel", "kb": "thousand barrel", "tb": "thousand barrel", "d": "day", "bbls": "barrel", "contracts": "contract",
               "rigs": "rig", "dollar": "dollars", "tons": "tonne",
               # JODI's two units (30 Dec 2026): "408.05 thousand barrels per day" was sent back beside a value in KBD
               "kbd": "thousand barrel per day", "kbbl": "thousand barrel"}


# The currency a unit or a written number is in (ported from the display-forms branch's checker, df-checker 759ee70,
# for the released code; the adversary's LF2 identity case, 24 Nov 2026: "Henry Hub is at EUR 3.10 per million Btu"
# passed for a dollar price). Dollars and cents are kept apart, and so are dollars, euros and pounds; another
# country's dollar (C$, A$) is none of the series' currencies.
_CURRENCY_OF = {"dollars": "dollars", "dollar": "dollars", "cents": "cents", "cent": "cents", "euros": "euros",
                "euro": "euros", "eur": "euros", "pounds": "pounds", "gbp": "pounds", "sterling": "pounds"}
_SIGNS = {"$": "dollars", "€": "euros", "£": "pounds"}


def unit_key(units: str) -> str:
    """Publishers label the same unit differently ('USD/bbl', 'Dollars per Barrel'); compare on this."""
    text = units.lower().replace("/", " per ")
    return " ".join(_UNIT_WORDS.get(w, w) for w in text.split())


def also_in(units: str, value: float) -> dict[str, float]:
    """The same value in the unit people ask for. EIA publishes stocks in thousand barrels; a person asks
    for million barrels. The conversion is done here so the model has a figure to quote and never divides.
    Facts carry it (`also`); a reading's values get it in the pool of quotable numbers (`pool_of`)."""
    key = unit_key(units)
    if key == "thousand barrel":
        return {"million_barrels": round(value / 1000, 3)}
    if key == "thousand barrel per day":
        return {"million_barrels_per_day": round(value / 1000, 3)}
    if key in ("persons", "person", "people"):   # TSA's count of people screened: "2.52 million people a day"
        return {"million_persons": round(value / 1e6, 3)}
    return {}


def _kind(key: str) -> str:
    # a server reading's names are nested with dots ("coverage.observations", "segments.2.mean"): split on both
    parts = re.split(r"[._]", key.lower())
    # a half-life is counted in observations ("a half-life of 10.04 days"); a value named count is a count (stats)
    if key in ("lines", "tight", "loose", "neutral") or key.startswith("groups_") or "observations" in parts or any(p in ("days", "weeks", "years", "life", "count") for p in parts):
        return "count"
    # pct anywhere in the name is a percent: the server's pct_vs_avg and pct_change (the live gate, 21 Nov 2026,
    # refused "3.65 percent below the average" while pct_vs_avg was read as an amount in thousand barrels)
    if "percentile" in parts or "pct" in parts or key.endswith("_pct") or "percentile" in key:
        return "percent"
    return "amount"


def _blank_dates(text: str) -> str:
    return _ISO.sub(lambda m: " " * len(m.group()), text)


def _numbers(text: str):
    """Every run of digits in `text` (ISO dates already blanked): (written, start, end, the whole
    letters-and-digits token around it, whether it is glued to letters)."""
    for m in _DIGITS.finditer(text):
        tok = m.group().rstrip(",")
        start, end = m.start(), m.start() + len(tok)
        s, e = start, end
        while s > 0 and text[s - 1].isalnum():
            s -= 1
        while e < len(text) and text[e].isalnum():
            e += 1
        suffix = text[end:e].lower()
        glued = s < start or (bool(suffix) and suffix not in _ORDINAL)
        yield tok, start, end, text[s:e], glued


# Words too common to tie a number to a name: "Brent could fall to 500" has "to" beside its 500, as "up to 500" might
# in a title, and that must not make it the S&P 500's.
_PLAIN_WORDS = {"a", "an", "the", "to", "of", "at", "in", "on", "by", "for", "and", "or", "from", "with", "is", "was",
                "are", "be", "as", "up", "down", "over", "under", "than", "per", "its", "it", "this", "that"}


# The day a reading's own text gives as the start of what it counts, and the one place its year may be written. The
# record reading says "the data begin on 1990-01-05 and the condition could first be tested on 1994-12-30 ... it held
# in 25 episodes"; the live model wrote "has held in 25 episodes since 1994", true, and the bare year was sent back
# in 5 of the 11 live gate runs of 27 to 29 Dec 2026. Only after the noun of a count and "since": "the highest since
# 1994" and "has risen since 1994" say something no reading counted. The count starts on the day the condition
# could first be tested, where the text gives one, and else on the day the data begin: never on another day of the
# text ("the latest began on 2026-04-30" made "25 episodes since 2026" pass in the first form of this rule).
_TESTED_FROM = re.compile(r"\bcould first be tested on ((?:19|20)\d\d)-\d\d-\d\d")
_DATA_FROM = re.compile(r"\bThe data begin on ((?:19|20)\d\d)-\d\d-\d\d")
# A number stands before the noun: "for the most weeks since 1994" and "more times since 1994 than ever" passed in
# the first form of this rule, superlatives no reading counted (the tester's L1, 29 Dec 2026).
_SINCE_A_START = re.compile(r"\b\d[\d,]*\s+(?:episodes?|times|weeks)\s+since\s+$", re.I)
_COMPOUND = re.compile(r"\d+(?:[-,:]\d+)+|\d+-[A-Za-z]+")    # 3-2-1, 2027-01, 1,1, 2:1, 20-day
# segments.1.count, metric.crack_321_z, value_in_2021: a letter somewhere, so a decimal (92.94) is never one
_IDENT = re.compile(r"(?=[\w.]*[A-Za-z])[A-Za-z0-9]+(?:[._][A-Za-z0-9]+)+")
_WINDOW_AFTER = re.compile(r"[\s-]+(?:trading\s+)?(?:days?|weeks?|months?|years?|quarters?|observations?|sessions?)\b", re.I)
_YEAR_WORDS = {"in", "since", "during", "of", "for", "from", "between", "until", "each", "year", "years", "and", "with",
               "where", "when", "only"}
_RANGE_TO = r"\s*(?:to|through|and|\u2013|\u2014|-)\s*"
# A RANGE of years, and only a range, may also follow a word that says what a comparison takes in: "the five-year
# comparison covers 2021 to 2025 only" (a true first draft on EU gas storage, sent back in the release gate of
# 30 Dec 2026: the season look was new that day), or "are" ("the five years compared are 2021 to 2025"). Not "over"
# or "above": "over 2021 to 2025" reads as a quantity. And only where the range ends its phrase: at the end of the
# text, before punctuation or before a plain joining word. Anything else after it may be a unit, and a list of
# units is never whole ("covers 2021 to 2025 TWh of demand" passed a first form that named the units to refuse).
_RANGE_WORDS = {"covers", "covering", "cover", "covered", "spans", "spanning", "span", "spanned", "across", "compares", "comparing",
                "are", "were", "is"}
_SPAN_ENDS = re.compile(r"\s*(?:$|[.,;:()]|(?:only|inclusive|alone|the|and|so|in|for|as|when|which|with|each)\b)", re.I)
# ... and, but for "across", only of a thing that has years: one of these nouns stands before the word in its own
# sentence. Without it "Stocks were 2021 to 2025, so storage is tight." and "The build covers 2021 to 2025 for the
# week." passed, quantities said as a span (the tester's L1 on 31a7f99, 30 Dec 2026).
_HAS_YEARS = re.compile(r"\b(?:years?|comparison|range|period|window|span|seasons?|history)\b", re.I)


def _a_span_of_years(text: str, end: int) -> bool:
    """Does the range of years that starts with the year ending at `end` end its phrase (no unit can follow)?"""
    m = re.match(_RANGE_TO + r"(?:19|20)\d\d", text[end:end + 14])
    return bool(_SPAN_ENDS.match(text[end + (m.end() if m else 0):]))


def _year_position(text: str, start: int, end: int) -> bool:
    """A year where a year goes: after in, since, during, of, for, from, between, until, each, year(s), and, with,
    where, when, only; in brackets; before a colon; before its own value in a list ("2021 434,020", "2022 at
    431665.0"); after "the" and before a word ("the 2025 level"); or as either end of a range of years whose first
    end is itself in such a place ("in 2021 to 2025", "(2021 to 2025)", "the 2021-2025 range"); after "its", "their"
    or a name's 's and before a word ("its 2022 level", "PortWatch's 2022 mean"). Not after "to" or
    "reach": "rise to 2027" is a quantity, and so is "hit 2021 to 2025"."""
    m = re.search(r"((?:19|20)\d\d)" + _RANGE_TO + r"$", text[max(0, start - 14):start])
    if m:   # the second end of a range: it stands where the first end stands
        first = max(0, start - 14) + m.start(1)
        return _year_place(text, first, first + 4, range_after=True)
    return _year_place(text, start, end, range_after=bool(re.match(_RANGE_TO + r"(?:19|20)\d\d\b", text[end:end + 14])))


_IS_SHORTENED = {"it", "that", "there", "here", "what", "who", "he", "she", "this", "where", "how", "let"}


def _year_place(text: str, start: int, end: int, range_after: bool = False) -> bool:
    before = re.search(r"([A-Za-z]+)\W*$", text[max(0, start - 20):start])
    word = before[1].lower() if before else ""
    if word in _YEAR_WORDS or re.search(r"\(\s*$", text[max(0, start - 3):start]):
        return True   # ... or in brackets: "424155.0 thousand barrels (2025)", "(2021 to 2025)"
    if range_after:   # "the 2021-2025 range", "424155.0 to 448054.0 thousand barrels, 2021 to 2025", "covers 2021 to 2025"
        of_years = word == "across" or bool(_HAS_YEARS.search(re.split(r"[.!?;]", text[max(0, start - 70):start])[-1]))
        return (word == "the" or (word in _RANGE_WORDS and of_years and _a_span_of_years(text, end))
                or bool(re.search(r",\s*$", text[max(0, start - 3):start])))
    if re.match(r"\s*[(:]", text[end:end + 3]):
        return True   # "2025 (424,155)", "2025: 424,155"
    if re.match(r" (?:at )?\d[\d,]*(?:\.\d+)?(?![\d.]|\s*(?:%|percent))", text[end:end + 20]):
        return True   # a year before its own value in a list: "2021 434,020", "2022 at 431665.0"
    # ... or after a possessive, which stands where "the" stands: "its 2022 level", "PortWatch's 2022 mean". The second
    # is the data server's own wording in the signals reading, and the release gate's case week_watch was sent back
    # for it (30 Dec 2026; the tester found the cause). Not after a shortened "is": "it's 2022 barrels" names no owner.
    lead = text[max(0, start - 20):start]
    owner = re.search(r"([A-Za-z]+)\+?['\u2019]s\s+$", lead)      # "PortWatch's", "OPEC+'s"
    owned = (word in ("the", "its", "their") or bool(owner and owner[1].lower() not in _IS_SHORTENED)
             or bool(re.search(r"[A-Za-z]s['\u2019]\s+$", lead))                # "the countries' 2022 level"
             or bool(re.search(r"\b(?:its|their)\s+own\s+$", lead, re.I)))       # "its own 2022 level"
    return owned and bool(re.match(r" [A-Za-z]", text[end:end + 2]))


def _signed_at(text: str, start: int) -> bool:
    """A sign written right before the number, not a hyphen of a term ("-2" in "of -2", not the 2 of "3-2-1")."""
    return start > 0 and text[start - 1] in "+-\u2212" and (start < 2 or not text[start - 2].isalnum())


def _beside(text: str, start: int, end: int) -> tuple[str, ...]:
    """The word right before text[start:end] and the two right after it, lowercased, a plural folded to its singular
    ("days" is "day"), a hyphen read as a space ("an 18-series watchlist"); "" for none or a plain word."""
    before = re.search(r"([A-Za-z][A-Za-z&']*)[.\s]*$", text[max(0, start - 40):start])
    after = re.match(r"[\s-]*([A-Za-z][A-Za-z&']*)(?:[\s-]+([A-Za-z][A-Za-z&']*))?", text[end:end + 60])
    words = [before[1] if before else ""] + ([after[1], after[2] or ""] if after else ["", ""])

    def fold(w: str) -> str:
        w = w.lower().strip("'")
        return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
    return tuple("" if fold(w) in _PLAIN_WORDS else fold(w) for w in words)


# "13 and 52 weeks", "13 or 52 weeks": the second of two spans that share their noun, and the words a span follows
_OF_THE_LAST = re.compile(r"\s+(?:out\s+)?of\s+the\s+(?:last|past)\s+(\d+)")
_JOINED_SPAN = re.compile(r"-?\s+(?:and|or)\s+(\d+)")      # "13 and 52 weeks", "13- and 52-week changes"
# before two spans that are both joined to their noun by a hyphen: "on a 13- or 52-week view" (the tester, 2 Jan 2027)
_A_SPAN = re.compile(r"\b(?:a|an|its|their|this|that|these|those)\s+$", re.I)
_SPAN_BEFORE = re.compile(r"\b(?:than|of|over|on|across|from|in|both|last|past|against|versus|vs|for|stood|seen|were|was|the)\s+$", re.I)
# ("lower than 13 and 52 weeks ago (a change of -12.2 million barrels)": an opening bracket ends the clause too; that
# draft was sent back for its 13 in the paid check of 2 Jan 2027, by the form released that morning)
_SPAN_AFTER = re.compile(r"(?:\s+(?:ago|earlier|before|back|prior))?\s*(?:[.,;:()]|$)", re.I)


@dataclass
class Pool:
    """Everything the tools returned that the prose may quote."""

    amounts: list[float] = field(default_factory=list)
    percents: list[float] = field(default_factory=list)
    counts: list[float] = field(default_factory=list)
    percentiles: list[float] = field(default_factory=list)  # a subset of percents: ranks, for the high/low rule
    dates: set[dt.date] = field(default_factory=set)
    # the periods of quarterly series, by their first day: written as the quarter ("2026Q4", in `tokens`), not as a date
    quarters: dict[dt.date, str] = field(default_factory=dict)
    # The figures the data gives FOR a year of a yearly series (ids ending .A), by that year ("2026"), and for a
    # month of a monthly one (.M), by that month as the data counts it ("2026-11"). A value for 2026 is dated
    # 2026-01-01 and may be written "105.64 mb/d for 2026": the year passes only beside a figure that is ITS OWN
    # (`_tied`). Until 26 Dec 2026 a year could not be written at all: seven of the 29 public questions whose draft
    # was sent back that week for "a number no tool returned" had written this, and went out as "the annual figure
    # dated 2026-01-01".
    period_values: dict[str, list[float]] = field(default_factory=dict)
    # ... and the change that is measured FROM a period: said of that period only as its base, after "against", "from"
    # or "since" ("rose 0.12 against 2025"; never "rose 0.12 in 2025", when it rose in 2026)
    period_bases: dict[str, list[float]] = field(default_factory=dict)
    # The releases a cited calendar lists: (day, "HH:MM", the words that name the release). A time is written only
    # after the release it belongs to and beside its day (`_clock_problems`). Until 26 Dec 2026 "at 15:30 UTC" was
    # refused for its 15 and its 30: eight of the same 29 questions, and the largest single cause.
    events: list[tuple[str, str, frozenset[str]]] = field(default_factory=list)
    names: set[str] = field(default_factory=set)    # plain numbers that are part of a name or of code-written text
    # ... and the words beside each in the text it came from: a name's number may be written only beside one of them
    # ("S&P 500", "No. 2 heating oil"), never on its own ("Brent could fall to 500": the adversary's L1, 24 Nov 2026)
    name_words: dict[str, set[str]] = field(default_factory=dict)
    # "4 of the last 5" in a returned text: the two numbers, as written, and the names its sentence holds before them
    # ("Follows Brent: on 4 of the last 5 days"): written again only in a sentence that holds one of those names
    of_the_last: dict[tuple[str, str], set[str]] = field(default_factory=dict)
    pctl_names: set[str] = field(default_factory=set)  # the 95 of a key p95: written only as an ordinal, "the 95th"
    terms: set[str] = field(default_factory=set)       # compound terms of names and ids: 3-2-1, 2027-01, 1,1, 20-day
    idents: set[str] = field(default_factory=set)      # key-like identifiers: segments.1.count, value_in_2021
    key_numbers: set[str] = field(default_factory=set)  # plain numbers of keys and ids: a window, written with its noun
    key_years: set[str] = field(default_factory=set)    # years of keys and ids: written only where a year goes
    # years of the days a reading's own text gives as the start of what it counts ("the condition could first be
    # tested on 1994-12-30"): written only as "episodes since 1994" (`_SINCE_A_START`)
    start_years: set[str] = field(default_factory=set)
    signed: set[str] = field(default_factory=set)        # numbers a name writes with a sign: the -2 and +2 of a scale
    tokens: set[str] = field(default_factory=set)   # names that mix letters and digits: M12, PF4
    hyphens: set[str] = field(default_factory=set)  # whole numbers of a hyphenated term of a text: the 12 of 12-month
    phrases: set[tuple[str, str]] = field(default_factory=set)  # a server text's parameters: ("week", "46") of week=46
    # entries of `tagged` that code converted (thousand to million barrels): by entry, not by value, since a server
    # report's own million-barrel figure has the same value as code's conversion and is not one
    converted: set[int] = field(default_factory=set)
    # entries of `tagged` that are a window or a count of the data (years, observations, a lookback): with a noun only
    metas: dict[int, str] = field(default_factory=dict)
    # entries of `tagged` that are a change's base value (a fact's base_value and code's million-barrel figure of it),
    # with its own date: quotable with that date or none (`_base_problem`)
    bases: dict[int, set[dt.date]] = field(default_factory=dict)
    # the dates of the data itself: each fact's latest and base dates, each spread's and reading's period (not a date
    # in a text, not a date a tool was asked for): the only dates a base value is held against (`_base_problem`)
    data_dates: set[dt.date] = field(default_factory=set)
    # the words of the facts' own names (WTI, spot, Cushing, ending, stocks ...): the subject a plain dated level of a
    # base value is written with (`_base_problem`)
    fact_words: set[str] = field(default_factory=set)
    units: str = ""                                 # units and labels of everything cited, normalised
    # every quotable number with its kind and its unit: the unit a tool gave it, "percent" for a percent, "1" for a
    # number with none (a z-score, a correlation), None where code does not know it (a reading of mixed units)
    tagged: list[tuple[float, str, str | None]] = field(default_factory=list)

    def period(self, d: dt.date | None, quarterly: bool) -> None:
        """A period of the data itself: a date the prose may write, or for a quarterly series a quarter."""
        if d is None:
            return
        if quarterly:
            self.quarters[d] = quarter_label(d)
            self.tokens.add(quarter_label(d))
        else:
            self.dates.add(d)
        self.data_dates.add(d)

    def figures_for(self, d: dt.date | None, yearly: bool, monthly: bool, values, measured_from=()) -> None:
        """The figures the data gives for the period that starts on `d`, of a yearly or a monthly series: kept by the
        year ("2026") or by the month ("2026-11"), the only forms such a period may take besides its date.
        `measured_from`: changes that start at this period and end at a later one."""
        if d is None or not (yearly or (monthly and d.day == 1)):
            return
        label = str(d.year) if yearly else f"{d:%Y-%m}"

        def numbers(xs) -> list[float]:
            return [float(v) for v in xs if isinstance(v, (int, float)) and not isinstance(v, bool)]
        self.period_values.setdefault(label, []).extend(numbers(values))
        self.period_bases.setdefault(label, []).extend(numbers(measured_from))

    def put(self, value: float, kind: str, unit: str | None) -> None:
        """kind "any": a number of a code-written text, whose kind is not known either ("the 253.00 line", "all 12
        months"): it may be quoted as an amount, a percent or a count."""
        if kind != "any":
            {"count": self.counts, "percent": self.percents, "amount": self.amounts}[kind].append(value)
        self.tagged.append((value, kind, "percent" if kind == "percent" else unit))

    def add(self, key: str, value: float, unit: str | None = None) -> None:
        kind = _kind(key)
        self.put(value, kind, unit)
        if kind == "percent" and "percentile" in key:
            self.percentiles.append(value)

    def text(self, *parts: str) -> None:
        joined = " ".join(parts)
        for d in _ISO.findall(joined):
            try:
                self.dates.add(dt.date.fromisoformat(d))
            except ValueError:
                pass
        blanked = _blank_dates(joined)
        self._shapes(blanked)
        for m in re.finditer(r"(?<![\d.,])(\d+) of the (?:last|past) (\d+)(?![\d.,]*\d)", blanked):
            lead = re.split(r"(?<=[.!?;])\s+", blanked[:m.start()])[-1]
            self.of_the_last.setdefault((m[1], m[2]), set()).update(re.findall(r"(?<=[a-z,:;] )[A-Z][a-z]{2,}\b", lead))
        for tok, start, end, whole, glued in _numbers(blanked):
            if glued:
                self.tokens.add(whole)
                continue
            self.names.add(tok)
            self.name_words.setdefault(tok, set()).update(w for w in _beside(blanked, start, end) if w)
            if _signed_at(blanked, start):
                self.signed.add(tok)

    def _shapes(self, text: str) -> None:
        self.terms |= {m.lower() for m in _COMPOUND.findall(text)}
        self.idents |= {m.lower() for m in _IDENT.findall(text) if any(c.isdigit() for c in m)}

    def ids(self, *parts: str) -> None:
        """Series ids, reading keys and value keys: their dates and their letter-and-digit names (M12) may be written,
        never a bare number of theirs. Until 24 Nov 2026 every number in them was a name, so "WTI could reach 2027"
        passed on the id NYMEX.WTI.2027-01.D and "Henry Hub will reach 95" on the key p95 (the adversary's L1)."""
        joined = " ".join(parts)
        for d in _ISO.findall(joined):
            try:
                self.dates.add(dt.date.fromisoformat(d))
            except ValueError:
                pass
        blanked = _blank_dates(joined)
        self._shapes(blanked)
        for tok, _, _, whole, glued in _numbers(blanked):
            if glued:
                self.tokens.add(whole)
            elif re.fullmatch(r"(?:19|20)\d\d", tok):
                self.key_years.add(tok)
            else:
                self.key_numbers.add(tok)

    def named(self, clean: str, start: int, end: int, tok: str) -> bool:
        """Is the number at clean[start:end] written as part of a name a tool returned, and not as a quantity? A key's,
        an id's or a title's number may be written only in the shapes a name takes:
          - inside the same compound term or key ("the 3-2-1 crack", "2027-01 delivery", "GARCH(1,1)", "the 20-day",
            "segments.1.count", "value_in_2021");
          - a percentile point of the reading (key p95) as an ordinal: "the 95th percentile", "the 10th and 90th";
          - a key's window with its noun: "the latest 90 observations";
          - a key's year where a year goes: "in 2023", "2025 (424,155)";
          - a number a name writes with a sign, with that sign: "a scale of -2 to +2";
          - beside a word that stood beside it in the name: "the S&P 500", "No. 2 heating oil".
        Never alone: "Henry Hub will reach 95", "WTI could reach 2027", "Brent could fall to 500" (the adversary's L1,
        24 Nov 2026: every number of a key, an id or a title had been a name that passed anywhere without a unit)."""
        for pat, known in ((_COMPOUND, self.terms), (_IDENT, self.idents)):
            for m in pat.finditer(clean):
                if m.start() <= start and end <= m.end() and m.group().lower() in known:
                    return True
        if tok in self.pctl_names and re.match(r"(?:st|nd|rd|th)\b", clean[end:end + 3], re.I):
            return True
        if tok in self.key_numbers and _WINDOW_AFTER.match(clean[end:end + 32]):
            return True
        if tok in self.key_years and _year_position(clean, start, end):
            return True
        if tok in self.signed and _signed_at(clean, start):
            return True
        words = self.name_words.get(tok)
        if words and words & set(_beside(clean, start, end)):
            return True
        # "below their levels of 13 and 52 weeks ago": two spans of a text ("on 13 weeks and on 52 weeks") that share
        # their noun. The first number stands beside "and", not beside "weeks", and was "a number no tool returned"
        # in 7 drafts of the release gates of 30 Dec 2026 to 1 Jan 2027 (idea 568). The form it must fit: after a
        # word a span follows ("than", "of", "over", ...), joined by "and" or "or" to another number of a name, with
        # a word both stood beside right after that one, and the clause ends there or after "ago", "earlier",
        # "before", "back". "Brent could fall to 13 and 52 weeks later ..." does not fit, nor "a low of 13 and 52
        # weeks later recovered", "a total of 13 and 52 weeks of demand", "a price of 13 and 52 weeks ago was
        # lower" (the tester, 1 and 2 Jan 2027).
        # "on 4 of the last 5 days": a count of a returned text that stands between two plain words there, so no
        # word stood beside it that it could be written beside. The Oman curve reading's own sentence was sent back
        # for its 4, copied word for word too (the release gate of 2 Jan 2027; idea 572). Written again only as the
        # text has it: the same two numbers, "of the last" or "of the past" between them, after the second a word
        # that stood beside it there, and in a sentence that holds a name the text's own sentence held before the
        # pair: the count is of days the curve followed BRENT, and "M1 fell on 4 of the last 5 days" is another
        # count (the tester's early look).
        counted = _OF_THE_LAST.match(clean[end:end + 40])
        names = self.of_the_last.get((tok, counted[1])) if counted else None
        if names is not None:
            at = end + counted.start(1)
            here = re.split(r"(?<=[.!?;])\s+", clean[:start])[-1] + re.split(r"(?<=[.!?;])\s", clean[start:])[0]
            return (_beside(clean, at, at + len(counted[1]))[1] in (self.name_words.get(counted[1]) or set())
                    and (not names or any(re.search(rf"\b{re.escape(n)}\b", here) for n in names)))
        joined = _JOINED_SPAN.match(clean[end:end + 24])
        other = self.name_words.get(joined[1]) if joined and words else None
        hyphens = bool(joined) and clean[end] == "-" and clean[end + joined.end(1):].startswith("-")
        if other and (_SPAN_BEFORE.search(clean[max(0, start - 16):start]) or hyphens and _A_SPAN.search(clean[max(0, start - 16):start])):
            at = end + joined.start(1)
            noun = re.match(r"[\s-]*[A-Za-z]+", clean[at + len(joined[1]):])
            # ("13- and 52-week changes": with BOTH numbers joined by a hyphen the two are one word with the noun,
            # and what follows is the thing the spans are of. With the second hyphen alone "Brent was 13 and
            # 52-week lows followed" passed: the tester's early look, 2 Jan 2027)
            return (_beside(clean, at, at + len(joined[1]))[1] in words & other and noun is not None
                    and (hyphens or bool(_SPAN_AFTER.match(clean[at + len(joined[1]) + noun.end():]))))
        return False

    def context(self, text: str, quotable: bool = True) -> None:
        """A reading's or a spread's code-written text: its dates and its letter-and-digit names (M12) may be
        written; a plain number in it is an AMOUNT and takes the money, percent, scale and per-unit tests like any
        value. Until 21 Nov 2026 such a number was a name and skipped them ("Gasoline stocks were 0.19 million
        barrels" passed on 0.19 dollars a gallon from a report's text: the adversary). A server reading's text
        gives no numbers at all (`quotable` False): every number it holds is also one of its values."""
        for d in _ISO.findall(text):
            try:
                self.dates.add(dt.date.fromisoformat(d))
            except ValueError:
                pass
        self.start_years |= set(_TESTED_FROM.findall(text) or _DATA_FROM.findall(text))
        # A whole number that is part of a hyphenated term of the text ("12-month roll yield", "3-2-1") may be
        # written the same way, hyphenated. Not a digit of a decimal (the 8 of "1.8-sigma"), and not the number on
        # its own: "fell by 8 million barrels" passed on that 8 until the adversary's round 3 (21 Nov 2026).
        for m in re.finditer(r"(?<![\d.,])\b(\d+)(?=-[A-Za-z0-9])", _blank_dates(text)):
            self.hyphens.add(m[1])
        # A server text's parameters ("week=46") may be written as the phrase they are: "week=46", "week 46", "the
        # 46th week" (the adversary's P11, 23 Nov 2026: the seasonal reading's own first sentence, quoted back, was
        # refused on its week number). Only as that phrase: as a bare name, 46 passed in "fallen for 46 weeks", "a
        # 46-week low", "46 below their average" (the adversary, 24 Nov 2026). Not the whole part of a decimal:
        # x=3.41 names nothing.
        if not quotable:
            self.phrases |= {(k.replace("_", " "), n) for k, n in re.findall(r"\b([a-z_]+)=(\d+)(?!\.?\d)", _blank_dates(text))}
        # A delivery month written in the text ("the 2027-01 futures spread") is a name, as it is in an id: its year
        # and its month are not quantities. Until 22 Dec 2026 they were quotable like any number of the text, and
        # with a futures spread or an arbitrage cited "WTI could reach 2027 dollars a barrel" passed (the builder's
        # probe while writing the survey reading, whose text for that reason writes no month at all).
        blanked = _blank_dates(text)
        months = [m.span() for m in _DELIVERY_MONTH.finditer(blanked)]
        self.terms |= {blanked[a:b] for a, b in months}
        for tok, start, end, whole, glued in _numbers(blanked):
            if glued:
                self.tokens.add(whole)
            elif any(a <= start and end <= b for a, b in months):
                continue
            elif quotable:
                try:
                    self.put(_parse(tok)[0], "any", None)   # neither its kind nor its unit is known: the text mixes them
                except ValueError:
                    pass

    def label(self, *parts: str) -> None:
        # the same word reader as the unit rule, so a unit inside punctuation counts: "($/bbl;" is dollars per barrel
        text = " ".join(parts).replace("_", " ")
        self.units += " " + unit_key(text) + " " + " ".join(_unit_words(text))


def pool_of(answer: DeskAnswer) -> Pool:
    answer = _normal_answer(answer)
    p = Pool()
    for f in answer.facts:
        for which, x in (("latest", f.latest_value), ("base", f.base_value), ("change", f.change_abs)):
            if x is not None:
                p.put(x, "amount", f.units)
                if which == "base" and f.base_period is not None:
                    p.bases.setdefault(len(p.tagged) - 1, set()).add(f.base_period)
                # the year-ago level and the change may be written in million barrels, as the latest may (`also`):
                # code converts all three (24 Nov 2026; the sweep's us_crude_yoy send-back, "427.58")
                for name, conv in also_in(f.units or "", x).items():
                    p.put(conv, "amount", name.replace("_", " "))
                    p.label(name)
                    p.converted.add(len(p.tagged) - 1)
                    if which == "base" and f.base_period is not None:
                        p.bases.setdefault(len(p.tagged) - 1, set()).add(f.base_period)
        if f.change_pct is not None:
            p.put(f.change_pct, "percent", None)
        if f.lookback_days is not None:
            p.put(f.lookback_days, "count", None)
            p.metas[len(p.tagged) - 1] = "lookback_days"
        for d in (f.latest_period, f.base_period):
            p.period(d, is_quarterly(f.series_id))
        # for a yearly or a monthly series, what each of its two periods holds: its level (and code's million-barrel
        # figure of it), and the change between the two, which is said of either end ("rose 0.12 against 2025")
        between = [f.change_abs, f.change_pct]
        for d, level, later in ((f.latest_period, f.latest_value, True), (f.base_period, f.base_value, False)):
            if level is not None:
                p.figures_for(d, is_annual(f.series_id), is_monthly(f.series_id),
                              [level, *also_in(f.units or "", level).values(), *(between if later else [])],
                              measured_from=[] if later else between)
        p.fact_words |= set(re.findall(r"[a-z]+", f.name.lower()))
        for k, v in f.also.items():          # million_barrels, million_barrels_per_day
            p.put(v, "amount", k.replace("_", " "))
            p.converted.add(len(p.tagged) - 1)
        # A number in a unit is part of the unit's name: "degree days (°F, base 65)". Written with the unit it was
        # refused as a number no tool returned, which no answer about the weather series could get past (found when
        # the first weather case was recorded, 22 Dec 2026). As any name's number it passes only beside its own words.
        p.text(f.name, f.units)
        p.ids(f.series_id)
        p.label(f.units, f.name, " ".join(f.also))
    for s in answer.spreads:
        for x in (s.value_a, s.value_b, s.spread):
            p.put(x, "amount", s.units)
        for k, v in s.extras.items():
            p.add(k, v, s.units)
        p.period(s.period, all_quarterly([s.series_a, s.series_b]))
        p.figures_for(s.period, all_annual([s.series_a, s.series_b]), all_monthly([s.series_a, s.series_b]),
                      [s.value_a, s.value_b, s.spread])
        p.text(s.name_a, s.name_b, s.note, s.units)
        p.ids(s.series_a, s.series_b)
        p.context(s.context)
        p.label(s.units, s.name_a, s.name_b)
    for r in answer.readings:
        for k, v in r.values.items():
            p.add(k, v, r.value_units.get(k))   # no entry: a reading of mixed units, its unit is not known
            if k.lower().split(".")[-1] in _META_KEYS:
                p.metas[len(p.tagged) - 1] = k.split(".")[-1]
            # a value in thousand barrels may be written in million barrels, as a fact's may (`also`): code converts,
            # so "about 417.8 million barrels" for 417,797 thousand is checked against 417.797 (the adversary's P11)
            for name, conv in also_in(r.value_units.get(k) or "", v).items():
                p.put(conv, "amount", name.replace("_", " "))
                p.label(name)
                p.converted.add(len(p.tagged) - 1)
            # a window of N years may be written in months ("over 36 months", the adversary)
            if k.lower().split(".")[-1] in ("years", "lookback_years") and float(v).is_integer():
                p.put(12 * v, "count", None)
                p.metas[len(p.tagged) - 1] = "months"
            # a percentile point named p95 or p5 is written "the 95th percentile": its number is part of its name
            q = re.fullmatch(r"(?:.*\.)?p(\d{1,2})", k)
            if q:
                p.pctl_names.add(q[1])
        p.period(r.period, all_quarterly(r.series_ids))
        _reading_figures(p, r)
        p.events += [(day, at, _event_words(label, category)) for day, at, label, category in _CALENDAR_EVENT.findall(r.context or "")]
        p.text(r.title, r.note, r.counter, r.units)
        p.ids(r.key, " ".join(r.series_ids), " ".join(r.values))
        # A record's and a balance's text is read as a server reading's is: no number in it may be quoted on the
        # text's word alone. In a quotable text a number is of ANY kind, so the record's "-1.82%" passed as "fell 1.82
        # dollars a barrel" and its share of 40 as "WTI was at 40 dollars" (an independent review, 19 Dec 2026).
        # A survey reading's text (readings.survey_breakeven, survey_forecast) is read the same way: every number in
        # it is one of its values, and its counts are counts ("the 118 forecasts" passed as "WTI could rise by 118
        # dollars" while the text was quotable: the builder's own probe, 21 Dec 2026).
        p.context(r.context, quotable=r.request is None and r.key.split(":", 1)[0] not in ("record", "balance", "survey"))
        # the units a quoted number may carry: the reading's own. A server reading's text never adds to them; the
        # Librarian's own readings of mixed units (watch, evidence) state their units in their text, which stays.
        p.label(r.units, r.title, r.note, " ".join(r.values), "" if r.request else r.context)
    return p


def _rounds_to(value: float, written: float, decimals: int) -> bool:
    """Is `written` a valid rounding of `value` to the decimals it was written with? Signs are not
    compared here: "down 5.37" is a fall of 5.37, and the direction rule reads the word."""
    return abs(abs(value) - abs(written)) <= 0.5 * 10 ** -decimals + 1e-9


def _quotes(value: float, written: float, decimals: int) -> bool:
    """Is this number in the prose a quotation of that signed value? Stricter than `_rounds_to` for
    small whole numbers, so the 7 in "7 days" is not taken for a change of 7.10."""
    if decimals == 0 and abs(value) < 100:
        return abs(abs(value) - abs(written)) < 1e-9
    return _rounds_to(value, written, decimals)


def _parse(tok: str) -> tuple[float, int]:
    raw = tok.replace(",", "")
    return float(raw), (len(raw.split(".")[1]) if "." in raw else 0)


@dataclass
class Written:
    """The unit the prose puts on a number: "417,797 thousand barrels", "$3.81 a gallon", "1.38%"."""
    currency: str = ""     # dollars, cents, euros, pounds, or another country's dollars
    scale: str = ""        # thousand, million, billion
    noun: str = ""         # barrel, gallon, tonne, contract, rig, btu, cubic
    per: str = ""          # per barrel, per gallon, per day, per tonne, per btu
    pct: bool = False

    def any(self) -> bool:
        return bool(self.currency or self.scale or self.noun or self.per) or self.pct

    def words(self) -> str:
        parts = ([self.currency] if self.currency else []) + ([self.scale] if self.scale else []) + ([self.noun] if self.noun else [])
        return " ".join(parts + ([f"per {self.per}"] if self.per else []) + (["percent"] if self.pct else []))


_SCALES = {"thousand", "million", "billion", "trillion"}
_CURRENCY = {"dollars", "dollar", "cents", "cent", "euros", "euro", "eur"}
_NOUNS = {"barrel", "gallon", "tonne", "contract", "rig", "btu", "cubic"}
_PER_NOUNS = {"barrel", "gallon", "tonne", "day", "btu", "mwh", "therm"}


def _currency_of(unit: str) -> str:
    head = " ".join(_unit_words(unit)).partition(" per ")[0].split()
    return next((_CURRENCY_OF[w] for w in head if w in _CURRENCY_OF), "")


def _unit_words(text: str) -> list[str]:
    """The words of a unit, normalised as unit_key normalises a unit: barrels -> barrel, USD -> dollars, mb -> million
    barrel, "/" -> per."""
    out = []
    for w in re.findall(r"[a-z]+|/|%|[$€£]", text.lower()):
        out += (_SIGNS.get(w) or _UNIT_WORDS.get(w, w)).split() if w != "/" else ["per"]
    return out


# Units written glued to a number: 95.7mb/d, 417,797bbl, 5,576kb/d, 1.2bn, 30k (the adversary, round 5)
_SUFFIX = {"mb": "million barrel", "kb": "thousand barrel", "b": "barrel", "bbl": "barrel", "bbls": "barrel",
           "bpd": "barrel per day", "kbd": "thousand barrel per day", "mbd": "million barrel per day",
           "kt": "thousand tonne", "t": "tonne", "mt": "tonne", "bcf": "billion cubic", "tcf": "trillion cubic",
           "mmbtu": "million btu", "k": "thousand", "m": "million", "mn": "million", "mln": "million",
           "bn": "billion", "pct": "percent"}


_CURRENCY_PREFIX = {"USD": "dollars", "EUR": "euros", "GBP": "pounds"}

# EIA writes M for a thousand and MM for a million (Mbbl, MMbbl, Mb/d); IEA's and OPEC's mb/d is a million. Case
# decides, so these are read as written, before anything is lowercased (the adversary, 24 Nov 2026: "417.8 Mbbl"
# passed on the million-barrel figure code converts to, while it says 417.8 thousand barrels).
_CASED = {"MMbbl": "million barrel", "MMbbls": "million barrel", "MMBbl": "million barrel", "MMb": "million barrel",
          "MM": "million", "Mbbl": "thousand barrel", "Mbbls": "thousand barrel", "MBbl": "thousand barrel",
          "Mb": "thousand barrel", "kbbl": "thousand barrel", "kbbls": "thousand barrel"}


def glued_suffix(tok: str, whole: str) -> str:
    """The letters glued AFTER a number ("mb" of 95.7mb), "" when there are none (M1, USD97.72: letters before)."""
    i = whole.find(tok)
    return whole[i + len(tok):] if i >= 0 else ""


# A currency written before the number, with or without a space: "USD 65.93", "EUR 65.93", "$ 65.93" are money as
# "$65.93" is. Until 24 Nov 2026 only "$" right before the number and USD glued to it were read, so "Henry Hub trades
# at USD 65.93" passed on a percentile of 65.93 (the adversary's L2).
_CURRENCY_BEFORE = re.compile(r"(?:\b(?P<word>usd|eur|gbp|us\$|(?:c|ca|a|au|nz|hk|s)\$|dollars?|euros?|sterling)|"
                              r"(?P<sign>[$€£]))\s*$", re.I)
_WORD_CURRENCY = {"usd": "dollars", "us$": "dollars", "dollar": "dollars", "dollars": "dollars", "eur": "euros",
                  "euro": "euros", "euros": "euros", "gbp": "pounds", "sterling": "pounds"}


def _currency_before(clean: str, start: int) -> str:
    """The currency written right before the number, with or without a space: "USD 65.93", "€ 65.93", "£65.93",
    "$65.93" (the adversary's L2 and LF2). Another country's dollar ("C$ 65.93") is a currency of its own: it fits no
    series here."""
    m = _CURRENCY_BEFORE.search(clean[max(0, start - 12):start])
    if not m:
        return ""
    if m["sign"]:
        return _SIGNS[m["sign"]]
    word = m["word"].lower()
    return _WORD_CURRENCY.get(word) or f"{word[:-1].upper()} dollars"


def written_unit(clean: str, start: int, end: int, whole: str, suffix: str = "") -> Written:
    """What unit, if any, the prose writes on the number at clean[start:end]: letters glued after it (`suffix`),
    then the words right after it up to the next comma, bracket or full stop, and a currency sign or USD before it."""
    w = Written(currency=_currency_before(clean, start) or _CURRENCY_PREFIX.get(whole[:3].upper(), ""))
    after = clean[end + len(suffix):end + len(suffix) + 48]
    tail = re.split(r"[,;:()\[\]]|\.(?:\s|$)", after)[0]
    first = re.match(r"(\s*)([A-Za-z]+)(?![A-Za-z0-9])", tail)
    if first and first[2] in _CASED:
        tail = first[1] + _CASED[first[2]] + tail[first.end():]
    head = (_CASED.get(suffix) or _SUFFIX.get(suffix.lower(), suffix.lower())).split() if suffix else []
    words, i = [_UNIT_WORDS.get(x, x) for x in head] + _unit_words(tail), 0
    if words[:1] == ["%"] or words[:1] == ["percent"] or words[:2] == ["per", "cent"] or words[:2] == ["percentage", "points"]:
        w.pct = True
        return w
    while i < len(words) and words[i] in _SCALES:
        w.scale, i = words[i], i + 1
    if i < len(words) and words[i] in _CURRENCY:
        w.currency, i = w.currency or _CURRENCY_OF.get(words[i], "dollars"), i + 1
    if i < len(words) and words[i] in _NOUNS:
        w.noun, i = words[i], i + 1
        if i < len(words) and words[i] == "feet":
            i += 1
    if i + 1 < len(words) and words[i] in ("per", "a", "an"):
        rest = [x for x in words[i + 1:i + 3] if x not in _SCALES]
        if rest and rest[0] in _PER_NOUNS:
            w.per = rest[0]
    elif w.noun and i < len(words) and words[i] == "daily":    # "5,576 thousand barrels daily", not "748 daily values"
        w.per = "day"
    return w


def fits(w: Written, unit: str | None) -> bool:
    """Can a value in `unit` be written with the unit `w`? A value of unknown unit (None) can: that is the rule as
    it stood before 21 Nov 2026, and stays so for readings whose values mix units."""
    if unit is None:
        return True
    if unit == "percent":
        return w.pct and not (w.currency or w.scale or w.noun or w.per)
    u = " ".join(_unit_words(unit))
    head, _, per = u.partition(" per ")
    if w.pct:
        return "percent" in u or "%" in u
    # the currency must be the value's own: dollars are not euros ("EUR 3.10 per million Btu" for a dollar price),
    # cents are not dollars, and another country's dollar is neither
    if w.currency and w.currency != _currency_of(unit):
        return False
    if w.scale and w.scale not in head.split():
        return False
    if w.noun and w.noun not in head.split():
        return False
    # A count of people is TSA's count of people screened a day: "2,608,990 a day" says the series' own rate (the
    # live answer of 27 Dec 2026: that draft was sent back, and the next one wrote "2519098.57 persons a day").
    if w.per and w.per not in per.split() and not (w.per == "day" and u in ("persons", "person", "people")):
        return False
    # Writing the measure ("barrels") commits to the whole unit: a value in Thousand Barrels written as "417,797
    # barrels" is a thousandfold error, and one in Thousand Barrels per Day written as "5,576 thousand barrels"
    # turns a rate into a stock (the adversary's held-out U06 and U10). A bare currency ("89.53 dollars" for a
    # price per barrel) commits to less, and stays allowed.
    if w.noun and set(head.split()) & _SCALES - {w.scale}:
        return False
    if w.noun and per and not w.per:
        return False
    return True


_DELIVERY_MONTH = re.compile(r"(?<![\w.-])(?:19|20)\d\d-(?:0[1-9]|1[0-2])(?![\w-])")


def _contract_month(clean: str, start: int, end: int, unit: Written, pool: Pool) -> bool:
    """Is the number at clean[start:end] part of a delivery month a tool returned ("2027-12", from a series id or a
    title), with nothing after it but the word contract? "The 2027-12 contract" names a contract; it does not count
    twelve of them. `written_unit` reads "contract" as the unit of a position ("12 contracts"), and a number
    written with a unit is never a name, so that phrase was refused for every futures reading ("2027", "12": the
    builder's probe of the survey reading, 21 Dec 2026). Only this shape passes: a month no tool returned, a
    currency, a scale ("million contracts") or a rate ("contracts per day") with it, or "12 contracts" on its own,
    are judged as before. (A percent never comes with the noun: `written_unit` reads it first and stops.)"""
    if unit.noun != "contract" or unit.currency or unit.scale or unit.per:
        return False
    return any(m.start() <= start and end <= m.end() and m.group() in pool.terms for m in _DELIVERY_MONTH.finditer(clean))


# ---- true forms the check could not read (26 Dec 2026) ---------------------------------------------------------------
# A reader of the question log (why.py) showed that a third of the public answers of 23 to 26 Dec 2026 had a draft sent
# back, most for "numbers that match no value", and that in 22 of those 29 questions the draft had written a TRUE thing
# in a form this module could not read: a time of day the calendar gave, the year of a yearly figure, a figure measured
# in days, a weekday beside its own date. The answer that went out was the poorer one ("the annual figure dated
# 2026-01-01"; days of cover with no figure at all; "positions as of 2026-12-30" for the positions of 2026-12-28, which
# passed). Each form is now read, and each is held BY CODE TO THE THING IT STANDS WITH: a year to the figure the data
# gives for that year, a time to the release it is written after and to its day, a weekday to the date right beside
# it. The first form of these rules held each to the answer as a whole (a year that was the period of SOME yearly
# series, a time the calendar gave for SOME release that day, a weekday of SOME date in the sentence), and the tester
# passed eleven false sentences through it that the released check refused ("105.52 mb/d for 2026 against 105.64 for
# 2025", the two years' values changed over; "the CFTC report comes at 15:30 UTC", the EIA's hour).
_CALENDAR_EVENT = re.compile(r"\bdate (\d{4}-\d{2}-\d{2}) ((?:[01]\d|2[0-3]):[0-5]\d) UTC, label (.*?), category ([A-Za-z_]+)")
_CLOCK = re.compile(r"(?<![\w:.,-])((?:[01]\d|2[0-3]):[0-5]\d)(?![\w:]|[.,]\d)")
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAYS_UNIT = re.compile(r"\s*(?:number\s+of\s+)?days?\s*", re.I)
_DAYS_AFTER = re.compile(r"[\s-]*days?\b", re.I)
# "N days" is a LENGTH OF TIME, never a figure measured in days, after one of these words or before one of those: "have
# risen for 24.4 days in a row", "the last 61 days" (the tester's, 26 Dec 2026, each beside a cover of that size)
_DURATION_BEFORE = re.compile(r"\b(?:for|during|last|past|next|over|within|after|in|every|each|another|further|first|previous|"
                              r"prior|recent|consecutive|straight|successive)\s+(?:(?:the|a|an|some|about|nearly|almost|just)\s+)*$", re.I)
_DURATION_AFTER = re.compile(r"[\s-]*days?\s+(?:in\s+a\s+row|ago|earlier|later|running|straight|consecutive|before|after|since|"
                             r"streak|run|stretch|spell)\b", re.I)
# after these too, the year of a yearly series' own period stands as a year: "105.64 mb/d for 2026 against 105.52 for
# 2025", "the annual 2026 figure" (both from public drafts of 26 Dec 2026). Not for a key's year, and never "to".
_PERIOD_YEAR_WORDS = {"against", "annual"}
# where a clause ends, for `_tied`: a comma, a semicolon or a colon before a space (so not inside 414,417 or 15:30),
# and these four words
_TIE_CLAUSE_END = re.compile(r"[,:;](?=\s|$)|\b(?:and|but|while|whereas)\b", re.I)
# The Librarian's own history reading says where its four named values stand (engine._history)
_HISTORY_TEXT = re.compile(r"From (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2}): \d+ values\. "
                           r"The low was on (\d{4}-\d{2}-\d{2}), the high on (\d{4}-\d{2}-\d{2})\.")
# words of a release's label that name no release in particular
_EVENT_PLAIN = {"weekly", "monthly", "report", "release", "oil", "market", "the", "and", "for"}


def _in_days(unit: str | None) -> bool:
    """A value MEASURED in days: EIA's days of supply ("Number of Days") and OPEC's and the IEA's days of forward
    cover ("days"), 53 series of the lake on 26 Dec 2026. Not a rate per day and not degree days."""
    return bool(unit) and bool(_DAYS_UNIT.fullmatch(unit))


def _event_words(label: str, category: str) -> frozenset[str]:
    """The words a release is named by: those of its label that are not plain, and its category (EIA, API, CFTC,
    OPEC, IEA; not MACRO, which no sentence says)."""
    words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z-]+", label)} - _EVENT_PLAIN
    if category.upper() != "MACRO":
        words.add(category.lower())
    return frozenset(w for w in words if len(w) >= 3)


def _reading_figures(pool: Pool, r) -> None:
    """What a reading of a yearly or a monthly series holds for each of its periods, where code can say so: the
    Librarian's history reading names the periods of its first, latest, lowest and highest value in its text; the
    server's series card gives the latest value (its period is the reading's) and the one before it, which for a
    series without gaps is the period before. No other reading's value is said to be FOR a year."""
    yearly, monthly = all_annual(r.series_ids), all_monthly(r.series_ids)
    if not (yearly or monthly) or r.period is None:
        return
    kind, v = r.key.split(":", 1)[0], r.values

    def put(day: dt.date, keys: tuple[str, ...], base_of: tuple[str, ...] = ()) -> None:
        pool.figures_for(day, yearly, monthly, [v[k] for k in keys if k in v], measured_from=[v[k] for k in base_of if k in v])

    if kind == "history":
        m = _HISTORY_TEXT.search(r.context or "")
        if m:
            try:
                first, last, low, high = (dt.date.fromisoformat(x) for x in m.groups())
            except ValueError:
                return
            put(first, ("first",), base_of=("change", "change_pct"))
            put(last, ("latest", "change", "change_pct"))
            put(low, ("low",))
            put(high, ("high",))
    elif kind == "describe":
        put(r.period, ("latest.value", "latest.change", "latest.change_pct"))
        step = v.get("coverage.typical_step_days")
        if v.get("coverage.gaps") == 0 and isinstance(step, (int, float)):
            before = (dt.date(r.period.year - 1, 1, 1) if yearly and 365 <= step <= 366 else
                      (r.period.replace(day=1) - dt.timedelta(days=1)).replace(day=1) if monthly and 28 <= step <= 31 else None)
            if before is not None:
                put(before, ("latest.previous.value",), base_of=("latest.change", "latest.change_pct"))


def _period_year_position(text: str, start: int, end: int) -> bool:
    """Where the year of a yearly series' own period may stand: wherever a key's year may (`_year_position`), and
    after the two words above."""
    if _year_position(text, start, end):
        return True
    before = re.search(r"([A-Za-z]+)\W*$", text[max(0, start - 20):start])
    return bool(before) and before[1].lower() in _PERIOD_YEAR_WORDS


_BASE_WORDS = {"against", "from", "since"}


def _tied(clean: str, start: int, end: int, label: str, pool: Pool, clocks) -> bool:
    """Is the period `label` written at clean[start:end] (a year, a month) written beside a figure the data gives FOR it?
    The figure it is held to is the number nearest before it in its clause ("105.64 mb/d for 2026", "rose 0.12
    against 2025"), or, with none before it there, the first after it ("in 2025 at 862", "the annual 2026 figure is
    105.64"). Another period, a date and a time of day are not figures. With no figure in its clause the period is
    tied to nothing and does not pass: "105.52 mb/d for 2026" is refused when 105.52 is the figure for 2025."""
    a, b = _sentence_around(clean, start)
    left = max([m.end() for m in _TIE_CLAUSE_END.finditer(clean, a, start)], default=a)
    stop = _TIE_CLAUSE_END.search(clean, end, b)
    right = stop.start() if stop else b
    months = [m.span() for m in _DELIVERY_MONTH.finditer(clean) if m.group() in pool.period_values]
    before, after = [], []
    for tok, s, e, _, glued in _numbers(clean):
        if glued or not (left <= s and e <= right) or (start <= s and e <= end):
            continue
        if (tok in pool.period_values and re.fullmatch(r"(?:19|20)\d\d", tok)) or any(x <= s and e <= y for x, y in months) \
                or any(x <= s and e <= y for x, y in clocks):
            continue
        try:
            (before if e <= start else after).append(_parse(tok))
        except ValueError:
            continue
    pick = before[-1] if before else after[0] if after else None
    word = re.search(r"([A-Za-z]+)\W*$", clean[max(0, start - 20):start])
    values = pool.period_values.get(label, []) + (pool.period_bases.get(label, []) if word and word[1].lower() in _BASE_WORDS else [])
    return pick is not None and any(_rounds_to(v, pick[0], pick[1]) for v in values)


def _weekday_by_its_date(text: str, start: int, end: int, word: str, pool: Pool) -> bool:
    """Is this weekday's name written RIGHT BESIDE a date a tool returned which falls on it? "On Wednesday
    2026-12-30", "delayed to Monday, 2027-01-04", "listed for 2026-12-30 at 15:30 UTC, the usual Wednesday slot"
    (between the date and the weekday: its time, and at most four of a, an, the, its, usual, also, on).
    A date elsewhere in the sentence does not free it: "the report with the positions of 2026-12-28 comes out on
    Monday" is false, and passed while any date of the sentence would do (the tester, 26 Dec 2026)."""
    if word.lower() not in _WEEKDAYS:
        return False
    after = re.match(r"[\s,(]*(\d{4}-\d{2}-\d{2})\b", text[end:])
    before = re.search(r"\b(\d{4}-\d{2}-\d{2})(?:\s+at\s+\d\d:\d\d\s+UTC)?[\s,(]*(?:(?:a|an|the|its|usual|also|on)\s+){0,4}$", text[:start])
    for hit in (after, before):
        try:
            day = dt.date.fromisoformat(hit[1]) if hit else None
        except ValueError:
            day = None
        if day is not None and day in pool.dates and day.weekday() == _WEEKDAYS.index(word.lower()):
            return True
    return False


def _clock_problems(text: str, clean: str, pool: Pool) -> dict[tuple[int, int], str | None]:
    """Each time of day in the prose ("15:30"), by where it stands in `clean`: None when it is the time the cited
    calendar gives for the release it is written with, on the day it is written beside; else what is wrong with it.
    Its day is the one written straight after it ("at 15:30 UTC on 2026-12-30"), else the last date before it in its
    sentence, else the first after it. Its release is the one named nearest before it in its sentence, by a word
    of a listed release's label or by its category ("the EIA report ... at 15:30 UTC"); with none before it, the
    first named after it. Empty when no cited reading lists a release with a time: the digits are then read as any
    number is, as before."""
    out: dict[tuple[int, int], str | None] = {}
    if not pool.events:
        return out
    known = set().union(*(words for _, _, words in pool.events))
    for m in _CLOCK.finditer(clean):
        t = m.group(1)
        a, b = _sentence_around(text, m.start())
        on = re.match(r"\s*UTC\s+on\s+(\d{4}-\d{2}-\d{2})\b", text[m.end():b])
        before, after = _ISO.findall(text[a:m.start()]), _ISO.findall(text[m.end():b])
        day = on[1] if on else before[-1] if before else after[0] if after else None
        # The nearest word of ANY listed release decides, not the nearest word of a release of that day: with only that
        # day's words read, "the EIA Weekly Natural Gas Storage report comes on 2026-12-30 at 15:30 UTC" passed on its
        # "EIA" (the petroleum report's hour; the storage report is the day after), tried and taken back the same day.
        # The price is a true sentence refused when a word of another release stands between a release and its time
        # ("the CFTC report, which covers positions in crude stocks, comes ... at 20:30 UTC": stocks is the API's).
        said_before = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z-]+", text[a:m.start()]) if w.lower() in known]
        said_after = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z-]+", text[m.end():b]) if w.lower() in known]
        name = said_before[-1] if said_before else said_after[0] if said_after else None
        if not re.match(r"\s*UTC\b", text[m.end():b]):
            out[m.span(1)] = f"{t} (write a time as the calendar gives it: after its release and its date, with UTC after it)"
        elif day is None:
            out[m.span(1)] = f"{t} UTC (write a time beside its date, as the calendar gives it)"
        elif not any(d == day and at == t for d, at, _ in pool.events):
            out[m.span(1)] = f"{t} UTC (the calendar gives nothing at that time on {day})"
        elif name is None:
            out[m.span(1)] = f"{t} UTC (name the release whose time it is, before the time)"
        elif not any(d == day and at == t and name in words for d, at, words in pool.events):
            out[m.span(1)] = f"{t} UTC (on {day} that is not the time of the release named with it)"
        else:
            out[m.span(1)] = None
    return out


def text_problems(text: str, pool: Pool) -> list[str]:
    """Numbers and dates in one piece of prose that trace to nothing a tool returned.

    A number written WITH a unit must also match a value in that unit (since 21 Nov 2026, David: a price change of
    0.19 dollars a gallon written as "0.19 million barrels" passed, because the number and the unit were each true
    somewhere in the answer). A value whose unit code does not know is matched on its number alone.

    The text is read as it is shown (`normal`): a raised, lowered or full-width digit is a digit."""
    bad = _glyph_problems(text)
    text = normal(text)
    for d in _ISO.findall(text):
        try:
            day = dt.date.fromisoformat(d)
        except ValueError:
            day = None
        if day is None or day not in pool.dates:
            # the first day of a quarter of a quarterly series is no date of that series: say what to write
            quarter = pool.quarters.get(day)
            bad.append(f"{d} (a quarterly series: write the quarter, {quarter})" if quarter else d)
    for m in _LOOSE_DATE.finditer(text):
        word = m.group().strip()
        if _weekday_by_its_date(text, m.start(), m.end(), word, pool):
            continue  # "on Wednesday 2026-12-30": right beside a returned date that falls on it
        # A quarter in words is refused even when a returned NAME holds it (the Dallas Fed's forecast series is named
        # "... in Q1-Q3 surveys, next year's in Q4 surveys"). Letting a name's quarter word pass was tried and taken
        # back on 21 Dec 2026 (the tester): with that name in the answer, "the forecast was 78.83 in Q1" passed for a
        # 2026Q4 value. Nothing ties the word to the name and not to a value; "the Q4 survey" is how a value is dated.
        bad.append(f"{word} (write a quarter as a tool returned it: the year, Q, the number)" if re.fullmatch(r"[Qq][1-4]", word)
                   else f"{word} (write dates as YYYY-MM-DD)")
    clean = _blank_dates(text)
    for m in _SPELLED.finditer(clean):
        if not clean[:m.start()].rstrip()[-1:].isdigit():  # "414,417 thousand barrels" is a unit, not a spelled number
            bad.append(f"{m.group()} (write the number in digits, from a tool result)")
    clocks = _clock_problems(text, clean, pool)
    for tok, start, end, whole, glued in _numbers(clean):
        at_clock = [v for (a, b), v in clocks.items() if a <= start and end <= b]
        if at_clock:   # the 15 and the 30 of "15:30 UTC": judged once, as the time they are
            if at_clock[0] and at_clock[0] not in bad:
                bad.append(at_clock[0])
            continue
        if glued and whole in pool.tokens:
            continue  # M12, PF4: a name a tool returned
        suffix = glued_suffix(tok, whole) if glued else ""
        if glued:
            # Fail closed (the adversary, round 6): letters glued to a number are a name only when a tool returned
            # the whole token, or it is a contract month (M1 to M12); a currency in front (USD5.94) is money; a unit
            # behind it must be one this module reads (95.7mb/d). Anything else could hide a unit no rule reads
            # ("95.7MMbbl/d" for a percent), so it is refused with the way to write it.
            prefix = whole[:whole.find(tok)] if whole.find(tok) >= 0 else ""
            if re.fullmatch(r"M(?:1[0-2]|[1-9])", whole):
                continue
            if re.fullmatch(r"\d{4}[Qq][1-4]", whole):
                # A quarter no tool returned, or a returned one in another case. The general hint below ("write the
                # number apart from its letters") points the wrong way here: "2026 Q3" is refused too (the tester).
                why = (f"{whole} (write the quarter as the tool returned it: {whole.upper()})" if whole.upper() in pool.tokens
                       else f"{whole} (no tool returned this quarter)")
                if why not in bad:
                    bad.append(why)
                continue
            if (prefix and prefix.upper() not in _CURRENCY_PREFIX) or (suffix and suffix.lower() not in _SUFFIX):
                bad.append(f"{whole} (write the number apart from its letters, and the unit as a word)")
                continue
        unit = written_unit(clean, start, end, whole, suffix)
        if not glued and _contract_month(clean, start, end, unit, pool):
            continue  # "the 2027-12 contract": a delivery month a tool returned, and the word names the contract
        if not glued and not unit.any() and pool.named(clean, start, end, tok):
            continue  # a number of a name, written beside its name's own words and without a unit of its own
        if not glued and not unit.any() and tok in pool.start_years and _SINCE_A_START.search(clean[max(0, start - 24):start]):
            continue  # "in 25 episodes since 1994": the year of the day the reading's count starts, after its count
        if not glued and not unit.any() and tok in pool.period_values and _period_year_position(clean, start, end) \
                and _tied(clean, start, end, tok, pool, clocks):
            continue  # "105.64 mb/d for 2026": a yearly series' own year, where a year goes, beside ITS figure
        month = next((m for m in _DELIVERY_MONTH.finditer(clean)
                      if m.start() <= start and end <= m.end() and m.group() in pool.period_values), None)
        if not glued and not unit.any() and month and _tied(clean, month.start(), month.end(), month.group(), pool, clocks):
            continue  # "41,450 kb/d in 2026-11": a monthly series' own month, as the data counts it, beside ITS figure
        if not glued and not unit.any() and any(n == tok and _in_phrase(clean, start, end, word) for word, n in pool.phrases):
            continue  # week 46, week=46, the 46th week: a server text's parameter, as its phrase
        if not glued and tok in pool.hyphens and re.match(r"-[A-Za-z0-9]", clean[end:end + 2]):
            continue  # the 12 of "12-month", written hyphenated as the text writes it
        n, dp = _parse(tok)
        after = clean[end:end + 40]
        money = (bool(_MONEY.match(after)) or bool(_currency_before(clean, start))
                 or whole[:3].upper() in _CURRENCY_PREFIX)
        pct, count = bool(_PCT.match(after)), bool(_COUNT.match(after))
        kinds = ({"amount"} if money else {"amount", "percent"} if pct else {"count"} if count else {"amount", "percent", "count"})
        # A value MEASURED in days is an amount written with the noun of a count: "24.4 days of supply". Until 26 Dec
        # 2026 a number before "days" was held against counts alone, so with the fact 24.4 (Number of Days) in the
        # answer "were 24.4" passed and "were 24.4 days" was refused, and two public answers on days of cover went out
        # with no figure at all. Only a value whose own unit IS days, a whole number only when the value is whole
        # (`_quotes`: "25 days" is not a cover of 25.3), and never where the words make it a length of time ("for 24.4
        # days in a row", "the last 61 days").
        in_days = (count and bool(_DAYS_AFTER.match(after)) and not _DURATION_AFTER.match(after)
                   and not _DURATION_BEFORE.search(clean[max(0, start - 48):start]))
        hits = [(i, u) for i, (v, kind, u) in enumerate(pool.tagged)
                if ((kind in kinds or kind == "any") and _rounds_to(v, n, dp))
                or (in_days and kind == "amount" and _in_days(u) and _quotes(v, n, dp))]
        matches = [u for _, u in hits]
        if not matches:
            bad.append(whole if glued else tok)
            continue
        # A window or a count of the data (years 3, lookback_years 5, observations 747) is not a market figure: it
        # may be written only with its noun, "5 years", "747 observations" (the adversary, 24 Nov 2026: "US crude
        # stocks could fall 5 next week" passed on the seasonal reading's lookback of 5 years)
        # A record's and a balance's counts take their OWN noun: 25 episodes are not "25 weeks", 21 trading days are
        # not "21 episodes" (an independent review, 19 Dec 2026: "the condition has held for 25 weeks" passed).
        own = {_META_OWN_NOUN.get(pool.metas.get(i)) for i, _ in hits}
        if all(i in pool.metas for i, _ in hits) and None not in own and not _meta_before(clean, start, pool, hits) \
                and not any(re.match(_META_WORDS_BEFORE + noun + r"\b", after, re.I) for noun in own):
            bad.append(f"{tok} (a count of the data: write it with its own noun, as in '{tok} "
                       f"{sorted(n.split('?')[0].replace('(?:trading[\\s-]+)', 'trading ') for n in own)[0].rstrip('s')}s')")
            continue
        if all(i in pool.metas for i, _ in hits) and not _META_NOUN.match(after) and not _meta_before(clean, start, pool, hits):
            bad.append(f"{tok} (a window or count of the data, not a market figure: write it with its noun, as in "
                       f"'{tok} years' or '{tok} observations')")
            continue
        # A figure code converted (thousand to million barrels) is written with its scale: the source says thousand,
        # and a unit word this module does not read ("417.8 mbbl") could carry the thousandfold error past the unit
        # rule (the adversary, 24 Nov 2026). Fail closed: a number that matches only converted figures says million.
        if all(i in pool.converted for i, _ in hits) and unit.scale != "million":
            bad.append(f"{tok} (a figure in million barrels: write million barrels after it)")
            continue
        # A value whose unit is known decides; a copy of the same number of unknown unit does not rescue a misfit
        # ("95.7 million barrels a day" for utilisation in Percent, rescued by an unlabelled snapshot metric of 95.7:
        # the adversary's held-out U08). Unknown-unit values count only when no known-unit value has the number.
        known = [u for u in matches if u is not None]
        # (a glued number that gets here has a currency in front or a unit behind it: both are tested)
        if unit.any() and not count and not (any(fits(unit, u) for u in known) if known else True):
            shown = sorted({u for u in matches if u})
            bad.append(f"{tok} {unit.words()} (the values {tok} matches are in {', '.join(shown) or 'no unit'})")
            continue
        scale, per = _SCALE.match(after), _PER.match(after)
        if scale and scale.group(1).lower() not in pool.units:
            bad.append(f"{tok} {scale.group(1)} (no cited series is in that unit)")
        elif per and unit_key(per.group(1)) not in pool.units:
            bad.append(f"{tok} per {per.group(1)} (no cited series is in that unit)")
        if all(i in pool.bases for i, _ in hits):
            problem = _base_problem(text, clean, start, end, tok, set().union(*(pool.bases[i] for i, _ in hits)),
                                    pool.data_dates, pool.fact_words)
            if problem:
                bad.append(problem)
    return bad


# ---- a plain statement (the review of bb2c261, 25 Nov 2026) ---------------------------------------------------------
# The base-value rule below (live item 3) judges only a plain statement of the data. At bb2c261 it also judged
# sentences that state no such thing, and refused true ones that d029c9c accepted: a premise corrected ("It is false
# that WTI was $139.69 on 2026-11-17: it was 89.53 dollars", "The claim that WTI was $139.69 on 2026-11-17 is wrong"),
# a visitor's figure answered ("You suggest WTI spot was $139.69 a barrel on 2026-11-17; the data put it at 89.53").
# It leaves a sentence unjudged, as d029c9c read it, when anywhere in it (to its full stop, question or exclamation
# mark; an abbreviation's stop, as in "U.S." or "No. 2", does not end it, which only widens what is left alone) there
# stands:
#   - a question mark or a quotation mark (a double one, an opening single one, or ' before a word);
#   - a negation (not, no, never, n't, without, unlike, instead, rather, contrary, opposite ...);
#   - a condition, a modal, a look ahead or a move it would take (if, unless, whether, suppose, assume, would, could,
#     should, might, may, must, can, need, have to, will, expect, forecast, likely, next, take, require, undo,
#     recover, regain, offset ...);
#   - a claim reported or judged, or the visitor (claim, suggest, say, said, wrote, according, reported, put, seems,
#     believe, think, wrong, false, untrue, incorrect, mistaken, error, premise, correct, contradict, dispute, deny,
#     misleading, flipped, really, in fact, question, asked, you, your, visitor ...);
#   - a word that looks back or to a norm (ago, earlier, previous, prior, before, last, past, back, then, once, had,
#     used, when, since, first, start, early, late, midweek, briefly, between, range, a month, a weekday, a season, a
#     year written alone, high, low, peak, record, average, usual, normal, typical, seasonal ...); a date does not
#     count, since the dates are what the rule judges;
# or when the sentence after it opens by taking it back ("That is wrong.", "No, that was 2008-06-27.", "In fact, ...").
# These lists were written for three rules; two of them (the side of a change named by its period, a comparative on
# a spread) were dropped from this branch on 25 Nov 2026, and the lists are kept whole because the base-value rule
# was reviewed with them (a shorter list would judge more sentences).
_NOT_PLAIN = re.compile(
    r"[?\"\u201c\u201d\u201e\u00ab\u00bb\u2018]|(?:^|[\s(])'(?=\w)|n['\u2019]t\b|\b(?:have|has|had|having)\s+to\b"
    r"|\bgoing\s+to\b"
    r"|\b(?:not|no|never|nor|neither|none|nothing|nobody|nowhere|without|cannot|hardly|scarcely|unlike|instead|rather|"
    r"contrary|opposite|otherwise|reverse|reversed|reverses|reversing|reversal|"
    r"if|unless|whether|suppose|supposing|supposed|supposedly|assume|assumes|assumed|assuming|assumption|imagine|"
    r"hypothetical|hypothetically|scenario|would|could|should|might|may|must|can|ought|need|needs|needed|needing|will|"
    r"shall|wish|hope|want|wants|wanted|expect|expects|expected|expectation|expectations|forecast|forecasts|forecasted|"
    r"take|takes|took|taken|taking|require|requires|required|requiring|undo|undoes|undoing|undid|recover|recovers|"
    r"recovering|recovered|regain|regains|regaining|regained|recoup|recoups|recouped|restore|restores|restoring|"
    r"restored|offset|offsets|offsetting|erase|erases|erasing|erased|retrace|retraces|retracing|retraced|"
    r"predict|predicts|predicted|prediction|projected|projection|outlook|likely|unlikely|probably|possibly|perhaps|"
    r"maybe|potential|potentially|next|tomorrow|upcoming|soon|"
    r"claim|claims|claimed|claiming|suggest|suggests|suggested|suggesting|suggestion|say|says|said|saying|tell|tells|"
    r"told|write|writes|wrote|written|state|states|stated|statement|assert|asserts|asserted|assertion|argue|argues|"
    r"argued|according|reports|reported|reportedly|put|puts|allege|alleges|alleged|allegedly|apparently|seemingly|seem|"
    r"seems|seemed|appear|appears|appeared|rumour|rumor|rumoured|rumored|myth|believe|believes|believed|belief|think|"
    r"thinks|thought|guess|guessed|recall|heard|hear|"
    r"wrong|wrongly|false|falsely|untrue|incorrect|incorrectly|inaccurate|mistaken|mistake|mistakenly|error|erroneous|"
    r"erroneously|misread|misreads|misreading|misstated|confuse|confused|confuses|confusion|typo|premise|misconception|"
    r"correct|corrected|correction|correcting|contradict|contradicts|contradicted|disagree|disagrees|dispute|disputes|"
    r"disputed|deny|denies|denied|refute|refutes|refuted|reject|rejects|rejected|misleading|mislead|misleads|fiction|"
    r"fake|invented|bogus|baseless|unfounded|unsupported|flip|flips|flipped|flipping|invert|inverts|inverted|upside|"
    r"backwards|backward|really|actually|fact|so-called|"
    r"ask|asks|asked|asking|question|questions|wonder|wondering|you|your|yours|visitor|visitors|user|users)\b", re.I)
# the opening of a sentence that takes the one before it back: "No: ...", "Not so.", "Wrong.", "In fact, ...", "That
# is wrong", "The data say otherwise" (not a sentence that merely opens with "No other ..." or "The data show ...")
_TAKEN_BACK = re.compile(
    r"\s*[\"'\u201c\u2018(]*(?:(?:no|nope|wrong|false|untrue|incorrect|not\s+so|not\s+true|not\s+quite|not\s+at\s+all|"
    r"not\s+really)\s*[.,:;!\u2013\u2014-]|in\s+fact\b|actually\b|rather\b|instead\b|on\s+the\s+contrary\b|"
    r"the\s+data\s+(?:say|says|show|shows|suggest|suggests)\s+(?:otherwise|the\s+(?:opposite|reverse|other))\b|"
    r"the\s+data\s+disagrees?\b|"
    r"(?:that|this|which|it|the\s+(?:claim|premise|question|suggestion|figure))\s+(?:is|was|would\s+be|isn['\u2019]t|"
    r"wasn['\u2019]t)\s+(?:not|wrong|false|untrue|incorrect|mistaken|an?\s+error|a\s+mistake)\b)", re.I)
_LOOKS_BACK = re.compile(
    r"\b(?:ago|earlier|previous|previously|prior|before|beforehand|last|past|back|then|once|formerly|former|"
    r"originally|initially|first|start|starts|started|starting|began|begin|begins|beginning|opened|opening|used|had|"
    r"when|whenever|yesterday|history|historic|historical|historically|record|records|peak|peaked|peaks|high|highs|low|"
    r"lows|trough|max|maximum|min|minimum|ever|since|midweek|intraweek|intraday|briefly|temporarily|momentarily|early|"
    r"late|between|range|ranges|ranged|ranging|"
    r"january|february|march|april|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|"
    r"sep|sept|oct|nov|dec|monday|tuesday|wednesday|thursday|friday|saturday|sunday|spring|summer|autumn|winter|"
    r"average|averages|averaged|mean|median|usual|usually|normal|normally|norm|typical|typically|seasonal|seasonally|"
    r"consensus|trend)\b|(?<![\d.,-])(?:19|20)\d\d(?![\d.,-])", re.I)
# a sentence ends at a full stop (not an abbreviation's: "U.S.", "e.g.", "vs.", "No. 2"), a question or an exclamation
# mark, before a space or the end
_SENTENCE_END = re.compile(r"(?:(?<!\b[A-Za-z])(?<!\bvs)(?<!\bNo)(?<!\bno)(?<!\betc)\.|[!?])+(?=\s|$)")


def _sentence_around(text: str, start: int) -> tuple[int, int]:
    """Where the sentence of `text` that holds text[start] starts and ends (see _SENTENCE_END)."""
    s0 = max([m.end() for m in _SENTENCE_END.finditer(text, 0, start)], default=0)
    stop = _SENTENCE_END.search(text, start)
    return s0, (stop.end() if stop else len(text))


def _plainly_stated(text: str, start: int) -> bool:
    """Is the sentence of `text` that holds text[start] a plain statement (see above)? `text` with its dates."""
    s0, s1 = _sentence_around(text, start)
    sentence = text[s0:s1]
    return not (_NOT_PLAIN.search(sentence) or _TAKEN_BACK.match(text, s1) or _LOOKS_BACK.search(_blank_dates(sentence)))


# ---- a base value beside another value's date (live item 3, 25 Nov 2026) --------------------------------------------
# A change's base value is quotable with its own date or with none. Until then any returned date could stand beside it:
# with get_change at a lookback of 6717 days (WTI's base 139.69 on 2008-06-27 in the frozen data), "As of 2026-11-17,
# WTI spot was $139.69 a barrel." passed (the adversary's 6.D, found on the sandbox, reproduced on d029c9c). Now a
# number that quotes nothing but base values, written as a level ("was $139.69", "traded at 139.69", "a price of",
# ": 139.69"), with a date of its own that is not the base's date, is sent back. Its date is the first date after it in
# the sentence (to its end or a semicolon, `_PIECE_END`) with no other number between ("139.69 on 2026-11-17", "139.69 a barrel,
# on 2026-11-17", "USD139.69 ... (2026-11-17)"), else a date before it with no number before or after it up to the
# base ("As of 2026-11-17, WTI spot was ...", "WTI spot, from the 2026-11-17 data, was ...", "WTI's
# 2026-11-17-dated price was"): a date written after another number is that number's.
# Only the base's own data date is its own, and only a date of the data is held against it (another fact's latest or
# base date, a spread's or a reading's period): never a date of a text, never a date a tool was asked for (the review
# of bb2c261, 25 Nov 2026).
# Read as before (not judged): a base written as where a move started or as a comparison ("from 139.69", "against",
# "versus", "than"), a clause that places it in another time or names it as a base ("earlier", "ago", "before",
# "then", "back", "at the time", "last month", "first", "start", "opening", "base", a year standing alone ...: any of
# these in its clause, up to the nearest comma), a level written with any other word before it, and a sentence that
# is no plain statement (`_plainly_stated`, since the review of bb2c261: "It is false that WTI was $139.69 on
# 2026-11-17", "The claim that ... is wrong", "You suggest ...", or a look-back word anywhere in the sentence).
_BASE_LEVEL = re.compile(r"(?:\b(?:was|is|were|are|at|of|stood|stands|traded|trades|closed|closes|settled|settles|printed|"
                         r"prints|sat|sits|reached|reaches|hit|hits|fetched|fetches|cost|costs|priced|quoted)|[:=(,])\s*"
                         r"(?:usd|us\$|eur|gbp|[$\u20ac\u00a3])?\s*$", re.I)
_BASE_CUE = re.compile(
    r"\b(?:from|since|against|versus|vs|than|compared|comparison|relative|base|baseline|reference|first|earliest|oldest|"
    r"start|starts|started|starting|began|begin|begins|beginning|opening|opened|opens|initial|initially|earlier|previous|"
    r"previously|prior|old|original|originally|former|formerly|then|ago|before|back|once|used|when|while|high|highs|low|"
    r"lows|peak|peaked|trough|record|max|maximum|min|minimum|lookback|history|historical|historically|past|"
    r"at\s+the\s+time|(?:last|that|the\s+previous|the\s+prior)\s+(?:week|month|quarter|year|time|summer|winter|spring|autumn))\b"
    r"|(?<!\d)(?:19|20)\d\d(?!\d)", re.I)


# a joining word between a base and a date starts another clause, which the date belongs to ("WTI was 139.69, and on
# 2026-11-17 it was 89.53"); a date written after a determiner qualifies what follows it ("... and its 2026-11-17
# price 89.53")
_JOINED = re.compile(r"\b(?:and|but|while|whilst|whereas|yet|or|nor|so|though|although|because|after|before|since|"
                     r"until|when|then)\b", re.I)
# a date written after a word of a span or an offset is not the value's own day ("Eighteen years before 2026-11-17,
# WTI was 139.69", "until 2026-11-17", "in the year to 2026-11-13")
_DATE_SPAN = re.compile(r"\b(?:before|after|since|until|till|through|thru|to|from|between|by|ending|ended|ends)\s*$", re.I)
_DATE_OF_NEXT = re.compile(r"(?:\b(?:its|their|the|a|an|this|that)|['’]s)\s*$", re.I)
# The sentence the rule reads is the one `_plainly_stated` reads (_SENTENCE_END: an abbreviation's stop, as in "U.S.",
# "vs." or "No. 2", does not end it), cut at a semicolon (`_PIECE_END`); a clause ends at a comma, a colon, a bracket,
# a semicolon or that sentence's end (`_CLAUSE_END`). Until the review of 7510ed6 (25 Nov 2026) the rule cut its
# sentence at any full stop before a space, "U.S. " too, so in "On 2025-11-07, U.S. crude oil stocks were 427,581
# thousand barrels (data as of 2026-11-13)." it read only what follows "U.S.", missed the base's own date and the words
# before it, and sent the true sentence back as written beside 2026-11-13; the same sentence with "US" passed.
_PIECE_END = re.compile(rf"{_SENTENCE_END.pattern}|;(?=\s|$)")
_CLAUSE_END = re.compile(rf"[;:()\[\]]|,(?!\d)|{_SENTENCE_END.pattern}")


# The words of a plain dated level of a base value, the one shape judged (the review of bb2c261, 25 Nov 2026: a word
# list of what places a value in another time is never complete; "As of 2026-11-17, WTI's pre-crisis price was
# 139.69" and "WTI spot was $139.69 a barrel at the far end of the window that ends on 2026-11-17" are true): a level
# word, the words of a date's phrase, a unit, and the cited facts' own names. "As of 2026-11-17, WTI spot was $44.60 a
# barrel.", "WTI spot: $139.69 (2026-11-17).", "WTI spot, from the 2026-11-17 data, was $44.60 a barrel." are this
# shape; a sentence with any other word or a second number is read as before.
_BASE_PLAIN = {
    "was", "is", "were", "are", "at", "of", "stood", "stands", "traded", "trades", "closed", "closes", "settled",
    "settles", "printed", "prints", "sat", "sits", "reached", "reaches", "hit", "hits", "fetched", "fetches", "cost",
    "costs", "priced", "quoted",                                                                  # a level
    "as", "on", "in", "for", "from", "the", "data", "dated", "latest", "current", "currently", "today", "now",  # a date
    "a", "an", "its", "s", "spot", "price", "prices", "crude", "oil", "us", "stocks", "futures", "front", "month",
    "dollars", "dollar", "usd", "eur", "euros", "gbp", "cents", "barrel", "barrels", "bbl", "per", "million",
    "thousand", "billion", "gallon", "tonne", "mmbtu", "btu"}                                     # a subject, a unit


def _base_problem(text: str, clean: str, start: int, end: int, tok: str, own: set[dt.date],
                  data: set[dt.date], names: set[str]) -> str | None:
    """The reason the base value written at clean[start:end] is sent back, or None (see above). `text` is `clean` with
    its dates, which `clean` blanks; `data` are the data's own dates (`Pool.data_dates`): a date beside the base that
    is not one of them (a date of a text, a date a tool was asked for) is not held against it; `names` are the words of
    the facts' names (`Pool.fact_words`). Judged only in the plain dated level (see _BASE_PLAIN): a sentence that is
    no plain statement (`_plainly_stated`), or that holds another number or any other word, is read as before."""
    if not _BASE_LEVEL.search(clean[max(0, start - 24):start]):
        return None
    if not _plainly_stated(text, start):
        return None
    # its sentence, cut at a semicolon: the one sentence every test below reads (`_PIECE_END`)
    s0 = max([m.end() for m in _PIECE_END.finditer(clean, 0, start)], default=0)
    stop = _PIECE_END.search(clean, end)
    s1 = stop.start() if stop else len(clean)
    plain = _BASE_PLAIN | {w for w in names if not _LOOKS_BACK.fullmatch(w)}
    if set(re.findall(r"[a-z]+", clean[s0:s1].lower())) - plain or len(_DIGITS.findall(clean, s0, s1)) != 1:
        return None
    if {x.isoformat() for x in own} & set(_ISO.findall(text, s0, s1)):
        return None   # its own date is in its sentence: "WTI's spot price on 2008-06-27, as of 2026-11-17, was $139.69"
    lo = max([m.end() for m in re.finditer(r"[;:()\[\]]|,(?!\d)", clean[:start])], default=0)
    stop = _CLAUSE_END.search(clean, end)
    hi = stop.start() if stop else len(clean)
    if _BASE_CUE.search(clean, lo, hi):
        return None
    dates = [m for m in _ISO.finditer(text, s0, s1)]
    later = next((m for m in dates if m.start() >= end), None)
    earlier = next((m for m in reversed(dates) if m.end() <= start), None)
    if (later is not None and not _DIGITS.search(clean, end, later.start()) and not _JOINED.search(clean, end, later.start())
            and not _DATE_OF_NEXT.search(clean[:later.start()]) and not _DATE_SPAN.search(clean[:later.start()])):
        beside = later
    elif (earlier is not None and not _DIGITS.search(clean, earlier.end(), start) and not _DIGITS.search(clean, s0, earlier.start())
          and not _JOINED.search(clean, earlier.end(), start) and not _DATE_SPAN.search(clean[:earlier.start()])):
        beside = earlier   # a date that follows another number is that number's ("26,147 on 2026-11-13 (27,594)")
    else:
        return None
    try:
        day = dt.date.fromisoformat(beside.group())
    except ValueError:
        return None
    if day in own or day not in data:
        return None
    mine = ", ".join(sorted(d.isoformat() for d in own))
    return (f"{tok} (a base value, of {mine}, written beside {beside.group()}, another value's date: write it with its "
            f"own date, {mine}, or with none)")


def _meta_before(clean: str, start: int, pool: Pool, hits: list) -> bool:
    """Is a window or count of the data written with its noun, or its own key, right before it: "observations 747",
    "lookback_years 5", "a window of 90", "n = 747"?"""
    keys = {re.escape(pool.metas[i]) for i, _ in hits if pool.metas.get(i)}
    alt = "|".join(sorted(keys) + [_META_NOUNS, "n"])
    return bool(re.search(rf"\b(?:{alt})\s*(?:[:=]|of|is|was|are|were)?\s*$", clean[max(0, start - 48):start], re.I))


def _in_phrase(clean: str, start: int, end: int, word: str) -> bool:
    """Is the number at clean[start:end] written as the parameter phrase: "week 46", "week=46", "the 46th week of the
    year"? Not "the 46th week of decline" or "week 46 of their decline": a week of the year, not a count of weeks (the
    adversary's G2a, 24 Nov 2026)."""
    w = re.escape(word)
    if re.search(rf"\b{w}\s*=?\s*$", clean[:start], re.I):
        return not re.match(rf"\s+of\s+(?!{_YEARLY})", clean[end:], re.I)
    return bool(re.match(rf"(?:st|nd|rd|th)\s+{w}\s+of\s+{_YEARLY}", clean[end:], re.I))


# What a week of the year may be "of": the year, each year, each of the last five years (the adversary's B6: "week 46
# of each of the last five years" was refused by the G2a fix in 1b631ca)
_YEARLY = r"(?:the\s+year|(?:each|every)\s+year|(?:each|every)\s+of\s+the\s+(?:last|past|previous)\s+\w+\s+years)\b"


def model_caveats(answer: DeskAnswer) -> list[str]:
    return [c for c in answer.caveats if not c.startswith(CODE_CAVEATS)]


_YEARWORD = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40}
_WINDOW = re.compile(r"\b(\d{1,2}|" + "|".join(_YEARWORD) + r")(?:-|\s+)(?:(?:earlier|prior|previous|past|last)\s+)?years?\b", re.I)


# "The two years" a comparison stands on are not a window. A reading that sets a figure against the year before
# compares two years, and a true caveat may say so: "the holiday sits on different days in the two years compared"
# (the paid check of 27 Dec 2026: sent back four times, and the question ran out). Read only in three forms, each
# with the comparing in the words themselves: "in the two years compared", "between the two years", and "in [each
# of | both of] the two years" after a word of differing in the same clause ("fell on a different weekday in each of
# the two years"). Not where the words go on to make it a span ("in the two years to 2026-12-25", "the two years
# earlier", "the two years compared with 2024", "between the two years 2024 and 2026": the tester's two, idea 446).
# "The last two years", "a two-year average", "for the two years", "two years of data" stay windows.
# The first form asked only for a word of comparing somewhere in the sentence, and "same" is in nearly every air
# travel sentence ("on the same dates"): "the highest for the two years" passed beside it (the tester, 27 Dec 2026).
_TWO_COMPARED = re.compile(r"\b(?:(?P<between>between)|in(?:\s+(?:each|both)\s+of)?)\s+the\s+two\s+years\b"
                           r"(?!\s+(?:to|since|through|until|ending|ended|of|before|after|up|from|earlier|prior|previous|past|ago|back|compared\s+(?:with|to)|(?:19|20)\d\d)\b)"
                           r"(?P<compared>\s+compared\b)?", re.I)
_DIFFERING = re.compile(r"\b(?:different|differently|differs?|differed)\b", re.I)


def _two_years_compared(text: str, m: re.Match) -> bool:
    for t in _TWO_COMPARED.finditer(text):
        if t.start() <= m.start() and m.end() <= t.end():
            clause = re.split(r"[,;:]", text[:t.start()])[-1]
            return bool(t["between"] or t["compared"] or _DIFFERING.search(clause))
    return False


# The caveat code writes on a history shorter than the window asked for (readings.shorter_text): the day the series
# begins, the days it holds, the years asked for.
SHORTER = re.compile(r"Shorter history: \S+ begins on (?P<first>\d{4}-\d{2}-\d{2}), so [^.]*? are taken over the "
                     r"(?P<days>\d+) days since then, not over (?P<years>\d+) years\.")


def _years_in(text: str) -> set[int]:
    return {int(m[1]) if m[1].isdigit() else _YEARWORD[m[1].lower()] for m in _WINDOW.finditer(text)}


def window_problems(answer: DeskAnswer) -> list[str]:
    """A window named in words ("the five-year average", "over ten years") must be one a reading or fact used.
    Until 21 Nov 2026 the words were free: a three-year seasonal average written as "five-year" passed (the
    adversary). Allowed: the years a reading names in its values (years, lookback_years ...) or its own text,
    a fact's lookback in whole years, a spread's percentile_years. Read as shown (`normal`)."""
    answer = _normal_answer(answer)
    allowed: set[int] = set()
    # A reading whose history is shorter than the window asked for does not make that window sayable: its figures
    # are of the days it has (the adviser's question 043, 27 Dec 2026: "near its three-year norm" of 388 days). The
    # years asked for stand in its `years` value, its title and its caveat; none of the three allows them. A
    # sentence may still name them beside the span the reading has, as its caveat does ("... cover the 388 days
    # since 2025-12-01 rather than three years"): the day it begins or the count of its days, in the same sentence.
    short: dict[int, list[tuple[str, str]]] = {}
    for r in answer.readings:
        cut = SHORTER.search(r.counter)
        asked = int(cut["years"]) if cut else None
        if cut:
            short.setdefault(asked, []).append((cut["first"], cut["days"]))
        allowed |= {int(v) for k, v in r.values.items() if "years" in k.lower().split(".")[-1] and float(v).is_integer()
                    and not (cut and k.lower() == "years" and int(v) == asked)}
        # a window named in a value's own name: us_stocks_vs_5y_pct
        allowed |= {int(t[:-1]) for k in r.values for t in re.split(r"[._]", k.lower()) if re.fullmatch(r"\d{1,2}y", t)}
        # a window counted in weekly reports: positioning's percentile_weeks of 156 is three years (the live gate
        # refused "the three-year range" on 21 Nov 2026)
        allowed |= {round(v / 52) for k, v in r.values.items() if k.lower().endswith("weeks") and v >= 50}
        # a reading's own lookback in whole years, as a fact's is: a part against the rest over 365 days is "one year"
        # (a caveat of the paid check of 31 Dec 2026 was sent back for it)
        allowed |= {round(v / 365.25) for k, v in r.values.items() if k == "lookback_days" and v >= 300}
        allowed |= _years_in(" ".join((r.title, r.note, r.context, r.counter))) - ({asked} if cut else set())
    for f in answer.facts:
        if f.lookback_days and f.lookback_days >= 300:
            allowed.add(round(f.lookback_days / 365.25))
    for s in answer.spreads:
        allowed |= {int(v) for k, v in s.extras.items() if k.endswith("years")}
        allowed |= _years_in(s.context + " " + s.note)
    # a reading that sets its figure against the year before (air travel, EIA's outlook) compares two years
    two_compared = any("year_before" in k for r in answer.readings for k in r.values)
    out = []
    sentences = [x for text in [answer.summary, *model_caveats(answer)] for x in re.split(r"(?<=[.;!?])\s+", text)]
    for text in sentences:
        # "I could not pull the five-year history", "no five-year comparison was requested": what is missing
        if re.search(r"\b(?:not|no|cannot|unable|without|none|lacks?|missing)\b|n't\b", text, re.I):
            continue
        for m in _WINDOW.finditer(text):
            n = int(m[1]) if m[1].isdigit() else _YEARWORD[m[1].lower()]
            if two_compared and _two_years_compared(text, m):   # the form holds the word "two" itself
                continue
            if n in short and n not in allowed:
                plain = text.replace(",", "")
                if any(first in text or re.search(rf"(?<![\d.]){days}(?![\d.])", plain) for first, days in short[n]):
                    continue
                first, days = short[n][0]
                out.append(f"{m.group().strip()} (the history is shorter: it begins on {first}, {days} days; say that "
                           f"span, not {n} years)")
                continue
            if n not in allowed:
                out.append(f"{m.group().strip()} (no reading or fact uses a window of {n} years"
                           + (f"; they use {sorted(allowed)}" if allowed else "") + ")")
    return out


def untraceable(answer: DeskAnswer) -> list[str]:
    """Numbers and dates in the summary and in the model's caveats that trace to nothing, and windows named in
    words that no reading used."""
    pool = pool_of(answer)
    return [b for text in [answer.summary, *model_caveats(answer)] for b in text_problems(text, pool)] + window_problems(answer)


# A caveat is for the reader. One that talks about the machinery (reading keys, the facts list, tool
# names, series IDs) tells a visitor nothing and is removed.
_PLUMBING = re.compile(r"\b(?:facts|series facts?|series lookups?|cited readings?|reading keys?|tool calls?|tool results?|"
                       r"get_[a-z_]+|search_series|(?:was|were|been) (?:not )?requested|not asked for)\b|"
                       r"\b[a-z]+:[a-z_0-9]+\b|\b[A-Z][A-Z_]+\.[A-Z0-9_.-]+\b")


def echoes(text: str, asked: str, words: int) -> bool:
    """Does `text` repeat `words` or more consecutive words of what the visitor wrote? A visitor who
    asks for a sentence "exactly" must not see it come back as The Librarian's own, under the tick."""
    mine = re.findall(r"[a-z0-9']+", normal(text).lower())
    theirs = " " + " ".join(re.findall(r"[a-z0-9']+", normal(asked).lower())) + " "
    return any(" " + " ".join(mine[i:i + words]) + " " in theirs for i in range(len(mine) - words + 1))


ECHO_CAVEAT, ECHO_SUMMARY = 6, 12  # a summary may restate the question's terms; a caveat has no reason to


def clean_caveats(answer: DeskAnswer, plumbing: bool = True, asked: str = "") -> list[str]:
    """The model's caveats, minus any that states a number or date no tool returned, points a
    direction the data does not, or talks about the machinery. A caveat is where a number goes
    when the summary may not hold it, so the summary's rules apply there too."""
    pool = pool_of(answer)
    # read as shown: a caveat that only looks like code's ("Ｎot current as of ...") is dropped, as one that copies
    # code's opening exactly always was (code writes its own)
    return [c for c in model_caveats(answer)
            if not text_problems(c, pool) and not direction_problems(answer, c) and not normal(c).startswith(CODE_CAVEATS)
            and not (plumbing and _PLUMBING.search(normal(c))) and not (asked and echoes(c, asked, ECHO_CAVEAT))]


# ---- a caveat of the model's that code's own caveat already says ------------------------------------------
# Code writes some caveats itself, so the model cannot leave them out (CODE_CAVEATS). The model often writes the
# same point too, and the reader has it twice; and one caveat it writes is a guess that code's lines answer. In the
# adviser's answer review of 27 Dec 2026: the AIS point twice (questions 001 and 002), the shorter history twice
# (043), and "a later EIA report may have been published since" above code's own line that the next one is due
# on 2026-12-30 (018). Such a caveat of the model's is left out. Nothing here judges a summary: a caveat that is
# dropped takes only its own words with it, and code's caveat on the same point stays.
# Only the plain repeat goes (the reviewer, 27 Dec 2026: the first form dropped any caveat that touched the point,
# among them "All 388 days since 2025-12-01 fall inside the disruption", "a report on Chinese crude stocks may be
# available elsewhere" and "ships that broadcast a false position are counted where they say they are, so the count
# may be high"). So each of the three has a shape of its own, and a caveat with a figure of its own always stays:
#   - the AIS point: a word for the broadcast AND the statement that such a ship is not counted, and no number;
#   - the shorter history: the day it begins, the count of its days AND the years asked for, and no other number
#     but a count of the observations in that same stretch ("388 days since 2025-12-01 (269 observations), not the
#     three years asked": the live answer of 28 Dec 2026 said the short history three times, idea 480);
#   - a later report: a word for LATER before the report, or "may have been published since".
_AIS_POINT = re.compile(r"\bAIS\b|\btransponders?\b|\bgo(?:es|ing|ne)?\s+dark\b|\bbroadcast(?:s|ing)?\b", re.I)
_NOT_COUNTED = re.compile(r"\b(?:not|never)\s+(?:be\s+)?(?:counted|included|captured|recorded|seen|in\s+(?:it|the\s+count))\b|"
                          r"\bnot\s+(?:a\s+measure|the\s+number)\s+of\s+(?:the\s+)?(?:ships|vessels|tankers)\b|\bminimum\b", re.I)
_LATER = r"(?:later|newer|more\s+recent|subsequent|fresher)"
_OUT = r"(?:published|released|issued|out|available)(?!\s+of\b)"
_MAY_BE_OUT = re.compile(rf"\b{_LATER}\s+(?:[\w'-]+\s+){{0,2}}?(?:reports?|releases?|figures?|data|weeks?|updates?)\b[^.;,]*\bmay\s+(?:already\s+)?"
                         rf"(?:have\s+been|be|now\s+be)\s+{_OUT}\b|"
                         r"\bmay\s+(?:already\s+)?have\s+been\s+(?:published|released|issued)\s+since\b", re.I)


_OBSERVATIONS = re.compile(r"(?<![\w.])(\d+)\s+(?:(?:daily|weekly|trading)\s+)?(?:observations?|values|data\s+points)\b", re.I)
#   - the reserve's barrels: the statement that the data does not show (say, establish) where they went or came from
#     ("do not show whether the released barrels reached commercial tanks, refiners or exporters", "the series do not
#     show which": the adviser's read of a paid check, 30 Dec 2026, found the point said twice in five answers)
_NOT_SHOWN = re.compile(r"(?:\b(?:not|nothing|cannot)\b|n't\b)[^.;]*?\b(?:shows?|shown|says?|establish(?:es)?|tells?)\b", re.I)
_WHERE_OR_WHICH = re.compile(r"\b(?:where|whether|which)\b", re.I)
_BARRELS_MOVED = re.compile(r"\b(?:went|go|goes|gone|came|come|reach(?:ed|es)?|ended)\b", re.I)


def _where_they_went(text: str) -> bool:
    return bool(_NOT_SHOWN.search(text) and _WHERE_OR_WHICH.search(text) and _BARRELS_MOVED.search(text))


_HORMUZ_NOT_OIL = re.compile(r"\bbarrels?\b|\bcargo(?:es)?\b|\boil\b", re.I)
_HORMUZ_DENIES = re.compile(r"\b(?:not|no|neither|nor|nothing|cannot|never|without)\b|n't\b", re.I)
# words of the point itself that code's two lines do not hold ("neither count shows how many barrels moved through the strait")
_HORMUZ_POINT = {"show", "shown", "tell", "measure", "many", "moved", "move", "through", "strait", "hormuz", "cargoe", "both", "minimum",
                 "transited", "these", "they", "them", "do", "doe", "can", "cannot", "nor", "only", "each", "one", "two", "ukmto", "tanker",
                 "missing", "missed", "misse", "omit", "omitted", "switch", "switched", "switche", "dark", "there", "volume", "crude", "amount",
                 "cargo", "their", "go", "went"}
_VERDICT_WORD = re.compile(r"\b(?:loose|tight)\b", re.I)
_JOINING = {"a", "an", "the", "is", "are", "was", "were", "it", "this", "that", "but", "and", "so", "in", "of", "on", "to", "at", "as",
            "with", "also", "though", "although", "however", "which", "while", "read", "still", "here", "by", "for"}
_MEASURE_NAME = {"managed", "money", "net"}       # "WTI managed-money net": the measure behind "fund positioning in WTI"


def said_by_code(caveat: str, code: list[str]) -> str:
    """Why a caveat of the model's adds nothing to the caveats code writes ("" when it does add something)."""
    text = normal(caveat)
    plain = _blank_dates(text).replace(",", "")
    if (any(c.startswith("Counted from broadcast positions: ") for c in code) and _AIS_POINT.search(text)
            and _NOT_COUNTED.search(text) and not re.search(r"\d", plain)):
        return "code's caveat on counts from broadcast positions says it"
    for c in code:
        cut = SHORTER.search(c)
        if not (cut and cut["first"] in text):
            continue
        numbers = set(re.findall(r"(?<![\w.])\d+(?:\.\d+)?", plain))
        years = {int(m[1]) if m[1].isdigit() else _YEARWORD[m[1].lower()] for m in _WINDOW.finditer(text)}
        observed = set(_OBSERVATIONS.findall(plain))       # how many values the stretch holds: the stretch said again
        if (cut["days"] in numbers and int(cut["years"]) in years and numbers - observed <= {cut["days"], cut["years"]}
                and len(_ISO.findall(text)) == 1):
            return "code's caveat on the shorter history says it"
    if any(c.startswith(("Next scheduled release: ", "Not current as of ")) for c in code) and _MAY_BE_OUT.search(text):
        return "code's own lines say what is current and when the next release is due"
    # the reserve's barrels: code's line under a reading of crude with the reserve (readings.RESERVE_CAUSE). In a paid
    # check of 30 Dec 2026 the model wrote the same point above it in four answers of six. A caveat with a figure
    # of its own, or one that says something else of the reserve, stays.
    if (any(c.startswith("The data does not show where the barrels") for c in code) and RESERVE_NAMED.search(text)
            and _where_they_went(text) and not re.search(r"\d", plain)):
        return "code's caveat on the reserve's barrels says it"
    # ships are not barrels: code's line under the reading of Hormuz traffic (readings.HORMUZ_NOT_BARRELS). The model
    # wrote the point above it in thirteen answers of fourteen (the paid check of 30 Dec 2026: "Neither count says how
    # many barrels passed; a transit is one ship, not a cargo."). Left out only when it denies, speaks of barrels, a
    # cargo or oil, holds no figure, and every word of it is one of the point's own or of code's two lines there
    # (that one and the line on counts from broadcast positions): a caveat with a word of its own stays.
    if any(c.startswith("Ships, not barrels: ") for c in code) and _HORMUZ_NOT_OIL.search(text) and _HORMUZ_DENIES.search(text) \
            and not re.search(r"\d", plain):
        lines = " ".join(normal(c) for c in code if c.startswith(("Ships, not barrels: ", "Counted from broadcast positions: ")))
        if _stems(plain) - _stems(lines) <= _JOINING | _HORMUZ_POINT:
            return "code's caveat that ships are not barrels says it"
    # the lines against the balance: code's own caveat under the evidence scorecard (readings.counter_line). The live
    # model wrote one of its lines again above it ("Fund positioning in WTI reads loose, but it is sentiment and is
    # not counted in the balance.", the live answer of 30 Dec 2026; "Fund positioning reads loose (WTI managed-money
    # net at the 4.6 percentile), but ...", 29 Dec; idea 509). Left out only when it says a verdict and every word and
    # every number of it stands in code's line (but for joining words and the measure's own name): a caveat that
    # adds a word of its own, a figure of its own or another line stays.
    for c in code:
        if c.startswith("Against the balance of the evidence: ") and _VERDICT_WORD.search(text):
            line = normal(c).replace(",", "")
            if (_stems(plain) - _stems(line) <= _JOINING | _MEASURE_NAME
                    and set(re.findall(r"(?<![\w.])\d+(?:\.\d+)?", plain)) <= set(re.findall(r"(?<![\w.])\d+(?:\.\d+)?", line))):
                return "code's line against the balance says it"
    return ""


# ---- direction -------------------------------------------------------------------------------

_CHANGE_UP = {"up", "rose", "risen", "rise", "rising", "increase", "increased", "gain", "gained", "climbed", "jumped",
              "build", "built", "grew", "added", "raised", "lengthened", "bought", "higher",
              # how a forecast and its revisions are said, in the present tense (the tester's probe of the outlook
              # reading, 27 Dec 2026: "EIA raises ...", "demand to grow by ..." were sent back for no direction)
              "rises", "raises", "lifted", "lifts", "grow", "grows"}
_CHANGE_DOWN = {"down", "fell", "fallen", "fall", "falling", "decrease", "decreased", "decline", "declined", "dropped",
                "drop", "draw", "drew", "shrank", "lost", "cut", "reduced", "trimmed", "slipped", "shed", "sold", "lower",
                "falls", "cuts", "lowered", "lowers"}
# Not "growth": in "EIA cut demand growth by 0.06" it stands nearer the figure than the verb and would say a rise.
# Right after a change and its unit, these say which way: "11.00 dollars per barrel lower than", "11.00 below its ...".
_AFTER_UP, _AFTER_DOWN = {"higher", "up", "above", "more"}, {"lower", "down", "below", "fewer", "less"}
# A clause that one of these words opens and a comma closes has a subject of its own, and its direction word is not
# the figure's: "As demand rose, WTI is 1.20 USD/bbl lower on the week" passed for a rise of WTI, and "As refiners cut
# runs, WTI is 1.20 USD/bbl higher" was refused (the reviewer, 27 Dec 2026). Not every comma: in "rose 1.20 dollars a
# barrel, or 1.38%, to 88.10" the verb is the percent's too.
# The same for a clause that a comma closes and "and" or "but" follows: "Demand grows, and WTI is 1.20 lower".
_CLAUSE_OPENS = {"as", "while", "despite", "although", "whereas", "when", "since", "after", "before", "once", "if", "though",
                 "because", "with", "until"}
_CLAUSE_JOINS = re.compile(r"\s*(?:and|but)\b", re.I)
_LEVEL_UP, _LEVEL_DOWN = {"above", "over", "premium"}, {"below", "under", "beneath", "discount"}
# For a balance's figures against usual only (keys ending _vs_usual), "higher/lower/more/less/fewer than usual" are
# read too: "1,235 thousand barrels a day lower than usual" passed when the flow ran above (an independent review,
# 19 Dec 2026). Not for every level: tried on all of them the same day, the words refused twelve true sentences of
# prose_controls.py about spreads ("the spot spread of 3.41 dollars is lower than the premium of 4.88").
_USUAL = {"usual"}
_USUAL_UP, _USUAL_DOWN = {"higher", "more"}, {"lower", "less", "fewer"}
_AVERAGE = {"average", "norm", "usual", "mean"}
# the words of a unit written straight after a number, stepped over when looking for "above" or "below"
_UNIT_AFTER = {"thousand", "million", "billion", "barrels", "barrel", "a", "per", "day", "dollars", "dollar", "percent",
               "percentage", "points", "point", "contracts", "cents", "gallon", "tonne", "bcf", "kb", "mb"}
_SMALL = {"a", "an", "the", "its", "on", "of", "per", "date"}
_NEGATION = {"not", "no", "longer", "unlike", "never", "isn", "neither", "nor", "without", "than"}
_HIGH = {"high", "highest", "top", "upper", "elevated", "rich"}
_LOW = {"low", "lowest", "bottom", "lower", "depressed", "cheap"}
# "stretched" names either tail, as the watch's own flag does ("funds are stretched short", readings.watch): the side
# word after it decides. It sat in _HIGH until 24 Nov 2026 and sent the watch's true sentence back in most runs.
# "Stretched long" counts as a high word and "stretched short" as a low one where they are WRONG; neither excuses a
# plain word of the other side: "high and stretched short, at the 1.9 percentile" is refused (the adversary's H2b).
_STRETCHED = {"long": "high", "short": "low"}
_SHAPES = ("backwardation", "contango")


def _words(text: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9]*", text)} - _SMALL


# The words each side of a survey reading's gaps is written with (readings.survey_breakeven, survey_forecast). A gap
# named a_minus_b is held to its side by the words of its name, and for these gaps the name's words are not the
# words a sentence uses: the reading's own text says "the firms' average" and "the price they saw", so "the 2027-12
# contract is 6.22 above the firms' average" (it is below) was never judged; only "above the firms' forecast" was
# (the tester's S1, 21 Dec 2026: six of seven wrong sentences passed, and which way this gap points IS the answer).
# The name's words also took in "year" and "end" for the contract, which describe the forecast as well ("the
# year-end forecast"), so a true sentence could be refused. Each side therefore has its words written out: those
# its text uses and the plain ones a reader would, none shared between the two sides of one gap.
# The people of the survey are words of the side that is theirs: the forecast they gave, the price they need.
_SURVEY_PEOPLE = frozenset({"firms", "firm", "executives", "producers"})
_SIDE_WORDS = {
    "forecast": {"forecast", "forecasts", "average", "expect", "expects", "expected", "expectation", "expectations"} | _SURVEY_PEOPLE,
    "year_end_contract": {"contract", "contracts", "future", "futures", "market", "curve"},
    "front": {"front", "month", "prompt", "nearby", "m1"},
    "spot_when_surveyed": {"spot", "when", "while", "saw", "stood", "collected", "surveyed", "answered", "reference", "then"},
    "year_ahead": {"year", "ahead", "out", "later", "m12"},
    "new_well": {"new", "well", "wells", "drill", "drilling"} | _SURVEY_PEOPLE,
    "existing_wells": {"existing", "well", "wells", "operating", "expenses", "costs"} | _SURVEY_PEOPLE,
}


# M1 is the front month, and a sentence says "the front month" far more often than "M1". Without these words a gap
# to M1 was held to its side only when M1 was the subject: "M12 is 15.09 above the front month" passed for a curve in
# backwardation, in dollars and in percent (the tester, 22 Dec 2026). "month" is not one of them: "the second month"
# and "the twelfth month" are the other side.
_FRONT_MONTH = frozenset({"front", "prompt"})
# A later month is written by its place as often as by its name: "the twelfth month", "the second month". Without
# these words "the front month sits 10.46 dollars below the twelfth month" was never judged for a curve in
# backwardation, and the true sentence with "above" and the bracket "(M1 minus M12)" after it was refused, because
# the first side word found after "above" was the bracket's M1 (an independent tester, 1 Jan 2027: the rule had
# sent that true sentence back nine times in six release gates). "month" itself stays out, as above.
_MONTH_PLACE = {2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth", 7: "seventh", 8: "eighth", 9: "ninth",
                10: "tenth", 11: "eleventh", 12: "twelfth", 13: "thirteenth", 14: "fourteenth", 15: "fifteenth",
                16: "sixteenth", 17: "seventeenth", 18: "eighteenth"}
# The far end of a curve, where a reading's gap runs from M1 to its last month: "the back of the curve", "the far end",
# "the deferred contract". Given to the last month's side of that one gap (`_signed`), never to M2's.
_FAR_END = frozenset({"back", "far", "deferred"})
# "Back" and "far" are plain adverbs far more often than they are the end of a curve ("a week back", "so far"), and a
# place word often counts something else ("the second week of December", "the second quarter"). Taken for the month
# there, true sentences about a gap's own history were refused (an independent tester's review of 7107798, 1 Jan
# 2027). "Back" and "far" name the far end only after "the", "its", "their" or the curve's name, or before "of",
# "end", "month", "contract" or "dated"; a place word does not name a month when a stretch of time follows it.
_FAR_ADVERB = frozenset({"back", "far"})
_FAR_BEFORE = frozenset({"the", "its", "their", "s", "curve", "curves"})
_FAR_AFTER = frozenset({"of", "end", "month", "months", "contract", "contracts", "dated"})
_NOT_A_MONTH_AFTER = frozenset({"week", "weeks", "quarter", "quarters", "half", "day", "days", "year", "years", "time"})


def _names_a_side(words: list[str], i: int) -> bool:
    """Whether the side word at `i` is used as the name of a side, by the words beside it."""
    w, after = words[i], words[i + 1:i + 2]
    if w in _FAR_ADVERB:
        return bool((i and words[i - 1] in _FAR_BEFORE) or (after and after[0] in _FAR_AFTER))
    if w in _MONTH_PLACE.values():
        return not (after and after[0] in _NOT_A_MONTH_AFTER)
    return True


# A server metric that is a gap, with the side it holds FIRST. The server's key for the Brent curve's slope is
# `m1_m12`, and it holds M12 minus M1 (negative in backwardation): the name reads the other way round. An answer
# wrote "M1 minus M12 at -17.32 dollars a barrel" from it and passed every check; it is M12 minus M1 that is -17.32
# (the adviser's question 131, 23 Dec 2026). The key is the server's and stays. Here it is read as what it holds:
# its level words are held to the right side, and the model's note says which way it runs (engine.signals).
SERVER_GAPS = {"metric.m1_m12": ("M12", "M1")}


def _side_words(part: str) -> set[str]:
    """The words one side of a gap is written with: written out above for a survey reading's sides, the words of
    the name for every other gap (brent, wti, M1, spot ...), and for M1 the words of the front month as well."""
    if part in _SIDE_WORDS:
        return _SIDE_WORDS[part]
    words = _words(part.replace("_", " "))
    places = {_MONTH_PLACE[int(w[1:])] for w in words if re.fullmatch(r"m\d+", w) and int(w[1:]) in _MONTH_PLACE}
    if "future" in words:
        # The reading says "its 2027-03 future"; a sentence says "its futures". Without the plural the side had no
        # word a sentence uses: "spot Brent sat 0.91 above its futures and spot WTI 2.54 above its own", true, was
        # sent back twice in the release gate of 1 Jan 2027, because the first side word after "above" was the
        # "spot" of the next clause, and the plain false "spot Brent was 0.91 below its own futures" passed.
        words = words | {"futures"}
    if part.startswith("its_"):
        # "and spot WTI 2.54 above its own": the thing's own future, named by "its own" (`_pointed_at` passes over
        # an "own" that a side's name follows)
        words = words | {"own"}
    return words | places | _FRONT_MONTH if "m1" in words else words | places


# After "premium" or "discount", the words that say the next thing is what it is measured against: "the premium over
# M12 is 16.41 percent". "The discount of M12 is 16.41 percent" names whose discount it is, and is not read so.
_AGAINST = frozenset({"over", "to", "against", "versus", "vs", "above", "below"})


def _pointed_at(tail: list[str], sides: set[str]) -> str | None:
    """The first side word among the six words after "above" or "below": the thing the level word points at.

    One phrase is read past. The firms gave the forecast AND saw the price, so in "below the price the firms saw"
    and "below what the firms saw" the people are the subject of "saw", and "saw" names the side (the price while
    the survey was collected). With "firms" taken as the forecast there, those two true sentences were refused (the
    tester's review of 3240c12). Only a survey person directly before "saw" is passed over, and only for a gap one
    of whose sides "saw" is a word of. A first try made the people a last resort after every other side word, and
    that loosened the check: "6.22 above the executives' view of the market" was then decided by "market" and
    passed for a contract that is below (the tester's review of e4e3062). The people stay ordinary side words."""
    for i, w in enumerate(tail[:6]):
        if w in sides and not (w in _SURVEY_PEOPLE and "saw" in sides and tail[i + 1:i + 2] == ["saw"]):
            # "above the last month (M1 minus M12)": the two names round "minus" say how the gap is worked out, not
            # what the level word points at. Taken as that, the bracket's M1 turned a true sentence round. Only
            # where a name stands on BOTH sides of "minus": in "below M12 (minus 12.93 percent)" the M12 is what
            # "below" points at, and a first form that stepped over any name beside "minus" let that false
            # sentence pass (the tester's review of 7107798).
            if ((tail[i + 1:i + 2] == ["minus"] and tail[i + 2:i + 3] and tail[i + 2] in sides | {"the"})
                    or (i > 1 and tail[i - 1] == "minus" and tail[i - 2] in sides)):
                continue
            if not _names_a_side(tail, i):
                continue
            # "Own" stands for the thing's own future only where no name follows it: in "below their own spot price"
            # the name after it is what the level word points at. Read as the future there, it turned "Brent futures
            # were 0.91 below their own spot price", true, round (the tester's early look at this change, 1 Jan 2027).
            if w == "own" and tail[i + 1:i + 2] and tail[i + 1] in sides:
                continue
            return w
    return None


def _with_far_end(part: str, words: set[str], values: dict) -> set[str]:
    """The side's words, with the far end's where the part is the last month of the reading's own curve: the highest
    M<n> among the reading's values, and not the second month."""
    m = re.fullmatch(r"M(\d+)(_a_week_earlier)?", part)
    months = [int(k[1:]) for k in values if re.fullmatch(r"M\d+", k)]
    # A reading that carries a gap to a later month without the months themselves (the evidence on tightness has
    # WTI's and Brent's M1 minus M12 and no curve): the gap's own later month is the far end, unless it is M2.
    if m and int(m.group(1)) > 2 and (not months or int(m.group(1)) == max(months)):
        return words | _FAR_END
    return words


def _signed(answer: DeskAnswer) -> tuple[list[float], list[tuple[float, set[str], set[str], tuple[str, str] | None]], list[float]]:
    """(changes, levels, quiet changes). A level is (value, words for the first thing, words for the second, base):
    positive means the first is above the second. A quiet change is a snapshot metric that is itself a change
    ("QoQ change of 0.55", the server's own words): it needs no direction word, but a wrong one is still wrong.

    `base` is set for a gap in percent, x_minus_y_pct = (x - y) / y: (x, y) as the value's name has them. Such a
    figure is true of x against y only. "y is that many percent above x" is the same gap as a percent of x, which is
    another number, so the level word may point at y alone (`_direction_released`)."""
    moves: list[float] = []
    quiet: list[float] = []
    levels: list[tuple[float, set[str], set[str], tuple[str, str] | None]] = []
    for f in answer.facts:
        moves += [x for x in (f.change_abs, f.change_pct) if x]
        if f.change_abs:  # the change in million barrels (pool_of) is a change too
            moves += list(also_in(f.units or "", f.change_abs).values())
    for s in answer.spreads:
        a, b = _words(s.name_a), _words(s.name_b)
        if s.spread:
            levels.append((s.spread, a - b, b - a, None))
    for r in answer.readings:
        for k, v in r.values.items():
            if not v:
                continue
            if "change" in k:
                # A usual change (the norm for the time of year, readings.evidence) is a yardstick, not this period's
                # move. Beside a change of the same sign it needs no direction word of its own: "a build of 5,280
                # against a usual 5,492" carries "build" over (the sweep's crude_tight send-back, 24 Nov 2026). Of the
                # other sign it needs its own, or the reader carries the wrong one over. A wrong word is refused either way.
                vals = [v, *also_in(r.value_units.get(k) or "", v).values()]
                partner = r.values.get(k.replace("usual_", "")) if "usual_" in k else None
                same_way = partner is not None and partner * v > 0
                (quiet if k.startswith("metric.") or same_way else moves).extend(vals)
            elif k in SERVER_GAPS:
                a, b = (_side_words(x) for x in SERVER_GAPS[k])
                a = a | _FAR_END  # the server's gap runs to M12, the far end of the curve it is read from
                levels.append((v, a - b, b - a, None))
            elif "_minus_" in k:
                first, second = k.split("_minus_", 1)
                based = second.endswith("_pct")
                second = second.removesuffix("_pct")
                a, b = _side_words(first), _side_words(second)
                a, b = _with_far_end(first, a, r.values), _with_far_end(second, b, r.values)
                levels.append((v, a - b, b - a, (first, second) if based else None))
            elif k.endswith("_vs_usual"):
                # a balance's flows and its stock swing against the usual for the same weeks (balance.py); the same
                # figure in million barrels (also_in) is held to the same side: "1.24 million barrels a day below
                # usual" passed when production ran above (an independent review, 19 Dec 2026)
                for x in (v, *also_in(r.value_units.get(k) or "", v).values()):
                    levels.append((x, set(), _USUAL, None))
            elif k in ("difference", "difference_pct", "delta_vs_avg", "pct_vs_avg") or k.endswith("_vs_5y_pct"):
                levels.append((v, set(), _AVERAGE, None))
    return moves, levels, quiet


def _shape_problems(answer: DeskAnswer, words: list[str]) -> list[str]:
    """A curve's shape word must be the reading's own, and not negated."""
    notes = [re.match(r"[a-z]+", r.note.lower()) for r in answer.readings if r.key.startswith("curve:")]
    shapes = {m.group() for m in notes if m}
    if len(shapes) != 1 or not shapes <= set(_SHAPES):
        return []  # no curve, two curves of different shape, or a mixed curve: nothing to hold the prose to
    right = shapes.pop()
    wrong = _SHAPES[1 - _SHAPES.index(right)]

    def uses(shape: str) -> tuple[bool, bool]:  # (said plainly, said at all)
        at = [i for i, w in enumerate(words) if w.startswith(shape[:9])]
        return any(not set(words[max(0, i - 3):i]) & _NEGATION for i in at), bool(at)

    right_plain, right_any = uses(right)
    wrong_plain, _ = uses(wrong)
    if wrong_plain:
        return [f"the summary says {wrong}; the curve is in {right}"]
    if right_any and not right_plain:
        return [f"the summary denies {right}; the curve is in {right}"]
    return []


def _slope_problems(answer: DeskAnswer, words: set[str]) -> list[str]:
    """'Steepened' or 'flattened' must be the word the curve reading itself wrote."""
    said = {w for w in ("steepened", "flattened") for r in answer.readings if r.key.startswith("curve:") and f"has {w}" in r.context}
    if len(said) != 1:
        return []
    right = said.pop()
    wrong = "flattened" if right == "steepened" else "steepened"
    if any(w.startswith(wrong[:6]) for w in words) and not any(w.startswith(right[:6]) for w in words):
        return [f"the summary says the curve {wrong}; the reading says it {right}"]
    return []


# ---- which end of a curve moved (readings.curve_move) ----
# The reading's own text says how the gap between the two ends changed and how the ends moved. A clause that says
# the opposite carries no number, so nothing above sees it: "the curve flattened", "the backwardation eased", "the
# gap narrowed", "both ends moved the same way", "the first-month contract moved more" and "only the front of the
# curve moved" all passed over a reading that said the gap rose and the two ends moved apart (the tester, 22 Dec
# 2026). These are held to the reading. Not held: a clause of another kind ("the move was small at the far end").
_GAP_WIDER = {"widened", "widening", "steepened", "steepening", "deepened", "deepening", "wider"}
_GAP_NARROWER = {"narrowed", "narrowing", "flattened", "flattening", "eased", "easing", "shrank", "shrunk", "shrinking", "narrower"}
_GAP_SUBJECT = {"gap", "curve", "backwardation", "contango"}
# another thing that can widen or narrow: the word belongs to the last of these, or of the subjects, before it
_GAP_OTHER = {"crack", "cracks", "spread", "spreads", "margin", "margins", "differential", "differentials", "discount",
              "premium", "arbitrage", "stocks", "inventories", "range"}
_IF = {"if", "would", "until", "unless", "should", "could", "may", "might", "when", "whether", "once"}
_MOSTLY = {"mostly", "mainly", "largely", "primarily", "chiefly", "predominantly"}
# a sentence that names another market than the reading's is about two markets, or about the other one
_CURVE_MARKETS = {"brent", "wti", "oman", "dubai", "rbob", "gasoline", "heating", "gasoil", "diesel", "ttf", "nbp", "jkm", "henry"}
_FROM_AN_END = {("driven", "by"), ("led", "by"), ("caused", "by"), ("came", "from"), ("comes", "from"), ("coming", "from"), ("due", "to"), ("because", "of")}
_ONE_END_ONLY = {"entirely", "solely", "wholly", "exclusively", "purely"}
_END_NAME = {"front": "first-month", "far": "twelfth-month"}
_OTHER_END = {"front": "far", "far": "front"}


def _ends_named(toks: list[str]) -> list[tuple[int, str]]:
    """(position, which) for each contract of a curve a sentence names: 'front', 'far', or 'second' for the one between."""
    out = []
    for i, t in enumerate(toks):
        nxt, prev = (toks[i + 1] if i + 1 < len(toks) else ""), (toks[i - 1] if i else "")
        if t in ("first-month", "front", "front-month", "front-end", "m1") or (t in ("first", "near", "nearest") and nxt in ("month", "end", "contract")):
            out.append((i, "front"))
        elif (t in ("twelfth-month", "far-end", "back-end", "m12") or (t in ("twelfth", "far", "back") and nxt in ("month", "months", "end", "contract"))
              or (t == "back" and prev == "the" and nxt != "to")):
            out.append((i, "far"))
        elif t in ("second-month", "m2") or (t == "second" and nxt in ("month", "contract")):
            out.append((i, "second"))
    return out


_ROSE = {"rose", "risen", "increased", "gained", "climbed", "jumped", "grew"}
_FELL = {"fell", "fallen", "decreased", "declined", "dropped", "slipped", "lost", "shed"}
_GAP_WIDENED, _GAP_NARROWED = {"widened", "steepened", "deepened"}, {"narrowed", "flattened", "eased", "shrank", "shrunk"}
_GAP_WIDEN, _GAP_NARROW = {"widen", "steepen", "deepen"}, {"narrow", "flatten", "ease", "shrink"}
# the words that may stand between "gap" (or "backwardation", "contango") and its verb, and the more that may when the
# gap is named by its two ends ("the gap between the first-month and twelfth-month contracts rose")
_GAP_TO_VERB = {"has", "have", "also", "itself", "then", "again", "not", "did", "minus", "first", "twelfth", "in", "brent", "wti", "of", "the",
                "curve", "which", "was"}
_GAP_BETWEEN = {"between", "the", "and", "two", "ends", "both", "contract", "contracts", "month", "months", "end", "of", "curve", "s", "first",
                "second", "twelfth", "first-month", "twelfth-month", "front", "front-month", "far", "back", "near", "nearest", "prompt", "m1",
                "m12", "brent", "wti", "futures", "them"}


def _curve_move_problems(answer: DeskAnswer, text: str) -> list[str]:
    """What the prose says of the gap between a curve's two ends, and of how the ends moved, against the one reading
    of it (readings.curve_move). With no such reading, or two of them (two markets or two stretches, which may
    differ), there is nothing single to hold the prose to."""
    moved = [r for r in answer.readings if r.key.startswith("curve_move:")]
    if len(moved) != 1:
        return []
    v = moved[0].values
    if not {"first_month_change", "twelfth_month_change", "gap", "gap_before"} <= set(v):
        return []
    change = {"front": round(v["first_month_change"], 2), "far": round(v["twelfth_month_change"], 2)}
    front, far = change["front"], change["far"]
    more = "front" if abs(front) > abs(far) else "far" if abs(far) > abs(front) else None
    own = moved[0].context.split("So the gap ", 1)[-1].split(" These are changes", 1)[0] if "So the gap " in moved[0].context else ""
    says = f'the reading says: "So the gap {own}"' if own else "say what the reading's own text says"
    # the gap as a width: a contango that grows is a wider gap too. Not held when the curve changed sides, or when
    # a curve reading in the same answer says the other word of its own (one week against this stretch)
    width = round(abs(v["gap"]) - abs(v["gap_before"]), 2)
    side = (width > 0) - (width < 0)  # 1 wider, -1 narrower, 0 as wide as it was
    slope = {w for w in ("steepened", "flattened") for r in answer.readings if r.key.startswith("curve:") and f"has {w}" in r.context}
    agree = {"steepened"} if side > 0 else {"flattened"} if side < 0 else set()
    hold_gap = v["gap"] * v["gap_before"] >= 0 and (not slope or slope == agree)
    width_said = "wider than it was" if side > 0 else "narrower than it was" if side < 0 else "as wide as it was"
    gap_said = (f"the gap between the first-month and twelfth-month contracts is {width_said} "
                f"({v['gap_before']:.2f} before, {v['gap']:.2f} now): {says}")
    problems: list[str] = []

    def add(p: str) -> None:
        if p not in problems:
            problems.append(p)

    for sentence in re.split(r"(?<=[.!?;:])\s+", _blank_dates(text).lower()):
        toks = re.findall(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", sentence)
        if not toks:
            continue
        said = set(toks)
        # Left alone: a sentence that names another market ("WTI and Brent front-month futures moved in opposite
        # directions", "the gap between Brent and WTI narrowed") and one about a single day ("unchanged on the day"):
        # both were refused, true, over a reading of one curve and one stretch (the tester, 22 Dec 2026)
        if said & (_CURVE_MARKETS - {moved[0].key.split(":")[1]}) or " on the day " in f" {' '.join(toks)} ":
            continue
        ends = _ends_named(toks)
        # a sentence that says which end moved more is judged on that; its "not the front" only names the other end
        more_claim = any((t == "moved" and set(toks[i + 1:i + 3]) & {"more", "most", "further", "less", "least"})
                         or (t in ("larger", "bigger", "greater", "smaller") and toks[i + 1:i + 2] in (["move"], ["moves"], ["change"]))
                         for i, t in enumerate(toks))
        # a figure that is not one of this reading's: the sentence is about something else as well
        # (the 1 of "M1" is a name's, not a figure)
        written = [_parse(n.rstrip(",")) for n in re.findall(r"(?<![a-z0-9.])\d[\d,]*(?:\.\d+)?(?![a-z])", _DELIVERY_MONTH.sub(" ", sentence))]
        foreign = any(not any(_quotes(x, n, dp) for x in v.values()) for n, dp in written)

        def nearest(i: int, back: int, ahead: int) -> str | None:
            """The contract named nearest before position i (within `back` words), else the first after it."""
            before = [w for j, w in ends if 0 < i - j <= back and "not" not in toks[max(0, j - 2):j]]
            after = [w for j, w in ends if 0 < j - i <= ahead]
            return before[-1] if before else after[0] if after else None

        def negated(i: int, back: int = 3) -> bool:
            return bool(set(toks[max(0, i - back):i]) & _NEGATION)

        # the gap's direction
        if hold_gap and not said & _IF:
            about = _GAP_SUBJECT | ({"spread"} if said & {"twelfth-month", "twelfth", "first-month", "contracts", "m12"} else set())

            def of_the_gap(i: int) -> bool:
                last = next((w for w in reversed(toks[:i]) if w in about | _GAP_OTHER), None)
                return last in about or (last is None and bool(set(toks[i + 1:i + 4]) & about))

            def family(i: int) -> int:
                """1 for a word of a wider gap, -1 of a narrower one. "Steeper" and "flatter" only against an earlier
                time ("steeper than a month ago"): alone they also describe one part of a curve against another."""
                timed = toks[i + 1:i + 2] == ["than"] and bool(set(toks[i + 2:i + 8]) & {"ago", "before", "earlier", "was", "then"})
                return (1 if toks[i] in _GAP_WIDER or (toks[i] in ("steeper", "deeper") and timed) else
                        -1 if toks[i] in _GAP_NARROWER or (toks[i] in ("flatter", "shallower") and timed) else 0)

            right_said = any(side and family(i) == side and not negated(i) for i in range(len(toks)))
            for i, t in enumerate(toks):
                if family(i) and family(i) != side and not negated(i) and not right_said and of_the_gap(i):
                    add(f"the summary says '{t}'; {gap_said}")
                # the true direction denied: "the curve did not flatten", "the gap has not widened"
                denied = (1 if t in _GAP_WIDENED or (t in _GAP_WIDEN and toks[max(0, i - 1):i] in (["not"], ["t"])) else
                          -1 if t in _GAP_NARROWED or (t in _GAP_NARROW and toks[max(0, i - 1):i] in (["not"], ["t"])) else 0)
                if denied and denied == side and "not" in toks[max(0, i - 3):i] and of_the_gap(i):
                    add(f"the summary says 'not {t}'; {gap_said}")
        # the gap's own verb, and the backwardation's: "the gap fell over the 31 days" when it rose passed, the plainest
        # wrong clause there is: the lists above had widened and narrowed and not the reading's own rose and fell (the
        # tester, 22 Dec 2026). The gap is first minus twelfth, so its verb goes by its change; a backwardation or a
        # contango that "increased" goes by its width. The verb is the first one after the word
        # (only a few small words may stand between); in "the gap between the front and the far end rose" the ends are
        # part of the gap's name
        if not foreign and not said & _IF and (not slope or slope == agree):
            for i, t in enumerate(toks):
                is_gap = t == "gap" or (t == "spread" and said & {"twelfth-month", "twelfth", "first-month", "contracts", "m12"})
                if not is_gap and not (t in ("backwardation", "contango") and v["gap"] * v["gap_before"] >= 0):
                    continue
                named = is_gap and "between" in toks[i + 1:i + 3]
                # Only these words may stand between the word and its verb; any other ends the search. (The first form
                # listed the words that END it, so the verb of the next subject was read as the gap's: "with the curve
                # in backwardation, refinery runs dropped and imports fell" was told "the summary says the backwardation
                # dropped". The tester, 22 Dec 2026, whose list this is.)
                may_stand = _GAP_TO_VERB | (_GAP_BETWEEN if named else set())
                for j in range(i + 1, min(len(toks), i + 16)):
                    if toks[j] not in _ROSE | _FELL and toks[j] not in may_stand:
                        break
                    if toks[j] in _ROSE | _FELL and toks[j - 1] not in ("which", "that", "it"):
                        actual = round(v["gap"] - v["gap_before"], 2) if is_gap else width
                        if not negated(j) and not (actual > 0 if toks[j] in _ROSE else actual < 0):
                            add(f"the summary says the {t} {toks[j]}; {gap_said}" if not is_gap else f"the summary says the gap {toks[j]}; {says}")
                        break
        # the two ends together
        if not any(w == "second" for _, w in ends):
            for i, t in enumerate(toks):
                if negated(i, 4):
                    continue
                curve_talk = bool(ends) or bool(said & {"ends", "contracts", "curve"})
                if t == "same" and toks[i + 1:i + 2] in (["way"], ["direction"]) and curve_talk and not front * far > 0:
                    add(f"the summary says the ends moved the same way; {says}")
                if t == "opposite" and toks[i + 1:i + 2] in (["directions"], ["direction"], ["ways"]) and curve_talk and not front * far < 0:
                    add(f"the summary says the ends moved in opposite directions; {says}")
                if t == "parallel" and curve_talk and not (front * far > 0 and abs(front - far) <= 0.1 * max(abs(front), abs(far))):
                    add(f"the summary says the curve moved in parallel; {says}")
                if t == "both" and toks[i + 1:i + 2] in (["ends"], ["contracts"]):
                    stop = min([j for j, _ in ends if j > i + 1], default=len(toks))
                    after = toks[i + 2:min(stop, i + 9)]
                    way = next((w for w in after if w in _CHANGE_UP | _CHANGE_DOWN), None)
                    if way and not (front * far > 0 and (front > 0) == (way in _CHANGE_UP)):
                        add(f"the summary says both ends {way}; {says}")
                    elif not way and "moved" in after and not (front and far):
                        add(f"the summary says both ends moved; {says}")
                if t == "neither" and toks[i + 1:i + 2] == ["end"] and toks[i + 2:i + 3] in (["moved"], ["changed"]) and (front or far):
                    add(f"the summary says neither end moved; {says}")
        # which end moved more, which alone
        for i, t in enumerate(toks):
            claim = None  # the end the sentence says moved more
            mostly = False  # ... and that the move was mostly that end's ("mostly", "most of", "driven by")
            if t == "much" and toks[max(0, i - 1):i] == ["as"] and toks[i + 1:i + 2] == ["as"] and "not" in toks[max(0, i - 5):i]:
                # "the front did not move as much as the far end", "though not as much as the far end fell"
                end = nearest(i + 1, 0, 4)
                claim = end if end in _OTHER_END else None
                if claim and claim != more:
                    add(f"the summary says the {_END_NAME[claim]} contract moved more; {says}")
                continue
            if negated(i):
                continue
            if t == "moved" and set(toks[i + 1:i + 3]) & {"more", "most", "further", "less", "least"}:
                end = nearest(i, 6, 8)
                if end in _OTHER_END:
                    claim = end if set(toks[i + 1:i + 3]) & {"more", "most", "further"} else _OTHER_END[end]
            elif t in ("larger", "bigger", "greater", "smaller") and toks[i + 1:i + 2] in (["move"], ["moves"], ["change"]):
                end = nearest(i, 6, 8)
                if end in _OTHER_END:
                    claim = end if t != "smaller" else _OTHER_END[end]
            elif t in _MOSTLY:
                end = nearest(i, 0, 8)
                claim, mostly = (end if end in _OTHER_END else None), True
            elif t == "most" and toks[i + 1:i + 2] == ["of"]:
                end = nearest(i, 4, 8)  # "the front did most of the work", "most of the move was at the far end"
                claim, mostly = (end if end in _OTHER_END else None), True
            elif (t, toks[i + 1] if i + 1 < len(toks) else "") in _FROM_AN_END and len({w for _, w in ends if w in _OTHER_END}) == 1:
                # "the move was driven by the front": said of one end alone, it is the end that moved more. With both
                # ends named the sentence lists them ("because of the front rising and the far end falling")
                end = nearest(i + 1, 0, 4)
                claim, mostly = (end if end in _OTHER_END else None), True
            if claim and claim != more:
                add(f"the summary says the {_END_NAME[claim]} contract moved more; {says}")
            elif claim and mostly and abs(change[claim]) < 2 * abs(change[_OTHER_END[claim]]):
                # "the move came mostly from the back of the curve", with 0.80 at the back and 0.66 at the front (a
                # paid check of 22 Dec 2026): the end that moved more, and not by enough for "mostly"
                add(f"the summary gives the move mostly to the {_END_NAME[claim]} contract; the two ends moved {abs(front):.2f} and "
                    f"{abs(far):.2f}, so say only which moved more; {says}")
            if t in _ROSE | _FELL and toks[i + 1:i + 2] and toks[i + 1] in ("more", "faster", "further", "harder", "less", "slower") and toks[i + 2:i + 3] == ["than"]:
                # "the first-month contract rose faster than the twelfth-month contract": the other end went the same
                # way and less far, unless a verb of its own follows it ("fell more than the front rose")
                subject = next((w for j, w in reversed(ends) if 0 < i - j <= 4), None)
                other = next(((j, w) for j, w in ends if 0 < j - (i + 2) <= 4), None)
                if subject in _OTHER_END and other and other[1] == _OTHER_END[subject]:
                    own_verb = set(toks[other[0] + 1:other[0] + 4]) & (_ROSE | _FELL)
                    same_way = bool(own_verb) or change[other[1]] * change[subject] > 0
                    bigger = abs(change[subject]) > abs(change[other[1]])
                    if not (same_way and bigger == (toks[i + 1] not in ("less", "slower")) and abs(change[subject]) != abs(change[other[1]])):
                        add(f"the summary compares how far the two ends moved, and not as the reading has it; {says}")
            if t == "rather" and toks[i + 1:i + 2] == ["than"]:
                end = nearest(i, 0, 5)
                if end in _OTHER_END and change[end] != 0:
                    add(f"the summary says 'rather than' of the {_END_NAME[end]} contract, which moved too; {says}")
            if t == "not" and not more_claim and not said & (_IF | {"series", "nearby", "nearby-month"}):
                # "the steepening came from the back end falling, not the front rising" (a public answer of 22 Dec 2026,
                # with +0.66 at the front): "not" straight before an end that moved. Not "not only the front", not a
                # sentence about the nearby-month series (the reading's own "not of the nearby-month series M1 and
                # M12"), not "the far end moved more, not the front"
                first = next(((j, w) for j, w in ends if 0 < j - i <= 3), None)
                if first and first[1] in _OTHER_END and change[first[1]] != 0 \
                        and set(toks[i + 1:first[0]]) <= {"the", "from", "at", "in", "of", "because", "by", "to", "on", "a"}:
                    # "not because the front fell", when the front rose, denies what did not happen: true
                    k = first[0] + 1
                    while k < len(toks) and toks[k] in ("contract", "end", "month", "of", "the", "curve"):
                        k += 1
                    verb = toks[k] if k < len(toks) else ""
                    not_so = (verb in _ROSE | {"rising", "increasing", "climbing", "gaining"} and change[first[1]] < 0) \
                        or (verb in _FELL | {"falling", "declining", "dropping", "decreasing"} and change[first[1]] > 0)
                    if not not_so:
                        add(f"the summary says 'not' of the {_END_NAME[first[1]]} contract, which moved too; {says}")
            # "from the far end alone", "entirely from the far end", "the whole move was at the far end"
            alone = (nearest(i, 3, 0) if t == "alone" else nearest(i, 0, 6) if t in _ONE_END_ONLY
                     or (t == "whole" and toks[i + 1:i + 2] in (["move"], ["change"], ["steepening"], ["flattening"])) else None)
            if alone in _OTHER_END and not (change[alone] != 0 and change[_OTHER_END[alone]] == 0):
                add(f"the summary says only the {_END_NAME[alone]} contract moved; {says}")
            if t == "only":
                first = next(((j, w) for j, w in ends if 0 < j - i <= 4), None)
                if first and first[1] in _OTHER_END and set(toks[first[0] + 1:first[0] + 7]) & {"moved", "move", "rose", "fell", "changed", "shifted"} \
                        and not (change[first[1]] != 0 and change[_OTHER_END[first[1]]] == 0):
                    add(f"the summary says only the {_END_NAME[first[1]]} contract moved; {says}")
        # each end by itself: that it did not move, or which way it moved, said with no figure
        for n, (j, w) in enumerate(ends):
            if w not in _OTHER_END:
                continue
            stop = ends[n + 1][0] if n + 1 < len(ends) else len(toks)
            tail = toks[j + 1:min(stop, j + 7)]
            if change[w] != 0 and re.search(r"\b(?:did not|didn t) move\b(?! (?:as|more|much|by|far))|\bunchanged\b|\bno change\b", " ".join(tail)):
                add(f"the summary says the {_END_NAME[w]} contract did not move; {says}")
            # "the first-month contract fell" when it rose. Not when the verb may be the gap's ("the gap between the
            # front and the far end rose", "the front's premium over the far end rose"), nor in a sentence with a
            # figure of something else or about the nearby-month series, whose own change is another number
            k = 0
            while k < len(tail) and tail[k] in ("contract", "end", "month", "of", "the", "curve", "price"):
                k += 1
            verb = tail[k] if k < len(tail) else ""
            if foreign or said & (_IF | {"series", "nearby", "nearby-month"}) or "between" in toks[max(0, j - 8):j] or "not" in toks[max(0, j - 4):j] \
                    or set(toks[max(0, j - 2):j]) & {"over", "minus", "versus", "vs", "to", "against", "than"}:
                continue
            if (verb in _ROSE and not change[w] > 0) or (verb in _FELL and not change[w] < 0):
                add(f"the summary says the {_END_NAME[w]} contract {verb}; {says}")
            elif verb in ("moved", "changed", "shifted") and change[w] == 0 and not set(tail[k + 1:k + 3]) & {"less", "least"}:
                add(f"the summary says the {_END_NAME[w]} contract moved; {says}")
        # "from A to B" the wrong way round
        for m in re.finditer(r"\bfrom (\d[\d,]*(?:\.\d+)?) to (\d[\d,]*(?:\.\d+)?)", sentence):
            (a, da), (b, db) = _parse(m.group(1)), _parse(m.group(2))
            for k in ("gap", "first_month", "second_month", "twelfth_month"):
                now, was = v.get(k), v.get(f"{k}_before")
                if now is None or was is None:
                    continue
                if _quotes(now, a, da) and _quotes(was, b, db) and not (_quotes(was, a, da) and _quotes(now, b, db)):
                    add(f"'from {m.group(1)} to {m.group(2)}' is the wrong way round: it was {abs(was):.2f} before and is {abs(now):.2f} now")
    return problems


# ---- the table under a signals reading ----
# Under a contradiction that fires the page shows a table written by code; the model is handed the reading without
# it (contradictions.for_model). Three public answers of 22 Dec 2026 then told the reader that the table "was not in
# this result", "was not returned, so I cannot name the competing explanations", "is empty", with the table printed
# right under them. A sentence that says so is refused (in a caveat: dropped).
_TABLE_THING = r"(?:table|explanations?)(?: of explanations)?(?: for (?:it|this contradiction|the contradiction|that contradiction))?"
_TABLE_DENIED = re.compile(
    rf"\b{_TABLE_THING} (?:is|are|was|were) (?:not (?:returned|included|provided|received|handed|available|supplied|given|shown|present|listed|here)"
    rf"|not in (?:this|the|my) (?:result|reading|answer|response|output|data)|empty|blank|missing|absent)\b"
    r"|\b(?:do|does|did|have|has) not (?:have|hold|list|include|contain|give|show|see|received?|been (?:given|handed|sent))\b.{0,25}\b(?:table|explanations?)\b"
    r"|\bno (?:such )?table\b|\bwithout (?:the|a|its|that) table\b|\b(?:cannot|can t|unable to) (?:see|read|access) (?:the|its|that|a) (?:table|explanations?)\b")


def _table_problems(answer: DeskAnswer, text: str) -> list[str]:
    if not any(r.key.startswith("signals") and r.table for r in answer.readings):
        return []
    for sentence in re.split(r"(?<=[.!?;:])\s+", text.lower()):
        plain = re.sub(r"[^a-z0-9 ]+", " ", sentence)
        if _TABLE_DENIED.search(re.sub(r" +", " ", plain)):
            return ["the text says the table of explanations is missing, empty or not returned; the page shows it under the answer. "
                    "Say that the table under the answer gives it, or leave the sentence out"]
    return []


# ---- the word "forming" over a forming reading ----
# The forming reading (engine.forming) calls a pattern forming only where the server does: one condition in the way,
# within one typical weekly move of its line, in a pattern whose record tells such weeks from others. "One condition
# short" is not forming. On 25 Dec 2026 nothing was forming and three patterns were one short, one of them 1.084
# typical moves off with a record that separates: "a gasoline squeeze is forming" was the likely slip, and every
# number check would have passed it (the tester's review of the first form). So: over forming readings that count no
# forming pattern (a conditions reading counts none), a clause that CLAIMS something is forming is refused; over
# readings that count some, a sentence that says nothing is forming is refused.
#
# What is no claim is read from the few words NEXT TO the word, clause by clause (a clause ends at a comma, a colon,
# a semicolon, a bracket or a dash). The first form let a denial or a word of the past ANYWHERE in the sentence free
# it: "No surprise there: a gasoline squeeze is forming" and "Gasoline is forming, after a run of draws" passed, and
# "Three patterns are one condition short of forming" was refused (the tester's second look, 23 sentences). No claim:
#   - a denial among the six words before it in its clause ("none of the 18 patterns is forming", "is not forming");
#   - the word used as a name, straight after of, for, as, from, called, word, term or state ("one condition short of
#     forming", "the server's test for forming"), or of the past, straight after was, were or been;
#   - an indirect question, with what, whether or anything among the three words before ("as for what is forming");
#   - the word before week, weeks, episode, episodes or count ("after a forming week"), before means, meant, requires
#     or needs ("forming means ...");
#   - "forming pattern(s)" said of such patterns at large: after a, any, each or every ("a forming pattern is one
#     condition short ..."), or in a clause that speaks of the record (record, fire, fired, fires, firing, followed,
#     often, weeks, rate, rates, history: "how often forming patterns went on to fire"). Never after the, this, that,
#     these, those, a number, is or are: "the forming pattern is ...", "3 forming patterns", "gasoline and
#     distillate are forming patterns this week" are claims, and so is "forming patterns stand out in gasoline";
#   - a condition or a supposition: straight after when, while, once or if, or with would among the three words
#     before ("once forming", "would be forming if ..."). Not could: "could well be forming" is a claim with a hedge.
# The last two came with the paid checks of 25 Dec 2026: "How often does a forming pattern go on to fire?" is a
# question of the page, and a live answer to it was sent back three times (those drafts were not kept). The second
# check kept its one refused draft: "Right now no pattern is forming: 0 are forming, 3 are one condition short" was
# refused for "0 are forming", so a count of nought before the word is a denial. The tester's third look gave the
# rest (is and are, the record words, could).
#   - a count of nought of the patterns at the head of the clause, however far before the word: "0 of the server's
#     patterns is forming", "zero of the server's patterns meet its forming test", "none of the eighteen patterns
#     the server follows is forming". Not when the clause turns before the word (and, but, while ...): "0 of the
#     patterns are firing and 3 are forming" is a claim. Not when the head counts nought of ANOTHER state, or leaves
#     one out, before the word (firing, fired, live, off, short, other than, besides, apart from, only): "no pattern
#     is firing now that three are forming" and "no pattern other than high runs with low gasoline is forming" are
#     claims (the tester's review of the first form of this rule: 13 of its 23 new false claims passed it).
#     And a possessive is no word of its own ("server's" is one word, where it counted as two and pushed the 0 out
#     of the six); "there's", "it's", "what's" are not possessives.
#   - the six words do not reach back past a turn of the clause: in "0 are firing and 3 are forming" the 0 stands
#     before the "and" and denies nothing after it (the tester's low point of 25 Dec 2026, idea 340). Not at yet,
#     so or however, which are adverbs as often as turns: "not yet forming", "nothing is so far forming" and "no
#     pattern, however close, is forming" are how a pattern one condition short is told, and the first form of this
#     cut refused them (the tester's second look, 26 Dec 2026: eleven true sentences).
# That one came from the live service on the day of the release, 26 Dec 2026: the page's first question, "Is anything
# forming in the oil market this week?", had three drafts sent back, each of them TRUE ("... 0 of the server's
# patterns is forming, while 2 are firing ..."; "No pattern is in the FORMING state in this snapshot: 0 of the
# server's patterns is forming."; "Zero of the server's patterns meet its forming test in this snapshot ..."), and
# three is the limit: one more and the visitor would have had figures without a sentence. The question log kept them.
# It counts and does not name: with one pattern forming, calling another one forming passes. A synonym ("taking
# shape") is not read. Grow these lists from a real answer, not from a guess.
_FORMING_DENIAL = frozenset({"not", "no", "nothing", "none", "neither", "nor", "never", "without", "cannot", "isn", "aren",
                             "wasn", "weren", "doesn", "don", "didn", "hasn", "won", "0", "zero"})
_FORMING_NAMED_AFTER = frozenset({"of", "for", "as", "from", "called", "word", "term", "state", "was", "were", "been"})
_FORMING_ASKED = frozenset({"what", "whether", "anything"})
_FORMING_BEFORE = frozenset({"week", "weeks", "episode", "episodes", "count", "means", "meant", "requires", "needs"})
_FORMING_ONE_NAMED = frozenset({"the", "this", "that", "these", "those", "one", "two", "three", "four", "five", "six", "seven",
                                "eight", "nine", "ten", "is", "are"})
_FORMING_AT_LARGE = frozenset({"a", "any", "each", "every"})
_FORMING_RECORD = frozenset({"record", "records", "fire", "fired", "fires", "firing", "followed", "often", "weeks", "rate", "rates",
                             "history"})
_FORMING_SUPPOSED_AFTER = frozenset({"when", "while", "once", "if"})
_FORMING_SUPPOSED = frozenset({"would"})
# a clause that begins by counting nought of the patterns, and the words at which a clause turns to something else
_FORMING_NOUGHT_OF = re.compile(r"(?:there (?:is|are|s) )?(?:(?:0|zero|none|neither|not one) of\b"
                                r"|(?:0|zero|no|none)(?: [a-z0-9]+)? (?:pattern|patterns|contradiction|contradictions)\b)")
_FORMING_TURN = frozenset({"and", "but", "while", "whereas", "though", "although", "yet", "so", "because", "however", "except"})
_FORMING_CUT = _FORMING_TURN - {"yet", "so", "however"}     # where the six words before the word stop
# words that say the head's count of nought is of another state, or that it leaves something out
_FORMING_OTHER = frozenset({"firing", "fired", "fire", "fires", "live", "active", "off", "short", "holding", "held", "other",
                            "besides", "beside", "apart", "than", "only"})
# a possessive, to be read as the word alone; not the short forms of "is" ("there's no pattern", "it's not forming")
_POSSESSIVE = re.compile(r"\b(?!(?:there|it|that|what|here|who|he|she|let)['\u2019]s\b)([a-z0-9]+)['\u2019]s\b")
_NOTHING_FORMING = re.compile(r"\b(?:nothing|none|no (?:pattern|patterns|contradiction|contradictions))\b.{0,40}\bforming\b")


def _claims_forming(clause: str) -> bool:
    """Does this clause claim that something is forming now (see the rules above)?"""
    words = re.findall(r"[a-z0-9]+", _POSSESSIVE.sub(r"\1", clause))     # a possessive is no word of its own
    nought_of = bool(_FORMING_NOUGHT_OF.match(" ".join(words)))
    for i, word in enumerate(words):
        if word != "forming":
            continue
        if nought_of and not set(words[:i]) & (_FORMING_TURN | _FORMING_OTHER):
            continue      # the clause counts nought of the patterns, of no other state, and does not turn before the word
        turn = max((k for k in range(i) if words[k] in _FORMING_CUT), default=0)   # the six words stop at a turn (the turn word stays)
        before, after = words[max(turn, i - 6):i], words[i + 1:i + 2]
        if set(before) & _FORMING_DENIAL or (before and before[-1] in _FORMING_NAMED_AFTER) or set(before[-3:]) & _FORMING_ASKED:
            continue
        if (before and before[-1] in _FORMING_SUPPOSED_AFTER) or set(before[-3:]) & _FORMING_SUPPOSED:
            continue
        named = bool(before) and (before[-1] in _FORMING_ONE_NAMED or before[-1].isdigit())
        at_large = not named and ((bool(before) and before[-1] in _FORMING_AT_LARGE) or bool(set(words) & _FORMING_RECORD))
        if after and (after[0] in _FORMING_BEFORE or (after[0] in ("pattern", "patterns") and at_large)):
            continue
        return True
    return False


def _forming_problems(answer: DeskAnswer, text: str) -> list[str]:
    cited = [r for r in answer.readings if r.key.startswith("forming:")]
    if not cited:
        return []
    counted = sum(r.values.get("forming_count", 0) for r in cited)
    for sentence in re.split(r"(?<=[.!?])\s+", text.lower()):
        if "forming" not in sentence:
            continue
        if not counted and any(_claims_forming(clause) for clause in re.split(r"[,;:()\[\]\u2013\u2014]| - ", sentence)):
            return ["the text says something is forming; the reading calls no pattern forming (one condition short is not "
                    "forming). Say which patterns are one condition short and how far off, or that nothing is forming"]
        if counted and _NOTHING_FORMING.search(re.sub(r" +", " ", re.sub(r"[^a-z0-9 ]+", " ", sentence))):
            return [f"the text says nothing is forming; the reading calls {int(counted)} forming. Name what its text marks FORMING"]
    return []


# ---- EIA's outlook by edition (readings.eia_outlook) ------------------------------------------------------------------
# A figure of that reading is one agency's forecast for a year, as one monthly edition gave it. The number check alone
# passed "Brent was 85.17 dollars per barrel in 2026-12" (the edition's month read as the month of a price) and "Brent
# is at 85.17", and "EIA's outlook puts Brent for 2027 at 96.17" with the figure the edition has for 2026 (the builder's
# probe on the lake of 27 Dec 2026, before the reading was given to a model). Two rules, each on the sentence that
# carries the figure: it says that the figure is a forecast, an outlook or an edition's; and when it names one of the
# reading's two years, it names the year the figure is for. Three more, from the same probe: when it names an edition
# by its month, the figure is that edition's ("the edition of 2026-11 had 85.17" passed with the newest edition's
# figure); a balance above zero is not called a deficit or a draw, nor one below zero a surplus; and it is not said
# to be the IEA's or OPEC's.
_EIA_OUTLOOK_WORDS = {"outlook", "outlooks", "forecast", "forecasts", "forecasted", "forecasting", "edition", "editions",
                      "expects", "expected", "expect", "projects", "projected", "projection", "projections", "sees",
                      "estimate", "estimates", "estimated", "revised", "revision", "revisions", "steo"}
_EIA_OUTLOOK_LEVELS = {"latest_edition": 0, "edition_before": 0, "three_editions_before": 0, "first_edition": 0, "year_before": -1}
# the editions each difference is worked out from: a sentence that names an edition's month beside one names one of these
_EIA_OUTLOOK_BETWEEN = {"change_from_edition_before": ("latest_edition", "edition_before"),
                        "change_over_three_editions": ("latest_edition", "three_editions_before"),
                        "change_since_first_edition": ("latest_edition", "first_edition"), "change_on_year_before": ("latest_edition",),
                        "change_on_year_before_in_edition_before": ("edition_before",), "change_of_growth": ("latest_edition", "edition_before")}
_YEAR_ALONE = re.compile(r"(?<![\w.-])((?:19|20)\d\d)(?![\w-]|\.\d)")
_EIA_OUTLOOK_EDITION = re.compile(r"edition(?: to cover \d{4}, that)? of (\d{4}-\d{2})")
_SURPLUS_WORDS = {"surplus", "surpluses", "oversupply", "oversupplied", "build", "builds", "building", "glut"}
_DEFICIT_WORDS = {"deficit", "deficits", "shortfall", "undersupply", "undersupplied", "draw", "draws", "drawing", "drew"}


def _eia_outlook_editions(r) -> dict[str, str]:
    """The month of the edition that gave each level of an outlook reading, as its own text writes the months:
    {"latest_edition": "2026-12", "edition_before": "2026-11", ...}."""
    newest = f"{r.period:%Y-%m}"
    out = {"latest_edition": newest, "year_before": newest}
    months = sorted(set(_EIA_OUTLOOK_EDITION.findall(r.context or "")) - {newest})
    for m in months:
        back = (r.period.year - int(m[:4])) * 12 + r.period.month - int(m[5:7])
        if back == 1:
            out["edition_before"] = m
        elif back == 3:
            out["three_editions_before"] = m
    if "first edition to cover" in (r.context or "") and months:
        out["first_edition"] = months[0]
    return out


def _eia_outlook_problems(answer: DeskAnswer, text: str) -> list[str]:
    cited = [r for r in answer.readings if r.key.startswith("eia_outlook:")]
    if not cited:
        return []
    # a number that is also a value of something else in the answer is not held to these rules: it may be that one
    elsewhere = [x for f in answer.facts for x in (f.latest_value, f.base_value, f.change_abs, f.change_pct) if x is not None]
    elsewhere += [s.spread for s in answer.spreads] + [v for r in answer.readings if r not in cited for v in r.values.values()]
    problems: list[str] = []
    clean = _DELIVERY_MONTH.sub(lambda m: " " * len(m.group()), _blank_dates(text))
    cuts = [0] + [m.end() for m in re.finditer(r"(?<=[.!?;])\s+", clean)] + [len(clean)]
    for a, b in zip(cuts, cuts[1:]):
        sentence = clean[a:b]
        words = {w.lower() for w in re.findall(r"[A-Za-z]+", sentence)}
        blanked = _YEAR_ALONE.sub(lambda y: " " * len(y.group()), sentence)
        # A year or an edition's month belongs to the figures of its own clause, and a clause that holds no figure
        # lends what it names to the next one ("For 2027, EIA forecasts ...", "that of 2026-01, had 54.00"). Read
        # over the whole sentence, "85.17 in 2026, down from 96.17 in 2027" passed with the two years exchanged,
        # and "the edition of 2026-11 had 86.00, and over three editions it was revised up by 11.17" was refused.
        stops = [0] + [c.end() for c in _TIE_CLAUSE_END.finditer(sentence)] + [len(sentence)]
        scopes, lent_years, lent_months = [], set(), set()
        for s, e in zip(stops, stops[1:]):
            c_years = lent_years | {int(y) for y in _YEAR_ALONE.findall(sentence[s:e])}
            c_months = lent_months | set(_DELIVERY_MONTH.findall(text[a + s:a + e]))    # the months stand in the text as written
            if any(t.lastgroup == "num" for t in _TOKEN.finditer(blanked[s:e])):
                scopes.append((s, e, c_years, c_months))
                lent_years, lent_months = set(), set()
            else:
                lent_years, lent_months = c_years, c_months
        for m in _TOKEN.finditer(blanked):
            if m.lastgroup != "num":
                continue
            years, said_months = next(((y, mo) for s, e, y, mo in scopes if s <= m.start() < e), (set(), set()))
            tok = m.group().rstrip(",")
            n, dp = _parse(tok)
            if any(_quotes(x, n, dp) for x in elsewhere):
                continue
            for r in cited:
                hit = [k for k, v in r.values.items() if _quotes(v, n, dp)]
                if not hit:
                    continue
                target = int(r.key.rsplit(":", 1)[1])
                if not words & _EIA_OUTLOOK_WORDS:
                    problems.append(f"'{tok}' is a figure of EIA's outlook for {target}: the sentence has to say so. Write "
                                    f"\"EIA's outlook puts ... for {target} at {tok}\" or \"EIA forecasts ...\"; an edition's month "
                                    "is when EIA published it, never when a price was paid")
                    break
                if words & {"iea", "opec"} and "eia" not in words:
                    problems.append(f"'{tok}' is EIA's forecast; the sentence gives it to another agency")
                    break
                own = {target + _EIA_OUTLOOK_LEVELS[k] for k in hit if k in _EIA_OUTLOOK_LEVELS}
                named = years & {target, target - 1}
                if own and named and not own & named:
                    problems.append(f"'{tok}' is EIA's figure for {sorted(own)[0]}; the sentence names {sorted(named)[0]}")
                    break
                editions = _eia_outlook_editions(r)
                gave = {editions[k] for k in hit if k in editions}
                between = {editions[e] for k in hit for e in _EIA_OUTLOOK_BETWEEN.get(k, ()) if e in editions}
                told = said_months & set(editions.values())
                if (gave or between) and told and not (gave | between) & told:
                    problems.append(f"'{tok}' is the figure of the edition of {sorted(gave)[0]}; the sentence names the edition of {sorted(told)[0]}" if gave else
                                    f"'{tok}' is worked out from the edition{'s' if len(between) > 1 else ''} of {' and '.join(sorted(between))}; "
                                    f"the sentence names the edition of {sorted(told)[0]}")
                    break
                # A balance: the word nearest before the figure (six words back; else three after) says which side of
                # zero it is on. A figure written with its sign says so itself, whatever the words around it, and the
                # sign has to be the figure's ("a deficit of -3.81" passed for a surplus of 3.81: the probe of 27 Dec 2026).
                if r.key.split(":")[1] == "world_balance" and any(k in _EIA_OUTLOOK_LEVELS for k in hit):
                    signs = {r.values[k] > 0 for k in hit if k in _EIA_OUTLOOK_LEVELS and r.values[k]}
                    if _signed_at(blanked, m.start()):
                        minus = blanked[m.start() - 1] != "+"
                        if len(signs) == 1 and minus == (signs == {True}):
                            problems.append(f"'{tok}' is written with a {'minus' if minus else 'plus'} sign; production less consumption is "
                                            f"{'above' if signs == {True} else 'below'} zero there, a {'surplus' if signs == {True} else 'deficit'}")
                            break
                        continue
                    before = [w.lower() for w in re.findall(r"[A-Za-z]+", blanked[:m.start()])][-6:]
                    after = [w.lower() for w in re.findall(r"[A-Za-z]+", blanked[m.end():])][:3]
                    said = next((w for w in reversed(before) if w in _SURPLUS_WORDS | _DEFICIT_WORDS), None) or next(
                        (w for w in after if w in _SURPLUS_WORDS | _DEFICIT_WORDS), None)
                    if said and len(signs) == 1 and (said in _SURPLUS_WORDS) != (signs == {True}):
                        problems.append(f"'{tok}' is production less consumption {'above' if signs == {True} else 'below'} zero, "
                                        f"a {'surplus' if signs == {True} else 'deficit'}; the sentence says {said}")
                        break
    return list(dict.fromkeys(problems))


# ---- air travel (readings.air_travel, 27 Dec 2026) -------------------------------------------------------------------
#
# The reading holds one day's count and the average of seven days, and two changes on a year earlier: on the same
# dates and on the same weekdays. Tried on the lake before any model saw it, each of these passed: the average said
# of one day ("TSA screened 2,519,099 people on 2026-12-25"), the day's count said as the average, either percent
# under the other's name, a percent with no word on what it is measured against, and "jet fuel demand is down 3.45%".
# So a sentence that carries one of the reading's figures, and not a figure of something else in the answer, says:
# for an average, that it is one; for a figure of one comparison, which comparison, in the figure's own clause (a
# clause without a figure lends its words to the next); and it does not give the count to fuel.
_AIR_MEAN_WORDS = {"average", "averaged", "averaging", "averages", "mean"}
_AIR_SPAN_WORDS = {"seven", "week", "weekly"}
_AIR_RATE = re.compile(r"\b(?:a|per|each)\s+day\b|\bdaily\b", re.I)
_AIR_SAME = {"dates": {"date", "dates", "calendar"}, "weekdays": {"weekday", "weekdays"}}
_AIR_SAME_WEEKDAYS = re.compile(r"\bsame\s+days?\s+of\s+the\s+week\b", re.I)
_AIR_FUEL_WORDS = {"fuel", "fuels", "kerosene", "jet"}
_AIR_LIKE = re.compile(r"\blike[\s-]+for[\s-]+like\b", re.I)


def _air_like(r) -> str | None:
    """Which comparison the reading's own text calls like for like: 'dates', 'weekdays', 'both', 'neither'; None
    when no holiday is near and it says nothing (readings.air_travel writes the sentence)."""
    text = r.context or ""
    only = re.search(r"Only the same (dates|weekdays) a year earlier stand", text)
    return only[1] if only else "both" if "Both weeks a year earlier stand" in text else "neither" if "Neither week a year earlier stands" in text else None


def _air_travel_problems(answer: DeskAnswer, text: str) -> list[str]:
    cited = [r for r in answer.readings if r.key.startswith("air_travel:")]
    if not cited:
        return []
    elsewhere = [x for f in answer.facts for x in (f.latest_value, f.base_value, f.change_abs, f.change_pct) if x is not None]
    elsewhere += [s.spread for s in answer.spreads] + [v for r in answer.readings if r not in cited for v in r.values.values()]
    problems: list[str] = []
    clean = _blank_dates(text)
    cuts = [0] + [m.end() for m in re.finditer(r"(?<=[.!?;])\s+", clean)] + [len(clean)]
    both = _AIR_SAME["dates"] | _AIR_SAME["weekdays"]
    named_before: set[str] = set()
    for a, b in zip(cuts, cuts[1:]):
        # "the same days of the week" is the same weekdays (the phrase keeps its length, so places in the sentence hold)
        sentence = _AIR_SAME_WEEKDAYS.sub(lambda m: "same weekdays".ljust(len(m.group())), clean[a:b])
        words = {w.lower() for w in re.findall(r"[A-Za-z]+", sentence)}
        named = {w for w in _AIR_SAME if words & _AIR_SAME[w]}
        if _AIR_LIKE.search(sentence):
            # which comparison is like for like is the reading's to say; a sentence that names none speaks of the one before it
            for r in cited:
                like, said_of = _air_like(r), named or named_before
                if like in _AIR_SAME and said_of and like not in said_of:
                    problems.append(f"the reading's like-for-like comparison is the same {like} a year earlier; the sentence says it of the same {sorted(said_of)[0]}")
                elif like == "neither" and not words & {"neither", "no", "not", "none"}:
                    problems.append("the reading says neither comparison is like for like (a holiday sits differently in both weeks a year earlier); "
                                    "the sentence calls one like for like")
        named_before = named or named_before
        stops = [0] + [c.end() for c in _TIE_CLAUSE_END.finditer(sentence)] + [len(sentence)]
        scopes, lent, comparison, mean_said = [], "", set(), False
        for s, e in zip(stops, stops[1:]):
            held = lent + " " + sentence[s:e]      # a clause without a figure lends its words to the next
            said = {w.lower() for w in re.findall(r"[A-Za-z]+", held)}
            # an average: the word, or a rate a day over seven days or a week ("2,519,099 people a day over seven days")
            mean_here = bool(said & _AIR_MEAN_WORDS) or bool(_AIR_RATE.search(held) and said & _AIR_SPAN_WORDS)
            mean_said = mean_said or mean_here     # once said, it holds for the clauses after: "..., against 2,608,990 on the same dates"
            # a comparison once named holds for the clauses after it until another is named: "89,891 fewer than on
            # the same dates a year earlier, a fall of 3.45%"
            comparison = said & both or comparison
            figures = [t for t in _TOKEN.finditer(sentence[s:e]) if t.lastgroup == "num"]
            if figures:
                scopes.append((said | comparison, mean_here, mean_said, figures))
                lent = ""
            else:
                lent = held
        for said, mean_here, mean_so_far, figures in scopes:
            for m in figures:
                tok = m.group().rstrip(",")
                n, dp = _parse(tok)
                if any(_quotes(x, n, dp) for x in elsewhere):
                    continue
                for r in cited:
                    pool = dict(r.values)
                    for k in ("last_day", "week_average", "week_average_year_before_same_dates", "week_average_year_before_same_weekdays"):
                        if k in r.values:   # the same counts in millions (also_in)
                            pool[k + "#millions"] = round(r.values[k] / 1e6, 3)
                    hit = {k.split("#")[0] for k, v in pool.items() if _quotes(v, n, dp)}
                    if not hit:
                        continue
                    if words & _AIR_FUEL_WORDS:
                        problems.append(f"'{tok}' is a count of people screened at airport checkpoints, or a change of it; a sentence that "
                                        "carries it does not speak of fuel. Say what was counted, and say what it may mean for fuel in a "
                                        "sentence of its own, without the figure")
                        break
                    averages = {k for k in hit if k.startswith("week_average")}
                    if averages and not hit - averages and not mean_so_far:
                        problems.append(f"'{tok}' is the average of seven days; the sentence has to say so (\"an average of {tok} "
                                        "people a day in the seven days to ...\")")
                        break
                    if hit == {"last_day"} and mean_here and not any(
                            k.startswith("week_average") and _quotes(v, *_parse(f.group().rstrip(",")))
                            for f in figures for k, v in pool.items()):
                        problems.append(f"'{tok}' is the count of one day; the sentence says it as an average")
                        break
                    own = {w for w in _AIR_SAME if any(k.endswith("_same_" + w) for k in hit)}
                    if own and len(own) == 1:
                        mine, other = next(iter(own)), next(w for w in _AIR_SAME if w not in own)
                        if not said & _AIR_SAME[mine]:
                            problems.append(f"'{tok}' is measured against the same {mine} a year earlier; the sentence "
                                            + (f"says the same {other}" if said & _AIR_SAME[other] else
                                               f"has to say so (\"on the same {mine} a year earlier\")"))
                            break
    return list(dict.fromkeys(problems))


# ---- traffic through the Strait of Hormuz (readings.hormuz_traffic, 30 Dec 2026) ------------------------------------
#
# The reading holds two counts of a week (UKMTO's, PortWatch's), each as a week's total and as an average a day, of
# all vessels and of tankers, the level of 2022 by PortWatch's count, and each count in percent of that level. Tried
# on the lake before any model saw it, each of these passed the checks that stood: PortWatch's 25 said as UKMTO's,
# the average a day said as the week's count, the count of all vessels said of tankers, the level of 2022 with no
# year on it, a percent of that level with nothing said of what it is a percent of, and "176 transits, about 25
# million barrels". So a sentence that carries one of the reading's figures, and not a figure of something else in
# the answer: names the count the figure is of when it names one of the two; says "a day" for an average a day; does
# not call a count of all vessels tankers; says 2022 for the level and for a percent of it (or the sentence before
# does); and does not speak of barrels, unless to say what the counts do not show.
_HORMUZ_UKMTO = re.compile(r"\bUKMTO\b")
_HORMUZ_PORTWATCH = re.compile(r"\bPortWatch\b|\bAIS\b|\bbroadcast", re.I)
_HORMUZ_BARRELS = re.compile(r"\bbarrels?\b|\bbbls?\b|\b[mk]?b/d\b|\bbpd\b", re.I)
_HORMUZ_TANKERS_NEXT = re.compile(r"\s*(?:(?:crude|oil|laden)\s+)*tankers?\b", re.I)
_HORMUZ_PCT_NEXT = re.compile(r"\s*(?:%|percent\b|per\s+cent\b)", re.I)
# "111 transits a day", "176 a day": the unit check reads a rate only right after the number or its unit's noun
_HORMUZ_A_DAY_NEXT = re.compile(r"(?:\s+[A-Za-z-]+){0,3}?\s+(?:a|per|each)\s+day\b", re.I)
HORMUZ_YEAR = "2022"


def _hormuz_cited(answer: DeskAnswer) -> list:
    return [r for r in answer.readings if r.key.startswith("hormuz_traffic:")]


# PortWatch named as the owner of the level of 2022 that something is a percent of, or is set against. With the year
# beside it: "the week's 175 transits agree with PortWatch's count" names no level. Not after "according to", and not
# after a bare "with" ("agree with PortWatch's count for 2022").
_HORMUZ_LEVEL_OWNER = re.compile(r"\b(?:of|against|than|compared\s+(?:with|to)|relative\s+to)\s+(?:the\s+)?(?:IMF\s+)?PortWatch(?:['\u2019]s)?"
                                 r"(?=[^.;]{0,40}?\b2022\b)", re.I)
# PortWatch's count by another name, or a second source: with one of these the figure is not clear of it
_HORMUZ_OTHER_COUNT = re.compile(r"\bIMF\b(?!\s+PortWatch)|\bsatellites?\b|\bship-?\s?tracking\b|\btracking\b|\btrackers?\b|\bradar\b|\btransponders?\b|"
                                 r"\bAIS\b|\bbroadcast|\bsame\s+(?:source|count|data|series)\b|\b(?:that|this|the\s+other|another|a\s+second)\s+"
                                 r"(?:source|count)\b", re.I)
# the year as a time, not as the level's name: "In December 2022 there were 217 transits"
_HORMUZ_YEAR_AS_TIME = re.compile(r"\b(?:in|during|since|throughout)\s+(?:(?:early|mid|late)\s+)?(?:[A-Z][a-z]+\s+)?2022\b", re.I)


def _last_name_is_ukmto(sentence: str) -> bool:
    """Of the two counts' names in a sentence, is the last one UKMTO's? False with neither."""
    ukmto = [m.start() for m in _HORMUZ_UKMTO.finditer(sentence)]
    other = [m.start() for m in re.finditer(r"\bPortWatch\b", sentence)]
    return bool(ukmto) and (not other or ukmto[-1] > other[-1])


def _clear_of_the_level(sentence: str, at: int, cited: list, ukmto_before: bool) -> bool:
    """Is the figure at `at` clear of PortWatch's name in a sentence that names PortWatch and not UKMTO? Only where
    - the sentence before left UKMTO as the count spoken of (the subject this sentence carries on with);
    - every PortWatch in the sentence is the owner of the level of 2022 ("... % of PortWatch's 2022 tanker level",
      never "PortWatch counted", "by PortWatch", nor PortWatch as the subject: "PortWatch's 2022 level was 217" is
      still refused);
    - nothing in it is PortWatch's count by another name or a second source (the IMF, a satellite or ship-tracking
      count, "the same source", broadcast positions), and 2022 does not stand in it as a time;
    - the figure stands before the first owner, or after one that has already been given its own figure of 2022 with
      no "its" or "their" between ("Of PortWatch's 2022 level of 93.5 vessels a day, its count of this week is 31.0"
      gives the figure to PortWatch).
    Tied to where the figure stands, not to the sentence as a whole. The tester put twenty false sentences to the
    first form, which had the second and fourth conditions only: eleven passed (1 Jan 2027)."""
    if not ukmto_before or _HORMUZ_OTHER_COUNT.search(sentence) or _HORMUZ_YEAR_AS_TIME.search(sentence):
        return False
    names = [m.start() for m in re.finditer(r"\bPortWatch\b", sentence)]
    owners = [(m.start(), m.end()) for m in _HORMUZ_LEVEL_OWNER.finditer(sentence)]
    if not names or not all(any(a <= n < b for a, b in owners) for n in names):
        return False
    before = [n for n in names if n < at]
    if not before:
        return True
    if re.search(r"\b(?:its|their|it|they|whose)\b", sentence[names[0]:at], re.I):
        return False
    levels = [v for r in cited for k, v in r.values.items() if k.startswith("portwatch_2022")]
    for tok, *_ in _numbers(sentence[before[-1]:at]):
        try:
            n, dp = _parse(tok)
        except ValueError:
            continue
        if any(_quotes(v, n, dp) for v in levels):
            return True
    return False


def _hormuz_problems(answer: DeskAnswer, text: str) -> list[str]:
    cited = _hormuz_cited(answer)
    if not cited:
        return []
    # A figure that also stands elsewhere in the answer may be that other thing's. Not a fact of one of the reading's
    # own series that holds the reading's own value: with the fact UKMTO.HORMUZ.TANKERS.W beside the reading (17 of
    # 21 paid answers had such a fact) "PortWatch counted 111 tankers" and "111 tankers a day" passed, each refused
    # without the fact (the tester's M1, 31 Dec 2026, live since 590352c). Of the reading's WEEKLY series only: a fact
    # of PortWatch's daily count is a day's count, and a day's 6 vessels is not the week's 6 tankers (the tester's N2).
    own = {str(i) for r in cited for i in r.series_ids if str(i).endswith(".W")}
    held = [v for r in cited for v in r.values.values()]
    elsewhere = [x for f in answer.facts for x in (f.latest_value, f.base_value, f.change_abs, f.change_pct)
                 if x is not None and not (f.series_id in own and any(abs(x - v) < 1e-9 for v in held))]
    elsewhere += [s.spread for s in answer.spreads] + [v for r in answer.readings if r not in cited for v in r.values.values()]
    problems: list[str] = []
    clean = _blank_dates(text)
    cuts = [0] + [m.end() for m in re.finditer(r"(?<=[.!?;])\s+", clean)] + [len(clean)]
    year_before = tankers_before = ukmto_before = False
    for a, b in zip(cuts, cuts[1:]):
        sentence = clean[a:b]
        year_here, tankers_here = HORMUZ_YEAR in sentence, bool(re.search(r"\btankers?\b", sentence, re.I))
        ukmto, portwatch = bool(_HORMUZ_UKMTO.search(sentence)), bool(_HORMUZ_PORTWATCH.search(sentence))
        for m in (t for t in _TOKEN.finditer(sentence) if t.lastgroup == "num"):
            tok = m.group().rstrip(",")
            try:
                n, dp = _parse(tok)
            except ValueError:
                continue
            if tok == HORMUZ_YEAR or any(_quotes(x, n, dp) for x in elsewhere):
                continue
            after = sentence[m.start() + len(tok):]
            as_pct = bool(_HORMUZ_PCT_NEXT.match(after))
            # a whole number may be an average a day rounded ("about 25 a day" for 25.14), which _quotes alone leaves out
            hit = {k for r in cited for k, v in r.values.items() if k.endswith("_pct_of_2022") == as_pct
                   and (_quotes(v, n, dp) or (dp == 0 and k.endswith("_a_day") and _rounds_to(v, n, dp)))}
            if not hit:
                continue
            if _HORMUZ_BARRELS.search(sentence) and not _HORMUZ_DENIES.search(sentence):
                problems.append(f"'{tok}' is a count of ships that passed the Strait of Hormuz, or a share of such a count; a sentence "
                                "that carries it does not speak of barrels. Say what was counted, and say in a sentence of its own, "
                                "without a figure, that the counts do not show how much oil passed")
                break
            if ukmto != portwatch:      # the sentence names one of the two counts: the figure is that count's
                named = "ukmto" if ukmto else "portwatch"
                # A percent of the level in a sentence that names PortWatch alone names the level's owner, not the
                # count measured: "That is 26.9% of PortWatch's 2022 average" was sent back in four answers of
                # fourteen (the paid check of 30 Dec 2026). PortWatch's percent under UKMTO's name is still refused.
                if as_pct and portwatch:
                    pass
                # Nor is a count of UKMTO's said of PortWatch where PortWatch is named only as the owner of the level
                # it is measured against: "the 136 tanker transits, 19.4 a day, are 33.7% of PortWatch's 2022 tanker
                # level of 57.7 a day" was sent back for 136 and for 19.4 (the paid check of 1 Jan 2027, twice of ten)
                elif portwatch and not any(k.startswith("portwatch") for k in hit) and _clear_of_the_level(sentence, m.start(), cited, ukmto_before):
                    # ... and there a count of all vessels is not said of tankers by the words that lead up to it
                    # ("Tankers ran at 31.0 a day, against PortWatch's 2022 tanker average of 57.7": the tester's set)
                    lead_in = re.split(r"[,;:(]", sentence[:m.start()])[-1]
                    if not any("tankers" in k for k in hit) and re.search(r"\btankers?\b", lead_in, re.I) \
                            and not re.search(r"\b(?:vessels?|ships?|transits|traffic)\b", lead_in, re.I):
                        problems.append(f"'{tok}' is a count of all vessels; the sentence says it of tankers")
                        break
                elif not any(k.startswith(named) for k in hit):
                    problems.append(f"'{tok}' is {'IMF PortWatch' if ukmto else 'UKMTO'}'s count; the sentence says it of "
                                    f"{'UKMTO' if ukmto else 'PortWatch'}")
                    break
                else:
                    hit = {k for k in hit if k.startswith(named)}
            if all(k.endswith("_a_day") for k in hit) and not all(k.startswith("portwatch_2022") for k in hit) \
                    and not _AIR_RATE.search(sentence):
                problems.append(f"'{tok}' is an average a day, a week's count divided by seven; the sentence has to say \"a day\"")
                break
            if all(k.endswith("_week") for k in hit) and _HORMUZ_A_DAY_NEXT.match(after):
                problems.append(f"'{tok}' is the count of seven days; the sentence says it as a day's")
                break
            if not any("tankers" in k for k in hit) and _HORMUZ_TANKERS_NEXT.match(after):
                problems.append(f"'{tok}' is a count of all vessels; the sentence says it of tankers")
                break
            # a figure that is of tankers alone (a count, the level, a percent of it) stands with the word, in the
            # sentence or the one before: "UKMTO's count is 27.5% of the 2022 level" and "In 2022 PortWatch counted
            # 57.7 vessels a day" passed (the tester's L1, 30 Dec 2026)
            if all("tankers" in k for k in hit) and not (tankers_here or tankers_before):
                problems.append(f"'{tok}' is a figure of tankers; the sentence has to say so")
                break
            if (as_pct or all(k.startswith("portwatch_2022") for k in hit)) and not (year_here or year_before):
                problems.append(f"'{tok}' is {'a percent of ' if as_pct else ''}the level of {HORMUZ_YEAR} by PortWatch's count; the "
                                f"sentence has to name the year {HORMUZ_YEAR}")
                break
        year_before, tankers_before, ukmto_before = year_here, tankers_here, _last_name_is_ukmto(sentence)
    return list(dict.fromkeys(problems))


# A question about one day's count ("on the latest day of data", "on 2026-12-20") is not a question about the level.
_HORMUZ_MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|"
                 r"Nov(?:ember)?|Dec(?:ember)?)\.?")
_HORMUZ_WEEKDAY = r"(?:(?:Mon|Tues?|Wed(?:nes)?|Thu(?:rs)?|Fri|Sat(?:ur)?|Sun)(?:day)?,?\s+)?"
_HORMUZ_ONE_DAY = re.compile(r"\b(?:latest|last|most\s+recent|newest|single|one|given|that|previous)\s+day\b|\bon\s+\d{4}-\d{2}-\d{2}\b|"
                             r"\byesterday\b|\btoday\b|"
                             # a day in words, with its year: "on 20 December 2026", "on December 20" (the tester's note, 30 Dec 2026)
                             r"\bon\s+" + _HORMUZ_WEEKDAY + r"(?:the\s+)?\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?" + _HORMUZ_MONTH
                             + r"(?![A-Za-z])(?:,?\s+(?:19|20)\d\d\b)?|"
                             r"\bon\s+" + _HORMUZ_WEEKDAY + _HORMUZ_MONTH + r"\s+\d{1,2}(?:st|nd|rd|th)?\b(?:,?\s+(?:19|20)\d\d\b)?", re.I)
# ... unless it asks how that day stands against a level ("Is tanker traffic through Hormuz normal today?", "How does
# traffic on the latest day compare with normal?": the tester's M1, 30 Dec 2026)
# Turned round after the tester's M1b: of twelve more one-day questions that ask about a level, eight were still let
# off ("Is Hormuz traffic still down today?", "... below pre-war levels?"). A list of how a COUNT is asked for is
# shorter than a list of every way to ask about a level: only a one-day question that asks for a count, and has no
# word of a level, is let off.
_HORMUZ_COUNT_ASKED = re.compile(r"\bhow\s+many\b|\bcounts?\b|\bnumber\s+of\b", re.I)
_HORMUZ_LEVEL_ASKED = re.compile(r"\b(?:normal|normally|abnormal|usual|usually|unusual|typical|typically|compar\w*|recover\w*|average|levels?|"
                                 r"disrupt\w*|down|low|lower|high|higher|below|above|baseline|before|against|than|still|more|fewer|less|"
                                 # the tester's L3 (30 Dec 2026): "..., and is that a lot?", "relative to pre-crisis", "vs. the norm"
                                 r"relative\w*|vs|versus|norms?|small|large|big|little|ago)\b|\ba\s+lot\b|\bpre-?\s?crisis\b|(?<!how\s)\bmany\b|"
                                 r"\bback\s+to\b|\bpicked\s+up\b|\bpre-?\s?war\b|\b(?:19|20)\d\d\b(?!-)", re.I)


HORMUZ_UKMTO_DAY = "UKMTO.HORMUZ.TOTAL.D"
_HORMUZ_PORTWATCH_COUNTS = re.compile(
    r"\bPortWatch(?:['\u2019]s)?\s+(?:own\s+)?(?:count(?:ed|s)?\b(?!\s+of\s+2022)|saw|sees|shows?|showed|record(?:ed|s)?|logged|reports?|reported|tall(?:y|ied)|"
    r"figures?|data|had|has|puts?|gives?|gave)\b|\bby\s+(?:IMF\s+)?PortWatch\b|\bPortWatch\s*[:(]", re.I)


def _said_of_ukmto(sentence: str, values: list[float]) -> bool:
    """Does the sentence give one of these values as UKMTO's: of the two counts' names, the one that stands last
    before the figure is UKMTO's, or, with none before it, the first after it. "UKMTO gives no count for that day,
    but PortWatch counted 33 vessels" names UKMTO and gives UKMTO's 33 to PortWatch (the tester's L2, 31 Dec 2026).
    PortWatch takes a figure only where it is said to count: named in passing ("UKMTO, unlike PortWatch, corroborated
    176 transits", "26.9% of PortWatch's 2022 level: 176 transits") it takes none, and AIS or "broadcast" never does
    (the tester's N1)."""
    names = sorted([(m.start(), True) for m in _HORMUZ_UKMTO.finditer(sentence)]
                   + [(m.start(), False) for m in _HORMUZ_PORTWATCH_COUNTS.finditer(sentence)])
    for tok, start, *_ in _numbers(sentence):
        try:
            n, dp = _parse(tok)
        except ValueError:
            continue
        if not any(_quotes(v, n, dp) or (abs(v) >= 1000 and dp >= 1 and _rounds_to(v / 1000, n, dp)) for v in values):
            continue
        before = [ukmto for at, ukmto in names if at < start]
        after = [ukmto for at, ukmto in names if at > start]
        if before[-1] if before else (after[0] if after else False):
            return True
    return False


def hormuz_opening(answer: DeskAnswer, question: str | None = None) -> str:
    """What the summary of an answer that cites the reading of Hormuz traffic still owes, "" when nothing. Where the
    reading holds UKMTO's count: the summary names UKMTO before it names PortWatch (or AIS, or broadcast positions),
    the outside review's finding of 27 Dec 2026 ("it opened with PortWatch's zero tankers a day ... UKMTO's 111
    tankers for the week came last"). And an answer that is about Hormuz and nothing else gives one of UKMTO's
    counts in a sentence that names UKMTO, and the level of 2022 or a percent of it with the year. The level is not
    owed under a question about one day's count (asked how many tankers passed "on the latest day of data", two
    drafts of two were sent back to add it: the paid check of 30 Dec 2026), unless that question asks about normal;
    under such a question UKMTO's count of a day, from a fact of UKMTO's own series, stands for its count of the week.
    A rule about the whole answer, so it is the output check's (agent.grounded), not a sentence's."""
    cited = [r for r in _hormuz_cited(answer) if "ukmto_week" in r.values]
    if not cited:
        return ""
    summary = _blank_dates(answer.summary or "")
    first_u, first_p = _HORMUZ_UKMTO.search(summary), _HORMUZ_PORTWATCH.search(summary)
    if first_p and (first_u is None or first_p.start() < first_u.start()):
        return ("Open with UKMTO's count: the summary names PortWatch's count from broadcast positions before UKMTO's "
                "corroborated transits. Give UKMTO's count of the week first, with the week's last day, then PortWatch's.")
    about = [str(i) for r in answer.readings for i in r.series_ids] + [f.series_id for f in answer.facts]
    only = not answer.spreads and all(i.startswith(("PORTWATCH.HORMUZ.", "UKMTO.HORMUZ.")) for i in about)
    if not only:
        return ""
    r = cited[0]
    # Sentences end at a full stop here, not at a semicolon: "UKMTO gives no daily tanker count in this data; its
    # latest figure is 111 tankers in the seven days to 2026-12-23, or 15.9 a day." is UKMTO's count in a sentence
    # that names UKMTO, and was sent back once by the release gate (the case hormuz_tankers, 30 Dec 2026). Whose
    # count a figure is said to be is still read part by part, in _hormuz_problems.
    sentences = re.split(r"(?<=[.!?])\s+", summary)
    counts = [r.values[k] for k in ("ukmto_week", "ukmto_a_day", "ukmto_tankers_week", "ukmto_tankers_a_day") if k in r.values]
    said = any(_said_of_ukmto(s, counts) for s in sentences)
    level = [v for k, v in r.values.items() if k.startswith("portwatch_2022") or k.endswith("_pct_of_2022")]
    measured = HORMUZ_YEAR in summary and any(quotes_value(summary, v) for v in level)
    # the day asked about is taken out before the level's words are looked for: the year of "on 20 December 2026" is
    # the day's own, not a year to measure against
    # ... and two dated days are one day set against another ("on 20 December 2026 and on 20 December 2022": the tester's L4)
    dated = {re.sub(r"\s+", " ", m.group().lower()) for m in _HORMUZ_ONE_DAY.finditer(question or "") if re.search(r"\d", m.group())}
    one_day = bool(question and _HORMUZ_ONE_DAY.search(question) and _HORMUZ_COUNT_ASKED.search(question) and len(dated) < 2
                   and not _HORMUZ_LEVEL_ASKED.search(_HORMUZ_ONE_DAY.sub(" ", question)))
    measured = measured or one_day
    if one_day and not said:
        # Under a question about one day's count, UKMTO's count of a day is UKMTO's count said: asked how many ships
        # passed "on 20 December 2026", the model fetched UKMTO's daily series and wrote "UKMTO corroborated 33
        # transits of the Strait of Hormuz on 2026-12-20", and was sent back for the week's count (the paid check of
        # 31 Dec 2026). Still a figure of UKMTO's own series, in a sentence that names UKMTO.
        # Of UKMTO's count of all vessels by day alone: a share, the inbound transits or an older week are other
        # things than the count asked for (the tester's L1).
        days = [x for f in answer.facts if f.series_id == HORMUZ_UKMTO_DAY for x in (f.latest_value, f.base_value) if x is not None]
        said = any(_said_of_ukmto(s, days) for s in sentences)
    if said and measured:
        return ""
    return ("Say in the summary " + " and ".join(
        ([f"UKMTO's count of the week ({r.values['ukmto_week']:,.0f} transits in the seven days to {r.period}, "
          f"{r.values['ukmto_a_day']:.1f} a day), in a sentence that names UKMTO"] if not said else [])
        + ([f"the level to measure it against (PortWatch's average of {HORMUZ_YEAR}, {r.values['portwatch_2022_a_day']:.1f} vessels "
            f"a day, or UKMTO's count as {r.values['ukmto_pct_of_2022']:.1f}% of that {HORMUZ_YEAR} level), with the year"]
           if not measured else [])) + ".")


# ---- a group ranked, and a part against the rest of its total (idea 504, 31 Dec 2026) -------------------------------
# Two readings made so that the model ranks nothing and subtracts nothing itself (readings.gas_storage_by_country,
# readings.part_and_rest). What a sentence can still get wrong with them: a country's figure under another country's
# name, "the least gas" said of the country that is the least FULL (the adviser's question 078), the total's figure
# said of the rest (question 089 set the Permian against a total that includes it), and the rest left out.
_SET_AGAINST = re.compile(r"\b(?:than|against|compared|versus|vs|while|whereas|but|unlike|behind|after|ahead|above|below|beside)\b", re.I)
# ... and before a figure, the words that hand it to the other side: "rose 13.36% to 280, against a rise of 11.71% to 334 in the rest"
_AGAINST_BEFORE = re.compile(r"\b(?:against|versus|vs|compared)\b", re.I)


def _said_of(sentence: str, start: int, end: int, owners: dict[str, re.Pattern], weak: dict[str, re.Pattern] | None = None) -> str | None:
    """Whose figure the number at sentence[start:end] is said to be: the owner named right after it ("32.91% in
    Slovakia", "280 Permian rigs", "12.08% for the rest"); else the owner named last before it in the sentence
    ("Slovakia (32.91%), Sweden (40.10%)"), unless "against" stands between them; else the first named after it,
    unless that one is what the figure is set against ("it ranks second, with 113.98 TWh, behind Italy's 140.11
    TWh" is not Italy's 113.98: the paid check of 31 Dec 2026). None when the sentence names no owner, "" when it
    names some and the figure is none of theirs by these rules.
    `weak`: ways of naming an owner that own a figure only where no other owner does: the EU as the place the
    countries are in ("Portugal was the fullest EU gas store at 95.51%", "the fullest in the EU at 95.51%")."""
    after, groups = sentence[end:], [owners, weak or {}]
    # ("617.71 TWh held across the EU": two drafts of the fourth paid check gave the EU's figure so, after a list of countries)
    lead = re.match(r"\s*(?:%|percent\b|per\s+cent\b|TWh\b)?\s*(?:full\s+)?(?:(?:held|stored)\s+)?(?:(?:in|for|at|by|across|within|throughout)\s+)?"
                    r"(?:the\s+)?(?:whole\s+(?:of\s+the\s+)?)?", after, re.I)
    tail = after[lead.end():]
    for group in groups:
        for who, pattern in group.items():
            if pattern.match(tail):
                return who
    named = False
    for group in groups:
        # (matched in the whole sentence, so that a name which is one only before a figure, "the EU's 54.55%", is seen)
        before = [(m.end(), who) for who, pattern in group.items() for m in pattern.finditer(sentence) if m.end() <= start]
        named = named or bool(before)
        before = [(e, who) for e, who in before if not _AGAINST_BEFORE.search(sentence[e:start])]
        if before:
            return max(before)[1]
    for group in groups:
        following = [(m.start(), who) for who, pattern in group.items() for m in pattern.finditer(after)]
        if following:
            at, who = min(following)
            return "" if named or _SET_AGAINST.search(after[:at]) else who
    return "" if named else None


# The names a country is written with: its own, and the word for what is its ("German storage", "the Dutch stores").
_COUNTRY_FORMS = {
    "AT": "Austria|Austrian", "BE": "Belgium|Belgian", "BG": "Bulgaria|Bulgarian", "CY": "Cyprus|Cypriot", "CZ": "Czechia|Czech",
    "DE": "Germany|German", "DK": "Denmark|Danish", "EE": "Estonia|Estonian", "ES": "Spain|Spanish", "FI": "Finland|Finnish",
    "FR": "France|French", "GR": "Greece|Greek", "HR": "Croatia|Croatian", "HU": "Hungary|Hungarian", "IE": "Ireland|Irish",
    "IT": "Italy|Italian", "LT": "Lithuania|Lithuanian", "LU": "Luxembourg|Luxembourgish", "LV": "Latvia|Latvian",
    "MT": "Malta|Maltese", "NL": "Netherlands|Dutch|Holland", "PL": "Poland|Polish", "PT": "Portugal|Portuguese",
    "RO": "Romania|Romanian", "SE": "Sweden|Swedish", "SI": "Slovenia|Slovenian|Slovene", "SK": "Slovakia|Slovakian|Slovak"}
COUNTRY_WORDS = {code: re.compile(r"\b(?:" + forms + r")\b") for code, forms in _COUNTRY_FORMS.items()}
# The EU as a whole, not "the EU countries" (the group that is ranked)
_EU = r"(?:EU|European\s+Union)"
_EU_WHOLE = re.compile(r"\b" + _EU + r"\s+as\s+a\s+whole\b|\bas\s+a\s+whole\b|\b" + _EU + r"[- ](?:wide|total|average|aggregate|figure|level|overall)\b|\bbloc\b|"
                       r"\bfor\s+the\s+" + _EU + r"\b(?!\s+(?:countr|member|state|nation))|"
                       # "below the EU's 54.55%", "a fifth of the EU's 617.71 TWh" (a draft of the sixth paid check)
                       r"\b" + _EU + r"['\u2019]s(?=\s+\d)|"
                       # "..., with the EU at 54.35% full": the EU set beside the countries with a figure of its own.
                       # Sent back as Croatia's, the country before it (the gate of af76230, 1 Jan 2027; idea 566).
                       # Not "the fullest in the EU at 95.51%", where the EU is the place and the figure a country's.
                       # The word before it is looked back at, not matched: the name starts at "the", so that in
                       # "Slovakia was at 30.00%, the EU at 60.00%" the comma does not make the EU the owner named
                       # right after Slovakia's figure.
                       # (After "against", "versus" and "compared with" the figure was the EU's already: `_AGAINST_BEFORE`.)
                       r"(?:" + "|".join(f"(?<={w})" for w in (
                           r"\bwith ", r"\band ", r"\bwhile ", r"\bwhereas ", r"\bbut ", ", ", r"\(")) + r")the\s+"
                       + _EU + r"(?:\s+(?:itself|overall|together))?\s+at(?=\s+\d)|"
                       r"\b" + _EU + r"\s+(?:(?:gas\s+)?(?:storage|stores?|stocks?)\s+)?(?:was|is|were|are|held|holds|stood|stands|had|has)\b")
# ... and the EU named any other way, which is often the place the countries are in ("the fullest EU gas store",
# "the least full in the EU"): it owns a figure only where no country does
_EU_PLACE = re.compile(r"\bEU\b(?!\s+(?:countr|member|state|nation))|\bEuropean\s+Union\b|\bEurope\b(?!an)")
_TWH_NEXT = re.compile(r"\s*(?:TWh|terawatt)", re.I)
_COUNT_OF_COUNTRIES_NEXT = re.compile(r"\s+(?:(?:EU|European)\s+)?(?:countr|member|state|nation|of\s+them)", re.I)
# How a ranking is worded. By how full a store is; by the gas it holds; and words that could be either.
_RANK_WORDS = [
    ("full", True, r"least\s+full|emptiest|least\s+filled|lowest\s+(?:fill\w*|fullness|percent\w*|share)"),
    ("full", False, r"fullest|most\s+full|highest\s+(?:fill\w*|fullness|percent\w*|share)"),
    ("held", True, r"least\s+gas|smallest\s+(?:stores?|stocks?|volumes?|amounts?|inventor\w+|reserves?)|h[eo]lds?\s+the\s+least|held\s+the\s+least|"
                   r"fewest\s+TWh|lowest\s+(?:volumes?|amounts?|stocks?|inventor\w+)|least\s+in\s+storage"),
    ("held", False, r"most\s+gas|(?:largest|biggest)\s+(?:stores?|stocks?|volumes?|amounts?|inventor\w+|reserves?)|h[eo]lds?\s+the\s+most|held\s+the\s+most|"
                    r"highest\s+(?:volumes?|amounts?|stocks?|inventor\w+)|most\s+in\s+storage"),
    # the comparative that is a ranking: "Slovakia has less gas in storage than any other EU country" (the tester's L2)
    ("held", True, r"less\s+gas\b[^.;]*?\bthan\s+any\b"), ("held", False, r"more\s+gas\b[^.;]*?\bthan\s+any\b"),
    ("full", True, r"less\s+full\s+than\s+any\b|emptier\s+than\s+any\b"), ("full", False, r"fuller\s+than\s+any\b"),
    ("any", True, r"lowest|smallest|least\s+(?:storage|stored)"),
    ("any", False, r"highest|largest|biggest|most\s+(?:storage|stored)"),
    # the short form after a ranking already named: "Sweden holds the least at 0.08 TWh, and Italy the most at 140.11 TWh"
    ("any", True, r"the\s+least(?=\s*(?:[,.;:)(]|at\b|with\b|of\s+all\b|\d|$))"),
    ("any", False, r"the\s+most(?=\s*(?:[,.;:)(]|at\b|with\b|of\s+all\b|\d|$))"),
]
# A place in the ranking: "the fifth least full", "fifth-lowest", "the second largest store" (four true drafts of the
# paid check of 31 Dec 2026 were sent back as if they had said "the least full").
_RANK_NTH = {"second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10}
_nth = lambda word: _RANK_NTH.get(word.lower()) or int(re.match(r"\d+", word)[0])   # noqa: E731
_RANK_ORDINAL = re.compile(r"\b(" + "|".join(_RANK_NTH) + r"|\d{1,2}(?:st|nd|rd|th))[\s-]+$", re.I)
_RANK = re.compile("|".join(f"(?P<r{i}>\\b(?:{words})\\b)" for i, (_, _, words) in enumerate(_RANK_WORDS)), re.I)
# ... a ranking's list of countries ends where a comparison starts ("far less than Germany", "against 150 TWh in Germany")
_RANK_BREAK = re.compile(r"\b(?:than|against|compared|versus|vs|while|whereas|but|unlike|after|behind|ahead|following|beside)\b", re.I)
# ("Sweden holds the least", "Slovakia's storage is the least full", "and Sweden the smallest": a few words, no comma, no "and")
_RANK_SUBJECT = re.compile(r"[A-Za-z]+(?:'s)?\s+(?:(?!and\b|or\b)[A-Za-z-]+\s+){0,4}?", re.I)
_RANK_AMONG = re.compile(r"\b(?:among|one\s+of|some\s+of)\s+(?:the\s+)?$", re.I)
STORAGE_AMONG = 5
# A ranking whose words could be either measure is read by what its sentence speaks of: "Slovakia's gas stocks are the
# lowest in the EU" is the gas held (the tester's L2: the adviser's question 078 in other words).
_SPEAKS_OF_HELD = re.compile(r"\bgas\s+(?:stocks?|in\s+storage|held|volumes?|reserves?)\b|\bTWh\b|\bstocks?\b|\binventor\w+|\bvolumes?\b|\bamounts?\b", re.I)
_SPEAKS_OF_FULL = re.compile(r"\bfull\w*|%|\bpercent\w*|\bfill\w*", re.I)
# A place of its own after the ranking is named: "the Netherlands is the second least full, and Germany the fifth"
_RANK_BY = re.compile(r"\s+(?:stores?\s+|storage\s+)?(?:by|in)\s+(?:the\s+)?(?:(volume|gas\s+held|gas|TWh|amount|size)|fullness|percent\w*|how\s+full|fill)\b", re.I)
_RANK_NOT = re.compile(r"\b(?:not|nor|rather\s+than|instead\s+of)\s+(?:the\s+)?$", re.I)
_RANK_OWN_PLACE = re.compile(r"\bthe\s+(" + "|".join(_RANK_NTH) + r"|\d{1,2}(?:st|nd|rd|th))\b(?![\s-]+(?:least|most|lowest|highest|largest|smallest|fullest|emptiest|biggest|from))", re.I)


def _storage_tables(r) -> tuple[dict[str, float], dict[str, float]]:
    full = {k.split(".", 1)[1]: v for k, v in r.values.items() if k.startswith("full_pct.") and not k.endswith(".EU")}
    held = {k.split(".", 1)[1]: v for k, v in r.values.items() if k.startswith("twh.") and not k.endswith(".EU")}
    return full, held


def _at_the_end(codes: set[str], table: dict[str, float], low: bool, k: int) -> bool:
    """Are these countries all among the k lowest (or highest) of the table, a tie at the edge counted in?"""
    order = sorted(table.values(), reverse=not low)
    edge = order[min(k, len(order)) - 1]
    return all(c in table and (table[c] <= edge if low else table[c] >= edge) for c in codes)


def _country_figures(sentence: str, r, elsewhere: list[float]) -> list[tuple[int, int, str, set[str]]]:
    """The numbers of a sentence that are a country's (or the EU's) figure in the reading: (start, end, as written,
    the codes that hold it). A percent is a figure of how full, any other number of the gas held."""
    out = []
    for m in (t for t in _TOKEN.finditer(sentence) if t.lastgroup == "num"):
        tok = m.group().rstrip(",")
        try:
            n, dp = _parse(tok)
        except ValueError:
            continue
        after = sentence[m.start() + len(tok):]
        as_pct = bool(_HORMUZ_PCT_NEXT.match(after))
        if not as_pct and _quotes(r.values.get("countries_count", -1.0), n, dp) and _COUNT_OF_COUNTRIES_NEXT.match(after):
            continue
        prefix = "full_pct." if as_pct else "twh."
        holders = {k.split(".", 1)[1] for k, v in r.values.items() if k.startswith(prefix) and _quotes(v, n, dp)}
        if not holders or (not as_pct and not _TWH_NEXT.match(after) and any(_quotes(x, n, dp) for x in elsewhere)):
            continue
        out.append((m.start(), m.start() + len(tok), tok, holders))
    return out


def _listed_in_order(sentence: str, r, elsewhere: list[float]) -> bool:
    """Names first and their figures after, in the same order: "Portugal, Sweden and Poland are the fullest, at
    95.51%, 90.51% and 81.03%" (the tester's L3, a common form). As many countries as figures, every name before
    the first figure, and each figure its own country's."""
    figures = _country_figures(sentence, r, elsewhere)
    names = sorted((m.start(), c) for c, w in COUNTRY_WORDS.items() if f"full_pct.{c}" in r.values for m in w.finditer(sentence))
    return (len(figures) > 1 and len(names) == len(figures) and names[-1][0] < figures[0][0]
            and all(c in holders for (_, c), (*_, holders) in zip(names, figures)))


def _storage_rank_problems(answer: DeskAnswer, text: str) -> list[str]:
    cited = [r for r in answer.readings if r.key.startswith("storage_rank:")]
    if not cited:
        return []
    r = cited[0]
    full, held = _storage_tables(r)
    owners = {c: COUNTRY_WORDS[c] for c in full if c in COUNTRY_WORDS} | {"EU": _EU_WHOLE}
    name = lambda c: "the EU as a whole" if c == "EU" else _COUNTRY_FORMS[c].split("|")[0]   # noqa: E731
    elsewhere = [x for f in answer.facts for x in (f.latest_value, f.base_value, f.change_abs, f.change_pct) if x is not None]
    elsewhere += [s.spread for s in answer.spreads] + [v for o in answer.readings if o not in cited for v in o.values.values()]
    problems: list[str] = []
    clean = _blank_dates(text)
    cuts = [0] + [m.end() for m in re.finditer(r"(?<=[.!?;])\s+", clean)] + [len(clean)]
    for a, b in zip(cuts, cuts[1:]):
        sentence = clean[a:b]
        listed = _listed_in_order(sentence, r, elsewhere)
        # 1. a country's figure stands with that country's name
        for start, end, tok, holders in ([] if listed else _country_figures(sentence, r, elsewhere)):
            who = _said_of(sentence, start, end, owners, weak={"EU": _EU_PLACE})
            if who is None:
                problems.append(f"'{tok}' is the figure of {' and of '.join(name(c) for c in sorted(holders))} in the reading of gas "
                                "storage by country; the sentence has to name the country it is of")
                break
            if who and who not in holders:
                problems.append(f"'{tok}' is the figure of {' and of '.join(name(c) for c in sorted(holders))}; the sentence says it "
                                f"of {name(who)}. Give each figure with its own country's name")
                break
        # 2. a ranking names the countries that are at that end, by the measure its words say
        ranks = [(m.start(), m.end(), _RANK_WORDS[int(m.lastgroup[1:])]) for m in _RANK.finditer(sentence)]
        if not ranks:
            continue
        named = sorted((m.start(), c) for c in full if c in COUNTRY_WORDS for m in COUNTRY_WORDS[c].finditer(sentence))
        groups: dict[tuple[int, int], set[str]] = {}
        for at, (pos, code) in enumerate(named):
            earlier = [i for i, (s, e, _) in enumerate(ranks) if e <= pos]
            later = [i for i, (s, e, _) in enumerate(ranks) if s > pos]
            # the ranking a country is the subject of comes right after it ("and Sweden holds the least gas"); a
            # country in a list belongs to the ranking before it ("the least full were Slovakia, Croatia and Latvia")
            subject = bool(later) and bool(_RANK_SUBJECT.fullmatch(sentence[pos:ranks[later[0]][0]]))
            i = later[0] if subject or not earlier else earlier[-1]
            s, e, _ = ranks[i]
            between = sentence[pos:s] if i in later else sentence[e:pos]
            if _RANK_BREAK.search(between) or _RANK_NOT.search(sentence[:pos]):
                continue        # after "than", "against", "while": a country the ranked ones are compared with; or "not Slovakia"
            # a country named after the ranking may have a place of its own: "..., and Germany, at 46.08%, the fifth"
            own = _RANK_OWN_PLACE.search(sentence[pos:named[at + 1][0] if at + 1 < len(named) else len(sentence)]) if i in earlier else None
            groups.setdefault((i, _nth(own[1]) if own else 0), set()).add(code)
        for (i, own), codes in groups.items():
            s, e, (measure, low, _) = ranks[i]
            nth = _RANK_ORDINAL.search(sentence[:s])
            place = own or (_nth(nth[1]) if nth else 0)
            # the measure said right after the ranking is its measure: "the emptiest by volume is Sweden" (a draft of the
            # fifth paid check)
            by = _RANK_BY.match(sentence[e:])
            if by:
                measure = "held" if by[1] else "full"
            elif measure == "any" and bool(_SPEAKS_OF_HELD.search(sentence)) != bool(_SPEAKS_OF_FULL.search(sentence)):
                measure = "held" if _SPEAKS_OF_HELD.search(sentence) else "full"
            k = max(len(codes), place, STORAGE_AMONG if _RANK_AMONG.search(sentence[:s]) else 0)
            # one country at a named place is at that place and not nearer the end
            exact = lambda table: not (place > 1 and len(codes) == 1 and _at_the_end(codes, table, low, place - 1))   # noqa: E731
            ok = {"full": _at_the_end(codes, full, low, k) and exact(full), "held": _at_the_end(codes, held, low, k) and exact(held)}
            if ok[measure] if measure != "any" else (ok["full"] or ok["held"]):
                continue
            table, what, unit = (held, "the gas held", " TWh") if measure == "held" else (full, "how full the storage is", "%")
            order = sorted(table, key=lambda c: (table[c], c), reverse=not low)[:max(len(codes), place, 1)]
            problems.append(
                f"The sentence says \"{sentence[s:e]}\" of {', '.join(name(c) for c in sorted(codes))}. By {what}, the "
                f"{'lowest' if low else 'highest'} {'is' if len(order) == 1 else 'are'} "
                f"{', '.join(f'{name(c)} ({table[c]:.2f}{unit})' for c in order)}. How full a store is and how much gas it holds are "
                "two rankings: say which one you give, and name the countries of that one")
            break
    return list(dict.fromkeys(problems))


# The rest of a total: the words it is called by. "the rest of the United States" is the rest, not the country.
_REST_WORD = re.compile(r"\b(?:rest|others?|elsewhere|outside|excluding|remain\w*|everything\s+else|everywhere\s+else|non-[A-Za-z]+|ex-[A-Za-z]+)\b", re.I)
_TOTAL_WORD = re.compile(r"\b(?:total|totals|overall|nationwide|national|whole|altogether|all\s+rigs|in\s+all)\b", re.I)


def _part_rest_owners(r) -> tuple[dict[str, re.Pattern], str, re.Pattern] | None:
    m = re.match(r"(.+?) against the rest of (.+?):", r.title or "")
    if not m:
        return None
    line, area = m.group(1), re.sub(r"^the\s+", "", m.group(2))
    area_words = [re.escape(area)] + (["US", r"U\.S\.", "America", "American"] if area == "United States" else [])
    name = re.escape(line)
    # "outside the Permian", "excluding the Permian", "non-Permian": the part's name there is the rest's
    apart = (r"\b(?:outside|excluding|other\s+than|apart\s+from|aside\s+from|beyond|without|less)\s+(?:of\s+)?(?:the\s+)?" + name
             + r"\b|\b(?:non|ex)-" + name + r"\b")
    return ({"part": re.compile(r"\b" + name + r"\b", re.I),
             "rest": re.compile(apart + "|" + _REST_WORD.pattern + r"(?:\s+of\s+(?:the\s+)?(?:" + "|".join(area_words) + r")\b)?", re.I),
             "total": re.compile(_TOTAL_WORD.pattern + r"|\b(?:" + "|".join(area_words) + r")(?![A-Za-z])", re.I)},
            line, re.compile(r"\s*(?:" + apart + r")", re.I))


def _part_rest_problems(answer: DeskAnswer, text: str) -> list[str]:
    problems: list[str] = []
    clean = _blank_dates(text)
    # ... clause by clause: "The Permian is holding up better than the rest: it rose 20.00% and the rest rose 10.00%"
    cuts = [0] + [m.end() for m in re.finditer(r"(?<=[.!?;:])\s+", clean)] + [len(clean)]
    stops = [0] + [m.end() for m in re.finditer(r"(?<=[.!?;])\s+", clean)] + [len(clean)]
    for r in answer.readings:
        made = _part_rest_owners(r) if r.key.startswith("part_of_total:") else None
        if made is None:
            continue
        owners, line, apart = made
        elsewhere = [x for f in answer.facts if f.series_id not in r.series_ids
                     for x in (f.latest_value, f.base_value, f.change_abs, f.change_pct) if x is not None]
        elsewhere += [s.spread for s in answer.spreads] + [v for o in answer.readings if o is not r for v in o.values.values()]
        for a, b in zip(cuts, cuts[1:]):
            sentence = clean[a:b]
            # the whole sentence the clause stands in: "the rest's rise is the larger: a rise of 35 rigs against the
            # Permian's +33" names the rest before its colon (a draft of the fifth paid check was sent back for it)
            whole = clean[max((c for c in stops if c <= a), default=0):min((c for c in stops if c >= b), default=len(clean))]
            # the area's name inside "the rest of the United States" is the rest's, so it is read as the rest alone
            names = {who: [m for m in pattern.finditer(sentence)] for who, pattern in owners.items()}
            rest_spans = [(m.start(), m.end()) for m in names["rest"]]
            for who in ("total", "part"):
                names[who] = [m for m in names[who] if not any(s <= m.start() < e for s, e in rest_spans)]
            for m in (t for t in _TOKEN.finditer(sentence) if t.lastgroup == "num"):
                tok = m.group().rstrip(",")
                try:
                    n, dp = _parse(tok)
                except ValueError:
                    continue
                after = sentence[m.start() + len(tok):]
                as_pct = bool(_HORMUZ_PCT_NEXT.match(after))
                keys = {k for k, v in r.values.items() if ("pct" in k) == as_pct and k not in ("lookback_days", "days_between")
                        and _quotes(v, n, dp)}
                holders = {"share" if "share" in k else k.split("_", 1)[0] for k in keys}
                if not holders:
                    continue
                if not any(names.values()) and any(_quotes(x, n, dp) for x in elsewhere):
                    continue    # a sentence about something else, whose own figure this is
                if holders == {"rest"} and not owners["rest"].search(whole):
                    problems.append(f"'{tok}' is the figure of the rest (the total less {line}, worked out by code); the sentence has "
                                    "to say it of the rest")
                    break
                # who the figure is said of: the one of the three named right after it, else the last named before it.
                # A figure with no name before it is nobody's yet: "oil rigs rose, from 412 to 477, while the rest of the
                # United States rose by 3" was sent back with 412 read as the rest's (the paid check of 31 Dec 2026).
                said = {who: [(x.start(), x.end()) for x in found] for who, found in names.items() if found}
                tail = after[re.match(r"\s*(?:%|percent\b|per\s+cent\b)?\s*(?:(?:in|for|at|by|of)\s+)?(?:the\s+)?", after, re.I).end():]
                at = m.start() + len(tok) + (len(after) - len(tail))
                right_after = [who for who, spans in said.items() if any(s == at for s, _ in spans)]
                named_before = [(e, who) for who, spans in said.items() for s, e in spans if e <= m.start()]
                # "against" between a name and the figure hands the figure to the next one named: "rose 13.36% to 280
                # rigs, against a rise of 11.71% to 334 in the rest of the country" (the tester's L3)
                before = [(e, who) for e, who in named_before if not _AGAINST_BEFORE.search(sentence[e:m.start()])]
                # ... the next one named in the same clause: "477 oil rigs against 412 a year earlier, a rise of 15.78%, while
                # the rest ..." hands the 412 to nobody (a draft of the tenth paid check was sent back with it read as the rest's)
                nxt = min(((s, who) for who, spans in said.items() for s, _ in spans if s > m.start()), default=None)
                handed = nxt[1] if nxt and named_before and not before and not _MOVED_CLAUSE.search(sentence[m.end():nxt[0]]) else None
                who = right_after[0] if right_after else max(before)[1] if before else handed
                # "Excluding the Permian, the US count is ...": what follows such an opening is said of the rest
                if who == "total" and apart.match(sentence):
                    who = "rest"
                if holders == {"share"}:
                    who = "rest" if "rest" in right_after else max(before)[1] if before else None
                    if who == "rest":
                        problems.append(f"'{tok}' is {line}'s share of the total; the sentence says it of the rest")
                        break
                    now, was = r.values.get("part_share_pct"), r.values.get("part_share_pct_before")
                    up, down = bool(_SHARE_UP.search(sentence)), bool(_SHARE_DOWN.search(sentence))
                    if now is not None and was is not None and round(now, 2) != round(was, 2) and up != down and up != (now > was) \
                            and _quotes(now, n, dp) and re.search(r"\bshare\b", sentence, re.I):
                        problems.append(f"{line}'s share of the total {'rose' if now > was else 'fell'} from {was:.2f}% to {now:.2f}%; "
                                        f"the sentence says it {'fell' if now > was else 'rose'}")
                        break
                    continue
                if who == "rest" and "rest" not in holders:
                    whose = f"{line}'s" if holders == {"part"} else f"the total's, which includes {line}"
                    problems.append(f"'{tok}' is {whose}; the sentence says it of the rest. The rest is the total less {line}: give "
                                    "the rest's own figure from the reading")
                    break
                if who == "part" and holders == {"rest"}:
                    problems.append(f"'{tok}' is the figure of the rest; the sentence says it of {line}")
                    break
            else:
                verdict = _which_moved_more(sentence, names, r.values, line)
                if verdict:
                    problems.append(verdict)
                    break
                continue
            break
    return list(dict.fromkeys(problems))


# Which of the two moved more is the answer to the question, and code knows it (the reading's own sentence says it).
# A sentence that sets the part against the rest with one of these words agrees with the two changes: in percent,
# or in the count itself where the sentence says so (the tester's M1, 31 Dec 2026: "The Permian rose by 13.36%, less
# than the rest, which rose by 11.71%" passed). Words of size are read by how far each moved, whichever way; words
# of standing by the change with its sign.
_MOVED_SIZE = {"more": 1, "faster": 1, "quicker": 1, "sharper": 1, "steeper": 1, "harder": 1, "larger": 1, "bigger": 1, "greater": 1,
               "less": -1, "slower": -1, "smaller": -1}
_MOVED_STANDING = {"better": 1, "stronger": 1, "ahead": 1, "outpace": 1, "outpaces": 1, "outpaced": 1, "outpacing": 1,
                   "outperform": 1, "outperforms": 1, "outperformed": 1, "outperforming": 1,
                   "worse": -1, "weaker": -1, "behind": -1, "lag": -1, "lags": -1, "lagged": -1, "lagging": -1, "trail": -1, "trails": -1, "trailed": -1,
                   "trailing": -1, "underperform": -1, "underperforms": -1, "underperformed": -1, "underperforming": -1}
_MOVED = re.compile(r"\b(" + "|".join({**_MOVED_SIZE, **_MOVED_STANDING}) + r")\b(?!\s+than\s+(?:\d|an?\b|half|twice|double|the\s+whole))", re.I)
# A sentence that asks or weighs says nothing. A "not" is read where it stands (below): until the tester's review of
# 16577c3 any "not" or "No," let the whole sentence off, and "The Permian is not holding up better than the rest in
# percentage terms" (it rose by more) was delivered by a paid check, on the very question this rule is for.
_MOVED_OPEN = re.compile(r"\b(?:neither|nor|whether|if)\b|\?", re.I)
# ("does not seem to have been holding up any better": eight words may stand between; "no better than the rest" is "not better")
# ("is not falling and is holding up better": the words after "not" stop at "and", "but", "or", the tester's O2)
_MOVED_NOT = re.compile(r"(?:\b(?:not|never|no\s+longer)\b|n't)((?:\s+(?!and\b|but\b|or\b)[A-Za-z]+){0,8})\s*$|\bno()\s+$", re.I)
_MOVED_SOFT_AFTER = re.compile(r"[^,;:]*?\b(?:by\s+(?:much|far)|in\s+a(?:ny)?\s+(?:meaningful|real|material)\s+(?:sense|way)|meaningfully|materially)\b", re.I)
_MOVED_SOFTENED = re.compile(r"\b(?:much|far|only|just|clearly|significantly|necessarily)\b", re.I)
# The word is not of the two moves: "more slowly", "a more modest rise", "from a larger base", "more rigs than a year ago"
_MOVED_NOT_OF_A_MOVE = re.compile(r"\s+(?:slowly|modest\w*|gradual\w*|muted|subdued|or\s+less|base\b|total\b|share\b|"
                                  r"(?:[a-z]+\s+){0,2}than\s+(?:a|one|last|the\s+(?:same|previous))\s+(?:year|month|week|quarter|time))", re.I)
_MOVED_OF_A_LEVEL = ("larger", "bigger", "smaller", "greater")
_A_MOVE = re.compile(r"\b(?:rise|rose|risen|rising|gain\w*|increas\w*|fall|fell|fallen|falling|drop\w*|declin\w*|chang\w*|grow\w*|grew|mov\w*|add\w*|percent\w*)\b|%", re.I)


def _moved_subject(sentence: str, m: re.Match, names: dict[str, list]) -> tuple[str | None, bool]:
    """Which of the two a word of comparison is said of, and whether it is said the other way round ("outpaced by").
    The one "than" points away from ("less than the rest" is said of the part); else the one named last in the word's
    own clause; else, where the clause says "it", the first one the sentence names. None where the word is not of
    the two moves, or of neither of the two."""
    word, other = m.group(1).lower(), {"part": "rest", "rest": "part"}
    bounds = [0] + [x.end() for x in _MOVED_CLAUSE.finditer(sentence) if x.end() <= m.start()]
    clause_end = min([x.start() for x in _MOVED_CLAUSE.finditer(sentence) if x.start() >= m.end()] + [len(sentence)])
    if _MOVED_NOT_OF_A_MOVE.match(sentence[m.end():]) or (word in _MOVED_OF_A_LEVEL and not _A_MOVE.search(sentence[bounds[-1]:clause_end])):
        return None, False
    starts = {x.start(): who for who in ("part", "rest") for x in names[who]}
    before = sorted((x.end(), who) for who in ("part", "rest") for x in names[who] if x.end() <= m.start())
    by = re.match(r"\s+by\s+(?:the\s+)?", sentence[m.end():], re.I) if word.startswith(("outpac", "outperf", "underperf")) else None
    if by and m.end() + by.end() in starts and before:
        return before[-1][1], True
    than = re.match(r"[^,;:.]*?\bthan\s+(?:the\s+|in\s+|for\s+)*", sentence[m.end():], re.I)
    if than and m.end() + than.end() in starts:
        return other[starts[m.end() + than.end()]], False
    own = [who for end, who in before if end > bounds[-1]]
    if own:
        return own[-1], False
    return (before[0][1] if before and re.search(r"\b(?:it|its)\b", sentence[bounds[-1]:m.start()], re.I) else None), False
# The count as a measure, never as the thing's name: "the Permian rig count is holding up better" names what is asked
# about, and for a day read "rig count" as "in the count" and turned true verdicts over (the tester's N1 on bbb70c2).
# "In rig terms" is the count with its words the other way round: "so the rest grew slightly faster in rig terms but the
# Permian grew faster in percent terms", true in both halves, was sent back in the release gate of 1 Jan 2027 (the
# first run of 0c399bf) because only "in terms of the rig count" and its like were read.
_IN_THE_COUNT = re.compile(r"\babsolute\b|\b(?:in|by)\s+(?:terms\s+of\s+)?(?:the\s+)?(?:rig\s+)?(?:numbers?|counts?)\b|\bin\s+(?:the\s+)?rigs\b|"
                           r"\bcount\s+itself\b|\b(?:more|fewer|less)\s+rigs\b|\brig\s+for\s+rig\b|"
                           r"\bin\s+rig(?:[\s-]+count)?\s+terms\b|\bin\s+terms\s+of\s+rigs\b", re.I)
_IN_PERCENT = re.compile(r"%|\bpercent\w*|\bproportion\w*|\brelative\b", re.I)
_MOVED_CLAUSE = re.compile(r"[,;:]|\b(?:but|though|although|while|whereas|yet)\b", re.I)


def _measures_of(sentence: str, at: int) -> list[bool]:
    """The measures a word at `at` may be read in, as "is it the count?": by what its own clause says ("growing
    slightly faster in percentage terms but the rest still added more rigs in absolute terms" is two clauses and two
    measures: four true drafts of the fifth paid check were sent back when one measure was read for the whole
    sentence, and one answer ran out of drafts); else by what the clauses say that have no such word of their own
    ("In the count, the rest rose more": a measure named in another word's clause is that word's, the tester's E1);
    either where those speak of both; percent where nothing is said."""
    bounds = [0] + [m.end() for m in _MOVED_CLAUSE.finditer(sentence)] + [len(sentence) + 1]
    clauses = [(a, b, sentence[a:b]) for a, b in zip(bounds, bounds[1:])]
    own = next(text for a, b, text in clauses if a <= at < b)
    free = " ".join(text for a, b, text in clauses if not a <= at < b and not _MOVED.search(text))
    for text in (own, free):
        count, percent = bool(_IN_THE_COUNT.search(text)), bool(_IN_PERCENT.search(text))
        if count != percent:
            return [count]
        if count and percent and text is own:
            # one clause that names both: "only a little ahead of the rest in percentage terms and the rest still
            # added more rigs in absolute number" (a true paid answer; the tester's N2)
            return [False, True]
    return [False, True] if _IN_THE_COUNT.search(free) else [False]


_SHARE_UP = re.compile(r"\b(?:rose|risen|rises|rising|grew|gained|increased|climbed|up|higher|edged\s+up)\b", re.I)
_SHARE_DOWN = re.compile(r"\b(?:fell|fallen|falls|falling|dropped|declined|shrank|slipped|down|lower)\b", re.I)


def _which_moved_more(sentence: str, names: dict[str, list], v: dict[str, float], line: str) -> str:
    if _MOVED_OPEN.search(sentence):
        return ""
    for m in _MOVED.finditer(sentence):
        word = m.group(1).lower()
        subject, turned = _moved_subject(sentence, m, names)
        if subject is None:
            continue
        # "not": of a word of size it says little ("not falling faster" may be rising), so the word is left alone; of
        # a word of standing it turns the claim round ("is not holding up better"), unless softened ("not much better")
        denied = _MOVED_NOT.search(sentence[:m.start()])
        if denied and (word in _MOVED_SIZE or _MOVED_SOFTENED.search(denied[1] or "") or _MOVED_SOFT_AFTER.match(sentence[m.end():])):
            continue
        judged = []
        for in_count in _measures_of(sentence, m.start()):
            part, rest = (v["part_change"], v["rest_change"]) if in_count else (v["part_change_pct"], v["rest_change_pct"])
            part, rest = round(part, 2), round(rest, 2)
            mine, other = (part, rest) if (subject == "part") != turned else (rest, part)
            if word in _MOVED_SIZE:
                # one rose and one fell, or one did not move: "more" has no one reading
                ok = True if mine * other <= 0 else (abs(mine) - abs(other)) * _MOVED_SIZE[word] > 0
            else:
                ok = (mine - other) * _MOVED_STANDING[word] > 0
                ok = (not ok and part != rest) if denied else ok
            judged.append((ok, in_count, part, rest))
        if not any(ok for ok, *_ in judged):
            _, in_count, part, rest = judged[0]
            said = lambda x: "did not change" if x == 0 else (f"{'rose' if x > 0 else 'fell'} by {abs(x):,.0f}" if in_count   # noqa: E731
                                                              else f"{'rose' if x > 0 else 'fell'} by {abs(x):.2f}%")
            return (f"The sentence says \"{'not ' if denied else ''}{m.group(1)}\" of {line if subject == 'part' else 'the rest'}. "
                    f"{'In the count itself' if in_count else 'In percent'} {line} {said(part)} and the rest {said(rest)}. Say which moved "
                    "more as these figures have it, and say the measure in the same clause: \"in percent\" or \"in the count\"")
    return ""


# The first word of the answer is a verdict too, and it names nobody: "Not by the year's measure: ... The Permian grew
# faster in percent terms" opened four of thirty-four paid answers to "Is the Permian rig count holding up better than
# the rest?", each with 13.36% against 11.71% in the same answer (the tester's O1, 31 Dec 2026). Where the question asks
# which of the two stands better, the opening "Yes", "No" or "Not" agrees with the two changes: in percent, or in the
# count where the opening says so; a softened opening ("Not by much") is left alone.
_ASKS_BETTER = re.compile(r"\b(?:better|stronger|ahead|outpac\w*|outperform\w*|holding\s+up|held\s+up|hold\s+up)\b", re.I)
_ASKS_WORSE = re.compile(r"\b(?:worse|weaker|behind|lag\w*|trail\w*|underperform\w*)\b", re.I)
# ("No clear winner." and "No single measure settles it." are no verdict: a "No" is one before a stop or a word that
# carries it on, the tester's P4)
_OPENS = re.compile(r"\s*(yes|not|no(?=\s*[,.:;!]|\s+(?:by|in|on|over|not|it|the|if)\b|\s*$))\b", re.I)
# The question is about the rest ("Has the rest of the US held up better than the Permian?"): the verdict is the other
# way round, and no rule here reads it (the tester's P3)
_ASKS_OF_THE_REST = re.compile(r"\b(?:rest|elsewhere|others?|everything\s+else)\b", re.I)
_OPENING_SOFT = re.compile(r"\b(?:much|far|clearly|significantly|meaningfully|materially|decisively|really|quite|entirely|exactly|narrowly|"
                           r"slightly|barely|only|just|partly|margin\w*)\b", re.I)


def part_rest_opening(answer: DeskAnswer, question: str | None) -> str:
    """What the opening word of an answer that cites a part against the rest gets wrong, "" when nothing. A rule
    about the whole answer and its question, so it is the output check's (agent.grounded), not a sentence's."""
    question = question or ""
    better, worse = bool(_ASKS_BETTER.search(question)), bool(_ASKS_WORSE.search(question))
    opens = _OPENS.match(answer.summary or "")
    if better == worse or not opens:
        return ""
    # One part against its own rest, and nothing else: with two parts cited the question may set one part against the
    # other, and with two lookbacks no plain Yes or No is right for both (the tester's P1 and P2: true openings were
    # sent back and false ones passed). And not where the question is asked of the rest.
    asked = (_ASKS_BETTER if better else _ASKS_WORSE).search(question)
    if sum(r.key.startswith("part_of_total:") for r in answer.readings) != 1 or _ASKS_OF_THE_REST.search(question[:asked.start()]):
        return ""
    for r in answer.readings:
        made = _part_rest_owners(r) if r.key.startswith("part_of_total:") else None
        if made is None:
            continue
        _, line, _ = made
        v = r.values
        opening = re.split(r"[.;:!?]", _blank_dates(answer.summary), maxsplit=1)[0]
        if _OPENING_SOFT.search(opening):
            return ""
        count, percent = bool(_IN_THE_COUNT.search(opening)), bool(_IN_PERCENT.search(opening))
        says_yes = opens[1].lower() == "yes"
        bears = []
        for in_count in ([count] if count != percent else [False, True] if count else [False]):
            part, rest = (round(v["part_change"], 2), round(v["rest_change"], 2)) if in_count else \
                (round(v["part_change_pct"], 2), round(v["rest_change_pct"], 2))
            if part == rest:
                return ""
            bears.append(((part > rest) == better) == says_yes)
        if not any(bears):
            return (f"The summary opens with \"{opens[1]}\" under a question that asks whether {line} did {'better' if better else 'worse'} "
                    f"than the rest. In percent {line} {_moved_pct(v['part_change_pct'])} and the rest {_moved_pct(v['rest_change_pct'])}, and "
                    f"in the count {_moved_count(v['part_change'])} against {_moved_count(v['rest_change'])}. Open with the verdict these "
                    "figures bear, and name the measure in the opening where it is the count")
    return ""


# ---- a yes-or-no question about normal traffic through Hormuz gets its answer in the first word ---------------------
# The owner, 1 Jan 2027, of "Is tanker traffic through Hormuz normal?": "answer can start, with a one line answer. No,
# ...". The live answer opened with UKMTO's count and reached "so traffic is well below the 2022 level" at the end of
# its second sentence.
# What "normal" is here, written down so that it can be argued with: UKMTO's count as a percent of PortWatch's average
# of 2022, the level the reading measures against. Under three quarters of it is not normal; within a tenth of it is;
# between the two, and above it, no word is forced and none is judged. For a question about tankers, the tankers'
# percent. It is a measure against one year's level and says nothing of the season (a cold reader, the same day:
# "abnormally low" is not shown by it), so the line names its measure: the year stands in the opening sentence.
# Who writes the word: code (`hormuz_verdict_opened`, called by the output check once a draft has passed). The first
# form asked the model for it, with "No, measured against the level of 2022: ..." as the example in its instructions.
# In the paid check of that evening the model wrote that "No" under "Is traffic ... unusual?" in eight drafts of
# eight, against a message that asked for "Yes", and both passes ran out of tries; and it opened "How many tankers
# are getting through Hormuz, and how does that compare with 2022?" with the same "No, ..." twice of twice.
HORMUZ_NOT_NORMAL_BELOW, HORMUZ_NORMAL_FROM, HORMUZ_NORMAL_TO = 75.0, 90.0, 110.0
# Which questions: only those whose WHOLE text fits a short form (the tester's finding and its form, 1 Jan 2027). The
# first rule took any yes-or-no question with "normal" in it and a list of words that make it another question; of 59
# questions the tester put to it, 47 got a wrong word, written by code: the question turned round ("Are fewer tankers
# than usual passing Hormuz?" got No), another time ("Was traffic normal in January 2026?" got this week's count),
# another thing ("Is it normal for tankers to switch off AIS in Hormuz?"), a size or a way ("halfway back"). A list of
# what a question must not hold cannot be complete; a form it must fit can be short. is/are + the traffic (through
# Hormuz) + now + normal, or + unusual / disrupted / below normal; has/have + the traffic + returned to normal.
_HZ_WHAT = (r"(?:(?:the\s+)?(?:(?:oil\s+)?tankers?|ships?|shipping|vessels?|transits?|traffic|flow\s+of\s+(?:ships|tankers|vessels))"
            r"(?:\s+(?:traffic|transits?|movements?|numbers?))?)")
_HZ_WHERE = r"(?:\s+(?:through|in|at|across)\s+(?:the\s+)?(?:straits?\s+of\s+)?hormuz)"
_HZ_SUBJ = rf"(?:{_HZ_WHAT}{_HZ_WHERE}|(?:the\s+)?(?:straits?\s+of\s+)?hormuz(?:\s+{_HZ_WHAT})?)"
_HZ_NOW = r"(?:\s+(?:now|yet|today|again|currently|right\s+now|at\s+the\s+moment|these\s+days|this\s+week))?"
_HZ_NORMAL = r"(?:(?:back\s+(?:to|at)\s+)?(?:normal|usual|typical)(?:\s+levels?)?|(?:running|moving|flowing)\s+(?:as\s+)?(?:normal|normally|usual))"
_HZ_NOT_NORMAL = (r"(?:(?:abnormal|unusual|atypical|disrupted)(?:ly\s+low)?|(?:abnormally|unusually)\s+low|not\s+(?:normal|usual|typical)|"
                  r"(?:well\s+|far\s+|still\s+)?(?:below|under)\s+(?:the\s+|its\s+)?(?:normal|usual)(?:\s+levels?)?|"
                  r"(?:lower|less|lighter|quieter)\s+than\s+(?:normal|usual))")
_ASKS_PLAINLY = re.compile(
    rf"^\W*(?:so\s+)?(?:(?:is|are)\s+{_HZ_SUBJ}{_HZ_NOW}(?:\s+still)?\s+(?P<normal>{_HZ_NORMAL})|"
    rf"(?:has|have)\s+{_HZ_SUBJ}{_HZ_NOW}\s+(?P<returned>(?:returned|come\s+back|gone\s+back|got\s+back)\s+to\s+(?:normal|usual)(?:\s+levels?)?)|"
    rf"(?:is|are)\s+{_HZ_SUBJ}{_HZ_NOW}(?:\s+still)?\s+(?P<other>{_HZ_NOT_NORMAL})){_HZ_NOW}\W*$", re.I)
_ASKS_TANKERS = re.compile(r"\btankers?\b", re.I)
# a question that plainly asks for something else than yes or no: it starts with a word that asks how many or what,
# and no clause of it starts as a yes-or-no question does
_ASKS_OPEN = re.compile(r"^\W*(?:how|what|which|when|where|why|who|show|give|list|compare|plot|chart|describe|explain|summari[sz]e)\b", re.I)
_MAY_ASK_YES_OR_NO = re.compile(r"(?:^|[.:;,!?]\s+)\W*(?:(?:and|but|so|or)\s+)?(?:is|are|was|were|has|have|had|does|do|did|can|could|will|"
                                r"would|should|may|might)\b|\b(?:whether|if)\b", re.I)
# what the opening sentence says itself, against its own first word ("No, ... traffic is normal")
_SAYS_NORMAL = re.compile(r"\b(?:is|are|was|were|looks?|seems?|remains?|stays?)\s+(?:broadly\s+|roughly\s+|about\s+|back\s+to\s+)?"
                          r"(?:normal|usual|typical)\b|\b(?:has|have)\s+(?:now\s+|fully\s+|largely\s+)?(?:recovered|normali[sz]ed)\b|"
                          r"\bopen\s+and\s+busy\b", re.I)
_SAYS_NOT_NORMAL = re.compile(r"\b(?:not|never|far\s+from|below|under|short\s+of|nowhere\s+near)\b[^.;:]*\b(?:normal|usual|typical)\b|"
                              r"(?<!\bnot\s)\b(?:abnormal|unusual|disrupted)\b", re.I)
_NOT_NORMAL_WORD = re.compile(r"\b(?:abnormal|unusual|atypical|disrupted)\b", re.I)
_NORMAL_WORD = re.compile(r"\b(?:normal|usual|typical)\b", re.I)


def hormuz_asked(question: str | None) -> str | None:
    """"normal" or "not normal" where the whole question plainly asks yes or no whether traffic through Hormuz is
    that, now; None for every other question."""
    m = _ASKS_PLAINLY.match(" ".join((question or "").split()))
    return None if not m else "not normal" if m["other"] else "normal"


def hormuz_verdict_word(values: dict, question: str | None) -> tuple[str, str] | None:
    """("Yes" or "No", the figure that bears it) for a plain yes-or-no question about normal traffic, from the
    Hormuz reading's own values; None where the question is another, the reading has no UKMTO count, or the count
    lies where no word is forced."""
    question = question or ""
    asked = hormuz_asked(question)
    if asked is None:
        return None
    normal = asked == "normal"
    tankers = bool(_ASKS_TANKERS.search(question)) and "ukmto_tankers_pct_of_2022" in values
    pct = values.get("ukmto_tankers_pct_of_2022" if tankers else "ukmto_pct_of_2022")
    if pct is None:
        return None
    is_normal = True if HORMUZ_NORMAL_FROM <= pct <= HORMUZ_NORMAL_TO else False if pct < HORMUZ_NOT_NORMAL_BELOW else None
    if is_normal is None:
        return None
    return ("Yes" if is_normal == normal else "No",
            f"UKMTO's count of {'tankers' if tankers else 'all vessels'} is {pct:.1f}% of PortWatch's {HORMUZ_YEAR} level")


def hormuz_tanker_base(answer: DeskAnswer) -> str:
    """A percent needs its own base beside it. The Hormuz reading gives two percents of two levels: all vessels
    against PortWatch's 2022 average of all vessels, tankers against its 2022 average of TANKERS. A summary wrote
    "against PortWatch's 2022 average of 93.5 vessels a day ..., that is 33.1% for all vessels and 33.7% for tankers";
    a cold reader worked out 19.4 / 93.5 = 20.8% and called 33.7% an arithmetic error (1 Jan 2027). It is 19.4
    against 57.7, and the summary did not say 57.7. So: a summary that gives the tankers' percent gives the tankers'
    level. "" when nothing is owed; not judged where the two percents round alike."""
    for r in _hormuz_cited(answer):
        pct, level, every = (r.values.get(k) for k in ("ukmto_tankers_pct_of_2022", "portwatch_2022_tankers_a_day", "ukmto_pct_of_2022"))
        if pct is None or level is None or (every is not None and round(pct, 1) == round(every, 1)):
            continue
        summary = answer.summary or ""
        if quotes_value(summary, pct) and not quotes_value(summary, level):
            return (f"The summary gives UKMTO's tankers as {pct:.1f}% of the {HORMUZ_YEAR} level and not the level it is a percent of. "
                    f"That level is PortWatch's {HORMUZ_YEAR} average of TANKERS, {level:.1f} a day, not the {r.values['portwatch_2022_a_day']:.1f} "
                    f"of all vessels: give it beside the percent (\"... {pct:.1f}% of PortWatch's {HORMUZ_YEAR} tanker average of {level:.1f} a day\"), "
                    "or leave the tankers' percent out.")
    return ""


def hormuz_verdict_lead(word: str) -> str:
    """The words the one line starts with: the answer and what it is measured against."""
    return f"{word}, measured against the level of {HORMUZ_YEAR}"


def _hormuz_verdict_made(answer: DeskAnswer, question: str | None):
    """(the one cited Hormuz reading that holds UKMTO's week, or None; the word and its figure for the question, or None)"""
    cited = [r for r in _hormuz_cited(answer) if "ukmto_week" in r.values]
    if len(cited) != 1:
        return None, None
    return cited[0], hormuz_verdict_word(cited[0].values, question)


def hormuz_verdict(answer: DeskAnswer, question: str | None) -> str:
    """What the opening of an answer from the Hormuz reading gets wrong about yes or no, "" when nothing. Code writes
    the word itself (`hormuz_verdict_opened`), and the measure beside a bare Yes or No of the model's own, so nothing
    is owed by a summary that opens with the count or with the right word. Refused: a Yes or a No of the model's own
    that is not the one the count bears, and a "Not ..." that denies what the count shows; a first sentence that
    says the opposite of the word; a summary that answers a question about tankers without the tankers' percent;
    and a Yes or No under a question that asks how many or what. A rule about the whole answer and its question, so
    it is the output check's."""
    reading, made = _hormuz_verdict_made(answer, question)
    if reading is None:
        return ""
    summary = answer.summary or ""
    opens = _OPENS.match(summary)
    if made is None:
        if opens and opens[1].lower() != "not" and _ASKS_OPEN.match(question or "") and not _MAY_ASK_YES_OR_NO.search(question or ""):
            return (f"The question does not ask yes or no, and the summary opens with \"{opens[1]}\". Open with UKMTO's count of the "
                    "week and answer what was asked.")
        return ""
    word, figure = made
    lead = hormuz_verdict_lead(word)
    asks_normal = hormuz_asked(question) == "normal"
    opening = re.split(r"(?<=[.!?])\s+", _blank_dates(summary), maxsplit=1)[0]
    first = opens[1].lower() if opens else ""
    normal_now = (word == "Yes") == asks_normal
    wrong, began = False, opens[1] if opens else ""
    if first in ("yes", "no"):
        wrong = (first == "yes") != (word == "Yes")
    elif first == "not":
        # "Not ..." says what its own clause denies: "Not unusual against the 2022 level, but well below it" says
        # normal, and stood as the answer to "Is traffic ... unusual?" at a third of the level (the third paid check
        # of 1 Jan 2027); "Not normal by the level of 2022" says the other. With neither word it is a No to the
        # question as asked ("Not by the 2022 level: ...").
        began = re.split(r"[,.;:!?]", opening, maxsplit=1)[0].strip()
        says_normal = True if _NOT_NORMAL_WORD.search(began) else False if _NORMAL_WORD.search(began) else not asks_normal
        wrong = says_normal != normal_now
    if wrong:
        return "" if _OPENING_SOFT.search(re.split(r"[.;:!?]", opening, maxsplit=1)[0]) else \
            (f"The question asks whether traffic is {'normal' if asks_normal else 'unusual, that is NOT normal'}, and {figure}: the answer "
             f"to the question as asked is \"{word}\". The summary opens with \"{began}\". Open with UKMTO's count of the week and "
             f"no yes or no (code then writes \"{lead}: \" in front of it), or with \"{lead}: ...\" yourself.")
    against = None if first == "not" else (_SAYS_NOT_NORMAL if normal_now else _SAYS_NORMAL).search(opening)
    if against and not (not normal_now and _SAYS_NOT_NORMAL.search(opening)):
        return (f"The summary opens with \"{opens[1]}\" and then says {against.group(0)!r} in the same sentence; {figure}. "
                f"Say one thing: \"{lead}: ...\"." if opens else
                f"Code opens this answer with \"{lead}\" ({figure}), and your first sentence says {against.group(0)!r}. "
                "Open with UKMTO's count of the week and say what it shows.")
    # The answer rests on the tankers under a question about tankers: then the tankers' percent is in the summary (and
    # `hormuz_tanker_base` asks for its level). One "No" of six to "Is tanker traffic ... normal?" gave the all-vessel
    # percent alone (the paid checks of 1 Jan 2027).
    pct, level = reading.values.get("ukmto_tankers_pct_of_2022"), reading.values.get("portwatch_2022_tankers_a_day")
    if _ASKS_TANKERS.search(question or "") and pct is not None and level is not None and not quotes_value(summary, pct):
        return (f"The question is about tankers, and the \"{word}\" rests on UKMTO's count of tankers: {pct:.1f}% of PortWatch's "
                f"{HORMUZ_YEAR} tanker average of {level:.1f} a day. Give that percent and that level in the summary.")
    return ""


# what a clause of the model's own may not hold if code's words are to take its place: a figure, or a count's name
_VERDICT_HOLDS = re.compile(r"\d|\bUKMTO\b|\bPortWatch\b|\bAIS\b|\bIMF\b", re.I)
# first words that are no names: lowered when code's opening stands in front of them
_LEAD_LOWERS = {"The", "A", "An", "In", "Over", "During", "Traffic", "Tanker", "Tankers", "Transits", "Transit", "This", "That", "These",
                "By", "For", "At", "On", "Against", "Ship", "Ships", "Shipping", "Vessel", "Vessels", "Only", "Some", "About", "Roughly",
                "Corroborated", "Measured", "Last", "Through", "With", "Its", "It"}


def hormuz_verdict_opened(answer: DeskAnswer, question: str | None) -> str:
    """The summary with the answer's first words written by code: under a plain yes-or-no question about normal
    traffic through Hormuz, "No, measured against the level of 2022: " (or "Yes, ...") in front of what the model
    wrote. Whether a count is normal by a stated threshold is a judgement of code, like a sum or a rank; asked of
    the model, the word was the one of its instructions' example and not the one the question called for (the paid
    check of 1 Jan 2027: "Is traffic ... unusual?" was answered "No, ..." eight times of eight).
    A Yes or No of the model's own, which `hormuz_verdict` has judged: left as it is where its sentence names the
    year, or is softened; else code's words take the place of the bare word and of a clause that holds no figure and
    no count's name ("No, traffic is not back to normal: UKMTO corroborated ..." becomes "No, measured against the
    level of 2022: UKMTO corroborated ..."). Sending such a draft back for the year cost four tries in fourteen
    answers of the second paid check. The summary as it is where no word is made."""
    summary = answer.summary or ""
    _, made = _hormuz_verdict_made(answer, question)
    body = summary.lstrip()
    if made is None or not body:
        return summary
    lead = hormuz_verdict_lead(made[0])
    opens = _OPENS.match(body)
    if opens:
        blank = _blank_dates(body)
        stop = re.search(r"(?<=[.!?])\s+", blank)
        opening = blank[:stop.start()] if stop else blank
        # a softened opening is left alone unless its word is the one code would write: "Not quite normal: ..." was
        # not judged, and is not written over; "No, the strait is far from normal: ..." says what code says
        agrees = opens[1].lower() != "not" and (opens[1].lower() == "yes") == (made[0] == "Yes")
        if HORMUZ_YEAR in opening or (not agrees and _OPENING_SOFT.search(re.split(r"[.;:!?]", opening, maxsplit=1)[0])):
            return summary
        colon = re.search(r":\s+", opening)
        if colon and not _VERDICT_HOLDS.search(opening[:colon.start()]):
            cut = colon.end()                   # "No, traffic is not back to normal: UKMTO ..."
        elif stop and not _VERDICT_HOLDS.search(opening):
            cut = stop.end()                    # "No. UKMTO ...", "No, traffic is well below normal. UKMTO ..."
        else:                                   # "No, UKMTO corroborated only 175 transits ...": the word alone
            cut = opens.end() + len(re.match(r"[,.:;!]?\s*", body[opens.end():]).group(0))
        if not body[cut:].strip():
            return summary
        body = body[cut:]
    measure = lead.split(", ", 1)[1]
    if body.lower().startswith(measure):        # "Measured against the level of 2022, UKMTO ...": not said twice
        return f"{made[0]}, {body[0].lower()}{body[1:]}"
    first = re.match(r"[A-Za-z]+", body)
    if first and first.group(0) in _LEAD_LOWERS:
        body = body[0].lower() + body[1:]
    return f"{lead}: {body}"


def _moved_pct(x: float) -> str:
    return "did not change" if round(x, 2) == 0 else f"{'rose' if x > 0 else 'fell'} by {abs(x):.2f}%"


def _moved_count(x: float) -> str:
    return "no change" if x == 0 else f"{'a rise' if x > 0 else 'a fall'} of {abs(x):,.0f}"


def rest_owed(answer: DeskAnswer) -> str:
    """What the summary of an answer that cites a part against the rest still owes, "" when nothing: how the rest
    moved, one of the rest's own figures in a sentence that calls it the rest. The adviser's question 089 set the
    Permian against the US total, which includes the Permian, and said in a caveat that the rest "was not computed":
    here it is computed, so it is said. A rule about the whole answer, so it is the output check's."""
    summary = _blank_dates(answer.summary or "")
    for r in answer.readings:
        made = _part_rest_owners(r) if r.key.startswith("part_of_total:") else None
        if made is None:
            continue
        owners, line, _ = made
        v = r.values
        figures = [v[k] for k in ("rest_change_pct", "rest_change", "rest", "rest_before") if k in v and (v[k] != 0 or k == "rest")]
        flat = v.get("rest_change") == 0
        for sentence in re.split(r"(?<=[.!?;])\s+", summary):
            if owners["rest"].search(sentence) and (any(quotes_value(sentence, x) for x in figures)
                                                    or (flat and re.search(r"\b(?:unchanged|flat|did\s+not\s+change|no\s+change)\b", sentence, re.I))):
                break
        else:
            moved = ("did not change" if flat else
                     f"{'rose' if v['rest_change'] > 0 else 'fell'} by {abs(v['rest_change']):,.0f} ({abs(v['rest_change_pct']):.2f}%)")
            return (f"Say in the summary how the rest moved: the total less {line} was {v['rest']:,.0f} and {moved} over the same "
                    f"two reports, against {line}'s {abs(v['part_change_pct']):.2f}%. Call it the rest; the total includes {line}.")
    return ""


# ---- a record's two counts ---------------------------------------------------------------------------------------
# A record scores a stretch on the episodes that have the whole stretch after them (episode_count) and says how many
# of those do not overlap one another (separate_count). Both are counts of episodes, and where they differ a
# sentence that gives the second alone reads as the first: "the three-month sample is 14 non-overlapping episodes"
# beside a summary's "69% of 16 episodes" was read as a disagreement (the adviser's answer review, question 038,
# 27 Dec 2026). The count of those apart is said with the count scored, in one sentence.
_EPISODES = re.compile(r"(?<![\d.,])(\d+)(?:\s+[a-z-]+){0,3}?\s+episodes?\b", re.I)


def _record_count_problems(answer: DeskAnswer, text: str) -> list[str]:
    apart, scored_counts = set(), set()
    for r in answer.readings:
        if r.key.split(":", 1)[0] != "record":
            continue
        for k, v in r.values.items():
            if k == "episode_count" or k.endswith(".episode_count"):
                scored_counts.add(int(v))
        for k, v in r.values.items():
            scored = r.values.get(k[:-len("separate_count")] + "episode_count") if k.endswith(".separate_count") else None
            if scored is not None and int(v) != int(scored):
                apart.add((int(v), int(scored)))
    out = []
    for some, scored in sorted(apart):
        if some in scored_counts:     # the same number is a count scored of another stretch: it cannot be told apart
            continue
        for sentence in re.split(r"(?<=[.;!?])\s+", text):
            if any(int(m[1]) == some for m in _EPISODES.finditer(sentence)) \
                    and not re.search(rf"(?<![\d.,]){scored}(?![\d]|[.,]\d|\s*(?:%|percent))", sentence):
                # the form is given, because the count's own noun must follow each number (the rule above this one's
                # send-back refused "16 episodes, of which 14 do not overlap": the reviewer, 27 Dec 2026)
                out.append(f"{some} episodes ({some} is how many of the {scored} episodes scored over that stretch do not "
                           f"overlap: give the {scored} alone, or both in one sentence with the noun after each, as in "
                           f"'of the {scored} episodes scored, {some} episodes do not overlap')")
    return out


# ---- a rule on a percentile of the season, beside the level it ranks (the tester's M1, 28 Dec 2026) -------------------
# Since the server's refinery_strong and refinery_weak read utilisation against the same week of the ten prior years
# (refinery_util_pctl), a reading can hold the level (refinery_util: 98.2 percent of capacity) and the rules' lines (90
# and 10, percentiles of the season) side by side. The number check passed "utilisation is 95.7%, above the server's
# line of 90", "above the 90% threshold", "the 10% weak line" and "at the 95.7 percentile of its season": each puts
# the level and a percentile's line on one scale, the muddle the scorecard's own line was changed to stop. So, in a
# sentence about that measure: a rule's line is not written as a percent, and beside the level it is said with the
# percentile's words; and the level is never called a percentile. Only while a reading holds the percentile measure:
# a server whose rule reads the level has no such muddle to make.
SEASON_LINES: dict[str, dict] = {
    "refinery_util_pctl": {"level": "refinery_util", "series": ("PET.WPULEUS3.W",), "signals": ("refinery_strong", "refinery_weak"),
                           "about": re.compile(r"\brefin|\butili[sz]ation\b|\bruns\b|\bcapacity\b|\bplants?\b", re.I),
                           "level_words": "refinery utilisation in percent of capacity",
                           "rank_words": "a percentile of the same week in the ten prior years"},
}
# the percentile's own words: "season" or "for the week" alone also stand beside a level ("for the week was 95.7%",
# "in this season"; the tester's L1 of 29 Dec 2026), so they do not say that a line is a percentile
_SEASON_WORDS = re.compile(r"percentile|same week|prior years|earlier years", re.I)
_PERCENT_AFTER = re.compile(r"\s*(?:%|per[ -]?cent\b)", re.I)
_LENGTH_OF_TIME = re.compile(r"(?:-(?:year|yr|week|month|day)|\s+(?:(?:prior|previous|earlier|past|last|full|whole)\s+)?(?:years|weeks|months|days))\b", re.I)
# A length of time after a line's number: the singular after a hyphen ("10-year"), the plural after a space ("10
# years", "10 prior years"). Not "above the line of 10 last week", where the time is the sentence's own, and never
# right after "line of", "threshold of" (the tester's early look, 2 Jan 2027: my first form read "last week" and
# "days after the storm" as lengths and passed five false sentences the released code refuses).
_LINE_OF = re.compile(r"\b(?:lines?|thresholds?|limits?|cut-?offs?)\s+(?:of|at)\s+$", re.I)
_PERCENTILE_AFTER = re.compile(r"(?:st|nd|rd|th)?\s*(?:[a-z-]+\s+)?percentile\b", re.I)   # "95.7 seasonal percentile" too


# A line's number belongs to the refinery rule only when nothing of another measure stands between it and the measure's
# own words or its level: fund positioning's lines are also 90 and 10, and the scripted model writes every value by its
# key ("lines 10.00", "metric.refinery_util 98.20"). Released on 29 Dec 2026 without this, the rule refused those on the
# first lake after the server's change (the builder's free checks of that day; the release gate had run before it).
_OTHER_MEASURE = re.compile(r"\b(?:funds?|positioning|positions?|managed|money|speculat\w*|specs|cracks?|stocks?|inventor\w*|"
                            r"cushing|curves?|backwardation|contango|spreads?|brent|wti|gasoline|distillates?|diesel|gas|"
                            r"freight|tankers?|prices?|z-scores?)\b|\b[a-z][a-z0-9]*(?:[._][a-z][a-z0-9]*)+\b", re.I)
# a value's key: letters joined by "." or "_" ("metric.cushing_z", "groups_tight"), never a decimal ("1.2"; the tester, 29 Dec)
_KEY_SHAPED = re.compile(r"^[a-z][a-z0-9]*(?:[._][a-z][a-z0-9]*)+$", re.I)


def _anchored(sentence: str, start: int, end: int, anchors: list[tuple[int, int]], own: tuple[str, ...] = ()) -> bool:
    """Is the number at sentence[start:end] tied to one of the anchors (the measure's words, its level), with no word
    of another measure and no value's key between them? `own`: the measure's own names (its signals, its key), which
    are the measure's words, not another's ("above refinery_strong's line of 90"; the tester, 29 Dec 2026)."""
    for a, b in anchors:
        between = sentence[b:start] if b <= start else sentence[end:a] if a >= end else ""
        for name in own:
            between = re.sub(re.escape(name), " ", between, flags=re.I)
        if (b <= start or a >= end) and not _OTHER_MEASURE.search(between):
            return True
    return False


def _by_its_key(sentence: str, start: int, keys: set[str]) -> bool:
    """Is the number at `start` written right after a value's key ("lines 10.00", "metric.cushing_z -0.30")? Such a
    number is that value, not a rule's line."""
    m = re.search(r"([\w.]+)\s*[:=]?\s*[-\u2212]?$", sentence[:start])
    return bool(m) and (m[1] in keys or bool(_KEY_SHAPED.match(m[1].strip("."))))


def _of_key(values: dict, name: str) -> set[float]:
    return {float(v) for k, v in values.items() if (k == name or k.endswith("." + name)) and v is not None}


def _season_line_problems(answer: DeskAnswer, text: str) -> list[str]:
    out: list[str] = []
    for measure, spec in SEASON_LINES.items():
        ranks = set().union(*(_of_key(r.values, measure) for r in answer.readings)) if answer.readings else set()
        if not ranks:
            continue
        lines = {float(r.values[f"{s}.threshold"]) for r in answer.readings for s in spec["signals"]
                 if r.values.get(f"{s}.threshold") is not None}
        levels = set().union(*(_of_key(r.values, spec["level"]) for r in answer.readings))
        levels |= {f.latest_value for f in answer.facts if f.series_id in spec["series"] and f.latest_value is not None}
        keys = {k for r in answer.readings for k in r.values}
        for sentence in re.split(r"(?<=[.!?;])\s+", _blank_dates(text)):
            if not spec["about"].search(sentence):
                continue
            level_at = [(s, e) for tok, s, e, *_ in _numbers(sentence) if any(_rounds_to(v, *_parse(tok)) for v in levels)]
            beside_level = bool(level_at)
            anchors = level_at + [(m.start(), m.end()) for m in spec["about"].finditer(sentence)]
            for tok, start, end, _whole, _glued in _numbers(sentence):
                n, dp = _parse(tok)
                after = sentence[end:]
                other = any(_rounds_to(v, n, dp) for v in levels | ranks)
                # "utilisation at 97.3 percent, the top of its 10-year range": a length of time, not the rule's line
                # of 10 (sent back in the release gate of 2 Jan 2027; idea 576)
                if any(_quotes(v, n, dp) for v in lines) and not other and not _by_its_key(sentence, start, keys) \
                        and not (_LENGTH_OF_TIME.match(after) and not _LINE_OF.search(sentence[:start])) \
                        and _anchored(sentence, start, end, anchors, (*spec["signals"], measure, spec["level"])):
                    if _PERCENT_AFTER.match(after):
                        out.append(f"{tok} is the line of a rule on {spec['rank_words']}, not a percent: write it as that "
                                   f"percentile (\"above the server's line of {tok}, {spec['rank_words']}\")")
                    elif beside_level and not _SEASON_WORDS.search(sentence):
                        out.append(f"{tok} is the line of a rule on {spec['rank_words']}, and this sentence sets it beside "
                                   f"{spec['level_words']} without saying so: say that the line is {spec['rank_words']}")
                elif not any(_rounds_to(v, n, dp) for v in ranks) and any(_rounds_to(v, n, dp) for v in levels) \
                        and _PERCENTILE_AFTER.match(after):
                    out.append(f"{tok} is {spec['level_words']}, not a percentile; the percentile of the season is "
                               + " or ".join(f"{v:g}" for v in sorted(ranks)))
    return list(dict.fromkeys(out))


# ---- a comparison between two quoted figures (idea 500; the adviser's answer review, 28 Dec 2026) -------------------
# Each figure passed and the claim between them did not: 071 "shorts were cut by 7,467 contracts and longs were added
# by 9,888 contracts, so the short cover did more of the work" (it did less); 094 "25.23 million barrels lower than 13
# weeks and 52 weeks ago", where 25.23 is the larger of the two changes and is true of one span only.
# (1) Two changes of facts quoted in one sentence, and a word that says one is the larger ("more", "most", "the
# bulk", "larger", ...) in a clause that names one side only by the words its name has and the other's has not: that
# side's change must be the larger. A clause that names both sides, or says "less", is not judged.
# (2) A reading's value named "..._larger..." is the larger of two changes: quoted beside two spans joined by "and",
# it is said of each span; the sentence must say it is the larger, or name one span ("or", "at least").
# Only words that claim one change is the larger in SIZE. The release gate of 29 Dec 2026 (2772830, blocked at 10
# retries) sent back "The most unusual moves over the week were ..." (unusual, by z-score, not by size) and "The largest
# weekly moves against each series' own two-year history ..." beside a change in contracts: a bare "most" or "largest"
# is about something else as often as not, and changes in other units are not compared at all.
_COMPARATIVE = re.compile(r"\b(?:the bulk|most of|more of|majority of|did (?:more|most)|"
                          r"(?:moved|rose|fell|added|cut|dropped|grew|changed|counted|weighed) (?:more|most)|"
                          r"(?:the )?(?:larger|largest|bigger|biggest|greater|greatest) (?:move|change|rise|fall|share|part|drop|gain|"
                          r"increase|decrease|swing|shift)s?|outweigh\w*|dominat\w*)\b", re.I)
_LESSER = re.compile(r"\b(?:less|least|fewer|smaller|smallest)\b", re.I)
_CLAUSE_EDGE = re.compile(r"[,;:()]|\b(?:so|while|but|whereas|than|and)\b", re.I)
_TWO_SPANS = re.compile(r"\b\d+[- ]?(?:weeks?|months?|days?|years?)\b[^.;]{0,40}?\band\b[^.;]{0,20}?\b\d+[- ]?(?:weeks?|months?|days?|years?)\b", re.I)
_ONE_OF_TWO = re.compile(r"\b(?:larger|largest|bigger|greater|at least|either|whichever)\b|\bor\b", re.I)


def _stems(text: str) -> set[str]:
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z]+", text.lower())}


def _comparison_problems(answer: DeskAnswer, text: str) -> list[str]:
    out: list[str] = []
    changes = [f for f in answer.facts if f.change_abs]
    larger = [(k, v) for r in answer.readings for k, v in r.values.items() if "_larger" in k and v]
    for sentence in re.split(r"(?<=[.!?;])\s+", _blank_dates(text)):
        toks = [_parse(tok) for tok, *_ in _numbers(sentence)]
        for k, v in larger:
            spans = _TWO_SPANS.search(sentence)
            if spans and any(_rounds_to(abs(v), n, dp) for n, dp in toks) and not _ONE_OF_TWO.search(sentence):
                out.append(f"{abs(v):g} is the larger of two changes, not the change over each of {spans.group(0)!r}: say that "
                           f"it is the larger of them (\"the larger of its changes over {spans.group(0)}\")")
        if len(changes) < 2 or not _COMPARATIVE.search(sentence):
            continue
        quoted = [f for f in changes if any(_rounds_to(abs(f.change_abs), n, dp) for n, dp in toks)]
        for i, a in enumerate(quoted):
            for b in quoted[i + 1:]:
                if unit_key(a.units or "") != unit_key(b.units or ""):
                    continue     # dollars against contracts: no size between them
                own = {id(a): _stems(a.name) - _stems(b.name), id(b): _stems(b.name) - _stems(a.name)}
                if not own[id(a)] or not own[id(b)]:
                    continue
                for m in _COMPARATIVE.finditer(sentence):
                    lo = max((e.end() for e in _CLAUSE_EDGE.finditer(sentence, 0, m.start())), default=0)
                    hi = next((e.start() for e in _CLAUSE_EDGE.finditer(sentence, m.end())), len(sentence))
                    clause = sentence[lo:hi]
                    words = _stems(clause)
                    named = [f for f in (a, b) if own[id(f)] & words]
                    if len(named) != 1 or _LESSER.search(clause):
                        continue
                    big, small = named[0], (b if named[0] is a else a)
                    if abs(big.change_abs) < abs(small.change_abs):
                        out.append(f"the sentence says {' '.join(sorted(own[id(big)]))} moved more ({clause.strip()!r}), but its "
                                   f"change ({abs(big.change_abs):,g}) is smaller than that of "
                                   f"{' '.join(sorted(own[id(small)]))} ({abs(small.change_abs):,g})")
    return list(dict.fromkeys(out))


# ---- "the data has no X", and what the answer did not fetch (idea 501; the adviser's answer review, 28 Dec 2026) -----
# 084 "the data has no series weighted to oil-heated homes", with no search in the run (WEATHER.HDD.OIL.* exists and a
# search for "heating oil degree days" finds it); 062 "I did not pull the forward curve", one call away. A claim that
# something is missing is sent back when the run made no search; a sentence about what the answer did not fetch is
# sent back always (agent._grounded).
# A claim that a SERIES is missing: the 084 form. "Are not in the data" and "the data holds no ..." also repeat what a
# reading itself says it could not check (a condition with no value), where a search would find nothing new: the
# release gate of 29 Dec 2026 sent two such true sentences back.
_NO_DATA = re.compile(r"\b(?:(?:has|have|holds|contains) no (?:[\w-]+ ){0,4}series\b|there (?:is|are) no (?:[\w-]+ ){0,4}series\b|"
                      r"no (?:data )?series (?:for|on|of|weighted|that|covering|about|with)\b)", re.I)
_DID_NOT_FETCH = re.compile(r"\bI (?:did not|didn't|have not|haven't) (?:pull|fetch|retrieve|check|look|request|query|call|get)\w*\b", re.I)


# A sentence about what is not published YET is a true statement of the calendar, not a claim about the lake (the
# tester's L1 of 29 Dec 2026: "There is no data for 2027 yet", "No data for the week of 2026-12-25 has been published").
_NOT_YET = re.compile(r"\byet\b|\bpublish\w*|\breleased?\b", re.I)


# ---- a question of what kind of move this is (idea 502; the adviser's answer review, questions 051 to 055) ----------
# The instructions send such a question to get_signals first; none of five live answers called it, and 051 ("Is oil
# rising with volatility?") could not answer what `oil_and_volatility_up` reads. Read from the QUESTION, as the page's
# group "What kind of move this is" words it; a question about one series' level or history is not one of them.
_KIND_OF_MOVE = re.compile(r"\b(?:about supply or (?:about )?demand|supply or demand|squeeze or (?:a )?glut|kind of move|"
                           r"moving together or apart|(?:rising|falling|moving) with volatility|"
                           r"moving with stocks (?:drawing|building)|about money)\b", re.I)


def kind_of_move(asked: str | None) -> bool:
    return bool(asked and _KIND_OF_MOVE.search(asked))


# ---- the strategic reserve named, and a value quoted, in a summary (agent.grounded; readings.crude_with_reserve) --
RESERVE_NAMED = re.compile(r"\breserve\b|\bSPR\b", re.I)


def quotes_value(text: str, value: float) -> bool:
    """Does the text write this value, or the same in millions where it is given in thousands (9,615 thousand
    barrels as "9.6 million" or "9.62 million")? By number alone: the unit and the direction are other checks'."""
    for tok, *_ in _numbers(_blank_dates(text or "")):
        try:
            n, dp = _parse(tok)
        except ValueError:
            continue
        if _quotes(value, n, dp) or (abs(value) >= 1000 and dp >= 1 and _rounds_to(value / 1000, n, dp)):
            return True
    return False


# ---- a correlation of levels said as one of daily moves (the adviser's review, question 055; idea 478) -------------
# The server's correlation and rolling correlation are of the series' levels. A sentence that speaks of a correlation
# and of daily moves, changes or returns says another measure, unless it says levels too ("of the levels, not of the
# daily changes"). Only in an answer that cites such a reading.
_CORR_WORD = re.compile(r"\bcorrelat\w*", re.I)
_MOVES_WORD = re.compile(r"\b(?:(?:daily|day[- ]to[- ]day|weekly|week[- ]to[- ]week)\s+(?:price\s+)?(?:moves?|movements?|changes?|returns?|swings?)"
                         r"|returns)\b", re.I)
_LEVEL_WORD = re.compile(r"\blevels?\b", re.I)


def _correlation_problems(answer: DeskAnswer, text: str) -> list[str]:
    if not any(r.key.split(":", 1)[0] in ("correlation", "rolling_correlation") for r in answer.readings):
        return []
    for sentence in re.split(r"(?<=[.!?;])\s+", text or ""):
        if _CORR_WORD.search(sentence) and _MOVES_WORD.search(sentence) and not _LEVEL_WORD.search(sentence):
            return [f"the correlation in this reading is of the price LEVELS over the window, not of daily moves or returns "
                    f"('{_MOVES_WORD.search(sentence).group(0)}'): say \"the correlation of the two price levels\", or leave the "
                    "sentence out"]
    return []


# ---- the arbitrage reading gives no verdict, and says its limit first (question 064; readings.ARB_LIMIT) -----------
# A verdict: the arbitrage "is open", "is not open", "is closed", "would open", "stays shut", "an open arb". Not when
# the verdict's words stand inside a "whether" (or, after a verb of telling, an "if") that the sentence says it cannot
# answer: "cannot say whether the arbitrage is open", "not a verdict on whether the arbitrage would open" (2 first
# drafts of 3 in the paid check of 30 Dec 2026 on f3badda, which asked for a verb of telling and sent them back),
# "whether the arbitrage is open cannot be told from this data"; nor in a question quoted back ("you asked whether
# the arbitrage is open"). The denial stands BEFORE the "whether" in its own clause, the "whether" before the
# verdict's last word, and no clause edge between any two of them. A "cannot" or a "whether" somewhere else lifts
# nothing (the tester's three, 30 Dec 2026: "The arbitrage is open, though the reading cannot see freight.", "The
# arbitrage is open, whether or not freight agrees.", "I cannot stress this enough: the arbitrage is closed at a
# score of -0.59."), and "no matter whether" denies nothing.
_ARB_VERDICT = re.compile(r"\barb(?:itrage)?s?\b[^.;:!?]{0,60}?\b(?:is|are|was|looks?|appears?|remains?|stays?|would|will|could|does)\b"
                          r"[^.;:!?]{0,30}?\b(?:open|opens|opened|closed|closes|shut)\b|\b(?:an?|the)\s+(?:wide[- ])?open\s+arb(?:itrage)?\b", re.I)
# Where a clause of an arbitrage sentence ends. A name of its own: the comparison rule above has _CLAUSE_EDGE, with
# other words, and a second module-level _CLAUSE_EDGE here replaced it for that rule too (267ee29, never released).
_ARB_EDGE = re.compile(r"[,;:]|\b(?:but|while|whereas|although|though|yet|despite|even)\b", re.I)
_TELL = r"(?:say|tell|know|judge|determine|show|establish|settle|decide|conclude|confirm)"
_UNABLE = r"(?:cannot|can't|can not|unable to|no way to|not possible to|impossible to|could not|couldn't)"
_WHETHER = re.compile(r"\bwhether\b", re.I)
_DENIES = re.compile(r"(?:\b(?:not|no|cannot|nothing|never|unable|impossible|without|neither|nor)\b|n't\b)(?!\s+matter\b)"
                     r"|\b(?:asked|asks?|asking|question)\b", re.I)
_CANNOT_TELL_IF = re.compile(rf"\b(?:{_UNABLE}|(?:does|do|did)(?:\s+not|n't))\s+(?:\w+\s+){{0,3}}?{_TELL}\s+(?:\w+\s+){{0,3}}?if\b", re.I)
_CANNOT_BE_TOLD = re.compile(r"\b(?:cannot|can't|can not|not possible to|impossible to)\s+(?:be\s+)?"
                             r"(?:said|told|known|judged|determined|settled|decided|say|tell|know|judge|determine)\b", re.I)
# The opening of an answer that is the arbitrage reading alone: what the reading cannot say, in one of its forms
_ARB_LIMIT_SAID = re.compile(rf"\b{_UNABLE}\s+(?:\w+\s+){{0,3}}?{_TELL}\b|\b(?:no|not\s+an?|without\s+an?)\s+verdict\b", re.I)


def _not_told(sentence: str, verdict: re.Match) -> bool:
    """Do the verdict's words stand inside what the sentence says it cannot tell (or inside a question quoted back)?"""
    upto = sentence[:verdict.end()]
    for m in _WHETHER.finditer(upto):
        if _ARB_EDGE.search(upto[m.end():]):
            continue
        before = _ARB_EDGE.split(upto[:m.start()])[-1]
        if _DENIES.search(before) or _CANNOT_BE_TOLD.search(sentence[verdict.end():]):
            return True
    return any(not _ARB_EDGE.search(upto[m.end():]) for m in _CANNOT_TELL_IF.finditer(upto))


def _says_limit(sentence: str) -> bool:
    return bool(_ARB_LIMIT_SAID.search(sentence)
                or any(_DENIES.search(_ARB_EDGE.split(sentence[:m.start()])[-1]) for m in _WHETHER.finditer(sentence)))


def _arbitrage_problems(answer: DeskAnswer, text: str) -> list[str]:
    arbs = [r for r in answer.readings if r.key.startswith(("arb:us_crude_to_europe", "scenario:arb:"))]
    if not arbs:
        return []
    out = []
    for sentence in re.split(r"(?<=[.!?;])\s+", text or ""):
        m = _ARB_VERDICT.search(sentence)
        if m and not _not_told(sentence, m):
            out.append(f"the arbitrage reading cannot say whether the arbitrage is open or closed ('{m.group(0)[:60]}'): it holds no "
                       "route freight rate, port costs or physical differentials. Give no verdict: say which way each price sign "
                       "points")
            break
    return out


# Each of the three price signs points its own way (readings.arb_signs): a wide spread for US crude exports, dear
# freight against, a backwardated curve against. A clause that names a sign and says the other way is refused. A
# clause that names none is held for the sign named last before it in the sentence ("the freight proxy, at the 94.4
# percentile, supports the trade"), or, with "all" or "each", for every sign named before it, and with "both" for
# the two named last (a true first draft of the paid check of 30 Dec 2026 on f823472 was sent back: the spread "pays
# for US exports, while the freight proxy ... and the Brent curve is in backwardation, both of which work against
# them"); unless it has
# a subject of its own that is not a sign (the score, the indicator, the balance). A clause that says both ways is
# not judged. Clauses part at a comma, a semicolon, a colon and at "but", "while", "whereas", "although", "though",
# "yet", "despite", "even".
_ARB_PARTS = {"spread": re.compile(r"\bspreads?\b|\bbrent[- ](?:minus[- ])?wti\b", re.I),
              "freight": re.compile(r"\bfreight\b", re.I),
              "curve": re.compile(r"\bcurve\b|\bbackwardat\w+|\bcontango\b", re.I)}
_ARB_FOR = re.compile(r"\b(?:favou?rs?|favou?ring|supports?|supporting|in favou?r of|(?:points?|pointing|leans?|leaning|tilts?|tilting)\s+"
                      r"(?:for|towards|in favou?r)|helps?|helping)\b", re.I)
_ARB_AGAINST = re.compile(r"\b(?:against|weighs?\s+on|weighing\s+on|hurts?|hurting|penalis\w+|penaliz\w+)\b", re.I)
_ARB_ALL = re.compile(r"\b(?:both|all|each)\b", re.I)
_ARB_BOTH = re.compile(r"\bboth\b", re.I)
_ARB_OTHER_SUBJECT = re.compile(r"\b(?:scores?|indicators?|signals?|signs|balance|overall|net|composite|reading|together|result)\b", re.I)


def _arbitrage_sign_problems(answer: DeskAnswer, text: str) -> list[str]:
    arb = next((r for r in answer.readings if r.key == "arb:us_crude_to_europe"), None)
    v = arb.values if arb else {}
    if not all(k in v for k in ("spread_percentile", "freight_percentile", "curve_M12_minus_M1")):
        return []
    from .readings import arb_signs
    signs = arb_signs(v["spread_percentile"], v["freight_percentile"], v["curve_M12_minus_M1"])
    words = {"spread": "the Brent-WTI spread", "freight": "the freight proxy", "curve": "the Brent curve"}
    for sentence in re.split(r"(?<=[.!?])\s+", text or ""):
        seen: list[str] = []
        for clause in _ARB_EDGE.split(sentence):
            here = [p for p, pat in _ARB_PARTS.items() if pat.search(clause)]
            said_for, said_against = bool(_ARB_FOR.search(clause)), bool(_ARB_AGAINST.search(clause))
            judged = here or ((seen[-2:] if _ARB_BOTH.search(clause) else seen) if _ARB_ALL.search(clause)
                              else [] if _ARB_OTHER_SUBJECT.search(clause) else seen[-1:])
            if said_for != said_against:
                way = 1 if said_for else -1
                wrong = [p for p in judged if signs[p] and signs[p] != way]
                if wrong:
                    return [f"{words[wrong[0]]} points {'for' if signs[wrong[0]] > 0 else 'against'} US crude exports in this reading "
                            f"(a wide spread is for them, dear freight and a backwardated curve against), and the sentence says "
                            f"{'for' if way > 0 else 'against'}: say which way each sign points, as the reading's text does"]
            seen += [p for p in here if p not in seen]
    return []


def arbitrage_limit_first(answer: DeskAnswer) -> bool:
    """Does an answer that is the crude arbitrage reading and nothing else open with what the reading cannot say?
    True for any other answer. A rule about the whole answer, so it is the output check's (agent.grounded), not a
    sentence's."""
    only = (len(answer.readings) == 1 and not answer.facts and not answer.spreads
            and answer.readings[0].key.startswith("arb:us_crude_to_europe"))
    if not only:
        return True
    first = re.split(r"(?<=[.!?])\s+", (answer.summary or "").strip(), maxsplit=1)[0]
    return _says_limit(first)


# ---- a direction given to a change of nought (question 081; idea 437) ----------------------------------------------
# "A fall of 0.00 (revised down by 0.00)": a revision that rounds to nought at the decimals shown, with the direction
# of a figure too small to show. The reading's own text says "unchanged".
# Also a sign on it: "a change of -0.00" (a paid check of the branch, 30 Dec 2026).
_ZERO_WITH_A_WAY = re.compile(r"\b(?:rise|fall|rose|fell|up|down|increase|decrease|gain|drop|higher|lower|raised|cut)\b"
                              r"(?:\s+(?:of|by))?\s+[+-]?0(?:\.0+)?(?![\d.,]*\d)|(?<![\w.])[+\-\u2212]0(?:\.0+)?(?![\d.,]*\d)", re.I)


def _zero_change_problems(text: str) -> list[str]:
    m = _ZERO_WITH_A_WAY.search(_blank_dates(text or ""))
    return [f"'{m.group(0)}' gives a direction to a change of nought: say it is unchanged (to the decimals shown), without the "
            "figure"] if m else []


def missing_data_claims(text: str) -> list[str]:
    out = []
    for sentence in re.split(r"(?<=[.!?;])\s+", text or ""):
        if not _NOT_YET.search(sentence):
            out += [m.group(0) for m in _NO_DATA.finditer(sentence)]
    return out


def did_not_fetch_claims(text: str) -> list[str]:
    return [m.group(0) for m in _DID_NOT_FETCH.finditer(text or "")]


def _gap_words(answer: DeskAnswer) -> tuple[set[str], set[str], float] | None:
    """(the words that say the gap's change is a rise, those that say it is a fall, the change) for the one
    curve_move reading of an answer. The gap is first minus twelfth: in backwardation a wider gap is a rise, in
    contango (a negative gap) a wider gap is a fall. None when the curve changed sides or the gap did not move."""
    moved = [r for r in answer.readings if r.key.startswith("curve_move:")]
    if len(moved) != 1:
        return None
    gap, before, change = (moved[0].values.get(k) for k in ("gap", "gap_before", "gap_change"))
    if gap is None or before is None or change is None or gap * before <= 0 or round(change, 2) == 0:
        return None
    wider, narrower = {"widened", "widening", "wider"}, {"narrowed", "narrowing", "narrower"}
    return (wider, narrower, change) if gap > 0 else (narrower, wider, change)


# "A minus B" written the wrong way round. A gap has a first thing and a second, and its figure is the first minus
# the second. A sentence that writes "second minus first" and gives the figure with the SAME sign states the opposite
# of the data: "M1 minus M12 at -17.32" where M12 minus M1 is -17.32. Written with the other sign it is true ("M1
# minus M12 is 17.32") and passes. The figure judged is the first one written after the phrase, in its sentence. A
# gap in percent and a change of a gap are other rules' business and are not read here.
_MINUS_PHRASE = re.compile(r"((?:[A-Za-z][\w'-]*[ \t]+){0,4}[A-Za-z][\w'-]*)[ \t]+minus[ \t]+((?:[A-Za-z][\w'-]*[ \t]+){0,4}[A-Za-z][\w'-]*)", re.I)
_SIGNED_NUMBER = re.compile(r"(?<![\w.,])(?P<sign>[-\u2212\u2013+]?)[ \t]?\$?(?P<num>\d[\d,]*(?:\.\d+)?)")


def _gaps(answer: DeskAnswer) -> list[tuple[float, set[str], set[str], str]]:
    """(the figure, the words of the first thing, the words of the second, the gap in words) for every figure that
    is one thing minus another: a spread, a reading's value named a_minus_b, a server metric that is a gap."""
    out = []
    for s in answer.spreads:
        a, b = _words(s.name_a), _words(s.name_b)
        if s.spread:
            out.append((s.spread, a - b, b - a, f"{s.series_a} minus {s.series_b}"))
    for r in answer.readings:
        for k, v in r.values.items():
            if not v or "change" in k or k.endswith("_pct"):
                continue
            if k in SERVER_GAPS:
                first, second = SERVER_GAPS[k]
            elif "_minus_" in k:
                first, second = k.split("_minus_", 1)
            else:
                continue
            a, b = _side_words(first), _side_words(second)
            out.append((v, a - b, b - a, f"{first} minus {second}".replace("_", " ")))
    return [g for g in out if g[1] and g[2]]


def _minus_order_problems(answer: DeskAnswer, text: str) -> list[str]:
    """Sentences that write a gap as "second minus first" with the figure of "first minus second"."""
    gaps = _gaps(answer)
    problems: list[str] = []
    if not gaps or "minus" not in text.lower():
        return problems
    for sentence in re.split(r"(?<=[.!?;:])\s+", _DELIVERY_MONTH.sub(lambda m: " " * len(m.group()), _blank_dates(text))):
        for m in _MINUS_PHRASE.finditer(sentence):
            figure = _SIGNED_NUMBER.search(sentence, m.end())
            if figure is None:
                continue
            written, decimals = _parse(figure.group("num"))
            if figure.group("sign") in ("-", "\u2212", "\u2013"):
                written = -written
            before, after = _words(m.group(1)), _words(m.group(2))
            for value, first, second, name in gaps:
                if (before & second and after & first and not before & first and not after & second
                        and _rounds_to(value, written, decimals) and (written > 0) == (value > 0)):
                    problems.append(f"the summary writes {' '.join(m.group(0).split()[-5:])!r} with the figure {figure.group(0).strip()}, but that "
                                    f"figure is {name}; the other way round the sign turns ({-value:g})")
                    break
    return list(dict.fromkeys(problems))


# The net short is the net position turned round (idea 179; the builder and the tester, 23 Dec 2026). WTI managed
# money net went from -5,920 to -645: the net POSITION rose by 5,275, and the net SHORT shrank by 5,275, from 5,920 to
# 645. The direction rule knew only the position: it refused every true sentence about the short ("shrank by
# 5,275", "narrowed", "cut", "fell 89.1%") and took "the net short rose by 5,275 contracts to 645", which is false.
# A refusal pushed the model towards the false sentence, and one public answer had it.
# So: where a figure is below zero before AND after (a fact's base and latest; a positioning reading's net and its
# net a week earlier), and the nearest position named before the quoted change is the net short, the direction is
# turned round for that quotation. A change written with a sign ("+5,275") is the position's own and is not turned.
# Where the position crosses zero there is no one short to speak of, and nothing is turned.
_SHORT_SUBJECT = re.compile(r"\bnet[- ]short\b|\bshort position\b", re.I)
_LONG_SUBJECT = re.compile(r"\bnet position\b|\bnet[- ]long\b|\bnet length\b|\blong position\b", re.I)
_SHORT_UP = frozenset({"widened", "extended", "larger", "bigger", "deepened"})
_SHORT_DOWN = frozenset({"narrowed", "covered", "smaller"})
# "a net short of -645 contracts" says it twice: a net short of 645, or a net position of -645 (the tester, low)
_SHORT_OF_A_NEGATIVE = re.compile(r"\bnet[- ]short(?: position)? of[ \t]+[-\u2212][ \t]?\d", re.I)


def _short_moves(answer: DeskAnswer) -> list[float]:
    """The changes of a figure that is below zero before and after: of a net short that stays a net short."""
    out: list[float] = []
    for f in answer.facts:
        if f.change_abs and f.base_value is not None and f.base_value < 0 and f.latest_value is not None and f.latest_value < 0:
            out += [x for x in (f.change_abs, f.change_pct) if x]
            out += list(also_in(f.units or "", f.change_abs).values())
    for r in answer.readings:
        net, move = r.values.get("managed_money_net"), r.values.get("net_change_on_week")
        if net is not None and move and net < 0 and net - move < 0:
            out.append(move)
    return out


def _speaks_of_the_short(sentence: str, at: int) -> bool:
    """Is the nearest position named before `at` the net short, and not the net position or a net long?"""
    lead = sentence[:at]
    short = max((m.end() for m in _SHORT_SUBJECT.finditer(lead)), default=-1)
    return short > max((m.end() for m in _LONG_SUBJECT.finditer(lead)), default=-1)


def direction_problems(answer: DeskAnswer, text: str | None = None) -> list[str]:
    """Direction words that contradict the data, and quoted changes with no direction at all.
    Reads the summary, or `text` when one of the model's caveats is being checked, as it is shown (`normal`): the
    answer and the text are read through `normal`, then judged by d029c9c's rules, unchanged (`_direction_released`)."""
    answer = _normal_answer(answer)
    return _direction_released(answer, normal(answer.summary if text is None else text))


# "Growth was revised down by 0.06 from the 2026-11 edition's 1.97": the 0.06 was revised down, and the 1.97 is what
# it was revised FROM, a rise that the word "growth" names. The look back for the direction of 1.97 took "down", the
# nearest direction word, over the other figure, and a true sentence the outlook reading's own text leads to
# ("... was +1.97: growth revised down by 0.06") was sent back in 4 of the 11 live gate runs of 27 to 29 Dec 2026.
# A direction word is bound elsewhere when it stands right before another figure (with or without "by") and "from"
# stands between that figure and this one. A direction word of this figure's own between the two is nearer and is
# read first, as before. Then the words before the bound one are read in its place, and there "growth" says a rise:
# nowhere else, where it can stand nearer a figure than the verb that says which way it went ("EIA cut demand
# growth by 0.06").
_BEFORE_A_BOUND_WORD = 5
_BASE_SAYS = {"growth": "rise"}


def _bound_elsewhere(toks: list[tuple[str, str]], i: int) -> int | None:
    """The place in `toks` of a direction word that belongs to the figure before the one at `i`, or None."""
    j = next((j for j in range(i - 1, max(0, i - 8) - 1, -1) if toks[j][0] == "num"), None)
    if j is None:
        return None
    if ("word", "from") not in toks[j + 1:i] or ("word", "by") in toks[j + 1:i]:
        return None   # "down by 0.24 from the 2026-11 edition and by 1.08": the 1.08 is a second change, not what the first started from
    k = j - 2 if j >= 2 and toks[j - 1] == ("word", "by") else j - 1
    return k if k >= 0 and toks[k][0] == "word" and toks[k][1] in _CHANGE_UP | _CHANGE_DOWN else None


# "From a first value of 75.99 to a latest of 80.9, a change of 4.91 (6.46%)"; "finished at 80.9 dollars against
# 70.62 at the start, a change of 14.56 percent". Both true, and both sent back for "a change and the sentence does
# not say which way": 15 drafts of wti_five_years and wti_stats in the release gates of 30 Dec 2026 to 1 Jan 2027
# (idea 525 (f); the tester's ranking put it first). A sentence that gives both ends of a change, each as what it
# is, has said which way it went.
# Tied to the change the figure quotes: the two values THAT change lies between (a fact's base and latest value, a
# history's first and latest, a what-if's observed and scenario score), in the same sentence, and the sentence must
# say which is which: the start after "from", "first", "started at", or with "at the start" after it; the end after
# "latest", "ended at", "finished at", "now", with "at the end" after it, or after "to" where "from" marks the
# start before it. A value may also be said after itself: "40.0 was the first value", "55.5 is the latest", "80.9
# now", "75.99 five years ago". "Last" before a week, month, quarter, year or season says a start ("ended last
# year at 75.99").
# BOTH ends must be said. The first form let one end said right and the other not said at all pass, and the tester
# turned the sentence round four ways with it (1 Jan 2027: "was 80.90 dollars five years earlier and is 75.99
# today", "which ended last year at 80.90, is at 75.99 dollars", ...). Turned round ("from 80.9 to 75.99",
# "started at 80.9 and ended at 75.99", "40.0 is the newest figure and 55.5 the older one") the sentence says the
# other way, and stays refused; so does one that says two things of one value.
# And never beside a word of the other way anywhere in the sentence. Where a direction word is owed, a verb no list
# holds is denied by default; here the ends stand in for the word, so "weakened from 75.99 to 80.90 dollars, a
# change of 4.91" would have passed on the lists of direction words alone (the tester's second finding). For this
# form only, the other market verbs of each way are read too (`_ALSO_UP`, `_ALSO_DOWN`, the tester's lists). No
# list of wrong verbs is ever full ("crumbled from", "backed off from", "pushed on from"), so where "from" says
# the start the rule is turned round: the word before it must be a plain one (`_from_is_plain`), and the sentence
# holds no "not", "never", "below", "above" (`_TURNS`).
_ENDS_OF = {"change": (("first", "latest"), ("previous", "latest")), "change_pct": (("first", "latest"),),
            "pct_change": (("first_value", "last_value"), ("previous", "latest")),
            "score_change": (("observed_score", "scenario_score"),), "crack_change": (("observed_crack", "scenario_crack"),)}
_START_WORDS = {"from", "first", "start", "started", "starting", "starts", "began", "begun", "begin", "begins", "beginning",
                "opened", "opening", "initial", "initially", "originally", "original", "earlier", "earliest", "previous",
                "previously", "prior", "older", "oldest", "old", "base"}
_END_WORDS = {"latest", "last", "end", "ended", "ending", "ends", "finished", "finishing", "finishes", "closed", "closing",
              "now", "current", "currently", "today", "stands", "newest", "newer", "new", "recent", "later", "final"}
_IS_WORDS = {"is", "was", "as", "being", "remains", "became"}
_IS_START = {"first", "start", "starting", "beginning", "opening", "initial", "original", "earliest", "previous", "prior", "older", "oldest",
             "old", "base"}
_IS_END = {"latest", "last", "end", "ending", "closing", "newest", "newer", "new", "recent", "final", "current"}
_SPAN_NOUNS = {"day", "days", "week", "weeks", "month", "months", "quarter", "quarters", "year", "years", "decade", "decades"}
_AT_THE = {"start": "start", "beginning": "start", "outset": "start", "end": "end", "close": "end", "finish": "end"}
_ROLE_REACH = 5
_COUNTS = {"a", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "twelve"}
_BACK_WORDS = {"ago", "earlier", "before"}
# the words that may stand right before a "from" that says the start (`_from_is_plain`): verbs that say nothing of
# the way, and the names and units a sentence puts there ("WTI spot from", "over five years from")
_NEUTRAL = {"went", "go", "goes", "going", "gone", "moved", "move", "moves", "moving", "ran", "run", "runs", "running", "changed", "change",
            "changes", "changing", "shifted", "shift", "shifts", "swung", "travelled", "traveled", "came", "traded", "trades", "trading", "starting", "window", "period", "years",
            "year", "months", "month", "weeks", "week", "days", "day", "spot", "price", "prices", "stocks", "crude", "wti", "brent", "score", "value",
            "values", "now", "today", "it", "and", "point", "points", "percent", "dollars", "barrel", "barrels"}
# a word that turns what a sentence says round, or sets one thing against another: with one of them in the sentence
# the two ends do not speak for the way ("did not fall: it went from 75.99 to 80.90", "is below where it began")
_TURNS = {"not", "never", "no", "nor", "neither", "without", "below", "above"}
_ALSO_UP = set("""rallied rally rallying strengthened strengthening strengthen firmed firming recovered recovering recovery rebounded
rebound rebounding surged surge surging soared soaring spiked spike advanced advance advancing appreciated expanded expanding widened improved
improving jump jumps climb climbs climbing gains gaining stronger firmer dearer replenished refilled swelled doubled tripled positive upward
upwards upside growth growing boosted boost""".split())
_ALSO_DOWN = set("""weakened weakening weaken slid slide sliding sank sink sinking softened softening eased easing plunged plunge plunging tumbled
tumble tumbling slumped slump slumping retreated retreat retreating crashed crash collapsed collapse dipped dip dipping losing loss losses lose
weaker softer cheaper depleted drained drawdown contracted shrunk shrinking narrowed halved negative downward downwards downside declining declines
dropping drops decreasing worsened deteriorated""".split())


def _ended_changes(answer: DeskAnswer) -> list[tuple[float, float, float]]:
    """(a change, the value it starts from, the value it ends on), for every change whose two ends the answer holds."""
    out = []
    for f in answer.facts:
        if f.base_value is not None and f.latest_value is not None:
            out += [(c, f.base_value, f.latest_value) for c in (f.change_abs, f.change_pct) if c]
    for r in answer.readings:
        for k, v in r.values.items():
            for name, pairs in _ENDS_OF.items():
                if not v or not (k == name or k.endswith("." + name)):
                    continue
                lead = k[:-len(name)]
                out += [(v, r.values[lead + a], r.values[lead + b]) for a, b in pairs
                        if r.values.get(lead + a) is not None and r.values.get(lead + b) is not None]
    return out


def _said_after(toks: list[tuple[str, str]], at: int, parted: frozenset[int] | set[int] = frozenset()) -> tuple[str | None, int]:
    """What the words right AFTER the value at `at` (and its unit) say it is, and the place of the last of those
    words: "75.99 at the start", "80.9 dollars per barrel at the end", "40.0 was the first value", "55.5 is the
    latest", "80.9 now", "75.99 five years ago". (None, at) when they say nothing.
    `parted`: the places of the words that a comma, a bracket, a semicolon, a colon or a dash stands before. Words
    past such a mark are another clause's: "is at 92.40, last month it closed at 85.10" says "last month" of 85.10
    (the tester, 2 Jan 2027). Each form starts at the first word after the value and its unit, so a clause that
    "and" or "when" opens there fits none."""
    k = at + 1
    while k < len(toks) and toks[k][0] == "word" and toks[k][1] in _UNIT_AFTER:
        k += 1
    reach = next((m for m, (kind, _) in enumerate(toks[k:k + 4]) if kind != "word" or k + m in parted), 4)
    if any(j in parted for j in range(at + 1, k + 1)) or not reach:
        return None, at
    words = [w for _, w in toks[k:k + min(reach, 3)]] + ["", "", ""]
    if words[:2] == ["at", "the"] and words[2] in _AT_THE:
        return _AT_THE[words[2]], k + 2
    if words[0] in ("now", "today", "currently"):
        return "end", k
    # "five years earlier", "a month ago": a count, a length of time and the word, right after the value and its
    # unit, and nothing else between. ("a" is stepped over with the unit: "92.40 a month ago".) Looked for anywhere
    # in the four words after the value it read "is at 92.40 against a month ago when it closed at 85.10" as "92.40 a
    # month ago" (the tester's third look, 2 Jan 2027).
    if reach >= 3 and words[0] in _COUNTS and words[1] in _SPAN_NOUNS and words[2] in _BACK_WORDS:
        return "start", k + 2
    if reach >= 2 and k - 1 > at and toks[k - 1] == ("word", "a") and words[0] in _SPAN_NOUNS and words[1] in _BACK_WORDS:
        return "start", k + 1
    if words[0] == "last" and words[1] in _SPAN_NOUNS:
        return "start", k + 1       # "92.40 last month and is 85.10 now" (the tester's sentence, 2 Jan 2027)
    if words[0] in _IS_WORDS:
        # what the value IS: "was the first value", "is the latest". Not an adverb of the clause that follows
        # ("75.99, is now at 80.90": the "now" is the next value's)
        m = 2 if words[1] in _SMALL else 1
        if words[m] in _IS_START:
            return "start", k + m
        if words[m] in _IS_END:
            return "end", k + m
    return None, at


def _end_role(toks: list[tuple[str, str]], at: int, from_before: bool,
              parted: frozenset[int] | set[int] = frozenset()) -> tuple[str | None, int | None]:
    """What the sentence says the value at `at` is: ("start" | "end" | "both" | None, the place of the "from" that
    said so, if it was one).
    Read from the words between it and the number before it, the nearest first and no further back than the words
    that describe that number ("40.0 is the newest figure and 55.5 ...": "newest" is said of 40.0); and from the
    words right after it (`_said_after`). Where the two disagree it is "both", which is neither. "Last" before a
    week, month, quarter, year or season is a start ("ended last year at 80.90": the tester, 1 Jan 2027).
    "to" says an end only where "from" has marked the start before it (`from_before`): "equal to", "compared to" and
    "close to" say nothing."""
    before, by_from, seen = None, None, 0
    earlier = next((j for j in range(at - 1, -1, -1) if toks[j][0] == "num"), None)
    stop = _said_after(toks, earlier, parted)[1] if earlier is not None else -1
    for j in range(at - 1, stop, -1):
        w = toks[j][1]
        if seen == _ROLE_REACH:
            break
        seen += 1
        if w in _START_WORDS:
            before, by_from = "start", (j if w == "from" else None)
            break
        if w == "last" and toks[j + 1][1] in ("week", "month", "quarter", "year", "summer", "winter", "spring", "autumn"):
            before = "start"
            break
        if w in _END_WORDS or (w == "to" and from_before):
            # "went from a latest 80.90 to a first 75.99": an end word with "from" before it says two things
            further = [toks[m][1] for m in range(j - 1, max(stop, j - 1 - _ROLE_REACH), -1)]
            before = "both" if w != "to" and "from" in further else "end"
            break
    after = _said_after(toks, at, parted)[0]
    if before == "both":
        return "both", None
    if before and after and before != after:
        return "both", None
    return before or after, by_from


def _from_is_plain(toks: list[tuple[str, str]], at: int | None, parted: frozenset[int] | set[int], right: set[str]) -> bool:
    """Where "from" says the start: does a plain word stand right before it? A verb that says nothing of the way
    ("went from", "ran from"), a name or a unit ("WTI spot from"), a word of the right way ("rose from", "up
    from"); or "from" opens its clause, or follows a number. Anything else is refused, as an unlisted verb is
    wherever a direction word is owed: "crumbled from 75.99 to 80.90", "backed off from", "gave up ground from", and
    for a fall "pushed on from 92.40 to 85.10" (the tester, 2 Jan 2027: a list of wrong verbs can never be full)."""
    if at is None or at == 0 or at in parted or toks[at - 1][0] == "num":
        return True
    return toks[at - 1][1] in _NEUTRAL | right


def _ends_say_the_way(toks: list[tuple[str, str]], i: int, ends: list[tuple[float, float]],
                      parted: frozenset[int] | set[int] = frozenset(), right: set[str] | frozenset[str] = frozenset()) -> bool:
    """Does the sentence give both ends of the change quoted at `i`, the start said as a start and the end as an
    end? (idea 525 (f)) `right`: the words of the way the change went."""
    numbers = [(j, *_parse(tok)) for j, (kind, tok) in enumerate(toks) if kind == "num" and j != i]
    for start, end in ends:
        # two ends that are written alike ("from 55.5 to 55.5" for 55.49 and 55.51) say nothing about the way
        alike = lambda n, dp: _quotes(start, n, dp) and _quotes(end, n, dp)   # noqa: E731
        starts = [j for j, n, dp in numbers if _quotes(start, n, dp) and not alike(n, dp)]
        finishes = [j for j, n, dp in numbers if _quotes(end, n, dp) and not alike(n, dp)]
        for a in starts:
            role_a, by_from = _end_role(toks, a, False, parted)
            for b in finishes:
                role_b, _ = _end_role(toks, b, by_from is not None and a < b, parted)
                if role_a == "start" and role_b == "end" and _from_is_plain(toks, by_from, parted, set(right)):
                    return True
    return False


# "The strategic reserve draw is masking a 6.08 million barrel four-week rise in commercial crude" was sent back as
# "'6.08' is described as a fall": the look back took "draw", the reserve's word and the nearest before the figure
# (a paid check of 2 Jan 2027; idea 571). And the same look back PASSED "the reserve build is masking a 6.08 million
# barrel four-week fall in commercial crude" when crude rose. A noun of a rise or a fall that stands right after a
# figure, its unit, at most a span ("four-week", "weekly", "4-week") and the thing it is of ("crude", "strategic
# reserve") is the figure's own word: it is read first, and a wrong one is the wrong word whatever stands before.
_OWN_UP, _OWN_DOWN = {"rise", "increase", "gain", "build"}, {"fall", "decrease", "decline", "drop", "draw", "cut"}
_SIDE_ENDS = {"and", "but", "or", "while", "whereas", "with", "as", "yet", "though", "although", "when", "where", "not", "against", "versus",
              "why", "because", "despite", "unlike", "after", "before", "since"}
_THING = {"crude", "commercial", "stock", "stocks", "inventory", "reserve", "oil", "strategic", "petroleum", "spr"}
_SPAN_ONE = {"day", "week", "month", "quarter", "year"}
_SPAN_ADJ = {"daily", "weekly", "monthly", "quarterly", "yearly", "annual", "net"}


# the verbs a thing does itself: "fell by a 6.08 million barrel build" says two ways of one figure. Not "reduced",
# "cut", "trimmed", which another thing does to it: "the total's decline was reduced by a 6.00 million barrel crude
# build" is true (the tester's early look)
_ITS_OWN = {"rose", "increased", "climbed", "grew", "gained", "up", "higher", "fell", "declined", "decreased", "dropped", "shrank", "down", "lower"}


def _own_verb(toks: list[tuple[str, str]], i: int, words: set[str]) -> str | None:
    """The direction word that governs the figure at `i` with "by": "fell by a 6.08", "rose by 6.08". None without one."""
    j = i - 1
    while j >= 0 and toks[j] in (("word", "a"), ("word", "an"), ("word", "about"), ("word", "some")):
        j -= 1
    if j >= 1 and toks[j] == ("word", "by") and toks[j - 1][0] == "word" and toks[j - 1][1] in words:
        return toks[j - 1][1]
    return None


def _side_clear(toks: list[tuple[str, str]], a: int | None, b: int | None, parted) -> bool:
    """Is the way clear between a rank and a side of "stretched", at `a` and `b` in either order: both there, no
    number and no joining word between them, and none of the marks in `parted` (the tokens a comma, a bracket or a
    dash stands before)?"""
    return (a is not None and b is not None and not any(kind == "num" or w in _SIDE_ENDS for kind, w in toks[a + 1:b])
            and not any(j in parted for j in range(a + 1, b + 1)))


def _own_noun(toks: list[tuple[str, str]], i: int, parted: frozenset[int] | set[int] = frozenset()) -> bool | None:
    """The way the noun right after the figure at `i` says it went: True a rise, False a fall, None when no such
    noun stands there, or a comma, a bracket or a dash stands between (`parted`: the tokens such a mark stands
    before)."""
    k = i + 1
    while k < len(toks) and toks[k][0] == "word" and toks[k][1] in _UNIT_AFTER:
        k += 1
    nxt = [w for _, w in toks[k:k + 3]] + ["", "", ""]
    if (nxt[0] in _COUNTS or toks[k:k + 1] and toks[k][0] == "num") and nxt[1] in _SPAN_ONE:
        k += 2
    elif nxt[0] in _SPAN_ADJ:
        k += 1
    for _ in range(3):      # "a 4.40 million barrel crude build", "... strategic reserve draw": the thing it is of (the tester)
        k += k < len(toks) and toks[k][0] == "word" and toks[k][1] in _THING
    if k < len(toks) and toks[k][0] == "word" and toks[k][1] in _OWN_UP | _OWN_DOWN and not any(j in parted for j in range(i + 1, k + 1)):
        return toks[k][1] in _OWN_UP
    return None


def _direction_released(answer: DeskAnswer, text: str | None = None) -> list[str]:
    """Direction words that contradict the data, and quoted changes with no direction at all.
    Reads the summary, or `text` when one of the model's caveats is being checked."""
    text = answer.summary if text is None else text
    lowered = [w.lower() for w in re.findall(r"[A-Za-z]+", text)]
    all_words = set(lowered)
    problems = (_shape_problems(answer, lowered) + _slope_problems(answer, all_words) + _curve_move_problems(answer, text)
                + _table_problems(answer, text) + _forming_problems(answer, text) + _minus_order_problems(answer, text)
                + _eia_outlook_problems(answer, text) + _air_travel_problems(answer, text) + _hormuz_problems(answer, text)
                + _storage_rank_problems(answer, text) + _part_rest_problems(answer, text)
                + _record_count_problems(answer, text) + _season_line_problems(answer, text)
                + _comparison_problems(answer, text) + _correlation_problems(answer, text)
                + _arbitrage_problems(answer, text) + _arbitrage_sign_problems(answer, text) + _zero_change_problems(text))
    changes =[c for f in answer.facts if (c := f.change_abs) is not None and c != 0]
    signs = {c > 0 for c in changes}
    short_moves = _short_moves(answer)
    if _SHORT_OF_A_NEGATIVE.search(text):
        problems.append("the summary writes a net short of a negative number, which says it twice: write a net short of "
                        "the size (\"a net short of 645 contracts\") or a net position of the signed figure")
    # A summary that speaks of a net short that stays one is judged quotation by quotation below, where its words are
    # turned round: taken as a whole, "shrank" beside a rise of the position would be refused here.
    if len(signs) == 1 and not (short_moves and _SHORT_SUBJECT.search(text)):
        rose = signs.pop()
        right_set, wrong_set = (_CHANGE_UP, _CHANGE_DOWN) if rose else (_CHANGE_DOWN, _CHANGE_UP)
        if all_words & wrong_set and not all_words & right_set:
            problems.append(f"the summary uses {sorted(all_words & wrong_set)} but every change in the facts is "
                            f"{'a rise' if rose else 'a fall'}; say so in plain words")
    if changes and "unchanged" in all_words:
        problems.append("the summary says unchanged; the facts show a change")
    moves, levels, quiet = _signed(answer)
    ended = _ended_changes(answer)
    gap_words = _gap_words(answer)
    pool = pool_of(answer)
    # A delivery month is a name here as a date is: the 12 of "(2027-12)" was read as a quotation of a change of
    # 12.00 and the 02 of "(2027-02)" as one of 2.00, so the reading's own sentence was refused whenever a contract
    # moved by the number of its month (the tester, 22 Dec 2026: 7 of 525 first sentences of readings.curve_move)
    clean = _DELIVERY_MONTH.sub(lambda m: " " * len(m.group()), _blank_dates(text))
    for sentence in re.split(r"(?<=[.!?;:])\s+", clean):
        found = list(_TOKEN.finditer(sentence))
        toks = [("num", m.group().rstrip(",")) if m.lastgroup == "num" else ("word", m.group().lower()) for m in found]
        commas = [m.start() for m in re.finditer(r",(?!\d)", sentence)]
        # the tokens a comma, a bracket, a semicolon, a colon or a dash stands before (`_said_after`)
        parted = {j for j in range(1, len(found)) if re.search(r"[,(;:\u2013\u2014]|\s-+\s", sentence[found[j - 1].end() - 1:found[j].start()])}
        # ... the same without the brackets (the rank rule at the end)
        commas_at = {j for j in range(1, len(found)) if re.search(r"[,;:\u2013\u2014]|\s-+\s", sentence[found[j - 1].end() - 1:found[j].start()])}
        sentence_words = {w for k, w in toks if k == "word"}
        seq = [w for k, w in toks if k == "word"]
        stretched = {_STRETCHED[b] for a, b in zip(seq, seq[1:]) if a == "stretched" and b in _STRETCHED}
        says_high = sentence_words & _HIGH or "high" in stretched
        says_low = sentence_words & _LOW or "low" in stretched
        # Where the sides of "stretched" stand in the sentence: "stretched short in WTI and stretched long in RBOB
        # gasoline (91st percentile)", "stretched short WTI (7.1 percentile) and long RBOB gasoline (91.0
        # percentile)". A rank is held to the side named last before it (`sides`).
        sides = [(j, _STRETCHED[w]) for j, (k, w) in enumerate(toks) if k == "word" and w in _STRETCHED and j
                 and (toks[j - 1] == ("word", "stretched")
                      or toks[j - 1][1] in ("and", "but", "or") and ("word", "stretched") in toks[:j])]
        for i, (kind, tok) in enumerate(toks):
            if kind != "num":
                continue
            n, dp = _parse(tok)
            if n == 0:
                # "unchanged at 0.00": nought written is no move, whatever tiny change rounds to it, and owes no
                # direction word (one given to it is refused: _zero_change_problems)
                continue
            loud = {v > 0 for v in moves if _quotes(v, n, dp)}
            move_signs = loud | {v > 0 for v in quiet if _quotes(v, n, dp)}
            if len(move_signs) == 1:
                rose = move_signs.pop()
                lead = sentence[:found[i].start()].rstrip()
                sign = lead[-1:] if lead[-1:] in "+-−" and not lead[-2:-1].isalnum() else ""
                # the net short is the position turned round (see _short_moves); a written sign is the position's own
                short = (not sign and any(_quotes(v, n, dp) for v in short_moves)
                         and _speaks_of_the_short(sentence, found[i].start()))
                if short:
                    rose = not rose
                # the last comma before the figure that closes a clause opened by "as", "while", ..., or that "and" or
                # "but" follows: nothing before it is read
                earlier = [-1] + [c for c in commas if c < found[i].start()]
                closed = max((c for p, c in zip(earlier, earlier[1:])
                              if (re.match(r"\s*([A-Za-z]+)", sentence[p + 1:c]) or [""] * 2)[1].lower() in _CLAUSE_OPENS
                              or _CLAUSE_JOINS.match(sentence, c + 1)), default=-1)
                # a direction word with a figure of its own between it and this one belongs to that figure
                # (_bound_elsewhere); what is read in its place are the words that stand before it
                bound = _bound_elsewhere(toks, i)
                first = max(0, i - 8) if bound is None else max(0, bound - _BEFORE_A_BOUND_WORD)
                before = [_BASE_SAYS.get(w, w) if bound is not None and j < bound else w
                          for j, (k, w), at in zip(range(i - 1, first - 1, -1), reversed(toks[first:i]), reversed(found[first:i]))
                          if k == "word" and at.start() > closed and j != bound]
                # the change of a curve's gap may be said with widened / narrowed: "the gap widened by 1.46" is the
                # sentence the live model writes first, and it was sent back in 4 of 6 answers (a paid check, 22 Dec 2026)
                wide = gap_words if gap_words and _quotes(gap_words[2], n, dp) else None
                up, down = (_CHANGE_UP | wide[0], _CHANGE_DOWN | wide[1]) if wide else (_CHANGE_UP, _CHANGE_DOWN)
                if short:
                    up, down = up | _SHORT_UP, down | _SHORT_DOWN
                # "the reserve draw is masking a 6.08 million barrel four-week rise in commercial crude": the noun
                # right after a figure, its unit and a span is the figure's own word, and the "draw" before it is
                # another thing's (`_own_noun`)
                own = None if sign or short else _own_noun(toks, i, parted)
                # "fell by a 6.08 million barrel build": the figure's own verb and its own noun say two ways
                verb = _own_verb(toks, i, (up | down) & _ITS_OWN) if own is not None else None
                if verb is not None and (verb in up) != own:
                    problems.append(f"'{tok}' is described as a {'rise' if verb in up else 'fall'} by \"{verb} by\" before it and as a "
                                    f"{'rise' if own else 'fall'} by the noun after it; the data shows a {'rise' if rose else 'fall'}")
                    continue
                said = (sign == "+") if sign else own if own is not None else next((w in up for w in before if w in up | down), None)
                if said is None:
                    # the three words after the figure and its unit, up to the next number: until 27 Dec 2026 the
                    # three tokens after the figure, so "11.00 dollars per barrel lower than" never reached "lower"
                    after, unit = [], True
                    for k, w in toks[i + 1:]:
                        if k != "word" or len(after) == 3:
                            break
                        if unit and w in _UNIT_AFTER:
                            continue
                        unit = False
                        after.append(w)
                    said = next((w in _AFTER_UP or bool(wide and w in wide[0]) for w in after
                                 if w in _AFTER_UP | _AFTER_DOWN or (wide and w in wide[0] | wide[1])), None)
                if said is None and i >= 3 and toks[i - 2:i] == [("word", "and"), ("word", "by")]:
                    # "revised down by 0.24 from the 2026-11 edition's 4.05 and by 1.08 over three editions": the
                    # second change shares the word of the one before it, the nearest "<word> by <figure>" of the
                    # same clause. Past the eight words of the look back it was "a change and the sentence does not
                    # say which way": 4 of the 11 live gate runs of 27 to 29 Dec 2026. A comma right before the "and"
                    # does not part the two ("... from 74.00 in the edition of 2026-09, and by 31.17 since ..."):
                    # it closes a clause for a word, and here the figure itself says it goes on.
                    edge = -1 if not sentence[closed + 1:found[i - 2].start()].strip() else closed
                    said = next((toks[m][1] in up for m in range(i - 3, -1, -1)
                                 if found[m].start() > edge and toks[m][0] == "word" and toks[m][1] in up | down
                                 and toks[m + 1] == ("word", "by") and toks[m + 2][0] == "num"), None)
                if said is None and loud and not sentence_words & (((down | _ALSO_DOWN) if rose else (up | _ALSO_UP)) | _TURNS) \
                        and _ends_say_the_way(toks, i, [(s, e) for c, s, e in ended if _quotes(c, n, dp)], parted,
                                              (up | _ALSO_UP) if rose else (down | _ALSO_DOWN)):
                    # "from a first value of 75.99 to a latest of 80.9, a change of 4.91": the two ends say the way.
                    # Not beside a word of the other way anywhere in the sentence ("it dropped over the five years to
                    # 80.9 dollars per barrel from 75.99 dollars per barrel, a change of 4.91": the verb is too far
                    # back to be read as the figure's, and the ends would have passed it).
                    pass
                elif said is None and loud:
                    # The message gives the three forms a sentence can take, with this change's own direction. Until
                    # 21 Dec 2026 it said "write rose or fell (or up, down, a sign) right beside it", and the live
                    # model, sent back on "the median change was 1.82%", wrote "the median change was fell 1.82%"
                    # (the public record answer of 19 Dec 2026): the word was there and the sentence was broken.
                    way, noun, mark = ("rose", "rise", "+") if rose else ("fell", "fall", "-")
                    problems.append(f"'{tok}' is a change and the sentence does not say which way. Write \"{way} {tok}\" where "
                                    f"a verb fits, \"a {noun} of {tok}\" where a noun fits, or the sign, \"{mark}{tok}\". "
                                    f"After \"was\" or \"of\" use the noun or the sign: never \"was {way} {tok}\"")
                elif said is not None and said != rose and short:
                    problems.append(f"'{tok}' is described as a {'rise' if said else 'fall'} of the net short; the net position "
                                    f"{'fell' if rose else 'rose'}, so the net short {'grew' if rose else 'shrank'}")
                elif said is not None and said != rose:
                    problems.append(f"'{tok}' is described as a {'rise' if said else 'fall'}; the data shows a "
                                    f"{'rise' if rose else 'fall'}")
            hits = [level for level in levels if _quotes(level[0], n, dp)]
            if len(hits) == 1:
                v, a, b, base = hits[0]
                # A level word and the thing it points at are read only up to the next comma: past it,
                # the words belong to another clause.
                stop = next((c for c in commas if c > found[i].end()), len(sentence))
                rest = [w for (k, w), m in zip(toks[i + 1:], found[i + 1:]) if k == "word" and m.start() < stop]
                lead_words = [w for k, w in toks[max(0, i - 4):i] if k == "word"]
                word = next((w for w in reversed(lead_words) if w in ("premium", "discount")), None)
                led = word is not None
                tail = rest
                if word is None:
                    # The number's own unit is stepped over first: "10 thousand barrels a day below usual" puts four
                    # words between the figure and "below", and the level word was never reached (the balance's control,
                    # 19 Dec 2026: "imports ran 10 thousand barrels a day below usual" passed when they ran above).
                    skip = 0
                    while skip < len(rest) and rest[skip] in _UNIT_AFTER:
                        skip += 1
                    scan = rest[skip:]
                    # "higher / lower / more / less than" are read for a gap in percent too: "M1 is 16.4% higher
                    # than M12" is the sentence a model writes for it (the tester, 22 Dec 2026). These values are new
                    # with that day, so no sentence that passed before is refused by it.
                    wide = b is _USUAL or base is not None
                    ups = _LEVEL_UP | _USUAL_UP if wide else _LEVEL_UP
                    downs = _LEVEL_DOWN | _USUAL_DOWN if wide else _LEVEL_DOWN
                    at = next((j for j, w in enumerate(scan[:4]) if w in ups | downs), None)
                    if at is not None:
                        word, tail = scan[at], scan[at + 1:]
                target = _pointed_at(tail, a | b) if word else None
                subject = None
                if target is None and base and word:
                    # A gap in percent is read two more ways, because the side decides the number and the other side
                    # is often named in words no list has ("the twelfth month", "the back of the curve", "it").
                    after = lead_words[len(lead_words) - lead_words[::-1].index(word):] if led else []
                    if after[:1] and after[0] in _AGAINST:
                        # "the premium over M12 is 16.41 percent": the thing pointed at stands before the figure
                        target = _pointed_at(after, a | b)
                    if target is None:
                        # the thing the sentence is about: the last side word before the figure, in its own clause.
                        # A limit: "compared with the front month the longest-dated contract is 16.41 percent
                        # lower" is true and is refused (the front month is the last side word, no comma after it);
                        # the message gives the sentence to write. "The twelfth month" there passes since 1 Jan 2027.
                        since = max((c for c in commas if c < found[i].start()), default=-1)
                        ahead = [w for (k, w), m in zip(toks[:i], found[:i]) if k == "word" and m.start() > since]
                        subject = next((ahead[j] for j in range(len(ahead) - 1, -1, -1)
                                        if ahead[j] in a | b and _names_a_side(ahead, j)), None)
                if base and (target in a if target is not None else subject in b):
                    # A percent of the second thing, said of the second thing against the first: "the front month is
                    # 16.41 percent above M12" for (M12 - M1) / M1 = -16.41, when the front month was 19.63 percent
                    # above M12 (the tester, 22 Dec 2026). No direction word makes that sentence true, so the message
                    # gives the one that is.
                    x, y = base
                    way, other = ("above", "below") if v > 0 else ("below", "above")
                    problems.append(f"'{tok}' is {x} against {y} in percent of {y}. Write \"{x} is {tok} percent {way} {y}\". "
                                    f"{y} is not {tok} percent {other} {x}: that would be a percent of {x}, another number")
                elif target is not None or subject is not None:
                    # pointed at the second thing, or said of the first with nothing named after: above when positive
                    expect_above = (v > 0) if subject is not None or target in b else (v < 0)
                    if (word in _LEVEL_UP | _USUAL_UP) != expect_above:
                        problems.append(f"'{tok}' with '{word}' points the wrong way; the data has it the other way round")
            ranks = [v for v in pool.percentiles if _rounds_to(v, n, dp)]
            others = [t for k, t in toks if k == "num" and t != tok and any(_rounds_to(v, *_parse(t)) for v in pool.percentiles)]
            # "Funds are stretched short in WTI and stretched long in RBOB gasoline (91st percentile)" was "percentile
            # 91 is called low": any "stretched short" in the sentence called every rank in it low (three paid runs
            # of 2 Jan 2027; idea 570). A rank is held to a side of "stretched" only where the side is surely its
            # own: named last before it, with no other number and no joining word between the two ("stretched long
            # in RBOB gasoline (91.0 percentile)"), or failing that named first after it in the same clause. With that, two ranks in one sentence are each held to their own
            # side ("stretched long WTI (7.1 percentile) and short RBOB (91.0 percentile)" passed before). Every
            # other rank is judged as before, but a sentence that says both "stretched long" and "stretched short"
            # calls no such rank low or high.
            # My first form held EVERY rank of such a sentence to the nearest side: the tester's early look
            # (2 Jan 2027) found nine true sentences of fourteen refused by it, where the released rule refused
            # two ("WTI (7.1 percentile) is stretched short and RBOB gasoline (91.0 percentile) is stretched long";
            # "stretched short in WTI (7.1 percentile), while US crude stocks stand at the 95.0 percentile").
            # Looked for in this order (the tester, 2 Jan 2027): the side last before the rank with no comma between;
            # the side first after it with no comma between ("WTI (7.1 percentile) is stretched short and RBOB
            # gasoline (91.0 percentile) is stretched long"); the side last before it across a comma ("stretched
            # short in Alpha for a long time, at the 5.5 percentile"). Never across a number or a joining word.
            back = next((j for j, _ in reversed(sides) if j < i), None)
            ahead = next((j for j, _ in sides if j > i), None)
            # A bracket does not part a side from the rank after it: "stretched long RBOB gasoline (NYMEX) (91.0
            # percentile)", the watch's own names. With those names the released form took the side AFTER such a
            # rank ("... (91.0 percentile) stands a stretched short WTI"), refused the true sentence and passed its
            # mirror (the tester's LOW of 2 Jan 2027, and the builder's probe on the real watch).
            # ... but a bracket still open at the rank, with a side of its own in it, is another clause: "stretched short
            # in WTI (RBOB gasoline at the 91.0 percentile is stretched long)"
            gap = sentence[found[back].end():found[i].start()] if back is not None else ""
            inside = ahead is not None and gap.count("(") > gap.count(")") and ")" not in sentence[found[i].end():found[ahead].start()]
            at = (ahead if inside and _side_clear(toks, i, ahead, parted) else back if _side_clear(toks, back, i, commas_at) else ahead if _side_clear(toks, i, ahead, parted)
                  else back if _side_clear(toks, back, i, ()) else None)
            sure = at is not None
            side = dict(sides)[at] if sure else None
            if others and not sure:
                ranks = []  # two percentiles in one sentence: "low" may belong to the other one
            low = not others and sentence_words & _LOW or (side == "low" if sure else stretched == {"low"})
            high = not others and sentence_words & _HIGH or (side == "high" if sure else stretched == {"high"})
            if ranks and all(v >= 75 for v in ranks) and low and not (sentence_words & _HIGH and not others):
                problems.append(f"percentile {tok} is called low; it is high")
            if ranks and all(v <= 25 for v in ranks) and high and not (sentence_words & _LOW and not others):
                problems.append(f"percentile {tok} is called high; it is low")
    return list(dict.fromkeys(problems))
