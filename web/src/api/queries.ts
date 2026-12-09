/**
 * TanStack Query bindings for the REST API. Query keys are the single cache
 * identity used by the event bridge to update or invalidate data.
 */

import {
  keepPreviousData,
  QueryClient,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';
import { ApiError, api, type MeasurementsQuery } from './client';
import type { JobInfo, McpCallRecord, SegmentRequest } from './types';

export const qk = {
  status: ['status'] as const,
  metadata: (ref: string) => ['metadata', ref] as const,
  histogram: (ref: string, t: number, c: number, z: number, level: number) => ['histogram', ref, t, c, z, level] as const,
  runs: ['runs'] as const,
  runsRecent: ['runs', 'recent'] as const,
  runsForRef: (ref: string) => ['runs', 'ref', ref] as const,
  run: (runId: string) => ['run', runId] as const,
  measurements: (runId: string, q: MeasurementsQuery) =>
    ['measurements', runId, q.filter ?? '', q.sort ?? '', q.descending ?? false, (q.columns ?? []).join(','), q.limit ?? 0] as const,
  object: (runId: string, label: number) => ['object', runId, label] as const,
  qc: (runId: string) => ['qc', runId] as const,
  jobs: ['jobs'] as const,
  mcpCalls: ['mcp', 'calls'] as const,
  mcpClients: ['mcp', 'clients'] as const,
  images: (query: string) => ['images', query] as const,
};

export const MCP_CALL_LIMIT = 500;
export const MEASUREMENT_ROW_LIMIT = 5000;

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
