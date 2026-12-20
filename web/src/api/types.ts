/**
 * Hand-maintained mirror of the public JSON shapes defined in
 * `src/bioimage_agent/domain/types.py` and `domain/errors.py`
 * (serialised with `by_alias=True`). Field names, optionality and literal
 * unions must match the Python models exactly; the integration owner
 * cross-checks this file against `schemas/openapi.json`.
 *
 * Conventions: `datetime` values arrive as ISO 8601 strings; Python tuples are
 * fixed-length arrays; `float | None` fields are `number | null`.
 */

// ----------------------------------------------------------------------------- errors

export const ERROR_CODES = [
  'INVALID_ARGUMENT',
  'SOURCE_FORBIDDEN',
  'SOURCE_UNREACHABLE',
  'SOURCE_INVALID',
  'INPUT_TOO_LARGE',
  'UNITS_UNAVAILABLE',
  'MODEL_UNAVAILABLE',
  'MODEL_INVALID',
  'BUSY',
  'JOB_NOT_FOUND',
  'RUN_NOT_FOUND',
  'CURSOR_EXPIRED',
  'CANCELLED',
  'UNAUTHORIZED',
  'REVISION_CONFLICT',
  'READER_UNAVAILABLE',
  'INTERNAL',
] as const;

export type ErrorCode = (typeof ERROR_CODES)[number];

export interface ErrorPayload {
  code: ErrorCode;
  message: string;
  field?: string | null;
  recovery?: string | null;
  retry_after_s?: number | null;
}

// ----------------------------------------------------------------------------- literals

export const RUN_SCHEMA = 'bia.run/1';
export const MEASUREMENTS_SCHEMA = 'bia.measurements/1';
export const EVENTS_SCHEMA = 'bia.events/1';

export type SourceKind = 'idr' | 'zarr' | 'file';
export type ImageFormat = 'ome-zarr' | 'ome-tiff' | 'tiff' | 'png' | 'czi' | 'nd2' | 'lif' | 'oir' | 'vsi';
export type EngineName = 'cellpose' | 'bioimageio' | 'baseline';
export const ENGINE_NAMES: readonly EngineName[] = ['cellpose', 'bioimageio', 'baseline'];
/** Producer of a stored run's labels: a segmentation engine, or imported labels (`manual-edit`). */
export type RunEngineName = EngineName | 'manual-edit';
export type LabelFileFormat = 'ome-tiff' | 'tiff' | 'png' | 'npy';
export type Device = 'cpu' | 'cuda' | 'auto';
export type JobState = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled';
export type Stage = 'fetch' | 'normalize' | 'segment' | 'postprocess' | 'measure' | 'write';
export const STAGES: readonly Stage[] = ['fetch', 'normalize', 'segment', 'postprocess', 'measure', 'write'];
export type RunStatus = 'succeeded' | 'failed';
export type EditSource = 'parameters' | 'manual-edit' | 'engine-change';
export type LabelTileMode = 'fill' | 'contour';
export type QcFlag = 'over_split_candidate' | 'under_merge_candidate' | 'border' | 'tiny' | 'low_contrast';
/** Correction a QC finding suggests (task_0011). */
export type QcAction = 'merge' | 'split' | 'delete' | 'ignore';

/** Ordered per-object measurement columns of `bia.measurements/1`. */
export const MEASUREMENT_COLUMNS = [
  'label',
  'centroid_x_px',
  'centroid_y_px',
  'centroid_x_um',
  'centroid_y_um',
  'area_px',
  'area_um2',
  'perimeter_px',
  'perimeter_um',
  'equivalent_diameter_px',
  'equivalent_diameter_um',
  'major_axis_px',
  'minor_axis_px',
  'major_axis_um',
  'minor_axis_um',
  'eccentricity',
  'solidity',
  'circularity',
  'orientation_rad',
  'bbox_min_x_px',
  'bbox_min_y_px',
  'bbox_max_x_px',
  'bbox_max_y_px',
  'mean_intensity',
  'min_intensity',
  'max_intensity',
  'integrated_intensity',
  'touches_border',
] as const;

export type MeasurementColumn = (typeof MEASUREMENT_COLUMNS)[number];

// ----------------------------------------------------------------------------- images

export interface PixelSize {
  x: number;
  y: number;
  z?: number | null;
  unit: 'µm';
}

export interface ChannelInfo {
  index: number;
  name: string;
  /** Display colour as #RRGGBB. */
  color: string;
  /** Suggested display range (start, end) from source metadata. */
  window?: [number, number] | null;
}

export interface LevelInfo {
  level: number;
  size_x: number;
  size_y: number;
  size_z: number;
  /** Level-0 pixels per level pixel along x and y. */
  downsample: number;
}

export interface ImageMetadata {
  ref: string;
  name: string;
  source: SourceKind;
  format: ImageFormat;
  original_axes: string;
  size_t: number;
  size_c: number;
  size_z: number;
  size_y: number;
  size_x: number;
  dtype: string;
  levels: LevelInfo[];
  channels: ChannelInfo[];
  pixel_size?: PixelSize | null;
  url?: string | null;
  licence?: string | null;
  study?: string | null;
  organism?: string | null;
  /** Plate well from vendor metadata, e.g. `E01` (task_0014). */
  well?: string | null;
  /** Reader that decoded a vendor file, e.g. `bioio-czi 5.0.1`. */
  reader?: string | null;
}

export type ImageListKind = 'image' | 'project' | 'dataset';

export interface ImageListItem {
  ref: string;
  name: string;
  format?: ImageFormat | null;
  size_bytes?: number | null;
  modified?: string | null;
  /** `project` and `dataset` entries come from IDR browse queries; their `ref` is the next query. */
  kind?: ImageListKind;
  /** Datasets of a project, images of a dataset. */
  children?: number | null;
  /** (t, c, z, y, x) of an IDR image from the listing. */
  shape?: [number, number, number, number, number] | null;
}

export interface ImagePage {
  items: ImageListItem[];
  next_cursor?: string | null;
  total?: number | null;
}

/** The 2-D plane an analysis reads. `z = 'max'` requests a maximum projection, null the middle plane. */
export interface PlaneSelection {
  t: number;
  c: number;
  z?: number | 'max' | null;
  level: number;
}

export interface ChannelRender {
  index: number;
  color: string;
  low: number;
  high: number;
}

export interface Histogram {
  ref: string;
  plane: PlaneSelection;
  /** Bin edges, len(counts) + 1. */
  bins: number[];
  counts: number[];
  min: number;
  max: number;
  p1: number;
  p99: number;
  p99_8: number;
}

// ----------------------------------------------------------------------------- segmentation

export interface SegmentationParams {
  engine: EngineName;
  model: string;
  diameter_px?: number | null;
  flow_threshold: number;
  cellprob_threshold: number;
  min_size_px: number;
  norm_low: number;
  norm_high: number;
  tile_overlap: number;
  device: Device;
}

/** Request body of `POST /api/segment`; omitted fields take the server defaults. */
export interface SegmentRequest {
  ref: string;
  plane?: Partial<PlaneSelection>;
  params?: Partial<SegmentationParams>;
  parent_run?: string | null;
  edit_source?: EditSource | null;
  idempotency_key?: string | null;
}

export interface EngineDescriptor {
  name: EngineName;
  version: string;
  models: string[];
  available: boolean;
  reason?: string | null;
  weights_cached?: boolean | null;
  devices: Array<'cpu' | 'cuda'>;
  /** Weights file and SHA-256 prefix; null for the algorithmic baseline. */
  weights?: string | null;
  /** SPDX licence of the engine's code and weights. */
  licence?: string | null;
}

