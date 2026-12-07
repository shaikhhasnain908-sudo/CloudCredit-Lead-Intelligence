"use client";

import React, { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { m } from "framer-motion";
import {
  Activity,
  Check,
  ChevronDown,
  ChevronRight,
  Clock,
  Edit3,
  KeyRound,
  Loader2,
  MoreVertical,
  Play,
  Plus,
  RefreshCw,
  Save,
  Tag,
  Trash2,
  X,
} from "lucide-react";
import { api } from "@/lib/api";
import { MOTION_SPRING_SNAPPY } from "@/lib/motion";
import type { CloudProvider, FetchMode, KeywordRead, Platform } from "@/lib/types";
import { cn, formatDateTime, formatRelativeTime } from "@/lib/utils";
import { LiveFetchConsole } from "@/components/crawler/LiveFetchConsole";
import {
  CloudBadge,
  CrawlerRunStatusBadge,
  PlatformIcon,
} from "@/components/shared/Badges";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState, ErrorState } from "@/components/shared/States";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetDescription,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";

const PLATFORMS: Platform[] = ["LINKEDIN", "QUORA", "REDDIT"];
const CLOUD_TAGS = ["AWS", "GCP", "AZURE", "GENERAL"] as const;
const PRESET_FREQUENCIES = [
  { value: "1h", shortLabel: "1h", label: "Hourly (every 1h)", ariaLabel: "Every 1h" },
  { value: "6h", shortLabel: "6h", label: "Every 6h", ariaLabel: "Every 6h" },
  { value: "12h", shortLabel: "12h", label: "Every 12h", ariaLabel: "Every 12h" },
  { value: "24h", shortLabel: "24h", label: "Daily (every 24h)", ariaLabel: "Every 24h" },
  { value: "custom", shortLabel: "Custom", label: "Custom cron expression", ariaLabel: "Custom cron" },
] as const;

const CRON_FIELD_REGEX = /^[\d*,/-]+$/;

function normalizePresetKey(freq: string): string {
  const lower = freq.trim().toLowerCase();
  if (lower === "1h" || lower === "hourly" || lower === "every 1h") return "1h";
  if (lower === "6h" || lower === "every 6h") return "6h";
  if (lower === "12h" || lower === "every 12h") return "12h";
  if (lower === "24h" || lower === "daily" || lower === "every 24h") return "24h";
  return "custom";
}

function validateAndDescribeCron(expr: string): { valid: boolean; preview: string } {
  const parts = expr.trim().split(/\s+/);
  if (parts.length !== 5 || parts.some((p) => !CRON_FIELD_REGEX.test(p))) {
    return {
      valid: false,
      preview: "Enter a 5-field cron expression (minute hour day month weekday), e.g. 0 */4 * * *",
    };
  }

  const [min, hour, dom, mon, dow] = parts;
  if (min.startsWith("*/") && hour === "*" && dom === "*" && mon === "*" && dow === "*") {
    return { valid: true, preview: `Runs every ${min.slice(2)} minute(s) (UTC)` };
  }
  if (/^\d+$/.test(min) && hour.startsWith("*/") && dom === "*" && mon === "*" && dow === "*") {
    return {
      valid: true,
      preview: `Runs every ${hour.slice(2)} hours at minute :${min.padStart(2, "0")} (UTC)`,
    };
  }
  if (/^\d+$/.test(min) && /^\d+$/.test(hour) && dom === "*" && mon === "*" && dow === "*") {
    return {
      valid: true,
      preview: `Runs daily at ${hour.padStart(2, "0")}:${min.padStart(2, "0")} UTC`,
    };
  }
  return { valid: true, preview: `Valid 5-field UTC cron schedule (${expr.trim()})` };
}

function formatDuration(startedAt: string, finishedAt: string | null): string {
  if (!finishedAt) return "Running...";
  const ms = new Date(finishedAt).getTime() - new Date(startedAt).getTime();
  if (Number.isNaN(ms) || ms < 0) return "—";
  if (ms < 1000) return `${ms}ms`;
  const secs = Math.round(ms / 100) / 10;
  return `${secs}s`;
}

function SwitchToggle({
  checked,
  onCheckedChange,
  label,
  disabled = false,
}: {
  checked: boolean;
  onCheckedChange: (next: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onCheckedChange(!checked)}
      className="group relative inline-flex min-h-[44px] min-w-[44px] shrink-0 cursor-pointer items-center justify-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50 md:h-5 md:w-9 md:min-h-0 md:min-w-0"
    >
      <span
        className={cn(
          "inline-flex h-6 w-11 shrink-0 items-center rounded-full border border-transparent transition-colors md:h-5 md:w-9",
          checked ? "bg-primary" : "bg-muted-foreground/30 dark:bg-slate-700"
        )}
      >
        <span
          className={cn(
            "pointer-events-none block h-5 w-5 rounded-full bg-white shadow-sm transition-transform md:h-4 md:w-4",
            checked ? "translate-x-5 md:translate-x-4" : "translate-x-0.5"
          )}
        />
      </span>
    </button>
  );
}

function ScopeSelector({
  value,
  onChange,
}: {
  value: string[];
  onChange: (next: string[]) => void;
}) {
  const isAll = value.includes("ALL");
  const toggleScope = (scope: string) => {
    if (scope === "ALL") {
      onChange(["ALL"]);
      return;
    }
    const withoutAll = value.filter((v) => v !== "ALL");
    const exists = withoutAll.includes(scope);
    const updated = exists
      ? withoutAll.filter((v) => v !== scope)
      : [...withoutAll, scope];
    onChange(updated.length === 0 || updated.length === 3 ? ["ALL"] : updated);
  };

  return (
    <div className="flex flex-wrap items-center gap-1">
      <button
        type="button"
        onClick={() => toggleScope("ALL")}
        className={cn(
          "min-h-[44px] min-w-[44px] rounded-[10px] border px-2.5 py-1 text-xs font-medium transition-colors md:min-h-0 md:min-w-0 md:px-2.5 md:py-1 md:text-[11px]",
          isAll
            ? "border-primary/35 bg-[var(--brand-primary-soft)] font-semibold text-primary dark:text-teal-300"
            : "border-border bg-card text-muted-foreground hover:text-foreground"
        )}
      >
        ALL
      </button>
      {PLATFORMS.map((p) => {
        const selected = !isAll && value.includes(p);
        return (
          <button
            key={p}
            type="button"
            onClick={() => toggleScope(p)}
            className={cn(
              "min-h-[44px] min-w-[44px] rounded-[10px] border px-2.5 py-1 text-xs font-medium transition-colors md:min-h-0 md:min-w-0 md:px-2.5 md:py-1 md:text-[11px]",
              selected
                ? "border-primary/35 bg-[var(--brand-primary-soft)] font-semibold text-primary dark:text-teal-300"
                : "border-border bg-card text-muted-foreground hover:text-foreground"
            )}
          >
            {p}
          </button>
        );
      })}
    </div>
  );
}

