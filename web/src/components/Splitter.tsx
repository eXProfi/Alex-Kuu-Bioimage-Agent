/**
 * Vertical splitter between the viewer and the right inspector. Pointer drag
 * with capture (Escape cancels), keyboard arrows ±16 px, Home/End to the
 * limits, Enter or double-click to reset. During a drag the width is applied
 * directly to the container variable; the store is updated on release.
 */

import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { INSPECTOR_DEFAULT, INSPECTOR_MAX, INSPECTOR_MIN, useStudio } from '../state/studio';

export const VIEWER_MIN = 560;
const SPLITTER_WIDTH = 6;
const KEY_STEP = 16;

/** Largest inspector width that keeps the viewer at its minimum for a row width. */
export function maxInspectorWidth(rowWidth: number): number {
  return Math.max(INSPECTOR_MIN, Math.min(INSPECTOR_MAX, rowWidth - VIEWER_MIN - SPLITTER_WIDTH));
}

export function Splitter({ container }: { container: React.RefObject<HTMLElement | null> }) {
  const { t } = useTranslation();
  const width = useStudio((s) => s.inspectorWidth);
  const setWidth = useStudio((s) => s.setInspectorWidth);
  const drag = useRef<{ startX: number; startWidth: number; current: number; pointerId: number } | null>(null);

  const limit = () => maxInspectorWidth(container.current?.clientWidth ?? VIEWER_MIN + INSPECTOR_MAX + SPLITTER_WIDTH);
  const clamp = (w: number) => Math.round(Math.min(limit(), Math.max(INSPECTOR_MIN, w)));
  const applyLive = (w: number) => container.current?.style.setProperty('--inspector-w', `${w}px`);

  const finish = (commit: boolean) => {
    const d = drag.current;
    if (!d) return;
    drag.current = null;
    if (commit) setWidth(d.current);
    else applyLive(d.startWidth);
    container.current?.classList.remove('resizing');
  };

  const shown = Math.min(width, limit());
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={t('splitter.inspector')}
      aria-valuemin={INSPECTOR_MIN}
      aria-valuemax={limit()}
      aria-valuenow={shown}
      tabIndex={0}
      className="splitter"
      onPointerDown={(e) => {
        if (e.button !== 0) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        drag.current = { startX: e.clientX, startWidth: shown, current: shown, pointerId: e.pointerId };
        container.current?.classList.add('resizing');
      }}
      onPointerMove={(e) => {
        const d = drag.current;
        if (!d || d.pointerId !== e.pointerId) return;
        d.current = clamp(d.startWidth - (e.clientX - d.startX));
        applyLive(d.current);
      }}
      onPointerUp={() => finish(true)}
      onLostPointerCapture={() => finish(true)}
      onDoubleClick={() => setWidth(INSPECTOR_DEFAULT)}
      onKeyDown={(e) => {
        if (drag.current && e.key === 'Escape') {
          e.preventDefault();
          finish(false);
          return;
        }
        let next: number | null = null;
        if (e.key === 'ArrowLeft') next = shown + KEY_STEP;
        else if (e.key === 'ArrowRight') next = shown - KEY_STEP;
        else if (e.key === 'Home') next = INSPECTOR_MIN;
        else if (e.key === 'End') next = limit();
        else if (e.key === 'Enter') next = INSPECTOR_DEFAULT;
        if (next !== null) {
          e.preventDefault();
          setWidth(clamp(next));
        }
      }}
    >
      <span className="splitter-grip" aria-hidden="true" />
    </div>
  );
}
