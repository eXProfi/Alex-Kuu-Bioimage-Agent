/**
 * MCP Console tab (engineering group): the call log — time, client, transport,
 * method/tool, request and response bytes, latency, status or error code — fed
 * by `GET /api/mcp/calls` and live `mcp.call` events (virtualised; a row opens
 * the call in the Tool call inspector), plus the task_0009 regions of
 * `panel_agent_mcp_v1.png`: inspector, cold start receipt, connected clients,
 * errors and recovery, security and limits, byte budget chart and transcript export.
 */

import { createColumnHelper, tableFeatures, useTable } from '@tanstack/react-table';
import { useVirtualizer } from '@tanstack/react-virtual';
import { CircleCheck, CircleX } from 'lucide-react';
import { useId, useMemo, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload, urls } from '../../api/client';
import { useMcpCalls, useMcpLimits } from '../../api/queries';
import type { McpCallRecord } from '../../api/types';
import { formatBytes, formatNumber, formatTimeUtc } from '../../lib/format';
import { filterCalls } from '../../lib/mcpCalls';
import { useSession } from '../../state/session';
import { useStudio } from '../../state/studio';
import { ErrorNote, Panel } from '../ui';
import { BudgetChartPanel, ClientsPanel, ColdStartPanel, ErrorsPanel, InspectorPanel, LimitsPanel, TranscriptPanel } from './ConsolePanels';

const ROW_HEIGHT = 22;
const features = tableFeatures({});
const helper = createColumnHelper<typeof features, McpCallRecord>();

export function McpConsoleTab() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const calls = useMcpCalls();
  const filter = useStudio((s) => s.mcpFilter);
  const setFilter = useStudio((s) => s.setMcpFilter);
  const scrollRef = useRef<HTMLDivElement>(null);
  const filterId = useId();
  const limits = useMcpLimits();
  const inspected = useSession((s) => s.inspectCallId);
  const setInspected = useSession((s) => s.setInspectCallId);
  const all = useMemo(() => calls.data ?? [], [calls.data]);
  const shown = useMemo(() => filterCalls(all, filter.text, filter.errorsOnly), [all, filter.text, filter.errorsOnly]);

  const columns = useMemo(
    () =>
      helper.columns([
        helper.accessor((c) => c.ts, { id: 'time', header: () => t('mcp.time'), cell: (c) => formatTimeUtc(c.getValue()) }),
        helper.accessor((c) => c.client ?? '—', { id: 'client', header: () => t('mcp.client') }),
        helper.accessor((c) => c.transport, { id: 'transport', header: () => t('mcp.transport') }),
        helper.accessor((c) => (c.tool ? `${c.method} · ${c.tool}` : c.method), { id: 'method', header: () => t('mcp.method') }),
        helper.accessor((c) => c.request_bytes, { id: 'request', header: () => t('mcp.request'), cell: (c) => formatBytes(c.getValue(), lang) }),
        helper.accessor((c) => c.response_bytes, { id: 'response', header: () => t('mcp.response'), cell: (c) => formatBytes(c.getValue(), lang) }),
        helper.accessor((c) => c.latency_ms, {
          id: 'latency',
          header: () => t('mcp.latency'),
          cell: (c) => t('mcp.latencyValue', { value: formatNumber(c.getValue(), lang, 1) }),
        }),
        helper.accessor((c) => c, {
          id: 'status',
          header: () => t('mcp.status'),
          cell: (c) => {
            const call = c.getValue();
            return call.ok ? (
              <span className="c-green">
                <CircleCheck size={14} aria-hidden="true" /> {t('mcp.ok')}
              </span>
            ) : (
              <span className="c-magenta">
                <CircleX size={14} aria-hidden="true" /> <code>{call.error_code ?? 'ERROR'}</code>
              </span>
            );
          },
        }),
      ]),
    [t, lang],
  );

  const table = useTable({ features, columns, data: shown, getRowId: (c) => c.call_id });
  const rows = table.getRowModel().rows;
  // The Studio is not built with React Compiler, so the compiler's skip notice for TanStack Virtual does not apply.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 12,
    getItemKey: (i) => rows[i]?.id ?? i,
  });
  const header = table.getHeaderGroups()[0];

  const actions = (
    <div className="mcp-filters">
      <label htmlFor={filterId} className="visually-hidden">
        {t('mcp.filter')}
      </label>
      <input id={filterId} className="input" placeholder={t('mcp.filter')} value={filter.text} onChange={(e) => setFilter({ text: e.target.value })} />
      <label className="check">
        <input type="checkbox" checked={filter.errorsOnly} onChange={(e) => setFilter({ errorsOnly: e.target.checked })} />
        <span>{t('mcp.errorsOnly')}</span>
      </label>
      <span className="muted small" role="status">
        {t('mcp.count', { shown: formatNumber(shown.length, lang), total: formatNumber(all.length, lang) })}
      </span>
    </div>
  );

  return (
    <div className="mcp-grid">
      <Panel title={t('mcp.title')} actions={actions} className="mcp-panel" bodyClassName="mcp-body">
        {calls.error && !calls.data ? <ErrorNote error={toErrorPayload(calls.error)} compact /> : null}
        {all.length === 0 && !calls.isPending ? <p className="muted pad">{t('mcp.empty', { endpoint: urls.mcpEndpoint() })}</p> : null}
        <div className="ctable" role="table" aria-label={t('mcp.table')} aria-rowcount={rows.length + 1}>
          <div className="ctable-head" role="rowgroup">
            <div className="ctable-row" role="row" aria-rowindex={1}>
              {header?.headers.map((h) => (
                <div key={h.id} role="columnheader" className={`ctable-cell col-${h.id}`}>
                  <table.FlexRender header={h} />
                </div>
              ))}
            </div>
          </div>
          <div className="ctable-body" ref={scrollRef} role="rowgroup" tabIndex={0}>
            <div style={{ height: virtualizer.getTotalSize(), position: 'relative' }}>
              {virtualizer.getVirtualItems().map((item) => {
                const row = rows[item.index];
                if (!row) return null;
                return (
                  <div
                    key={row.id}
                    role="row"
                    aria-rowindex={item.index + 2}
                    aria-selected={row.original.call_id === inspected}
                    className={`ctable-row selectable${row.original.ok ? '' : ' failed'}${row.original.call_id === inspected ? ' selected' : ''}`}
                    style={{ transform: `translateY(${item.start}px)`, height: ROW_HEIGHT }}
                    onClick={() => setInspected(row.original.call_id)}
                  >
                    {row.getAllCells().map((cell) => (
                      <div key={cell.id} role="cell" className={`ctable-cell mono col-${cell.column.id}`}>
                        <table.FlexRender cell={cell} />
                      </div>
                    ))}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
        <p className="muted small mcp-planned">{t('mcp.selectHint')}</p>
      </Panel>
      {limits.data ? <InspectorPanel calls={all} budgets={limits.data.budgets} /> : <Panel title={t('console.inspector')}>{limits.error ? <ErrorNote error={toErrorPayload(limits.error)} compact /> : null}</Panel>}
      <ColdStartPanel />
      <ClientsPanel calls={all} />
      <ErrorsPanel calls={all} />
      <LimitsPanel />
      {limits.data ? <BudgetChartPanel calls={all} budgets={limits.data.budgets} /> : <Panel title={t('console.byteBudget')}>{null}</Panel>}
      <TranscriptPanel />
    </div>
  );
}
