# Performance baseline and recovery runbook

Use only when real measurements or operational/recovery obligations exist.
Persist the resulting note under `knowledge/` or an existing canonical plan;
large original logs belong in the approved artifact location.

## Performance measurement

- Date, owner, outcome/workflow, requirement and baseline identity:
- Hardware, OS, runtime/toolchain, build revision/profile/configuration:
- Dataset/fixture identity, mutable state, warm/cold and repeat/seed protocol:
- Exact command, metric/units, target, sample/window and stopping criterion:
- Baseline and candidate results, variability, raw artifact and failures:
- Like-for-like comparison, resource/cost/quality guardrails and limitations:
- Decision, regression implications and next verification/recheck trigger:

Do not claim optimization without measured evidence. Missing data is unknown,
not zero. A local microbenchmark does not prove end-to-end user latency or load.

## Operational / restore runbook

- Owner, distribution profile, affected service/data and authorized scope:
- Detection: real health/readiness/failure signals, correlation and thresholds:
- Prerequisites, exact fixture/target identity and protected resources:
- Backup scope/identity/integrity, retention/access/encryption when applicable:
- Recovery point/time objectives and permitted data/compatibility loss:
- Bounded diagnostic and safe recovery/rollback/forward-recovery actions:
- Stop/escalation conditions; external owner, next safe action and retry signal:
- Isolated rehearsal: exact commands, actual result, restored integrity/consumer
  evidence, duration and known limits:
- Version/update/compatibility assumptions and recheck trigger:

A backup file without restore/integrity proof is not recovery acceptance. A local
rehearsal does not authorize deployment or production mutation. Autonomous retry
needs explicit bounds and ownership; preserve originals and unrelated processes.
