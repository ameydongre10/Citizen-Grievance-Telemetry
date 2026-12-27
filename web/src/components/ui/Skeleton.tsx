export interface SkeletonProps {
  className?: string;
  lines?: number;
}

export function Skeleton({ className = "h-4 w-full", lines = 1 }: SkeletonProps) {
  if (lines <= 1) {
    return (
      <div
        aria-hidden="true"
        className={`animate-pulse rounded-control bg-border ${className}`}
      />
    );
  }

  return (
    <div className="space-y-2" aria-hidden="true">
      {Array.from({ length: lines }).map((_, idx) => (
        <div
          key={idx}
          className={`animate-pulse rounded-control bg-border ${
            idx === lines - 1 ? "h-4 w-3/4" : className
          }`}
        />
      ))}
    </div>
  );
}
