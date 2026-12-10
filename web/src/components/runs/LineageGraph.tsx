/**
 * Lineage graph of a run family (S11): generations left to right, branches on
 * new rows, edge labels naming what the child changed. Nodes are buttons, so
 * the graph is keyboard reachable; colours follow the concept legend
 * (parent cyan, current magenta, derived violet, manual edit amber).
 */

import { Layers } from 'lucide-react';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload } from '../../api/client';
import { useLineage } from '../../api/queries';
import { shortRunId } from '../../lib/format';
import { layoutLineage, type LineageRole } from '../../lib/provenance';
import { ErrorNote } from '../ui';

const SIZES = {
  full: { nodeW: 116, nodeH: 28, colGap: 150, rowGap: 34, pad: 12 },
  compact: { nodeW: 96, nodeH: 24, colGap: 70, rowGap: 14, pad: 6 },
} as const;

const ROLE_COLORS: Record<LineageRole, string> = {
  parent: '#22d3ee',
  current: '#ff3ea5',
  derived: '#8b5cf6',
  manual: '#ffb020',
  other: '#1d3a6b',
};

export function LineageLegend() {
  const { t } = useTranslation();
  return (
    <span className="lineage-legend small">
      {(['parent', 'current', 'derived', 'manual'] as const).map((role) => (
        <span key={role} className="legend-item">
          <span className="legend-dot" style={{ borderColor: ROLE_COLORS[role] }} aria-hidden="true" />
          {t(`runs.lineageRoles.${role}`)}
        </span>
      ))}
    </span>
  );
}

interface LineageGraphProps {
  runId: string | null;
  onSelect: (runId: string) => void;
  compact?: boolean;
}

export function LineageGraph({ runId, onSelect, compact = false }: LineageGraphProps) {
  const { t } = useTranslation();
  const lineage = useLineage(runId);
  const size = compact ? SIZES.compact : SIZES.full;
  const layout = useMemo(() => (lineage.data && runId ? layoutLineage(lineage.data, runId) : null), [lineage.data, runId]);

  if (!runId) return <p className="muted pad">{t('runs.lineageNoRun')}</p>;
  if (lineage.error && !lineage.data) return <ErrorNote error={toErrorPayload(lineage.error)} compact />;
  if (!layout) return <p className="muted pad">{t('common.loading')}</p>;

  const width = size.pad * 2 + layout.cols * size.nodeW + Math.max(0, layout.cols - 1) * size.colGap;
  const height = size.pad * 2 + layout.rows * size.nodeH + Math.max(0, layout.rows - 1) * size.rowGap + (compact ? 0 : 14);
  const top = compact ? 0 : 14; // room for the first row's edge labels
  const x = (col: number) => size.pad + col * (size.nodeW + size.colGap);
  const y = (row: number) => top + size.pad + row * (size.nodeH + size.rowGap);
  const pos = new Map(layout.nodes.map((n) => [n.run.run_id, n]));

  return (
    <div className={`lineage${compact ? ' compact' : ''}`} tabIndex={layout.cols > 6 ? 0 : undefined} role="group" aria-label={t('runs.lineageTitle')}>
      <div className="lineage-canvas" style={{ width, height }}>
        <svg width={width} height={height} aria-hidden="true" className="lineage-svg">
          {layout.links.map((link) => {
            const from = pos.get(link.parent);
            const to = pos.get(link.child);
            if (!from || !to) return null;
            const x1 = x(from.col) + size.nodeW;
            const y1 = y(from.row) + size.nodeH / 2;
            const x2 = x(to.col);
            const y2 = y(to.row) + size.nodeH / 2;
            const bend = x1 + Math.min(18, size.colGap / 3);
            const path = y1 === y2 ? `M${x1},${y1} H${x2}` : `M${x1},${y1} H${bend} V${y2} H${x2}`;
            const color = link.role === 'other' ? '#2b4f8a' : ROLE_COLORS[link.role];
            const labelX = (bend + x2) / 2;
            return (
              <g key={`${link.parent}-${link.child}`}>
                <path d={path} fill="none" stroke={color} strokeWidth={1.5} markerEnd="url(#lineage-arrow)" />
                {!compact && link.label ? (
                  <text x={labelX} y={y2 - size.nodeH / 2 - 5} textAnchor="middle" className="lineage-label">
                    {link.label.length > 26 ? `${link.label.slice(0, 25)}…` : link.label}
                  </text>
                ) : null}
              </g>
            );
          })}
          <defs>
            <marker id="lineage-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
              <path d="M0,0 L8,4 L0,8 z" fill="#9fb0cc" />
            </marker>
          </defs>
        </svg>
        {layout.nodes.map((node) => {
          const id = node.run.run_id;
          const change = layout.links.find((l) => l.child === id)?.label;
          return (
            <button
              key={id}
              type="button"
              className={`lineage-node role-${node.role}`}
              style={{ left: x(node.col), top: y(node.row), width: size.nodeW, height: size.nodeH, borderColor: ROLE_COLORS[node.role] }}
              aria-current={node.role === 'current' ? 'true' : undefined}
              aria-label={t('runs.lineageNode', { run: id, role: t(`runs.lineageRoles.${node.role}`), change: change ?? '—' })}
              title={change ? `${id}\n${change}` : id}
              onClick={() => onSelect(id)}
            >
              <Layers size={compact ? 12 : 14} aria-hidden="true" />
              <span className="mono">{shortRunId(id)}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
