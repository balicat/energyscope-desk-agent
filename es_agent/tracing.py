"""Optional OpenTelemetry traces of a question (23 Dec 2026). Off unless a collector is named.

    OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 python serve.py

With no collector named nothing here is set up: no provider, no exporter, no thread, and every helper below is a
no-op, so the service answers as it did before this file existed. With one, each question becomes one trace:

    librarian.question                 the whole answer: id, checked, sent back, seconds, cost
      invoke_agent ... chat ...        Pydantic AI's own spans, named by the OpenTelemetry conventions for
        execute_tool get_change        generative models: each model request and each tool call
          data.history PET.RWTC.D      each read of the data the tool made (watch)
        librarian.check                the output check, once for each draft; a draft that is sent back carries
                                       the event librarian.sent_back with the problems and the refused summary
      librarian.verify                 the live check that rebuilds every number from the data

What a trace holds: the visitor's question, the model's drafts and the tools' results. So a collector is a place
the question log's rules apply to: on our own machine, never a service outside it.

LIBRARIAN_TRACE_CONTENT=0 leaves the texts out and keeps names, counts and times. Left out: the question, the
drafts, the wording of every problem, the prompts and the tools' results, and Pydantic AI's lists of messages
altogether (with their texts gone they still carry a tool's name as the model wrote it, also one it made up).
In both settings a read of the data names its series only when the data knows that series: a sentence the model
writes where a series id belongs never becomes the name of a span.

Nothing of a trace goes to the model's provider. With a span open, the provider's own library would add two
headers to every request it sends (traceparent, and baggage with the agent's name, a call id and a conversation
id; no visitor text, the tester's finding of 23 Dec 2026): setup() turns that off
(ANTHROPIC_OPEN_TELEMETRY_PROPAGATION=false), and the control asks a stand-in provider what it was sent.

A collector that is down costs a question nothing: spans are queued and exported by a thread of their own, and a
span that cannot be sent is dropped.

What a trace does not repeat: the request parameters of every model request (the 43 tools' definitions, a quarter
of a megabyte a question) are left out here. They are the same for every question of one release, and the trace
names the release: `service.version` is the commit the service runs from. (Pydantic AI still writes the tool
definitions and the instructions on each model request; the collector on ms02 drops those copies,
~/librarian-otel/collector.yaml, and keeps the instructions once, on the run's span.)
"""

from __future__ import annotations

import os
import subprocess
from contextlib import contextmanager

