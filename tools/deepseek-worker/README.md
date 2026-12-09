# Optional reviewed API-worker bundle

This inactive bundle preserves the supervised DeepSeek Coding Worker MCP
**0.8.3** from the full-v8 donor. It is a development backend, independent of the
product stack and mandatory product MCP. Native English workers remain the
default. Source disclosure, paid provider requests, local candidate execution
and parallel work require their actual scoped grant.

The immutable wheel is the accepted customized implementation based on
[arizen-dev/deepseek-mcp](https://github.com/arizen-dev/deepseek-mcp), under MIT.
LICENSE and wheel notices are retained. Do not replace this build with a
similarly named public package or an upstream checkout. No API credentials,
sessions, tokenizer assets or model weights are distributed. The optional
runtime requires Python 3.12+ and separately locked dependencies; core template
tooling remains Python 3.10+ with its normal validation dependency.

manifest.json verifies the wheel, dependency lock and project-scoped launcher.
Wheel SHA-256 remains
`e7060998e99687cee4385a35c9df34e12c63d2bcda277d8815603661956865e2`.
Original lock SHA-256 was
`09e00cba233f3296c96caa4459f6e7138fd2a235fdc5317e224d92f41388465e`.
One inert export-command comment lost its historical absolute source path;
all dependency pins, hashes, markers and bytes after that comment are unchanged.
The adapted launcher preserves explicit model/reasoning and defaults only local
session identity/data placement. Current lock/launcher hashes live in the
manifest; original lock/launcher byte identity is not claimed.

`python scripts/setup_deepseek_worker.py` only verifies the bundle. Explicit
installation, inactive local fragment generation, no-provider protocol proof,
packet preparation, reviewed apply and evidence limits are described in
[DEEPSEEK_WORKER](../../docs/DEEPSEEK_WORKER.md). The helper never edits user/global
host configuration or installs on startup. Offline contract/protocol proof is
separate from real provider-generation acceptance.
