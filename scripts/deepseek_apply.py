"""Reviewed apply CLI: validate a WorkerResult fully, then write postimages.

Usage:
    python scripts/deepseek_apply.py --request JSON --result JSON \
        --project ROOT [--apply]

Dry-run by default. All validation, context rechecks, and every postimage are
computed before any write. Each file is replaced atomically via tempfile +
os.replace in its parent directory. Per-file atomicity only; a filesystem
error mid-run leaves earlier writes in place and is reported honestly.
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

from deepseek_mcp.contracts import TaskRequest, WorkerResult
from deepseek_mcp.patches import apply_patch_in_memory


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _within(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _safe_target(root, relpath):
    """Reject escapes and any symlink/junction on the lexical path."""
    if '\\' in relpath or relpath.startswith('/') or '..' in relpath.split('/'):
        raise ValueError('unsafe path %r' % relpath)
    parts = relpath.split('/')
    current = root
    for index, part in enumerate(parts):
        current = current / part
        if current.is_symlink():
            raise ValueError('symlink component rejected: %r' % relpath)
        if index < len(parts) - 1 and current.exists():
            is_junction = getattr(current, 'is_junction', None)
            if is_junction is not None and is_junction():
                raise ValueError('junction component rejected: %r' % relpath)
    resolved = current.resolve()
    if not _within(resolved, root):
        raise ValueError('path escapes project root: %r' % relpath)
    return current


def _snapshot(root, relpath):
    target = _safe_target(root, relpath)
    if not target.exists():
        return None
    if not target.is_file():
        raise ValueError('not a regular file: %r' % relpath)
    return target.read_bytes()


def _verify_context(root, request):
    for entry in request.context:
        data = _snapshot(root, entry.path)
        if entry.content is None:
            if data is not None:
                raise ValueError('expected absent file present: %r' % entry.path)
        elif data is None:
            raise ValueError('missing context file: %r' % entry.path)
        elif _sha(data) != entry.sha256:
            raise ValueError('stale context hash: %r' % entry.path)


def _validate(root, request, result):
    if result.status != 'proposed':
        raise ValueError('result status must be proposed, got %r' % result.status)
    if result.task_id != request.task_id:
        raise ValueError('result task_id mismatch')
    expected_base = {e.path: e.sha256 for e in request.context
                     if e.path in request.allowed_files}
    if dict(result.base_hashes) != expected_base:
        raise ValueError('base_hashes must match allowed snapshot hashes exactly')
    postimages = apply_patch_in_memory(result.patch, request)
    scope = set(postimages)
    if scope != set(result.changed_files) or len(scope) != len(result.changed_files):
        raise ValueError('changed_files do not match patch scope')
    if set(result.proposed_hashes) != scope:
        raise ValueError('proposed_hashes must cover exactly the changed scope')
    allowed = set(request.allowed_files)
    if not scope <= allowed:
        raise ValueError('patch touches files outside allowed_files')
    plan = []
    for path in sorted(postimages):
        data = postimages[path].encode('utf-8')
        if _sha(data) != result.proposed_hashes[path]:
            raise ValueError('proposed hash mismatch for %r' % path)
        plan.append((path, data))
    _verify_context(root, request)
    return plan


def _write(root, relpath, data):
    target = _safe_target(root, relpath)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=str(target.parent))
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
        os.replace(temp, target)
    except BaseException:
        if os.path.exists(temp):
            os.unlink(temp)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description='Validate and apply a WorkerResult.')
    parser.add_argument('--request', required=True, type=Path)
    parser.add_argument('--result', required=True, type=Path)
    parser.add_argument('--project', required=True, type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args(argv)
    try:
        request = TaskRequest.model_validate_json(args.request.read_text(encoding='utf-8'))
        result_data = json.loads(args.result.read_text(encoding='utf-8'))
        if isinstance(result_data, dict):
            # batch_client adds timing metadata to the same canonical result.
            for field in ('started_at', 'finished_at', 'duration_seconds'):
                result_data.pop(field, None)
        result = WorkerResult.model_validate(result_data)
        root = args.project.resolve()
        if not root.is_dir():
            raise ValueError('project root is not a directory')
        plan = _validate(root, request, result)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    if not args.apply:
        print(json.dumps({'apply': False, 'files': [
            {'path': p, 'sha256': _sha(d)} for p, d in plan]}, sort_keys=True))
        return 0
    try:
        _verify_context(root, request)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    written = []
    for path, data in plan:
        try:
            _write(root, path, data)
        except (OSError, ValueError) as exc:
            print('error: write failed for %r after %d file(s): %s'
                  % (path, len(written), exc), file=sys.stderr)
            return 3
        written.append(path)
    print(json.dumps({'apply': True, 'files': [
        {'path': p, 'sha256': _sha(d)} for p, d in plan]}, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
