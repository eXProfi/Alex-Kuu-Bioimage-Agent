import { useMemo } from 'react';
import { useQueries } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { api, toErrorPayload } from '../../api/client';
import { qk, useClassifiers } from '../../api/queries';
import type { ClassFractions, Condition, WellRow } from '../../api/types';
import { ErrorNote, Panel } from '../ui';

const RUNS_PER_REQUEST = 100;

export function ClassFractionsPanel({ conditions, wells }: { conditions: Condition[]; wells: WellRow[] }) {
  const { t, i18n } = useTranslation();
  const runIdsByCondition = useMemo(() => {
    const groups = new Map<string, Set<string>>();
    for (const well of wells) {
      if (well.excluded || !well.condition || well.run_ids.length === 0) continue;
      const runIds = groups.get(well.condition) ?? new Set<string>();
      for (const runId of well.run_ids) runIds.add(runId);
      groups.set(well.condition, runIds);
    }
    return groups;
  }, [wells]);
  const batches = useMemo(() => {
    const runIds = [...new Set([...runIdsByCondition.values()].flatMap((ids) => [...ids]))].sort();
    const slices: string[][] = [];
    for (let i = 0; i < runIds.length; i += RUNS_PER_REQUEST) {
      slices.push(runIds.slice(i, i + RUNS_PER_REQUEST));
    }
    return slices;
  }, [runIdsByCondition]);
  const queries = useQueries({
    queries: batches.map((ids) => ({
      queryKey: qk.classFractions(ids),
      queryFn: ({ signal }: { signal: AbortSignal }) => api.classFractions(ids, signal),
    })),
  });
  const classifiers = useClassifiers();
  const names = new Map(classifiers.data?.map((classifier) => [classifier.classifier_id, classifier.name]));
  const classifiedByRun = new Map(queries.flatMap((query) => query.data ?? []).map((run) => [run.run_id, run]));
  const error = queries.find((query) => query.error)?.error;
  const loading = queries.some((query) => query.isPending);
  const number = new Intl.NumberFormat(i18n.language);
  const percent = new Intl.NumberFormat(i18n.language, { style: 'percent', maximumFractionDigits: 1 });
  const rows = conditions.flatMap((condition) => {
    const runIds = runIdsByCondition.get(condition.id);
    if (!runIds) return [];
    const byClassifier = new Map<string, ClassFractions[]>();
    for (const runId of runIds) {
      const run = classifiedByRun.get(runId);
      if (!run) continue;
      const group = byClassifier.get(run.classifier_id) ?? [];
      group.push(run);
      byClassifier.set(run.classifier_id, group);
    }
    return [...byClassifier.entries()].flatMap(([classifier, runs]) => {
      const first = runs[0];
      if (!first) return [];
      const total = runs.reduce((sum, run) => sum + run.total, 0);
      return first.class_names.map((name, index) => {
        const count = runs.reduce((sum, run) => sum + (run.counts[index] ?? 0), 0);
        return (
          <tr key={JSON.stringify([condition.id, classifier, index])}>
            <th scope="row">{condition.name}</th>
            <td>{names.get(classifier) ?? classifier}</td>
            <td>{name}</td>
            <td className="num">{number.format(count)}</td>
            <td className="num">{total ? percent.format(count / total) : '—'}</td>
            <td className="num">{number.format(runs.length)} / {number.format(runIds.size)}</td>
          </tr>
        );
      });
    });
  });
  if (batches.length === 0) return null;
  const title = t('experiment.classFractions.title');
  return (
    <Panel title={title} className="exp-results-panel">
      {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      {loading ? <p className="muted pad" role="status">{t('experiment.classFractions.loading')}</p> : null}
      {!loading && !error && rows.length === 0 ? <p className="muted pad">{t('experiment.classFractions.empty')}</p> : null}
      {rows.length > 0 ? (
        <div className="exp-scroll" role="group" aria-label={title} tabIndex={0}>
          <table className="dtable">
            <thead>
              <tr>
                <th scope="col">{t('experiment.cols.condition')}</th>
                <th scope="col">{t('experiment.classFractions.classifier')}</th>
                <th scope="col">{t('experiment.classFractions.class')}</th>
                <th scope="col" className="num">{t('experiment.classFractions.objects')}</th>
                <th scope="col" className="num">{t('experiment.classFractions.fraction')}</th>
                <th scope="col" className="num">{t('experiment.classFractions.coverage')}</th>
              </tr>
            </thead>
            <tbody>{rows}</tbody>
          </table>
        </div>
      ) : null}
    </Panel>
  );
}
