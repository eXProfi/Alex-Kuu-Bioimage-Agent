/**
 * Assistant tab (S10 Conversation region, navigation v2): questions to the
 * built-in agent, its tool-call cards with byte sizes, the answer with
 * ungrounded numbers marked and citation chips (run, CSV filter, manifest),
 * and the conversation input. The agent calls the product MCP tools through an
 * in-process MCP session, so every card is also a row of the MCP Console call
 * log; "Inspect" opens it in the Tool call inspector.
 *
 * Without a configured provider the input is disabled with the configuration
 * hint; the MCP Console panels keep working.
 */

import {
  Bot,
  ChevronDown,
  ChevronUp,
  CircleCheck,
  CircleX,
  FileJson,
  Fingerprint,
  GitBranch,
  LoaderCircle,
  Plus,
  Search,
  SendHorizontal,
  ShieldCheck,
  Table2,
  User,
} from 'lucide-react';
import { type FormEvent, useEffect, useId, useRef, useState } from 'react';
import { useAssistantDraft } from '../../state/assistantDraft';
import { useTranslation } from 'react-i18next';
import { ApiError, toErrorPayload, urls } from '../../api/client';
import { useAsk, useAssistantStatus, useConversation } from '../../api/queries';
import type { AssistantTurn, Citation, Conversation, ErrorPayload, ToolCallCard } from '../../api/types';
import { answerSegments, cardSummary, checkKind, childRun, type NumberMark, prettyJson } from '../../lib/assistant';
import { formatBytes, formatNumber, formatTimeUtc, shortRunId } from '../../lib/format';
import { useNavigation } from '../../state/actions';
import { useApplyMeasurementsFilter } from '../../state/measurementsLink';
import { useSession } from '../../state/session';
import { useStudio } from '../../state/studio';
import { Button, Chip, ErrorNote, IconButton, Panel, Tooltip } from '../ui';

function StateIcon({ state }: { state: ToolCallCard['state'] }) {
  if (state === 'running') return <LoaderCircle size={15} className="spin c-cyan" aria-hidden="true" />;
  if (state === 'ok') return <CircleCheck size={15} className="c-green" aria-hidden="true" />;
  return <CircleX size={15} className="c-magenta" aria-hidden="true" />;
}