/** Network tiles of the segment stage (row-major grid). */
export interface TileProgress {
  done: number;
  total: number;
  rows: number;
  cols: number;
}

export interface ParamRange {
  min?: number | null;
  max?: number | null;
  exclusive_min: boolean;
  exclusive_max: boolean;
}

/** `GET /api/segment/params`: defaults and allowed ranges of the segmentation parameters. */
export interface SegmentParamsInfo {
  defaults: SegmentationParams;
  ranges: Record<string, ParamRange>;
  tile_size_px: number;
  max_edit_side_px: number;
}

export interface DiameterRequest {
  ref: string;
  plane?: Partial<PlaneSelection>;
  norm_low?: number;
  norm_high?: number;
}

export interface DiameterEstimate {
  ref: string;
  plane: PlaneSelection;
  z_resolved: number | 'max';
  shape: [number, number];
  diameter_px: number;
  diameter_um?: number | null;
  suggested_px: number;
  method: 'cellpose-size-model' | 'otsu-components';
  region: [number, number, number, number];
  objects?: number | null;
  seconds: number;
}

// ----------------------------------------------------------------------------- jobs

export interface JobInfo {
  job_id: string;
  kind: 'segment';
  state: JobState;
  stage?: Stage | null;
  progress: number;
  /** Run ID reserved for this job's result. */
  run_id: string;
  ref: string;
  plane: PlaneSelection;
  engine: EngineName;
  parent_run?: string | null;
  client?: string | null;
  idempotency_key?: string | null;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  queue_position?: number | null;
  cancel_requested: boolean;
  object_count?: number | null;
  error?: ErrorPayload | null;
  /** Stages finished so far; equal to the manifest timings once the run succeeds. */
  timings: StageTiming[];
  /** Tile progress of tiled engines (Cellpose); null otherwise. */
  tiles?: TileProgress | null;
}

// ----------------------------------------------------------------------------- runs

export interface ArtifactInfo {
  name: string;
  media_type: string;
  bytes: number;
  sha256: string;
}

export interface StageTiming {
  stage: Stage;
  seconds: number;
}

export interface InputRecord {
  ref: string;
  name: string;
  url?: string | null;
  format: ImageFormat;
  plane: PlaneSelection;
  z_resolved: number | 'max';
  /** (height, width) of the analysed plane. */
  shape: [number, number];
  dtype: string;
  /** Level-0 pixels per analysis pixel. */
  downsample: number;
  array_sha256: string;
  /** Physical size of one analysis pixel (level downsample applied). */
  pixel_size?: PixelSize | null;
  channel_name?: string | null;
  licence?: string | null;
}

/** Pinned published model that ran (`engine.model` of a manifest). */
export interface ModelIdentity {
  rdf_id: string;
  version: string;
  weights_format: 'torchscript' | 'pytorch_state_dict' | 'onnx';
  sha256: string;
}

export interface EngineRecord {
  /** Engine that produced the labels; `manual-edit` for imported labels. */
  name: RunEngineName;
  version: string;
  model_id: string;
  model_sha256?: string | null;
  model?: ModelIdentity | null;
  /** Model registry version that ran (cellpose engine: 'base' or a trained version such as 'v2'). */
  model_version?: string | null;
  device: 'cpu' | 'cuda';
  effective_params: Record<string, unknown>;
}

export interface EnvironmentRecord {
  python: string;
  platform: string;
  packages: Record<string, string>;
}

/** Immutable provenance record (`manifest.json`, `bia.run/1`). */
export interface RunManifest {
  schema: 'bia.run/1';
  run_id: string;
  status: RunStatus;
  created_at: string;
  finished_at: string;
  client?: string | null;
  parent_run?: string | null;
  edit_source?: EditSource | null;
  input: InputRecord;
  params: SegmentationParams;
  engine?: EngineRecord | null;
  environment: EnvironmentRecord;
  timings: StageTiming[];
  object_count?: number | null;
  artifacts: ArtifactInfo[];
  error?: ErrorPayload | null;
  /** Imported labels of a manual-edit run. */
  edit?: LabelEdit | null;
  /** Editor operation counts of a manual-edit run. */
  edits?: EditSummary | null;
}

/** Correction operations behind a manual-edit run (brush, fill, polygon = paint; eraser, delete = erase). */
export interface EditSummary {
  merge: number;
  split: number;
  paint: number;
  erase: number;
}

/** Imported label file of a `manual-edit` child run and what it changed against the parent (lists capped at 50). */
export interface LabelEdit {
  file_name: string;
  file_format: LabelFileFormat;
  file_bytes: number;
  file_sha256: string;
  parent_labels_sha256: string;
  labels_sha256: string;
  added_count: number;
  removed_count: number;
  changed_count: number;
  unchanged_count: number;
  changed_pixels: number;
  added: number[];
  removed: number[];
  changed: number[];
}

export interface RunSummary {
  run_id: string;
  status: RunStatus;
  created_at: string;
  finished_at: string;
  ref: string;
  image_name: string;
  plane: PlaneSelection;
  z_resolved: number | 'max';
  engine: RunEngineName;
  model_id?: string | null;
  /** Model registry version (cellpose runs). */
  model_version?: string | null;
  object_count?: number | null;
  parent_run?: string | null;
  edit_source?: EditSource | null;
  client?: string | null;
  duration_s: number;
  error_code?: string | null;
}

export interface RunPage {
  items: RunSummary[];
  next_cursor?: string | null;
  total: number;
}

export interface ReproduceReport {
  original_run: string;
  new_run: string;
  original_labels_sha256: string;
  new_labels_sha256: string;
  identical: boolean;
}

// ----------------------------------------------------------------------------- measurements and QC

export interface ColumnSummary {
  column: string;
  min?: number | null;
  max?: number | null;
  mean?: number | null;
  median?: number | null;
}

export type MeasurementValue = number | null;

export interface MeasurementsPage {
  run_id: string;
  schema: 'bia.measurements/1';
  /** Objects in the run. */
  total: number;
  /** Objects matching the filter. */
  matched: number;
  filter?: string | null;
  sort?: string | null;
  descending: boolean;
  units_available: boolean;
  summary: ColumnSummary[];
  columns: string[];
  rows: MeasurementValue[][];
  next_cursor?: string | null;
  /** Class column of the page's rows when an object classifier was applied to the run. */
  classes?: ObjectClasses | null;
}

/** Filter grammar of every interface (schemas/measurements.md). */
export const FILTER_GRAMMAR = 'bia.filter/1';

export type FilterOperator = '>' | '>=' | '<' | '<=' | '==' | '!=';

export interface FilterCheck {
  grammar: 'bia.filter/1';
  run_id: string;
  ok: boolean;
  /** Canonical filter text; null for an empty filter. */
  filter?: string | null;
  clauses: { column: string; op: FilterOperator; value: number }[];
  total: number;
  matched?: number | null;
  error?: ErrorPayload | null;
  /** [start, end) character offsets of the offending clause in the submitted text. */
  span?: [number, number] | null;
}

export interface HistogramBins {
  column: string;
  /** Bin edges over the finite values of all objects (bins + 1). */
  edges: number[];
  all: number[];
  matched: number[];
}

export interface ScatterSample {
  x: string;
  y: string;
  /** [x, y, label] of matching objects. */
  points: [number, number, number][];
  available: number;
  sampled: boolean;
}

