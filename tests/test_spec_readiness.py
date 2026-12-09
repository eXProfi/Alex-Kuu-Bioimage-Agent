"""Exercise the opt-in Markdown handoff through the real task lifecycle and CLI."""

import base64
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import validate_tasks as tasks
from scripts.spec_readiness import CAPABILITY_COLUMNS, FORMAT_COLUMNS, SCENARIO_COLUMNS, spec_problems


class SpecReadinessTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / 'project'
        for directory in tasks.DIRECTORIES:
            (self.root / 'docs/tasks' / directory).mkdir(parents=True)
        self.spec = self.root / 'docs/TECHNICAL_SPECIFICATION.md'
        self.png = self.root / 'concept images/workspace.png'
        self.png.parent.mkdir()
        self.png.write_bytes(base64.b64decode(
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGOQbDACAAGBAMzjxKY/AAAAAElFTkSuQmCC'))
        self.png.with_name('details.png').write_bytes(self.png.read_bytes())
        self.headless = ('Status: READY\nSurface: headless\nInteraction model: headless\n'
                         'File exchange: none - Input arrives over stdin.')
        self.formats = ('## File exchange\n\n| ' + ' | '.join(FORMAT_COLUMNS) + ' |\n'
                        '|---|---|---|---|\n| Scene document | JSON | Read and write | Scene schema v2 |\n')

    def coverage(self, interface):
        return ('## Capability coverage\n\n| ' + ' | '.join(CAPABILITY_COLUMNS) + ' |\n'
                '|---|---|---|---|---|---|\n| Export | Editor and open scene | Serialize current revision | '
                + interface + ' | Reader opens output | Export task checks scene identity |\n')

    def write_spec(self, fields, sections='', *, coverage=None):
        if coverage is None:
            interface = ('[Scene export](../concept%20images/workspace.png#export)' if 'Surface: graphical' in fields
                         else 'Interface: scene export --output scene.json')
            coverage = self.coverage(interface)
        self.spec.write_text(f'# Specification\n\nDesign handoff: v1\n{fields}\n\n{sections}\n\n{coverage}',
                             encoding='utf-8')

    def card(self, number, status, *, role='', kind='outcome'):
        path = self.root / f'docs/tasks/{status}/task_{number:04d}_work.md'
        text = f'# task_{number:04d} \u2014 Work\n\n'
        if role:
            text += f'Design task: {role}\n\n'
        for section in tasks.SECTIONS:
            text += f'## {section}\n' + (status if section == 'Status' else 'Concrete boundary and evidence') + '\n\n'
        text += (f'## Delivery Check\n\n| Field | Value |\n|---|---|\n| Kind | {kind} |\n'
                 '| Primary result | Export the scene |\n| Why now | First required result |\n'
                 '| First proof | Read the exported scene |\n| Cycle budget | 10 minutes for the export |\n'
                 '| Stop condition | Consumer opens the scene |\n')
        path.write_text(text, encoding='utf-8')
        return path

    def test_planned_seeds_and_active_design_work_can_prepare_the_handoff(self):
        self.write_spec('Status: UNPREPARED')
        design = self.card(18, 'planned', role='specification', kind='non-product')
        self.card(32, 'planned', role='implementation')
        self.assertEqual(tasks.check(self.root, sync=True), [])
        design.unlink()
        self.card(18, 'active', role='specification', kind='non-product')
        self.assertEqual(tasks.check(self.root, delivery_ready=True, sync=True), [])
        self.card(42, 'done', kind='non-product')
        self.assertEqual(tasks.check(self.root, sync=True), [])

    def test_completed_design_and_out_of_order_implementation_check_current_spec(self):
        self.write_spec('Status: UNPREPARED')
        self.card(32, 'planned', role='implementation')
        design = self.card(18, 'done', role='specification', kind='non-product')
        self.assertTrue(any('Status: READY' in e for e in tasks.check(self.root, sync=True)))
        self.write_spec(self.headless)
        self.assertEqual(tasks.check(self.root, sync=True), [])
        self.spec.unlink()
        self.assertTrue(any('is missing' in e for e in tasks.check(self.root)))
        design.unlink()
        self.card(42, 'active')
        self.write_spec('Status: UNPREPARED')
        for delivery in (False, True):
            self.assertTrue(any('Status: READY' in e for e in tasks.check(self.root, delivery_ready=delivery)))

    def test_implementation_seed_enforces_handoff_even_if_kind_is_misclassified(self):
        self.spec.write_text('# Empty\n', encoding='utf-8')
        self.card(32, 'done', role='implementation', kind='non-product')
        self.assertTrue(any('Design handoff: v1' in e for e in tasks.check(self.root, sync=True)))

    def test_existing_project_remains_compatible_until_it_adopts_the_contract(self):
        self.card(12, 'active')
        self.spec.write_text('# Existing requirements\n', encoding='utf-8')
        self.assertEqual(tasks.check(self.root, sync=True, delivery_ready=True), [])
        self.write_spec('Status: UNPREPARED')
        self.assertTrue(any('Status: READY' in e for e in tasks.check(self.root)))

    def test_graphical_claim_checks_every_image_and_rejects_paths_outside_project(self):
        fields = ('Status: READY\nSurface: graphical\nInteraction model: focused\n'
                  'Workspace concept: ../concept images/workspace.png\n'
                  'Panel concepts: ../concept images/details.png | panel.png\nFile exchange: applicable')
        self.write_spec(fields, self.formats)
        panel = self.spec.parent / 'panel.png'
        for content in (None, b'plain text named as an image', b'\x89PNG\r\n\x1a\n'):
            with self.subTest(content=content):
                if content is not None:
                    panel.write_bytes(content)
                self.assertTrue(any('Panel concepts' in e for e in spec_problems(self.root)))
        panel.write_bytes(self.png.read_bytes())
        self.assertEqual(spec_problems(self.root), [])
        outside = self.root.parent / 'outside.png'
        outside.write_bytes(self.png.read_bytes())
        for path in ('../../outside.png', str(outside), self.png.as_posix()):
            self.write_spec(fields.replace('panel.png', path), self.formats)
            self.assertTrue(any('Panel concepts' in e for e in spec_problems(self.root)))

    def test_visual_exception_requires_explicit_direction_and_keeps_listed_paths_live(self):
        fields = self.headless.replace('Surface: headless', 'Surface: graphical').replace(
            'Interaction model: headless', 'Interaction model: focused')
        for exception in ('', 'tool unavailable', 'user-directed TBD'):
            self.write_spec(fields + f'\nVisual exception: {exception}')
            self.assertTrue(any('Workspace concept' in e for e in spec_problems(self.root)))
        fields += '\nVisual exception: user-directed omit mockups on the command palette prototype.'
        self.write_spec(fields)
        self.assertEqual(spec_problems(self.root), [])
        self.write_spec(fields + '\nPanel concepts: missing.png')
        self.assertTrue(any('Panel concepts' in e for e in spec_problems(self.root)))

    def test_selected_formats_inline_or_in_existing_project_contract(self):
        fields = 'Status: READY\nSurface: headless\nInteraction model: headless\nFile exchange: applicable'
        self.write_spec(fields, self.formats)
        self.assertEqual(spec_problems(self.root), [])
        contract = self.root / 'format-contract.md'
        self.write_spec(fields, '## File exchange\n\nFormat contract: [Contract](../format-contract.md)\n')
        self.assertTrue(spec_problems(self.root))
        for value in ('TBD', '<choose>', '---', 'N/A'):
            contract.write_text(self.formats.replace('JSON', value), encoding='utf-8')
            self.assertTrue(spec_problems(self.root))
        contract.write_text(self.formats, encoding='utf-8')
        self.assertEqual(spec_problems(self.root), [])
        self.write_spec(fields, self.formats.split('| Scene document')[0])
        self.assertTrue(any('populated row' in e for e in spec_problems(self.root)))
        self.write_spec(fields, '## File exchange\n\n~~~md\n' + self.formats.split('\n', 1)[1] + '~~~\n')
        self.assertTrue(spec_problems(self.root))
        self.write_spec(fields, '## File exchange\n\n| Candidate | Why |\n|---|---|\n| CSV | Widely used |\n')
        self.assertTrue(spec_problems(self.root))
        for value in ('none', 'none - TBD', 'none \u2014 ...'):
            self.write_spec(fields.replace('applicable', value))
            self.assertTrue(spec_problems(self.root))

    def test_workstation_requires_decisions_for_coordinated_work_on_real_objects(self):
        fields = ('Status: READY\nSurface: graphical\nInteraction model: workstation\n'
                  'Workspace concept: ../concept images/workspace.png\n'
                  'Panel concepts: ../concept images/details.png\nFile exchange: applicable')
        self.write_spec(fields, self.formats)
        self.assertTrue(any('Workstation scenarios' in e for e in spec_problems(self.root)))
        header = ('## Workstation scenarios\n\n| ' + ' | '.join(SCENARIO_COLUMNS)
                  + ' |\n|---|---|---|---|---|\n')
        row = ('| Adjust a scene | Selected shot and adjacent shots | Timeline and inspector | '
               'Trim updates the preview, Undo restores timing | Reopen and inspect duration |\n')
        for incomplete in (header, header + row.replace('Timeline and inspector', 'TBD')):
            self.write_spec(fields, self.formats + '\n' + incomplete)
            self.assertTrue(any('Workstation scenarios' in e for e in spec_problems(self.root)))
        self.write_spec(fields, self.formats + '\n' + header + row)
        self.assertEqual(spec_problems(self.root), [])
        pending_job = row.replace('Timeline and inspector', 'Timeline and inspector show the pending job until it finishes')
        self.write_spec(fields, self.formats + '\n' + header + pending_job)
        self.assertEqual(spec_problems(self.root), [])
        self.write_spec(fields.replace('workstation', 'focused'), self.formats)
        self.assertEqual(spec_problems(self.root), [])
        for model in ('', 'unknown', 'focused', 'workstation'):
            self.write_spec(self.headless.replace('Interaction model: headless', f'Interaction model: {model}'))
            self.assertTrue(any('Interaction model' in e for e in spec_problems(self.root)))
        self.write_spec(fields.replace('workstation', 'headless'), self.formats)
        self.assertTrue(any('Interaction model' in e for e in spec_problems(self.root)))

    def test_each_graphical_capability_needs_its_own_grounded_surface(self):
        fields = ('Status: READY\nSurface: graphical\nInteraction model: focused\n'
                  'Workspace concept: ../concept images/workspace.png\n'
                  'Panel concepts: ../concept images/details.png\nFile exchange: applicable')
        image = '[Scene](../concept%20images/workspace.png#export)'
        good = self.coverage(image)
        for coverage in ('', self.coverage('Export tab'), self.coverage(image + ' [Lost](missing.png)'),
                         self.coverage('[Screenshot](../format.md)'), self.coverage('[Remote](https://host/shot.png)'),
                         self.coverage('Visual exception: omit export screenshot'),
                         self.coverage('Visual exception: postpone half the screen ' + image),
                         self.coverage('Internal: mockup [Export](missing.png)'),
                         good + '| Import | Author and text | Parse new revision | Import tab | Editor | Import task |\n',
                         good.replace('Serialize current revision', 'TBD')):
            self.write_spec(fields, self.formats, coverage=coverage)
            self.assertTrue(any('Capability coverage' in e for e in spec_problems(self.root)))
        visible = self.coverage(image + ' [Preview](../concept%20images/workspace.png#preview)')
        backend_row = self.coverage('Internal: scene serialization service writes the revision to disk').splitlines()[-1]
        self.write_spec(fields, self.formats, coverage=visible + backend_row + '\n')
        self.assertEqual(spec_problems(self.root), [])
        self.write_spec(fields + '\nVisual exception: user-directed postpone export preview for this slice',
                        self.formats, coverage=self.coverage('Visual exception: export preview deferred'))
        self.assertEqual(spec_problems(self.root), [])

    def test_duplicate_concept_paths_and_internal_only_ui_need_scoped_exceptions(self):
        project = ('Status: READY\nSurface: graphical\nInteraction model: focused\nFile exchange: applicable\n'
                   'Workspace concept: ../concept images/workspace.png\nPanel concepts: ')
        for panels in ('../concept images/workspace.png', '../concept images/./workspace.png',
                       '../concept images/details.png | ../concept images/./details.png'):
            self.write_spec(project + panels, self.formats)
            self.assertTrue(any('distinct resolved image paths' in e for e in spec_problems(self.root)))
        single = project + '../concept images/./workspace.png\nVisual exception: user-directed use the supplied single sheet'
        self.write_spec(single, self.formats)
        self.assertEqual(spec_problems(self.root), [])
        internal = self.coverage('Internal: output schema serializer')
        for fields in (project + '../concept images/details.png', single):
            self.write_spec(fields, self.formats, coverage=internal)
            self.assertTrue(any('visible workflow' in e for e in spec_problems(self.root)))
        coverage_exception = ('\nVisual exception: user-directed defer visible capability coverage '
                              'during the backend-only milestone')
        self.write_spec(project + '../concept images/details.png' + coverage_exception, self.formats, coverage=internal)
        self.assertEqual(spec_problems(self.root), [])

    def test_headless_capabilities_describe_callable_operations(self):
        for coverage in ('', self.coverage('Export tab'), self.coverage('Internal: database'),
                         self.coverage('Interface: pending'), self.coverage('Interface: [screen](foo.png)')):
            self.write_spec(self.headless, coverage=coverage)
            self.assertTrue(any('Capability coverage' in e for e in spec_problems(self.root)))
        self.write_spec(self.headless, coverage=self.coverage('Interface: POST /scenes/export'))
        self.assertEqual(spec_problems(self.root), [])

    def test_standalone_cli_works_without_task_cards_or_index(self):
        cmd = [sys.executable, '-B', str(Path(tasks.__file__)), '--root', str(self.root), '--spec-ready']
        result = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.write_spec(self.headless.replace(' - ', ' \u2014 '))
        result = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('handoff structure: passed', result.stdout)
        self.assertFalse((self.root / 'docs/tasks/task_index.md').exists())
