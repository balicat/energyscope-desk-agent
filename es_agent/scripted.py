"""Offline stand-in for an LLM.

A FunctionModel that follows a fixed plan of tool calls, then writes the
answer from the tool results it actually received. It exercises the real
tools, the typed output, the validator and the evals with no API key; it
does not measure model judgement (that is what the live run is for).

With sloppy=True the first answer is wrong (one number misquoted, or a curve given the
opposite shape), so the run shows the output validator rejecting it and the retry fixing it.
"""

from __future__ import annotations

import datetime as dt
import json
import re

from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, RetryPromptPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from .periods import all_quarterly, quarter_label


def _plain(x):
    if hasattr(x, "model_dump"):
        return x.model_dump(mode="json")
    if isinstance(x, list):
        return [_plain(i) for i in x]
    if isinstance(x, str):
        try:
            return json.loads(x)
        except ValueError:
            return x
    return x


def _said(name: str) -> str:
    """A series name or a title as the stand-in writes it: without a bracketed remark that holds a quarter in words
    ("(survey year's year-end in Q1-Q3 surveys, next year's in Q4 surveys)"). The number check refuses a quarter
    in words whoever wrote it first, so no model can quote such a remark; the stand-in does not try."""
    return re.sub(r"\s*\([^()]*\b[Qq][1-4]\b[^()]*\)", "", name)


def _answer(returns: list[ToolReturnPart], question: str) -> dict:
    facts, spreads, cites, lines = [], [], [], []
    # A figure that equals a change of another value, to two places, would read as that change written without its
    # direction (the prose rule matches by number): with several readings in one answer that happens by chance
    # (a record's usual change of +0.49 beside another reading's 0.49). This stand-in leaves such a figure out.
    bodies = [_plain(r.content) for r in returns]
    moved = {f"{abs(v):.2f}" for b in bodies if isinstance(b, dict) and isinstance(b.get("values"), dict)
             for k, v in b["values"].items() if "change" in k and v}
    for r in returns:
        body = _plain(r.content)
        if r.tool_name == "get_latest":
            for o in body:
                facts.append({k: o[k] for k in ("series_id", "name", "units", "value", "period")})
                facts[-1]["latest_value"] = facts[-1].pop("value")
                facts[-1]["latest_period"] = facts[-1].pop("period")
                when = f"in {o['period_label']}" if o.get("period_label") else f"on {o['period']}"   # a quarter is not a date
                lines.append(f"{_said(o['name'])} was {o['value']:.2f} {o['units']} {when}.")
        elif r.tool_name == "get_change":
            c = body
            facts.append({k: c[k] for k in ("series_id", "name", "units", "latest_period", "latest_value",
                                             "lookback_days", "base_period", "base_value", "change_abs", "change_pct")})
            # A live model does not always copy six decimals: it wrote -17.26 for -17.262664 (19 Nov 2026) and
            # only the paid run could show what followed. So this stand-in rounds the percent the same way.
            facts[-1]["change_pct"] = round(facts[-1]["change_pct"], 2)
            way = "up" if c["change_abs"] >= 0 else "down"
            when = f"in {c['latest_label']}" if c.get("latest_label") else f"on {c['latest_period']}"
            base = f"in {c['base_label']}" if c.get("base_label") else f"on {c['base_period']}"
            lines.append(
                f"{_said(c['name'])} was {c['latest_value']:.2f} {c['units']} {when}, {way} "
                f"{abs(c['change_abs']):.2f} ({abs(c['change_pct']):.2f}%) from {c['base_value']:.2f} "
                f"{base}, {c['lookback_days']} days earlier."
            )
        elif r.tool_name == "get_spread":
            spreads.append(body)
            lines.append(
                f"{body['name_a']} was {body['value_a']:.2f} and {body['name_b']} was {body['value_b']:.2f} "
                f"{body['units']} on {body['period']}: a spread of {body['spread']:.2f}."
            )
        elif isinstance(body, dict) and "key" in body and "values" in body:   # any reading, ours or the server's
            cites.append(body["key"])
            # A change is written with its direction, as the prose rules require of any model.
            shown = ", ".join(f"{k} {'up' if v > 0 else 'down'} {abs(v):.2f}" if "change" in k and v else f"{k} {v:.2f}"
                              for k, v in body["values"].items() if ("change" in k and v) or f"{abs(v):.2f}" not in moved)
            lead = "If the stated changes happened, hypothetically: " if body.get("hypothetical") else ""
            shape = f" The curve is in {body['note'].split(' ')[0].rstrip(':')}." if r.tool_name == "get_curve" else ""
            # the arbitrage reading opens with what it cannot say, and so does an answer from it (prose._arbitrage_problems)
            if r.tool_name == "get_arbitrage" and str(body.get("context", "")).startswith("This reading cannot say"):
                lead = body["context"].split(". ")[0] + ". "
            when = (f"in {quarter_label(dt.date.fromisoformat(str(body['period'])))}" if all_quarterly(body.get("series_ids"))
                    else f"on {body['period']}")
            # the reading of Hormuz traffic is written by code in the order an answer owes (UKMTO's count first, then
            # the level of 2022), each figure with the count it is of: the stand-in repeats it, as a model is told to
            if r.tool_name == "get_hormuz_traffic":
                lines.append(str(body["context"]))
                continue
            # the two readings of idea 504 are written by code too, each figure with the country or the part it is of
            if r.tool_name in ("get_gas_storage_by_country", "get_part_and_rest"):
                lines.append(str(body["context"]))
                continue
            lines.append(f"{lead}{_said(body['title'])} {when}: {shown}.{shape}")
    if not facts and not spreads and not cites:
        return {"facts": [], "summary": "No EnergyScope series matched the question.",
                "caveats": ["No series in the data answers this question."]}
    return {"facts": facts, "spreads": spreads, "cites": cites, "summary": " ".join(lines), "caveats": []}


