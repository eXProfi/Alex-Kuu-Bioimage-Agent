"""Own the document and its monotonic revision for one host session."""
from ..contracts import Binding, Context


def create(manifest: dict) -> Binding:
    text, revision = '', 0

    def snapshot(payload: dict, context: Context):
        return {'text': text, 'revision': revision}

    def replace(payload: dict, context: Context):
        nonlocal text, revision
        text = payload['text']
        revision += 1
        return snapshot({}, context)

    def start():
        # State is session-local and allocation-only; no external resources to open.
        return None

    def stop():
        nonlocal text, revision
        text, revision = '', 0

    return Binding(manifest, {'org.example.document.replace': replace,
                              'org.example.document.snapshot': snapshot}, start, stop)
