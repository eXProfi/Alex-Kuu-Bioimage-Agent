/**
 * TanStack Query bindings for the REST API. Query keys are the single cache
 * identity used by the event bridge to update or invalidate data.
 */

import {
  keepPreviousData,
  QueryClient,
  useInfiniteQuery,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';
import { ApiError, api, type MeasurementsQuery, type SummaryQuery } from './client';
import { parseNpy } from '../lib/npy';
import type {
  AssistantContext,
  AnalyzeExperimentRequest,
  BatchInfo,
  BatchRequest,
  CreateExperimentRequest,
  Experiment,
  ExperimentOp,
  PlateImportRequest,
  StatsMetric,
  TestFamily,
  ClassifierApplyRequest,
  ClassifierTrainRequest,
  DiameterRequest,
  EditSummary,
  EvaluateRequest,
  JobInfo,
  LogLevelName,
  McpCallRecord,
  PruneRequest,
  RunHistoryItem,
  SegmentRequest,
  TelemetryWindow,
  ModelStatusRequest,
  ModelsPage,
  RegistryState,
  TrainingJob,
  TrainingRequest,
} from './types';

export const qk = {
  status: ['status'] as const,
  metadata: (ref: string) => ['metadata', ref] as const,
  histogram: (ref: string, t: number, c: number, z: number, level: number) => ['histogram', ref, t, c, z, level] as const,
  runs: ['runs'] as const,
  runsRecent: ['runs', 'recent'] as const,
  runsForRef: (ref: string) => ['runs', 'ref', ref] as const,
  runHistory: ['runs', 'history'] as const,
  lineage: (runId: string) => ['runs', 'lineage', runId] as const,
  compare: (a: string, b: string) => ['runs', 'compare', a, b] as const,
  reproduceReport: (runId: string, newRun: string) => ['runs', 'reproduce', runId, newRun] as const,
  groundTruth: ['evaluation', 'ground-truth'] as const,
  evaluations: ['evaluation', 'list'] as const,
  evaluation: (evalId: string) => ['evaluation', 'report', evalId] as const,
  tracking: ['evaluation', 'tracking'] as const,
  run: (runId: string) => ['run', runId] as const,
  measurements: (runId: string, q: MeasurementsQuery) =>
    ['measurements', runId, q.filter ?? '', q.sort ?? '', q.descending ?? false, (q.columns ?? []).join(','), q.limit ?? 0, q.offset ?? -1] as const,
  measurementSummary: (runId: string, q: SummaryQuery) =>
    ['measurements', runId, 'summary', q.filter ?? '', q.histogram ?? '', q.x ?? '', q.y ?? '', q.bins ?? 0, q.sample ?? 0] as const,
  filterCheck: (runId: string, text: string) => ['measurements', runId, 'check', text] as const,
  savedFilters: (runId: string) => ['saved-filters', runId] as const,
  object: (runId: string, label: number) => ['object', runId, label] as const,
  qc: (runId: string) => ['qc', runId] as const,
  jobs: ['jobs'] as const,
  mcpCalls: ['mcp', 'calls'] as const,
  mcpClients: ['mcp', 'clients'] as const,
  mcpCall: (callId: string) => ['mcp', 'call', callId] as const,
  mcpLimits: ['mcp', 'limits'] as const,
  coldStart: ['mcp', 'cold-start'] as const,
  assistant: ['assistant', 'status'] as const,
  conversation: (id: string) => ['assistant', 'conversation', id] as const,
  images: (query: string) => ['images', query] as const,
  browse: (query: string, folder: string) => ['browse', query, folder] as const,
  batches: ['batches'] as const,
  batchList: ['batches', 'list'] as const,
  batch: (batchId: string) => ['batches', 'detail', batchId] as const,
  segmentParams: ['segment', 'params'] as const,
  compareObjects: (a: string, b: string) => ['runs', 'compare-objects', a, b] as const,
  labels: (runId: string) => ['labels', runId] as const,
  runLog: (runId: string) => ['run-log', runId] as const,
  deploy: ['deploy', 'targets'] as const,
  telemetry: (windowS: number) => ['deploy', 'telemetry', windowS] as const,
  storeUsage: ['deploy', 'store'] as const,
  logs: (level: string) => ['deploy', 'logs', level] as const,
  ci: ['deploy', 'ci'] as const,
  experiments: ['experiments'] as const,
  experimentList: ['experiments', 'list'] as const,
  experiment: (id: string) => ['experiments', 'doc', id] as const,
  /** Newest revision announced by `experiment.updated` events (set by the event bridge). */
  experimentRemote: (id: string) => ['experiments', 'remote', id] as const,
  experimentWells: (id: string, revision: number, done: number) => ['experiments', 'wells', id, revision, done] as const,
  experimentStats: (id: string, revision: number, done: number, metric: string, family: string) =>
    ['experiments', 'stats', id, revision, done, metric, family] as const,
  plateFixture: ['fixtures', 'f5'] as const,
  trainingSet: (project: string) => ['training', 'set', project] as const,
  trainingJobs: ['training', 'jobs'] as const,
  trainingJob: (trainingId: string) => ['training', 'job', trainingId] as const,
  activeLearning: (project: string) => ['training', 'active', project] as const,
  models: ['models', 'page'] as const,
  modelVersion: (version: string) => ['models', 'version', version] as const,
  classifiers: ['classifiers'] as const,
  classFractions: (runIds: readonly string[]) => ['classifiers', 'fractions', runIds.join(',')] as const,
};

export const MCP_CALL_LIMIT = 500;
export const RUN_HISTORY_LIMIT = 500;
export const TRACKING_LIMIT = 50;
export const MEASUREMENT_ROW_LIMIT = 5000;
export const BATCH_LIST_LIMIT = 50;
/** Page size of the image browser (IDR containers and data-root folders). */
export const BROWSE_PAGE = 25;

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        gcTime: 10 * 60_000,
        refetchOnWindowFocus: false,
        retry: (count, error) => (error instanceof ApiError && !error.network ? false : count < 2),
      },
    },
  });
}

