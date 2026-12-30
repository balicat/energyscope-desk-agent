"""Data sources the agent's tools read from.

The agent never talks to storage directly: tools call a DataSource that is
injected through Pydantic AI's dependency system (RunContext.deps). Two
implementations:

- ParquetLakeSource: reads the EnergyScope Parquet lake on disk (MS-02),
  no network, no key. Used for the offline evals.
- FlightSource: the same calls over Arrow Flight with the public
  energyscope-client package (needs ENERGYSCOPE_API_KEY).

Every source also answers `action(name, request)`: one of the EnergyScope server's own computations
(percentile, seasonal, stats, the signals and the standing reports), the same Flight actions the Excel
add-in's ES.Percentile, ES.Seasonal, ES.Brief ... and the MCP server call, so one question gets one number
whichever of the three asks it. `snapshot()` is the server's live metric snapshot, the input of its signals.
The fixture source replays both from a recording, so the offline suite needs no server.

Arithmetic (changes, percentages) lives in metrics.py, not in the model.
"""

from __future__ import annotations

import datetime as dt
import glob
import json
import os
import re
import threading
import urllib.request
from typing import Protocol

import polars as pl

from . import clock
from .models import SeriesHit


def parse_period(p: str) -> dt.date:
    """EnergyScope periods arrive as YYYY-MM-DD, YYYYMMDD, YYYYMM, YYYYQn or YYYY. A month, a quarter and a year
    are dated by their first day. Until 21 Dec 2026 a quarter ("2026Q4") was not read at all, so every value of a
    quarterly series was dropped as unreadable and its history came back empty. The date is for sorting and for
    Excel; a reading and an answer write a quarter as a quarter (`periods`)."""
    s = str(p).strip()
    quarter = re.fullmatch(r"(\d{4})Q([1-4])", s)
    if quarter:
        return dt.date(int(quarter.group(1)), 3 * int(quarter.group(2)) - 2, 1)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return dt.date.fromisoformat(s)
    if re.fullmatch(r"\d{8}", s):
        return dt.date(int(s[:4]), int(s[4:6]), int(s[6:]))
    if re.fullmatch(r"\d{6}", s):
        return dt.date(int(s[:4]), int(s[4:6]), 1)
    if re.fullmatch(r"\d{4}-\d{2}", s):
        return dt.date(int(s[:4]), int(s[5:7]), 1)
    if re.fullmatch(r"\d{4}", s):
        return dt.date(int(s), 1, 1)
    raise ValueError(f"unrecognised period {p!r}")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower().replace("u.s.", "us"))


class DataSource(Protocol):
    def search(self, query: str, limit: int = 10, dataset: str | None = None) -> list[SeriesHit]: ...
    def meta(self, series_id: str) -> SeriesHit | None: ...
    def history(self, series_id: str, start: dt.date | None = None) -> list[tuple[dt.date, float]]: ...
    def action(self, name: str, request: dict) -> dict | list: ...
    def snapshot(self) -> dict: ...
    def outlook(self) -> dict: ...


LOGIN_TIMEOUT_S = 10  # the Flight handshake; a call itself has 120 s


def _close(client) -> None:
    try:
        client.close()
    except Exception:  # noqa: BLE001 - closing a dead channel must not hide the real error
        pass


class ServerError(RuntimeError):
    """The server refused or could not answer (an unknown series, too little history, a refused request)."""


def request_key(name: str, request: dict) -> str:
    """One string per (action, request): how a recording finds an answer again."""
    return name + " " + json.dumps(request, sort_keys=True, separators=(",", ":"))


def _checked(result):
    if isinstance(result, dict) and result.get("error"):
        raise ServerError(str(result["error"]))
    return result


def snapshot_of(doc: dict) -> dict:
    """The parts of the server's live snapshot the agent uses: its metrics, when it was taken, and why each metric
    that has no value has none, in the server's words (`_meta.tool_results`: "skipped_slow_dataset", "no explosive
    episode in this window", "last trough ..."). A metric that has a value has no reason, whatever the server
    wrote beside it. The signals reading says which reasons mean the server looked and found nothing."""
    metrics = doc.get("metrics") or {}
    if not metrics:
        raise ServerError("the live metric snapshot is empty")
    meta = doc.get("_meta") or {}
    reasons = {k: str(v.get("error")) for k, v in (meta.get("tool_results") or {}).items()
               if isinstance(v, dict) and not v.get("ok") and v.get("error") and k not in metrics}
    return {"metrics": metrics, "fetched_at": meta.get("fetched_at", ""), "reasons": reasons}


