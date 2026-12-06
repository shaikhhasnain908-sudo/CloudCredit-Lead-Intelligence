import { Cloud } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type {
  CloudProvider,
  CrawlerRunStatus,
  LeadScore,
  LeadStatus,
  Platform,
} from "@/lib/types";

export function ScoreBadge({ score, className }: { score: LeadScore; className?: string }) {
  if (score === "HOT") {
    return (
      <Badge
        className={cn(
          "border-red-500/25 bg-red-500/10 font-semibold text-red-700 dark:border-red-400/45 dark:bg-red-500/20 dark:text-red-200",
          className
        )}
      >
        <span className="h-1.5 w-1.5 rounded-full bg-red-600 dark:bg-red-300" aria-hidden="true" />
        HOT
      </Badge>
    );
  }
  if (score === "WARM") {
    return (
      <Badge
        className={cn(
          "border-amber-500/25 bg-amber-500/10 font-semibold text-amber-800 dark:border-amber-400/45 dark:bg-amber-500/20 dark:text-amber-100",
          className
        )}
      >
        <span
          className="h-1.5 w-1.5 rounded-full bg-amber-600 dark:bg-amber-300"
          aria-hidden="true"
        />
        WARM
      </Badge>
    );
  }
  return (
    <Badge
      className={cn(
        "border-blue-500/25 bg-blue-500/10 font-semibold text-blue-700 dark:border-blue-400/45 dark:bg-blue-500/20 dark:text-blue-200",
        className
      )}
    >
      <span
        className="h-1.5 w-1.5 rounded-full bg-blue-600 dark:bg-blue-300"
        aria-hidden="true"
      />
      COLD
    </Badge>
  );
}

export function CloudBadge({
  provider,
  className,
}: {
  provider: CloudProvider;
  className?: string;
}) {
  const styles: Record<CloudProvider, string> = {
    AWS: "border-orange-500/25 bg-orange-500/10 text-amber-800 dark:border-orange-400/45 dark:bg-orange-500/20 dark:text-amber-200",
    GCP: "border-blue-500/25 bg-blue-500/10 text-blue-700 dark:border-blue-400/45 dark:bg-blue-500/20 dark:text-blue-200",
    AZURE:
      "border-sky-500/25 bg-sky-500/10 text-sky-800 dark:border-sky-400/45 dark:bg-sky-500/20 dark:text-sky-200",
  };
  return (
    <Badge className={cn("font-mono text-[11px]", styles[provider], className)}>
      <Cloud className="h-2.5 w-2.5 shrink-0 opacity-80" aria-hidden="true" />
      {provider}
    </Badge>
  );
}

export function CloudBadgesList({ providers }: { providers: CloudProvider[] }) {
  return (
    <div className="flex flex-wrap items-center gap-1">
      {providers.map((provider) => (
        <CloudBadge key={provider} provider={provider} />
      ))}
    </div>
  );
}

