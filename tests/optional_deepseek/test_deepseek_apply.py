"""Tests for scripts/deepseek_apply.py using the installed worker contract."""
import hashlib
import json
import importlib.util
from pathlib import Path
import tempfile
import unittest

from deepseek_mcp.contracts import PatchProposal, TaskRequest, WorkerResult
from deepseek_mcp.patches import proposal_patch, inspect_patch

app_spec = importlib.util.spec_from_file_location(
    'deepseek_apply', Path(__file__).resolve().parents[2] / 'scripts/deepseek_apply.py')
apply_mod = importlib.util.module_from_spec(app_spec)
app_spec.loader.exec_module(apply_mod)

TASK_ID = 'apply-test'


def make_request(context, allowed, forbidden=None):
    return TaskRequest(task_id=TASK_ID, objective='o',
                       context=[{'path': p, 'content': c,
                                 'sha256': None if c is None else hashlib.sha256(c.encode()).hexdigest()}
                                for p, c in context],
                       allowed_files=allowed, forbidden_files=forbidden or [],
                       constraints=[], acceptance_criteria=['a'], test_commands=[],
                       verification=None, output_format='unified_diff',
                       max_output_tokens=8192)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'src').mkdir()
        (self.root / 'tests').mkdir()

    def write(self, rel, data):
        target = self.root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def run_apply(self, request, result, apply=False):
        req = self.root / 'request.json'
        res = self.root / 'result.json'
        req.write_text(request.model_dump_json(), encoding='utf-8')
        res.write_text(result.model_dump_json(), encoding='utf-8')
        argv = ['--request', str(req), '--result', str(res), '--project', str(self.root)]
        if apply:
            argv.append('--apply')
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = apply_mod.main(argv)
        return code, out.getvalue()

    def build(self, old, new, path='src/main.py'):
        task = make_request([(path, old or None)], [path])
        patch = proposal_patch(PatchProposal(edits=[
            {'path': path, 'old_text': old, 'new_text': new}]), task)
        info = {'changed_files': list(inspect_patch(patch, task))}
        return patch, info

    def test_dry_run_no_writes_crlf_and_no_final_newline(self):
        self.write('src/main.py', b'a\r\nb\nc')
        old, new = 'a\r\nb\nc', 'a\r\nb\nc\r\nnew-tail'
        patch, info = self.build(old, new)
        request = make_request([('src/main.py', old)], ['src/main.py'])
        result = WorkerResult(session_id="fixture", task_id=TASK_ID, status='proposed', patch=patch,
                              changed_files=info['changed_files'],
                              base_hashes={e.path: e.sha256 for e in request.context if e.path in request.allowed_files},
                              proposed_hashes={p: sha(new) for p in info['changed_files']})
        code, out = self.run_apply(request, result)
        self.assertEqual(code, 0)
        self.assertEqual((self.root / 'src/main.py').read_bytes(), b'a\r\nb\nc')
        self.assertNotIn(new, out)

    def test_apply_exact_bytes(self):
        self.write('src/main.py', b'a\r\nb')
        old, new = 'a\r\nb', 'a\r\nb\nfinale'
        patch, info = self.build(old, new)
        request = make_request([('src/main.py', old)], ['src/main.py'])
        result = WorkerResult(session_id="fixture", task_id=TASK_ID, status='proposed', patch=patch,
                              changed_files=info['changed_files'],
                              base_hashes={e.path: e.sha256 for e in request.context if e.path in request.allowed_files},
                              proposed_hashes={p: sha(new) for p in info['changed_files']})
        code, _ = self.run_apply(request, result, apply=True)
        self.assertEqual(code, 0)
        self.assertEqual((self.root / 'src/main.py').read_bytes(), new.encode())

    def test_new_absent_file(self):
        old, new = '', 'line1\r\nline2'
        patch, info = self.build(old, new, path='src/new.py')
        request = make_request([('src/new.py', None)], ['src/new.py'])
        result = WorkerResult(session_id="fixture", task_id=TASK_ID, status='proposed', patch=patch,
                              changed_files=info['changed_files'],
                              base_hashes={'src/new.py': None},
                              proposed_hashes={'src/new.py': sha(new)})
        code, _ = self.run_apply(request, result, apply=True)
        self.assertEqual(code, 0)
        self.assertEqual((self.root / 'src/new.py').read_bytes(), new.encode())

    def test_batch_metadata_and_unchanged_allowed_snapshot(self):
        self.write('src/main.py', b'a\n')
        self.write('src/unchanged.py', b'u\n')
        self.write('tests/oracle.py', b't\n')
        request = make_request([('src/main.py', 'a\n'), ('src/unchanged.py', 'u\n'),
                                ('tests/oracle.py', 't\n')],
                               ['src/main.py', 'src/unchanged.py'])
        patch = proposal_patch(PatchProposal(edits=[
            {'path': 'src/main.py', 'old_text': 'a\n', 'new_text': 'b\n'}]), request)
        result = WorkerResult(session_id='fixture', task_id=TASK_ID, status='proposed',
                              patch=patch, changed_files=['src/main.py'],
                              base_hashes={e.path: e.sha256 for e in request.context
                                           if e.path in request.allowed_files},
                              proposed_hashes=inspect_patch(patch, request))
        req, res = self.root / 'request.json', self.root / 'result.json'
        req.write_text(request.model_dump_json(), encoding='utf-8')
        data = result.model_dump()
        data.update(started_at='fixture', finished_at='fixture', duration_seconds=1)
        res.write_text(json.dumps(data), encoding='utf-8')
        args = ['--request', str(req), '--result', str(res), '--project', str(self.root)]
        self.assertEqual(apply_mod.main(args), 0)
        data['unrecognized_authority'] = True
        res.write_text(json.dumps(data), encoding='utf-8')
        self.assertEqual(apply_mod.main(args), 2)
        self.assertEqual((self.root / 'src/main.py').read_bytes(), b'a\n')

    def test_stale_readonly_refused(self):
        self.write('src/main.py', b'a\n')
        self.write('tests/t.py', b'x\n')
        patch, info = self.build('a\n', 'b\n')
        request = make_request([('src/main.py', 'a\n'), ('tests/t.py', 'x\n')],
                               ['src/main.py'], ['tests/t.py'])
        result = WorkerResult(session_id="fixture", task_id=TASK_ID, status='proposed', patch=patch,
                              changed_files=info['changed_files'],
                              base_hashes={e.path: e.sha256 for e in request.context if e.path in request.allowed_files},
                              proposed_hashes={'src/main.py': sha('b\n')})
        self.write('tests/t.py', b'changed\n')
        code, _ = self.run_apply(request, result, apply=True)
        self.assertEqual(code, 2)
        self.assertEqual((self.root / 'src/main.py').read_bytes(), b'a\n')

    def test_bad_status_and_task(self):
        self.write('src/main.py', b'a\n')
        patch, info = self.build('a\n', 'b\n')
        request = make_request([('src/main.py', 'a\n')], ['src/main.py'])
        for status, tid in [('rejected', TASK_ID), ('proposed', 'other')]:
            result = WorkerResult(session_id="fixture", task_id=tid, status=status, patch=patch,
                                  changed_files=info['changed_files'],
                                  base_hashes={'src/main.py': sha('a\n')},
                                  proposed_hashes={'src/main.py': sha('b\n')})
            with self.subTest(status=status, tid=tid):
                code, _ = self.run_apply(request, result, apply=True)
                self.assertEqual(code, 2)
        self.assertEqual((self.root / 'src/main.py').read_bytes(), b'a\n')

    def test_extra_or_missing_hashes_refused(self):
        self.write('src/main.py', b'a\n')
        patch, info = self.build('a\n', 'b\n')
        request = make_request([('src/main.py', 'a\n')], ['src/main.py'])
        for base, proposed in [({'src/main.py': sha('a\n'), 'src/x': None}, {'src/main.py': sha('b\n')}),
                               ({'src/main.py': sha('a\n')}, {'src/main.py': sha('b\n'), 'src/x': sha('c')}),
                               ({'src/main.py': sha('a\n')}, {})]:
            result = WorkerResult(session_id="fixture", task_id=TASK_ID, status='proposed', patch=patch,
                                  changed_files=info['changed_files'],
                                  base_hashes=base, proposed_hashes=proposed)
            with self.subTest(base=base, proposed=proposed):
                code, _ = self.run_apply(request, result, apply=True)
                self.assertEqual(code, 2)
        self.assertEqual((self.root / 'src/main.py').read_bytes(), b'a\n')

    def test_multi_file_preflight_failure_writes_nothing(self):
        self.write('src/a.py', b'a\n')
        self.write('src/b.py', b'b\n')
        self.write('tests/t.py', b'x\n')
        pa, ia = self.build('a\n', 'A\n', path='src/a.py')
        pb, ib = self.build('b\n', 'B\n', path='src/b.py')
        combined = pa + pb
        request = make_request([('src/a.py', 'a\n'), ('src/b.py', 'b\n'), ('tests/t.py', 'x\n')],
                               ['src/a.py', 'src/b.py'], ['tests/t.py'])
        info = {'changed_files': list(inspect_patch(combined, request))}
        proposed = {'src/a.py': sha('A\n'), 'src/b.py': sha('B\n')}
        result = WorkerResult(session_id="fixture", task_id=TASK_ID, status='proposed', patch=combined,
                              changed_files=info['changed_files'],
                              base_hashes={e.path: e.sha256 for e in request.context if e.path in request.allowed_files},
                              proposed_hashes=proposed)
        self.write('tests/t.py', b'stale\n')
        code, _ = self.run_apply(request, result, apply=True)
        self.assertEqual(code, 2)
        self.assertEqual((self.root / 'src/a.py').read_bytes(), b'a\n')
        self.assertEqual((self.root / 'src/b.py').read_bytes(), b'b\n')

    def test_symlink_escape_rejected_when_supported(self):
        with tempfile.TemporaryDirectory() as other:
            outside = Path(other) / 'secret.py'
            outside.write_bytes(b'secret')
            link = self.root / 'src/main.py'
            try:
                link.symlink_to(outside)
            except OSError:
                self.skipTest('Host does not permit symlink creation')
            patch, info = self.build('secret', 'leak\n')
            request = make_request([('src/main.py', 'secret')], ['src/main.py'])
            result = WorkerResult(session_id="fixture", task_id=TASK_ID, status='proposed', patch=patch,
                                  changed_files=info['changed_files'],
                                  base_hashes={'src/main.py': sha('secret')},
                                  proposed_hashes={'src/main.py': sha('leak\n')})
            code, _ = self.run_apply(request, result, apply=True)
            self.assertEqual(code, 2)
            self.assertEqual(outside.read_bytes(), b'secret')


if __name__ == '__main__':
    unittest.main()