export default function CrawlerSettingsPage() {
  const queryClient = useQueryClient();
  const { toast } = useToast();

  // Schedule & platform form state
  const [freqPreset, setFreqPreset] = useState<string>("6h");
  const [customCron, setCustomCron] = useState<string>("0 */6 * * *");
  const [enabledPlatforms, setEnabledPlatforms] = useState<Record<string, boolean>>({
    LINKEDIN: true,
    QUORA: true,
    REDDIT: true,
  });
  const [maxPosts, setMaxPosts] = useState<number>(50);
  const [fetchMode, setFetchMode] = useState<FetchMode>("auto");
  const [runScope, setRunScope] = useState<"ALL" | Platform>("ALL");

  // Add keyword state
  const [newTerm, setNewTerm] = useState("");
  const [newCloudTag, setNewCloudTag] = useState<string>("AWS");
  const [newScope, setNewScope] = useState<string[]>(["ALL"]);
  const [keywordFormError, setKeywordFormError] = useState<string | null>(null);
  const [addKeywordSheetOpen, setAddKeywordSheetOpen] = useState(false);

  // Inline keyword edit state
  const [editingKeywordId, setEditingKeywordId] = useState<number | null>(null);
  const [editTerm, setEditTerm] = useState("");
  const [editCloudTag, setEditCloudTag] = useState<string>("AWS");
  const [editScope, setEditScope] = useState<string[]>(["ALL"]);

  // Delete confirmation & run history pagination/expansion
  const [deleteTarget, setDeleteTarget] = useState<KeywordRead | null>(null);
  const [runsPage, setRunsPage] = useState(0);
  const [expandedRunIds, setExpandedRunIds] = useState<Record<number, boolean>>({});
  const runsLimit = 10;

  const connectorsHealthQuery = useQuery({
    queryKey: ["connectors-health"],
    queryFn: () => api.getConnectorsHealth(false),
  });

  const probeConnectorsMutation = useMutation({
    mutationFn: () => api.getConnectorsHealth(true),
    onSuccess: (res) => {
      queryClient.setQueryData(["connectors-health"], res);
      toast({
        title: "Connector health check complete",
        description: `Verified ${res.connectors.length} system, LLM, and social crawler connectors.`,
        variant: "success",
      });
    },
    onError: (err) => {
      toast({
        title: "Connector probe failed",
        description: err instanceof Error ? err.message : "Could not check connectors",
        variant: "error",
      });
    },
  });

  const settingsQuery = useQuery({
    queryKey: ["crawler-settings"],
    queryFn: () => api.getCrawlerSettings(),
  });

  const statusQuery = useQuery({
    queryKey: ["crawler-status"],
    queryFn: () => api.getCrawlerStatus(),
    refetchInterval: (query) =>
      query.state.data?.status === "running" ? 2000 : 15000,
  });

  const isCrawlerRunning = statusQuery.data?.status === "running";

  const runsQuery = useQuery({
    queryKey: ["crawler-runs", { limit: runsLimit, offset: runsPage * runsLimit }],
    queryFn: () => api.getCrawlerRuns(runsLimit, runsPage * runsLimit),
    refetchInterval: isCrawlerRunning ? 2000 : 15000,
  });

  useEffect(() => {
    if (!settingsQuery.data) return;
    const s = settingsQuery.data;
    const preset = normalizePresetKey(s.frequency);
    setFreqPreset(preset);
    if (preset === "custom") {
      setCustomCron(s.frequency);
    }
    setEnabledPlatforms({
      LINKEDIN: s.enabled_platforms.LINKEDIN ?? true,
      QUORA: s.enabled_platforms.QUORA ?? true,
      REDDIT: s.enabled_platforms.REDDIT ?? true,
    });
    setFetchMode(s.fetch_mode ?? "auto");
    setMaxPosts(s.max_posts_per_run);
  }, [settingsQuery.data]);

  const effectiveFrequency = freqPreset === "custom" ? customCron.trim() : freqPreset;
  const cronValidation = useMemo(
    () =>
      freqPreset === "custom"
        ? validateAndDescribeCron(customCron)
        : {
            valid: true,
            preview:
              PRESET_FREQUENCIES.find((p) => p.value === freqPreset)?.label ??
              `Every ${freqPreset}`,
          },
    [customCron, freqPreset]
  );

  const saveSettingsMutation = useMutation({
    mutationFn: () => {
      if (!cronValidation.valid) {
        throw new Error(cronValidation.preview);
      }
      if (!Number.isFinite(maxPosts) || maxPosts < 1 || maxPosts > 500) {
        throw new Error("Max posts per run must be between 1 and 500.");
      }
      return api.updateCrawlerSettings({
        frequency: effectiveFrequency,
        enabled_platforms: enabledPlatforms,
        fetch_mode: fetchMode,
        max_posts_per_run: maxPosts,
      });
    },
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["crawler-settings"] });
      queryClient.invalidateQueries({ queryKey: ["crawler-status"] });
      toast({
        title: "Crawler settings saved",
        description: updated.next_run_at
          ? `Schedule applied (${updated.frequency}). Next run: ${formatDateTime(updated.next_run_at)}.`
          : `Schedule updated (${updated.frequency}).`,
        variant: "success",
      });
    },
    onError: (err) => {
      toast({
        title: "Could not save settings",
        description: err instanceof Error ? err.message : "Validation failed",
        variant: "error",
      });
    },
  });

  const runCrawlerMutation = useMutation({
    mutationFn: () =>
      api.triggerCrawlerRun(runScope === "ALL" ? undefined : [runScope]),
    onSuccess: (runs) => {
      const created = runs.reduce((sum, r) => sum + r.leads_created, 0);
      const dupes = runs.reduce((sum, r) => sum + r.duplicates_skipped, 0);
      toast({
        title: "Crawler run finished",
        description: `Created ${created} new leads and skipped ${dupes} duplicates across ${runs.length} platform(s).`,
        variant: "success",
      });
      queryClient.invalidateQueries({ queryKey: ["crawler-status"] });
      queryClient.invalidateQueries({ queryKey: ["crawler-runs"] });
      queryClient.invalidateQueries({ queryKey: ["crawler-settings"] });
      queryClient.invalidateQueries({ queryKey: ["stats"] });
      queryClient.invalidateQueries({ queryKey: ["leads"] });
    },
    onError: (err) => {
      toast({
        title: "Manual crawl failed",
        description: err instanceof Error ? err.message : "Could not run crawler",
        variant: "error",
      });
    },
  });

  const addKeywordMutation = useMutation({
    mutationFn: () =>
      api.createKeyword({
        term: newTerm.trim(),
        cloud_tag: newCloudTag,
        platform_scope: newScope,
        is_active: true,
      }),
    onSuccess: (created) => {
      setNewTerm("");
      setKeywordFormError(null);
      setAddKeywordSheetOpen(false);
      queryClient.invalidateQueries({ queryKey: ["crawler-settings"] });
      queryClient.invalidateQueries({ queryKey: ["keywords"] });
      toast({
        title: "Keyword added",
        description: `"${created.term}" is now active for future crawler runs.`,
        variant: "success",
      });
    },
    onError: (err) => {
      const msg = err instanceof Error ? err.message : "Could not add keyword";
      setKeywordFormError(msg);
      toast({ title: "Could not add keyword", description: msg, variant: "error" });
    },
  });

  const updateKeywordMutation = useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: number;
      payload: {
        term?: string;
        cloud_tag?: string;
        platform_scope?: string[];
        is_active?: boolean;
      };
    }) => api.updateKeyword(id, payload),
    onSuccess: (updated) => {
      setEditingKeywordId(null);
      queryClient.invalidateQueries({ queryKey: ["crawler-settings"] });
      queryClient.invalidateQueries({ queryKey: ["keywords"] });
      toast({
        title: "Keyword updated",
        description: `"${updated.term}" (${updated.is_active ? "enabled" : "disabled"}) saved.`,
        variant: "success",
      });
    },
    onError: (err) => {
      toast({
        title: "Keyword update failed",
        description: err instanceof Error ? err.message : "Unknown error",
        variant: "error",
      });
    },
  });

  const deleteKeywordMutation = useMutation({
    mutationFn: (id: number) => api.deleteKeyword(id),
    onSuccess: () => {
      setDeleteTarget(null);
      queryClient.invalidateQueries({ queryKey: ["crawler-settings"] });
      queryClient.invalidateQueries({ queryKey: ["keywords"] });
      toast({
        title: "Keyword deleted",
        description: "Removed keyword from active crawler configuration.",
        variant: "success",
      });
    },
    onError: (err) => {
      toast({
        title: "Delete failed",
        description: err instanceof Error ? err.message : "Could not delete keyword",
        variant: "error",
      });
    },
  });

  const handleAddKeyword = (e: React.FormEvent) => {
    e.preventDefault();
    setKeywordFormError(null);
    const cleaned = newTerm.trim().replace(/\s+/g, " ");
    if (cleaned.length < 2) {
      setKeywordFormError("Keyword term must be at least 2 characters.");
      return;
    }
    const duplicate = (settingsQuery.data?.keywords ?? []).some(
      (k) => k.term.toLowerCase() === cleaned.toLowerCase()
    );
    if (duplicate) {
      setKeywordFormError(`Keyword "${cleaned}" already exists.`);
      return;
    }
    addKeywordMutation.mutate();
  };

  const startInlineEdit = (kw: KeywordRead) => {
    setEditingKeywordId(kw.id);
    setEditTerm(kw.term);
    setEditCloudTag(kw.cloud_tag);
    setEditScope(kw.platform_scope?.length ? kw.platform_scope : ["ALL"]);
  };

  const saveInlineEdit = (id: number) => {
    const cleaned = editTerm.trim().replace(/\s+/g, " ");
    if (cleaned.length < 2) {
      toast({
        title: "Invalid keyword",
        description: "Keyword term must be at least 2 characters.",
        variant: "error",
      });
      return;
    }
    const duplicate = (settingsQuery.data?.keywords ?? []).some(
      (k) => k.id !== id && k.term.toLowerCase() === cleaned.toLowerCase()
    );
    if (duplicate) {
      toast({
        title: "Duplicate keyword",
        description: `Keyword "${cleaned}" already exists.`,
        variant: "error",
      });
      return;
    }
    updateKeywordMutation.mutate({
      id,
      payload: {
        term: cleaned,
        cloud_tag: editCloudTag,
        platform_scope: editScope,
      },
    });
  };

  if (settingsQuery.isError || (!settingsQuery.isLoading && !settingsQuery.data)) {
    return (
      <ErrorState
        description={
          settingsQuery.error instanceof Error
            ? settingsQuery.error.message
            : "Failed to load crawler settings."
        }
        onRetry={() => settingsQuery.refetch()}
      />
    );
  }

  const data = settingsQuery.data;
  const runsTotal = runsQuery.data?.total ?? 0;
  const totalRunPages = Math.max(1, Math.ceil(runsTotal / runsLimit));

  return (
    <div className="space-y-6">
      {/* Page Header & Run Control */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-semibold tracking-tight text-foreground">
              Crawler Settings
            </h1>
            <Badge
              className={
                isCrawlerRunning || runCrawlerMutation.isPending
                  ? "border-emerald-500/30 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                  : "border-border bg-muted text-muted-foreground"
              }
            >
              <Activity className="h-3 w-3" aria-hidden="true" />
              {isCrawlerRunning || runCrawlerMutation.isPending ? "Running" : "Idle"}
            </Badge>
            {settingsQuery.isLoading ? (
              <Skeleton className="h-5 w-20 rounded-full" />
            ) : (
              <>
                {data?.demo_mode ? (
                  <Badge className="border-primary/25 bg-[var(--brand-primary-soft)] text-primary dark:text-teal-300">
                    DEMO_MODE
                  </Badge>
                ) : (
                  <Badge className="border-emerald-500/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300">
                    LIVE FETCHING
                  </Badge>
                )}
                {data?.llm_mode && (
                  <Badge className="border-border bg-muted/70 text-muted-foreground">
                    {data.llm_mode === "api_key"
                      ? "AI: LLM Key"
                      : data.llm_mode === "heuristic_fallback"
                        ? "AI: Heuristic Ready"
                        : "AI: Demo"}
                  </Badge>
                )}
              </>
            )}
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            Manage tracked cloud-credit keywords, crawl cadence, platform toggles, and manual runs.
          </p>
        </div>

        <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
          <select
            aria-label="Select target platforms for manual run"
            value={runScope}
            onChange={(e) => setRunScope(e.target.value as "ALL" | Platform)}
            disabled={settingsQuery.isLoading}
            className="min-h-[44px] w-full rounded-[10px] border border-input bg-card px-3 text-base text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60 sm:w-auto md:min-h-0 md:h-9 md:text-sm"
          >
            <option value="ALL">All Enabled Platforms</option>
            <option value="LINKEDIN">LinkedIn only</option>
            <option value="QUORA">Quora only</option>
            <option value="REDDIT">Reddit only</option>
          </select>

          <Button
            type="button"
            size="sm"
            disabled={settingsQuery.isLoading || isCrawlerRunning || runCrawlerMutation.isPending}
            onClick={() => runCrawlerMutation.mutate()}
            className="min-h-[44px] w-full sm:w-auto md:min-h-0 md:h-9"
          >
            {isCrawlerRunning || runCrawlerMutation.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin md:h-3.5 md:w-3.5" aria-hidden="true" />
            ) : (
              <Play className="h-4 w-4 md:h-3.5 md:w-3.5" aria-hidden="true" />
            )}
            {isCrawlerRunning || runCrawlerMutation.isPending
              ? "Running crawler..."
              : "Run crawler now"}
          </Button>
        </div>
      </div>

      {(isCrawlerRunning || runCrawlerMutation.isPending) && (
        <div className="overflow-hidden rounded-xl border border-primary/30 bg-[var(--brand-primary-soft)]/50 px-4 py-3">
          <div className="flex items-center justify-between gap-2 text-xs font-medium text-primary dark:text-teal-200">
            <span className="inline-flex items-center gap-2">
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              Discovery pass active — collecting and qualifying new cloud credit posts...
            </span>
          </div>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-primary/15">
            <div className="shimmer-surface h-full w-2/3 rounded-full bg-primary" />
          </div>
        </div>
      )}

      {settingsQuery.isLoading || !data ? (
        <>
          <div className="grid gap-4 lg:grid-cols-12">
            <Skeleton className="h-[340px] rounded-xl lg:col-span-6" />
            <Skeleton className="h-[340px] rounded-xl lg:col-span-6" />
          </div>
          <Skeleton className="h-[420px] rounded-xl" />
        </>
      ) : (
        <>
          <LiveFetchConsole
            effectiveMode={data.effective_fetch_mode ?? (data.demo_mode ? "demo" : "live")}
            platformStatus={data.platform_status}
            targetPlatforms={runScope === "ALL" ? undefined : [runScope]}
          />

      {/* Schedule + Per-Platform Toggles */}
      <div className="grid gap-4 lg:grid-cols-12">
        <Card className="min-w-0 lg:col-span-6">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Clock className="h-4 w-4 text-primary dark:text-teal-400" aria-hidden="true" />
              Search Frequency & Limits
            </CardTitle>
            <CardDescription>
              Updates apply immediately to APScheduler with no server restart
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div>
              <span
                id="fetch-mode-label"
                className="mb-1.5 block text-xs font-medium text-foreground"
              >
                Discovery Source Mode
              </span>
              <div
                role="radiogroup"
                aria-labelledby="fetch-mode-label"
                className="grid grid-cols-3 gap-1 rounded-[10px] border border-border/80 bg-muted/60 p-1"
              >
                {[
                  { value: "auto" as FetchMode, label: "Auto (Env)" },
                  { value: "live" as FetchMode, label: "Live Public Web" },
                  { value: "demo" as FetchMode, label: "Demo Simulation" },
                ].map((opt) => {
                  const active = fetchMode === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      onClick={() => setFetchMode(opt.value)}
                      className={cn(
                        "flex min-h-[44px] items-center justify-center rounded-lg px-2 text-xs font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:min-h-0 md:h-8",
                        active
                          ? "border border-primary/25 bg-card text-primary shadow-xs dark:text-teal-200"
                          : "text-muted-foreground hover:text-foreground"
                      )}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </div>
            <div>
              <span
                id="crawl-frequency-label"
                className="mb-1.5 block text-xs font-medium text-foreground"
              >
                Search Frequency
              </span>
              <div
                id="crawl-frequency-select"
                role="radiogroup"
                aria-labelledby="crawl-frequency-label"
                className="grid grid-cols-5 gap-1 rounded-[10px] border border-border/80 bg-muted/60 p-1"
              >
                {PRESET_FREQUENCIES.map((item) => {
                  const active = freqPreset === item.value;
                  return (
                    <button
                      key={item.value}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      aria-label={item.ariaLabel}
                      title={item.label}
                      onClick={() => setFreqPreset(item.value)}
                      className={cn(
                        "relative flex min-h-[44px] items-center justify-center rounded-lg px-1.5 text-xs font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:min-h-0 md:h-8",
                        active
                          ? "text-primary dark:text-teal-200"
                          : "text-muted-foreground hover:text-foreground"
                      )}
                    >
                      {active && (
                        <m.span
                          layoutId="crawl-frequency-pill"
                          transition={MOTION_SPRING_SNAPPY}
                          className="absolute inset-0 rounded-lg border border-primary/25 bg-card shadow-xs"
                        />
                      )}
                      <span className="relative z-10">{item.shortLabel}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            {freqPreset === "custom" && (
              <div>
                <label
                  htmlFor="custom-cron-input"
                  className="mb-1.5 block text-xs font-medium text-foreground"
                >
                  Custom 5-Field Cron Expression (UTC)
                </label>
                <Input
                  id="custom-cron-input"
                  value={customCron}
                  onChange={(e) => setCustomCron(e.target.value)}
                  placeholder="0 */4 * * *"
                  className="font-mono"
                />
              </div>
            )}

            <div
              className={cn(
                "rounded-lg border px-3 py-2 text-xs",
                cronValidation.valid
                  ? "border-border bg-muted/40 text-muted-foreground"
                  : "border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-rose-300"
              )}
            >
              {cronValidation.preview}
            </div>

            <div>
              <label
                htmlFor="max-posts-input"
                className="mb-1.5 block text-xs font-medium text-foreground"
              >
                Max Posts Per Run (per platform)
              </label>
              <Input
                id="max-posts-input"
                type="number"
                min={1}
                max={500}
                value={maxPosts}
                onChange={(e) => setMaxPosts(Number(e.target.value))}
              />
            </div>

            <div className="grid grid-cols-1 gap-3 rounded-lg border border-border bg-muted/30 p-3 text-xs sm:grid-cols-2">
              <div>
                <div className="text-muted-foreground">Last Run</div>
                <div className="mt-0.5 font-medium text-foreground">
                  {formatDateTime(statusQuery.data?.last_run_at ?? data.last_run_at)}
                </div>
              </div>
              <div>
                <div className="text-muted-foreground">Next Scheduled Run</div>
                <div className="mt-0.5 font-medium text-foreground">
                  {data.next_run_at
                    ? `${formatDateTime(data.next_run_at)} (${formatRelativeTime(data.next_run_at)})`
                    : "Not scheduled"}
                </div>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="min-w-0 lg:col-span-6">
          <CardHeader>
            <CardTitle>Platform Connectors</CardTitle>
            <CardDescription>
              Enable or pause discovery per platform; hints reflect active env credentials
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {PLATFORMS.map((platform) => {
              const enabled = enabledPlatforms[platform] ?? true;
              const capability = data.platform_status?.[platform];
              return (
                <div
                  key={platform}
                  className="flex items-start justify-between gap-4 rounded-xl border border-border/80 bg-muted/25 p-3.5 transition-colors hover:border-primary/30"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        aria-hidden="true"
                        className={cn(
                          "h-2 w-2 shrink-0 rounded-full",
                          enabled ? "bg-emerald-500" : "bg-slate-400"
                        )}
                      />
                      <PlatformIcon platform={platform} showLabel />
                      {capability && (
                        <>
                          <Badge
                            className={cn(
                              "text-[10px] uppercase",
                              capability.mode === "live"
                                ? "border-emerald-500/25 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300"
                                : capability.mode === "demo"
                                  ? "border-primary/25 bg-[var(--brand-primary-soft)] text-primary dark:text-teal-300"
                                  : "border-amber-500/25 bg-amber-500/10 text-amber-800 dark:text-amber-300"
                            )}
                          >
                            {capability.mode}
                          </Badge>
                          {capability.source_engine && (
                            <span className="rounded-md bg-background/90 px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground">
                              {capability.source_engine.replace(/_/g, " ")}
                            </span>
                          )}
                        </>
                      )}
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {capability?.hint ?? "Ready"}
                    </p>
                  </div>
                  <SwitchToggle
                    checked={enabled}
                    label={`Enable ${platform} crawler`}
                    onCheckedChange={(next) =>
                      setEnabledPlatforms((prev) => ({ ...prev, [platform]: next }))
                    }
                  />
                </div>
              );
            })}

            <div className="hidden items-center justify-end pt-2 md:flex">
              <Button
                type="button"
                disabled={!cronValidation.valid || saveSettingsMutation.isPending}
                onClick={() => saveSettingsMutation.mutate()}
              >
                <Save className="h-4 w-4" aria-hidden="true" />
                {saveSettingsMutation.isPending ? "Saving..." : "Save settings"}
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* API Keys & Connectors Health Diagnostics */}
      <Card className="min-w-0">
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle className="flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-primary dark:text-teal-400" aria-hidden="true" />
              API Keys &amp; Connector Diagnostics
            </CardTitle>
            <CardDescription>
              Live status of database, JWT auth, AI extraction models, and social discovery feeds
            </CardDescription>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={probeConnectorsMutation.isPending}
            onClick={() => probeConnectorsMutation.mutate()}
            className="min-h-[44px] w-full sm:w-auto md:min-h-0 md:h-9"
          >
            {probeConnectorsMutation.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {probeConnectorsMutation.isPending ? "Testing live..." : "Test All Connectors"}
          </Button>
        </CardHeader>
        <CardContent>
          {connectorsHealthQuery.isLoading ? (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {Array.from({ length: 6 }).map((_, i) => (
                <Skeleton key={i} className="h-24 rounded-xl" />
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {(connectorsHealthQuery.data?.connectors ?? []).map((conn) => (
                <div
                  key={conn.name}
                  className="flex flex-col justify-between gap-2 rounded-xl border border-border/80 bg-muted/25 p-3.5 text-xs dark:border-white/[0.08] dark:bg-white/[0.025]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">{conn.name}</span>
                    <Badge
                      className={cn(
                        "text-[10px] uppercase",
                        conn.status === "working"
                          ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300"
                          : conn.status === "fallback_active" && conn.category === "llm"
                            ? "border-primary/30 bg-[var(--brand-primary-soft)] text-primary dark:text-teal-300"
                            : "border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-300"
                      )}
                    >
                      {conn.status === "working"
                        ? "Working"
                        : conn.status === "fallback_active"
                          ? conn.category === "crawler"
                            ? "RSS Limited · Key Needed"
                            : "Zero-Key Ready"
                          : conn.status === "key_missing"
                            ? "Key Optional"
                            : "Degraded"}
                    </Badge>
                  </div>
                  <p className="text-muted-foreground">{conn.detail}</p>
                  <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                    <span>Engine: {conn.engine}</span>
                    {conn.latency_ms !== null && (
                      <span className="tabular-nums">{conn.latency_ms}ms</span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Keyword Management */}
      <Card className="min-w-0">
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle className="flex items-center gap-2">
              <Tag className="h-4 w-4 text-primary dark:text-teal-400" aria-hidden="true" />
              Keyword Engine ({data.keywords.length})
            </CardTitle>
            <CardDescription>
              Crawlers load active keywords from the database at the start of every run
            </CardDescription>
          </div>
          <Button
            type="button"
            size="sm"
            onClick={() => {
              setKeywordFormError(null);
              setAddKeywordSheetOpen(true);
            }}
            className="w-full sm:w-auto md:hidden"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add keyword
          </Button>
        </CardHeader>
        <CardContent className="space-y-4">
          {/* Desktop / Tablet inline form */}
          <form
            onSubmit={handleAddKeyword}
            className="hidden gap-3 rounded-xl border border-border bg-muted/30 p-3.5 md:grid md:grid-cols-12 md:items-end"
          >
            <div className="md:col-span-7 xl:col-span-3">
              <label
                htmlFor="new-keyword-term"
                className="mb-1 block text-xs font-medium text-foreground"
              >
                Keyword Phrase
              </label>
              <Input
                id="new-keyword-term"
                placeholder='e.g. "Vertex AI startup credits"'
                value={newTerm}
                onChange={(e) => {
                  setNewTerm(e.target.value);
                  if (keywordFormError) setKeywordFormError(null);
                }}
              />
            </div>

            <div className="md:col-span-5 xl:col-span-2">
              <label
                htmlFor="new-keyword-cloud"
                className="mb-1 block text-xs font-medium text-foreground"
              >
                Cloud Tag
              </label>
              <select
                id="new-keyword-cloud"
                value={newCloudTag}
                onChange={(e) => setNewCloudTag(e.target.value)}
                className="flex min-h-[44px] w-full rounded-lg border border-input bg-background px-2.5 text-base text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:min-h-0 md:h-9 md:text-sm"
              >
                {CLOUD_TAGS.map((tag) => (
                  <option key={tag} value={tag}>
                    {tag}
                  </option>
                ))}
              </select>
            </div>

            <div className="md:col-span-7 xl:col-span-4">
              <div className="mb-1 text-xs font-medium text-foreground">Platform Scope</div>
              <ScopeSelector value={newScope} onChange={setNewScope} />
            </div>

            <div className="md:col-span-5 xl:col-span-3">
              <Button
                type="submit"
                className="w-full"
                disabled={addKeywordMutation.isPending}
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
                {addKeywordMutation.isPending ? "Adding..." : "Add Keyword"}
              </Button>
            </div>

            {keywordFormError && (
              <div
                role="alert"
                className="text-xs font-medium text-rose-700 dark:text-rose-300 md:col-span-12"
              >
                {keywordFormError}
              </div>
            )}
          </form>

          {data.keywords.length === 0 ? (
            <EmptyState
              title="No keywords configured"
              description="Add at least one cloud-credit keyword above so the crawler knows what to discover."
            />
          ) : (
            <>
              {/* Mobile Keywords Card List */}
              <div className="space-y-3 md:hidden">
                {data.keywords.map((kw) => {
                  const isEditing = editingKeywordId === kw.id;
                  return (
                    <div
                      key={kw.id}
                      className="rounded-xl border border-border bg-muted/15 p-3.5"
                    >
                      {isEditing ? (
                        <div className="space-y-3">
                          <div>
                            <label className="mb-1 block text-xs font-medium text-foreground">
                              Keyword Phrase
                            </label>
                            <Input
                              aria-label="Edit keyword term"
                              value={editTerm}
                              onChange={(e) => setEditTerm(e.target.value)}
                            />
                          </div>
                          <div>
                            <label className="mb-1 block text-xs font-medium text-foreground">
                              Cloud Tag
                            </label>
                            <select
                              aria-label="Edit cloud tag"
                              value={editCloudTag}
                              onChange={(e) => setEditCloudTag(e.target.value)}
                              className="flex min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-base text-foreground"
                            >
                              {CLOUD_TAGS.map((tag) => (
                                <option key={tag} value={tag}>
                                  {tag}
                                </option>
                              ))}
                            </select>
                          </div>
                          <div>
                            <div className="mb-1 text-xs font-medium text-foreground">
                              Platform Scope
                            </div>
                            <ScopeSelector value={editScope} onChange={setEditScope} />
                          </div>
                          <div className="flex items-center justify-end gap-2 pt-1">
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              onClick={() => setEditingKeywordId(null)}
                            >
                              Cancel
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              disabled={updateKeywordMutation.isPending}
                              onClick={() => saveInlineEdit(kw.id)}
                            >
                              <Check className="h-4 w-4" aria-hidden="true" />
                              Save
                            </Button>
                          </div>
                        </div>
                      ) : (
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0 flex-1 space-y-2">
                            <div
                              className={cn(
                                "text-sm font-medium",
                                kw.is_active
                                  ? "text-foreground"
                                  : "text-muted-foreground line-through"
                              )}
                            >
                              {kw.term}
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              {kw.cloud_tag === "AWS" ||
                              kw.cloud_tag === "GCP" ||
                              kw.cloud_tag === "AZURE" ? (
                                <CloudBadge provider={kw.cloud_tag as CloudProvider} />
                              ) : (
                                <Badge className="border-border bg-muted text-muted-foreground">
                                  {kw.cloud_tag}
                                </Badge>
                              )}
                              {(kw.platform_scope || ["ALL"]).map((sc) => (
                                <Badge
                                  key={sc}
                                  className="border-border bg-background text-[11px] text-muted-foreground"
                                >
                                  {sc}
                                </Badge>
                              ))}
                            </div>
                          </div>

                          <div className="flex shrink-0 items-center gap-1">
                            <SwitchToggle
                              checked={kw.is_active}
                              label={`Toggle ${kw.term}`}
                              disabled={updateKeywordMutation.isPending}
                              onCheckedChange={(next) =>
                                updateKeywordMutation.mutate({
                                  id: kw.id,
                                  payload: { is_active: next },
                                })
                              }
                            />

                            <DropdownMenu>
                              <DropdownMenuTrigger asChild>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="icon"
                                  aria-label={`Actions for ${kw.term}`}
                                >
                                  <MoreVertical className="h-4 w-4" aria-hidden="true" />
                                </Button>
                              </DropdownMenuTrigger>
                              <DropdownMenuContent align="end">
                                <DropdownMenuItem onClick={() => startInlineEdit(kw)}>
                                  <Edit3 className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                                  <span>Edit keyword</span>
                                </DropdownMenuItem>
                                <DropdownMenuItem
                                  onClick={() => setDeleteTarget(kw)}
                                  className="text-rose-600 focus:text-rose-600 dark:text-rose-400"
                                >
                                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                                  <span>Delete keyword</span>
                                </DropdownMenuItem>
                              </DropdownMenuContent>
                            </DropdownMenu>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>

              {/* Tablet & Desktop Keywords Table */}
              <div
                tabIndex={0}
                role="region"
                aria-label="Tracked keywords table"
                className="hidden overflow-x-auto rounded-xl border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:block"
              >
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-border bg-muted/40 text-xs text-muted-foreground">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">Keyword Term</th>
                      <th className="px-4 py-2.5 font-medium">Cloud Tag</th>
                      <th className="px-4 py-2.5 font-medium">Platform Scope</th>
                      <th className="px-4 py-2.5 font-medium">Active</th>
                      <th className="px-4 py-2.5 text-right font-medium">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {data.keywords.map((kw) => {
                      const isEditing = editingKeywordId === kw.id;
                      return (
                        <tr key={kw.id} className="hover:bg-muted/25">
                          <td className="px-4 py-2.5">
                            {isEditing ? (
                              <Input
                                aria-label="Edit keyword term"
                                value={editTerm}
                                onChange={(e) => setEditTerm(e.target.value)}
                                className="min-h-[44px] text-base md:min-h-0 md:h-8 md:text-sm"
                              />
                            ) : (
                              <span
                                className={cn(
                                  "font-medium",
                                  kw.is_active
                                    ? "text-foreground"
                                    : "text-muted-foreground line-through"
                                )}
                              >
                                {kw.term}
                              </span>
                            )}
                          </td>
                          <td className="px-4 py-2.5">
                            {isEditing ? (
                              <select
                                aria-label="Edit cloud tag"
                                value={editCloudTag}
                                onChange={(e) => setEditCloudTag(e.target.value)}
                                className="min-h-[44px] rounded-md border border-input bg-background px-2 text-base text-foreground md:min-h-0 md:h-8 md:text-xs"
                              >
                                {CLOUD_TAGS.map((tag) => (
                                  <option key={tag} value={tag}>
                                    {tag}
                                  </option>
                                ))}
                              </select>
                            ) : kw.cloud_tag === "AWS" ||
                              kw.cloud_tag === "GCP" ||
                              kw.cloud_tag === "AZURE" ? (
                              <CloudBadge provider={kw.cloud_tag as CloudProvider} />
                            ) : (
                              <Badge className="border-border bg-muted text-muted-foreground">
                                {kw.cloud_tag}
                              </Badge>
                            )}
                          </td>
                          <td className="px-4 py-2.5">
                            {isEditing ? (
                              <ScopeSelector value={editScope} onChange={setEditScope} />
                            ) : (
                              <div className="flex flex-wrap gap-1">
                                {(kw.platform_scope || ["ALL"]).map((sc) => (
                                  <Badge
                                    key={sc}
                                    className="border-border bg-background text-[11px] text-muted-foreground"
                                  >
                                    {sc}
                                  </Badge>
                                ))}
                              </div>
                            )}
                          </td>
                          <td className="px-4 py-2.5">
                            <SwitchToggle
                              checked={kw.is_active}
                              label={`Toggle ${kw.term}`}
                              disabled={updateKeywordMutation.isPending}
                              onCheckedChange={(next) =>
                                updateKeywordMutation.mutate({
                                  id: kw.id,
                                  payload: { is_active: next },
                                })
                              }
                            />
                          </td>
                          <td className="px-4 py-2.5 text-right">
                            {isEditing ? (
                              <div className="inline-flex items-center gap-1">
                                <Button
                                  type="button"
                                  size="sm"
                                  aria-label="Save keyword edits"
                                  onClick={() => saveInlineEdit(kw.id)}
                                  disabled={updateKeywordMutation.isPending}
                                  className="min-h-[44px] px-3 text-xs md:min-h-0 md:h-7 md:px-2.5"
                                >
                                  <Check className="h-3.5 w-3.5" />
                                  Save
                                </Button>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="sm"
                                  aria-label="Cancel keyword edits"
                                  onClick={() => setEditingKeywordId(null)}
                                  className="min-h-[44px] min-w-[44px] px-2 text-xs md:min-h-0 md:min-w-0 md:h-7"
                                >
                                  <X className="h-3.5 w-3.5" />
                                </Button>
                              </div>
                            ) : (
                              <div className="inline-flex items-center gap-1">
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="icon"
                                  aria-label={`Edit ${kw.term}`}
                                  onClick={() => startInlineEdit(kw)}
                                  className="text-muted-foreground hover:text-foreground md:h-7 md:w-7"
                                >
                                  <Edit3 className="h-3.5 w-3.5" />
                                </Button>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="icon"
                                  aria-label={`Delete ${kw.term}`}
                                  onClick={() => setDeleteTarget(kw)}
                                  className="text-muted-foreground hover:text-rose-600 dark:hover:text-rose-400 md:h-7 md:w-7"
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </Button>
                              </div>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </CardContent>
      </Card>

      {/* Crawler Run History */}
      <Card className="min-w-0">
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle>Crawler Run History</CardTitle>
            <CardDescription>
              Auto-refreshes while runs are active; expand error rows for diagnostics
            </CardDescription>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => runsQuery.refetch()}
            className="min-h-[44px] text-xs md:min-h-0 md:h-8"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
        </CardHeader>
        <CardContent>
          {runsQuery.isLoading ? (
            <div className="space-y-2">
              {Array.from({ length: 5 }).map((_, i) => (
                <Skeleton key={i} className="h-11 w-full rounded-lg" />
              ))}
            </div>
          ) : runsQuery.isError ? (
            <ErrorState
              description="Unable to load crawler run history."
              onRetry={() => runsQuery.refetch()}
            />
          ) : (runsQuery.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              title="No crawler runs recorded"
              description="Click 'Run crawler now' above to start your first discovery run."
            />
          ) : (
            <div className="space-y-3">
              {/* Mobile Run History Card List */}
              <div className="space-y-2.5 md:hidden">
                {runsQuery.data?.items.map((run) => {
                  const hasError = Boolean(run.error_message);
                  const isExpanded = Boolean(expandedRunIds[run.id]);
                  return (
                    <div
                      key={run.id}
                      className="rounded-xl border border-border bg-muted/15 p-3.5 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-foreground">
                          {run.platform}
                        </span>
                        <CrawlerRunStatusBadge status={run.status} />
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-muted-foreground">
                        <span className="tabular-nums">{formatDateTime(run.started_at)}</span>
                        <span className="tabular-nums">
                          {formatDuration(run.started_at, run.finished_at)}
                        </span>
                      </div>
                      <div className="mt-2.5 grid grid-cols-5 gap-1.5 rounded-lg border border-border/70 bg-background/60 p-2 text-center">
                        <div>
                          <div className="text-[10px] text-muted-foreground">Fetched</div>
                          <div className="font-semibold tabular-nums text-foreground">
                            {run.posts_fetched}
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] text-muted-foreground">Filtered</div>
                          <div className="font-semibold tabular-nums text-foreground">
                            {run.filtered_out ?? 0}
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] text-muted-foreground">Old</div>
                          <div className="font-semibold tabular-nums text-foreground">
                            {run.dropped_old ?? 0}
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] text-muted-foreground">New</div>
                          <div className="font-semibold tabular-nums text-foreground">
                            {run.leads_created}
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] text-muted-foreground">Dupes</div>
                          <div className="font-semibold tabular-nums text-foreground">
                            {run.duplicates_skipped}
                          </div>
                        </div>
                      </div>
                      {hasError && (
                        <div className="mt-2.5">
                          <button
                            type="button"
                            aria-expanded={isExpanded}
                            onClick={() =>
                              setExpandedRunIds((prev) => ({
                                ...prev,
                                [run.id]: !prev[run.id],
                              }))
                            }
                            className="inline-flex min-h-[44px] w-full items-center justify-between rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 text-xs font-medium text-amber-700 dark:text-amber-300"
                          >
                            <span>Error details</span>
                            {isExpanded ? (
                              <ChevronDown className="h-4 w-4" />
                            ) : (
                              <ChevronRight className="h-4 w-4" />
                            )}
                          </button>
                          {isExpanded && (
                            <div className="mt-2 break-words rounded-lg bg-amber-500/5 p-2.5 font-mono text-[11px] text-amber-800 dark:text-amber-300">
                              {run.error_message}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>

              {/* Tablet & Desktop Run History Table */}
              <div
                tabIndex={0}
                role="region"
                aria-label="Crawler run history table"
                className="hidden overflow-x-auto rounded-xl border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:block"
              >
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border/80 bg-muted/55 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                    <tr>
                      <th className="px-3.5 py-3 font-semibold">Platform</th>
                      <th className="px-3.5 py-3 font-semibold">Started</th>
                      <th className="px-3.5 py-3 font-semibold">Finished</th>
                      <th className="px-3.5 py-3 font-semibold">Duration</th>
                      <th className="px-3.5 py-3 font-semibold">Status</th>
                      <th className="px-3.5 py-3 text-right font-semibold">Fetched</th>
                      <th className="px-3.5 py-3 text-right font-semibold">Filtered</th>
                      <th className="px-3.5 py-3 text-right font-semibold">Dropped (Old)</th>
                      <th className="px-3.5 py-3 text-right font-semibold">Created</th>
                      <th className="px-3.5 py-3 text-right font-semibold">Duplicates</th>
                      <th className="px-3.5 py-3 text-right font-semibold">Details</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {runsQuery.data?.items.map((run) => {
                      const hasError = Boolean(run.error_message);
                      const isExpanded = Boolean(expandedRunIds[run.id]);
                      return (
                        <React.Fragment key={run.id}>
                          <tr className="hover:bg-muted/25">
                            <td className="px-3.5 py-2.5 font-medium text-foreground">
                              {run.platform}
                            </td>
                            <td className="whitespace-nowrap px-3.5 py-2.5 tabular-nums text-muted-foreground">
                              {formatDateTime(run.started_at)}
                            </td>
                            <td className="whitespace-nowrap px-3.5 py-2.5 tabular-nums text-muted-foreground">
                              {run.finished_at ? formatDateTime(run.finished_at) : "—"}
                            </td>
                            <td className="whitespace-nowrap px-3.5 py-2.5 tabular-nums text-muted-foreground">
                              {formatDuration(run.started_at, run.finished_at)}
                            </td>
                            <td className="px-3.5 py-2.5">
                              <CrawlerRunStatusBadge status={run.status} />
                            </td>
                            <td className="px-3.5 py-2.5 text-right tabular-nums text-muted-foreground">
                              {run.posts_fetched}
                            </td>
                            <td className="px-3.5 py-2.5 text-right tabular-nums text-muted-foreground">
                              {run.filtered_out ?? 0}
                            </td>
                            <td className="px-3.5 py-2.5 text-right tabular-nums text-muted-foreground">
                              {run.dropped_old ?? 0}
                            </td>
                            <td className="px-3.5 py-2.5 text-right tabular-nums font-medium text-foreground">
                              {run.leads_created}
                            </td>
                            <td className="px-3.5 py-2.5 text-right tabular-nums text-muted-foreground">
                              {run.duplicates_skipped}
                            </td>
                            <td className="px-3.5 py-2.5 text-right">
                              {hasError ? (
                                <button
                                  type="button"
                                  aria-expanded={isExpanded}
                                  onClick={() =>
                                    setExpandedRunIds((prev) => ({
                                      ...prev,
                                      [run.id]: !prev[run.id],
                                    }))
                                  }
                                  className="inline-flex min-h-[44px] items-center gap-1 rounded px-2 py-1 text-xs font-medium text-amber-700 hover:bg-muted dark:text-amber-300 md:min-h-0 md:px-1.5 md:py-0.5 md:text-[11px]"
                                >
                                  {isExpanded ? (
                                    <ChevronDown className="h-3 w-3" />
                                  ) : (
                                    <ChevronRight className="h-3 w-3" />
                                  )}
                                  View
                                </button>
                              ) : (
                                <span className="text-muted-foreground">—</span>
                              )}
                            </td>
                          </tr>
                          {hasError && isExpanded && (
                            <tr className="bg-amber-500/5">
                              <td
                                colSpan={11}
                                className="px-4 py-2.5 font-mono text-[11px] text-amber-800 dark:text-amber-300"
                              >
                                {run.error_message}
                              </td>
                            </tr>
                          )}
                        </React.Fragment>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                <span className="tabular-nums">
                  Total {runsTotal} runs (page {runsPage + 1} of {totalRunPages})
                </span>
                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={runsPage <= 0}
                    onClick={() => setRunsPage((p) => Math.max(0, p - 1))}
                    className="min-h-[44px] text-xs md:min-h-0 md:h-7"
                  >
                    <span className="sm:hidden">Prev</span>
                    <span className="hidden sm:inline">Previous</span>
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={runsPage + 1 >= totalRunPages}
                    onClick={() => setRunsPage((p) => p + 1)}
                    className="min-h-[44px] text-xs md:min-h-0 md:h-7"
                  >
                    Next
                  </Button>
                </div>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Mobile Sticky Save Bar */}
      <div className="sticky bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-30 rounded-xl border border-border bg-card/95 p-3 shadow-xl backdrop-blur md:hidden">
        <Button
          type="button"
          className="w-full"
          disabled={!cronValidation.valid || saveSettingsMutation.isPending}
          onClick={() => saveSettingsMutation.mutate()}
        >
          <Save className="h-4 w-4" aria-hidden="true" />
          {saveSettingsMutation.isPending ? "Saving..." : "Save settings"}
        </Button>
      </div>

      {/* Mobile Add Keyword Bottom Sheet */}
      <Sheet open={addKeywordSheetOpen} onOpenChange={setAddKeywordSheetOpen}>
        <SheetContent side="bottom" hideCloseButton className="p-0">
          <div className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
            <div>
              <SheetTitle className="text-base font-semibold">Add Keyword</SheetTitle>
              <SheetDescription className="mt-0.5 text-xs text-muted-foreground">
                Tracked phrases take effect on the next crawler run
              </SheetDescription>
            </div>
            <SheetClose asChild>
              <Button type="button" variant="ghost" size="icon" aria-label="Close add keyword form">
                <X className="h-4 w-4" aria-hidden="true" />
              </Button>
            </SheetClose>
          </div>

          <form onSubmit={handleAddKeyword} className="space-y-4 px-5 py-4">
            <div>
              <label
                htmlFor="mobile-new-keyword-term"
                className="mb-1 block text-xs font-medium text-foreground"
              >
                Keyword Phrase
              </label>
              <Input
                id="mobile-new-keyword-term"
                placeholder='e.g. "Vertex AI startup credits"'
                value={newTerm}
                onChange={(e) => {
                  setNewTerm(e.target.value);
                  if (keywordFormError) setKeywordFormError(null);
                }}
              />
            </div>

            <div>
              <label
                htmlFor="mobile-new-keyword-cloud"
                className="mb-1 block text-xs font-medium text-foreground"
              >
                Cloud Tag
              </label>
              <select
                id="mobile-new-keyword-cloud"
                value={newCloudTag}
                onChange={(e) => setNewCloudTag(e.target.value)}
                className="flex min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-base text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {CLOUD_TAGS.map((tag) => (
                  <option key={tag} value={tag}>
                    {tag}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <div className="mb-1 text-xs font-medium text-foreground">Platform Scope</div>
              <ScopeSelector value={newScope} onChange={setNewScope} />
            </div>

            {keywordFormError && (
              <div role="alert" className="text-xs font-medium text-rose-600 dark:text-rose-400">
                {keywordFormError}
              </div>
            )}

            <div className="flex items-center justify-end gap-2 border-t border-border pt-3">
              <Button
                type="button"
                variant="outline"
                onClick={() => setAddKeywordSheetOpen(false)}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={addKeywordMutation.isPending}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                {addKeywordMutation.isPending ? "Adding..." : "Add Keyword"}
              </Button>
            </div>
          </form>
        </SheetContent>
      </Sheet>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        title={`Delete keyword "${deleteTarget?.term ?? ""}"?`}
        description="Future crawler runs will no longer search for this phrase. Existing leads remain untouched."
        confirmLabel="Delete keyword"
        isLoading={deleteKeywordMutation.isPending}
        onConfirm={() => {
          if (deleteTarget) deleteKeywordMutation.mutate(deleteTarget.id);
        }}
      />
        </>
      )}
    </div>
  );
}
