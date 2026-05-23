"""OpenTelemetry setup with OTLP exporter and auto-instrumentation helpers."""

from __future__ import annotations

import os
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.propagate import inject
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

__all__ = [
    "setup_tracing",
    "get_tracer",
    "get_current_trace_id",
    "inject_trace_headers",
]

_tracer_provider: TracerProvider | None = None


def setup_tracing(service_name: str) -> None:
    """Configure OTel TracerProvider with OTLP exporter and auto-instrument common libraries."""
    global _tracer_provider

    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": os.getenv("SERVICE_VERSION", "0.1.0"),
            "deployment.environment": os.getenv("ENVIRONMENT", "development"),
        }
    )

    exporter = OTLPSpanExporter(
        endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317"),
        insecure=True,
    )

    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    _tracer_provider = provider

    FastAPIInstrumentor().instrument()
    RedisInstrumentor().instrument()
    HTTPXClientInstrumentor().instrument()


def get_tracer(name: str) -> trace.Tracer:
    """Return a named tracer from the configured provider."""
    return trace.get_tracer(name)


def get_current_trace_id() -> str:
    """Return the current trace ID as a hex string, or empty string if no active span."""
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx and ctx.is_valid:
        return format(ctx.trace_id, "032x")
    return ""


def inject_trace_headers(headers: dict[str, Any]) -> dict[str, Any]:
    """Inject W3C TraceContext headers into a dict (for Kafka message propagation)."""
    inject(headers)
    return headers
