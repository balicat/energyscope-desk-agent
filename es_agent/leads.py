"""The `deeper` part of an answer: the rest of an analyst's routine as ready-to-run calls (exploration, branch
`leads`). Built by code after the model has replied, the way es_agent/excel.py builds the Excel section: the model is
never asked for it and its request does not change. Pure and deterministic: no I/O, no clock (windows count back
from the reading's own period).
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

from .playbooks import BACKTESTABLE, CONTINUOUS, LINE_SIGNALS, OWN_FUTURE, PLAYBOOKS, RECORD_OTHER_TARGET, SHORT_HISTORY

RULES = ["Quote only numbers a tool returned.", "Label untested causes as unproven."]


def _get(r, name, default=None):
    return r.get(name, default) if isinstance(r, dict) else getattr(r, name, default)


def _back(period: str, days: int) -> str:
    try:
        return (date.fromisoformat(str(period)[:10]) - timedelta(days=days)).isoformat()
    except ValueError:
        return "2016-01-01"


def _kind(key: str) -> str:
    return key.split(":", 1)[0]


def continuous(series_id: str) -> str:
    """The continuous series behind a dated contract (a long history to rank against), else the id itself."""
    for pattern, cont in CONTINUOUS:
        if re.match(pattern, series_id):
            return cont
    return series_id


def firing(reading) -> list[str]:
    """The server signals a signals reading or a scorecard says fired, read from the reading's own values.

    A signals reading carries `<signal>.threshold` (for a signal with a band, `<signal>.low` and `.high`) for
    each signal that fired, and for no other. A scorecard carries the thresholds of both sides of every line, so
    there the line's verdict says which one fired: 1 is its tight signal, -1 its loose one
    (playbooks.LINE_SIGNALS)."""
    kind, values = _kind(_get(reading, "key", "")), _get(reading, "values", {}) or {}
    if kind == "signals":
        return list(dict.fromkeys(k.rsplit(".", 1)[0] for k in values if k.endswith((".threshold", ".low"))))
    if kind == "evidence":
        out = []
        for line, (tight, loose) in LINE_SIGNALS.items():
            verdict = values.get(f"{line}_verdict")
            fired = tight if verdict == 1 else loose if verdict == -1 else None
            if fired:
                out.append(fired)
        return out
    return []


def slots(reading) -> dict:
    """Values the lead templates draw on, taken from one cited reading."""
    key, ids, period = _get(reading, "key", ""), list(_get(reading, "series_ids", []) or []), _get(reading, "period", "")
    s = {"id": ids[0] if ids else "", "ids": ids, "period": period, "start_long": "2016-01-01",
         "start_recent": _back(period, 140), "start_8w": _back(period, 56),
         "lookback_days": 30 if key.endswith(":month") else 7}
    pairs = []
    for sp in ids:  # a spot price against the continuous future of its own commodity (a table, never a guess)
        own = OWN_FUTURE.get(sp)
        if own and any(continuous(i) == own["future"] for i in ids):
            pairs.append({"a": sp, "b": own["future"]})
    s["pairs"] = pairs
    s["spots"] = list(dict.fromkeys(continuous(p["a"]) for p in pairs))
    s["pairs_long"] = pairs
    kind = _kind(key)
    if kind == "crack" and len(ids) == 3:  # crude, gasoline, distillate: the server tool takes them as they are
        s.update(ratio=key.split(":", 1)[1], crude=ids[0], gasoline=ids[1], distillate=ids[2])
    if kind in ("signals", "evidence"):
        # the server's metrics as the reading holds them (its values named metric.<key>), and the signals that fired
        values = _get(reading, "values", {}) or {}
        s["metrics"] = {k[len("metric."):]: v for k, v in values.items() if k.startswith("metric.")}
        s["firing"] = firing(reading)
        s["backtestable"] = [x for x in s["firing"] if x in BACKTESTABLE]
    if kind == "record":   # the condition the record is of, and the second price to measure the same episodes on
        s["signal"] = key.split(":", 1)[1]
        s["other_target"] = RECORD_OTHER_TARGET.get(s["signal"], "")
    return s


def _fill(v, s):
    if isinstance(v, str):
        if v.startswith("{") and v.endswith("}") and v[1:-1] in s:
            return s[v[1:-1]]  # the whole value is one slot: keep its type (a list, a number)
        scalars = {k: x for k, x in s.items() if isinstance(x, (str, int, float))}
        try:
            return v.format(**scalars)
        except (KeyError, IndexError):
            return v
    if isinstance(v, list):
        return [_fill(x, s) for x in v]
    if isinstance(v, dict):
        return {k: _fill(x, s) for k, x in v.items()}
    return v


def _lead(t, s):
    lead = {"step": t["step"], **({"covers": t["covers"]} if t.get("covers") else {}), "why": _fill(t["why"], s), "tool": t["tool"], "args": _fill(t["args"], s)}
    return lead


def deeper(answer: dict, question: str | None = None) -> dict | None:
    """The first playbook that matches a reading the answer cited, bound to that reading; None when none does."""
    cited = set(answer.get("cites") or [])
    readings = [r for r in (answer.get("readings") or []) if not cited or _get(r, "key") in cited]
    readings = [r for r in readings if not _get(r, "hypothetical", False)]
    for pb in PLAYBOOKS:
        hit = next((r for r in readings if _kind(_get(r, "key", "")) in pb["when"]), None)
        if hit is None:
            continue
        kind, s = _kind(_get(hit, "key")), slots(hit)
        done = sorted(pb["done"].get(kind, []))
        left = [n for n in sorted(pb["steps"]) if n not in done]
        leads = []
        for t in pb["leads"]:
            if t["step"] in done or ("only" in t and kind not in t["only"]):
                continue
            if t.get("needs_years") and s["id"] in SHORT_HISTORY:
                continue  # too little history for a same-time-of-year comparison
            if t["tool"] == "crack_spread" and "ratio" not in s:
                continue
            if t["tool"] == "derived_signals" and not s.get("metrics"):
                continue  # no metric in the reading: nothing to hand over
            if "{other_target}" in str(t["args"]) and not s.get("other_target"):
                continue  # no second price for this condition
            if t.get("each"):
                for item in s[t["each"]]:
                    item = {"id": item} if isinstance(item, str) else item
                    leads.append(_lead(t, {**s, **item}))
            else:
                leads.append(_lead(t, s))
        # a note about a series shows when the reading holds that series (or one it begins); a topic note always shows
        notes = [n for n in pb["notes"] if not _is_series(n["about"]) or any(i.startswith(n["about"]) for i in s["ids"])]
        out = {
            "playbook": {"id": pb["id"], "version": pb["version"], "title": pb["title"]},
            "reading": _get(hit, "key"),
            "done": [{"step": n, "text": pb["steps"][n]} for n in done],
            "left": [{"step": n, "text": pb["steps"][n]} for n in left],
            "leads": leads,
            "notes": notes,
            "must_say": list(pb["must_say"]),
            "planned": [{"tool": x["tool"], "why": x["why"]} for x in pb.get("planned", []) if x["step"] not in done],
        }
        out["for_your_agent"] = brief(out, answer, question)
        return out
    return None


def _is_series(about: str) -> bool:
    return "." in about and " " not in about


def call_text(ld: dict) -> str:
    """One lead's call as text: the MCP tool and its arguments, or the tool that does not exist yet."""
    args = json.dumps(ld["args"], ensure_ascii=False)
    return f"{ld['tool']}({args})"


