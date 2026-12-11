/**
 * Pure helpers of the Training tab (task_0015): the project of an image, the
 * Teach-the-model stepper, the version to compare, the model lineage and the
 * classifier's clicked examples.
 */

import type { ClassifierExample, ModelStatus, ModelVersionSummary, TrainingJob, TrainingSet } from '../api/types';

/** Data-root folder of a `file:` reference (the training project until projects arrive); null otherwise. */
export function projectOf(ref: string | null): string | null {
  if (!ref || !ref.startsWith('file:')) return null;
  const path = ref.slice(5).replace(/\\/g, '/').replace(/^\/+/, '');
  const slash = path.indexOf('/');
  return slash > 0 ? path.slice(0, slash) : null;
}

export const ACTIVE_TRAINING_STATES: readonly TrainingJob['state'][] = ['starting', 'running', 'paused', 'evaluating'];

export function isTrainingActive(job: TrainingJob | null | undefined): boolean {
  return !!job && ACTIVE_TRAINING_STATES.includes(job.state);
}

export type StepState = 'done' | 'active' | 'todo' | 'blocked';

export interface Steps {
  collect: StepState;
  train: StepState;
  compare: StepState;
  promote: StepState;
}

/** State of the four Teach-the-model steps from the training set, the newest job and the compared version. */
export function teachSteps(set: TrainingSet | undefined, job: TrainingJob | null | undefined, compared: ModelVersionSummary | null): Steps {
  const collect: StepState = set?.ready ? 'done' : 'active';
  if (collect !== 'done') return { collect, train: 'todo', compare: 'todo', promote: 'todo' };
  if (isTrainingActive(job)) return { collect, train: 'active', compare: 'todo', promote: 'todo' };
  const candidate = compared && (compared.status === 'candidate' || compared.status === 'stopped') ? compared : null;
  if (!candidate) {
    const promoted = compared?.status === 'production' && compared.version !== 'base';
    return promoted ? { collect, train: 'done', compare: 'done', promote: 'done' } : { collect, train: 'active', compare: 'todo', promote: 'todo' };
  }
  return { collect, train: 'done', compare: 'done', promote: candidate.gate_passed ? 'active' : 'blocked' };
}

/** The version the Compare panel shows by default: the newest candidate or stopped version, else production. */
export function defaultCompared(versions: readonly ModelVersionSummary[], production: string): string | null {
  const open = versions.filter((v) => v.status === 'candidate' || v.status === 'stopped');
  const newest = [...open].sort((a, b) => (a.created_at < b.created_at ? 1 : -1))[0];
  return newest?.version ?? (versions.some((v) => v.version === production) ? production : null);
}

export interface LineageNode {
  version: string;
  status: ModelStatus;
  trainingHash: string | null;
}

/** The chain from the base model to `tip` through `base_version` links (oldest first). */
export function lineage(versions: readonly ModelVersionSummary[], tip: string | null): LineageNode[] {
  const byVersion = new Map(versions.map((v) => [v.version, v]));
  const chain: LineageNode[] = [];
  const seen = new Set<string>();
  let current = tip ? byVersion.get(tip) : undefined;
  while (current && !seen.has(current.version)) {
    seen.add(current.version);
    chain.unshift({ version: current.version, status: current.status, trainingHash: current.training_set_hash });
    current = current.base_version ? byVersion.get(current.base_version) : undefined;
  }
  return chain;
}

/** Seconds as `2 m 40 s` style parts; null for unknown. */
export function etaParts(seconds: number | null | undefined): { m: number; s: number } | null {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds) || seconds < 0) return null;
  const total = Math.round(seconds);
  return { m: Math.floor(total / 60), s: total % 60 };
}

/** An example clicked on object `label` of `run_id`; the stored point marks it in the viewer. */
export interface ClickedExample extends ClassifierExample {
  x: number;
  y: number;
}

/**
 * Applies a click: a new object becomes an example of `className`; clicking an example again with its
 * own class removes it; with another class it changes class.
 */
export function toggleExample(examples: readonly ClickedExample[], click: ClickedExample): ClickedExample[] {
  const index = examples.findIndex((e) => e.run_id === click.run_id && e.label === click.label);
  if (index < 0) return [...examples, click];
  if (examples[index]?.class_name === click.class_name) return examples.filter((_, i) => i !== index);
  return examples.map((e, i) => (i === index ? { ...e, class_name: click.class_name } : e));
}

export function examplesPerClass(examples: readonly ClassifierExample[], classes: readonly string[]): number[] {
  return classes.map((name) => examples.filter((e) => e.class_name === name).length);
}
