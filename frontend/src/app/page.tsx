"use client";

import { useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  Flame,
  Loader2,
  Play,
  Snowflake,
  Sparkles,
  Sun,
  Users,
} from "lucide-react";
import { api } from "@/lib/api";
import type { LeadRead, StatsSummary } from "@/lib/types";
import { formatDateTime, formatRelativeTime } from "@/lib/utils";
import {
  CloudBadgesList,
  CrawlerRunStatusBadge,
  PlatformIcon,
  ScoreBadge,
} from "@/components/shared/Badges";
import { LiveFetchConsole } from "@/components/crawler/LiveFetchConsole";
import { DateRangePicker } from "@/components/shared/DateRangePicker";
import { KpiCard } from "@/components/shared/KpiCard";
import { EmptyState, ErrorState } from "@/components/shared/States";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";

const ChartsSkeleton = (
  <div className="grid gap-4 lg:grid-cols-12">
    <Skeleton className="h-[346px] rounded-xl lg:col-span-8" />
    <Skeleton className="h-[346px] rounded-xl lg:col-span-4" />
    <Skeleton className="h-[314px] rounded-xl lg:col-span-4" />
    <Skeleton className="h-[314px] rounded-xl lg:col-span-4" />
    <Skeleton className="h-[314px] rounded-xl lg:col-span-4" />
  </div>
);

const DashboardCharts = dynamic(
  () => import("@/components/dashboard/DashboardCharts").then((m) => m.DashboardCharts),
  {
    ssr: false,
    loading: () => ChartsSkeleton,
  }
);

function DeferredDashboardCharts({
  stats,
  isLoading,
}: {
  stats?: StatsSummary;
  isLoading: boolean;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [shouldRender, setShouldRender] = useState(false);

  useEffect(() => {
    if (shouldRender) return;
    if (typeof window === "undefined" || !("IntersectionObserver" in window)) {
      setShouldRender(true);
      return;
    }
    const el = containerRef.current;
    if (!el) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setShouldRender(true);
          observer.disconnect();
        }
      },
      { rootMargin: "40px" }
    );
    observer.observe(el);
    const onBeforePrint = () => setShouldRender(true);
    window.addEventListener("beforeprint", onBeforePrint);
    return () => {
      observer.disconnect();
      window.removeEventListener("beforeprint", onBeforePrint);
    };
  }, [shouldRender]);

  return (
    <div ref={containerRef} className="min-h-[346px]">
      {shouldRender ? <DashboardCharts stats={stats} isLoading={isLoading} /> : ChartsSkeleton}
    </div>
  );
}

const LeadDetailDrawer = dynamic(
  () => import("@/components/leads/LeadDetailDrawer").then((m) => m.LeadDetailDrawer),
  { ssr: false }
);

