"""Exercise assembly failures that individual manifest validation cannot find."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_module_contracts import checker, manifest, SCRIPT
from test_ui_module_contract import ui_manifest


def module(module_id):
    return json.loads(json.dumps(manifest()).replace('org.example.viewer', module_id))


def require(service_id, optional=False, major=1, minor=0):
    return {'id': service_id, 'major': major, 'min_minor': minor, 'optional': optional}


def composition():
    producer, consumer = module('org.example.source'), module('org.example.consumer')
    consumer['requires'] = [require(producer['id'])]
    return {'version': 1, 'host_api': {'major': 1, 'min_minor': 0, 'max_minor': 1},
            'host_services': [], 'modules': [consumer, producer]}


class ModuleCompositionTests(unittest.TestCase):
    def test_composition_accepts_unordered_modules_without_mutating_input(self):
        value = composition()
        original = copy.deepcopy(value)
        self.assertEqual(checker.validate_contract('composition', value), [])
        self.assertEqual(value, original)
        value['modules'] = [value['modules'][1]]
        self.assertEqual(checker.validate_contract('composition', value), [])

    def test_rejects_missing_or_incompatible_required_service(self):
        for changes in ({'id': 'org.example.missing'}, {'major': 2}, {'min_minor': 1}):
            with self.subTest(changes=changes):
                value = composition()
                value['modules'][0]['requires'][0].update(changes)
                self.assertIn('unavailable required service', '\n'.join(
                    checker.validate_contract('composition', value)))

    def test_optional_unavailable_service_does_not_block_assembly(self):
        for changes in ({'id': 'org.example.missing'}, {'major': 2}, {'min_minor': 1}):
            value = composition()
            value['modules'][0]['requires'][0].update(optional=True, **changes)
            self.assertEqual(checker.validate_contract('composition', value), [])

    def test_host_interval_requires_overlap_and_allows_older_minor(self):
        value = composition()
        value['host_api'].update(min_minor=0, max_minor=5)
        self.assertEqual(checker.validate_contract('composition', value), [])
        value['host_api']['min_minor'] = 2
        self.assertTrue(checker.validate_contract('composition', value))
        value['host_api'].update(min_minor=6)
        self.assertTrue(checker.validate_contract('composition', value))

    def test_rejects_duplicate_modules_and_ambiguous_service_providers(self):
        value = composition()
        value['modules'].append(copy.deepcopy(value['modules'][0]))
        self.assertTrue(checker.validate_contract('composition', value))
        parent, child = module('org.example'), module('org.example.child')
        parent['provides'] = copy.deepcopy(child['provides'])
        value['modules'] = [parent, child]
        self.assertIn('duplicate service provider', '\n'.join(
            checker.validate_contract('composition', value)))

    def test_rejects_self_cycle_required_cycle_and_bound_optional_cycle(self):
        for optional in (False, True):
            value = composition()
            value['modules'][1]['requires'] = [require('org.example.consumer', optional)]
            self.assertIn('dependency cycle', '\n'.join(checker.validate_contract('composition', value)))
        value = composition()
        value['modules'][1]['requires'] = [require('org.example.source')]
        self.assertIn('dependency cycle', '\n'.join(checker.validate_contract('composition', value)))

    def test_operation_and_event_ids_cannot_have_two_owners(self):
        for record_type in ('operations', 'events'):
            value = composition()
            parent, child = module('org.example'), module('org.example.child')
            if record_type == 'events':
                child['events'] = [{'id': 'org.example.child.changed',
                                    'payload_schema': 'urn:example:changed:1'}]
            parent[record_type] = copy.deepcopy(child[record_type])
            value['modules'] = [parent, child]
            self.assertIn('duplicate registered', '\n'.join(
                checker.validate_contract('composition', value)))

    def test_host_service_versions_namespaces_and_duplicates(self):
        value = composition()
        value['modules'][0]['requires'] = [require('host.storage', minor=2)]
        value['host_services'] = [{'id': 'host.storage', 'major': 1, 'minor': 3}]
        self.assertEqual(checker.validate_contract('composition', value), [])
        for services in ([{'id': 'org.example.storage', 'major': 1, 'minor': 3}],
                         value['host_services'] * 2,
                         [{'id': 'host.storage', 'major': 2, 'minor': 3}]):
            candidate = copy.deepcopy(value)
            candidate['host_services'] = services
            self.assertTrue(checker.validate_contract('composition', candidate))

    def test_ui_assembly_checks_real_command_registration_and_profile(self):
        value = composition()
        ui = ui_manifest()
        value['modules'].append(ui)
        value['host_services'] = [{'id': name, 'major': 1, 'minor': 0}
                                  for name in ('host.ui', 'host.i18n')]
        self.assertEqual(checker.validate_contract('composition', value), [])
        action = ui['extensions']['modular.ui']['actions'][0]
        action['command'] = 'org.example.source.open'
        self.assertIn('declared service dependency', '\n'.join(
            checker.validate_contract('composition', value)))
        ui['requires'].append(require('org.example.source'))
        self.assertEqual(checker.validate_contract('composition', value), [])
        action['command'] = 'host.workspace.open'
        self.assertTrue(checker.validate_contract('composition', value))
        operation = copy.deepcopy(ui['operations'][0])
        operation['id'] = action['command']
        value['host_operations'] = [operation]
        self.assertEqual(checker.validate_contract('composition', value), [])
        operation['kind'] = 'query'
        self.assertTrue(checker.validate_contract('composition', value))
        operation['kind'] = 'command'
        del ui['extensions']['modular.i18n']
        self.assertTrue(checker.validate_contract('composition', value))

    def test_local_ui_action_cannot_reference_missing_command_or_query(self):
        for kind in ('missing', 'query'):
            value = ui_manifest()
            if kind == 'missing':
                value['extensions']['modular.ui']['actions'][0]['command'] += '.missing'
            else:
                value['operations'][0]['kind'] = kind
            self.assertIn('unknown local command', '\n'.join(
                checker.validate_contract('ui-manifest', value)))

    def test_adversarial_composition_input_fails_with_bounded_diagnostics(self):
        cases = [None, [], {}, {'version': 1}, composition()]
        cases[-1]['modules'] = [None] * 129
        for value in cases:
            with self.subTest(value_type=type(value).__name__):
                errors = checker.validate_contract('composition', value)
                self.assertTrue(errors)
                self.assertLessEqual(len(errors), checker.MAX_DIAGNOSTICS)
                self.assertTrue(all(len(error) <= checker.MAX_DIAGNOSTIC_CHARS for error in errors))

    def test_cli_composition_exit_status_and_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'composition.json'
            for valid in (True, False):
                value = composition()
                if not valid:
                    value['modules'].pop()
                path.write_text(json.dumps(value), encoding='utf-8')
                result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--kind', 'composition',
                                         '--input', str(path)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0 if valid else 1, result.stderr)
                if valid:
                    self.assertIn('UI behavior were not validated', result.stdout)


if __name__ == '__main__':
    unittest.main()