export interface MeasurementSummary {
  run_id: string;
  schema: 'bia.measurements/1';
  total: number;
  matched: number;
  filter?: string | null;
  units_available: boolean;
  stats: ColumnSummary[];
  histogram: HistogramBins;
  scatter: ScatterSample;
}

export interface SavedFilter {
  name: string;
  filter: string;
  created_at: string;
  updated_at: string;
}

export interface SavedFilters {
  schema: 'bia.saved-filters/1';
  run_id: string;
  items: SavedFilter[];
}

export interface Point {
  x: number;
  y: number;
}

export interface QcFinding {
  flag: QcFlag;
  labels: number[];
  message: string;
  suggestion: string;
  action: QcAction;
  /** The measurement that triggered the rule, e.g. "3 labels". */
  metric: string;
  severity: 'info' | 'warning';
  /** (min_x, min_y, max_x, max_y) in full-resolution pixels. */
  bbox: [number, number, number, number];
}

export interface ObjectDetail {
  run_id: string;
  label: number;
  values: Record<string, number | null>;
  /** Outer contour in full-resolution pixel coordinates. */
  contour: Point[];
  flags: QcFlag[];
}

// ----------------------------------------------------------------------------- MCP traffic

/** How an MCP session reaches the server; `in-process` is the Studio's built-in assistant. */
export type McpTransport = 'http' | 'stdio' | 'in-process';

export interface McpCallRecord {
  call_id: string;
  ts: string;
  client?: string | null;
  transport: McpTransport;
  /** MCP session that sent the request. */
  session_id?: string | null;
  method: string;
  tool?: string | null;
  request_bytes: number;
  response_bytes: number;
  latency_ms: number;
  ok: boolean;
  error_code?: string | null;
  /** ErrorPayload message and recovery of a failed call. */
  error_message?: string | null;
  recovery?: string | null;
  run_id?: string | null;
  job_id?: string | null;
}

/** Complete JSON-RPC request and response of one call as compact JSON text (recent calls only). */
export interface McpExchange {
  request: string;
  response: string;
  request_truncated?: boolean;
  response_truncated?: boolean;
}

export interface McpCallDetail {
  call: McpCallRecord;
  /** Null when the bodies are no longer kept. */
  exchange?: McpExchange | null;
}

export interface ColdStartStep {
  method: string;
  tool?: string | null;
  request_bytes: number;
  response_bytes: number;
  latency_ms: number;
  budget_bytes: number;
  within_budget: boolean;
}

export interface ColdStartReceipt {
  measured_at: string;
  client: string;
  session_id: string;
  transport: McpTransport;
  protocol_version?: string | null;
  server: string;
  steps: ColdStartStep[];
  tools: string[];
  resource_templates: string[];
}

export interface McpBudgets {
  initialize: number;
  tools_list: number;
  overview: number;
  inspect_image: number;
  result: number;
  overlay_png: number;
}

export interface McpLimits {
  allowed_hosts: string[];
  data_root: string;
  runs_dir: string;
  max_download_bytes: number;
  max_plane_side: number;
  queue: QueueStatus;
  bind: string;
  token_required: boolean;
  offline: boolean;
  budgets: McpBudgets;
}

export interface McpClientInfo {
  session_id: string;
  client: string | null;
  transport: McpTransport;
  connected_at: string;
  last_seen: string;
  calls: number;
}

// ----------------------------------------------------------------------------- status and overview

export interface QueueStatus {
  running: number;
  queued: number;
  /** Maximum queued jobs. */
  capacity: number;
}

export interface StatusInfo {
  version: string;
  ready: boolean;
  device: 'cpu' | 'cuda';
  gpu_name?: string | null;
  engines: EngineDescriptor[];
  queue: QueueStatus;
  mcp_clients: number;
  run_count: number;
  store_bytes: number;
  data_root: string;
  runs_dir: string;
  offline: boolean;
  /** argv that starts this installation's stdio MCP companion, bridged to this server. */
  mcp_stdio_command: string[];
  /** napari launcher availability on the server machine. */
  napari: NapariStatus;
}

/** Whether "Open in napari" can launch a viewer on the server's desktop. */
export interface NapariStatus {
  available: boolean;
  /** Installed napari version. */
  version?: string | null;
  /** Why the launcher is unavailable. */
  reason?: string | null;
}

/** Result of `POST /api/runs/{run_id}/open-in-napari`. */
export interface NapariLaunch {
  run_id: string;
  /** Process ID of the napari viewer started on the server machine. */
  pid: number;
  command: string[];
}

export interface Overview {
  product: string;
  version: string;
  engines: EngineDescriptor[];
  sources: string[];
  allowed_hosts: string[];
  data_root: string;
  recent_runs: RunSummary[];
  queue: QueueStatus;
  next: string;
}

// ----------------------------------------------------------------------------- batches (task_0007)

export const BATCH_SCHEMA = 'bia.batch/1';
export const BATCH_MAX_ITEMS = 200;
export type BatchState = 'queued' | 'running' | 'succeeded' | 'failed' | 'partial' | 'cancelled';
export type BatchItemState = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled';
/** Machine-readable reason of a cancelled batch; clients localize it (`message` is the English text). */
export type BatchStopReason = 'cancel_requested' | 'server_restart' | 'internal_error';

/** One plane selection and one parameter set over `refs`, or over a `find_images` selection (`query`, `folder`). */
export interface BatchRequest {
  best_focus?: boolean;
  refs?: string[] | null;
  query?: string | null;
  folder?: string | null;
  plane?: Partial<PlaneSelection>;
  params?: Partial<SegmentationParams>;
  /** Same key and request: returns the batch, or resumes it once stopped. */
  idempotency_key?: string | null;
}

/** Five-number summary of the object areas of one item. */
export interface AreaBox {
  unit: 'µm²' | 'px';
  min: number;
  q1: number;
  median: number;
  q3: number;
  max: number;
}

export interface BatchItem {
  focus_z?: number | 'max' | null;
  index: number;
  ref: string;
  name: string;
  state: BatchItemState;
  attempts: number;
  job_id?: string | null;
  run_id?: string | null;
  object_count?: number | null;
  area?: AreaBox | null;
  started_at?: string | null;
  finished_at?: string | null;
  duration_s?: number | null;
  error?: ErrorPayload | null;
}

export interface BatchCounts {
  total: number;
  queued: number;
  running: number;
  succeeded: number;
  failed: number;
  cancelled: number;
}

export interface BatchSummary {
  schema: typeof BATCH_SCHEMA;
  batch_id: string;
  state: BatchState;
  idempotency_key: string;
  client?: string | null;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  resumes: number;
  cancel_requested: boolean;
  message?: string | null;
  stop_reason?: BatchStopReason | null;
  current?: number | null;
  counts: BatchCounts;
  request: BatchRequest;
}

/** `bia.batch/1` with its items. */
export interface BatchInfo extends BatchSummary {
  items: BatchItem[];
  next_cursor?: string | null;
}

/** Payload of `batch.*` events: the summary without `request`. */
export type BatchEventData = Omit<BatchSummary, 'request'>;

// ----------------------------------------------------------------------------- events

export type EventType =
  | 'job.created'
  | 'job.updated'
  | 'job.finished'
  | 'run.created'
  | 'run.deleted'
  | 'mcp.call'
  | 'mcp.client'
  | 'status.changed'
  | 'batch.created'
  | 'batch.updated'
  | 'batch.finished'
  | 'experiment.updated'
  | 'training.updated'
  | 'training.finished'
  | 'registry.changed';


