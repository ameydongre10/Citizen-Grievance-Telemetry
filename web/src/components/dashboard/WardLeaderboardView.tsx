"use client";

import { Award, HelpCircle, Info } from "lucide-react";
import {
  Card,
  EmptyState,
  ErrorState,
  Skeleton,
  StatusBadge,
} from "@/components/ui";
import type { WardLeaderboardEntry } from "@/lib/types";

export interface WardLeaderboardViewProps {
  entries: WardLeaderboardEntry[];
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}

function HeaderTooltip({
  label,
  formula,
}: {
  label: string;
  formula: string;
}) {
  return (
    <span className="inline-flex items-center gap-1">
      <span>{label}</span>
      <span
        tabIndex={0}
        title={formula}
        aria-label={`${label} formula: ${formula}`}
        className="group relative inline-flex cursor-help items-center rounded text-muted hover:text-text focus-visible:outline-2 focus-visible:outline-primary"
      >
        <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
        <span
          role="tooltip"
          className="pointer-events-none absolute right-0 top-full z-20 mt-1.5 hidden w-64 rounded-control border border-border bg-navy p-2.5 text-left text-xs font-normal leading-snug text-white shadow-soft group-hover:block group-focus:block"
        >
          {formula}
        </span>
      </span>
    </span>
  );
}

function formatMetric(value: number | null, suffix = "%"): string {
  if (value === null || value === undefined) return "—";
  return `${value.toFixed(1)}${suffix}`;
}

export function WardLeaderboardView({
  entries,
  loading,
  error,
  onRetry,
}: WardLeaderboardViewProps) {
  if (loading) {
    return (
      <div className="space-y-3" aria-busy="true">
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (error) {
    return (
      <ErrorState
        title="Could not load ward leaderboard"
        message={error}
        onRetry={onRetry}
      />
    );
  }

  if (entries.length === 0) {
    return (
      <EmptyState
        title="No wards configured"
        description="Import ward polygons via GeoJSON or seed SAMPLE Kanpur wards to view leaderboard metrics."
      />
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold text-text text-balance">
            Ward Leaderboard (Last 30 Days)
          </h2>
          <p className="text-sm text-muted">
            Wards with fewer than 5 incidents show &ldquo;Not enough data&rdquo; and are excluded from best/worst rankings. Missing factors are never treated as 0 or 100.
          </p>
        </div>
      </div>

      <div className="w-full overflow-x-auto rounded-card border border-border bg-surface shadow-soft">
        <table className="w-full border-collapse text-left text-sm">
          <caption className="sr-only">
            30-day municipal ward performance leaderboard with speed, compliance, verification pass rate, and false closure rate
          </caption>
          <thead className="border-b border-border bg-background text-muted">
            <tr>
              <th scope="col" className="px-4 py-3 font-semibold">
                Rank
              </th>
              <th scope="col" className="px-4 py-3 font-semibold">
                Ward
              </th>
              <th scope="col" className="px-4 py-3 text-right font-semibold">
                <HeaderTooltip
                  label="Score"
                  formula="0.30 × speed + 0.35 × SLA compliance + 0.35 × verification pass rate − min(30, 5 × fake closures), clamped 0–100 (reweighted over available factors)."
                />
              </th>
              <th scope="col" className="px-4 py-3 text-right font-semibold">
                <HeaderTooltip
                  label="Speed"
                  formula="Average of max(0, 1 − elapsed / (2 × SLA)) × 100 across resolved items."
                />
              </th>
              <th scope="col" className="px-4 py-3 text-right font-semibold">
                <HeaderTooltip
                  label="Compliance"
                  formula="Resolved within SLA / (Resolved + Open breached) × 100."
                />
              </th>
              <th scope="col" className="px-4 py-3 text-right font-semibold">
                <HeaderTooltip
                  label="Pass Rate"
                  formula="Verified closed / (Verified closed + Reopened) × 100."
                />
              </th>
              <th scope="col" className="px-4 py-3 text-right font-semibold">
                <HeaderTooltip
                  label="False Closure Rate"
                  formula="Fake closures (reopens) ÷ total 30-day items × 100. Penalty subtracts min(30, 5 × fake closures)."
                />
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {entries.map((entry) => {
              const isRanked = entry.rank !== null && entry.score !== null;
              return (
                <tr key={entry.ward.id} className="hover:bg-background/60">
                  <td className="whitespace-nowrap px-4 py-3 font-semibold tabular-nums text-text">
                    {isRanked ? (
                      <span className="inline-flex items-center gap-1.5">
                        <Award
                          className={`h-4 w-4 ${
                            entry.rank === 1 ? "text-primary" : "text-muted"
                          }`}
                          aria-hidden="true"
                        />
                        <span>#{entry.rank}</span>
                      </span>
                    ) : (
                      <span className="text-muted">Unranked</span>
                    )}
                  </td>

                  <td className="px-4 py-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-text">
                        {entry.ward.name}
                      </span>
                      {entry.ward.is_sample && (
                        <StatusBadge tone="amber" label="SAMPLE" />
                      )}
                    </div>
                    <p className="mt-0.5 text-xs text-muted tabular-nums">
                      {entry.ward.code} · {entry.total_items} item
                      {entry.total_items === 1 ? "" : "s"} (30d)
                    </p>
                  </td>

                  <td className="whitespace-nowrap px-4 py-3 text-right tabular-nums">
                    {isRanked ? (
                      <span className="text-base font-bold text-text">
                        {entry.score!.toFixed(1)}
                      </span>
                    ) : (
                      <StatusBadge
                        tone="neutral"
                        label={entry.display_label}
                        className="whitespace-nowrap"
                      />
                    )}
                  </td>

                  <td className="whitespace-nowrap px-4 py-3 text-right font-medium tabular-nums text-text">
                    {formatMetric(entry.speed_score)}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-right font-medium tabular-nums text-text">
                    {formatMetric(entry.sla_compliance_score)}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-right font-medium tabular-nums text-text">
                    {formatMetric(entry.verification_pass_rate_score)}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-right font-medium tabular-nums text-text">
                    {entry.false_closure_rate !== null ? (
                      <span>
                        {entry.false_closure_rate.toFixed(1)}%{" "}
                        <span className="text-xs text-muted">
                          ({entry.fake_closures})
                        </span>
                      </span>
                    ) : (
                      <span className="text-muted">—</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Keyboard / screen-reader accessible formula legend */}
      <Card className="bg-background">
        <div className="flex items-start gap-2.5 text-xs text-muted">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          <div className="space-y-1">
            <p className="font-semibold text-text">
              Scoring Formulas (30-Day Window, Kanpur Civic Spec)
            </p>
            <p>
              <strong>Ward Score:</strong> 0.30 × Speed + 0.35 × Compliance + 0.35 × Verification Pass Rate − min(30, 5 × Fake Closures), clamped 0–100. Requires &gt;= 5 incidents; missing factors are omitted and remaining weights re-normalized.
            </p>
          </div>
        </div>
      </Card>
    </div>
  );
}
