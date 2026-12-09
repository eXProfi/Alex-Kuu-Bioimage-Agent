"""Start the explicitly selected API worker with project-scoped sessions.

Model, reasoning effort and completion budgets remain operator/provider inputs;
this adapter must not silently replace them with template policy defaults.
"""

import hashlib
import os
from pathlib import Path

# CRITICAL: the global Codex entry follows the target workspace, not the MCP's
# source checkout. Explicit namespace overrides remain an operator decision.
identity = os.path.normcase(str(Path.cwd().resolve())).encode("utf-8")
os.environ.setdefault("DEEPSEEK_SESSION_NAMESPACE", "project-" + hashlib.sha256(identity).hexdigest()[:20])
os.environ.setdefault("DEEPSEEK_DATA_DIR", str(Path.cwd().resolve() / ".agent/deepseek/data"))
from deepseek_mcp.server import main

main()
