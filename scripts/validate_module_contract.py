'''Development checker for the modular-app portable connection profile v1.'''

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any

MAX_DIAGNOSTICS = 8
MAX_DIAGNOSTIC_CHARS = 360
MAX_DEPTH = 64
DEFAULT_MAX_BYTES = 1048576
MAX_SAFE_INTEGER = 9007199254740991
SCHEMA_PATH = Path(__file__).resolve().parent.parent / 'docs' / 'contracts' / 'module-contract-v1.schema.json'
ERROR_SCHEMA = 'urn:modular-app:error:1'
PRESENTATION_SCHEMA = 'urn:modular-app:presentation:1'
PRESENTATION_STREAM = 'host.presentation'
INVALIDATED_SCHEMA = 'urn:modular-app:observe:invalidated:1'

CORE_OPERATIONS = {
    'host.handshake': {
        'input_schema': 'urn:modular-app:handshake:input:1',
        'input_def': 'handshakeRequest',
        'output_schema': 'urn:modular-app:handshake:output:1',
        'output_def': 'handshakeResult',
    },
    'host.observe': {
        'input_schema': 'urn:modular-app:observe:input:1',
        'input_def': 'observeRequest',
        'output_schema': 'urn:modular-app:observe:output:1',
        'output_def': 'observeResult',
    },
    'host.observe.resume': {
        'input_schema': 'urn:modular-app:observe:resume:1',
        'input_def': 'observeResume',
        'output_schema': 'urn:modular-app:ack:1',
        'output_def': 'ack',
    },
    'host.observe.close': {
        'input_schema': 'urn:modular-app:observe:close:1',
        'input_def': 'observeClose',
        'output_schema': 'urn:modular-app:ack:1',
        'output_def': 'ack',
    },
    'host.cancel': {
        'input_schema': 'urn:modular-app:cancel:input:1',
        'input_def': 'cancelRequest',
        'output_schema': 'urn:modular-app:cancel:output:1',
        'output_def': 'cancelResult',
    },
}

_KINDS = ('manifest', 'message', 'presentation', 'ui-manifest', 'ui-presentation', 'composition')


class _OperationalError(ValueError):
    pass


class _DependencyError(_OperationalError):
    pass


def _clip(value: Any, limit: int = MAX_DIAGNOSTIC_CHARS) -> str:
    text = ' '.join(str(value).splitlines())
    if len(text) <= limit:
        return text
    return text[:max(0, limit - 3)] + '...'


def _finish(errors: list[str]) -> list[str]:
    unique = []
    seen = set()
    for error in errors:
        text = _clip(error)
        if text and text not in seen:
            seen.add(text)
            unique.append(text)
        if len(unique) >= MAX_DIAGNOSTICS:
            break
    return unique


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON object key {key!r}')
        result[key] = value
    return result


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError('non-finite JSON number is not allowed')
    return value


def _reject_constant(text: str) -> None:
    raise ValueError(f'non-finite JSON constant {text!r} is not allowed')


def _read_bounded(path: Any, max_bytes: int) -> bytes:
    if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes < 0:
        raise ValueError('max_bytes must be a non-negative integer')
    try:
        with open(path, 'rb') as handle:
            data = handle.read(max_bytes + 1)
    except OSError as exc:
        raise _OperationalError(f'cannot read {path}: {exc}') from exc
    if len(data) > max_bytes:
        raise ValueError(f'{path}: input exceeds {max_bytes} bytes')
    return data


def load_document(path: Any, max_bytes: int = DEFAULT_MAX_BYTES) -> Any:
    data = _read_bounded(path, max_bytes)
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValueError(f'{path}: input is not valid UTF-8: {exc}') from exc
    try:
        document = json.loads(
            text,
            object_pairs_hook=_no_duplicate_keys,
            parse_float=_finite_float,
            parse_constant=_reject_constant,
        )
    except RecursionError as exc:
        raise ValueError(f'{path}: JSON nesting is too deep') from exc
    except ValueError as exc:
        raise ValueError(f'{path}: invalid JSON: {exc}') from exc
    value_error = _portable_value_error(document)
    if value_error:
        raise ValueError(f'{path}: {value_error}')
    return document


_SCHEMA: Any = None
_VALIDATORS: dict[str, Any] = {}


