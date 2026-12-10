/**
 * QC findings of the open run (task_0011, control C7): thumbnail, issue,
 * metric and the suggested action. Selecting a row picks its labels and zooms
 * the editing pane to the finding; the action button applies the correction to
 * the label draft (merge, delete, ignore) or starts the split tool.
 */

import { Ban, GitMerge, Scissors, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { urls } from '../../api/client';
import { useQc } from '../../api/queries';
import type { QcAction, QcFinding, RunManifest } from '../../api/types';
import type { HistoryEntry } from '../../lib/labelDraft';
import { useSegmentation } from '../../state/segmentation';
import { Button, Chip, Panel } from '../ui';
import { applyEdit, mergePicked } from './edit';

/** Rows shown at once; the rest are summarised (border findings can be numerous). */
const QC_ROW_LIMIT = 100;

const ACTION_ICON: Record<QcAction, React.ReactNode> = {
  merge: <GitMerge size={13} aria-hidden="true" />,
  split: <Scissors size={13} aria-hidden="true" />,
  delete: <Trash2 size={13} aria-hidden="true" />,
  ignore: <Ban size={13} aria-hidden="true" />,
};

const ACTION_KIND: Record<QcAction, HistoryEntry['kind']> = { merge: 'merge', split: 'split', delete: 'delete', ignore: 'ignore' };

export function labelList(labels: readonly number[]): string {
  if (labels.length === 0) return '—';
  const sorted = [...labels].sort((a, b) => a - b);
  const consecutive = sorted.every((v, i) => i === 0 || v === sorted[i - 1]! + 1);
  if (sorted.length > 2 && consecutive) return `#${sorted[0]}–#${sorted[sorted.length - 1]}`;
  if (sorted.length > 4) return `${sorted.slice(0, 3).map((l) => `#${l}`).join(', ')} +${sorted.length - 3}`;
  return sorted.map((l) => `#${l}`).join(', ');
}

/** True when an applied draft entry already carried out the finding's action on its labels. */
function resolved(finding: QcFinding, applied: readonly HistoryEntry[]): boolean {
  return applied.some((e) => e.kind === ACTION_KIND[finding.action] && finding.labels.every((l) => e.labels.includes(l)));
}

export function QcPanel({ runB, editable }: { runB: RunManifest | null; editable: boolean }) {
  const { t } = useTranslation();
  const bId = runB?.status === 'succeeded' ? runB.run_id : null;
  const qc = useQc(bId);
  const draft = useSegmentation((s) => s.draft);
  const draftRun = useSegmentation((s) => s.draftRun);
  useSegmentation((s) => s.draftVersion);
  const applied = draft && draftRun === bId ? draft.entries.slice(0, draft.cursor) : [];
  const downsample = runB?.input.downsample ?? 1;

  const zoom = (finding: QcFinding) => {
    const s = useSegmentation.getState();
    const [x0, y0, x1, y1] = finding.bbox;
    s.setPicked([...finding.labels]);
    s.requestFocus({ x0: x0 / downsample, y0: y0 / downsample, x1: x1 / downsample, y1: y1 / downsample });
  };

  const act = (finding: QcFinding) => {
    zoom(finding);
    const s = useSegmentation.getState();
    if (finding.action === 'merge') mergePicked();
    else if (finding.action === 'delete') applyEdit((d) => d.deleteLabels(finding.labels));
    else if (finding.action === 'ignore') applyEdit((d) => d.ignore(finding.labels));
    else {
      s.setTool('split');
      s.setPicked([...finding.labels]);
      s.setNotice('draw-cut');
    }
  };

  const findings = qc.data ?? [];
  const shown = findings.slice(0, QC_ROW_LIMIT);
  const readOnly = editable ? null : t('seg.correct.readOnly');

  return (
    <Panel title={t('seg.qc.title')} className="seg-qc" actions={findings.length ? <Chip>{t('seg.qc.count', { count: findings.length })}</Chip> : null}>
      {!bId ? (
        <p className="muted pad">{t('seg.compare.noRun')}</p>
      ) : qc.isLoading ? (
        <p className="muted pad">{t('common.loading')}</p>
      ) : findings.length === 0 ? (
        <p className="muted pad">{t('seg.qc.none')}</p>
      ) : (
        <div className="seg-qc-scroll">
          <table className="seg-qc-table">
            <thead>
              <tr>
                <th scope="col">{t('seg.qc.object')}</th>
                <th scope="col">{t('seg.qc.preview')}</th>
                <th scope="col">{t('seg.qc.issue')}</th>
                <th scope="col">{t('seg.qc.metric')}</th>
                <th scope="col">{t('seg.qc.action')}</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((finding, index) => {
                const done = resolved(finding, applied);
                const names = labelList(finding.labels);
                return (
                  <tr key={`${finding.flag}-${finding.labels.join('-')}`} className={done ? 'done' : undefined} onClick={() => zoom(finding)}>
                    <td>
                      <button
                        type="button"
                        className="seg-qc-object"
                        aria-label={t('seg.qc.zoomTo', { labels: names })}
                        onClick={(e) => {
                          e.stopPropagation();
                          zoom(finding);
                        }}
                      >
                        <span className={`seg-dot flag-${finding.flag}`} aria-hidden="true" />
                        <span className="mono">{names}</span>
                      </button>
                    </td>
                    <td>
                      <img className="seg-qc-thumb" src={urls.qcThumbnail(bId, index)} width={64} height={64} alt="" loading="lazy" />
                    </td>
                    <td>
                      <span>{t(`qcFlags.${finding.flag}`)}</span>
                      <span className="muted small seg-qc-message">{finding.message}</span>
                    </td>
                    <td className="mono small">{finding.metric}</td>
                    <td>
                      {done ? (
                        <Chip tone="green">{t('seg.qc.applied')}</Chip>
                      ) : (
                        <Button
                          icon={ACTION_ICON[finding.action]}
                          disabledReason={readOnly}
                          tooltip={finding.suggestion}
                          onClick={(e) => {
                            e.stopPropagation();
                            act(finding);
                          }}
                        >
                          {t(`seg.qc.actions.${finding.action}`)}
                        </Button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {findings.length > shown.length ? <p className="muted small pad">{t('seg.qc.more', { count: findings.length - shown.length })}</p> : null}
        </div>
      )}
    </Panel>
  );
}
