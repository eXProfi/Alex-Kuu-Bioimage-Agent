/**
 * REST client for the Bioimage Agent server (connection packet, section 4).
 * Same-origin only: the session cookie (token mode) travels automatically,
 * and every request identifies the Studio with `X-BIA-Client: studio`.
 */

import { encodeChannels } from '../lib/tileGeometry';
import type {
  AssistantMessageRequest,
  AssistantStatus,
  AnalyzeExperimentRequest,
  CreateExperimentRequest,
  Experiment,
  ExperimentEdit,
  ExperimentSummary,
  PlateFixtureInfo,
  PlateImportPreview,
  PlateImportRequest,
  StatsMetric,
  StatsResult,
  TestFamily,
  WellTable,
  ActiveLearningPage,
  AutoTrainRequest,
  BatchInfo,
  BatchRequest,
  BatchSummary,
  ChannelRender,
  ColdStartReceipt,
  ClassFractions,
  ClassifierApplyRequest,
  ClassifierApplyResult,
  ClassifierTrainRequest,
  ClassifierVersion,
  CompareObjects,
  CompareReport,
  Conversation,
  CiStatus,
  DeployInfo,
  DetectionReport,
  QuickExample,
  QuickExampleId,
  QuickPreset,
  QuickPresetId,
  CustomQuickSettings,
  WatchFolderStatus,
  LocateFolderRequest,
  LocatedFolder,
  DiameterEstimate,
  DiameterRequest,
  EditSummary,
  ErrorCode,
  ErrorPayload,
  EvalReport,
  EvalSummary,
  EvaluateRequest,
  GroundTruthInfo,
  Histogram,
  ImageMetadata,
  ImagePage,
  JobInfo,
  LabelAt,
  LabelTileMode,
  Lineage,
  McpCallDetail,
  LogLevelName,
  LogPage,
  McpCallRecord,
  FilterCheck,
  McpClientInfo,
  McpLimits,
  MeasurementsPage,
  MeasurementSummary,
  ModelExportInfo,
  ModelsPage,
  ModelStatusRequest,
  ModelVersion,
  NapariLaunch,
  ObjectDetail,
  PruneReport,
  PruneRequest,
  QcFinding,
  RegistryState,
  ReproduceReport,
  RunEstimate,
  RunHistoryItem,
  RunManifest,
  RunPage,
  SavedFilters,
  SegmentParamsInfo,
  SegmentRequest,
  StatusInfo,
  StoreUsage,
  Telemetry,
  TelemetryWindow,
  TrackingStatus,
  TrainingJob,
  TrainingPlan,
  TrainingRequest,
  TrainingSet,
} from './types';
import { ERROR_CODES } from './types';

export const CLIENT_HEADER = { 'X-BIA-Client': 'studio' } as const;

/** A failed API call. `network` is true when the server could not be reached at all. */
export class ApiError extends Error {
  readonly payload: ErrorPayload;
  readonly status: number;
  readonly network: boolean;

  constructor(payload: ErrorPayload, status: number, network = false) {
    super(payload.message);
    this.name = 'ApiError';
    this.payload = payload;
    this.status = status;
    this.network = network;
  }

  get code(): ErrorCode {
    return this.payload.code;
  }
}

function isErrorPayload(value: unknown): value is ErrorPayload {
  if (typeof value !== 'object' || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.code === 'string' && (ERROR_CODES as readonly string[]).includes(v.code) && typeof v.message === 'string';
}

/** FastAPI wraps some errors as {"detail": ...}; accept both shapes. */
function extractPayload(body: unknown): ErrorPayload | null {
  if (isErrorPayload(body)) return body;
  if (typeof body === 'object' && body !== null && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail;
    if (isErrorPayload(detail)) return detail;
  }
  return null;
}

function fallbackCode(status: number): ErrorCode {
  if (status === 401 || status === 403) return 'UNAUTHORIZED';
  if (status === 404) return 'RUN_NOT_FOUND';
  if (status === 422) return 'INVALID_ARGUMENT';
  if (status === 429) return 'BUSY';
  return 'INTERNAL';
}

type QueryValue = string | number | boolean | null | undefined;

export function buildUrl(path: string, query?: Record<string, QueryValue>): string {
  const params = new URLSearchParams();
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v === undefined || v === null || v === '') continue;
      params.set(k, String(v));
    }
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

