"""Check real UI/catalog package boundaries without pretending to render an app."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_module_contracts import checker, manifest, presentation, SCRIPT


def ui_manifest():
    value = manifest()
    value['presentation'] = 'host-surface'
    value['requires'] = [{'id': name, 'major': 1, 'min_minor': 0, 'optional': False}
                         for name in ('host.ui', 'host.i18n')]
    value['extensions'] = {
        'modular.ui': {'surface_profile': 'org.example.native.surface', 'views': [{
            'id': 'org.example.viewer.main', 'slot': 'host.main', 'title_key': 'org.example.viewer.title',
            'kind': 'panel', 'instance_policy': 'per-document', 'close_policy': 'dispose',
            'min_size': {'width': 120, 'height': 80}, 'preferred_size': {'width': 400, 'height': 300}}],
            'actions': [{'id': 'org.example.viewer.action.open', 'command': 'org.example.viewer.open',
                         'label_key': 'org.example.viewer.open', 'placements': ['host.menu.file'],
                         'scope': 'view', 'view_id': 'org.example.viewer.main'}]},
        'modular.i18n': {'namespace': 'org.example.viewer', 'base_locale': 'en', 'format': 'json',
                         'catalogs': [{'locale': 'en', 'resource': 'locales/en.json', 'status': 'complete'},
                                      {'locale': 'ru', 'resource': 'locales/ru.json', 'status': 'complete'}]}}
    return value


def write_package(root):
    (root / 'locales').mkdir()
    for locale, title, label in (('en', 'Viewer', 'Open'), ('ru', 'Viewer', 'Open')):
        (root / 'locales' / f'{locale}.json').write_text(
            json.dumps({'org.example.viewer.title': title, 'org.example.viewer.open': label}, ensure_ascii=False), encoding='utf-8')


class UIModuleContractTests(unittest.TestCase):
    def test_localized_context_requires_the_same_ready_catalog_revision(self):
        value = presentation()
        self.assertEqual(checker.validate_contract('presentation', value), [])
        self.assertTrue(checker.validate_contract('ui-presentation', value))
        value['extensions'] = {'modular.i18n': {'catalog_revision': 'bundle-1', 'fallback_chain': ['en']}}
        self.assertEqual(checker.validate_contract('ui-presentation', value), [])
        value['extensions']['modular.i18n']['catalog_revision'] = ''
        self.assertTrue(checker.validate_contract('ui-presentation', value))

    def test_registered_shared_labels_do_not_need_copies_in_module_catalogs(self):
        value = ui_manifest()
        value['extensions']['modular.ui']['actions'][0]['label_key'] = 'host.common.open'
        self.assertTrue(checker.validate_contract('ui-manifest', value))
        value['extensions']['modular.i18n']['shared_namespaces'] = ['host.common']
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); write_package(root)
            self.assertEqual(checker.validate_ui_package(value, root), [])

    def test_extension_profile_keeps_the_base_contract_compatible(self):
        value = ui_manifest()
        self.assertEqual(checker.validate_contract('manifest', value), [])
        self.assertEqual(checker.validate_contract('ui-manifest', value), [])
        legacy = manifest(); legacy['presentation'] = 'host-surface'
        self.assertEqual(checker.validate_contract('manifest', legacy), [])
        self.assertTrue(checker.validate_contract('ui-manifest', legacy))

    def test_surface_requires_real_services_and_data_only_contributions(self):
        for mutate in (lambda value: value.update(requires=[]),
                       lambda value: value['extensions']['modular.ui']['views'][0].update(component='eval(code)'),
                       lambda value: value['extensions']['modular.ui']['views'][0].pop('title_key')):
            value = ui_manifest(); mutate(value)
            self.assertTrue(checker.validate_contract('ui-manifest', value))

    def test_contribution_namespace_instance_and_size_contracts(self):
        for field, replacement in (('id', 'other.module.view'), ('title_key', 'other.module.title'),
                                   ('max_size', {'width': 1, 'height': 1})):
            value = ui_manifest(); value['extensions']['modular.ui']['views'][0][field] = replacement
            self.assertTrue(checker.validate_contract('ui-manifest', value))
        value = ui_manifest(); value['extensions']['modular.ui']['actions'][0]['view_id'] = 'org.example.viewer.missing'
        self.assertTrue(checker.validate_contract('ui-manifest', value))

    def test_locale_base_namespace_and_duplicate_checks(self):
        for mutate in (lambda loc: loc.update(base_locale='de'),
                       lambda loc: loc.update(namespace='other.module'),
                       lambda loc: loc['catalogs'][0].update(status='partial'),
                       lambda loc: loc['catalogs'].append(dict(loc['catalogs'][0], resource='locales/other.json'))):
            value = ui_manifest(); mutate(value['extensions']['modular.i18n'])
            self.assertTrue(checker.validate_contract('ui-manifest', value))

    def test_catalog_paths_cannot_request_parent_or_absolute_files(self):
        for path in ('../secrets.json', 'locales/../../secrets.json', '/tmp/en.json', 'C:/en.json', 'locales\\en.json'):
            value = ui_manifest(); value['extensions']['modular.i18n']['catalogs'][0]['resource'] = path
            self.assertTrue(checker.validate_contract('ui-manifest', value))

    def test_language_files_are_real_and_complete_catalogs_keep_the_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); value = ui_manifest()
            self.assertTrue(checker.validate_ui_package(value, root))
            write_package(root)
            self.assertEqual(checker.validate_ui_package(value, root), [])
            (root / 'locales/ru.json').write_text('{"org.example.viewer.title":"Viewer"}', encoding='utf-8')
            self.assertTrue(checker.validate_ui_package(value, root))
            value['extensions']['modular.i18n']['catalogs'][1]['status'] = 'partial'
            self.assertEqual(checker.validate_ui_package(value, root), [])

    def test_catalogs_can_reuse_existing_unicode_paths_without_a_forced_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); write_package(root); value = ui_manifest()
            resource = 'English labels.json'
            (root / resource).write_bytes((root / 'locales/en.json').read_bytes())
            value['extensions']['modular.i18n']['catalogs'][0]['resource'] = resource
            value['extensions']['modular.i18n']['catalogs'][1]['resource'] = './locales/ru.json'
            self.assertEqual(checker.validate_ui_package(value, root), [])

    def test_catalog_lookup_does_not_accept_duplicate_or_missing_ui_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); write_package(root); value = ui_manifest()
            (root / 'locales/en.json').write_text('{"org.example.viewer.title":"A","org.example.viewer.title":"B"}', encoding='utf-8')
            self.assertTrue(checker.validate_ui_package(value, root))
            (root / 'locales/en.json').write_text('{"org.example.viewer.unused":"A"}', encoding='utf-8')
            self.assertTrue(checker.validate_ui_package(value, root))

    def test_cli_finds_catalogs_relative_to_manifest_not_the_callers_cwd(self):
        with tempfile.TemporaryDirectory(prefix='UI package ') as directory:
            root = Path(directory); write_package(root)
            path = root / 'module.json'; path.write_text(json.dumps(ui_manifest()), encoding='utf-8')
            result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--kind', 'ui-manifest', '--input', str(path)],
                                    cwd=ROOT_PARENT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('UI behavior', result.stdout)


ROOT_PARENT = Path(__file__).resolve().parents[2]

if __name__ == '__main__':
    unittest.main()
