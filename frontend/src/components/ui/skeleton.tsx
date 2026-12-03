import { cn } from "@/lib/utils";

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "shimmer-surface rounded-[10px]",
        className
      )}
    />
  );
}