/** Payload of `run.deleted`: runs removed from the store (a prune here or in another process). */
export interface RunsDeleted {
  run_ids: string[];
}

/** Envelope of the `bia.events/1` WebSocket stream; `seq` is strictly increasing. */
export interface BiaEvent {
  schema: 'bia.events/1';
  seq: number;
  ts: string;
  type: EventType;
  data: Record<string, unknown>;
}

/** Typed view of an event's payload by type. */
export interface EventPayloads {
  'job.created': JobInfo;
  'job.updated': JobInfo;
  'job.finished': JobInfo;
  'run.created': RunSummary;
  'run.deleted': RunsDeleted;
  'mcp.call': McpCallRecord;
  'mcp.client': McpClientInfo;
  'status.changed': StatusInfo;
  'batch.created': BatchEventData;
  'batch.updated': BatchEventData;
  'batch.finished': BatchEventData;
  'experiment.updated': ExperimentEventData;
  /** Compact job: newest epoch and log line only. */
  'training.updated': TrainingJob;
  'training.finished': TrainingJob;
  /** Registry state without its history. */
  'registry.changed': RegistryState;
}

/** `GET /api/runs/{run_id}/label-at` result. */
export interface LabelAt {
  label: number;
}

// ----------------------------------------------------------------------------- provenance (task_0005)

/** One row of `GET /api/runs/history`: a stored run or a cancelled job (which stores no run). */
export interface RunHistoryItem {
  run_id: string;
  status: 'succeeded' | 'failed' | 'cancelled';
  created_at: string;
  ref: string;
  image_name: string;
  engine: RunEngineName;
  model_id?: string | null;
  /** Absent for cancelled jobs. */
  params?: SegmentationParams | null;
  device?: 'cpu' | 'cuda' | null;
  object_count?: number | null;
  duration_s: number;
  parent_run?: string | null;
  edit_source?: EditSource | null;
  client?: string | null;
  error_code?: string | null;
}

export interface LineageEdge {
  parent: string;
  child: string;
  edit_source?: EditSource | null;
  /** e.g. "diameter_px 17→25". */
  change: string;
}

/** `GET /api/runs/{run_id}/lineage`: every run linked to `run_id` through `parent_run`. */
export interface Lineage {
  run_id: string;
  roots: string[];
  nodes: RunSummary[];
  edges: LineageEdge[];
}

export interface ManifestChange {
  /** Dotted manifest path, e.g. `params.diameter_px`. */
  key: string;
  a?: unknown;
  b?: unknown;
}

export interface AreaStats {
  count: number;
  mean?: number | null;
  median?: number | null;
}

export interface AreaComparison {
  unit: 'µm²' | 'px';
  a: AreaStats;
  b: AreaStats;
  wasserstein: number | null;
  /** Shared histogram bin edges (`counts.length + 1`); absent when an MCP result drops the histogram. */
  bin_edges?: number[] | null;
  counts_a?: number[] | null;
  counts_b?: number[] | null;
}

export interface MatchStats {
  iou_threshold: number;
  matched: number;
  only_a: number;
  only_b: number;
  mean_iou?: number | null;
  f1?: number | null;
  /** Difference categories (task_0011). */
  split: number;
  merged: number;
  added: number;
  removed: number;
}

/** `GET /api/runs/compare/objects`: per-label Difference categories; counts equal `MatchStats`. */
export interface CompareObjects {
  run_a: string;
  run_b: string;
  iou_threshold: number;
  matched: Array<[number, number]>;
  split: Array<{ a: number; b: number[] }>;
  merged: Array<{ b: number; a: number[] }>;
  added: number[];
  removed: number[];
}

/** `GET /api/runs/compare` and the MCP tool `compare_runs` (`bia.compare/1`). */
export interface CompareReport {
  schema: 'bia.compare/1';
  run_a: string;
  run_b: string;
  relation: 'a-parent-of-b' | 'b-parent-of-a' | 'same-family' | 'unrelated';
  same_input: boolean;
  object_count_a?: number | null;
  object_count_b?: number | null;
  object_count_delta?: number | null;
  labels_identical?: boolean | null;
  area?: AreaComparison | null;
  matching?: MatchStats | null;
  manifest_diff: ManifestChange[];
  unchanged_keys: number;
  diff_truncated: boolean;
}

// ----------------------------------------------------------------------------- evaluation and tracking (task_0005)

export interface GroundTruthInfo {
  id: string;
  name: string;
  description: string;
  licence: string;
  citation: string;
  source: string;
  images: number;
  present: number;
  ready: boolean;
  directory: string;
  refs: string[];
  fetch_command: string;
}

export interface ThresholdMetrics {
  iou: number;
  tp: number;
  fp: number;
  fn: number;
  precision?: number | null;
  recall?: number | null;
  f1?: number | null;
  ap?: number | null;
}

export interface EngineEvaluation {
  engine: EngineName;
  model_id?: string | null;
  /** Segmentation parameters shared by the engine's runs (the device may differ). */
  params?: SegmentationParams | null;
  images: number;
  runs: string[];
  gt_objects: number;
  pred_objects: number;
  thresholds: ThresholdMetrics[];
  f1_at_50?: number | null;
  ap_at_50?: number | null;
  ap_at_75?: number | null;
  precision_at_50?: number | null;
  recall_at_50?: number | null;
  mean_matched_iou?: number | null;
}

export interface ImageEvaluation {
  image: string;
  ref: string;
  engine: EngineName;
  run_id: string;
  gt_objects: number;
  pred_objects: number;
  tp: number;
  fp: number;
  fn: number;
  f1_at_50?: number | null;
  ap_at_50?: number | null;
  mean_matched_iou?: number | null;
  /** Error overlay artifact name: TP green, FP magenta, FN amber. */
  overlay: string;
}

export interface EvalMissing {
  image: string;
  engine: EngineName;
  reason: string;
}

export interface FrozenGate {
  rule: string;
  floor_engine: EngineName;
  candidate_engine: EngineName;
  floor_f1?: number | null;
  candidate_f1?: number | null;
  passed?: boolean | null;
}

export interface TrackingRecord {
  logged: boolean;
  uri?: string | null;
  experiment: string;
  mlflow_run_id?: string | null;
  error?: string | null;
}

/** `bia.eval/1` report (`GET /api/evaluations/{eval_id}`). */
export interface EvalReport {
  schema: 'bia.eval/1';
  eval_id: string;
  created_at: string;
  client?: string | null;
  ground_truth: string;
  ground_truth_name: string;
  licence: string;
  matching: string;
  thresholds: number[];
  engines: EngineEvaluation[];
  images: ImageEvaluation[];
  missing: EvalMissing[];
  gate: FrozenGate;
  artifacts: ArtifactInfo[];
  tracking?: TrackingRecord | null;
}

export interface EvalSummary {
  eval_id: string;
  created_at: string;
  ground_truth: string;
  /** Engine → F1 at IoU 0.5. */
  engines: Record<string, number | null>;
  images: number;
  gate_passed?: boolean | null;
}

export interface EvaluateRequest {
  ground_truth?: string;
  runs?: string[] | null;
  engines?: EngineName[] | null;
}

export interface TrackingRun {
  mlflow_run_id: string;
  name?: string | null;
  kind: 'run' | 'evaluation';
  run_id?: string | null;
  engine?: string | null;
  start_time?: string | null;
  params: Record<string, string>;
  metrics: Record<string, number>;
}

