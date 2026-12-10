import { beforeEach, describe, expect, it } from 'vitest';
import { useSegmentation } from '../../state/segmentation';
import { useStudio } from '../../state/studio';
import { applyEdit, editableDraft, mergePicked, undoEdit } from './edit';

const RUN = 'run_20261210T100000Z_0000000a';

/** Two labels side by side on a 4 × 2 plane. */
function load(): void {
  useStudio.setState({ runId: RUN });
  useSegmentation.getState().loadDraft(RUN, { width: 4, height: 2, data: Uint32Array.from([1, 1, 2, 2, 1, 1, 2, 2]) });
}

describe('correction commands', () => {
  beforeEach(() => {
    useSegmentation.setState({ saving: false, tool: 'navigate' });
    load();
  });

  it('refuse every edit while the draft is being saved, so no edit is lost with the saved draft', () => {
    const draft = editableDraft()!;
    useSegmentation.getState().setSaving(true);
    useSegmentation.getState().setPicked([1, 2]);
    expect(mergePicked()).toBe(false);
    expect(useSegmentation.getState().notice).toBe('saving');
    expect(applyEdit((d) => d.deleteLabels([1]))).toBeNull();
    expect(Array.from(draft.data)).toEqual([1, 1, 2, 2, 1, 1, 2, 2]);
    expect(draft.entries).toHaveLength(0);

    useSegmentation.getState().setSaving(false);
    expect(mergePicked()).toBe(true);
    useSegmentation.getState().setSaving(true);
    undoEdit();
    expect(draft.cursor).toBe(1);
  });

  it('abandon a brush stroke when the tool changes before its pointer-up', () => {
    const draft = editableDraft()!;
    useSegmentation.getState().setTool('brush');
    draft.beginStroke('paint', 3, { x: 0.5, y: 0.5 }, 1);
    expect(draft.labelAt(0, 0)).toBe(3);
    useSegmentation.getState().setTool('navigate'); // Escape mid-stroke
    expect(draft.stroking).toBe(false);
    expect(draft.labelAt(0, 0)).toBe(1);
    expect(draft.entries).toHaveLength(0);
    expect(draft.dirty).toBe(false);
  });
});
