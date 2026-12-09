/**
 * Navigation v2 tab row: the scientist group, a divider, then the smaller and
 * dimmer Engineering group (hidden by the "Show engineering tabs" switch;
 * hidden tabs stay reachable from the command palette). Undelivered tabs are
 * focusable but disabled, with the planned task card in their tooltip.
 *
 * Each group is its own tablist; arrows, Home and End move focus within a
 * group and Enter or Space activates the focused tab.
 */

import {
  ChartColumn,
  ChartNoAxesColumn,
  FlaskConical,
  GraduationCap,
  House,
  Image,
  Layers,
  MessageSquare,
  Rocket,
  ScanSearch,
  ScrollText,
  Terminal,
  Wrench,
} from 'lucide-react';
import { type ReactNode, useId, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { useStudio } from '../state/studio';
import { type TabDef, type TabId, TABS } from '../state/tabs';
import { Tooltip } from './ui';

const ICONS: Record<TabId, ReactNode> = {
  home: <House size={14} aria-hidden="true" />,
  experiment: <FlaskConical size={14} aria-hidden="true" />,
  images: <Image size={14} aria-hidden="true" />,
  segmentation: <ScanSearch size={14} aria-hidden="true" />,
  measurements: <ChartColumn size={14} aria-hidden="true" />,
  training: <GraduationCap size={14} aria-hidden="true" />,
  assistant: <MessageSquare size={14} aria-hidden="true" />,
  runs: <ScrollText size={14} aria-hidden="true" />,
  evaluation: <ChartNoAxesColumn size={14} aria-hidden="true" />,
  batch: <Layers size={14} aria-hidden="true" />,
  mcp: <Terminal size={14} aria-hidden="true" />,
  deploy: <Rocket size={14} aria-hidden="true" />,
};

export function tabElementId(id: TabId): string {
  return `tab-${id}`;
}

export function panelElementId(id: TabId): string {
  return `panel-${id}`;
}

function TabGroup({ tabs, label, labelledBy, small }: { tabs: readonly TabDef[]; label?: string; labelledBy?: string; small?: boolean }) {
  const { t } = useTranslation();
  const active = useStudio((s) => s.tab);
  const setTab = useStudio((s) => s.setTab);
  const refs = useRef(new Map<TabId, HTMLButtonElement>());
  const focusIndex = tabs.findIndex((d) => d.id === active);
  const rovingIndex = focusIndex >= 0 ? focusIndex : Math.max(0, tabs.findIndex((d) => d.planned === undefined));

  const onKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, index: number) => {
    let next: number | null = null;
    if (e.key === 'ArrowRight') next = (index + 1) % tabs.length;
    else if (e.key === 'ArrowLeft') next = (index - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = tabs.length - 1;
    if (next !== null) {
      e.preventDefault();
      const def = tabs[next];
      if (def) refs.current.get(def.id)?.focus();
    }
  };

  return (
    <div role="tablist" aria-label={label} aria-labelledby={labelledBy} className={`tablist${small ? ' tablist-small' : ''}`}>
      {tabs.map((def, index) => {
        const delivered = def.planned === undefined;
        const selected = def.id === active;
        const button = (
          <button
            ref={(el) => {
              if (el) refs.current.set(def.id, el);
              else refs.current.delete(def.id);
            }}
            type="button"
            role="tab"
            id={tabElementId(def.id)}
            aria-selected={selected}
            aria-controls={selected ? panelElementId(def.id) : undefined}
            aria-disabled={!delivered || undefined}
            tabIndex={index === rovingIndex ? 0 : -1}
            className={`tab${selected ? ' active' : ''}${delivered ? '' : ' planned'}`}
            onClick={() => {
              if (delivered) setTab(def.id);
            }}
            onKeyDown={(e) => onKeyDown(e, index)}
          >
            {ICONS[def.id]}
            <span>{t(`tabs.${def.id}`)}</span>
          </button>
        );
        return delivered ? (
          <span key={def.id} role="none" className="tip-anchor">
            {button}
          </span>
        ) : (
          <Tooltip key={def.id} text={t('common.planned', { task: def.planned })}>
            {button}
          </Tooltip>
        );
      })}
    </div>
  );
}

export function TabRow() {
  const { t } = useTranslation();
  const showEngineering = useStudio((s) => s.showEngineering);
  const active = useStudio((s) => s.tab);
  const engineeringLabelId = useId();
  const scientist = TABS.filter((d) => d.group === 'scientist');
  const engineering = TABS.filter((d) => d.group === 'engineering' && (showEngineering || d.id === active));
  return (
    <nav className="tabrow" aria-label={t('tabs.label')}>
      <TabGroup tabs={scientist} label={t('tabs.label')} />
      {engineering.length > 0 ? (
        <>
          <span className="tab-divider" aria-hidden="true" />
          <span className="tab-group-label" id={engineeringLabelId}>
            <Wrench size={13} aria-hidden="true" />
            {t('tabs.engineering')}
          </span>
          <TabGroup tabs={engineering} labelledBy={engineeringLabelId} small />
        </>
      ) : null}
    </nav>
  );
}
