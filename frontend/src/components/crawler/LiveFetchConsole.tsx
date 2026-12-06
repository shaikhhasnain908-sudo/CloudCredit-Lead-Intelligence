"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Globe2,
  Loader2,
  Radio,
  RefreshCw,
  Zap,
} from "lucide-react";
import { api } from "@/lib/api";
import type {
  CrawlerStreamEvent,
  EffectiveFetchMode,
  LeadRead,
  Platform,
  PlatformCapability,
} from "@/lib/types";
import { cn, formatRelativeTime } from "@/lib/utils";
import { CloudBadgesList, PlatformIcon, ScoreBadge } from "@/components/shared/Badges";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";

interface LiveFetchConsoleProps {
  effectiveMode?: EffectiveFetchMode;
  platformStatus?: Record<string, PlatformCapability>;
  autoRefreshEnabled?: boolean;
  onToggleAutoRefresh?: (enabled: boolean) => void;
  onCrawlCompleted?: () => void;
  onSelectLead?: (lead: LeadRead) => void;
  targetPlatforms?: Platform[];
  defaultExpanded?: boolean;
}

const PLATFORMS: Platform[] = ["LINKEDIN", "QUORA", "REDDIT"];

function describeEvent(ev: CrawlerStreamEvent): string {
  switch (ev.event) {
    case "run_started":
      return `Started ${ev.mode === "demo" ? "Demo Simulation" : "Live Web Fetch"} across ${(ev.platforms ?? []).join(", ") || "enabled platforms"}`;
    case "platform_started":
      return `Scanning ${ev.platform} across ${ev.keyword_count ?? 0} active keyword(s)...`;
    case "keyword_fetched":
      return `${ev.platform} • "${ev.keyword}" -> ${ev.raw_count ?? 0} raw match(es) (${ev.total_collected ?? 0} queued)`;
    case "platform_completed":
      return `${ev.platform} ${ev.status}: ${ev.posts_fetched ?? 0} fetched, ${ev.leads_created ?? 0} new leads, ${ev.duplicates_skipped ?? 0} dupes`;
    case "run_completed":
      return `Pass complete: ${ev.total_created ?? 0} qualified leads saved from ${ev.total_fetched ?? 0} raw posts`;
    case "run_error":
      return `Run error: ${ev.error ?? "Unknown error"}`;
    default:
      return ev.event;
  }
}

