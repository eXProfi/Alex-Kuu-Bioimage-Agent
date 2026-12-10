/**
 * Menu button following the WAI-ARIA menu pattern: the trigger opens a menu
 * whose items take focus; arrows, Home and End move, Escape closes and returns
 * focus to the trigger; Tab, focus moving elsewhere or a click outside closes.
 */

import { type ReactElement, type ReactNode, useCallback, useEffect, useId, useRef, useState } from 'react';

export interface MenuTriggerProps {
  id: string;
  buttonRef: React.RefObject<HTMLButtonElement | null>;
  'aria-haspopup': 'menu';
  'aria-expanded': boolean;
  'aria-controls': string;
  onClick: () => void;
  onKeyDown: (e: React.KeyboardEvent<HTMLButtonElement>) => void;
}

interface MenuProps {
  label: string;
  trigger: (props: MenuTriggerProps) => ReactElement;
  children: (close: () => void) => ReactNode;
  align?: 'left' | 'right';
  className?: string;
}

const ITEM_SELECTOR = '[role="menuitem"],[role="menuitemcheckbox"],[role="menuitemradio"]';

export function Menu({ label, trigger, children, align = 'right', className }: MenuProps) {
  const [open, setOpen] = useState(false);
  const triggerId = useId();
  const menuId = useId();
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const focusTarget = useRef<'first' | 'last'>('first');

  const items = useCallback(
    () => (menuRef.current ? Array.from(menuRef.current.querySelectorAll<HTMLElement>(ITEM_SELECTOR)) : []),
    [],
  );

  // Closing with focus return is a state change; the effect below moves focus after the commit,
  // so `close` can be handed to item renderers without touching refs during render.
  const [focusReturns, setFocusReturns] = useState(0);
  const close = useCallback((restoreFocus = true) => {
    setOpen(false);
    if (restoreFocus) setFocusReturns((n) => n + 1);
  }, []);

  useEffect(() => {
    if (focusReturns > 0) buttonRef.current?.focus();
  }, [focusReturns]);

  useEffect(() => {
    if (!open) return;
    const list = items();
    const target = focusTarget.current === 'last' ? list[list.length - 1] : list[0];
    target?.focus();
    const onPointer = (e: PointerEvent) => {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', onPointer);
    return () => document.removeEventListener('pointerdown', onPointer);
  }, [open, items]);

  const onMenuKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const list = items();
    const index = list.indexOf(document.activeElement as HTMLElement);
    const move = (next: number) => {
      e.preventDefault();
      list[(next + list.length) % list.length]?.focus();
    };
    switch (e.key) {
      case 'ArrowDown':
        move(index + 1);
        break;
      case 'ArrowUp':
        move(index - 1);
        break;
      case 'Home':
        move(0);
        break;
      case 'End':
        move(list.length - 1);
        break;
      case 'Escape':
        e.preventDefault();
        e.stopPropagation();
        close();
        break;
      case 'Tab':
        setOpen(false);
        break;
      default:
        break;
    }
  };

  const triggerProps: MenuTriggerProps = {
    id: triggerId,
    buttonRef,
    'aria-haspopup': 'menu',
    'aria-expanded': open,
    'aria-controls': menuId,
    onClick: () => {
      focusTarget.current = 'first';
      setOpen((v) => !v);
    },
    onKeyDown: (e) => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        focusTarget.current = e.key === 'ArrowUp' ? 'last' : 'first';
        setOpen(true);
      }
    },
  };

  return (
    <div
      className={`menu-wrap${className ? ` ${className}` : ''}`}
      ref={wrapperRef}
      onBlur={(e) => {
        // Focus moving to another control (Tab, a shortcut such as Ctrl+K) closes the menu.
        const next = e.relatedTarget as Node | null;
        if (open && next && !wrapperRef.current?.contains(next)) setOpen(false);
      }}
    >
      {trigger(triggerProps)}
      <div
        ref={menuRef}
        id={menuId}
        role="menu"
        aria-label={label}
        aria-labelledby={triggerId}
        className={`menu menu-${align}`}
        hidden={!open}
        onKeyDown={onMenuKeyDown}
      >
        {open ? children(close) : null}
      </div>
    </div>
  );
}

interface MenuItemProps {
  children: ReactNode;
  icon?: ReactNode;
  detail?: ReactNode;
  onSelect?: () => void;
  href?: string;
  download?: string;
  disabledReason?: string | null;
  role?: 'menuitem' | 'menuitemcheckbox' | 'menuitemradio';
  checked?: boolean;
  close: () => void;
}

export function MenuItem({ children, icon, detail, onSelect, href, download, disabledReason, role = 'menuitem', checked, close }: MenuItemProps) {
  const disabled = Boolean(disabledReason);
  const content = (
    <>
      <span className="menu-icon" aria-hidden="true">
        {icon}
      </span>
      <span className="menu-text">
        <span>{children}</span>
        {disabled ? <span className="menu-detail">{disabledReason}</span> : detail ? <span className="menu-detail">{detail}</span> : null}
      </span>
    </>
  );
  if (href && !disabled) {
    return (
      <a role={role} tabIndex={-1} className="menu-item" href={href} download={download} onClick={() => close()}>
        {content}
      </a>
    );
  }
  const activate = () => {
    if (disabled) return;
    onSelect?.();
    // A command or a single choice closes the menu; a checkbox stays open for further toggles.
    if (role !== 'menuitemcheckbox') close();
  };
  return (
    <div
      role={role}
      tabIndex={-1}
      className="menu-item"
      aria-disabled={disabled || undefined}
      aria-checked={role === 'menuitem' ? undefined : Boolean(checked)}
      onClick={activate}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          activate();
        }
      }}
    >
      {content}
    </div>
  );
}

export function MenuGroupLabel({ children }: { children: ReactNode }) {
  return (
    <div className="menu-group-label" role="presentation">
      {children}
    </div>
  );
}

export function MenuSeparator() {
  return <div role="separator" className="menu-separator" />;
}
