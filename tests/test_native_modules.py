"""Real consumer/provider behavior plus authorization and startup failure modes."""
from copy import deepcopy
from dataclasses import replace
import unittest
from concurrent.futures import ThreadPoolExecutor

from examples.text_app.app import create_host, CONTRACTS
from examples.text_app.contracts import BusError
from examples.text_app.host import Host
from examples.text_app.modules import document, statistics
from scripts.check_architecture import check, check_source
from scripts.validate_module_contract import load_document


def fixture():
    composition = load_document(CONTRACTS / 'composition.json')
    schemas = load_document(CONTRACTS / 'domain-schemas.json')
    modules = {module['id']: module for module in composition['modules']}
    return composition, schemas, [document.create(modules['org.example.document']),
                                  statistics.create(modules['org.example.statistics'])]


class NativeModuleTests(unittest.TestCase):
    def assert_code(self, code, action):
        with self.assertRaises(BusError) as result:
            action()
        self.assertEqual(result.exception.code, code)

    def test_separate_modules_assemble_and_share_one_session_state(self):
        with create_host() as host, create_host() as other:
            text = 'Hello world\n\u3053\u3093\u306b\u3061\u306f'
            host.execute('org.example.document.replace', {'text': text}, grants={'document.write'})
            self.assertEqual(host.execute('org.example.statistics.summarize', {}, grants={'document.read'}),
                             {'characters': len(text), 'words': 3, 'lines': 2, 'revision': 1})
            self.assertEqual(other.execute('org.example.statistics.summarize', {}, grants={'document.read'})['revision'], 0)
            self.assert_code('forbidden', lambda: host.execute('org.example.statistics.summarize', {}))
            self.assert_code('invalid_input', lambda: host.execute('org.example.document.replace', {'text': 42}, grants={'document.write'}))
        host.close()
        self.assert_code('not_ready', lambda: host.execute('org.example.statistics.summarize', {}))

    def test_missing_dependency_fails_before_module_start(self):
        composition, schemas, bindings = fixture()
        composition['modules'] = composition['modules'][:1]
        called = []
        bindings = [replace(bindings[1], start=lambda: called.append('started'))]
        self.assert_code('incompatible_composition', lambda: Host(composition, bindings, schemas))
        self.assertEqual(called, [])

    def test_start_rollback_includes_failing_module_and_reverse_cleanup(self):
        composition, schemas, bindings = fixture()
        log = []

        def fail():
            log.append('statistics.start')
            raise RuntimeError('resource unavailable')

        bindings[0] = replace(bindings[0], start=lambda: log.append('document.start'),
                              stop=lambda: log.append('document.stop'))
        bindings[1] = replace(bindings[1], start=fail, stop=lambda: log.append('statistics.stop'))
        host = Host(composition, bindings, schemas)
        self.assert_code('start_failed', host.start)
        self.assertEqual(log, ['document.start', 'statistics.start', 'statistics.stop', 'document.stop'])
        host.close()
        self.assertEqual(len(log), 4)
        self.assert_code('closed', host.start)

    def test_query_cannot_command_or_escalate_grants_and_bad_output_is_rejected(self):
        composition, schemas, bindings = fixture()
        name = 'org.example.statistics.summarize'
        bindings[1] = replace(bindings[1], handlers={name: lambda p, c: c.call('org.example.document.replace', {'text': 'bad'})})
        with Host(composition, bindings, schemas) as host:
            self.assert_code('query_effect', lambda: host.execute(name, {}, grants={'document.read', 'document.write'}))
        bindings[1] = replace(bindings[1], handlers={name: lambda p, c: {'wrong': True}})
        with Host(composition, bindings, schemas) as host:
            self.assert_code('invalid_output', lambda: host.execute(name, {}, grants={'document.read'}))

    def test_payload_copy_and_cycles_are_bounded(self):
        with create_host() as host:
            payload = {'text': 'hello'}
            original = deepcopy(payload)
            result = host.execute('org.example.document.replace', payload, grants={'document.write'})
            result['text'] = 'tampered'
            self.assertEqual(payload, original)
            self.assertEqual(host.execute('org.example.document.snapshot', {}, grants={'document.read'})['text'], 'hello')
            cyclic = {}
            cyclic['cycle'] = cyclic
            self.assert_code('invalid_payload', lambda: host.execute('org.example.document.replace', cyclic, grants={'document.write'}))

    def test_native_domain_schema_preserves_large_decimal_text_exactly(self):
        with create_host() as host:
            for text in ('9007199254740992', '-9007199254740992'):
                host.execute('org.example.document.replace', {'text': text}, grants={'document.write'})
                self.assertEqual(host.execute('org.example.document.snapshot', {}, grants={'document.read'})['text'], text)

    def test_delegation_cannot_inherit_rights_outside_module_manifest(self):
        composition, schemas, bindings = fixture()
        name = 'org.example.statistics.summarize'
        composition['modules'][0]['operations'][0]['kind'] = 'command'
        # The root grants both rights, but statistics requests only document.read.
        bindings[1] = replace(bindings[1], handlers={name: lambda p, c: c.call(
            'org.example.document.replace', {'text': 'unauthorized'})})
        with Host(composition, bindings, schemas) as host:
            self.assert_code('forbidden', lambda: host.execute(name, {}, grants={'document.read', 'document.write'}))
            self.assertEqual(host.execute('org.example.document.snapshot', {}, grants={'document.read'})['revision'], 0)

    def test_native_profile_rejects_dispatch_from_another_thread(self):
        with create_host() as host, ThreadPoolExecutor(max_workers=1) as pool:
            error = pool.submit(lambda: self.assert_code('wrong_thread', lambda: host.execute(
                'org.example.document.snapshot', {}, grants={'document.read'})))
            error.result(timeout=5)

    def test_dependency_context_expires_with_handler_and_rejects_other_threads(self):
        composition, schemas, bindings = fixture()
        name = 'org.example.statistics.summarize'
        retained = []

        def summarize(payload, context):
            for old_context in retained:
                self.assert_code('expired_context', lambda: old_context.call('org.example.document.snapshot', {}))
            retained.append(context)
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(lambda: self.assert_code('wrong_thread', lambda: context.call(
                    'org.example.document.snapshot', {}))).result(timeout=5)
            snapshot = context.call('org.example.document.snapshot', {})
            return {'characters': len(snapshot['text']), 'words': 0, 'lines': 0,
                    'revision': snapshot['revision']}

        bindings[1] = replace(bindings[1], handlers={name: summarize})
        with Host(composition, bindings, schemas) as host:
            host.execute(name, {}, grants={'document.read'})
            self.assert_code('expired_context', lambda: retained[0].call('org.example.document.snapshot', {}))
            # Starting another call must not revive a previous handler's port.
            host.execute(name, {}, grants={'document.read'})
            self.assert_code('expired_context', lambda: retained[0].call('org.example.document.snapshot', {}))
        self.assert_code('expired_context', lambda: retained[-1].call('org.example.document.snapshot', {}))

    def test_dependency_context_expires_when_handler_fails(self):
        composition, schemas, bindings = fixture()
        name = 'org.example.statistics.summarize'
        retained = []

        def fail(payload, context):
            retained.append(context)
            raise RuntimeError('operation failed')

        bindings[1] = replace(bindings[1], handlers={name: fail})
        with Host(composition, bindings, schemas) as host:
            self.assert_code('handler_failed', lambda: host.execute(name, {}, grants={'document.read'}))
            self.assert_code('expired_context', lambda: retained[0].call('org.example.document.snapshot', {}))

    def test_cleanup_failure_does_not_mask_operation_failure(self):
        composition, schemas, bindings = fixture()

        def fail_stop():
            raise RuntimeError('cleanup failed')

        bindings[0] = replace(bindings[0], stop=fail_stop)
        original = RuntimeError('primary')
        with self.assertRaises(RuntimeError) as caught:
            with Host(composition, bindings, schemas):
                raise original
        self.assertIs(caught.exception, original)
        self.assertEqual(original.cleanup_error.code, 'stop_failed')

    def test_static_import_boundary_is_independent_from_valid_manifest(self):
        self.assertEqual(check(), [])
        for source in ('from .document import create', 'import examples.text_app.host',
                       'from examples.text_app import app', 'import importlib', '__import__("document")'):
            self.assertTrue(check_source(source, 'examples.text_app.modules.statistics'), source)
        self.assertEqual(check_source('from ..contracts import Binding', 'examples.text_app.modules.statistics'), [])