def _load_schema() -> dict[str, Any]:
    global _SCHEMA
    if _SCHEMA is None:
        try:
            schema = load_document(SCHEMA_PATH)
        except _OperationalError:
            raise
        except ValueError as exc:
            raise _OperationalError(f'contract schema is invalid: {_clip(exc)}') from exc
        if not isinstance(schema, dict) or not isinstance(schema.get('$defs'), dict):
            raise _OperationalError('contract schema does not contain $defs')
        _SCHEMA = schema
    return _SCHEMA


def _get_validator(def_name: str) -> Any:
    if def_name in _VALIDATORS:
        return _VALIDATORS[def_name]
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:
        raise _DependencyError('jsonschema is required for contract validation; install the development dependency jsonschema') from exc
    schema = _load_schema()
    defs = schema['$defs']
    if def_name not in defs:
        raise _OperationalError(f'contract schema has no $defs/{def_name}')
    root = {
        '$schema': 'https://json-schema.org/draft/2020-12/schema',
        '$ref': f'#/$defs/{def_name}',
        '$defs': defs,
    }
    try:
        validator = Draft202012Validator(root)
    except Exception as exc:
        raise _OperationalError(f'cannot prepare contract validator for {def_name}: {_clip(exc)}') from exc
    _VALIDATORS[def_name] = validator
    return validator


def _path_text(path: Any) -> str:
    parts = ['$']
    for piece in path:
        if isinstance(piece, int):
            parts.append(f'[{piece}]')
        else:
            parts.append(f'.{piece}')
    return ''.join(parts)


def _schema_errors(def_name, document, label=None):
    validator = _get_validator(def_name)
    try:
        errors = list(validator.iter_errors(document))
    except Exception as exc:
        raise _OperationalError(f'cannot validate {def_name}: {_clip(exc)}') from exc
    prefix = f'{label}: ' if label else ''
    return [f'{prefix}{_path_text(error.absolute_path)}: {error.message}' for error in errors]


def _in_namespace(value, base):
    return isinstance(value, str) and isinstance(base, str) and (value == base or value.startswith(base + '.'))


def _manifest_semantics(manifest):
    errors = []
    host_api = manifest.get('host_api')
    if isinstance(host_api, dict):
        low = host_api.get('min_minor')
        high = host_api.get('max_minor')
        if isinstance(low, int) and isinstance(high, int) and low > high:
            errors.append('manifest: host_api.min_minor must be <= host_api.max_minor')
    app_id = manifest.get('id')
    if isinstance(app_id, str) and (app_id == 'host' or app_id.startswith('host.')):
        errors.append('manifest: id must not be in the reserved host.* namespace')
    for field in ('provides', 'requires', 'operations', 'events'):
        items = manifest.get(field)
        if not isinstance(items, list):
            continue
        ids = [item.get('id') for item in items if isinstance(item, dict) and isinstance(item.get('id'), str)]
        for duplicate, count in Counter(ids).items():
            if count > 1:
                errors.append(f'manifest: duplicate {field} id {duplicate!r}')
    if isinstance(app_id, str):
        for field in ('provides', 'operations', 'events'):
            items = manifest.get(field)
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                item_id = item.get('id')
                if isinstance(item_id, str) and not _in_namespace(item_id, app_id):
                    errors.append(f'manifest: {field} id {item_id!r} is outside namespace {app_id!r}')
    permissions = manifest.get('permissions')
    granted = {item for item in permissions if isinstance(item, str)} if isinstance(permissions, list) else set()
    operations = manifest.get('operations')
    if isinstance(operations, list):
        for operation in operations:
            if not isinstance(operation, dict):
                continue
            op_id = operation.get('id')
            required = operation.get('required_grants')
            if isinstance(required, list):
                for grant in required:
                    if isinstance(grant, str) and grant not in granted:
                        errors.append(f'manifest: operation {op_id!r} requires grant {grant!r} that is not in permissions')
    return errors


