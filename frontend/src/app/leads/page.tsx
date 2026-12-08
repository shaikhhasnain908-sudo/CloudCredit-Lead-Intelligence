"use client";

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  type ColumnDef,
  type Updater,
  type VisibilityState,
  flexRender,
  getCoreRowModel,
  useReactTable,
} from "@tanstack/react-table";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  ArrowUpDown,
  ChevronDown,
  Clock,
  Columns3,
  Download,
  ExternalLink,
  FileSpreadsheet,
  Loader2,
  RefreshCw,
  Rows3,
  Search,
  SlidersHorizontal,
  Upload,
  X,
} from "lucide-react";
import { api } from "@/lib/api";
import type {
  CloudProvider,
  LeadFilters,
  LeadRead,
  LeadScore,
  LeadStatus,
  Platform,
} from "@/lib/types";
import { useMediaQuery } from "@/lib/use-media-query";
import { cn, formatShortDate } from "@/lib/utils";
import {
  CloudBadgesList,
  PlatformIcon,
  ScoreBadge,
} from "@/components/shared/Badges";
import { DateRangePicker } from "@/components/shared/DateRangePicker";
import { type ActiveFilterChip, FilterChipBar } from "@/components/shared/FilterChipBar";
import { EmptyState, ErrorState, TableSkeleton } from "@/components/shared/States";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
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
import { useToast } from "@/components/ui/toast";

const PLATFORMS: Platform[] = ["LINKEDIN", "QUORA", "REDDIT"];
const CLOUDS: CloudProvider[] = ["AWS", "GCP", "AZURE"];
const SCORES: LeadScore[] = ["HOT", "WARM", "COLD"];
const STATUSES: LeadStatus[] = ["NEW", "CONTACTED", "QUALIFIED", "DISCARDED"];
const TABLET_DEFAULT_HIDDEN: VisibilityState = {
  company: false,
  keyword: false,
  date: false,
};

const LeadDetailDrawer = dynamic(
  () => import("@/components/leads/LeadDetailDrawer").then((m) => m.LeadDetailDrawer),
  { ssr: false }
);

const LeadImportModal = dynamic(
  () => import("@/components/leads/LeadImportModal").then((m) => m.LeadImportModal),
  { ssr: false }
);

function isoDaysAgo(days: number): string {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() - days);
  return d.toISOString().slice(0, 10);
}