export function useStatus() {
  return useQuery({
    queryKey: qk.status,
    queryFn: ({ signal }) => api.status(signal),
    refetchInterval: (query) => (query.state.status === 'error' ? 5_000 : 60_000),
    retry: false,
  });
}

export function useMetadata(ref: string | null) {
  return useQuery({
    queryKey: qk.metadata(ref ?? ''),
    queryFn: ({ signal }) => api.metadata(ref as string, signal),
    enabled: ref !== null,
    staleTime: Infinity,
  });
}

export interface HistogramPlane {
  t: number;
  c: number;
  z: number;
  level: number;
}

export function useHistograms(ref: string | null, planes: readonly HistogramPlane[]) {
  return useQueries({
    queries: planes.map((p) => ({
      queryKey: qk.histogram(ref ?? '', p.t, p.c, p.z, p.level),
      queryFn: ({ signal }: { signal: AbortSignal }) => api.histogram(ref as string, p, 256, signal),
      enabled: ref !== null,
      staleTime: Infinity,
      placeholderData: keepPreviousData,
    })),
  });
}

export function useRecentRuns() {
  return useQuery({
    queryKey: qk.runsRecent,
    queryFn: ({ signal }) => api.runs({ limit: 100 }, signal),
  });
}

export function useRunsForRef(ref: string | null) {
  return useQuery({
    queryKey: qk.runsForRef(ref ?? ''),
    queryFn: ({ signal }) => api.runs({ ref: ref as string, limit: 50 }, signal),
    enabled: ref !== null,
  });
}

export function useRun(runId: string | null) {
  return useQuery({
    queryKey: qk.run(runId ?? ''),
    queryFn: ({ signal }) => api.run(runId as string, signal),
    enabled: runId !== null,
    staleTime: Infinity,
  });
}

