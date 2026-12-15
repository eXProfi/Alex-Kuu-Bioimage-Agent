/**
 * Shared presentation primitives: tooltip, buttons with explicit disabled
 * reasons, switch, panel frame, chips and the structured error note.
 *
 * Unavailable controls use `aria-disabled` instead of `disabled` so they stay
 * focusable and their reason is reachable by keyboard and pointer.
 */

import {
  cloneElement,
  isValidElement,
  type ReactElement,
  type ReactNode,
  useCallback,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import type { ErrorPayload } from '../api/types';

// ----------------------------------------------------------------------------- tooltip

interface TooltipProps {
  text: ReactNode;
  children: ReactElement<{ 'aria-describedby'?: string }>;
  placement?: 'top' | 'bottom';
}

export function Tooltip({ text, children, placement = 'bottom' }: TooltipProps) {
  const id = useId();
  const wrapper = useRef<HTMLSpanElement>(null);
  const tip = useRef<HTMLSpanElement>(null);
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);

  useLayoutEffect(() => {
    if (!open || !wrapper.current || !tip.current) return;
    const r = wrapper.current.getBoundingClientRect();
    const t = tip.current.getBoundingClientRect();
    const margin = 6;
    let top = placement === 'top' ? r.top - t.height - margin : r.bottom + margin;
    if (top + t.height > window.innerHeight - 4) top = r.top - t.height - margin;
    if (top < 4) top = r.bottom + margin;
    const left = Math.min(window.innerWidth - t.width - 4, Math.max(4, r.left + r.width / 2 - t.width / 2));
    setPos({ left, top });
  }, [open, placement, text]);

  const show = useCallback(() => setOpen(true), []);
  const hide = useCallback(() => {
    setOpen(false);
    setPos(null);
  }, []);

  if (!isValidElement(children)) return children;
  const describedBy = [children.props['aria-describedby'], id].filter(Boolean).join(' ');
  return (
    <span
      ref={wrapper}
      role="none"
      className="tip-anchor"
      onPointerEnter={show}
      onPointerLeave={hide}
      onFocus={(e) => {
        // Keyboard focus shows the hint; focus restored after a pointer action (closing a menu) does not.
        if ((e.target as HTMLElement).matches(':focus-visible')) show();
      }}
      onBlur={hide}
      onKeyDown={(e) => {
        if (e.key === 'Escape' && open) {
          hide();
        }
      }}
    >
      {cloneElement(children, { 'aria-describedby': describedBy })}
      {createPortal(
        <span
          ref={tip}
          id={id}
          role="tooltip"
          className="tooltip"
          hidden={!open}
          style={pos ? { left: pos.left, top: pos.top } : { left: -9999, top: -9999 }}
        >
          {text}
        </span>,
        document.body,
      )}
    </span>
  );
}

// ----------------------------------------------------------------------------- buttons

interface ButtonBaseProps {
  /** When set, the control is unavailable and the reason is shown on hover and focus. */
  disabledReason?: string | null | undefined;
  tooltip?: ReactNode;
  className?: string;
  onClick?: (event: React.MouseEvent<HTMLButtonElement>) => void;
  type?: 'button' | 'submit';
  pressed?: boolean;
  id?: string;
  'aria-haspopup'?: 'menu' | 'dialog' | 'listbox';
  'aria-expanded'?: boolean;
  'aria-controls'?: string;
  'aria-keyshortcuts'?: string;
  buttonRef?: React.Ref<HTMLButtonElement>;
  onKeyDown?: (event: React.KeyboardEvent<HTMLButtonElement>) => void;
}

interface IconButtonProps extends ButtonBaseProps {
  label: string;
  icon: ReactNode;
}

function guardClick(
  disabled: boolean,
  onClick?: (event: React.MouseEvent<HTMLButtonElement>) => void,
): (event: React.MouseEvent<HTMLButtonElement>) => void {
  return (event) => {
    if (disabled) {
      event.preventDefault();
      return;
    }
    onClick?.(event);
  };
}

export function IconButton({ label, icon, disabledReason, tooltip, className, onClick, pressed, buttonRef, ...rest }: IconButtonProps) {
  const disabled = Boolean(disabledReason);
  const button = (
    <button
      ref={buttonRef}
      type={rest.type ?? 'button'}
      className={`icon-btn${className ? ` ${className}` : ''}`}
      aria-label={label}
      aria-disabled={disabled || undefined}
      aria-pressed={pressed}
      onClick={guardClick(disabled, onClick)}
      id={rest.id}
      aria-haspopup={rest['aria-haspopup']}
      aria-expanded={rest['aria-expanded']}
      aria-controls={rest['aria-controls']}
      aria-keyshortcuts={rest['aria-keyshortcuts']}
      onKeyDown={rest.onKeyDown}
    >
      {icon}
    </button>
  );
  return <Tooltip text={disabledReason ?? tooltip ?? label}>{button}</Tooltip>;
}

interface TextButtonProps extends ButtonBaseProps {
  children: ReactNode;
  icon?: ReactNode;
  variant?: 'default' | 'primary' | 'ghost' | 'danger';
  'aria-label'?: string;
}

