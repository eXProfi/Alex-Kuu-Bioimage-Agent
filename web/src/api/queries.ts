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
import { ApiError, api, type MeasurementsQuery } from './client';
import { parseNpy } from '../lib/npy';
import type {
  AnalyzeExperimentRequest,
  BatchInfo,
  BatchRequest,
  CreateExperimentRequest,
  Experiment,
  ExperimentOp,
  PlateImportRequest,
  StatsMetric,
  TestFamily,
  DiameterRequest,
  EditSummary,
  EvaluateRequest,
  JobInfo,
  McpCallRecord,
  SegmentRequest,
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
    ['measurements', runId, q.filter ?? '', q.sort ?? '', q.descending ?? false, (q.columns ?? []).join(','), q.limit ?? 0] as const,
  object: (runId: string, label: number) => ['object', runId, label] as const,
  qc: (runId: string) => ['qc', runId] as const,
  jobs: ['jobs'] as const,
  mcpCalls: ['mcp', 'calls'] as const,
  mcpClients: ['mcp', 'clients'] as const,
  images: (query: string) => ['images', query] as const,
  browse: (query: string, folder: string) => ['browse', query, folder] as const,
  batches: ['batches'] as const,
  batchList: ['batches', 'list'] as const,
  batch: (batchId: string) => ['batches', 'detail', batchId] as const,
  segmentParams: ['segment', 'params'] as const,
  compareObjects: (a: string, b: string) => ['runs', 'compare-objects', a, b] as const,
  labels: (runId: string) => ['labels', runId] as const,
  runLog: (runId: string) => ['run-log', runId] as const,
  experiments: ['experiments'] as const,
  experimentList: ['experiments', 'list'] as const,
  experiment: (id: string) => ['experiments', 'doc', id] as const,
  /** Newest revision announced by `experiment.updated` events (set by the event bridge). */
  experimentRemote: (id: string) => ['experiments', 'remote', id] as const,
  experimentWells: (id: string, revision: number, done: number) => ['experiments', 'wells', id, revision, done] as const,
  experimentStats: (id: string, revision: number, done: number, metric: string, family: string) =>
    ['experiments', 'stats', id, revision, done, metric, family] as const,
  plateFixture: ['fixtures', 'f5'] as const,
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