export function useMeasurements(runId: string | null, q: MeasurementsQuery, enabled = true) {
  return useQuery({
    queryKey: qk.measurements(runId ?? '', q),
    queryFn: ({ signal }) => api.measurements(runId as string, q, signal),
    enabled: runId !== null && enabled,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });
}

export function useMeasurementSummary(runId: string | null, q: SummaryQuery) {
  return useQuery({
    queryKey: qk.measurementSummary(runId ?? '', q),
    queryFn: ({ signal }) => api.measurementSummary(runId as string, q, signal),
    enabled: runId !== null,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });
}

/** Server validation of filter text (runs are immutable, so results never go stale). */
export function useFilterCheck(runId: string | null, text: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.filterCheck(runId ?? '', text),
    queryFn: ({ signal }) => api.checkFilter(runId as string, text, signal),
    enabled: runId !== null && enabled,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });
}

export function useSavedFilters(runId: string | null) {
  return useQuery({
    queryKey: qk.savedFilters(runId ?? ''),
    queryFn: ({ signal }) => api.savedFilters(runId as string, signal),
    enabled: runId !== null,
  });
}

export function useSaveFilter(runId: string | null) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ name, filter }: { name: string; filter: string }) => api.saveFilter(runId as string, name, filter),
    onSuccess: (data) => client.setQueryData(qk.savedFilters(data.run_id), data),
  });
}

export function useDeleteFilter(runId: string | null) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => api.deleteFilter(runId as string, name),
    onSuccess: (data) => client.setQueryData(qk.savedFilters(data.run_id), data),
  });
}

export function useObjectDetails(runId: string | null, labels: readonly number[]) {
  return useQueries({
    queries: labels.map((label) => ({
      queryKey: qk.object(runId ?? '', label),
      queryFn: ({ signal }: { signal: AbortSignal }) => api.object(runId as string, label, signal),
      enabled: runId !== null,
      staleTime: Infinity,
    })),
  });
}

export function useQc(runId: string | null) {
  return useQuery({
    queryKey: qk.qc(runId ?? ''),
    queryFn: ({ signal }) => api.qc(runId as string, signal),
    enabled: runId !== null,
    staleTime: Infinity,
  });
}

export function useJobs() {
  return useQuery({
    queryKey: qk.jobs,
    queryFn: ({ signal }) => api.jobs(signal),
    select: sortJobs,
  });
}

export function sortJobs(jobs: JobInfo[]): JobInfo[] {
  return [...jobs].sort((a, b) => (a.created_at < b.created_at ? 1 : a.created_at > b.created_at ? -1 : 0));
}

export function useMcpCalls() {
  return useQuery({
    queryKey: qk.mcpCalls,
    queryFn: ({ signal }) => api.mcpCalls(MCP_CALL_LIMIT, signal),
    select: (calls: McpCallRecord[]) => [...calls].sort((a, b) => (a.ts < b.ts ? 1 : a.ts > b.ts ? -1 : 0)),
  });
}

export function useMcpClients() {
  return useQuery({ queryKey: qk.mcpClients, queryFn: ({ signal }) => api.mcpClients(signal) });
}

export function useImageSearch(text: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.images(text),
    queryFn: ({ signal }) => api.images({ query: text, limit: 8 }, signal),
    enabled: enabled && text.trim().length >= 2,
    staleTime: 15_000,
  });
}

/** Inserts or replaces a job in the cached job list. */
export function upsertJob(client: QueryClient, job: JobInfo): void {
  client.setQueryData<JobInfo[]>(qk.jobs, (old) => {
    if (!old) return [job];
    const idx = old.findIndex((j) => j.job_id === job.job_id);
    if (idx === -1) return [job, ...old];
    const next = old.slice();
    next[idx] = job;
    return next;
  });
}

export function useStartSegmentation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: SegmentRequest) => api.segment(request),
    onSuccess: (job) => {
      upsertJob(client, job);
      void client.invalidateQueries({ queryKey: qk.status });
    },
  });
}

