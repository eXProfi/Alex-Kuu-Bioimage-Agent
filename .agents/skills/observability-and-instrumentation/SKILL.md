---
name: observability-and-instrumentation
description: Add or repair logging, metrics, tracing or alerts needed to diagnose an actual operation or satisfy its operating contract; skip unrelated UI edits and speculative telemetry.
---

# Observability and instrumentation

Start with concrete operating questions and the actual shared operation owner.
Read [signals and verification](references/signals-and-verification.md) for the
changed boundary. Reuse current tools, structured events, correlation and native
diagnostics; no mandatory service, vendor, dashboard or new logging framework.

Choose only signals that answer those questions. Bound cardinality, volume and
retention; redact secrets and personal data. Trigger authorized synthetic paths
and inspect actual output. A configured exporter or passing test cannot prove
usable telemetry. External notifications require current explicit authorization;
use an isolated collector/test route for routine proof.
