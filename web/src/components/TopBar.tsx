/**
 * S1 top bar: logo, search (opens the command palette, Ctrl+K), status pills
 * (engine, device, MCP clients, queue), notifications and the settings menu
 * (language, "Show engineering tabs").
 */

import { Bell, Cpu, Plug, Search, Settings, Layers, CircleExclamationPoint, WifiOff } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useStatus } from '../api/queries';
import { changeLocale } from '../i18n';
import { formatTimeUtc, splitEngineVersion } from '../lib/format';
import { LOCALES } from '../lib/locale';
import { type Notification, useSession } from '../state/session';
import { useStudio } from '../state/studio';
import { ActivityText } from './ActivityText';
import { Menu, MenuGroupLabel, MenuItem, MenuSeparator } from './Menu';
import { IconButton, Tooltip } from './ui';

function Logo() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="logo-mark">
      <path d="M12 4 5 18h14Z" fill="none" stroke="#22d3ee" strokeWidth="1.6" strokeLinejoin="round" />
      <circle cx="12" cy="4" r="2.6" fill="#22d3ee" />
      <circle cx="5" cy="18" r="2.6" fill="#ff3ea5" />
      <circle cx="19" cy="18" r="2.6" fill="#8b5cf6" />
    </svg>
  );
}

function StatusPills() {
  const { t } = useTranslation();
  const status = useStatus();
  const connection = useSession((s) => s.connection);
  if (status.isError && !status.data) {
    return (
      <span className="pill pill-magenta" role="status">
        <WifiOff size={14} aria-hidden="true" />
        {t('topbar.serverDown')}
      </span>
    );
  }
  const data = status.data;
  if (!data) {
    return (
      <span className="pill" role="status">
        {t('topbar.engineChecking')}
      </span>
    );
  }
  const cellpose = data.engines.find((e) => e.name === 'cellpose');
  const engine = cellpose ?? data.engines[0];
  const engineLabel = engine ? t(`engines.${engine.name}`) : null;
  const ownVersion = engine ? splitEngineVersion(engine.name, engine.version).own : null;
  const engineVersionLabel = engineLabel && ownVersion ? `${engineLabel} ${ownVersion}` : engineLabel;
  return (
    <ul className="pills" aria-label={t('topbar.status')}>
      {engine && engineLabel ? (
        <li>
          {engine.available ? (
            <span className="pill" title={engine.version}>
              <span className="dot dot-green" aria-hidden="true" />
              {t('topbar.engineReady', { engine: engineVersionLabel })}
            </span>
          ) : (
            <Tooltip text={t('topbar.engineUnavailableReason', { engine: engineLabel, reason: engine.reason ?? '' })}>
              <span className="pill pill-amber" tabIndex={0}>
                <span className="dot dot-amber" aria-hidden="true" />
                {t('topbar.engineUnavailable', { engine: engineLabel })}
              </span>
            </Tooltip>
          )}
        </li>
      ) : null}
      <li>
        <span className="pill">
          <Cpu size={14} aria-hidden="true" />
          {data.device === 'cuda' && data.gpu_name ? t('topbar.gpu', { name: data.gpu_name }) : t('topbar.cpuOnly')}
        </span>
      </li>
      <li>
        <span className="pill">
          <Plug size={14} aria-hidden="true" />
          <span className={`dot ${data.mcp_clients > 0 ? 'dot-green' : 'dot-dim'}`} aria-hidden="true" />
          {t('topbar.mcpClients', { count: data.mcp_clients })}
        </span>
      </li>
      <li>
        <Tooltip text={t('topbar.queueTitle', { capacity: data.queue.capacity })}>
          <span className="pill" tabIndex={0}>
            <Layers size={14} aria-hidden="true" />
            {t('topbar.queue', { running: data.queue.running, queued: data.queue.queued })}
          </span>
        </Tooltip>
      </li>
      {data.offline ? (
        <li>
          <Tooltip text={t('topbar.offlineModeTitle')}>
            <span className="pill pill-amber" tabIndex={0}>
              {t('topbar.offlineMode')}
            </span>
          </Tooltip>
        </li>
      ) : null}
      {connection === 'closed' ? (
        <li>
          <span className="pill pill-amber" role="status">
            <CircleExclamationPoint size={14} aria-hidden="true" />
            {t('topbar.eventsDown')}
          </span>
        </li>
      ) : null}
    </ul>
  );
}