export function useCancelJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => api.cancelJob(jobId),
    onSuccess: (job) => upsertJob(client, job),
  });
}

// ----------------------------------------------------------------------------- provenance and evaluation (task_0005)

export function useRunHistory() {
  return useQuery({ queryKey: qk.runHistory, queryFn: ({ signal }) => api.runHistory(RUN_HISTORY_LIMIT, signal) });
}

export function useLineage(runId: string | null) {
  return useQuery({
    queryKey: qk.lineage(runId ?? ''),
    queryFn: ({ signal }) => api.lineage(runId as string, signal),
    enabled: runId !== null,
    placeholderData: keepPreviousData,
  });
}

export function useCompare(a: string | null, b: string | null) {
  return useQuery({
    queryKey: qk.compare(a ?? '', b ?? ''),
    queryFn: ({ signal }) => api.compareRuns(a as string, b as string, signal),
    enabled: a !== null && b !== null,
    staleTime: Infinity,
  });
}

export function useReproduceReport(runId: string | null, newRun: string | null) {
  return useQuery({
    queryKey: qk.reproduceReport(runId ?? '', newRun ?? ''),
    queryFn: ({ signal }) => api.reproduceReport(runId as string, newRun as string, signal),
    enabled: runId !== null && newRun !== null,
    staleTime: Infinity,
  });
}

export function useReproduce() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (runId: string) => api.reproduce(runId),
    onSuccess: (job) => upsertJob(client, job),
  });
}

/** Control C11: launches napari for a run on the server machine (loopback-bound servers only). */
export function useOpenInNapari() {
  return useMutation({ mutationFn: (runId: string) => api.openInNapari(runId) });
}

export function useGroundTruth() {
  return useQuery({ queryKey: qk.groundTruth, queryFn: ({ signal }) => api.groundTruth(signal) });
}

export function useEvaluations() {
  return useQuery({ queryKey: qk.evaluations, queryFn: ({ signal }) => api.evaluations(signal) });
}

export function useEvaluation(evalId: string | null) {
  return useQuery({
    queryKey: qk.evaluation(evalId ?? ''),
    queryFn: ({ signal }) => api.evaluation(evalId as string, signal),
    enabled: evalId !== null,
    staleTime: Infinity,
  });
}

export function useTracking(enabled = true) {
  return useQuery({
    queryKey: qk.tracking,
    queryFn: ({ signal }) => api.tracking(TRACKING_LIMIT, signal),
    enabled,
  });
}

export function useEvaluate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: EvaluateRequest) => api.evaluate(request),
    onSuccess: (report) => {
      client.setQueryData(qk.evaluation(report.eval_id), report);
      void client.invalidateQueries({ queryKey: qk.evaluations });
      void client.invalidateQueries({ queryKey: qk.tracking });
    },
  });
}

// ----------------------------------------------------------------------------- batches and browsing (task_0007)

/**
 * One level of the image browser: IDR projects of a study, datasets of a
 * project, images of a dataset (`query`), or images of a data-root folder
 * (`folder`). Pages follow the server's opaque cursor.
 */
