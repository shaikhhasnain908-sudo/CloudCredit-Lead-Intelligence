import { ArrowDownRight, ArrowUpRight, type LucideIcon } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

interface KpiCardProps {
  title: string;
  value: string | number;
  subtitle?: string;
  delta?: string;
  deltaTone?: "positive" | "negative" | "neutral";
  icon: LucideIcon;
  accentClassName?: string;
  isLoading?: boolean;
}

export function KpiCard({
  title,
  value,
  subtitle,
  delta,
  deltaTone = "neutral",
  icon: Icon,
  accentClassName = "text-primary bg-primary/10 dark:text-indigo-300",
  isLoading = false,
}: KpiCardProps) {
  if (isLoading) {
    return (
      <Card className="p-5">
        <div className="flex items-center justify-between">
          <Skeleton className="h-4 w-24" />
          <Skeleton className="h-8 w-8 rounded-lg" />
        </div>
        <Skeleton className="mt-3 h-8 w-20" />
        <Skeleton className="mt-2 h-3 w-32" />
      </Card>
    );
  }

  return (
    <Card className="min-w-0 p-4 transition-colors hover:border-primary/40 sm:p-5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
          {title}
        </span>
        <span
          className={cn(
            "inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg",
            accentClassName
          )}
        >
          <Icon className="h-4 w-4" aria-hidden="true" />
        </span>
      </div>
      <div className="mt-2.5 flex flex-wrap items-baseline justify-between gap-1.5">
        <span className="tabular-nums text-2xl font-semibold tracking-tight text-foreground">
          {value}
        </span>
        {delta && (
          <span
            className={cn(
              "inline-flex items-center gap-0.5 whitespace-nowrap rounded-md px-1.5 py-0.5 text-[11px] font-medium tabular-nums",
              deltaTone === "positive" &&
                "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
              deltaTone === "negative" && "bg-rose-500/10 text-rose-700 dark:text-rose-300",
              deltaTone === "neutral" && "bg-muted text-muted-foreground"
            )}
          >
            {deltaTone === "positive" && <ArrowUpRight className="h-3 w-3" aria-hidden="true" />}
            {deltaTone === "negative" && (
              <ArrowDownRight className="h-3 w-3" aria-hidden="true" />
            )}
            {delta}
          </span>
        )}
      </div>
      {subtitle && <p className="mt-1.5 truncate text-xs text-muted-foreground">{subtitle}</p>}
    </Card>
  );
}