async function request<T>(
  method: 'GET' | 'POST' | 'PUT' | 'DELETE',
  path: string,
  options: {
    query?: Record<string, QueryValue>;
    body?: unknown;
    signal?: AbortSignal | undefined;
    onHeaders?: (headers: Headers) => void;
  } = {},
): Promise<T> {
  const headers: Record<string, string> = { ...CLIENT_HEADER, Accept: 'application/json' };
  const init: RequestInit = { method, headers, credentials: 'same-origin' };
  if (options.signal) init.signal = options.signal;
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(options.body);
  }
  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), init);
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError({ code: 'INTERNAL', message: 'The Studio server did not answer.' }, 0, true);
  }
  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
  }
  if (!response.ok) {
    const payload = extractPayload(body) ?? {
      code: fallbackCode(response.status),
      message: `HTTP ${response.status} ${response.statusText}`.trim(),
    };
    throw new ApiError(payload, response.status);
  }
  options.onHeaders?.(response.headers);
  return body as T;
}

const enc = encodeURIComponent;

async function failure(response: Response): Promise<ApiError> {
  let body: unknown;
  try {
    body = JSON.parse(await response.text());
  } catch {
    body = null;
  }
  const payload = extractPayload(body) ?? { code: fallbackCode(response.status), message: `HTTP ${response.status} ${response.statusText}`.trim() };
  return new ApiError(payload, response.status);
}

/** GET of a binary resource (label arrays). */
async function requestBytes(path: string, signal?: AbortSignal): Promise<ArrayBuffer> {
  let response: Response;
  try {
    response = await fetch(path, { headers: { ...CLIENT_HEADER }, credentials: 'same-origin', ...(signal ? { signal } : {}) });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError({ code: 'INTERNAL', message: 'The Studio server did not answer.' }, 0, true);
  }
  if (!response.ok) throw await failure(response);
  return response.arrayBuffer();
}

/** POST of a raw file body (label import). */
async function postBytes<T>(path: string, body: Uint8Array, query: Record<string, QueryValue>): Promise<T> {
  let response: Response;
  try {
    response = await fetch(buildUrl(path, query), {
      method: 'POST',
      headers: { ...CLIENT_HEADER, Accept: 'application/json', 'Content-Type': 'application/octet-stream' },
      credentials: 'same-origin',
      body: body as BodyInit,
    });
  } catch {
    throw new ApiError({ code: 'INTERNAL', message: 'The Studio server did not answer.' }, 0, true);
  }
  if (!response.ok) throw await failure(response);
  return (await response.json()) as T;
}

export interface MeasurementsQuery {
  filter?: string | null;
  sort?: string | null;
  descending?: boolean;
  columns?: readonly string[];
  limit?: number;
  cursor?: string | null;
  /** Row index of the page start (virtualised table); excludes cursor. */
  offset?: number;
}

export interface SummaryQuery {
  filter?: string | null;
  histogram?: string | null;
  x?: string | null;
  y?: string | null;
  bins?: number;
  sample?: number;
}

export interface ExportQuery {
  filter?: string | null;
  sort?: string | null;
  descending?: boolean;
  columns?: readonly string[];
}

