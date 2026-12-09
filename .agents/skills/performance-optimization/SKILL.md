---
name: performance-optimization
description: Diagnose and improve measured latency, resource, rendering, query or throughput problems against an actual performance requirement; skip speculative optimization.
---

# Performance optimization

Read the affected section of [measurement and optimization](references/measurement-and-patterns.md).
Freeze the primary metric, representative input/environment, budget and success
threshold before a change. Profile the actual bottleneck, change one causal area,
then repeat the same measurement and compare against variance and correctness.

Keep an optimization only when it buys a measurable required improvement without
breaking protected behavior. Remove your ineffective experiment, preserving user
work; retain the attempt and result in the existing evidence so it is not retried
blindly. Use current project tools and due checks, without installing a stack,
adding a permanent benchmark service or inventing production data. Field effects
and synthetic proof remain different claims.
