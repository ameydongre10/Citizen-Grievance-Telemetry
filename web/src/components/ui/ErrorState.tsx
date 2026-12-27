import { AlertOctagon, RefreshCw } from "lucide-react";
import { Button } from "./Button";

export interface ErrorStateProps {
  title: string;
  message: string;
  code?: string;
  onRetry?: () => void;
  retryLabel?: string;
}

export function ErrorState({
  title,
  message,
  code,
  onRetry,
  retryLabel = "Try Again",
}: ErrorStateProps) {
  return (
    <div
      role="alert"
      className="rounded-card border border-status-red bg-surface p-5"
    >
      <div className="flex items-start gap-3">
        <AlertOctagon
          className="mt-0.5 h-5 w-5 shrink-0 text-status-red"
          aria-hidden="true"
        />
        <div className="min-w-0 flex-1">
          <h3 className="text-base font-semibold text-status-red">{title}</h3>
          <p className="mt-1 text-sm text-text text-pretty">{message}</p>
          {code && (
            <p className="mt-1 font-mono text-sm text-muted">Code: {code}</p>
          )}
          {onRetry && (
            <div className="mt-4">
              <Button
                variant="secondary"
                onClick={onRetry}
                leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
              >
                {retryLabel}
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