export const api = {
  status: (signal?: AbortSignal) => request<StatusInfo>('GET', '/api/status', { signal }),
  images: (query: { query?: string; folder?: string; limit?: number; cursor?: string }, signal?: AbortSignal) =>
    request<ImagePage>('GET', '/api/images', { query, signal }),
  metadata: (ref: string, signal?: AbortSignal) =>
    request<ImageMetadata>('GET', '/api/images/metadata', { query: { ref }, signal }),
  histogram: (
    ref: string,
    plane: { t: number; c: number; z: number; level: number },
    bins = 256,
    signal?: AbortSignal,
  ) => request<Histogram>('GET', '/api/images/histogram', { query: { ref, ...plane, bins }, signal }),
  segment: (body: SegmentRequest) => request<JobInfo>('POST', '/api/segment', { body }),
  segmentParams: (signal?: AbortSignal) => request<SegmentParamsInfo>('GET', '/api/segment/params', { signal }),
  estimateDiameter: (body: DiameterRequest) => request<DiameterEstimate>('POST', '/api/segment/estimate-diameter', { body }),
  compareObjects: (a: string, b: string, signal?: AbortSignal) =>
    request<CompareObjects>('GET', '/api/runs/compare/objects', { query: { a, b }, signal }),
  labelsNpy: (runId: string, signal?: AbortSignal) => requestBytes(`/api/runs/${enc(runId)}/labels.npy`, signal),
  runLog: async (runId: string, signal?: AbortSignal): Promise<string> =>
    new TextDecoder().decode(await requestBytes(`/api/runs/${enc(runId)}/artifacts/run.log.jsonl`, signal)),
  importLabels: (runId: string, file: Uint8Array, filename: string, edits: EditSummary) =>
    postBytes<RunManifest>(`/api/runs/${enc(runId)}/import-labels`, file, { filename, edits: JSON.stringify(edits) }),
  jobs: (signal?: AbortSignal) => request<JobInfo[]>('GET', '/api/jobs', { signal }),
  cancelJob: (jobId: string) => request<JobInfo>('POST', `/api/jobs/${enc(jobId)}/cancel`),
  runs: (query: { limit?: number; cursor?: string; ref?: string }, signal?: AbortSignal) =>
    request<RunPage>('GET', '/api/runs', { query, signal }),
  run: (runId: string, signal?: AbortSignal) => request<RunManifest>('GET', `/api/runs/${enc(runId)}`, { signal }),
  measurements: (runId: string, q: MeasurementsQuery, signal?: AbortSignal) =>
    request<MeasurementsPage>('GET', `/api/runs/${enc(runId)}/measurements`, {
      query: {
        filter: q.filter ?? undefined,
        sort: q.sort ?? undefined,
        descending: q.descending ? true : undefined,
        columns: q.columns ? q.columns.join(',') : undefined,
        limit: q.limit,
        cursor: q.cursor ?? undefined,
        offset: q.offset,
      },
      signal,
    }),
  checkFilter: (runId: string, filter: string, signal?: AbortSignal) =>
    request<FilterCheck>('GET', `/api/runs/${enc(runId)}/measurements/check`, { query: { filter }, signal }),
  measurementSummary: (runId: string, q: SummaryQuery, signal?: AbortSignal) =>
    request<MeasurementSummary>('GET', `/api/runs/${enc(runId)}/measurements/summary`, {
      query: { filter: q.filter ?? undefined, histogram: q.histogram ?? undefined, x: q.x ?? undefined, y: q.y ?? undefined, bins: q.bins, sample: q.sample },
      signal,
    }),
  savedFilters: (runId: string, signal?: AbortSignal) => request<SavedFilters>('GET', `/api/runs/${enc(runId)}/filters`, { signal }),
  saveFilter: (runId: string, name: string, filter: string) =>
    request<SavedFilters>('PUT', `/api/runs/${enc(runId)}/filters/${enc(name)}`, { body: { filter } }),
  deleteFilter: (runId: string, name: string) => request<SavedFilters>('DELETE', `/api/runs/${enc(runId)}/filters/${enc(name)}`),
  object: (runId: string, label: number, signal?: AbortSignal) =>
    request<ObjectDetail>('GET', `/api/runs/${enc(runId)}/objects/${label}`, { signal }),
  labelAt: (runId: string, x: number, y: number, signal?: AbortSignal) =>
    request<LabelAt>('GET', `/api/runs/${enc(runId)}/label-at`, {
      query: { x: Math.floor(x), y: Math.floor(y) },
      signal,
    }),
  qc: (runId: string, signal?: AbortSignal) => request<QcFinding[]>('GET', `/api/runs/${enc(runId)}/qc`, { signal }),
  mcpCalls: (limit: number, signal?: AbortSignal) =>
    request<McpCallRecord[]>('GET', '/api/mcp/calls', { query: { limit }, signal }),
  mcpClients: (signal?: AbortSignal) => request<McpClientInfo[]>('GET', '/api/mcp/clients', { signal }),
  mcpCall: (callId: string, signal?: AbortSignal) => request<McpCallDetail>('GET', `/api/mcp/calls/${enc(callId)}`, { signal }),
  mcpLimits: (signal?: AbortSignal) => request<McpLimits>('GET', '/api/mcp/limits', { signal }),
  coldStart: (signal?: AbortSignal) => request<ColdStartReceipt | null>('GET', '/api/mcp/cold-start', { signal }),
  measureColdStart: () => request<ColdStartReceipt>('POST', '/api/mcp/cold-start'),
  assistant: (signal?: AbortSignal) => request<AssistantStatus>('GET', '/api/assistant', { signal }),
  createConversation: () => request<Conversation>('POST', '/api/assistant/conversations'),
  conversation: (id: string, signal?: AbortSignal) => request<Conversation>('GET', `/api/assistant/conversations/${enc(id)}`, { signal }),
  ask: (id: string, body: AssistantMessageRequest) => request<Conversation>('POST', `/api/assistant/conversations/${enc(id)}/messages`, { body }),
  runHistory: (limit: number, signal?: AbortSignal) =>
    request<RunHistoryItem[]>('GET', '/api/runs/history', { query: { limit }, signal }),
  compareRuns: (a: string, b: string, signal?: AbortSignal) =>
    request<CompareReport>('GET', '/api/runs/compare', { query: { a, b }, signal }),
  lineage: (runId: string, signal?: AbortSignal) => request<Lineage>('GET', `/api/runs/${enc(runId)}/lineage`, { signal }),
  reproduce: (runId: string) => request<JobInfo>('POST', `/api/runs/${enc(runId)}/reproduce`),
  openInNapari: (runId: string) => request<NapariLaunch>('POST', `/api/runs/${enc(runId)}/open-in-napari`),
  reproduceReport: (runId: string, newRun: string, signal?: AbortSignal) =>
    request<ReproduceReport>('GET', `/api/runs/${enc(runId)}/reproduce-report`, { query: { new_run: newRun }, signal }),
  groundTruth: (signal?: AbortSignal) => request<GroundTruthInfo[]>('GET', '/api/ground-truth', { signal }),
  evaluations: (signal?: AbortSignal) => request<EvalSummary[]>('GET', '/api/evaluations', { signal }),
  evaluation: (evalId: string, signal?: AbortSignal) => request<EvalReport>('GET', `/api/evaluations/${enc(evalId)}`, { signal }),
  evaluate: (body: EvaluateRequest) => request<EvalReport>('POST', '/api/evaluations', { body }),
  tracking: (limit: number, signal?: AbortSignal) => request<TrackingStatus>('GET', '/api/tracking', { query: { limit }, signal }),
  batches: (limit: number, signal?: AbortSignal) => request<BatchSummary[]>('GET', '/api/batches', { query: { limit }, signal }),
  batch: (batchId: string, signal?: AbortSignal) => request<BatchInfo>('GET', `/api/batches/${enc(batchId)}`, { signal }),
  startBatch: (body: BatchRequest) => request<BatchInfo>('POST', '/api/batches', { body }),
  cancelBatch: (batchId: string) => request<BatchInfo>('POST', `/api/batches/${enc(batchId)}/cancel`),
  deploy: (signal?: AbortSignal) => request<DeployInfo>('GET', '/api/deploy', { signal }),
  telemetry: (windowS: TelemetryWindow, signal?: AbortSignal) => request<Telemetry>('GET', '/api/telemetry', { query: { window_s: windowS }, signal }),
  storeUsage: (signal?: AbortSignal) => request<StoreUsage>('GET', '/api/store/usage', { signal }),
  pruneRuns: (body: PruneRequest) => request<PruneReport>('POST', '/api/runs/prune', { body }),
  logs: (limit: number, level: LogLevelName, signal?: AbortSignal) => request<LogPage>('GET', '/api/logs', { query: { limit, level }, signal }),
  ci: (signal?: AbortSignal) => request<CiStatus>('GET', '/api/ci', { signal }),
  detectFolder: async (folder: string) => {
    let previewDigest: string | null = null;
    const report = await request<DetectionReport>('POST', '/api/quick/detect', {
      body: { folder },
      onHeaders: (headers) => { previewDigest = headers.get('X-BIA-Detection-Digest'); },
    });
    if (!previewDigest) throw new ApiError({ code: 'INTERNAL', message: 'Studio did not return a detection digest.' }, 200);
    return { ...report, preview_digest: previewDigest };
  },
  locateQuickFolder: (body: LocateFolderRequest) => request<LocatedFolder>('POST', '/api/quick/locate', { body }),
  quickPresets: (signal?: AbortSignal) => request<QuickPreset[]>('GET', '/api/quick/presets', { signal }),
  quickEstimate: (fields: number, areaPx: number, signal?: AbortSignal) =>
    request<RunEstimate>('GET', '/api/quick/estimate', { query: { fields, area_px: areaPx }, signal }),
  quickExamples: (signal?: AbortSignal) => request<QuickExample[]>('GET', '/api/quick/examples', { signal }),
  prepareQuickExample: (id: QuickExampleId) => request<QuickExample>('POST', `/api/quick/examples/${enc(id)}/prepare`),
  cancelQuickExample: (id: QuickExampleId) => request<QuickExample>('POST', `/api/quick/examples/${enc(id)}/cancel`),
  quickFolders: (folder: string, signal?: AbortSignal) =>
    request<{ folder: string; parent: string | null; children: string[] }>('GET', '/api/quick/folders', { query: { folder }, signal }),
  watchStatus: (id: string, signal?: AbortSignal) =>
    request<WatchFolderStatus>('GET', `/api/experiments/${enc(id)}/watch`, { signal }),
  startWatch: (id: string, body: { folder: string; settle_seconds: number }) =>
    request<WatchFolderStatus>('PUT', `/api/experiments/${enc(id)}/watch`, { body }),
  stopWatch: (id: string) => request<WatchFolderStatus>('DELETE', `/api/experiments/${enc(id)}/watch`),
  confirmQuickDetection: (body: {
    folder: string;
    name: string;
    preview_digest: string;
    nuclear_channel: number;
    marker_channel: number | null;
    second_marker_channel?: number | null;
    plate_format: Experiment['plate_format'];
    preset: QuickPresetId;
    well_overrides?: Record<string, string>;
    diameter_px?: number | null;
    z?: number | 'middle' | 'max' | null;
    custom?: CustomQuickSettings;
  }) =>
    request<Experiment>('POST', '/api/quick/confirm', { body }),
  startQuickTrial: (id: string, revision: number) =>
    request<BatchInfo>('POST', `/api/quick/${enc(id)}/trial`, { body: { expected_revision: revision } }),
  experiments: (signal?: AbortSignal) => request<ExperimentSummary[]>('GET', '/api/experiments', { signal }),
  experiment: (id: string, signal?: AbortSignal) => request<Experiment>('GET', `/api/experiments/${enc(id)}`, { signal }),
  createExperiment: (body: CreateExperimentRequest) => request<Experiment>('POST', '/api/experiments', { body }),
  editExperiment: (id: string, body: ExperimentEdit) => request<Experiment>('POST', `/api/experiments/${enc(id)}/edit`, { body }),
  importPreview: (id: string, body: PlateImportRequest) =>
    request<PlateImportPreview>('POST', `/api/experiments/${enc(id)}/import-preview`, { body }),
  analyzeExperiment: (id: string, body: AnalyzeExperimentRequest) =>
    request<BatchInfo>('POST', `/api/experiments/${enc(id)}/analyze`, { body }),
  experimentWells: (id: string, signal?: AbortSignal) => request<WellTable>('GET', `/api/experiments/${enc(id)}/wells`, { signal }),
  experimentStats: (id: string, query: { metric?: StatsMetric | undefined; test_family: TestFamily }, signal?: AbortSignal) =>
    request<StatsResult>('GET', `/api/experiments/${enc(id)}/stats`, { query, signal }),
  plateFixture: (signal?: AbortSignal) => request<PlateFixtureInfo>('GET', '/api/fixtures/f5', { signal }),
  trainingSet: (project: string | null, signal?: AbortSignal) =>
    request<TrainingSet>('GET', '/api/training/set', { query: { project }, signal }),
  planTraining: (body: TrainingRequest) => request<TrainingPlan>('POST', '/api/training/plan', { body }),
  startTraining: (body: TrainingRequest) => request<TrainingJob>('POST', '/api/training', { body }),
  trainingJobs: (limit: number, signal?: AbortSignal) => request<TrainingJob[]>('GET', '/api/training', { query: { limit }, signal }),
  trainingJob: (trainingId: string, signal?: AbortSignal) => request<TrainingJob>('GET', `/api/training/${enc(trainingId)}`, { signal }),
  trainingControl: (trainingId: string, action: 'pause' | 'resume' | 'stop') =>
    request<TrainingJob>('POST', `/api/training/${enc(trainingId)}/${action}`),
  activeLearning: (project: string | null, limit: number, signal?: AbortSignal) =>
    request<ActiveLearningPage>('GET', '/api/active-learning', { query: { project, limit }, signal }),
  models: (signal?: AbortSignal) => request<ModelsPage>('GET', '/api/models', { signal }),
  registry: (signal?: AbortSignal) => request<RegistryState>('GET', '/api/models/registry', { signal }),
  modelVersion: (version: string, signal?: AbortSignal) => request<ModelVersion>('GET', `/api/models/${enc(version)}`, { signal }),
  setModelStatus: (body: ModelStatusRequest) => request<RegistryState>('POST', '/api/models/status', { body }),
  setAutoTrain: (body: AutoTrainRequest) => request<RegistryState>('POST', '/api/models/auto-train', { body }),
  exportModel: (version: string) => request<ModelExportInfo>('POST', `/api/models/${enc(version)}/export`),
  classifiers: (signal?: AbortSignal) => request<ClassifierVersion[]>('GET', '/api/classifiers', { signal }),
  trainClassifier: (body: ClassifierTrainRequest) => request<ClassifierVersion>('POST', '/api/classifiers', { body }),
  applyClassifier: (body: ClassifierApplyRequest) => request<ClassifierApplyResult>('POST', '/api/classifiers/apply', { body }),
  classFractions: (runIds: readonly string[], signal?: AbortSignal) =>
    request<ClassFractions[]>('GET', `/api/class-fractions?${runIds.map((r) => `run_ids=${enc(r)}`).join('&')}`, { signal }),
};