function ToolCard({ card }: { card: ToolCallCard }) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const bodyId = useId();
  const summary = cardSummary(card);
  const inspect = () => {
    if (!card.call_id) return;
    useSession.getState().setInspectCallId(card.call_id);
    useStudio.getState().setTab('mcp');
  };
  return (
    <li className={`tool-card tool-${card.state}`}>
      <button type="button" className="tool-card-head" aria-expanded={open} aria-controls={bodyId} onClick={() => setOpen(!open)}>
        <StateIcon state={card.state} />
        <span className="tool-card-name">
          <span className="mono">{card.index}.</span> <strong>{card.tool}</strong>
        </span>
        <span className="tool-card-summary">{summary ? t(summary.key, summary.params) : card.state === 'running' ? t('assistant.running') : ''}</span>
        <span className="tool-card-bytes mono">{card.state === 'running' ? '' : formatBytes(card.response_bytes, i18n.language)}</span>
        {open ? <ChevronUp size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />}
        <span className="visually-hidden">{t(`assistant.cardState.${card.state}`)}</span>
      </button>
      {open ? (
        <div id={bodyId} className="tool-card-body">
          <div className="tool-card-meta small muted">
            {t('assistant.cardMeta', {
              request: formatBytes(card.request_bytes, i18n.language),
              response: formatBytes(card.response_bytes, i18n.language),
              latency: formatNumber(card.latency_ms, i18n.language, 1),
            })}
            {card.call_id ? (
              <Button variant="ghost" className="btn-xs" icon={<Search size={12} aria-hidden="true" />} onClick={inspect}>
                {t('assistant.inspect')}
              </Button>
            ) : null}
          </div>
          <span className="field-label">{t('assistant.arguments')}</span>
          <pre className="json-block">{prettyJson(JSON.stringify(card.arguments))}</pre>
          {card.result !== undefined && card.result !== null ? (
            <>
              <span className="field-label">{t('assistant.result')}</span>
              <pre className="json-block json-result">{typeof card.result === 'string' ? card.result : JSON.stringify(card.result, null, 2)}</pre>
            </>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

function CitationChips({ turn, onError }: { turn: AssistantTurn; onError: (error: ErrorPayload | null) => void }) {
  const { t } = useTranslation();
  const nav = useNavigation();
  const applyFilter = useApplyMeasurementsFilter();
  const chip = (c: Citation) => {
    const missing = c.in_text ? '' : ` — ${t('assistant.notInText')}`;
    // The tooltip is not part of the accessible name: say "not named in the answer" in the chip itself.
    const missingLabel = c.in_text ? null : <span className="visually-hidden"> ({t('assistant.notInText')})</span>;
    if (c.kind === 'run') {
      return (
        <Tooltip key={`${c.kind}-${c.run_id}`} text={`${t('assistant.citeRunHint', { run: c.run_id })}${missing}`}>
          <button type="button" className={`cite-chip${c.in_text ? '' : ' uncited'}`} onClick={() => void nav.openRun(c.run_id).then(onError)}>
            <Fingerprint size={13} aria-hidden="true" />
            <span>{t('assistant.citeRun')}</span>
            <span className="mono dim">{shortRunId(c.run_id)}</span>
            {missingLabel}
          </button>
        </Tooltip>
      );
    }
    if (c.kind === 'filter') {
      const unmeasured = c.measured ? '' : ` — ${t('assistant.notMeasured')}`;
      return (
        <Tooltip
          key={`${c.kind}-${c.run_id}-${c.filter ?? ''}`}
          text={`${t('assistant.citeFilterHint', { filter: c.filter ?? '' })}${missing}${unmeasured}`}
        >
          <button
            type="button"
            className={`cite-chip${c.in_text ? '' : ' uncited'}${c.measured ? '' : ' unmeasured'}`}
            onClick={() => void applyFilter(c.run_id, c.filter ?? '').then(onError)}
          >
            <Table2 size={13} aria-hidden="true" />
            <span>{t('assistant.citeFilter')}</span>
            <span className="mono dim">{c.filter}</span>
            {missingLabel}
            {c.measured ? null : <span className="visually-hidden">{t('assistant.notMeasured')}</span>}
          </button>
        </Tooltip>
      );
    }
    return (
      <Tooltip key={`${c.kind}-${c.run_id}`} text={`${c.uri}${missing}`}>
        <a className={`cite-chip${c.in_text ? '' : ' uncited'}`} href={urls.artifact(c.run_id, 'manifest.json')} target="_blank" rel="noreferrer">
          <FileJson size={13} aria-hidden="true" />
          <span>{t('assistant.citeManifest')}</span>
          {missingLabel}
        </a>
      </Tooltip>
    );
  };
  return <div className="cite-row">{turn.citations.map(chip)}</div>;
}

const MARK_CLASS: Record<NumberMark, string> = { ungrounded: 'ungrounded', question: 'from-question', uncited: 'uncited' };
const MARK_LABEL: Record<NumberMark, 'assistant.ungrounded' | 'assistant.fromQuestion' | 'assistant.uncited'> = {
  ungrounded: 'assistant.ungrounded',
  question: 'assistant.fromQuestion',
  uncited: 'assistant.uncited',
};
const MARK_HINT: Record<NumberMark, 'assistant.ungroundedHint' | 'assistant.fromQuestionHint' | 'assistant.uncitedHint'> = {
  ungrounded: 'assistant.ungroundedHint',
  question: 'assistant.fromQuestionHint',
  uncited: 'assistant.uncitedHint',
};

function Answer({ turn }: { turn: AssistantTurn }) {
  const { t } = useTranslation();
  const nav = useNavigation();
  const [error, setError] = useState<ErrorPayload | null>(null);
  const segments = answerSegments(turn.answer ?? '', turn.numbers);
  const ungrounded = turn.numbers.filter((n) => !n.grounded).length;
  const uncited = turn.numbers.some((n) => n.cited === false);
  const overlayRun = turn.citations.find((c) => c.kind === 'run')?.run_id ?? null;
  const child = childRun(turn);
  return (
    <div className="answer">
      <div className="answer-main">
        <p className="answer-text">
          {segments.map((s, i) =>
            s.mark ? (
              <mark key={i} className={MARK_CLASS[s.mark]} title={t(MARK_HINT[s.mark])}>
                {s.text}
                <span className="visually-hidden"> ({t(MARK_LABEL[s.mark])})</span>
              </mark>
            ) : (
              <span key={i}>{s.text}</span>
            ),
          )}
        </p>
        {uncited ? (
          <p className="small c-amber" role="note">
            {t('assistant.uncitedNote')}
          </p>
        ) : null}
        {ungrounded > 0 ? (
          <p className="small c-amber" role="note">
            {t('assistant.ungroundedCount', { count: ungrounded })}
          </p>
        ) : null}
        {child ? (
          <button type="button" className="cite-chip child-chip" onClick={() => void nav.openRun(child.runId).then(setError)}>
            <GitBranch size={13} aria-hidden="true" />
            <span className="mono">{child.runId}</span>
            <span>{t('assistant.child')}</span>
          </button>
        ) : null}
        <CitationChips turn={turn} onError={setError} />
        {error ? <ErrorNote error={error} compact /> : null}
      </div>
      {overlayRun ? <img className="answer-overlay" src={urls.artifact(overlayRun, 'overlay.png')} alt={t('assistant.overlayAlt', { run: overlayRun })} loading="lazy" /> : null}
    </div>
  );
}

const CHECK_TEXT = { unmeasured: 'assistant.selfCheck', sources: 'assistant.selfCheckSources', again: 'assistant.askedAgain' } as const;

function Turn({ turn, conversation }: { turn: AssistantTurn; conversation: Conversation }) {
  const { t } = useTranslation();
  return (
    <>
      <li className="msg msg-user">
        <span className="msg-avatar" aria-hidden="true">
          <User size={16} />
        </span>
        <div className="msg-content">
          <div className="msg-head">
            <strong>{t('assistant.user')}</strong> <span className="mono dim">{formatTimeUtc(turn.asked_at)}</span>
          </div>
          <p className="bubble">{turn.question}</p>
        </div>
      </li>
      <li className="msg msg-agent">
        <span className="msg-avatar agent" aria-hidden="true">
          <Bot size={16} />
        </span>
        <div className="msg-content">
          <div className="msg-head">
            <strong>{t('assistant.agent')}</strong>{' '}
            <span className="mono dim">{turn.answered_at ? formatTimeUtc(turn.answered_at) : formatTimeUtc(turn.asked_at)}</span>
            <span className="dim small">{conversation.model}</span>
          </div>
          {turn.tool_calls.length > 0 ? (
            <ol className="tool-cards" aria-label={t('assistant.toolCalls')}>
              {turn.tool_calls.map((card) => (
                <ToolCard key={card.index} card={card} />
              ))}
            </ol>
          ) : null}
          {turn.state === 'running' ? (
            <p className="muted small working" role="status">
              <LoaderCircle size={14} className="spin" aria-hidden="true" /> {t('assistant.working')}
            </p>
          ) : null}
          {turn.checks.map((check) => (
            <p key={check} className="self-check small" title={check}>
              <ShieldCheck size={14} aria-hidden="true" /> {t(CHECK_TEXT[checkKind(check)])}
            </p>
          ))}
          {turn.state === 'answered' ? <Answer turn={turn} /> : null}
          {turn.state === 'failed' && turn.error ? <ErrorNote error={turn.error} compact /> : null}
        </div>
      </li>
    </>
  );
}

/** The question input; remounted (new `key`) when a suggestion fills it. */
function Composer({ conversation, initial }: { conversation: Conversation | null; initial: string }) {
  const { t } = useTranslation();
  const status = useAssistantStatus();
  const ask = useAsk();
  const ref = useStudio((s) => s.ref);
  const runId = useStudio((s) => s.runId);
  const setConversationId = useStudio((s) => s.setConversationId);
  const [text, setText] = useState(initial);
  const inputId = useId();
  const hintId = useId();
  const running = conversation?.state === 'running' || ask.isPending;

  let reason: string | null = null;
  if (!status.data) reason = t('assistant.statusLoading');
  else if (!status.data.configured) reason = status.data.hint ?? t('assistant.notConfigured');
  else if (!status.data.connected) reason = t('assistant.notConnected');
  else if (running) reason = t('assistant.busy');
  const empty = text.trim() === '';

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (reason || empty) return;
    ask.mutate(
      { conversationId: conversation?.conversation_id ?? null, text: text.trim(), context: ref ? { ref, run_id: runId } : null },
      {
        onSuccess: (c) => {
          setConversationId(c.conversation_id);
          setText('');
        },
      },
    );
  };

  return (
    <form className="composer" onSubmit={submit}>
      <label htmlFor={inputId} className="visually-hidden">
        {t('assistant.inputLabel')}
      </label>
      <textarea
        id={inputId}
        className="input composer-input"
        rows={2}
        placeholder={t('assistant.placeholder')}
        value={text}
        aria-disabled={reason !== null && !running ? true : undefined}
        readOnly={reason !== null && !running}
        aria-describedby={hintId}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            submit();
          }
        }}
      />
      <IconButton
        type="submit"
        label={t('assistant.send')}
        icon={<SendHorizontal size={16} aria-hidden="true" />}
        disabledReason={reason ?? (empty ? t('assistant.emptyQuestion') : null)}
        className="composer-send"
      />
      <p id={hintId} className={`small composer-hint${status.data && !status.data.configured ? ' c-amber' : ' muted'}`}>
        {status.data && !status.data.configured ? (status.data.hint ?? t('assistant.notConfigured')) : t('assistant.inputHint')}
      </p>
      {ask.error ? <ErrorNote error={toErrorPayload(ask.error)} compact /> : null}
    </form>
  );
}

function Suggestions({ onPick }: { onPick: (text: string) => void }) {
  const { t } = useTranslation();
  const ref = useStudio((s) => s.ref);
  if (!ref) return <p className="muted pad">{t('assistant.emptyNoImage')}</p>;
  const question = t('assistant.suggestion', { ref });
  return (
    <div className="pad">
      <p className="muted">{t('assistant.empty')}</p>
      <button type="button" className="link-btn suggestion" onClick={() => onPick(question)}>
        {question}
      </button>
    </div>
  );
}

function SessionPanel({ conversation }: { conversation: Conversation | null }) {
  const { t, i18n } = useTranslation();
  const status = useAssistantStatus();
  const setConversationId = useStudio((s) => s.setConversationId);
  const s = status.data;
  const calls = conversation ? conversation.turns.flatMap((turn) => turn.tool_calls) : [];
  const bytes = calls.reduce((sum, c) => sum + c.response_bytes, 0);
  const cost = !s?.configured
    ? '—'
    : conversation?.cost_usd === null || conversation === null
      ? s.local
        ? t('assistant.costLocal')
        : t('assistant.costUnknown')
      : t('assistant.costValue', { value: formatNumber(conversation.cost_usd, i18n.language, 2) });
  return (
    <Panel
      title={t('assistant.session')}
      actions={
        <Button
          variant="ghost"
          className="btn-xs"
          icon={<Plus size={12} aria-hidden="true" />}
          disabledReason={conversation === null ? t('assistant.noConversation') : conversation.state === 'running' ? t('assistant.busy') : null}
          onClick={() => setConversationId(null)}
        >
          {t('assistant.newConversation')}
        </Button>
      }
    >
      <table className="dtable kv-table">
        <tbody>
          <tr>
            <th scope="row">{t('assistant.provider')}</th>
            <td>{s?.configured ? `${s.provider ?? ''} · ${s.local ? t('assistant.local') : t('assistant.remote')}` : t('assistant.notConfiguredShort')}</td>
          </tr>
          <tr>
            <th scope="row">{t('assistant.model')}</th>
            <td className="mono">{s?.model ?? '—'}</td>
          </tr>
          <tr>
            <th scope="row">{t('assistant.cost')}</th>
            <td>{cost}</td>
          </tr>
          <tr>
            <th scope="row">{t('assistant.tokens')}</th>
            <td className="mono">
              {conversation ? t('assistant.tokensValue', { input: formatNumber(conversation.usage.input_tokens, i18n.language, 0), output: formatNumber(conversation.usage.output_tokens, i18n.language, 0) }) : '—'}
            </td>
          </tr>
          <tr>
            <th scope="row">{t('assistant.mcpClient')}</th>
            <td>
              <span className={`dot ${s?.connected ? 'dot-green' : 'dot-dim'}`} aria-hidden="true" /> <span className="mono">{s?.client ?? '—'}</span>{' '}
              {s?.connected ? t('assistant.inProcess') : t('assistant.disconnected')}
            </td>
          </tr>
          <tr>
            <th scope="row">{t('assistant.tools')}</th>
            <td className="mono small">{s?.tools.length ? s.tools.join(', ') : '—'}</td>
          </tr>
          <tr>
            <th scope="row">{t('assistant.callsBytes')}</th>
            <td className="mono">
              {t('assistant.callsBytesValue', { calls: calls.length, bytes: formatBytes(bytes, i18n.language) })}
            </td>
          </tr>
        </tbody>
      </table>
      <p className="small muted session-note">{t('assistant.citationRule')}</p>
    </Panel>
  );
}

export function AssistantTab() {
  const { t } = useTranslation();
  const conversationId = useStudio((s) => s.conversationId);
  const setConversationId = useStudio((s) => s.setConversationId);
  const conversation = useConversation(conversationId);
  const listRef = useRef<HTMLOListElement>(null);
  const [draftKey, setDraftKey] = useState(0);
  // A question asked from Home's "Need help?" panel fills the composer once.
  const [suggested, setSuggested] = useState<string | null>(() => useAssistantDraft.getState().draft);
  useEffect(() => useAssistantDraft.getState().setDraft(null), []);
  const data = conversation.data ?? null;

  // A conversation the server no longer has (restart) is dropped.
  useEffect(() => {
    if (conversation.error instanceof ApiError && conversation.error.code === 'INVALID_ARGUMENT') setConversationId(null);
  }, [conversation.error, setConversationId]);

  const turns = data?.turns.length ?? 0;
  const cards = data?.turns.reduce((n, turn) => n + turn.tool_calls.length, 0) ?? 0;
  useEffect(() => {
    listRef.current?.lastElementChild?.scrollIntoView({ block: 'end' });
  }, [turns, cards, data?.state]);

  return (
    <div className="assistant-grid">
      <Panel title={t('assistant.conversation')} className="conversation-panel" bodyClassName="conversation-body">
        <div className="conversation-scroll" tabIndex={0} role="group" aria-label={t('assistant.messages')}>
          {data && data.turns.length > 0 ? (
            <ol className="msg-list" ref={listRef} aria-live="polite">
              {data.turns.map((turn) => (
                <Turn key={turn.turn_id} turn={turn} conversation={data} />
              ))}
            </ol>
          ) : (
            <Suggestions
              onPick={(text) => {
                setSuggested(text);
                setDraftKey((k) => k + 1);
              }}
            />
          )}
        </div>
        <Composer key={draftKey} conversation={data} initial={suggested ?? ''} />
      </Panel>
      <div className="assistant-side">
        <SessionPanel conversation={data} />
        <Panel title={t('assistant.contextTitle')}>
          <ContextInfo />
        </Panel>
      </div>
    </div>
  );
}

function ContextInfo() {
  const { t } = useTranslation();
  const ref = useStudio((s) => s.ref);
  const runId = useStudio((s) => s.runId);
  return (
    <div className="small">
      <p className="muted">{t('assistant.contextText')}</p>
      <dl className="context-list">
        <dt>{t('assistant.contextImage')}</dt>
        <dd className="mono">{ref ?? '—'}</dd>
        <dt>{t('assistant.contextRun')}</dt>
        <dd className="mono">{runId ?? '—'}</dd>
      </dl>
      <Chip tone="cyan">{t('assistant.sameTools')}</Chip>
    </div>
  );
}
