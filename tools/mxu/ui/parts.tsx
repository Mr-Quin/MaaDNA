import type { ReactNode } from 'react';
import clsx from 'clsx';
import { ChevronDown, X, type LucideIcon } from 'lucide-react';
import { ICON, openPanel } from './ui';

export function Switch({
  on,
  label,
  disabled,
  onChange,
}: {
  on: boolean;
  label: string;
  disabled?: boolean;
  onChange: () => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      className="sw"
      onClick={(e) => {
        e.stopPropagation();
        onChange();
      }}
    />
  );
}

export function IconButton({
  icon: Icon,
  label,
  className,
  disabled,
  onClick,
}: {
  icon: LucideIcon;
  label: string;
  className?: string;
  disabled?: boolean;
  onClick: (e: React.MouseEvent<HTMLButtonElement>) => void;
}) {
  return (
    <button
      type="button"
      className={clsx('ib', className)}
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={(e) => {
        e.stopPropagation();
        onClick(e);
      }}
    >
      <Icon {...ICON} />
    </button>
  );
}

export function PageHead({
  title,
  about,
  children,
}: {
  title: string;
  about?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="head sticky">
      <div className="row">
        <h1 className="grow">{title}</h1>
        {children}
      </div>
      {about && <p className="s dim">{about}</p>}
    </div>
  );
}

/** 列表中的一行：名称、说明，右边是控件 */
export function Row({
  title,
  about,
  children,
}: {
  title: string;
  about?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="item">
      <span className="grow">
        <b>{title}</b>
        {about && <p className="s dim">{about}</p>}
      </span>
      {children}
    </div>
  );
}

export function PanelHead({ title }: { title: string }) {
  return (
    <header>
      <h2 className="grow">{title}</h2>
      <IconButton icon={X} label="关闭" onClick={() => openPanel(undefined)} />
    </header>
  );
}

export function Select({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
}) {
  return (
    <span className="select">
      <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      <ChevronDown {...ICON} />
    </span>
  );
}