def is_rejection(p) -> bool:
    """A retry request. Pydantic AI has used three shapes for it: RetryPromptPart, a ToolReturnPart with
    outcome/retry set, and RetryFeedbackPart for a rejected text output. Until 18 Nov 2026 the third was
    not recognised here, so a live model's retries were counted as none; the validator's own record
    (Deps.rejections) is now the count, and this is the cross-check."""
    if isinstance(p, RetryPromptPart) or getattr(p, "retry", None):
        return True
    return isinstance(p, ToolReturnPart) and getattr(p, "outcome", None) not in (None, "success")


def scripted(plan: list[tuple[str, dict]], sloppy: bool = False, looks: bool = True) -> FunctionModel:
    """`looks` False: a stand-in that answers without the second look a reading calls for, and takes it only when
    the validator sends the answer back. The control for the validator's second-look rule uses it."""
    def fn(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        parts = [p for m in messages if isinstance(m, ModelRequest) for p in m.parts]
        question = next((p.content for p in parts if p.part_kind == "user-prompt"), "")
        output_tool = info.output_tools[0].name
        returns = [p for p in parts if isinstance(p, ToolReturnPart) and p.tool_name != output_tool]
        rejected = [p for p in parts if is_rejection(p) and p.tool_name == output_tool]
        if len(returns) < len(plan):
            name, args = plan[len(returns)]
            return ModelResponse(parts=[ToolCallPart(name, args)])
        # The second look (second_look.py): a reading that shows a signal firing lists the calls to make before
        # answering. Which signal fires depends on the day's data, so no fixed plan can hold them: the stand-in
        # follows the reading, as the instructions tell a live model to. A call already made (answered or refused)
        # is not made again.
        made = [(p.tool_name, json.dumps(p.args_as_dict(), sort_keys=True)) for m in messages if isinstance(m, ModelResponse)
                for p in m.parts if isinstance(p, ToolCallPart)]
        for r in returns if looks or rejected else []:
            body = _plain(r.content)
            # a reading or a change names its looks itself; get_latest returns a list, each value with its own
            named = [body] if isinstance(body, dict) else [b for b in body if isinstance(b, dict)] if isinstance(body, list) else []
            for look in [lk for b in named for lk in (b.get("look_further") or [])]:
                if (look["tool"], json.dumps(look["args"], sort_keys=True)) not in made:
                    return ModelResponse(parts=[ToolCallPart(look["tool"], look["args"])])
        answer = _answer(returns, str(question))
        if sloppy and not rejected and answer["facts"]:
            answer["facts"][0]["latest_value"] = round(answer["facts"][0]["latest_value"] * 1.05, 2)
        elif sloppy and not rejected:  # no facts: a curve reading, described with the opposite shape
            flip = {"in backwardation.": "in contango.", "in contango.": "in backwardation."}
            for a, b in flip.items():
                if a in answer["summary"]:
                    answer["summary"] = answer["summary"].replace(a, b)
                    break
        return ModelResponse(parts=[ToolCallPart(output_tool, answer)])

    return FunctionModel(fn, model_name="scripted")
