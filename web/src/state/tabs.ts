/**
 * Navigation v2 tab model: scientist group first, then the Engineering group.
 * `planned` names the task card that delivers a tab still disabled in this slice.
 */

export type TabId =
  | 'home'
  | 'experiment'
  | 'images'
  | 'segmentation'
  | 'measurements'
  | 'training'
  | 'assistant'
  | 'runs'
  | 'evaluation'
  | 'batch'
  | 'mcp'
  | 'deploy';

export type TabGroup = 'scientist' | 'engineering';

export interface TabDef {
  id: TabId;
  group: TabGroup;
  /** Task card that delivers the tab; absent when delivered. */
  planned?: string;
}

export const TABS: readonly TabDef[] = [
  { id: 'home', group: 'scientist', planned: 'task_0013' },
  { id: 'experiment', group: 'scientist', planned: 'task_0014' },
  { id: 'images', group: 'scientist' },
  { id: 'segmentation', group: 'scientist', planned: 'task_0011' },
  { id: 'measurements', group: 'scientist', planned: 'task_0012' },
  { id: 'training', group: 'scientist', planned: 'task_0015' },
  { id: 'assistant', group: 'scientist', planned: 'task_0009' },
  { id: 'runs', group: 'engineering', planned: 'task_0005' },
  { id: 'evaluation', group: 'engineering', planned: 'task_0005' },
  { id: 'batch', group: 'engineering', planned: 'task_0007' },
  { id: 'mcp', group: 'engineering' },
  { id: 'deploy', group: 'engineering', planned: 'task_0008' },
];

export const TAB_IDS: readonly TabId[] = TABS.map((t) => t.id);

export function isTabId(value: unknown): value is TabId {
  return typeof value === 'string' && (TAB_IDS as readonly string[]).includes(value);
}

export function tabDef(id: TabId): TabDef {
  const def = TABS.find((t) => t.id === id);
  if (!def) throw new Error(`Unknown tab ${id}`);
  return def;
}

export function isDelivered(id: TabId): boolean {
  return tabDef(id).planned === undefined;
}
