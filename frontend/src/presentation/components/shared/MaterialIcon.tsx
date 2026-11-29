// SPDX-License-Identifier: AGPL-3.0-only

export function MaterialIcon({ name, className = "" }: { name: string; className?: string }) {
  return (
    <span aria-hidden="true" className={`material-symbols-outlined select-none leading-none ${className}`}>
      {name}
    </span>
  );
}
