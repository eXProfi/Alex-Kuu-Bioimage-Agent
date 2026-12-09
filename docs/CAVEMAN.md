# Caveman response skill

This template bundles the native English `caveman` response skill from
[JuliusBrussee/caveman](https://github.com/JuliusBrussee/caveman). By default,
the lead and worker use it only for routine conversation while implementing
code, such as a short update about an edit in progress. Read the
[bundled skill](../.agents/skills/caveman/SKILL.md) once when that default applies
or the user explicitly requests it.

Use ordinary, complete prose for discovery, visual design, UX flows,
specification writing, task decomposition, review and delivery. Use that same
style for all durable artifacts, including project documents, worker packets,
decision records and code comments. A developer writing an implementation
update and then explaining a design decision switches style for the explanation,
even within the same turn.

Re-evaluate the default when the work changes phase. Its activation ends
automatically when routine code implementation conversation ends. An explicit
user style request takes precedence within its stated scope. After `normal mode`
or `stop caveman`, use ordinary prose throughout the conversation, including
subsequent implementation work, until the user requests another change.

This routing installs no hooks or global changes. In Claude Code, the project
pointer `.claude/skills/caveman/SKILL.md` makes the bundled skill invocable as
`/caveman`. It also
does not establish tracked host mode. For a status request, report the mode
actually followed before that request, or an available host-provided status,
under the upstream skill's rules. Never infer active mode from the configured
default or the presence of skill files. A status request alone is not activation.

The skill reduces conversational filler while preserving technical facts,
commands, paths, errors and the user's requested language. Persisted code,
documentation, comments and other artifacts still use ordinary clear English.
Safety, correctness, exact payloads and complete evidence take priority over
brevity; requirements must remain clear rather than cryptic. The skill does not
compress tool output, replace Headroom, install an MCP server or change the
development workflow. The upstream `ultracave` and `megacave` variants and
their aliases require separate installation and are not bundled here.

## Source and license

The initial source is Caveman 4.1.0 repository main at exact commit
`b4ee71d557d96e3cbc14f88fa6e953a1362865f5`, observed on 2026-11-15
in Europe/Kyiv (2026-11-14 UTC). This is a main-branch commit after the 4.1.0
release, not a claim that the commit is the release tag.

The upstream skill is preserved byte for byte at
`.agents/skills/caveman/SKILL.md`. Its SHA-256, immutable source URL, exact commit
and review scope are recorded in
[UPSTREAM.json](../third_party/caveman/UPSTREAM.json). Only the skill and its
license/attribution files are bundled. The upstream repository, runtime,
binaries, telemetry, installer and development fixtures are excluded.

Caveman 3.0.0 and later use Apache 2.0. The upstream Apache license, earlier
MIT notice, `NOTICE` and licensing explanation are retained verbatim under
`third_party/caveman/`. These files describe the whole upstream repository;
references to runtime components do not mean those components are included.
The Caveman name remains an upstream trademark.

## Check and update

Run from the project root with Python 3.10 or later:

```text
python scripts/update_caveman.py --offline
python scripts/update_caveman.py --check
```

The first command checks the installed SHA-256 values without network access.
The second also checks the current official main-branch commit. Both are read
only; no update runs during ordinary project startup.

Review the upstream skill and license changes before explicitly choosing an
exact commit returned by the check:

```text
python scripts/update_caveman.py --update --commit EXACT_40_CHARACTER_COMMIT
python scripts/update_caveman.py --offline
python -m unittest discover -s tests -p test_caveman_update.py
```

The updater downloads only an allowlist of text files from immutable commit
URLs into an external system temporary directory. It checks the native skill
identity, UTF-8 text, size bounds, path boundaries and unchanged Apache license
before replacing anything. It never executes upstream code. SHA-256 records
detect later local changes; they are not a signature or independent proof of
upstream authorship. HTTPS and the explicitly selected Git commit remain the
source trust boundary.

Local modifications or missing files stop an update. Only an explicit
`--force` permits replacement; previous files are backed up outside the
project, and the command prints that path on success. Ordinary replacement
errors trigger rollback. A process kill or power loss between file replacements
can leave a mixed bundle: the offline check detects it and the external backup
supports recovery. Commit or back up your project before maintenance.

A different commit is always marked `unreviewed`; the previous
`reviewed_commit` stays in provenance. The updater does not infer a new release
number or claim a source review. After a real review, update the review fields
and version deliberately. If the Apache license changes, the updater stops
even with `--force`; review the licensing and updater together before proceeding.

The upstream installer and runtime have wider update mechanisms described in
[the official guide](https://github.com/JuliusBrussee/caveman/blob/main/docs/technical/install-and-update.md).
They can change user settings or install global tooling. They are separate
from this template's local skill bundle and are not run by its updater.
