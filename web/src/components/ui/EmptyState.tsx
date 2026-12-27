import type { ReactNode } from "react";
import { Inbox } from "lucide-react";

export interface EmptyStateProps {
  title: string;
  description: string;
  icon?: ReactNode;
  action?: ReactNode;
}

export function EmptyState({
  title,
  description,
  icon,
  action,
}: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center rounded-card border border-border bg-surface px-6 py-10 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-control border border-border bg-background text-muted">
        {icon ?? <Inbox className="h-6 w-6" aria-hidden="true" />}
      </div>
      <h3 className="mt-4 text-base font-semibold text-text text-balance">
        {title}
      </h3>
      <p className="mt-1 max-w-md text-sm text-muted text-pretty">
        {description}
      </p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
