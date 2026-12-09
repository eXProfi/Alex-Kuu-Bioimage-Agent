/**
 * Interpretation of the command palette text (control C1): IDR image IDs,
 * image references, run ID prefixes, object labels "#217" and free text that
 * is matched against tab names and the image list.
 */

export type ParsedQuery =
  | { kind: 'empty' }
  | { kind: 'ref'; ref: string }
  | { kind: 'object'; label: number }
  | { kind: 'run'; prefix: string }
  | { kind: 'text'; text: string };

const IDR_RE = /^idr:\s*(\d+)$/i;
const DIGITS_RE = /^\d{1,12}$/;
const OBJECT_RE = /^#\s*(\d{1,9})$/;
const RUN_RE = /^run_[0-9a-z_]*$/i;
const HEX_RE = /^[0-9a-f]{4,8}$/i;

/** Returns the canonical reference for supported reference syntaxes, otherwise null. */
export function normalizeRef(input: string): string | null {
  const text = input.trim();
  const idr = IDR_RE.exec(text);
  if (idr) {
    const id = Number(idr[1]);
    return id > 0 ? `idr:${id}` : null;
  }
  if (/^zarr:https:\/\/[^\s/]+\/\S+$/i.test(text)) return `zarr:${text.slice(5)}`;
  if (/^file:\S.*$/i.test(text)) {
    const path = text.slice(5).trim().replace(/\\/g, '/');
    return path === '' ? null : `file:${path}`;
  }
  return null;
}

export function parseCommandQuery(input: string): ParsedQuery {
  const text = input.trim();
  if (text === '') return { kind: 'empty' };
  const ref = normalizeRef(text);
  if (ref) return { kind: 'ref', ref };
  if (DIGITS_RE.test(text)) {
    const id = Number(text);
    if (id > 0) return { kind: 'ref', ref: `idr:${id}` };
  }
  const object = OBJECT_RE.exec(text);
  if (object) {
    const label = Number(object[1]);
    if (label > 0) return { kind: 'object', label };
  }
  if (RUN_RE.test(text) || HEX_RE.test(text)) return { kind: 'run', prefix: text.toLowerCase() };
  return { kind: 'text', text };
}

/**
 * Run IDs matching a prefix: either the full ID prefix (`run_2026...`) or the
 * prefix of the 8-hex suffix shown in short form. Newest first, bounded.
 */
export function matchRunIds(runIds: readonly string[], prefix: string, limit = 8): string[] {
  const p = prefix.toLowerCase();
  const matches = runIds.filter((id) => {
    const lower = id.toLowerCase();
    if (lower.startsWith(p)) return true;
    const suffix = lower.slice(lower.lastIndexOf('_') + 1);
    return suffix.startsWith(p);
  });
  return matches.slice(0, limit);
}

/** Case-insensitive match of free text against any of an item's names. */
export function matchesText(names: readonly string[], text: string): boolean {
  const needle = text.trim().toLocaleLowerCase();
  if (needle === '') return true;
  return names.some((n) => n.toLocaleLowerCase().includes(needle));
}
