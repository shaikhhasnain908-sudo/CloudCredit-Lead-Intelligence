"use client";

import { useState } from "react";
import { Calendar, ChevronDown, X } from "lucide-react";
import { useMediaQuery } from "@/lib/use-media-query";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetTitle,
} from "@/components/ui/sheet";

interface DateRangePickerProps {
  dateFrom?: string;
  dateTo?: string;
  onChange: (from: string, to: string) => void;
  className?: string;
}

function isoDaysAgo(days: number): string {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() - days);
  return d.toISOString().slice(0, 10);
}

export function DateRangePicker({
  dateFrom = "",
  dateTo = "",
  onChange,
  className,
}: DateRangePickerProps) {
  const [open, setOpen] = useState(false);
  const isMobile = useMediaQuery("(max-width: 767px)");

  const label =
    dateFrom || dateTo
      ? `${dateFrom || "Start"} → ${dateTo || "Today"}`
      : "Date range";

  const applyPreset = (days: number | null) => {
    if (days === null) {
      onChange("", "");
    } else {
      onChange(isoDaysAgo(days), isoDaysAgo(0));
    }
    setOpen(false);
  };

  const triggerButton = (
    <Button
      type="button"
      variant="outline"
      size="sm"
      aria-label="Filter by date range"
      onClick={isMobile ? () => setOpen(true) : undefined}
      className={cn(
        "min-h-[44px] justify-between gap-2 rounded-[10px] font-medium md:min-h-0 md:h-9",
        (dateFrom || dateTo) &&
          "border-primary/40 bg-[var(--brand-primary-soft)] text-primary dark:text-teal-200",
        className
      )}
    >
      <span className="inline-flex items-center gap-1.5 truncate">
        <Calendar className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
        <span className="truncate">{label}</span>
      </span>
      {dateFrom || dateTo ? (
        <span
          role="button"
          tabIndex={0}
          aria-label="Clear date range"
          onClick={(e) => {
            e.stopPropagation();
            onChange("", "");
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.stopPropagation();
              onChange("", "");
            }
          }}
          className="rounded p-0.5 hover:bg-muted"
        >
          <X className="h-3 w-3" />
        </span>
      ) : (
        <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
      )}
    </Button>
  );

  const pickerBody = (
    <div className="space-y-3">
      <div className="text-xs font-medium text-muted-foreground">Quick ranges</div>
      <div className="grid grid-cols-2 gap-1.5">
        <Button variant="outline" size="sm" onClick={() => applyPreset(7)}>
          Last 7 days
        </Button>
        <Button variant="outline" size="sm" onClick={() => applyPreset(30)}>
          Last 30 days
        </Button>
        <Button variant="outline" size="sm" onClick={() => applyPreset(60)}>
          Last 60 days
        </Button>
        <Button variant="outline" size="sm" onClick={() => applyPreset(null)}>
          All time
        </Button>
      </div>
      <div className="border-t border-border pt-3">
        <div className="mb-2 text-xs font-medium text-muted-foreground">Custom range</div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-[11px] text-muted-foreground">From</label>
            <Input
              type="date"
              aria-label="Start date"
              value={dateFrom}
              onChange={(e) => onChange(e.target.value, dateTo)}
              className="min-h-[44px] px-2.5 text-base md:min-h-0 md:h-8 md:px-2 md:text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] text-muted-foreground">To</label>
            <Input
              type="date"
              aria-label="End date"
              value={dateTo}
              onChange={(e) => onChange(dateFrom, e.target.value)}
              className="min-h-[44px] px-2.5 text-base md:min-h-0 md:h-8 md:px-2 md:text-xs"
            />
          </div>
        </div>
      </div>
    </div>
  );

  if (isMobile) {
    return (
      <>
        {triggerButton}
        <Sheet open={open} onOpenChange={setOpen}>
          <SheetContent side="bottom" className="p-0">
            <div className="border-b border-border px-5 py-4 pr-14">
              <SheetTitle className="text-base font-semibold">Select Date Range</SheetTitle>
              <SheetDescription className="mt-0.5 text-xs text-muted-foreground">
                Filter lead discovery metrics and records by date
              </SheetDescription>
            </div>
            <div className="overflow-y-auto px-5 py-4">{pickerBody}</div>
            <div className="flex items-center justify-between gap-2 border-t border-border px-5 py-3">
              <Button
                type="button"
                variant="ghost"
                onClick={() => applyPreset(null)}
              >
                Clear range
              </Button>
              <Button type="button" onClick={() => setOpen(false)}>
                Done
              </Button>
            </div>
          </SheetContent>
        </Sheet>
      </>
    );
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>{triggerButton}</PopoverTrigger>
      <PopoverContent className="w-[min(18rem,calc(100vw-1.5rem))] p-3" align="end">
        {pickerBody}
      </PopoverContent>
    </Popover>
  );
}
