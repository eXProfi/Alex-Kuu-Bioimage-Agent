---
name: headroom
description: Compress bulky transient logs, JSON, inventories or diagnostics only after narrowing and with original evidence available for focused retrieval.
---

# Headroom

Follow [TOOLS](../../../docs/TOOLS.md#headroom-for-bulky-transient-output).
Bound the producer first. Preserve the original, range/truncation information
and retrieval handle. Verify actual first-use compression/retrieval behavior;
retrieve a necessary omitted range before relying on an exact conclusion.
Missing/expired hashes and textual errors remain failures even if `isError`
is false. A cached snapshot is not current source or durable project memory.

Do not compress exact source being edited, specifications, active task contracts,
schemas, migrations, security/release/numerical evidence or secrets. Do not
reconstruct a whole compressed response by repeated chunks, encoding or recursive
retrieval. Narrow and reopen only the decisive original range. Install no proxy,
gateway, model or memory extra. Compression statistics do not measure context
usage or prove token savings. Unavailable compression gets bounded native output.
