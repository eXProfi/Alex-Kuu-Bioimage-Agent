import { useEffect, useId, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { FolderSearch } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { api, toErrorPayload, urls } from '../../api/client';
import { plateWells } from '../../lib/experiment';
import { qk, useAnalyzeExperiment, useCancelBatch, useExperiment, useExperiments } from '../../api/queries';
import { PLATE_FORMATS, STATS_METRICS, type BatchInfo, type DetectionReport, type Experiment, type ExperimentOp, type PlateFormat, type QuickPresetId, type StatsMetric } from '../../api/types';
import { Button, Chip, CopyButton, ErrorNote, Panel } from '../ui';
import './home.css';

const FOLDER_DRAG_TYPE = 'application/x-bia-data-folder';

function WatchFolder({ experiment, initialFolder }: { experiment: Experiment; initialFolder: string }) {
  const { t } = useTranslation();
  const client = useQueryClient();
  const id = experiment.experiment_id;
  const [folder, setFolder] = useState(initialFolder);
  const [settle, setSettle] = useState('30');
  const key = ['experiment-watch', id] as const;
  const status = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => api.watchStatus(id, signal),
    refetchInterval: ({ state }) => state.data?.active ? 1500 : false,
  });
  const change = useMutation({
    mutationFn: (active: boolean) => active
      ? api.startWatch(id, { folder: folder.trim(), settle_seconds: Number(settle) })
      : api.stopWatch(id),
    onSuccess: (value) => client.setQueryData(key, value),
  });
  const revision = status.data?.experiment_revision;
  useEffect(() => {
    if (revision != null && revision > experiment.revision) {
      void client.invalidateQueries({ queryKey: qk.experiment(id) });
    }
  }, [client, experiment.revision, id, revision]);
  const error = status.error ?? change.error;
  const active = status.data?.active ?? false;
  return (
    <Panel title={t('home.watchFolder')}>
      <form className="home-form" onSubmit={(event) => {
        event.preventDefault();
        if (!change.isPending && (active || folder.trim())) change.mutate(!active);
      }}>
        <label className="home-channel-field">{t('home.watchPath')}
          <input className="input" value={active ? status.data?.folder ?? folder : folder}
            onChange={(event) => setFolder(event.target.value)} disabled={active || change.isPending} required maxLength={1024} />
        </label>
        <label className="home-channel-field">{t('home.watchSettle')}
          <input className="input" type="number" min={1} max={600} step="any" value={settle}
            onChange={(event) => setSettle(event.target.value)} disabled={active || change.isPending} required />
        </label>
        <Button type="submit" disabledReason={
          change.isPending ? t('home.watchUpdating') : !active && !folder.trim() ? t('home.folderHint') : undefined
        }>{t(active ? 'home.stopWatch' : 'home.startWatch')}</Button>
      </form>
      <p role="status">{active ? t('home.watchPending', { count: status.data?.pending ?? 0 }) : t('home.watchInactive')}</p>
      {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      {status.data?.error ? <p role="alert">{status.data.error}</p> : null}
      {status.data?.skipped.length ? (
        <ul>{status.data.skipped.map((item) => <li key={item.path}>{item.path} · {item.reason}</li>)}</ul>
      ) : null}
    </Panel>
  );
}