def _observe_result_semantics(payload):
    if payload.get('snapshot_schema') != PRESENTATION_SCHEMA:
        return []
    snapshot = payload.get('snapshot')
    cursor = payload.get('cursor')
    errors = _schema_errors('presentation', snapshot, 'host.observe snapshot')
    if not isinstance(cursor, dict):
        errors.append('host.observe: presentation snapshot requires a cursor')
        return errors
    if cursor.get('stream') != PRESENTATION_STREAM:
        errors.append('host.observe: presentation snapshot cursor.stream must be host.presentation')
    if isinstance(snapshot, dict):
        if snapshot.get('epoch') != cursor.get('epoch'):
            errors.append('host.observe: snapshot epoch does not match cursor epoch')
        if snapshot.get('revision') != cursor.get('revision'):
            errors.append('host.observe: snapshot revision does not match cursor revision')
    return errors


def _presentation_event(message):
    errors = []
    kind = message.get('kind')
    schema = message.get('schema')
    payload = message.get('payload')
    if kind != 'event':
        errors.append('host.presentation.changed must be an event')
    if schema != PRESENTATION_SCHEMA:
        errors.append(f'host.presentation.changed must use schema {PRESENTATION_SCHEMA}')
    else:
        errors.extend(_schema_errors('presentation', payload, 'host.presentation.changed payload'))
    state = message.get('state')
    if not isinstance(state, dict):
        errors.append('host.presentation.changed requires state')
    else:
        if state.get('stream') != PRESENTATION_STREAM:
            errors.append('host.presentation.changed state.stream must be host.presentation')
        if isinstance(payload, dict):
            if payload.get('epoch') != state.get('epoch'):
                errors.append('host.presentation.changed payload epoch does not match state epoch')
            if payload.get('revision') != state.get('revision'):
                errors.append('host.presentation.changed payload revision does not match state revision')
    if not isinstance(message.get('subscription_id'), str):
        errors.append('host.presentation.changed requires subscription_id')
    return errors


def _invalidated_event(message):
    errors = []
    if message.get('kind') != 'event':
        errors.append('host.observe.invalidated must be an event')
    if message.get('schema') != INVALIDATED_SCHEMA:
        errors.append(f'host.observe.invalidated must use schema {INVALIDATED_SCHEMA}')
    else:
        errors.extend(_schema_errors('observeInvalidated', message.get('payload'), 'host.observe.invalidated payload'))
    return errors


def _core_operation(name, message):
    spec = CORE_OPERATIONS[name]
    kind = message.get('kind')
    schema = message.get('schema')
    payload = message.get('payload')
    errors = []
    if kind == 'command':
        expected = spec['input_schema']
        if schema != expected:
            errors.append(f'{name}: command must use schema {expected}')
        else:
            errors.extend(_schema_errors(spec['input_def'], payload, f'{name} payload'))
            if name == 'host.handshake' and isinstance(payload, dict):
                embedded = payload.get('manifest')
                if isinstance(embedded, dict):
                    errors.extend(_manifest_semantics(embedded))
    elif kind == 'result':
        expected = spec['output_schema']
        if schema != expected:
            errors.append(f'{name}: result must use schema {expected}')
        else:
            errors.extend(_schema_errors(spec['output_def'], payload, f'{name} payload'))
            if name == 'host.observe' and isinstance(payload, dict):
                errors.extend(_observe_result_semantics(payload))
    else:
        errors.append(f'{name}: expected command request or result reply, got kind {kind!r}')
    return errors


def _message_semantics(message):
    name = message.get('name')
    if not isinstance(name, str):
        return []
    if message.get('kind') == 'error':
        if message.get('schema') != ERROR_SCHEMA:
            return [f'{name}: error replies must use the canonical error schema']
        return []
    if name in CORE_OPERATIONS:
        return _core_operation(name, message)
    if name == 'host.presentation.changed':
        return _presentation_event(message)
    if name == 'host.observe.invalidated':
        return _invalidated_event(message)
    return []


def _portable_value_error(document):
    """Reject non-JSON Python values too; callers may bypass the file loader."""
    stack = [(document, 0)]
    visited = 0
    while stack:
        value, depth = stack.pop()
        visited += 1
        # CRITICAL: bound cycles/deep or aliased native input before schema traversal.
        # These are development-checker budgets, not a product's transport policy.
        if depth > MAX_DEPTH or visited > 100000:
            return 'input exceeds the checker depth/node budget'
        if isinstance(value, dict):
            if any(not isinstance(key, str) for key in value):
                return 'JSON object keys must be strings'
            stack.extend((item, depth + 1) for item in value.values())
        elif isinstance(value, list):
            stack.extend((item, depth + 1) for item in value)
        elif isinstance(value, float) and not math.isfinite(value):
            return 'nonfinite numbers are not portable JSON values'
        elif type(value) is int and not -MAX_SAFE_INTEGER <= value <= MAX_SAFE_INTEGER:
            return 'integers outside the JavaScript safe range require schema-declared decimal strings'
        elif value is not None and not isinstance(value, (str, int, float, bool)):
            return 'input contains a non-JSON value'
    return None


