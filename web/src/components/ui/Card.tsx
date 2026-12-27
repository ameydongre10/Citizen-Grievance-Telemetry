import type { HTMLAttributes, ReactNode } from "react";

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  title?: string;
  subtitle?: string;
  headerAction?: ReactNode;
  elevated?: boolean;
  padding?: "sm" | "md" | "lg";
}

const PADDING_CLASSES = {
  sm: "p-4",
  md: "p-5 sm:p-6",
  lg: "p-6 sm:p-8",
};

export function Card({
  title,
  subtitle,
  headerAction,
  elevated = true,
  padding = "md",
  className = "",
  children,
  ...rest
}: CardProps) {
  return (
    <section
      className={`rounded-card border border-border bg-surface ${
        elevated ? "shadow-soft" : ""
      } ${PADDING_CLASSES[padding]} ${className}`}
      {...rest}
    >
      {(title || subtitle || headerAction) && (
        <header className="mb-4 flex flex-col gap-2 border-b border-border pb-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            {title && (
              <h2 className="text-xl font-semibold text-text text-balance">
                {title}
              </h2>
            )}
            {subtitle && (
              <p className="mt-1 text-sm text-muted text-pretty">{subtitle}</p>
            )}
          </div>
          {headerAction && <div className="shrink-0">{headerAction}</div>}
        </header>
      )}
      {children}
    </section>
  );
}
