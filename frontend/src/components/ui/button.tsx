import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-[10px] text-sm font-medium transition-all duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:pointer-events-none disabled:opacity-50 active:scale-[0.98]",
  {
    variants: {
      variant: {
        default:
          "bg-primary text-primary-foreground shadow-sm hover:bg-[#115E59] dark:hover:bg-[#5EEAD4]",
        destructive:
          "bg-destructive text-destructive-foreground shadow-sm hover:bg-destructive/90",
        outline:
          "border border-border bg-card text-foreground shadow-xs hover:bg-muted/80 hover:border-border/90",
        secondary: "bg-secondary text-secondary-foreground hover:bg-secondary/80",
        ghost: "text-foreground hover:bg-muted/80",
        link: "text-primary underline-offset-4 hover:underline dark:text-teal-300",
        soft: "bg-[var(--brand-primary-soft)] text-primary hover:bg-primary/15 dark:text-teal-200",
      },
      size: {
        default: "min-h-[44px] px-4 py-2 md:min-h-0 md:h-9",
        sm: "min-h-[44px] rounded-[10px] px-3 text-xs md:min-h-0 md:h-8",
        lg: "min-h-[44px] rounded-[10px] px-6 md:h-10",
        icon: "min-h-[44px] min-w-[44px] md:min-h-0 md:min-w-0 md:h-9 md:w-9",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, ...props }, ref) => (
    <button
      ref={ref}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
);
Button.displayName = "Button";