export interface TrackingStatus {
  enabled: boolean;
  available: boolean;
  uri?: string | null;
  experiment: string;
  experiment_id?: string | null;
  ui_url?: string | null;
  reason?: string | null;
  runs: TrackingRun[];
}

// ----------------------------------------------------------------------------- built-in assistant (task_0009)

export const TRANSCRIPT_SCHEMA = 'bia.transcript/1';
export type AgentProviderName = 'ollama' | 'anthropic';

export interface TokenUsage {
  input_tokens: number;
  output_tokens: number;
}

export interface AssistantContext {
  ref?: string | null;
  run_id?: string | null;
}

export interface AssistantMessageRequest {
  text: string;
  context?: AssistantContext | null;
}

export type ToolCallState = 'running' | 'ok' | 'error';

export interface ToolCallCard {
  /** 1-based position within the turn. */
  index: number;
  tool: string;
  arguments: Record<string, unknown>;
  state: ToolCallState;
  call_id?: string | null;
  request_bytes: number;
  response_bytes: number;
  latency_ms: number;
  error?: ErrorPayload | null;
  /** Parsed JSON of the tool result text (text when not JSON). */
  result?: unknown;
}

export type CitationKind = 'run' | 'filter' | 'manifest';

export interface Citation {
  kind: CitationKind;
  run_id: string;
  filter?: string | null;
  uri: string;
  /** The answer text names it. */
  in_text: boolean;
  /** kind filter: a measurements call applied this filter to this run (false: the count was not measured). */
  measured: boolean;
}

export interface NumberCheck {
  text: string;
  start: number;
  end: number;
  /** A tool argument or tool result of the conversation holds this value. */
  grounded: boolean;
  /** Not grounded, but the user's question holds it (the user's number, not a measurement). */
  in_question?: boolean;
  /** The answer names its source (a run ID, or a Sources line when no run was used); default true. */
  cited?: boolean;
}

export type TurnState = 'running' | 'answered' | 'failed';

export interface AssistantTurn {
  turn_id: string;
  question: string;
  context?: AssistantContext | null;
  asked_at: string;
  state: TurnState;
  tool_calls: ToolCallCard[];
  answer?: string | null;
  answered_at?: string | null;
  citations: Citation[];
  numbers: NumberCheck[];
  /** Self-check notes the assistant sent back to the model before it answered. */
  checks: string[];
  error?: ErrorPayload | null;
  usage: TokenUsage;
}

export interface Conversation {
  conversation_id: string;
  created_at: string;
  provider: AgentProviderName;
  model: string;
  client: string;
  state: 'idle' | 'running';
  turns: AssistantTurn[];
  usage: TokenUsage;
  /** 0 for a local provider; null when not computed. */
  cost_usd: number | null;
}

export interface AssistantStatus {
  configured: boolean;
  provider?: AgentProviderName | null;
  model?: string | null;
  endpoint?: string | null;
  local: boolean;
  hint?: string | null;
  client: string;
  connected: boolean;
  tools: string[];
  busy: boolean;
}

// ----------------------------------------------------------------------------- deploy, telemetry and CI (task_0008)

export const TELEMETRY_WINDOWS_S = [300, 900, 3600] as const;
export type TelemetryWindow = (typeof TELEMETRY_WINDOWS_S)[number];

export interface GpuInfo {
  name: string;
  driver_version?: string | null;
  memory_total_bytes: number;
  /** How the GPU is read. */
  source: 'nvidia-smi';
}

/** Samples of one telemetry window as parallel columns (oldest first); null = not measurable. */
export interface TelemetrySeries {
  t: string[];
  cpu_percent: (number | null)[];
  memory_used_bytes: (number | null)[];
  disk_read_bps: (number | null)[];
  disk_write_bps: (number | null)[];
  net_recv_bps: (number | null)[];
  gpu_percent: (number | null)[];
  gpu_memory_used_bytes: (number | null)[];
  queue_running: number[];
  queue_queued: number[];
  store_bytes: number[];
}

export interface QueueStats {
  running: number;
  queued: number;
  capacity: number;
  concurrency: number;
  recent_jobs: number;
  avg_wait_s?: number | null;
  avg_run_s?: number | null;
  est_clear_s?: number | null;
}

export interface Telemetry {
  interval_s: number;
  window_s: number;
  history_s: number;
  cpu_count: number;
  memory_total_bytes: number;
  gpu?: GpuInfo | null;
  gpu_reason?: string | null;
  series: TelemetrySeries;
  queue: QueueStats;
}

export interface StoreUsage {
  runs_dir: string;
  run_count: number;
  total_bytes: number;
  runs_bytes: number;
  logs_bytes: number;
  other_bytes: number;
  disk_total_bytes: number;
  disk_free_bytes: number;
  oldest_run_at?: string | null;
}

export interface PruneRequest {
  older_than_days: number;
  dry_run?: boolean;
  force?: boolean;
  /** Delete only these runs (the confirmed preview's `would_delete`); null/absent: every qualifying run. */
  run_ids?: string[] | null;
}

export interface PruneCandidate {
  run_id: string;
  created_at: string;
  status: RunStatus;
  bytes: number;
  children: string[];
}

export interface PruneReport {
  dry_run: boolean;
  force: boolean;
  older_than_days: number;
  cutoff: string;
  runs_dir: string;
  candidates: number;
  deleted: string[];
  would_delete: PruneCandidate[];
  would_delete_count: number;
  kept_parents: PruneCandidate[];
  /** Old runs kept because a queued or running job (of any process) names them as parent_run. */
  kept_active: PruneCandidate[];
  bytes_freed: number;
  errors: string[];
}

export type LogLevelName = 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR' | 'CRITICAL';

export interface LogRecord {
  seq: number;
  ts: string;
  level: LogLevelName;
  logger: string;
  message: string;
  fields: Record<string, unknown>;
}

export interface LogPage {
  /** Newest last. */
  items: LogRecord[];
  capacity: number;
  dropped: number;
}

export type ComputeTargetKind = 'local' | 'docker' | 'kubernetes' | 'slurm';

export interface ComputeTarget {
  kind: ComputeTargetKind;
  active: boolean;
  facts: Record<string, string>;
  artifacts: string[];
  command: string;
}

export interface DeployInfo {
  environment: ComputeTargetKind;
  image_variant?: 'cpu' | 'cuda' | null;
  torch?: string | null;
  targets: ComputeTarget[];
}

export type CiState = 'not_configured' | 'offline' | 'ok' | 'error';

export interface CiJob {
  name: string;
  status: string;
  conclusion?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  duration_s?: number | null;
  html_url?: string | null;
}

export interface CiArtifact {
  name: string;
  size_bytes: number;
  expired: boolean;
}

export interface CiRun {
  id: number;
  number: number;
  workflow: string;
  branch?: string | null;
  sha: string;
  event: string;
  status: string;
  conclusion?: string | null;
  html_url: string;
  created_at: string;
  updated_at: string;
  jobs: CiJob[];
  artifacts: CiArtifact[];
}

export interface CiStatus {
  state: CiState;
  repository?: string | null;
  workflow: string;
  message?: string | null;
  run?: CiRun | null;
  fetched_at?: string | null;
}

// ----------------------------------------------------------------------------- experiments and statistics (task_0014)

