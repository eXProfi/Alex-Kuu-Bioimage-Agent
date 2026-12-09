"""One composition/lifecycle owner for bounded synchronous trusted-native calls.

Not a security sandbox or an implementation of the optional wire transport.
The caller supplies policy-derived grants; request payloads cannot grant rights.
"""
from __future__ import annotations

from copy import deepcopy
import json
import math
import threading

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from scripts.validate_module_contract import validate_contract
from .contracts import Binding, BusError

MAX_BYTES = 262144
MAX_DEPTH = 32
MAX_NODES = 100000


def _bounded_copy(value):
    """Validate shape before traversal/encoding; bound native cycles and aliases."""
    if type(value) is not dict:
        raise BusError('invalid_payload', 'operation payload must be a JSON object')
    stack = [(value, 0)]
    nodes = 0
    characters = 0
    while stack:
        item, depth = stack.pop()
        nodes += 1
        if nodes > MAX_NODES or depth > MAX_DEPTH:
            raise BusError('invalid_payload', 'payload depth/node budget exceeded')
        if type(item) is dict:
            if any(type(key) is not str for key in item):
                raise BusError('invalid_payload', 'JSON keys must be strings')
            if len(item) + len(stack) + nodes > MAX_NODES:
                raise BusError('invalid_payload', 'payload node budget exceeded')
            characters += sum(len(key) for key in item)
            stack.extend((child, depth + 1) for child in item.values())
        elif type(item) is list:
            if len(item) + len(stack) + nodes > MAX_NODES:
                raise BusError('invalid_payload', 'payload node budget exceeded')
            stack.extend((child, depth + 1) for child in item)
        elif type(item) is str:
            characters += len(item)
        elif type(item) is float:
            if not math.isfinite(item):
                raise BusError('invalid_payload', 'nonfinite number')
        elif item is not None and type(item) not in (str, int, bool):
            raise BusError('invalid_payload', 'non-JSON value')
        if characters > MAX_BYTES:
            raise BusError('invalid_payload', 'payload string budget exceeded')
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
    except (ValueError, UnicodeError) as exc:
        raise BusError('invalid_payload', 'payload is not portable JSON') from exc
    if len(encoded) > MAX_BYTES:
        raise BusError('invalid_payload', 'payload byte budget exceeded')
    return json.loads(encoded)


class _Context:
    def __init__(self, invoke, check_thread, owner, grants, stack, query_only):
        self._invoke, self._owner, self._grants = invoke, owner, grants
        self._stack, self._query_only = stack, query_only
        self._check_thread, self._live = check_thread, True

    def call(self, operation, payload):
        self._check_thread()
        if not self._live:
            raise BusError('expired_context', 'dependency calls belong to the current synchronous handler')
        return self._invoke(operation, payload, self._grants, self._owner,
                            self._stack, self._query_only)