function PlateResults({ experiment, info }: { experiment: Experiment; info?: BatchInfo | undefined }) {
  const { t, i18n } = useTranslation();
  const batchId = experiment.analysis.batch_id;
  const active = info?.state === 'queued' || info?.state === 'running';
  const projections = info?.items.filter((item) => item.state === 'succeeded' && item.focus_z === 'max').length ?? 0;
  const cancel = useCancelBatch();
  const wells = useQuery({
    queryKey: qk.experimentWells(experiment.experiment_id, experiment.revision, info?.counts.succeeded ?? 0),
    queryFn: ({ signal }) => api.experimentWells(experiment.experiment_id, signal),
    enabled: Boolean(info && !active && info.counts.succeeded > 0),
  });
  const table = wells.data?.revision === experiment.revision && wells.data.batch_id === batchId ? wells.data : undefined;
  const primary = experiment.analysis.preset?.metric ?? (experiment.analysis.marker_channel == null ? 'count' : 'positive_pct');
  const needsThreshold = primary === 'positive_pct' && table?.positive_threshold == null;
  const metric = needsThreshold ? 'marker_mean' : primary;
  const stats = useQuery({
    queryKey: qk.experimentStats(experiment.experiment_id, experiment.revision, info?.counts.succeeded ?? 0, metric, 'kruskal_dunn'),
    queryFn: ({ signal }) => api.experimentStats(experiment.experiment_id, { metric, test_family: 'kruskal_dunn' }, signal),
    enabled: table !== undefined,
  });
  const result = stats.data?.revision === experiment.revision && stats.data.batch_id === batchId ? stats.data : undefined;
  const groups = result?.groups;
  const number = new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 2 });
  const format = (value: number | null | undefined) => value == null ? '—' : number.format(value);
  const conditions = new Map(experiment.conditions.map((condition) => [condition.id, condition.name]));
  const error = cancel.error ?? wells.error ?? stats.error;

  if (!batchId) return null;
  return (
    <Panel title={t('home.plateResults')}>
      {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      {info ? (
        <>
          <p role="status">{t(`batch.state.${info.state}`)} · {t('home.plateProgress', {
            done: info.counts.succeeded, total: info.counts.total, failed: info.counts.failed,
          })}</p>
          {active ? <Button type="button" onClick={() => cancel.mutate(info.batch_id)} disabledReason={
            cancel.isPending ? t('home.cancellingPlate') : undefined
          }>{t('batch.cancel')}</Button> : null}
        </>
      ) : null}
      {wells.isFetching && !table ? <p role="status">{t('home.readingPlateResults')}</p> : null}
      {projections > 0 ? <p role="status">{t('home.focusFallbackCount', { count: projections })}</p> : null}
      {table ? (
        <>
          {needsThreshold ? <p>{t('home.thresholdRequired')}</p> : null}
          <div className="home-field-scroll" tabIndex={0} role="group" aria-label={t('home.wellResults')}>
            <table className="dtable">
              <thead><tr>
                <th scope="col">{t('home.well')}</th>
                <th scope="col">{t('home.condition')}</th>
                <th scope="col">{t('home.fieldsAnalysed')}</th>
                <th scope="col">{t('home.objects')}</th>
                {primary !== 'count' ? <th scope="col">{t(`home.metrics.${primary}`)}</th> : null}
                {needsThreshold ? <th scope="col">{t('home.metrics.marker_mean')}</th> : null}
              </tr></thead>
              <tbody>{table.rows.map((row) => (
                <tr key={row.well}>
                  <th scope="row">{row.well}</th>
                  <td>{row.condition ? conditions.get(row.condition) ?? row.condition : '—'}</td>
                  <td>{row.excluded ? t('home.excluded') : `${format(row.analysed_images)} / ${format(row.images)}`}</td>
                  <td>{format(row.count)}</td>
                  {primary !== 'count' ? <td>{format(row[primary])}</td> : null}
                  {needsThreshold ? <td>{format(row.marker_mean)}</td> : null}
                </tr>
              ))}</tbody>
            </table>
          </div>
          {groups?.length ? (
            <table className="dtable">
              <caption>{t('home.conditionResults')}</caption>
              <thead><tr>
                <th scope="col">{t('home.condition')}</th>
                <th scope="col">{t('home.wellsAnalysed')}</th>
                <th scope="col">{t('home.conditionMedian', { metric: t(`home.metrics.${metric}`) })}</th>
              </tr></thead>
              <tbody>{groups.map((group) => (
                <tr key={group.condition}><th scope="row">{group.name}</th>
                  <td>{format(group.n_wells)}</td><td>{format(group.median)}</td>
                </tr>
              ))}</tbody>
            </table>
          ) : null}
        </>
      ) : null}
      {result ? (
        <Panel title={t('home.report')} actions={<CopyButton text={result.methods_text} label={t('experiment.copyMethods')} />}>
          <div className="home-form">
            <a href={urls.experimentFile(result.files.url, 'report.html', true)}>{t('home.downloadReportHtml')}</a>
            <a href={urls.experimentFile(result.files.url, 'report.pdf', true)}>{t('home.downloadReportPdf')}</a>
          </div>
          <p>{result.methods_text}</p>
        </Panel>
      ) : null}
    </Panel>
  );
}

function PlateLayout({ experiment, disabled }: { experiment: Experiment; disabled: boolean }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const layout = useMutation({
    mutationFn: async (change: File | ExperimentOp) => api.editExperiment(experiment.experiment_id, {
      expected_revision: experiment.revision,
      ops: [change instanceof File ? { op: 'import_layout', csv: await change.text() } : change],
    }),
    onSuccess: (doc) => {
      queryClient.setQueryData(qk.experiment(doc.experiment_id), doc);
      void queryClient.invalidateQueries({ queryKey: qk.experimentList });
    },
  });
  return (
    <div className="home-form">
      <label className="home-channel-field">{t('home.plateLayout')}
        <input type="file" accept=".csv,text/csv" disabled={disabled || layout.isPending} onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) layout.mutate(file);
          event.target.value = '';
        }} />
      </label>
      {experiment.conditions.length ? (
        <label className="home-channel-field">{t('home.referenceCondition')}
          <select className="input" value={experiment.reference_condition ?? ''} disabled={disabled || layout.isPending}
            onChange={(event) => layout.mutate({ op: 'set_reference', condition: event.target.value })}>
            <option value="" disabled>{t('home.chooseReference')}</option>
            {experiment.conditions.map((condition) => <option value={condition.id} key={condition.id}>{condition.name}</option>)}
          </select>
        </label>
      ) : null}
      {layout.error ? <ErrorNote error={toErrorPayload(layout.error)} compact /> : null}
    </div>
  );
}