export function useBrowse(query: string | null, folder: string | null, enabled = true) {
  return useInfiniteQuery({
    queryKey: qk.browse(query ?? '', folder ?? ''),
    queryFn: ({ signal, pageParam }) =>
      api.images(
        { query: query ?? undefined, folder: folder ?? undefined, limit: BROWSE_PAGE, cursor: pageParam ?? undefined },
        signal,
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor ?? null,
    enabled: enabled && (query !== null || folder !== null),
    staleTime: 5 * 60_000,
  });
}

export function useBatches() {
  return useQuery({ queryKey: qk.batchList, queryFn: ({ signal }) => api.batches(BATCH_LIST_LIMIT, signal) });
}

export function useBatch(batchId: string | null) {
  return useQuery({
    queryKey: qk.batch(batchId ?? ''),
    queryFn: ({ signal }) => api.batch(batchId as string, signal),
    enabled: batchId !== null,
    placeholderData: keepPreviousData,
  });
}

function storeBatch(client: QueryClient, info: BatchInfo): void {
  client.setQueryData(qk.batch(info.batch_id), info);
  void client.invalidateQueries({ queryKey: qk.batchList });
}

/** Starts a batch, or with the key and request of a stopped batch resumes its missing items. */
export function useStartBatch() {
  const client = useQueryClient();
  return useMutation({ mutationFn: (request: BatchRequest) => api.startBatch(request), onSuccess: (info) => storeBatch(client, info) });
}

/** Cancels at the next item boundary: the running item finishes. */
export function useCancelBatch() {
  const client = useQueryClient();
  return useMutation({ mutationFn: (batchId: string) => api.cancelBatch(batchId), onSuccess: (info) => storeBatch(client, info) });
}

// ----------------------------------------------------------------------------- segmentation workbench (task_0011)

export function useSegmentParams() {
  return useQuery({ queryKey: qk.segmentParams, queryFn: ({ signal }) => api.segmentParams(signal), staleTime: Infinity });
}

/** Per-object Difference categories of two runs of one plane (counts equal the compare report's matching). */
export function useCompareObjects(a: string | null, b: string | null, enabled = true) {
  return useQuery({
    queryKey: qk.compareObjects(a ?? '', b ?? ''),
    queryFn: ({ signal }) => api.compareObjects(a as string, b as string, signal),
    enabled: enabled && a !== null && b !== null,
    staleTime: Infinity,
  });
}

/** A run's label plane (`labels.npy`); stored runs are immutable, so it never goes stale. */
export function useLabels(runId: string | null) {
  return useQuery({
    queryKey: qk.labels(runId ?? ''),
    queryFn: async ({ signal }) => parseNpy(await api.labelsNpy(runId as string, signal)),
    enabled: runId !== null,
    staleTime: Infinity,
    gcTime: 60_000,
  });
}

export function useRunLog(runId: string | null) {
  return useQuery({
    queryKey: qk.runLog(runId ?? ''),
    queryFn: ({ signal }) => api.runLog(runId as string, signal),
    enabled: runId !== null,
    staleTime: Infinity,
  });
}

export function useEstimateDiameter() {
  return useMutation({ mutationFn: (request: DiameterRequest) => api.estimateDiameter(request) });
}

/** Saves an edited label plane as a `manual-edit` child run of `runId`. */
export function useSaveLabels() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (args: { runId: string; file: Uint8Array; edits: EditSummary }) =>
      api.importLabels(args.runId, args.file, 'labels.npy', args.edits),
    onSuccess: (manifest) => {
      client.setQueryData(qk.run(manifest.run_id), manifest);
      void client.invalidateQueries({ queryKey: qk.runs });
    },
  });
}

// ----------------------------------------------------------------------------- MCP Console and assistant (task_0009)

/** One recorded MCP call with its request and response bodies (Tool call inspector). */
export function useMcpCall(callId: string | null) {
  return useQuery({
    queryKey: qk.mcpCall(callId ?? ''),
    queryFn: ({ signal }) => api.mcpCall(callId as string, signal),
    enabled: callId !== null,
    staleTime: Infinity,
    retry: false,
  });
}

export function useMcpLimits() {
  return useQuery({ queryKey: qk.mcpLimits, queryFn: ({ signal }) => api.mcpLimits(signal) });
}

export function useColdStart() {
  return useQuery({ queryKey: qk.coldStart, queryFn: ({ signal }) => api.coldStart(signal), staleTime: Infinity });
}

export function useMeasureColdStart() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.measureColdStart(),
    onSuccess: (receipt) => client.setQueryData(qk.coldStart, receipt),
  });
}

export function useAssistantStatus() {
  return useQuery({ queryKey: qk.assistant, queryFn: ({ signal }) => api.assistant(signal) });
}