export const urls = {
  imageTile: (
    ref: string,
    p: { t: number; z: number; scale: number; x: number; y: number; channels: readonly ChannelRender[] },
  ): string =>
    buildUrl('/api/images/tile', {
      ref,
      t: p.t,
      z: p.z,
      scale: p.scale,
      x: p.x,
      y: p.y,
      ch: encodeChannels(p.channels),
    }),
  labelTile: (runId: string, p: { scale: number; x: number; y: number; mode: LabelTileMode }): string =>
    buildUrl(`/api/runs/${enc(runId)}/label-tile`, { scale: p.scale, x: p.x, y: p.y, mode: p.mode }),
  artifact: (runId: string, name: string): string => `/api/runs/${enc(runId)}/artifacts/${enc(name)}`,
  planePng: (runId: string): string => `/api/runs/${enc(runId)}/plane.png`,
  qcThumbnail: (runId: string, index: number): string => `/api/runs/${enc(runId)}/qc/${index}/thumbnail`,
  evalArtifact: (evalId: string, name: string): string => `/api/evaluations/${enc(evalId)}/artifacts/${enc(name)}`,
  batchSummaryCsv: (batchId: string): string => `/api/batches/${enc(batchId)}/summary.csv`,
  modelPackage: (version: string): string => `/api/models/${enc(version)}/package`,
  /** Filtered measurement CSV with the same filter, sort and columns as the table. */
  measurementsCsv: (runId: string, q: ExportQuery): string =>
    buildUrl(`/api/runs/${enc(runId)}/measurements.csv`, {
      filter: q.filter ?? undefined,
      sort: q.sort ?? undefined,
      descending: q.descending ? true : undefined,
      columns: q.columns ? q.columns.join(',') : undefined,
    }),
  transcript: (conversationId: string, format: 'md' | 'json'): string => `/api/assistant/conversations/${enc(conversationId)}/transcript.${format}`,
  experimentLayoutCsv: (id: string): string => `/api/experiments/${enc(id)}/layout.csv`,
  /** A figure or export of a statistics result (`files.url` + name); `download` asks for an attachment. */
  experimentFile: (filesUrl: string, name: string, download = false): string =>
    `${filesUrl}${enc(name)}${download ? '?download=true' : ''}`,
  /** Event stream URL: live events only without `since`; buffered events after `since` first otherwise. */
  events: (since: number | null): string => {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const query = since === null ? '' : `?since=${since}`;
    return `${proto}//${window.location.host}/api/events${query}`;
  },
  mcpEndpoint: (): string => `${window.location.origin}/mcp`,
};

/** Error payload for display, from any thrown value. */
export function toErrorPayload(error: unknown): ErrorPayload {
  if (error instanceof ApiError) return error.payload;
  if (error instanceof Error) return { code: 'INTERNAL', message: error.message };
  return { code: 'INTERNAL', message: String(error) };
}
