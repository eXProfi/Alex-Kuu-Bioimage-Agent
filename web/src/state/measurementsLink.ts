/**
 * Opens a run's measurements table with a filter applied: the action behind the
 * assistant's "CSV filter" citation chip. The table it targets is the one that
 * owns `StudioState.table` (today the Images-tab measurements block); a
 * dedicated Measurements tab only needs to change `MEASUREMENTS_FILTER_TAB`.
 */

import { useCallback } from 'react';
import { type ActionResult, useNavigation } from './actions';
import { useStudio } from './studio';
import type { TabId } from './tabs';

export const MEASUREMENTS_FILTER_TAB: TabId = 'images';

export function useApplyMeasurementsFilter(): (runId: string, filter: string) => Promise<ActionResult> {
  const nav = useNavigation();
  return useCallback(
    async (runId: string, filter: string) => {
      const error = await nav.openRun(runId);
      if (error) return error;
      const studio = useStudio.getState();
      studio.setTable({ filter });
      studio.setTab(MEASUREMENTS_FILTER_TAB);
      return null;
    },
    [nav],
  );
}
