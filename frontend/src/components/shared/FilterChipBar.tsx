"use client";

import { X } from "lucide-react";
import { Button } from "@/components/ui/button";

export interface ActiveFilterChip {
  key: string;
  label: string;
  onRemove: () => void;
}

export function FilterChipBar({
  chips,
  onClearAll,
}: {
  chips: ActiveFilterChip[];
  onClearAll: () => void;
}) {
  if (chips.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-2 pt-1">
      <span className="text-xs font-medium text-muted-foreground">Active filters:</span>
      {chips.map((chip) => (
        <span
          key={chip.key}
          className="inline-flex min-h-[36px] items-center gap-1 rounded-full border border-primary/25 bg-primary/10 pl-3 pr-1 text-xs font-medium text-primary dark:text-indigo-300 md:min-h-0 md:px-2.5 md:py-0.5"
        >
          <span>{chip.label}</span>
          <button
            type="button"
            aria-label={`Remove ${chip.label} filter`}
            onClick={chip.onRemove}
            className="touch-target inline-flex h-11 w-11 items-center justify-center rounded-full transition-colors hover:bg-primary/20 md:h-auto md:w-auto md:p-0.5"
          >
            <X className="h-3 w-3" />
          </button>
        </span>
      ))}
      <Button
        type="button"
        variant="ghost"
        size="sm"
        onClick={onClearAll}
        className="min-h-[44px] px-3 text-xs text-muted-foreground hover:text-foreground md:min-h-0 md:h-6 md:px-2"
      >
        Clear all
      </Button>
    </div>
  );
}