/** Poll interval while the assistant answers (tool-call cards appear as they finish). */
export const CONVERSATION_POLL_MS = 1000;

export function useConversation(id: string | null) {
  return useQuery({
    queryKey: qk.conversation(id ?? ''),
    queryFn: ({ signal }) => api.conversation(id as string, signal),
    enabled: id !== null,
    retry: false,
    refetchInterval: (query) => (query.state.data?.state === 'running' ? CONVERSATION_POLL_MS : false),
  });
}

/** Asks a question, creating the conversation first when there is none. Resolves with the conversation. */
export function useAsk() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (args: { conversationId: string | null; text: string; context: AssistantContext | null }) => {
      const id = args.conversationId ?? (await api.createConversation()).conversation_id;
      return api.ask(id, { text: args.text, context: args.context });
    },
    onSuccess: (conversation) => {
      client.setQueryData(qk.conversation(conversation.conversation_id), conversation);
      void client.invalidateQueries({ queryKey: qk.assistant });
    },
  });
}

// ----------------------------------------------------------------------------- training, registry, classifier (task_0015)

/** The registry is shared with `bia train` and `train.bat` processes, which publish no events here: poll it. */
const REGISTRY_POLL_MS = 10_000;
export const TRAINING_JOB_LIMIT = 20;

export function useTrainingSet(project: string | null) {
  return useQuery({ queryKey: qk.trainingSet(project ?? ''), queryFn: ({ signal }) => api.trainingSet(project, signal) });
}

export function useModels() {
  return useQuery({ queryKey: qk.models, queryFn: ({ signal }) => api.models(signal), refetchInterval: REGISTRY_POLL_MS });
}

export function useModelVersion(version: string | null) {
  return useQuery({
    queryKey: qk.modelVersion(version ?? ''),
    queryFn: ({ signal }) => api.modelVersion(version as string, signal),
    enabled: version !== null,
  });
}

export function useTrainingJob(trainingId: string | null) {
  return useQuery({
    queryKey: qk.trainingJob(trainingId ?? ''),
    queryFn: ({ signal }) => api.trainingJob(trainingId as string, signal),
    enabled: trainingId !== null,
    // A job run by another process (bia train) reports through its job file only.
    refetchInterval: (query) => (query.state.data && ['succeeded', 'stopped', 'failed'].includes(query.state.data.state) ? false : 3000),
  });
}

export function useActiveLearning(project: string | null, limit = 12) {
  return useQuery({ queryKey: qk.activeLearning(project ?? ''), queryFn: ({ signal }) => api.activeLearning(project, limit, signal) });
}

export function useClassifiers() {
  return useQuery({ queryKey: qk.classifiers, queryFn: ({ signal }) => api.classifiers(signal) });
}

export function useClassFractions(runIds: readonly string[]) {
  return useQuery({
    queryKey: qk.classFractions(runIds),
    queryFn: ({ signal }) => api.classFractions(runIds, signal),
    enabled: runIds.length > 0,
  });
}

/** Merges a live training job (event or response) into the job and registry caches. */
export function upsertTraining(client: QueryClient, job: TrainingJob, full = false): void {
  client.setQueryData<TrainingJob>(qk.trainingJob(job.training_id), (old) => {
    if (full || !old) return job;
    // Events carry the newest epoch and log line only: append them to the full record.
    const history = [...(old.history ?? [])];
    for (const epoch of job.history ?? []) {
      if (!history.some((e) => e.epoch === epoch.epoch)) history.push(epoch);
    }
    const log = [...(old.log ?? [])];
    for (const line of job.log ?? []) if (log[log.length - 1] !== line) log.push(line);
    return { ...job, history, log: log.slice(-200) };
  });
  client.setQueryData<ModelsPage>(qk.models, (old) => (old ? { ...old, training: job } : old));
}

export function useStartTraining() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: TrainingRequest) => api.startTraining(request),
    onSuccess: (job) => {
      upsertTraining(client, job, true);
      void client.invalidateQueries({ queryKey: qk.models });
    },
  });
}

