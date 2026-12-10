# Scale and latency claims

Every figure below comes from a committed measurement file; the file is named
beside the figure. Anything not measured is listed as untested and is outside
the claimed scope. The measurements ran on the build machine (Linux x86_64)
against Relate 1.6.0.

## Measured values

| Measure | Value | Source |
|---|---|---|
| Largest measured store | 16330 spans | `results/scale.json` |
| Guardrail p95 at 16330 spans | 3.859 ms | `results/scale.json`, outcome in `results/scale_p95.json` |
| T-025-p95 target met at 16330 spans | true | `results/scale_p95.json` |
| Guardrail PROFILE operator at 16330 spans | NodeIndexSeek (under EagerAggregation) | `results/scale.json` |
| Guardrail PROFILE operator at 1633 spans | NodeIndexSeek (under EagerAggregation) | `results/scale.json` |
| Window query PROFILE operators (both sizes) | ProduceResults, EagerAggregation, Expand | `results/scale.json` |
| Serve resident memory at 16330 spans | 98052 kB | `results/scale.json` |
| Serve resident memory at 1633 spans | 35732 kB | `results/scale.json` |
| Build wall time, 16330 spans | 22.73 s | `results/scale.json` |
| Build wall time, 1633 spans | 2.024 s | `results/scale.json` |
| 22-span fixture guardrail p95 | 2.308 ms | `results/guardrail_latency.json` |
| Bounded memory-exhaustion outcome | completed (16330-span ingest finished inside a 2147483648-byte address-space cap in 24.42 s) | `results/exhaustion.json` |

## Narrowed claims

- The guardrail access path uses the composite `span_guardrail` index
  (`NodeIndexSeek`) at both measured sizes, so the OD-009 narrowing fallback
  is not needed at the measured scale.
- The window query scans with `Expand` rather than seeking; that is the
  recorded answer for both measured sizes, not a defect.
- The unindexed access path is an untested product decision beyond the
  recorded fixture scale (OD-005). No claim is made about performance without
  the composite indexes.
- The memory-exhaustion outcome is `completed` at the tested cap: the engine
  did not hit memory pressure for the measured size inside 2 GiB of address
  space. Its response to actual exhaustion remains UNTESTED; the outcome is
  recorded, not asserted.

## Untested and outside the claimed scope

- The 163300-span size (100x) is untested and outside the claimed scope.
- The 100x RAM load is untested and outside the claimed scope.
- No store size other than 1633 spans and 16330 spans is measured. The
  22-span fixture is measured for guardrail latency only
  (`results/guardrail_latency.json`).