export const EXPERIMENT_SCHEMA = 'bia.experiment/1';
export const STATS_SCHEMA = 'bia.stats/1';
export type PlateFormat = 6 | 12 | 24 | 48 | 96 | 384;
export const PLATE_FORMATS: readonly PlateFormat[] = [6, 12, 24, 48, 96, 384];
export type TestFamily = 'kruskal_dunn' | 'welch_games_howell';
export const TEST_FAMILIES: readonly TestFamily[] = ['kruskal_dunn', 'welch_games_howell'];
export type StatsMetric = 'marker_ratio' | 'marker_mean' | 'positive_pct' | 'count' | 'area' | 'colocalization';
export type QuickPresetId = 'marker-positive' | 'count-nuclei' | 'nuclear-intensity' | 'cell-ring' | 'custom' | 'colocalization';

export interface CustomQuickSettings {
  metric: StatsMetric;
  diameter_px: number | null;
  ring_px: number;
  positive_threshold: number | null;
}

export interface QuickPreset {
  schema: 'bia.preset/1';
  id: QuickPresetId;
  version: 1;
  metric: StatsMetric;
  requires_marker: boolean;
}

export interface WatchFolderStatus {
  folder?: string | null;
  experiment_revision?: number | null;
  active: boolean;
  pending: number;
  skipped: { path: string; reason: string }[];
  error?: string | null;
}
/** A file of a folder dropped from the operating system: only its relative name and size leave the browser. */
export interface DroppedFile {
  path: string;
  size: number;
}

export const LOCATE_MAX_FILES = 5000;

export interface LocateFolderRequest {
  name: string;
  files: DroppedFile[];
}

export interface LocatedFolder {
  status: 'found' | 'not_found' | 'ambiguous' | 'search_limit';
  folder?: string | null;
  candidates: string[];
  searched: number;
}
export const STATS_METRICS: readonly StatsMetric[] = ['marker_ratio', 'marker_mean', 'positive_pct', 'count', 'area'];
export type EffectMagnitude = 'negligible' | 'small' | 'medium' | 'large';
export type Significance = 'ns' | '*' | '**' | '***';
export type QcCheckId = 'focus' | 'count_outliers' | 'edge_effect';
export type QcStatus = 'pass' | 'warn' | 'unavailable';

export interface Condition {
  id: string;
  name: string;
  compound?: string | null;
  concentration?: number | null;
  unit?: string | null;
  color: string;
}

export interface WellAssignment {
  well: string;
  condition: string;
  replicate: number;
}

export interface WellImage {
  well: string;
  ref: string;
  field: number;
  source: 'metadata' | 'filename' | 'manual';
}

export interface Exclusion {
  well: string;
  reason: string;
  created_at: string;
  client?: string | null;
}

export interface ExperimentAnalysis {
  second_marker_channel?: number | null;
  preset?: QuickPreset | null;
  best_focus?: boolean;
  nuclear_channel: number;
  marker_channel?: number | null;
  z?: number | 'max' | null;
  params: SegmentationParams;
  ring_px: number;
  positive_threshold?: number | null;
  batch_id?: string | null;
}

export interface Experiment {
  schema: typeof EXPERIMENT_SCHEMA;
  experiment_id: string;
  name: string;
  revision: number;
  created_at: string;
  updated_at: string;
  client?: string | null;
  plate_format: PlateFormat;
  reference_condition?: string | null;
  conditions: Condition[];
  wells: WellAssignment[];
  images: WellImage[];
  exclusions: Exclusion[];
  analysis: ExperimentAnalysis;
}

export interface ExperimentSummary {
  experiment_id: string;
  name: string;
  revision: number;
  updated_at: string;
  plate_format: PlateFormat;
  conditions: number;
  wells: number;
  images: number;
  exclusions: number;
  batch_id?: string | null;
}

export interface CreateExperimentRequest {
  name: string;
  plate_format?: PlateFormat;
}

export type ExperimentOp =
  | { op: 'upsert_condition'; name: string; id?: string | null; compound?: string | null; concentration?: number | null; unit?: string | null; color?: string | null }
  | { op: 'remove_condition'; id: string }
  | { op: 'assign'; wells: string[]; condition: string | null; replicate?: number | null }
  | { op: 'exclude'; wells: string[]; reason: string }
  | { op: 'include'; wells: string[] }
  | { op: 'set_reference'; condition: string }
  | { op: 'set_images'; images: WellImage[] }
  | {
      op: 'set_analysis';
      nuclear_channel?: number | null;
      marker_channel?: number | null;
      clear_marker?: boolean;
      ring_px?: number | null;
      positive_threshold?: number | null;
      clear_threshold?: boolean;
    }
  | { op: 'import_layout'; csv: string }
  | { op: 'restore'; revision: number }
  | { op: 'rename'; name: string };

export interface ExperimentEdit {
  expected_revision: number;
  ops: ExperimentOp[];
}

export interface PlateImportItem {
  ref: string;
  name: string;
  format?: ImageFormat | null;
  well?: string | null;
  field?: number | null;
  source?: 'metadata' | 'filename' | null;
  reason?: string | null;
}

export interface PlateImportPreview {
  folder: string;
  pattern?: string | null;
  items: PlateImportItem[];
  mapped: number;
  unmapped: number;
  formats: Record<string, number>;
  metadata_source?: string | null;
}

export interface PlateImportRequest {
  folder: string;
  pattern?: string | null;
}

export interface AnalyzeExperimentRequest {
  best_focus?: boolean;
  expected_revision: number;
  nuclear_channel?: number | null;
  marker_channel?: number | null;
  z?: number | 'max' | null;
  params?: Partial<SegmentationParams>;
}

export interface GroupStats {
  condition: string;
  name: string;
  n_wells: number;
  n_excluded: number;
  n_objects: number;
  median?: number | null;
  q1?: number | null;
  q3?: number | null;
  mean?: number | null;
  sd?: number | null;
  tested: boolean;
  reason?: string | null;
}

export interface OmnibusTest {
  test: 'kruskal_wallis' | 'welch_anova';
  statistic: number;
  df1: number;
  df2?: number | null;
  p_value: number;
  groups: number;
}

export interface Comparison {
  condition: string;
  name: string;
  reference: string;
  n: number;
  n_reference: number;
  median_difference: number;
  cliffs_delta: number;
  magnitude: EffectMagnitude;
  p_value: number;
  p_adjusted: number;
  significance: Significance;
}

export interface DoseResponseFit {
  compound: string;
  unit?: string | null;
  ic50?: number | null;
  ci_low?: number | null;
  ci_high?: number | null;
  log10_ic50_se?: number | null;
  hill?: number | null;
  top?: number | null;
  bottom?: number | null;
  r_squared?: number | null;
  n_wells: number;
  n_concentrations: number;
  ci_method: string;
  message?: string | null;
}

export interface QcCheck {
  id: QcCheckId;
  status: QcStatus;
  value?: number | null;
  threshold: string;
  detail: string;
  wells: string[];
}

export interface StatsFiles {
  key: string;
  uri: string;
  url: string;
  figures: string[];
  exports: string[];
  /** Dark-theme SVGs of the Results panel (not exports). */
  screen?: string[];
}

export interface StatsResult {
  schema: typeof STATS_SCHEMA;
  experiment_id: string;
  revision: number;
  batch_id?: string | null;
  metric: StatsMetric;
  metric_label: string;
  metric_unit?: string | null;
  unit_of_analysis: 'well';
  test_family: TestFamily;
  correction: 'holm' | 'games_howell';
  alpha: number;
  reference?: string | null;
  wells_total: number;
  wells_analysed: number;
  positive_threshold?: number | null;
  groups: GroupStats[];
  omnibus?: OmnibusTest | null;
  comparisons: Comparison[];
  dose_response: DoseResponseFit[];
  qc: QcCheck[];
  exclusions: { well: string; reason: string }[];
  notes: string[];
  methods_text: string;
  files: StatsFiles;
  /** Only in a size-limited MCP result; REST always returns the complete result. */
  truncated?: boolean;
}

