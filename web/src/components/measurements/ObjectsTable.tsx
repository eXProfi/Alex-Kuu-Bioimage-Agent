/**
 * Full measurement table of the Measurements tab: every matching object of
 * the run (tested with 50 000), virtualised with TanStack Virtual. Rows are
 * fetched from the server in blocks of TABLE_BLOCK rows by offset, only for
 * the blocks on screen; sorting happens on the server. A row click selects
 * the object in the shared selection (Images viewer and inspector); Enter
 * selects, Shift adds, arrows move between rows, double click or "Show in
 * viewer" opens the object in the Images tab. When a classifier was applied
 * to the run, a read-only class column follows the measurements.
 */

import { keepPreviousData, useQueries } from '@tanstack/react-query';
import { useVirtualizer } from '@tanstack/react-virtual';
import { ArrowDown, ArrowUp } from 'lucide-react';
import { useEffect, useMemo, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { api } from '../../api/client';
import { qk } from '../../api/queries';
import type { MeasurementValue } from '../../api/types';
import { formatMeasure } from '../../lib/format';
import { blocksForRange, columnKey, TABLE_BLOCK } from '../../lib/measureTable';

const ROW_HEIGHT = 22;
const VISIBLE_ROWS = 24;

interface ObjectsTableProps {
  runId: string;
  columns: string[];
  filter: string | null;
  sort: string | null;
  descending: boolean;
  /** Matching objects (rows of the table). */
  count: number;
  selection: number[];
  onSelect: (label: number, additive: boolean) => void;
  onShow: (label: number) => void;
  onSort: (column: string) => void;
}

export function ObjectsTable({ runId, columns, filter, sort, descending, count, selection, onSelect, onShow, onSort }: ObjectsTableProps) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const scrollRef = useRef<HTMLDivElement>(null);
  // The Studio is not built with React Compiler, so the compiler's skip notice for TanStack Virtual does not apply.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({
    count,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 12,
  });
  // A new result (run, filter or order) starts at its first row, not at the old offset clamped to the new length.
  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = 0;
  }, [runId, filter, sort, descending]);
  const items = virtualizer.getVirtualItems();
  const first = items[0]?.index ?? 0;
  const last = items[items.length - 1]?.index ?? -1;
  const blocks = blocksForRange(first, last, count);

  const query = (block: number) => ({ filter, sort, descending, columns, limit: TABLE_BLOCK, offset: block * TABLE_BLOCK });
  const results = useQueries({
    queries: blocks.map((block) => ({
      queryKey: qk.measurements(runId, query(block)),
      queryFn: ({ signal }: { signal: AbortSignal }) => api.measurements(runId, query(block), signal),
      staleTime: Infinity,
      placeholderData: keepPreviousData,
    })),
  });
  const rowsByIndex = useMemo(() => {
    const map = new Map<number, MeasurementValue[]>();
    const classMap = new Map<number, string>();
    results.forEach((r, i) => {
      const page = r.data;
      const block = blocks[i];
      if (!page || block === undefined || r.isPlaceholderData || page.columns.join(',') !== columns.join(',')) return;
      page.rows.forEach((row, j) => map.set(block * TABLE_BLOCK + j, row));
      const classes = page.classes;
      if (!classes) return;
      classes.values.forEach((value, j) => {
        if (value !== null) classMap.set(block * TABLE_BLOCK + j, classes.class_names[value] ?? String(value));
      });
    });
    return { rows: map, classes: classMap };
    // results changes identity every render; the data identities decide.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [results.map((r) => r.dataUpdatedAt).join(','), blocks.join(','), columns.join(',')]);
  const failed = results.find((r) => r.error)?.error;
  const hasClasses = results.some((r) => r.data?.classes);
  const extra = hasClasses ? 1 : 0;

  const selected = new Set(selection);
  const primary = selection.length > 0 ? selection[selection.length - 1] : undefined;
  const template = `56px 76px repeat(${Math.max(columns.length - 1, 0) + extra}, minmax(104px, 1fr))`;
  const minWidth = 56 + 76 + (Math.max(columns.length - 1, 0) + extra) * 104;

  const focusRow = (index: number) => {
    const clamped = Math.max(0, Math.min(count - 1, index));
    virtualizer.scrollToIndex(clamped, { align: 'auto' });
    window.requestAnimationFrame(() => {
      scrollRef.current?.querySelector<HTMLElement>(`[data-index="${clamped}"]`)?.focus();
    });
  };

  return (
    <div className="mtable ftable" role="table" aria-label={t('measureTab.tableLabel')} aria-rowcount={count + 1}>
      {failed ? <p className="field-error inline">{(failed as Error).message}</p> : null}
      <div className="ftable-scroll" ref={scrollRef} style={{ height: ROW_HEIGHT * VISIBLE_ROWS + 40 }}>
        <div className="mtable-head ftable-head" role="rowgroup" style={{ minWidth }}>
          <div className="mtable-row" role="row" aria-rowindex={1} style={{ gridTemplateColumns: template }}>
            <div role="columnheader" className="mtable-cell col-">
              {t('measurements.rowNumber')}
            </div>
            {columns.map((c) => {
              const active = sort === c;
              return (
                <div key={c} role="columnheader" className={`mtable-cell col-${c === 'label' ? 'label' : 'value'}`} aria-sort={active ? (descending ? 'descending' : 'ascending') : 'none'}>
                  <button type="button" className="sort-btn" onClick={() => onSort(c)} title={c}>
                    <span>{t(columnKey(c))}</span>
                    {active ? descending ? <ArrowDown size={12} aria-hidden="true" /> : <ArrowUp size={12} aria-hidden="true" /> : null}
                  </button>
                </div>
              );
            })}
            {hasClasses ? (
              <div role="columnheader" className="mtable-cell col-value">
                {t('measureTab.classColumn')}
              </div>
            ) : null}
          </div>
        </div>
        <div role="rowgroup" style={{ height: virtualizer.getTotalSize(), position: 'relative', minWidth }}>
          {items.map((item) => {
            const row = rowsByIndex.rows.get(item.index);
            const label = row ? Number(row[0]) : null;
            const isSelected = label !== null && selected.has(label);
            return (
              <div
                key={item.key}
                data-index={item.index}
                role="row"
                aria-rowindex={item.index + 2}
                aria-selected={label !== null ? isSelected : undefined}
                aria-busy={row ? undefined : true}
                tabIndex={0}
                className={`mtable-row ftable-row${isSelected ? ' selected' : ''}${label !== null && label === primary ? ' primary' : ''}`}
                style={{ transform: `translateY(${item.start}px)`, height: ROW_HEIGHT, gridTemplateColumns: template }}
                onClick={(e) => {
                  if (label !== null) onSelect(label, e.shiftKey);
                }}
                onDoubleClick={() => {
                  if (label !== null) onShow(label);
                }}
                onKeyDown={(e) => {
                  if ((e.key === 'Enter' || e.key === ' ') && label !== null) {
                    e.preventDefault();
                    onSelect(label, e.shiftKey);
                  } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                    e.preventDefault();
                    focusRow(item.index + (e.key === 'ArrowDown' ? 1 : -1));
                  } else if (e.key === 'PageDown' || e.key === 'PageUp') {
                    e.preventDefault();
                    focusRow(item.index + (e.key === 'PageDown' ? VISIBLE_ROWS : -VISIBLE_ROWS));
                  } else if (e.key === 'Home' || e.key === 'End') {
                    e.preventDefault();
                    focusRow(e.key === 'Home' ? 0 : count - 1);
                  }
                }}
              >
                <div role="cell" className="mtable-cell mono col-">
                  {item.index + 1}
                </div>
                {columns.map((c, j) => (
                  <div key={c} role="cell" className={`mtable-cell mono col-${c === 'label' ? 'label' : 'value'}`}>
                    {row ? (c === 'label' ? `#${row[j]}` : formatMeasure(row[j] ?? null, lang)) : j === 0 ? t('measureTab.loadingRow') : ''}
                  </div>
                ))}
                {hasClasses ? (
                  <div role="cell" className="mtable-cell col-value">
                    {rowsByIndex.classes.get(item.index) ?? ''}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