def _ui_errors(definition, value):
    """Use the two approved local schemas; unknown references cannot fetch a URL."""
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource

    ui_schema = load_document(SCHEMA_PATH.with_name('ui-module-v1.schema.json'))
    core = _load_schema()
    registry = Registry().with_resources((
        (core['$id'], Resource.from_contents(core)),
        (ui_schema['$id'], Resource.from_contents(ui_schema)),
    ))
    validator = Draft202012Validator({**ui_schema, '$ref': '#/$defs/' + definition}, registry=registry)
    errors = []
    for error in validator.iter_errors(value):
        errors.append('UI profile: ' + _clip(error.message))
        if len(errors) >= MAX_DIAGNOSTICS:
            break
    return errors


def _ui_manifest_errors(document):
    """Check owned view IDs, layout constraints and catalog registration together."""
    errors = _schema_errors('manifest', document) + _ui_errors('uiManifest', document)
    if errors:
        return errors
    errors.extend(_manifest_semantics(document))
    namespace = document['id']
    extensions = document.get('extensions', {})
    message_namespaces = [namespace] + extensions.get('modular.i18n', {}).get('shared_namespaces', [])
    ui = extensions.get('modular.ui', {})
    if ui and document['presentation'] == 'none':
        errors.append('headless module cannot declare visible UI contributions')
    views, actions = ui.get('views', []), ui.get('actions', [])
    for records, label in ((views, 'view'), (actions, 'action')):
        ids = [item['id'] for item in records]
        if len(ids) != len(set(ids)):
            errors.append(f'duplicate UI {label} ID')
        for item in records:
            for field in ('id', 'title_key', 'label_key', 'tooltip_key'):
                allowed = [namespace] if field == 'id' else message_namespaces
                if field in item and not any(item[field].startswith(prefix + '.') for prefix in allowed):
                    errors.append(f'UI {field} must belong to module namespace')
    for view in views:
        low, high = view['min_size'], view.get('max_size', {})
        preferred = view.get('preferred_size', low)
        for axis in ('width', 'height'):
            if preferred[axis] < low[axis] or high.get(axis, float('inf')) < preferred[axis]:
                errors.append(f'view {view["id"]}: invalid {axis} constraints')
    local_commands = {item['id'] for item in document['operations'] if item['kind'] == 'command'}
    for action in actions:
        command = action['command']
        if _in_namespace(command, namespace) and command not in local_commands:
            errors.append(f'action {action["id"]}: unknown local command {command}')
        if 'view_id' in action and action['view_id'] not in {view['id'] for view in views}:
            errors.append(f'action {action["id"]}: unknown view_id')
    localization = extensions.get('modular.i18n')
    if localization:
        if localization['namespace'] != namespace:
            errors.append('localization namespace must equal module ID')
        catalogs = {entry['locale'].casefold(): entry for entry in localization['catalogs']}
        if len(catalogs) != len(localization['catalogs']):
            errors.append('duplicate catalog locale')
        base = catalogs.get(localization['base_locale'].casefold())
        if base is None or base['status'] != 'complete':
            errors.append('base locale must have a declared complete catalog')
    return errors


