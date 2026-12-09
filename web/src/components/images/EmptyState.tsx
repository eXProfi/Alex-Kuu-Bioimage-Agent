/**
 * "Choose an image" empty state: a reference field (idr:, zarr:, file:) and
 * examples — the offline F2 demo and IDR 6001240 — plus recently opened images.
 */

import { FlaskConical, FolderOpen, Image } from 'lucide-react';
import { useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { ErrorPayload } from '../../api/types';
import { normalizeRef, parseCommandQuery } from '../../lib/commandQuery';
import { useNavigation } from '../../state/actions';
import { useStudio } from '../../state/studio';
import { Button, ErrorNote } from '../ui';

export const DEMO_REF = 'file:demo/f2_synthetic.ome.tif';
export const IDR_EXAMPLE_REF = 'idr:6001240';

export function EmptyState({ error: initialError }: { error?: ErrorPayload | null }) {
  const { t } = useTranslation();
  const nav = useNavigation();
  const recentRefs = useStudio((s) => s.recentRefs);
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<ErrorPayload | null>(initialError ?? null);
  const [failedRef, setFailedRef] = useState<string | null>(null);
  const [invalid, setInvalid] = useState(false);
  const inputId = useId();
  const hintId = useId();

  const open = async (ref: string) => {
    setBusy(ref);
    setError(null);
    setInvalid(false);
    const result = await nav.openImage(ref);
    setBusy(null);
    if (result) {
      setError(result);
      setFailedRef(ref);
    }
  };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = parseCommandQuery(value);
    const ref = parsed.kind === 'ref' ? parsed.ref : normalizeRef(value);
    if (!ref) {
      setInvalid(true);
      return;
    }
    void open(ref);
  };

  return (
    <section className="panel empty-state" aria-labelledby={`${inputId}-title`}>
      <div className="empty-inner">
        <h2 id={`${inputId}-title`} className="empty-title">
          <Image size={18} aria-hidden="true" />
          {t('empty.title')}
        </h2>
        <p id={hintId} className="muted">
          {t('empty.hint')}
        </p>
        <form className="ref-form" onSubmit={submit}>
          <label htmlFor={inputId} className="field-label">
            {t('empty.inputLabel')}
          </label>
          <div className="ref-row">
            <input
              id={inputId}
              className="input mono"
              value={value}
              placeholder={t('empty.placeholder')}
              aria-describedby={hintId}
              aria-invalid={invalid || undefined}
              spellCheck={false}
              autoComplete="off"
              onChange={(e) => {
                setValue(e.target.value);
                setInvalid(false);
              }}
            />
            <Button type="submit" variant="primary" icon={<FolderOpen size={14} aria-hidden="true" />} disabledReason={busy ? t('common.loading') : null}>
              {t('empty.open')}
            </Button>
          </div>
          {invalid ? (
            <p className="field-error" role="alert">
              {t('empty.invalidRef')}
            </p>
          ) : null}
        </form>
        <div className="examples">
          <span className="field-label">{t('empty.examples')}</span>
          <div className="example-row">
            <Button icon={<FlaskConical size={14} aria-hidden="true" />} onClick={() => void open(DEMO_REF)} disabledReason={busy ? t('common.loading') : null}>
              {t('empty.demo')}
            </Button>
            <Button icon={<Image size={14} aria-hidden="true" />} onClick={() => void open(IDR_EXAMPLE_REF)} disabledReason={busy ? t('common.loading') : null}>
              {t('empty.idr')}
            </Button>
          </div>
        </div>
        {error ? (
          <ErrorNote error={error}>
            {failedRef === DEMO_REF ? (
              <p className="demo-help">
                {t('empty.demoMissing')} <code className="mono">bia demo-data</code>
              </p>
            ) : null}
          </ErrorNote>
        ) : null}
        {recentRefs.length > 0 ? (
          <div className="examples">
            <span className="field-label">{t('empty.recent')}</span>
            <ul className="recent-list">
              {recentRefs.map((ref) => (
                <li key={ref}>
                  <button type="button" className="link-btn mono" onClick={() => void open(ref)}>
                    {ref}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </section>
  );
}
