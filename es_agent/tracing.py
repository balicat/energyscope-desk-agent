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
the question log's rules apply to: on our own machine, never a service outside it. LIBRARIAN_TRACE_CONTENT=0
leaves the texts out (the question, the drafts, the prompts and the tool results) and keeps names, counts and times.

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
    release = version()
    provider = TracerProvider(resource=Resource.create({"service.name": service, **({"service.version": release} if release else {})}))
    if exporter is None:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        # the exporter reads the endpoint from the environment; five seconds for one request, in its own thread
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(timeout=5)))
    else:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    # Our own provider, handed to Pydantic AI and used for our spans: the process-wide one is left alone, so
    # nothing else in the process starts to export because this was turned on.
    Agent.instrument_all(InstrumentationSettings(tracer_provider=provider, include_content=_content,
                                                 include_binary_content=False, include_model_request_parameters=False))
    _provider, _tracer = provider, provider.get_tracer("librarian")
    return True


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


def _describe(method: str, args: tuple, kwargs: dict) -> tuple[str, dict]:
    """A span's name and attributes for one read of the data: which series or which server action, never a
    request's body (a search's words are the model's; they are in the tool call's own span when content is on)."""
    first = args[0] if args else kwargs.get({"search": "query", "action": "name"}.get(method, "series_id"))
    if method in ("meta", "history") and isinstance(first, str):
        return f"data.{method} {first[:80]}", {"data.series_id": first[:200]}
    if method == "action" and isinstance(first, str):
        return f"data.action {first[:60]}", {"data.action": first[:60]}
    return f"data.{method}", {}


def _size(result) -> int | None:
    try:
        return len(result)
    except TypeError:
        return None


def watch(source):
    """Each read of the data through `source` becomes a span. The source keeps its type and its other attributes:
    its five calls are replaced on this one object. Does nothing when tracing is off. Returns the source."""
    if _tracer is None or getattr(source, "_traced", False):
        return source
    for method in WATCHED:
        inner = getattr(source, method, None)
        if inner is None:
            continue

        def traced(*args, _inner=inner, _method=method, **kwargs):
            name, attributes = _describe(_method, args, kwargs)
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
