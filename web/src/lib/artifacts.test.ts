import { describe, expect, it } from 'vitest';
import type { ArtifactInfo, RunManifest } from '../api/types';
import { exportRows } from './artifacts';

function artifact(name: string, bytes: number, mediaType = 'application/octet-stream'): ArtifactInfo {
  return { name, media_type: mediaType, bytes, sha256: '0'.repeat(64) };
}

const LOCAL_ZARR = { ref: 'file:demo/f2_local.ome.zarr', format: 'ome-zarr' };

function run(
  status: RunManifest['status'],
  artifacts: ArtifactInfo[],
  input: { ref: string; format: string } = LOCAL_ZARR,
): RunManifest {
  return { schema: 'bia.run/1', run_id: 'run_20261215T101501Z_3fa2c19b', status, artifacts, input } as unknown as RunManifest;
}

describe('exportRows', () => {
  it('lists the known outputs in a fixed order with sizes', () => {
    const rows = exportRows(
      run('succeeded', [
        artifact('measurements.csv', 320_000),
        artifact('labels.ome.tif', 277_100_000),
        artifact('overlay.png', 7_100_000),
        artifact('manifest.json', 15_000),
        artifact('run.log.jsonl', 4_000),
      ]),
    );
    expect(rows.map((r) => [r.name, r.format, r.available, r.source])).toEqual([
      ['labels.ome.tif', 'OME-TIFF', true, 'file'],
      ['measurements.csv', 'CSV', true, 'file'],
      ['overlay.png', 'PNG', true, 'file'],
      ['manifest.json', 'JSON', true, 'file'],
      ['run.log.jsonl', 'JSONL', true, 'file'],
      ['labels.ome.zarr', 'OME-Zarr', false, null],
    ]);
    expect(rows[0]?.bytes).toBe(277_100_000);
    expect(rows[5]?.reason).toBe('missing');
  });

  it('keeps the manifest available through the API when it is not listed', () => {
    const rows = exportRows(run('succeeded', [artifact('labels.ome.tif', 10)]));
    const manifest = rows.find((r) => r.kind === 'manifest');
    expect(manifest).toMatchObject({ available: true, source: 'manifest-api', bytes: null });
    expect(rows.find((r) => r.kind === 'csv')).toMatchObject({ available: false, reason: 'missing' });
  });

  it('explains missing outputs of a failed run', () => {
    const rows = exportRows(run('failed', [artifact('run.log.jsonl', 900)]));
    expect(rows.find((r) => r.kind === 'labels')).toMatchObject({ available: false, reason: 'failedRun' });
    expect(rows.find((r) => r.kind === 'log')).toMatchObject({ available: true });
    expect(rows.find((r) => r.kind === 'omeZarr')).toMatchObject({ available: false, reason: 'failedRun' });
  });

  it('says OME-Zarr labels exist only for runs of a local OME-Zarr image', () => {
    const inputs = [
      { ref: 'zarr:https://allencell.s3.amazonaws.com/aics/raw.ome.zarr', format: 'ome-zarr' },
      { ref: 'idr:9836842', format: 'ome-zarr' },
      { ref: 'file:demo/nuclei.ome.tif', format: 'ome-tiff' },
    ];
    for (const input of inputs) {
      const rows = exportRows(run('succeeded', [artifact('labels.ome.tif', 10)], input));
      expect(rows.find((r) => r.kind === 'omeZarr')).toMatchObject({ available: false, reason: 'localZarrOnly' });
      expect(rows.find((r) => r.kind === 'csv')).toMatchObject({ reason: 'missing' });
    }
    const failedRemote = exportRows(run('failed', [], inputs[0]));
    expect(failedRemote.find((r) => r.kind === 'omeZarr')?.reason).toBe('localZarrOnly');
    expect(failedRemote.find((r) => r.kind === 'labels')?.reason).toBe('failedRun');
  });

  it('appends other artifacts with a format from the extension', () => {
    const rows = exportRows(run('succeeded', [artifact('qc_report.html', 2_000, 'text/html'), artifact('README', 10, 'text/plain')]));
    expect(rows.slice(-2).map((r) => [r.kind, r.name, r.format])).toEqual([
      ['other', 'qc_report.html', 'HTML'],
      ['other', 'README', 'text/plain'],
    ]);
  });
});
