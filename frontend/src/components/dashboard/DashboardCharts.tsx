"use client";

import { useEffect, useState } from "react";
import { useTheme } from "next-themes";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { StatsSummary } from "@/lib/types";
import { useMediaQuery } from "@/lib/use-media-query";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

const PLATFORM_COLORS: Record<string, string> = {
  LINKEDIN: "#0A66C2",
  REDDIT: "#FF4500",
  QUORA: "#B92B27",
};

const CLOUD_COLORS: Record<string, string> = {
  AWS: "#F97316",
  GCP: "#3B82F6",
  AZURE: "#06B6D4",
};

const SCORE_COLORS: Record<string, string> = {
  HOT: "#F43F5E",
  WARM: "#F59E0B",
  COLD: "#38BDF8",
};

export function DashboardCharts({
  stats,
  isLoading,
}: {
  stats?: StatsSummary;
  isLoading: boolean;
}) {
  const { resolvedTheme } = useTheme();
  const isDark = resolvedTheme === "dark";
  const isCompact = useMediaQuery("(max-width: 639px)");
  const isTiny = useMediaQuery("(max-width: 479px)");
  const prefersReducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const animateCharts = !isCompact && !prefersReducedMotion;
  // Use tap-triggered tooltips only on pure touch viewports so Windows touch-screen laptops keep hover + touch
  const useTapTooltip = useMediaQuery("(hover: none)");
  // Stage secondary bar charts onto the next macrotask to keep initial mobile mount non-blocking (CLS = 0)
  const [showSecondaryCharts, setShowSecondaryCharts] = useState(false);

  useEffect(() => {
    if (isLoading || !stats) return;
    const id = window.setTimeout(() => setShowSecondaryCharts(true), 16);
    return () => window.clearTimeout(id);
  }, [isLoading, stats]);

  const initialChartDim = {
    width: isTiny ? 300 : isCompact ? 340 : 480,
    height: 220,
  };
  const initialTallDim = {
    width: isTiny ? 300 : isCompact ? 340 : 560,
    height: 250,
  };

  const axisColor = isDark ? "#94A3B8" : "#64748B";
  const gridColor = isDark ? "#1E293B" : "#E2E8F0";
  const tooltipTrigger = useTapTooltip ? "click" : "hover";
  const tooltipEscape = { x: false, y: false };
  const tooltipStyle = {
    backgroundColor: isDark ? "#0F172A" : "#FFFFFF",
    borderColor: isDark ? "#1E293B" : "#E2E8F0",
    borderRadius: "0.75rem",
    fontSize: "12px",
    color: isDark ? "#F8FAFC" : "#0F172A",
  };
  const tooltipItemStyle = {
    color: isDark ? "#F8FAFC" : "#0F172A",
  };
  const tooltipLabelStyle = {
    color: isDark ? "#CBD5E1" : "#334155",
    fontWeight: 600,
  };

  if (isLoading || !stats) {
    return (
      <div className="grid gap-4 lg:grid-cols-12">
        <Skeleton className="h-[320px] rounded-xl lg:col-span-8" />
        <Skeleton className="h-[320px] rounded-xl lg:col-span-4" />
        <Skeleton className="h-[290px] rounded-xl lg:col-span-4" />
        <Skeleton className="h-[290px] rounded-xl lg:col-span-4" />
        <Skeleton className="h-[290px] rounded-xl lg:col-span-4" />
      </div>
    );
  }

  const platformData = Object.entries(stats.by_platform).map(([name, value]) => ({
    name,
    value,
    fill: PLATFORM_COLORS[name] ?? "#6366F1",
  }));

  const cloudData = Object.entries(stats.by_cloud_provider).map(([name, count]) => ({
    name,
    count,
    fill: CLOUD_COLORS[name] ?? "#6366F1",
  }));

  const scoreData = [
    { name: "HOT", count: stats.hot_leads, fill: SCORE_COLORS.HOT },
    { name: "WARM", count: stats.warm_leads, fill: SCORE_COLORS.WARM },
    { name: "COLD", count: stats.cold_leads, fill: SCORE_COLORS.COLD },
  ];

  const maxKeywordLen = isTiny ? 12 : isCompact ? 15 : 18;
  const keywordData = stats.top_keywords.slice(0, 7).map((item) => ({
    keyword:
      item.keyword.length > maxKeywordLen
        ? `${item.keyword.slice(0, maxKeywordLen - 1)}…`
        : item.keyword,
    fullKeyword: item.keyword,
    count: item.count,
  }));

  return (
    <div className="grid gap-4 lg:grid-cols-12">
      {/* 1. Leads Over Time */}
      <Card className="min-w-0 overflow-hidden lg:col-span-8">
        <CardHeader className="px-4 sm:px-5">
          <CardTitle>Leads Discovered Over Time</CardTitle>
          <CardDescription>Daily volume segmented by Hot, Warm, and Total leads</CardDescription>
        </CardHeader>
        <CardContent className="h-[260px] px-3 sm:px-5">
          {stats.trend_by_day.length === 0 ? (
            <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
              No time-series data in selected date range
            </div>
          ) : (
            <ResponsiveContainer
              width="100%"
              height="100%"
              debounce={60}
              initialDimension={initialTallDim}
            >
              <AreaChart
                data={stats.trend_by_day}
                margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
              >
                <defs>
                  <linearGradient id="totalGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#6366F1" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#6366F1" stopOpacity={0.0} />
                  </linearGradient>
                  <linearGradient id="hotGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#F43F5E" stopOpacity={0.3} />
                    <stop offset="95%" stopColor="#F43F5E" stopOpacity={0.0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
                <XAxis
                  dataKey="date"
                  interval={isCompact ? "preserveStartEnd" : "preserveEnd"}
                  minTickGap={isCompact ? 28 : 14}
                  tick={{ fill: axisColor, fontSize: isTiny ? 10 : 11 }}
                  tickLine={false}
                  axisLine={false}
                  tickFormatter={(val: string) =>
                    isCompact ? val.slice(5).replace(/^0/, "").replace("-0", "/") : val.slice(5)
                  }
                />
                <YAxis
                  allowDecimals={false}
                  tickCount={isCompact ? 4 : 5}
                  width={isCompact ? 28 : 36}
                  tick={{ fill: axisColor, fontSize: isTiny ? 10 : 11 }}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip
                  trigger={tooltipTrigger}
                  allowEscapeViewBox={tooltipEscape}
                  contentStyle={tooltipStyle}
                itemStyle={tooltipItemStyle}
                labelStyle={tooltipLabelStyle}
                />
                <Legend
                  verticalAlign="bottom"
                  align="center"
                  wrapperStyle={{ fontSize: isTiny ? "11px" : "12px", paddingTop: "6px" }}
                />
                <Area
                  type="monotone"
                  dataKey="count"
                  name="Total Leads"
                  stroke={isDark ? "#6366F1" : "#4F46E5"}
                  strokeWidth={2}
                  fillOpacity={1}
                  fill="url(#totalGrad)"
                  isAnimationActive={animateCharts}
                  animationDuration={350}
                />
                <Area
                  type="monotone"
                  dataKey="hot"
                  name="Hot Leads"
                  stroke="#F43F5E"
                  strokeWidth={2}
                  fillOpacity={1}
                  fill="url(#hotGrad)"
                  isAnimationActive={animateCharts}
                  animationDuration={350}
                />
              </AreaChart>
            </ResponsiveContainer>
          )}
        </CardContent>
      </Card>

      {/* 2. Leads by Platform (Donut) */}
      <Card className="min-w-0 overflow-hidden lg:col-span-4">
        <CardHeader className="px-4 sm:px-5">
          <CardTitle>Leads by Platform</CardTitle>
          <CardDescription>Source distribution across crawled communities</CardDescription>
        </CardHeader>
        <CardContent className="h-[260px] px-3 sm:px-5">
          <ResponsiveContainer
            width="100%"
            height="100%"
            debounce={60}
            initialDimension={initialTallDim}
          >
            <PieChart>
              <Pie
                data={platformData}
                dataKey="value"
                nameKey="name"
                cx="50%"
                cy="46%"
                innerRadius={isTiny ? 42 : 56}
                outerRadius={isTiny ? 66 : 84}
                paddingAngle={3}
                isAnimationActive={animateCharts}
                animationDuration={250}
              >
                {platformData.map((entry) => (
                  <Cell
                    key={entry.name}
                    fill={entry.fill}
                    aria-label={`${entry.name}: ${entry.value} leads`}
                  />
                ))}
              </Pie>
              <Tooltip
                trigger={tooltipTrigger}
                allowEscapeViewBox={tooltipEscape}
                contentStyle={tooltipStyle}
                itemStyle={tooltipItemStyle}
                labelStyle={tooltipLabelStyle}
              />
              <Legend
                verticalAlign="bottom"
                align="center"
                iconSize={isTiny ? 8 : 10}
                formatter={(val: string) =>
                  isTiny ? `${val.slice(0, 1)}${val.slice(1).toLowerCase()}` : val
                }
                wrapperStyle={{ fontSize: isTiny ? "11px" : "12px", paddingTop: "4px" }}
              />
            </PieChart>
          </ResponsiveContainer>
        </CardContent>
      </Card>

      {/* 3. Leads by Cloud Provider */}
      {!showSecondaryCharts ? (
        <>
          <Skeleton className="h-[314px] rounded-xl lg:col-span-4" />
          <Skeleton className="h-[314px] rounded-xl lg:col-span-4" />
          <Skeleton className="h-[314px] rounded-xl lg:col-span-4" />
        </>
      ) : (
        <>
          <Card className="min-w-0 overflow-hidden lg:col-span-4">
            <CardHeader className="px-4 sm:px-5">
              <CardTitle>Cloud Provider Demand</CardTitle>
              <CardDescription>Mentions across AWS, Google Cloud, and Azure</CardDescription>
            </CardHeader>
            <CardContent className="h-[230px] px-3 sm:px-5">
              <ResponsiveContainer
                width="100%"
                height="100%"
                debounce={60}
                initialDimension={initialChartDim}
              >
                <BarChart data={cloudData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
              <XAxis
                dataKey="name"
                interval={0}
                tick={{ fill: axisColor, fontSize: isTiny ? 10 : 11 }}
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                allowDecimals={false}
                tickCount={isCompact ? 4 : 5}
                width={isCompact ? 28 : 36}
                tick={{ fill: axisColor, fontSize: isTiny ? 10 : 11 }}
                tickLine={false}
                axisLine={false}
              />
              <Tooltip
                trigger={tooltipTrigger}
                allowEscapeViewBox={tooltipEscape}
                contentStyle={tooltipStyle}
                itemStyle={tooltipItemStyle}
                labelStyle={tooltipLabelStyle}
              />
              <Bar
                dataKey="count"
                name="Leads"
                radius={[6, 6, 0, 0]}
                isAnimationActive={animateCharts}
                animationDuration={250}
              >
                {cloudData.map((entry) => (
                  <Cell key={entry.name} fill={entry.fill} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </CardContent>
      </Card>

      {/* 4. Score Distribution */}
      <Card className="min-w-0 overflow-hidden lg:col-span-4">
        <CardHeader className="px-4 sm:px-5">
          <CardTitle>Score Distribution</CardTitle>
          <CardDescription>AI intent qualification tiers</CardDescription>
        </CardHeader>
        <CardContent className="h-[230px] px-3 sm:px-5">
          <ResponsiveContainer
            width="100%"
            height="100%"
            debounce={60}
            initialDimension={initialChartDim}
          >
            <BarChart data={scoreData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={gridColor} vertical={false} />
              <XAxis
                dataKey="name"
                interval={0}
                tick={{ fill: axisColor, fontSize: isTiny ? 10 : 11 }}
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                allowDecimals={false}
                tickCount={isCompact ? 4 : 5}
                width={isCompact ? 28 : 36}
                tick={{ fill: axisColor, fontSize: isTiny ? 10 : 11 }}
                tickLine={false}
                axisLine={false}
              />
              <Tooltip
                trigger={tooltipTrigger}
                allowEscapeViewBox={tooltipEscape}
                contentStyle={tooltipStyle}
                itemStyle={tooltipItemStyle}
                labelStyle={tooltipLabelStyle}
              />
              <Bar
                dataKey="count"
                name="Leads"
                radius={[6, 6, 0, 0]}
                isAnimationActive={animateCharts}
                animationDuration={250}
              >
                {scoreData.map((entry) => (
                  <Cell key={entry.name} fill={entry.fill} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </CardContent>
      </Card>

      {/* 5. Top Keywords */}
      <Card className="min-w-0 overflow-hidden lg:col-span-4">
        <CardHeader className="px-4 sm:px-5">
          <CardTitle>Top Matched Keywords</CardTitle>
          <CardDescription>Highest-converting search phrases</CardDescription>
        </CardHeader>
        <CardContent className="h-[230px] px-3 sm:px-5">
          {keywordData.length === 0 ? (
            <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
              No matched keywords yet
            </div>
          ) : (
            <ResponsiveContainer
              width="100%"
              height="100%"
              debounce={60}
              initialDimension={initialChartDim}
            >
              <BarChart
                data={keywordData}
                layout="vertical"
                margin={{ top: 4, right: 10, left: 2, bottom: 0 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} horizontal={false} />
                <XAxis
                  type="number"
                  allowDecimals={false}
                  tickCount={isCompact ? 4 : 5}
                  tick={{ fill: axisColor, fontSize: isTiny ? 10 : 11 }}
                  tickLine={false}
                  axisLine={false}
                />
                <YAxis
                  type="category"
                  dataKey="keyword"
                  width={isTiny ? 88 : isCompact ? 108 : 132}
                  tick={{ fill: axisColor, fontSize: isTiny ? 10 : 11 }}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip
                  trigger={tooltipTrigger}
                  allowEscapeViewBox={tooltipEscape}
                  contentStyle={tooltipStyle}
                itemStyle={tooltipItemStyle}
                labelStyle={tooltipLabelStyle}
                  labelFormatter={(_, payload) =>
                    String(payload?.[0]?.payload?.fullKeyword ?? "")
                  }
                />
                <Bar
                  dataKey="count"
                  name="Leads"
                  fill="#06B6D4"
                  radius={[0, 6, 6, 0]}
                  isAnimationActive={animateCharts}
                  animationDuration={350}
                />
              </BarChart>
            </ResponsiveContainer>
          )}
        </CardContent>
      </Card>
        </>
      )}
    </div>
  );
}