export interface WellRow {
  colocalization?: number | null;
  well: string;
  condition?: string | null;
  replicate?: number | null;
  excluded: boolean;
  exclusion_reason?: string | null;
  images: number;
  analysed_images: number;
  count?: number | null;
  area?: number | null;
  marker_mean?: number | null;
  marker_ratio?: number | null;
  positive_pct?: number | null;
  focus?: number | null;
  run_ids: string[];
}

export interface WellTable {
  experiment_id: string;
  revision: number;
  batch_id?: string | null;
  area_unit?: 'µm²' | 'px' | null;
  positive_threshold?: number | null;
  rows: WellRow[];
}

export interface FixtureFile {
  format: string;
  ref: string;
  licence: string;
  credit: string;
  source: string;
  present: boolean;
}

export interface PlateFixtureInfo {
  id: 'f5';
  name: string;
  licence: string;
  citation: string;
  source: string;
  directory: string;
  plate_folder: string;
  plate_images: number;
  plate_expected: number;
  layout_csv: string;
  samples: FixtureFile[];
  ready: boolean;
  fetch_command: string;
}

/** Payload of `experiment.updated` events. */
export interface ExperimentEventData {
  experiment_id: string;
  revision: number;
  client?: string | null;
}

// ----------------------------------------------------------------------------- training, model registry, classifier (task_0015)

export type ModelStatus = 'candidate' | 'stopped' | 'production' | 'archived' | 'rejected';
export type TrainingState = 'starting' | 'running' | 'paused' | 'evaluating' | 'succeeded' | 'stopped' | 'failed';
export type ActiveReason = 'low_cell_probability' | 'flow_error' | 'models_disagree' | 'unusual_size' | 'qc_flags';
/** Minimum corrected images before Teach the model is enabled (`TRAINING_MIN_IMAGES`). */
export const TRAINING_MIN_IMAGES = 3;
/** Minimum examples per class of the object classifier (`CLASSIFIER_MIN_EXAMPLES`). */
export const CLASSIFIER_MIN_EXAMPLES = 5;

/** One corrected image of the TrainingSet: its newest ``manual-edit`` run and its split. */
export interface TrainingImage {
  /** Image key: reference and plane, e.g. file:f4/images/a.png#t0c0z0l0 */
  key: string;
  ref: string;
  image_name: string;
  plane: PlaneSelection;
  /** Newest succeeded manual-edit run of the image (its labels train) */
  correction_run: string;
  /** Parent of the correction run (the segmentation that was corrected) */
  source_run: string;
  labels_sha256: string;
  objects: number;
  /** Objects added, removed or changed by the correction */
  edits: number;
  /** Diameter the source run used (evaluation scale) */
  diameter_px?: number | null;
  split: 'train' | 'val';
}

/** Corrections saved in the Segmentation tab, split by image with a fixed seed. */
export interface TrainingSet {
  /** Data-root folder the images belong to; null = all */
  project?: string | null;
  seed: number;
  val_fraction: number;
  images: TrainingImage[];
  train_count: number;
  val_count: number;
  objects: number;
  /** SHA-256 of the image keys, label hashes and splits */
  hash: string;
  min_images?: number;
  /** At least min_images corrected images (Teach the model enabled) */
  ready: boolean;
  reason?: string | null;
}

export interface TrainingHyperparameters {
  epochs?: number;
  learning_rate?: number;
  weight_decay?: number;
  batch_size?: number;
  min_train_masks?: number;
}

export interface TrainingRequest {
  /** Data-root folder; null = all corrections */
  project?: string | null;
  hyperparameters?: TrainingHyperparameters;
  device?: 'cpu' | 'cuda' | 'auto';
}

/** What ``start_training`` would do (``bia train --dry-run``). */
export interface TrainingPlan {
  training_set: TrainingSet;
  base_version: string;
  base_model: string;
  /** Pinned Cellpose version the worker must run */
  cellpose_version: string;
  hyperparameters: TrainingHyperparameters;
  device: 'cpu' | 'cuda' | 'auto';
  /** Interpreter of the training worker process (BIA_TRAINING_PYTHON) */
  worker_python: string;
  steps: string[];
}

export interface TrainingEpoch {
  epoch: number;
  train_loss: number;
  val_loss?: number | null;
  learning_rate: number;
  /** Wall time of this epoch */
  seconds: number;
}

/** State of one training job (worker process); live through ``training.updated`` events. */
export interface TrainingJob {
  training_id: string;
  state: TrainingState;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  client?: string | null;
  project?: string | null;
  base_version: string;
  /** Registry version created for the result */
  version?: string | null;
  hyperparameters: TrainingHyperparameters;
  training_set_hash: string;
  train_images: number;
  val_images: number;
  epoch?: number;
  history?: TrainingEpoch[];
  eta_s?: number | null;
  device?: 'cpu' | 'cuda' | null;
  gpu_name?: string | null;
  /** Percent, sampled per epoch */
  gpu_utilization?: number | null;
  gpu_memory_mb?: number | null;
  worker_python: string;
  pause_requested?: boolean;
  stop_requested?: boolean;
  /** Newest training log lines (at most 200) */
  log?: string[];
  error?: ErrorPayload | null;
}

/** Scores of one model on the validation images (corrected labels as reference). */
export interface ModelMetrics {
  f1_at_50: number | null;
  ap_at_50: number | null;
  /** F1 at each IoU threshold of IOU_THRESHOLDS */
  f1_curve: (number | null)[];
  tp: number;
  fp: number;
  fn: number;
  /** Reference objects split into two or more predicted objects */
  false_splits: number;
  /** Predicted objects that merge two or more reference objects */
  false_merges: number;
}

export interface ImageDelta {
  key: string;
  image_name: string;
  ref: string;
  correction_run: string;
  f1_production: number | null;
  f1_candidate: number | null;
  /** f1_candidate - f1_production at IoU 0.5 */
  delta: number | null;
}

/** Frozen before the first full training run (docs/evidence/training_task_0015.md). */
export interface PromotionGate {
  rule: string;
  min_improvement: number;
  max_image_drop: number;
  passed: boolean;
  improvement: number | null;
  images_better: number;
  images_total: number;
  /** Key of the image with the largest drop */
  worst_image?: string | null;
  worst_delta?: number | null;
  reasons?: string[];
}

export interface ModelWeights {
  file: string;
  bytes: number;
  sha256: string;
}

/** The model's own packaged test: test input through the model, compared with the test output. */
export interface ModelSelfTest {
  status: 'passed' | 'failed';
  /** Output tensor compared */
  output: string;
  elements: number;
  mismatched_elements: number;
  mismatched_ppm: number;
  max_abs_diff: number;
  relative_tolerance: number;
  absolute_tolerance: number;
  allowed_mismatched_ppm: number;
  /** RDF config or the bioimageio.spec default */
  tolerance_source: string;
  device: 'cpu' | 'cuda';
  seconds: number;
}

/** bioimage.io package of a version, validated by bioimageio.spec and self-tested by the engine. */
export interface ModelExportInfo {
  file: string;
  bytes: number;
  sha256: string;
  format_version: string;
  /** bioimageio.spec validation summary status */
  validation: string;
  self_test: ModelSelfTest;
  created_at: string;
}

