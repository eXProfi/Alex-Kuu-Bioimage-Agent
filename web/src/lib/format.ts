/**
 * Locale-aware presentation formatting. Machine identifiers (refs, run IDs,
 * error codes) are never localised.
 */

export function formatNumber(value: number | null | undefined, locale: string, maxFractionDigits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return new Intl.NumberFormat(locale, { maximumFractionDigits: maxFractionDigits }).format(value);
}

/** Fixed-decimal formatting for scores in [0, 1] (F1, AP, IoU) so table columns align. */
export function formatScore(value: number | null | undefined, locale: string, fractionDigits = 3): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return new Intl.NumberFormat(locale, { minimumFractionDigits: fractionDigits, maximumFractionDigits: fractionDigits }).format(value);
}

/** Significant-digit formatting for measured values of unknown magnitude. */
export function formatMeasure(value: number | null | undefined, locale: string): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const abs = Math.abs(value);
  if (abs !== 0 && (abs < 0.001 || abs >= 1e7)) {
    return new Intl.NumberFormat(locale, { notation: 'scientific', maximumSignificantDigits: 3 }).format(value);
  }
  const digits = abs >= 1000 ? 1 : abs >= 100 ? 1 : abs >= 1 ? 2 : 3;
  return new Intl.NumberFormat(locale, { maximumFractionDigits: digits }).format(value);
}

/**
 * Three significant digits for quantities whose unit is free text (IC50 in M, nM, µg/mL …):
 * scientific notation below 0.001 and from 1e6, so 1.1e-8 M is never shown as 0.
 */
export function formatSignificant(value: number | null | undefined, locale: string, digits = 3): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const abs = Math.abs(value);
  if (abs !== 0 && (abs < 0.001 || abs >= 1e6)) {
    return new Intl.NumberFormat(locale, { notation: 'scientific', maximumSignificantDigits: digits }).format(value);
  }
  return new Intl.NumberFormat(locale, { maximumSignificantDigits: digits }).format(value);
}

/** Unit symbols used inside formatted numbers, per UI language (SI and IEC conventions of each language). */
const UNIT_SYMBOLS = {
  en: { bytes: ['B', 'KB', 'MB', 'GB', 'TB'], s: 's', min: 'min' },
  ru: { bytes: ['Б', 'КБ', 'МБ', 'ГБ', 'ТБ'], s: 'с', min: 'мин' },
} as const;

function unitSymbols(locale: string): (typeof UNIT_SYMBOLS)[keyof typeof UNIT_SYMBOLS] {
  return locale.toLowerCase().startsWith('ru') ? UNIT_SYMBOLS.ru : UNIT_SYMBOLS.en;
}

/** The byte unit symbol of a power of 1024 (0 = bytes, 1 = KB) in the UI language. */
export function byteUnit(locale: string, power: number): string {
  const units = unitSymbols(locale).bytes;
  return units[Math.min(Math.max(0, power), units.length - 1)] ?? units[0];
}

/** Binary byte sizes with decimal-looking units, as the MCP byte budgets are stated (16 KB = 16384 B). */
export function formatBytes(bytes: number | null | undefined, locale: string): string {
  if (bytes == null || !Number.isFinite(bytes) || bytes < 0) return '—';
  const units = unitSymbols(locale).bytes;
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const digits = unit === 0 ? 0 : value >= 100 ? 0 : 1;
  return `${new Intl.NumberFormat(locale, { maximumFractionDigits: digits }).format(value)} ${units[unit]}`;
}

export function formatDuration(seconds: number | null | undefined, locale: string): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return '—';
  const symbols = unitSymbols(locale);
  if (seconds < 60) return `${new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(seconds)} ${symbols.s}`;
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)} ${symbols.min} ${total % 60} ${symbols.s}`;
}

/** HH:MM:SS in UTC (activity and call logs are shown in UTC like the run IDs). */
export function formatTimeUtc(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toISOString().slice(11, 19);
}

/** YYYY-MM-DD HH:MM in UTC. */
export function formatDateTimeUtc(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return `${d.toISOString().slice(0, 10)} ${d.toISOString().slice(11, 16)}`;
}

export function secondsBetween(startIso: string | null | undefined, endIso: string | null | undefined, nowMs: number): number | null {
  if (!startIso) return null;
  const start = Date.parse(startIso);
  const end = endIso ? Date.parse(endIso) : nowMs;
  if (Number.isNaN(start) || Number.isNaN(end)) return null;
  return Math.max(0, (end - start) / 1000);
}

/** Last 8 characters of a run ID (its random suffix), as shown in compact rows. */
export function shortRunId(runId: string): string {
  const idx = runId.lastIndexOf('_');
  return idx >= 0 ? runId.slice(idx + 1) : runId.slice(-8);
}

export function shortJobId(jobId: string): string {
  return jobId.startsWith('job_') ? jobId.slice(4, 12) : jobId.slice(0, 8);
}

/**
 * Splits an engine version record such as `cellpose 3.1.1.3, torch 2.15.0+cpu`
 * into the engine's own version (`3.1.1.3`) and the remaining components
 * (`torch 2.15.0+cpu`), so labels do not repeat the engine name. A bare
 * version (`3.1.1`) is the engine's own; a first component that names another
 * package stays in `detail`.
 */
export function splitEngineVersion(engine: string, version: string): { own: string | null; detail: string | null } {
  const parts = version
    .split(',')
    .map((p) => p.trim())
    .filter((p) => p !== '');
  const first = parts[0];
  const prefix = `${engine.toLowerCase()} `;
  const rest = parts.slice(1).join(', ') || null;
  if (first !== undefined && first.toLowerCase().startsWith(prefix)) {
    const own = first.slice(prefix.length).trim();
    return { own: own === '' ? null : own, detail: rest };
  }
  // A bare version number is the engine's own version.
  if (first !== undefined && /^v?\d/i.test(first)) return { own: first, detail: rest };
  return { own: null, detail: parts.length ? parts.join(', ') : null };
}

/** Full engine description for provenance rows: `Cellpose 3.1.1.3 (torch 2.15.0+cpu)`. */
export function engineDescription(label: string, engine: string, version: string): string {
  const { own, detail } = splitEngineVersion(engine, version);
  const head = own ? `${label} ${own}` : label;
  return detail ? `${head} (${detail})` : head;
}

/** Editable text of a number in the UI language: no grouping, the language's decimal separator, at most 6 significant digits. */
export function formatEditableNumber(value: number, locale: string): string {
  if (!Number.isFinite(value)) return '';
  return new Intl.NumberFormat(locale, { maximumSignificantDigits: 6, useGrouping: false }).format(value);
}

/** Parses a number typed with either decimal separator; spaces (including group spaces) are ignored. Returns null for anything else. */
export function parseEditableNumber(text: string): number | null {
  const normalized = text.replace(/[\s\u00a0\u202f]/g, '').replace(',', '.').replace(/^\u2212/, '-');
  if (!/^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(normalized)) return null;
  const value = Number(normalized);
  return Number.isFinite(value) ? value : null;
}