def outlook_of(doc: dict) -> dict:
    """The server's signal outlook (GET /workspace/signal_outlook) as the forming reading takes it: for each
    contradiction its state (firing, forming, one_short, incomplete, off), the condition in the way and the pair's
    record; for each signal the move still needed before its rule fires. Only what the reading reads is kept, so a
    recording of it stays small and a field the server adds later changes no recorded answer."""
    if not isinstance(doc, dict) or not doc.get("ok") or not doc.get("contradictions") or not doc.get("signals"):
        raise ServerError("the signal outlook is empty")
    return {"contradictions": doc["contradictions"], "signals": doc["signals"],
            "counted_to": (doc.get("table") or {}).get("counted_to") or "", "fetched_at": doc.get("fetched_at", "")}


class Server:
    """The EnergyScope Flight server's actions, over pyarrow.flight (no other dependency).

    LIBRARIAN_FLIGHT is the address, LIBRARIAN_ES_KEY the API key, and LIBRARIAN_SNAPSHOT the URL of the server's
    live metric snapshot (its HTTP side). The defaults are the server beside the lake on ms02, where the service
    and its gate run; elsewhere set LIBRARIAN_FLIGHT=grpc+tls://data.energyscope.io:443 (the snapshot is not
    published outside ms02, so get_signals then says it cannot be read). LIBRARIAN_OUTLOOK is the URL of the
    server's signal outlook, at the same HTTP side (get_forming reads it; `include_slow=1` so that the measures on
    the yearly European series are computed, as the Workspace page asks it)."""

    def __init__(self, address: str | None = None, key: str | None = None, snapshot_url: str | None = None,
                 outlook_url: str | None = None):
        self.address = address or os.environ.get("LIBRARIAN_FLIGHT", "grpc://localhost:8815")
        self.key = key or os.environ.get("LIBRARIAN_ES_KEY", "demo")
        self.snapshot_url = snapshot_url or os.environ.get("LIBRARIAN_SNAPSHOT", "http://localhost:8816/workspace/live_snapshot")
        self.outlook_url = outlook_url or os.environ.get(
            "LIBRARIAN_OUTLOOK", "http://localhost:8816/workspace/signal_outlook?include_slow=1")
        self._client = None
        self._headers = []
        self._lock = threading.Lock()  # serve.py answers questions on several threads

    def _connect(self):
        """The client and its token, as one pair (another thread may be logging in again).

        The login runs OUTSIDE the lock, on a client of this thread's own, with a timeout; the lock is taken only to
        install the pair, or to keep the one another thread installed first. Held through the login, the lock made
        four questions wait 40 s behind a hanging server instead of 10 (the adversary, 21 Nov 2026)."""
        with self._lock:
            if self._client is not None:
                return self._client, self._headers
        from pyarrow import flight
        client = flight.connect(self.address)
        try:
            # a client is kept only together with its token: one kept without it would call unauthenticated for
            # the life of the service
            headers = ([client.authenticate_basic_token(self.key, "", flight.FlightCallOptions(timeout=LOGIN_TIMEOUT_S))]
                       if self.key else [])
        except Exception:
            _close(client)
            raise
        with self._lock:
            if self._client is None:
                self._client, self._headers = client, headers
                return client, headers
            current = (self._client, self._headers)
        _close(client)  # another thread logged in first: use its pair
        return current

    def _drop(self, client):
        """Forget a client whose token was refused, unless another thread has already replaced it."""
        with self._lock:
            if client is not None and self._client is client:
                self._client, self._headers = None, []
            else:
                return
        _close(client)

    def action(self, name: str, request: dict) -> dict | list:
        from pyarrow import flight
        for attempt in (1, 2):
            client = None
            try:
                client, headers = self._connect()  # the login can fail too: a refused key, a server still starting
                results = list(client.do_action(flight.Action(name, json.dumps(request).encode()),
                                                flight.FlightCallOptions(headers=headers, timeout=120)))
                break
            except flight.FlightUnauthenticatedError as e:
                # The server keeps its bearer tokens in memory: after it restarts, every token issued
                # before is refused (21 Nov 2026: get_signals said "authentication error" until the
                # service was restarted). Log in again once.
                self._drop(client)
                if attempt == 2:
                    raise ServerError(str(e).split("\n")[0][:300]) from None
            except flight.FlightError as e:
                # A call in flight on a channel another thread has just dropped (its token refused, right after
                # a restart) comes back cancelled, not Unauthenticated: try once more on the current channel.
                with self._lock:
                    replaced = client is not None and self._client is not client
                if attempt == 1 and replaced:
                    continue
                raise ServerError(str(e).split("\n")[0][:300]) from None
        if not results:
            raise ServerError(f"{name}: no answer")
        return _checked(json.loads(results[0].body.to_pybytes().decode()))

    def snapshot(self) -> dict:
        try:
            with urllib.request.urlopen(self.snapshot_url, timeout=60) as r:
                doc = json.loads(r.read())
        except (OSError, ValueError) as e:
            raise ServerError(f"the live metric snapshot could not be read: {e}") from None
        return snapshot_of(doc)

    def outlook(self) -> dict:
        try:
            with urllib.request.urlopen(self.outlook_url, timeout=90) as r:
                doc = json.loads(r.read())
        except (OSError, ValueError) as e:
            raise ServerError(f"the signal outlook could not be read: {e}") from None
        return outlook_of(doc)