/** Registry entry ``bia.model/1``; append-only except ``status`` (kept in ``registry.json``). */
export interface ModelVersion {
  schema?: 'bia.model/1';
  version: string;
  status: ModelStatus;
  created_at: string;
  engine?: 'cellpose';
  base_version?: string | null;
  base_model: string;
  cellpose_version: string;
  torch_version?: string | null;
  device?: 'cpu' | 'cuda' | null;
  training_id?: string | null;
  training_set?: TrainingSet | null;
  hyperparameters?: TrainingHyperparameters | null;
  epochs_done?: number;
  train_losses?: number[];
  val_losses?: (number | null)[];
  diam_mean: number;
  /** Mean object diameter of the training labels (px) */
  diam_labels?: number | null;
  weights: ModelWeights;
  production_metrics?: ModelMetrics | null;
  candidate_metrics?: ModelMetrics | null;
  per_image?: ImageDelta[];
  gate?: PromotionGate | null;
  /** Training wall time */
  seconds?: number | null;
  export?: ModelExportInfo | null;
}

export interface RegistryEvent {
  revision: number;
  at: string;
  action: 'register' | 'promote' | 'reject' | 'rollback' | 'auto_train';
  version?: string | null;
  production_before: string;
  production_after: string;
  client?: string | null;
}

/** ``registry.json`` (``bia.registry/1``): statuses and production pointer; every write needs its revision. */
export interface RegistryState {
  schema?: 'bia.registry/1';
  revision: number;
  production: string;
  statuses: Record<string, ModelStatus>;
  /** Null = auto-train off */
  auto_train_after?: number | null;
  history?: RegistryEvent[];
}

export interface ModelVersionSummary {
  version: string;
  status: ModelStatus;
  base_version: string | null;
  base_model: string;
  cellpose_version: string;
  created_at: string;
  training_set_hash: string | null;
  images: number;
  /** Validation F1@0.5 of this version (candidate metrics) */
  f1_at_50: number | null;
  gate_passed: boolean | null;
  /** Stored runs that recorded this version */
  runs: number;
  exported: boolean;
}

/** ``App.models`` (MCP tool ``models``): registry revision, production and version summaries. */
export interface ModelsPage {
  revision: number;
  production: string;
  auto_train_after: number | null;
  versions: ModelVersionSummary[];
  /** Running or newest training job (log omitted) */
  training?: TrainingJob | null;
}

export interface ModelStatusRequest {
  action: 'promote' | 'reject' | 'rollback';
  /** Version to promote or reject; rollback ignores it */
  version?: string | null;
  expected_revision: number;
}

export interface AutoTrainRequest {
  /** Null switches auto-train off */
  after?: number | null;
  expected_revision: number;
}

export interface ActiveSuggestion {
  rank: number;
  run_id: string;
  ref: string;
  image_name: string;
  model_version: string | null;
  uncertainty: number;
  reasons: ActiveReason[];
  /** Raw signal per reason, each scaled to 0..1 */
  signals: Record<string, number>;
}

export interface ActiveLearningPage {
  items: ActiveSuggestion[];
  /** Uncorrected segmentation runs ranked */
  considered: number;
  rule: string;
}

export interface ClassifierExample {
  run_id: string;
  label: number;
  class_name: string;
}

export interface ClassifierTrainRequest {
  name: string;
  classes: string[];
  examples: ClassifierExample[];
  /** Measurement columns; default morphology+intensity */
  features?: string[] | null;
  /** Separate held-out set from other runs: train on every example, score on these */
  held_out_examples?: ClassifierExample[] | null;
}

export interface FeatureImportance {
  feature: string;
  importance: number;
}

/** ``bia.classifier/1``: a trained object classifier (model file in the skops format, never pickle). */
export interface ClassifierVersion {
  schema?: 'bia.classifier/1';
  classifier_id: string;
  name: string;
  created_at: string;
  client?: string | null;
  classes: string[];
  features: string[];
  examples: ClassifierExample[];
  examples_per_class: Record<string, number>;
  held_out: number;
  /** The separate held-out set the metrics were computed on; null for a stratified share */
  held_out_examples?: ClassifierExample[] | null;
  /** Rows = true class, columns = predicted class (held-out) */
  confusion: number[][];
  accuracy: number;
  /** Accuracy threshold frozen at activation */
  threshold: number;
  passed: boolean;
  feature_importance: FeatureImportance[];
  seed: number;
  file: ModelWeights;
  sklearn_version: string;
  skops_version: string;
}

export interface ClassifierApplyRequest {
  classifier_id: string;
  run_ids: string[];
}

export interface ClassFractions {
  run_id: string;
  classifier_id: string;
  class_names: string[];
  counts: number[];
  fractions: number[];
  total: number;
}

export interface ClassifierApplyResult {
  classifier_id: string;
  runs: ClassFractions[];
}

/** Class column of a measurements page: ``values[i]`` is the class index of ``rows[i]`` (null = unclassified). */
export interface ObjectClasses {
  classifier_id: string;
  name: string;
  class_names: string[];
  values: (number | null)[];
}


// ----------------------------------------------------------------------------- Home folder preview (task_0013)

export interface DetectedChannel {
  index: number;
  name: string;
  role: 'nuclei' | 'marker' | 'cytoplasm' | 'unknown';
  confidence: 'high' | 'low';
  reason: string;
}

export interface DetectedField {
  ref: string;
  name: string;
  format: ImageFormat;
  channels: DetectedChannel[];
  pixel_size?: PixelSize | null;
  size_z: number;
  /** Plane height and width in level-0 pixels. */
  size_y?: number | null;
  size_x?: number | null;
  well?: string | null;
  field?: number | null;
  well_source?: 'metadata' | 'filename' | null;
}

export interface DetectionReport {
  schema: 'bia.detection/1';
  folder: string;
  formats: Partial<Record<ImageFormat, number>>;
  plate_format?: PlateFormat | null;
  fields: DetectedField[];
  skipped: { path: string; reason: string }[];
  warnings: { code: DetectionWarningCode; message: string }[];
}

/** Compute time of a quick analysis from earlier comparable runs of this store (`GET /api/quick/estimate`). */
export interface RunEstimate {
  fields: number;
  /** Null when the store has no comparable succeeded run: no number is shown. */
  seconds?: number | null;
  per_field_seconds?: number | null;
  runs: number;
  engine: EngineName;
  device?: 'cpu' | 'cuda' | null;
}

export type QuickExampleId = 'synthetic-plate' | 'bbbc013';

export interface ExamplePreparation {
  state: JobState;
  stage?: 'write' | 'download' | 'convert' | null;
  progress: number;
  bytes_done: number;
  bytes_total: number;
  cancel_requested: boolean;
  started_at: string;
  finished_at?: string | null;
  error?: ErrorPayload | null;
}

/** A Home example project (`GET /api/quick/examples`). */
export interface QuickExample {
  id: QuickExampleId;
  folder: string;
  layout_csv?: string | null;
  network: boolean;
  download_bytes: number;
  licence: string;
  source?: string | null;
  citation?: string | null;
  ready: boolean;
  unavailable?: 'offline' | null;
  preparation?: ExamplePreparation | null;
}

export type DetectionWarningCode =
  | 'empty'
  | 'incomplete_plate'
  | 'unmapped_wells'
  | 'unknown_pixel_size'
  | 'confirm_channels'
  | 'multiple_z';
