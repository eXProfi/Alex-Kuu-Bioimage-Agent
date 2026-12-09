# Native module reference

Run `python -m examples.text_app "  Modular   project  "` from the repository root.
The document module owns text and revision; statistics reads a snapshot through
its declared service. One composition root wires modules to one typed bus.
Features import public contracts, never sibling implementations or the host.

The result counts Unicode code points, whitespace-separated words (`str.split`),
and lines (`str.splitlines`, zero for empty text), and includes source revision.
These are deliberately precise counting semantics, not linguistic analysis.

Public Python types live in `contracts/__init__.py`. Composition and wire schemas
live in `contracts/composition.json` and `contracts/domain-schemas.json`. Schema
resolution is local; remote references are rejected. The host validates composition
before starting explicitly registered factories. Startup follows dependencies;
failure rolls back in reverse order, including the failed starter. Close is
idempotent. Caller grants come from the trusted shell, never the payload. Queries
cannot dispatch commands. Requests and responses are copied and validated.

This complete reference supports trusted synchronous Python modules and sequential
calls on one thread, with stable `BusError.code` errors. It has no network,
background jobs, UI, persistence, event delivery, cancellation or hard deadlines.
Python attribute visibility is not a security sandbox. Untrusted or long-running
handlers require a separately implemented isolation profile.

Limits: input/output JSON 256 KiB; nesting depth 32; 100,000 nodes; text 65,536
code points; call depth 32. Exceeding a limit fails explicitly. Only the trusted
shell can change root policy.

The reference demonstrates the native profile. It is neither the complete
`modular-app/1` wire host nor a product MCP server. A future product selects its
stack and implements real UI/MCP, permissions, lifecycle and deployment boundaries
from its specification; copying this CLI does not prove them.