# Datasets a source reads by series ID and no search finds: EIA's outlook by edition, whose values are read only
# by readings.outlook (a value's period there is an edition's month, and the year it is for stands in the ID).
# What a dataset's series are, in two or three words, for a line a reader sees ("5 IMF PortWatch daily series end on
# ..."): the IDs themselves stand in the tables under an answer. Every dataset the Librarian reads has one
# (engine_controls.py holds that); a dataset without one is said by its own name.
SHORT_NAMES = {
    "PET": "EIA petroleum", "NG": "EIA natural gas", "ICE": "Brent futures", "NYMEX": "NYMEX futures", "GME": "Oman futures",
    "ICE_GASOIL": "ICE gasoil", "CFTC": "CFTC positions", "ICE_COT": "ICE positions", "AGSI": "European gas storage",
    "BAKER_HUGHES": "Baker Hughes rig count", "BH": "Baker Hughes rig count", "SHIP": "freight proxy", "PORTWATCH": "IMF PortWatch",
    "WEATHER": "NOAA degree day", "EU_OIL_BULLETIN": "EU fuel price", "EUOB": "EU fuel price", "GAS": "European gas market",
    "MACRO": "financial market", "FRED": "FRED", "OILEQ": "oil company share", "ECB": "ECB exchange rate", "OPEC": "OPEC report",
    "JODI": "JODI", "IEA": "IEA report", "INTL": "EIA international", "PET_IMPORTS": "EIA crude import",
    "NUC_STATUS": "EIA nuclear outage", "TOTAL": "EIA Monthly Energy Review", "DALLASFED": "Dallas Fed survey",
    "SMARD": "German power price", "OECD_CLI": "OECD indicator", "UKMTO": "UKMTO", "WPSR": "EIA weekly balance",
    "ALSI": "European LNG terminal", "STEO_EDITIONS": "EIA outlook", "TSA": "TSA checkpoint",
    "JODI_PRODUCTS": "JODI oil product",
}
HOW_OFTEN = {"D": "daily", "W": "weekly", "4": "four-week", "M": "monthly", "Q": "quarterly", "A": "yearly"}


def in_words(series_ids: list[str]) -> str:
    """Series as a reader is told of them: how many, of what and how often ("5 IMF PortWatch daily series", "the EIA
    petroleum daily series" for one), kinds joined with "and". The IDs are not said."""
    kinds: dict[tuple[str, str], int] = {}
    for sid in series_ids:
        head, tail = sid.upper().split(".", 1)[0], sid.rsplit(".", 1)[-1].upper()
        key = (SHORT_NAMES.get(head, head), HOW_OFTEN.get(tail, ""))
        kinds[key] = kinds.get(key, 0) + 1
    said = [" ".join(x for x in ((str(n) if n > 1 else "the"), name, often, "series") if x) for (name, often), n in kinds.items()]
    return said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1]


READ_BY_ID_ONLY = {   # dataset: (the one tool that reads it, what its series are and why no other tool may read one)
    "STEO_EDITIONS": ("get_eia_outlook", "a series of EIA's Short-Term Energy Outlook by edition: a date in it is the month of an "
                                         "edition, not a month of data, so this tool would misread it"),
    "TSA": ("get_air_travel", "TSA's count of people screened a day: it moves with the day of the week and with holidays, so one "
                              "day against another, or against an average, misleads"),
}

# Among names of one length a search puts the series reported most often first (see ParquetLakeSource.search).
# Datasets whose series come AFTER every other hit in a search that names no dataset (they are searched by
# themselves, so an exact match in one of them does not hide the nearest names of the others), and in which
# a word of two letters matches whole words only. JODI's oil products have 8,746 short names, a country and a
# product ("Russia, gasoline: demand"): ordered by the shortest name they took the first eight places of "gasoline
# stocks", and "US" found Russia, Austria and Cyprus by their letters before "United States (US)". A search that
# names the dataset gets its series alone, in the usual order. Nothing changes among the hits of other datasets.
SEARCHED_LAST = ("JODI_PRODUCTS",)
SEARCHED_LAST_AREAS = 3     # their hits are left out of a search that names no dataset when they span more countries than this

FREQUENCY_ORDER = {"D": 0, "W": 1, "4": 2, "M": 3, "Q": 4, "S": 5, "A": 6}