export function LiveFetchConsole({
  effectiveMode = "live",
  platformStatus,
  autoRefreshEnabled = true,
  onToggleAutoRefresh,
  onCrawlCompleted,
  onSelectLead,
  targetPlatforms,
  defaultExpanded = true,
}: LiveFetchConsoleProps) {
  const queryClient = useQueryClient();
  const { toast } = useToast();

  const [streamConnected, setStreamConnected] = useState(false);
  const [liveRunning, setLiveRunning] = useState(false);
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [events, setEvents] = useState<CrawlerStreamEvent[]>([]);

  const latestLiveLeadsQuery = useQuery({
    queryKey: ["leads", "console-live-preview"],
    queryFn: () =>
      api.getLeads({
        posted_within_hours: 24,
        sort_by: "date_found",
        sort_order: "desc",
        limit: 4,
      }),
    refetchInterval: liveRunning ? 4_000 : autoRefreshEnabled ? 20_000 : false,
  });

  // Fallback status polling ensures liveRunning always settles even if SSE drops through a proxy
  const statusFallbackQuery = useQuery({
    queryKey: ["crawler-status", "live-console-fallback"],
    queryFn: () => api.getCrawlerStatus(),
    refetchInterval: liveRunning ? 3_000 : false,
    enabled: liveRunning,
  });

  useEffect(() => {
    if (!liveRunning || !statusFallbackQuery.data) return;
    if (statusFallbackQuery.data.status === "idle") {
      setLiveRunning(false);
      queryClient.invalidateQueries({ queryKey: ["stats"] });
      queryClient.invalidateQueries({ queryKey: ["leads"] });
      queryClient.invalidateQueries({ queryKey: ["crawler-status"] });
      queryClient.invalidateQueries({ queryKey: ["crawler-runs"] });
      onCompletedRef.current?.();
    }
  }, [liveRunning, statusFallbackQuery.data, queryClient]);
  const [platformProgress, setPlatformProgress] = useState<
    Record<string, { state: "idle" | "running" | "done" | "skipped" | "failed"; detail: string }>
  >({
    LINKEDIN: { state: "idle", detail: "Ready" },
    QUORA: { state: "idle", detail: "Ready" },
    REDDIT: { state: "idle", detail: "Ready" },
  });

  const onCompletedRef = useRef(onCrawlCompleted);
  onCompletedRef.current = onCrawlCompleted;

  useEffect(() => {
    const controller = new AbortController();
    let reconnectTimer: number | null = null;
    let active = true;

    const connect = async () => {
      try {
        await api.subscribeCrawlerStream({
          signal: controller.signal,
          onEvent: (ev) => {
            if (!active) return;
            setStreamConnected(true);

            if (ev.event === "snapshot") {
              const recent = ev.recent_events ?? [];
              setEvents(recent.slice(-12).reverse());
              setLiveRunning(ev.status === "running");
              return;
            }

            setEvents((prev) => [ev, ...prev].slice(0, 12));

            if (ev.event === "run_started") {
              setLiveRunning(true);
              setExpanded(true);
              setPlatformProgress({
                LINKEDIN: { state: "idle", detail: "Queued" },
                QUORA: { state: "idle", detail: "Queued" },
                REDDIT: { state: "idle", detail: "Queued" },
              });
            } else if (ev.event === "platform_started" && ev.platform) {
              setLiveRunning(true);
              setPlatformProgress((prev) => ({
                ...prev,
                [ev.platform!]: {
                  state: "running",
                  detail: `Scanning ${ev.keyword_count ?? 0} keywords`,
                },
              }));
            } else if (ev.event === "keyword_fetched" && ev.platform) {
              setPlatformProgress((prev) => ({
                ...prev,
                [ev.platform!]: {
                  state: "running",
                  detail: `"${ev.keyword}" (${ev.total_collected ?? 0} collected)`,
                },
              }));
            } else if (ev.event === "platform_completed" && ev.platform) {
              const s = (ev.status ?? "").toUpperCase();
              const state =
                s === "FAILED"
                  ? "failed"
                  : s === "SKIPPED"
                    ? "skipped"
                    : "done";
              setPlatformProgress((prev) => ({
                ...prev,
                [ev.platform!]: {
                  state,
                  detail: `${ev.leads_created ?? 0} leads / ${ev.posts_fetched ?? 0} posts`,
                },
              }));
            } else if (ev.event === "run_completed" || ev.event === "run_error") {
              setLiveRunning(false);
              queryClient.invalidateQueries({ queryKey: ["stats"] });
              queryClient.invalidateQueries({ queryKey: ["leads"] });
              queryClient.invalidateQueries({ queryKey: ["crawler-status"] });
              queryClient.invalidateQueries({ queryKey: ["crawler-runs"] });
              queryClient.invalidateQueries({ queryKey: ["crawler-settings"] });
              onCompletedRef.current?.();
              if (ev.event === "run_completed") {
                toast({
                  title: "Live discovery completed",
                  description: `${ev.total_created ?? 0} new qualified leads saved (${ev.total_duplicates ?? 0} duplicates skipped).`,
                  variant: "success",
                });
              }
            }
          },
          onError: () => {
            if (!active) return;
            setStreamConnected(false);
            reconnectTimer = window.setTimeout(connect, 5000);
          },
        });
      } catch {
        if (!active || controller.signal.aborted) return;
        setStreamConnected(false);
        reconnectTimer = window.setTimeout(connect, 5000);
      }
    };

    connect();
    return () => {
      active = false;
      controller.abort();
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
      }
    };
  }, [queryClient, toast]);

  const triggerLiveMutation = useMutation({
    mutationFn: () => api.triggerAsyncCrawlerRun(targetPlatforms, "live"),
    onSuccess: (res) => {
      setLiveRunning(true);
      setExpanded(true);
      toast({
        title: "Live web fetch started",
        description: `Streaming real-time discovery across ${res.active_platforms.join(", ")}.`,
        variant: "info",
      });
    },
    onError: (err) => {
      toast({
        title: "Could not start live fetch",
        description: err instanceof Error ? err.message : "Crawler may already be running.",
        variant: "error",
      });
    },
  });

  const latestHeadline = useMemo(
    () => (events[0] ? describeEvent(events[0]) : "Ready to stream real-time social credit discovery."),
    [events]
  );

  return (
    <Card className="border-primary/20 bg-card/95 shadow-xs">
      <CardHeader className="py-3.5">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle className="flex items-center gap-2 text-sm font-semibold">
                <Globe2 className="h-4 w-4 text-primary dark:text-teal-400" aria-hidden="true" />
                Live Fetching Engine
              </CardTitle>
              <Badge
                className={cn(
                  "text-[11px]",
                  effectiveMode === "live"
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300"
                    : "border-primary/25 bg-[var(--brand-primary-soft)] text-primary dark:text-teal-300"
                )}
              >
                {effectiveMode === "live" ? "Live Public Web" : "Demo Simulation"}
              </Badge>
              <Badge
                className={cn(
                  "text-[11px]",
                  liveRunning
                    ? "border-emerald-500/35 bg-emerald-500/15 text-emerald-800 dark:text-emerald-300"
                    : streamConnected
                      ? "border-border bg-muted/60 text-muted-foreground"
                      : "border-amber-500/25 bg-amber-500/10 text-amber-800 dark:text-amber-300"
                )}
              >
                <Radio
                  className={cn("h-3 w-3", liveRunning && "animate-pulse text-emerald-600 dark:text-emerald-300")}
                  aria-hidden="true"
                />
                {liveRunning ? "Streaming Active" : streamConnected ? "SSE Connected" : "Connecting..."}
              </Badge>
            </div>
            <p className="truncate text-xs text-muted-foreground" title={latestHeadline}>
              {latestHeadline}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {onToggleAutoRefresh && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                aria-pressed={autoRefreshEnabled}
                onClick={() => onToggleAutoRefresh(!autoRefreshEnabled)}
                className="min-h-[44px] text-xs md:min-h-0 md:h-8"
              >
                <RefreshCw
                  className={cn("h-3.5 w-3.5", autoRefreshEnabled && "text-primary dark:text-teal-400")}
                  aria-hidden="true"
                />
                {autoRefreshEnabled ? "Live Auto-Sync: On" : "Live Auto-Sync: Off"}
              </Button>
            )}

            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={liveRunning || triggerLiveMutation.isPending}
              onClick={() => triggerLiveMutation.mutate()}
              className="min-h-[44px] border border-primary/25 bg-[var(--brand-primary-soft)] text-primary hover:bg-primary hover:text-primary-foreground dark:border-teal-400/30 dark:bg-teal-500/15 dark:text-teal-200 dark:hover:bg-[#0F766E] dark:hover:text-white md:min-h-0 md:h-8"
            >
              {liveRunning || triggerLiveMutation.isPending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Zap className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {liveRunning ? "Fetching live posts..." : "Fetch Live Leads"}
            </Button>

            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-expanded={expanded}
              aria-label={expanded ? "Collapse live feed" : "Expand live feed"}
              onClick={() => setExpanded((v) => !v)}
              className="min-h-[44px] min-w-[44px] px-2 text-xs md:min-h-0 md:min-w-0 md:h-8"
            >
              {expanded ? (
                <ChevronUp className="h-4 w-4" aria-hidden="true" />
              ) : (
                <ChevronDown className="h-4 w-4" aria-hidden="true" />
              )}
              <span className="sr-only sm:not-sr-only sm:ml-1">Feed</span>
            </Button>
          </div>
        </div>
      </CardHeader>

      {expanded && (
        <CardContent className="space-y-3 border-t border-border/80 pt-3.5">
          {/* Platform Pipeline Strip */}
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            {PLATFORMS.map((plat) => {
              const prog = platformProgress[plat];
              const cap = platformStatus?.[plat];
              return (
                <div
                  key={plat}
                  className="flex items-center justify-between gap-2 rounded-lg border border-border/80 bg-muted/30 px-3 py-2 text-xs"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 font-semibold text-foreground">
                      <span>{plat}</span>
                      {cap?.source_engine && (
                        <span className="rounded bg-background px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground">
                          {cap.source_engine.replace(/_/g, " ")}
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 truncate text-[11px] text-muted-foreground">
                      {prog.detail}
                    </div>
                  </div>
                  {prog.state === "running" ? (
                    <Loader2 className="h-4 w-4 shrink-0 animate-spin text-primary" aria-hidden="true" />
                  ) : prog.state === "done" ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
                  ) : (
                    <Activity className="h-4 w-4 shrink-0 text-muted-foreground/60" aria-hidden="true" />
                  )}
                </div>
              );
            })}
          </div>

          {/* Live Chronological Event Feed */}
          <div
            role="region"
            aria-label="Live discovery activity feed"
            tabIndex={0}
            className="max-h-44 space-y-1.5 overflow-y-auto rounded-lg border border-border/80 bg-background/80 p-2.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {events.length === 0 ? (
              <div className="py-2 text-center text-xs text-muted-foreground">
                No crawler events recorded in this session yet. Click &ldquo;Fetch Live Leads&rdquo; to
                stream live platform discovery.
              </div>
            ) : (
              events.map((ev, idx) => (
                <div
                  key={`${ev.timestamp ?? idx}-${ev.event}-${idx}`}
                  className="flex items-start justify-between gap-3 rounded-md px-2 py-1 text-xs hover:bg-muted/40"
                >
                  <span className="min-w-0 flex-1 text-foreground">{describeEvent(ev)}</span>
                  {ev.timestamp && (
                    <span className="shrink-0 text-[11px] text-muted-foreground tabular-nums">
                      {formatRelativeTime(ev.timestamp)}
                    </span>
                  )}
                </div>
              ))
            )}
          </div>

          {/* Latest Real-Time Leads Strip inside Live Console */}
          {(latestLiveLeadsQuery.data?.items.length ?? 0) > 0 && (
            <div className="space-y-2 pt-1">
              <div className="flex items-center justify-between text-xs font-semibold text-foreground">
                <span>Latest Real-Time Leads (Last 24h)</span>
                <span className="text-[11px] font-normal text-muted-foreground">
                  Strictly &le;24h live capture
                </span>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {latestLiveLeadsQuery.data!.items.slice(0, 4).map((lead) => (
                  <div
                    key={lead.id}
                    className="flex flex-col justify-between gap-2 rounded-lg border border-border/80 bg-background/70 p-2.5 text-xs transition-colors hover:border-primary/40"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex min-w-0 items-center gap-1.5">
                        <PlatformIcon platform={lead.platform} />
                        <span className="truncate font-medium text-foreground">
                          {lead.author_name || lead.author_handle || lead.company || "Founder / Post"}
                        </span>
                      </div>
                      <ScoreBadge score={lead.score} />
                    </div>
                    <p className="line-clamp-2 text-[11px] text-muted-foreground">
                      {lead.post_summary || lead.requirement || lead.post_text}
                    </p>
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
                      <CloudBadgesList providers={lead.cloud_providers} />
                      <div className="flex items-center gap-2">
                        {onSelectLead && (
                          <button
                            type="button"
                            onClick={() => onSelectLead(lead)}
                            className="font-medium text-primary hover:underline dark:text-teal-300"
                          >
                            Inspect
                          </button>
                        )}
                        <a
                          href={lead.source_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 font-medium text-primary hover:underline dark:text-teal-300"
                        >
                          Source
                          <ExternalLink className="h-3 w-3" aria-hidden="true" />
                        </a>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </CardContent>
      )}
    </Card>
  );
}