def validate_ui_package(document, package_root):
    """Check real catalog files; native message syntax and UI behavior stay separate."""
    errors = validate_contract('ui-manifest', document)
    if errors:
        return errors
    localization = document.get('extensions', {}).get('modular.i18n')
    if not localization:
        return []
    root = Path(package_root).resolve()
    loaded = {}
    for catalog in localization['catalogs']:
        path = (root / catalog['resource']).resolve()
        # CRITICAL: a catalog resource must remain in its package even through a symlink.
        if not path.is_relative_to(root):
            errors.append('catalog resource escapes its package')
            continue
        try:
            if localization['format'] in ('json', 'icu-json'):
                value = load_document(path)
                catalog_errors = _ui_errors('catalog', value)
                if not catalog_errors:
                    if any(not key.startswith(document['id'] + '.') for key in value):
                        catalog_errors.append('catalog key outside module namespace')
                    loaded[catalog['locale'].casefold()] = set(value)
                errors.extend(catalog_errors)
            elif not _read_bounded(path, DEFAULT_MAX_BYTES).strip():
                errors.append(f'empty catalog resource: {catalog["resource"]}')
        except (OSError, ValueError) as exc:
            errors.append(_clip(exc))
    base_keys = loaded.get(localization['base_locale'].casefold(), set())
    ui = document.get('extensions', {}).get('modular.ui', {})
    required_keys = {view['title_key'] for view in ui.get('views', [])}
    for action in ui.get('actions', []):
        required_keys.add(action['label_key'])
        if 'tooltip_key' in action:
            required_keys.add(action['tooltip_key'])
    owned_keys = {key for key in required_keys if key.startswith(document['id'] + '.')}
    if loaded and not owned_keys.issubset(base_keys):
        errors.append('base catalog is missing UI contribution label/title keys')
    for catalog in localization['catalogs']:
        keys = loaded.get(catalog['locale'].casefold())
        if keys is not None and catalog['status'] == 'complete' and keys != base_keys:
            errors.append(f'complete catalog key set differs from base: {catalog["locale"]}')
    return _finish(errors)


def _composition_errors(document):
    """Reject incompatible declared assemblies without importing module code.

    This is a development preflight for the existing connection contract, not
    a second service registry. Grants, factories and effects stay with the host.
    """
    errors = _schema_errors('composition', document)
    if errors:
        return errors
    host_api = document['host_api']
    if host_api['min_minor'] > host_api['max_minor']:
        errors.append('composition: invalid host API minor interval')
    modules = document['modules']
    module_ids = [module['id'] for module in modules]
    if len(set(module_ids)) != len(module_ids):
        errors.append('composition: duplicate module ID')
    for module in modules:
        extensions = module.get('extensions', {})
        visible = module['presentation'] != 'none' or any(
            name in extensions for name in ('modular.ui', 'modular.i18n'))
        problems = _ui_manifest_errors(module) if visible else _manifest_semantics(module)
        errors.extend(f'{module["id"]}: {problem}' for problem in problems)
    if errors:
        return errors

    providers = {}
    commands = {}
    registered_operations = set()
    registered_events = set()
    for owner, services, operations in [
        ('$host', document['host_services'], document.get('host_operations', [])),
        *((module['id'], module['provides'], module['operations']) for module in modules),
    ]:
        for service in services:
            service_id = service['id']
            if owner == '$host' and not service_id.startswith('host.'):
                errors.append(f'host service outside host namespace: {service_id}')
            if service_id in providers:
                errors.append(f'duplicate service provider: {service_id}')
            providers[service_id] = (owner, service)
        operation_ids = [operation['id'] for operation in operations]
        if len(set(operation_ids)) != len(operation_ids):
            errors.append(f'{owner}: duplicate operation ID')
        for operation in operations:
            if operation['id'] in registered_operations:
                errors.append(f'duplicate registered operation ID: {operation["id"]}')
            registered_operations.add(operation['id'])
            if owner == '$host' and not operation['id'].startswith('host.'):
                errors.append(f'host operation outside host namespace: {operation["id"]}')
            if operation['kind'] == 'command':
                commands[operation['id']] = owner
    for module in modules:
        for event in module['events']:
            if event['id'] in registered_events:
                errors.append(f'duplicate registered event ID: {event["id"]}')
            registered_events.add(event['id'])
    if errors:
        return errors

    dependencies = {module_id: set() for module_id in module_ids}
    for module in modules:
        module_id, required_api = module['id'], module['host_api']
        bound_owners = {'$host', module_id}
        if (host_api['major'] != required_api['major'] or
                max(host_api['min_minor'], required_api['min_minor']) >
                min(host_api['max_minor'], required_api['max_minor'])):
            errors.append(f'{module_id}: incompatible host API interval')
        for requirement in module['requires']:
            provider = providers.get(requirement['id'])
            compatible = provider is not None and (
                provider[1]['major'] == requirement['major'] and
                provider[1]['minor'] >= requirement['min_minor'])
            if not compatible:
                if not requirement['optional']:
                    errors.append(f'{module_id}: unavailable required service {requirement["id"]}')
                continue
            if provider[0] != '$host':
                dependencies[module_id].add(provider[0])
            bound_owners.add(provider[0])
        for action in module.get('extensions', {}).get('modular.ui', {}).get('actions', []):
            if action['command'] not in commands:
                errors.append(f'{module_id}: unregistered action command {action["command"]}')
            elif commands[action['command']] not in bound_owners:
                errors.append(f'{module_id}: action command provider needs a declared service dependency')

    # CRITICAL: never import plugins to discover dependencies. Validate data and
    # remove ready nodes iteratively; cycles (including self-links) cannot boot.
    # Negative composition tests protect both this rule and bounded traversal.
    dependents = {module_id: set() for module_id in module_ids}
    for module_id, required in dependencies.items():
        for dependency in required:
            dependents[dependency].add(module_id)
    ready = [module_id for module_id, required in dependencies.items() if not required]
    visited = set()
    while ready:
        module_id = ready.pop()
        visited.add(module_id)
        for consumer in dependents[module_id]:
            dependencies[consumer].remove(module_id)
            if not dependencies[consumer]:
                ready.append(consumer)
    if len(visited) != len(module_ids):
        errors.append('composition: dependency cycle prevents initialization')
    return errors


