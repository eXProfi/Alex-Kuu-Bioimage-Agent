/**
 * S7 Assistant mini panel (recent MCP calls from any client, without byte
 * sizes, or "Connect an MCP client" help) and S8 exports list and recent
 * activity log.
 */

import { CircleCheck, CircleX, Download, Plug } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { urls } from '../../api/client';
import { useMcpCalls, useMcpClients, useStatus } from '../../api/queries';
import type { McpCallRecord, RunManifest } from '../../api/types';
import { REASON_KEY, downloadManifest, exportRows } from '../../lib/artifacts';
import { formatBytes, formatTimeUtc, shortRunId } from '../../lib/format';
import { claudeMcpAddCommand } from '../../lib/mcpCommand';
import { useNavigation } from '../../state/actions';
import { useStudio } from '../../state/studio';
import { useSession } from '../../state/session';
import { ActivityText } from '../ActivityText';
import { ArtifactLabel } from '../ImageHeader';
import { CopyButton, Panel } from '../ui';

const RECENT_CALLS = 14;

function callName(call: McpCallRecord): string {
  return call.tool ?? call.method;
}

function ConnectHelp() {
  const { t } = useTranslation();
  const endpoint = urls.mcpEndpoint();
  const argv = useStatus().data?.mcp_stdio_command;
  const command = argv ? claudeMcpAddCommand(argv) : null;
  return (
    <div className="connect-help">
      <h3 className="sub-title">
        <Plug size={14} aria-hidden="true" /> {t('assistant.connectTitle')}
      </h3>
      <p className="muted">{t('assistant.connectText')}</p>
      <div className="cmd-row">
        <span className="field-label">{t('assistant.stdio')}</span>
        {command ? (
          <>
            <code className="cmd mono">{command}</code>
            <CopyButton text={command} label={`${t('common.copy')} ${t('assistant.stdio')}`} />
          </>
        ) : (
          <span className="muted">{t('common.loading')}</span>
        )}
      </div>
      <div className="cmd-row">
        <span className="field-label">{t('assistant.http')}</span>
        <code className="cmd mono">{endpoint}</code>
        <CopyButton text={endpoint} label={`${t('common.copy')} ${endpoint}`} />
      </div>
    </div>
  );
}

export function AssistantMini() {
  const { t } = useTranslation();
  const calls = useMcpCalls();
  const clients = useMcpClients();
  const status = useStatus();
  const nav = useNavigation();
  const count = status.data?.mcp_clients ?? clients.data?.length ?? 0;
  const recent = (calls.data ?? []).slice(0, RECENT_CALLS);

  const actions = (
    <span className="small">
      <span className={`dot ${count > 0 ? 'dot-green' : 'dot-dim'}`} aria-hidden="true" /> {count > 0 ? t('assistant.clients', { count }) : t('assistant.noClients')}
    </span>
  );

  return (
    <Panel title={t('assistant.title')} actions={actions} className="assistant-panel" scrollable>
      {recent.length === 0 ? (
        <ConnectHelp />
      ) : (
        <>
          <span className="field-label">{t('assistant.recent')}</span>
          <ol className="call-list">
            {recent.map((call) => (
              <li key={call.call_id} className={`call-row${call.ok ? '' : ' failed'}`}>
                <span className="mono dim">{formatTimeUtc(call.ts)}</span>
                {call.ok ? <CircleCheck size={14} className="c-green" aria-hidden="true" /> : <CircleX size={14} className="c-magenta" aria-hidden="true" />}
                <span className="call-chip mono">{callName(call)}</span>
                <span className="mono dim call-client" title={call.client ?? ''}>
                  {call.client ?? '—'}
                </span>
                <span className="visually-hidden">
                  {call.ok ? t('assistant.callOk', { tool: callName(call) }) : t('assistant.callFailed', { tool: callName(call), code: call.error_code ?? '' })}
                </span>
                {!call.ok && call.error_code ? <code className="error-code">{call.error_code}</code> : null}
                {call.run_id ? (
                  <button type="button" className="link-btn mono" onClick={() => void nav.openRun(call.run_id as string)} aria-label={t('assistant.openRun', { run: call.run_id })}>
                    {shortRunId(call.run_id)}
                  </button>
                ) : null}
              </li>
            ))}
          </ol>
        </>
      )}
      <button type="button" className="link-btn small" onClick={() => useStudio.getState().setTab('assistant')}>
        {t('assistant.askBuiltIn')}
      </button>
    </Panel>
  );
}

export function ExportsPanel({ run }: { run: RunManifest | null }) {
  const { t, i18n } = useTranslation();
  const rows = run ? exportRows(run) : [];
  return (
    <Panel title={t('exports.title')} className="exports-panel" scrollable>
      {!run ? (
        <p className="muted pad">{t('exports.noRun')}</p>
      ) : (
        <table className="dtable">
          <thead>
            <tr>
              <th scope="col">{t('exports.output')}</th>
              <th scope="col">{t('exports.size')}</th>
              <th scope="col">{t('exports.format')}</th>
              <th scope="col">{t('exports.status')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const label = <ArtifactLabel kind={row.kind} name={row.name} />;
              const reason = t(REASON_KEY[row.reason ?? 'missing']);
              return (
                <tr key={row.name} className={row.available ? '' : 'unavailable'}>
                  <td>
                    {row.available && row.source === 'file' ? (
                      <a className="link-btn" href={urls.artifact(run.run_id, row.name)} download={`${run.run_id}_${row.name}`} title={t('exports.download', { name: row.name })}>
                        <Download size={14} aria-hidden="true" /> {label}
                      </a>
                    ) : row.available ? (
                      <button type="button" className="link-btn" onClick={() => downloadManifest(run)} title={t('exports.download', { name: row.name })}>
                        <Download size={14} aria-hidden="true" /> {label}
                      </button>
                    ) : (
                      <span className="dim">
                        <Download size={14} aria-hidden="true" /> {label}
                      </span>
                    )}
                  </td>
                  <td className="mono">{formatBytes(row.bytes, i18n.language)}</td>
                  <td className="mono">{row.format}</td>
                  <td>
                    {row.available ? (
                      <span>
                        <span className="dot dot-green" aria-hidden="true" /> {t('artifacts.ready')}
                      </span>
                    ) : (
                      <span className="dim" title={reason}>
                        <span className="dot dot-dim" aria-hidden="true" /> {t('artifacts.unavailable')} · {reason}
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

export function ActivityPanel() {
  const { t } = useTranslation();
  const activity = useSession((s) => s.activity);
  const nav = useNavigation();
  return (
    <Panel title={t('activity.title')} className="activity-panel" scrollable>
      {activity.length === 0 ? (
        <p className="muted pad">{t('activity.empty')}</p>
      ) : (
        <table className="dtable">
          <thead>
            <tr>
              <th scope="col" className="col-time">
                {t('activity.time')}
              </th>
              <th scope="col">{t('activity.event')}</th>
            </tr>
          </thead>
          <tbody>
            {activity.map((a) => (
              <tr key={a.id}>
                <td className="mono">
                  <span className={`dot ${a.kind.endsWith('failed') ? 'dot-magenta' : a.kind === 'job.cancelled' ? 'dot-dim' : 'dot-green'}`} aria-hidden="true" /> {formatTimeUtc(a.ts)}
                </td>
                <td>
                  {a.runId ? (
                    <button type="button" className="link-btn left" onClick={() => void nav.openRun(a.runId as string)}>
                      <ActivityText entry={a} />
                    </button>
                  ) : (
                    <ActivityText entry={a} />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}
