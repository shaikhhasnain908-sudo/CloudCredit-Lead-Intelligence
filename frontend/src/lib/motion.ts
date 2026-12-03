import { useEffect, useState } from "react";
import { useReducedMotion, type Transition } from "framer-motion";

export const TEAL_EASE = [0.22, 1, 0.36, 1] as const;

export const MOTION_TRANSITION_FAST: Transition = {
  duration: 0.16,
  ease: TEAL_EASE,
};

export const MOTION_TRANSITION_BASE: Transition = {
  duration: 0.22,
  ease: TEAL_EASE,
};

export const MOTION_SPRING_SNAPPY: Transition = {
  type: "spring",
  stiffness: 420,
  damping: 34,
  mass: 0.8,
};

/**
 * Smoothly animates integer KPI totals on initial reveal using ease-out.
 * Keeps initial paint non-zero when reduced motion is preferred or target <= 0.
 */
export function useCountUp(target: number, durationMs = 240): number {
  const prefersReduced = useReducedMotion();
  const safeTarget = Number.isFinite(target) ? Math.max(0, Math.round(target)) : 0;
  const [display, setDisplay] = useState<number>(safeTarget);

  useEffect(() => {
    if (prefersReduced || safeTarget <= 0 || typeof window === "undefined") {
      setDisplay(safeTarget);
      return;
    }

    let rafId = 0;
    let lastUpdate = 0;
    const startVal = Math.max(0, Math.floor(safeTarget * 0.7));
    const startTime = performance.now();

    const tick = (now: number) => {
      const elapsed = now - startTime;
      const progress = Math.min(1, elapsed / durationMs);
      if (progress >= 1 || now - lastUpdate >= 40) {
        lastUpdate = now;
        const eased = 1 - Math.pow(1 - progress, 3);
        const next = Math.round(startVal + (safeTarget - startVal) * eased);
        setDisplay(next);
      }
      if (progress < 1) {
        rafId = window.requestAnimationFrame(tick);
      }
    };

    rafId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(rafId);
  }, [safeTarget, durationMs, prefersReduced]);

  return display;
}