function DetectionPreview({ report }: { report: DetectionReport }) {
  const { t, i18n } = useTranslation();
  const number = new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 4 });
  return (
    <>
      <div className="home-summary">
        <span className="mono">{report.folder}</span>
        <Chip tone="cyan">{t('home.detectedCount', { count: report.fields.length })}</Chip>
        {report.plate_format ? <Chip>{t('home.plate', { count: report.plate_format })}</Chip> : null}
        {report.skipped.length > 0 ? <Chip tone="amber">{t('home.skippedCount', { count: report.skipped.length })}</Chip> : null}
      </div>
      {report.warnings.length > 0 ? (
        <ul className="home-detection-warnings">
          {report.warnings.map((warning) => <li key={warning.code}>{t(`home.warnings.${warning.code}`)}</li>)}
        </ul>
      ) : null}
      {report.fields.length > 0 ? (
        <div className="home-field-scroll" tabIndex={0} role="group" aria-label={t('home.detectionTitle')}>
          <table className="dtable">
            <thead>
              <tr>
                <th scope="col">{t('home.image')}</th>
                <th scope="col">{t('home.format')}</th>
                <th scope="col">{t('home.well')}</th>
                <th scope="col">{t('home.channels')}</th>
                <th scope="col">{t('home.pixelSize')}</th>
                <th scope="col" className="num">{t('home.planes')}</th>
              </tr>
            </thead>
            <tbody>
              {report.fields.map((field) => (
                <tr key={field.ref}>
                  <th scope="row" title={field.ref}>{field.name}</th>
                  <td>{field.format}</td>
                  <td className="mono">{field.well ?? '—'}</td>
                  <td>
                    <ul className="home-channel-list">
                      {field.channels.map((channel) => (
                        <li key={channel.index}>
                          <span>{channel.name}</span>
                          <Chip tone={channel.confidence === 'low' ? 'amber' : 'cyan'} title={channel.reason}>
                            {t(`home.roles.${channel.role}`)}
                            {channel.confidence === 'low' ? <span className="visually-hidden"> ({t('home.lowConfidence')})</span> : null}
                          </Chip>
                        </li>
                      ))}
                    </ul>
                  </td>
                  <td className="mono">{field.pixel_size ? [number.format(field.pixel_size.x), number.format(field.pixel_size.y)].join(' × ') + ' µm' : '—'}</td>
                  <td className="num">{number.format(field.size_z)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="muted">{t('home.empty')}</p>}
      {report.skipped.length > 0 ? (
        <details className="home-skipped">
          <summary>{t('home.skipped')}</summary>
          <ul>
            {report.skipped.map((file) => <li key={file.path}><span className="mono">{file.path}</span> · {file.reason}</li>)}
          </ul>
        </details>
      ) : null}
    </>
  );
}

function QuickControls({ report }: { report: DetectionReport & { preview_digest: string } }) {
  const { t } = useTranslation();
  const channelId = useId();
  const queryClient = useQueryClient();
  const channels = (report.fields[0]?.channels ?? []).filter((channel) =>
    report.fields.every((field) => field.channels.some((entry) => entry.index === channel.index)),
  );
  function suggested(role: 'nuclei' | 'marker') {
    const matches = channels.filter((channel) => report.fields.every((field) =>
      field.channels.some((entry) => entry.index === channel.index && entry.role === role && entry.confidence === 'high'),
    ));
    const [match, second] = matches;
    return match && !second ? String(match.index) : '';
  }
  const [name, setName] = useState(() => report.folder.split(/[\\/]/).filter(Boolean).at(-1)?.slice(0, 120) ?? '');
  const [nuclei, setNuclei] = useState(() => suggested('nuclei'));
  const [marker, setMarker] = useState(() => suggested('marker'));
  const [secondMarker, setSecondMarker] = useState('');
  const [plate, setPlate] = useState<PlateFormat | ''>(report.plate_format ?? '');
  const [wellOverrides, setWellOverrides] = useState<Record<string, string>>({});
  const availableWells = plate ? plateWells(plate) : [];
  const allMapped = report.fields.every((field) => availableWells.includes(wellOverrides[field.ref] ?? field.well ?? ''));
  const [presetId, setPresetId] = useState<QuickPresetId>('marker-positive');
  const [customMetric, setCustomMetric] = useState<StatsMetric>('count');
  const [diameter, setDiameter] = useState('');
  const [zMode, setZMode] = useState<'focus' | 'middle' | 'max' | 'fixed'>('focus');
  const [fixedZ, setFixedZ] = useState('0');
  const hasStack = report.fields.some((field) => field.size_z > 1);
  const lastCommonZ = report.fields.reduce((last, field) => Math.min(last, field.size_z - 1), Infinity);
  const estimate = useMutation({ mutationFn: api.estimateDiameter });
  const estimatedDiameter = estimate.variables?.plane?.c === Number(nuclei) && nuclei ? estimate.data : undefined;
  const [ring, setRing] = useState('5');
  const [threshold, setThreshold] = useState('');
  const catalog = useQuery({ queryKey: ['quick-presets'], queryFn: ({ signal }) => api.quickPresets(signal), staleTime: Infinity });
  const [undo, setUndo] = useState<Experiment['analysis']>();
  const confirm = useMutation({
    mutationFn: api.confirmQuickDetection,
    onSuccess: (doc) => {
      queryClient.setQueryData(qk.experiment(doc.experiment_id), doc);
      void queryClient.invalidateQueries({ queryKey: qk.experimentList });
    },
  });
  const trial = useMutation({
    mutationFn: ({ experiment_id, revision }: { experiment_id: string; revision: number }) =>
      api.startQuickTrial(experiment_id, revision),
  });
  const edit = useMutation({
    mutationFn: ({ experiment, restore }: { experiment: Experiment; restore?: Experiment['analysis'] }) =>
      api.editExperiment(experiment.experiment_id, {
        expected_revision: experiment.revision,
        ops: [{
          op: 'set_analysis',
          nuclear_channel: restore?.nuclear_channel ?? Number(nuclei),
        marker_channel: requiresMarker ? (restore ? restore.marker_channel ?? null : Number(marker)) : null,
        clear_marker: !requiresMarker,
        }],
      }),
    onSuccess: (experiment, variables) => {
      setUndo(variables.restore ? undefined : variables.experiment.analysis);
      setNuclei(String(experiment.analysis.nuclear_channel));
      setMarker(experiment.analysis.marker_channel == null ? '' : String(experiment.analysis.marker_channel));
      trial.reset();
      queryClient.setQueryData(qk.experiment(experiment.experiment_id), experiment);
      void queryClient.invalidateQueries({ queryKey: qk.experimentList });
    },
  });
  const project = useExperiment(confirm.data?.experiment_id ?? null);
  const experiment = project.data ?? confirm.data;
  const preset = experiment?.analysis.preset ?? catalog.data?.find((recipe) => recipe.id === presetId);
  const custom = !experiment && presetId === 'custom';
  const requiresMarker = custom ? !['count', 'area'].includes(customMetric) : preset?.requires_marker ?? true;
  const plateAnalysis = useMutation({
    mutationFn: (doc: Experiment) => api.analyzeExperiment(doc.experiment_id, {
      expected_revision: doc.revision,
      nuclear_channel: doc.analysis.nuclear_channel,
      marker_channel: doc.analysis.marker_channel ?? null,
      z: doc.analysis.z ?? null,
      best_focus: doc.analysis.best_focus ?? false,
      params: doc.analysis.params,
    }),
    onSuccess: async (info, doc) => {
      queryClient.setQueryData(qk.batch(info.batch_id), info);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: qk.experiment(doc.experiment_id) }),
        queryClient.invalidateQueries({ queryKey: qk.experimentList }),
        queryClient.invalidateQueries({ queryKey: qk.batchList }),
      ]);
    },
  });
  const plateBatch = useQuery({
    queryKey: qk.batch(experiment?.analysis.batch_id ?? ''),
    queryFn: ({ signal }) => api.batch(experiment!.analysis.batch_id!, signal),
    enabled: Boolean(experiment?.analysis.batch_id),
    refetchInterval: ({ state }) => ['queued', 'running'].includes(state.data?.state ?? '') ? 1000 : false,
  });
  const plateActive = ['queued', 'running'].includes(plateBatch.data?.state ?? '');
  const twoMarkers = preset?.metric === 'colocalization';
  const secondary = experiment ? String(experiment.analysis.second_marker_channel ?? '') : secondMarker;
  const choicesValid = Boolean(preset && nuclei && (!requiresMarker || (marker && nuclei !== marker)) &&
    (!twoMarkers || (secondary && secondary !== nuclei && secondary !== marker)));
  const channelsChanged = experiment != null &&
    (nuclei !== String(experiment.analysis.nuclear_channel) ||
      (requiresMarker && marker !== String(experiment.analysis.marker_channel)));
  const batchId = trial.data?.batch_id;
  const batch = useQuery({
    queryKey: ['home-quick-trial', batchId],
    queryFn: ({ signal }) => api.batch(batchId!, signal),
    enabled: Boolean(batchId),
    initialData: trial.data,
    refetchInterval: ({ state }) => ['queued', 'running'].includes(state.data?.state ?? '') ? 1000 : false,
  });
  const error = edit.error ?? confirm.error ?? trial.error ?? batch.error ?? project.error ?? plateAnalysis.error ?? plateBatch.error ?? catalog.error;

  if (!report.fields.length || !channels.length) {
    return <p className="muted">{t('home.needsMapping')}</p>;
  }
  return (
    <Panel title={t('home.analysisPreset')}>
      <form className="home-form" onSubmit={(event) => {
          event.preventDefault();
          if (!choicesValid || confirm.isPending || edit.isPending || trial.isPending || plateAnalysis.isPending || plateActive) return;
          if (experiment) {
            if (channelsChanged) edit.mutate({ experiment });
            return;
          }
          if (!name.trim() || !plate || !allMapped) return;
          confirm.mutate({
            folder: report.folder, name: name.trim(), preview_digest: report.preview_digest,
            nuclear_channel: Number(nuclei), marker_channel: requiresMarker ? Number(marker) : null,
            second_marker_channel: twoMarkers ? Number(secondMarker) : null,
            plate_format: plate, preset: presetId,
            well_overrides: wellOverrides,
            diameter_px: diameter === '' ? null : Number(diameter),
            z: zMode === 'fixed' ? Number(fixedZ) : zMode === 'focus' ? null : zMode,
            ...(custom ? { custom: {
              metric: customMetric,
              diameter_px: null,
              ring_px: Number(ring),
              positive_threshold: customMetric === 'positive_pct' && threshold !== '' ? Number(threshold) : null,
            } } : {}),
          });
        }}>
          {experiment ? null : (
            <>
              <div className="home-channel-field">
                <label htmlFor={`${channelId}-preset`}>{t('home.analysisPreset')}</label>
                <select id={`${channelId}-preset`} className="input" value={presetId} disabled={!catalog.data || confirm.isPending}
                  onChange={(event) => {
                    const id = catalog.data?.find((recipe) => recipe.id === event.target.value)?.id;
                    if (id) setPresetId(id);
                  }}>
                  {catalog.data?.map((recipe) => <option key={recipe.id} value={recipe.id}>{t(`home.presets.${recipe.id}`)}</option>)}
                </select>
              </div>
              {custom ? (
                <>
                  <label className="home-channel-field">{t('home.customMetric')}
                    <select className="input" value={customMetric} onChange={(event) => {
                      const metric = STATS_METRICS.find((item) => item === event.target.value);
                      if (metric) setCustomMetric(metric);
                    }}>
                      {STATS_METRICS.map((metric) => <option key={metric} value={metric}>{t(`home.metrics.${metric}`)}</option>)}
                    </select>
                  </label>
                  {requiresMarker ? (
                    <label className="home-channel-field">{t('home.customRing')}
                      <input className="input" type="number" min={1} max={50} step={1} value={ring} required onChange={(event) => setRing(event.target.value)} />
                    </label>
                  ) : null}
                  {customMetric === 'positive_pct' ? (
                    <label className="home-channel-field">{t('home.customThreshold')}
                      <input className="input" type="number" step="any" value={threshold} onChange={(event) => setThreshold(event.target.value)} />
                    </label>
                  ) : null}
                </>
              ) : null}
              <label>{t('home.experimentName')} <input className="input" value={name} onChange={(event) => setName(event.target.value)} maxLength={120} required /></label>
              <label>{t('home.plateFormat')}
                <select className="input" value={plate} onChange={(event) => setPlate(PLATE_FORMATS.find((format) => format === Number(event.target.value)) ?? '')} required>
                  <option value="">{t('home.selectPlate')}</option>
                  {PLATE_FORMATS.map((format) => <option key={format} value={format}>{format}</option>)}
                </select>
              </label>
            </>
          )}
          {([
            ['nuclei', nuclei, setNuclei],
            ['marker', marker, setMarker],
          ] as const).filter(([role]) => role === 'nuclei' || requiresMarker).map(([role, value, setValue]) => (
            <div className="home-channel-field" key={role}>
              <label htmlFor={`${channelId}-${role}`}>{t(`home.channelLabels.${role}`)}</label>
              <select id={`${channelId}-${role}`} className="input" value={value} onChange={(event) => setValue(event.target.value)} required>
                <option value="">{t('home.selectChannel')}</option>
                {channels.map((channel) => <option key={channel.index} value={channel.index}>{channel.index + 1} · {channel.name}</option>)}
              </select>
            </div>
          ))}
          {!experiment ? (
            <div className="home-form">
              <label className="home-channel-field">{t('home.customDiameter')}
                <input className="input" type="number" min={3} max={300} step="any" value={diameter}
                  onChange={(event) => setDiameter(event.target.value)} />
              </label>
              <Button type="button" disabledReason={estimate.isPending ? t('home.estimatingDiameter') : !nuclei ? t('home.chooseNuclei') : undefined}
                onClick={() => {
                  const first = report.fields[0];
                  if (first && nuclei) estimate.mutate({ ref: first.ref, plane: { c: Number(nuclei), z: null } });
                }}>{t('home.estimateDiameter')}</Button>
              {estimatedDiameter ? (
                <Button type="button" onClick={() => setDiameter(String(estimatedDiameter.suggested_px))}>
                  {t('home.useDiameter', { value: estimatedDiameter.suggested_px })}
                </Button>
              ) : null}
              {estimate.error ? <ErrorNote error={toErrorPayload(estimate.error)} compact /> : null}
            </div>
          ) : null}
          {!experiment && hasStack ? (
            <div className="home-form">
              <label className="home-channel-field" htmlFor={`${channelId}-z-mode`}>{t('home.zMode')}</label>
              <select id={`${channelId}-z-mode`} className="input" value={zMode} onChange={(event) => {
                const mode = event.target.value;
                if (mode === 'focus' || mode === 'middle' || mode === 'max' || mode === 'fixed') setZMode(mode);
              }}>
                <option value="focus">{t('home.zFocus')}</option>
                <option value="middle">{t('home.zMiddle')}</option>
                <option value="max">{t('home.zMax')}</option>
                <option value="fixed">{t('home.zFixed')}</option>
              </select>
              {zMode === 'fixed' ? (
                <label className="home-channel-field">{t('home.zIndex')}
                  <input className="input" type="number" value={fixedZ} min={0} max={lastCommonZ} step={1} required
                    onChange={(event) => setFixedZ(event.target.value)} />
                </label>
              ) : null}
            </div>
          ) : null}
          {!experiment && plate ? (
            <details className="home-well-overrides" open={!allMapped || undefined}>
              <summary>{t('home.reviewWells')}</summary>
              <datalist id={`${channelId}-wells`}>
                {availableWells.map((value) => <option value={value} key={value} />)}
              </datalist>
              <div className="home-field-scroll">
                {report.fields.map((field) => {
                  const well = wellOverrides[field.ref] ?? field.well ?? '';
                  return (
                    <label className="home-form" key={field.ref}>
                      {field.name}
                      <input className="input" list={`${channelId}-wells`} value={well} required maxLength={3}
                        onChange={(event) => {
                          const selected = event.target.value.trim().toUpperCase();
                          setWellOverrides((current) => {
                            const next = { ...current };
                            if (selected === field.well) delete next[field.ref];
                            else next[field.ref] = selected;
                            return next;
                          });
                        }} placeholder={t('home.chooseWell')} />
                    </label>
                  );
                })}
              </div>
            </details>
          ) : null}
          {twoMarkers ? (
            <label className="home-channel-field">{t('home.secondMarker')}
              <select className="input" value={secondary} onChange={(event) => setSecondMarker(event.target.value)} required disabled={Boolean(experiment)}>
                <option value="">{t('home.selectChannel')}</option>
                {channels.map((channel) => <option key={channel.index} value={channel.index}>{channel.index + 1} · {channel.name}</option>)}
              </select>
            </label>
          ) : null}
          <Button type="submit" variant="primary" disabledReason={
            confirm.isPending || edit.isPending ? t('home.confirming') : trial.isPending ? t('home.startingTrial')
              : plateAnalysis.isPending || plateActive ? t('home.plateInProgress')
              : !choicesValid ? t(twoMarkers ? 'home.chooseThreeChannels' : requiresMarker ? 'home.chooseDistinct' : 'home.chooseNuclei') : experiment
                ? (!channelsChanged ? t('home.changeChannels') : undefined)
                : (!name.trim() || !plate ? t('home.completeSetup') : !allMapped ? t('home.assignAllWells') : undefined)
          }>{t(experiment ? 'home.saveChannels' : 'home.confirmDetection')}</Button>
      </form>
      {experiment ? (
        <>
          <p role="status">{t('home.saved', { name: experiment.name, revision: experiment.revision })}</p>
          {preset ? <p>{t(`home.presets.${preset.id}`)}</p> : null}
          {experiment.analysis.params.diameter_px != null ? (
            <p>{t('home.savedDiameter', { value: experiment.analysis.params.diameter_px })}</p>
          ) : null}
          {experiment.analysis.best_focus ? <p>{t('home.bestFocus')}</p> : null}
          {undo ? (
            <Button type="button" onClick={() => edit.mutate({ experiment, restore: undo })}
              disabledReason={edit.isPending ? t('home.confirming') : trial.isPending ? t('home.startingTrial')
                : plateAnalysis.isPending || plateActive ? t('home.plateInProgress') : undefined}>
              {t('home.undoChannels')}
            </Button>
          ) : null}
          <Button type="button" onClick={() => trial.mutate(experiment)} disabledReason={
            trial.isPending ? t('home.startingTrial') : edit.isPending ? t('home.confirming')
              : channelsChanged ? t('home.saveChannelsFirst') : report.fields.length < 3 ? t('home.needsThree') : undefined
          }>{t('home.tryThree')}</Button>
          <Button type="button" variant="primary" onClick={() => plateAnalysis.mutate(experiment)} disabledReason={
            plateAnalysis.isPending || plateActive ? t('home.plateInProgress') : edit.isPending ? t('home.confirming')
              : channelsChanged ? t('home.saveChannelsFirst') : undefined
          }>{plateBatch.data && ['failed', 'partial', 'cancelled'].includes(plateBatch.data.state)
            ? t('batch.resume') : t('home.analyzePlate')}</Button>
        </>
      ) : null}
      {experiment ? (
        <>
          <PlateLayout experiment={experiment} disabled={edit.isPending || plateAnalysis.isPending || plateActive} />
          <WatchFolder experiment={experiment} initialFolder={report.folder} />
          <PlateResults experiment={experiment} info={plateBatch.data} />
        </>
      ) : null}
      {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      {batch.data ? (
        <ul className="home-trial-fields">
          {batch.data.items.map((item) => (
            <li key={item.index}>
              <strong>{item.name}</strong> · {t(`batch.itemState.${item.state}`)}
              {item.state === 'succeeded' && item.focus_z === 'max' ? <p>{t('home.focusFallback')}</p> : null}
              {item.error ? <ErrorNote error={item.error} compact /> : null}
              {item.state === 'succeeded' && item.run_id ? (
                <img src={urls.artifact(item.run_id, 'overlay.png')} alt={t('home.overlay', { name: item.name })} />
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </Panel>
  );
}

function SavedExperiment({ id }: { id: string }) {
  const { t } = useTranslation();
  const project = useExperiment(id);
  const experiment = project.data;
  const batchId = experiment?.analysis.batch_id;
  const batch = useQuery({
    queryKey: qk.batch(batchId ?? ''),
    queryFn: ({ signal }) => api.batch(batchId!, signal),
    enabled: Boolean(batchId),
    refetchInterval: ({ state }) => ['queued', 'running'].includes(state.data?.state ?? '') ? 1000 : false,
  });
  const analyze = useAnalyzeExperiment();
  const active = ['queued', 'running'].includes(batch.data?.state ?? '');
  const resumable = ['partial', 'failed', 'cancelled'].includes(batch.data?.state ?? '');
  const error = project.error ?? batch.error ?? analyze.error;
  if (!experiment) return error ? <ErrorNote error={toErrorPayload(error)} compact /> : null;
  return (
    <Panel title={experiment.name}>
      {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      <Button type="button" onClick={() => analyze.mutate({
        id, body: {
          expected_revision: experiment.revision,
          z: experiment.analysis.z ?? null,
          best_focus: experiment.analysis.best_focus ?? false,
          params: experiment.analysis.params,
        },
      })} disabledReason={
        active || analyze.isPending ? t('home.plateInProgress')
          : !experiment.images.length ? t('home.needsMapping') : undefined
      }>{t(resumable ? 'batch.resume' : 'home.analyzePlate')}</Button>
      <PlateLayout experiment={experiment} disabled={active || analyze.isPending} />
      <WatchFolder experiment={experiment} initialFolder="" />
      <PlateResults experiment={experiment} info={batch.data} />
    </Panel>
  );
}

export function HomeTab() {
  const { t } = useTranslation();
  const [folder, setFolder] = useState('');
  const [browse, setBrowse] = useState<string | null>(null);
  const folders = useQuery({
    queryKey: ['quick-folders', browse],
    queryFn: ({ signal }) => api.quickFolders(browse ?? '.', signal),
    enabled: browse !== null,
  });
  const [picked, setPicked] = useState('');
  const experiments = useExperiments();
  const input = useId();
  const hint = useId();
  const scan = useMutation({ mutationFn: api.detectFolder });
  const resultIsCurrent = scan.variables === folder.trim();

  function detect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (folder.trim() && !scan.isPending) scan.mutate(folder.trim());
  }

  function scanFolder(path: string) {
    if (!path || path.length > 1024 || scan.isPending) return;
    setFolder(path);
    setBrowse(null);
    scan.mutate(path);
  }

  return (
    <div className="home-page">
      <h1 className="home-title">{t('home.title')}</h1>
      {experiments.data?.length ? (
        <Panel title={t('home.recentExperiments')} bodyClassName="home-data">
          <label htmlFor={`${input}-recent`}>{t('home.openExperiment')}</label>
          <select className="input" id={`${input}-recent`} value={picked} onChange={(event) => setPicked(event.target.value)}>
            <option value="">{t('home.newAnalysis')}</option>
            {experiments.data.map((doc) => <option key={doc.experiment_id} value={doc.experiment_id}>{doc.name}</option>)}
          </select>
        </Panel>
      ) : null}
      {experiments.error ? <ErrorNote error={toErrorPayload(experiments.error)} compact /> : null}
      {picked ? <SavedExperiment key={picked} id={picked} /> : null}
      <div className="home-panels" hidden={Boolean(picked)}>
      <Panel title={t('home.dataTitle')} bodyClassName="home-data">
        <form className="home-form home-folder-drop" onSubmit={detect}
          onDragOver={(event) => {
            if (!event.dataTransfer.types.includes(FOLDER_DRAG_TYPE)) return;
            event.preventDefault();
            event.dataTransfer.dropEffect = scan.isPending ? 'none' : 'copy';
          }}
          onDrop={(event) => {
            if (!event.dataTransfer.types.includes(FOLDER_DRAG_TYPE)) return;
            event.preventDefault();
            scanFolder(event.dataTransfer.getData(FOLDER_DRAG_TYPE));
          }}>
          <div className="home-folder-field">
            <label htmlFor={input}>{t('home.folder')}</label>
            <input className="input" id={input} value={folder} onChange={(event) => setFolder(event.target.value)} aria-describedby={hint} maxLength={1024} required />
          </div>
          <Button type="submit" variant="primary" icon={<FolderSearch size={16} aria-hidden="true" />} disabledReason={scan.isPending ? t('home.scanning') : !folder.trim() ? t('home.folderHint') : undefined}>
            {t('home.detect')}
          </Button>
          <Button type="button" onClick={() => setBrowse(browse === null ? '.' : null)}>
            {t(browse === null ? 'home.browseFolders' : 'home.closeFolders')}
          </Button>
        </form>
        <p id={hint} className="muted">{t('home.folderHint')} {t('home.dragFolderHint')}</p>
        {browse !== null ? (
          <div className="home-data" role="group" aria-label={t('home.browseFolders')}>
            {folders.error ? <ErrorNote error={toErrorPayload(folders.error)} compact /> : null}
            {folders.data ? (
              <>
                <p className="mono">{folders.data.folder}</p>
                <div className="home-form">
                  {folders.data.parent !== null ? (
                    <Button type="button" onClick={() => setBrowse(folders.data?.parent ?? '.')}>{t('home.parentFolder')}</Button>
                  ) : null}
                  <Button type="button" disabledReason={scan.isPending ? t('home.scanning') : undefined} onClick={() => {
                    if (!folders.data) return;
                    scanFolder(folders.data.folder);
                  }}>{t('home.scanThisFolder')}</Button>
                </div>
                {folders.data.children.length ? (
                  <ul>{folders.data.children.map((child) => (
                    <li key={child} draggable onDragStart={(event) => {
                      event.dataTransfer.effectAllowed = 'copy';
                      event.dataTransfer.setData(FOLDER_DRAG_TYPE, child);
                    }}><Button type="button" onClick={() => setBrowse(child)}>{child.split('/').at(-1)}</Button></li>
                  ))}</ul>
                ) : null}
              </>
            ) : null}
          </div>
        ) : null}
      </Panel>
      <Panel title={t('home.detectionTitle')} bodyClassName="home-detection">
        {scan.isPending ? <p className="muted" role="status">{t('home.scanning')}</p> : null}
        {resultIsCurrent && scan.error ? <ErrorNote error={toErrorPayload(scan.error)} compact /> : null}
        {resultIsCurrent && scan.data ? <DetectionPreview report={scan.data} /> : null}
        {!scan.isPending && (!resultIsCurrent || (!scan.data && !scan.error)) ? <p className="muted">{t('home.prompt')}</p> : null}
      </Panel>
      {resultIsCurrent && scan.data && !scan.isPending ? <QuickControls key={scan.data.preview_digest} report={scan.data} /> : null}
      </div>
    </div>
  );
}
