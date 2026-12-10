"""Generate the real OTLP/JSON fixture with the OpenTelemetry Python SDK.

Provenance: spans are created by a scripted two-agent simulation (no network,
no keys, deterministic content) through the SDK's TracerProvider, encoded with
the exact encoder the OTLP HTTP exporter uses, and serialized to OTLP/JSON
with the protobuf canonical JSON mapping. This is not a hand-written document.
Requires: opentelemetry-sdk, opentelemetry-exporter-otlp-proto-http
(fixture-generation-time only; the adapter itself needs neither).
"""
import json
import sys

from google.protobuf import json_format
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

exporter = InMemorySpanExporter()
provider = TracerProvider(resource=Resource({"service.name": "relatetrace-fixture-sim"}))
provider.add_span_processor(SimpleSpanProcessor(exporter))
tracer = provider.get_tracer("fixture-sim")


def sim():
    with tracer.start_as_current_span("agent-turn") as turn:
        turn.set_attribute("openinference.span.kind", "AGENT")
        turn.set_attribute("gen_ai.operation.name", "invoke_agent")
        turn.set_attribute("gen_ai.agent.name", "planner")
        with tracer.start_as_current_span("llm-call") as llm:
            llm.set_attribute("openinference.span.kind", "LLM")
            llm.set_attribute("gen_ai.operation.name", "chat")
            llm.set_attribute("gen_ai.request.model", "local-stub-model")
            llm.set_attribute("llm.token_count.prompt", 128)
        with tracer.start_as_current_span("run-shell") as tool:
            tool.set_attribute("openinference.span.kind", "TOOL")
            tool.set_attribute("gen_ai.operation.name", "execute_tool")
            tool.set_attribute("gen_ai.tool.name", "shell")
            tool.set_attribute("gen_ai.tool.call.id", "call-0001")
            tool.set_attribute("gen_ai.tool.call.arguments", '{"cmd": "grep -r TODO src/"}')
            tool.set_attribute("gen_ai.tool.call.result", "src/x.py:12")
        with tracer.start_as_current_span("failing-tool") as bad:
            from opentelemetry.trace import StatusCode
            bad.set_attribute("openinference.span.kind", "TOOL")
            bad.set_attribute("gen_ai.tool.name", "read_file")
            bad.set_attribute("error.type", "FileNotFoundError")
            bad.set_status(StatusCode.ERROR, "read_file failed")


for _ in range(2):
    sim()
provider.force_flush()
spans = exporter.get_finished_spans()
request = encode_spans(spans)
doc = json_format.MessageToDict(request)
# json_format encodes bytes as base64, but OTLP/JSON mandates hex for the
# id fields (OTLP spec deviates from canonical protobuf JSON here).
import base64

for rs in doc.get("resourceSpans", []):
    for ss in rs.get("scopeSpans", []):
        for span in ss.get("spans", []):
            for field in ("traceId", "spanId", "parentSpanId"):
                if field in span:
                    span[field] = base64.b64decode(span[field]).hex()
out = sys.argv[1] if len(sys.argv) > 1 else "tests/fixtures/otlp/sdk_generated.otlp.json"
with open(out, "w") as fh:
    json.dump(doc, fh, indent=1, sort_keys=True)
print(f"wrote {out}: {len(spans)} spans")