export default function DashboardPage() {
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [selectedLead, setSelectedLead] = useState<LeadRead | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [greetingLabel, setGreetingLabel] = useState("Welcome back, Admin");
  const [formattedToday, setFormattedToday] = useState("");
  const [autoSyncEnabled, setAutoSyncEnabled] = useState(true);
  const [leadFeedScope, setLeadFeedScope] = useState<"ALL" | "HOT">("ALL");

  useEffect(() => {
    const now = new Date();
    const hour = now.getHours();
    const prefix =
      hour < 12 ? "Good morning, Admin" : hour < 17 ? "Good afternoon, Admin" : "Good evening, Admin";
    setGreetingLabel(prefix);
    setFormattedToday(
      now.toLocaleDateString("en-US", {
        weekday: "long",
        month: "short",
        day: "numeric",
      })
    );
  }, []);

  const queryClient = useQueryClient();
  const { toast } = useToast();

  const statsQuery = useQuery({
    queryKey: ["stats", { dateFrom, dateTo }],
    queryFn: () => api.getStats({ date_from: dateFrom, date_to: dateTo }),
    refetchInterval: autoSyncEnabled ? 15_000 : false,
  });

  const settingsSummaryQuery = useQuery({
    queryKey: ["crawler-settings"],
    queryFn: () => api.getCrawlerSettings(),
  });

  const crawlerStatusQuery = useQuery({
    queryKey: ["crawler-status"],
    queryFn: () => api.getCrawlerStatus(),
    refetchInterval: autoSyncEnabled ? 15_000 : false,
  });

  const hotLeadsQuery = useQuery({
    queryKey: ["leads", "dashboard-feed", { dateFrom, dateTo, leadFeedScope }],
    queryFn: () =>
      api.getLeads({
        score: leadFeedScope === "HOT" ? "HOT" : undefined,
        posted_within_hours: leadFeedScope === "ALL" ? 24 : undefined,
        date_from: dateFrom,
        date_to: dateTo,
        sort_by: "date_found",
        sort_order: "desc",
        limit: 6,
      }),
    refetchInterval: autoSyncEnabled ? 15_000 : false,
  });

  const recentRunsQuery = useQuery({
    queryKey: ["crawler-runs", { limit: 6 }],
    queryFn: () => api.getCrawlerRuns(6, 0),
    refetchInterval: autoSyncEnabled ? 15_000 : false,
  });

  const runCrawlerMutation = useMutation({
    mutationFn: () => api.triggerCrawlerRun(),
    onSuccess: (runs) => {
      const createdTotal = runs.reduce((acc, r) => acc + r.leads_created, 0);
      const dupesTotal = runs.reduce((acc, r) => acc + r.duplicates_skipped, 0);
      toast({
        title: "Crawler run completed",
        description: `Created ${createdTotal} new leads (${dupesTotal} duplicates skipped across ${runs.length} platform runs).`,
        variant: "success",
      });
      queryClient.invalidateQueries({ queryKey: ["stats"] });
      queryClient.invalidateQueries({ queryKey: ["leads"] });
      queryClient.invalidateQueries({ queryKey: ["crawler-status"] });
      queryClient.invalidateQueries({ queryKey: ["crawler-runs"] });
    },
    onError: (err) => {
      toast({
        title: "Crawler run failed",
        description: err instanceof Error ? err.message : "Could not trigger crawler run",
        variant: "error",
      });
    },
  });

  const stats = statsQuery.data;
  const crawlerStatus = crawlerStatusQuery.data;
  const totalLeads = stats?.total_leads ?? 0;
  const hotPct = totalLeads > 0 ? Math.round(((stats?.hot_leads ?? 0) / totalLeads) * 100) : 0;
  const trendTotalPoints = stats?.trend_by_day.slice(-7).map((d) => d.count);
  const trendHotPoints = stats?.trend_by_day.slice(-7).map((d) => d.hot);
  const isCrawlerRunning = runCrawlerMutation.isPending || crawlerStatus?.status === "running";

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2 text-xs font-medium text-primary dark:text-teal-300">
            <span>{greetingLabel}</span>
            {formattedToday && (
              <>
                <span aria-hidden="true" className="text-border">
                  •
                </span>
                <span className="text-muted-foreground">{formattedToday}</span>
              </>
            )}
          </div>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-foreground">
            Lead Intelligence Dashboard
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Real-time cloud credit intent signals across LinkedIn, Quora, and Reddit
            {stats ? (
              <>
                {" — "}
                <span className="font-semibold text-foreground tabular-nums">
                  {stats.today_new_leads} new today
                </span>
                {" • "}
                <span className="font-semibold text-red-700 dark:text-red-300 tabular-nums">
                  {stats.hot_leads} hot leads
                </span>
              </>
            ) : (
              "."
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <DateRangePicker
            dateFrom={dateFrom}
            dateTo={dateTo}
            onChange={(from, to) => {
              setDateFrom(from);
              setDateTo(to);
            }}
          />
          <Button
            type="button"
            size="sm"
            disabled={isCrawlerRunning}
            onClick={() => runCrawlerMutation.mutate()}
            className="min-h-[44px] md:min-h-0 md:h-9"
          >
            {isCrawlerRunning ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {isCrawlerRunning ? "Running crawler..." : "Run crawler now"}
          </Button>
        </div>
      </div>

      {statsQuery.isError ? (
        <ErrorState
          description={
            statsQuery.error instanceof Error
              ? statsQuery.error.message
              : "Unable to load dashboard statistics."
          }
          onRetry={() => statsQuery.refetch()}
        />
      ) : (
        <>
          <LiveFetchConsole
            effectiveMode={settingsSummaryQuery.data?.effective_fetch_mode ?? (settingsSummaryQuery.data?.demo_mode ? "demo" : "live")}
            platformStatus={settingsSummaryQuery.data?.platform_status}
            autoRefreshEnabled={autoSyncEnabled}
            onToggleAutoRefresh={setAutoSyncEnabled}
            onSelectLead={(lead) => {
              setSelectedLead(lead);
              setDrawerOpen(true);
            }}
          />

          {/* 6 KPI Cards: 1 col (320-479px), 2 cols (480-1023px), 3-6 cols (>=1024px) */}
          <div className="grid grid-cols-1 gap-4 min-[480px]:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            <KpiCard
              title="Total Leads"
              value={stats?.total_leads ?? 0}
              subtitle="All matching records"
              icon={Users}
              accentClassName="bg-[var(--brand-primary-soft)] text-primary dark:text-teal-300"
              topAccentClassName="from-primary via-teal-500 to-transparent"
              sparkline={trendTotalPoints}
              isLoading={statsQuery.isLoading}
            />
            <KpiCard
              title="Hot Leads"
              value={stats?.hot_leads ?? 0}
              delta={`${hotPct}%`}
              deltaTone={hotPct > 0 ? "positive" : "neutral"}
              subtitle="Urgent / specific asks"
              icon={Flame}
              accentClassName="bg-red-500/12 text-red-600 dark:text-red-400"
              topAccentClassName="from-red-500 via-rose-500 to-transparent"
              sparkline={trendHotPoints}
              isLoading={statsQuery.isLoading}
            />
            <KpiCard
              title="Warm Leads"
              value={stats?.warm_leads ?? 0}
              subtitle="Active credit inquiries"
              icon={Sun}
              accentClassName="bg-amber-500/12 text-amber-700 dark:text-amber-300"
              topAccentClassName="from-amber-500 to-transparent"
              isLoading={statsQuery.isLoading}
            />
            <KpiCard
              title="Cold Leads"
              value={stats?.cold_leads ?? 0}
              subtitle="Exploratory / older"
              icon={Snowflake}
              accentClassName="bg-blue-500/12 text-blue-600 dark:text-blue-300"
              topAccentClassName="from-blue-500 to-transparent"
              isLoading={statsQuery.isLoading}
            />
            <KpiCard
              title="New Today"
              value={stats?.today_new_leads ?? 0}
              delta="Today UTC"
              deltaTone={(stats?.today_new_leads ?? 0) > 0 ? "positive" : "neutral"}
              subtitle="Discovered today"
              icon={Sparkles}
              accentClassName="bg-[var(--ai-soft)] text-[#6D28D9] dark:text-violet-300"
              topAccentClassName="from-violet-500 to-transparent"
              isLoading={statsQuery.isLoading}
            />
            <KpiCard
              title="Crawler Status"
              value={crawlerStatus?.status === "running" ? "Running" : "Idle"}
              subtitle={
                crawlerStatus?.last_run_at
                  ? `Last ${formatRelativeTime(crawlerStatus.last_run_at)}${
                      crawlerStatus?.next_run_at
                        ? ` • Next ${formatRelativeTime(crawlerStatus.next_run_at)}`
                        : ""
                    }`
                  : "No runs recorded"
              }
              delta={crawlerStatus?.scheduler_running ? "Scheduled" : "Manual"}
              deltaTone={crawlerStatus?.status === "running" ? "positive" : "neutral"}
              icon={Activity}
              accentClassName={
                crawlerStatus?.status === "running"
                  ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                  : "bg-slate-500/12 text-slate-700 dark:text-slate-300"
              }
              topAccentClassName="from-emerald-500 to-transparent"
              isLoading={crawlerStatusQuery.isLoading}
            />
          </div>

          {/* 5 Recharts Visualizations */}
          <DeferredDashboardCharts stats={stats} isLoading={statsQuery.isLoading} />
        </>
      )}

      {/* Latest Hot Leads & Recent Crawler Runs */}
      <div className="grid gap-4 lg:grid-cols-12">
        <Card className="min-w-0 lg:col-span-7">
          <CardHeader className="flex flex-col gap-3 space-y-0 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="flex items-center gap-2">
                <span className="relative flex h-2 w-2" aria-hidden="true">
                  <span className="animate-pulse-ring absolute inline-flex h-full w-full rounded-full bg-red-500 opacity-75" />
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-red-600 dark:bg-red-400" />
                </span>
                <CardTitle>Latest Hot Leads</CardTitle>
              </div>
              <CardDescription className="mt-1">
                {leadFeedScope === "ALL"
                  ? "Newest real-time captured leads across Hot, Warm, and Cold tiers"
                  : "High-urgency buyers; click any lead to inspect AI rationale and triage notes"}
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div
                role="group"
                aria-label="Filter dashboard leads view"
                className="inline-flex rounded-[10px] border border-border bg-muted/60 p-0.5"
              >
                <button
                  type="button"
                  onClick={() => setLeadFeedScope("ALL")}
                  className={`min-h-[44px] rounded-lg px-2.5 text-xs font-semibold transition-colors md:min-h-0 md:h-7 ${
                    leadFeedScope === "ALL"
                      ? "bg-card text-primary shadow-xs dark:text-teal-300"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  All Latest (24h)
                </button>
                <button
                  type="button"
                  onClick={() => setLeadFeedScope("HOT")}
                  className={`min-h-[44px] rounded-lg px-2.5 text-xs font-semibold transition-colors md:min-h-0 md:h-7 ${
                    leadFeedScope === "HOT"
                      ? "bg-card text-primary shadow-xs dark:text-teal-300"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  Hot Only
                </button>
              </div>
              <Link
                href={leadFeedScope === "HOT" ? "/leads?score=HOT" : "/leads?posted_within_hours=24"}
                className="inline-flex min-h-[44px] items-center gap-1 text-xs font-semibold text-primary hover:underline dark:text-teal-300 md:min-h-0"
              >
                {leadFeedScope === "HOT" ? "View all Hot" : "View all Leads"}
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {hotLeadsQuery.isLoading ? (
              <div className="space-y-3">
                {Array.from({ length: 4 }).map((_, i) => (
                  <Skeleton key={i} className="h-16 w-full rounded-lg" />
                ))}
              </div>
            ) : hotLeadsQuery.isError ? (
              <ErrorState
                description="Unable to load recent hot leads."
                onRetry={() => hotLeadsQuery.refetch()}
              />
            ) : (hotLeadsQuery.data?.items.length ?? 0) === 0 ? (
              <EmptyState
                title="No hot leads found"
                description="Try expanding your date range or run the crawler to discover new urgent leads."
              />
            ) : (
              <>
                {/* Mobile card list */}
                <div className="divide-y divide-border md:hidden">
                  {hotLeadsQuery.data?.items.map((lead) => (
                    <button
                      key={lead.id}
                      type="button"
                      onClick={() => {
                        setSelectedLead(lead);
                        setDrawerOpen(true);
                      }}
                      className="flex w-full items-start justify-between gap-3 py-3 text-left transition-colors hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <PlatformIcon platform={lead.platform} />
                          <span className="text-sm font-medium text-foreground">
                            {lead.author_name || lead.author_handle || "Unlisted Author"}
                          </span>
                          {lead.company && (
                            <span className="text-xs text-muted-foreground">• {lead.company}</span>
                          )}
                        </div>
                        <p className="line-clamp-2 text-xs text-muted-foreground">
                          {lead.requirement || lead.post_summary || lead.post_text}
                        </p>
                        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                          <CloudBadgesList providers={lead.cloud_providers} />
                          {lead.keyword_matched && (
                            <span className="rounded bg-muted px-1.5 py-0.5 text-[11px] text-muted-foreground">
                              {lead.keyword_matched}
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="flex shrink-0 flex-col items-end gap-1.5">
                        <ScoreBadge score={lead.score} />
                        <span className="tabular-nums text-[11px] text-muted-foreground">
                          {formatRelativeTime(lead.date_found)}
                        </span>
                      </div>
                    </button>
                  ))}
                </div>

                {/* Tablet & desktop table */}
                <div
                  tabIndex={0}
                  role="region"
                  aria-label="Latest hot leads table"
                  className="hidden overflow-x-auto rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:block"
                >
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-muted-foreground">
                        <th className="pb-2 font-medium">Lead</th>
                        <th className="pb-2 font-medium">Requirement</th>
                        <th className="pb-2 font-medium">Cloud(s)</th>
                        <th className="pb-2 font-medium">Score</th>
                        <th className="pb-2 text-right font-medium">Found</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {hotLeadsQuery.data?.items.map((lead) => (
                        <tr
                          key={lead.id}
                          tabIndex={0}
                          onClick={() => {
                            setSelectedLead(lead);
                            setDrawerOpen(true);
                          }}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              setSelectedLead(lead);
                              setDrawerOpen(true);
                            }
                          }}
                          className="cursor-pointer transition-colors hover:bg-muted/35 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        >
                          <td className="py-2.5 pr-3">
                            <div className="flex items-center gap-2">
                              <PlatformIcon platform={lead.platform} />
                              <div className="min-w-0">
                                <div className="truncate font-medium text-foreground">
                                  {lead.author_name || lead.author_handle || "Unlisted Author"}
                                </div>
                                {lead.company && (
                                  <div className="truncate text-[11px] text-muted-foreground">
                                    {lead.company}
                                  </div>
                                )}
                              </div>
                            </div>
                          </td>
                          <td className="max-w-[240px] py-2.5 pr-3">
                            <p className="line-clamp-2 text-muted-foreground">
                              {lead.requirement || lead.post_summary || lead.post_text}
                            </p>
                          </td>
                          <td className="py-2.5 pr-3">
                            <CloudBadgesList providers={lead.cloud_providers} />
                          </td>
                          <td className="py-2.5 pr-3">
                            <ScoreBadge score={lead.score} />
                          </td>
                          <td className="whitespace-nowrap py-2.5 text-right tabular-nums text-muted-foreground">
                            {formatRelativeTime(lead.date_found)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </CardContent>
        </Card>

        <Card className="min-w-0 lg:col-span-5">
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Recent Crawler Runs</CardTitle>
              <CardDescription>Per-platform execution telemetry</CardDescription>
            </div>
            <Link
              href="/settings"
              className="inline-flex min-h-[44px] items-center gap-1 text-xs font-semibold text-primary hover:underline dark:text-teal-300 md:min-h-0"
            >
              Settings
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </CardHeader>
          <CardContent>
            {recentRunsQuery.isLoading ? (
              <div className="space-y-3">
                {Array.from({ length: 4 }).map((_, i) => (
                  <Skeleton key={i} className="h-12 w-full rounded-lg" />
                ))}
              </div>
            ) : recentRunsQuery.isError ? (
              <ErrorState
                description="Unable to load recent crawler runs."
                onRetry={() => recentRunsQuery.refetch()}
              />
            ) : (recentRunsQuery.data?.items.length ?? 0) === 0 ? (
              <EmptyState
                title="No crawler runs yet"
                description="Click 'Run crawler now' to execute a discovery pass across enabled platforms."
              />
            ) : (
              <>
                {/* Mobile card list */}
                <div className="divide-y divide-border md:hidden">
                  {recentRunsQuery.data?.items.map((run) => (
                    <div key={run.id} className="space-y-1.5 py-2.5 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-foreground">{run.platform}</span>
                        <CrawlerRunStatusBadge status={run.status} />
                      </div>
                      <div className="flex flex-wrap items-center justify-between gap-2 text-muted-foreground">
                        <span className="tabular-nums">
                          Fetched: <strong className="text-foreground">{run.posts_fetched}</strong>{" "}
                          • New: <strong className="text-foreground">{run.leads_created}</strong>
                        </span>
                        <span className="tabular-nums">{formatDateTime(run.started_at)}</span>
                      </div>
                    </div>
                  ))}
                </div>

                {/* Tablet & desktop table */}
                <div
                  tabIndex={0}
                  role="region"
                  aria-label="Recent crawler runs table"
                  className="hidden overflow-x-auto rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:block"
                >
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-muted-foreground">
                        <th className="pb-2 font-medium">Platform</th>
                        <th className="pb-2 font-medium">Status</th>
                        <th className="pb-2 text-right font-medium">Fetched</th>
                        <th className="pb-2 text-right font-medium">New</th>
                        <th className="pb-2 text-right font-medium">Started</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {recentRunsQuery.data?.items.map((run) => (
                        <tr key={run.id} className="hover:bg-muted/30">
                          <td className="py-2.5 font-medium text-foreground">
                            {run.platform}
                          </td>
                          <td className="py-2.5">
                            <CrawlerRunStatusBadge status={run.status} />
                          </td>
                          <td className="py-2.5 text-right tabular-nums text-muted-foreground">
                            {run.posts_fetched}
                          </td>
                          <td className="py-2.5 text-right tabular-nums font-medium text-foreground">
                            {run.leads_created}
                          </td>
                          <td className="py-2.5 text-right tabular-nums text-muted-foreground">
                            {formatDateTime(run.started_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      {(selectedLead || drawerOpen) && (
        <LeadDetailDrawer
          lead={selectedLead}
          open={drawerOpen}
          onOpenChange={setDrawerOpen}
          onUpdated={(updated) => setSelectedLead(updated)}
        />
      )}
    </div>
  );
}