function Notifications() {
  const { t } = useTranslation();
  const notifications = useSession((s) => s.notifications);
  const markAllRead = useSession((s) => s.markAllRead);
  const openRun = useStudio((s) => s.openRun);
  const setTab = useStudio((s) => s.setTab);
  const [open, setOpen] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const dialogId = useId();
  const unread = notifications.filter((n) => !n.read).length;

  useEffect(() => {
    if (!open) return;
    const onPointer = (e: PointerEvent) => {
      if (wrapper.current && !wrapper.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', onPointer);
    return () => document.removeEventListener('pointerdown', onPointer);
  }, [open]);

  const openEntry = (n: Notification) => {
    if (n.runId && n.ref) {
      openRun(n.runId, n.ref);
      setTab('images');
      setOpen(false);
    }
  };

  return (
    <div
      className="menu-wrap"
      ref={wrapper}
      onKeyDown={(e) => {
        if (e.key === 'Escape' && open) {
          e.stopPropagation();
          setOpen(false);
          button.current?.focus();
        }
      }}
      onBlur={(e) => {
        // Focus moving to a control outside the popover closes it.
        const next = e.relatedTarget as Node | null;
        if (open && next && !wrapper.current?.contains(next)) setOpen(false);
      }}
    >
      <IconButton
        buttonRef={button}
        // The name says what the badge shows ("9+"), so the visible text stays part of the accessible name.
        label={unread > 0 ? t('topbar.notificationsUnread', { count: unread > 9 ? '9+' : unread }) : t('topbar.notifications')}
        tooltip={t('topbar.notifications')}
        icon={
          <span className="bell">
            <Bell size={14} aria-hidden="true" />
            {unread > 0 ? (
              <span className="badge-count" aria-hidden="true">
                {unread > 9 ? '9+' : unread}
              </span>
            ) : null}
          </span>
        }
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={dialogId}
        onClick={() => setOpen((v) => !v)}
      />
      <div
        id={dialogId}
        role="dialog"
        aria-label={t('topbar.notifications')}
        className="popover popover-right notifications"
        hidden={!open}
      >
        <div className="popover-head">
          <span>{t('topbar.notifications')}</span>
          <button type="button" className="link-btn" onClick={() => markAllRead()} disabled={unread === 0}>
            {t('topbar.markAllRead')}
          </button>
        </div>
        {notifications.length === 0 ? (
          <p className="muted pad">{t('topbar.noNotifications')}</p>
        ) : (
          <ul className="notification-list">
            {notifications.map((n) => (
              <li key={n.id} className={n.read ? 'read' : 'unread'}>
                <button type="button" className="notification-item" onClick={() => openEntry(n)}>
                  <span className="mono dim">{formatTimeUtc(n.ts)}</span>
                  <ActivityText entry={n} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function SettingsMenu() {
  const { t, i18n } = useTranslation();
  const showEngineering = useStudio((s) => s.showEngineering);
  const setShowEngineering = useStudio((s) => s.setShowEngineering);
  const setLocale = useStudio((s) => s.setLocale);
  return (
    <Menu
      label={t('topbar.settings')}
      trigger={(p) => (
        <IconButton
          label={t('topbar.settings')}
          icon={<Settings size={14} aria-hidden="true" />}
          buttonRef={p.buttonRef}
          id={p.id}
          aria-haspopup="menu"
          aria-expanded={p['aria-expanded']}
          aria-controls={p['aria-controls']}
          onClick={p.onClick}
          onKeyDown={p.onKeyDown}
        />
      )}
    >
      {(close) => (
        <>
          <MenuGroupLabel>{t('topbar.language')}</MenuGroupLabel>
          {LOCALES.map((locale) => (
            <MenuItem
              key={locale}
              role="menuitemradio"
              checked={i18n.language === locale}
              close={close}
              icon={i18n.language === locale ? <span className="radio-dot" /> : null}
              onSelect={() => {
                setLocale(locale);
                void changeLocale(locale);
              }}
            >
              <span lang={locale}>{t(`languages.${locale}`)}</span>
            </MenuItem>
          ))}
          <MenuSeparator />
          <MenuItem
            role="menuitemcheckbox"
            checked={showEngineering}
            close={close}
            icon={<span className={`check-box${showEngineering ? ' on' : ''}`} />}
            onSelect={() => setShowEngineering(!showEngineering)}
          >
            {t('topbar.showEngineering')}
          </MenuItem>
        </>
      )}
    </Menu>
  );
}

export function TopBar({ onOpenPalette }: { onOpenPalette: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="topbar">
      <div className="brand">
        <Logo />
        <span className="brand-name">{t('app.logo')}</span>
      </div>
      <button type="button" className="search-trigger" onClick={onOpenPalette} aria-keyshortcuts="Control+K" aria-haspopup="dialog">
        <Search size={14} aria-hidden="true" />
        <span className="search-placeholder">{t('topbar.search')}</span>
        <kbd>{t('topbar.searchShortcut')}</kbd>
      </button>
      <div className="topbar-status">
        <StatusPills />
      </div>
      <div className="topbar-actions">
        <Notifications />
        <SettingsMenu />
      </div>
    </div>
  );
}