// ----------------------------------------------------------------------------- deploy and CI (task_0008)

/** Server log records kept for the Logs panel. */
export const LOG_LIMIT = 300;
/** Telemetry refresh: the server samples every few seconds; the Studio follows at this pace. */
export const TELEMETRY_REFRESH_MS = 5_000;

export function useDeploy() {
  return useQuery({ queryKey: qk.deploy, queryFn: ({ signal }) => api.deploy(signal), staleTime: 5 * 60_000 });
}

export function useTelemetry(windowS: TelemetryWindow) {
  return useQuery({
    queryKey: qk.telemetry(windowS),
    queryFn: ({ signal }) => api.telemetry(windowS, signal),
    refetchInterval: TELEMETRY_REFRESH_MS,
    placeholderData: keepPreviousData,
    staleTime: 0,
  });
}

export function useStoreUsage() {
  return useQuery({ queryKey: qk.storeUsage, queryFn: ({ signal }) => api.storeUsage(signal), refetchInterval: 30_000 });
}

export function useLogs(level: LogLevelName) {
  return useQuery({
    queryKey: qk.logs(level),
    queryFn: ({ signal }) => api.logs(LOG_LIMIT, level, signal),
    refetchInterval: TELEMETRY_REFRESH_MS,
    placeholderData: keepPreviousData,
    staleTime: 0,
  });
}

export function useCi() {
  return useQuery({ queryKey: qk.ci, queryFn: ({ signal }) => api.ci(signal), refetchInterval: 60_000 });
}

/**
 * Drops every cached view of deleted runs (a prune here, or `run.deleted` from another
 * window or process) and refetches the run lists and the store usage.
 */
export function forgetRuns(client: QueryClient, runIds: readonly string[]): void {
  const gone = new Set(runIds);
  if (gone.size > 0) {
    // Every query keyed by a deleted run (run, measurements, objects, QC, labels, log, lineage,
    // compare, reproduce) goes first, so the refetches below never ask for a run that is gone.
    client.removeQueries({ predicate: (q) => q.queryKey.some((part) => typeof part === 'string' && gone.has(part)) });
    // Views that pick a run from the history move off a deleted run before the refetch returns.
    client.setQueryData<RunHistoryItem[]>(qk.runHistory, (old) => old?.filter((item) => !gone.has(item.run_id)));
  }
  void client.invalidateQueries({ queryKey: qk.runs });
  void client.invalidateQueries({ queryKey: qk.storeUsage });
  void client.invalidateQueries({ queryKey: qk.status });
}

/** Prune runs; a dry run only lists. A real prune refreshes every view of the run store. */
export function usePruneRuns() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: PruneRequest) => api.pruneRuns(body),
    onSuccess: (report) => {
      if (!report.dry_run) forgetRuns(client, report.deleted);
    },
  });
}

// ----------------------------------------------------------------------------- experiments (task_0014)

export function useExperiments() {
  return useQuery({ queryKey: qk.experimentList, queryFn: ({ signal }) => api.experiments(signal) });
}

/**
 * The experiment document being edited. It is not refetched behind the user's
 * back: a revision saved elsewhere is announced (`useRemoteRevision`) and the
 * user reloads explicitly, so every edit states the revision it was made on.
 */
export function useExperiment(id: string | null) {
  return useQuery({
    queryKey: qk.experiment(id ?? ''),
    queryFn: ({ signal }) => api.experiment(id as string, signal),
    enabled: id !== null,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
}

export function useRemoteRevision(id: string | null) {
  return useQuery<number | null>({
    queryKey: qk.experimentRemote(id ?? ''),
    queryFn: () => null,
    enabled: false,
    initialData: null,
  });
}

function storeExperiment(client: QueryClient, doc: Experiment): void {
  client.setQueryData(qk.experiment(doc.experiment_id), doc);
  void client.invalidateQueries({ queryKey: qk.experimentList });
}

export function useCreateExperiment() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateExperimentRequest) => api.createExperiment(body),
    onSuccess: (doc) => storeExperiment(client, doc),
  });
}

