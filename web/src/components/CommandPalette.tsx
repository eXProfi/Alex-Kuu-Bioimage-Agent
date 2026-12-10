/**
 * Command palette (control C1, Ctrl+K): IDR IDs, image references, run ID
 * prefixes, object labels "#217", image names in the data root and tab names.
 * Hidden engineering tabs remain reachable here.
 */

import { Hash, Image, Play, ScrollText, Search, Terminal } from 'lucide-react';
import { type ReactNode, useEffect, useId, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useImageSearch, useRecentRuns } from '../api/queries';
import type { ErrorPayload } from '../api/types';
import { matchesText, matchRunIds, parseCommandQuery } from '../lib/commandQuery';
import { formatDateTimeUtc, shortRunId } from '../lib/format';
import { useNavigation } from '../state/actions';
import { useSession } from '../state/session';
import { useStudio } from '../state/studio';
import { TABS } from '../state/tabs';
import { useWorkspace } from '../state/workspace';
import { ErrorNote } from './ui';

interface PaletteItem {
  id: string;
  group: 'actions' | 'runs' | 'images' | 'tabs';
  label: ReactNode;
  detail?: ReactNode;
  icon: ReactNode;
  disabledReason?: string;
  run?: () => Promise<ErrorPayload | null> | void;
}

/** Display and keyboard order of the result groups. */
const GROUP_ORDER: ReadonlyArray<PaletteItem['group']> = ['actions', 'tabs', 'runs', 'images'];

function useDebounced<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delayMs);
    return () => window.clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}

/** Mounts the palette dialog while it is open, so every opening starts from a fresh state. */
export function CommandPalette() {
  const open = useSession((s) => s.paletteOpen);
  return open ? <PaletteDialog /> : null;
}

