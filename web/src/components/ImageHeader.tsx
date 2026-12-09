/**
 * S2 header: image title and reference, chips (format, organism, licence,
 * pixel size), "Open in napari" (planned) and the "Export ▾" menu with the
 * current run's artifacts (control C12).
 */

import { ChevronDown, Download, Dna, FileImage, Ruler, Scale, ScanSearch } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { urls } from '../api/client';
import { downloadManifest, exportRows } from '../lib/artifacts';
import { formatBytes, shortRunId } from '../lib/format';
import { useWorkspace } from '../state/workspace';
import { Menu, MenuItem } from './Menu';
import { Button, Chip } from './ui';

export function ArtifactLabel({ kind, name }: { kind: string; name: string }) {
  const { t } = useTranslation();
  switch (kind) {
    case 'labels':
      return <>{t('artifacts.labels')}</>;
    case 'csv':
      return <>{t('artifacts.csv')}</>;
    case 'overlay':
      return <>{t('artifacts.overlay')}</>;
    case 'manifest':
      return <>{t('artifacts.manifest')}</>;
    case 'log':
      return <>{t('artifacts.log')}</>;
    case 'omeZarr':
      return <>{t('artifacts.omeZarr')}</>;
    default:
      return <>{t('artifacts.other', { name })}</>;
  }
}

function ExportMenu() {
  const { t, i18n } = useTranslation();
  const { run } = useWorkspace();
  if (!run) {
    return (
      <Button icon={<Download size={14} aria-hidden="true" />} disabledReason={t('header.exportNoRun')}>
        {t('header.export')} <ChevronDown size={12} aria-hidden="true" />
      </Button>
    );
  }
  const rows = exportRows(run);
  return (
    <Menu
      label={t('header.exportMenu', { run: shortRunId(run.run_id) })}
      trigger={(p) => (
        <Button
          icon={<Download size={14} aria-hidden="true" />}
          buttonRef={p.buttonRef}
          id={p.id}
          aria-haspopup="menu"
          aria-expanded={p['aria-expanded']}
          aria-controls={p['aria-controls']}
          onClick={p.onClick}
          onKeyDown={p.onKeyDown}
        >
          {t('header.export')} <ChevronDown size={12} aria-hidden="true" />
        </Button>
      )}
    >
      {(close) =>
        rows.map((row) => {
          const reason = row.available ? null : row.reason === 'failedRun' ? t('artifacts.failedRun') : t('artifacts.missing');
          const detail = `${row.format}${row.bytes != null ? ` · ${formatBytes(row.bytes, i18n.language)}` : ''}`;
          if (row.available && row.source === 'manifest-api') {
            return (
              <MenuItem key={row.name} close={close} icon={<Download size={14} />} detail={detail} onSelect={() => downloadManifest(run)}>
                <ArtifactLabel kind={row.kind} name={row.name} />
              </MenuItem>
            );
          }
          return (
            <MenuItem
              key={row.name}
              close={close}
              icon={<Download size={14} />}
              detail={detail}
              href={row.available ? urls.artifact(run.run_id, row.name) : undefined}
              download={row.available ? `${run.run_id}_${row.name}` : undefined}
              disabledReason={reason}
            >
              <ArtifactLabel kind={row.kind} name={row.name} />
            </MenuItem>
          );
        })
      }
    </Menu>
  );
}

export function ImageHeader() {
  const { t, i18n } = useTranslation();
  const { ref, meta } = useWorkspace();
  const px = meta?.pixel_size?.x;
  return (
    <div className="image-header">
      <div className="image-title">
        <h1>{meta ? meta.name : ref ? <span className="mono">{ref}</span> : t('header.noImage')}</h1>
        {meta ? (
          <span className="mono dim ref-text" title={meta.ref}>
            {meta.ref}
          </span>
        ) : null}
      </div>
      {meta ? (
        <ul className="header-chips" aria-label={t('header.chips')}>
          <li>
            <Chip icon={<FileImage size={14} aria-hidden="true" />} title={t('header.format', { value: t(`formats.${meta.format}`) })}>
              {t(`formats.${meta.format}`)}
            </Chip>
          </li>
          {meta.organism ? (
            <li>
              <Chip icon={<Dna size={14} aria-hidden="true" />} title={t('header.organism', { value: meta.organism })}>
                {meta.organism}
              </Chip>
            </li>
          ) : null}
          {meta.licence ? (
            <li>
              <Chip icon={<Scale size={14} aria-hidden="true" />} title={t('header.licence', { value: meta.licence })}>
                {meta.licence}
              </Chip>
            </li>
          ) : null}
          <li>
            {px ? (
              <Chip icon={<Ruler size={14} aria-hidden="true" />}>
                {t('header.pixelSize', { value: new Intl.NumberFormat(i18n.language, { maximumSignificantDigits: 4 }).format(px) })}
              </Chip>
            ) : (
              <Chip tone="amber" icon={<Ruler size={14} aria-hidden="true" />} title={t('header.noPixelSizeTitle')}>
                {t('header.noPixelSize')}
              </Chip>
            )}
          </li>
        </ul>
      ) : null}
      <div className="header-actions">
        <Button icon={<ScanSearch size={14} aria-hidden="true" />} disabledReason={t('common.planned', { task: 'task_0006' })}>
          {t('header.openInNapari')}
        </Button>
        <ExportMenu />
      </div>
    </div>
  );
}
