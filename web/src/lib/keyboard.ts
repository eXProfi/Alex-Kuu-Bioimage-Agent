/** Keyboard helpers shared by tab shortcuts. */

/** True when the target is a control that Enter, Space, Delete or Backspace operate (a button, link, tab, option…). */
export function isControlTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  return (
    target.closest(
      'button,a[href],input,select,textarea,summary,[role="button"],[role="link"],[role="tab"],[role="option"],[role="menuitem"],[role="checkbox"],[role="switch"],[role="radio"],[role="slider"],[role="spinbutton"]',
    ) !== null
  );
}

/** True when a key press belongs to a text field, a select or an open menu or dialog, not to a tab shortcut. */
export function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  if (target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement) return true;
  if (target instanceof HTMLInputElement) return !['range', 'checkbox', 'radio', 'button'].includes(target.type);
  return target.closest('[role="menu"],[role="dialog"]') !== null;
}