ENDPOINT_VARS = ("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "OTEL_EXPORTER_OTLP_ENDPOINT")
MAX_TEXT = 2000      # one attribute's text
MAX_ITEMS = 12       # one attribute's list

_tracer = None       # None = off
_provider = None
_content = True


def endpoint() -> str | None:
    """The collector named in the environment, or None."""
    for v in ENDPOINT_VARS:
        if os.environ.get(v, "").strip():
            return os.environ[v].strip()
    return None


def version() -> str | None:
    """The commit this code runs from, as git names it in short; None where that cannot be asked."""
    try:
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=here, capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or None if out.returncode == 0 else None
    except Exception:
        return None


def on() -> bool:
    return _tracer is not None


def content() -> bool:
    """May a trace hold texts (the question, a refused draft)? False also when tracing is off."""
    return _tracer is not None and _content


def setup(exporter=None, service: str = "librarian") -> bool:
    """Turn tracing on when a collector is named, or when an exporter is handed in (the controls do). True when
    on. Called once, at the start of the service; a second call changes nothing."""
    global _tracer, _provider, _content
    if _tracer is not None:
        return True
    if exporter is None and endpoint() is None:
        return False
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor
    from pydantic_ai import Agent
    from pydantic_ai.models.instrumented import InstrumentationSettings

    _content = os.environ.get("LIBRARIAN_TRACE_CONTENT", "1").strip() not in ("0", "false", "no")
    # Before any client of the model's provider is made: its library reads this when it makes one. Without it,
    # every request to the provider would carry the trace's id and Pydantic AI's baggage (see the top of the file).
    os.environ["ANTHROPIC_OPEN_TELEMETRY_PROPAGATION"] = "false"
    release = version()
    provider = TracerProvider(resource=Resource.create({"service.name": service, **({"service.version": release} if release else {})}))
    if exporter is None:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        # the exporter reads the endpoint from the environment; five seconds for one request, in its own thread
        out = OTLPSpanExporter(timeout=5)
        provider.add_span_processor(BatchSpanProcessor(out if _content else WithoutMessages(out)))
    else:
        provider.add_span_processor(SimpleSpanProcessor(exporter if _content else WithoutMessages(exporter)))
    # Our own provider, handed to Pydantic AI and used for our spans: the process-wide one is left alone, so
    # nothing else in the process starts to export because this was turned on.
    Agent.instrument_all(InstrumentationSettings(tracer_provider=provider, include_content=_content,
                                                 include_binary_content=False, include_model_request_parameters=False))
    _provider, _tracer = provider, provider.get_tracer("librarian")
    return True


class WithoutMessages:
    """An exporter in front of another, for a trace that is to hold no texts: it leaves out Pydantic AI's lists of
    messages. With include_content off those lists have no texts, but they keep every tool call's name as the model
    wrote it, and a model can write a sentence where a tool's name belongs."""

    DROP = ("gen_ai.input.messages", "gen_ai.output.messages", "pydantic_ai.all_messages")

    def __init__(self, inner):
        self._inner = inner

    def export(self, spans):
        from opentelemetry.sdk.trace import ReadableSpan

        kept = []
        for s in spans:
            attributes = s.attributes or {}
            if any(k in attributes for k in self.DROP):
                s = ReadableSpan(name=s.name, context=s.context, parent=s.parent, resource=s.resource,
                                 attributes={k: v for k, v in attributes.items() if k not in self.DROP},
                                 events=s.events, links=s.links, kind=s.kind, status=s.status,
                                 start_time=s.start_time, end_time=s.end_time,
                                 instrumentation_scope=s.instrumentation_scope)
            kept.append(s)
        return self._inner.export(kept)

    def shutdown(self):
        return self._inner.shutdown()

    def force_flush(self, timeout_millis: int = 30000):
        return self._inner.force_flush(timeout_millis)


def shutdown() -> None:
    """Turn tracing off again and send what is queued (the controls; the service runs until it is stopped)."""
    global _tracer, _provider
    if _provider is not None:
        from pydantic_ai import Agent

        Agent.instrument_all(False)
        try:
            _provider.shutdown()
        except Exception:
            pass
    _tracer = _provider = None


def _clean(attributes: dict) -> dict:
    """Attributes a span may carry: text, numbers and booleans, and lists of text; long ones cut, None left out."""
    out = {}
    for k, v in attributes.items():
        if v is None:
            continue
        if isinstance(v, (bool, int, float)):
            out[k] = v
        elif isinstance(v, (list, tuple, set, frozenset)):
            out[k] = [str(x)[:MAX_TEXT] for x in list(v)[:MAX_ITEMS]]
        else:
            out[k] = str(v)[:MAX_TEXT]
    return out


@contextmanager
def span(name: str, **attributes):
    """A span around a step of our own. Yields the span, or None when tracing is off. An exception that passes
    through is recorded on the span by its type and raised again unchanged."""
    if _tracer is None:
        yield None
        return
    with _tracer.start_as_current_span(name, attributes=_clean(attributes), record_exception=False,
                                       set_status_on_exception=False) as s:
        try:
            yield s
        except BaseException as e:
            try:
                s.set_attribute("librarian.raised", type(e).__name__)
            except Exception:
                pass
            raise


def note(s, **attributes) -> None:
    """Attributes for a span `span` yielded; nothing when it yielded None."""
    if s is None:
        return
    try:
        s.set_attributes(_clean(attributes))
    except Exception:
        pass   # a trace never costs an answer


def event(name: str, **attributes) -> None:
    """An event on the span that is open now; nothing when tracing is off or no span is open."""
    if _tracer is None:
        return
    try:
        from opentelemetry import trace

        s = trace.get_current_span()
        if s is not None and s.is_recording():
            s.add_event(name, _clean(attributes))
    except Exception:
        pass


WATCHED = ("search", "meta", "history", "action", "snapshot")   # the five calls of a DataSource


def _first(method: str, args: tuple, kwargs: dict):
    """The first argument of one of a source's five calls: a series id, a search's words or an action's name."""
    return args[0] if args else kwargs.get({"search": "query", "action": "name"}.get(method, "series_id"))


def _size(result) -> int | None:
    try:
        return len(result)
    except TypeError:
        return None


def watch(source):
    """Each read of the data through `source` becomes a span. The source keeps its type and its other attributes:
    its five calls are replaced on this one object. Does nothing when tracing is off. Returns the source.

    A span says which series was read only when the data knows that series (asked of the source's own `meta`, once
    for each id): the id is the model's to write, and a sentence written there must not become a span's name. A
    server action is named always (our code chooses it); a search's words never (they are the model's)."""
    if _tracer is None or getattr(source, "_traced", False):
        return source
    lookup, known = getattr(source, "meta", None), {}

    def is_known(sid) -> bool:
        if not isinstance(sid, str) or lookup is None:
            return False
        if sid not in known:
            if len(known) > 5000:
                known.clear()
            try:
                known[sid] = lookup(sid) is not None
            except Exception:
                known[sid] = False
        return known[sid]

    for method in WATCHED:
        inner = getattr(source, method, None)
        if inner is None:
            continue

        def traced(*args, _inner=inner, _method=method, **kwargs):
            first = _first(_method, args, kwargs)
            name, attributes = f"data.{_method}", {}
            if _method == "action" and isinstance(first, str):
                name, attributes = f"data.action {first[:60]}", {"data.action": first[:60]}
            elif _method in ("meta", "history") and is_known(first):
                name, attributes = f"data.{_method} {first[:80]}", {"data.series_id": first[:200]}
            with span(name, **attributes) as s:
                result = _inner(*args, **kwargs)
                note(s, **{"data.rows": _size(result)})
                return result
        try:
            setattr(source, method, traced)
        except AttributeError:
            return source   # an object that cannot be patched is left as it is
    try:
        source._traced = True
    except AttributeError:
        pass
    return source
