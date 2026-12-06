import * as React from "react";
import { cn } from "@/lib/utils";

export const Input = React.forwardRef<
  HTMLInputElement,
  React.InputHTMLAttributes<HTMLInputElement>
>(({ className, type, ...props }, ref) => (
  <input
    type={type}
    ref={ref}
    className={cn(
      "flex min-h-[44px] w-full rounded-[10px] border border-input bg-card px-3 py-1 text-base text-foreground shadow-xs transition-colors placeholder:text-muted-foreground/80 focus-visible:border-primary/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40 disabled:cursor-not-allowed disabled:opacity-50 dark:border-white/[0.11] dark:bg-[#151923] dark:placeholder:text-slate-400 dark:focus-visible:border-teal-400/60 md:min-h-[36px] md:h-9 md:text-sm",
      className
    )}
    {...props}
  />
));
Input.displayName = "Input";