# Datasets the agent may search, with the one line the model is given about each.
DATASETS = {
    "PET": "EIA petroleum: US and world spot prices, stocks, production, refinery runs, imports, product supplied",
    "NG": "EIA natural gas: Henry Hub, storage, production, consumption, prices by state",
    "ICE": "Brent futures, constant-maturity months M1 to M12 and dated contracts (NYMEX BZ)",
    "NYMEX": "WTI, RBOB gasoline and heating oil (ULSD) futures: nearby months M1 to M12, dated contracts, continuous front; Dubai crude (Platts) financial futures, front month",
    "GME": "Oman crude oil futures (GME OQD): daily Marker Price, nearby months M1 to M12, dated contracts; from September 2026",
    "ICE_GASOIL": "ICE low sulphur gasoil front month, USD per tonne",
    "CFTC": "CFTC commitments of traders: WTI, natural gas, RBOB, heating oil positioning, weekly",
    "ICE_COT": "ICE commitments of traders: Brent, gasoil, Dubai positioning, weekly",
    "AGSI": "European gas storage by country and EU total: fullness %, TWh, injection, withdrawal, daily",
    "BAKER_HUGHES": "Baker Hughes rig counts: US, basins, Canada, weekly and monthly",
    "SHIP": "Shipping proxies: Breakwave tanker (BWET) and dry bulk (BDRY) freight ETFs, tanker equities",
    "PORTWATCH": "IMF PortWatch: daily tanker and vessel transits at chokepoints (Hormuz, Suez, Bab el-Mandeb), port calls; counted from the positions ships broadcast over AIS, so a ship that goes dark (AIS off) is not in it",
    "WEATHER": "NOAA US heating and cooling degree days, weekly, by state, region and fuel",
    "EU_OIL_BULLETIN": "EU weekly consumer fuel prices by country, with and without tax",
    "GAS": "European gas and gas companies, daily: the TTF front-month future (EUR/MWh; the only future in this set), and share prices of US gas producers (EQT, Range Resources, Antero), LNG exporters (Cheniere, Cheniere Energy Partners) and LNG shipping companies (Flex LNG, Golar LNG, Capital Clean Energy Carriers)",
    "MACRO": "Markets, daily: S&P 500, VIX, dollar index, US Treasury yields (13-week, 5-, 10- and 30-year), and front-month futures of Henry Hub natural gas, WTI, RBOB gasoline, heating oil, gold, silver and copper (the futures from 2000)",
    "FRED": "FRED daily energy prices and macro series",
    "OILEQ": "Oil company share prices",
    "ECB": "ECB euro exchange rates",
    "OPEC": "OPEC Monthly Oil Market Report tables: supply, demand, stocks",
    "JODI": "JODI oil data by country: production, refinery intake, demand, stocks, monthly",
    "IEA": "IEA Oil Market Report balances by country",
    "INTL": "EIA international: production, consumption, reserves by country",
    "PET_IMPORTS": "EIA US crude imports by origin country, refinery and grade, monthly",
    "NUC_STATUS": "EIA US nuclear outages, daily from 2007: capacity out of service (MW) and percent of capacity out, US total, by plant and by reactor",
    "TOTAL": "EIA Monthly Energy Review: US energy production, consumption, trade, stocks, prices and emissions across all fuels, annual from 1949 and monthly from 1973",
    "DALLASFED": "Dallas Fed Energy Survey of oil and gas firms: quarterly indexes of activity, production, spending, costs and outlook; the firms' year-end WTI and Henry Hub price forecasts; yearly breakeven WTI prices to drill a new well and to run existing wells, by basin",
    # "JODI_PRODUCTS" is at the end of this list and in SEARCHED_LAST below (30 Dec 2026). It was held back from
    # 24 Dec: the search orders its hits by the shortest name, and this set's names are short ("Iran, gasoline:
    # closing stocks") where the EIA's are long: with it on the list "gasoline stocks" returned eight countries and
    # no US weekly series, and 24 of 57 plain searches got another first hit (the tester, 24 Dec 2026).
    "SMARD": "German day-ahead power prices (Bundesnetzagentur, SMARD.de), daily, EUR/MWh: base price, peak price (08:00 to 20:00), the cheapest and the dearest hour of the day, and the number of hours below zero; the Germany-Luxembourg zone from October 2018, and the Germany-Austria-Luxembourg zone before it (2015 to 30 September 2018, ended)",
    "OECD_CLI": "OECD composite indicators by country and area, monthly, amplitude adjusted, long-term average 100: the composite leading indicator (CLI; the US from 1955), business confidence (BCI) and consumer confidence (CCI)",
    # UKMTO's count at Hormuz (the pipeline's dataset of 27 Dec 2026): what IMF PortWatch's count from broadcast
    # positions cannot see. Last on the list, so the order of the others is as it was.
    "UKMTO": "UKMTO (UK Maritime Trade Operations): corroborated transits of the Strait of Hormuz, counted from ship reports as well as broadcast positions: all vessels daily, and weekly totals, tankers, crude tankers and direction; from 2026-11-26",
    # Two of the pipeline's datasets of 26 Dec 2026 (the owner to the adviser, 27 Dec: "yes"). Last on the list.
    # NOT YET: "STEO_EDITIONS" (EIA's outlook by edition, 593 series). A value's date there is the edition's month
    # and its figure is for a year named only in the series' ID, which no sentence may quote yet; and with it on the
    # list "Brent spot price" returned six editions among its ten hits (search_effect.py, 27 Dec 2026). It comes on
    # with a reading of its own.
    "WPSR": "EIA Weekly Petroleum Status Report, the lines of the US petroleum balance sheet that PET does not hold: unaccounted-for crude oil (the adjustment), transfers to crude oil supply, stock changes, refinery processing gain, natural gas liquids, oxygenates; weekly from 2001, and as four-week averages",
    "ALSI": "GIE ALSI: LNG at Europe's import terminals, daily from 2012, the EU and 11 countries: LNG in the tanks, send-out, the declared maximum inventory and reference send-out, and send-out as a share of the declared rate (source: GIE ALSI)",
    # JODI's oil products (idea 259, 30 Dec 2026): last on the list and searched last (SEARCHED_LAST)
    "JODI_PRODUCTS": "JODI oil products by country, monthly from 2002, 116 countries: refinery output, imports, exports, demand and "
                     "closing stocks of gasoline, diesel and gas oil, jet fuel and kerosene, fuel oil, LPG, naphtha and other "
                     "products. For a country's products pass dataset='JODI_PRODUCTS' to the search: without it this set's "
                     "series come after every other hit. The newest month is provisional",
}


