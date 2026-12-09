"""Read document state only through its declared service; keep no shadow copy."""
from ..contracts import Binding, Context


def create(manifest: dict) -> Binding:
    def summarize(payload: dict, context: Context):
        snapshot = context.call('org.example.document.snapshot', {})
        text = snapshot['text']
        return {'characters': len(text), 'words': len(text.split()),
                'lines': len(text.splitlines()), 'revision': snapshot['revision']}

    def start():
        # Pure feature: there are no resources or subscriptions to initialize.
        return None

    def stop():
        return None

    return Binding(manifest, {'org.example.statistics.summarize': summarize}, start, stop)
