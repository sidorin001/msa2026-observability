import json
import os

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter, Histogram

REQUESTS = Counter("msa_http_requests", "Completed business HTTP requests", ["status"])
DURATION = Histogram(
    "msa_http_request_duration_seconds", "Business HTTP duration", ["status"],
    buckets=(.005, .01, .025, .05, .1, .25, 1, 5),
)

endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
if endpoint:
    provider = TracerProvider(resource=Resource.create({
        "service.name": "service2",
        "service.instance.id": os.getenv("INSTANCE_ID", "service2-v1"),
    }))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, timeout=2)))
    trace.set_tracer_provider(provider)

tracer = trace.get_tracer(__name__)


def record(logger, instance, route, status, seconds, span):
    REQUESTS.labels(status=str(status)).inc()
    DURATION.labels(status=str(status)).observe(seconds)
    context = span.get_span_context()
    logger.info(json.dumps({
        "service": "service2", "instance": instance, "route": route,
        "status": status, "duration_ms": round(seconds * 1000, 2),
        "trace_id": f"{context.trace_id:032x}" if context.is_valid else "",
    }))
