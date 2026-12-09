import { useTranslation } from 'react-i18next';
import type { ActivityEntry } from '../state/session';

/** Localised one-line message for an activity entry or notification. */
export function ActivityText({ entry }: { entry: ActivityEntry }) {
  const { t } = useTranslation();
  return <span className="activity-text">{t(`activity.${entry.kind}`, entry.params)}</span>;
}