class Host:
    """Single-thread/serialized owner. No async jobs, timers or event delivery."""

    def __init__(self, composition: dict, bindings: list[Binding], schemas: dict[str, dict]):
        composition, schemas = deepcopy(composition), deepcopy(schemas)
        errors = validate_contract('composition', composition)
        if errors:
            raise BusError('incompatible_composition', '; '.join(errors))
        self._order = []
        self._ready = False
        self._closed = False
        self._active = False
        self._thread = threading.get_ident()
        self._modules = {module['id']: module for module in composition['modules']}
        self._bindings = {binding.manifest['id']: binding for binding in bindings}
        if len(self._bindings) != len(bindings) or set(self._bindings) != set(self._modules):
            raise BusError('invalid_binding', 'bindings must match each declared module exactly')
        if composition['host_services'] or composition.get('host_operations'):
            raise BusError('unsupported_profile', 'this reference binds only native feature services')
        registry = Registry().with_resources((key, Resource.from_contents(value))
                                             for key, value in schemas.items())
        self._validators = {}
        for key, schema in schemas.items():
            Draft202012Validator.check_schema(schema)
            if schema.get('$id') != key or not key.startswith('urn:'):
                raise BusError('invalid_schema', 'schemas require matching canonical URN IDs')
            self._validators[key] = Draft202012Validator(schema, registry=registry)
        providers = {service['id']: module['id'] for module in self._modules.values()
                     for service in module['provides']}
        self._dependencies = {}
        self._operations = {}
        for module_id, module in self._modules.items():
            binding = self._bindings[module_id]
            if module != binding.manifest:
                raise BusError('invalid_binding', f'{module_id}: manifest differs from frozen composition')
            if module['execution'] != 'native' or module['presentation'] != 'none' or module['events']:
                raise BusError('unsupported_profile', 'reference supports headless native modules without events')
            if set(binding.handlers) != {operation['id'] for operation in module['operations']}:
                raise BusError('invalid_binding', f'{module_id}: handlers differ from declared operations')
            # Copy the public binding table so later caller mutation cannot change dispatch.
            for operation in module['operations']:
                if any(operation[key] not in schemas for key in ('input_schema', 'output_schema')):
                    raise BusError('invalid_schema', 'missing domain schema')
                handler = binding.handlers[operation['id']]
                if not callable(handler):
                    raise BusError('invalid_binding', 'operation handler is not callable')
                self._operations[operation['id']] = (module_id, operation, handler)
            # Preflight already establishes version compatibility for required services.
            # Bind optional services only when compatible, exactly as in composition validation.
            self._dependencies[module_id] = set()
            for requirement in module['requires']:
                provider_id = providers.get(requirement['id'])
                if provider_id is None:
                    continue
                offered = next(service for service in self._modules[provider_id]['provides']
                               if service['id'] == requirement['id'])
                if offered['major'] == requirement['major'] and offered['minor'] >= requirement['min_minor']:
                    self._dependencies[module_id].add(provider_id)
        pending = set(self._modules)
        while pending:
            ready = sorted(owner for owner in pending if not (self._dependencies[owner] & pending))
            if not ready:
                raise BusError('incompatible_composition', 'initialization cycle')
            self._order.extend(ready)
            pending.difference_update(ready)
        self._started = []

    def start(self):
        self._check_thread()
        if self._closed:
            raise BusError('closed', 'construct a new host after shutdown or failed startup')
        if self._ready:
            return self
        try:
            for owner in self._order:
                # Include the failing starter: it may already have acquired a resource.
                self._started.append(owner)
                self._bindings[owner].start()
            self._ready = True
        except Exception as exc:
            failures = self._shutdown()
            raise BusError('start_failed', f'{owner}: {exc}; cleanup failures: {failures}') from exc
        return self

    def _shutdown(self):
        self._ready, self._closed = False, True
        failures = []
        while self._started:
            owner = self._started.pop()
            try:
                self._bindings[owner].stop()
            except Exception as exc:
                failures.append(f'{owner}: {exc}')
        return failures

    def close(self):
        self._check_thread()
        if self._active:
            raise BusError('busy', 'cannot shut down during dispatch')
        failures = self._shutdown()
        if failures:
            raise BusError('stop_failed', '; '.join(failures))

    def execute(self, operation: str, payload: dict, *, grants=frozenset()):
        self._check_thread()
        if not self._ready:
            raise BusError('not_ready', 'host must start before dispatch')
        if self._active:
            raise BusError('busy', 'serialize root calls; feature calls use Context.call')
        if not isinstance(grants, (set, frozenset)) or any(not isinstance(item, str) for item in grants):
            raise BusError('invalid_grants', 'trusted caller supplies a set of permission IDs')
        self._active = True
        try:
            return self._invoke(operation, payload, frozenset(grants), None, (), False)
        finally:
            self._active = False

    def _check_thread(self):
        if threading.get_ident() != self._thread:
            raise BusError('wrong_thread', 'dispatch and lifecycle belong to the constructing thread')

    def _invoke(self, name, payload, grants, caller, stack, query_only):
        if not isinstance(name, str) or name not in self._operations:
            raise BusError('unknown_operation', str(name))
        owner, operation, handler = self._operations[name]
        if caller is not None and owner != caller and owner not in self._dependencies[caller]:
            raise BusError('undeclared_dependency', f'{caller} cannot call {owner}')
        if query_only and operation['kind'] != 'query':
            raise BusError('query_effect', 'a query cannot dispatch a command')
        if not set(operation['required_grants']).issubset(grants):
            raise BusError('forbidden', name)
        if name in stack or len(stack) >= 32:
            raise BusError('recursive_call', name)
        incoming = _bounded_copy(payload)
        if not self._validators[operation['input_schema']].is_valid(incoming):
            raise BusError('invalid_input', name)
        delegated_grants = grants & frozenset(self._modules[owner]['permissions'])
        context = _Context(self._invoke, self._check_thread, owner, delegated_grants, (*stack, name),
                           query_only or operation['kind'] == 'query')
        try:
            outgoing = _bounded_copy(handler(incoming, context))
        except BusError:
            raise
        except Exception as exc:
            raise BusError('handler_failed', name) from exc
        finally:
            # A retained dependency port cannot outlive its handler or the host.
            context._live = False
        if not self._validators[operation['output_schema']].is_valid(outgoing):
            raise BusError('invalid_output', name)
        return outgoing

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, error_type, error, traceback):
        try:
            self.close()
        except BusError as cleanup:
            if error is None:
                raise
            # Retain the original failure; cleanup diagnostics remain attached on 3.10+.
            error.cleanup_error = cleanup
        return False