export function Button({ children, icon, variant = 'default', disabledReason, tooltip, className, onClick, pressed, buttonRef, ...rest }: TextButtonProps) {
  const disabled = Boolean(disabledReason);
  const button = (
    <button
      ref={buttonRef}
      type={rest.type ?? 'button'}
      className={`btn btn-${variant}${className ? ` ${className}` : ''}`}
      aria-disabled={disabled || undefined}
      aria-pressed={pressed}
      aria-label={rest['aria-label']}
      onClick={guardClick(disabled, onClick)}
      id={rest.id}
      aria-haspopup={rest['aria-haspopup']}
      aria-expanded={rest['aria-expanded']}
      aria-controls={rest['aria-controls']}
      aria-keyshortcuts={rest['aria-keyshortcuts']}
      onKeyDown={rest.onKeyDown}
    >
      {icon}
      <span>{children}</span>
    </button>
  );
  const tip = disabledReason ?? tooltip;
  return tip ? <Tooltip text={tip}>{button}</Tooltip> : button;
}

// ----------------------------------------------------------------------------- switch

export function Switch({ checked, onChange, label, id }: { checked: boolean; onChange: (v: boolean) => void; label: string; id?: string }) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      className="switch"
      onClick={() => onChange(!checked)}
    >
      <span className="switch-track" aria-hidden="true">
        <span className="switch-thumb" />
      </span>
      <span>{label}</span>
    </button>
  );
}

// ----------------------------------------------------------------------------- panel

interface PanelProps {
  title: ReactNode;
  titleId?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
  /** Landmark label when the panel is a named region. */
  region?: boolean;
  /** The body scrolls inside a bounded height; it becomes focusable so keyboard users can scroll it. */
  scrollable?: boolean;
}

export function Panel({ title, titleId, actions, children, className, bodyClassName, region = true, scrollable = false }: PanelProps) {
  const generated = useId();
  const headingId = titleId ?? generated;
  return (
    <section className={`panel${className ? ` ${className}` : ''}`} aria-labelledby={region ? headingId : undefined}>
      <header className="panel-header">
        <h2 id={headingId} className="panel-title">
          {title}
        </h2>
        {actions ? <div className="panel-actions">{actions}</div> : null}
      </header>
      <div
        className={`panel-body${scrollable ? ' scroll-body' : ''}${bodyClassName ? ` ${bodyClassName}` : ''}`}
        tabIndex={scrollable ? 0 : undefined}
        aria-labelledby={scrollable ? headingId : undefined}
        role={scrollable ? 'group' : undefined}
      >
        {children}
      </div>
    </section>
  );
}

// ----------------------------------------------------------------------------- chips

export function Chip({ children, tone = 'default', title, icon }: { children: ReactNode; tone?: 'default' | 'cyan' | 'magenta' | 'amber' | 'violet' | 'green'; title?: string; icon?: ReactNode }) {
  return (
    <span className={`chip chip-${tone}`} title={title}>
      {icon}
      {children}
    </span>
  );
}

// ----------------------------------------------------------------------------- editable drafts

/**
 * Text being edited for a value owned elsewhere (store or props). An edit belongs
 * to the `version` it was typed against: when the owned value changes (a commit,
 * another control, a reload), uncommitted text is replaced by the new `source`.
 * `version` defaults to `source`; pass the raw value when formatting can map
 * different values to the same text.
 */
export function useSyncedDraft(source: string, version: string = source): [string, (draft: string) => void] {
  const [edit, setEdit] = useState<string | null>(null);
  const [seenVersion, setSeenVersion] = useState(version);
  if (seenVersion !== version) {
    // Adjusting state while rendering (react.dev "you might not need an effect"): React re-renders
    // this component at once with the edit dropped, before anything is committed.
    setSeenVersion(version);
    setEdit(null);
  }
  return [seenVersion === version && edit !== null ? edit : source, setEdit];
}

// ----------------------------------------------------------------------------- errors

/** Localised title and recovery for an error payload; server-specific recovery text is kept verbatim. */
export function useErrorText() {
  const { t, i18n } = useTranslation();
  return useCallback(
    (error: ErrorPayload) => {
      const defaultEn = i18n.getFixedT('en')(`errors.recovery.${error.code}`);
      const recovery = !error.recovery || error.recovery === defaultEn ? t(`errors.recovery.${error.code}`) : error.recovery;
      return { title: t(`errors.titles.${error.code}`), recovery };
    },
    [t, i18n],
  );
}

export function ErrorNote({ error, compact = false, children }: { error: ErrorPayload; compact?: boolean; children?: ReactNode }) {
  const { t } = useTranslation();
  const text = useErrorText()(error);
  return (
    <div className={`error-note${compact ? ' compact' : ''}`} role="alert">
      <div className="error-head">
        <code className="error-code">{error.code}</code>
        <span className="error-title">{text.title}</span>
        {error.field ? <span className="error-field">{t('errors.field', { field: error.field })}</span> : null}
      </div>
      {error.message ? <div className="error-message">{error.message}</div> : null}
      <div className="error-recovery">{t('common.recovery', { text: text.recovery })}</div>
      {children}
    </div>
  );
}

// ----------------------------------------------------------------------------- copy

export function CopyButton({ text, label }: { text: string; label: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | null>(null);
  return (
    <Button
      variant="ghost"
      className="btn-xs"
      // The visible text must stay part of the accessible name (WCAG 2.5.3), also while it reads "Copied".
      aria-label={copied ? `${t('common.copied')}: ${label}` : label}
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(() => {
          setCopied(true);
          if (timer.current !== null) window.clearTimeout(timer.current);
          timer.current = window.setTimeout(() => setCopied(false), 1500);
        });
      }}
    >
      {copied ? t('common.copied') : t('common.copy')}
    </Button>
  );
}
