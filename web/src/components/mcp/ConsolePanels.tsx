/**
 * MCP Console regions of `panel_agent_mcp_v1.png` (task_0009): Tool call
 * inspector, Cold start receipt, Connected clients, Errors & recovery,
 * Security & limits, Byte budget per response and Transcript export. Every
 * number comes from the server: the traffic recorder's sizes, a live cold MCP
 * session, the settings and the assistant's conversation.
 */

import {
  CircleCheck,
  CircleX,
  Download,
  Folder,
  Globe,
  HardDrive,
  Layers,
  Lock,
  RefreshCw,
  ShieldCheck,
  SquareTerminal,
  TriangleAlert,
} from 'lucide-react';
import { useEffect, useId, useMemo, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload, urls } from '../../api/client';
import { useColdStart, useConversation, useMcpCall, useMcpClients, useMcpLimits, useMeasureColdStart, useStatus } from '../../api/queries';
import type { McpBudgets, McpCallRecord, McpLimits } from '../../api/types';
import { budgetAxis, budgetFor, CLI_EQUIVALENT, errorRows, lastCallBySession, prettyMcpJson } from '../../lib/assistant';
import { byteUnit, formatBytes, formatDateTimeUtc, formatNumber, formatTimeUtc } from '../../lib/format';
import { useSession } from '../../state/session';
import { useStudio } from '../../state/studio';
import { CHART, EChart, axisStyle, categoryAxisStyle, type ChartOption } from '../charts/EChart';
import { Button, Chip, ErrorNote, Panel } from '../ui';

const CHART_CALLS = 40;
const INSPECTOR_CHOICES = 100;

function overBudget(call: McpCallRecord, budgets: McpBudgets): boolean {
  const budget = budgetFor(call, budgets);
  return budget !== null && call.response_bytes > budget;
}

function callLabel(call: McpCallRecord): string {
  return call.tool ? `${call.tool}` : call.method;
}

function ByteMeter({ bytes, budget, label }: { bytes: number; budget: number; label: string }) {
  const percent = Math.min(100, (100 * bytes) / Math.max(1, budget));
  return (
    <span className={`byte-meter${bytes > budget ? ' over' : ''}`} role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={budget} aria-valuenow={bytes}>
      <span className="byte-meter-fill" style={{ width: `${percent}%` }} />
    </span>
  );
}

function CodeBlock({ title, text, truncated }: { title: string; text: string; truncated: boolean }) {
  const { t } = useTranslation();
  const lines = prettyMcpJson(text).split('\n');
  return (
    <div className="code-panel">
      <span className="field-label">{title}</span>
      <pre className="json-lines" tabIndex={0} aria-label={title}>
        {lines.map((line, i) => (
          <span key={i} className="json-line">
            <span className="json-no" aria-hidden="true">
              {i + 1}
            </span>
            {line}
            {'\n'}
          </span>
        ))}
      </pre>
      {truncated ? <p className="small c-amber">{t('console.truncated')}</p> : null}
    </div>
  );
}