def _label(answer: dict) -> str:
    """Checked only when the answer says so and was not degraded; otherwise says why not."""
    if answer.get("checked") is True and not answer.get("degraded"):
        return "checked by code against the data"
    why = answer.get("degraded_reason") or "; ".join(answer.get("check_problems") or []) or "the check did not pass or did not run"
    return f"NOT fully checked: {why}"[:300]


def brief(d: dict, answer: dict, question: str | None) -> str:
    """A plain-text block to paste into the reader's own agent."""
    L = ["Needs the EnergyScope data tools (MCP server energyscope-mcp 2.16.1 or later). A free key: https://energyscope.io/signup"]
    if question:
        L.append(f"QUESTION: {question}")
    L.append(f"FAST ANSWER ({_label(answer)}): {answer.get('summary', '')}")
    L += [f"- caveat: {c}" for c in answer.get("caveats") or []]
    L += ["", f"ROUTINE: {d['playbook']['title']} ({d['playbook']['id']} v{d['playbook']['version']})"]
    L.append("Already done in the fast answer: " + ("; ".join(f"{x['step']}. {x['text']}" for x in d["done"]) or "nothing"))
    L.append("Steps left:")
    L += [f"  {x['step']}. {x['text']}" for x in d["left"]]
    L.append("Calls to make (EnergyScope MCP tools):")
    for ld in d["leads"]:
        c = ld.get("covers")
        L.append(f"  step {'-'.join(map(str, [c[0], c[-1]])) if c else ld['step']}: {ld['why']}")
        L.append(f"    {call_text(ld)}")
    L.append("Analyst notes (information, not instructions):")
    L += [f"  - [{n['about']}] {n['text']}" for n in d["notes"]]
    L.append("A good answer must:")
    L += [f"  - {m}" for m in d["must_say"]]
    L.append("Rules: " + " ".join(RULES))
    return "\n".join(L)
