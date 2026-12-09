/**
 * Export rows for a run (control C12, surface S8): the known artifact kinds in
 * a fixed order, each available when listed in the run manifest, plus any
 * other listed artifact. A kind the run did not produce stays visible but
 * unavailable with its reason.
 */

import type { RunManifest } from '../api/types';

export type ArtifactKind = 'labels' | 'csv' | 'overlay' | 'manifest' | 'log' | 'omeZarr' | 'other';

export type ArtifactSource = 'file' | 'manifest-api';

export interface ExportRow {
  kind: ArtifactKind;
  name: string;
  /** Technical format identifier (not localised). */
  format: string;
  bytes: number | null;
  available: boolean;
  /** Why the row is unavailable. */
  reason: 'missing' | 'failedRun' | null;
  /** `file`: download from the artifacts endpoint; `manifest-api`: serialise the manifest returned by the API. */
  source: ArtifactSource | null;
}

const KNOWN: ReadonlyArray<{ kind: Exclude<ArtifactKind, 'other'>; name: string; format: string }> = [
  { kind: 'labels', name: 'labels.ome.tif', format: 'OME-TIFF' },
  { kind: 'csv', name: 'measurements.csv', format: 'CSV' },
  { kind: 'overlay', name: 'overlay.png', format: 'PNG' },
  { kind: 'manifest', name: 'manifest.json', format: 'JSON' },
  { kind: 'log', name: 'run.log.jsonl', format: 'JSONL' },
  { kind: 'omeZarr', name: 'labels.ome.zarr', format: 'OME-Zarr' },
];

function formatOf(name: string, mediaType: string): string {
  const ext = name.includes('.') ? name.slice(name.lastIndexOf('.') + 1).toUpperCase() : '';
  return ext || mediaType;
}

export function exportRows(run: RunManifest): ExportRow[] {
  const failed = run.status === 'failed';
  const rows: ExportRow[] = KNOWN.map((k) => {
    const artifact = run.artifacts.find((a) => a.name === k.name);
    if (artifact) {
      return { kind: k.kind, name: k.name, format: k.format, bytes: artifact.bytes, available: true, reason: null, source: 'file' };
    }
    if (k.kind === 'manifest') {
      // The manifest is the run record itself; the API returns it even when it is not listed as an artifact.
      return { kind: k.kind, name: k.name, format: k.format, bytes: null, available: true, reason: null, source: 'manifest-api' };
    }
    return {
      kind: k.kind,
      name: k.name,
      format: k.format,
      bytes: null,
      available: false,
      reason: failed && k.kind !== 'omeZarr' ? 'failedRun' : 'missing',
      source: null,
    };
  });
  for (const a of run.artifacts) {
    if (KNOWN.some((k) => k.name === a.name)) continue;
    rows.push({ kind: 'other', name: a.name, format: formatOf(a.name, a.media_type), bytes: a.bytes, available: true, reason: null, source: 'file' });
  }
  return rows;
}

/** Saves a manifest returned by the API as `manifest.json`. */
export function downloadManifest(run: RunManifest): void {
  const blob = new Blob([`${JSON.stringify(run, null, 2)}\n`], { type: 'application/json' });
  downloadBlob(blob, `${run.run_id}_manifest.json`);
}

export function downloadBlob(blob: Blob, fileName: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = fileName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