export function InspectorPanel({ calls, budgets }: { calls: readonly McpCallRecord[]; budgets: McpBudgets }) {
  const { t, i18n } = useTranslation();
  const selected = useSession((s) => s.inspectCallId);
  const setSelected = useSession((s) => s.setInspectCallId);
  const selectId = useId();
  const choices = useMemo(() => calls.slice(0, INSPECTOR_CHOICES), [calls]);
  const fallback = calls.find((c) => c.method === 'tools/call') ?? calls[0] ?? null;
  const callId = selected ?? fallback?.call_id ?? null;
  const detail = useMcpCall(callId);
  const record = detail.data?.call ?? calls.find((c) => c.call_id === callId) ?? null;
  const exchange = detail.data?.exchange ?? null;
  const budget = record ? budgetFor(record, budgets) : budgets.result;
  const options = record && !choices.some((c) => c.call_id === record.call_id) ? [record, ...choices] : choices;

  const actions = (
    <>
      <label htmlFor={selectId} className="visually-hidden">
        {t('console.inspectorSelect')}
      </label>
      <select id={selectId} className="input inspector-select" value={callId ?? ''} onChange={(e) => setSelected(e.target.value || null)}>
        {options.length === 0 ? <option value="">{t('console.noCalls')}</option> : null}
        {options.map((c) => (
          <option key={c.call_id} value={c.call_id}>
            {`${formatTimeUtc(c.ts)} · ${callLabel(c)} · ${c.client ?? '—'}${c.ok ? '' : ` · ${c.error_code ?? ''}`}`}
          </option>
        ))}
      </select>
    </>
  );

  return (
    <Panel title={t('console.inspector')} actions={actions} className="inspector-panel" bodyClassName="inspector-body">
      {!record ? (
        <p className="muted">{t('console.inspectorEmpty')}</p>
      ) : (
        <>
          <div className="inspector-head">
            {record.ok ? <CircleCheck size={16} className="c-green" aria-hidden="true" /> : <CircleX size={16} className="c-magenta" aria-hidden="true" />}
            <strong className="mono">{callLabel(record)}</strong>
            <span className="muted small">{record.method}</span>
            <span className="mono dim small">{record.client ?? '—'} · {record.transport}</span>
            {!record.ok ? <code className="error-code">{record.error_code}</code> : null}
          </div>
          {detail.error ? <ErrorNote error={toErrorPayload(detail.error)} compact /> : null}
          {exchange ? (
            <div className="code-pair">
              <CodeBlock title={t('console.requestJson')} text={exchange.request} truncated={exchange.request_truncated === true} />
              <CodeBlock title={t('console.responseJson')} text={exchange.response} truncated={exchange.response_truncated === true} />
            </div>
          ) : detail.isPending ? null : (
            <p className="muted small">{t('console.bodiesGone')}</p>
          )}
          {exchange ? <p className="small muted">{t('console.decoded')}</p> : null}
          <div className="inspector-foot">
            {budget === null ? (
              <span>{t('console.bytesNoBudget', { bytes: formatNumber(record.response_bytes, i18n.language, 0) })}</span>
            ) : (
              <>
                <span>
                  {t('console.bytesOfBudget', {
                    bytes: formatNumber(record.response_bytes, i18n.language, 0),
                    budget: formatNumber(budget, i18n.language, 0),
                  })}
                </span>
                <ByteMeter bytes={record.response_bytes} budget={budget} label={t('console.responseBytes')} />
              </>
            )}
            <Chip tone={record.ok ? 'green' : 'magenta'}>{t('console.latency', { value: formatNumber(record.latency_ms, i18n.language, 1) })}</Chip>
            <span className="small muted">{t('console.requestBytes', { bytes: formatBytes(record.request_bytes, i18n.language) })}</span>
          </div>
          {record.tool && CLI_EQUIVALENT[record.tool] ? (
            <p className="cli-line small">
              <SquareTerminal size={14} aria-hidden="true" /> {t('console.sameOperation')} <code>{CLI_EQUIVALENT[record.tool]}</code>
            </p>
          ) : null}
        </>
      )}
    </Panel>
  );
}