export function PlatformIcon({
  platform,
  showLabel = false,
  className,
}: {
  platform: Platform;
  showLabel?: boolean;
  className?: string;
}) {
  const labelMap: Record<Platform, string> = {
    LINKEDIN: "LinkedIn",
    REDDIT: "Reddit",
    QUORA: "Quora",
  };

  return (
    <span className={cn("inline-flex items-center gap-2 text-xs font-medium", className)}>
      {platform === "LINKEDIN" && (
        <span
          aria-hidden="true"
          className="inline-flex h-6 w-6 items-center justify-center rounded-lg border border-border/80 bg-muted/80 text-[#0A66C2] dark:text-sky-300"
        >
          <svg viewBox="0 0 24 24" className="h-3.5 w-3.5 fill-current">
            <path d="M19 3A2 2 0 0 1 21 5V19A2 2 0 0 1 19 21H5A2 2 0 0 1 3 19V5A2 2 0 0 1 5 3H19M18.5 18.5V13.2A3.26 3.26 0 0 0 15.24 9.94C14.39 9.94 13.4 10.46 12.92 11.24V10.13H10.13V18.5H12.92V13.57C12.92 12.8 13.54 12.17 14.31 12.17A1.4 1.4 0 0 1 15.71 13.57V18.5H18.5M6.88 8.56A1.68 1.68 0 0 0 8.56 6.88C8.56 5.95 7.81 5.19 6.88 5.19A1.69 1.69 0 0 0 5.19 6.88C5.19 7.81 5.95 8.56 6.88 8.56M8.27 18.5V10.13H5.5V18.5H8.27Z" />
          </svg>
        </span>
      )}
      {platform === "REDDIT" && (
        <span
          aria-hidden="true"
          className="inline-flex h-6 w-6 items-center justify-center rounded-lg border border-border/80 bg-muted/80 text-[#D93A00] dark:text-orange-300"
        >
          <svg viewBox="0 0 24 24" className="h-3.5 w-3.5 fill-current">
            <path d="M14.5 15.41C13.84 16.07 12.57 16.12 12 16.12C11.43 16.12 10.16 16.07 9.5 15.41C9.3 15.21 8.98 15.21 8.79 15.41C8.59 15.61 8.59 15.92 8.79 16.12C9.68 17 11.34 17.12 12 17.12C12.66 17.12 14.32 17 15.21 16.12C15.41 15.92 15.41 15.61 15.21 15.41C15.02 15.21 14.7 15.21 14.5 15.41M9.67 11.5A1.17 1.17 0 1 0 10.84 12.67A1.17 1.17 0 0 0 9.67 11.5M14.33 11.5A1.17 1.17 0 1 0 15.5 12.67A1.17 1.17 0 0 0 14.33 11.5M22 12A10 10 0 0 1 12 22A10 10 0 0 1 2 12A10 10 0 0 1 12 2A10 10 0 0 1 22 12M18.67 12C18.67 11.17 18 10.5 17.17 10.5C16.77 10.5 16.41 10.66 16.14 10.92C15.13 10.19 13.75 9.72 12.22 9.67L12.89 6.53L15.07 7A1.05 1.05 0 1 0 15.27 6L12.69 5.45C12.43 5.39 12.16 5.56 12.1 5.83L11.35 9.35C9.79 9.4 8.39 9.87 7.36 10.61C7.09 10.35 6.73 10.19 6.33 10.19C5.5 10.19 4.83 10.86 4.83 11.69C4.83 12.3 5.19 12.82 5.71 13.06C5.69 13.24 5.67 13.43 5.67 13.62C5.67 16.04 8.5 18 12 18C15.5 18 18.33 16.04 18.33 13.62C18.33 13.44 18.31 13.26 18.29 13.08C18.53 12.8 18.67 12.42 18.67 12Z" />
          </svg>
        </span>
      )}
      {platform === "QUORA" && (
        <span
          aria-hidden="true"
          className="inline-flex h-6 w-6 items-center justify-center rounded-lg border border-border/80 bg-muted/80 text-[11px] font-bold text-[#B92B27] dark:text-rose-300"
        >
          Q
        </span>
      )}
      {showLabel ? (
        <span className="text-foreground">{labelMap[platform]}</span>
      ) : (
        <span className="sr-only">{labelMap[platform]}</span>
      )}
    </span>
  );
}

export function StatusBadge({ status, className }: { status: LeadStatus; className?: string }) {
  const styles: Record<LeadStatus, string> = {
    NEW: "border-primary/25 bg-[var(--brand-primary-soft)] text-primary dark:border-teal-400/45 dark:text-teal-200",
    CONTACTED: "border-sky-500/25 bg-sky-500/10 text-sky-800 dark:border-sky-400/45 dark:bg-sky-500/20 dark:text-sky-200",
    QUALIFIED:
      "border-emerald-500/25 bg-emerald-500/10 text-emerald-800 dark:border-emerald-400/45 dark:bg-emerald-500/20 dark:text-emerald-200",
    DISCARDED:
      "border-slate-400/35 bg-slate-500/10 text-slate-700 dark:border-slate-400/45 dark:bg-slate-500/20 dark:text-slate-200",
  };
  return <Badge className={cn(styles[status], className)}>{status}</Badge>;
}

export function CrawlerRunStatusBadge({ status }: { status: CrawlerRunStatus }) {
  const styles: Record<CrawlerRunStatus, string> = {
    SUCCESS:
      "border-emerald-500/25 bg-emerald-500/10 text-emerald-800 dark:border-emerald-400/45 dark:bg-emerald-500/20 dark:text-emerald-200",
    COMPLETED:
      "border-emerald-500/25 bg-emerald-500/10 text-emerald-800 dark:border-emerald-400/45 dark:bg-emerald-500/20 dark:text-emerald-200",
    RUNNING:
      "border-primary/30 bg-[var(--brand-primary-soft)] text-primary dark:border-teal-400/45 dark:text-teal-200",
    PENDING:
      "border-slate-400/30 bg-slate-500/10 text-slate-700 dark:border-slate-400/40 dark:bg-slate-500/20 dark:text-slate-200",
    PARTIAL:
      "border-amber-500/25 bg-amber-500/10 text-amber-800 dark:border-amber-400/45 dark:bg-amber-500/20 dark:text-amber-100",
    SKIPPED:
      "border-amber-500/25 bg-amber-500/10 text-amber-800 dark:border-amber-400/45 dark:bg-amber-500/20 dark:text-amber-100",
    FAILED:
      "border-red-500/25 bg-red-500/10 text-red-700 dark:border-red-400/45 dark:bg-red-500/20 dark:text-red-200",
  };
  return (
    <Badge className={styles[status]}>
      {status === "RUNNING" && (
        <span className="h-1.5 w-1.5 rounded-full bg-primary animate-pulse" aria-hidden="true" />
      )}
      {status}
    </Badge>
  );
}