function PaletteDialog() {
  const { t, i18n } = useTranslation();
  const setOpen = useSession((s) => s.setPaletteOpen);
  const setTab = useStudio((s) => s.setTab);
  const showEngineering = useStudio((s) => s.showEngineering);
  const { labelRunId } = useWorkspace();
  const nav = useNavigation();
  const [text, setText] = useState('');
  const [active, setActive] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ErrorPayload | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const titleId = useId();
  const listId = useId();

  const parsed = useMemo(() => parseCommandQuery(text), [text]);
  const debouncedText = useDebounced(text, 250);
  const runs = useRecentRuns();
  const images = useImageSearch(debouncedText, parsed.kind === 'text');

  // Focus the query on opening; closing returns focus to where it was before.
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const timer = window.setTimeout(() => inputRef.current?.focus(), 0);
    return () => {
      window.clearTimeout(timer);
      previous?.focus?.();
    };
  }, []);

  const close = () => setOpen(false);

  const items: PaletteItem[] = useMemo(() => {
    const list: PaletteItem[] = [];
    if (parsed.kind === 'ref') {
      list.push({
        id: `ref:${parsed.ref}`,
        group: 'actions',
        icon: <Image size={14} />,
        label: t('palette.openImage', { ref: parsed.ref }),
        run: () => nav.openImage(parsed.ref),
      });
    }
    if (parsed.kind === 'object') {
      const runId = labelRunId;
      list.push({
        id: `object:${parsed.label}`,
        group: 'actions',
        icon: <Hash size={14} />,
        label: t('palette.selectObject', { label: parsed.label }),
        ...(runId ? { run: () => nav.selectObject(runId, parsed.label) } : { disabledReason: t('palette.needsRun') }),
      });
    }
    const runItems = runs.data?.items ?? [];
    if (parsed.kind === 'run') {
      const ids = matchRunIds(
        runItems.map((r) => r.run_id),
        parsed.prefix,
      );
      for (const id of ids) {
        const r = runItems.find((x) => x.run_id === id);
        if (!r) continue;
        list.push({
          id: `run:${id}`,
          group: 'runs',
          icon: <ScrollText size={14} />,
          label: t('palette.openRun', { run: id }),
          detail: `${t('palette.runDetail', { image: r.image_name, objects: r.object_count ?? 0 })} · ${formatDateTimeUtc(r.created_at)}`,
          run: () => nav.openRun(id),
        });
      }
      if (ids.length === 0 && parsed.prefix.startsWith('run_')) {
        list.push({
          id: `run:${parsed.prefix}`,
          group: 'runs',
          icon: <ScrollText size={14} />,
          label: t('palette.openRun', { run: parsed.prefix }),
          run: () => nav.openRun(parsed.prefix),
        });
      }
    }
    if (parsed.kind === 'text') {
      for (const item of images.data?.items ?? []) {
        list.push({
          id: `image:${item.ref}`,
          group: 'images',
          icon: <Image size={14} />,
          label: item.name,
          detail: item.ref,
          run: () => nav.openImage(item.ref),
        });
      }
      for (const r of runItems.filter((x) => matchesText([x.image_name, x.ref], parsed.text)).slice(0, 5)) {
        list.push({
          id: `run:${r.run_id}`,
          group: 'runs',
          icon: <ScrollText size={14} />,
          label: t('palette.openRun', { run: shortRunId(r.run_id) }),
          detail: `${t('palette.runDetail', { image: r.image_name, objects: r.object_count ?? 0 })} · ${formatDateTimeUtc(r.created_at)}`,
          run: () => nav.openRun(r.run_id),
        });
      }
    }
    if (parsed.kind === 'text' || parsed.kind === 'empty') {
      const query = parsed.kind === 'text' ? parsed.text : '';
      const en = i18n.getFixedT('en');
      for (const def of TABS) {
        const name = t(`tabs.${def.id}`);
        if (!matchesText([name, en(`tabs.${def.id}`), def.id], query)) continue;
        const delivered = def.planned === undefined;
        list.push({
          id: `tab:${def.id}`,
          group: 'tabs',
          icon: def.id === 'mcp' ? <Terminal size={14} /> : <Play size={14} />,
          label: t('palette.goToTab', { tab: name }),
          ...(def.group === 'engineering' && !showEngineering ? { detail: t('palette.hiddenTab') } : {}),
          ...(delivered ? { run: () => setTab(def.id) } : { disabledReason: t('common.planned', { task: def.planned }) }),
        });
      }
    }
    // Stable sort: precise matches (actions, tabs) come before search results.
    return list.sort((a, b) => GROUP_ORDER.indexOf(a.group) - GROUP_ORDER.indexOf(b.group));
  }, [parsed, runs.data, images.data, labelRunId, t, i18n, nav, setTab, showEngineering]);

  // The highlighted option stays within the current results when they shrink.
  const activeIndex = Math.min(active, Math.max(0, items.length - 1));

  const execute = async (item: PaletteItem | undefined) => {
    if (!item) return;
    if (item.disabledReason) {
      setNotice(item.disabledReason);
      return;
    }
    if (!item.run) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    const result = await item.run();
    setBusy(false);
    if (result) setError(result);
    else close();
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      close();
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive(items.length ? (activeIndex + 1) % items.length : 0);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive(items.length ? (activeIndex - 1 + items.length) % items.length : 0);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      void execute(items[activeIndex]);
    } else if (e.key === 'Tab') {
      e.preventDefault();
    }
  };

  const groupLabels: Record<PaletteItem['group'], string> = {
    actions: t('palette.groupActions'),
    tabs: t('palette.groupTabs'),
    runs: t('palette.groupRuns'),
    images: t('palette.groupImages'),
  };
  const groups = GROUP_ORDER.map((key) => ({ key, label: groupLabels[key] }));
  const optionId = (index: number) => `${listId}-opt-${index}`;
  const activeItem = items[activeIndex];

  return (
    <div className="palette-backdrop" onPointerDown={(e) => e.target === e.currentTarget && close()}>
      <div className="palette" role="dialog" aria-modal="true" aria-labelledby={titleId} onKeyDown={onKeyDown}>
        <h2 id={titleId} className="visually-hidden">
          {t('palette.title')}
        </h2>
        <div className="palette-input">
          <Search size={14} aria-hidden="true" />
          <input
            ref={inputRef}
            role="combobox"
            aria-expanded={items.length > 0}
            aria-controls={items.length > 0 ? listId : undefined}
            aria-autocomplete="list"
            aria-activedescendant={activeItem ? optionId(activeIndex) : undefined}
            aria-label={t('palette.label')}
            placeholder={t('topbar.search')}
            value={text}
            spellCheck={false}
            autoComplete="off"
            onChange={(e) => {
              setText(e.target.value);
              setActive(0);
              setError(null);
              setNotice(null);
            }}
          />
          {busy ? <span className="muted">{t('palette.opening')}</span> : images.isFetching ? <span className="muted">{t('palette.searching')}</span> : null}
        </div>
        {items.length === 0 ? (
          // No listbox without options: the empty result is announced as a status instead.
          <div className="palette-results">
            <div className="palette-empty" role="status">
              <strong>{t('palette.noMatch')}</strong> {t('palette.examples')}
            </div>
          </div>
        ) : (
          <div className="palette-results" id={listId} role="listbox" aria-label={t('palette.label')}>
            {groups.map((g) => {
              const groupItems = items.map((item, index) => ({ item, index })).filter((x) => x.item.group === g.key);
              if (groupItems.length === 0) return null;
              return (
                <div key={g.key} role="group" aria-label={g.label} className="palette-group">
                  <div className="palette-group-label" aria-hidden="true">
                    {g.label}
                  </div>
                  {groupItems.map(({ item, index }) => (
                    <div
                      key={item.id}
                      id={optionId(index)}
                      role="option"
                      aria-selected={index === activeIndex}
                      aria-disabled={item.disabledReason ? true : undefined}
                      className={`palette-option${index === activeIndex ? ' active' : ''}${item.disabledReason ? ' disabled' : ''}`}
                      onPointerMove={() => setActive(index)}
                      onClick={() => void execute(item)}
                    >
                      <span className="palette-icon" aria-hidden="true">
                        {item.icon}
                      </span>
                      <span className="palette-label">{item.label}</span>
                      {item.disabledReason ? (
                        <span className="palette-detail">{item.disabledReason}</span>
                      ) : item.detail ? (
                        <span className="palette-detail">{item.detail}</span>
                      ) : null}
                    </div>
                  ))}
                </div>
              );
            })}
          </div>
        )}
        {notice ? (
          <div className="palette-notice" role="status">
            {notice}
          </div>
        ) : null}
        {error ? <ErrorNote error={error} compact /> : null}
        <div className="palette-hint">{t('palette.hint')}</div>
      </div>
    </div>
  );
}
