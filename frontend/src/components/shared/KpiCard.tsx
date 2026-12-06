"use client";

import { ArrowDownRight, ArrowUpRight, type LucideIcon } from "lucide-react";
import { m } from "framer-motion";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { MOTION_TRANSITION_FAST, useCountUp } from "@/lib/motion";
import { cn } from "@/lib/utils";

interface KpiCardProps {
  title: string;
  value: string | number;
  subtitle?: string;
  delta?: string;
  deltaTone?: "positive" | "negative" | "neutral";
  icon: LucideIcon;
  accentClassName?: string;
  topAccentClassName?: string;
  sparkline?: number[];
  isLoading?: boolean;
}

function MiniSparkline({ values }: { values: number[] }) {
  if (!values || values.length < 2) return null;
  const max = Math.max(...values, 1);
  const min = Math.min(...values, 0);
  const span = Math.max(max - min, 1);
  const width = 52;
  const height = 18;
  const points = values
    .map((v, idx) => {
      const x = (idx / (values.length - 1)) * width;
      const y = height - ((v - min) / span) * (height - 4) - 2;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="h-[18px] w-[52px] shrink-0 text-primary/70 dark:text-teal-400/75"
      aria-hidden="true"
    >
      <polyline
        fill="none"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={points}
      />
    </svg>
  );
}

export function KpiCard({
  title,
  value,
  subtitle,
  delta,
  deltaTone = "neutral",
  icon: Icon,
  accentClassName = "bg-[var(--brand-primary-soft)] text-primary dark:text-teal-300",
  topAccentClassName = "from-primary/80 via-teal-500/60 to-transparent",
  sparkline,
  isLoading = false,
}: KpiCardProps) {
  const numericValue = typeof value === "number" ? value : null;
  const animatedCount = useCountUp(numericValue ?? 0);
  const renderedValue = numericValue !== null ? animatedCount.toLocaleString() : value;

  if (isLoading) {
    return (
      <Card className="p-5">
        <div className="flex items-center justify-between">
          <Skeleton className="h-4 w-24" />
          <Skeleton className="h-8 w-8 rounded-[10px]" />
        </div>
        <Skeleton className="mt-3 h-8 w-20" />
        <Skeleton className="mt-2 h-3 w-32" />
      </Card>
    );
  }

  return (
    <m.div
      initial={{ opacity: 0.96, y: 4 }}
      animate={{ opacity: 1, y: 0 }}
      transition={MOTION_TRANSITION_FAST}
      className="min-w-0"
    >
      <Card className="group relative min-w-0 overflow-hidden p-4 transition-all duration-200 hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-card-hover dark:hover:border-teal-400/50 sm:p-5">
        <span
          aria-hidden="true"
          className={cn(
            "pointer-events-none absolute inset-x-0 top-0 h-[2.5px] bg-gradient-to-r opacity-75 transition-opacity group-hover:opacity-100",
            topAccentClassName
          )}
        />
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            {title}
          </span>
          <span
            className={cn(
              "inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] transition-transform duration-200 group-hover:scale-105",
              accentClassName
            )}
          >
            <Icon className="h-4 w-4" aria-hidden="true" />
          </span>
        </div>
        <div className="mt-2.5 flex flex-wrap items-baseline justify-between gap-1.5">
          <span className="tabular-nums text-[26px] font-semibold leading-none tracking-tight text-foreground">
            {renderedValue}
          </span>
          {delta ? (
            <span
              className={cn(
                "inline-flex items-center gap-0.5 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums",
                deltaTone === "positive" &&
                  "bg-emerald-500/12 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300",
                deltaTone === "negative" &&
                  "bg-rose-500/12 text-rose-800 dark:bg-rose-500/15 dark:text-rose-300",
                deltaTone === "neutral" && "bg-muted text-muted-foreground"
              )}
            >
              {deltaTone === "positive" && <ArrowUpRight className="h-3 w-3" aria-hidden="true" />}
              {deltaTone === "negative" && (
                <ArrowDownRight className="h-3 w-3" aria-hidden="true" />
              )}
              {delta}
            </span>
          ) : (
            sparkline && <MiniSparkline values={sparkline} />
          )}
        </div>
        {subtitle && <p className="mt-2 truncate text-xs text-muted-foreground">{subtitle}</p>}
      </Card>
    </m.div>
  );
}
