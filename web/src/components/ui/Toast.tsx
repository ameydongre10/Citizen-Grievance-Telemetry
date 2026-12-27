import { AlertTriangle, CheckCircle2, Info, X, XCircle } from "lucide-react";

export type ToastTone = "info" | "success" | "warning" | "error";

export interface ToastProps {
  tone: ToastTone;
  title: string;
  message?: string;
  onDismiss?: () => void;
}

const TONE_MAP: Record<ToastTone, { border: string; iconColor: string }> = {
  info: { border: "border-status-info", iconColor: "text-status-info" },
  success: { border: "border-status-green", iconColor: "text-status-green" },
  warning: { border: "border-status-amber", iconColor: "text-status-amber" },
  error: { border: "border-status-red", iconColor: "text-status-red" },
};

function ToastIcon({ tone, className }: { tone: ToastTone; className: string }) {
  switch (tone) {
    case "success":
      return <CheckCircle2 className={className} aria-hidden="true" />;
    case "warning":
      return <AlertTriangle className={className} aria-hidden="true" />;
    case "error":
      return <XCircle className={className} aria-hidden="true" />;
    default:
      return <Info className={className} aria-hidden="true" />;
  }
}

export function Toast({ tone, title, message, onDismiss }: ToastProps) {
  const styles = TONE_MAP[tone];

  return (
    <div
      role="status"
      aria-live="polite"
      className={`flex items-start gap-3 rounded-control border bg-surface p-4 shadow-soft ${styles.border}`}
    >
      <ToastIcon
        tone={tone}
        className={`mt-0.5 h-5 w-5 shrink-0 ${styles.iconColor}`}
      />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold text-text">{title}</p>
        {message && (
          <p className="mt-0.5 text-sm text-muted text-pretty">{message}</p>
        )}
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss notification"
          className="inline-flex min-h-[44px] min-w-[44px] -my-2 -mr-2 items-center justify-center rounded-control text-muted transition-colors hover:bg-background hover:text-text focus-visible:outline-2 focus-visible:outline-primary"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