class ParquetLakeSource:
    """Reads <root>/<DATASET>/series_meta.parquet and year=*/data.parquet."""

    def __init__(self, root: str = "/opt/energyscope/data", datasets: tuple[str, ...] = tuple(DATASETS) + tuple(READ_BY_ID_ONLY),
                 server: Server | None = None):
        self.root = root
        self.datasets = datasets
        self.server = server or Server()
        frames = []
        for ds in datasets:
            m = pl.read_parquet(f"{root}/{ds}/series_meta.parquet", columns=["series_id", "name", "units", "f"])
            frames.append(m.select(pl.all().cast(pl.Utf8)).with_columns(pl.lit(ds).alias("dataset")))
        self._meta = pl.concat(frames).with_columns(
            pl.col("name").fill_null("").map_elements(_norm, return_dtype=pl.Utf8).alias("_norm"),
        )
        self._by_id = {r["series_id"]: r for r in self._meta.iter_rows(named=True)}

    def _hit(self, r: dict) -> SeriesHit:
        return SeriesHit(series_id=r["series_id"], name=r["name"] or "", units=r["units"] or "", frequency=r["f"] or "")

    def search(self, query: str, limit: int = 10, dataset: str | None = None) -> list[SeriesHit]:
        """All query words in the name first; if none match, names holding most of the words (whole words only).
        With no dataset named, the datasets of SEARCHED_LAST are searched by themselves and their hits come after
        all the others: the other hits are what they would be without those datasets."""
        tokens = list(dict.fromkeys(t for t in _norm(query).split() if t))
        if not tokens:
            return []
        meta = self._meta.filter(~pl.col("dataset").is_in(list(READ_BY_ID_ONLY)))
        late = pl.col("dataset").is_in(list(SEARCHED_LAST))
        if dataset is not None:
            rows = self._ranked(meta.filter(pl.col("dataset") == dataset.upper()), tokens, dataset.upper() in SEARCHED_LAST)
        else:
            last = self._ranked(meta.filter(late), tokens, True)
            # ... and only when the words name a country or two. "gasoline demand" matches the same series of 116
            # countries: where the other datasets had no hit the model was handed eight of them, Cuba first, and a
            # US question in plain words could be answered with another country's figure (the tester, 30 Dec 2026).
            # Without them the search comes back empty, as it did, and the model asks again in the publisher's words.
            if last["series_id"].str.split(".").list.get(1, null_on_oob=True).n_unique() > SEARCHED_LAST_AREAS:
                last = last.head(0)
            rows = pl.concat([self._ranked(meta.filter(~late), tokens, False), last])
        rows = rows.head(limit)
        return [self._hit(r) for r in rows.iter_rows(named=True)]

    @staticmethod
    def _ranked(meta, tokens: list[str], whole_short: bool):
        """The rows of `meta` that match, in the search's order. `whole_short`: a word of two letters matches whole
        words only ("us" is in "russia" and "austria": for a set of country names)."""
        expr = pl.lit(True)
        for t in tokens:
            found = pl.col("_norm").str.contains(t, literal=True)
            if whole_short and len(t) <= 2:
                found = found & pl.col("_norm").str.contains(rf"\b{re.escape(t)}\b")
            expr = expr & found
        rows = meta.filter(expr)
        if rows.is_empty() and len(tokens) > 1:
            # A desk word the publisher does not use ("commercial", "inventories") must not sink the search.
            score = pl.lit(0)
            for t in tokens:
                score = score + pl.col("_norm").str.contains(rf"\b{re.escape(t)}\b").cast(pl.Int32)
            need = max(2, (len(tokens) + 1) // 2)
            rows = meta.with_columns(score.alias("_score")).filter(pl.col("_score") >= need)
        else:
            rows = rows.with_columns(pl.lit(len(tokens)).alias("_score"))
        # Names of one length ("..., Weekly" and "..., Annual") are ordered by how often the series is reported,
        # the most often first; what is still equal keeps the catalogue's order. Without it their order was whatever the sort left, and it
        # changed for searches that had nothing to do with a dataset when that dataset was added to the list
        # ("US crude production forecast" got another first hit when the weekly balance sheet was tried, 27 Dec 2026).
        return (
            rows.with_columns(pl.col("name").str.len_chars().alias("_len"),
                              pl.col("f").replace_strict(FREQUENCY_ORDER, default=len(FREQUENCY_ORDER), return_dtype=pl.Int32).alias("_often"))
            .sort(["_score", "_len", "_often"], descending=[True, False, False], maintain_order=True)
        )

    def meta(self, series_id: str) -> SeriesHit | None:
        r = self._by_id.get(series_id)
        return self._hit(r) if r else None

    def history(self, series_id, start=None):
        r = self._by_id.get(series_id)
        if r is None:
            return []
        files = sorted(glob.glob(f"{self.root}/{r['dataset']}/year=*/data.parquet"))
        if start is not None:
            files = [f for f in files if int(re.search(r"year=(\d{4})", f).group(1)) >= start.year]
        if not files:
            return []
        df = (
            pl.scan_parquet(files)
            .filter(pl.col("series_id").cast(pl.Utf8) == series_id)
            .select("period", "value")
            .collect()
        )
        return _clean(df.iter_rows(), start)

    def ahead(self, series_id):
        """The values of a series dated after today (see `_later`): the files of this year and later only."""
        r = self._by_id.get(series_id)
        if r is None:
            return []
        year = clock.today().year
        files = [f for f in sorted(glob.glob(f"{self.root}/{r['dataset']}/year=*/data.parquet"))
                 if int(re.search(r"year=(\d{4})", f).group(1)) >= year]
        if not files:
            return []
        df = (
            pl.scan_parquet(files)
            .filter(pl.col("series_id").cast(pl.Utf8) == series_id)
            .select("period", "value")
            .collect()
        )
        return _later(df.iter_rows())

    def action(self, name: str, request: dict) -> dict | list:
        return self.server.action(name, request)

    def snapshot(self) -> dict:
        return self.server.snapshot()

    def outlook(self) -> dict:
        return self.server.outlook()


def _clean(rows, start: dt.date | None) -> list[tuple[dt.date, float]]:
    """Sorted (date, value) pairs: no nulls, no unreadable periods, nothing dated after today (forecasts)."""
    end, out = clock.today(), []
    for p, v in rows:
        if v is None:
            continue
        try:
            d = p if isinstance(p, dt.date) else parse_period(p)
        except ValueError:
            continue
        if d <= end and (start is None or d >= start):
            out.append((d, float(v)))
    return sorted(out)


def _later(rows) -> list[tuple[dt.date, float]]:
    """Sorted (date, value) pairs dated AFTER today: what `_clean` leaves out. They are a publisher's forecasts
    (OPEC's and the IEA's tables run a year ahead: 287 series on 23 Dec 2026, no other dataset has any) and are
    never shown as data. They are read only to say that they exist and how far the table runs: until 23 Dec 2026
    nothing said so, and a reading called 2026Q4 "the latest period" of a table that runs to 2027Q4."""
    end, out = clock.today(), []
    for p, v in rows:
        if v is None:
            continue
        try:
            d = p if isinstance(p, dt.date) else parse_period(p)
        except ValueError:
            continue
        if d > end:
            out.append((d, float(v)))
    return sorted(out)


def ahead(source, series_id: str) -> list[tuple[dt.date, float]]:
    """What a source holds of a series after today; nothing when the source cannot say (a stand-in source in a
    control need not have the method)."""
    read = getattr(source, "ahead", None)
    return list(read(series_id)) if read is not None else []


FROZEN_OUTLOOK = "outlook_2026-12-25.json"
# The server's answer to the action `forming` (the outlook in a short form, for the add-in's ES.Forming) for that same
# outlook: what flight's workspace_routes.forming_short gives for FROZEN_OUTLOOK, written by the server's own code and
# pinned in the server's tests (flight/tests/forming_short_2026-12-25.json) and in forming_controls.py.
FROZEN_FORMING = "forming_action_2026-12-25.json"


class FixtureSource:
    """A small frozen copy of the series the eval suite touches (fixtures/series.json).

    With LIBRARIAN_TODAY pinned to the fixture's date, every computed number is
    reproducible, so CI can run the suite with no lake and no key.
    """

    def __init__(self, path: str = "fixtures/series.json"):
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        self.as_of = doc["as_of"]
        self._meta = {m["series_id"]: SeriesHit(**m) for m in doc["meta"]}
        self._data = {sid: [(dt.date.fromisoformat(d), v) for d, v in rows] for sid, rows in doc["data"].items()}
        self._actions = doc.get("actions", {})   # request_key -> the server's answer, or {"error": ...}
        self._snapshot = doc.get("snapshot")
        # The server's signal outlook (get_forming). A recording made before 25 Dec 2026 holds none: the server could
        # not give one for its day, and cannot give one for a past day now. Such a recording replays the outlook
        # frozen beside it (FROZEN_OUTLOOK, the server's answer of the day in its name), so the suite's two forming
        # cases run on frozen data; a recording that holds its own outlook uses its own.
        self._outlook = doc.get("outlook")
        beside = os.path.join(os.path.dirname(path) or ".", FROZEN_OUTLOOK)
        if self._outlook is None and os.path.exists(beside):
            with open(beside, encoding="utf-8") as f:
                self._outlook = outlook_of(json.load(f))
        # The action `forming` beside it, for the sheet under a forming answer: used only together with the frozen
        # outlook (a recording that holds its own outlook was made with the action there, and holds its answer too).
        self._forming = None
        beside = os.path.join(os.path.dirname(path) or ".", FROZEN_FORMING)
        if doc.get("outlook") is None and os.path.exists(beside):
            with open(beside, encoding="utf-8") as f:
                self._forming = json.load(f)

    def search(self, query: str, limit: int = 10, dataset: str | None = None) -> list[SeriesHit]:
        tokens = [t for t in _norm(query).split() if t]
        hits = [m for m in self._meta.values() if tokens and all(t in _norm(m.name) for t in tokens)
                and m.series_id.split(".", 1)[0] not in READ_BY_ID_ONLY]
        return sorted(hits, key=lambda m: (len(m.name), FREQUENCY_ORDER.get(m.frequency, len(FREQUENCY_ORDER)), m.series_id))[:limit]

    def meta(self, series_id: str) -> SeriesHit | None:
        return self._meta.get(series_id)

    def history(self, series_id, start=None):
        return _clean(self._data.get(series_id, []), start)

    def ahead(self, series_id):
        """Nothing, read on its own day: the recording kept what `history` served, which ends on that day."""
        return _later(self._data.get(series_id, []))

    def action(self, name: str, request: dict) -> dict | list:
        key = request_key(name, request)
        if key not in self._actions:
            if name == "forming" and self._forming is not None:
                return _checked(self._forming)
            raise ServerError(f"not in the recording: {key[:200]}")
        return _checked(self._actions[key])

    def snapshot(self) -> dict:
        if not self._snapshot:
            raise ServerError("the recording holds no metric snapshot")
        return self._snapshot

    def outlook(self) -> dict:
        if not self._outlook:
            raise ServerError("the recording holds no signal outlook")
        return self._outlook


class FlightSource:
    """Same interface over Arrow Flight (pip install energyscope-client)."""

    def __init__(self, api_key: str | None = None, server: str = "data"):
        import energyscope as es  # optional dependency

        self._c = es.Client(api_key or os.environ["ENERGYSCOPE_API_KEY"], server=server)
        self._cache: dict[str, SeriesHit] = {}

    def search(self, query, limit=10, dataset=None):
        hits = [
            SeriesHit(series_id=h["series_id"], name=h.get("name", ""), units=h.get("units", ""), frequency=h.get("f", ""))
            for h in self._c.search(query) if h["series_id"].split(".", 1)[0] not in READ_BY_ID_ONLY
        ][:limit]
        self._cache.update({h.series_id: h for h in hits})
        return hits

    def meta(self, series_id):
        if series_id not in self._cache:
            rows = self._c.latest(series_id)
            if not rows:
                return None
            r = rows[0]
            self._cache[series_id] = SeriesHit(series_id=series_id, name=r.get("name", ""), units=r.get("units", ""), frequency="")
        return self._cache[series_id]

    def history(self, series_id, start=None):
        df = self._c.get(series_id, start=start.isoformat() if start else None)
        return _clean(df.select("period", "value").iter_rows(), start)

    def ahead(self, series_id):
        df = self._c.get(series_id, start=(clock.today() + dt.timedelta(days=1)).isoformat())
        return _later(df.select("period", "value").iter_rows())

    def action(self, name: str, request: dict) -> dict | list:
        try:
            raw = self._c._action(name, json.dumps(request).encode())
        except Exception as e:
            raise ServerError(str(e).split("\n")[0][:300]) from None
        return _checked(json.loads(raw))

    def snapshot(self) -> dict:
        return Server().snapshot()

    def outlook(self) -> dict:
        return Server().outlook()


class RecordingSource:
    """Wraps a source and remembers every series it served, to write the fixture file from a real run."""

    def __init__(self, inner: DataSource):
        self.inner = inner
        self._meta: dict[str, SeriesHit] = {}
        self._data: dict[str, dict[dt.date, float]] = {}
        self._actions: dict[str, dict | list] = {}
        self._snapshot: dict | None = None
        self._outlook: dict | None = None

    def action(self, name: str, request: dict) -> dict | list:
        try:
            out = self.inner.action(name, request)
        except ServerError as e:
            self._actions[request_key(name, request)] = {"error": str(e)}   # a refusal replays as a refusal
            raise
        self._actions[request_key(name, request)] = out
        return out

    def snapshot(self) -> dict:
        if self._snapshot is None:
            self._snapshot = self.inner.snapshot()
        return self._snapshot

    def outlook(self) -> dict:
        if self._outlook is None:
            self._outlook = self.inner.outlook()
        return self._outlook

    def search(self, query: str, limit: int = 10, dataset: str | None = None) -> list[SeriesHit]:
        hits = self.inner.search(query, limit, dataset)
        self._meta.update({h.series_id: h for h in hits})
        return hits

    def meta(self, series_id: str) -> SeriesHit | None:
        hit = self.inner.meta(series_id)
        if hit is not None:
            self._meta[series_id] = hit
        return hit

    def history(self, series_id, start=None):
        rows = self.inner.history(series_id, start)
        self._data.setdefault(series_id, {}).update(rows)
        return rows

    def ahead(self, series_id):
        return ahead(self.inner, series_id)     # passed on, not recorded: the frozen data ends on its own day

    def save(self, path: str) -> None:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        doc = {
            "as_of": clock.today().isoformat(),
            "meta": [m.model_dump() for _, m in sorted(self._meta.items())],
            "data": {sid: [[d.isoformat(), v] for d, v in sorted(rows.items())] for sid, rows in sorted(self._data.items())},
            "actions": dict(sorted(self._actions.items())),
            "snapshot": self._snapshot,
        }
        if self._outlook is not None:
            doc["outlook"] = self._outlook
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, separators=(",", ":"))
            f.write("\n")

    def merge_into(self, path: str) -> dict:
        """Add what this run read to an existing recording, for cases recorded later on the recording's own day
        (LIBRARIAN_TODAY set to it). Nothing already there changes: a series that is in the recording keeps exactly
        its rows (the lake has since gained values dated before that day, and they were not known on it), a request
        keeps the answer it has, the snapshot and the day stay. Only new series and new requests are added.

        A request with no end date asks the server for "the latest", which on a later day is no longer the
        recording's day. Where this run made the same request with an end date too, the undated one is given that
        answer: on the recording's own day the two were one computation (ES.Seasonal's Excel tab reads the latest
        value, and the reading is pinned to its day). Returns what was added."""
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        if doc["as_of"] != clock.today().isoformat():
            raise ValueError(f"the recording is of {doc['as_of']} and today reads {clock.today()}: set LIBRARIAN_TODAY to its day")
        added = {"meta": 0, "series": 0, "rows": 0, "actions": 0, "dated_for_undated": 0, "series_left_as_recorded": 0}
        dated: dict[str, list] = {}
        for key, answer in self._actions.items():
            name, _, body = key.partition(" ")
            request = json.loads(body)
            if isinstance(request, dict) and "end" in request:
                dated.setdefault(request_key(name, {k: v for k, v in request.items() if k != "end"}), []).append(answer)
        meta = {m["series_id"]: m for m in doc["meta"]}
        for sid, m in self._meta.items():
            if sid not in meta:
                meta[sid] = m.model_dump()
                added["meta"] += 1
        for sid, rows in self._data.items():
            if sid in doc["data"]:
                added["series_left_as_recorded"] += 1
                continue
            doc["data"][sid] = [[d.isoformat(), v] for d, v in sorted(rows.items())]
            added["series"] += 1
            added["rows"] += len(rows)
        for key, answer in self._actions.items():
            if key not in doc.get("actions", {}):
                if len(dated.get(key, [])) == 1:
                    answer = dated[key][0]
                    added["dated_for_undated"] += 1
                doc.setdefault("actions", {})[key] = answer
                added["actions"] += 1
        # the signal outlook is added like a new request: only when the recording holds none
        if self._outlook is not None and not doc.get("outlook"):
            doc["outlook"] = self._outlook
            added["outlook"] = 1
        doc["meta"] = [m for _, m in sorted(meta.items())]
        doc["data"] = dict(sorted(doc["data"].items()))
        doc["actions"] = dict(sorted(doc["actions"].items()))
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, separators=(",", ":"))
            f.write("\n")
        return added