function LeadsPageInner() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const isTablet = useMediaQuery("(min-width: 768px) and (max-width: 1023px)");
  const isDesktopOrTablet = useMediaQuery("(min-width: 768px)");
  const userCustomizedColsRef = useRef(false);
  const tableScrollRef = useRef<HTMLDivElement | null>(null);

  // Read filters cleanly from URL search params
  const filters: LeadFilters = useMemo(
    () => ({
      q: searchParams.get("q") ?? "",
      platform: (searchParams.get("platform") as Platform | "") ?? "",
      keyword: searchParams.get("keyword") ?? "",
      date_from: searchParams.get("date_from") ?? "",
      date_to: searchParams.get("date_to") ?? "",
      cloud_provider: (searchParams.get("cloud_provider") as CloudProvider | "") ?? "",
      score: (searchParams.get("score") as LeadScore | "") ?? "",
      status: (searchParams.get("status") as LeadStatus | "") ?? "",
      posted_within_hours: Number(searchParams.get("posted_within_hours") ?? "") || "",
      sort_by: searchParams.get("sort_by") ?? "date_found",
      sort_order: (searchParams.get("sort_order") as "asc" | "desc") ?? "desc",
      page: Math.max(1, Number(searchParams.get("page") ?? "1") || 1),
      limit: Math.min(100, Math.max(10, Number(searchParams.get("limit") ?? "25") || 25)),
    }),
    [searchParams]
  );

  const [searchInput, setSearchInput] = useState(filters.q ?? "");
  const [selectedLead, setSelectedLead] = useState<LeadRead | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [rowSelection, setRowSelection] = useState<Record<string, boolean>>({});
  const [columnVisibility, setColumnVisibility] = useState<VisibilityState>({});
  const [compactDensity, setCompactDensity] = useState(false);
  const [exportingFormat, setExportingFormat] = useState<"csv" | "xlsx" | null>(null);
  const [importModalOpen, setImportModalOpen] = useState(false);
  const [autoSyncEnabled, setAutoSyncEnabled] = useState(true);
  const [bulkStatus, setBulkStatus] = useState<LeadStatus>("QUALIFIED");

  // Mobile/Tablet filter bottom sheet state
  const [filtersSheetOpen, setFiltersSheetOpen] = useState(false);
  const [draftPlatform, setDraftPlatform] = useState<Platform | "">("");
  const [draftCloud, setDraftCloud] = useState<CloudProvider | "">("");
  const [draftKeyword, setDraftKeyword] = useState("");
  const [draftScore, setDraftScore] = useState<LeadScore | "">("");
  const [draftStatus, setDraftStatus] = useState<LeadStatus | "">("");
  const [draftDateFrom, setDraftDateFrom] = useState("");
  const [draftDateTo, setDraftDateTo] = useState("");

  useEffect(() => {
    setSearchInput(filters.q ?? "");
  }, [filters.q]);

  // Apply streamlined default columns at tablet width unless user manually customized them
  useEffect(() => {
    if (userCustomizedColsRef.current) return;
    setColumnVisibility(isTablet ? TABLET_DEFAULT_HIDDEN : {});
  }, [isTablet]);

  const handleColumnVisibilityChange = useCallback((updater: Updater<VisibilityState>) => {
    userCustomizedColsRef.current = true;
    setColumnVisibility(updater);
  }, []);

  const openFiltersSheet = () => {
    setDraftPlatform(filters.platform ?? "");
    setDraftCloud(filters.cloud_provider ?? "");
    setDraftKeyword(filters.keyword ?? "");
    setDraftScore(filters.score ?? "");
    setDraftStatus(filters.status ?? "");
    setDraftDateFrom(filters.date_from ?? "");
    setDraftDateTo(filters.date_to ?? "");
    setFiltersSheetOpen(true);
  };

  const pendingSearchRef = useRef<string>(searchParams.toString());

  useEffect(() => {
    pendingSearchRef.current = searchParams.toString();
  }, [searchParams]);

  const updateUrlParams = useCallback(
    (patch: Partial<LeadFilters>, { resetPage = true }: { resetPage?: boolean } = {}) => {
      const next = new URLSearchParams(pendingSearchRef.current);
      for (const [k, v] of Object.entries(patch)) {
        if (v === undefined || v === null || v === "") {
          next.delete(k);
        } else {
          next.set(k, String(v));
        }
      }
      if (resetPage && patch.page === undefined) {
        next.set("page", "1");
      }
      const qs = next.toString();
      pendingSearchRef.current = qs;
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [pathname, router]
  );

  // Debounce search text into URL query string
  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (searchInput.trim() !== (filters.q ?? "").trim()) {
        updateUrlParams({ q: searchInput.trim() });
      }
    }, 250);
    return () => window.clearTimeout(timer);
  }, [filters.q, searchInput, updateUrlParams]);

  const leadsQuery = useQuery({
    queryKey: ["leads", filters],
    queryFn: () => api.getLeads(filters),
    refetchInterval: autoSyncEnabled ? 15_000 : false,
  });

  const keywordsQuery = useQuery({
    queryKey: ["keywords"],
    queryFn: () => api.getKeywords(),
  });

  const inlineStatusMutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: LeadStatus }) =>
      api.updateLead(id, { status }),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["leads"] });
      queryClient.invalidateQueries({ queryKey: ["stats"] });
      toast({
        title: "Status updated",
        description: `Lead marked as ${updated.status}.`,
        variant: "success",
      });
    },
    onError: (err) => {
      toast({
        title: "Could not update status",
        description: err instanceof Error ? err.message : "Unknown error",
        variant: "error",
      });
    },
  });

  const selectedIds = useMemo(
    () =>
      Object.entries(rowSelection)
        .filter(([, selected]) => Boolean(selected))
        .map(([id]) => Number(id))
        .filter((id) => Number.isFinite(id)),
    [rowSelection]
  );

  const bulkStatusMutation = useMutation({
    mutationFn: async ({ ids, status }: { ids: number[]; status: LeadStatus }) => {
      const results = await Promise.allSettled(
        ids.map((id) => api.updateLead(id, { status }))
      );
      const succeeded = results.filter((r) => r.status === "fulfilled").length;
      if (succeeded === 0) {
        throw new Error("Could not update selected leads.");
      }
      return { succeeded, total: ids.length, status };
    },
    onSuccess: ({ succeeded, total, status }) => {
      queryClient.invalidateQueries({ queryKey: ["leads"] });
      queryClient.invalidateQueries({ queryKey: ["stats"] });
      setRowSelection({});
      toast({
        title: "Bulk update complete",
        description: `Updated ${succeeded} of ${total} lead(s) to ${status}.`,
        variant: "success",
      });
    },
    onError: (err) => {
      toast({
        title: "Bulk update failed",
        description: err instanceof Error ? err.message : "Unknown error",
        variant: "error",
      });
    },
  });

  const handleExport = async (format: "csv" | "xlsx") => {
    setExportingFormat(format);
    try {
      await api.exportLeads(format, filters);
      toast({
        title: `${format.toUpperCase()} export ready`,
        description: "Downloaded filtered leads matching your active view.",
        variant: "success",
      });
    } catch (err) {
      toast({
        title: "Export failed",
        description: err instanceof Error ? err.message : "Could not export leads",
        variant: "error",
      });
    } finally {
      setExportingFormat(null);
    }
  };

  const toggleSort = (field: string) => {
    const nextOrder =
      filters.sort_by === field && filters.sort_order === "desc" ? "asc" : "desc";
    updateUrlParams({ sort_by: field, sort_order: nextOrder }, { resetPage: false });
  };

  const columns: ColumnDef<LeadRead>[] = useMemo(
    () => [
      {
        id: "select",
        header: ({ table }) => (
          <label
            className="touch-target inline-flex min-h-[44px] min-w-[44px] cursor-pointer items-center justify-center lg:min-h-0 lg:min-w-0"
            onClick={(e) => e.stopPropagation()}
          >
            <input
              type="checkbox"
              aria-label="Select all rows"
              checked={table.getIsAllPageRowsSelected()}
              onChange={table.getToggleAllPageRowsSelectedHandler()}
              className="h-4 w-4 rounded border-input accent-primary"
            />
          </label>
        ),
        cell: ({ row }) => (
          <label
            className="touch-target inline-flex min-h-[44px] min-w-[44px] cursor-pointer items-center justify-center lg:min-h-0 lg:min-w-0"
            onClick={(e) => e.stopPropagation()}
          >
            <input
              type="checkbox"
              aria-label={`Select lead ${row.original.id}`}
              checked={row.getIsSelected()}
              onChange={row.getToggleSelectedHandler()}
              className="h-4 w-4 rounded border-input accent-primary"
            />
          </label>
        ),
        enableHiding: false,
      },
      {
        id: "score",
        accessorKey: "score",
        header: () => (
          <button
            type="button"
            onClick={() => toggleSort("score")}
            className="inline-flex items-center gap-1 font-medium hover:text-foreground"
          >
            Score
            <ArrowUpDown className="h-3 w-3" aria-hidden="true" />
          </button>
        ),
        cell: ({ row }) => <ScoreBadge score={row.original.score} />,
      },
      {
        id: "name",
        header: "Name",
        cell: ({ row }) => (
          <div className="max-w-[135px]">
            <div className="truncate font-medium text-foreground">
              {row.original.author_name || row.original.author_handle || "Unlisted"}
            </div>
            {row.original.author_name && row.original.author_handle && (
              <div className="truncate font-mono text-[11px] text-muted-foreground">
                {row.original.author_handle}
              </div>
            )}
          </div>
        ),
      },
      {
        id: "company",
        accessorKey: "company",
        header: "Company",
        cell: ({ row }) => (
          <span className="block max-w-[110px] truncate text-xs text-muted-foreground">
            {row.original.company || "—"}
          </span>
        ),
      },
      {
        id: "requirement",
        accessorKey: "requirement",
        header: "Requirement",
        cell: ({ row }) => (
          <span
            title={row.original.requirement || row.original.post_summary || row.original.post_text}
            className="line-clamp-2 max-w-[210px] text-xs text-foreground"
          >
            {row.original.requirement || row.original.post_summary || row.original.post_text}
          </span>
        ),
      },
      {
        id: "clouds",
        header: "Cloud(s)",
        cell: ({ row }) => <CloudBadgesList providers={row.original.cloud_providers} />,
      },
      {
        id: "platform",
        accessorKey: "platform",
        header: "Platform",
        cell: ({ row }) => <PlatformIcon platform={row.original.platform} showLabel />,
      },
      {
        id: "keyword",
        accessorKey: "keyword_matched",
        header: "Keyword",
        cell: ({ row }) =>
          row.original.keyword_matched ? (
            <span className="inline-block max-w-[125px] truncate rounded-full bg-muted/80 px-2.5 py-0.5 text-[11px] font-medium text-muted-foreground">
              {row.original.keyword_matched}
            </span>
          ) : (
            <span className="text-muted-foreground">—</span>
          ),
      },
      {
        id: "date",
        accessorKey: "date_found",
        header: () => (
          <button
            type="button"
            onClick={() => toggleSort("date_found")}
            className="inline-flex items-center gap-1 font-medium hover:text-foreground"
          >
            Date
            <ArrowUpDown className="h-3 w-3" aria-hidden="true" />
          </button>
        ),
        cell: ({ row }) => (
          <span className="whitespace-nowrap tabular-nums text-xs text-muted-foreground">
            {formatShortDate(row.original.date_found)}
          </span>
        ),
      },
      {
        id: "status",
        accessorKey: "status",
        header: "Status",
        cell: ({ row }) => (
          <select
            aria-label={`Change status for lead ${row.original.id}`}
            value={row.original.status}
            onClick={(e) => e.stopPropagation()}
            onChange={(e) =>
              inlineStatusMutation.mutate({
                id: row.original.id,
                status: e.target.value as LeadStatus,
              })
            }
            className="min-h-[44px] rounded-full border border-border/90 bg-muted/50 px-2.5 text-base font-semibold text-foreground transition-colors hover:border-primary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring dark:border-white/[0.12] dark:bg-[#171C28] dark:hover:border-teal-400/50 md:min-h-0 md:h-7 md:text-[11px]"
          >
            {STATUSES.map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>
        ),
      },
      {
        id: "source",
        header: "Post",
        enableHiding: false,
        cell: ({ row }) => (
          <a
            href={row.original.source_url}
            target="_blank"
            rel="noreferrer noopener"
            aria-label={`Open original ${row.original.platform} post`}
            onClick={(e) => e.stopPropagation()}
            className="inline-flex h-10 w-10 items-center justify-center rounded-[10px] text-muted-foreground transition-colors hover:bg-muted hover:text-primary dark:hover:text-teal-300 lg:h-7 lg:w-7"
          >
            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
          </a>
        ),
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [filters.sort_by, filters.sort_order]
  );

  const tableData = leadsQuery.data?.items ?? [];
  const table = useReactTable({
    data: tableData,
    columns,
    getRowId: (row) => String(row.id),
    state: {
      rowSelection,
      columnVisibility,
    },
    onRowSelectionChange: setRowSelection,
    onColumnVisibilityChange: handleColumnVisibilityChange,
    getCoreRowModel: getCoreRowModel(),
    manualPagination: true,
    manualSorting: true,
  });

  const activeChips: ActiveFilterChip[] = useMemo(() => {
    const chips: ActiveFilterChip[] = [];
    if (filters.q) {
      chips.push({
        key: "q",
        label: `Search: "${filters.q}"`,
        onRemove: () => {
          setSearchInput("");
          updateUrlParams({ q: "" });
        },
      });
    }
    if (filters.platform) {
      chips.push({
        key: "platform",
        label: `Platform: ${filters.platform}`,
        onRemove: () => updateUrlParams({ platform: "" }),
      });
    }
    if (filters.cloud_provider) {
      chips.push({
        key: "cloud_provider",
        label: `Cloud: ${filters.cloud_provider}`,
        onRemove: () => updateUrlParams({ cloud_provider: "" }),
      });
    }
    if (filters.keyword) {
      chips.push({
        key: "keyword",
        label: `Keyword: ${filters.keyword}`,
        onRemove: () => updateUrlParams({ keyword: "" }),
      });
    }
    if (filters.score) {
      chips.push({
        key: "score",
        label: `Score: ${filters.score}`,
        onRemove: () => updateUrlParams({ score: "" }),
      });
    }
    if (filters.status) {
      chips.push({
        key: "status",
        label: `Status: ${filters.status}`,
        onRemove: () => updateUrlParams({ status: "" }),
      });
    }
    if (filters.date_from || filters.date_to) {
      chips.push({
        key: "date",
        label: `Date: ${filters.date_from || "Start"} → ${filters.date_to || "Today"}`,
        onRemove: () => updateUrlParams({ date_from: "", date_to: "" }),
      });
    }
    if (filters.posted_within_hours) {
      chips.push({
        key: "posted_within_hours",
        label: `Last ${filters.posted_within_hours}h Only`,
        onRemove: () => updateUrlParams({ posted_within_hours: "" }),
      });
    }
    return chips;
  }, [filters, updateUrlParams]);

  const sheetFilterCount = [
    filters.platform,
    filters.cloud_provider,
    filters.keyword,
    filters.score,
    filters.status,
    filters.date_from || filters.date_to ? "date" : "",
  ].filter(Boolean).length;

  const clearAllFilters = () => {
    pendingSearchRef.current = "";
    setSearchInput("");
    router.replace(pathname, { scroll: false });
  };

  const applySheetFilters = () => {
    updateUrlParams({
      platform: draftPlatform,
      cloud_provider: draftCloud,
      keyword: draftKeyword,
      score: draftScore,
      status: draftStatus,
      date_from: draftDateFrom,
      date_to: draftDateTo,
    });
    setFiltersSheetOpen(false);
  };

  const clearSheetFilters = () => {
    setDraftPlatform("");
    setDraftCloud("");
    setDraftKeyword("");
    setDraftScore("");
    setDraftStatus("");
    setDraftDateFrom("");
    setDraftDateTo("");
    pendingSearchRef.current = "";
    setSearchInput("");
    router.replace(pathname, { scroll: false });
    setFiltersSheetOpen(false);
  };

  const total = leadsQuery.data?.total ?? 0;
  const page = filters.page ?? 1;
  const limit = filters.limit ?? 25;
  const totalPages = Math.max(1, Math.ceil(total / limit));
  const selectedCount = selectedIds.length;
  const allMobilePageSelected =
    tableData.length > 0 && tableData.every((row) => Boolean(rowSelection[String(row.id)]));

  const toggleAllMobilePage = () => {
    if (allMobilePageSelected) {
      const next = { ...rowSelection };
      for (const row of tableData) {
        delete next[String(row.id)];
      }
      setRowSelection(next);
    } else {
      const next = { ...rowSelection };
      for (const row of tableData) {
        next[String(row.id)] = true;
      }
      setRowSelection(next);
    }
  };

  const renderColumnsMenu = (triggerClassName?: string) => (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className={cn("min-h-[44px] text-xs lg:min-h-0 lg:h-8", triggerClassName)}
        >
          <Columns3 className="h-3.5 w-3.5" aria-hidden="true" />
          Columns
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {table
          .getAllLeafColumns()
          .filter((col) => col.getCanHide())
          .map((col) => (
            <DropdownMenuItem
              key={col.id}
              onClick={(e) => {
                e.preventDefault();
                col.toggleVisibility(!col.getIsVisible());
              }}
            >
              <input
                type="checkbox"
                readOnly
                checked={col.getIsVisible()}
                className="h-3.5 w-3.5 accent-primary"
              />
              <span className="capitalize">{col.id}</span>
            </DropdownMenuItem>
          ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );

  return (
    <div className={cn("space-y-5", selectedCount > 0 && "pb-20")}>
      {/* Header & Exports */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">
            Discovered Leads
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Filter, qualify, and export cloud credit buyers from LinkedIn, Quora, and Reddit.
          </p>
        </div>

        {/* Header Actions: Live Auto-Sync, Import CSV/JSON, Export CSV/Excel */}
        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto sm:shrink-0">
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-pressed={autoSyncEnabled}
            onClick={() => setAutoSyncEnabled((v) => !v)}
            className="min-h-[44px] flex-1 sm:flex-initial md:min-h-0 md:h-9"
          >
            <RefreshCw
              className={cn("h-3.5 w-3.5", autoSyncEnabled && "text-primary dark:text-teal-400")}
              aria-hidden="true"
            />
            <span>{autoSyncEnabled ? "Live Sync: On" : "Live Sync: Off"}</span>
          </Button>

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setImportModalOpen(true)}
            className="min-h-[44px] flex-1 sm:flex-initial md:min-h-0 md:h-9"
          >
            <Upload className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Import</span>
          </Button>

          {/* Unified Export Split Button */}
          <div className="inline-flex w-full items-stretch rounded-[10px] shadow-sm sm:w-auto sm:shrink-0">
          <Button
            type="button"
            size="sm"
            disabled={exportingFormat !== null}
            onClick={() => handleExport("csv")}
            className="min-h-[44px] flex-1 justify-center rounded-r-none border-r border-primary-foreground/20 px-3.5 sm:flex-initial md:min-h-0 md:h-9"
          >
            {exportingFormat !== null ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>
              {exportingFormat === "csv"
                ? "Exporting CSV..."
                : exportingFormat === "xlsx"
                  ? "Exporting Excel..."
                  : "Export"}
            </span>
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                type="button"
                size="sm"
                aria-label="Choose export format"
                disabled={exportingFormat !== null}
                className="min-h-[44px] min-w-[44px] shrink-0 rounded-l-none px-2.5 md:min-h-0 md:min-w-0 md:h-9 md:w-9"
              >
                <ChevronDown className="h-4 w-4" aria-hidden="true" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-52">
              <DropdownMenuItem
                disabled={exportingFormat !== null}
                onClick={() => handleExport("csv")}
              >
                <Download className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                <span>Export CSV</span>
              </DropdownMenuItem>
              <DropdownMenuItem
                disabled={exportingFormat !== null}
                onClick={() => handleExport("xlsx")}
              >
                <FileSpreadsheet
                  className="h-4 w-4 text-primary dark:text-teal-300"
                  aria-hidden="true"
                />
                <span>Export Excel</span>
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          </div>
        </div>
      </div>

      {/* Filters & Controls Card */}
      <Card className="p-3.5 sm:p-4">
        {/* Mobile & Tablet (<1024px): Search + Filters sheet trigger + tablet column toggle */}
        <div className="space-y-2.5 lg:hidden">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <div className="relative flex-1">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                type="search"
                aria-label="Filter leads by search text"
                placeholder="Search post, author, company..."
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                className="pl-9"
              />
            </div>

            <div className="flex items-center gap-1.5">
              <Button
                type="button"
                variant={filters.posted_within_hours === 24 ? "default" : "outline"}
                aria-pressed={filters.posted_within_hours === 24}
                onClick={() =>
                  updateUrlParams({
                    posted_within_hours: filters.posted_within_hours === 24 ? "" : 24,
                  })
                }
                className="min-h-[44px] flex-1 justify-center gap-1.5 sm:flex-initial"
              >
                <Clock className="h-4 w-4" aria-hidden="true" />
                <span>Last 24h</span>
              </Button>
              <Button
                type="button"
                variant={filters.posted_within_hours === 168 ? "default" : "outline"}
                aria-pressed={filters.posted_within_hours === 168}
                onClick={() =>
                  updateUrlParams({
                    posted_within_hours: filters.posted_within_hours === 168 ? "" : 168,
                  })
                }
                className="min-h-[44px] flex-1 justify-center gap-1.5 sm:flex-initial"
              >
                <Clock className="h-4 w-4" aria-hidden="true" />
                <span>Last 7d</span>
              </Button>

              <Button
                type="button"
                variant="outline"
                onClick={openFiltersSheet}
                className="min-h-[44px] flex-1 justify-center gap-2 sm:flex-initial"
              >
                <SlidersHorizontal className="h-4 w-4" aria-hidden="true" />
                <span>Filters</span>
                {sheetFilterCount > 0 && (
                  <Badge className="ml-0.5 h-5 min-w-[1.25rem] justify-center border-primary/30 bg-[var(--brand-primary-soft)] px-1.5 text-[11px] font-semibold text-primary dark:text-teal-300">
                    {sheetFilterCount}
                  </Badge>
                )}
              </Button>

              <div className="hidden md:flex md:items-center md:gap-2">
                {renderColumnsMenu()}
              </div>
            </div>
          </div>
        </div>

        {/* Desktop (>=1024px): Full Inline Filter Bar */}
        <div className="hidden lg:block">
          <div className="grid gap-2.5 lg:grid-cols-4 xl:grid-cols-7">
            <div className="relative xl:col-span-2">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                type="search"
                aria-label="Filter leads by search text"
                placeholder="Search post, author, company..."
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                className="pl-9"
              />
            </div>

            <select
              aria-label="Filter by platform"
              value={filters.platform ?? ""}
              onChange={(e) => updateUrlParams({ platform: e.target.value as Platform | "" })}
              className="h-9 rounded-[10px] border border-input bg-card px-2.5 text-sm text-foreground transition-colors hover:border-primary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring dark:border-white/[0.11] dark:bg-[#151923] dark:hover:border-teal-400/40"
            >
              <option value="">All Platforms</option>
              {PLATFORMS.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by cloud provider"
              value={filters.cloud_provider ?? ""}
              onChange={(e) =>
                updateUrlParams({ cloud_provider: e.target.value as CloudProvider | "" })
              }
              className="h-9 rounded-[10px] border border-input bg-card px-2.5 text-sm text-foreground transition-colors hover:border-primary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring dark:border-white/[0.11] dark:bg-[#151923] dark:hover:border-teal-400/40"
            >
              <option value="">All Clouds</option>
              {CLOUDS.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by keyword"
              value={filters.keyword ?? ""}
              onChange={(e) => updateUrlParams({ keyword: e.target.value })}
              className="h-9 rounded-[10px] border border-input bg-card px-2.5 text-sm text-foreground transition-colors hover:border-primary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring dark:border-white/[0.11] dark:bg-[#151923] dark:hover:border-teal-400/40"
            >
              <option value="">All Keywords</option>
              {(keywordsQuery.data ?? []).map((kw) => (
                <option key={kw.id} value={kw.term}>
                  {kw.term}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by score"
              value={filters.score ?? ""}
              onChange={(e) => updateUrlParams({ score: e.target.value as LeadScore | "" })}
              className="h-9 rounded-[10px] border border-input bg-card px-2.5 text-sm text-foreground transition-colors hover:border-primary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring dark:border-white/[0.11] dark:bg-[#151923] dark:hover:border-teal-400/40"
            >
              <option value="">All Scores</option>
              {SCORES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>

            <div className="flex gap-2">
              <select
                aria-label="Filter by status"
                value={filters.status ?? ""}
                onChange={(e) => updateUrlParams({ status: e.target.value as LeadStatus | "" })}
                className="h-9 min-w-0 flex-1 rounded-[10px] border border-input bg-card px-2.5 text-sm text-foreground transition-colors hover:border-primary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring dark:border-white/[0.11] dark:bg-[#151923] dark:hover:border-teal-400/40"
              >
                <option value="">All Statuses</option>
                {STATUSES.map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3 dark:border-white/[0.08]">
            <div className="flex flex-wrap items-center gap-2 sm:shrink-0">
              <Button
                type="button"
                variant={filters.posted_within_hours === 24 ? "default" : "outline"}
                size="sm"
                aria-pressed={filters.posted_within_hours === 24}
                onClick={() =>
                  updateUrlParams({
                    posted_within_hours: filters.posted_within_hours === 24 ? "" : 24,
                  })
                }
                className="h-8 gap-1.5 text-xs"
              >
                <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                Last 24h Only
              </Button>
              <Button
                type="button"
                variant={filters.posted_within_hours === 168 ? "default" : "outline"}
                size="sm"
                aria-pressed={filters.posted_within_hours === 168}
                onClick={() =>
                  updateUrlParams({
                    posted_within_hours: filters.posted_within_hours === 168 ? "" : 168,
                  })
                }
                className="h-8 gap-1.5 text-xs"
              >
                <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                Last 7d
              </Button>

              <DateRangePicker
                dateFrom={filters.date_from}
                dateTo={filters.date_to}
                onChange={(from, to) => updateUrlParams({ date_from: from, date_to: to })}
              />
            </div>

            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setCompactDensity((d) => !d)}
                className="h-8 text-xs"
              >
                <Rows3 className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="sr-only">Table density: </span>
                {compactDensity ? "Compact" : "Comfortable"}
              </Button>

              {renderColumnsMenu()}
            </div>
          </div>
        </div>

        <FilterChipBar chips={activeChips} onClearAll={clearAllFilters} />
      </Card>

      {/* Leads Content */}
      {leadsQuery.isLoading ? (
        <TableSkeleton rows={10} />
      ) : leadsQuery.isError ? (
        <ErrorState
          description={
            leadsQuery.error instanceof Error
              ? leadsQuery.error.message
              : "Could not load leads."
          }
          onRetry={() => leadsQuery.refetch()}
        />
      ) : tableData.length === 0 ? (
        <EmptyState
          title="No matching leads found"
          description="Try removing one or more filters or run the crawler to capture fresh cloud-credit opportunities."
          actionLabel={activeChips.length > 0 ? "Clear all filters" : undefined}
          onAction={activeChips.length > 0 ? clearAllFilters : undefined}
        />
      ) : (
        <div className="space-y-3">
          {/* Mobile Card List (<768px) */}
          {!isDesktopOrTablet && (
          <div className="space-y-3 md:hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-card px-3 py-2">
              <label className="inline-flex min-h-[44px] cursor-pointer items-center gap-2.5 pr-2 text-xs font-medium text-foreground">
                <input
                  type="checkbox"
                  aria-label="Select all leads on page"
                  checked={allMobilePageSelected}
                  onChange={toggleAllMobilePage}
                  className="h-4 w-4 rounded border-input accent-primary"
                />
                <span>Select page ({tableData.length})</span>
              </label>

              <select
                aria-label="Sort leads"
                value={`${filters.sort_by}:${filters.sort_order}`}
                onChange={(e) => {
                  const [sort_by, sort_order] = e.target.value.split(":");
                  updateUrlParams(
                    { sort_by, sort_order: sort_order as "asc" | "desc" },
                    { resetPage: false }
                  );
                }}
                className="min-h-[44px] rounded-lg border border-input bg-background px-2.5 text-base text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <option value="date_found:desc">Newest first</option>
                <option value="date_found:asc">Oldest first</option>
                <option value="score:desc">Score (High → Low)</option>
                <option value="score:asc">Score (Low → High)</option>
              </select>
            </div>

            {tableData.map((lead) => {
              const isSelected = Boolean(rowSelection[String(lead.id)]);
              return (
                <article
                  key={lead.id}
                  onClick={() => {
                    setSelectedLead(lead);
                    setDrawerOpen(true);
                  }}
                  className={cn(
                    "cursor-pointer rounded-xl border border-border/80 bg-card p-3.5 shadow-card transition-all duration-150 hover:border-primary/40 hover:shadow-card-hover",
                    isSelected && "border-primary/50 bg-[var(--brand-primary-soft)]/50"
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-1.5">
                      <label
                        className="-ml-2 inline-flex min-h-[44px] min-w-[44px] shrink-0 cursor-pointer items-center justify-center rounded-lg"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <input
                          type="checkbox"
                          aria-label={`Select lead ${lead.id}`}
                          checked={isSelected}
                          onChange={(e) =>
                            setRowSelection((prev) => ({
                              ...prev,
                              [String(lead.id)]: e.target.checked,
                            }))
                          }
                          className="h-4 w-4 rounded border-input accent-primary"
                        />
                      </label>
                      <ScoreBadge score={lead.score} />
                      <span className="truncate tabular-nums text-[11px] text-muted-foreground">
                        {formatShortDate(lead.date_found)}
                      </span>
                    </div>

                    <a
                      href={lead.source_url}
                      target="_blank"
                      rel="noreferrer noopener"
                      aria-label={`Open original ${lead.platform} post`}
                      onClick={(e) => e.stopPropagation()}
                      className="inline-flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-[10px] text-muted-foreground transition-colors hover:bg-muted hover:text-primary dark:hover:text-teal-300"
                    >
                      <ExternalLink className="h-4 w-4" aria-hidden="true" />
                    </a>
                  </div>

                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedLead(lead);
                      setDrawerOpen(true);
                    }}
                    className="mt-1 w-full space-y-1.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-md"
                  >
                    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                      <span className="text-sm font-semibold text-foreground">
                        {lead.author_name || lead.author_handle || "Unlisted Author"}
                      </span>
                      {lead.company && (
                        <span className="text-xs font-medium text-muted-foreground">
                          • {lead.company}
                        </span>
                      )}
                    </div>
                    <p className="line-clamp-2 text-xs leading-relaxed text-muted-foreground">
                      {lead.requirement || lead.post_summary || lead.post_text}
                    </p>
                  </button>

                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border/70 pt-2.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <CloudBadgesList providers={lead.cloud_providers} />
                      <PlatformIcon platform={lead.platform} showLabel />
                    </div>

                    <select
                      aria-label={`Change status for lead ${lead.id}`}
                      value={lead.status}
                      onClick={(e) => e.stopPropagation()}
                      onChange={(e) =>
                        inlineStatusMutation.mutate({
                          id: lead.id,
                          status: e.target.value as LeadStatus,
                        })
                      }
                      className="min-h-[44px] rounded-lg border border-input bg-background px-2.5 text-base font-medium text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      {STATUSES.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                  </div>
                </article>
              );
            })}
          </div>
          )}

          {/* Tablet & Desktop Table (>=768px) with sticky header & sticky first column + smooth 2D scrolling */}
          {isDesktopOrTablet && (
          <Card className="hidden min-w-0 overflow-clip md:block">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/80 bg-muted/35 px-3.5 py-2 text-xs text-muted-foreground dark:border-white/[0.08] dark:bg-[#151A25]">
              <span>Scroll vertically &amp; horizontally through {tableData.length} visible lead(s)</span>
              <div className="flex items-center gap-1.5">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  aria-label="Scroll table left"
                  onClick={() =>
                    tableScrollRef.current?.scrollBy({ left: -280, behavior: "smooth" })
                  }
                  className="min-h-[44px] min-w-[44px] px-2.5 text-xs lg:min-h-0 lg:min-w-0 lg:h-7 lg:px-2"
                >
                  <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                  Left
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  aria-label="Scroll table right"
                  onClick={() =>
                    tableScrollRef.current?.scrollBy({ left: 280, behavior: "smooth" })
                  }
                  className="min-h-[44px] min-w-[44px] px-2.5 text-xs lg:min-h-0 lg:min-w-0 lg:h-7 lg:px-2"
                >
                  Right
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              </div>
            </div>
            <div
              ref={tableScrollRef}
              tabIndex={0}
              role="region"
              aria-label="Discovered leads table"
              className="relative max-h-[65dvh] min-h-[340px] w-full overflow-auto overscroll-contain touch-pan-x touch-pan-y scroll-smooth focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 z-30 border-b border-border/80 bg-muted/95 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground backdrop-blur dark:border-white/[0.1] dark:bg-[#171C28]/95 dark:text-slate-300">
                  {table.getHeaderGroups().map((headerGroup) => (
                    <tr key={headerGroup.id}>
                      {headerGroup.headers.map((header, idx) => (
                        <th
                          key={header.id}
                          className={cn(
                            "whitespace-nowrap bg-muted/95 px-3 py-3 font-semibold",
                            idx === 0 &&
                              "sticky left-0 top-0 z-40 shadow-[2px_0_6px_-2px_rgba(15,23,42,0.08)] dark:shadow-[2px_0_6px_-2px_rgba(0,0,0,0.45)]"
                          )}
                        >
                          {header.isPlaceholder
                            ? null
                            : flexRender(header.column.columnDef.header, header.getContext())}
                        </th>
                      ))}
                    </tr>
                  ))}
                </thead>
                <tbody className="divide-y divide-border/80 dark:divide-white/[0.06]">
                  {table.getRowModel().rows.map((row) => (
                    <tr
                      key={row.id}
                      onClick={() => {
                        setSelectedLead(row.original);
                        setDrawerOpen(true);
                      }}
                      className={cn(
                        "group cursor-pointer transition-colors hover:bg-primary/[0.04] dark:hover:bg-white/[0.03]",
                        row.getIsSelected() && "bg-[var(--brand-primary-soft)]/50"
                      )}
                    >
                      {row.getVisibleCells().map((cell, idx) => (
                        <td
                          key={cell.id}
                          className={cn(
                            "px-3 align-middle",
                            compactDensity ? "py-2" : "py-3",
                            idx === 0 &&
                              cn(
                                "sticky left-0 z-10 shadow-[2px_0_6px_-2px_rgba(15,23,42,0.08)] dark:shadow-[2px_0_6px_-2px_rgba(0,0,0,0.45)]",
                                row.getIsSelected()
                                  ? "bg-teal-50/95 dark:bg-teal-950/60"
                                  : "bg-card group-hover:bg-muted/40 dark:bg-[#11151E] dark:group-hover:bg-[#171C28]"
                              )
                          )}
                        >
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          )}

          {/* Compact Shared Pagination Footer */}
          <Card className="px-4 py-3 text-xs text-muted-foreground">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="tabular-nums">
                Showing{" "}
                <span className="font-medium text-foreground">
                  {(page - 1) * limit + 1}–{Math.min(page * limit, total)}
                </span>{" "}
                of <span className="font-medium text-foreground">{total}</span> leads
              </div>

              <div className="flex flex-wrap items-center gap-2 sm:shrink-0">
                <label htmlFor="page-size-select" className="sr-only">
                  Rows per page
                </label>
                <select
                  id="page-size-select"
                  value={limit}
                  onChange={(e) => updateUrlParams({ limit: Number(e.target.value), page: 1 })}
                  className="min-h-[44px] rounded-md border border-input bg-background px-2 text-base text-foreground md:min-h-0 md:h-8 md:text-xs"
                >
                  {[10, 25, 50, 100].map((size) => (
                    <option key={size} value={size}>
                      {size} / page
                    </option>
                  ))}
                </select>

                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => updateUrlParams({ page: page - 1 }, { resetPage: false })}
                  className="min-h-[44px] md:min-h-0 md:h-8"
                >
                  <span className="sm:hidden">Prev</span>
                  <span className="hidden sm:inline">Previous</span>
                </Button>
                <span className="whitespace-nowrap px-1 tabular-nums">
                  Page {page} of {totalPages}
                </span>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={page >= totalPages}
                  onClick={() => updateUrlParams({ page: page + 1 }, { resetPage: false })}
                  className="min-h-[44px] md:min-h-0 md:h-8"
                >
                  Next
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  aria-label="Scroll back to top"
                  onClick={() => {
                    tableScrollRef.current?.scrollTo({ top: 0, behavior: "smooth" });
                    if (typeof window !== "undefined") {
                      window.scrollTo({ top: 0, behavior: "smooth" });
                    }
                  }}
                  className="min-h-[44px] min-w-[44px] lg:min-h-0 lg:min-w-0 lg:h-8"
                >
                  <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
                  <span className="sr-only sm:not-sr-only">Top</span>
                </Button>
              </div>
            </div>
          </Card>
        </div>
      )}

      {/* Sticky Bulk-Action Bar */}
      {selectedCount > 0 && (
        <div
          role="region"
          aria-label="Bulk lead actions"
          className="fixed inset-x-3 bottom-[calc(4.75rem+env(safe-area-inset-bottom))] z-40 mx-auto max-w-3xl rounded-xl border border-primary/30 bg-card/95 px-3.5 py-2.5 shadow-2xl backdrop-blur md:bottom-5"
        >
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center justify-between gap-3">
              <span className="text-xs font-semibold text-foreground">
                {selectedCount} lead{selectedCount === 1 ? "" : "s"} selected
              </span>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setRowSelection({})}
                className="min-h-[44px] px-2.5 text-xs md:min-h-0 md:h-8"
              >
                Clear
              </Button>
            </div>

            <div className="flex items-center gap-2">
              <select
                aria-label="Bulk status target"
                value={bulkStatus}
                onChange={(e) => setBulkStatus(e.target.value as LeadStatus)}
                className="min-h-[44px] flex-1 rounded-lg border border-input bg-background px-2.5 text-base text-foreground sm:flex-none md:min-h-0 md:h-8 md:text-xs"
              >
                {STATUSES.map((st) => (
                  <option key={st} value={st}>
                    Mark {st}
                  </option>
                ))}
              </select>
              <Button
                type="button"
                size="sm"
                disabled={bulkStatusMutation.isPending}
                onClick={() =>
                  bulkStatusMutation.mutate({ ids: selectedIds, status: bulkStatus })
                }
                className="min-h-[44px] md:min-h-0 md:h-8"
              >
                {bulkStatusMutation.isPending ? "Updating..." : "Apply"}
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Mobile & Tablet Filter Bottom Sheet */}
      <Sheet open={filtersSheetOpen} onOpenChange={setFiltersSheetOpen}>
        <SheetContent side="bottom" hideCloseButton className="p-0">
          <div className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
            <div>
              <SheetTitle className="text-base font-semibold">Filter Leads</SheetTitle>
              <SheetDescription className="mt-0.5 text-xs text-muted-foreground">
                Narrow discovered opportunities by platform, cloud, score, status, or date
              </SheetDescription>
            </div>
            <SheetClose asChild>
              <Button type="button" variant="ghost" size="icon" aria-label="Close filters">
                <X className="h-4 w-4" aria-hidden="true" />
              </Button>
            </SheetClose>
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="sheet-filter-platform"
                  className="mb-1 block text-xs font-medium text-foreground"
                >
                  Platform
                </label>
                <select
                  id="sheet-filter-platform"
                  value={draftPlatform}
                  onChange={(e) => setDraftPlatform(e.target.value as Platform | "")}
                  className="flex min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-base text-foreground"
                >
                  <option value="">All Platforms</option>
                  {PLATFORMS.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="sheet-filter-cloud"
                  className="mb-1 block text-xs font-medium text-foreground"
                >
                  Cloud Provider
                </label>
                <select
                  id="sheet-filter-cloud"
                  value={draftCloud}
                  onChange={(e) => setDraftCloud(e.target.value as CloudProvider | "")}
                  className="flex min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-base text-foreground"
                >
                  <option value="">All Clouds</option>
                  {CLOUDS.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="sheet-filter-keyword"
                  className="mb-1 block text-xs font-medium text-foreground"
                >
                  Keyword
                </label>
                <select
                  id="sheet-filter-keyword"
                  value={draftKeyword}
                  onChange={(e) => setDraftKeyword(e.target.value)}
                  className="flex min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-base text-foreground"
                >
                  <option value="">All Keywords</option>
                  {(keywordsQuery.data ?? []).map((kw) => (
                    <option key={kw.id} value={kw.term}>
                      {kw.term}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="sheet-filter-score"
                  className="mb-1 block text-xs font-medium text-foreground"
                >
                  Score
                </label>
                <select
                  id="sheet-filter-score"
                  value={draftScore}
                  onChange={(e) => setDraftScore(e.target.value as LeadScore | "")}
                  className="flex min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-base text-foreground"
                >
                  <option value="">All Scores</option>
                  {SCORES.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </div>

              <div className="sm:col-span-2">
                <label
                  htmlFor="sheet-filter-status"
                  className="mb-1 block text-xs font-medium text-foreground"
                >
                  Status
                </label>
                <select
                  id="sheet-filter-status"
                  value={draftStatus}
                  onChange={(e) => setDraftStatus(e.target.value as LeadStatus | "")}
                  className="flex min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-base text-foreground"
                >
                  <option value="">All Statuses</option>
                  {STATUSES.map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="space-y-2.5 border-t border-border pt-3">
              <div className="text-xs font-medium text-foreground">Date Range</div>
              <div className="grid grid-cols-2 gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setDraftDateFrom(isoDaysAgo(7));
                    setDraftDateTo(isoDaysAgo(0));
                  }}
                >
                  Last 7 days
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setDraftDateFrom(isoDaysAgo(30));
                    setDraftDateTo(isoDaysAgo(0));
                  }}
                >
                  Last 30 days
                </Button>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs text-muted-foreground">From</label>
                  <Input
                    type="date"
                    aria-label="Filter start date"
                    value={draftDateFrom}
                    onChange={(e) => setDraftDateFrom(e.target.value)}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs text-muted-foreground">To</label>
                  <Input
                    type="date"
                    aria-label="Filter end date"
                    value={draftDateTo}
                    onChange={(e) => setDraftDateTo(e.target.value)}
                  />
                </div>
              </div>
            </div>
          </div>

          <div className="flex items-center justify-between gap-3 border-t border-border px-5 py-3">
            <Button type="button" variant="ghost" onClick={clearSheetFilters}>
              Clear all
            </Button>
            <Button type="button" onClick={applySheetFilters} className="min-w-[8rem]">
              Apply filters
            </Button>
          </div>
        </SheetContent>
      </Sheet>

      {(selectedLead || drawerOpen) && (
        <LeadDetailDrawer
          lead={selectedLead}
          open={drawerOpen}
          onOpenChange={setDrawerOpen}
          onUpdated={(updated) => setSelectedLead(updated)}
        />
      )}

      {importModalOpen && (
        <LeadImportModal
          open={importModalOpen}
          onOpenChange={setImportModalOpen}
          onImported={() => {
            queryClient.invalidateQueries({ queryKey: ["leads"] });
            queryClient.invalidateQueries({ queryKey: ["stats"] });
          }}
        />
      )}
    </div>
  );
}

export default function LeadsPage() {
  return (
    <Suspense fallback={<TableSkeleton rows={10} />}>
      <LeadsPageInner />
    </Suspense>
  );
}
