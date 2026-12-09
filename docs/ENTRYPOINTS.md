# Runnable entrypoints

Deliver and exercise native entrypoints in the first runnable product slice,
not at final packaging. The template reference is not a product exemption.

| Target | Required entrypoints |
|---|---|
| Windows | Root `build.bat`, `run.bat`; `run-mcp.bat` unless run starts MCP; `train.bat` when model training exists. |
| POSIX | Working build/run/MCP shell scripts or equivalent native commands; training entrypoint when applicable. |
| Library/container/mobile/embedded | Native build and real consumer/example or safe supported emulator/device path, plus genuine MCP companion/bridge. |

`docs/project-entrypoints.json` maps reviewed native argv to launchers. Replace
`kind: template-reference` with `kind: product`, select embedded/separate MCP and
provide applicable commands when implementing a product. Do not retain
`mcp.mode: none` to bypass a real product requirement.

```powershell
python scripts/project_entrypoints.py generate
python scripts/project_entrypoints.py check
```

The stdlib-only generator is not a runtime dispatcher. `{root}` at the start of
an argument resolves to the project root; `{python}` selects local venv Python
or an available interpreter. Other stacks call native tools directly. Use
`batch: true` for BAT/CMD programs such as `npm.cmd`; `forward_args` passes `%*`.

## UI localization

Every product manifest declares `ui`. Use `"ui": null` for a headless product
and the following shape for a product with a desktop or web interface.

```json
"ui": {
  "base_locale": "en",
  "catalogs": {
    "en": "locales/en.json",
    "ru": "locales/ru.json"
  },
  "catalog_check": {
    "argv": ["node", "{root}scripts/check-catalogs.mjs"],
    "batch": false,
    "forward_args": false
  }
}
```

Use actual files and a real check from the chosen stack. `catalogs` maps complete
host catalog sources by locale tag. Declare the base and at least one English
and one Russian catalog. Regional tags such as `en-GB` and `ru-RU` are valid
locale choices. Use portable, ASCII project-relative filenames in the manifest,
with UTF-8 or the native catalog encoding for their contents. Feature catalog
ownership remains in the [localization profile](contracts/LOCALIZATION_PROFILE.md).

`generate` and `check` verify declarations and the source files. Generated
`build.bat` checks that the declared catalogs are present and runs
`catalog_check` before the build command. It propagates failure and skips the
build if that check fails. Use the same check in maintained native/CI build
entrypoints. The check uses the actual catalog parser, checks complete
base-key and argument parity for shell and implemented features, and rejects
missing or empty messages. First-frame locale selection, switching and packaged
resources require the runtime evidence in [DoD](DoD.md).

## Launch behavior

The manifest is reviewed executable configuration, not untrusted data. Use
argv without shell expressions, pipes/metacharacters, secrets or private
absolute paths. Put complex steps in reviewed native scripts. Inspect existing
launchers before `--replace`; do not overwrite unrelated commands or delete
conditional launchers merely to satisfy validation.

Windows adapters anchor to `%~dp0`, quote paths, restore cwd, `call` BAT/CMD and
propagate exact exit codes. Test from another cwd and a path containing spaces
and Unicode, including meaningful arguments and failure behavior. Run must
build missing outputs or give an exact corrective command; echo-only stubs,
mandatory pauses and unnecessary administrator rights are invalid.

For web, bind the intended interface, expose a readiness URL, open the browser
only after readiness and support `--no-browser` when appropriate. Serve only
public artifacts, never repository credentials/source by accident. Handle port
collisions explicitly and shut down only processes owned by this run. Preserve
Ctrl+C/shutdown behavior. MCP records actual client args/env/cwd and standard
initialize/list/call proof; native products need no browser launcher.
