/**
 * Navigation actions that validate against the server before changing the
 * presentation state, so a failed open keeps the last complete result visible.
 */

import { useQueryClient } from '@tanstack/react-query';
import { useCallback } from 'react';
import { api, toErrorPayload } from '../api/client';
import { qk } from '../api/queries';
import type { ErrorPayload, ObjectDetail } from '../api/types';
import { useSession } from './session';
import { useStudio } from './studio';
import type { TabId } from './tabs';

export type ActionResult = ErrorPayload | null;

export function contourBounds(detail: ObjectDetail): { x0: number; y0: number; x1: number; y1: number } | null {
  if (detail.contour.length === 0) return null;
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (const p of detail.contour) {
    x0 = Math.min(x0, p.x);
    y0 = Math.min(y0, p.y);
    x1 = Math.max(x1, p.x);
    y1 = Math.max(y1, p.y);
  }
  return { x0, y0, x1, y1 };
}

export function useNavigation() {
  const client = useQueryClient();

  const openImage = useCallback(
    async (ref: string): Promise<ActionResult> => {
      try {
        await client.fetchQuery({ queryKey: qk.metadata(ref), queryFn: ({ signal }) => api.metadata(ref, signal), staleTime: Infinity });
      } catch (error) {
        return toErrorPayload(error);
      }
      const studio = useStudio.getState();
      const changed = studio.ref !== ref;
      studio.openImage(ref);
      studio.setTab('images');
      if (changed) {
        useSession.getState().addActivity(
          { id: `open-${ref}-${Date.now()}`, ts: new Date().toISOString(), kind: 'image.opened', params: { ref }, ref },
          false,
        );
      }
      return null;
    },
    [client],
  );

  /** Opens a run over its image, in the Images tab or another tab (Segmentation for correction). */
  const openRun = useCallback(
    async (runId: string, tab: TabId = 'images'): Promise<ActionResult> => {
      try {
        const run = await client.fetchQuery({ queryKey: qk.run(runId), queryFn: ({ signal }) => api.run(runId, signal), staleTime: Infinity });
        const studio = useStudio.getState();
        studio.openRun(run.run_id, run.input.ref);
        studio.setTab(tab);
        return null;
      } catch (error) {
        return toErrorPayload(error);
      }
    },
    [client],
  );

  /** Selects an object of the open run and asks the viewer to show it. */
  const selectObject = useCallback(
    async (runId: string, label: number, additive = false): Promise<ActionResult> => {
      try {
        const detail = await client.fetchQuery({
          queryKey: qk.object(runId, label),
          queryFn: ({ signal }) => api.object(runId, label, signal),
          staleTime: Infinity,
        });
        const studio = useStudio.getState();
        studio.select(label, additive);
        studio.setTab('images');
        const bounds = contourBounds(detail);
        if (bounds) useSession.getState().requestFocus(bounds);
        return null;
      } catch (error) {
        return toErrorPayload(error);
      }
    },
    [client],
  );

  return { openImage, openRun, selectObject };
}
