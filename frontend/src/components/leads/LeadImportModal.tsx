"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { FileSpreadsheet, FileUp, Loader2, Sparkles, Upload } from "lucide-react";
import { api } from "@/lib/api";
import type { LeadImportItemPayload, PipelineImportResult, Platform } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog";
import { useToast } from "@/components/ui/toast";

const SAMPLE_JSON = JSON.stringify(
  {
    platform: "LINKEDIN",
    items: [
      {
        url: "https://www.linkedin.com/posts/demo-founder_aws-activate-credits-sample",
        author_name: "Ananya Rao",
        author_handle: "in/ananyarao-founder",
        text: "Our SaaS team is scaling LLM inference on EKS and looking for AWS Activate program credits ($100k tier) or cloud infrastructure support.",
      },
    ],
  },
  null,
  2
);

interface LeadImportModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onImported: (result: PipelineImportResult) => void;
}

export function LeadImportModal({ open, onOpenChange, onImported }: LeadImportModalProps) {
  const { toast } = useToast();
  const [tab, setTab] = useState<"csv" | "json">("csv");
  const [platform, setPlatform] = useState<Platform>("LINKEDIN");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [jsonText, setJsonText] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<PipelineImportResult | null>(null);

  const importMutation = useMutation({
    mutationFn: async () => {
      setFormError(null);
      if (tab === "csv") {
        if (!selectedFile) {
          throw new Error("Please choose a .csv file to upload.");
        }
        return api.importLeadsCsv(selectedFile, platform);
      }

      const raw = jsonText.trim();
      if (!raw) {
        throw new Error("Paste JSON items or click Insert sample post first.");
      }
      let parsed: unknown;
      try {
        parsed = JSON.parse(raw);
      } catch {
        throw new Error("Invalid JSON syntax. Provide an object { platform, items } or array.");
      }

      if (Array.isArray(parsed)) {
        return api.importLeadsJson({
          platform,
          items: parsed as LeadImportItemPayload[],
        });
      }
      if (parsed && typeof parsed === "object" && Array.isArray((parsed as { items?: unknown }).items)) {
        const obj = parsed as { platform?: Platform; items: LeadImportItemPayload[] };
        return api.importLeadsJson({
          platform: obj.platform ?? platform,
          items: obj.items,
        });
      }
      throw new Error("JSON must be an array of posts or an object containing an 'items' array.");
    },
    onSuccess: (result) => {
      setLastResult(result);
      onImported(result);
      toast({
        title: "Lead import processed",
        description: `Created ${result.created} lead(s) from ${result.fetched} row(s) (${result.duplicates} duplicate, ${result.filtered_out} filtered).`,
        variant: "success",
      });
    },
    onError: (err) => {
      const msg = err instanceof Error ? err.message : "Lead import failed";
      setFormError(msg);
      toast({ title: "Import failed", description: msg, variant: "error" });
    },
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl">
        <div className="mb-4 pr-8">
          <DialogTitle className="flex items-center gap-2">
            <Upload className="h-4 w-4 text-primary" aria-hidden="true" />
            Import Social Leads (CSV / JSON)
          </DialogTitle>
          <DialogDescription>
            Ingest public or exported LinkedIn, Quora, or Reddit posts directly through the AI
            qualification, deduplication, and scoring pipeline.
          </DialogDescription>
        </div>

        <div className="space-y-4">
          {/* Mode Tabs */}
          <div className="grid grid-cols-2 gap-1 rounded-[10px] border border-border bg-muted/60 p-1">
            <button
              type="button"
              onClick={() => {
                setTab("csv");
                setFormError(null);
              }}
              className={cn(
                "flex min-h-[44px] items-center justify-center gap-1.5 rounded-lg text-xs font-semibold transition-colors md:min-h-0 md:h-8",
                tab === "csv"
                  ? "bg-card text-primary shadow-xs dark:text-teal-300"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <FileSpreadsheet className="h-3.5 w-3.5" aria-hidden="true" />
              CSV File Upload
            </button>
            <button
              type="button"
              onClick={() => {
                setTab("json");
                setFormError(null);
              }}
              className={cn(
                "flex min-h-[44px] items-center justify-center gap-1.5 rounded-lg text-xs font-semibold transition-colors md:min-h-0 md:h-8",
                tab === "json"
                  ? "bg-card text-primary shadow-xs dark:text-teal-300"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              JSON Payload
            </button>
          </div>

          {/* Default Platform */}
          <div>
            <label htmlFor="import-platform-select" className="mb-1.5 block text-xs font-medium text-foreground">
              Default Source Platform
            </label>
            <select
              id="import-platform-select"
              value={platform}
              onChange={(e) => setPlatform(e.target.value as Platform)}
              className="min-h-[44px] w-full rounded-[10px] border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:min-h-0 md:h-9"
            >
              <option value="LINKEDIN">LinkedIn</option>
              <option value="QUORA">Quora</option>
              <option value="REDDIT">Reddit</option>
            </select>
          </div>

          {tab === "csv" ? (
            <div className="space-y-2">
              <label
                htmlFor="import-csv-file"
                className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-border bg-muted/30 px-4 py-6 text-center transition-colors hover:border-primary/40 hover:bg-muted/50"
              >
                <FileUp className="h-6 w-6 text-primary" aria-hidden="true" />
                <div className="text-xs font-medium text-foreground">
                  {selectedFile ? selectedFile.name : "Choose a CSV file with post URL & text"}
                </div>
                <div className="text-[11px] text-muted-foreground">
                  Required columns: <code>url</code>, <code>text</code> • Optional: <code>author_name</code>,{" "}
                  <code>author_handle</code>, <code>platform</code>, <code>posted_at</code>
                </div>
                <input
                  id="import-csv-file"
                  type="file"
                  accept=".csv,text/csv"
                  className="sr-only"
                  onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                />
              </label>
            </div>
          ) : (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label htmlFor="import-json-input" className="text-xs font-medium text-foreground">
                  Posts JSON
                </label>
                <button
                  type="button"
                  onClick={() => setJsonText(SAMPLE_JSON)}
                  className="text-xs font-medium text-primary hover:underline dark:text-teal-300"
                >
                  Insert sample post
                </button>
              </div>
              <textarea
                id="import-json-input"
                rows={7}
                value={jsonText}
                onChange={(e) => setJsonText(e.target.value)}
                placeholder={SAMPLE_JSON}
                className="w-full rounded-[10px] border border-input bg-background p-3 font-mono text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </div>
          )}

          {formError && (
            <div
              role="alert"
              className="rounded-lg border border-rose-500/35 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300"
            >
              {formError}
            </div>
          )}

          {lastResult && (
            <div className="grid grid-cols-2 gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs sm:grid-cols-4">
              <div>
                <div className="text-muted-foreground">Fetched</div>
                <div className="font-semibold text-foreground tabular-nums">{lastResult.fetched}</div>
              </div>
              <div>
                <div className="text-muted-foreground">Created</div>
                <div className="font-semibold text-emerald-700 dark:text-emerald-300 tabular-nums">
                  {lastResult.created}
                </div>
              </div>
              <div>
                <div className="text-muted-foreground">Duplicates</div>
                <div className="font-semibold text-foreground tabular-nums">{lastResult.duplicates}</div>
              </div>
              <div>
                <div className="text-muted-foreground">Filtered</div>
                <div className="font-semibold text-foreground tabular-nums">{lastResult.filtered_out}</div>
              </div>
            </div>
          )}

          <div className="flex flex-col-reverse gap-2 pt-1 sm:flex-row sm:justify-end">
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              className="min-h-[44px] md:min-h-0 md:h-9"
            >
              Close
            </Button>
            <Button
              type="button"
              disabled={importMutation.isPending}
              onClick={() => importMutation.mutate()}
              className="min-h-[44px] md:min-h-0 md:h-9"
            >
              {importMutation.isPending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Upload className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {importMutation.isPending ? "Qualifying leads..." : "Import & Qualify"}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
