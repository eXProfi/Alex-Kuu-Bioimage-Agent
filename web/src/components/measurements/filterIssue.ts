/**
 * Localised message of a `bia.filter/1` problem found by the client parser.
 * The Images-tab filter field and the Measurements-tab filter panel both use
 * it, so the same text gives the same message in both places and in every
 * locale; the server's English message is only a fallback.
 */

import type { TFunction } from 'i18next';
import { MAX_CLAUSES, MAX_FILTER_LENGTH, type FilterIssue } from '../../lib/filterText';

export function filterIssueText(t: TFunction, issue: FilterIssue): string {
  switch (issue.kind) {
    case 'syntax':
      return t('measurements.syntax', { clause: issue.clause });
    case 'column':
      return t('measurements.unknownColumn', { column: issue.column ?? '' });
    case 'units':
      return issue.suggestion
        ? t('measurements.units', { column: issue.column ?? '', suggestion: issue.suggestion })
        : t('measurements.unitsNoSuggestion', { column: issue.column ?? '' });
    case 'length':
      return t('measurements.tooLong', { max: MAX_FILTER_LENGTH });
    case 'clauses':
      return t('measurements.tooManyClauses', { max: MAX_CLAUSES });
  }
}
