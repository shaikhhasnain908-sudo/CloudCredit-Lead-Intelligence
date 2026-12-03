"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, ExternalLink, Loader2, Save, Sparkles, Trash2, X } from "lucide-react";
import { api } from "@/lib/api";
import type { LeadRead, LeadStatus } from "@/lib/types";
import { formatDateTime } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetDescription,
  SheetTitle,
} from "@/components/ui/sheet";
import { useToast } from "@/components/ui/toast";
import { CloudBadgesList, PlatformIcon, ScoreBadge, StatusBadge } from "@/components/shared/Badges";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";

const STATUS_OPTIONS: LeadStatus[] = ["NEW", "CONTACTED", "QUALIFIED", "DISCARDED"];

interface LeadDetailDrawerProps {
  lead: LeadRead | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onUpdated?: (updated: LeadRead) => void;
  onDeleted?: (deletedId: number) => void;
}

export function LeadDetailDrawer({
  lead,
  open,
  onOpenChange,
  onUpdated,
  onDeleted,
}: LeadDetailDrawerProps) {
  const [status, setStatus] = useState<LeadStatus>("NEW");
  const [notes, setNotes] = useState("");
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const [copiedUrl, setCopiedUrl] = useState(false);
  const [savedRecently, setSavedRecently] = useState(false);

  const pushedHistoryRef = useRef(false);
  const closedByPopStateRef = useRef(false);

  const queryClient = useQueryClient();
  const { toast } = useToast();

  useEffect(() => {
    if (lead) {
      setStatus(lead.status);
      setNotes(lead.notes ?? "");
      setCopiedUrl(false);
      setSavedRecently(false);
    }
  }, [lead]);

  // Allow hardware/Android back button to close the detail sheet instead of leaving the page
  useEffect(() => {
    if (typeof window === "undefined") return;

    if (open && !pushedHistoryRef.current) {
      window.history.pushState({ ...(window.history.state ?? {}), cloudcreditLeadDetail: true }, "");
      pushedHistoryRef.current = true;
      closedByPopStateRef.current = false;
    } else if (!open && pushedHistoryRef.current) {
      pushedHistoryRef.current = false;
      if (!closedByPopStateRef.current) {
        window.history.back();
      }
      closedByPopStateRef.current = false;
    }
  }, [open]);

  useEffect(() => {
    if (!open || typeof window === "undefined") return;
    const handlePopState = () => {
      if (pushedHistoryRef.current) {
        pushedHistoryRef.current = false;
        closedByPopStateRef.current = true;
        setConfirmDeleteOpen(false);
        onOpenChange(false);
      }
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, [open, onOpenChange]);

  const updateMutation = useMutation({
    mutationFn: () => {
      if (!lead) throw new Error("No lead selected");
      return api.updateLead(lead.id, { status, notes });
    },
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["leads"] });
      queryClient.invalidateQueries({ queryKey: ["stats"] });
      setSavedRecently(true);
      window.setTimeout(() => setSavedRecently(false), 1800);
      toast({
        title: "Lead updated",
        description: `Saved status (${updated.status}) and notes.`,
        variant: "success",
      });
      onUpdated?.(updated);
    },
    onError: (err) => {
      toast({
        title: "Failed to update lead",
        description: err instanceof Error ? err.message : "Unknown error",
        variant: "error",
      });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: () => {
      if (!lead) throw new Error("No lead selected");
      return api.deleteLead(lead.id);
    },
    onSuccess: () => {
      if (!lead) return;
      queryClient.invalidateQueries({ queryKey: ["leads"] });
      queryClient.invalidateQueries({ queryKey: ["stats"] });
      toast({
        title: "Lead deleted",
        description: "The lead was removed from the intelligence database.",
        variant: "success",
      });
      setConfirmDeleteOpen(false);
      onOpenChange(false);
      onDeleted?.(lead.id);
    },
    onError: (err) => {
      toast({
        title: "Failed to delete lead",
        description: err instanceof Error ? err.message : "Unknown error",
        variant: "error",
      });
    },
  });

  const handleCopyUrl = async () => {
    if (!lead?.source_url || typeof navigator === "undefined" || !navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(lead.source_url);
      setCopiedUrl(true);
      window.setTimeout(() => setCopiedUrl(false), 1800);
    } catch {
      // ignore clipboard permission fallback
    }
  };

  const isDirty = lead ? status !== lead.status || notes !== (lead.notes ?? "") : false;

  return (
    <>
      <Sheet open={open} onOpenChange={onOpenChange}>
        <SheetContent side="right" hideCloseButton className="p-0 sm:border-l">
          {lead && (
            <div className="flex h-full min-h-0 flex-col">
              {/* Sticky Header */}
              <div className="sticky top-0 z-10 flex shrink-0 items-start justify-between gap-3 border-b border-border/80 bg-card/95 px-4 py-3.5 backdrop-blur-sm sm:px-6 sm:py-4">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <ScoreBadge score={lead.score} />
                    <StatusBadge status={status} />
                    <PlatformIcon platform={lead.platform} showLabel />
                  </div>
                  <SheetTitle className="mt-2.5 truncate text-lg font-semibold tracking-tight text-foreground">
                    {lead.author_name || lead.author_handle || "Unlisted Author"}
                  </SheetTitle>
                  <SheetDescription className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
                    {lead.company && <span className="font-semibold text-foreground">{lead.company}</span>}
                    {lead.author_handle && <span className="font-mono">{lead.author_handle}</span>}
                    <span>• Found {formatDateTime(lead.date_found)}</span>
                  </SheetDescription>
                </div>
                <SheetClose asChild>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    aria-label="Close lead detail"
                    className="shrink-0"
                  >
                    <X className="h-4 w-4" aria-hidden="true" />
                  </Button>
                </SheetClose>
              </div>

              {/* Scrollable Detail Content */}
              <div className="flex-1 space-y-5 overflow-y-auto p-4 sm:p-6">
                <div className="grid grid-cols-1 gap-3 rounded-xl border border-border/80 bg-muted/45 p-3.5 text-xs sm:grid-cols-2">
                  <div>
                    <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                      Cloud Provider(s)
                    </div>
                    <div className="mt-1.5">
                      <CloudBadgesList providers={lead.cloud_providers} />
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                      AI Confidence
                    </div>
                    <div className="mt-1.5 flex items-center gap-2">
                      <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
                        <div
                          className="h-full rounded-full bg-primary transition-all duration-300"
                          style={{ width: `${lead.confidence}%` }}
                        />
                      </div>
                      <span className="tabular-nums font-semibold text-foreground">
                        {lead.confidence}%
                      </span>
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                      Keyword Matched
                    </div>
                    <div className="mt-1 font-medium text-foreground">
                      {lead.keyword_matched ?? "—"}
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                      Posted At
                    </div>
                    <div className="mt-1 text-foreground">{formatDateTime(lead.date_posted)}</div>
                  </div>
                </div>

                {/* AI Insight Card (Violet soft accent) */}
                {(lead.requirement || lead.post_summary || lead.score_reason) && (
                  <section className="space-y-3 rounded-xl border border-violet-500/25 bg-[var(--ai-soft)] p-4">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 rounded-full border border-violet-500/25 bg-card/80 px-2.5 py-0.5 text-[11px] font-semibold text-[#6D28D9] dark:text-violet-300">
                        <Sparkles className="h-3 w-3" aria-hidden="true" />
                        AI Insight
                      </span>
                    </div>

                    {lead.requirement && (
                      <div>
                        <h3 className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                          Extracted Requirement
                        </h3>
                        <p className="mt-1 rounded-[10px] border border-primary/20 bg-card/90 p-3 text-sm font-medium text-foreground">
                          {lead.requirement}
                        </p>
                      </div>
                    )}

                    {lead.post_summary && (
                      <div>
                        <h3 className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                          AI Summary
                        </h3>
                        <p className="mt-1 text-sm leading-relaxed text-foreground">
                          {lead.post_summary}
                        </p>
                      </div>
                    )}

                    {lead.score_reason && (
                      <div>
                        <h3 className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                          Scoring Rationale
                        </h3>
                        <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
                          {lead.score_reason}
                        </p>
                      </div>
                    )}
                  </section>
                )}

                <section>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                      Original Post
                    </h3>
                    <div className="flex items-center gap-1.5">
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        aria-label="Copy source link"
                        onClick={handleCopyUrl}
                        className="h-7 gap-1 px-2 text-xs text-muted-foreground hover:text-foreground"
                      >
                        {copiedUrl ? (
                          <>
                            <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
                            <span className="text-emerald-700 dark:text-emerald-300">Copied</span>
                          </>
                        ) : (
                          <>
                            <Copy className="h-3 w-3" aria-hidden="true" />
                            <span>Copy URL</span>
                          </>
                        )}
                      </Button>
                      <a
                        href={lead.source_url}
                        target="_blank"
                        rel="noreferrer noopener"
                        className="inline-flex min-h-[44px] items-center gap-1 text-xs font-semibold text-primary hover:underline dark:text-teal-300 md:min-h-0"
                      >
                        Open original post
                        <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      </a>
                    </div>
                  </div>
                  <blockquote className="mt-2 whitespace-pre-wrap break-words rounded-xl border border-border/80 bg-muted/35 p-3.5 text-sm leading-relaxed text-foreground">
                    {lead.post_text}
                  </blockquote>
                </section>

                <section className="space-y-2 rounded-xl border border-border/80 bg-card p-4">
                  <label
                    htmlFor="drawer-lead-notes"
                    className="block text-xs font-semibold uppercase tracking-wider text-muted-foreground"
                  >
                    Internal Notes
                  </label>
                  <textarea
                    id="drawer-lead-notes"
                    rows={3}
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Add qualification context, credit tier notes, or follow-up details..."
                    className="w-full rounded-[10px] border border-input bg-background p-2.5 text-base text-foreground transition-colors placeholder:text-muted-foreground/80 focus-visible:border-primary/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40 md:text-sm"
                  />
                </section>
              </div>

              {/* Sticky Bottom Action Bar: status / delete / close / save */}
              <div className="sticky bottom-0 z-10 shrink-0 border-t border-border/80 bg-card/95 px-4 py-3 backdrop-blur-sm safe-pb sm:px-6 sm:py-4">
                <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
                  <div className="flex items-center gap-2">
                    <label
                      htmlFor="drawer-lead-status"
                      className="shrink-0 text-xs font-medium text-muted-foreground"
                    >
                      Status
                    </label>
                    <select
                      id="drawer-lead-status"
                      aria-label="Lead status"
                      value={status}
                      onChange={(e) => setStatus(e.target.value as LeadStatus)}
                      className="flex min-h-[44px] flex-1 rounded-[10px] border border-input bg-background px-3 text-base font-medium text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:w-36 sm:flex-none md:min-h-0 md:h-9 md:text-sm"
                    >
                      {STATUS_OPTIONS.map((opt) => (
                        <option key={opt} value={opt}>
                          {opt}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 sm:justify-end">
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setConfirmDeleteOpen(true)}
                      className="text-rose-700 hover:bg-rose-500/10 hover:text-rose-700 dark:text-rose-400"
                    >
                      <Trash2 className="h-4 w-4" aria-hidden="true" />
                      Delete
                    </Button>
                    <div className="flex items-center gap-2">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => onOpenChange(false)}
                      >
                        Close
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        disabled={!isDirty || updateMutation.isPending}
                        onClick={() => updateMutation.mutate()}
                      >
                        {updateMutation.isPending ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                        ) : savedRecently ? (
                          <Check className="h-3.5 w-3.5" aria-hidden="true" />
                        ) : (
                          <Save className="h-3.5 w-3.5" aria-hidden="true" />
                        )}
                        {updateMutation.isPending
                          ? "Saving..."
                          : savedRecently
                            ? "Saved"
                            : "Save changes"}
                      </Button>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </SheetContent>
      </Sheet>

      <ConfirmDialog
        open={confirmDeleteOpen}
        onOpenChange={setConfirmDeleteOpen}
        title="Delete this lead?"
        description="This action permanently removes the lead from the database and cannot be undone."
        confirmLabel="Delete lead"
        isLoading={deleteMutation.isPending}
        onConfirm={() => deleteMutation.mutate()}
      />
    </>
  );
}