/** Applies ops to the shown revision; `REVISION_CONFLICT` is left to the caller (reload offer). */
export function useEditExperiment() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ doc, ops }: { doc: Experiment; ops: ExperimentOp[] }) =>
      api.editExperiment(doc.experiment_id, { expected_revision: doc.revision, ops }),
    onSuccess: (doc) => storeExperiment(client, doc),
  });
}

export function useImportPreview() {
  return useMutation({ mutationFn: ({ id, body }: { id: string; body: PlateImportRequest }) => api.importPreview(id, body) });
}

export function useAnalyzeExperiment() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: AnalyzeExperimentRequest }) => api.analyzeExperiment(id, body),
    onSuccess: (info, { id }) => {
      storeBatch(client, info);
      void client.invalidateQueries({ queryKey: qk.experiment(id) });
    },
  });
}

export function useExperimentWells(doc: Experiment | undefined, done: number) {
  return useQuery({
    queryKey: qk.experimentWells(doc?.experiment_id ?? '', doc?.revision ?? 0, done),
    queryFn: ({ signal }) => api.experimentWells(doc?.experiment_id as string, signal),
    enabled: doc !== undefined && doc.analysis.batch_id != null,
    placeholderData: keepPreviousData,
  });
}

export function useExperimentStats(doc: Experiment | undefined, done: number, metric: StatsMetric | null, family: TestFamily) {
  return useQuery({
    queryKey: qk.experimentStats(doc?.experiment_id ?? '', doc?.revision ?? 0, done, metric ?? '', family),
    queryFn: ({ signal }) =>
      api.experimentStats(doc?.experiment_id as string, { metric: metric ?? undefined, test_family: family }, signal),
    enabled: doc !== undefined && doc.analysis.batch_id != null && done > 0,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

export function usePlateFixture() {
  return useQuery({ queryKey: qk.plateFixture, queryFn: ({ signal }) => api.plateFixture(signal), staleTime: 60_000 });
}

export function useTrainingControl() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ trainingId, action }: { trainingId: string; action: 'pause' | 'resume' | 'stop' }) => api.trainingControl(trainingId, action),
    onSuccess: (job) => upsertTraining(client, job, true),
  });
}

function registryChanged(client: QueryClient, state?: RegistryState): void {
  if (state) client.setQueryData<ModelsPage>(qk.models, (old) => (old ? { ...old, revision: state.revision, production: state.production, auto_train_after: state.auto_train_after ?? null } : old));
  void client.invalidateQueries({ queryKey: qk.models });
  void client.invalidateQueries({ queryKey: ['models', 'version'] });
}

export function useSetModelStatus() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: ModelStatusRequest) => api.setModelStatus(request),
    onSuccess: (state) => registryChanged(client, state),
    // A REVISION_CONFLICT means the registry changed elsewhere: show the current state.
    onError: () => registryChanged(client),
  });
}

export function useSetAutoTrain() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ after, revision }: { after: number | null; revision: number }) => api.setAutoTrain({ after, expected_revision: revision }),
    onSuccess: (state) => registryChanged(client, state),
    onError: () => registryChanged(client),
  });
}

export function useExportModel() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (version: string) => api.exportModel(version),
    onSuccess: () => registryChanged(client),
  });
}

export function useTrainClassifier() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: ClassifierTrainRequest) => api.trainClassifier(request),
    onSuccess: () => void client.invalidateQueries({ queryKey: qk.classifiers }),
  });
}

export function useApplyClassifier() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: ClassifierApplyRequest) => api.applyClassifier(request),
    onSuccess: (result) => {
      void client.invalidateQueries({ queryKey: ['classifiers', 'fractions'] });
      for (const run of result.runs) void client.invalidateQueries({ queryKey: ['measurements', run.run_id] });
    },
  });
}