def _validate_contract(kind, document):
    if kind not in _KINDS:
        return [f'unknown contract kind {kind!r}; expected one of {_KINDS}']
    value_error = _portable_value_error(document)
    if value_error:
        return [value_error]
    if kind == 'composition':
        return _finish(_composition_errors(document))
    if kind == 'ui-manifest':
        return _finish(_ui_manifest_errors(document))
    if kind == 'ui-presentation':
        return _finish(_ui_errors('presentation', document))
    errors = _schema_errors(kind, document)
    if kind == 'manifest' and isinstance(document, dict):
        errors.extend(_manifest_semantics(document))
    elif kind == 'message' and isinstance(document, dict):
        errors.extend(_message_semantics(document))
        name, role = document.get('name'), document.get('kind')
        if name in CORE_OPERATIONS:
            if role == 'command' and document.get('target') != '$host':
                errors.append('core commands must target $host')
            elif role in ('result', 'error') and document.get('source') != '$host':
                errors.append('core replies must originate at $host')
        elif name in ('host.presentation.changed', 'host.observe.invalidated'):
            if document.get('source') != '$host' or document.get('target') == '*':
                errors.append('core observation events must come from $host to one subscriber')
    return _finish(errors)


def validate_contract(kind, document):
    try:
        return _validate_contract(kind, document)
    except _DependencyError as exc:
        return [f'dependency error: {_clip(exc)}']
    except _OperationalError as exc:
        return [f'operational error: {_clip(exc)}']
    except Exception as exc:
        return [f'operational error: contract checker failed: {_clip(exc)}']


def main(argv=None):
    parser = argparse.ArgumentParser(description='Validate a modular-app portable connection profile record.')
    parser.add_argument('--kind', choices=_KINDS, required=True)
    parser.add_argument('--input', required=True)
    parser.add_argument('--package-root', help='UI catalog package root; defaults to the manifest directory')
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code)
    try:
        document = load_document(args.input)
    except _OperationalError as exc:
        print(f'operational error: {_clip(exc)}', file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f'invalid input: {_clip(exc)}', file=sys.stderr)
        return 1
    try:
        errors = (_validate_contract(args.kind, document) if args.kind != 'ui-manifest'
                  else validate_ui_package(document, args.package_root or Path(args.input).resolve().parent))
    except _DependencyError as exc:
        print(f'dependency error: {_clip(exc)}', file=sys.stderr)
        return 2
    except _OperationalError as exc:
        print(f'operational error: {_clip(exc)}', file=sys.stderr)
        return 2
    except Exception as exc:
        print(f'operational error: contract checker failed: {_clip(exc)}', file=sys.stderr)
        return 2
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print(f'valid {args.kind}: portable checks passed; domain payloads, effects, authorization, '
          'native message syntax/parameters, and UI behavior were not validated.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
