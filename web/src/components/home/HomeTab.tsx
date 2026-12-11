import { useId, useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { FolderSearch } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { api, toErrorPayload } from '../../api/client';
import type { DetectionReport } from '../../api/types';
import { Button, Chip, ErrorNote, Panel } from '../ui';
import './home.css';

function DetectionPreview({ report }: { report: DetectionReport }) {
  const { t, i18n } = useTranslation();
  const number = new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 4 });
  return (
    <>
      <div className="home-summary">
        <span className="mono">{report.folder}</span>
        <Chip tone="cyan">{t('home.detectedCount', { count: report.fields.length })}</Chip>
        {report.plate_format ? <Chip>{t('home.plate', { count: report.plate_format })}</Chip> : null}
        {report.skipped.length > 0 ? <Chip tone="amber">{t('home.skippedCount', { count: report.skipped.length })}</Chip> : null}
      </div>
      {report.warnings.length > 0 ? (
        <ul className="home-detection-warnings">
          {report.warnings.map((warning) => <li key={warning.code}>{t(`home.warnings.${warning.code}`)}</li>)}
        </ul>
      ) : null}
      {report.fields.length > 0 ? (
        <div className="home-field-scroll" tabIndex={0} role="group" aria-label={t('home.detectionTitle')}>
          <table className="dtable">
            <thead>
              <tr>
                <th scope="col">{t('home.image')}</th>
                <th scope="col">{t('home.format')}</th>
                <th scope="col">{t('home.well')}</th>
                <th scope="col">{t('home.channels')}</th>
                <th scope="col">{t('home.pixelSize')}</th>
                <th scope="col" className="num">{t('home.planes')}</th>
              </tr>
            </thead>
            <tbody>
              {report.fields.map((field) => (
                <tr key={field.ref}>
                  <th scope="row" title={field.ref}>{field.name}</th>
                  <td>{field.format}</td>
                  <td className="mono">{field.well ?? '—'}</td>
                  <td>
                    <ul className="home-channel-list">
                      {field.channels.map((channel) => (
                        <li key={channel.index}>
                          <span>{channel.name}</span>
                          <Chip tone={channel.confidence === 'low' ? 'amber' : 'cyan'} title={channel.reason}>
                            {t(`home.roles.${channel.role}`)}
                            {channel.confidence === 'low' ? <span className="visually-hidden"> ({t('home.lowConfidence')})</span> : null}
                          </Chip>
                        </li>
                      ))}
                    </ul>
                  </td>
                  <td className="mono">{field.pixel_size ? [number.format(field.pixel_size.x), number.format(field.pixel_size.y)].join(' × ') + ' µm' : '—'}</td>
                  <td className="num">{number.format(field.size_z)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="muted">{t('home.empty')}</p>}
      {report.skipped.length > 0 ? (
        <details className="home-skipped">
          <summary>{t('home.skipped')}</summary>
          <ul>
            {report.skipped.map((file) => <li key={file.path}><span className="mono">{file.path}</span> · {file.reason}</li>)}
          </ul>
        </details>
      ) : null}
    </>
  );
}

export function HomeTab() {
  const { t } = useTranslation();
  const [folder, setFolder] = useState('');
  const input = useId();
  const hint = useId();
  const scan = useMutation({ mutationFn: api.detectFolder });
  const resultIsCurrent = scan.variables === folder.trim();

  function detect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (folder.trim() && !scan.isPending) scan.mutate(folder.trim());
  }

  return (
    <div className="home-page">
      <h1 className="home-title">{t('home.title')}</h1>
      <Panel title={t('home.dataTitle')} bodyClassName="home-data">
        <form className="home-form" onSubmit={detect}>
          <div className="home-folder-field">
            <label htmlFor={input}>{t('home.folder')}</label>
            <input className="input" id={input} value={folder} onChange={(event) => setFolder(event.target.value)} aria-describedby={hint} maxLength={1024} required />
          </div>
          <Button type="submit" variant="primary" icon={<FolderSearch size={16} aria-hidden="true" />} disabledReason={scan.isPending ? t('home.scanning') : !folder.trim() ? t('home.folderHint') : undefined}>
            {t('home.detect')}
          </Button>
        </form>
        <p id={hint} className="muted">{t('home.folderHint')}</p>
      </Panel>
      <Panel title={t('home.detectionTitle')} bodyClassName="home-detection">
        {scan.isPending ? <p className="muted" role="status">{t('home.scanning')}</p> : null}
        {resultIsCurrent && scan.error ? <ErrorNote error={toErrorPayload(scan.error)} compact /> : null}
        {resultIsCurrent && scan.data ? <DetectionPreview report={scan.data} /> : null}
        {!scan.isPending && (!resultIsCurrent || (!scan.data && !scan.error)) ? <p className="muted">{t('home.prompt')}</p> : null}
      </Panel>
    </div>
  );
}