export function ColdStartPanel() {
  const { t, i18n } = useTranslation();
  const receipt = useColdStart();
  const measure = useMeasureColdStart();
  const asked = useRef(false);

  // The first visit measures once; later visits show the last receipt until "Measure again".
  useEffect(() => {
    if (receipt.data === null && !asked.current) {
      asked.current = true;
      measure.mutate();
    }
  }, [receipt.data, measure]);

  const r = receipt.data ?? null;
  const actions = (
    <Button
      variant="ghost"
      className="btn-xs"
      icon={<RefreshCw size={12} aria-hidden="true" />}
      disabledReason={measure.isPending ? t('console.measuring') : null}
      onClick={() => measure.mutate()}
    >
      {t('console.measureAgain')}
    </Button>
  );
  return (
    <Panel title={t('console.coldStart')} actions={actions} className="cold-panel">
      {measure.error ? <ErrorNote error={toErrorPayload(measure.error)} compact /> : null}
      {!r ? (
        <p className="muted small">{t('console.measuring')}</p>
      ) : (
        <div className="cold-grid">
          <table className="dtable cold-table">
            <caption className="visually-hidden">{t('console.coldStart')}</caption>
            <thead>
              <tr>
                <th scope="col">{t('console.step')}</th>
                <th scope="col" className="num">
                  {t('console.size')}
                </th>
                <th scope="col">{t('console.budget')}</th>
              </tr>
            </thead>
            <tbody>
              {r.steps.map((step) => (
                <tr key={`${step.method}-${step.tool ?? ''}`}>
                  <th scope="row">
                    <span className="icon-text">
                      {step.within_budget ? <CircleCheck size={14} className="c-green" aria-hidden="true" /> : <TriangleAlert size={14} className="c-amber" aria-hidden="true" />}
                      <span className="mono">{step.tool ?? step.method}</span>
                    </span>
                  </th>
                  <td className="num mono">{formatBytes(step.response_bytes, i18n.language)}</td>
                  <td>
                    <span className="budget-cell">
                      <ByteMeter bytes={step.response_bytes} budget={step.budget_bytes} label={`${step.tool ?? step.method} ${t('console.budget')}`} />
                      <span className="small muted">{t('console.budgetValue', { budget: formatBytes(step.budget_bytes, i18n.language) })}</span>
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="cold-side">
            <ul className="chip-row" aria-label={t('console.coldTools')}>
              {r.tools.map((tool) => (
                <li key={tool}>
                  <Chip icon={<Layers size={12} aria-hidden="true" />}>{tool}</Chip>
                </li>
              ))}
            </ul>
            <ul className="chip-row" aria-label={t('console.resources')}>
              {r.resource_templates.map((uri) => (
                <li key={uri}>
                  <Chip tone="cyan">{uri}</Chip>
                </li>
              ))}
            </ul>
            <p className="small muted">
              {t('console.coldFooter', {
                protocol: r.protocol_version ?? '—',
                server: r.server,
                client: r.client,
                time: formatDateTimeUtc(r.measured_at),
              })}
            </p>
          </div>
        </div>
      )}
    </Panel>
  );
}

type AccessKey = `console.access.${'token' | 'loopback' | 'stdio' | 'inProcess'}`;

function access(transport: McpCallRecord['transport'], limits: McpLimits | undefined): AccessKey {
  if (transport === 'http') return limits?.token_required ? 'console.access.token' : 'console.access.loopback';
  if (transport === 'stdio') return 'console.access.stdio';
  return 'console.access.inProcess';
}

export function ClientsPanel({ calls }: { calls: readonly McpCallRecord[] }) {
  const { t, i18n } = useTranslation();
  const clients = useMcpClients();
  const limits = useMcpLimits();
  const last = useMemo(() => lastCallBySession(calls), [calls]);
  const list = clients.data ?? [];
  return (
    <Panel title={t('console.clients')} className="clients-panel">
      {list.length === 0 ? (
        <p className="muted small">{t('console.noClients', { endpoint: urls.mcpEndpoint() })}</p>
      ) : (
        <table className="dtable">
          <caption className="visually-hidden">{t('console.clients')}</caption>
          <thead>
            <tr>
              <th scope="col">{t('console.client')}</th>
              <th scope="col">{t('console.transport')}</th>
              <th scope="col">{t('console.accessTitle')}</th>
              <th scope="col">{t('console.session')}</th>
              <th scope="col">{t('console.lastCall')}</th>
              <th scope="col" className="num">
                {t('console.calls')}
              </th>
              <th scope="col">{t('console.lastSeen')}</th>
            </tr>
          </thead>
          <tbody>
            {list.map((c) => {
              const lastCall = last.get(c.session_id);
              return (
                <tr key={c.session_id}>
                  <td>
                    <span className="dot dot-green" aria-hidden="true" /> {c.client ?? '—'}
                  </td>
                  <td className="mono">{c.transport}</td>
                  <td>{t(access(c.transport, limits.data))}</td>
                  <td className="mono ellipsis" title={c.session_id}>
                    {c.session_id.slice(0, 18)}
                  </td>
                  <td className="mono">{lastCall ? callLabel(lastCall) : '—'}</td>
                  <td className="num mono">{formatNumber(c.calls, i18n.language, 0)}</td>
                  <td className="mono">{formatTimeUtc(c.last_seen)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

export function ErrorsPanel({ calls }: { calls: readonly McpCallRecord[] }) {
  const { t, i18n } = useTranslation();
  const rows = useMemo(() => errorRows(calls), [calls]);
  return (
    <Panel title={t('console.errors')} className="errors-panel">
      {rows.length === 0 ? (
        <p className="muted small">{t('console.noErrors')}</p>
      ) : (
        <table className="dtable errors-table">
          <caption className="visually-hidden">{t('console.errors')}</caption>
          <thead>
            <tr>
              <th scope="col">{t('console.code')}</th>
              <th scope="col">{t('console.condition')}</th>
              <th scope="col">{t('console.recovery')}</th>
              <th scope="col">{t('console.toolClient')}</th>
              <th scope="col" className="num">
                {t('console.calls')}
              </th>
              <th scope="col">{t('console.last')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={`${row.code}-${row.message}`}>
                <td>
                  <span className="icon-text">
                    <TriangleAlert size={14} className="c-magenta" aria-hidden="true" />
                    <code className="error-code">{row.code}</code>
                  </span>
                </td>
                <td>{row.message || '—'}</td>
                <td>{row.recovery || '—'}</td>
                <td className="mono small">
                  {row.tool} · {row.client}
                </td>
                <td className="num mono">{formatNumber(row.count, i18n.language, 0)}</td>
                <td className="mono">{formatTimeUtc(row.lastTs)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

export function LimitsPanel() {
  const { t, i18n } = useTranslation();
  const limits = useMcpLimits();
  // The queue changes with every job: take it from the live status (kept current by status.changed events).
  const liveQueue = useStatus().data?.queue;
  const l = limits.data;
  if (!l) return <Panel title={t('console.limits')}>{limits.error ? <ErrorNote error={toErrorPayload(limits.error)} compact /> : <p className="muted small">…</p>}</Panel>;
  const rows: [React.ReactNode, string, string][] = [
    [<Globe key="g" size={14} aria-hidden="true" />, t('console.allowedHosts'), l.allowed_hosts.join(', ') || '—'],
    [<Folder key="d" size={14} aria-hidden="true" />, t('console.dataRoot'), l.data_root],
    [<Folder key="r" size={14} aria-hidden="true" />, t('console.runsDir'), l.runs_dir],
    [<HardDrive key="m" size={14} aria-hidden="true" />, t('console.maxDownload'), formatBytes(l.max_download_bytes, i18n.language)],
    [<Layers key="q" size={14} aria-hidden="true" />, t('console.queue'), t('console.queueValue', { ...(liveQueue ?? l.queue) })],
    [
      <Lock key="b" size={14} aria-hidden="true" />,
      t('console.bound'),
      `${l.bind} (${l.token_required ? t('console.bearer') : t('console.noToken')})${l.offline ? ` · ${t('console.offline')}` : ''}`,
    ],
    [
      <ShieldCheck key="s" size={14} aria-hidden="true" />,
      t('console.budgets'),
      t('console.budgetsValue', {
        init: formatBytes(l.budgets.initialize, i18n.language),
        list: formatBytes(l.budgets.tools_list, i18n.language),
        overview: formatBytes(l.budgets.overview, i18n.language),
        result: formatBytes(l.budgets.result, i18n.language),
        png: formatBytes(l.budgets.overlay_png, i18n.language),
      }),
    ],
  ];
  return (
    <Panel title={t('console.limits')} className="limits-panel">
      <table className="dtable kv-table">
        <caption className="visually-hidden">{t('console.limits')}</caption>
        <tbody>
          {rows.map(([icon, name, value]) => (
            <tr key={name}>
              <th scope="row">
                {icon} {name}
              </th>
              <td className="mono ellipsis" title={value}>
                {value}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

export function BudgetChartPanel({ calls, budgets }: { calls: readonly McpCallRecord[]; budgets: McpBudgets }) {
  const { t, i18n } = useTranslation();
  const recent = useMemo(() => calls.slice(0, CHART_CALLS).reverse(), [calls]);
  const option = useMemo<ChartOption>(() => {
    const kib = (b: number) => Math.round((b / 1024) * 100) / 100;
    return {
      grid: { left: 44, right: 12, top: 16, bottom: 30 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: recent.map((_, i) => String(i + 1)), name: t('console.lastCalls', { count: recent.length }), nameLocation: 'middle', nameGap: 20, ...categoryAxisStyle() },
      yAxis: { type: 'value', name: byteUnit(i18n.language, 1), ...budgetAxis(Math.max(0, ...recent.map((c) => kib(c.response_bytes)))), ...axisStyle(i18n.language) },
      series: [
        {
          type: 'bar',
          name: t('console.responseBytes'),
          data: recent.map((c) => ({
            value: kib(c.response_bytes),
            itemStyle: { color: overBudget(c, budgets) ? CHART.magenta : !c.ok ? CHART.amber : budgetFor(c, budgets) === null ? CHART.text : CHART.cyan },
          })),
          markLine: {
            symbol: 'none',
            label: { formatter: t('console.budgetLine', { budget: formatBytes(budgets.result, i18n.language) }), color: CHART.amber, position: 'insideStartTop' },
            lineStyle: { color: CHART.amber, type: 'dashed' },
            data: [{ yAxis: kib(budgets.result) }],
          },
        },
      ],
    };
  }, [recent, budgets, t, i18n.language]);
  return (
    <Panel title={t('console.byteBudget')} className="budget-panel">
      {recent.length === 0 ? <p className="muted small">{t('console.noCalls')}</p> : <EChart option={option} label={t('console.byteBudgetLabel', { count: recent.length })} className="budget-chart" />}
    </Panel>
  );
}

export function TranscriptPanel() {
  const { t } = useTranslation();
  const conversationId = useStudio((s) => s.conversationId);
  const conversation = useConversation(conversationId);
  const data = conversation.data;
  const ready = data && data.turns.length > 0;
  const reason = !conversationId || !ready ? t('console.noTranscript') : null;
  return (
    <Panel title={t('console.transcript')} className="transcript-panel" bodyClassName="transcript-body">
      {ready ? (
        <p className="small muted">
          {t('console.transcriptInfo', { id: data.conversation_id, turns: data.turns.length, model: data.model })}
        </p>
      ) : (
        <p className="small muted">{reason}</p>
      )}
      {ready ? (
        <>
          <a className="btn btn-default transcript-btn" href={urls.transcript(data.conversation_id, 'md')} download>
            <Download size={16} aria-hidden="true" />
            <span>{t('console.markdown')}</span>
          </a>
          <a className="btn btn-default transcript-btn" href={urls.transcript(data.conversation_id, 'json')} download>
            <Download size={16} aria-hidden="true" />
            <span>{t('console.jsonReceipt')}</span>
          </a>
        </>
      ) : (
        <>
          <Button className="transcript-btn" icon={<Download size={16} aria-hidden="true" />} disabledReason={reason}>
            {t('console.markdown')}
          </Button>
          <Button className="transcript-btn" icon={<Download size={16} aria-hidden="true" />} disabledReason={reason}>
            {t('console.jsonReceipt')}
          </Button>
        </>
      )}
    </Panel>
  );
}

