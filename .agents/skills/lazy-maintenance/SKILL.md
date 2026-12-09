---
name: lazy-maintenance
description: Reduce obsolete brownfield tests, scans, fixtures, hashes and guard friction while preserving current production invariants.
---

# Lazy maintenance

Use the full method's [brownfield maintenance](../../../docs/ENGINEERING_METHOD.md#19-brownfield-maintenance-discipline)
and [verification ladder](../../../docs/ENGINEERING_METHOD.md#20-verification-ladder).
Lock acceptance/protected behavior and impact radius. For each obstructing guard,
name the current invariant and compare protection with execution, maintenance and
false-failure cost. Verify obsolescence before narrowing, removing, demoting or
moving a guard; do not distort correct production behavior for historical noise.

Choose the smallest sufficient due verification gate. Keep hygiene and artifact
hashing at L3/L4 unless a current contract needs them sooner. Preserve security,
data integrity, compatibility and meaningful regression checks. Green CI, line
coverage and test count are not independent product goals. Prove the scoped
guarantee and stop; no unrelated cleanup or unknown-data deletion.
